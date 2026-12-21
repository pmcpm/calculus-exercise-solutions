"""C2: independent concept coverage and condition-compatible retrieval (v1 A/B/C untouched)."""
from __future__ import annotations
import math
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from .stage3_math import TEX, formulas, tokens
from .stage3_index import uniq
from .stage3_retrieval import norm,unpad,millis,ROLE_TITLES

VERSION="c2-facet-condition-20261219.2"
SEPARATORS=re.compile(r"分别|各自|以及|或者|与|和|跟|相比|相较|、|，|[;；。！？?\n]|对比|比较|区别|能否区分|联系和区别|互化")
RELATION=re.compile(r"比较|区别|联系|分别|各自|不同|一样|相同|转[化换]|互化|换成|化成|化为|对照|联系|同.*异|与.+的关系")
INVALID_BIGRAM={"第一","第二","中值","性质","定理","定义","高等","数学","证明","二型","一型","反例","练习"}
GENERIC_ASK=re.compile(r"是什么意思|有哪些条件|各自适用什么|分别怎么|有什么区别|有什么联系|怎么|方法|比一比|请比较|我想找")
DIRECT_METHOD=re.compile(r"法([一二三四五六七八九十\d]+)|第([一二三四五六七八九十\d]+)种(?:解法|方法)|另解")
INT_OPS={"int","iint","iiint","oint","oiint"}
INTEGRAL_TEXT=re.compile(r"反常积分|瑕积分|定积分|积[分区]域|积分区间|左右两段|发散|收敛|广义积分")
FINITE_DESC=re.compile(r"有限(?:区间|积分区间|端点|积分限)|瑕(?:点|积分)|区间内(?:无界|奇点|断点)|内部(?:间断|奇点|无界)|端点无界")
UNBOUNDED_DESC=re.compile(r"无穷(?:限|区间|上限|下限)|无界区间|无限区间|正无穷|负无穷|无穷远")
MODE_CMP=re.compile(r"(?:区别|比较|对比|差异|是否一样|分别|另一种)")
POLARITY_DESC={"left":re.compile(r"左(?:极限|侧极限|侧导数|导数)"),"right":re.compile(r"右(?:极限|侧极限|侧导数|导数)")}

@dataclass
class Facet:
    key: str
    query: str
    anchor: str|None
    label: str
    kind: str
    weight: float
    position: int=0
    docs: list[str]=field(default_factory=list)
    weights: dict[str,float]=field(default_factory=dict)
    reason: str=""

def _facet_normal(text):
    # Common terminology variants only; no substitution in the displayed source or formulas.
    x=norm(text)
    x=re.sub(r"(?:交换|调换|改变|更换)(?:积分)?(?:次序|顺序)|积分换序|换序","换序",x)
    # "二重积分换序" must keep the integration term; only remove the repeated integral word in 換序.
    x=x.replace("二重换序","二重积分换序").replace("三重换序","三重积分换序")
    x=re.sub(r"求(?:一阶)?导数|求导", "导数",x)
    x=x.replace("课本","").replace("教材里的","").replace("的","")
    return unpad(x)

def _name_variants(n):
    out=[]
    for name in [n["n"],*n.get("a",[])]:
        for part in [name,*re.split(r"[与及、]",name)[:1]]:
            if len(part)>1:
                k=_facet_normal(part)
                if len(k)>=2:out.append(k)
                if len(k)>4 and k.endswith(("法","换元")):
                    trim=k[:-2] if k.endswith("换元") else k[:-1]
                    if len(trim)>=3:out.append(trim)
    return uniq(out)

