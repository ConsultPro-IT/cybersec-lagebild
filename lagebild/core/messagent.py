#!/usr/bin/env python3
"""Messagent: meldet dem Sammler des Lagebilds die Kennzahlen und Auffaelligkeiten eines Linux-Rechners.

Nur lesend, nur Standardbibliothek, laeuft als normaler Benutzer ohne sudo. Feste Abfragen, keine Eingaben von aussen:
/proc (Prozessor, Speicher, Laufzeit, Last), statvfs (Platten), thermal_zone/nvidia-smi (Temperatur, GPU), `docker ps`/`docker inspect`
(Container und ihre Gesundheit), `systemctl --failed`, `apt list --upgradable`, /var/run/reboot-required.
Es gibt keinen Schreib-Endpunkt (POST/PUT/DELETE -> 405) und keine Befehle aus der Anfrage.

    python3 messagent.py            # Dienst auf Port 9102 (MESSAGENT_PORT), antwortet nur den erlaubten Adressen
    python3 messagent.py --once     # ein Durchlauf, JSON auf die Standardausgabe (zum Pruefen von Hand, startet nichts)
    python3 messagent.py --inventar # die Bestandsaufnahme fuer den Sicherheits-Waechter als Text (GET /inventar liefert sie als JSON)

Umgebung: MESSAGENT_ALLOW (Adressen, Standard nur 127.0.0.1), MESSAGENT_ALLOW_NETS (z. B. 172.16.0.0/12 fuer
Container auf der NAS), MESSAGENT_DISKS (Einhaengepunkte, Standard "/"), MESSAGENT_PORT.
Druckwerte: aus /proc/pressure/memory und /proc/pressure/io (Linux-PSI, gibt es seit Kernel 4.20) entstehen die Eintraege "Speicherdruck"
(sys:memory: Warnung, wenn Prozesse auf Speicher warten oder der Swap stark belegt und der Speicher knapp ist) und "Platten-Wartezeit"
(sys:io); Schwellen siehe MEM_FULL_*, SWAP_WARN_PCT, IO_FULL_WARN. Kennzahlen swap, psi_mem, psi_io (1-Min-Mittel) kommen dazu.
Sicherungen (nur wo es sie gibt, z. B. auf der Buero-NAS): liegt das Protokoll der naechtlichen Sicherungsjobs vor
(MESSAGENT_BACKUP_LOG, Standard /volume1/Backups/logs/cron.log), meldet der Messagent je Job im Zeitplan (MESSAGENT_BACKUP_CRON,
Standard /etc/cron.d/nas-backups) den Stand: letzter Erfolg, Fehlschlaege seither, Grund. Beides wird nur gelesen.
Antwort GET /snapshot: {ts, host, agent, items[], metrics{}, docker, disks[]} im Format des ops-agent (items) plus Kennzahlen.
Antwort GET /inventar: {rc, out, err, ms}, out = Bestandsaufnahme im Format von audit/sammeln_linux.sh (fuer den Sicherheits-Waechter).
"""
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "messagent/2"
PORT = int(os.environ.get("MESSAGENT_PORT", "9102"))
ALLOW = {"127.0.0.1", "::1"} | set(filter(None, (x.strip() for x in os.environ.get("MESSAGENT_ALLOW", "").split(","))))
ALLOW_NETS = [ipaddress.ip_network(x.strip()) for x in os.environ.get("MESSAGENT_ALLOW_NETS", "").split(",") if x.strip()]
DISKS = [d.strip() for d in os.environ.get("MESSAGENT_DISKS", "/").split(",") if d.strip()]
ENV = {"LC_ALL": "C", "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")}
CACHE_S = 10          # Antworten fuer so lange wiederverwenden (der Sammler fragt alle 20 s)
UPDATES_CACHE_S = 1800   # apt aendert sich langsam und kostet ein bis zwei Sekunden
DELIM = "<|>"
BACKUP_LOG = os.environ.get("MESSAGENT_BACKUP_LOG", "/volume1/Backups/logs/cron.log")
BACKUP_CRON = os.environ.get("MESSAGENT_BACKUP_CRON", "/etc/cron.d/nas-backups")
BACKUP_MAX_AGE_H = float(os.environ.get("MESSAGENT_BACKUP_MAX_AGE_H", "36"))   # taegliche Jobs: laenger ohne Erfolg = Warnung
BACKUP_FAIL_AGE_H = float(os.environ.get("MESSAGENT_BACKUP_FAIL_AGE_H", "72"))  # laenger ohne Erfolg = Stoerung
BACKUP_RUNNING_H = 12.0   # ein Lauf ohne Ergebnis gilt bis dahin als laufend, danach als ohne Ergebnis beendet
BACKUP_TAIL = 1_000_000   # vom Protokoll nur das Ende lesen (das Protokoll waechst seit Monaten, ca. 2 MB)


def allowed(ip):
    if ip in ALLOW:
        return True
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    return any(a in n for n in ALLOW_NETS)


