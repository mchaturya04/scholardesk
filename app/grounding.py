"""Check each sentence of an answer against the passages it came from.

This is an evidence check, not a truth check. Text rules first look for numbers and names that are not
in the sources at all. Then the closest passage is found, and the local model judges whether it says
the same thing. Without a judge, wording and meaning similarity decide alone, which is less reliable.
"""
import logging
import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from itertools import takewhile
from .retrieval import name_words, tokens
from .sums import claims_direction, direction_holds, worked_out
from .verifier import SUPPORTS_AT

logger = logging.getLogger('scholardesk')

Embed = Callable[[list[str]], list[list[float]] | None]
Judge = Callable[[str, str], float | None]

SUPPORTED_AT = 0.62
CHECK_AT = 0.42
CLEAR_WORDING_AT = 0.8
WORTH_JUDGING_AT = 0.3
WINDOW_UNITS = 3
WINDOW_CHARS = 420
# Besides single sentences, only this many longer quotes with the closest wording are compared by meaning.
LONG_WINDOWS = 8
MIN_REPEAT_CHARS = 12
MIN_QUOTED_WORDS = 4
QUOTED_SHARE = 0.8
MAX_OTHER_WORDS = 1
SIMILARITY_FLOOR = 0.5
SIMILARITY_SPAN = 0.4

_CITATION = re.compile(r'\[(\d+)\]')
_LINE_PREFIX = re.compile(r'\s*(?:#{1,6}\s+|[-*+•]\s+|\d+[.)]\s+)?')
_SENTENCE_END = re.compile(r'[.!?]["”’)*_]*(?:\s*\[\d+\])*(?=\s+|$)')
_ABBREVIATION = re.compile(r'(?:\b(?:a\.m|p\.m|e\.g|i\.e|etc|vs|dr|mr|mrs|ms|prof|no|fig|st|approx|inc|ltd|u\.s)|\b[A-Z])\.$', re.IGNORECASE)
_TITLE = re.compile(r'\b(?:dr|mr|mrs|ms|prof)\.$', re.IGNORECASE)
_ABSENT = re.compile(r"""\b(?:(?:can(?:not|['’]t)|could(?:\ not|n['’]t)|unable\ to)\ (?:be\ )?(?:find|found|locate|determine|answer)
    |no\ (?:\w+\ )?(?:information|mention|details?)\b
    |not\ (?:explicitly\ )?(?:mentioned|specified|provided|stated|found|available|included|given)
    |(?:do(?:es)?|did)(?:\ not|n['’]t)\ (?:explicitly\ )?(?:mention|specify|state|provide|contain|include|say|give|list))\b""",
                     re.IGNORECASE | re.VERBOSE)
_ABSENT_WORDS = frozenset('included provided specified mentioned stated available given listed found contain list give specify'.split())
_NEGATION = re.compile(r"\b(?:no|not|never|none|neither|nor|without|cannot|\w+n['’]t)\b", re.IGNORECASE)
_ONE_SAYS_NOT = 'One says “not” and the other does not. Read the source.'
_NUMBER = re.compile(r'\d+(?:[.,]\d+)*')
_NAME_WORD = r"[A-Z][\w&'’-]*[a-z&][\w&'’-]*"
_NAME = re.compile(rf"\b{_NAME_WORD}(?:\ {_NAME_WORD})*\b")
_REPORTING = frozenset('''according document documents excerpt passage source state says say mention describe explain note
provide include also additionally however overall file section text information detail'''.split())
_WORD_NUMBERS = {word: str(value) for value, word in enumerate(
    '''zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen
    eighteen nineteen twenty'''.split())} | dict(thirty='30', forty='40', fifty='50', sixty='60', seventy='70', eighty='80',
                                                 ninety='90', hundred='100')
# "One" is usually a pronoun, so a missing "one" is not treated as a missing number.
_WORD_NUMBERS.pop('one')


@dataclass(frozen=True)
class Verdict:
    status: str
    reason: str = ''
    source: int | None = None
    quote: str = ''
    score: float = 0.0


@dataclass(frozen=True)
class _Window:
    source: int
    text: str
    terms: frozenset[str]
    units: int


def _numbers(text: str) -> set[str]:
    digits = {n.replace(',', '').rstrip('.') for n in _NUMBER.findall(_CITATION.sub('', text))}
    words = {_WORD_NUMBERS[w] for w in re.findall(r'[a-z]+', text.lower()) if w in _WORD_NUMBERS}
    return {n[:-3] if n.endswith('.00') else n for n in digits | words}


