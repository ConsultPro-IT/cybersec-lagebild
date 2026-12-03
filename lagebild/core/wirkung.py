"""Wirkung: hilft die KI? Kennzahlen je Tag, ehrlich gezaehlt (auch das, was (noch) nicht funktioniert).

Berechnet stuendlich fuer heute und gestern und legt sie in kpi_daily ab (die Urteile selbst werden nach 400 Stueck geloescht, die
Tageswerte bleiben). Keine geschoenten Zahlen: wo die Datenbasis fehlt, steht das im Fazit.
"""
import json
import statistics
import time

from common import clean_text

DECISION_KINDS = ["pin", "snooze", "cand_accept", "cand_dismiss", "dev_ack", "dev_ignore", "port_ack", "watch_remove",
                  "note_add", "note_accept", "note_reject", "rule_accept", "rule_reject", "rule_delete"]


def day_bounds(day):
    t0 = time.mktime(time.strptime(day, "%Y-%m-%d"))
    return t0, t0 + 86400


def compute_day(store, day):
    t0, t1 = day_bounds(day)
    js = store.q("SELECT ts,ok,latency_ms,problems,reused,output FROM judgements WHERE ts>=? AND ts<? ORDER BY id", (t0, t1))
    ok = [r for r in js if r["ok"]]
    titles, raises, gel, sugg, rc, notes = [], 0, 0, 0, 0, 0
    for r in ok:
        o = json.loads(r["output"]) if r["output"] else {}
        titles.append((o.get("lage") or {}).get("titel"))
        raises += len(o.get("anhebungen") or [])
        gel += len(o.get("gelassen") or [])
        sugg += len(o.get("vorschlaege") or [])
        rc += len(o.get("regelvorschlaege") or [])
        notes += len(o.get("notizen") or [])
    same = sum(1 for a, b in zip(titles, titles[1:]) if a == b)
    ev = {}
    for e in store.events_since(t0, None, 5000):
        if e["ts"] < t1:
            ev[e["kind"]] = ev.get(e["kind"], 0) + 1
    chat = store.q("SELECT COUNT(*) n, SUM(ok) o FROM chat_log WHERE ts>=? AND ts<?", (t0, t1))[0]
    rep = store.q("SELECT COUNT(*) n, SUM(ok) o FROM reports WHERE ts>=? AND ts<?", (t0, t1))[0]
    tr = store.q("SELECT COUNT(*) n FROM transitions WHERE ts>=? AND ts<?", (t0, t1))[0]["n"]
    return {
        "urteile": len(js), "urteile_ok": len(ok), "fehler": len(js) - len(ok),
        "beanstandet": sum(1 for r in ok if (r["problems"] or 0) > 0),
        "paare": max(len(titles) - 1, 0), "gleicher_titel": same, "titel_verschieden": len(set(titles)),
        "wiederverwendet": sum(r["reused"] or 0 for r in ok),
        "anhebungen": raises, "gelassen": gel, "vorschlaege": sugg, "regelkommentare": rc, "notizvorschlaege": notes,
        "latenz_ms": round(statistics.median([r["latency_ms"] for r in ok if r["latency_ms"]])) if any(r["latency_ms"] for r in ok) else None,
        "entscheidungen": {k: ev.get(k, 0) for k in DECISION_KINDS if ev.get(k)},
        "fragen": chat["n"] or 0, "fragen_ok": int(chat["o"] or 0),
        "berichte": rep["n"] or 0, "berichte_ok": int(rep["o"] or 0),
        "wechsel": tr,
        "notizen_aktiv": len(store.notes_list("aktiv")), "regeln_aktiv": len(store.rules_list()),
    }


def update(store, now):
    """Heute und gestern neu berechnen (Urteile laufen den ganzen Tag, gestern wird noch vervollstaendigt)."""
    for off in (0, 1):
        day = time.strftime("%Y-%m-%d", time.localtime(now - off * 86400))
        store.kpi_set(day, compute_day(store, day))


def _sum(days, key):
    return sum(d.get(key) or 0 for d in days)