def run(argv, timeout=8, cap=200000):
    """(Rueckgabecode, Ausgabe). 127 = Programm fehlt, 124 = Zeitgrenze."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=ENV, stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout or "")[-cap:], (p.stderr or "")[-2000:]
    except FileNotFoundError:
        return 127, "", "nicht vorhanden"
    except subprocess.TimeoutExpired:
        return 124, "", "Zeitgrenze"
    except Exception as e:  # noqa: BLE001
        return 1, "", type(e).__name__


def read(path, n=65536):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(n)
    except OSError:
        return ""


# ---------------------------------------------------------------- Kennzahlen aus /proc
def parse_cpu_line(text):
    """Erste Zeile von /proc/stat -> (Leerlauf, Gesamt) in Ticks; None, wenn nicht lesbar."""
    for line in text.splitlines():
        if line.startswith("cpu "):
            v = [int(x) for x in line.split()[1:]]
            if len(v) >= 5:
                idle = v[3] + (v[4] if len(v) > 4 else 0)   # idle + iowait
                return idle, sum(v[:8])
    return None


def cpu_percent(a, b):
    if not a or not b or b[1] <= a[1]:
        return None
    return round(100.0 * (1 - (b[0] - a[0]) / (b[1] - a[1])), 1)


def mem_percent(text):
    m = {k: int(v) for k, v in re.findall(r"^(\w+):\s+(\d+)", text, re.M)}
    if not m.get("MemTotal") or "MemAvailable" not in m:
        return None
    return round(100.0 * (1 - m["MemAvailable"] / m["MemTotal"]), 1)


def uptime_seconds(text):
    try:
        return float(text.split()[0])
    except (IndexError, ValueError):
        return None


def load1(text):
    try:
        return float(text.split()[0])
    except (IndexError, ValueError):
        return None


class Cpu:
    """Prozessorlast aus zwei Messpunkten; ein Hintergrundfaden misst alle 5 Sekunden."""

    def __init__(self):
        self.last, self.pct = parse_cpu_line(read("/proc/stat", 512)), None

    def sample(self):
        now = parse_cpu_line(read("/proc/stat", 512))
        p = cpu_percent(self.last, now)
        if p is not None:
            self.pct = p
        self.last = now

    def start(self):
        def loop():
            while True:
                time.sleep(5)
                self.sample()
        threading.Thread(target=loop, daemon=True).start()


def disk_info(path):
    try:
        s = os.statvfs(path)
    except (OSError, AttributeError):   # AttributeError: kein statvfs (nur Windows, nur fuer Tests)
        return None
    total, avail = s.f_blocks * s.f_frsize, s.f_bavail * s.f_frsize
    used = s.f_blocks * s.f_frsize - s.f_bfree * s.f_frsize
    if total <= 0:
        return None
    return {"mount": path, "used_pct": round(100.0 * used / (used + avail), 1) if used + avail else 0.0,
            "free_gb": round(avail / 1e9, 1), "total_gb": round(total / 1e9, 1)}


def temperatures():
    """(hoechste CPU/Board-Temperatur, GPU-Temperatur, GPU-Auslastung, GPU-Leistung); fehlende Werte None."""
    best = None
    try:
        for z in os.listdir("/sys/class/thermal"):
            if z.startswith("thermal_zone"):
                try:
                    t = int(read("/sys/class/thermal/%s/temp" % z, 32).strip()) / 1000.0
                except ValueError:
                    continue
                if 0 < t < 130:
                    best = t if best is None else max(best, t)
    except OSError:
        pass
    gtemp = gutil = gpow = None
    rc, out, _ = run(["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu,power.draw", "--format=csv,noheader,nounits"], 6)
    if rc == 0 and out.strip():
        parts = [p.strip() for p in out.strip().splitlines()[0].split(",")]

        def num(i):
            try:
                return float(parts[i])
            except (IndexError, ValueError):
                return None
        gtemp, gutil, gpow = num(0), num(1), num(2)
    return best, gtemp, gutil, gpow


# ---------------------------------------------------------------- Auffaelligkeiten
BROKEN_HEALTHCHECK = re.compile(r"executable file not found|OCI runtime exec failed|no such file or directory|not found in \$PATH", re.I)


def short(text, n=110):
    return re.sub(r"\s+", " ", (text or "")).strip()[:n]


def item(iid, name, kind, group, status, detail="", desc=""):
    return {"id": iid, "name": name, "desc": desc, "kind": kind, "group": group, "status": status, "detail": detail,
            "last_run": None, "last_result": None, "next_run": None, "schedule": "", "since": None}


def parse_docker_ps(text):
    """Zeilen 'Name<|>Bild<|>Zustand<|>Status' -> Liste von Woerterbuechern."""
    out = []
    for line in text.splitlines():
        p = line.split(DELIM)
        if len(p) >= 4:
            out.append({"name": p[0], "image": p[1], "state": p[2], "status": p[3]})
    return out


def parse_docker_inspect(text):
    """Datensaetze 'Name<|>Zustand<|>Exitcode<|>OOM<|>Neustarts<|>Gesundheit<|>Fehlserie<|>letzte Ausgabe<|>@@' -> {Name: Daten}.
    Die letzte Ausgabe des Healthchecks kann Zeilenumbrueche enthalten, darum trennt die Endemarke '<|>@@' die Datensaetze."""
    out = {}
    for rec in text.split(DELIM + "@@"):
        p = rec.strip("\n").split(DELIM, 8)
        if len(p) >= 9:
            out[p[0].lstrip("/")] = {"state": p[1], "exit": int(p[2]) if p[2].lstrip("-").isdigit() else 0, "oom": p[3] == "true",
                                     "restarts": int(p[4]) if p[4].isdigit() else 0, "health": p[5], "streak": p[6],
                                     "finished": parse_time(p[7]), "log": p[8]}
    return out


def parse_time(text):
    """Docker-Zeitstempel (RFC 3339, Nanosekunden) -> Unix-Zeit; None bei 'nie' (0001-01-01) oder Unlesbarem."""
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)", (text or "").strip())
    if not m or m.group(1) == "0001":
        return None
    import calendar
    return float(calendar.timegm(tuple(int(x) for x in m.groups()) + (0, 0, 0)))


def container_item(c, ins, now=None):
    """Ein Punkt je Container. Beendet mit Code 0 = Einmal-Container (aus, keine Meldung); Code != 0: bis 3 Tage nach dem Ende eine
    Warnung, danach nur 'kein Nachweis' (Hinweis), nach 30 Tagen ein alter Rest (aus); ungesund = Warnung, ausser der Healthcheck
    selbst ist kaputt (Programm im Image fehlt): dann nur 'kein Nachweis'; angelegt, aber nie gestartet = aus."""
    now = now or time.time()
    name, st = c["name"], (ins or {})
    tag = c["image"].split("/")[-1][:50]
    iid, nm = "c:" + name, "Container " + name
    state = (c["state"] or st.get("state") or "").lower()
    if state == "running":
        h = st.get("health", "none")
        if h == "unhealthy":
            if BROKEN_HEALTHCHECK.search(st.get("log", "")):
                return item(iid, nm, "container", "Container", "unknown", "Healthcheck selbst defekt (%s); der Dienst laeuft: %s" % (short(st.get("log"), 70), c["status"]), tag)
            return item(iid, nm, "container", "Container", "warn", "Healthcheck schlaegt fehl (%s Fehlversuche): %s" % (st.get("streak", "?"), short(st.get("log"), 70)), tag)
        return item(iid, nm, "container", "Container", "ok", c["status"], tag)
    if state == "restarting":
        return item(iid, nm, "container", "Container", "warn", "startet staendig neu (%d Neustarts)" % st.get("restarts", 0), tag)
    if state == "exited":
        code, fin = st.get("exit", 0), st.get("finished")
        if code == 0:
            return item(iid, nm, "container", "Container", "off", "beendet (Code 0), Einmal-Aufgabe oder bewusst gestoppt", tag)
        age = (now - fin) / 86400.0 if fin else None
        what = "beendet mit Code %d%s" % (code, " (Speicher erschoepft)" if st.get("oom") else "")
        if age is None or age <= 3:
            return item(iid, nm, "container", "Container", "warn", "%s: %s" % (what, c["status"]), tag)
        if age <= 30:
            return item(iid, nm, "container", "Container", "unknown", "%s, seit %d Tagen nicht neu gestartet" % (what, int(age)), tag)
        return item(iid, nm, "container", "Container", "off", "alter Rest: %s, seit %d Tagen" % (what, int(age)), tag)
    if state == "created":
        return item(iid, nm, "container", "Container", "off", "angelegt, nie gestartet", tag)
    return item(iid, nm, "container", "Container", "warn", "Zustand %s: %s" % (state or "unbekannt", c["status"]), tag)


def docker_part():
    """(Punkte, laufende Container, Zustand 'ok'|'nicht installiert'|'kein Zugriff')."""
    fmt = DELIM.join(["{{.Names}}", "{{.Image}}", "{{.State}}", "{{.Status}}"])
    rc, out, err = run(["docker", "ps", "-a", "--format", fmt], 10)
    if rc == 127:
        return [], None, "nicht installiert"
    if rc != 0:
        return [], None, "kein Zugriff"
    cs = parse_docker_ps(out)
    ins = {}
    if cs:
        ifmt = DELIM.join(["{{.Name}}", "{{.State.Status}}", "{{.State.ExitCode}}", "{{.State.OOMKilled}}", "{{.RestartCount}}",
                           "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}",
                           "{{if .State.Health}}{{.State.Health.FailingStreak}}{{else}}0{{end}}", "{{.State.FinishedAt}}",
                           "{{if .State.Health}}{{with .State.Health.Log}}{{(index . 0).Output}}{{end}}{{end}}", "@@"])
        rc2, out2, _ = run(["docker", "inspect", "--format", ifmt] + [c["name"] for c in cs], 12)
        if rc2 == 0:
            ins = parse_docker_inspect(out2)
    now = time.time()
    items = [container_item(c, ins.get(c["name"]), now) for c in cs]
    return items, sum(1 for c in cs if c["state"] == "running"), "ok"


def failed_units():
    rc, out, _ = run(["systemctl", "--failed", "--no-legend", "--plain"], 6)
    items = []
    if rc == 0:
        for line in out.splitlines():
            p = line.split()
            if p and re.match(r"^[\w@.:\\-]+\.(service|socket|timer|mount)$", p[0]):
                items.append(item("unit:" + p[0], "Dienst " + p[0], "systemd", "Dienste", "warn", "fehlgeschlagen (systemd)"))
    return items


_updates = {"ts": 0, "val": None}


def pending_updates(now=None):
    """(ausstehend, davon Sicherheit) oder None; 30 Minuten zwischengespeichert."""
    now = now or time.time()
    if now - _updates["ts"] < UPDATES_CACHE_S:
        return _updates["val"]
    rc, out, _ = run(["apt", "list", "--upgradable"], 25)
    val = None
    if rc == 0:
        lines = [l for l in out.splitlines() if "/" in l and "[" in l]
        val = (len(lines), sum(1 for l in lines if "-security" in l))
    _updates.update(ts=now, val=val)
    return val


def update_item(val):
    if not val:
        return None
    total, sec = val
    return item("sys:updates", "Ausstehende Updates", "updates", "Dienste", "warn" if sec else "ok",
                "%d ausstehend, davon %d Sicherheits-Updates" % (total, sec))


def reboot_item(now=None):
    now = now or time.time()
    try:
        age = (now - os.stat("/var/run/reboot-required").st_mtime) / 86400.0
    except OSError:
        return None
    return item("sys:reboot", "Neustart ausstehend", "reboot", "Dienste", "warn" if age >= 14 else "unknown",
                "seit %d Tag(en) (Kernel- oder Bibliotheks-Update eingespielt, Neustart fehlt)" % int(age))


# ---------------------------------------------------------------- Speicherdruck und Platten-Wartezeit (/proc/pressure)
# Die Auslastung in Prozent sagt wenig: Ein Rechner mit 82 % Speicher und halb vollem Swap auf einer Festplatte laeuft ruhig, bis ein
# Lesevorgang mehr Seitencache braucht, dann stehen alle Prozesse (GitLab antwortete bis zu 14 s). Der Kern fuehrt dafuer Druckwerte
# (PSI): der Anteil der Zeit, in der Prozesse auf Speicher oder Platte warten, gemittelt ueber 10 s, 60 s und 5 Minuten.
MEM_FULL_WARN = 5.0       # Speicherdruck (full, 5-Min-Mittel in %): warten alle Prozesse darauf, ist es eine Warnung
MEM_FULL_FAIL = 40.0      # ... und ab diesem 1-Min-Mittel (zusaetzlich 5-Min-Mittel >= MEM_FULL_FAIL_SLOW) eine Stoerung
MEM_FULL_FAIL_SLOW = 15.0   # (ein kurzer Spitzenwert, etwa beim Laden eines Modells, ist keine Stoerung)
SWAP_WARN_PCT = 40.0      # Swap so weit belegt UND Speicher mindestens zu MEM_WARN_PCT belegt: knapp, auch wenn gerade nichts wartet
MEM_WARN_PCT = 75.0
IO_FULL_WARN = 30.0       # Platten-Wartezeit (full, 5-Min-Mittel in %); nur Warnung, Sicherungen und Modellstarts duerfen kurz hoch sein


def parse_pressure(text):
    """Inhalt von /proc/pressure/<memory|io|cpu> -> {"some": {"avg10": x, "avg60": y, "avg300": z}, "full": {...}}; leer, wenn nicht lesbar."""
    out = {}
    for line in (text or "").splitlines():
        p = line.split()
        if p and p[0] in ("some", "full"):
            vals = {}
            for kv in p[1:]:
                k, _, v = kv.partition("=")
                if k in ("avg10", "avg60", "avg300"):
                    try:
                        vals[k] = float(v)
                    except ValueError:
                        pass
            if vals:
                out[p[0]] = vals
    return out


def meminfo_values(text):
    """/proc/meminfo -> {"mem_pct", "swap_pct", "swap_used_gb", "swap_total_gb"}; nur, was sich berechnen laesst (kein Swap: swap_total_gb = 0)."""
    m = {k: int(v) for k, v in re.findall(r"^(\w+):\s+(\d+)", text or "", re.M)}
    out = {}
    if m.get("MemTotal") and "MemAvailable" in m:
        out["mem_pct"] = round(100.0 * (1 - m["MemAvailable"] / m["MemTotal"]), 1)
    if "SwapTotal" in m and "SwapFree" in m:
        used = max(0, m["SwapTotal"] - m["SwapFree"])
        out["swap_total_gb"] = round(m["SwapTotal"] / 1048576.0, 1)
        out["swap_used_gb"] = round(used / 1048576.0, 1)
        out["swap_pct"] = round(100.0 * used / m["SwapTotal"], 1) if m["SwapTotal"] else 0.0
    return out


def pressure_items(meminfo_text, mem_psi_text, io_psi_text):
    """Eintraege 'Speicherdruck' (sys:memory) und 'Platten-Wartezeit' (sys:io). Fehlt /proc/pressure (alter Kern), entfaellt der Eintrag dazu;
    ohne Druckwerte gilt fuer den Speicher nur die Swap-Regel."""
    items = []
    mv, mp, ip = meminfo_values(meminfo_text), parse_pressure(mem_psi_text), parse_pressure(io_psi_text)
    if "mem_pct" in mv:
        full = mp.get("full") or {}
        f60, f300 = full.get("avg60"), full.get("avg300")
        swap_txt = ("Swap %d %% (%.1f von %.1f GB)" % (round(mv["swap_pct"]), mv["swap_used_gb"], mv["swap_total_gb"])
                    if mv.get("swap_total_gb") else "kein Swap")
        base = "Speicher %d %% belegt, %s" % (round(mv["mem_pct"]), swap_txt)
        status, why = "ok", ""
        if f60 is not None and f300 is not None and f60 >= MEM_FULL_FAIL and f300 >= MEM_FULL_FAIL_SLOW:
            status, why = "fail", "Prozesse warten gerade auf Speicher (%d %% der letzten Minute, %d %% der letzten 5 Minuten)" % (round(f60), round(f300))
        elif f300 is not None and f300 >= MEM_FULL_WARN:
            status, why = "warn", "Prozesse haben in den letzten 5 Minuten %d %% der Zeit auf Speicher gewartet" % round(f300)
        elif mv.get("swap_pct", 0) >= SWAP_WARN_PCT and mv["mem_pct"] >= MEM_WARN_PCT:
            status, why = "warn", "Speicher knapp: der Swap ist schon stark belegt, bei der naechsten Lastspitze wird ausgelagert"
        elif f300 is not None:
            why = "keine Wartezeit durch Speichermangel"
        items.append(item("sys:memory", "Speicherdruck", "memory", "Dienste", status, base + ("; " + why if why else ""),
                          "Wartezeit durch Speichermangel (Linux-Druckwerte, PSI)"))
    full = ip.get("full") or {}
    if full.get("avg300") is not None:
        f300 = full["avg300"]
        status = "warn" if f300 >= IO_FULL_WARN else "ok"
        detail = ("Prozesse haben in den letzten 5 Minuten %d %% der Zeit auf die Platte gewartet" % round(f300)
                  if status == "warn" else "Wartezeit auf die Platte %d %% (5-Min-Mittel)" % round(f300))
        items.append(item("sys:io", "Platten-Wartezeit", "io", "Dienste", status, detail, "Wartezeit auf Lese- und Schreibzugriffe (Linux-Druckwerte, PSI)"))
    return items


# ---------------------------------------------------------------- Sicherungen (Protokoll der naechtlichen Jobs)
BACKUP_MARK = re.compile(r"^=== Backup (Start|OK|FEHLGESCHLAGEN): ([A-Za-z0-9_.-]+) \((\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d)\) ===\s*$")
BACKUP_CRON_LINE = re.compile(r"^\s*(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+\*\s+\S+\s+\S*run-backup\.sh\s+([A-Za-z0-9_.-]+)")
BACKUP_EXIT = re.compile(r"rsync Exit-Code: (\d+)")


def read_tail(path, n=BACKUP_TAIL):
    """Die letzten n Byte einer Datei als Text (ohne die angebrochene erste Zeile); None, wenn die Datei fehlt, "" wenn sie nicht lesbar ist."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return None
    try:
        with open(path, "rb") as f:
            if size > n:
                f.seek(size - n)
            raw = f.read(n)
    except OSError:
        return ""
    text = raw.decode("utf-8", "replace")
    return text.split("\n", 1)[1] if size > n and "\n" in text else text


