"""The streaming endpoints, page view, privacy scrubbing, and rate-limit identity."""
import io
import json
import sqlite3
import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from starlette.requests import Request
from app import chats, config, db, main, originals, rag, security

HEADERS = {'X-ScholarDesk': '1'}


class StreamingEngine:
    """Yields the same events as the real engine, using the first passage of the selected documents."""

    def __init__(self):
        self.data, self.closed, self.fail = {}, False, False

    def add(self, user_id, chunks, document_id):
        self.data[document_id] = chunks

    def delete(self, user_id, document_id):
        self.data.pop(document_id)

    def stream(self, user_id, question, document_ids, history):
        if self.fail:
            raise RuntimeError('secret path C:/host')
        chunk = self.data[document_ids[0]][0]
        source = {'number': 1, **chunk.metadata, 'text': chunk.page_content, 'cited': True}
        trace = {'rows': [{'document_id': d, 'name': 'n'} for d in document_ids], 'left_out': [], 'times': {'search': 1}}
        yield {'type': 'sources', 'sources': [source], 'trace': trace}
        try:
            yield {'type': 'token', 'text': 'It closes at 8 PM.'}
            claim = {'start': 0, 'end': 18, 'status': 'supported', 'reason': 'ok', 'source': 1, 'quote': chunk.page_content,
                     'score': 1, 'document_id': chunk.metadata['document_id']}
            yield {'type': 'done', 'answer': 'It closes at 8 PM. [1]', 'sources': [source], 'claims': [claim], 'trace': trace}
        finally:
            self.closed = True


@pytest.fixture
def client(tmp_path, monkeypatch):
    for module in (db, config, originals):
        monkeypatch.setattr(module, 'DATA', tmp_path, raising=False)
    monkeypatch.setattr(main, 'engine', StreamingEngine())
    security._buckets.clear()
    with TestClient(main.app, headers=HEADERS) as test_client:
        test_client.post('/api/register', json={'username': 'student_a', 'password': 'College-password-42'})
        yield test_client


def upload(client, name='notes.txt', content=b'The library closes at 8 PM on weekdays.'):
    response = client.post('/api/documents', files={'file': (name, content)})
    assert response.status_code in (200, 201), response.text
    return response.json()['id']


def pdf(text='The deposit is 200 credits.'):
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    canvas.drawString(72, 700, text)
    canvas.save()
    return buffer.getvalue()


def events(response):
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


def test_answer_is_streamed_saved_and_returned_with_its_evidence(client):
    upload(client)
    received = events(client.post('/api/ask/stream', json={'question': 'When does it close?'}))
    assert [e['type'] for e in received] == ['sources', 'token', 'done']
    saved = client.get('/api/chats/' + received[-1]['chat_id']).json()
    assert [m['role'] for m in saved] == ['user', 'assistant']
    assert saved[1]['claims'][0]['status'] == 'supported' and saved[1]['trace']['times'] == {'search': 1}
    assert not rag.model_lock.locked()


def test_a_failed_answer_hides_details_saves_nothing_and_frees_the_model(client):
    upload(client)
    main.engine.fail = True
    received = events(client.post('/api/ask/stream', json={'question': 'When?'}))
    assert received[-1]['type'] == 'error' and 'C:/host' not in json.dumps(received)
    assert client.get('/api/chats').json() == [] and not rag.model_lock.locked()


def test_waiting_readers_see_their_place_and_then_a_busy_message(client, monkeypatch):
    upload(client)
    monkeypatch.setattr(config, 'QUEUE_SECONDS', 0.8)
    with rag.model_lock:
        received = events(client.post('/api/ask/stream', json={'question': 'When?'}))
    assert received[0] == {'type': 'queued', 'place': 1} and received[-1]['type'] == 'error'


def test_a_chat_deleted_while_the_answer_is_written_is_not_recreated(client, monkeypatch):
    upload(client)
    chat_id = events(client.post('/api/ask/stream', json={'question': 'When?'}))[-1]['chat_id']
    original = main.engine.stream

    def delete_midway(*args):
        with db.connection() as connection:
            connection.execute('DELETE FROM chats WHERE id=?', (chat_id,))
        yield from original(*args)

    monkeypatch.setattr(main.engine, 'stream', delete_midway)
    assert events(client.post('/api/ask/stream', json={'question': 'And?', 'chat_id': chat_id}))[-1]['type'] == 'error'
    assert client.get('/api/chats').json() == []


def test_deleting_a_document_removes_its_text_from_every_saved_field(client):
    document_id = upload(client)
    chat_id = events(client.post('/api/ask/stream', json={'question': 'When?'}))[-1]['chat_id']
    assert client.delete('/api/documents/' + document_id).status_code == 200
    answer = client.get('/api/chats/' + chat_id).json()[1]
    assert answer['sources'] == [] and answer['trace']['rows'] == []
    assert answer['claims'][0]['quote'] == '' and answer['claims'][0]['source'] is None
    assert document_id not in json.dumps(answer) and 'on weekdays' not in json.dumps(answer)