def _anchors(e,user,known,lookup,intent):
    """Find nonnested, explicit concepts; local clause resolution is independent from the full-query ranking."""
    text=TEX.sub("　",norm(lookup))
    clean=_facet_normal(text)
    synthetics=set(_facet_normal(x) for x in e._synonyms(text))
    spans=[]
    name_cache=getattr(e,"_facet_names_v2",None)
    if name_cache is None:
        name_cache={k:_name_variants(n) for k,n in e.n.items()}
        e._facet_names_v2=name_cache
    for k,names in name_cache.items():
        for n in names:
            if len(n)<2 or n in INVALID_BIGRAM:continue
            m=clean.find(n)
            if m>=0:
                bonus=1 if len(n)==2 else 0
                if n not in e.names[k] and n in _facet_normal(e.n[k]["n"]):bonus+=.22
                spans.append((k,m,m+len(n),len(n)+bonus))
            elif n in synthetics:
                # Mathematical synonym anchors are from the controlled vocabulary, not arbitrary substrings.
                spans.append((k,clean.find(n[:1]) if n[:1] in clean else len(clean)+len(n),len(clean)+len(n)+1,4))
    slots=[];covered=set()
    for k,a,b,w in sorted(spans,key=lambda x:(-x[3],x[1],x[0])):
        if k in covered:continue
        if any(a>=i and b<=j and i<len(clean) and a<len(clean) for _,i,j,_ in slots):continue
        if any(max(a,i)<min(b,j) and i<len(clean) and a<len(clean) and max(b,j)-min(a,i)<max(b-a,j-i)+2 for _,i,j,_ in slots):continue
        covered.add(k);slots.append((k,a,b,w))
    specials=RELATION.search(text) or intent.get("compare") or len(known)>1
    # Estimate clause-local concept from partial variants even if written grammar breaks a book alias.
    if specials:
        for clause in SEPARATORS.split(text):
            c=_facet_normal(clause)
            if len(c)<4 or c.isascii():continue
            locus=clean.find(c);locus=max(locus,0)
            named=[z for z,a,b,_ in slots if locus<=a<locus+len(c)]
            if named:continue
            scored=e.term_match(clause)
            if not scored:continue
            k,v=scored[0]; second=scored[1][1] if len(scored)>1 else 0
            full=any(n in c and len(n)>=3 for n in e.names[k])
            if k not in covered and (full or (v>=6.5 and v>=second+.36)):
                slots.append((k,locus,locus+len(c),max(3,round(v)-2)));covered.add(k)
    facets=[]
    for i,k in enumerate(known[:4]):
        if k in e.q:
            facets.append(Facet("source:"+k,e.sources[k]["title"],k,e.sources[k]["title"],"source",1.0,i,
                                reason="用户明确指定的题号或上下文"))
        elif k in e.n:
            facets.append(Facet("concept:"+k,e.n[k]["n"],k,e.n[k]["n"],"concept",1.0,i,
                                reason="用户明确指定的知识点或补充结论"))
    # Deeply nested alias matches in a compound phrase are already suppressed.
    # Questions about one exercise use its actual solution first, plus at most two distinct topical facets.
    (low,cap)=(4,3) if known and any(k in e.q for k in known) else (3,4)
    for k,a,b,w in sorted(slots,key=lambda x:(x[1],-x[3])):
        if k in known or w<low:continue
        title=e.n[k]["n"]
        if not specials and facets:continue
        facets.append(Facet("concept:"+k,title,k,title,"concept",.86 if w>=4 else .65,a,
                            reason="独立命中的词条名称或受控别名"))
        if len(facets)>=cap:break
    if len(facets)==0:
        facets.append(Facet("query",lookup,None,lookup[:80],"query",.72,
                            reason="无可可靠拆分的命名概念；保留完整问题"))
    return facets

def _script(x,j):
    if j>=len(x):return (),j
    if x[j]!="(":return (x[j],),j+1
    depth=1
    for k in range(j+1,len(x)):
        depth+=(x[k]=="(")-(x[k]==")")
        if not depth:return tuple(x[j+1:k]),k+1
    return (),j+1

