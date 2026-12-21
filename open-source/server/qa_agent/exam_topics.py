"""Question-level exam audit and exhaustive paper coverage. Separate optional solutions."""
from collections import defaultdict
import json
import re
from .evidence import local_passage, source_card, unique
from .study_routes import response, path

PAPERS={"ai_midterm":"AI 期中","ai_final":"AI 期末","aii_midterm":"AII 期中","aii_final":"AII 期末"}
ROLES=("main","methods","prerequisites","related","alternatives","inferred_methods","warnings","printed_alternatives")
def apply_audit(root,questions,nodes,*,strict=False):
    updates={}; supplements=defaultdict(list)
    for f in sorted((root/"kg/local/qa-exam-audit/verified_addendum").glob("*.json")):
        for key,row in json.loads(f.read_text(encoding="utf-8-sig")).items():
            if key not in questions or questions[key].get("source_type")!="past_exam":raise ValueError(f"Unmatched exam correction {key}")
            if row.get("source_page")!=questions[key].get("page"):raise ValueError(f"Wrong page for {key}")
            supplements[key].append(row)
    for family in PAPERS:
        file=root/"kg/local/qa-exam-audit"/(family+".json")
        if not file.exists() and not strict:continue
        rows=json.loads(file.read_text(encoding="utf-8-sig"))
        expected={k for k,r in questions.items() if r.get("source_type")=="past_exam" and r.get("collection")==family}
        if set(rows)!=expected:raise ValueError(f"{family}: question set changed ({len(expected)} vs {len(rows)})")
        for k,a in rows.items():
            q=questions[k]
            if k in supplements:
                a=dict(a)
                for extra in supplements[k]:
                    for role in ("verified_methods","printed_alternatives","unreliable_printed_methods","add","alternative"):
                        if extra.get(role):a[role]={**a.get(role,{}),**extra[role]}
                    for role in ("remove","remove_methods","exclude_example_topics"):
                        if extra.get(role):a[role]=unique(list(a.get(role,[]))+extra[role])
                    if extra.get("review_note"):a["review_note"]=extra["review_note"]
                    if extra.get("main_set") is not None:a["main_set"]=extra["main_set"]
            remove=set(a.get("remove",[])); drop_methods=set(a.get("remove_methods",[]))
            add=a.get("add",{}); alt=a.get("alternative",{}); methods=a.get("verified_methods",{})
            main=a.get("main_set"); printed=a.get("printed_alternatives",{})
            if not all(isinstance(z,dict) for z in (add,alt,methods,printed)) or (main is not None and not isinstance(main,list)):
                raise ValueError(f"{k}: invalid role schema")
            invalid=(remove | drop_methods | set(add) | set(alt) | set(printed) | set(methods) | set(main or []))-nodes.keys()
            unusable=a.get("unreliable_printed_methods",{})
            invalid|=(set(unusable)|set(a.get("exclude_example_topics",[])))-nodes.keys()
            if invalid or any(not isinstance(x,str) or not x.strip() for z in (add,alt,methods,printed) for x in z.values()):
                raise ValueError(f"{k} invalid topics/evidence: {invalid}")
            if (methods or printed) and q.get("solution_source")!="exam":raise ValueError(f"{k}: no original worked solution")
            if a.get("source_page",q.get("page"))!=q.get("page"):raise ValueError(f"{k}: wrong PDF page")
            original={role:list(q.get(role,[])) for role in ROLES}
            for role,items in original.items():
                q[role]=[x for x in items if x not in remove]
            if main is not None:q["main"]=unique(main)
            if not q["main"]:raise ValueError(f"{k}: explicit corrected primary role required")
            q["methods"]=unique([x for x in q["methods"] if x not in drop_methods and x not in unusable]+[x for x in methods if x not in unusable])
            # Different roles describe different evidence. An optional route is never promoted
            # to original just because it was tagged related, or because another year's copy used it.
            positive=set(q["main"]+q["methods"])
            q["printed_alternatives"]=unique(q["printed_alternatives"]+list(printed))
            optional=(set(alt)|set(printed))-positive
            q["related"]=unique([x for x in q["related"] if x not in optional]+
                                [x for x in add if x not in positive|optional and x not in q["prerequisites"]])
            q["alternatives"]=unique([x for x in q["alternatives"]+list(alt)+list(printed) if x not in positive])
            q["_audit"]=a
            updates[k]={role:q[role] for role in ROLES if original[role]!=q.get(role,[])}
    return updates

