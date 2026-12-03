"""Angriffsflaeche im Heimnetz: Soll-Ist-Abgleich und Anmeldepruefung (Stufe A der Sicherheits-Ausbaustufen).

Zwei Fragen, beide ohne Modell:
  1. Soll-Ist: Laeuft im Heimnetz nur das, was in `soll.json` steht? Ein offener Port ausserhalb der Liste ist ein Befund,
     ein Dienst, der abgeschaltet sein soll, ebenso.
  2. Anmeldung: Verlangt ein Dienst, der eine Anmeldung verlangen soll, auch eine? Dafuer genuegt ein einziger GET ohne
     Zugangsdaten. 401/403 oder die Umleitung auf eine Anmeldeseite heisst "geschuetzt", eine Antwort ohne Hinweis auf
     eine Anmeldung heisst "offen", eine Umleitung auf eine Einrichtungsseite (Konto anlegen) heisst "Einrichtung offen".

Grenzen, bewusst eng gehalten (der Scanner kennt dieselbe Linie: nur Verbindungsaufbau; hier kommt genau ein GET dazu):
  * nur GET, nie POST; keine Zugangsdaten, keine Standardkennwoerter, kein Versuch anzumelden, keine Cookies;
  * nur Ziele aus der Soll-Datei, und nur im Heimnetz der Konfiguration (`scan.subnet`); andere Adressen werden verworfen;
  * Umleitungen folgt die Pruefung selbst (hoechstens 2, nur auf dieselbe Adresse); die Antwort wird nicht gespeichert,
    nur die Einstufung und ein kurzer Beleg;
  * ohne Beleg kein Befund: eine Antwort, die sich nicht einordnen laesst, ist "unklar" und erzeugt keine Meldung.
Das Modell sieht von hier nur fertige Messpunkte (Befunde), keine Antworten der Dienste.
"""
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPSConnection

from common import clean_text, fact, fmt_dauer

UA = "Lagebild-Angriffsflaechenpruefung/1 (nur lesend, ein GET ohne Zugangsdaten)"
ERWARTET = {"anmeldung", "offen", "aus", "dienst", "schluessel"}
ERWARTET_TEXT = {"anmeldung": "Anmeldung nötig", "offen": "bewusst offen", "aus": "abgeschaltet", "dienst": "bekannter Dienst", "schluessel": "nur Schlüssel"}
MAX_BODY = 65536
MAX_HOPS = 2

SETUP_URL = re.compile(r"(onboard|setup|install|register|signup|sign-up|first[-_]?run|wizard|welcome|create[-_]?admin|initial)", re.I)
LOGIN_URL = re.compile(r"(login|log-in|signin|sign-in|sign_in|auth|sso|oauth|saml|session/new)", re.I)
PASSWORD_FIELD = re.compile(rb"type\s*=\s*[\"']?password", re.I)
SETUP_WORDS = re.compile(rb"(create (the |your )?(first )?(admin|administrator|account)|ersteinrichtung|first[- ]time setup|onboarding|"
                         rb"set up (your )?admin|(admin|administrator)[- ]konto (erstellen|anlegen)|konto erstellen)", re.I)
LOGIN_TITLE = re.compile(rb"<title[^>]*>[^<]*(sign[ -]?in|log[ -]?in|anmeld|einlogg|login)[^<]*</title>", re.I)


def ip_ok(ip, subnet):
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private and a in ipaddress.ip_network(subnet)
    except ValueError:
        return False


