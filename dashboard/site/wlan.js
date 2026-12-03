/* WLAN-Übersicht: Access Points, Funkzellen, Geräte im WLAN, Verkehr der letzten 24 Stunden.
   Quelle: /wlan.json (Dienst dashboard-wlan liest nur lesend aus dem Omada-Controller). */
'use strict';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* gesperrt */ } },
};
const nowS = () => Date.now() / 1000;
const de = (n, d = 1) => Number(n).toLocaleString('de-DE', { maximumFractionDigits: d });

let DATA = null, FAILED = false, query = '', apFilter = null, lastLoad = 0;
let SORT = store.get('wlan_sort') || 'data';
$('#w-sort').value = SORT;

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

/* ── Formate ── */
function dur(sec) {
  if (sec == null) return '–';
  sec = Math.round(sec);
  if (sec >= 172800) return `${Math.floor(sec / 86400)} Tg.`;
  if (sec >= 7200) return `${Math.floor(sec / 3600)} Std.`;
  return `${Math.max(1, Math.floor(sec / 60))} Min.`;
}
function ago(sec) {
  sec = Math.max(0, Math.round(sec));
  if (sec < 90) return 'gerade eben';
  if (sec < 5400) return `${Math.round(sec / 60)} Min.`;
  return `${Math.round(sec / 3600)} Std.`;
}
const bytes = b => b >= 1e12 ? `${de(b / 1e12, 2)} TB` : b >= 1e9 ? `${de(b / 1e9)} GB` : b >= 1e6 ? `${de(b / 1e6, 0)} MB` : b >= 1e3 ? `${de(b / 1e3, 0)} kB` : `${b} B`;
const mb = v => v >= 1024 ? `${de(v / 1024)} GB` : `${de(v, 0)} MB`;
const clock = ts => new Date(ts * 1000).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });

/* ── Bausteine ── */
const dotCls = st => st === 'ok' ? 'ok' : st === 'warn' ? 'warn' : st === 'fail' ? 'bad' : '';
function bar(pct, lv) {
  const p = Math.max(0, Math.min(100, pct ?? 0));
  return `<span class="wl-bar"><i style="width:${p}%" ${lv ? `data-lv="${lv}"` : ''}></i></span>`;
}
function sigBars(rank) {
  const n = rank >= 5 ? 4 : rank >= 4 ? 3 : rank >= 3 ? 2 : 1;
  const lv = n >= 3 ? '' : n === 2 ? 'warn' : 'bad';
  return `<span class="wl-sig ${lv}" aria-hidden="true">${[1, 2, 3, 4].map(i => `<i class="${i <= n ? 'on' : ''}" style="height:${4 + i * 3}px"></i>`).join('')}</span>`;
}

function renderKpis(d) {
  const s = d.summary || {};
  const k = (label, val, sub, cls = '') => `<div class="kpi static ${cls}"><span>${esc(label)}</span><b>${val}</b><small>${esc(sub)}</small></div>`;
  const offline = (s.aps || 0) - (s.aps_online || 0);
  $('#w-kpis').innerHTML =
    k('Geräte im WLAN', s.wifi_clients ?? '–', s.clients > s.wifi_clients ? `${s.clients - s.wifi_clients} weitere per Kabel` : 'alle per Funk')
    + k('Access Points', `${s.aps_online ?? '–'}<small class="of"> von ${s.aps ?? '–'}</small>`, offline ? `${offline} offline` : 'alle online', offline ? 'k-fail' : 'k-ok')
    + k('Funklast', s.util != null ? `${s.util}<small class="of"> %</small>` : '–', 'Mittel der letzten 24 Std.', s.util >= 60 ? 'k-warn' : '')
    + k('Datenverkehr', mb((s.down_mb || 0) + (s.up_mb || 0)), `↓ ${mb(s.down_mb || 0)} · ↑ ${mb(s.up_mb || 0)} in 24 Std.`);
}

function renderFindings(d) {
  const f = d.findings || [];
  if (!f.length) { $('#w-find').innerHTML = ''; return; }
  $('#w-find').innerHTML = `<section class="card wl-find"><div class="card-h"><span class="label">Hinweise</span></div>${f.map(x =>
    `<div class="wl-f lv-${x.level}"><i class="dot ${x.level === 'fail' ? 'bad' : x.level === 'warn' ? 'warn' : ''}"></i><span>${esc(x.text)}</span></div>`).join('')}</section>`;
}

