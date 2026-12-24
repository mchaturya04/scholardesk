"""Find the right passages: plan the question, search by keyword, fuse with vector search, cover documents.

Vector search is good at meaning and weak at exact names and amounts. BM25 keyword search is the
opposite. Reciprocal rank fusion merges the two ranked lists without comparing their raw scores.
"""
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

BM25_K1 = 1.4
BM25_B = 0.75
# The usual value of 60 suits lists of hundreds. These lists are short, so the top places should count for more.
FUSION_K = 20
MAX_SEARCH_CHARS = 3000
FOLLOW_UP_MAX_TERMS = 4
NAMED_PLACES = 2

_TOKEN = re.compile(r"\d+(?:[.,:/]\d+)+|[^\W_]+(?:[&'’][^\W_]+)*")
_STOPWORDS = frozenset('''a about after all also an and any are as at be been before being both but by can could did do
does doing each for from had has have having he her here his how i if in into is it its just me more most my no nor not
of on or other our out over own same she should so some such than that the their them then there these they this those
through to too under until up very was we were what when where which while who whom why will with would you your
happen happens happened someone anyone somebody something anything thing things tell please'''.split())
_FILES = r'(?:documents?|files?|docs?|pdfs?|papers?|texts?)'
_BROAD = re.compile(rf'''\b(summar\w+|overview|big\ picture|key\ (?:ideas?|points?|takeaways?)|main\ (?:ideas?|points?|topics?|themes?)
    |in\ common|(?:each|every|both|all)\ (?:of\ )?(?:the\ |my\ |these\ )?(?:\w+\ )?{_FILES}
    |(?:key|main|most\ important)\ (?:rules?|requirements?|facts?|findings?)\b.*\b{_FILES})\b''', re.IGNORECASE | re.VERBOSE)
_CONTRASTS = re.compile(r'\b(?:compar\w+|contrast|differences?|differ|similarit\w+)\b', re.IGNORECASE)
_ANY_FILE = re.compile(rf'\b{_FILES}\b', re.IGNORECASE)
# "In my documents" says where to look. It does not ask about the documents themselves.
_WHERE = re.compile(rf'\b(?:in|from|within|according\ to)\ (?:any\ of\ )?(?:my|the|these|those|our)\ (?:\w+\ )?{_FILES}\b', re.IGNORECASE | re.VERBOSE)
# What is left after these words is the subject of a question. A question with no subject is about the files as a whole.
_NO_SUBJECT = frozenset('''document file doc pdf paper text bill plan note report policy contract agreement
two three four between compare comparison contrast difference differ similarity say describe content contain'''.split())
_COMPARATIVE = re.compile(r'\b(?:which|more|less|higher|lower|larger|smaller|bigger|longer|shorter|earlier|later|cheaper|greater|than)\b', re.IGNORECASE)
_REFERS_BACK = re.compile(r"\b(it|its|that|this|those|these|they|them|their|he|she|his|her|one|ones|same|there)\b", re.IGNORECASE)
_CONTINUES = re.compile(r"^\s*(and|but|so|also|then|what about|how about|why|ok|okay)\b", re.IGNORECASE)
# Words that appear in many file names and in many questions, so they do not identify a document.
_GENERIC_NAME_WORDS = frozenset('''document documents file files doc docs pdf docx txt report notes note paper final draft copy
version business plan project policy guide handbook course outline scan new old untitled data research first second third
last next main sample example test week month year'''.split())


@dataclass(frozen=True)
class Passage:
    key: str
    document_id: str
    name: str
    page: int
    chunk: int
    text: str


@dataclass(frozen=True)
class Candidate:
    passage: Passage
    score: float
    similarity: float | None = None
    vector_rank: int | None = None
    keyword_rank: int | None = None
    keyword_share: float = 0.0


@dataclass(frozen=True)
class QuestionPlan:
    question: str
    search_text: str
    broad: bool
    mentioned: tuple[str, ...]
    used_history: bool
    compares: bool = False
    asked: tuple[str, ...] = ()


