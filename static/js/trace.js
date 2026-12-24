/** "How I found this": the steps behind an answer, and two rankings merging into one list. */
import {make, plural, seconds, svg} from './dom.js';
import {countClaims} from './answer.js';

const ROW = 27, TOP = 34, LEFT = 26, RIGHT = 314, WIDTH = 340, LABEL_LEFT = 74, LABEL_RIGHT = 266, MAX_LABEL = 23;

const shorten = name => name.length > MAX_LABEL ? `${name.slice(0, MAX_LABEL - 9)}…${name.slice(-8)}` : name;

/** Give each ranked passage a slot in its column. Only the order matters, so gaps in the ranks are closed. */
function slots(rows, key) {
  const ranked = rows.filter(row => row[key]).sort((a, b) => a[key] - b[key]);
  return new Map(ranked.map((row, index) => [row, index]));
}

function rankColumn(places, key, x) {
  return [...places].map(([row, slot]) => svg('g', {class: row.number ? 'rank used' : 'rank'},
    svg('circle', {cx: x, cy: TOP + slot * ROW, r: 10}),
    svg('text', {x, y: TOP + slot * ROW + 4, 'text-anchor': 'middle'}, String(row[key]))));
}

function link(fromX, fromSlot, toX, toSlot, used) {
  const y1 = TOP + fromSlot * ROW, y2 = TOP + toSlot * ROW, middle = (fromX + toX) / 2;
  return svg('path', {class: used ? 'link used' : 'link', d: `M${fromX} ${y1} C${middle} ${y1} ${middle} ${y2} ${toX} ${y2}`});
}

function rankingChart(rows) {
  const meaning = slots(rows, 'vector_rank'), words = slots(rows, 'keyword_rank');
  const links = rows.flatMap((row, index) => [
    ...(meaning.has(row) ? [link(LEFT + 10, meaning.get(row), LABEL_LEFT, index, row.number)] : []),
    ...(words.has(row) ? [link(RIGHT - 10, words.get(row), LABEL_RIGHT, index, row.number)] : [])]);
  const labels = rows.map((row, index) => svg('g', {class: row.number ? 'pick used' : 'pick'},
    svg('title', {}, `${row.name}${row.page ? `, page ${row.page}` : ''}, passage ${row.chunk}`),
    svg('rect', {x: LABEL_LEFT, y: TOP + index * ROW - 11, width: LABEL_RIGHT - LABEL_LEFT, height: 22, rx: 4}),
    svg('text', {x: LABEL_LEFT + 8, y: TOP + index * ROW + 4}, `${row.number ? `[${row.number}] ` : ''}${shorten(row.name)}`)));
  const heading = (x, anchor, text) => svg('text', {class: 'column', x, y: 12, 'text-anchor': anchor}, text);
  return svg('svg', {class: 'ranking', viewBox: `0 0 ${WIDTH} ${TOP + rows.length * ROW}`, role: 'img',
    'aria-label': 'Passages ranked by meaning on the left and by exact words on the right, merged in the middle. The same data is in the table below.'},
  heading(4, 'start', 'By meaning'), heading(WIDTH / 2, 'middle', 'Merged'), heading(WIDTH - 4, 'end', 'By exact words'),
  ...links, ...rankColumn(meaning, 'vector_rank', LEFT), ...rankColumn(words, 'keyword_rank', RIGHT), ...labels);
}

function rankingTable(rows) {
  const cells = row => [`${row.name}${row.page ? `, p. ${row.page}` : ''}`, row.vector_rank ?? '–', row.keyword_rank ?? '–', row.number ? `[${row.number}]` : 'No'];
  return make('details', {class: 'table-view'}, make('summary', {text: 'Show as a table'}),
    make('table', {}, make('thead', {}, make('tr', {}, ...['Passage', 'Meaning', 'Words', 'Used'].map(text => make('th', {scope: 'col', text})))),
      make('tbody', {}, ...rows.map(row => make('tr', {}, ...cells(row).map(text => make('td', {text: String(text)})))))));
}

function step(title, time, ...children) {
  return make('li', {}, make('h4', {}, title, time !== undefined && time !== null ? make('span', {class: 'step-time', text: seconds(time)}) : null), ...children);
}

const say = text => make('p', {text});

function searchStep(trace) {
  const {library, times, left_out: leftOut = []} = trace;
  return step('Searched two ways', times?.search,
    say(`Looked through ${plural(library.passages, 'passage')} in ${plural(library.documents, 'document')}. One ranking compares meaning. The other looks for the exact words. A passage near the top of both rises in the merged list.`),
    trace.broad ? say('This is a question about the documents as a whole, so every document got a place, including its opening passage.') : null,
    leftOut.length ? say(`There was no room for ${leftOut.map(doc => doc.name).join(', ')}. Tick fewer documents to cover each one.`) : null,
    trace.rows?.length ? rankingChart(trace.rows) : null, trace.rows?.length ? rankingTable(trace.rows) : null);
}

function checkStep(trace, claims) {
  const counts = countClaims(claims);
  if (!counts.total) return step('Nothing to check', undefined, say('The answer makes no claim about your documents.'));
  return step('Checked each sentence', trace.times?.checking,
    say(`${counts.supported} of ${plural(counts.total, 'sentence')} match a passage. Numbers and names must appear in the source. Then the model reads the closest passage again and judges whether it says the same thing.`),
    say('This checks the answer against your documents. It cannot tell whether the documents are right.'));
}

/** @param {object} trace @param {object[]} claims */
export function renderTrace(trace, claims) {
  if (!trace?.library) return make('p', {class: 'pane-note', text: 'This answer was saved by an earlier version, so its search steps were not recorded.'});
  return make('ol', {class: 'steps'},
    step('Read the question', undefined, say(trace.used_history ? 'It depends on what you asked before, so the search used both:' : 'Searched for:'),
      make('q', {text: trace.search_text})),
    searchStep(trace),
    trace.times?.writing === undefined ? null : step('Wrote the answer', trace.times.writing,
      say(`Llama read the ${plural(trace.chosen, 'chosen passage')} and nothing else.`)),
    trace.times?.checking === undefined ? null : checkStep(trace, claims));
}
