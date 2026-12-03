"""Erfundene Beispieldaten für die Oberfläche des Lagebilds (Demo, siehe demo_server.py).

Alles hier ist ausgedacht: Geräte, Adressen (192.168.10.x), Kennungen (CVE-2099-…), Texte, Zahlen. Es stammt nichts aus einem echten Netz.
Die Antworten haben die Form der Schnittstellen des Kerns (`core/server.py`): /api/view, /api/ops, /api/network, /api/exposure, /api/guard,
/api/fluss, /api/weltlage, /api/wirkung, /api/berichte, /api/bericht, /api/judgements, /api/judgement/last, /api/health.
Zeitangaben richten sich nach `jetzt`, der Zufall ist fest (gleicher Aufruf, gleiche Bilder).

`erzeuge(jetzt)` liefert {Pfad: Antwort}.
"""
import json
import random
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
TAG = 86400
ZUFALL = random.Random(42)


def reihe(n, basis, schwankung, glatt=0.0, einbrueche=()):
    werte, letzter = [], basis
    for _ in range(n):
        neu = basis + ZUFALL.uniform(-schwankung, schwankung)
        letzter = glatt * letzter + (1 - glatt) * neu
        werte.append(round(letzter, 1))
    for i, w in einbrueche:
        werte[i] = w
    return werte


# ------------------------------------------------------------------ Geräte

def geraet(name, ip, art, bekannt=True, privat=False, hersteller="", rolle="", lebt=True, tage=30, ports=None):
    mac = "02:00:5E:10:00:%02X" % int(ip.split(".")[-1])
    return {"mac": mac, "ip": ip, "name": name, "vendor": hersteller, "role": rolle, "watch": None, "kind": art, "private": privat,
            "alive": lebt, "known": bekannt, "ignored": False, "seed": bekannt, "first_seen": 0, "last_seen": 0, "ports": ports or [], "_tage": tage}


def port(nr, name, zustand="basis", riskant=False):
    return {"port": nr, "name": name, "state": zustand, "risky": riskant, "watched": False, "covered": True}


def geraete_liste():
    return [
        geraet("Router", "192.168.10.1", "router", rolle="Router, DHCP, DNS", ports=[port(53, "DNS"), port(80, "Router-Oberfläche"), port(443, "Router-Oberfläche")]),
        geraet("Switch", "192.168.10.24", "router", rolle="Netzwerk", ports=[port(80, "Weboberfläche")]),
        geraet("Access Point 1", "192.168.10.25", "wifi", rolle="WLAN", ports=[port(80, "Weboberfläche"), port(443, "Weboberfläche")]),
        geraet("Access Point 2", "192.168.10.26", "wifi", rolle="WLAN", ports=[port(80, "Weboberfläche"), port(443, "Weboberfläche")]),
        geraet("Spielkonsole", "192.168.10.33", "console", rolle="Spielkonsole"),
        geraet("Haushaltsgerät", "192.168.10.37", "home", rolle="Haushalt"),
        geraet("Drucker", "192.168.10.42", "printer", rolle="Drucker", lebt=False),
        geraet("Laptop", "192.168.10.49", "computer", rolle="Arbeitsgerät", lebt=False),
        geraet("NAS", "192.168.10.62", "server", rolle="NAS (Beispiel)",
               ports=[port(22, "SSH"), port(80, "Verwaltungsoberfläche"), port(443, "Verwaltungsoberfläche"), port(445, "SMB"), port(3300, "Grafana"),
                      port(7070, "Dashboard"), port(7072, "Speedtest"), port(7073, "Lagebild"), port(8080, "Dateimanager"), port(8123, "Smart-Home-Zentrale", "neu"),
                      port(9090, "Prometheus")]),
        geraet("vpn-gateway", "192.168.10.155", "server", rolle="VPN-Zugang von unterwegs", ports=[port(22, "SSH")]),
        geraet("VM", "192.168.10.166", "server", rolle="VM auf dem NAS", ports=[port(22, "SSH")]),
        geraet("Smartphone A", "192.168.10.172", "phone", privat=True, rolle="Handy"),
        geraet("dbserver", "192.168.10.176", "server", rolle="Datenbank-VM auf dem NAS", ports=[port(22, "SSH"), port(1433, "SQL Server")]),
        geraet("Spark", "192.168.10.178", "server", rolle="KI-Rechner", ports=[port(22, "SSH"), port(3000, "Webdienst"), port(8000, "API"), port(9100, "Node-Exporter")]),
        geraet("Jetson", "192.168.10.200", "server", rolle="KI-Rechner", ports=[port(22, "SSH"), port(8080, "Webdienst")]),
        geraet("Smartphone B", "192.168.10.41", "phone", privat=True),
        geraet("Tablet", "192.168.10.42", "tablet"),
        geraet("Smart-TV", "192.168.10.50", "tv", hersteller="Beispiel"),
        geraet("Saugroboter", "192.168.10.70", "home"),
        geraet("Smartwatch", "192.168.10.71", "watch", privat=True),
        geraet("Neues-Geraet", "192.168.10.57", "other", bekannt=False, tage=2),
        geraet("Unbekanntes-Tablet", "192.168.10.88", "tablet", bekannt=False, privat=True, tage=0),
    ]


def geraete_mit_zeit(jetzt):
    out = []
    for g in geraete_liste():
        d = dict(g)
        tage = d.pop("_tage")
        d["first_seen"] = jetzt - tage * TAG - 3600
        d["last_seen"] = jetzt - (60 if d["alive"] else 3 * TAG)
        out.append(d)
    return out


def einfach(g):
    return {k: g[k] for k in ("mac", "ip", "name", "known", "ignored", "private", "vendor", "kind")}


# ------------------------------------------------------------------ Betrieb (nutzt, wenn vorhanden, die Daten des Dashboards)

def ops_aus_dashboard(jetzt):
    try:
        import daten_dashboard
        o = daten_dashboard.erzeuge(jetzt)["/ops.json"]
    except Exception:
        return None
    hosts = []
    for h in o.get("hosts", []):
        reach = h.get("reach") or {}
        hosts.append({"id": h["id"], "name": h.get("name"), "desc": h.get("desc"), "up": bool(reach.get("up", h.get("up", False))), "ms": reach.get("ms"),
                      "optional": bool(h.get("optional")), "agent_ts": h.get("agent_ts"), "items": h.get("items", [])})
    return {"ts": jetzt, "now": jetzt, "summary": o.get("summary"), "hosts": hosts,
            "next": [{"id": n.get("id"), "name": n.get("name"), "host": n.get("host"), "ts": n.get("ts")} for n in (o.get("next") or [])][:22]}


def ops_eigene(jetzt):
    """Rückfall, falls das Dashboard-Modul fehlt: kleine eigene Betriebsübersicht."""
    namen = [("nas", "NAS", "Dateien, Container, Überwachung", 42), ("spark", "Spark", "KI-Rechner", 38), ("jetson", "Jetson", "KI-Rechner", 15),
             ("dbserver", "Datenbank-Server", "Datenbanken und Sicherungen", 22), ("vm", "VM", "VM auf dem NAS", 4), ("netz", "Netzwerk", "Geräte ohne Agent", 2)]
    hosts = []
    for hid, name, desc, n in namen:
        items = [{"id": "%s-%d" % (hid, i), "name": "Prüfung %d" % (i + 1), "desc": "", "kind": "check", "group": "Dienste", "status": "ok", "detail": "in Ordnung",
                  "last_run": jetzt - 120, "last_result": "ok", "next_run": jetzt + 180, "schedule": "alle 5 Min.", "since": jetzt - 6 * TAG} for i in range(n)]
        hosts.append({"id": hid, "name": name, "desc": desc, "up": True, "ms": 8 + len(hid), "optional": False, "agent_ts": jetzt - 30, "items": items})
    hosts.append({"id": "laptop", "name": "Laptop", "desc": "Arbeitsgerät, nur wenn im Netz", "up": False, "ms": None, "optional": True, "agent_ts": None, "items": []})
    gesamt = sum(len(h["items"]) for h in hosts)
    return {"ts": jetzt, "now": jetzt, "summary": {"ok": gesamt, "warn": 0, "fail": 0, "off": 0, "unknown": 0, "total": gesamt}, "hosts": hosts, "next": []}


