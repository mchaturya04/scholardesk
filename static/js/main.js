/** Start the app: signing in, switching modes, and the status light. */
import {$, confirmAction, toast} from './dom.js';
import {api} from './api.js';
import {newChat, currentChat, reloadChat, resetChat, showLatestEvidence, startChat} from './chat.js';
import {startCompare} from './compare.js';
import {clearEvidence, startEvidence} from './evidence.js';
import {refreshLibrary, startLibrary} from './library.js';
import {openQuality} from './quality.js';
import {getState, resetState, setState} from './state.js';
import {startStudy} from './study.js';

const MODES = ['ask', 'compare', 'study', 'quality'];
const EMPTY_NOTES = {compare: 'Select a cell to see the line it came from.', study: 'Answer first. Then the line that proves it opens here.'};
const STATUS_MS = 30000;
let authMode = 'login';
let shownMode = '';
let tools = [];

const closeSidebar = () => { $('sidebar').classList.remove('is-open'); $('open-sidebar').setAttribute('aria-expanded', 'false'); };

function showMode() {
  const wanted = location.hash.slice(1), mode = MODES.includes(wanted) ? wanted : 'ask';
  if (mode !== shownMode) {
    if (mode === 'ask') showLatestEvidence();
    else clearEvidence(EMPTY_NOTES[mode]);
  }
  shownMode = mode;
  setState({mode});
  $('workspace').dataset.mode = mode;
  for (const name of MODES) $(`view-${name}`).hidden = name !== mode;
  document.querySelectorAll('.modes a').forEach(link => {
    if (link.hash === `#${mode}`) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  if (mode === 'quality') openQuality();
}

function showAuth() {
  tools.forEach(tool => tool.reset());
  resetState();
  resetChat();
  closeSidebar();
  $('workspace').hidden = true;
  $('auth').hidden = false;
  $('password').value = '';
  $('upload-status').textContent = '';
}

function setAuthMode(mode) {
  authMode = mode;
  const isNew = mode === 'register';
  $('login-tab').setAttribute('aria-pressed', String(!isNew));
  $('register-tab').setAttribute('aria-pressed', String(isNew));
  $('auth-title').textContent = isNew ? 'Create your account' : 'Welcome back';
  $('auth-submit').textContent = isNew ? 'Create account' : 'Sign in';
  $('password').autocomplete = isNew ? 'new-password' : 'current-password';
  $('password-hint').classList.toggle('is-quiet', !isNew);
  $('auth-error').textContent = '';
}

/** Show our own work at once. The server is asked only when it ends, because by then someone else may be waiting. */
function onActivity({detail}) {
  if (!detail.isBusy) { checkStatus(); return; }
  $('model-status').dataset.state = 'busy';
  $('model-status').textContent = 'AI is working';
}

async function checkStatus() {
  if (!getState().user) return;
  const light = $('model-status');
  try {
    const status = await api('/status');
    light.dataset.state = !status.ready ? 'off' : status.busy ? 'busy' : 'ready';
    light.textContent = !status.ready ? 'AI is offline' : status.busy ? 'AI is working' : 'AI is ready';
    light.title = status.ready ? `${status.chat_model} runs on the host computer.` : status.message;
  } catch (error) { light.dataset.state = 'off'; light.textContent = 'No connection'; light.title = error.message; }
}

async function enter() {
  const user = await api('/me');
  setState({user});
  $('account-name').textContent = user.username;
  await refreshLibrary();
  $('auth').hidden = true;
  $('workspace').hidden = false;
  newChat();
  shownMode = '';
  showMode();
  checkStatus();
}

async function submitAuth(event) {
  event.preventDefault();
  $('auth-submit').disabled = true;
  $('auth-error').textContent = '';
  try {
    await api('/' + authMode, {method: 'POST', body: {username: $('username').value.trim(), password: $('password').value}});
    $('password').value = '';
    await enter();
  } catch (error) { $('auth-error').textContent = error.message; }
  finally { $('auth-submit').disabled = false; }
}

async function deleteChat(chat) {
  if (!await confirmAction('Delete this conversation?', `“${chat.title}” and its answers will be gone for good.`, 'Delete conversation')) return;
  try {
    await api('/chats/' + chat.id, {method: 'DELETE'});
    if (currentChat().id === chat.id) newChat();
    setState({chats: await api('/chats')});
  } catch (error) { toast(error.message); }
}

function goToAsk() { location.hash = '#ask'; closeSidebar(); }

function wire() {
  startEvidence();
  startLibrary({onDeleted: reloadChat});
  startChat({onOpen: goToAsk, onDelete: deleteChat});
  tools = [startCompare(), startStudy()];
  $('login-tab').addEventListener('click', () => setAuthMode('login'));
  $('register-tab').addEventListener('click', () => setAuthMode('register'));
  $('auth-form').addEventListener('submit', submitAuth);
  $('logout').addEventListener('click', () => api('/logout', {method: 'POST'}).then(showAuth).catch(error => toast(error.message)));
  $('new-chat').addEventListener('click', () => { newChat(); goToAsk(); $('question').focus(); });
  $('open-sidebar').addEventListener('click', () => { $('sidebar').classList.add('is-open'); $('open-sidebar').setAttribute('aria-expanded', 'true'); $('close-sidebar').focus(); });
  $('close-sidebar').addEventListener('click', () => { closeSidebar(); $('open-sidebar').focus(); });
  document.addEventListener('keydown', event => { if (event.key === 'Escape') closeSidebar(); });
  window.addEventListener('hashchange', showMode);
  window.addEventListener('signed-out', () => { if (getState().user) { showAuth(); toast('You were signed out. Please sign in again.'); } });
  window.addEventListener('ai-activity', onActivity);
  setInterval(checkStatus, STATUS_MS);
}

async function boot() {
  wire();
  setAuthMode('login');
  api('/health').then(health => { $('register-tab').hidden = !health.registration_open; }).catch(() => {});
  try { await enter(); } catch { showAuth(); }
}

boot();
