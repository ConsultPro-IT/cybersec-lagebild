#!/usr/bin/env python3
"""Lagebild-Kern: sammelt, bewertet (Regeln + LLM), liefert /api/view.

Drei Threads: Sammler (alle 30 s), Urteil (alle 10 min oder bei wesentlicher Aenderung), Pflege (stuendlich).
Nur Standardbibliothek. Die Oberflaeche liest nur /api/view; Rueckmeldungen kommen per POST /api/feedback.
"""
import json
import os
import re
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ask  # noqa: E402
import learn  # noqa: E402
import memory  # noqa: E402
import patterns  # noqa: E402
import report  # noqa: E402
import wirkung  # noqa: E402
from common import clean_text, fact, fmt_dauer, load_config, rank  # noqa: E402
from discovery import KIND_LABEL, Discovery, NullDiscovery  # noqa: E402
from judge import Judge, build_snapshot, validate  # noqa: E402
from sources import Sources, probe_tcp  # noqa: E402
from store import Store  # noqa: E402
from view import compose_view, ops_detail, widget_ids  # noqa: E402

_WID = re.compile(r"^[a-z0-9:_.-]{1,40}$")


def clean_layout(l):
    """Gespeicherte Anordnung pruefen: nur bekannte Spalten, nur harmlose Kennungen, begrenzte Laenge."""
    if not isinstance(l, dict):
        return None
    ok_id = lambda i: isinstance(i, str) and _WID.match(i)
    out, seen = {"v": 1, "cols": {}, "hidden": [], "collapsed": [], "flat": None}, set()
    as_list = lambda x: x if isinstance(x, list) else []
    cols = l.get("cols") if isinstance(l.get("cols"), dict) else {}
    for col in ("main", "mid", "side", "extra", "extra2"):
        if col in ("extra", "extra2") and col not in cols:
            continue   # aeltere Anordnung ohne vierte oder fuenfte Spalte bleibt so; die Oberflaeche setzt die kleinen Karten dort ein
        ids = []
        for i in as_list(cols.get(col))[:40]:
            if ok_id(i) and i not in seen:
                ids.append(i)
                seen.add(i)
        out["cols"][col] = ids
    out["hidden"] = [i for i in as_list(l.get("hidden"))[:40] if ok_id(i)]
    out["collapsed"] = [i for i in as_list(l.get("collapsed"))[:40] if ok_id(i)]   # zugeklappte Karten (nur Kopfzeile sichtbar)
    if isinstance(l.get("flat"), list):
        out["flat"] = [i for i in l["flat"][:60] if ok_id(i)]
    return out


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


