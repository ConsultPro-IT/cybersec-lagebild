"""Waechter: Abgleich von Komponenten und Inventar mit den Quellen -> Befunde mit festem Mindestgrad.

Der Mindestgrad ("floor") entsteht aus Regeln, nicht aus dem Modell:
  crit  ausgenutzte Luecke (CISA KEV), die zur installierten Version passt (Anwendung mit sicherem Versionsbereich, Paket mit Fix, Ubuntu-Kernel)
  warn  kritische/hohe Luecke mit Fix, EPSS >= 0,5 mit Fix, Support-Ende erreicht, wichtige oder viele ausstehende Sicherheits-Updates,
        KEV-Eintrag ohne Versionsangabe, Hersteller-Kernel mit ausgenutzter Luecke, veraltetes Inventar (> 30 Tage)
  hint  mittlere/niedrige Luecken, Hersteller-Hinweise, Support-Ende in 90 Tagen, Meldungen des BSI, Inventar > 14 Tage
Das Modell (guard_judge) bewertet danach die Bedingungen im Advisory-Text, senkt den Grad aber nie.
"""
import datetime
import hashlib
import json
import re
import time

import guard_ugos as U
from guard_lib import WID_ID, affected, backport_fixed, constraint_verdict, cve_of, eco_for, fixed_for, newer, nums, osv_range_verdict, vercmp, vkey

RANK = {"info": 0, "hint": 1, "warn": 2, "crit": 3}
SEV_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
HOLD_KERNEL = re.compile(r"^linux-(image|modules|headers)|^nvidia-(driver|kernel)|^linux-nvidia")
IMPORTANT_PKG = re.compile(r"^(linux-(image|nvidia|headers-nvidia)|libssl|openssl|openssh|libc6|glibc|sudo|docker|containerd|runc|systemd|libcurl|curl$|nginx|samba|libnvidia|nvidia-driver)")


def sig_of(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:12]