def ops_kurz(ops):
    """Die Kurzfassung, die /api/view als `ops` trägt: Rechner mit Ampel, Auffälliges, nächster Lauf."""
    hosts, issues, ok_sum, tot_sum = [], [], 0, 0
    for h in ops["hosts"]:
        items = h["items"]
        ok = sum(1 for i in items if i.get("status") == "ok")
        total = len(items)
        schlecht = [i for i in items if i.get("status") in ("warn", "fail")]
        if not h["up"] and h["optional"]:
            hosts.append({"id": h["id"], "name": h["name"], "lv": "idle", "label": "aus", "ok": 0, "total": 0, "up": False, "optional": True})
            continue
        hosts.append({"id": h["id"], "name": h["name"], "lv": "warn" if schlecht else "ok", "label": ("%d/%d" % (ok, total)) if ok != total else "",
                      "ok": ok, "total": total, "up": h["up"], "optional": h["optional"]})
        for i in schlecht:
            issues.append({"lv": i.get("status"), "name": i.get("name"), "detail": i.get("detail"), "host": h["name"]})
        ok_sum += ok
        tot_sum += total
    s = ops.get("summary") or {}
    summary = {"ok": s.get("ok", ok_sum), "warn": s.get("warn", 0), "fail": s.get("fail", 0), "off": s.get("off", 0), "unknown": s.get("unknown", 0),
               "total": s.get("total", tot_sum), "active": s.get("total", tot_sum)}
    nxt = (ops.get("next") or [{}])[0]
    return {"ts": ops["ts"], "stale": False, "summary": summary, "pct": round(100 * summary["ok"] / max(1, summary["total"])), "hosts": hosts, "issues": issues,
            "n_issues": len(issues), "next": {"name": nxt.get("name", "Internet-Speedtest"), "host": nxt.get("host", "NAS"), "ts": nxt.get("ts", ops["ts"] + 1800)}}


# ------------------------------------------------------------------ Befunde des Wächters

def befund(bid, titel, komp, host, quelle, floor, kev=False, epss=None, sev=None, installiert=None, behoben=None, fix=False, aktion="beobachten", cves=(),
           hinweise=(), detail="", tage=2, bestaetigt=False, grund=None, gutachten=None):
    return {"id": bid, "titel": titel, "komp": komp, "host": host, "quelle": quelle, "floor": floor, "kev": kev, "epss": epss, "sev": sev, "installed": installiert,
            "fixed": behoben, "fix_available": fix, "aktion": aktion, "cves": list(cves), "advisories": list(hinweise), "detail": detail, "url": "", "images": [],
            "first_seen": tage, "llm": gutachten, "acked": bestaetigt, "ugos_cap": False, "ack_reason": grund, "ack_veraltet": False, "wartung_moeglich": fix}


def gutachten(betroffen, empfehlung, schritte, dringlichkeit, jetzt, bedingung=""):
    return {"betroffen": betroffen, "bedingung": bedingung, "widerlegt_durch": "", "relevante": [], "empfehlung": empfehlung, "schritte": schritte,
            "dringlichkeit": dringlichkeit, "ts": jetzt - 3000}


def befunde(jetzt):
    kev_cves = ["CVE-2099-10001", "CVE-2099-10002", "CVE-2099-10003", "CVE-2099-10004", "CVE-2099-10005", "CVE-2099-10006"]
    hinweise = [
        {"id": "CVE-2099-10001", "cve": "CVE-2099-10001", "sev": None, "summary": "Beispiel: Ein Fehler im Kernel erlaubt lokal die Ausweitung von Rechten.",
         "patched": "6.1.30", "published": None, "url": None, "kev": True},
        {"id": "CVE-2099-10002", "cve": "CVE-2099-10002", "sev": None, "summary": "Beispiel: Fehlende Prüfung im Netzwerkfilter ermöglicht das Überschreiben von Speicher.",
         "patched": "6.1.41", "published": None, "url": None, "kev": False},
        {"id": "CVE-2099-10003", "cve": "CVE-2099-10003", "sev": None, "summary": "Beispiel: Zugriff auf nicht initialisierten Speicher im Dateisystemtreiber.",
         "patched": "6.1.52", "published": None, "url": None, "kev": False},
    ]
    t = lambda tage: jetzt - tage * TAG  # noqa: E731
    offen = [
        befund("sec:nas-kernel:kernel", "NAS-Kernel 6.1.20: 12 Kernel-Lücken offen (1 davon ausgenutzt; u. a. CVE-2099-10001)", "NAS-Kernel", "nas", "Kernel", "warn",
               kev=True, epss=0.93, sev="critical", installiert="6.1.20", behoben="6.1.64", fix=True, aktion="update", cves=kev_cves, hinweise=hinweise,
               detail="Beispiel: Der Kernel des NAS ist älter als die Version, in der diese Lücken behoben sind. Für eine davon liegen laut CISA bereits Angriffe vor.",
               tage=t(2), gutachten=gutachten("ja", "update", ["Den Kernel auf mindestens 6.1.64 aktualisieren (Hersteller-Update einspielen).",
                                                                 "Danach das NAS neu starten, damit der neue Kernel läuft.",
                                                                 "Bis dahin keine fremden Container starten und den Zugang von außen prüfen."], 4, jetzt)),
        befund("sec:inv-spark:pending", "Spark: 14 ausstehende Updates (9 Sicherheit)", "Spark", "spark", "Inventar", "warn", aktion="update",
               detail="Wichtig: openssl, libcurl. Auf hold (apt überspringt sie): 2 Pakete.", tage=t(2),
               gutachten=gutachten("ja", "update", ["Prüfen, ob die 2 gehaltenen Pakete noch gebraucht werden.", "Die 14 Updates über apt einspielen und neu starten."], 3, jetzt)),
        befund("sec:inv-jetson:pending", "Jetson: 9 ausstehende Updates (8 Sicherheit)", "Jetson", "jetson", "Inventar", "warn", aktion="update", tage=t(2),
               gutachten=gutachten("ja", "update", ["Die 9 Updates einspielen, danach den Dienst neu starten."], 2, jetzt)),
        befund("sec:wid:webserver", "BSI/CERT-Bund · Webserver: 4 Meldung(en) betreffen den Webserver (auf dem NAS)", "Webserver", "nas", "BSI WID", "hint", epss=0.12,
               sev="high", aktion="beobachten", tage=t(6),
               detail="Betroffen: Webserver 1.22.1. Die Meldungen sind allgemein gehalten; geprüft wurde, welche der genannten CVE für die installierte Version noch offen sind."),
        befund("sec:wid:db", "BSI/CERT-Bund · Datenbank: 2 Meldung(en) betreffen die Datenbank", "Datenbank", "dbserver", "BSI WID", "hint", epss=0.02, sev="medium", tage=t(9)),
        befund("sec:osv:laufzeit", "Container-Laufzeit 27.0: 1 bekannte Lücken (1 medium)", "Container-Laufzeit", "spark", "GHSA", "hint", sev="medium", tage=t(12)),
        befund("sec:inv-gateway:pending", "Gateway: 2 ausstehende Updates (0 Sicherheit)", "Gateway", "gateway", "Inventar", "hint", aktion="update", tage=t(4)),
    ]
    bestaetigt = [
        befund("sec:lib:cve", "Beispiel-Bibliothek: CVE-2099-20002 in 2 Image(s)/Host(s) (wird ausgenutzt)", "Beispiel-Bibliothek", "spark", "Image", "crit", kev=True,
               aktion="update", cves=["CVE-2099-20002"], tage=t(20), bestaetigt=True, grund="Nicht betroffen: die betroffene Funktion wird nicht genutzt."),
        befund("sec:wid:drucker", "BSI/CERT-Bund · Druckserver: 1 Meldung(en)", "Druckserver", "netz", "BSI WID", "hint", sev="high", tage=t(30), bestaetigt=True,
               grund="Der Dienst ist abgeschaltet."),
    ]
    return offen, bestaetigt


