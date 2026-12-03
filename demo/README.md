# Demo mit erfundenen Daten

Mit dem Demo-Server lässt sich die Oberfläche von **Lagebild** und **Dashboard** ansehen, ohne Docker, ohne Netz und ohne Rechner dahinter. Er nutzt nur die
Python-Standardbibliothek.

```sh
python3 demo/demo_server.py lagebild     # http://127.0.0.1:7073
python3 demo/demo_server.py dashboard    # http://127.0.0.1:7070
```

Der Server lauscht nur auf `127.0.0.1` (anderes mit `--host`, anderer Port mit `--port`). Beenden mit Strg+C.

## Was er tut

- liefert die statische Seite aus `lagebild/site/` beziehungsweise `dashboard/site/`
- beantwortet die Schnittstellen der Seite aus den Modulen [`daten_lagebild.py`](daten_lagebild.py) und [`daten_dashboard.py`](daten_dashboard.py)
  (`/api/view`, `/api/guard`, … beim Lagebild; `/status.json`, `/ops.json`, … beim Dashboard)
- lehnt schreibende Aufrufe ab (Rückmeldungen, Fragen an das Modell, Speedtest): Die Demo zeigt nur an

## Woher die Daten kommen

**Alles ist ausgedacht**: Geräte, Adressen (`192.168.10.x`), Namen, Kennungen (`CVE-2099-…`), Texte und Zahlen. Es stammt nichts aus einem echten Netz. Die Zeitangaben richten sich
nach dem Zeitpunkt der Anfrage („vor 7 Min.“), der Zufall ist fest: Gleicher Aufruf, gleiche Bilder. Die Weltkarte nutzt die erfundenen Orte aus
[`daten/weltlage.json`](daten/weltlage.json).

Die Module bilden die **Form** der echten Antworten nach. Sie sind damit auch eine Beschreibung des Datenformats: Wer eine eigene Datenquelle an die Oberfläche hängen will, findet hier
je Schnittstelle ein vollständiges Beispiel. `python3 demo/demo_server.py lagebild --schreiben ordner` legt die erzeugten Antworten als JSON-Dateien ab.

## Grenzen

- Die Demo ersetzt nicht den Kern des Lagebilds (`lagebild/core`): Es wird nichts berechnet, nichts gemessen und kein Modell gefragt. Sie zeigt, wie die fertigen Antworten aussehen.
- Die Wetterkarte im Dashboard holt das Wetter vom Browser aus bei Open-Meteo und Brightsky (für einen Ort in der Mitte Deutschlands). Das ist die einzige Verbindung ins Internet.
