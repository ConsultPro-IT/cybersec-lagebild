"""Erfundene Beispieldaten für die Demo des Dashboards (siehe demo_server.py).

`erzeuge(jetzt)` liefert die JSON-Antworten, die das Dashboard sonst vom Status-Dienst, vom WLAN-Dienst und vom Speedtest bekommt:

    /status.json     Erreichbarkeit der Dienste und Kennzahlen der Rechner
    /ops.json        Betriebsübersicht (Container, Aufgaben, Hardware, Datenbank) je Rechner
    /wlan.json       Access Points, Funkzellen, Geräte im WLAN, Verkehr
    /speedtest.json  letzte Messung und Verlauf
    /services.json   die Kacheln (aus config.beispiel/services.json)

Alles hier ist AUSGEDACHT: Geräte, Adressen (192.168.10.x), Zahlen und Texte. Es stammt nichts aus einem echten Netz.
Die Zeitangaben richten sich nach `jetzt`, der Zufall ist fest (random.Random(7)): gleicher Aufruf, gleiches Bild.
"""
import json
import math
import random
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
TAG, STD = 86400.0, 3600.0


# ------------------------------------------------------------------ Hilfen

def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t))


def _naechster(jetzt, stunde, minute=0):
    """Nächster Zeitpunkt (Unix) mit dieser Uhrzeit in der Ortszeit."""
    lt = time.localtime(jetzt)
    t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, stunde, minute, 0, 0, 0, -1))
    return t if t > jetzt else t + TAG


def _letzter(jetzt, stunde, minute=0):
    return _naechster(jetzt, stunde, minute) - TAG


def _reihe(rnd, n, basis, schwankung, einbrueche=()):
    werte = [round(basis + rnd.uniform(-schwankung, schwankung), 1) for _ in range(n)]
    for i, w in einbrueche:
        werte[i] = w
    return werte


# ------------------------------------------------------------------ Einträge der Betriebsübersicht

def _eintrag(i, name, desc, kind, gruppe, status="ok", detail="", last_run=None, last_result=None, next_run=None, schedule="", since=None, **extra):
    d = {"id": i, "name": name, "desc": desc, "kind": kind, "group": gruppe, "status": status, "detail": detail,
         "last_run": last_run, "last_result": last_result, "next_run": next_run, "schedule": schedule, "since": since}
    d.update(extra)
    return d


def _container(kennung, name, desc, jetzt, tage):
    return _eintrag(kennung, name, desc, "container", "Container", since=jetzt - tage * TAG)


def _gesund(kennung, name, desc, jetzt, typ, status="ok", detail="", temp=None, wear=None, facts=(), alter=240):
    return _eintrag(kennung, name, desc, "health", "Hardware", status, detail, last_run=jetzt - alter,
                    health={"type": typ, "temp": temp, "wear": wear, "facts": [list(f) for f in facts]})


def _job(kennung, name, desc, jetzt, gruppe="Aufgaben", stunde=None, minute=0, alle_min=None, status="ok", detail="", vor=None):
    if alle_min:
        plan = f"alle {alle_min // 60} Std." if alle_min % 60 == 0 else f"alle {alle_min} Min."
        letzter, naechster = jetzt - (jetzt % (alle_min * 60)), jetzt - (jetzt % (alle_min * 60)) + alle_min * 60
    else:
        plan = f"täglich {stunde:02d}:{minute:02d}"
        letzter, naechster = _letzter(jetzt, stunde, minute) + 17, _naechster(jetzt, stunde, minute)
    if vor is not None:
        letzter = jetzt - vor
        if alle_min:
            naechster = letzter + alle_min * 60
    return _eintrag(kennung, name, desc, "job", gruppe, status, detail, last_run=letzter, next_run=naechster, schedule=plan)


def _dienst_http(kennung, name, desc, ms):
    return _eintrag(kennung, name, desc, "http", "Dienste", detail=f"{ms} ms")


def _dienst_systemd(kennung, name, desc, jetzt, tage):
    return _eintrag(kennung, name, desc, "systemd", "Dienste", since=jetzt - tage * TAG)


def _messwert(kennung, name, desc, jetzt, metrik, wert, einheit, detail, gruppe="System", status="ok"):
    return _eintrag(kennung, name, desc, "sysmetric", gruppe, status, detail, metric=metrik, value=wert, unit=einheit)


def _sql(kennung, name, desc, metrik, wert, einheit, detail, status="ok", since=None, **extra):
    return _eintrag(kennung, name, desc, "sql", "SQL Server", status, detail, since=since, metric=metrik, value=wert, unit=einheit, **extra)


# ------------------------------------------------------------------ Rechner

