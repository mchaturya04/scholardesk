/** The right-hand pane: the real page with the evidence marked, or the search steps. */
import {$, make} from './dom.js';
import {api} from './api.js';
import {findDoc} from './state.js';
import {STATUS} from './answer.js';
import {renderTrace} from './trace.js';

const EMPTY = {sources: [], claims: [], trace: null, active: null, tab: 'source', note: ''};
const MAX_QUOTE = 2000;
const EDGE = 20;
let view = EMPTY;
let isZoomed = true;
let request = 0;
let opener = null;

const isDrawer = () => matchMedia('(max-width: 1180px)').matches;

function openDrawer() {
  if (!isDrawer()) return;
  opener = document.activeElement;
  $('evidence').classList.add('is-open');
  $('close-evidence').focus();
}

export function closeDrawer() {
  if (!$('evidence').classList.contains('is-open')) return;
  $('evidence').classList.remove('is-open');
  opener?.focus?.();
}

function markedText(source, quote) {
  const at = quote ? source.text.indexOf(quote) : -1;
  if (at < 0) return make('blockquote', {class: 'passage', text: source.text});
  return make('blockquote', {class: 'passage'}, source.text.slice(0, at), make('mark', {text: quote}), source.text.slice(at + quote.length));
}

function centre(frame, page, boxes) {
  if (!boxes.length) return;
  frame.scrollTop = boxes[0].top * page.offsetHeight - frame.clientHeight / 3;
  // Text is read from the left, so keep the start of every marked line in view.
  frame.scrollLeft = Math.min(...boxes.map(box => box.left)) * page.offsetWidth - EDGE;
}

function highlight(box, isExact) {
  const node = make('span', {class: isExact ? 'highlight' : 'highlight soft'});
  const percent = value => `${value * 100}%`;
  Object.assign(node.style, {left: percent(box.left), top: percent(box.top),
    width: percent(box.right - box.left), height: percent(box.bottom - box.top)});
  return node;
}

function pageControls(place, onPage, onZoom) {
  const turn = (label, text, step) => make('button', {class: 'icon-button', text, 'aria-label': label,
    disabled: place.page + step < 1 || place.page + step > place.pages, on: {click: () => onPage(place.page + step)}});
  return make('div', {class: 'page-controls'}, turn('Previous page', '←', -1), make('span', {text: `Page ${place.page} of ${place.pages}`}),
    turn('Next page', '→', 1), make('button', {class: 'text-button', text: isZoomed ? 'Fit page' : 'Zoom in', on: {click: onZoom}}));
}

/** Draw one PDF page with its marks. Falls back to the passage text if the page cannot be shown. */
async function showPage(holder, source, quote, number) {
  const ticket = ++request;
  const isEvidencePage = number === source.page;
  let place;
  try {
    const wanted = isEvidencePage ? (quote || source.text).slice(0, MAX_QUOTE) : '';
    place = await api(`/documents/${source.document_id}/locate`, {method: 'POST', body: {page: number, quote: wanted}});
  } catch {
    if (ticket === request) holder.replaceChildren(markedText(source, quote));
    return;
  }
  if (ticket !== request) return;
  const image = make('img', {alt: `Page ${number} of ${source.name}`, src: `/api/documents/${source.document_id}/pages/${number}`});
  const page = make('div', {class: isZoomed ? 'page is-zoomed' : 'page'}, image, ...place.boxes.map(box => highlight(box, Boolean(quote))));
  page.style.aspectRatio = String(1 / place.ratio);
  const frame = make('div', {class: 'page-frame', tabindex: '0', role: 'region', 'aria-label': 'Document page'}, page);
  const redraw = next => showPage(holder, source, quote, next);
  image.addEventListener('error', () => { if (ticket === request) holder.replaceChildren(markedText(source, quote)); });
  holder.replaceChildren(pageControls(place, redraw, () => { isZoomed = !isZoomed; redraw(number); }), frame);
  centre(frame, page, place.boxes);
}

