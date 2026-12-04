# CyberSec-Lagebild

Ein **Lagebild zur Sicherheit des eigenen Netzes** und ein **Dashboard** als Datenquelle dafür, für ein Heimnetz oder ein kleines Büronetz mit einem NAS,
ein paar Servern und einem Router. Beides läuft als kleine Docker-Dienste mit nur der Python-Standardbibliothek und nginx.

| Teil | Zweck |
|---|---|
| [**`lagebild/`**](lagebild) | Fasst die Sicherheitslage zusammen: ein Sprachmodell urteilt über die Messdaten, feste Regeln setzen die Mindestgrade, ein Wächter gleicht die Software mit CISA KEV, EPSS, BSI/CERT-Bund und OSV ab. Dazu Angriffsfläche (Soll gegen Ist je Dienst), Netz-Entdeckung und eine Weltkarte der Angreifer-Adressen |
| [**`dashboard/`**](dashboard) | Startseite des Netzes: Dienste mit Statuspunkt, Betriebsübersicht der Rechner, WLAN, Internet-Geschwindigkeit. Liefert die JSON-Daten, die das Lagebild liest |

Das Lagebild **liest nur**: Es verändert nichts auf den Rechnern, führt keine Befehle aus, und das Modell hat weder Werkzeuge noch Zugangsdaten.

Als Gegenstück für den Mac gibt es ein [Desktop-Widget mit Fenster](https://github.com/ConsultPro-IT/cybersec-lagebild-widget), das die Daten dieses Lagebilds anzeigt,
und einen Satz von acht weiteren [Desktop-Widgets](https://github.com/ConsultPro-IT/cybersec-mywidgets) (Lage-Ampel, Infrastruktur-Puls, Netz und Internet, Kalender, Wetter und mehr), die Dashboard und Lagebild als Datenquelle nutzen.

## So sieht es aus

Alle Bilder zeigen **erfundene Beispielwerte** (Netz `192.168.10.x`, ausgedachte Geräte, Kennungen wie `CVE-2099-…`); nichts stammt aus einem echten Netz.

![Lagebild, dunkel](docs/bilder/lagebild-uebersicht.png)

| Welt: Herkunft der Angriffe | Meine Geräte: Meldungen und Bestand |
|---|---|
| ![Welt](docs/bilder/lagebild-welt.png) | ![Meine Geräte](docs/bilder/lagebild-meine-geraete.png) |
| **Angriffskarte: Was erreicht ein Angreifer von wo aus?** | **Sicherheit: Befunde des Wächters** |
| ![Angriffskarte](docs/bilder/lagebild-angriffskarte.png) | ![Sicherheit](docs/bilder/lagebild-sicherheit.png) |

![Lagebild, hell](docs/bilder/lagebild-uebersicht-hell.png)

![Dashboard](docs/bilder/dashboard-uebersicht.png)

Weitere Bilder des Dashboards stehen in [`dashboard/README.md`](dashboard/README.md).

### Selbst ausprobieren, ohne Docker und ohne Rechner dahinter

Der Demo-Server liefert die echte Oberfläche mit erfundenen Daten. Nur Python 3, nichts wird installiert:

```sh
python3 demo/demo_server.py lagebild     # http://127.0.0.1:7073
python3 demo/demo_server.py dashboard    # http://127.0.0.1:7070
```

Die Demo zeigt nur an: Rückmeldungen, Fragen und der Speedtest werden freundlich abgelehnt. Mehr dazu in [`demo/README.md`](demo/README.md).

## Aufbau

```
 Rechner (Messagent, ops-agent) ─┐
 Prometheus, Router, Omada ──────┼─▶  Dashboard  ─▶ JSON auf :7070 ─┐
 Speedtest, Dienstprüfungen ─────┘                                  │
                                                                    ├─▶ Lagebild-Kern ─▶ Urteil (Sprachmodell) ─▶ Seite :7073
 Netz-Scanner, Wächter (CISA KEV, BSI, OSV, EPSS …) ────────────────┘
```

## Schnellstart

Zuerst das Dashboard, dann das Lagebild (es nutzt dessen Docker-Netze):

```sh
git clone https://github.com/ConsultPro-IT/cybersec-lagebild.git && cd cybersec-lagebild

cd dashboard
cp -r config.beispiel config      # Adressen und Dienste anpassen
docker compose up -d && ./deploy.sh

cd ../lagebild
cp -r config.beispiel config      # Adressen, Geräte, Soll-Liste anpassen
docker compose up -d && ./deploy.sh
```

Dashboard: `http://<Host>:7070`, Lagebild: `http://<Host>:7073`. Die Einzelheiten stehen in [`dashboard/README.md`](dashboard/README.md) und
[`lagebild/README.md`](lagebild/README.md).

## Wichtig vorab

- **Anonymisierte Fassung eines privaten Projekts.** Alle Adressen (`192.168.10.x`), Namen und Beispiele in `config.beispiel/` sind erfunden. Die echten
  Einstellungen liegen in `config/` und stehen in `.gitignore`.
- **Beispielumgebung im Code:** Der Code kennt feste Rechner-Rollen (`nas`, `spark`, `jetson`, `dbserver`, `vm`, `laptop`, `gateway`). Wer andere Rechner hat,
  passt sie an. Eine vollständig konfigurierbare Rollenliste fehlt noch.
- **Keine Anmeldung.** Beide Teile gehören nur in ein vertrauenswürdiges Netz, nie ins offene Internet.
- **Der Netz-Scanner** darf nur in Netzen laufen, für die Sie verantwortlich sind oder die dafür freigegeben sind.
- **Keine automatisierten Tests.** Zum Ausprobieren ohne eigene Umgebung gibt es die [Demo](demo) mit erfundenen Daten; der echte Betrieb braucht Docker, ein Prometheus und ein Sprachmodell.
- Das Sprachmodell sieht Messdaten (Gerätenamen, interne Adressen, Befunde). Ein lokales Modell ist empfohlen.

## Lizenz

Code: [MIT](LICENSE). Drittanbieter: [SortableJS](https://github.com/SortableJS/Sortable) (MIT), Weltkarte aus [Natural Earth](https://www.naturalearthdata.com) (gemeinfrei),
Ortung mit „IP to City Lite“ von [DB-IP.com](https://db-ip.com) (CC BY 4.0), Angreifer-Adressen von [blocklist.de](https://www.blocklist.de). Die Schwachstellen- und
Meldungsquellen (CISA KEV, EPSS, BSI/CERT-Bund, OSV, GitHub, Ubuntu, endoflife.date) haben eigene Nutzungsbedingungen. Dies ist ein privates Projekt ohne Gewähr
und ersetzt keine Sicherheitsprüfung.