# ---------------------------------------------------------------------------- Netzzugriff (austauschbar fuer Tests)
def http_get(ip, port, tls, path, timeout=4.0):
    """Ein einziger GET ohne Anmeldedaten. Rueckgabe (status, {kopf: wert}, body-Bytes); wirft OSError/HTTPException."""
    if tls:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE   # Heimnetz-Geraete haben meist selbst signierte Zertifikate; es geht um die Anmeldung, nicht um Vertrauen
        conn = HTTPSConnection(ip, port, timeout=timeout, context=ctx)
    else:
        conn = HTTPConnection(ip, port, timeout=timeout)
    try:
        conn.request("GET", path, headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.5", "Connection": "close"})
        r = conn.getresponse()
        body = r.read(MAX_BODY)
        return r.status, {k.lower(): v for k, v in r.getheaders()}, body
    finally:
        conn.close()


def tcp_open(ip, port, timeout=1.5):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((ip, port)) == 0
    except OSError:
        return False
    finally:
        s.close()


# ---------------------------------------------------------------------------- Einstufung einer Antwort
def _dotted(obj, path):
    for k in path.split("."):
        if not isinstance(obj, dict) or k not in obj:
            return None
        obj = obj[k]
    return obj


def classify(status, headers, body, spec, final_path="/"):
    """(ist, beleg) fuer eine einzelne Antwort. ist: anmeldung | offen | einrichtung_offen | unklar."""
    spec = spec or {}
    auth_status = spec.get("anmeldung_status") or [401, 403]
    if status in auth_status:
        www = " (" + clean_text(headers.get("www-authenticate", ""), 40) + ")" if headers.get("www-authenticate") else ""
        return "anmeldung", "HTTP %d%s" % (status, www)
    if not 200 <= status < 300:
        return "unklar", "HTTP %d" % status
    if spec.get("json_wahr") or spec.get("json_anmeldung"):
        try:
            data = json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            data = None
        if data is not None:
            for key in spec.get("json_wahr") or []:
                if _dotted(data, key):
                    return "einrichtung_offen", 'Antwort meldet "%s": true' % key
            # Keine Einrichtungs-/Registrierungsmarke gesetzt: meldet der Dienst selbst, dass er eine Anmeldung verlangt
            # (Open WebUI: features.auth), ist er geschuetzt. Nur ein echtes true zaehlt, nie ein Text oder eine Zahl.
            for key in spec.get("json_anmeldung") or []:
                if _dotted(data, key) is True:
                    return "anmeldung", 'Antwort meldet "%s": true, Registrierung und Ersteinrichtung sind zu' % key
    has_pw = bool(PASSWORD_FIELD.search(body))
    if has_pw and SETUP_WORDS.search(body):
        return "einrichtung_offen", "Seite bietet das Anlegen eines Kontos an"
    if has_pw:
        return "anmeldung", "Anmeldeseite mit Kennwortfeld"
    if LOGIN_TITLE.search(body):
        return "anmeldung", "Anmeldeseite (Titel)"
    if spec.get("spa"):
        return "unklar", "HTTP %d, Seite lädt; ob der Browser eine Anmeldung zeigt, lässt sich so nicht prüfen" % status
    return "offen", "HTTP %d ohne Hinweis auf eine Anmeldung" % status


def classify_redirect(location):
    """Einstufung allein aus dem Ziel einer Umleitung, sonst None (dann wird der Umleitung gefolgt)."""
    loc = urllib.parse.urlparse(location or "")
    target = (loc.path or "") + ("?" + loc.query if loc.query else "")
    if SETUP_URL.search(target):
        return "einrichtung_offen", "Umleitung auf %s" % clean_text(target, 60)
    if LOGIN_URL.search(target):
        return "anmeldung", "Umleitung auf %s" % clean_text(target, 60)
    return None


def probe_service(ip, port, spec, fetch=http_get, timeout=4.0):
    """Pruefung eines Webdienstes. Rueckgabe {"ist": ..., "beleg": ..., "status": int|None}."""
    path = spec.get("pfad") or "/"
    tls = bool(spec.get("https"))
    cur_port, trail = port, []
    for hop in range(MAX_HOPS + 1):
        try:
            status, headers, body = fetch(ip, cur_port, tls, path, timeout)
        except ConnectionRefusedError:
            return {"ist": "nicht_erreichbar", "beleg": "Verbindung abgelehnt", "status": None}
        except (socket.timeout, TimeoutError):
            return {"ist": "unklar", "beleg": "keine Antwort in %d s" % timeout, "status": None}
        except (OSError, ssl.SSLError, ValueError) as e:
            return {"ist": "unklar", "beleg": "keine verwertbare Antwort (%s)" % type(e).__name__, "status": None}
        except Exception as e:  # noqa: BLE001  (z. B. http.client.HTTPException bei Nicht-HTTP-Diensten)
            return {"ist": "unklar", "beleg": "keine verwertbare Antwort (%s)" % type(e).__name__, "status": None}
        trail.append("GET %s %d" % (clean_text(path, 40), status))
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            loc = headers["location"]
            ist = classify_redirect(loc)
            if ist:
                return {"ist": ist[0], "beleg": "%s, %s" % (trail[-1], ist[1]), "status": status}
            u = urllib.parse.urlparse(loc)
            if hop >= MAX_HOPS or (u.hostname and u.hostname != ip):
                return {"ist": "unklar", "beleg": "%s, Umleitung auf %s" % (trail[-1], clean_text(loc, 60)), "status": status}
            if u.scheme in ("http", "https"):
                tls = u.scheme == "https"
                cur_port = u.port or (443 if tls else 80)
            path = (u.path or "/") + ("?" + u.query if u.query else "")
            continue
        ist, beleg = classify(status, headers, body, spec, path)
        if len(trail) > 1:
            beleg = " → ".join(trail[:-1] + ["GET %s: %s" % (clean_text(path, 40), beleg)])
        return {"ist": ist, "beleg": clean_text(beleg, 200), "status": status}
    return {"ist": "unklar", "beleg": "zu viele Umleitungen", "status": None}


def ports_from_inventory(snaps, addr_of):
    """Offene Ports je Adresse aus dem Abschnitt LISTEN der Bestandsaufnahmen (`ss -tln` der Messagenten): ({adresse: [ports]}, aeltester Zeitstempel).
    Das ist die Port-Quelle ohne Netz-Scan (Buero). Gezaehlt wird, was ueber das Netz erreichbar sein kann: Jokeradresse (0.0.0.0, [::], *) oder die
    eigene Adresse des Rechners; Loopback und andere Schnittstellen (Docker-Bruecken) nicht. Eine Aufnahme ohne LISTEN-Abschnitt (alt) heisst
    'nicht bekannt', nicht 'keine Ports'. Gezeigt wird, was auf dem Rechner lauscht, nicht, was eine Firewall davon durchlaesst."""
    ports, ts = {}, None
    for key, h in (snaps or {}).items():
        addr = addr_of.get(key)
        if not addr or not h.get("listen"):
            continue
        found = set()
        for ln in h["listen"]:
            host, _, port = ln.rpartition(":")
            if not port.isdigit():
                continue
            host = host.strip("[]").split("%")[0]
            if host in ("0.0.0.0", "::", "*", addr):
                found.add(int(port))
        ports[addr] = sorted(found)
        ts = h["ts"] if ts is None else min(ts, h["ts"])
    return ports, ts or 0


# ---------------------------------------------------------------------------- Soll-Datei

def _num(v, lo, hi, default):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return x if lo <= x <= hi else default


def load_karte(raw, subnet, fehler):
    """Daten der Angriffskarte aus der Soll-Datei (Abschnitt `karte`): Heimat, Gegenstellen im Internet, Wege von aussen,
    zusaetzliche Geraete, Schluessel-Vertrauen. Ungueltiges wird verworfen und gemeldet."""
    k = raw.get("karte") or {}
    h = k.get("heimat") or {}
    out = {"heimat": {"lon": _num(h.get("lon"), -180, 180, 10.45), "lat": _num(h.get("lat"), -90, 90, 51.17)},
           "netzwort": clean_text(k.get("netzwort") or "Heimnetz", 20), "netz_flach": k.get("netz_flach") is not False,   # Heim: flach (Landkarte); Buero: ungemessen
           "gegenstellen": [], "aussen": [], "geraete_extra": [], "schluessel": [], "knoten": []}
    for n in (k.get("knoten") or [])[:12]:   # Geraeteknoten der Karte; ohne Angabe gilt die feste Heim-Liste der Seite (karte.js)
        ips = [a for a in (n.get("ips") or []) if ip_ok(a, subnet)][:4]
        nid = str(n.get("id") or "")
        if not re.fullmatch(r"[a-z0-9_-]{1,20}", nid) or (n.get("ips") and not ips):
            fehler.append("Karte: Knoten ohne gültige Kennung oder Adresse")
            continue
        out["knoten"].append({"id": nid, "ips": ips, "name": clean_text(n.get("name") or nid, 30), "sub": clean_text(n.get("sub"), 40),
                              "ic": n.get("ic") if re.fullmatch(r"[a-z0-9]{1,12}", str(n.get("ic") or "")) else "dot",
                              "hue": int(_num(n.get("hue"), 0, 360, 215)), "fx": _num(n.get("fx"), 0.04, 0.96, 0.5), "fy": _num(n.get("fy"), 0.05, 0.97, 0.5),
                              "from": clean_text(n.get("from") or "Von " + clean_text(n.get("name") or nid, 30), 50)})
    for g in (k.get("gegenstellen") or [])[:8]:
        try:
            lon, lat = float(g["lon"]), float(g["lat"])
        except (KeyError, TypeError, ValueError):
            fehler.append("Karte: Gegenstelle ohne gültige Lage")
            continue
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            fehler.append("Karte: Gegenstelle außerhalb der Weltkarte")
            continue
        out["gegenstellen"].append({"name": clean_text(g.get("name") or "?", 40), "sub": clean_text(g.get("sub"), 40), "lon": lon, "lat": lat,
                                    "richtung": "beide" if g.get("richtung") == "beide" else "ein", "lage": g.get("lage") if g.get("lage") in ("t", "b", "l", "r") else "r"})
    for a in (k.get("aussen") or [])[:6]:
        if not ip_ok(a.get("ziel"), subnet):
            fehler.append("Karte: Weg von außen mit ungültiger Adresse")
            continue
        out["aussen"].append({"ziel": a["ziel"], "weg": clean_text(a.get("weg") or "?", 40), "schutz": clean_text(a.get("schutz"), 60), "beleg": clean_text(a.get("beleg"), 100)})
    for g in (k.get("geraete_extra") or [])[:6]:
        if not ip_ok(g.get("ip"), subnet):
            fehler.append("Karte: zusätzliches Gerät mit ungültiger Adresse")
            continue
        out["geraete_extra"].append({"ip": g["ip"], "name": clean_text(g.get("name") or g["ip"], 40), "sub": clean_text(g.get("sub"), 40)})
    for s_ in (k.get("schluessel") or [])[:6]:
        auf = [x for x in (s_.get("auf") or []) if ip_ok(x, subnet)][:12]
        if not ip_ok(s_.get("von"), subnet) or not auf:
            fehler.append("Karte: Schlüssel-Eintrag ungültig")
            continue
        out["schluessel"].append({"von": s_["von"], "auf": auf, "beleg": clean_text(s_.get("beleg"), 160)})
    return out

def load_soll(path, subnet):
    """Liest und prueft die Soll-Datei. Rueckgabe (soll, fehler). Ungueltige Eintraege werden verworfen und gemeldet."""
    fehler = []
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError) as e:
        return {"stand": "", "geraete": {}, "karte": load_karte({}, subnet, [])}, ["Soll-Datei nicht lesbar: %s" % type(e).__name__]
    out = {"stand": clean_text(raw.get("stand", ""), 20), "geraete": {}, "karte": load_karte(raw, subnet, fehler)}
    for ip, g in (raw.get("geraete") or {}).items():
        if not ip_ok(ip, subnet):
            fehler.append("%s: Adresse nicht im Netz der Konfiguration, verworfen" % clean_text(ip, 40))
            continue
        dienste, seen = [], set()
        for d in g.get("dienste") or []:
            try:
                port = int(d["port"])
            except (KeyError, TypeError, ValueError):
                fehler.append("%s: Dienst ohne gültigen Port" % ip)
                continue
            erw = d.get("erwartet")
            if not 0 < port < 65536 or erw not in ERWARTET or port in seen:
                fehler.append("%s:%s: ungültig oder doppelt" % (ip, port))
                continue
            if erw == "offen" and not clean_text(d.get("grund"), 200):
                fehler.append("%s:%d: 'offen' braucht einen Grund" % (ip, port))
                continue
            seen.add(port)
            e = {"port": port, "name": clean_text(d.get("name") or "Port %d" % port, 60), "erwartet": erw,
                 "grund": clean_text(d.get("grund"), 200), "bekannt": clean_text(d.get("bekannt"), 200),
                 "schwere": d.get("schwere") if d.get("schwere") in ("hint", "warn", "crit") else "warn"}
            if d.get("web") in ("http", "https"):
                e["pruefung"] = {"https": d["web"] == "https", "pfad": d.get("pfad") if str(d.get("pfad", "")).startswith("/") else None,
                                 "spa": bool(d.get("spa")), "json_wahr": [str(k) for k in d.get("json_wahr") or []][:6],
                                 "json_anmeldung": [str(k) for k in d.get("json_anmeldung") or []][:6],
                                 "anmeldung_status": [int(s) for s in d.get("anmeldung_status") or [] if str(s).isdigit()][:6]}
            dienste.append(e)
        out["geraete"][ip] = {"name": clean_text(g.get("name") or ip, 60), "vollstaendig": bool(g.get("vollstaendig")),
                              "adressen": [a for a in g.get("auch") or [] if ip_ok(a, subnet)][:4], "dienste": dienste}
    return out, fehler


