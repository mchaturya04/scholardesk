/** Study mode: a quiz or flashcards made from your documents, each backed by a line you can open. */
import {$, announce, make, plural} from './dom.js';
import {clearEvidence, openSingle} from './evidence.js';
import {createJob} from './run.js';
import {startPicker} from './scope.js';
import {getState, readyDocs, subscribe} from './state.js';

const HIDDEN_NOTE = 'Answer first. Then the line that proves it opens here.';
const START = {cards: [], picked: {}, index: 0, style: 'quiz', isFlipped: false, isDone: false, rejected: 0};
let session = START;

const card = () => session.cards[session.index];
const isAnswered = index => session.picked[index] !== undefined;
const score = () => session.cards.filter((item, index) => session.picked[index] === item.answer).length;

function update(patch) { session = {...session, ...patch}; render(); }

function showSource() { openSingle({source: card().source, status: 'supported', reason: 'This line gives the answer.'}); }

function pick(option) {
  if (isAnswered(session.index)) return;
  update({picked: {...session.picked, [session.index]: option}});
  announce(option === card().answer ? 'Correct.' : `Not quite. The answer is ${card().options[card().answer]}.`);
  $('study-next')?.focus();
}

function move(step) {
  clearEvidence(HIDDEN_NOTE);
  update({index: session.index + step, isFlipped: false});
  $('study-stage').querySelector('button:not([disabled])')?.focus();
}

function option(text, index) {
  const chosen = session.picked[session.index], isRight = index === card().answer;
  const state = chosen === undefined ? '' : isRight ? ' is-right' : index === chosen ? ' is-wrong' : ' is-other';
  return make('li', {}, make('button', {class: `option${state}`, disabled: chosen !== undefined, on: {click: () => pick(index)}},
    make('kbd', {text: 'ABCD'[index]}), make('span', {text}), chosen !== undefined && isRight ? make('em', {text: 'Correct answer'}) : null,
    chosen === index && !isRight ? make('em', {text: 'Your answer'}) : null));
}

function navigation(isReady) {
  const isLast = session.index === session.cards.length - 1;
  const next = isLast && !session.isDone ? 'Writing the next one…' : isLast ? 'See your result' : 'Next question';
  return make('div', {class: 'study-nav'},
    isReady ? make('button', {class: 'quiet', text: 'Show me where', on: {click: showSource}}) : null,
    isReady || session.style === 'cards' ? make('button', {id: 'study-next', class: 'primary', text: next.replace('question', session.style === 'cards' ? 'card' : 'question'), disabled: isLast && !session.isDone, on: {click: () => move(1)}}) : null);
}

function quizCard() {
  const chosen = session.picked[session.index];
  const verdict = chosen === undefined ? null : make('p', {class: 'study-verdict', text: chosen === card().answer ? 'Right.' : 'Not quite.'});
  return [make('h2', {class: 'study-question', text: card().question}), make('ol', {class: 'options'}, ...card().options.map(option)), verdict, navigation(chosen !== undefined)];
}

function flashCard() {
  const face = (name, text, label) => make('span', {class: `face ${name}`}, make('small', {text: label}), make('span', {text}));
  return [make('button', {class: session.isFlipped ? 'flashcard is-flipped' : 'flashcard', 'aria-label': session.isFlipped ? `Answer: ${card().options[card().answer]}. Turn back` : `Question: ${card().question}. Turn over`,
    on: {click: () => update({isFlipped: !session.isFlipped})}}, face('front', card().question, 'Question'), face('back', card().options[card().answer], 'Answer')), navigation(session.isFlipped)];
}

function result() {
  const missed = session.cards.filter((item, index) => session.picked[index] !== item.answer);
  const isQuiz = session.style === 'quiz';
  return [make('p', {class: 'score'}, make('strong', {text: isQuiz ? `${score()} of ${session.cards.length}` : plural(session.cards.length, 'card')}), isQuiz ? ' right' : ' done'),
    isQuiz && missed.length ? make('div', {class: 'missed'}, make('h3', {text: 'Go over these again'}), make('ul', {}, ...missed.map(item => make('li', {}, make('strong', {text: item.question}), make('span', {text: item.options[item.answer]}),
      make('button', {class: 'text-button', text: 'Show me where', on: {click: () => openSingle({source: item.source, status: 'supported', reason: 'This line gives the answer.'})}}))))) : null,
    make('div', {class: 'study-nav'}, make('button', {class: 'primary', text: 'Go again', on: {click: () => { clearEvidence(HIDDEN_NOTE); update({picked: {}, index: 0, isFlipped: false}); }}}))];
}

function progressDots() {
  const {cards, index} = session;
  return make('ol', {class: 'dots', 'aria-hidden': 'true'}, ...cards.map((item, at) => make('li', {class: [at === index ? 'is-now' : '', isAnswered(at) ? (session.picked[at] === item.answer ? 'is-right' : 'is-wrong') : ''].join(' ')})));
}

function render() {
  const {cards, index} = session, stage = $('study-stage');
  if (!cards.length) { stage.replaceChildren(); return; }
  const content = index >= cards.length ? result() : session.style === 'quiz' ? quizCard() : flashCard();
  stage.replaceChildren(progressDots(), ...content.filter(Boolean));
}

function onEvent(event, say) {
  if (event.type === 'card') {
    session = {...session, cards: [...session.cards, event]};
    say(`${plural(session.cards.length, 'question')} ready. Writing more…`);
    // Redraw the question only if its buttons change, so a new card never takes the focus from an answer.
    if (session.cards.length === 1 || session.index >= session.cards.length - 2) render();
    else $('study-stage').firstElementChild.replaceWith(progressDots());
    if (session.cards.length === 1) $('study-stage').scrollIntoView({behavior: 'smooth', block: 'start'});
  } else if (event.type === 'rejected') session = {...session, rejected: event.rejected};
  else if (event.type === 'done') {
    const dropped = event.rejected ? ` ${plural(event.rejected, 'draft')} thrown away because the source did not clearly back ${event.rejected === 1 ? 'it' : 'them'}.` : '';
    session = {...session, isDone: true};
    say(event.made ? `${plural(event.made, 'question')} made.${dropped}` : `No question passed the checks.${dropped} Try a longer document.`);
    render();
  }
}

export function startStudy() {
  const job = createJob({button: $('study-start'), stopButton: $('study-stop'), progress: $('study-progress')});
  startPicker($('study-docs'));
  subscribe(() => { $('study-start').disabled = !readyDocs().length; });
  $('study-form').addEventListener('submit', event => {
    event.preventDefault();
    if (job.isRunning()) return;
    const form = new FormData(event.target);
    session = {...START, style: form.get('style')};
    render();
    clearEvidence(HIDDEN_NOTE);
    job.start('/study', {document_ids: getState().selected, count: Number(form.get('count'))}, 'Writing the first question…', onEvent)
      .then(() => { if (!session.isDone && session.cards.length) update({isDone: true}); });
  });
  document.addEventListener('keydown', event => {
    const index = 'abcd'.indexOf(event.key.toLowerCase());
    if (index < 0 || event.ctrlKey || event.metaKey || event.altKey || getState().mode !== 'study' || session.style !== 'quiz') return;
    if (event.target.closest('input, textarea, dialog') || !card()?.options[index]) return;
    pick(index);
  });
  return {reset: () => { job.stop(); session = START; render(); $('study-progress').textContent = ''; }};
}
