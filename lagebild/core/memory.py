"""Gedaechtnis: Notizen des Betreibers (und bestaetigte Notizen der KI) und stabile Formulierungen.

Notizen sind Tatsachen ueber die Umgebung ("Das MacBook wird abends zugeklappt"). Sie haengen an einem Betreff:
  global | fact:<praefix> | host:<id> | dev:<ip> | name:<text>
Das Modell bekommt nur die Notizen, die zu aktuellen Meldungen/Geraeten passen (hoechstens 12), als DATEN. Sie ersetzen nie den Boden
der Regeln: eine Notiz kann Einordnung liefern, aber keine Stoerung wegreden.

Stabilitaet: aendert sich an den Fakten einer Karte (Kennung + Mindestgrad) und an den Notizen nichts, behaelt die Karte ihren
bisherigen Wortlaut (statt dass das Modell denselben Sachverhalt jedes Mal neu formuliert). Nach 4 Stunden wird neu formuliert,
damit Zahlen im Text nicht veralten.
"""
import hashlib
import json
import re

from common import clean_text, rank

SUBJECT = re.compile(r"^(global|fact:[a-z0-9:_.\-]{1,70}|host:[a-z0-9_\-]{1,20}|dev:[0-9a-f.:]{3,40}|name:[^\n]{2,40})$", re.I)
REUSE_MAX_AGE_S = 4 * 3600
TRANSIENT = re.compile(r"lernphase|gerade|derzeit|momentan|aktuell|heute|jetzt|laufzeit|systemstart|startphase|neu gestartet", re.I)   # Notizen sind Dauerhaftes, kein Momentzustand
MAX_ACTIVE = 60
MAX_PENDING = 3
MAX_KI_PER_DAY = 2
KI_SUBJECTS = ('global', 'host', 'dev', 'name')   # nie 'fact:': ein Befund gehoert in die Karte, nicht in eine Notiz


def norm_subject(s):
    s = clean_text(s, 80).strip()
    if not SUBJECT.match(s):
        return None
    head, _, rest = s.partition(":")
    return s.lower() if not rest else head.lower() + ":" + (rest if head.lower() == "name" else rest.lower())


def subject_label(subject):
    head, _, rest = subject.partition(":")
    return {"global": "Allgemein", "fact": "Meldung " + rest, "host": "Rechner " + rest, "dev": "Geraet " + rest, "name": "'" + rest + "'"}.get(head, subject)


def _matches(subject, facts, devices):
    head, _, rest = subject.partition(":")
    if head == "global":
        return 0
    if head == "fact":
        return 3 if any(f["id"].lower().startswith(rest) for f in facts) else None
    if head == "host":
        return 2 if any(f.get("host") == rest for f in facts) else None
    if head == "dev":
        if any(d.get("ip") == rest for d in devices) or any(rest in f["id"].lower() for f in facts):
            return 3
        return None
    if head == "name":
        low = rest.lower()
        if any(low in (f["name"] or "").lower() for f in facts) or any(low in (d.get("name") or "").lower() for d in devices):
            return 3
    return None


def relevant(store, facts, devices, limit=12):
    """Aktive Notizen, die zu aktuellen Fakten/Geraeten passen: spezifische zuerst, dann allgemeine."""
    live = [f for f in facts if f["floor"] != "off"]
    scored = []
    for n in store.notes_list("aktiv"):
        s = _matches(n["subject"], live, devices)
        if s is not None:
            scored.append((-s, -n["updated"], n))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [n for _, _, n in scored[:limit]]


def wissen_for_prompt(notes):
    return [{"id": n["id"], "betreff": subject_label(n["subject"]), "text": n["text"],
             "quelle": "vom Betreiber" if n["source"] == "user" else "von der KI vorgeschlagen, vom Betreiber bestaetigt"} for n in notes]


def valid_target(subject, facts, devices):
    """Darf die KI diesen Betreff vorschlagen? Nur, wenn er auf etwas Vorhandenes zeigt (oder global ist)."""
    subject = norm_subject(subject)
    if not subject:
        return None
    return subject if _matches(subject, [f for f in facts if f["floor"] != "off"], devices) is not None else None


def add_user_note(store, subject, text, now):
    """Notiz des Betreibers. Gibt (id, Fehlertext) zurueck."""
    sub = norm_subject(subject)
    txt = clean_text(text, 240)
    if not sub:
        return None, "Betreff ungueltig"
    if len(txt) < 3:
        return None, "Text zu kurz"
    if len(store.notes_list("aktiv")) >= MAX_ACTIVE:
        return None, "zu viele Notizen (Maximum %d)" % MAX_ACTIVE
    nid = store.notes_add(sub, txt, "user", "aktiv", "", now)
    if nid is None:
        return None, "diese Notiz gibt es schon"
    return nid, None


