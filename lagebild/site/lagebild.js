/* Lagebild – Oberfläche. Liest nur /api/view; Rückmeldungen gehen per POST /api/feedback.
   Alle Texte werden per textContent gesetzt (nie als HTML), auch die vom LLM. Karten sind verschiebbar (Anordnen-Modus),
   die Anordnung gilt für alle Geräte (liegt im Kern) und ist lokal zwischengespeichert. */
(function () {
  'use strict';

  /* ── Icons (Strichsymbole, 24er Raster) ──────────────────── */
  var ICONS = {
    shield: ['p:M12 3l7 3v5c0 5-3.2 8.4-7 10-3.8-1.6-7-5-7-10V6l7-3z'],
    shieldok: ['p:M12 3l7 3v5c0 5-3.2 8.4-7 10-3.8-1.6-7-5-7-10V6l7-3z', 'p:M9 12l2 2 4-4'],
    alert: ['p:M12 3.5l9.5 16.5H2.5L12 3.5z', 'p:M12 10v4', 'p:M12 17.2v.01'],
    info: ['c:12,12,9', 'p:M12 11v5', 'p:M12 7.8v.01'],
    xcircle: ['c:12,12,9', 'p:M9 9l6 6M15 9l-6 6'],
    check: ['p:M5 12.5l4.5 4.5L19 7.5'],
    pin: ['p:M12 17v5', 'p:M8 3h8l-1 7 3 3H6l3-3-1-7z'],
    arrow: ['p:M5 12h14', 'p:M13 6l6 6-6 6'],
    sun: ['c:12,12,4', 'p:M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4'],
    moon: ['p:M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z'],
    auto: ['c:12,12,9', 'p:M12 3a9 9 0 0 0 0 18z'],
    sunrise: ['p:M7 17a5 5 0 0 1 10 0M3 17h18M12 6v2.5M5.6 10.6l1.7 1.7M18.4 10.6l-1.7 1.7M7 21h10'],
    grid: ['p:M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z'],
    x: ['p:M6 6l12 12M18 6L6 18'],
    refresh: ['p:M20 11a8 8 0 1 0-2.3 5.7', 'p:M20 5v6h-6'],
    pencil: ['p:M12 20h9', 'p:M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z'],
    grip: ['c:9,6,1.2', 'c:15,6,1.2', 'c:9,12,1.2', 'c:15,12,1.2', 'c:9,18,1.2', 'c:15,18,1.2'],
    up: ['p:M6 15l6-6 6 6'], down: ['p:M6 9l6 6 6-6'],
    eye: ['p:M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z', 'c:12,12,3'],
    eyeoff: ['p:M3 3l18 18', 'p:M10.6 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.1', 'p:M6.5 6.6C3.7 8.4 2 12 2 12s3.6 7 10 7a9.8 9.8 0 0 0 4.2-.9', 'p:M9.9 9.9a3 3 0 0 0 4.2 4.2'],
    clock: ['c:12,12,9', 'p:M12 7v5l3 2'],
    list: ['p:M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01'],
    gauge: ['p:M12 14l4-4', 'p:M3.3 18a10 10 0 1 1 17.4 0'],
    radar: ['c:12,12,9', 'c:12,12,5', 'c:12,12,1', 'p:M12 12l6.5-6.5'],
    activity: ['p:M22 12h-4l-3 9L9 3l-3 9H2'],
    sparkles: ['p:M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z', 'p:M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16z'],
    plug: ['p:M12 22v-5M9 8V2M15 8V2', 'p:M18 8v5a6 6 0 0 1-12 0V8h12z'],
    server: ['r:3,4,18,7,2', 'r:3,13,18,7,2', 'p:M7 7.5h.01M7 16.5h.01'],
    cpu: ['r:6,6,12,12,2', 'r:9.5,9.5,5,5,1', 'p:M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3'],
    chip: ['p:M13 2L4 14h7l-1 8 9-12h-7l1-8z'],
    box: ['p:M21 8l-9-5-9 5v8l9 5 9-5V8z', 'p:M3 8l9 5 9-5M12 13v8'],
    globe: ['c:12,12,9', 'p:M3 12h18', 'p:M12 3c2.8 3 2.8 15 0 18M12 3c-2.8 3-2.8 15 0 18'],
    lage: ['c:12,12,9', 'p:M3.5 12.5h3.2l2-4.5 3.2 8 2.3-6 1.6 2.5h4.7'],   // Kopf-Vollansicht: Weltkreis mit Puls (anders als der Globus der Angriffskarte)
    wifi: ['p:M2 9a15 15 0 0 1 20 0M5.5 12.5a10 10 0 0 1 13 0M9 16a5 5 0 0 1 6 0M12 19.5h.01'],
    mail: ['r:3,5,18,14,2', 'p:M3 7l9 6 9-6'],
    router: ['r:3,13,18,7,2', 'p:M7 16.5h.01M11 16.5h.01', 'p:M12 13V9', 'p:M8.5 9.5a5 5 0 0 1 7 0'],
    phone: ['r:7,2,10,20,2.5', 'p:M11.4 18h1.2'],
    tablet: ['r:5,2,14,20,2.5', 'p:M11.4 18h1.2'],
    watch: ['r:7,6,10,12,3', 'p:M9 6l.6-3h4.8l.6 3M9 18l.6 3h4.8l.6-3'],
    laptop: ['r:4,5,16,11,2', 'p:M2 20h20'],
    tv: ['r:2,5,20,13,2.5', 'p:M8 21h8'],
    gamepad: ['r:2,7,20,11,5', 'p:M7 10.5v4M5 12.5h4M15.5 11.5h.01M18 13.5h.01'],
    printer: ['p:M7 9V3h10v6', 'p:M7 17H5a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-2', 'r:7,14,10,7,1'],
    home: ['p:M3 11l9-8 9 8', 'p:M5 9.5V21h5v-6h4v6h5V9.5'],
    dot: ['c:12,12,3.5'],
    radarlogo: ['c:12,12,8.5', 'c:12,12,4.5', 'c:12,12,1', 'p:M12 12l6-6'],
    chevr: ['p:M9 6l6 6-6 6'],
    search: ['c:11,11,7', 'p:M20 20l-3.5-3.5'],
    book: ['p:M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2V5z', 'p:M4 19a2 2 0 0 1 2-2h13'],
    chat: ['p:M21 12a8 8 0 0 1-11.5 7.2L4 20l1-4.5A8 8 0 1 1 21 12z'],
    send: ['p:M22 2L11 13', 'p:M22 2l-7 20-4-9-9-4 20-7z']
  };
  var NS = 'http://www.w3.org/2000/svg';
  function icon(name, cls) {
    var s = document.createElementNS(NS, 'svg');
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('class', 'ic' + (cls ? ' ' + cls : '')); s.setAttribute('aria-hidden', 'true');
    (ICONS[name] || ICONS.dot).forEach(function (spec) {
      var kind = spec.slice(0, 1), v = spec.slice(2), e, p = v.split(',');
      if (kind === 'c') { e = document.createElementNS(NS, 'circle'); e.setAttribute('cx', p[0]); e.setAttribute('cy', p[1]); e.setAttribute('r', p[2]); }
      else if (kind === 'r') { e = document.createElementNS(NS, 'rect'); e.setAttribute('x', p[0]); e.setAttribute('y', p[1]); e.setAttribute('width', p[2]); e.setAttribute('height', p[3]); e.setAttribute('rx', p[4]); }
      else { e = document.createElementNS(NS, 'path'); e.setAttribute('d', v); }
      s.appendChild(e);
    });
    return s;
  }
  function sv(tag, attrs) { var e = document.createElementNS(NS, tag); Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); }); return e; }

  /* ── Hilfen ───────────────────────────────────────────────── */
  function h(tag, attrs) {
    var e = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v == null || v === false) return;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k.slice(0, 2) === 'on') e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? '' : v);
    });
    for (var i = 2; i < arguments.length; i++) add(e, arguments[i]);
    return e;
  }
  function add(e, k) {
    if (k == null || k === false) return;
    if (Array.isArray(k)) { k.forEach(function (x) { add(e, x); }); return; }
    e.append(k.nodeType ? k : document.createTextNode(String(k)));
  }
  function $(id) { return document.getElementById(id); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  var SEV = { ok: 'In Ordnung', hint: 'Hinweis', warn: 'Warnung', crit: 'Störung' };
  var LONG = { ok: 'in Ordnung', hint: 'Hinweise', warn: 'Warnungen', crit: 'Störungen' };
  function dur(sec) {
    if (sec == null) return '–';
    sec = Math.max(0, Math.round(sec));
    if (sec < 90) return sec + ' s';
    if (sec < 5400) return Math.round(sec / 60) + ' Min.';
    if (sec < 172800) return Math.round(sec / 3600) + ' Std.';
    return Math.round(sec / 86400) + ' Tg.';
  }
  function hhmm(ts) { return new Date(ts * 1000).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' }); }
  function ddmm(ts) { return new Date(ts * 1000).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' }); }
  function ago(ts) { return ts ? dur(Date.now() / 1000 - ts) : ''; }
  function num(v, d) {
    if (v == null) return '–';
    var r = d != null ? Number(v).toFixed(d) : (Math.abs(v) >= 100 ? String(Math.round(v)) : String(Math.round(v * 10) / 10));
    return r.replace('.', ',');
  }
  function shortModel(m) { return m ? m.replace(/^.*\//, '').replace(/-NVFP4$/, '') : 'unbekannt'; }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }
  function dot(sev, pulse) { return h('span', { class: 'dot ' + (sev || 'ok') + (pulse ? ' pulse' : '') }); }
  function chip(text, cls, ic) { return h('span', { class: 'chip ' + (cls || '') }, ic ? icon(ic) : null, text); }
  function isq(name, hue, small) { var e = h('span', { class: 'isq' + (small ? ' sm' : '') }, icon(name)); e.style.setProperty('--h', String(hue)); return e; }
  function sevChip(stufe, n) {
    if (stufe === 'ok') return { text: 'In Ordnung', cls: 'ok' };
    if (stufe === 'hint') return { text: plural(n || 1, 'Hinweis', 'Hinweise'), cls: 'hint' };
    if (stufe === 'warn') return { text: plural(n || 1, 'Warnung', 'Warnungen'), cls: 'warn' };
    return { text: n > 1 ? plural(n, 'Störung', 'Störungen') : 'Störung', cls: 'crit' };
  }

  /* ── Diagramme ────────────────────────────────────────────── */
  var gid = 0;
  function areaChart(series, o) {
    o = o || {};
    if (!series || !series.length) return null;
    if (series.length === 1) series = [series[0], series[0]];
    var W = 300, H = o.h || 86, all = series.concat(o.series2 || []);
    var lo = Math.min.apply(null, all), min = lo, max = Math.max.apply(null, all);
    if (o.zero) min = Math.min(0, min);
    if (max === min) { max = min + 1; }
    var pad = (max - min) * 0.14;
    if (!o.zero) { min -= pad; if (lo >= 0) min = Math.max(0, min); }
    max += pad;
    function pts(s) { return s.map(function (v, i) { return [i / (s.length - 1) * W, H - 5 - (v - min) / (max - min) * (H - 14)]; }); }
    function line(p) { return p.map(function (q, i) { return (i ? 'L' : 'M') + q[0].toFixed(1) + ' ' + q[1].toFixed(1); }).join(''); }
    var p1 = pts(series), id = 'g' + (++gid);
    var svg = sv('svg', { viewBox: '0 0 ' + W + ' ' + H, preserveAspectRatio: 'none', 'aria-hidden': 'true' });
    var defs = sv('defs'), lg = sv('linearGradient', { id: id, x1: '0', y1: '0', x2: '0', y2: '1' });
    lg.appendChild(sv('stop', { offset: '0', 'stop-color': 'currentColor', 'stop-opacity': '0.32' }));
    lg.appendChild(sv('stop', { offset: '1', 'stop-color': 'currentColor', 'stop-opacity': '0' }));
    defs.appendChild(lg); svg.appendChild(defs);
    [0.25, 0.5, 0.75].forEach(function (f) { svg.appendChild(sv('line', { class: 'grid', x1: '0', x2: String(W), y1: String(H * f), y2: String(H * f) })); });
    svg.appendChild(sv('path', { d: line(p1) + 'L' + W + ' ' + H + 'L0 ' + H + 'Z', fill: 'url(#' + id + ')' }));
    svg.appendChild(sv('path', { class: 'line', d: line(p1) }));
    if (o.series2 && o.series2.length > 1) svg.appendChild(sv('path', { class: 'line l2', d: line(pts(o.series2)) }));
    var wrap = h('div', { class: 'chart ' + (o.cls || '') }, svg);
    var last = p1[p1.length - 1], dotEl = h('span', { class: 'chart-dot' });
    dotEl.style.left = '100%'; dotEl.style.top = (last[1] / H * 100).toFixed(1) + '%';
    wrap.appendChild(dotEl);
    return wrap;
  }
  function donut(c, total) {
    var R = 54, C = 2 * Math.PI * R, svg = sv('svg', { viewBox: '0 0 140 140', 'aria-hidden': 'true' });
    svg.appendChild(sv('circle', { class: 'seg-bg', cx: '70', cy: '70', r: String(R) }));
    var parts = ['ok', 'hint', 'warn', 'crit'].filter(function (k) { return c[k] > 0; }), off = 0;
    parts.forEach(function (k) {
      var len = c[k] / total * C, gap = parts.length > 1 ? 4 : 0, dash = Math.max(len - gap, 2.5);
      svg.appendChild(sv('circle', { class: 'seg seg-' + k, cx: '70', cy: '70', r: String(R), 'stroke-dasharray': dash.toFixed(1) + ' ' + (C - dash).toFixed(1), 'stroke-dashoffset': String(-off) }));
      off += len;
    });
    return svg;
  }

  /* ── Zustand und Netz ─────────────────────────────────────── */
  var state = { view: null, err: null, fails: 0, failSince: null, open: new Set(), sec: {}, sel: {}, tab: 'hints', sig: {} };
  /* Abruf des Kerns: Ein einzelner verlorener Abruf (WLAN-Aussetzer, Namensauflösung, ein träger Rechner) ist noch keine Störung. Das Banner
     „Verbindung unterbrochen“ erscheint erst nach FAILS_BANNER Fehlschlägen hintereinander; bis dahin wird nach RETRY_MS neu versucht.
     Ein Abruf ohne Antwort nach FETCH_TIMEOUT_MS zählt als Fehlschlag (sonst bliebe ein hängender Abruf für immer unbemerkt). */
  var FAILS_BANNER = 3, POLL_MS = 10000, RETRY_MS = 4000, FETCH_TIMEOUT_MS = 15000;
  function down() { return state.fails >= FAILS_BANNER; }
  function failWhy(e) {   // Grund in einem Satz, soweit der Browser ihn verrät
    if (e && e.name === 'AbortError') return 'er antwortet nicht innerhalb von ' + (FETCH_TIMEOUT_MS / 1000) + ' Sekunden';
    if (e && e.http) return 'er antwortet mit Fehler ' + e.http;
    return 'die Verbindung oder die Namensauflösung schlägt fehl';
  }
  function api(path, opts) { return fetch(path, opts).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }); }
  function send(kind, body) {
    return api('api/feedback', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Lagebild': '1' }, body: JSON.stringify(Object.assign({ kind: kind }, body || {})) });
  }
  function post(kind, body) {
    return send(kind, body).then(function (r) { if (!r.ok) toast('Nicht möglich: ' + (r.error || 'unbekannt')); return load(); })
      .catch(function () { toast('Aktion fehlgeschlagen'); });
  }
  var toastT;
  function toast(msg) { var t = $('toast'); t.textContent = msg; t.hidden = false; clearTimeout(toastT); toastT = setTimeout(function () { t.hidden = true; }, 3400); }
  function mount(id, sig, build) {   // nur neu zeichnen, wenn sich etwas ändert (und einmal pro Minute wegen "vor x Min.")
    var el = $(id), s = JSON.stringify(sig) + '|' + Math.floor(Date.now() / 60000);
    if (state.sig[id] === s) return;
    state.sig[id] = s;
    var kids = build();
    el.replaceChildren.apply(el, kids ? [].concat(kids).filter(Boolean) : []);
  }

  /* ── Banner, Kopfzeile, Begrüßung ─────────────────────────── */
  function renderBanner(v) {
    var items = [];
    if (down()) items.push(['bad', 'alert', 'Verbindung zum Lagebild unterbrochen',
      'Seit ' + hhmm(state.failSince / 1000) + ' (' + dur((Date.now() - state.failSince) / 1000) + ') ist der Kern nicht erreichbar: ' + failWhy(state.err) + '. Letzte Daten von ' + (v ? hhmm(v.ts) : '–') +
      '. Die Anzeige erneuert sich von selbst, sobald der Kern wieder antwortet.']);
    else if (v && Date.now() / 1000 - v.ts > 120) items.push(['bad', 'alert', 'Der Kern liefert keine neuen Daten', 'Stand ' + hhmm(v.ts) + '.']);
    if (v && v.judge.stale) items.push(['warn', 'alert', 'KI-Bewertung veraltet', 'Die Anzeige beruht auf den festen Regeln' + (v.judge.age_s != null ? ' (letztes Urteil vor ' + dur(v.judge.age_s) + ')' : '') + (v.judge.error ? '. Grund: ' + v.judge.error : '') + '.']);
    if (v && v.judge.contradiction) items.push(['warn', 'info', 'KI-Text verworfen', 'Das Modell hätte mehr Ruhe gemeldet, als die Regeln erlauben. Es gilt die Einschätzung aus den Regeln.']);
    mount('banner', items, function () {
      return items.map(function (b) { return h('div', { class: 'banner ' + (b[0] === 'bad' ? 'bad' : '') }, icon(b[1]), h('div', null, h('b', { text: b[2] + '. ' }), b[3])); });
    });
  }
  function renderChip(v) {
    var c = $('judge-chip'), lng, sht, cls = 'ok';
    if (!v) { lng = sht = 'lädt …'; }
    else if (v.judge.ok) { lng = 'KI aktiv · Urteil vor ' + dur(v.judge.age_s) + ' · ' + shortModel(v.judge.model); sht = 'KI · ' + dur(v.judge.age_s); }
    else if (v.judge.age_s != null) { lng = 'KI-Bewertung veraltet · ' + dur(v.judge.age_s); sht = 'KI veraltet'; cls = 'warn'; }
    else { lng = 'noch keine KI-Bewertung'; sht = 'KI: –'; cls = 'hint'; }
    c.replaceChildren(dot(cls, cls === 'ok'), h('span', { class: 'long', text: lng }), h('span', { class: 'short', text: sht }));
  }
  /* Standort-Einstellungen aus der Konfiguration (view.ui): Titel, Anrede, Wort für das Netz, ausgeblendete Karten */
  function siteUi() { return (state.view && state.view.ui) || {}; }
  function nw() { return siteUi().netzwort || 'Heimnetz'; }
  function perDevice() { return !!siteUi().anordnung_pro_geraet; }   // Team-Standort: Anordnung der Kacheln liegt nur im Browser, nicht im Kern
  function renderGreeting(v) {
    var d = new Date(), hr = d.getHours();
    var g = hr < 5 ? 'Gute Nacht' : hr < 11 ? 'Guten Morgen' : hr < 17 ? 'Guten Tag' : hr < 22 ? 'Guten Abend' : 'Gute Nacht';
    var ui = (v && v.ui) || {};   // Anrede aus der Konfiguration: Büro = „Team“ (mehrere Personen), Heimnetz = der Betreiber
    $('greet').textContent = g + ', ' + (ui.anrede || ui.betreiber || '');
    $('greet-sub').textContent = d.toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' }) + (v ? ' · ' + v.total + ' Prüfungen in Echtzeit' : '');
    $('clock').textContent = d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  }

  /* ── Lage (Hero) ──────────────────────────────────────────── */
  /* „KI schlägt vor“ sitzt im freien Platz rechts im Hero: die drei dringendsten Vorschläge, der Rest aufklappbar */
  function suggestPanel(v) {
    var n = v.suggestions.length, top = v.suggestions.slice(0, 3), rest = v.suggestions.slice(3), more = rest.length + v.candidates.length;
    var out = [h('div', { class: 'hsg-h' }, isq('sparkles', 285, true), h('div', { class: 'w-title', text: 'KI schlägt vor' }),
      chip(n ? plural(n, 'Vorschlag', 'Vorschläge') : 'nichts Neues', n ? 'ki' : ''))];
    if (top.length) top.forEach(function (s) { out.push(sgRow(s, true)); });
    else out.push(h('p', { class: 'hsg-empty', text: 'Die KI sieht gerade keinen offenen Dienst im ' + nw() + ', dessen Ausfall noch niemand prüft.' }));
    if (more) {
      var d = h('details', { class: 'more' }, h('summary', { text: 'Weitere Kandidaten (' + more + ')' }),
        h('div', null, rest.map(function (s) { return sgRow(s, true); }).concat(v.candidates.map(function (s) { return sgRow(s, false); }))));
      if (state.sec.cand) d.open = true;
      d.addEventListener('toggle', function () { state.sec.cand = d.open; });
      out.push(d);
    }
    return h('div', { class: 'hero-sg' }, out);
  }
  function renderHero(v) {
    var l = v.lage, c = v.counts, open = v.attention.length;
    mount('hero', [memOpen(v), v.bericht && v.bericht.busy, v.bericht && v.bericht.last ? v.bericht.last.id : 0, repSeen(), l, c, v.snoozed_count, v.ok_pct, open, v.judge.ok, v.judge.next_in_s == null ? null : Math.floor(v.judge.next_in_s / 60), v.devices.alive.length, v.suggestions, v.candidates, state.sec.cand], function () {
      var total = Math.max(1, c.ok + c.hint + c.warn + c.crit);
      var kp = function (label, val, cls) { return h('div', { class: 'kpi ' + (cls || '') }, h('small', { text: label }), h('b', { text: String(val) })); };
      return h('div', { class: 'hero ' + l.stufe },
        h('div', { class: 'hero-left' },
          h('div', { class: 'donut' }, donut(c, total), h('div', { class: 'donut-c' }, h('b', null, String(v.ok_pct), h('small', { text: '%' })), h('span', { text: 'in Ordnung' }))),
          h('div', { class: 'legend-v', 'aria-label': 'Verteilung der Prüfungen' }, ['ok', 'hint', 'warn', 'crit'].map(function (k) {
            return h('div', { class: 'lg-r' + (c[k] ? '' : ' zero') }, dot(k), h('b', { text: String(c[k]) }), h('span', { text: LONG[k] }));
          }).concat(v.snoozed_count ? [h('div', { class: 'lg-r zero' }, h('span', { class: 'dot' }), h('b', { text: String(v.snoozed_count) }), h('span', { text: 'zurückgestellt' }))] : []))),
        h('div', { class: 'hero-mid' }, h('div', { class: 'hero-main' },
          h('div', { class: 'hero-top' }, chip(SEV[l.stufe], l.stufe === 'ok' ? 'ok' : l.stufe, l.stufe === 'ok' ? 'shieldok' : l.stufe === 'crit' ? 'xcircle' : l.stufe === 'warn' ? 'alert' : 'info'),
            chip(l.source === 'ki' ? 'Einschätzung: KI' : 'Einschätzung: Regeln', l.source === 'ki' ? 'ki' : '', l.source === 'ki' ? 'sparkles' : 'shield')),
          h('h2', { text: l.titel }),
          h('p', { class: 'lead', text: l.text }),
          h('div', { class: 'kpis' },
            kp('Prüfungen', v.total), kp('Offene Punkte', open, open ? (v.attention[0].stufe) : ''),
            (v.ui && (v.ui.karten_aus || []).indexOf('net') >= 0) ? null : kp('Geräte im Netz', v.devices.alive.length),
            kp('Nächste Bewertung', v.judge.next_in_s == null ? '–' : (v.judge.next_in_s < 90 ? v.judge.next_in_s + ' s' : Math.round(v.judge.next_in_s / 60) + ' Min.')),
            v.guard_takt ? kp('Nächste Sicherheitsprüfung', secNext(v.guard_takt)) : null),
          h('div', { class: 'hero-act' },
            h('button', { class: 'btn', type: 'button', onclick: function () { post('judge_now').then(function () { toast('Neubewertung angefordert, dauert etwa 15 Sekunden'); }); } }, icon('refresh'), 'Neu bewerten'),
            h('button', { class: 'btn', type: 'button', onclick: openProtocol }, icon('list'), 'Entscheidungsprotokoll'),
            h('button', { class: 'btn', type: 'button', title: 'Tagesbericht der letzten 24 Stunden', onclick: function () { openBericht(); } }, icon('clock'), 'Tagesbericht',
              v.bericht && v.bericht.busy ? h('span', { class: 'btn-badge' }, '…') : (v.bericht && v.bericht.last && v.bericht.last.id !== repSeen() ? h('span', { class: 'btn-badge' }, 'neu') : null)),
            (v.ui && v.ui.sicherheit === false) ? null : h('button', { class: 'btn', type: 'button', disabled: v.guard_takt && v.guard_takt.laeuft ? true : null, title: secRunTip(v.guard_takt), onclick: runSecurityCheck },
              icon('refresh'), v.guard_takt && v.guard_takt.laeuft ? 'Sicherheit prüft …' : 'Sicherheit neu prüfen'),
            (v.ui && v.ui.sicherheit === false) ? null : h('button', { class: 'btn', type: 'button', title: 'Sicherheitslücken in Software und Geräten im ' + nw(), onclick: openSicherheit }, icon('shield'), 'Sicherheit', secBadge(v)),
            h('button', { class: 'btn', type: 'button', title: 'Notizen, gelernte Regeln und Vorschläge', onclick: openMemory }, icon('book'), 'Gedächtnis',
              memOpen(v) ? h('span', { class: 'btn-badge' }, String(memOpen(v))) : null))),
          window.Kopf ? window.Kopf.node : null),   // Welt | Meine Geräte (kopf.js): derselbe Knoten bleibt über jeden Neuaufbau erhalten, Animation und Wahl laufen weiter
        suggestPanel(v));
    });
  }

  /* ── Kartenrahmen, Anordnung ──────────────────────────────── */
  var COLS = ['main', 'mid', 'side', 'extra', 'extra2'];
  var HUE = { nas: 214, spark: 165, jetson: 140, vm: 268, laptop: 32 };
  var STATIC = {
    attention: { title: 'Aufmerksamkeit', icon: 'alert', hue: 38, col: 'main', render: wAttention },
    more: { title: 'Weitere Meldungen', icon: 'list', hue: 222, col: 'main', render: wMore },
    changes: { title: 'Änderungen', icon: 'clock', hue: 228, col: 'main', render: wChanges, collapsible: true },
    ops: { title: 'Betrieb', icon: 'server', hue: 160, col: 'mid', render: wOps, open: function () { openOps('all'); } },
    net: { title: 'Heimnetz', icon: 'radar', hue: 190, col: 'side', render: wNet, open: function () { openNet(); } },
    karte: { title: 'Angriffsfläche', icon: 'shield', hue: 8, col: 'extra', render: wKarte, open: function () { openKarte(); } },
    internet: { title: 'Internet', icon: 'gauge', hue: 205, col: 'extra2', render: wInternet },
    ki: { title: 'KI-Betrieb', icon: 'activity', hue: 255, col: 'extra', render: wKi, open: function () { openProtocol(); } },
    watch: { title: 'Beobachtet', icon: 'eye', hue: 160, col: 'extra2', render: wWatch, collapsible: true }
  };
  var WIDGETS = {};
  var LKEY = 'layout_lagebild_v1';
  var EDIT = false, sortables = [];
  var narrow = window.matchMedia('(max-width: 1040px)');
  function readLocal() { try { var j = JSON.parse(localStorage.getItem(LKEY) || 'null'); return j && j.v === 1 ? j : null; } catch (e) { return null; } }
  function writeLocal(l) { try { if (l) localStorage.setItem(LKEY, JSON.stringify(l)); else localStorage.removeItem(LKEY); } catch (e) { /* gesperrt */ } }
  var LAYOUT = readLocal();   // bis der Kern antwortet; danach gilt die Anordnung aus dem Kern

  function defaultOrder() {
    var ids = Object.keys(WIDGETS), hosts = ids.filter(function (i) { return i.indexOf('host:') === 0; });
    return ['attention', 'more', 'changes', 'ops'].concat(hosts, ['net', 'karte', 'internet', 'ki', 'watch']).filter(function (i) { return WIDGETS[i]; });
  }
  function defaultFlat() {
    var ids = Object.keys(WIDGETS), hosts = ids.filter(function (i) { return i.indexOf('host:') === 0; });
    return ['attention', 'ops'].concat(hosts, ['net', 'karte', 'internet', 'ki', 'more', 'changes', 'watch']).filter(function (i) { return WIDGETS[i]; });
  }
  function targetCols() {
    var out = { main: [], mid: [], side: [], extra: [], extra2: [] }, seen = {};
    if (LAYOUT && LAYOUT.cols) {   // Anordnung aus der Zeit mit weniger Spalten: die kleinen Karten füllen die vierte und die fünfte Spalte (gespeichert wird erst beim nächsten Verschieben)
      [['extra', ['karte']], ['extra2', ['internet', 'watch']]].forEach(function (f) {
        if (LAYOUT.cols[f[0]] === undefined) f[1].forEach(function (id) { if (WIDGETS[id] && !seen[id]) { out[f[0]].push(id); seen[id] = 1; } });
      });
    }
    if (LAYOUT && LAYOUT.cols) COLS.forEach(function (c) { (LAYOUT.cols[c] || []).forEach(function (id) { if (WIDGETS[id] && !seen[id]) { out[c].push(id); seen[id] = 1; } }); });
    defaultOrder().forEach(function (id) { if (!seen[id]) { out[WIDGETS[id].def.col].push(id); seen[id] = 1; } });
    return out;
  }
  function placeAll() {
    var t = targetCols();
    COLS.forEach(function (c) {
      var el = document.querySelector('.col[data-col="' + c + '"]');
      var cur = Array.prototype.map.call(el.children, function (e) { return e.dataset.w; });
      if (cur.join('|') !== t[c].join('|')) t[c].forEach(function (id) { el.appendChild(WIDGETS[id].el); });
    });
    var hidden = (LAYOUT && LAYOUT.hidden) || [], collapsed = (LAYOUT && LAYOUT.collapsed) || [];
    Object.keys(WIDGETS).forEach(function (id) { WIDGETS[id].el.classList.toggle('is-hidden', hidden.indexOf(id) >= 0); applyCollapsed(id, collapsed.indexOf(id) >= 0); updateEye(id); });
    applyOrder();
  }
  function applyCollapsed(id, on) {   // nur Karten mit Klapp-Knopf; zugeklappt bleibt die Kopfzeile (mit Zähler) sichtbar
    var w = WIDGETS[id];
    if (!w || !w.def.collapsible) return;
    w.el.classList.toggle('is-collapsed', on);
    w.headEl.setAttribute('aria-expanded', on ? 'false' : 'true');
  }
  function toggleCollapsed(id) {
    applyCollapsed(id, !WIDGETS[id].el.classList.contains('is-collapsed'));
    saveLayout();
  }
  function applyOrder() {   // schmale Ansicht (eine Spalte): eigene Reihenfolge über CSS-order
    var flat = ((LAYOUT && LAYOUT.flat) || []).filter(function (i) { return WIDGETS[i]; });
    var full = flat.concat(defaultFlat().filter(function (i) { return flat.indexOf(i) < 0; }));
    Object.keys(WIDGETS).forEach(function (id) {
      var el = WIDGETS[id].el;
      if (narrow.matches) el.style.order = String(full.indexOf(id) + 1); else el.style.removeProperty('order');
    });
  }
  function currentLayout() {
    var cols = {};
    COLS.forEach(function (c) { cols[c] = $$('.col[data-col="' + c + '"] > .widget').map(function (e) { return e.dataset.w; }); });
    return { v: 1, cols: cols, hidden: Object.keys(WIDGETS).filter(function (id) { return WIDGETS[id].el.classList.contains('is-hidden'); }),
      collapsed: Object.keys(WIDGETS).filter(function (id) { return WIDGETS[id].el.classList.contains('is-collapsed'); }), flat: (LAYOUT && LAYOUT.flat) || null };
  }
  var saveT;
  function saveLayout() {
    LAYOUT = currentLayout(); writeLocal(LAYOUT);
    if (perDevice()) return;   // Team-Standort: jede Person ordnet für sich, nichts geht an den Kern
    clearTimeout(saveT); saveT = setTimeout(function () { send('layout_save', { layout: LAYOUT }).catch(function () { toast('Anordnung nur auf diesem Gerät gespeichert'); }); }, 350);
  }
  function updateEye(id) { var b = WIDGETS[id] && WIDGETS[id].el.querySelector('.ed-eye'); if (b) b.replaceChildren(icon(WIDGETS[id].el.classList.contains('is-hidden') ? 'eye' : 'eyeoff', 'sm'), WIDGETS[id].el.classList.contains('is-hidden') ? 'Einblenden' : 'Ausblenden'); }
  function moveFlat(id, dir) {
    var flat = ((LAYOUT && LAYOUT.flat) || []).filter(function (i) { return WIDGETS[i]; });
    defaultFlat().forEach(function (i) { if (flat.indexOf(i) < 0) flat.push(i); });
    var i = flat.indexOf(id), j = i + dir;
    if (i < 0 || j < 0 || j >= flat.length) return;
    var t = flat[i]; flat[i] = flat[j]; flat[j] = t;
    LAYOUT = Object.assign(currentLayout(), { flat: flat }); writeLocal(LAYOUT); applyOrder();
    if (perDevice()) return;
    clearTimeout(saveT); saveT = setTimeout(function () { send('layout_save', { layout: LAYOUT }); }, 350);
  }

  function ensureShell(id, def) {
    if (WIDGETS[id]) return WIDGETS[id];
    var chipEl = h('span'), bodyEl = h('div', { class: 'w-body' }), focusEl = h('div', { class: 'w-focus', hidden: true });
    var bar = h('div', { class: 'ed-bar' },
      h('span', { class: 'ed-grip' }, icon('grip', 'sm'), def.title),
      h('button', { class: 'ed-up', type: 'button', 'data-act': 'up', 'aria-label': def.title + ' nach oben' }, icon('up', 'sm')),
      h('button', { class: 'ed-down', type: 'button', 'data-act': 'down', 'aria-label': def.title + ' nach unten' }, icon('down', 'sm')),
      h('button', { class: 'ed-eye', type: 'button', 'data-act': 'eye' }));
    var headEl = h('div', { class: 'w-head' + (def.collapsible ? ' is-toggle' : '') }, isq(def.icon, def.hue), h('div', { class: 'w-title', text: def.title }), chipEl,
      def.collapsible ? h('span', { class: 'w-toggle', 'aria-hidden': 'true' }, icon('down')) : null);
    if (def.collapsible) {   // Klick oder Enter/Leertaste auf die Kopfzeile klappt die Karte auf und zu
      headEl.setAttribute('role', 'button'); headEl.setAttribute('tabindex', '0'); headEl.setAttribute('aria-expanded', 'true');
      headEl.setAttribute('title', 'Zu- oder aufklappen');
      headEl.addEventListener('click', function () { toggleCollapsed(id); });
      headEl.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleCollapsed(id); } });
    }
    if (def.open) {   // Karten mit Detailansicht: sichtbarer Knopf im Kopf, Klick auf freie Fläche der Karte öffnet ebenfalls
      headEl.appendChild(h('button', { class: 'w-open', type: 'button', 'aria-label': def.title + ': Details', onclick: function (e) { e.stopPropagation(); def.open(); } }, h('span', { class: 'w-open-t', text: 'Details' }), icon('chevr', 'sm')));
    }
    var el = h('section', { class: 'widget is-empty' + (def.open ? ' is-link' : ''), 'data-w': id, 'aria-label': def.title }, bar, headEl, focusEl, bodyEl);
    if (def.open) el.addEventListener('click', function (e) {
      if (EDIT || e.target.closest('button, a, select, summary, details, input, .bar')) return;
      def.open();
    });
    WIDGETS[id] = { id: id, def: def, el: el, headEl: headEl, chipEl: chipEl, bodyEl: bodyEl, focusEl: focusEl, sig: null };
    document.querySelector('.col[data-col="' + def.col + '"]').appendChild(el);
    return WIDGETS[id];
  }
  function renderWidget(w, v) {
    var r = w.def.render(v);
    if (!r) { w.el.classList.add('is-empty'); w.sig = null; return; }
    w.el.classList.remove('is-empty');
    var s = JSON.stringify(r.sig) + '|' + Math.floor(Date.now() / 60000);
    if (w.sig === s) return;
    w.sig = s;
    w.chipEl.replaceChildren(r.chip ? chip(r.chip.text, r.chip.cls, r.chip.icon) : '');
    var kids = [].concat(r.build()).filter(Boolean);
    w.bodyEl.replaceChildren.apply(w.bodyEl, kids);
  }
  function renderFocus(v) {
    Object.keys(WIDGETS).forEach(function (id) {
      var w = WIDGETS[id], g = v.focus && v.focus[id];
      w.el.classList.toggle('has-focus', !!g);
      w.focusEl.hidden = !g;
      if (g) w.focusEl.replaceChildren(icon('sparkles'), h('div', null, h('b', { text: 'KI-Fokus: ' }), g));
    });
  }

  /* Anordnen-Modus (Ziehen am Griff, Ausblenden; schmal: ▲▼) */
  function destroySortables() { sortables.forEach(function (s) { s.destroy(); }); sortables = []; }
  function makeSortables() {
    destroySortables();
    if (typeof Sortable === 'undefined' || narrow.matches) return;
    COLS.forEach(function (c) {
      sortables.push(Sortable.create(document.querySelector('.col[data-col="' + c + '"]'), {
        /* Karte überall anfassen (kein kleiner Griff): Touch = kurz gedrückt halten; touchStartThreshold 14 px, weil ein Finger beim Aufsetzen zittert
           (Standard 1 px: Safari scrollt dann, der Zug beginnt nie). Die Leiste ist zusätzlich ein 48-px-Griff; ihre Knöpfe bleiben klickbar. */
        group: 'cards', draggable: '.widget', filter: '.ed-bar button', preventOnFilter: false, animation: 160, forceFallback: true, fallbackOnBody: true, fallbackTolerance: 4,
        delay: 140, delayOnTouchOnly: true, touchStartThreshold: 14, emptyInsertThreshold: 40, scrollSensitivity: 90, scrollSpeed: 20,
        ghostClass: 'ed-ghost', chosenClass: 'ed-chosen', dragClass: 'ed-drag', onEnd: saveLayout
      }));
    });
  }
  function setEdit(on) {
    EDIT = on;
    document.body.classList.toggle('editing', on);
    $('edit').setAttribute('aria-pressed', String(on));
    $('ed-fixed').hidden = !on;
    if (on) makeSortables(); else destroySortables();
  }
  narrow.addEventListener && narrow.addEventListener('change', function () { applyOrder(); if (EDIT) makeSortables(); });
  document.addEventListener('click', function (e) {
    if (!EDIT) return;
    var b = e.target.closest('.ed-bar button');
    if (!b) return;
    e.preventDefault(); e.stopPropagation();
    var id = b.closest('.widget').dataset.w, act = b.dataset.act;
    if (act === 'eye') { WIDGETS[id].el.classList.toggle('is-hidden'); updateEye(id); saveLayout(); }
    else moveFlat(id, act === 'up' ? -1 : 1);
  });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && EDIT) setEdit(false); });

  /* ── Karten: Aufmerksamkeit ───────────────────────────────── */
  var SNOOZE = { crit: [['4', '4 Std.']], other: [['24', '24 Std.'], ['168', '7 Tage'], ['720', '30 Tage'], ['remind', 'Nur 1× pro Woche zeigen']] };
  /* Alarm-Puls: NUR eine NEUE, noch nicht gesehene Störung pulsiert (ruhiger Leuchtring im 2,8-s-Takt, kein Blinken, bei „Bewegung reduzieren“ aus).
     Bedingungen (alle): Stufe Störung, jüngste Störungs-Meldung der Karte höchstens 24 Std. alt, hier nicht angetippt, auf diesem Gerät erst < 30 Min. angezeigt.
     Danach bleibt die Karte ruhig rot (Dauerstörungen wie ein nicht lösbares Hostpaket animieren so nie wochenlang). Gespeichert je Gerät: localStorage "alarm_seen"
     { Kennung: { t: erste Anzeige, ack: angetippt } }, Kennung = Kartenschlüssel + Zeitpunkt der jüngsten Störungs-Meldung (eine neue Störung in der Karte pulsiert erneut). */
  var ALARM_MAX_AGE_S = 24 * 3600, ALARM_SHOW_S = 30 * 60, ALARM_PERIOD_S = 2.8, alarmMem = null;
  function alarmLoad() {
    if (alarmMem) return alarmMem;
    try { var j = JSON.parse(localStorage.getItem('alarm_seen') || 'null'); alarmMem = j && typeof j === 'object' && !Array.isArray(j) ? j : {}; } catch (e) { alarmMem = {}; }
    return alarmMem;
  }
  function alarmSave() {
    var m = alarmLoad(), cut = Date.now() / 1000 - 3 * 86400;
    Object.keys(m).forEach(function (k) { if (!m[k] || !(m[k].t > cut)) delete m[k]; });
    try { localStorage.setItem('alarm_seen', JSON.stringify(m)); } catch (e) { /* gesperrt: der Arbeitsspeicher genügt bis zum Neuladen */ }
  }
  function alarmSince(c) {   // Zeitpunkt der jüngsten Störungs-Meldung in der Karte, sonst Beginn der Karte
    var t = Number(c.first_seen) || 0;
    (c.facts || []).forEach(function (f) { if (f.final === 'crit' && Number(f.since) > t) t = Number(f.since); });
    return t;
  }
  function alarmId(c) { return c.key + '@' + Math.floor(alarmSince(c)); }
  function alarmActive(c) {
    if (c.stufe !== 'crit') return false;
    var now = Date.now() / 1000, since = alarmSince(c);
    if (!since || now - since > ALARM_MAX_AGE_S) return false;
    var m = alarmLoad(), id = alarmId(c), e = m[id];
    if (e && e.ack) return false;
    if (!e) { m[id] = { t: now }; alarmSave(); return true; }
    return now - e.t < ALARM_SHOW_S;
  }
  function alarmAck(c) {
    var m = alarmLoad(), id = alarmId(c);
    if (m[id] && m[id].ack) return;
    m[id] = { t: (m[id] && m[id].t) || Date.now() / 1000, ack: true };
    alarmSave();
  }
  function aCard(c, snoozedView) {
    var open = state.open.has(c.key), sev = c.stufe, pr = Math.ceil((c.prioritaet || 5) / 2), alarm = !snoozedView && alarmActive(c);
    var chips = [chip(c.source === 'ki' ? 'KI' : 'Regeln', c.source === 'ki' ? 'ki' : '', c.source === 'ki' ? 'sparkles' : 'shield')];
    if (alarm) chips.unshift(h('span', { class: 'chip crit', title: 'Neue Störung: die Karte pulsiert, bis Sie sie antippen oder 30 Minuten vergangen sind' }, 'Neu'));
    if (c.raised && c.raised.length) chips.push(h('span', { class: 'chip warn', title: 'Das Modell hat höher eingestuft als die Regeln' }, icon('up'), 'angehoben'));
    if (c.pinned) chips.push(chip('Wichtig', 'hint', 'pin'));
    chips.push(h('span', { class: 'chip', text: 'seit ' + dur(Date.now() / 1000 - c.first_seen) }));
    (c.hosts || []).slice(0, 2).forEach(function (x) { chips.push(h('span', { class: 'chip', text: x })); });
    if (c.source === 'ki') chips.push(h('span', { class: 'chip', title: 'Priorität ' + c.prioritaet + ' von 10' }, 'Priorität', h('span', { class: 'prio' }, [1, 2, 3, 4, 5].map(function (i) { return h('i', { class: i <= pr ? 'on' : '' }); }))));
    var foot = [h('span', { class: 'meta', text: plural(c.facts.length, 'Meldung', 'Meldungen') + (snoozedView ? ' · zurückgestellt bis ' + hhmm(c.snoozed_until) : '') })];
    if (snoozedView) foot.push(h('button', { class: 'btn sm', type: 'button', onclick: function () { post('unsnooze', { fact_ids: c.fact_ids }); } }, 'Zurückholen'));
    else {
      foot.push(h('button', { class: 'btn sm' + (c.pinned ? ' on' : ''), type: 'button', onclick: function () { post(c.pinned ? 'unpin' : 'pin', { fact_ids: c.fact_ids }); } }, icon('pin'), c.pinned ? 'Wichtig ✓' : 'Wichtig'));
      var opts = sev === 'crit' ? SNOOZE.crit : SNOOZE.other;
      foot.push(h('select', { class: 'btn sm', 'aria-label': 'Zurückstellen', onchange: function (e) {
        var val = e.target.value;
        if (val === 'remind') post('remind_set', { fact_ids: c.fact_ids }).then(function () { toast('Ab jetzt nur noch einmal pro Woche für einen Tag. Unter „Gedächtnis“ lässt sich das wieder ändern.'); });
        else if (Number(val)) post('snooze', { fact_ids: c.fact_ids, hours: Number(val) });
      } },
        h('option', { value: '', text: 'Zurückstellen …' }), opts.map(function (o) { return h('option', { value: o[0], text: o[1] }); })));
      foot.push(h('button', { class: 'btn sm', type: 'button', title: 'Notiz dazu für die KI', onclick: function () { openNote(noteCtx(c)); } }, icon('pencil'), 'Notiz'));
    }
    foot.push(h('button', { class: 'btn sm', type: 'button', 'aria-expanded': open ? 'true' : 'false', onclick: function () {
      if (open) state.open.delete(c.key); else state.open.add(c.key);
      invalidate(); renderAll(state.view);
    } }, open ? 'Details ausblenden' : 'Details'));
    var card = h('article', { class: 'acard ' + sev + (c.pinned ? ' pinned' : '') + (alarm ? ' alarm' : ''), onclick: function () {
      if (!alarm) return;
      alarmAck(c); card.classList.remove('alarm'); card.style.removeProperty('animation-delay');
      var neu = card.querySelector('.ac-chips .chip.crit'); if (neu && neu.textContent === 'Neu') neu.remove();
      document.body.classList.toggle('has-alarm', !!document.querySelector('.acard.alarm'));
    } },
      h('div', { class: 'ac-h' }, h('div', { class: 'ac-ic' }, icon(sev === 'crit' ? 'xcircle' : c.icon || 'alert')), h('div', { class: 'ac-t' }, h('h3', { text: c.titel }), h('div', { class: 'ac-chips' }, chips))),
      c.warum ? h('p', { class: 'ac-why', text: c.warum }) : null,
      c.handlung ? h('div', { class: 'ac-todo' }, icon('arrow'), h('div', null, h('small', { text: 'Nächster Schritt' }), c.handlung)) : null,
      open ? h('div', { class: 'facts' }, c.facts.map(function (f) {
        var why = (c.raised || []).filter(function (r) { return r.fact_id === f.id; })[0];
        return h('div', { class: 'fact' }, dot(f.final), h('span', { class: 'nm', text: f.name }),
          h('span', { class: 'lvl', text: f.floor === f.final ? SEV[f.final] : 'Regeln: ' + SEV[f.floor] + ' → ' + SEV[f.final] }),
          f.detail || f.since ? h('span', { class: 'dt', text: (f.detail || '') + (f.since ? (f.detail ? ' · ' : '') + 'seit ' + ago(f.since) : '') }) : null,
          why ? h('span', { class: 'why2', text: 'KI: ' + why.grund }) : null,
          f.gelassen ? h('span', { class: 'why2', text: 'KI hält das für unkritisch: ' + f.gelassen }) : null);
      })) : null,
      h('div', { class: 'ac-f' }, foot));
    if (alarm) card.style.animationDelay = '-' + ((Date.now() / 1000) % ALARM_PERIOD_S).toFixed(2) + 's';   // Takt nach der Uhr: der Neuaufbau jede Minute lässt das Pulsieren nicht neu anfangen
    return card;
  }
  function wAttention(v) {
    var n = v.attention.length, worst = n ? v.attention[0].stufe : 'ok';
    return { sig: [v.attention, Array.from(state.open)], chip: n ? { text: plural(n, 'Punkt', 'Punkte'), cls: worst } : { text: 'Alles ruhig', cls: 'ok', icon: 'check' },
      build: function () {
        if (!n) return h('div', { class: 'empty' }, h('span', { class: 'isq' }, icon('shieldok')), h('b', { text: 'Nichts braucht gerade Ihre Aufmerksamkeit' }),
          h('span', { text: 'Den Mindestgrad setzen feste Regeln, die KI ordnet ein, gruppiert und begründet.' }));
        return [h('div', { class: 'sub', text: 'Reihenfolge: KI · Mindestgrad: Regeln' })].concat(v.attention.map(function (c) { return aCard(c, false); }));
      } };
  }
  function wMore(v) {
    var nh = v.hints.length, ns = v.snoozed.length, na = v.facts.length;
    if (!nh && !ns && !na) return null;
    var tab = state.tab; if (tab === 'snoozed' && !ns) tab = 'hints';
    return { sig: [v.hints, v.snoozed, v.facts, tab, Array.from(state.open)], chip: { text: nh ? plural(nh, 'Hinweis', 'Hinweise') : (ns ? ns + ' zurückgestellt' : plural(na, 'Meldung', 'Meldungen')), cls: nh ? 'hint' : '' },
      build: function () {
        var T = function (id, label, n) { return h('button', { class: 'tab' + (tab === id ? ' on' : ''), type: 'button', onclick: function () { state.tab = id; invalidate(); renderAll(state.view); } }, label, h('small', { text: String(n) })); };
        var body;
        if (tab === 'hints') body = nh ? h('div', { class: 'list' }, v.hints.map(function (x) {
          return h('div', { class: 'row' }, dot('hint'), h('div', { class: 'grow' }, h('b', { text: x.name }), h('span', { text: (x.detail || '') + (x.since ? ' · seit ' + ago(x.since) : '') })),
            h('div', { class: 'acts' }, h('button', { class: 'btn sm', type: 'button', onclick: function () { post('snooze', { fact_ids: [x.id], hours: 168 }); } }, '7 Tage')));
        })) : h('div', { class: 'empty' }, h('span', { text: 'Keine Hinweise ohne eigene Karte.' }));
        else if (tab === 'snoozed') body = h('div', { class: 'stack', style: null }, v.snoozed.map(function (c) { return aCard(c, true); }));
        else body = h('div', { class: 'list' }, v.facts.map(function (f) {
          return h('div', { class: 'row' }, dot(f.final), h('div', { class: 'grow' }, h('b', { text: f.name }), h('span', { text: [f.host, f.group, f.detail, f.since ? 'seit ' + ago(f.since) : ''].filter(Boolean).join(' · ') })),
            h('span', { class: 'lvl', text: f.floor === f.final ? SEV[f.final] : SEV[f.floor] + ' → ' + SEV[f.final] }));
        }));
        return [h('div', { class: 'tabs' }, T('hints', 'Hinweise', nh), ns ? T('snoozed', 'Zurückgestellt', ns) : null, T('all', 'Alle', na)), body];
      } };
  }
  function wChanges(v) {
    var lab = { neu: 'neu', ok: 'in Ordnung', hint: 'Hinweis', warn: 'Warnung', crit: 'Störung', off: 'aus' };
    var cls = { neu: 'hint', ok: 'ok', hint: 'hint', warn: 'warn', crit: 'crit', off: '' };
    return { sig: [v.changes], chip: { text: v.changes.length ? v.changes.length + ' in 24 Std.' : 'ruhig', cls: '' },
      build: function () {
        return v.changes.length ? h('div', { class: 'tl' }, v.changes.map(function (c) {
          return h('div', { class: 'tl-i' }, dot(cls[c.nach] || ''), h('div', null, h('b', { text: c.name }), h('span', { text: (lab[c.von] || c.von) + ' → ' + (lab[c.nach] || c.nach) + (c.detail ? ' · ' + c.detail : '') })), h('time', { text: hhmm(c.ts) }));
        })) : h('div', { class: 'empty' }, h('b', { text: 'Keine Zustandswechsel' }), h('span', { text: 'In den letzten 24 Stunden hat sich nichts verändert.' }));
      } };
  }

  /* ── Karten: Rechner ──────────────────────────────────────── */
  function wHost(v, id) {
    var t = v.tiles.filter(function (x) { return x.id === id; })[0];
    if (!t) return null;
    var sel = (t.bars.filter(function (b) { return b.key === state.sel[id]; })[0] || t.bars[0] || {}).key;
    return { sig: [t, sel], chip: sevChip(t.stufe, t.auffaellig),
      build: function () {
        var out = [];
        if (t.desc) out.push(h('div', { class: 'muted small', text: t.desc }));
        if (t.bars.length) {
          out.push(h('div', { class: 'bars' }, t.bars.map(function (b) {
            var pct = Math.max(0, Math.min(100, b.value || 0));
            var fill = h('div', { class: 'fill' }); fill.style.width = pct + '%';
            return h('div', { class: 'bar ' + (b.sev === 'ok' ? '' : b.sev) + (b.key === sel ? ' sel' : ''), role: 'button', tabindex: '0', title: 'Verlauf anzeigen',
              onclick: function () { state.sel[id] = b.key; invalidate(); renderAll(state.view); } },
              h('div', { class: 'bar-h' }, h('span', { text: b.label }), h('b', { text: num(b.value) + ' ' + b.unit })), h('div', { class: 'track' }, fill));
          })));
          var cur = t.bars.filter(function (b) { return b.key === sel; })[0];
          if (cur && cur.series.length > 1) {
            var ch = areaChart(cur.series, { cls: cur.sev === 'ok' ? '' : 'c-' + cur.sev, zero: cur.unit === '%' });
            out.push(h('div', null, ch, h('div', { class: 'chart-cap' }, h('span', { text: cur.label + ' · 24 Std.' }), h('span', { text: num(Math.min.apply(null, cur.series)) + '–' + num(Math.max.apply(null, cur.series)) + ' ' + cur.unit }))));
          }
        }
        out.push(h('div', { class: 'sboxes' }, t.stats.map(function (s) { return h('div', { class: 'sbox ' + (s.sev && s.sev !== 'ok' ? s.sev : '') }, h('small', { text: s.label }), h('b', { text: s.value })); })));
        t.probleme.forEach(function (p) { out.push(h('div', { class: 'issue ' + p.sev }, dot(p.sev), h('div', null, h('b', { text: p.name }), p.detail ? h('span', { text: p.detail }) : null))); });
        return out;
      } };
  }

  /* ── Karten: Internet, Heimnetz, Vorschläge, KI-Betrieb, Beobachtet ── */
  function wInternet(v) {
    var n = v.internet;
    if (!n) return null;
    return { sig: [n], chip: { text: 'Zuletzt vor ' + ago(n.ts), cls: n.fresh_sev === 'ok' ? '' : n.fresh_sev },
      build: function () {
        var big = function (cls, label, val, unit) { return h('div', { class: 'big ' + cls }, h('small', { text: label }), h('b', { text: val }), h('span', { text: unit })); };
        return [h('div', { class: 'big3' }, big('a', 'Download', num(n.dl), 'Mbit/s'), big('b', 'Upload', num(n.ul), 'Mbit/s'), big('', 'Ping', num(n.ping), 'ms')),
          h('div', null, areaChart(n.series_dl, { series2: n.series_ul, zero: true, h: 96, cls: n.sev === 'ok' ? '' : 'c-' + n.sev }),
            h('div', { class: 'chart-cap' }, h('span', { text: ddmm(n.first_ts) }), h('span', { class: 'legend' }, h('span', null, h('i'), 'Download'), h('span', null, h('i', { class: 'l2' }), 'Upload')), h('span', { text: ddmm(n.ts) }))),
          h('div', { class: 'small dim', text: 'Ø ' + num(n.avg_dl, 0) + ' ↓ / ' + num(n.avg_ul, 0) + ' ↑ Mbit/s · ' + n.n + ' Messungen' })];
      } };
  }
  function devChip(d) { return h('span', { class: 'devchip' + (d.known ? '' : ' unk') }, isq(DEVICON[d.kind] || 'dot', 190, true), d.name); }
  var DEVICON = { phone: 'phone', tablet: 'tablet', watch: 'watch', computer: 'laptop', console: 'gamepad', tv: 'tv', printer: 'printer', home: 'home', router: 'globe', wifi: 'wifi', server: 'server', other: 'dot' };
  function wNet(v) {
    var n = v.net, al = v.devices.alive, un = v.devices.unknown, known = n.known, tot = Math.max(1, n.alive);
    return { sig: [n, al, un, state.sec.dev], chip: n.stufe === 'ok' && !un.length ? { text: 'Alles bekannt', cls: 'ok', icon: 'check' } : n.stufe === 'ok' || n.stufe === 'hint' ? { text: un.length + ' neu', cls: 'hint' } : sevChip(n.stufe, n.problems.length),
      build: function () {
        var out = [h('div', { class: 'bignum' }, h('b', { text: String(n.alive) }), h('span', { text: 'Geräte im Netz aktiv' })),
          (function () { var s = h('div', { class: 'seg3' }), a = h('i', { class: 'k' }), b = h('i', { class: 'u' }); a.style.width = (known / tot * 100) + '%'; b.style.width = ((n.alive - known) / tot * 100) + '%'; s.append(a, b); return s; })(),
          h('div', { class: 'small dim', text: known + ' bekannt · ' + (n.alive - known) + ' unbekannt' + (n.scan_age_s != null ? ' · Scan vor ' + dur(n.scan_age_s) : ' · Scanner meldet nichts') + (n.ports_hosts ? ' · Portbasislinie für ' + plural(n.ports_hosts, 'Gerät', 'Geräte') : '') })];
        n.problems.forEach(function (p) { out.push(h('div', { class: 'issue ' + p.sev }, dot(p.sev), h('div', null, h('b', { text: p.name }), h('span', { text: p.detail })))); });
        if (un.length) {
          out.push(h('div', { class: 'sub' }, 'Neu im Netz', chip(String(un.length), 'hint')));
          out.push(h('div', { class: 'list' }, un.map(function (x) {
            return h('div', { class: 'row dev' }, isq(DEVICON[x.kind] || 'dot', 190, true), h('div', { class: 'grow' }, h('b', { text: x.name }), h('span', { text: (x.ip || 'ohne Adresse') + ' · ' + x.mac + (x.private ? ' · private MAC' : '') })),
              h('div', { class: 'acts' }, h('button', { class: 'btn sm', type: 'button', onclick: function () { post('dev_ack', { mac: x.mac }); } }, 'Bekannt'),
                h('button', { class: 'btn sm', type: 'button', title: 'Nicht mehr melden', onclick: function () { post('dev_ignore', { mac: x.mac }); } }, 'Ignorieren')));
          })));
        }
        var d = h('details', { class: 'more' }, h('summary', { text: 'Alle Geräte (' + al.length + ')' }), h('div', { class: 'chipgrid' }, al.map(devChip)));
        if (state.sec.dev) d.open = true;
        d.addEventListener('toggle', function () { state.sec.dev = d.open; });
        out.push(d);
        return out;
      } };
  }
  /* Angriffsfläche: Kachel mit kleiner Weltkarte (karte.js, lädt erst bei Bedarf), Details im großen Fenster */
  var KARTE = { lib: null, ctl: null };
  function loadKarteLib() {
    if (window.Karte) return Promise.resolve();
    if (KARTE.lib) return KARTE.lib;
    function script(src) { return new Promise(function (ok, fail) { var t = document.createElement('script'); t.src = src; t.onload = ok; t.onerror = function () { fail(new Error(src)); }; document.head.appendChild(t); }); }
    KARTE.lib = script('karte_land.js').then(function () { return script('karte.js'); }).catch(function (e) { KARTE.lib = null; throw e; });
    return KARTE.lib;
  }
  function wKarte(v) {
    var a = v.angriff;
    if (!a) return null;   // ohne Prüfung (Büro) keine Kachel
    var s = a.summe, open = s.ohne_anmeldung + s.einrichtung_offen, neu = a.abweichungen.some(function (x) { return !x.bekannt; });
    return { sig: [s, a.abweichungen], chip: open ? { text: open + ' offen', cls: neu ? 'warn' : 'hint', icon: 'alert' } : { text: 'Alles geschützt', cls: 'ok', icon: 'check' },
      build: function () {
        var cv = h('canvas', { 'aria-hidden': 'true' });
        var map = h('button', { class: 'km-mini', type: 'button', 'aria-label': 'Angriffskarte öffnen', title: 'Angriffskarte öffnen', onclick: function (e) { e.stopPropagation(); openKarte(); } }, cv);
        loadKarteLib().then(function () { window.Karte.mini(cv, a); }).catch(function () { /* die Karte bleibt leer, die Zahlen stehen trotzdem da */ });
        var kb = function (label, n, cls) { return h('div', { class: 'sbox' + (cls ? ' ' + cls : '') }, h('small', { text: label }), h('b', { text: String(n) })); };
        var out = [map, h('div', { class: 'sboxes' }, kb('Ohne Anmeldung', open, open ? (neu ? 'warn' : 'hint') : ''), kb('Bewusst offen', s.bewusst_offen), kb('Geschützt', s.geschuetzt))];
        a.abweichungen.slice(0, 3).forEach(function (x) {
          out.push(h('div', { class: 'issue ' + (x.bekannt ? 'hint' : 'warn') }, dot(x.bekannt ? 'hint' : 'warn'), h('div', null, h('b', { text: x.geraet + ' · ' + x.name }),
            h('span', { text: (x.ist === 'einrichtung_offen' ? 'Einrichtung offen' : x.ist === 'offen_port' ? 'läuft, soll aus sein' : 'ohne Anmeldung') + (x.bekannt ? ' · bekannte Abweichung' : ' · neu') }))));
        });
        if (a.abweichungen.length > 3) out.push(h('div', { class: 'small dim', text: '+ ' + (a.abweichungen.length - 3) + ' weitere im Detailfenster' }));
        out.push(h('div', { class: 'small dim', text: (a.geprueft ? 'Geprüft vor ' + dur(a.alter_s) : 'Erste Prüfung läuft') + ' · Soll-Liste vom ' + (a.stand_soll || '?') }));
        return out;
      } };
  }
  function destroyKarte() { if (KARTE.ctl) { KARTE.ctl.destroy(); KARTE.ctl = null; } }
  function loadKarte() {
    Promise.all([api('api/exposure'), loadKarteLib()]).then(function (r) {
      if (SHEET.kind !== 'karte') return;
      var d = r[0];
      if (d.aus) { destroyKarte(); paintSheet({ icon: 'globe', hue: 8, title: 'Angriffskarte', sub: 'ausgeschaltet', body: [h('div', { class: 'empty' }, h('b', { text: 'Die Angriffsfläche wird hier nicht geprüft' }))] }); return; }
      if (KARTE.ctl) { KARTE.ctl.update(d); return; }
      var host = h('div');
      paintSheet({ icon: 'globe', hue: 8, title: 'Angriffskarte', sub: 'Was erreicht ein Angreifer von wo aus? · Soll gegen Ist', body: [host] });
      KARTE.ctl = window.Karte.mount(host, d, { h: h, icon: icon, chip: chip, dot: dot, isq: isq, dur: dur });
    }).catch(function () { if (SHEET.kind === 'karte' && !KARTE.ctl) $('sheet-body').replaceChildren(h('p', { text: 'Daten oder Karte nicht ladbar.' })); });
  }
  /* Kopf als Vollbild (kopf.js, Kopf.voll): für schmale Fenster, in denen die Fläche neben dem Lagetext fehlt (iPad). Dasselbe Fenster (#sheet) wie die anderen Ansichten, nur über die ganze Seite. */
  var KOPFV = { ctl: null };
  function destroyKopfV() { if (KOPFV.ctl) { KOPFV.ctl.ende(); KOPFV.ctl = null; } }
  function openKopf(tab) {
    if (!window.Kopf) return;
    destroyKopfV();
    var host = h('div');
    showSheet('kopf', { icon: 'lage', hue: 190, title: 'Welt und Meine Geräte', sub: 'Angriffe draußen · Meldungen für deine Geräte', body: [host] });
    KOPFV.ctl = window.Kopf.voll(host, { tab: tab, karte: openKarte, sicherheit: function () { openSicherheit(); } });
  }
  function updateKopfBtn(v) { var b = $('btn-kopf'); if (b) b.hidden = !(window.Kopf && window.Kopf.knopf(v)); }   // nur wo der Kopf keine eigene Fläche hat (unter 2100 px) und es etwas zu zeigen gibt
  function sheetMode(kind) { $('sheet').classList.toggle('voll', kind === 'kopf'); if (kind !== 'kopf') destroyKopfV(); }
  function openKarte() {
    destroyKarte();
    showSheet('karte', { icon: 'globe', hue: 8, title: 'Angriffskarte', sub: 'lädt …', body: [h('p', { class: 'dim', text: 'lädt …' })] });
    loadKarte();
    SHEET.timer = setInterval(loadKarte, 15000);
  }
  function sgRow(s, reason) {
    return h('div', { class: 'sg' }, isq('plug', 285, true), h('div', { class: 'grow' },
      h('h4', null, s.label, reason ? h('span', { class: 'urg', title: 'Dringlichkeit ' + s.dringlichkeit + ' von 5' }, [1, 2, 3, 4, 5].map(function (i) { return h('i', { class: i <= s.dringlichkeit ? 'on' : '' }); })) : null),
      h('p', { text: reason && s.begruendung ? s.begruendung : s.beleg }),
      h('div', { class: 'acts' }, h('button', { class: 'btn sm primary', type: 'button', onclick: function () { post('cand_accept', { id: s.id }).then(function () { toast('Wird ab jetzt überwacht'); }); } }, icon('eye'), 'Überwachen'),
        h('button', { class: 'btn sm', type: 'button', onclick: function () { post('cand_dismiss', { id: s.id }); } }, 'Verwerfen'))));
  }
  function wKi(v) {
    var j = v.judge, k = v.ki, mx = Math.max.apply(null, k.recent.map(function (r) { return r.ms || 0; }).concat([1]));
    return { sig: [j, k], chip: { text: shortModel(j.model), cls: j.ok ? 'ki' : 'warn' },
      build: function () {
        var bars = h('div', { class: 'kibars', 'aria-label': 'Dauer der letzten Urteile' }, k.recent.map(function (r) {
          var i = h('i', { class: r.ok ? '' : 'bad', title: hhmm(r.ts) + ' · ' + (r.ok ? ((r.ms || 0) / 1000).toFixed(1) + ' s · ' + (r.ptok || 0) + ' Token' : 'fehlgeschlagen') });
          i.style.height = Math.max(8, (r.ms || mx * 0.3) / mx * 100) + '%'; return i;
        }));
        var tags = [['KI-Karten', k.cards_ki], ['Regel-Karten', k.cards_rules], ['Anhebungen', k.raises], ['Gelassen', k.gelassen], ['Gedämpft', k.dampened]];
        return [h('div', { class: 'sboxes' },
          h('div', { class: 'sbox' }, h('small', { text: 'Letztes Urteil' }), h('b', { text: j.age_s != null ? 'vor ' + dur(j.age_s) : '–' })),
          h('div', { class: 'sbox' }, h('small', { text: 'Dauer' }), h('b', { text: j.latency_ms != null ? (j.latency_ms / 1000).toFixed(1).replace('.', ',') + ' s' : '–' })),
          h('div', { class: 'sbox' }, h('small', { text: 'Token' }), h('b', { text: j.tokens && j.tokens[0] ? (j.tokens[0] / 1000).toFixed(1).replace('.', ',') + ' k' : '–' }))),
          h('div', null, bars, h('div', { class: 'chart-cap' }, h('span', { text: 'letzte ' + k.recent.length + ' Urteile' }), h('span', { text: 'Takt ' + dur(j.interval_s) + (j.next_in_s != null ? ' · nächstes in ' + dur(j.next_in_s) : '') }))),
          h('div', { class: 'tags' }, tags.map(function (t) { return h('span', { class: 'chip' + (t[1] ? ' ki' : '') }, t[0] + ' ' + t[1]); })),
          h('div', { class: 'acts-row' }, h('button', { class: 'btn sm', type: 'button', onclick: openWirkung }, icon('activity'), 'Wirkung der KI')),
          j.error ? h('div', { class: 'issue warn' }, dot('warn'), h('div', null, h('b', { text: 'Letzter Fehler' }), h('span', { text: j.error }))) : null];
      } };
  }
  function wWatch(v) {
    if (!v.watch.length) return null;
    return { sig: [v.watch], chip: { text: plural(v.watch.length, 'Dienst', 'Dienste'), cls: '' },
      build: function () {
        return h('div', { class: 'list' }, v.watch.map(function (w) {
          return h('div', { class: 'row' }, dot(w.final), h('div', { class: 'grow' }, h('b', { text: w.name }), h('span', { text: w.detail })),
            h('div', { class: 'acts' }, h('button', { class: 'btn sm', type: 'button', 'aria-label': 'Nicht mehr beobachten', title: 'Nicht mehr beobachten', onclick: function () { post('watch_remove', { id: w.id }); } }, icon('x'))));
        }));
      } };
  }

  /* ── Gedächtnis (Ansicht, geöffnet über den Knopf im Lage-Feld) ── */
  function memOpen(v) {   // Vorschläge, über die der Betreiber noch entscheiden muss
    var m = v && v.memory;
    return m ? m.notes.filter(function (n) { return n.status === 'vorschlag'; }).length + m.candidates.length : 0;
  }
  function memorySheet(v) {
    var m = v.memory || { notes: [], rules: [], candidates: [] };
    var props = m.notes.filter(function (n) { return n.status === 'vorschlag'; }), notes = m.notes.filter(function (n) { return n.status === 'aktiv'; });
    var open = props.length + m.candidates.length, body = [];
    body.push(h('p', { class: 'dim small', text: 'Hier lernt das Lagebild. Notizen sagen der KI, was sie über Ihr Netz wissen soll („Das MacBook wird abends zugeklappt“); sie ordnen Meldungen ein, senken aber nie den Mindestgrad. Entscheidungen, die Sie wiederholt treffen, werden als Regelvorschlag angeboten. Nichts wirkt ohne Ihre Zustimmung.' }));
    if (open) body.push(h('div', { class: 'sub' }, 'Zur Entscheidung', chip(String(open), 'ki')));
    props.forEach(function (n) {
      body.push(h('div', { class: 'mem prop' }, isq('sparkles', 285, true), h('div', { class: 'grow' },
        h('b', { text: 'Notiz vorgeschlagen · ' + n.label }), h('p', { text: n.text }), n.reason ? h('small', { text: 'Grund: ' + n.reason }) : null,
        h('div', { class: 'acts' }, h('button', { class: 'btn sm primary', type: 'button', onclick: function () { post('note_accept', { id: n.id }); } }, icon('check'), 'Merken'),
          h('button', { class: 'btn sm', type: 'button', onclick: function () { post('note_reject', { id: n.id }); } }, 'Verwerfen')))));
    });
    m.candidates.forEach(function (c) {
      body.push(h('div', { class: 'mem prop' }, isq('activity', 285, true), h('div', { class: 'grow' },
        h('b', { text: 'Regel vorgeschlagen · ' + c.title }), h('p', { text: c.evidence }), c.ki ? h('small', { text: 'KI: ' + c.ki }) : null,
        h('div', { class: 'acts' }, h('button', { class: 'btn sm primary', type: 'button', onclick: function () { post('rule_accept', { id: c.id }).then(function () { toast('Regel gilt ab sofort. Unter „Gelernte Regeln“ lässt sie sich wieder löschen.'); }); } }, icon('check'), 'Übernehmen'),
          h('button', { class: 'btn sm', type: 'button', onclick: function () { post('rule_reject', { id: c.id }); } }, 'Ablehnen')))));
    });
    body.push(h('section', { class: 'hostc' }, h('div', { class: 'sub' }, 'Notizen', chip(String(notes.length))),
      notes.length ? h('div', { class: 'list' }, notes.map(function (n) {
        return h('div', { class: 'row' }, h('div', { class: 'grow' }, h('b', { text: n.text }), h('span', { text: n.label + (n.source === 'ki' ? ' · von der KI vorgeschlagen' : '') })),
          h('div', { class: 'acts' }, h('button', { class: 'btn sm', type: 'button', 'aria-label': 'Notiz löschen', title: 'Notiz löschen', onclick: function () { post('note_delete', { id: n.id }); } }, icon('x'))));
      })) : h('p', { class: 'dim small', text: 'Noch keine Notiz.' }),
      h('div', { class: 'acts-row' }, h('button', { class: 'btn sm', type: 'button', onclick: function () { openNote(noteCtx(null)); } }, icon('pencil'), 'Notiz hinzufügen'))));
    body.push(h('section', { class: 'hostc' }, h('div', { class: 'sub' }, 'Gelernte Regeln', chip(String(m.rules.length))),
      m.rules.length ? h('div', { class: 'list' }, m.rules.map(function (r) {
        return h('div', { class: 'row' }, h('div', { class: 'grow' }, h('b', { text: r.text }), h('span', { text: r.detail + ' · seit ' + ddmm(r.ts) })),
          h('div', { class: 'acts' }, h('button', { class: 'btn sm', type: 'button', 'aria-label': 'Regel löschen', title: 'Regel löschen', onclick: function () { post('rule_delete', { id: r.id }); } }, icon('x'))));
      })) : h('p', { class: 'dim small', text: 'Noch keine Regel. Sie entstehen erst, wenn Sie etwas wiederholt entscheiden (z. B. dieselbe Meldung dreimal zurückstellen) und dem Vorschlag zustimmen.' })));
    return { icon: 'book', hue: 285, title: 'Gedächtnis', sub: plural(notes.length, 'Notiz', 'Notizen') + ' · ' + plural(m.rules.length, 'Regel', 'Regeln') + (open ? ' · ' + open + ' zur Entscheidung' : ''), body: body };
  }
  function openMemory() {
    if (!state.view) return;
    showSheet('memory', memorySheet(state.view));
  }
  function repSeen() { try { return Number(localStorage.getItem('rep_seen') || 0); } catch (e) { return 0; } }
  function markRepSeen(id) { try { localStorage.setItem('rep_seen', String(id)); } catch (e) { /* gesperrt */ } state.sig.hero = null; if (state.view) renderHero(state.view); }
  function syncSheets(v) {   // offene Ansichten nachführen (Gedächtnis nach jeder Entscheidung, Bericht nach „Jetzt erstellen“)
    if (SHEET.kind === 'memory') paintSheet(memorySheet(v));
    var b = v.bericht || {}, lid = b.last ? b.last.id : 0;
    if (state.repWait != null && !b.busy) {
      var fresh = lid !== state.repWait;
      state.repWait = null;
      toast(fresh ? 'Der Tagesbericht ist fertig' : 'Es ist kein neuer Bericht entstanden (Modell nicht erreichbar?)');
      if (SHEET.kind === 'bericht') openBericht();
    }
  }
  function noteCtx(c) {   // Betreff-Auswahl für das Notizformular
    var v = state.view, opts = [['global', 'Allgemein (gilt immer)']];
    if (c) c.facts.slice(0, 4).forEach(function (f) { opts.push(['fact:' + f.id, 'Nur diese Meldung: ' + f.name]); });
    (v ? v.tiles : []).forEach(function (t) { opts.push(['host:' + t.id, 'Rechner: ' + t.label]); });
    opts.push(['name:', 'Alles, dessen Name enthält …']);
    return { opts: opts, subject: c ? 'fact:' + c.facts[0].id : 'global' };
  }
  function invalidate() { Object.keys(WIDGETS).forEach(function (id) { WIDGETS[id].sig = null; }); }

  /* ── Entscheidungsprotokoll ───────────────────────────────── */
  function openProtocol() {
    var dlg = $('dlg'), body = $('dlg-body');
    $('dlg-title').textContent = 'Wie das Urteil zustande kam';
    body.replaceChildren(h('p', { class: 'dim', text: 'lädt …' }));
    if (dlg.showModal) { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute('open', '');
    Promise.all([api('api/judgement/last'), api('api/judgements')]).then(function (r) {
      var j = r[0], list = r[1], out = j.output ? JSON.stringify(j.output, null, 2) : '(kein Ergebnis)';
      body.replaceChildren(
        h('dl', null,
          h('dt', { text: 'Zeitpunkt' }), h('dd', { text: j.ts ? new Date(j.ts * 1000).toLocaleString('de-DE') : '–' }),
          h('dt', { text: 'Auslöser' }), h('dd', { text: j.trigger || '–' }),
          h('dt', { text: 'Modell' }), h('dd', { text: j.model || '–' }),
          h('dt', { text: 'Dauer' }), h('dd', { text: j.latency_ms != null ? (j.latency_ms / 1000).toFixed(1) + ' s' : '–' }),
          h('dt', { text: 'Token (Eingabe / Ausgabe)' }), h('dd', { text: (j.prompt_tokens || '–') + ' / ' + (j.completion_tokens || '–') }),
          h('dt', { text: 'Beanstandungen' }), h('dd', { text: j.error || 'keine' }),
          h('dt', { text: 'Letzte Urteile' }), h('dd', { text: list.slice(0, 8).map(function (x) { return hhmm(x.ts) + (x.ok ? ' ✓' : ' ✗') + ' (' + x.trigger + ')'; }).join('   ') })),
        h('p', { class: 'dim small', text: 'Ausgabe des Modells nach Prüfung (unbekannte IDs verworfen, Anhebungen begrenzt):' }),
        h('pre', { text: out }));
    }).catch(function () { body.replaceChildren(h('p', { text: 'Protokoll nicht lesbar.' })); });
  }

  /* ── Karte „Betrieb“ (wie im klassischen Dashboard): Ring, Rechner-Chips, Zu prüfen, Als Nächstes ── */
  function wOps(v) {
    var o = v.ops;
    if (!o) return null;
    var s = o.summary, n = o.n_issues, nFail = o.issues.filter(function (i) { return i.lv === 'crit'; }).length, nHint = n - nFail;
    var pill = o.stale ? { text: 'Daten veraltet', cls: 'warn' } : nFail ? { text: nFail + ' gestört', cls: 'crit' } : nHint ? { text: plural(nHint, 'Hinweis', 'Hinweise'), cls: 'warn' } : { text: 'Alles gesund', cls: 'ok', icon: 'check' };
    var DOT = { ok: 'ok', warn: 'warn', crit: 'crit', idle: 'idle', hint: 'hint' };
    return { sig: [o], chip: pill,
      build: function () {
        var extra = [s.off ? s.off + ' pausiert' : '', s.unknown ? s.unknown + ' unbekannt' : ''].filter(Boolean).join(' · ');
        var out = [h('div', { class: 'ops-hero' },
          h('div', { class: 'donut sm' }, donut({ ok: s.ok, hint: s.unknown, warn: s.warn, crit: s.fail }, s.active), h('div', { class: 'donut-c' }, h('b', null, String(o.pct), h('small', { text: '%' })))),
          h('div', null, h('div', { class: 'bignum' }, h('b', { text: String(s.ok) }), h('span', { text: 'von ' + s.active })),
            h('div', { class: 'small muted', text: 'Diensten und Aufgaben in Ordnung' }), extra ? h('div', { class: 'small dim', text: extra }) : null)),
          h('div', { class: 'hchips' }, o.hosts.map(function (x) {
            return h('button', { class: 'hchip lv-' + x.lv, type: 'button', title: x.name + ' im Detail', onclick: function () { openOps(x.id); } }, dot(DOT[x.lv]), h('b', { text: x.name }), x.label ? h('span', { text: x.label }) : null);
          }))];
        if (n) {
          out.push(h('div', { class: 'sub' }, 'Zu prüfen', chip(String(n), nFail ? 'crit' : 'warn')));
          o.issues.slice(0, 3).forEach(function (i) {
            out.push(h('div', { class: 'issue ' + (i.lv === 'crit' ? 'crit' : i.lv === 'warn' ? 'warn' : 'hint') }, dot(i.lv === 'crit' ? 'crit' : i.lv),
              h('div', null, h('b', { text: i.name }), h('span', { text: (i.host ? i.host + (i.detail ? ' · ' : '') : '') + (i.detail || '') }))));
          });
          if (n > 3) out.push(h('div', { class: 'small dim', text: '+ ' + (n - 3) + ' weitere' }));
        } else out.push(h('div', { class: 'calm' }, icon('check'), h('span', { text: 'Alles läuft wie geplant, keine offenen Punkte.' })));
        if (o.next) out.push(h('div', { class: 'nextrow' }, h('small', { text: 'Als Nächstes' }), h('time', { text: clockLabel(o.next.ts) }), h('span', { class: 'nn', text: o.next.name }), h('span', { class: 'dim', text: 'in ' + dur(o.next.ts - Date.now() / 1000) })));
        return out;
      } };
  }

  /* ── Detailansichten (Klick auf Karten): Betrieb, Rechner, Heimnetz ── */
  var SHEET = { kind: null, timer: null, last: '', data: { ops: null, net: null },
    st: { ops: { host: 'all', filter: null, q: '', open: {} }, net: { filter: 'all', q: '', exp: null } } };
  var OPS_ST = { ok: 'Gesund', warn: 'Hinweise', fail: 'Gestört', off: 'Pausiert', unknown: 'Unbekannt' };
  var OPS_ST1 = { ok: 'ok', warn: 'Hinweis', fail: 'gestört', off: 'pausiert', unknown: 'unbekannt' };
  var OPS_DOT = { ok: 'ok', warn: 'warn', fail: 'crit', unknown: 'hint', off: 'idle' };
  var OPS_ORDER = { fail: 0, warn: 1, unknown: 2, ok: 3, off: 4 };
  var GROUP_ORDER = ['Aufgaben', 'Agent-Aufgaben', 'Dienste', 'WLAN', 'Hardware', 'Container', 'Daten', 'Erreichbarkeit', 'Lücken'];
  var GROUP_CLOSED = ['WLAN', 'Hardware', 'Container', 'Daten', 'Erreichbarkeit'];   // zu, solange alles in Ordnung ist
  var MINUTELY = new RegExp('^(alle [0-9]+ Min[.]|jede Minute)$');
  var DEVICON2 = DEVICON;

  function clockLabel(ts) {
    var d = new Date(ts * 1000), now = new Date(), tm = new Date(now);
    tm.setDate(now.getDate() + 1);
    var t = d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
    if (d.toDateString() === now.toDateString()) return t;
    if (d.toDateString() === tm.toDateString()) return 'morgen ' + t;
    return d.toLocaleDateString('de-DE', { weekday: 'short', day: 'numeric', month: 'numeric' }) + ' ' + t;
  }
  function agoTxt(sec) { return sec < 90 ? 'gerade eben' : dur(sec); }

  function openSheet(kind, opts) {
    var dlg = $('sheet');
    sheetMode(kind);
    SHEET.kind = kind; SHEET.last = '';
    if (opts) Object.keys(opts).forEach(function (k) { SHEET.st[kind][k] = opts[k]; });
    if (SHEET.data[kind]) renderSheet();
    else { $('sheet-h').replaceChildren(); $('sheet-body').replaceChildren(h('p', { class: 'dim', text: 'lädt …' })); }
    if (dlg.showModal) { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute('open', '');
    refreshSheet();
    clearInterval(SHEET.timer); SHEET.timer = setInterval(refreshSheet, 15000);
  }
  function closeSheet() { var d = $('sheet'); if (d.close) d.close(); else d.removeAttribute('open'); sheetClosed(); }
  function sheetClosed() { clearInterval(SHEET.timer); SHEET.kind = null; destroyKarte(); sheetMode(null); }
  function openOps(host) { openSheet('ops', { host: host || 'all', filter: null, q: '' }); }
  function openNet() { openSheet('net', { filter: 'all', q: '' }); }
  function refreshSheet() {
    var kind = SHEET.kind;
    if (kind !== 'ops' && kind !== 'net') return;   // Fragen, Bericht und Wirkung laden einmal und erneuern sich nicht selbst
    api(kind === 'ops' ? 'api/ops' : 'api/network').then(function (data) {
      if (SHEET.kind !== kind) return;
      var sig = JSON.stringify(data) + '|' + Math.floor(Date.now() / 30000);
      if (sig === SHEET.last) return;
      SHEET.last = sig; SHEET.data[kind] = data; renderSheet();
    }).catch(function () { if (SHEET.kind === kind && !SHEET.data[kind]) $('sheet-body').replaceChildren(h('p', { text: 'Daten nicht lesbar.' })); });
  }
  function rerenderSheet() { if (SHEET.kind && SHEET.data[SHEET.kind]) renderSheet(); }
  function sheetPost(kind, body) {
    return post(kind, body).then(function () { SHEET.last = ''; refreshSheet(); });
  }
  function renderSheet() {
    var kind = SHEET.kind, d = SHEET.data[kind];
    if (!d) return;
    paintSheet(kind === 'ops' ? sheetOps(d) : sheetNet(d));
  }
  function paintSheet(r) {
    var ae = document.activeElement, keep = ae && ae.id === 'sh-q' ? [ae.selectionStart, ae.selectionEnd] : null, body = $('sheet-body'), sc = body.scrollTop;
    $('sheet-h').replaceChildren(isq(r.icon, r.hue), h('div', { class: 'sheet-t' }, h('b', { text: r.title }), h('span', { text: r.sub })),
      h('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Schließen', onclick: closeSheet }, icon('x')));
    var kids = [];
    r.body.forEach(function (k) { kids = kids.concat(k); });   // verschachtelte Listen (z. B. die Rechner-Karten) glätten
    body.replaceChildren.apply(body, kids.filter(Boolean));
    body.scrollTop = sc;
    if (keep) { var q = $('sh-q'); if (q) { q.focus(); try { q.setSelectionRange(keep[0], keep[1]); } catch (e) { /* egal */ } } }
  }
  function searchBox(val, ph, onInput) {
    var i = h('input', { id: 'sh-q', type: 'search', placeholder: ph, autocomplete: 'off', spellcheck: 'false', 'aria-label': ph });
    i.value = val;
    i.addEventListener('input', function (e) { onInput(e.target.value.trim().toLowerCase()); });
    i.addEventListener('keydown', function (e) { if (e.key === 'Escape' && i.value) { e.stopPropagation(); i.value = ''; onInput(''); } });
    return h('label', { class: 'sbar' }, icon('search'), i);
  }

  /* Betrieb: alle Dienste und Aufgaben je Rechner */
  function opsLast(i, now) {
    if (i.kind === 'job' || i.kind === 'fresh') {
      if (!i.last_run) return h('span', { class: 'dim', text: '–' });
      return h('span', null, 'vor ' + agoTxt(now - i.last_run) + ' ', i.last_result ? chip(i.last_result === 'ok' ? 'ok' : 'Fehler', i.last_result === 'ok' ? 'ok' : 'crit') : null);
    }
    return i.since ? h('span', { text: 'läuft seit ' + agoTxt(now - i.since) }) : '';
  }
  function opsNext(i, now) {
    if (!i.next_run || i.status === 'off') return '';
    return h('span', null, clockLabel(i.next_run) + ' ', h('span', { class: 'dim', text: '· in ' + dur(i.next_run - now) }));
  }
  function sheetOps(d) {
    var st = SHEET.st.ops, now = Date.now() / 1000, s = d.summary || {}, active = (s.total || 0) - (s.off || 0);
    var hostOpts = [['all', 'Alle Rechner']].concat(d.hosts.map(function (x) { return [x.id, x.name]; }));
    var kp = ['ok', 'warn', 'fail', 'off', 'unknown'].map(function (k) {
      return h('button', { class: 'kpi-b k-' + k + (st.filter === k ? ' on' : ''), type: 'button', 'aria-pressed': String(st.filter === k), onclick: function () { st.filter = st.filter === k ? null : k; rerenderSheet(); } },
        h('span', null, (k === 'off' || k === 'unknown') ? null : dot(OPS_DOT[k]), OPS_ST[k]), h('b', { text: String(s[k] || 0) }));
    });
    var byId = {}; d.hosts.forEach(function (x) { x.items.forEach(function (i) { byId[i.id] = i; }); });
    var nexts = [];
    (d.next || []).forEach(function (x) { var it = byId[x.id]; if (nexts.length < 8 && x.ts > now && !(it && MINUTELY.test(it.schedule || ''))) nexts.push(x); });
    var cards = d.hosts.filter(function (x) { return st.host === 'all' || st.host === x.id; }).map(function (x) {
      var groups = {};
      x.items.forEach(function (i, idx) { i._i = idx; (groups[i.group] = groups[i.group] || []).push(i); });
      var names = Object.keys(groups).sort(function (a, b) { var ia = GROUP_ORDER.indexOf(a), ib = GROUP_ORDER.indexOf(b); return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib); });
      var counts = { ok: 0, warn: 0, fail: 0, off: 0, unknown: 0 }; x.items.forEach(function (i) { counts[i.status]++; });
      var body = [];
      names.forEach(function (g) {
        var all = groups[g];
        var shown = all.filter(function (i) {
          if (st.filter && i.status !== st.filter) return false;
          return !st.q || (i.name + ' ' + i.desc + ' ' + i.detail + ' ' + x.name + ' ' + i.group).toLowerCase().indexOf(st.q) >= 0;
        }).sort(function (a, b) { return OPS_ORDER[a.status] - OPS_ORDER[b.status] || a._i - b._i; });
        if (!shown.length) return;
        var bad = all.some(function (i) { return i.status === 'fail' || i.status === 'warn' || i.status === 'unknown'; });
        var key = x.id + '|' + g, okN = all.filter(function (i) { return i.status === 'ok'; }).length, act = all.filter(function (i) { return i.status !== 'off'; }).length;
        var open = st.filter || st.q ? true : (key in st.open ? st.open[key] : (bad || GROUP_CLOSED.indexOf(g) < 0));
        var det = h('details', { class: 'ogroup' },
          h('summary', null, icon('down', 'sm'), h('span', { class: 'og-n', text: g }), h('span', { class: 'og-s' + (bad ? ' bad' : ''), text: bad ? (act - okN) + ' mit Hinweis' : okN + ' von ' + act + ' in Ordnung' })),
          h('div', { class: 'orow ohead' }, h('span'), h('span', { text: 'Name' }), h('span', { text: 'Zeitplan' }), h('span', { text: 'Letzter Lauf' }), h('span', { text: 'Nächster Lauf' }), h('span', { text: 'Hinweis' })),
          shown.map(function (i) {
            return h('div', { class: 'orow st-' + i.status }, dot(OPS_DOT[i.status]),
              h('div', { class: 'o-name' }, h('b', { text: i.name }), i.desc ? h('small', { text: i.desc }) : null),
              h('div', { class: 'o-c', 'data-l': 'Zeitplan', text: i.schedule || '' }), h('div', { class: 'o-c', 'data-l': 'Letzter Lauf' }, opsLast(i, now)),
              h('div', { class: 'o-c', 'data-l': 'Nächster Lauf' }, opsNext(i, now)), h('div', { class: 'o-c o-d', 'data-l': 'Hinweis', text: i.detail || '' }));
          }));
        if (open) det.open = true;
        det.addEventListener('toggle', function () { st.open[key] = det.open; });
        body.push(det);
      });
      if (!body.length && (st.filter || st.q)) return null;
      var stale = x.agent_ts ? now - x.agent_ts : null;
      var chips = ['fail', 'warn', 'unknown'].filter(function (k) { return counts[k]; }).map(function (k) { return chip(counts[k] + ' ' + OPS_ST1[k], k === 'fail' ? 'crit' : k === 'warn' ? 'warn' : 'hint'); });
      chips.push(chip(counts.ok + ' in Ordnung', counts.fail + counts.warn === 0 && x.up ? 'ok' : ''));
      if (x.up && x.ms != null) chips.push(chip(Math.round(x.ms) + ' ms'));
      if (!x.up) chips.push(x.optional ? chip('aus oder nicht im ' + nw()) : chip('Agent nicht erreichbar', 'crit'));
      if (stale != null && stale > 90) chips.push(chip('Stand vor ' + dur(stale), 'warn'));
      return h('section', { class: 'hostc' }, h('div', { class: 'hostc-h' }, h('div', null, dot(x.up ? 'ok' : x.optional ? 'idle' : 'crit'), h('b', { text: x.name }), h('span', { class: 'dim', text: x.desc })), h('div', { class: 'tags' }, chips)),
        x.up ? (body.length ? body : h('p', { class: 'dim', text: 'Keine Einträge.' }))
          : h('p', { class: 'dim', text: x.optional ? 'Dieser Rechner ist aus oder nicht im ' + nw() + '. Sobald er wieder da ist, meldet er sich selbst.' : 'Der Agent dieses Rechners antwortet nicht. Läuft der Rechner, und ist der ops-agent gestartet?' }));
    }).filter(Boolean);
    return { icon: 'server', hue: 160, title: 'Betrieb', sub: s.ok + ' von ' + active + ' Dingen gesund' + (s.fail ? ' · ' + s.fail + ' gestört' : '') + (s.warn ? ' · ' + s.warn + ' mit Hinweis' : '') + (s.unknown ? ' · ' + s.unknown + ' unbekannt' : '') + (s.off ? ' · ' + s.off + ' pausiert' : ''),
      body: [h('div', { class: 'kpi-row' }, kp),
        h('div', { class: 'fbar' }, h('div', { class: 'seg' }, hostOpts.map(function (o) { return h('button', { class: 'seg-b' + (st.host === o[0] ? ' on' : ''), type: 'button', onclick: function () { st.host = o[0]; rerenderSheet(); } }, o[1]); })),
          searchBox(st.q, 'Dienst, Aufgabe oder Rechner suchen …', function (q) { st.q = q; rerenderSheet(); })),
        nexts.length ? h('section', { class: 'hostc' }, h('div', { class: 'sub', text: 'Nächste Läufe' }), h('div', { class: 'nexts' }, nexts.map(function (x) {
          return h('div', { class: 'nx' }, h('time', { text: clockLabel(x.ts) }), h('span', null, x.name, ' ', h('small', { class: 'dim', text: x.host })), h('span', { class: 'dim', text: 'in ' + dur(x.ts - now) }));
        }))) : null,
        cards.length ? cards : h('div', { class: 'empty' }, h('b', { text: 'Keine Treffer' }), h('span', { text: 'Filter oder Suche zurücksetzen.' })),
        h('div', { class: 'small dim', text: 'Stand ' + new Date((d.ts || now) * 1000).toLocaleTimeString('de-DE') + ' · erneuert sich alle 15 Sekunden · Quelle: Messagenten der Rechner' })] };
  }

  /* Angriffsfläche: Soll-Ist und Anmeldeprüfung (exposure.py), Teil des Heimnetz-Fensters */
  var EXP_LABEL = { anmeldung: 'geschützt', offen: 'bewusst offen', aus: 'abgeschaltet', dienst: 'nicht prüfbar', schluessel: 'nicht prüfbar' };
  function expLabel(s) {
    if (s.status === 'abweichung') return s.ist === 'einrichtung_offen' ? 'Einrichtung offen' : s.soll === 'aus' ? 'läuft' : 'ohne Anmeldung';
    if (s.status === 'unklar') return 'unklar';
    if (s.status === 'fehlt') return 'antwortet nicht';
    if (s.status === 'ungeprueft') return 'nicht prüfbar';
    return EXP_LABEL[s.soll] || 'in Ordnung';
  }
  function sheetExposure(ex, kp) {
    if (!ex || ex.aus) return null;
    var S = ex.summe, open = S.ohne_anmeldung + S.einrichtung_offen, now = Date.now() / 1000;
    var RANK = { abweichung: 0, unklar: 1, fehlt: 2, ok: 3, ungeprueft: 4 };
    var devs = ex.geraete.map(function (g) {
      var bad = g.dienste.filter(function (s) { return s.status === 'abweichung'; }).length + g.unerwartet.length;
      return { g: g, bad: bad };
    }).sort(function (a, b) { return (b.bad - a.bad) || (a.g.ip < b.g.ip ? -1 : 1); });
    var cards = devs.map(function (x) {
      var g = x.g, rows = g.dienste.slice().sort(function (a, b) { return (RANK[a.status] - RANK[b.status]) || (a.port - b.port); }).map(function (s) {
        var cls = s.status === 'abweichung' ? (s.bekannt ? 'warn' : 'bad') : s.status === 'ok' ? 'ok' : 'idle';
        var sub = 'Soll: ' + s.soll_text + (s.beleg ? ' · ' + s.beleg : '') + (s.bekannt ? ' · bekannt: ' + s.bekannt : '') + (s.status === 'ok' && s.grund ? ' · ' + s.grund : '') + (s.status === 'ungeprueft' && s.grund ? ' · ' + s.grund : '');
        return h('div', { class: 'row' }, dot(cls), h('div', { class: 'grow' }, h('b', { text: s.name + ' (' + s.port + ')' }), h('span', { text: sub })), h('span', { class: 'lvl', text: expLabel(s) }));
      });
      g.unerwartet.forEach(function (p) {
        rows.unshift(h('div', { class: 'row' }, dot('warn'), h('div', { class: 'grow' }, h('b', { text: 'Port ' + p }), h('span', { text: 'Steht nicht in der Soll-Liste dieses Geräts' })), h('span', { class: 'lvl', text: 'unerwartet' })));
      });
      return h('section', { class: 'hostc' }, h('div', { class: 'hostc-h' }, h('div', null, dot(x.bad ? 'warn' : 'ok'), h('b', { text: g.name }), h('span', { class: 'dim', text: g.ip })),
        h('div', { class: 'tags' }, x.bad ? chip(x.bad + (x.bad === 1 ? ' Abweichung' : ' Abweichungen'), 'warn') : chip('wie vorgesehen', 'ok'))), h('div', { class: 'list' }, rows));
    });
    var st = SHEET.st.net, isOpen = st.exp == null ? !!(open || S.unerwartet) : st.exp;   // Auf-/Zuklappen bleibt beim Neuzeichnen erhalten
    return h('details', { class: 'more', open: isOpen ? '' : null, ontoggle: function (ev) { st.exp = ev.target.open; } },
      h('summary', null, 'Angriffsfläche: ' + (open ? open + (open === 1 ? ' Dienst ohne Anmeldung' : ' Dienste ohne Anmeldung') : 'kein Dienst ohne Anmeldung') + ' · ' + S.geschuetzt + ' geschützt · ' + S.bewusst_offen + ' bewusst offen'),
      h('div', { class: 'stack' },
        h('div', { class: 'kpi-row' }, kp('Ohne Anmeldung', String(open), open ? 'warn' : ''), kp('Bekannte Abweichungen', String(S.bekannte_abweichungen)), kp('Geschützt', String(S.geschuetzt)), kp('Bewusst offen', String(S.bewusst_offen)),
          kp('Unklar', String(S.unklar)), kp('Unerwartet', String(S.unerwartet), S.unerwartet ? 'warn' : '')),
        ex.fehler && ex.fehler.length ? h('div', { class: 'form-hint', text: 'Soll-Liste: ' + ex.fehler.join('; ') }) : null,
        cards,
        h('div', { class: 'small dim', text: 'Soll-Liste vom ' + (ex.stand_soll || '?') + ' (core/soll.json). Geprüft wird alle ' + Math.round(ex.intervall_s / 60) + ' Minuten mit einem einzigen GET ohne Zugangsdaten, nur lesend, von der NAS aus' + (ex.geprueft ? '; letzte Prüfung vor ' + dur(now - ex.geprueft) : '; die erste Prüfung läuft noch') + '. „Unklar“ heißt: die Antwort ließ sich nicht eindeutig einordnen, das gibt keine Meldung. Dienste, die nur die NAS abfragen darf, sehen von der NAS aus offen aus und werden deshalb nicht geprüft.' })));
  }

  /* Heimnetz: alle Geräte mit Zustand, Ports und Bestätigung */
  function sheetNet(d) {
    var st = SHEET.st.net, now = Date.now() / 1000, devs = d.devices.slice();
    var unknown = function (x) { return x.alive && !x.known && !x.ignored; };
    var counts = { all: devs.length, alive: devs.filter(function (x) { return x.alive; }).length, unknown: devs.filter(unknown).length, offline: devs.filter(function (x) { return !x.alive; }).length,
      ports: devs.filter(function (x) { return x.ports.some(function (p) { return p.state === 'neu'; }); }).length };
    var FILTERS = [['all', 'Alle'], ['alive', 'Aktiv'], ['unknown', 'Unbekannt'], ['offline', 'Offline'], ['ports', 'Neue Ports']];
    var list = devs.filter(function (x) {
      if (st.filter === 'alive' && !x.alive) return false;
      if (st.filter === 'unknown' && !unknown(x)) return false;
      if (st.filter === 'offline' && x.alive) return false;
      if (st.filter === 'ports' && !x.ports.some(function (p) { return p.state === 'neu'; })) return false;
      return !st.q || (x.name + ' ' + x.ip + ' ' + x.mac + ' ' + x.vendor + ' ' + x.role + ' ' + x.ports.map(function (p) { return p.port + ' ' + p.name; }).join(' ')).toLowerCase().indexOf(st.q) >= 0;
    });
    var ipn = function (ip) { return ip ? ip.split('.').reduce(function (a, b) { return a * 256 + Number(b); }, 0) : 0; };
    list.sort(function (a, b) { return (unknown(b) - unknown(a)) || (b.alive - a.alive) || (a.alive ? ipn(a.ip) - ipn(b.ip) : (b.last_seen || 0) - (a.last_seen || 0)); });
    var scanAge = d.scan && d.scan.ts ? now - d.scan.ts : null, portAge = d.scan && d.scan.ports_ts ? now - d.scan.ports_ts : null;
    var kp = function (label, val, cls) { return h('div', { class: 'kpi-b static' + (cls ? ' ' + cls : '') }, h('span', { text: label }), h('b', { text: val })); };
    var card = function (x) {
      var st2 = x.ignored ? chip('ignoriert') : x.known ? chip('bekannt', 'ok') : chip('unbekannt', 'warn');
      var meta = [x.ip || 'ohne Adresse', x.mac, x.private ? 'private MAC' : '', x.vendor, x.first_seen ? 'erstmals vor ' + dur(now - x.first_seen) : ''].filter(Boolean).join(' · ');
      return h('article', { class: 'dcard' + (x.alive ? '' : ' off') + (unknown(x) ? ' unk' : '') },
        h('div', { class: 'dc-h' }, isq(DEVICON2[x.kind] || 'dot', 190, true), h('div', { class: 'grow' }, h('b', { text: x.name }), h('span', { text: (x.role ? x.role + ' · ' : '') + meta })),
          h('div', { class: 'tags' }, x.alive ? chip('aktiv', 'ok') : chip('zuletzt vor ' + dur(now - (x.last_seen || now))), st2)),
        x.ports.length ? h('div', { class: 'pchips' }, x.ports.map(function (p) {
          var cls = 'pchip' + (p.state === 'neu' ? ' new' : '') + (p.risky ? ' risky' : ''), tip = p.port + ' ' + p.name + (p.state === 'basis' ? ' · in der Basislinie' : p.state === 'neu' ? ' · NEU gegenüber der Basislinie' : ' · keine Basislinie (unbekanntes Gerät)') + (p.watched ? ' · wird überwacht' : p.covered ? ' · wird bereits geprüft' : '') + (p.risky ? ' · sicherheitsrelevant' : '');
          var inner = [h('b', { text: String(p.port) }), h('span', { text: p.name })];
          if (p.watched || p.covered) inner.push(icon('eye', 'sm'));
          return p.state === 'neu' ? h('button', { class: cls, type: 'button', title: tip + ' – klicken zum Bestätigen', onclick: function () { sheetPost('port_ack', { ip: x.ip, port: p.port }).then(function () { toast('Port als bekannt bestätigt'); }); } }, inner) : h('span', { class: cls, title: tip }, inner);
        })) : null,
        unknown(x) ? h('div', { class: 'dc-a' }, h('button', { class: 'btn sm primary', type: 'button', onclick: function () { sheetPost('dev_ack', { mac: x.mac }); } }, icon('check'), 'Bekannt'),
          h('button', { class: 'btn sm', type: 'button', onclick: function () { sheetPost('dev_ignore', { mac: x.mac }); } }, 'Ignorieren')) : null);
    };
    return { icon: 'radar', hue: 190, title: 'Heimnetz', sub: counts.alive + ' Geräte aktiv · ' + counts.unknown + ' unbekannt · ' + d.open_ports + ' offene Ports bekannter Geräte',
      body: [h('div', { class: 'kpi-row' }, kp('Geräte aktiv', String(counts.alive)), kp('Unbekannt', String(counts.unknown), counts.unknown ? 'warn' : ''), kp('Offene Ports', String(d.open_ports)),
        kp('Neue Ports', String(d.new_ports), d.new_ports ? 'warn' : ''), kp('Letzter Scan', scanAge != null ? 'vor ' + dur(scanAge) : '–', scanAge != null && scanAge > 900 ? 'warn' : ''),
        kp('FRITZ!Box-Liste', d.fritz.ok ? d.fritz.entries + ' Einträge' : 'nicht lesbar', d.fritz.ok ? '' : 'warn')),
        sheetExposure(d.exposure, kp),
        h('div', { class: 'fbar' }, h('div', { class: 'seg' }, FILTERS.map(function (f) { return h('button', { class: 'seg-b' + (st.filter === f[0] ? ' on' : ''), type: 'button', onclick: function () { st.filter = f[0]; rerenderSheet(); } }, f[1], h('small', { text: String(counts[f[0] === 'alive' ? 'alive' : f[0]]) })); })),
          searchBox(st.q, 'Gerät, Adresse, Hersteller oder Port suchen …', function (q) { st.q = q; rerenderSheet(); })),
        list.length ? h('div', { class: 'dgrid' }, list.map(card)) : h('div', { class: 'empty' }, h('b', { text: 'Keine Treffer' }), h('span', { text: 'Filter oder Suche zurücksetzen.' })),
        h('div', { class: 'small dim', text: 'Der Scanner prüft alle 2 Minuten, wer im Heimnetz ist, und alle 30 Minuten 53 feste Ports (nur Verbindungsaufbau, keine Anmeldung)' + (portAge != null ? '. Letzter Port-Durchlauf vor ' + dur(portAge) : '') + '. Die Basislinie der Ports wurde in den ersten drei Durchläufen gelernt; ein Klick auf einen neuen Port bestätigt ihn.' })] };
  }


  /* ── Kleiner Dialog: Notiz anlegen ────────────────────────── */
  function openDlg(title, kids) {
    var dlg = $('dlg'), body = $('dlg-body');
    $('dlg-title').textContent = title;
    body.replaceChildren.apply(body, kids);
    if (dlg.showModal) { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute('open', '');
  }
  function closeDlg() { var d = $('dlg'); if (d.close) d.close(); else d.removeAttribute('open'); }
  function openNote(ctx) {
    var sel = h('select', { id: 'nt-sub', class: 'inp' }, ctx.opts.map(function (o) { return h('option', { value: o[0], text: o[1] }); }));
    sel.value = ctx.subject;
    var nm = h('input', { id: 'nt-name', class: 'inp', type: 'text', maxlength: '40', placeholder: 'z. B. MacBook', autocomplete: 'off' });
    nm.hidden = sel.value !== 'name:';
    var tx = h('textarea', { id: 'nt-text', class: 'inp', rows: '3', maxlength: '240', placeholder: 'Was soll die KI wissen? Zum Beispiel: Das MacBook wird abends zugeklappt.' });
    var err = h('div', { class: 'form-err', hidden: true });
    var hint = h('div', { class: 'form-hint', hidden: true, text: 'Das klingt nach einer Anzeigeregel. Notizen steuern die Anzeige nicht, sie sind nur Wissen für die KI. Zum Ausblenden: an der Meldung „Zurückstellen“ oder „Nur 1× pro Woche zeigen“ wählen.' });
    tx.addEventListener('input', function () { hint.hidden = !/anzeig|ausblend|nicht mehr (melden|zeigen)|nur (einmal|alle)|stumm|ignorier|verstecken/i.test(tx.value); });
    sel.addEventListener('change', function () { nm.hidden = sel.value !== 'name:'; });
    function save() {
      var subject = sel.value === 'name:' ? 'name:' + nm.value.trim() : sel.value, text = tx.value.trim();
      err.hidden = true;
      send('note_add', { subject: subject, text: text }).then(function (r) {
        if (r.ok) { closeDlg(); toast('Notiz gespeichert. Die KI berücksichtigt sie ab dem nächsten Urteil.'); load(); }
        else { err.textContent = r.error || 'Nicht gespeichert'; err.hidden = false; }
      }).catch(function () { err.textContent = 'Keine Verbindung zum Kern'; err.hidden = false; });
    }
    openDlg('Notiz für die KI', [h('div', { class: 'form' },
      h('p', { class: 'dim small', text: 'Notizen sind Tatsachen über Ihr Netz, keine Befehle. Sie helfen der KI beim Einordnen, können aber keine Störung wegreden: der Mindestgrad aus den Regeln bleibt.' }),
      h('label', null, 'Gilt für', sel, nm), h('label', null, 'Notiz', tx), hint, err,
      h('div', { class: 'acts-row' }, h('button', { class: 'btn primary', type: 'button', onclick: save }, icon('check'), 'Notiz speichern'), h('button', { class: 'btn', type: 'button', onclick: closeDlg }, 'Abbrechen')))]);
    setTimeout(function () { tx.focus(); }, 30);
  }

  /* ── Große Ansichten ohne Dauer-Aktualisierung: Fragen, Bericht, Wirkung ── */
  function showSheet(kind, r) {
    var dlg = $('sheet');
    sheetMode(kind);
    clearInterval(SHEET.timer); SHEET.kind = kind;
    if (kind !== 'karte') destroyKarte();
    paintSheet(r);
    if (dlg.showModal) { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute('open', '');
  }
  var ASK = { hist: [], busy: false, pending: null };
  var EXAMPLES = ['Was war in den letzten 24 Stunden auffällig?', 'Warum war die NAS zwischendurch langsam?', 'Wie war das Internet in dieser Woche?',
    'Wann ist das MacBook üblicherweise im Netz?', 'Gab es Vorfälle in der Nacht?', 'Welche Notizen und Regeln gelten gerade?'];
  function askOut() {
    var out = $('ask-out');
    if (!out) return;
    var kids = [];
    if (ASK.pending) kids.push(h('div', { class: 'ask-item' }, h('p', { class: 'q', text: ASK.pending }), h('p', { class: 'dim', text: 'Das Modell schlägt nach … das dauert bis zu einer Minute.' })));
    ASK.hist.forEach(function (it) {
      var steps = it.steps && it.steps.length ? h('details', { class: 'steps' }, h('summary', { text: 'Nachgeschlagen (' + plural(it.steps.length, 'Schritt', 'Schritte') + ', ' + (it.ms / 1000).toFixed(0) + ' s)' }),
        it.steps.map(function (s) { return h('div', { class: 'step' }, h('code', { text: s.werkzeug + '(' + [s.suche, s.stunden ? s.stunden + ' Std.' : ''].filter(Boolean).join(', ') + ')' }), h('div', { class: 'dim', text: s.ergebnis })); })) : null;
      if (it.err) kids.push(h('div', { class: 'ask-item err' }, h('p', { class: 'q', text: it.q }), h('p', { text: it.err })));
      else kids.push(h('div', { class: 'ask-item' }, h('p', { class: 'q', text: it.q }), (it.a || '').split('\n').map(function (p) { return h('p', { text: p }); }), steps));
    });
    if (!kids.length) kids.push(h('div', { class: 'empty' }, h('span', { class: 'isq' }, icon('chat')), h('b', { text: 'Fragen Sie das Lagebild' }),
      h('span', { text: 'Das Modell schlägt selbst in Verlauf, Meldungen, Geräten und Notizen nach und antwortet nur mit dem, was es dort findet.' })));
    out.replaceChildren.apply(out, kids);
  }
  function askGo(text) {
    var input = $('ask-q'), q = (text || (input && input.value) || '').trim();
    if (ASK.busy || q.length < 3) return;
    if (input) input.value = '';
    ASK.busy = true; ASK.pending = q; askOut();
    api('api/frage', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Lagebild': '1' }, body: JSON.stringify({ frage: q }) }).then(function (r) {
      ASK.hist.unshift(r.ok ? { q: q, a: r.antwort, steps: r.schritte, ms: r.ms } : { q: q, err: r.error || 'Keine Antwort' });
    }).catch(function () { ASK.hist.unshift({ q: q, err: 'Keine Verbindung zum Kern.' }); }).then(function () {
      ASK.busy = false; ASK.pending = null; ASK.hist = ASK.hist.slice(0, 8); askOut();
    });
  }
  function openAsk() {
    var input = h('input', { id: 'ask-q', class: 'inp', type: 'text', maxlength: '400', autocomplete: 'off', placeholder: 'Frage stellen …', 'aria-label': 'Frage an das Lagebild' });
    input.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); askGo(); } });
    showSheet('ask', { icon: 'chat', hue: 285, title: 'Fragen an das Lagebild', sub: 'Das Modell kann nur lesen: Verlauf, Meldungen, Geräte, Notizen, Berichte.',
      body: [h('div', { class: 'ask-form' }, input, h('button', { class: 'btn primary', type: 'button', onclick: function () { askGo(); } }, icon('send'), 'Fragen')),
        h('div', { class: 'ask-chips' }, EXAMPLES.map(function (e) { return h('button', { class: 'chip', type: 'button', onclick: function () { askGo(e); } }, e); })),
        h('div', { id: 'ask-out', class: 'ask-out' })] });
    askOut();
    setTimeout(function () { input.focus(); }, 40);
  }

  function openBericht(id) {
    showSheet('bericht', { icon: 'list', hue: 255, title: 'Tagesbericht', sub: 'lädt …', body: [h('p', { class: 'dim', text: 'lädt …' })] });
    Promise.all([api('api/bericht' + (id ? '?id=' + id : '')), api('api/berichte')]).then(function (r) {
      if (SHEET.kind !== 'bericht') return;
      var rep = r[0], list = (r[1] || []).filter(function (x) { return x.ok; }), o = rep && rep.output;
      var busy = !!(state.view && state.view.bericht && state.view.bericht.busy);
      var body = [h('div', { class: 'acts-row' }, h('button', { class: 'btn sm', type: 'button', disabled: busy, onclick: function () {
        state.repWait = state.view && state.view.bericht && state.view.bericht.last ? state.view.bericht.last.id : 0;
        post('bericht_jetzt').then(function () { toast('Bericht wird erstellt, das dauert etwa eine halbe Minute'); openBericht(id); });
      } }, icon('refresh'), busy ? 'wird erstellt …' : 'Jetzt neuen Bericht erstellen'))];
      if (!o) body.push(h('div', { class: 'empty' }, h('b', { text: 'Noch kein Bericht' }), h('span', { text: 'Der erste entsteht um 07:00 Uhr, oder jetzt auf Knopfdruck.' })));
      else {
        body.push(h('section', { class: 'hostc' }, h('h3', { class: 'rep-t', text: o.titel }), h('p', { class: 'rep-s', text: o.zusammenfassung })));
        body.push(h('section', { class: 'hostc' }, h('div', { class: 'sub', text: 'Vorfälle' }), o.vorfaelle.length ? h('div', { class: 'stack' }, o.vorfaelle.map(function (v) {
          return h('div', { class: 'issue ' + (v.status === 'offen' ? 'warn' : '') }, dot(v.status === 'offen' ? 'warn' : v.status === 'behoben' ? 'ok' : 'hint'),
            h('div', null, h('b', { text: v.titel }), h('span', { text: 'Ursache: ' + v.ursache }), h('span', { text: [v.dauer ? 'Dauer: ' + v.dauer : '', v.status].filter(Boolean).join(' · ') })));
        })) : h('p', { class: 'dim small', text: 'Keine Vorfälle im Berichtszeitraum.' })));
        if (o.auffaellig.length) body.push(h('section', { class: 'hostc' }, h('div', { class: 'sub', text: 'Auffällig' }), h('ul', { class: 'fazit' }, o.auffaellig.map(function (t) { return h('li', { text: t }); }))));
        if (o.empfehlungen.length) body.push(h('section', { class: 'hostc' }, h('div', { class: 'sub', text: 'Empfehlungen' }), h('ul', { class: 'fazit' }, o.empfehlungen.map(function (t) { return h('li', { text: t }); }))));
      }
      if (list.length > 1) body.push(h('section', { class: 'hostc' }, h('div', { class: 'sub', text: 'Ältere Berichte' }), h('div', { class: 'tags' }, list.slice(0, 20).map(function (x) {
        return h('button', { class: 'chip' + (rep && x.id === rep.id ? ' ki' : ''), type: 'button', onclick: function () { openBericht(x.id); } }, ddmm(x.ts) + ' ' + hhmm(x.ts) + (x.kind === 'manuell' ? ' · manuell' : ''));
      }))));
      body.push(h('div', { class: 'small dim', text: 'Vorfälle werden aus Zustandswechseln gebündelt, die zeitlich zusammenhängen. Die Ursache ist eine Vermutung des Modells, soweit sie nicht aus den Daten folgt.' }));
      if (rep && rep.id && !id) markRepSeen(rep.id);
      paintSheet({ icon: 'list', hue: 255, title: 'Tagesbericht', sub: rep && rep.ts ? new Date(rep.ts * 1000).toLocaleString('de-DE') + (rep.kind === 'manuell' ? ' · auf Knopfdruck' : ' · automatisch') : '', body: body });
    }).catch(function () { if (SHEET.kind === 'bericht') $('sheet-body').replaceChildren(h('p', { text: 'Bericht nicht lesbar.' })); });
  }

  function openWirkung() {
    showSheet('wirkung', { icon: 'activity', hue: 255, title: 'Wirkung der KI', sub: 'lädt …', body: [h('p', { class: 'dim', text: 'lädt …' })] });
    api('api/wirkung').then(function (w) {
      if (SHEET.kind !== 'wirkung') return;
      var k = w.kpi, pct = function (x) { return x == null ? '–' : x + ' %'; };
      var box = function (label, val, cls) { return h('div', { class: 'kpi-b static' + (cls ? ' ' + cls : '') }, h('span', { text: label }), h('b', { text: val })); };
      var cols = ['Tag', 'Urteile', 'Lage gleich', 'Anhebungen', 'Vorschläge', 'Entscheidungen', 'Fragen', 'Wechsel'];
      var cells = cols.map(function (c) { return h('div', { class: 'th', text: c }); });
      w.tage_liste.slice().reverse().forEach(function (d) {
        var dec = Object.keys(d.entscheidungen || {}).reduce(function (a, x) { return a + d.entscheidungen[x]; }, 0);
        [d.day.slice(8) + '.' + d.day.slice(5, 7) + '.', d.urteile, d.paare ? Math.round(100 * d.gleicher_titel / d.paare) + ' %' : '–', d.anhebungen, d.vorschlaege, dec, d.fragen, d.wechsel].forEach(function (c) { cells.push(h('div', { text: String(c) })); });
      });
      paintSheet({ icon: 'activity', hue: 255, title: 'Wirkung der KI', sub: k.tage + (k.tage === 1 ? ' Tag' : ' Tage') + ' Datenbasis · ' + k.urteile + ' Urteile',
        body: [h('div', { class: 'kpi-row' }, box('Lage bleibt gleich', pct(k.stabilitaet_pct)), box('Eigene Anhebungen', String(k.anhebungen)),
          box('Vorschläge angenommen', k.angenommen + ' von ' + (k.angenommen + k.verworfen)), box('Regeln übernommen', String(k.regeln_angenommen)),
          box('Fragen beantwortet', k.fragen_ok + ' von ' + k.fragen), box('Berichte', String(k.berichte)), box('Ausfälle des Modells', pct(k.fehlerquote_pct), k.fehlerquote_pct ? 'warn' : '')),
          h('section', { class: 'hostc' }, h('div', { class: 'sub', text: 'Einordnung (ehrlich gezählt)' }), h('ul', { class: 'fazit' }, w.fazit.map(function (t) { return h('li', { text: t }); }))),
          h('section', { class: 'hostc' }, h('div', { class: 'sub', text: 'Letzte Tage' }), h('div', { class: 'tbl-wrap' }, h('div', { class: 'tbl' }, cells))),
          h('div', { class: 'small dim', text: 'Die Kennzahlen kommen aus den aufgezeichneten Urteilen, Entscheidungen, Fragen und Berichten und werden stündlich aktualisiert. Sie messen, ob die KI den Betrieb ruhiger und treffsicherer macht, nicht, wie klug sie klingt.' })] });
    }).catch(function () { if (SHEET.kind === 'wirkung') $('sheet-body').replaceChildren(h('p', { text: 'Daten nicht lesbar.' })); });
  }

  /* ── Sicherheit (Wächter): Lücken in Software und Geräten, Gutachten, Bestätigungen ── */
  var SEC = { open: {}, last: '' };
  var SEC_ACT = { haltemarkierung: 'Haltemarkierung klären, dann updaten', update: 'Update einspielen', isolieren: 'Vom Netz trennen', ersetzen: 'Auf unterstützte Version wechseln', beobachten: 'Beobachten', konfiguration: 'Einstellung ändern', nichts: 'Nichts zu tun', ugos_warten: 'Auf das nächste UGOS-Update warten' };
  var SEC_VERDICT = { ja: 'Betrifft den Betrieb', wahrscheinlich_nein: 'Wahrscheinlich nicht betroffen', unklar: 'Betroffenheit unklar' };
  var SEC_SEV = { crit: 'Kritisch', warn: 'Warnung', hint: 'Hinweis' };
  function secCounts(v) {   // offene Befunde des Wächters aus der Gesamtansicht (bestätigte gelten dort als in Ordnung und fehlen)
    var c = { crit: 0, warn: 0 };
    ((v && v.facts) || []).forEach(function (f) { if (f.group === 'Sicherheit') { if (f.final === 'crit') c.crit++; else if (f.final === 'warn') c.warn++; } });
    return c;
  }
  function secNext(gt) {   // Restzeit bis zur nächsten automatischen Sicherheitsprüfung
    if (!gt) return '–';
    if (gt.laeuft) return 'läuft';
    var s = gt.naechster_in_s;
    return s == null ? '–' : (s < 90 ? s + ' s' : Math.round(s / 60) + ' Min.');
  }
  function secRunTip(gt) {
    var iv = gt && gt.intervall_s ? ' Automatisch läuft sie alle ' + Math.round(gt.intervall_s / 60) + ' Minuten.' : '';
    return 'Sicherheitsprüfung jetzt neu durchführen: ' + (gt && gt.live ? 'liest vorher die Pakete und Container der Rechner live, holt' : 'holt') + ' die Liste ausgenutzter Lücken (CISA) und die BSI-Meldungen frisch' + (gt && gt.live ? '.' : ' und gleicht sie mit der letzten Bestandsaufnahme der Rechner ab.') + iv;
  }
  function runSecurityCheck() {   // Knopf auf der Startseite und im Sicherheitsfenster
    return send('guard_refresh').then(function (r) {
      toast(r.ok ? 'Sicherheitsprüfung gestartet, dauert etwa eine bis drei Minuten' : 'Nicht möglich: ' + (r.error || 'unbekannt'));
      if (SHEET.kind === 'sicherheit') loadSicherheit();
      return load();
    }).catch(function () { toast('Aktion fehlgeschlagen'); });
  }
  function secBadge(v) {
    var c = secCounts(v);
    if (c.crit) return h('span', { class: 'btn-badge crit' }, String(c.crit));
    return c.warn ? h('span', { class: 'btn-badge warn' }, String(c.warn)) : null;
  }
  /* ── Beheben lassen (Stufe 1: Qwen prüft und plant, es wird nichts verändert) ── */
  var WA_EMP = { jetzt_moeglich: ['jetzt möglich', 'ok'], mit_vorbereitung: ['nur mit Vorbereitung', 'warn'], nicht_empfohlen: ['nicht empfohlen', 'crit'] };
  var WA_RISK = { niedrig: 'ok', mittel: 'warn', hoch: 'crit' };
  var WA_CAT = { kernel: 'Kernel', treiber: 'NVIDIA-Treiber', container: 'Container-Laufzeit', dgx: 'DGX OS', gpu_sonst: 'NVIDIA/CUDA sonst', boot: 'Boot', system: 'System', desktop: 'Desktop', java: 'Java', sonstige: 'Sonstige' };
  function wartungStart(b) {
    var ok = window.confirm('Lücke beheben lassen?\n\n' + b.titel + '\n\nQwen prüft jetzt, ob und wie sich das auf diesem Rechner schließen lässt. Dabei wird nur gelesen (Paketsimulation, Haltemarkierungen, laufende Dienste, Platten). Es wird nichts installiert, geändert oder neu gestartet. Eine Änderung bräuchte später eine zweite, ausdrückliche Freigabe von Ihnen.');
    if (!ok) return;
    post('wartung_auftrag', { id: b.id }).then(function () { toast('Prüfung angelegt, das dauert etwa eine halbe Minute'); loadSicherheit(); });
  }
  function wartungList(title, items, cls) {
    return items && items.length ? h('div', null, h('div', { class: 'wa-t', text: title }), h('ul', { class: 'fazit' + (cls ? ' ' + cls : '') }, items.map(function (x) { return h('li', { text: x }); }))) : null;
  }
  function wartungPlan(a) {
    var p = a.plan, m = p.modell, r = p.regeln, z = p.ziel, fl = p.faktenlage, emp = WA_EMP[m.empfehlung] || ['unklar', ''];
    var kids = [];
    kids.push(h('div', { class: 'sec-c' }, chip(emp[0], emp[1]), chip('Risiko ' + m.risiko, WA_RISK[m.risiko] || ''), chip(r.neustart ? 'Neustart nötig' : 'kein Neustart nötig', r.neustart ? 'warn' : 'ok'),
      m.dauer_minuten ? chip('Dienste etwa ' + m.dauer_minuten + ' Min. unterbrochen', 'warn') : null, a.veraltet ? chip('veraltet: Prüfung wiederholen', 'warn') : chip('geprüft vor ' + dur((a.alter_h || 0) * 3600), '')));
    if (z.erreicht === false) kids.push(h('div', { class: 'wa-warn' }, icon('alert'), h('div', null, h('b', { text: 'Das Ziel wird mit diesem Ablauf nicht erreicht' }), h('span', { text: z.grund + (z.behoben_in ? ' (Fix: ' + z.behoben_in + ')' : '') }))));
    if (r.sperren.length) kids.push(h('div', { class: 'wa-warn crit' }, icon('xcircle'), h('div', null, h('b', { text: 'Gesperrt' }), h('span', { text: r.sperren.join(' · ') }))));
    kids.push(h('p', { class: 'wa-sum', text: m.zusammenfassung }));
    var cats = Object.keys(fl.kategorien || {}).map(function (k) { return chip(fl.kategorien[k] + ' ' + (WA_CAT[k] || k), ''); });
    var s = fl.summe || {};
    kids.push(h('div', null, h('div', { class: 'wa-t', text: 'Was die Prüfung ergab (gemessen, nicht geschätzt)' }),
      h('p', { class: 'small', text: [s.aktualisiert + ' Pakete werden aktualisiert (davon ' + fl.sicherheit + ' Sicherheitsupdates)', s.neu + ' neu', s.entfernt + ' entfernt', s.nicht_aktualisiert + ' nicht aktualisiert',
        fl.gehalten.length ? fl.gehalten.length + ' auf hold' : '', 'Kernel ' + (fl.laufender_kernel || '?') + (fl.weitere_kernel.length ? ' (zweiter installiert: ' + fl.weitere_kernel.join(', ') + ')' : ''),
        fl.container + ' Container laufen' + (fl.live_restore === 'true' ? ' (live-restore an)' : ' (live-restore aus)'), fl.gpu_prozesse.length ? 'GPU: ' + fl.gpu_prozesse.join(', ') : '', fl.frei_gb_root != null ? fl.frei_gb_root + ' GB frei auf /' : '',
        fl.paketlisten_alter_h != null ? 'Paketlisten ' + Math.round(fl.paketlisten_alter_h) + ' Std. alt' : ''].filter(Boolean).join(' · ') }),
      h('div', { class: 'tags' }, cats)));
    kids.push(wartungList('Hinweise aus den festen Regeln', r.hinweise));
    kids.push(wartungList('Gründe für das Risiko (fest)', r.gruende));
    if (m.risiken.length) kids.push(wartungList('Risiken laut Qwen', m.risiken.map(function (x) { return x.was + (x.warum ? ': ' + x.warum : ''); })));
    kids.push(wartungList('Vorbereitung laut Qwen', m.vorbereitung));
    kids.push(wartungList('Offene Fragen', m.offene_fragen));
    kids.push(h('div', null, h('div', { class: 'wa-t', text: 'Ablauf (Reihenfolge und Befehle legt das System fest, Qwen ergänzt nur Bemerkungen)' }),
      h('ol', { class: 'wa-steps' }, p.ablauf.map(function (x) {
        return h('li', null, h('span', { text: x.titel }), x.befehl ? h('code', { text: x.befehl }) : null, x.bemerkung ? h('small', { text: 'Qwen: ' + x.bemerkung }) : null);
      }))));
    kids.push(wartungList('Rückweg (belegt)', p.rueckfall));
    if (p.beanstandungen && p.beanstandungen.length) kids.push(h('details', { class: 'small dim' }, h('summary', { text: 'Was die Prüfung an Qwens Antwort korrigiert hat (' + p.beanstandungen.length + ')' }), h('ul', { class: 'fazit' }, p.beanstandungen.map(function (x) { return h('li', { text: x }); }))));
    kids.push(h('p', { class: 'small dim', text: p.grenze + ' Ausgeführt wird in dieser Stufe nichts; für die Ausführung käme später eine zweite, ausdrückliche Freigabe.' }));
    return kids;
  }
  function wartungBlock(b, wa, ag) {
    if (!b.wartung_moeglich && !wa) return null;
    var host = wa ? wa.host : null, agent = ag && Object.keys(ag).length ? ag : null;
    var head = h('div', { class: 'wa-h' }, icon('sparkles'), h('b', { text: 'Beheben lassen' }), h('span', { class: 'small dim', text: 'Stufe 1: Qwen prüft und plant, es wird nichts verändert' }));
    var kids = [head];
    if (!wa || wa.status === 'geschlossen') {
      var down = agent && Object.keys(agent).some(function (k) { return !agent[k].ok; });
      kids.push(h('p', { class: 'small', text: 'Mit Ihrer Bestätigung liest der Wartungs-Agent den Rechner (nur lesend) aus, und Qwen beurteilt, ob und wie sich diese Lücke schließen lässt, zum Beispiel ob alle Updates ohne Schaden einzuspielen sind.' }));
      if (down) kids.push(h('p', { class: 'small', text: 'Der Wartungs-Agent ist nicht erreichbar. Einrichten: sh wartung/einrichten.sh (Laptop, Git Bash).' }));
      kids.push(h('div', { class: 'acts-row' }, h('button', { class: 'btn sm primary', type: 'button', onclick: function () { wartungStart(b); } }, icon('sparkles'), 'Beheben lassen (prüfen und planen)')));
    } else if (wa.status === 'bestaetigt' || wa.status === 'prueft') {
      kids.push(h('p', { class: 'small', text: wa.status === 'prueft' ? 'Qwen prüft gerade … das dauert etwa eine halbe Minute.' : 'Der Auftrag steht in der Warteschlange.' }));
    } else if (wa.status === 'fehler') {
      kids.push(h('div', { class: 'wa-warn crit' }, icon('xcircle'), h('div', null, h('b', { text: 'Die Prüfung ist fehlgeschlagen' }), h('span', { text: wa.fehler || 'unbekannter Fehler' }))));
      kids.push(h('div', { class: 'acts-row' }, h('button', { class: 'btn sm', type: 'button', onclick: function () { post('wartung_wiederholen', { auftrag: wa.id }).then(loadSicherheit); } }, icon('refresh'), 'Prüfung wiederholen'),
        h('button', { class: 'btn sm', type: 'button', onclick: function () { post('wartung_schliessen', { auftrag: wa.id }).then(loadSicherheit); } }, 'Schließen')));
    } else if (wa.status === 'plan' && wa.plan) {
      kids = kids.concat(wartungPlan(wa));
      kids.push(h('div', { class: 'acts-row' }, h('button', { class: 'btn sm', type: 'button', onclick: function () { post('wartung_wiederholen', { auftrag: wa.id }).then(function () { toast('Prüfung wird wiederholt'); loadSicherheit(); }); } }, icon('refresh'), 'Prüfung wiederholen'),
        h('button', { class: 'btn sm', type: 'button', onclick: function () { post('wartung_schliessen', { auftrag: wa.id }).then(loadSicherheit); } }, 'Auftrag schließen')));
    }
    return h('div', { class: 'wa' }, kids.filter(Boolean));
  }

  function secFinding(b, wa, ag) {
    var l = b.llm, sev = b.acked ? 'ack' : b.floor, chips = [];
    if (b.kev) chips.push(chip('wird ausgenutzt', 'crit', 'alert'));
    if (b.epss != null) chips.push(chip('Ausnutzung ' + Math.round(b.epss * 100) + ' %', b.epss >= 0.5 ? 'warn' : ''));
    if (b.fixed) chips.push(chip('behoben in ' + b.fixed, 'ok'));
    else if (b.fix_available) chips.push(chip('Update verfügbar', 'ok'));
    else if (b.floor !== 'hint') chips.push(chip('kein Fix', 'warn'));
    chips.push(chip(SEC_ACT[b.aktion] || b.aktion, b.aktion === 'isolieren' ? 'crit' : ''));
    if (l) chips.push(chip(SEC_VERDICT[l.betroffen], l.betroffen === 'ja' ? 'warn' : l.betroffen === 'wahrscheinlich_nein' ? 'ok' : '', 'sparkles'));
    if (wa && wa.status !== 'geschlossen') chips.push(chip(wa.status === 'plan' ? 'Plan liegt vor' : wa.status === 'fehler' ? 'Prüfung fehlgeschlagen' : 'Qwen prüft', wa.status === 'fehler' ? 'crit' : 'ki', 'sparkles'));
    var body = [];
    if (l) {
      body.push(h('div', null, h('b', { text: 'Gutachten des Wächter-Modells: ' + SEC_VERDICT[l.betroffen] }), l.bedingung ? h('p', { class: 'small', text: 'Entscheidende Bedingung: ' + l.bedingung }) : null,
        l.widerlegt_durch ? h('p', { class: 'small', text: 'Widerlegt durch (geprüfte Tatsache): ' + l.widerlegt_durch }) : null,
        l.schritte && l.schritte.length ? h('ul', { class: 'fazit' }, l.schritte.map(function (s) { return h('li', { text: s }); })) : null,
        h('p', { class: 'small dim', text: 'Dringlichkeit ' + l.dringlichkeit + ' von 5 · Das Modell ordnet ein, die Einstufung bleibt unverändert.' })));
    }
    if (b.detail) body.push(h('p', { class: 'small', text: b.detail }));
    if (b.installed) body.push(h('p', { class: 'small', text: 'Installiert: ' + b.installed + (b.fixed ? ' · behoben in ' + b.fixed : '') }));
    if (b.images && b.images.length) body.push(h('p', { class: 'small', text: 'Betroffene Images: ' + b.images.join(', ') }));
    if (b.advisories && b.advisories.length) {
      body.push(h('div', { class: 'sec-adv' }, b.advisories.map(function (a) {
        var idn = a.url ? h('a', { href: a.url, target: '_blank', rel: 'noopener noreferrer', text: a.cve || a.id }) : h('b', { text: a.cve || a.id });
        return [idn, h('span', { text: [a.sev, a.patched ? 'behoben in ' + a.patched : '', a.summary].filter(Boolean).join(' · ') })];
      })));
      if (b.cves && b.cves.length > b.advisories.length) body.push(h('p', { class: 'small dim', text: '… und weitere (' + b.cves.length + ' Kennungen insgesamt)' }));
    }
    var wb = b.acked ? null : wartungBlock(b, wa, ag);
    if (wb) body.push(wb);
    var acts = [];
    if (b.acked) {
      body.push(h('p', { class: 'small', text: 'Von Ihnen als nicht betroffen bestätigt: ' + (b.ack_reason || '') }));
      acts.push(h('button', { class: 'btn sm', type: 'button', onclick: function () { post('guard_unack', { id: b.id }).then(loadSicherheit); } }, 'Bestätigung aufheben'));
    } else {
      if (b.ack_veraltet) body.push(h('p', { class: 'small', text: 'Ihre frühere Bestätigung gilt nicht mehr: Der Befund hat sich geändert (neue Version oder neue Lücken).' }));
      acts.push(h('button', { class: 'btn sm', type: 'button', title: 'Blendet den Befund aus, bis er sich ändert', onclick: function () {
        var r = window.prompt('Warum betrifft Sie das nicht? Der Grund wird gespeichert. Die Bestätigung gilt nur, bis sich der Befund ändert (neue Version, neue Lücken).', l && l.bedingung ? l.bedingung : '');
        if (r === null) return;
        post('guard_ack', { id: b.id, reason: r }).then(loadSicherheit);
      } }, icon('check'), 'Nicht betroffen bestätigen'));
    }
    body.push(h('div', { class: 'acts-row' }, acts));
    var det = h('details', { class: 'sec ' + sev, open: SEC.open[b.id] ? true : null, ontoggle: function (e) { SEC.open[b.id] = e.target.open; } },
      h('summary', null, dot(b.acked ? 'ok' : b.floor), h('div', { class: 'sec-t' }, h('b', { text: b.titel }),
        h('span', { text: [b.komp, 'seit ' + ago(b.first_seen), b.quelle].filter(Boolean).join(' · ') }), h('div', { class: 'sec-c' }, chips)), icon('chevr', 'chev')),
      h('div', { class: 'sec-b' }, body));
    return det;
  }
  function sheetSicherheit(d) {
    var body = [], now = Date.now() / 1000;
    if (d.aus) return { icon: 'shield', hue: 8, title: 'Sicherheit', sub: 'ausgeschaltet', body: [h('div', { class: 'empty' }, h('b', { text: 'Der Wächter ist ausgeschaltet' }))] };
    var z = d.zaehler, l = d.lauf || {}, WAD = d.wartung || { auftraege: [], agenten: {} }, WA = {}, AG = WAD.agenten || {};
    WAD.auftraege.forEach(function (a) { WA[a.befund] = a; });
    var kb = function (label, val, cls) { return h('div', { class: 'kpi-b static' + (cls ? ' ' + cls : '') }, h('span', { text: label }), h('b', { text: String(val) })); };
    body.push(h('div', { class: 'kpi-row' }, kb('Kritisch', z.crit, z.crit ? 'k-fail' : ''), kb('Warnungen', z.warn, z.warn ? 'k-warn' : ''), kb('Hinweise', z.hint), kb('Als nicht betroffen bestätigt', z.ack)));
    var status = [l.ts ? 'Letzte Prüfung vor ' + dur(now - l.ts) + (l.dauer_s != null ? ' (' + Math.round(l.dauer_s) + ' s)' : '') : 'Noch keine Prüfung abgeschlossen'];
    if (d.laeuft) status.push('läuft gerade …');
    var tk = d.takt || {};
    if (tk.intervall_s) status.push('Automatisch alle ' + Math.round(tk.intervall_s / 60) + ' Minuten' + (!d.laeuft && tk.naechster_in_s != null ? ', die nächste in etwa ' + dur(tk.naechster_in_s) : ''));
    var kevDate = d.kev_stand ? new Date(d.kev_stand) : null;
    if (kevDate && !isNaN(kevDate)) status.push('Liste ausgenutzter Lücken (CISA KEV) vom ' + kevDate.toLocaleDateString('de-DE'));
    var chips = [d.melder.aktiv ? chip('Telegram-Meldung aktiv', 'ok', 'send') : chip('Telegram nicht eingerichtet: keine Meldung aufs Handy', 'warn', 'alert')];
    (d.inventar || []).forEach(function (i) {
      var bad = i.live && !i.live.ok;
      chips.push(chip(i.host + ': Bestandsaufnahme vor ' + dur(i.alter_s) + (bad ? ' (Live-Abruf fehlgeschlagen: ' + i.live.fehler + ')' : i.live ? ' (live)' : ''),
        bad || i.alter_s > 30 * 86400 ? 'warn' : i.alter_s > 14 * 86400 ? 'hint' : ''));
    });
    if (d.melder.fehler) chips.push(chip('Telegram-Fehler: ' + d.melder.fehler, 'crit'));
    if (l.fehler) chips.push(chip('Fehler im letzten Lauf: ' + l.fehler, 'crit'));
    body.push(h('section', { class: 'hostc' }, h('p', { class: 'small', text: status.join(' · ') }), h('div', { class: 'tags' }, chips),
      h('div', { class: 'acts-row' },
        h('button', { class: 'btn sm', type: 'button', disabled: d.laeuft ? true : null, title: secRunTip(tk), onclick: runSecurityCheck }, icon('refresh'), d.laeuft ? 'prüft …' : 'Sicherheitsprüfung jetzt durchführen'),
        d.melder.aktiv ? h('button', { class: 'btn sm', type: 'button', onclick: function () { send('guard_test_notify').then(function (r) { toast(r.ok ? 'Testnachricht gesendet' : 'Senden fehlgeschlagen: ' + (r.error || 'unbekannt')); }); } }, icon('send'), 'Testnachricht senden') : null),
      h('p', { class: 'small dim', text: d.live_inventar
        ? 'Vor jedem Lauf, auch dem automatischen, liest der Wächter die Pakete und Container der Rechner live über die Agenten der Rechner und holt die Liste ausgenutzter Lücken (CISA) und die BSI-Meldungen frisch; die übrigen Quellen bleiben im Zwischenspeicher. Fällt ein Rechner aus, gilt seine letzte Aufnahme (Alter siehe oben).'
        : 'Der Knopf holt die Liste ausgenutzter Lücken (CISA) und die BSI-Meldungen frisch und gleicht sie mit der letzten Bestandsaufnahme der Rechner ab (Alter siehe oben). Neu installierte Updates sieht der Wächter erst, wenn die Bestandsaufnahme von Hand aufgefrischt wurde.' })));
    var open = d.befunde.filter(function (b) { return !b.acked; }), acked = d.befunde.filter(function (b) { return b.acked; });
    if (!open.length) body.push(h('div', { class: 'empty' }, h('span', { class: 'isq' }, icon('shieldok')), h('b', { text: 'Keine offenen Sicherheitsbefunde' }), h('span', { text: 'Alles, was der Wächter kennt, ist aktuell oder von Ihnen als nicht betroffen bestätigt.' })));
    ['crit', 'warn', 'hint'].forEach(function (k) {
      var g = open.filter(function (b) { return b.floor === k; });
      if (!g.length) return;
      body.push(h('section', { class: 'hostc' }, h('div', { class: 'sub' }, SEC_SEV[k], chip(String(g.length), k)), h('div', { class: 'stack' }, g.map(function (b) { return secFinding(b, WA[b.id], AG); }))));
    });
    if (acked.length) body.push(h('details', { class: 'hostc sec-fold', open: SEC.open.acked ? true : null, ontoggle: function (e) { SEC.open.acked = e.target.open; } },
      h('summary', null, h('b', { text: 'Als nicht betroffen bestätigt' }), chip(String(acked.length))), h('div', { class: 'stack' }, acked.map(function (b) { return secFinding(b, WA[b.id], AG); }))));
    var wid = d.wid;
    if (wid && wid.produkte) {
      var wl = function (a) { return a.map(function (x) { return x.wo + (x.ver ? ' ' + x.ver : ''); }).join('; '); };
      body.push(h('details', { class: 'hostc sec-fold', open: SEC.open.wid ? true : null, ontoggle: function (e) { SEC.open.wid = e.target.open; } },
        h('summary', null, h('b', { text: 'BSI-Abgleich' }), chip(wid.betroffen ? plural(wid.betroffen, 'Meldung betrifft Sie', 'Meldungen betreffen Sie') : 'nichts betroffen', wid.betroffen ? 'hint' : 'ok')),
        h('div', { class: 'list' }, wid.produkte.map(function (p) {
          var parts = [];
          if (p.betroffen.length) parts.push('Betroffen: ' + wl(p.betroffen));
          if (p.nicht_betroffen.length) parts.push('Nicht betroffen: ' + wl(p.nicht_betroffen));
          if (p.unklar.length) parts.push('Nicht sicher prüfbar: ' + wl(p.unklar));
          if (p.hinweis) parts.push(p.hinweis);
          return h('div', { class: 'row' }, h('div', { class: 'grow' }, h('b', { text: p.name + ' (' + plural(p.gemerkt, 'Meldung', 'Meldungen') + ')' }), h('span', { text: parts.join(' · ') })),
            p.betroffen.length ? chip('betrifft Sie', 'hint') : p.unklar.length ? chip('unklar', 'hint') : chip('nicht betroffen', 'ok'));
        })),
        h('p', { class: 'small dim', text: 'Das BSI meldet allgemein („NGINX: Mehrere Schwachstellen“). Der Wächter prüft je Meldung, ob die genannten CVE für die installierte Paketversion noch offen sind (Debian-/Ubuntu-Datenbank) oder ob die Version unter der Fix-Grenze der Meldung liegt, und macht nur zutreffende Meldungen zum Befund. Die Meldungen werden 30 Tage gemerkt (der BSI-Feed hält nur wenige Stunden).' + ((wid.eigene || []).length ? ' Eigene Prüfungen gibt es für: ' + wid.eigene.join(', ') + '.' : '') })));
    }
    var ug = d.ugos;
    if (ug) {
      var urow = function (title, sub, extra) { return h('div', { class: 'row' }, h('div', { class: 'grow' }, h('b', { text: title }), h('span', { text: sub })), extra || null); };
      var ucves = (ug.in_notes || []).join(', '), um = ug.modell, uo = ug.offiziell, urows = [];
      urows.push(urow(ug.installiert ? 'Installiert: UGOS Pro ' + ug.installiert : 'Installierte Version nicht ermittelbar', [ug.installiert_methode, ug.beleg].filter(Boolean).join(' · ')));
      urows.push(urow(ug.neueste ? 'Neueste: UGOS Pro ' + ug.neueste : 'Neueste Version unbekannt', [ug.neueste_quelle, ug.datum].filter(Boolean).join(' · ')));
      if (uo) urows.push(urow('Offizielle Update Notes: ' + (uo.titel || ''), ['Stand ' + String(uo.stand || '').slice(0, 10), uo.firmware ? 'nennt Firmware ' + uo.firmware : ''].filter(Boolean).join(' · '),
        uo.url ? h('a', { class: 'btn sm', href: uo.url, target: '_blank', rel: 'noopener noreferrer', text: 'Öffnen' }) : null));
      if (um) urows.push(urow('Zusammenfassung der Release Notes (UGOS ' + um.version + ', ' + um.quelle + ')', um.zusammenfassung || 'keine geprüfte Zusammenfassung',
        h('span', { class: 'tags' }, chip('Sicherheit: ' + um.sicherheit, um.sicherheit === 'ja' ? 'ok' : ''), chip('Kernel: ' + um.kernel, um.kernel === 'ja' ? 'ok' : ''), chip('Lokales Modell', 'ki', 'sparkles'))));
      if (ucves) urows.push(urow(ug.update === true ? 'Das Update nennt offene Lücken des NAS' : 'Release Notes nennen Lücken, die noch als offen geführt werden', ucves + (ug.update === true ? ' (laut Release Notes behoben)' : ' (der Hersteller-Kernel kann Fixes zurückportiert haben; die Versionsnummer zeigt das nicht)')));
      body.push(h('details', { class: 'hostc sec-fold', open: SEC.open.ugos ? true : null, ontoggle: function (e) { SEC.open.ugos = e.target.open; } },
        h('summary', null, h('b', { text: 'UGOS-Update (NAS)' }), chip(ug.update === true ? 'Update verfügbar' : ug.update === false ? 'kein Update' : 'nicht feststellbar', ug.update === true ? 'warn' : ug.update === false ? 'ok' : 'hint')),
        h('div', { class: 'list' }, urows),
        h('p', { class: 'small', text: ug.hinweis }),
        h('p', { class: 'small dim', text: 'Alles automatisch, ohne Eintrag: Die neueste Version kommt aus den offiziellen Update Notes des UGREEN-Wissenscenters und der Versionsübersicht des UGREEN-Forums (am Veröffentlichungstag schneller), die installierte leitet der Wächter aus dem jüngsten Paketbau der NAS ab (UGOS verrät sie ohne Anmeldung nicht; ein Irrtum kann nur zu niedrig ausfallen und zeigt dann „Update verfügbar“). Kernel und Host-Pakete des NAS lassen sich nur über ein UGOS-Firmware-Update ändern (apt ist gesperrt): Solange die installierte Version die neueste ist, zeigt der Wächter Befunde zum NAS-Host höchstens als Hinweis; Bestätigungen bleiben gültig. Ist eine der beiden Versionen nicht ermittelbar, wird nichts begrenzt. Die Zusammenfassung schreibt das lokale Modell; jedes Zitat wird gegen den Text der Release Notes geprüft, die Einstufung bleibt bei den Regeln.' })));
    }
    var comps = d.komponenten || [];
    body.push(h('details', { class: 'hostc sec-fold', open: SEC.open.comps ? true : null, ontoggle: function (e) { SEC.open.comps = e.target.open; } },
      h('summary', null, h('b', { text: 'Geprüfte Komponenten' }), chip(String(comps.length))),
      h('div', { class: 'list' }, comps.map(function (c) {
        var meta = [c.host, c.version ? 'Version ' + c.version : 'Version unbekannt', c.neueste ? 'neueste ' + c.neueste : '', c.hinweis].filter(Boolean).join(' · ');
        return h('div', { class: 'row' }, h('div', { class: 'grow' }, h('b', { text: c.name }), h('span', { text: meta })), c.befunde ? chip(plural(c.befunde, 'Befund', 'Befunde'), 'warn') : chip('ohne Befund', 'ok'));
      }))));
    body.push(h('section', { class: 'hostc' }, h('div', { class: 'sub', text: 'Quellen' }), h('div', { class: 'tags' }, (d.quellen || []).map(function (q) { return chip(q.name, q.ok ? 'ok' : 'warn'); }))));
    body.push(h('div', { class: 'small dim', text: 'Die Einstufung kommt aus festen Regeln (wird die Lücke ausgenutzt, passt die installierte Version, gibt es einen Fix). Das Modell liest die Bedingungen in den Hinweisen („nur bei Cluster-Betrieb“) und sagt, ob sie zu Ihrem Betrieb passen, senkt aber nie eine Einstufung. Ausblenden können nur Sie. Abgefragt werden öffentliche Datenbanken (CISA, NVD, OSV, Ubuntu, GitHub, Hersteller); dabei verlassen weder Adressen noch Rechnernamen das Heimnetz. „Trennen Sie vom Netz“ wird nur empfohlen, wenn eine Lücke ausgenutzt wird und es keinen Fix gibt. Der Wächter prüft automatisch im Takt oben; „Sicherheitsprüfung jetzt durchführen“ stößt einen Lauf sofort an. Die Bestandsaufnahme der Rechner (Pakete, Container) kommt vor jedem Lauf live von den Wartungs-Agenten (Rückfall von Hand: sh audit/inventar_auffrischen.sh). „Beheben lassen“ gibt es heute für ausstehende Updates und den Kernel auf dem Spark: Qwen prüft nur lesend und plant; geändert wird dabei nichts.' }));
    return { icon: 'shield', hue: 8, title: 'Sicherheit', sub: (z.crit ? plural(z.crit, 'kritischer Befund', 'kritische Befunde') + ' · ' : '') + plural(open.length, 'offener Befund', 'offene Befunde') + (z.ack ? ' · ' + z.ack + ' bestätigt' : ''), body: body };
  }
  function loadSicherheit() {
    return api('api/guard').then(function (d) {
      if (SHEET.kind !== 'sicherheit') return;
      var sig = JSON.stringify([d.befunde, d.lauf, d.laeuft, d.zaehler, d.melder, d.quellen, d.komponenten, d.wartung, d.wid, d.ugos]) + '|' + Math.floor(Date.now() / 60000);
      if (sig === SEC.last) return;
      SEC.last = sig;
      paintSheet(sheetSicherheit(d));
    }).catch(function () { if (SHEET.kind === 'sicherheit' && !SEC.last) $('sheet-body').replaceChildren(h('p', { text: 'Daten nicht lesbar.' })); });
  }
  function openSicherheit() {
    SEC.last = '';
    showSheet('sicherheit', { icon: 'shield', hue: 8, title: 'Sicherheit', sub: 'lädt …', body: [h('p', { class: 'dim', text: 'lädt …' })] });
    loadSicherheit();
    SHEET.timer = setInterval(loadSicherheit, 6000);
  }

  /* ── Zusammenspiel ────────────────────────────────────────── */
  function widgetIds(v) { return Object.keys(STATIC).concat(v.tiles.map(function (t) { return 'host:' + t.id; })); }
  function renderAll(v) {
    if (!v) return;
    var created = false;
    v.tiles.forEach(function (t, ti) {
      var id = 'host:' + t.id;
      if (!WIDGETS[id]) { ensureShell(id, { title: t.label, icon: t.icon, hue: HUE[t.id] || 214, col: ti < 2 ? 'mid' : 'side', render: function (vv) { return wHost(vv, t.id); }, open: function () { openOps(t.id); } }); created = true; }
      else { WIDGETS[id].def.title = t.label; }
    });
    Object.keys(STATIC).forEach(function (id) { if (!WIDGETS[id]) { ensureShell(id, STATIC[id]); created = true; } });
    if (created) placeAll();
    var ui = v.ui || {};   // Standort: Titel, Untertitel, ausgeblendete Karten (Büro: kein Netz-Scan, kein Speedtest)
    var titel = ui.titel || 'Lagebild', untertitel = ui.untertitel || 'Heimnetz';   // die Seite selbst trägt keinen Standortnamen (kein Aufblitzen des falschen Namens)
    if (document.title !== titel) document.title = titel;
    var sub = document.querySelector('.brand-t small'); if (sub && sub.textContent !== untertitel) sub.textContent = untertitel;
    Object.keys(WIDGETS).forEach(function (id) { WIDGETS[id].el.classList.toggle('site-off', (ui.karten_aus || []).indexOf(id) >= 0); });
    $('btn-karte').hidden = !v.angriff;   // ohne Angriffsflächen-Prüfung (Büro) kein Knopf
    updateKopfBtn(v);
    if (ui.klassisch !== undefined) { var cl = $('link-classic'); cl.hidden = !ui.klassisch; if (ui.klassisch) cl.href = ui.klassisch; }   // Link zum klassischen Dashboard des Standorts (leer = ausgeblendet)
    var scope = $('ed-scope'); if (scope) scope.textContent = ui.anordnung_pro_geraet ? 'Gilt nur für diesen Browser.' : 'Gilt für alle Geräte.';
    renderBanner(v); renderChip(v); renderGreeting(v); renderHero(v);
    Object.keys(WIDGETS).forEach(function (id) { renderWidget(WIDGETS[id], v); });
    renderFocus(v);
    syncSheets(v);
    var eco = window.LagebildEco ? window.LagebildEco.on() : false;
    mount('foot', [v.started, eco], function () {
      var kids = [h('span', { text: 'Mindestgrad aus festen Regeln, das Modell darf nur hochstufen · Kern läuft seit ' + dur(Date.now() / 1000 - v.started) + ' · ' }),
        h('a', { href: '#', onclick: function (e) { e.preventDefault(); openProtocol(); } }, 'Entscheidungsprotokoll')];
      if (window.LagebildEco) {   // Sparsamer Modus (keine Animationen, keine Unschärfe): für Wanddisplays auf schwachen Rechnern, siehe eco.js
        kids.push(h('span', { text: ' · ' }), h('a', { href: '#', title: 'Schaltet Animationen und Unschärfe ab. Für Wanddisplays auf schwachen Rechnern. Gilt nur in diesem Browser.',
          onclick: function (e) { e.preventDefault(); window.LagebildEco.set(!window.LagebildEco.on()); state.sig.foot = null; renderAll(state.view); } }, 'Sparsamer Modus: ' + (eco ? 'an' : 'aus')));
      }
      return kids;
    });
    document.body.classList.toggle('sev-warn', v.lage.stufe === 'warn');
    document.body.classList.toggle('sev-crit', v.lage.stufe === 'crit');
    document.body.classList.toggle('has-alarm', !!document.querySelector('.acard.alarm'));   // der Ring im Kopfbereich pulsiert mit, solange eine Karte pulsiert
    document.getElementById('app').classList.toggle('is-stale', down());
  }
  function adoptLayout(v) {   // die Anordnung aus dem Kern gilt auf allen Geräten (Team-Standort: nur die lokale des Browsers)
    if (EDIT || perDevice()) return;
    var s = v.layout ? JSON.stringify(v.layout) : null;
    if (s === (LAYOUT ? JSON.stringify(LAYOUT) : null)) return;
    LAYOUT = v.layout || null; writeLocal(LAYOUT);
    placeAll();
  }
  function apiPoll(path) {   // wie api(), aber mit Zeitgrenze und ohne Zwischenspeicher; der Fehler trägt den Grund (name AbortError oder http)
    var ctl = typeof AbortController === 'function' ? new AbortController() : null;
    var t = ctl ? setTimeout(function () { ctl.abort(); }, FETCH_TIMEOUT_MS) : null;
    var opts = ctl ? { cache: 'no-store', signal: ctl.signal } : { cache: 'no-store' };
    return fetch(path, opts).then(function (r) {
      if (!r.ok) { var e = new Error('HTTP ' + r.status); e.http = r.status; throw e; }
      return r.json();
    }).then(function (v) { clearTimeout(t); return v; }, function (e) { clearTimeout(t); throw e; });
  }
  function load() {
    return apiPoll('api/view').then(function (v) {
      state.view = v; state.err = null; state.fails = 0; state.failSince = null;
      try { renderAll(v); adoptLayout(v); }
      catch (e) { if (window.console) console.error('Lagebild: Darstellung fehlgeschlagen', e); }   // ein Darstellungsfehler ist kein Verbindungsabbruch und darf die Abfrage nicht anhalten
    }, function (e) {
      state.err = e; state.fails++;
      if (state.failSince == null) state.failSince = Date.now();
      renderBanner(state.view); document.getElementById('app').classList.toggle('is-stale', down());
    });
  }
  var timer;
  function loop() { clearTimeout(timer); timer = setTimeout(function () { (document.hidden ? Promise.resolve() : load()).then(loop); }, state.fails ? RETRY_MS : POLL_MS); }

  /* Farbschema: Tageslicht (Standard) → hell → dunkel; die Logik (Sonnenstand, Umschalten ohne Neuladen) steht in theme.js */
  function paintTheme() {
    var i = Farbschema.info(), b = $('btn-theme');
    b.replaceChildren(icon(i.mode === 'sun' ? 'sunrise' : i.mode === 'light' ? 'sun' : 'moon'));
    b.title = 'Farbschema: ' + i.label + ' – ' + i.hint;
    b.setAttribute('aria-label', 'Farbschema: ' + i.label + '. ' + i.hint + '. Klicken wechselt auf ' + i.next + '.');
  }

  function applyHash() {   // Sprungadressen: #betrieb, #betrieb:nas, #heimnetz (beim Laden und bei jeder Änderung der Adresse)
    var m = location.hash.match(/betrieb(?::([a-z0-9]+))?/);
    var kv = location.hash.match(/kopf(?::(welt|geraete))?/);   // #kopf, #kopf:welt, #kopf:geraete (auch auf breiten Fenstern, z. B. für Prüfbilder)
    if (kv) openKopf(kv[1]);
    else if (location.hash.indexOf('karte') >= 0) openKarte();   // #karte, für Prüfbilder auch #karte:heimnetz und #karte:heimnetz:laptop
    else if (m) openOps(m[1] || 'all'); else if (location.hash.indexOf('heimnetz') >= 0) openNet();
    else if (location.hash.indexOf('fragen') >= 0) openAsk(); else if (location.hash.indexOf('bericht') >= 0) openBericht(); else if (location.hash.indexOf('wirkung') >= 0) openWirkung();
    else if (location.hash.indexOf('gedaechtnis') >= 0) openMemory()
    else if (location.hash.indexOf('sicherheit') >= 0) openSicherheit();
  }

  function init() {
    $('logo').replaceChildren(icon('radarlogo'));
    $('edit').replaceChildren(icon('pencil'));
    $('ask').replaceChildren(icon('chat'));
    $('ask').addEventListener('click', openAsk);
    $('btn-karte').replaceChildren(icon('globe'));
    $('btn-karte').addEventListener('click', openKarte);
    $('btn-kopf').replaceChildren(icon('lage'));
    $('btn-kopf').addEventListener('click', function () { openKopf(); });
    if (window.Kopf && window.Kopf.breit) {   // Fenster wird breiter/schmaler (iPad drehen, Fenster ziehen): Knopf neu entscheiden
      var onBreit = function () { if (state.view) updateKopfBtn(state.view); };
      if (window.Kopf.breit.addEventListener) window.Kopf.breit.addEventListener('change', onBreit); else if (window.Kopf.breit.addListener) window.Kopf.breit.addListener(onBreit);
    }
    $('link-classic').replaceChildren(icon('grid'));
    $('dlg-x').replaceChildren(icon('x'));
    Farbschema.onchange(paintTheme);
    paintTheme();
    $('btn-theme').addEventListener('click', function () { Farbschema.cycle(); });
    $('edit').addEventListener('click', function () { setEdit(!EDIT); });
    $('ed-done').addEventListener('click', function () { setEdit(false); });
    $('ed-reset').addEventListener('click', function () {
      if (!confirm('Anordnung zurücksetzen? Alle verschobenen und ausgeblendeten Karten kommen an ihren Ausgangsplatz zurück (' + (perDevice() ? 'nur in diesem Browser' : 'auf allen Geräten') + ').')) return;
      LAYOUT = null; writeLocal(null); placeAll();
      if (perDevice()) return;
      send('layout_reset').then(load);
    });
    $('dlg-x').addEventListener('click', function () { $('dlg').close ? $('dlg').close() : $('dlg').removeAttribute('open'); });
    $('dlg').addEventListener('click', function (e) { if (e.target === $('dlg')) $('dlg').close(); });
    $('sheet').addEventListener('click', function (e) { if (e.target === $('sheet')) closeSheet(); });
    $('sheet').addEventListener('close', sheetClosed);
    var c = $('judge-chip');
    c.addEventListener('click', openProtocol);
    c.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openProtocol(); } });
    window.addEventListener('hashchange', applyHash);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) load(); });
    setInterval(function () { renderGreeting(state.view); }, 15000);
    renderChip(null); renderGreeting(null);
    load().then(function () {
      if (location.hash.indexOf('anordnen') >= 0) setEdit(true);   // Sprungadressen: #anordnen, #hell, #dunkel, #betrieb, #betrieb:nas, #heimnetz (auch für Screenshots)
      applyHash();
      if (location.hash.indexOf('hell') >= 0) Farbschema.set('light', false); else if (location.hash.indexOf('dunkel') >= 0) Farbschema.set('dark', false);   // nur für diese Ansicht, nicht gemerkt
      loop();
    });
  }
  init();
})();
