"""Comparison tables and quiz questions, with a scripted model in place of Llama."""
import random
from types import SimpleNamespace
import pytest
from app.compare import clean_aspects, compare
from app.retrieval import Passage
from app.study import is_well_formed, make_cards, pick_facts

HOSTEL = 'A resident who wants to move out gives 30 days of written notice to the hostel office. The deposit is 200 credits and is returned later.'
INTERN = 'Either side can end the agreement with 14 days of written notice. The intern receives 900 credits per month on the last working day.'


def passage(document_id, text, chunk=1):
    return Passage(f'{document_id}_{chunk}', document_id, f'{document_id}.txt', 0, chunk, text)


class ScriptedEngine:
    """Returns prepared model replies in order and records the prompts it was given."""

    def __init__(self, replies, passages, judge=None):
        self.replies, self._passages, self.judge, self.prompts = list(replies), passages, judge, []
        self.embeddings = SimpleNamespace(embed_documents=lambda texts: [[1.0, 0.0]] * len(texts))

    def passages(self, user_id, document_ids):
        return [p for d in document_ids for p in self._passages if p.document_id == d]

    def closest(self, user_id, text, document_id, limit):
        return self.passages(user_id, [document_id])[:limit]

    def structured(self, schema, rules, text, length):
        self.prompts.append(text)
        return self.replies.pop(0)


LIBRARY = [passage('hostel', HOSTEL), passage('intern', INTERN)]


def test_comparison_fills_each_column_with_evidence_from_its_own_document():
    engine = ScriptedEngine([{'aspect_1': '30 days of written notice'}, {'aspect_1': '14 days of written notice'}], LIBRARY)
    events = list(compare(engine, 'u', ['hostel', 'intern'], ['notice period']))
    assert [e['type'] for e in events] == ['aspects', 'column', 'column', 'done']
    assert events[0]['aspects'] == ['Notice period']
    left, right = events[1]['cells'][0], events[2]['cells'][0]
    assert left['status'] == right['status'] == 'supported'
    assert left['source']['document_id'] == 'hostel' and '30 days' in left['source']['quote']
    assert INTERN not in engine.prompts[0]


def test_a_cell_with_a_wrong_number_is_flagged():
    engine = ScriptedEngine([{'aspect_1': '45 days of written notice'}], LIBRARY)
    cell = list(compare(engine, 'u', ['hostel'], ['Notice']))[1]['cells'][0]
    assert cell['status'] == 'unsupported' and '45' in cell['reason']


def test_not_stated_and_missing_cells_are_shown_as_absent():
    engine = ScriptedEngine([{'aspect_1': 'Not stated.'}], LIBRARY)
    cells = list(compare(engine, 'u', ['hostel'], ['Pets', 'Parking']))[1]['cells']
    assert [c['status'] for c in cells] == ['absent', 'absent']


def test_a_cell_may_say_what_a_document_excludes():
    library = [passage('hostel', 'The rent does not include electricity. The deposit is 200 credits.')]
    engine = ScriptedEngine([{'aspect_1': 'The rent does not include electricity.'}], library)
    cell = list(compare(engine, 'u', ['hostel'], ['Electricity']))[1]['cells'][0]
    assert (cell['text'], cell['status']) == ('The rent does not include electricity.', 'supported')


def test_the_model_suggests_aspects_when_none_are_given():
    engine = ScriptedEngine([{'aspects': ['cost', 'Cost', 'notice period']}, {'aspect_1': 'Not stated', 'aspect_2': 'Not stated'}], LIBRARY)
    assert next(compare(engine, 'u', ['hostel'], []))['aspects'] == ['Cost', 'Notice period']


def test_aspects_are_trimmed_and_limited():
    assert clean_aspects(['  a  b ', '', 'x' * 200, *'cdefgh'])[0] == 'A b'
    assert len(clean_aspects(list('abcdefghij'))) == 6


DRAFT = {'question': 'How many days of notice does a hostel resident give?', 'answer': '30 days', 'wrong': ['7 days', '14 days', '60 days']}


def test_a_good_question_keeps_the_right_answer_after_shuffling():
    events = list(make_cards(ScriptedEngine([DRAFT], LIBRARY), 'u', ['hostel'], 1, random.Random(1)))
    card = events[0]
    assert card['type'] == 'card' and card['options'][card['answer']] == '30 days'
    assert '30 days' in card['source']['quote']
    assert events[-1] == {'type': 'done', 'made': 1, 'rejected': 0}


def test_a_question_the_source_does_not_back_is_thrown_away():
    engine = ScriptedEngine([DRAFT, DRAFT], LIBRARY, judge=lambda text, claim: 0.01)
    assert list(make_cards(engine, 'u', ['hostel'], 1))[-1] == {'type': 'done', 'made': 0, 'rejected': 2}
    assert engine.replies == []


def test_a_question_with_two_right_answers_is_thrown_away():
    engine = ScriptedEngine([DRAFT, DRAFT], LIBRARY, judge=lambda text, claim: 0.9)
    assert list(make_cards(engine, 'u', ['hostel'], 1))[-1]['made'] == 0


@pytest.mark.parametrize('change', [
    {'question': 'No question mark'}, {'question': 'What does the passage say?'}, {'answer': ''}, {'answer': 'x' * 200},
    {'question': 'Is it 30 days?'}])
def test_badly_formed_questions_are_rejected(change):
    assert is_well_formed(DRAFT) and not is_well_formed({**DRAFT, **change})


def test_a_wrong_option_that_could_be_right_is_dropped_and_the_question_kept():
    engine = ScriptedEngine([{**DRAFT, 'wrong': ['30 days.', '7 days', '14 days', '60 days']}], LIBRARY,
                            judge=lambda text, claim: 0.9 if claim.endswith(('30 days', '14 days')) else 0.01)
    card = next(make_cards(engine, 'u', ['hostel'], 1))
    assert sorted(card['options']) == ['30 days', '60 days', '7 days']


def test_an_answer_letter_inside_a_question_word_is_not_a_giveaway():
    assert is_well_formed({'question': 'What is the highest grade in a supplementary exam?', 'answer': 'C', 'wrong': ['A', 'B', 'D']})


def test_every_attempt_asks_about_a_different_sentence():
    engine = ScriptedEngine([DRAFT] * 2, LIBRARY, judge=lambda text, claim: 0.01)
    list(make_cards(engine, 'u', ['hostel'], 2))
    asked = {prompt.split('FACT:')[1] for prompt in engine.prompts}
    assert len(asked) == len(engine.prompts) == 2


def test_questions_take_turns_between_documents_and_skip_tiny_passages():
    pool = [*(passage('long', HOSTEL, n) for n in range(1, 6)), passage('short', INTERN), passage('tiny', 'Too short.')]
    order = [passage for passage, fact in pick_facts(pool, random.Random(3))]
    assert {p.document_id for p in order[:2]} == {'long', 'short'}
    assert 'tiny' not in {p.document_id for p in order}


def test_an_empty_library_makes_no_questions():
    assert list(make_cards(ScriptedEngine([], []), 'u', ['x'], 3)) == [{'type': 'done', 'made': 0, 'rejected': 0}]
