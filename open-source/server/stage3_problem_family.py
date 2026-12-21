"""Local alternate-method problem-family matching; keep equation, task and solution evidence separate."""
from __future__ import annotations
import re
from dataclasses import dataclass
from functools import lru_cache
from .stage3_math import TEX,formulas,normalize_formula
from .stage3_index import uniq
from .stage3_retrieval import _chunks_preview

VERSION="v10-family-evidence-1"
ODE_FAMILY="constant-coefficient-nonhomogeneous-ode-standard-forcing"
ODE_TITLE="常系数非齐次线性微分方程（至少二阶、常见右端）"
CUE_ODE_SOLVE=re.compile(r"(?:求|写出|求出|计算|找出|写|确定|应设|应具|应有|求解|则|方程的).{0,28}(?:通解|特解|初值(?:问题|解)|(?:微分)?方程的解)|(?:通解|特解形式|一个特解|特解应).{0,10}(?:为|是|形|____)|求下列.{0,20}(?:通解|特解)|(?:微分)?方程.{0,100}(?:满足|条件).{0,25}(?:的解|求解)|(?:齐次|非齐次)方程的(?:通解|特解)")
CUE_EMBEDDED=re.compile(r"方程|(?:齐次)?特征(?:方程|根)|非齐次|通解|特解|待定系数")
CUE_FIND_EXAMPLE=re.compile(r"积分方程|曲线积分|偏微分|初值|另解")
ASK_STYLE={"trial_form":re.compile(r"(?:特解|解)形式|(?:应|可)设为|应有.{0,3}形式|应具有.{0,3}形式"),
           "general_solution":re.compile(r"通解"),"particular_solution":re.compile(r"特解"),
           "initial_value":re.compile(r"初值|满足.{0,14}条件|条件.{0,12}[yf]"),
          }
SOL_TAG={"operator":re.compile(r"算子法|微分算子|逆算子|\\dfrac\s*\{1\}\s*\{\s*D|\\frac\s*\{1\}\s*\{\s*D"),
 "undetermined":re.compile(r"待定系数|设(?:其|该|一个|非齐次方程的)?特解(?:为|形|应|成)|特解(?:设为|应设|形式应|形如|取为)|考虑特解形式"),
 "variation":re.compile(r"常数变易"),
 "reduce":re.compile(r"降阶|令\s*[zZuUvV]\s*=\s*[yYfF][′']"),
 "characteristic":re.compile(r"特征方程|特征根")}
KNOWN_FUNCTIONS={"sin","cos","exp","ln","log","tan","cot","sec","csc","sinh","cosh","arcsin","arccos","arctan"}
DEPENDENTS={"y","f","u","v","z","w","varphi","phi","psi","eta"}
INDEP={"x","t","s"}
BR_OPEN={"(":")","[":"]","{":"}"}
BR_CLOSE=set(BR_OPEN.values())
PRIMES={"'","''","'''"}
NUMBER=re.compile(r"\d+(?:\.\d+)?\Z")
SYM=re.compile(r"[a-zA-Z]\Z")
ARCHIVE_ROLE_KEYS=("main","methods","inferred_methods","alternatives","related","prerequisites")
TASK_LABELS={"trial_form":"设特解形式","general_solution":"求通解","particular_solution":"求一个特解",
             "initial_value":"求满足初值的解","solution":"求解"}

@dataclass(frozen=True)
class Equation:
    order:int
    dependent:str
    independent:str
    left:tuple
    right:tuple
    forcing:str
    excerpt:str

    @property
    def canonical(self):
        return self.left,self.right

def _strip(x):
    x=list(x)
    while x and x[0] in {"&",",",";",":"}:x=x[1:]
    while x and x[-1] in {"&",",",";",":",".","。","；"}:x=x[:-1]
    return x

def _script_group(x,start):
    if start>=len(x):return (),start
    if x[start] not in BR_OPEN:return (x[start],),start+1
    end=BR_OPEN[x[start]];n=1
    for i in range(start+1,len(x)):
        n+=(x[i]==x[start])-(x[i]==end)
        if not n:return tuple(x[start+1:i]),i+1
    return (),start+1

