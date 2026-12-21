"""Separate first-party administrator credentials; no public management data."""
import base64,hmac,json,os,secrets,sqlite3,threading,time
from pathlib import Path
from collections import deque
from urllib.parse import urlsplit
from fastapi import HTTPException,Request
from fastapi.responses import HTMLResponse,JSONResponse
from starlette.concurrency import run_in_threadpool
from usage_ledger import Invalid,Stale,Limit
HEAD={'Cache-Control':'no-store, private','Pragma':'no-cache','X-Robots-Tag':'noindex, nofollow',
      'Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY'}
def install(app,store,*,admin=None,shared=(),origin=None):
    secret=(os.getenv('BUDGET_ADMIN_TOKEN','') if admin is None else admin).strip().encode()
    enabled=len(secret)>=32 and not any(s and hmac.compare_digest(secret,str(s).strip().encode()) for s in shared)
    canonical=(os.getenv('BUDGET_ADMIN_ORIGIN','') if origin is None else origin).strip().rstrip('/')
    fails=deque(maxlen=16);lock=threading.Lock()
    def deny(status,**headers):
        raise HTTPException(status,'无权访问' if status in (401,403,404,429) else '请求未完成',headers={**HEAD,**headers})
    def auth(req):
        if not enabled:deny(404)
        a=req.headers.get('authorization','');pair=b''
        if a.startswith('Basic ') and len(a)<2048:
            try:pair=base64.b64decode(a[6:],validate=True)
            except ValueError:pass
        if not hmac.compare_digest(pair,b'admin:'+secret):
            now=time.monotonic()
            with lock:
                while fails and fails[0]<now-60:fails.popleft()
                if len(fails)>=16:deny(429,**{'Retry-After':'60'})
                fails.append(now)
            deny(401,**{'WWW-Authenticate':'Basic realm="Calculus budget", charset="UTF-8"'})
        if store is None:deny(503)
    async def change(req):
        auth(req)
        source=req.headers.get('origin','')
        if not source or req.headers.get('sec-fetch-site','same-origin')!='same-origin' or req.headers.get('x-budget-update')!='1':deny(403)
        if canonical:
            if source!=canonical:deny(403)
        else:
            try:u=urlsplit(source)
            except ValueError:deny(403)
            if u.scheme not in {'https','http'} or u.path or u.query or u.fragment or u.netloc.lower()!=req.headers.get('host','').lower():deny(403)
            if u.scheme=='http' and u.hostname not in ('localhost','127.0.0.1','::1','testserver'):deny(403)
        if req.headers.get('content-type','').split(';')[0]!='application/json':deny(415)
        raw=req.headers.get('content-length','')
        if not raw.isascii() or not raw.isdecimal() or len(raw)>5 or int(raw)>4096:deny(413)
        buf=bytearray()
        async for c in req.stream():
            if len(buf)+len(c)>4096:deny(413)
            buf.extend(c)
        try:obj=json.loads(buf)
        except (ValueError,RecursionError,UnicodeError):deny(400)
        if not isinstance(obj,dict):deny(422)
        return obj
    @app.get('/admin/usage/')
    def page(req:Request):
        auth(req);nonce=secrets.token_urlsafe(20)
        html=Path(__file__).with_name('usage_admin.html').read_text(encoding='utf8').replace('@@NONCE@@',nonce)
        return HTMLResponse(html,headers={**HEAD,'Content-Security-Policy':f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})
    @app.get('/admin/usage/summary')
    def summary(req:Request,day:str|None=None):
        auth(req)
        try:r=store.overview(day)
        except Invalid:deny(422)
        except sqlite3.Error:deny(503)
        return JSONResponse(r,headers=HEAD)
    @app.post('/admin/usage/policy')
    async def policy(req:Request):
        o=await change(req)
        if set(o)!={'revision','policy'}:deny(422)
        try:v=await run_in_threadpool(store.configure,o['revision'],o['policy'])
        except Stale:deny(409)
        except (Invalid,TypeError):deny(422)
        except sqlite3.Error:deny(503)
        return JSONResponse({'revision':v},headers=HEAD)
    @app.post('/admin/usage/model-check')
    async def model_check(req:Request):
        o=await change(req)
        if o!={'confirm':'one-real-call'}:deny(422)
        from usage_runtime import admin_test
        from server.qa_agent.provider import ProviderError
        try:r=await run_in_threadpool(lambda:admin_test(app.state.dependencies()[1]))
        except Limit:deny(503)
        except ProviderError as e:
            return JSONResponse({'code':e.code,'message':str(e)},status_code=e.status if e.status in (429,503) else 503,headers=HEAD)
        return JSONResponse(r,headers=HEAD)
    @app.post('/admin/usage/reconcile')
    async def reconcile(req:Request):
        o=await change(req)
        if set(o)!={'revision','id','amount'}:deny(422)
        try:await run_in_threadpool(store.reconcile,o['id'],o['amount'],o['revision'])
        except Stale:deny(409)
        except (Invalid,TypeError):deny(422)
        except sqlite3.Error:deny(503)
        return JSONResponse({'recorded':True},headers=HEAD)