def iso_epoch(text):
    import datetime
    try:
        return datetime.datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def parse_backup_log(text):
    """Protokoll -> {Job: [Lauf, ...]} nach Beginn sortiert. Lauf: {start, end, result ('ok'|'fail'|None), space, exit}.
    Zeilen zwischen den Marken werden nur auf zwei Hinweise durchsucht: 'No space left on device' und 'rsync Exit-Code: N'."""
    runs, open_runs, last = {}, {}, None
    for line in text.splitlines():
        m = BACKUP_MARK.match(line)
        if not m:
            if last is not None:
                if "No space left on device" in line:
                    last["space"] = True
                e = BACKUP_EXIT.search(line)
                if e:
                    last["exit"] = int(e.group(1))
            continue
        kind, job, stamp = m.groups()
        t = iso_epoch(stamp)
        if t is None:
            continue
        if kind == "Start":
            last = {"start": t, "end": None, "result": None, "space": False, "exit": None}
            runs.setdefault(job, []).append(last)
            open_runs[job] = last
        else:
            run_ = open_runs.pop(job, None)
            if run_ is None:   # Ende ohne Anfang im gelesenen Ausschnitt
                run_ = {"start": t, "end": None, "result": None, "space": False, "exit": None}
                runs.setdefault(job, []).append(run_)
            run_["end"], run_["result"] = t, "ok" if kind == "OK" else "fail"
            last = run_
    for lst in runs.values():
        lst.sort(key=lambda r: r["start"])
    return runs


