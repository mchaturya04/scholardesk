import hashlib
import json
import logging
import re
import sqlite3
import threading
import uuid
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import config, rag
from .db import connection, initialize
from .security import current_user, client_key, hasher, limit, set_session, verify

logger = logging.getLogger('scholardesk')
engine = None

@asynccontextmanager
async def lifespan(app):
    global engine
    initialize()
    with connection() as db:
        previous = db.execute("SELECT value FROM settings WHERE key='embedding_model'").fetchone()
        if previous and previous['value'] != config.EMBED_MODEL:
            raise RuntimeError('EMBED_MODEL differs from the stored index. Restore the previous value or use a new DATA_DIR.')
        db.execute("INSERT OR IGNORE INTO settings VALUES('embedding_model',?)", (config.EMBED_MODEL,))
        # Vectors made with and without task prefixes are not comparable, so older documents need re-uploading.
        stored = db.execute("SELECT value FROM settings WHERE key='embedding_format'").fetchone()
        if (stored['value'] if stored else 'plain') != rag.EMBEDDING_FORMAT:
            db.execute("UPDATE documents SET status='failed',error='Search was upgraded. Delete and upload again.' WHERE status='ready'")
        db.execute("INSERT OR REPLACE INTO settings VALUES('embedding_format',?)", (rag.EMBEDDING_FORMAT,))
    if engine is None:
        engine = rag.Engine()
    yield

