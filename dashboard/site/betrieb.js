/* Betriebsübersicht: zeigt für jeden Prozess, ob und wann er läuft und ob er gesund ist.
   Quelle: /ops.json (Status-Dienst sammelt die Agenten der Rechner ein). */
'use strict';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* gesperrt */ } },
};

const ST = { ok: 'Gesund', warn: 'Hinweise', fail: 'Gestört', off: 'Pausiert', unknown: 'Unbekannt' };
const ST1 = { ok: 'ok', warn: 'Hinweis', fail: 'gestört', off: 'pausiert', unknown: 'unbekannt' };
const ORDER = { fail: 0, warn: 1, unknown: 2, ok: 3, off: 4 };
const KPI_ORDER = ['ok', 'warn', 'fail', 'off', 'unknown'];
const GROUP_ORDER = ['SQL Server', 'Aufgaben', 'Dienste', 'System', 'WLAN', 'Hardware', 'Container', 'Daten', 'Erreichbarkeit', 'Lücken'];
const GROUP_CLOSED = new Set(['WLAN', 'Hardware', 'Container', 'Daten', 'Erreichbarkeit']);   // standardmäßig zu, solange alles ok ist

let DATA = null, FAILED = false, filter = null, query = '', lastLoad = 0;
const openState = new Map();   // "Rechner|Gruppe" -> offen?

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

/* ── Zeitangaben ── */
function ago(sec) {
  sec = Math.max(0, Math.round(sec));
  if (sec < 90) return 'gerade eben';
  if (sec < 5400) return `${Math.round(sec / 60)} Min.`;
  if (sec < 172800) return `${Math.round(sec / 3600)} Std.`;
  return `${Math.round(sec / 86400)} Tg.`;
}
function clock(ts) {
  const d = new Date(ts * 1000), now = new Date(), tm = new Date(now);
  tm.setDate(now.getDate() + 1);
  const t = d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  if (d.toDateString() === now.toDateString()) return t;
  if (d.toDateString() === tm.toDateString()) return `morgen ${t}`;
  return `${d.toLocaleDateString('de-DE', { weekday: 'short', day: 'numeric', month: 'numeric' })} ${t}`;
}
const nowS = () => Date.now() / 1000;

/* ── Darstellung ── */
function lastCell(i) {
  if (i.kind === 'job' || i.kind === 'fresh') {
    if (!i.last_run) return '<span class="muted">–</span>';
    const res = i.last_result ? `<em class="chip ${i.last_result === 'ok' ? 'ok' : 'bad'}">${i.last_result === 'ok' ? 'ok' : 'Fehler'}</em>` : '';
    return `vor ${esc(ago(nowS() - i.last_run))} ${res}`;
  }
  if (i.since) return `läuft seit ${esc(ago(nowS() - i.since))}`;
  return '';
}
function nextCell(i) {
  if (!i.next_run || i.status === 'off') return '';
  const sec = i.next_run - nowS();
  return `${esc(clock(i.next_run))} <span class="muted">· in ${esc(ago(sec))}</span>`;
}
/* Tabelle je Datenbank (Eintrag "Datenbanken" des SQL-Server-Agenten: i.rows) */
function mbText(v) {
  return v == null ? '–' : v >= 1048576 ? `${(v / 1048576).toFixed(1).replace('.', ',')} TB` : v >= 1024 ? `${(v / 1024).toFixed(1).replace('.', ',')} GB` : `${Math.round(v)} MB`;
}
function dbTable(i) {
  const rows = (Array.isArray(i.rows) ? i.rows : []).slice().sort((a, b) => (b.data_mb || 0) - (a.data_mb || 0));
  if (!rows.length) return '';
  const SYS = new Set(['master', 'model', 'msdb', 'tempdb']);
  const body = rows.map(r => {
    const pct = r.log_used_pct, hot = pct != null && pct >= 90 ? 'bad' : pct != null && pct >= 70 ? 'warn' : '';
    const full = r.last_full_h == null ? '<span class="muted">keine</span>' : `vor ${esc(ago(r.last_full_h * 3600))}`;
    const stateCls = r.state === 'ONLINE' ? '' : (r.state === 'RESTORING' ? 'warn' : 'bad');
    return `<tr class="${SYS.has(r.name) ? 'sys' : ''}"><td>${esc(r.name)}</td><td class="${stateCls}">${esc((r.state || '').toLowerCase())}</td>
      <td>${esc(mbText(r.data_mb))}</td><td>${esc(mbText(r.log_mb))}</td>
      <td class="${hot}">${pct == null ? '–' : esc(Math.round(pct) + ' %')}</td><td>${esc((r.recovery || '').toLowerCase())}</td><td>${full}</td></tr>`;
  }).join('');
  return `<div class="dbtab-wrap"><table class="dbtab"><thead><tr><th>Datenbank</th><th>Zustand</th><th>Daten</th><th>Protokoll</th><th>Protokoll belegt</th><th>Wiederherstellung</th><th>Vollsicherung</th></tr></thead><tbody>${body}</tbody></table></div>`;
}
function rowHtml(i) {
  return `<div class="orow st-${i.status}" data-q="${esc((i.name + ' ' + i.desc + ' ' + i.detail).toLowerCase())}">
    <i class="dot ${i.status === 'ok' ? 'ok' : i.status === 'warn' ? 'warn' : i.status === 'fail' ? 'bad' : ''}" role="img" aria-label="${esc(ST1[i.status])}"></i>
    <div class="o-name"><b>${esc(i.name)}</b>${i.desc ? `<small title="${esc(i.desc)}">${esc(i.desc)}</small>` : ''}</div>
    <div class="o-sched">${esc(i.schedule || '')}</div>
    <div class="o-last">${lastCell(i)}</div>
    <div class="o-next">${nextCell(i)}</div>
    <div class="o-detail">${esc(i.detail || '')}</div>
  </div>${dbTable(i)}`;
}
function matches(i, h) {
  if (filter && i.status !== filter) return false;
  if (query) {
    const hay = `${i.name} ${i.desc} ${i.detail} ${h.name} ${i.group}`.toLowerCase();
    return hay.includes(query);
  }
  return true;
}

