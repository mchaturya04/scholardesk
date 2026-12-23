'use strict';
const $ = id => document.getElementById(id);
let mode = 'login', user = null, docs = [], chats = [], messages = [], chatId = null, busy = false;
const selection = new Set();
let toastTimer;
function toast(text) { $('toast').textContent = text; $('toast').hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').hidden = true, 6500); }
async function api(path, options = {}) {
  const headers = {'X-ScholarDesk': '1', 'ngrok-skip-browser-warning': 'ScholarDesk', ...(options.headers || {})};
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  let response;
  try { response = await fetch('/api' + path, {...options, headers, credentials: 'same-origin'}); }
  catch { throw new Error('Connection lost. Check that the host computer and tunnel are running.'); }
  let data;
  try { data = await response.json(); } catch { throw new Error('The host did not return a response. It may still be processing; refresh your library before retrying.'); }
  if (!response.ok) {
    if (response.status === 401 && user && path !== '/login') { showAuth(); }
    const detail = Array.isArray(data.detail) ? 'Check your input. Username: 3–32 letters, numbers, underscores. Password: 10–128 characters.' : data.detail;
    throw new Error(detail || 'Something went wrong. Please try again.');
  }
  return data;
}
function setBusy(value) {
  busy = value;
  document.querySelectorAll('#workspace button, #workspace input, #workspace textarea').forEach(el => { el.disabled = value; });
  if (!value) renderDocs();
}
function authMode(value) {
  mode = value;
  $('login-tab').classList.toggle('active', mode === 'login');
  $('register-tab').classList.toggle('active', mode === 'register');
  $('auth-title').textContent = mode === 'login' ? 'Welcome back.' : 'Make room for ideas.';
  $('auth-description').textContent = mode === 'login' ? 'Pick up where your curiosity left off.' : 'Create your own private document workspace.';
  $('auth-submit').textContent = mode === 'login' ? 'Sign in ↗' : 'Create account ↗';
  $('password').autocomplete = mode === 'login' ? 'current-password' : 'new-password';
  $('auth-error').textContent = '';
}
function showAuth() {
  user = null; docs = []; chats = []; messages = []; chatId = null; selection.clear();
  $('workspace').hidden = true; $('auth').hidden = false;
  $('messages').replaceChildren(); $('sources').replaceChildren();
  $('document-list').replaceChildren(); $('chat-list').replaceChildren();
  $('toast').hidden = true; $('upload-status').textContent = '';
  $('question').value = ''; $('password').value = '';
}
async function enterWorkspace() {
  user = await api('/me');
  $('account-name').textContent = user.username;
  $('avatar').textContent = user.username.slice(0, 2);
  $('model-name').textContent = user.chat_model;
  $('workspace').hidden = false; $('auth').hidden = true;
  resetChat();
  await refresh();
  await checkStatus();
}
async function refresh() {
  [docs, chats] = await Promise.all([api('/documents'), api('/chats')]);
  for (const id of selection) if (!docs.some(d => d.id === id && d.status === 'ready')) selection.delete(id);
  renderDocs(); renderChats();
}
function make(tag, className, text) {
  const node = document.createElement(tag); if (className) node.className = className;
  if (text !== undefined) node.textContent = text; return node;
}
function scope() { $('scope').textContent = selection.size ? `Searching ${selection.size} selected document${selection.size > 1 ? 's' : ''}` : 'Searching your library'; }
function renderDocs() {
  $('document-list').replaceChildren(); $('doc-count').textContent = `${docs.length}/30`;
  for (const doc of docs) {
    const row = make('div', 'doc'); const check = document.createElement('input');
    check.type = 'checkbox'; check.checked = selection.has(doc.id); check.disabled = busy || doc.status !== 'ready';
    check.setAttribute('aria-label', 'Search ' + doc.name);
    check.addEventListener('change', () => { check.checked ? selection.add(doc.id) : selection.delete(doc.id); scope(); });
    const info = make('div', 'doc-info'); info.append(make('strong', '', doc.name)); info.title = doc.name;
    info.append(make('small', doc.status === 'failed' ? 'error' : '', doc.status === 'ready' ? `${doc.chunks} passages · ${Math.ceil(doc.size / 1024)} KB` : doc.status));
    if (doc.error) { info.title = doc.error; info.append(make('small', 'error', doc.error)); }
    const remove = make('button', 'icon-button', '×'); remove.type = 'button'; remove.disabled = busy;
    remove.setAttribute('aria-label', 'Delete ' + doc.name);
    remove.addEventListener('click', async () => {
      if (!confirm(`Delete “${doc.name}” from your library? Source excerpts will be removed; past generated answers remain until you delete their chats.`)) return;
      setBusy(true);
      try { await api('/documents/' + doc.id, {method: 'DELETE'}); selection.delete(doc.id); await refresh(); if (chatId) { messages = await api('/chats/' + chatId); renderMessages(); } else renderSources([]); toast('Document deleted.'); }
      catch (error) { toast(error.message); } finally { setBusy(false); }
    });
    row.append(check, info, remove); $('document-list').append(row);
  }
  scope();
}
function renderChats() {
  $('chat-list').replaceChildren();
  if (!chats.length) $('chat-list').append(make('p', 'small', 'Your conversations will appear here.'));
  for (const chat of chats) {
    const row = make('div', 'chat-row' + (chat.id === chatId ? ' active' : ''));
    const open = make('button', '', '◌  ' + chat.title); open.type = 'button'; open.title = chat.title; open.disabled = busy;
    open.addEventListener('click', async () => {
      setBusy(true);
      try { const loaded = await api('/chats/' + chat.id); chatId = chat.id; messages = loaded; $('chat-title').textContent = chat.title; renderMessages(); renderChats(); }
      catch (error) { toast(error.message); } finally { setBusy(false); }
    });
    const remove = make('button', 'icon-button', '×'); remove.type = 'button'; remove.disabled = busy; remove.setAttribute('aria-label', 'Delete conversation ' + chat.title);
    remove.addEventListener('click', async () => {
      if (!confirm('Permanently delete this conversation?')) return;
      setBusy(true);
      try { await api('/chats/' + chat.id, {method: 'DELETE'}); if (chat.id === chatId) resetChat(); await refresh(); }
      catch (error) { toast(error.message); } finally { setBusy(false); }
    });
    row.append(open, remove); $('chat-list').append(row);
  }
}
function renderSources(sources) {
  $('sources').replaceChildren();
  if (!sources.length) {
    const empty = make('div', 'sources-empty'); empty.append(make('span', '', '▤'), make('h3', '', 'A clear path to the source.'), make('p', '', 'Relevant passages will appear here after a question. Check the original excerpts before relying on an answer.'));
    $('sources').append(empty); return;
  }
  for (const source of sources) {
    const card = make('details', 'source'); card.id = 'source-' + source.number;
    const summary = make('summary'); summary.append(make('strong', '', `[${source.number}] ${source.name}`), make('small', '', `${source.page ? 'Page ' + source.page + ' · ' : ''}Passage ${source.chunk} · ${source.cited ? 'Cited in answer' : 'Retrieved context'}`));
    card.append(summary, make('blockquote', '', source.text)); $('sources').append(card);
  }
}
function showCitation(sources, number) {
  renderSources(sources);
  const card = $('source-' + number);
  if (card) { card.open = true; card.classList.add('flash'); card.scrollIntoView({block: 'nearest', behavior: 'smooth'}); }
}
function renderMessages() {
  $('welcome').hidden = messages.length > 0;
  $('messages').replaceChildren();
  for (const message of messages) {
    const article = make('article', 'message ' + message.role);
    article.append(make('div', 'message-label', message.role === 'user' ? 'You' : '✳ ScholarDesk'));
    const body = make('div', 'message-text');
    const sources = message.sources || [];
    const parts = message.content.split(/(\[\d+\])/g);
    for (const part of parts) {
      const number = /^\[(\d+)\]$/.exec(part);
      if (message.role === 'assistant' && number && sources.some(s => s.number === Number(number[1]))) {
        const cite = make('button', 'citation', part); cite.type = 'button'; cite.setAttribute('aria-label', 'Inspect source ' + number[1]);
        cite.addEventListener('click', () => showCitation(sources, Number(number[1]))); body.append(cite);
      } else body.append(document.createTextNode(part));
    }
    article.append(body);
    if (sources.length) {
      const button = make('button', 'source-trigger', `▤ View ${sources.length} source excerpts`); button.type = 'button';
      button.addEventListener('click', () => { renderSources(sources); $('sources').scrollIntoView({block: 'nearest', behavior: 'smooth'}); }); article.append(button);
    }
    $('messages').append(article);
  }
  const last = [...messages].reverse().find(m => m.role === 'assistant'); renderSources(last?.sources || []);
  $('conversation').scrollTop = $('conversation').scrollHeight;
}
function resetChat() { chatId = null; messages = []; $('chat-title').textContent = 'Document workspace'; renderMessages(); renderChats(); }
async function checkStatus() {
  if (!user || busy) return;
  try {
    const status = await api('/status');
    $('model-banner').classList.toggle('warning', !status.ready || status.busy);
    $('model-banner').textContent = !status.ready ? status.message + (status.missing.length ? ' Ask the host to finish setup.' : '') : status.busy ? 'The host AI is helping another user. Please wait a moment before sending.' : '● Local AI is ready · Your questions search only your private library';
  } catch (error) { $('model-banner').textContent = error.message; $('model-banner').classList.add('warning'); }
}
$('login-tab').addEventListener('click', () => authMode('login'));
$('register-tab').addEventListener('click', () => authMode('register'));
$('auth-form').addEventListener('submit', async event => {
  event.preventDefault(); $('auth-submit').disabled = true; $('login-tab').disabled = true; $('register-tab').disabled = true; $('auth-error').textContent = '';
  try { await api('/' + mode, {method: 'POST', body: JSON.stringify({username: $('username').value.trim(), password: $('password').value})}); $('password').value = ''; await enterWorkspace(); }
  catch (error) { $('auth-error').textContent = error.message; }
  finally { $('auth-submit').disabled = false; $('login-tab').disabled = false; $('register-tab').disabled = false; }
});
$('logout').addEventListener('click', async () => { try { await api('/logout', {method: 'POST'}); showAuth(); } catch (error) { toast(error.message); } });
$('new-chat').addEventListener('click', () => { if (!busy) { resetChat(); $('question').focus(); } });
$('file-input').addEventListener('change', async event => {
  const files = [...event.target.files]; if (!files.length || busy) return;
  setBusy(true);
  try {
    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      if (file.size > 10 * 1024 * 1024) { toast(file.name + ' is over the 10 MB limit.'); continue; }
      $('upload-status').textContent = `Indexing ${i + 1}/${files.length}: ${file.name}. This may take a minute…`;
      const form = new FormData(); form.append('file', file);
      try { await api('/documents', {method: 'POST', body: form}); }
      catch (error) { toast(`${file.name}: ${error.message}`); }
      await refresh();
    }
    $('upload-status').textContent = 'Upload processing finished. Check the library status below.';
  } catch (error) { toast(error.message); }
  finally { event.target.value = ''; setBusy(false); await checkStatus(); }
});
$('ask-form').addEventListener('submit', async event => {
  event.preventDefault(); if (busy) return;
  const question = $('question').value.trim(); if (!question) return;
  if (!docs.some(d => d.status === 'ready')) { toast('Add a document to your library first.'); $('file-input').focus(); return; }
  setBusy(true); $('working').hidden = false;
  try {
    const result = await api('/ask', {method: 'POST', body: JSON.stringify({question, chat_id: chatId, document_ids: [...selection]})});
    chatId = result.chat_id; $('question').value = ''; messages = await api('/chats/' + chatId);
    renderMessages(); await refresh(); $('chat-title').textContent = chats.find(c => c.id === chatId)?.title || 'Conversation';
  } catch (error) { toast(error.message); }
  finally { $('working').hidden = true; setBusy(false); $('question').focus(); }
});
$('question').addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); $('ask-form').requestSubmit(); } });
document.querySelectorAll('[data-question]').forEach(button => button.addEventListener('click', () => { $('question').value = button.dataset.question; $('question').focus(); }));
$('export').addEventListener('click', () => {
  if (!messages.length) { toast('Start a conversation before exporting.'); return; }
  const text = messages.map(m => `${m.role === 'user' ? 'YOU' : 'SCHOLARDESK'}\n${m.content}\n` + (m.sources || []).map(s => `[${s.number}] ${s.name}${s.page ? ', page ' + s.page : ''}, passage ${s.chunk}\n${s.text}`).join('\n\n')).join('\n\n---\n\n');
  const url = URL.createObjectURL(new Blob([text], {type: 'text/plain;charset=utf-8'})); const link = document.createElement('a'); link.href = url; link.download = 'ScholarDesk-conversation.txt'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});
(async () => { try { const health = await api('/health'); $('register-tab').hidden = !health.registration_open; } catch {} try { await enterWorkspace(); } catch { showAuth(); } })();
setInterval(checkStatus, 30000);
