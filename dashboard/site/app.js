/* Dashboard – Logik. Keine Bibliotheken, keine externen Skripte.
   Quellen: services.json (Kacheln), /status.json (Prüfungen + Kennzahlen),
   /speedtest.json, Open-Meteo und Brightsky (Wetter, direkt vom Browser). */
'use strict';

/* ── Hilfen ─────────────────────────────────────────────── */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const icon = (id, cls = '') => `<svg class="ic ${cls}" aria-hidden="true"><use href="#i-${id}"/></svg>`;
const nf = (n, d = 0) => (n == null || Number.isNaN(+n)) ? '–' : (+n).toLocaleString('de-DE', { minimumFractionDigits: d, maximumFractionDigits: d });
const clamp = (v, a = 0, b = 100) => Math.min(b, Math.max(a, v));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* gesperrt */ } },
};
async function getJSON(url, ms = 8000) {
  const r = await fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(ms) });
  if (!r.ok) throw new Error(url + ' ' + r.status);
  return r.json();
}
const S = { cfg: null, status: null, speed: null, weather: null, ops: null, wlan: null };

/* ── Farbschema: Tageslicht (Standard) → hell → dunkel, Logik in theme.js ── */
function paintTheme() {
  const i = Farbschema.info();
  $('#theme use').setAttribute('href', i.mode === 'sun' ? '#i-sunrise' : i.mode === 'light' ? '#i-sun' : '#i-moon');
  $('#theme').setAttribute('aria-label', 'Farbschema: ' + i.label + '. ' + i.hint + '. Klicken wechselt auf ' + i.next + '.');
  $('#theme').title = 'Farbschema: ' + i.label + ' – ' + i.hint;
}
$('#theme').addEventListener('click', () => Farbschema.cycle());
Farbschema.onchange(paintTheme);
paintTheme();

/* ── Uhr und Begrüßung ──────────────────────────────────── */
function tickClock() {
  const d = new Date(), h = d.getHours();
  const g = h < 5 ? 'Gute Nacht' : h < 11 ? 'Guten Morgen' : h < 17 ? 'Guten Tag' : h < 22 ? 'Guten Abend' : 'Gute Nacht';
  const wen = S.cfg?.anrede || S.cfg?.betreiber;
  $('#greet').textContent = wen ? `${g}, ${wen}` : g;
  $('#time').textContent = d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  $('#date').textContent = d.toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' });
}
tickClock();
setInterval(tickClock, 5000);

/* ── Schublade ──────────────────────────────────────────── */
const drawer = (() => {
  const el = $('#drawer'), scrim = $('#scrim');
  let last = null;
  function open(title, sub, html) {
    last = document.activeElement;
    $('#d-title').textContent = title;
    $('#d-sub').textContent = sub || '';
    $('#d-body').innerHTML = html;
    $('#d-body').scrollTop = 0;
    el.inert = false;
    el.classList.add('open');
    scrim.classList.add('open');
    document.body.classList.add('noscroll');
    $('#d-close').focus({ preventScroll: true });
  }
  function close() {
    if (!el.classList.contains('open')) return;
    el.classList.remove('open');
    scrim.classList.remove('open');
    document.body.classList.remove('noscroll');
    el.inert = true;
    last?.focus?.({ preventScroll: true });
  }
  scrim.addEventListener('click', close);
  $('#d-close').addEventListener('click', close);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
  return { open, close, get isOpen() { return el.classList.contains('open'); } };
})();

/* ── Kacheln ────────────────────────────────────────────── */
function tileHtml(it) {
  const q = [it.name, it.desc, it.kw, it.host].join(' ').toLowerCase();
  return `<a class="tile" id="t-${esc(it.id)}" style="--h:${+it.hue || 220}" href="${esc(it.url)}" target="_blank" rel="noopener noreferrer" data-q="${esc(q)}" data-id="${esc(it.id)}">
    <span class="ticon">${icon(it.icon || 'server')}</span>
    <span class="tbody">
      <span class="tname">${esc(it.name)}</span>
      <span class="tdesc">${esc(it.desc || '')}</span>
      <span class="tmeta"><b>${esc(it.host || '')}</b><span class="ms" data-ms="${esc(it.id)}"></span></span>
    </span>
    <i class="dot" data-dot="${esc(it.id)}" role="img" aria-label="Status unbekannt"></i>
    ${icon('arrow', 'tgo')}
  </a>`;
}
function renderGroups() {
  $('#groups').innerHTML = orderedGroups().map(g => `
    <section class="group ${g.items.length ? '' : 'is-empty'}" data-gid="${esc(g.id)}" aria-label="${esc(g.name)}">
      <h2 class="group-h">${esc(g.name)}</h2>
      <div class="tiles">${g.items.map(tileHtml).join('')}</div>
    </section>`).join('');
}

/* Suche: filtert live, Enter öffnet den ersten Treffer, "/" springt ins Feld */
function filterTiles(value) {
  const q = value.trim().toLowerCase();
  let shown = 0;
  $$('.tile').forEach(t => { const hit = !q || t.dataset.q.includes(q); t.hidden = !hit; if (hit) shown++; });
  $$('.group').forEach(g => { g.hidden = !$$('.tile:not([hidden])', g).length; });
  $('#empty').hidden = shown > 0;
  $('#empty').textContent = `Kein Dienst gefunden für „${value.trim()}“.`;
}
$('#q').addEventListener('input', e => filterTiles(e.target.value));
$('#q').addEventListener('keydown', e => {
  if (e.key === 'Enter') {
    const first = $('.tile:not([hidden])');
    if (first) window.open(first.href, '_blank', 'noopener');
  } else if (e.key === 'Escape') {
    e.target.value = '';
    filterTiles('');
    e.target.blur();
  }
});
document.addEventListener('keydown', e => {
  if (e.key === '/' && !e.ctrlKey && !e.metaKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) {
    e.preventDefault();
    $('#q').focus();
  }
});

/* ── Status und Kennzahlen ──────────────────────────────── */
let lastFull = 0, lastStatusPoll = 0;   // Zeitpunkte (ms) der letzten Komplett- bzw. Statusabfrage
function paintFoot(st = S.status) {
  const t = ms => new Date(ms).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  const parts = [];
  if (lastFull) parts.push(`Alles aktualisiert ${t(lastFull)}`);
  if (st?.ts) parts.push(`Status ${t(st.ts * 1000)}`);
  parts.push('erneuert sich alle 5 Min.');
  parts.push('Wetter: Open-Meteo, DWD via Brightsky');
  $('#foot').textContent = parts.join(' · ');
}

function setDot(el, state, label) {
  el.className = 'dot' + (state ? ' ' + state : '');
  el.setAttribute('aria-label', label);
}
function msText(r) { return r?.ms != null ? `${r.ms} ms` : ''; }

function chipHtml(it, r) {
  const state = !r ? '' : r.up ? 'ok' : 'bad';
  const sub = !r ? '' : r.up ? msText(r) : 'nicht erreichbar';
  return `<span class="chip" data-chip="${esc(it.id)}"><i class="dot ${state}"></i>${esc(it.name)}${sub ? ` <small>${esc(sub)}</small>` : ''}</span>`;
}

