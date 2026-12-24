/** The library: uploads, sample documents, and deletion. */
import {$, announce, confirmAction, make, plural, toast} from './dom.js';
import {api} from './api.js';
import {getState, setState, subscribe, toggleDoc} from './state.js';

const MAX_BYTES = 10 * 1024 * 1024, MAX_DOCS = 30;
let isUploading = false;

export async function refreshLibrary() {
  const [docs, chats] = await Promise.all([api('/documents'), api('/chats')]);
  const ready = new Set(docs.filter(doc => doc.status === 'ready').map(doc => doc.id));
  setState({docs, chats, selected: getState().selected.filter(id => ready.has(id))});
}

const size = bytes => bytes < 1024 * 1024 ? `${Math.ceil(bytes / 1024)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

function details(doc) {
  if (doc.status === 'failed') return make('small', {class: 'failed', text: doc.error || 'Could not be read.'});
  if (doc.status !== 'ready') return make('small', {text: 'Reading…'});
  return make('small', {text: `${doc.pages ? plural(doc.pages, 'page') : 'Text'} · ${size(doc.size)}`});
}

function documentRow(doc, isTicked, onDelete) {
  const box = make('input', {type: 'checkbox', disabled: doc.status !== 'ready', on: {change: () => toggleDoc(doc.id)}});
  box.checked = isTicked;
  return make('li', {}, make('label', {}, box, make('span', {class: 'doc-name'}, make('strong', {text: doc.name, title: doc.name}), details(doc))),
    make('button', {class: 'icon-button', text: '×', 'aria-label': `Delete ${doc.name}`, on: {click: () => onDelete(doc)}}));
}

/** Update ticks in place, so keyboard focus is not lost when a box changes. */
function render(state, previous, onDelete) {
  if (state !== previous && state.docs === previous.docs) {
    state.docs.forEach((doc, index) => { $('document-list').children[index].querySelector('input').checked = state.selected.includes(doc.id); });
  } else $('document-list').replaceChildren(...state.docs.map(doc => documentRow(doc, state.selected.includes(doc.id), onDelete)));
  $('doc-count').textContent = `${state.docs.length} of ${MAX_DOCS}`;
  $('selection-note').textContent = !state.docs.length ? '' : state.selected.length ? `Using ${plural(state.selected.length, 'ticked document')}.` : 'Tick documents to use only those.';
}

function setUploading(value) {
  isUploading = value;
  $('file-input').disabled = value;
  document.querySelectorAll('.add-samples').forEach(button => { button.disabled = value; });
  $('upload-box').classList.toggle('is-busy', value);
}

const progress = text => { $('upload-status').textContent = text; announce(text); };

async function uploadFiles(files) {
  setUploading(true);
  const problems = [];
  for (const [index, file] of files.entries()) {
    if (file.size > MAX_BYTES) { problems.push(`${file.name} is over 10 MB.`); continue; }
    progress(`Reading ${files.length > 1 ? `${index + 1} of ${files.length}: ` : ''}${file.name}…`);
    const form = new FormData();
    form.append('file', file);
    try { await api('/documents', {method: 'POST', body: form}); await refreshLibrary(); }
    catch (error) { problems.push(`${file.name}: ${error.message}`); }
  }
  progress(problems.length ? '' : `${plural(files.length, 'document')} ready.`);
  if (problems.length) toast(problems.join(' '));
  setUploading(false);
}

async function addSamples() {
  setUploading(true);
  progress('Adding five sample documents…');
  try {
    const {added} = await api('/samples', {method: 'POST'});
    await refreshLibrary();
    progress(added ? `${plural(added, 'sample document')} ready.` : 'You already have the sample documents.');
  } catch (error) { progress(''); toast(error.message); }
  setUploading(false);
}

export function startLibrary({onDeleted}) {
  const onDelete = async doc => {
    if (!await confirmAction(`Delete ${doc.name}?`, 'Its text and quotes are removed from the library and from saved answers. The answers themselves stay until you delete those conversations.', 'Delete document')) return;
    try { await api('/documents/' + doc.id, {method: 'DELETE'}); await refreshLibrary(); await onDeleted(); toast('Document deleted.'); }
    catch (error) { toast(error.message); }
  };
  subscribe((state, previous) => render(state, previous, onDelete));
  $('file-input').addEventListener('change', async event => {
    const files = [...event.target.files];
    if (files.length && !isUploading) await uploadFiles(files).catch(error => { toast(error.message); setUploading(false); });
    event.target.value = '';
  });
  document.querySelectorAll('.add-samples').forEach(button => button.addEventListener('click', addSamples));
}