def _bounds(fx):
    found=[]
    for f in fx:
        f=tuple(f)
        for i,k in enumerate(f):
            if k not in INT_OPS:continue
            j=i+1;lo=hi=None
            while j<len(f) and f[j] in {"_","^"}:
                marker=f[j]; val,j=_script(f,j+1)
                if marker=="_":lo=val
                else:hi=val
            if lo and hi and all(t not in {",","text:","=",">","<","ge","le"} for t in [*lo,*hi]):
                sig=("infinite" if "inf" in lo or "inf" in hi else "finite")
                found.append((k,lo,hi,sig))
    return uniq(found)

def _condition_plan(lookup,qf):
    bounds=_bounds(qf);kinds={x[3] for x in bounds}; ops={x[0] for x in bounds}
    is_comparison=bool(MODE_CMP.search(lookup))
    inf_terms=bool(UNBOUNDED_DESC.search(lookup))
    finite_terms=bool(FINITE_DESC.search(lookup))
    # If user asks to contrast the two integration categories, do not suppress either part.
    active=None
    if bounds and len(kinds)==1 and not (is_comparison and inf_terms and finite_terms):
        active=next(iter(kinds))
    elif not bounds and INTEGRAL_TEXT.search(lookup) and (inf_terms!=finite_terms):
        active="infinite" if inf_terms else "finite"
    side={k for k,x in POLARITY_DESC.items() if x.search(lookup)}
    singular=bool(re.search(r"瑕|断点|奇点|无界|反常|发散|收敛|分开",lookup))
    return {"bound_kind":active,"operators":sorted(ops),"bounds":bounds,"side":next(iter(side)) if len(side)==1 else None,
            "split_point":singular and active=="finite","contrasts_domains":is_comparison and (inf_terms and finite_terms or len(kinds)>1)}

def _condition_conflict(d,condition,known):
    own=d["owner_id"];typ=d["kind"];title=d["title"];kind=condition["bound_kind"]
    if own in known or d["source_id"] in known:return None
    explicit_specs=_bounds(d["formula_tokens"]) if kind else []
    # Definitions may legitimately give both cases. Only exclusive topic labels or mismatched examples are filtered.
    premise=title+" "+(d["text"][:160] if typ=="relation" else "")
    inf_title=bool(UNBOUNDED_DESC.search(premise));finite_title=bool(FINITE_DESC.search(premise))
    if kind and not condition["contrasts_domains"]:
        if kind=="finite" and inf_title and not finite_title:return "不同定义域：只讨论无穷积分限"
        if kind=="infinite" and finite_title and not inf_title:return "不同定义域：只讨论有限区间瑕点"
        if typ in {"stem","solution","answer","alternative","method"} and explicit_specs:
            if not any(x[3]==kind and (not condition["operators"] or x[0] in condition["operators"]) for x in explicit_specs):
                return "不同积分条件：积分类型或有限/无穷界不匹配"
    side=condition["side"]
    if side and (("right" if side=="left" else "left") in POLARITY_DESC):
        other="right" if side=="left" else "left"
        if POLARITY_DESC[other].search(title) and not POLARITY_DESC[side].search(title):
            return "仅针对相反的单侧条件"
    return None

def _question_order(d,intent,lookup):
    kind=d["kind"]
    method=DIRECT_METHOD.search(lookup)
    if intent.get("guided"):return {"stem":1.4,"definition":.92,"notice":.79,"relation":.71}.get(kind,.54)
    if method:
        label=next((x for x in method.groups() if x),None)
        if (kind=="alternative" or kind=="method") and (not label or label in d["details"]):return 1.64
    if intent.get("citations"):return {"stem":1.36,"relation":1.18,"solution":1.06,"alternative":1,"notice":.75}.get(kind,.61)
    if intent.get("answer") and not intent.get("why"):return {"answer":1.5,"solution":1.42,"method":1.21,"alternative":1.15,"stem":.96}.get(kind,.7)
    return {"solution":1.48,"method":1.23,"alternative":1.13,"stem":1.08,"notice":.79,"answer":.63,"editor_note":.58}.get(kind,.69)

