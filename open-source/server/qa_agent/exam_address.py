"""Canonical exact exam grounding, isolated from fuzzy retrieval and textbook examples.

An exam address is a canonical occurrence, never a similarity score. Archive
fragments supply provenance, not a claim that all OCR math is faithfully read.
"""
from __future__ import annotations

import re
import unicodedata

from ..stage3_exam_frequency import _all, _select, COLLECTIONS
from ..stage3_query_intent import _filter_spec
from ..stage3_retrieval import cnnum
from ..stage3_index import uniq

_QKEY=re.compile(r"(?i)(?<![a-z0-9_])(?:aii|ai)_(?:midterm|final)_(?:19|20)\d{2}_(?:19|20)\d{2}#[一二三四五六七八九十]+-\d+")
_EXAM_WORD=re.compile(r"原卷|试卷|真题|期中|期末|正式卷|高等数学\s*A")
_YEAR_PAIR=re.compile(r"(?<!\d)((?:19|20)\d{2})\s*(?:[-~/～至到])\s*((?:(?:19|20)\d{2})|\d{2})(?!\d)")
_NUMBER=re.compile(r"第\s*(\d{1,3}|[一二三四五六七八九十]+)\s*(?:道\s*)?题(?!型)")
_CONTEXT_NUMBER=re.compile(r"(?:期[中末](?:试)?卷?|原卷|试卷|真题|第[一二三四五六七八九十]+大题)\s*[：:]?\s*(\d{1,3})\s*题(?!型)")
_SECTION_PART=re.compile(r"(?:第?\s*([一二三四五六七八九十]+)\s*大题|第\s*([一二三四五六七八九十]+)\s*部分)")
_PDF_PAGE=re.compile(r"(?:PDF|物理|原卷|文件)\s*(?:的\s*)?第\s*(\d{1,3})\s*页",re.I)
_PROFILE=re.compile(r"可用的题|类似|同类|同型|相似|各年|哪几年|历年|考得多|常考|考频|频率")
_FIRST=re.compile(r"只(?:说|给|看|讲)?(?:一下)?(?:第\s*1\s*步|第一步|开头|提示|起手)|先别给答案|不剧透|别剧透|只想知道怎么起步|怎么起步|如何下手|怎么起头|第一步(?:该|要)?怎么|从哪下手")
_ANSWER_ONLY=re.compile(r"只(?:看|说|给)(?:一下)?答案|只要(?:答案|结果)|答案(?:是多少|是什么|是啥|对不对)|填什么")
_LOOKUP=re.compile(r"哪一?页|第几页|页码|打开|链接|只(?:看|查)(?:原卷|原题|卷面|题干)|原题是什么|查看原卷")
_PROOF_STATUS=re.compile(r"(?:原卷|卷面)?\s*(?:有没(?:有)?|有无|是否有|有.{0,6}|没有.{0,8})\s*(?:详解|解析)|(?:解析|详解)(?:吗|呢|在哪)")
_SCOPE_KEYS={"collections","course_filter","term_filter","y_start","y_end","last_years","competition","question_types"}
_HREF=re.compile(r"\.\./study/(aii?_(?:final|midterm))\.pdf#page=([1-9]\d{0,3})\Z")
_SOLVE_WORD=re.compile(r"怎么|怎样|如何|为什|求解|推导|证明|算(?:一下|出)|做(?:一下|一遍)")


def _clean(t):
    return (unicodedata.normalize("NFKC",str(t or "")).replace("—","-")
            .replace("–","-").replace("−","-").strip())


def _num(s):
    try:
        x=cnnum(str(s))
        return x if 1<=x<=999 else None
    except (ValueError,TypeError):
        return None


def _range(scope,text):
    parsed=_filter_spec(text)
    compatible={}
    old=scope if isinstance(scope,dict) else {}
    for k in _SCOPE_KEYS:
        if k not in old:
            continue
        v=old[k]
        if k in {"collections","course_filter","term_filter","question_types"} and isinstance(v,(list,tuple)):
            compatible[k]=list(v)
        elif k=="competition" and v in {"exclude_combined","only_combined"}:
            compatible[k]=v
        elif k in {"y_start","y_end","last_years"} and type(v) is int:
            compatible[k]=v
    for k in ("collections","question_types"):
        if k in parsed:
            compatible[k]=([v for v in compatible[k] if v in parsed[k]] if k in compatible else parsed[k])
    if "collections" not in compatible and ("course_filter" in compatible or "term_filter" in compatible):
        c=compatible.get("course_filter") or ["ai","aii"]
        t=compatible.get("term_filter") or ["midterm","final"]
        compatible["collections"]=[x for x in COLLECTIONS if x.split("_")[0] in c and x.split("_")[1] in t]
    if parsed.get("competition") and "competition" not in compatible:
        compatible["competition"]=parsed["competition"]
    for k in ("last_years",):
        if type(parsed.get(k)) is int and k not in compatible:
            compatible[k]=parsed[k]
    return compatible


def _card(row):
    return {"id":row.id,"title":row.title,"href":row.href,"page":row.page,
            "pdf_physical_page":row.page,"paper_id":row.paper_id,"year":row.year,
            "edition":row.collection,"question_number":row.question_number,"kind":"past_exam"}


