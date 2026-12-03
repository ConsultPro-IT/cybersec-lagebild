/* Kopf des Lagebilds: Fläche rechts neben dem Lagetext mit den Reitern „Welt“ und „Meine Geräte“ (erst ab 2100 px Fensterbreite sichtbar, siehe kopf.css).
     Welt          punktierte Weltkarte mit den Angreifer-Adressen der letzten Stunde (GET /api/weltlage: blocklist.de, lokal geortet, nach Angriffsart gefärbt).
                   Eine Stichprobe von Angriffen auf Server freiwilliger Melder (überwiegend Europa), Ort ungefähr; keine Bögen zum Heimnetz, dort greift von
                   außen praktisch niemand an.
     Meine Geräte  Zeitraffer der echten Meldungen der letzten Wochen (GET /api/fluss: CISA KEV, BSI/CERT-Bund) durch den Abgleich des Wächters bis zu den Geräten.
                   Grau löst sich am Abgleich auf („nicht in deinem Netz“), alles andere läuft in der Farbe des Wächter-Grades zum Gerät.
   Beides zeichnet nur, was der Kern liefert. Texte per textContent, keine Inline-Stile, kein innerHTML (Content-Security-Policy). Bewegung über die Web Animations API
   und nur, wenn weder „Bewegung reduzieren“ noch der Sparmodus (html.eco) gilt; sonst steht ein ruhiges Bild mit allen Zahlen da. Von selbst wechselt die Fläche zwischen
   den Reitern, ein Klick auf einen Reiter hält sie an. Der Knoten Kopf.node bleibt über jeden Neuaufbau des Kopfs erhalten (lagebild.js hängt ihn nur um). */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var VW = 600, VH = 300;
  var RANG = { grau: 0, ok: 1, hint: 2, warn: 3, crit: 4 };
  var URTEIL = { grau: 'nicht in deinem Netz', ok: 'betrifft dich nicht', hint: 'Hinweis', warn: 'Warnung', crit: 'Mindestgrad kritisch' };
  var QUELLE = { kev: 'CISA KEV', bsi: 'BSI · CERT-Bund' };
  var KURZ = { 'DGX Spark': 'Spark', 'VPN-Gateway': 'Gateway', 'Netzgeräte': 'Netz' };
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

  function h(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function sv(tag, attrs, text) {
    var e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, String(attrs[k])); });
    if (text != null) e.textContent = text;
    return e;
  }
  function ecoAn() { return !!(window.LagebildEco && window.LagebildEco.on && window.LagebildEco.on()); }
  function bewegt() { return !reduce && !ecoAn(); }
  function wirksam(e) { return e.bewertet ? 'ok' : e.urteil; }   // am Gerät zählt im Ruhezustand, was schon eingeordnet ist; das Paket behält den Mindestgrad
  function uhr(ts) { return new Date(ts * 1000).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' }); }
  function tag(ts) { return new Date(ts * 1000).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }); }
  function kurzIso(iso) { return iso.slice(8, 10) + '.' + iso.slice(5, 7) + '.'; }
  function sichtbar(el) { return !!el && el.getClientRects().length > 0; }

  /* ── Geräte als Strichzeichnung (Mitte bei 0/0, etwa 72 × 56 Einheiten) ─────────────── */
  var ART = {
    nas: [['rect', { x: -36, y: -28, width: 72, height: 54, rx: 8 }],
      ['rect', { x: -28, y: -20, width: 11, height: 33, rx: 2.5 }], ['rect', { x: -14, y: -20, width: 11, height: 33, rx: 2.5 }],
      ['rect', { x: 0, y: -20, width: 11, height: 33, rx: 2.5 }], ['rect', { x: 14, y: -20, width: 11, height: 33, rx: 2.5 }],
      ['circle', { cx: -27, cy: 19.5, r: 2, class: 'dv-led' }], ['rect', { x: 10, y: 18, width: 16, height: 3.5, rx: 1.75 }]],
    spark: [['rect', { x: -27, y: -27, width: 54, height: 54, rx: 11 }], ['rect', { x: -19, y: -19, width: 38, height: 38, rx: 6 }],
      ['path', { d: 'M-12 -9H12M-12 -3H12M-12 3H12M-12 9H12' }]],
    jetson: [['rect', { x: -35, y: -19, width: 70, height: 38, rx: 7 }], ['circle', { cx: -14, cy: 0, r: 12 }], ['circle', { cx: -14, cy: 0, r: 3.5 }],
      ['path', { d: 'M8 -11V11M14 -11V11M20 -11V11M26 -11V11' }], ['circle', { cx: 28, cy: 13, r: 1.8, class: 'dv-led' }]],
    gateway: [['rect', { x: -35, y: -13, width: 70, height: 26, rx: 7 }], ['circle', { cx: -25, cy: 0, r: 2.2, class: 'dv-led' }],
      ['rect', { x: -2, y: -3.5, width: 8, height: 7, rx: 1.5 }], ['rect', { x: 10, y: -3.5, width: 8, height: 7, rx: 1.5 }], ['rect', { x: 22, y: -3.5, width: 8, height: 7, rx: 1.5 }]],
    netz: [['rect', { x: -26, y: -28, width: 30, height: 54, rx: 6 }], ['circle', { cx: -11, cy: -17, r: 2, class: 'dv-led' }], ['circle', { cx: -11, cy: -9, r: 2 }],
      ['path', { d: 'M12 -12a11 11 0 0 1 0 15M20 -19a21 21 0 0 1 0 29M28 -26a31 31 0 0 1 0 43' }]],
    anders: [['rect', { x: -30, y: -22, width: 60, height: 44, rx: 8 }], ['circle', { cx: -20, cy: 12, r: 2, class: 'dv-led' }], ['path', { d: 'M-18 -8H18M-18 -1H10' }]]
  };
  function zeichne(id, cx, cy) {
    var g = sv('g', { transform: 'translate(' + cx + ' ' + cy + ')' });
    (ART[id] || ART.anders).forEach(function (p, i) {
      var a = Object.assign({}, p[1]); a.class = a.class || (i === 0 ? 'dv-body' : 'dv-in'); g.appendChild(sv(p[0], a));
    });
    return g;
  }

  /* ── Bausteine der Bewegung ────────────────────────────────── */
  function paket(layer, d, cls, laenge, dauer, fertig, ok) {   // ein kurzer Strich läuft über die gestrichelte Linie (wie bei a2ui)
    var p = sv('path', { class: 'tr2-pkt ' + cls, d: d, pathLength: 100, 'stroke-dasharray': laenge + ' 1000' });
    layer.appendChild(p);
    var a = p.animate([{ strokeDashoffset: laenge + 2 }, { strokeDashoffset: -102 }], { duration: dauer, easing: 'cubic-bezier(.4,0,.6,1)', fill: 'forwards' });
    a.onfinish = function () { p.remove(); if (ok() && fertig) fertig(); };
    a.oncancel = function () { p.remove(); };
  }
  function ring(layer, x, y, w, hh, rx, cls) {
    var r = sv('rect', { class: 'tr2-ring ' + cls, x: x, y: y, width: w, height: hh, rx: rx }); layer.appendChild(r);
    var a = r.animate([{ transform: 'scale(1)', opacity: 0.95 }, { transform: 'scale(1.12, 1.25)', opacity: 0 }], { duration: 750, easing: 'ease-out' });
    a.onfinish = function () { r.remove(); };
  }

  /* ── Meine Geräte ──────────────────────────────────────────── */
  function geraete(host, D) {
    var id = 0, timer = null, resume = null, zaehl, stand = {}, el = { dev: {} }, wire = {}, n = D.geraete.length;
    var NX = 300, NY = 116, DY = 238, DXS = D.geraete.map(function (g, i) { return Math.round(VW * (i + 0.5) / n); });
    var stage = h('div', 'tr2-stage');
    var svg = sv('svg', { class: 'tr2-svg', viewBox: '0 0 ' + VW + ' ' + VH, role: 'img',
      'aria-label': 'Meldungsfluss: ' + D.gesehen + ' Meldungen seit ' + kurzIso(D.von) + ', ' + D.fremd + ' davon nicht in deinem Netz, ' + D.passend + ' treffen deinen Bestand.' });
    var gW = sv('g'), gN = sv('g'), gD = sv('g'), gP = sv('g');
    D.geraete.forEach(function (g0, i) {
      var d = 'M' + NX + ' ' + NY + ' C' + NX + ' ' + (NY + 44) + ' ' + DXS[i] + ' ' + (DY - 84) + ' ' + DXS[i] + ' ' + (DY - 36);
      wire[g0.id] = d; gW.appendChild(sv('path', { class: 'tr2-wire', d: d }));
      var grp = sv('g'), tt = sv('title', {}, g0.name); grp.appendChild(tt);
      grp.appendChild(zeichne(g0.id, DXS[i], DY));
      grp.appendChild(sv('text', { class: 'dv-name', x: DXS[i], y: 288 }, KURZ[g0.name] || g0.name));
      var badge = sv('g', { class: 'tr2-badge' }); badge.appendChild(sv('circle', { cx: DXS[i] + 38, cy: DY - 34, r: 9 }));
      var bt = sv('text', { x: DXS[i] + 38, y: DY - 30.5 }, '0'); badge.appendChild(bt); grp.appendChild(badge);
      el.dev[g0.id] = { badge: badge, bt: bt, tt: tt, cx: DXS[i] }; gD.appendChild(grp);
    });
    gN.appendChild(sv('circle', { class: 'tr2-node-ring', cx: NX, cy: NY, r: 10 })); gN.appendChild(sv('circle', { class: 'tr2-node', cx: NX, cy: NY, r: 4 }));
    gN.appendChild(sv('text', { class: 'tr2-lab', x: NX + 16, y: NY + 3 }, 'Wächter-Abgleich · ' + D.komponenten + ' Komponenten'));
    [gW, gN, gD, gP].forEach(function (g) { svg.appendChild(g); });
    var card = h('div', 'tr2-card'), ch = h('div', 'tr2-card-h'), c1 = h('span'), c2 = h('span'), ct = h('div', 'tr2-card-t'), cv = h('div', 'tr2-card-v'), cvi = h('i'), cvt = h('span');
    ch.appendChild(c1); ch.appendChild(c2); cv.appendChild(cvi); cv.appendChild(cvt); card.appendChild(ch); card.appendChild(ct); card.appendChild(cv);
    stage.appendChild(svg); stage.appendChild(card);
    var foot = h('div', 'tr2-foot'), nG = h('b'), nF = h('b'), nP = h('b'), play = h('button', 'tr2-play'); play.type = 'button';
    var lbl = h('span', 'tr2-play-lbl', 'Zeitraffer'); play.appendChild(lbl);
    [[nG, 'gesehen'], [nF, 'nicht in deinem Netz'], [nP, 'treffen deinen Bestand']].forEach(function (p) { var s = h('span'); s.appendChild(p[0]); s.appendChild(document.createTextNode(p[1])); foot.appendChild(s); });
    foot.appendChild(play);
    var root = h('div', 'tr2'); root.appendChild(stage); root.appendChild(foot); host.appendChild(root);

    function zeigeZahlen() { nG.textContent = String(zaehl.g); nF.textContent = String(zaehl.f); nP.textContent = String(zaehl.p); }
    function zeigeGeraete() {
      D.geraete.forEach(function (x) {
        var s = stand[x.id], d = el.dev[x.id];
        d.badge.setAttribute('class', 'tr2-badge' + (s.n ? ' is-on f-' + s.w : '')); d.bt.textContent = String(s.n);
        d.tt.textContent = x.name + ': ' + x.komp + ' Komponenten' + (s.n ? ', ' + s.n + ' Treffer im Zeitraffer' : '');
      });
    }
    function leeresStand() { var s = {}; D.geraete.forEach(function (x) { s[x.id] = { n: 0, w: 'ok' }; }); return s; }
    function leerlauf() {   // Ruhebild: Endstand und eine Zusammenfassung in der Meldungskarte
      zaehl = { g: D.gesehen, f: D.fremd, p: D.passend }; stand = leeresStand();
      D.ereignisse.forEach(function (e) { e.ziele.forEach(function (z) { var s = stand[z]; if (s) { s.n += e.zahl; if (RANG[wirksam(e)] > RANG[s.w]) s.w = wirksam(e); } }); });
      zeigeZahlen(); zeigeGeraete();
      c1.textContent = 'Zeitraffer · ' + kurzIso(D.von) + '–' + kurzIso(D.bis); c2.textContent = 'Stand ' + uhr(D.stand);
      ct.textContent = D.gesehen + ' Meldungen gesehen, ' + D.passend + ' treffen deinen Bestand';
      cvi.className = D.offen ? 'f-warn' : 'f-ok';
      cvt.textContent = D.offen ? D.offen + ' davon sind noch nicht eingeordnet (siehe Sicherheit).' : 'Alle ' + D.passend + ' sind eingeordnet: gepatcht, nicht betroffen oder von dir bewertet.';
      play.classList.remove('is-run'); lbl.textContent = 'Zeitraffer';
    }
    function tippe(e0, text, tok) {   // Schreibmaschine wie bei a2ui; ohne Bewegung sofort
      if (!bewegt()) { e0.textContent = text; return; }
      e0.textContent = ''; var i = 0, per = Math.max(7, Math.min(16, 950 / Math.max(1, text.length)));
      (function t() { if (tok !== id) return; i += 2; e0.textContent = text.slice(0, i); if (i < text.length) setTimeout(t, per * 2); })();
    }
    function meldung(e, tok) {
      c1.textContent = (QUELLE[e.quelle] || e.quelle) + ' · ' + e.zeit; c2.textContent = e.kennung || (e.zahl + ' Einträge'); ct.textContent = e.titel;
      cvi.className = 'f-' + e.urteil; cvt.textContent = ''; cvt.appendChild(h('b', null, URTEIL[e.urteil] + ': ')); var r = h('span'); cvt.appendChild(r); tippe(r, e.text, tok);
    }
    function treffer(z, e) {
      var s = stand[z]; if (!s) return;
      s.n += e.zahl; if (RANG[wirksam(e)] > RANG[s.w]) s.w = wirksam(e); zeigeGeraete();
      if (bewegt()) ring(gD, el.dev[z].cx - 46, DY - 40, 92, 80, 16, 'f-' + e.urteil);
    }
    function spiele(e, tok) {
      meldung(e, tok); var ok = function () { return tok === id; };
      var danach = function () {
        if (!ok()) return;
        zaehl.g += e.zahl; if (e.urteil === 'grau') zaehl.f += e.zahl; else zaehl.p += e.zahl; zeigeZahlen();
        if (bewegt()) ring(gN, NX - 10, NY - 10, 20, 20, 10, 'f-' + e.urteil);
        if (e.urteil === 'grau') {   // „×“ fällt am Abgleich herunter und verblasst: die Meldung betrifft dich nicht
          if (bewegt()) {
            var t = sv('text', { class: 'tr2-x', x: NX, y: NY + 20 }, '×'); gP.appendChild(t);
            var a = t.animate([{ transform: 'translateY(0)', opacity: 0.95 }, { transform: 'translateY(24px)', opacity: 0 }], { duration: 900, easing: 'ease-out' }); a.onfinish = function () { t.remove(); };
          }
          return;
        }
        e.ziele.filter(function (z) { return wire[z]; }).forEach(function (z, k) {
          var los = function () { if (!ok()) return; if (bewegt()) paket(gP, wire[z], 'f-' + e.urteil, 8, 820, function () { treffer(z, e); }, ok); else treffer(z, e); };
          if (k && bewegt()) setTimeout(los, k * 150); else los();
        });
      };
      if (!bewegt()) { danach(); return; }
      paket(gP, 'M' + NX + ' ' + (NY - 18) + ' L' + NX + ' ' + NY, 'is-neu' + (e.art === 'buendel' ? ' gross' : ''), e.art === 'buendel' ? 30 : 22, 380, danach, ok);
    }
    function stop() { id++; clearTimeout(timer); resume = null; while (gP.firstChild) gP.removeChild(gP.firstChild); }
    function lauf() {
      if (!sichtbar(svg)) { clearTimeout(timer); timer = setTimeout(lauf, 3000); return; }
      stop(); var tok = id, i = 0, schritt = bewegt() ? 1450 : 1000;
      zaehl = { g: 0, f: 0, p: 0 }; stand = leeresStand(); zeigeZahlen(); zeigeGeraete();
      play.classList.add('is-run'); lbl.textContent = 'Stopp';
      (function weiter() {
        if (tok !== id) return;
        if (document.hidden) { resume = weiter; return; }
        if (!sichtbar(svg)) { stop(); leerlauf(); return; }
        if (i >= D.ereignisse.length) { timer = setTimeout(function () { if (tok === id) leerlauf(); }, 2300); return; }
        spiele(D.ereignisse[i++], tok); timer = setTimeout(weiter, schritt);
      })();
    }
    var vis = function () { if (!document.hidden && resume) { var f = resume; resume = null; f(); } };
    document.addEventListener('visibilitychange', vis);
    play.addEventListener('click', function () { if (play.classList.contains('is-run')) { stop(); leerlauf(); } else lauf(); });
    leerlauf();
    return { start: lauf, stop: function () { stop(); leerlauf(); }, ende: function () { stop(); document.removeEventListener('visibilitychange', vis); }, root: root, dauer_s: Math.round(D.ereignisse.length * 1.45 + 3.5) };
  }

  /* ── Welt ──────────────────────────────────────────────────── */
  var LAT_MAX = 82, LAT_MIN = -56, SPAN = LAT_MAX - LAT_MIN, MW = 1440, MH = 720, TOP = 6, MAPH = VW * SPAN / 360, mask = null, landP = null;
  function px(lon, lat) { return [(lon + 180) / 360 * VW, TOP + (LAT_MAX - lat) / SPAN * MAPH]; }
  function rng(seed) { return function () { seed |= 0; seed = (seed + 0x6D2B79F5) | 0; var t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
  function maske() {   // Land wie in karte.js: Natural-Earth-Land (karte_land.js) einmal in ein Bild zeichnen, dann je Punkt nachsehen
    if (mask || !window.KARTE_LAND) return !!mask;
    var T = window.KARTE_LAND, tr = T.transform;
    var arcs = T.arcs.map(function (a) { var x = 0, y = 0; return a.map(function (p) { x += p[0]; y += p[1]; return [x * tr.scale[0] + tr.translate[0], y * tr.scale[1] + tr.translate[1]]; }); });
    function rg(idx) { var pts = []; idx.forEach(function (i) { var a = i < 0 ? arcs[~i].slice().reverse() : arcs[i]; pts = pts.concat(pts.length ? a.slice(1) : a); }); return pts; }
    function unwrap(p) {
      var out = [], off = 0, prev = p[0][0];
      p.forEach(function (q, i) { if (i) { var d = q[0] + off - prev; if (d > 180) off -= 360; else if (d < -180) off += 360; } var x = q[0] + off; out.push([x, q[1]]); prev = x; });
      return out;
    }
    var c = document.createElement('canvas'); c.width = MW; c.height = MH;
    var g = c.getContext('2d'); g.fillStyle = '#fff'; g.beginPath();
    T.objects.land.geometries.forEach(function (geo) {
      (geo.type === 'MultiPolygon' ? geo.arcs : [geo.arcs]).forEach(function (poly) {
        poly.forEach(function (r) {
          var pts = unwrap(rg(r)), minLat = 90;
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
  function land(lon, lat) { var x = Math.floor((lon + 180) * 4), y = Math.floor((90 - lat) * 4); return x >= 0 && x < MW && y >= 0 && y < MH && mask[y * MW + x] === 1; }
  function ladeLand(fertig) {   // karte_land.js (55 KB) erst bei Bedarf; ohne Land bleiben die Punkte trotzdem stehen
    if (window.KARTE_LAND) return fertig();
    if (!landP) landP = new Promise(function (ok, fail) { var t = document.createElement('script'); t.src = 'karte_land.js'; t.onload = ok; t.onerror = fail; document.head.appendChild(t); });
    landP.then(fertig, fertig);
  }
  function farben() {
    var cs = getComputedStyle(document.documentElement), t = [];
    for (var i = 0; i < 6; i++) t.push(cs.getPropertyValue('--wl-' + i).trim() || '#8b9cff');
    return { typ: t, land: cs.getPropertyValue('--text-3').trim() || '#7b869b' };
  }
  var IDX = { ssh: 0, web: 1, sip: 2, mail: 3, bots: 4, andere: 5 };

  function welt(host, W) {
    var id = 0, timer = null, resume = null;
    var stage = h('div', 'wl-stage'), cv = document.createElement('canvas'); cv.className = 'wl-cv';
    var svg = sv('svg', { class: 'wl-svg', viewBox: '0 0 ' + VW + ' ' + VH, role: 'img',
      'aria-label': 'Weltkarte der Angreifer-Adressen der letzten Stunde: ' + W.gesamt + ' Adressen, am häufigsten aus ' + W.laender.slice(0, 3).map(function (l) { return l[1]; }).join(', ') + '.' });
    var gP = sv('g'), gH = sv('g'), hp = px(W.heimat[0], W.heimat[1]);
    gH.appendChild(sv('circle', { class: 'wl-home-r', cx: hp[0], cy: hp[1], r: 5.5 })); gH.appendChild(sv('circle', { class: 'wl-home', cx: hp[0], cy: hp[1], r: 2 }));
    gH.appendChild(sv('text', { class: 'wl-home-t', x: hp[0] + 9, y: hp[1] + 11 }, 'Heimnetz'));
    svg.appendChild(gH); svg.appendChild(gP);
    var band = h('div', 'wl-band'), num = h('div', 'wl-num'); num.appendChild(h('b', null, String(W.gesamt)));
    var nt = h('span'); nt.appendChild(document.createTextNode('Angreifer-Adressen')); nt.appendChild(document.createElement('br')); nt.appendChild(document.createTextNode('in der letzten Stunde')); num.appendChild(nt);
    var leg = h('div', 'wl-leg');
    W.typen.slice().sort(function (a, b) { return b.n - a.n; }).forEach(function (t) {
      var s = h('span'); s.appendChild(h('i', 'wl-d wl-t' + (IDX[t.id] == null ? 5 : IDX[t.id]))); s.appendChild(document.createTextNode(t.name + ' ')); s.appendChild(h('b', null, String(t.n))); leg.appendChild(s);
    });
    var top = h('div', 'wl-top'); top.appendChild(h('small', null, 'Meiste Adressen aus'));
    var tl = h('div'); W.laender.slice(0, 3).forEach(function (l) { var s = h('span'); s.appendChild(document.createTextNode(l[1] + ' ')); s.appendChild(h('b', null, l[2] + ' %')); tl.appendChild(s); }); top.appendChild(tl);
    band.appendChild(num); band.appendChild(leg); band.appendChild(top);
    stage.appendChild(cv); stage.appendChild(svg); stage.appendChild(band);
    var foot = h('div', 'wl-foot', 'blocklist.de, Server freiwilliger Melder (überwiegend Europa) · Ort ungefähr, IP-Daten von DB-IP.com (CC BY 4.0) · Stand ' + tag(W.stand) + ', ' + uhr(W.stand) + ' Uhr' + (W.fehler ? ' · letzter Abruf fehlgeschlagen' : ''));   // Namensnennung nach CC BY 4.0
    foot.title = W.quelle + '. Stichprobe, keine Weltsumme. Es gibt keine Angriffe auf dein Heimnetz, dort steht nur der Ort. Ortung mit der Datenbank „IP to City Lite“ von DB-IP.com (https://db-ip.com), Lizenz CC BY 4.0.';
    var root = h('div', 'wl'); root.appendChild(stage); root.appendChild(foot); host.appendChild(root);

    var pts = W.punkte, folge = [];
    pts.forEach(function (p, i) { for (var k = 0; k < Math.min(4, p[3]); k++) folge.push(i); });
    var rand = rng(11); for (var i = folge.length - 1; i > 0; i--) { var j = Math.floor(rand() * (i + 1)), t = folge[i]; folge[i] = folge[j]; folge[j] = t; }

    function zeichneKarte() {
      var r = stage.getBoundingClientRect(), w = Math.round(r.width), hh = Math.round(r.height), dpr = Math.min(2, window.devicePixelRatio || 1);
      if (w < 10 || hh < 5) return;   // ausgeblendet: beim Einblenden meldet der ResizeObserver die neue Größe
      cv.width = Math.round(w * dpr); cv.height = Math.round(hh * dpr);
      var g = cv.getContext('2d'), C = farben(), step = 3.9, x, y; g.setTransform(cv.width / VW, 0, 0, cv.height / VH, 0, 0);
      if (maske()) {
        g.fillStyle = C.land; g.globalAlpha = 0.36; g.beginPath();
        for (y = TOP + step / 2; y < TOP + MAPH; y += step) for (x = step / 2; x < VW; x += step) {
          if (land(x / VW * 360 - 180, LAT_MAX - (y - TOP) / MAPH * SPAN)) { g.moveTo(x + 1.05, y); g.arc(x, y, 1.05, 0, 6.2832); }
        }
        g.fill();
      }
      pts.forEach(function (p) {   // Punkte: weicher Hof, dann Kern
        var q = px(p[0], p[1]), rad = 1.5 + Math.sqrt(p[3]) * 0.85; g.fillStyle = C.typ[p[2]] || C.typ[5];
        g.globalAlpha = 0.13; g.beginPath(); g.arc(q[0], q[1], rad * 2.6, 0, 6.2832); g.fill();
        g.globalAlpha = 0.85; g.beginPath(); g.arc(q[0], q[1], rad, 0, 6.2832); g.fill();
      });
      g.globalAlpha = 1;
    }
    var ro = window.ResizeObserver ? new ResizeObserver(function () { zeichneKarte(); }) : null; if (ro) ro.observe(stage);
    var mo = new MutationObserver(function () { zeichneKarte(); }); mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    zeichneKarte(); ladeLand(zeichneKarte);

    function puls(p, C) {   // Ring an einem echten Ort der letzten Stunde
      var q = px(p[0], p[1]), r = sv('circle', { class: 'wl-ring', cx: q[0], cy: q[1], r: 3, stroke: C.typ[p[2]] || C.typ[5] }); gP.appendChild(r);
      var a = r.animate([{ transform: 'scale(1)', opacity: 0.9 }, { transform: 'scale(6.5)', opacity: 0 }], { duration: 1500, easing: 'ease-out' }); a.onfinish = function () { r.remove(); };
    }
    function stop() { id++; clearTimeout(timer); resume = null; while (gP.firstChild) gP.removeChild(gP.firstChild); }
    function start() {
      stop(); if (!bewegt() || !folge.length) return; var tok = id, k = 0, C = farben();
      (function weiter() {
        if (tok !== id) return;
        if (document.hidden) { resume = weiter; return; }
        if (!sichtbar(svg)) { timer = setTimeout(weiter, 3000); return; }
        puls(pts[folge[k % folge.length]], C); k++; timer = setTimeout(weiter, 340);
      })();
    }
    var vis = function () { if (!document.hidden && resume) { var f = resume; resume = null; f(); } };
    document.addEventListener('visibilitychange', vis);
    return { start: start, stop: stop, root: root, ende: function () { stop(); if (ro) ro.disconnect(); mo.disconnect(); document.removeEventListener('visibilitychange', vis); } };
  }

  /* ── Vollansicht ───────────────────────────────────────────────
     Für Fenster unter 2100 px (iPad Pro, iPad mini): dort bleibt der Kopf ohne die Fläche. Ein Knopf in der Kopfzeile (lagebild.js) öffnet dieses große Fenster
     mit beiden Reitern und mehr Angaben: Welt = Karte, Angriffsarten mit Erklärung, Herkunftsländer; Meine Geräte = Zeitraffer, je Gerät Treffer und Bestand,
     alle Meldungen mit Urteil. Holt seine Daten selbst (eigene Instanzen von welt() und geraete()), während es offen ist alle 3 Minuten neu. */
  var ARTEN = {
    ssh: 'Anmeldeversuche per SSH, meist durch Durchprobieren von Passwörtern.',
    web: 'Angriffe auf Webserver: Suche nach bekannten Lücken in Webanwendungen, Passwörter raten.',
    sip: 'Angriffe auf Telefonanlagen (SIP), oft um auf fremde Kosten zu telefonieren.',
    mail: 'Angriffe auf Mailserver (SMTP, IMAP): Passwörter raten, Spam einschleusen.',
    bots: 'Auffällige automatische Zugriffe von Bots und Scannern, oft auf der Suche nach Schwachstellen.',
    andere: 'Alles übrige, etwa FTP, und Adressen, deren Art nicht bestimmt werden konnte.'
  };
  var GRAD = { hint: 'Hinweis', warn: 'Warnung', crit: 'kritisch' };
  var FILTER = [['alle', 'Alle'], ['betrifft', 'Betrifft dein Netz'], ['offen', 'Noch offen'], ['fremd', 'Nicht in deinem Netz']];
  var V = { tab: null };   // der zuletzt gewählte Reiter bleibt beim erneuten Öffnen erhalten

  function karteK(cls, titel) { var c = h('section', 'kv-card ' + cls); if (titel) c.appendChild(h('h3', null, titel)); return c; }
  function knopfK(text, fn) { var b = h('button', 'kv-btn', text); b.type = 'button'; b.addEventListener('click', fn); return b; }
  function offenE(e) { return (e.urteil === 'hint' || e.urteil === 'warn' || e.urteil === 'crit') && !e.bewertet; }
  function urteilText(e) { return e.bewertet && GRAD[e.urteil] ? 'von dir bewertet (Mindestgrad ' + GRAD[e.urteil] + ')' : URTEIL[e.urteil]; }
  function passt(e, f, geraet) {
    if (geraet && e.ziele.indexOf(geraet) < 0) return false;
    if (f === 'betrifft') return e.urteil !== 'grau';
    if (f === 'offen') return offenE(e);
    if (f === 'fremd') return e.urteil === 'grau';
    return true;
  }
  function werte(D) {   // je Gerät: Treffer, schlimmster Grad (eingeordnet zählt als in Ordnung) und noch nicht eingeordnete
    var s = {}; D.geraete.forEach(function (x) { s[x.id] = { n: 0, w: 'ok', offen: 0 }; });
    D.ereignisse.forEach(function (e) {
      e.ziele.forEach(function (z) { var t = s[z]; if (!t) return; t.n += e.zahl; if (RANG[wirksam(e)] > RANG[t.w]) t.w = wirksam(e); if (offenE(e)) t.offen += e.zahl; });
    });
    return s;
  }
  function zeileK(e, nm) {
    var r = h('div', 'kv-row'), m = h('div', 'kv-row-m'), k = h('div', 'kv-row-k'), z = h('div', 'kv-row-z'), t = h('div', 'kv-row-t');
    k.appendChild(h('b', null, e.titel)); k.appendChild(h('span', 'kv-q', QUELLE[e.quelle] || e.quelle));
    t.appendChild(h('b', null, urteilText(e) + ': ')); t.appendChild(document.createTextNode(e.bewertet ? e.text.replace(/\s*Von dir bewertet\.?\s*$/, '') : e.text));   // das Urteil davor sagt es schon
    m.appendChild(k); m.appendChild(h('div', 'kv-row-s', e.zeit + ' · ' + (e.kennung || e.zahl + ' Einträge'))); m.appendChild(t);
    e.ziele.forEach(function (id) { z.appendChild(h('span', 'kv-pill', nm[id] || id)); });
    r.appendChild(h('i', 'kv-dot f-' + wirksam(e))); r.appendChild(m); r.appendChild(z);
    return r;
  }

  function voll(host, opt) {
    opt = opt || {};
    var S = { welt: null, fluss: null, js: { welt: '', fluss: '' }, wl: null, ger: null, tab: opt.tab || V.tab, tick: null, aus: false, filter: 'alle', geraet: null, nm: {} };
    var root = h('div', 'kv'), kopf = h('div', 'kv-kopf'), tabs = h('div', 'pn-tabs'), tW = h('button', 'pn-tab', 'Welt'), tG = h('button', 'pn-tab', 'Meine Geräte'), stand = h('span', 'kv-stand');
    tW.type = tG.type = 'button'; tabs.appendChild(tW); tabs.appendChild(tG); kopf.appendChild(tabs); kopf.appendChild(stand);
    var pW = h('div', 'kv-pane'), pG = h('div', 'kv-pane'), leer = h('div', 'kv-leer', 'Daten werden geladen …');
    root.appendChild(kopf); root.appendChild(leer); root.appendChild(pW); root.appendChild(pG); host.appendChild(root);
    function rahmen() {   // welcher Reiter ist da, welcher steht vorn
      var a = { welt: !!S.welt, geraete: !!S.fluss };
      if (a.welt || a.geraete) {
        if (S.tab === 'welt' && !a.welt) S.tab = 'geraete';
        if (S.tab === 'geraete' && !a.geraete) S.tab = 'welt';
        if (!S.tab) S.tab = a.welt ? 'welt' : 'geraete';
        V.tab = S.tab;
      }
      var istW = S.tab === 'welt';
      kopf.hidden = !(a.welt || a.geraete); tabs.hidden = !(a.welt && a.geraete);
      tW.classList.toggle('on', istW); tG.classList.toggle('on', !istW); tW.setAttribute('aria-pressed', istW ? 'true' : 'false'); tG.setAttribute('aria-pressed', istW ? 'false' : 'true');
      pW.hidden = !(a.welt && istW); pG.hidden = !(a.geraete && !istW); leer.hidden = a.welt || a.geraete;
      if (istW && S.welt) stand.textContent = 'Stand ' + uhr(S.welt.stand) + ' Uhr · neue Daten stündlich';
      else if (!istW && S.fluss) stand.textContent = 'Stand ' + uhr(S.fluss.stand) + ' Uhr · Meldungen der letzten ' + S.fluss.tage_n + ' Tage';
      else stand.textContent = '';
    }
    function wechsle(name) {
      S.tab = name; rahmen();
      if (name === 'welt') { if (S.ger) S.ger.stop(); if (S.wl) S.wl.start(); } else { if (S.wl) S.wl.stop(); if (S.ger && bewegt()) S.ger.start(); }   // ohne Bewegung (Sparmodus, „Bewegung reduzieren“) bleibt das Ruhebild, der Knopf startet den Zeitraffer
    }
    tW.addEventListener('click', function () { wechsle('welt'); });
    tG.addEventListener('click', function () { wechsle('geraete'); });

    /* Welt */
    function baueWelt() {
      if (S.wl) { S.wl.ende(); S.wl = null; } while (pW.firstChild) pW.removeChild(pW.firstChild);
      var W = S.welt; if (!W) return;
      var g = h('div', 'kv-w'), c1 = h('div', 'kv-c'), c2 = h('div', 'kv-c'), box = karteK('kv-map kv-o1'), sumT = 0;
      S.wl = welt(box, W); c1.appendChild(box);
      W.typen.forEach(function (t) { sumT += t.n; }); sumT = Math.max(1, sumT);
      var arten = karteK('kv-o2', 'Angriffsarten in der letzten Stunde');
      W.typen.slice().sort(function (a, b) { return b.n - a.n; }).forEach(function (t) {
        var ix = IDX[t.id] == null ? 5 : IDX[t.id], r = h('div', 'kv-art'), k = h('div', 'kv-art-h'), bal = h('div', 'kv-balken'), fill = h('i', 'wl-t' + ix);
        k.appendChild(h('i', 'wl-d wl-t' + ix)); k.appendChild(h('b', null, t.name)); k.appendChild(h('span', 'kv-n', t.n + ' · ' + Math.round(100 * t.n / sumT) + ' %'));
        fill.style.width = (100 * t.n / sumT).toFixed(1) + '%'; bal.appendChild(fill);
        r.appendChild(k); r.appendChild(bal); r.appendChild(h('p', 'kv-art-t', ARTEN[t.id] || '')); arten.appendChild(r);
      });
      var lk = karteK('kv-o3', 'Meiste Adressen aus'), top = (W.laender || []).slice(0, 12), mx = Math.max.apply(null, top.map(function (l) { return l[2]; }).concat([1]));
      top.forEach(function (l, n) {
        var r = h('div', 'kv-land'), bal = h('div', 'kv-balken'), fill = h('i', 'kv-fill');
        fill.style.width = (100 * l[2] / mx).toFixed(1) + '%'; bal.appendChild(fill);
        r.appendChild(h('span', 'kv-rang', String(n + 1))); r.appendChild(h('span', 'kv-lname', l[1])); r.appendChild(bal); r.appendChild(h('b', 'kv-n', l[2] + ' %')); lk.appendChild(r);
      });
      if (!top.length) lk.appendChild(h('p', 'kv-p', 'Zu den Adressen dieser Stunde liegt keine Ortung vor.'));
      c1.appendChild(lk);
      var hilfe = karteK('kv-o4', 'So liest du die Karte');
      hilfe.appendChild(punkte([
        'Jeder Punkt ist ein Ort, von dem in der letzten Stunde Angriffe auf Server freiwilliger Melder kamen (blocklist.de). Je größer der Punkt, desto mehr Adressen.',
        'Das ist eine Stichprobe, keine Weltsumme: Die meisten Melder stehen in Europa, dort wirkt es dichter, als es ist. Der Ort stammt aus einer IP-Datenbank und ist ungefähr.',
        'Der helle Punkt „Heimnetz“ zeigt nur grob, wo dein Netz steht. Es gibt keine Linien dorthin: Dein Heimnetz liegt hinter dem Provider-NAT, dort greift von außen praktisch niemand an. Was tatsächlich offen steht, zeigt die Angriffskarte.'
      ]));
      var kn = h('div', 'kv-acts');
      if (opt.karte) kn.appendChild(knopfK('Angriffskarte öffnen', opt.karte));
      if (opt.sicherheit) kn.appendChild(knopfK('Sicherheit öffnen', opt.sicherheit));
      if (kn.firstChild) hilfe.appendChild(kn);
      var fein = [W.gesamt + ' Adressen gemeldet, ' + W.geortet + ' davon geortet.'];
      if (W.fehler) fein.push('Der letzte Abruf ist fehlgeschlagen (' + W.fehler + '), die Karte zeigt den vorigen Stand.');
      if (W.luecken && W.luecken.length) fein.push('Bei ' + W.luecken.join(', ') + ' fehlte die Angriffsart; diese Adressen zählen als Sonstige.');
      hilfe.appendChild(h('p', 'kv-fine', fein.join(' ')));
      c2.appendChild(arten); c2.appendChild(hilfe);
      g.appendChild(c1); g.appendChild(c2); pW.appendChild(g);
    }

    /* Meine Geräte */
    function baueGeraete() {
      if (S.ger) { S.ger.ende(); S.ger = null; } while (pG.firstChild) pG.removeChild(pG.firstChild);
      var D = S.fluss; if (!D) return;
      var g = h('div', 'kv-g'), fl = karteK('kv-flow'), devs = karteK('kv-devs', 'Deine Geräte'), devl = h('div', 'kv-devl');
      S.nm = {}; D.geraete.forEach(function (x) { S.nm[x.id] = KURZ[x.name] || x.name; });
      S.ger = geraete(fl, D);
      devs.appendChild(devl);
      var leg = karteK('kv-leg'), lt = h('div', 'kv-leg-t');
      lt.appendChild(h('b', null, 'So liest du den Fluss. ')); lt.appendChild(document.createTextNode('Jede Meldung (CISA KEV: bekannte, aktiv ausgenutzte Lücken; BSI/CERT-Bund: Warnungen für Anwender in Deutschland) wird mit dem Bestand des Wächters abgeglichen: ' + D.komponenten + ' Komponenten auf ' + D.geraete.length + ' Geräten.'));
      var lg = h('div', 'kv-leg-l');
      [['grau', 'nicht in deinem Netz'], ['ok', 'betrifft dich nicht (gepatcht, nicht betroffen oder von dir bewertet)'], ['hint', 'Hinweis'], ['warn', 'Warnung'], ['crit', 'kritisch']].forEach(function (p) {
        var s = h('span'); s.appendChild(h('i', 'kv-dot f-' + p[0])); s.appendChild(document.createTextNode(p[1])); lg.appendChild(s);
      });
      leg.appendChild(lt);
      if (opt.sicherheit) { var ac = h('div', 'kv-acts'); ac.appendChild(knopfK('Sicherheit öffnen', opt.sicherheit)); leg.appendChild(ac); }   // neben dem Text, die Farblegende darunter
      leg.appendChild(lg);
      var lst = karteK('kv-list'), lh = h('div', 'kv-list-h'), chips = h('div', 'kv-chips'), body = h('div', 'kv-rows');
      lh.appendChild(h('h3', null, 'Meldungen der letzten ' + D.tage_n + ' Tage')); lh.appendChild(chips); lst.appendChild(lh); lst.appendChild(body);
      var sum = { alle: D.gesehen, betrifft: D.passend, offen: D.offen, fremd: D.fremd };

      function zeigeGeraete() {
        var st = werte(D); while (devl.firstChild) devl.removeChild(devl.firstChild);
        D.geraete.forEach(function (x) {
          var s = st[x.id], on = S.geraet === x.id, b = h('button', 'kv-dev' + (on ? ' on' : '')), ic = sv('svg', { class: 'kv-dev-ic', viewBox: '-40 -32 80 64', 'aria-hidden': 'true' }), t = h('span', 'kv-dev-t');
          b.type = 'button'; b.setAttribute('aria-pressed', on ? 'true' : 'false'); ic.appendChild(zeichne(x.id, 0, 0)); b.appendChild(ic);
          t.appendChild(h('b', null, x.name)); t.appendChild(h('small', null, x.komp + ' Komponenten' + (s.offen ? ' · ' + s.offen + ' noch offen' : '')));
          b.appendChild(t); b.appendChild(h('span', 'kv-dev-z ' + (s.n ? 'f-' + s.w : 'leer'), s.n ? s.n + ' Treffer' : 'keine Treffer'));
          b.addEventListener('click', function () { S.geraet = on ? null : x.id; zeigeGeraete(); zeigeListe(); });
          devl.appendChild(b);
          if (on && x.namen && x.namen.length) {   // Bestand des gewählten Geräts
            var kp = h('div', 'kv-komp'); x.namen.forEach(function (n) { var z = h('div'); z.appendChild(h('span', null, n[0])); z.appendChild(h('code', null, n[1] || '–')); kp.appendChild(z); });
            devl.appendChild(kp);
          }
        });
      }
      function zeigeListe() {
        while (chips.firstChild) chips.removeChild(chips.firstChild); while (body.firstChild) body.removeChild(body.firstChild);
        FILTER.forEach(function (f) {
          var b = h('button', 'kv-chip' + (S.filter === f[0] ? ' on' : ''), f[1] + ' '); b.type = 'button'; b.setAttribute('aria-pressed', S.filter === f[0] ? 'true' : 'false'); b.appendChild(h('b', null, String(sum[f[0]])));
          b.addEventListener('click', function () { S.filter = f[0]; zeigeListe(); }); chips.appendChild(b);
        });
        if (S.geraet) {
          var c = h('button', 'kv-chip on', 'Gerät: ' + (S.nm[S.geraet] || S.geraet) + ' ×'); c.type = 'button'; c.title = 'Auswahl aufheben';
          c.addEventListener('click', function () { S.geraet = null; zeigeGeraete(); zeigeListe(); }); chips.appendChild(c);
        }
        var rows = D.ereignisse.map(function (e, i) { return [e, i]; }).filter(function (p) { return passt(p[0], S.filter, S.geraet); });
        rows.sort(function (a, b) { return (RANG[wirksam(b[0])] - RANG[wirksam(a[0])]) || (RANG[b[0].urteil] - RANG[a[0].urteil]) || (b[1] - a[1]); });   // noch Offenes zuerst, dann Eingeordnetes, zuletzt „nicht in deinem Netz“; darin das Neueste
        rows.forEach(function (p) { body.appendChild(zeileK(p[0], S.nm)); });
        if (!rows.length) body.appendChild(h('p', 'kv-p', 'Keine Meldungen für diese Auswahl.'));
      }
      zeigeGeraete(); zeigeListe();
      g.appendChild(fl); g.appendChild(devs); g.appendChild(leg); g.appendChild(lst); pG.appendChild(g);
    }

    function anwenden(W, F) {   // null = nicht erreichbar (alte Daten bleiben), aus/leer = nichts zu zeigen
      var neuW = false, neuG = false;
      if (W) { var aw = !!(W.aus || W.leer), jw = aw ? '' : JSON.stringify(W); if (jw !== S.js.welt) { S.js.welt = jw; S.welt = aw ? null : W; neuW = true; } }
      if (F) { var af = !!(F.aus || F.leer || !F.geraete || !F.geraete.length), jf = af ? '' : JSON.stringify(F); if (jf !== S.js.fluss) { S.js.fluss = jf; S.fluss = af ? null : F; neuG = true; } }
      if (S.fluss) S.fluss.tage_n = Math.max(1, Math.round((new Date(S.fluss.bis) - new Date(S.fluss.von)) / 86400000));
      if (!neuW && !neuG && (S.welt || S.fluss)) return;
      rahmen();
      if (neuW) baueWelt();
      if (neuG) baueGeraete();
      if (!S.welt && !S.fluss) leer.textContent = W === null && F === null ? 'Die Daten sind gerade nicht erreichbar.' : 'Hier gibt es nichts zu zeigen: Weltlage und Meldungsfluss sind nicht eingerichtet oder noch ohne Daten.';
      if (neuW && S.tab === 'welt' && S.wl) S.wl.start();
      if (neuG && S.tab === 'geraete' && S.ger && bewegt()) S.ger.start();
    }
    function lade() {
      var holt = function (pfad) { return fetch(pfad, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }).catch(function () { return null; }); };
      return Promise.all([holt('/api/weltlage'), holt('/api/fluss')]).then(function (r) { if (!S.aus) anwenden(r[0], r[1]); });
    }
    rahmen(); lade(); S.tick = setInterval(lade, 3 * 60 * 1000);
    return { ende: function () { S.aus = true; clearInterval(S.tick); if (S.wl) S.wl.ende(); if (S.ger) S.ger.ende(); S.wl = S.ger = null; }, wechsle: wechsle };
  }
  function punkte(zeilen) { var ul = h('ul', 'kv-ul'); zeilen.forEach(function (z) { ul.appendChild(h('li', null, z)); }); return ul; }

  /* ── Rahmen: Reiter, Wechsel, Daten holen ──────────────────── */
  var node = h('div', 'pn'); node.hidden = true;
  var P = { fluss: null, welt: null, ger: null, wl: null, js: { fluss: '', welt: '' }, ts: { fluss: 0, welt: 0 }, tab: null, manuell: false, timer: null, tok: 0 };
  var head = h('div', 'pn-head'), tabs = h('div', 'pn-tabs'), cap = h('span', 'pn-cap');
  var tw = h('button', 'pn-tab', 'Welt'), tg = h('button', 'pn-tab', 'Meine Geräte'); tw.type = tg.type = 'button';
  tabs.appendChild(tw); tabs.appendChild(tg); head.appendChild(tabs); head.appendChild(cap);
  var pw = h('div', 'pn-pane'), pg = h('div', 'pn-pane'); pg.hidden = true;
  node.appendChild(head); node.appendChild(pw); node.appendChild(pg);

  function verfuegbar() { return { welt: !!P.welt, geraete: !!P.fluss }; }
  function zeige(name, von) {
    var v = verfuegbar();
    if (name === 'welt' && !v.welt) name = 'geraete';
    if (name === 'geraete' && !v.geraete) name = 'welt';
    clearTimeout(P.timer); P.tok++;
    if (!v.welt && !v.geraete) { node.hidden = true; return; }
    node.hidden = false;
    var istW = name === 'welt';
    tabs.hidden = !(v.welt && v.geraete);
    tw.classList.toggle('on', istW); tg.classList.toggle('on', !istW); tw.setAttribute('aria-pressed', istW ? 'true' : 'false'); tg.setAttribute('aria-pressed', istW ? 'false' : 'true');
    pw.hidden = !istW; pg.hidden = istW; P.tab = name;
    cap.textContent = istW ? 'Was draußen los ist · letzte Stunde' : 'Was dich betrifft · seit ' + (P.fluss ? kurzIso(P.fluss.von) : '');
    if (istW) { if (P.ger) P.ger.stop(); if (P.wl) P.wl.start(); } else { if (P.wl) P.wl.stop(); if (P.ger) P.ger.start(); }
    if (von === 'hand') P.manuell = true;
    if (!P.manuell && bewegt() && v.welt && v.geraete) {   // von selbst weiter: Welt 16 s, Geräte so lange wie der Zeitraffer
      var tok = P.tok, wait = istW ? 16000 : ((P.ger && P.ger.dauer_s) || 26) * 1000;
      P.timer = setTimeout(function () { if (tok !== P.tok) return; if (!sichtbar(node) || document.hidden) { zeige(P.tab, 'auto'); return; } zeige(istW ? 'geraete' : 'welt', 'auto'); }, wait);
    }
  }
  tw.addEventListener('click', function () { zeige('welt', 'hand'); });
  tg.addEventListener('click', function () { zeige('geraete', 'hand'); });

  function setze(art, daten) {
    var aus = !daten || daten.aus || daten.leer, js = aus ? '' : JSON.stringify(daten);
    if (js === P.js[art]) return;   // nichts Neues: laufende Animation nicht stören
    P.js[art] = js;
    if (art === 'fluss') {
      if (P.ger) { P.ger.ende(); P.ger = null; } while (pg.firstChild) pg.removeChild(pg.firstChild);
      P.fluss = aus ? null : daten; if (P.fluss && P.fluss.geraete.length) P.ger = geraete(pg, P.fluss); else P.fluss = null;
    } else {
      if (P.wl) { P.wl.ende(); P.wl = null; } while (pw.firstChild) pw.removeChild(pw.firstChild);
      P.welt = aus ? null : daten; if (P.welt) P.wl = welt(pw, P.welt);
    }
    zeige(P.tab || (P.welt ? 'welt' : 'geraete'), 'auto');
  }

  function holen(art, pfad, maxAlter) {
    var jetzt = Date.now();
    if (jetzt - P.ts[art] < maxAlter) return;
    P.ts[art] = jetzt;
    fetch(pfad, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }).then(function (d) { setze(art, d); }, function () { /* Kern nicht erreichbar: alte Daten bleiben */ });
  }
  var BREIT = window.matchMedia ? matchMedia('(min-width: 2100px)') : { matches: true };   // dieselbe Schwelle wie in kopf.css
  function takt() {   // nur holen und rechnen, wenn die Fläche überhaupt zu sehen ist (zu schmales Fenster: nichts)
    if (document.hidden || !node.isConnected || !BREIT.matches) return;
    holen('fluss', '/api/fluss', 5 * 60 * 1000);
    holen('welt', '/api/weltlage', 10 * 60 * 1000);
  }
  setInterval(takt, 15000);
  (function anfang(n) {   // beim Start öfter nachsehen: der Kopf steht erst, wenn die Gesamtansicht geladen ist
    takt();
    if (n < 12 && !P.ts.fluss) setTimeout(function () { anfang(n + 1); }, 2000);
  })(0);
  window.addEventListener('resize', function () { setTimeout(takt, 400); });

  function knopf(v) {   // lagebild.js: braucht dieses Fenster den Knopf zur Vollansicht? Nur wo der Kopf keine Fläche hat (schmal) und es etwas zu zeigen gibt
    return !BREIT.matches && !!(v && ((v.welt && v.welt.an) || (v.fluss && v.fluss.an)));
  }

  window.Kopf = { node: node, takt: takt, setze: setze, voll: voll, knopf: knopf, breit: BREIT };   // setze: für Prüfungen im Browser (Daten von Hand einspeisen)
})();
