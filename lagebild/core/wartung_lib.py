"""Wartung: Auswertung der Rohausgaben des Wartungs-Agenten und feste Risikoregeln fuer Update-Pruefungen.

Der Agent (wartung/wartung_agent.py) liefert nur Rohtext von festen, lesenden Abfragen. Hier wird daraus (ohne Modell) eine
Faktenlage und ein **Mindest-Risiko** berechnet, das Qwen spaeter nur erhoehen, nie senken darf. Befehle fuer den Menschen entstehen
ebenfalls hier aus festen Vorlagen, nie aus Modelltext.
"""
import json
import re
import time

INST = re.compile(r"^Inst (?P<n>\S+)(?: \[(?P<old>[^\]]+)\])? \((?P<new>\S+) (?P<orig>.*?) \[(?P<arch>[^\]]+)\]\)")
REMV = re.compile(r"^Remv (?P<n>\S+)(?: \[(?P<old>[^\]]+)\])?")
SECTIONS = {
    "The following packages will be upgraded:": "upgrade",
    "The following NEW packages will be installed:": "neu",
    "The following packages will be REMOVED:": "entfernen",
    "The following packages have been kept back:": "zurueckgehalten",
    "The following upgrades have been deferred due to phasing:": "gestaffelt",
    "The following packages were automatically installed and are no longer required:": "autoremove",
}
SUMMARY = re.compile(r"(\d+) upgraded, (\d+) newly installed, (\d+) to remove and (\d+) not upgraded")

# Kategorien nach Paketname; die Reihenfolge entscheidet
CATEGORIES = [
    ("kernel", re.compile(r"^linux-(image|modules|headers|buildinfo)(-|$)|^linux-nvidia(-hwe-[\d.]+)?$|^nvidia-l4t-(kernel|display-kernel)")),
    ("boot", re.compile(r"^nvidia-l4t-(bootloader|initrd|jetson-orin)|^tegra-|^nvidia-l4t-.*bootloader")),
    ("treiber", re.compile(r"^(libnvidia-(compute|gl|decode|encode|fbc|cfg|common|extra|ifr)|nvidia-(utils|compute-utils|driver|kernel|firmware|fabricmanager|persistenced)|xserver-xorg-video-nvidia)|^nvidia-l4t-")),
    ("sonstige", re.compile(r"^linux-.*tools")),   # Kernel-Werkzeuge sind kein Kernel
    ("container", re.compile(r"^(docker|containerd|runc|nvidia-container|libnvidia-container)")),
    ("dgx", re.compile(r"^dgx-|^nvidia-(spark|dgx|redfish|disable-aqc)")),
    ("gpu_sonst", re.compile(r"nvidia|^cuda|^libcu|^nccl|^libxnvctrl")),
    ("boot", re.compile(r"^(grub|shim|efibootmgr|initramfs|fwupd|mokutil)")),
    ("system", re.compile(r"^(libc6|libc-bin|libc-dev|locales|systemd|udev|libudev|dbus|openssh|libssl|openssl|sudo|apt$|apt-utils|libapt|dpkg|netplan|network|ufw|nftables|iptables|libpam|login$|passwd|util-linux|libsystemd|ca-certificates|snapd|cloud-init)")),
    ("desktop", re.compile(r"gnome|gvfs|gstreamer|freerdp|hplip|sane|cups|libsoup|gir1\.2|printer-driver|gphoto|xorg|wayland|libwinpr|libmspack|libhpmud")),
    ("java", re.compile(r"^openjdk|^ca-certificates-java")),
]
# Pakete, deren Aktualisierung Dienste neu starten laesst (Bibliotheken, die fast jeder Prozess nutzt)
RESTART_PKGS = re.compile(r"^(libc6$|libc-bin$|systemd$|libsystemd|libssl|openssl|openssh|dbus|udev|libpam)")


def category(name):
    for c, rx in CATEGORIES:
        if rx.search(name):
            return c
    return "sonstige"