function verdict(active) {
  if (!active.status) return null;
  return make('p', {class: `verdict verdict-${active.status}`}, make('strong', {text: STATUS[active.status].label}), ` ${active.reason ?? ''}`);
}

function sourceTabs() {
  if (view.sources.length < 2) return null;
  const active = view.active?.source?.number;
  return make('div', {class: 'source-tabs', role: 'group', 'aria-label': 'Passages the AI read'}, make('span', {text: 'Passages read'}),
    ...view.sources.map(source => make('button', {class: source.cited ? 'cite' : 'cite unused', text: String(source.number), 'aria-pressed': String(source.number === active),
      title: `${source.name}${source.page ? `, page ${source.page}` : ''}${source.cited ? '' : ' (read but not cited)'}`, 'aria-label': `Passage ${source.number} from ${source.name}`,
      on: {click: () => openSource(source.number)}})));
}

function renderSource() {
  const {active} = view;
  if (!active) return [make('div', {class: 'pane-empty'}, make('p', {text: view.note || 'Ask a question, then select any marked sentence. The page it came from opens here with the exact line marked.'}))];
  if (!active.source) return [verdict(active), sourceTabs()].filter(Boolean);
  const {source, quote} = active, doc = findDoc(source.document_id);
  const holder = make('div', {class: 'page-holder'}, make('p', {class: 'pane-note', text: 'Opening the page…'}));
  if (doc?.viewable && source.page) showPage(holder, source, quote, source.page);
  else { request++; holder.replaceChildren(markedText(source, quote)); }
  return [make('h3', {class: 'source-name', text: source.name}), verdict(active), sourceTabs(), holder].filter(Boolean);
}

function render() {
  const hasTrace = Boolean(view.trace);
  $('evidence-tabs').hidden = !hasTrace;
  for (const button of $('evidence-tabs').children) button.setAttribute('aria-pressed', String(button.dataset.tab === view.tab));
  $('evidence-body').replaceChildren(...(view.tab === 'steps' && hasTrace ? [renderTrace(view.trace, view.claims)] : renderSource()));
  $('evidence-body').scrollTop = 0;
}

function update(patch) { view = {...view, ...patch}; render(); }

export function clearEvidence(note = '') { view = {...EMPTY, note}; render(); closeDrawer(); }

/** Load everything one answer used, without opening the drawer. Returns the claim whose evidence is shown. */
export function setAnswerEvidence({sources = [], claims = [], trace = null}, note = '') {
  const first = claims.find(claim => claim.source && claim.status === 'supported') ?? claims.find(claim => claim.source);
  const source = first && sources.find(item => item.number === first.source);
  view = {...EMPTY, sources, claims, trace: trace?.library ? trace : null, note, active: source ? {source, quote: first.quote, status: first.status, reason: first.reason} : null};
  render();
  return source ? first : null;
}

export function openSource(number, claim = null) {
  const source = view.sources.find(item => item.number === number) ?? null;
  const isOwn = claim && claim.source === number;
  update({tab: 'source', active: {source, quote: isOwn ? claim.quote : '', status: isOwn || (claim && !source) ? claim.status : null, reason: claim?.reason}});
  openDrawer();
}

/** Show one passage that does not belong to an answer, such as a comparison cell. */
export function openSingle({source, status, reason}) {
  view = {...EMPTY, active: {source, quote: source?.quote ?? '', status, reason}};
  render();
  openDrawer();
}

export function openSteps() { update({tab: 'steps'}); openDrawer(); }

export function startEvidence() {
  for (const button of $('evidence-tabs').children) button.addEventListener('click', () => update({tab: button.dataset.tab}));
  $('close-evidence').addEventListener('click', closeDrawer);
  document.addEventListener('keydown', event => { if (event.key === 'Escape') closeDrawer(); });
  render();
}
