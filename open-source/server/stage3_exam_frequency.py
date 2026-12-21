"""Deterministic exam-frequency reporting: canonical occurrences, roles and archival denominators."""
from __future__ import annotations
import re
from dataclasses import dataclass
from uuid import uuid4
from .stage3_index import uniq
from .stage3_math import formulas
from .stage3_query_intent import resolve_intent
from .stage3_retrieval import _chunks_preview

VERSION="v9-archive-count-1"
COLLECTIONS={"ai_midterm":"AI 期中","ai_final":"AI 期末","aii_midterm":"AII 期中","aii_final":"AII 期末"}
ROLE_NAMES={"main":"直接考查（主考点）","worked_methods":"可核原解采用","inferred_methods":"题干推断／待核方法",
    "alternatives":"已标为另解或拓展","background":"前置知识或相关题","warnings":"关联易错点"}
GOALS={"limit":("极限",re.compile(r"极限|(?<![A-Za-z])lim(?:sup|inf)?(?=\s|[_({\[]|[a-uw-z\d])",re.I)),
       "differentiate":("求导",re.compile(r"求导|导数|微分")),
       "prove":("证明",re.compile(r"证明|求证|证出"))}
METHOD_STYLE=re.compile(r"变换(?:积分)?(?:次序|顺序)|换序|换积分次序|交换(?:二重|三重)?(?:积分)?(?:次序|顺序)|改变(?:积分)?(?:次序|顺序)|改(?:为|成)?.{0,7}(?:水平|竖直|横着|竖着)(?:穿|切)|从.{1,6}穿改为从.{1,6}穿")
DECLARED_ORDER=re.compile(r"(?:先|首先)[^。；\n]{0,75}(?:再|然后|随后|之后|后)[^。；\n]{0,70}|(?:通过|用)[^。；\n]{0,55}(?:后|再|然后|随后)[^。；\n]{0,64}")

@dataclass(frozen=True)
class ArchiveOccurrence:
    id:str
    paper_id:str
    group_id:str
    collection:str
    year:str
    academic_start:int|None
    page:int|None
    href:str|None
    question_type:str
    question_number:object
    title:str
    competition:bool
    question:dict

def _record(k,q):
    year=str(q.get("year") or "")
    m=re.fullmatch(r"(\d{4})(?:[-–—]\d{4})?",year)
    page=q.get("page") if isinstance(q.get("page"),int) and q["page"]>0 else None
    href=q.get("href")
    if not isinstance(href,str) or not re.fullmatch(r"\.\./study/[\w-]+\.pdf#page=\d+",href):
        href=None
    elif page and not href.endswith("#page="+str(page)):href=None
    return ArchiveOccurrence(k,q["exam_id"],q.get("group") or k,q["collection"],year,int(m[1]) if m else None,page,href,
        q.get("question_type") or "",q.get("number"),q.get("title") or k,bool(q.get("competition")),q)

def _all(e):
    cached=getattr(e,"_exam_frequency_archive_v1",None)
    if cached is not None:return cached
    rows=[_record(k,q) for k,q in e.q.items() if q.get("source_type")=="past_exam" and q.get("exam_id") and q.get("collection") in COLLECTIONS]
    rows.sort(key=lambda o:(o.academic_start or 0,o.collection,o.page or 0,int(o.question_number) if str(o.question_number).isdigit() else 0,o.id),reverse=True)
    e._exam_frequency_archive_v1=tuple(rows)
    return tuple(rows)

