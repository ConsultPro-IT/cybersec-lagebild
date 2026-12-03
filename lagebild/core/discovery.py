"""Entdeckung im Heimnetz: Geraete, neue Ports, Kandidaten fuer die Beobachtungsliste.

Rein beobachtend. Quellen: scan.json des Scanners (ARP + TCP-Verbindungsaufbau auf einer festen Portliste)
und die Geraeteliste der FRITZ!Box (TR-064 Hosts, nur lesend). Es wird nichts angemeldet, nichts
ausprobiert, was ueber einen TCP-Verbindungsaufbau hinausgeht, und nur im Heimnetz-Bereich der Konfiguration.
(Die Anmeldepruefung der Dienste, ein einziger GET ohne Zugangsdaten, liegt bewusst getrennt in exposure.py.)
Das LLM bekommt von hier nur Zusammenfassungen und Kandidaten-IDs, keine Zugriffsmoeglichkeit.
"""
import json
import re
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from common import clean_text, fact, fmt_dauer

PORT_NAMES = {
    21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "HTTP", 81: "HTTP", 110: "POP3", 139: "NetBIOS",
    143: "IMAP", 443: "HTTPS", 445: "SMB", 515: "LPD", 548: "AFP", 554: "RTSP", 631: "IPP", 873: "rsync",
    993: "IMAPS", 1433: "SQL Server", 1883: "MQTT", 2049: "NFS", 3000: "Webdienst", 3001: "Webdienst", 3100: "Webdienst", 3306: "MySQL/MariaDB",
    3389: "RDP", 4000: "Webdienst", 5000: "Webdienst", 5001: "Webdienst", 5900: "VNC", 6333: "Qdrant", 6875: "Wiki",
    7070: "Dashboard", 7072: "Speedtest", 7073: "Lagebild", 8000: "API", 8080: "Webdienst",
    8081: "Webdienst", 8082: "Webdienst", 8088: "Webdienst", 8090: "Webdienst", 8096: "Jellyfin", 8100: "Webdienst",
    8123: "Home Assistant", 8443: "HTTPS", 9000: "Webdienst", 9090: "Prometheus", 9100: "Node-Exporter",
    9101: "Messdienst", 9102: "Messdienst", 9443: "HTTPS", 9999: "UGOS-Oberflaeche",
}
RISKY = {21, 23, 25, 110, 139, 445, 1433, 3306, 3389, 5900, 6333, 2049, 873, 1883}
WEBISH = {80, 443, 3000, 3001, 3100, 4000, 5000, 5001, 6875, 7070, 7071, 7072, 7073, 8000, 8080, 8081, 8082, 8088, 8090,
          8096, 8100, 8123, 8443, 9000, 9090, 9443, 9999}


def mac_norm(mac):
    return (mac or "").upper().replace("-", ":")


_KINDS = [
    ("tablet", ("ipad", "tablet", "galaxy-tab")),
    ("watch", ("watch", "garmin", "fitbit")),
    ("phone", ("iphone", "galaxy", "pixel", "android-", "oneplus", "handy", "phone", "redmi")),
    ("console", ("playstation", "ps5", "ps4", "xbox", "nintendo")),
    ("computer", ("macbook", "laptop", "notebook", "desktop", "-pc", "pc-", "imac")),
    ("tv", ("tv", "fire", "echo", "amazon", "streaming", "chromecast", "sonos")),
    ("printer", ("drucker", "printer", "envy", "laserjet")),
    ("home", ("roborock", "vacuum", "miele", "haushalt", "thermostat", "homematic", "shelly", "hue")),
    ("router", ("fritz", "router")),
    ("wifi", ("access point", "accesspoint", "eap", "wlan")),
    ("server", ("nas", "spark", "jetson", "gateway", "vm ", "dashboard", "lagebild", "server", "ugreen", "switch", "tp-link", "qemu")),
]


def device_kind(name, vendor="", role="", private=False):
    """Grobe Geraeteart fuer das Symbol in der Oberflaeche (reine Anzeige, keine Sicherheitsentscheidung)."""
    s = " ".join((name or "", vendor or "", role or "")).lower()
    if (name or "").strip().lower() == "switch" and private:
        return "console"   # Nintendo Switch meldet sich nur als "Switch" mit privater MAC
    for kind, words in _KINDS:
        if any(w in s for w in words):
            return kind
    return "phone" if private else "other"


