"""Unified loopback entry, injectable ASGI harness, and dedicated static assets."""
from __future__ import annotations

import argparse
from functools import lru_cache
import json
import os
from pathlib import Path
from time import monotonic

from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

import hashlib
from ..stage3_dialogue_state import DialogueError

from ..stage3_provider import EMBED_MODEL,RERANK_MODEL,ProviderError as RetrievalError
from .engine import AnswerEngine
from .journal import Journal
from .provider import ApinebulaProvider, CHAT_MODEL, ProviderError
from .schema import CONTRACT,QAAsk,VerifyAsk,SELECTION_MAX,SPAN_MAX
from .sessions import History,SessionRegistry,TTL

ROOT=Path(__file__).resolve().parents[2]
WEB_LAYERS=("qa-agent-web",)
_UNSET=object()


class TeachingStatic(StaticFiles):
    async def get_response(self,path,scope):
        r=await super().get_response(path,scope)
        if path.endswith((".html",".css",".js")) or not Path(path).suffix:
            r.headers["Cache-Control"]="no-cache, must-revalidate"
        r.headers["X-Content-Type-Options"]="nosniff"
        return r


def _os_state():
    return Path(os.getenv("LOCALAPPDATA") or Path.home())/"calculus-stage2"


def _mount(app,root,web_root=None):
    layers=[Path(web_root).resolve()] if web_root else []
    layers.extend(root/"kg"/"local"/s for s in WEB_LAYERS)
    for path,rel in (("/docs","docs"),("/kg/local/stage2","kg/local/stage2")):
        obj=TeachingStatic(directory=root/rel,html=path=="/docs")
        obj.all_directories=[str(z/rel) for z in [*layers,root] if (z/rel).is_dir()]
        app.mount(path,obj,name="qa-"+rel.replace("/","-"))



