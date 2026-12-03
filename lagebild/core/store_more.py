"""Erweiterung der Ablage: Gedaechtnis (Notizen), Entscheidungen (Ereignisse), Regeln, Anwesenheit, Stundenwerte, Berichte, Wirkung.

Alles klein und gedeckelt: Notizen/Regeln sind KB, Ereignisse und Anwesenheitswechsel werden 400 Tage gehalten, Stundenwerte 400 Tage
(rund 25 MB bei 45 Schluesseln), Rohwerte nur 14 Tage. Siehe prune() in store.py.
"""
import json
import time

SCHEMA_MORE = """
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, updated REAL, subject TEXT, text TEXT, source TEXT, status TEXT, reason TEXT);
CREATE INDEX IF NOT EXISTS notes_status ON notes(status);
CREATE TABLE IF NOT EXISTS rules(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, type TEXT, match TEXT, params TEXT, reason TEXT, source TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS rule_candidates(id TEXT PRIMARY KEY, ts REAL, type TEXT, match TEXT, params TEXT, title TEXT, evidence TEXT, status TEXT, cooldown_until REAL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, target TEXT, info TEXT);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS events_kind ON events(kind, ts);
CREATE TABLE IF NOT EXISTS presence(mac TEXT, ts REAL, alive INTEGER);
CREATE INDEX IF NOT EXISTS presence_mac ON presence(mac, ts);
CREATE TABLE IF NOT EXISTS presence_prof(mac TEXT, dow INTEGER, hour INTEGER, seen INTEGER DEFAULT 0, total INTEGER DEFAULT 0, PRIMARY KEY(mac, dow, hour));
CREATE TABLE IF NOT EXISTS metrics_hourly(k TEXT, ts INTEGER, avg REAL, mn REAL, mx REAL, n INTEGER, PRIMARY KEY(k, ts));
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, ok INTEGER, model TEXT, latency_ms INTEGER, output TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS chat_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, frage TEXT, antwort TEXT, schritte TEXT, ok INTEGER, ms INTEGER);
CREATE TABLE IF NOT EXISTS kpi_daily(day TEXT PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS guard_findings(id TEXT PRIMARY KEY, comp TEXT, floor TEXT, sig TEXT, first_seen REAL, last_seen REAL, status TEXT, data TEXT, llm TEXT, llm_sig TEXT, notified_sig TEXT, notified_ts REAL);
CREATE TABLE IF NOT EXISTS guard_ack(id TEXT PRIMARY KEY, sig TEXT, ts REAL, reason TEXT);
CREATE TABLE IF NOT EXISTS wartung_auftraege(id INTEGER PRIMARY KEY AUTOINCREMENT, finding_id TEXT, sig TEXT, host TEXT, art TEXT, status TEXT, created REAL, updated REAL, started REAL, fakten TEXT, plan TEXT, fehler TEXT, agent_ts REAL);
CREATE INDEX IF NOT EXISTS wartung_status ON wartung_auftraege(status);
"""


