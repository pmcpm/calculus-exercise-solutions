"""Private SQLite accounting. All prices/amounts are contract-currency micro-units.
Rates are micro-units per million tokens. No request/answer/body/credential stored."""
from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
import hashlib,hmac,json,os,re,secrets,sqlite3,time
from pathlib import Path

TZ=timezone(timedelta(hours=8))
M=1_000_000
MAX=10**13
FREE='cstcloud'
STAGES={'agent','answer','structured_tools','verify_on_demand','embedding','rerank','admin_test','other'}
PKEYS={'currency','day_calls','actor_day_calls','day_money','month_money','input_rate','cache_rate','write_rate','output_rate','flat','input_ceiling','actor_day_questions','admin_day_calls','concurrent_calls'}
DEFAULT=dict(currency='CNY',day_calls=None,actor_day_calls=None,day_money=None,month_money=None,input_rate=None,cache_rate=None,write_rate=None,output_rate=None,flat=0,input_ceiling=None,actor_day_questions=None,admin_day_calls=0,concurrent_calls=2)
STATUS={'done','partial','failed','cancelled','interrupted','no_receipt','open'}
class Limit(Exception):pass
class Invalid(ValueError):pass
class Stale(ValueError):pass
def validate(p):
    if not isinstance(p,dict) or set(p)!=PKEYS or p['currency'] not in {'CNY','USD'}:raise Invalid()
    for k in PKEYS-{'currency'}:
        v=p[k]
        if v is not None and (type(v) is not int or not 0<=v<=(1_000_000 if k in {'actor_day_calls','day_calls','input_ceiling'} else MAX)):raise Invalid()
    if p['flat'] is None or p['admin_day_calls'] is None or p['admin_day_calls']>1000 or p['concurrent_calls'] not in (1,2):raise Invalid()
    if p['actor_day_questions'] is not None and p['actor_day_questions']>1000000:raise Invalid()
    rates=[p[k] for k in ['input_rate','cache_rate','write_rate','output_rate']]
    if any(x is not None for x in rates) and not all(x is not None for x in rates):raise Invalid()
    if (p['day_money'] is not None or p['month_money'] is not None) and (not all(x is not None for x in rates) or not p['input_ceiling']):raise Invalid()
    return p
def numeric(n):
    return type(n) is int and 0<=n<=10**9
def usage_of(v):
    if not isinstance(v,dict):return {}
    o={k:n for k in ('prompt_tokens','completion_tokens','total_tokens') if numeric(n:=v.get(k))}
    # Keep a provider's explicit zero distinct from an absent breakdown.
    d=v.get('prompt_tokens_details')
    d=d if isinstance(d,dict) else {}
    for key,options in [('cached_tokens',(d.get('cached_tokens'),v.get('prompt_cache_hit_tokens'),v.get('cached_tokens'))),
                        ('cache_write_tokens',(d.get('cache_write_tokens'),v.get('cache_creation_input_tokens'),v.get('cache_write_tokens')))]:
        for n in options:
            if numeric(n):o[key]=n;break
    return o
def calculated(p,u):
    i,o=u.get('prompt_tokens'),u.get('completion_tokens')
    if not numeric(i) or not numeric(o) or p['input_rate'] is None:return None,'unpriced' if p['input_rate'] is None else 'no_receipt'
    c,w=u.get('cached_tokens'),u.get('cache_write_tokens')
    if (c or 0)+(w or 0)>i:return None,'inconsistent'
    rates=[p['input_rate']]
    if c is None:rates.append(p['cache_rate'])
    if w is None:rates.append(p['write_rate'])
    # Missing tariff-specific counters: value the unknown part at the highest applicable input rate.
    cost=(i-(c or 0)-(w or 0))*max(rates)+(c or 0)*p['cache_rate']+(w or 0)*p['write_rate']+o*p['output_rate']
    return p['flat']+(cost+M-1)//M,('tariff_upper' if len(set(rates))>1 else 'tariff')
def ceiling(p,maxout):
    if p['input_rate'] is None or not p['input_ceiling'] or not numeric(maxout) or maxout==0:return None
    n=p['input_ceiling']*max(p[k] for k in ['input_rate','cache_rate','write_rate'])+maxout*p['output_rate']
    return p['flat']+(n+M-1)//M