def groups(nodes):
    # Topic families use the curated concept definitions, not keyword counts in the stem.
    def region(chapter,lo,hi):
        return {k for k in nodes if re.fullmatch("[MC]"+chapter+r"\d\d",k) and lo<=int(k[-2:])<=hi}
    result={
        "函数的性质与图像":region("01",1,8)|{"C0135","C0139"},
        "数列与递推": {"M0307","M0308","C0140"},
        "渐近线与图形描绘":{"C0326","M0327","M0328"},
        "弧微分与曲率":{"C0329","C0330","C0331"},
        "不等式与估计":{"C0138","C0141","C0334","C0439","C0443"},
        "含参积分与特殊积分":region("08",25,29)|{"C0444","C0445","C0437"},
        "向量场与积分恒等式":region("09",27,30),
        "微分方程的识别和初值":region("10",1,2),
        "降阶与积分方程":region("10",14,15)|{"M1024","M1025"},
        "极限计算":region("01",9,28)|{"C0133","C0134","C0310","M0311","M0412","M0413","C0703","M0705","M0706","M0707"},
        "连续性与零点":region("01",29,32)|{"C0136","C0137","C0704"},
        "求导与微分":region("02",1,25),
        "中值定理与辅助函数":region("03",1,6)|{"M0309","C0438"},
        "泰勒公式与展开":region("03",12,18)|{"M0327","C0521","M0522","M0523","C0729"},
        "单调性、极值与凹凸性":region("03",19,25)|{"C0333"},
        "定积分性质与变上限积分":region("04",1,13)|{"M0436","C0442"},
        "积分计算与换元":region("04",14,24)|{"M0441"},
        "面积、旋转体与弧长":region("04",25,32),
        "反常积分":region("04",33,35),
        "数项级数与敛散性":region("05",1,13),
        "幂级数与收敛域":region("05",14,23)|{"C0529","C0530"},
        "傅里叶级数":region("05",24,28),
        "空间向量、直线与平面":region("06",1,23),
        "空间曲线与曲面":region("06",24,29),
        "偏导、全微分与方向导数":region("07",8,23)|{"M0730"},
        "多元函数极值":region("07",24,28),
        "二重积分与换序":region("08",1,11),
        "三重积分与空间换元":region("08",12,17)|{"M0830"},
        "重积分的几何与物理应用":region("08",18,24),
        "曲线积分与格林公式":region("09",1,4)|region("09",10,17)|{"C0931"},
        "曲面积分、高斯与斯托克斯公式":region("09",5,9)|region("09",18,26),
        "一阶微分方程":region("10",3,13)|{"M1027"},
        "高阶线性微分方程":region("10",16,23),
    }
    # Curated families overlap when a single method genuinely serves two themes. Cover
    # newly added canonical concepts without silently funneling them into a nearby family.
    seen=set().union(*result.values())
    for k,v in nodes.items():
        if re.fullmatch(r"[CM]\d{4}",k) and k not in seen:
            result.setdefault(v["n"],set()).add(k)
    return result

def detect(ctx,base):
    text=ctx.question
    if ctx.hint or ctx.section_address or not hasattr(base,"q"):return
    if re.search("补充结论|这题|这道|这条|这个|该公式|这种|同一个|这类|分别|比较",text):return
    # This shortcut requests a complete cross-paper count; specific exercise, chapter, or
    # selection questions retain the normal evidence/agent path.
    if ctx.chapter_address:return
    exam=bool(re.search("考|真题|试卷|卷子",text))
    if not exam:return
    freq=bool(re.search(r"高频|常[考见]|考频|经常|频[率繁]|高发|考[的得].{0,4}多|必考|重点|每年|哪些考点|都考什么|考点分布|复习.{0,5}优先",text))
    if re.search(r"泰勒|Taylor|麦克劳林|Maclaurin",text,re.I) and not re.search("罗尔|柯西|拉格朗日中值",text):
        return "泰勒公式与展开"
    if not freq:return
    if re.search("极限",text):return "极限计算"
    rank=[]
    for label,ids in groups(base.n).items():
        if label in text:rank.append((len(label),label))
        for nid in ids:
            node=base.n.get(nid,{})
            for name in (node.get("n",""),*node.get("a",[])):
                if len(name)>=3 and name in text:rank.append((len(name),label))
    if rank:
        # A named individual method needs its actual role counts, not a broader family.
        # Delegate it to the standard get_exam_stats tool unless the family itself is named.
        label=max(rank)[1]
        return label if label in text else None
    if re.search("考点|考哪些|哪些.{0,4}(知识|题型)|考什么|复习|重点|高频",text):
        return "overview"