def _known_texts(store):
    return {(r["subject"], r["text"].strip().lower()) for r in store.q("SELECT subject,text FROM notes")}


def _tokens(t):
    return set(re.findall(r"[a-z\u00e4\u00f6\u00fc\u00df0-9]{4,}", (t or "").lower()))


def similar(a, b):
    """Grob gleicher Inhalt (Ueberlappung der Woerter), damit die KI dieselbe Aussage nicht mehrfach vorschlaegt."""
    ta, tb = _tokens(a), _tokens(b)
    return bool(ta and tb) and len(ta & tb) / min(len(ta), len(tb)) >= 0.6


def propose_from_llm(store, items, facts, devices, now):
    """Notizvorschlaege der KI pruefen und als 'vorschlag' ablegen. Gibt (angelegt, Beanstandungen) zurueck."""
    made, problems = 0, []
    known = _known_texts(store)
    all_texts = [r["text"] for r in store.q("SELECT text FROM notes")]
    pending = len(store.notes_list("vorschlag"))
    if store.q("SELECT COUNT(*) n FROM notes WHERE source='ki' AND ts>?", (now - 86400,))[0]["n"] >= MAX_KI_PER_DAY:
        return 0, []
    for it in (items or [])[:3]:
        if not isinstance(it, dict):
            continue
        sub = valid_target(it.get("betreff"), facts, devices)
        txt = clean_text(it.get("text"), 200)
        if not sub or len(txt) < 8:
            problems.append("Notizvorschlag verworfen (%s)" % clean_text(it.get("betreff"), 40))
            continue
        if sub.partition(":")[0] not in KI_SUBJECTS:
            problems.append("Notiz zu einer Meldung verworfen (%s)" % clean_text(sub, 40))
            continue
        if TRANSIENT.search(txt):
            problems.append("zeitgebundene Notiz verworfen (%s)" % clean_text(txt, 40))
            continue
        if (sub, txt.strip().lower()) in known or pending >= MAX_PENDING or any(similar(txt, t) for t in all_texts):
            continue
        if store.notes_add(sub, txt, "ki", "vorschlag", clean_text(it.get("grund"), 160), now):
            made += 1
            pending += 1
            all_texts.append(txt)
            if made >= MAX_KI_PER_DAY:
                break
    return made, problems


# ---------------------------------------------------------------- stabile Formulierungen
def _h(obj):
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def signatures(val, facts_by_id, facts, notes_version):
    """Fingerabdruck je Karte und fuer die Lage: aendert er sich nicht, bleibt der Wortlaut. Auf Kennung und Mindestgrad bezogen,
    nicht auf Zahlen im Detailtext (die schwanken ohnehin)."""
    cards = {}
    for k in val["karten"]:
        key = "|".join(sorted(k["fact_ids"]))
        cards[key] = _h([[i, facts_by_id[i]["floor"]] for i in sorted(k["fact_ids"]) if i in facts_by_id] + [notes_version])
    lage = _h(sorted([f["id"], f["floor"]] for f in facts if f["floor"] != "off" and rank(f["floor"]) >= 1 and f["id"] != "meta:llm") + [notes_version])
    return {"lage": lage, "cards": cards}


def stabilize(val, sig, prev_val, prev_sig, prev_ts, now):
    """Uebernimmt Wortlaut des letzten Urteils, wo sich nichts geaendert hat. Gibt Anzahl wiederverwendeter Teile zurueck."""
    if not prev_val or not prev_sig or now - prev_ts > REUSE_MAX_AGE_S:
        return 0
    reused = 0
    old = {"|".join(sorted(k["fact_ids"])): k for k in prev_val.get("karten", [])}
    for k in val["karten"]:
        key = "|".join(sorted(k["fact_ids"]))
        if key in old and prev_sig.get("cards", {}).get(key) == sig["cards"].get(key):
            o = old[key]
            k.update({"titel": o["titel"], "warum": o["warum"], "handlung": o["handlung"], "prioritaet": o["prioritaet"], "stufe": o["stufe"]})
            reused += 1
    if prev_sig.get("lage") == sig["lage"]:
        val["lage"] = dict(prev_val["lage"])
        reused += 1
    return reused
