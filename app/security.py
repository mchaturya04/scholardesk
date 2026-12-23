"""Password hashing and opaque server-side sessions using established libraries."""
import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import HTTPException, Request
from .db import connection
from . import config
from .config import SESSION_SECONDS, SECURE_COOKIES

hasher = PasswordHasher()
_dummy_hash = hasher.hash(secrets.token_urlsafe(32))
_buckets = defaultdict(deque)
_rate_lock = threading.Lock()

def verify(password, stored):
    try:
        return hasher.verify(stored or _dummy_hash, password) and bool(stored)
    except (VerificationError, InvalidHashError):
        return False

def limit(key, maximum, seconds=60):
    now = time.monotonic()
    with _rate_lock:
        if len(_buckets) > 5000:
            for old in list(_buckets):
                if not _buckets[old] or now - _buckets[old][-1] > 3600:
                    del _buckets[old]
        bucket = _buckets[key]
        while bucket and bucket[0] <= now - seconds:
            bucket.popleft()
        if len(bucket) >= maximum:
            raise HTTPException(429, 'Too many requests. Please wait and try again.', headers={'Retry-After': str(seconds)})
        bucket.append(now)

def client_key(request: Request):
    # The tunnel header is accepted only from the local connector, and only the one that tunnel sets.
    peer = request.client.host if request.client else 'unknown'
    if config.CLIENT_IP_HEADER and peer in ('127.0.0.1', '::1'):
        # ngrok appends the real address after anything the visitor sent, so only the last value is trusted.
        values = ','.join(request.headers.getlist(config.CLIENT_IP_HEADER))
        return values.rsplit(',', 1)[-1].strip() or peer
    return peer

def set_session(response, user_id):
    token = secrets.token_urlsafe(32)
    with connection() as db:
        db.execute('DELETE FROM sessions WHERE expires < ?', (time.time(),))
        db.execute('INSERT INTO sessions VALUES(?,?,?)',
                   (hashlib.sha256(token.encode()).hexdigest(), user_id, time.time() + SESSION_SECONDS))
    response.set_cookie('scholardesk_session', token, max_age=SESSION_SECONDS,
                        httponly=True, secure=SECURE_COOKIES, samesite='lax', path='/')

def current_user(request: Request):
    token = request.cookies.get('scholardesk_session', '')
    with connection() as db:
        row = db.execute('''SELECT users.id,users.username FROM sessions JOIN users ON users.id=sessions.user_id
                          WHERE token=? AND expires>?''',
                         (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
    if not row:
        raise HTTPException(401, 'Please sign in to continue.')
    return dict(row)
