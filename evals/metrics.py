"""Scoring rules. Each one is a plain text comparison, so a result can be checked by hand."""
import re

DECLINES = re.compile(r"""\b(?:(?:can(?:not|['’]t)|could(?:\ not|n['’]t)|unable\ to)\ (?:be\ )?(?:find|found|locate|determine|answer)
    |(?:is|are|was|were)(?:\ not|n['’]t)\ (?:explicitly\ |directly\ )?(?:mentioned|specified|provided|stated|found|available|included|given)
    |no\ (?:\w+\ )?(?:information|mention|details?)
    |(?:do(?:es)?|did)(?:\ not|n['’]t)\ (?:explicitly\ |directly\ )?(?:mention|specify|state|provide|contain|include|say|give|list))\b""",
                      re.IGNORECASE | re.VERBOSE)


def flat(text: str) -> str:
    return re.sub(r'\s+', ' ', text).lower()


def evidence_found(evidence: list[dict], sources: list[dict]) -> list[bool]:
    return [any(s['name'] == e['document'] and flat(e['text']) in flat(s['text']) for s in sources) for e in evidence]


def has_facts(answer: str, facts: list[list[str]]) -> bool:
    """Every fact group needs one of its accepted wordings, matched on word edges."""
    text = flat(answer)
    return all(any(re.search(r'(?<!\w)' + re.escape(option.lower()), text) for option in group) for group in facts)


def declines(answer: str) -> bool:
    return bool(DECLINES.search(answer))


def is_correct(question: dict, answer: str) -> bool:
    return has_facts(answer, question['facts']) if question['evidence'] else declines(answer)


def share(values: list[bool]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def middle(values: list[float]) -> float | None:
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else None