def _select(rows,filters):
    fl=dict(filters or {})
    selected=[r for r in rows if "collections" not in fl or r.collection in set(fl["collections"])]
    if isinstance(fl.get("last_years"),int) and 1<=fl["last_years"]<=30:
        latest=max((r.academic_start for r in selected if r.academic_start is not None),default=None)
        if latest is not None:
            fl["effective_y_start"]=latest-fl["last_years"]+1;fl["effective_y_end"]=latest
    lower=max([x for x in (fl.get("effective_y_start"),fl.get("y_start")) if isinstance(x,int)],default=None)
    upper=min([x for x in (fl.get("effective_y_end"),fl.get("y_end")) if isinstance(x,int)],default=None)
    if lower is not None:
        fl["scope_y_start"]=lower
        selected=[r for r in selected if r.academic_start is not None and r.academic_start>=lower]
    if upper is not None:
        fl["scope_y_end"]=upper
        selected=[r for r in selected if r.academic_start is not None and r.academic_start<=upper]
    combined={r.paper_id for r in rows if r.competition}
    if fl.get("competition")=="exclude_combined":selected=[r for r in selected if r.paper_id not in combined]
    if fl.get("competition")=="only_combined":selected=[r for r in selected if r.paper_id in combined]
    # Whole-paper counts retain the archival frame even for a type-restricted question count.
    paper_frame=selected[:]
    if fl.get("question_types"):
        cov=set(fl["question_types"]);selected=[r for r in selected if r.question_type in cov]
    return selected,paper_frame,fl

def _counts(rows):
    ids=set();p=set();g=set()
    for o in rows:ids.add(o.id);p.add(o.paper_id);g.add(o.group_id)
    return {"questions":len(ids),"papers":len(p),"unique_groups":len(g),
            "question_occurrences":len(ids),"paper_count":len(p),"group_count":len(g)}

def _denom(rows,paper_frame):
    q=_counts(rows);p=_counts(paper_frame)
    return {**q,"papers":p["papers"],"paper_count":p["papers"],"papers_with_selected_type":q["papers"],
            "academic_years":sorted({r.year for r in paper_frame if r.year}),
            "paper_ids":uniq(r.paper_id for r in paper_frame),"collection_ids":uniq(r.collection for r in paper_frame),
            "paper_denom_basis":"selected_archival_papers_before_question_type_filter"}

def _roles(o,method):
    q=o.question; roles=set()
    if method in q.get("main",[]):roles.add("main")
    if method in q.get("methods",[]):
        roles.add("worked_methods" if q.get("solution_source")=="exam" and q.get("solution_excerpt") else "inferred_methods")
    if method in q.get("inferred_methods",[]):roles.add("inferred_methods")
    if method in q.get("alternatives",[]):roles.add("alternatives")
    if method in q.get("prerequisites",[]) or method in q.get("related",[]):roles.add("background")
    if method in q.get("warnings",[]):roles.add("warnings")
    return roles

def _method_pat(n):
    name=n.get("n","")
    if "交换积分次序" in name or "交换积分顺序" in name or "换序" in name:return METHOD_STYLE
    vv=[]
    for item in [name,*n.get("a",[])]:
        if len(item)>=3:vv.append(item)
        if len(item)>=5 and item.endswith(("法则","定理","公式")):vv.append(item[:-2])
        if len(item)>=5 and item.endswith("法"):vv.append(item[:-1])
    return re.compile(r"(?:"+"|".join(map(re.escape,uniq(vv)))+r")") if vv else None

def _goal(goal,text):
    if goal=="limit" and any({"lim","limsup","liminf"}&set(f) for f in formulas(text,cap=24)):return True
    return bool(GOALS[goal][1].search(text))

def _nested(text):
    if any(sum(k in {"int","iint","iiint"} for k in f)>=2 for f in formulas(text,cap=24)):return True
    return bool(re.search(r"(?:∫|\\int\b)[^。；\n]{0,130}(?:∫|\\int\b)",text))

def _ordered(method_pat,goal,text):
    if method_pat is None:return None
    for m in DECLARED_ORDER.finditer(text):
        t=m[0];h=method_pat.search(t)
        if not h:continue
        pos=next((g for g in re.finditer("再|然后|随后|之后|后",t) if g.start()>=h.end()),None)
        if pos and _goal(goal,t[pos.end():]):return t
    if goal=="limit":
        for m in method_pat.finditer(text):
            if re.match(r"\s*(?:以|后)?\s*(?:求|计算|取|算|判断)\s*.{0,8}极限",text[m.end():m.end()+36]):
                return text[max(0,m.start()-8):m.end()+36].strip()
    return None

