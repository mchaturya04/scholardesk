/** Ask mode: questions, streamed answers, and marked sentences. */
import {$, announce, make, plural, seconds, toast} from './dom.js';
import {api, stream} from './api.js';
import {closeOpenBold} from './markdown.js';
import {countClaims, renderAnswer} from './answer.js';
import {clearEvidence, openSource, openSteps, setAnswerEvidence} from './evidence.js';
import {findDoc, getState, readyDocs, scopedDocs, setState, subscribe, toggleDoc} from './state.js';

const NEAR_BOTTOM = 120;
const SWEEP_MS = 130;
let chat = {id: null, title: '', messages: []};
let running = null;

export const isAnswering = () => Boolean(running);
export const currentChat = () => chat;

function trustLine(claims) {
  const counts = countClaims(claims);
  if (!counts.total) return null;
  const doubts = counts.check + counts.unsupported;
  const text = doubts ? `${counts.supported} of ${plural(counts.total, 'sentence')} match your documents. Check the ${doubts === 1 ? 'one' : doubts} marked.`
    : counts.total === 1 ? 'This sentence matches your documents.' : `All ${counts.total} sentences match your documents.`;
  const segment = claim => make('i', {class: `segment segment-${claim.status}`});
  return make('div', {class: 'trust'}, make('span', {class: 'trust-bar', 'aria-hidden': 'true'}, ...claims.filter(c => c.status !== 'absent').map(segment)), make('span', {text}));
}

function answerTools(message) {
  const times = message.trace?.times;
  const total = times ? (times.search ?? 0) + (times.writing ?? 0) + (times.checking ?? 0) : 0;
  const show = action => () => { setAnswerEvidence(message); action(); };
  const first = message.sources?.find(source => source.cited) ?? message.sources?.[0];
  return make('div', {class: 'answer-tools'},
    message.trace?.library ? make('button', {class: 'text-button', text: 'How I found this', on: {click: show(openSteps)}}) : null,
    first ? make('button', {class: 'text-button', text: `See ${plural(message.sources.length, 'passage')}`, on: {click: show(() => openSource(first.number))}}) : null,
    make('button', {class: 'text-button', text: 'Copy', on: {click: async () => {
      try { await navigator.clipboard.writeText(message.content); toast('Answer copied.'); } catch { toast('Copying is blocked in this browser.'); }
    }}}),
    total ? make('span', {class: 'time', text: seconds(total)}) : null);
}

function selectClaim(node, index) {
  document.querySelectorAll('.claim.is-selected').forEach(other => other.classList.remove('is-selected'));
  if (index >= 0) node.querySelector(`[data-claim="${index}"]`)?.classList.add('is-selected');
}

/** Show the newest answer's evidence and mark the sentence it belongs to. */
function showEvidence(message) {
  const claim = setAnswerEvidence(message);
  selectClaim($('messages').lastElementChild, claim ? message.claims.indexOf(claim) : -1);
}

function answerNode(message) {
  const article = make('article', {class: 'message assistant'}, make('h2', {class: 'margin-label', text: 'Answer'}));
  if (message.stage) article.append(make('p', {class: 'stage'}, make('span', {class: 'pen', 'aria-hidden': 'true'}), message.stage));
  if (message.content) {
    article.append(renderAnswer(message.isStreaming ? closeOpenBold(message.content) : message.content, {
      claims: message.claims ?? [], sources: message.sources ?? [],
      onOpen: ({claim, number}) => {
        setAnswerEvidence(message);
        openSource(number, claim);
        selectClaim(article, claim ? message.claims.indexOf(claim) : -1);
      }}));
  }
  if (message.error) article.append(make('p', {class: 'failed', role: 'alert', text: message.error}));
  if (!message.isStreaming && !message.error && !message.isStopped) article.append(...[trustLine(message.claims ?? []), answerTools(message)].filter(Boolean));
  if (message.isStopped) article.append(make('p', {class: 'pane-note', text: 'Stopped. This answer was not saved or checked.'}));
  return article;
}

const messageNode = message => message.role === 'user'
  ? make('article', {class: 'message user'}, make('h2', {class: 'margin-label', text: 'You asked'}), make('p', {text: message.content}))
  : answerNode(message);

