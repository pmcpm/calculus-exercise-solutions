"""Backend hooks only. Never import into Pages or public static assets."""
from contextvars import ContextVar
import hmac,json,os,sqlite3,time,secrets
from pathlib import Path
from usage_ledger import Ledger,Limit,Invalid,STAGES
_ctx=ContextVar('billing_request',default=None)
_phase=ContextVar('billing_phase',default='other')
_count=ContextVar('billing_attempt_count',default=None)
ledger=None
durable=False
def setup(state,hard,*,is_durable):
    global ledger,durable
    durable=bool(is_durable)
    try:ledger=Ledger(Path(state)/'limits.db',hard)
    except (sqlite3.Error,OSError,Invalid):ledger=None
    return ledger
def bind(req,browser,q):
    if ledger is None:return
    account=getattr(req.state,'account_subject',None)
    subject=getattr(req.app.state,'account_subject',None)
    if not account and callable(subject) and req.headers.get('sec-fetch-site','same-origin')=='same-origin':
        account=subject(req) # no identity from request JSON; Pages receives no first-party cookie
    cid=getattr(q,'conversation_id',None);tid=getattr(q,'turn_id',None);aid=getattr(q,'attempt_id',None)
    _ctx.set(ledger.identity(browser,account,(cid,tid) if cid and tid else None,aid))
def identity():
    return _ctx.get() or ledger.identity('unscoped',None)
def stage_stream(stage,stream,*a,**kw):
    token=_phase.set(stage if stage in STAGES else 'other')
    try:yield from stream(*a,**kw)
    finally:_phase.reset(token)
class BillingTransport:
    """An admission is taken in pump.open, never on HTTP page receipt or SSE replay."""
    def __init__(self,base,body,err):
        self.base,self.err=base,err
        data=json.loads(body);self.model=data['model'];self.maxout=data.get('max_tokens')
        self.size=len(body);self.ctx=identity() if ledger is not None else None
        self.phase=_phase.get();self.count=_count.get();self.id=None;self.finished=False
        self.code=None;self.aborted=False;self.start=0
    def open(self):
        if ledger is None or not durable:
            raise self.err('chat','budget_storage','费用账本不可持久保存，在线回答已暂停。',status=503)
        try:self.id=ledger.reserve('chat',self.model,self.phase,self.ctx,self.maxout,self.size)
        except Limit as why:
            if str(why)=='guest_quota':raise self.err('chat','guest_quota','游客的 5 次 AI 调用已用完，请在「我的学习」绑定账号后继续。',status=429) from None
            if str(why)=='actor_calls':raise self.err('chat','account_calls','今天的个人 AI 调用次数已用完，明天再来吧。',status=429) from None
            if str(why)=='concurrent_calls':raise self.err('chat','budget_busy','在线答疑席位正在使用，请稍后重试。',status=429) from None
            raise self.err('chat','budget_exhausted','本期在线答疑额度已用完。',status=429) from None
        except (Invalid,sqlite3.Error,OSError):
            raise self.err('chat','budget_storage','费用账本暂时不可用，在线回答已暂停。',status=503) from None
        self.start=time.monotonic()
        if self.count is not None:self.count[0]+=1
        return self.base.open()
    def mark_error(self,exc):
        self.code=getattr(exc,'code','upstream_error')
    def _finish(self,status,u=None):
        if self.id is None or self.finished:return
        try:
            ledger.finish(self.id,status,u or {},(time.monotonic()-self.start)*1000,self.code)
            self.finished=True
        except (sqlite3.Error,OSError,Invalid):
            pass # durable admission remains occupied and visible for reconciliation
    def done(self,event):
        self._finish('partial' if event.get('partial') else 'done',event.get('usage'))
    def abort(self):
        self.aborted=True
        return self.base.abort()
    def close(self):
        try:return self.base.close()
        finally:
            self._finish('cancelled' if self.code=='cancelled' or (self.aborted and not self.code)
                         else 'failed' if self.code else 'interrupted')
def start_question():
    if ledger is None or not durable:return None,'budget_storage'
    try:
        who=identity()
        if ledger.guest_exhausted(who):return None,'guest_quota'
        i,limited=ledger.start_question(who)
        return i,'question_quota' if limited else ''
    except (sqlite3.Error,OSError,Invalid):return None,'budget_storage'
