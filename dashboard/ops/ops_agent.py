#!/usr/bin/env python3
"""Betriebsuebersicht: Agent je Rechner (nur lesend, nur Standardbibliothek).

Liest eine Konfiguration (ops_<rechner>.json) mit allen Diensten, Containern und geplanten Aufgaben dieses Rechners
und beantwortet GET /ops.json mit dem aktuellen Zustand je Eintrag:
  status      ok | warn | fail | off (bewusst pausiert) | unknown (kein Nachweis)
  last_run    wann zuletzt gelaufen (Epoche) und last_result (ok/fail), soweit nachweisbar
  next_run    naechster geplanter Lauf (aus dem Cron-Ausdruck bzw. Intervall berechnet)
  detail      kurzer Hinweis, wenn etwas nicht stimmt

Eintragsarten (kind):
  container   Docker-Container (Zustand, Health-Check, Laufzeit, Neustarts) ueber die Docker-API
  systemd     systemd-Dienst (system oder --user)
  job         geplante Aufgabe: schedule (cron/crons/every_s) + Nachweis (evidence) + Toleranz (grace_s)
  fresh       Daten/Ausgabe darf hoechstens max_age_s alt sein (Nachweis wie bei job)
  http        Adresse muss antworten, optional mit JSON-Feldpruefung
  prom_targets  alle Prometheus-Ziele muessen "up" sein
  gap         bekannte Luecke (immer als Hinweis sichtbar), z. B. fehlende Sicherung
Nachweis (evidence.type): file_mtime | log_regex | json | journal

Antwortet nur Absendern aus "allowed" (Standard: nur lokal; "*" erlaubt alle, nur sinnvoll im geschlossenen Docker-Netz), alle anderen bekommen 403.
"""
import glob
import http.client
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.environ.get("OPS_CONFIG", os.path.join(BASE, "ops.json"))
DOCKER_URL = os.environ.get("DOCKER_URL", "unix:///var/run/docker.sock")
CACHE_S = 10

STATUS_ORDER = {"fail": 0, "warn": 1, "unknown": 2, "ok": 3, "off": 4}


# ───────────────────────── Zeit und Cron ─────────────────────────
def parse_ts(val, fmt="iso"):
    """Zeitangabe -> Epoche (Sekunden) oder None. fmt: iso (ohne Zone = lokal), iso_utc (ohne Zone = UTC), epoch oder strptime-Muster (lokal)."""
    if val in (None, ""):
        return None
    try:
        if fmt == "epoch":
            return float(val)
        if fmt in ("iso", "iso_utc"):
            s = str(val).replace("Z", "+00:00")
            s = re.sub(r"(\.\d{6})\d+", r"\1", s)          # Docker liefert 9 Nachkommastellen
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                if fmt == "iso_utc":
                    dt = dt.replace(tzinfo=timezone.utc)
                else:
                    return time.mktime(dt.timetuple()) + dt.microsecond / 1e6
            return dt.timestamp()
        return time.mktime(datetime.strptime(str(val), fmt).timetuple())
    except Exception:  # noqa: BLE001
        return None


def _field(s, lo, hi):
    vals = set()
    for part in s.split(","):
        step = 1
        if "/" in part:
            part, st = part.split("/", 1)
            step = int(st)
        if part in ("*", ""):
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-", 1))
        else:
            a = int(part)
            b = hi if step > 1 else a
        vals.update(range(a, b + 1, step))
    return sorted(v for v in vals if lo <= v <= hi)


