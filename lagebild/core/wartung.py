"""Wartung: Auftraege "Luecke beheben lassen", Stufe 1 = PRUEFEN UND PLANEN (nichts wird veraendert).

Der Betreiber bestaetigt an einer Sicherheitsmeldung, dass die Luecke geschlossen werden soll. Das Lagebild laesst dann den Wartungs-Agenten auf
dem Rechner (nur lesende, fest eingetragene Abfragen) die Lage erfassen, wertet sie mit festen Regeln aus (Mindest-Risiko, Sperrgruende),
laesst Qwen einen Plan in Worten schreiben und zeigt beides an. Befehle fuer den Menschen kommen aus festen Vorlagen. Ausgefuehrt wird hier
nichts: Aendern kann in dieser Stufe weder das Lagebild noch Qwen noch der Agent etwas. Die Ausfuehrung waere eine eigene, spaetere Stufe mit
zweiter, ausdruecklicher Freigabe des Betreibers.

Ablauf eines Auftrags: bestaetigt -> prueft -> plan | fehler; der Betreiber kann ihn wiederholen oder schliessen (geschlossen).
"""
import json
import threading
import time
import urllib.error
import urllib.request

import wartung_judge as WJ
import wartung_lib as W
from common import clean_text
from guard_match import kernel_abi