def parse_apt_sim(text):
    """Ausgabe von 'apt-get -s full-upgrade' (LC_ALL=C) -> Pakete und Zaehler."""
    inst, remv, sec, cur = [], [], {k: [] for k in SECTIONS.values()}, None
    summary = None
    for ln in (text or "").split("\n"):
        m = INST.match(ln)
        if m:
            inst.append({"name": m["n"], "alt": m["old"], "neu": m["new"], "quelle": m["orig"], "sicherheit": "-security" in m["orig"], "arch": m["arch"]})
            continue
        m = REMV.match(ln)
        if m:
            remv.append({"name": m["n"], "alt": m["old"]})
            continue
        if ln in SECTIONS:
            cur = SECTIONS[ln]
            continue
        if ln.startswith("  ") and cur:
            sec[cur] += ln.split()
            continue
        cur = None
        m = SUMMARY.search(ln)
        if m:
            summary = {"aktualisiert": int(m[1]), "neu": int(m[2]), "entfernt": int(m[3]), "nicht_aktualisiert": int(m[4])}
    return {"inst": inst, "remv": remv, "abschnitte": sec, "summe": summary}


def kv(text):
    out = {}
    for ln in (text or "").split("\n"):
        if "=" in ln:
            k, v = ln.split("=", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


def _ok(c):
    return bool(c) and c.get("rc") == 0


def parse_agent(raw, now=None):
    """Antwort des Agenten (/check) -> Faktenlage (alles ohne Modell). Fehlende oder fehlgeschlagene Abfragen stehen unter 'luecken'."""
    now = now or time.time()
    ch = (raw or {}).get("checks") or {}
    gaps = [k for k in ("apt_sim_full", "apt_check", "apt_holds", "dpkg_audit", "disk", "docker_ps") if not _ok(ch.get(k))]
    sim_txt = (ch.get("apt_sim_full") or {}).get("out", "") + (ch.get("apt_sim_upgrade") or {}).get("out", "")
    gesperrt = bool(re.search(r"operation is not allowed", sim_txt))   # UGOS (NAS) verbietet apt-Upgrades ausdruecklich
    clean = re.sub(r"\x1b\[[0-9;]*m", "", sim_txt)
    zeilen = [x.strip() for x in clean.split("\n") if x.strip() and not set(x.strip()) <= set("!") and not x.startswith(("NOTE", "Reading", "Building", "Calculating"))]
    sperr_hinweis = " ".join(dict.fromkeys(zeilen))[:230] if gesperrt else None
    sim = parse_apt_sim((ch.get("apt_sim_full") or {}).get("out", ""))
    sec = {i["name"]: i for i in sim["inst"]}
    up_list = {}
    for ln in (ch.get("apt_upgradable") or {}).get("out", "").split("\n"):
        m = re.match(r"^(\S+?)/(\S+) (\S+) (\S+) \[upgradable from: (\S+)\]", ln)
        if m:
            up_list[m[1]] = {"suites": m[2], "sicherheit": "security" in m[2]}
    for n, i in sec.items():   # Sicherheitsmarkierung aus beiden Quellen
        if n in up_list and up_list[n]["sicherheit"]:
            i["sicherheit"] = True
    pkgs = []
    for i in sim["inst"]:
        pkgs.append(dict(i, kategorie=category(i["name"]), neustart_dienste=bool(RESTART_PKGS.search(i["name"])) and i["alt"] is not None))
    holds = [x.strip() for x in (ch.get("apt_holds") or {}).get("out", "").split("\n") if x.strip()]
    kernels = []
    for ln in (ch.get("kernels") or {}).get("out", "").split("\n"):
        p = ln.split("\t")
        if len(p) == 3 and p[0].startswith("linux-image-") and re.search(r"\d", p[0]) and "ok installed" in p[2] and not p[0].startswith("linux-image-unsigned"):
            if re.match(r"linux-image-\d", p[0]):
                kernels.append({"paket": p[0], "version": p[1], "gehalten": p[2].startswith("hold")})
    run_kernel = (ch.get("uname") or {}).get("out", "").strip()
    containers = []
    pol = {}
    for ln in (ch.get("docker_restart_policies") or {}).get("out", "").split("\n"):
        p = ln.split("|")
        if len(p) == 3:
            pol[p[0].lstrip("/")] = p[1]
    for ln in (ch.get("docker_ps") or {}).get("out", "").split("\n"):
        p = ln.split("|")
        if len(p) >= 4:
            containers.append({"name": p[1], "image": p[2], "status": p[3], "neustart_regel": pol.get(p[1], "")})
    di = kv((ch.get("docker_info") or {}).get("out", "").replace(" ", "\n"))
    gpu_apps = []
    for ln in (ch.get("gpu_apps") or {}).get("out", "").split("\n"):
        p = [x.strip() for x in ln.split(",")]
        if len(p) == 3:
            m = re.match(r"(\d+)", p[2])
            gpu_apps.append({"prozess": p[1], "mib": int(m[1]) if m else None})
    gpu = [x.strip() for x in (ch.get("gpu") or {}).get("out", "").split(",")]
    disk = []
    try:
        disk = json.loads((ch.get("disk") or {}).get("out") or "[]")
    except ValueError:
        pass
    stamp = {}
    try:
        stamp = json.loads((ch.get("apt_stamp") or {}).get("out") or "{}")
    except ValueError:
        pass
    newest = max([v for v in (stamp.get("update_success_stamp"), stamp.get("newest_list")) if v] or [0]) or None
    up = (ch.get("uptime") or {}).get("out", "").split()
    rr = _ok(ch.get("reboot_required"))
    osr, dgx = kv((ch.get("os_release") or {}).get("out", "")), kv((ch.get("dgx_release") or {}).get("out", ""))
    hist = (ch.get("apt_history") or {}).get("out", "")
    last_hist = re.findall(r"Start-Date: (\S+ \S+)", hist)
    return {
        "host": raw.get("host") if isinstance(raw, dict) else None, "ts": (raw or {}).get("ts") or now, "luecken": gaps,
        "os": osr.get("PRETTY_NAME"), "dgx_version": dgx.get("DGX_SWBUILD_VERSION"), "dgx_ota": dgx.get("DGX_OTA_VERSION"),
        "laufender_kernel": run_kernel, "kernel_installiert": kernels, "kernel_aus_paket": any(k["paket"] == "linux-image-" + run_kernel for k in kernels),
        "apt_gesperrt": gesperrt, "apt_hinweis": sperr_hinweis,
        "rueckfall_kernel": [k["version"] for k in kernels if run_kernel and k["paket"] != "linux-image-" + run_kernel] if any(k["paket"] == "linux-image-" + run_kernel for k in kernels) else [], "laufzeit_tage": round(float(up[0]) / 86400, 1) if up and re.match(r"[\d.]+$", up[0]) else None,
        "paketlisten_alter_h": round((now - newest) / 3600, 1) if newest else None,
        "simulation": {"summe": sim["summe"], "abschnitte": sim["abschnitte"], "pakete": pkgs, "entfernt": sim["remv"]},
        "gehalten": holds, "apt_check_ok": _ok(ch.get("apt_check")) and "E:" not in (ch.get("apt_check") or {}).get("out", "") + (ch.get("apt_check") or {}).get("err", ""),
        "dpkg_audit": [x for x in (ch.get("dpkg_audit") or {}).get("out", "").split("\n") if x.strip()],
        "neustart_markiert": rr, "neustart_pakete": [x.strip() for x in (ch.get("reboot_required_pkgs") or {}).get("out", "").split("\n") if x.strip()],
        "docker": {"live_restore": di.get("live-restore"), "laufend": int(di["running"]) if di.get("running", "").isdigit() else None, "version": di.get("version"), "container": containers},
        "gpu": {"name": gpu[0] if gpu and gpu[0] else None, "treiber": gpu[1] if len(gpu) > 1 else None, "prozesse": gpu_apps},
        "platten": disk, "fehlgeschlagene_dienste": [x for x in (ch.get("failed_units") or {}).get("out", "").split("\n") if x.strip()],
        "systemzustand": (ch.get("system_state") or {}).get("out", "").strip() or None, "letzte_apt_laeufe": last_hist[-3:],
    }


def gib(b):
    return round(b / 1024 ** 3, 1)


def risiko(f):
    """Festes Mindest-Risiko und Sperrgruende aus der Faktenlage. -> {'floor','sperren','gruende','neustart','neustart_gruende','hinweise'}.

    Stufen: niedrig < mittel < hoch. 'sperren' sind Gruende, aus denen eine Ausfuehrung so nicht empfohlen werden darf."""
    sim = f["simulation"]
    pk = sim["pakete"]
    sperren, gruende, hinweise = [], [], []
    stufe = 0   # 0 niedrig, 1 mittel, 2 hoch

    def up(n, text):
        nonlocal stufe
        stufe = max(stufe, n)
        gruende.append(text)
    gesperrt = bool(f.get("apt_gesperrt"))
    if gesperrt:
        sperren.append("Der Hersteller sperrt Paket-Updates ueber apt: %s Updates kommen nur vom Hersteller (UGOS-Update), nicht ueber diesen Weg" % (f.get("apt_hinweis") or ""))
    for g in f["luecken"]:
        if gesperrt and g in ("apt_sim_full", "apt_check"):
            continue   # bei gesperrtem apt sagen diese Abfragen nichts
        sperren.append("Abfrage '%s' fehlgeschlagen: die Lage ist unvollstaendig" % g)
    if not f["apt_check_ok"] and not gesperrt:
        sperren.append("apt meldet beschaedigte Abhaengigkeiten (apt-get check)")
    if f["dpkg_audit"]:
        sperren.append("dpkg meldet halb installierte Pakete (%d)" % len(f["dpkg_audit"]))
    root = next((p for p in f["platten"] if p["pfad"] == "/"), None)
    if root and root["frei"] < 5 * 1024 ** 3:
        sperren.append("Weniger als 5 GB frei auf / (%s GB)" % gib(root["frei"]))
    efi = next((p for p in f["platten"] if p["pfad"] == "/boot/efi"), None)
    if efi and efi["frei"] < 20 * 1024 ** 2 and any(p["kategorie"] == "kernel" for p in pk):
        sperren.append("Zu wenig Platz auf /boot/efi fuer einen neuen Kernel")
    if f["fehlgeschlagene_dienste"]:
        up(1, "%d Dienst(e) sind schon vor dem Update fehlgeschlagen" % len(f["fehlgeschlagene_dienste"]))
    if f.get("systemzustand") not in (None, "running"):
        up(1, "Systemzustand ist '%s', nicht 'running'" % f["systemzustand"])
    if sim["entfernt"]:
        up(2, "Das Update wuerde %d Paket(e) entfernen: %s" % (len(sim["entfernt"]), ", ".join(r["name"] for r in sim["entfernt"][:8])))
    cats = {}
    for p in pk:
        cats.setdefault(p["kategorie"], []).append(p["name"])
    if cats.get("kernel"):
        up(2 if cats.get("treiber") else 1, "Kernel-Pakete werden aktualisiert (%d): Neustart noetig" % len(cats["kernel"]))
    if cats.get("container"):
        live = f["docker"].get("live_restore") == "true"
        up(1, "Container-Laufzeit wird aktualisiert (%s)%s" % (", ".join(cats["container"][:4]), "" if live else ": ohne live-restore starten alle Container neu"))
    held = f["gehalten"]
    if cats.get("treiber"):
        skew = any(re.search(r"nvidia-(driver|kernel)", h) or category(h) == "kernel" for h in held)
        up(2 if skew else 1, "NVIDIA-Treiberpakete werden aktualisiert (%s)%s" % (", ".join(cats["treiber"][:4]), ": Kernelmodul und Bibliotheken koennten auseinanderlaufen, weil Treiber/Kernel gehalten sind" if skew else ""))
    if cats.get("gpu_sonst"):
        hinweise.append("%d weitere NVIDIA-/CUDA-Pakete ohne Treiberkern werden aktualisiert (%s)" % (len(cats["gpu_sonst"]), ", ".join(cats["gpu_sonst"][:4])))
    if any(p["neustart_dienste"] for p in pk):
        up(1, "Systembibliotheken (%s) werden aktualisiert: betroffene Dienste muessen neu starten" % ", ".join(sorted({p["name"] for p in pk if p["neustart_dienste"]})[:5]))
    if cats.get("dgx"):
        hinweise.append("DGX-OS-Pakete (%s) gehoeren zum NVIDIA-Updatepfad; danach im DGX Dashboard unter 'Systemupdates' nachsehen, ob weitere Schritte angeboten werden" % ", ".join(cats["dgx"][:4]))
    held_kernel = [h for h in held if category(h) in ("kernel",) or re.search(r"nvidia-(driver|kernel)", h)]
    if held:
        hinweise.append("%d Paket(e) sind auf 'hold' gesetzt (%s) und werden von apt full-upgrade uebersprungen" % (len(held), ", ".join(held[:6]) + (" ..." if len(held) > 6 else "")))
    if f["paketlisten_alter_h"] is not None and f["paketlisten_alter_h"] > 24:
        hinweise.append("Paketlisten sind %.0f Stunden alt: vor dem Update 'apt-get update' laufen lassen" % f["paketlisten_alter_h"])
    gpuload = [a for a in f["gpu"]["prozesse"] if (a["mib"] or 0) > 1000]
    if gpuload:
        hinweise.append("GPU in Benutzung (%s, %s GiB): ein Neustart oder Treiberwechsel unterbricht die Modelle" % (", ".join(sorted({a["prozess"] for a in gpuload})), round(sum(a["mib"] for a in gpuload) / 1024, 1)))
    reasons = []
    if f["neustart_markiert"]:
        reasons.append("System verlangt bereits einen Neustart (reboot-required)")
    if cats.get("kernel"):
        reasons.append("neuer Kernel")
    if cats.get("container") and f["docker"].get("live_restore") != "true":
        reasons.append("Container-Laufzeit ohne live-restore (Container starten beim Dienstneustart neu)")
    notrisk = ["niedrig", "mittel", "hoch"][stufe]
    neustart = bool(reasons and (f["neustart_markiert"] or cats.get("kernel")))
    live = f["docker"].get("live_restore") == "true"
    auswirkungen = {"kernel_geaendert": bool(cats.get("kernel")), "treiber_geaendert": bool(cats.get("treiber")), "container_laufzeit_geaendert": bool(cats.get("container")),
                    "neustart_noetig": neustart, "dienste_neustart_wegen_bibliotheken": any(p["neustart_dienste"] for p in pk),
                    "modelle_betroffen": bool(cats.get("kernel") or cats.get("treiber") or neustart),
                    "container_betroffen": bool(neustart or (cats.get("container") and not live))}
    return {"floor": notrisk, "auswirkungen": auswirkungen, "sperren": sperren, "gruende": gruende, "neustart": neustart, "neustart_gruende": reasons,
            "hinweise": hinweise, "haelt_kernel_oder_treiber": held_kernel, "kategorien": {k: len(v) for k, v in cats.items()}}


SCHRITTE = ["paketlisten_aktualisieren", "simulation_pruefen", "haltemarkierungen_klaeren", "vorher_dienste_anhalten", "updates_einspielen", "dienste_neu_starten", "neustart", "danach_pruefen"]


def ablauf(f, r):
    """Der feste Ablauf fuer den Menschen: Schritt-Kennung, Titel, Befehlsvorlage (oder None). Reihenfolge und Befehle legt der Code fest, nie Qwen.
    Die Kennungen sind zugleich der Katalog, aus dem eine spaetere Ausfuehrungsstufe ausschliesslich schoepfen duerfte."""
    au = r["auswirkungen"]
    if f.get("apt_gesperrt"):
        return [{"schritt": "updates_einspielen", "titel": "Über die Oberfläche des Herstellers (UGOS-Update) aktualisieren: apt ist gesperrt", "befehl": None},
                {"schritt": "danach_pruefen", "titel": "Danach prüfen", "befehl": "docker ps; systemctl --failed"}]
    out = [{"schritt": "paketlisten_aktualisieren", "titel": "Paketlisten aktualisieren (verändert nichts am System)", "befehl": "sudo apt-get update"},
           {"schritt": "simulation_pruefen", "titel": "Simulation erneut ansehen (nur lesen)", "befehl": "apt-get -s full-upgrade | less"}]
    if f["gehalten"]:
        out.append({"schritt": "haltemarkierungen_klaeren", "titel": "Haltemarkierungen ansehen und klären, wer sie warum gesetzt hat", "befehl": "apt-mark showhold"})
    if au["modelle_betroffen"] or au["container_betroffen"]:
        out.append({"schritt": "vorher_dienste_anhalten", "titel": "Modelle und Container vorher geordnet beenden (Zeitfenster abstimmen)", "befehl": None})
    out.append({"schritt": "updates_einspielen", "titel": "Updates einspielen (gehaltene Pakete bleiben unberührt)", "befehl": "sudo apt-get -y full-upgrade"})
    if au["dienste_neustart_wegen_bibliotheken"] and not au["neustart_noetig"]:
        out.append({"schritt": "dienste_neu_starten", "titel": "Dienste neu starten, die alte Bibliotheken nutzen (needrestart, falls installiert, nennt sie)", "befehl": None})
    if au["neustart_noetig"]:
        out.append({"schritt": "neustart", "titel": "Neustart (Modelle und Container sind danach kurz weg)", "befehl": "sudo reboot"})
    out.append({"schritt": "danach_pruefen", "titel": "Danach prüfen", "befehl": "docker ps; nvidia-smi; curl -s localhost:8000/health; systemctl --failed"})
    return out


def rueckfall(f, r):
    """Was der Rechner als Rueckweg belegt (vom Code, nicht von Qwen)."""
    out = []
    if f.get("apt_gesperrt"):
        out.append("Updates laufen beim Hersteller-System nicht ueber apt; ein Rueckweg haengt am Update-Werkzeug des Herstellers und ist hier nicht belegt.")
    if f["rueckfall_kernel"]:
        out.append("Zweiter Kernel installiert (%s): nach einem Kernelwechsel im Bootmenü wählbar." % ", ".join(f["rueckfall_kernel"]))
    if f["simulation"]["pakete"]:
        out.append("Die alten Versionen stehen in der Simulation. Einzelne Pakete lassen sich nur zurücksetzen, solange die alte Version noch in einer Paketquelle liegt (bei Sicherheitsupdates meist nicht).")
    out.append("Ein Gesamt-Rückweg (Snapshot oder Image des Rechners) ist nicht belegt.")
    return out


def grundzusammenfassung(f, r, ziel):
    s = f["simulation"]["summe"] or {}
    t = "%s Pakete werden aktualisiert (davon %d Sicherheitsupdates), %s neu installiert, %s entfernt, %s nicht aktualisiert." % (
        s.get("aktualisiert", "?"), sum(1 for p in f["simulation"]["pakete"] if p["sicherheit"]), s.get("neu", "?"), s.get("entfernt", "?"), s.get("nicht_aktualisiert", "?"))
    t += " Risiko nach festen Regeln: %s." % r["floor"]
    if ziel.get("erreicht") is False:
        t += " Ziel des Befunds nicht erreicht: %s." % ziel.get("grund")
    return t