class Cron:
    """Minimaler Cron-Ausdruck (5 Felder: * , - /) mit letzter und naechster Ausfuehrungszeit (lokale Zeit)."""

    def __init__(self, expr):
        self.expr = expr.strip()
        m, h, dom, mon, dow = self.expr.split()[:5]
        self.mins = _field(m, 0, 59)
        self.hours = _field(h, 0, 23)
        self.doms = set(_field(dom, 1, 31))
        self.mons = set(_field(mon, 1, 12))
        self.dows = {x % 7 for x in _field(dow, 0, 7)}
        self.dom_any, self.dow_any = dom == "*", dow == "*"

    def _day_ok(self, d):
        if d.month not in self.mons:
            return False
        dom_ok = d.day in self.doms
        dow_ok = (d.isoweekday() % 7) in self.dows            # Sonntag = 0
        if self.dom_any and self.dow_any:
            return True
        if self.dom_any:
            return dow_ok
        if self.dow_any:
            return dom_ok
        return dom_ok or dow_ok                                # klassische Cron-Regel

    def next(self, after_ts):
        start = datetime.fromtimestamp(after_ts).replace(second=0, microsecond=0) + timedelta(minutes=1)
        for i in range(800):
            day = (start + timedelta(days=i)).date()
            if not self._day_ok(day):
                continue
            for h in self.hours:
                for m in self.mins:
                    c = datetime(day.year, day.month, day.day, h, m)
                    if c >= start:
                        return c.timestamp()
        return None

    def prev(self, before_ts):
        base = datetime.fromtimestamp(before_ts).replace(second=0, microsecond=0)
        for i in range(800):
            day = (base - timedelta(days=i)).date()
            if not self._day_ok(day):
                continue
            for h in reversed(self.hours):
                for m in reversed(self.mins):
                    c = datetime(day.year, day.month, day.day, h, m)
                    if c <= base:
                        return c.timestamp()
        return None


_DOW = {0: "sonntags", 1: "montags", 2: "dienstags", 3: "mittwochs", 4: "donnerstags", 5: "freitags", 6: "samstags", 7: "sonntags"}


def human_cron(expr):
    """Lesbare Form fuer die haeufigen Muster, sonst der Ausdruck selbst."""
    try:
        m, h, dom, mon, dow = expr.split()[:5]
        if (m, h, dom, mon, dow) == ("*", "*", "*", "*", "*"):
            return "jede Minute"
        if m.startswith("*/") and h == "*" and dom == "*" and mon == "*" and dow == "*":
            return f"alle {m[2:]} Min."
        if dom == "*" and mon == "*" and m.isdigit() and re.fullmatch(r"[\d,]+", h):
            times = " & ".join(f"{int(x):02d}:{int(m):02d}" for x in h.split(","))
            if dow == "*":
                return f"täglich {times}"
            if dow.isdigit():
                return f"{_DOW[int(dow)]} {times}"
    except Exception:  # noqa: BLE001
        pass
    return expr


def human_ago(sec):
    sec = max(0, int(sec))
    if sec < 90:
        return "gerade eben"
    if sec < 5400:
        return f"{round(sec / 60)} Min."
    if sec < 172800:
        return f"{round(sec / 3600)} Std."
    return f"{round(sec / 86400)} Tg."


def hm(ts):
    return datetime.fromtimestamp(ts).strftime("%H:%M")


def judge_job(crons, every_s, last_run, last_ok, now, grace_s):
    """Bewertung einer geplanten Aufgabe -> (status, detail, next_run)."""
    nxt = prev = None
    if crons:
        nxts = [c.next(now) for c in crons]
        prevs = [c.prev(now) for c in crons]
        nxt = min((x for x in nxts if x), default=None)
        prev = max((x for x in prevs if x), default=None)
    elif every_s and last_run:
        nxt = last_run + every_s
    if last_run is None:
        return "unknown", "kein Lauf nachweisbar", nxt
    if crons and prev is not None and last_run < prev - 90 and now > prev + grace_s:
        return "fail", f"überfällig: geplant {hm(prev)}, zuletzt vor {human_ago(now - last_run)}", nxt
    if every_s and not crons and now > last_run + every_s + grace_s:
        return "fail", f"überfällig: zuletzt vor {human_ago(now - last_run)}", nxt
    if last_ok is False:
        return "fail", "letzter Lauf fehlgeschlagen", nxt
    return "ok", "", nxt


# ───────────────────────── Nachweise ─────────────────────────
def ev_file_mtime(ev):
    paths = glob.glob(ev["path"])
    if not paths:
        return None, None, "Datei fehlt"
    newest = max(paths, key=os.path.getmtime)
    extra = f"{len(paths)} Dateien" if ev.get("count") else ""
    return os.path.getmtime(newest), None, extra