def _facet_rank(e,facet,lookup,intent,condition,known,qformula,cap=18):
    key=facet.anchor; rejected={}
    if facet.kind=="source":
        # A named subquestion comes before its parent; shared solutions map to the actual holder.
        q=e.q.get(key,{})
        link=q.get("solution_ref")
        direct=uniq([*e.q_sources.get(key,[]),
             *([x for x in e.q_sources.get(link,[]) if e.docs[x]["kind"] in {"solution","method","alternative"}] if link and link!=key else [])])
        for ref in q.get("textbook_refs",[]):
            direct.extend(k for k in e.q_sources.get(ref["id"],[]) if e.docs[k]["kind"] in {"solution","definition","stem","conclusion"})
        candidates=uniq(direct)
        exact={k:1.05 if e.docs[k]["owner_id"]==key else .97 if e.docs[k]["owner_id"]==link else .90 for k in candidates}
        scores={k:exact[k]*_question_order(e.docs[k],intent,lookup) for k in candidates}
    elif key and key in e.n:
        other=" ".join(e.n[key].get("a",[])[:3])
        words=e.n[key]["n"]+" "+other
        rank,local,_,_=e._lex(words,[key],[(key,10.0)],intent,maxpool=45)
        own=e.q_sources.get(key,[])
        candidates=uniq([*own,*rank])
        scores={}
        for i,k in enumerate(candidates):
            d=e.docs[k]
            exact=1.34 if d["owner_id"]==key and d["kind"] in {"definition","conclusion","notice"} else 1.08 if d["owner_id"]==key else .67
            graph_support=key in d["terms"] or key in d["node_ids"]
            scores[k]=exact+.18/(1+i/9)+(.12 if graph_support else -.27)+min(.12,local.get(k,0)/1450)
    else:return rejected
    for k in list(scores):
        if not e._allowed(e.docs[k],intent):scores.pop(k);continue
        conflict=_condition_conflict(e.docs[k],condition,set(known))
        if conflict:
            rejected[k]=conflict;scores.pop(k)
    facet.docs=sorted(scores,key=lambda k:(-scores[k],k))[:cap];facet.weights=scores
    return rejected

def _paths_for_facets(e,facets,known,weights,intent):
    """Find the actual shared route, keeping direction and edge identity. No link if no route."""
    anchors=uniq(f.anchor for f in facets if f.anchor and e.valid(f.anchor))
    if len(anchors)<2 or not intent.get("compare"):return []
    seed={k:(1 if k in known else .88) for k in anchors}
    witness,_=e._witness(anchors,[],[],intent,3)
    actual=[]
    for i,k in enumerate(anchors):
        for z in anchors[i+1:]:
            p=witness.get((k,z))
            if not p:continue
            nn,ee,score=p
            relation_chunks=uniq(j for edge in ee if e.edge_map[edge]["type"]=="graph" for j in e.q_sources.get(edge,[]))
            # Require a corpus-backed graph path and relationship evidence; skip a pair connected only by generic question tags.
            if not relation_chunks or len(ee)>3:continue
            evidence=sorted(relation_chunks,key=lambda j:(-weights.get(j,0),j))
            actual.append((nn,ee,score,evidence))
    return sorted(actual,key=lambda p:(len(p[1]),-p[2],p[0]))

def _row(e,k,score):
    d=e.docs[k]
    return {"id":k,"source_id":d["source_id"],"owner_id":d["owner_id"],"kind":d["kind"],"aliases":d["aliases"],"score":round(float(score),7)}

