"""Waechter: Quellen im Internet (KEV, EPSS, GitHub, OSV, endoflife, Ubuntu, CVE-Liste, NVIDIA, BSI, AVM).

Alle Abrufe laufen ueber Feeds.get(): mit Zwischenspeicher auf Platte (alte Daten bleiben bei Fehlern nutzbar) und einer
Datenschutz-Sperre: Anfragen, die eine private Adresse oder einen Hostnamen aus dem Heimnetz enthalten, werden nie gesendet.
An die Quellen gehen nur oeffentliche Paketnamen, Versionen und CVE-Kennungen.
"""
import csv
import gzip
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import guard_ugos as U
from guard_lib import WID_ID, parse_csaf

UA = "lagebild-waechter/1 (privates Netz; lesend)"
PRIVATE = re.compile(r"(?<![\d.])(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|127\.\d{1,3}\.\d{1,3}\.\d{1,3}|169\.254\.\d{1,3}\.\d{1,3})(?![\d.])")
_PRIVATE_HOST_BASE = r"\.local\b|\.lan\b|\.fritz\.box|\blocalhost\b"   # weitere Rechnernamen des Standorts: guard.private_hosts in der Konfiguration
PRIVATE_HOST = re.compile("(" + _PRIVATE_HOST_BASE + ")", re.I)


def configure(user_agent=None, private_hosts=None):
    """Standort-Einstellungen (`guard.user_agent`, `guard.private_hosts` in der Konfiguration): Kennung der Abrufe und zusaetzliche Namen
    (Rechnernamen des Standorts), die nie nach aussen gehen duerfen. Wiederholte Aufrufe ersetzen die Liste, sie haengen nichts an."""
    global UA, PRIVATE_HOST
    if user_agent:
        UA = user_agent
    # Eintrag mit '*' am Ende = Namensanfang (z. B. "morenb*" trifft MORENB140), sonst der ganze Name
    extra = "".join((r"|\b%s\w*" % re.escape(h[:-1])) if h.endswith("*") else (r"|\b%s\b" % re.escape(h)) for h in (private_hosts or []) if h)
    PRIVATE_HOST = re.compile("(" + _PRIVATE_HOST_BASE + extra + ")", re.I)


class PrivacyError(Exception):
    pass


def external_ok(url, data=None, body_ips=True):
    """body_ips=False: Paketversionen sehen oft aus wie IP-Adressen (10.2.1.4); im Body zaehlen dann nur Hostnamen des Heimnetzes."""
    body = data.decode("utf-8", "replace") if isinstance(data, (bytes, bytearray)) else str(data or "")
    if PRIVATE.search(url) or PRIVATE_HOST.search(url + body) or (body_ips and PRIVATE.search(body)):
        raise PrivacyError("Anfrage mit privater Adresse oder Hostnamen blockiert")
    if not url.startswith("https://"):
        raise PrivacyError("nur https nach aussen")
    return True


def urllib_http(url, data=None, headers=None, timeout=60):
    req = urllib.request.Request(url, data=data, headers=dict({"User-Agent": UA}, **(headers or {})))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def read_file(path):
    with open(path, "rb") as f:
        return f.read()


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9_.\-]", "_", s)[:120]