def _nas(jetzt):
    c = lambda k, n, d, t: _container(k, n, d, jetzt, t)   # noqa: E731
    items = [
        c("n-wiki", "Wiki", "Wissensbasis", 19), c("n-wiki-db", "Wiki-Datenbank", "", 19), c("n-wiki-backup", "Wiki-Sicherung", "Planer für die tägliche Datenbanksicherung", 19),
        c("n-prom", "Prometheus", "Metriken", 19), c("n-grafana", "Diagramme", "Dashboards für Metriken", 19), c("n-loki", "Loki", "Logs, 30 Tage", 19),
        c("n-alloy", "Alloy", "Log- und Metrikversand", 19), c("n-cadvisor", "cAdvisor", "Container-Metriken", 19), c("n-gpumon", "GPU-Monitor", "Überwachung des KI-Rechners", 12),
        c("n-wlan-ctl", "WLAN-Controller", "Access Points verwalten", 19), c("n-tresor", "Passwort-Tresor", "Passwortdatenbank im Browser", 7),
        c("n-dash", "Dashboard (nginx)", "diese Seite", 4), c("n-status", "Status-Dienst", "prüft Dienste, liefert Kennzahlen und diese Übersicht", 4),
        c("n-speedtest", "Speedtest", "misst alle 6 Stunden die Internetgeschwindigkeit", 4), c("n-wlan", "WLAN-Dienst", "liest Access Points und Geräte aus dem WLAN-Controller (nur lesend)", 4),
        c("n-proxy", "Docker-Proxy (nur lesend)", "erlaubt dieser Übersicht nur GET auf Container", 19),
    ]
    items += [
        _gesund("n-hw-md1", "RAID 5 Datenspeicher", "4 × 8 TB", jetzt, "raid", detail="4/4 Platten · sauber",
                facts=[("Zustand", "active"), ("Platten aktiv", "4 von 4"), ("Abgleich", "idle"), ("Abweichungen", "0")]),
        _gesund("n-hw-md2", "RAID 1 Cache", "2 × 1 TB NVMe", jetzt, "raid", detail="2/2 Platten · sauber",
                facts=[("Zustand", "active"), ("Platten aktiv", "2 von 2"), ("Abgleich", "idle"), ("Abweichungen", "0")]),
        _gesund("n-hw-fs", "Dateisystem pool1", "btrfs", jetzt, "fs", detail="52 % belegt · keine Fehler",
                facts=[("Belegt", "52 %"), ("Schreibfehler", "0"), ("Lesefehler", "0"), ("Prüfsummenfehler", "0"), ("Letzte Prüfung", "vor 9 Tagen")]),
    ]
    for n, (temp, std) in enumerate([(41, 21800), (44, 21790), (40, 21810), (43, 21790)], start=1):
        items.append(_gesund(f"n-hw-sd{n}", f"Festplatte {n}", "Datenspeicher (RAID 5)", jetzt, "hdd", detail=f"{temp} °C · gesund", temp=temp,
                             facts=[("SMART", "PASSED"), ("Betriebsstunden", f"{std:,}".replace(",", ".")), ("Temperatur", f"{temp} °C"), ("Neu zugewiesene Sektoren", "0"),
                                    ("Schwebende Sektoren", "0"), ("Nicht korrigierbare Fehler", "0"), ("Anlaufzyklen", "41"), ("Lesefehlerrate", "0"), ("Schreibfehler", "0")]))
    for n, (name, temp, wear) in enumerate([("NVMe-Cache 1", 58, 2), ("NVMe-Cache 2", 59, 2), ("System-SSD", 47, 3)], start=1):
        items.append(_gesund(f"n-hw-nv{n}", name, "", jetzt, "nvme", detail=f"{temp} °C · {wear} % verschlissen", temp=temp, wear=wear,
                             facts=[("SMART", "PASSED"), ("Temperatur", f"{temp} °C"), ("Verschleiß", f"{wear} %"), ("Reserve", "100 %"), ("Betriebsstunden", "9.420"),
                                    ("Geschriebene Daten", "18,4 TB"), ("Medienfehler", "0"), ("Kritische Warnungen", "0"), ("Fehlerprotokoll", "0"), ("Ausfälle durch Strom", "12")]))
    items.append(_gesund("n-hw-cpu", "Prozessor", "x86-Prozessor", jetzt, "temp", detail="66 °C", temp=66, facts=[("Package", "66 °C")]))
    items += [
        _eintrag("n-wlan-ap1", "Access Point 1", "WLAN", "health", "WLAN", detail="online · 7 Geräte", last_run=jetzt - 40,
                 health={"type": "ap", "temp": None, "wear": None, "facts": [["Zustand", "online"], ["Geräte", "7"], ["Funklast", "12 %"]]}),
        _eintrag("n-wlan-ap2", "Access Point 2", "WLAN", "health", "WLAN", detail="online · 7 Geräte", last_run=jetzt - 40,
                 health={"type": "ap", "temp": None, "wear": None, "facts": [["Zustand", "online"], ["Geräte", "7"], ["Funklast", "9 %"]]}),
        _eintrag("n-prom-targets", "Prometheus-Ziele", "KI-Rechner, Gateway und Prometheus selbst", "prom_targets", "Dienste", detail="4 von 4 Zielen up"),
        _job("n-backup", "Wiki-Datenbanksicherung", "Datenbank-Dump und Konfiguration, 14 Tage Aufbewahrung (Beispiel: liegt auf demselben Host)", jetzt, stunde=3, minute=50, detail="14 Dateien"),
        _job("n-speedtest-job", "Internet-Speedtest", "Download, Upload und Ping gegen Cloudflare", jetzt, alle_min=360, vor=2 * STD + 700, detail=""),
        _job("n-selfcheck", "Selbstprüfung Dashboard", "prüft die eigenen Dienste und meldet Abweichungen", jetzt, alle_min=5),
        _job("n-logrotate", "Protokolle aufräumen", "löscht Logs älter als 30 Tage", jetzt, stunde=4, minute=15),
        _eintrag("n-gap-backup", "Datensicherung außer Haus",
                 "Die Sicherungen liegen auf demselben Host; für Dateien und die übrige Docker-Konfiguration gibt es keine Sicherung (Beispiel für eine bekannte Lücke).",
                 "gap", "Lücken", "warn", "nicht eingerichtet"),
    ]
    return items