def _plain_segments(text):
    clean=re.split(r"\s*[（(]\s*[A-D]\s*[)）]\s*|第\s*\d+\s*小题",str(text or ""),maxsplit=1)[0]
    for m in TEX.finditer(clean):
        s=next(v for v in m.groups() if v is not None)
        for v in re.split(r"\\\\|\n",s):
            if "=" in v:yield v.strip()
    rest=TEX.sub("\n",clean)
    for z in re.split(r"[\u3400-\u9fff\uF900-\uFAFF，；。！？，：;\n]|(?:\s+□)|(?:_{2,})",rest):
        s=z.strip()
        if not (4<=len(s)<=430):continue
        if "=" in s and not re.search(r"^(?:C|D|B)\.",s):yield s

def _atom_order(x,j,dep):
    if j>=len(x) or x[j]!=dep:return None
    i=j+1; o=0; var=None
    while i<len(x) and x[i] in PRIMES:
        o+=len(x[i]);i+=1
    if i+3<len(x) and x[i]=="^" and x[i+1]=="(" and NUMBER.fullmatch(x[i+2]) and x[i+3]==")":
        o=int(x[i+2]);i+=4
    if i+2<len(x) and x[i]=="(" and x[i+2]==")" and x[i+1] in INDEP:
        var=x[i+1];i+=3
    return o,i,var

def _terms(x):
    terms=[];s=1;buf=[];level=[]
    for token in x:
        if token in BR_OPEN:level.append(BR_OPEN[token])
        if token in BR_CLOSE:
            if not level or level[-1]!=token:return []
            level.pop()
        if not level and token in ("+","-"):
            if buf:terms.append((s,buf));buf=[];s=1
            if token=="-":s*=-1
        else:buf.append(token)
    if level:return []
    if buf:terms.append((s,buf))
    return terms

def _lhs(x,y,default_axis):
    chunks=_terms(x)
    parsed=[];axis={default_axis} if default_axis else set()
    if not chunks or len(chunks)>8:return None
    for sign,piece in chunks:
        at=[i for i,c in enumerate(piece) if c==y]
        if len(at)!=1:return None
        at=at[0];found=_atom_order(piece,at,y)
        if not found:return None
        order,end,var=found
        if order>8 or end!=len(piece):return None
        if var:axis.add(var)
        co=tuple(piece[:at])
        if any(t in INDEP or t in DEPENDENTS or t in KNOWN_FUNCTIONS or t in {"int","sum","iint","=","^=","'","''","'''"}
               or t.startswith(("begin:","end:","text:")) for t in co):return None
        if not co:co=("1",)
        if len(co)>12 or co[0]=="/":return None
        if co in {("0",),("0.0",)}:continue
        parsed.append((order,sign,co))
    if len(axis)>1 or not parsed:return None
    if len({n for n,*_ in parsed})!=len(parsed):return None
    return tuple(sorted(parsed,reverse=True)),next(iter(axis),None)

def _right(raw,dep,indep):
    x=_strip(raw)
    if any(j in {"int","iint","iiint","partial","to","lim","=", "≤","≥","<", ">"} for j in x):return None
    if any(j in {"ln","log","tan","cot","sec","csc","arcsin","arccos","arctan","sqrt"} for j in x):return None
    if any(j in DEPENDENTS and (j==dep or j not in {indep}) for j in x) or len(x)>88:return None
    if not x or x in [["0"],["0.0"],["+","0"],["-","0"]]:return None
    indep=indep or ("x" if "x" in x else next((a for a in x if a in INDEP),"x"))
    if len({a for a in x if a in INDEP and a!=indep})>0:return None
    for i,k in enumerate(x):
        if k=="/" and i+1<len(x) and indep in _script_group(x,i+1)[0]:return None
        if k==indep and i+1<len(x) and x[i+1]=="^":
            power,_=_script_group(x,i+2)
            if len(power)!=1 or not power[0].isdigit():return None
        if k in {"sin","cos","sinh","cosh"} and i+1<len(x) and x[i+1] in BR_OPEN:
            arg,_=_script_group(x,i+1)
            if arg.count(indep)>1 or any(t in KNOWN_FUNCTIONS or t in {"^","/"} for t in arg):return None
        if k in {"e","exp","sin","cos"} and i+1<len(x):
            if x[i+1]=="^" or k=="exp" and x[i+1]=="(":
                j=i+2 if x[i+1]=="^" else i+1
                inner,_=_script_group(x,j)
                if (inner.count(indep)>1 or "^" in inner or "sin" in inner or "cos" in inner or
                        any(j in inner for j in {"exp","ln","log","sqrt"})):return None
    if any(t in {"d","p","q","Diff"} for t in x):return None
    if not _terms(x):return None
    # Safely preserve OCR notation for exact-equation comparisons (plain ex is not treated as e^x).
    word="mixed"
    if any(k in {"sin","cos","sinh","cosh"} for k in x):word="trigonometric_or_mixed"
    elif "e" in x or "exp" in x:word="exponential_or_polynomial_exponential"
    else:word="polynomial_or_constant"
    return tuple("X" if t==indep else t for t in x),indep,word

