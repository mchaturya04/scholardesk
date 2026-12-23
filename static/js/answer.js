/** Turn an answer and its checked sentences into DOM. */
import {make} from './dom.js';
import {groupByClaim, parseBlocks, parseInline, punctuationFirst} from './markdown.js';

export const STATUS = {
  supported: {label: 'Matches the source', short: 'match'},
  check: {label: 'Check this one', short: 'check'},
  unsupported: {label: 'Not found in the source', short: 'not found'},
  absent: {label: 'Not covered', short: 'not covered'},
};

function styled(text, styles) {
  return styles.reduceRight((child, style) => make(style, {}, child), document.createTextNode(text));
}

function runNode(run, text, claim, context) {
  if (run.cite === undefined) return styled(text.slice(run.start, run.end), run.styles);
  if (!context.sources.some(source => source.number === run.cite)) return null;
  const open = event => { event.stopPropagation(); context.onOpen({claim, number: run.cite}); };
  return make('button', {class: 'cite', text: String(run.cite), 'aria-label': `Open source ${run.cite}`, on: {click: open}});
}

function claimNode(claim, index, children, context) {
  const node = make('span', {class: `claim claim-${claim.status}`, data: {claim: index}}, ...children);
  if (claim.status === 'absent') return node;
  const open = () => context.onOpen({claim, number: claim.source});
  if (claim.source) node.addEventListener('click', open);
  if (claim.status !== 'supported') {
    const {label, short} = STATUS[claim.status];
    node.append(make('button', {class: 'flag', text: short, title: claim.reason, 'aria-label': `${label}. ${claim.reason}`, on: {click: open}}));
  }
  return node;
}

function blockContent(block, text, context) {
  const claims = context.claims;
  return groupByClaim(parseInline(text, block.start, block.end), claims).flatMap(group => {
    const claim = claims[group.claim] ?? null;
    const children = punctuationFirst(group.runs, text).map(run => runNode(run, text, claim, context)).filter(Boolean);
    return claim ? [claimNode(claim, group.claim, children, context)] : children;
  });
}

const TAGS = {heading: 'h3', bullet: 'li', numbered: 'li', text: 'p'};

/**
 * @param {string} text
 * @param {{claims?: object[], sources?: object[], onOpen?: (target: object) => void}} options
 */
export function renderAnswer(text, {claims = [], sources = [], onOpen = () => {}} = {}) {
  const context = {claims, sources, onOpen};
  const body = make('div', {class: 'answer'});
  let list = null;
  for (const block of parseBlocks(text)) {
    const props = {data: {level: block.level}, ...(block.type === 'numbered' ? {value: block.marker} : {})};
    const node = make(TAGS[block.type], props, ...blockContent(block, text, context));
    const listTag = {bullet: 'UL', numbered: 'OL'}[block.type];
    if (!listTag) { list = null; body.append(node); continue; }
    if (list?.tagName !== listTag) { list = make(listTag.toLowerCase()); body.append(list); }
    list.append(node);
  }
  return body;
}

export function countClaims(claims) {
  const count = status => claims.filter(claim => claim.status === status).length;
  const result = {supported: count('supported'), check: count('check'), unsupported: count('unsupported')};
  return {...result, total: result.supported + result.check + result.unsupported};
}