def roles(q,targets):
    if targets.intersection(q.get("main",[])):return "直接考查"
    if targets.intersection(q.get("methods",[])) and q.get("solution_source")=="exam":return "原解用到"
    if targets.intersection(q.get("printed_alternatives",[])):return "卷面另解"
    if targets.intersection(q.get("alternatives",[])):return "另解"
    if any(targets.intersection(q.get(r,[])) for r in ("prerequisites","related","inferred_methods","methods")):return "相关步骤"
    return None

def count(base,scope,chapter=None):
    from .tools import _archive_match
    rows={k:q for k,q in base.q.items() if q.get("source_type")=="past_exam" and _archive_match(base,k,scope)}
    bins={};totals={}
    for family in PAPERS:
        papers={q["exam_id"] for q in rows.values() if q["collection"]==family}
        if papers:totals[family]=len(papers)
    for label,targets in groups(base.n).items():
        if chapter:targets={x for x in targets if base.n.get(x,{}).get("c")==chapter}
        if not targets:continue
        hits={k:role for k,q in rows.items() if (role:=roles(q,targets))}
        if not hits:continue
        summary={}
        for family,den in totals.items():
            found={k:r for k,r in hits.items() if rows[k]["collection"]==family}
            def papers(names):return len({rows[k]["exam_id"] for k,v in found.items() if v in names})
            def evidence_papers(roles,original=False):
                return len({rows[k]["exam_id"] for k in found if (not original or rows[k].get("solution_source")=="exam")
                    and any(targets.intersection(rows[k].get(field,[])) for field in roles)})
            summary[family]={"direct":papers(["直接考查"]),"core":papers(["直接考查","原解用到"]),
                "involved":evidence_papers(("main","methods","related","prerequisites","inferred_methods")),
                "original_method_papers":evidence_papers(("methods",),True),
                "printed_alternative_papers":evidence_papers(("printed_alternatives",),True),
                "optional_papers":papers(["另解"]),"core_questions":sum(v in ("直接考查","原解用到") for v in found.values()),
                "optional_only_questions":sum(v=="另解" for v in found.values())}
        bins[label]=(targets,hits,summary)
    return rows,totals,bins

def representative(questions,hits,family,seen):
    candidates=[k for k,v in hits.items() if k not in seen and not questions[k].get("_exam_example_exclude") and questions[k]["collection"]==family and v in ("直接考查","原解用到")]
    if not candidates:return
    return max(candidates,key=lambda k:(hits[k]=="直接考查",bool(questions[k].get("solution_excerpt")),questions[k].get("year"),k))

def pick_examples(questions,totals,bins,topic):
    chosen={}
    def safe(k,targets):
        audit=questions[k].get("_audit",{})
        return not targets.intersection(audit.get("exclude_example_topics",[]))
    if topic=="overview":
        for i in range(3):
            for family,den in totals.items():
                order=sorted(bins,key=lambda z:(bins[z][2][family]["core"],bins[z][2][family]["direct"]),reverse=True)
                if i>=len(order):continue
                label=order[i]
                k=representative(questions,{k:v for k,v in bins[label][1].items() if safe(k,bins[label][0])},family,chosen)
                if k:chosen[k]=label
        for label in ["极限计算","泰勒公式与展开"]:
            if label not in bins or label in chosen.values():continue
            for family in totals:
                k=representative(questions,{k:v for k,v in bins[label][1].items() if safe(k,bins[label][0])},family,chosen)
                if k:
                    if len(chosen)>=12:chosen.pop(next(reversed(chosen)))
                    chosen[k]=label;break
        return chosen
    if topic not in bins:return chosen
    targets,hits,summary=bins[topic]
    hits={k:v for k,v in hits.items() if safe(k,targets)}
    # Rank within a role using source evidence and variety; never pin paper/year/question IDs.
    def rank(k):
        q=questions[k];a=q.get("_audit",{});r=hits[k]
        key={"另解":"alternative","卷面另解":"printed_alternatives"}.get(r,"verified_methods")
        witness=" ".join(str(v) for x,v in a.get(key,{}).items() if x in targets)
        proof=q.get("question_type")=="proof" or "证明" in q.get("stem","")
        proof_focus=topic=="泰勒公式与展开"
        specific=bool(set(q.get("main",[])+q.get("methods",[])+q.get("alternatives",[]))&{"M0318","C0314"})
        return (proof and proof_focus and specific, proof and bool(witness),q.get("year",""),
                bool(witness),bool(q.get("solution_excerpt")),k)
    for role in ["直接考查","原解用到","卷面另解","另解","相关步骤"]:
        pool=sorted((k for k,v in hits.items() if v==role),key=rank,reverse=True)
        if pool:chosen[pool[0]]=topic
        # Substantial proof alternatives can occur more than once a year. Include diversity
        # by academic year, even when both current and prior cohorts used a Taylor argument.
        if role=="另解" and topic=="泰勒公式与展开":
            years=set()
            for k in pool:
                q=questions[k]
                if not rank(k)[0] or q.get("year") in years:continue
                years.add(q.get("year"));chosen[k]=topic
                if len(years)>=3:break
    for family in totals:
        pool=sorted((k for k,v in hits.items() if questions[k]["collection"]==family and v in ("直接考查","原解用到")),key=rank,reverse=True)
        if pool:chosen[pool[0]]=topic
    seen=set()
    for k in sorted(hits,key=rank,reverse=True):
        if len(chosen)>=10:break
        q=questions[k]
        tags=targets.intersection(q.get("main",[])+q.get("methods",[]))
        if tags-seen:chosen[k]=topic;seen.update(tags)
    return chosen

