import gzip
import json
import os
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from pathlib import Path

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter()
_hasher = PasswordHasher()
_lock = threading.Lock()
_attempts = defaultdict(deque)
MAX_ITEMS = 1000
MAX_ITEM_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024


@contextmanager
def _connect():
    default_dir = Path(os.getenv('LOCALAPPDATA') or Path.home()) / 'calculus-stage2'
    path = Path(os.getenv('STAGE2_DB') or default_dir / 'state.sqlite3')
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    db.execute('PRAGMA busy_timeout=10000')
    db.executescript('''CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS states (user_id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, data BLOB NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id));''')
    try:
        yield db
    finally:
        db.close()


def _secret(db):
    secret = os.getenv('STAGE2_SECRET')
    if secret:
        return secret
    db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('secret',?)", (secrets.token_urlsafe(48),))
    return db.execute("SELECT value FROM settings WHERE key='secret'").fetchone()[0]


def _rate(request):
    key = request.client.host if request.client else 'local'
    now = time.monotonic()
    with _lock:
        q = _attempts[key]
        while q and q[0] < now - 60:
            q.popleft()
        if len(q) >= 30:
            raise HTTPException(429, 'Too many requests')
        q.append(now)
        if len(_attempts) > 4096:
            for k in list(_attempts):
                if not _attempts[k] or _attempts[k][-1] < now - 60:
                    del _attempts[k]


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=1024)


class State(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0, strict=True)
    items: dict[str, object]


def _token(db, user_id):
    now = int(time.time())
    return jwt.encode({'sub': str(user_id), 'iat': now, 'exp': now + 30 * 86400}, _secret(db), algorithm='HS256')


@router.post('/api/register')
def register(body: Credentials, request: Request):
    _rate(request)
    if body.username != body.username.strip() or any(ord(c) < 32 for c in body.username):
        raise HTTPException(422, 'Invalid username')
    password = _hasher.hash(body.password)
    with _connect() as db:
        try:
            cursor = db.execute('INSERT INTO users(username,password) VALUES(?,?)', (body.username, password))
        except sqlite3.IntegrityError:
            raise HTTPException(409, 'Username already exists')
        return {'token': _token(db, cursor.lastrowid), 'username': body.username}


@router.post('/api/login')
def login(body: Credentials, request: Request):
    _rate(request)
    with _connect() as db:
        row = db.execute('SELECT id,password FROM users WHERE username=?', (body.username,)).fetchone()
        try:
            if row is None or not _hasher.verify(row[1], body.password):
                raise HTTPException(401, 'Invalid credentials')
        except (VerificationError, InvalidHashError):
            raise HTTPException(401, 'Invalid credentials')
        if _hasher.check_needs_rehash(row[1]):
            db.execute('UPDATE users SET password=? WHERE id=?', (_hasher.hash(body.password), row[0]))
        return {'token': _token(db, row[0]), 'username': body.username}


def _user(authorization: str = Header(default='')):
    scheme, _, token = authorization.partition(' ')
    if scheme.lower() != 'bearer' or not token:
        raise HTTPException(401, 'Bearer token required')
    with _connect() as db:
        try:
            payload = jwt.decode(token, _secret(db), algorithms=['HS256'], options={'require': ['sub', 'exp', 'iat']})
            uid = int(payload['sub'])
        except (jwt.PyJWTError, ValueError, TypeError):
            raise HTTPException(401, 'Invalid token')
        if not db.execute('SELECT 1 FROM users WHERE id=?', (uid,)).fetchone():
            raise HTTPException(401, 'Invalid token')
        return uid


def _state(db, uid):
    row = db.execute('SELECT revision,data FROM states WHERE user_id=?', (uid,)).fetchone()
    return {'revision': row[0], 'items': json.loads(gzip.decompress(row[1]))} if row else {'revision': 0, 'items': {}}


@router.get('/api/state')
def get_state(uid: int = Depends(_user)):
    with _connect() as db:
        return _state(db, uid)


@router.put('/api/state')
def put_state(body: State, uid: int = Depends(_user)):
    if len(body.items) > MAX_ITEMS:
        raise HTTPException(413, 'Too many items')
    try:
        for key, value in body.items.items():
            if len(key.encode('utf-8')) > 1024 or len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')) > MAX_ITEM_BYTES:
                raise HTTPException(413, 'Item too large')
        raw = json.dumps(body.items, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
    except (ValueError, UnicodeEncodeError):
        raise HTTPException(422, 'Invalid JSON value')
    if len(raw) > MAX_TOTAL_BYTES:
        raise HTTPException(413, 'State too large')
    with _connect() as db:
        db.execute('BEGIN IMMEDIATE')
        current = _state(db, uid)
        if current['revision'] != body.revision:
            db.execute('ROLLBACK')
            return JSONResponse(status_code=409, content=current)
        revision = body.revision + 1
        db.execute('INSERT INTO states(user_id,revision,data) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET revision=excluded.revision,data=excluded.data', (uid, revision, gzip.compress(raw)))
        db.execute('COMMIT')
        return {'revision': revision, 'items': body.items}