function applyStatus(st) {
  const svc = st?.services || {};
  const stale = !st?.ts || (Date.now() / 1000 - st.ts) > 120;
  const tiles = S.cfg.groups.flatMap(g => g.items);
  const all = [...tiles, ...(S.cfg.hosts || []), ...(S.cfg.background || [])];
  const down = all.filter(it => svc[it.id] && !svc[it.id].up).map(it => it.name);
  const known = all.filter(it => svc[it.id]).length;

  // Kacheln
  tiles.forEach(it => {
    const r = svc[it.id];
    const tile = $(`#t-${CSS.escape(it.id)}`);
    if (!tile) return;
    const dot = $(`[data-dot="${CSS.escape(it.id)}"]`, tile);
    const ms = $(`[data-ms="${CSS.escape(it.id)}"]`, tile);
    if (!r || stale) { setDot(dot, '', 'Status unbekannt'); ms.textContent = ''; tile.classList.remove('down'); return; }
    setDot(dot, r.up ? 'ok' : 'bad', r.up ? `${it.name} erreichbar` : `${it.name} nicht erreichbar`);
    ms.textContent = r.up ? msText(r) : 'nicht erreichbar';
    tile.classList.toggle('down', !r.up);
  });

  // Chips: Geräte und Hintergrunddienste
  $('#hosts').innerHTML = (S.cfg.hosts || []).map(it => chipHtml(it, stale ? null : svc[it.id])).join('');
  $('#bg').innerHTML = (S.cfg.background || []).map(it => chipHtml({ ...it, name: `${it.name}` }, stale ? null : svc[it.id])).join('');

  // Statuszeile oben
  const pill = $('#pill');
  if (!st || stale || !known) {
    setDot($('.dot', pill), '', 'Status unbekannt');
    $('.txt', pill).textContent = st ? 'Status veraltet' : 'Status nicht verfügbar';
    pill.title = 'Der Status-Dienst liefert keine aktuellen Werte.';
    $('#summary').textContent = 'Der Status-Dienst antwortet nicht – Kacheln funktionieren trotzdem.';
  } else {
    const bad = down.length > 0;
    setDot($('.dot', pill), bad ? 'bad' : 'ok', bad ? 'Störung' : 'Alles in Ordnung');
    $('.txt', pill).textContent = bad ? `${down.length} ${down.length === 1 ? 'Dienst gestört' : 'Dienste gestört'}` : 'Alles in Ordnung';
    pill.title = bad ? 'Nicht erreichbar: ' + down.join(', ') : 'Alle geprüften Dienste antworten.';
    const up = known - down.length;
    const nas = st.metrics?.nas;
    $('#summary').textContent = bad
      ? `${down.join(', ')} ${down.length === 1 ? 'antwortet' : 'antworten'} nicht.`
      : `${up} von ${known} Diensten erreichbar${nas?.containers ? ` · ${nas.containers} Container auf dem NAS` : ''}`;
  }
  paintFoot(st);

  applyMetrics(st?.metrics, stale);
}

/* Kennzahlen-Balken */
function meterHtml(key, label) {
  return `<div class="meter" data-m="${key}"><div class="mt"><span>${label}</span><b>–</b></div><div class="bar"><i></i></div></div>`;
}
function statHtml(key, label) {
  return `<div class="stat"><span>${label}</span><b data-s="${key}">–</b></div>`;
}
function buildSystems() {
  $('#nas-meters').innerHTML = meterHtml('nas.cpu', 'Prozessor') + meterHtml('nas.mem', 'Arbeitsspeicher')
    + `<div class="stats3">${statHtml('nas.containers', 'Container')}${statHtml('nas.checks', 'Dienste')}${statHtml('nas.uptime', 'Laufzeit')}</div></div>`;
  $('#spark-meters').innerHTML = meterHtml('spark.gpu', 'GPU-Auslastung') + meterHtml('spark.mem', 'Arbeitsspeicher') + meterHtml('spark.cpu', 'Prozessor')
    + `<div class="stats3">${statHtml('spark.temp', 'GPU-Temp.')}${statHtml('spark.power', 'Leistung')}${statHtml('spark.requests', 'Anfragen')}</div></div>`;
  $('#jetson-meters').innerHTML = meterHtml('jetson.gpu', 'GPU-Auslastung') + meterHtml('jetson.mem', 'Arbeitsspeicher') + meterHtml('jetson.cpu', 'Prozessor')
    + `<div class="stats3">${statHtml('jetson.temp', 'Temperatur')}${statHtml('jetson.power', 'Leistung')}${statHtml('jetson.containers', 'Container')}</div></div>`;
  $('#dbserver-meters').innerHTML = meterHtml('dbserver.cpu', 'Prozessor') + meterHtml('dbserver.mem', 'Arbeitsspeicher') + meterHtml('dbserver.datadisk', 'Datenplatte')
    + `<div class="stats3">${statHtml('dbserver.disk', 'Systemplatte')}${statHtml('dbserver.load', 'Last je Kern')}${statHtml('dbserver.uptime', 'Laufzeit')}</div></div>`;
  $('#sql-meters').innerHTML = meterHtml('sql.cpu', 'Prozessor (SQL Server)') + meterHtml('sql.mem', 'Speicher gegen das Limit') + meterHtml('sql.logpct', 'Protokoll belegt')
    + `<div class="stats3">${statHtml('sql.conn', 'Verbindungen')}${statHtml('sql.batch', 'Abfragen/s')}${statHtml('sql.logmb', 'Größtes Protokoll')}</div></div>`;
}
function setMeter(key, val, stale, warn = 75, bad = 90) {
  const el = $(`[data-m="${key}"]`);
  if (!el) return;
  const v = stale || val == null ? null : val;
  $('b', el).textContent = v == null ? '–' : `${nf(v)} %`;
  $('i', el).style.width = v == null ? '0%' : `${clamp(v)}%`;
  el.dataset.lv = v == null ? '' : v >= bad ? 'bad' : v >= warn ? 'warn' : 'ok';
}
function fmtMb(mb) {
  return mb == null ? '–' : mb >= 1048576 ? `${nf(mb / 1048576, 1)} TB` : mb >= 1024 ? `${nf(mb / 1024, 1)} GB` : `${nf(mb)} MB`;
}
function setStat(key, text) {
  const el = $(`[data-s="${key}"]`);
  if (el) el.textContent = text;
}
function fmtUp(sec, short = false) {
  const d = Math.floor(sec / 86400), h = Math.floor(sec % 86400 / 3600);
  return d > 0 ? (short ? `${d} Tg.` : `${d} Tg. ${h} Std.`) : `${h} Std.`;
}
function fmtUptime(sec) {
  return sec == null ? '' : `läuft seit ${fmtUp(sec, true)}`;
}
function applyMetrics(m, stale) {
  const nas = (!stale && m?.nas) || {}, sp = (!stale && m?.spark) || {};
  setMeter('nas.cpu', nas.cpu, stale);
  setMeter('nas.mem', nas.mem, stale);
  setStat('nas.containers', nas.containers != null ? nf(nas.containers) : '–');
  setStat('nas.uptime', nas.uptime != null ? fmtUp(nas.uptime, true) : '–');
  const nasTiles = (S.cfg?.groups || []).flatMap(g => g.items).filter(it => it.host === 'NAS');
  const nasUp = nasTiles.filter(it => S.status?.services?.[it.id]?.up).length;
  setStat('nas.checks', stale || !nasTiles.length ? '–' : `${nasUp} / ${nasTiles.length}`);
  setMeter('spark.gpu', sp.gpu, stale);
  setMeter('spark.mem', sp.mem, stale);
  setMeter('spark.cpu', sp.cpu, stale);
  setStat('spark.temp', sp.temp != null ? `${nf(sp.temp)} °C` : '–');
  setStat('spark.power', sp.power != null ? `${nf(sp.power)} W` : '–');
  setStat('spark.requests', sp.requests != null ? nf(sp.requests) : '–');
  $('#spark-sub').textContent = sp.uptime != null ? fmtUptime(sp.uptime) : 'KI-Rechner';
  const jt = (!stale && m?.jetson) || {};
  setMeter('jetson.gpu', jt.gpu, stale);
  setMeter('jetson.mem', jt.mem, stale);
  setMeter('jetson.cpu', jt.cpu, stale);
  setStat('jetson.temp', jt.temp != null ? `${nf(jt.temp)} °C` : '–');
  setStat('jetson.power', jt.power != null ? `${nf(jt.power, 1)} W` : '–');
  setStat('jetson.containers', jt.containers != null ? nf(jt.containers) : '–');
  $('#jetson-sub').textContent = jt.uptime != null ? `${jt.mode ? jt.mode + ' · ' : ''}${fmtUptime(jt.uptime)}`
    : (stale ? 'KI-Rechner' : 'keine Messwerte');
  const db = (!stale && m?.dbserver) || {}, sq = (!stale && m?.sql) || {};
  setMeter('dbserver.cpu', db.cpu, stale, 85, 95);
  setMeter('dbserver.mem', db.mem, stale, 92, 97);
  setMeter('dbserver.datadisk', db.datadisk, stale, 80, 92);
  setStat('dbserver.disk', db.disk != null ? `${nf(db.disk)} %` : '–');
  setStat('dbserver.load', db.load != null ? nf(db.load, 2) : '–');
  setStat('dbserver.uptime', db.uptime != null ? fmtUp(db.uptime, true) : '–');
  $('#dbserver-sub').textContent = db.uptime != null ? fmtUptime(db.uptime) : (stale ? 'Datenbank-Server' : 'keine Messwerte');
  setMeter('sql.cpu', sq.cpu, stale, 85, 95);
  setMeter('sql.mem', sq.mem, stale, 101, 101);          // SQL Server nutzt den Speicher bis zum Limit: keine Warnfarbe
  setMeter('sql.logpct', sq.logpct, stale, 70, 90);
  setStat('sql.conn', sq.conn != null ? nf(sq.conn) : '–');
  setStat('sql.batch', sq.batch != null ? nf(sq.batch, 1) : '–');
  setStat('sql.logmb', fmtMb(sq.logmb));
  $('#sql-sub').textContent = sq.up === 1 ? `${sq.dbs != null ? nf(sq.dbs) + ' Datenbanken · ' : ''}${fmtMb(sq.datamb)}`
    : (sq.up === 0 ? 'keine Antwort' : (stale ? 'Datenbanken' : 'keine Messwerte'));
  const chip = $('#sys-chip');
  if (!stale && m && Object.keys(m).length === 0) { chip.hidden = false; chip.className = 'chip warn'; chip.textContent = 'Prometheus ohne Daten'; }
  else chip.hidden = true;
}

