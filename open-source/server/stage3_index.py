"""Local chunk index and persisted descriptor vectors for the private study site."""
from __future__ import annotations
import hashlib
import json
import re
import sqlite3
import struct
import time
from array import array
from collections import Counter
from pathlib import Path
from .stage3_math import TEX, formulas

SCHEMA = 3
EMBEDDING_MODEL = "qwen3-embedding:8b"
DESCRIPTOR_VERSION = 2
ROLE_TITLES = {"main":"主考点","methods":"原解采用","inferred_methods":"题干推断方法",
 "alternatives":"另解或拓展","prerequisites":"所需基础","warnings":"关联易错点",
 "related":"关联题例","supp_refs":"题中引用结论","attached_conclusions":"随题补充结论"}
KIND_TITLES = {"stem":"题干","answer":"教材答案","solution":"原解","alternative":"原文另解",
 "method":"原文解法","conclusion":"补充结论","editor_note":"编者注","notice":"注意",
 "definition":"书内知识点","relation":"图谱关系"}
STEM_KINDS = {"stem","definition","conclusion"}

def j(s):return json.dumps(s,ensure_ascii=False,separators=(",",":"),sort_keys=True)
def digest(s):return hashlib.sha256(s if isinstance(s,bytes) else s.encode("utf-8")).hexdigest()
def load(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def uniq(xs):return list(dict.fromkeys(x for x in xs if x))
def label(s,n=96):return re.sub(r"\s+"," ",str(s or "")).strip()[:n]
def read_inputs(root):
    root=Path(root)
    local=root/"kg/local/stage2"
    paths=[local/"graph.json",local/"questions.json",root/"kg/corpus_parsed.json"]
    paths+=sorted((root/"kg/exams").glob("*_study.json"))
    blobs=[p.read_bytes() for p in paths]
    manifest=digest(repr((SCHEMA,DESCRIPTOR_VERSION,[digest(x) for x in blobs])))
    values=[json.loads(b.decode("utf-8-sig")) for b in blobs]
    return manifest,values

def paragraphs(text,lo=430,hi=1000):
    """Each stored fragment is verbatim source substring; math blocks stay whole."""
    text=str(text or "").strip()
    if not text:return
    math=list(TEX.finditer(text))
    protected=[(m.start(),m.end()) for m in math]
    def covered(i):return any(a<i<b for a,b in protected)
    cuts=uniq([m.end() for m in re.finditer(r"[。！？；]\s*|\n+",text) if m.end()<len(text) and not covered(m.end())])
    cuts.append(len(text))
    units=[];start=0
    for end in cuts:
        if end>start:
            z=text[start:end]
            if len(z)>hi*1.5:
                safe=[m.end()+start for m in re.finditer(r"[，、：;]\s*|\s+",z) if not covered(start+m.end())]
                if safe:
                    at=start
                    for i in safe:
                        if i-at>=lo and i-at<=hi*2:units.append((at,i));at=i
                    if at<end:units.append((at,end))
                else:units.append((start,end))
            else:units.append((start,end))
        start=end
    first=None;prev=None
    for a,b in units:
        if first is None:first=a
        elif b-first>hi and (a-first>=lo or b-a>=hi):
            yield first,prev,text[first:prev].strip();first=a
        prev=b
    if first is not None and text[first:prev].strip():yield first,prev,text[first:prev].strip()

HDR=re.compile(r"(?m)^[ \t]*(?:【(?P<header>答案|解析|方法|分析|证明|编者注|注意)】[ \t]*)?(?P<method>(?:第[一二三四五六七八九十\d]+种(?:方法|解法)|方法[一二三四五六七八九十\d]+|(?:解|法)[一二三四五六七八九十\d]+|(?P<alt>另解|其它解法|其他解法)))(?=\s*[:：，。]|[ \t]+|\r?$)[ \t]*|(?m:^[ \t]*【(?P<tag>答案|解析|方法|分析|证明|编者注|注意)】[ \t]*)")
def blocks(s, default="solution"):
    """Separate original/alternative methods and editorial text without copying a parent answer to every part."""
    s=str(s or "").strip()
    if not s:return []
    math=[m.span() for m in TEX.finditer(s)]
    hdr=[m for m in HDR.finditer(s) if not any(a<m.start()<b for a,b in math)]
    cur=default;sub="";prev=0; items=[]
    for i,m in enumerate(hdr):
        piece=s[prev:m.start()].strip()
        if piece:items.append((cur,sub,piece))
        tag=m["tag"] or m["header"];method=m["method"]
        prev=m.start()
        if method:
            no_match=re.search(r"[一二三四五六七八九十\d]+",method)
            no=no_match[0] if no_match else ""
            cur="alternative" if m["alt"] or no not in {"","一","1","01"} else "method"
            sub=label(method)
        elif tag in {"编者注","注意","答案"}:
            cur={"编者注":"editor_note","注意":"notice","答案":"answer"}[tag]; sub=""
        elif tag=="方法":
            cur="method";sub=""
        else:
            cur=default;sub=tag or ""
    piece=s[prev:].strip()
    if piece:items.append((cur,sub,piece))
    return items

def descriptor(owner,kind,labels,chapter,title,shape):
    """Allowed remote material: generic graph vocabulary, role and formula types, not stems, answer or notes."""
    ch=f'高等数学 第{chapter}章' if chapter else '高等数学'
    # Generic names from the controlled graph (no personal notes or complete formulas).
    # Hide exercise/卷次 IDs, which are local-only. Formula operators alone cannot reveal private statements.
    operators=set(x for f in shape for x in f)
    op={"int":"一重积分","iint":"二重积分","iiint":"三重积分","oint":"环路积分","sum":"求和",
        "prod":"累乘","lim":"极限","partial":"偏导数","nabla":"梯度","sqrt":"根式","sin":"正弦","cos":"余弦",
        "ln":"对数","exp":"指数","to":"极限趋向","inf":"无穷","^":"幂","_":"下标","/":"分式",
        "bbR":"实数","gt":"不等式","le":"不等式","ge":"不等式","=":"等式"}
    features=uniq(op[k] for k in op if k in operators)
    # Distinguish topic vs form uden leaking formulas. Order is predefined, so duplicates reuse one vector.
    if not labels and kind in {"definition","relation"}:labels=[title]
    return "｜".join(uniq([ch,KIND_TITLES.get(kind,kind),*labels[:7],*features[:9]]))[:450]

def documents(vals):
    graph,qs,cor,*exams=vals; N,E,R=graph["N"],graph["E"],graph["R"]
    output={}; sources={}; roles=ROLE_TITLES
    texts={s["id"]:s for q in cor["exercises"] for s in (q,*q["subquestions"])}
    exam_raw={q["id"]:q for ex in exams for exam in ex for q in exam["questions"]}
    for k,r in R.items():sources[k]={"id":k,"title":r[0],"href":r[1],"source_type":"supplement" if k.startswith("supp-") else "textbook"}
    for k,q in qs.items():
        sources[k]={"id":k,"title":q["title"],"href":q["href"],"source_type":q["source_type"],
          "chapter":q["chapter"],**({"page":q["page"],"paper":q.get("exam_id","")} if "page" in q else {})}
    for k,n in N.items():
        if k not in sources:
            sources[k]={"id":k,"title":n["n"],"href":"graph.html#"+k,"chapter":n["c"],"source_type":"curated_definition"}
    for [a,b,r,why,condition,eid,sa,sb,*_] in E:
        sources[eid]={"id":eid,"title":f'{N[a]["n"]} → {N[b]["n"]}：{r}',
          "href":sources.get(sa,{}).get("href"),"source_type":"curated_relation","reference_ids":uniq([sa,sb])}

    def emit(owner,kind,title,text,terms=(),refs=(),chapter=0,src_id=None,detail="",positions=None,
             aliases=(),role_map=None,private=False,raw_tex=None,node_ids=()):
        if not str(text or "").strip():return
        base=owner+"::"+kind;source_id=src_id or owner
        known=uniq([source_id,*[x for x in refs if x in sources]])
        terms=uniq(x for x in terms if x in N)
        meta_terms=uniq(N[x]["n"] for x in terms if not(x.startswith("supp-") or x.startswith("P")))
        if kind=="conclusion" and not meta_terms:meta_terms=["补充结论"]
        if kind=="definition" and owner.startswith("P"):meta_terms=["易错点"]
        for a,b,t in paragraphs(text):
            if not t:continue
            i=1
            while f'{base}::{i}' in output:i+=1
            sid=f'{base}::{i}'
            fm=formulas(t)
            # Shape of a note/answer/solution comes from the question's public ontology only.
            # Refrain from encoding even structural formulas quoted in editor notes or answers.
            shape=fm if kind in STEM_KINDS else ()
            remote=descriptor(owner,kind,meta_terms,chapter,title,shape)
            source=sources[source_id]
            part={"id":sid,"source_id":source_id,"owner_id":owner,"kind":kind,
              "role":KIND_TITLES[kind],"title":title,"text":t,"details":detail,"source":source,
              "source_ids":known,"refs":known,"chapter":chapter,"terms":terms,"topic_names":meta_terms,
              "aliases":uniq([owner,source_id,*aliases]),"node_ids":uniq(node_ids),
              "role_map":role_map or {},"source_type":source["source_type"],
              "span":{"offset_start":a,"offset_end":b,"block":kind,"ordinal":i},
              "formula_tokens":fm,"descriptor":remote,"descriptor_hash":digest(remote),
              "private":private}
            if raw_tex is not None and a==0 and b==len(str(text).strip()) and len(raw_tex)<=4500:part["tex"]=raw_tex
            output[sid]=part

    def title_notes(owner,title,q,obj,terms,ch,role_map):
        for kind,field in [("editor_note","editor_notes"),("notice","notices")]:
            seen=set()
            for text in obj.get(field,[]):
                if text in seen:continue
                seen.add(text)
                emit(owner,kind,title+" · "+KIND_TITLES[kind],text,terms,
                     chapter=ch,role_map=role_map,private=(kind=="editor_note"),node_ids=[owner])
    for k,q in qs.items():
        ch=q["chapter"]; role_map={a:list(q[a]) for a in roles if q.get(a)}
        primary=uniq([*q.get("main",[]),*q.get("methods",[]),*q.get("alternatives",[]),*q.get("inferred_methods",[])])
        terms=uniq([*primary,*q.get("prerequisites",[]),*q.get("warnings",[]),*q.get("supp_refs",[]),*q.get("attached_conclusions",[])])
        extra=uniq([*q.get("supp_refs",[]),*[r["id"] for r in q.get("textbook_refs",[])]])
        obj=texts.get(k,{})
        if q.get("children"):
            # Keep a parent's common prompt in the parent entry; each child retains its own prompt/choices.
            # A plan sometimes has empty common wrapper: then keep the original parent stem.
            stem=obj.get("prompt_tex") or q["stem"]
        else:stem=q["tex"] or q["stem"]
        title=q["title"]
        emit(k,"stem",title,stem,primary,extra,ch,role_map=role_map,raw_tex=obj.get("stem_tex"),node_ids=[k])
        notes_seen=set()
        if q["source_type"]=="past_exam":
            raw=exam_raw.get(k,{})
            if raw.get("has_worked_solution") or q.get("solution_source")=="exam":sol=raw.get("solution") or q.get("solution_excerpt","")
            else:sol=""
            ans=q.get("inline_answers") or raw.get("inline_answers") or []
            if not ans and q.get("answer"):ans=[str(q["answer"])]
        else:
            sol=obj.get("solution_plain") or q.get("solution_plain","")
            ans=[obj.get("answer_tex","") or q.get("answer_tex","")]
            if obj.get("solution_source")=="parent" and q.get("solution_ref")!=k:
                # Shared original solution remains indexed once, at the actual parent/chunk anchor.
                sol=""
            title_notes(k,title,q,obj,primary,ch,role_map)
            notes_seen.update(label(n,6000) for kind in ["editor_notes","notices"] for n in obj.get(kind,[]))
        if any(ans):
            answer="；".join(str(x) for x in ans if x)
            emit(k,"answer",title+" · "+("卷面答案（核对原卷）" if q["source_type"]=="past_exam" else "答案"),answer,primary,extra,ch,role_map=role_map,private=True,node_ids=[k])
        for kind,detail,t in blocks(sol):
            if kind=="answer" and any(ans):continue
            if kind in {"editor_note","notice"} and label(re.sub(r"^【[^】]+】\s*","",t),6000) in notes_seen:continue
            if not t:continue
            ts=terms if kind not in {"method","alternative","solution"} else uniq([
                *q.get("main",[]), *q.get("alternatives" if kind=="alternative" else "methods",[]),
                *q.get("prerequisites",[])])
            emit(k,kind,title+" · "+(detail or KIND_TITLES[kind]),t,ts,extra,ch,detail=detail,
                 role_map=role_map,private=kind in {"answer","editor_note"},node_ids=[k])
    for c in cor["conclusions"]:
        k=c["id"]
        if k not in sources:continue
        neighbours=uniq(b if a==k else a for a,b,*_ in E if a==k or b==k)
        title=sources[k]["title"]
        for kind,detail,t in blocks(c.get("body_plain") or c.get("body_tex"),"conclusion"):
            emit(k,kind,title,t,[k,*neighbours],c.get("supp_refs",[]),c["chapter_index"],
                 detail=detail,private=kind in {"editor_note","answer"},node_ids=[k])
        title_notes(k,title,c,c,[k,*neighbours],c["chapter_index"],{})
    for sec in cor["sections"]:
        k="section:"+sec["slug"];title=sec["section_label"]+" · "+sec["textbook_title"]
        sources[k]={"id":k,"title":title,"href":"reader/"+sec["slug"]+".html#content","chapter":sec["chapter_index"],"source_type":"section_intro"}
        title_notes(k,title,sec,{"editor_notes":sec.get("intro_editor_notes",[]),"notices":sec.get("intro_notices",[])},[],sec["chapter_index"],{})
    for k,n in N.items():
        if k.startswith("supp-"):continue
        emit(k,"definition",n["n"],n["d"],[k],n.get("r",[]),n["c"],
             detail="词表定义 / 教材例证",aliases=n.get("a",[]),node_ids=[k])
    for a,b,rel,why,condition,k,ra,rb,*_ in E:
        emit(k,"relation",sources[k]["title"],(why or rel)+(f" 条件：{condition}" if condition else ""),
             [a,b],[ra,rb],N[b]["c"],detail=rel,node_ids=[a,b])
    return output,sources,graph,qs

def conn(path: Path|None):
    if path is None:return sqlite3.connect(":memory:",timeout=8)
    path=Path(path)
    path.parent.mkdir(exist_ok=True,parents=True)
    return sqlite3.connect(str(path),timeout=20)

def ensure(db):
    db.executescript("""CREATE TABLE IF NOT EXISTS stage3_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS stage3_chunks(id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS stage3_vectors(model TEXT NOT NULL,universe INTEGER NOT NULL,descriptor TEXT NOT NULL,
        dimension INTEGER NOT NULL,values32 BLOB NOT NULL,created_at INTEGER NOT NULL,PRIMARY KEY(model,universe,descriptor));""")
def getmeta(db,k):return db.execute("SELECT value FROM stage3_meta WHERE key=?",(k,)).fetchone()
def setmeta(db,k,v):db.execute("INSERT OR REPLACE INTO stage3_meta VALUES (?,?)",(k,v))
def current_index(root,db=None,force=False):
    """Invalidate only changed chunks using exact content fingerprints; never discard unchanged vectors."""
    manifest,vals=read_inputs(root)
    ensure(db)
    old=getmeta(db,"state")
    old=json.loads(old[0]) if old else {}
    if old.get("manifest")==manifest and not force:
        stored={k:json.loads(payload) for k,payload in db.execute("SELECT id,payload FROM stage3_chunks ORDER BY rowid")}
        if stored and len(stored)==old.get("chunk_count"):
            return stored,json.loads(getmeta(db,"sources")[0]),vals[0],vals[1],{"mode":"reused","added":0,"updated":0,"deleted":0,"reused":len(stored),"manifest":manifest}
    docs,sources,graph,qs=documents(vals)
    old_fp=dict(db.execute("SELECT id,fingerprint FROM stage3_chunks"))
    changes={"added":0,"updated":0,"deleted":0,"reused":0}
    with db:
        for k,doc in docs.items():
            s=j(doc);fp=digest(s)
            if old_fp.get(k)==fp:changes["reused"]+=1;continue
            changes["updated" if k in old_fp else "added"]+=1
            db.execute("INSERT INTO stage3_chunks VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET fingerprint=excluded.fingerprint,payload=excluded.payload",(k,fp,s))
        stale=old_fp.keys()-docs.keys()
        changes["deleted"]=len(stale)
        db.executemany("DELETE FROM stage3_chunks WHERE id=?",((k,) for k in sorted(stale)))
        setmeta(db,"state",j({"manifest":manifest,"chunk_count":len(docs),"graph_version":graph["graph_version"]}))
        setmeta(db,"sources",j(sources))
    return docs,sources,graph,qs,{"mode":"built",**changes,"manifest":manifest}

def load_vectors(db,model=EMBEDDING_MODEL):
    db.row_factory=None
    return {f:(n,v) for f,n,v in db.execute(
      "SELECT descriptor,dimension,values32 FROM stage3_vectors WHERE model=? AND universe=?",(model,DESCRIPTOR_VERSION))}

def save_vectors(db, pairs, model=EMBEDDING_MODEL):
    from math import isfinite,sqrt
    rows=[]
    for f,x in pairs:
        vec=[float(v) for v in x]
        if not vec or not all(isfinite(v) for v in vec):raise ValueError("invalid embedding vector")
        norm=sqrt(sum(v*v for v in vec))
        if not norm:raise ValueError("zero embedding vector")
        blob=struct.pack(f"<{len(vec)}f",*(v/norm for v in vec))
        rows.append((model,DESCRIPTOR_VERSION,f,len(vec),blob,int(time.time())))
    if len({x[3] for x in rows})!=1:raise ValueError("inconsistent embedding dimension")
    with db:
        db.executemany("INSERT OR REPLACE INTO stage3_vectors VALUES (?,?,?,?,?,?)",rows)
    return len(rows)

def vector_plan(docs):
    keys={};stats=Counter()
    for doc in docs.values():
        k=doc["descriptor_hash"];stats[k]+=1
        if k not in keys:keys[k]=(doc["descriptor"],doc["chapter"],doc["kind"])
    # First make a balanced topic pool rather than fill the first chapter only.
    by={}
    for f,(t,ch,kind) in keys.items():by.setdefault(ch,[]).append((f,t,kind))
    priority={k:i for i,k in enumerate(["definition","conclusion","stem","solution","method","alternative","notice","relation","editor_note","answer"])}
    for b in by.values():
        b.sort(key=lambda x:(priority[x[2]],-stats[x[0]],x[0]))
    order=[]
    for i in range(max(map(len,by.values()),default=0)):
        for ch in sorted(by):
            if i<len(by[ch]):order.append(by[ch][i][:2])
    return order,stats

