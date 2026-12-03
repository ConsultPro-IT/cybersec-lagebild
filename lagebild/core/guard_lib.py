"""Waechter: gemeinsame Hilfen (Versionsvergleich, Bereichspruefung, Inventar-Auswertung). Nur Standardbibliothek."""
import functools
import json
import re


# ------------------------------------------------------------------ Versionsvergleich (dpkg-Regeln, apk angenaehert)
def _ord(c):
    if c == "~":
        return -1
    if c.isdigit():
        return 0
    if c.isalpha():
        return ord(c)
    return ord(c) + 256


def _cmp_str(x, y):
    i = j = 0
    while i < len(x) or j < len(y):
        while (i < len(x) and not x[i].isdigit()) or (j < len(y) and not y[j].isdigit()):
            ac = _ord(x[i]) if i < len(x) and not x[i].isdigit() else 0
            bc = _ord(y[j]) if j < len(y) and not y[j].isdigit() else 0
            if ac != bc:
                return -1 if ac < bc else 1
            if i < len(x) and not x[i].isdigit():
                i += 1
            if j < len(y) and not y[j].isdigit():
                j += 1
        si = i
        while i < len(x) and x[i].isdigit():
            i += 1
        sj = j
        while j < len(y) and y[j].isdigit():
            j += 1
        nx, ny = int(x[si:i] or 0), int(y[sj:j] or 0)
        if nx != ny:
            return -1 if nx < ny else 1
    return 0


def vercmp(a, b):
    """Vergleich nach Debian-Regeln (Epoche, Version, Revision); Alpine-Vorabversionen (_rc, _beta ...) sind kleiner."""
    def split(v):
        v = re.sub(r"_(rc|alpha|beta|pre)", r"~\1", str(v))
        ep = 0
        if ":" in v:
            e, v = v.split(":", 1)
            ep = int(e) if e.isdigit() else 0
        rev = ""
        if "-" in v:
            v, rev = v.rsplit("-", 1)
        return ep, v, rev
    ea, va, ra = split(a)
    eb, vb, rb = split(b)
    if ea != eb:
        return -1 if ea < eb else 1
    return _cmp_str(va, vb) or _cmp_str(ra, rb)


def vkey(v):
    return functools.cmp_to_key(vercmp)(v)


def nums(v):
    """Zahlenfolge einer Version ('v26.09.2-ls294' -> (26, 9, 2)); fuer Anwendungs-Versionen (Semver-artig)."""
    return tuple(int(x) for x in re.findall(r"\d+", str(v).split("-")[0])[:4])


def _pad(a, b):
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)), b + (0,) * (n - len(b))


def newer(a, b):
    """True, wenn Anwendungsversion a neuer ist als b."""
    x, y = _pad(nums(a), nums(b))
    return x > y


def in_range(ver, rng):
    v = nums(ver)
    for clause in str(rng).split(","):
        m = re.match(r"^\s*(<=|>=|<|>|=)\s*v?(\S+)\s*$", clause)
        if not m:
            return None
        op, x = m.groups()
        a, b = _pad(v, nums(x))
        if not {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "=": a == b}[op]:
            return False
    return True


def affected(ver, rng, patched):
    """True/False/None. Bereiche ohne obere Grenze ('>= 9.2.0') gelten nur bis zur hoechsten behobenen Version; ohne bekannten Fix -> None."""
    clauses = [re.match(r"^\s*(<=|>=|<|>|=)", c) for c in str(rng).split(",")]
    if any(m is None for m in clauses):
        return None
    if any(m.group(1) in ("<", "<=") for m in clauses):
        return in_range(ver, rng)
    if not in_range(ver, rng):
        return False
    pv = [nums(p) for p in re.findall(r"\d+(?:\.\d+)+", patched or "")]
    if not pv:
        return None
    x, y = _pad(nums(ver), max(pv))
    return x < y