def _stem(word: str) -> str:
    word = re.sub(r"['’]s$", '', word)
    if len(word) > 4 and word.endswith('ies'):
        return word[:-3] + 'y'
    if len(word) > 3 and word.endswith('s') and not word.endswith(('ss', 'us', 'is')):
        return word[:-1]
    return word


def tokens(text: str) -> list[str]:
    """Lowercase search terms. Amounts such as 412.75 and names such as B&W stay in one piece."""
    found = (match.group().lower() for match in _TOKEN.finditer(text))
    return [_stem(word) for word in found if word not in _STOPWORDS]


class KeywordIndex:
    """BM25 over one user's passages, built from Chroma so there is no second copy to keep in sync."""

    def __init__(self, passages: list[Passage]):
        self.passages = tuple(passages)
        counts = [Counter(tokens(p.text)) for p in self.passages]
        self._lengths = [sum(count.values()) for count in counts]
        self._average = (sum(self._lengths) / len(counts) if counts else 0) or 1
        postings = defaultdict(list)
        for position, count in enumerate(counts):
            for term, frequency in count.items():
                postings[term].append((position, frequency))
        self._postings = dict(postings)

    def search(self, query: str, document_ids: set[str], limit: int) -> list[tuple[Passage, float]]:
        """Return passages with the share of the question they match, from 0 to 1, best BM25 score first."""
        scores, matched, asked = defaultdict(float), defaultdict(float), 0.0
        total = len(self.passages)
        for term in set(tokens(query)):
            matches = self._postings.get(term, ())
            rarity = math.log(1 + (total - len(matches) + 0.5) / (len(matches) + 0.5))
            asked += rarity
            for position, frequency in matches:
                if self.passages[position].document_id not in document_ids:
                    continue
                length = 1 - BM25_B + BM25_B * self._lengths[position] / self._average
                scores[position] += rarity * frequency * (BM25_K1 + 1) / (frequency + BM25_K1 * length)
                matched[position] += rarity
        ranked = sorted(scores, key=lambda position: (-scores[position], position))[:limit]
        return [(self.passages[position], matched[position] / asked) for position in ranked]


def fuse(rankings: list[dict[str, float]]) -> dict[str, float]:
    """Weighted reciprocal rank fusion. Each ranking maps a passage to its weight, best first.

    Keyword hits are weighted by how much of the question they match. Otherwise a passage that shares
    only common words such as "first" and "time" would count as much as a true match in meaning.
    """
    scores = defaultdict(float)
    for ranking in rankings:
        for rank, (key, weight) in enumerate(ranking.items(), 1):
            scores[key] += weight / (FUSION_K + rank)
    return dict(scores)


def _stem_of(name: str) -> str:
    return re.sub(r'\.\w{2,4}$', '', name)


def _spoken(text: str) -> str:
    """The way people write a file name in a sentence: "course outline" for course-outline.pdf."""
    return re.sub(r'[_\-\s]+', ' ', _stem_of(text)).lower().strip()


def name_words(name: str) -> set[str]:
    """The words of a file name that set it apart, such as "skylark" and "phone"."""
    return {t for t in tokens(re.sub(r'[_\-]+', ' ', _stem_of(name)))
            if len(t) > 2 and t not in _GENERIC_NAME_WORDS and not t.isdigit()}


def _mentioned_documents(question: str, documents: dict[str, str]) -> tuple[str, ...]:
    asked = set(tokens(question))
    matched: dict[str, set[str]] = {}
    for document_id, name in documents.items():
        words = name_words(name) & asked
        if words or _stem_of(name).lower() in question.lower():
            matched[document_id] = words
    # "The Skylark phone bill" also matches a power bill through "bill", but the longer match shows which one is meant.
    return tuple(d for d, words in matched.items() if not any(words < other for other in matched.values()))


