"""Single-worker ModelScope entry. Never serve private state as static content."""
import hashlib
import hmac
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from time import time
from contextlib import closing
from urllib.parse import unquote
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from server.qa_agent.provider import ApinebulaProvider, ProviderError
from server.qa_agent.app import create_app, ROOT

def state_dir():
    mount = Path('/mnt/workspace')
    if mount.is_dir() and os.access(mount, os.W_OK):
        p = mount / 'calculus-v2-private'
        p.mkdir(mode=0o700, exist_ok=True)
        return p
    return Path(tempfile.mkdtemp(prefix='calculus-'))

STATE = state_dir()
PASS = os.getenv('CHAT_ACCESS_CODE','').strip()
LLM = os.getenv('APINEBULA_API_KEY','').strip()
ENABLED = bool(LLM and len(PASS)>=12)
CST = ENABLED and bool(os.getenv('CSTCLOUD_API_KEY','').strip())
LIMIT = max(0,int(os.getenv('LLM_DAILY_CALLS','1000')))
os.environ['QA_DISABLE_RETRIEVAL_MODELS'] = '0' if CST else '1'
os.environ['CSTCLOUD_SKILL_CLIENT'] = str(ROOT/'cloud_cst.py')

def reserve(period, limit):
    with closing(sqlite3.connect(STATE/'limits.db',timeout=4)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS counters (k TEXT PRIMARY KEY, tick INTEGER, n INTEGER)')
        key = 'day' if period==86400 else 'minute'
        slot = int(time()+8*3600)//period
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT n FROM counters WHERE k=? AND tick=?',(key,slot)).fetchone()
        n = row[0] if row else 0
        if n >= limit:
            return False
        db.execute('INSERT OR REPLACE INTO counters VALUES (?,?,?)',(key,slot,n+1))
        return True

import usage_runtime as _p1
from usage_admin import install as _p1_install_admin
_p1_store=_p1.setup(STATE,LIMIT,is_durable=STATE.parent==Path('/mnt/workspace'))
if _p1_store is not None and _p1.durable:_p1_store.classroom()
import quality_log
quality_log.setup(STATE,_p1_store if _p1.durable else None)
Metered=_p1.metered(ApinebulaProvider,ProviderError)

def _matches_shared_course(candidate):
    return hmac.compare_digest(candidate.encode('utf8'),PASS.encode('utf8'))

def authorize(req:Request):
    if req.headers.get('sec-fetch-site','same-origin')!='same-origin':
        raise HTTPException(403,{'code':'same_origin'})
    if req.headers.get('content-type','').split(';')[0].strip()!='application/json':
        raise HTTPException(415)
    token=req.headers.get('x-study-browser','')
    if not re.fullmatch('[a-f0-9]{32}',token):
        raise HTTPException(403,{'code':'same_origin'})
    if not reserve(60,90):
        raise HTTPException(429,{'code':'provider_rate_limited'})
    if ENABLED and not _matches_shared_course(unquote(req.headers.get('x-study-code',''))):
        raise HTTPException(401,{'code':'access_denied'})
    req.state.quality_notice=bool(ENABLED and req.headers.get('x-quality-notice')=='quality-v1')
    return token

from pages_link import authorized_browser, install as enable_pages
app=create_app(model=Metered(key=LLM) if ENABLED else None,state_dir=STATE,legacy_dir=None,authorize=authorized_browser(authorize))
_course_links=enable_pages(app,original_auth=authorize,enabled=ENABLED,reserve=reserve,check_course=_matches_shared_course)
app.mount('/kg/local/pdf',StaticFiles(directory=ROOT/'kg/local/pdf'))
app.mount('/kg/local/study',StaticFiles(directory=ROOT/'kg/local/study'))

def validate():
    corpus,_,_=app.state.dependencies()
    if (corpus.persistence!='sqlite' or not corpus.index_meta['complete']
        or len(corpus.docs)!=9343 or len(corpus.exam_updates)!=844
        or not corpus.book_topics.get('changes')):
        raise RuntimeError('Incomplete V2 data snapshot')
    print('V2 ready:',len(corpus.docs),'chunks,', len(corpus.exam_updates),'exam items,',
          len(corpus.book_topics['changes']),'book corrections',flush=True)

@app.on_event('startup')
def startup():
    validate()

@app.get('/')
def index():
    return RedirectResponse('/docs/index.html',status_code=302)

@app.get('/study-tools/')
def tools():
    return RedirectResponse('/kg/local/stage2/index.html',status_code=302)

@app.get('/health')
def health():
    return {'ok':True,'usage_meter':'p1-v1','usage_backend_ready':bool(_p1_store is not None and _p1.durable),'chat':ENABLED,'retrieval_models':CST,'daily_llm_calls':LIMIT,'guest_llm_calls':5,
            'study_check':app.state.study_check,'study_ready':app.state.study.ready,'persistent_mount':STATE.parent==Path('/mnt/workspace')}

class BodyGuard:
    def __init__(self,app):
        self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']=='http' and scope['method']=='POST':
            length=dict(scope['headers']).get(b'content-length',b'')
            if not length.isdigit() or len(length)>7 or int(length)>256000:
                return await JSONResponse({'detail':{'code':'request_schema'}},413)(scope,receive,send)
        await self.app(scope,receive,send)

app.add_middleware(BodyGuard)

_p1_install_admin(app,_p1_store,shared=(PASS,LLM,os.getenv('CSTCLOUD_API_KEY','')))

from volume import verify
app.state.study_check=verify(STATE,False)

from study import install as install_study
install_study(app,STATE,_p1_store,_course_links)