def _compound(e,term,focus,rows,include):
    goals=uniq(x for x in focus.get("process_tags",[]) if x in GOALS)
    method=_method_pat(e.n.get(term,{}));is_swap=method is METHOD_STYLE
    blank={"process_tags":goals,"confirmed":_counts([]),"possible_joint":_counts([]),
           "verified_ids":[],"details":[]}
    if not include:return {**blank,"state":"not_requested"}
    if len(goals)!=1 or not method:return {**blank,"state":"needs_explicit_process",
        "definition":"需要确定另一个步骤，不能把方法频率当作复合题型频率。"}
    goal=goals[0];packed=[];possible=[]
    for o in rows:
        q=o.question;roles=_roles(o,term)
        stem=q.get("stem") or ""; original=(q.get("solution_excerpt") or "") if q.get("solution_source")=="exam" else ""
        if not _goal(goal,stem):continue
        if is_swap and not _nested(stem):continue
        ep=_ordered(method,goal,stem);op=_ordered(method,goal,original)
        if ep or (op and roles&{"main","worked_methods"}):
            packed.append((o,ep or op,"题干明确规定两个步骤" if ep else "原解明确先后次序"))
        elif roles&{"main","worked_methods","inferred_methods","alternatives"} or method.search(stem) or method.search(original):
            possible.append(o)
    found=[a for a,_,_ in packed]
    return {"state":"confirmed" if found else "none_confirmed","process_tags":goals,"goal":goal,"goal_label":GOALS[goal][0],
      "definition":"题干要求目标，且题干明确指定方法次序，或既有角色与真实原解中的显式次序一致。仅共现、仅看到两重积分、仅有潜在做法均不计入。",
      "confirmed":_counts(found),"possible_joint":_counts(possible),"verified_ids":[o.id for o in found],
      "possible_joint_ids":[o.id for o in possible],
      "details":[{"id":o.id,"href":o.href,"page":o.page,"title":o.title,"basis":label,"excerpt":_chunks_preview(t,240)} for o,t,label in packed]}

def _card(o,roles,with_stem=False):
    r={"id":o.id,"title":o.title,"href":o.href,"page":o.page,"paper_id":o.paper_id,"exam_id":o.paper_id,
       "collection":o.collection,"collection_label":COLLECTIONS[o.collection],"year":o.year,
       "group_id":o.group_id,"number":o.question_number,"roles":[k for k in ROLE_NAMES if k in roles],
       "role_labels":[ROLE_NAMES[k] for k in ROLE_NAMES if k in roles],
       "has_worked_solution":bool(o.question.get("solution_source")=="exam" and o.question.get("solution_excerpt")),
       "question_type":o.question_type}
    if with_stem:
        r["stem_excerpt"]=_chunks_preview(o.question.get("stem") or "",520)
    return r


