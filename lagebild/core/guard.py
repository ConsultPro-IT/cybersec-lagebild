"""Sicherheits-Waechter: Orchestrierung (Lauf, Gutachten, Meldungen, Facts fuer das Lagebild, Ansicht).

Ablauf eines Laufs (stuendlich, auch auf Knopfdruck): Versionen ermitteln -> Quellen abgleichen (guard_match, feste Mindestgrade)
-> Befunde speichern -> Guard-Modell bewertet neue/geaenderte Befunde (guard_judge) -> Meldungen (guard_notify) -> Facts fuer das Lagebild.
Das Modell senkt nie einen Mindestgrad; ausblenden kann nur der Betreiber ('nicht betroffen bestaetigen'), und die Bestaetigung gilt nur,
solange sich die Signatur des Befunds (Version, Lueckenliste, Fix, KEV-Status) nicht aendert.
"""
import datetime
import hashlib
import json
import threading
import time

from common import clean_text, fact, fmt_dauer
import guard_judge
import guard_ugos
from guard_match import Matcher, RANK
from guard_notify import message_crit, message_digest


def facts_hash(comp):
    return hashlib.sha1(json.dumps([comp.get("rolle"), comp.get("fakten")], ensure_ascii=False).encode()).hexdigest()[:8]


class Guard:
    def __init__(self, store, feeds, registry, inventory, versions, judge=None, notifier=None, clock=time.time, log=print):
        self.store, self.feeds, self.reg, self.inv, self.versions, self.judge, self.notifier, self.clock, self.log = store, feeds, registry, inventory, versions, judge, notifier, clock, log
        self.comps = {c["id"]: c for c in registry["komponenten"]}
        self.lock = threading.RLock()
        self.running = False
        self.last = {"ts": None, "dauer_s": None, "fehler": None, "notes": [], "llm": {}}
        self._status = {}
        self._versions = {}
        self._kev_date = ""
        self._kev = {}     # CISA-KEV-Eintraege des letzten Laufs (CVE -> Eintrag), Grundlage des Meldungsflusses im Kopf des Lagebilds
        self._wid = None   # Ergebnis des versionsgenauen BSI-Abgleichs (Matcher.wid_summary)
        self._ugos = None  # Ergebnis der UGOS-Update-Pruefung (Matcher.ugos)
        self.interval_s = None   # Takt des automatischen Laufs (setzt build() aus der Konfiguration); None = unbekannt
        self.next_auto = None    # wann der automatische Lauf ungefaehr wieder dran ist (setzt der Server nach jedem Takt)
        self.live = None         # guard_collect.LiveInventory: holt die Bestandsaufnahme vor jedem Lauf bei den Wartungs-Agenten; None = nur Momentaufnahmen von Hand

    # zeitkritische und billige Quellen, die der Knopf "Jetzt prüfen" frisch holt (CISA-Liste ausgenutzter Lücken, BSI-Meldungen);
    # die uebrigen bleiben im Zwischenspeicher (EPSS 12 Std., OSV 24 Std., GitHub 6 Std. ...), damit Abruflimits nicht reissen
    FRESH_ON_DEMAND = ("kev.json", "wid.xml")

    # ------------------------------------------------------------------ Lauf
    def run_once(self, now=None, fresh=False):
        now = now or self.clock()
        with self.lock:
            if self.running:
                return None
            self.running = True
        t0 = time.time()
        try:
            self.feeds.fresh = set(self.FRESH_ON_DEMAND) if fresh else set()
            if self.live:
                self.live.refresh()   # erst die Rechner neu lesen, dann abgleichen (Ausfall eines Rechners: seine letzte Aufnahme gilt, Fehler steht im Status)
            self.versions.start_run()
            vers = {c["id"]: self.versions.resolve(c) for c in self.reg["komponenten"]}
            snaps = self.inv.load()
            m = Matcher(self.feeds, self.reg, self.inv, clock=self.clock)
            findings = m.run(vers, snaps, now)
            acks = self.store.guard_acks()
            seen = set()
            for f in findings:
                seen.add(f["id"])
                self.store.guard_upsert(f, now)
            gone = self.store.guard_mark_gone(seen, now)
            llm_meta = self._assess(findings, acks)
            self._ugos_assess(m, llm_meta)
            self._notify(findings, acks, now)
            with self.lock:
                self._status, self._versions, self._kev_date, self._wid, self._ugos = m.status, vers, m.kev_date, m.wid_summary, m.ugos
                self._kev = dict(m.kev)
                self.last = {"ts": now, "dauer_s": round(time.time() - t0, 1), "fehler": None, "notes": m.notes[:10], "llm": llm_meta, "behoben": gone,
                             "fehler_quellen": {k: v["fehler"] for k, v in self.feeds.status.items() if v.get("fehler")}}
            self.feeds.prune()
            return findings
        except Exception as e:  # noqa: BLE001
            with self.lock:
                self.last = dict(self.last, fehler=clean_text("%s: %s" % (type(e).__name__, e), 200), ts=self.last.get("ts"))
            self.log("Waechter-Lauf fehlgeschlagen:", type(e).__name__, e)
            return None
        finally:
            self.feeds.fresh = set()
            with self.lock:
                self.running = False

    def takt(self, now=None):
        """Wie oft und wann wieder: Takt des automatischen Laufs (Sekunden), Restzeit bis zum naechsten, ob gerade einer laeuft."""
        now = now or self.clock()
        nxt, ts = self.next_auto, self.last.get("ts")
        return {"intervall_s": self.interval_s, "naechster_in_s": max(0, round(nxt - now)) if nxt else None, "laeuft": self.running,
                "letzter_vor_s": round(now - ts) if ts else None, "live": bool(self.live)}

    # ------------------------------------------------------------------ Guard-Modell
    def _assess(self, findings, acks):
        meta = {"calls": 0, "ms": 0, "fehler": None, "bewertet": 0, "probleme": []}
        if not self.judge:
            return meta
        rows = {r["id"]: r for r in self.store.guard_rows("offen")}
        todo = []
        for f in findings:
            if f["floor"] not in ("warn", "crit") and not f["kev"]:
                continue
            key = f["sig"] + ":" + facts_hash(self.comps.get(f["comp"], {}))
            if rows.get(f["id"], {}).get("llm_sig") != key:
                todo.append((f, key))
        if not todo:
            return meta
        res, prob, m = guard_judge.assess(self.judge, [f for f, _k in todo][:12], self.comps)
        keys = {f["id"]: k for f, k in todo}
        for fid, ev in res.items():
            self.store.guard_set_llm(fid, dict(ev, ts=self.clock()), keys[fid])
        meta.update({"calls": m["calls"], "ms": m["ms"], "fehler": m["fehler"], "bewertet": len(res), "probleme": prob[:5]})
        return meta

    # ------------------------------------------------------------------ UGOS: Zusammenfassung der Release Notes durch das Modell
    def _ugos_assess(self, m, meta):
        """Das Modell fasst die Release Notes der neuesten UGOS-Version zusammen (Zitate werden geprueft, die Regeln bleiben unberuehrt). Ergebnis je Notes-Text
        zwischengespeichert, damit nicht jeder Lauf das Modell ruft; ohne Modell oder bei Fehler bleibt `modell` leer."""
        u, notes = m.ugos, m.ugos_notes
        if not u or not notes or not self.judge:
            return
        key = hashlib.sha1(("%s|%s" % (notes["version"], notes["text"])).encode("utf-8", "replace")).hexdigest()[:16]
        try:
            cached = json.loads(self.store.kv_get("ugos_modell") or "{}")
        except ValueError:
            cached = {}
        if cached.get("key") == key and cached.get("res"):
            res, prob = cached["res"], cached.get("prob") or []
        else:
            res, prob, err = guard_ugos.assess_notes(self.judge, notes["version"], notes["text"])
            if err:
                meta["probleme"] = (meta.get("probleme") or []) + ["UGOS-Notes: " + err]
                return
            if res:
                self.store.kv_set("ugos_modell", json.dumps({"key": key, "res": res, "prob": prob}, ensure_ascii=False))
        if res:
            u["modell"] = dict(res, version=notes["version"], quelle=notes["quelle"], cves=notes["cves"], beanstandungen=prob[:3])

    # ------------------------------------------------------------------ Meldungen
    def _notify(self, findings, acks, now):
        if not self.notifier or not self.notifier.enabled:
            return
        rows = {r["id"]: r for r in self.store.guard_rows("offen")}
        digest = []
        for f in findings:
            r = rows.get(f["id"])
            if not r or (acks.get(f["id"]) and acks[f["id"]]["sig"] == f["sig"]) or r["notified_sig"] == f["sig"]:
                continue
            if f["floor"] == "crit":
                if self.notifier.send(message_crit(f, r["llm"])):
                    self.store.guard_set_notified(f["id"], f["sig"], now)
            elif f["floor"] == "warn":
                digest.append((f, r["llm"]))
        lt = time.localtime(now)
        today = time.strftime("%Y-%m-%d", lt)
        if digest and lt.tm_hour >= 8 and self.store.kv_get("guard_digest_day") != today:
            if self.notifier.send(message_digest(digest)):
                for f, _l in digest:
                    self.store.guard_set_notified(f["id"], f["sig"], now)
                self.store.kv_set("guard_digest_day", today)

    # ------------------------------------------------------------------ Bestaetigen
    def ack(self, fid, reason, now=None):
        now = now or self.clock()
        r = next((x for x in self.store.guard_rows("offen") if x["id"] == fid), None)
        if not r:
            return False, "Befund unbekannt oder nicht mehr offen"
        self.store.guard_ack_set(fid, r["sig"], clean_text(reason, 200), now)
        return True, ""

    def unack(self, fid):
        self.store.guard_ack_clear(fid)

    # ------------------------------------------------------------------ Facts fuer das Lagebild
    def facts(self, now=None):
        now = now or self.clock()
        out = []
        acks = self.store.guard_acks()
        for r in self.store.guard_rows("offen"):
            f = r["data"]
            acked = bool(acks.get(f["id"])) and acks[f["id"]]["sig"] == r["sig"]
            llm = r["llm"]
            detail = f.get("detail") or ""
            if llm:
                verdict = {"ja": "betrifft den Betrieb", "wahrscheinlich_nein": "wahrscheinlich nicht betroffen", "unklar": "Betroffenheit unklar"}[llm["betroffen"]]
                detail = ("Gutachten: %s%s. " % (verdict, (" (" + llm["bedingung"] + ")") if llm["bedingung"] else "")) + detail
            if f.get("fixed") and f["fix_available"]:
                detail += " Behoben in %s." % f["fixed"]
            if acked:
                detail = "Vom Betreiber als nicht betroffen bestätigt: %s" % acks[f["id"]]["reason"]
            step = (llm or {}).get("schritte", [""])[0] if llm and llm.get("schritte") else ""
            fa = fact(f["id"], f["titel"], "ok" if acked else f["floor"], clean_text(detail, 240), src="guard", group="Sicherheit", host="", kind="security",
                      desc=step or {"update": "Update einspielen", "isolieren": "Vom Netz trennen oder abschalten, bis ein Fix existiert", "ersetzen": "Auf unterstützte Version wechseln",
                                    "beobachten": "Beobachten", "haltemarkierung": "Haltemarkierung klären, dann updaten",
                                    "ugos_warten": "Auf das nächste UGOS-Update warten"}.get(f["aktion"], ""), tags=["sicherheit"] + (["kev"] if f["kev"] else []))
            fa["host_label"] = "Sicherheit"   # gemeinsame Beschriftung fuer Karten und Gruppen (kein Rechner-Kachel, da host leer)
            if f.get("ugos_cap"):
                fa["cap"] = "hint"   # das Lagebild-Modell darf diesen Befund nicht ueber 'Hinweis' anheben (der Betreiber kann bis zum UGOS-Update nichts aendern)
            if llm:
                fa["ctx"] = clean_text("Wächter-Gutachten: %s; Empfehlung %s; Dringlichkeit %d/5" % (llm["betroffen"].replace("_", " "), llm["empfehlung"], llm["dringlichkeit"]), 200)
            out.append(fa)
        out.append(self._meta_fact(now))
        return out

    def test_notify(self):
        """Testnachricht ueber den Meldekanal. -> (ok, Fehlertext ohne Zugangsdaten)."""
        n = self.notifier
        if not n or not n.enabled:
            return False, "Meldekanal nicht eingerichtet (telegram.json fehlt)"
        ok = n.send("Lagebild · Sicherheit: Testnachricht\nDer Meldekanal funktioniert.")
        return ok, "" if ok else (n.last_error or "unbekannter Fehler")

    def _meta_fact(self, now):
        ts = self.last.get("ts")
        bad = {k: v for k, v in (self.last.get("fehler_quellen") or {}).items() if v}
        if ts is None:
            return fact("meta:guard", "Sicherheits-Wächter", "hint", "noch kein Lauf", src="meta", group="Datenquellen", kind="meta")
        age = now - ts
        if self.last.get("fehler") or age > 6 * 3600:
            return fact("meta:guard", "Sicherheits-Wächter", "warn", "Lauf vor %s, Fehler: %s" % (fmt_dauer(age), self.last.get("fehler") or "überfällig"), src="meta", group="Datenquellen", kind="meta")
        if "CISA KEV" in bad or "OSV" in bad:
            return fact("meta:guard", "Sicherheits-Wächter", "warn", "Quelle nicht erreichbar: %s (Prüfung eingeschränkt)" % ", ".join(sorted(bad)), src="meta", group="Datenquellen", kind="meta")
        iv = ", automatisch alle %d Min." % round(self.interval_s / 60) if self.interval_s else ""
        return fact("meta:guard", "Sicherheits-Wächter", "ok", "Lauf vor %s%s%s" % (fmt_dauer(age), iv, ", Quellen mit Fehlern: " + ", ".join(sorted(bad)) if bad else ""), src="meta", group="Datenquellen", kind="meta")

    # ------------------------------------------------------------------ Ansicht
    def view(self, now=None):
        now = now or self.clock()
        acks = self.store.guard_acks()
        befunde = []
        for r in self.store.guard_rows("offen"):
            f = r["data"]
            acked = bool(acks.get(f["id"])) and acks[f["id"]]["sig"] == r["sig"]
            befunde.append({
                "id": f["id"], "titel": f["titel"], "komp": f["comp_name"], "host": f["host"], "quelle": f["quelle"], "floor": f["floor"], "kev": f["kev"], "epss": f.get("epss"),
                "sev": f.get("sev"), "installed": f.get("installed"), "fixed": f.get("fixed"), "fix_available": f["fix_available"], "aktion": f["aktion"], "cves": f["cves"][:12],
                "advisories": [{k: a.get(k) for k in ("id", "cve", "sev", "summary", "patched", "published", "url", "kev")} for a in f["advisories"][:8]], "detail": f.get("detail", ""),
                "url": f.get("url", ""), "images": f.get("images", [])[:6], "first_seen": r["first_seen"], "llm": r["llm"], "acked": acked, "ugos_cap": bool(f.get("ugos_cap")),
                "ack_reason": acks[f["id"]]["reason"] if acked else None, "ack_veraltet": bool(acks.get(f["id"])) and not acked})
        befunde.sort(key=lambda b: (b["acked"], -RANK[b["floor"]], not b["kev"], b["komp"]))
        cnt = {"crit": 0, "warn": 0, "hint": 0, "ack": 0}
        for b in befunde:
            if b["acked"]:
                cnt["ack"] += 1
            else:
                cnt[b["floor"]] += 1
        per_comp = {}
        for b in befunde:
            if not b["acked"]:
                per_comp[b["komp"]] = per_comp.get(b["komp"], 0) + 1
        comps = []
        for c in self.reg["komponenten"]:
            v, st = self._versions.get(c["id"], {}), self._status.get(c["id"], {})
            comps.append({"id": c["id"], "name": c["name"], "host": c.get("host"), "art": c.get("art"), "version": v.get("version"), "quelle": v.get("quelle"), "alter_s": v.get("alter_s"),
                          "neueste": st.get("neueste"), "update": st.get("update"), "eol": st.get("eol"), "hinweis": st.get("hinweis"), "befunde": per_comp.get(c["name"], 0)})
        quellen = [{"name": k, "ok": v.get("ok"), "fehler": v.get("fehler")} for k, v in sorted(self.feeds.status.items())]
        live = dict(self.live.status) if self.live else {}
        inv = [{"host": h["label"], "alter_s": now - h["ts"], "live": ({k: live[h.get("key")].get(k) for k in ("ok", "fehler", "zeilen")} if h.get("key") in live else None)}
               for h in self.inv.load().values()]
        n = self.notifier
        return {"ts": now, "lauf": self.last, "laeuft": self.running, "zaehler": cnt, "befunde": befunde, "komponenten": comps, "quellen": quellen, "inventar": inv,
                "kev_stand": self._kev_date, "melder": {"aktiv": bool(n and n.enabled), "fehler": n.last_error if n else None}, "takt": self.takt(now),
                "live_inventar": bool(self.live), "wid": self._wid, "ugos": self._ugos}

    # ------------------------------------------------------------------ Meldungsfluss (Kopf des Lagebilds, Reiter "Meine Geräte")
    HOST_NAME = {"nas": "NAS", "spark": "DGX Spark", "jetson": "Jetson", "gateway": "VPN-Gateway", "netz": "Netzgeräte"}
    HOST_ORDER = ("nas", "spark", "jetson", "gateway", "netz")

    def fluss_bereit(self):
        """Gibt es schon etwas zu zeigen? (nach einem Neustart erst, wenn der erste Lauf die KEV-Liste geholt hat); fuer den Knopf der Vollansicht in /api/view"""
        with self.lock:
            return bool(self.last.get("ts") and self._kev)

    def fluss(self, now=None, tage=35, einzeln=4):
        """Echte Meldungen der letzten `tage` Tage und wohin sie liefen, fuer die Animation im Kopf: CISA-KEV-Eintraege (je Produkt und Tag ein Ereignis,
        aeltere Eintraege ohne Bezug zum Bestand zu Sammelpaketen verdichtet, die letzten `einzeln` bleiben einzeln) und BSI-Meldungen je Produkt.
        Nichts davon ist geschaetzt: ein Treffer ist ein offener Befund mit dieser CVE oder eine Komponente mit passendem KEV-Stichwort; der Grad ist der
        Mindestgrad des Befunds ('ok' = betrifft dich nicht bzw. gepatcht). 'bewertet' = der Betreiber hat den Befund bestaetigt."""
        now = now or self.clock()
        with self.lock:
            kev, wid, vers = dict(self._kev), self._wid, dict(self._versions)
        if not self.last.get("ts") or not kev:
            return {"aus": True, "grund": "noch keine Prüfung"}
        acks = self.store.guard_acks()
        fs = []   # (Befund, bestaetigt, Begruendung)
        for r in self.store.guard_rows("offen"):
            f, a = r["data"], acks.get(r["data"]["id"])
            ok = bool(a) and a["sig"] == r["sig"]
            fs.append((f, ok, a["reason"] if ok else None))
        labels = {v: k for k, v in (self.reg.get("inventar_hosts") or {}).items()}

        namen = {c["name"]: c["host"] for c in self.reg["komponenten"] if c.get("host")}

        def hosts_in(text):   # Rechner-Bezeichnungen der Bestandsaufnahme ("NAS (UGOS) (Host)") und Komponentennamen ("PHP (Wiki-Image)")
            text = text or ""
            return {k for lab, k in labels.items() if lab in text} | {h for n, h in namen.items() if n in text}
        by_cve = {}
        for f, ok, why in fs:
            for c in f.get("cves") or []:
                by_cve.setdefault(c, []).append((f, ok, why))
        comp_kw = []
        for c in self.reg["komponenten"]:
            kws = [k.lower() for k in c.get("kev", [])] or (["linux kernel"] if c.get("art") == "kernel" else [])
            if kws:
                comp_kw.append((c, kws))
        rank = {"ok": 0, "hint": 1, "warn": 2, "crit": 3}

        def treffer(cve, e):
            name = ("%s %s" % (e.get("vendorProject", ""), e.get("product", ""))).lower()
            hits = by_cve.get(cve)
            if hits:
                f, ok, why = max(hits, key=lambda h: RANK.get(h[0]["floor"], 0))
                ziele = set([f["host"]] if f.get("host") in labels.values() else []) | hosts_in(f.get("detail"))
                comp = self.comps.get(f.get("comp"))
                if not ziele and comp and comp.get("host"):
                    ziele = {comp["host"]}
                text = (why or clean_text(f["titel"], 150)) + (" Von dir bewertet." if ok and why else "")
                return f["floor"] if f["floor"] in rank else "hint", ok, sorted(ziele), text
            for c, kws in comp_kw:
                if any(k in name for k in kws):
                    v = (vers.get(c["id"]) or {}).get("version")
                    return "ok", False, [c["host"]] if c.get("host") else [], "Bei dir läuft %s%s; der Wächter findet dafür keine offene ausgenutzte Lücke." % (c["name"], " " + str(v) if v else "")
            return None
        lim = (datetime.date.fromtimestamp(now) - datetime.timedelta(days=tage)).isoformat()
        gruppen = {}
        for cve, e in kev.items():
            d = e.get("dateAdded") or ""
            if d >= lim:
                g = gruppen.setdefault((d, e.get("vendorProject", ""), e.get("product", "")), {"cves": [], "t": []})
                g["cves"].append(cve)
                t = treffer(cve, e)
                if t:
                    g["t"].append(t)

        def kurz(d):
            return d[8:10] + "." + d[5:7] + "."
        items = []
        for (d, vendor, prod), g in sorted(gruppen.items()):
            n = len(g["cves"])
            kennung = (sorted(g["cves"])[0] if n == 1 else "%d Einträge" % n) + " (CISA KEV)"
            if g["t"]:
                best = max(g["t"], key=lambda t: rank[t[0]])
                bewertet = any(t[0] != "ok" for t in g["t"]) and all(t[1] for t in g["t"] if t[0] != "ok")
                items.append({"d": d, "ind": True, "art": "einzeln", "quelle": "kev", "titel": "%s · %s" % (vendor, prod), "zeit": kurz(d), "kennung": kennung, "zahl": n,
                              "ziele": sorted({z for t in g["t"] for z in t[2]}), "urteil": best[0], "bewertet": bewertet, "text": best[3]})
            else:
                items.append({"d": d, "ind": False, "art": "einzeln", "quelle": "kev", "titel": "%s · %s" % (vendor, prod), "zeit": kurz(d), "kennung": kennung, "zahl": n,
                              "ziele": [], "urteil": "grau", "bewertet": False, "text": "%s steht nicht in deinem Bestand." % ("%s %s" % (vendor, prod)).strip()})
        frei = [i for i in items if not i["ind"]]
        for i in (frei[-einzeln:] if einzeln else []):
            i["ind"] = True
        ereignisse, buendel = [], []

        def flush():
            if buendel:
                z = sum(b["zahl"] for b in buendel)
                a, b = buendel[0]["d"], buendel[-1]["d"]
                ereignisse.append({"art": "buendel", "quelle": "kev", "titel": "%d weitere Einträge" % z if z != 1 else "1 weiterer Eintrag", "zeit": kurz(a) + ("" if a == b else "–" + kurz(b)),
                                   "zahl": z, "ziele": [], "urteil": "grau", "bewertet": False, "text": "Keiner davon betrifft Software in deinem Netz."})
                buendel.clear()
        for i in items:
            if i["ind"]:
                flush()
                ereignisse.append({k: v for k, v in i.items() if k not in ("d", "ind")})
            else:
                buendel.append(i)
        flush()
        for p in (wid or {}).get("produkte", []):
            alle = (p.get("betroffen") or []) + (p.get("unklar") or []) + (p.get("nicht_betroffen") or [])
            if not p.get("gemerkt") or not alle:
                continue
            fnd = next(((f, ok, why) for f, ok, why in fs if (f.get("titel") or "").startswith("BSI/CERT-Bund · %s:" % p["name"])), None)
            offen = bool(p.get("betroffen") or p.get("unklar"))
            if fnd:
                text = (fnd[2] + " Von dir bewertet.") if fnd[1] and fnd[2] else clean_text(fnd[0].get("detail") or fnd[0]["titel"], 150)
            else:
                text = "Die Meldungen betreffen die installierten Versionen nicht."
            ereignisse.append({"art": "einzeln", "quelle": "bsi", "titel": "%s (BSI/CERT-Bund)" % p["name"], "zeit": "30 Tage", "kennung": "%d Meldung%s" % (p["gemerkt"], "" if p["gemerkt"] == 1 else "en"),
                               "zahl": p["gemerkt"], "ziele": sorted(hosts_in(" ".join(x["wo"] for x in alle))), "urteil": "hint" if offen and fnd else "ok",
                               "bewertet": bool(fnd and fnd[1]), "text": text})
        ereignisse = ereignisse[:40]
        gesehen = sum(e["zahl"] for e in ereignisse)
        fremd = sum(e["zahl"] for e in ereignisse if e["urteil"] == "grau")
        offen_n = sum(e["zahl"] for e in ereignisse if e["urteil"] not in ("grau", "ok") and not e["bewertet"])
        hosts, was = {}, {}
        for c in self.reg["komponenten"]:
            if c.get("host"):
                hosts[c["host"]] = hosts.get(c["host"], 0) + 1
                was.setdefault(c["host"], []).append([c["name"], (vers.get(c["id"]) or {}).get("version")])   # Vollansicht: was dort laeuft, mit gelesener Version
        order = [h for h in self.HOST_ORDER if h in hosts] + sorted(h for h in hosts if h not in self.HOST_ORDER)
        geraete = [{"id": h, "name": self.HOST_NAME.get(h) or (self.reg.get("inventar_hosts") or {}).get(h) or h, "komp": hosts[h],
                    "namen": sorted(was[h], key=lambda x: x[0].lower())[:40]} for h in order][:6]
        return {"aus": False, "stand": self.last["ts"], "von": lim, "bis": datetime.date.fromtimestamp(now).isoformat(), "komponenten": len(self.reg["komponenten"]), "gesehen": gesehen,
                "fremd": fremd, "passend": gesehen - fremd, "offen": offen_n, "geraete": geraete, "ereignisse": ereignisse}


