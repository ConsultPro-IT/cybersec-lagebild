# Dashboard

Eine Startseite für das eigene Netz: alle Dienste als Kacheln mit Statuspunkt, Betriebsübersicht der Rechner, WLAN, Internet-Geschwindigkeit
und Wetter. Das Dashboard ist die Datenquelle für das [Lagebild](../lagebild): Dessen Kern liest die JSON-Antworten dieses Dashboards.

Alles läuft als kleine Docker-Dienste mit **nur der Python-Standardbibliothek** und nginx, ohne Datenbank und ohne Abhängigkeiten.

## So sieht es aus

Alle Bilder zeigen **erfundene Beispielwerte** (Netz `192.168.10.x`, ausgedachte Geräte und Zahlen); nichts stammt aus einem echten Netz.

![Übersicht, dunkel](../docs/bilder/dashboard-uebersicht.png)

![Übersicht, hell](../docs/bilder/dashboard-uebersicht-hell.png)

![Betriebsübersicht](../docs/bilder/dashboard-betrieb.png)

![WLAN](../docs/bilder/dashboard-wlan.png)

**Selbst ansehen, ohne Docker und ohne Rechner dahinter:** Im Hauptordner des Repositories startet

```sh
python3 demo/demo_server.py dashboard      # http://127.0.0.1:7070
```

die Oberfläche mit denselben erfundenen Daten (Standardbibliothek, nur auf `127.0.0.1`). Die Daten stehen in [`demo/daten_dashboard.py`](../demo/daten_dashboard.py).
Das Wetter holt der Browser trotzdem live bei Open-Meteo und Brightsky (für die Mitte Deutschlands).

## Bestandteile

| Dienst | Aufgabe | Quelle |
|---|---|---|
| `dashboard` (nginx, Port 7070) | liefert die Seite und reicht die JSON-Dateien der Dienste durch | `site/`, `nginx.conf` |
| `status` | prüft alle Dienste aus `services.json` (HTTP oder TCP), fragt Kennzahlen bei Prometheus ab, sammelt die Betriebsdaten der Rechner (`ops_hosts.json`) | `status_server.py` |
| `ops` + `docker-proxy` | Betriebsübersicht des Hosts: Container, Aufgaben mit Nachweis (Sicherungen, Cron), bekannte Lücken. Der Agent spricht nur mit dem schreibgeschützten Docker-Proxy, nie mit dem Docker-Socket | `ops/ops_agent.py` |
| `health` | Hardware-Gesundheit: SMART der Platten, RAID- und btrfs-Zustand | `ops/health_collect.py` |
| `wlan` | liest per Omada Open API (nur lesend) Access Points, Funkzellen, Geräte und Verkehr | `wlan/wlan_server.py` |
| `speedtest` (Port 7072) | misst alle 6 Stunden Download, Upload und Ping gegen Cloudflare | `speedtest_server.py` |
| `dashboard-lan` | zweiter nginx mit eigener Adresse im Heimnetz (macvlan); auch der Netzwerkscanner des Lagebilds hängt an diesem Netz | `docker-compose.yml` |

Das Wetter holt der Browser direkt bei Open-Meteo und Brightsky (Deutscher Wetterdienst). Es geht keine Anfrage über den Server.

## Voraussetzungen

- Docker mit `docker compose`
- ein Prometheus im Netz (für die Kennzahlen; ohne ihn bleiben die Messwerte leer)
- optional: ein TP-Link-Omada-Controller für den WLAN-Teil, Zugriff auf die Platten für die Hardware-Gesundheit

## Start

```sh
cp -r config.beispiel config          # eigene Einstellungen anlegen (config/ steht in .gitignore)
cp config/omada.env.beispiel config/omada.env   # oder: sh ./omada_zugang.sh (Secret wird verdeckt abgefragt)
# config/*.json anpassen: Adressen, Dienste, Hosts; docker-compose.yml: PROM_URL, OMADA_URL, macvlan-Netz
docker compose up -d
./deploy.sh                           # spielt die Seite und config/services.json in das Volume ein
```

Danach unter `http://<Host>:7070/` öffnen. Änderungen an `site/` oder `config/services.json` wirken nach `./deploy.sh` sofort, ohne Neustart.

### Konfiguration (`config/`)