@lru_cache(maxsize=6200)
def equations(text):
    results=[]
    for sample in _plain_segments(text):
        f=normalize_formula(sample)
        if "=" not in f or len(f)>155:continue
        eq=f.index("=")
        for y in uniq(k for k in f[:eq] if k in DEPENDENTS):
            part=_lhs(_strip(f[:eq]),y,None)
            if not part:continue
            left,axis=part;n=max(k[0] for k in left)
            if n<2:continue
            right=_right(f[eq+1:],y,axis)
            if not right:continue
            key,axis,forcing=right
            row=Equation(n,y,axis,left,key,forcing,sample.strip())
            if row.canonical not in [v.canonical for v in results]:results.append(row)
            break
    if len(results)>24:results=results[:24]
    return tuple(results)

def _task(s):
    # Initial-value extras are a distinct requested result, even in the same equation family.
    for a in ["trial_form","general_solution","particular_solution","initial_value"]:
        if ASK_STYLE[a].search(s):return a
    return "solution"

def _literal_methods(e,q,solution):
    if not solution:return [],[]
    confirmed=[]
    fam_nodes={}
    for k,n in e.n.items():
        title=n["n"]
        if k.startswith("M") and "算子法" in title and "常系数" in title:fam_nodes["operator"]=k
        if k.startswith("M") and "待定系数法" in title and "非齐次" in title:fam_nodes["undetermined"]=k
        if k.startswith("M") and "常数变易法" in title:
            if ("一阶" in title and (SOL_TAG["reduce"].search(solution) or
                   re.search(r"一阶(?:线性)?(?:微分)?方程",solution))):
                fam_nodes["variation"]=k
            elif k in q.get("methods",[]) and "variation" not in fam_nodes:
                fam_nodes["variation"]=k
        if k.startswith("M") and "特征根法" in title and "常系数" in title:fam_nodes["characteristic"]=k
        if k.startswith("M") and "缺少因变量的高阶方程降阶" in title:fam_nodes["reduce"]=k
    confirmed_labels=[]
    for name,matched in SOL_TAG.items():
        if not matched.search(solution):continue
        confirmed_labels.append(name)
        if name in fam_nodes:confirmed.append(fam_nodes[name])
    return uniq(confirmed),uniq(confirmed_labels)

def _source(e,focus):
    sid=focus.get("source_id")
    if sid not in e.q:return None,{},[]
    src=e.q[sid]; ids=uniq([sid,*src.get("children",[])])
    forms=[];seen=set()
    # Specific little exercises outrank their more verbose common parent in exact-equation links.
    for k in ([*src.get("children",[]),sid] if src.get("children") else ids):
        d=e.q.get(k,{})
        for eq in equations((d.get("tex") or d.get("stem") or "")[:3800]):
            if eq.canonical in seen:continue
            seen.add(eq.canonical);forms.append((k,eq))
    return sid,src,forms


def _scope_terms(e,sid,src,focus):
    core=uniq(src.get("main",[]))
    chosen={k:1.5 for k in core}
    for r,w in (("methods",1.12),("alternatives",1.14),("related",.88),("prerequisites",.28)):
        for k in src.get(r,[]):
            if k in e.n:chosen[k]=max(chosen.get(k,0),w)
    if focus.get("method_id") in e.n:chosen[focus["method_id"]]=max(chosen.get(focus["method_id"],0),1.1)
    # Admit a graph neighbour only when its actual relation cites the source or it is already one of the source's roles.
    bk=set(uniq([sid,src.get("parent_id"),*src.get("children",[])]))
    ed={}
    for k in list(chosen):
        for id in e.adj.get(k,[]):
            edg=e.edge_map[id]
            if edg["type"]!="graph":continue
            u=e._other(edg,k)
            if u in chosen or bk&set(edg["source_ids"]) and u in e.n and not u.startswith("P"):
                if u in e.n:chosen[u]=max(.65,chosen.get(u,0))
                ed[id]=edg
    return core,chosen,ed