function renderMessages() {
  $('welcome').hidden = chat.messages.length > 0;
  $('chat-heading').hidden = !chat.messages.length;
  $('export').hidden = !chat.messages.length;
  $('messages').replaceChildren(...chat.messages.map(messageNode));
}

function followBottom(action) {
  const box = $('conversation');
  const isNear = box.scrollHeight - box.scrollTop - box.clientHeight < NEAR_BOTTOM;
  action();
  if (isNear) box.scrollTop = box.scrollHeight;
}

/** Replace only the last message, so earlier answers keep their selection. */
function updateLast(patch) {
  const last = {...chat.messages.at(-1), ...patch};
  chat = {...chat, messages: [...chat.messages.slice(0, -1), last]};
  followBottom(() => $('messages').lastElementChild.replaceWith(messageNode(last)));
}

const queueText = place => place > 1 ? `${plural(place - 1, 'person')} ahead of you in line…`.replace('persons', 'people') : 'The AI is finishing another answer. You are next…';

function handleEvents() {
  let text = '', frame = 0;
  const draw = () => { frame = 0; if (running) updateLast({content: text, stage: ''}); };
  const handlers = {
    queued: event => updateLast({stage: queueText(event.place)}),
    sources: event => updateLast({stage: event.sources.length ? `Reading ${plural(event.sources.length, 'passage')} from ${plural(new Set(event.sources.map(s => s.document_id)).size, 'document')}…` : 'Looking…'}),
    token: event => { text += event.text; frame ||= requestAnimationFrame(draw); },
    checking: () => { cancelAnimationFrame(frame); updateLast({content: text, stage: 'Checking each sentence against your documents…'}); },
    done: event => { cancelAnimationFrame(frame); finishAnswer(event); },
  };
  return event => handlers[event.type]?.(event);
}

function finishAnswer(event) {
  updateLast({content: event.answer, sources: event.sources, claims: event.claims, trace: event.trace, stage: '', isStreaming: false});
  chat = {...chat, id: event.chat_id};
  $('messages').lastElementChild.querySelectorAll('.claim').forEach((node, index) => {
    node.classList.add('is-new');
    node.style.animationDelay = `${index * SWEEP_MS}ms`;
  });
  showEvidence(chat.messages.at(-1));
  const counts = countClaims(event.claims);
  announce(`Answer ready. ${counts.supported} of ${counts.total} sentences match your documents.`);
}

function setRunning(controller) {
  running = controller;
  $('send').hidden = Boolean(controller);
  $('stop').hidden = !controller;
  window.dispatchEvent(new CustomEvent('ai-activity', {detail: {isBusy: Boolean(controller)}}));
}

async function ask(question) {
  const controller = new AbortController();
  setRunning(controller);
  chat = {...chat, messages: [...chat.messages, {role: 'user', content: question}, {role: 'assistant', content: '', isStreaming: true, stage: 'Searching your documents…'}]};
  renderMessages();
  $('question').value = '';
  $('conversation').scrollTop = $('conversation').scrollHeight;
  clearEvidence('The sources for this answer will open here.');
  announce('Searching your documents.');
  try {
    await stream('/ask/stream', {question, chat_id: chat.id, document_ids: getState().selected}, handleEvents(), controller.signal);
    setState({chats: await api('/chats')});
  } catch (error) {
    if (running !== controller) return;
    const isStopped = error.name === 'AbortError';
    if (chat.messages.at(-1)?.isStreaming) updateLast({stage: '', isStreaming: false, isStopped, error: isStopped ? '' : error.message});
    if (!$('question').value) $('question').value = question;
  } finally {
    if (running === controller) {
      setRunning(null);
      $('question').focus({preventScroll: true});
    }
  }
}

/** Forget everything on sign-out, even mid-answer, so the next person on this computer sees none of it. */
export function resetChat() {
  const active = running;
  if (active) setRunning(null);
  active?.abort();
  $('question').value = '';
  newChat();
}

export function newChat() {
  if (running) { toast('Stop the current answer first.'); return; }
  chat = {id: null, title: '', messages: []};
  setState({selected: []});
  renderMessages();
  clearEvidence();
  renderChats();
}