def _spark(jetzt, rnd):
    c = lambda k, n, d, t: _container(k, n, d, jetzt, t)   # noqa: E731
    items = [
        c("s-llm", "Sprachmodell-Server", "Modell-Server mit OpenAI-kompatibler Schnittstelle", 8), c("s-chat", "Chat-Oberfläche", "Weboberfläche für das Sprachmodell", 8),
        c("s-trace", "Tracing", "Anfragen und Kosten der Modelle", 8), c("s-trace-db", "Tracing-Datenbank", "", 8), c("s-trace-cache", "Tracing-Cache", "", 8),
        c("s-gateway", "Modell-Gateway", "einheitlicher Zugang zu den Modellen", 8), c("s-gateway-db", "Gateway-Datenbank", "", 8),
        c("s-gate", "Gate-Dienst", "Vorprüfung für die Mail-Sortierung", 8), c("s-embed", "Einbettungs-Dienst", "Texte in Vektoren umrechnen", 8),
        c("s-image", "Bild-Dienst", "Bildgenerierung auf Anfrage", 3), c("s-nodeexp", "Node-Exporter", "Messwerte des Rechners", 8),
        c("s-gpuexp", "GPU-Exporter", "Messwerte der Grafikeinheit", 8), c("s-cadv", "cAdvisor", "Container-Metriken", 8),
    ]
    items += [
        _dienst_systemd("s-agent", "Messdienst (ops-agent)", "liefert diese Übersicht", jetzt, 8), _dienst_systemd("s-ssh", "SSH-Server", "Anmeldung nur mit Schlüssel", jetzt, 8),
        _dienst_systemd("s-docker", "Docker", "Container-Laufzeit", jetzt, 8), _dienst_systemd("s-chrony", "Zeitabgleich", "chrony", jetzt, 8),
        _dienst_http("s-llm-http", "Sprachmodell antwortet", "Port 8000 /health", 2), _dienst_http("s-gate-http", "Gate-Dienst antwortet", "Port 8090 /health", 3),
        _dienst_http("s-chat-http", "Chat-Oberfläche antwortet", "Port 3000 /health", 5),
        _job("s-selfheal", "Selbstheilung Sprachmodell", "startet den Modell-Server neu, wenn /health ausbleibt", jetzt, alle_min=5),
        _job("s-update", "Modell-Aktualisierung", "prüft nachts auf neue Modellversionen", jetzt, stunde=2, minute=30),
        _job("s-cfgbackup", "Sicherung der Konfiguration", "Compose-Dateien und Einstellungen auf das NAS", jetzt, stunde=3, minute=10, detail="12 Dateien"),
        _job("s-logs", "Protokolle aufräumen", "löscht Logs älter als 14 Tage", jetzt, stunde=4, minute=45),
        _job("s-report", "Nutzungsbericht", "fasst die Anfragen der letzten Woche zusammen", jetzt, stunde=6, minute=0),
        _gesund("s-hw-ssd", "Interne SSD", "NVMe", jetzt, "nvme", detail="39 °C · 1 % verschlissen", temp=39, wear=1,
                facts=[("SMART", "PASSED"), ("Temperatur", "39 °C"), ("Verschleiß", "1 %"), ("Reserve", "100 %"), ("Betriebsstunden", "1.870"),
                       ("Geschriebene Daten", "7,2 TB"), ("Medienfehler", "0"), ("Kritische Warnungen", "0"), ("Fehlerprotokoll", "0"), ("Ausfälle durch Strom", "6")]),
        _gesund("s-hw-gpu", "GPU", "Grafikeinheit des KI-Rechners", jetzt, "gpu", detail="45 °C · 12 % Auslastung", temp=45, facts=[("Auslastung", "12 %"), ("Leistung", "38 W")]),
        _gesund("s-hw-soc", "SoC (heißeste Zone)", "", jetzt, "temp", detail="47 °C", temp=47, facts=[("Zone", "47 °C")]),
        _gesund("s-hw-ras", "Speicher- und Busfehler (RAS)", "", jetzt, "ras", detail="keine Fehler",
                facts=[("Korrigierte Fehler", "0"), ("Nicht korrigierbare Fehler", "0"), ("PCIe-Fehler", "0"), ("Speicherfehler", "0"), ("Seit", "Start")]),
        _gesund("s-hw-kern", "Kernel-Meldungen (14 Tage)", "", jetzt, "kernel", detail="keine Auffälligkeiten",
                facts=[("Treiberfehler", "0"), ("Speichermangel", "0"), ("Hardwarefehler", "0"), ("Drosselung", "0"), ("Zeitraum", "14 Tage")]),
        _eintrag("s-gw-1", "Gateway antwortet", "Port 4000 /health", "http", "KI-Gateway", detail="5 ms"),
        _eintrag("s-gw-2", "Modelle erreichbar", "alle eingetragenen Modelle antworten", "http", "KI-Gateway", detail="3 von 3"),
        _eintrag("s-gw-3", "Schlüssel gültig", "Zugangsschlüssel des Gateways", "http", "KI-Gateway", detail="läuft in 140 Tagen ab"),
    ]
    return items