def _terms(text: str) -> frozenset[str]:
    return frozenset(_WORD_NUMBERS.get(t, t) for t in tokens(_CITATION.sub('', text)))


def _sentence_spans(text: str, start: int, end: int) -> Iterable[tuple[int, int]]:
    position = start
    for match in _SENTENCE_END.finditer(text, start, end):
        if _ABBREVIATION.search(text[position:match.start() + 1]) and match.end() < end:
            before, following = text[position:match.start() + 1], text[match.end():end].lstrip()
            if _TITLE.search(before) or not following[:1].isupper():
                continue
        yield position, match.end()
        position = match.end() + len(text[match.end():end]) - len(text[match.end():end].lstrip())
    if text[position:end].strip():
        yield position, end


def split_statements(answer: str) -> list[tuple[int, int]]:
    """Return the (start, end) of each checkable sentence, skipping headings and lead-ins such as 'Key points:'."""
    spans = []
    offset = 0
    for line in answer.split('\n'):
        body = _LINE_PREFIX.match(line).end()
        if not line.lstrip().startswith('#'):
            for start, end in _sentence_spans(answer, offset + body, offset + len(line.rstrip())):
                text = answer[start:end]
                if _terms(text) and not re.search(r':[*_]*$', text):
                    spans.append((start, end))
        offset += len(line) + 1
    return spans


def _windows(source: dict) -> list[_Window]:
    """Short runs of neighbouring sentences or lines, so evidence split over a line break still matches."""
    text = source['text']
    units = [m.span() for m in re.finditer(r'[^\n]+?(?:[.!?](?=\s)|(?=\n)|$)', text) if m.group().strip()]
    result = []
    for first in range(len(units)):
        for last in range(first, min(first + WINDOW_UNITS, len(units))):
            quote = text[units[first][0]:units[last][1]].strip()
            if last > first and len(quote) > WINDOW_CHARS:
                break
            result.append(_Window(source['number'], quote, _terms(quote), last - first + 1))
    return result


def _cosine(left: list[float], right: list[float]) -> float:
    size = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return sum(a * b for a, b in zip(left, right)) / size if size else 0.0


def _missing_names(statement: str, known: set[str]) -> list[str]:
    body = _CITATION.sub('', statement).lstrip('*_"“ ')
    first_word_end = len(body.split(' ', 1)[0])
    phrases = (m.group() for m in _NAME.finditer(body, first_word_end))
    missing = (' '.join(w for w in phrase.split() if tokens(w) and not set(tokens(w)) & known) for phrase in phrases)
    return [name for name in missing if name]


def _wording_scores(claim: frozenset[str], windows: list[_Window]) -> list[float]:
    # The small length penalty prefers the tightest quote that covers the sentence.
    return [len(claim & w.terms) / len(claim) - len(w.text) / 20000 for w in windows]


def remembering(embed: Embed) -> Embed:
    """Embed each text once. If the embedding model fails, stop asking and let wording decide.

    The check runs after the answer is written, so a failure here must never lose the answer.
    """
    known: dict[str, list[float]] = {}
    failed = False

    def lookup(texts: list[str]) -> list[list[float]] | None:
        nonlocal failed
        new = [t for t in dict.fromkeys(texts) if t not in known]
        if new and not failed:
            try:
                known.update(zip(new, embed(new)))
            except Exception:  # noqa: BLE001  (every client library raises its own error types)
                logger.warning('Meaning comparison is unavailable; the evidence check used wording only.', exc_info=True)
                failed = True
        return [known[t] for t in texts] if all(t in known for t in texts) else None

    return lookup


def _with_meaning(statement: str, windows: list[_Window], wording: list[float], embed: Embed) -> list[float]:
    longer = [i for i, w in enumerate(windows) if w.units > 1]
    closest = sorted(longer, key=lambda i: -wording[i])[:LONG_WINDOWS]
    compared = [i for i, w in enumerate(windows) if w.units == 1] + closest
    vectors = embed([_CITATION.sub('', statement), *(windows[i].text for i in compared)])
    if vectors is None:
        return wording
    meaning = {i: min(1.0, max(0.0, (_cosine(vectors[0], v) - SIMILARITY_FLOOR) / SIMILARITY_SPAN)) for i, v in zip(compared, vectors[1:])}
    return [max(word, (word + meaning[i]) / 2) if i in meaning else word for i, word in enumerate(wording)]


