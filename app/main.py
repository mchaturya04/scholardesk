import hashlib
import json
import logging
import sqlite3
import uuid
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit
from fastapi import FastAPI, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import chats as saved_chats
from . import config, library, originals, pageview, rag
from .compare import MAX_ASPECT_CHARS, MAX_ASPECTS, MAX_DOCUMENTS, compare
from .db import connection, initialize
from .jobs import ModelBusy
from .security import current_user, client_key, hasher, limit, set_session, verify
from .streaming import event_stream, in_line
from .study import MAX_CARDS, make_cards

logger = logging.getLogger('scholardesk')
engine = None
QUALITY_REPORT = config.ROOT / 'evals' / 'results.json'

@asynccontextmanager
async def lifespan(app):
    global engine
    initialize()
    with connection() as db:
        previous = db.execute("SELECT value FROM settings WHERE key='embedding_model'").fetchone()
        if previous and previous['value'] != config.EMBED_MODEL:
            raise RuntimeError('EMBED_MODEL differs from the stored index. Restore the previous value or use a new DATA_DIR.')
        db.execute("INSERT OR IGNORE INTO settings VALUES('embedding_model',?)", (config.EMBED_MODEL,))
    if engine is None:
        engine = rag.Engine()
        rag.warm_up_in_background(engine)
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
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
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

class Comparison(BaseModel):
    document_ids: list[str] = Field(min_length=2, max_length=MAX_DOCUMENTS)
    aspects: list[Annotated[str, Field(max_length=MAX_ASPECT_CHARS)]] = Field(default_factory=list, max_length=MAX_ASPECTS)

class StudyRequest(BaseModel):
    document_ids: list[str] = Field(default_factory=list, max_length=config.MAX_DOCS)
    count: int = Field(default=5, ge=1, le=MAX_CARDS)

class Quote(BaseModel):
    page: int = Field(ge=1, le=10_000)
    quote: str = Field(default='', max_length=2000)

@contextmanager
def model_job(seconds=0):
    try:
        with rag.model_line.turn(seconds):
            yield
    except ModelBusy:
        raise HTTPException(503, 'The local AI is helping another user. Please try again shortly.', headers={'Retry-After': '10'}) from None

@app.get('/api/health')
def health():
    return {'status': 'ok', 'registration_open': config.REGISTRATION_OPEN}

@app.post('/api/register', status_code=201)
def register(body: Credentials, request: Request, response: Response):
    limit('register:' + client_key(request), config.REGISTER_PER_HOUR, 3600)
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
        raise HTTPException(409, 'That username is already taken.') from None
    set_session(response, user_id)
    return {'id': user_id, 'username': username}

@app.post('/api/login')
def login(body: Credentials, request: Request, response: Response):
    limit('login:' + client_key(request), config.LOGIN_PER_5_MINUTES, 300)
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
        rows = db.execute('''SELECT id,name,size,pages,chunks,status,error,created
                    FROM documents WHERE user_id=? ORDER BY created DESC,id''', (user['id'],)).fetchall()
    return [{**dict(row), 'viewable': originals.find(user['id'], row['id']) is not None} for row in rows]

@app.post('/api/documents', status_code=201)
def upload(file: UploadFile = File(...), user=Depends(current_user)):
    limit('upload:' + user['id'], 12, 3600)
    name = (file.filename or 'document').replace('\\', '/').rsplit('/', 1)[-1][:160]
    if Path(name).suffix.lower() not in library.FORMATS:
        raise HTTPException(400, 'Supported formats: PDF, Word (.docx), and UTF-8 text (.txt).')
    content = file.file.read(config.MAX_UPLOAD + 1)
    if not content or len(content) > config.MAX_UPLOAD:
        raise HTTPException(413, 'Upload a nonempty file no larger than 10 MB.')
    with model_job(config.UPLOAD_QUEUE_SECONDS):
        return library.add(engine, user['id'], name, content)

@app.post('/api/samples', status_code=201)
def add_samples(user=Depends(current_user)):
    limit('samples:' + user['id'], 6, 3600)
    with model_job(config.UPLOAD_QUEUE_SECONDS):
        return {'added': library.add_starters(engine, user['id'])}

@app.delete('/api/documents/{document_id}')
def delete_document(document_id: str, user=Depends(current_user)):
    with model_job(config.UPLOAD_QUEUE_SECONDS):
        library.remove(engine, user['id'], document_id)
    return {'ok': True, 'message': 'Document removed. Past generated chat answers remain until you delete those chats.'}