def stamp(t):
    dt=datetime.fromtimestamp(t,TZ)
    return dt.strftime('%Y-%m-%d'),dt.strftime('%Y-%m'),int(t+8*3600)//86400
def limited_code(x):
    return x if isinstance(x,str) and re.fullmatch(r'[a-z0-9_]{1,40}',x) else 'upstream_error'
GUEST_CALLS=5

class Ledger:
    def classroom(self):
        """Install once, leaving subsequent operator edits intact."""
        with self.db(True) as d:
            if d.execute("SELECT 1 FROM usage_audit WHERE what='classroom-v1'").fetchone():return
            rev,p=self.policy(d)
            if p['currency']!='CNY':raise Invalid()
            # Public distribution: operator supplies real rates via the private admin configuration.
            # An unconfigured rate remains unknown rather than being treated as zero.
            caps=dict(actor_day_questions=20,actor_day_calls=60,day_calls=1000,
                      concurrent_calls=2)
            for k,v in caps.items():
                p[k]=v if p[k] is None else min(v,p[k])
            p['input_ceiling']=p['input_ceiling'] or 131072
            validate(p)
            # Older, unpriced rows still have provider token totals. Reserve their
            # conservative cost, without changing the original tariff or invoice.
            month=stamp(self.clock())[1]
            for row in d.execute("SELECT id,inp,outp FROM usage_calls WHERE month=? AND kind='chat' AND quality='unpriced' AND coalesce(invoice,amount,held) IS NULL",(month,)).fetchall():
                hold,_=calculated(p,dict(prompt_tokens=row['inp'],completion_tokens=row['outp']))
                if hold is not None:d.execute("UPDATE usage_calls SET held=? WHERE id=?",(hold,row['id']))
            d.execute("UPDATE usage_cfg SET p=?,rev=? WHERE id=1",(json.dumps(p),rev+1))
            d.execute("INSERT INTO usage_audit(at,what,revision) VALUES(?,'classroom-v1',?)",(int(self.clock()),rev+1))
    @staticmethod
    def guest_used(d,actor):
        return d.execute("SELECT count(*) FROM usage_calls WHERE kind='chat' AND account=0 AND actor=? AND stage!='admin_test'",(actor,)).fetchone()[0]
    def guest_exhausted(self,who):
        if who[1]:return False
        with self.db() as d:return self.guest_used(d,who[0])>=GUEST_CALLS

    def __init__(self,path,hard,clock=time.time):
        self.path=Path(path)
        self.hard=int(hard)
        if not 0<=self.hard<=1_000_000:raise Invalid()
        self.clock=clock
        with self.db() as d:
            d.execute('PRAGMA journal_mode=WAL')
            d.executescript('''
            CREATE TABLE IF NOT EXISTS counters(k TEXT PRIMARY KEY,tick INTEGER,n INTEGER);
            CREATE TABLE IF NOT EXISTS usage_cfg(id INTEGER PRIMARY KEY CHECK(id=1),rev INTEGER NOT NULL,p TEXT NOT NULL,seed BLOB NOT NULL,started INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS usage_calls(id INTEGER PRIMARY KEY,at INTEGER NOT NULL,day TEXT NOT NULL,month TEXT NOT NULL,
             kind TEXT NOT NULL, model TEXT NOT NULL, stage TEXT NOT NULL,actor TEXT NOT NULL,account INTEGER NOT NULL,turn TEXT NOT NULL,attempt TEXT NOT NULL,retry INTEGER NOT NULL,
             rev INTEGER NOT NULL, tariff TEXT NOT NULL,maxout INTEGER,held INTEGER,amount INTEGER,invoice INTEGER,
             quality TEXT NOT NULL,status TEXT NOT NULL,error TEXT,elapsed_ms INTEGER,inp INTEGER,outp INTEGER,total INTEGER,cached INTEGER,written INTEGER);
            CREATE INDEX IF NOT EXISTS usage_period ON usage_calls(month,day,kind);
            CREATE INDEX IF NOT EXISTS usage_guest ON usage_calls(actor,kind) WHERE account=0;
            CREATE INDEX IF NOT EXISTS usage_actor ON usage_calls(day,actor,kind);
            CREATE INDEX IF NOT EXISTS usage_turn ON usage_calls(turn,attempt);
            CREATE TABLE IF NOT EXISTS usage_questions(id INTEGER PRIMARY KEY,at INTEGER NOT NULL,day TEXT NOT NULL,actor TEXT NOT NULL,turn TEXT NOT NULL,attempt TEXT NOT NULL,local_quota INTEGER NOT NULL,status TEXT NOT NULL,ttft INTEGER,elapsed INTEGER);
            CREATE INDEX IF NOT EXISTS usage_question_actor ON usage_questions(day,actor,turn);
            CREATE TABLE IF NOT EXISTS usage_audit(id INTEGER PRIMARY KEY,at INTEGER NOT NULL,what TEXT NOT NULL,revision INTEGER,call_id INTEGER,old_amount INTEGER,new_amount INTEGER);
            ''')
            d.execute('INSERT OR IGNORE INTO usage_cfg VALUES(1,1,?,?,?)',(json.dumps(DEFAULT),os.urandom(32),int(self.clock())))
            self.seed=d.execute('SELECT seed FROM usage_cfg').fetchone()[0]
    @contextmanager
    def db(self,write=False):
        d=sqlite3.connect(self.path,timeout=5,isolation_level=None);d.row_factory=sqlite3.Row
        try:
            if write:d.execute('BEGIN IMMEDIATE')
            yield d
            if write:d.execute('COMMIT')
        finally:d.close()
    def tag(self,label,*fields):
        v=json.dumps([label,*fields],ensure_ascii=False,separators=(',',':')).encode()
        return hmac.new(self.seed,v,hashlib.sha256).hexdigest()[:32]
    def identity(self,browser,account,turn=None,attempt=None):
        a=bool(isinstance(account,str) and account)
        return (self.tag('user' if a else 'guest-v1',account if a else browser),int(a),
            self.tag('turn',browser,*turn) if turn else '',
            self.tag('attempt',browser,*turn,attempt) if turn and attempt else '')
    def policy(self,d):
        r=d.execute('SELECT rev,p FROM usage_cfg WHERE id=1').fetchone()
        return r['rev'],{**DEFAULT,**json.loads(r['p'])}
    def configure(self,rev,p):
        validate(p)
        with self.db(True) as d:
            old,previous=self.policy(d)
            if type(rev) is not int or old!=rev:raise Stale()
            if p['currency']!=previous['currency'] and d.execute("SELECT 1 FROM usage_calls WHERE kind='chat' AND (held IS NOT NULL OR amount IS NOT NULL OR invoice IS NOT NULL) LIMIT 1").fetchone():raise Invalid()
            d.execute('UPDATE usage_cfg SET rev=?,p=? WHERE id=1',(old+1,json.dumps(p)))
            d.execute("INSERT INTO usage_audit(at,what,revision) VALUES(?,'policy',?)",(int(self.clock()),old+1))
        return old+1
    def start_question(self,who):
        actor,_,turn,attempt=who;now=self.clock();day,_,_=stamp(now)
        turn=turn or secrets.token_hex(16);attempt=attempt or secrets.token_hex(16)
        with self.db(True) as d:
            _,p=self.policy(d)
            prev=d.execute('SELECT local_quota FROM usage_questions WHERE day=? AND actor=? AND turn=? ORDER BY id LIMIT 1',(day,actor,turn)).fetchone()
            over=bool(prev[0]) if prev else False
            if who[1] and prev is None and p['actor_day_questions'] is not None:
                used=d.execute('SELECT count(DISTINCT turn) FROM usage_questions WHERE day=? AND actor=? AND local_quota=0',(day,actor)).fetchone()[0]
                over=used>=p['actor_day_questions']
            i=d.execute("INSERT INTO usage_questions(at,day,actor,turn,attempt,local_quota,status) VALUES(?,?,?,?,?,?,'open')",(int(now),day,actor,turn,attempt,int(over))).lastrowid
        return i,over
    def finish_question(self,i,status,ttft,elapsed):
        if status not in {'answer','partial','evidence_only','clarify','error','budget_local','other'}:status='other'
        with self.db(True) as d:d.execute("UPDATE usage_questions SET status=?,ttft=?,elapsed=? WHERE id=? AND status='open'",(status,ttft if numeric(ttft) else None,elapsed if numeric(elapsed) else None,i))
    def reserve(self,kind,model,stage,identity,maxout=None,input_bytes=0):
        if kind not in {'chat',FREE}:raise Invalid()
        if not isinstance(model,str) or not re.fullmatch(r'[\w./:-]{1,100}',model):raise Invalid()
        t=self.clock();day,month,slot=stamp(t);actor,account,turn,attempt=identity
        with self.db(True) as d:
            rev,p=self.policy(d); bound=0 if kind==FREE else ceiling({**p,"input_ceiling":max(p["input_ceiling"] or 0,input_bytes+4096)} if p["input_ceiling"] else p,maxout)
            if kind=='chat':
                if stage!='admin_test' and not account and self.guest_used(d,actor)>=GUEST_CALLS:raise Limit('guest_quota')
                if stage=='admin_test' and d.execute("SELECT count(*) FROM usage_calls WHERE day=? AND stage='admin_test'",(day,)).fetchone()[0]>=p['admin_day_calls']:raise Limit('admin_tests')
                # Provider timeouts are capped at 600 s. Stale leases no longer block concurrency,
                # but their monetary reservation persists until the provider receipt or manual audit.
                if d.execute("SELECT count(*) FROM usage_calls WHERE kind='chat' AND status='open' AND invoice IS NULL AND at>=?",(int(t)-900,)).fetchone()[0]>=p['concurrent_calls']:raise Limit('concurrent_calls')
                row=d.execute("SELECT n FROM counters WHERE k='day' AND tick=?",(slot,)).fetchone()
                used=row[0] if row else 0
                if used>=min(self.hard,p['day_calls'] if p['day_calls'] is not None else self.hard):raise Limit('daily_calls')
                if account and p['actor_day_calls'] is not None and d.execute("SELECT count(*) FROM usage_calls WHERE day=? AND kind='chat' AND actor=?",(day,actor)).fetchone()[0]>=p['actor_day_calls']:raise Limit('actor_calls')
                for col,val,k in [('day',day,'day_money'),('month',month,'month_money')]:
                    if p[k] is None:continue
                    row=d.execute("SELECT coalesce(sum(coalesce(invoice,amount,held)),0),count(*)-count(coalesce(invoice,amount,held)) FROM usage_calls WHERE kind='chat' AND "+col+"=?",(val,)).fetchone()
                    if row[1] or bound is None:raise Limit('uncosted_calls')
                    if bound+row[0]>p[k]:raise Limit(k)
                d.execute("INSERT OR REPLACE INTO counters(k,tick,n) VALUES('day',?,?)",(slot,used+1))
            retry=bool(turn and attempt and d.execute("SELECT 1 FROM usage_calls WHERE turn=? AND attempt<>'' AND attempt<>? LIMIT 1",(turn,attempt)).fetchone())
            return d.execute('''INSERT INTO usage_calls(at,day,month,kind,model,stage,actor,account,turn,attempt,retry,rev,tariff,maxout,held,quality,status)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'open')''',(int(t),day,month,kind,model,stage if stage in STAGES else 'other',actor,account,turn,attempt,int(retry),rev,json.dumps(p),maxout,bound,'free' if kind==FREE else 'reserved')).lastrowid
    def finish(self,id,status,usage,elapsed,error=None):
        if status not in STATUS-{'open'}:raise Invalid()
        u=usage_of(usage)
        with self.db(True) as d:
            r=d.execute('SELECT * FROM usage_calls WHERE id=?',(id,)).fetchone()
            if not r or r['status']!='open':return False
            zero=r['kind']==FREE
            amount,quality=(0,'free') if zero else calculated(json.loads(r['tariff']),u)
            if quality in ('unpriced','no_receipt') and not ('prompt_tokens' in u and 'completion_tokens' in u) and not zero:
                quality='no_receipt'
            d.execute('''UPDATE usage_calls SET amount=?,quality=?,status=?,error=?,elapsed_ms=?,inp=?,outp=?,total=?,cached=?,written=? WHERE id=?''',
                (amount,quality,status,limited_code(error) if error else None,max(0,int(elapsed)),
                 *[u.get(k) for k in ('prompt_tokens','completion_tokens','total_tokens','cached_tokens','cache_write_tokens')],id))
            return True
    def reconcile(self,id,amount,rev):
        if not numeric(id) or type(amount) is not int or not 0<=amount<=MAX or type(rev) is not int:raise Invalid()
        with self.db(True) as d:
            v,_=self.policy(d)
            if v!=rev:raise Stale()
            r=d.execute("SELECT * FROM usage_calls WHERE id=? AND kind='chat'",(id,)).fetchone()
            # In-flight holds cannot be released; stale/crash reservations stay held for at least 24h.
            if not r or (r['status']=='open' and self.clock()-r['at']<86400):raise Invalid()
            if r['invoice'] is not None:raise Invalid() # immutable confirmation, no double release
            d.execute('UPDATE usage_calls SET invoice=? WHERE id=?',(amount,id))
            d.execute("INSERT INTO usage_audit(at,what,revision,call_id,old_amount,new_amount) VALUES(?,'invoice',?,?,?,?)",(int(self.clock()),v,id,r['amount'] if r['amount'] is not None else r['held'],amount))
    def overview(self,when=None):
        day,month,slot=stamp(self.clock())
        if when is None:when=day
        try:dt=datetime.strptime(when,'%Y-%m-%d').replace(tzinfo=TZ)
        except (ValueError,TypeError):raise Invalid() from None
        if dt.strftime('%Y-%m-%d')!=when:raise Invalid()
        fields="""count(*) calls,coalesce(sum(kind='chat'),0) paid_calls,
            coalesce(sum(kind='cstcloud'),0) retrieval_calls,coalesce(sum(retry),0) retry_calls,
            coalesce(sum(status='open'),0) open_calls,coalesce(sum(invoice is not null),0) reconciled_calls,
            coalesce(sum(kind='chat' AND (inp IS NULL OR outp IS NULL)),0) missing_usage,
            coalesce(sum(inp),0) reported_input,coalesce(sum(outp),0) reported_output,
            coalesce(sum(coalesce(invoice,amount,held)),0) budget_occupied,
            coalesce(sum(invoice),0) confirmed,coalesce(sum(case when invoice is null then amount end),0) tariff_amount,
            coalesce(sum(case when invoice is null and amount is null then held end),0) unresolved_holds,
            coalesce(sum(kind='chat' and invoice is null and amount is null and held is null),0) unpriced"""
        # Consistent read snapshot, including policy and counters.
        with self.db() as d:
            d.execute('BEGIN')
            rev,p=self.policy(d); c=d.execute("SELECT n FROM counters WHERE k='day' AND tick=?",(slot,)).fetchone()
            qr=dict(d.execute("""SELECT count(distinct actor) participants,count(distinct actor||':'||turn) questions,count(*) attempts,coalesce(sum(local_quota),0) soft_limited_attempts,
                count(ttft) ttft_samples,round(avg(ttft)) mean_ttft_ms,coalesce(sum(status='error'),0) failed_answers,coalesce(sum(status='budget_local'),0) local_answers,
                coalesce(sum(status='open'),0) active_answers FROM usage_questions WHERE day=?""",(when,)).fetchone())
            failure=d.execute("SELECT coalesce(sum(status in ('failed','interrupted')),0),coalesce(sum(status not in ('open','cancelled')),0) FROM usage_calls WHERE kind='chat' AND day=?",(when,)).fetchone()
            qr.update(upstream_failures=failure[0],upstream_finished_or_failed=failure[1])
            return dict(questions=qr,day=when,today=day,month=when[:7],currency=p['currency'],revision=rev,policy=p,
                guest_calls=GUEST_CALLS,hard_calls=self.hard,today_gate_used=c[0] if c else 0,coverage_since=d.execute('SELECT started FROM usage_cfg').fetchone()[0],
                daily=dict(d.execute('SELECT '+fields+' FROM usage_calls WHERE day=?',(when,)).fetchone()),
                monthly=dict(d.execute('SELECT '+fields+' FROM usage_calls WHERE month=?',(when[:7],)).fetchone()),
                groups=[dict(x) for x in d.execute('SELECT kind,model,stage,status,'+fields+' FROM usage_calls WHERE day=? GROUP BY kind,model,stage,status ORDER BY calls DESC',(when,))],
                recent=[dict(x) for x in d.execute('SELECT id,at,kind,model,stage,retry,status,error,elapsed_ms,inp,outp,cached,written,quality,amount,invoice,held FROM usage_calls WHERE day=? ORDER BY id DESC LIMIT 100',(when,))])