def test_pdf_pages_can_be_viewed_and_searched_by_their_owner_only(client):
    document_id = upload(client, 'bill.pdf', pdf())
    assert client.get('/api/documents').json()[0]['viewable'] is True
    page = client.get(f'/api/documents/{document_id}/pages/1')
    assert page.headers['content-type'] == 'image/png' and page.content[:4] == b'\x89PNG'
    found = client.post(f'/api/documents/{document_id}/locate', json={'page': 1, 'quote': 'The deposit is 200 credits.'}).json()
    assert found['pages'] == 1 and found['boxes']
    assert client.get(f'/api/documents/{document_id}/pages/9').status_code == 404
    client.post('/api/logout')
    assert client.get(f'/api/documents/{document_id}/pages/1').status_code == 401
    client.post('/api/register', json={'username': 'student_b', 'password': 'College-password-42'})
    assert client.get(f'/api/documents/{document_id}/pages/1').status_code == 404
    assert client.post(f'/api/documents/{document_id}/locate', json={'page': 1, 'quote': 'x'}).status_code == 404


def test_deleting_a_pdf_removes_the_stored_file(client, tmp_path):
    document_id = upload(client, 'bill.pdf', pdf())
    assert len(list(tmp_path.rglob('*.pdf'))) == 1
    client.delete('/api/documents/' + document_id)
    assert list(tmp_path.rglob('*.pdf')) == []


def test_text_files_have_no_page_view(client):
    document_id = upload(client)
    assert client.get('/api/documents').json()[0]['viewable'] is False
    assert client.get(f'/api/documents/{document_id}/pages/1').status_code == 404


def test_compare_and_study_refuse_documents_that_are_not_yours(client):
    mine = upload(client)
    assert client.post('/api/compare', json={'document_ids': [mine, 'someone-elses']}).status_code == 404
    assert client.post('/api/compare', json={'document_ids': [mine, mine]}).status_code == 400
    assert client.post('/api/compare', json={'document_ids': [mine]}).status_code == 422
    assert client.post('/api/study', json={'document_ids': ['someone-elses']}).status_code == 404
    assert client.post('/api/study', json={'count': 500}).status_code == 422


def test_new_endpoints_need_a_session_and_the_write_header(client):
    client.post('/api/logout')
    for path in ('/api/ask/stream', '/api/compare', '/api/study'):
        assert client.post(path, json={'question': 'x', 'document_ids': ['a', 'b']}).status_code == 401
    assert client.get('/api/quality').status_code == 401
    assert client.post('/api/study', json={}, headers={'X-ScholarDesk': ''}).status_code == 403


def test_quality_report_is_served_when_it_exists(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'QUALITY_REPORT', tmp_path / 'results.json')
    assert client.get('/api/quality').status_code == 404
    (tmp_path / 'results.json').write_text('{"set": "test"}', encoding='utf-8')
    assert client.get('/api/quality').json() == {'set': 'test'}


def test_a_first_version_database_keeps_its_chats_and_gains_the_new_columns(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DATA', tmp_path)
    db.initialize()
    with sqlite3.connect(tmp_path / 'scholardesk.sqlite3') as old:
        old.execute('ALTER TABLE messages DROP COLUMN claims')
        old.execute('ALTER TABLE messages DROP COLUMN trace')
        old.execute("INSERT INTO users(id,username,password) VALUES('u','u','x')")
        old.execute("INSERT INTO chats(id,user_id,title) VALUES('c','u','t')")
        old.execute("INSERT INTO messages(chat_id,role,content) VALUES('c','user','hi')")
    db.initialize()
    with db.connection() as connection:
        assert chats.messages(connection, 'c')[0]['claims'] == []


def visitor(headers, peer='127.0.0.1'):
    return Request({'type': 'http', 'client': (peer, 1), 'headers': [(k.encode(), v.encode()) for k, v in headers.items()]})


@pytest.mark.parametrize('tunnel, headers, peer, expected', [
    ('ngrok', {'x-forwarded-for': '6.6.6.6, 9.9.9.9'}, '127.0.0.1', '9.9.9.9'),
    ('ngrok', {'cf-connecting-ip': '6.6.6.6'}, '127.0.0.1', '127.0.0.1'),
    ('cloudflare', {'cf-connecting-ip': '9.9.9.9', 'x-forwarded-for': '6.6.6.6'}, '127.0.0.1', '9.9.9.9'),
    ('', {'x-forwarded-for': '6.6.6.6', 'cf-connecting-ip': '6.6.6.6'}, '127.0.0.1', '127.0.0.1'),
    ('ngrok', {'x-forwarded-for': '6.6.6.6'}, '10.0.0.7', '10.0.0.7')])
def test_only_the_tunnel_in_use_can_name_the_visitor(monkeypatch, tunnel, headers, peer, expected):
    monkeypatch.setattr(security, 'TUNNEL', tunnel)
    assert security.client_key(visitor(headers, peer)) == expected


def test_sample_documents_are_added_once_and_replaced_if_deleted(client):
    assert client.post('/api/samples').json() == {'added': 5}
    documents = client.get('/api/documents').json()
    assert len(documents) == 5 and all(d['status'] == 'ready' for d in documents)
    assert client.post('/api/samples').json() == {'added': 0}
    client.delete('/api/documents/' + documents[0]['id'])
    assert client.post('/api/samples').json() == {'added': 1}
