#!/usr/bin/env python3
"""Hardware-Gesundheit eines Rechners (nur lesend, nur Standardbibliothek).

Liest je nach Konfiguration (health_<rechner>.json): SMART der Datentraeger (smartctl), RAID-Zustand (sysfs), btrfs-Fehlerzaehler,
Prozessor-/SoC-Temperatur, GPU-Drosselung, RAS-Fehler (rasdaemon), Kernel-Meldungen, eMMC-Lebensdauer und Ueberstrom-Ereignisse.
Schreibt das Ergebnis als JSON (health.json), das der Betriebs-Agent (ops_agent.py, Eintragsart "health") einliest.

Bewertung (ok / warn / fail):
  rot    SMART nicht bestanden, RAID degradiert, btrfs-Fehler, Medienfehler, umgelagerte/anstehende/nicht korrigierbare Sektoren,
         kritische NVMe-Warnung, Speicher-/MCE-Fehler, nicht korrigierte PCIe-Fehler, I/O-Fehler im Kernel, Temperatur weit ueber der Norm
  gelb   Verschleiss >= 80 %, Reserve niedrig, Temperatur erhoht, Abgleich laeuft, Zaehler, die in den letzten 7 Tagen gestiegen sind
         (CRC-Fehler, unsichere Abschaltungen, Fehlerprotokoll, korrigierte PCIe-Fehler, Ueberstrom), NVMe-Timeouts in 14 Tagen
Zaehler werden ueber ihren ANSTIEG bewertet (Zustandsdatei), nicht ueber den Absolutwert.

Aufruf: python3 health_collect.py --config health_nas.json --out health.json [--state state.json] [--loop 600]
Kein Selbsttest, keine Schreibzugriffe auf Datentraeger: smartctl wird nur zum Lesen aufgerufen (-H -A -i).
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

OK, WARN, FAIL, UNKNOWN = "ok", "warn", "fail", "unknown"
RANK = {OK: 0, UNKNOWN: 1, WARN: 2, FAIL: 3}
TREND_WINDOW = 7 * 86400


def worst(*states):
    return max(states, key=lambda s: RANK[s])


def de_int(n):
    return f"{int(n):,}".replace(",", ".")


def when(ts):
    return datetime.fromtimestamp(ts).strftime("%d.%m. %H:%M")


def read(path, default=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def run(cmd, timeout=60, sudo=False):
    if sudo:
        cmd = ["sudo", "-n"] + cmd
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # noqa: BLE001 - jede Stoerung heisst "nicht lesbar"
        return 127, "", type(e).__name__


class Trend:
    """Zaehler, die nur ueber ihren Anstieg bewertet werden. Erste Messung = Basis, ein Zuruecksetzen (Neustart) ist kein Anstieg."""

    def __init__(self, path, now):
        self.path, self.now, self.d = path, now, {}
        if path:
            try:
                self.d = json.load(open(path, encoding="utf-8"))
            except (OSError, ValueError):
                self.d = {}

    def bump(self, key, value, window=TREND_WINDOW):
        """Gibt (jungster_Anstieg_im_Fenster, Zeitpunkt_des_Anstiegs) zurueck."""
        prev = self.d.get(key)
        if prev is None or value < prev["value"]:
            self.d[key] = {"value": value, "changed": prev["changed"] if prev else None}
        elif value > prev["value"]:
            self.d[key] = {"value": value, "changed": self.now}
        ch = self.d[key]["changed"]
        return (ch is not None and self.now - ch < window), ch

    def save(self):
        if not self.path:
            return
        try:
            tmp = self.path + ".tmp"
            json.dump(self.d, open(tmp, "w", encoding="utf-8"))
            os.replace(tmp, self.path)
        except OSError:
            pass


def comp(cid, name, ctype, role, status, summary, facts=None, temp=None, wear=None):
    return {"id": cid, "name": name, "type": ctype, "role": role, "status": status, "summary": summary,
            "facts": [[str(a), str(b)] for a, b in (facts or [])], "temp": temp, "wear": wear}


# ───────────────────────── SMART ─────────────────────────
def smart_json(dev, cfg):
    """smartctl-Ausgabe als Dict oder None. mode direct (smartctl vorhanden, optional per sudo) oder docker (Wegwerf-Container)."""
    if cfg.get("mode") == "docker":
        cmd = ["docker", "run", "--rm", "--cap-add", "SYS_RAWIO", "--cap-add", "SYS_ADMIN", "--security-opt", "no-new-privileges",
               "--device", f"{dev}:{dev}:r", cfg.get("image", "alpine:3.20"), "sh", "-c",
               f"apk add -q --no-cache smartmontools >/dev/null 2>&1; smartctl -j -H -A -i {dev}"]
        rc, out, _ = run(cmd, timeout=180)
    else:
        rc, out, _ = run(["smartctl", "-j", "-H", "-A", "-i", dev], timeout=60, sudo=bool(cfg.get("sudo")))
    try:
        return json.loads(out)
    except ValueError:
        return None


def raw_num(attr):
    s = (attr.get("raw") or {}).get("string") or ""
    m = re.match(r"\s*(\d+)", s)
    return int(m.group(1)) if m else int((attr.get("raw") or {}).get("value") or 0)


def temp_state(t, warn, fail):
    if t is None:
        return OK
    return FAIL if t >= fail else WARN if t >= warn else OK


def judge_smart(j, disk, trend):
    name, role = disk["name"], disk.get("role", "")
    cid = disk.get("id") or os.path.basename(disk["dev"])
    if not j or "smart_status" not in j:
        msgs = [m.get("string", "") for m in ((j or {}).get("smartctl", {}).get("messages") or [])]
        return comp(cid, name, "disk", role, UNKNOWN, "SMART nicht lesbar", [("Hinweis", "; ".join(m for m in msgs if m)[:140] or "keine Antwort")])
    probs, status, facts = [], OK, []
    if j["smart_status"].get("passed") is False:
        status = FAIL
        probs.append("SMART meldet Fehler")
    temp = (j.get("temperature") or {}).get("current")
    hours = (j.get("power_on_time") or {}).get("hours")
    cap = (j.get("user_capacity") or {}).get("bytes")
    model = j.get("model_name", "?")
    facts += [("Modell", model)]
    if cap:
        facts.append(("Kapazität", f"{cap / 1e12:.1f} TB".replace(".", ",")))
    nv = j.get("nvme_smart_health_information_log")
    wear = None
    if nv:
        ctype = "nvme"
        wear = nv.get("percentage_used")
        spare, thr = nv.get("available_spare"), nv.get("available_spare_threshold", 10)
        if nv.get("critical_warning"):
            status = FAIL
            probs.append(f"kritische Warnung (0x{int(nv['critical_warning']):02X})")
        if nv.get("media_errors"):
            status = FAIL
            probs.append(f"{de_int(nv['media_errors'])} Medienfehler")
        if wear is not None:
            if wear >= 95:
                status = FAIL
                probs.append(f"Verschleiß {wear} %")
            elif wear >= 80:
                status = worst(status, WARN)
                probs.append(f"Verschleiß {wear} %")
        if spare is not None:
            if spare <= thr:
                status = FAIL
                probs.append(f"Reserve {spare} %")
            elif spare < 20:
                status = worst(status, WARN)
                probs.append(f"Reserve {spare} %")
        t_state = temp_state(temp, 70, 80)
        if t_state != OK:
            status = worst(status, t_state)
            probs.append(f"{temp} °C")
        recent, ch = trend.bump(f"{cid}:unsafe", nv.get("unsafe_shutdowns", 0))
        if recent:
            status = worst(status, WARN)
            probs.append(f"unsichere Abschaltung am {when(ch)}")
        recent, ch = trend.bump(f"{cid}:errlog", nv.get("num_err_log_entries", 0))
        if recent:
            status = worst(status, WARN)
            probs.append(f"neue Fehlerprotokoll-Einträge am {when(ch)}")
        written = nv.get("data_units_written")
        facts += [("Verschleiß", f"{wear} %" if wear is not None else "?"), ("Reserve", f"{spare} %"), ("Medienfehler", nv.get("media_errors", 0)),
                  ("Zeit über Warntemperatur", f"{nv.get('warning_temp_time', 0)} Min."), ("unsichere Abschaltungen", nv.get("unsafe_shutdowns", 0))]
        if written is not None:
            facts.append(("geschrieben", f"{written * 512000 / 1e12:.1f} TB".replace(".", ",")))
        base = " · ".join(x for x in [f"{temp} °C" if temp is not None else "", f"{wear} % Verschleiß" if wear is not None else "",
                                      f"{de_int(hours)} Std." if hours else ""] if x)
    else:
        ctype = "hdd" if (j.get("rotation_rate") or 0) > 0 else "ssd"
        attrs = {a["id"]: raw_num(a) for a in (j.get("ata_smart_attributes") or {}).get("table", [])}
        for aid, label in ((197, "anstehende Sektoren"), (198, "nicht korrigierbare Sektoren"), (187, "nicht korrigierbare Lesefehler"), (5, "umgelagerte Sektoren")):
            if attrs.get(aid):
                status = FAIL
                probs.append(f"{de_int(attrs[aid])} {label}")
        if 199 in attrs:
            recent, ch = trend.bump(f"{cid}:crc", attrs[199])
            if recent:
                status = worst(status, WARN)
                probs.append(f"CRC-Fehler gestiegen am {when(ch)} (Kabel/Anschluss?)")
        t_state = temp_state(temp, 50, 60)
        if t_state != OK:
            status = worst(status, t_state)
            probs.append(f"{temp} °C")
        facts += [("umgelagerte Sektoren", attrs.get(5, "–")), ("anstehende Sektoren", attrs.get(197, "–")),
                  ("nicht korrigierbar", attrs.get(198, "–")), ("CRC-Fehler", attrs.get(199, "–")), ("Anläufe", attrs.get(4, "–"))]
        base = " · ".join(x for x in [f"{temp} °C" if temp is not None else "", f"{de_int(hours)} Std." if hours else ""] if x)
    if temp is not None:
        facts.append(("Temperatur", f"{temp} °C"))
    if hours:
        facts.append(("Betriebsstunden", de_int(hours)))
    summary = base if status == OK else "; ".join(probs) + (" · " + base if base else "")
    return comp(cid, name, ctype, role, status, summary, facts, temp=temp, wear=wear)


# ───────────────────────── RAID und Dateisystem ─────────────────────────
RAID_OK_STATES = {"clean", "active", "active-idle", "write-pending"}


def collect_raid(md, name, role, sysfs="/sys"):
    base = f"{sysfs}/block/{md}/md"
    if not os.path.isdir(base):
        return comp(md, name, "raid", role, UNKNOWN, "nicht gefunden")
    state = read(f"{base}/array_state", "?")
    degraded = int(read(f"{base}/degraded", "0") or 0)
    sync = read(f"{base}/sync_action", "idle")
    mism = int(read(f"{base}/mismatch_cnt", "0") or 0)
    n = int(read(f"{base}/raid_disks", "0") or 0)
    members = [(os.path.basename(p), read(p + "/state", "")) for p in sorted(glob.glob(base + "/dev-*"))]
    insync = sum(1 for _, s in members if "in_sync" in s)
    faulty = [m for m, s in members if "faulty" in s]
    status, probs = OK, []
    if degraded > 0 or (n and insync < n):
        status = FAIL
        probs.append(f"degradiert: {insync} von {n} Platten aktiv")
    if faulty:
        status = FAIL
        probs.append("defekte Platte: " + ", ".join(faulty))
    if state not in RAID_OK_STATES:
        status = worst(status, WARN)
        probs.append(f"Zustand {state}")
    if sync in ("resync", "recover", "reshape"):
        status = worst(status, WARN)
        probs.append("Abgleich läuft")
    if mism > 0:
        status = worst(status, WARN)
        probs.append(f"{de_int(mism)} Abweichungen beim Prüflauf")
    note = "Prüflauf läuft" if sync in ("check", "repair") else "sauber"
    summary = f"{insync}/{n} Platten · {note}" if status == OK else "; ".join(probs) + f" · {insync}/{n} Platten"
    facts = [("Zustand", state), ("Platten aktiv", f"{insync} von {n}"), ("Abgleich", sync), ("Abweichungen", mism)]
    return comp(md, name, "raid", role, status, summary, facts)


def collect_btrfs(sysfs="/sys"):
    files = glob.glob(f"{sysfs}/fs/btrfs/*/devinfo/*/error_stats")
    if not files:
        return None
    tot, per, label = 0, {}, None
    for p in files:
        fs_dir = os.path.dirname(os.path.dirname(os.path.dirname(p)))   # .../btrfs/<uuid>/devinfo/<id>/error_stats -> .../btrfs/<uuid>
        label = read(os.path.join(fs_dir, "label")) or label
        for line in (read(p, "") or "").splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                per[parts[0]] = per.get(parts[0], 0) + int(parts[1])
                tot += int(parts[1])
    status = FAIL if tot else OK
    summary = "keine Fehler" if not tot else "; ".join(f"{k.replace('_errs', '')} {v}" for k, v in per.items() if v) + " Fehler"
    return comp("btrfs", f"Dateisystem {label or 'btrfs'}", "fs", "btrfs-Fehlerzähler", status, summary,
                [(k.replace("_errs", ""), v) for k, v in sorted(per.items())])


# ───────────────────────── Temperatur, GPU, Kernel, RAS, eMMC, Ueberstrom ─────────────────────────
def collect_temp(cfg, sysfs="/sys"):
    """Prozessor-/SoC-Temperatur: aus hwmon (Chipname) oder aus einer thermal_zone (Typ) bzw. dem Maximum aller Zonen."""
    t = None
    if cfg.get("hwmon"):
        for h in glob.glob(f"{sysfs}/class/hwmon/hwmon*"):
            if read(h + "/name") == cfg["hwmon"]:
                v = read(h + "/temp1_input")
                t = int(v) / 1000 if v and v.lstrip("-").isdigit() else None
    else:
        zones = {}
        for z in glob.glob(f"{sysfs}/class/thermal/thermal_zone*"):
            v, ty = read(z + "/temp"), read(z + "/type")
            if v and ty and v.lstrip("-").isdigit():
                zones[ty] = int(v) / 1000
        t = zones.get(cfg["zone"]) if cfg.get("zone") else (max(zones.values()) if zones else None)
    name = cfg.get("name", "Prozessor")
    if t is None:
        return comp("temp", name, "temp", cfg.get("role", ""), UNKNOWN, "Temperatur nicht lesbar")
    st = temp_state(t, cfg.get("warn", 85), cfg.get("fail", 95))
    return comp("temp", name, "temp", cfg.get("role", ""), st, f"{t:.0f} °C", [("Temperatur", f"{t:.0f} °C")], temp=round(t))


def judge_gpu(csv_line, name="GPU"):
    parts = [p.strip() for p in csv_line.split(",")]
    if len(parts) < 4 or not parts[0].replace(".", "").isdigit():
        return comp("gpu", name, "gpu", "", UNKNOWN, "nicht lesbar")
    temp = float(parts[0])
    reasons = [lbl for lbl, v in zip(("thermisch (Hardware)", "thermisch (Software)", "Leistungsbremse"), parts[1:4]) if v.lower().startswith("active")]
    st = temp_state(temp, 85, 95)
    if reasons:
        st = worst(st, WARN)
    summary = f"{temp:.0f} °C · " + ("gedrosselt: " + ", ".join(reasons) if reasons else "keine Drosselung")
    return comp("gpu", name, "gpu", "", st, summary, [("Temperatur", f"{temp:.0f} °C"), ("Drosselung", ", ".join(reasons) or "keine")], temp=round(temp))


def collect_gpu(name):
    rc, out, _ = run(["nvidia-smi", "--query-gpu=temperature.gpu,clocks_event_reasons.hw_thermal_slowdown,clocks_event_reasons.sw_thermal_slowdown,"
                      "clocks_event_reasons.hw_power_brake_slowdown", "--format=csv,noheader,nounits"], timeout=30)
    return judge_gpu(out.strip().splitlines()[0], name) if rc == 0 and out.strip() else comp("gpu", name, "gpu", "", UNKNOWN, "nvidia-smi nicht lesbar")


AER_RE = re.compile(r"^\d+\s+(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) ([+-]\d{4}) \S+ (Corrected|Uncorrected|Fatal|Non-?[Ff]atal)", re.M)


def parse_ras(summary, errors, now, name="Speicher- und Busfehler (RAS)"):
    if not summary and not errors:
        return comp("ras", name, "ras", "rasdaemon", UNKNOWN, "rasdaemon nicht lesbar")
    probs, status = [], OK
    if "No Memory errors" not in summary:
        status = FAIL
        probs.append("Speicherfehler gemeldet")
    if "No MCE errors" not in summary:
        status = FAIL
        probs.append("MCE-Fehler gemeldet")
    corr, unc = [], []
    for ts, tz, kind in AER_RE.findall(errors):
        t = datetime.strptime(f"{ts} {tz}", "%Y-%m-%d %H:%M:%S %z").timestamp()
        (corr if kind == "Corrected" else unc).append(t)
    if any(now - t < 30 * 86400 for t in unc):
        status = FAIL
        probs.append("nicht korrigierte PCIe-Fehler in den letzten 30 Tagen")
    recent_c = [t for t in corr if now - t < TREND_WINDOW]
    if recent_c:
        status = worst(status, WARN)
        probs.append(f"{len(recent_c)} korrigierte PCIe-Fehler in den letzten 7 Tagen")
    last = f", zuletzt {when(max(corr))}" if corr else ""
    base = f"{len(corr)} korrigierte PCIe-Fehler{last}" if corr else "keine Fehler"
    summary_txt = base if status == OK else "; ".join(probs)
    return comp("ras", name, "ras", "rasdaemon", status, summary_txt,
                [("Speicherfehler", "keine" if "No Memory errors" in summary else "ja"), ("MCE-Fehler", "keine" if "No MCE errors" in summary else "ja"),
                 ("PCIe korrigiert", len(corr)), ("PCIe nicht korrigiert", len(unc))])


def collect_ras(now, sudo=True):
    _, s, _ = run(["ras-mc-ctl", "--summary"], timeout=30, sudo=sudo)
    _, e, _ = run(["ras-mc-ctl", "--errors"], timeout=30, sudo=sudo)
    return parse_ras(s, e, now)


IO_RE = re.compile(r"I/O error|EXT4-fs error|Buffer I/O error", re.I)
NVME_RE = re.compile(r"nvme\d+: (?:I/O .*timeout|controller is down|resetting controller|failed to|Abort status|timeout, (?:aborting|reset))", re.I)
XID_RE = re.compile(r"NVRM: Xid", re.I)
TS_RE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:?\d\d)")
# "timeout, completion polled": Der Befehl wurde ausgefuehrt, nur die Fertigmeldung (Interrupt) ging verloren, der Kernel hat
# sie per Abfrage nachgeholt. Kein Abbruch, kein Reset, kein Datenverlust -> ein Einzelfall ist kein Hinweis, erst eine Haeufung.
NVME_SOFT_RE = re.compile(r"nvme\d+: I/O .*timeout, completion polled", re.I)
NVME_SOFT_WARN = 2


def judge_kernel(text, days=14, name="Kernel-Meldungen"):
    io, nv, soft, xid, last = 0, 0, 0, 0, None
    for ln in text.splitlines():
        hit = False
        if IO_RE.search(ln):
            io += 1; hit = True
        elif NVME_SOFT_RE.search(ln):
            soft += 1; hit = True
        elif NVME_RE.search(ln):
            nv += 1; hit = True
        elif XID_RE.search(ln):
            xid += 1; hit = True
        if hit:
            m = TS_RE.match(ln)
            if m:
                try:
                    last = datetime.fromisoformat(m.group(1)).timestamp()
                except ValueError:
                    pass
    probs, st = [], OK
    if io:
        st = FAIL
        probs.append(f"{io} I/O-Fehler")
    if nv:
        st = worst(st, WARN)
        probs.append(f"{nv} NVMe-Timeout/Reset")
    if soft >= NVME_SOFT_WARN:
        st = worst(st, WARN)
        probs.append(f"{soft} NVMe-Timeouts (Fertigmeldung per Abfrage nachgeholt)")
    if xid:
        st = worst(st, WARN)
        probs.append(f"{xid} GPU-Fehlermeldungen (Xid)")
    summary = f"keine auffälligen Meldungen in {days} Tagen" if not probs else "; ".join(probs) + (f", zuletzt {when(last)}" if last else "")
    if st == OK and soft:  # Einzelfall: sichtbar, aber ohne Hinweis
        summary = f"1 NVMe-Timeout, selbst behoben (Fertigmeldung nachgeholt), {when(last)} – einmalig, unkritisch" if last else \
            "1 NVMe-Timeout, selbst behoben – einmalig, unkritisch"
    return comp("kernel", f"{name} ({days} Tage)", "kernel", "Journal", st, summary,
                [("I/O-Fehler", io), ("NVMe-Timeouts", nv + soft), ("davon selbst behoben", soft), ("GPU-Xid", xid)])


def collect_kernel(cfg):
    days = cfg.get("days", 14)
    rc, out, _ = run(["journalctl", "-k", "--since", f"-{days} days", "--no-pager", "-o", "short-iso"], timeout=60, sudo=bool(cfg.get("sudo")))
    if rc not in (0, 1) and not out:
        return comp("kernel", f"Kernel-Meldungen ({days} Tage)", "kernel", "Journal", UNKNOWN, "Journal nicht lesbar")
    return judge_kernel(out, days)


def judge_emmc(life, eol, name="eMMC (System)"):
    try:
        a, b = (int(x, 16) for x in life.split()[:2])
        e = int(eol, 16)
    except (ValueError, AttributeError):
        return comp("emmc", name, "emmc", "", UNKNOWN, "Lebensdauer nicht lesbar")
    worst_life = max(a, b)
    st = FAIL if worst_life >= 11 or e >= 3 else WARN if worst_life >= 8 or e == 2 else OK
    used = "überschritten" if worst_life >= 11 else f"{(worst_life - 1) * 10}–{worst_life * 10} % verbraucht"
    probs = {2: "Reserve knapp", 3: "Reserve fast aufgebraucht"}.get(e, "")
    summary = used + (f" · {probs}" if probs else "")
    return comp("emmc", name, "emmc", "", st, summary, [("Lebensdauer", used), ("Reserve (pre-EOL)", {1: "normal", 2: "knapp", 3: "kritisch"}.get(e, str(e)))],
                wear=(worst_life - 1) * 10)


def collect_emmc(sysfs="/sys"):
    life = read(f"{sysfs}/block/mmcblk0/device/life_time")
    eol = read(f"{sysfs}/block/mmcblk0/device/pre_eol_info")
    return judge_emmc(life, eol) if life else None


def collect_oc(trend, sysfs="/sys"):
    for h in glob.glob(f"{sysfs}/class/hwmon/hwmon*"):
        if read(h + "/name") == "soctherm_oc":
            counts = {os.path.basename(p)[:3]: int(read(p, "0") or 0) for p in glob.glob(h + "/oc*_event_cnt")}
            total = sum(counts.values())
            recent, ch = trend.bump("oc:total", total)
            st = WARN if recent else OK
            summary = f"Drosselung ausgelöst am {when(ch)} ({total} Ereignisse seit Neustart)" if recent else f"{total} Ereignisse seit Neustart"
            return comp("oc", "Überstrom-Drosselung", "power", "SoC-Schutz", st, summary, [(k, v) for k, v in sorted(counts.items())])
    return None


# ───────────────────────── Zusammenbau ─────────────────────────
def collect(cfg, trend, now):
    comps = []
    for r in cfg.get("raid", []):
        comps.append(collect_raid(r["md"], r.get("name", r["md"]), r.get("role", "")))
    if cfg.get("btrfs"):
        c = collect_btrfs()
        if c:
            comps.append(c)
    for d in cfg.get("disks", []):
        comps.append(judge_smart(smart_json(d["dev"], cfg.get("smart", {})), d, trend))
    if cfg.get("emmc"):
        c = collect_emmc()
        if c:
            comps.append(c)
    if cfg.get("gpu"):
        comps.append(collect_gpu(cfg["gpu"] if isinstance(cfg["gpu"], str) else "GPU"))
    if cfg.get("temp"):
        comps.append(collect_temp(cfg["temp"]))
    if cfg.get("oc"):
        c = collect_oc(trend)
        if c:
            comps.append(c)
    if cfg.get("ras"):
        comps.append(collect_ras(now, sudo=bool(cfg.get("ras_sudo", True))))
    if cfg.get("kernel"):
        comps.append(collect_kernel(cfg["kernel"]))
    return {"host": cfg.get("host"), "ts": now, "components": comps}


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def once(cfg, out, state):
    now = time.time()
    trend = Trend(state, now)
    result = collect(cfg, trend, now)
    trend.save()
    write_json(out, result)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--state", default=None)
    ap.add_argument("--loop", type=int, default=0, help="Sekunden zwischen den Durchlaeufen (0 = einmal)")
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    while True:
        try:
            res = once(cfg, a.out, a.state)
            bad = [c["name"] for c in res["components"] if c["status"] in (WARN, FAIL)]
            print(f"{datetime.now():%d.%m. %H:%M:%S} {cfg.get('host')}: {len(res['components'])} Komponenten, Auffälligkeiten: {bad or 'keine'}", flush=True)
        except Exception as e:  # noqa: BLE001 - der Sammler darf nie sterben
            print("Fehler:", type(e).__name__, str(e)[:120], file=sys.stderr, flush=True)
        if not a.loop:
            return
        time.sleep(a.loop)


if __name__ == "__main__":
    main()