def _coverage_order(e,pool,score,facets,intent,lookup,bridges,limit):
    pool=list(dict.fromkeys(pool)); out=[]; owner_n=Counter(); topic_n=Counter()
    bindings={}
    def add(id):
        if id not in pool:return False
        d=e.docs[id];pool.remove(id);out.append(id);owner_n[d["owner_id"]]+=1
        topic_n[d["kind"]]+=1
        return True
    def priority(id):
        doc=e.docs[id]
        return score[id]-.19*max(0,owner_n[doc["owner_id"]]-(1 if doc["owner_id"] in {x.anchor for x in facets} else 0))-.045*topic_n[doc["kind"]]
    # Every independent named facet gets its own anchored evidence before spending budget on ancillary examples.
    for f in facets:
        if not f.anchor or len(out)>=limit:continue
        valid=[k for k in f.docs if k in pool and (e.docs[k]["owner_id"]==f.anchor or
             (f.kind=="source" and e.q.get(f.anchor,{}).get("solution_ref")==e.docs[k]["owner_id"]))]
        if f.kind=="source" and intent.get("guided"):
            v=[k for k in valid if e.docs[k]["kind"]=="stem"]
            if v:valid=v
        if f.kind=="source" and not intent.get("guided") and (not intent.get("citations") or DIRECT_METHOD.search(lookup)):
            preferred=[k for k in valid if e.docs[k]["kind"] in {"solution","method","alternative"}]
            if DIRECT_METHOD.search(lookup):
                mark=DIRECT_METHOD.search(lookup)
                num=next((g for g in mark.groups() if g),None)
                requested=[k for k in preferred if e.docs[k]["kind"] in {"alternative","method"} and (not num or num in e.docs[k]["details"])]
                if requested:preferred=requested
            if preferred and (intent.get("proof") or intent.get("method") or intent.get("why")):valid=preferred
        if valid:
            pick=max(valid,key=lambda k:(f.weights.get(k,0)*.78+priority(k)*.32,k))
            if add(pick):bindings.setdefault(f.key,[]).append(pick)
        elif any(e.docs[k]["owner_id"]==f.anchor for k in out):
            bindings.setdefault(f.key,[]).extend(k for k in out if e.docs[k]["owner_id"]==f.anchor)
    if len(out)<limit:
        # Reserve one slot for the strongest actual connection, if a relation was asked for.
        for nn,ee,quality,ev in bridges:
            group=[k for k in ev if k in pool]
            if group and len(out)<limit:
                if add(max(group,key=priority)):break
    while pool and len(out)<limit:
        add(max(pool,key=lambda k:(priority(k),score[k],k)))
    for f in facets:
        extra=[k for k in out if k in f.docs and (e.docs[k]["owner_id"]==f.anchor or
          (f.kind=="source" and e.q.get(f.anchor,{}).get("solution_ref")==e.docs[k]["owner_id"]))]
        bindings[f.key]=uniq([*bindings.get(f.key,[]),*extra])
    return out,bindings