function renderAps(d) {
  $('#w-aps').innerHTML = d.aps.map(a => {
    const radios = a.radios.map(r => {
      const lv = r.busy >= 60 ? 'bad' : r.busy >= 35 ? 'warn' : '';
      return `<div class="wl-rad">
        <b class="wl-band">${esc(r.band)}</b>
        <span class="wl-k"><small>Kanal</small>${r.channel ?? '–'} · ${r.width ?? '–'} MHz</span>
        <span class="wl-k"><small>Sendeleistung</small>${r.power ?? '–'} dBm</span>
        <span class="wl-k wl-load"><small>Funklast ${r.busy} %</small>${bar(r.busy, lv)}<em>senden ${r.tx_util ?? 0} % · empfangen ${r.rx_util ?? 0} % · fremd ${r.other_util ?? 0} %</em></span>
        <span class="wl-k"><small>Wiederholungen</small>${r.retry_tx != null ? de(r.retry_tx) + ' %' : '–'}</span>
        <span class="wl-k"><small>Geräte</small>${r.clients}</span>
      </div>`;
    }).join('');
    const cpuLv = a.cpu >= 85 ? 'bad' : a.cpu >= 70 ? 'warn' : '', memLv = a.mem >= 92 ? 'bad' : a.mem >= 80 ? 'warn' : '';
    return `<section class="card host-card wl-ap">
      <div class="hc-h">
        <div><i class="dot ${dotCls(a.state)}"></i> <b>${esc(a.name)}</b><span class="muted">${esc(a.model)} · ${esc(a.ip || '')}</span></div>
        <div class="chips">
          <span class="chip ${a.state === 'ok' ? 'ok' : a.state === 'fail' ? 'bad' : 'warn'}">${esc(a.status_text)}</span>
          <span class="chip">${a.clients} ${a.clients === 1 ? 'Gerät' : 'Geräte'}</span>
          <span class="chip">${esc(dur(a.uptime_s))} Laufzeit</span>
          <span class="chip" title="${esc(a.firmware || '')}">Firmware ${esc((a.firmware || '–').split(' ')[0])}</span>
        </div>
      </div>
      <div class="wl-res">
        <span class="wl-k"><small>Prozessor ${a.cpu ?? '–'} %</small>${bar(a.cpu, cpuLv)}</span>
        <span class="wl-k"><small>Speicher ${a.mem ?? '–'} %</small>${bar(a.mem, memLv)}</span>
      </div>
      ${radios || '<p class="muted" style="padding:6px 2px">Keine Funkdaten (Access Point nicht erreichbar?).</p>'}
    </section>`;
  }).join('');
}