function renderKpis(sum) {
  $('#kpis').innerHTML = KPI_ORDER.map(k => `<button type="button" class="kpi k-${k}" data-k="${k}" aria-pressed="${filter === k}">
    <span>${k === 'ok' || k === 'warn' || k === 'fail' ? `<i class="dot ${k === 'fail' ? 'bad' : k}"></i>` : ''}${esc(ST[k])}</span><b>${sum[k] ?? 0}</b></button>`).join('');
  $$('.kpi').forEach(b => b.addEventListener('click', () => { filter = filter === b.dataset.k ? null : b.dataset.k; render(); }));
}

const MINUTELY = /^(alle \d+ Min\.|jede Minute)$/;
function renderNext(next) {
  const useful = [];
  const byId = {};
  DATA.hosts.forEach(h => h.items.forEach(i => { byId[i.id] = i; }));
  for (const x of (next || [])) {
    const it = byId[x.id];
    if (it && MINUTELY.test(it.schedule || '')) continue;      // Minuten-Takt (Wächter, Selbstheilung, Export) lenkt nur ab
    useful.push(x);
    if (useful.length >= 10) break;
  }
  $('#o-next-card').hidden = useful.length === 0;
  $('#o-next').innerHTML = useful.map(x => `<div class="next-item"><time>${esc(clock(x.ts))}</time><span>${esc(x.name)} <small>${esc(x.host)}</small></span><span class="in">in ${esc(ago(x.ts - nowS()))}</span></div>`).join('');
}

function renderHosts(d) {
  const html = d.hosts.map(h => {
    const groups = {};
    h.items.forEach((i, idx) => { i._idx = idx; (groups[i.group] ||= []).push(i); });
    const names = Object.keys(groups).sort((a, b) => {
      const ia = GROUP_ORDER.indexOf(a), ib = GROUP_ORDER.indexOf(b);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    });
    const counts = { ok: 0, warn: 0, fail: 0, off: 0, unknown: 0 };
    h.items.forEach(i => { counts[i.status]++; });
    const up = h.reach.up;
    let body = '';
    for (const g of names) {
      const all = groups[g];
      const shown = all.filter(i => matches(i, h)).sort((a, b) => ORDER[a.status] - ORDER[b.status] || a._idx - b._idx);
      if (!shown.length) continue;
      const bad = all.some(i => i.status === 'fail' || i.status === 'warn' || i.status === 'unknown');
      const key = `${h.id}|${g}`;
      const open = filter || query ? true : openState.has(key) ? openState.get(key) : (bad || !GROUP_CLOSED.has(g));
      const okN = all.filter(i => i.status === 'ok').length;
      const sum = bad ? `${all.length - okN - all.filter(i => i.status === 'off').length} mit Hinweis` : `${okN} von ${all.length - all.filter(i => i.status === 'off').length} in Ordnung`;
      body += `<details class="ogroup" data-key="${esc(key)}" ${open ? 'open' : ''}>
        <summary><svg class="ic chev"><use href="#i-chev"/></svg><span>${esc(g)}</span><span class="g-sum ${bad ? 'bad' : ''}">${esc(sum)}</span></summary>
        <div class="orow ohead"><span></span><span>Name</span><span>Zeitplan</span><span>Letzter Lauf</span><span>Nächster Lauf</span><span>Hinweis</span></div>
        ${shown.map(rowHtml).join('')}
      </details>`;
    }
    if (!body && (filter || query)) return '';
    const stale = h.agent_ts ? nowS() - h.agent_ts : null;
    const chips = ['fail', 'warn', 'unknown'].filter(k => counts[k]).map(k => `<span class="chip ${k === 'fail' ? 'bad' : k === 'warn' ? 'warn' : ''}">${counts[k]} ${esc(ST1[k])}</span>`).join('');
    return `<section class="card host-card">
      <div class="hc-h">
        <div><i class="dot ${up ? 'ok' : h.optional ? '' : 'bad'}"></i> <b>${esc(h.name)}</b><span class="muted">${esc(h.desc || '')}</span></div>
        <div class="chips">${chips}<span class="chip ${counts.fail + counts.warn === 0 && up ? 'ok' : ''}">${counts.ok} in Ordnung</span>${up ? (h.reach.ms != null ? `<span class="chip">${h.reach.ms} ms</span>` : '') : h.optional ? '<span class="chip">aus oder nicht im Heimnetz</span>' : '<span class="chip bad">Agent nicht erreichbar</span>'}${stale != null && stale > 90 ? `<span class="chip warn">Stand vor ${esc(ago(stale))}</span>` : ''}</div>
      </div>
      ${up ? body || '<p class="muted" style="padding:6px 2px">Keine Einträge.</p>'
        : h.optional ? '<p class="muted" style="padding:10px 2px">Dieser Rechner ist aus oder nicht im Heimnetz. Sobald er wieder da ist, meldet er sich selbst.</p>'
          : '<p class="muted" style="padding:10px 2px">Der Agent dieses Rechners antwortet nicht. Läuft der Rechner, und ist <code>ops-agent</code> gestartet?</p>'}
    </section>`;
  }).join('');
  $('#o-hosts').innerHTML = html || '<p class="empty">Keine Treffer.</p>';
  $$('.ogroup').forEach(el => el.addEventListener('toggle', () => { openState.set(el.dataset.key, el.open); }));
}

