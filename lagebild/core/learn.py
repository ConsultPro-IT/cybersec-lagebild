"""Lernen aus Entscheidungen des Betreibers: Ereignisse -> Regelkandidaten -> (nach Bestaetigung) Regeln.

Kein Nachtrainieren, keine stillen Aenderungen: Ein einfacher Zaehler erkennt Wiederholungen ("dieselbe Meldung zum dritten Mal
zurueckgestellt"), legt einen KANDIDATEN an, der Betreiber nimmt ihn an oder lehnt ihn ab. Erst eine angenommene Regel wirkt, und
jede Regel ist einsehbar und loeschbar. Eine Stummschaltung wirkt nie auf Stoerungen (crit).
"""
import time

from common import clean_text, fmt_dauer, rank

REMIND_NOTE = "wochen-erinnerung"   # Kennzeichen der Rueckstellungen, die diese Regel selbst setzt

MUTE_MIN = 3            # so oft zurueckgestellt (mit mindestens 1 Std. Abstand) -> Vorschlag "stummschalten"
DISMISS_MIN = 3         # so oft Kandidaten gleicher Art verworfen -> Vorschlag "diese Art nicht mehr vorschlagen"
FLAP_MIN = 8            # Zustandswechsel in 24 Std. einer Beobachtung -> Vorschlag "entfernen"
WINDOW_DAYS = 30
COOLDOWN_S = 30 * 86400


def spaced(ts_list, gap=3600):
    out, last = 0, None
    for t in sorted(ts_list):
        if last is None or t - last >= gap:
            out += 1
            last = t
    return out


def detect(store, now, facts):
    """Sucht Wiederholungen in den Ereignissen; legt Regelkandidaten an. Gibt Anzahl neuer Kandidaten zurueck."""
    before = len(store.q("SELECT id FROM rule_candidates"))
    since = now - WINDOW_DAYS * 86400
    ev = store.events_since(since, ["snooze", "cand_dismiss"], 2000)

    # 1) wiederholt zurueckgestellte Meldung
    snoozes = {}
    for e in ev:
        if e["kind"] == "snooze":
            snoozes.setdefault(e["target"], []).append(e)
    cur = {f["id"]: f for f in facts}
    for fid, lst in snoozes.items():
        n = spaced([e["ts"] for e in lst])
        floors = {e["info"].get("floor") for e in lst}
        if n < MUTE_MIN or "crit" in floors or (fid in cur and cur[fid]["floor"] == "crit"):
            continue
        name = clean_text(lst[0]["info"].get("name") or (cur[fid]["name"] if fid in cur else fid), 80)
        cap = "ok" if (floors <= {"hint"} or not floors) else "hint"
        last = max(e["ts"] for e in lst)
        store.rc_upsert("mute:" + fid, "mute", {"fact_id": fid}, {"cap": cap},
                        "'%s' nicht mehr melden" % name,
                        "%dx in %d Tagen zurueckgestellt, zuletzt vor %s. Mit der Regel erscheint sie hoechstens als %s; Stoerungen bleiben immer sichtbar."
                        % (n, WINDOW_DAYS, fmt_dauer(now - last), "Hinweis" if cap == "hint" else "unauffaellig"), now)

    # 2) verworfene Beobachtungs-Kandidaten gleicher Art / gleichen Ports
    by_kind, by_port = {}, {}
    for e in ev:
        if e["kind"] != "cand_dismiss":
            continue
        k, p = e["info"].get("kind"), e["info"].get("port")
        if k:
            by_kind.setdefault(k, []).append(e)
        if p:
            by_port.setdefault(int(p), []).append(e)
    for k, lst in by_kind.items():
        if len(lst) >= DISMISS_MIN and k not in ("server", "router", "wifi"):
            store.rc_upsert("nocand_kind:" + k, "no_cand_kind", {"kind": k}, {}, "Keine Beobachtungs-Vorschlaege fuer Geraeteart '%s'" % k,
                            "%d Vorschlaege dieser Art wurden in %d Tagen verworfen." % (len(lst), WINDOW_DAYS), now)
    for p, lst in by_port.items():
        if len(lst) >= DISMISS_MIN:
            store.rc_upsert("nocand_port:%d" % p, "no_cand_port", {"port": p}, {}, "Port %d nicht mehr zur Beobachtung vorschlagen" % p,
                            "%d Vorschlaege fuer diesen Port wurden in %d Tagen verworfen." % (len(lst), WINDOW_DAYS), now)

    # 3) Beobachtung, die staendig wechselt
    flaps = store.q("SELECT id, name, COUNT(*) n FROM transitions WHERE ts>? AND id LIKE 'watch:%' GROUP BY id HAVING n>=?", (now - 86400, FLAP_MIN))
    for r in flaps:
        wid = r["id"][6:]
        if any(w["id"] == wid for w in store.watch_list(now)):
            store.rc_upsert("dropwatch:" + wid, "drop_watch", {"watch_id": wid}, {}, "Beobachtung '%s' entfernen" % clean_text(r["name"], 70),
                            "%d Zustandswechsel in 24 Stunden: die Pruefung flackert, die Meldungen sind kaum aussagekraeftig." % r["n"], now)
    return len(store.q("SELECT id FROM rule_candidates")) - before


