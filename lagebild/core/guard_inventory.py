"""Waechter: Inventar (Momentaufnahmen je Host) und Versionsermittlung fuer die Komponenten des Registers.

Versionsquellen, erste brauchbare gewinnt: Prometheus (Kernel/OS), HTTP-Abfragen im Heimnetz (vLLM, Prometheus, Loki, Qdrant),
docker-proxy (Image-Tags der NAS-Container, nur lesend), WLAN-Daten (Omada), FRITZ!Box, und die Inventar-Momentaufnahmen
(Ausgabe von audit/sammeln_linux.sh), die ein Mensch oder ein Zeitplan auffrischt. Das Alter der Momentaufnahme wird gemeldet.
"""
import json
import os
import re
import shutil
import time
import urllib.request

from guard_lib import parse_inventory, ver_from_labels, ver_from_ref


def lan_http(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "heimnetz-waechter/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def lan_headers(url, timeout=8):
    """Antwortkoepfe einer Seite im eigenen Netz (ein GET, der Inhalt wird nicht gelesen); Umleitungen werden verfolgt. Schluessel in Kleinbuchstaben."""
    req = urllib.request.Request(url, headers={"User-Agent": "heimnetz-waechter/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return {k.lower(): v for k, v in r.getheaders()}


class Inventory:
    """Momentaufnahmen unter <dir>/<host>.txt (Host-Schluessel wie im Register: nas, spark, jetson)."""

    def __init__(self, directory, labels, seed_dir=None, clock=time.time):
        self.dir, self.labels, self.clock = directory, labels, clock
        os.makedirs(directory, exist_ok=True)
        if seed_dir and os.path.isdir(seed_dir):
            for n in os.listdir(seed_dir):
                if n.endswith(".txt") and not os.path.exists(os.path.join(directory, n)):
                    shutil.copy2(os.path.join(seed_dir, n), os.path.join(directory, n))   # erste Momentaufnahme (Stand des Audits), Zeitstempel bleibt erhalten
        self._cache = {}

    def load(self):
        out = {}
        for key, label in self.labels.items():
            p = os.path.join(self.dir, key + ".txt")
            if not os.path.exists(p):
                continue
            mt = os.path.getmtime(p)
            if p not in self._cache or self._cache[p][0] != mt:
                self._cache[p] = (mt, parse_inventory(label, open(p, encoding="utf-8", errors="replace").read()))
            h = dict(self._cache[p][1])
            h["key"], h["ts"] = key, mt
            out[key] = h
        return out


def dig(obj, path):
    for part in path.split("."):
        if isinstance(obj, dict):
            obj = obj.get(part)
        else:
            return None
    return obj


class Versions:
    def __init__(self, inventory, lan_get=lan_http, prometheus="http://prometheus:9090", docker_proxy="http://docker-proxy:2375",
                 wlan_url=None, fritz_url="http://fritz.box/jason_boxinfo.xml", clock=time.time, lan_head=lan_headers):
        self.inv, self.lan, self.prom, self.dock = inventory, lan_get, prometheus, docker_proxy
        self.lan_head = lan_head
        self.wlan_url, self.fritz_url, self.clock = wlan_url, fritz_url, clock
        self._containers = None
        self._wlan = None
        self.errors = {}

    def start_run(self):
        self._containers = None
        self._wlan = None

    # -------------------------------------------------------------- einzelne Quellen
    def _json(self, url):
        return json.loads(self.lan(url).decode("utf-8", "replace"))

    def _containers_json(self):
        if self._containers is None:
            try:
                self._containers = self._json(self.dock + "/containers/json")
            except Exception as e:  # noqa: BLE001
                self.errors["docker-proxy"] = type(e).__name__
                self._containers = []
        return self._containers

    def wlan(self):
        if self._wlan is None:
            try:
                self._wlan = self._json(self.wlan_url) if self.wlan_url else {}
            except Exception as e:  # noqa: BLE001
                self.errors["wlan"] = type(e).__name__
                self._wlan = {}
        return self._wlan

    def _from(self, s, snaps):
        q = s.get("q")
        if q == "prometheus":
            d = self._json(self.prom + "/api/v1/query?query=" + urllib.request.quote(s["query"], safe=""))
            res = d["data"]["result"]
            return res[0]["metric"].get(s["label"]) if res else None
        if q == "http":
            raw = self.lan(s["url"]).decode("utf-8", "replace")
            try:
                v = dig(json.loads(raw), s["pfad"]) if s.get("pfad") else raw
            except ValueError:
                v = raw
            if s.get("regex"):
                m = re.search(s["regex"], str(v))
                return m.group(1) if m else None
            return str(v) if v is not None else None
        if q == "http-header":   # z. B. X-Powered-By: PHP/8.5.5 einer Anwendung, deren PHP-Version sonst niemand liefert (kein Blick in den Container)
            v = self.lan_head(s["url"]).get(s["header"].lower())
            if v and s.get("regex"):
                m = re.search(s["regex"], v)
                return m.group(1) if m else None
            return v
        if q == "docker-proxy":
            for c in self._containers_json():
                if any(n.lstrip("/") == s["container"] for n in c.get("Names", [])):
                    m = re.search(s.get("regex") or r":v?(\d+(?:\.\d+)+)", c.get("Image", ""))
                    return m.group(1) if m else None
            return None
        if q == "wlan":
            w = self.wlan()
            if s["feld"] == "controller":
                return w.get("controller")
            if s["feld"] == "ap_firmware":
                fw = [(a.get("firmware") or "") for a in w.get("aps", [])]
                m = re.match(r"(\d+(?:\.\d+)+)", fw[0]) if fw else None
                return m.group(1) if m else None
            return None
        if q == "fritz":
            t = self.lan(self.fritz_url).decode("utf-8", "replace")
            m = re.search(r"<j:Version>(\d+)\.(\d+)\.(\d+)</j:Version>", t)
            return "%d.%s" % (int(m.group(2)), m.group(3)) if m else None
        host = snaps.get(s.get("host", ""))
        if not host:
            return None
        if q == "inventar-kern":
            return host["kv"].get("KERNEL")
        if q == "inventar-os":
            return host["kv"].get("VERSION_ID")
        if q == "inventar-hostpkg":   # Paket des Rechners selbst (kein Container), z. B. ein VPN-Dienst auf dem Gateway; Name als regulaerer Ausdruck
            rx = re.compile(s["name"])
            for p in host["pkgs"]:
                if rx.search(p[0]) or rx.search(p[1]):
                    return re.sub(r"[-+~].*$", "", p[2])   # 1.80.2-1 -> 1.80.2 (Debian-Revision abschneiden)
            return None
        c = None
        for cc in host["containers"]:
            if s.get("container") and cc["name"] == s["container"]:
                c = cc
        if q == "inventar-image" and c:
            v = ver_from_ref(c["ref"]) or ver_from_labels((host["images"].get(c["iid"]) or {}).get("labels"))
            if s.get("abbildung"):   # Image-Version ist nicht die Programmversion (z. B. ein Image-Tag v26.11.3, in dem Programmversion 2.8.0 steckt): feste Zuordnung; unbekannte Image-Version -> keine Version statt einer falschen
                return s["abbildung"].get(v)
            return v
        block = host["inner"].get(c["iid"]) if c else None
        if q == "inventar-pkg" and block:
            rx = re.compile(s["name"])
            for p in block["pkgs"]:
                if rx.search(p[1]) or rx.search(p[0]):
                    return re.sub(r"-r\d+$", "", p[2])
        if q == "inventar-pip" and block:
            for n, v in block["pip"]:
                if n.lower() == s["name"]:
                    return v
        return None

    def resolve(self, comp):
        """-> {'version', 'quelle', 'alter_s'}; version None, wenn keine Quelle etwas liefert."""
        snaps = self.inv.load()
        for s in comp.get("version", []):
            try:
                v = self._from(s, snaps)
            except Exception as e:  # noqa: BLE001
                self.errors[comp["id"] + ":" + s.get("q", "?")] = type(e).__name__
                continue
            if v:
                age = None
                if s.get("q", "").startswith("inventar") and snaps.get(s.get("host")):
                    age = self.clock() - snaps[s["host"]]["ts"]
                return {"version": v, "quelle": s["q"], "alter_s": age, "image_datum": self._image_date(comp, snaps)}
        return {"version": None, "quelle": None, "alter_s": None, "image_datum": self._image_date(comp, snaps)}

    @staticmethod
    def _image_date(comp, snaps):
        """Bau-Datum des Images aus dem Inventar (fuer Images ohne Versionsnummer wie ':main')."""
        for s in comp.get("version", []):
            if s.get("q", "").startswith("inventar-") and s.get("container") and snaps.get(s.get("host")):
                h = snaps[s["host"]]
                for c in h["containers"]:
                    if c["name"] == s["container"]:
                        return ((h["images"].get(c["iid"]) or {}).get("created") or "")[:10] or None
        return None