def build(cfg, store, core_dir, judge=None, log=print):
    """Baut den Waechter aus der Konfiguration. Verzeichnis fuer Inventar, Zwischenspeicher und telegram.json:
    Umgebungsvariable GUARD_DIR, sonst cfg['guard']['dir'], sonst /data/guard."""
    import os

    from guard_inventory import Inventory, Versions
    from guard_notify import Notifier
    from guard_sources import Feeds
    gc = cfg.get("guard") or {}
    base = os.environ.get("GUARD_DIR") or gc.get("dir") or "/data/guard"
    # Standort (Buero): eigenes Register (`guard.registry`), eigene Rechner-Agenten, keine Startwerte des Heimnetzes
    reg_path = gc.get("registry") or os.path.join(core_dir, "guard_registry.json")
    with open(reg_path, encoding="utf-8") as f:
        reg = json.load(f)
    seed = gc.get("seed") if gc.get("registry") else os.path.join(core_dir, "guard_seed")
    from guard_sources import configure
    configure(user_agent=gc.get("user_agent"), private_hosts=gc.get("private_hosts"))
    inv = Inventory(os.path.join(base, "inventar"), reg["inventar_hosts"], seed_dir=seed)
    extra = {"fritz_url": gc["fritz_url"]} if gc.get("fritz_url") else {}
    vers = Versions(inv, wlan_url=(cfg.get("sources") or {}).get("wlan"), prometheus=gc.get("prometheus", "http://prometheus:9090"),
                    docker_proxy=gc.get("docker_proxy", "http://docker-proxy:2375"), **extra)
    g = Guard(store, Feeds(cache_dir=os.path.join(base, "cache")), reg, inv, vers, judge=judge,
              notifier=Notifier(os.path.join(base, "telegram.json")), log=log)
    g.interval_s = gc.get("interval_s", 3600)
    agents = gc.get("inventory_agents") or (cfg.get("wartung") or {}).get("agents") or {}   # Buero: Messagenten (GET /inventar), Heim: Wartungs-Agenten
    if gc.get("live_inventory", True) and agents:   # Bestandsaufnahme vor jedem Lauf live bei den Agenten holen (abschaltbar: "live_inventory": false)
        from guard_collect import LiveInventory
        g.live = LiveInventory(inv.dir, agents, timeout_s=gc.get("live_timeout_s", 300), log=log)
    return g