def _absent_from_sources(statement: str, sources: list[dict], known_terms: set[str]) -> Verdict | None:
    """The cheapest and clearest problems: a number or a name that no source contains."""
    known_numbers = {n for s in sources for n in _numbers(f"{s['name']} {s['text']}")}
    lost_numbers = sorted(_numbers(statement) - known_numbers)
    if lost_numbers:
        return Verdict('unsupported', f'{", ".join(lost_numbers)} does not appear in the sources.')
    lost_names = _missing_names(statement, known_terms)
    if lost_names:
        return Verdict('unsupported', f'“{lost_names[0]}” does not appear in the sources.')
    return None


def check_statement(statement: str, sources: list[dict], embed: Embed | None = None, judge: Judge | None = None) -> Verdict:
    """Compare one sentence with the sources and explain the first problem found."""
    windows = [w for s in sources for w in _windows(s)]
    if _ABSENT.search(statement) and not _source_covers(statement, windows):
        return Verdict('absent', 'Says this is not in the documents.')
    name_terms = {t for s in sources for t in tokens(re.sub(r'[_\-.]+', ' ', s['name']))}
    in_sources = {t for w in windows for t in w.terms}
    claim = _terms(statement) - _REPORTING - (name_terms - in_sources)
    if not claim or not windows:
        return Verdict('unsupported', 'No matching passage was found.')
    if problem := _absent_from_sources(statement, sources, in_sources | name_terms):
        return problem
    scores = _wording_scores(claim, windows)
    if embed and max(scores) < CLEAR_WORDING_AT:
        scores = _with_meaning(statement, windows, scores, embed)
    window, score, complete = _closest(statement, windows, scores)
    source = next(s for s in sources if s['number'] == window.source)
    window = _tighten(window, windows, statement, claim, source['name'])
    if copied := next((w for w in windows if w.source == window.source and w.units == 1 and _is_quoted(statement, w.text, source['text'])), None):
        return Verdict('supported', 'The source uses the same words.', copied.source, copied.text, score)
    if turned := next((w for w in windows if w.source == window.source and w.units == 1 and _is_turned_around(statement, w)), None):
        return Verdict('check', _ONE_SAYS_NOT, turned.source, turned.text, score)
    if judge and score >= WORTH_JUDGING_AT:
        # One passage at a time: reading a whole document at once let through facts mixed up between its sections.
        confidence = judge(source['text'], _CITATION.sub('', statement).strip(' *-'))
        if confidence is not None:
            return _judged(window, score, confidence)
    return _by_wording(statement, window, score, complete)


def _source_covers(statement: str, windows: list[_Window]) -> bool:
    """True if "The rent does not include electricity" repeats or contradicts a line, so it is a fact to check.

    Without such a line, the sentence says that the documents are silent about something.
    """
    claim = _terms(statement) - _REPORTING - _ABSENT_WORDS
    lines = [w for w in windows if w.units == 1]
    return any(_is_turned_around(statement, w) or (claim and _NEGATION.search(w.text) and len(claim & w.terms) >= CLEAR_WORDING_AT * len(claim))
               for w in lines)


def _closest(statement: str, windows: list[_Window], scores: list[float]) -> tuple[_Window, float, bool]:
    """Return the best window, its score, and whether it holds every number in the sentence."""
    needed = _numbers(statement)
    ranked = sorted(range(len(windows)), key=lambda i: (-scores[i], len(windows[i].text)))
    complete = [i for i in ranked if needed <= _numbers(windows[i].text)]
    best = complete[0] if complete else ranked[0]
    return windows[best], round(max(0.0, min(1.0, scores[best])), 2), bool(complete)


def _is_quoted(statement: str, quote: str, passage: str) -> bool:
    """True if the sentence is an unbroken run of words from one line, such as a copied table row.

    Only a unit from the table heading may be extra, so it must follow a number at the end. Any other extra
    word could change who or what the line is about, and skipped words could join "10:30 PM" to the wrong day.
    """
    words, line, known = tokens(_CITATION.sub('', statement)), tokens(quote), set(tokens(passage))
    copied = list(takewhile(line.__contains__, words))
    extra = words[len(copied):]
    if len(copied) < MIN_QUOTED_WORDS or len(copied) < QUOTED_SHARE * len(words):
        return False
    if extra and not copied[-1][-1].isdigit():
        return False
    if any(w not in known or any(c.isdigit() for c in w) for w in extra):
        return False
    if bool(_NEGATION.search(statement)) != bool(_NEGATION.search(quote)):
        return False
    return any(line[i:i + len(copied)] == copied for i in range(len(line) - len(copied) + 1))