def is_private_mac(mac):
    try:
        return bool(int(mac_norm(mac)[1], 16) & 2)
    except Exception:  # noqa: BLE001
        return False


def _tags(xml):
    return dict(re.findall(r"<(New\w+)>(.*?)</\1>", xml, re.S))


def fritz_hosts(base_url, timeout=6, post=None):
    """Geraeteliste der FRITZ!Box per TR-064 (Hosts:1), nur lesende Aktionen."""
    def soap(action, body=""):
        env = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
               's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
               '<u:%s xmlns:u="urn:dslforum-org:service:Hosts:1">%s</u:%s></s:Body></s:Envelope>') % (action, body, action)
        req = urllib.request.Request(base_url.rstrip("/") + "/upnp/control/hosts", data=env.encode(), headers={
            "Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": '"urn:dslforum-org:service:Hosts:1#%s"' % action})
        if post:
            return post(req)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    n = int(_tags(soap("GetHostNumberOfEntries")).get("NewHostNumberOfEntries", "0"))
    out = []
    for i in range(min(n, 300)):
        t = _tags(soap("GetGenericHostEntry", "<NewIndex>%d</NewIndex>" % i))
        mac = mac_norm(t.get("NewMACAddress"))
        if not mac:
            continue
        out.append({"mac": mac, "ip": t.get("NewIPAddress", ""), "name": clean_text(t.get("NewHostName", ""), 60),
                    "active": t.get("NewActive") == "1", "iface": t.get("NewInterfaceType", ""),
                    "source": t.get("NewAddressSource", "")})
    return out


def identity(rows, seeds):
    """Bekannt/ignoriert je Geraet. Handys/Konsolen wechseln ihre private MAC regelmaessig: gleicher Name + private MAC wie ein
    bestaetigtes (oder ignoriertes) Geraet gilt als dasselbe Geraet, sonst meldet jede neue MAC "unbekannt". Auch rueckwirkend."""
    nm = lambda r: (r["name"] or "").strip().lower()
    acked = {nm(r) for r in rows if r["private_mac"] and r["acked"] and nm(r)}
    ign = {nm(r) for r in rows if r["private_mac"] and r["ignored"] and nm(r)}
    known = lambda r: bool(r["acked"] or seeds.get(r["ip"]) or (r["private_mac"] and nm(r) in acked))
    ignored = lambda r: bool(r["ignored"] or (r["private_mac"] and nm(r) in ign))
    return known, ignored


INFRA_KINDS = {"server", "router", "wifi"}   # sollen immer erreichbar sein; alles andere ist ein Endgeraet (darf aus oder im Ruhezustand sein)
KIND_LABEL = {"computer": "Laptop/Computer", "phone": "Handy", "tablet": "Tablet", "watch": "Uhr", "console": "Konsole", "tv": "Fernseher/Streaming",
              "printer": "Drucker", "home": "Haushaltsgeraet", "other": "Geraet", "server": "Server", "router": "Router", "wifi": "Access Point"}
NAS_ONLY = {6875, 7070, 7072, 7073, 9999}   # diese Portnamen gelten nur auf der NAS (Wiki, Dashboard, Speedtest, Lagebild, UGOS)


def port_label(port, name="", role="", ip=None, nas_ip=None):
    """Anzeigename eines Ports. Namen aus der Tabelle gelten nur, wo sie stimmen: 7070 ist nur auf der NAS das Dashboard."""
    kind = device_kind(name, "", role)
    if port == 9100 and kind == "printer":
        return "Druckdienst"   # 9100 ist beim Drucker der Druckdienst (JetDirect), nicht der Node-Exporter
    if port in NAS_ONLY and nas_ip and ip and ip != nas_ip:
        return "Dienst"
    if port in (5000, 7000) and kind == "computer" and "mac" in (name or "").lower():
        return "AirPlay (macOS)"   # macOS 12+ hoert auf 5000/7000 fuer den AirPlay-Empfang, nur wenn der Mac wach ist
    return PORT_NAMES.get(port, "unbekannt")


