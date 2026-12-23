/** Shared handling for a streamed job that fills a page area: progress text, a Stop button, and errors. */
import {announce} from './dom.js';
import {stream} from './api.js';

/** @returns {{start: Function, stop: Function, isRunning: () => boolean}} */
export function createJob({button, stopButton, progress}) {
  let controller = null;
  const setControls = isRunning => { button.hidden = isRunning; stopButton.hidden = !isRunning; };
  const tellLight = isBusy => window.dispatchEvent(new CustomEvent('ai-activity', {detail: {isBusy}}));
  const say = text => { progress.textContent = text; progress.classList.remove('failed'); };
  stopButton.addEventListener('click', () => controller?.abort());

  async function start(path, body, startText, onEvent) {
    controller = new AbortController();
    setControls(true);
    tellLight(true);
    say(startText);
    announce(startText);
    try {
      await stream(path, body, event => event.type === 'queued'
        ? say(event.place > 1 ? `${event.place - 1} ahead of you in line…` : 'The AI is finishing another job. You are next…')
        : onEvent(event, say), controller.signal);
    } catch (error) {
      say(error.name === 'AbortError' ? 'Stopped.' : error.message);
      progress.classList.toggle('failed', error.name !== 'AbortError');
    } finally {
      controller = null;
      setControls(false);
      tellLight(false);
    }
  }
  return {start, stop: () => controller?.abort(), isRunning: () => Boolean(controller)};
}