def apply_mutes(facts, rules):
    """Wendet angenommene Stummschaltungen auf die Fakten an (in place). Gibt die Zahl betroffener Fakten zurueck."""
    mutes = {r["match"].get("fact_id"): r for r in rules if r["type"] == "mute"}
    n = 0
    for f in facts:
        r = mutes.get(f["id"])
        if not r or f["floor"] in ("crit", "off", "ok"):
            continue
        cap = r["params"].get("cap", "hint")
        if rank(f["floor"]) > rank(cap):
            f["floor"] = cap
            f["detail"] = clean_text(f["detail"] + " · durch Regel stummgeschaltet", 240)
            f["tags"] = list(f.get("tags", [])) + ["regel"]
            n += 1
    return n


def filter_candidates(cands, rules, kind_of):
    """Entfernt Beobachtungs-Kandidaten, die eine angenommene Regel ausschliesst. kind_of(cand) -> Geraeteart oder None."""
    ports = {r["match"].get("port") for r in rules if r["type"] == "no_cand_port"}
    kinds = {r["match"].get("kind") for r in rules if r["type"] == "no_cand_kind"}
    out = []
    for c in cands:
        port = (c.get("spec") or {}).get("port")
        if port in ports or (kind_of(c) in kinds and kinds):
            continue
        out.append(c)
    return out


def set_reminder(store, fid, name, now, every_days=7, show_hours=24):
    """Meldung nur noch alle `every_days` Tage fuer `show_hours` Stunden zeigen: sofort ausblenden, dann im Takt wieder einblenden."""
    for r in store.rules_list():
        if r["type"] == "remind" and r["match"].get("fact_id") == fid:
            store.rules_delete(r["id"])
    store.rules_add("remind", {"fact_id": fid}, {"every_days": every_days, "show_hours": show_hours},
                    "'%s' nur 1x pro Woche zeigen" % clean_text(name, 70), "user", now)
    store.add_feedback("snooze", fid, now + every_days * 86400, REMIND_NOTE, now)
    store.kv_set("remind:" + fid, None)


def release_reminder(store, fid, now):
    """Regel geloescht: die von ihr gesetzte Rueckstellung endet sofort (eigene Rueckstellungen des Betreibers bleiben)."""
    for x in store.active_feedback(now):
        if x["kind"] == "snooze" and x["target"] == fid and x["note"] == REMIND_NOTE:
            store.clear_feedback("snooze", fid)
    store.kv_set("remind:" + fid, None)