def kernel_abi(v):
    """'6.8.0-149-generic' / '7.0.0-1025.26~24.04.1' -> (6, 8, 0, 149); nur die ABI-Nummer ist im laufenden Kernel sichtbar."""
    m = re.match(r"(\d+)\.(\d+)\.(\d+)-(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def tokens(s):
    return {t for t in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(t) > 3}


def kev_plausible(kev_entry, pkg_names):
    """Gehoert der KEV-Eintrag zu diesem Paket? (Produkt-/Herstellername gegen Paketname; verhindert z. B. Chromium-libxslt <-> Alpine-libxslt)"""
    kt = tokens(kev_entry.get("vendorProject", "") + " " + kev_entry.get("product", ""))
    pt = set()
    for p in pkg_names:
        pt |= tokens(p) | {p.lower()}
    return bool(kt & pt) or any(k in p.lower() for k in kt for p in pkg_names)


def strip_md(t, n=600):
    t = re.sub(r"```.*?```", " ", t or "", flags=re.S)
    t = re.sub(r"[#*`>_\[\]]", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:n]


class Matcher:
    def __init__(self, feeds, registry, inventory, clock=time.time):
        self.f, self.reg, self.inv, self.clock = feeds, registry, inventory, clock
        self.kev, self.kev_date = {}, ""
        self.out = []
        self.osv_hits = {}   # (Oekosystem, Paket, Version) -> [OSV-Kennungen] aus der Paketpruefung (Grundlage fuer den BSI-Abgleich)
        self.wid_summary = None   # Ergebnis des versionsgenauen BSI-Abgleichs (fuer die Ansicht)
        self.ugos = None          # Ergebnis der UGOS-Update-Pruefung (installiert / neueste / Update verfuegbar), fuer Begrenzung und Ansicht
        self.ugos_notes = None    # Release Notes der neuesten UGOS-Version (Text, CVE) fuer die Zusammenfassung durch das Modell
        self.status = {}     # Komponente -> {'version', 'quelle', 'neueste', 'update', 'hinweis'}
        self.notes = []      # Hinweise zur Abdeckung

    # ------------------------------------------------------------------ Hilfen
    def add(self, comp, key, titel, quelle, **kw):
        f = {"id": "sec:%s:%s" % (comp["id"], key), "comp": comp["id"], "comp_name": comp["name"], "host": comp.get("host", ""), "art": comp.get("art", ""),
             "titel": titel, "quelle": quelle, "cves": [], "kev": False, "sev": None, "epss": None, "installed": None, "fixed": None, "fix_available": False,
             "advisories": [], "detail": "", "url": "", "images": []}
        f.update(kw)
        self.out.append(f)
        return f

    def kev_match(self, comp):
        kws = [k.lower() for k in comp.get("kev", [])]
        res = []
        for c, e in self.kev.items():
            name = (e.get("vendorProject", "") + " " + e.get("product", "")).lower()
            if any(k in name for k in kws):
                res.append((c, e))
        return res

    # ------------------------------------------------------------------ Anwendungen (GitHub-Advisories)
    def check_app_unversioned(self, comp, datum):
        """Image ohne Versionsnummer (z. B. ':main'): Advisories, die nach dem Bau-Datum des Images erschienen, koennen es betreffen."""
        adv = self.f.gh_adv(comp["github"]) if comp.get("github") else None
        if not adv or not datum:
            return
        hits = [a for a in adv if a.get("state") == "published" and (a.get("published_at") or "")[:10] >= datum]
        if hits:
            hits.sort(key=lambda a: -SEV_RANK.get(a.get("severity"), 0))
            self.add(comp, "adv", "%s (Image vom %s, ohne Version): %d Hinweise seitdem" % (comp["name"], datum, len(hits)), "GHSA", cves=[a["cve_id"] for a in hits if a.get("cve_id")],
                     sev=hits[0].get("severity"), basis="advisory-unversioniert", max_floor="hint", fix_available=True,
                     advisories=[{"id": a.get("ghsa_id"), "cve": a.get("cve_id"), "sev": a.get("severity"), "summary": (a.get("summary") or "")[:160], "published": (a.get("published_at") or "")[:10],
                                  "url": a.get("html_url"), "text": strip_md(a.get("description"))} for a in hits[:6]],
                     detail="Die Version des Images ist nicht ablesbar (Tag 'main'). Image mit fester Version neu ziehen, dann ist die Prüfung genau.")

    def check_app(self, comp, ver):
        repo = comp.get("github")
        kev_cves = {c for c, _ in self.kev_match(comp)}
        seen_cves = set()
        if repo:
            adv = self.f.gh_adv(repo)
            if adv is None:
                self.notes.append("GitHub-Advisories für %s nicht lesbar" % comp["name"])
            else:
                hits = []
                for a in adv:
                    if a.get("state") != "published":
                        continue
                    if a.get("cve_id"):
                        seen_cves.add(a["cve_id"])
                    patched, aff = [], False
                    for v in a.get("vulnerabilities") or []:
                        # Repos mit mehreren Produkten (home-assistant/core: Core, Companion-App, Supervisor, OS ...):
                        # nur die Eintraege des eigenen Pakets zaehlen, sonst trifft die Version eines anderen Produkts
                        if comp.get("ghsa_pakete") and (v.get("package") or {}).get("name") not in comp["ghsa_pakete"]:
                            continue
                        rg = v.get("vulnerable_version_range") or ""
                        pv = v.get("patched_versions") or ""
                        patched += re.findall(r"\d+(?:\.\d+)+", pv)
                        if rg and ver and affected(ver, rg, pv):
                            aff = True
                    if aff and backport_fixed(ver, patched):
                        aff = False                  # Zweig-Backport: in der eigenen Minor-Linie schon behoben (Bereiche '< 1.108.6', '< 1.109.1' gelten je Zweig)
                    if aff:
                        gt = sorted((p for p in patched if newer(p, ver)), key=nums)
                        hits.append({"id": a.get("ghsa_id"), "cve": a.get("cve_id"), "sev": a.get("severity"), "summary": (a.get("summary") or "")[:160],
                                     "patched": gt[0] if gt else None, "published": (a.get("published_at") or "")[:10], "url": a.get("html_url"),
                                     "text": strip_md(a.get("description"))})
                if hits:
                    kev_hits = [h for h in hits if h["cve"] in kev_cves]
                    rest = [h for h in hits if h not in kev_hits]
                    for h in kev_hits:
                        self.add(comp, "kev:" + h["cve"], "%s: %s (wird ausgenutzt)" % (comp["name"], h["summary"]), "KEV+GHSA", cves=[h["cve"]], kev=True, sev=h["sev"], installed=ver,
                                 fixed=h["patched"], fix_available=bool(h["patched"]), advisories=[h], basis="advisory-version", url=h["url"] or "")
                    if rest:
                        rest.sort(key=lambda h: -SEV_RANK.get(h["sev"], 0))
                        fixes = [h["patched"] for h in rest if h["patched"]]
                        worst = rest[0]["sev"]
                        cnt = {}
                        for h in rest:
                            cnt[h["sev"]] = cnt.get(h["sev"], 0) + 1
                        self.add(comp, "adv", "%s %s: %d bekannte Lücken%s" % (comp["name"], ver, len(rest), " (" + ", ".join("%d %s" % (n, s) for s, n in sorted(cnt.items(), key=lambda x: -SEV_RANK.get(x[0], 0))) + ")"),
                                 "GHSA", cves=[h["cve"] for h in rest if h["cve"]], sev=worst, installed=ver, fixed=max(fixes, key=nums) if fixes else None,
                                 fix_available=bool(fixes), advisories=rest[:8], basis="advisory-version", url=rest[0]["url"] or "")
                unk = [(c, e) for c, e in self.kev_match(comp) if c not in seen_cves and e["dateAdded"] >= (datetime.date.today() - datetime.timedelta(days=365)).isoformat()]
                for c, e in unk:
                    self.add(comp, "kevunk:" + c, "%s: Eintrag im KEV-Katalog ohne Versionsangabe (%s)" % (comp["name"], c), "KEV", cves=[c], kev=True, installed=ver, basis="kev-unklar",
                             max_floor="warn", detail=strip_md(e.get("shortDescription"), 300), advisories=[{"id": c, "cve": c, "sev": None, "summary": e.get("vulnerabilityName", ""), "text": strip_md(e.get("shortDescription"), 400)}])
            lr = self.f.gh_latest(repo)
            if lr and ver:
                self.status.setdefault(comp["id"], {})["neueste"] = lr[0]
                self.status[comp["id"]]["update"] = newer(lr[0], ver)

    # ------------------------------------------------------------------ Support-Ende
    def check_eol(self, comp):
        e = comp.get("eol")
        if not e:
            return
        d = self.f.eol(e["slug"])
        if not d:
            return
        today = datetime.date.fromtimestamp(self.clock())
        for r in d.get("releases", []):
            if r.get("name") != e["zyklus"]:
                continue
            ef = r.get("eolFrom")
            try:
                eold = datetime.date.fromisoformat(ef) if ef else None
            except ValueError:
                eold = None
            st = self.status.setdefault(comp["id"], {})
            st["eol"] = ef
            if r.get("isEol") or (eold and eold <= today):
                self.add(comp, "eol", "%s: Support-Ende erreicht (%s)" % (comp["name"], ef), "endoflife.date", basis="eol", floor="warn", detail="Keine Sicherheitsupdates mehr; Wechsel auf eine unterstützte Version nötig.")
            elif eold and (eold - today).days <= 90:
                self.add(comp, "eol", "%s: Support-Ende am %s" % (comp["name"], ef), "endoflife.date", basis="eol", floor="hint", detail="Support endet in %d Tagen; Wechsel einplanen." % (eold - today).days)

    # ------------------------------------------------------------------ Kernel
    def check_kernel(self, comp, ver, snaps=None):
        k = comp.get("kernel") or {}
        mode = k.get("modus")
        if not ver or mode == "unklar" or not mode:
            return
        abi = kernel_abi(ver)
        hits, unclear = [], []
        if mode == "ubuntu":
            d = self.f.ubuntu_kernel_critical(30)
            cves = {c["id"]: c for c in (d or [])}
            for c, e in self.kev.items():
                if e.get("vendorProject") == "Linux" and "Kernel" in e.get("product", "") and e["dateAdded"] >= (datetime.date.today() - datetime.timedelta(days=400)).isoformat() and c not in cves:
                    u = self.f.ubuntu_cve(c)
                    if u:
                        cves[c] = u
            for cid, u in cves.items():
                for p in u.get("packages", []):
                    if p["name"] != k.get("quelle"):
                        continue
                    for s in p["statuses"]:
                        if s["release_codename"] != k.get("release"):
                            continue
                        if s["status"] == "released" and s.get("description") and abi and kernel_abi(s["description"]):
                            if abi < kernel_abi(s["description"]):
                                hits.append({"cve": cid, "fixed": s["description"], "prio": u.get("priority"), "cvss": u.get("cvss3"), "kev": cid in self.kev,
                                             "text": strip_md(u.get("ubuntu_description") or u.get("description"), 300)})
                        elif s["status"] in ("needed", "pending", "needs-triage", "deferred") and (cid in self.kev or u.get("priority") == "critical"):
                            unclear.append({"cve": cid, "fixed": None, "prio": u.get("priority"), "cvss": u.get("cvss3"), "kev": cid in self.kev,
                                            "text": "Ubuntu-Status: %s (Fix noch nicht veröffentlicht)" % s["status"]})
        else:   # cvelist: Hersteller-Kernel auf Mainline-Basis (NAS)
            branch = ".".join(ver.split(".")[:2])
            for c, e in self.kev.items():
                if e.get("vendorProject") == "Linux" and "Kernel" in e.get("product", "") and e["dateAdded"] >= (datetime.date.today() - datetime.timedelta(days=400)).isoformat():
                    rec = self.f.cve_record(c)
                    fx = self._upstream_fix(rec, branch)
                    if fx and vercmp(ver, fx) < 0:
                        hits.append({"cve": c, "fixed": fx, "prio": "kev", "cvss": None, "kev": True, "text": strip_md(e.get("shortDescription"), 300)})
            d = self.f.ubuntu_kernel_critical(30) or []
            for u in d:
                rec = self.f.cve_record(u["id"])
                fx = self._upstream_fix(rec, branch)
                if fx and vercmp(ver, fx) < 0 and u["id"] not in {h["cve"] for h in hits}:
                    hits.append({"cve": u["id"], "fixed": fx, "prio": u.get("priority"), "cvss": u.get("cvss3"), "kev": u["id"] in self.kev, "text": strip_md(u.get("ubuntu_description") or u.get("description"), 300)})
        rows = hits + unclear
        if not rows:
            return
        kev_n = sum(1 for h in rows if h["kev"])
        fx = [h["fixed"] for h in hits if h["fixed"]]
        fixed = max(fx, key=lambda x: kernel_abi(x) or nums(x)) if (fx and mode == "ubuntu") else (max(fx, key=nums) if fx else None)
        held = [x for x in ((snaps or {}).get(comp.get("host"), {}) or {}).get("holds", []) if HOLD_KERNEL.search(x)]
        f = self.add(comp, "kernel", "%s %s: %d Kernel-Lücken offen (%d davon ausgenutzt; u. a. %s)" % (comp["name"], ver, len(rows), kev_n, ", ".join(h["cve"] for h in sorted(rows, key=lambda h: (not h["kev"], h["cve"]))[:2])), "Kernel", cves=[h["cve"] for h in rows], kev=kev_n > 0,
                 sev="critical" if any(h["prio"] == "critical" for h in rows) else "high", installed=ver, fixed=fixed, fix_available=bool(fx),
                 advisories=[{"id": h["cve"], "cve": h["cve"], "sev": "critical" if h["prio"] == "critical" else None, "summary": h["text"][:160], "patched": h["fixed"], "text": h["text"],
                              "kev": h["kev"]} for h in sorted(rows, key=lambda h: (not h["kev"], h["cve"]))[:10]],
                 basis="kernel-ubuntu" if mode == "ubuntu" else "kernel-hersteller", max_floor="crit" if mode == "ubuntu" else "warn",
                 detail=(("Fix per apt (Ubuntu-Kernel)" + ("; %d Lücken ohne veröffentlichten Fix" % len(unclear) if unclear else "")) if mode == "ubuntu" else "Hersteller-Kernel: Fixes können zurückportiert sein, die Version zeigt das nicht"))
        if held and fx and mode == "ubuntu":   # der Fix liegt in der Quelle, aber apt darf die Kernelpakete nicht anfassen
            f["held"] = held[:12]
            f["blocked_by_hold"] = True
            f["detail"] = ("ACHTUNG: %d Kernel-/Treiberpakete stehen auf hold (%s), apt full-upgrade installiert den Fix deshalb nicht. " % (len(held), ", ".join(held[:3]) + (" ..." if len(held) > 3 else ""))
                           + "Erst klären, wer sie warum gesetzt hat. " + f["detail"])

    @staticmethod
    def _upstream_fix(rec, branch):
        best = None
        for a in ((rec or {}).get("containers", {}).get("cna", {}).get("affected", [])):
            for v in a.get("versions", []):
                if v.get("status") == "unaffected" and v.get("versionType") == "semver" and str(v.get("lessThanOrEqual", "")).startswith(branch + "."):
                    best = v["version"]
        return best

    # ------------------------------------------------------------------ Inventar: Pakete, ausstehende Updates, Alter
    def check_inventory(self, snaps, now):
        for key, h in snaps.items():
            comp = {"id": "inv-" + key, "name": h["label"], "host": key, "art": "inventar"}
            age = now - h["ts"]
            if age > 30 * 86400:
                self.add(comp, "inventar", "%s: Inventar %d Tage alt" % (h["label"], age // 86400), "Inventar", basis="inventar", floor="warn",
                         detail="Paket- und Container-Prüfungen beruhen auf einem alten Stand; Inventar auffrischen (audit/sammeln_linux.sh).")
            elif age > 14 * 86400:
                self.add(comp, "inventar", "%s: Inventar %d Tage alt" % (h["label"], age // 86400), "Inventar", basis="inventar", floor="hint",
                         detail="Paket- und Container-Prüfungen beruhen auf einem älteren Stand.")
            sec = [u for u in h["upg"] if "security" in u["suites"]]
            if h["upg"]:
                imp = [u for u in sec if IMPORTANT_PKG.search(u["name"])]
                fl = "warn" if imp or len(sec) >= 30 else "hint"
                f = self.add(comp, "pending", "%s: %d ausstehende Updates (%d Sicherheit)" % (h["label"], len(h["upg"]), len(sec)), "Inventar", basis="pending", floor=fl,
                             installed=None, fix_available=True, detail="Wichtig: " + ", ".join("%s %s→%s" % (u["name"], u["old"][:14], u["new"][:16]) for u in imp[:6]) if imp else "Sicherheits-Updates über apt einspielen.")
                if h.get("holds"):
                    f["held"] = h["holds"][:12]
                    f["detail"] += " Auf hold (apt überspringt sie): %d Pakete, u. a. %s." % (len(h["holds"]), ", ".join(h["holds"][:3]))

    def check_packages(self, snaps):
        """OSV-Abgleich aller Pakete und Container-Pakete; nur ausgenutzte (KEV) oder sehr wahrscheinlich ausgenutzte (EPSS >= 0,5) Luecken MIT Fix werden Befunde."""
        qs, ctxs = [], {}
        for key, h in snaps.items():
            eco = eco_for(h["kv"].get("ID", ""), h["kv"].get("VERSION_ID", ""))
            if eco:
                seen = set()
                for _b, src, ver in h["pkgs"]:
                    if not src.startswith("linux") and (src, ver) not in seen:
                        seen.add((src, ver))
                        qs.append((eco, src, ver))
                        ctxs.setdefault((eco, src, ver), []).append((key, "host"))
            for iid, b in h["inner"].items():
                eco = eco_for(b["os_id"], b["os_ver"])
                seen = set()
                if eco:
                    for p in b["pkgs"]:
                        src, ver = p[1], p[2]
                        if src.startswith("linux") or (src, ver) in seen:
                            continue
                        seen.add((src, ver))
                        qs.append((eco, src, ver))
                        ctxs.setdefault((eco, src, ver), []).append((key, iid))
                for n, v in b["pip"]:
                    qs.append(("PyPI", n, v))
                    ctxs.setdefault(("PyPI", n, v), []).append((key, iid))
        if not qs:
            return
        uniq = list(dict.fromkeys(qs))
        try:
            res = self.f.osv_batch(uniq)
        except Exception:  # noqa: BLE001
            self.notes.append("OSV nicht erreichbar: Paketprüfung übersprungen")
            return
        self.osv_hits = dict(zip(uniq, res))
        ids = {}
        for k, vids in zip(uniq, res):
            for v in vids:
                ids.setdefault(v, []).append(k)
        # EPSS fuer alle CVE-Namen; Datensaetze nur fuer relevante
        cand = {}
        for vid in ids:
            for c in (cve_of(vid) or []):
                cand.setdefault(c, set()).add(vid)
        epss = self.f.epss(set(cand))
        need = [vid for vid in ids if not cve_of(vid) or any(c in self.kev or epss.get(c, (0, 0))[0] >= 0.5 for c in cve_of(vid))]
        recs = {vid: self.f.osv_record(vid) for vid in need}
        groups = {}
        for k, vids in zip(uniq, res):
            eco, name, ver = k
            for vid in vids:
                rec = recs.get(vid)
                if vid not in recs:
                    continue
                cves = cve_of(vid, rec) or [vid]
                fx, has_fix = fixed_for(rec, eco, name, ver) if rec else (None, False)
                if not fx:
                    continue
                for c in cves:
                    e = epss.get(c, (None, None))
                    kev_e = self.kev.get(c)
                    is_kev = bool(kev_e) and kev_plausible(kev_e, [name])
                    if not (is_kev or (e[0] or 0) >= 0.5):
                        continue
                    for ctx in ctxs[k]:
                        g = groups.setdefault((ctx, c), {"pk": [], "kev": is_kev, "epss": e[0], "rec": rec, "kev_entry": kev_e, "eco": eco})
                        g["pk"].append("%s %s → %s" % (name, ver, fx))
        by_cve = {}
        for (ctx, c), g in groups.items():
            key, iid = ctx
            h = snaps[key]
            if iid == "host":
                who, names = h["label"] + " (Host)", []
            else:
                names = [x["name"] for x in h["containers"] if x["iid"] == iid] or [h["inner"][iid]["container"]]
                who = "%s: %s" % (h["label"], ", ".join(names[:3]))
            e = by_cve.setdefault(c, {"g": g, "ctx": [], "targets": []})
            e["ctx"].append((who, names, sorted(set(g["pk"]))))
            e["targets"].append((key, iid))
        pf = self.reg.get("paket_fakten", {})
        for c, e in by_cve.items():
            g = e["g"]
            ke = g["kev_entry"]
            pk_names = {x.split(" ")[0] for _w, _n, pk in e["ctx"] for x in pk}
            fakten = [t for name in sorted(pk_names) for t in pf.get(name, [])]
            comp = {"id": "paket", "name": "Pakete in Hosts und Containern", "host": "", "art": "pakete"}
            where = "; ".join("%s (%s)" % (w, pk[0]) for w, _n, pk in e["ctx"][:6])
            title = "%s: behebbare Lücke in %d Image(s)/Host(s)%s" % (c, len(e["ctx"]), " (wird ausgenutzt)" if g["kev"] else "")
            if ke:
                title = "%s %s: %s in %d Image(s)/Host(s)%s" % (ke.get("vendorProject", ""), ke.get("product", ""), c, len(e["ctx"]), " (wird ausgenutzt)" if g["kev"] else "")
            host_only = sorted({k for k, _i in e["targets"]}) if all(i == "host" for _k, i in e["targets"]) else []   # nur Pakete des Hosts, kein Container betroffen
            self.add(comp, "cve:" + c, title.strip(), "OSV", cves=[c], kev=g["kev"], installed=None, fixed=None, fix_available=True, basis="paket-fix", nur_host=host_only,
                     images=sorted({n for _w, ns, _p in e["ctx"] for n in ns})[:12], fakten=fakten,
                     advisories=[{"id": c, "cve": c, "sev": None, "kev": g["kev"], "epss": g["epss"], "patched": None, "summary": where[:160],
                                  "text": strip_md((ke or {}).get("shortDescription") or (g["rec"] or {}).get("details") or (g["rec"] or {}).get("summary"), 500)}],
                     detail="Betroffen: " + where[:200] + ". Neues Image/Paket-Update einspielen; ob die Lücke erreichbar ist, hängt vom Einsatz ab.")

    # ------------------------------------------------------------------ Hersteller
    @staticmethod
    def l4t_version(spec, snaps):
        """Installierte Jetson-Linux-(L4T-)Version, z. B. '39.2.2', aus dem Paket nvidia-l4t-core der Paketliste des Rechners
        (Paketversion '39.2.2-20261112230500'); None, wenn der Rechner oder das Paket fehlt. Der Kernel ('6.8.12-1029-tegra') sagt darueber nichts."""
        if not spec:
            return None
        h = snaps.get(spec.get("host", ""))
        if not h:
            return None
        rx = re.compile(spec.get("name", r"^nvidia-l4t-core$"))
        for p in h.get("pkgs", []):
            if rx.search(p[0]):
                m = re.match(r"(\d+(?:\.\d+)+)", p[2])
                return m.group(1) if m else None
        return None

    @staticmethod
    def l4t_fixed(l4t, fixed_txt):
        """True, wenn die installierte L4T-Version die Fix-Grenze ihrer eigenen Serie erreicht ('39.2.1 and later' gegen 39.2.2).
        Fix-Angaben anderer Serien (35.6.5, 36.5.2, IGX 2.0.1) zaehlen nicht; ohne Angabe fuer die eigene Serie -> False (offen)."""
        major = nums(l4t)[0]
        same = [x for x in re.findall(r"\d+(?:\.\d+)+", fixed_txt) if nums(x)[0] == major]
        return bool(same) and not newer(min(same, key=nums), l4t)

    def check_vendor(self, comp, ver, snaps):
        nv = comp.get("nvidia")
        if nv:
            rows = self.f.nvidia_rows()
            if rows is None:
                self.notes.append("NVIDIA-Bulletins nicht lesbar")
            else:
                rx = re.compile(nv["muster"], re.I)
                ex = re.compile(nv["ausschluss"], re.I) if nv.get("ausschluss") else None   # Produkte, die es hier nicht gibt (z. B. Thor beim AGX Orin)
                l4t = self.l4t_version(nv.get("l4t"), snaps)   # installierte L4T-Version aus der Paketliste (z. B. '39.2.2'); None = unbekannt
                major = nums(l4t)[0] if l4t else None
                if l4t:
                    self.status.setdefault(comp["id"], {})["l4t"] = l4t
                by_b = {}
                for r in rows:
                    prod = r.get("Affected Product", "")
                    if not rx.search(prod) or (ex and ex.search(prod)) or r.get("Severity", "").upper() not in ("HIGH", "CRITICAL"):
                        continue
                    serie = re.search(r"Series\s*\((\d+)\)", prod)
                    if major and serie and int(serie.group(1)) != major:
                        continue   # Zeilen anderer L4T-Serien (35/36) betreffen dieses Geraet nicht
                    by_b.setdefault(r["Bulletin"], []).append(r)
                inst = nv.get("installiert_ab")
                for b, rs in by_b.items():
                    if l4t:
                        rs = [r for r in rs if not self.l4t_fixed(l4t, r.get("Fixed In", ""))]   # nur noch offene Zeilen
                        if not rs:
                            continue   # installierte L4T-Version liegt ueber der Fix-Grenze der eigenen Serie
                    fixed_txt = rs[0].get("Fixed In", "")
                    fixed_nums = [nums(x) for x in re.findall(r"\d+(?:\.\d+)+", fixed_txt)]
                    if not l4t and inst and fixed_nums and nums(inst) >= max(fixed_nums):
                        continue   # installierte Version ist neuer als jede genannte Fix-Version
                    cves = sorted({r["CVE"] for r in rs})
                    if l4t:
                        same = [x for x in re.findall(r"\d+(?:\.\d+)+", fixed_txt) if nums(x)[0] == major]
                        detail = "Installiert: L4T %s. Fix laut NVIDIA: %s." % (l4t, fixed_txt[:80])
                        fx = min(same, key=nums) if same else fixed_txt[:60]
                    else:
                        detail = "Fix laut NVIDIA: %s. Die installierte Version lässt sich mit dieser Angabe nicht sicher vergleichen." % fixed_txt[:80]
                        fx = fixed_txt[:60]
                    self.add(comp, "nvidia:" + b, "%s: NVIDIA-Bulletin %s (%d Lücken, höchstens %s)" % (comp["name"], b, len(cves), max((r["Severity"] for r in rs), key=lambda s: SEV_RANK.get(s.lower(), 0))),
                             "NVIDIA", cves=cves, sev=max((r["Severity"].lower() for r in rs), key=lambda s: SEV_RANK.get(s, 0)), basis="hersteller", floor="hint", max_floor="hint",
                             url="https://github.com/NVIDIA/product-security", fixed=fx, installed=l4t, fix_available=bool(l4t),
                             detail=detail,
                             advisories=[{"id": r["CVE"], "cve": r["CVE"], "sev": r["Severity"].lower(), "summary": r["Affected Product"][:60] + " " + r["Affected Version"][:50], "text": "Fixed In: " + r["Fixed In"][:80]} for r in rs[:6]])
        if comp.get("avm") and ver:
            av = self.f.avm_latest(comp["avm"])
            if av and av.get("version"):
                self.status.setdefault(comp["id"], {})["neueste"] = av["version"]
                if newer(av["version"], ver):
                    self.add(comp, "update", "%s: FRITZ!OS %s verfügbar (installiert %s)" % (comp["name"], av["version"], ver), "AVM", installed=ver, fixed=av["version"], fix_available=True,
                             basis="update", floor="hint", detail="Neue Firmware seit %s; AVM-Hinweise unter fritz.com/de/Sicherheit." % av.get("datum"))
        tp = comp.get("tplink")
        if tp and ver and newer(tp["fix_ab"], ver):
            self.add(comp, "tplink", "%s %s: bekannte Lücken bis 6.3.0.45" % (comp["name"], ver), "TP-Link", installed=ver, fixed=tp["fix_ab"], fix_available=True, basis="hersteller", floor="hint",
                     max_floor="warn", detail=tp["hinweis"], advisories=[{"id": "TP-Link", "cve": None, "sev": "medium", "summary": tp["hinweis"][:160], "text": tp["hinweis"]}],
                     url="https://support.omadanetworks.com/us/download/software/omada-controller/")

    # ------------------------------------------------------------------ BSI/CERT-Bund
    WID_SEV = {"kritisch": "critical", "hoch": "high", "mittel": "medium", "niedrig": "low"}
    DISTRO_VER = re.compile(r"deb\d+u\d+|ubuntu")   # Paketversion der Distribution: nur dann ist die OSV-Aussage zu Backports verlaesslich

    def check_wid(self, now, snaps=None, versions=None):
        """Mit Register-Abschnitt 'wid_bestand' versionsgenau (nur Meldungen, die zum Bestand passen, werden Befunde), sonst pauschal."""
        if not self.reg.get("wid_bestand"):
            return self.check_wid_pauschal(now)
        n = len(self.out)
        try:
            self.check_wid_bestand(now, snaps or {}, versions or {})
        except Exception as e:  # noqa: BLE001
            del self.out[n:]
            self.wid_summary = None
            self.notes.append("BSI-Abgleich nicht möglich (%s): pauschale Meldung" % type(e).__name__)
            self.check_wid_pauschal(now)

    @staticmethod
    def wid_sev(title):
        m = re.search(r"\[(kritisch|hoch|mittel|niedrig)\]", title or "", re.I)
        return Matcher.WID_SEV.get(m.group(1).lower()) if m else None

    def wid_instances(self, spec, snaps, versions):
        """Installierte Exemplare des Produkts: Pakete in Hosts und Containern, Anwendungen aus dem Register, PHP-Pakete einer Anwendung (composer.lock)."""
        out, seen, names = [], set(), set(spec.get("pakete") or [])
        for key, h in snaps.items():
            if not names:
                break
            eco = eco_for(h["kv"].get("ID", ""), h["kv"].get("VERSION_ID", ""))
            for b, src, ver in h["pkgs"]:
                if (b in names or src in names) and (key, "host", src, ver) not in seen:
                    seen.add((key, "host", src, ver))
                    out.append({"wo": "%s (Host)" % h["label"], "name": src, "ver": ver, "eco": eco, "art": "paket"})
            for iid, blk in h["inner"].items():
                ieco = eco_for(blk["os_id"], blk["os_ver"])
                for p in blk["pkgs"]:
                    if (p[0] in names or p[1] in names) and (key, iid, p[1], p[2]) not in seen:
                        seen.add((key, iid, p[1], p[2]))
                        cn = [x["name"] for x in h["containers"] if x["iid"] == iid] or [blk["container"]]
                        out.append({"wo": "%s: %s" % (h["label"], ", ".join(cn[:3])), "name": p[1], "ver": p[2], "eco": ieco, "art": "paket"})
        comps = {c["id"]: c for c in self.reg["komponenten"]}
        cid = spec.get("komponente")
        if cid in comps:
            ver = (versions.get(cid) or {}).get("version")
            out.append({"wo": comps[cid]["name"], "name": comps[cid]["name"], "ver": ver, "eco": None, "art": "app"})
        cp = spec.get("composer")
        if cp and cp.get("komponente") in comps:
            base = (versions.get(cp["komponente"]) or {}).get("version")
            lock = self.f.composer_version(cp["repo"], "v" + str(base).lstrip("v"), cp["paket"]) if base else None
            out.append({"wo": "%s (in %s)" % (cp["name"], comps[cp["komponente"]]["name"]), "name": cp["name"], "ver": lock, "eco": None, "art": "app"})
        return out

    def wid_verdict(self, spec, inst, adv):
        """Ein installiertes Exemplar gegen eine BSI-Meldung -> ('ja' | 'nein' | 'unklar', Grund, [offene CVE])."""
        if not adv:
            return "unklar", "Einzelheiten der Meldung nicht abrufbar", []
        ver, cves = inst["ver"], set(adv["cves"])
        if not ver:
            return "unklar", "Version nicht ermittelbar", []
        words, nots = [w.lower() for w in spec.get("produkt", [])], [w.lower() for w in spec.get("nicht", [])]
        rows = [p for p in adv["produkte"] if (not words or any(w in p["text"] for w in words)) and not any(n in p["text"] for n in nots)]
        cons = [p for p in rows if p["ver"]]
        if inst["art"] == "paket":
            dist = (inst["eco"] or "").split(":")[0]
            distro = dist in ("Debian", "Ubuntu") and bool(self.DISTRO_VER.search(ver))
            hits = self.osv_hits.get((inst["eco"], inst["name"], ver))
            if hits is not None:
                open_c = sorted({c for vid in hits for c in cve_of(vid)} & cves)
                if open_c:
                    return "ja", "%s-Paket %s: %d von %d CVE noch offen" % (dist or "Paket", ver, len(open_c), len(cves)), open_c
                if distro:
                    return "nein", "%s führt keine dieser CVE für %s als offen" % (dist, ver), []
            elif distro:
                return "unklar", "OSV-Datenbank nicht erreichbar", []
            ver = re.sub(r"-r\d+$", "", ver)   # Alpine u. a. folgen den Versionen des Herstellers: Fix-Grenzen der Meldung gelten
        else:
            # genaue Bereiche aus den OSV-Datensaetzen der CVE; die BSI-Grenzen sind grob (z. B. '<0.32.0', obwohl die Luecke erst bei 0.30.0 beginnt)
            ordered = sorted(cves)[:8] if 0 < len(cves) <= 8 else []
            vs = [(c, osv_range_verdict(self.f.osv_record(c), ver)) for c in ordered]
            if any(v is True for _c, v in vs):
                return "ja", "Version %s liegt im betroffenen Bereich" % ver, [c for c, v in vs if v is True]
            if vs and all(v is False for _c, v in vs):
                return "nein", "Version %s liegt außerhalb der betroffenen Bereiche (OSV)" % ver, []
        if not rows:
            return "nein", "Meldung betrifft andere Produktlinien", []
        if not cons:
            return "unklar", "Meldung nennt keine lesbare Versionsgrenze", []
        lim = ", ".join(sorted({"%s%s" % (c["op"], c["ver"]) for c in cons}, key=nums))[:60]
        v = constraint_verdict(ver, cons)
        if v is True:
            return "ja", "Version %s liegt unter der Fix-Grenze der Meldung (%s)" % (ver, lim), []
        if v is False:
            return "nein", "Version %s liegt ab der Fix-Grenze der Meldung (%s)" % (ver, lim), []
        return "unklar", "Version %s lässt sich mit den Grenzen (%s) nicht sicher vergleichen" % (ver, lim), []

    def check_wid_bestand(self, now, snaps, versions):
        items = self.f.wid_items()
        if items is None:
            self.notes.append("BSI-WID nicht lesbar: es gelten die zuletzt gemerkten Meldungen")
        best, kws = self.reg["wid_bestand"], self.reg.get("wid_stichworte", {})
        rows = []
        for it in items or []:
            m = WID_ID.search(it.get("link", ""))
            title = it["title"].lower()
            name = next((n for n, words in kws.items() if any(w in title for w in words)), None)
            if m and name and best.get(name) and not best[name].get("allgemein") and not best[name].get("eigener_befund"):
                rows.append({"id": "WID-SEC-%s-%s" % m.groups(), "title": it["title"], "link": it["link"], "pub": it["pub"], "kw": name})
        by = {}
        for e in self.f.wid_remember(rows):
            if best.get(e["kw"]) and not best[e["kw"]].get("allgemein") and not best[e["kw"]].get("eigener_befund"):
                by.setdefault(e["kw"], []).append(e)
        csaf = {}
        summary = {"ts": now, "geprueft": 0, "betroffen": 0, "produkte": [], "eigene": sorted(n for n, s in best.items() if isinstance(s, dict) and s.get("eigener_befund"))}
        hit_ids = set()
        for name, es in sorted(by.items()):
            spec, es = best[name], sorted(by[name], key=lambda x: x["id"])
            P = {"name": name, "gemerkt": len(es), "betroffen": [], "unklar": [], "nicht_betroffen": [], "hinweis": ""}
            summary["produkte"].append(P)
            summary["geprueft"] += len(es)
            insts = self.wid_instances(spec, snaps, versions)
            if not insts:
                P["hinweis"] = "nicht im Bestand"
                continue
            res = []
            for inst in insts:
                ja, unk, nein = [], [], 0
                for e in es:
                    if e["id"] not in csaf:
                        csaf[e["id"]] = self.f.wid_csaf(e["id"])
                    v, why, cves = self.wid_verdict(spec, inst, csaf[e["id"]])
                    if v == "ja":
                        ja.append((e, why, cves))
                    elif v == "unklar":
                        unk.append((e, why))
                    else:
                        nein += 1
                res.append((inst, ja, unk, nein))
                (P["betroffen"] if ja else P["unklar"] if unk else P["nicht_betroffen"]).append({"wo": inst["wo"], "ver": inst["ver"], "n": len(ja) or len(unk) or nein})
            hit = [r for r in res if r[1]]
            comp = {"id": "wid", "name": "BSI-Meldungen", "host": "", "art": "meldung"}
            key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            if hit:
                amap = {}
                for inst, ja, _u, _n in hit:
                    for e, why, cves in ja:
                        a = amap.setdefault(e["id"], {"e": e, "wo": [], "cves": set()})
                        a["wo"].append("%s: %s" % (inst["wo"], why))
                        a["cves"] |= set(cves)
                hit_ids |= set(amap)
                ordered = sorted(amap.values(), key=lambda a: (-SEV_RANK.get(self.wid_sev(a["e"]["title"]), 0), a["e"]["id"]))
                worst = max((self.wid_sev(a["e"]["title"]) for a in ordered), key=lambda s: SEV_RANK.get(s, 0))
                parts = ["Betroffen: " + "; ".join("%s (%s)" % (r[0]["wo"], r[0]["ver"]) for r in hit)[:260] + "."]
                if P["nicht_betroffen"]:
                    parts.append("Nicht betroffen: " + "; ".join("%s (%s)" % (x["wo"], x["ver"]) for x in P["nicht_betroffen"])[:220] + ".")
                if P["unklar"]:
                    parts.append("Nicht sicher prüfbar: " + "; ".join(x["wo"] for x in P["unklar"])[:160] + ".")
                parts.append("Die Meldungen sind allgemein gehalten; geprüft wurde, welche der genannten CVE für die installierte Paketversion noch offen sind bzw. ob die Version unter der Fix-Grenze liegt.")
                self.add(comp, key, "BSI/CERT-Bund · %s: %d Meldung(en) betreffen %s" % (name, len(ordered), ", ".join(r[0]["wo"] for r in hit)[:90]), "BSI WID", basis="wid", floor="hint",
                         max_floor="hint", sev=worst, installed="; ".join(sorted({r[0]["ver"] for r in hit}))[:80], cves=sorted({c for a in ordered for c in a["cves"]})[:40], url=ordered[0]["e"]["link"],
                         detail=" ".join(parts), advisories=[{"id": a["e"]["id"], "cve": None, "sev": self.wid_sev(a["e"]["title"]), "summary": "; ".join(a["wo"])[:160], "text": a["e"]["title"],
                                                              "url": a["e"]["link"], "published": (csaf.get(a["e"]["id"]) or {}).get("initial") or None} for a in ordered[:8]])
            else:
                unk_hi = [(e, why) for _i, _j, unk, _n in res for e, why in unk if self.wid_sev(e["title"]) in ("high", "critical")]
                if unk_hi:
                    uniq = {e["id"]: (e, why) for e, why in unk_hi}
                    self.add(comp, key, "BSI/CERT-Bund · %s: %d Meldung(en) mit hohem Grad lassen sich nicht prüfen" % (name, len(uniq)), "BSI WID", basis="wid", floor="hint", max_floor="hint",
                             sev="high", url=next(iter(uniq.values()))[0]["link"], detail="Der Abgleich mit der installierten Version war nicht eindeutig: " + "; ".join(sorted({w for _e, w in uniq.values()}))[:240] + ".",
                             advisories=[{"id": e["id"], "cve": None, "sev": self.wid_sev(e["title"]), "summary": why[:160], "text": e["title"], "url": e["link"]} for e, why in list(uniq.values())[:8]])
        summary["betroffen"] = len(hit_ids)
        self.wid_summary = summary

    def check_wid_pauschal(self, now):
        items = self.f.wid_items()
        if items is None:
            self.notes.append("BSI-WID nicht lesbar")
            return
        mine = {}
        for c in self.reg["komponenten"]:
            for k in c.get("kev", []):
                mine.setdefault(k.lower(), c)
        kws = self.reg.get("wid_stichworte", {})
        lim = now - 14 * 86400
        by_kw = {}
        for it in items:
            try:
                ts = time.mktime(time.strptime(it["pub"][:25], "%a, %d %b %Y %H:%M:%S"))
            except ValueError:
                ts = now
            if ts < lim:
                continue
            title = it["title"].lower()
            for name, words in kws.items():
                if any(w in title for w in words):
                    by_kw.setdefault(name, []).append(it)
                    break
        generic = {"Linux-Kernel", "Python", "Ubuntu", "Debian", "Docker", "OpenSSL"}   # decken fast jede Woche etwas ab: nur zaehlen, wenn "kritisch"
        rows = []
        for name, its in by_kw.items():
            its = [i for i in its if name not in generic or "[kritisch]" in i["title"].lower()]
            for i in its:
                rows.append((name, i))
        if rows:
            comp = {"id": "wid", "name": "BSI-Meldungen", "host": "", "art": "meldung"}
            names = sorted({n for n, _i in rows})
            self.add(comp, "wid", "BSI/CERT-Bund: %d Meldung(en) zu den eingesetzten Produkten (%s)" % (len(rows), ", ".join(names)[:80]), "BSI WID", basis="wid", floor="hint", max_floor="hint",
                     url=rows[0][1]["link"], detail="Die Meldungen sind allgemein gehalten; der genaue Abgleich mit den installierten Versionen steht in den übrigen Befunden.",
                     advisories=[{"id": i["title"][:40], "cve": None, "sev": None, "summary": "%s: %s" % (n, i["title"][:140]), "text": i["title"], "url": i["link"]} for n, i in rows[:8]])

    # ------------------------------------------------------------------ Gesamtlauf
    def run(self, versions, snaps, now):
        """versions: {comp_id: {'version', 'quelle', 'alter_s'}}"""
        try:
            self.kev, self.kev_date = self.f.kev()
        except Exception:  # noqa: BLE001
            self.kev = {}
            self.notes.append("CISA-KEV-Katalog nicht lesbar: Prüfung auf ausgenutzte Lücken eingeschränkt")
        for comp in self.reg["komponenten"]:
            v = versions.get(comp["id"], {})
            ver = v.get("version")
            st = self.status.setdefault(comp["id"], {})
            st.update({"version": ver, "quelle": v.get("quelle"), "alter_s": v.get("alter_s")})
            if comp["art"] in ("app", "php"):
                if ver:
                    self.check_app(comp, ver)
                else:
                    st["hinweis"] = "Version unbekannt: Advisories nicht prüfbar"
                    if v.get("image_datum"):
                        self.check_app_unversioned(comp, v["image_datum"])
            if comp["art"] == "kernel":
                self.check_kernel(comp, ver, snaps)
            self.check_eol(comp)
            self.check_vendor(comp, ver, snaps)
        self.check_inventory(snaps, now)
        self.check_packages(snaps)
        self.check_wid(now, snaps, versions)
        self.check_ugos(snaps)
        self.enrich(now)
        self.apply_ugos_cap()
        return self.out

    # ------------------------------------------------------------------ UGOS: Update vorhanden? Sonst nur Hinweise
    def _src(self, name, *args):
        fn = getattr(self.f, name, None)
        if not fn:
            return None
        try:
            return fn(*args)
        except Exception:  # noqa: BLE001
            return None

    def check_ugos(self, snaps=None):
        """Liegt fuer das NAS (UGOS) ein Firmware-Update vor? Alles automatisch, ohne Eintrag des Betreibers:
        neueste Version = hoechste aus den offiziellen Update Notes des Wissenscenters und der Community-Uebersicht (Forum); installierte Version = aus dem
        juengsten Paketbau der NAS abgeleitet (guard_ugos.derive_installed), Rueckfall: Eintrag `ugos.installiert` im Register (nur falls vorhanden).
        update: True = Update verfuegbar, False = die installierte ist die neueste, None = nicht feststellbar (dann wird NICHTS begrenzt)."""
        spec = self.reg.get("ugos")
        self.ugos, self.ugos_notes = None, None
        if not spec:
            return
        host = (spec.get("hosts") or [None])[0]
        serie = spec.get("serie") or U.SERIES_DEFAULT
        releases = self._src("ugos_releases")
        official = self._src("ugos_official")
        legacy = None if releases else self._src("ugos_latest")   # nur die alte Einzelabfrage (nur die neueste Version), z. B. in Tests
        rel = [r for r in (releases or []) if serie.lower() in (r.get("serie") or "").lower()]
        latest_c = rel[0]["version"] if rel else (legacy or {}).get("version")
        datum_c = rel[0].get("datum") if rel else (legacy or {}).get("datum")
        fw_o = U.vmax([v for a in (official or []) for v in a.get("firmware", [])])
        latest = U.vmax([latest_c, fw_o])
        # installierte Version
        snap = (snaps or {}).get(host) or {}
        der = U.derive_installed((snap.get("ugos") or {}).get("pkgs"), releases, serie) if releases else None
        inst, how, beleg = None, None, ""
        if der and der.get("version"):
            inst, how = der["version"], "abgeleitet"
            beleg = "jüngster Paketbau am %s (%s), erste Veröffentlichung danach am %s" % (der["bau"], der["paket"], der["datum"])
        elif (spec.get("installiert") or "").strip():
            inst, how, beleg = spec["installiert"].strip(), "Register", "Eintrag im Register (Stand %s)" % (spec.get("installiert_stand") or "unbekannt")
        u = {"installiert": inst, "installiert_methode": how, "beleg": beleg, "neueste": latest, "datum": datum_c if latest == latest_c else None,
             "neueste_quelle": None, "update": None, "hosts": list(spec.get("hosts") or []), "hinweis": "", "in_notes": [], "modell": None,
             "offiziell": None, "quelle": getattr(self.f, "UGOS_URL", None) or "ugreen-forum.de"}
        if official:
            o = official[0]
            u["offiziell"] = {"titel": o.get("titel"), "stand": o.get("stand"), "firmware": fw_o, "url": o.get("url")}
        if latest:
            u["neueste_quelle"] = "offiziell" if latest == fw_o else "Community (offiziell noch nicht veröffentlicht)"
        # Release Notes der neuesten Version (Forum-Thread, sonst offizieller Artikel) fuer CVE-Abgleich und Modell
        if latest and rel and rel[0]["version"] == latest and rel[0].get("thread"):
            th = self._src("ugos_thread", rel[0]["thread"])
            if th and th.get("text"):
                self.ugos_notes = {"version": latest, "quelle": "Forum-Thread", "text": th["text"], "cves": th.get("cves") or []}
        if not self.ugos_notes and latest and latest == fw_o:
            art = next((a for a in official if latest in a.get("firmware", [])), None)
            if art:
                self.ugos_notes = {"version": latest, "quelle": "Wissenscenter", "text": art["text"], "cves": art.get("cves") or []}
        if not latest:
            u["hinweis"] = "Update-Prüfung nicht möglich (weder Wissenscenter noch Versionsübersicht lesbar)"
            self.notes.append("UGOS-Update-Prüfung nicht möglich: Meldungen zum NAS werden nicht begrenzt")
        elif not inst:
            u["hinweis"] = "installierte Version nicht ermittelbar" + (" (%s)" % der["grund"] if der and der.get("grund") else "")
            self.notes.append("UGOS: installierte Version nicht ermittelbar: Meldungen zum NAS werden nicht begrenzt")
        else:
            avail = vercmp(inst, latest) < 0
            u["update"] = avail
            src = "" if u["neueste_quelle"] == "offiziell" else " (%s)" % u["neueste_quelle"]
            u["hinweis"] = ("UGOS-Update verfügbar: %s%s, installiert %s" % (latest, src, inst)) if avail else                 "UGOS %s ist die neueste Version%s: kein Update verfügbar" % (inst, (", Stand %s" % u["datum"]) if u["datum"] else "")
        self.ugos = u
        st = self.status.get(spec.get("komponente") or "")
        if st is not None:
            st["hinweis"] = u["hinweis"]   # nur der Hinweistext: 'neueste' meint beim Kernel die Kernelversion, nicht die UGOS-Firmware

    @staticmethod
    def ugos_bound(f, hosts):
        """Gehoert der Befund zum UGOS-Host, den der Betreiber nur ueber ein UGOS-Update aendern kann (Hersteller-Kernel, Host-Pakete)?"""
        if f.get("comp") == "paket":
            return bool(f.get("nur_host")) and set(f["nur_host"]) <= hosts
        return f.get("host") in hosts and f.get("basis") in ("kernel-hersteller", "pending")

    def apply_ugos_cap(self):
        """Solange kein UGOS-Update vorliegt, sind Befunde zum UGOS-Host hoechstens ein Hinweis (der Betreiber kann nichts aendern). Die Signatur
        bleibt unveraendert, damit bestaetigte Befunde bestaetigt bleiben; sobald ein Update vorliegt, gelten wieder die normalen Grade."""
        u = self.ugos
        if not u:
            return
        hosts = set(u["hosts"])
        if self.ugos_notes:   # welche der offenen CVE des UGOS-Hosts nennen die Release Notes der neuesten Version?
            u["in_notes"] = sorted(set(self.ugos_notes["cves"]) & {c for f in self.out if self.ugos_bound(f, hosts) for c in f["cves"]})
        if u.get("update") is not False:
            return
        for f in self.out:
            if not self.ugos_bound(f, hosts):
                continue
            f["ugos_cap"] = True
            if RANK[f["floor"]] > RANK["hint"]:
                f["floor"] = "hint"
            f["aktion"] = "ugos_warten"
            f["detail"] = ("Kein UGOS-Update verfügbar (UGOS %s ist die neueste Version): höchstens Hinweis, bis UGREEN ein Update liefert. " % u["installiert"]) + (f.get("detail") or "")

    # ------------------------------------------------------------------ Anreicherung und Mindestgrad
    def enrich(self, now):
        cves = {c for f in self.out for c in f["cves"] if c.startswith("CVE-")}
        epss = self.f.epss(cves) if cves else {}
        for f in self.out:
            es = [epss[c][0] for c in f["cves"] if c in epss]
            f["epss"] = max(es) if es else f.get("epss")
            f["floor"] = self.floor_of(f)
            f["sig"] = sig_of(f["installed"], f["fixed"], sorted(f["cves"]), f["kev"], [a.get("id") for a in f["advisories"]], f["floor"], sorted(f.get("held", [])))
            f["aktion"] = self.aktion_of(f)

    @staticmethod
    def floor_of(f):
        cap = f.get("max_floor", "crit")
        if f.get("floor"):
            fl = f["floor"]
        elif f["kev"] and f.get("basis") in ("advisory-version", "paket-fix", "kernel-ubuntu"):
            fl = "crit"
        elif f["kev"]:
            fl = "warn"
        elif f.get("sev") == "critical":
            fl = "warn"
        elif f.get("sev") == "high" or (f.get("epss") or 0) >= 0.5:
            fl = "warn" if f["fix_available"] else "hint"
        else:
            fl = "hint"
        return fl if RANK[fl] <= RANK[cap] else cap

    @staticmethod
    def aktion_of(f):
        if f["floor"] == "crit" and not f["fix_available"] and f["kev"]:
            return "isolieren"
        if f.get("blocked_by_hold"):
            return "haltemarkierung"
        if f["fix_available"]:
            return "update"
        if f.get("basis") in ("eol",):
            return "ersetzen"
        return "beobachten"