app = FastAPI(title='ScholarDesk', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

class BoundedBody:
    """Bound both fixed-length and chunked proxy requests before parsing their bodies."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] not in ('POST', 'PUT', 'PATCH', 'DELETE'):
            return await self.app(scope, receive, send)
        maximum = config.MAX_UPLOAD + 1024 * 1024 if scope['path'] == '/api/documents' else 64 * 1024
        body = bytearray()
        while True:
            message = await receive()
            if message['type'] == 'http.disconnect':
                return
            body.extend(message.get('body', b''))
            if len(body) > maximum:
                response = JSONResponse({'detail': 'Request body is too large.'}, status_code=413)
                return await response(scope, receive, send)
            if not message.get('more_body', False):
                break
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {'type': 'http.request', 'body': bytes(body), 'more_body': False}
            return await receive()
        await self.app(scope, replay, send)

@app.middleware('http')
async def safeguards(request: Request, call_next):
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        if request.headers.get('x-scholardesk') != '1':
            return JSONResponse({'detail': 'Missing application request header.'}, status_code=403)
        origin = request.headers.get('origin')
        if origin and (origin == 'null' or urlsplit(origin).netloc.lower() != request.headers.get('host', '').lower()):
            return JSONResponse({'detail': 'Cross-origin requests are not allowed.'}, status_code=403)
        try:
            length = int(request.headers.get('content-length', '0'))
        except ValueError:
            return JSONResponse({'detail': 'Invalid request size.'}, status_code=400)
        if length < 0 or length > config.MAX_UPLOAD + 1024 * 1024:
            return JSONResponse({'detail': 'Request too large. Maximum document size is 10 MB.'}, status_code=413)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    response.headers['Cache-Control'] = 'no-store'
    return response

app.add_middleware(BoundedBody)

class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r'^[a-zA-Z0-9_]+$')
    password: str = Field(min_length=10, max_length=128)

class Question(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    chat_id: str | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=config.MAX_DOCS)

# Each waiting request holds a server thread, so the queue is bounded to keep the rest of the app responsive.
model_queue = threading.BoundedSemaphore(config.MAX_WAITING)

@contextmanager
def model_job():
    busy = HTTPException(503, 'The local AI is helping other users. Please try again shortly.', headers={'Retry-After': '10'})
    if not model_queue.acquire(blocking=False):
        raise busy
    try:
        acquired = rag.model_lock.acquire(timeout=config.MODEL_WAIT_SECONDS)
    finally:
        model_queue.release()
    if not acquired:
        raise busy
    try:
        yield
    finally:
        rag.model_lock.release()

@app.get('/api/health')
def health():
    return {'status': 'ok', 'registration_open': config.REGISTRATION_OPEN}

@app.post('/api/register', status_code=201)
def register(body: Credentials, request: Request, response: Response):
    # Classmates on one campus network share an address, so per-address limits must fit a whole class.
    limit('register:' + client_key(request), 60, 3600)
    if not config.REGISTRATION_OPEN:
        raise HTTPException(403, 'New account registration is closed for this demo.')
    username = body.username.lower()
    user_id = str(uuid.uuid4())
    # Hash outside the database transaction to keep SQLite writes short.
    password_hash = hasher.hash(body.password)
    try:
        with connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT COUNT(*) FROM users').fetchone()[0] >= config.MAX_USERS:
                raise HTTPException(409, 'This demo has reached its account limit.')
            db.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)', (user_id, username, password_hash))
    except sqlite3.IntegrityError:
        raise HTTPException(409, 'That username is already taken.')
    set_session(response, user_id)
    return {'id': user_id, 'username': username}

@app.post('/api/login')
def login(body: Credentials, request: Request, response: Response):
    limit('login:' + client_key(request), 60, 300)
    limit('login-user:' + body.username.lower(), 20, 300)
    with connection() as db:
        user = db.execute('SELECT * FROM users WHERE username=?', (body.username.lower(),)).fetchone()
    if not verify(body.password, user['password'] if user else None):
        raise HTTPException(401, 'Incorrect username or password.')
    set_session(response, user['id'])
    return {'id': user['id'], 'username': user['username']}

@app.post('/api/logout')
def logout(request: Request, response: Response):
    token = request.cookies.get('scholardesk_session', '')
    with connection() as db:
        db.execute('DELETE FROM sessions WHERE token=?', (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie('scholardesk_session', path='/')
    return {'ok': True}

@app.get('/api/me')
def me(user=Depends(current_user)):
    return {**user, 'chat_model': config.CHAT_MODEL, 'embedding_model': config.EMBED_MODEL}

@app.get('/api/status')
def status(user=Depends(current_user)):
    return {**rag.readiness(), 'busy': rag.model_lock.locked(), 'chat_model': config.CHAT_MODEL}

@app.get('/api/documents')
def documents(user=Depends(current_user)):
    with connection() as db:
        return [dict(row) for row in db.execute('''SELECT id,name,size,pages,chunks,status,error,created
                    FROM documents WHERE user_id=? ORDER BY created DESC,id''', (user['id'],))]

@app.post('/api/documents', status_code=201)
def upload(file: UploadFile = File(...), user=Depends(current_user)):
    limit('upload:' + user['id'], 12, 3600)
    name = (file.filename or 'document').replace('\\', '/').rsplit('/', 1)[-1][:160]
    suffix = Path(name).suffix.lower()
    if suffix not in ('.pdf', '.docx', '.txt'):
        raise HTTPException(400, 'Supported formats: PDF, Word (.docx), and UTF-8 text (.txt).')
    content = file.file.read(config.MAX_UPLOAD + 1)
    if not content or len(content) > config.MAX_UPLOAD:
        raise HTTPException(413, 'Upload a nonempty file no larger than 10 MB.')
    digest = hashlib.sha256(content).hexdigest()
    with model_job():
        with connection() as db:
            if db.execute('SELECT COUNT(*) FROM documents WHERE user_id=?', (user['id'],)).fetchone()[0] >= config.MAX_DOCS:
                raise HTTPException(409, 'Your library is full (30 documents). Delete a document first.')
            if db.execute('SELECT 1 FROM documents WHERE user_id=? AND digest=?', (user['id'], digest)).fetchone():
                raise HTTPException(409, 'This document is already in your library. Delete its entry to upload again.')
        try:
            pages = rag.extract(content, suffix)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except Exception:
            raise HTTPException(400, 'The file could not be read. Check that it is a valid, unencrypted document.')
        document_id = str(uuid.uuid4())
        chunks = rag.chunks_for(pages, document_id, name)
        with connection() as db:
            db.execute('''INSERT INTO documents(id,user_id,name,digest,size,pages,chunks,status)
                        VALUES(?,?,?,?,?,?,?,'indexing')''',
                       (document_id, user['id'], name, digest, len(content), len(pages) if suffix == '.pdf' else 0, len(chunks)))
        try:
            engine.add(user['id'], chunks, document_id)
        except Exception:
            logger.exception('Document indexing failed')
            with connection() as db:
                db.execute("UPDATE documents SET status='failed',error=? WHERE id=?", (
                    'Indexing failed. Check Ollama and the embedding model on the host, then delete and upload again.', document_id))
            raise HTTPException(503, 'Indexing failed. The failed entry can be deleted and uploaded again after Ollama is ready.')
        with connection() as db:
            db.execute("UPDATE documents SET status='ready' WHERE id=?", (document_id,))
    return {'id': document_id, 'name': name, 'chunks': len(chunks), 'status': 'ready'}

@app.delete('/api/documents/{document_id}')
def delete_document(document_id: str, user=Depends(current_user)):
    with model_job():
        with connection() as db:
            doc = db.execute('SELECT id FROM documents WHERE id=? AND user_id=?', (document_id, user['id'])).fetchone()
        if not doc:
            raise HTTPException(404, 'Document not found.')
        engine.delete(user['id'], document_id)
        with connection() as db:
            db.execute('DELETE FROM documents WHERE id=? AND user_id=?', (document_id, user['id']))
            # Stored source excerpts must not retain deleted document text.
            rows = db.execute('''SELECT messages.id,messages.sources FROM messages JOIN chats ON chats.id=messages.chat_id
                               WHERE chats.user_id=?''', (user['id'],)).fetchall()
            for row in rows:
                sources = [s for s in json.loads(row['sources']) if s['document_id'] != document_id]
                db.execute('UPDATE messages SET sources=? WHERE id=?', (json.dumps(sources), row['id']))
    return {'ok': True, 'message': 'Document removed. Past generated chat answers remain until you delete those chats.'}

@app.get('/api/chats')
def chats(user=Depends(current_user)):
    with connection() as db:
        return [dict(row) for row in db.execute('SELECT id,title,created FROM chats WHERE user_id=? ORDER BY created DESC,id', (user['id'],))]

@app.get('/api/chats/{chat_id}')
def chat(chat_id: str, user=Depends(current_user)):
    with connection() as db:
        if not db.execute('SELECT 1 FROM chats WHERE id=? AND user_id=?', (chat_id, user['id'])).fetchone():
            raise HTTPException(404, 'Conversation not found.')
        return [{**dict(row), 'sources': json.loads(row['sources'])} for row in
                db.execute('SELECT id,role,content,sources,created FROM messages WHERE chat_id=? ORDER BY id', (chat_id,))]

@app.delete('/api/chats/{chat_id}')
def delete_chat(chat_id: str, user=Depends(current_user)):
    with model_job(), connection() as db:
        if not db.execute('DELETE FROM chats WHERE id=? AND user_id=?', (chat_id, user['id'])).rowcount:
            raise HTTPException(404, 'Conversation not found.')
    return {'ok': True}

@app.post('/api/ask')
def ask(body: Question, user=Depends(current_user)):
    question = body.question.strip()
    if not question:
        raise HTTPException(400, 'Enter a question first.')
    limit('ask:' + user['id'], 15, 300)
    with model_job():
        with connection() as db:
            ready = {r['id'] for r in db.execute("SELECT id FROM documents WHERE user_id=? AND status='ready'", (user['id'],))}
            selected = list(dict.fromkeys(body.document_ids)) if body.document_ids else sorted(ready)
            if not selected:
                raise HTTPException(400, 'Upload a document before asking a question.')
            if not set(selected) <= ready:
                raise HTTPException(404, 'One or more selected documents are unavailable.')
            if body.chat_id:
                if not db.execute('SELECT 1 FROM chats WHERE id=? AND user_id=?', (body.chat_id, user['id'])).fetchone():
                    raise HTTPException(404, 'Conversation not found.')
                history = [dict(row) for row in db.execute('SELECT role,content FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT 6', (body.chat_id,))][::-1]
                if db.execute('SELECT COUNT(*) FROM messages WHERE chat_id=?', (body.chat_id,)).fetchone()[0] >= 200:
                    raise HTTPException(409, 'This conversation is full. Start a new chat.')
            else:
                history = []
                if db.execute('SELECT COUNT(*) FROM chats WHERE user_id=?', (user['id'],)).fetchone()[0] >= 100:
                    raise HTTPException(409, 'Delete an old conversation before starting another (100 maximum).')
        try:
            answer, sources = engine.answer(user['id'], question, selected, history)
        except Exception:
            logger.exception('Answer generation failed')
            raise HTTPException(503, 'The local AI could not answer. Check Ollama on the host and try again. Your question has not been saved.')
        chat_id = body.chat_id or str(uuid.uuid4())
        with connection() as db:
            if not body.chat_id:
                db.execute('INSERT INTO chats(id,user_id,title) VALUES(?,?,?)', (chat_id, user['id'], question[:70]))
            db.execute("INSERT INTO messages(chat_id,role,content) VALUES(?,'user',?)", (chat_id, question))
            db.execute("INSERT INTO messages(chat_id,role,content,sources) VALUES(?,'assistant',?,?)", (chat_id, answer, json.dumps(sources)))
        return {'chat_id': chat_id, 'answer': answer, 'sources': sources}

@app.get('/')
def index():
    return FileResponse(config.ROOT / 'static' / 'index.html')

app.mount('/static', StaticFiles(directory=config.ROOT / 'static'), name='static')