function render() {
  if (FAILED && !DATA) {
    $('#o-sub').textContent = 'Betriebsdaten nicht verfügbar.';
    $('#o-warn').innerHTML = '<div class="notice"><svg class="ic"><use href="#i-alert"/></svg><span>Der Status-Dienst antwortet nicht (<code>ops.json</code>). Die Seite versucht es automatisch erneut.</span></div>';
    return;
  }
  const d = DATA, s = d.summary;
  const stale = nowS() - (d.ts || 0) > 90;
  $('#o-warn').innerHTML = stale || FAILED
    ? `<div class="notice"><svg class="ic"><use href="#i-alert"/></svg><span>Die Daten sind nicht aktuell (Stand vor ${esc(ago(nowS() - (d.ts || 0)))}). Der Status-Dienst liefert gerade nichts Neues.</span></div>` : '';
  const active = s.total - (s.off || 0);
  $('#o-sub').textContent = `${s.ok} von ${active} Dingen gesund`
    + (s.fail ? ` · ${s.fail} gestört` : '') + (s.warn ? ` · ${s.warn} mit Hinweis` : '') + (s.unknown ? ` · ${s.unknown} unbekannt` : '') + (s.off ? ` · ${s.off} pausiert` : '');
  const pill = $('#pill'), dot = $('.dot', pill);
  const level = s.fail ? 'bad' : (s.warn || s.unknown) ? 'warn' : 'ok';
  dot.className = 'dot ' + level;
  $('.txt', pill).textContent = s.fail ? `${s.fail} gestört` : (s.warn || s.unknown) ? `${s.warn + s.unknown} Hinweise` : 'Alles gesund';
  renderKpis(s);
  renderNext(d.next);
  renderHosts(d);
  $('#o-foot').textContent = `Stand ${new Date((d.ts || nowS()) * 1000).toLocaleTimeString('de-DE')} · erneuert sich alle 15 s · Agenten melden: ${d.hosts.map(h => h.name).join(', ')}`;
}

async function load() {
  lastLoad = Date.now();
  try {
    const r = await fetch('ops.json', { cache: 'no-store', signal: AbortSignal.timeout(8000) });
    if (!r.ok) throw new Error(r.status);
    const j = await r.json();
    if (!j.summary || !j.hosts) throw new Error('leer');
    DATA = j; FAILED = false;
  } catch { FAILED = true; }
  render();
}

$('#oq').addEventListener('input', e => { query = e.target.value.trim().toLowerCase(); if (DATA) render(); });
$('#oq').addEventListener('keydown', e => { if (e.key === 'Escape') { e.target.value = ''; query = ''; e.target.blur(); if (DATA) render(); } });
document.addEventListener('keydown', e => {
  if (e.key === '/' && !e.ctrlKey && !e.metaKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) { e.preventDefault(); $('#oq').focus(); }
});

/* Aktualisierung: alle 15 s, beim Aufwachen sofort (Safari friert Timer im Hintergrund ein), nach 6 h Vollreload */
const PAGE_START = Date.now();
setInterval(() => {
  if (document.hidden) return;
  if (Date.now() - lastLoad >= 15000) load();
  else if (DATA) $$('.o-last,.o-next').length && render();       // relative Zeiten ("vor 3 Min.") mitlaufen lassen
  if (Date.now() - PAGE_START >= 6 * 3600e3) location.reload();
}, 5000);
const wake = () => { if (!document.hidden && Date.now() - lastLoad >= 10000) load(); };
document.addEventListener('visibilitychange', wake);
window.addEventListener('pageshow', wake);
window.addEventListener('online', wake);
load();
