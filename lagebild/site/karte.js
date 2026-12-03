/* Angriffskarte: punktierte Weltkarte (Tag und Nacht live) und Heimnetz-Ansicht mit Angriffspfaden.
   Zeichnet nur, was /api/exposure liefert (Soll-Liste, Anmeldeprüfung). Alle Texte werden per textContent gesetzt, nie als HTML;
   keine Inline-Stile (Content-Security-Policy), nur CSS-Klassen und das Stilobjekt der Elemente. Die Landdaten (Natural Earth,
   gemeinfrei) liegen in karte_land.js. Zwei Einstiege: Karte.mini(canvas, summary) für die Kachel, Karte.mount(host, data, ctx) für das Detailfenster. */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg', RAD = Math.PI / 180, MW = 1440, MH = 720, mask = null;
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ── Land, Sonne, Farben ──────────────────────────────────── */
  function buildMask() {
    if (mask || !window.KARTE_LAND) return !!mask;
    var T = window.KARTE_LAND, tr = T.transform;
    var arcs = T.arcs.map(function (a) { var x = 0, y = 0; return a.map(function (p) { x += p[0]; y += p[1]; return [x * tr.scale[0] + tr.translate[0], y * tr.scale[1] + tr.translate[1]]; }); });
    function ring(idx) { var pts = []; idx.forEach(function (i) { var a = i < 0 ? arcs[~i].slice().reverse() : arcs[i]; pts = pts.concat(pts.length ? a.slice(1) : a); }); return pts; }
    function unwrap(p) {   // Ringe über den 180. Längengrad (Tschuktschen, Fidschi) sonst als Streifen über die ganze Karte
      var out = [], off = 0, prev = p[0][0];
      p.forEach(function (q, i) { if (i) { var d = q[0] + off - prev; if (d > 180) off -= 360; else if (d < -180) off += 360; } var x = q[0] + off; out.push([x, q[1]]); prev = x; });
      return out;
    }
    var c = document.createElement('canvas'); c.width = MW; c.height = MH;
    var g = c.getContext('2d'); g.fillStyle = '#fff'; g.beginPath();
    T.objects.land.geometries.forEach(function (geo) {
      (geo.type === 'MultiPolygon' ? geo.arcs : [geo.arcs]).forEach(function (poly) {
        poly.forEach(function (r) {
          var pts = unwrap(ring(r)), minLat = 90;
          pts.forEach(function (q) { if (q[1] < minLat) minLat = q[1]; });
          if (minLat < -60) return;   // Antarktis wird nicht gezeigt
          [-360, 0, 360].forEach(function (sh) {
            pts.forEach(function (q, i) { var x = (q[0] + sh + 180) * 4, y = (90 - q[1]) * 4; if (i) g.lineTo(x, y); else g.moveTo(x, y); });
            g.closePath();
          });
        });
      });
    });
    g.fill('evenodd');
    var d = g.getImageData(0, 0, MW, MH).data; mask = new Uint8Array(MW * MH);
    for (var i = 0; i < mask.length; i++) mask[i] = d[i * 4 + 3] > 127 ? 1 : 0;
    return true;
  }
  function sunNow() {
    var d = Date.now() / 86400000 + 2440587.5 - 2451545.0;
    var g = ((357.529 + 0.98560028 * d) % 360) * RAD, q = (280.459 + 0.98564736 * d) % 360;
    var L = (q + 1.915 * Math.sin(g) + 0.020 * Math.sin(2 * g)) * RAD, e = (23.439 - 0.00000036 * d) * RAD;
    var ra = Math.atan2(Math.cos(e) * Math.sin(L), Math.cos(L)), dec = Math.asin(Math.sin(e) * Math.sin(L));
    return { sd: Math.sin(dec), cd: Math.cos(dec), ra: ra, gmst: ((280.46061837 + 360.98564736629 * d) % 360) * RAD };
  }
  function hex2rgb(s) {
    s = (s || '').trim();
    if (s.charAt(0) === '#') { if (s.length === 4) s = '#' + s[1] + s[1] + s[2] + s[2] + s[3] + s[3]; return [parseInt(s.slice(1, 3), 16), parseInt(s.slice(3, 5), 16), parseInt(s.slice(5, 7), 16)]; }
    var m = s.match(/\d+/g); return m ? [+m[0], +m[1], +m[2]] : [139, 156, 255];
  }
  function colors() {
    var cs = getComputedStyle(document.documentElement), C = {};
    ['accent', 'accent-2', 'bad', 'warn', 'ok'].forEach(function (k) { C[k] = hex2rgb(cs.getPropertyValue('--' + k)); });
    C.light = document.documentElement.dataset.theme === 'light';
    return C;
  }
  function rgba(a, al) { return 'rgba(' + a[0] + ',' + a[1] + ',' + a[2] + ',' + al + ')'; }
  function bz(p0, c, p2, t) { var u = 1 - t; return [u * u * p0[0] + 2 * u * t * c[0] + t * t * p2[0], u * u * p0[1] + 2 * u * t * c[1] + t * t * p2[1]]; }
  function clamp01(x) { return Math.max(0, Math.min(1, x)); }
  function ease(t) { return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }

  /* ── Zeichner (eine Leinwand) ─────────────────────────────── */
  function Painter(canvas) { this.cv = canvas; this.ctx = canvas.getContext('2d'); this.W = 0; this.H = 0; this.C = colors(); }
  Painter.prototype.size = function (w, h) {
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.W = w; this.H = h; this.cv.width = Math.round(w * dpr); this.cv.height = Math.round(h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  };
  Painter.prototype.proj = function (c, lon, lat) { return [this.W / 2 + (lon - c.lon) * c.k, this.H / 2 - (lat - c.lat) * c.k]; };
  Painter.prototype.level = function (c, sv, step, al) {
    if (al < .02) return;
    var W = this.W, H = this.H, ctx = this.ctx, C = this.C, ppd = c.k, x0 = c.lon - W / 2 / ppd - step, x1 = c.lon + W / 2 / ppd + step;
    var yMax = Math.min(84, c.lat + H / 2 / ppd + step), yMin = Math.max(-57, c.lat - H / 2 / ppd - step), r = Math.min(1.7, Math.max(0.8, step * ppd * 0.2));
    var P = [new Path2D(), new Path2D(), new Path2D()];   // Nacht, Dämmerung, Tag
    for (var lat = Math.ceil(yMin / step) * step; lat <= yMax; lat += step) {
      var sl = Math.sin(lat * RAD), cl = Math.cos(lat * RAD), iy = Math.min(MH - 1, Math.max(0, ((90 - lat) * 4) | 0)) * MW, y = H / 2 - (lat - c.lat) * ppd;
      for (var lon = Math.ceil(x0 / step) * step; lon <= x1; lon += step) {
        var lw = ((lon + 540) % 360) - 180, ix = ((lw + 180) * 4) | 0; if (ix >= MW) ix = MW - 1;
        if (!mask[iy + ix]) continue;
        var el = sl * sv.sd + cl * sv.cd * Math.cos(sv.gmst + lon * RAD - sv.ra), b = el > 0.08 ? 2 : el > -0.08 ? 1 : 0, x = W / 2 + (lon - c.lon) * ppd;
        P[b].moveTo(x + r, y); P[b].arc(x, y, r, 0, 6.2832);
      }
    }
    var A = C.light ? [.34, .52, .78] : [.5, .66, .95];
    for (var i = 0; i < 3; i++) { ctx.fillStyle = rgba(C.accent, A[i] * al); ctx.fill(P[i]); }
  };
  Painter.prototype.dots = function (c, sv, alpha) {
    var nf = Math.max(0, Math.min(3, Math.log(c.k * 2 / 6) / Math.LN2)), n0 = Math.floor(nf), f = nf - n0;
    if (n0 >= 3) this.level(c, sv, 2 / 8, alpha);
    else { this.level(c, sv, 2 / Math.pow(2, n0), alpha * (1 - f)); if (f > 0.01) this.level(c, sv, 2 / Math.pow(2, n0 + 1), alpha * f); }
  };
  Painter.prototype.grid = function (c, a) {
    if (a < .02) return;
    var ctx = this.ctx, W = this.W, H = this.H;
    ctx.strokeStyle = rgba(this.C.accent, .07 * a); ctx.lineWidth = 1; ctx.beginPath();
    for (var lo = -180; lo <= 360; lo += 30) { var x = W / 2 + (lo - c.lon) * c.k; if (x < -2 || x > W + 2) continue; ctx.moveTo(x, 0); ctx.lineTo(x, H); }
    for (var la = -60; la <= 90; la += 30) { var y = H / 2 - (la - c.lat) * c.k; if (y < -2 || y > H + 2) continue; ctx.moveTo(0, y); ctx.lineTo(W, y); }
    ctx.stroke();
  };
  Painter.prototype.glow = function (x, y, rad, col, al) {
    var ctx = this.ctx, g = ctx.createRadialGradient(x, y, 0, x, y, rad); g.addColorStop(0, rgba(col, al)); g.addColorStop(1, rgba(col, 0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, rad, 0, 6.2832); ctx.fill();
  };
  Painter.prototype.worldArcs = function (c, a, now, home, partners, still) {
    if (a < .02) return;
    var ctx = this.ctx, C = this.C, h = this.proj(c, home.lon, home.lat);
    this.glow(h[0], h[1], still ? 26 : 70, C['accent-2'], .32 * a);
    partners.forEach(function (p, i) {
      var q = this.proj(c, p.lon, p.lat), mx = (h[0] + q[0]) / 2, my = (h[1] + q[1]) / 2, len = Math.hypot(q[0] - h[0], q[1] - h[1]);
      var ctl = [mx, my - len * .3 - (still ? 6 : 14)], col = p.richtung === 'beide' ? C.accent : C['accent-2'];
      ctx.strokeStyle = rgba(col, .42 * a); ctx.lineWidth = still ? 1 : 1.4; ctx.beginPath(); ctx.moveTo(q[0], q[1]); ctx.quadraticCurveTo(ctl[0], ctl[1], h[0], h[1]); ctx.stroke();
      if (still) { ctx.fillStyle = rgba(col, .9 * a); ctx.beginPath(); ctx.arc(q[0], q[1], 2.2, 0, 6.2832); ctx.fill(); return; }
      if (reduce) return;
      var per = 4300 + (i % 4) * 450;
      for (var j = 0; j < 2; j++) {
        var t = ((now / per) + i * .37 + j * .5) % 1; if (p.richtung === 'beide' && j === 1) t = 1 - t;
        var pt = bz(q, ctl, h, t); this.glow(pt[0], pt[1], 9, col, .85 * a);
        ctx.fillStyle = rgba(col, a); ctx.beginPath(); ctx.arc(pt[0], pt[1], 2, 0, 6.2832); ctx.fill();
      }
    }, this);
  };
  Painter.prototype.radar = function (e, now) {
    if (e < .05) return;
    var ctx = this.ctx, cx = this.W / 2, cy = this.H * .56;
    for (var i = 0; i < 3; i++) {
      var ph = ((now / 7000) + i / 3) % 1, r = ph * Math.max(this.W, this.H) * .62;
      ctx.strokeStyle = rgba(this.C['accent-2'], (1 - ph) * .2 * e); ctx.lineWidth = 1.2; ctx.beginPath(); ctx.arc(cx, cy, r, 0, 6.2832); ctx.stroke();
    }
  };

  /* ── Kachel: kleine Weltkarte, einmal gezeichnet ───────────── */
  function mini(canvas, s) {
    if (!buildMask()) return;
    var wrap = canvas.parentNode, home = s.heimat || { lon: 10.45, lat: 51.17 };
    function draw() {
      var W = wrap.clientWidth, H = wrap.clientHeight;
      if (!W || !H) return;
      var p = new Painter(canvas); p.size(W, H);
      var cam = { k: W / 335, lon: 8, lat: 29 };
      p.ctx.clearRect(0, 0, W, H);
      p.grid(cam, 1); p.dots(cam, sunNow(), 1); p.worldArcs(cam, 1, 0, home, s.gegenstellen || [], true);
    }
    draw();
    if (window.ResizeObserver) { var ro = new ResizeObserver(function () { if (!canvas.isConnected) { ro.disconnect(); return; } draw(); }); ro.observe(wrap); }
  }

  /* ── Detailfenster ────────────────────────────────────────── */
  var NODE_DEF = [
    { id: 'internet', ips: [], name: 'Internet', sub: 'Angreifer von außen', ic: 'globe', hue: 8, fx: .5, fy: .09, from: 'Von außen' },
    { id: 'gateway', ips: ['192.168.10.155'], name: 'Gateway', sub: 'VPN · .155', ic: 'plug', hue: 280, fx: .12, fy: .33, from: 'Vom Gateway (VPN)' },
    { id: 'fritz', ips: ['192.168.10.1'], name: 'Router', sub: 'Router · .1', ic: 'router', hue: 38, fx: .37, fy: .33, from: 'Vom Router' },
    { id: 'vm', ips: ['192.168.10.166'], name: 'VM', sub: 'Beispiel-VM · .166', ic: 'mail', hue: 330, fx: .63, fy: .33, from: 'Von der VM' },
    { id: 'laptop', ips: ['192.168.10.49'], name: 'Laptop', sub: 'Arbeitsgerät', ic: 'laptop', hue: 214, fx: .88, fy: .33, from: 'Vom Laptop' },
    { id: 'nas', ips: ['192.168.10.62'], name: 'NAS', sub: 'NAS · .62', ic: 'server', hue: 190, fx: .5, fy: .56, from: 'Von der NAS' },
    { id: 'spark', ips: ['192.168.10.178'], name: 'Spark', sub: 'KI-Rechner · .178', ic: 'cpu', hue: 150, fx: .15, fy: .83, from: 'Vom Spark' },
    { id: 'tplink', ips: ['192.168.10.24', '192.168.10.25', '192.168.10.26'], name: 'Netzgeräte', sub: 'Switch und Access Points', ic: 'wifi', hue: 170, fx: .5, fy: .83, from: 'Von den TP-Link-Geräten' },
    { id: 'jetson', ips: ['192.168.10.200'], name: 'Jetson', sub: 'KI-Rechner · .200', ic: 'box', hue: 30, fx: .85, fy: .83, from: 'Vom Jetson' }
  ];
  var RANK = { rot: 3, gelb: 2, gruen: 1, grau: 0 };

  function buildModel(data) {
    var nodes = {}, order = [], byIp = {}, k = data.karte || {};
    function add(def) { var n = { id: def.id, name: def.name, sub: def.sub, ic: def.ic, hue: def.hue, fx: def.fx, fy: def.fy, from: def.from, ips: def.ips.slice(), services: [] }; nodes[def.id] = n; order.push(n.id); def.ips.forEach(function (ip) { byIp[ip] = n.id; }); return n; }
    var defs = (k.knoten || []).length ? k.knoten : NODE_DEF;   // Büro: Knoten aus der Soll-Liste; ohne Angabe die feste Heim-Liste
    if (!defs.some(function (d) { return d.id === 'internet'; })) defs = [NODE_DEF[0]].concat(defs);
    defs.forEach(function (d) { if (d.id === 'internet' || d.ips.some(function (ip) { return (data.geraete || []).some(function (g) { return g.ip === ip; }) || (k.geraete_extra || []).some(function (g) { return g.ip === ip; }); })) add(d); });
    var extra = 0;
    (data.geraete || []).forEach(function (g) {
      if (!byIp[g.ip]) { extra++; add({ id: 'ip' + g.ip, ips: [g.ip], name: g.name, sub: g.ip, ic: 'dot', hue: 215, fx: Math.min(.92, .08 + .14 * extra), fy: .95, from: 'Von ' + g.name }); }
      var n = nodes[byIp[g.ip]];
      g.dienste.forEach(function (s) { n.services.push({ ip: g.ip, port: s.port, name: s.name, dev: g.name, soll: s.soll, ist: s.ist, status: s.status, beleg: s.beleg, bekannt: s.bekannt, grund: s.grund, key: g.ip + ':' + s.port }); });
    });
    (k.geraete_extra || []).forEach(function (g) { if (nodes[byIp[g.ip]] && nodes[byIp[g.ip]].id === 'laptop') { nodes.laptop.name = g.name; nodes.laptop.sub = g.sub || nodes.laptop.sub; } });
    return { nodes: nodes, order: order, byIp: byIp };
  }

  function mount(host, data, ctx) {
    var h = ctx.h, icon = ctx.icon, chip = ctx.chip, dot = ctx.dot, isq = ctx.isq, dur = ctx.dur;
    var NW = ((data.karte || {}).netzwort) || 'Heimnetz';   // Wort für das eigene Netz (Büro: Büronetz)
    var S = { data: data, model: null, view: 'world', start: 'internet', on: {}, u: 0, anim: null, alive: true, dirty: true, last: 0, W: 0, H: 0, det: false, sig: null };
    var el = {}, pos = {}, nodeEls = {}, partEls = [], homeEl = null, painter = null;

    /* Aufbau der festen Teile */
    el.cv = h('canvas', { 'aria-hidden': 'true' });
    el.lan = h('div', { class: 'km-lan' }, h('span', { text: NW }));
    el.arcs = document.createElementNS(NS, 'svg'); el.arcs.setAttribute('class', 'km-arcs'); el.arcs.setAttribute('aria-hidden', 'true');
    el.net = h('div', { class: 'km-layer' }); el.wp = h('div', { class: 'km-layer' });
    el.tr = h('div', { class: 'km-tr' }); el.legend = h('div', { class: 'km-legend' });
    el.stage = h('div', { class: 'km-stage' }, el.cv, el.lan, el.arcs, el.net, el.wp, el.tr, el.legend);
    el.seg = h('div', { class: 'seg km-seg', role: 'group', 'aria-label': 'Ansicht' },
      h('button', { class: 'seg-b on', type: 'button', 'data-v': 'world', 'aria-pressed': 'true', text: 'Welt' }), h('button', { class: 'seg-b', type: 'button', 'data-v': 'net', 'aria-pressed': 'false', text: NW }));
    el.sub = h('span', { class: 'km-sub' });
    el.hero = h('section', { class: 'hero km-hero', 'aria-live': 'polite' });
    el.ein = h('section', { class: 'widget km-ein' });
    el.meas = h('section', { class: 'widget km-measw' });
    host.replaceChildren(h('div', { class: 'km' },
      h('div', { class: 'km-ctl' }, el.sub, el.seg),
      h('div', { class: 'km-grid' },
        h('div', { class: 'km-col km-col-l' }, el.stage, el.meas),
        h('div', { class: 'km-col km-col-r' }, el.hero, el.ein))));
    painter = new Painter(el.cv);

    /* Modell */
    function nodeOf(ip) { return S.model.nodes[S.model.byIp[ip]]; }
    function cat(s) {
      if (s.status === 'abweichung') return S.on[s.key] ? 'gruen' : 'rot';
      if (s.status === 'ok' && s.soll === 'offen') return 'gelb';
      if (s.status === 'ok' && s.soll === 'anmeldung') return 'gruen';
      if (s.status === 'ok' && s.soll === 'aus') return null;   // abgeschaltet: nichts zu erreichen
      if (s.status === 'fehlt') return null;                    // antwortet nicht
      return 'grau';                                            // unklar oder nicht prüfbar
    }
    function reach() {
      var items = [], k = (S.data.karte || {}), start = S.start, m = S.model;
      if (start === 'internet') {
        (k.aussen || []).forEach(function (a) { var n = nodeOf(a.ziel); if (n) items.push({ node: n.id, name: a.weg, dev: n.name, cat: 'gruen', beleg: a.schutz + (a.beleg ? ' · ' + a.beleg : ''), static: true }); });
        return items;
      }
      m.order.forEach(function (id) {
        if (id === 'internet' || id === start) return;
        m.nodes[id].services.forEach(function (s) {
          var c = cat(s); if (!c) return;
          items.push({ node: id, name: s.name, dev: s.dev, cat: c, beleg: s.beleg, bekannt: s.bekannt, grund: s.grund, key: s.key, soll: s.soll, ist: s.ist });
        });
      });
      (k.schluessel || []).forEach(function (r) {
        var von = nodeOf(r.von); if (!von || von.id !== start) return;
        var key = 'schluessel:' + r.von;
        r.auf.forEach(function (ip) { var n = nodeOf(ip); if (n && n.id !== start) items.push({ node: n.id, name: 'SSH-Zugang per Schlüssel', dev: n.name, cat: S.on[key] ? 'gruen' : 'rot', beleg: r.beleg, key: key, own: true }); });
      });
      return items;
    }
    function measures() {
      var out = [], k = (S.data.karte || {}), m = S.model;
      m.order.forEach(function (id) {
        m.nodes[id].services.forEach(function (s) {
          if (s.status !== 'abweichung') return;
          out.push({ key: s.key, t: s.name + (s.soll === 'aus' ? ' abschalten' : s.ist === 'einrichtung_offen' ? ' fertig einrichten' : ' absichern'), w: m.nodes[id].name, s: s.bekannt || '' });
        });
      });
      (k.schluessel || []).forEach(function (r) {
        var von = nodeOf(r.von); if (!von) return;
        out.push({ key: 'schluessel:' + r.von, t: 'SSH-Schlüssel mit Passphrase schützen', w: 'Zugang vom ' + von.name + ' zu ' + r.auf.map(function (ip) { var n = nodeOf(ip); return n ? n.name : ip; }).join(', '), s: '' });
      });
      return out;
    }
    function lst(a) { return a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' und ' + a[a.length - 1]; }
    function uniq(a) { return a.filter(function (v, i) { return a.indexOf(v) === i; }); }

    /* Knoten und Pfade */
    function layout() {
      var W = S.W, H = S.H;
      S.model.order.forEach(function (id) { var n = S.model.nodes[id]; pos[id] = [n.fx * W, n.fy * H]; var e = nodeEls[id]; if (e) { e.style.left = pos[id][0] + 'px'; e.style.top = pos[id][1] + 'px'; } });
      el.lan.style.left = (.03 * W) + 'px'; el.lan.style.top = (.21 * H) + 'px'; el.lan.style.width = (.94 * W) + 'px'; el.lan.style.height = (.77 * H) + 'px';
    }
    function buildNodes() {
      el.net.replaceChildren(); nodeEls = {};
      S.model.order.forEach(function (id) {
        var n = S.model.nodes[id];
        var e = h('div', { class: 'nd', role: 'button', tabindex: '0', 'aria-label': 'Startpunkt ' + n.name }, isq(n.ic, n.hue), h('span', null, h('b', { text: n.name }), h('small', { text: n.sub })));
        e.addEventListener('click', function () { pick(id); });
        e.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); pick(id); } });
        el.net.appendChild(e); nodeEls[id] = e;
      });
    }
    function arcPath(a, b) {
      var cx = S.W / 2, cy = S.H * .58, mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2, dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy) || 1, nx = -dy / len, ny = dx / len;
      if (nx * (mx - cx) + ny * (my - cy) < 0) { nx = -nx; ny = -ny; }
      var k = .16 * len;
      return 'M' + a[0].toFixed(1) + ' ' + a[1].toFixed(1) + ' Q' + (mx + nx * k).toFixed(1) + ' ' + (my + ny * k).toFixed(1) + ' ' + b[0].toFixed(1) + ' ' + b[1].toFixed(1);
    }
    function path(d, cls) { var p = document.createElementNS(NS, 'path'); p.setAttribute('class', cls); p.setAttribute('d', d); return p; }
    function paintGraph() {
      var items = reach(), by = {}, red = {};
      items.forEach(function (i) { by[i.node] = Math.max(by[i.node] || 0, RANK[i.cat]); if (i.cat === 'rot') red[i.node] = (red[i.node] || 0) + 1; });
      while (el.arcs.firstChild) el.arcs.removeChild(el.arcs.firstChild);
      S.model.order.forEach(function (id) {
        var n = S.model.nodes[id], e = nodeEls[id], lv = by[id] || 0, c = 'nd';
        if (id === S.start) c += ' st-start'; else if (id !== 'internet' || S.start === 'internet') c += ['', ' st-green', ' st-amber', ' st-red'][lv];
        e.className = c; e.setAttribute('aria-pressed', id === S.start ? 'true' : 'false');
        Array.prototype.slice.call(e.querySelectorAll('.nd-b,.nd-tag')).forEach(function (x) { x.remove(); });
        if (id !== S.start && red[id]) { var b = h('span', { class: 'nd-b', title: red[id] + ' ungeschützt', text: String(red[id]) }); e.appendChild(b); }
        if (id === S.start) e.appendChild(h('span', { class: 'nd-tag', text: 'Startpunkt' }));
        if (id === S.start || !pos[id] || !pos[S.start] || lv < 1) return;
        var cls = ['', 'green', 'amber', 'red'][lv], d = arcPath(pos[S.start], pos[id]);
        el.arcs.appendChild(path(d, 'ar base ' + cls)); el.arcs.appendChild(path(d, 'ar dots ' + cls));
      });
      return items;
    }

    /* Anzeige rechts und unten */
    var FACT_DOT = { rot: 'bad', gelb: 'warn', gruen: 'ok', grau: 'idle' };
    function paintPanels(items) {
      var m = S.model, start = m.nodes[S.start], k = S.data.karte || {};
      var red = items.filter(function (i) { return i.cat === 'rot'; }), amb = items.filter(function (i) { return i.cat === 'gelb'; }), grn = items.filter(function (i) { return i.cat === 'gruen'; }), gray = items.filter(function (i) { return i.cat === 'grau'; });
      var own = red.filter(function (i) { return i.own; }), reds = red.filter(function (i) { return !i.own; });
      var lv = 'ok', head, lead;
      if (S.start === 'internet') {
        head = (k.aussen || []).length ? 'Von außen bleibt das ' + NW + ' zu' : 'Wege von außen sind nicht erfasst';
        if (!(k.aussen || []).length) lv = 'hint';
        lead = (k.aussen || []).length ? 'Nur ' + lst((k.aussen || []).map(function (a) { return a.weg; })) + ' führen hinein, und alle verlangen ein Geheimnis. Alles andere liegt hinter dem Provider-NAT.' : 'Es ist kein Weg von außen hinterlegt.';
      } else if (!red.length) {
        head = start.from + ' aus ist nichts ohne Anmeldung erreichbar';
        lead = (amb.length ? amb.length + ' Dienste sind bewusst offen. ' : '') + (grn.length ? grn.length + ' verlangen eine Anmeldung.' : 'Es gibt nichts zu prüfen.');
      } else {
        lv = (own.length || red.length >= 4) ? 'crit' : 'warn';
        head = start.from + ' aus liegt ' + (red.length >= 4 ? 'vieles' : 'einiges') + ' offen';
        lead = (reds.length ? reds.length + (reds.length === 1 ? ' Dienst' : ' Dienste') + ' ohne Anmeldung auf ' + uniq(reds.map(function (i) { return i.node; })).length + (uniq(reds.map(function (i) { return i.node; })).length === 1 ? ' Gerät' : ' Geräten') : '') + (own.length ? (reds.length ? ', dazu ' : '') + 'SSH-Zugang per Schlüssel auf ' + own.length + (own.length === 1 ? ' Gerät' : ' Geräte') : '') + (amb.length ? ', ' + amb.length + ' bewusst offen' : '') + '.';
      }
      var total = red.length + amb.length + grn.length, pct = total ? Math.round(grn.length / total * 100) : 0;
      el.hero.className = 'hero km-hero' + (lv === 'ok' ? '' : ' ' + lv);
      var C = 2 * Math.PI * 42, off = 0, svg = document.createElementNS(NS, 'svg'); svg.setAttribute('viewBox', '0 0 100 100'); svg.setAttribute('aria-hidden', 'true');
      function circ(cls, len, o) { var c = document.createElementNS(NS, 'circle'); c.setAttribute('class', cls); c.setAttribute('cx', '50'); c.setAttribute('cy', '50'); c.setAttribute('r', '42'); if (len != null) { c.setAttribute('stroke-dasharray', Math.max(.1, len - 2).toFixed(1) + ' ' + C.toFixed(1)); c.setAttribute('stroke-dashoffset', (-o).toFixed(1)); } return c; }
      svg.appendChild(circ('seg-bg'));
      if (total) [['seg-crit', red.length], ['seg-warn', amb.length], ['seg-ok', grn.length]].forEach(function (s) { if (!s[1]) return; var len = C * s[1] / total; svg.appendChild(circ('seg ' + s[0], len, off)); off += len; });
      var donut = h('div', { class: 'donut' }, svg, h('div', { class: 'donut-c' }, h('b', null, total ? String(pct) : '–', total ? h('small', { text: '%' }) : null), h('span', { text: 'geschützt' })));
      var kp = function (cls, label, n) { return h('div', { class: 'kpi ' + cls }, h('small', { text: label }), h('b', { text: String(n) })); };
      el.hero.replaceChildren(donut,
        h('div', null, h('div', { class: 'hero-top' }, lv === 'ok' ? chip('Geschützt', 'ok', 'shieldok') : lv === 'crit' ? chip('Offen', 'crit', 'xcircle') : lv === 'hint' ? chip('Nicht erfasst', 'hint', 'info') : chip('Angreifbar', 'warn', 'alert'), chip('Start: ' + start.name, 'hint', 'arrow')), h('h2', { text: head }), h('p', { class: 'lead', text: lead })),
        h('div', { class: 'kpis' }, kp('crit', 'Ungeschützt', red.length), kp('warn', 'Bewusst offen', amb.length), kp('ok', 'Geschützt', grn.length)));

      /* Einordnung: feste Textbausteine aus den Messwerten, kein Modell */
      var parts = [];
      if (S.start === 'internet') {
        parts.push((k.aussen || []).length ? 'Von außen führen nur diese Wege ins Netz: ' + lst((k.aussen || []).map(function (a) { var n = nodeOf(a.ziel); return a.weg + (n ? ' (' + n.name + ')' : ''); })) + '. Alle verlangen ein Geheimnis. Alles andere liegt hinter dem Provider-NAT.' : 'Es ist kein Weg von außen hinterlegt.');
        parts.push((k.aussen || []).length ? 'Das stammt aus der Soll-Liste (Abschnitt karte) und wird nicht automatisch gemessen.' : 'Ob das Netz von außen erreichbar ist (Portfreigaben der FRITZ!Box, VPN), ist weder erfasst noch gemessen. Die Karte zeigt deshalb nur, was Geräte im ' + NW + ' voneinander erreichen.');
      } else {
        if (reds.length) parts.push(start.from + ' erreicht ein Angreifer ' + (reds.length === 1 ? '1 Dienst' : reds.length + ' Dienste') + ' ohne Anmeldung: ' + lst(reds.slice(0, 6).map(function (i) { return i.dev + ' · ' + i.name; })) + (reds.length > 6 ? ' und ' + (reds.length - 6) + ' weitere' : '') + '.');
        if (own.length) parts.push('Auf dem ' + start.name + ' liegen außerdem SSH-Schlüssel für ' + lst(uniq(own.map(function (i) { return i.dev; }))) + '. Wer ' + start.name + ' übernimmt, verwaltet damit diese Geräte.');
        if (amb.length) parts.push('Bewusst offen (so festgelegt): ' + lst(uniq(amb.map(function (i) { return i.name; })).slice(0, 8)) + '.');
        if (!red.length && !amb.length) parts.push(start.from + ' verlangt jeder erreichbare und prüfbare Dienst ein Geheimnis.');
        if (gray.length) parts.push(gray.length + ' Dienste lassen sich nicht prüfen (zum Beispiel SSH oder Seiten, die die Anmeldung erst im Browser zeigen).');
        parts.push(k.netz_flach === false ? 'Die Karte nimmt an, dass sich die Geräte im ' + NW + ' gegenseitig erreichen. Das ist nicht gemessen (VLANs, Firewalls auf den Rechnern).' : 'Das Netz ist flach: Jedes Gerät sieht jedes andere.');
      }
      var facts = [];
      if (S.start === 'internet') items.forEach(function (i) { facts.push(['ok', i.name + ' (' + i.dev + ')', i.beleg]); });
      else {
        own.slice(0, 1).forEach(function (i) { facts.push(['crit', 'SSH-Schlüssel auf dem ' + start.name, i.beleg]); });
        reds.slice(0, 4).forEach(function (i) { facts.push([i.bekannt ? 'warn' : 'crit', i.dev + ' · ' + i.name, i.beleg + (i.bekannt ? ' · bekannt: ' + i.bekannt : '')]); });
      }
      var open = measures().filter(function (x) { return !S.on[x.key]; }).filter(function (x) { return red.some(function (i) { return i.key === x.key; }); })[0];
      var rows = items.slice().sort(function (a, b) { return RANK[b.cat] - RANK[a.cat]; }).map(function (i) {
        return h('div', { class: 'row' }, dot(FACT_DOT[i.cat]), h('div', { class: 'grow' }, h('b', { text: S.start === 'internet' ? i.name + ' (' + i.dev + ')' : i.dev + ' · ' + i.name }), h('span', { text: i.beleg || '' })),
          h('span', { class: 'lvl', text: i.cat === 'rot' ? (i.own ? 'per Schlüssel' : 'ohne Anmeldung') : i.cat === 'gelb' ? 'bewusst offen' : i.cat === 'gruen' ? 'geschützt' : 'nicht prüfbar' }));
      });
      var age = S.data.alter_s;
      el.ein.replaceChildren(
        h('div', { class: 'w-head' }, isq('sparkles', 150), h('div', { class: 'w-title' }, 'Einordnung', h('small', { text: 'Startpunkt: ' + start.name })), chip('Regeln', '', 'shield')),
        h('div', { class: 'w-body' },
          h('p', { class: 'km-story', text: parts.join(' ') }),
          facts.length ? h('div', { class: 'stack' }, facts.map(function (f) { return h('div', { class: 'issue ' + (f[0] === 'ok' ? 'hint' : f[0]) }, dot(f[0] === 'crit' ? 'bad' : f[0] === 'warn' ? 'warn' : 'ok'), h('div', null, h('b', { text: f[1] }), h('span', { text: 'Beleg · ' + f[2] }))); })) : null,
          open ? h('div', { class: 'ac-todo km-todo' }, icon('check'), h('div', null, h('small', { text: 'Vorschlag · wird nicht umgesetzt' }), open.t + '.',
            h('div', { class: 'acts-row' }, h('button', { class: 'btn sm', type: 'button', onclick: function () { S.on[open.key] = true; paintAll(); } }, 'In der Vorschau anwenden')))) : null,
          rows.length ? h('details', { class: 'more', open: S.det ? '' : null, ontoggle: function (ev) { S.det = ev.target.open; } }, h('summary', { text: 'Alle erreichbaren Dienste (' + rows.length + ')' }), h('div', { class: 'list' }, rows)) : null,
          h('div', { class: 'small dim', text: (S.data.geprueft ? 'Geprüft vor ' + dur(age) : 'Die erste Prüfung läuft noch') + ' · Soll-Liste vom ' + (S.data.stand_soll || '?') + '. Rot: laut Soll-Liste muss eine Anmeldung nötig sein, ist es aber nicht. Gelb: bewusst offen. Grün: verlangt eine Anmeldung. Grau: nicht prüfbar.' })));

      /* Maßnahmen durchspielen */
      var ms = measures(), all = ms.length && ms.every(function (x) { return S.on[x.key]; });
      el.meas.replaceChildren(
        h('div', { class: 'w-head' }, isq('shieldok', 150), h('div', { class: 'w-title' }, 'Maßnahmen durchspielen', h('small', { text: 'Nur Vorschau, es wird nichts geändert' })),
          ms.length ? h('button', { class: 'btn', type: 'button', onclick: function () { ms.forEach(function (x) { S.on[x.key] = !all; }); paintAll(); } }, all ? 'Alle zurücknehmen' : 'Alle anwenden') : null),
        ms.length ? h('div', { class: 'km-meas' }, ms.map(function (x) {
          var on = !!S.on[x.key];
          return h('div', { class: 'mcard' + (on ? ' on' : '') }, h('div', { class: 'mc-h' }, isq(on ? 'shieldok' : 'shield', on ? 150 : 40, true), h('b', { text: x.t })),
            h('p', { text: 'Wirkt auf: ' + x.w + (x.s ? ' · ' + x.s : '') }),
            h('button', { class: 'btn sm' + (on ? ' on' : ''), type: 'button', 'aria-pressed': on ? 'true' : 'false', onclick: function () { S.on[x.key] = !S.on[x.key]; paintAll(); } }, on ? 'Angewendet' : 'Anwenden'));
        })) : h('div', { class: 'calm' }, icon('shieldok'), 'Es gibt nichts zu härten: kein Dienst weicht von der Soll-Liste ab.'));

      el.sub.textContent = S.view === 'world' ? 'Welt · Tag und Nacht live' : NW + ' · Gerät antippen';
      el.tr.replaceChildren.apply(el.tr, [S.view === 'world'
        ? ((k.aussen || []).length ? chip('Von außen: ' + (k.aussen || []).length + ' Wege, alle mit Geheimnis', 'ok', 'shieldok') : null)
        : (S.start === 'internet' ? chip('Gerät antippen: Was wäre, wenn es fällt?', 'hint', 'info') : chip('Startpunkt: ' + start.name, 'hint', 'arrow'))].filter(Boolean));
      el.legend.replaceChildren.apply(el.legend, S.view === 'world'
        ? [chip('Tag und Nacht live', '', 'sun'), h('span', { class: 'chip' }, dot('ok'), 'Abruf ins ' + NW), h('span', { class: 'chip' }, dot('hint'), 'Zugang in beide Richtungen')]
        : [h('span', { class: 'chip' }, dot('bad'), 'ohne Anmeldung'), h('span', { class: 'chip' }, dot('warn'), 'bewusst offen'), h('span', { class: 'chip' }, dot('ok'), 'geschützt')]);
    }
    function paintAll() { paintPanels(paintGraph()); }
    function pick(id) { S.start = id; paintAll(); }

    /* Weltpins */
    function buildPins() {
      el.wp.replaceChildren(); partEls = [];
      homeEl = h('button', { class: 'hp', type: 'button', 'aria-label': NW + ' öffnen', onclick: function () { setView('net'); } }, h('i', { class: 'hp-ring' }), h('i', { class: 'hp-ring r2' }),
        h('span', { class: 'hp-core' }, icon('home')), h('span', { class: 'hp-l' }, h('b', { text: NW }), h('small', { text: 'zum Hineinzoomen tippen' })));
      el.wp.appendChild(homeEl);
      ((S.data.karte || {}).gegenstellen || []).forEach(function (p) {
        var d = h('div', { class: 'wp ' + (p.richtung === 'beide' ? 'both' : 'in') + ' ' + p.lage }, h('i'), h('span', null, h('b', { text: p.name }), h('small', { text: p.sub })));
        el.wp.appendChild(d); partEls.push(d);
      });
    }

    /* Ansicht, Zoom, Schleife */
    function home() { return ((S.data.karte || {}).heimat) || { lon: 10.45, lat: 51.17 }; }
    function camAt(e) {
      var a = S.W / 335, b = a * 24, k = a * Math.pow(b / a, e), s = (1 / k - 1 / a) / (1 / b - 1 / a), hm = home();
      return { k: k, lon: 8 + (hm.lon - 8) * s, lat: 16 + (hm.lat - 16) * s };
    }
    function setView(v) {
      if (v === S.view) return;
      S.view = v; if (v === 'world') S.start = 'internet';
      S.anim = { from: S.u, to: v === 'net' ? 1 : 0, t0: performance.now(), dur: reduce ? 1 : 1400 };
      Array.prototype.forEach.call(el.seg.querySelectorAll('.seg-b'), function (b) { var on = b.dataset.v === v; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); });
      paintAll();
    }
    el.seg.addEventListener('click', function (ev) { var b = ev.target.closest('.seg-b'); if (b) setView(b.dataset.v); });
    function frame(now) {
      if (!S.alive) return;
      requestAnimationFrame(frame);
      if (document.hidden || !S.W || !mask) return;
      if (!S.anim && !S.dirty && now - S.last < 33) return;
      S.last = now;
      if (S.anim) { var p = Math.min(1, (now - S.anim.t0) / S.anim.dur); S.u = S.anim.from + (S.anim.to - S.anim.from) * p; if (p >= 1) { S.u = S.anim.to; S.anim = null; } }
      S.dirty = false;
      var e = ease(S.u), c = camAt(e), sv = sunNow(), P = painter, hm = home();
      P.ctx.clearRect(0, 0, P.W, P.H);
      P.grid(c, 1 - e * .8); P.dots(c, sv, 1 - e * .45);
      P.worldArcs(c, 1 - clamp01(e / .5), now, hm, (S.data.karte || {}).gegenstellen || [], false); P.radar(e, now);
      var pa = 1 - clamp01(e / .45), na = clamp01((e - .5) / .45), hp = P.proj(c, hm.lon, hm.lat);
      el.wp.style.opacity = String(pa); el.wp.style.visibility = pa < .02 ? 'hidden' : 'visible';
      homeEl.style.transform = 'translate(' + hp[0].toFixed(1) + 'px,' + hp[1].toFixed(1) + 'px)';
      ((S.data.karte || {}).gegenstellen || []).forEach(function (pt, i) { var q = P.proj(c, pt.lon, pt.lat); if (partEls[i]) partEls[i].style.transform = 'translate(' + q[0].toFixed(1) + 'px,' + q[1].toFixed(1) + 'px)'; });
      el.net.style.opacity = String(na); el.arcs.style.opacity = String(na); el.lan.style.opacity = String(na);
      el.net.style.visibility = na < .02 ? 'hidden' : 'visible';
    }
    function resize() {
      var r = el.stage.getBoundingClientRect(); if (!r.width) return;
      S.W = r.width; S.H = r.height; painter.size(S.W, S.H); painter.C = colors(); layout(); paintGraph(); S.dirty = true;
    }
    var ro = window.ResizeObserver ? new ResizeObserver(resize) : null;
    if (ro) ro.observe(el.stage);
    var mo = window.MutationObserver ? new MutationObserver(function () { painter.C = colors(); S.dirty = true; }) : null;
    if (mo) mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

    function setData(d) {
      var old = S.model && S.model.order.join('|');
      S.data = d; S.model = buildModel(d);
      if (!S.model.nodes[S.start]) S.start = 'internet';
      if (old !== S.model.order.join('|')) { buildNodes(); }
      buildPins(); layout(); paintAll(); S.dirty = true;
    }
    S.model = buildModel(data); buildNodes(); buildPins();
    if (!buildMask()) el.stage.appendChild(h('div', { class: 'km-tr' }, chip('Weltkarte nicht geladen', 'warn', 'alert')));
    resize(); paintAll();
    requestAnimationFrame(frame);
    var qs = (location.hash.match(/karte:(\w+)(?::(\w+))?/) || []);   // Sprungadresse für Prüfbilder: #karte:heimnetz oder #karte:heimnetz:laptop
    if (qs[1] === 'heimnetz') { S.view = 'net'; S.u = 1; if (qs[2] && S.model.nodes[qs[2]]) S.start = qs[2]; Array.prototype.forEach.call(el.seg.querySelectorAll('.seg-b'), function (b) { var on = b.dataset.v === 'net'; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); }); paintAll(); }
    return {
      update: function (d) {   // nur neu zeichnen, wenn sich etwas geändert hat (das Alter der Prüfung zählt nicht)
        if (!S.alive) return;
        var sg = JSON.stringify(d, function (k, v) { return (k === 'alter_s' || k === 'laeuft') ? undefined : v; });
        if (sg === S.sig) return;
        S.sig = sg; setData(d);
      },
      destroy: function () { S.alive = false; if (ro) ro.disconnect(); if (mo) mo.disconnect(); }
    };
  }

  window.Karte = { mini: mini, mount: mount };
})();