| Datei | Inhalt |
|---|---|
| `services.json` | Titel, Gruppen und Kacheln der Dienste, Rechner (`hosts`) und Hintergrunddienste (`background`) mit Prüfung (`http` oder `tcp`). Optionale Felder: `subtitle`, `betreiber` oder `anrede` (Begrüßung), `ort`, `lat`, `lon` (Wetter), `lagebild_url` (Knopf zum Lagebild) |
| `ops_hosts.json` | Rechner der Betriebsübersicht und die Adresse ihres Agenten (`/ops.json`) |
| `ops_nas.json` | Konfiguration des Agenten auf dem Host: Container, Aufgaben mit Nachweis, Lücken |
| `health_nas.json` | Platten, RAID und Temperatur für die Hardware-Gesundheit |
| `omada.env` | Zugang zum WLAN-Controller (nur Lesen). **Nie ins Repository.** |

Die Beispielwerte in `config.beispiel/` sind erfunden (Netz `192.168.10.x`, Dienste wie „Wiki“ oder „Passwort-Tresor“). Die Kennungen der Dienste
(`nas`, `fritzbox`, `prometheus`, `h-nas`, `b-vllm` usw.) bleiben stabil, weil die Konfiguration des Lagebilds auf sie verweist (`critical_svc`).

### Beispielumgebung

Der Code kennt sechs Rechner-Rollen mit festen Kennungen: `nas`, `spark`, `jetson`, `dbserver`, `vm` und `laptop` (siehe `ops_hosts.json`, die
Messwerte in `status_server.py` und die Systemkarte in `site/index.html` und `site/app.js`). Sie stammen aus der Umgebung, in der das Dashboard entstand
(ein NAS, zwei KI-Rechner, ein Datenbank-Server, eine VM, ein Laptop). Wer andere Rechner hat, benennt sie in den Konfigurationsdateien um oder erweitert
die Systemkarte; fehlende Rollen bleiben einfach leer.

Nicht enthalten sind die kleinen Messdienste, die auf den *anderen* Rechnern laufen müssen (Agent auf Port 9102 mit `/ops.json`, optional der
Jetson-Messdienst auf Port 9101). `ops/ops_agent.py` ist derselbe Agent und kann dort mit eigener Konfiguration gestartet werden.

## Datenfluss zum Lagebild

Das Lagebild liest diese Adressen auf Port 7070 des Dashboards (in dessen `config.json` unter `sources`):

| Adresse | Inhalt |
|---|---|
| `/ops.json` | Betriebsübersicht aller Rechner (Container, Aufgaben, Hardware) |
| `/status.json` | Ergebnis der Dienstprüfungen und Kennzahlen |
| `/wlan.json` | Access Points, Funkzellen, Geräte im WLAN |
| `/speedtest.json` | letzte Messung und Verlauf |
| `/services.json` | die Konfiguration der Kacheln (Dienste, Rechner) |

## Sicherheitshinweise

- **Keine Anmeldung.** Alle Seiten und JSON-Dateien sind ohne Zugangsdaten lesbar. Das Dashboard gehört nur in ein vertrauenswürdiges Netz, nie ins offene Internet,
  und die Ports 7070 bis 7072 nicht nach außen weiterleiten. Wer es von unterwegs braucht, nimmt ein VPN.
- **Der Speedtest ist bedienbar** (`POST /speedtest/run`): Jeder im Netz kann eine Messung auslösen.
- **WLAN-Zugang nur lesend:** In der Omada Open API einen Zugang im Client-Modus mit der Rolle *Viewer* anlegen. Die Zugangsdaten stehen nur in `config/omada.env`
  (Rechte 600), nie in einer Compose-Datei und nie im Repository. `.gitignore` schließt `config/` und `*.env` aus.
- **Docker-Proxy nur lesend:** Der Betriebs-Agent bekommt nie den Docker-Socket, sondern spricht mit `tecnativa/docker-socket-proxy`, der nur `GET` auf
  `/containers` erlaubt (`POST: "0"`). Trotzdem liest der Proxy den Socket; der Host-Zugriff bleibt eine Vertrauensfrage.
- **Der Health-Container braucht Rechte:** Er bekommt die Platten lesend als Geräte, dazu die Fähigkeiten `SYS_RAWIO` und `SYS_ADMIN`. Das ist eine
  Sicherheitsabwägung. Wer das nicht will, lässt den Dienst weg und entfernt die Einträge `health` aus `config/ops_nas.json`.
- Die Seite setzt eine strenge Content-Security-Policy (`nginx.conf`): nur eigene Dateien, dazu die beiden Wetter-Schnittstellen.
- Der Status-Dienst prüft HTTPS-Dienste mit selbstsigniertem Zertifikat **ohne** Zertifikatsprüfung (sonst wären sie immer „offline“). Das gilt nur für diese
  Erreichbarkeitsprüfung, es werden keine Zugangsdaten gesendet.

## Lizenz

Siehe die Lizenzdatei im Hauptordner des Repositories. `site/sortable.min.js` ist [SortableJS](https://github.com/SortableJS/Sortable) (MIT).