def count_exam_frequency(retriever,focus,scope="both",filters=None):
    """Exact per-occurrence, per-paper and per-repeat-group counts. No model or search-score extrapolation."""
    e=retriever
    spec=dict(focus or {})
    k=spec.get("method_id") or spec.get("term_id") or spec.get("id")
    all_rows=_all(e);rows,frame,fl=_select(all_rows,filters)
    denom=_denom(rows,frame)
    scope=scope if scope in {"direct","combined","both"} else "both"
    blank={"version":VERSION,"graph_version":e.version,"scope":scope,"filters":fl,"focus":spec,
        "denominator":denom,"archive_totals":_counts(all_rows),"source_basis":"既有期中/期末真题解析档案与题目角色表"}
    if k not in e.n:return {**blank,"status":"unknown_topic","direct":_counts([]),"roles":{},"matches":[],
                            "representative_ids":[],"representatives":[],"by_collection":[]}
    groups={r:[] for r in ROLE_NAMES};hits={};potential=[];true_use=[]
    for o in rows:
        membership=_roles(o,k)
        if membership:hits[o.id]=(o,membership)
        for r in membership:groups[r].append(o)
        if membership&{"inferred_methods","alternatives"} and not membership&{"main","worked_methods"}:potential.append(o)
        if membership&{"main","worked_methods"}:true_use.append(o)
    direct=groups["main"];buckets=[]
    for id,label in COLLECTIONS.items():
        if "collections" in fl and id not in fl["collections"]:continue
        selected=[o for o in rows if o.collection==id]; fr=[o for o in frame if o.collection==id]
        got={r:_counts(o for o in pool if o.collection==id) for r,pool in groups.items()}
        buckets.append({"id":id,"label":label,"denominator":_denom(selected,fr),"direct":got["main"],"roles":got})
    combined=_compound(e,k,spec,rows,scope in {"combined","both"})
    examples=[];papers=set();rep_groups=set()
    priorities=[set(combined["verified_ids"]),{o.id for o in direct},{o.id for o in groups["worked_methods"]},
                {o.id for o in potential},{o.id for o in groups["warnings"]}]
    for keys in priorities:
        for new_paper in (True,False):
            for o in rows:
                if o.id not in keys or o.group_id in rep_groups or (new_paper and o.paper_id in papers) or not o.href:continue
                examples.append(_card(o,hits.get(o.id,(o,set()))[1],True))
                rep_groups.add(o.group_id);papers.add(o.paper_id)
                if len(examples)>=3:break
            if len(examples)>=3:break
        if len(examples)>=3:break
    grouped={}
    for o in direct:grouped.setdefault(o.group_id,[]).append(o.id)
    return {**blank,"status":"ok" if rows else "empty_scope","term_id":k,"term_title":e.n[k]["n"],
        "direct":_counts(direct),"roles":{r:_counts(rs) for r,rs in groups.items()},
        "historical_rates":{"question_share":(len(direct)/denom["questions"] if denom["questions"] else None),
          "paper_share":(_counts(direct)["papers"]/denom["papers"] if denom["papers"] else None),
          "basis":"本地选定历史档案中的比例，不是预测"},
        "observed_main_or_worked":_counts(true_use),"potential_only":_counts(potential),
        "includes_competition_combined":sorted({o.paper_id for o in frame if o.competition}),
        "by_collection":buckets,"combined":combined,"matches":[_card(o,v) for o,v in hits.values()],
        "direct_ids":[o.id for o in direct],"potential_only_ids":[o.id for o in potential],
        "direct_grouped":[{"group_id":g,"question_ids":ids} for g,ids in grouped.items()],
        "representative_ids":[r["id"] for r in examples],"representatives":examples,
        "limits":{"interpretation":"仅是所选真题档案的历史计数，不是下次考试概率。",
          "role_boundary":"主考点、真实原解采用、潜在解法与易错关联分别显示。历年重复题保留每次考查，另计复现组。"}}

def _frame_label(stats):
    f=stats["filters"];cols=stats["denominator"]["collection_ids"]
    if "collections" not in f:prefix="现有 AI/AII 期中和期末真题档案"
    elif cols:prefix="、".join(COLLECTIONS[k] for k in COLLECTIONS if k in cols)
    else:prefix="所选范围"
    lo=f.get("scope_y_start");hi=f.get("scope_y_end")
    if lo and hi and lo==hi:prefix+=f"（{lo}-{lo+1}学年）"
    elif lo or hi:
        prefix+="（以学年起始年计："+f"{lo or '不限'} 至 {hi or '不限'}）"
    if f.get("competition")=="exclude_combined":prefix+="，排除竞赛合并卷"
    if f.get("competition")=="only_combined":prefix+="，仅竞赛合并卷"
    if f.get("question_types"):prefix+="，按所选题型限制题数"
    return prefix

