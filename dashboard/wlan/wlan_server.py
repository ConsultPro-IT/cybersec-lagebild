#!/usr/bin/env python3
"""WLAN-Sammler fuer das Dashboard (nur Python-Standardbibliothek, nur lesend).

Holt per Omada-Open-API (Client-Modus, Rolle Viewer) Access Points, Funkzellen, Geraete im WLAN und den Verkehr der
letzten 24 Stunden vom Omada-Controller auf der NAS, rechnet daraus Hinweise aus und liefert:
  /wlan.json         fuer Startseiten-Karte und Seite wlan.html
  <DATA_DIR>/wlan_health.json   Zustand der Access Points fuer die Betriebsuebersicht (Eintragsart "health", Gruppe "WLAN")
Zugangsdaten (OMADA_CLIENT_ID, OMADA_CLIENT_SECRET) kommen aus der Umgebung (env_file, Datei nur fuer den Betreiber lesbar)
und werden nie ausgegeben. Die einzigen Schreibzugriffe auf den Controller sind der Token-Abruf; alles andere ist GET.
Das TLS-Zertifikat des Controllers ist selbstsigniert; geprueft wird es nicht, weil nur die eigene NAS im LAN angesprochen wird.
"""
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

URL = os.environ.get("OMADA_URL", "https://omada.example.lan:8043").rstrip("/")
INTERVAL = int(os.environ.get("INTERVAL", "60"))
PORT = int(os.environ.get("PORT", "8004"))
DATA_DIR = os.environ.get("DATA_DIR", "/data")
SITE_NAME = os.environ.get("OMADA_SITE", "")          # leer = erster Standort

# Schwellen fuer Hinweise
CPU_WARN, MEM_WARN, BUSY_WARN, RETRY_WARN, RSSI_WARN = 85, 92, 60, 15.0, -80

BANDS = [("2g", 0, "2,4 GHz"), ("5g", 1, "5 GHz"), ("5g2", 2, "5 GHz (2)"), ("6g", 3, "6 GHz")]
BAND_BY_RADIO = {0: "2,4 GHz", 1: "5 GHz", 2: "5 GHz (2)", 3: "6 GHz"}
# Omada: 0 11a, 1 11b, 2 11g, 3 11na, 4 11ng, 5 11ac, 6 11ax (5 GHz), 7 11ax (2,4 GHz), 8/9 11be
WIFI_MODE = {0: "11a", 1: "11b", 2: "11g", 3: "WiFi 4", 4: "WiFi 4", 5: "WiFi 5", 6: "WiFi 6", 7: "WiFi 6", 8: "WiFi 7", 9: "WiFi 7"}
SECURITY = {0: "offen", 1: "WEP", 2: "WPA-Enterprise", 3: "WPA-Personal"}
MAC_NAME = re.compile(r"^([0-9A-Fa-f]{2}[-:]){5}[0-9A-Fa-f]{2}$")


class ApiError(Exception):
    pass


# ───────────────────────── Omada-Zugriff ─────────────────────────
class Omada:
    def __init__(self, url, client_id, secret):
        self.url, self.cid_, self.secret = url, client_id, secret
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE
        self.omada_id = None
        self.token = None
        self.exp = 0

    def _http(self, path, body=None, token=None):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Authorization": f"AccessToken={token}"} if token else {})})
        try:
            with urllib.request.urlopen(req, timeout=25, context=self.ctx) as r:
                return json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            raise ApiError(f"HTTP {e.code} bei {path.split('?')[0]}") from None
        except Exception as e:  # noqa: BLE001
            raise ApiError(f"{type(e).__name__} bei {path.split('?')[0]}") from None

    def login(self):
        if not self.omada_id:
            self.omada_id = self._http("/api/info")["result"]["omadacId"]
        r = self._http("/openapi/authorize/token?grant_type=client_credentials",
                       {"omadacId": self.omada_id, "client_id": self.cid_, "client_secret": self.secret})
        if r.get("errorCode") != 0:
            raise ApiError(f"Anmeldung abgelehnt (Code {r.get('errorCode')})")
        self.token = r["result"]["accessToken"]
        self.exp = time.time() + max(60, int(r["result"].get("expiresIn", 7200)) - 300)

    def get(self, path, _retry=True):
        if not self.token or time.time() >= self.exp:
            self.login()
        r = self._http(path.replace("{id}", self.omada_id), token=self.token)
        if r.get("errorCode") != 0:
            if _retry and r.get("errorCode") in (-44112, -44113, -44114, -44116):   # Token abgelaufen/ungueltig
                self.token = None
                return self.get(path, _retry=False)
            raise ApiError(f"Code {r.get('errorCode')} bei {path.split('?')[0]}")
        return r.get("result")

    def pages(self, path, size=100):
        out, page = [], 1
        while page <= 20:
            res = self.get(f"{path}{'&' if '?' in path else '?'}page={page}&pageSize={size}") or {}
            out.extend(res.get("data", []))
            if len(out) >= res.get("totalRows", 0) or not res.get("data"):
                break
            page += 1
        return out


