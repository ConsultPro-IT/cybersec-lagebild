"""Gemeinsame Hilfen fuer das Lagebild (nur Standardbibliothek).

Schweregrade: off < ok < hint < warn < crit. Die Regeln setzen den Mindestgrad ("Boden"),
das LLM darf hoeher einstufen, nie darunter (siehe judge.py / view.py).
"""
import json
import os
import re
import time
import urllib.request

SEV_RANK = {"off": 0, "ok": 0, "hint": 1, "warn": 2, "crit": 3}
RANK_SEV = {0: "ok", 1: "hint", 2: "warn", 3: "crit"}

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f‪-‮⁦-⁩]")
_WS = re.compile(r"[ \t\r\n]+")


def rank(sev):
    return SEV_RANK.get(sev, 0)


def max_sev(*sevs):
    best = "ok"
    for s in sevs:
        if rank(s) > rank(best):
            best = s
    return best


def clean_text(s, n=300):
    """Steuer- und Umlenkzeichen entfernen, Leerraum glaetten, auf n Zeichen kuerzen.

    Gilt fuer alles, was von aussen kommt (Hostnamen, Logzeilen, LLM-Ausgabe). Die Oberflaeche
    setzt Text ohnehin nur per textContent ein; das hier haelt zusaetzlich Laenge und Muell klein.
    """
    if s is None:
        return ""
    s = _CTRL.sub(" ", str(s))
    s = _WS.sub(" ", s).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def clean_lines(s, n=1500, max_lines=12):
    """Wie clean_text, behaelt aber Absaetze (hoechstens max_lines Zeilen)."""
    if s is None:
        return ""
    lines = [_WS.sub(" ", _CTRL.sub(" ", ln)).strip() for ln in str(s).replace("\r", "").split("\n")]
    lines = [ln for ln in lines if ln][:max_lines]
    out = "\n".join(lines)
    return out if len(out) <= n else out[: n - 1].rstrip() + "…"


def fetch_json(url, timeout=6, headers=None, data=None):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "lagebild/1"}, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def load_config(path=None):
    path = path or os.environ.get("LAGEBILD_CONFIG", os.path.join(os.path.dirname(__file__), "config.json"))
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    env = os.environ
    for k, envk in (("ops", "SRC_OPS"), ("status", "SRC_STATUS"), ("wlan", "SRC_WLAN"),
                    ("speedtest", "SRC_SPEEDTEST"), ("services", "SRC_SERVICES")):
        if env.get(envk):
            cfg["sources"][k] = env[envk]
    if env.get("WARTUNG_AGENT_SPARK"):   # Vorschau mit Attrappe des Wartungs-Agenten
        cfg.setdefault("wartung", {}).setdefault("agents", {})["spark"] = env["WARTUNG_AGENT_SPARK"]
    if env.get("LLM_URL"):
        cfg["llm"]["url"] = env["LLM_URL"]
    if env.get("LLM_MODEL"):
        cfg["llm"]["model"] = env["LLM_MODEL"]
    if env.get("LLM_INTERVAL"):
        cfg["llm"]["interval_s"] = int(env["LLM_INTERVAL"])
    if env.get("FRITZ_URL"):
        cfg["fritz"]["url"] = env["FRITZ_URL"]
    if env.get("SCAN_FILE"):
        cfg["scan"]["file"] = env["SCAN_FILE"]
    return cfg


def site_prompt(llm_cfg, text):
    """Standortspezifischer Prompt. Ohne `prompt_site` in der Konfiguration bleibt der Text unveraendert (Heimnetz).

    `prompt_site.ersetze`: woertliche Ersetzungen (die Heimnetz-Beschreibung gegen die des Standorts);
    `prompt_site.regeln_extra`: Zusatzregeln, die vor dem Abschnitt "Aufgaben:" eingefuegt werden (nur wo es ihn gibt);
    `prompt_site.ausgabe`: Hinweis zum Ausgabeformat, der an JEDEN Prompt angehaengt wird (Gemma 4: ohne die Zeile
    "kompakt, eine Zeile" laeuft die Ausgabe bei strengem JSON-Schema in endlosen Leerraum, gemessen 9 von 16 Antworten)."""
    ps = (llm_cfg or {}).get("prompt_site")
    if not ps:
        return text
    for old, new in (ps.get("ersetze") or {}).items():
        text = text.replace(old, new)
    extra = (ps.get("regeln_extra") or "").strip()
    if extra and "\nAufgaben:" in text:
        text = text.replace("\nAufgaben:", "\n" + extra + "\n\nAufgaben:", 1)
    ausgabe = (ps.get("ausgabe") or "").strip()
    if ausgabe:
        text = text.rstrip() + "\n\n" + ausgabe
    return text


def now():
    return time.time()


def fmt_dauer(sec):
    """Kurze Dauer fuer Prompt und Texte: 5 Min., 3 Std., 2 Tg."""
    if sec is None:
        return "?"
    sec = max(0, int(sec))
    if sec < 90:
        return "%d s" % sec
    if sec < 5400:
        return "%d Min." % round(sec / 60)
    if sec < 172800:
        return "%d Std." % round(sec / 3600)
    return "%d Tg." % round(sec / 86400)


def fact(fid, name, floor, detail="", *, src, group="", host="", kind="", desc="", value=None, unit=None, tags=None):
    """Ein Messpunkt. floor = Mindestgrad aus den Regeln (off blendet aus)."""
    return {
        "id": fid, "name": clean_text(name, 120), "floor": floor, "detail": clean_text(detail, 240),
        "src": src, "group": clean_text(group, 60), "host": host, "kind": kind,
        "desc": clean_text(desc, 240), "value": value, "unit": unit, "tags": list(tags or []),
    }