def retrieve_c2(e,query,context=None,limit=8,*,use_models=True,rerank_k=24):
    start=time.monotonic()
    user=norm(query).strip()[:1500]; ctx=dict(context or {})
    selected=norm(ctx.get("selected_text") or ctx.get("text")).strip()[:750]
    explicit,unknown,clause=e.exact_ids(user)
    cids=ctx.get("ids",[])
    cids=[k for k in cids if isinstance(k,str) and e.valid(k)][:7] if isinstance(cids,(tuple,list)) else []
    known=uniq([*explicit,*cids])
    expected_explicit=any(k in e.q or k.startswith("supp-") for k in explicit)
    if unknown and not expected_explicit or (not user and not known and not selected):
        # Same abstention policy as v1, with no LLM call or spurious address fallback.
        previous=e.retrieve(query,context,limit,strategy="structure",use_models=False,rerank_k=rerank_k)
        previous.update(strategy="structure2",strategy_version=VERSION)
        previous["trace"].update(strategy="structure2",strategy_version=VERSION,facets=[],condition_conflicts=[])
        return previous
    lookup=(clause+" "+selected).strip() or user
    intent=e._intent(lookup)
    if ctx.get("mode") in {"hint","guided"}:intent["guided"]=True
    intent["compare"]=bool(intent["compare"] or RELATION.search(lookup) or len(known)>1)
    limit=max(1,min(int(limit),16));rerank_k=max(limit,min(int(rerank_k),48))
    topic=e.term_match(lookup)
    lexical,bscores,fm,qf=e._lex(lookup,known,topic,intent)
    features=e._features(qf)
    if {"极限","复合"}<=features:
        auto=[(k,7.9) for k,names in e.names.items() if any("复合" in n and "极限" in n for n in names)]
        topic=sorted(dict([*auto,*topic]).items(),key=lambda x:(-x[1],x[0]))[:10]
        lexical,bscores,fm,qf=e._lex(lookup,known,topic,intent)
    condition=_condition_plan(lookup,qf)
    facets=_anchors(e,user,known,lookup,intent)
    # Example classes that the user named by condition rather than textbook term.
    condition_terms=[]
    if condition["contrasts_domains"] and INTEGRAL_TEXT.search(lookup):
        condition_terms=["无穷限反常积分","瑕积分"]
    elif condition["split_point"] or condition["bound_kind"]=="infinite" and INTEGRAL_TEXT.search(lookup):
        condition_terms=["瑕积分" if condition["bound_kind"]=="finite" else "无穷限反常积分"]
    for term in condition_terms:
        condition_nodes=[k for k,n in e.n.items() if n["n"]==term]
        if condition_nodes and not any(f.anchor==condition_nodes[0] for f in facets):
            k=condition_nodes[0]
            facets=[f for f in facets if f.kind!="query"]
            if len(facets)<4:
                facets.append(Facet("condition:"+k,term,k,term,"condition",.88,
                                    reason="仅按输入的积分界类型检索相应课内概念，未判断收敛"))
    if not known and not any(f.anchor for f in facets) and not topic and not qf:
        words=set(tokens(lookup))
        if not words or (lexical and max(bscores[k] for k in lexical)<27 and not intent["definition"]):
            lexical=[];bscores={}
    rr_text=lookup[:1690]+(("\n书内题目位置："+'、'.join(e.sources[k]["title"] for k in known[:2])) if known else "")
    dense,dscores,dmeta=e._dense(rr_text,bscores,intent,use_models)
    weights=defaultdict(float)
    for ids,factor,offset in ((lexical,.82,22),(dense,.31,15)):
        for i,k in enumerate(ids):weights[k]+=factor/(1+i/offset)
    for k in lexical:
        d=e.docs[k]; own=d["owner_id"]
        if own in known:weights[k]+=.51
        if any(own==e.q.get(a,{}).get("solution_ref") and own!=a for a in known) and d["kind"] in {"solution","method","alternative"}:weights[k]+=.23
        if fm.get(k,{}).get("kind")=="exact" and fm[k].get("max_tokens",0)>=6:weights[k]+=.20
        if d["kind"] in {"definition","conclusion"} and any(own==t and w>=5 for t,w in topic[:5]):weights[k]+=.15
        if intent["citations"] and any(any(r["id"]==own for r in e.q.get(a,{}).get("textbook_refs",[])) for a in known):weights[k]+=.32
    base_weights=dict(weights)
    fused=sorted(base_weights,key=lambda k:(-base_weights[k],k))
    rescored=defaultdict(float); contradicted={}
    for f in facets:
        contradicted.update(_facet_rank(e,f,lookup,intent,condition,known,qf))
        for i,k in enumerate(f.docs):
            # Local facets reinforce one another only softly; a full-query candidate is still allowed.
            w=.32*f.weight/(1+i/8)
            if e.docs[k]["owner_id"]==f.anchor:w+=.17*f.weight
            rescored[k]=max(rescored[k],w)
    for k,b in rescored.items():weights[k]+=b
    graph_roots=uniq([*known,*[f.anchor for f in facets if f.anchor and e.valid(f.anchor)]])
    graph_terms=sorted(dict([*topic,*[(f.anchor,8.4) for f in facets if f.anchor in e.n]]).items(),key=lambda a:(-a[1],a[0]))[:10]
    gs,diff,witness,seeds,connective=e._graph_candidates(graph_roots,graph_terms,fused,bscores,intent,"structure")
    for k,x in gs.items():weights[k]+=.17*min(x/1.25,1.25)+(.10 if k not in weights else 0)
    for k,x in diff.items():weights[k]+=.14*math.sqrt(x/max(diff.values()))
    for k,v in connective.items():weights[k]+=.16 if v else 0
    bridges=_paths_for_facets(e,facets,known,weights,intent)
    for a,b,v,ids in bridges[:4]:
        for k in ids[:2]:
            d=e.docs[k]
            if not _condition_conflict(d,condition,set(known)):weights[k]+=.24+.11*v
    all_sorted=sorted(weights,key=lambda k:(-weights[k],k))
    candidates=[]
    for k in all_sorted:
        d=e.docs[k]
        if not e._allowed(d,intent):continue
        conflict=_condition_conflict(d,condition,set(known))
        if conflict:contradicted[k]=conflict;continue
        candidates.append(k)
    anchors={k for f in facets for k in f.docs[:2]}
    possible=uniq([*candidates[:max(50,2*rerank_k)],*[k for k in candidates[50:] if k in anchors]])
    # If an independently requested facet is low in the shared scores it still qualifies for the common 24-item budget.
    early=set(possible)
    possible.extend(k for k in candidates[:max(60,2*rerank_k)] if k in anchors and k not in early)
    r_input,_=_coverage_order(e,possible,weights,facets,intent,lookup,bridges,rerank_k)
    rs,rmeta=e._rerank(rr_text,r_input,use_models)
    rrank={k:i for i,k in enumerate(rs)}
    final_weights={k:weights[k]+(.35/(1+rrank[k]/9) if k in rrank else 0) for k in r_input}
    final,bindings=_coverage_order(e,r_input,final_weights,facets,intent,lookup,bridges,limit)
    roots,paths=e._paths(graph_roots,graph_terms,final,witness,seeds,intent,"structure")
    # Keep complete common routes that the final evidence really covers. No synthetic relation is attached.
    for nn,ee,w,ids in bridges:
        chosen=[k for k in ids if k in final]
        if not chosen:continue
        new=e._path(nn,ee,w,chosen,True)
        paths=[new,*[p for p in paths if p["id"]!=new["id"]]][:25]
    # Keep the visible graph consistent with the evidence guard. Otherwise the UI could add a filtered
    # term back as an isolated root (even when none of its supporting chunks made it to the answer).
    blocked=[]
    check_nodes=uniq([*roots,*[n for path in paths for n in path["nodes"]]])
    for n in check_nodes:
        if n in known:continue
        kinds={"definition","conclusion"} if n in e.n else {"stem"}
        primary=[e.docs[k] for k in e.q_sources.get(n,[]) if e.docs[k]["kind"] in kinds]
        if primary and all(_condition_conflict(d,condition,set(known)) for d in primary):blocked.append(n)
    if blocked:
        roots=[n for n in roots if n not in blocked]
        paths=[p for p in paths if not set(p["nodes"]).intersection(blocked)]
    # Useful status for the assembler: groups are separate so a global top-4 cutoff cannot obscure one topic.
    groups=[]
    details=[]
    fac_labels={}
    for f in facets:
        found=bindings.get(f.key,[])
        details.append({"id":f.key,"type":f.kind,"anchor":f.anchor,"label":f.label,"query":f.query,
                        "reason":f.reason,"selection":[_row(e,k,f.weights.get(k,0)) for k in f.docs[:9]],
                        "selected_ids":found,"covered":bool(found)})
        for k in found:fac_labels.setdefault(k,[]).append(f.key)
        if found:
            groups.append({"id":f.key,"view":"独立分面："+f.label,"anchor":f.anchor,"evidence_ids":found,
              "path_ids":[p["id"] for p in paths if any(k in p["evidence_ids"] for k in found)]})
    bridge_ids=uniq(j for a,b,w,ids in bridges for j in ids if j in final)
    if bridge_ids:
        groups.append({"id":"real-bridge","view":"实际图谱联结","evidence_ids":bridge_ids,
                       "path_ids":[p["id"] for p in paths if any(k in p["evidence_ids"] for k in bridge_ids)]})
    hits=[];source_keys=set()
    for k in final:
        d=e.docs[k]
        hit={j:v for j,v in d.items() if j not in {"descriptor","descriptor_hash","formula_tokens","private"}}
        hit.update(formula_match=fm.get(k,{"kind":"none","formulas":[]}),score=round(final_weights[k],7),
                   views=uniq([*e._topic_views(d,intent),*(["真实桥接"] if k in bridge_ids else [])]),term_ids=d["terms"],
                   facet_ids=fac_labels.get(k,[]))
        if "tex" not in hit and any(c in d["text"] for c in ("$","\\[","\\(")):hit["tex"]=d["text"]
        if k in dscores:hit["dense_score"]=round(dscores[k],7)
        if k in rs:hit["rerank_score"]=round(rs[k],7)
        hits.append(hit);source_keys.update(d["source_ids"])
    for name in uniq(v for d in hits for v in d["views"]):
        ids=[d["id"] for d in hits if name in d["views"]]
        groups.append({"view":name,"evidence_ids":ids,"path_ids":[p["id"] for p in paths if set(ids)&set(p["evidence_ids"])]})
    edges={}
    for p in paths:
        source_keys.update(p["source_ids"])
        for j in p["edges"]:
            E=e.edge_map[j];edges[j]={**E,"rel":E["relation"],"refs":E["source_ids"],"why":E["explanation"]}
    rejected=sorted(contradicted,key=lambda k:(-weights.get(k,bscores.get(k,0)),k))
    def rows(ids,sc):return [_row(e,k,sc[k]) for k in ids]
    trace={"strategy":"structure2","strategy_version":VERSION,"context_ids":known,"unknown_addresses":unknown,
      "budget":{"bm25":64,"dense":56,"graph":52,"rerank":rerank_k,"final":limit},
      "stages":{"bm25":rows(lexical,bscores),"dense":rows(dense,dscores),"fused":rows(fused,base_weights),
       "facet_recall":rows(sorted(rescored,key=lambda k:(-rescored[k],k)),rescored),
       "graph":rows(sorted(gs,key=lambda k:(-gs[k],k)),gs),"diffusion":rows(sorted(diff,key=lambda k:(-diff[k],k)),diff),
       "rerank_input":rows(r_input,weights),"rerank":rows(rs,rs),"final":rows(final,final_weights)},
      "model_calls":{"embeddings":dmeta,"rerank":rmeta},"intent":intent,"facets":details,
      "formula_queries":[" ".join(x) for x in qf],"condition_plan":condition,
      "condition_conflicts":[{"id":k,"source_id":e.docs[k]["source_id"],"reason":contradicted[k]} for k in rejected[:32]],
      "condition_excluded_count":len(rejected),"condition_excluded_graph_roots_or_nodes":blocked,
      "coverage":{"desired":[g["view"] for g in groups if g.get("id")],"complete":[g["view"] for g in groups]},
      "elapsed_ms":millis(start)}
    return {"strategy":"structure2","strategy_version":VERSION,"graph_version":e.version,"hits":hits,"evidence":hits,
      "paths":paths,"root_ids":roots,"sources":[e.sources[k] for k in sorted(source_keys) if k in e.sources],
      "edge_map":edges,"trace":trace,"evidence_groups":groups,"no_match":not hits,"unresolved":unknown,
      **({"no_match_reason":"no_reliable_match"} if not hits else {})}

