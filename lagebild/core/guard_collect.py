"""Waechter: Bestandsaufnahme (Pakete, Container) live bei den Wartungs-Agenten holen und als Momentaufnahme ablegen.

Der Agent jedes Rechners fuehrt auf GET /inventar das feste Sammelskript aus (dasselbe wie audit/sammeln_linux.sh von Hand) und antwortet mit
{"rc", "out", "err", ...}. Hier wird die Antwort geprueft (vollstaendig? sonst bleibt die alte Aufnahme liegen) und atomar als <Ordner>/<host>.txt
abgelegt; danach liest der Waechter sie wie jede andere Momentaufnahme. Faellt ein Rechner aus, gilt seine letzte Aufnahme weiter (das Alter wird
angezeigt), und die anderen Rechner sind davon nicht betroffen. Der Kern schreibt nur in seinen eigenen Ordner; auf den Rechnern wird nichts geaendert.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request

MIN_LINES = 100   # wie bei der Aufnahme von Hand (audit/inventar_auffrischen.sh): kuerzer gilt als unvollstaendig


def http_get_json(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "lagebild-waechter/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def check_snapshot(d):
    """Prueft die Antwort des Agenten; liefert den Text der Aufnahme oder wirft ValueError mit einem lesbaren Grund."""
    if not isinstance(d, dict):
        raise ValueError("Antwort nicht lesbar")
    if d.get("rc") != 0:
        raise ValueError("Sammelskript fehlgeschlagen: %s" % ((d.get("err") or "rc=%s" % d.get("rc"))[:80]))
    text = d.get("out")
    if not isinstance(text, str) or "### PAKETE" not in text or "### ENDE" not in text:
        raise ValueError("Aufnahme unvollständig (Abschnitte fehlen)")
    n = text.count("\n")
    if n <= MIN_LINES:
        raise ValueError("Aufnahme unvollständig (nur %d Zeilen)" % n)
    return text


class LiveInventory:
    def __init__(self, directory, agents, fetch=http_get_json, clock=time.time, timeout_s=300, log=print):
        self.dir, self.agents, self.fetch, self.clock, self.timeout, self.log = directory, dict(agents), fetch, clock, timeout_s, log
        self.status = {}   # Host -> {"ts", "ok", "fehler", "zeilen", "dauer_s"}
        self.lock = threading.Lock()
        os.makedirs(directory, exist_ok=True)

    def refresh(self):
        """Holt die Aufnahmen aller Rechner gleichzeitig. Liefert die Zustandsliste je Host (auch im Fehlerfall)."""
        threads = [threading.Thread(target=self._one, args=(h, u), daemon=True) for h, u in self.agents.items()]
        for t in threads:
            t.start()
        for t in threads:
            t.join(self.timeout + 30)
        with self.lock:
            return {h: dict(s) for h, s in self.status.items()}

    def _one(self, host, url):
        t0 = time.time()
        try:
            text = check_snapshot(self.fetch(url.rstrip("/") + "/inventar", self.timeout))
            self._write(host, text)
            st = {"ts": self.clock(), "ok": True, "fehler": None, "zeilen": text.count("\n"), "dauer_s": round(time.time() - t0, 1)}
        except urllib.error.HTTPError as e:
            why = {404: "Agent zu alt (ohne Bestandsaufnahme)", 429: "Agent liefert gerade schon eine Aufnahme", 403: "Agent verweigert den Zugriff"}.get(e.code, "Agent antwortet mit HTTP %s" % e.code)
            st = {"ts": self.clock(), "ok": False, "fehler": why, "zeilen": None, "dauer_s": round(time.time() - t0, 1)}
        except ValueError as e:
            st = {"ts": self.clock(), "ok": False, "fehler": str(e), "zeilen": None, "dauer_s": round(time.time() - t0, 1)}
        except Exception as e:  # noqa: BLE001
            st = {"ts": self.clock(), "ok": False, "fehler": "Agent nicht erreichbar (%s)" % type(e).__name__, "zeilen": None, "dauer_s": round(time.time() - t0, 1)}
        if not st["ok"]:
            self.log("Bestandsaufnahme %s: %s (die letzte Aufnahme bleibt)" % (host, st["fehler"]))
        with self.lock:
            self.status[host] = st

    def _write(self, host, text):
        tmp, final = os.path.join(self.dir, host + ".tmp"), os.path.join(self.dir, host + ".txt")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, final)   # atomar: der Waechter sieht nie eine halbe Datei
