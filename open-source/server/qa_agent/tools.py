"""Six read-only teaching tools. Explicit references and discoveries are different operations."""
from __future__ import annotations

from collections import defaultdict,deque
from dataclasses import dataclass,field
import re
import unicodedata

from .schema import ArgumentError,COLLECTIONS,HINT_KINDS,ROLE_NAMES,SOURCE_RE,validate_args
from .evidence import local_passage,rows,source_card,unique
from ..stage3_provider import ProviderError

_COL_PATTERN=re.compile(r"(?<![A-Za-z])A\s*(II|I|2|1|二|一)(?![A-Za-z])",re.I)
_YEAR=re.compile(r"(?:19|20)\d{2}")
_ACTIVE=r"\b"
_SECTION=re.compile(r"^(xiti(\d{1,2})-(\d{1,2})|zongxiti(\d{1,2}))$")
_SCOPE_LABEL={"ai_midterm":"AI 期中","ai_final":"AI 期末","aii_midterm":"AII 期中","aii_final":"AII 期末"}
_ALIASES={
    "statement":"stem","problem":"stem","original_solution":"solution","worked_solution":"solution",
    "alternate":"alternative","editor":"editor_note","short_answer":"answer",
    "formula":"conclusion","knowledge":"definition",
}


def _text(v):return unicodedata.normalize("NFKC",str(v or "")).strip()