def komponenten(jetzt):
    def k(kid, name, host, art, version, quelle, hinweis="", befunde=0, neueste=None, update=None):
        return {"id": kid, "name": name, "host": host, "art": art, "version": version, "quelle": quelle, "alter_s": None, "neueste": neueste, "update": update,
                "eol": None, "hinweis": hinweis, "befunde": befunde}
    return [k("nas-kernel", "NAS-Kernel", "nas", "kernel", "6.1.20", "prometheus", befunde=1), k("spark-kernel", "Spark-Kernel (Ubuntu)", "spark", "kernel", "6.8.0-60-generic", "prometheus"),
            k("gateway-kernel", "VPN-Gateway-Kernel (Ubuntu)", "gateway", "kernel", "6.8.0-60-generic", "prometheus"),
            k("grafana", "Grafana", "nas", "app", "11.4.0", "docker-proxy", neueste="11.4.0", update=False), k("prometheus", "Prometheus", "nas", "app", "2.55.1", "http", neueste="2.55.1", update=False),
            k("os-nas", "NAS-Betriebssystem (Debian 12)", "nas", "os", "12.8", "inventar-os"), k("os-spark", "Spark-Betriebssystem (Ubuntu 24.04)", "spark", "os", "24.04.2", "inventar-os")]


# ------------------------------------------------------------------ Angriffsfläche

def dienst(port_, name, soll, soll_text, ist, status, beleg, jetzt, geprueft=True):
    return {"port": port_, "name": name, "soll": soll, "soll_text": soll_text, "ist": ist, "status": status, "beleg": beleg, "grund": "", "bekannt": "",
            "geprueft": jetzt - 1800 if geprueft else None}


def exposure(jetzt):
    anm, off, aus = ("anmeldung", "Anmeldung nötig"), ("offen", "bewusst offen"), ("aus", "abgeschaltet")
    ssh = lambda: dienst(22, "SSH", "schluessel", "nur Schlüssel", "ungeprueft", "ungeprueft", "Anmeldeverfahren des SSH-Servers wird nicht geprüft", jetzt, False)  # noqa: E731
    spa = "HTTP 200, Seite lädt; ob der Browser eine Anmeldung zeigt, lässt sich so nicht prüfen"
    geraete = [
        {"ip": "192.168.10.62", "name": "NAS", "vollstaendig": True, "unerwartet": [], "dienste": [
            ssh(), dienst(80, "Verwaltungsoberfläche", *anm, "unklar", "unklar", spa, jetzt),
            dienst(443, "Verwaltungsoberfläche (TLS)", *anm, "anmeldung", "ok", "GET / 302, Umleitung auf /login", jetzt),
            dienst(445, "SMB", "dienst", "bekannter Dienst", "ungeprueft", "ungeprueft", "keine Anmeldeprüfung möglich", jetzt, False),
            dienst(3300, "Grafana", *anm, "anmeldung", "ok", "HTTP 401", jetzt),
            dienst(7070, "Dashboard", *off, "offen", "ok", "HTTP 200 ohne Hinweis auf eine Anmeldung", jetzt),
            dienst(7072, "Speedtest", *off, "offen", "ok", "bewusst offen, keine Prüfung hinterlegt", jetzt),
            dienst(7073, "Lagebild", *off, "offen", "ok", "HTTP 200 ohne Hinweis auf eine Anmeldung", jetzt),
            dienst(8080, "Dateimanager", *anm, "anmeldung", "ok", "GET / 302, Umleitung auf /login", jetzt),
            dienst(8123, "Smart-Home-Zentrale", *anm, "anmeldung", "ok", "HTTP 401", jetzt),
            dienst(8081, "Wiki", *anm, "nicht_erreichbar", "fehlt", "Verbindung abgelehnt", jetzt),
            dienst(9090, "Prometheus", *off, "offen", "ok", "HTTP 200 ohne Hinweis auf eine Anmeldung", jetzt),
            dienst(5900, "Fernzugriff", *aus, "zu", "ok", "Port geschlossen", jetzt)]},
        {"ip": "192.168.10.178", "name": "Spark", "vollstaendig": True, "unerwartet": [], "dienste": [
            ssh(), dienst(3000, "Chat-Oberfläche", *anm, "unklar", "unklar", spa, jetzt),
            dienst(8000, "LLM-Server", *off, "offen", "ok", "HTTP 200 ohne Hinweis auf eine Anmeldung", jetzt),
            dienst(8088, "Test-Oberfläche", *anm, "offen", "abweichung", "HTTP 200 ohne Hinweis auf eine Anmeldung", jetzt),
            dienst(9100, "Node-Exporter", *off, "offen", "ok", "HTTP 200 ohne Hinweis auf eine Anmeldung", jetzt)]},
        {"ip": "192.168.10.200", "name": "Jetson", "vollstaendig": True, "unerwartet": [], "dienste": [
            ssh(), dienst(8080, "Sprachdienst", *anm, "anmeldung", "ok", "HTTP 401", jetzt)]},
        {"ip": "192.168.10.155", "name": "VPN-Gateway", "vollstaendig": True, "unerwartet": [], "dienste": [ssh()]},
        {"ip": "192.168.10.166", "name": "VM", "vollstaendig": True, "unerwartet": [], "dienste": [ssh()]},
        {"ip": "192.168.10.176", "name": "dbserver", "vollstaendig": True, "unerwartet": [], "dienste": [
            ssh(), dienst(1433, "SQL Server", "dienst", "bekannter Dienst", "ungeprueft", "ungeprueft", "keine Anmeldeprüfung möglich", jetzt, False)]},
        {"ip": "192.168.10.1", "name": "Router", "vollstaendig": False, "unerwartet": [], "dienste": [
            dienst(53, "DNS", "dienst", "bekannter Dienst", "ungeprueft", "ungeprueft", "keine Anmeldeprüfung möglich", jetzt, False),
            dienst(80, "Router-Oberfläche", *anm, "unklar", "unklar", spa, jetzt), dienst(443, "Router-Oberfläche (TLS)", *anm, "unklar", "unklar", spa, jetzt)]},
        {"ip": "192.168.10.24", "name": "Switch", "vollstaendig": False, "unerwartet": [], "dienste": [dienst(80, "Weboberfläche", *anm, "anmeldung", "ok", "HTTP 401", jetzt)]},
        {"ip": "192.168.10.25", "name": "Access Point 1", "vollstaendig": False, "unerwartet": [], "dienste": [
            dienst(80, "Weboberfläche", *anm, "anmeldung", "ok", "HTTP 401", jetzt), dienst(443, "Weboberfläche (TLS)", *anm, "anmeldung", "ok", "HTTP 401", jetzt)]},
        {"ip": "192.168.10.26", "name": "Access Point 2", "vollstaendig": False, "unerwartet": [], "dienste": [
            dienst(80, "Weboberfläche", *anm, "anmeldung", "ok", "HTTP 401", jetzt), dienst(443, "Weboberfläche (TLS)", *anm, "anmeldung", "ok", "HTTP 401", jetzt)]},
    ]
    z = {"ohne_anmeldung": 0, "einrichtung_offen": 0, "geschuetzt": 0, "bewusst_offen": 0, "abweichungen": 0, "bekannte_abweichungen": 0, "unklar": 0, "ungeprueft": 0,
         "fehlt": 0, "unerwartet": 0}
    abweichungen = []
    for g in geraete:
        for d in g["dienste"]:
            if d["status"] == "ok" and d["soll"] == "anmeldung":
                z["geschuetzt"] += 1
            elif d["status"] == "ok" and d["soll"] == "offen":
                z["bewusst_offen"] += 1
            elif d["status"] in ("unklar", "ungeprueft", "fehlt"):
                z[d["status"]] += 1
            elif d["status"] == "abweichung":
                z["abweichungen"] += 1
                z["ohne_anmeldung"] += 1
                abweichungen.append({"geraet": g["name"], "ip": g["ip"], "port": d["port"], "name": d["name"], "ist": "offen", "soll": d["soll"], "bekannt": ""})
    karte = {"heimat": {"lon": 10.45, "lat": 51.17}, "netzwort": "Heimnetz", "netz_flach": True,
             "gegenstellen": [{"name": "VPN-Anbieter", "sub": "Zugang von unterwegs", "lon": -79.4, "lat": 43.7, "richtung": "beide", "lage": "t"},
                              {"name": "CISA KEV · EPSS", "sub": "Schwachstellen-Feeds", "lon": -77.0, "lat": 38.9, "richtung": "ein", "lage": "r"},
                              {"name": "GitHub", "sub": "Versionsprüfung", "lon": -122.4, "lat": 37.8, "richtung": "ein", "lage": "b"},
                              {"name": "Messenger", "sub": "Benachrichtigung", "lon": 55.3, "lat": 25.2, "richtung": "beide", "lage": "r"}],
             "aussen": [{"ziel": "192.168.10.155", "weg": "VPN", "schutz": "Schlüssel nötig", "beleg": "Beispiel, nicht automatisch gemessen"}],
             "geraete_extra": [{"ip": "192.168.10.49", "name": "Laptop", "sub": "Arbeitsgerät"}],
             "schluessel": [{"von": "192.168.10.49", "auf": ["192.168.10.62", "192.168.10.178", "192.168.10.200"], "beleg": "Beispiel: SSH-Schlüssel liegen auf dem Laptop"}],
             "knoten": []}
    return {"stand_soll": time.strftime("%Y-%m-%d", time.localtime(jetzt - 18 * TAG)), "fehler": [], "geprueft": jetzt - 1800, "alter_s": 1800, "intervall_s": 1800,
            "laeuft": False, "pruefung": True, "summe": z, "geraete": geraete, "karte": karte}, abweichungen


