#!/usr/bin/env python3
import json, os, socket, ssl, threading, time, urllib.request
from http.server import HTTPServer, BaseHTTPRequestHandler

# Cloudflare speed endpoints require a browser-like UA and tolerate unverified SSL
_UA = 'Mozilla/5.0 (compatible; speedtest)'
_SSL = ssl.create_default_context()
_SSL.check_hostname = False
_SSL.verify_mode = ssl.CERT_NONE

DATA = '/data/speedtest_history.json'
MAX_HISTORY = 96  # 96 Messungen = ~2 Tage bei 6h-Intervall

_lock = threading.Lock()

def load():
    if os.path.exists(DATA):
        with open(DATA, encoding='utf-8') as f:
            return json.load(f)
    return {'running': False, 'latest': None, 'history': []}

def save(d):
    os.makedirs('/data', exist_ok=True)
    tmp = DATA + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, DATA)

def measure_download():
    url = 'https://speed.cloudflare.com/__down?bytes=31457280'  # 30 MB
    req = urllib.request.Request(url, headers={'User-Agent': _UA})
    size = 0
    t0 = time.monotonic()
    try:
        r = urllib.request.urlopen(req, timeout=90, context=_SSL)
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            size += len(chunk)
        r.close()
        elapsed = time.monotonic() - t0
        if elapsed > 0 and size > 0:
            return round(size * 8 / elapsed / 1e6, 1)
    except Exception:
        pass
    return None

def measure_upload():
    data = b'\x00' * (8 * 1024 * 1024)  # 8 MB
    try:
        req = urllib.request.Request(
            'https://speed.cloudflare.com/__up',
            data=data, method='POST',
            headers={'User-Agent': _UA, 'Content-Type': 'application/octet-stream'}
        )
        t0 = time.monotonic()
        with urllib.request.urlopen(req, timeout=90, context=_SSL) as r:
            r.read()
        elapsed = time.monotonic() - t0
        if elapsed > 0:
            return round(len(data) * 8 / elapsed / 1e6, 1)
    except Exception:
        pass
    return None

def measure_ping():
    times = []
    for _ in range(5):
        try:
            t0 = time.monotonic()
            s = socket.create_connection(('1.1.1.1', 80), timeout=5)
            times.append((time.monotonic() - t0) * 1000)
            s.close()
            time.sleep(0.1)
        except Exception:
            pass
    if not times:
        return None
    times.sort()
    trimmed = times[1:-1] if len(times) >= 4 else times
    return round(sum(trimmed) / len(trimmed), 1)

def do_test():
    with _lock:
        d = load()
        if d.get('running'):
            return
        d['running'] = True
        save(d)

    try:
        ping = measure_ping()
        dl = measure_download()
        ul = measure_upload()
        entry = {
            'ts': time.strftime('%Y-%m-%dT%H:%M:%S'),
            'dl': dl,
            'ul': ul,
            'ping': ping,
        }
    except Exception as e:
        entry = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'error': str(e)}

    with _lock:
        d = load()
        d['running'] = False
        d['latest'] = entry
        if 'error' not in entry:
            d.setdefault('history', []).append(entry)
            if len(d['history']) > MAX_HISTORY:
                d['history'] = d['history'][-MAX_HISTORY:]
        save(d)

def auto_loop():
    time.sleep(90)  # Warmup nach Start
    while True:
        do_test()
        time.sleep(6 * 3600)  # alle 6 Stunden

threading.Thread(target=auto_loop, daemon=True).start()

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/speedtest.json') or self.path == '/':
            with _lock:
                body = json.dumps(load(), ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == '/run':
            with _lock:
                already = load().get('running', False)
            if not already:
                threading.Thread(target=do_test, daemon=True).start()
            body = json.dumps({'status': 'running' if already else 'started'}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *a):
        pass

print('Speedtest API :8001', flush=True)
HTTPServer(('0.0.0.0', 8001), H).serve_forever()