def fetch(api, now):
    """Alle Rohdaten holen. Pflicht: Standort, Geraete, Clients. Alles andere darf einzeln fehlen."""
    sites = api.pages("/openapi/v1/{id}/sites")
    site = next((s for s in sites if not SITE_NAME or s.get("name") == SITE_NAME), None)
    if not site:
        raise ApiError("kein Standort gefunden")
    base = f"/openapi/v1/{{id}}/sites/{site['siteId']}"
    info = api._http("/api/info").get("result", {})
    devices = api.pages(f"{base}/devices")
    clients = api.pages(f"{base}/clients")

    def optional(fn):
        try:
            return fn()
        except ApiError:
            return None

    radios, details = {}, {}
    for d in devices:
        if d.get("type") == "ap":
            radios[d["mac"]] = optional(lambda m=d["mac"]: api.get(f"{base}/aps/{m}/radios"))
            details[d["mac"]] = optional(lambda m=d["mac"]: api.get(f"{base}/aps/{m}"))
    ssids = []
    for w in optional(lambda: api.get(f"{base}/wireless-network/wlans")) or []:
        ssids += optional(lambda wid=w["wlanId"]: api.pages(f"{base}/wireless-network/wlans/{wid}/ssids")) or []
    start, end = int(now) - 86400, int(now)
    return {
        "controller": info.get("controllerVer"), "site": site.get("name"), "devices": devices, "details": details, "radios": radios,
        "ssids": ssids, "clients": clients,
        "summary": optional(lambda: api.get(f"{base}/dashboard/wifi-summary?start={start}&end={end}")),
        "traffic": optional(lambda: api.get(f"{base}/dashboard/traffic-activities?start={start}&end={end}")),
    }


# ───────────────────────── Aufbereitung (rein, testbar) ─────────────────────────
def parse_uptime(txt):
    """'20day(s) 6h 18m 14s' -> Sekunden."""
    if not txt:
        return None
    parts = [re.search(p, txt) for p in (r"(\d+)\s*day", r"(\d+)\s*h", r"(\d+)\s*m(?!s)", r"(\d+)\s*s\b")]
    if not any(parts):
        return None
    d, h, mi, s = (int(m.group(1)) if m else 0 for m in parts)
    return d * 86400 + h * 3600 + mi * 60 + s


