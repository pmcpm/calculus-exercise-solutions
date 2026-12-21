"""Opt-in quality diagnostics, isolated from account records and billing.
No historical backfill, cookies, credentials, raw prompt, or private chat snapshots.
"""
import json, os, re, sqlite3, time, uuid
from contextlib import closing
from pathlib import Path
from threading import Thread, Event

RETENTION=30*86400
SENSITIVE=re.compile(r'(?i)(?:\bsk-[A-Za-z0-9_-]{8,}|\b[A-Fa-f0-9]{32,}\b|(?:bearer|authorization|api[_ -]?key|password|secret|token|学习码|口令|密码|密钥)\s*[:=：]?\s*[^\s,，;；]+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<!\d)1[3-9]\d{9}(?!\d)|https?://[^\s<>]+)')
def clean(value,limit=2400):
    value=str(value or '')
    for key in ('APINEBULA_API_KEY','CSTCLOUD_API_KEY','CHAT_ACCESS_CODE','BUDGET_ADMIN_TOKEN','MODELSCOPE_API_KEY'):
        secret=os.getenv(key,'').strip()
        if len(secret)>=8:value=value.replace(secret,'[已脱敏]')
    return SENSITIVE.sub('[已脱敏]',value)[:limit]
def safe_id(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[a-zA-Z0-9_.:/-]{1,180}',value)) and not re.search(r'[a-fA-F0-9]{32,}',value)
def ids(value,limit=40):
    return [v for v in (value if isinstance(value,list) else [])[:limit] if safe_id(v)]
def num(v):
    return v if type(v) in (int,float,bool) and abs(v)<1e12 else None
def tool_fields(tool):
    args=tool.get('arguments') or {}
    out={}
    if isinstance(args,dict):
        for k in ('query','keyword','chapter','section','node_id','source_id','question_id','mode','exam_type','semester','scope','method','top_k','limit'):
            v=args.get(k)
            if isinstance(v,str):out[k]=clean(v,320)
            elif type(v) in (int,bool):out[k]=v
    r=tool.get('retrieval') or {}
    return dict(name=clean(tool.get('name'),80),status=clean(tool.get('status'),80),
                chosen_by=clean(tool.get('chosen_by'),80),elapsed_ms=num(tool.get('elapsed_ms')),
                arguments=out,evidence_ids=ids(tool.get('evidence_ids')),source_ids=ids(tool.get('source_ids')),
                retrieval={k:num(v) for k,v in r.items() if isinstance(k,str) and safe_id(k) and num(v) is not None} if isinstance(r,dict) else {})
def detail(event):
    data=event.get('data') or {}
    m=data.get('metrics') or {}
    citations=data.get('citations') or []
    scope=data.get('resolved_scope') or {}
    return dict(completion=clean(data.get('completion') or event.get('event'),80),
        error=clean((event.get('detail') or {}).get('code'),80), origin=clean(data.get('origin'),80),
        answer=clean(data.get('markdown'),12000), graph_version=clean(data.get('graph_version'),120),
        history_used=num(data.get('history_used')), scope={k:clean(scope.get(k),120) for k in ('chapter','section','whole_book')},
        metrics={k:num(m.get(k)) for k in ('ttft_ms','elapsed_ms','model_call_count','visible_delta_count','tool_rounds')},
        tools=[tool_fields(t) for t in (data.get('tool_calls') or [])[:40] if isinstance(t,dict)],
        citations=ids([c.get('id') for c in citations if isinstance(c,dict)],60))
class Quality:
    def __init__(self,path,ledger,clock=time.time):
        self.path=Path(path);self.ledger=ledger;self.clock=clock
        with self.db() as d,d:
            d.executescript("""CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,at INTEGER NOT NULL,
              actor TEXT NOT NULL,account INTEGER NOT NULL,turn TEXT NOT NULL,attempt TEXT NOT NULL,
              question TEXT NOT NULL,mode TEXT NOT NULL,selected_ids TEXT NOT NULL,status TEXT NOT NULL,detail TEXT NOT NULL);
              CREATE INDEX IF NOT EXISTS quality_time ON runs(at);
              CREATE INDEX IF NOT EXISTS quality_actor ON runs(actor,at);
              CREATE INDEX IF NOT EXISTS quality_attempt ON runs(actor,turn,attempt);""")
        self.prune()
    def db(self):
        d=sqlite3.connect(self.path,timeout=2);d.row_factory=sqlite3.Row
        d.execute('PRAGMA secure_delete=ON')
        return closing(d)
    def prune(self):
        with self.db() as d,d:
            d.execute('DELETE FROM runs WHERE at < ?',(int(self.clock())-RETENTION,))
    def begin(self,who,q):
        if not getattr(q,'quality_opt_in',False) or not who or not who[2] or not who[3]:return None
        # Use the existing metering pseudonym; no raw account/session value.
        actor,account,turn,attempt=who
        i=uuid.uuid4().hex
        with self.db() as d,d:
            d.execute('DELETE FROM runs WHERE at < ?',(int(self.clock())-RETENTION,))
            prior=d.execute('SELECT id FROM runs WHERE actor=? AND turn=? AND attempt=?',(actor,turn,attempt)).fetchone()
            if prior:return prior[0]
            d.execute('INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?)',(i,int(self.clock()),actor,account,turn,attempt,
                clean(q.question),clean(q.mode,30),json.dumps(ids(list(q.ids)+[x.get('source_id') for x in q.selections()]),ensure_ascii=False),'running','{}'))
        return i
    def end(self,i,event):
        if not i:return
        v=detail(event)
        with self.db() as d,d:
            d.execute('UPDATE runs SET status=?,detail=? WHERE id=?',(v['completion'],json.dumps(v,ensure_ascii=False),i))
    def list(self,body):
        body=body or {}
        if not isinstance(body,dict) or set(body)-{'actor','status','query','before','limit'}:raise ValueError()
        lim=body.get('limit',20)
        if type(lim) is not int or not 1<=lim<=50:raise ValueError()
        self.prune()
        terms=['at>=?']; vals=[int(self.clock())-RETENTION]
        for k in ('actor','status'):
            v=body.get(k)
            if v:
                if not isinstance(v,str) or len(v)>64:raise ValueError()
                terms.append(k+'=?');vals.append(v)
        if body.get('query'):
            v=body['query']
            if not isinstance(v,str) or len(v)>160:raise ValueError()
            terms.append('instr(question,?)>0');vals.append(v)
        if body.get('before'):
            v=body['before']
            if not isinstance(v,str) or not re.fullmatch(r'[a-f0-9]{32}',v):raise ValueError()
            with self.db() as d:
                row=d.execute('SELECT at FROM runs WHERE id=?',(v,)).fetchone()
            if not row:return {'items':[],'next':None,'retention_days':30}
            terms.append('(at<? OR (at=? AND id<?))');vals.extend([row[0],row[0],v])
        with self.db() as d:
            items=[dict(x) for x in d.execute('SELECT id,at,actor,account,question,mode,status FROM runs WHERE '+' AND '.join(terms)+' ORDER BY at DESC,id DESC LIMIT ?',(*vals,lim+1))]
        return {'items':items[:lim], 'next':items[lim-1]['id'] if len(items)>lim else None,'retention_days':30}
    def get(self,i):
        if not isinstance(i,str) or not re.fullmatch(r'[a-f0-9]{32}',i):raise ValueError()
        self.prune()
        with self.db() as d:
            row=d.execute('SELECT * FROM runs WHERE id=?',(i,)).fetchone()
        if not row:return None
        out=dict(row);out['selected_ids']=json.loads(out['selected_ids']);out['detail']=json.loads(out['detail'])
        with self.ledger.db() as d:
            out['calls']=[dict(x) for x in d.execute("""SELECT kind,model,stage,status,error,elapsed_ms,inp,outp,total,cached,written,quality
                FROM usage_calls WHERE actor=? AND turn=? AND attempt=? ORDER BY id LIMIT 100""",(out['actor'],out['turn'],out['attempt']))]
        out.pop('turn');out.pop('attempt')
        return out
    def delete(self,i):
        if not isinstance(i,str) or not re.fullmatch(r'[a-f0-9]{32}',i):raise ValueError()
        with self.db() as d,d:
            return d.execute('DELETE FROM runs WHERE id=?',(i,)).rowcount==1
store=None
stop=Event()
def setup(state,ledger):
    global store
    if os.getenv('QUALITY_LOG_ENABLED')!='1' or ledger is None:return
    try:store=Quality(Path(state)/'quality.db',ledger)
    except (OSError,sqlite3.Error):return
    def sweep():
        while not stop.wait(3600):
            try:store.prune()
            except (sqlite3.Error,OSError):pass
    Thread(target=sweep,daemon=True,name='quality-retention').start()
def begin(q):
    if store is None:return None
    try:
        from usage_runtime import identity
        return store.begin(identity(),q)
    except Exception:return None
def end(i,event):
    if store is None or i is None:return
    try:store.end(i,event)
    except Exception:pass