async function pollStatus() {
  lastStatusPoll = Date.now();
  try { S.status = await getJSON('status.json', 6000); } catch { S.status = null; }
  applyStatus(S.status);
}

/* ── Betrieb (Zusammenfassung; Einzelheiten auf betrieb.html) ── */
function clockLabel(ts) {
  const d = new Date(ts * 1000), now = new Date(), tm = new Date(now);
  tm.setDate(now.getDate() + 1);
  const t = d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  return d.toDateString() === now.toDateString() ? t : d.toDateString() === tm.toDateString() ? `morgen ${t}` : `${d.toLocaleDateString('de-DE', { weekday: 'short' })} ${t}`;
}
const OPS_SHORT = { nas: 'NAS', spark: 'Spark', jetson: 'Jetson', vm: 'VM', laptop: 'Laptop', netz: 'Netz' };
const MINUTELY_RE = /^(alle \d+ Min\.|jede Minute)$/;
function inLabel(sec) {
  sec = Math.max(0, Math.round(sec));
  if (sec < 90) return 'in Kürze';
  if (sec < 5400) return `in ${Math.round(sec / 60)} Min.`;
  if (sec < 172800) return `in ${Math.round(sec / 3600)} Std.`;
  return `in ${Math.round(sec / 86400)} Tg.`;
}
/* Ring: Anteile gesund / Hinweis / gestört / unbekannt an allen aktiven Einträgen (pausierte zählen nicht mit) */
function opsRing(s, active) {
  const R = 36, C = 2 * Math.PI * R, parts = [['ok', s.ok], ['warn', s.warn], ['fail', s.fail], ['unk', s.unknown]].filter(p => p[1] > 0);
  const gap = parts.length > 1 ? 2.2 : 0;
  let off = 0;
  const arcs = parts.map(([k, n]) => {
    const len = C * n / active, seg = `<circle class="rg rg-${k}" cx="46" cy="46" r="${R}" stroke-dasharray="${Math.max(len - gap, 0.5).toFixed(2)} ${(C - len + gap).toFixed(2)}" stroke-dashoffset="${(-off).toFixed(2)}"/>`;
    off += len;
    return seg;
  }).join('');
  return `<svg viewBox="0 0 92 92" aria-hidden="true"><circle class="rg rg-track" cx="46" cy="46" r="${R}"/>${arcs}</svg>`;
}
function renderOps() {
  const body = $('#ops-body'), pill = $('#ops-pill'), d = S.ops;
  if (!d?.summary || !Array.isArray(d.hosts)) { body.innerHTML = '<p class="muted">Betriebsdaten nicht verfügbar.</p>'; pill.innerHTML = ''; return; }
  const nowS = Date.now() / 1000, s = d.summary, active = Math.max(1, s.total - (s.off || 0));
  const stale = nowS - (d.ts || 0) > 90;

  // Hinweise: erst Gestörtes, dann Hinweise, dann Unbekanntes; Rechner, die ausfallen dürfen, bleiben außen vor
  const issues = [];
  d.hosts.forEach(h => {
    const short = OPS_SHORT[h.id] || h.name;
    if (!h.reach?.up && !h.optional) issues.push({ lv: 'fail', name: `${short}: Agent antwortet nicht`, detail: 'Rechner aus oder Dienst gestoppt?' });
    (h.items || []).forEach(i => { if (i.status === 'fail' || i.status === 'warn' || i.status === 'unknown') issues.push({ lv: i.status, name: i.name, detail: i.detail || (i.status === 'unknown' ? 'kein Nachweis' : ''), host: short }); });
  });
  const rank = { fail: 0, warn: 1, unknown: 2 };
  issues.sort((a, b) => rank[a.lv] - rank[b.lv]);

  const nFail = issues.filter(i => i.lv === 'fail').length, nHint = issues.length - nFail;
  const level = stale ? 'warn' : nFail ? 'bad' : nHint ? 'warn' : 'ok';
  const pillText = stale ? 'Daten veraltet' : nFail ? `${nFail} gestört` : nHint ? `${nHint} ${nHint === 1 ? 'Hinweis' : 'Hinweise'}` : 'Alles gesund';
  pill.innerHTML = `<span class="chip ${level === 'bad' ? 'bad' : level === 'warn' ? 'warn' : 'ok'}"><i class="dot ${level}"></i>${esc(pillText)}</span>`;

  // Rechner-Zeilen
  const hosts = d.hosts.map(h => {
    const items = (h.items || []).filter(i => i.status !== 'off');
    const ok = items.filter(i => i.status === 'ok').length;
    const bad = items.some(i => i.status === 'fail') || (!h.reach?.up && !h.optional);
    const warn = items.some(i => i.status === 'warn' || i.status === 'unknown');
    const down = !h.reach?.up;
    const lv = down ? (h.optional ? 'idle' : 'bad') : bad ? 'bad' : warn ? 'warn' : 'ok';
    const label = down ? (h.optional ? 'aus' : 'weg') : lv === 'ok' ? '' : `${ok}/${items.length}`;   // bei gesunden Rechnern ist „n/n“ nur Rauschen
    const tip = down ? `${h.name}${h.optional ? ' – aus oder nicht im Heimnetz' : ' – Agent antwortet nicht'}` : `${h.name} – ${ok} von ${items.length} in Ordnung`;
    return `<div class="ob-host lv-${lv}" title="${esc(tip)}"><i class="dot ${lv === 'ok' ? 'ok' : lv === 'warn' ? 'warn' : lv === 'bad' ? 'bad' : ''}"></i><b>${esc(OPS_SHORT[h.id] || h.name)}</b>${label ? `<span>${esc(label)}</span>` : ''}</div>`;
  }).join('');

  // Zu prüfen
  const shown = issues.slice(0, 3), more = issues.length - shown.length;
  const attention = issues.length
    ? `<div class="ob-sec"><span>Zu prüfen</span><em>${issues.length}</em></div><div class="ob-att">${shown.map(i => `<div class="ob-issue lv-${i.lv}"><i class="dot ${i.lv === 'fail' ? 'bad' : i.lv === 'warn' ? 'warn' : ''}"></i><div><b title="${esc(i.name)}">${esc(i.name)}</b><small title="${esc(i.detail)}">${esc(i.host ? i.host + (i.detail ? ' · ' : '') : '')}${esc(i.detail)}</small></div></div>`).join('')}${more > 0 ? `<div class="ob-more">+ ${more} weitere</div>` : ''}</div>`
    : '<div class="ob-calm"><svg class="ic" aria-hidden="true"><use href="#i-check"/></svg><span>Alles läuft wie geplant, keine offenen Punkte.</span></div>';

  // Als Nächstes (Minuten-Takt der Wächter und Exporte lenkt nur ab)
  const minutely = new Set();
  d.hosts.forEach(h => (h.items || []).forEach(i => { if (MINUTELY_RE.test(i.schedule || '')) minutely.add(i.id); }));
  const n = (d.next || []).find(x => !minutely.has(x.id) && x.ts > nowS);
  const nextHtml = n ? `<div class="ob-next"><span class="ob-nl">Als Nächstes</span><time>${esc(clockLabel(n.ts))}</time><span class="ob-nn" title="${esc(n.name)}">${esc(n.name)}</span><span class="ob-ni">${esc(inLabel(n.ts - nowS))}</span></div>` : '';

  const extra = [s.off ? `${s.off} pausiert` : '', s.unknown ? `${s.unknown} unbekannt` : ''].filter(Boolean).join(' · ');
  body.innerHTML = `
    <div class="ob-hero">
      <div class="ob-ring ${level}">${opsRing(s, active)}<div class="ob-pct"><b>${Math.min(s.ok === active ? 100 : 99, Math.floor(100 * s.ok / active))}<small>%</small></b></div></div>
      <div class="ob-hero-t"><div class="ob-count"><b>${s.ok}</b><span>von ${active}</span></div><p>Diensten und Aufgaben in Ordnung${extra ? `<br><small>${esc(extra)}</small>` : ''}</p></div>
    </div>
    <div class="ob-hosts">${hosts}</div>
    ${attention}
    ${nextHtml}`;
}
/* Hardware-Gesundheit in der Systeme-Kachel: ein Chip je Komponente im Stil von "Geräte im Netz"
   (Einträge der Gruppe "Hardware" aus ops.json). Hinweise und Störungen stehen als Zeile darunter,
   ein Klick auf einen Chip blendet Einzelheiten ein oder aus. */
