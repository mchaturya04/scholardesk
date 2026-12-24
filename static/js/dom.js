/** Small DOM helpers. Text always goes in as text, never as HTML. */
export const $ = id => document.getElementById(id);

/**
 * @param {string} tag
 * @param {Record<string, unknown>} [props] class, text, on (event listeners), data, or any attribute
 * @param {...(Node | string | null | false)} children
 */
export function make(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = value;
    else if (key === 'on') for (const [event, listener] of Object.entries(value)) node.addEventListener(event, listener);
    else if (key === 'data') Object.assign(node.dataset, value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  if (tag === 'button' && !props.type) node.type = 'button';
  node.append(...children.filter(child => child !== null && child !== undefined && child !== false));
  return node;
}

const SVG = 'http://www.w3.org/2000/svg';
export function svg(tag, attributes = {}, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

const TOAST_MS = 6500;
let toastTimer;
export function toast(text) {
  $('toast').textContent = text;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, TOAST_MS);
}

/** Tell screen readers about progress without reading every streamed word. */
export function announce(text) { $('announcer').textContent = text; }

/** Ask before something that cannot be undone. Resolves to true or false. */
export function confirmAction(question, detail, action) {
  const dialog = $('confirm');
  $('confirm-title').textContent = question;
  $('confirm-detail').textContent = detail;
  $('confirm-yes').textContent = action;
  dialog.returnValue = '';
  dialog.showModal();
  return new Promise(resolve => {
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'yes'), {once: true});
  });
}

export const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;
export const seconds = ms => ms < 950 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 100) / 10} s`;
