"""Add and remove documents. The caller must hold the model line, because indexing uses the embedding model."""
import hashlib
import logging
import sqlite3
import uuid
from pathlib import Path
from fastapi import HTTPException
from . import chats, config, originals, rag
from .db import connection

logger = logging.getLogger('scholardesk')

FORMATS = ('.pdf', '.docx', '.txt')
# Fictional documents that a new reader can add with one click, so nobody has to upload a private file to try the app.
STARTER_DOCUMENTS = ('hostel-rules.txt', 'exam-regulations.pdf', 'machine-learning-notes.pdf', 'riverlight-power-bill.pdf',
                     'skylark-phone-bill.pdf')


def ready(db: sqlite3.Connection, user_id: str, requested: list[str]) -> list[str]:
    """Return the documents to search, and refuse any that are missing or belong to someone else."""
    available = {r['id'] for r in db.execute("SELECT id FROM documents WHERE user_id=? AND status='ready'", (user_id,))}
    selected = list(dict.fromkeys(requested)) if requested else sorted(available)
    if not selected:
        raise HTTPException(400, 'Upload a document before asking a question.')
    if not set(selected) <= available:
        raise HTTPException(404, 'One or more selected documents are unavailable.')
    return selected


def _check_room(user_id: str, digest: str) -> None:
    with connection() as db:
        if db.execute('SELECT COUNT(*) FROM documents WHERE user_id=?', (user_id,)).fetchone()[0] >= config.MAX_DOCS:
            raise HTTPException(409, f'Your library is full ({config.MAX_DOCS} documents). Delete a document first.')
        if db.execute('SELECT 1 FROM documents WHERE user_id=? AND digest=?', (user_id, digest)).fetchone():
            raise HTTPException(409, 'This document is already in your library. Delete its entry to upload again.')


def _read(content: bytes, suffix: str) -> list:
    try:
        return rag.extract(content, suffix)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except Exception:
        logger.info('Unreadable upload', exc_info=True)
        raise HTTPException(400, 'The file could not be read. Check that it is a valid, unencrypted document.') from None


def _index(engine: 'rag.Engine', user_id: str, document_id: str, chunks: list, original: bytes | None) -> None:
    try:
        engine.add(user_id, chunks, document_id)
        if original:
            originals.save(user_id, document_id, original)
    except Exception:
        logger.exception('Document indexing failed')
        with connection() as db:
            db.execute("UPDATE documents SET status='failed',error=? WHERE id=?", (
                'Indexing failed. Check Ollama and the embedding model on the host, then delete and upload again.', document_id))
        raise HTTPException(503, 'Indexing failed. The failed entry can be deleted and uploaded again after Ollama is ready.') from None
    with connection() as db:
        db.execute("UPDATE documents SET status='ready' WHERE id=?", (document_id,))


def add(engine: 'rag.Engine', user_id: str, name: str, content: bytes) -> dict:
    suffix, digest = Path(name).suffix.lower(), hashlib.sha256(content).hexdigest()
    _check_room(user_id, digest)
    pages = _read(content, suffix)
    document_id = str(uuid.uuid4())
    chunks = rag.chunks_for(pages, document_id, name)
    with connection() as db:
        db.execute('''INSERT INTO documents(id,user_id,name,digest,size,pages,chunks,status)
                    VALUES(?,?,?,?,?,?,?,'indexing')''',
                   (document_id, user_id, name, digest, len(content), len(pages) if suffix == '.pdf' else 0, len(chunks)))
    _index(engine, user_id, document_id, chunks, content if suffix == '.pdf' else None)
    return {'id': document_id, 'name': name, 'chunks': len(chunks), 'status': 'ready'}


def add_starters(engine: 'rag.Engine', user_id: str) -> int:
    """Add the starter documents that this reader does not have yet, and return how many were added."""
    contents = {name: (config.ROOT / 'samples' / name).read_bytes() for name in STARTER_DOCUMENTS}
    with connection() as db:
        owned = {r['digest'] for r in db.execute('SELECT digest FROM documents WHERE user_id=?', (user_id,))}
    missing = [name for name, content in contents.items() if hashlib.sha256(content).hexdigest() not in owned]
    for name in missing:
        add(engine, user_id, name, contents[name])
    return len(missing)


def remove(engine: 'rag.Engine', user_id: str, document_id: str) -> None:
    with connection() as db:
        if not db.execute('SELECT 1 FROM documents WHERE id=? AND user_id=?', (document_id, user_id)).fetchone():
            raise HTTPException(404, 'Document not found.')
    engine.delete(user_id, document_id)
    originals.remove(user_id, document_id)
    with connection() as db:
        db.execute('DELETE FROM documents WHERE id=? AND user_id=?', (document_id, user_id))
        chats.forget_document(db, user_id, document_id)


def original_pdf(user_id: str, document_id: str) -> Path:
    """Return the stored PDF after checking that this reader owns the document."""
    with connection() as db:
        owned = db.execute('SELECT id FROM documents WHERE id=? AND user_id=?', (document_id, user_id)).fetchone()
    path = originals.find(user_id, owned['id']) if owned else None
    if not path:
        raise HTTPException(404, 'This page is not available. Upload the PDF again to see its pages.')
    return path
