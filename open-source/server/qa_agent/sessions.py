"""Replay and signed, bounded dialogue summaries; no semantic state machine or stored chat body."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import closing
from dataclasses import dataclass,field
import hmac
from pathlib import Path
import secrets
import sqlite3
from threading import BoundedSemaphore,Event,Lock,Thread
from time import monotonic

from ..stage3_dialogue_state import DialogueError,HistoryTurn,Job,TurnHeads,_encode,_fingerprint,_key_file
from .provider import ProviderError
from .schema import CONTRACT

TTL=1800
MAX_JOBS=64
MAX_HISTORY_CHARS=7400


def _proof(key,conversation,d):
    return hmac.digest(key,_encode(["calculus-dialogue-v1",conversation,d]),"sha256").hex()


def _summary(text,cap):
    text=str(text or "").strip()
    if len(text)<=cap:return text
    boundary=max(text.rfind("\n\n",0,cap),text.rfind("。",0,cap),text.rfind("；",0,cap))
    if boundary>=cap//3:return text[:boundary+1].strip()
    return text[:cap].rstrip()+"…"


class PreviousReader:
    """Read only the verified history supplied by this browser; never open any raw conversation store."""
    def __init__(self,path):
        self.folder=Path(path) if path else None

    def valid(self,conversation,record,receipt):
        if not self.folder:return False
        path=self.folder/"accepted-turns.sqlite3"
        try:
            if not path.is_file() or not (self.folder/"receipt.key").is_file():return False
            key=(self.folder/"receipt.key").read_bytes()
            if len(key)!=32 or not hmac.compare_digest(receipt,_proof(key,conversation,record)):return False
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
                row=db.execute("SELECT tag,latest FROM heads WHERE lane=? AND n=?",
                               (_fingerprint(conversation),record["turn_no"])).fetchone()
                return row==(_fingerprint(record["turn_id"]),_fingerprint(record["attempt_id"]))
        except (OSError,sqlite3.Error,ValueError):return False


class History:
    def __init__(self,path=None,legacy=None):
        path=Path(path) if path else None
        self.heads=TurnHeads(path/"accepted-turns.sqlite3" if path else None)
        self.key=_key_file(path/"receipt.key") if path else secrets.token_bytes(32)
        self.legacy=PreviousReader(legacy)

    def verify(self,q):
        if not q.identity:return []
        conv,turn,_,number=q.identity
        items=[]
        for raw in q.history:
            try:h=HistoryTurn.model_validate(raw)
            except ValueError:continue
            if h.turn_no>=number or h.turn_id==turn:continue
            items.append(h)
        chosen=[];seen=set();room=MAX_HISTORY_CHARS
        for h in sorted(items,key=lambda x:x.turn_no,reverse=True):
            if h.turn_no in seen:continue
            value=h.model_dump(exclude={"receipt"})
            own=hmac.compare_digest(h.receipt,_proof(self.key,conv,value))
            if not own and not self.legacy.valid(conv,value,h.receipt):continue
            if own and not self.heads.current(conv,h.turn_id,h.turn_no,h.attempt_id):continue
            if own and h.parent_turn_no and h.parent_attempt_id and not self.heads.parent_is_current(conv,h.parent_turn_no,h.parent_attempt_id):
                # An older newly signed branch may have been replaced. Never replay a dependent answer as current.
                continue
            size=len(h.question)+len(h.answer)+sum(map(len,[*h.source_ids,*h.ids]))
            if size>room:continue
            seen.add(h.turn_no);room-=size
            chosen.append({**value,"_local":own})
        return list(reversed(chosen))

    def issue(self,q,r,prior):
        if not q.identity or r.get("completion")!="answer" or not r.get("markdown"):return None
        if r.get("origin") not in {"verified_local","model_answer","model_reviewed","mixed"}:return None
        conv,turn,attempt,no=q.identity
        parent=prior[-1] if prior and prior[-1].get("_local") else None
        keys=list(dict.fromkeys(z["id"] for z in r.get("citations",[]) if isinstance(z,dict) and
                               isinstance(z.get("id"),str) and len(z["id"])<=180))[:8]
        focus=list(dict.fromkeys(f.get("term_id") for f in r.get("facts",[]) if f.get("kind")=="exam_statistics" and f.get("term_id")))
        ids=list(dict.fromkeys(z for z in [*(focus if len(focus)==1 else []),*q.ids,*r.get("root_ids",[])] if isinstance(z,str) and len(z)<=180))[:4]
        record={"turn_id":turn,"attempt_id":attempt,"turn_no":no,"question":_summary(q.question,1160),
                "answer":_summary(r["markdown"],1360),"ids":ids,"source_ids":keys,"selected_text":"",
                "parent_attempt_id":parent["attempt_id"] if parent else "",
                "parent_turn_no":parent["turn_no"] if parent else 0}
        if not self.heads.promote(conv,turn,no,attempt):return None
        return {**record,"receipt":_proof(self.key,conv,record)}


@dataclass
class Active:
    job:Job
    signal:Event=field(default_factory=Event)
    verification_token:str|None=None
    snapshot:dict|None=None
    verification_result:dict|None=None
    verification_running:bool=False


class SessionRegistry:
    def __init__(self,history,engine,journal=None):
        self.journal=journal
        self.history=history;self.engine=engine
        self.lock=Lock()
        self.maximum=BoundedSemaphore(2)
        self.reviews=BoundedSemaphore(1)
        self.jobs=OrderedDict()

    def active_count(self):
        with self.lock:return sum(not a.job.terminal or a.verification_running for a in self.jobs.values())

    def _prune(self):
        t=monotonic()
        for k,a in list(self.jobs.items()):
            if a.job.finished is not None and not a.verification_running and (t-a.job.finished>TTL or len(self.jobs)>=MAX_JOBS):
                self.jobs.pop(k,None)

    def start(self,q):
        ident=q.identity
        key=ident[:3] if ident else ("temporary-"+secrets.token_urlsafe(14),)
        fp=_fingerprint(q.model_dump(mode="json"))
        with self.lock:
            self._prune()
            existing=self.jobs.get(key)
            if existing:
                if not hmac.compare_digest(existing.job.fingerprint,fp):
                    raise DialogueError("attempt_conflict","这次尝试的问题已发生变化，请用新的重试。")
                return existing.job
            if ident and self.history.heads.accepted(ident[0],ident[1],ident[3],ident[2]):
                raise DialogueError("attempt_expired","这次回答已超出继续等待的窗口，可以重新生成。",410)
            if any(k[:2]==key[:2] and not a.job.terminal for k,a in self.jobs.items()):
                raise DialogueError("attempt_running","这道题还在回答，可以继续等待。",409)
            if not self.maximum.acquire(blocking=False):
                raise DialogueError("local_busy","同时答疑数量已满，请稍后继续。",429)
            try:
                from usage_runtime import start_question
                _p1_question=start_question()
                if ident:self.history.heads.set(ident[0],ident[1],ident[3],ident[2])
                active=Active(Job(fp))
                active.p1_question=_p1_question
                self.jobs[key]=active
                active.job.emit({"event":"start","contract":CONTRACT})
                Thread(target=__import__("contextvars").copy_context().run,args=(self._run,key,active,q),daemon=True,name="qa-agent-answer").start()
                return active.job
            except BaseException:
                self.maximum.release()
                raise

    def _run(self,key,a,q):
        import quality_log
        trace_id=quality_log.begin(q)
        event=None
        try:
            past=self.history.verify(q)
            from usage_runtime import answer_with_budget
            result,snapshot=answer_with_budget(self.engine,q,past,a.job.emit,a.signal,a.p1_question)
            result["history_turn"]=self.history.issue(q,result,past)
            # No answer body in SQLite. A holder of the matching opaque token can request one review while this job is alive.
            if q.identity and result["completion"] in {"answer","partial"} and result.get("markdown"):
                with self.lock:
                    a.snapshot=snapshot
                    a.verification_token=secrets.token_urlsafe(35)
                    result["verification_receipt"]=a.verification_token
                    if q.verify and result.get("review"):a.verification_result=result["review"]
            event={"event":"answer","data":result}
        except (ProviderError,DialogueError) as err:
            event={"event":"error","detail":err.public()}
        except Exception:
            event={"event":"error","detail":{"code":"local_error","message":"本机没有完成这次问答。"}}
        finally:
            quality_log.end(trace_id,event or {"event":"error","detail":{"code":"local_error"}})
            if self.journal and event:self.journal.record(q,event)
            self.maximum.release()
            a.job.emit(event or {"event":"error","detail":{"code":"local_error","message":"本机问答中断。"}})

    def verify(self,req):
        k=req.identity
        with self.lock:
            self._prune()
            a=self.jobs.get(k)
            if not a or not a.snapshot or not a.verification_token or not hmac.compare_digest(a.verification_token,req.verify_receipt):
                raise DialogueError("verify_receipt","这条回答已不在可复核窗口。可以重新生成后复核。",410)
            if a.verification_result is not None:return {**a.verification_result,"replayed":True}
            if a.verification_running or not self.reviews.acquire(blocking=False):
                raise DialogueError("verify_busy","这条回答或另一条回答正在复核。",429)
            a.verification_running=True
        try:
            detail=self.engine.verify(a.snapshot)
            from usage_runtime import ledger,identity
            if ledger is not None and ledger.guest_exhausted(identity()):detail['guest_exhausted']=True
            with self.lock:a.verification_result=detail
            return detail
        finally:
            with self.lock:a.verification_running=False
            self.reviews.release()

