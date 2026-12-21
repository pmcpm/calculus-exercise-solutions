"""Versioned full-text evidence index for the unified QA engine. Never writes a legacy DB."""
from __future__ import annotations
import argparse
import concurrent.futures as cf
import json
import math
from pathlib import Path
import re
import sqlite3
import struct
import time
from collections import Counter, defaultdict
from ..stage3_index import (documents as old_documents, read_inputs, j, digest,
                            uniq, KIND_TITLES, ROLE_TITLES, load)
from ..stage3_math import TEX, formulas
from ..stage3_provider import QwenProvider, ProviderError, EMBED_MODEL, RERANK_MODEL

SCHEMA = 101
COMPILER_REVISION = 2
DESCRIPTOR_VERSION = "qa-v2-fulltext-v1"
DIMENSION = 4096
RELATIVE_DB = "kg/index/qa_v2/fulltext.sqlite3"
BLOCKS = "kg/qa_v2_data/textbook_blocks.jsonl"
OWNERS = "kg/qa_v2_data/textbook_owner_blocks.json"
SUP_BLOCKS = "kg/qa_v2_data/textbook_supplement_blocks.jsonl"
REFS = "kg/qa_v2_data/textbook_solution_refs.json"
PROOF_KINDS = frozenset({"solution", "method", "alternative"})
OTHER_KINDS = frozenset({"answer", "editor_note", "notice"})
SOURCE_KINDS = {"stem", "definition", "conclusion", "relation"} | PROOF_KINDS | OTHER_KINDS
OVERLAY_KINDS = {"stem"} | PROOF_KINDS | OTHER_KINDS
MATH_ENV = re.compile(r"\\begin\{(?P<env>align\*?|aligned|alignedat|gather\*?|equation\*?|multline\*?|split|cases|array)\}[\s\S]*?\\end\{(?P=env)\}")
BOUNDARY = re.compile(r"\n[ \t]*\n|[。！？；.!?;]\s+|[。！？；]|\n|[，、：,;:]\s+|\s+")

def db_path(root):
    return Path(root) / RELATIVE_DB

def document_kinds(kind):
    return {"solution", "method", "alternative"} if kind in PROOF_KINDS else {kind}

