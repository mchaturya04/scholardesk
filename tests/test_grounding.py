"""Sentence-level evidence checks. These run without a model: meaning similarity is optional."""
import pytest
from app.grounding import annotate, check_statement, is_repeating, split_statements, summarize, tidy_answer

HANDBOOK = ('The campus library is open from 8 AM to 8 PM on weekdays and from 10 AM to 4 PM on Saturdays. '
            'It is closed on Sundays.\nStudents may borrow up to five books for fourteen days.')
OUTLINE = 'The final project is worth 40 percent of the overall grade.\nThe written examination is worth 35 percent.'


def source(number, text, name='campus-handbook.txt', document_id='doc'):
    return {'number': number, 'text': text, 'name': name, 'document_id': f'{document_id}{number}', 'page': 0, 'chunk': 1}


SOURCES = [source(1, HANDBOOK), source(2, OUTLINE, 'course-outline.pdf')]


def statements(text):
    return [text[start:end] for start, end in split_statements(text)]


def test_statements_split_on_sentences_and_bullets_but_not_on_abbreviations_or_decimals():
    text = 'The total is $412.75. It closes at 8 p.m. on weekdays.\n- First point [1]\n- Second point. [2]'
    assert statements(text) == ['The total is $412.75.', 'It closes at 8 p.m. on weekdays.', 'First point [1]', 'Second point. [2]']


def test_a_title_before_a_name_does_not_end_a_sentence():
    assert statements('Report it to Dr. Helena Marsh [1]. Prof. Lee decides.') == ['Report it to Dr. Helena Marsh [1].', 'Prof. Lee decides.']


def test_headings_and_lead_ins_are_not_statements():
    assert statements('## Key ideas\nHere are the main points:\n- The library opens at 8 AM.') == ['The library opens at 8 AM.']


def test_a_correct_statement_is_supported_and_points_at_the_exact_sentence():
    result = check_statement('The library is closed on Sundays.', SOURCES)
    assert (result.status, result.source) == ('supported', 1)
    assert 'closed on Sundays' in result.quote
    assert result.quote in HANDBOOK


def test_a_wrong_number_is_caught_and_explained():
    result = check_statement('The library is open until 9 PM on weekdays.', SOURCES)
    assert result.status == 'unsupported'
    assert '9' in result.reason


def test_number_words_and_digits_are_the_same_number():
    assert check_statement('Students can borrow up to 5 books for 14 days.', SOURCES).status == 'supported'


def test_a_name_that_is_not_in_any_source_is_caught():
    result = check_statement('The written examination is run by Professor Alvarez.', SOURCES)
    assert result.status == 'unsupported'
    assert 'Alvarez' in result.reason


def test_a_flipped_negation_is_not_marked_as_supported():
    result = check_statement('The library is not closed on Sundays.', SOURCES)
    assert result.status == 'check'


def test_an_invented_statement_is_unsupported():
    assert check_statement('Parking permits are sold at the front gate.', SOURCES).status == 'unsupported'


def test_saying_that_something_is_missing_is_its_own_status():
    assert check_statement('I cannot find the scholarship amount in the documents.', SOURCES).status == 'absent'


def test_annotate_adds_a_missing_citation_and_offsets_match_the_final_text():
    answer, claims = annotate('The final project is worth 40 percent.', SOURCES)
    assert answer == 'The final project is worth 40 percent [2].'
    assert answer[claims[0]['start']:claims[0]['end']] == answer


def test_annotate_replaces_a_citation_that_points_at_the_wrong_source():
    answer, claims = annotate('The written examination is worth 35 percent [1].', SOURCES)
    assert '[2]' in answer and '[1]' not in answer
    assert claims[0]['source'] == 2


def test_annotate_does_not_repeat_the_same_citation_on_one_line():
    answer, _ = annotate('The final project is worth 40 percent. The written examination is worth 35 percent [2].', SOURCES)
    assert answer.count('[2]') == 1


