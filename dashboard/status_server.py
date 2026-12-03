#!/usr/bin/env python3
"""Status-Dienst fuer das Dashboard.

Prueft alle in services.json genannten Dienste serverseitig (HTTP oder TCP) und
fragt ein paar Kennzahlen bei Prometheus ab. Das Ergebnis liegt als /status.json
bereit und wird alle INTERVAL Sekunden im Hintergrund erneuert, damit jeder
Seitenaufruf nur einen zwischengespeicherten Wert liest.

Warum serverseitig: Der Browser kann HTTPS-Dienste mit selbstsigniertem Zertifikat
(WLAN-Controller, Passwort-Tresor) nicht pruefen und meldet sie faelschlich als "offline".

Nur Standardbibliothek. Reine Lesezugriffe, keine Anmeldedaten.
"""
import json
import os
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CFG_PATH = os.environ.get("SERVICES_JSON", "/app/services.json")
PROM_URL = os.environ.get("PROM_URL", "http://prometheus:9090")
JETSON_URL = os.environ.get("JETSON_STATS_URL", "http://192.168.10.200:9101/stats.json")
OPS_HOSTS_PATH = os.environ.get("OPS_HOSTS", "/app/ops_hosts.json")
OPS_INTERVAL = int(os.environ.get("OPS_INTERVAL", "20"))
PORT = int(os.environ.get("PORT", "8002"))
INTERVAL = int(os.environ.get("INTERVAL", "15"))
TIMEOUT = float(os.environ.get("TIMEOUT", "3"))

_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Weiterleitungen nicht folgen: ein 302 auf die Login-Seite heisst 'Dienst lebt'."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_ctx), _NoRedirect)

_lock = threading.Lock()
_state = {"ts": None, "interval": INTERVAL, "services": {}, "metrics": {}, "prom_ok": False}


def _ms(t0):
    return round((time.monotonic() - t0) * 1000)


def check(spec):
    """Ein Ergebnis je Pruefung: up (bool), ms, optional code/err."""
    t0 = time.monotonic()
    try:
        if spec.get("type") == "tcp":
            with socket.create_connection((spec["host"], int(spec["port"])), timeout=TIMEOUT):
                pass
            return {"up": True, "ms": _ms(t0)}
        req = urllib.request.Request(spec["url"], headers={"User-Agent": "dashboard-status/1"})
        try:
            with _opener.open(req, timeout=TIMEOUT) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code  # 3xx/4xx = Dienst antwortet
        return {"up": code < 500, "ms": _ms(t0), "code": code}
    except Exception as e:  # noqa: BLE001 - jede Stoerung heisst "nicht erreichbar"
        return {"up": False, "ms": None, "err": type(e).__name__}