def _jetson(jetzt):
    c = lambda k, n, d, t: _container(k, n, d, jetzt, t)   # noqa: E731
    items = [
        c("j-speech", "Sprachknoten", "Spracherkennung und Sprachausgabe", 5), c("j-wiki", "Wiki-Assistent", "Fragen an die Wissensbasis", 5),
        c("j-index", "Wissens-Index", "Suchindex für die Wissensbasis", 5), c("j-agent", "Messdienst", "liefert diese Übersicht", 5),
        _dienst_http("j-speech-http", "Sprachknoten antwortet", "Port 8080 /health", 6), _dienst_http("j-wiki-http", "Wiki-Assistent antwortet", "Port 8100 /health", 9),
        _dienst_systemd("j-ssh", "SSH-Server", "Anmeldung nur mit Schlüssel", jetzt, 5), _dienst_systemd("j-docker", "Docker", "Container-Laufzeit", jetzt, 5),
        _job("j-reindex", "Index neu aufbauen", "baut den Suchindex nachts neu auf", jetzt, stunde=3, minute=40, detail="2.140 Dokumente"),
        _job("j-update", "Paket-Aktualisierung prüfen", "meldet ausstehende Updates", jetzt, stunde=5, minute=20),
        _job("j-heal", "Selbstheilung Sprachknoten", "startet den Dienst neu, wenn /health ausbleibt", jetzt, alle_min=5),
        _job("j-logs", "Protokolle aufräumen", "löscht Logs älter als 14 Tage", jetzt, stunde=4, minute=30),
        _eintrag("j-fresh-index", "Aktualität des Index", "letzter Aufbau liegt nicht länger als 36 Stunden zurück", "fresh", "Daten", last_run=_letzter(jetzt, 3, 40) + 1500,
                 schedule="täglich ~03:40"),
        _gesund("j-hw-nvme", "NVMe-SSD", "", jetzt, "nvme", detail="46 °C · 0 % verschlissen", temp=46, wear=0,
                facts=[("SMART", "PASSED"), ("Temperatur", "46 °C"), ("Verschleiß", "0 %"), ("Reserve", "100 %"), ("Betriebsstunden", "1.250"),
                       ("Geschriebene Daten", "3,1 TB"), ("Medienfehler", "0"), ("Kritische Warnungen", "0"), ("Fehlerprotokoll", "0"), ("Ausfälle durch Strom", "4")]),
        _gesund("j-hw-emmc", "eMMC (System)", "", jetzt, "emmc", detail="0 % verschlissen", wear=0, facts=[("Verschleiß", "0 %"), ("Lebensdauerklasse", "A")]),
        _gesund("j-hw-soc", "SoC (Junction)", "", jetzt, "temp", detail="51 °C", temp=51, facts=[("Zone", "51 °C")]),
        _gesund("j-hw-oc", "Überstrom-Drosselung", "", jetzt, "power", detail="keine Drosselung", facts=[("Ereignisse", "0"), ("Seit", "Start"), ("Grenze", "9 A")]),
        _gesund("j-hw-kern", "Kernel-Meldungen (14 Tage)", "", jetzt, "kernel", status="warn", detail="2 Timeouts des Festplattentreibers, zuletzt vor 3 Std.",
                facts=[("Treiberfehler", "2"), ("Speichermangel", "0"), ("Hardwarefehler", "0"), ("Drosselung", "0"), ("Zeitraum", "14 Tage")]),
    ]
    return items


