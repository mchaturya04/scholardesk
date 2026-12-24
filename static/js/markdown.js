/**
 * Split model output into blocks and styled runs, keeping the position of every character.
 * The server marks sentences by position, so positions must survive the formatting.
 *
 * @typedef {{start: number, end: number, styles: string[], cite?: number}} Run
 * @typedef {{type: 'heading' | 'bullet' | 'numbered' | 'text', level: number, marker: string, start: number, end: number}} Block
 */
const LINE = /^(\s*)(?:(#{1,6})\s+|([-*+•])\s+|(\d+)[.)]\s+)?/;
const INLINE = /\*\*(?=\S)(.+?)(?<=\S)\*\*|`([^`]+)`|(?<![\w*])\*(?=[^\s*])([^*]+?)(?<=\S)\*(?![\w*])|\[(\d+)\]/g;
const MAX_LEVEL = 2;

/** @returns {Block[]} */
export function parseBlocks(text) {
  const blocks = [];
  let offset = 0;
  for (const line of text.split('\n')) {
    const [prefix, indent, hashes, bullet, number] = LINE.exec(line);
    if (line.trim()) {
      const type = hashes ? 'heading' : bullet ? 'bullet' : number ? 'numbered' : 'text';
      blocks.push({type, level: Math.min(MAX_LEVEL, Math.floor(indent.length / 2)), marker: number ?? '',
        start: offset + prefix.length, end: offset + line.trimEnd().length});
    }
    offset += line.length + 1;
  }
  return blocks;
}

/** @returns {Run[]} */
export function parseInline(text, start, end, styles = []) {
  const runs = [];
  let position = start;
  const plain = until => { if (until > position) runs.push({start: position, end: until, styles}); };
  for (const match of text.slice(start, end).matchAll(INLINE)) {
    const from = start + match.index, to = from + match[0].length;
    plain(from);
    if (match[4]) runs.push({start: from, end: to, styles, cite: Number(match[4])});
    else if (match[2]) runs.push({start: from + 1, end: to - 1, styles: [...styles, 'code']});
    else {
      const [style, width] = match[1] ? ['strong', 2] : ['em', 1];
      runs.push(...parseInline(text, from + width, to - width, [...styles, style]));
    }
    position = to;
  }
  plain(end);
  return runs;
}

/** Cut runs at sentence edges and group neighbours that belong to the same claim. Index -1 means no claim. */
export function groupByClaim(runs, claims) {
  const groups = [];
  for (const run of runs) {
    let start = run.start;
    while (start < run.end) {
      const claim = claims.findIndex(c => start >= c.start && start < c.end);
      const next = claim >= 0 ? claims[claim].end : Math.min(run.end, ...claims.filter(c => c.start > start).map(c => c.start));
      const end = run.cite === undefined ? Math.min(run.end, next) : run.end;
      const last = groups.at(-1);
      const piece = {...run, start, end};
      if (last && last.claim === claim) last.runs.push(piece);
      else groups.push({claim, runs: [piece]});
      start = end;
    }
  }
  return groups;
}

/** Turn "credits [1]." into "credits. [1]", so the full stop never wraps onto a line of its own. */
export function punctuationFirst(runs, text) {
  const last = runs.findLastIndex((run, index) => run.cite !== undefined && runs[index + 1] && /[.,;:!?]/.test(text[runs[index + 1].start]));
  if (last < 0) return runs;
  let first = last;
  while (first > 0 && runs[first - 1].cite !== undefined) first -= 1;
  const next = runs[last + 1];
  const length = text.slice(next.start, next.end).match(/^[.,;:!?]+/)[0].length;
  const before = runs.slice(0, first).map((run, index) => index === first - 1 && run.cite === undefined
    ? {...run, end: run.start + text.slice(run.start, run.end).trimEnd().length} : run);
  const rest = {...next, start: next.start + length};
  return [...punctuationFirst(before, text), {...next, end: next.start + length}, ...runs.slice(first, last + 1),
    ...(rest.start < rest.end ? [rest] : []), ...runs.slice(last + 2)];
}

/** While text is still arriving, close an unfinished **bold** so its asterisks do not flicker. */
export function closeOpenBold(text) {
  const line = text.slice(text.lastIndexOf('\n') + 1);
  const isOpen = (line.match(/\*\*/g) ?? []).length % 2 === 1;
  return isOpen ? (/\*\*\s*$/.test(line) ? text.replace(/\*\*\s*$/, '') : text.trimEnd() + '**') : text;
}
