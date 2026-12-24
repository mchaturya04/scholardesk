/** Compare mode: one row per aspect, one column per document, every cell linked to its own source. */
import {$, announce, make, plural, toast} from './dom.js';
import {STATUS} from './answer.js';
import {openSingle} from './evidence.js';
import {createJob} from './run.js';
import {startPicker} from './scope.js';
import {findDoc, getState, subscribe} from './state.js';

const MIN = 2, MAX = 4;
let table = {aspects: [], names: [], columns: []};

function cell(item) {
  if (!item) return make('td', {class: 'is-pending'}, make('span', {class: 'sr-only', text: 'Not ready yet'}));
  if (item.status === 'absent') return make('td', {class: 'is-absent', text: 'Not stated'});
  return make('td', {}, make('button', {class: `cell claim-${item.status}`, 'aria-label': `${item.text}. ${STATUS[item.status].label}. Open source`,
    on: {click: event => {
      document.querySelectorAll('.cell.is-selected').forEach(other => other.classList.remove('is-selected'));
      event.currentTarget.classList.add('is-selected');
      openSingle(item);
    }}}, make('span', {text: item.text}), item.status === 'supported' ? null : make('i', {class: 'flag', text: STATUS[item.status].short})));
}

function render() {
  const {aspects, names, columns} = table;
  if (!aspects.length) { $('compare-result').replaceChildren(); return; }
  const head = make('tr', {}, make('td', {}), ...names.map(name => make('th', {scope: 'col', text: name})));
  const rows = aspects.map((aspect, row) => make('tr', {}, make('th', {scope: 'row', text: aspect}), ...names.map((_, column) => cell(columns[column]?.cells[row]))));
  $('compare-result').replaceChildren(make('table', {class: 'comparison'}, make('thead', {}, head), make('tbody', {}, ...rows)));
}

function onEvent(event, say) {
  if (event.type === 'aspects') {
    table = {...table, aspects: event.aspects};
    say(`Reading ${table.names[0]}…`);
  } else if (event.type === 'column') {
    table = {...table, columns: [...table.columns, event]};
    const next = table.names[table.columns.length];
    say(next ? `Reading ${next}…` : '');
  } else if (event.type === 'done') {
    const cells = table.columns.flatMap(column => column.cells), doubts = cells.filter(item => ['check', 'unsupported'].includes(item.status)).length;
    say(`Select any cell to see where it came from.${doubts ? ` ${plural(doubts, 'cell')} marked for you to check.` : ''}`);
    announce('Comparison ready.');
  }
  render();
}

export function startCompare() {
  const job = createJob({button: $('compare-start'), stopButton: $('compare-stop'), progress: $('compare-progress')});
  startPicker($('compare-docs'), {max: MAX});
  subscribe(({selected}) => { $('compare-start').disabled = selected.length < MIN || selected.length > MAX; });
  $('compare-form').addEventListener('submit', event => {
    event.preventDefault();
    const {selected} = getState();
    if (job.isRunning()) return;
    if (selected.length < MIN || selected.length > MAX) { toast(`Choose ${MIN} to ${MAX} documents.`); return; }
    table = {aspects: [], columns: [], names: selected.map(id => findDoc(id).name)};
    render();
    const aspects = $('compare-aspects').value.split(',').map(text => text.trim()).filter(Boolean).slice(0, 6);
    job.start('/compare', {document_ids: selected, aspects}, aspects.length ? 'Starting…' : 'Choosing what to compare…', onEvent);
  });
  return {reset: () => { job.stop(); table = {aspects: [], names: [], columns: []}; render(); $('compare-progress').textContent = ''; }};
}