def _dbserver(jetzt):
    items = [
        _messwert("d-cpu", "Prozessor", "Auslastung aller Kerne seit der letzten Messung", jetzt, "dbserver.cpu", 2.4, "%", "2 % von 4 Kernen"),
        _messwert("d-mem", "Arbeitsspeicher", "belegt ohne Cache", jetzt, "dbserver.mem", 58.6, "%", "9,4 von 16 GB"),
        _messwert("d-disk-disk", "Systemplatte", "Betriebssystem", jetzt, "dbserver.disk", 34.0, "%", "34 von 100 GB"),
        _messwert("d-disk-datadisk", "Datenplatte", "Datenbanken und Sicherungen", jetzt, "dbserver.datadisk", 47.0, "%", "470 von 1000 GB"),
        _messwert("d-load", "Last", "Last je Kern", jetzt, "dbserver.load", 0.21, "", "0,21 je Kern"),
        _messwert("d-uptime", "Laufzeit", "seit dem letzten Neustart", jetzt, "dbserver.uptime", 6 * TAG + 4200, "s", "6 Tage"),
        _messwert("d-reboot", "Neustart nötig", "Kernel- oder Bibliotheksupdate ausstehend", jetzt, None, None, "", "nein"),
        _dienst_systemd("d-sql-svc", "SQL-Server-Dienst", "mssql-server", jetzt, 6), _dienst_systemd("d-ssh", "SSH-Server", "Anmeldung nur mit Schlüssel", jetzt, 6),
        _dienst_systemd("d-agent", "Messdienst", "liefert diese Übersicht", jetzt, 6), _dienst_systemd("d-chrony", "Zeitabgleich", "chrony", jetzt, 6),
        _job("d-etl", "Nächtliche Datenübernahme", "lädt neue Datensätze aus der Quelle (Beispiel)", jetzt, stunde=1, minute=30, detail="42.180 Zeilen"),
    ]
    for it in items[:7]:
        it["group"] = "System"
    for it in items[7:11]:
        it["group"] = "Dienste"
    sql = [
        _sql("q-up", "SQL Server antwortet", "Anmeldung und Abfrage mit dem Mess-Login", "sql.up", 1.0, "", "17.0 · Developer Edition · läuft seit 6 Tagen", since=jetzt - 6 * TAG),
        _sql("q-cpu", "Prozessor (SQL Server)", "Anteil des Dienstes an der Prozessorlast", "sql.cpu", 1.1, "%", "1 %"),
        _sql("q-mem", "Arbeitsspeicher (SQL Server)", "belegt gegen das eingestellte Limit", "sql.mem", 72.0, "%", "7,2 von 10 GB"),
        _sql("q-conn", "Verbindungen", "geöffnete Sitzungen", "sql.conn", 7.0, "", "7 Verbindungen"),
        _sql("q-batch", "Abfragen pro Sekunde", "Stapel je Sekunde", "sql.batch", 4.2, "/s", "4,2 pro Sekunde"),
        _sql("q-ple", "Seitenlebensdauer", "wie lange Seiten im Speicher bleiben", "sql.ple", 52000.0, "s", "14 Std."),
        _sql("q-blk", "Blockierte Sitzungen", "warten auf eine Sperre", "sql.blocked", 0.0, "", "keine"),
        _sql("q-state", "Datenbanken", "Zustand je Datenbank", "sql.dbs", 7.0, "", "7 Datenbanken, alle online",
             rows=[{"name": "master", "state": "ONLINE", "data_mb": 12.0, "log_mb": 8.0, "log_used_pct": 21.0, "recovery": "SIMPLE", "last_full_h": None},
                   {"name": "model", "state": "ONLINE", "data_mb": 8.0, "log_mb": 8.0, "log_used_pct": 9.0, "recovery": "FULL", "last_full_h": None},
                   {"name": "msdb", "state": "ONLINE", "data_mb": 44.0, "log_mb": 18.0, "log_used_pct": 14.0, "recovery": "SIMPLE", "last_full_h": None},
                   {"name": "tempdb", "state": "ONLINE", "data_mb": 80.0, "log_mb": 16.0, "log_used_pct": 6.0, "recovery": "SIMPLE", "last_full_h": None},
                   {"name": "beispiel_db", "state": "ONLINE", "data_mb": 412000.0, "log_mb": 920.0, "log_used_pct": 11.0, "recovery": "FULL", "last_full_h": 76.0},
                   {"name": "berichte_db", "state": "ONLINE", "data_mb": 168000.0, "log_mb": 380.0, "log_used_pct": 8.0, "recovery": "FULL", "last_full_h": 5.0},
                   {"name": "archiv_db", "state": "ONLINE", "data_mb": 43800.0, "log_mb": 128.0, "log_used_pct": 3.0, "recovery": "SIMPLE", "last_full_h": 5.0}]),
        _sql("q-logpct", "Transaktionsprotokoll belegt", "größtes Protokoll", "sql.logpct", 11.0, "%", "11 %"),
        _sql("q-logmb", "Transaktionsprotokoll Größe", "alle Datenbanken", "sql.logmb", 1480.0, "MB", "1,4 GB"),
        _sql("q-data", "Datenbestand", "alle Datenbanken", "sql.datamb", 624000.0, "MB", "609 GB"),
        _eintrag("q-backup", "Sicherungen", "jede Datenbank hat eine Vollsicherung der letzten 48 Stunden", "sql", "SQL Server", "warn", "fehlt oder zu alt: beispiel_db"),
        _eintrag("q-agent", "SQL-Agent-Aufträge", "geplante Aufträge ohne Fehler", "sql", "SQL Server", detail="6 Aufträge, keiner fehlgeschlagen"),
    ]
    return items + sql


