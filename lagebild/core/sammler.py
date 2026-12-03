#!/usr/bin/env python3
"""Sammler: liefert dem Kern die Betriebsdaten eines Standorts im Format des klassischen Dashboards (ops.json, status.json,
services.json), wenn es dort kein klassisches Dashboard gibt (Buero).

Nur lesend und nur Standardbibliothek: je Pruefung ein TCP-Verbindungsaufbau oder ein HTTP-GET, optional ein GET an den
Messagenten eines Rechners (`agent`, Antwort wie ops_agent: {"ts", "items": [...]}). Es werden keine Zugangsdaten verwendet,
nichts geschrieben, nichts verwaltet. Die Dienste antworten dem Kern im Docker-Netz (Port 8020, nicht veroeffentlicht).

Konfiguration (JSON, Pfad SAMMLER_CONFIG, Standard /app/sammler.json):
  interval_s, timeout_s, port
  hosts   : [{id, name, desc, address, reach_port (Standard 22) | reach (eigene Pruefung), optional, agent}]
  groups  : [{id, name, items: [{id, name, host, check: {type: http|tcp, url | host+port}, critical}]}]
  netz    : [{id, name, desc, service}]   Geraete ohne Agent (Router): Zustand aus der Dienstpruefung `service`

Pfade: /ops.json, /status.json, /services.json (fuer den Kern) und /classic/status.json (fuer das klassische Dashboard, mit den
Rechnern als Dienste `h-<rechner>`), /health.
"""
import json
import os
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CFG_PATH = os.environ.get("SAMMLER_CONFIG", "/app/sammler.json")

_ctx = ssl.create_default_context()
_ctx.check_hostname = False   # interne Dienste mit selbstsignierten Zertifikaten: geprueft wird nur, ob sie antworten
_ctx.verify_mode = ssl.CERT_NONE


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Weiterleitungen nicht folgen: ein 302 auf die Anmeldeseite heisst 'Dienst lebt'."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_ctx), _NoRedirect)


def _ms(t0):
    return round((time.monotonic() - t0) * 1000)


def check(spec, timeout=4):
    """Ein Ergebnis je Pruefung: {up, ms, code?, err?}. 3xx/4xx heisst: der Dienst antwortet; erst ab 500 gilt er als gestoert."""
    t0 = time.monotonic()
    try:
        if spec.get("type") == "tcp":
            with socket.create_connection((spec["host"], int(spec["port"])), timeout=timeout):
                pass
            return {"up": True, "ms": _ms(t0)}
        req = urllib.request.Request(spec["url"], headers={"User-Agent": "lagebild-sammler/1"})
        try:
            with _opener.open(req, timeout=timeout) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        return {"up": code < 500, "ms": _ms(t0), "code": code}
    except Exception as e:  # noqa: BLE001 - jede Stoerung heisst "nicht erreichbar"
        return {"up": False, "ms": None, "err": type(e).__name__}


def fetch_agent(url, timeout=6):
    """Messagent eines Rechners: (Erreichbarkeit, Daten oder None)."""
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = json.load(r)
        return {"up": True, "ms": _ms(t0)}, data
    except Exception as e:  # noqa: BLE001
        return {"up": False, "ms": None, "err": type(e).__name__}, None


def service_specs(cfg):
    specs = {}
    for g in cfg.get("groups", []):
        for it in g.get("items", []):
            specs[it["id"]] = it["check"]
    for it in cfg.get("background", []):   # Pruefungen ohne eigene Gruppe (Router): zaehlen als Dienst, erscheinen in 'netz'
        specs[it["id"]] = it["check"]
    return specs


def host_reach_spec(h):
    if h.get("reach"):
        return h["reach"]
    return {"type": "tcp", "host": h["address"], "port": int(h.get("reach_port", 22))}


