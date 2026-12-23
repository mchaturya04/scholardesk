"""API isolation and failure tests use a deterministic engine; no paid API or model needed."""
import io
import json
import threading
import pytest
from docx import Document
from pypdf import PdfWriter
from fastapi.testclient import TestClient
from app import main, db, config, rag
from app.grounding import tidy_answer

HEADERS = {'X-ScholarDesk': '1'}

class DeterministicEngine:
    def __init__(self):
        self.data = {}
        self.fail = False
    def add(self, user_id, chunks, document_id):
        if self.fail:
            raise RuntimeError('Simulated unavailable model')
        self.data[(user_id, document_id)] = chunks
    def delete(self, user_id, document_id):
        self.data.pop((user_id, document_id), None)
    def answer(self, user_id, question, document_ids, history):
        chunks = [c for d in document_ids for c in self.data.get((user_id, d), [])]
        if not chunks:
            return 'No supporting information.', []
        doc = chunks[0]
        return doc.page_content + ' [1]', [{'number': 1, **doc.metadata, 'text': doc.page_content, 'cited': True}]

@pytest.fixture
def environment(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DATA', tmp_path)
    monkeypatch.setattr(config, 'DATA', tmp_path)
    monkeypatch.setattr(main, 'engine', DeterministicEngine())
    from app import security
    security._buckets.clear()
    with TestClient(main.app, headers=HEADERS) as client:
        yield client, tmp_path

def register(client, name='student_a'):
    response = client.post('/api/register', json={'username': name, 'password': 'College-password-42'})
    assert response.status_code == 201, response.text
    return response

def upload(client, name='notes.txt', content=b'The library closes at 8 PM on weekdays.'):
    return client.post('/api/documents', files={'file': (name, content)})

def test_auth_sessions_and_logout(environment):
    client, _ = environment
    assert client.get('/api/documents').status_code == 401
    response = register(client)
    assert 'HttpOnly' in response.headers['set-cookie']
    assert 'SameSite=lax' in response.headers['set-cookie']
    assert client.get('/api/me').json()['username'] == 'student_a'
    client.post('/api/logout')
    assert client.get('/api/me').status_code == 401
    assert client.post('/api/login', json={'username': 'student_a', 'password': 'wrong-password'}).status_code == 401
    assert client.post('/api/login', json={'username': 'STUDENT_A', 'password': 'College-password-42'}).status_code == 200

def test_two_users_cannot_access_each_others_data(environment):
    client, _ = environment
    register(client)
    document_id = upload(client).json()['id']
    result = client.post('/api/ask', json={'question': 'When does the library close?'}).json()
    chat_id = result['chat_id']
    assert '8 PM' in result['answer']
    client.post('/api/logout')
    register(client, 'student_b')
    assert client.get('/api/documents').json() == []
    assert client.get('/api/chats').json() == []
    assert client.get('/api/chats/' + chat_id).status_code == 404
    assert client.delete('/api/chats/' + chat_id).status_code == 404
    assert client.delete('/api/documents/' + document_id).status_code == 404
    assert client.post('/api/ask', json={'question': 'Read private notes', 'document_ids': [document_id]}).status_code == 404
    own_id = upload(client, content=b'The cafeteria closes at 5 PM.').json()['id']
    assert client.post('/api/ask', json={'question': 'Continue', 'chat_id': chat_id, 'document_ids': [own_id]}).status_code == 404
    answer = client.post('/api/ask', json={'question': 'When does it close?'}).json()
    assert '5 PM' in answer['answer'] and '8 PM' not in answer['answer']

def test_documents_validation_and_deletion(environment):
    client, _ = environment
    register(client)
    assert upload(client, 'program.exe').status_code == 400
    assert upload(client, content=b'').status_code == 413
    assert upload(client, content=b'\x00\x00').status_code == 400
    first = upload(client).json()
    assert upload(client).status_code == 409
    chat = client.post('/api/ask', json={'question': 'Closing time?'}).json()
    assert client.delete('/api/documents/' + first['id']).status_code == 200
    assert client.get('/api/documents').json() == []
    saved = client.get('/api/chats/' + chat['chat_id']).json()
    assert saved[-1]['sources'] == []
    assert client.post('/api/ask', json={'question': 'Closing time?'}).status_code == 400
    assert client.delete('/api/chats/' + chat['chat_id']).status_code == 200
    assert client.get('/api/chats/' + chat['chat_id']).status_code == 404

def test_failed_index_can_be_removed_and_retried(environment):
    client, _ = environment
    register(client)
    main.engine.fail = True
    assert upload(client).status_code == 503
    failed = client.get('/api/documents').json()[0]
    assert failed['status'] == 'failed'
    assert client.delete('/api/documents/' + failed['id']).status_code == 200
    main.engine.fail = False
    assert upload(client).status_code == 201

def test_csrf_origin_and_headers(environment):
    client, _ = environment
    body = {'username': 'student', 'password': 'Long-password-42'}
    assert client.post('/api/register', json=body, headers={'Origin': 'https://evil.example'}).status_code == 403
    with TestClient(main.app) as other:
        assert other.post('/api/register', json=body).status_code == 403
    response = client.get('/')
    assert response.status_code == 200
    assert response.headers['x-frame-options'] == 'DENY'
    assert "script-src 'self'" in response.headers['content-security-policy']
    assert client.post('/api/logout', content=iter([b'']), headers={'Transfer-Encoding':'chunked'}).status_code == 200
    assert client.post('/api/logout', content=iter([b'x' * 65537]), headers={'Transfer-Encoding':'chunked'}).status_code == 413

def test_busy_model_and_blank_questions(environment, monkeypatch):
    client, _ = environment
    monkeypatch.setattr(config, 'MODEL_WAIT_SECONDS', 0.1)
    register(client)
    upload(client)
    with rag.model_lock:
        assert client.post('/api/ask', json={'question': 'Closing time?'}).status_code == 503
    assert client.post('/api/ask', json={'question': '   '}).status_code == 400

def test_word_tables_and_pdf_extraction(environment):
    client, _ = environment
    register(client)
    document = Document()
    document.add_paragraph('Student handbook')
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = 'Library'
    table.cell(0, 1).text = '8 PM'
    content = io.BytesIO(); document.save(content)
    assert upload(client, 'handbook.docx', content.getvalue()).status_code == 201
    result = client.post('/api/ask', json={'question': 'When does the library close?'}).json()
    assert '8 PM' in result['answer']
    pdf = PdfWriter(); pdf.add_blank_page(width=600, height=800)
    content = io.BytesIO(); pdf.write(content)
    assert upload(client, 'scan.pdf', content.getvalue()).status_code == 400

def test_sqlite_persistence_and_interrupted_index(environment):
    client, path = environment
    register(client)
    upload(client)
    with db.connection() as connection:
        connection.execute("UPDATE documents SET status='indexing'")
    db.initialize()
    assert client.get('/api/documents').json()[0]['status'] == 'failed'
    assert (path / 'scholardesk.sqlite3').exists()

def test_real_chroma_filters_and_persists(tmp_path, monkeypatch):
    import chromadb
    from langchain_core.embeddings import Embeddings
    from langchain_core.documents import Document as Chunk
    from langchain_core.messages import AIMessage
    class VocabularyEmbeddings(Embeddings):
        def embed_documents(self, texts):
            return [self.embed_query(text) for text in texts]
        def embed_query(self, text):
            words = text.lower().split()
            return [float(words.count(word)) for word in ('library', 'cafeteria', 'hours', 'secret')]
    class CitationModel:
        def invoke(self, messages):
            return AIMessage(content='Library hours are 8 PM [1]. Bad reference [99].')
    engine = rag.Engine.__new__(rag.Engine)
    engine.client = chromadb.PersistentClient(path=str(tmp_path / 'vectors'))
    engine.embeddings = VocabularyEmbeddings()
    engine.model = CitationModel()
    engine.add('alice', [Chunk(page_content='library hours 8 PM', metadata={'document_id': 'doc_a', 'name': 'a.txt', 'page': 0, 'chunk': 1})], 'doc_a')
    engine.add('bob', [Chunk(page_content='secret cafeteria hours 5 PM', metadata={'document_id': 'doc_b', 'name': 'b.txt', 'page': 0, 'chunk': 1})], 'doc_b')
    answer, sources = engine.answer('alice', 'library hours', ['doc_a'], [])
    assert '[99]' not in answer
    assert sources[0]['text'] == 'library hours 8 PM'
    assert engine.store('alice')._collection.count() == 1
    second = chromadb.PersistentClient(path=str(tmp_path / 'vectors'))
    assert second.get_collection('user_alice').count() == 1
    assert engine.answer('alice', 'secret', ['doc_b'], [])[1] == []
    engine.delete('alice', 'doc_a')
    assert engine.store('alice')._collection.count() == 0
    assert engine.store('bob')._collection.count() == 1

def test_question_waits_for_its_turn(environment):
    client, _ = environment
    register(client)
    upload(client)
    rag.model_lock.acquire()
    threading.Timer(0.3, rag.model_lock.release).start()
    assert client.post('/api/ask', json={'question': 'Closing time?'}).status_code == 200
    assert not rag.model_lock.locked()

@pytest.mark.parametrize('header', ['x-forwarded-for', 'cf-connecting-ip'])
def test_tunnel_visitors_have_separate_limits(monkeypatch, header):
    from starlette.requests import Request
    from app.security import client_key
    def key(*values, peer='127.0.0.1', name=header):
        return client_key(Request({'type': 'http', 'client': (peer, 1), 'headers': [(name.encode(), v.encode()) for v in values]}))
    monkeypatch.setattr(config, 'CLIENT_IP_HEADER', header)
    assert key('203.0.113.1') != key('203.0.113.2')
    # A visitor cannot choose their own key by sending the header first, or by using another tunnel's header.
    assert key('6.6.6.6, 203.0.113.1') == key('6.6.6.6', '203.0.113.1') == '203.0.113.1'
    assert key('6.6.6.6', name='x-other-ip') == key() == '127.0.0.1'
    assert key('6.6.6.6', peer='198.51.100.9') == '198.51.100.9'
    monkeypatch.setattr(config, 'CLIENT_IP_HEADER', '')
    assert key('6.6.6.6') == '127.0.0.1'

def test_a_class_on_one_network_can_register(environment):
    client, _ = environment
    for number in range(30):
        register(client, f'student_{number}')

@pytest.mark.parametrize('answer,expected', [
    ('Open [1].', 'Open [1].'), ('Open [1, 2].', 'Open [1][2].'), ('Open [1 and 2].', 'Open [1][2].'),
    ('Open [1 & 2].', 'Open [1][2].'),
    ('Open [1, 9].', 'Open [1].'), ('Open [9].', 'Open.'), ('Open [see 1].', 'Open [see 1].')])
def test_grouped_citations(answer, expected):
    assert tidy_answer(answer, {1, 2}) == expected

def test_nomic_task_prefixes():
    sent = []
    class Client:
        def embed(self, model, texts, **kwargs):
            sent.extend(texts)
            return {'embeddings': [[0.0] for _ in texts]}
    ollama = rag.OllamaEmbeddings(model='nomic-embed-text')
    ollama._client = Client()
    embeddings = rag.TaskEmbeddings(ollama, 'nomic-embed-text')
    embeddings.embed_documents(['a', 'b'])
    embeddings.embed_query('c')
    assert sent == ['search_document: a', 'search_document: b', 'search_query: c']

def test_documents_set_aside_for_upload_again_come_back(environment):
    """An earlier version asked for these to be uploaded again. Their passages are still stored, and are rebuilt when used."""
    client, _ = environment
    register(client)
    upload(client)
    with db.connection() as connection:
        connection.execute("UPDATE documents SET status='failed',error='Search was upgraded. Delete and upload again.'")
    with TestClient(main.app):
        document = client.get('/api/documents').json()[0]
    assert document['status'] == 'ready' and not document['error']
