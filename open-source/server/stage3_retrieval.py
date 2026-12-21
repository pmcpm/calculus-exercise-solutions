"""Hybrid, multihop, and graph-structured retrieval for the actual math corpus."""
from __future__ import annotations
import argparse
import heapq
import itertools
import json
import math
import re
import struct
import sys
import threading
import time
import unicodedata
from collections import Counter, OrderedDict, defaultdict
from pathlib import Path
from typing import Mapping
from .stage3_math import formulas, formula_signal, tokens
from .stage3_index import (conn,current_index,EMBEDDING_MODEL,ROLE_TITLES,load_vectors,
                           save_vectors,vector_plan,digest,uniq)

RERANK_MODEL="qwen3-reranker:8b"
ROOT=Path(__file__).resolve().parents[1]
STRATEGIES={"A":"hybrid","B":"multihop","C":"structure","C2":"structure2","structure2":"structure2",
 "hybrid":"hybrid","multihop":"multihop","structure":"structure"}
METHODS = re.compile(r"法[一二三四五六七八九十\d]|另解|不同.*方法|其他.*解法|第[一二三四五六七八九十\d]+种.*方法")
GUIDED = re.compile(r"别剧透|不剧透|(?:只|仅)(?:想|要|给我?)?.{0,3}(?:提示|思路)|开头提示|(?:只|先)(?:点我|提醒我)(?:一下|一步)|(?:不要|别)(?:直接)?(?:告诉我|给出?|写出?|算出?|透露|报)(?:最终的?|正确的?|具体的?)?(?:答案|结果|选项|最[大小][点值])|不(?:用|求|算)(?:出)?(?:答案|结果|系数)")
WHY = re.compile(r"为什么|为啥|为何|怎么知道|原因|依据|直观|条件|前提|注意|错误|易错|能不能|能否")
COMPARE = re.compile(r"关系|联系|比较|区别|相同|区别|一回事|分别|对比|异同|以及|跨章")
EXAMPLES = re.compile(r"真题|卷[面子]|原卷|期中|期末|题例|练习|例[题子]|哪.*题|反例")
CITE = re.compile(r"引(?:用|文)|出处|脚注|来源|原句|哪道课后")
PROOF = re.compile(r"为什么|怎么|如何|证明|推导|步骤|算|解法|方法")
JOIN = re.compile(r"以及|和|与|还是|或|跟|、|，")
SYNONYMS=[("点乘","点积","数量积","内积"),("叉乘","叉积","向量积"),("变换","换元","变量代换"),
          ("改写","换算","转换","转化"),("去心","穿孔邻域","去心邻域"),("取向","定向","法向方向")]
STOP = re.compile(r"请问|请解释|请说明|请帮我|我想知道|有什么|是什么|为什么|怎么办|怎么|这个|这里|这道题|这一题|这题|之间|时候|哪些|一下|使用了|相关的|请|如何|一回事")
TERM_ID = re.compile(r"\b[cmpCMP]\d{4}\b")
QID = re.compile(r"(?i)\b(?:zongxiti|xiti)\d+(?:-\d+)?#(?:q|exam)-\d+(?:-s\d+)?|(?:aii|ai)_(?:midterm|final)_\d{4}_\d{4}#[一二三四五六七八九十]+-\d+|\bsupp-\d+")
BOOK = re.compile(r"(?:习题\s*)?(\d{1,2})\s*-\s*(\d{1,2})\s*(?:[·/:,，]|第|\s|(?=带星|加星|星号|[★☆*＊]))\s*(?:带星(?:号)?|加星(?:号)?|星号|[★☆*＊])?\s*(?:第\s*)?(?:带星(?:号)?|加星(?:号)?|星号|[★☆*＊])?\s*(\d{1,3})\s*(?:带星(?:号)?|[★☆*＊])?\s*(?:题)?\s*(?:\(\s*(\d+)\s*\)|第\s*(\d+)\s*小问)?")
CN = "零一二三四五六七八九十"
TOTAL=re.compile(r"(总习题|习题总复习|复习题)\s*([零一二三四五六七八九十\d]+)\s*[·,，:：]?\s*(?:带星(?:号)?|加星(?:号)?|星号|[★☆*＊])?\s*(?:第\s*)?(?:带星(?:号)?|加星(?:号)?|星号|[★☆*＊])?\s*([零一二三四五六七八九十\d]+)\s*(?:带星(?:号)?|[★☆*＊])?\s*(?:题)?\s*(?:\(\s*(\d+)\s*\)|第\s*(\d+)\s*小问)?")
SUPP=re.compile(r"补充结论\s*([零一二三四五六七八九十\d]+)")
EXAM=re.compile(r"\b(a\s*i{1,2})\s*(期中|期末)?\s*(\d{4})\s*[-~至/]\s*(\d{4})\s*(?:学年)?\s*(期中|期末)?\s*(?:第|q)\s*(\d+)\s*题?",re.I)

def cnnum(s):
    if s.isdigit():return int(s)
    if "十" in s:
        left,right=s.split("十",1);return (CN.find(left) if left else 1)*10+(CN.find(right) if right else 0)
    return CN.find(s)
def norm(s):return unicodedata.normalize("NFKC",str(s or "")).replace("—","-").replace("－","-").replace("–","-")
def unpad(s):return re.sub(r"[\W_]+","",norm(s).lower())
def safe_error(e):
    return {"code":getattr(e,"code",type(e).__name__),"status":getattr(e,"status",None),"operation":getattr(e,"operation",None)}
def millis(t):return round((time.monotonic()-t)*1000,2)

def _chunks_preview(text,n=710):
    """Bounded candidate context without cutting a math environment at an arbitrary position."""
    from .stage3_math import TEX
    if len(text)<=n:return text
    stop=n
    for m in TEX.finditer(text):
        if m.start()<stop<m.end():
            stop=m.start() if m.start()>100 else m.end()
            break
    if stop>n+210:return ""
    return text[:stop].rstrip()+"…"

