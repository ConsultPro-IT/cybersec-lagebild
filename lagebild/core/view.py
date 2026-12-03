"""Setzt aus Fakten, Urteil und Rueckmeldungen die Ansicht zusammen (das, was die Seite zeichnet).

Reihenfolge der Entscheidung: Boden aus den Regeln -> Anhebungen des LLM (begrenzt) -> Rueckstellungen des
Betreibers. Faellt das LLM aus oder ist sein Urteil zu alt, entsteht dieselbe Ansicht rein aus den Regeln.
"""
import re

from common import RANK_SEV, clean_text, fmt_dauer, rank

HOST_ORDER = ["nas", "spark", "jetson", "dbserver", "vm", "laptop"]
HOST_ICON = {"nas": "server", "spark": "cpu", "jetson": "chip", "dbserver": "server", "vm": "box", "laptop": "laptop"}
HOST_BARS = {
    "nas": [("nas.cpu", "Prozessor", "%"), ("nas.mem", "Arbeitsspeicher", "%")],
    "spark": [("spark.cpu", "Prozessor", "%"), ("spark.mem", "Arbeitsspeicher", "%"), ("spark.temp", "Temperatur", "°C"), ("spark.disk", "Speicher", "%")],
    "jetson": [("jetson.cpu", "Prozessor", "%"), ("jetson.mem", "Arbeitsspeicher", "%"), ("jetson.temp", "Temperatur", "°C"), ("jetson.disk", "Speicher", "%")],
    "dbserver": [("dbserver.cpu", "Prozessor", "%"), ("dbserver.mem", "Arbeitsspeicher", "%"), ("dbserver.datadisk", "Datenplatte", "%"), ("sql.cpu", "SQL Server Prozessor", "%"), ("sql.logpct", "Protokoll belegt", "%")],
}
DEFAULT_BARS = [("cpu", "Prozessor", "%"), ("mem", "Arbeitsspeicher", "%"), ("temp", "Temperatur", "°C"), ("disk", "Speicher", "%")]   # Rechner ohne eigene Liste (Buero)
GROUP_ICON = {"Container": "box", "Hardware": "chip", "Erreichbarkeit": "globe", "Netzwerk": "radar", "Aufgaben": "clock",
              "Agent-Aufgaben": "clock", "Dienste": "server", "Luecken": "shield", "Lücken": "shield", "Datenquellen": "activity",
              "Internet": "gauge", "Kennzahlen": "activity", "Beobachtet": "eye", "WLAN": "wifi",
              "Daten": "activity", "Sicherheit": "shield"}


OPS_SHORT = {"nas": "NAS", "spark": "Spark", "jetson": "Jetson", "dbserver": "dbserver", "vm": "VM", "laptop": "Laptop", "netz": "Netz"}
MINUTELY = re.compile(r"^(alle \d+ Min\.|jede Minute)$")   # Minuten-Takt der Waechter und Exporte lenkt als "Als Naechstes" nur ab


