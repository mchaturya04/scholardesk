/** Every request to the host goes through here. */
import {readEvents} from './events.js';

const CONNECTION_LOST = 'Connection lost. Check that the host computer and tunnel are running.';
const INPUT_HINT = 'Check your input. Usernames have 3 to 32 letters, numbers, or underscores. Passwords have 10 to 128 characters.';

async function request(path, options = {}) {
  const isForm = options.body instanceof FormData;
  const headers = {'X-ScholarDesk': '1', 'ngrok-skip-browser-warning': 'ScholarDesk',
    ...(options.body && !isForm ? {'Content-Type': 'application/json'} : {})};
  const body = options.body && !isForm ? JSON.stringify(options.body) : options.body;
  try {
    return await fetch('/api' + path, {...options, body, headers, credentials: 'same-origin'});
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new Error(CONNECTION_LOST);
  }
}

async function failure(response, path) {
  if (response.status === 401 && !['/login', '/me'].includes(path)) window.dispatchEvent(new Event('signed-out'));
  const data = await response.json().catch(() => ({}));
  const detail = Array.isArray(data.detail) ? INPUT_HINT : data.detail;
  return new Error(detail || 'Something went wrong. Please try again.');
}

export async function api(path, options = {}) {
  const response = await request(path, options);
  if (!response.ok) throw await failure(response, path);
  try { return await response.json(); }
  catch { throw new Error('The host did not return a full response. Refresh the page before you try again.'); }
}

/** POST and call onEvent for each event as it arrives. Rejects if the host reports an error or stops early. */
export async function stream(path, body, onEvent, signal) {
  const response = await request(path, {method: 'POST', body, signal});
  if (!response.ok) throw await failure(response, path);
  let finished = false;
  for await (const event of readEvents(response.body)) {
    if (event.type === 'error') throw new Error(event.detail);
    if (event.type === 'done') finished = true;
    onEvent(event);
  }
  if (!finished) throw new Error('The host stopped before finishing. Please try again.');
}