def _vm(jetzt):
    return [
        _dienst_systemd("v-mail", "Mail-Sortierung", "sortiert eingehende Mails nach Regeln", jetzt, 11),
        _dienst_systemd("v-agent", "Messdienst", "liefert diese Übersicht", jetzt, 11),
        _eintrag("v-fresh", "Letzte Sortierung", "mindestens alle 15 Minuten", "fresh", "Daten", last_run=jetzt - 380, schedule="alle 15 Min."),
        _job("v-backup", "Sicherung der Regeln", "Regeldatei auf das NAS", jetzt, stunde=3, minute=25),
    ]


def _netz():
    return [_eintrag("x-h-fritz", "Router", "Router, DNS, WLAN, Telefonie", "host", "Erreichbarkeit", detail="7 ms"),
            _eintrag("x-h-gateway", "VPN-Gateway", "VPN-Zugang von unterwegs", "host", "Erreichbarkeit", detail="4 ms")]


def _ops(jetzt, rnd):
    hosts_def = [
        ("nas", "NAS", "Docker-Host, Wissen, Überwachung", _nas(jetzt), 6),
        ("spark", "Spark", "KI-Rechner: Sprachmodelle und Dienste", _spark(jetzt, rnd), 9),
        ("jetson", "Jetson", "KI-Rechner (Edge): Sprache und Wissens-Index", _jetson(jetzt), 11),
        ("dbserver", "dbserver", "Datenbank-Server (SQL Server auf Linux)", _dbserver(jetzt), 14),
        ("vm", "VM", "Virtuelle Maschine für die Mail-Sortierung", _vm(jetzt), 12),
    ]
    hosts = [{"id": i, "name": n, "desc": d, "reach": {"up": True, "ms": ms}, "optional": False, "agent_ts": jetzt - rnd.uniform(2, 20), "items": it}
             for i, n, d, it, ms in hosts_def]
    hosts.append({"id": "laptop", "name": "Laptop", "desc": "Arbeitslaptop, nur wenn an und im Netz", "reach": {"up": False, "ms": None, "err": "HTTPError"},
                  "optional": True, "agent_ts": None, "items": []})
    hosts.append({"id": "netz", "name": "Netz", "desc": "Router und Gateway", "reach": {"up": True, "ms": None}, "agent_ts": jetzt - 10, "items": _netz()})
    summary = {"ok": 0, "warn": 0, "fail": 0, "off": 0, "unknown": 0, "total": 0}
    anstehend = []
    for h in hosts:
        for it in h["items"]:
            summary[it["status"]] += 1
            summary["total"] += 1
            if it.get("next_run"):
                anstehend.append({"name": it["name"], "host": h["name"], "ts": it["next_run"], "id": it["id"]})
    anstehend.sort(key=lambda x: x["ts"])
    return {"ts": jetzt - 6, "hosts": hosts, "summary": summary, "next": anstehend}


# ------------------------------------------------------------------ Status