def create_app(*,authorize,root=ROOT,corpus=None,model=_UNSET,state_dir=_UNSET,legacy_dir=_UNSET,web_root=None):
    root=Path(root).resolve()
    result=FastAPI(title="高等数学教材问答",docs_url=None,redoc_url=None,openapi_url=None)

    @lru_cache(maxsize=1)
    def dependencies():
        from .retrieval import Corpus
        if corpus is None:
            retrieval=None
            try:
                if os.getenv("QA_DISABLE_RETRIEVAL_MODELS")!="1":
                    from .fulltext_index import FullTextQwen
                    retrieval=FullTextQwen(chat_model="qwen3.5")
            except (RetrievalError,OSError,ValueError):pass
            lib=Corpus(root,retrieval)
        else:lib=corpus
        gen=model
        if gen is _UNSET:
            try:gen=ApinebulaProvider.from_project()
            except ProviderError:gen=None
        return lib,gen,AnswerEngine(lib,gen,use_retrieval_models=os.getenv("QA_DISABLE_RETRIEVAL_MODELS")!="1")

    journal=Journal(root/"kg/local/qa-logs") if (
        state_dir is _UNSET and os.getenv("QA_SAVE_LOGS","1")!="0") else None

    @lru_cache(maxsize=1)
    def sessions():
        _,_,engine=dependencies()
        folder=Path(os.environ["QA_AGENT_STATE_DIR"]) if state_dir is _UNSET and os.environ.get("QA_AGENT_STATE_DIR") \
            else _os_state()/"qa-agent-v2" if state_dir is _UNSET else state_dir
        old=_os_state()/"dialogue" if legacy_dir is _UNSET else legacy_dir
        return SessionRegistry(History(folder,old),engine,journal)

    result.state.dependencies=dependencies
    result.state.sessions=sessions

    @result.get("/api/chat/status")
    def status(req:Request):
        response={"available":False,"provider":"apinebula","model":CHAT_MODEL,
               "embedding_model":EMBED_MODEL,"rerank_model":RERANK_MODEL,
               "chat_contract":CONTRACT,"dialogue_contract":CONTRACT,"delta_supported":True,"streaming_supported":True,
               "verify_on_demand":True,"review_required":False,"thinking_required":False,
               "attempt_replay_supported":True,"attempt_replay_seconds":TTL,"focus_receipt_supported":False,
               "history_max_turns":6,"history_max_characters":7400,"reader_section_supported":True,
               "selection_spans_supported":True,"selection_span_max_chars":SPAN_MAX,"selection_total_max_chars":SELECTION_MAX,
               "source_groups_supported":True,"explicit_body_supported":True,"exam_frequency_supported":True,
               "chapter_review_supported":True,"graph_review_supported":True,"active_requests":0}
        import quality_log
        response["quality_log_available"]=quality_log.store is not None
        if sessions.cache_info().currsize:response["active_requests"]=sessions().active_count()
        try:
            lib,gen,_=dependencies()
            idx=getattr(lib,"index_status",None)
            index=idx() if callable(idx) else {}
            response.update(available=True,index=index,online_advice_available=gen is not None,
                native_tools_supported=getattr(gen,"native_tools_supported",None) if gen else None,
                lexical_retrieval_available=True)
        except (OSError,ImportError,ValueError):
            response.update(error={"code":"local_index","message":"本机教材索引暂未就绪。"})
        return response

    def begin(q,req):
        token=authorize(req)
        # Only notice from the authenticated connection authorizes quality recording.
        q.quality_opt_in=getattr(req.state,'quality_notice',False) is True
        from usage_runtime import bind
        bind(req,token,q)
        if q.conversation_id:
            q.conversation_id=hashlib.sha256((token+q.conversation_id).encode()).hexdigest()
        if hasattr(q,"debug_evidence"): q.debug_evidence=False
        try:return sessions().start(q)
        except DialogueError as exc:raise HTTPException(exc.status,exc.public()) from None
        except (OSError,ImportError,ValueError):
            raise HTTPException(503,{"code":"local_index","message":"本机教材索引或历史凭据暂未就绪。"}) from None

    @result.post("/api/chat/stream")
    def stream(q:QAAsk,req:Request):
        job=begin(q,req)
        try:last=max(0,int(req.headers.get("Last-Event-Id","0")))
        except ValueError:last=0
        with job.cv:
            last=min(last,len(job.events))
            if job.terminal and last>=len(job.events):last=max(0,len(job.events)-1)
        def entries():
            seq=last
            while True:
                arrived,end=job.next(seq,timeout=3)
                if not arrived and not end:
                    ms=round((monotonic()-job.started)*1000)
                    yield json.dumps({"event":"heartbeat","seconds":ms//1000,"elapsed_ms":ms},ensure_ascii=False)+"\n"
                for v in arrived:
                    seq=v["seq"]
                    yield json.dumps(v,ensure_ascii=False,separators=(",",":"))+"\n"
                if end:return
        return StreamingResponse(entries(),media_type="application/x-ndjson",
                         headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Accel-Buffering":"no"})

    @result.post("/api/chat/answer")
    def answer(q:QAAsk,req:Request):
        job=begin(q,req)
        seq=0
        while True:
            arrived,end=job.next(seq)
            for v in arrived:
                seq=v["seq"]
                if v["event"]=="answer":return v["data"]
                if v["event"]=="error":raise HTTPException(429 if (v.get("detail") or {}).get("code")=="budget_exhausted" else 503,v.get("detail"))
            if end:raise HTTPException(503,{"code":"missing_answer","message":"本机没有返回答复。"})

    @result.post("/api/chat/verify")
    def verify(q:VerifyAsk,req:Request):
        token=authorize(req)
        from usage_runtime import bind
        bind(req,token,q)
        if q.conversation_id:
            q.conversation_id=hashlib.sha256((token+q.conversation_id).encode()).hexdigest()
        if hasattr(q,"debug_evidence"): q.debug_evidence=False
        try:return sessions().verify(q)
        except ProviderError as err:raise HTTPException(err.status or 503,err.public()) from None
        except DialogueError as exc:raise HTTPException(exc.status,exc.public()) from None

    _mount(result,root,web_root)
    return result