def backport_fixed(ver, patched):
    """True, wenn ein Advisory MEHRERE behobene Versionen nennt (Zweig-Backports, z. B. 1.106.9 / 1.108.6 / 1.109.1) und darunter eine in
    DERSELBEN Minor-Linie wie `ver` liegt, die nicht neuer ist als `ver` (1.108.16 ist durch 1.108.6 behoben, obwohl der Bereich '< 1.109.1'
    es mitzaehlt). Bewusst eng: nur bei mindestens zwei verschiedenen Fix-Versionen und nur mit gleicher Linie (mindestens zwei Zahlen);
    sonst gilt weiter der Bereichsvergleich (lieber ein Fehlalarm als ein uebersehener Befund)."""
    fixes = {nums(p) for p in (patched or []) if p}
    fixes.discard(())
    if len(fixes) < 2:
        return False
    v = nums(ver)
    if len(v) < 2:
        return False
    for pn in fixes:
        if len(pn) >= 2 and pn[:2] == v[:2]:
            a, b = _pad(v, pn)
            if a >= b:
                return True
    return False


def cve_of(vid, rec=None):
    m = re.search(r"CVE-\d{4}-\d{4,}", vid or "")
    if m:
        return [m.group(0)]
    out = []
    for a in ((rec or {}).get("aliases") or []) + ((rec or {}).get("upstream") or []) + ((rec or {}).get("related") or []):
        if a.startswith("CVE-") and a not in out:
            out.append(a)
    return out


def fixed_for(rec, eco, name, installed):
    """(kleinste behobene Version > installiert | None, hat_ueberhaupt_einen_Fix) fuer genau dieses Release."""
    fixed = []
    for aff in (rec or {}).get("affected", []):
        pk = aff.get("package") or {}
        if pk.get("name") != name or pk.get("ecosystem") != eco:
            continue
        for r in aff.get("ranges", []):
            for ev in r.get("events", []):
                if "fixed" in ev:
                    fixed.append(ev["fixed"])
    gt = sorted((f for f in fixed if vercmp(f, installed) > 0), key=vkey)
    return (gt[0] if gt else None), bool(fixed)


# ------------------------------------------------------------------ Inventar-Abbild (Ausgabe von sammeln_linux.sh)
def _sections(text):
    out, cur, name = {}, [], None
    for ln in text.splitlines():
        if ln.startswith("### "):
            if name:
                out[name] = cur
            name, cur = ln[4:].split(" (")[0].strip(), []
        else:
            cur.append(ln)
    if name:
        out[name] = cur
    return out