def _paragraphs(stats,is_lookup=False):
    out=[]; denom=stats["denominator"]; topic=stats["term_title"]; m=stats["direct"]
    ex=stats["representatives"]
    main_refs=[r["id"] for r in ex if "main" in r["roles"]]
    if stats["status"]=="empty_scope":
        return [{"text":f"{_frame_label(stats)}没有收录可统计的题。没有试卷或没有符合筛选的题时，不将缺失解释为“没有考过”。","citation_ids":[]}]
    if is_lookup and ex:
        first="可打开原卷的代表题："+"、".join(x["title"] for x in ex)+"。"
        out.append({"text":first,"citation_ids":[x["id"] for x in ex]})
    first=(f"{_frame_label(stats)}共收录 {denom['papers']} 份试卷、{denom['questions']} 道题。"
          f"“{topic}”作为主考点出现 {m['questions']} 题，分布于 {m['papers']} 份，按复现分组是 {m['unique_groups']} 组。")
    out.append({"text":first,"citation_ids":main_refs})
    subset=[b for b in stats["by_collection"] if b["direct"]["questions"]]
    extra=stats["roles"]
    synopsis=[]
    if subset and len(stats["by_collection"])>1:
        synopsis.append("分卷型："+"；".join(f"{r['label']} {r['direct']['questions']} 题 / {r['direct']['papers']} 份（该档案收录 {r['denominator']['papers']} 份）" for r in subset))
    if extra["worked_methods"]["questions"]:synopsis.append(f"另列原解析确实采用 {extra['worked_methods']['questions']} 题")
    if stats["potential_only"]["questions"]:synopsis.append(f"仅标作潜在方法、另解或拓展 {stats['potential_only']['questions']} 题，不计入直接考查")
    if extra["warnings"]["questions"]:synopsis.append(f"相关易错标注 {extra['warnings']['questions']} 题，不计入直接考查")
    if synopsis:out.append({"text":"。".join(synopsis)+"。","citation_ids":[]})
    combo=stats["combined"]
    if combo["state"] in {"none_confirmed","confirmed"}:
        goal=combo.get("goal_label") or "指定目标"
        n=combo["confirmed"]["questions"]
        first_step="交换积分次序" if "交换积分次序" in topic else "用"+topic
        action="求极限" if combo.get("goal")=="limit" else goal
        text=(f"如果只问“先{first_step}，再{action}”这类复合题式，已核实 {n} 题。" if n else
              f"如果特指“先{first_step}，再{action}”，当前档案未核实到完全符合步骤的记录。上述方法考频不能用来代替这一题型。")
        if combo["possible_joint"]["questions"]:
            text+=f"另有 {combo['possible_joint']['questions']} 题只有共同线索，未计入。"
        out.append({"text":text,"citation_ids":combo["verified_ids"][:3]})
    elif combo["state"]=="needs_explicit_process":
        out.append({"text":combo["definition"],"citation_ids":[]})
    if not is_lookup and ex and len(out)<4:
        out.append({"text":"代表题可从原卷核对："+"、".join(x["title"] for x in ex)+"。","citation_ids":[x["id"] for x in ex]})
    return out[:4]

