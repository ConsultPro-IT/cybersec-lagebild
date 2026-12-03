#!/usr/bin/env python3
"""Netzwerkscanner des Lagebilds (laeuft als eigener Container mit eigener Heimnetz-IP, macvlan).

Rein beobachtend:
  1. ARP-Durchlauf: je ein leeres UDP-Paket an jede Adresse des Heimnetzes loest die ARP-Aufloesung aus,
     danach wird die Nachbartabelle des Kernels gelesen (wer antwortet, ist da).
  2. Alle 30 Minuten: TCP-Verbindungsaufbau (connect) auf eine feste Portliste je erreichbarem Geraet.
     Es werden keine Daten gesendet, keine Anmeldung versucht, nichts ausser dem Verbindungsaufbau.
Nur das konfigurierte Heimnetz (Beispiel 192.168.10.0/24); andere Bereiche werden abgelehnt.
Ergebnis: /scan/scan.json (atomar geschrieben). Nur Standardbibliothek.
"""
import ipaddress
import json
import os
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config  # noqa: E402

ALLOWED_NETS = [ipaddress.ip_network("192.168.0.0/16"), ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("172.16.0.0/12")]


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def parse_arp(text, own_ip=None):
    """/proc/net/arp -> {ip: mac} nur fuer vollstaendige Eintraege."""
    out = {}
    for line in text.splitlines()[1:]:
        p = line.split()
        if len(p) < 4:
            continue
        ip, flags, mac = p[0], p[2], p[3].upper()
        if flags == "0x2" and mac != "00:00:00:00:00:00" and ip != own_ip:
            out[ip] = mac
    return out


def own_ip(gateway="192.168.10.1"):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((gateway, 9))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def arp_sweep(net, wait_s=8.0, read=None, sender=None):
    me = own_ip()
    targets = [str(h) for h in net.hosts()]
    send = sender or (lambda ip: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"", (ip, 9)))
    for ip in targets:
        try:
            send(ip)
        except OSError:
            pass
    time.sleep(wait_s)  # Kernel: veraltete Eintraege werden angefragt und fallen ggf. auf FAILED
    text = read() if read else open("/proc/net/arp", encoding="utf-8").read()
    return parse_arp(text, me), me


def port_sweep(ips, ports, timeout=0.6, workers=48, connect=None):
    def one(args):
        ip, port = args
        if connect:
            return ip, port, connect(ip, port)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            return ip, port, s.connect_ex((ip, port)) == 0
        except OSError:
            return ip, port, False
        finally:
            s.close()
    res = {ip: [] for ip in ips}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for ip, port, ok in ex.map(one, [(ip, p) for ip in ips for p in ports]):
            if ok:
                res[ip].append(port)
    return {ip: sorted(v) for ip, v in res.items()}


def read_targets(path, net, limit=50):
    """Ziele fuer Einzelpruefungen (schreibt der Kern): nur Adressen im Heimnetz, gueltiger Port, hoechstens `limit`.
    Ergebnis: [(ip, port, abstand_s)]; der Abstand (10 s bis 1 Std., Standard 20 s) schont Endgeraete, die schlafen."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f).get("targets") or []
    except (OSError, ValueError, AttributeError):
        return []
    out, seen = [], set()
    for t in raw:
        try:
            ip = ipaddress.ip_address(t["host"])
            port = int(t["port"])
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        try:
            every = max(10, min(3600, int(t.get("every") or 20)))
        except (TypeError, ValueError):
            every = 20   # unlesbarer Abstand: Standard, das Ziel selbst ist gueltig
        if ip in net and 0 < port < 65536 and (str(ip), port) not in seen:
            seen.add((str(ip), port))
            out.append((str(ip), port, every))
        if len(out) >= limit:
            break
    return out


def probe_targets(targets, timeout=1.5, connect=None):
    """TCP-Verbindungsaufbau je Ziel (ip, port[, ...]): {"ip:port": ok}."""
    def one(t):
        t = (t[0], t[1])
        if connect:
            return t, bool(connect(*t))
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            return t, s.connect_ex(t) == 0
        except OSError:
            return t, False
        finally:
            s.close()
    with ThreadPoolExecutor(max_workers=16) as ex:
        return {"%s:%d" % t: ok for t, ok in ex.map(one, targets)}


def probe_loop(sc, net, tick=10):
    """Eigener Takt neben dem ARP-Durchlauf: jedes Ziel in seinem Abstand (Server alle 20 s, Endgeraete seltener)."""
    results, last = {}, {}
    while True:
        try:
            targets = read_targets(sc.get("targets_file", "/scan/targets.json"), net)
            now = time.time()
            keep = {"%s:%d" % (ip, p) for ip, p, _ in targets}
            for k in [k for k in results if k not in keep]:
                del results[k]
            due = [(ip, p) for ip, p, ev in targets if now - last.get((ip, p), 0) >= ev]
            if due:
                res = probe_targets(due)
                t = time.time()
                for k, ok in res.items():
                    results[k] = {"ok": ok, "ts": t}
                for key in due:
                    last[key] = t
            write_atomic(sc.get("probes_file", "/scan/probes.json"), {"ts": now, "results": results})
        except Exception as e:  # noqa: BLE001
            log("Pruefung:", type(e).__name__, e)
        time.sleep(tick)


def write_atomic(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def main():
    cfg = load_config()
    sc = cfg["scan"]
    net = ipaddress.ip_network(sc["subnet"])
    if not any(net.subnet_of(a) for a in ALLOWED_NETS) or net.prefixlen < 24:
        sys.exit("Subnetz %s nicht erlaubt (nur private Netze, hoechstens /24)" % net)
    ports_by_ip, ports_ts, last_ports = {}, None, 0.0
    log("Scanner startet fuer", net)
    threading.Thread(target=probe_loop, args=(sc, net), daemon=True).start()
    while True:
        t0 = time.time()
        try:
            arp, me = arp_sweep(net)
            if t0 - last_ports >= sc["port_interval_s"] and arp:
                ports_by_ip = port_sweep(list(arp.keys()), sc["ports"])
                last_ports = ports_ts = time.time()
                log("Port-Durchlauf: %d Geraete, %d offene Ports" % (len(arp), sum(len(v) for v in ports_by_ip.values())))
            hosts = [{"ip": ip, "mac": mac, "ports": ports_by_ip.get(ip)} for ip, mac in sorted(arp.items(), key=lambda kv: ipaddress.ip_address(kv[0]))]
            write_atomic(sc["file"], {"ts": time.time(), "subnet": str(net), "self_ip": me, "ports_ts": ports_ts,
                                      "ports_scanned": len(sc["ports"]), "hosts": hosts})
        except Exception as e:  # noqa: BLE001
            log("Fehler:", type(e).__name__, e)
        time.sleep(max(5, sc["arp_interval_s"] - (time.time() - t0)))


if __name__ == "__main__":
    main()
