"""Weltlage: wo kommen die Angriffe der letzten Stunde her? (Karte "Was draussen los ist" im Kopf des Lagebilds)

Quelle: blocklist.de, `getlast.php?time=3600` (Adressen, die in der letzten Stunde Angriffe auf Server freiwilliger Melder ausloesten; ohne Schluessel),
nach Dienst getrennt (ssh, apache, mail, imap, sip, bots, ftp) fuer die Angriffsart. Geortet wird nur lokal (core/geoip.py, Datei ohne Abruf).
Ehrlich zu lesen: eine Stichprobe von Angriffen auf freiwillige Melder (ueberwiegend Europa), keine Weltsumme; der Ort ist ungefaehr;
es gibt keine Boegen zum Heimnetz, weil dort von aussen praktisch niemand angreift (Provider-NAT). Gespeichert werden NUR Orte (auf 0,5 Grad
gerundet), Angriffsart und Anzahl, nie eine Adresse. Anfragen nach aussen gehen ueber dieselbe Datenschutz-Sperre wie beim Waechter (nur https).
"""
import collections
import ipaddress
import threading
import time

from guard_sources import external_ok, urllib_http

BASE = "https://api.blocklist.de/getlast.php?time=3600"
DIENSTE = ("ssh", "apache", "sip", "mail", "imap", "bots", "ftp")
TYP_VON_DIENST = {"ssh": "ssh", "apache": "web", "sip": "sip", "mail": "mail", "imap": "mail", "bots": "bots", "ftp": "andere"}
REIHE = ("ssh", "web", "sip", "mail", "bots", "andere")   # Reihenfolge = Farbindex in der Oberflaeche (--wl-0 ...)
NAME = {"ssh": "SSH", "web": "Web", "sip": "Telefonie (SIP)", "mail": "Mail", "bots": "Bots", "andere": "Sonstige"}
LAND = {"CN": "China", "US": "USA", "BR": "Brasilien", "KR": "Südkorea", "IN": "Indien", "NL": "Niederlande", "FR": "Frankreich", "HK": "Hongkong",
        "RU": "Russland", "VN": "Vietnam", "DE": "Deutschland", "ID": "Indonesien", "GB": "Großbritannien", "SG": "Singapur", "TW": "Taiwan",
        "AR": "Argentinien", "TR": "Türkei", "MX": "Mexiko", "IT": "Italien", "ES": "Spanien", "TH": "Thailand", "PL": "Polen", "UA": "Ukraine",
        "ZA": "Südafrika", "BD": "Bangladesch", "PK": "Pakistan", "EG": "Ägypten", "JP": "Japan", "CA": "Kanada", "AU": "Australien", "IR": "Iran",
        "RO": "Rumänien", "BG": "Bulgarien", "SE": "Schweden", "CH": "Schweiz", "AT": "Österreich", "CZ": "Tschechien", "LT": "Litauen", "LV": "Lettland"}
QUELLE = "blocklist.de, Meldungen freiwilliger Server (überwiegend Europa); Ortung nach IP-Adresse, ungefähr"


def parse_list(text):
    """Nur oeffentliche IPv4-Adressen; alles andere (IPv6, privat, Muell) bleibt aussen."""
    out = set()
    for z in (text or "").splitlines():
        z = z.strip()
        if not z or ":" in z:
            continue
        try:
            a = ipaddress.ip_address(z)
        except ValueError:
            continue
        if a.version == 4 and a.is_global:
            out.add(z)
    return out


def verdichte(ips, je_dienst, geo):
    """-> (punkte, typen, laender, geortet): Orte auf 0,5 Grad, Angriffsart je Adresse nach fester Rangfolge."""
    punkte, typen, laender, geortet = collections.Counter(), collections.Counter(), collections.Counter(), 0
    for ip in ips:
        o = geo.lookup(ip)
        if not o:
            continue
        geortet += 1
        typ = next((TYP_VON_DIENST[d] for d in ("ssh", "apache", "sip", "mail", "imap", "bots", "ftp") if ip in je_dienst.get(d, ())), "andere")
        typen[typ] += 1
        laender[o[2]] += 1
        punkte[(round(o[1] * 2) / 2, round(o[0] * 2) / 2, REIHE.index(typ))] += 1
    return punkte, typen, laender, geortet