def _role_graph(e,sid,anchors,rows):
    from collections import defaultdict
    source_roles={e._other(e.edge_map[id],sid):id for id in e.adj.get(sid,[]) if e.edge_map[id]["type"]=="role"}
    ranks={};path_by={}
    for o in rows:
        q=o.question; scope={}
        for name,rf in (("main",1.3),("methods",1.02),("alternatives",.7),("inferred_methods",.50),("prerequisites",.31),("related",.23)):
            for z in q.get(name,[]):
                if z in anchors:scope[z]=max(scope.get(z,0),rf*anchors[z])
        if not scope:continue
        ranks[o.id]=sum(scope.values())+.6*max(scope.values())
        around={e._other(e.edge_map[id],o.id):id for id in e.adj.get(o.id,[]) if e.edge_map[id]["type"]=="role"}
        best=sorted(scope,key=lambda k:(-scope[k],k))
        witness=None
        for t in best:
            if t in source_roles and t in around:
                witness=e._path([sid,t,o.id],[source_roles[t],around[t]],.94,[],True)
                break
            if t not in around:continue
            related=[(e._other(e.edge_map[j],t),j) for j in e.adj.get(t,[]) if e.edge_map[j]["type"]=="graph"
                       and e._other(e.edge_map[j],t) in source_roles]
            if related:
                u,j=sorted(related,key=lambda a:(-anchors.get(a[0],0),a[1]))[0]
                witness=e._path([sid,u,t,o.id],[source_roles[u],j,around[t]],.87,[],True)
                break
        if witness:path_by[o.id]=witness
    return ranks,path_by

def _local_bm25(e,rows,topic_text,anchors):
    from collections import Counter,defaultdict
    from math import log
    from .stage3_math import tokens
    eligible={r.id for r in rows}
    names=[e.n[k]["n"] for k in sorted(anchors,key=lambda z:-anchors[z])[:8]]
    wanted=Counter(tokens(topic_text[:1380]+" "+" ".join(names)))
    score=defaultdict(float)
    for term,fq in wanted.items():
        coeff=e.idf.get(term,0)*min(1.38,1+.22*log(max(1,fq)))
        if coeff<=0:continue
        for id in e.post.get(term,[]):
            d=e.docs[id]
            if d["kind"]!="stem" or d["owner_id"] not in eligible:continue
            count,meta,alias=e.dte[id]
            w=count.get(term,0)+2.05*meta.get(term,0)+alias.get(term,0)
            if w:
                div=1.45*(.27+.73*e.postlength[id]/e.avg)
                score[d["owner_id"]]+=coeff*w*2.45/(w+div)
    return dict(score)

def _vector_candidates(e,sid,src,rows,anchors):
    """Compare existing Qwen topic vectors only. Never call the provider from a count request."""
    eligible={r.id for r in rows}
    state={"mode":"not_available","network_calls":0,"model":"qwen3-embedding:8b","covered_questions":0}
    if not getattr(e,"path",None):return {},state
    try:
        import numpy as np
        e._load_dense()
        v=e._vectors
        if not v:return {},state
        source_docs=uniq([sid,*src.get("children",[])[:8],*sorted(anchors,key=lambda k:-anchors[k])[:4]])
        feats=[]
        for k in source_docs:
            # The source's stem/indexed definition is safer than using its solved answer.
            ids=[i for i in e.q_sources.get(k,[]) if e.docs[i]["kind"] in {"stem","definition","conclusion"}]
            if ids:feats.append(e.docs[ids[0]]["descriptor_hash"])
        refs=uniq(d for d in feats if d in v)
        if not refs:return {},state
        unit=np.mean(np.stack([np.frombuffer(v[d][1],dtype="<f4") for d in refs]),axis=0)
        m=float(np.linalg.norm(unit))
        if m<=0:return {},state
        unit/=m
        if e._vector_matrix is not None and e._vector_matrix.shape[1]==len(unit):
            sims=dict(zip(e._vector_keys,(e._vector_matrix@unit).tolist()))
        else:sims={k:float(np.dot(np.frombuffer(b,dtype="<f4"),unit)) for k,(n,b) in v.items() if n==len(unit)}
        score={}
        for desc,val in sims.items():
            for id in e.by_descriptor[desc]:
                q=e.docs[id]
                if q["kind"]=="stem" and q["owner_id"] in eligible:
                    score[q["owner_id"]]=max(score.get(q["owner_id"],-1.0),float(val))
        state.update(mode="cached_source_descriptor_cosine",covered_questions=len(score),source_vector_count=len(refs))
        return score,state
    except (OSError,ValueError,ImportError,AttributeError,IndexError):
        return {},state