def _is_turned_around(statement: str, window: _Window) -> bool:
    """True if the sentence and the line use the same words, but only one of them says "not".

    A small model tends to miss this, and it is the difference between a rule and its opposite.
    """
    if bool(_NEGATION.search(statement)) == bool(_NEGATION.search(window.text)):
        return False
    claim, line = (frozenset(t for t in terms if not _NEGATION.fullmatch(t)) for terms in (_terms(statement), window.terms))
    return len(claim ^ line) <= MAX_OTHER_WORDS


def _tighten(window: _Window, windows: list[_Window], statement: str, claim: frozenset[str], source_name: str) -> _Window:
    """Drop neighbouring lines that only repeat words from the document's own name, so the highlight stays precise."""
    wanted = (claim & window.terms) - frozenset(tokens(re.sub(r'[_\-.]+', ' ', source_name)))
    numbers = _numbers(statement) & _numbers(window.text)
    inside = [w for w in windows if w.source == window.source and w.text in window.text
              and wanted <= w.terms and numbers <= _numbers(w.text)]
    return min(inside, key=lambda w: len(w.text)) if wanted and inside else window


def _judged(window: _Window, score: float, confidence: float) -> Verdict:
    if confidence >= SUPPORTS_AT:
        return Verdict('supported', 'The source says this.', window.source, window.text, score)
    if score < CHECK_AT:
        return Verdict('unsupported', 'No passage says this.', score=score)
    return Verdict('check', 'The closest passage does not clearly say all of this. Compare them.', window.source, window.text, score)


def _by_wording(statement: str, window: _Window, score: float, complete: bool) -> Verdict:
    if score < CHECK_AT:
        return Verdict('unsupported', 'No matching passage was found.', score=score)
    if not complete:
        return Verdict('check', 'The numbers appear in the sources, but not together.', window.source, window.text, score)
    if bool(_NEGATION.search(statement)) != bool(_NEGATION.search(window.text)):
        return Verdict('check', _ONE_SAYS_NOT, window.source, window.text, score)
    if score < SUPPORTED_AT:
        return Verdict('check', 'Only part of this sentence matches the source.', window.source, window.text, score)
    return Verdict('supported', 'Matches the source.', window.source, window.text, score)


def _line_key(line: str) -> str:
    """What a line says, ignoring its citation and bullet. Empty for lines too short to matter."""
    key = _CITATION.sub('', line).strip(' -*+•.').lower()
    return key if len(key) >= MIN_REPEAT_CHARS else ''


def is_repeating(text: str) -> bool:
    """True once the newest finished line repeats an earlier one, which means the model is stuck."""
    *earlier, newest = [_line_key(line) for line in text.split('\n')[:-1]] or ['']
    return bool(newest) and newest in earlier


def _join_loose_citations(text: str) -> str:
    """The model sometimes puts a citation on a line of its own. Move it to the sentence above, unless it is there already."""
    lines: list[str] = []
    for line in text.split('\n'):
        numbers = _CITATION.findall(line)
        if lines and numbers and not _CITATION.sub('', line).strip(' -.'):
            missing = ''.join(f'[{n}]' for n in numbers if f'[{n}]' not in lines[-1])
            lines[-1] = f'{lines[-1]} {missing}'.rstrip()
        else:
            lines.append(line)
    return '\n'.join(lines)


def _without_repeats(text: str) -> str:
    seen, kept = set(), []
    for line in text.split('\n'):
        key = _line_key(line)
        if key and key in seen:
            continue
        seen.add(key)
        kept.append(line)
    return '\n'.join(kept).rstrip()


def _written_out(match: re.Match, valid: set[int]) -> str:
    """Turn the citation [3-5] into [3][4][5]. Other ranges, such as [2020-2021], stay as they are."""
    first, last = int(match[1]), int(match[2])
    return ''.join(f'[{n}]' for n in range(first, last + 1)) if first < last and {first, last} <= valid else match[0]


def tidy_answer(answer: str, valid: set[int]) -> str:
    """Give model output one citation style and one bullet style, and drop citations to sources that do not exist."""
    text = re.sub(r'\[(?:source|excerpt|passage|document)?\s*#?(\d+)\]', r'[\1]', answer.strip(), flags=re.IGNORECASE)
    text = re.sub(r'\[(\d+(?:\s*(?:,|;|&|and)\s*\d+)+)\]',
                  lambda m: ''.join(f'[{n}]' for n in re.findall(r'\d+', m[1])), text)
    text = re.sub(r'\[(\d+)\s*[-–]\s*(\d+)\]', lambda m: _written_out(m, valid), text)
    text = re.sub(r'\s*\[(\d+)\]', lambda m: m[0] if int(m[1]) in valid else '', text)
    text = re.sub(r'^(\s*)[*+•]\s+', r'\1- ', text, flags=re.MULTILINE)
    return _without_repeats(_join_loose_citations(text))