def backup_schedule(cron_text):
    """Zeitplan {Job: (Stunde, Minute)} aus den (nicht auskommentierten) Zeilen mit run-backup.sh."""
    out = {}
    for line in (cron_text or "").splitlines():
        m = BACKUP_CRON_LINE.match(line)
        if m and not line.lstrip().startswith("#"):
            minute, hour, job = int(m.group(1)), int(m.group(2)), m.group(3)
            if 0 <= minute < 60 and 0 <= hour < 24:
                out[job] = (hour, minute)
    return out


def dauer_text(sec):
    sec = max(0, int(sec))
    if sec < 5400:
        return "%d Min." % max(1, round(sec / 60))
    if sec < 172800:
        return "%d Std." % round(sec / 3600)
    return "%d Tagen" % round(sec / 86400)


def stamp_text(t):
    lt = time.localtime(t)
    return "%02d.%02d. %02d:%02d" % (lt.tm_mday, lt.tm_mon, lt.tm_hour, lt.tm_min)


def next_daily(now, hm):
    lt = time.localtime(now)
    t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hm[0], hm[1], 0, 0, 0, -1))
    return t if t > now else t + 86400


def backup_item(job, runs, hm, now):
    """Ein Sicherungsjob -> Eintrag im Format des ops-agent. ok: letzter Erfolg juenger als BACKUP_MAX_AGE_H und kein Fehlschlag seither;
    warn: Fehlschlag seit dem Erfolg oder Erfolg aelter; fail: kein Erfolg seit BACKUP_FAIL_AGE_H oder nie im gelesenen Protokoll."""
    ok_ends = [r["end"] for r in runs if r["result"] == "ok"]
    last_ok = max(ok_ends) if ok_ends else None
    newest = runs[-1] if runs else None
    running = bool(newest and newest["result"] is None and now - newest["start"] <= BACKUP_RUNNING_H * 3600)
    # nicht erfolgreiche Laeufe seit dem letzten Erfolg (ein Lauf ohne Ergebnis, der laenger als BACKUP_RUNNING_H her ist, zaehlt mit)
    bad = [r for r in runs if (last_ok is None or r["start"] > last_ok)
           and (r["result"] == "fail" or (r["result"] is None and now - r["start"] > BACKUP_RUNNING_H * 3600))]
    age = None if last_ok is None else now - last_ok
    if last_ok is None:
        status = "fail"
    elif age > BACKUP_FAIL_AGE_H * 3600:
        status = "fail"
    elif age > BACKUP_MAX_AGE_H * 3600 or bad:
        status = "warn"
    else:
        status = "ok"
    parts = []
    if last_ok is not None:
        parts.append("letzter Erfolg vor %s (%s)" % (dauer_text(age), stamp_text(last_ok)))
    else:
        parts.append("im gelesenen Protokoll kein erfolgreicher Lauf")
    if bad:
        why = bad[-1]
        if any(r["space"] for r in bad):
            reason = "Ziel voll (No space left on device)"
        elif why["exit"]:
            reason = "rsync-Exit %d" % why["exit"]
        else:
            reason = "Lauf ohne Ergebnis im Protokoll" if why["result"] is None else "Fehler"
        parts.append("seitdem %s ohne Erfolg, zuletzt %s: %s" % ("1 Lauf" if len(bad) == 1 else "%d Läufe" % len(bad), stamp_text(why["start"]), reason))
    elif running:
        parts.append("Lauf seit %s" % stamp_text(newest["start"]))
    it = item("backup:" + job, "Sicherung " + job, "job", "Sicherungen", status, "; ".join(parts),
              "NAS zieht per rsync das Dateisystem von %s%s" % (job, ", täglich %02d:%02d" % hm if hm else ""))
    if newest:
        done = [r for r in runs if r["result"]]
        it["last_run"] = newest["start"]
        if running:
            it["last_result"] = None
        elif done and done[-1] is newest:
            it["last_result"] = "ok" if newest["result"] == "ok" else "fehlgeschlagen"
        else:
            it["last_result"] = "ohne Ergebnis"
    if hm:
        it["schedule"] = "täglich %02d:%02d" % hm
        it["next_run"] = next_daily(now, hm)
    return it