def _card_is_real(row):
    m=_HREF.fullmatch(row.href or "")
    return bool(m and row.collection==m[1] and row.page==int(m[2]))


def _request(text):
    if _FIRST.search(text):return "first_step"
    if _PROOF_STATUS.search(text) and not _SOLVE_WORD.search(text):return "solution_status"
    if _LOOKUP.search(text) and not _SOLVE_WORD.search(text):return "lookup"
    if _ANSWER_ONLY.search(text):return "answer_only"
    if _SOLVE_WORD.search(text):return "explain"
    return "lookup"


def resolve_exam_anchor(e,question,ids=(),scope=None):
    """Resolve only an attached record or an address pinned by a form/scope."""
    text=_clean(question)[:2100]
    base={"status":"not_addressed","scope":{},"ambiguity":[],"source_basis":None,"purpose":_request(text),
          "question":text}
    if not text:
        return base
    explicit_ids_list=uniq(x[0].lower() for x in _QKEY.finditer(text))
    attached=[k for k in (ids or ()) if isinstance(k,str) and e.q.get(k,{}).get("source_type")=="past_exam"]
    numbered=uniq(_num(x[1]) for pat in (_NUMBER,_CONTEXT_NUMBER) for x in pat.finditer(text))
    has_exam=bool(_EXAM_WORD.search(text)) or bool(scope and
                any(k in scope for k in ("collections","course_filter","term_filter","paper_id")))
    known,_,_=e.exact_ids(text)
    if not explicit_ids_list and any(e.q.get(x,{}).get("source_type")=="textbook_exercise" for x in known) and not _EXAM_WORD.search(text):
        return base
    if (not explicit_ids_list and not attached and not (has_exam and numbered)):
        return base
    # An attached example used to find *other* questions does not turn search into exact recovery.
    solving_current=bool(re.search(r"这[一]?(?:道|个|一)?题.{0,8}(?:怎么算|怎么解|怎么做|第一步|证明)|这(?:个|条).{0,5}式.{0,6}(?:怎么算|怎么推)",text))
    if _PROFILE.search(text) and not (solving_current or _LOOKUP.search(text)):
        return base
    scope_=_range(scope,text)
    base["scope"]=scope_
    candidates=[r for r in _all(e) if _card_is_real(r)]
    accepted={r.id for r in _select(candidates,scope_)[0]}
    by={r.id:r for r in candidates}

    def outcome(pool,basis):
        out={**base,"source_basis":basis}
        if not pool:
            return {**out,"status":"not_found","clarification":"未找到这道原卷题。请核一下课程、学年、卷次和题号。"}
        allowed=[x for x in pool if x.id in accepted]
        if not allowed:
            return {**out,"status":"not_in_scope","clarification":"这道题不在当前筛选的原卷范围内；请核一下卷次或范围。"}
        if len(allowed)==1:
            r=allowed[0]
            return {**out,"status":"exact","id":r.id,"card":_card(r)}
        return {**out,"status":"ambiguous","ambiguity":[_card(x) for x in allowed[:6]],
                "candidate_count":len(allowed),"clarification":"有不止一份原卷符合这个题号。请指定课程、学年或期中、期末。"}

    if explicit_ids_list:
        valid=[by[x] for x in explicit_ids_list if x in by]
        if len(valid)!=len(explicit_ids_list):
            return outcome([],"canonical_exam_id")
        return outcome(valid,"canonical_exam_id")

    yrs=set()
    invalid_year_pair=False
    for m in _YEAR_PAIR.finditer(text):
        a=int(m[1]);b=int(m[2])
        if len(m[2])==2:
            b=(a//100)*100+b
            if b<a:b+=100
        if b==a+1:yrs.add(a)
        else:invalid_year_pair=True
    if not yrs and not invalid_year_pair:
        from .paper_scope import inferred_year
        year=inferred_year(text,e.q,scope_.get("collections"))
        if year:yrs.add(year)
    section={x[1] or x[2] for x in _SECTION_PART.finditer(text)}
    pages={int(x[1]) for x in _PDF_PAGE.finditer(text)}
    override=bool(numbered and (yrs or section or pages or has_exam and not attached))
    if attached and not override and (not numbered or any(
            _num(by[x].question_number) in numbered for x in attached if x in by)):
        return outcome([by[k] for k in uniq(attached) if k in by],"attached_archive_id")
    if not numbered:
        return base
    if invalid_year_pair and not yrs and not (scope and scope.get("paper_id")):
        return outcome([],"invalid_academic_year")
    if not (yrs or scope_ or pages or section or (scope or {}).get("paper_id")):
        return {**base,"status":"ambiguous","clarification":"是哪一学年、哪门课的期中或期末卷？"}
    search=[r for r in candidates if _num(r.question_number) in numbered and
            (not yrs or r.academic_start in yrs) and (not pages or r.page in pages) and
            (not section or r.id.rsplit("#",1)[-1].split("-",1)[0] in section)]
    if type((scope or {}).get("paper_id")) is str:
        search=[r for r in search if r.paper_id==scope["paper_id"]]
    return outcome(search,"printed_exam_address")