def _status(jetzt, rnd, dienste):
    gruppen = [t for g in dienste["groups"] for t in g["items"]]
    alle = gruppen + dienste.get("hosts", []) + dienste.get("background", [])
    svc = {}
    for x in alle:
        ms = rnd.randint(1, 9) if x["id"] not in ("fritzbox", "h-fritz", "omada", "tresor") else rnd.randint(12, 60)
        eintrag = {"up": True, "ms": ms}
        pruef = x.get("check") or {}
        if pruef.get("type") != "tcp":
            eintrag["code"] = 401 if x["id"] in ("gpumonitor",) else (302 if x["id"] in ("wiki", "tresor", "nas", "git") else 200)
        svc[x["id"]] = eintrag
    # Wellenform, damit die Werte lebendig wirken, aber ruhig bleiben
    w = math.sin(jetzt / 90.0)
    metrics = {
        "nas": {"cpu": round(18.4 + 3 * w, 1), "mem": 47.2, "containers": 24.0, "uptime": 19 * TAG + 5400},
        "spark": {"cpu": round(3.1 + w, 1), "mem": 38.5, "gpu": round(12.0 + 2 * w, 1), "temp": 47.0, "power": 38.0, "disk": 22.0, "uptime": 8 * TAG + 3000, "requests": 1.0},
        "jetson": {"cpu": round(4.2 + w, 1), "mem": 21.5, "gpu": round(6.0 + w, 1), "gpu_mhz": 612.0, "temp": 52.5, "power": 9.6, "disk": 17.0,
                   "uptime": 5 * TAG + 9000, "containers": 4, "mode": "MAXN"},
        "dbserver": {"cpu": round(2.4 + 0.5 * w, 1), "mem": 58.6, "disk": 34.0, "datadisk": 47.0, "load": 0.21, "uptime": 6 * TAG + 4200},
        "sql": {"up": 1.0, "cpu": round(1.1 + 0.3 * w, 1), "mem": 72.0, "conn": 7.0, "batch": 4.2, "ple": 52000.0, "blocked": 0.0, "dbs": 7.0, "logpct": 11.0,
                "logmb": 1480.0, "datamb": 624000.0},
    }
    return {"ts": jetzt - 4, "interval": 15, "services": svc, "metrics": metrics, "prom_ok": True}


# ------------------------------------------------------------------ Speedtest

def _speedtest(jetzt, rnd):
    letzter = jetzt - 2 * STD - 700
    verlauf = []
    for i in range(96):
        t = letzter - (95 - i) * 6 * STD + rnd.uniform(-300, 300)
        dl = round(148.0 + rnd.uniform(-4.5, 4.5), 1)
        if i in (14, 51, 77):
            dl = round(rnd.uniform(52, 71), 1)
        ul = round(26.8 + rnd.uniform(-0.7, 0.7), 1)
        ping = round(4.0 + rnd.uniform(-0.6, 0.9), 1)
        verlauf.append({"ts": _iso(t), "dl": dl, "ul": ul, "ping": ping})
    verlauf[-1]["ts"] = _iso(letzter)
    return {"running": False, "latest": dict(verlauf[-1]), "history": verlauf}


# ------------------------------------------------------------------ WLAN