const hwSel = new Set();
const HW_SHORT = [
  [/^RAID (\d)\b.*/, 'RAID $1'],
  [/^Dateisystem\b.*/, 'Dateisystem'],
  [/^Festplatte\s+/, 'HDD '],
  [/^NVMe-Cache\s+/, 'Cache '],
  [/^Interne SSD$/, 'SSD'],
  [/^NVMe-SSD$/, 'NVMe'],
  [/^Speicher- und Busfehler.*/, 'RAM/Bus'],
  [/^Kernel-Meldungen.*/, 'Kernel'],
  [/^Überstrom-Drosselung$/, 'Überstrom'],
  [/^SoC\b.*/, 'SoC'],
  [/\s*\(.*\)\s*$/, ''],
];
function hwShort(name) {
  for (const [re, to] of HW_SHORT) if (re.test(name)) return name.replace(re, to).trim();
  return name;
}
function renderHealth() {
  const el = $('#hw');
  if (!el) return;
  const rows = [];
  let total = 0, nFail = 0, nWarn = 0, nUnk = 0, hottest = null;
  [['nas', 'NAS'], ['spark', 'Spark'], ['jetson', 'Jetson']].forEach(([hid, label]) => {
    const host = S.ops?.hosts?.find(h => h.id === hid);
    const items = (host?.items || []).filter(i => i.group === 'Hardware');
    if (!items.length) return;
    const unknown = items.filter(i => i.status === 'unknown');
    const chips = items.map(i => {
      const lv = i.status === 'ok' ? 'ok' : i.status === 'warn' ? 'warn' : i.status === 'fail' ? 'bad' : '';
      const t = i.health?.temp;
      const facts = (i.health?.facts || []).map(f => `${f[0]}: ${f[1]}`).join('\n');
      const tip = [i.desc ? `${i.name} – ${i.desc}` : i.name, i.detail, facts].filter(Boolean).join('\n');
      const sel = hwSel.has(i.id);
      return `<button type="button" class="chip hw-chip${lv === 'warn' || lv === 'bad' ? ' ' + lv : ''}${sel ? ' sel' : ''}" data-hwid="${esc(i.id)}" aria-pressed="${sel}" title="${esc(tip)}">`
        + `<i class="dot ${lv}"></i>${esc(hwShort(i.name))}${t != null ? ` <small>${t} °C</small>` : ''}</button>`;
    }).join('');
    const lines = items.filter(i => (i.status === 'warn' || i.status === 'fail' || hwSel.has(i.id))).map(i => {
      const facts = (i.health?.facts || []).map(f => `${f[0]}: ${f[1]}`).join(' · ');
      return `<div class="hw-d lv-${i.status}"><b>${esc(i.name)}</b> ${esc(i.detail)}${hwSel.has(i.id) && facts ? `<small>${esc(facts)}</small>` : ''}</div>`;
    });
    if (unknown.length) lines.push(`<div class="hw-d lv-unknown">${unknown.length === items.length ? 'Keine aktuellen Messwerte' : `${unknown.length} ${unknown.length === 1 ? 'Komponente' : 'Komponenten'} ohne aktuelle Messwerte`}</div>`);
    rows.push(`<div class="hw-host"><span class="hw-hn">${label}</span><div><div class="chips">${chips}</div>${lines.length ? `<div class="hw-det">${lines.join('')}</div>` : ''}</div></div>`);
    total += items.length;
    nFail += items.filter(i => i.status === 'fail').length;
    nWarn += items.filter(i => i.status === 'warn').length;
    nUnk += unknown.length;
    items.forEach(i => { const t = i.health?.temp; if (t != null && (hottest == null || t > hottest)) hottest = t; });
  });
  $('#hw-head').hidden = !rows.length;
  el.innerHTML = rows.join('');
  if (!rows.length) return;
  const lv = nFail ? 'bad' : (nWarn || nUnk) ? 'warn' : 'ok';
  const txt = nFail ? `${nFail} kritisch` : nWarn ? `${nWarn} ${nWarn === 1 ? 'Hinweis' : 'Hinweise'}` : nUnk ? 'keine Messwerte' : 'alles gesund';
  const chip = $('#hw-chip');
  chip.className = `chip ${lv}`;
  chip.innerHTML = `<i class="dot ${lv}"></i>${esc(txt)}`;
  $('#hw-sum').textContent = `${total} Komponenten${hottest != null ? ` · wärmste Stelle ${hottest} °C` : ''}`;
  el.onclick = e => {
    const b = e.target.closest('[data-hwid]');
    if (!b) return;
    const id = b.dataset.hwid;
    if (hwSel.has(id)) hwSel.delete(id); else hwSel.add(id);
    renderHealth();
  };
}
async function pollOps() {
  try { S.ops = await getJSON('ops.json', 8000); } catch { /* alten Stand behalten */ }
  renderOps();
  renderHealth();
}