# ------------------------------------------------------------------ Meldungen für meine Geräte

def fluss(jetzt):
    def tm(tage):
        return time.strftime("%d.%m.", time.localtime(jetzt - tage * TAG))

    def einzeln(quelle, titel, tage, kennung, ziele, urteil, text, bewertet=False):
        return {"art": "einzeln", "quelle": quelle, "titel": titel, "zeit": tm(tage), "kennung": kennung, "zahl": 1, "ziele": ziele, "urteil": urteil, "bewertet": bewertet, "text": text}

    def buendel(zahl, von, bis):
        return {"art": "buendel", "quelle": "kev", "titel": "%d weitere Einträge" % zahl, "zeit": "%s–%s" % (tm(von), tm(bis)), "zahl": zahl, "ziele": [], "urteil": "grau",
                "bewertet": False, "text": "Keiner davon betrifft Software in deinem Netz."}

    def bsi(titel, zahl, ziele, urteil, text):
        return {"art": "einzeln", "quelle": "bsi", "titel": titel, "zeit": "30 Tage", "kennung": "%d Meldungen" % zahl, "zahl": zahl, "ziele": ziele, "urteil": urteil,
                "bewertet": False, "text": text}

    ereignisse = [
        buendel(9, 34, 26), einzeln("kev", "Beispiel GmbH · Webserver", 26, "CVE-2099-30001 (CISA KEV)", ["nas"], "crit", "Nicht betroffen! Von dir bewertet.", True),
        buendel(11, 26, 19),
        einzeln("kev", "Beispiel Software · Sprachmodell-Server", 19, "CVE-2099-30002 (CISA KEV)", ["spark"], "ok",
                "Bei dir läuft Sprachmodell-Server 1.4.2; der Wächter findet dafür keine offene ausgenutzte Lücke."),
        buendel(21, 19, 12),
        einzeln("kev", "Beispiel Foundation · Kernel", 6, "CVE-2099-10001 (CISA KEV)", ["nas"], "crit", "Bei dir läuft Kernel 6.1.20; die Lücke ist dort noch offen (behoben ab 6.1.30)."),
        buendel(7, 5, 1),
        bsi("Webserver (BSI/CERT-Bund)", 14, ["nas"], "hint",
            "Betroffen: Webserver 1.22.1. Die Meldungen sind allgemein gehalten; geprüft wurde, welche der genannten CVE für die installierte Version noch offen sind."),
        bsi("Datenbank (BSI/CERT-Bund)", 4, ["dbserver"], "hint", "Betroffen: Datenbank 11.4.2. Zwei der vier Meldungen betreffen die installierte Version."),
        bsi("Druckserver (BSI/CERT-Bund)", 7, ["netz"], "ok", "Die Meldungen betreffen die installierten Versionen nicht."),
        bsi("Fernzugriff (BSI/CERT-Bund)", 4, ["gateway", "spark", "nas"], "hint", "Der Dienst wird nur über Schlüssel angeboten. Von dir bewertet."),
    ]
    return {"aus": False, "stand": jetzt - 3600, "von": time.strftime("%Y-%m-%d", time.localtime(jetzt - 35 * TAG)), "bis": time.strftime("%Y-%m-%d", time.localtime(jetzt)),
            "komponenten": 24, "gesehen": 96, "fremd": 41, "passend": 55, "offen": 6,
            "geraete": [{"id": "nas", "name": "NAS", "komp": 12, "namen": [["Webserver", "1.22.1"], ["Dateimanager", "26.1"], ["Grafana", "11.4.0"], ["Prometheus", "2.55.1"]]},
                        {"id": "spark", "name": "Spark", "komp": 6, "namen": [["Sprachmodell-Server", "1.4.2"], ["Chat-Oberfläche", "0.6.3"]]},
                        {"id": "dbserver", "name": "Datenbank-Server", "komp": 3, "namen": [["Datenbank", "11.4.2"]]},
                        {"id": "gateway", "name": "VPN-Gateway", "komp": 2, "namen": [["Fernzugriff", "1.9"]]},
                        {"id": "netz", "name": "Netzgeräte", "komp": 1, "namen": [["Druckserver", "3.0"]]}],
            "ereignisse": ereignisse}


# ------------------------------------------------------------------ Gesamtbild

def kachel(kid, label, beschreibung, icon, stufe, gesamt, probleme, balken, kennwerte):
    return {"id": kid, "label": label, "desc": beschreibung, "icon": icon, "stufe": stufe, "total": gesamt, "auffaellig": len(probleme), "probleme": probleme,
            "bars": balken, "stats": kennwerte}


def balken(key, label, wert, sev="ok", einheit="%", basis=None, schwankung=3.0):
    b = wert if basis is None else basis
    return {"key": key, "label": label, "value": wert, "unit": einheit, "sev": sev, "series": reihe(48, b, schwankung, glatt=0.6)}


def tatsache(fid, name, gruppe, host, floor, detail, since, final=None):
    return {"id": fid, "name": name, "group": gruppe, "host": host, "floor": floor, "final": final or floor, "detail": detail, "since": since, "snoozed_until": None}


def karte_(fakt, ctx="", raised=False):
    d = dict(fakt)
    d.update({"ctx": ctx, "raised": raised, "gelassen": None})
    return d


