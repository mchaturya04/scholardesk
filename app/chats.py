"""Saved conversations: reading history, saving a finished turn, and removing deleted document text."""
import json
import sqlite3
import uuid
from fastapi import HTTPException
from .db import connection

MAX_CHATS = 100
MAX_MESSAGES = 200
HISTORY_MESSAGES = 6


def owned(db: sqlite3.Connection, user_id: str, chat_id: str) -> bool:
    return bool(db.execute('SELECT 1 FROM chats WHERE id=? AND user_id=?', (chat_id, user_id)).fetchone())


def history(db: sqlite3.Connection, user_id: str, chat_id: str | None) -> list[dict]:
    """Return recent messages, or raise if this chat cannot take another question."""
    if not chat_id:
        if db.execute('SELECT COUNT(*) FROM chats WHERE user_id=?', (user_id,)).fetchone()[0] >= MAX_CHATS:
            raise HTTPException(409, 'Delete an old conversation before starting another (100 maximum).')
        return []
    if not owned(db, user_id, chat_id):
        raise HTTPException(404, 'Conversation not found.')
    if db.execute('SELECT COUNT(*) FROM messages WHERE chat_id=?', (chat_id,)).fetchone()[0] >= MAX_MESSAGES:
        raise HTTPException(409, 'This conversation is full. Start a new chat.')
    rows = db.execute('SELECT role,content FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT ?', (chat_id, HISTORY_MESSAGES))
    return [dict(row) for row in rows][::-1]


def save_turn(user_id: str, chat_id: str | None, question: str, answer: str, sources: list[dict],
              claims: list[dict] | None = None, trace: dict | None = None) -> str | None:
    """Save a question and its answer together. Returns None if the chat was deleted while the model was writing."""
    with connection() as db:
        if chat_id and not owned(db, user_id, chat_id):
            return None
        saved_id = chat_id or str(uuid.uuid4())
        if not chat_id:
            db.execute('INSERT INTO chats(id,user_id,title) VALUES(?,?,?)', (saved_id, user_id, question[:70]))
        db.execute("INSERT INTO messages(chat_id,role,content) VALUES(?,'user',?)", (saved_id, question))
        db.execute("INSERT INTO messages(chat_id,role,content,sources,claims,trace) VALUES(?,'assistant',?,?,?,?)",
                   (saved_id, answer, json.dumps(sources), json.dumps(claims or []), json.dumps(trace or {})))
    return saved_id


def messages(db: sqlite3.Connection, chat_id: str) -> list[dict]:
    rows = db.execute('SELECT id,role,content,sources,claims,trace,created FROM messages WHERE chat_id=? ORDER BY id', (chat_id,))
    return [{**dict(row), **{key: json.loads(row[key]) for key in ('sources', 'claims', 'trace')}} for row in rows]


def _without(claim: dict, document_id: str) -> dict:
    if claim.get('document_id') != document_id:
        return claim
    return {**claim, 'quote': '', 'source': None, 'document_id': None, 'status': 'check', 'reason': 'The source document was deleted.'}


def forget_document(db: sqlite3.Connection, user_id: str, document_id: str) -> None:
    """Saved excerpts, quotes, and search details must not outlive the document they came from."""
    rows = db.execute('''SELECT messages.id,sources,claims,trace FROM messages JOIN chats ON chats.id=messages.chat_id
                         WHERE chats.user_id=? AND role='assistant' ''', (user_id,)).fetchall()
    for row in rows:
        sources = [s for s in json.loads(row['sources']) if s['document_id'] != document_id]
        claims = [_without(c, document_id) for c in json.loads(row['claims'])]
        trace = json.loads(row['trace'])
        kept = {key: [item for item in trace[key] if item['document_id'] != document_id] for key in ('rows', 'left_out') if key in trace}
        db.execute('UPDATE messages SET sources=?,claims=?,trace=? WHERE id=?',
                   (json.dumps(sources), json.dumps(claims), json.dumps({**trace, **kept}), row['id']))
