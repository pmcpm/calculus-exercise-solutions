"""Local diagnostics. No web read route, receipts, selected text, headers or provider responses."""
from datetime import datetime
import hashlib
import json
import logging
import re
import sqlite3
from contextlib import closing

def masked(text):
    return re.sub(r"(?i)(?:\bsk-[\w-]{12,}|(?:bearer|api[_-]?key|authorization|receipt|password|token|密钥|密码)[\s:=：]+[^\s,，]+)", "[已隐藏]",text)

class Journal:
    def __init__(self,folder):
        self.path=folder/"turns.sqlite3"

    def save(self,conversation,attempt,turn,question,answer,source="server",**data):
        try:
            stamp=datetime.now().astimezone().isoformat(timespec="milliseconds")
            digest=lambda v:hashlib.sha256(str(v).encode()).hexdigest()[:24]
            self.path.parent.mkdir(exist_ok=True,parents=True)
            with closing(sqlite3.connect(self.path,timeout=2)) as db,db:
                db.execute("""CREATE TABLE IF NOT EXISTS turns(
                    dialog TEXT, attempt TEXT, turn INTEGER, recorded TEXT, source TEXT,
                    question TEXT, answer TEXT, detail TEXT, PRIMARY KEY(dialog,attempt))""")
                db.execute("INSERT OR IGNORE INTO turns VALUES (?,?,?,?,?,?,?,?)",
                    (digest(conversation),digest(attempt),turn,stamp,source,masked(question),
                     masked(answer),self._detail(data)))
            return True
        except Exception:
            logging.getLogger(__name__).warning("Local QA journal unavailable")
            return False

    @staticmethod
    def _detail(data):
        def clean(x):
            if isinstance(x,dict):
                return {k:clean(v) for k,v in x.items() if not re.search(
                    r"(?i)receipt|authorization|password|secret|signature|api_key|reasoning_content|^token$",k)}
            if isinstance(x,(list,tuple)):return [clean(v) for v in x]
            return masked(x) if isinstance(x,str) else x
        return json.dumps(clean(data),ensure_ascii=False,default=str)

    def record(self,q,event):
        try:
            return self._record(q,event)
        except Exception:
            logging.getLogger(__name__).warning("Cannot prepare local QA log")
            return False

    def _record(self,q,event):
        from uuid import uuid4
        r=event.get("data") or {}
        key=q.attempt_id or str(uuid4())
        return self.save(q.conversation_id or key,key,q.turn_no,q.question,r.get("markdown") or "",
            selected_ids=[*q.ids,*[s["source_id"] for s in q.selections() if s.get("source_id")]],
            reader_section=q.reader_section,mode=q.mode,error=(event.get("detail") or {}).get("code"),
            **{k:r[k] for k in ("completion","history_used","tool_calls","citations","paths","evidence_map",
                "graph_version","metrics","served_model","resolved_scope","origin") if k in r})