def answer_with_budget(engine,q,past,emit,cancel,question):
    from server.qa_agent.provider import ProviderError
    i,reason=question;start=time.monotonic();count=[0];ctok=_count.set(count)
    messages={'guest_quota':'游客的 5 次 AI 调用已用完，请在「我的学习」绑定账号后继续。','account_calls':'今天的个人 AI 调用次数已用完，明天再来吧。','budget_storage':'在线用量记录暂不可用。','question_quota':'今日的在线提问额度已用完。','budget_busy':'在线答疑席位正在使用。','budget_exhausted':'本期在线答疑额度已用完。'}
    result=None
    try:
        if not reason:
            try:
                result,snap=engine.answer(q,past,emit,cancel,keep_snapshot=True)
                if count[0] and ledger.guest_exhausted(identity()):result['guest_exhausted']=True
                return result,snap
            except ProviderError as e:
                if e.code not in messages:raise
                reason=e.code
        # Re-run only the built-in local evidence path. Explicitly turn off paid generation,
        # optional Qwen retrieval and verification; never disguise a template as an LLM reply.
        from server.qa_agent.engine import AnswerEngine
        q0=q.model_copy(update={'model_budget':0,'verify':False})
        local=AnswerEngine(engine.corpus,model=None,use_retrieval_models=False)
        result,snap=local.answer(q0,past,lambda e:None,cancel,keep_snapshot=True)
        has_sources=bool(result.get('citations') or any(g.get('items') for g in result.get('source_groups',[])))
        if reason=='guest_quota' and count[0]:
            messages[reason]='这次回答还没完成，游客的 5 次 AI 调用已用完。请在「我的学习」绑定账号后重新提问。'
        note=messages[reason]+('已切换为教材检索，相关原文见下方引用。' if has_sources else '本次没有找到可展示的原文。')
        result.update(markdown=note,body=[{'text':note,'citation_ids':[]}],origin='verified_local',completion='evidence_only',llm_called=bool(count[0]),budget_mode='local_only',budget_reason=reason,model=None,served_model=None,provider=None)
        result['metrics']['model_call_count']=count[0]
        snap['markdown']=note
        return result,snap
    finally:
        _count.reset(ctok)
        if i is not None and ledger is not None:
            metrics=(result or {}).get('metrics',{})
            try:ledger.finish_question(i,'budget_local' if reason else (result or {}).get('completion','error'),metrics.get('ttft_ms') if not reason else None,int((time.monotonic()-start)*1000))
            except (sqlite3.Error,OSError,Invalid):pass
def admin_test(model):
    if ledger is None or not durable or model is None:raise Limit('disabled')
    a=_ctx.set(ledger.identity('administrator-synthetic-test',None));b=_phase.set('admin_test')
    try:
        for event in model.stream([{'role':'user','content':'计算 1+1，只答数字。'}],max_tokens=16,timeout_s=20):
            if event.get('type')=='done':return {'ok':True,'ttft_ms':event.get('ttft_ms'),'has_usage':bool(event.get('usage'))}
        return {'ok':False}
    finally:_ctx.reset(a);_phase.reset(b)
def metered(base,err):
    class Metered(base):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            factory=self._transport_factory
            self._transport_factory=lambda key,body,timeout: BillingTransport(factory(key,body,timeout),body,err)
    return Metered
def retrieval(call,method,path,payload):
    if path not in ('/embeddings','/rerank') or ledger is None:return call(method,path,payload)
    kind='embedding' if path=='/embeddings' else 'rerank'
    m=(payload or {}).get('model','unknown');start=time.monotonic();i=None
    try:i=ledger.reserve('cstcloud',m,kind,identity())
    except (Invalid,sqlite3.Error,OSError):pass # project confirms these two calls are free
    def end(status,usage=None,error=None):
        if i is None:return
        try:ledger.finish(i,status,usage or {},(time.monotonic()-start)*1000,error)
        except (Invalid,sqlite3.Error,OSError):pass
    try:r=call(method,path,payload)
    except Exception:
        end('failed',error='retrieval_error');raise
    end('done',r.get('usage') if isinstance(r,dict) else None)
    return r
