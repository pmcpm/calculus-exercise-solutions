"""Verified conversation receipts and bounded, reconnectable local answer jobs."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import closing
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
from threading import BoundedSemaphore, Condition, Lock, Thread
from time import monotonic, time

from pydantic import BaseModel, Field

ID = r"^[A-Za-z0-9_-]{6,90}$"
MAX_TURNS=6
MAX_HISTORY=6000
JOB_TTL=1800
MAX_JOBS=40


class HistoryTurn(BaseModel):
    turn_id:str=Field(pattern=ID)
    attempt_id:str=Field(pattern=ID)
    turn_no:int=Field(ge=1,le=1_000_000)
    question:str=Field(max_length=1200)
    answer:str=Field(max_length=1400)
    ids:list[str]=Field(default_factory=list,max_length=4)
    source_ids:list[str]=Field(default_factory=list,max_length=8)
    selected_text:str=Field(default="",max_length=360)
    parent_attempt_id:str=Field(default="",max_length=90)
    parent_turn_no:int=Field(default=0,ge=0,le=1_000_000)
    receipt:str=Field(pattern=r"^[a-f0-9]{64}$")


class DialogueError(RuntimeError):
    def __init__(self,code,message,status=409):
        super().__init__(message);self.code=code;self.status=status
    def public(self):
        return {"code":self.code,"message":str(self),"operation":"conversation"}


def _encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")


def _fingerprint(s):
    return hashlib.sha256(_encode(s)).hexdigest()


class TurnHeads:
    """Only opaque identifiers and latest-attempt metadata persist, never chat contents."""
    def __init__(self,path=None):
        self._lock=Lock()
        self.path=Path(path) if path else None
        self._rows=OrderedDict()
        self._seen=set()
        if self.path:self.path.parent.mkdir(parents=True,exist_ok=True)

    def set(self,conversation,turn,number,attempt):
        c=_fingerprint(conversation);k=_fingerprint(turn);a=_fingerprint(attempt)
        with self._lock:
            if not self.path:
                v=self._rows.get((c,number))
                if v and v[0]!=k:raise DialogueError("turn_order","这个序号已属于另一个问题，请开新对话。")
                self._rows[(c,number)]=(k,v[1] if v else None);self._rows.move_to_end((c,number))
                self._seen.add((c,number,k,a))
                if len(self._rows)>6144:
                    (cc,nn),_=self._rows.popitem(last=False)
                    self._seen={r for r in self._seen if r[:2]!=(cc,nn)}
                return
            with closing(sqlite3.connect(self.path,timeout=5)) as db, db:
                self._table(db)
                db.execute("BEGIN IMMEDIATE")
                row=db.execute("SELECT tag FROM heads WHERE lane=? AND n=?",(c,number)).fetchone()
                if row and row[0]!=k:raise DialogueError("turn_order","这个序号已属于另一个问题，请开新对话。")
                db.execute("INSERT OR IGNORE INTO heads VALUES (?,?,?,NULL,?)",(c,number,k,int(time())))
                db.execute("INSERT OR IGNORE INTO attempts VALUES (?,?,?,?,?)",(c,number,k,a,int(time())))
                db.execute("DELETE FROM heads WHERE updated < ?",(int(time())-14*86400,))
                db.execute("DELETE FROM attempts WHERE accepted < ?",(int(time())-14*86400,))

    def accepted(self,conversation,turn,number,attempt):
        c=_fingerprint(conversation);k=_fingerprint(turn);a=_fingerprint(attempt)
        with self._lock:
            if not self.path:return (c,number,k,a) in self._seen
            with closing(sqlite3.connect(self.path,timeout=5)) as db, db:
                self._table(db)
                return db.execute("SELECT 1 FROM attempts WHERE lane=? AND n=? AND tag=? AND id=?",
                                  (c,number,k,a)).fetchone() is not None

    def promote(self,conversation,turn,number,attempt):
        c=_fingerprint(conversation);k=_fingerprint(turn);a=_fingerprint(attempt)
        with self._lock:
            if not self.path:
                if (c,number,k,a) not in self._seen:return False
                self._rows[(c,number)]=(k,a)
                return True
            with closing(sqlite3.connect(self.path,timeout=5)) as db, db:
                self._table(db)
                row=db.execute("UPDATE heads SET latest=?,updated=? WHERE lane=? AND n=? AND tag=? AND EXISTS(SELECT 1 FROM attempts WHERE lane=? AND n=? AND tag=? AND id=?)",
                  (a,int(time()),c,number,k,c,number,k,a))
                return row.rowcount==1

    def current(self,conversation,turn,number,attempt):
        c=_fingerprint(conversation);k=_fingerprint(turn);a=_fingerprint(attempt)
        with self._lock:
            if not self.path:return self._rows.get((c,number))==(k,a)
            with closing(sqlite3.connect(self.path,timeout=5)) as db, db:
                self._table(db)
                row=db.execute("SELECT tag,latest FROM heads WHERE lane=? AND n=? AND updated>=?",
                               (c,number,int(time())-14*86400)).fetchone()
                return row==(k,a)

    def parent_is_current(self,conversation,number,attempt):
        c=_fingerprint(conversation);a=_fingerprint(attempt)
        with self._lock:
            if not self.path:
                row=self._rows.get((c,number))
                return bool(row and row[1]==a)
            with closing(sqlite3.connect(self.path,timeout=5)) as db, db:
                self._table(db)
                row=db.execute("SELECT latest FROM heads WHERE lane=? AND n=?",(c,number)).fetchone()
                return row==(a,)

    @staticmethod
    def _table(db):
        db.execute("CREATE TABLE IF NOT EXISTS heads(lane TEXT,n INTEGER,tag TEXT,latest TEXT,updated INTEGER,PRIMARY KEY(lane,n))")
        db.execute("CREATE TABLE IF NOT EXISTS attempts(lane TEXT,n INTEGER,tag TEXT,id TEXT,accepted INTEGER,PRIMARY KEY(lane,n,tag,id))")


def _key_file(path):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd,"wb") as f:f.write(secrets.token_bytes(32))
    out=path.read_bytes()
    if len(out)!=32:raise DialogueError("receipt_key","本机问答的会话凭据未就绪。",503)
    return out


@dataclass
class Job:
    fingerprint:str
    started:float=field(default_factory=monotonic)
    cv:Condition=field(default_factory=Condition)
    events:list=field(default_factory=list)
    terminal:bool=False
    finished:float|None=None

    def emit(self, event):
        with self.cv:
            if self.terminal:return
            out={**event,"elapsed_ms":round((monotonic()-self.started)*1000),"seq":len(self.events)+1}
            self.events.append(out)
            if out["event"] in {"answer","error"}:
                self.terminal=True;self.finished=monotonic()
            self.cv.notify_all()

    def next(self,seq,timeout=8):
        with self.cv:
            self.cv.wait_for(lambda:len(self.events)>seq or self.terminal,timeout=timeout)
            return self.events[seq:],self.terminal