def view(jetzt, ops, befunde_offen, exposure_, abweichungen, geraete):
    t = lambda s: jetzt - s  # noqa: E731
    f_backup = tatsache("ops:q-backup", "Sicherungen", "SQL Server", "dbserver", "warn", "fehlt oder zu alt: beispiel_db", t(3 * TAG))
    f_up1 = tatsache("sec:inv-spark:pending", "Spark: 14 ausstehende Updates (9 Sicherheit)", "Sicherheit", "Sicherheit", "warn",
                     "Gutachten: betrifft den Betrieb. Wichtig: openssl, libcurl. Auf hold (apt überspringt sie): 2 Pakete.", t(2 * TAG))
    f_up2 = tatsache("sec:inv-jetson:pending", "Jetson: 9 ausstehende Updates (8 Sicherheit)", "Sicherheit", "Sicherheit", "warn", "Gutachten: betrifft den Betrieb.", t(2 * TAG))
    f_kern = tatsache("sec:nas-kernel:kernel", "NAS-Kernel 6.1.20: 12 Kernel-Lücken offen (1 davon ausgenutzt; u. a. CVE-2099-10001)", "Sicherheit", "Sicherheit", "warn",
                      "Für CVE-2099-10001 liegen laut CISA bereits Angriffe vor. Fix im Kernel ab 6.1.64.", t(2 * TAG))
    f_hw = tatsache("hw:jetson:disk-timeouts", "Kernel-Meldungen (14 Tage)", "Hardware", "jetson", "warn", "2 Timeouts des Festplattentreibers, zuletzt vor 3 Std.", t(3 * 3600))
    f_disk = tatsache("kpi:nas.disk", "NAS Datenplatte", "Kennzahlen", "nas", "hint", "81 % belegt, wächst um etwa 1 % pro Tag (voll in rund 19 Tagen)", t(5 * 3600))
    f_port = tatsache("net:port:192.168.10.62:8123", "NAS: neuer offener Port 8123 (Smart-Home-Zentrale)", "Netzwerk", "Netzwerk", "hint", "Port 8123 war bei der Basislinie nicht offen", t(9 * 3600))
    f_dev1 = tatsache("net:dev:02:00:5E:10:00:39", "Unbekanntes Geraet im Netz: Neues-Geraet", "Netzwerk", "Netzwerk", "hint",
                      "192.168.10.57 · MAC 02:00:5E:10:00:39 · erstmals vor 2 Tg.", t(2 * TAG))
    f_dev2 = tatsache("net:dev:02:00:5E:10:00:58", "Unbekanntes Geraet im Netz: Unbekanntes-Tablet", "Netzwerk", "Netzwerk", "hint",
                      "192.168.10.88 · MAC 02:00:5E:10:00:58 · private MAC (typisch Handy/Tablet) · erstmals vor 4 Std.", t(4 * 3600))
    f_wid1 = tatsache("sec:wid:webserver", "BSI/CERT-Bund · Webserver: 4 Meldung(en) betreffen den Webserver (auf dem NAS)", "Sicherheit", "Sicherheit", "hint",
                      "Betroffen: Webserver 1.22.1. Die Meldungen sind allgemein gehalten.", t(6 * TAG))
    f_wid2 = tatsache("sec:wid:db", "BSI/CERT-Bund · Datenbank: 2 Meldung(en) betreffen die Datenbank", "Sicherheit", "Sicherheit", "hint", "Betroffen: Datenbank 11.4.2.", t(9 * TAG))
    f_osv = tatsache("sec:osv:laufzeit", "Container-Laufzeit 27.0: 1 bekannte Lücken (1 medium)", "Sicherheit", "Sicherheit", "hint", "Eine Lücke mittleren Grades, kein Fix bekannt.", t(12 * TAG))
    f_gate = tatsache("sec:inv-gateway:pending", "Gateway: 2 ausstehende Updates (0 Sicherheit)", "Sicherheit", "Sicherheit", "hint", "Keine Sicherheitsupdates darunter.", t(4 * TAG))
    f_ap = tatsache("net:wifi:buero", "Büro-WLAN: 5 GHz-Funk zu 78 % ausgelastet", "Netzwerk", "Netzwerk", "hint", "online · 8 Geräte · 39 Tg. Laufzeit", t(600))
    f_port2 = tatsache("net:port-weg:192.168.10.62:8081", "NAS: Port 8081 nicht mehr offen (Wiki)", "Netzwerk", "Netzwerk", "hint", "war seit der Basislinie offen", t(26 * 3600))
    f_lue = tatsache("luecken:backup-offsite", "Datensicherung außer Haus", "Lücken", "nas", "hint", "nicht eingerichtet", t(20 * TAG))
    facts = [f_kern, f_up1, f_up2, f_backup, f_hw, f_disk, f_port, f_dev1, f_dev2, f_wid1, f_wid2, f_osv, f_gate, f_ap, f_port2, f_lue]
    hints = [{"id": f["id"], "name": f["name"], "detail": f["detail"], "since": f["since"]} for f in facts if f["final"] == "hint"]

    attention = [
        {"key": "k:ops:q-backup", "titel": "Datenbank: Sicherung fehlt",
         "warum": "Die nächtliche Sicherung von beispiel_db ist seit 3 Tagen nicht erfolgreich. Bei einem Ausfall droht Datenverlust.",
         "handlung": "Prüfen, ob der Dienst läuft und das Sicherungsziel erreichbar ist.", "prioritaet": 9, "fact_ids": [f_backup["id"]], "source": "ki",
         "facts": [karte_(f_backup)], "stufe": "warn", "first_seen": f_backup["since"], "pinned": False, "snoozed_until": None, "raised": [], "icon": "alert", "hosts": ["Datenbank-Server"]},
        {"key": "k:sec:kernel", "titel": "NAS-Kernel: eine Lücke wird bereits ausgenutzt",
         "warum": "Der Kernel des NAS hat 12 offene Lücken, für eine liegen laut CISA bereits Angriffe vor. Ein Fix ab Version 6.1.64 ist verfügbar.",
         "handlung": "Den Kernel auf mindestens 6.1.64 aktualisieren und das NAS neu starten.", "prioritaet": 8, "fact_ids": [f_kern["id"]], "source": "ki",
         "facts": [karte_(f_kern, "Wächter-Gutachten: ja; Empfehlung update; Dringlichkeit 4/5")], "stufe": "warn", "first_seen": f_kern["since"], "pinned": False,
         "snoozed_until": None, "raised": [], "icon": "shield", "hosts": ["NAS"]},
        {"key": "k:sec:updates", "titel": "Ausstehende Updates",
         "warum": "Auf Spark (14) und Jetson (9) warten Updates, davon 17 für die Sicherheit. Beim Spark sind zwei Pakete auf hold gesetzt und werden nicht aktualisiert.",
         "handlung": "Hold-Markierungen prüfen, Updates einspielen und die Rechner neu starten.", "prioritaet": 7, "fact_ids": [f_up1["id"], f_up2["id"], f_gate["id"]], "source": "ki",
         "facts": [karte_(f_up1, "Wächter-Gutachten: ja; Empfehlung update; Dringlichkeit 3/5"), karte_(f_up2, "Wächter-Gutachten: ja; Dringlichkeit 2/5"), karte_(f_gate)],
         "stufe": "warn", "first_seen": f_up1["since"], "pinned": False, "snoozed_until": None, "raised": [], "icon": "shield", "hosts": ["Spark", "Jetson", "VPN-Gateway"]},
        {"key": "k:hw:jetson", "titel": "Jetson: Festplattentreiber meldet Timeouts",
         "warum": "Im Kernel-Log des Jetson stehen 2 Timeouts des Festplattentreibers. Beides liegt im Warnbereich, ein akuter Ausfall ist es nicht.",
         "handlung": "Kabel und Anschluss prüfen und beobachten, ob die Timeouts wiederkehren.", "prioritaet": 6, "fact_ids": [f_hw["id"]], "source": "ki",
         "facts": [karte_(f_hw)], "stufe": "warn", "first_seen": f_hw["since"], "pinned": False, "snoozed_until": None, "raised": [], "icon": "chip", "hosts": ["Jetson"]},
    ]
    zurueckgestellt = [{"key": "k:net:port8123", "titel": "NAS: neuer offener Port 8123", "warum": "Die Smart-Home-Zentrale ist neu im Netz erreichbar und verlangt eine Anmeldung.",
                        "handlung": "Soll-Liste ergänzen, wenn der Dienst bleiben soll.", "prioritaet": 3, "fact_ids": [f_port["id"]], "source": "ki", "facts": [karte_(f_port)],
                        "stufe": "hint", "first_seen": f_port["since"], "pinned": False, "snoozed_until": jetzt + 2 * TAG, "raised": [], "icon": "alert", "hosts": ["NAS"]}]

    kacheln = [
        kachel("nas", "NAS", "Dateien, Container, Überwachung", "server", "warn", 42, [{"name": "Datensicherung außer Haus", "sev": "warn", "detail": "nicht eingerichtet"}],
               [balken("nas.cpu", "Prozessor", 24.0, basis=24, schwankung=9), balken("nas.mem", "Arbeitsspeicher", 58.0, basis=58, schwankung=3)],
               [{"label": "Prüfungen", "value": "42"}, {"label": "Auffällig", "value": "1", "sev": "warn"}, {"label": "Container", "value": "28"}, {"label": "Laufzeit", "value": "23 Tg."}]),
        kachel("spark", "Spark", "KI-Rechner", "cpu", "warn", 38, [{"name": "Updates ausstehend", "sev": "warn", "detail": "14 Updates, davon 9 für die Sicherheit"}],
               [balken("spark.cpu", "Prozessor", 6.0, basis=6, schwankung=4), balken("spark.mem", "Arbeitsspeicher", 41.0, basis=41, schwankung=2),
                balken("spark.temp", "Temperatur", 52.0, einheit="°C", basis=52, schwankung=3), balken("spark.disk", "Speicher", 17.0, basis=17, schwankung=0.4)],
               [{"label": "Prüfungen", "value": "38"}, {"label": "Auffällig", "value": "1", "sev": "warn"}, {"label": "Laufzeit", "value": "11 Tg."}]),
        kachel("jetson", "Jetson", "KI-Rechner", "chip", "warn", 15, [{"name": "Kernel-Meldungen (14 Tage)", "sev": "warn", "detail": "2 Timeouts des Festplattentreibers, zuletzt vor 3 Std."}],
               [balken("jetson.cpu", "Prozessor", 1.0, basis=1, schwankung=1), balken("jetson.mem", "Arbeitsspeicher", 14.0, basis=14, schwankung=1),
                balken("jetson.temp", "Temperatur", 49.0, einheit="°C", basis=49, schwankung=1.5), balken("jetson.disk", "Speicher", 6.0, basis=6, schwankung=0.3)],
               [{"label": "Prüfungen", "value": "15"}, {"label": "Auffällig", "value": "1", "sev": "warn"}, {"label": "Container", "value": "5"}, {"label": "Laufzeit", "value": "3 Tg."}]),
        kachel("dbserver", "Datenbank-Server", "Datenbanken und Sicherungen", "server", "warn", 22, [{"name": "Sicherungen", "sev": "warn", "detail": "fehlt oder zu alt: beispiel_db"}],
               [balken("dbserver.cpu", "Prozessor", 2.0, basis=2, schwankung=2), balken("dbserver.mem", "Arbeitsspeicher", 66.0, basis=66, schwankung=1.5),
                balken("dbserver.datadisk", "Datenplatte", 47.0, basis=46, schwankung=0.5)],
               [{"label": "Prüfungen", "value": "22"}, {"label": "Auffällig", "value": "1", "sev": "warn"}, {"label": "Laufzeit", "value": "6 Tg."}]),
        kachel("vm", "VM", "VM auf dem NAS", "box", "ok", 4, [], [], [{"label": "Prüfungen", "value": "4"}, {"label": "Auffällig", "value": "0", "sev": "ok"}]),
    ]
    summe = exposure_["summe"]
    zeiten_ki = [t(600 * i + 420) for i in range(24)]
    ki_recent = [{"ts": z, "ok": i != 9, "ms": 9000 + (i * 977) % 6500, "ptok": 9400 + (i * 331) % 1500, "ctok": 980 + (i * 113) % 400,
                  "trigger": ("aenderung" if i in (2, 5, 11, 14, 19) else ("rueckmeldung" if i in (7, 16) else "takt"))} for i, z in enumerate(zeiten_ki)]
    alive = [g for g in geraete if g["alive"]]
    unbekannt = [g for g in geraete if not g["known"]]
    watch = [{"id": "w:tcp:192.168.10.62:%d" % p_, "name": "NAS: Port %d (%s)" % (p_, n_), "final": "ok", "detail": "Port %d offen" % p_}
             for p_, n_ in [(7070, "Dashboard"), (443, "HTTPS"), (445, "SMB"), (3300, "Grafana"), (7073, "Lagebild"), (9090, "Prometheus"), (8080, "Dateimanager")]]
    watch += [{"id": "w:tcp:192.168.10.%d:22" % n_, "name": "%s: Port 22 (SSH)" % nm, "final": "ok", "detail": "Port 22 offen"} for n_, nm in [(178, "Spark"), (200, "Jetson"), (155, "VPN-Gateway"), (166, "VM"), (176, "dbserver")]]
    watch += [{"id": "w:tcp:192.168.10.1:443", "name": "Router: Port 443 (HTTPS)", "final": "ok", "detail": "Port 443 offen"},
              {"id": "w:tcp:192.168.10.24:80", "name": "Switch: Port 80 (HTTP)", "final": "ok", "detail": "Port 80 offen"},
              {"id": "w:tcp:192.168.10.25:443", "name": "Access Point 1: Port 443 (HTTPS)", "final": "ok", "detail": "Port 443 offen"},
              {"id": "w:tcp:192.168.10.26:443", "name": "Access Point 2: Port 443 (HTTPS)", "final": "ok", "detail": "Port 443 offen"}]
    noten = [
        {"id": 1, "subject": "host:nas", "label": "Rechner NAS", "text": "Die Datenplatte des NAS füllt sich um etwa 1 % pro Tag. Bei diesem Trend ist in rund 19 Tagen ein Eingriff nötig (Löschen oder Erweitern).",
         "source": "ki", "status": "vorschlag", "reason": "Dauerhafter Trend", "ts": t(5 * 3600)},
        {"id": 2, "subject": "host:jetson", "label": "Rechner Jetson", "text": "Die Timeouts des Festplattentreibers am Jetson sind bekannt und bisher folgenlos geblieben.", "source": "ki", "status": "aktiv", "reason": "Wiederkehrende Meldung",
         "ts": t(2 * TAG)},
        {"id": 3, "subject": "host:spark", "label": "Rechner Spark", "text": "Zwei Pakete des Spark sind absichtlich auf hold gesetzt (Treiberstand); sie gehören nicht zu den Sicherheitsupdates, die offen sind.", "source": "user", "status": "aktiv",
         "reason": "Vom Betreiber eingetragen", "ts": t(4 * TAG)},
        {"id": 4, "subject": "net:laptop", "label": "Gerät Laptop", "text": "Der Laptop ist nur tagsüber im Netz; Abwesenheit ist normal.", "source": "ki", "status": "aktiv", "reason": "Muster der letzten Wochen", "ts": t(8 * TAG)},
        {"id": 5, "subject": "net:wlan", "label": "Büro-WLAN", "text": "Die 5 GHz-Funkzelle im Büro ist zu Stoßzeiten ausgelastet; kurze Spitzen sind unkritisch.", "source": "ki", "status": "aktiv", "reason": "Wiederkehrend",
         "ts": t(6 * TAG)},
    ]
    return {
        "ts": jetzt,
        "lage": {"stufe": "warn", "titel": "Updates ausstehend, Sicherung überfällig",
                 "text": "Auf zwei Rechnern warten Sicherheitsupdates, und die nächtliche Sicherung der Datenbank ist seit drei Tagen nicht gelaufen. Ein Fehler im Kernel des NAS wird bereits ausgenutzt, ein Fix liegt bereit.",
                 "source": "ki"},
        "judge": {"ok": True, "age_s": 420, "stale": False, "model": "beispiel/Sprachmodell-8B", "latency_ms": 11800, "error": None, "interval_s": 600, "stale_s": 1800,
                  "next_in_s": 180, "contradiction": False, "problems": "", "tokens": [9800, 1100], "last_try_ago_s": 420},
        "counts": {"ok": 214, "hint": len(hints), "warn": 5, "crit": 0}, "snoozed_count": 1, "total": 214 + len(hints) + 5 + 1, "ok_pct": 92,
        "attention": attention, "snoozed": zurueckgestellt, "hints": hints, "tiles": kacheln,
        "internet": {"dl": 148.3, "ul": 26.9, "ping": 4.1, "ts": t(3000), "n": 96, "first_ts": t(10 * TAG), "sev": "ok", "fresh_sev": "ok",
                     "series_dl": reihe(96, 150, 3, einbrueche=((36, 68.0), (68, 61.0), (79, 12.0))), "series_ul": reihe(96, 27, 0.6, einbrueche=((36, 14.0), (79, 6.0))),
                     "avg_dl": 147.2, "avg_ul": 26.6},
        "net": {"stufe": "hint", "alive": len(alive), "known": len(alive) - len(unbekannt), "unknown": len(unbekannt), "ports_hosts": 9, "scan_age_s": 75,
                "problems": [{"name": f_dev1["name"], "sev": "hint", "detail": f_dev1["detail"]}, {"name": f_dev2["name"], "sev": "hint", "detail": f_dev2["detail"]},
                             {"name": f_port["name"], "sev": "hint", "detail": f_port["detail"]}]},
        "suggestions": [], "candidates": [],
        "devices": {"summary": {"devices_total": len(geraete), "alive": len(alive), "unknown": len(unbekannt), "scan_age_s": 75, "fritz_ok": True, "ports_known_hosts": 9},
                    "unknown": [einfach(g) for g in unbekannt], "alive": [einfach(g) for g in alive]},
        "changes": [
            {"ts": t(600), "name": "Büro-WLAN", "von": "ok", "nach": "warn", "detail": "online · 8 Geräte · 5 GHz-Funk zu 78 % ausgelastet"},
            {"ts": t(2400), "name": "Büro-WLAN", "von": "warn", "nach": "ok", "detail": "online · 8 Geräte"},
            {"ts": t(3 * 3600), "name": "Kernel-Meldungen (14 Tage)", "von": "ok", "nach": "warn", "detail": "2 Timeouts des Festplattentreibers, zuletzt vor 3 Std."},
            {"ts": t(4 * 3600), "name": f_dev2["name"], "von": "neu", "nach": "hint", "detail": "192.168.10.88 · private MAC (typisch Handy/Tablet)"},
            {"ts": t(9 * 3600), "name": f_port["name"], "von": "neu", "nach": "hint", "detail": "Port 8123 war bei der Basislinie nicht offen"},
            {"ts": t(26 * 3600), "name": f_port2["name"], "von": "ok", "nach": "hint", "detail": "war seit der Basislinie offen"},
            {"ts": t(1 * TAG + 600), "name": "Sicherungen", "von": "ok", "nach": "warn", "detail": "fehlt oder zu alt: beispiel_db"},
            {"ts": t(2 * TAG), "name": "Unbekanntes Geraet im Netz: Neues-Geraet", "von": "neu", "nach": "hint", "detail": "192.168.10.57 · erstmals vor 2 Tg."},
        ],
        "facts": facts, "advice": ["Die Sicherung der Datenbank hat Vorrang: Ohne aktuelle Sicherung ist ein Ausfall nicht umkehrbar."],
        "ki": {"recent": ki_recent, "cards_ki": 4, "cards_rules": 0, "raises": 1, "gelassen": 8, "dampened": 0},
        "focus": {"host:dbserver": "Die fehlende Sicherung ist der dringendste Punkt.", "host:spark": "Zwei Updates-Pakete sind absichtlich gehalten."},
        "layout": {"v": 1, "cols": {"main": ["ki", "ops", "more", "changes"], "mid": ["host:nas", "host:jetson", "host:vm"], "side": ["host:spark", "net"],
                                    "extra": ["karte", "internet", "watch"], "extra2": ["attention"]}, "hidden": [], "collapsed": ["changes"], "flat": None},
        "ops": ops, "ui": {"titel": "Lagebild (Demo)", "untertitel": "Beispielnetz mit erfundenen Daten", "betreiber": "Beispielnutzer"},
        "widgets": ["host:nas", "host:spark", "host:jetson", "host:dbserver", "host:vm", "internet", "net"], "watch": watch, "started": t(6 * TAG),
        "memory": {"notes": noten, "rules": [{"id": 1, "text": "Abwesenheit des Laptops nie als Störung werten.", "detail": "Der Laptop ist nur tagsüber im Netz.", "ts": t(10 * TAG), "source": "user"}],
                   "candidates": [{"id": "cand:tcp:192.168.10.62:8123", "title": "NAS: Port 8123 (Smart-Home-Zentrale)", "evidence": "Port seit 9 Std. offen, nicht in der Basislinie", "ki": None, "type": "port"}]},
        "bericht": {"busy": False, "last": {"id": 19, "ts": t(14 * 3600), "kind": "tag", "titel": "Updates offen, Sicherung fehlt seit Tagen",
                                            "zusammenfassung": "Der Tag war technisch stabil. Offen bleiben Sicherheitsupdates auf zwei Rechnern und die fehlende Datenbank-Sicherung. Zwei neue Geräte sind im Netz aufgetaucht.",
                                            "vorfaelle": 2, "auffaellig": 3, "empfehlungen": 3, "age_s": 14 * 3600}},
        "angriff": {"summe": summe, "geprueft": jetzt - 1800, "alter_s": 1800, "stand_soll": exposure_["stand_soll"], "abweichungen": abweichungen,
                    "heimat": exposure_["karte"]["heimat"], "gegenstellen": exposure_["karte"]["gegenstellen"]},
        "guard_takt": {"intervall_s": 3600, "naechster_in_s": 900, "laeuft": False, "letzter_vor_s": 2700, "live": True},
        "welt": {"an": True}, "fluss": {"an": True},
    }


