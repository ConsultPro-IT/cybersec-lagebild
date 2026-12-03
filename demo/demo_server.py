#!/usr/bin/env python3
"""Demo-Server: zeigt die Oberfläche von Lagebild oder Dashboard mit ERFUNDENEN Beispieldaten, ohne Docker, ohne Netz, ohne Rechner dahinter.

    python3 demo/demo_server.py lagebild      # http://127.0.0.1:7073
    python3 demo/demo_server.py dashboard     # http://127.0.0.1:7070
    python3 demo/demo_server.py lagebild --schreiben ordner   # die erzeugten JSON-Antworten als Dateien ablegen (zum Ansehen)

Der Server liefert die statische Seite aus `<teil>/site/` und beantwortet die Schnittstellen der Seite (`/api/...` beim Lagebild,
`/status.json` usw. beim Dashboard) aus den Modulen `daten_lagebild.py` und `daten_dashboard.py`. Dort ist alles ausgedacht (Geräte,
Adressen 192.168.10.x, Kennungen CVE-2099-…, Zahlen); die Zeitangaben richten sich nach dem Zeitpunkt der Anfrage, der Zufall ist fest.
Schreibende Aufrufe (Rückmeldungen, Fragen, Speedtest) werden freundlich abgelehnt: Die Demo zeigt nur an.

Der Server lauscht nur auf 127.0.0.1 (anderes mit --host). Nur Python-Standardbibliothek.
"""
import argparse
import http.server
import importlib
import json
import mimetypes
import os
import sys
import threading
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))

MODI = {
    "lagebild": {"site": WURZEL / "lagebild" / "site", "modul": "daten_lagebild", "port": 7073},
    "dashboard": {"site": WURZEL / "dashboard" / "site", "modul": "daten_dashboard", "port": 7070},
}


class Daten:
    """Erzeugt die Antworten höchstens alle 30 Sekunden neu (die Zeitangaben bleiben plausibel, ohne dass jede Anfrage rechnet)."""

    def __init__(self, modul):
        self.modul, self.sperre, self.stand, self.antworten = modul, threading.Lock(), 0.0, {}

    def holen(self):
        with self.sperre:
            if time.time() - self.stand > 30 or not self.antworten:
                self.antworten = self.modul.erzeuge(time.time())
                self.stand = time.time()
            return self.antworten


def handler(site: Path, daten: Daten):
    class H(http.server.BaseHTTPRequestHandler):
        server_version = "demo"

        def log_message(self, *a):
            pass

        def _senden(self, code, body: bytes, typ="application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            pfad = self.path.split("?", 1)[0]
            antworten = daten.holen()
            if pfad in antworten:
                return self._senden(200, json.dumps(antworten[pfad], ensure_ascii=False).encode("utf-8"))
            if pfad.startswith("/api/") or pfad.endswith(".json") and pfad.count("/") == 1 and not (site / pfad.lstrip("/")).is_file():
                return self._senden(404, b'{"ok": false, "error": "in der Demo nicht vorhanden"}')
            rel = "index.html" if pfad in ("/", "") else pfad.lstrip("/")
            datei = (site / rel).resolve()
            if site.resolve() not in datei.parents and datei != site.resolve():
                return self._senden(404, b"nicht gefunden", "text/plain; charset=utf-8")
            if datei.is_dir():
                datei = datei / "index.html"
            if not datei.is_file():
                return self._senden(404, b"nicht gefunden", "text/plain; charset=utf-8")
            typ = mimetypes.guess_type(str(datei))[0] or "application/octet-stream"
            if typ.startswith("text/") or typ in ("application/javascript", "application/json"):
                typ += "; charset=utf-8"
            return self._senden(200, datei.read_bytes(), typ)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                self.rfile.read(min(n, 65536))
            self._senden(200, json.dumps({"ok": False, "error": "Demo: nur Anzeige, es wird nichts geändert"}).encode("utf-8"))

    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("teil", choices=sorted(MODI))
    ap.add_argument("--port", type=int)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--schreiben", metavar="ORDNER", help="die erzeugten Antworten als JSON-Dateien ablegen und beenden")
    a = ap.parse_args()
    m = MODI[a.teil]
    modul = importlib.import_module(m["modul"])
    daten = Daten(modul)
    if a.schreiben:
        out = Path(a.schreiben)
        for pfad, inhalt in daten.holen().items():
            ziel = out / pfad.strip("/").replace("/", "_")
            ziel = ziel.with_suffix(".json") if not ziel.name.endswith(".json") else ziel
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_text(json.dumps(inhalt, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print("geschrieben:", ziel)
        return
    port = a.port or m["port"]
    srv = http.server.ThreadingHTTPServer((a.host, port), handler(m["site"], daten))
    print("Demo %s: http://%s:%d  (Strg+C beendet; alle Daten sind erfunden)" % (a.teil, a.host, port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
