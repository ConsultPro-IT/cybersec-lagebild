/* Farbschema für alle Seiten: "Tageslicht" (Standard), "hell" oder "dunkel".
   Tageslicht = hell, solange es draußen hell ist, sonst dunkel. Die Sonnenhöhe wird hier im Browser aus Datum, Uhrzeit und
   den Koordinaten gerechnet (nichts geht ins Netz). Das Skript läuft vor dem ersten Zeichnen (kein Aufblitzen) und stellt
   bei Tageslicht von selbst um, ohne dass die Seite neu geladen werden muss. Dieselbe Datei liegt im Dashboard und im Lagebild. */
(function () {
  'use strict';
  var LAT = 51.17, LON = 10.45;          // Mitte Deutschlands als Beispiel: an den eigenen Ort anpassen (nur für das Tageslicht-Farbschema, nichts geht ins Netz)
  var DAWN = -3;                          // Sonnenhöhe in Grad, ab der die helle Ansicht gilt (Sonnenaufgang -0,83°, bürgerliche Dämmerung -6°)
  var KEY = 'theme_mode', MODES = ['sun', 'light', 'dark'];
  var COLOR = { dark: '#070a12', light: '#eef1f8' };   // Statusleiste (theme-color)
  var LABEL = { sun: 'Tageslicht', light: 'hell', dark: 'dunkel' };
  var root = document.documentElement, listeners = [], cur = null, mode = 'sun', fadeT = null, infoCache = null;

  function elevation(date) {   // Sonnenhöhe in Grad über dem Horizont (Näherung nach der Astronomischen Almanach-Formel, auf etwa 0,1° genau)
    var rad = Math.PI / 180;
    var d = date.getTime() / 86400000 + 2440587.5 - 2451545.0;   // Tage seit J2000
    var g = ((357.529 + 0.98560028 * d) % 360) * rad;              // mittlere Anomalie
    var q = (280.459 + 0.98564736 * d) % 360;                      // mittlere Länge
    var L = (q + 1.915 * Math.sin(g) + 0.020 * Math.sin(2 * g)) * rad;
    var e = (23.439 - 0.00000036 * d) * rad;
    var ra = Math.atan2(Math.cos(e) * Math.sin(L), Math.cos(L));
    var dec = Math.asin(Math.sin(e) * Math.sin(L));
    var gmst = (280.46061837 + 360.98564736629 * d) % 360;
    var ha = (gmst + LON) * rad - ra;
    var lat = LAT * rad;
    return Math.asin(Math.sin(lat) * Math.sin(dec) + Math.cos(lat) * Math.cos(dec) * Math.cos(ha)) / rad;
  }
  function themeAt(date, m) {
    m = m || mode;
    return m === 'sun' ? (elevation(date) > DAWN ? 'light' : 'dark') : m;
  }
  function nextSwitch(from) {   // wann Tageslicht das nächste Mal umschaltet (auf die Minute genau), null wenn in 36 Std. nicht
    var t0 = from.getTime(), now = themeAt(from, 'sun');
    for (var m = 1; m <= 36 * 60; m++) {
      var t = new Date(t0 + m * 60000);
      if (themeAt(t, 'sun') !== now) return { at: t, to: now === 'light' ? 'dark' : 'light' };
    }
    return null;
  }
  function readMode() { try { var m = localStorage.getItem(KEY); return MODES.indexOf(m) >= 0 ? m : 'sun'; } catch (e) { return 'sun'; } }
  function paintMeta(t) {   // Statusleiste/Adressleiste (iPad, Handy) folgt der gewählten Ansicht, nicht dem Systemschema
    try {
      var ms = document.querySelectorAll('meta[name="theme-color"]'), keep = null;
      for (var i = 0; i < ms.length; i++) { if (keep) ms[i].parentNode.removeChild(ms[i]); else keep = ms[i]; }
      if (!keep) { keep = document.createElement('meta'); keep.name = 'theme-color'; document.head.appendChild(keep); }
      keep.removeAttribute('media');
      keep.content = COLOR[t];
    } catch (e) { /* unwichtig */ }
  }
  function apply(animate) {
    var t = themeAt(new Date());
    if (t === cur) return false;
    var first = cur === null;
    cur = t;
    var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (animate && !first && !reduce) {   // sanfter Übergang beim Umschalten, nicht beim Laden
      root.classList.add('theme-fade');
      clearTimeout(fadeT);
      fadeT = setTimeout(function () { root.classList.remove('theme-fade'); }, 1400);
    }
    root.dataset.theme = t;
    paintMeta(t);
    return true;
  }
  function fire() {
    infoCache = null;
    for (var i = 0; i < listeners.length; i++) { try { listeners[i](info()); } catch (e) { /* ein Hörer darf die anderen nicht stören */ } }
  }
  function info() {
    var now = new Date();
    if (mode === 'sun' && (!infoCache || now - infoCache.t > 300000)) infoCache = { t: now, n: nextSwitch(now) };
    var n = mode === 'sun' && infoCache ? infoCache.n : null;
    var hm = n ? n.at.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' }) : '';
    var hint = mode === 'sun'
      ? 'Heller Modus bei Tageslicht, dunkler bei Nacht' + (n ? ' (nächster Wechsel auf ' + (n.to === 'light' ? 'hell' : 'dunkel') + ' gegen ' + hm + ' Uhr)' : '')
      : 'Fest ' + LABEL[mode];
    return { mode: mode, effective: cur, label: LABEL[mode], hint: hint, next: LABEL[MODES[(MODES.indexOf(mode) + 1) % MODES.length]] };
  }
  function set(m, persist) {
    if (MODES.indexOf(m) < 0) m = 'sun';
    mode = m;
    if (persist !== false) { try { localStorage.setItem(KEY, m); } catch (e) { /* gesperrt */ } }
    apply(true);
    fire();
  }
  function tick() { if (mode === 'sun' && apply(true)) fire(); }

  mode = readMode();
  apply(false);
  setInterval(tick, 30000);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) tick(); });
  window.addEventListener('focus', tick);
  window.addEventListener('pageshow', tick);
  window.addEventListener('storage', function (e) { if (e.key === KEY) { mode = readMode(); apply(true); fire(); } });   // zweiter Tab desselben Geräts
  window.Farbschema = {
    info: info,
    set: set,
    cycle: function () { set(MODES[(MODES.indexOf(mode) + 1) % MODES.length]); },
    onchange: function (fn) { listeners.push(fn); },
    elevation: elevation, themeAt: themeAt, nextSwitch: nextSwitch   // auch für Prüfungen
  };
})();