def ops_block(d, now):
    """Betriebsuebersicht fuer die Karte (wie im klassischen Dashboard): Summen, Rechner-Chips, offene Punkte, naechster Lauf."""
    if not d or not isinstance(d.get("summary"), dict) or not isinstance(d.get("hosts"), list):
        return None
    s = d["summary"]
    tot, off = int(s.get("total") or 0), int(s.get("off") or 0)
    active = max(1, tot - off)
    hosts, issues, minutely = [], [], set()
    for h in d["hosts"]:
        short = OPS_SHORT.get(h.get("id"), clean_text(h.get("name"), 20))
        up, optional = bool((h.get("reach") or {}).get("up")), bool(h.get("optional"))
        items = h.get("items") or []
        act = [i for i in items if i.get("status") != "off"]
        ok = sum(1 for i in act if i.get("status") == "ok")
        bad = any(i.get("status") == "fail" for i in act) or (not up and not optional)
        warn = any(i.get("status") in ("warn", "unknown") for i in act)
        lv = ("idle" if optional else "crit") if not up else ("crit" if bad else "warn" if warn else "ok")
        label = ("aus" if optional else "weg") if not up else ("" if lv == "ok" else "%d/%d" % (ok, len(act)))
        hosts.append({"id": h.get("id"), "name": short, "lv": lv, "label": label, "ok": ok, "total": len(act), "up": up, "optional": optional})
        if not up and not optional:
            issues.append({"lv": "crit", "name": "%s: Agent antwortet nicht" % short, "detail": "Rechner aus oder Dienst gestoppt?", "host": ""})
        for i in items:
            if MINUTELY.match(i.get("schedule") or ""):
                minutely.add(i.get("id"))
            st = i.get("status")
            if st in ("fail", "warn", "unknown"):
                issues.append({"lv": {"fail": "crit", "warn": "warn", "unknown": "hint"}[st], "name": clean_text(i.get("name"), 120),
                               "detail": clean_text(i.get("detail") or ("kein Nachweis" if st == "unknown" else ""), 160), "host": short})
    issues.sort(key=lambda x: {"crit": 0, "warn": 1, "hint": 2}[x["lv"]])
    nxt = None
    for x in d.get("next") or []:
        if x.get("id") not in minutely and (x.get("ts") or 0) > now:
            nxt = {"name": clean_text(x.get("name"), 80), "host": clean_text(x.get("host"), 30), "ts": x["ts"]}
            break
    ok_n = int(s.get("ok") or 0)
    return {"ts": d.get("ts"), "stale": now - float(d.get("ts") or 0) > 90,
            "summary": {"ok": ok_n, "warn": int(s.get("warn") or 0), "fail": int(s.get("fail") or 0), "off": off, "unknown": int(s.get("unknown") or 0),
                        "total": tot, "active": active},
            "pct": min(100 if ok_n == active else 99, (100 * ok_n) // active), "hosts": hosts, "issues": issues[:12], "n_issues": len(issues), "next": nxt}


def ops_detail(d, now):
    """Alle Prozesse je Rechner fuer die Detailansicht (Zeitplan, letzter/naechster Lauf, Hinweis); Texte bereinigt."""
    if not d or not isinstance(d.get("hosts"), list):
        return {}
    num = lambda x: float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None
    hosts = []
    for h in d["hosts"]:
        items = [{"id": clean_text(i.get("id"), 60), "name": clean_text(i.get("name"), 120), "desc": clean_text(i.get("desc"), 240), "kind": clean_text(i.get("kind"), 20),
                  "group": clean_text(i.get("group"), 40), "status": i.get("status") if i.get("status") in ("ok", "warn", "fail", "off", "unknown") else "unknown",
                  "detail": clean_text(i.get("detail"), 240), "schedule": clean_text(i.get("schedule"), 60), "last_run": num(i.get("last_run")),
                  "last_result": clean_text(i.get("last_result"), 40) or None, "next_run": num(i.get("next_run")), "since": num(i.get("since"))}
                 for i in (h.get("items") or [])[:400]]
        reach = h.get("reach") or {}
        hosts.append({"id": clean_text(h.get("id"), 20), "name": clean_text(h.get("name"), 40), "desc": clean_text(h.get("desc"), 120), "up": bool(reach.get("up")),
                      "ms": num(reach.get("ms")), "optional": bool(h.get("optional")), "agent_ts": num(h.get("agent_ts")), "items": items})
    return {"ts": num(d.get("ts")), "now": now, "summary": d.get("summary") or {}, "hosts": hosts,
            "next": [{"id": clean_text(x.get("id"), 60), "name": clean_text(x.get("name"), 80), "host": clean_text(x.get("host"), 30), "ts": num(x.get("ts"))}
                     for x in (d.get("next") or [])[:40]]}


def widget_ids(facts):
    """Kacheln, auf die das Modell den Fokus legen darf: ein Rechner je Host, Internet, Heimnetz."""
    hs = {f.get("host") for f in facts if f.get("host") and f["floor"] != "off"}
    return (["host:" + h for h in HOST_ORDER if h in hs] + ["host:" + h for h in sorted(hs - set(HOST_ORDER) - {"netz"})]
            + ["internet", "net"])


def _sev_text(counts):
    parts = []
    if counts["crit"]:
        parts.append("%d Stoerung%s" % (counts["crit"], "en" if counts["crit"] > 1 else ""))
    if counts["warn"]:
        parts.append("%d Warnung%s" % (counts["warn"], "en" if counts["warn"] > 1 else ""))
    if counts["hint"]:
        parts.append("%d Hinweis%s" % (counts["hint"], "e" if counts["hint"] > 1 else ""))
    return ", ".join(parts)


def _downsample(series, buckets=48):
    if not series:
        return []
    if len(series) <= buckets:
        return [round(v, 2) for _, v in series]
    n = len(series)
    out = []
    for b in range(buckets):
        seg = series[b * n // buckets:(b + 1) * n // buckets] or series[-1:]
        out.append(round(sum(v for _, v in seg) / len(seg), 2))
    return out


def compose_view(now, facts, since, judgement, jinfo, feedback, candidates, devices, dsum, transitions, store, cfg, advice, extra=None):
    extra = extra or {}
    stale_s = cfg["llm"]["stale_s"]
    fresh = judgement is not None and (now - judgement["ts"]) <= stale_s
    j = judgement["output"] if fresh and judgement.get("output") else None

    snooze, pins = {}, set()
    for r in feedback:
        if r["kind"] == "snooze" and r["until"] and r["until"] > now:
            snooze[r["target"]] = r["until"]
        elif r["kind"] == "pin":
            pins.add(r["target"])

    by_id = {f["id"]: f for f in facts if f["floor"] != "off"}

    # ---- endgueltiger Grad je Fakt (Boden + begrenzte Anhebung)
    raises = {}
    for a in (j["anhebungen"] if j else []):
        f = by_id.get(a["fact_id"])
        if not f:
            continue
        if f["floor"] == "ok" and a.get("von", "ok") != "ok":
            continue  # Anlass ist inzwischen behoben, die Anhebung verfaellt
        new = a["stufe"]
        if f["floor"] == "ok" and new == "crit":
            new = "warn"
        if f.get("cap") and rank(new) > rank(f["cap"]):
            new = f["cap"]   # Obergrenze des Fakts (z. B. UGOS-Host ohne Update: hoechstens Hinweis), auch fuer das Modell
        if rank(new) > rank(f["floor"]):
            raises[a["fact_id"]] = {"stufe": new, "grund": a["grund"]}
    eff = {fid: (raises[fid]["stufe"] if fid in raises else f["floor"]) for fid, f in by_id.items()}
    gelassen = {g["fact_id"]: g["grund"] for g in (j["gelassen"] if j else [])}

    def snoozed(fid):
        return fid in snooze

    # ---- Karten
    cards, covered = [], set()

    def mk_facts(ids):
        out = []
        for i in ids:
            f = by_id[i]
            out.append({"id": i, "name": f["name"], "floor": f["floor"], "final": eff[i], "detail": f["detail"],
                        "group": f["group"], "host": f.get("host_label") or f.get("host") or "",
                        "since": since.get(i), "ctx": f.get("ctx"), "raised": i in raises, "gelassen": gelassen.get(i),
                        "snoozed_until": snooze.get(i)})
        return out

    def finish(card):
        ids = card["fact_ids"]
        card["facts"] = mk_facts(ids)
        card["stufe"] = max((eff[i] for i in ids), key=rank)
        card["first_seen"] = min((since.get(i) or now) for i in ids)
        card["pinned"] = any(i in pins for i in ids)
        card["snoozed_until"] = min(snooze[i] for i in ids) if all(snoozed(i) for i in ids) else None
        card["raised"] = [{"fact_id": i, "grund": raises[i]["grund"], "stufe": raises[i]["stufe"]} for i in ids if i in raises]
        card["icon"] = GROUP_ICON.get(by_id[ids[0]]["group"], "alert")
        card["hosts"] = sorted({f["host"] for f in card["facts"] if f["host"]})[:4]
        return card

    for k in (j["karten"] if j else []):
        ids = [i for i in k["fact_ids"] if i in eff]
        if not ids or max(rank(eff[i]) for i in ids) == 0:
            continue
        covered.update(ids)
        cards.append(finish({"key": "k:" + "|".join(sorted(ids))[:80], "titel": k["titel"], "warum": k["warum"],
                             "handlung": k["handlung"], "prioritaet": k["prioritaet"], "fact_ids": ids, "source": "ki"}))

    rest = [fid for fid in eff if rank(eff[fid]) >= 2 and fid not in covered]
    rest.sort(key=lambda i: (-rank(eff[i]), by_id[i]["host"], i))
    by_host = {}
    for fid in rest:
        by_host.setdefault((by_id[fid].get("host_label") or by_id[fid].get("host") or by_id[fid]["src"]), []).append(fid)
    for host, ids in by_host.items():
        if len(ids) >= 4:
            cards.append(finish({"key": "g:" + host + str(len(ids)), "titel": "%s: %d Meldungen" % (host, len(ids)),
                                 "warum": "; ".join(by_id[i]["name"] for i in ids[:4]) + (" …" if len(ids) > 4 else ""),
                                 "handlung": "", "prioritaet": 5, "fact_ids": ids, "source": "regeln"}))
        else:
            for i in ids:
                f = by_id[i]
                cards.append(finish({"key": "r:" + i, "titel": f["name"],
                                     "warum": "%s%s" % (f["detail"] or "auffaellig", " · seit " + fmt_dauer(now - since[i]) if since.get(i) else ""),
                                     "handlung": clean_text(f["desc"], 200), "prioritaet": 5, "fact_ids": [i], "source": "regeln"}))

    # Alter daempft die Prioritaet (feste Regel, nicht dem Modell ueberlassen): was seit mehr als 14 Tagen unveraendert offen ist,
    # ist keine Stoerung und ordnet sich hinter neue Meldungen ein. Sichtbar und gezaehlt bleibt es.
    for c in cards:
        if c["stufe"] != "crit" and not c["raised"] and c["prioritaet"] > 5 and all((now - (f["since"] or now)) > 14 * 86400 for f in c["facts"]):
            c["prioritaet"], c["damped"] = 5, True

    active_cards = [c for c in cards if c["snoozed_until"] is None]
    snoozed_cards = [c for c in cards if c["snoozed_until"] is not None]
    sort_key = lambda c: (-rank(c["stufe"]), 0 if c["pinned"] else 1, -(c["prioritaet"] // 3), c["first_seen"])
    active_cards.sort(key=sort_key)
    snoozed_cards.sort(key=lambda c: c["snoozed_until"])

    # ---- Hinweise ohne Karte
    hints = [{"id": i, "name": by_id[i]["name"], "detail": by_id[i]["detail"], "since": since.get(i)}
             for i in eff if eff[i] == "hint" and i not in covered and not snoozed(i)]
    hints.sort(key=lambda h: h["name"])

    # ---- Zaehler und Lage
    counts = {"ok": 0, "hint": 0, "warn": 0, "crit": 0}
    for fid, s in eff.items():
        if not snoozed(fid):
            counts[s] += 1
    base = max([rank(s) for fid, s in eff.items() if not snoozed(fid)] or [0])
    lage_src, contradiction = "regeln", False
    if j:
        lr = {"ok": 0, "hinweis": 1, "warn": 2, "crit": 3}[j["lage"]["stufe"]]
        if lr < base and base >= 2:
            contradiction = True  # LLM-Text versprach bei Warnung/Stoerung mehr Ruhe als die Regeln erlauben: verwerfen
        else:
            lage_src = "ki"
            lage_rank = max(base, min(lr, base + 1))  # auf Hinweis-Ebene bleibt der Text, die Stufe ist nie unter dem Boden
    if lage_src == "ki":
        lage = {"stufe": RANK_SEV[lage_rank], "titel": j["lage"]["titel"], "text": j["lage"]["text"], "source": "ki"}
    else:
        total = sum(counts.values())
        if base == 0:
            titel, text = "Alles in Ordnung", "%d Pruefungen ohne Auffaelligkeit." % total
        else:
            worst = [c for c in active_cards][:3]
            titel = _sev_text(counts)
            text = "; ".join(c["titel"] for c in worst) if worst else "Siehe Hinweise."
        lage = {"stufe": RANK_SEV[base], "titel": titel, "text": clean_text(text, 300), "source": "regeln"}

    # ---- Rechner-Kacheln (Balken, Verlauf, Kennzahlen); das Heimnetz hat eine eigene Karte
    tiles = []
    hosts = {}
    for fid, f in by_id.items():
        h = f.get("host")
        if h:
            hosts.setdefault(h, {"label": f.get("host_label") or h, "desc": "", "facts": []})
            if f.get("host_label"):
                hosts[h]["label"] = f["host_label"]
            if f.get("host_desc"):
                hosts[h]["desc"] = f["host_desc"]
            hosts[h]["facts"].append(fid)
    for hid in [h for h in HOST_ORDER if h in hosts] + sorted(h for h in hosts if h not in HOST_ORDER and h != "netz"):
        hf = hosts[hid]["facts"]
        non_ok = [i for i in hf if rank(eff[i]) >= 1 and not snoozed(i)]
        st = max([eff[i] for i in hf if not snoozed(i)] or ["ok"], key=rank)
        bars = []
        # Balken je Rechner: Standort-Konfiguration (`host_bars`) vor der Heimnetz-Liste vor den Standardbalken (Prozessor, Speicher, Temperatur, Platte)
        site_bars = ((cfg or {}).get("host_bars") or {}).get(hid)
        for key, label, unit in (site_bars or HOST_BARS.get(hid) or [("%s.%s" % (hid, k), lb, u) for k, lb, u in DEFAULT_BARS]):
            fid = "met:" + key
            if fid in by_id:
                bars.append({"key": key, "label": label, "value": by_id[fid]["value"], "unit": unit, "sev": eff[fid],
                             "series": _downsample(store.series(key, now - 86400))})
        stats = [{"label": "Prüfungen", "value": str(len(hf))}, {"label": "Auffällig", "value": str(len(non_ok)), "sev": st if non_ok else "ok"}]
        up = by_id.get("met:%s.uptime" % hid)
        ct = by_id.get("met:%s.containers" % hid)
        if up and up["value"] is not None:
            stats.append({"label": "Laufzeit", "value": fmt_dauer(up["value"])})
        elif ct and ct["value"] is not None:
            stats.append({"label": "Container", "value": str(int(ct["value"]))})
        if ct and up and ct["value"] is not None:
            stats.insert(2, {"label": "Container", "value": str(int(ct["value"]))})
        tiles.append({"id": hid, "label": hosts[hid]["label"], "desc": hosts[hid]["desc"], "icon": HOST_ICON.get(hid, "server"),
                      "stufe": st, "total": len(hf), "auffaellig": len(non_ok),
                      "probleme": [{"name": by_id[i]["name"], "sev": eff[i], "detail": by_id[i]["detail"]}
                                   for i in sorted(non_ok, key=lambda i: -rank(eff[i]))[:3]],
                      "bars": bars, "stats": stats[:4]})

    # ---- Internet (Speedtest-Verlauf)
    internet = None
    sh = extra.get("speed_hist") or []
    if sh:
        last = sh[-1]
        dls, uls = [x[1] for x in sh], [x[2] for x in sh]
        internet = {"dl": last[1], "ul": last[2], "ping": last[3], "ts": last[0], "n": len(sh), "first_ts": sh[0][0],
                    "sev": eff.get("speed:dl", "ok"), "fresh_sev": eff.get("speed:fresh", "ok"),
                    "series_dl": [round(v, 1) for v in dls], "series_ul": [round(v, 1) for v in uls],
                    "avg_dl": round(sum(dls) / len(dls), 1), "avg_ul": round(sum(uls) / len(uls), 1)}

    # ---- Vorschlaege
    cand_by_id = {c["id"]: c for c in candidates}
    sugg, used = [], set()
    for v in sorted((j["vorschlaege"] if j else []), key=lambda v: -v["dringlichkeit"]):
        c = cand_by_id.get(v["kandidat_id"])
        if c and c["id"] not in used:
            used.add(c["id"])
            sugg.append({"id": c["id"], "label": c["label"], "ziel": c["ziel"], "beleg": c["beleg"],
                         "begruendung": v["begruendung"], "dringlichkeit": v["dringlichkeit"], "source": "ki"})
    others = [{"id": c["id"], "label": c["label"], "ziel": c["ziel"], "beleg": c["beleg"]} for c in candidates if c["id"] not in used][:8]

    # ---- Heimnetz
    unknown = [d for d in devices if not d["known"] and not d["ignored"]]
    nf = [i for i, f in by_id.items() if f.get("host") == "netz" and rank(eff[i]) >= 1 and not snoozed(i)]
    net = {"stufe": max([eff[i] for i in nf] or ["ok"], key=rank), "alive": len(devices), "known": sum(1 for d in devices if d["known"]),
           "unknown": len(unknown), "ports_hosts": (dsum or {}).get("ports_known_hosts"), "scan_age_s": (dsum or {}).get("scan_age_s"),
           "problems": [{"name": by_id[i]["name"], "sev": eff[i], "detail": by_id[i]["detail"]} for i in sorted(nf, key=lambda i: -rank(eff[i]))[:4]]}

    # ---- Urteil und KI-Betrieb
    age = (now - judgement["ts"]) if judgement else None
    jv = {
        "ok": bool(j), "age_s": round(age) if age is not None else None, "stale": not fresh,
        "model": (judgement or {}).get("model") or jinfo.get("model"), "latency_ms": (judgement or {}).get("latency_ms"),
        "error": jinfo.get("error"), "interval_s": cfg["llm"]["interval_s"], "stale_s": stale_s,
        "next_in_s": jinfo.get("next_in_s"), "contradiction": contradiction,
        "problems": (judgement or {}).get("error"), "tokens": [(judgement or {}).get("prompt_tokens"), (judgement or {}).get("completion_tokens")],
        "last_try_ago_s": jinfo.get("last_try_ago_s"),
    }
    ki = {"recent": [{"ts": r["ts"], "ok": bool(r["ok"]), "ms": r["latency_ms"], "ptok": r["prompt_tokens"], "ctok": r["completion_tokens"], "trigger": r["trigger"]}
                     for r in reversed(extra.get("judgements") or [])][-24:],
          "cards_ki": sum(1 for c in active_cards if c["source"] == "ki"), "cards_rules": sum(1 for c in active_cards if c["source"] != "ki"),
          "raises": len(raises), "gelassen": len(gelassen), "dampened": sum(1 for c in cards if c.get("damped"))}

    # KI-Fokus nur dort, wo er etwas Neues sagt: ein Rechner/das Netz, dessen Probleme schon alle als Karte erscheinen, braucht ihn nicht
    card_ids = {i for c in cards for i in c["fact_ids"]}

    def redundant(w):
        h = w[5:] if w.startswith("host:") else ("netz" if w == "net" else None)
        if not h or h not in hosts:
            return False
        probs = [i for i in hosts[h]["facts"] if rank(eff[i]) >= 1 and not snoozed(i)]
        return bool(probs) and all(i in card_ids for i in probs)
    focus = {x["widget"]: x["grund"] for x in (j["fokus"] if j and j.get("fokus") else []) if not redundant(x["widget"])}

    changes = [{"ts": t["ts"], "name": t["name"], "von": t["frm"], "nach": t["to_"], "detail": t["detail"]} for t in transitions[:14]]
    flat = [{"id": i, "name": f["name"], "group": f["group"], "host": f.get("host_label") or f.get("host") or "", "floor": f["floor"],
             "final": eff[i], "detail": f["detail"], "since": since.get(i), "snoozed_until": snooze.get(i)}
            for i, f in by_id.items() if rank(eff[i]) >= 1]
    flat.sort(key=lambda x: (-rank(x["final"]), x["name"]))
    total = len(by_id)
    return {
        "ts": now, "lage": lage, "judge": jv, "counts": counts, "snoozed_count": sum(1 for i in eff if snoozed(i)),
        "total": total, "ok_pct": round(100 * counts["ok"] / total) if total else 100,
        "attention": active_cards, "snoozed": snoozed_cards, "hints": hints[:30], "tiles": tiles, "internet": internet, "net": net,
        "suggestions": sugg, "candidates": others, "devices": {"summary": dsum, "unknown": unknown[:12], "alive": devices[:80]},
        "changes": changes, "facts": flat[:200], "advice": advice[:4], "ki": ki, "focus": focus, "layout": extra.get("layout"),
        "ops": ops_block(extra.get("ops_raw"), now),
        "ui": (cfg or {}).get("ui") or {},   # Standort: Titel, Anrede, ausgeblendete Karten (siehe sites/buero/config.json)
        "widgets": widget_ids(facts),
        "watch": [{"id": i[6:], "name": by_id[i]["name"], "final": eff[i], "detail": by_id[i]["detail"]} for i in by_id if i.startswith("watch:")],
    }