def http_get_json(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "lagebild-wartung/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


GRENZE = ("Die Pruefung ist eine Simulation (apt-get -s) auf dem Stand der Paketlisten. Sie zeigt Abhaengigkeiten, Entfernungen und Neustarts, aber sie kann nicht "
          "beweisen, dass nach dem Update alles weiterlaeuft. Geaendert wurde nichts.")


class Wartung:
    def __init__(self, store, guard, judge, cfg, fetch=http_get_json, clock=time.time, log=print):
        self.store, self.guard, self.judge, self.fetch, self.clock, self.log = store, guard, judge, fetch, clock, log
        self.agents = dict((cfg or {}).get("agents") or {})
        self.stale_h = float((cfg or {}).get("stale_h", 24))
        self.timeout = float((cfg or {}).get("timeout_s", 120))
        self.lock = threading.RLock()
        self._ping = {}
        for a in self.store.wartung_list(("prueft",)):   # ein Neustart des Kerns mitten in einer Pruefung: neu einreihen
            self.store.wartung_set(a["id"], status="bestaetigt", updated=self.clock())

    # ------------------------------------------------------------------ was ist pruefbar
    def plan_for(self, f):
        """Befund -> {'host', 'art', 'agent'} oder None. Heute: ausstehende Updates und Kernel-Befunde auf Rechnern mit Agent."""
        host = f.get("host") or ""
        if host not in self.agents:
            return None
        if f.get("basis") == "pending":
            return {"host": host, "art": "alle_updates", "agent": self.agents[host]}
        if f.get("art") == "kernel" and f.get("basis") in ("kernel-ubuntu", "kernel-hersteller"):
            return {"host": host, "art": "kernel", "agent": self.agents[host]}
        return None

    def _open_finding(self, fid):
        for r in self.store.guard_rows("offen"):
            if r["id"] == fid:
                return r
        return None

    # ------------------------------------------------------------------ Auftraege
    def anlegen(self, fid, now=None):
        now = now or self.clock()
        r = self._open_finding(fid)
        if not r:
            return False, "Befund unbekannt oder nicht mehr offen"
        p = self.plan_for(r["data"])
        if not p:
            return False, "Fuer diesen Befund kann Qwen noch nichts pruefen (nur Updates auf Rechnern mit Wartungs-Agent)"
        for a in self.store.wartung_list(("bestaetigt", "prueft")):
            if a["finding_id"] == fid:
                return False, "Fuer diesen Befund laeuft schon eine Pruefung"
        self.store.wartung_neu(fid, r["sig"], p["host"], p["art"], now)
        return True, ""

    def wiederholen(self, aid, now=None):
        a = self.store.wartung_get(aid)
        if not a or a["status"] in ("bestaetigt", "prueft"):
            return False, "Auftrag unbekannt oder laeuft schon"
        r = self._open_finding(a["finding_id"])
        if not r:
            return False, "Der Befund ist nicht mehr offen"
        self.store.wartung_set(aid, status="bestaetigt", updated=now or self.clock(), fehler=None, sig=r["sig"])
        return True, ""

    def schliessen(self, aid, now=None):
        a = self.store.wartung_get(aid)
        if not a or a["status"] == "prueft":
            return False, "Auftrag unbekannt oder laeuft gerade"
        self.store.wartung_set(aid, status="geschlossen", updated=now or self.clock())
        return True, ""

    # ------------------------------------------------------------------ Pruefung
    def run_pending(self, now=None):
        """Nimmt den aeltesten wartenden Auftrag und bearbeitet ihn. -> Auftrags-ID oder None."""
        with self.lock:
            todo = self.store.wartung_list(("bestaetigt",))
            if not todo:
                return None
            a = todo[0]
            self.store.wartung_set(a["id"], status="prueft", started=self.clock(), updated=self.clock())
        try:
            self._pruefen(a, now or self.clock())
        except Exception as e:  # noqa: BLE001
            self.log("Wartung: Pruefung fehlgeschlagen:", type(e).__name__, e)
            self.store.wartung_set(a["id"], status="fehler", updated=self.clock(), fehler=clean_text("%s: %s" % (type(e).__name__, e), 300))
        return a["id"]

    def _pruefen(self, a, now):
        r = self._open_finding(a["finding_id"])
        if not r:
            self.store.wartung_set(a["id"], status="fehler", updated=now, fehler="Der Befund ist inzwischen behoben oder nicht mehr offen")
            return
        f = r["data"]
        p = self.plan_for(f)
        if not p:
            self.store.wartung_set(a["id"], status="fehler", updated=now, fehler="Fuer diesen Befund gibt es keine Pruefung mehr")
            return
        try:
            raw = self.fetch(p["agent"].rstrip("/") + "/check", self.timeout)
        except urllib.error.HTTPError as e:
            self.store.wartung_set(a["id"], status="fehler", updated=now, fehler="Der Wartungs-Agent auf %s antwortete mit HTTP %s%s" % (p["host"], e.code, " (eine Pruefung laeuft schon)" if e.code == 429 else ""))
            return
        except Exception as e:  # noqa: BLE001
            self.store.wartung_set(a["id"], status="fehler", updated=now, fehler="Der Wartungs-Agent auf %s ist nicht erreichbar (%s). Ist er eingerichtet? sh wartung/einrichten.sh" % (p["host"], type(e).__name__))
            return
        fakten = W.parse_agent(raw, now)
        risiko = W.risiko(fakten)
        ziel = self.ziel(f, fakten, risiko, p)
        risiko["ablauf"] = W.ablauf(fakten, risiko)
        plan, probleme, meta = None, [], {}
        if self.judge:
            try:
                plan, probleme, meta = WJ.beurteile(self.judge, ziel, fakten, risiko)
            except Exception as e:  # noqa: BLE001
                meta = {"fehler": clean_text("%s: %s" % (type(e).__name__, e), 200)}
        if plan is None:   # ohne Modell bleibt die Regel-Auswertung stehen: ehrlicher als nichts
            plan = {"empfehlung": "nicht_empfohlen" if risiko["sperren"] else "mit_vorbereitung", "risiko": risiko["floor"], "zusammenfassung": "Qwen war nicht erreichbar; es gilt nur die Auswertung nach festen Regeln.",
                    "betroffene_dienste": [], "risiken": [{"was": g, "warum": ""} for g in risiko["gruende"][:6]], "vorbereitung": [], "ablauf_bemerkungen": [], "dauer_minuten": 0, "offene_fragen": []}
        bem = {x["schritt"]: x["bemerkung"] for x in plan.get("ablauf_bemerkungen", [])}
        ablauf = [dict(x, bemerkung=bem.get(x["schritt"])) for x in risiko["ablauf"]]
        ergebnis = {"ziel": ziel, "modell": plan, "regeln": {k: risiko[k] for k in ("floor", "auswirkungen", "sperren", "gruende", "hinweise", "neustart", "neustart_gruende", "kategorien", "haelt_kernel_oder_treiber")},
                    "ablauf": ablauf, "rueckfall": W.rueckfall(fakten, risiko), "beanstandungen": probleme[:6], "meta": meta, "grenze": GRENZE, "faktenlage": self.kurz(fakten)}
        self.store.wartung_set(a["id"], status="plan", updated=self.clock(), fakten=None, plan=json.dumps(ergebnis, ensure_ascii=False), fehler=None, sig=r["sig"], agent_ts=raw.get("ts"))

    @staticmethod
    def ziel(f, fakten, risiko, p):
        """Was soll die Pruefung erreichen, und erreicht die Simulation es? Das rechnet der Code, nicht das Modell."""
        if p["art"] != "kernel":
            return {"art": "alle_updates", "befund": clean_text(f.get("titel"), 160), "erreicht": None, "grund": ""}
        fix = f.get("fixed") or ""
        if f.get("basis") == "kernel-hersteller":   # Hersteller-Kernel (UGOS): kommt nie aus der Paketquelle
            grund = ("Der Hersteller sperrt apt-Upgrades; ein neuer Kernel kommt nur mit einem UGOS-Update von UGREEN" if fakten.get("apt_gesperrt")
                     else "Der laufende Kernel stammt vom Hersteller und nicht aus der Paketquelle; ein Fix kommt nur mit einem Update des Herstellers")
            return {"art": "kernel", "befund": clean_text(f.get("titel"), 160), "behoben_in": fix or None, "cves": (f.get("cves") or [])[:8], "erreicht": False, "grund": grund}
        want = kernel_abi(fix)
        got = [q for q in fakten["simulation"]["pakete"] if q["kategorie"] == "kernel" and q["name"].startswith(("linux-image-", "linux-modules-")) and kernel_abi(q["neu"]) and want and kernel_abi(q["neu"]) >= want]
        grund = ""
        if not got:
            kept = [x for x in fakten["simulation"]["abschnitte"].get("zurueckgehalten", []) if W.category(x) == "kernel"]
            if risiko["haelt_kernel_oder_treiber"]:
                grund = "Kernel- und Treiberpakete stehen auf hold (%d), apt full-upgrade installiert den Kernel %s deshalb nicht" % (len(risiko["haelt_kernel_oder_treiber"]), fix or "mit dem Fix")
            elif kept:
                grund = "Die Kernel-Pakete %s werden von apt zurueckgehalten" % ", ".join(kept[:3])
            else:
                grund = "In der Simulation kommt kein neuer Kernel vor (Paketlisten alt oder Fix noch nicht in der Quelle)"
        return {"art": "kernel", "befund": clean_text(f.get("titel"), 160), "behoben_in": fix or None, "cves": (f.get("cves") or [])[:8], "erreicht": bool(got), "grund": grund}

    @staticmethod
    def kurz(f):
        s = f["simulation"]
        return {"summe": s["summe"], "sicherheit": sum(1 for p in s["pakete"] if p["sicherheit"]), "kategorien": {k: sum(1 for p in s["pakete"] if p["kategorie"] == k) for k in sorted({p["kategorie"] for p in s["pakete"]})},
                "entfernt": [e["name"] for e in s["entfernt"]][:10], "zurueckgehalten": s["abschnitte"].get("zurueckgehalten", [])[:12], "gehalten": f["gehalten"][:20],
                "laufender_kernel": f["laufender_kernel"], "weitere_kernel": f["rueckfall_kernel"], "container": f["docker"]["laufend"], "live_restore": f["docker"]["live_restore"],
                "gpu_prozesse": ["%s %s MiB" % (a["prozess"], a["mib"]) for a in f["gpu"]["prozesse"] if (a["mib"] or 0) > 500][:4],
                "frei_gb_root": next((round(p["frei"] / 1024 ** 3) for p in f["platten"] if p["pfad"] == "/"), None), "paketlisten_alter_h": f["paketlisten_alter_h"],
                "dgx_version": f["dgx_version"], "laufzeit_tage": f["laufzeit_tage"], "luecken": f["luecken"]}

    # ------------------------------------------------------------------ Anzeige
    def agent_status(self, now=None):
        now = now or self.clock()
        out = {}
        for host, url in self.agents.items():
            c = self._ping.get(host)
            if not c or now - c["ts"] > 30:
                try:
                    d = self.fetch(url.rstrip("/") + "/health", 2)
                    c = {"ts": now, "ok": bool(d.get("ok")), "fehler": None}
                except Exception as e:  # noqa: BLE001
                    c = {"ts": now, "ok": False, "fehler": type(e).__name__}
                self._ping[host] = c
            out[host] = {"ok": c["ok"], "fehler": c["fehler"]}
        return out

    def view(self, now=None, rows=None):
        now = now or self.clock()
        rows = rows if rows is not None else self.store.guard_rows("offen")
        sig = {r["id"]: r["sig"] for r in rows}
        moeglich = {r["id"]: bool(self.plan_for(r["data"])) for r in rows}
        auftraege = []
        for a in self.store.wartung_list(("bestaetigt", "prueft", "plan", "fehler")):
            if a["finding_id"] not in sig:
                continue   # Befund inzwischen behoben: der Auftrag ist erledigt
            plan = json.loads(a["plan"]) if a.get("plan") else None
            age_h = (now - a["updated"]) / 3600 if a["status"] == "plan" else None
            auftraege.append({"id": a["id"], "befund": a["finding_id"], "host": a["host"], "art": a["art"], "status": a["status"], "angelegt": a["created"], "aktualisiert": a["updated"],
                              "fehler": a.get("fehler"), "plan": plan, "alter_h": round(age_h, 1) if age_h is not None else None,
                              "veraltet": bool(a["status"] == "plan" and (a.get("sig") != sig[a["finding_id"]] or age_h > self.stale_h))})
        return {"auftraege": auftraege, "moeglich": moeglich, "agenten": self.agent_status(now), "stufe": "Pruefen und planen (es wird nichts veraendert)"}


def build(cfg, store, guard, judge, log=print):
    wc = cfg.get("wartung") or {}
    if not wc.get("enabled") or not guard:
        return None
    return Wartung(store, guard, judge, wc, log=log)
