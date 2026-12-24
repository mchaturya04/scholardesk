import sqlite3
from contextlib import contextmanager
from .config import DATA

@contextmanager
def connection():
    db = sqlite3.connect(DATA / 'scholardesk.sqlite3', timeout=30)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def _add_missing_columns(db):
    """Databases made by the first version gain the new columns and keep their conversations."""
    existing = {row['name'] for row in db.execute('PRAGMA table_info(messages)')}
    if 'claims' not in existing:
        db.execute("ALTER TABLE messages ADD COLUMN claims TEXT NOT NULL DEFAULT '[]'")
    if 'trace' not in existing:
        db.execute("ALTER TABLE messages ADD COLUMN trace TEXT NOT NULL DEFAULT '{}'")

def initialize():
    DATA.mkdir(parents=True, exist_ok=True)
    with connection() as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript('''
        CREATE TABLE IF NOT EXISTS users(
            id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS sessions(
            token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS documents(
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL, digest TEXT NOT NULL, size INTEGER NOT NULL,
            pages INTEGER NOT NULL DEFAULT 0, chunks INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL, error TEXT, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id,digest));
        CREATE TABLE IF NOT EXISTS chats(
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
            role TEXT NOT NULL, content TEXT NOT NULL, sources TEXT NOT NULL DEFAULT '[]',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS documents_owner ON documents(user_id);
        CREATE INDEX IF NOT EXISTS chats_owner ON chats(user_id);
        CREATE INDEX IF NOT EXISTS messages_chat ON messages(chat_id,id);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        ''')
        _add_missing_columns(db)
        # An earlier version asked for these to be uploaded again. Their passages are still stored, and are rebuilt when used.
        db.execute("UPDATE documents SET status='ready',error=NULL WHERE status='failed' AND error='Search was upgraded. Delete and upload again.'")
        db.execute("UPDATE documents SET status='failed',error='Indexing was interrupted. Delete and upload again.' WHERE status='indexing'")