/* ── WLAN (Zusammenfassung; Einzelheiten auf wlan.html) ── */
const mbFmt = mb => mb >= 1024 ? `${(mb / 1024).toLocaleString('de-DE', { maximumFractionDigits: 1 })} GB` : `${Math.round(mb)} MB`;
function wlanSpark(traffic) {
  const v = (traffic || []).map(p => p.down);
  if (v.length < 3) return '';
  const W = 400, H = 58, max = Math.max(...v, 1);
  const pts = v.map((y, i) => `${((i / (v.length - 1)) * W).toFixed(1)},${(H - 4 - (y / max) * (H - 10)).toFixed(1)}`);
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><path class="area" d="M0,${H} L${pts.join(' L')} L${W},${H} Z"/><polyline class="line" points="${pts.join(' ')}"/></svg>`;
}
function renderWlan() {
  const body = $('#wlan-body'), pill = $('#wlan-pill'), d = S.wlan;
  if (!d || !Array.isArray(d.aps) || (!d.aps.length && !d.ok)) { body.innerHTML = '<p class="muted">WLAN-Daten nicht verfügbar.</p>'; pill.innerHTML = ''; return; }
  const stale = !d.ok || Date.now() / 1000 - (d.ts || 0) > 300;
  const s = d.summary || {}, bad = (d.findings || []).filter(f => f.level !== 'info');
  const nFail = bad.filter(f => f.level === 'fail').length;
  const lv = stale ? 'warn' : nFail ? 'bad' : bad.length ? 'warn' : 'ok';
  const txt = stale ? 'Daten veraltet' : nFail ? 'Störung' : bad.length ? `${bad.length} ${bad.length === 1 ? 'Hinweis' : 'Hinweise'}` : 'Alles gut';
  pill.innerHTML = `<span class="chip ${lv === 'ok' ? 'ok' : lv}"><i class="dot ${lv}"></i>${esc(txt)}</span>`;
  const aps = d.aps.map(a => {
    const c = a.state === 'ok' ? '' : a.state === 'fail' ? ' lv-bad' : ' lv-warn';
    const t = a.state === 'fail' ? 'offline' : `${a.clients} ${a.clients === 1 ? 'Gerät' : 'Geräte'}`;
    return `<span class="ob-host${c}" title="${esc(`${a.name} (${a.model}) · ${a.ip || ''} · ${a.status_text}`)}"><i class="dot ${a.state === 'ok' ? 'ok' : a.state === 'fail' ? 'bad' : 'warn'}"></i><b>${esc(a.name)}</b><span>${esc(t)}</span></span>`;
  }).join('');
  const ssid = (s.ssids || []).map(x => x.name).join(', ');
  const ssidInfo = (s.ssids || [])[0] ? `${esc(ssid)} · ${esc(s.ssids[0].bands)}` : 'WLAN';
  const shown = bad.slice(0, 2).map(f => `<div class="ob-issue ${f.level === 'fail' ? 'lv-fail' : ''}"><i class="dot ${f.level === 'fail' ? 'bad' : 'warn'}"></i><div><b title="${esc(f.text)}">${esc(f.text)}</b></div></div>`).join('');
  const more = bad.length > 2 ? `<div class="ob-more">+ ${bad.length - 2} weitere</div>` : '';
  body.innerHTML = `
    <div class="ob-hero"><div class="ob-hero-t">
      <div class="ob-count"><b>${s.wifi_clients ?? '–'}</b><span>${s.wifi_clients === 1 ? 'Gerät' : 'Geräte'} im WLAN</span></div>
      <p>${ssidInfo}<br><small>${s.aps_online ?? '–'} von ${s.aps ?? '–'} Access Points online${s.util != null ? ` · Funklast ${s.util} %` : ''}</small></p>
    </div></div>
    <div class="ob-hosts">${aps}</div>
    ${d.traffic?.length ? `<div class="wl-traffic">${wlanSpark(d.traffic)}<div class="wl-cap"><span>↓ ${esc(mbFmt(s.down_mb || 0))}</span><span>↑ ${esc(mbFmt(s.up_mb || 0))}</span><em>letzte 24 Std.</em></div></div>` : ''}
    ${bad.length ? `<div class="ob-att" style="margin-top:14px">${shown}${more}</div>` : '<div class="ob-calm">' + icon('check') + '<span>Funknetz läuft ruhig, alle Access Points online.</span></div>'}`;
}
async function pollWlan() {
  try { S.wlan = await getJSON('wlan.json', 10000); } catch { /* alten Stand behalten */ }
  renderWlan();
}

/* ── Wetter ─────────────────────────────────────────────── */
// Standort für Wetter und Warnungen: Mitte Deutschlands. In services.json mit den Feldern lat, lon und ort an den eigenen Ort anpassen.
const LAT = () => S.cfg?.lat ?? 51.17, LON = () => S.cfg?.lon ?? 10.45;
function wmo(code, day = true) {
  const t = (id, d) => [id, d];
  if (code === 0) return day ? t('clear-day', 'Klar') : t('clear-night', 'Klare Nacht');
  if (code === 1) return day ? t('partly-day', 'Überwiegend klar') : t('partly-night', 'Überwiegend klar');
  if (code === 2) return day ? t('partly-day', 'Teilweise bewölkt') : t('partly-night', 'Teilweise bewölkt');
  if (code === 3) return t('cloud', 'Bedeckt');
  if (code === 45 || code === 48) return t('fog', code === 45 ? 'Nebel' : 'Reifnebel');
  if (code >= 51 && code <= 57) return t('rain', code >= 55 ? 'Starker Nieselregen' : 'Nieselregen');
  if (code >= 61 && code <= 67) return t('rain', code >= 65 ? 'Starker Regen' : code >= 63 ? 'Regen' : 'Leichter Regen');
  if (code >= 71 && code <= 77) return t('snow', code >= 75 ? 'Starker Schneefall' : code >= 73 ? 'Schneefall' : 'Leichter Schnee');
  if (code >= 80 && code <= 82) return t('rain', code === 82 ? 'Heftige Schauer' : 'Schauer');
  if (code === 85 || code === 86) return t('snow', 'Schneeschauer');
  if (code >= 95) return t('storm', code >= 96 ? 'Gewitter mit Hagel' : 'Gewitter');
  return t('cloud', 'Wechselhaft');
}
const wsvg = (id, cls = 'wicon') => `<svg class="${cls}" aria-hidden="true"><use href="#w-${id}"/></svg>`;
const windDir = d => ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'][Math.round(d / 45) % 8];

async function loadWeather() {
  const url = `https://api.open-meteo.com/v1/forecast?latitude=${LAT()}&longitude=${LON()}`
    + '&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,wind_direction_10m,uv_index,precipitation,is_day'
    + '&hourly=temperature_2m,weather_code,is_day&daily=weather_code,temperature_2m_max,temperature_2m_min'
    + '&timezone=Europe%2FBerlin&forecast_days=7';
  const [fc, al] = await Promise.allSettled([
    fetch(url, { signal: AbortSignal.timeout(10000) }).then(r => r.json()),
    fetch(`https://api.brightsky.dev/alerts?lat=${LAT()}&lon=${LON()}`, { signal: AbortSignal.timeout(8000) }).then(r => r.json()),
  ]);
  if (fc.status !== 'fulfilled' || !fc.value?.current) throw new Error('Wetter nicht verfügbar');
  const d = fc.value, c = d.current, now = Date.now();
  S.weather = {
    cur: { t: c.temperature_2m, feel: c.apparent_temperature, code: c.weather_code, day: !!c.is_day, rh: c.relative_humidity_2m, wind: c.wind_speed_10m, wdir: c.wind_direction_10m, uv: c.uv_index, rain: c.precipitation },
    hours: d.hourly.time.map((t, i) => ({ t, temp: d.hourly.temperature_2m[i], code: d.hourly.weather_code[i], day: !!d.hourly.is_day[i] }))
      .filter(h => new Date(h.t).getTime() >= now - 3600e3).slice(0, 25),
    days: d.daily.time.map((t, i) => ({ t, max: d.daily.temperature_2m_max[i], min: d.daily.temperature_2m_min[i], code: d.daily.weather_code[i] })),
    alerts: al.status === 'fulfilled' ? (al.value.alerts || []).filter(a => a.status === 'actual') : [],
    at: now,
  };
  store.set('weather', JSON.stringify(S.weather));
}