class Weltlage:
    def __init__(self, cfg, store, geo=None, fetch=None, clock=time.time, heimat=(10.45, 51.17), background=True, log=print):
        self.cfg = cfg.get("weltlage") or {}
        self.store, self.geo, self.clock, self.bg, self.log = store, geo, clock, background, log
        self.fetch = fetch or self._http
        self.interval = int(self.cfg.get("interval_s", 3600))
        self.pause = float(self.cfg.get("pause_s", 1.0))
        self.heimat = list(heimat)
        saved = store.kv_get("weltlage:res") or {}
        self.res, self.ts = saved.get("res"), saved.get("ts", 0)   # ts = Zeit des letzten ERFOLGREICHEN Abrufs
        self.versuch = 0.0   # Zeit des letzten Versuchs (auch ein fehlgeschlagener zaehlt, damit nicht sofort wiederholt wird)
        self.fehler = saved.get("fehler")
        self.busy = False

    @staticmethod
    def _http(url):
        external_ok(url)   # nur https, nie eine private Adresse
        return urllib_http(url, timeout=40).decode("utf-8", "replace")

    @property
    def an(self):
        return bool(self.geo) and self.cfg.get("enabled", True)

    # ------------------------------------------------------------------ Takt
    def update(self, now=None):
        """Startet bei Bedarf einen Abruf im Hintergrund (Standard stuendlich; nach einem Fehler fruehestens nach 10 Minuten wieder)."""
        now = now or self.clock()
        wait = self.interval if not self.fehler else min(self.interval, 600)
        if not self.an or self.busy or now - max(self.ts, self.versuch) < wait:
            return
        self.busy = True

        def run():
            try:
                self.run_once(now)
            except Exception as e:  # noqa: BLE001
                self.log("Weltlage-Abruf fehlgeschlagen:", type(e).__name__)
            finally:
                self.busy = False
        if self.bg:
            threading.Thread(target=run, daemon=True).start()
        else:
            run()

    def run_once(self, now=None):
        now = now or self.clock()
        self.versuch = now
        try:
            alle = parse_list(self.fetch(BASE))
        except Exception as e:  # noqa: BLE001
            self._fail(now, "Abruf: %s" % type(e).__name__)
            raise
        if not alle:
            self._fail(now, "Abruf: leere Liste")
            return None
        je_dienst, luecken = {}, []
        for d in DIENSTE:
            if self.pause:
                time.sleep(self.pause)
            try:
                je_dienst[d] = parse_list(self.fetch(BASE + "&service=" + d))
            except Exception:  # noqa: BLE001
                luecken.append(d)   # Angriffsart dieses Dienstes unbekannt -> die Adressen zaehlen als "Sonstige"
        punkte, typen, laender, geortet = verdichte(alle, je_dienst, self.geo)
        top = [[c, LAND.get(c, c), round(100 * n / geortet)] for c, n in laender.most_common(12)] if geortet else []   # Kopf zeigt die ersten 3, die Vollansicht bis zu 12
        res = {"gesamt": len(alle), "geortet": geortet, "typen": [{"id": t, "name": NAME[t], "n": typen[t]} for t in REIHE if typen[t]],
               "laender": top, "punkte": [[lon, lat, t, n] for (lon, lat, t), n in sorted(punkte.items())], "luecken": luecken}
        self.res, self.ts, self.fehler = res, now, None
        self.store.kv_set("weltlage:res", {"ts": now, "res": res, "fehler": None})
        return res

    def _fail(self, now, text):
        self.fehler = text   # alte Daten bleiben stehen (besser als keine), die Ansicht nennt den Fehler
        self.store.kv_set("weltlage:res", {"ts": self.ts, "res": self.res, "fehler": text})

    # ------------------------------------------------------------------ Ansicht
    def summary(self, now=None):
        """Fuer /api/view: gibt es etwas zu zeigen? (Reiter 'Welt' nur dann)"""
        return {"an": bool(self.an and self.res)}

    def view(self, now=None):
        now = now or self.clock()
        if not self.an:
            return {"aus": True, "grund": "keine Ortungsdatei" if not self.geo else "abgeschaltet"}
        if not self.res:
            return {"aus": False, "leer": True, "laeuft": self.busy, "fehler": self.fehler}
        r = self.res
        return {"aus": False, "leer": False, "stand": self.ts, "alter_s": round(now - self.ts), "intervall_s": self.interval, "laeuft": self.busy,
                "fehler": self.fehler, "gesamt": r["gesamt"], "geortet": r["geortet"], "typen": r["typen"], "laender": r["laender"], "punkte": r["punkte"],
                "luecken": r.get("luecken", []), "heimat": self.heimat, "quelle": QUELLE}