def _family_paragraphs(stats,family,lens):
    move=family["status"]
    if move!="verified":
        if lens!="problem_type":return _paragraphs(stats)
        return [{"section":"problem_type",
                 "text":("所选范围没有可统计的真题记录。" if move=="empty_scope" else
                         "从这道原题可以找到邻近知识点和真题候选，目前没有足够的题干或解法结构来确认同题型，不把候选当成考频。"),
                 "citation_ids":[]}]
    direct=family["direct"]; denom=family["denominator"]; embedded=family["embedded"]
    reps=family["representatives"]
    title=family["label"]
    total=f"{_frame_label(stats)}共 {denom['papers']} 份、{denom['questions']} 题。"
    n, p=direct["questions"],direct["papers"]
    first=total+(f"直接考{title}的有 {n} 题，分布在 {p} 份卷子里。" if n else
                 f"这批档案目前没有核到直接给出{title}并要求求解的题。")
    active=[b for b in family["by_collection"] if b["direct"]["questions"]]
    if len(active)==1 and len(denom["collection_ids"])>1:
        b=active[0]
        first+=f"这 {n} 题都在 {b['label']}；该卷型收录 {b['denominator']['papers']} 份、{b['denominator']['questions']} 题。"
    elif len(active)>1:
        first+="各卷型分别为"+"；".join(f"{b['label']} {b['direct']['questions']} 题 / {b['denominator']['papers']} 份卷" for b in active)+"。"
    out=[{"section":"problem_type","text":first,
          "citation_ids":[r["id"] for r in reps if r["match_level"]!="embedded_family"][:3]}]
    exact=next((r for r in reps if r["match_level"]=="same_equation"),None)
    if exact:
        from .stage3_problem_family import TASK_LABELS
        same_title=exact["title"]+"给的方程与原题中的一个方程相同"
        src=TASK_LABELS.get(family.get("source_task")) or ""
        tar=exact.get("task_label") or ""
        if src and tar and tar not in {src,"求解"} and src!="求解":
            same_title+=f"；真题只{tar}，教材{src}"
        elif tar and tar!="求解":same_title+=f"；真题{tar}"
        if "undetermined" in exact.get("actual_method_labels",[]):
            same_title+="。原卷解析用待定系数设特解"
        src_loc=f"（见原卷 PDF 第 {exact['page']} 页）" if exact.get("page") else ""
        out.append({"section":"example","text":same_title+src_loc+"。","citation_ids":[exact["id"]]})
    elif reps and n:
        seen=[x for x in reps if x["match_level"]=="direct_family"]
        out.append({"section":"example","text":"可核对原卷："+"；".join(f"{x['title']}，{x['task_label']}" for x in seen[:3])+"。",
                    "citation_ids":[x["id"] for x in seen[:3]]})
    if lens=="both":
        term=stats["term_title"]; obs=stats["observed_main_or_worked"]
        method=(f"单查“{term}”：档案中没有把它列作直接考点或记录为原解用法的题。"
                if not obs["questions"] else f"单查“{term}”：主考点或原解实际方法共有 {obs['questions']} 题 / {obs['papers']} 份卷。")
        refs=[r["id"] for r in stats["representatives"] if any(x in r["roles"] for x in ("main","worked_methods"))][:2]
        books=[r for r in family["matches"] if r["match_level"] in {"same_equation","direct_family"}
              and r["task"]!="trial_form" and "undetermined" in r["actual_method_labels"]]
        if books and "算子法" in term:
            method+="同类题有原卷解析用待定系数法，备考时可以先练这种写法。";refs=uniq(refs+[r["id"] for r in books[:2]])
        out.append({"section":"method","text":method,"citation_ids":refs})
    if embedded["questions"]:
        ex=[r["id"] for r in family["matches"] if r["match_level"]=="embedded_family"][:3]
        out.append({"section":"coverage",
                    "text":f"另外有 {embedded['questions']} 道综合题的原解先把问题化成这类方程；它们不算在上面的直接考题里。",
                    "citation_ids":ex})
    return out[:4]