def load_specs():
    with open(CFG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    specs = {}
    for g in cfg.get("groups", []):
        for it in g.get("items", []):
            specs[it["id"]] = it.get("check") or {"type": "http", "url": it["url"]}
    for key in ("hosts", "background"):
        for it in cfg.get(key, []):
            specs[it["id"]] = it["check"]
    return specs


def prom(expr):
    try:
        url = PROM_URL + "/api/v1/query?" + urllib.parse.urlencode({"query": expr})
        with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
            res = json.load(r)["data"]["result"]
        if not res:
            return None
        v = float(res[0]["value"][1])
        return v if v == v and abs(v) != float("inf") else None
    except Exception:  # noqa: BLE001
        return None


def jetson_stats():
    """Kennzahlen des Jetson vom kleinen Messdienst (jetson/stats_server.py, Port 9101, antwortet nur der NAS)."""
    try:
        with urllib.request.urlopen(JETSON_URL, timeout=TIMEOUT) as r:
            d = json.load(r)
        if not d.get("ts") or time.time() - d["ts"] > 60:
            return None   # Messdienst steht: lieber keine Zahlen als alte
        keep = ("cpu", "mem", "gpu", "gpu_mhz", "temp", "power", "disk", "uptime", "containers", "mode")
        return {k: d.get(k) for k in keep}
    except Exception:  # noqa: BLE001
        return None


# Kennzahlen: NAS ueber cAdvisor, Spark ueber node-exporter, nvidia-smi-Textdatei und vLLM.
METRICS = {
    "nas.cpu": '100*sum(rate(container_cpu_usage_seconds_total{id="/"}[2m]))/max(machine_cpu_cores)',
    "nas.mem": '100*max(container_memory_working_set_bytes{id="/"})/max(machine_memory_bytes)',
    "nas.containers": 'count(container_last_seen{name!=""})',
    "nas.uptime": 'max(time()-container_start_time_seconds{id="/"})',
    "spark.cpu": '100*(1-avg(rate(node_cpu_seconds_total{job="spark-node",mode="idle"}[2m])))',
    "spark.mem": '100*(1-max(node_memory_MemAvailable_bytes{job="spark-node"})/max(node_memory_MemTotal_bytes{job="spark-node"}))',
    "spark.gpu": 'max(nvidia_gpu_utilization_percent)',
    "spark.temp": 'max(nvidia_gpu_temperature_celsius)',
    "spark.power": 'max(nvidia_gpu_power_watts)',
    "spark.disk": '100*(1-max(node_filesystem_avail_bytes{job="spark-node",mountpoint="/"})/max(node_filesystem_size_bytes{job="spark-node",mountpoint="/"}))',
    "spark.uptime": 'max(time()-node_boot_time_seconds{job="spark-node"})',
    "spark.requests": 'sum(vllm:num_requests_running)+sum(vllm:num_requests_waiting)',
}


def snapshot():
    try:
        specs = load_specs()
    except Exception as e:  # noqa: BLE001
        with _lock:
            _state.update(ts=time.time(), error="services.json: " + type(e).__name__)
        return
    with ThreadPoolExecutor(max_workers=16) as pool:
        svc_f = {k: pool.submit(check, s) for k, s in specs.items()}
        met_f = {k: pool.submit(prom, q) for k, q in METRICS.items()}
        jet_f = pool.submit(jetson_stats)
        services = {k: f.result() for k, f in svc_f.items()}
        flat = {k: f.result() for k, f in met_f.items()}
        jet = jet_f.result()
    metrics = {}
    for key, val in flat.items():
        grp, name = key.split(".", 1)
        metrics.setdefault(grp, {})[name] = None if val is None else round(val, 1)
    if jet:
        metrics["jetson"] = jet
    with _lock:
        _state.update(
            ts=time.time(),
            services=services,
            metrics=metrics,
            prom_ok=any(v is not None for v in flat.values()),
        )
        _state.pop("error", None)


def _loop():
    while True:
        try:
            snapshot()
        except Exception as e:  # noqa: BLE001 - der Dienst darf nie sterben
            print("snapshot-Fehler:", type(e).__name__, flush=True)
        time.sleep(INTERVAL)


# ───────── Betriebsübersicht: Agenten der Rechner einsammeln ─────────
_ops_lock = threading.Lock()
_ops_state = {"ts": None, "hosts": [], "summary": {}, "next": []}


def _fetch_agent(h):
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(h["url"], timeout=6) as r:
            data = json.load(r)
        return {"up": True, "ms": _ms(t0)}, data
    except Exception as e:  # noqa: BLE001
        return {"up": False, "ms": None, "err": type(e).__name__}, None


def _net_items():
    """Rechner ohne Agent (FRITZ!Box, VPN-Gateway): nur Erreichbarkeit aus dem Status-Dienst."""
    with _lock:
        svc = dict(_state.get("services", {}))
    out = []
    for sid, name, desc in (("h-fritz", "FRITZ!Box", "Router, DNS, WLAN, Telefonie"), ("h-gateway", "VPN-Gateway", "VPN Exit-Node und Subnet-Router")):
        r = svc.get(sid)
        status = "unknown" if not r else ("ok" if r["up"] else "fail")
        out.append({"id": "x-" + sid, "name": name, "desc": desc, "kind": "host", "group": "Erreichbarkeit", "status": status,
                    "detail": (f"{r['ms']} ms" if r and r["up"] else ("nicht erreichbar" if r else "")), "last_run": None,
                    "last_result": None, "next_run": None, "schedule": "", "since": None})
    return out


def collect_ops():
    try:
        with open(OPS_HOSTS_PATH, encoding="utf-8") as f:
            cfgs = json.load(f)
    except Exception as e:  # noqa: BLE001
        with _ops_lock:
            _ops_state.update(ts=time.time(), error="ops_hosts.json: " + type(e).__name__)
        return
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [(h, pool.submit(_fetch_agent, h)) for h in cfgs]
        got = [(h, f.result()) for h, f in futs]
    hosts = []
    for h, (reach, data) in got:
        items = (data or {}).get("items", [])
        hosts.append({"id": h["id"], "name": h["name"], "desc": h.get("desc", ""), "reach": reach, "optional": bool(h.get("optional")),
                      "agent_ts": (data or {}).get("ts"), "items": items})
    hosts.append({"id": "netz", "name": "Netzwerk", "desc": "Geräte ohne Agent", "reach": {"up": True, "ms": None}, "agent_ts": time.time(), "items": _net_items()})
    counts = {"ok": 0, "warn": 0, "fail": 0, "off": 0, "unknown": 0}
    nxt = []
    for h in hosts:
        if not h["reach"]["up"] and not h.get("optional"):
            # ein Rechner ohne Antwort zaehlt als Stoerung; ein Rechner, der aus sein darf (Laptop), zaehlt gar nicht
            counts["fail"] += 1
        for i in h["items"]:
            counts[i["status"]] = counts.get(i["status"], 0) + 1
            if i.get("next_run") and i["status"] != "off":
                nxt.append({"name": i["name"], "host": h["name"], "ts": i["next_run"], "id": i["id"]})
    nxt.sort(key=lambda x: x["ts"])
    # alles, was in sehr kurzen Abstaenden laeuft (alle 1-5 Minuten), stoert in der Liste "als Naechstes"
    nxt = [x for x in nxt if x["ts"] - time.time() > 0][:400]
    counts["total"] = sum(counts.values())
    # Zahlenwerte aus den Agenten (Eintraege mit "metric": "<gruppe>.<name>", z. B. dbserver.cpu, sql.logpct) als Kennzahlen
    # in /status.json: so zeichnen beide Dashboards sie wie die Werte von NAS, Spark und Jetson und das Lagebild speichert den Verlauf.
    agent_metrics = {}
    for h in hosts:
        if not h["reach"]["up"]:
            continue                                   # kein Agent, keine (alten) Werte
        for i in h["items"]:
            m, v = i.get("metric"), i.get("value")
            if m and "." in m and isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf"):
                grp, name = m.split(".", 1)
                agent_metrics.setdefault(grp, {})[name] = round(float(v), 1)
    with _lock:
        _agent_metrics.clear()
        _agent_metrics.update(agent_metrics)
    with _ops_lock:
        _ops_state.update(ts=time.time(), hosts=hosts, summary=counts, next=nxt)
        _ops_state.pop("error", None)


def current_ops():
    with _ops_lock:
        return json.dumps(_ops_state, ensure_ascii=False, allow_nan=False).encode("utf-8")


def _ops_loop():
    time.sleep(3)
    while True:
        try:
            collect_ops()
        except Exception as e:  # noqa: BLE001
            print("ops-Fehler:", type(e).__name__, flush=True)
        time.sleep(OPS_INTERVAL)


def start_background():
    threading.Thread(target=_loop, daemon=True).start()
    threading.Thread(target=_ops_loop, daemon=True).start()


_agent_metrics = {}          # aus den Betriebs-Agenten (collect_ops), unabhaengig vom Prometheus-Takt


def current():
    with _lock:
        state = dict(_state)
        if _agent_metrics:
            merged = {k: dict(v) for k, v in (state.get("metrics") or {}).items()}
            for grp, vals in _agent_metrics.items():
                merged.setdefault(grp, {}).update(vals)
            state["metrics"] = merged
        return json.dumps(state, ensure_ascii=False, allow_nan=False).encode("utf-8")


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
        if path == "/status.json":
            self._send(200, current())
        elif path == "/ops.json":
            self._send(200, current_ops())
        elif path == "/healthz":
            self._send(200, b"ok", "text/plain")
        else:
            self._send(404, b"{}")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    start_background()
    print(f"Status-Dienst auf :{PORT}, Intervall {INTERVAL}s, Prometheus {PROM_URL}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