def covered_ports(svc_names, watchlist):
    """(ip, port) aller Stellen, die schon geprueft oder verlinkt werden."""
    cov = set()

    def add_url(u):
        try:
            p = urllib.parse.urlparse(u)
            if p.hostname:
                cov.add((p.hostname, p.port or (443 if p.scheme == "https" else 80)))
        except Exception:  # noqa: BLE001
            pass
    for s in svc_names.values():
        if s.get("url"):
            add_url(s["url"])
        c = s.get("check") or {}
        if c.get("url"):
            add_url(c["url"])
        if c.get("type") == "tcp" and c.get("host"):
            cov.add((c["host"], int(c["port"])))
    for w in watchlist:
        sp = w["spec"]
        if w["type"] == "tcp":
            cov.add((sp["host"], int(sp["port"])))
        elif w["type"] == "http":
            add_url(sp["url"])
    return cov


class Discovery:
    def __init__(self, cfg, store, fritz=fritz_hosts, probe=None, background=True):
        self.cfg, self.store = cfg, store
        self.fritz, self.probe = fritz, probe
        self.bg = background
        self._busy = {}
        self._fritz_cache = ([], 0, None)  # Liste, Zeit, Fehler
        self._core_ports = {}  # ip -> (ts, [ports]) fuer Hosts, die der Scanner nicht sieht (die NAS selbst)
        self._core_probe_ts = 0
        self._alive = set()
        self.port_data, self.port_ts = {}, 0   # zuletzt gesehene offene Ports je Adresse (fuer den Soll-Ist-Abgleich in exposure.py)

    def _kick(self, name, fn):
        """Langsame Abfragen im Hintergrund, damit der Sammelzyklus nicht daran haengt."""
        if self._busy.get(name):
            return
        self._busy[name] = True

        def run():
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass
            finally:
                self._busy[name] = False
        if self.bg:
            threading.Thread(target=run, daemon=True).start()
        else:
            run()

    # ------------------------------------------------------------------ Eingaben
    def _read_scan(self):
        try:
            with open(self.cfg["scan"]["file"], encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _fritz(self, now):
        lst, ts, err = self._fritz_cache
        if now - ts >= self.cfg["fritz"]["interval_s"] or ts == 0:
            def job():
                try:
                    res, e = self.fritz(self.cfg["fritz"]["url"]), None
                except Exception as ex:  # noqa: BLE001
                    res, e = self._fritz_cache[0], type(ex).__name__
                self._fritz_cache = (res, now, e)
            self._kick("fritz", job)
        return self._fritz_cache[0], self._fritz_cache[2], self._fritz_cache[1] > 0

    def _probe_core(self, now):
        sc = self.cfg["scan"]
        if not self.probe or now - self._core_probe_ts < sc["port_interval_s"]:
            return
        self._core_probe_ts = now

        def job():
            for ip in sc.get("core_probe_hosts", []):
                with ThreadPoolExecutor(max_workers=16) as ex:
                    res = list(ex.map(lambda p: p if self.probe(ip, p) else None, sc["ports"]))
                self._core_ports[ip] = (now, [p for p in res if p is not None])
        self._kick("probe", job)

    # ------------------------------------------------------------------ Hauptschritt
    def update(self, now, svc_names, watchlist, dismissed):
        cfg, sc, store = self.cfg, self.cfg["scan"], self.store
        facts, summary = [], {}
        seeds = cfg.get("known_devices", {})
        vendors = cfg.get("vendors", {})
        nas_ip = (sc.get("core_probe_hosts") or [None])[0]

        scan = self._read_scan()
        fr, fr_err, fr_loaded = self._fritz(now)
        self._probe_core(now)

        # --- Meta: Scanner und FRITZ!Box-Liste
        if scan is None:
            facts.append(fact("meta:scan", "Netzwerkscanner", "warn", "keine Scan-Datei gefunden", src="net", group="Datenquellen", kind="meta"))
        else:
            age = now - float(scan.get("ts") or 0)
            facts.append(fact("meta:scan", "Netzwerkscanner", "warn" if age > cfg["stale"]["scan_s"] else "ok",
                              ("seit %s keine neue Messung" % fmt_dauer(age)) if age > cfg["stale"]["scan_s"] else "aktuell",
                              src="net", group="Datenquellen", kind="meta"))
        if not fr_loaded:
            pass  # erste Abfrage laeuft noch im Hintergrund
        elif fr_err:
            facts.append(fact("meta:fritz", "FRITZ!Box-Geraeteliste", "hint", "nicht lesbar (%s)" % fr_err, src="net",
                              group="Datenquellen", kind="meta"))
        else:
            facts.append(fact("meta:fritz", "FRITZ!Box-Geraeteliste", "ok", "%d Eintraege" % len(fr), src="net",
                              group="Datenquellen", kind="meta"))

        # --- Beobachtungen zusammenfuehren (je MAC)
        scan_ts = float(scan.get("ts")) if scan else 0
        new_scan = scan is not None and scan_ts != store.kv_get("last_scan_ts", 0)
        if new_scan:
            store.kv_set("last_scan_ts", scan_ts)
        seen = {}
        for h in (scan or {}).get("hosts", []):
            mac = mac_norm(h.get("mac"))
            if mac and now - scan_ts < cfg["stale"]["scan_s"]:
                seen[mac] = {"ip": h.get("ip"), "alive": True, "ports": h.get("ports")}
        for h in fr:
            d = seen.setdefault(h["mac"], {"ip": h["ip"], "alive": False, "ports": None})
            d["fritz_name"], d["fritz_active"], d["iface"] = h["name"], h["active"], h["iface"]
            if h["active"]:
                d["alive"] = True
            if h["ip"] and not d.get("ip"):
                d["ip"] = h["ip"]

        for mac, d in seen.items():
            row = store.q("SELECT * FROM devices WHERE mac=?", (mac,))
            ip = d.get("ip") or ""
            name = d.get("fritz_name") or (row[0]["name"] if row else "")
            ports = d.get("ports")
            if row:
                r = row[0]
                store.x("UPDATE devices SET ip=?, name=?, last_seen=?, scans_seen=scans_seen+?, ports=? WHERE mac=?",
                        (ip or r["ip"], name, now if d["alive"] else r["last_seen"], 1 if (new_scan and d["alive"]) else 0,
                         json.dumps(ports) if ports is not None else r["ports"], mac))
            elif d["alive"]:
                store.x("INSERT INTO devices(mac,ip,name,vendor,first_seen,last_seen,scans_seen,private_mac,ports) VALUES(?,?,?,?,?,?,?,?,?)",
                        (mac, ip, name, vendors.get(mac[:8], ""), now, now, 1 if new_scan else 0,
                         1 if is_private_mac(mac) else 0, json.dumps(ports) if ports is not None else None))

        devices = store.q("SELECT * FROM devices ORDER BY ip")
        # Handys/Konsolen wechseln ihre private MAC regelmaessig: gleicher Name + private MAC wie ein bestaetigtes (oder ignoriertes)
        # Geraet gilt als dasselbe Geraet, sonst meldet jede neue MAC "unbekannt". Gilt auch rueckwirkend, nur private MACs.
        is_known, is_ignored = identity(devices, seeds)
        alive_macs = {m for m, d in seen.items() if d["alive"]}
        self._alive = alive_macs
        by_ip = {}
        for r in devices:
            if r["mac"] in alive_macs and r["ip"]:
                by_ip[r["ip"]] = r

        # --- Neue/unbekannte Geraete
        unknown = []
        for r in devices:
            known = is_known(r)
            if known or is_ignored(r) or r["mac"] not in alive_macs:
                continue
            if r["scans_seen"] < sc.get("new_device_min_scans", 2) and scan is not None:
                continue
            unknown.append(r)
            nm = r["name"] or r["vendor"] or "ohne Namen"
            priv = " · private MAC (typisch Handy/Tablet)" if r["private_mac"] else ""
            facts.append(fact("net:new:" + r["mac"], "Unbekanntes Geraet im Netz: " + nm, "hint",
                              "%s · MAC %s%s · erstmals vor %s" % (r["ip"], r["mac"], priv, fmt_dauer(now - r["first_seen"])),
                              src="net", group="Netzwerk", host="netz", kind="newdevice", tags=["neu"]))

        # --- Ueberwachte Geraete: fehlen oder tauchen mit anderer MAC auf
        for ip, seed in seeds.items():
            sev = seed.get("watch")
            if not sev:
                continue
            row = by_ip.get(ip)
            hist = store.q("SELECT * FROM devices WHERE ip=? ORDER BY last_seen DESC LIMIT 1", (ip,))
            if row:
                facts.append(fact("net:present:" + ip, seed["name"] + ": im Netz", "ok", "gesehen", src="net",
                                  group="Netzwerk", host="netz", kind="presence"))
                key = "seedmac:" + ip
                prev = store.kv_get(key)
                if prev is None:
                    store.kv_set(key, row["mac"])
                elif prev != row["mac"]:
                    facts.append(fact("net:macchange:" + ip, seed["name"] + ": andere MAC auf bekannter Adresse", "warn",
                                      "%s meldet sich jetzt mit %s statt %s" % (ip, row["mac"], prev), src="net",
                                      group="Netzwerk", host="netz", kind="macchange"))
            elif hist:
                gone = now - hist[0]["last_seen"]
                if gone > sc["missing_grace_s"]:
                    facts.append(fact("net:missing:" + ip, seed["name"] + ": nicht mehr im Netz", sev,
                                      "seit %s nicht gesehen" % fmt_dauer(gone), src="net", group="Netzwerk",
                                      host="netz", kind="missing"))

        # --- Ports: Basislinie lernen, Abweichungen melden
        port_data = {}
        for ip, r in by_ip.items():
            if r["acked"] or seeds.get(ip):
                if r["ports"]:
                    port_data[ip] = json.loads(r["ports"])
        for ip, (ts, ports) in self._core_ports.items():
            port_data[ip] = ports
        # Fuer den Soll-Ist-Abgleich: Ports je Adresse und der Zeitpunkt des juengsten Port-Durchlaufs (Scanner oder eigene Pruefung)
        self.port_data = {ip: list(p) for ip, p in port_data.items()}
        self.port_ts = max([float((scan or {}).get("ports_ts") or 0)] + [ts for ts, _ in self._core_ports.values()])
        ignore_above = cfg["candidates"]["ignore_ports_above"]
        for ip, ports in port_data.items():
            ports = [p for p in ports if p <= ignore_above]
            name = seeds.get(ip, {}).get("name") or (by_ip.get(ip) or {}).get("name") or ip
            skey = "portscans:" + ip
            # Jeder abgeschlossene Port-Durchlauf zaehlt einmal (Scanner: ports_ts, NAS: Zeit der eigenen Pruefung)
            sig = self._core_ports[ip][0] if ip in self._core_ports else (scan or {}).get("ports_ts")
            if sig and store.kv_get("portsig:" + ip) != sig:
                store.kv_set("portsig:" + ip, sig)
                store.kv_set(skey, (store.kv_get(skey, 0) or 0) + 1)
            n = store.kv_get(skey, 0)
            base = {r["port"]: r for r in store.q("SELECT * FROM port_baseline WHERE ip=?", (ip,))}
            if n <= sc["port_baseline_scans"]:
                for p in ports:
                    if p not in base:
                        store.x("INSERT INTO port_baseline(ip,port,first_seen,acked) VALUES(?,?,?,1)", (ip, p, now))
                base = {r["port"]: r for r in store.q("SELECT * FROM port_baseline WHERE ip=?", (ip,))}
            for p in ports:
                if p not in base:
                    risky = p in RISKY
                    facts.append(fact("net:port:%s:%d" % (ip, p), "%s: neuer offener Port %d (%s)" % (name, p, port_label(p, name, seeds.get(ip, {}).get("role", ""), ip, nas_ip)),
                                      "warn" if risky else "hint",
                                      "Port %d war bei der Basislinie nicht offen%s" % (p, " · gilt als sicherheitsrelevant" if risky else ""),
                                      src="net", group="Netzwerk", host="netz", kind="newport", tags=["neu"]))
            for p, b in base.items():
                if p not in ports and now - b["first_seen"] > 86400 and n > sc["port_baseline_scans"]:
                    facts.append(fact("net:portclosed:%s:%d" % (ip, p), "%s: Port %d nicht mehr offen (%s)" % (name, p, port_label(p, name, seeds.get(ip, {}).get("role", ""), ip, nas_ip)),
                                      "hint", "war seit der Basislinie offen", src="net", group="Netzwerk", host="netz", kind="portclosed"))

        # --- Kandidaten fuer die Beobachtungsliste
        # Kandidaten = Dienste, deren AUSFALL gemeldet werden koennte. Protokolle, bei denen "offen" selbst
        # das Thema ist (SMB, Datenbanken, Fernzugang), sind keine Kandidaten, sondern ein Fall fuer die Port-Basislinie.
        cov = covered_ports(svc_names, watchlist)
        cands = []
        for ip, ports in port_data.items():
            name = seeds.get(ip, {}).get("name") or ip
            for p in ports:
                if p > ignore_above or p in RISKY or (ip, p) in cov:
                    continue
                cid = "cand:tcp:%s:%d" % (ip, p)
                if cid in dismissed:
                    continue
                pname = port_label(p, name, seeds.get(ip, {}).get("role", ""), ip, nas_ip)
                cands.append({"id": cid, "type": "watch_tcp", "ziel": "%s:%d" % (ip, p), "spec": {"host": ip, "port": p},
                              "label": "%s: Port %d (%s)" % (name, p, pname),
                              "beleg": "offen, wird bisher nicht geprueft",
                              "score": (3 if p in WEBISH else 1) + (1 if p in PORT_NAMES else 0)})
        cands.sort(key=lambda c: (-c["score"], c["ziel"]))
        cands = cands[: cfg["candidates"]["max"]]

        alive_list = []
        for r in devices:
            if r["mac"] in alive_macs:
                seed = seeds.get(r["ip"], {})
                shown = seed.get("name") or r["name"] or r["vendor"] or "ohne Namen"
                alive_list.append({"mac": r["mac"], "ip": r["ip"], "name": shown,
                                   "known": is_known(r), "ignored": is_ignored(r),
                                   "private": bool(r["private_mac"]), "vendor": r["vendor"],
                                   "kind": device_kind(shown, r["vendor"], seed.get("role", ""), bool(r["private_mac"]))})
        summary = {"devices_total": len(devices), "alive": len(alive_list), "unknown": len(unknown),
                   "scan_age_s": round(now - scan_ts) if scan else None, "fritz_ok": fr_err is None,
                   "ports_known_hosts": len(port_data)}
        return facts, cands, alive_list[:80], summary

    # ------------------------------------------------------------------ Kontext fuer Pruefungen
    def device_context(self, ip, now):
        """Was ist das fuer ein Geraet, und ist es gerade im Netz? Endgeraete (Laptop, Handy, Drucker ...) duerfen aus sein."""
        seed = self.cfg.get("known_devices", {}).get(ip, {})
        rows = self.store.q("SELECT * FROM devices WHERE ip=? ORDER BY last_seen DESC LIMIT 1", (ip,))
        if not rows and not seed:
            return None
        r = rows[0] if rows else None
        name = seed.get("name") or (r["name"] if r else "") or ip
        kind = device_kind(name, r["vendor"] if r else "", seed.get("role", ""), bool(r and r["private_mac"]))
        return {"name": name, "kind": kind, "mac": r["mac"] if r else None, "alive": bool(r and r["mac"] in self._alive), "last_seen": r["last_seen"] if r else None,
                "endpoint": kind not in INFRA_KINDS and not seed.get("watch")}

    # ------------------------------------------------------------------ Detailansicht
    def detail(self, now, svc_names, watchlist):
        """Alle bekannten Geraete mit Zustand und Ports (fuer die Heimnetz-Detailansicht)."""
        cfg, seeds = self.cfg, self.cfg.get("known_devices", {})
        nas_ip = (cfg["scan"].get("core_probe_hosts") or [None])[0]
        rows = self.store.q("SELECT * FROM devices ORDER BY ip")
        base = {(r["ip"], r["port"]) for r in self.store.q("SELECT ip, port FROM port_baseline")}
        base_ips = {ip for ip, _ in base}
        cov = covered_ports(svc_names, watchlist)
        watched = {(w["spec"]["host"], int(w["spec"]["port"])) for w in watchlist if w["type"] == "tcp"}
        is_known, is_ignored = identity(rows, seeds)
        limit = cfg["candidates"]["ignore_ports_above"]
        out, open_ports, new_ports = [], 0, 0
        for r in rows:
            ip, seed = r["ip"] or "", seeds.get(r["ip"], {})
            ports = self._core_ports[ip][1] if ip in self._core_ports else (json.loads(r["ports"]) if r["ports"] else [])
            plist = []
            for p in sorted(p for p in ports if p <= limit):
                state = "basis" if (ip, p) in base else ("neu" if ip in base_ips else "")
                plist.append({"port": p, "name": port_label(p, seed.get("name") or r["name"], seed.get("role", ""), ip, nas_ip), "state": state, "risky": p in RISKY,
                              "watched": (ip, p) in watched, "covered": (ip, p) in cov})
                new_ports += state == "neu"
            open_ports += len(plist)
            name = seed.get("name") or r["name"] or r["vendor"] or "ohne Namen"
            out.append({"mac": r["mac"], "ip": ip, "name": name, "vendor": r["vendor"] or "", "role": seed.get("role", ""), "watch": seed.get("watch"),
                        "kind": device_kind(name, r["vendor"], seed.get("role", ""), bool(r["private_mac"])), "private": bool(r["private_mac"]),
                        "alive": r["mac"] in self._alive, "known": is_known(r), "ignored": is_ignored(r), "seed": bool(seed),
                        "first_seen": r["first_seen"], "last_seen": r["last_seen"], "ports": plist})
        scan = self._read_scan() or {}
        return {"now": now, "devices": out, "open_ports": open_ports, "new_ports": new_ports, "baseline_hosts": len(base_ips),
                "scan": {"ts": scan.get("ts"), "ports_ts": scan.get("ports_ts"), "hosts": len(scan.get("hosts") or [])},
                "fritz": {"ok": self._fritz_cache[2] is None and self._fritz_cache[1] > 0, "entries": len(self._fritz_cache[0])}}

    # ------------------------------------------------------------------ Rueckmeldungen
    def ack_device(self, mac, label=None):
        self.store.x("UPDATE devices SET acked=1, ignored=0, label=COALESCE(?, label) WHERE mac=?", (label, mac_norm(mac)))

    def ignore_device(self, mac):
        self.store.x("UPDATE devices SET ignored=1 WHERE mac=?", (mac_norm(mac),))

    def ack_port(self, ip, port, now):
        self.store.x("INSERT INTO port_baseline(ip,port,first_seen,acked) VALUES(?,?,?,1) "
                     "ON CONFLICT(ip,port) DO UPDATE SET acked=1", (ip, int(port), now))

    def ack_mac(self, ip):
        row = self.store.q("SELECT mac FROM devices WHERE ip=? ORDER BY last_seen DESC LIMIT 1", (ip,))
        if row:
            self.store.kv_set("seedmac:" + ip, row[0]["mac"])


class NullDiscovery(Discovery):
    """Netz-Entdeckung aus (`discovery.enabled: false`, z. B. im Buero: kein Scan im Firmennetz ohne Freigabe der IT).

    Keine Abfrage der FRITZ!Box, kein Scanner, keine Geraete- oder Port-Meldungen und keine Kandidaten. Die Dienstpruefungen
    der Quellen (HTTP/TCP) laufen unabhaengig davon weiter."""

    def update(self, now, svc_names, watchlist, dismissed):
        return [], [], [], {"devices_total": 0, "alive": 0, "unknown": 0, "scan_age_s": None, "fritz_ok": True,
                            "ports_known_hosts": 0, "aus": True}