class Retriever:
    def __init__(self,project_root:Path|str=ROOT,model_provider=None,*,db_path=None,in_memory=False):
        self.root=Path(project_root)
        self.path=None if in_memory else (Path(db_path) if db_path else self.root/"kg/local/tmp/stage3/index.sqlite3")
        self.provider=model_provider
        # Running in a read-only environment is useful for reproducible offline tests.
        try:
            with conn(self.path) as db:self.docs,self.sources,self.g,self.q,self.index_meta=current_index(self.root,db)
        except (OSError, __import__("sqlite3").OperationalError):
            self.path=None
            with conn(None) as db:self.docs,self.sources,self.g,self.q,self.index_meta=current_index(self.root,db)
            self.index_meta["persistence"]="read-only-memory"
        self.n=self.g["N"];self.version=self.g["graph_version"]
        self.node_set=set(self.n)|set(self.q)
        self.edge_map={};self.adj=defaultdict(list);self.q_sources=defaultdict(list);self.by_node=defaultdict(list)
        self.post=defaultdict(list);self.by_formula=defaultdict(set);self.postlength={};self.by_descriptor=defaultdict(list)
        self.names={};self.dte={}
        for k,n in self.n.items():
            self.names[k]=uniq(unpad(x) for x in (n["n"],*n.get("a",[])) if len(unpad(x))>=2)
        for k,doc in self.docs.items():
            text=Counter(tokens(doc["text"]));meta=Counter(tokens(doc["title"]+" "+" ".join(doc["topic_names"])))
            alias=Counter(tokens(" ".join(a for a in doc["aliases"] if not self.valid(a) and len(a)<60)))
            self.dte[k]=(text,meta,alias)
            length=sum(text.values())+.5*sum(meta.values())
            self.postlength[k]=max(length,6)
            for token in text.keys()|meta.keys()|alias.keys():self.post[token].append(k)
            for fx in doc["formula_tokens"]:
                if len(fx)>=3:self.by_formula[tuple(fx)].add(k)
            self.by_descriptor[doc["descriptor_hash"]].append(k)
            self.q_sources[doc["owner_id"]].append(k)
            for a in doc["node_ids"]:self.by_node[a].append(k)
        self.avg=sum(self.postlength.values())/len(self.docs)
        self.idf={t:math.log(1+(len(self.docs)-len(v)+.5)/(len(v)+.5)) for t,v in self.post.items()}
        for a,b,r,w,c,k,r1,r2,*_ in self.g["E"]:
            if a in self.n and b in self.n and r1 in self.sources and r2 in self.sources:
                self.add_edge(k,a,b,r,"graph",uniq([r1,r2]),w,c)
        for k,q in self.q.items():
            for role in ROLE_TITLES:
                for n in q.get(role,[]):
                    if n in self.n:self.add_edge("role:"+k+":"+role+":"+n,k,n,ROLE_TITLES[role],"role",[k],role=role)
            for ref in q.get("textbook_refs",[]):
                if ref["id"] in self.q:self.add_edge("ref:"+k+":"+ref["id"],k,ref["id"],ref["relation"],"ref",[k,ref["id"]],ref.get("quote",""))
        for k in self.adj:self.adj[k].sort()
        self._dense_lock=threading.RLock()
        self._vectors={};self._vector_matrix=None;self._vector_keys=[];self._vector_loaded=0
        self._query_cache=OrderedDict()
        self._requests=0
    def valid(self,x):return x in self.node_set
    def add_edge(self,id,a,b,rel,kind,refs,why="",condition="",role=""):
        if id in self.edge_map:return
        self.edge_map[id]={"id":id,"a":a,"b":b,"relation":rel,"type":kind,"source_ids":refs,"role":role,
         "explanation":why,"condition":condition}
        self.adj[a].append(id);self.adj[b].append(id)
    def exact_ids(self,text):
        t=norm(text)
        choices=[];unknown=[];ranges=[]
        def capture(m,*values):
            ranges.append(m.span());known=[x for x in values if self.valid(x)]
            if known:choices.extend(known)
            else:unknown.append(m[0])
        for m in itertools.chain(QID.finditer(t),TERM_ID.finditer(t)):
            k=m[0].lower();k=k.upper() if m.re==TERM_ID else k
            capture(m,k)
        for m in TOTAL.finditer(t):
            k=f'zongxiti{cnnum(m[2])}#q-{cnnum(m[3])}'
            if m[4] or m[5]:k+="-s"+str(int(m[4] or m[5]))
            capture(m,k)
        for m in BOOK.finditer(t):
            # Dates and integrands must not look like an explicit exercise request.
            if m.start() and (t[m.start()-1].isdigit() or t[m.start()-1]=="#"):continue
            if not ("题" in m[0] or t[m.end():m.end()+2].startswith("题") or
                    len(m[0].strip())==len(t.strip()) or m[4] or m[5]):continue
            prefix=f"xiti{int(m[1])}-{int(m[2])}#"
            sfx=f'-{int(m[3])}'+(("-s"+str(int(m[4] or m[5]))) if m[4] or m[5] else "")
            capture(m,prefix+"q"+sfx,prefix+"exam"+sfx)
        for m in SUPP.finditer(t):capture(m,"supp-"+str(cnnum(m[1])))
        for m in EXAM.finditer(t):
            eids=[m[1].lower().replace(" ","")+"_"+({"期中":"midterm","期末":"final"}[x])+"_"+m[3]+"_"+m[4] for x in ([m[2] or m[5]] if m[2] or m[5] else ["期中","期末"])]
            vals=[k for k,q in self.q.items() if q.get("exam_id") in eids and str(q.get("number"))==str(int(m[6]))]
            capture(m,*vals)
        sections=list(t)
        for a,b in ranges:sections[a:b]=" "*(b-a)
        return uniq(choices),uniq(unknown),"".join(sections).strip()
    def _synonyms(self,text):
        return uniq(t for group in SYNONYMS if any(x in text for x in group) for t in group)
    def _features(self,qf):
        features=set()
        for f in qf:
            ops=set(f)
            if "lim" in ops:features.add("极限")
            if any(f[i+1]=="(" and f[i+3]=="(" and f[i].isalpha() and f[i+2].isalpha() for i in range(len(f)-3)):features.add("复合")
            if "partial" in ops:features.add("偏导")
            if ops&{"int","iint","iiint","oint"}:features.add("积分")
            if "iint" in ops:features.add("二重积分")
            if "iiint" in ops:features.add("三重积分")
            if "nabla" in ops:features.add("梯度")
            if "sum" in ops:features.add("求和")
            if "prod" in ops:features.add("累乘")
        return features
    def term_match(self,text):
        ft=unpad(STOP.sub("",text));matches={}
        syn=self._synonyms(text);value={unpad(x) for x in syn}
        if len(ft)<2:return []
        cut=re.findall(r"[\u3400-\u9fff]+",ft)
        tgrams={x[i:i+2] for x in cut for i in range(len(x)-1)}
        for k,names in self.names.items():
            for n in names:
                if ft==n:sc=9+min(3,len(n)*.22)
                elif (n in ft or n in value) and len(n)>1:sc=5+min(4,len(n)*.40)
                elif ft in n and len(ft)>=2:sc=3+min(3.5,len(ft)*.55)
                else:
                    ng={n[i:i+2] for i in range(len(n)-1) if re.fullmatch(r"[\u3400-\u9fff]{2}",n[i:i+2])}
                    overlap=ng&tgrams
                    if len(overlap)<2 or len(overlap)/max(1,len(ng))<.46:continue
                    strength=sum(min(6,self.idf.get(x,3.4)) for x in overlap)
                    sc=3.7+3.8*len(overlap)/len(ng)+min(.8,strength*.034)
                matches[k]=max(sc,matches.get(k,0))
        out=sorted(matches,key=lambda k:(-matches[k],k))
        return [(k,matches[k]) for k in out[:10]]
    def _intent(self,text):
        return {"guided":bool(GUIDED.search(text)),"method":bool(METHODS.search(text)),
          "why":bool(WHY.search(text)),"compare":bool(COMPARE.search(text)),
          "example":bool(EXAMPLES.search(text)),"citations":bool(CITE.search(text)),
          "proof":bool(PROOF.search(text)),"definition":bool(re.search(r"是什么|定义|怎么定义|定理.*条件|定理.*内容|条件|形式",text)),
          "answer":bool(re.search(r"答案|结果|多少|选什么|答案为",text)),
          "why_path":bool(re.search(r"易错|反例|陷阱|符号|错|不一定",text))}
    def _allowed(self,d,seen):
        if not seen["guided"]:return True
        if d["kind"] in {"answer","alternative","solution","method"}:return False
        if d["source_type"]=="past_exam" and d["kind"]!="stem":return False
        return True
    def _lex(self,text,known,terms,intent,maxpool=64):
        qf=formulas(text,cap=25); words=Counter(tokens(STOP.sub("",text))); top=defaultdict(float)
        for s in self._synonyms(text):words.update(tokens(s))
        if re.search(r"化(?:成|为)?第[一二三四五六七八九十\d]型",text):words.update(tokens("转换 改写"))
        op_features=self._features(qf)
        # Add ordinary math terminology from formula structure. This affects recall only,
        # never exact formula matching or equivalence (x->0 and x->1 remain distinct).
        for f in sorted(op_features):words.update(tokens(f))
        if {"复合","极限"}<=op_features:words.update(tokens("复合极限 复合函数 函数极限"))
        for term,c in words.items():
            for k in self.post.get(term,[]):
                textc,title,alias=self.dte[k]
                f=textc.get(term,0)+2.6*title.get(term,0)+2*alias.get(term,0)
                dlen=self.postlength[k]; norm=1.45*(.27+.73*dlen/self.avg)
                top[k]+=self.idf[term]*min(1.4,1+math.log(c))*(f*2.45)/(f+norm)
        candidates=set(heapq.nlargest(max(160,maxpool*4),top,key=top.get))
        for fx in qf:
            candidates.update(self.by_formula.get(fx,set()))
        for k in known:
            candidates.update(self.q_sources.get(k,[]))
            v=self.q.get(k,{})
            for ref in [*v.get("supp_refs",[]),v.get("solution_ref"),*[x["id"] for x in v.get("textbook_refs",[])]]:
                if ref:candidates.update(self.q_sources.get(ref,[]))
        for k,w in terms:
            if w>=5:
                candidates.update(self.q_sources.get(k,[]))
                # Other core pieces matched by topic/alias are already in the BM25 postings.
        fmatch={}; lexical={}
        focus=text
        for k in candidates:
            d=self.docs[k]; own=d["owner_id"];kind=d["kind"]
            if not self._allowed(d,intent):continue
            score=top.get(k,0.0)
            if score>0:
                score=math.log1p(score)*14
            if qf:
                boost,tag,matched=formula_signal(qf,tuple(map(tuple,d["formula_tokens"])))
                if tag!="none":
                    # Short atoms such as z=0 are evidence matches, not identifiers for an entire exercise.
                    matched=uniq(matched)
                    max_len=max((len(s.split()) for s in matched),default=0)
                    # Frequent short strings like x->0 are weak matches when other constraints were supplied.
                    fset=[tuple(s.split()) for s in matched]
                    specificity=max([math.log1p(len(self.docs)/(len(self.by_formula.get(x,[]))+.5)) for x in fset],default=0)
                    if tag=="exact":
                        strength=(.20 if max_len<4 else .45 if max_len<7 else 1.0)*min(1.0,.36+specificity/8)
                        if len(qf)>1:strength*=.55+.45*len(matched)/len(qf)
                        score+=boost*strength
                    else:score+=boost
                    fmatch[k]={"kind":tag,"formulas":matched,"matched":len(matched),"query_formula_count":len(qf),"max_tokens":max_len}
            named=next((w for a,w in terms if d["owner_id"]==a),0)
            if named and kind in {"definition","conclusion","notice"}:score+=4*named
            if kind=="definition" and intent["definition"] and named:score+=12
            if kind=="definition" and {"复合","极限"}<=op_features and any("复合" in n and "极限" in n for n in self.names.get(own,[])):score+=23
            if kind=="conclusion" and intent["definition"]:score+=5
            if kind=="stem" and known and own in known:score+=15 if intent["guided"] or intent["citations"] else 3
            if kind=="stem" and intent["example"]:score+=5
            if kind=="answer":score+=7 if intent["answer"] else -8
            if kind=="editor_note":score+=(6 if "编者注" in focus else -9)
            if kind=="notice":score+=(13 if intent["why_path"] else 2 if intent["why"] else -3)
            if intent["method"] and kind in {"method","alternative"}:
                method=METHODS.search(focus)
                if method and d["details"] and method[0] in d["details"]:score+=20
                else:score+=8
            if intent["proof"] and kind in {"solution","method","alternative"}:score+=4
            if kind=="relation":score-=4
            if kind=="definition" and intent["why"] and named:score+=6
            if known and own in known:score+=58+(11 if kind in {"solution","alternative","method"} and not intent["guided"] else 0)
            if known and self.q.get(own,{}).get("parent_id") in known:score+=8
            if known and any(self.q.get(a,{}).get("solution_ref")==own and own!=a for a in known) and kind in {"alternative","solution","method"}:score+=28
            if known and any(any(o.get("id")==own for o in self.q.get(qid,{}).get("textbook_refs",[])) for qid in known):score+=39+(23 if intent["citations"] else 0)
            if score>0:lexical[k]=score
        ranked=sorted(lexical,key=lambda k:(-lexical[k],k))[:maxpool]
        return ranked,lexical,fmatch,qf
    def _load_dense(self):
        if self.path is None:return
        if self._vector_loaded and time.monotonic()-self._vector_loaded<15:return
        with self._dense_lock:
            with conn(self.path) as db:self._vectors=load_vectors(db)
            self._vectors={k:v for k,v in self._vectors.items() if k in self.by_descriptor}
            self._vector_matrix=None;self._vector_keys=list(self._vectors)
            if self._vector_keys:
                try:
                    import numpy as np
                    return_dim=Counter(n for n,_ in self._vectors.values()).most_common(1)[0][0]
                    self._vector_keys=[k for k in self._vector_keys if self._vectors[k][0]==return_dim]
                    self._vector_matrix=np.vstack([np.frombuffer(self._vectors[k][1],dtype="<f4") for k in self._vector_keys])
                except ImportError:pass
            self._vector_loaded=time.monotonic()
    def _dense(self,text,lex_scores,intent,use_models):
        status={"requested":EMBEDDING_MODEL,"mode":"off","coverage_chunks":0,"eligible_chunks":len(self.docs),"vectors":0,"latency_ms":0,"sent_count":0}
        if not use_models or self.provider is None:return [],{},status
        start=time.monotonic()
        try:
            self._load_dense()
            status.update(vectors=len(self._vectors),coverage_chunks=sum(len(self.by_descriptor[x]) for x in self._vectors))
            if not self._vectors:
                status.update(mode="index_empty",latency_ms=millis(start))
                return [],{},status
            signal="Instruct: 为高等数学学习问答检索相关定义、教材题目和原解所需证据。\nQuery: "+text[:1850]
            key=digest(signal); v=None
            with self._dense_lock:
                if key in self._query_cache:
                    v=self._query_cache[key];self._query_cache.move_to_end(key)
            if v is None:
                status["sent_count"]=1
                v=self.provider.embed([signal])[0]
                with self._dense_lock:
                    self._query_cache[key]=v
                    while len(self._query_cache)>72:self._query_cache.popitem(last=False)
            length=math.sqrt(sum(x*x for x in v))
            vx=[x/length for x in v]
            if self._vector_matrix is not None and self._vector_matrix.shape[1]==len(v):
                import numpy as np
                scores=self._vector_matrix @ np.asarray(vx,dtype="float32")
                best=heapq.nlargest(min(65,len(scores)),range(len(scores)),key=lambda i:float(scores[i]))
                remote=[(self._vector_keys[i],float(scores[i])) for i in best]
            else:
                remote=[]
                for k,(n,b) in self._vectors.items():
                    if n==len(v):remote.append((k,sum(a*b for a,b in zip(vx,struct.unpack(f"<{n}f",b)))))
                remote=heapq.nlargest(65,remote,key=lambda a:a[1])
            if not remote:raise ValueError("dense dimension mismatch")
            dense={}
            for f,sim in remote:
                docs=[k for k in self.by_descriptor[f] if self._allowed(self.docs[k],intent)]
                # A shared taxonomy descriptor is not evidence that every underlying question is relevant.
                for k in sorted(docs,key=lambda k:(-lex_scores.get(k,0),k))[:2]:
                    dense[k]=sim
            ids=sorted(dense,key=lambda k:(-dense[k],-lex_scores.get(k,0),k))[:56]
            status.update(mode="semantic" if status["sent_count"] else "cached_query",model=self._model("embedding",EMBEDDING_MODEL),latency_ms=millis(start))
            return ids,dense,status
        except Exception as e:
            status.update(mode="degraded",error=safe_error(e),latency_ms=millis(start))
            return [],{},status
    def _model(self,operation,requested):
        actual=getattr(self.provider,"served_models",{})
        if isinstance(actual,Mapping) and actual.get(operation):return actual[operation]
        return requested

    def _etype(self,edge,src,intent):
        typ=edge["type"];rel=edge["relation"]
        if typ=="ref":return 1.7 if intent["citations"] else 1.04
        if typ=="role":
            role=edge["role"]
            weight={"main":1.6,"methods":1.35,"inferred_methods":.55,"alternatives":.8,
              "prerequisites":.84,"warnings":.94,"related":.32,"supp_refs":1.33,"attached_conclusions":1.12}[role]
            if role=="alternatives" and intent["method"]:weight*=1.9
            if role=="warnings" and intent["why_path"]:weight*=1.8
            if role=="prerequisites" and intent["why"]:weight*=1.4
            if src==edge["b"] and not (intent["example"] or intent["citations"]):weight*=.33
            if role=="inferred_methods" and intent["proof"]:weight*=.84
            return weight
        if "前置" in rel:return 1.42 if intent["why"] else 1.15
        if "易错" in rel:return 1.55 if intent["why_path"] else .71
        if "补充结论" in rel:return 1.25 if intent["why"] else .94
        if "类比" in rel:return .60
        if "复用" in rel:return 1.20 if intent["compare"] else .80
        return 1.04
    def _other(self,e,k):return e["b"] if e["a"]==k else e["a"]
    def _branches(self,k,seeds,intent,view,limit=14):
        def boost(e):
            n=self._other(e,k); w=self._etype(e,k,intent)
            if n in self.q and k in self.n:
                # High-degree terms are allowed to expose concrete problems, with a strict top-k per vertex.
                w*=.76 if not intent["example"] else 1.10
            if view=="structure":w/=(1+min(48,len(self.adj[n])))**.19
            return w*(1+.7*seeds.get(n,0))
        edges=[self.edge_map[id] for id in self.adj[k]]
        return sorted(((boost(e),e,self._other(e,k)) for e in edges),
                key=lambda a:(-a[0],a[1]["id"]))[:limit]
    def _witness(self,known,term_w,ranked,intent,depth):
        nodes={};refs=set(known)
        for k in known:nodes[k]=1.0
        for t,w in term_w[:5]:
            if w>=3.8:nodes[t]=max(nodes.get(t,0),min(.85,w/10))
        for k in ranked[:11]:
            d=self.docs[k]
            if d["kind"]=="relation":continue
            if refs and d["owner_id"] not in refs and not intent["compare"] and d["kind"] not in {"definition","conclusion"}:continue
            for n in d["node_ids"]:
                if self.valid(n):nodes.setdefault(n,.35 if refs else .53)
            if len(nodes)>=12:break
        if len(nodes)>12:nodes=dict(sorted(nodes.items(),key=lambda r:-r[1])[:12])
        for qid in known:
            for a in self.q.get(qid,{}).get("textbook_refs",[]):
                if self.valid(a["id"]):nodes.setdefault(a["id"],.61)
        ans={}
        # Keep paths rooted in what the user actually named when available.
        # Other expansion seeds still contribute to the broad candidate pool.
        starts=known or [n for n,w in list(nodes.items())[:5]]
        if intent["compare"]:starts=uniq([*starts,*[k for k,_ in term_w[:4] if k in nodes]])
        if not starts:return ans,nodes
        for a in starts[:8]:
            frontier=[([a],[],nodes.get(a,.6))]
            for h in range(1,depth+1):
                nxt=[]
                for nn,ee,score in frontier:
                    k=nn[-1]
                    for rate,e,v in self._branches(k,nodes,intent,"multihop",16 if h==1 else 10):
                        if v in nn:continue
                        sv=score*(.49+.20*min(2.04,rate))
                        p=([*nn,v],[*ee,e["id"]],sv)
                        key=(a,v)
                        if key not in ans or (len(ans[key][1])==h and ans[key][2]<sv):ans[key]=p
                        nxt.append(p)
                frontier=sorted(nxt,key=lambda x:(-x[2],x[0][-1]))[:30]
        return ans,nodes
    def _diffusion(self,seeds,intent):
        """Relation-weighted personalized walk with restart, adaptive degree normalization."""
        if not seeds:return {}
        z=sum(seeds.values()); restart={n:s/z for n,s in seeds.items()}; mass=dict(restart)
        for _ in range(5):
            change=defaultdict(float,{n:.43*s for n,s in restart.items()})
            for n,share in sorted(mass.items(),key=lambda a:-a[1])[:250]:
                nn=self._branches(n,seeds,intent,"structure",21)
                t=sum(a for a,_,_ in nn)
                if not t:
                    change[n]+=share*.57;continue
                for s,e,k in nn:change[k]+=.57*share*s/t
            mass=dict(sorted(change.items(),key=lambda a:-a[1])[:370])
        return mass
    def _graph_candidates(self,known,terms,rank,lex,intent,strategy,cap=52):
        if strategy=="hybrid":return {},{}, {},{},{}
        depth=3 if intent["compare"] or len(known)>1 else 2
        witness,seeds=self._witness(known,terms,rank,intent,depth)
        mass=self._diffusion(seeds,intent) if strategy=="structure" else {}
        root_strength=defaultdict(float)
        for (s,n),(nodes,ee,w) in witness.items():root_strength[n]=max(w,root_strength[n])
        for n,s in seeds.items():root_strength[n]=max(root_strength[n],s*.77)
        graph={}; diffusion={}; connective={}
        strong=[k for k,w in terms if w>=7.3][:4]
        if strategy=="structure" and intent["compare"] and len(strong)>=2:
            for a,b in itertools.combinations(strong,2):
                aa={self._other(self.edge_map[i],a) for i in self.adj[a] if self.edge_map[i]["type"]=="graph"}
                bb={self._other(self.edge_map[i],b) for i in self.adj[b] if self.edge_map[i]["type"]=="graph"}
                for k in (aa&bb)&self.n.keys():
                    if k in strong:continue
                    for doc_id in self.q_sources.get(k,[]):
                        d=self.docs[doc_id]
                        if d["kind"] in {"definition","conclusion"}:
                            connective[doc_id]=max(connective.get(doc_id,0),.35+min(.12,lex.get(doc_id,0)/800))
                            root_strength[k]=max(root_strength[k],.91)
        def relevance(d):
            kind=d["kind"]
            if kind=="definition":return 1.29 if intent["why"] or intent["definition"] else 1.12
            if kind=="relation":return .85 if intent["compare"] else .69
            if kind=="conclusion":return 1.17
            if kind=="stem":return 1.15 if intent["example"] else .89
            if kind=="alternative":return 1.26 if intent["method"] else .89
            if kind=="editor_note":return .85 if intent["why"] else .60
            if kind=="notice":return 1.25 if intent["why_path"] else .87
            if kind=="answer":return .86 if intent["answer"] else .62
            return 1.02
        for n,score in sorted(root_strength.items(),key=lambda a:(-a[1],a[0]))[:125]:
            candidates=[k for k in self.by_node.get(n,[]) if self._allowed(self.docs[k],intent)]
            ds=sorted(candidates,key=lambda k:(-(relevance(self.docs[k])*(1+min(150,lex.get(k,0))/150)),k))[:7]
            for k in ds:
                d=self.docs[k]; w=relevance(d); links=sum(relation not in {"related","inferred_methods"} for relation in d["role_map"])
                graph[k]=max(graph.get(k,0),(score+.35*min(1.0,lex.get(k,0)/100))*w)
                diffusion[k]=max(diffusion.get(k,0),mass.get(n,0)*w*(1+min(links,4)*.04))
        # Direct edge explanations are evidence only for the actual observed relation, never a generated hop.
        for (_,n),(nodes,ee,score) in witness.items():
            if not ee:continue
            e=self.edge_map[ee[-1]]
            if e["type"]=="graph":
                for id in self.q_sources.get(e["id"],[]):
                    graph[id]=max(graph.get(id,0),score*(1.18 if intent["compare"] else 1.03))
                    diffusion[id]=max(diffusion.get(id,0),min(mass.get(e["a"],0),mass.get(e["b"],0)))
        gr=heapq.nlargest(cap,graph,key=graph.get); df=heapq.nlargest(cap,diffusion,key=diffusion.get)
        for k in connective:
            if k not in gr:gr.append(k)
        return {k:graph[k] for k in gr if k in graph},{k:diffusion[k] for k in df if diffusion[k]>0},witness,seeds,connective
    def _topic_views(self,d,intent):
        k=d["kind"]
        views={
          "stem":["问题定位"],"answer":["结果核验"],"solution":["求解步骤"],"alternative":["原文另解","求解步骤"],
          "method":["求解步骤"],"definition":["概念与条件"],"conclusion":["概念与条件","方法依据"],"notice":["易错与约束"],
          "editor_note":["学习提示"],"relation":["知识联系","概念与条件"]}[k][:]
        if intent["example"] and d["source_type"]=="past_exam":views.append("原卷实例")
        return views
    def _rerank(self,text,ids,use_models):
        status={"requested":RERANK_MODEL,"mode":"off","latency_ms":0,"sent_count":0}
        if not use_models or self.provider is None or not ids:return {},status
        start=time.monotonic()
        try:
            docs=[]
            for k in ids:
                d=self.docs[k]
                # Course Q/A authorization applies to the question's bounded candidates. Do not send private editor notes or standalone answers to rerank.
                if d["private"] or d["kind"]=="answer":
                    excerpt=""
                else:excerpt=_chunks_preview(d["text"],590)
                docs.append(d["descriptor"]+("\n"+excerpt if excerpt else ""))
            status["sent_count"]=len(docs)
            values=self.provider.rerank(text[:1850],docs,top_n=len(docs))
            vals=[(ids[r["index"]],float(r["relevance_score"])) for r in values]
            if len({k for k,_ in vals})!=len(ids) or any(not math.isfinite(v) for _,v in vals):
                raise ValueError("rerank response must cover the exact candidate list")
            ranks=dict(sorted(vals,key=lambda a:(-a[1],a[0])))
            status.update(mode="scored",model=self._model("rerank",RERANK_MODEL),latency_ms=millis(start))
            return ranks,status
        except Exception as e:
            status.update(mode="degraded",error=safe_error(e),latency_ms=millis(start))
            return {},status
    def _path(self,nn,ee,score,ev,match=None):
        es=[self.edge_map[x] for x in ee]
        direction=[1 if e["a"]==a else -1 for e,a in zip(es,nn)]
        if len(set(nn))!=len(nn) or any((e["a"],e["b"])!=(a,b) if dr==1 else (e["b"],e["a"])!=(a,b)
           for a,b,e,dr in zip(nn,nn[1:],es,direction)):raise ValueError("non-graph path")
        refs=uniq([*[n for n in nn if n in self.q or n.startswith("supp-")],
         *[k for e in es for k in e["source_ids"]]])
        return {"id":nn[0]+":"+((">".join(ee)) if ee else "solo"),"nodes":nn,"edges":ee,
          "directions":direction,"source_ids":refs,"evidence_ids":uniq(ev),"citation_ids":[],
          "cited":False,"score":round(score,7),**({"bridge":True} if match else {})}
    def _paths(self,known,terms,final,witness,seeds,intent,strategy):
        if strategy=="hybrid":return [],[]
        if not final:return [],[]
        roots=uniq([*known,*[k for k,w in terms[:4] if w>=5],*[self.docs[k]["owner_id"] for k in final[:2] if self.valid(self.docs[k]["owner_id"])]])[:5]
        if not roots:roots=list(seeds)[:3]
        out={}
        def add(s,ns,es,score,ev,match=None):
            p=self._path(ns,es,score,ev,match)
            if p["id"] in out:
                row=out[p["id"]];row["evidence_ids"]=uniq([*row["evidence_ids"],*p["evidence_ids"]])
                if match:row["bridge"]=True
            else:out[p["id"]]=p
        for s in roots:
            here=[(k,x) for (a,k),x in witness.items() if a==s]
            for id in final:
                doc=self.docs[id]; owner=doc["owner_id"]; nodes=set(doc["node_ids"])
                ev=None
                if doc["kind"]=="relation":
                    choices=[(nn,ee,v) for _,(nn,ee,v) in here if owner in ee]
                    if choices:ev=max(choices,key=lambda p:(-len(p[1]),p[2]))
                    elif owner in self.edge_map:
                        e=self.edge_map[owner]
                        if s in (e["a"],e["b"]):ev=([s,self._other(e,s)],[owner],.8)
                else:
                    choices=[p for k,p in here if k in nodes and k!=s]
                    if choices:ev=max(choices,key=lambda p:(-len(p[1]),p[2]))
                if ev:add(s,*ev,[id])
                elif owner==s:add(s,[s],[],1,[id])
            if intent["compare"]:
                for k,p in here:
                    if k in roots and s!=k:
                        nn,ee,v=p
                        evidence=[id for id in final if self.docs[id]["owner_id"] in ee or self.docs[id]["owner_id"] in nn]
                        if evidence:add(s,nn,ee,v,evidence,True)
            if not any(p["nodes"][0]==s and p["edges"] for p in out.values()) and here:
                _,p=max(here,key=lambda a:(-len(a[1][1]),a[1][2]))
                add(s,*p,[])
        ordered=sorted(out.values(),key=lambda p:(-bool(p.get("bridge")),-bool(p["edges"]),-bool(p["evidence_ids"]),-p["score"],p["id"]))[:25]
        return roots,ordered
    def _view_order(self,intent,known):
        out=[]
        if known:out.append("问题定位")
        if intent["method"]:out.append("原文另解")
        if intent["why_path"]:out.append("易错与约束")
        if intent["why"] or intent["definition"]:out.append("概念与条件")
        if intent["compare"]:out.append("知识联系")
        if intent["example"]:out.append("原卷实例")
        if intent["proof"] and not intent["guided"]:out.append("求解步骤")
        if intent["answer"] and not intent["guided"]:out.append("结果核验")
        return uniq([*out,"概念与条件","方法依据"])
    def _choose(self,pool,weights,limit,known,intent,strategy,terms,bridge_ids=()):
        out=[];owners=Counter();previous=set();groups=Counter();families=Counter();views_order=self._view_order(intent,known)
        chapter_terms=defaultdict(set)
        for t,v in terms:
            if v>=5.8:chapter_terms[self.n[t]["c"]].add(t)
        known=set(known)
        bridge_ids=set(bridge_ids); bridge_done=False
        threshold=max(weights.values(),default=0)*.40
        while pool and len(out)<limit:
            def priority(k):
                d=self.docs[k]; owner=d["owner_id"];views=self._topic_views(d,intent)
                cur=weights[k]-.13*max(0,owners[owner]-(1 if owner in known else 0))
                marker=d["kind"] if d["kind"] in {"solution","alternative","editor_note"} else "primary"
                cur-=.086*max(0,groups[(owner,marker)]-1)
                family=self.q.get(owner,{}).get("parent_id") or owner
                if family not in known and owner not in known:
                    cur-=.115*min(3,families[family])
                if d["kind"]=="definition" and intent["compare"] and (owner in chapter_terms[d["chapter"]]) and owner not in previous:
                    cur+=.24
                if strategy=="structure":
                    fresh=[x for x in views if x not in previous and x in views_order]
                    if fresh:cur+=.12-.012*min(views_order.index(x) for x in fresh)
                    if d["kind"]=="definition" and not d["owner_id"] in previous and intent["compare"]:cur+=.06
                    if any(t in d["terms"] for t,w in terms if w>=5 and t not in previous):cur+=.06
                return cur
            pin=[k for k in pool if intent["guided"] and self.docs[k]["owner_id"] in known and self.docs[k]["kind"]=="stem"]
            # Preserve at least one verifiable bridge when two explicit named concepts converge on one graph node.
            # Only structure does this; take one slot within (not beyond) the identical top-k evidence budget.
            relevant_bridges=[k for k in pool if k in bridge_ids and weights[k]>=threshold]
            available=pin if pin and not out else (relevant_bridges if relevant_bridges and not bridge_done and len(out)==min(2,limit-1) else pool)
            k=max(available,key=lambda k:(priority(k),weights[k],k))
            bridge_done|=k in bridge_ids
            d=self.docs[k];pool.remove(k);out.append(k);owners[d["owner_id"]]+=1;groups[(d["owner_id"],d["kind"])]+=1
            families[self.q.get(d["owner_id"],{}).get("parent_id") or d["owner_id"]]+=1
            previous.update(self._topic_views(d,intent));previous.add(d["owner_id"])
        return out,views_order

    def retrieve(self,query,context=None,limit=8,*,strategy="structure",use_models=True,rerank_k=24,variant=None):
        """Stable, auditable snapshot. All strategies share the same shortlist and evidence budgets."""
        start=time.monotonic();strategy=STRATEGIES.get(variant or strategy)
        if strategy is None:raise ValueError("strategy must be hybrid, multihop, structure or structure2")
        if strategy=="structure2":
            from .stage3_retrieval_v2 import retrieve_c2
            return retrieve_c2(self,query,context,limit,use_models=use_models,rerank_k=rerank_k)
        user=norm(query).strip()[:1500];ctx=dict(context or {})
        selected=norm(ctx.get("selected_text") or ctx.get("text")).strip()[:750]
        cids=ctx.get("ids",[])
        cids=[k for k in cids if isinstance(k,str) and self.valid(k)][:7] if isinstance(cids,(tuple,list)) else []
        limit=max(1,min(int(limit),16));rerank_k=max(limit,min(int(rerank_k),48))
        known,unknown,message=self.exact_ids(user)
        qid_requested=bool(known and any(k in self.q for k in known))
        known=uniq([*known,*cids])
        # Explicitly unsupported addresses never become a guess about another problem.
        wrong=bool(unknown and not qid_requested and not any(k.startswith("supp-") for k in known if k not in cids))
        message=(message+" "+selected).strip()
        lookup=message or user
        intent=self._intent(lookup)
        if ctx.get("mode") in {"hint","guided"}:intent["guided"]=True
        ts=self.term_match(message)
        fs=self._features(formulas(lookup,cap=25))
        if {"复合","极限"}<=fs:
            expanded=[(k,7.9) for k,names in self.names.items() if any("复合" in n and "极限" in n for n in names)]
            ts=sorted(dict([*expanded,*ts]).items(),key=lambda x:(-x[1],x[0]))[:10]
        if intent["compare"]:
            pieces=[p for p in JOIN.split(message) if p.strip()]
            extra=[]
            for a in pieces:
                allowed=self.term_match(a)
                if allowed and allowed[0][1]>=4.9:extra.append(allowed[0])
            ts=sorted(dict([*ts,*extra]).items(),key=lambda x:(-x[1],x[0]))[:10]
        status={"strategy":strategy,"model_requested":{"embeddings":EMBEDDING_MODEL,"rerank":RERANK_MODEL},
          "intent":intent,"budget":{"bm25":64,"dense":56,"graph":52,"rerank":rerank_k,"final":limit},
          "stages":{"bm25":[],"dense":[],"fused":[],"graph":[],"diffusion":[],"rerank":[],"final":[]},
          "model_calls":{},"context_ids":known,"unknown_addresses":unknown}
        out={"graph_version":self.version,"strategy":strategy,"hits":[],"sources":[],"root_ids":[],"paths":[],
          "edge_map":{},"no_match":False,"unresolved":unknown,"trace":status}
        if wrong or (not user and not known and not selected):
            out["no_match"]=True;out["no_match_reason"]="unknown_address" if wrong else "empty_query"
            status["elapsed_ms"]=millis(start)
            out["evidence"]=out["hits"]
            return out
        rr_text=lookup[:1690]+(("\n书内题目位置："+'、'.join(self.sources[k]["title"] for k in known[:2])) if known else "")
        lexical,bscores,fm,qf=self._lex(lookup,known,ts,intent)
        # If plain BM25 caught only boilerplate phrase overlaps, do not emit an unrelated graph.
        if not known and not ts and not qf:
            norm_words=tuple(set(tokens(STOP.sub("",lookup))))
            if not norm_words or (lexical and max(bscores[k] for k in lexical)<27 and not intent["definition"]):
                lexical=[];bscores={}
        dense,dscores,dmeta=self._dense(rr_text,bscores,intent,use_models)
        weights=defaultdict(float)
        for ids,factor,offset in ((lexical,.82,22),(dense,.31,15)):
            for i,k in enumerate(ids):weights[k]+=factor/(1+i/offset)
        for k in lexical:
            d=self.docs[k];own=d["owner_id"]
            if own in known:weights[k]+=.51
            if any(own==self.q.get(a,{}).get("solution_ref") and own!=a for a in known) and d["kind"] in {"solution","method","alternative"}:weights[k]+=.23
            if fm.get(k,{}).get("kind")=="exact" and fm[k].get("max_tokens",0)>=6:weights[k]+=.20
            if d["kind"] in {"definition","conclusion"} and any(own==t and v>=5 for t,v in ts[:5]):weights[k]+=.15
            if intent["citations"] and any(any(ref["id"]==own for ref in self.q.get(a,{}).get("textbook_refs",[])) for a in known):weights[k]+=.32
        fused=sorted(weights,key=lambda k:(-weights[k],k));base_weights=dict(weights)
        gscore,diff,witness,seeds,connective=self._graph_candidates(known,ts,fused,bscores,intent,strategy)
        for k,x in gscore.items():
            # A purely related example is retained, but not automatically allowed to beat an exact source.
            bonus=.19*min(x/1.25,1.35)
            if k not in weights:bonus+=.12
            weights[k]+=bonus
        if diff:
            peak=max(diff.values())
            for k,x in diff.items():
                weights[k]+=.15*math.sqrt(x/peak)
        for k,boost in connective.items():weights[k]+=boost
        # The strategy may change ordering and contents, never the shared shortlist or final budgets.
        pool=sorted(weights,key=lambda k:(-weights[k],k))
        qcontext=self._choose(pool[:max(48,rerank_k*2)].copy(),weights,rerank_k,known,intent,strategy,ts,connective)[0]
        reranked,rmeta=self._rerank(rr_text,qcontext,use_models)
        rrank={k:i for i,k in enumerate(reranked)}
        final_score={k:weights[k]+(.35/(1+rrank[k]/9) if k in rrank else 0) for k in qcontext}
        final,desired_views=self._choose(qcontext.copy(),final_score,limit,known,intent,strategy,ts,connective)
        def traces(ids,scores):
            return [{"id":k,"source_id":self.docs[k]["source_id"],"owner_id":self.docs[k]["owner_id"],
              "kind":self.docs[k]["kind"],"aliases":self.docs[k]["aliases"],"score":round(float(scores[k]),7)} for k in ids]
        gs=sorted(gscore,key=lambda k:(-gscore[k],k)); df=sorted(diff,key=lambda k:(-diff[k],k))
        status["stages"]={"bm25":traces(lexical,bscores),"dense":traces(dense,dscores),"fused":traces(fused,base_weights),
          "graph":traces(gs,gscore),"diffusion":traces(df,diff),"shared_neighbours":traces(connective,connective),"rerank_input":traces(qcontext,weights),
          "rerank":traces(reranked,reranked),"final":traces(final,final_score)}
        status["model_calls"]={"embeddings":dmeta,"rerank":rmeta}
        status["coverage"]={"desired":desired_views,"complete":uniq(a for k in final for a in self._topic_views(self.docs[k],intent))}
        status["formula_queries"]=[" ".join(v) for v in qf]
        sources=set();path_roots,paths=self._paths(known,ts,final,witness,seeds,intent,strategy)
        for id in final:
            d=self.docs[id]
            data={k:v for k,v in d.items() if k not in {"descriptor","descriptor_hash","formula_tokens","private"}}
            data.update(formula_match=fm.get(id,{"kind":"none","formulas":[]}),score=round(final_score[id],7),
                views=uniq([*self._topic_views(d,intent),*(["共现证据桥"] if id in connective else [])]),kind=d["kind"],term_ids=d["terms"])
            if "tex" not in data and any(c in data["text"] for c in ("$","\\[","\\(")):
                data["tex"]=data["text"]
            if id in dscores:data["dense_score"]=round(dscores[id],7)
            if id in reranked:data["rerank_score"]=round(reranked[id],7)
            sources.update(d["source_ids"]);out["hits"].append(data)
        for p in paths:sources.update(p["source_ids"])
        out.update(paths=paths,root_ids=path_roots,sources=[self.sources[k] for k in sorted(sources) if k in self.sources],
          evidence=out["hits"],edge_map={x:{**self.edge_map[x],"a":self.edge_map[x]["a"],"b":self.edge_map[x]["b"],
            "rel":self.edge_map[x]["relation"],"refs":self.edge_map[x]["source_ids"],
            "why":self.edge_map[x]["explanation"]} for p in paths for x in p["edges"]},no_match=not final)
        if any(k in connective for k in final):status["coverage"]["complete"].append("共现证据桥")
        out["evidence_groups"]=[{"view":v,"evidence_ids":[d["id"] for d in out["hits"] if v in d["views"]],
             "path_ids":[p["id"] for p in paths if any(k in p["evidence_ids"] for k in [d["id"] for d in out["hits"] if v in d["views"]])]}
             for v in status["coverage"]["complete"]]
        if not final:out["no_match_reason"]="no_reliable_match"
        status["elapsed_ms"]=millis(start);return out

    def index_status(self):
        self._load_dense()
        count=len(self._vectors); coverage=sum(len(self.by_descriptor[k]) for k in self._vectors)
        return {"graph_version":self.version,"chunks":len(self.docs),"vectors":count,"cached":count,
                "descriptors":len(self.by_descriptor),"total_descriptors":len(self.by_descriptor),"coverage_chunks":coverage,
                "complete":count==len(self.by_descriptor),"persistence":self.index_meta.get("persistence","sqlite"),
                "embedding_model":EMBEDDING_MODEL}

    def build_vectors(self,*,max_batches=20,batch_size=24,live=False,progress=None,concurrency=1):
        if self.path is None:
            raise ValueError("A persistent local database is required for reusable embedding vectors")
        if live and self.provider is None:
            raise ValueError("No Qwen provider is configured")
        cap=max(0,min(int(max_batches),640));size=max(1,min(int(batch_size),40))
        plan,cnt=vector_plan(self.docs)
        with conn(self.path) as db:
            avail=load_vectors(db)
            ordered=[(k,t) for k,t in plan if k not in avail]
            state={"live":live,"target_descriptors":len(plan),"chunks":len(self.docs),
                "cached_before":len(plan)-len(ordered),"covered_chunks":sum(cnt[k] for k in avail if k in cnt),
                "sent_count":0,"new_vectors":0,"batches":0,"failures":[],"model":EMBEDDING_MODEL}
            start=time.monotonic()
            if live and ordered and cap:
                from concurrent.futures import ThreadPoolExecutor, as_completed
                conc=max(1,min(3,int(concurrency)))
                jobs=[ordered[i:i+size] for i in range(0,min(len(ordered),cap*size),size)]
                # Submit only a bounded wave at a time. An error halts new calls, but completed in-flight vectors persist.
                with ThreadPoolExecutor(max_workers=conc) as pool:
                    for at in range(0,len(jobs),conc):
                        wave=jobs[at:at+conc]
                        pending={pool.submit(self.provider.embed,[t for _,t in b]):(at+i+1,b) for i,b in enumerate(wave)}
                        for fut in as_completed(pending):
                            num,b=pending[fut];state["sent_count"]+=len(b);state["batches"]+=1
                            try:
                                values=fut.result()
                                if len(values)!=len(b):raise ValueError("embedding batch/cardinality mismatch")
                                state["new_vectors"]+=save_vectors(db,zip((k for k,_ in b),values))
                                state["covered_chunks"]+=sum(cnt[k] for k,_ in b)
                                state["model"]=self._model("embedding",EMBEDDING_MODEL)
                            except Exception as e:
                                state["failures"].append({"batch":num,**safe_error(e)})
                            if progress:progress(state)
                        if state["failures"]:break
            state["remaining"]=len(ordered)-state["new_vectors"];state["elapsed_ms"]=millis(start)
        self._vector_loaded=0
        return state