def split_body(text, limit=1280):
    """Keep source offsets and all characters; a single oversized math block stays intact."""
    text = str(text or "")
    spans = sorted([m.span() for m in TEX.finditer(text)] + [m.span() for m in MATH_ENV.finditer(text)])
    covered = []
    for a,b in spans:
        if covered and a < covered[-1][1]:
            covered[-1] = (covered[-1][0], max(covered[-1][1], b))
        else:
            covered.append((a,b))
    def block(i):
        return next(((a,b) for a,b in covered if a < i < b), None)
    safe = [(m.end(), 2 if m.group().count("\n") > 1 else 1 if any(x in m.group() for x in "。！？；\n") else 0)
            for m in BOUNDARY.finditer(text) if not block(m.end())]
    start=0
    while start < len(text):
        stop=min(len(text),start+limit)
        if stop < len(text):
            in_math=block(stop)
            if in_math:
                a,b=in_math
                stop=a if a>start else b
            lower = start+min(limit//2,(stop-start)*2//3)
            eligible=[(i,w) for i,w in safe if lower<=i<=stop and i>start]
            if eligible and not (in_math and stop==in_math[1] and stop-start>limit):
                stop=max(eligible,key=lambda x:(x[1],x[0]))[0]
        if stop<=start:
            raise AssertionError("chunk not advanced")
        yield start,stop,text[start:stop]
        start=stop

def source_role(kind, source_type):
    if source_type=="past_exam":
        return {"stem":"原卷题干（提取文本）","solution":"原卷解析（提取文本）",
                "method":"原卷解法（提取文本）","answer":"原卷简答（以源文件核对）",
                "alternative":"另解（提取文本）"}.get(kind,KIND_TITLES.get(kind,kind))
    return KIND_TITLES.get(kind,kind)

def full_text(doc):
    """All source body including TeX, never replaced by alias/operation-only features."""
    ch=doc.get("chapter") or ""
    section = f"高等数学第{ch}章" if ch else "高等数学"
    source=doc["source"]
    subject=source.get("title") or doc.get("owner_id","")
    terms="、".join(uniq(doc.get("topic_names",[]))[:8])
    headline="｜".join(x for x in [section,subject,doc["role"],terms] if x)
    return headline+"\n\n"+doc["text"]

def roles_for(q):
    return {k:list(q[k]) for k in ROLE_TITLES if q.get(k)}

def pack_chunks(row):
    b=dict(row)
    for a,z,t in split_body(row["text"]):
        if not t.strip():
            continue
        new=dict(b)
        if a or z != len(b["text"]):
            new["id"]=f'{b["id"]}~{a:04d}'
        new["text"]=t
        new["span"]={**b.get("span",{}),"sub_offset_start":a,"sub_offset_end":z}
        new["formula_tokens"]=formulas(t)
        new.pop("descriptor",None);new.pop("descriptor_hash",None);new.pop("private",None)
        new["semantic_text"]=full_text(new)
        new["content_hash"]=digest(new["semantic_text"])
        yield new

def _overlay_inputs(root):
    paths=[root/f for f in (BLOCKS,OWNERS,REFS,SUP_BLOCKS)]
    present={p.name:p.read_bytes() for p in paths if p.is_file()}
    rows=[]
    for name in ("textbook_blocks.jsonl","textbook_supplement_blocks.jsonl"):
        if raw:=present.get(name):
            rows.extend(json.loads(s) for s in raw.decode("utf-8-sig").splitlines() if s.strip())
    own=json.loads(present.get("textbook_owner_blocks.json",b"{}").decode("utf-8-sig"))
    refs=json.loads(present.get("textbook_solution_refs.json",b"{}").decode("utf-8-sig"))
    return rows,own,refs,{k:digest(v) for k,v in present.items()}

def compile_docs(root):
    root=Path(root)
    old_manifest, values = read_inputs(root)
    docs,sources,graph,questions=old_documents(values)
    rows,owners,refs,files=_overlay_inputs(root)
    known_old={(d["owner_id"],d["kind"]) for d in docs.values()}
    new_rows={}
    override=set()
    for rid,row in enumerate(rows):
        owner=str(row.get("owner_id","")); kind=str(row.get("kind",""))
        extra_owner=owner in sources and owner.startswith(("supp-","section:"))
        valid=(extra_owner and kind in OVERLAY_KINDS|{"conclusion"}) or (owner in questions and
               questions[owner].get("source_type")!="past_exam" and kind in OVERLAY_KINDS)
        if not valid:
            raise ValueError("invalid textbook overlay item in row "+str(rid+1))
        text=str(row.get("text") or row.get("tex") or "")
        if not text.strip():raise ValueError("empty overlay body in row "+str(rid+1))
        q=questions.get(owner,{}); source_id=str(row.get("source_id") or owner)
        if source_id not in sources:raise ValueError("unknown textbook source anchor "+source_id)
        rolemap=roles_for(q)
        related=uniq(n for xs in rolemap.values() for n in xs if n in graph["N"])
        if owner.startswith("supp-"):
            for a,b,*_ in graph["E"]:
                if owner in (a,b):related.append(b if owner==a else a)
            related=uniq([owner,*related])
        sourceids=uniq([source_id,*[k for k in row.get("source_ids",[]) if k in sources]])
        ident=str(row.get("id") or f"{owner}::{kind}::{row.get('ordinal',rid+1)}")
        if ident in new_rows:raise ValueError("duplicate textbook chunk id "+ident)
        new_rows[ident]={"id":ident,"owner_id":owner,"source_id":source_id,
          "kind":kind,"title":sources[owner]["title"],"text":text,"role":source_role(kind,sources[owner]["source_type"]),
          "source":sources[source_id],"source_ids":sourceids,"refs":sourceids,"chapter":q.get("chapter",sources[owner].get("chapter") or graph["N"].get(owner,{}).get("c",0)),
          "terms":related,"topic_names":uniq(graph["N"][k]["n"] for k in related if not k.startswith(("P","supp-"))),
          "aliases":uniq([owner,source_id]),"node_ids":[owner],"role_map":rolemap,"source_type":sources[owner]["source_type"],
          "span":row.get("source_ref") if isinstance(row.get("source_ref"),dict) else {},
          "source_ref":row.get("source_ref"),"source_order":row.get("order",rid),
          "details":str(row.get("details") or ""),"overlay":True,
          **({"tex":row["tex"]} if row.get("tex") else {})}
        replaced=SOURCE_KINDS if extra_owner else document_kinds(kind)
        override.update((owner,k) for k in replaced if (owner,k) in known_old)
    # Evaluate explicit parent/children proof ownership only after the source manifest has arrived.
    if isinstance(owners,dict) and isinstance(owners.get("owners"),dict):
        owners=owners["owners"]
    if not isinstance(owners,dict):
        raise ValueError("textbook owner manifest must be an object")
    if isinstance(refs,dict) and isinstance(refs.get("refs"),dict):
        refs=refs["refs"]
    if not isinstance(refs,dict):raise ValueError("textbook shared solution map must be an object")
    for owner,v in owners.items():
        if owner not in questions or not isinstance(v,dict):continue
        if v.get("reference") or v.get("solution_ref"):
            refs.setdefault(owner,v.get("solution_ref") or v.get("reference"))
        if v.get("children") and (v.get("solution_block_ids") or v.get("solution_blocks") or v.get("proof_block_ids")):
            override.update((owner,k) for k in PROOF_KINDS)
    for ident,d in docs.items():
        if d["owner_id"] in owners and d["kind"] in OVERLAY_KINDS:continue
        if (d["owner_id"],d["kind"]) in override or ident in new_rows:continue
        new_rows[ident]={**d,"role":source_role(d["kind"],d["source_type"])}
    chunks={}
    for key in sorted(new_rows):
        for row in pack_chunks(new_rows[key]):
            if row["id"] in chunks:raise ValueError("duplicate split fragment "+row["id"])
            chunks[row["id"]]=row
    # Derive source IDs from verified inventory, never from vector matches.
    manifest=digest(j([SCHEMA,COMPILER_REVISION,DESCRIPTOR_VERSION,old_manifest,files]))
    meta={"manifest":manifest,"schema":SCHEMA,"compiler_revision":COMPILER_REVISION,"descriptor_version":DESCRIPTOR_VERSION,
          "graph_version":graph["graph_version"],"chunks":len(chunks),"sources":len(sources),
          "overlay_rows":len(rows),"overlay_files":files,"proof_owners":len(owners),"kind_counts":dict(Counter(d["kind"] for d in chunks.values()))}
    return chunks,sources,owners,refs,meta


def connect(path,read_only=False):
    if read_only:
        return sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True,timeout=15)
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=30)
    db.execute("PRAGMA busy_timeout=15000")
    return db