def _rank_rows(rank,n=24):
    return [{"id":k,"score":round(float(v),6)} for k,v in sorted(rank.items(),key=lambda a:(-a[1],a[0]))[:n]]

def _ranking(lex,sem,graph):
    from collections import defaultdict
    fused=defaultdict(float)
    for d,w,depth in ((lex,.62,15),(sem,.36,13),(graph,.58,16)):
        for i,(k,v) in enumerate(sorted(d.items(),key=lambda a:(-a[1],a[0]))[:150]):
            fused[k]+=w/(1+i/depth)
    return fused

def _measure(e,r,card,graph_path,*,use_stem=False):
    from .stage3_exam_frequency import _card
    q=r.question
    row=_card(r,set(),True if use_stem else False)
    if not use_stem:row["stem_excerpt"]=_chunks_preview(q.get("stem") or "",530)
    raw_sol=q.get("solution_excerpt") if q.get("solution_source")=="exam" else ""
    raw_sol=raw_sol or ""
    mids,methods=_literal_methods(e,q,raw_sol)
    row.update(card)
    row.update(actual_method_ids=mids,actual_method_labels=methods,
         actual_method_titles=[e.n[k]["n"] for k in mids if k in e.n],
         method_scope=(
             "仅设置试探式；这里不说已求完特解" if card.get("task")=="trial_form" else
             "来自原卷解析措辞和实际步骤；不是从主考点或候选直接推定"),
         graph_path=graph_path)
    if raw_sol and "undetermined" in methods:
        # Preserve an actual method sentence when possible; keep the nearest sentence around the named method.
        s=next((x for x in re.split(r"[。；\n]",raw_sol) if re.search(r"用待定系数|用常数变易|设特解|特解形",x)),None)
        row["method_excerpt"]=_chunks_preview(s or raw_sol,350)
    return row

def _pick_examples(data,fused,count=4):
    matches=dict((r["id"],r) for r in data);out=[];used_papers=set();seen_case=set()
    # Exact equations are mandatory; choose verified peers across different assessments and noticeable alternative solution strategies.
    for pred in (
      lambda r:r["match_level"]=="same_equation",
      lambda r:r["match_level"]=="direct_family" and "undetermined" in r["actual_method_labels"] and r["task"]!="trial_form",
      lambda r:r["match_level"]=="direct_family" and r["task"] not in {o["task"] for o in out},
      lambda r:r["match_level"]=="direct_family",
      lambda r:r["match_level"]=="embedded_family",
      lambda r:r["match_level"]=="same_formula" and r["id"] not in {x["id"] for x in out}):
        if len(out)>=count:break
        pool=[r for r in matches.values() if pred(r) and r["group_id"] not in seen_case
              and r["paper_id"] not in used_papers and r["href"]]
        if not pool:continue
        a=max(pool,key=lambda r:(fused.get(r["id"],0),r["year"],r["id"]))
        out.append(a);used_papers.add(a["paper_id"]);seen_case.add(a["group_id"])
    return out