def _clearly_named(question: str, documents: dict[str, str]) -> tuple[str, ...]:
    """Documents the question is surely about: two words of the name, a capitalised one, or the whole name.

    "The pass mark in every course" shares one plain word with course-outline.pdf, which proves nothing.
    """
    capitalised = {t for word in re.findall(r'(?<=\s)[A-Z]\w+', question) for t in tokens(word)}
    shared = {d: name_words(documents[d]) & set(tokens(question)) for d in _mentioned_documents(question, documents)}
    whole = [d for d, name in documents.items() if _spoken(name) in _spoken(question)]
    return tuple(dict.fromkeys([*whole, *(d for d, words in shared.items() if len(words) > 1 or words & capitalised)]))


def _is_follow_up(question: str) -> bool:
    terms = tokens(question)
    if _CONTINUES.search(question) and len(terms) <= FOLLOW_UP_MAX_TERMS:
        return True
    return bool(_REFERS_BACK.search(question)) and len(terms) <= FOLLOW_UP_MAX_TERMS or not terms


def _is_broad(question: str, mentioned: tuple[str, ...]) -> bool:
    """Whether the question is about the documents as a whole, so that each of them needs a place.

    "Compare these files" is. "The difference between mitosis and meiosis" and "the late fee in my documents" are not.
    """
    if _BROAD.search(question):
        return True
    subject = set(tokens(question)) - _NO_SUBJECT
    if _CONTRASTS.search(question):
        return len(mentioned) > 1 or not subject or bool(_ANY_FILE.search(_WHERE.sub('', question)))
    return not subject and bool(_ANY_FILE.search(question))


def plan_question(question: str, history: list[dict], documents: dict[str, str]) -> QuestionPlan:
    """Decide what to search for before searching. Uses rules, not a model call, so it costs no time."""
    previous = [m['content'] for m in history if m['role'] == 'user'][-1:]
    mentioned = _mentioned_documents(question, documents)
    broad = _is_broad(question, mentioned)
    used_history = bool(previous) and not broad and _is_follow_up(question)
    search_text = '\n'.join([*previous, question]) if used_history else question
    return QuestionPlan(question=question, search_text=search_text[-MAX_SEARCH_CHARS:], broad=broad,
                        mentioned=mentioned, used_history=used_history,
                        compares=len(mentioned) > 1 and not broad and bool(_COMPARATIVE.search(question)),
                        asked=() if broad else _clearly_named(question, documents) or (
                            _clearly_named(previous[0], documents) if used_history else ()))


def _round_robin(candidates: list[Candidate], limit: int) -> list[Candidate]:
    by_document = defaultdict(list)
    for item in candidates:
        by_document[item.passage.document_id].append(item)
    chosen = []
    depth = 0
    while len(chosen) < limit and any(depth < len(items) for items in by_document.values()):
        for items in by_document.values():
            if depth < len(items) and len(chosen) < limit:
                chosen.append(items[depth])
        depth += 1
    return chosen


def _reserve(own: list[Candidate], places: int) -> list[Candidate]:
    """The best passages of one named document. With two places, one is its opening, where totals and titles are."""
    opening = [c for c in own[places - 1:] if c.passage.chunk == 1]
    return [*own[:places - 1], *opening] if places > 1 and opening else own[:places]


def choose(candidates: list[Candidate], plan: QuestionPlan, limit: int) -> list[Candidate]:
    """Pick the passages the model will read.

    A broad question takes turns between documents. A focused question takes the best passages, but a
    document named in the question always keeps at least one place.
    """
    ranked = sorted(candidates, key=lambda c: (-c.score, c.passage.key))
    named = [c for c in ranked if c.passage.document_id in plan.mentioned]
    if plan.broad:
        pool = named if len(plan.mentioned) > 1 else ranked
        return _round_robin(pool, limit)
    # File names can match a question by accident, so named documents share the places but never take the top one.
    each = max(1, min(NAMED_PLACES, (limit - 1) // max(1, len(plan.mentioned))))
    own = [[c for c in named if c.passage.document_id == d] for d in plan.mentioned]
    # One named document needs its best passages. Two are usually being compared, so their openings matter.
    reserved = [c for items in own for c in (_reserve(items, each) if len(own) > 1 else items[:each])][:limit - 1]
    others = [c for c in ranked if c not in reserved][:limit - len(reserved)]
    return sorted([*reserved, *others], key=lambda c: (-c.score, c.passage.key))
