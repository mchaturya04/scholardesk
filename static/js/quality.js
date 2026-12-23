/** Quality mode: how often the app is right, measured on questions it was not tuned on. */
import {$, make, seconds} from './dom.js';
import {api} from './api.js';

const KINDS = {exact: 'Exact names and codes', fact: 'Single facts', 'follow-up': 'Follow-up questions', paraphrase: 'Reworded questions',
  several: 'Questions across documents', broad: 'Summaries of several files', missing: 'Answer not in the files'};
const ERRORS = {number: 'Wrong number', name: 'Wrong name', invented: 'Invented fact', opposite: 'Says the opposite', swapped: 'Facts mixed up'};
const percent = value => `${Math.round(value * 100)}%`;
const outOf = (value, total) => `${Math.round(value * total)} of ${total}`;

function bar(name, value, label, kind) {
  const fill = make('span', {class: `bar-fill bar-${kind}`});
  fill.style.width = percent(value);
  return make('div', {class: 'bar-row', title: `${name}: ${label}`}, make('span', {class: 'bar-name', text: name}), make('span', {class: 'bar-track'}, fill), make('span', {class: 'bar-value', text: label}));
}

function pair(title, before, after, format) {
  return make('div', {class: 'pair'}, make('h3', {text: title}), bar('First version', before, format(before), 'before'), bar('This version', after, format(after), 'after'));
}

/** "35", or "35 to 37" when the runs differ. */
function spread(runs) {
  const low = Math.min(...runs), high = Math.max(...runs);
  return low === high ? `${low} every time` : `${low} to ${high}`;
}

function headline(report) {
  const before = report.systems.original.answers, after = report.systems.current.answers;
  const repeated = after.runs && before.runs ? ` We ran the test ${after.runs.length} times and show the middle result. This version got ${spread(after.runs)}, and the first version got ${spread(before.runs)}.` : '';
  return make('header', {class: 'score-head'}, make('p', {class: 'big-number'}, make('strong', {text: String(Math.round(after.correct * after.questions))}), ` of ${after.questions}`),
    make('p', {class: 'score-text', text: `test questions answered correctly. The first version got ${Math.round(before.correct * before.questions)}.${repeated} Neither version was adjusted using these questions.`}));
}

function errorGrid(errors, statements) {
  const groups = Object.entries(errors.by_error).map(([kind, caught]) => {
    const total = errors.error_counts[kind], found = Math.round(caught * total);
    return make('div', {class: 'error-row'}, make('span', {text: ERRORS[kind] ?? kind}),
      make('span', {class: 'squares', 'aria-hidden': 'true'}, ...Array.from({length: total}, (_, index) => make('i', {class: index < found ? 'is-caught' : ''}))), make('span', {class: 'bar-value', text: `${found} of ${total}`}));
  });
  return make('section', {class: 'error-grid'}, make('h2', {text: 'Does the sentence check catch mistakes?'}),
    make('p', {text: `This test has ${statements} statements about the documents, and ${errors.errors} of them contain a mistake. The check caught ${outOf(errors.caught, errors.errors)}. It also doubted ${outOf(errors.false_alarms, statements - errors.errors)} true statements. An empty square is a mistake it missed.`}), ...groups);
}

function kindTable(before, after) {
  const rows = Object.keys(KINDS).filter(kind => after.by_kind[kind] !== undefined).map(kind => make('tr', {}, make('th', {scope: 'row', text: KINDS[kind]}), make('td', {text: percent(before.by_kind[kind])}), make('td', {text: percent(after.by_kind[kind])})));
  return make('section', {}, make('h2', {text: 'By kind of question'}), make('table', {class: 'plain-table'}, make('thead', {}, make('tr', {}, ...['Kind', 'First version', 'This version'].map(text => make('th', {scope: 'col', text})))), make('tbody', {}, ...rows)));
}

function method(report) {
  const {library, chat_model: model, embedding_model: embedding} = report;
  return make('section', {class: 'method'}, make('h2', {text: 'How this was measured'}),
    make('p', {text: `Both versions answered the same questions about ${library.documents} documents (${library.passages} passages) with ${model} and ${embedding}. Computer: ${report.computer}. Date: ${report.date}. An answer counts as correct when it holds every expected fact. A question whose answer is not in the files counts as correct when the app says so.`}),
    make('p', {text: 'The test is small and uses documents written for this project. Other documents may give other results. Speed depends on the computer.'}));
}

function render(report) {
  const before = report.systems.original, after = report.systems.current;
  const speed = value => seconds(value * 1000), longest = Math.max(before.answers.first_word_seconds, after.answers.first_word_seconds);
  $('quality-body').replaceChildren(headline(report),
    make('h2', {class: 'sr-only', text: 'Both versions side by side'}),
    make('section', {class: 'pairs'}, pair('Correct answers', before.answers.correct, after.answers.correct, percent), pair('Right passage found', before.search.evidence_found, after.search.evidence_found, percent),
      pair('Answers with a citation', before.answers.with_citation, after.answers.with_citation, percent),
      make('div', {class: 'pair'}, make('h3', {text: 'Wait for the first word'}), bar('First version', before.answers.first_word_seconds / longest, speed(before.answers.first_word_seconds), 'before'), bar('This version', after.answers.first_word_seconds / longest, speed(after.answers.first_word_seconds), 'after'))),
    errorGrid(report.errors, report.errors.statements), kindTable(before.answers, after.answers), method(report));
}

let isLoaded = false;
export async function openQuality() {
  if (isLoaded) return;
  try { render(await api('/quality')); isLoaded = true; }
  catch (error) { $('quality-body').replaceChildren(make('p', {class: 'pane-note', text: error.message})); }
}