/** Bring back the newest answer's evidence, for a reopened conversation or on return from another mode. */
export function showLatestEvidence() {
  const last = chat.messages.at(-1);
  if (last?.role === 'assistant' && last.sources && !last.isStreaming) showEvidence(last);
  else clearEvidence(running ? 'The sources for this answer will open here.' : '');
}

async function openChat(item) {
  if (running) { toast('Stop the current answer first.'); return; }
  const messages = await api('/chats/' + item.id);
  chat = {id: item.id, title: item.title, messages};
  renderMessages();
  showLatestEvidence();
  $('conversation').scrollTop = $('conversation').scrollHeight;
  renderChats();
}

/** Reload after a document was deleted, because its excerpts are removed from saved answers too. */
export async function reloadChat() { if (chat.id && !running) await openChat(chat); }

let onOpenChat = () => {}, onDeleteChat = () => {};
function renderChats() {
  const {chats} = getState();
  $('chat-list').replaceChildren(...chats.map(item => make('li', {class: item.id === chat.id ? 'is-active' : ''},
    make('button', {class: 'chat-open', text: item.title, title: item.title, on: {click: () => openChat(item).then(onOpenChat).catch(error => toast(error.message))}}),
    make('button', {class: 'icon-button', text: '×', 'aria-label': `Delete conversation ${item.title}`, on: {click: () => onDeleteChat(item)}}))));
  if (!chats.length) $('chat-list').append(make('li', {class: 'pane-note', text: 'Questions you ask are kept here.'}));
}

function renderScope() {
  const {selected} = getState(), docs = readyDocs();
  const chips = selected.map(findDoc).filter(Boolean).map(doc => make('button', {class: 'chip is-small', 'aria-label': `Stop searching only ${doc.name}`, on: {click: () => toggleDoc(doc.id)}}, doc.name, ' ×'));
  $('scope').replaceChildren(...(chips.length ? [make('span', {text: 'Searching only'}), ...chips]
    : [make('span', {text: docs.length ? `Searching ${docs.length === 1 ? 'your document' : `all ${docs.length} documents`}` : 'Add a document to start'})]));
}

function renderSuggestions() {
  const docs = scopedDocs();
  $('starter').hidden = docs.length > 0;
  $('suggestions').hidden = !docs.length;
  const questions = docs.length > 1
    ? ['What is each of these documents about?', `What are the most important points in ${docs[0].name}?`, 'Which dates, deadlines, and amounts should I know?']
    : docs.map(doc => `What are the most important points in ${doc.name}?`).concat('Which dates, deadlines, and amounts should I know?');
  $('suggestions').replaceChildren(...questions.map(question => make('li', {}, make('button', {text: question, on: {click: () => { $('question').value = question; $('ask-form').requestSubmit(); }}}))));
}

export function exportChat() {
  const blocks = chat.messages.map(message => message.role === 'user' ? `## ${message.content}` : [message.content,
    ...(message.sources ?? []).filter(source => source.cited).map(source => `> [${source.number}] ${source.name}${source.page ? `, page ${source.page}` : ''}\n> ${source.text.replaceAll('\n', '\n> ')}`)].join('\n\n'));
  const url = URL.createObjectURL(new Blob([`# ${chat.title || chat.messages[0].content}\n\n${blocks.join('\n\n')}\n`], {type: 'text/markdown;charset=utf-8'}));
  make('a', {href: url, download: 'ScholarDesk-conversation.md'}).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function startChat({onOpen, onDelete}) {
  onOpenChat = onOpen;
  onDeleteChat = onDelete;
  subscribe((state, previous) => {
    if (state === previous || state.chats !== previous.chats) renderChats();
    renderScope();
    renderSuggestions();
  });
  $('ask-form').addEventListener('submit', event => {
    event.preventDefault();
    const question = $('question').value.trim();
    if (!question || running) return;
    if (!readyDocs().length) { toast('Add a document to your library first.'); return; }
    ask(question);
  });
  $('stop').addEventListener('click', () => running?.abort());
  $('question').addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); $('ask-form').requestSubmit(); }
  });
  $('export').addEventListener('click', exportChat);
}