@app.get('/api/documents/{document_id}/pages/{number}')
def document_page(document_id: str, number: int, user=Depends(current_user)):
    limit('page:' + user['id'], 120)
    path = library.original_pdf(user['id'], document_id)
    try:
        return Response(pageview.render(path, number), media_type='image/png')
    except pageview.PageMissing:
        raise HTTPException(404, 'This document has no such page.') from None

@app.post('/api/documents/{document_id}/locate')
def locate_quote(document_id: str, body: Quote, user=Depends(current_user)):
    limit('page:' + user['id'], 120)
    path = library.original_pdf(user['id'], document_id)
    try:
        return pageview.locate(path, body.page, body.quote)
    except pageview.PageMissing:
        raise HTTPException(404, 'This document has no such page.') from None

@app.get('/api/chats')
def chats(user=Depends(current_user)):
    with connection() as db:
        return [dict(row) for row in db.execute('SELECT id,title,created FROM chats WHERE user_id=? ORDER BY created DESC,id', (user['id'],))]

@app.get('/api/chats/{chat_id}')
def chat(chat_id: str, user=Depends(current_user)):
    with connection() as db:
        if not saved_chats.owned(db, user['id'], chat_id):
            raise HTTPException(404, 'Conversation not found.')
        return saved_chats.messages(db, chat_id)

@app.delete('/api/chats/{chat_id}')
def delete_chat(chat_id: str, user=Depends(current_user)):
    with connection() as db:
        if not db.execute('DELETE FROM chats WHERE id=? AND user_id=?', (chat_id, user['id'])).rowcount:
            raise HTTPException(404, 'Conversation not found.')
    return {'ok': True}

def prepare_question(body, user):
    question = body.question.strip()
    if not question:
        raise HTTPException(400, 'Enter a question first.')
    limit('ask:' + user['id'], 15, 300)
    with connection() as db:
        selected = library.ready(db, user['id'], body.document_ids)
        return question, selected, saved_chats.history(db, user['id'], body.chat_id)

@app.post('/api/ask')
def ask(body: Question, user=Depends(current_user)):
    """The whole answer in one response. The browser uses /api/ask/stream instead."""
    question, selected, history = prepare_question(body, user)
    with model_job():
        try:
            answer, sources = engine.answer(user['id'], question, selected, history)
        except Exception:
            logger.exception('Answer generation failed')
            raise HTTPException(503, 'The local AI could not answer. Check Ollama on the host and try again. Your question has not been saved.') from None
    chat_id = saved_chats.save_turn(user['id'], body.chat_id, question, answer, sources)
    if not chat_id:
        raise HTTPException(404, 'This conversation was deleted while the answer was being written.')
    return {'chat_id': chat_id, 'answer': answer, 'sources': sources}

@app.post('/api/ask/stream')
def ask_stream(body: Question, user=Depends(current_user)):
    question, selected, history = prepare_question(body, user)

    def work():
        for event in engine.stream(user['id'], question, selected, history):
            if event['type'] != 'done':
                yield event
                continue
            chat_id = saved_chats.save_turn(user['id'], body.chat_id, question, event['answer'], event['sources'], event['claims'], event['trace'])
            yield ({**event, 'chat_id': chat_id} if chat_id else
                   {'type': 'error', 'detail': 'This conversation was deleted while the answer was being written.'})

    return event_stream(in_line(rag.model_line, config.QUEUE_SECONDS, work,
                                'The local AI could not answer. Check Ollama on the host and try again. Your question has not been saved.'))

@app.post('/api/compare')
def compare_documents(body: Comparison, user=Depends(current_user)):
    limit('compare:' + user['id'], 8, 300)
    with connection() as db:
        selected = library.ready(db, user['id'], body.document_ids)
    if len(selected) < 2:
        raise HTTPException(400, 'Choose at least two different documents to compare.')
    return event_stream(in_line(rag.model_line, config.QUEUE_SECONDS, lambda: compare(engine, user['id'], selected, body.aspects),
                                'The comparison could not be finished. Please try again.'))

@app.post('/api/study')
def study(body: StudyRequest, user=Depends(current_user)):
    limit('study:' + user['id'], 8, 300)
    with connection() as db:
        selected = library.ready(db, user['id'], body.document_ids)
    return event_stream(in_line(rag.model_line, config.QUEUE_SECONDS, lambda: make_cards(engine, user['id'], selected, body.count),
                                'The questions could not be written. Please try again.'))

@app.get('/api/quality')
def quality(user=Depends(current_user)):
    """The latest saved run of `python -m evals.run all --save`."""
    try:
        return json.loads(QUALITY_REPORT.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise HTTPException(404, 'No quality measurement has been saved yet.') from None

@app.get('/')
def index():
    return FileResponse(config.ROOT / 'static' / 'index.html')

app.mount('/static', StaticFiles(directory=config.ROOT / 'static'), name='static')