def test_offsets_are_counted_the_way_a_browser_counts_them():
    answer, claims = annotate('📚 Books are fun to talk about: yes.\nThe library is closed on Sundays.', SOURCES)
    encoded = answer.encode('utf-16-le')
    last = claims[-1]
    assert encoded[last['start'] * 2:last['end'] * 2].decode('utf-16-le').startswith('The library is closed')


def test_unsupported_statements_do_not_receive_a_citation():
    answer, claims = annotate('Parking permits are sold at the front gate.', SOURCES)
    assert '[' not in answer and claims[0]['source'] is None


def test_meaning_similarity_can_support_a_paraphrase():
    def embed(texts):
        return [[1.0, 0.0] if ('borrow' in t or 'loan' in t) else [0.0, 1.0] for t in texts]
    sentence = 'Loans last fourteen days.'
    assert check_statement(sentence, SOURCES, embed).status != 'unsupported'


def test_tidy_answer_normalises_citation_styles_and_drops_invalid_ones():
    assert tidy_answer('Open late [1, 2]. See [Source 2] and [9].', {1, 2}) == 'Open late [1][2]. See [2] and.'


def test_a_range_of_citations_is_written_out_but_other_ranges_stay():
    assert tidy_answer('Open late [1-3]. Valid for [2020-2021].', {1, 2, 3}) == 'Open late [1][2][3]. Valid for [2020-2021].'
    assert tidy_answer('- The gate closes at 10 PM.\n[1-2]', {1, 2}) == '- The gate closes at 10 PM. [1][2]'


def test_tidy_answer_turns_star_and_plus_bullets_into_one_style():
    assert tidy_answer('* One\n  + Two\n• Three', set()) == '- One\n  - Two\n- Three'


def test_summary_counts_only_checkable_statements():
    _, claims = annotate('The library is closed on Sundays. Parking permits are sold at the front gate. '
                         'I cannot find the fee in the documents.', SOURCES)
    assert summarize(claims) == {'supported': 1, 'check': 0, 'unsupported': 1, 'total': 2}


def test_each_text_is_embedded_once_per_answer():
    seen = []

    def embed(texts):
        seen.extend(texts)
        return [[1.0, 0.0]] * len(texts)

    annotate('Reopening requires a small fee. Closing demands nothing whatsoever. Reopening requires a small fee.', SOURCES, embed)
    assert seen and len(seen) == len(set(seen))


def test_an_embedding_failure_keeps_the_answer_and_asks_only_once():
    calls = []

    def broken(texts):
        calls.append(texts)
        raise ConnectionError('the embedding model went away')

    text, claims = annotate('Reopening requires a small fee. Closing demands nothing whatsoever.', SOURCES, broken)
    assert text.startswith('Reopening') and len(claims) == 2 and len(calls) == 1


def test_saying_there_is_no_such_information_counts_as_absent():
    assert check_statement('There is no salary information in the documents.', SOURCES).status == 'absent'


def test_quote_leaves_out_lines_that_only_repeat_the_document_name():
    bill = {'number': 1, 'document_id': 'd1', 'name': 'skylark-phone-bill.pdf', 'page': 1,
            'text': 'Account number: SK-88. Bill date: 9 June 2026.\nSummary\nTotal due: 285.44 credits. Payment is due on 2 July 2026.'}

    verdict = check_statement('The Skylark phone bill is 285.44 credits [1].', [bill], judge=lambda passage, claim: 0.9)

    assert verdict.status == 'supported'
    assert verdict.quote == 'Total due: 285.44 credits.'


def test_the_judge_reads_one_passage_at_a_time():
    files = [source(1, 'The Skylark bill is due on 2 July.', 'skylark.pdf'), source(2, 'A late fee of 5 credits is added.', 'riverlight.pdf')]
    seen = []

    check_statement('The Skylark bill is due on 2 July with a late fee.', files, judge=lambda passage, claim: seen.append(passage) or 0.05)

    assert seen == [files[0]['text']]


