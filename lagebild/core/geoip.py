"""Ortung von IPv4-Adressen aus einer lokalen Datei: kein Abruf, keine Adresse verlaesst das Haus.

Die Datei entsteht einmalig (und danach etwa monatlich) auf dem Laptop aus der freien Datenbank "IP to City Lite" von DB-IP
(CSV, https://db-ip.com/db/download/ip-to-city-lite, Lizenz CC BY 4.0: Namensnennung noetig) und wird auf die NAS gelegt:

    python -I core/geoip.py bauen dbip-city-lite-2026-11.csv.gz geoip_v4.bin      (rund 2,7 Mio. Bereiche, etwa 38 MB; dauert gut eine Minute)

Format (kleinster Endian-Stand, nur Standardbibliothek): Kopf `GEO4`, Version, Anzahl, Laenderliste, dann je Bereich Anfang, Ende,
Breite und Laenge (auf 0,5 Grad gerundet, in Zehntelgrad) und Land. Benachbarte Bereiche mit gleichem Ort werden zusammengefasst.
Die Ortung ist ungefaehr (Stadt, oft nur Land oder Region); fuer eine Punktkarte genuegt das.
"""
import array
import bisect
import csv
import gzip
import ipaddress
import struct
import sys

MAGIC = b"GEO4"
VERSION = 1


def _ip_int(ip):
    a = ipaddress.ip_address(ip)
    return int(a) if a.version == 4 else None


class GeoV4:
    def __init__(self, starts, ends, lat, lon, cc, laender):
        self.starts, self.ends, self.lat, self.lon, self.cc, self.laender = starts, ends, lat, lon, cc, laender

    def __len__(self):
        return len(self.starts)

    def lookup(self, ip):
        """(Breite, Laenge, Land) oder None (unbekannt, privat, IPv6)."""
        try:
            n = _ip_int(ip)
        except ValueError:
            return None
        if n is None:
            return None
        i = bisect.bisect_right(self.starts, n) - 1
        if i < 0 or n > self.ends[i]:
            return None
        return self.lat[i] / 10.0, self.lon[i] / 10.0, self.laender[self.cc[i]]

    # ------------------------------------------------------------------ Datei
    @classmethod
    def load(cls, path):
        """Liest die Datei Feld fuer Feld (array.fromfile), ohne sie vorher als Ganzes im Speicher zu halten: der Verbrauch bleibt bei der Dateigroesse."""
        head = struct.calcsize("<IIHB")
        with open(path, "rb") as f:
            raw = f.read(4 + head)
            if len(raw) < 4 + head or raw[:4] != MAGIC:
                raise ValueError("keine Ortungsdatei")
            ver, n, nl, order = struct.unpack_from("<IIHB", raw, 4)
            if ver != VERSION:
                raise ValueError("Ortungsdatei Version %d unbekannt" % ver)
            if order != (0 if sys.byteorder == "little" else 1):
                raise ValueError("Ortungsdatei mit anderer Byte-Reihenfolge")
            lab = f.read(2 * nl)
            if len(lab) != 2 * nl:
                raise ValueError("Ortungsdatei unvollstaendig")
            laender = [lab[2 * i:2 * i + 2].decode("ascii") for i in range(nl)]
            cols = []
            for code in ("I", "I", "h", "h", "H"):
                a = array.array(code)
                if a.itemsize not in (2, 4):
                    raise ValueError("Ortungsdatei: unerwartete Feldgroesse")
                try:
                    a.fromfile(f, n)
                except EOFError:
                    raise ValueError("Ortungsdatei unvollstaendig") from None
                cols.append(a)
        return cls(*cols, laender)

    def save(self, path):
        with open(path, "wb") as f:
            f.write(MAGIC + struct.pack("<IIHB", VERSION, len(self.starts), len(self.laender), 0 if sys.byteorder == "little" else 1))
            for c in self.laender:
                f.write(c.encode("ascii")[:2].ljust(2, b"?"))
            for a in (self.starts, self.ends, self.lat, self.lon, self.cc):
                f.write(a.tobytes())


def build(rows, raster=0.5):
    """rows: Iterable von (Anfang, Ende, Land, Breite, Laenge) als Text; nur IPv4. Gibt ein GeoV4 zurueck."""
    laender, idx = [], {}
    out = []   # [start, ende, lat10, lon10, cc]
    for s, e, cc, la, lo in rows:
        if ":" in s:
            continue
        try:
            a, b, y, x = int(ipaddress.ip_address(s)), int(ipaddress.ip_address(e)), float(la), float(lo)
        except ValueError:
            continue
        cc = (cc or "??")[:2].upper()
        if cc in ("ZZ", "??") or (y == 0 and x == 0):
            continue   # DB-IP kennzeichnet Unbekanntes mit "ZZ" und 0/0: keine Punkte mitten im Atlantik
        if cc not in idx:
            idx[cc] = len(laender)
            laender.append(cc)
        y10, x10 = int(round(round(y / raster) * raster * 10)), int(round(round(x / raster) * raster * 10))
        if out and out[-1][1] + 1 == a and out[-1][2:] == [y10, x10, idx[cc]]:
            out[-1][1] = b   # gleicher Ort, nahtlos: zusammenfassen
        else:
            out.append([a, b, y10, x10, idx[cc]])
    out.sort(key=lambda r: r[0])
    cols = list(zip(*out)) if out else [(), (), (), (), ()]
    return GeoV4(array.array("I", cols[0]), array.array("I", cols[1]), array.array("h", cols[2]), array.array("h", cols[3]), array.array("H", cols[4]), laender)


def read_dbip_csv(path):
    """DB-IP City Lite: start_ip,end_ip,continent,country,stateprov,city,latitude,longitude (auch .gz)."""
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", newline="") as f:
        for r in csv.reader(f):
            if len(r) >= 8 and ":" not in r[0]:
                yield r[0], r[1], r[3], r[6], r[7]


def main(argv=None):
    argv = argv or sys.argv[1:]
    if len(argv) == 3 and argv[0] == "bauen":
        g = build(read_dbip_csv(argv[1]))
        g.save(argv[2])
        print("%s: %d Bereiche, %d Laender" % (argv[2], len(g), len(g.laender)))
        return 0
    if len(argv) == 3 and argv[0] == "suche":
        print(GeoV4.load(argv[1]).lookup(argv[2]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