def backup_items(log_text, cron_text, now=None):
    """Alle Sicherungseintraege. log_text None = es gibt hier keine Sicherungen (keine Eintraege). Ist der Zeitplan leer (alle Zeilen
    auskommentiert), steht genau ein Eintrag 'pausiert' da: bewusst abgeschaltete Sicherungen sind kein Alarm."""
    now = now or time.time()
    if log_text is None:
        return []
    if log_text == "":
        return [item("backup:protokoll", "Sicherungen (NAS-Pull)", "job", "Sicherungen", "unknown", "Protokoll nicht lesbar (Rechte?)")]
    runs = parse_backup_log(log_text)
    sched = backup_schedule(cron_text)
    if cron_text is not None and not sched:
        return [item("backup:zeitplan", "Sicherungen (NAS-Pull)", "job", "Sicherungen", "off", "kein Zeitplan aktiv (%s ohne Eintrag)" % BACKUP_CRON)]
    jobs = sorted(sched) if sched else sorted(j for j, lst in runs.items() if lst and now - lst[-1]["start"] < 14 * 86400)
    return [backup_item(j, runs.get(j, []), sched.get(j), now) for j in jobs]


def backup_part(now=None):
    return backup_items(read_tail(BACKUP_LOG), read(BACKUP_CRON, 8192) if os.path.exists(BACKUP_CRON) else None, now)


