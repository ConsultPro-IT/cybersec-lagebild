"""Verlauf und Muster: Anwesenheit von Geraeten (Wochenprofil), Basislinien je Uhrzeit, Vorfaelle.

Alles wird ab dem ersten Tag aufgezeichnet; Aussagen kommen erst, wenn genug Daten da sind (und sagen das auch).
  - Anwesenheit: je Geraet Wechsel (im Netz / weg, mit 10 Min. Entprellung) und ein Profil je Wochentagsklasse und Stunde.
  - Basislinie: Median und Streuung (MAD) eines Messwerts zur gleichen Uhrzeit ueber bis zu 28 Tage, ab 7 Tagen Verlauf.
  - Vorfaelle: Zustandswechsel, die zeitlich zusammenhaengen, werden zu einem Vorfall gebuendelt.
"""
import statistics
import time

from common import clean_text, fmt_dauer

ABSENT_AFTER_S = 600     # ein Geraet gilt erst nach 10 Minuten ohne Lebenszeichen als weg
PROFILE_STEP_S = 600     # Profilprobe alle 10 Minuten
MIN_SAMPLES = 12         # Proben je Klasse+Stunde, bevor das Profil etwas aussagt (rund zwei Wochen)
BASE_DAYS, BASE_MIN_DAYS = 28, 7


def _dayclass(t):
    return 0 if t.tm_wday < 5 else 1     # Werktag / Wochenende