def test_a_model_stuck_in_a_loop_is_noticed_at_the_first_repeated_line():
    once = '- 3 credits - one wash [2]\n- 25 credits - fine [2]\n'

    assert not is_repeating(once)
    assert not is_repeating(once + '- 3 credits - one')
    assert is_repeating(once + '- 3 credits - one wash [1]\n')


def test_repeated_lines_are_dropped_but_blank_lines_and_short_labels_stay():
    text = '- The fee is 5 credits. [1]\n\n- The fee is 5 credits. [2]\n\nYes\nYes'

    assert tidy_answer(text, {1, 2}) == '- The fee is 5 credits. [1]\n\n\nYes\nYes'


def test_a_citation_alone_on_a_line_joins_the_sentence_above_once():
    assert tidy_answer('- The gate closes at 10 PM [1].\n[1]\n- Guests leave by 7 PM.\n[2]', {1, 2}) == '- The gate closes at 10 PM [1].\n- Guests leave by 7 PM. [2]'


ROWS = 'Line Plan Data used Credits\nLine 1: 555-0101 Unlimited Plus 12.4 GB 71.84\nLine 3: 555-0103 Unlimited Basic 21.1 GB 51.04\nAll charges are in credits.'
GATE = 'The main gate closes at 10:30 PM from Sunday to Thursday and at 11:30 PM on Friday and Saturday.'


@pytest.mark.parametrize('text, statement, status', [
    (ROWS, 'Line 1: 555-0101, Unlimited Plus, 12.4 GB, 71.84 credits [1]', 'supported'),
    (ROWS, 'Line 3: 555-0103, Unlimited Basic, 21.1 GB, 71.84 credits [1]', 'check'),
    (GATE, 'The main gate closes at 10:30 PM on Friday and Saturday.', 'check'),
    ('BrightCart pays a courier. The courier takes 15 percent of each sale.', 'BrightCart takes 15 percent of each sale.', 'check')])
def test_a_row_copied_from_the_source_needs_no_judge_but_mixed_up_facts_do(text, statement, status):
    assert check_statement(statement, [source(1, text)], judge=lambda passage, claim: 0.01).status == status


@pytest.mark.parametrize('line, statement, status', [
    ('Guests may not cook in the study room.', 'Guests may cook in the study room.', 'check'),
    ('Guests may cook in the study room.', 'Guests may not cook in the study room.', 'check'),
    ('Pets are not allowed, and every guest must sign the visitor book before 9 PM.', 'Every guest must sign the visitor book before 9 PM.', 'supported'),
    ('Guests may not cook in the study room.', 'Guests may not cook in the study room.', 'supported'),
])
def test_a_dropped_or_added_not_is_never_green_even_if_the_judge_agrees(line, statement, status):
    assert check_statement(statement, [source(1, line)], judge=lambda passage, claim: 0.99).status == status


def test_a_copied_line_with_a_different_last_word_goes_to_the_judge():
    text = 'All designs made at the studio belong to the company. Tell the designer about any problem.'
    assert check_statement('All designs made at the studio belong to the designer.', [source(1, text)], judge=lambda passage, claim: 0.01).status == 'check'


RENT = [source(1, 'The monthly rent is 400 credits. The rent does not include electricity.\nThe price includes breakfast.', 'hostel-rules.txt')]


@pytest.mark.parametrize('statement', ['The rent does not include electricity [1].', 'Electricity is not included.'])
def test_a_negative_fact_from_the_source_is_checked_like_any_other(statement):
    result = check_statement(statement, RENT)
    assert result.source == 1 and 'does not include electricity' in result.quote


def test_a_negative_fact_copied_from_the_source_is_supported():
    assert check_statement('The rent does not include electricity.', RENT).status == 'supported'


def test_a_false_negative_is_not_mistaken_for_missing_information():
    assert check_statement('The price does not include breakfast.', RENT).status == 'check'


def test_missing_information_stays_absent_next_to_a_negative_fact():
    for statement in ('The deposit amount is not provided.', 'The documents do not mention the electricity supplier.'):
        assert check_statement(statement, RENT).status == 'absent'
