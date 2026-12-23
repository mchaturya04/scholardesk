"""Simple sums in an answer are checked by code, because the result itself is in no document."""
import pytest
from app.grounding import annotate
from app.sums import direction_holds, settle, worked_out

BILLS = 'The phone bill is 285.44 credits. The power bill is 86.45 credits. Payment is due on 9 June and 2 July.'


@pytest.mark.parametrize('statement, expected', [
    ('The difference is 198.99 credits.', '285.44 − 86.45 = 198.99'),
    ('Together they come to 371.89 credits.', '86.45 + 285.44 = 371.89'),
    ('The difference is 200 credits.', None),
    ('The difference is 7 credits.', None),
    ('The late fee is 198.99 credits.', None)])
def test_only_a_correct_sum_of_two_amounts_in_the_same_unit_counts(statement, expected):
    assert worked_out(statement, BILLS) == expected


def test_a_correct_difference_is_marked_as_worked_out():
    sources = [{'number': 1, 'document_id': 'd', 'name': 'bills.txt', 'page': 0, 'chunk': 1, 'text': BILLS}]
    _, claims = annotate('The phone bill is 285.44 credits [1].\nThe power bill is 86.45 credits [1].\nThe difference is 198.99 credits.', sources)

    assert [c['status'] for c in claims] == ['supported'] * 3
    assert '285.44 − 86.45 = 198.99' in claims[2]['reason']


def test_a_sum_built_on_an_unsupported_amount_stays_flagged():
    sources = [{'number': 1, 'document_id': 'd', 'name': 'bills.txt', 'page': 0, 'chunk': 1, 'text': BILLS}]
    _, claims = annotate('The phone bill is 300.44 credits.\nThe power bill is 86.45 credits.\nThe difference is 213.99 credits.', sources)

    assert claims[2]['status'] == 'unsupported'


def test_a_correct_sum_never_vouches_for_which_side_is_larger():
    sources = [{'number': 1, 'document_id': 'd', 'name': 'bills.txt', 'page': 0, 'chunk': 1, 'text': BILLS}]
    _, claims = annotate('The phone bill is 285.44 credits [1].\nThe power bill is 86.45 credits [1].\nOne of them is higher by 198.99 credits.', sources)

    assert claims[2]['status'] == 'check'
    assert 'which one is larger' in claims[2]['reason']


FILES = [{'number': 1, 'document_id': 'a', 'name': 'skylark.pdf', 'page': 1, 'chunk': 1, 'text': 'Skylark Mobile bill. Total due: 285.44 credits.'},
         {'number': 2, 'document_id': 'b', 'name': 'riverlight.pdf', 'page': 1, 'chunk': 1, 'text': 'Riverlight Energy bill. Total due: 86.45 credits.'}]
BULLETS = '- Skylark Mobile bill: 285.44 credits [1]\n- Riverlight Energy bill: 86.45 credits [2]\n'


def test_the_closing_comparison_is_calculated_instead_of_guessed():
    closing = 'The Riverlight Energy bill is higher by 198.99 credits.'

    assert settle(BULLETS + closing, FILES) == BULLETS + '\nThe difference is 198.99 credits, and the larger amount is in skylark.pdf.'
    assert settle(BULLETS + closing, []) == BULLETS + '\nThe difference is 198.99 credits, and the larger amount is the one for Skylark Mobile bill.'


def test_a_bullet_without_a_citation_is_matched_to_the_file_it_names():
    uncited = '- The total for the Skylark bill is 285.44 credits.\n- The total for the Riverlight bill is 86.45 credits.\n'

    assert settle(uncited + 'Hard to say.', FILES).endswith('larger amount is in skylark.pdf.')


def test_labels_that_fit_both_documents_are_told_apart_by_the_cited_file():
    vague = '- Total due: 285.44 credits [1]\n- Total amount due: 86.45 credits [2]\n'

    assert settle(vague + 'Hard to say.', FILES).endswith('larger amount is in skylark.pdf.')
    assert direction_holds('The Riverlight bill is higher.', vague, FILES) is False


@pytest.mark.parametrize('text', [
    'The bill is 5 credits [1].', '- A bill: 5 credits [1]\n- A term: 5 days [2]\nThey differ.', '- One: 5 credits\n- Two: 5 credits\nThey match.',
    '- One: 5 credits, then 9 credits\n- Two: 6 credits\nHard to say.', '- One: 1 credits\n- Two: 2 credits\n- Three: 3 credits\nThree wins.'])
def test_anything_but_two_clear_amounts_is_left_alone(text):
    assert settle(text, FILES) == text


@pytest.mark.parametrize('statement, holds', [
    ('The Skylark bill is higher.', True), ('The Riverlight bill is higher.', False), ('The Riverlight bill is cheaper.', True),
    ('One is higher.', None), ('Skylark is higher and Riverlight is lower.', None)])
def test_direction_is_read_from_the_two_amounts(statement, holds):
    assert direction_holds(statement, BULLETS, FILES) is holds


def test_a_calculated_comparison_passes_the_check_and_a_wrong_one_is_called_out():
    _, right = annotate(settle(BULLETS + 'Riverlight is higher.', FILES), FILES)
    _, wrong = annotate(BULLETS + 'The Riverlight Energy bill is higher by 198.99 credits.', FILES)

    assert [c['status'] for c in right] == ['supported'] * 3
    assert wrong[2]['status'] == 'unsupported' and 'opposite' in wrong[2]['reason']
