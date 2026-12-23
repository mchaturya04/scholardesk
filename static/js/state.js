/** Shared app state. Each change replaces the state object and tells every subscriber. */
const EMPTY = Object.freeze({user: null, docs: [], chats: [], selected: [], mode: 'ask'});
let state = EMPTY;
const listeners = new Set();

export const getState = () => state;

export function setState(patch) {
  const previous = state;
  state = Object.freeze({...state, ...patch});
  for (const listener of listeners) listener(state, previous);
}

export const resetState = () => setState(EMPTY);

/** Call the listener now and after every change. */
export function subscribe(listener) {
  listeners.add(listener);
  listener(state, state);
}

export const readyDocs = () => state.docs.filter(doc => doc.status === 'ready');
export const findDoc = id => state.docs.find(doc => doc.id === id);

/** The documents a question searches: the ticked ones, or the whole library when nothing is ticked. */
export const scopedDocs = () => {
  const ticked = readyDocs().filter(doc => state.selected.includes(doc.id));
  return ticked.length ? ticked : readyDocs();
};

export function toggleDoc(id) {
  const selected = state.selected.includes(id) ? state.selected.filter(other => other !== id) : [...state.selected, id];
  setState({selected});
}