# ---------------------------------------------------------------- Bestandsaufnahme fuer den Sicherheits-Waechter
def inventory_text():
    """Bestandsaufnahme im Format von audit/sammeln_linux.sh (Abschnitte '### NAME'), die der Waechter des Lagebilds liest:
    Betriebssystem, Kernel, installierte Pakete (Binaer, Quelle, Version), Haltemarkierungen, ausstehende Updates, Docker (laufende Container,
    ihre Images samt Etiketten). Nur lesend und OHNE Aufrufe in den Containern (kein docker exec): ueber das Innere der Container
    (deren Paketlisten) sagt diese Aufnahme nichts. Keine Schluessel, keine Umgebungsvariablen, keine Dateiinhalte ausser /etc/os-release."""
    o = []
    o.append("### OS")
    for ln in read("/etc/os-release", 4096).splitlines():
        if re.match(r"^(PRETTY_NAME|VERSION_ID|ID|VERSION_CODENAME)=", ln):
            o.append(ln)
    try:
        u = os.uname()
        o += ["KERNEL=" + u.release, "ARCH=" + u.machine]
    except AttributeError:   # kein os.uname (nur Windows, nur fuer Tests)
        pass
    dgx = [ln for ln in read("/etc/dgx-release", 4096).splitlines() if re.match(r"^DGX_(NAME|SWBUILD_DATE|SWBUILD_VERSION)=", ln)]
    if dgx:
        o += ["### DGX"] + dgx
    o += ["### BIOS", "BIOS_VERSION=" + read("/sys/class/dmi/id/bios_version", 128).strip(), "BIOS_DATE=" + read("/sys/class/dmi/id/bios_date", 128).strip()]
    o.append("### PAKETE (binary, source, version; Tab-getrennt)")
    rc, out, _ = run(["dpkg-query", "-W", "-f", r"${binary:Package}\t${source:Package}\t${source:Version}\t${Status}\n"], 30, cap=2_000_000)
    if rc == 0:
        for ln in out.splitlines():
            p = ln.split("\t")
            if len(p) == 4 and "ok installed" in p[3]:
                o.append("%s\t%s\t%s" % (p[0], p[1] or p[0], p[2]))
    o.append("### HOLDS")
    rc, out, _ = run(["apt-mark", "showhold"], 10)
    if rc == 0:
        o += [x for x in out.splitlines() if x.strip()]
    o.append("### UPGRADABLE")
    rc, out, _ = run(["apt", "list", "--upgradable"], 25, cap=500_000)
    if rc == 0:
        o += [x for x in out.splitlines() if "/" in x and "[" in x]
    o.append("### DOCKER")
    rc, out, _ = run(["docker", "--version"], 6)
    if rc == 0:
        o.append(out.strip().splitlines()[0] if out.strip() else "Docker version ?")
        rc, ids, _ = run(["docker", "ps", "-q"], 10)
        ids = ids.split()
        if rc == 0 and ids:
            o.append("--- Container (Name|Image-Referenz|Image-ID|Status)")
            rc, out, _ = run(["docker", "inspect", "-f", "{{.Name}}|{{.Config.Image}}|{{.Image}}|{{.State.Status}}"] + ids, 15)
            lines = [x for x in out.splitlines() if x.count("|") >= 3] if rc == 0 else []
            o += lines
            o.append("--- Images je ID (Id|erstellt|Tags|Labels)")
            for iid in sorted({x.split("|")[2] for x in lines}):
                rc, out, _ = run(["docker", "image", "inspect", "-f", "{{.Id}}|{{.Created}}|{{json .RepoTags}}|{{json .Config.Labels}}", iid], 10)
                if rc == 0 and out.strip():
                    o.append(out.strip().splitlines()[0])
    o.append("### LISTEN")
    rc, out, _ = run(["ss", "-tlnH"], 6)
    if rc == 0:
        o += sorted({ln.split()[3] for ln in out.splitlines() if len(ln.split()) > 3})[:80]
    o.append("### ENDE")
    return "\n".join(o) + "\n"