def parse_inventory(label, text):
    s = _sections(text)
    h = {"label": label, "kv": {}, "pkgs": [], "upg": [], "holds": [], "containers": [], "images": {}, "inner": {}, "docker": "", "tegra": ""}
    for ln in s.get("OS", []) + s.get("DGX", []) + s.get("BIOS", []):
        if "=" in ln:
            k, v = ln.split("=", 1)
            h["kv"][k] = v.strip().strip('"')
    h["tegra"] = " ".join(s.get("TEGRA", []))
    for ln in s.get("PAKETE", []):
        p = ln.split("\t")
        if len(p) == 3:
            h["pkgs"].append(tuple(p))
    h["holds"] = [x.strip() for x in s.get("HOLDS", []) if x.strip() and not x.startswith("E:")]
    h["listen"] = [x.strip() for x in s.get("LISTEN", []) if x.strip()]   # lauschende Adressen (`ss -tln`), Quelle der Port-Ist-Werte im Buero (exposure.py)
    from guard_ugos import parse_ugos_section
    h["ugos"] = parse_ugos_section(s.get("UGOS", []))   # nur UGOS-Hosts: Paketversionen und Bauzeiten (Grundlage der abgeleiteten Firmware-Version)
    for ln in s.get("UPGRADABLE", []):
        m = re.match(r"^(\S+?)/(\S+) (\S+) (\S+) \[(?:upgradable from|aktualisierbar von): (\S+)\]", ln, re.I)
        if m:
            h["upg"].append({"name": m.group(1), "suites": m.group(2), "new": m.group(3), "old": m.group(5)})
    mode, block = None, None
    for ln in s.get("DOCKER", []):
        if ln.startswith("Docker version"):
            h["docker"] = ln
        elif ln.startswith("--- Container ("):
            mode = "c"
        elif ln.startswith("--- Images"):
            mode = "i"
        elif ln.startswith("--- Container-Innenleben"):
            mode = "in"
        elif mode == "c" and "|" in ln:
            n, ref, iid, st = (ln.split("|") + ["", "", "", ""])[:4]
            h["containers"].append({"name": n.lstrip("/"), "ref": ref, "iid": iid, "status": st})
        elif mode == "i" and ln.count("|") >= 3:
            iid, created, tags, labels = ln.split("|", 3)
            try:
                lab = json.loads(labels) or {}
            except ValueError:
                lab = {}
            h["images"][iid] = {"created": created, "tags": tags, "labels": lab}
        elif mode == "in":
            m = re.match(r"^=== CONTAINER (\S+) IMAGEID (\S+)", ln)
            if m:
                block = {"container": m.group(1), "os_id": "", "os_ver": "", "pkgtype": "", "pkgs": [], "bins": {}, "pip": [], "_pip": False}
                h["inner"][m.group(2)] = block
            elif block is not None:
                if ln.startswith("ID="):
                    block["os_id"] = ln[3:].strip('"')
                elif ln.startswith("VERSION_ID="):
                    block["os_ver"] = ln[11:].strip('"')
                elif ln.startswith("PKG="):
                    block["pkgtype"] = ln[4:]
                elif ln.startswith("BIN "):
                    k, _, v = ln[4:].partition(": ")
                    block["bins"][k] = v
                elif ln == "PIP":
                    block["_pip"] = True
                elif block["_pip"] and re.match(r"^[A-Za-z0-9_.\-]+==", ln):
                    block["pip"].append(tuple(ln.split("==", 1)))
                elif block["pkgtype"] == "apk":
                    m2 = re.match(r"^(.+?)-(\d[^ ]*-r\d+) (\S+) \{([^}]+)\}", ln)
                    if m2:
                        block["pkgs"].append((m2.group(1), m2.group(4), m2.group(2)))
                elif block["pkgtype"] == "dpkg":
                    p = ln.split("\t")
                    if len(p) == 3:
                        block["pkgs"].append(tuple(p))
    return h


def eco_for(os_id, os_ver):
    if os_id == "alpine":
        return "Alpine:v" + ".".join(os_ver.split(".")[:2])
    if os_id == "debian":
        return "Debian:" + os_ver.split(".")[0]
    if os_id == "ubuntu":
        return "Ubuntu:%s:LTS" % os_ver
    return None


def ver_from_ref(ref):
    # Tag mit Versionsnummer; ein angehaengter Digest ("litellm:v1.110.2@sha256:ef79...", so festgesetzt per CI) gehoert nicht zum Tag
    m = re.search(r":v?(\d+(?:\.\d+)+)(?:-[^@]*)?(?:@sha256:[0-9a-f]+)?$", ref or "")
    return m.group(1) if m else None


def ver_from_labels(labels):
    bv = (labels or {}).get("build_version", "")
    m = re.search(r"version:-\s*v?(\d+(?:\.\d+)+)", bv)
    if m:
        return m.group(1)
    v = (labels or {}).get("org.opencontainers.image.version", "")
    m = re.match(r"v?(\d+(?:\.\d+)+)$", v)
    return m.group(1) if m else None


# ------------------------------------------------------------------ BSI/CERT-Bund (CSAF) und Versionsgrenzen
WID_ID = re.compile(r"WID-SEC-(?:W-)?(\d{4})-(\d+)", re.I)
_VERSION = re.compile(r"^\d+(?:\.\d+)*$")


