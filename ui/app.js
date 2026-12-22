'use strict';
// Invoice Desk interface. Talks to Python through window.pywebview.api (see class Api in app.py).
// All texts come from t() in i18n.js, so the whole interface follows the chosen language.

const api = new Proxy({}, { get: (_, name) => (...args) => window.pywebview.api[name](...args) });
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const cap = s => (s ? s[0].toUpperCase() + s.slice(1) : s);

const ICONS = {
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
  list: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/>',
  folder: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  alert: '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
  clock: '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 14"/>',
  spinner: '<path d="M21 12a9 9 0 1 1-6.22-8.56"/>',
  circle: '<circle cx="12" cy="12" r="8"/>',
  chevronLeft: '<polyline points="15 18 9 12 15 6"/>',
  chevronRight: '<polyline points="9 18 15 12 9 6"/>',
  arrowLeft: '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
  zoomIn: '<circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/><line x1="11" y1="8" x2="11" y2="14"/><line x1="8" y1="11" x2="14" y2="11"/>',
  zoomOut: '<circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/><line x1="8" y1="11" x2="14" y2="11"/>',
  fit: '<path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/>',
  refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
  trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
  external: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
  arrowDownLeft: '<line x1="17" y1="7" x2="7" y2="17"/><polyline points="17 17 7 17 7 7"/>',
  arrowUpRight: '<line x1="7" y1="17" x2="17" y2="7"/><polyline points="7 7 17 7 17 17"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
  search: '<circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
  moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
  info: '<circle cx="12" cy="12" r="9"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>',
  target: '<circle cx="12" cy="12" r="7"/><line x1="12" y1="2" x2="12" y2="6"/><line x1="12" y1="18" x2="12" y2="22"/><line x1="2" y1="12" x2="6" y2="12"/><line x1="18" y1="12" x2="22" y2="12"/>',
  pointer: '<path d="M4 3l7.07 16.97 2.51-7.39 7.39-2.51L4 3z"/>',
  undo: '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
};
const icon = (name, cls = '') =>
  `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ''}</svg>`;

