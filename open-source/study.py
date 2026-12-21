"""Encrypted study snapshots and optional evaluations. No plaintext learning records or course secrets in storage."""
import datetime, hashlib, json, re, secrets, sqlite3, time, threading
from pathlib import Path
from contextlib import closing
from fastapi import Request,HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from starlette.concurrency import run_in_threadpool
from pages_link import PAGES_ORIGIN,NO_STORE,body
from usage_ledger import Invalid,Stale,Limit

LOCAL='http://127.0.0.1:17879'
def require(v,status=400):
    if not v:raise HTTPException(status,'Unavailable')
def digest(x):
    return hashlib.sha256(x.encode()).hexdigest()
def text(v,pattern):
    return isinstance(v,str) and re.fullmatch(pattern,v)
def today():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()

class Study:
    def __init__(self,folder,ledger,links):
        self.path=folder/'records.db'
        self.ledger,self.links=ledger,links
        self.admin=Ed25519PublicKey.from_public_bytes(bytes.fromhex(Path(__file__).with_name('operator.pub').read_text().strip()))
        self.lock=threading.Lock()
        self.used={}
        self.sessions={}
        self.rates={}
        self.ready=False
    def init(self):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS profiles(id TEXT PRIMARY KEY, rev INTEGER, data TEXT, prev TEXT);
            CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY,day TEXT,kind TEXT,mode TEXT,note TEXT);
            CREATE INDEX IF NOT EXISTS feedback_day ON feedback(day);
            """)
            require(db.execute('pragma quick_check').fetchone()==('ok',),503)
        self.ready=True
    def chat_subject(self,token):
        if not self.ready or not text(token,'[a-zA-Z0-9_-]{43}'):return None
        with self.lock:
            row=self.sessions.get(token)
            return row[0] if row and row[1]>time.time() else None
    def signed(self,obj):
        raw,sig=obj.get('raw'),obj.get('sig')
        require(isinstance(raw,str) and len(raw)<12000 and text(sig,'[a-f0-9]{128}'),403)
        try:self.admin.verify(bytes.fromhex(sig),raw.encode())
        except (ValueError,InvalidSignature):raise HTTPException(403)
        data=json.loads(raw)
        now=time.time()
        self.used={k:v for k,v in self.used.items() if v>now}
        require(abs(data['at']-now)<90 and data['nonce'] not in self.used,403)
        self.used[data['nonce']]=now+180
        return data['path'],data['body']
    def manage(self,obj,app):
        path,b=self.signed(obj)
        l=self.ledger
        require(l is not None,503)
        if path=='summary' or re.fullmatch(r'summary\?day=\d{4}-\d\d-\d\d',path):
            d=l.overview(path.split('=')[1] if '=' in path else None)
            if self.ready:
                with closing(sqlite3.connect(self.path)) as db:
                    day=d['day']
                    n,g=db.execute("SELECT count(*),sum(kind='有帮助') FROM feedback WHERE day=?",(day,)).fetchone()
                    rows=db.execute("SELECT kind,mode,note FROM feedback WHERE day=? ORDER BY rowid DESC LIMIT 50",(day,)).fetchall()
                    d['feedback']=dict(total=n,good=g or 0,members=db.execute('select count(*) from profiles').fetchone()[0],latest=[dict(kind=k,mode=m,note=t) for k,m,t in rows])
            return d
        if path in ('quality-list','quality-get','quality-delete'):
            import quality_log
            require(quality_log.store is not None,503)
            if path=='quality-list':return quality_log.store.list(b)
            require(isinstance(b,dict) and set(b)=={'id'},422)
            if path=='quality-delete':return {'deleted':quality_log.store.delete(b['id'])}
            row=quality_log.store.get(b['id'])
            require(row is not None,404)
            return row
        if path=='policy':return dict(revision=l.configure(b['revision'],b['policy']))
        if path=='reconcile':
            l.reconcile(b['revision'],b['id'],b['amount'])
            return dict(recorded=True)
        if path=='model-check' and b=={'confirm':'one-real-call'}:
            from usage_runtime import admin_test
            return admin_test(app.state.dependencies()[1])
        if path=='new-study' and self.ready:
            return self.operation('new',b,operator=True)
        raise HTTPException(404)
    def rate(self,kind,n):
        counter=(kind,int(time.time())//60)
        self.rates={k:v for k,v in self.rates.items() if k[1]==counter[1]}
        self.rates[counter]=self.rates.get(counter,0)+1
        require(self.rates[counter]<=n,429)
    def operation(self,op,obj,operator=False):
        require(self.ready,503)
        now=time.time()
        self.sessions={k:v for k,v in self.sessions.items() if v[1]>now}
        if op in ('new','feedback') and not operator:
            browser=obj.get('browser')
            require(text(browser,'[a-f0-9]{32}'),401)
            self.links.identify(obj.get('grant'),browser)
        with closing(sqlite3.connect(self.path,timeout=5)) as db,db:
            if op=='feedback':
                self.rate('feedback',100)
                self.rate(browser,15)
                answer,kind,mode,note=(obj.get(k) for k in ('answer','kind','mode','note'))
                require(text(answer,r'[a-zA-Z0-9_.:-]{1,128}') and kind in ('有帮助','解答有误','漏掉考点','引用不准','讲解不清','其他'))
                require(mode in ('真题考频','题目解答','章节复习','其他') and isinstance(note,str) and len(note)<=300)
                key=digest(browser+'|'+answer)
                db.execute("delete from feedback where day<date(?, '-90 days')",(today(),))
                db.execute('insert or replace into feedback values (?,?,?,?,?)',(key,today(),kind,mode,note.strip()))
                return {'ok':True}
            if op in ('new','login'):
                self.rate('login',100)
                secret=obj.get('secret')
                require(text(secret,'[a-f0-9]{32}'))
                ident=digest(secret)
                if op=='new':
                    self.rate('new',30)
                    if not operator:self.rate('new:'+browser,3)
                    require(db.execute('select count(*) from profiles').fetchone()[0]<3000,429)
                    data=obj.get('data')
                    require(text(data,r'[A-Za-z0-9+/=]{40,240000}'))
                    db.execute('insert into profiles values(?,0,?,NULL)',(ident,data))
                row=db.execute('select rev,data from profiles where id=?',(ident,)).fetchone()
                require(row,401)
                token=secrets.token_urlsafe(32)
                self.sessions[token]=(ident,now+28800)
                return dict(id=ident,session=token,rev=row[0],data=row[1])
            token=obj.get('session')
            require(isinstance(token,str) and token in self.sessions,401)
            ident=self.sessions[token][0]
            if op=='logout':
                self.sessions.pop(token,None)
                return {'ok':True}
            self.rate('sync:'+ident,120)
            if op=='delete':
                require(text(obj.get('secret'),'[a-f0-9]{32}') and digest(obj['secret'])==ident,403)
                db.execute('delete from profiles where id=?',(ident,))
                self.sessions={k:v for k,v in self.sessions.items() if v[0]!=ident}
                return {'ok':True}
            if op=='save':
                data=obj.get('data')
                require(text(data,r'[A-Za-z0-9+/=]{40,240000}') and type(obj.get('rev'))==int)
                cursor=db.execute('update profiles set rev=rev+1,prev=data,data=? where id=? and rev=?',(data,ident,obj['rev']))
                require(cursor.rowcount==1,409)
                return dict(rev=obj['rev']+1)
            require(op=='read',404)
            row=db.execute('select rev,data from profiles where id=?',(ident,)).fetchone()
            require(row,401)
            return dict(rev=row[0],data=row[1] if obj.get('rev')!=row[0] else None)
    def run(self,action,obj,app):
        with self.lock:
            try:return self.manage(obj,app) if action=='manage' else self.operation(action,obj)
            except Stale:raise HTTPException(409)
            except Limit:raise HTTPException(429)
            except (ValueError,KeyError,TypeError):raise HTTPException(422)
            except sqlite3.Error:raise HTTPException(503)

def install(app,state,store,links):
    service=Study(state/'study-v3',store,links)
    app.state.study=service
    if app.state.study_check=='restored':
        try:service.init()
        except Exception as e:print('Study disabled',type(e).__name__,flush=True)
    @app.post('/api/learn/{action}')
    async def learn(action:str,req:Request):
        require(req.headers.get('origin')==(LOCAL if action=='manage' else PAGES_ORIGIN),403)
        obj=await body(req,250000 if action in ('new','save') else 16000)
        reply=await run_in_threadpool(service.run,action,obj,app)
        return JSONResponse(reply,headers=NO_STORE)
    class Cors:
        def __init__(self,app):
            self.app=app
            self.cors=CORSMiddleware(app,allow_origins=[PAGES_ORIGIN,LOCAL],allow_methods=['POST'],allow_headers=['Content-Type'],allow_credentials=False,max_age=300)
        async def __call__(self,scope,receive,send):
            return await (self.cors if scope.get('path','').startswith('/api/learn/') else self.app)(scope,receive,send)
    app.add_middleware(Cors)