def parse_csaf(d):
    """BSI-CSAF-Dokument -> {'id', 'title', 'initial', 'current', 'cves', 'produkte'}.
    'produkte' = alle als betroffen gefuehrten Produktzeilen: text = Hersteller/Produkt/Zusatz in Kleinschrift ohne Versionsgrenze,
    op/ver nur, wenn eine Grenze '<X' oder '<=X' lesbar ist (BSI schreibt 'betroffen sind Versionen unterhalb X')."""
    doc = d.get("document") or {}
    trk = doc.get("tracking") or {}
    paths = {}

    def walk(branches, path):
        for b in branches or []:
            p = path + [str(b.get("name") or "")]
            pr = b.get("product")
            if pr and pr.get("product_id"):
                paths[pr["product_id"]] = p
            walk(b.get("branches"), p)
    walk((d.get("product_tree") or {}).get("branches"), [])
    cves, aff = [], []
    for v in d.get("vulnerabilities") or []:
        if v.get("cve") and v["cve"] not in cves:
            cves.append(v["cve"])
        for pid in (v.get("product_status") or {}).get("known_affected") or []:
            if pid not in aff:
                aff.append(pid)
    prod = []
    for pid in aff:
        p = paths.get(pid)
        if not p:
            continue
        m = re.search(r"(<=|<)\s*v?(\d+(?:\.\d+)+)", p[-1])
        text = " ".join(p[:-1] + [re.sub(r"(<=|<)\s*v?[\w.]+", "", p[-1])]).lower()
        prod.append({"text": re.sub(r"\s+", " ", text).strip(), "op": m.group(1) if m else None, "ver": m.group(2) if m else None})
    return {"id": str(trk.get("id") or "").upper(), "title": str(doc.get("title") or ""), "initial": str(trk.get("initial_release_date") or "")[:10],
            "current": str(trk.get("current_release_date") or "")[:10], "cves": cves, "produkte": prod}


def constraint_verdict(ver, cons):
    """Anwendungsversion gegen BSI-Grenzen ('<X', '<=X', je Zweig Haupt.Neben) -> True (betroffen) | False | None (nicht entscheidbar).
    Die Grenze des eigenen Zweigs entscheidet. Fehlt sie: neuer als jede Grenze -> nicht betroffen, aelter als alle -> betroffen, dazwischen -> None."""
    v = nums(ver)
    cs = [(c["op"], nums(c["ver"])) for c in cons if c.get("ver") and nums(c["ver"])]
    if not v or not cs:
        return None

    def hit(op, f):
        a, b = _pad(v, f)
        return a < b if op == "<" else a <= b
    same = [(op, f) for op, f in cs if f[:2] == v[:2]]
    if same:
        return any(hit(op, f) for op, f in same)
    if all(_pad(v, f)[0] > _pad(v, f)[1] for _op, f in cs):
        return False
    if all(hit(op, f) for op, f in cs):
        return True
    return None


def _segments(events):
    segs, cur = [], None
    for e in events or []:
        if "introduced" in e:
            cur = [e["introduced"], None, None]
            segs.append(cur)
        elif "fixed" in e or "last_affected" in e:
            kind, val = ("<", e["fixed"]) if "fixed" in e else ("<=", e["last_affected"])
            if cur is None:
                segs.append([None, val, kind])
            else:
                cur[1], cur[2], cur = val, kind, None
    return segs


def osv_range_verdict(rec, ver):
    """Betroffene Versionsbereiche aus einem OSV-Datensatz (GHSA/NVD) -> True | False | None (keine lesbaren Bereiche).
    Nur Versionsnummern zaehlen (Bereiche aus Commit-Kennungen werden uebergangen)."""
    v = nums(ver)
    if not v or not rec:
        return None
    spans = []
    for aff in rec.get("affected") or []:
        for r in aff.get("ranges") or []:
            if r.get("type") in ("SEMVER", "ECOSYSTEM"):
                spans.append(r.get("events") or [])
            for e in (r.get("database_specific") or {}).get("extracted_events") or []:
                if e.get("source") == "AFFECTED_FIELD":
                    spans.append(e.get("range") or [])
    seen = False
    for evs in spans:
        for lo, hi, kind in _segments(evs):
            if (lo is not None and not _VERSION.match(str(lo))) or (hi is not None and not _VERSION.match(str(hi))) or (lo is None and hi is None):
                continue
            seen = True
            ok = True
            if lo is not None:
                a, b = _pad(v, nums(lo))
                ok = a >= b
            if ok and hi is not None:
                a, b = _pad(v, nums(hi))
                ok = a < b if kind == "<" else a <= b
            if ok:
                return True
    return False if seen else None
