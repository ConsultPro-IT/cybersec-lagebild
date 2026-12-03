# Lagebild

Eine Seite, die die **Sicherheitslage im eigenen Netz** zusammenfasst: ein Sprachmodell urteilt über die Messdaten, feste Regeln setzen die
Mindestgrade, und ein Wächter gleicht die installierte Software mit Schwachstellenlisten ab. Gedacht für ein Heimnetz oder ein kleines Büronetz
mit einem NAS, ein paar Servern und einem Router.

Das Lagebild **liest nur**. Es verändert nichts auf den Rechnern, es führt keine Befehle aus und das Modell hat weder Werkzeuge noch Zugangsdaten.

![Lagebild mit Beispielwerten](../docs/bilder/lagebild-uebersicht.png)

*Alle Werte in den Bildern sind erfunden.* Weitere Ansichten (Welt, Meine Geräte, Angriffskarte, Sicherheit) stehen in der [Hauptseite des Repositories](../README.md#so-sieht-es-aus). Ohne Docker und ohne eigene
Rechner ausprobieren: `python3 demo/demo_server.py lagebild` im Hauptordner, dann `http://127.0.0.1:7073`.

> Dieser Ordner enthält die **anonymisierte Fassung** eines privaten Projekts. Alle Adressen (`192.168.10.x`), Gerätenamen und Beispiele in
> `config.beispiel/` sind erfunden. Der Code geht von einer **Beispielumgebung** aus (Rollen `nas`, `spark`, `jetson`, `dbserver`, `vm`, `laptop`,
> `gateway`, `netz`); siehe [Grenzen](#grenzen).

## Was drin ist

| Teil | Aufgabe | Dateien |
|---|---|---|
| **Sammler und Regeln** | holt die Daten des Dashboards (`ops`, `status`, `wlan`, `speedtest`, `services`), wendet feste Regeln und Schwellen an | `core/sources.py`, `sammler.py`, `patterns.py` |
| **Urteil** | das Sprachmodell (OpenAI-kompatibler Endpunkt) wählt aus, was gezeigt wird und wie dringend, mit Begründung; es kann Regeln nie abschwächen | `core/judge.py`, `learn.py`, `memory.py` |
| **Wächter** | Software-Bestand gegen CISA KEV, EPSS, BSI/CERT-Bund, OSV, Hersteller-Hinweise; Mindestgrade aus festen Regeln, das Modell fasst zusammen | `core/guard*.py` |
| **Angriffsfläche** | Soll gegen Ist je Dienst: offener Port außerhalb der Liste, Dienst ohne Anmeldung (ein einziger `GET`, keine Zugangsdaten) | `core/exposure.py`, `scan.py` |
| **Netz-Entdeckung** | Geräteliste des Routers (FRITZ!Box-Schnittstelle) und eigener Scanner (ARP, TCP-Verbindungsaufbau auf eine feste Portliste) | `core/discovery.py`, `scan.py` |
| **Weltkarte** | Herkunft der Angreifer-Adressen der letzten Stunde (blocklist.de), geortet nur lokal aus einer Datei | `core/weltlage.py`, `geoip.py` |
| **Meldungen für meine Geräte** | CISA-KEV- und BSI-Meldungen der letzten Wochen, abgeglichen mit dem eigenen Bestand | `core/guard_match.py`, `guard_lib.py` |
| **Wartung (Stufe 1)** | „Lücke beheben lassen“: **prüfen und planen**, nichts wird ausgeführt | `core/wartung*.py` |
| **Messagent** | kleiner Dienst für jeden Linux-Rechner: Kennzahlen, Container, Updates, Bestandsaufnahme; nur lesend | `core/messagent.py` |
| **Oberfläche** | statische Seite ohne Fremdskripte, dunkel/hell, Kacheln verschiebbar | `site/` |

Nur Python-Standardbibliothek, keine Abhängigkeiten.

## Voraussetzungen

- Docker mit Compose auf einem Rechner im Netz (NAS oder Mini-Server)
- Das **[Dashboard](../dashboard)** aus diesem Repository (liefert die Eingangsdaten, siehe dort). Das Lagebild erwartet es im Ordner `dashboard`,
  weil es dessen Docker-Netze `dashboard_default` und `dashboard_lan` mitbenutzt.
- Ein **OpenAI-kompatibler Chat-Endpunkt** mit JSON-Ausgabe (zum Beispiel vLLM, LM Studio, Ollama) für das Urteil. Ohne erreichbares Modell
  zeigt das Lagebild die Regelergebnisse; das Urteil bleibt dann aus (`Urteil fehlgeschlagen` im Protokoll).
- Optional: Prometheus (Kernel-Versionen), Messagent auf den Rechnern, ein Router mit lesbarer Geräteliste, die GeoIP-Datei für die Weltkarte

## Starten

```sh
cd lagebild
cp -r config.beispiel config      # Adressen, Geräte, Soll-Liste anpassen (siehe unten); config/ steht in .gitignore
docker compose up -d
./deploy.sh                       # spielt site/ in das Volume, aus dem nginx ausliefert
```

Die Seite liegt dann auf `http://<Adresse des Docker-Hosts>:7073`. Ändern Sie danach `site/`, genügt `./deploy.sh` (kein Neustart).

## Konfiguration (`config/`)

| Datei | Inhalt |
|---|---|
| `config.json` | Quellen (Dashboard-Adressen), Modell (`llm`), Takte, Router, Scanner (`scan.subnet`, Portliste), bekannte Geräte, Messregeln, `ui` (Titel, Anrede, Link zum Dashboard) |
| `soll.json` | Soll-Liste: welche Dienste je Gerät laufen dürfen und ob sie eine Anmeldung verlangen; außerdem Karte (Heimat, Gegenstellen, Außenwege, SSH-Schlüssel) |
| `guard_registry.json` | Register des Wächters: welche Komponenten geprüft werden, woher die Version kommt, welche Fakten das Modell bekommt |

Die Beispiele stehen in [`config.beispiel`](config.beispiel). Wichtig:

- `critical_svc` und `metric_rules` in `config.json` müssen zu den Dienst-Kennungen und Messwerten des Dashboards passen.
- Der Scanner erlaubt nur das eingetragene Netz (`scan.subnet`); andere Bereiche werden abgelehnt.
- Das Register ist ein **Arbeitswerkzeug des Betreibers**: je Komponente nur, was wirklich stimmt. Die Fakten gehen an das Modell (lokal betreiben, siehe Datenschutz).
- Wer ein UGREEN-NAS betreibt, kann im Register einen Eintrag `ugos` ergänzen (Firmware-Abgleich, `core/guard_ugos.py`). Ohne den Eintrag ist das aus.

## Optional

**Weltkarte.** Die Ortung läuft ohne Abruf aus einer lokalen Datei. Sie entsteht aus der freien Datenbank „IP to City Lite“ von DB-IP
(CSV, Lizenz CC BY 4.0, Namensnennung nötig; die Seite nennt DB-IP und blocklist.de in der Fußzeile):

```sh
python3 -I core/geoip.py bauen dbip-city-lite-JJJJ-MM.csv.gz geoip_v4.bin     # ~2,7 Mio. Bereiche, ~38 MB
docker run --rm -v lagebild_data:/data -v "$PWD":/src busybox sh -c 'mkdir -p /data/geoip && cp /src/geoip_v4.bin /data/geoip/'
```

Fehlt die Datei, bleibt die Karte einfach aus.

**Benachrichtigung per Telegram.** Der Wächter kann kritische Befunde melden. Dazu legen *Sie selbst* im Volume `lagebild_data` die Datei
`/data/guard/telegram.json` mit `{"bot_token": "…", "chat_id": "…"}` an. Der Token gehört nie ins Repository. Ohne Datei bleibt der Melder aus.

**Messagent auf den Rechnern.** `python3 core/messagent.py` (Port 9102, nur Standardbibliothek, läuft ohne `sudo`) liefert Kennzahlen unter `/snapshot` und die
Bestandsaufnahme unter `/inventar`. Wer abfragen darf, steuern `MESSAGENT_ALLOW` und `MESSAGENT_ALLOW_NETS` (Standard: nur `127.0.0.1`).
Die Adressen der Messagenten stehen in `wartung.agents` in der `config.json`.

## Schnittstellen

Alle `GET`, JSON, ohne Anmeldung: `/api/view` (Gesamtbild), `/api/ops`, `/api/network`, `/api/exposure`, `/api/guard`, `/api/fluss`,
`/api/weltlage`, `/api/wirkung`, `/api/berichte`, `/api/bericht`, `/api/judgements`, `/api/judgement/last`, `/api/health`.
Schreibend sind nur `POST /api/feedback` (Rückmeldungen, Notizen, Bestätigungen, Wartungsaufträge) und `POST /api/frage` (Frage an das Modell).

## Sicherheit und Datenschutz — bitte lesen

- **Keine Anmeldung.** Die Seite und die Schnittstellen sind für ein vertrauenswürdiges Netz gebaut. **Nicht ins Internet stellen**, nicht hinter einen
  offenen Reverse-Proxy. Die schreibenden Aufrufe verlangen einen Sonderkopf und einen passenden `Origin` (Schutz vor fremden Webseiten), das ist
  keine Anmeldung.
- **Der Scanner** (`scan`, macvlan) verbindet sich mit Geräten im konfigurierten Netz. Betreiben Sie ihn **nur in Netzen, für die Sie verantwortlich sind**
  oder die dafür freigegeben sind (im Firmennetz nur mit Freigabe der IT; `discovery.enabled: false` schaltet Scan und Geräteliste ab).
- **Das Modell sieht Messdaten:** Gerätenamen, interne Adressen, Dienste, Befunde. Betreiben Sie ein **lokales Modell** oder prüfen Sie, was an einen
  fremden Anbieter geht. Das Modell hat keine Werkzeuge, keine Zugangsdaten und kann Mindestgrade nicht senken; Texte aus dem Netz werden bereinigt.
- **Abrufe nach außen** (CISA, EPSS, OSV, BSI, GitHub, blocklist.de, Hersteller) gehen nur über https und über eine Sperre, die private Adressen und Rechnernamen
  nie weitergibt (`core/guard_sources.py`).
- Gespeichert werden Messwerte, Urteile und Befunde in einer SQLite-Datei im Volume `lagebild_data`; die Weltkarte speichert nur gerundete Orte, Art und Anzahl,
  nie eine Adresse.

## Grenzen

- **Beispielumgebung im Code.** Die Rollen-Kennungen (`nas`, `spark`, `jetson`, `dbserver`, `vm`, `laptop`, `gateway`, `netz`) und die Messwerte je Rolle
  stehen in `core/view.py`, `core/judge.py` und `site/` fest. Wer andere Rechner hat, benennt sie um oder ergänzt sie dort. Es fehlt eine vollständig
  konfigurierbare Rollenliste.
- Keine automatisierten Tests; zum Ausprobieren gibt es die Demo (`demo/`) mit erfundenen Daten. Der Code ist aus dem laufenden Betrieb gewachsen und auf Deutsch kommentiert.
- Einige Kommentare verweisen auf Hilfsskripte des Betreibers (`audit/…`), die hier nicht dabei sind; der Messagent erzeugt die Bestandsaufnahme selbst.
- Die Texte der Oberfläche und der Modell-Anweisungen sind Deutsch.

## Datenquellen und Lizenzen

- Code: MIT (siehe [`LICENSE`](../LICENSE))
- Weltkarte: abgeleitet aus [Natural Earth](https://www.naturalearthdata.com) (gemeinfrei); Sortable 1.15.2 (MIT, `site/sortable.min.js`)
- Angreifer-Adressen: [blocklist.de](https://www.blocklist.de); Ortung: [DB-IP.com](https://db-ip.com) „IP to City Lite“ (CC BY 4.0)
- Schwachstellen und Meldungen: CISA Known Exploited Vulnerabilities, FIRST EPSS, BSI/CERT-Bund, OSV, GitHub-Advisories, Ubuntu-Sicherheit, endoflife.date,
  Hersteller-Hinweise. Bitte beachten Sie deren jeweilige Nutzungsbedingungen.