class Lagebild:
    def __init__(self, cfg, store, sources, discovery, judge, guard=None, wartung=None, exposure=None, weltlage=None):
        self.cfg, self.store, self.sources, self.discovery, self.judge = cfg, store, sources, discovery, judge
        self.exposure = exposure   # Angriffsflaeche: Soll-Ist und Anmeldepruefung (exposure.py); None = aus
        self.weltlage = weltlage   # Weltkarte der Angriffe der letzten Stunde (weltlage.py, braucht die lokale Ortungsdatei); None = aus
        self.guard = guard   # Sicherheits-Waechter (guard.py); None = aus
        self.wartung = wartung   # Wartungsauftraege (wartung.py, Stufe 1: pruefen und planen); None = aus
        self.lock = threading.RLock()
        self.facts, self.since, self.cands, self.devices, self.dsum, self.advice = [], {}, [], [], {}, []
        self.speed_hist = []
        self.ops_raw = None
        self.dirty = False
        self.force = False
        self.judged_sig = None
        self.fail_count = 0
        self.last_try = 0.0
        self.last_error = None
        self.judgement = None
        jl = store.last_judgement(True)
        if jl:
            try:
                jl["sig"] = json.loads(jl["sig"]) if jl.get("sig") else None
            except ValueError:
                jl["sig"] = None
            self.judgement = jl
        self.started = time.time()
        self.presence = patterns.Presence(store)
        self.asker = ask.Asker(self)
        self.rules = store.rules_list()
        self.last_learn = 0.0
        self._report_busy = False

        def endpoint(host):   # Endgeraete (Laptop, Handy, Drucker ...) duerfen aus sein: laengere Karenzzeit, seltenere Pruefung
            c = self.discovery.device_context(host, time.time())
            return bool(c and c["endpoint"])
        self.sources.grace_for = lambda host: 600 if endpoint(host) else 180
        self.sources.every_for = lambda host: 300 if endpoint(host) else 20

    # ------------------------------------------------------------------ Sammeln
    def collect_once(self, now=None):
        now = now or time.time()
        c = self.sources.collect(now)
        facts = c["facts"]
        dismissed = {r["target"] for r in self.store.active_feedback(now) if r["kind"] == "cand_dismiss"}
        dfacts, cands, devices, dsum = self.discovery.update(now, self.sources.svc_names, self.store.watch_list(now), dismissed)
        facts += dfacts
        if self.exposure:
            self.exposure.update(now)   # Pruefdurchlauf im Hintergrund, alle 30 Min.; hier nur die fertigen Messpunkte holen
            have = {f["id"] for f in dfacts}
            # ein neuer Port meldet schon die Basislinie ("net:port:..."), dann nicht ein zweites Mal als "unerwartet"
            facts += [f for f in self.exposure.facts(now) if not (f["id"].startswith("exp:extra:") and "net:port:" + f["id"][len("exp:extra:"):] in have)]
        if self.guard:
            facts += self.guard.facts(now)   # Befunde des Waechters laufen wie alle Messpunkte durch Regeln, Urteil und Rueckstellungen
        self.rules = self.store.rules_list()
        cands = learn.filter_candidates(cands, self.rules, self._cand_kind)
        self._contextualize(facts, now)
        learn.apply_mutes(facts, self.rules)   # nur angenommene Regeln; nie auf Stoerungen
        learn.apply_reminders(self.store, facts, self.rules, now)   # Wochen-Erinnerungen: ausblenden/einblenden im Takt
        self._record_presence(now)
        if now - self.last_learn >= 600:
            self.last_learn = now
            learn.detect(self.store, now, facts)
        facts.append(self._llm_fact(now))
        since = self.store.update_states(facts, now)
        with self.lock:
            self.facts, self.since, self.cands, self.devices, self.dsum, self.advice = facts, since, cands, devices, dsum, c["advice"]
            self.speed_hist = c.get("speed_hist", [])
            self.ops_raw = c.get("ops_raw") or self.ops_raw
        return facts

    def refresh_guard(self, now=None):
        """Tauscht die Wächter-Befunde in der aktuellen Faktenliste aus (nach einem Lauf oder einer Bestätigung), ohne auf den nächsten Sammeltakt zu warten."""
        if not self.guard:
            return
        now = now or time.time()
        gf = self.guard.facts(now)
        learn.apply_mutes(gf, self.rules)
        learn.apply_reminders(self.store, gf, self.rules, now)
        with self.lock:
            keep = [f for f in self.facts if f.get("src") != "guard" and f["id"] != "meta:guard"]
            for f in gf:
                self.since.setdefault(f["id"], now)
            self.facts = keep + gf
            self.dirty = True

    def guard_view(self, now=None):
        if not self.guard:
            return {"aus": True}
        now = now or time.time()
        v = self.guard.view(now)
        if self.wartung:
            w = self.wartung.view(now)
            v["wartung"] = {"auftraege": w["auftraege"], "agenten": w["agenten"], "stufe": w["stufe"]}
            for b in v["befunde"]:
                b["wartung_moeglich"] = bool(w["moeglich"].get(b["id"]))
        return v

    def _cand_kind(self, c):
        host = (c.get("spec") or {}).get("host")
        ctx = self.discovery.device_context(host, time.time()) if host else None
        return ctx["kind"] if ctx else None

    def _record_presence(self, now):
        rows = self.store.q("SELECT mac,ip,last_seen,acked,ignored,private_mac FROM devices")
        self.presence.record(rows, getattr(self.discovery, "_alive", set()), now)

    def _contextualize(self, facts, now):
        """Prueffakten ein Geraeteprofil mitgeben (Art, im Netz?, Endgeraet oder Infrastruktur). Bei Endgeraeten gilt ein nicht
        antwortender Port nur als Hinweis: ein Laptop darf zugeklappt sein. Infrastruktur bleibt Warnung."""
        for f in facts:
            host = f.get("target")
            c = self.discovery.device_context(host, now) if host else None
            if not c:
                continue
            seen = "im Netz sichtbar" if c["alive"] else ("nicht im Netz, zuletzt vor %s" % fmt_dauer(now - c["last_seen"]) if c["last_seen"] else "nicht im Netz")
            f["ctx"] = clean_text("%s (%s), %s; %s" % (c["name"], KIND_LABEL.get(c["kind"], "Geraet"), seen, "Endgeraet: darf ausgeschaltet oder im Ruhezustand sein"
                                                        if c["endpoint"] else "Infrastruktur: soll immer erreichbar sein"), 220)
            if c["endpoint"]:
                f["tags"] = list(f.get("tags", [])) + ["endgeraet"]
                if f["floor"] == "warn":
                    f["floor"] = "hint"
                    f["detail"] = clean_text(f["detail"] + " \u00b7 Endgeraet, vermutlich aus oder im Ruhezustand", 240)
                exp = patterns.expectation(self.store, c.get("mac"), now) if not c["alive"] else None
                if exp:   # Wochenprofil: zu dieser Uhrzeit ist das Geraet ueblicherweise (nicht) im Netz
                    f["ctx"] = clean_text(f["ctx"] + "; um diese Uhrzeit ist es ueblicherweise %s (Profil aus %d Proben)" % (
                        "nicht im Netz" if exp["urteil"] == "meist aus" else "im Netz" if exp["urteil"] == "meist da" else "mal da, mal weg", exp["n"]), 320)
                    if exp["urteil"] == "meist aus" and f["floor"] == "hint":
                        f["floor"] = "ok"
                        f["detail"] = clean_text(f["detail"] + " \u00b7 um diese Uhrzeit ueblicherweise aus", 240)

    def _llm_fact(self, now):
        jl = self.judgement
        stale = self.cfg["llm"]["stale_s"]
        if jl is None:
            return fact("meta:llm", "KI-Urteil (Spark)", "hint", "noch kein Urteil vorhanden" + (" (%s)" % self.last_error if self.last_error else ""),
                        src="meta", group="Datenquellen", kind="meta")
        age = now - jl["ts"]
        if age > stale:
            return fact("meta:llm", "KI-Urteil (Spark)", "warn", "letztes Urteil vor %s%s; die Anzeige faellt auf die Regeln zurueck" % (
                fmt_dauer(age), " (%s)" % self.last_error if self.last_error else ""), src="meta", group="Datenquellen", kind="meta")
        return fact("meta:llm", "KI-Urteil (Spark)", "ok", "Urteil vor %s" % fmt_dauer(age), src="meta", group="Datenquellen", kind="meta")

    # ------------------------------------------------------------------ Urteilen
    def signature(self):
        with self.lock:
            sig = [(f["id"], f["floor"]) for f in self.facts if rank(f["floor"]) >= 2]
            sig += [("cand", c["id"]) for c in self.cands]
            sig += [(f["id"], "new") for f in self.facts if f["kind"] == "newdevice"]
        return sorted(sig)

    def judge_due(self, now):
        with self.lock:
            if not self.facts:
                return None
            gap = now - self.last_try
            backoff = min(60 * (2 ** (self.fail_count - 1)), 600) if self.fail_count else 0   # 60, 120, 240 ... max. 600 s
            if self.force and gap >= 5:
                return "manuell"
            if gap < max(backoff, 5):
                return None
            if self.dirty and gap >= 20:
                return "rueckmeldung"
            last_ok = self.judgement["ts"] if self.judgement else None
            if last_ok is None or now - last_ok >= self.cfg["llm"]["interval_s"]:
                return "takt"
            if self.signature() != self.judged_sig and gap >= self.cfg["llm"]["min_gap_s"]:
                return "aenderung"
        return None

    def prefs(self, now):
        names = {f["id"]: f["name"] for f in self.facts}
        out = []
        for r in self.store.active_feedback(now):
            if r["kind"] == "pin":
                out.append({"fact_id": r["target"], "name": names.get(r["target"], r["target"]), "aktion": "als wichtig markiert"})
            elif r["kind"] == "cand_dismiss":
                out.append({"kandidat_id": r["target"], "aktion": "als Kandidat verworfen"})
        return out

    def judge_once(self, trigger, now=None):
        now = now or time.time()
        with self.lock:
            facts, since, cands, devices, advice = list(self.facts), dict(self.since), list(self.cands), list(self.devices), list(self.advice)
            sig = self.signature()
            prev, prev_val, prev_sig, prev_ts = None, None, None, 0
            if self.judgement and self.judgement.get("output"):
                lg = self.judgement["output"]["lage"]
                prev = {"stufe": lg["stufe"], "vor": fmt_dauer(now - self.judgement["ts"])}   # bewusst ohne Titel: kein Anker fuer den neuen Text
                prev_val, prev_sig, prev_ts = self.judgement["output"], self.judgement.get("sig"), self.judgement["ts"]
            self.last_try, self.force, self.dirty = now, False, False
        first = self.store.kv_get("first_start")
        if first is None:
            first = self.started
            self.store.kv_set("first_start", first)
        notes = memory.relevant(self.store, facts, devices)
        rcs = self.store.rc_list(now)
        hidden = {r["target"] for r in self.store.active_feedback(now) if r["kind"] == "snooze"}
        shown = [f for f in facts if f["id"] not in hidden]   # was der Betreiber zurueckgestellt hat, sieht das Modell nicht (sonst steht es weiter in der Lage)
        extra = {"systemstand": {"laeuft_seit": fmt_dauer(now - self.started), "lernphase": (now - first) < 86400,
                                 "zurueckgestellt_vom_betreiber": len(facts) - len(shown)},
                 "wissen": memory.wissen_for_prompt(notes),
                 "regelkandidaten": [{"kandidat_id": r["id"], "titel": r["title"], "beleg": r["evidence"]} for r in rcs[:6]]}
        widgets = widget_ids(facts)
        snap = build_snapshot(now, shown, since, self.store, self.cfg, cands, self.prefs(now), prev, advice,
                              self.store.transitions_since(now - 86400), devices, extra, widgets)
        by_id = {f["id"]: f for f in facts if f["floor"] != "off"}
        try:
            obj, meta = self.judge.call(snap)
            val, problems = validate(obj, by_id, {c["id"]: c for c in cands}, widgets, [r["id"] for r in rcs])
        except Exception as e:  # noqa: BLE001
            err = clean_text("%s: %s" % (type(e).__name__, e), 200)
            self.store.save_judgement(now, False, trigger, None, None, None, None, err, snap, None)
            with self.lock:
                self.fail_count += 1
                self.last_error = err
            log("Urteil fehlgeschlagen:", err)
            return False
        made, pr = memory.propose_from_llm(self.store, val["notizen"], facts, devices, now)
        problems += pr
        sigs = memory.signatures(val, by_id, shown, self.store.notes_version())   # Fingerabdruck nur ueber das, was das Modell gesehen hat
        reused = 0 if trigger == "manuell" else memory.stabilize(val, sigs, prev_val, prev_sig, prev_ts, now)
        err = "; ".join(problems[:5]) or None
        self.store.save_judgement(now, True, trigger, meta["model"], meta["latency_ms"], meta["ptok"], meta["ctok"], err, snap, val,
                                  len(problems), reused, json.dumps(sigs))
        with self.lock:
            self.judgement = {"ts": now, "ok": 1, "output": val, "model": meta["model"], "latency_ms": meta["latency_ms"],
                              "prompt_tokens": meta["ptok"], "completion_tokens": meta["ctok"], "error": err, "sig": sigs}
            self.judged_sig, self.fail_count, self.last_error = sig, 0, None
        self._auto_accept(val, cands, now)
        log("Urteil ok (%s): %d Karten, %d Anhebungen, %d Vorschlaege, %d ms, %s Token%s%s%s" % (
            trigger, len(val["karten"]), len(val["anhebungen"]), len(val["vorschlaege"]), meta["latency_ms"], meta["ptok"],
            ", Beanstandungen: %d" % len(problems) if problems else "", ", %d Teile wiederverwendet" % reused if reused else "",
            ", %d Notizvorschlag" % made if made else ""))
        return True

    def _auto_accept(self, val, cands, now):
        days = self.cfg["candidates"].get("auto_accept_days", 0)
        if not days:
            return
        by = {c["id"]: c for c in cands}
        for v in val["vorschlaege"]:
            c = by.get(v["kandidat_id"])
            if c and v["dringlichkeit"] >= 4 and c["type"] == "watch_tcp":
                self.store.watch_add(c["id"].replace("cand:", "w:"), "tcp", c["spec"], c["label"], now, now + days * 86400, "ki", v["begruendung"])

    # ------------------------------------------------------------------ Ansicht
    def view(self, now=None):
        now = now or time.time()
        with self.lock:
            facts, since, cands, devices, dsum, advice = list(self.facts), dict(self.since), list(self.cands), list(self.devices), dict(self.dsum), list(self.advice)
            judgement = self.judgement
            lt = self.last_try
            jinfo = {"error": self.last_error, "model": self.judge._model, "last_try_ago_s": round(now - lt) if lt else None}
            if judgement:
                jinfo["next_in_s"] = max(0, round(judgement["ts"] + self.cfg["llm"]["interval_s"] - now))
        fb = self.store.active_feedback(now)
        extra = {"speed_hist": list(self.speed_hist), "layout": self.store.kv_get("layout"), "judgements": self.store.judgements(24), "ops_raw": self.ops_raw}
        v = compose_view(now, facts, since, judgement, jinfo, fb, cands, devices, dsum,
                         self.store.transitions_since(now - 86400), self.store, self.cfg, advice, extra)
        v["started"] = self.started
        v["memory"] = self.memory_view(now)
        v["bericht"] = self.report_brief(now)
        if self.exposure:
            v["angriff"] = self.exposure.summary(now)   # Kachel "Angriffsfläche" mit kleiner Weltkarte; ohne Angabe (Büro) bleibt Kachel und Knopf aus
        if self.guard:
            v["guard_takt"] = self.guard.takt(now)   # Startseite: Knopf "Sicherheit neu prüfen" und "nächste Prüfung in …"
        if self.weltlage:
            v["welt"] = self.weltlage.summary(now)   # Kopf: Reiter "Welt" erscheint nur, wenn es Daten gibt
        if self._fluss_cfg() is not None:
            v["fluss"] = {"an": self.guard.fluss_bereit()}   # dito "Meine Geräte"; beides zusammen entscheidet, ob schmale Fenster den Knopf zur Vollansicht bekommen
        return v

    def memory_view(self, now):
        jl = self.judgement
        comments = {c["kandidat_id"]: c["begruendung"] for c in ((jl or {}).get("output") or {}).get("regelvorschlaege", [])}
        notes = sorted(self.store.notes_list(), key=lambda n: (n["status"] != "vorschlag", -n["updated"]))   # Vorschlaege zuerst
        return {
            "notes": [{"id": n["id"], "subject": n["subject"], "label": memory.subject_label(n["subject"]), "text": n["text"], "source": n["source"],
                       "status": n["status"], "reason": n["reason"], "ts": n["updated"]} for n in notes[:40]],
            "rules": [{"id": r["id"], "text": r["reason"] or learn.rule_text(r), "detail": learn.rule_detail(self.store, r, now), "ts": r["ts"], "source": r["source"]} for r in self.rules[:30]],
            "candidates": [{"id": r["id"], "title": r["title"], "evidence": r["evidence"], "ki": comments.get(r["id"]), "type": r["type"]}
                           for r in self.store.rc_list(now)[:8]],
        }

    def report_brief(self, now):
        r = self.store.report_get()
        if not r or not r["output"]:
            return {"busy": self._report_busy, "last": None}
        o = r["output"]
        return {"busy": self._report_busy, "last": {"id": r["id"], "ts": r["ts"], "kind": r["kind"], "titel": o["titel"], "zusammenfassung": o["zusammenfassung"],
                                                    "vorfaelle": len(o["vorfaelle"]), "auffaellig": len(o["auffaellig"]), "empfehlungen": len(o["empfehlungen"]),
                                                    "age_s": round(now - r["ts"])}}

    # ------------------------------------------------------------------ Detailansichten
    def ops_view(self, now=None):
        with self.lock:
            raw = self.ops_raw
        return ops_detail(raw, now or time.time())

    def network_view(self, now=None):
        now = now or time.time()
        v = self.discovery.detail(now, self.sources.svc_names, self.store.watch_list(now))
        if self.exposure:
            v["exposure"] = self.exposure.view(now)
        return v

    def exposure_view(self, now=None):
        return self.exposure.view(now or time.time()) if self.exposure else {"aus": True}

    def _fluss_cfg(self):
        fc = self.cfg.get("fluss")   # nur mit Eintrag `fluss` in der Konfiguration (Heimnetz); im Buero bleibt der Kopf wie er war
        return fc if self.guard and fc is not None and fc.get("enabled") is not False else None

    def fluss_view(self, now=None):
        """Kopf, Reiter "Meine Geräte": echte Meldungen der letzten Wochen und wohin sie liefen (nur lesend, aus dem Stand des Waechters)."""
        fc = self._fluss_cfg()
        if fc is None:
            return {"aus": True, "grund": "nicht eingerichtet"}
        return self.guard.fluss(now or time.time(), tage=int(fc.get("tage", 35)))

    def weltlage_view(self, now=None):
        return self.weltlage.view(now or time.time()) if self.weltlage else {"aus": True, "grund": "nicht eingerichtet"}

    # ------------------------------------------------------------------ Rueckmeldungen
    def handle_feedback(self, body, now=None):
        now = now or time.time()
        kind = body.get("kind")
        with self.lock:
            by_id = {f["id"]: f for f in self.facts if f["floor"] != "off"}
            cands = {c["id"]: c for c in self.cands}
        ids = [i for i in (body.get("fact_ids") or [])[:40] if isinstance(i, str) and i in by_id]
        ev = self.store.log_event
        if kind in ("pin", "unpin", "snooze", "unsnooze"):
            if not ids:
                return {"ok": False, "error": "keine gueltige Meldung"}
            hours = body.get("hours", 24)
            hours = hours if isinstance(hours, (int, float)) and hours > 0 else 24
            for i in ids:
                if kind in ("pin", "snooze"):
                    ev(kind, i, {"name": by_id[i]["name"], "floor": by_id[i]["floor"], "hours": hours}, now)
                if kind == "pin":
                    self.store.add_feedback("pin", i, None, "", now)
                elif kind == "unpin":
                    self.store.clear_feedback("pin", i)
                elif kind == "unsnooze":
                    self.store.clear_feedback("snooze", i)
                else:  # Stoerungen duerfen nur kurz, Warnungen laenger, Hinweise lange zurueckgestellt werden
                    r = rank(by_id[i]["floor"])
                    cap = 4 if r >= 3 else 24 * 30 if r == 2 else 24 * 90
                    self.store.add_feedback("snooze", i, now + min(hours, cap) * 3600, clean_text(body.get("note"), 120), now)
        elif kind == "cand_accept":
            c = cands.get(body.get("id"))
            if not c:
                return {"ok": False, "error": "Kandidat unbekannt"}
            self.store.watch_add(c["id"].replace("cand:", "w:"), "tcp", c["spec"], c["label"], now, None, "user", "")
            ev("cand_accept", c["id"], {"label": c["label"], "port": c["spec"].get("port"), "kind": self._cand_kind(c)}, now)
        elif kind == "cand_dismiss":
            if not isinstance(body.get("id"), str):
                return {"ok": False, "error": "id fehlt"}
            c = cands.get(body["id"])
            port = (c["spec"].get("port") if c else None) or (int(body["id"].rsplit(":", 1)[1]) if body["id"].rsplit(":", 1)[-1].isdigit() else None)
            ev("cand_dismiss", body["id"], {"label": c["label"] if c else "", "port": port, "kind": self._cand_kind(c) if c else None}, now)
            self.store.add_feedback("cand_dismiss", body["id"], now + self.cfg["candidates"]["dismiss_days"] * 86400, "", now)
        elif kind == "watch_remove":
            if isinstance(body.get("id"), str):
                self.store.watch_remove(body["id"])
                ev("watch_remove", body["id"], {}, now)
        elif kind == "dev_ack" and isinstance(body.get("mac"), str):
            self.discovery.ack_device(body["mac"], clean_text(body.get("label"), 60) or None)
            ev("dev_ack", body["mac"], {"label": clean_text(body.get("label"), 60)}, now)
        elif kind == "dev_ignore" and isinstance(body.get("mac"), str):
            self.discovery.ignore_device(body["mac"])
            ev("dev_ignore", body["mac"], {}, now)
        elif kind == "port_ack" and isinstance(body.get("ip"), str) and isinstance(body.get("port"), int):
            self.discovery.ack_port(body["ip"], body["port"], now)
            ev("port_ack", body["ip"], {"port": body["port"]}, now)
        elif kind == "note_add":
            nid, err = memory.add_user_note(self.store, body.get("subject"), body.get("text"), now)
            if err:
                return {"ok": False, "error": err}
            ev("note_add", memory.norm_subject(body.get("subject")) or "", {"id": nid}, now)
        elif kind in ("note_accept", "note_reject", "note_delete") and isinstance(body.get("id"), int):
            n = next((x for x in self.store.notes_list() if x["id"] == body["id"]), None)
            if not n:
                return {"ok": False, "error": "Notiz unbekannt"}
            if kind == "note_accept" and n["status"] == "vorschlag":
                self.store.notes_set_status(n["id"], "aktiv", now)
            elif kind == "note_reject" and n["status"] == "vorschlag":
                self.store.notes_set_status(n["id"], "verworfen", now)
            elif kind == "note_delete":
                self.store.notes_delete(n["id"])
            else:
                return {"ok": False, "error": "nicht moeglich"}
            ev(kind, n["subject"], {"id": n["id"], "ki": n["source"] == "ki"}, now)
        elif kind in ("rule_accept", "rule_reject") and isinstance(body.get("id"), str):
            ok, err = (learn.accept if kind == "rule_accept" else learn.reject)(self.store, body["id"], now)
            if not ok:
                return {"ok": False, "error": err}
            self.rules = self.store.rules_list()
        elif kind == "remind_set":
            if not ids:
                return {"ok": False, "error": "keine gueltige Meldung"}
            if any(rank(by_id[i]["floor"]) >= 3 for i in ids):
                return {"ok": False, "error": "Stoerungen lassen sich nicht auf eine Wochen-Erinnerung stellen"}
            for i in ids:
                learn.set_reminder(self.store, i, by_id[i]["name"], now)
            self.rules = self.store.rules_list()
            ev("remind_set", ids[0], {"names": [by_id[i]["name"] for i in ids][:4], "n": len(ids)}, now)
        elif kind == "rule_delete" and isinstance(body.get("id"), int):
            old = next((r for r in self.rules if r["id"] == body["id"]), None)
            self.store.rules_delete(body["id"])
            if old and old["type"] == "remind":
                learn.release_reminder(self.store, old["match"].get("fact_id"), now)
            self.rules = self.store.rules_list()
            ev("rule_delete", str(body["id"]), {}, now)
        elif kind == "bericht_jetzt":
            if self._report_busy:
                return {"ok": False, "error": "Der Bericht wird gerade erstellt"}
            self._report_busy = True

            def job():
                try:
                    report.generate(self, "manuell")
                finally:
                    self._report_busy = False
            threading.Thread(target=job, daemon=True).start()
            return {"ok": True}
        elif kind == "mac_ack" and isinstance(body.get("ip"), str):
            self.discovery.ack_mac(body["ip"])
        elif kind == "judge_now":
            with self.lock:
                self.force = True
            return {"ok": True}
        elif kind in ("wartung_auftrag", "wartung_wiederholen", "wartung_schliessen"):
            if not self.wartung:
                return {"ok": False, "error": "Wartungsauftraege sind ausgeschaltet"}
            if kind == "wartung_auftrag":
                fid = body.get("id")
                if not (isinstance(fid, str) and fid.startswith("sec:") and len(fid) <= 200):
                    return {"ok": False, "error": "Befund unbekannt"}
                ok, err = self.wartung.anlegen(fid, now)
                if ok:
                    ev("wartung_auftrag", fid, {"stufe": "pruefen und planen"}, now)
            else:
                aid = body.get("auftrag")
                if not isinstance(aid, int) or isinstance(aid, bool):
                    return {"ok": False, "error": "Auftrag unbekannt"}
                ok, err = (self.wartung.wiederholen if kind == "wartung_wiederholen" else self.wartung.schliessen)(aid, now)
                if ok:
                    ev(kind, str(aid), {}, now)
            return {"ok": ok, "error": err} if not ok else {"ok": True}
        elif kind in ("guard_ack", "guard_unack", "guard_refresh", "guard_test_notify"):
            if not self.guard:
                return {"ok": False, "error": "Der Wächter ist ausgeschaltet"}
            fid = body.get("id")
            if kind in ("guard_ack", "guard_unack") and not (isinstance(fid, str) and fid.startswith("sec:") and len(fid) <= 200):
                return {"ok": False, "error": "Befund unbekannt"}
            if kind == "guard_ack":
                reason = clean_text(body.get("reason"), 200) or "vom Betreiber geprüft: nicht betroffen"
                ok, err = self.guard.ack(fid, reason, now)
                if not ok:
                    return {"ok": False, "error": err}
                ev("guard_ack", fid, {"reason": reason}, now)
            elif kind == "guard_unack":
                self.guard.unack(fid)
                ev("guard_unack", fid, {}, now)
            elif kind == "guard_test_notify":
                ok, err = self.guard.test_notify()
                return {"ok": ok, "error": err}
            else:
                if self.guard.running:
                    return {"ok": False, "error": "Der Wächter prüft gerade"}

                def job():
                    self.guard.run_once(fresh=True)   # Knopf: CISA-Liste und BSI-Meldungen frisch holen, nicht aus dem Zwischenspeicher
                    self.refresh_guard()
                threading.Thread(target=job, daemon=True).start()
                return {"ok": True}
            self.refresh_guard(now)
            return {"ok": True}
        elif kind == "layout_save":   # Anordnung der Kacheln, gilt fuer alle Geraete (kein Grund, das Modell neu urteilen zu lassen)
            lay = clean_layout(body.get("layout"))
            if lay is None:
                return {"ok": False, "error": "Anordnung ungueltig"}
            self.store.kv_set("layout", lay)
            return {"ok": True}
        elif kind == "layout_reset":
            self.store.x("DELETE FROM kv WHERE k='layout'")
            return {"ok": True}
        else:
            return {"ok": False, "error": "unbekannte Aktion"}
        with self.lock:
            self.dirty = True
        return {"ok": True}

    # ------------------------------------------------------------------ Schleifen
    def run(self):
        def loop(fn, every, name):
            while True:
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    log(name, "Fehler:", traceback.format_exc(limit=4))
                time.sleep(every)

        def judge_tick():
            t = self.judge_due(time.time())
            if t:
                self.judge_once(t)
        threading.Thread(target=loop, args=(self.collect_once, self.cfg["collect_interval_s"], "Sammler"), daemon=True).start()
        threading.Thread(target=loop, args=(judge_tick, 5, "Urteil"), daemon=True).start()
        threading.Thread(target=loop, args=(self.maintenance, 3600, "Pflege"), daemon=True).start()
        threading.Thread(target=loop, args=(lambda: report.run_daily(self), 60, "Bericht"), daemon=True).start()
        if self.wartung:
            threading.Thread(target=loop, args=(self.wartung.run_pending, 5, "Wartung"), daemon=True).start()
        if self.weltlage:
            threading.Thread(target=loop, args=(self.weltlage.update, 60, "Weltlage"), daemon=True).start()   # prueft nur, ob ein Abruf faellig ist (stuendlich)
        if self.guard:
            gc = self.cfg.get("guard") or {}

            def guard_tick():
                try:
                    self.guard.run_once()
                    self.refresh_guard()
                finally:   # die Anzeige "nächste Prüfung in …" rechnet ab dem Ende dieses Takts
                    self.guard.next_auto = time.time() + gc.get("interval_s", 3600)

            def guard_loop():
                delay = gc.get("start_delay_s", 90)
                self.guard.next_auto = time.time() + delay
                time.sleep(delay)   # der erste Lauf folgt verzoegert, damit Sammler und Urteil zuerst stehen
                loop(guard_tick, gc.get("interval_s", 3600), "Wächter")
            threading.Thread(target=guard_loop, daemon=True).start()

    def maintenance(self):
        """Stuendlich: Stundenwerte bilden, Altes loeschen, Wirkungs-Kennzahlen, taegliche Sicherung."""
        now = time.time()
        self.store.prune(now)
        wirkung.update(self.store, now)
        self.store.wartung_prune(now)
        self.backup(now)

    def backup(self, now, keep=7):
        path = self.store.path
        if not path or path == ":memory:":
            return None
        day = time.strftime("%Y%m%d", time.localtime(now))
        if self.store.kv_get("last_backup") == day:
            return None
        d = os.environ.get("LAGEBILD_BACKUP_DIR") or os.path.join(os.path.dirname(path), "backup")
        os.makedirs(d, exist_ok=True)
        target = os.path.join(d, "lagebild_%s.sqlite" % day)
        if os.path.exists(target):
            os.remove(target)
        self.store.backup(target)
        files = sorted(f for f in os.listdir(d) if f.startswith("lagebild_") and f.endswith(".sqlite"))
        for old in files[:-keep]:
            os.remove(os.path.join(d, old))
        self.store.kv_set("last_backup", day)
        log("Sicherung geschrieben:", target)
        return target