def cli(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=ROOT);p.add_argument("--db",type=Path,default=None)
    sub=p.add_subparsers(dest="command",required=True)
    ix=sub.add_parser("index",help="incremental local index; optional remote descriptor vectors")
    ix.add_argument("--embed",action="store_true",help="send bounded generic subject descriptors to authorized Qwen embedding")
    ix.add_argument("--batch-size",type=int,default=24);ix.add_argument("--max-batches",type=int,default=20)
    ix.add_argument("--progress",action="store_true");ix.add_argument("--concurrency",type=int,default=1)
    rt=sub.add_parser("retrieve");rt.add_argument("-q","--query",required=True)
    rt.add_argument("--context-id",action="append",default=[]);rt.add_argument("--selected-text",default="")
    rt.add_argument("--strategy",choices=list(STRATEGIES),default="structure");rt.add_argument("--limit",type=int,default=8)
    rt.add_argument("--rerank-k",type=int,default=24);rt.add_argument("--models",action="store_true")
    a=p.parse_args(argv)
    try:
        provider=None
        if getattr(a,"embed",False) or getattr(a,"models",False):
            from .stage3_provider import QwenProvider
            provider=QwenProvider()
        e=Retriever(a.root,provider,db_path=a.db)
        if a.command=="index":
            if not a.embed:
                out={"index":e.index_meta,"vectors":e.build_vectors(),"documents_by_kind":dict(Counter(d["kind"] for d in e.docs.values()))}
            else:
                def report(state):
                    print(f'Qwen descriptors {state["cached_before"]+state["new_vectors"]}/{state["target_descriptors"]}; {state["covered_chunks"]}/{state["chunks"]} chunks, batches={state["batches"]}',file=sys.stderr,flush=True)
                out={"index":e.index_meta,"vectors":e.build_vectors(max_batches=a.max_batches,batch_size=a.batch_size,live=True,progress=report if a.progress else None,concurrency=a.concurrency)}
        else:out=e.retrieve(a.query,{"ids":a.context_id,"selected_text":a.selected_text},a.limit,strategy=a.strategy,
                            use_models=a.models,rerank_k=a.rerank_k)
        print(json.dumps(out,ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"error":safe_error(e)},ensure_ascii=False),file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":raise SystemExit(cli())

