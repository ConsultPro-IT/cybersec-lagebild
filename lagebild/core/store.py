"""SQLite-Ablage des Lagebilds: Verlauf, Zustandswechsel, Urteile, Rueckmeldungen, Geraete.

Eine Verbindung mit Sperre (Aufrufe kommen aus Sammler-, Urteils- und Web-Thread).
"""
import json
import sqlite3
import statistics
import threading

from store_more import SCHEMA_MORE, MoreStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS metrics(ts INTEGER, k TEXT, v REAL);
CREATE INDEX IF NOT EXISTS metrics_k_ts ON metrics(k, ts);
CREATE TABLE IF NOT EXISTS fact_state(id TEXT PRIMARY KEY, name TEXT, state TEXT, detail TEXT, since REAL, last_seen REAL);
CREATE TABLE IF NOT EXISTS transitions(ts REAL, id TEXT, name TEXT, frm TEXT, "to" TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS transitions_ts ON transitions(ts);
CREATE TABLE IF NOT EXISTS judgements(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ok INTEGER, trigger TEXT, model TEXT,
  latency_ms INTEGER, prompt_tokens INTEGER, completion_tokens INTEGER, error TEXT, input TEXT, output TEXT);
CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, target TEXT, until REAL, note TEXT, active INTEGER DEFAULT 1);
CREATE INDEX IF NOT EXISTS feedback_kind ON feedback(kind, active);
CREATE TABLE IF NOT EXISTS watchlist(id TEXT PRIMARY KEY, type TEXT, spec TEXT, label TEXT, created REAL, expires REAL, source TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS devices(mac TEXT PRIMARY KEY, ip TEXT, name TEXT, vendor TEXT, first_seen REAL, last_seen REAL,
  scans_seen INTEGER DEFAULT 0, acked INTEGER DEFAULT 0, ignored INTEGER DEFAULT 0, label TEXT, ports TEXT, private_mac INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS port_baseline(ip TEXT, port INTEGER, first_seen REAL, acked INTEGER DEFAULT 0, PRIMARY KEY(ip, port));
"""


class Store(MoreStore):
    def __init__(self, path=":memory:"):
        self.path = path
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            try:
                self.db.execute("PRAGMA journal_mode=WAL")
            except sqlite3.DatabaseError:
                pass
            self.db.executescript(SCHEMA)
            self.db.executescript(SCHEMA_MORE)
            cols = {r[1] for r in self.db.execute("PRAGMA table_info(judgements)")}   # Migration: neue Spalten der Urteile
            for col, typ in (("problems", "INTEGER"), ("reused", "INTEGER"), ("sig", "TEXT")):
                if col not in cols:
                    self.db.execute("ALTER TABLE judgements ADD COLUMN %s %s" % (col, typ))
        self._last_metric_ts = {}

    def close(self):
        with self.lock:
            self.db.close()

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def x(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args)

    # ---- kv -------------------------------------------------------------
    def kv_get(self, k, default=None):
        r = self.q("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r[0]["v"]) if r else default

    def kv_set(self, k, v):
        self.x("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))

    # ---- Messwerte -------------------------------------------------------
    def record_metric(self, ts, key, value, every=300):
        """Hoechstens alle `every` Sekunden je Schluessel speichern (Verlauf, nicht jede Messung)."""
        if value is None:
            return
        last = self._last_metric_ts.get(key, 0)
        if ts - last < every:
            return
        self._last_metric_ts[key] = ts
        self.x("INSERT INTO metrics(ts,k,v) VALUES(?,?,?)", (int(ts), key, float(value)))

    def series(self, key, since, until=None):
        if until is None:
            r = self.q("SELECT ts,v FROM metrics WHERE k=? AND ts>=? ORDER BY ts", (key, int(since)))
        else:
            r = self.q("SELECT ts,v FROM metrics WHERE k=? AND ts>=? AND ts<=? ORDER BY ts", (key, int(since), int(until)))
        return [(x["ts"], x["v"]) for x in r]

    def metric_stats(self, key, now):
        """Kennzahlen fuer das LLM: jetzt, 24h min/max, Median 7 Tage, Aenderung ueber 24h, Mittel 15 min."""
        s7 = self.series(key, now - 7 * 86400)
        if not s7:
            return None
        s24 = [v for t, v in s7 if t >= now - 86400]
        s15 = [v for t, v in s7 if t >= now - 900]
        cur = s7[-1][1]
        old = [v for t, v in s7 if now - 86400 - 1800 <= t <= now - 86400 + 1800]
        return {
            "jetzt": cur,
            "min24": min(s24) if s24 else cur,
            "max24": max(s24) if s24 else cur,
            "median7": statistics.median([v for _, v in s7]),
            "d24": round(cur - old[0], 2) if old else None,
            "mean15": round(sum(s15) / len(s15), 2) if s15 else cur,
            "punkte": len(s7),
            "spanne_tage": round((s7[-1][0] - s7[0][0]) / 86400, 1),
        }

    # ---- Zustaende und Wechsel ------------------------------------------------
    def update_states(self, facts, now):
        """Schreibt den Zustand je Messpunkt, legt Wechsel an, gibt {id: since} zurueck."""
        since = {}
        with self.lock:
            rows = {r["id"]: r for r in self.q("SELECT * FROM fact_state")}
            self.db.execute("BEGIN")
            try:
                for f in facts:
                    st = f["floor"]
                    old = rows.get(f["id"])
                    if old is None:
                        self.db.execute("INSERT INTO fact_state VALUES(?,?,?,?,?,?)",
                                        (f["id"], f["name"], st, f["detail"], now, now))
                        if st not in ("ok", "off"):
                            self.db.execute('INSERT INTO transitions VALUES(?,?,?,?,?,?)',
                                            (now, f["id"], f["name"], "neu", st, f["detail"]))
                        since[f["id"]] = now
                    elif old["state"] != st:
                        self.db.execute('INSERT INTO transitions VALUES(?,?,?,?,?,?)',
                                        (now, f["id"], f["name"], old["state"], st, f["detail"]))
                        self.db.execute("UPDATE fact_state SET state=?, detail=?, since=?, last_seen=?, name=? WHERE id=?",
                                        (st, f["detail"], now, now, f["name"], f["id"]))
                        since[f["id"]] = now
                    else:
                        self.db.execute("UPDATE fact_state SET detail=?, last_seen=?, name=? WHERE id=?",
                                        (f["detail"], now, f["name"], f["id"]))
                        since[f["id"]] = old["since"]
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
        return since

    def transitions_since(self, since, limit=40):
        return self.q('SELECT ts,id,name,frm,"to" AS to_,detail FROM transitions WHERE ts>=? ORDER BY ts DESC LIMIT ?',
                      (since, limit))

    # ---- Urteile ---------------------------------------------------------------
    def save_judgement(self, ts, ok, trigger, model, latency_ms, ptok, ctok, error, inp, out, problems=0, reused=0, sig=None):
        self.x("INSERT INTO judgements(ts,ok,trigger,model,latency_ms,prompt_tokens,completion_tokens,error,input,output,problems,reused,sig) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (ts, 1 if ok else 0, trigger, model, latency_ms, ptok, ctok, error,
                json.dumps(inp, ensure_ascii=False) if inp is not None else None,
                json.dumps(out, ensure_ascii=False) if out is not None else None, problems, reused, sig))

    def last_judgement(self, only_ok=True):
        r = self.q("SELECT * FROM judgements " + ("WHERE ok=1 " if only_ok else "") + "ORDER BY id DESC LIMIT 1")
        if not r:
            return None
        r = r[0]
        r["output"] = json.loads(r["output"]) if r["output"] else None
        r["input"] = json.loads(r["input"]) if r["input"] else None
        return r

    def judgements(self, limit=30):
        return self.q("SELECT id,ts,ok,trigger,model,latency_ms,prompt_tokens,completion_tokens,error,problems,reused FROM judgements "
                      "ORDER BY id DESC LIMIT ?", (limit,))

    # ---- Rueckmeldungen ----------------------------------------------------------
    def add_feedback(self, kind, target, until=None, note="", now=None):
        import time as _t
        now = now or _t.time()
        with self.lock:
            # gleiche Art + Ziel ersetzt die alte Rueckmeldung
            self.db.execute("UPDATE feedback SET active=0 WHERE kind=? AND target=? AND active=1", (kind, target))
            self.db.execute("INSERT INTO feedback(ts,kind,target,until,note,active) VALUES(?,?,?,?,?,1)",
                            (now, kind, target, until, note))

    def clear_feedback(self, kind, target):
        self.x("UPDATE feedback SET active=0 WHERE kind=? AND target=? AND active=1", (kind, target))

    def active_feedback(self, now):
        return self.q("SELECT * FROM feedback WHERE active=1 AND (until IS NULL OR until>?) ORDER BY ts DESC", (now,))

    # ---- Beobachtungsliste ----------------------------------------------------------
    def watch_add(self, wid, wtype, spec, label, now, expires=None, source="user", reason=""):
        self.x("INSERT INTO watchlist VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET label=excluded.label, expires=excluded.expires",
               (wid, wtype, json.dumps(spec), label, now, expires, source, reason))

    def watch_remove(self, wid):
        self.x("DELETE FROM watchlist WHERE id=?", (wid,))

    def watch_list(self, now):
        self.x("DELETE FROM watchlist WHERE expires IS NOT NULL AND expires<?", (now,))
        out = self.q("SELECT * FROM watchlist ORDER BY created")
        for r in out:
            r["spec"] = json.loads(r["spec"])
        return out

    # ---- Pflege -----------------------------------------------------------------------
    def prune(self, now, metric_days=14, transition_days=30, judge_keep=400, state_gone_s=900, long_days=400):
        """Aufbewahrung: Rohwerte 14 Tage (danach nur Stundenwerte), Urteile 400 Stueck, Ereignisse/Anwesenheit/Stundenwerte 400 Tage."""
        self.rollup_metrics(now)   # erst zusammenfassen, dann Rohwerte loeschen
        self.x("DELETE FROM metrics WHERE ts<?", (int(now - metric_days * 86400),))
        self.x("DELETE FROM metrics_hourly WHERE ts<?", (int(now - long_days * 86400),))
        self.x("DELETE FROM transitions WHERE ts<?", (now - transition_days * 86400,))
        self.x("DELETE FROM fact_state WHERE last_seen<?", (now - state_gone_s,))
        self.x("DELETE FROM judgements WHERE id NOT IN (SELECT id FROM judgements ORDER BY id DESC LIMIT ?)", (judge_keep,))
        self.x("DELETE FROM feedback WHERE active=0 AND ts<?", (now - 90 * 86400,))
        self.x("DELETE FROM events WHERE ts<?", (now - long_days * 86400,))
        self.x("DELETE FROM presence WHERE ts<?", (now - long_days * 86400,))
        self.x("DELETE FROM reports WHERE id NOT IN (SELECT id FROM reports ORDER BY id DESC LIMIT 400)")
        self.x("DELETE FROM chat_log WHERE id NOT IN (SELECT id FROM chat_log ORDER BY id DESC LIMIT 1000)")
        self.x("DELETE FROM kpi_daily WHERE day NOT IN (SELECT day FROM kpi_daily ORDER BY day DESC LIMIT 800)")
        self.x("DELETE FROM rule_candidates WHERE status!='neu' AND ts<?", (now - 120 * 86400,))
        self.x("DELETE FROM notes WHERE status='verworfen' AND updated<?", (now - 60 * 86400,))
        self.x("DELETE FROM guard_findings WHERE status='behoben' AND last_seen<?", (now - 90 * 86400,))