def count_problem_family(e,focus,filters=None):
    """Use mathematical structure for confirmation; graph/BM25/real cached vectors for evidence candidates.

    Search ranks are not a sample. Every available question in the requested scope is scanned for confirmation.
    """
    from .stage3_exam_frequency import _all,_select,_denom,_counts,COLLECTIONS
    rows,papers,fl=_select(_all(e),filters)
    sid,src,src_forms=_source(e,focus)
    blank={"version":VERSION,"source_id":sid,"filters":fl,"denominator":_denom(rows,papers),
         "direct":_counts([]),"same_equation":_counts([]),"embedded":_counts([]),
         "by_collection":[],"matches":[],"representatives":[],"representative_ids":[],"nearby_ids":[]}
    if not sid:return {**blank,"status":"source_needed","label":"原题方程或题型尚未明确","family_title":"原题题型"}
    core,anchors,links=_scope_terms(e,sid,src,focus)
    graph,witness=_role_graph(e,sid,anchors,rows)
    bm25=_local_bm25(e,rows,src.get("tex") or src.get("stem",""),anchors)
    dense,dstate=_vector_candidates(e,sid,src,rows,anchors)
    fused=_ranking(bm25,dense,graph)
    trace={"verified_scan_questions":len(rows),"source_core_ids":core,
        "graph_topic_ids":list(anchors),"graph_relation_ids":list(links),
        "bm25":_rank_rows(bm25),"graph":_rank_rows(graph),"dense":_rank_rows(dense),
        "fused":_rank_rows(fused),"dense_backend":dstate,"candidates_are_not_counts":True}
    exact_rows=[];direct_rows=[];embedded_rows=[];drows=[]
    if not src_forms:
        return {**blank,"status":"only_nearby_candidates","label":"同源题邻近知识与方法","family_title":"原题题型",
                "nearby_ids":[x["id"] for x in _rank_rows(fused,12)],"trace":trace,
                "note":"根据原题与题目角色返回候选；没有足够的结构证据确认一个可计数的同题型，不等于没考。"}
    shape_map={form.canonical:(k,form) for k,form in src_forms}
    for o in rows:
        q=o.question
        if o.id==sid:continue
        stem=q.get("stem",""); proof=q.get("solution_excerpt") or ""
        q_terms={t for r in ARCHIVE_ROLE_KEYS for t in q.get(r,[])}
        direct_forms=equations(stem) if CUE_ODE_SOLVE.search(stem) else ()
        if direct_forms:
            same=uniq(shape_map[x.canonical][0] for x in direct_forms if x.canonical in shape_map)
            eq=next((x for x in direct_forms if x.canonical in shape_map),direct_forms[0])
            direct_rows.append(o)
            if same:exact_rows.append(o)
            card={"match_level":"same_equation" if same else "direct_family",
                  "roles":["same_equation","direct_problem_type"] if same else ["direct_problem_type"],
                  "task":_task(stem),"task_label":TASK_LABELS[_task(stem)],"order":eq.order,"equation_excerpt":eq.excerpt,
                  "same_equation_book_ids":same,"shape_basis":"卷面直接给出同类线性常系数非齐次方程，且要求求解或设置特解。"}
            drows.append(_measure(e,o,card,witness.get(o.id),use_stem=True))
            continue
        # Verified written solution, not broad similarity or a new derivation from a clue.
        if (q.get("solution_source")=="exam" and proof and CUE_EMBEDDED.search(proof)
                and any(e.n.get(t,{}).get("c")==10 for t in q_terms)):
            inside=equations(proof)
            if inside:
                eq=inside[0];embedded_rows.append(o)
                card={"match_level":"embedded_family","roles":["derived_in_original_worked_solution"],
                      "task":_task(stem),"task_label":"综合题中推出"+ODE_TITLE,"order":eq.order,"equation_excerpt":eq.excerpt,
                      "same_equation_book_ids":[],"shape_basis":"题干未直接给该型方程；原卷解析推导后明确出现，不计入直接题型。"}
                drows.append(_measure(e,o,card,witness.get(o.id),use_stem=True))
    drows.sort(key=lambda r:({"same_equation":0,"direct_family":1,"embedded_family":2}[r["match_level"]],-fused.get(r["id"],0),r["id"]))
    examples=_pick_examples(drows,fused)
    nearby=[x["id"] for x in _rank_rows(fused,35) if x["id"] not in {r["id"] for r in drows}][:12]
    buckets=[]
    for k,label in COLLECTIONS.items():
        if "collections" in fl and k not in fl["collections"]:continue
        buckets.append({"id":k,"label":label,"denominator":_denom([r for r in rows if r.collection==k],[r for r in papers if r.collection==k]),
           "direct":_counts(r for r in direct_rows if r.collection==k),
           "same_equation":_counts(r for r in exact_rows if r.collection==k),
           "embedded":_counts(r for r in embedded_rows if r.collection==k)})
    paths=[r["graph_path"] for r in examples if r["graph_path"]]
    return {**blank,"status":"verified" if rows else "empty_scope","family":ODE_FAMILY,"label":ODE_TITLE,
         "title":ODE_TITLE,"family_title":ODE_TITLE,"source_task":_task(src.get("stem","")),
         "direct":_counts(direct_rows),"same_equation":_counts(exact_rows),"embedded":_counts(embedded_rows),
         "verified_source_equations":len(shape_map),"by_collection":buckets,
         "direct_ids":[r.id for r in direct_rows],"same_equation_ids":[r.id for r in exact_rows],
         "embedded_ids":[r.id for r in embedded_rows],"nearby_ids":nearby,
         "matches":drows,"representatives":examples,"representative_ids":[r["id"] for r in examples],
         "graph_paths":paths,"trace":trace,
         "counts_explanation":"同一方程属直接题型的子集，题目要求可能不同；综合题和近似候选不混计。模型不生成、估测或补全统计。"}