def _wlan(jetzt, rnd):
    namen = [("Laptop Büro", "192.168.10.49", "5 GHz", 44, -49, 5, "WiFi 6", 1201, 1), ("Desktop-PC", "192.168.10.31", "5 GHz", 44, -55, 5, "WiFi 6", 960, 1),
             ("Smartphone A", "192.168.10.172", "5 GHz", 44, -58, 5, "WiFi 6", 866, 1), ("Tablet", "192.168.10.42", "5 GHz", 100, -61, 4, "WiFi 5", 650, 2),
             ("Smart-TV", "192.168.10.50", "5 GHz", 100, -64, 4, "WiFi 5", 433, 2), ("Spielkonsole", "192.168.10.51", "5 GHz", 100, -57, 5, "WiFi 5", 866, 2),
             ("Smartphone B", "192.168.10.41", "5 GHz", 44, -66, 4, "WiFi 5", 433, 1), ("Streaming-Stick", "192.168.10.52", "5 GHz", 100, -68, 4, "WiFi 5", 390, 2),
             ("Drucker", "192.168.10.60", "2,4 GHz", 6, -62, 4, "WiFi 4", 72, 1), ("Saugroboter", "192.168.10.70", "2,4 GHz", 6, -70, 3, "WiFi 4", 65, 2),
             ("Wetterstation", "192.168.10.71", "2,4 GHz", 6, -73, 3, "WiFi 4", 58, 2), ("Haushaltsgerät", "192.168.10.37", "2,4 GHz", 6, -69, 3, "WiFi 4", 72, 2),
             ("Smartwatch", "192.168.10.72", "2,4 GHz", 6, -60, 4, "WiFi 4", 72, 1), ("Kamera Flur", "192.168.10.73", "2,4 GHz", 6, -64, 4, "WiFi 4", 65, 1)]
    aps_def = [("Access Point 1", "02-00-5E-10-00-19", "192.168.10.25", 94 * TAG, 9, 55), ("Access Point 2", "02-00-5E-10-00-1A", "192.168.10.26", 94 * TAG, 7, 48)]
    ap_namen = [a[0] for a in aps_def]
    clients = []
    for n, (name, ip, band, kanal, rssi, rang, modus, rate, ap) in enumerate(namen):
        clients.append({"name": name, "anon": False, "ip": ip, "ap": ap_namen[ap - 1], "ap_mac": aps_def[ap - 1][1], "wireless": True, "ssid": "Beispiel-WLAN",
                        "band": band, "channel": kanal, "rssi": rssi, "rank": rang, "mode": modus, "rate_mbit": rate,
                        "up": int(rnd.uniform(0.2, 40) * 1e9), "down": int(rnd.uniform(0.5, 90) * 1e9), "uptime_s": int(rnd.uniform(1, 160) * 3600),
                        "guest": False, "active": True})
    anzahl = {1: sum(1 for c in clients if c["ap"] == ap_namen[0]), 2: sum(1 for c in clients if c["ap"] == ap_namen[1])}
    aps = []
    for n, (name, mac, ip, lauf, cpu, mem) in enumerate(aps_def, start=1):
        r24 = {"band": "2,4 GHz", "channel": 6 if n == 1 else 11, "freq": 2437 if n == 1 else 2462, "width": 20, "mode": "b/g/n/ax mixed", "power": 17,
               "tx_util": 3 + n, "rx_util": 14 + 2 * n, "other_util": 2, "busy": 21 + 3 * n, "retry_tx": 1.6 + 0.4 * n,
               "clients": sum(1 for c in clients if c["ap"] == name and c["band"] == "2,4 GHz")}
        r5 = {"band": "5 GHz", "channel": 44 if n == 1 else 100, "freq": 5220 if n == 1 else 5500, "width": 80, "mode": "a/n/ac/ax mixed", "power": 20,
              "tx_util": 8 + 2 * n, "rx_util": 12 + 3 * n, "other_util": 4 + n, "busy": 28 + 6 * n, "retry_tx": 2.0 + 0.5 * n,
              "clients": sum(1 for c in clients if c["ap"] == name and c["band"] == "5 GHz")}
        aps.append({"mac": mac, "id": "ap-" + mac.replace("-", "").lower(), "name": name, "model": "AP-6 Pro", "model_full": "AP-6 Pro(EU) v1.0", "ip": ip, "state": "ok",
                    "status_text": "online", "uptime_s": int(lauf), "firmware": "1.2.3 Build 20260101 Rel. 10000", "cpu": cpu, "mem": mem,
                    "clients": anzahl[n], "radios": [r24, r5]})
    # Verkehr der letzten 24 Stunden in Schritten von 15 Minuten: Tagesrhythmus mit Abendspitze
    start = int(jetzt // 900 * 900) - 95 * 900
    traffic = []
    for i in range(96):
        t = start + i * 900
        std = (time.localtime(t).tm_hour + time.localtime(t).tm_min / 60.0)
        tag = 0.25 + 0.55 * max(0.0, math.sin((std - 7) / 17 * math.pi)) + 0.45 * math.exp(-((std - 20.5) ** 2) / 3.0)
        traffic.append({"t": t, "down": round(60 + 480 * tag * rnd.uniform(0.7, 1.15), 1), "up": round(5 + 32 * tag * rnd.uniform(0.6, 1.2), 1)})
    down_mb = round(sum(p["down"] for p in traffic), 1)
    up_mb = round(sum(p["up"] for p in traffic), 1)
    findings = [{"level": "warn", "text": "Die 5-GHz-Funkzellen auf Kanal 44 und 100 stören sich abends (Last bis 62 %)."},
                {"level": "info", "text": "Alle Geräte nutzen die Verschlüsselung WPA-Personal. Es gibt kein Gastnetz."}]
    return {"ts": jetzt - 20, "ok": True, "error": None, "controller": "6.1.0.100", "site": "Beispiel-Standort", "level": "warn",
            "summary": {"aps": 2, "aps_online": 2, "clients": len(clients), "wifi_clients": len(clients), "util": 14, "down_mb": down_mb, "up_mb": up_mb,
                        "ssids": [{"name": "Beispiel-WLAN", "security": "WPA-Personal", "guest": False, "bands": "2,4 + 5 GHz"}]},
            "aps": aps, "clients": clients, "traffic": traffic, "findings": findings}


# ------------------------------------------------------------------ Einstieg

def erzeuge(jetzt):
    """Alle Antworten des Dashboards, bezogen auf den Zeitpunkt `jetzt` (Unix-Sekunden)."""
    rnd = random.Random(7)
    dienste = json.loads((WURZEL / "dashboard" / "config.beispiel" / "services.json").read_text(encoding="utf-8"))
    return {
        "/services.json": dienste,
        "/status.json": _status(jetzt, rnd, dienste),
        "/ops.json": _ops(jetzt, rnd),
        "/wlan.json": _wlan(jetzt, rnd),
        "/speedtest.json": _speedtest(jetzt, rnd),
    }