def prepare(db):
    existing={k for k, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if existing & {"stage3_meta","stage3_chunks","stage3_vectors"}:
        raise ValueError("refusing to write the legacy index")
    db.executescript("""CREATE TABLE IF NOT EXISTS qa_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS qa_chunks(id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
        content_hash TEXT NOT NULL, payload TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS qa_chunk_hash ON qa_chunks(content_hash);
      CREATE TABLE IF NOT EXISTS qa_vectors(model TEXT NOT NULL, version TEXT NOT NULL, hash TEXT NOT NULL,
        dims INTEGER NOT NULL, values32 BLOB NOT NULL, attempted_at INTEGER NOT NULL,
        PRIMARY KEY(model,version,hash));""")

def meta_get(db,k,default=None):
    row=db.execute("SELECT value FROM qa_meta WHERE key=?",(k,)).fetchone()
    return json.loads(row[0]) if row else default

def meta_set(db,k,obj):
    db.execute("INSERT INTO qa_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,j(obj)))

def read_snapshot(db):
    m=meta_get(db,"snapshot")
    if not m or m.get("schema")!=SCHEMA or m.get("descriptor_version")!=DESCRIPTOR_VERSION:
        raise ValueError("wrong full-text index version")
    docs={k:json.loads(s) for k,s in db.execute("SELECT id,payload FROM qa_chunks ORDER BY id")}
    if len(docs)!=m["chunks"]:
        raise ValueError("full-text index incomplete")
    return docs,meta_get(db,"sources",{}),meta_get(db,"owners",{}),meta_get(db,"shared",{}),m

def upsert_docs(db, compiled):
    prepare(db)
    chunks,sources,owners,refs,meta=compiled
    old=dict(db.execute("SELECT id,fingerprint FROM qa_chunks"))
    updates=[]
    counter=Counter()
    for key,doc in chunks.items():
        payload=j(doc);fp=digest(payload)
        if old.get(key)==fp:
            counter["unchanged"]+=1
        else:
            counter["updated" if key in old else "new"]+=1
            updates.append((key,fp,doc["content_hash"],payload))
    stale=sorted(set(old)-set(chunks))
    with db:
        db.executemany("""INSERT INTO qa_chunks VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET
          fingerprint=excluded.fingerprint, content_hash=excluded.content_hash,payload=excluded.payload""",updates)
        db.executemany("DELETE FROM qa_chunks WHERE id=?",((k,) for k in stale))
        meta_set(db,"snapshot",meta)
        meta_set(db,"sources",sources)
        meta_set(db,"owners",owners)
        meta_set(db,"shared",refs)
    return {**counter,"inactive_chunks":len(stale)}

def complete_status(db):
    snapshot=meta_get(db,"snapshot",{})
    targets=db.execute("SELECT count(DISTINCT content_hash) FROM qa_chunks").fetchone()[0]
    done=db.execute("""SELECT count(DISTINCT c.content_hash) FROM qa_chunks c JOIN qa_vectors v
      ON c.content_hash=v.hash AND v.model=? AND v.version=? AND v.dims=? AND length(v.values32)=?""",
      (EMBED_MODEL,DESCRIPTOR_VERSION,DIMENSION,4*DIMENSION)).fetchone()[0]
    rows=db.execute("""SELECT count(c.id) FROM qa_chunks c JOIN qa_vectors v
      ON c.content_hash=v.hash AND v.model=? AND v.version=? AND v.dims=? AND length(v.values32)=?""",
      (EMBED_MODEL,DESCRIPTOR_VERSION,DIMENSION,4*DIMENSION)).fetchone()[0]
    archived=db.execute("SELECT count(*) FROM qa_vectors WHERE model=? AND version=?",(EMBED_MODEL,DESCRIPTOR_VERSION)).fetchone()[0]
    return {**snapshot,"keys_target":targets,"keys_validated":done,"chunks_with_vectors":rows,"cached_total":archived,
            "complete":targets>0 and done==targets,"dimension":DIMENSION,"requested_model":EMBED_MODEL,
            "served_model":meta_get(db,"served_model")}

class FullTextQwen(QwenProvider):
    """Use the approved persistent provider, allowing an indivisible wide display equation."""
    def embed(self,texts):
        if all(isinstance(x,str) and len(x)<=2200 for x in texts):
            return super().embed(texts)
        if not 1<=len(texts)<=32 or any(not isinstance(x,str) or not 1<=len(x.strip())<=16000 for x in texts):
            raise ValueError("Invalid full-text embedding payload")
        self._enabled(EMBED_MODEL,"embedding")
        r=self._request("embedding","/embeddings",{"model":EMBED_MODEL,"input":list(texts),"encoding_format":"float"})
        self._served(r,EMBED_MODEL,"embedding")
        try:
            rows=sorted(r["data"],key=lambda x:x["index"])
            if [x["index"] for x in rows]!=list(range(len(texts))):raise ValueError()
            out=[x["embedding"] for x in rows]
            if any(len(v)!=DIMENSION or not all(math.isfinite(float(n)) for n in v) for v in out):raise ValueError()
            return out
        except (KeyError,ValueError,TypeError):
            raise ProviderError("embedding","invalid_vectors","正文向量格式不完整或维度异常。") from None

    def rerank(self, query, docs, top_n=None):
        if len(query)<=2500 and all(len(d)<=2200 for d in docs):
            return super().rerank(query,docs,top_n)
        if not 1<=len(docs)<=30 or not 1<=len(query.strip())<=16000 or any(not 1<=len(d.strip())<=16000 for d in docs):
            raise ValueError("Invalid full-text rerank payload")
        self._enabled(RERANK_MODEL,"rerank")
        limit=max(1,min(len(docs),int(top_n or len(docs))))
        r=self._request("rerank","/rerank",{"model":RERANK_MODEL,"query":query,"documents":list(docs),"top_n":limit,"return_documents":False})
        self._served(r,RERANK_MODEL,"rerank")
        try:
            out=[{"index":x["index"],"relevance_score":float(x["relevance_score"])} for x in r["results"]]
            if len(out)!=limit or len({x["index"] for x in out})!=limit or not all(
                type(x["index"]) is int and 0<=x["index"]<len(docs) and math.isfinite(x["relevance_score"]) for x in out):raise ValueError()
            return out
        except (KeyError,ValueError,TypeError):
            raise ProviderError("rerank","invalid_ranking","正文精排的文档序号不可核对。") from None

def canonical_vectors(batch,rows):
    if len(batch)!=len(rows):raise ValueError("wrong embedding count")
    result=[]
    for (key,_),v in zip(batch,rows):
        if len(v)!=DIMENSION:raise ValueError("wrong embedding dimension")
        v=[float(n) for n in v]
        if not all(map(math.isfinite,v)):raise ValueError("non-finite embedding")
        magnitude=math.sqrt(sum(x*x for x in v))
        if magnitude<=0:raise ValueError("zero embedding")
        b=struct.pack("<" + "f"*DIMENSION,*(x/magnitude for x in v))
        result.append((EMBED_MODEL,DESCRIPTOR_VERSION,key,DIMENSION,b,int(time.time())))
    return result

def batch_plan(docs, has, *, batch_size=32, chars=25000, partition="all"):
    by=defaultdict(list)
    seen=set(has)
    for d in docs.values():
        if partition=="fixed" and d["source_type"] in {"textbook","textbook_exercise","section_intro"} and d["owner_id"].startswith(("xiti","zongxiti","section:")):
            continue
        h=d["content_hash"]
        if h in seen:continue
        seen.add(h)
        by[d.get("chapter",0)].append((h,d["semantic_text"],d["kind"]))
    importance={k:i for i,k in enumerate(("stem","solution","method","conclusion","definition","alternative",
                                           "answer","editor_note","notice","relation"))}
    queues=[[iter(sorted(rows,key=lambda x:(importance.get(x[2],10),len(x[1]),x[0])))] for _,rows in sorted(by.items())]
    order=[]
    while queues:
        active=[]
        for slot in queues:
            x=next(slot[0],None)
            if x is not None: active.append(slot);order.append(x[:2])
        queues=active
    batch=[]; n=0
    for key,t in order:
        if batch and (len(batch)>=batch_size or n+len(t)>chars):
            yield batch;batch=[];n=0
        batch.append((key,t));n+=len(t)
    if batch:yield batch


def build_embeddings(db,docs,p,*,max_batches=460,batch_size=32,concurrency=2,partition="all",chars=25000,emit=lambda event:None):
    """At most two in flight; all validated successes are committed before observing another failure."""
    has={k for k, in db.execute("""SELECT hash FROM qa_vectors WHERE model=? AND version=? AND dims=? AND length(values32)=?""",
                                (EMBED_MODEL,DESCRIPTOR_VERSION,DIMENSION,4*DIMENSION))}
    batches=batch_plan(docs,has,batch_size=max(1,min(32,batch_size)),chars=chars,partition=partition)
    began=time.monotonic()
    closed=False;fatal=False;failed=0;saved=0;submitted=0;done=0; live={}
    def submit(pool):
        nonlocal submitted,closed
        if closed or submitted>=max_batches:return
        batch=next(batches,None)
        if batch is None:closed=True;return
        submitted+=1
        future=pool.submit(p.embed,[t for _,t in batch])
        live[future]=(batch,time.monotonic(),submitted)
    workers=max(1,min(2,int(concurrency)))
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        for _ in range(workers):submit(pool)
        while live:
            available,_=cf.wait(live,return_when=cf.FIRST_COMPLETED)
            for future in available:
                batch,t0,num=live.pop(future)
                event={"batch":num,"rows":len(batch),"chars":sum(len(t) for _,t in batch),
                       "elapsed_ms":round(1000*(time.monotonic()-t0)),
                       "hashes_sha256":[h for h,_ in batch]}
                try:
                    data=canonical_vectors(batch,future.result())
                    served=getattr(p,"served_models",{}).get("embedding")
                    with db:
                        db.executemany("INSERT OR REPLACE INTO qa_vectors VALUES(?,?,?,?,?,?)",data)
                        if served:meta_set(db,"served_model",served)
                    saved+=len(data);done+=1
                    emit({**event,"ok":True,"stored":len(data),"saved_total_run":saved})
                except (ProviderError,ValueError,TimeoutError,OSError) as exc:
                    failed+=1
                    # Direct provider already applies bounded retries. Do not auto-resubmit failed material.
                    closed=True;fatal=True
                    emit({**event,"ok":False,"code":getattr(exc,"code",type(exc).__name__),"http":getattr(exc,"status",None)})
            if not fatal:
                for _ in range(workers-len(live)):submit(pool)
    return {"succeeded_batches":done,"failed_batches":failed,"stored_keys_this_run":saved,
            "partition":partition,"submitted_batches":submitted,"elapsed_ms":round(1000*(time.monotonic()-began))}

def vector_matrix(db):
    """Immutable float32 row array shared by the online local corpus."""
    import numpy as np
    count=db.execute("""SELECT count(*) FROM qa_vectors v
      WHERE v.model=? AND v.version=? AND v.dims=? AND length(v.values32)=? AND EXISTS
      (SELECT 1 FROM qa_chunks c WHERE c.content_hash=v.hash)""",
      (EMBED_MODEL,DESCRIPTOR_VERSION,DIMENSION,4*DIMENSION)).fetchone()[0]
    matrix=np.empty((count,DIMENSION),dtype=np.float32);keys=[]
    it=db.execute("""SELECT v.hash,v.values32 FROM qa_vectors v
      WHERE v.model=? AND v.version=? AND v.dims=? AND length(v.values32)=? AND EXISTS
      (SELECT 1 FROM qa_chunks c WHERE c.content_hash=v.hash) ORDER BY hash""",(EMBED_MODEL,DESCRIPTOR_VERSION,DIMENSION,4*DIMENSION))
    for i,(key,data) in enumerate(it):keys.append(key);matrix[i,:]=np.frombuffer(data,dtype="<f4")
    if len(keys)!=count:raise ValueError("vector snapshot changed during read")
    matrix.setflags(write=False)
    return keys,matrix

def build_main(argv=None):
    from contextlib import closing
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path.cwd())
    p.add_argument("--status",action="store_true")
    p.add_argument("--embed",action="store_true",help="Send the versioned full evidence text to the approved Qwen embedding endpoint.")
    p.add_argument("--vectors-only",action="store_true",help="Reuse the existing exact text snapshot without reextracting")
    p.add_argument("--partition",choices=["fixed","all"],default="all")
    p.add_argument("--concurrency",type=int,default=2)
    p.add_argument("--batch-size",type=int,default=32)
    p.add_argument("--max-batches",type=int,default=460)
    p.add_argument("--char-budget",type=int,default=25000)
    a=p.parse_args(argv)
    root=a.root.resolve(); path=db_path(root)
    if a.status:
        with closing(connect(path,read_only=True)) as db:
            print(j(complete_status(db)));return 0
    with closing(connect(path)) as db:
        if not a.vectors_only:
            docs,sources,owners,refs,meta=compile_docs(root)
            changes=upsert_docs(db,(docs,sources,owners,refs,meta))
            print(j({"build":changes,**meta}),flush=True)
        else:
            docs,*_=read_snapshot(db)
        if a.embed:
            provider=FullTextQwen()
            if EMBED_MODEL not in provider.models(refresh=True):
                raise SystemExit("Requested Qwen embedding model is not listed; no requests sent.")
            journal=path.parent/"embedding_batches.jsonl"
            with journal.open("a",encoding="utf-8",newline="\n",buffering=1) as fp:
                def emit(e):
                    fp.write(j({**e,"at":round(time.time()),"version":DESCRIPTOR_VERSION})+"\n")
                    if not e["ok"] or e["batch"]%15==0:
                        print(j({k:v for k,v in e.items() if k!="hashes_sha256"}),flush=True)
                result=build_embeddings(db,docs,provider,max_batches=a.max_batches,batch_size=a.batch_size,
                    concurrency=a.concurrency,chars=max(2000,min(a.char_budget,42000)),partition=a.partition,emit=emit)
            print(j({"build_embeddings":result}),flush=True)
        status=complete_status(db); checked=db.execute("PRAGMA quick_check").fetchone()[0]
        print(j({"status":status,"sqlite_quick_check":checked}),flush=True)
        return 0 if checked=="ok" and (not a.embed or not result["failed_batches"]) else 1

if __name__=="__main__":
    raise SystemExit(build_main())