def coverage(tools,topic):
    b=tools.base;ctx=tools.ctx
    questions,totals,bins=count(b,ctx.scope,ctx.chapter_address)
    if not totals or not bins or (topic!="overview" and topic not in bins):return {"status":"no_results"}
    choices=pick_examples(questions,totals,bins,topic)
    if not choices:return {"status":"no_results"}
    passages=[];routes=[];samples=[]
    for k,label in choices.items():
        q=questions[k];tags,hits,_=bins[label]
        evidence=q.get("_audit",{})
        role=hits[k];examples=[]
        for bucket in ("verified_methods","printed_alternatives","alternative","add"):
            for term,why in evidence.get(bucket,{}).items():
                if term in tags:examples.append(({"verified_methods":"原解用法","printed_alternatives":"卷面另解","alternative":"可选解法","add":"相关知识"}[bucket])+"："+str(why))
        if not examples and evidence.get("note"):examples.append("复习提示："+evidence["note"])
        body=q["stem"][:580]+"\n"+label+"（"+role+"）。"+"\n".join(unique(examples))[:360]
        if q.get("solution_excerpt"):body+="\n试卷解析节选："+q["solution_excerpt"][:690]
        p=local_passage(b,dict(id=k+"::exam-topic",kind="stem",source_id=k,text=body,
                          role=role+" · "+label),"C",order=len(passages))
        if not p:continue
        passages.append(p);samples.append(dict(id=k,label=label,role=role))
        for eid in b.adj[k]:
            e=b.edge_map[eid]
            if e["b"] in tags and e["role"] in ROLES:
                routes.append(path(b,k,[eid]));break
    selected={}
    if topic=="overview":
        for family,den in totals.items():
            order=sorted(bins,key=lambda z:(bins[z][2][family]["core"],bins[z][2][family]["direct"]),reverse=True)
            for label in order[:4]+["极限计算","泰勒公式与展开"]:
                if label in bins and bins[label][2][family]["involved"]:
                    selected.setdefault(PAPERS[family],{})[label]=bins[label][2][family]
    else:
        selected={PAPERS[k]:{topic:v} for k,v in bins[topic][2].items()}
    instruction=("先区分卷型，每类列最常见考法和代表题。对比不同卷型的极限与泰勒考法。"
        if topic=="overview" else "按题目实际考法讲，选不同年份有代表性的题；原解与可选另解须分别说明。")
    if topic=="泰勒公式与展开":
        instruction+=" 有二阶导数估计的证明题时，对照在极值点向端点展开的原解，以及在任意内点向两端展开后加权消去一阶项的另解。"
    if topic=="极限计算":instruction="覆盖数列、函数、积分极限等实际出现的不同类型，逐类举实卷题，指出原解与另解。"
    fact=dict(kind="exam_coverage",topic=topic,chapter=ctx.chapter_address,papers={PAPERS[k]:n for k,n in totals.items()},
        questions_scanned=len(questions),coverage=selected,examples=samples,instruction=instruction+
        " 只使用给出的卷数，direct仅直接考查，core是直接考查或原解使用的卷数，involved还含相关步骤，三者有包含关系，分母为该类试卷总份数。"
        "优先报告core；original_method_papers只计有原解方法证据的不同试卷；printed_alternative_papers是试卷解析列出的另解。可行另解不当成实际原解次数。不要复述内部字段。")
    tools.ctx.allowed_exact.update(choices)
    return response(b,routes,passages,fact)
