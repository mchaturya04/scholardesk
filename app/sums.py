"""Do and check simple sums. A difference or a total is in no document, and a small model often gets it wrong."""
import re
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from .retrieval import tokens

_RESULT_WORDS = re.compile(r'\b(?:differen\w+|total\w*|sum|more|less|higher|lower|together|combined|altogether)\b', re.IGNORECASE)
_LARGER = re.compile(r'\b(?:more|higher|larger|bigger|greater|longer)\b', re.IGNORECASE)
_SMALLER = re.compile(r'\b(?:less|lower|smaller|cheaper|shorter)\b', re.IGNORECASE)
_SYMBOL_AMOUNT = re.compile(r'([$€£₹])\s?(\d+(?:,\d{3})*(?:\.\d+)?)')
_WORD_AMOUNT = re.compile(r'(?<![\d.,])(\d+(?:,\d{3})*(?:\.\d+)?)\s+([a-z]{3,})\b')
_BULLET = re.compile(r'^\s*[-*•]\s+(.+)$')
_LABEL = re.compile(r'^(.*?)(?:\s+(?:is|are|costs?|has))?\s*[:–-]?\s*$')
_CITATIONS = re.compile(r'\s*\[(\d+)\]')


@dataclass(frozen=True)
class _Row:
    label: str
    document: str
    number: Decimal
    unit: str


def _amounts(text: str) -> list[tuple[Decimal, str]]:
    """Numbers with their unit. The unit keeps a price from being added to a date."""
    pairs = [(number, unit) for unit, number in _SYMBOL_AMOUNT.findall(text)] + _WORD_AMOUNT.findall(text)
    return [(Decimal(number.replace(',', '')), unit) for number, unit in pairs]


def _show(number: Decimal, unit: str) -> str:
    return f'{number} {unit}' if unit.isalpha() else f'{unit}{number}'


def _document_of(line: str, names: dict[str, str]) -> str:
    """The file a bullet is about: the one it cites, or else the one whose name it shares the most words with."""
    cited = {names.get(number, '') for number in _CITATIONS.findall(line)}
    if len(cited) == 1:
        return cited.pop()
    words = set(tokens(line))
    shared = sorted(((len(words & set(tokens(name))), name) for name in set(names.values())), reverse=True)
    is_clear = shared and shared[0][0] > (shared[1][0] if len(shared) > 1 else 0)
    return shared[0][1] if is_clear else ''


def _two_rows(text: str, sources: list[dict]) -> tuple[_Row, _Row] | None:
    """The larger and the smaller of exactly two bullets that each give one amount in the same unit."""
    names = {str(s['number']): s['name'] for s in sources}
    rows = []
    for line in text.split('\n'):
        if not (bullet := _BULLET.match(_CITATIONS.sub('', line))):
            continue
        found = _amounts(bullet[1])
        if len(found) != 1:
            return None
        start = re.search(r'[$€£₹]|\d[\d.,]*\s+' + re.escape(found[0][1]), bullet[1]).start()
        rows.append(_Row(_LABEL.match(bullet[1][:start])[1].strip(' *'), _document_of(line, names), *found[0]))
    if len(rows) != 2 or rows[0].unit != rows[1].unit or rows[0].number == rows[1].number or not all(r.label for r in rows):
        return None
    larger, smaller = sorted(rows, key=lambda r: -r.number)
    return larger, smaller


def settle(answer: str, sources: list[dict]) -> str:
    """Replace the model's closing comparison with a calculated one, if its bullets give two clear amounts."""
    rows = _two_rows(answer, sources)
    if rows is None:
        return answer
    larger, smaller = rows
    lines = answer.split('\n')
    last = max(i for i, line in enumerate(lines) if _BULLET.match(line))
    # "Total due" could be either bill, so name the file whenever the two amounts come from different ones.
    place = f'in {larger.document}' if larger.document and larger.document != smaller.document else f'the one for {larger.label}'
    closing = f'The difference is {_show(larger.number - smaller.number, larger.unit)}, and the larger amount is {place}.'
    return '\n'.join([*lines[:last + 1], '', closing])


def direction_holds(statement: str, supported_text: str, sources: list[dict]) -> bool | None:
    """Whether the statement names the right side as larger or smaller. None if that cannot be told."""
    rows = _two_rows(supported_text, sources)
    says_larger, says_smaller = bool(_LARGER.search(statement)), bool(_SMALLER.search(statement))
    if rows is None or says_larger == says_smaller:
        return None
    larger, smaller = (set(tokens(f'{r.label} {r.document}')) for r in rows)
    words = set(tokens(statement))
    names_larger, names_smaller = bool(words & (larger - smaller)), bool(words & (smaller - larger))
    return None if names_larger == names_smaller else names_larger == says_larger


def claims_direction(statement: str) -> bool:
    """True if the statement also says which side is larger. A correct sum does not prove that part."""
    return bool(_LARGER.search(statement) or _SMALLER.search(statement))


def worked_out(statement: str, supported_text: str) -> str | None:
    """Return the sum behind a statement, or None if no two supported amounts give its number."""
    results = _amounts(statement)
    if not results or not _RESULT_WORDS.search(statement):
        return None
    result, unit = results[0]
    known = sorted({number for number, other in _amounts(f'{supported_text}\n{statement}') if other == unit} - {result})
    for small, large in combinations(known, 2):
        if large - small == result:
            return f'{large} − {small} = {result}'
        if large + small == result:
            return f'{small} + {large} = {result}'
    return None