class Feeds:
    def __init__(self, http=urllib_http, cache_dir="/tmp/guard_cache", clock=time.time):
        self.http, self.dir, self.clock = http, cache_dir, clock
        os.makedirs(os.path.join(cache_dir, "osv"), exist_ok=True)
        self.status = {}   # Quelle -> {"ok": Zeit, "fehler": Text, "alter_s": ...}
        self.fresh = set()   # Dateinamen, die in diesem Lauf trotz Zwischenspeicher neu geholt werden (Knopf "Jetzt prüfen"); sonst leer

    # ---------------------------------------------------------------- Grundabruf
    def get(self, url, name, max_age, data=None, headers=None, timeout=60, source=None):
        external_ok(url, data)
        path = os.path.join(self.dir, name)
        src = source or name
        if os.path.exists(path) and self.clock() - os.path.getmtime(path) < max_age and name not in self.fresh:
            self.status.setdefault(src, {"ok": os.path.getmtime(path), "fehler": None})
            return read_file(path)
        last = None
        for i in range(3):
            try:
                body = self.http(url, data, headers, timeout)
                with open(path, "wb") as f:
                    f.write(body)
                self.status[src] = {"ok": self.clock(), "fehler": None}
                return body
            except urllib.error.HTTPError as e:
                last = "HTTP %s" % e.code
                if e.code == 404:
                    break
                if e.code in (403, 429, 503) and self.http is urllib_http:
                    time.sleep(2 * (i + 1))
            except Exception as e:  # noqa: BLE001
                last = type(e).__name__
        st = self.status.get(src, {})
        self.status[src] = {"ok": st.get("ok") or (os.path.getmtime(path) if os.path.exists(path) else None), "fehler": last}
        if os.path.exists(path):
            return read_file(path)   # veraltete Daten sind besser als keine
        raise RuntimeError("%s: %s" % (src, last))

    def getj(self, url, name, max_age, **kw):
        return json.loads(self.get(url, name, max_age, **kw).decode("utf-8", "replace"))

    def failed(self, source):
        return (self.status.get(source) or {}).get("fehler")

    # ---------------------------------------------------------------- Quellen
    def kev(self):
        d = self.getj("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", "kev.json", 3600, source="CISA KEV")
        return {v["cveID"]: v for v in d.get("vulnerabilities", [])}, d.get("dateReleased", "")

    def epss(self, cves):
        """EPSS nur fuer die gefragten CVEs (die Datei hat 400.000 Zeilen; sie wird gelesen, nicht gehalten)."""
        need = set(cves)
        out = {}
        if not need:
            return out
        raw = self.get("https://epss.empiricalsecurity.com/epss_scores-current.csv.gz", "epss.csv.gz", 12 * 3600, timeout=120, source="EPSS")
        with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8", errors="replace") as f:
            for row in csv.reader(l for l in f if not l.startswith("#")):
                if len(row) >= 3 and row[0] in need:
                    try:
                        out[row[0]] = (float(row[1]), float(row[2]))
                    except ValueError:
                        pass
        return out

    def gh_adv(self, repo):
        try:
            d = self.getj("https://api.github.com/repos/%s/security-advisories?per_page=100" % repo, "ghsa_" + safe_name(repo) + ".json", 6 * 3600,
                          headers={"Accept": "application/vnd.github+json"}, source="GitHub-Advisories")
        except Exception:  # noqa: BLE001
            return None
        return d if isinstance(d, list) else None

    def gh_latest(self, repo):
        try:
            t = self.get("https://github.com/%s/releases.atom" % repo, "atom_" + safe_name(repo) + ".xml", 6 * 3600, source="GitHub-Releases").decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
        for title in re.findall(r"<entry>.*?<title>([^<]*)</title>", t, re.S):
            # Vorabversionen ueberspringen; "\d[ab]\d" faengt die PEP-440-Schreibweise ab (Home Assistant: 2026.12.0b2),
            # die sonst als fertige Version 2026.12.0 gelesen wuerde ("Update verfuegbar" Tage vor dem Release)
            if re.search(r"(rc|beta|alpha|pre|nightly|dev|snapshot|\d[ab]\d)", title, re.I):
                continue
            m = re.search(r"(\d+(?:\.\d+)+)", title)
            if m:
                return m.group(1), title.strip()
        return None

    def osv_batch(self, queries):
        """queries: [(Oekosystem, Name, Version)] -> [[vuln-id, ...]]"""
        res = [[] for _ in queries]
        todo = [(i, q, None) for i, q in enumerate(queries)]
        while todo:
            chunk, todo = todo[:900], todo[900:]
            body = {"queries": []}
            for _i, (eco, name, ver), tok in chunk:
                q = {"package": {"name": name, "ecosystem": eco}, "version": ver}
                if tok:
                    q["page_token"] = tok
                body["queries"].append(q)
            data = json.dumps(body).encode()
            external_ok("https://api.osv.dev/v1/querybatch", data, body_ips=False)
            out = None
            for attempt in range(3):
                try:
                    out = json.loads(self.http("https://api.osv.dev/v1/querybatch", data, {"Content-Type": "application/json"}, 120))
                    self.status["OSV"] = {"ok": self.clock(), "fehler": None}
                    break
                except Exception as e:  # noqa: BLE001
                    self.status["OSV"] = {"ok": (self.status.get("OSV") or {}).get("ok"), "fehler": type(e).__name__}
                    if attempt == 2:
                        raise
            for (i, q, _tok), r in zip(chunk, out["results"]):
                res[i] += [v["id"] for v in r.get("vulns", [])]
                if r.get("next_page_token"):
                    todo.append((i, q, r["next_page_token"]))
        return res

    def osv_record(self, vid):
        try:
            return self.getj("https://api.osv.dev/v1/vulns/" + vid, os.path.join("osv", safe_name(vid) + ".json"), 24 * 3600, source="OSV-Datensaetze")
        except Exception:  # noqa: BLE001
            return None

    def eol(self, slug):
        try:
            return self.getj("https://endoflife.date/api/v1/products/%s/" % slug, "eol_%s.json" % safe_name(slug), 24 * 3600, source="endoflife.date")["result"]
        except Exception:  # noqa: BLE001
            return None

    def ubuntu_cve(self, cve):
        try:
            return self.getj("https://ubuntu.com/security/cves/%s.json" % cve, "ubuntu_%s.json" % cve, 12 * 3600, source="Ubuntu-Sicherheit")
        except Exception:  # noqa: BLE001
            return None

    def cve_record(self, cve):
        y, n = cve.split("-")[1:3]
        try:
            return self.getj("https://raw.githubusercontent.com/CVEProject/cvelistV5/main/cves/%s/%sxxx/%s.json" % (y, int(n) // 1000, cve), "cve_%s.json" % cve, 12 * 3600,
                             source="CVE-Liste")
        except Exception:  # noqa: BLE001
            return None

    def ubuntu_kernel_critical(self, limit=30):
        """Neueste Ubuntu-CVEs mit Prioritaet 'critical' zum Quellpaket linux (inkl. Status je Kernel-Paket und Release)."""
        memo = getattr(self, "_kc", None)
        if memo and self.clock() - memo[0] < 600:
            return memo[1]
        out = []
        try:
            for page in range(max(1, (limit + 19) // 20)):   # die API erlaubt hoechstens 20 je Seite
                out += self.getj("https://ubuntu.com/security/cves.json?package=linux&priority=critical&limit=20&offset=%d&order=newest" % (20 * page),
                                 "ubuntu_kernel_critical_%d.json" % page, 12 * 3600, source="Ubuntu-Sicherheit", timeout=120).get("cves", [])
        except Exception:  # noqa: BLE001
            if not out:
                return None
        self._kc = (self.clock(), out)
        return out

    def nvidia_rows(self):
        try:
            t = self.get("https://raw.githubusercontent.com/NVIDIA/product-security/main/%s/CVE_index.csv" % time.strftime("%Y", time.gmtime(self.clock())), "nvidia.csv",
                         12 * 3600, source="NVIDIA-Bulletins").decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
        return list(csv.DictReader(io.StringIO(t), delimiter=";"))

    def wid_items(self):
        try:
            t = self.get("https://wid.cert-bund.de/content/public/securityAdvisory/rss", "wid.xml", 3600, source="BSI WID")
        except Exception:  # noqa: BLE001
            return None
        out = []
        try:
            for it in ET.fromstring(t).iter("item"):
                out.append({"title": (it.findtext("title") or "").strip(), "link": (it.findtext("link") or "").strip(), "pub": (it.findtext("pubDate") or "").strip(),
                            "cat": (it.findtext("category") or "").strip()})
        except ET.ParseError:
            return None
        return out

    def wid_remember(self, rows, keep_s=30 * 86400):
        """Merkt BSI-Meldungen, die zum Bestand passen, ueber den kurzen RSS-Feed hinaus (er haelt nur die letzten ~250 Eintraege, oft nur wenige Stunden).
        rows: [{'id', 'title', 'link', 'pub', 'kw'}] -> alle gemerkten Meldungen der letzten keep_s Sekunden (Liste von Woerterbuechern mit 'id')."""
        path = os.path.join(self.dir, "wid_seen.json")
        try:
            with open(path, encoding="utf-8") as f:
                seen = json.load(f)
        except (OSError, ValueError):
            seen = {}
        if not isinstance(seen, dict):
            seen = {}
        now = self.clock()
        for r in rows:
            old = seen.get(r["id"]) if isinstance(seen.get(r["id"]), dict) else {}
            seen[r["id"]] = {"title": r["title"], "link": r["link"], "pub": r["pub"], "kw": r["kw"], "first": old.get("first", now), "last": now}
        seen = {k: v for k, v in seen.items() if isinstance(v, dict) and now - v.get("last", 0) <= keep_s}
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(seen, f, ensure_ascii=False)
            os.replace(tmp, path)
        except OSError:
            pass
        return [dict(v, id=k) for k, v in sorted(seen.items())]

    def wid_csaf(self, wid_id):
        """Einzelheiten einer BSI-Meldung (CVE-Liste, betroffene Produkte und Versionsgrenzen) aus dem CSAF-Dokument; None, wenn nicht lesbar."""
        m = WID_ID.search(wid_id or "")
        if not m:
            return None
        y, n = m.groups()
        try:
            d = self.getj("https://wid.cert-bund.de/.well-known/csaf/white/%s/wid-sec-w-%s-%s.json" % (y, y, n), "wid_csaf_%s_%s.json" % (y, n), 12 * 3600, source="BSI WID (Details)")
            return parse_csaf(d)
        except Exception:  # noqa: BLE001
            return None

    def composer_version(self, repo, tag, package):
        """Version eines PHP-Pakets (z. B. laravel/framework) aus der composer.lock der Veroeffentlichung (oeffentlich, je Tag unveraenderlich)."""
        try:
            d = self.getj("https://raw.githubusercontent.com/%s/%s/composer.lock" % (repo, tag), "composer_%s_%s.json" % (safe_name(repo), safe_name(tag)), 7 * 86400, timeout=120,
                          source="GitHub (composer.lock)")
        except Exception:  # noqa: BLE001
            return None
        for p in d.get("packages") or []:
            if p.get("name") == package:
                return str(p.get("version") or "").lstrip("v") or None
        return None

    def avm_latest(self, slug="fritzbox-7530-ax"):
        try:
            t = self.get("https://download.avm.de/fritzbox/%s/deutschland/fritz.os/info_de.txt" % slug, "avm_%s.txt" % slug, 6 * 3600, source="AVM").decode("latin-1")
        except Exception:  # noqa: BLE001
            return None
        v = re.search(r"Version:\s*FRITZ!OS\s*([\d.]+)", t)
        d = re.search(r"Release-Datum:\s*([\d.]+)", t)
        return {"version": v.group(1) if v else None, "datum": d.group(1) if d else None}

    UGOS_URL = "https://ugreen-forum.de/article/26-ugreen-ugos-pro-firmware-versions-overview/"

    def ugos_latest(self):
        """Neueste UGOS-Pro-Firmware (DH/DXP/iDX-Serie) aus der oeffentlichen Versionsuebersicht des UGREEN-Forums.
        -> {'version': '1.21.1.0016', 'datum': '5 November 2026'} oder None, wenn die Seite nicht lesbar oder nicht erkennbar ist."""
        try:
            raw = self.get(self.UGOS_URL, "ugos_versionen.html", 6 * 3600, source="UGREEN (UGOS)").decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
        txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)))
        m = re.search(r"Latest version:\s*UGOS Pro\s+(\d+(?:\.\d+){3})\s*\(([^)]{3,40})\)", txt)
        if m:
            return {"version": m.group(1), "datum": m.group(2).strip()}
        vs = re.findall(r"\b1\.\d{1,2}\.\d{1,2}\.\d{3,4}\b", txt)
        if not vs:
            return None
        best = max(vs, key=lambda v: tuple(int(x) for x in v.split(".")))
        return {"version": best, "datum": None}

    def ugos_releases(self):
        """Alle in der Versionsuebersicht des UGREEN-Forums gefuehrten UGOS-Pro-Veroeffentlichungen (neueste zuerst) oder None."""
        try:
            raw = self.get(self.UGOS_URL, "ugos_versionen.html", 6 * 3600, source="UGREEN (UGOS)").decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
        return U.parse_overview(raw) or None

    def ugos_thread(self, url):
        """Erster Beitrag des Release-Threads im Forum (Version, Datum, behobene CVE, Text) oder None. Nur Adressen des Forums."""
        if not url or not url.startswith("https://ugreen-forum.de/forum/thread/"):
            return None
        try:
            raw = self.get(url, "ugos_thread_%s.html" % safe_name(url.rstrip("/").rsplit("/", 1)[-1]), 12 * 3600, source="UGREEN-Forum").decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
        return U.parse_thread(raw)

    UGOS_KC = "https://api.ugnas.com/api/system/knowledge_center/sa/base"   # dieselbe anonyme Schnittstelle, aus der die Seite support.ugnas.com ihre Artikel laedt
    UGOS_NOTES_CATALOG = "j4i7CL"                                           # Katalog "System Update Notes" des Wissenscenters

    def ugos_official(self):
        """Offizielle monatliche 'System Update Notes' des UGREEN-Wissenscenters (die zwei juengsten Artikel): [{'titel', 'stand', 'firmware', 'cves', 'text', 'url', ...}] oder None.
        Anonyme Abfrage mit der ehrlichen Kennung des Waechters (keine vorgetaeuschte Herkunft); beide Aufrufe sind Lesezugriffe."""
        q = urllib.parse.urlencode({"keywords": "Update Notes", "language": "en-US", "currentPage": 0, "size": 30, "strategy": "precision", "clientType": "PC", "code": self.UGOS_NOTES_CATALOG})
        try:
            arts = U.parse_notes_search(self.getj(self.UGOS_KC + "/search?" + q, "ugos_kc_search.json", 6 * 3600, source="UGREEN (Wissenscenter)"))
        except Exception:  # noqa: BLE001
            return None
        out = []
        for a in arts[:2]:
            try:
                d = self.getj(self.UGOS_KC + "/article/info?" + urllib.parse.urlencode({"articleInfoId": a["articleInfoId"], "clientType": "PC", "language": "en-US"}),
                              "ugos_kc_%s.json" % safe_name(a["articleInfoId"]), 24 * 3600, source="UGREEN (Wissenscenter)")
            except Exception:  # noqa: BLE001
                continue
            p = U.parse_notes_article(d)
            if p:
                out.append(dict(a, **p, url="https://support.ugnas.com/detail/article/en-US/%s" % a["articleInfoId"]))
        return out or None

    def prune(self, max_age=30 * 86400):
        now = self.clock()
        for root, _dirs, files in os.walk(self.dir):
            for f in files:
                p = os.path.join(root, f)
                try:
                    if now - os.path.getmtime(p) > max_age:
                        os.remove(p)
                except OSError:
                    pass