// ---------- formatting (amounts and dates keep the Slovak format of the invoices in both languages) ----------
const nf2 = new Intl.NumberFormat('sk-SK', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
function money(v, cur) {
  if (typeof v !== 'number') return '—';
  try { return new Intl.NumberFormat('sk-SK', { style: 'currency', currency: cur || 'EUR' }).format(v); }
  catch { return `${nf2.format(v)} ${cur || ''}`.trim(); }
}
const fmtDate = iso => (/^\d{4}-\d{2}-\d{2}$/.test(iso || '') ? `${iso.slice(8)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}` : iso || '');
const fmtDT = iso => (iso ? new Date(iso).toLocaleString(LOCALE(), { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—');
function compact(v) {
  const a = Math.abs(v);
  if (a >= 1e6) return +(v / 1e6).toFixed(1) + 'M';
  if (a >= 1e3) return +(v / 1e3).toFixed(a >= 1e4 ? 0 : 1) + 'K';
  return String(Math.round(v));
}
const monthDate = ym => new Date(+ym.slice(0, 4), +ym.slice(5) - 1, 1);
const monthLabel = (ym, withYear) => monthDate(ym).toLocaleDateString(LOCALE(), { month: 'short' }).replace('.', '') + (withYear ? ` ${ym.slice(2, 4)}` : '');
const fullMonth = ym => cap(monthDate(ym).toLocaleDateString(LOCALE(), { month: 'long', year: 'numeric' }));
function display(fd, v) {
  if (v == null) return '';
  if (fd.type === 'number' && typeof v === 'number') return nf2.format(v);
  if (fd.type === 'date') return fmtDate(v);
  return String(v);
}
const fieldLabel = fd => (LANG === 'sk' ? fd.sk : fd.label);
const fieldShort = fd => (LANG === 'sk' ? fd.sk_short || fd.sk : fd.short || fd.label);
const msgText = w => (w.code ? t(`w.${w.code}`, w.args || {}) : w.msg || '');  // messages from older versions carry plain text
const noteText = n => (n.code ? t(`n.${n.code}`, n.args || {}) : n.msg || '');
const srcText = s => (s ? t(`src.${s}`) : '');
const errText = e => (e && e.startsWith('ollama|') ? `${t('r.ollama_error')} (${e.slice(7)})` : e || '');

const STATUS = {
  queued: { cls: '', icon: 'clock' },
  processing: { cls: 'info', icon: 'spinner', spin: true },
  review: { cls: '', icon: 'circle' },
  approved: { cls: 'good', icon: 'check' },
  error: { cls: 'crit', icon: 'x' },
};
const statusChip = s => { const d = STATUS[s] || STATUS.queued; return `<span class="chip ${d.cls}">${icon(d.icon, d.spin ? 'spin' : '')}${t(`st.${s}`)}</span>`; };
function checksChip(i) {
  if (i.status !== 'review' && i.status !== 'approved') return '<span class="muted">—</span>';
  return i.warning_count
    ? `<span class="chip warn">${icon('alert')}${t('chk.to_check', { n: i.warning_count })}</span>`
    : `<span class="chip good">${icon('check')}${t('chk.passed')}</span>`;
}
const dirTag = d => (d === 'outgoing' ? `<span class="dir out">${icon('arrowUpRight')}${t('dir.outgoing')}</span>`
  : d === 'incoming' ? `<span class="dir in">${icon('arrowDownLeft')}${t('dir.incoming')}</span>` : '<span class="muted">—</span>');

// ---------- state, toasts, dialogs ----------
const S = {
  schema: null, FIELD: {}, list: [], health: null,
  filters: { q: '', status: 'all', dir: 'all', sort: 'id', desc: true },
  dash: { year: 'all', review: true },
  imports: [], order: [], zoom: 1,
};
let view = null;

function toast(msg, kind = '', action = null) {
  const el = document.createElement('div');
  el.className = `toast ${kind}`;
  el.innerHTML = `${icon(kind === 'crit' ? 'x' : kind === 'good' ? 'check' : 'info')}<span>${esc(msg)}</span>${action ? `<button>${esc(action.label)}</button>` : ''}`;
  if (action) $('button', el).onclick = () => { action.fn(); el.remove(); };
  $('#toasts').append(el);
  setTimeout(() => el.classList.add('out'), action ? 6000 : 3200);
  setTimeout(() => el.remove(), action ? 6400 : 3600);
}

function dialog(title, text, buttons) {
  // buttons: [[value, label, className]]; resolves with the value of the clicked button, or null
  return new Promise(resolve => {
    const d = $('#dialog');
    d.innerHTML = `<form method="dialog"><h2>${esc(title)}</h2><p>${esc(text)}</p><div class="dlg-actions">
      <button class="btn" value="">${t('dlg.cancel')}</button>${buttons.map(([v, l, c]) => `<button class="btn ${c || 'primary'}" value="${v}">${esc(l)}</button>`).join('')}</div></form>`;
    d.onclose = () => resolve(d.returnValue || null);
    d.returnValue = '';
    d.showModal();
    $$('.dlg-actions .btn', d).at(-1).focus();
  });
}
const confirmBox = async (title, text, ok, danger) => (await dialog(title, text, [['yes', ok, danger ? 'danger-solid' : 'primary']])) === 'yes';

// ---------- shell: navigation, status, theme, language ----------
const NAV = [['dashboard', '#/', 'dashboard'], ['import', '#/import', 'upload'], ['invoices', '#/invoices', 'list']];
function renderNav() {
  $('#nav').innerHTML = NAV.map(([k, href, ic]) =>
    `<a href="${href}" data-nav="${k}">${icon(ic)}<span>${t(`nav.${k}`)}</span>${k === 'invoices' ? '<span class="badge" id="nav-badge" hidden></span>' : ''}</a>`).join('');
  markNav();
  updateNav();
}
function markNav() {
  const name = location.hash.replace(/^#\/?/, '').split('/')[0];
  const key = name === 'review' ? 'invoices' : name || 'dashboard';
  $$('#nav a').forEach(a => a.classList.toggle('active', a.dataset.nav === key));
}
function updateNav() {
  const n = S.list.filter(i => i.status === 'review').length, b = $('#nav-badge');
  if (!b) return;
  b.hidden = !n;
  b.textContent = n;
  b.title = t('d.to_review', { n });
}
const busy = () => S.list.some(i => i.status === 'queued' || i.status === 'processing');

async function refresh() {
  try { S.list = await api.invoices(); } catch (e) { console.error(e); return; }
  updateNav();
  renderHealth();
  view?.onList?.();
}
async function pollLoop() { await refresh(); setTimeout(pollLoop, busy() ? 1200 : 4000); }
async function healthLoop() {
  try { S.health = await api.health(); } catch { S.health = null; }
  renderHealth();
  setTimeout(healthLoop, 8000);
}
function renderHealth() {
  const h = S.health, left = S.list.filter(i => i.status === 'queued' || i.status === 'processing').length;
  let dot = 'crit', title = t('h.starting'), sub = '';
  if (h) {
    if (!h.ollama) [dot, title, sub] = ['crit', t('h.ollama_down'), t('h.ollama_down_sub')];
    else if (!h.model) [dot, title, sub] = ['warn', t('h.model_missing'), `ollama pull ${S.schema.model}`];
    else if (h.worker !== 'ready') [dot, title, sub] = ['busy', t('h.loading'), t('h.loading_sub')];
    else if (left) [dot, title, sub] = ['busy', t('h.processing', { n: left }), t('h.on_pc')];
    else [dot, title, sub] = ['good', t('h.ready'), t('h.on_pc')];
  }
  if (h?.excel_error != null) {
    dot = 'warn';
    title = LANG === 'sk' ? 'Excel sa neaktualizoval' : 'Excel update failed';
    sub = LANG === 'sk' ? 'Zavrite Faktury.xlsx' : 'Close Faktury.xlsx';
  }
  $('#sys').title = h?.excel_error || '';
  $('#sys').innerHTML = `<span class="dot ${dot}"></span><div class="ellipsis"><div class="sys-title ellipsis">${esc(title)}</div><div class="sys-sub ellipsis">${esc(sub)}</div></div>`;
}
const isDark = () => { const th = document.documentElement.dataset.theme; return th ? th === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches; };
function renderThemeBtn() {
  const b = $('#theme-btn');
  b.innerHTML = icon(isDark() ? 'sun' : 'moon');
  b.title = t('theme.toggle');
}
$('#theme-btn').onclick = () => {
  const th = isDark() ? 'light' : 'dark';
  document.documentElement.dataset.theme = th;
  try { localStorage.setItem('theme', th); } catch {}
  renderThemeBtn();
};
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', renderThemeBtn);
function renderLang() {
  const el = $('#lang');
  el.title = t('lang.title');
  el.innerHTML = [['sk', 'SK'], ['en', 'EN']].map(([l, label]) => `<button data-l="${l}" class="${LANG === l ? 'on' : ''}" aria-pressed="${LANG === l}">${label}</button>`).join('');
}
$('#lang').onclick = e => {
  const b = e.target.closest('button[data-l]');
  if (!b || b.dataset.l === LANG) return;
  LANG = b.dataset.l;
  document.documentElement.lang = LANG;
  try { localStorage.setItem('lang', LANG); } catch {}
  renderLang();
  renderNav();
  renderThemeBtn();
  renderHealth();
  route();  // redraw the current screen in the new language (unsaved edits are saved first)
};

function route() {
  view?.cleanup?.();
  const [name, arg] = location.hash.replace(/^#\/?/, '').split('/');
  markNav();
  const main = $('#main');
  main.className = '';
  main.innerHTML = '';
  main.scrollTop = 0;
  const views = { import: ImportView, invoices: InvoicesView, review: ReviewView };
  view = (views[name] || DashboardView)(main, arg) || {};
}

// ---------- importing (drag & drop is handled in Python, which knows the real file paths) ----------
function addResults(results) {
  if (!results || !results.length) return;
  S.imports.push(...results);
  const count = s => results.filter(r => r.status === s).length;
  const added = count('added'), dup = count('duplicate'), bad = count('unsupported');
  const parts = [added && t('imp.added', { n: added }), dup && t('imp.duplicate', { n: dup }), bad && t('imp.unsupported', { n: bad })].filter(Boolean);
  toast(parts.join(' · ') || t('imp.nothing'), added ? 'good' : '',
    location.hash.startsWith('#/import') ? null : { label: t('toast.view'), fn: () => (location.hash = '#/import') });
  refresh();
}
window.onImported = addResults;
let dragDepth = 0;
document.addEventListener('dragenter', e => { e.preventDefault(); dragDepth++; $('#drop')?.classList.add('over'); });
document.addEventListener('dragleave', () => { if (--dragDepth <= 0) { dragDepth = 0; $('#drop')?.classList.remove('over'); } });
document.addEventListener('dragover', e => e.preventDefault());
document.addEventListener('drop', e => { e.preventDefault(); dragDepth = 0; $('#drop')?.classList.remove('over'); });

// ================= Dashboard =================
function DashboardView(main) {
  main.innerHTML = `<div class="page">
    <header class="page-head">
      <div><h1>${t('d.title')}</h1><p class="sub">${esc(t('d.sub', { company: S.schema.our_company }))}</p></div>
      <div class="head-actions">
        <label class="switch"><input type="checkbox" id="d-rev" ${S.dash.review ? 'checked' : ''}>${t('d.include_review')}</label>
        <select class="input sm" id="d-year" aria-label="${t('d.all_years')}"></select>
      </div>
    </header>
    <div id="d-body"></div></div>`;
  let sig = null, chart = null, showTable = false;
  const signature = () => S.list.map(i => `${i.id}:${i.status}:${i.warning_count}:${i.total_amount}:${i.issue_date}`).join('|');
  $('#d-rev').onchange = e => { S.dash.review = e.target.checked; load(); };
  $('#d-year').onchange = e => { S.dash.year = e.target.value; load(); };
  const onResize = () => chart && drawChart();
  window.addEventListener('resize', onResize);

  async function load() {
    sig = signature();
    const st = await api.stats(S.dash.year, S.dash.review);
    const sel = $('#d-year');
    if (!sel) return;
    sel.innerHTML = `<option value="all">${t('d.all_years')}</option>` + st.years.map(y => `<option value="${y}">${y}</option>`).join('');
    sel.value = st.years.includes(S.dash.year) ? S.dash.year : 'all';
    render(st);
  }

  const tile = (label, value, foot) =>
    `<div class="card tile"><div class="tile-label">${label}</div><div class="tile-value">${value}</div><div class="tile-foot">${foot}</div></div>`;
  const cardHead = (title, sub, extra = '') =>
    `<div class="card-head"><div><div class="card-title">${title}</div><div class="card-sub">${esc(sub)}</div></div>${extra}</div>`;

  function render(st) {
    const c = st.counts, cur = st.currency, body = $('#d-body');
    if (!c.total) {
      body.innerHTML = `<div class="card empty">${icon('upload')}<h2>${t('d.empty_title')}</h2><p>${t('d.empty_text')}</p>
        <a class="btn primary" href="#/import">${icon('upload')}${t('d.import_btn')}</a></div>`;
      chart = null;
      return;
    }
    const processed = (c.review || 0) + (c.approved || 0), busyCount = (c.queued || 0) + (c.processing || 0);
    const pct = processed ? Math.round(((c.approved || 0) / processed) * 100) : 0;
    const vat = st.outgoing.vat - st.incoming.vat;
    const attention = S.list.filter(i => i.status === 'error' || (i.status === 'review' && i.warning_count))
      .sort((a, b) => (b.status === 'error') - (a.status === 'error') || b.warning_count - a.warning_count).slice(0, 7);
    const foot = [c.review ? `<a href="#/invoices" data-filter="review">${t('d.to_review', { n: c.review })}</a>` : t('d.everything_reviewed'),
      c.error && `<a href="#/invoices" data-filter="error">${t('d.failed', { n: c.error })}</a>`, busyCount && t('d.processing', { n: busyCount })].filter(Boolean).join(' · ');
    body.innerHTML = `
      <div class="grid-4">
        ${tile(icon('arrowDownLeft', 'in') + t('d.incoming'), money(st.incoming.total, cur), t('d.count_vat', { n: st.incoming.count, vat: money(st.incoming.vat, cur) }))}
        ${tile(icon('arrowUpRight', 'out') + t('d.outgoing'), money(st.outgoing.total, cur), t('d.count_vat', { n: st.outgoing.count, vat: money(st.outgoing.vat, cur) }))}
        ${tile(t('d.vat_balance'), money(vat, cur), vat >= 0 ? t('d.vat_pay') : t('d.vat_claim'))}
        <div class="card tile"><div class="tile-label">${t('d.review_progress')}</div>
          <div class="tile-value">${c.approved || 0}<span class="muted" style="font-size:15px;font-weight:500">${t('d.of_approved', { n: processed })}</span></div>
          <div class="meter" role="meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><span style="width:${pct}%"></span></div>
          <div class="tile-foot">${foot}</div></div>
      </div>
      <div class="grid-main mt">
        <div class="card">${cardHead(t('d.monthly'), t('d.monthly_sub', { cur }),
          `<div class="head-actions"><div class="legend"><span><i class="sw-in"></i>${t('dir.incoming')}</span><span><i class="sw-out"></i>${t('dir.outgoing')}</span></div>
          <button class="btn ghost sm" id="tbl-toggle">${showTable ? t('d.chart') : t('d.table')}</button></div>`)}
          <div class="card-body"><div class="chart" id="chart"></div></div></div>
        <div class="card">${cardHead(t('d.attention'), t('d.attention_sub'))}
          <div class="card-body">${attention.length ? `<div class="attn">${attention.map(attnRow).join('')}</div>` : `<div class="empty-sm">${icon('check')} ${t('d.nothing_attention')}</div>`}</div></div>
      </div>
      <div class="grid-2 mt">
        <div class="card">${cardHead(t('d.top_suppliers'), t('d.top_suppliers_sub', { cur }))}<div class="card-body">${topList(st.top_in, 'in', cur)}</div></div>
        <div class="card">${cardHead(t('d.top_customers'), t('d.top_customers_sub', { cur }))}<div class="card-body">${topList(st.top_out, 'out', cur)}</div></div>
      </div>
      ${st.other_currency ? `<div class="note">${icon('info')}${t('d.other_currency', { n: st.other_currency })}</div>` : ''}`;
    chart = { months: st.monthly, cur };
    $('#tbl-toggle').onclick = () => { showTable = !showTable; $('#tbl-toggle').textContent = showTable ? t('d.chart') : t('d.table'); drawChart(); };
    $$('[data-filter]', body).forEach(a => (a.onclick = () => { S.filters.status = a.dataset.filter; }));
    drawChart();
  }

  function attnRow(i) {
    return `<a href="#/review/${i.id}">${i.status === 'error' ? statusChip('error') : checksChip(i)}
      <div class="ellipsis"><div class="attn-name ellipsis">${esc(i.partner_name || i.filename)}</div>
      <div class="attn-meta ellipsis">${esc(i.invoice_number ? t('d.invoice_no', { no: i.invoice_number }) : i.filename)}</div></div>${icon('chevronRight', 'muted')}</a>`;
  }

  function topList(items, cls, cur) {
    if (!items.length) return `<div class="empty-sm">${t('d.no_invoices')}</div>`;
    const max = Math.max(...items.map(i => i.total), 1);
    return `<div class="toplist">${items.map(it => `<div class="top-row" title="${esc(it.name)}">
      <div class="top-name ellipsis">${esc(it.name)} <span class="muted">· ${it.count}</span></div><div class="top-val num">${money(it.total, cur)}</div>
      <div class="top-bar"><span class="${cls}" style="width:${Math.max(1, (it.total / max) * 100)}%"></span></div></div>`).join('')}</div>`;
  }

  function drawChart() {
    const host = $('#chart');
    if (!host || !chart) return;
    const { months, cur } = chart;
    if (!months.length) { host.innerHTML = `<div class="empty-sm">${t('d.no_dated')}</div>`; return; }
    if (showTable) {
      host.innerHTML = `<table class="ctable"><thead><tr><th>${t('d.month')}</th><th class="num">${t('dir.incoming')}</th><th class="num">${t('dir.outgoing')}</th></tr></thead><tbody>
        ${months.map(m => `<tr><td>${fullMonth(m.month)}</td><td class="num">${money(m.incoming, cur)}</td><td class="num">${money(m.outgoing, cur)}</td></tr>`).join('')}</tbody></table>`;
      return;
    }
    const W = Math.max(360, host.clientWidth), H = 250, m = { t: 10, r: 4, b: 26, l: 46 };
    const { max, step } = niceScale(Math.max(1, ...months.flatMap(d => [d.incoming, d.outgoing])), 4);
    const iw = W - m.l - m.r, ih = H - m.t - m.b, band = iw / months.length;
    const bw = Math.max(3, Math.min(24, (band - 12) / 2 - 1));
    const y = v => m.t + ih - (v / max) * ih;
    let s = '';
    months.forEach((_, i) => (s += `<rect class="hit" x="${m.l + band * i}" y="${m.t}" width="${band}" height="${ih}" data-i="${i}"/>`));
    for (let k = 0; k * step <= max + 1e-9; k++) {
      const v = k * step;
      if (k) s += `<line class="grid" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/>`;
      s += `<text class="tick" x="${m.l - 8}" y="${y(v)}" text-anchor="end" dominant-baseline="middle">${compact(v)}</text>`;
    }
    const every = Math.ceil(months.length / Math.max(1, Math.floor(iw / 56)));
    months.forEach((d, i) => {
      const cx = m.l + band * i + band / 2;
      s += col(cx - 1 - bw, y(d.incoming), bw, y(0) - y(d.incoming), 'in') + col(cx + 1, y(d.outgoing), bw, y(0) - y(d.outgoing), 'out');
      if (i % every === 0) s += `<text class="tick" x="${cx}" y="${H - 6}" text-anchor="middle">${monthLabel(d.month, i === 0 || d.month.endsWith('-01'))}</text>`;
    });
    s += `<line class="base" x1="${m.l}" x2="${W - m.r}" y1="${y(0)}" y2="${y(0)}"/>`;
    host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}" role="img" aria-label="${t('d.chart_aria')}">${s}</svg><div class="tip" hidden></div>`;
    const tip = $('.tip', host);
    $$('.hit', host).forEach(r => {
      r.onmousemove = e => {
        const d = months[r.dataset.i];
        tip.hidden = false;
        tip.innerHTML = `<div class="tip-title">${fullMonth(d.month)}</div>
          <div class="tip-row"><i class="sw-in"></i>${t('dir.incoming')}<b>${money(d.incoming, cur)}</b></div>
          <div class="tip-row"><i class="sw-out"></i>${t('dir.outgoing')}<b>${money(d.outgoing, cur)}</b></div>`;
        const box = host.getBoundingClientRect();
        let x = e.clientX - box.left + 14;
        if (x + tip.offsetWidth > box.width) x = e.clientX - box.left - tip.offsetWidth - 14;
        tip.style.left = `${x}px`;
        tip.style.top = `${Math.max(0, e.clientY - box.top - 24)}px`;
      };
      r.onmouseleave = () => (tip.hidden = true);
    });
  }

  load();
  return { cleanup: () => window.removeEventListener('resize', onResize), onList: () => { if (signature() !== sig) load(); } };
}

function col(x, y, w, h, cls) {
  // column with a 4px rounded data end, square at the baseline
  if (h < 0.5) return '';
  const r = Math.min(4, h, w / 2);
  return `<path class="bar ${cls}" d="M${x} ${y + h}V${y + r}A${r} ${r} 0 0 1 ${x + r} ${y}H${x + w - r}A${r} ${r} 0 0 1 ${x + w} ${y + r}V${y + h}Z"/>`;
}
function niceScale(maxV, n) {
  const raw = maxV / n, mag = 10 ** Math.floor(Math.log10(raw)), f = raw / mag;
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * mag;
  return { step, max: step * Math.ceil(maxV / step) };
}

// ================= Import =================
function ImportView(main) {
  main.innerHTML = `<div class="page">
    <header class="page-head"><div><h1>${t('i.title')}</h1><p class="sub">${t('i.sub')}</p></div></header>
    <div class="drop" id="drop">${icon('upload')}
      <div class="drop-title">${t('i.drop_title')}</div>
      <div class="muted">${t('i.drop_sub')}</div>
      <div class="drop-actions"><button class="btn primary" id="pick-files">${icon('file')}${t('i.choose_files')}</button><button class="btn" id="pick-folder">${icon('folder')}${t('i.choose_folder')}</button></div>
    </div>
    <div class="card mt" id="imp-card" hidden>
      <div class="card-head"><div><div class="card-title">${t('i.session')}</div><div class="card-sub" id="imp-sum"></div></div>
        <div class="head-actions"><a class="btn sm" href="#/invoices">${t('i.open_invoices')}</a><button class="btn ghost sm" id="imp-clear">${t('i.clear')}</button></div></div>
      <div class="progress"><span id="imp-bar"></span></div>
      <div class="table-wrap"><table class="table"><thead><tr><th>${t('c.file')}</th><th>${t('c.status')}</th><th>${t('c.partner')}</th><th class="num">${t('c.total')}</th><th>${t('c.checks')}</th></tr></thead><tbody id="imp-rows"></tbody></table></div>
    </div></div>`;
  const pickWith = fn => async () => { try { addResults(await fn()); } catch (e) { toast(t('imp.failed', { err: e.message || e }), 'crit'); } };
  $('#pick-files').onclick = pickWith(api.choose_files);
  $('#pick-folder').onclick = pickWith(api.choose_folder);
  $('#imp-clear').onclick = () => { S.imports = []; render(); };

  function render() {
    const card = $('#imp-card');
    if (!card) return;
    card.hidden = !S.imports.length;
    if (!S.imports.length) return;
    const byId = new Map(S.list.map(i => [i.id, i]));
    let done = 0;
    $('#imp-rows').innerHTML = S.imports.map(r => {
      const inv = r.id != null ? byId.get(r.id) : null;
      let status, partner = '', total = '', checks = '';
      if (r.status === 'unsupported') { status = `<span class="chip">${icon('x')}${t('i.not_supported')}</span>`; done++; }
      else if (r.status === 'duplicate') { status = `<span class="chip">${icon('copy')}${t('i.already')}</span>`; done++; }
      else if (!inv) { status = `<span class="chip">${icon('x')}${t('i.deleted')}</span>`; done++; }
      else {
        status = statusChip(inv.status);
        if (inv.status !== 'queued' && inv.status !== 'processing') done++;
        partner = esc(inv.partner_name || '');
        total = typeof inv.total_amount === 'number' ? money(inv.total_amount, inv.currency) : '';
        checks = checksChip(inv);
      }
      return `<tr ${inv ? `data-href="#/review/${inv.id}"` : ''}><td class="ellipsis" style="max-width:360px">${esc(r.name)}</td><td>${status}</td><td class="partner ellipsis">${partner}</td><td class="num">${total}</td><td>${checks}</td></tr>`;
    }).join('');
    $$('#imp-rows tr[data-href]').forEach(tr => (tr.onclick = () => (location.hash = tr.dataset.href)));
    const n = S.imports.length, left = n - done;
    const added = S.imports.filter(r => r.status === 'added').length, dup = S.imports.filter(r => r.status === 'duplicate').length;
    $('#imp-bar').style.width = `${(done / n) * 100}%`;
    $('#imp-sum').textContent = [t('i.sum_files', { n }), t('i.sum_added', { n: added }), dup && t('i.sum_dup', { n: dup }),
      left ? t('i.sum_left', { n: left }) : t('i.all_done')].filter(Boolean).join(' · ');
  }
  render();
  return { onList: render };
}

// ================= Invoices =================
const COLS = [
  ['status', 'c.status'], ['invoice_number', 'c.invoice_no'], ['partner_name', 'c.partner'], ['supply_date', 'c.supply', 'num'],
  ['due_date', 'c.due', 'num'], ['total_amount', 'c.total', 'num'], ['payment_date', 'c.paid', 'num'], ['warning_count', 'c.checks'], ['filename', 'c.file'],
];
function exportDialog() {
  // resolves with {direction, which} or null
  return new Promise(resolve => {
    const d = $('#dialog');
    d.innerHTML = `<form method="dialog"><h2>${t('ex.title')}</h2><p>${t('ex.text')}</p><div class="dlg-fields">
      <label>${t('ex.kind')}<select class="input" id="ex-dir"><option value="incoming">${t('ex.incoming')}</option><option value="outgoing">${t('ex.outgoing')}</option><option value="all">${t('ex.all_dirs')}</option></select></label>
      <label>${t('ex.status')}<select class="input" id="ex-st"><option value="approved">${t('ex.approved')}</option><option value="all">${t('ex.all')}</option></select></label></div>
      <div class="dlg-actions"><button class="btn" value="">${t('dlg.cancel')}</button><button class="btn primary" value="go">${icon('download')}${t('ex.go')}</button></div></form>`;
    d.onclose = () => resolve(d.returnValue === 'go' ? { direction: $('#ex-dir', d).value, which: $('#ex-st', d).value } : null);
    d.returnValue = '';
    d.showModal();
  });
}
function InvoicesView(main) {
  const F = S.filters;
  main.innerHTML = `<div class="page wide">
    <header class="page-head"><div><h1>${t('l.title')}</h1><p class="sub" id="inv-sub"></p></div>
      <div class="head-actions"><button class="btn" id="exp">${icon('download')}${t('l.export')}</button><button class="btn primary" id="next">${icon('check')}${t('l.review_next')}</button></div></header>
    <div class="toolbar">
      <div class="search">${icon('search')}<input class="input" id="q" placeholder="${t('l.search')}" value="${esc(F.q)}"></div>
      <div class="seg" id="st"></div>
      <select class="input sm" id="dir" aria-label="${t('c.direction')}"><option value="all">${t('l.dir_all')}</option><option value="incoming">${t('dir.incoming')}</option><option value="outgoing">${t('dir.outgoing')}</option></select>
    </div>
    <div class="card"><div class="table-wrap"><table class="table"><thead id="thead"></thead><tbody id="tbody"></tbody></table></div></div></div>`;
  $('#dir').value = F.dir;
  $('#q').oninput = e => { F.q = e.target.value; render(); };
  $('#dir').onchange = e => { F.dir = e.target.value; render(); };
  $('#st').onclick = e => { const b = e.target.closest('button'); if (b) { F.status = b.dataset.s; render(); } };
  $('#thead').onclick = e => {
    const th = e.target.closest('th[data-k]');
    if (!th) return;
    if (F.sort === th.dataset.k) F.desc = !F.desc; else { F.sort = th.dataset.k; F.desc = ['total_amount', 'issue_date', 'due_date', 'warning_count'].includes(F.sort); }
    render();
  };
  $('#tbody').onclick = e => { const tr = e.target.closest('tr[data-id]'); if (tr) location.hash = `#/review/${tr.dataset.id}`; };
  $('#next').onclick = () => {
    const st = new Map(S.list.map(i => [i.id, i.status]));
    const id = S.order.find(i => st.get(i) === 'review') ?? S.list.find(i => i.status === 'review')?.id;
    if (id != null) location.hash = `#/review/${id}`; else toast(t('l.nothing_left'), 'good');
  };
  $('#exp').onclick = async () => {
    const choice = await exportDialog();
    if (!choice) return;
    try {
      const r = await api.export(choice.which, LANG, choice.direction);
      if (r) toast(t('ex.done', { n: r.count }), 'good', { label: t('ex.open'), fn: () => api.open_file(r.path) });
    } catch (e) { toast(t('ex.failed', { err: e.message || e }), 'crit'); }
  };

  function rows() {
    const q = F.q.trim().toLowerCase();
    const list = S.list.filter(i => {
      if (F.status === 'processing' ? i.status !== 'queued' && i.status !== 'processing' : F.status !== 'all' && i.status !== F.status) return false;
      if (F.dir !== 'all' && i.direction !== F.dir) return false;
      return !q || [i.invoice_number, i.partner_name, i.partner_ico, i.variable_symbol, i.filename]
        .some(v => String(v ?? '').toLowerCase().includes(q));
    });
    const k = F.sort, dir = F.desc ? -1 : 1;
    list.sort((a, b) => {
      const x = a[k], y = b[k];
      if (x == null || x === '') return y == null || y === '' ? 0 : 1;  // empty values last
      if (y == null || y === '') return -1;
      return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'sk')) * dir;
    });
    S.order = list.map(i => i.id);
    return list;
  }

  function render() {
    if (!$('#tbody')) return;
    const count = st => S.list.filter(i => (st === 'processing' ? i.status === 'queued' || i.status === 'processing' : st === 'all' || i.status === st)).length;
    $('#st').innerHTML = [['all', 'l.f_all'], ['review', 'l.f_review'], ['approved', 'l.f_approved'], ['processing', 'l.f_processing'], ['error', 'l.f_error']]
      .map(([s, l]) => `<button data-s="${s}" class="${F.status === s ? 'on' : ''}">${t(l)}<span class="count">${count(s)}</span></button>`).join('');
    const c = s => S.list.filter(i => i.status === s).length;
    $('#inv-sub').textContent = t('l.sub', { n: S.list.length, review: c('review'), approved: c('approved') });
    $('#thead').innerHTML = `<tr>${COLS.map(([k, l, cls]) => `<th class="sortable ${cls || ''}" data-k="${k}">${t(l)}${F.sort === k ? `<span class="arrow">${F.desc ? ' ↓' : ' ↑'}</span>` : ''}</th>`).join('')}</tr>`;
    const list = rows();
    $('#tbody').innerHTML = !S.list.length
      ? `<tr><td colspan="${COLS.length}"><div class="empty">${icon('list')}<h2>${t('d.empty_title')}</h2><p><a href="#/import">${t('l.empty_link')}</a>${t('l.empty_rest')}</p></div></td></tr>`
      : !list.length ? `<tr><td colspan="${COLS.length}" class="empty-sm" style="text-align:center;padding:32px">${t('l.no_match')}</td></tr>`
      : list.map(i => `<tr data-id="${i.id}"><td>${statusChip(i.status)}</td><td>${esc(i.invoice_number || '—')}</td>
          <td class="partner ellipsis" title="${esc(i.partner_name || '')}">${i.direction === 'outgoing' ? icon('arrowUpRight', 'dir-out') + ' ' : ''}${esc(i.partner_name || '—')}</td>
          <td class="num">${fmtDate(i.supply_date) || '—'}</td><td class="num">${fmtDate(i.due_date) || '—'}</td>
          <td class="num">${money(i.total_amount, i.currency)}</td><td class="num">${fmtDate(i.payment_date) || '<span class="muted">—</span>'}</td><td>${checksChip(i)}</td>
          <td class="file ellipsis" title="${esc(i.filename)}">${esc(i.filename)}</td></tr>`).join('');
  }
  render();
  return { onList: render };
}

// ================= Review =================
function ReviewView(main, arg) {
  const id = Number(arg);
  main.className = 'full';
  main.innerHTML = `<div class="review"><div class="rbar" id="rbar"></div><div class="rbody">
      <section class="viewer"><div class="vtools" id="vtools"></div><div class="pages" id="pages"></div></section>
      <aside class="panel"><div class="tabs" id="tabs">${[['fields', 'r.tab_fields'], ['text', 'r.tab_text'], ['details', 'r.tab_details']]
        .map(([k, l]) => `<button data-tab="${k}" class="${k === 'fields' ? 'on' : ''}">${t(l)}</button>`).join('')}</div><div class="pbody" id="pbody"></div></aside>
    </div></div>`;
  const pages = $('#pages');
  let inv = null, tab = 'fields', active = null, timer = null, lastSent = '', saving = Promise.resolve(), gone = false;
  const locIdx = {};
  const processing = () => inv && (inv.status === 'queued' || inv.status === 'processing');
  const orderIds = () => (S.order.includes(id) ? S.order : S.list.map(i => i.id));

  async function load() {
    inv = await api.get(id);
    if (!inv) {
      main.className = '';
      main.innerHTML = `<div class="page"><div class="card empty">${icon('file')}<h2>${t('r.nf_title')}</h2><p>${t('r.nf_text')}</p><a class="btn" href="#/invoices">${t('r.back')}</a></div></div>`;
      gone = true;
      return;
    }
    renderBar();
    renderViewer();
    renderTab();
  }

  function renderBar() {
    const order = orderIds(), pos = order.indexOf(id), approved = inv.status === 'approved';
    $('#rbar').innerHTML = `
      <a class="btn ghost icon-btn" href="#/invoices" title="${t('r.back')}">${icon('arrowLeft')}</a>
      <div class="rb-title"><div class="rb-name ellipsis" id="rb-name"></div>
        <div class="rb-meta ellipsis">${esc(inv.filename)} · ${t('r.pages', { n: inv.pages })}${inv.source ? ` · ${esc(srcText(inv.source))}` : ''}</div></div>
      <span id="rb-status">${statusChip(inv.status)}</span>
      <div class="spacer"></div>
      <span class="save-state" id="save-state"></span>
      <span class="pos">${pos >= 0 ? `${pos + 1} / ${order.length}` : ''}</span>
      <div class="btn-group"><button class="btn icon-btn" id="prev" title="${t('r.prev')}" ${pos <= 0 ? 'disabled' : ''}>${icon('chevronLeft')}</button>
        <button class="btn icon-btn" id="nextb" title="${t('r.next')}" ${pos < 0 || pos >= order.length - 1 ? 'disabled' : ''}>${icon('chevronRight')}</button></div>
      <div class="sep"></div>
      <button class="btn icon-btn" id="open" title="${t('r.open')}">${icon('external')}</button>
      <button class="btn icon-btn" id="redo" title="${t('r.redo')}" ${processing() ? 'disabled' : ''}>${icon('refresh')}</button>
      <button class="btn icon-btn danger" id="del" title="${t('r.delete')}">${icon('trash')}</button>
      <div class="sep"></div>
      ${approved ? `<button class="btn" id="reopen">${icon('undo')}${t('r.reopen')}</button><button class="btn primary" id="approve">${t('r.next_review')}${icon('chevronRight')}</button>`
        : `<button class="btn primary" id="approve" ${processing() ? 'disabled' : ''}>${icon('check')}${esc(t('r.approve'))} <kbd>Ctrl ↵</kbd></button>`}`;
    $('#rb-name').textContent = inv.fields.partner_name || inv.filename;
    $('#rb-name').title = inv.filename;
    $('#prev').onclick = () => step(-1);
    $('#nextb').onclick = () => step(1);
    $('#open').onclick = () => api.open_original(id);
    $('#redo').onclick = reprocess;
    $('#del').onclick = remove;
    $('#approve').onclick = approve;
    if ($('#reopen')) $('#reopen').onclick = async () => { inv = await api.set_status(id, 'review'); renderBar(); updateChecks(); refresh(); };
  }

  // ----- document viewer -----
  function renderViewer() {
    $('#vtools').innerHTML = `<button class="btn ghost icon-btn sm" id="zout" title="${t('r.zoom_out')}">${icon('zoomOut')}</button>
      <span class="zoom-val" id="zval"></span><button class="btn ghost icon-btn sm" id="zin" title="${t('r.zoom_in')}">${icon('zoomIn')}</button>
      <button class="btn ghost sm" id="zfit" title="${t('r.fit_title')}">${icon('fit')}${t('r.fit')}</button><div class="sep"></div><div class="vhint" id="vhint"></div>`;
    pages.innerHTML = Array.from({ length: inv.pages || 1 }, (_, n) => `<div class="pg" data-p="${n}"><img alt="${t('r.page_alt', { n: n + 1 })}"><div class="ov"></div></div>`).join('');
    const ovs = $$('.ov', pages), parts = ovs.map(() => []);
    (inv.items || []).forEach(([p, x1, y1, x2, y2], i) => parts[p] && parts[p].push(
      `<div class="tok" data-i="${i}" style="left:${x1 * 100}%;top:${y1 * 100}%;width:${(x2 - x1) * 100}%;height:${(y2 - y1) * 100}%"></div>`));
    ovs.forEach((ov, p) => (ov.innerHTML = parts[p].join('')));
    const imgs = $$('.pg img', pages);
    let loaded = 0;
    imgs.forEach((img, n) => {
      img.onload = () => { if (++loaded === imgs.length && active) highlight(active); };  // page sizes are known only now
      api.page(id, n).then(src => (img.src = src)).catch(() => (img.alt = t('r.page_fail')));
    });
    $('#zout').onclick = () => setZoom(S.zoom / 1.2);
    $('#zin').onclick = () => setZoom(S.zoom * 1.2);
    $('#zfit').onclick = () => setZoom(1);
    pages.onwheel = e => { if (e.ctrlKey) { e.preventDefault(); setZoom(S.zoom * (e.deltaY < 0 ? 1.1 : 1 / 1.1)); } };
    pages.onclick = e => { const tk = e.target.closest('.tok'); if (tk && active) pick(inv.items[+tk.dataset.i][5]); };
    applyZoom();
    hint();
  }
  function setZoom(z) { S.zoom = Math.min(4, Math.max(0.4, z)); applyZoom(); }
  function applyZoom() { pages.style.setProperty('--zoom', S.zoom); $('#zval').textContent = `${Math.round(S.zoom * 100)}%`; }
  function hint() {
    const el = $('#vhint');
    if (!el) return;
    if (!active || !S.FIELD[active]) {
      pages.classList.remove('picking');
      el.innerHTML = `${icon('pointer')}<span class="ellipsis">${t('r.hint_none')}</span>`;
      return;
    }
    const fd = S.FIELD[active], n = (inv.locations?.[active] || []).length, can = fd.type !== 'enum';
    pages.classList.toggle('picking', can);
    el.innerHTML = `${icon('target')}<span class="ellipsis"><b>${esc(fieldLabel(fd))}</b> · ${n ? t('r.hint_found', { n }) : t('r.hint_notfound')}${can ? ` · ${t('r.hint_pick')}` : ''}</span>`;
  }
  function highlight(key, scroll = true) {
    $$('.hl', pages).forEach(e => e.remove());
    const boxes = (key && inv.locations?.[key]) || [], ovs = $$('.ov', pages), cur = (locIdx[key] || 0) % Math.max(1, boxes.length);
    boxes.forEach(([p, x1, y1, x2, y2], i) => {
      if (!ovs[p]) return;
      const d = document.createElement('div');
      d.className = `hl${i === cur ? ' current' : ''}`;
      d.style.cssText = `left:calc(${x1 * 100}% - 3px);top:calc(${y1 * 100}% - 2px);width:calc(${(x2 - x1) * 100}% + 6px);height:calc(${(y2 - y1) * 100}% + 4px)`;
      ovs[p].append(d);
    });
    if (scroll && boxes.length) $('.hl.current', pages)?.scrollIntoView({ block: 'center', inline: 'center', behavior: 'smooth' });
  }

  // ----- side panel -----
  $('#tabs').onclick = async e => {
    const b = e.target.closest('button[data-tab]');
    if (!b || b.dataset.tab === tab) return;
    await save();
    tab = b.dataset.tab;
    $$('#tabs button').forEach(x => x.classList.toggle('on', x === b));
    renderTab();
  };
  function renderTab() { if (tab === 'fields') renderFields(); else if (tab === 'text') renderText(); else renderDetails(); }

  // on outgoing invoices the other party is the customer, not the supplier
  const fieldText = fd => (fd.key === 'partner_name' && inv.fields.direction === 'outgoing' ? t('f.customer') : fieldShort(fd));

  function fieldHTML(fd) {
    const v = inv.fields[fd.key], wide = ['direction', 'partner_name'].includes(fd.key);
    let input;
    if (fd.type === 'enum') {
      const dir = fd.key === 'direction';  // only the direction has icons; other choices use opt.<value> labels
      input = `<div class="seg full" data-enum="${fd.key}">${fd.options.map(o => `<button type="button" data-v="${o}" class="${v === o ? 'on' : ''}">
        ${dir ? icon(o === 'incoming' ? 'arrowDownLeft' : 'arrowUpRight', o === 'incoming' ? 'dir-in' : 'dir-out') : ''}${t(dir ? `dir.${o}` : `opt.${o}`)}</button>`).join('')}</div>`;
    } else if (fd.type === 'textarea') {
      input = `<textarea class="input" data-k="${fd.key}" rows="3" placeholder="${t('r.note_ph')}">${esc(v ?? '')}</textarea>`;
    } else {
      input = `<input class="input${fd.type === 'number' ? ' num' : ''}" data-k="${fd.key}" value="${esc(display(fd, v))}"
        placeholder="${fd.type === 'date' ? t('r.date_ph') : fd.type === 'number' ? '0,00' : ''}" spellcheck="false" autocomplete="off">`;
    }
    const side = fd.manual  // a date typed by hand gets a "today" shortcut instead of "show on the document"
      ? `<button type="button" class="loc" data-today="${fd.key}">${icon('clock')}<span>${t('r.today')}</span></button>`
      : `<button type="button" class="loc" data-loc="${fd.key}" title="${t('r.show_title')}" hidden>${icon('target')}<span></span></button>`;
    return `<div class="field${wide ? ' wide' : ''}" data-f="${fd.key}">
      <label><span><span class="lbl">${esc(fieldText(fd))}</span>${fd.required ? ' <span class="req">*</span>' : ''}<span class="vmark" data-vm="${fd.key}" title="${esc(t('c.verified'))}" hidden>${icon('check')}</span></span>${side}</label>
      ${input}<div class="fmsg" data-msg="${fd.key}"></div><div class="fai" data-ai="${fd.key}"></div></div>`;
  }

  function renderFields() {
    const body = $('#pbody');
    if (processing()) {
      body.innerHTML = `<div class="processing">${icon('spinner', 'spin')}<h3>${inv.status === 'queued' ? t('r.queued') : t('r.reading')}</h3>
        <p class="muted">${t('r.reading_sub')}</p></div>`;
      return;
    }
    const shown = S.schema.fields.filter(f => !f.hidden), groups = [...new Set(shown.map(f => f.group))];
    body.innerHTML = '<div id="checks"></div>'
      + (inv.status === 'error' ? `<div class="callout crit"><div class="callout-head">${icon('x')}${t('r.failed')}</div><p>${esc(errText(inv.error))}</p>
        <div class="callout-actions"><button class="btn sm" id="retry">${icon('refresh')}${t('r.retry')}</button></div></div>` : '')
      + groups.map(g => `<section class="fgroup"><h3>${esc(t(`g.${g}`))}</h3><div class="fgrid">${shown.filter(f => f.group === g).map(fieldHTML).join('')}</div></section>`).join('');
    $$('[data-k]', body).forEach(el => {
      el.addEventListener('input', scheduleSave);
      el.addEventListener('focus', () => setActive(el.dataset.k));
      el.addEventListener('change', () => save(el.dataset.k));
    });
    $$('[data-enum]', body).forEach(seg => seg.addEventListener('click', e => {
      const b = e.target.closest('button');
      if (!b) return;
      $$('button', seg).forEach(x => x.classList.toggle('on', x === b));
      setActive(seg.dataset.enum, false);
      save();
    }));
    $$('[data-today]', body).forEach(b => (b.onclick = e => {
      e.preventDefault();
      const k = b.dataset.today, d = new Date();
      $(`[data-k="${k}"]`, body).value = `${String(d.getDate()).padStart(2, '0')}.${String(d.getMonth() + 1).padStart(2, '0')}.${d.getFullYear()}`;
      save(k);
    }));
    $$('[data-loc]', body).forEach(b => (b.onclick = e => {
      e.preventDefault();
      const k = b.dataset.loc;
      if (active === k) locIdx[k] = (locIdx[k] || 0) + 1;  // repeated clicks walk through the matches
      setActive(k);
    }));
    $('#retry')?.addEventListener('click', reprocess);
    lastSent = JSON.stringify(readForm());
    updateChecks();
    if (active) setActive(active, false);
  }

  function renderText() {
    $('#pbody').innerHTML = inv.text
      ? `<div class="head-actions" style="justify-content:space-between;margin-bottom:12px"><span class="muted">${esc(t('r.text_from', { source: srcText(inv.source) }))}</span>
          <button class="btn sm" id="copy">${icon('copy')}${t('r.copy')}</button></div><pre class="doctext">${esc(inv.text)}</pre>`
      : `<div class="empty-sm">${t('r.no_text')}</div>`;
    $('#copy')?.addEventListener('click', () => navigator.clipboard.writeText(inv.text).then(() => toast(t('r.copied'))));
  }

  function renderDetails() {
    const secs = v => (typeof v === 'number' ? `${v.toFixed(1)} s` : '—');
    const rows = [['dt.file', inv.filename], ['dt.size', inv.size ? `${Math.round(inv.size / 1024)} KB` : '—'], ['dt.pages', inv.pages],
      ['dt.source', srcText(inv.source) || '—'], ['dt.reading', secs(inv.t_read)], ['dt.gemma', secs(inv.t_llm)], ['dt.imported', fmtDT(inv.created_at)],
      ['dt.processed', fmtDT(inv.processed_at)], ['dt.approved', fmtDT(inv.approved_at)], ['dt.changed', fmtDT(inv.updated_at)],
      ['dt.model', S.schema.model], ['dt.id', `#${inv.id}`]];
    $('#pbody').innerHTML = `<dl class="details">${rows.map(([k, v]) => `<dt>${t(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>
      <div class="mt"><button class="btn sm" id="open2">${icon('external')}${t('r.open_file')}</button></div>`;
    $('#open2').onclick = () => api.open_original(id);
  }

  function setActive(key, scroll = true) {
    active = key;
    $$('.field', $('#pbody')).forEach(f => f.classList.toggle('active', f.dataset.f === key));
    highlight(key, scroll);
    hint();
  }

  function pick(text) {
    // a piece of text clicked on the document goes into the selected field
    const fd = S.FIELD[active], el = $(`[data-k="${active}"]`);
    if (!fd || !el) return;
    let v = text.trim();
    const grab = re => (v.match(re) || [v])[0];
    if (fd.type === 'number') { const all = v.match(/-?\d[\d\s .]*,\d{2}|-?\d[\d\s ,]*\.\d{2}|-?\d+/g); if (all) v = all.at(-1).trim(); }
    else if (fd.type === 'date') { const m = v.match(/(\d{1,2})\s*[./]\s*(\d{1,2})\s*[./]\s*(\d{4})/); if (m) v = `${m[1].padStart(2, '0')}.${m[2].padStart(2, '0')}.${m[3]}`; }
    else if (fd.key === 'partner_ico') v = grab(/\d{8}/);
    else if (fd.key === 'partner_dic') v = grab(/\d{10}/);
    else if (fd.key === 'partner_ic_dph') v = grab(/[A-Z]{2}\d{8,12}/);
    else if (fd.key === 'partner_iban') v = grab(/[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}/).replace(/\s/g, '');
    else if (fd.type !== 'textarea') v = v.replace(/^[^:\d]{1,30}:\s*(?=\S)/, '');  // "Dodávateľ: Name" -> "Name"
    el.value = fd.type === 'textarea' && el.value ? `${el.value} ${v}` : v;
    el.focus();
    save();
  }

  // ----- saving & checks -----
  function readForm() {
    const v = {}, body = $('#pbody');
    $$('[data-k]', body).forEach(el => (v[el.dataset.k] = el.value));
    $$('[data-enum]', body).forEach(seg => (v[seg.dataset.enum] = $('button.on', seg)?.dataset.v ?? null));
    return v;
  }
  const hasForm = () => !!$('#pbody [data-k]');
  const dirty = () => hasForm() && JSON.stringify(readForm()) !== lastSent;
  function setSave(state) {
    const el = $('#save-state');
    if (!el) return;
    el.innerHTML = { saving: `${icon('spinner', 'spin')}${t('r.saving')}`, saved: `${icon('check')}${t('r.saved')}`, error: `${icon('x')}${t('r.not_saved')}`, editing: '' }[state];
  }
  function scheduleSave() { setSave('editing'); clearTimeout(timer); timer = setTimeout(() => save(), 600); }
  function showServerValue(el, k) {
    // put the value as Python understood it into a field the user is not typing in, without re-sending it
    el.value = display(S.FIELD[k], inv.fields[k]);
    const sent = JSON.parse(lastSent);
    sent[k] = el.value;
    lastSent = JSON.stringify(sent);
  }
  function save(reformatKey) {
    clearTimeout(timer);
    saving = saving.then(async () => {
      if (gone || !hasForm()) return;
      const values = readForm(), json = JSON.stringify(values);
      if (json !== lastSent) {
        lastSent = json;
        setSave('saving');
        try { inv = await api.update(id, values); setSave('saved'); }
        catch (e) { setSave('error'); toast(t('r.save_failed', { err: e.message || e }), 'crit'); return; }
        refresh();
      }
      $$('[data-k]', $('#pbody')).forEach(el => {
        const k = el.dataset.k;
        if (el === document.activeElement) return;
        // e.g. DPH recalculated from the corrected amounts, or 1343,07 shown as 1 343,07
        if (k === reformatKey || el.value !== display(S.FIELD[k], inv.fields[k])) showServerValue(el, k);
      });
      updateChecks();
      if (active) { highlight(active, false); hint(); }
    });
    return saving;
  }

  function updateChecks() {
    const body = $('#pbody');
    if (!body || !$('#checks', body)) return;
    const W = inv.warnings || [], ai = inv.extracted || {}, hasAi = Object.keys(ai).length > 0;
    for (const fd of S.schema.fields) {
      const k = fd.key, wrap = $(`.field[data-f="${k}"]`, body);
      if (!wrap) continue;
      const msgs = W.filter(w => w.field === k);
      wrap.classList.toggle('warn', msgs.length > 0);
      const vm = $(`[data-vm="${k}"]`, body);
      if (vm) vm.hidden = (inv.confidence || {})[k] !== 'verified';  // a second, independent reading agrees
      $(`[data-msg="${k}"]`, body).innerHTML = msgs.map(w => `<div>${icon('alert')}<span>${esc(msgText(w))}${w.duplicate_of ? ` · <a href="#/review/${w.duplicate_of}">${t('r.open_dup', { id: w.duplicate_of })}</a>` : ''}</span></div>`).join('');
      const edited = hasAi && !fd.manual && fd.type !== 'textarea' && JSON.stringify(ai[k] ?? null) !== JSON.stringify(inv.fields[k] ?? null);
      const wasRead = fd.type === 'enum' && ai[k] ? t(`dir.${ai[k]}`) : display(fd, ai[k]);
      $(`[data-ai="${k}"]`, body).innerHTML = edited
        ? `<span class="dotm"></span>${t('r.edited')} <b>${esc(wasRead || t('r.empty'))}</b> · <button data-undo="${k}">${t('r.undo')}</button>` : '';
      const n = (inv.locations?.[k] || []).length, loc = $(`[data-loc="${k}"]`, body);
      if (loc) { loc.hidden = !n; $('span', loc).textContent = n > 1 ? `${n}×` : t('r.show'); }
    }
    $$('[data-undo]', body).forEach(b => (b.onclick = () => {
      const k = b.dataset.undo, fd = S.FIELD[k];
      if (fd.type === 'enum') $$(`[data-enum="${k}"] button`, body).forEach(x => x.classList.toggle('on', x.dataset.v === ai[k]));
      else $(`[data-k="${k}"]`, body).value = display(fd, ai[k]);
      save();
    }));
    const notes = inv.notes || [];
    $('#checks', body).innerHTML = (W.length
      ? `<div class="callout warn"><div class="callout-head">${icon('alert')}${t('r.n_to_check', { n: W.length })}</div><ul>
          ${W.map(w => `<li><button data-goto="${w.field}"><b>${esc(S.FIELD[w.field] ? fieldLabel(S.FIELD[w.field]) : '')}</b>: ${esc(msgText(w))}</button></li>`).join('')}</ul></div>`
      : inv.status === 'error' ? ''
      : `<div class="callout good"><div class="callout-head">${icon('check')}${t('r.all_passed')}</div><p>${t('r.all_passed_sub')}</p></div>`)
      + (notes.length ? `<div class="notes">${notes.map(n => `<div>${icon('info')}<span>${esc(noteText(n))}</span></div>`).join('')}</div>` : '');
    $$('[data-goto]', body).forEach(b => (b.onclick = () => {
      const k = b.dataset.goto, el = $(`[data-k="${k}"]`, body) || $(`[data-enum="${k}"] button`, body);
      el?.scrollIntoView({ block: 'center', behavior: 'smooth' });
      el?.focus();
      setActive(k);
    }));
    $('#rb-status').innerHTML = statusChip(inv.status);
    $('#rb-name').textContent = inv.fields.partner_name || inv.filename;
    const partnerLabel = $('.field[data-f="partner_name"] .lbl', body);
    if (partnerLabel) partnerLabel.textContent = fieldText(S.FIELD.partner_name);
  }

  // ----- actions -----
  async function go(target) { await save(); location.hash = `#/review/${target}`; }
  function step(d) { const order = orderIds(), tgt = order[order.indexOf(id) + d]; if (tgt != null) go(tgt); }
  function nextToReview() {
    const order = orderIds(), i = order.indexOf(id), st = new Map(S.list.map(x => [x.id, x.status]));
    return [...order.slice(i + 1), ...order.slice(0, Math.max(0, i))].find(x => st.get(x) === 'review');
  }
  async function approve() {
    if (!inv || processing()) return;
    await save();
    if (inv.status !== 'approved') { inv = await api.set_status(id, 'approved'); toast(t('r.approved_toast'), 'good'); }
    await refresh();
    const next = nextToReview();
    if (next != null) go(next);
    else { toast(t('r.all_reviewed'), 'good'); renderBar(); updateChecks(); }
  }
  async function reprocess() {
    if (!(await confirmBox(t('r.redo_title'), t('r.redo_text'), t('r.redo_ok')))) return;
    await api.reprocess(id);
    await refresh();
    await load();
  }
  async function remove() {
    if (!(await confirmBox(t('r.del_title'), t('r.del_text', { file: inv.filename }), t('r.del_ok'), true))) return;
    const order = orderIds(), i = order.indexOf(id), next = order[i + 1] ?? order[i - 1];
    gone = true;
    await api.delete(id);
    toast(t('r.deleted'));
    await refresh();
    location.hash = next != null && S.list.some(x => x.id === next) ? `#/review/${next}` : '#/invoices';
  }
  function onKey(e) {
    if ($('#dialog').open) return;
    const k = e.key.toLowerCase();
    if (e.ctrlKey && k === 'enter') { e.preventDefault(); approve(); }
    else if (e.altKey && k === 'arrowright') { e.preventDefault(); step(1); }
    else if (e.altKey && k === 'arrowleft') { e.preventDefault(); step(-1); }
    else if (e.ctrlKey && (k === '+' || k === '=')) { e.preventDefault(); setZoom(S.zoom * 1.2); }
    else if (e.ctrlKey && k === '-') { e.preventDefault(); setZoom(S.zoom / 1.2); }
    else if (e.ctrlKey && k === '0') { e.preventDefault(); setZoom(1); }
    else if (e.ctrlKey && k === 's') { e.preventDefault(); save(); }
  }
  function onList() {
    const s = S.list.find(x => x.id === id);
    if (!s || !inv || !processing() || s.status === inv.status) return;
    if (s.status === 'queued' || s.status === 'processing') { inv.status = s.status; renderBar(); renderTab(); }
    else load();  // finished reading: show the result
  }

  document.addEventListener('keydown', onKey);
  load();
  return {
    onList,
    cleanup() { document.removeEventListener('keydown', onKey); clearTimeout(timer); if (inv && !gone && dirty()) save(); },
  };
}

// ---------- start ----------
async function boot() {
  S.schema = await api.schema();
  S.FIELD = Object.fromEntries(S.schema.fields.map(f => [f.key, f]));
  $('#company').textContent = S.schema.our_company;
  renderLang();
  renderNav();
  renderThemeBtn();
  await refresh();
  window.addEventListener('hashchange', route);
  route();
  pollLoop();
  healthLoop();
  window.__ready = true;
}
if (window.pywebview && window.pywebview.api && window.pywebview.api.schema) boot();
else window.addEventListener('pywebviewready', boot, { once: true });