def ev_log_regex(ev):
    try:
        with open(ev["path"], "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 65536))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return None, None, "Log fehlt"
    last = None
    for m in re.finditer(ev["regex"], text, re.M):
        last = m
    if not last:
        return None, None, "kein passender Logeintrag"
    ts = parse_ts(last.group(ev.get("ts_group", 1)), ev.get("ts_fmt", "iso"))
    ok = None
    if ev.get("ok_group"):
        ok = last.group(ev["ok_group"]) == str(ev.get("ok_value", "0"))
    return ts, ok, ""


def _dig(obj, path):
    for key in path.split("."):
        if isinstance(obj, dict):
            obj = obj.get(key)
        else:
            return None
    return obj


def ev_json(ev):
    try:
        with urllib.request.urlopen(ev["url"], timeout=ev.get("timeout", 5)) as r:
            data = json.load(r)
    except Exception:  # noqa: BLE001
        return None, None, "Quelle nicht erreichbar"
    val = _dig(data, ev["path"])
    ts = parse_ts(val, ev.get("fmt", "iso"))
    return ts, None, "" if ts else "Zeitstempel fehlt"


def ev_journal(ev):
    """Zeitpunkt der letzten Journal-Zeile einer Einheit (nur der Zeitstempel, nie der Inhalt)."""
    cmd = ["journalctl"] + (["--user"] if ev.get("user") else []) + ["-u", ev["unit"], "-n", "1", "--no-pager", "-o", "short-unix"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=8, env=_env()).stdout.strip().splitlines()
        m = re.match(r"(\d{9,11})\.\d+", out[-1]) if out else None
        return (float(m.group(1)), None, "") if m else (None, None, "kein Journal-Eintrag")
    except Exception:  # noqa: BLE001
        return None, None, "Journal nicht lesbar"


def ev_cron_log(ev):
    """Letzter Start eines Cron-Jobs laut Journal (Zeile 'CRON ... CMD (...match...)'); belegt den Start, nicht das Ergebnis."""
    try:
        out = subprocess.run(["journalctl", "-t", "CRON", "--since", ev.get("since", "-3 days"), "--no-pager", "-o", "short-unix"],
                             capture_output=True, text=True, timeout=20, env=_env()).stdout
    except Exception:  # noqa: BLE001
        return None, None, "Journal nicht lesbar"
    last = None
    for ln in out.splitlines():
        if ev["match"] in ln and "CMD" in ln:
            m = re.match(r"(\d{9,11})\.\d+", ln)
            if m:
                last = float(m.group(1))
    return (last, None, "") if last else (None, None, "kein Cron-Start im Journal")


EVIDENCE = {"file_mtime": ev_file_mtime, "log_regex": ev_log_regex, "json": ev_json, "journal": ev_journal, "cron_log": ev_cron_log}


def _env():
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return env


def get_evidence(ev):
    fn = EVIDENCE.get((ev or {}).get("type"))
    if not fn:
        return None, None, "kein Nachweis konfiguriert"
    try:
        return fn(ev)
    except Exception as e:  # noqa: BLE001
        return None, None, f"Nachweis-Fehler: {type(e).__name__}"


# ───────────────────────── Docker ─────────────────────────
class _Unix(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=5)
        self._path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        s.connect(self._path)
        self.sock = s


def docker_get(path):
    if DOCKER_URL.startswith("unix://"):
        conn = _Unix(DOCKER_URL[len("unix://"):])
    else:
        host, _, port = DOCKER_URL.replace("http://", "").partition(":")
        conn = http.client.HTTPConnection(host, int(port or 2375), timeout=5)
    try:
        conn.request("GET", path)
        r = conn.getresponse()
        body = r.read()
        return r.status, (json.loads(body) if body[:1] in (b"{", b"[") else None)
    finally:
        conn.close()


# ───────────────────────── Eintragsarten ─────────────────────────
def base_item(it, group_default):
    return {"id": it["id"], "name": it.get("name", it["id"]), "desc": it.get("desc", ""), "kind": it["kind"],
            "group": it.get("group", group_default), "status": "unknown", "detail": "", "last_run": None,
            "last_result": None, "next_run": None, "schedule": it.get("schedule_text", ""), "since": None}


def do_container(it, now):
    out = base_item(it, "Container")
    try:
        code, d = docker_get(f"/containers/{it['container']}/json")
    except Exception as e:  # noqa: BLE001
        out.update(status="unknown", detail=f"Docker nicht erreichbar ({type(e).__name__})")
        return [out]
    if code == 404 or not d:
        out.update(status="off" if it.get("optional") else "fail", detail="Container nicht vorhanden")
        return [out]
    st = d["State"]
    started = parse_ts(st.get("StartedAt"), "iso")
    health = (st.get("Health") or {}).get("Status")
    restarts = d.get("RestartCount", 0)
    out["since"] = started
    if st.get("Restarting"):
        out.update(status="warn", detail="startet ständig neu")
    elif st.get("Status") != "running":
        out.update(status="off" if it.get("optional") else "fail",
                   detail=f"beendet (Exit {st.get('ExitCode')}) vor {human_ago(now - (parse_ts(st.get('FinishedAt'), 'iso') or now))}")
    elif health == "unhealthy":
        out.update(status="fail", detail="Health-Check schlägt fehl")
    elif health == "starting":
        out.update(status="warn", detail="startet noch")
    else:
        out.update(status="ok", detail="")
    if out["status"] == "ok" and restarts and started and now - started < 86400 * 2:
        out.update(status="warn", detail=f"{restarts} Neustarts seit dem letzten Start")
    return [out]


def do_systemd(it, now):
    out = base_item(it, "Dienste")
    base = ["systemctl"] + (["--user"] if it.get("user") else [])
    try:
        active = subprocess.run(base + ["is-active", it["unit"]], capture_output=True, text=True, timeout=8, env=_env()).stdout.strip()
        show = subprocess.run(base + ["show", it["unit"], "-p", "ActiveEnterTimestamp", "-p", "NRestarts"], capture_output=True,
                              text=True, timeout=8, env=_env()).stdout
    except Exception as e:  # noqa: BLE001
        out.update(status="unknown", detail=f"systemctl nicht lesbar ({type(e).__name__})")
        return [out]
    m = re.search(r"ActiveEnterTimestamp=\w+ (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", show)
    if m:
        out["since"] = parse_ts(m.group(1), "%Y-%m-%d %H:%M:%S")
    if active == "active":
        out.update(status="ok")
    elif active in ("activating", "reloading"):
        out.update(status="warn", detail=active)
    else:
        out.update(status="off" if it.get("optional") else "fail", detail=f"Zustand: {active or 'unbekannt'}")
    return [out]


def do_job(it, now):
    out = base_item(it, "Aufgaben")
    sched = it.get("schedule", {})
    crons = [Cron(e) for e in ([sched["cron"]] if sched.get("cron") else sched.get("crons", []))]
    every_s = sched.get("every_s")
    if not out["schedule"]:
        out["schedule"] = " · ".join(human_cron(c.expr) for c in crons) if crons else (f"alle {every_s // 3600} Std." if every_s and every_s >= 3600 else f"alle {(every_s or 0) // 60} Min.")
    last, ok, extra = get_evidence(it.get("evidence"))
    grace = it.get("grace_s", 600)
    status, detail, nxt = judge_job(crons, every_s, last, ok, now, grace)
    out.update(status=status, detail=detail or ("" if status == "ok" else extra), last_run=last,
               last_result=None if ok is None else ("ok" if ok else "fail"), next_run=nxt)
    if status == "ok" and extra:
        out["detail"] = extra
    return [out]


def do_fresh(it, now):
    out = base_item(it, "Daten")
    last, _, extra = get_evidence(it.get("evidence"))
    max_age = it.get("max_age_s", 86400)
    out["last_run"] = last
    if last is None:
        out.update(status="unknown", detail=extra or "kein Nachweis")
    elif now - last > max_age:
        out.update(status="warn" if it.get("warn_only") else "fail", detail=f"zuletzt vor {human_ago(now - last)} (erwartet höchstens {human_ago(max_age)})")
    else:
        out.update(status="ok", detail=extra)
    return [out]


def do_http(it, now):
    out = base_item(it, "Dienste")
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(it["url"], headers={"User-Agent": "ops-agent/1"})
        try:
            with urllib.request.urlopen(req, timeout=it.get("timeout", 5)) as r:
                code, body = r.status, r.read(200000)
        except urllib.error.HTTPError as e:
            code, body = e.code, b""
    except Exception as e:  # noqa: BLE001
        out.update(status="fail", detail=f"nicht erreichbar ({type(e).__name__})")
        return [out]
    ms = round((time.monotonic() - t0) * 1000)
    okc = it.get("ok_codes", [200, 204, 301, 302, 303, 307, 308, 401, 403])
    if code not in okc:
        out.update(status="fail", detail=f"HTTP {code}")
        return [out]
    chk = it.get("json_equals")
    if chk:
        try:
            val = _dig(json.loads(body), chk["path"])
        except Exception:  # noqa: BLE001
            val = None
        if val != chk["value"]:
            out.update(status="fail", detail=f"{chk['path']} = {val!r}, erwartet {chk['value']!r}")
            return [out]
    out.update(status="ok", detail=f"{ms} ms")
    return [out]


def do_prom_targets(it, now):
    out = base_item(it, "Dienste")
    try:
        with urllib.request.urlopen(it["url"].rstrip("/") + "/api/v1/targets", timeout=5) as r:
            t = json.load(r)["data"]["activeTargets"]
    except Exception as e:  # noqa: BLE001
        out.update(status="fail", detail=f"Prometheus nicht erreichbar ({type(e).__name__})")
        return [out]
    bad = [x["labels"].get("job", "?") for x in t if x.get("health") != "up"]
    out.update(status="ok" if not bad else "fail", detail=f"{len(t) - len(bad)} von {len(t)} Zielen up" + (f", down: {', '.join(bad)}" if bad else ""))
    return [out]


def do_gap(it, now):
    out = base_item(it, "Lücken")
    out.update(status="warn", detail=it.get("detail", "nicht eingerichtet"))
    return [out]


def do_health(it, now):
    """Hardware-Gesundheit: ein Eintrag je Komponente aus der JSON-Datei des Sammlers (health_collect.py), Gruppe 'Hardware'.
    Ist die Datei zu alt, wird alles 'unbekannt' (lieber keine Aussage als eine veraltete)."""
    group = it.get("group", "Hardware")
    prefix = it.get("prefix", "hw")
    try:
        with open(it["file"], encoding="utf-8") as f:
            data = json.load(f)
        comps = data["components"]
    except Exception:  # noqa: BLE001
        x = base_item({"id": prefix + "-datei", "name": "Hardware-Messung", "kind": "health", "group": group}, group)
        x.update(status="unknown", detail="Messdatei fehlt oder ist unlesbar")
        return [x]
    age = now - (data.get("ts") or 0)
    stale = age > it.get("max_age_s", 1800)
    out = []
    for c in comps:
        x = base_item({"id": f"{prefix}-{c['id']}", "name": c["name"], "desc": c.get("role", ""), "kind": "health", "group": group}, group)
        x["health"] = {"type": c.get("type"), "temp": c.get("temp"), "wear": c.get("wear"), "facts": c.get("facts", [])}
        if stale:
            x.update(status="unknown", detail=f"Messung vor {human_ago(age)} veraltet")
        else:
            x.update(status=c.get("status", "unknown"), detail=c.get("summary", ""), last_run=data.get("ts"))
        out.append(x)
    return out


KINDS = {"container": do_container, "systemd": do_systemd, "job": do_job, "fresh": do_fresh, "http": do_http,
         "prom_targets": do_prom_targets, "gap": do_gap, "health": do_health}


def collect(cfg, now=None):
    now = now or time.time()
    items = []
    for it in cfg.get("items", []):
        try:
            items.extend(KINDS[it["kind"]](it, now))
        except Exception as e:  # noqa: BLE001 - ein kaputter Eintrag darf die Antwort nie verhindern
            x = base_item({"id": it.get("id", "?"), "name": it.get("name", it.get("id", "?")), "kind": it.get("kind", "?")}, "Fehler")
            x.update(status="unknown", detail=f"Prüfung fehlgeschlagen ({type(e).__name__})")
            items.append(x)
    return {"host": cfg.get("host"), "title": cfg.get("title"), "ts": now, "items": items}


# ───────────────────────── Server ─────────────────────────
_cache = {"t": 0, "body": b"{}"}
_lock = threading.Lock()


def current(cfg):
    with _lock:
        if time.time() - _cache["t"] > CACHE_S:
            _cache["body"] = json.dumps(collect(cfg), ensure_ascii=False, allow_nan=False).encode("utf-8")
            _cache["t"] = time.time()
        return _cache["body"]


def make_handler(cfg):
    allowed = set(cfg.get("allowed", ["127.0.0.1"]))

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            if "*" not in allowed and self.client_address[0] not in allowed:
                return self._send(403, b"{}")
            path = self.path.split("?", 1)[0]
            if path == "/healthz":
                return self._send(200, b"ok", "text/plain")
            if path == "/ops.json":
                return self._send(200, current(cfg))
            if path.startswith("/relay/"):
                # Ausliefern des Zustands eines Rechners, der nicht direkt erreichbar ist und seinen Zustand selbst herschickt
                # (VM auf der NAS per macvtap: Host und Gast sehen sich nicht; Laptop: Windows-Firewall).
                rid = path[len("/relay/"):]
                if rid not in cfg.get("accept_push", {}):
                    return self._send(404, b"{}")
                limit = cfg.get("push_max_age_s", 120)
                if isinstance(limit, dict):                      # je Absender: VM 2 Minuten, Laptop (oft aus) viele Stunden
                    limit = limit.get(rid, 120)
                with _push_lock:
                    got = _pushed.get(rid)
                if not got or time.time() - got[0] > limit:
                    return self._send(502, b"{}")
                return self._send(200, got[1])
            self._send(404, b"{}")

        def do_POST(self):  # noqa: N802
            path = self.path.split("?", 1)[0]
            if not path.startswith("/push/"):
                return self._send(404, b"{}")
            rid = path[len("/push/"):]
            if self.client_address[0] not in cfg.get("accept_push", {}).get(rid, []):
                return self._send(403, b"{}")
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 1_000_000:
                    return self._send(400, b"{}")
                body = self.rfile.read(n)
                if not isinstance(json.loads(body).get("items"), list):
                    return self._send(400, b"{}")
            except Exception:  # noqa: BLE001
                return self._send(400, b"{}")
            with _push_lock:
                _pushed[rid] = (time.time(), body)
            try:                                   # auf Platte sichern, damit ein Neustart des Agenten die Meldung nicht vergisst
                os.makedirs(PUSH_DIR, exist_ok=True)
                with open(os.path.join(PUSH_DIR, rid + ".json"), "wb") as f:
                    f.write(body)
            except OSError:
                pass
            self._send(200, b"{}")

        def log_message(self, *args):
            pass

    return Handler


_pushed = {}
_push_lock = threading.Lock()
PUSH_DIR = os.path.join(BASE, "push")


def _load_pushed():
    try:
        for fn in os.listdir(PUSH_DIR):
            if fn.endswith(".json"):
                p = os.path.join(PUSH_DIR, fn)
                with open(p, "rb") as f:
                    _pushed[fn[:-5]] = (os.path.getmtime(p), f.read())
    except OSError:
        pass


def push_loop(cfg):
    """Zustand regelmaessig an einen anderen Agenten schicken (nur ausgehende Verbindung noetig)."""
    pt = cfg["push_to"]
    while True:
        try:
            body = json.dumps(collect(cfg), ensure_ascii=False, allow_nan=False).encode("utf-8")
            req = urllib.request.Request(pt["url"], body, {"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=10).read()
        except Exception:  # noqa: BLE001 - beim naechsten Takt wieder
            pass
        time.sleep(pt.get("every_s", 30))


def main():
    with open(CFG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    _load_pushed()
    if cfg.get("push_to"):
        threading.Thread(target=push_loop, args=(cfg,), daemon=True).start()
    port = int(os.environ.get("PORT", cfg.get("port", 9102)))
    print(f"ops-agent {cfg.get('host')} auf :{port}, {len(cfg.get('items', []))} Eintraege", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(cfg)).serve_forever()


if __name__ == "__main__":
    main()