def services_json(cfg):
    """Namen und Rechnerzuordnung der Dienste (der Kern liest id/name/host aus allen Objekten mit id+name)."""
    groups = [{"id": g["id"], "name": g["name"],
               "items": [{"id": it["id"], "name": it["name"], "host": it.get("host", "")} for it in g.get("items", [])]}
              for g in cfg.get("groups", [])]
    hosts = [{"id": h["id"], "name": h["name"]} for h in cfg.get("hosts", [])]
    background = [{"id": b["id"], "name": b["name"]} for b in cfg.get("background", [])]
    return {"groups": groups, "hosts": hosts, "background": background}


def net_items(cfg, services):
    """Geraete ohne Agent (Router): nur Erreichbarkeit aus der Dienstpruefung."""
    out = []
    for n in cfg.get("netz", []):
        r = services.get(n["service"])
        status = "unknown" if not r else ("ok" if r["up"] else "fail")
        out.append({"id": "x-" + n["id"], "name": n["name"], "desc": n.get("desc", ""), "kind": "host", "group": "Erreichbarkeit",
                    "status": status, "detail": ("%s ms" % r["ms"] if r and r["up"] else ("nicht erreichbar" if r else "")),
                    "last_run": None, "last_result": None, "next_run": None, "schedule": "", "since": None})
    return out


def next_runs(hosts, now, limit=12):
    """'Als Naechstes' der Betriebsuebersicht: Eintraege mit geplantem Lauf (Sicherungen u. a.), frueheste zuerst. Gleiche Form wie beim ops-agent."""
    out = []
    for h in hosts:
        for i in h.get("items", []):
            t = i.get("next_run")
            if isinstance(t, (int, float)) and t > now and i.get("status") != "off":
                out.append({"id": i["id"], "name": i.get("name", i["id"]), "host": h.get("name", h.get("id", "")), "ts": t})
    out.sort(key=lambda x: x["ts"])
    return out[:limit]


def build_ops(cfg, reach, agents, services, now):
    """ops.json: ein Eintrag je Rechner (Erreichbarkeit, Messagent-Punkte) plus der Pseudo-Rechner 'netz'."""
    hosts = []
    for h in cfg.get("hosts", []):
        data = agents.get(h["id"])
        # Kennungen der Punkte muessen ueber alle Rechner eindeutig sein (jeder Rechner meldet z. B. "sys:updates"): Rechner-ID voranstellen
        items = [dict(i, id="%s:%s" % (h["id"], i["id"])) for i in (data or {}).get("items", [])]
        hosts.append({"id": h["id"], "name": h["name"], "desc": h.get("desc", ""), "reach": reach[h["id"]],
                      "optional": bool(h.get("optional")), "agent_ts": (data or {}).get("ts"), "items": items})
    hosts.append({"id": "netz", "name": "Netzwerk", "desc": "Geraete ohne Agent", "reach": {"up": True, "ms": None},
                  "agent_ts": now, "items": net_items(cfg, services)})
    counts = {"ok": 0, "warn": 0, "fail": 0, "off": 0, "unknown": 0}
    for h in hosts:
        if not h["reach"]["up"] and not h.get("optional"):
            counts["fail"] += 1
        for i in h["items"]:
            counts[i["status"]] = counts.get(i["status"], 0) + 1
    counts["total"] = sum(counts.values())
    return {"ts": now, "hosts": hosts, "summary": counts, "next": next_runs(hosts, now)}


METRICS_MAX_AGE_S = 90   # Kennzahlen eines Messagenten, der laenger schweigt, werden nicht mehr gezeigt (lieber keine Zahl als eine alte)


def agent_metrics(cfg, agents, now):
    """Kennzahlen je Rechner aus den Antworten der Messagenten: {rechner_id: {cpu, mem, disk, temp, ...}} (nur frische)."""
    out = {}
    for h in cfg.get("hosts", []):
        d = agents.get(h["id"])
        if d and d.get("metrics") and now - float(d.get("ts") or 0) <= METRICS_MAX_AGE_S:
            out[h["id"]] = {k: v for k, v in d["metrics"].items() if isinstance(v, (int, float))}
    return out