def parse_channel(txt):
    """'44  / 5220MHz' -> (44, 5220)."""
    m = re.match(r"\s*(\d+)\s*/\s*(\d+)\s*MHz", txt or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def parse_width(txt):
    m = re.match(r"\s*(\d+)\s*MHz", txt or "")
    return int(m.group(1)) if m else None


def span_5ghz(ch, width):
    """Belegter Frequenzbereich (MHz) eines 5-GHz-Kanals mit Primaerkanal ch und Breite width."""
    if not ch or not width:
        return None
    base = 36 if ch <= 64 else 100 if ch <= 144 else 149
    n = max(1, width // 20)                       # Anzahl 20-MHz-Teilkanaele des Blocks
    first = base + ((ch - base) // (4 * n)) * (4 * n)
    return (5000 + 5 * first - 10, 5000 + 5 * (first + 4 * (n - 1)) + 10)


def spans_overlap(a, b):
    return bool(a and b and a[0] < b[1] and b[0] < a[1])


def gb(mb):
    return f"{mb / 1024:.1f}".replace(".", ",") + " GB" if mb >= 1024 else f"{mb:.0f} MB"


def fmt_dur(sec):
    if sec is None:
        return "–"
    sec = int(sec)
    if sec >= 172800:
        return f"{sec // 86400} Tg."
    if sec >= 7200:
        return f"{sec // 3600} Std."
    return f"{max(1, sec // 60)} Min."


def client_name(c):
    n = c.get("name") or c.get("hostName") or ""
    if not n or MAC_NAME.match(n):
        tail = (c.get("mac") or n or "")[-5:].replace(":", "-")
        return f"Gerät …{tail}", True        # vermutlich private WLAN-Adresse (Handy/Tablet), kein Klarname
    return n, False


def build(raw, now):
    clients = []
    for c in raw["clients"]:
        name, anon = client_name(c)
        clients.append({
            "name": name, "anon": anon, "ip": c.get("ip"), "ap": c.get("apName"), "ap_mac": c.get("apMac"), "wireless": bool(c.get("wireless")),
            "ssid": c.get("ssid"), "band": BAND_BY_RADIO.get(c.get("radioId")) if c.get("wireless") else None, "channel": c.get("channel"),
            "rssi": c.get("rssi"), "rank": c.get("signalRank"), "mode": WIFI_MODE.get(c.get("wifiMode")) if c.get("wireless") else None,
            "rate_mbit": round((c.get("txRate") or 0) / 1000) or None, "up": c.get("trafficUp") or 0, "down": c.get("trafficDown") or 0,
            "uptime_s": c.get("uptime"), "guest": bool(c.get("guest")), "active": c.get("active", True),
        })
    clients.sort(key=lambda c: -(c["up"] + c["down"]))

    aps, findings = [], []
    for d in raw["devices"]:
        if d.get("type") != "ap":
            continue
        mac = d["mac"]
        det = raw["details"].get(mac) or {}
        rad = raw["radios"].get(mac) or {}
        st_code = d.get("status")
        state = "ok" if st_code == 1 else "warn" if st_code in (2, 3) else "fail"
        label = {1: "online", 2: "wartet auf Übernahme", 3: "Heartbeat verpasst"}.get(st_code, "offline")
        name = d.get("name") or mac
        mine = [c for c in clients if c["ap_mac"] == mac and c["wireless"]]
        radios = []
        for key, rid, bname in BANDS:
            wp = rad.get(f"wp{key}")
            if not wp:
                continue
            ch, freq = parse_channel(wp.get("actualChannel"))
            tr = rad.get(f"radioTraffic{key}") or {}
            busy = min(100, (wp.get("txUtil") or 0) + (wp.get("rxUtil") or 0) + (wp.get("interUtil") or 0))
            rtx = round(100 * (tr.get("txRetryPkts") or 0) / tr["txPkts"], 1) if tr.get("txPkts") else None
            radios.append({
                "band": bname, "channel": ch, "freq": freq, "width": parse_width(wp.get("bandWidth")), "mode": wp.get("rdMode"), "power": wp.get("txPower"),
                "tx_util": wp.get("txUtil"), "rx_util": wp.get("rxUtil"), "other_util": wp.get("interUtil"), "busy": busy, "retry_tx": rtx,
                "clients": sum(1 for c in mine if c["band"] == bname),
            })
            if busy >= BUSY_WARN:
                findings.append({"level": "warn", "text": f"{name}: {bname}-Funk zu {busy} % ausgelastet"})
            if rtx is not None and rtx >= RETRY_WARN:
                findings.append({"level": "warn", "text": f"{name}: {bname} wiederholt {str(rtx).replace('.', ',')} % der Pakete (Störungen?)"})
        cpu, mem = d.get("cpuUtil"), d.get("memUtil")
        up_s = det.get("uptimeLong") or parse_uptime(d.get("uptime"))
        if state == "fail":
            findings.append({"level": "fail", "text": f"{name} ist offline"})
        elif state == "warn":
            findings.append({"level": "warn", "text": f"{name}: {label}"})
        if cpu is not None and cpu >= CPU_WARN:
            state = "warn" if state == "ok" else state
            findings.append({"level": "warn", "text": f"{name}: Prozessor zu {cpu} % ausgelastet"})
        if mem is not None and mem >= MEM_WARN:
            state = "warn" if state == "ok" else state
            findings.append({"level": "warn", "text": f"{name}: Arbeitsspeicher zu {mem} % belegt"})
        if any(f["level"] == "warn" and f["text"].startswith(name + ":") for f in findings) and state == "ok":
            state = "warn"
        aps.append({
            "mac": mac, "id": "ap-" + re.sub(r"[^0-9a-f]", "", mac.lower()), "name": name, "model": (d.get("modelName") or d.get("model") or "").strip(),
            "model_full": d.get("model"), "ip": d.get("ip"), "state": state, "status_text": label, "uptime_s": up_s, "firmware": d.get("firmwareVersion"),
            "cpu": cpu, "mem": mem, "clients": len(mine), "radios": radios,
        })

    # Beide Access Points im selben 5-GHz-Bereich? (nur Hinweis, Funk ist dort selten ein Problem)
    spans = []
    for a in aps:
        for r in a["radios"]:
            if r["band"] == "5 GHz" and r["channel"]:
                spans.append((a["name"], r["channel"], r["width"], span_5ghz(r["channel"], r["width"])))
    for i in range(len(spans)):
        for j in range(i + 1, len(spans)):
            if spans_overlap(spans[i][3], spans[j][3]):
                findings.append({"level": "info", "text": f"{spans[i][0]} (Kanal {spans[i][1]}, {spans[i][2]} MHz) und {spans[j][0]} (Kanal {spans[j][1]}, {spans[j][2]} MHz) "
                                 "überlappen sich im 5-GHz-Bereich. Kein akutes Problem, aber bei Funkstörungen wären getrennte Kanäle (z. B. 36 und 149) die erste Maßnahme."})
    for c in clients:
        if c["wireless"] and c["rssi"] is not None and c["rssi"] <= RSSI_WARN:
            findings.append({"level": "info", "text": f"{c['name']} hat schwachen Empfang ({c['rssi']} dBm an {c['ap']})"})   # nur Hinweis: Handys wandern, das ist keine Stoerung

    ssids = [{"name": s.get("name"), "security": SECURITY.get(s.get("security"), "?"), "guest": bool(s.get("guestNetEnable")),
              "bands": " + ".join(b for bit, b in ((1, "2,4"), (2, "5"), (4, "6")) if (s.get("band") or 0) & bit) + " GHz"} for s in raw["ssids"]]

    acts = (raw.get("traffic") or {}).get("apTrafficActivities", [])
    buckets = {}
    for a in acts:
        t = int(a["time"]) // 900 * 900
        b = buckets.setdefault(t, [0.0, 0.0])
        b[0] += a.get("txData") or 0
        b[1] += a.get("dxData") or 0
    traffic = [{"t": t, "down": round(v[0], 1), "up": round(v[1], 1)} for t, v in sorted(buckets.items())]
    down_mb, up_mb = sum(a.get("txData") or 0 for a in acts), sum(a.get("dxData") or 0 for a in acts)

    wifi = [c for c in clients if c["wireless"]]
    util = (raw.get("summary") or {}).get("channelUtilization")
    order = {"fail": 0, "warn": 1, "info": 2}
    findings.sort(key=lambda f: order[f["level"]])
    online = sum(1 for a in aps if a["state"] != "fail")
    level = "fail" if any(f["level"] == "fail" for f in findings) else "warn" if any(f["level"] == "warn" for f in findings) else "ok"
    return {
        "ts": now, "ok": True, "error": None, "controller": raw["controller"], "site": raw["site"], "level": level,
        "summary": {"aps": len(aps), "aps_online": online, "clients": len(clients), "wifi_clients": len(wifi), "util": util,
                    "down_mb": round(down_mb, 1), "up_mb": round(up_mb, 1), "ssids": ssids},
        "aps": aps, "clients": clients[:200], "traffic": traffic, "findings": findings,
    }


def health_components(doc):
    """Access Points als Komponenten fuer die Betriebsuebersicht (gleiche Form wie bei der Hardware-Gesundheit)."""
    comps = []
    for a in doc["aps"]:
        facts = [["Modell", a["model_full"] or a["model"]], ["Adresse", a["ip"]], ["Firmware", a["firmware"]], ["Laufzeit", fmt_dur(a["uptime_s"])],
                 ["Prozessor", f"{a['cpu']} %" if a["cpu"] is not None else "–"], ["Speicher", f"{a['mem']} %" if a["mem"] is not None else "–"],
                 ["Geräte", str(a["clients"])]]
        for r in a["radios"]:
            facts.append([r["band"], f"Kanal {r['channel']} · {r['width']} MHz · {r['power']} dBm · Last {r['busy']} %"])
        probs = [f["text"].split(": ", 1)[1] for f in doc["findings"] if f["level"] in ("warn", "fail") and f["text"].startswith(a["name"] + ":")]
        if a["state"] == "fail":
            summ = "offline"
        else:
            base = f"{a['status_text']} · {a['clients']} {'Gerät' if a['clients'] == 1 else 'Geräte'} · {fmt_dur(a['uptime_s'])} Laufzeit"
            summ = base + (" · " + "; ".join(probs) if probs else "")
        comps.append({"id": a["id"], "name": a["name"], "type": "ap", "role": a["model"], "status": a["state"], "summary": summ,
                      "facts": facts, "temp": None, "wear": None})
    return comps


# ───────────────────────── Betrieb ─────────────────────────
_lock = threading.Lock()
_state = {"doc": None, "error": "noch keine Daten", "t": 0}


def write_health(doc):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = os.path.join(DATA_DIR, "wlan_health.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": doc["ts"], "components": health_components(doc)}, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(DATA_DIR, "wlan_health.json"))
    except OSError as e:
        print(f"wlan_health.json nicht schreibbar: {e}", flush=True)


def refresh(api):
    now = time.time()
    try:
        doc = build(fetch(api, now), now)
    except Exception as e:  # noqa: BLE001
        msg = str(e) if isinstance(e, ApiError) else type(e).__name__
        with _lock:
            _state["error"] = msg
            _state["t"] = now
        print(time.strftime("%d.%m. %H:%M:%S"), "WLAN-Abruf fehlgeschlagen:", msg, flush=True)
        return False
    with _lock:
        _state.update(doc=doc, error=None, t=now)
    write_health(doc)
    return True


def loop(api):
    ok_before = None
    while True:
        ok = refresh(api)
        if ok != ok_before:
            d = _state["doc"]
            print(time.strftime("%d.%m. %H:%M:%S"), "WLAN-Abruf wieder in Ordnung" if ok else "WLAN-Abruf gestört",
                  f"({len(d['aps'])} APs, {d['summary']['clients']} Geräte)" if ok and d else "", flush=True)
            ok_before = ok
        time.sleep(INTERVAL)


def snapshot():
    with _lock:
        doc, err, t = _state["doc"], _state["error"], _state["t"]
    if doc is None:
        return {"ts": t or time.time(), "ok": False, "error": err, "aps": [], "clients": [], "traffic": [], "findings": [], "summary": {}}
    out = dict(doc)
    if err:                       # letzter Stand bleibt sichtbar, aber als gestoert gekennzeichnet (ts = Zeitpunkt der Daten)
        out["ok"], out["error"] = False, err
    return out


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/wlan.json":
            self._send(200, json.dumps(snapshot(), ensure_ascii=False, allow_nan=False).encode("utf-8"))
        elif path == "/healthz":
            self._send(200, b"ok", "text/plain")
        else:
            self._send(404, b"{}")

    def log_message(self, *args):
        pass


def main():
    cid, sec = os.environ.get("OMADA_CLIENT_ID", ""), os.environ.get("OMADA_CLIENT_SECRET", "")
    if not cid or not sec:
        sys.exit("OMADA_CLIENT_ID/OMADA_CLIENT_SECRET fehlen (env_file omada.env)")
    api = Omada(URL, cid, sec)
    if "--once" in sys.argv:         # Probelauf: Kurzfassung ausgeben, nichts schreiben
        now = time.time()
        doc = build(fetch(api, now), now)
        print(json.dumps({"summary": doc["summary"], "aps": [{k: a[k] for k in ("name", "state", "clients", "uptime_s")} for a in doc["aps"]],
                          "findings": doc["findings"], "traffic_punkte": len(doc["traffic"])}, ensure_ascii=False, indent=1))
        return
    threading.Thread(target=loop, args=(api,), daemon=True).start()
    print(f"wlan-server auf :{PORT}, Abruf alle {INTERVAL} s von {URL}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