def _direct_constraints(question):
    """Only explicit archive address fields, never a natural-language intent parser."""
    text=_text(question)
    def negative(m):
        before=text[max(0,m.start()-12):m.start()]
        return bool(re.search(r"(?:不(?:要|看|查|算|含|包括|统计)|排除|(?:别|不要|不能)(?:看|查|借|拿|带进|带入|加入|混入|用|算上|包括)?|除外)\s*$",before))
    good_c=[];bad_c=[];good_t=[];bad_t=[]
    for m in _COL_PATTERN.finditer(text):
        v="aii" if m[1].upper() in ("II","2","二") else "ai"
        (bad_c if negative(m) else good_c).append(v)
    for m in re.finditer(r"期末|期中",text):
        (bad_t if negative(m) else good_t).append("final" if m[0]=="期末" else "midterm")
    out={}
    if good_c or bad_c or good_t or bad_t:
        out["collections"]=[k for k in COLLECTIONS if (not good_c or k.split("_")[0] in good_c)
            and k.split("_")[0] not in bad_c and (not good_t or k.split("_")[1] in good_t)
            and k.split("_")[1] not in bad_t]
    # Academic-year pairs (including shortened stop year) refer to the academic start year.
    m=re.search(r"(?<!\d)((?:19|20)\d{2})\s*[-–—~至到]\s*(\d{2}|\d{4})(?!\d)",text)
    if m:
        y=int(m[1]);other=int(m[2])
        z=other if other>=1900 else 100*(y//100)+other+(100 if other<y%100 else 0)
        out["year_start"]=min(y,z);out["year_end"]=y if z==y+1 and m[0].find("至")==-1 and m[0].find("到")==-1 else max(y,z)
    elif (single:=re.search(r"(?<!\d)((?:19|20)\d{2})\s*(?:学年|年)(?!\d)",text)) and (good_c or good_t):
        y=int(single[1]);rest=text[single.end():single.end()+5]
        if re.match(r"(?:之|以)前",rest):out["year_end"]=y
        elif re.match(r"(?:之|以)后|起",rest):out["year_start"]=y
        else:out["year_start"]=out["year_end"]=y
    return out


def _chapter_address(text,reader_section,base):
    names={"一":1,"二":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10}
    m=unique(re.findall(r"第\s*(10|[1-9一二三四五六七八九十])\s*章",_text(text)))
    if len(m)==1:return int(m[0]) if m[0].isdigit() else names[m[0]]
    if not m and reader_section and source_card(base,"section:"+reader_section) and re.search(r"本章|这(?:一)?章",text):
        r=re.match(r"xiti(\d{1,2})-",reader_section)
        if r:return int(r[1])
    return None


def _intersect(scope,args):
    out={}
    ca=args.get("collections",args.get("exam_collections"))
    cb=scope.get("collections")
    if ca is not None or cb is not None:
        out["collections"]=[x for x in COLLECTIONS if (ca is None or x in ca) and (cb is None or x in cb)]
        if cb and ca and not out["collections"]:
            # A model's mis-selected collection cannot silently broaden or empty the explicitly named set.
            out["collections"]=[x for x in COLLECTIONS if x in cb]
    for k,f in (("year_start",max),("year_end",min)):
        v=[x for x in (scope.get(k),args.get(k)) if type(x) is int]
        if v:out[k]=f(v)
    if args.get("chapter") is not None:out["chapter"]=args["chapter"]
    return out


def _bounds(scope):
    return {"collections":scope.get("collections"),"year_start":scope.get("year_start"),"year_end":scope.get("year_end"),
            "chapter":scope.get("chapter")}


def _stop(scope):
    return ("collections" in scope and not scope["collections"] or
            type(scope.get("year_start")) is int and type(scope.get("year_end")) is int and scope["year_start"]>scope["year_end"])


def _archive_match(base,key,scope):
    row=(getattr(base,"q",{}) or {}).get(key) or {}
    if row.get("source_type")!="past_exam" or not (card:=source_card(base,key)) or not card.get("page"):return False
    c=card["collection"]
    if "collections" in scope and c not in scope["collections"]:return False
    y=_YEAR.search(str(row.get("exam_id") or row.get("year") or key))
    if "year_start" in scope and (y is None or int(y[0])<scope["year_start"]):return False
    if "year_end" in scope and (y is None or int(y[0])>scope["year_end"]):return False
    if "chapter" in scope:
        nn=getattr(base,"n",{}) or {}
        tags=unique(t for r in ("main","methods","alternatives","prerequisites","related","inferred_methods","printed_alternatives") for t in row.get(r,[]))
        if row.get("chapter")!=scope["chapter"] and not any(nn.get(k,{}).get("c")==scope["chapter"] for k in tags):return False
    return True


def _norm_owner(d):
    key=d.get("owner_id") or d.get("source_id")
    if key:return key
    k=d.get("id")
    return k.split("::",1)[0] if isinstance(k,str) else None


def _counts(base,keys):
    by=[(getattr(base,"q",{}) or {}).get(k,{}) for k in unique(keys)]
    groups={str(row.get("group") or row.get("group_id") or row.get("href")) for row in by}
    return {"questions":len(by),"papers":len({row.get("exam_id") for row in by if row.get("exam_id")}),
            "unique_groups":len(groups)}


def _group_notes(scope):
    c=scope.get("collections")
    title="、".join(_SCOPE_LABEL[k] for k in c) if c is not None else "全部本机收录卷"
    if c is not None and not c:title="没有符合所选卷型的试卷"
    a,b=scope.get("year_start"),scope.get("year_end")
    timing=(f"，{a}–{b+1} 学年" if a==b and a else f"，学年起始 {a or '不限'} 至 {b or '不限'}" if a or b else "")
    return title+timing+(f"，限定第{scope['chapter']}章" if scope.get("chapter") else "")


@dataclass
class TurnContext:
    question:str
    ids:tuple[str,...]=()
    selection_ids:tuple[str,...]=()
    history_ids:tuple[str,...]=()
    reader_section:str|None=None
    hint:bool=False
    selected_text:str=""
    allowed_exact:set=field(default_factory=set)
    exact_now:tuple[str,...]=()
    scope:dict=field(default_factory=dict)
    chapter_address:int|None=None
    section_address:str|None=None
    whole:bool=False


class KnowledgeTools:
    def __init__(self,corpus,ctx,use_models=True):
        self.corpus=corpus;self.base=getattr(corpus,"base",corpus);self.ctx=ctx
        self.use_models=use_models
        cands=list(ctx.ids)+list(ctx.selection_ids)
        for x in list(cands):
            if not source_card(self.base,x):
                r=self._resolve_ref(x)
                if r:cands.append(r)
        typed=self._addresses_in_question(ctx.question)
        for k in typed:
            # If the prompt supplies a child while a selection/panel supplies the parent, take the exact child.
            if re.search(r"-s\d{1,3}$",k):
                cands=[x for x in cands if x!=k.rsplit("-s",1)[0]]
        ctx.exact_now=tuple(unique(x for x in [*typed,*cands] if source_card(self.base,x))[:8])
        ctx.allowed_exact.update([*ctx.exact_now,*(x for x in ctx.history_ids if source_card(self.base,x))])
        ctx.scope=_direct_constraints(ctx.question)
        from .paper_scope import inferred_year
        year=inferred_year(ctx.question,getattr(self.base,"q",{}),ctx.scope.get("collections"))
        if year and not any(k in ctx.scope for k in ("year_start","year_end")):
            ctx.scope.update(year_start=year,year_end=year)
        ctx.chapter_address=_chapter_address(ctx.question,ctx.reader_section,self.base)

    def _addresses_in_question(self,question):
        out=[]; leaf_requested=False
        b=getattr(self.base,"exact_ids",None)
        if b:
            r=b(question)
            if r:out.extend(r[0])
        try:
            from scripts.qa_v2_tex_corpus import normalize_book_ref
            # A structural abbreviated number at the start of a turn needs a real reader section.
            if self.ctx.reader_section:
                short=re.match(r"^\s*(\d{1,3}\s*[（(]\s*\d{1,3}\s*[）)])(?=\s|[，,。:：、？?]|$)",question)
                if short:
                    leaf_requested=True
                    sign=normalize_book_ref(short[1],self.ctx.reader_section)
                    if isinstance(sign,str):out.append(sign)
            # Extract literal addresses from prose before using the project's exact normalizer.
            for m in re.finditer(r"(?:习题\s*\d+\s*[-－–]\s*\d+\s*|总习题\s*[一二三四五六七八九十\d]+\s*)?"
                                  r"第\s*[一二三四五六七八九十\d]+\s*题\s*(?:的\s*)?(?:第\s*)?"
                                  r"(?:[（(]\s*[一二三四五六七八九十\d]+\s*[）)]\s*(?:小问|小题|问)?|[一二三四五六七八九十\d]+\s*(?:小问|小题|问))",
                                  question):
                leaf_requested=True
                n=normalize_book_ref(m[0],self.ctx.reader_section)
                if isinstance(n,str):out.append(n)
        except ImportError:pass
        if re.search(r"(?:期中|期末|原卷|真题|试卷)",question):
            from .exam_address import resolve_exam_anchor
            v=resolve_exam_anchor(self.base,question,(),{})
            if v.get("status")=="exact":out.append(v["id"])
        lookup=getattr(self.corpus,"book_address",None)
        targeted=lookup(question,self.ctx.reader_section) if lookup else None
        if targeted and targeted[0] is None:return []
        if targeted and source_card(self.base,targeted[0]):
            # The actual printed leaf or explicitly qualified parent is authoritative.
            return [targeted[0]]
        parts=unique(k for k in out if source_card(self.base,k))
        if leaf_requested:
            parts=[k for k in parts if not re.fullmatch(r"(?:xiti[0-9-]+|zongxiti[0-9]+)#(?:q|exam)-\d+",k)]
        parents={x.rsplit("-s",1)[0] for x in parts if re.search(r"-s\d{1,3}$",x)}
        return [x for x in parts if x not in parents]

    def _resolve_ref(self,ref):
        if source_card(self.base,ref):return ref
        resolve=getattr(self.corpus,"resolve_exact",None)
        if resolve:
            choices=resolve(ref,reader_section=self.ctx.reader_section)
            if len(choices)==1 and source_card(self.base,choices[0]):return choices[0]
        try:
            from scripts.qa_v2_tex_corpus import normalize_book_ref
            key=normalize_book_ref(ref,self.ctx.reader_section)
            if isinstance(key,str) and source_card(self.base,key):return key
        except ImportError:pass
        a=self._addresses_in_question(ref)
        return a[0] if len(a)==1 else None

    def _raw_item(self,k,include=True):
        ready=self.corpus.get_item(k,include_solution=include)
        return ready if isinstance(ready,dict) else {}

    def _pieces(self,item,k,slot,*,required=False,order=0):
        if not isinstance(item,dict):return []
        out=[]
        owners=getattr(self.corpus,"owners",{}) or {}
        leaf=owners.get(k,{})
        parent=leaf.get("parent_id") or (getattr(self.base,"q",{}) or {}).get(k,{}).get("parent_id")
        common=(owners.get(parent,{}) or {}).get("common_prompt") if parent else None
        if common and source_card(self.base,parent):
            p=local_passage(self.base,{"id":k+"::common_stem_condition","source_id":k,"owner_id":k,
                     "kind":"stem","role":"同一大题的共用题干","source_ids":[k,parent],"text":common},
                     slot,required=required,order=order-1)
            if p:out.append(p)
        chunks=rows(item.get("chunks") or item.get("evidence") or item.get("passages") or [])
        shared=item.get("solution_ref") or item.get("solution_owner_id") or item.get("shared_solution_ref")
        children=set((item.get("record") or {}).get("children") or [])
        children.update((owners.get(k) or {}).get("children") or [])
        for i,c in enumerate(chunks):
            typ=c.get("kind") or c.get("role")
            if typ in _ALIASES:typ=_ALIASES[typ]
            if self.ctx.hint and typ not in HINT_KINDS:continue
            owner=_norm_owner(c) or k
            related=list(c.get("source_ids") or [])
            role=c.get("role")
            if owner!=k:
                # A requested parent may include canonical individual children; a requested leaf never inherits their siblings.
                if owner in children and source_card(self.base,owner):
                    role=role or ("属于该小问的原解" if typ in {"solution","method"} else "属于该小问的教材材料")
                elif owner==shared and typ in {"solution","method"} and source_card(self.base,owner):
                    role="教材明确引用的共用解析"
                else:continue
            z={**c,"kind":typ,"source_id":owner,"owner_id":owner,"source_ids":unique([owner,k,*related])}
            if role:z["role"]=role
            p=local_passage(self.base,z,slot,required=required,order=order+i)
            if p:out.append(p)
        if not self.ctx.hint:
            for i,c in enumerate(rows(item.get("supporting_chunks"))[:5]):
                owner=_norm_owner(c)
                if not owner or owner==k or not source_card(self.base,owner):continue
                normalized={**c,"source_id":owner,"owner_id":owner,"role":"书中另题的参考解法，非当前小问原解析"}
                p=local_passage(self.base,normalized,"D",order=order+30+i)
                if p:out.append(p)
        if chunks:return out
        fields=(("statement","stem"),("stem","stem"),("solution","solution"),("original_solution","solution"),
                ("alternatives","alternative"),("answers","answer"),("editor_notes","editor_note"),("notices","notice"),
                ("conclusion","conclusion"),("definition","definition"))
        for key,typ in fields:
            if any(p.kind==typ for p in out) or self.ctx.hint and typ not in HINT_KINDS:continue
            v=item.get(key)
            if not v:continue
            values=v if isinstance(v,(list,tuple)) else [v]
            for i,x in enumerate(values):
                info=x if isinstance(x,dict) else {"text":x} if isinstance(x,str) else {}
                p=local_passage(self.base,{"id":k+"::"+typ+"::"+str(i+1),"source_id":k,"kind":typ,**info},
                                slot,required=required,order=order+i)
                if p:out.append(p)
        return out

    def dispatch(self,name,args):
        try:
            v=validate_args(name,args)
        except ArgumentError as e:
            return {"status":"invalid_arguments","reason":str(e),"hint":"Use the documented parameters and a valid request."}
        if not hasattr(self,name):return {"status":"invalid_arguments"}
        choices={}
        if name in {"get_exam_stats","search_exams","get_chapter_outline"}:
            if self.ctx.scope.get("year_start") and self.ctx.scope.get("year_start")==self.ctx.scope.get("year_end"):
                for field in ("year_start","year_end"):v[field]=self.ctx.scope[field]
            # Do not silently relax an explicit year, including a single-sided range.
            if not any(k in self.ctx.scope for k in ("year_start","year_end")) and not re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)",self.ctx.question):
                # A first-turn chapter review must not silently lose earlier papers
                # because the model invented a plausible-looking year range.
                chapter_review=(self.ctx.chapter_address is not None and not self.ctx.history_ids
                    and not self.ctx.selected_text and not self.ctx.exact_now
                    and not re.search(r"(?:[几数近今去前明这\d一二三四五六七八九十]+)(?:学?年|届|期(?!中|末))|最近|最新|最早|此前|之前|之后|以来|同一批|沿用|刚才",self.ctx.question))
                reversed_range=v.get("year_start",1900)>v.get("year_end",2100)
                for field,placeholder in (("year_start",lambda y:y<=1980 or y==2100),("year_end",lambda y:y>=2099 or y==1900)):
                    if field in v and (placeholder(v[field]) or (chapter_review and not reversed_range)):
                        choices["omitted_"+field]=v.pop(field)
        if self.ctx.section_address and name=="get_chapter_outline":
            v["section"]=self.ctx.section_address
        if name=="get_exam_stats":
            chapter=self.ctx.chapter_address
            if chapter is None and "chapter" in v:
                choices["omitted_inferred_chapter"]=v.pop("chapter")
            if chapter is not None:v["chapter"]=chapter
        if self.ctx.chapter_address and (name=="get_chapter_outline" or "chapter" in v and name=="search_exams"):
            if v.get("chapter")!=self.ctx.chapter_address:
                choices["chapter_from_verified_address"]=self.ctx.chapter_address
                v["chapter"]=self.ctx.chapter_address
        if name=="get_chapter_outline" and (section:=v.get("section")):
            r=(getattr(self.base,"sources",{}) or {}).get("section:"+section)
            if not r or r.get("chapter")!=v["chapter"]:
                choices["omitted_incompatible_section"]=True
                v.pop("section",None)
        try:
            o=getattr(self,name)(**v)
            fields={k:v[k] for k in ("chapter","section","collections","exam_collections","year_start","year_end","with_exams","include_solution","top_k") if k in v}
            if "query" in v:fields["query_characters"]=len(v["query"])
            if "id_or_ref" in v:
                actual=self._resolve_ref(v["id_or_ref"])
                fields["confirmed_source_id"]=actual if actual in self.ctx.allowed_exact else None
            return {**o,"applied_arguments":fields,**({"selector_adjustments":choices} if choices else {})}
        except ProviderError as exc:
            return {"status":"provider_unavailable","reason":exc.code,
                    "hint":"The live lookup did not finish; retry only if the remaining budget permits."}

    def get_exact_item(self,id_or_ref,include_solution=True):
        key=self._resolve_ref(id_or_ref)
        if not key or key not in self.ctx.allowed_exact:
            return {"status":"not_found_use_search","hint":"未指定唯一已核题号；改用 search_exams 或 search_textbook 找例，不要求用户先知道题号。"}
        card=source_card(self.base,key)
        if card.get("page") and not _archive_match(self.base,key,self.ctx.scope):
            return {"status":"not_found_use_search","hint":"已知原卷不在本轮指定范围；请在范围内 search_exams，不自动换卷。"}
        enable=include_solution and not self.ctx.hint
        lookup=getattr(self.corpus,"book_address",None)
        part=lookup(id_or_ref,self.ctx.reader_section) if lookup else None
        if lookup and (not part or not part[1]):part=lookup(self.ctx.question,self.ctx.reader_section)
        if part and part[0]==key and part[1]:
            from .book_topics import excerpt_part
            item=excerpt_part(self._raw_item(key,False),part[1],enable)
        else:item=self._raw_item(key,enable)
        if not item or item.get("status") not in (None,"ok"):
            return {"status":"not_found_use_search","hint":"未读到精确题正文；仍可按本轮目标搜索。"}
        evidence_slot="A" if card else "B"
        p=self._pieces(item,key,evidence_slot,required=True)
        facts=[{"kind":"location","id":key,"title":card["title"],"page":card.get("page"),
                "role":item.get("solution_status") or item.get("archive_solution_status"),
                "has_worked_solution":any(a.kind=="solution" for a in p)}]
        from .book_topics import section_fact
        book_context=section_fact((getattr(self.base,"q",{}) or {}).get(key),getattr(self.base,"n",{}) or {})
        if book_context:facts.append(book_context)
        if item.get("printed_part"):facts.append({"kind":"printed_book_part","source_id":key,**item["printed_part"]})
        if enable and card.get("pdf_physical_page"):
            row=getattr(self.base,"q",{}).get(key,{})
            actual=[x for x in row.get("inline_answers") or [] if isinstance(x,str) and re.fullmatch(r"[A-D]",x.strip(),re.I)]
            if len(set(actual))==1:facts[0]["printed_choice"]=actual[0].upper()
        graph={}
        if key in getattr(self.base,"q",{}):
            # Navigation only. Never inject related solutions into the answer or a hint.
            links=self.get_graph_neighbors(key,rel_types=["main","prerequisites","section_topics","book_section"] if self.ctx.hint else
                                            ["main","methods","prerequisites","warnings","alternatives","related","section_topics","book_section","printed_part_topics"],hops=1)
            graph={k:links[k] for k in ("paths","edge_map") if k in links}
        return {"status":"ok","passages":p,"facts":facts,"sources":[card],"required_slots":[evidence_slot],**graph}

    def _containing_question(self,key,matches,order):
        """Read a real parent stem only when its authored aggregate includes this exact proof."""
        if self.ctx.hint or not any(p.kind in {"solution","method"} and p.source_id==key for p in matches):
            return None
        data=(getattr(self.base,"q",{}) or {}).get(key,{})
        parent=data.get("parent_id")
        if not parent or not source_card(self.base,parent):
            return None
        container=self._raw_item(parent,True)
        actual={p.id for p in matches if p.kind in {"solution","method"} and p.source_id==key}
        content=rows(container.get("chunks"))
        if not any(p.get("id") in actual and _norm_owner(p)==key for p in content):
            return None
        own=next((p for p in content if p.get("kind")=="stem" and _norm_owner(p)==parent and p.get("text")),None)
        if not own:
            return None
        v={**own,"owner_id":parent,"source_id":parent,"source_ids":[parent,key],
           "role":"原书母题题干；实际所用解析对应指定小问"}
        return local_passage(self.base,v,"D",order=order)

    def _search(self,query,domain,scope,top_k,**kw):
        if _stop(scope):return {"status":"invalid_scope","warnings":[_group_notes(scope)],"hint":"卷型或学年与本轮要求不相容。"}
        active=dict(scope)
        info=self.corpus.search(query,domain=domain,top_k=top_k,use_models=self.use_models,include_solution=not self.ctx.hint,
                                include_candidates=True,selected_text=self.ctx.selected_text,
                                source_ids=self.ctx.exact_now,coverage_policy="classic",
                                **{k:v for k,v in _bounds(active).items() if v is not None},**kw)
        if not isinstance(info,dict):return {"status":"no_results","hint":"No such verified material."}
        if info.get("status") in {"invalid_scope","invalid_query","empty_scope","invalid_kinds","empty_query","selection_limit","ambiguous","not_found"}:
            return {"status":info["status"],"hint":"检查卷型、学年、章节及检索条件，不要把失败当成零次。",
                    "candidates":info.get("candidates",[])[:8]}
        items=rows(info.get("results") or info.get("hits") or info.get("evidence"))
        verified=[]
        for x in items:
            key=_norm_owner(x)
            if not source_card(self.base,key):continue
            if domain=="exam" and not _archive_match(self.base,key,active):continue
            if domain=="textbook" and source_card(self.base,key).get("page"):continue
            verified.append((key,x))
        refs=unique(k for k,x in verified)
        self.ctx.allowed_exact.update(refs)
        passages=[];seen=set()
        def add(seq):
            for z in seq:
                if z and z.stable not in seen:seen.add(z.stable);passages.append(z)
        # Early results must reserve paired original sources, even if the highest reranked hit was one line of an answer.
        cap=3 if domain=="exam" else 2
        book_refs=[k for k in refs if getattr(self.base,"q",{}).get(k,{}).get("source_type")=="textbook_exercise"]
        for i,k in enumerate((refs if domain=="exam" else book_refs)[:cap]):
            part=self._pieces(self._raw_item(k,not self.ctx.hint),k,"C" if domain=="exam" else "A",order=i*8)
            stem=[x for x in part if x.kind=="stem"][:2]
            sol=[x for x in part if x.kind=="solution"][:3]
            short=[x for x in part if x.kind=="answer"][:1] if not sol else []
            add([*stem,*sol,*short])
            if domain=="textbook":
                attached=self._containing_question(k,part,i)
                if attached:add([attached])
        for i,(key,x) in enumerate(verified):
            kind=x.get("kind") or x.get("type")
            if kind in _ALIASES:kind=_ALIASES[kind]
            if self.ctx.hint and kind not in HINT_KINDS:continue
            add([local_passage(self.base,{**x,"kind":kind,"owner_id":key},"C" if domain=="exam" else None,order=12+i)])
        # Preserve a high-ranking distinct concept/condition as an eligible slot, even when top eight are verbatim duplicates.
        candidate_rows=rows(info.get("candidate_rows"))
        if domain=="textbook":
            for wanted,slot in (({"definition","conclusion","term"},"B"),({"notice"},"D")):
                if any(p.slot==slot for p in passages):continue
                x=next((c for c in candidate_rows if c.get("kind") in wanted and source_card(self.base,_norm_owner(c))),None)
                if x and not self.ctx.hint:
                    add([local_passage(self.base,x,slot,order=22)])
        trace=info.get("trace") if isinstance(info.get("trace"),dict) else {}
        return {"status":"ok" if passages else "no_results","passages":passages,"sources":[source_card(self.base,k) for k in refs[:18]],
                "paths":info.get("paths") or [],"edge_map":info.get("edge_map") or {},"retrieval":trace,
                "required_slots":["C"] if domain=="exam" else [],
                "warnings":[_group_notes(scope)] if domain=="exam" else [],
                "hint":"换词、加条件或打开可靠来源补足题干与同题原解。" if not passages else None}

    def search_textbook(self,query,chapter=None,kinds=None,top_k=8):
        return self._search(query,"textbook",{"chapter":chapter} if chapter else {},top_k,
                            **({"kinds":kinds} if kinds is not None else {}))

    def search_exams(self,query,collections=None,year_start=None,year_end=None,chapter=None,top_k=8):
        scope=_intersect(self.ctx.scope,{"collections":collections,"year_start":year_start,"year_end":year_end,"chapter":chapter})
        return self._search(query,"exam",scope,top_k)

    def _stat_target(self,target):
        nodes=getattr(self.base,"n",{}) or {}
        if target in nodes:return target
        initial=_text(target).replace(" ","")
        if not initial:return None
        hits=[]
        for key,v in nodes.items():
            names=[v.get("n") or "",*(v.get("a") or ())]
            if initial in {_text(z).replace(" ","") for z in names} and initial:hits.append(key)
        if len(hits)==1:return hits[0]
        a=self._resolve_ref(target)
        return a if a in nodes else None

    def get_exam_stats(self,target,collections=None,year_start=None,year_end=None,chapter=None):
        scope=_intersect(self.ctx.scope,{"collections":collections,"year_start":year_start,"year_end":year_end,"chapter":chapter})
        authority=getattr(self.corpus,"exam_stats",None)
        if authority:
            measured=authority(target,**{k:v for k,v in _bounds(scope).items() if v is not None})
            if not isinstance(measured,dict) or measured.get("status")!="ok":
                reason=measured.get("status","error") if isinstance(measured,dict) else "error"
                candidates=[{"id":x["id"],"title":x.get("title","")} for x in (measured.get("candidates",[]) if isinstance(measured,dict) else [])
                            if x.get("id") in self.base.n][:8]
                return {"status":reason,"candidates":candidates,"warnings":[_group_notes(scope)],
                        "hint":{"invalid_scope":"学年或卷型范围无效。未指定年份时省略起止年份。",
                                "ambiguous":"请从已核候选里确定知识点，无法区分时询问用户。",
                                "not_found":"请核对知识点 ID 或查询教材。若已选定对象，用原 ID。"
                                }.get(reason,"统计未完成，不能记作零次。")}
            node=measured.get("target") or {}
            counted={"kind":"exam_statistics",**measured,"term_id":node.get("id"),"title":node.get("title") or target,
                     "scope":scope,"scope_text":_group_notes(scope)}
            picks=[]
            # Linked concepts keep their own results and distinct counts; never add them to the supplement's direct count.
            for box in [counted,*rows(counted.get("linked_topics"))[:3]]:
                rr=box.get("roles") or {}
                for role in ("main","reviewed_methods","printed_alternatives","methods","possible_alternatives"):
                    candidates=[x for x in rows((rr.get(role) or {}).get("items")) if "id" in x and
                            x.get("example_suitable",True) and _archive_match(self.base,x["id"],scope)]
                    if role in ("methods","reviewed_methods"):
                        direct={x["id"] for x in rows((rr.get("main") or {}).get("items"))}
                        candidates.sort(key=lambda x:x["id"] in direct)
                    for x in candidates:
                        if x["id"] not in picks:
                            picks.append(x["id"]);break
            chosen=unique(picks)[:5];out=[]
            for idx,k in enumerate(chosen):
                out.extend(self._pieces(self._raw_item(k,not self.ctx.hint),k,"C",order=idx*8)[:4])
            self.ctx.allowed_exact.update(chosen)
            return {"status":"ok","facts":[counted],"passages":out,
                    "sources":[source_card(self.base,k) for k in chosen],"warnings":[_group_notes(scope)]}
        term=self._stat_target(target)
        # Completeness is role-specific. Similar hits returned by search can never enter this scan.
        src=getattr(self.base,"q",{}) or {}
        all_keys=[k for k in src if _archive_match(self.base,k,{x:v for x,v in scope.items() if x!="chapter"})]
        keys=[k for k in all_keys if _archive_match(self.base,k,scope)]
        if not term:
            return {"status":"no_verified_target","hint":"先定位知识点或补充结论；同类搜索结果不等同考频。",
                    "warnings":[_group_notes(scope)]}
        report={}
        for role in ROLE_NAMES:
            hits=[k for k in keys if role!="similar" and term in src[k].get(role,[])]
            report[role]={**_counts(self.base,hits),"items":[source_card(self.base,k) for k in hits],
                          **({"counted":False,"purpose":"检索候选不计入考频"} if role=="similar" else {"counted":True})}
        title=(source_card(self.base,term) or {}).get("title") or target
        fact={"kind":"exam_statistics","term_id":term,"title":title,"scope":scope,"scope_text":_group_notes(scope),
              "denominator":_counts(self.base,all_keys),"roles":report,"basis":"canonical_index_role"}
        p=[];used=[]
        for role in ("main","reviewed_methods","methods","alternatives"):
            for card in (report.get(role) or {}).get("items",[])[:2]:
                k=card["id"]
                if k not in used:
                    used.append(k)
                    p.extend(self._pieces(self._raw_item(k,not self.ctx.hint),k,"C",order=len(used)*8)[:4])
        self.ctx.allowed_exact.update(used)
        return {"status":"ok","facts":[fact],"passages":p,"sources":[source_card(self.base,k) for k in used],
                "warnings":[_group_notes(scope)]}

    def get_chapter_outline(self,chapter,section=None,exam_collections=None,year_start=None,year_end=None,with_exams=True):
        scope=_intersect(self.ctx.scope,{"collections":exam_collections,"year_start":year_start,
                                        "year_end":year_end,"chapter":chapter})
        b=self.base;src=getattr(b,"sources",{}) or {}; nn=getattr(b,"n",{}) or {}; qb=getattr(b,"q",{}) or {}
        if section is not None and (not _SECTION.fullmatch(section) or not source_card(b,"section:"+section)):
            return {"status":"no_results","hint":"这一节未找到明确教材锚点。"}
        sections=[]
        for k,row in src.items():
            if not k.startswith("section:xiti") or not _SECTION.fullmatch(k.removeprefix("section:")) or row.get("chapter")!=chapter:
                continue
            slug=k.removeprefix("section:")
            if section and section!=slug:continue
            topics=unique(x for key,z in qb.items() if z.get("source_type")=="textbook_exercise" and z.get("section")==slug
                          for x in z.get("main",[]) if x in nn and nn[x].get("c")==chapter)
            directory=(getattr(b,"book_topics",{}) or {}).get("sections",{}).get(slug,{})
            title_ids=unique([*directory.get("shared",()),*directory.get("facets",())])
            sections.append({"id":k,"title":row.get("title") or k,"href":row["href"],
                             "directory_topics":[{"id":x,"title":nn[x]["n"]} for x in title_ids if x in nn],
                             "concepts":[{"id":x,"title":nn[x].get("n") or x} for x in unique([*title_ids,*topics]) if x in nn]})
        sections.sort(key=lambda x:int(x["id"].rsplit("-",1)[1]))
        if not sections:return {"status":"no_results","hint":"没找到该章/节的教材骨架。"}
        # Scope and chapter labels are independent of the visible prose. Show actual archive diversity, not templated labels.
        direct=defaultdict(list)
        used_topics=unique(z["id"] for s in sections for z in s["concepts"])
        if with_exams and not _stop(scope):
            for k,q in qb.items():
                if not _archive_match(b,k,scope):continue
                for t in q.get("main",[]):
                    if t in used_topics:direct[t].append(k)
        chosen=[];papers=set()
        # Look for the actual theorem in the printed proof, including problems
        # whose main topic is from another chapter.
        if (with_exams and chapter==3 and section in (None,"xiti3-1") and not _stop(scope)
                and (section or not re.search("泰勒|渐近线|单调性|洛必达|凹凸|曲率|极值",self.ctx.question))):
            proof_sets=defaultdict(list)
            for semester in ("midterm","final"):
                for concept,pattern in (("C0301",r"罗尔|罗耳|Rolle"),("C0302",r"拉格朗日|Lagrange")):
                    pool=[k for k,row in qb.items() if semester in k
                       and concept in row.get("main",[])+row.get("methods",[])
                       and re.search(r"证[明：:]|求证",row.get("stem",""))
                       and re.search(pattern,row.get("solution_excerpt") or "",re.I)
                       and _archive_match(b,k,scope)]
                    if pool:
                        proof_sets[concept].append(min(pool,key=lambda k:(concept not in qb[k]["main"],len(qb[k]["stem"]))))
            for i,pool in enumerate(proof_sets.values()):
                chosen.extend(pool if section else [pool[i%len(pool)]])
            chosen=unique(chosen)
            papers.update(qb[k].get("exam_id") for k in chosen)
        # For named concepts, prioritize one distinct printed problem per requested topic.
        # A title in the stem is stronger evidence than a broad chapter tag.
        text=self.ctx.question
        requested={}
        for term,n in nn.items():
            if n.get("c")!=chapter or (section and term not in used_topics):continue
            for name in [n.get("n",""),*n.get("a",[])]:
                label=re.sub(r"(?:微分)?中值定理$|定理$|公式$|法$","",name)
                if len(label)>=2 and label in text:
                    requested.setdefault(label,[]).append(term)
        for label in sorted(requested if with_exams else {},key=lambda x:(text.find(x),-len(x))):
            if len(chosen)>=5:break
            pool=[k for k,q in qb.items() if k not in chosen and _archive_match(b,k,scope)
                  and (label in q.get("stem","") or set(q.get("main",[]))&set(requested[label]))]
            if not pool:continue
            def priority(k):
                q=qb[k];stem=q.get("stem","")
                return (label in stem,bool(set(q.get("main",[]))&set(requested[label])),
                        bool(q.get("solution_excerpt")),float(q["points"]) if re.fullmatch(r"\d+(?:\.\d+)?",str(q.get("points"))) else 0,k)
            k=max(pool,key=priority)
            chosen.append(k);papers.add(qb[k].get("exam_id"))
        for s in sections:
            if chapter==3 and not section and chosen and s["id"]=="section:xiti3-1":continue
            if len(chosen)>=5:break
            picks=unique(k for t in s["concepts"] for k in direct.get(t["id"],[]))
            picks.sort(key=lambda k:(qb[k].get("exam_id") in papers,-int(str(qb[k].get("year","1900"))[:4]) if str(qb[k].get("year","")).startswith(("19","20")) else 0,k))
            for k in picks:
                if k in chosen:continue
                chosen.append(k);papers.add(qb[k].get("exam_id"));break
            if len(chosen)>=5:break
        p=[]
        for n,k in enumerate(chosen):
            avail=self._pieces(self._raw_item(k,not self.ctx.hint),k,"C",order=n*10)
            p.extend([x for x in avail if x.kind=="stem"][:1]+[x for x in avail if x.kind=="solution"][:2])
        self.ctx.allowed_exact.update(chosen)
        fact={"kind":"chapter_outline","chapter":chapter,"section":section,"sections":sections,
              "scope":scope,"scope_text":_group_notes(scope),"representative_ids":chosen}
        if chapter==3 and section in (None,"xiti3-1") and chosen:
            fact["instruction"]="结合真题讲罗尔与拉格朗日中值定理证明，分别指出从什么条件起手。只在有证据的卷型中举例。整章提问还要覆盖其他各节。"
        return {"status":"ok","facts":[fact],"passages":p,"sources":[source_card(b,k) for k in [*[x["id"] for x in sections],*chosen]],
                "required_slots":["C"] if with_exams and chosen else [],
                "warnings":[_group_notes(scope)] if with_exams else []}

    def get_graph_neighbors(self,node_id,rel_types=None,hops=1):
        key=self._resolve_ref(node_id)
        base=self.base; adj=getattr(base,"adj",{}) or {}; em=getattr(base,"edge_map",{}) or {}
        if not key or not source_card(base,key) or not getattr(base,"valid",lambda x:False)(key):
            return {"status":"no_results","hint":"先找真实知识点 ID，再查有向关联。"}
        all_paths=[];out={};todo=deque([((key,),(),())])
        while todo and len(all_paths)<12:
            ns,es,ds=todo.popleft()
            if len(es)>=hops:continue
            for eid in sorted(adj.get(ns[-1],[]),key=lambda e:(1 if (em.get(e) or {}).get("type") in {"section","printed_part"} else 0,e)):
                r=em.get(eid) or {}
                if not rel_types and r and r.get("role")=="book_section":continue
                if not r or (rel_types and not set(rel_types)&{r.get("type"),r.get("relation"),r.get("role")}):continue
                a,b=r.get("a"),r.get("b"); last=ns[-1]
                direction=1 if a==last else -1 if b==last else 0
                next_=b if direction==1 else a
                if direction==0 or next_ in ns or not source_card(base,next_):continue
                nodes,edges,dirs=(*ns,next_),(*es,eid),(*ds,direction)
                refs=[k for k in r.get("source_ids",r.get("refs",[])) if source_card(base,k)]
                all_paths.append({"id":"qa-path-"+"-".join(edges),"nodes":list(nodes),"edges":list(edges),
                                  "directions":list(dirs),"source_ids":refs,"cited":False,"cited_edge_ids":[]})
                out[eid]={**r,"id":eid,"a":a,"b":b,"type":r.get("type"),"rel":r.get("relation"),
                          "refs":refs,"why":r.get("explanation",""),"condition":r.get("condition","")}
                if len(all_paths)>=12:break
                todo.append((nodes,edges,dirs))
        facts=[{"kind":"graph_relationships","node_id":key,
               "relations":[{"from":d["a"],"to":d["b"],"type":d["rel"],"condition":d["condition"],"source_ids":d["refs"]}
                            for d in list(out.values())[:12]]}]
        return {"status":"ok" if all_paths else "no_results","facts":facts,
                "sources":[source_card(base,x) for x in unique(v for z in all_paths for v in z["source_ids"] if source_card(base,v))],
                "paths":all_paths,"edge_map":out}