_inv_cache = {"ts": 0, "obj": None}
_inv_lock = threading.Lock()


def inventory_response(now=None):
    """Antwort auf GET /inventar: {rc, out, err, ms}. Eine Aufnahme gleichzeitig (Sperre), 60 Sekunden zwischengespeichert."""
    now = now or time.time()
    with _inv_lock:
        if _inv_cache["obj"] is None or now - _inv_cache["ts"] > 60:
            t0 = time.time()
            try:
                text, rc, err = inventory_text(), 0, ""
            except Exception as e:  # noqa: BLE001
                text, rc, err = "", 1, type(e).__name__
            _inv_cache.update(ts=now, obj={"rc": rc, "out": text, "err": err, "ms": round((time.time() - t0) * 1000)})
        return _inv_cache["obj"]


# ---------------------------------------------------------------- Zusammenstellen
_cpu = Cpu()
_cache = {"ts": 0, "obj": None}
_lock = threading.Lock()


def snapshot(now=None):
    now = now or time.time()
    items, cont, dstate = docker_part()
    items += failed_units()
    items += backup_part(now)
    meminfo, mem_psi, io_psi = read("/proc/meminfo", 4096), read("/proc/pressure/memory", 512), read("/proc/pressure/io", 512)
    items += pressure_items(meminfo, mem_psi, io_psi)
    for extra in (update_item(pending_updates(now)), reboot_item(now)):
        if extra:
            items.append(extra)
    disks = [d for d in (disk_info(p) for p in DISKS) if d]
    t_board, t_gpu, g_util, g_pow = temperatures()
    temps = [t for t in (t_board, t_gpu) if t is not None]
    temp = max(temps) if temps else None
    worst = max(disks, key=lambda d: d["used_pct"]) if disks else None
    m = {"cpu": _cpu.pct, "mem": mem_percent(meminfo), "disk": worst["used_pct"] if worst else None,
         "disk_free_gb": worst["free_gb"] if worst else None, "temp": temp, "gpu": g_util, "power": g_pow,
         "uptime": uptime_seconds(read("/proc/uptime", 64)), "load": load1(read("/proc/loadavg", 64)), "containers": cont,
         "swap": meminfo_values(meminfo).get("swap_pct"),
         "psi_mem": (parse_pressure(mem_psi).get("full") or {}).get("avg60"), "psi_io": (parse_pressure(io_psi).get("full") or {}).get("avg60")}
    return {"ts": now, "host": socket.gethostname(), "agent": VERSION, "items": items,
            "metrics": {k: v for k, v in m.items() if v is not None}, "docker": dstate, "disks": disks}