def build_status(cfg, services, now, agents=None):
    """status.json: Dienstpruefungen und (wenn Messagenten antworten) Kennzahlen je Rechner; prom_ok null = kein Prometheus an diesem Standort."""
    return {"ts": now, "interval": cfg.get("interval_s", 20), "services": services,
            "metrics": agent_metrics(cfg, agents or {}, now), "prom_ok": None}


def build_classic_status(cfg, services, reach, now, agents=None):
    """status.json fuer das klassische Dashboard: wie build_status, dazu die Erreichbarkeit der Rechner als Dienste `h-<rechner>`
    (die Kachelreihe 'Geraete im Netz'). Der Kern liest diese Fassung nicht: die Erreichbarkeit steht dort schon als Rechner-Meldung."""
    st = build_status(cfg, services, now, agents)
    st["services"] = dict(services, **{"h-%s" % k: v for k, v in reach.items()})
    return st


class Sammler:
    def __init__(self, cfg, check_fn=check, agent_fn=fetch_agent, clock=time.time):
        self.cfg, self.check, self.fetch_agent, self.clock = cfg, check_fn, agent_fn, clock
        self.lock = threading.Lock()
        self.ops, self.status, self.services, self.classic = None, None, services_json(cfg), None
        self.agent_last = {}   # Rechner-ID -> letzte gueltige Antwort des Messagenten

    def run_once(self):
        cfg, timeout = self.cfg, self.cfg.get("timeout_s", 4)
        specs = service_specs(cfg)
        reach_specs = {h["id"]: host_reach_spec(h) for h in cfg.get("hosts", [])}
        with ThreadPoolExecutor(max_workers=16) as pool:
            svc_f = {k: pool.submit(self.check, s, timeout) for k, s in specs.items()}
            rch_f = {k: pool.submit(self.check, s, timeout) for k, s in reach_specs.items()}
            agt_f = {h["id"]: pool.submit(self.fetch_agent, h["agent"]) for h in cfg.get("hosts", []) if h.get("agent")}
            services = {k: f.result() for k, f in svc_f.items()}
            reach = {k: f.result() for k, f in rch_f.items()}
            for k, f in agt_f.items():
                _, data = f.result()
                if data is not None:
                    # Empfangszeit statt Uhr des Rechners (Uhrenabweichung soll nichts verfaelschen); antwortet ein Agent nicht mehr,
                    # altert sein letzter Stand, und der Kern meldet "Messagent meldet sich nicht"
                    self.agent_last[k] = dict(data, ts=self.clock())
        now = self.clock()
        ops, status = build_ops(cfg, reach, self.agent_last, services, now), build_status(cfg, services, now, self.agent_last)
        classic = build_classic_status(cfg, services, reach, now, self.agent_last)
        with self.lock:
            self.ops, self.status, self.classic = ops, status, classic

    def body(self, path):
        with self.lock:
            obj = {"/ops.json": self.ops, "/status.json": self.status, "/services.json": self.services, "/classic/status.json": self.classic}.get(path)
        return None if obj is None else json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")


def make_handler(sammler):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            path = self.path.split("?")[0]
            if path == "/health":
                body, code = b'{"ok": true}', 200
            else:
                body = sammler.body(path)
                code = 200 if body is not None else (503 if path in ("/ops.json", "/status.json", "/classic/status.json") else 404)
                body = body or b'{"error": "noch keine Daten"}'
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # still
            pass
    return H


def main():
    with open(CFG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    sammler = Sammler(cfg)

    def loop():
        while True:
            try:
                sammler.run_once()
            except Exception as e:  # noqa: BLE001
                print("Sammler-Durchlauf fehlgeschlagen:", type(e).__name__, flush=True)
            time.sleep(cfg.get("interval_s", 20))
    threading.Thread(target=loop, daemon=True).start()
    port = int(cfg.get("port", 8020))
    print("Sammler auf :%d, %d Rechner, %d Dienste, Intervall %ss" % (
        port, len(cfg.get("hosts", [])), len(service_specs(cfg)), cfg.get("interval_s", 20)), flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(sammler)).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