function sparkSvg(hours) {
  const v = hours.slice(0, 24).map(h => h.temp);
  if (v.length < 2) return '';
  const W = 300, H = 56, P = 6, mn = Math.min(...v), mx = Math.max(...v), rng = mx - mn || 1;
  const x = i => (i / (v.length - 1)) * W;
  const y = t => P + (1 - (t - mn) / rng) * (H - P * 2);
  const pts = v.map((t, i) => `${x(i).toFixed(1)},${y(t).toFixed(1)}`);
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="sparkfill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="var(--accent)" stop-opacity=".28"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>
    <path class="area" d="M0,${H} L${pts.join(' L')} L${W},${H} Z"/>
    <polyline class="line" points="${pts.join(' ')}"/>
  </svg>
  <div class="w-range"><span>Jetzt</span><span>nächste 24 Std. · ${nf(mn)}° bis ${nf(mx)}°</span><span>+24</span></div>`;
}

function renderWeather() {
  const w = S.weather, body = $('#w-body');
  if (!w) { body.innerHTML = '<p class="muted">Wetterdaten nicht verfügbar.</p>'; $('#w-alert').innerHTML = ''; return; }
  const c = w.cur, [ic, desc] = wmo(c.code, c.day);
  body.innerHTML = `
    <div class="w-now">
      ${wsvg(ic)}
      <div>
        <div class="w-temp">${nf(c.t)}<small>°C</small></div>
        <div class="w-desc">${esc(desc)} · gefühlt ${nf(c.feel)}°</div>
      </div>
    </div>
    ${sparkSvg(w.hours)}
    <div class="stats4">
      <div class="stat"><span>Wind</span><b>${nf(c.wind)} km/h ${windDir(c.wdir)}</b></div>
      <div class="stat"><span>Luftfeuchte</span><b>${nf(c.rh)} %</b></div>
      <div class="stat"><span>Niederschlag</span><b>${nf(c.rain, 1)} mm</b></div>
      <div class="stat"><span>UV-Index</span><b>${nf(c.uv, 1)}</b></div>
    </div>`;
  $('#w-alert').innerHTML = w.alerts.length ? `<span class="chip warn">${icon('alert')}${w.alerts.length > 1 ? w.alerts.length + ' Warnungen' : 'DWD-Warnung'}</span>` : '';
}

function openWeather() {
  const w = S.weather;
  if (!w) return;
  const c = w.cur, [ic, desc] = wmo(c.code, c.day);
  const alerts = w.alerts.map(a => {
    const severe = ['severe', 'extreme'].includes(a.severity);
    return `<div class="alert ${severe ? 'severe' : ''}"><b>${esc(a.event_de || a.event || a.headline_de || a.headline || 'Warnung')}</b>${esc((a.description_de || a.description || '').slice(0, 320))}</div>`;
  }).join('');
  const mn = Math.min(...w.days.map(d => d.min)), mx = Math.max(...w.days.map(d => d.max)), rng = mx - mn || 1;
  const fmtDay = (iso, i) => i === 0 ? 'Heute' : i === 1 ? 'Morgen' : new Date(iso).toLocaleDateString('de-DE', { weekday: 'short', day: 'numeric', month: 'numeric' });
  drawer.open(S.cfg?.ort ? `Wetter ${S.cfg.ort}` : 'Wetter', `Aktualisiert ${new Date(w.at).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })} Uhr`, `
    ${alerts}
    <div class="w-now" style="margin-bottom:6px">
      ${wsvg(ic)}
      <div><div class="w-temp">${nf(c.t)}<small>°C</small></div><div class="w-desc">${esc(desc)} · gefühlt ${nf(c.feel)}°</div></div>
    </div>
    <div class="d-h">Stündlich</div>
    <div class="hours">${w.hours.map((h, i) => `<div class="hour ${i === 0 ? 'now' : ''}"><span>${i === 0 ? 'Jetzt' : new Date(h.t).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })}</span>${wsvg(wmo(h.code, h.day)[0], '')}<b>${nf(h.temp)}°</b></div>`).join('')}</div>
    <div class="d-h">Nächste 7 Tage</div>
    <div class="days">${w.days.map((d, i) => `<div class="day"><span>${esc(fmtDay(d.t, i))}</span>${wsvg(wmo(d.code, true)[0], '')}<div class="rng"><i style="left:${((d.min - mn) / rng * 100).toFixed(1)}%;width:${(Math.max(d.max - d.min, .8) / rng * 100).toFixed(1)}%"></i></div><div class="t"><span>${nf(d.min)}°</span>${nf(d.max)}°</div></div>`).join('')}</div>
    <p class="src">Vorhersage: Open-Meteo (DWD ICON) · Warnungen: Deutscher Wetterdienst über Brightsky</p>`);
}

/* ── Internet-Geschwindigkeit ───────────────────────────── */
let stPoll = null;
// Der Speedtest-Container läuft in UTC und schreibt Zeitstempel ohne Zeitzone: als UTC lesen, sonst stimmt die Uhrzeit nicht
const utcTs = ts => (/[zZ]$|[+-]\d\d:?\d\d$/.test(ts) ? ts : `${ts}Z`);
const fmtTs = ts => ts ? new Date(utcTs(ts)).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '–';
const fmtDate = ts => ts ? new Date(utcTs(ts)).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' }) : '';
const mbit = v => v == null ? '–' : nf(v, v >= 100 ? 0 : 1);

function drawChart(hist) {
  const dl = $('#l-dl'), ul = $('#l-ul'), adl = $('#a-dl'), aul = $('#a-ul');
  if (!hist || hist.length < 2) { [dl, ul].forEach(e => e.setAttribute('points', '')); [adl, aul].forEach(e => e.setAttribute('d', '')); return; }
  const W = 400, H = 100, T = 4, B = 96, n = hist.length;
  const max = Math.max(10, ...hist.map(h => Math.max(h.dl || 0, h.ul || 0))) * 1.08;
  const x = i => (i / (n - 1)) * W;
  const y = v => B - (clamp(v || 0, 0, max) / max) * (B - T);
  const pts = k => hist.map((h, i) => `${x(i).toFixed(1)},${y(h[k]).toFixed(1)}`);
  dl.setAttribute('points', pts('dl').join(' '));
  ul.setAttribute('points', pts('ul').join(' '));
  adl.setAttribute('d', `M0,${B} L${pts('dl').join(' L')} L${W},${B} Z`);
  aul.setAttribute('d', `M0,${B} L${pts('ul').join(' L')} L${W},${B} Z`);
  $('#st-from').textContent = fmtDate(hist[0].ts);
  $('#st-to').textContent = fmtDate(hist[n - 1].ts);
}

function applySpeed(data) {
  S.speed = data;
  const l = data.latest;
  if (l && !l.error) {
    $('#st-dl').textContent = mbit(l.dl);
    $('#st-ul').textContent = mbit(l.ul);
    $('#st-pg').textContent = l.ping != null ? nf(l.ping, 1) : '–';
    $('#st-last').textContent = `Zuletzt ${fmtTs(l.ts)}`;
  } else if (l?.error) {
    $('#st-last').textContent = `Letzter Test fehlgeschlagen (${fmtTs(l.ts)})`;
  }
  const h = (data.history || []).filter(x => x.dl != null && x.ul != null);
  drawChart(h);
  if (h.length) {
    const avg = k => h.reduce((s, x) => s + x[k], 0) / h.length;
    $('#st-avg').textContent = `Ø ${nf(avg('dl'))} ↓ / ${nf(avg('ul'))} ↑ Mbit/s · ${h.length} Messungen`;
  }
  const btn = $('#st-btn');
  btn.disabled = !!data.running;
  btn.classList.toggle('busy', !!data.running);
  $('span', btn).textContent = data.running ? 'Läuft …' : 'Test starten';
  if (data.running && !stPoll) stPoll = setInterval(loadSpeed, 2500);
  if (!data.running && stPoll) { clearInterval(stPoll); stPoll = null; }
}
async function loadSpeed() { try { applySpeed(await getJSON('speedtest.json', 6000)); } catch { /* bleibt wie zuletzt */ } }
$('#st-btn').addEventListener('click', async () => {
  const btn = $('#st-btn');
  btn.disabled = true; btn.classList.add('busy'); $('span', btn).textContent = 'Läuft …';
  try {
    await fetch('speedtest/run', { method: 'POST', cache: 'no-store' });
    if (!stPoll) stPoll = setInterval(loadSpeed, 2500);
  } catch { btn.disabled = false; btn.classList.remove('busy'); $('span', btn).textContent = 'Test starten'; }
});
(() => { // Tooltip am Verlauf
  const chart = $('#chart'), cur = $('#cursor'), tip = $('#tip');
  const hide = () => { cur.style.display = 'none'; tip.style.display = 'none'; };
  chart.addEventListener('pointermove', e => {
    const h = (S.speed?.history || []).filter(x => x.dl != null && x.ul != null);
    if (h.length < 2) return;
    const r = chart.getBoundingClientRect();
    const f = clamp((e.clientX - r.left) / r.width, 0, 1);
    const p = h[Math.round(f * (h.length - 1))];
    const left = (Math.round(f * (h.length - 1)) / (h.length - 1)) * r.width;
    cur.style.display = 'block'; cur.style.left = left + 'px';
    tip.style.display = 'block'; tip.style.left = clamp(left, 70, r.width - 70) + 'px';
    tip.innerHTML = `<b>${esc(fmtTs(p.ts))}</b><br>↓ ${mbit(p.dl)} · ↑ ${mbit(p.ul)} Mbit/s · ${nf(p.ping, 1)} ms`;
  });
  chart.addEventListener('pointerleave', hide);
  chart.addEventListener('pointercancel', hide);
})();

/* Karten, die sich öffnen lassen (Maus und Tastatur) */
function makeOpenable(sel, fn) {
  const el = $(sel);
  el.addEventListener('click', fn);
  el.addEventListener('keydown', e => { if (EDIT) return; if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fn(); } });
}
makeOpenable('#weather', openWeather);

/* ── Anordnen-Modus ─────────────────────────────────────────
   Reihenfolge der Dienste-Kacheln, der Gruppen und der großen Karten (inkl. Ein-/Ausblenden), pro Gerät im Browser gespeichert
   (localStorage "layout_v1"). Breite Ansicht: Karten per Ziehen zwischen den Spalten. Schmale Ansicht (≤1040 px, eine Spalte):
   Karten per ▲▼, gespeichert als eigene Reihenfolge ("flat"). Ohne gespeichertes Layout bleibt alles wie bisher. */
const LAYOUT_KEY = 'layout_v1';
const CARDS = { services: '#services-wrap', ops: '#ops', wlan: '#wlan', systems: '#systems', weather: '#weather', speed: '#speed' };
const CARD_TITLE = { services: 'Dienste', ops: 'Betrieb', wlan: 'WLAN', systems: 'Systeme', weather: 'Wetter', speed: 'Internet' };
const DEFAULT_COLS = { main: ['services'], mid: ['ops', 'wlan', 'systems'], side: ['weather', 'speed'] };   // Standard bis 1879 px (drei Spalten)
const COLS = ['main', 'mid', 'side', 'extra', 'extra2'];
const mq4 = matchMedia('(min-width: 1880px)'), mq5 = matchMedia('(min-width: 2400px)');   // vier und fünf Spalten (Breite in CSS-Pixeln)
/* Standardverteilung der Karten je Spaltenzahl (gilt ohne eigene Anordnung): bei mehr Spalten bekommt die Seite eigene Spalten */
function defaultCols() {
  if (mq5.matches) return { main: ['services'], mid: ['ops', 'wlan'], side: ['systems'], extra: ['weather', 'speed'], extra2: [] };
  if (mq4.matches) return { main: ['services'], mid: ['ops', 'wlan'], side: ['systems'], extra: ['weather', 'speed'], extra2: [] };
  return { ...DEFAULT_COLS, extra: [], extra2: [] };
}
/* Gespeicherte Spaltenordnung auswerten. Eine Anordnung aus der Zeit mit drei Spalten (ohne extra/extra2): war die Spaltenverteilung unverändert
   die alte Standardverteilung, folgt sie der Standardverteilung der jetzigen Spaltenzahl; sonst füllen Wetter und Internet aus der
   dritten Spalte die neuen Spalten (nur Anzeige, gespeichert wird erst beim nächsten Verschieben). */
function storedCols(c) {
  const same = ['main', 'mid', 'side'].every(k => JSON.stringify(c[k] || []) === JSON.stringify(DEFAULT_COLS[k]));
  if (c.extra === undefined && c.extra2 === undefined && same) return defaultCols();
  const out = { main: [...(c.main || [])], mid: [...(c.mid || [])], side: [...(c.side || [])], extra: c.extra === undefined ? [] : [...c.extra], extra2: c.extra2 === undefined ? [] : [...c.extra2] };
  const ex = c.extra === undefined ? ['weather', 'speed'].filter(id => out.side.includes(id)) : out.extra;
  const ex2 = c.extra2 === undefined ? [] : out.extra2;
  const rest = out.side.filter(id => !ex.includes(id) && !ex2.includes(id));
  if (!rest.length && out.side.length) return out;   // die dritte Spalte würde leer: dann unverändert lassen (drei Spalten wie bisher, die neuen bleiben Ablagefläche)
  return { ...out, side: rest, extra: ex, extra2: ex2 };
}
const DEFAULT_FLAT = ['services', 'weather', 'speed', 'ops', 'wlan', 'systems'];   // entspricht der CSS-Reihenfolge der schmalen Ansicht
const narrow = matchMedia('(max-width: 1040px)');
let EDIT = false, sortables = [];
const cardEl = id => $(CARDS[id]);

function readLayout() {
  try { const j = JSON.parse(store.get(LAYOUT_KEY) || 'null'); return j && j.v === 1 ? j : null; } catch { return null; }
}
let LAYOUT = readLayout();
function writeLayout(l) { LAYOUT = { v: 1, ...l }; store.set(LAYOUT_KEY, JSON.stringify(LAYOUT)); }

/* Gruppen und Kacheln in der gespeicherten Reihenfolge; Neues aus services.json landet in seiner Ursprungsgruppe */
function orderedGroups() {
  const base = S.cfg.groups.map(g => ({ ...g, items: [...g.items] }));
  if (!LAYOUT?.groups) return base;
  const byTile = new Map(base.flatMap(g => g.items).map(it => [it.id, it]));
  const byGroup = new Map(base.map(g => [g.id, g]));
  const order = LAYOUT.groups.filter(id => byGroup.has(id));
  base.forEach(g => { if (!order.includes(g.id)) order.push(g.id); });
  const out = order.map(id => ({ ...byGroup.get(id), items: [] })), placed = new Set();
  out.forEach(g => (LAYOUT.tiles?.[g.id] || []).forEach(tid => { if (byTile.has(tid) && !placed.has(tid)) { g.items.push(byTile.get(tid)); placed.add(tid); } }));
  base.forEach(og => og.items.forEach(it => { if (!placed.has(it.id)) { out.find(g => g.id === og.id).items.push(it); placed.add(it.id); } }));
  return out;
}

function applyOrder() {   // schmale Ansicht: eigene Reihenfolge über CSS-order, sonst die festen Werte aus dem Stylesheet
  const flat = (LAYOUT?.flat || []).filter(id => CARDS[id]);
  const full = [...flat, ...DEFAULT_FLAT.filter(id => !flat.includes(id))];
  Object.keys(CARDS).forEach(id => {
    const el = cardEl(id);
    if (!el) return;
    if (narrow.matches && LAYOUT?.flat) el.style.order = String(full.indexOf(id) + 1); else el.style.removeProperty('order');
  });
}
narrow.addEventListener?.('change', () => { applyOrder(); if (EDIT) makeSortables(); });

function applyCards() {
  const L = LAYOUT, cols = L?.cols ? storedCols(L.cols) : defaultCols(), seen = new Set();
  for (const col of COLS) for (const id of cols[col] || []) if (cardEl(id) && !seen.has(id)) { $('.col-' + col).append(cardEl(id)); seen.add(id); }
  for (const [col, ids] of Object.entries(defaultCols())) for (const id of ids) if (cardEl(id) && !seen.has(id)) { $('.col-' + col).append(cardEl(id)); seen.add(id); }   // neue Karten: in ihre Standardspalte
  Object.keys(CARDS).forEach(id => cardEl(id)?.classList.toggle('is-hidden', !!L?.hidden?.includes(id)));
  applyOrder();
}

function currentLayout() {
  const cols = {};
  for (const col of COLS) {
    const ids = [...$('.col-' + col).children].map(e => Object.keys(CARDS).find(id => cardEl(id) === e)).filter(Boolean);
    if (!ids.length && ((col === 'extra' && !mq4.matches) || (col === 'extra2' && !mq5.matches))) continue;   // bei dieser Breite gar nicht angezeigt: nicht festschreiben (die Anordnung bleibt für breite Fenster offen)
    cols[col] = ids;
  }
  return {
    cols,
    hidden: Object.keys(CARDS).filter(id => cardEl(id)?.classList.contains('is-hidden')),
    groups: $$('#groups > .group').map(g => g.dataset.gid),
    tiles: Object.fromEntries($$('#groups > .group').map(g => [g.dataset.gid, $$('.tile', g).map(t => t.dataset.id)])),
    flat: LAYOUT?.flat || null,
  };
}
function saveLayout() {
  $$('#groups > .group').forEach(g => g.classList.toggle('is-empty', !$('.tile', g)));
  writeLayout(currentLayout());
}

function updateEye(id) {
  const el = cardEl(id), b = el && $(':scope > .ed-bar .ed-eye', el);
  if (b) b.textContent = el.classList.contains('is-hidden') ? 'Einblenden' : 'Ausblenden';
}
function ensureEdBars() {   // Bedienleiste je Karte, nur im Anordnen-Modus sichtbar
  Object.keys(CARDS).forEach(id => {
    const el = cardEl(id);
    if (!el || $(':scope > .ed-bar', el)) return;
    const bar = document.createElement('div');
    bar.className = 'ed-bar';
    bar.dataset.card = id;
    bar.innerHTML = `<span class="ed-grip">${icon('grip')}<span>${esc(CARD_TITLE[id])}</span></span>`
      + `<button type="button" class="ed-up" aria-label="${esc(CARD_TITLE[id])} nach oben">▲</button>`
      + `<button type="button" class="ed-down" aria-label="${esc(CARD_TITLE[id])} nach unten">▼</button>`
      + '<button type="button" class="ed-eye">Ausblenden</button>';
    el.prepend(bar);
    updateEye(id);
  });
}

function moveFlat(id, dir) {
  const flat = [...(LAYOUT?.flat || []).filter(x => CARDS[x])];
  DEFAULT_FLAT.forEach(x => { if (!flat.includes(x)) flat.push(x); });
  const i = flat.indexOf(id), j = i + dir;
  if (i < 0 || j < 0 || j >= flat.length) return;
  [flat[i], flat[j]] = [flat[j], flat[i]];
  writeLayout({ ...currentLayout(), flat });
  applyOrder();
}
function toggleHidden(id) {
  cardEl(id).classList.toggle('is-hidden');
  updateEye(id);
  saveLayout();
}

function destroySortables() { sortables.forEach(s => s.destroy()); sortables = []; }
function makeSortables() {
  destroySortables();
  if (typeof Sortable === 'undefined') return;
  /* Touch (iPad): ein Finger zittert beim Aufsetzen. touchStartThreshold lässt ihn bis 14 px wandern, bevor der Druck-Halte-Start abgebrochen wird
     (Standard: 1 px, dann scrollt Safari stattdessen und der Zug beginnt nie). Ziele sind groß (Leiste/Gruppenkopf 48 px), Karten fasst man überall an. */
  const common = { animation: 150, forceFallback: true, fallbackOnBody: true, fallbackTolerance: 4, delay: 140, delayOnTouchOnly: true, touchStartThreshold: 14,
    emptyInsertThreshold: 40, scrollSensitivity: 90, scrollSpeed: 20, filter: '.ed-bar button', preventOnFilter: false,
    ghostClass: 'ed-ghost', chosenClass: 'ed-chosen', dragClass: 'ed-drag', onEnd: saveLayout };
  $$('#groups .tiles').forEach(el => sortables.push(Sortable.create(el, { ...common, group: 'tiles', draggable: '.tile' })));
  sortables.push(Sortable.create($('#groups'), { ...common, group: 'groups', draggable: '.group', handle: '.group-h' }));
  if (!narrow.matches) {
    const cards = Object.values(CARDS).join(', ');
    for (const col of COLS) sortables.push(Sortable.create($('.col-' + col), { ...common, group: 'cards', draggable: cards }));
  }
}

function setEdit(on) {
  EDIT = on;
  document.body.classList.toggle('editing', on);
  $('#edit').setAttribute('aria-pressed', String(on));
  if (on) {
    $('#q').value = '';
    filterTiles('');
    ensureEdBars();
    $$('#groups > .group').forEach(g => g.classList.toggle('is-empty', !$('.tile', g)));
    makeSortables();
  } else {
    destroySortables();
    $$('#groups > .group').forEach(g => g.classList.toggle('is-empty', !$('.tile', g)));
  }
}
$('#edit').addEventListener('click', () => setEdit(!EDIT));
$('#ed-done').addEventListener('click', () => setEdit(false));
$('#ed-reset').addEventListener('click', () => {
  if (!confirm('Anordnung auf diesem Gerät zurücksetzen? Alle verschobenen und ausgeblendeten Kacheln und Karten kommen an ihren Ausgangsplatz zurück.')) return;
  try { localStorage.removeItem(LAYOUT_KEY); } catch { /* gesperrt */ }
  location.reload();
});
document.addEventListener('keydown', e => { if (e.key === 'Escape' && EDIT) setEdit(false); });
// Im Anordnen-Modus öffnet ein Klick nichts (Link, Wetter); nur die Knöpfe der Bedienleiste wirken
document.addEventListener('click', e => {
  if (!EDIT) return;
  const btn = e.target.closest('.ed-up, .ed-down, .ed-eye');
  if (btn) {
    e.preventDefault(); e.stopPropagation();
    const id = btn.closest('.ed-bar').dataset.card;
    if (btn.classList.contains('ed-eye')) toggleHidden(id); else moveFlat(id, btn.classList.contains('ed-up') ? -1 : 1);
    return;
  }
  if (e.target.closest('.tile, .card, #services-wrap')) { e.preventDefault(); e.stopPropagation(); }
}, true);

/* Wechselt die Spaltenzahl (Fenster ziehen, Zoom, Bildschirm wechseln), werden die Karten neu verteilt: ohne eigene Anordnung nach der
   Standardverteilung der neuen Spaltenzahl, mit eigener Anordnung nach deren Regeln (siehe storedCols). */
[mq4, mq5].forEach(mq => mq.addEventListener?.('change', () => applyCards()));

/* ── Konfiguration anwenden ─────────────────────────────────
   services.json kann zusätzlich enthalten: title (Name oben und im Tab), subtitle (z. B. die Adresse), betreiber oder anrede (Begrüßung),
   ort, lat, lon (Wetter) und lagebild_url (Knopf zum Lagebild; ohne Angabe ausgeblendet). Alles optional. */
function applyCfg() {
  const c = S.cfg || {};
  if (c.title) {
    document.title = c.title;
    $('.brand b').textContent = c.title;
    const m = document.querySelector('meta[name="apple-mobile-web-app-title"]');
    if (m) m.content = c.title;
    $('#foot').textContent = c.title;
  }
  $('.brand small').textContent = c.subtitle || '';
  const lb = $('#link-lagebild');
  if (c.lagebild_url) { lb.href = c.lagebild_url; lb.style.display = ''; } else lb.style.display = 'none';
  $('#weather .label').textContent = c.ort ? `Wetter · ${c.ort}` : 'Wetter';
  tickClock();
}

/* ── Start ──────────────────────────────────────────────── */
async function init() {
  buildSystems();
  applyCards();
  try { // zuletzt gemerktes Wetter sofort zeigen, damit die Karte nicht leer wirkt
    const cached = JSON.parse(store.get('weather') || 'null');
    if (cached && Date.now() - cached.at < 3 * 3600e3) { S.weather = cached; renderWeather(); }
  } catch { /* ignorieren */ }

  try {
    S.cfg = await getJSON('services.json');
  } catch {
    $('#groups').innerHTML = '<p class="empty">services.json konnte nicht geladen werden.</p>';
    return;
  }
  applyCfg();
  renderGroups();
  refreshAll();
  startAutoRefresh();
}

/* ── Automatische Aktualisierung ────────────────────────── */
const REFRESH_MS = 5 * 60e3;          // Status, Speedtest und Wetter komplett neu holen
const STATUS_MS = 15e3;               // der Dienststatus zusätzlich häufiger
const RELOAD_AFTER_MS = 6 * 3600e3;   // Seite selbst neu laden, damit neue Versionen (Code) ankommen
const PAGE_START = Date.now();
const refreshWeather = () => loadWeather().then(renderWeather).catch(() => { if (!S.weather) renderWeather(); });

async function refreshAll() {
  lastFull = Date.now();
  await Promise.allSettled([pollStatus(), pollOps(), pollWlan(), loadSpeed(), refreshWeather()]);
  paintFoot();
}

function startAutoRefresh() {
  // Ein Taktgeber statt vieler Timer: Safari auf dem iPad friert Timer ein, solange der Tab im Hintergrund ist oder der
  // Bildschirm schläft. Beim Aufwachen holt der nächste Takt (oder das Sichtbar-Ereignis) alles nach.
  setInterval(() => {
    if (document.hidden) return;
    const now = Date.now();
    if (now - lastFull >= REFRESH_MS) refreshAll();
    else if (now - lastStatusPoll >= STATUS_MS) { pollStatus(); pollOps(); pollWlan(); }
    if (now - PAGE_START >= RELOAD_AFTER_MS && !drawer.isOpen && !EDIT) location.reload();
  }, 5e3);
  const wake = () => { if (!document.hidden && Date.now() - lastFull >= 60e3) refreshAll(); };
  document.addEventListener('visibilitychange', wake);
  window.addEventListener('pageshow', wake);
  window.addEventListener('online', wake);
  window.addEventListener('focus', wake);
}
init();