def origin_ok(headers):
    """Schreibende Aufrufe nur von der eigenen Seite: Sonderkopf (loest Preflight aus) und passender Origin."""
    if headers.get("X-Lagebild") != "1":
        return False
    o = headers.get("Origin")
    return (not o) or urlparse(o).netloc == (headers.get("Host") or "")


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        server_version = "lagebild"

        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/api/view":
                return self._send(200, app.view())
            if u.path == "/api/health":
                jl = app.judgement
                return self._send(200, {"ok": True, "ts": time.time(), "facts": len(app.facts),
                                        "judge_age_s": round(time.time() - jl["ts"]) if jl else None})
            if u.path == "/api/ops":
                return self._send(200, app.ops_view())
            if u.path == "/api/network":
                return self._send(200, app.network_view())
            if u.path == "/api/exposure":
                return self._send(200, app.exposure_view())
            if u.path == "/api/guard":
                return self._send(200, app.guard_view())
            if u.path == "/api/fluss":
                return self._send(200, app.fluss_view())
            if u.path == "/api/weltlage":
                return self._send(200, app.weltlage_view())
            if u.path == "/api/wirkung":
                return self._send(200, wirkung.view(app.store, time.time()))
            if u.path == "/api/berichte":
                return self._send(200, app.store.report_list(40))
            if u.path == "/api/bericht":
                q = parse_qs(u.query).get("id")
                r = app.store.report_get(int(q[0]) if q and q[0].isdigit() else None)
                return self._send(200, r or {})
            if u.path == "/api/judgements":
                return self._send(200, app.store.judgements(30))
            if u.path == "/api/judgement/last":
                full = parse_qs(u.query).get("full") == ["1"]
                jl = app.store.last_judgement(False)
                if jl and not full:
                    jl.pop("input", None)
                return self._send(200, jl or {})
            self._send(404, {"error": "unbekannt"})

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = 0
            raw = self.rfile.read(min(n, 16384)) if n > 0 else b""   # Body immer lesen: sonst bricht die Verbindung bei frueher Antwort ab
            if n > 16384:
                self.close_connection = True
            if self.path not in ("/api/feedback", "/api/frage"):
                return self._send(404, {"error": "unbekannt"})
            if not origin_ok(self.headers):
                return self._send(403, {"ok": False, "error": "nicht erlaubt"})
            if n <= 0 or n > 8192:
                return self._send(413, {"ok": False, "error": "Groesse"})
            try:
                body = json.loads(raw.decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError):
                return self._send(400, {"ok": False, "error": "kein gueltiges JSON"})
            if self.path == "/api/frage":
                return self._send(200, app.asker.ask(body.get("frage")))
            self._send(200, app.handle_feedback(body))
    return H