class MoreStore:
    # ---- Ereignisse: jede Entscheidung des Betreibers, mit Kontext --------------------------
    def log_event(self, kind, target="", info=None, ts=None):
        self.x("INSERT INTO events(ts,kind,target,info) VALUES(?,?,?,?)",
               (ts or time.time(), kind, target, json.dumps(info or {}, ensure_ascii=False)))

    def events_since(self, since, kinds=None, limit=1000):
        sql, args = "SELECT ts,kind,target,info FROM events WHERE ts>=?", [since]
        if kinds:
            sql += " AND kind IN (%s)" % ",".join("?" * len(kinds))
            args += list(kinds)
        out = self.q(sql + " ORDER BY ts DESC LIMIT ?", args + [limit])
        for r in out:
            r["info"] = json.loads(r["info"] or "{}")
        return out

    # ---- Notizen (Gedaechtnis) ------------------------------------------------------------
    def notes_add(self, subject, text, source, status="aktiv", reason="", ts=None):
        """Neue Notiz; gibt die ID zurueck, oder None, wenn es dieselbe Notiz (Betreff + Text) schon gibt."""
        ts = ts or time.time()
        low = (text or "").strip().lower()
        for r in self.q("SELECT id,text FROM notes WHERE subject=? AND status IN ('aktiv','vorschlag')", (subject,)):
            if r["text"].strip().lower() == low:
                return None
        cur = self.x("INSERT INTO notes(ts,updated,subject,text,source,status,reason) VALUES(?,?,?,?,?,?,?)",
                     (ts, ts, subject, text, source, status, reason))
        return cur.lastrowid

    def notes_list(self, status=None):
        if status:
            return self.q("SELECT * FROM notes WHERE status=? ORDER BY updated DESC", (status,))
        return self.q("SELECT * FROM notes WHERE status IN ('aktiv','vorschlag') ORDER BY status, updated DESC")

    def notes_set_status(self, nid, status, ts=None):
        self.x("UPDATE notes SET status=?, updated=? WHERE id=?", (status, ts or time.time(), nid))

    def notes_delete(self, nid):
        self.x("DELETE FROM notes WHERE id=?", (nid,))

    def notes_version(self):
        r = self.q("SELECT COALESCE(MAX(updated),0) v, COUNT(*) n FROM notes WHERE status='aktiv'")[0]
        return "%d:%d" % (int(r["v"]), r["n"])

    # ---- Regeln und Regelkandidaten -----------------------------------------------------------
    def rules_add(self, rtype, match, params, reason, source, ts=None):
        cur = self.x("INSERT INTO rules(ts,type,match,params,reason,source,active) VALUES(?,?,?,?,?,?,1)",
                     (ts or time.time(), rtype, json.dumps(match), json.dumps(params), reason, source))
        return cur.lastrowid

    def rules_list(self, active_only=True):
        out = self.q("SELECT * FROM rules " + ("WHERE active=1 " if active_only else "") + "ORDER BY id")
        for r in out:
            r["match"], r["params"] = json.loads(r["match"] or "{}"), json.loads(r["params"] or "{}")
        return out

    def rules_delete(self, rid):
        self.x("UPDATE rules SET active=0 WHERE id=?", (rid,))

    def rc_upsert(self, cid, rtype, match, params, title, evidence, now):
        old = self.q("SELECT status, cooldown_until FROM rule_candidates WHERE id=?", (cid,))
        if old:
            self.x("UPDATE rule_candidates SET title=?, evidence=?, ts=? WHERE id=?", (title, evidence, now, cid))
            return
        self.x("INSERT INTO rule_candidates VALUES(?,?,?,?,?,?,?,?,NULL)",
               (cid, now, rtype, json.dumps(match), json.dumps(params), title, evidence, "neu"))

    def rc_list(self, now, status="neu"):
        out = self.q("SELECT * FROM rule_candidates WHERE status=? AND (cooldown_until IS NULL OR cooldown_until<?) ORDER BY ts DESC", (status, now))
        for r in out:
            r["match"], r["params"] = json.loads(r["match"] or "{}"), json.loads(r["params"] or "{}")
        return out

    def rc_get(self, cid):
        r = self.q("SELECT * FROM rule_candidates WHERE id=?", (cid,))
        if not r:
            return None
        r = r[0]
        r["match"], r["params"] = json.loads(r["match"] or "{}"), json.loads(r["params"] or "{}")
        return r

    def rc_set(self, cid, status, cooldown_until=None):
        self.x("UPDATE rule_candidates SET status=?, cooldown_until=? WHERE id=?", (status, cooldown_until, cid))

    # ---- Anwesenheit ---------------------------------------------------------------------------
    def presence_change(self, mac, alive, now):
        """Wechsel merken (nur bei Aenderung). Gibt True zurueck, wenn ein Ereignis geschrieben wurde."""
        key = "presence:" + mac
        prev = self.kv_get(key)
        if prev is None or bool(prev) != bool(alive):
            self.x("INSERT INTO presence(mac,ts,alive) VALUES(?,?,?)", (mac, now, 1 if alive else 0))
            self.kv_set(key, 1 if alive else 0)
            return True
        return False

    def presence_profile_add(self, mac, alive, dow, hour):
        self.x("INSERT INTO presence_prof(mac,dow,hour,seen,total) VALUES(?,?,?,?,1) "
               "ON CONFLICT(mac,dow,hour) DO UPDATE SET seen=seen+excluded.seen, total=total+1", (mac, dow, hour, 1 if alive else 0))

    def presence_profile(self, mac):
        return self.q("SELECT dow,hour,seen,total FROM presence_prof WHERE mac=?", (mac,))

    def presence_events(self, mac, since):
        return self.q("SELECT ts,alive FROM presence WHERE mac=? AND ts>=? ORDER BY ts", (mac, since))

    # ---- Stundenwerte ----------------------------------------------------------------------------
    def rollup_metrics(self, now):
        """Fasst abgeschlossene Stunden der Rohwerte zu Stundenwerten zusammen (Mittel, Min, Max, Anzahl)."""
        end = int(now // 3600) * 3600
        mark = self.kv_get("rollup_ts")
        if mark is None:
            first = self.q("SELECT MIN(ts) t FROM metrics")[0]["t"]
            if first is None:
                return 0
            mark = int(first // 3600) * 3600
        if mark >= end:
            return 0
        with self.lock:
            cur = self.db.execute(
                "INSERT OR REPLACE INTO metrics_hourly(k,ts,avg,mn,mx,n) SELECT k,(ts/3600)*3600,AVG(v),MIN(v),MAX(v),COUNT(*) "
                "FROM metrics WHERE ts>=? AND ts<? GROUP BY k,ts/3600", (mark, end))
            n = cur.rowcount
        self.kv_set("rollup_ts", end)
        return n

    def hourly_series(self, key, since):
        return [(r["ts"], r["avg"], r["mn"], r["mx"]) for r in
                self.q("SELECT ts,avg,mn,mx FROM metrics_hourly WHERE k=? AND ts>=? ORDER BY ts", (key, int(since)))]

    # ---- Berichte, Fragen, Wirkung -------------------------------------------------------------
    def report_add(self, kind, ok, model, latency_ms, output, error=None, ts=None):
        cur = self.x("INSERT INTO reports(ts,kind,ok,model,latency_ms,output,error) VALUES(?,?,?,?,?,?,?)",
                     (ts or time.time(), kind, 1 if ok else 0, model, latency_ms, json.dumps(output, ensure_ascii=False) if output is not None else None, error))
        return cur.lastrowid

    def report_list(self, limit=40):
        return self.q("SELECT id,ts,kind,ok,latency_ms,error FROM reports ORDER BY id DESC LIMIT ?", (limit,))

    def report_get(self, rid=None, kind=None, only_ok=True):
        sql, args = "SELECT * FROM reports WHERE 1=1", []
        if rid is not None:
            sql += " AND id=?"
            args.append(rid)
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        if only_ok:
            sql += " AND ok=1"
        r = self.q(sql + " ORDER BY id DESC LIMIT 1", args)
        if not r:
            return None
        r = r[0]
        r["output"] = json.loads(r["output"]) if r["output"] else None
        return r

    def chat_add(self, frage, antwort, schritte, ok, ms, ts=None):
        self.x("INSERT INTO chat_log(ts,frage,antwort,schritte,ok,ms) VALUES(?,?,?,?,?,?)",
               (ts or time.time(), frage, antwort, json.dumps(schritte, ensure_ascii=False), 1 if ok else 0, ms))

    def kpi_set(self, day, data):
        self.x("INSERT INTO kpi_daily(day,data) VALUES(?,?) ON CONFLICT(day) DO UPDATE SET data=excluded.data", (day, json.dumps(data)))

    def kpi_range(self, n=30):
        out = self.q("SELECT day,data FROM kpi_daily ORDER BY day DESC LIMIT ?", (n,))
        return [{"day": r["day"], **json.loads(r["data"])} for r in reversed(out)]

    # ---- Waechter (Sicherheitsbefunde) ----------------------------------------------------------------
    def guard_upsert(self, f, now):
        """Befund anlegen/aktualisieren. -> 'neu' | 'geaendert' | 'gleich'."""
        r = self.q("SELECT sig, floor, first_seen FROM guard_findings WHERE id=?", (f["id"],))
        data = json.dumps(f, ensure_ascii=False, default=str)
        if not r:
            self.x("INSERT INTO guard_findings(id,comp,floor,sig,first_seen,last_seen,status,data) VALUES(?,?,?,?,?,?,?,?)",
                   (f["id"], f["comp"], f["floor"], f["sig"], now, now, "offen", data))
            return "neu"
        self.x("UPDATE guard_findings SET comp=?, floor=?, sig=?, last_seen=?, status='offen', data=? WHERE id=?", (f["comp"], f["floor"], f["sig"], now, data, f["id"]))
        return "gleich" if r[0]["sig"] == f["sig"] else "geaendert"

    def guard_mark_gone(self, seen_ids, now):
        n = 0
        for r in self.q("SELECT id FROM guard_findings WHERE status='offen'"):
            if r["id"] not in seen_ids:
                self.x("UPDATE guard_findings SET status='behoben', last_seen=? WHERE id=?", (now, r["id"]))
                n += 1
        return n

    def guard_rows(self, status=None):
        sql = "SELECT * FROM guard_findings" + (" WHERE status=?" if status else "") + " ORDER BY first_seen"
        out = self.q(sql, (status,) if status else ())
        for r in out:
            r["data"] = json.loads(r["data"] or "{}")
            r["llm"] = json.loads(r["llm"]) if r["llm"] else None
        return out

    def guard_set_llm(self, fid, llm, llm_sig):
        self.x("UPDATE guard_findings SET llm=?, llm_sig=? WHERE id=?", (json.dumps(llm, ensure_ascii=False), llm_sig, fid))

    def guard_set_notified(self, fid, sig, now):
        self.x("UPDATE guard_findings SET notified_sig=?, notified_ts=? WHERE id=?", (sig, now, fid))

    def guard_ack_set(self, fid, sig, reason, now):
        self.x("INSERT INTO guard_ack(id,sig,ts,reason) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET sig=excluded.sig, ts=excluded.ts, reason=excluded.reason", (fid, sig, now, reason))

    def guard_ack_clear(self, fid):
        self.x("DELETE FROM guard_ack WHERE id=?", (fid,))

    def guard_acks(self):
        return {r["id"]: r for r in self.q("SELECT * FROM guard_ack")}

    # ---- Wartungsauftraege (Pruefen und Planen) ------------------------------------------------------
    def wartung_neu(self, fid, sig, host, art, now):
        return self.x("INSERT INTO wartung_auftraege(finding_id,sig,host,art,status,created,updated) VALUES(?,?,?,?,?,?,?)", (fid, sig, host, art, "bestaetigt", now, now)).lastrowid

    def wartung_get(self, aid):
        r = self.q("SELECT * FROM wartung_auftraege WHERE id=?", (aid,))
        return r[0] if r else None

    def wartung_list(self, status=None):
        if status:
            return self.q("SELECT * FROM wartung_auftraege WHERE status IN (%s) ORDER BY created" % ",".join("?" * len(status)), tuple(status))
        return self.q("SELECT * FROM wartung_auftraege ORDER BY created")

    def wartung_set(self, aid, **kw):
        cols = {"status", "sig", "updated", "started", "fakten", "plan", "fehler", "agent_ts"}
        bad = set(kw) - cols
        if bad:
            raise ValueError("unbekannte Felder %s" % sorted(bad))
        self.x("UPDATE wartung_auftraege SET %s WHERE id=?" % ",".join("%s=?" % k for k in kw), tuple(kw.values()) + (aid,))

    def wartung_prune(self, now, keep_days=120):
        self.x("DELETE FROM wartung_auftraege WHERE status IN ('geschlossen','fehler') AND updated<?", (now - keep_days * 86400,))

    # ---- Sicherung ----------------------------------------------------------------------------------
    def backup(self, path):
        """Konsistente Kopie der Datenbank (VACUUM INTO). Das Ziel darf nicht existieren."""
        self.x("VACUUM INTO ?", (path,))