def frequency_answer(retriever,plan,question):
    e=retriever
    plan=plan or resolve_intent(question,retriever=e)
    focus=plan.get("focus") or {}
    shape={"answer_id":"answer-"+uuid4().hex,"question":question,"graph_version":e.version,"focus":focus,
      "intent":plan,"intent_tags":plan.get("tags",[]),"root_ids":uniq([focus.get("source_id"),focus.get("method_id")]),
      "source_base":"/kg/local/stage2/","paths":[],"evidence":[],"model":None,"provider":None,
      "thinking_enabled":False,"thinking_observed":False,"status":"answered","mode":"exam_frequency",
      "request_mode":plan.get("mode","answer"),"generation_contract":VERSION,"trace":{"method":"deterministic_archive", "model_calls":0}}
    if plan.get("kind")=="clarify":
        return {**shape,"status":"clarify","mode":"clarify","paragraphs":[{"text":plan["clarification"],"citation_ids":[]}],
                "citations":[],"choices":plan.get("choices",[]),"frequency":None,"exam_frequency":None}
    if plan.get("lookup_ids"):
        ids=set(plan["lookup_ids"])
        wanted=[q for q in _all(e) if q.id in ids]
        cards=[_card(r,set(),True) for r in wanted]
        cited=[{"id":v["id"],"title":v["title"],"label":v["title"],"href":v["href"],"page":v["page"],"kind":"past_exam"}
               for v in cards if v["href"]]
        if cards:
            body=[{"text":c["title"]+(f"（原卷第 {c['page']} 页）" if c["page"] else "")+"。"+ ("\n"+c["stem_excerpt"] if c["stem_excerpt"] else ""),
                 "citation_ids":[c["id"]] if c["href"] else []} for c in cards[:4]]
            stat={"version":VERSION,"scope":"exact_lookup","status":"ok","focus":focus,"advice_eligible":False,
                  "representative_ids":[p["id"] for p in cards],"representatives":cards,"matches":cards}
            return {**shape,"root_ids":[p["id"] for p in cards],"paragraphs":body,"citations":cited,
                 "frequency":stat,"exam_frequency":stat,"frequency_subtype":"exact_exam_lookup","advice_eligible":False}
    targets=plan.get("targets") or [focus]
    rows=[count_exam_frequency(e,t,plan.get("scope","direct"),plan.get("filters")) for t in targets[:3]]
    known=[r for r in rows if "term_title" in r]
    if not known:
        msg="目前还没定位要查的知识点。可以说一个确定的公式、方法、题型，或者从题目页发起追问。"
        return {**shape,"status":"clarify","mode":"clarify","paragraphs":[{"text":msg,"citation_ids":[]}],
                "citations":[],"frequency":None,"exam_frequency":None}
    stats=known[0];lookup="exam_lookup" in plan.get("tags",[]) and "exam_frequency" not in plan.get("tags",[])
    lens=plan.get("frequency_lens","method");family=None
    if len(known)==1:
        if focus.get("source_id") and lens in {"problem_type","both"}:
            from .stage3_problem_family import count_problem_family
            family=count_problem_family(e,focus,plan.get("filters"))
            stats={**stats,"problem_type":family,"frequency_lens":lens}
            ftrace=family.get("trace") or {}
            shape["trace"]["problem_type"]={"mode":family.get("status"),"checked":ftrace.get("verified_scan_questions",0),
                                          "candidate_retrieval":["graph","BM25","cached_semantics"],
                                          "dense_backend":ftrace.get("dense_backend")}
            paragraphs=_family_paragraphs(stats,family,lens)
        else:paragraphs=_paragraphs(stats,lookup)
    else:
        d=stats["denominator"]
        paragraphs=[{"text":f"{_frame_label(stats)}共 {d['papers']} 份、{d['questions']} 题。以下按各自在题目中的主考点分别计数；同一题若两项都强匹配，不在这里合并。","citation_ids":[]}]
        for r in known:
            m=r["direct"]
            paragraphs.append({"text":f"{r['term_title']}：{m['questions']} 题 / {m['papers']} 份 / {m['unique_groups']} 个复现组。",
                                "citation_ids":r["representative_ids"][:2]})
    allowed={}
    for row in known:
        for q in [*row["matches"],*row["representatives"],*row["combined"]["details"],
                  *((family or {}).get("matches",[]))]:
            if q.get("href"):
                allowed[q["id"]]={"id":q["id"],"title":q["title"],"label":q["title"],"href":q["href"],"page":q["page"],"kind":"past_exam"}
    if len(known)>1:
        stats={**stats,"results":known,"comparison":"separate_target_counts"}
    cited=uniq(k for p in paragraphs for k in p["citation_ids"] if k in allowed)
    paragraphs=[{**p,"citation_ids":[k for k in p["citation_ids"] if k in allowed]} for p in paragraphs]
    return {**shape,"paragraphs":paragraphs,"citations":[allowed[k] for k in cited],
      "frequency":stats,"exam_frequency":stats}

