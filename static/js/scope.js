/** Document chips. They share one selection with the ticks in the library. */
import {make} from './dom.js';
import {getState, readyDocs, subscribe, toggleDoc} from './state.js';

/** Keep a row of chips in step with the library. */
export function startPicker(container, {max = Infinity} = {}) {
  subscribe((state, previous) => {
    if (state !== previous && state.docs === previous.docs && state.selected === previous.selected) return;
    const isFull = state.selected.length >= max;
    container.replaceChildren(...readyDocs().map(doc => {
      const isOn = state.selected.includes(doc.id);
      return make('button', {class: 'chip', 'aria-pressed': String(isOn), disabled: isFull && !isOn, text: doc.name, on: {click: () => {
        toggleDoc(doc.id);
        [...container.children].find(chip => chip.textContent === doc.name)?.focus();
      }}});
    }));
    if (!getState().docs.length) container.replaceChildren(make('p', {class: 'pane-note', text: 'Your library is empty. Add documents first.'}));
  });
}
