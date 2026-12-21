"""First-party course authorization for the separate, approved GitHub Pages client.
Only a shared course access code is checked by the authorized service; no platform account credentials.
Functional state is process-local in this intentionally single-worker application.
"""
import json, re, secrets, threading, time
from collections import OrderedDict, deque
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from pydantic import ValidationError
from server.qa_agent.schema import QAAsk, VerifyAsk

PAGES_ORIGIN='https://pmcpm.github.io'
STUDIO_ORIGIN='https://pmcpm233-calculus-exercise-solutions.ms.show'
BROWSER=re.compile(r'[a-f0-9]{32}\Z')
NO_STORE={'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'}
def deny(status,name):
    raise HTTPException(status,{'code':name},headers=NO_STORE)
def authorized_browser(existing):
    def identify(request):
        paired=getattr(request.state,'pages_course_id',None)
        return paired if paired else existing(request)
    return identify

class Links:
    def __init__(self,*,clock=time.monotonic,ttl_code=240,ttl_grant=7200,capacity=1024):
        self.clock=clock; self.ttl_code=ttl_code; self.ttl_grant=ttl_grant; self.capacity=capacity
        self.codes=OrderedDict();self.grants=OrderedDict();self.lock=threading.Lock()
    def _prune(self,mapping,now):
        while mapping and next(iter(mapping.values()))[0]<=now:
            mapping.popitem(last=False)
    def issue(self):
        with self.lock:
            now=self.clock();self._prune(self.codes,now)
            if len(self.codes)>=self.capacity:deny(429,'provider_rate_limited')
            code='PG-'+secrets.token_urlsafe(20)
            self.codes[code]=(now+self.ttl_code,None)
            return code
    def grant(self,browser,quality_notice=False):
        with self.lock:
            now=self.clock();self._prune(self.grants,now)
            if len(self.grants)>=self.capacity:deny(429,'provider_rate_limited')
            grant=secrets.token_urlsafe(32)
            self.grants[grant]=(now+self.ttl_grant,browser,quality_notice is True)
            return grant
    def exchange(self,code,browser):
        if not isinstance(code,str) or not re.fullmatch(r'PG-[A-Za-z0-9_-]{27}',code):deny(401,'access_denied')
        with self.lock:
            now=self.clock();self._prune(self.codes,now);self._prune(self.grants,now)
            if code not in self.codes:deny(401,'access_denied')
            if len(self.grants)>=self.capacity:deny(429,'provider_rate_limited')
            self.codes.pop(code)
            grant=secrets.token_urlsafe(32)
            self.grants[grant]=(now+self.ttl_grant,browser)
            return grant
    def identify(self,grant,browser):
        if not isinstance(grant,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',grant):deny(401,'access_denied')
        with self.lock:
            self._prune(self.grants,self.clock())
            row=self.grants.get(grant)
            if not row or row[1]!=browser:deny(401,'access_denied')
        # Separates old same-origin sessions from different front ends.
        return 'pages:'+browser
    def notified(self,grant,browser):
        self.identify(grant,browser)
        with self.lock:
            row=self.grants.get(grant)
            return bool(row and len(row)==3 and row[2] is True)
    def revoke(self,grant,browser):
        self.identify(grant,browser)
        with self.lock:self.grants.pop(grant,None)

class CourseInputGuard:
    """Limit wrong shared-code entries per browser and across this single-worker course.
    The overall persistent request ceiling is checked before this guard. No input codes,
    IP addresses, indicator of password length, logs, or personal identities are retained.
    """
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.lock=threading.Lock()
        self.by_browser=OrderedDict();self.all_recent=deque()
    def verify(self,uid,candidate,match):
        with self.lock:
            now=self.clock()
            for key,attempts in tuple(self.by_browser.items()):
                while attempts and attempts[0]<=now-900:attempts.popleft()
                if not attempts:del self.by_browser[key]
            while self.all_recent and self.all_recent[0]<=now-120:self.all_recent.popleft()
            local=self.by_browser.get(uid)
            if (local and len(local)>=5) or len(self.all_recent)>=45:deny(429,'provider_rate_limited')
            if match(candidate):
                self.by_browser.pop(uid,None)
                return
            if local is None:
                if len(self.by_browser)>=1024:deny(429,'provider_rate_limited')
                local=self.by_browser[uid]=deque()
            self.all_recent.append(now);local.append(now)
        deny(401,'access_denied')

async def body(req,maxbytes):
    if req.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':deny(415,'request_schema')
    n=req.headers.get('content-length','')
    if not n.isascii() or not n.isdigit() or len(n)>6 or int(n)>maxbytes:deny(413,'request_schema')
    try:
        raw=await req.body()
        if len(raw)>maxbytes:deny(413,'request_schema')
        value=json.loads(raw)
    except (ValueError,UnicodeError,RecursionError):deny(400,'request_schema')
    if not isinstance(value,dict):deny(400,'request_schema')
    return value

def install(app,*,original_auth,enabled,reserve,studio_origin=STUDIO_ORIGIN,pages_origin=PAGES_ORIGIN,links=None,check_course=None):
    links=links or Links();login_guard=CourseInputGuard(clock=links.clock)
    handlers={r.path.rsplit('/',1)[-1]:r.endpoint for r in app.routes if r.path in ('/api/chat/stream','/api/chat/answer','/api/chat/verify')}
    if len(handlers)!=3:raise RuntimeError('Unknown QA engine, Pages release aborted')
    @app.post('/api/course-link/issue')
    async def issue(req:Request):
        if req.headers.get('origin')!=studio_origin or req.headers.get('sec-fetch-site')!='same-origin':deny(403,'same_origin')
        if not enabled:deny(503,'disabled')
        if (await body(req,128))!={}:deny(422,'request_schema')
        await run_in_threadpool(original_auth,req)  # same class pass, same existing rate guard
        return JSONResponse({'code':links.issue(),'ttl':links.ttl_code},headers=NO_STORE)
    @app.post('/api/pages/{action}')
    async def pages(action:str,req:Request):
        if req.headers.get('origin')!=pages_origin:deny(403,'same_origin')
        if not enabled:deny(503,'disabled')
        if action not in (*handlers,'connect','exchange','signout'):deny(404,'request_schema')
        if not await run_in_threadpool(reserve,60,90):deny(429,'provider_rate_limited')
        obj=await body(req,2048 if action in ('connect','exchange','signout') else 256000)
        uid=obj.get('browser')
        if not isinstance(uid,str) or not BROWSER.fullmatch(uid):deny(401,'access_denied')
        if action=='connect':
            if set(obj)-{'code','browser','quality_notice'} or not {'code','browser'}<=set(obj):deny(422,'request_schema')
            if 'quality_notice' in obj and obj['quality_notice']!='quality-v1':deny(422,'request_schema')
            if not callable(check_course):deny(503,'disabled')
            # Shared class code is used by this one call only; never log, persist or echo.
            candidate=obj.pop('code')
            try:
                if not isinstance(candidate,str) or not 1<=len(candidate)<=128 or any(ord(ch)<32 or ord(ch)==127 or 0xd800<=ord(ch)<=0xdfff for ch in candidate):deny(401,'access_denied')
                login_guard.verify(uid,candidate,check_course)
            finally:
                candidate=None
            return JSONResponse({'grant':links.grant(uid,obj.get('quality_notice')=='quality-v1'),'ttl':links.ttl_grant},headers=NO_STORE)
        if action=='exchange':
            if set(obj)!={'code','browser'}:deny(422,'request_schema')
            return JSONResponse({'grant':links.exchange(obj.get('code'),uid),'ttl':links.ttl_grant},headers=NO_STORE)
        if action=='signout':
            links.revoke(obj.get('grant'),uid)
            return JSONResponse({'ok':True},headers=NO_STORE)
        if set(obj)-{'grant','browser','request','last_seq','study_session'}:deny(422,'request_schema')
        req.state.pages_course_id=links.identify(obj.get('grant'),uid)
        req.state.quality_notice=links.notified(obj.get('grant'),uid)
        if 'study_session' in obj:
            # Use only the verified short-lived session, never an account ID from the client.
            study=app.state.study
            account=await run_in_threadpool(study.chat_subject,obj.pop('study_session'))
            if not account:deny(403,'study_session_expired')
            req.state.account_subject=account
        try:q=(VerifyAsk if action=='verify' else QAAsk).model_validate(obj.get('request'))
        except (ValidationError,ValueError,RecursionError):deny(422,'request_schema')
        seq=obj.get('last_seq',0)
        if type(seq) is not int or seq<0 or seq>100000:deny(422,'request_schema')
        if action=='stream' and seq:
            scope={**req.scope,'headers':[(k,v) for k,v in req.scope.get('headers',[]) if k.lower()!=b'last-event-id']+[(b'last-event-id',str(seq).encode('ascii'))]}
            req=Request(scope,receive=req.receive)
        result=await run_in_threadpool(handlers[action],q,req)
        if not hasattr(result,'headers'):return JSONResponse(result,headers=NO_STORE)
        result.headers.update(NO_STORE)
        return result
    # CORS is scoped to the new routes, not the existing classroom or platform APIs.
    from starlette.middleware.cors import CORSMiddleware
    class PagesCORS:
        def __init__(self,app):
            self.app=app; self.cors=CORSMiddleware(app,allow_origins=[pages_origin],allow_methods=['POST'],allow_headers=['Content-Type','Accept'],allow_credentials=False,max_age=300)
        async def __call__(self,scope,receive,send):
            use=self.cors if scope['type']=='http' and scope.get('path','').startswith('/api/pages/') else self.app
            return await use(scope,receive,send)
    app.add_middleware(PagesCORS)
    return links
