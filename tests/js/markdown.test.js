import test from 'node:test';
import assert from 'node:assert/strict';
import {closeOpenBold, groupByClaim, parseBlocks, parseInline, punctuationFirst} from '../../static/js/markdown.js';
import {readEvents} from '../../static/js/events.js';

const shown = (text, runs) => runs.map(r => r.cite ?? text.slice(r.start, r.end));

test('lines become headings, bullets, numbered items, and text', () => {
  const text = '## Title\n\n- one\n  * two\n3. three\nplain';
  const blocks = parseBlocks(text);
  assert.deepEqual(blocks.map(b => [b.type, b.level, text.slice(b.start, b.end)]),
    [['heading', 0, 'Title'], ['bullet', 0, 'one'], ['bullet', 1, 'two'], ['numbered', 0, 'three'], ['text', 0, 'plain']]);
  assert.equal(blocks[3].marker, '3');
});

test('styles and citations are recognised and markers disappear', () => {
  const text = 'A **bold *deep* word** and `code` [2].';
  const runs = parseInline(text, 0, text.length);
  assert.deepEqual(shown(text, runs), ['A ', 'bold ', 'deep', ' word', ' and ', 'code', ' ', 2, '.']);
  assert.deepEqual(runs[2].styles, ['strong', 'em']);
});

test('multiplication and lone asterisks stay as they are', () => {
  const text = '2 * 3 * 4 and a*b*c';
  assert.deepEqual(shown(text, parseInline(text, 0, text.length)), [text]);
});

test('sentences are cut at claim edges even inside bold text', () => {
  const text = '**One. Two.** Three.';
  const claims = [{start: 2, end: 6}, {start: 7, end: 13}];
  const groups = groupByClaim(parseInline(text, 0, text.length), claims);
  assert.deepEqual(groups.map(g => [g.claim, shown(text, g.runs).join('')]), [[0, 'One.'], [-1, ' '], [1, 'Two.'], [-1, ' Three.']]);
});

test('positions count the same way as the server for emoji and accents', () => {
  const text = '😀 é. Next.';
  const groups = groupByClaim(parseInline(text, 0, text.length), [{start: 0, end: 5}, {start: 6, end: 11}]);
  assert.equal(shown(text, groups[0].runs).join(''), '😀 é.');
});

test('html in an answer is plain text', () => {
  const text = '<img src=x onerror=alert(1)>';
  assert.deepEqual(shown(text, parseInline(text, 0, text.length)), [text]);
});

test('unfinished bold is closed while streaming', () => {
  assert.equal(closeOpenBold('A **bol'), 'A **bol**');
  assert.equal(closeOpenBold('A **'), 'A ');
  assert.equal(closeOpenBold('A **b** c'), 'A **b** c');
});

test('events survive any network split, including inside a character', async () => {
  const bytes = new TextEncoder().encode('{"type":"token","text":"é😀"}\n{"type":"done"}\n');
  for (const size of [1, 3, bytes.length]) {
    const body = new ReadableStream({start(controller) {
      for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size));
      controller.close();
    }});
    const events = [];
    for await (const event of readEvents(body)) events.push(event);
    assert.deepEqual(events, [{type: 'token', text: 'é😀'}, {type: 'done'}]);
  }
});

test('a full stop after a citation moves in front of it, so it cannot wrap onto its own line', () => {
  const text = 'It costs 5 credits [1][2]. Pay soon.';
  const moved = punctuationFirst(parseInline(text, 0, text.length), text);
  assert.deepEqual(moved.map(run => run.cite ?? text.slice(run.start, run.end)), ['It costs 5 credits', '.', 1, 2, ' Pay soon.']);
});

test('a citation in the middle of a sentence stays where it is', () => {
  const text = 'It costs 5 credits [1] and ends soon.';
  const runs = parseInline(text, 0, text.length);
  assert.deepEqual(punctuationFirst(runs, text), runs);
});