# ------------------------------------------------------------------ übrige Schnittstellen

def guard_antwort(jetzt, offen, bestaetigt):
    alle = []
    for b in offen + bestaetigt:
        d = dict(b)
        alle.append(d)
    quellen = [{"name": n, "ok": jetzt - s, "fehler": None} for n, s in [("BSI WID", 3600), ("CISA KEV", 3300), ("CVE-Liste", 3500), ("EPSS", 3600), ("GitHub-Advisories", 7200),
                                                                         ("OSV", 3600), ("Ubuntu-Sicherheit", 3900), ("endoflife.date", 14400)]]
    produkte = [{"name": n, "gemerkt": g, "betroffen": [], "unklar": [{"wo": w, "ver": v, "n": 1}] if w else [], "nicht_betroffen": [], "hinweis": ""} for n, g, w, v in
                [("Grafana", 12, "Grafana", "11.4.0"), ("Prometheus", 7, "Prometheus", "2.55.1"), ("nginx", 9, "NAS: Webserver", "1.22.1"), ("Samba", 3, "NAS", "4.17"),
                 ("OpenSSH", 5, "Hosts", "9.6"), ("Docker", 4, "NAS", "27.0"), ("Python", 8, "", ""), ("Ubuntu", 11, "", ""), ("Debian", 6, "", ""), ("OpenSSL", 10, "", "")]]
    return {"ts": jetzt, "lauf": {"ts": jetzt - 2700, "dauer_s": 95.2, "fehler": None, "notes": [], "llm": {"calls": 4, "ms": 41000, "fehler": None, "bewertet": 3, "probleme": []},
                                  "behoben": 0, "fehler_quellen": {}},
            "laeuft": False, "zaehler": {"crit": 0, "warn": sum(1 for b in offen if b["floor"] == "warn"), "hint": sum(1 for b in offen if b["floor"] == "hint"), "ack": len(bestaetigt)},
            "befunde": alle, "komponenten": komponenten(jetzt), "quellen": quellen,
            "inventar": [{"host": h, "alter_s": 1800 + 120 * i, "live": {"ok": True, "fehler": None, "zeilen": 2100 + 310 * i}} for i, h in enumerate(["NAS", "Spark", "Jetson", "VPN-Gateway"])],
            "kev_stand": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(jetzt - 6 * 3600)), "melder": {"aktiv": False, "fehler": None},
            "takt": {"intervall_s": 3600, "naechster_in_s": 900, "laeuft": False, "letzter_vor_s": 2700, "live": True}, "live_inventar": True,
            "wid": {"ts": jetzt - 2700, "geprueft": 58, "betroffen": 11, "produkte": produkte, "eigene": ["Linux-Kernel", "Docker", "OpenSSH", "NVIDIA", "Grafana"]},
            "wartung": {"auftraege": [], "agenten": {h: {"ok": True, "fehler": None} for h in ("spark", "jetson", "nas", "gateway")},
                        "stufe": "Pruefen und planen (es wird nichts veraendert)"}}