def view(store, now, n=30):
    update(store, now)   # heute und gestern frisch (billig: hoechstens 400 Urteile), der Rest kommt aus den Tageswerten
    days = store.kpi_range(n)
    tot = {k: _sum(days, k) for k in ("urteile", "urteile_ok", "fehler", "beanstandet", "paare", "gleicher_titel", "wiederverwendet", "anhebungen",
                                       "gelassen", "vorschlaege", "regelkommentare", "notizvorschlaege", "fragen", "fragen_ok", "berichte", "berichte_ok", "wechsel")}
    dec = {}
    for d in days:
        for k, v in (d.get("entscheidungen") or {}).items():
            dec[k] = dec.get(k, 0) + v
    lat = [d["latenz_ms"] for d in days if d.get("latenz_ms")]
    pct = lambda a, b: round(100 * a / b) if b else None
    kpi = {
        "tage": len(days), "urteile": tot["urteile"], "fehlerquote_pct": pct(tot["fehler"], tot["urteile"]),
        "stabilitaet_pct": pct(tot["gleicher_titel"], tot["paare"]), "beanstandet_pct": pct(tot["beanstandet"], tot["urteile_ok"]),
        "wiederverwendet": tot["wiederverwendet"], "anhebungen": tot["anhebungen"], "gelassen": tot["gelassen"],
        "vorschlaege_ki": tot["vorschlaege"], "angenommen": dec.get("cand_accept", 0), "verworfen": dec.get("cand_dismiss", 0),
        "annahme_pct": pct(dec.get("cand_accept", 0), dec.get("cand_accept", 0) + dec.get("cand_dismiss", 0)),
        "entscheidungen": dec, "regeln_angenommen": dec.get("rule_accept", 0), "regeln_abgelehnt": dec.get("rule_reject", 0),
        "notizen_neu": dec.get("note_add", 0) + dec.get("note_accept", 0), "fragen": tot["fragen"], "fragen_ok": tot["fragen_ok"],
        "berichte": tot["berichte_ok"], "latenz_ms": round(statistics.median(lat)) if lat else None, "wechsel": tot["wechsel"],
    }
    return {"ts": now, "kpi": kpi, "tage_liste": days[-14:], "fazit": fazit(kpi, days, store)}


def fazit(k, days, store):
    """Ehrliche Einordnung in Saetzen, regelbasiert (kein Modelltext)."""
    out = []
    if k["urteile"] == 0:
        return ["Noch keine Urteile aufgezeichnet."]
    out.append("Datenbasis: %d Tag%s, %d Urteile." % (k["tage"], "e" if k["tage"] != 1 else "", k["urteile"]))
    if k["stabilitaet_pct"] is not None:
        out.append("Gleichbleibende Lage: bei %d %% der aufeinanderfolgenden Urteile blieb der Titel gleich%s." % (
            k["stabilitaet_pct"], "" if k["stabilitaet_pct"] >= 70 else " (niedrig: das Modell formuliert zu oft neu)"))
    if k["anhebungen"] == 0:
        out.append("Eigene Einstufungen: das Modell hat bisher keine Meldung ueber die Regeln hinaus angehoben (Regeln tragen die Bewertung).")
    else:
        out.append("Das Modell hat %d Mal ueber die Regeln hinaus angehoben, %d Mal bewusst gelassen." % (k["anhebungen"], k["gelassen"]))
    tot = k["angenommen"] + k["verworfen"]
    if tot:
        out.append("Beobachtungs-Vorschlaege: %d angenommen, %d verworfen (%d %% Annahme)." % (k["angenommen"], k["verworfen"], k["annahme_pct"]))
    else:
        out.append("Beobachtungs-Vorschlaege: noch keine Entscheidung, deshalb noch keine Trefferquote.")
    if k["regeln_angenommen"] or k["regeln_abgelehnt"]:
        out.append("Gelernte Regeln: %d angenommen, %d abgelehnt." % (k["regeln_angenommen"], k["regeln_abgelehnt"]))
    out.append("Gedaechtnis: %d aktive Notiz%s, %d aktive Regel%s." % (
        len(store.notes_list("aktiv")), "" if len(store.notes_list("aktiv")) == 1 else "en", len(store.rules_list()), "" if len(store.rules_list()) == 1 else "n"))
    if k["fragen"]:
        out.append("Fragen: %d gestellt, %d beantwortet." % (k["fragen"], k["fragen_ok"]))
    if k["fehlerquote_pct"]:
        out.append("Ausfaelle des Modells: %d %% der Urteile schlugen fehl; die Anzeige faellt dann auf die Regeln zurueck." % k["fehlerquote_pct"])
    return [clean_text(x, 240) for x in out]