# ------------------------------------------------------------------ Anwesenheit
class Presence:
    def __init__(self, store):
        self.store = store
        self._bucket = {}

    def record(self, devices, alive_macs, now):
        """devices: Zeilen der Tabelle devices. Schreibt Wechsel und Profilproben."""
        lt = time.localtime(now)
        dc, hour = _dayclass(lt), lt.tm_hour
        n = 0
        for r in devices:
            if r.get("ignored") or (r.get("private_mac") and not r.get("acked")):
                continue   # wechselnde private Adressen ohne Bestaetigung: keine verlaessliche Identitaet
            mac = r["mac"]
            alive = mac in alive_macs or (now - (r.get("last_seen") or 0)) < ABSENT_AFTER_S
            if self.store.presence_change(mac, alive, now):
                n += 1
            b = int(now // PROFILE_STEP_S)
            if self._bucket.get(mac) != b:
                self._bucket[mac] = b
                self.store.presence_profile_add(mac, alive, dc, hour)
        return n


def expectation(store, mac, now):
    """Wie ueblich ist Anwesenheit jetzt? -> {'quote': 0..1, 'n': Proben, 'urteil': 'meist da'|'meist aus'|'wechselhaft'} oder None."""
    if not mac:
        return None
    lt = time.localtime(now)
    rows = [r for r in store.presence_profile(mac) if r["dow"] == _dayclass(lt) and r["hour"] == lt.tm_hour]
    if not rows or rows[0]["total"] < MIN_SAMPLES:
        return None
    q = rows[0]["seen"] / rows[0]["total"]
    return {"quote": round(q, 2), "n": rows[0]["total"], "urteil": "meist aus" if q <= 0.1 else "meist da" if q >= 0.8 else "wechselhaft"}


def presence_summary(store, mac, now, days=7):
    """Fuer das Werkzeug 'anwesenheit': Wechsel der letzten Tage + wann das Geraet ueblicherweise da ist."""
    ev = store.presence_events(mac, now - days * 86400)
    prof = store.presence_profile(mac)
    typical = {}
    for r in prof:
        if r["total"] >= MIN_SAMPLES and r["seen"] / r["total"] >= 0.6:
            typical.setdefault("Werktag" if r["dow"] == 0 else "Wochenende", []).append(r["hour"])
    return {"wechsel": [{"vor": fmt_dauer(now - e["ts"]), "jetzt": "im Netz" if e["alive"] else "weg"} for e in ev[-20:]],
            "ueblich_da": {k: _ranges(sorted(v)) for k, v in typical.items()} or "noch zu wenig Daten (ab ca. 2 Wochen)"}


def _ranges(hours):
    out, start, prev = [], None, None
    for h in hours:
        if start is None:
            start = prev = h
        elif h == prev + 1:
            prev = h
        else:
            out.append((start, prev))
            start = prev = h
    if start is not None:
        out.append((start, prev))
    return ", ".join("%02d-%02d Uhr" % (a, b + 1) for a, b in out)


# ------------------------------------------------------------------ Basislinien
def baseline(store, key, now, days=BASE_DAYS, min_days=BASE_MIN_DAYS):
    hour = time.localtime(now).tm_hour
    vals = [avg for ts, avg, _mn, _mx in store.hourly_series(key, now - days * 86400) if time.localtime(ts).tm_hour == hour]
    if len(vals) < min_days:
        return {"tage": len(vals)} if vals else None
    med = statistics.median(vals)
    mad = statistics.median(abs(v - med) for v in vals)
    return {"tage": len(vals), "median": med, "mad": mad}


def deviation(value, b):
    """Einordnung relativ zur Basislinie: 'normal' | 'hoeher' | 'deutlich hoeher' | 'niedriger' | 'deutlich niedriger' | None."""
    if not b or "median" not in b or value is None:
        return None
    scale = max(1.4826 * b["mad"], 0.1 * abs(b["median"]), 2.0)
    z = (value - b["median"]) / scale
    if abs(z) < 2:
        return "normal"
    return ("deutlich " if abs(z) >= 3.5 else "") + ("hoeher" if z > 0 else "niedriger")


def kennzahl_zusatz(store, key, value, now):
    """Zusatzfelder fuer die Kennzahl in der Momentaufnahme."""
    b = baseline(store, key, now)
    if not b:
        return {}
    if "median" not in b:
        return {"uebliche_werte": "noch %d von %d Tagen Verlauf fuer diese Uhrzeit" % (b["tage"], BASE_MIN_DAYS)}
    return {"ueblich_um_diese_uhrzeit": round(b["median"], 1), "einordnung": deviation(value, b), "basis_tage": b["tage"]}


# ------------------------------------------------------------------ Vorfaelle
def incidents(transitions, now, gap_s=600, limit=12):
    """Buendelt Zustandswechsel (nur Verschlechterungen und deren Erholung) zu Vorfaellen. transitions: Zeilen mit ts, id, name, frm, to_."""
    bad = {"warn", "crit", "fail"}
    rows = sorted(({"ts": t["ts"], "id": t["id"], "name": t["name"], "frm": t["frm"], "to": t["to_"] if "to_" in t else t.get("to")}
                   for t in transitions if t["id"] != "meta:llm"), key=lambda r: r["ts"])
    groups, cur = [], None
    for r in rows:
        if cur and r["ts"] - cur["end"] <= gap_s:
            cur["rows"].append(r)
            cur["end"] = r["ts"]
        else:
            cur = {"start": r["ts"], "end": r["ts"], "rows": [r]}
            groups.append(cur)
    out = []
    for g in groups:
        ids = {}
        for r in g["rows"]:
            ids[r["id"]] = r
        worst = "crit" if any(r["to"] == "crit" for r in g["rows"]) else "warn" if any(r["to"] == "warn" for r in g["rows"]) else "hint"
        if worst == "hint" and not any(r["to"] in bad or r["frm"] in bad for r in g["rows"]):
            if len(ids) < 3:
                continue    # einzelne Hinweis-Wechsel sind kein Vorfall
        open_ids = [i for i, r in ids.items() if r["to"] != "ok"]
        out.append({"beginn": g["start"], "ende": g["end"], "stufe": worst, "betroffen": [clean_text(r["name"], 70) for r in list(ids.values())[:8]],
                    "anzahl": len(ids), "offen": len(open_ids), "wechsel": len(g["rows"])})
    out.sort(key=lambda x: x["beginn"], reverse=True)
    return out[:limit]
