"""Follow a question through the real engine and the real vector store. Only the two models are stand-ins."""
from types import SimpleNamespace
import pytest
from langchain_core.documents import Document
from app import rag
from app.prompts import NOT_FOUND
from app.retrieval import tokens

WORDS = ('bill', 'total', 'skylark', 'riverlight', 'hostel', 'deposit', 'credits', 'gate')
FILES = {'phone': ('skylark-bill.txt', 'Skylark Mobile. The total due is 285.44 credits.'),
         'power': ('riverlight-bill.txt', 'Riverlight Energy. The total due is 86.45 credits.'),
         'hostel': ('hostel-rules.txt', 'The security deposit for the hostel is 200 credits. The gate closes at 10 PM.')}


class CountingEmbeddings:
    """A tiny embedding: how often each known word appears. Close texts share words, unrelated ones share none."""

    def embed_documents(self, texts):
        return [[float(tokens(text).count(tokens(word)[0])) for word in WORDS] + [0.01] for text in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


class ScriptedModel:
    def __init__(self, reply):
        self.reply, self.prompts, self.sent = reply, [], 0

    def stream(self, messages):
        self.prompts.append(messages[-1].content)
        for line in self.reply.splitlines(keepends=True):
            self.sent += 1
            yield SimpleNamespace(content=line)

    def invoke(self, messages):
        self.prompts.append(messages[-1].content)
        return SimpleNamespace(content=self.reply)


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setattr(rag, 'DATA', tmp_path)
    engine = rag.Engine()
    engine.embeddings, engine.judge = CountingEmbeddings(), None
    for document_id, (name, text) in FILES.items():
        engine.add('reader', [Document(page_content=text, metadata={'document_id': document_id, 'name': name, 'page': 0, 'chunk': 1})], document_id)
    return engine


def ask(engine, reply, question, history=()):
    engine.model = ScriptedModel(reply)
    return list(engine.stream('reader', question, list(FILES), list(history)))


def test_a_comparison_ignores_the_models_wrong_winner_and_earlier_talk(engine):
    earlier = [{'role': 'user', 'content': 'What is the deposit?'}, {'role': 'assistant', 'content': 'It is 200 credits.'}]
    reply = '- Skylark total: 285.44 credits\n- Riverlight total: 86.45 credits\nThe Riverlight bill is higher.'

    done = ask(engine, reply, 'Which bill is higher?', earlier)[-1]

    assert done['answer'].endswith('The difference is 198.99 credits, and the larger amount is in skylark-bill.txt.')
    assert done['claims'][-1]['status'] == 'supported'
    assert 'exactly 2 bullets' in engine.model.prompts[0] and 'What is the deposit?' not in engine.model.prompts[0]


def test_other_questions_keep_the_conversation(engine):
    ask(engine, 'It is 200 credits.', 'What is the hostel deposit?', [{'role': 'user', 'content': 'Tell me about the gate'}])

    assert 'Tell me about the gate' in engine.model.prompts[0] and 'exactly' not in engine.model.prompts[0]


def test_a_model_stuck_in_a_loop_is_cut_off(engine):
    events = ask(engine, '- The security deposit is 200 credits.\n' * 50, 'What is the hostel deposit?')

    assert engine.model.sent == 2
    assert events[-1]['answer'].count('deposit') == 1
    assert [e['type'] for e in events] == ['sources', 'token', 'token', 'checking', 'done']


def test_an_unrelated_question_is_answered_without_asking_the_model(engine):
    events = ask(engine, 'Paris.', 'Who won the football cup in France?')

    assert events[-1]['answer'] == NOT_FOUND and not engine.model.prompts
    assert engine.answer('reader', 'Who won the football cup in France?', list(FILES), []) == (NOT_FOUND, [])


def test_an_empty_reply_is_an_error_not_a_blank_answer(engine):
    with pytest.raises(RuntimeError):
        ask(engine, ' ', 'What is the hostel deposit?')


def test_a_deleted_document_can_no_longer_be_found(engine):
    engine.delete('reader', 'hostel')

    assert ask(engine, 'x', 'What is the hostel deposit?')[-1]['answer'] == NOT_FOUND


def test_passages_from_an_older_version_are_re_embedded_once(engine):
    collection = engine.store('reader')._collection
    collection.update(ids=['hostel_0'], embeddings=[[0.0] * 9], metadatas=[{'document_id': 'hostel', 'name': 'hostel-rules.txt', 'page': 0, 'chunk': 1, 'format': 1}])
    engine._indexes.clear()

    sources = engine.search('reader', 'What is the hostel deposit?', list(FILES), []).sources

    assert sources[0]['document_id'] == 'hostel'
    assert collection.get(ids=['hostel_0'])['metadatas'][0]['format'] == rag.INDEX_FORMAT


EARLIER = ({'role': 'user', 'content': 'How much is the Skylark bill?'}, {'role': 'assistant', 'content': 'It is 285.44 credits.'})


@pytest.mark.parametrize('question, reply, history, status', [
    ('How many credits is the total due on the Skylark bill?', 'The total due is 86.45 credits.', (), 'check'),
    ('And how many credits is the total due?', 'The total due is 86.45 credits.', EARLIER, 'check'),
    ('How many credits is the total due on the Skylark bill?', 'The total due is 285.44 credits.', (), 'supported'),
    ('How many credits is the total due on the Skylark bill?', 'The Riverlight total due is 86.45 credits.', (), 'supported'),
    ('What is the total due?', 'The total due is 86.45 credits.', (), 'supported')])
def test_a_true_fact_from_a_file_you_did_not_ask_about_is_not_green(engine, question, reply, history, status):
    claim = ask(engine, reply, question, history)[-1]['claims'][0]

    assert claim['status'] == status
    assert ('riverlight-bill.txt, which is not the file you asked about' in claim['reason']) == (status == 'check')