function renderChart(d) {
  const t = d.traffic || [];
  $('#w-traffic-card').hidden = t.length < 3;
  if (t.length < 3) return;
  const W = 400, H = 100, top = 6, bot = 4;
  const max = Math.max(...t.map(p => p.down), ...t.map(p => p.up), 1);
  const x = i => (i / (t.length - 1)) * W;
  const y = v => H - bot - (v / max) * (H - top - bot);
  const line = k => t.map((p, i) => `${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join(' ');
  const area = k => `M0,${H} L${line(k).replace(/ /g, ' L')} L${W},${H} Z`;
  $('#w-l-dl').setAttribute('points', line('down')); $('#w-l-ul').setAttribute('points', line('up'));
  $('#w-a-dl').setAttribute('d', area('down')); $('#w-a-ul').setAttribute('d', area('up'));
  $('#w-t0').textContent = clock(t[0].t);
  $('#w-t1').textContent = clock(t[t.length - 1].t);
  const peak = t.reduce((m, p) => p.down > m.down ? p : m, t[0]);
  $('#w-tmax').textContent = `Spitze ${mb(peak.down)} in 15 Min. (${clock(peak.t)})`;
}

function clientsFiltered(d) {
  let list = d.clients.filter(c => c.wireless);
  if (apFilter) list = list.filter(c => c.ap === apFilter);
  if (query) list = list.filter(c => `${c.name} ${c.ip} ${c.ap} ${c.band} ${c.ssid} ${c.mode}`.toLowerCase().includes(query));
  if (SORT === 'signal') list.sort((a, b) => (a.rssi ?? 0) - (b.rssi ?? 0));
  else if (SORT === 'name') list.sort((a, b) => a.name.localeCompare(b.name, 'de'));
  else list.sort((a, b) => (b.up + b.down) - (a.up + a.down));
  return list;
}
function renderClients(d) {
  const all = d.clients.filter(c => c.wireless);
  $('#w-clients-card').hidden = !all.length;
  const aps = [...new Set(all.map(c => c.ap).filter(Boolean))];
  $('#w-filter').innerHTML = [`<button type="button" class="chip hw-chip ${apFilter ? '' : 'sel'}" data-ap="">Alle <small>${all.length}</small></button>`,
    ...d.aps.map(a => `<button type="button" class="chip hw-chip ${apFilter === a.name ? 'sel' : ''}" data-ap="${esc(a.name)}">${esc(a.name)} <small>${all.filter(c => c.ap === a.name).length}</small></button>`)].join('');
  $$('#w-filter [data-ap]').forEach(b => b.addEventListener('click', () => { apFilter = b.dataset.ap || null; render(); }));
  const list = clientsFiltered(d);
  const head = '<div class="wl-crow wl-chead"><span>Gerät</span><span>Access Point</span><span>Band</span><span>Empfang</span><span>Standard</span><span>Datenmenge</span></div>';
  const rows = list.map(c => `<div class="wl-crow${c.anon ? ' anon' : ''}">
      <span class="wl-cn"><b>${esc(c.name)}</b><small>${esc(c.ip || '')}${c.guest ? ' · Gast' : ''}</small></span>
      <span class="wl-ca" data-l="Access Point">${esc(c.ap || '–')}</span>
      <span class="wl-cb" data-l="Band">${esc(c.band || '–')}${c.channel ? `<small> Kanal ${c.channel}</small>` : ''}</span>
      <span class="wl-cs" data-l="Empfang">${sigBars(c.rank)}<small>${c.rssi != null ? c.rssi + ' dBm' : '–'}</small></span>
      <span class="wl-cm" data-l="Standard">${esc(c.mode || '–')}${c.rate_mbit ? `<small> ${c.rate_mbit} Mbit/s</small>` : ''}</span>
      <span class="wl-cd" data-l="Datenmenge"><b>${esc(bytes(c.up + c.down))}</b><small>↓ ${esc(bytes(c.down))} · ↑ ${esc(bytes(c.up))}</small></span>
    </div>`).join('');
  $('#w-clients').innerHTML = list.length ? head + rows : '<p class="empty">Keine Treffer.</p>';
}

function render() {
  if (FAILED && !DATA) {
    $('#w-sub').textContent = 'WLAN-Daten nicht verfügbar.';
    $('#w-warn').innerHTML = '<div class="notice"><svg class="ic"><use href="#i-alert"/></svg><span>Der WLAN-Dienst antwortet nicht (<code>wlan.json</code>). Die Seite versucht es automatisch erneut.</span></div>';
    return;
  }
  const d = DATA, s = d.summary || {};
  const age = nowS() - (d.ts || 0);
  const stale = !d.ok || age > 300;
  $('#w-warn').innerHTML = stale
    ? `<div class="notice"><svg class="ic"><use href="#i-alert"/></svg><span>${d.ok ? '' : `Der Omada-Controller liefert gerade nichts (${esc(d.error || 'unbekannt')}). `}Die Daten sind nicht aktuell (Stand vor ${esc(ago(age))}).</span></div>` : '';
  const ssid = (s.ssids || []).map(x => `${x.name} (${x.bands}, ${x.security})`).join(' · ');
  $('#w-sub').textContent = `${ssid || 'WLAN'} · ${s.aps_online ?? 0} von ${s.aps ?? 0} Access Points online · ${s.wifi_clients ?? 0} Geräte`;
  const bad = (d.findings || []).filter(f => f.level !== 'info'), fail = bad.some(f => f.level === 'fail');
  const lv = stale ? 'warn' : fail ? 'bad' : bad.length ? 'warn' : 'ok';
  $('#pill .dot').className = 'dot ' + lv;
  $('#pill .txt').textContent = stale ? 'Daten veraltet' : fail ? 'Störung' : bad.length ? `${bad.length} ${bad.length === 1 ? 'Hinweis' : 'Hinweise'}` : 'Alles gut';
  renderKpis(d); renderFindings(d); renderAps(d); renderChart(d); renderClients(d);
  $('#w-foot').textContent = `Stand ${new Date((d.ts || nowS()) * 1000).toLocaleTimeString('de-DE')} · erneuert sich jede Minute · Controller ${d.controller || '–'} · Standort ${d.site || '–'}`;
}

async function load() {
  lastLoad = Date.now();
  try {
    const r = await fetch('wlan.json', { cache: 'no-store', signal: AbortSignal.timeout(8000) });
    if (!r.ok) throw new Error(r.status);
    const j = await r.json();
    if (!Array.isArray(j.aps)) throw new Error('leer');
    DATA = j; FAILED = false;
  } catch { FAILED = true; }
  render();
}

$('#wq').addEventListener('input', e => { query = e.target.value.trim().toLowerCase(); if (DATA) renderClients(DATA); });
$('#wq').addEventListener('keydown', e => { if (e.key === 'Escape') { e.target.value = ''; query = ''; e.target.blur(); if (DATA) renderClients(DATA); } });
$('#w-sort').addEventListener('change', e => { SORT = e.target.value; store.set('wlan_sort', SORT); if (DATA) renderClients(DATA); });
document.addEventListener('keydown', e => {
  if (e.key === '/' && !e.ctrlKey && !e.metaKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) { e.preventDefault(); $('#wq').focus(); }
});

/* Aktualisierung: alle 30 s, beim Aufwachen sofort (Safari friert Timer im Hintergrund ein), nach 6 h Vollreload */
const PAGE_START = Date.now();
setInterval(() => {
  if (document.hidden) return;
  if (Date.now() - lastLoad >= 30000) load();
  if (Date.now() - PAGE_START >= 6 * 3600e3) location.reload();
}, 5000);
const wake = () => { if (!document.hidden && Date.now() - lastLoad >= 10000) load(); };
document.addEventListener('visibilitychange', wake);
window.addEventListener('pageshow', wake);
window.addEventListener('online', wake);
load();