# ---------------------------------------------------------------------------- Pruefer
class Exposure:
    def __init__(self, cfg, store, soll_path=None, ports_fn=None, fetch=http_get, tcp=tcp_open, background=True):
        self.cfg, self.store, self.fetch, self.tcp, self.bg = cfg, store, fetch, tcp, background
        self.ec = cfg.get("exposure") or {}
        self.active = bool(self.ec.get("pruefung", True))   # false: nur der Port-Abgleich, keine GET-Anfragen an die Dienste
        self.nw = clean_text((cfg.get("ui") or {}).get("netzwort") or "Heimnetz", 20)
        self.subnet = cfg["scan"]["subnet"]
        self.interval = int(self.ec.get("interval_s", 1800))
        self.ports_fn = ports_fn or (lambda: ({}, 0))
        self.soll_path = soll_path or self.ec.get("soll_file") or __file__.rsplit("exposure.py", 1)[0] + "soll.json"
        self.soll, self.fehler = load_soll(self.soll_path, self.subnet)
        saved = store.kv_get("exposure:res") or {}
        self.res, self.ts = saved.get("res", {}), saved.get("ts", 0)
        self.busy = False

    # ------------------------------------------------------------------ Takt
    def update(self, now):
        """Startet bei Bedarf einen Pruefdurchlauf im Hintergrund (Standard: alle 30 Minuten)."""
        if not self.active or self.busy or not self.soll["geraete"] or now - self.ts < self.interval:
            return
        self.busy = True

        def run():
            try:
                self.run_once(now)
            except Exception:  # noqa: BLE001
                pass
            finally:
                self.busy = False
        if self.bg:
            threading.Thread(target=run, daemon=True).start()
        else:
            run()

    def run_once(self, now=None):
        """Ein Durchlauf: alle Webdienste der Soll-Liste (je ein GET) und alle Dienste, die abgeschaltet sein sollen (Verbindungsaufbau)."""
        now = now or time.time()
        jobs = []
        for ip, g in self.soll["geraete"].items():
            for d in g["dienste"]:
                if d["erwartet"] in ("anmeldung", "offen") and d.get("pruefung"):
                    jobs.append((ip, d, "web"))
                elif d["erwartet"] == "aus":
                    jobs.append((ip, d, "tcp"))

        def one(job):
            ip, d, kind = job
            try:
                if kind == "tcp":
                    ok = self.tcp(ip, d["port"])
                    return "%s:%d" % (ip, d["port"]), {"ist": "offen_port" if ok else "zu", "beleg": "Port antwortet" if ok else "Port geschlossen", "status": None}
                return "%s:%d" % (ip, d["port"]), probe_service(ip, d["port"], d["pruefung"], self.fetch)
            except Exception as e:  # noqa: BLE001
                return "%s:%d" % (ip, d["port"]), {"ist": "unklar", "beleg": "Prüfung fehlgeschlagen (%s)" % type(e).__name__, "status": None}
        with ThreadPoolExecutor(max_workers=4) as ex:
            res = dict(ex.map(one, jobs))
        t = time.time() if now is None else now
        for r in res.values():
            r["ts"] = t
        self.res, self.ts = res, t
        self.store.kv_set("exposure:res", {"ts": t, "res": res})
        return res

    # ------------------------------------------------------------------ Bewertung
    def _ports(self):
        try:
            return self.ports_fn()
        except Exception:  # noqa: BLE001
            return {}, 0

    def _bewerte(self, d, ip):
        """(status, ist, beleg, ts) fuer einen Dienst der Soll-Liste. status: ok | abweichung | unklar | fehlt | ungeprueft."""
        r = self.res.get("%s:%d" % (ip, d["port"]))
        erw = d["erwartet"]
        if erw in ("dienst", "schluessel"):
            return "ungeprueft", "ungeprueft", "keine Anmeldeprüfung möglich" if erw == "dienst" else "Anmeldeverfahren des SSH-Servers wird nicht geprüft", None
        if erw == "offen" and not d.get("pruefung"):
            return "ok", "ungeprueft", "bewusst offen, keine Prüfung hinterlegt", None
        if not r:
            return "ungeprueft", "ungeprueft", "noch nicht geprüft", None
        ist = r["ist"]
        if erw == "aus":
            return ("abweichung" if ist == "offen_port" else "ok"), ist, r["beleg"], r["ts"]
        if ist == "nicht_erreichbar":
            return "fehlt", ist, r["beleg"], r["ts"]
        if ist == "unklar":
            return "unklar", ist, r["beleg"], r["ts"]
        if erw == "offen":
            return "ok", ist, r["beleg"], r["ts"]
        return ("ok" if ist == "anmeldung" else "abweichung"), ist, r["beleg"], r["ts"]

    def facts(self, now):
        out = []
        if self.fehler:
            out.append(fact("meta:soll", "Soll-Liste des %ses" % self.nw, "hint", "%d Eintrag/Einträge fehlerhaft: %s" % (len(self.fehler), "; ".join(self.fehler[:2])),
                            src="net", group="Datenquellen", kind="meta"))
        if self.active:
            if not self.ts:
                return out
            age = now - self.ts
            stale = age > 3 * self.interval
            out.append(fact("meta:exposure", "Angriffsflächen-Prüfung", "warn" if stale else "ok",
                            ("letzte Prüfung vor %s" % fmt_dauer(age)) if stale else "aktuell", src="net", group="Datenquellen", kind="meta"))
            if stale:
                return out   # veraltete Messung: keine Befunde aus alten Antworten
            out += self._abweichungen()
        ports, pts = self._ports()
        if ports and pts and now - pts < 3 * 1800:
            for ip, g in self.soll["geraete"].items():
                if not g["vollstaendig"]:
                    continue
                known = {d["port"] for d in g["dienste"]}
                for addr in [ip] + g["adressen"]:   # ein Geraet kann mehrere Adressen haben (Jetson: Kabel und WLAN)
                    for p in sorted(set(ports.get(addr) or []) - known):
                        out.append(fact("exp:extra:%s:%d" % (addr, p), "%s: unerwarteter offener Port %d" % (g["name"] if addr == ip else "%s (%s)" % (g["name"], addr), p), "hint",
                                        "Port %d steht nicht in der Soll-Liste dieses Geräts" % p, src="net", group="Netzwerk", host="netz", kind="exposure",
                                        desc="Der Scanner sieht einen offenen Port, den die Soll-Liste nicht kennt.", tags=["angriffsflaeche"]))
        return out

    def _abweichungen(self):
        out = []
        for ip, g in self.soll["geraete"].items():
            for d in g["dienste"]:
                status, ist, beleg, _ = self._bewerte(d, ip)
                if status != "abweichung":
                    continue
                if ist == "einrichtung_offen":
                    head, desc = "Einrichtung oder Registrierung offen", "Wer die Seite zuerst öffnet, kann ein Konto anlegen"
                elif d["erwartet"] == "aus":
                    head, desc = "läuft, obwohl abgeschaltet vorgesehen", "Laut Soll-Liste darf dieser Dienst nicht erreichbar sein"
                else:
                    head, desc = "ohne Anmeldung erreichbar", "Laut Soll-Liste muss dieser Dienst eine Anmeldung verlangen"
                floor = "hint" if d["bekannt"] else d["schwere"]
                detail = "Soll: %s · %s" % (ERWARTET_TEXT[d["erwartet"]], beleg) + (" · bekannt: %s" % d["bekannt"] if d["bekannt"] else "")
                out.append(fact("exp:%s:%d" % (ip, d["port"]), "%s · %s: %s" % (g["name"], d["name"], head), floor, detail, src="net", group="Netzwerk",
                                host="netz", kind="exposure", desc=desc + ". Gemessen mit einem GET ohne Zugangsdaten.",
                                tags=["angriffsflaeche"] + (["bekannt"] if d["bekannt"] else [])))
        return out

    # ------------------------------------------------------------------ Ansicht (Detailfenster, spaeter Angriffskarte)
    def view(self, now):
        ports, pts = self._ports()
        geraete, summe = [], {"ohne_anmeldung": 0, "einrichtung_offen": 0, "geschuetzt": 0, "bewusst_offen": 0, "abweichungen": 0, "bekannte_abweichungen": 0,
                              "unklar": 0, "ungeprueft": 0, "fehlt": 0, "unerwartet": 0}
        for ip, g in self.soll["geraete"].items():
            dienste = []
            for d in g["dienste"]:
                status, ist, beleg, ts = self._bewerte(d, ip)
                if status == "abweichung":
                    summe["abweichungen"] += 1
                    summe["bekannte_abweichungen"] += 1 if d["bekannt"] else 0
                    summe["einrichtung_offen" if ist == "einrichtung_offen" else "ohne_anmeldung"] += 1
                elif status == "ok" and d["erwartet"] == "anmeldung":
                    summe["geschuetzt"] += 1
                elif status == "ok" and d["erwartet"] == "offen" and ist != "nicht_erreichbar":
                    summe["bewusst_offen"] += 1
                elif status in ("unklar", "ungeprueft", "fehlt"):
                    summe[status] += 1
                dienste.append({"port": d["port"], "name": d["name"], "soll": d["erwartet"], "soll_text": ERWARTET_TEXT[d["erwartet"]], "ist": ist, "status": status,
                                "beleg": beleg, "grund": d["grund"], "bekannt": d["bekannt"], "geprueft": ts})
            extra = []
            if g["vollstaendig"] and pts:
                known = {d["port"] for d in g["dienste"]}
                extra = sorted({p for addr in [ip] + g["adressen"] for p in (ports.get(addr) or [])} - known)
                summe["unerwartet"] += len(extra)
            geraete.append({"ip": ip, "name": g["name"], "vollstaendig": g["vollstaendig"], "dienste": dienste, "unerwartet": extra})
        return {"stand_soll": self.soll["stand"], "fehler": self.fehler[:5], "geprueft": self.ts or None, "alter_s": round(now - self.ts) if self.ts else None,
                "intervall_s": self.interval, "laeuft": self.busy, "pruefung": self.active, "summe": summe, "geraete": geraete, "karte": self.soll["karte"]}

    def summary(self, now):
        """Kurzfassung fuer die Startseite (Kachel mit kleiner Weltkarte): Zaehler, Alter, die Abweichungen und die Lage der Gegenstellen."""
        v = self.view(now)
        top = [{"geraet": g["name"], "name": d["name"], "ist": d["ist"], "bekannt": bool(d["bekannt"])}
               for g in v["geraete"] for d in g["dienste"] if d["status"] == "abweichung"]
        return {"summe": v["summe"], "geprueft": v["geprueft"], "alter_s": v["alter_s"], "stand_soll": v["stand_soll"], "abweichungen": top[:8],
                "heimat": v["karte"]["heimat"], "gegenstellen": v["karte"]["gegenstellen"]}


def main():
    """Einmaliger Durchlauf von Hand (Kalibrierung der Soll-Liste): python exposure.py [--json]"""
    import sys
    from common import load_config
    from store import Store
    cfg = load_config()
    ex = Exposure(cfg, Store(":memory:"), background=False)
    ex.run_once()
    v = ex.view(time.time())
    if "--json" in sys.argv:
        print(json.dumps(v, ensure_ascii=False, indent=1))
        return
    for g in v["geraete"]:
        print("%s  %s" % (g["ip"], g["name"]))
        for d in g["dienste"]:
            print("   %-5d %-22s Soll: %-16s Ist: %-18s %-11s %s" % (d["port"], d["name"], d["soll_text"], d["ist"], d["status"], d["beleg"]))
    print(json.dumps(v["summe"], ensure_ascii=False))
    for f in ex.fehler:
        print("Soll-Datei:", f)


if __name__ == "__main__":
    main()
