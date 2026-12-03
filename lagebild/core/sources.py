"""Messpunkte ("Fakten") aus den vorhandenen Dashboard-Quellen und deterministische Regeln.

Dieser Teil ist der Boden: Er entscheidet ohne LLM, was mindestens warn/crit ist. Das LLM darf
darauf aufbauen (hochstufen, gruppieren, erklaeren), aber nie darunter gehen.
"""
import datetime
import json
import os
import socket
import statistics
import time
import urllib.request

from common import clean_text, fact, fetch_json, fmt_dauer

OPS_STATUS = {"ok": "ok", "warn": "warn", "fail": "crit", "off": "off", "unknown": "hint"}


def probe_tcp(host, port, timeout=1.5):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def probe_http(url, expect=None, timeout=4):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "lagebild/1"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(65536).decode("utf-8", "replace") if expect else ""
            if r.status >= 500:
                return False, "HTTP %d" % r.status
            if expect and expect not in body:
                return False, "Antwort ohne erwarteten Text"
            return True, ""
    except urllib.error.HTTPError as e:
        return (e.code < 500), "HTTP %d" % e.code
    except Exception as e:  # noqa: BLE001
        return False, type(e).__name__


def read_probes(path):
    """Ergebnisse des Scanners: {"host:port": (ok, ts)}; fehlt die Datei, gibt es einfach keine."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return {k: (bool(v.get("ok")), float(v.get("ts") or d.get("ts") or 0)) for k, v in (d.get("results") or {}).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def write_targets(path, targets):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": datetime.datetime.now().timestamp(), "targets": targets}, f)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def forecast_days_to_full(series, now, limit=100.0):
    """Lineare Regression ueber 7 Tage; Tage bis `limit`, None wenn flach/fallend oder zu wenig Verlauf."""
    pts = [(t, v) for t, v in series if t >= now - 7 * 86400]
    if len(pts) < 12 or (pts[-1][0] - pts[0][0]) < 1.5 * 86400:
        return None
    n = len(pts)
    xs = [(t - pts[0][0]) / 86400.0 for t, _ in pts]
    ys = [v for _, v in pts]
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    if slope <= 0.05:
        return None
    return max(0.0, (limit - ys[-1]) / slope)


def _walk_named(obj, out):
    """Alle Objekte mit id+name aus services.json einsammeln (Gruppen, Hosts, Hintergrund)."""
    if isinstance(obj, dict):
        if "id" in obj and "name" in obj and isinstance(obj["id"], str):
            out[obj["id"]] = obj
        for v in obj.values():
            _walk_named(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk_named(v, out)


class Sources:
    def __init__(self, cfg, store, http=fetch_json, tcp=probe_tcp, httpcheck=probe_http):
        self.cfg, self.store = cfg, store
        self.http, self.tcp, self.httpcheck = http, tcp, httpcheck
        self.svc_names = {}
        self.speed_hist = []   # [(ts, dl, ul, ping)] fuer das Diagramm
        self.ops_raw = None    # letzte gueltige ops.json (fuer Betriebskarte und Detailansicht)
        sc = cfg.get("scan", {})
        self.read_probes = lambda: read_probes(sc.get("probes_file", "/scan/probes.json"))
        self._publish = lambda targets: write_targets(sc.get("targets_file", "/scan/targets.json"), targets)
        self._last_targets = None
        self._fail_since = {}                      # id -> Zeit des ersten Fehlschlags (Karenzzeit gegen Flackern)
        self.grace_for = lambda host: 180          # Sekunden, bevor ein Ausfall gemeldet wird (Endgeraete: laenger)
        self.every_for = lambda host: 20           # Pruefabstand in Sekunden (Endgeraete: seltener, schont schlafende Geraete)

    # ---------------------------------------------------------------- Einlesen
    def _get(self, key, errs):
        if key not in self.cfg["sources"]:
            return None   # Quelle an diesem Standort nicht vorgesehen (Buero: kein Omada, kein Speedtest): weder lesen noch melden
        try:
            return self.http(self.cfg["sources"][key])
        except Exception as e:  # noqa: BLE001
            errs[key] = type(e).__name__
            return None

    def collect(self, now):
        errs = {}
        ops = self._get("ops", errs)
        status = self._get("status", errs)
        wlan = self._get("wlan", errs)
        speed = self._get("speedtest", errs)
        svc = self._get("services", errs)
        if svc:
            names = {}
            _walk_named(svc, names)
            self.svc_names = names

        facts, metrics, advice = [], {}, []
        stale = self.cfg["stale"]
        configured = self.cfg["sources"]
        if "ops" in configured:
            facts += self._meta("ops", "Dashboard-Betriebsdaten (ops.json)", ops, errs, now, stale["ops"], "crit")
        if "status" in configured:
            facts += self._meta("status", "Dashboard-Statusdaten (status.json)", status, errs, now, stale["status"], "crit")
        if ops:
            self.ops_raw = ops
            facts += self._from_ops(ops, now)
        if status:
            f2, m2 = self._from_status(status, now)
            facts += f2
            metrics.update(m2)
        if "wlan" in configured:
            wl_f, wl_adv = self._from_wlan(wlan, errs, now)
            facts += wl_f
            advice += wl_adv
        if speed:
            f3, m3 = self._from_speed(speed, now)
            facts += f3
            metrics.update(m3)
        elif "speedtest" in configured:
            facts.append(fact("meta:speedtest", "Speedtest-Daten", "hint", "nicht lesbar (%s)" % errs.get("speedtest", "?"),
                              src="meta", group="Datenquellen", kind="meta"))
        for k, v in metrics.items():
            self.store.record_metric(now, k, v)
        facts += self._metric_rules(metrics, now)
        facts += self._watchlist(now)
        return {"facts": facts, "metrics": metrics, "advice": advice, "errs": errs, "speed_hist": list(self.speed_hist), "ops_raw": self.ops_raw}

    # ------------------------------------------------------------------ Meta
    def _meta(self, key, label, data, errs, now, stale_s, sev):
        if data is None:
            return [fact("meta:" + key, label, sev, "nicht lesbar (%s)" % errs.get(key, "?"),
                         src="meta", group="Datenquellen", kind="meta")]
        age = now - float(data.get("ts") or now)
        if age > stale_s:
            return [fact("meta:" + key, label, sev, "seit %s keine neuen Daten" % fmt_dauer(age),
                         src="meta", group="Datenquellen", kind="meta")]
        return [fact("meta:" + key, label, "ok", "aktuell", src="meta", group="Datenquellen", kind="meta")]

    # ------------------------------------------------------------------- ops
    def _from_ops(self, d, now):
        out = []
        ts = float(d.get("ts") or now)
        for h in d.get("hosts", []):
            hid, label = h.get("id", "?"), h.get("name", h.get("id", "?"))
            optional = bool(h.get("optional"))
            reach = h.get("reach") or {}
            if hid != "netz":
                if not reach.get("up"):
                    floor = "off" if optional else "crit"
                    detail = "nicht erreichbar" + (" (optional, aus ist kein Alarm)" if optional else "")
                else:
                    floor, detail = "ok", "erreichbar%s" % (" (%d ms)" % reach["ms"] if reach.get("ms") else "")
                f = fact("ops:host:" + hid, label + ": Rechner erreichbar", floor, detail, src="ops",
                         group="Erreichbarkeit", host=hid, kind="host")
                f["host_label"] = label
                f["host_desc"] = clean_text(h.get("desc", ""), 80)
                out.append(f)
                at = h.get("agent_ts")
                if reach.get("up") and at and not optional:
                    age = ts - float(at)
                    if age > self.cfg["stale"]["agent_s"]:
                        out.append(fact("ops:agent:" + hid, label + ": Messagent meldet sich", "warn",
                                        "letzte Meldung vor %s" % fmt_dauer(age), src="ops", group="Datenquellen",
                                        host=hid, kind="agent"))
            for it in h.get("items", []):
                st = OPS_STATUS.get(it.get("status"), "hint")
                detail = it.get("detail") or ""
                if it.get("last_result") and it["last_result"] != "ok":
                    detail = (detail + " · letztes Ergebnis: " + str(it["last_result"])).strip(" ·")
                f = fact("ops:" + it["id"], it.get("name", it["id"]), st, detail, src="ops",
                         group=it.get("group", ""), host=hid, kind=it.get("kind", ""),
                         desc=it.get("desc", "") if st not in ("ok", "off") else "")
                f["host_label"] = label
                f["host_desc"] = clean_text(h.get("desc", ""), 80)
                if it.get("schedule"):
                    f["schedule"] = clean_text(it["schedule"], 40)
                hl = it.get("health") or {}
                if isinstance(hl, dict) and hl.get("temp") is not None:
                    f["value"], f["unit"] = hl["temp"], "°C"
                out.append(f)
        return out

    # ---------------------------------------------------------------- status
    def _from_status(self, d, now):
        out, metrics = [], {}
        crit_ids = set(self.cfg.get("critical_svc", []))
        for sid, s in (d.get("services") or {}).items():
            meta = self.svc_names.get(sid, {})
            name = meta.get("name", sid)
            if s.get("ms") is not None:
                metrics["svc.%s.ms" % sid] = float(s["ms"])
            if s.get("up"):
                floor, detail = "ok", "%s ms" % s.get("ms", "?")
            else:
                floor = "crit" if sid in crit_ids else "warn"
                detail = "nicht erreichbar (%s)" % (s.get("err") or ("HTTP %s" % s.get("code")))
            f = fact("svc:" + sid, name, floor, detail, src="status", group="Erreichbarkeit",
                     host=(meta.get("host") or "").lower(), kind="service", value=s.get("ms"), unit="ms")
            out.append(f)
        for host, vals in (d.get("metrics") or {}).items():
            for k, v in vals.items():
                if isinstance(v, (int, float)):
                    metrics["%s.%s" % (host, k)] = float(v)
        if d.get("prom_ok") is False:
            out.append(fact("meta:prom", "Prometheus-Abfrage", "warn", "Prometheus antwortet nicht", src="status",
                            group="Datenquellen", kind="meta"))
        elif "prom_ok" not in d or d["prom_ok"] is not None:   # prom_ok = null: kein Prometheus an diesem Standort (Buero)
            out.append(fact("meta:prom", "Prometheus-Abfrage", "ok", "ok", src="status", group="Datenquellen", kind="meta"))
        # Antwortzeit-Auffaelligkeit: 15-Min-Mittel deutlich ueber dem 7-Tage-Median
        for sid in (d.get("services") or {}):
            st = self.store.metric_stats("svc.%s.ms" % sid, now)
            if st and st["spanne_tage"] >= 1.0 and st["mean15"] > max(800, 6 * st["median7"]):
                name = self.svc_names.get(sid, {}).get("name", sid)
                out.append(fact("lat:" + sid, name + ": Antwortzeit", "hint",
                                "15-Min-Mittel %d ms, sonst ca. %d ms" % (st["mean15"], st["median7"]),
                                src="status", group="Erreichbarkeit", kind="latency", value=st["mean15"], unit="ms"))
        return out, metrics

    # ------------------------------------------------------------------ wlan
    def _from_wlan(self, d, errs, now):
        if d is None:
            return [fact("meta:wlan", "WLAN-Daten (Omada)", "warn", "nicht lesbar (%s)" % errs.get("wlan", "?"),
                         src="meta", group="Datenquellen", kind="meta")], []
        out = []
        age = now - float(d.get("ts") or now)
        if d.get("ok") is False:
            out.append(fact("meta:wlan", "WLAN-Daten (Omada)", "warn", "Omada-Abfrage fehlgeschlagen: %s" % d.get("error"),
                            src="wlan", group="Datenquellen", kind="meta"))
        elif age > self.cfg["stale"]["wlan"]:
            out.append(fact("meta:wlan", "WLAN-Daten (Omada)", "warn", "seit %s keine neuen Daten" % fmt_dauer(age),
                            src="wlan", group="Datenquellen", kind="meta"))
        else:
            out.append(fact("meta:wlan", "WLAN-Daten (Omada)", "ok", "aktuell", src="wlan", group="Datenquellen", kind="meta"))
        advice = [clean_text(x.get("text"), 300) for x in (d.get("findings") or []) if x.get("text")]
        return out, advice

    # ------------------------------------------------------------- speedtest
    def _from_speed(self, d, now):
        out, metrics = [], {}
        latest = d.get("latest") or {}
        hist = d.get("history") or []

        def parse(ts):
            try:  # naive Zeit, der Speedtest-Container laeuft in UTC
                return datetime.datetime.fromisoformat(ts).replace(tzinfo=datetime.timezone.utc).timestamp()
            except Exception:  # noqa: BLE001
                return None
        self.speed_hist = []
        for h in hist + [latest]:
            t = parse(h.get("ts", ""))
            if t and h.get("dl") is not None:
                self.speed_hist.append((t, float(h["dl"]), float(h.get("ul") or 0), float(h.get("ping") or 0)))
        self.speed_hist = sorted(set(self.speed_hist))[-120:]
        lt = parse(latest.get("ts", ""))
        if lt is None:
            return [fact("speed:fresh", "Speedtest", "hint", "keine Messung gefunden", src="speedtest",
                         group="Internet", kind="speed")], metrics
        age = now - lt
        ts_list = sorted(t for t in (parse(h.get("ts", "")) for h in hist) if t)
        gaps = [b - a for a, b in zip(ts_list, ts_list[1:]) if b > a]
        interval = statistics.median(gaps[-20:]) if gaps else 3600
        limit = max(3 * interval, 7200) + 1800
        out.append(fact("speed:fresh", "Speedtest: letzte Messung", "warn" if age > limit else "ok",
                        "vor %s" % fmt_dauer(age) + (" (Takt ca. %s)" % fmt_dauer(interval) if age > limit else ""),
                        src="speedtest", group="Internet", kind="speed"))
        for key, label in (("dl", "Internet Download"), ("ul", "Internet Upload"), ("ping", "Internet Ping")):
            if latest.get(key) is not None:
                metrics["speed." + key] = float(latest[key])
        base = [h["dl"] for h in hist[:-1] if h.get("dl")]
        if latest.get("dl") is not None and len(base) >= 10:
            med = statistics.median(base)
            ratio = latest["dl"] / med if med else 1
            floor = "warn" if ratio < 0.25 else "hint" if ratio < 0.5 else "ok"
            out.append(fact("speed:dl", "Internet Download", floor,
                            "%.0f Mbit/s (Median der letzten Messungen %.0f)" % (latest["dl"], med),
                            src="speedtest", group="Internet", kind="speed", value=latest["dl"], unit="Mbit/s"))
        return out, metrics

    # ------------------------------------------------------------ Kennzahlen
    def _metric_rules(self, metrics, now):
        out = []
        for r in self.cfg.get("metric_rules", []):
            key = r["key"]
            if key not in metrics:
                continue
            v, unit = metrics[key], r.get("unit", "")
            st = self.store.metric_stats(key, now)
            floor, notes = "ok", []

            def raise_to(new):
                nonlocal floor
                order = ["ok", "hint", "warn", "crit"]
                if order.index(new) > order.index(floor):
                    floor = new
            if "crit" in r and v >= r["crit"]:
                raise_to("crit"); notes.append("über %s%s" % (r["crit"], unit))
            elif "warn" in r and v >= r["warn"]:
                raise_to("warn"); notes.append("über %s%s" % (r["warn"], unit))
            if "mean15_warn" in r and st and st["mean15"] >= r["mean15_warn"]:
                pts = len(self.store.series(key, now - 900))
                if pts >= 3:
                    raise_to("warn"); notes.append("15-Min-Mittel %.0f%s" % (st["mean15"], unit))
            if r.get("forecast"):
                days = forecast_days_to_full(self.store.series(key, now - 7 * 86400), now)
                if days is not None:
                    notes.append("Trend 7 Tage: voll in ca. %.0f Tagen" % days)
                    raise_to("crit" if days < 3 else "warn" if days < 14 else "hint" if days < 45 else "ok")
            if "drop_vs_median" in r and st and st["spanne_tage"] >= 1.0 and v < st["median7"] - r["drop_vs_median"]:
                raise_to("warn"); notes.append("sonst %.0f, jetzt %.0f" % (st["median7"], v))
            if "reboot_s" in r and v < r["reboot_s"]:
                raise_to("hint"); notes.append("Neustart vor %s" % fmt_dauer(v))
            shown = fmt_dauer(v) if unit == "s" else ("%.1f%s" % (v, unit) if isinstance(v, float) and v != int(v) else "%d%s" % (v, unit))
            out.append(fact("met:" + key, r["name"], floor, (shown + (" · " + "; ".join(notes) if notes else "")),
                            src="metric", group="Kennzahlen", host=r.get("host", ""), kind="metric", value=v, unit=unit))
        return out

    # ---------------------------------------------------------- Beobachtungsliste
    def _watchlist(self, now):
        """TCP-Pruefungen: Die NAS prueft der Kern selbst, alles andere der Scanner (eigene Heimnetz-IP, macvlan).

        Grund: Von der NAS aus (Docker-Bruecke) sind macvlan-Geraete wie dashboard-lan und die VM nie erreichbar (Host<->Gast);
        der Scanner sieht sie, dafuer nicht die NAS. Der Kern schreibt die Ziele, der Scanner die Ergebnisse (gemeinsames Volume).

        Karenzzeit: Ein Ausfall wird erst nach `grace_for(host)` Sekunden gemeldet (Endgeraete wie Laptops laenger), damit ein
        Neustart, ein kurzer Aussetzer oder der Ruhezustand nicht als Stoerung und nicht als Flackern erscheint."""
        out, remote = [], []
        results = self.read_probes()
        core_hosts = set(self.cfg["scan"].get("core_probe_hosts", []))
        for w in self.store.watch_list(now):
            spec, label = w["spec"], w["label"]
            fid = "watch:" + w["id"]
            if w["type"] == "tcp":
                host, port = spec["host"], int(spec["port"])

                def mk(floor, detail, host=host, fid=fid, label=label, w=w):
                    f = fact(fid, label, floor, detail, src="watch", group="Beobachtet", kind="watch", tags=[w["source"]])
                    f["target"] = host
                    return f
                if host in core_hosts:
                    ok = self.tcp(host, port)
                else:
                    every = self.every_for(host)
                    remote.append({"host": host, "port": port, "every": every})
                    r = results.get("%s:%d" % (host, port))
                    if r is None or now - r[1] > max(180, 2 * every + 60):
                        out.append(mk("hint", "noch keine Messung vom Scanner"))
                        continue
                    ok = r[0]
                if ok:
                    self._fail_since.pop(fid, None)
                    out.append(mk("ok", "Port %s offen" % port))
                    continue
                t0 = self._fail_since.setdefault(fid, now)
                grace = self.grace_for(host)
                if now - t0 < grace:
                    out.append(mk("ok", "Port %s antwortet gerade nicht (seit %s, Karenzzeit %s)" % (port, fmt_dauer(now - t0), fmt_dauer(grace))))
                else:
                    out.append(mk("warn", "Port %s antwortet nicht" % port))
            elif w["type"] == "http":
                ok, why = self.httpcheck(spec["url"], spec.get("expect"))
                out.append(fact(fid, label, "ok" if ok else "warn", "erreichbar" if ok else why or "nicht erreichbar",
                                src="watch", group="Beobachtet", kind="watch", tags=[w["source"]]))
        if remote or self._last_targets:   # Ziele fuer den Scanner bereitstellen (auch die leere Liste, wenn alles entfernt wurde)
            self._publish(remote)
            self._last_targets = remote
        return out