def _check_sum(statement: str, proven: str, sources: list[dict]) -> Verdict | None:
    """Judge a calculated sentence by the sentences already supported. None if it is not a correct sum of them."""
    steps = worked_out(statement, proven)
    if not steps:
        return None
    holds = direction_holds(statement, proven, sources) if claims_direction(statement) else True
    if holds is None:
        return Verdict('check', f'The sum is right ({steps}), but check which one is larger.', score=0.5)
    if not holds:
        return Verdict('unsupported', f'The amounts above show the opposite: {steps}.')
    return Verdict('supported', f'Worked out from the amounts above: {steps}.', score=1.0)


def _best_verdict(statement: str, sources: list[dict], cited: set[int], embed: Embed | None, judge: Judge | None) -> Verdict:
    overall = check_statement(statement, sources, embed, judge)
    if not cited or overall.source in cited or overall.source is None:
        return overall
    # Keep the model's own citation when it is as good as the best one.
    own = check_statement(statement, [s for s in sources if s['number'] in cited], embed, judge)
    return own if own.status == overall.status else overall


def _about_the_right_file(statement: str, verdict: Verdict, sources: list[dict], asked: tuple[str, ...],
                          embed: Embed | None, judge: Judge | None) -> Verdict:
    """A true fact from another file must not look like an answer about the file the question named."""
    used = next((s for s in sources if s['number'] == verdict.source), None)
    if not asked or verdict.status != 'supported' or used is None or used['document_id'] in asked:
        return verdict
    named = [s for s in sources if s['document_id'] in asked]
    if named and (own := check_statement(statement, named, embed, judge)).status == 'supported':
        return own
    if (name_words(used['name']) - {w for s in named for w in name_words(s['name'])}) & set(tokens(statement)):
        return verdict
    return replace(verdict, status='check', reason=f'This is in {used["name"]}, which is not the file you asked about.')


def _cite(statement: str, verdict: Verdict, cited: set[int], cited_later: bool) -> str:
    if verdict.source is None or verdict.source in cited:
        return statement
    bare = re.sub(r'\s*\[\d+\]', '', statement)
    if cited_later and not cited:
        return statement
    ending = re.search(r'[.!?]*["”’)*_]*$', bare)
    return f'{bare[:ending.start()]} [{verdict.source}]{ending.group()}'


def _browser_length(text: str) -> int:
    return len(text.encode('utf-16-le')) // 2


def annotate(answer: str, sources: list[dict], embed: Embed | None = None, judge: Judge | None = None,
             asked: tuple[str, ...] = ()) -> tuple[str, list[dict]]:
    """Check every sentence, repair citations, and return the new text with claim offsets for the browser.

    `asked` holds the documents that the question clearly named, if any.
    """
    spans = split_statements(answer)
    embed = remembering(embed) if embed else None
    checked = []
    for start, end in spans:
        cited = {int(n) for n in _CITATION.findall(answer[start:end])}
        verdict = _best_verdict(answer[start:end], sources, cited, embed, judge)
        verdict = _about_the_right_file(answer[start:end], verdict, sources, asked, embed, judge)
        if verdict.status == 'unsupported':
            proven = '\n'.join(f'- {answer[s:e]}' for s, e, _, v in checked if v.status == 'supported')
            verdict = _check_sum(answer[start:end], proven, sources) or verdict
        checked.append((start, end, cited, verdict))
    pieces, claims, position, length = [], [], 0, 0
    for index, (start, end, cited, verdict) in enumerate(checked):
        later = any('\n' not in answer[end:s] and v.source == verdict.source for s, _, _, v in checked[index + 1:])
        gap, text = answer[position:start], _cite(answer[start:end], verdict, cited, later)
        length += _browser_length(gap)
        claims.append({'start': length, 'end': length + _browser_length(text), 'status': verdict.status, 'reason': verdict.reason,
                       'source': verdict.source, 'quote': verdict.quote, 'score': verdict.score,
                       'document_id': next((s['document_id'] for s in sources if s['number'] == verdict.source), None)})
        length += _browser_length(text)
        pieces += [gap, text]
        position = end
    return ''.join([*pieces, answer[position:]]), claims


def summarize(claims: list[dict]) -> dict[str, int]:
    counts = {status: sum(c['status'] == status for c in claims) for status in ('supported', 'check', 'unsupported')}
    return {**counts, 'total': sum(counts.values())}
