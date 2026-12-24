"""Question planning, BM25 keyword search, rank fusion, and document coverage. No model needed."""
import pytest
from app.prompts import question_prompt
from app.retrieval import (Candidate, KeywordIndex, Passage, QuestionPlan, choose, fuse, plan_question, tokens)

DOCS = {'bill': 'B&W.pdf', 'plan': 'Brightcart business plan.docx', 'notes': 'biology-notes.txt'}


def passage(document_id, chunk, text):
    return Passage(key=f'{document_id}_{chunk}', document_id=document_id, name=DOCS[document_id],
                   page=0, chunk=chunk, text=text)


def candidate(document_id, chunk, score):
    return Candidate(passage=passage(document_id, chunk, f'text {chunk}'), score=score)


def test_tokens_keep_amounts_and_names_whole():
    assert '412.75' in tokens('The total is $412.75.')
    assert 'b&w' in tokens('My B&W bill')
    assert tokens('The of and') == []


def test_tokens_match_plural_and_singular_words():
    assert tokens('deadlines') == tokens('deadline')
    assert tokens('policies') == tokens('policy')


def test_keyword_search_finds_an_exact_term_and_respects_the_document_filter():
    index = KeywordIndex([passage('bill', 1, 'Total due is 412.75 on 9 May.'),
                          passage('plan', 1, 'Brightcart helps small shops win disputes.'),
                          passage('notes', 1, 'Cells divide by mitosis.')])
    assert [p.key for p, _ in index.search('Brightcart disputes', {'bill', 'plan', 'notes'}, 5)] == ['plan_1']
    assert index.search('Brightcart', {'bill'}, 5) == []
    assert index.search('the of', {'bill', 'plan'}, 5) == []


def test_keyword_search_on_an_empty_library_returns_nothing():
    assert KeywordIndex([]).search('anything', {'bill'}, 5) == []


def test_fusion_rewards_agreement_between_both_searches():
    scores = fuse([{'a': 1, 'b': 1, 'c': 1}, {'c': 1, 'a': 1, 'd': 1}])
    assert max(scores, key=scores.get) == 'a'
    assert scores['c'] > scores['b']
    assert scores['d'] > 0


def test_a_keyword_hit_on_common_words_only_cannot_outrank_a_match_in_meaning():
    index = KeywordIndex([passage('notes', n, f'The first time you sign in, step {n}.') for n in range(1, 6)]
                         + [passage('plan', 1, 'The first offence gives a zero for that exam.')])
    hits = index.search('caught cheating for the first time', {'notes', 'plan'}, 5)
    assert all(share < 0.5 for _, share in hits)
    scores = fuse([{'plan_1': 1.0, 'other': 1.0}, {p.key: share for p, share in hits if p.key != 'plan_1'}])
    assert max(scores, key=scores.get) == 'plan_1'


@pytest.mark.parametrize('question', [
    'Summarize the key ideas in my documents.',
    'What do these two files have in common?',
    'Compare the bill and the plan',
    'What is the difference between them?',
    'Give me an overview of each document',
    'What are these documents about?',
    'What are the differences in these documents?',
    'How do these files differ on notice periods?',
    'What are the main requirements or rules in these documents?'])
def test_broad_questions_ask_for_every_document(question):
    assert plan_question(question, [], DOCS).broad


@pytest.mark.parametrize('question', [
    'What is the total amount due?', 'When does the library close?', 'Who approves the final dataset?',
    'What is the difference between mitosis and meiosis?', 'Compare supervised and unsupervised learning.',
    'What is the late fee in my documents?', 'What is the difference between RAM and ROM in my documents?'])
def test_specific_questions_stay_focused(question):
    assert not plan_question(question, [], DOCS).broad


def test_documents_named_in_the_question_are_recognised():
    plan = plan_question('What is the B&W bill about, and what is the Brightcart document about?', [], DOCS)
    assert set(plan.mentioned) == {'bill', 'plan'}
    assert plan_question('When is payment due?', [], DOCS).mentioned == ()


def test_generic_words_in_a_file_name_do_not_count_as_a_mention():
    assert plan_question('What is our business goal?', [], DOCS).mentioned == ()


def test_follow_up_questions_borrow_the_previous_question():
    history = [{'role': 'user', 'content': 'What is the total amount due?'},
               {'role': 'assistant', 'content': '$412.75 [1]'}]
    follow_up = plan_question('And when is it due?', history, DOCS)
    assert follow_up.used_history and 'total amount' in follow_up.search_text


def test_a_new_topic_does_not_drag_the_old_question_along():
    history = [{'role': 'user', 'content': 'What is the total amount due?'}]
    fresh = plan_question('Which stages of mitosis are described in the biology notes?', history, DOCS)
    assert not fresh.used_history and 'total amount' not in fresh.search_text