def cached_snapshot():
    with _lock:
        if _cache["obj"] is None or time.time() - _cache["ts"] > CACHE_S:
            _cache.update(obj=snapshot(), ts=time.time())
        return _cache["obj"]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if not allowed(self.client_address[0]):
            return self._send(403, {"error": "nicht erlaubt"})
        path = self.path.split("?")[0]
        if path == "/health":
            return self._send(200, {"ok": True, "agent": VERSION})
        if path == "/snapshot":
            try:
                return self._send(200, cached_snapshot())
            except Exception as e:  # noqa: BLE001
                return self._send(500, {"error": type(e).__name__})
        if path == "/inventar":
            return self._send(200, inventory_response())
        self._send(404, {"error": "unbekannt"})

    def do_POST(self):  # noqa: N802 - es gibt bewusst nichts zu schreiben (Body trotzdem lesen, damit die Verbindung nicht abbricht)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                self.rfile.read(min(n, 65536))
        except (ValueError, OSError):
            pass
        self._send(405, {"error": "nur lesend"})

    do_PUT = do_DELETE = do_PATCH = do_POST


def main():
    if "--inventar" in sys.argv:   # zum Pruefen von Hand: die Bestandsaufnahme als Text
        sys.stdout.write(inventory_text())
        return 0
    if "--once" in sys.argv:
        _cpu.sample()
        time.sleep(0.6)
        _cpu.sample()
        print(json.dumps(snapshot(), ensure_ascii=False, indent=1))
        return 0
    _cpu.start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    print("Messagent auf :%d, erlaubt: %s, Platten: %s" % (PORT, ", ".join(sorted(ALLOW) + [str(n) for n in ALLOW_NETS]), ",".join(DISKS)), flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