def weltlage(jetzt):
    d = json.loads((HIER / "daten" / "weltlage.json").read_text(encoding="utf-8"))
    d["stand"], d["alter_s"] = jetzt - 1500, 1500
    return d


def wirkung(jetzt):
    tage = []
    for i in range(14):
        tag = time.strftime("%Y-%m-%d", time.localtime(jetzt - (13 - i) * TAG))
        u = 150 + (i * 37) % 60
        tage.append({"day": tag, "urteile": u, "urteile_ok": u - 2 - i % 3, "fehler": 2 + i % 3, "beanstandet": 100 + (i * 13) % 40, "paare": u - 5, "gleicher_titel": 120 + (i * 7) % 30,
                     "titel_verschieden": 30 + (i * 5) % 20, "wiederverwendet": 480 + (i * 29) % 160, "anhebungen": 6 + (i * 5) % 20, "gelassen": 700 + (i * 41) % 260, "vorschlaege": 20 + i % 9,
                     "regelkommentare": 0, "notizvorschlaege": i % 3, "latenz_ms": 14000 + (i * 811) % 9000, "entscheidungen": {}, "fragen": 1 if i % 6 == 0 else 0,
                     "fragen_ok": 1 if i % 6 == 0 else 0, "berichte": 1, "berichte_ok": 1, "wechsel": 90 + (i * 17) % 70, "notizen_aktiv": 4 + i // 4, "regeln_aktiv": 1})
    return {"ts": jetzt, "kpi": {"tage": 14, "urteile": sum(x["urteile"] for x in tage), "fehlerquote_pct": 2, "stabilitaet_pct": 72, "beanstandet_pct": 64, "wiederverwendet": 7800,
                                 "anhebungen": sum(x["anhebungen"] for x in tage), "gelassen": 11400, "vorschlaege_ki": 310, "angenommen": 5, "verworfen": 7, "annahme_pct": 42,
                                 "entscheidungen": {"note_add": 2, "note_accept": 5, "pin": 1, "cand_accept": 2, "cand_dismiss": 4, "watch_remove": 0, "note_reject": 3, "rule_accept": 1},
                                 "regeln_angenommen": 1, "regeln_abgelehnt": 0, "notizen_neu": 6, "fragen": 3, "fragen_ok": 3, "berichte": 14, "latenz_ms": 17800, "wechsel": 1300},
            "tage_liste": tage,
            "fazit": ["Datenbasis: 14 Tage, %d Urteile." % sum(x["urteile"] for x in tage), "Gleichbleibende Lage: bei 72 % der aufeinanderfolgenden Urteile blieb der Titel gleich.",
                      "Das Modell hat 110 Mal über die Regeln hinaus angehoben, 11400 Mal bewusst gelassen.", "Beobachtungs-Vorschläge: 5 angenommen, 7 verworfen (42 % Annahme).",
                      "Gelernte Regeln: 1 angenommen, 0 abgelehnt.", "Gedächtnis: 5 aktive Notizen, 1 aktive Regel.", "Fragen: 3 gestellt, 3 beantwortet.",
                      "Ausfälle des Modells: 2 % der Urteile schlugen fehl; die Anzeige fällt dann auf die Regeln zurück."]}


def urteile(jetzt):
    out = []
    for i in range(30):
        out.append({"id": 3000 - i, "ts": jetzt - 600 * i - 420, "ok": 0 if i == 9 else 1, "trigger": ("aenderung" if i in (2, 5, 11, 14, 19, 24) else ("rueckmeldung" if i in (7, 16) else "takt")),
                    "model": "beispiel/Sprachmodell-8B", "latency_ms": 9000 + (i * 977) % 6500, "prompt_tokens": 9400 + (i * 331) % 1500, "completion_tokens": 980 + (i * 113) % 400,
                    "error": "URLError: timed out" if i == 9 else None, "problems": 0, "reused": 0 if i % 4 else 1})
    return out


def letztes_urteil(jetzt, v):
    karten = [{"fact_ids": a["fact_ids"], "titel": a["titel"], "stufe": a["stufe"], "warum": a["warum"], "handlung": a["handlung"], "prioritaet": a["prioritaet"]} for a in v["attention"]]
    return {"id": 3000, "ts": jetzt - 420, "ok": 1, "trigger": "takt", "model": "beispiel/Sprachmodell-8B", "latency_ms": 11800, "prompt_tokens": 9800, "completion_tokens": 1100, "error": "",
            "output": {"lage": {"stufe": v["lage"]["stufe"], "titel": v["lage"]["titel"], "text": v["lage"]["text"]}, "karten": karten, "anhebungen": [], "vorschlaege": [],
                       "gelassen": [{"fact_id": "sec:wid:db", "grund": "Betrifft nur eine Meldung allgemeiner Art; die installierte Version ist nicht erkennbar betroffen."},
                                    {"fact_id": "net:wifi:buero", "grund": "Kurze Funkspitze, wiederholt und folgenlos."}],
                       "fokus": [{"widget": "host:dbserver", "grund": "Die Sicherung fehlt seit drei Tagen."}, {"widget": "host:spark", "grund": "Updates mit Haltemarkierung."}],
                       "notizen": [], "regelvorschlaege": []}, "problems": 0, "reused": 0, "sig": "beispiel"}


def berichte(jetzt):
    return [{"id": 19 - i, "ts": jetzt - (14 + 24 * i) * 3600, "kind": "tag", "ok": 1, "latency_ms": 42000 + 900 * i, "error": None} for i in range(7)]


def bericht(jetzt):
    return {"id": 19, "ts": jetzt - 14 * 3600, "kind": "tag", "ok": 1, "model": "beispiel/Sprachmodell-8B", "latency_ms": 42000,
            "output": {"titel": "Updates offen, Sicherung fehlt seit Tagen",
                       "zusammenfassung": "Der Tag war technisch stabil. Offen bleiben Sicherheitsupdates auf zwei Rechnern und die fehlende Datenbank-Sicherung. Zwei neue Geräte sind im Netz aufgetaucht.",
                       "vorfaelle": [{"titel": "Büro-WLAN kurz überlastet", "ursache": "Die 5 GHz-Funkzelle war zu 78 % ausgelastet", "dauer": "etwa 25 Minuten", "status": "behoben"},
                                     {"titel": "Datenbank-Sicherung fehlgeschlagen", "ursache": "Das Sicherungsziel war nicht erreichbar", "dauer": "seit 3 Tagen", "status": "offen"}],
                       "auffaellig": ["Der Kernel des NAS hat eine Lücke, die bereits ausgenutzt wird.", "Zwei neue Geräte im Netz: Neues-Geraet und Unbekanntes-Tablet.",
                                      "Die Datenplatte des NAS ist zu 81 % belegt und wächst."],
                       "empfehlungen": ["Die Datenbank-Sicherung zuerst reparieren und einmal von Hand auslösen.", "Den Kernel des NAS auf mindestens 6.1.64 aktualisieren.",
                                        "Neue Geräte prüfen und in der Geräteliste bestätigen oder entfernen."], "eingabe": {"vorfaelle": 2, "lagen": 96}}, "error": None}


def netz_antwort(jetzt, geraete, exposure_):
    return {"now": jetzt, "devices": geraete, "open_ports": 31, "new_ports": 1, "baseline_hosts": 9, "scan": {"ts": jetzt - 75, "ports_ts": jetzt - 900, "hosts": 18},
            "fritz": {"ok": True, "entries": len(geraete)}, "exposure": {k: v for k, v in exposure_.items()}}


def erzeuge(jetzt):
    ZUFALL.seed(42)
    ops = ops_aus_dashboard(jetzt) or ops_eigene(jetzt)
    kurz = ops_kurz(ops)
    geraete = geraete_mit_zeit(jetzt)
    offen, bestaetigt = befunde(jetzt)
    expo, abw = exposure(jetzt)
    v = view(jetzt, kurz, offen, expo, abw, geraete)
    return {"/api/view": v, "/api/ops": ops, "/api/network": netz_antwort(jetzt, geraete, expo), "/api/exposure": expo, "/api/guard": guard_antwort(jetzt, offen, bestaetigt),
            "/api/fluss": fluss(jetzt), "/api/weltlage": weltlage(jetzt), "/api/wirkung": wirkung(jetzt), "/api/berichte": berichte(jetzt), "/api/bericht": bericht(jetzt),
            "/api/judgements": urteile(jetzt), "/api/judgement/last": letztes_urteil(jetzt, v), "/api/health": {"ok": True, "ts": jetzt, "facts": len(v["facts"]), "judge_age_s": 420}}