def test_focused_choice_takes_the_best_passages_in_order():
    pool = [candidate('bill', 1, .9), candidate('bill', 2, .8), candidate('plan', 1, .7), candidate('notes', 1, .1)]
    chosen = choose(pool, plan_question('What is due?', [], DOCS), limit=3)
    assert [c.passage.key for c in chosen] == ['bill_1', 'bill_2', 'plan_1']


def test_broad_choice_gives_every_document_a_place():
    pool = [candidate('bill', n, 1 - n / 100) for n in range(1, 9)] + [candidate('plan', 1, .2), candidate('notes', 1, .1)]
    chosen = choose(pool, plan_question('Summarize my documents', [], DOCS), limit=5)
    assert {c.passage.document_id for c in chosen} == {'bill', 'plan', 'notes'}
    assert len(chosen) == 5


def test_named_documents_always_get_a_place_even_in_a_focused_question():
    pool = [candidate('bill', n, 1 - n / 100) for n in range(1, 9)] + [candidate('plan', 1, .01)]
    chosen = choose(pool, plan_question('Does Brightcart mention the due date?', [], DOCS), limit=4)
    assert 'plan' in {c.passage.document_id for c in chosen}
    assert len(chosen) == 4


def test_an_accidental_file_name_match_cannot_push_out_the_best_passage():
    pool = [candidate('notes', 1, .9), *(candidate('bill', n, .5) for n in range(1, 9)), *(candidate('plan', n, .4) for n in range(1, 9))]
    plan = QuestionPlan('q', 'q', broad=False, mentioned=('bill', 'plan'), used_history=False)
    chosen = choose(pool, plan, limit=6)
    assert chosen[0].passage.key == 'notes_1' and len(chosen) == 6
    assert {c.passage.document_id for c in chosen} == {'notes', 'bill', 'plan'}


def test_only_a_broad_question_asks_for_a_remark_on_every_document():
    sources = [{'number': n, 'name': name, 'page': 0, 'text': 'Some text.'} for n, name in enumerate(('a.txt', 'b.txt'), 1)]

    assert 'each one' in question_prompt('What are these about?', sources, [], is_broad=True)
    assert 'each one' not in question_prompt('What is the pass mark?', sources, [])


def test_two_named_documents_each_keep_their_opening_passage():
    """Totals and titles sit on the first page, which often shares few words with a question like 'which bill is higher'."""
    plan = QuestionPlan('q', 'q', broad=False, mentioned=('bill', 'plan'), used_history=False)
    pool = [*(candidate('bill', n, 0.9 - n / 100) for n in range(2, 6)), candidate('bill', 1, 0.1),
            *(candidate('plan', n, 0.8 - n / 100) for n in range(2, 6)), candidate('plan', 1, 0.05), candidate('notes', 1, 0.7)]

    chosen = {(c.passage.document_id, c.passage.chunk) for c in choose(pool, plan, 6)}

    assert {('bill', 1), ('plan', 1), ('bill', 2), ('plan', 2)} <= chosen


@pytest.mark.parametrize('question, compares', [
    ('Which one costs more, the bill or the biology notes?', True), ('Which bill is higher?', False), ('When are the bill and the biology notes due?', False)])
def test_a_comparison_needs_two_named_documents_and_a_comparing_word(question, compares):
    plan = plan_question(question, [], {'a': 'phone-bill.pdf', 'b': 'biology-chart.pdf'})
    assert plan.compares is compares


def test_a_comparison_asks_for_one_figure_from_each_named_document():
    assert 'exactly 2 bullets, one for each of these documents: a.pdf, b.pdf' in question_prompt('q', [], [], compared=('a.pdf', 'b.pdf'))
    assert 'bullets' not in question_prompt('q', [], [])


@pytest.mark.parametrize('question, expected', [
    ('How much is the Skylark phone bill?', ('phone',)), ('Which bill is higher?', ('phone', 'power')),
    ('Compare the Skylark bill with the Riverlight bill', ('phone', 'power'))])
def test_the_document_with_the_longest_name_match_is_the_one_meant(question, expected):
    names = {'phone': 'skylark-phone-bill.pdf', 'power': 'riverlight-power-bill.pdf'}
    assert plan_question(question, [], names).mentioned == expected


@pytest.mark.parametrize('question, expected', [
    ('What is the late fee on the Skylark bill?', ('phone',)),
    ('Does Skylark charge a late fee?', ('phone',)),
    ('What does the course outline say about homework?', ('course',)),
    ('What is the pass mark in every course?', ()),
    ('When is payment due?', ())])
def test_only_a_clearly_named_file_counts_as_the_one_asked_about(question, expected):
    names = {'phone': 'skylark-phone-bill.pdf', 'power': 'riverlight-power-bill.pdf', 'course': 'course-outline.pdf'}
    assert plan_question(question, [], names).asked == expected