def apply_reminders(store, facts, rules, now):
    """Taktgeber der Wochen-Erinnerungen. Ausgeblendet = aktive Rueckstellung. Laeuft sie ab, bleibt die Meldung `show_hours` Stunden
    sichtbar und wird dann erneut fuer `every_days` Tage zurueckgestellt. Wird die Meldung zur Stoerung, endet die Rueckstellung sofort."""
    by = {f["id"]: f for f in facts if f["floor"] != "off"}
    snoozes = {x["target"]: x for x in store.active_feedback(now) if x["kind"] == "snooze"}
    changed = 0
    for r in rules:
        if r["type"] != "remind":
            continue
        fid = r["match"].get("fact_id")
        f = by.get(fid)
        key = "remind:" + str(fid)
        if f is None or f["floor"] == "ok":
            continue
        sn = snoozes.get(fid)
        if f["floor"] == "crit":
            if sn and sn["note"] == REMIND_NOTE:
                store.clear_feedback("snooze", fid)
                changed += 1
            store.kv_set(key, None)
            continue
        if sn:
            continue   # ausgeblendet (von uns oder vom Betreiber selbst)
        shown = store.kv_get(key)
        if not shown:
            store.kv_set(key, now)
            continue
        if now - shown >= r["params"].get("show_hours", 24) * 3600:
            store.add_feedback("snooze", fid, now + r["params"].get("every_days", 7) * 86400, REMIND_NOTE, now)
            store.kv_set(key, None)
            changed += 1
    return changed


def rule_detail(store, r, now):
    if r["type"] != "remind":
        return rule_text(r)
    fid = r["match"].get("fact_id")
    sn = next((x for x in store.active_feedback(now) if x["kind"] == "snooze" and x["target"] == fid and x["note"] == REMIND_NOTE), None)
    if sn:
        return "ausgeblendet, kommt wieder am %s" % time.strftime("%d.%m. um %H:%M", time.localtime(sn["until"]))
    shown = store.kv_get("remind:" + str(fid))
    if shown:
        return "gerade sichtbar, wird am %s wieder ausgeblendet" % time.strftime("%d.%m. um %H:%M", time.localtime(shown + r["params"].get("show_hours", 24) * 3600))
    return "nur 1x pro Woche; erscheint, sobald die Meldung wieder offen ist"


def rule_text(r):
    t, m = r["type"], r["match"]
    if t == "mute":
        return "Meldung %s hoechstens als %s" % (m.get("fact_id"), "Hinweis" if r["params"].get("cap") == "hint" else "unauffaellig")
    if t == "no_cand_port":
        return "Port %s nicht als Beobachtung vorschlagen" % m.get("port")
    if t == "no_cand_kind":
        return "Keine Vorschlaege fuer Geraeteart %s" % m.get("kind")
    if t == "remind":
        return "Meldung %s nur 1x pro Woche zeigen" % m.get("fact_id")
    return t


def accept(store, cid, now):
    """Kandidat annehmen. Gibt (ok, Meldung) zurueck."""
    c = store.rc_get(cid)
    if not c or c["status"] != "neu":
        return False, "Vorschlag unbekannt oder schon entschieden"
    if c["type"] == "drop_watch":
        store.watch_remove(c["match"]["watch_id"])
    else:
        store.rules_add(c["type"], c["match"], c["params"], c["title"], "user", now)
    store.rc_set(cid, "angenommen")
    store.log_event("rule_accept", cid, {"type": c["type"], "title": c["title"]}, now)
    return True, ""


def reject(store, cid, now):
    c = store.rc_get(cid)
    if not c or c["status"] != "neu":
        return False, "Vorschlag unbekannt oder schon entschieden"
    store.rc_set(cid, "verworfen", now + COOLDOWN_S)
    store.log_event("rule_reject", cid, {"type": c["type"], "title": c["title"]}, now)
    return True, ""


def validate_comments(items, cand_ids):
    """Kommentare des Modells zu Regelkandidaten: nur zu vorhandenen Kandidaten, Text bereinigt."""
    out, problems, seen = [], [], set()
    for it in (items or [])[:6]:
        cid = it.get("kandidat_id") if isinstance(it, dict) else None
        if cid not in cand_ids:
            problems.append("unbekannter Regelkandidat %s verworfen" % clean_text(cid, 50))
            continue
        if cid in seen:
            continue
        seen.add(cid)
        out.append({"kandidat_id": cid, "begruendung": clean_text(it.get("begruendung"), 240)})
    return out, problems