def build_app(cfg=None, db_path=None):
    cfg = cfg or load_config()
    store = Store(db_path or os.environ.get("LAGEBILD_DB", "/data/lagebild.sqlite"))
    sources = Sources(cfg, store)
    # Standort ohne Netz-Entdeckung (Buero): `"discovery": {"enabled": false}` -> keine FRITZ!Box-Liste, kein Scanner
    disc_cls = Discovery if (cfg.get("discovery") or {}).get("enabled", True) else NullDiscovery
    discovery = disc_cls(cfg, store, probe=probe_tcp)
    judge = Judge(cfg)
    guard = None
    if (cfg.get("guard") or {}).get("enabled") and not os.environ.get("LAGEBILD_NO_GUARD"):
        import guard as guard_mod
        guard = guard_mod.build(cfg, store, os.path.dirname(os.path.abspath(__file__)), judge=judge, log=log)
    # Angriffsflaeche (Soll-Ist + Anmeldepruefung). Heimnetz: Ports kommen vom Netz-Scanner. Buero: kein Scan; mit `exposure.ports_source: "inventory"`
    # kommen sie aus den Bestandsaufnahmen des Waechters (lauschende Ports), `exposure.soll_file` zeigt auf die Soll-Liste des Standorts.
    # Ohne beides (Buero bis 17.11.2026) bleibt die Angriffsflaeche aus.
    exposure, ec = None, cfg.get("exposure") or {}
    if ec.get("enabled", True) and not os.environ.get("LAGEBILD_NO_EXPOSURE"):
        ports_fn = None
        if disc_cls is Discovery:
            ports_fn = lambda: (discovery.port_data, discovery.port_ts)  # noqa: E731
        elif ec.get("ports_source") == "inventory" and guard is not None:
            from urllib.parse import urlparse
            from exposure import ports_from_inventory
            addr_of = {k: urlparse(u).hostname for k, u in ((cfg.get("guard") or {}).get("inventory_agents") or {}).items()}
            ports_fn = lambda: ports_from_inventory(guard.inv.load(), addr_of)  # noqa: E731
        if ports_fn:
            from exposure import Exposure
            exposure = Exposure(cfg, store, ports_fn=ports_fn)
    wartung = None
    if guard and (cfg.get("wartung") or {}).get("enabled") and not os.environ.get("LAGEBILD_NO_WARTUNG"):
        import wartung as wartung_mod
        wartung = wartung_mod.build(cfg, store, guard, judge, log=log)
    # Weltkarte der Angriffe: nur mit Eintrag `weltlage` in der Konfiguration (Heimnetz); die Ortung kommt aus einer lokalen Datei (core/geoip.py),
    # fehlt sie, bleibt die Karte aus (der Reiter "Welt" erscheint nicht).
    weltlage = None
    wc = cfg.get("weltlage")
    if wc and wc.get("enabled", True) and not os.environ.get("LAGEBILD_NO_WELTLAGE"):
        from geoip import GeoV4
        from weltlage import Weltlage
        geo, gpath = None, os.environ.get("GEOIP_FILE") or wc.get("geoip_file") or "/data/geoip/geoip_v4.bin"
        if os.path.exists(gpath):
            try:
                geo = GeoV4.load(gpath)
            except (OSError, ValueError) as e:
                log("Ortungsdatei unbrauchbar:", type(e).__name__, e)
        else:
            log("Weltlage: keine Ortungsdatei unter", gpath, "(Karte bleibt aus)")
        hm = ((exposure.soll.get("karte") or {}).get("heimat") or {}) if exposure else {}
        weltlage = Weltlage(cfg, store, geo, heimat=(hm.get("lon", 10.45), hm.get("lat", 51.17)), log=log)
    return Lagebild(cfg, store, sources, discovery, judge, guard, wartung, exposure, weltlage)


def main():
    cfg = load_config()
    app = build_app(cfg)
    app.run()
    port = int(os.environ.get("PORT", "8010"))
    log("Lagebild-Kern startet auf :%d, LLM %s" % (port, cfg["llm"]["url"]))
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(app)).serve_forever()


if __name__ == "__main__":
    main()
