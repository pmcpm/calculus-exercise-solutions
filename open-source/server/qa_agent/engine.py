"""Single-turn agent (6 read-only tools, native SSE, at most 2 repairs, default no reviewer)."""
from __future__ import annotations

from dataclasses import dataclass,field
import json
import re
from time import monotonic
from uuid import uuid4

from .evidence import Bundle, normalize_markdown, present, rows, source_card, unique
from .prompts import ANSWER,JSON_PLANNER,REVIEW,TEACHER,TOOLS
from .provider import ProviderError
from .schema import CONTRACT,SCHEMAS,TOOL_SPECS,ArgumentError,unwrap_json,validate_args
from .tools import KnowledgeTools,TurnContext
from . import study_routes as study,exam_topics

MAX_TOOL_ROUNDS=3        # first round plus at most 2 targeted rereads
MAX_TOOLS=8
_MAX_NEW_TOKENS=3600
_BAD={"no_results","not_found_use_search","invalid_arguments","no_verified_target","provider_unavailable","error"}
_HINT_LIMIT=re.compile(r"(?:别|不要|无需|不可).{0,10}(?:剧透|最终(?:结果|答案|数值)|最后(?:结果|答案|得数)|积分值|把整题做完|算到最后)|(?:只|仅).{0,8}(?:要提示|列(?:界限|上下限)|说第一步)")
_KNOWN_FOLLOWUP=re.compile(r"同(?:一[个道]?)?(?:小问|道题)|(?:刚才|前面|上面|上一轮|上一个|前一个)(?:的|那|这)?(?:个小问|个问题|道题|一问|题)|(?:承接|接着)(?:刚才|前面|上面)(?:那[道个])?(?:题|问)")
_LOCATION=re.compile(r"(?:页码|第几页|在哪(?:一)?页|原卷链接|打开原卷)")
_NUM_PAGE=re.compile(r"(?:原卷\s*(?:PDF)?\s*(?:物理)?(?:页码\s*(?:是|为)?)?|合订\s*PDF\s*)第\s*(?:\\\()?(\d{1,4})(?:\\\))?\s*页",re.I)
_APP_NAME="apinebula"


def _encode(d):return json.dumps(d,ensure_ascii=False,separators=(",",":"))
def _uptime(start):return round(1000*(monotonic()-start))
def _problem(err):
    return str(getattr(err,"code","provider_error"))[:64]


def _markdown_scope(f):
    # Facts sent to the model are structured and bounded. Full verified count lists stay in the API response.
    typ=f.get("kind")
    if typ=="exam_statistics":
        def short_roles(roles):
            return {k:{**{a:v for a,v in q.items() if a in {"questions","papers","unique_groups","occurrences","groups","counted","counted_as_main"}},
                      "examples":[{z:v for z,v in y.items() if z in {"id","title","page","pdf_physical_page","collection","step"}}
                                  for y in rows(q.get("items"))[:2]]}
                    for k,q in (roles or {}).items() if isinstance(q,dict)}
        return {**{k:v for k,v in f.items() if k not in {"roles","linked_topics","method_unverified","related_only","similar","scope_papers"}},
            "roles":short_roles(f.get("roles")),
            "linked_topics":[{**{k:v for k,v in z.items() if k in {"id","title","merged_into_target","edge_id"}},
                  "roles":short_roles(z.get("roles"))} for z in rows(f.get("linked_topics"))[:3]]}
    if typ=="chapter_outline":
        return {**f,"sections":[{**x,"concepts":rows(x.get("concepts"))[:9]} for x in rows(f.get("sections"))[:12]]}
    return f


def _stat_line(f,packet=None,question=""):
    """Render the same role counts as the API; supplementary topics have their own line."""
    def group(box,kind):return (box.get("roles",{}).get(kind) or {})
    def count(box,kind):
        data=group(box,kind)
        return data.get("occurrences",data.get("questions",0))
    def describe(box):
        name=box.get("title","这项内容")
        main,methods,printed,optional=(count(box,role) for role in ("main","methods","printed_alternatives","possible_alternatives"))
        line=f"**{name}**：{main} 道题直接考查，{methods} 道题的原解析用到了它。"
        if printed:line+=f"另有 {printed} 道题在卷面另解中用了这个方法。"
        if optional:line+=f"{optional} 道题还可以换用这个方法。"
        refs=[];used=set();byid={}
        for l,p in (packet or {}).items():byid.setdefault(p.source_id,l)
        direct_ids={row.get("id") for row in group(box,"main").get("items",[])}
        for role in ("main","reviewed_methods","printed_alternatives","methods","possible_alternatives"):
            records=list(group(box,role).get("items",[]))
            if role in ("reviewed_methods","methods"):records.sort(key=lambda row:row.get("id") in direct_ids)
            for row in records:
                k=row.get("id")
                if k in byid and k not in used and row.get("example_suitable",True):
                    page=row.get("pdf_physical_page") or row.get("page")
                    loc=f"（原卷 PDF 第 {page} 页）" if page and re.search(r"标页|原卷页|页码|第几页|物理页|哪一页",question) else ""
                    prefix={"main":"直接考查可看","reviewed_methods":"在解题中用到可看","methods":"在解题中用到可看","printed_alternatives":"卷面另解可看","possible_alternatives":"可换解法的题有"}[role]
                    refs.append(prefix+str(row.get("title","原题"))+loc+f" [{byid[k]}]");used.add(k);break
            if len(refs)>=2:break
        if refs:line+=" "+"；".join(refs)+"。"
        return line
    answer="\n\n".join(describe(box) for box in [f,*rows(f.get("linked_topics"))[:2]])
    if re.search(r"分母|卷数|总(?:共)?[份卷题]|去重|题组|几套卷|多少套|多少份",question):
        d=f.get("denominator") or {}
        counts=(d.get("papers_in_scope",d.get("papers")),d.get("occurrences",d.get("questions")),d.get("groups",d.get("unique_groups")))
        if all(type(x) is int for x in counts):
            answer+=f"\n\n共 {counts[0]} 份试卷、{counts[1]} 道原卷题；重复收录的同一道题合并后为 {counts[2]} 组。"
    return answer


def _student_text(text):
    return text.replace("差商","函数增量与自变量增量的比值").replace("口径","范围").replace("标引","记录")


def _real_history(history):
    value=[]
    for it in history[-6:]:
        if not isinstance(it,dict) or not it.get("question"):continue
        value.append({"role":"user","content":it["question"]})
        if it.get("answer"):
            ids=unique([*it.get("ids",[]),*it.get("source_ids",[])])
            value.append({"role":"assistant","content":it["answer"]+
                          ("\n已核的原题或引用 ID："+", ".join(ids[:8]) if ids else "")})
    return value


def _current(q,base,bundle,notes=()):
    selections=[]
    for s in q.selections():
        # Preserve the whole current quote verbatim, with the canonical source rather than a user-supplied path.
        k=s.get("source_id")
        card=source_card(base,k)
        parts=s.get("blocks") or []
        if parts and not (s["text"]=="\n\n".join(z["text"] for z in parts)):
            # The full quote remains authoritative; line anchors identify its location without copying it twice.
            bit=[{j:v for j,v in x.items() if j!="text"} for x in parts]
        else:bit=[{j:v for j,v in x.items() if j!="text"} for x in parts]
        selections.append({"source_id":k if card else None,"title":card.get("title") if card else None,
                           "text":s["text"],"line_anchors":bit})
    return {"current_selection":selections,"question":q.question,
            "student_mode":"hint" if bundle.mode=="hint" else q.mode,
            "known_anchors":[k for k in q.ids if source_card(base,k)],"reader_section":getattr(bundle,"resolved_reader",q.reader_section),
            "checked_sources":bundle.prompt(),"checked_facts":[_markdown_scope(x) for x in bundle.facts[:9]],
            "missing_evidence_slots":bundle.missing_slots(),"local_tool_feedback":list(notes)[-5:]}


def _messages(q,base,bundle,history,notes=(),system_add=""):
    return [{"role":"system","content":TEACHER+"\n"+TOOLS+("\n"+system_add if system_add else "")},
            *_real_history(history),
            {"role":"user","content":_encode(_current(q,base,bundle,notes))}]


def _summarize(name,result):
    ps=result.get("passages") or []
    f=[_markdown_scope(x) for x in rows(result.get("facts"))][:2]
    return {"tool":name,"status":result.get("status") or "error","candidates":result.get("candidates",[])[:8],
            "evidence":[{"id":x.id,"source":x.source_id,"kind":x.kind,"slot":x.slot,
                         "role":x.role,"preview":x.text[:380]} for x in ps[:6]],
            "sources":[{k:r.get(k) for k in ("id","title","page","pdf_physical_page")}
                       for r in rows(result.get("sources"))[:8]],
            "facts":f,"hint":result.get("hint")}


def _call_wire(x,index):
    """Keep native OpenAI assistant/tool association; arguments are untrusted until dispatch."""
    name=x.get("name") if isinstance(x.get("name"),str) else ""
    args=x.get("arguments")
    if not isinstance(args,str):
        if isinstance(args,dict):args=_encode(args)
        else:args="{}"
    id=x.get("id")
    if not isinstance(id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,170}",id):id="local_"+str(index+1)
    return {"id":id,"type":"function","function":{"name":name,"arguments":args}}


@dataclass
class Budget:
    model:object
    ceiling:int
    metrics:list=field(default_factory=list)
    @property
    def left(self):return max(0,self.ceiling-len(self.metrics))

    def step(self,messages,stage,*,tools=None,maximum=3000,visible=None,cancel=None):
        if not self.left or not self.model:return {"text":"","calls":[],"status":"model_unavailable","done":{}}
        start=monotonic()
        mark={"stage":stage,"status":"started"}
        wire=next((d.get("content") for d in reversed(messages) if d.get("role")=="user"),None)
        try:input_info=json.loads(wire) if wire else {}
        except (TypeError,ValueError):input_info={}
        if isinstance(input_info,dict) and "current_selection" in input_info:
            v=rows(input_info["current_selection"])
            mark["outbound_selection"]={"characters":sum(len(d.get("text") or "") for d in v),
                  "source_ids":unique(z["source_id"] for z in v if z.get("source_id")),
                  "anchors":unique(b["anchor"] for z in v for b in rows(z.get("line_anchors")) if b.get("anchor"))}
        self.metrics.append(mark)
        text=[];calls=[];done={}
        try:
            from usage_runtime import stage_stream
            for evt in stage_stream(stage,self.model.stream,messages,tools=tools,tool_choice="auto" if tools else None,
                                         max_tokens=maximum,cancel=cancel):
                t=evt.get("type")
                if t=="text_delta" and isinstance(z:=evt.get("text"),str):
                    text.append(z)
                    if visible:visible(z)
                elif t=="tool_call":
                    calls.append(evt)
                elif t=="done":
                    done=evt
            stop=done.get("finish_reason")
            if calls and (done.get("partial") or stop in {"length","content_filter"}):
                calls=[]
            status="partial" if done.get("partial") or stop in {"length","content_filter"} else "ok"
            mark.update(status=status,finish_reason=stop,served_model=done.get("served_model"),
                        elapsed_ms=done.get("elapsed_ms",_uptime(start)),provider_ttft_ms=done.get("ttft_ms"),
                        first_tool_ms=done.get("first_tool_ms"),
                        usage={k:v for k,v in (done.get("usage") or {}).items() if type(v) is int})
        except ProviderError as exc:
            if exc.code in ("budget_exhausted","budget_storage","budget_busy","guest_quota","account_calls"):raise
            status=_problem(exc)
            mark.update(status=status,elapsed_ms=_uptime(start))
            calls=[]
        return {"text":"".join(text),"calls":calls,"status":status,"done":done}


class Run:
    def __init__(self,corpus,model,q,history,emit,cancel=None,use_retrieval_models=True):
        self.q=q;self.corpus=corpus;self.base=getattr(corpus,"base",corpus);self.model=model
        self.history=history;self.emit=emit;self.cancel=cancel
        self.started=monotonic();self.first=None;self.visible_count=0
        hint=q.mode=="hint" or bool(_HINT_LIMIT.search(q.question))
        ctx=TurnContext(q.question,tuple(q.ids),tuple(s["source_id"] for s in q.selections() if s.get("source_id")),
                        tuple(unique(v for h in history[-6:] for v in [*h.get("ids",[]),*h.get("source_ids",[])])),
                        q.reader_section,hint,selected_text="\n\n".join(z["text"] for z in q.selections() if z["text"]))
        self.tools=KnowledgeTools(corpus,ctx,use_models=bool(q.model_budget and use_retrieval_models))
        study.resolve(ctx,history,self.base)
        self.exam_topic=exam_topics.detect(ctx,self.base)
        if ctx.whole or self.exam_topic:
            self.history=[]
            ctx.history_ids=()
            ctx.allowed_exact=set(ctx.exact_now)
        self.bundle=Bundle(self.base,"hint" if hint else q.mode)
        if ctx.whole or ctx.chapter_address or self.exam_topic:
            self.bundle.resolved_reader=ctx.section_address
            self.bundle.facts.append({"kind":"resolved_scope","chapter":ctx.chapter_address,
                    "section":ctx.section_address,"whole_book":ctx.whole})
        self.budget=Budget(model,q.model_budget)
        self.calls=[];self.feedback=[];self.rounds=0;self.native=[]
        self.failed_exact=False;self.same_calls=set()
        self.chapter_recovered=False
        self.last_status="ok"
        self.sent_packet=[]

    def visible(self,z):
        z=_student_text(z)
        if not self.visible_count and not z.strip():return
        if self.first is None:self.first=_uptime(self.started)
        self.visible_count+=1
        self.emit({"event":"delta","text":z})

    def do_tool(self,name,args,actor):
        if len(self.calls)>=MAX_TOOLS:return {"status":"tool_budget_reached","hint":"Use the verified material already found."}
        try: normalized=validate_args(name,args)
        except ArgumentError: normalized=None
        key=json.dumps([name,normalized if normalized is not None else args],ensure_ascii=False,sort_keys=True,separators=(",",":"))
        if key in self.same_calls:
            return {"status":"already_called","hint":"Do not repeat the same lookup. Change the source/criteria if evidence is missing."}
        self.same_calls.add(key)
        start=monotonic()
        self.emit({"event":"tool","name":name,"status":"started"})
        if actor=="exam_coverage":
            rr=exam_topics.coverage(self.tools,self.exam_topic)
        elif actor=="book_overview":
            rr=study.overview(self.base)
        elif actor=="book_applications":
            rr=study.applications(self.base,args["node_id"])
        elif actor=="chapter_supplements":
            rr=study.supplements(self.tools,args["chapter"])
        elif name not in SCHEMAS:
            rr={"status":"invalid_arguments","hint":"Use the listed six tools only."}
        else:
            rr=self.tools.dispatch(name,args)
        if not isinstance(rr,dict):rr={"status":"error"}
        status=str(rr.get("status") or "error")
        summary=_summarize(name,rr)
        rec={"name":name,"arguments":args if actor=="book_overview" else normalized,"status":status,"chosen_by":actor,"elapsed_ms":_uptime(start),
             "evidence_ids":[x.id for x in rr.get("passages",[])],
             "source_ids":unique(z["id"] for z in rows(rr.get("sources")) if z.get("id"))[:28]}
        for k in ("applied_arguments","selector_adjustments"):
            if isinstance(rr.get(k),dict):rec[k]=rr[k]
        tr=rr.get("retrieval")
        if isinstance(tr,dict):rec["retrieval"]=tr
        self.calls.append(rec);self.feedback.append(summary)
        self.bundle.add(rr)
        if name=="get_exact_item" and status=="not_found_use_search":self.failed_exact=True
        if name in {"search_textbook","search_exams"} and status=="ok":self.failed_exact=False
        self.emit({"event":"tool","name":name,"status":status,"matched_sources":len(rec["source_ids"])})
        return summary

    def _repair_known_chapter(self):
        chapter=self.tools.ctx.chapter_address
        tried=[x for x in self.calls if x["name"]=="get_chapter_outline"]
        if self.chapter_recovered or not chapter or not tried or any(x["status"]=="ok" for x in tried):
            return
        self.chapter_recovered=True
        scopes=self.tools.ctx.scope
        opts={"chapter":chapter,"with_exams":bool(scopes) or any(x["name"]=="search_exams" for x in self.calls)}
        if "collections" in scopes:opts["exam_collections"]=scopes["collections"]
        for k in ("year_start","year_end"):
            if k in scopes:opts[k]=scopes[k]
        self.do_tool("get_chapter_outline",opts,"recover_verified_chapter_address")

    def _install_native(self,calls):
        payloads=[_call_wire(c,i) for i,c in enumerate(calls[:3])]
        if not payloads:return
        self.rounds+=1
        self.native=[{"role":"assistant","content":"","tool_calls":payloads}]
        for call in payloads:
            f=call["function"];rr=self.do_tool(f["name"],f["arguments"],"native_model")
            self.native.append({"role":"tool","tool_call_id":call["id"],"content":_encode(rr)})
        self._repair_known_chapter()

    def _install_json(self,calls):
        self.rounds+=1
        for item in rows(calls)[:3]:
            if isinstance(item.get("name"),str) and set(item)<={"name","arguments"}:
                self.do_tool(item["name"],item.get("arguments") or {},"structured_model")
        self._repair_known_chapter()

    def _gap_tool(self):
        # This is the verified precondition for opening known items—not a keyword-based semantic classifier.
        # An unknown example must turn into an actual search before considering clarification.
        reports=self.calls[-4:]
        names={z["name"] for z in reports}
        if "search_exams" in names or self.tools.ctx.scope or re.search(r"原卷|真题|考试|考法|试卷|期中|期末",self.q.question):
            name="search_exams"
        else:name="search_textbook"
        if any(x["name"]==name and x["status"]=="ok" for x in self.calls):return
        text=self.q.question.strip()
        if len(text)>1200:
            # Use both ends as search seeds; the complete question and selected blocks remain in the generation message.
            text=text[:575]+" … "+text[-575:]
        self.do_tool(name,{"query":text,"top_k":8},"known_item_precondition")

    def _sent_to_answer(self,step,packet):
        if step.get("status") not in {"request_schema","request_rejected","unauthorized","disabled","local_busy","model_unavailable","native_tools_unsupported"}:
            self.sent_packet=[dict(x) for x in packet]

    def _has_good_material(self):
        return bool(self.bundle.packet or self.bundle.facts or any(x["text"] for x in self.q.selections())) \
           and not self.failed_exact and not self.bundle.missing_slots()

    def _stat_request(self):
        question=self.q.question
        if self.history and re.search(r"同样|照旧|不换|不变|沿用|仍然|还是|只换",question) and not re.search(r"不(?:要|用).{0,4}(?:卷数|去重|分母|举例|页码)",question):
            prev=self.history[-1].get("question","")
            if re.search(r"卷数|去重|分母|题组|试卷总数",prev):question+=" 卷数和去重题组"
            if re.search(r"标页|原卷页|页码|物理页",prev):question+=" 原卷页"
        return question

    def _pure_facts(self):
        if self.q.request_kind=="location":
            ks=self.tools.ctx.exact_now
            if len(ks)!=1:return None
            rr=self.do_tool("get_exact_item",{"id_or_ref":ks[0],"include_solution":False},"explicit_location")
            f=next((x for x in self.bundle.facts if x.get("kind")=="location"),None)
            if not f or rr.get("status")!="ok":return None
            self.bundle.prepare()
            label=next((x for x,z in self.bundle.packet.items() if z.source_id==f["id"]),"")
            evidence=f" [{label}]" if label else ""
            name=f.get("title") or f["id"]
            return f"{name}在原卷 PDF 第 {f['page']} 页。"+evidence if f.get("page") else f"{name}，可打开教材原文。"+evidence
        if self.q.request_kind=="statistics":
            ctx=self.tools.ctx
            keys=[k for k in ctx.exact_now if k in getattr(self.base,"n",{})]
            if len(keys)==1:
                self.do_tool("get_exam_stats",{"target":keys[0]},"explicit_statistics")
            elif not ctx.exact_now:
                self._prefetch_archive()
            f=next((x for x in self.bundle.facts if x.get("kind")=="exam_statistics"),None)
            if not f:return None
            self.bundle.prepare()
            return _stat_line(f,self.bundle.packet,self._stat_request())
        return None

    def _finish(self,text,completion,origin):
        # Fill an explicitly requested, unambiguous original physical page once from the local record.
        loc=[v for v in self.bundle.facts if v.get("kind")=="location" and v.get("page")]
        if text and _LOCATION.search(self.q.question) and len({x["id"] for x in loc})==1 and origin!="verified_local":
            f=loc[0]
            if _NUM_PAGE.search(text):
                touched=False
                def fix(m):
                    nonlocal touched
                    if touched:return ""
                    touched=True
                    return "原卷 PDF 第 "+str(f["page"])+" 页"
                text=_NUM_PAGE.sub(fix,text)
            else:
                label=next((k for k,x in self.bundle.packet.items() if x.source_id==f["id"]),"")
                text=f"原卷 PDF 第 {f['page']} 页。"+(f" [{label}]" if label else "")+"\n\n"+text
                origin="mixed"
        rendered=present(_student_text(text),self.bundle)
        study.add_answer_paths(self,rendered)
        if not rendered["body"] and completion=="answer":completion="evidence_only"
        v=getattr(self.corpus,"graph_version",None) or getattr(self.base,"version",None)
        matches=[x.get("served_model") for x in self.budget.metrics if x.get("served_model")]
        out={"schema":CONTRACT,"chat_contract":CONTRACT,"dialogue_contract":CONTRACT,
             "answer_id":"qa-"+uuid4().hex,"question":self.q.question,"request_mode":self.bundle.mode,
             "completion":completion,"origin":origin,"llm_called":bool(self.budget.metrics),**rendered,
             "tool_calls":self.calls,"history_used":len(self.history),
             "metrics":{"ttft_ms":self.first,"elapsed_ms":_uptime(self.started),
                         "model_call_count":len(self.budget.metrics),"model_calls":self.budget.metrics,
                         "visible_delta_count":self.visible_count,"tool_rounds":self.rounds},
             "model":matches[-1] if matches else None,"served_model":matches[-1] if matches else None,
             "provider":_APP_NAME if matches else None,"external_references":[],"graph_version":v,
             "paths":unique_paths(self.bundle.paths),"edge_map":self.bundle.edges,
             "root_ids":list(self.tools.ctx.exact_now),"facts":self.bundle.facts,
             "resolved_scope":{"chapter":self.tools.ctx.chapter_address,"section":self.tools.ctx.section_address,
                               "whole_book":self.tools.ctx.whole,**self.tools.ctx.scope},
             "source_base":"/kg/local/stage2/","default_hops":3}
        # Structured debugging is opt-in and records only actually sent passages, never credentials, reasoning or all corpus.
        marks=self.sent_packet
        for slot,info in out["evidence_trace"]["slots"].items():
            info["sent"]=[{k:r[k] for k in ("id","role","kind","source_ids","source_id","slot","ref")} for r in marks if r.get("slot")==slot]
        out["evidence_trace"]["sent_to_answer"]=len(marks)
        if self.q.debug_evidence:
            out["prompt_evidence"]=marks
        if self.last_status not in {"ok","partial"}:out["provider_status"]=self.last_status
        return out

    def _final(self,chosen=None,already_visible=False):
        q=self.q
        if chosen is None:
            if self.budget.left<=0:return self._finish("下面保留了找到的相关原文。","evidence_only","verified_local")
            self.bundle.prepare()
            packed=self.bundle.prompt()
            picked=self.budget.step(_messages(q,self.base,self.bundle,self.history,self.feedback,ANSWER),
                         "answer",maximum=_MAX_NEW_TOKENS,visible=self.visible,cancel=self.cancel)
            self._sent_to_answer(picked,packed)
        else:picked=chosen
        self.last_status=picked.get("status","ok")
        t=picked.get("text","").strip()
        if not t:
            if self.bundle.retrieved or self.bundle.facts:
                available=[v for v in self.bundle.facts if v.get("kind")=="exam_statistics"]
                if available:
                    return self._finish("\n\n".join(_stat_line(v,self.bundle.packet,self._stat_request()) for v in available[:2]),"partial","verified_local")
                return self._finish("下面是可以直接打开的相关原文。","evidence_only","verified_local")
            return self._finish("没找到足以定位原题的材料。可以把题干或关键的一行式子选中再问。","clarify","verified_local")
        # If native transport provided text while planning, replay nothing as counterfeit delta.
        # Text emitted during the real stream remains available even on timeout/truncation.
        verdict="answer" if self.last_status=="ok" and not picked.get("calls") else "partial"
        if self.bundle.missing_slots() and self.bundle.planned_slots:
            if self.failed_exact and not self.bundle.packet:verdict="evidence_only"
            elif verdict=="answer":verdict="partial"
        return self._finish(t,verdict,"model_answer")

    def _prefetch_archive(self):
        """Prefetch from explicit anchors; do not infer a chapter from the topic."""
        ctx=self.tools.ctx
        text=self.q.question
        if ctx.hint:return
        if self.exam_topic:
            opts={"target":self.exam_topic,**ctx.scope}
            if ctx.chapter_address:opts["chapter"]=ctx.chapter_address
            rr=self.do_tool("get_exam_stats",opts,"exam_coverage")
            if rr.get("status")=="ok":return
        if ctx.whole and hasattr(self.base,"g"):
            topic=study.book_topic(ctx,self.base)
            if topic:
                self.do_tool("get_graph_neighbors",{"node_id":topic,"hops":3},"book_applications")
            elif re.search(r"铺垫|跨章|前面|先学|后面|前后|复用|联系|用到",text):
                self.do_tool("get_graph_neighbors",{"scope":"whole_book"},"book_overview")
            return
        if ctx.chapter_address and not ctx.exact_now and "补充结论" in text and re.search(r"哪些|推荐|重点|常考|用得多|比较多|复习",text):
            rr=self.do_tool("get_chapter_outline",{"chapter":ctx.chapter_address},"chapter_supplements")
            if rr.get("status")=="ok":return
        if ctx.chapter_address and (ctx.section_address or re.search(r"复习|考点|考法|考哪些|考什么|考哪|考查|考察|题型|怎么问|怎么考|先练|挑|按.+例",text)) and not ctx.exact_now:
            opts={"chapter":ctx.chapter_address}
            if ctx.section_address:opts["section"]=ctx.section_address
            self.do_tool("get_chapter_outline",opts,"verified_chapter")
            return
        if self.q.request_kind!="statistics" and not re.search(r"考频|常考|考.{0,5}多|考得勤|考的勤|会考|考试.{0,6}用|怎么考|主考|主标|统计|多少[次道题卷]|次数|几[次道卷]|同三类|同样的计数|同样分主考",text):return
        nodes=getattr(self.base,"n",{})
        keys=[k for k in ctx.exact_now if k in nodes]
        previous=self.history[-1] if self.history else {}
        if not keys and not ctx.exact_now and (re.search(r"不换|不变|同一个|该公式|这个方法|这一定理|同一知识点|沿用.{0,6}(知识点|考点|方法)",text)
                or self.q.request_kind=="statistics" and ctx.scope and re.fullmatch(r"[A-Za-zⅠⅡ0-9\s期中末呢？?，,。年到至换看再查只也]+",text)):
            keys=[k for k in previous.get("ids",[]) if k in nodes]
        if len(keys)!=1:return
        if previous and re.search(r"还是|刚才|同一批|同一份|沿用|照旧|同一范围",text):
            from .tools import _direct_constraints, _chapter_address
            prior=previous.get("question","")
            prev=_direct_constraints(prior)
            if not ctx.scope.get("collections") and "collections" in prev:
                ctx.scope["collections"]=prev["collections"]
            if not any(k in ctx.scope for k in ("year_start","year_end")):
                ctx.scope.update({k:v for k,v in prev.items() if k.startswith("year_")})
            if not ctx.chapter_address and re.search(r"同一章|沿用.{0,4}章节",text):
                ctx.chapter_address=_chapter_address(prior,None,self.base)
        self.do_tool("get_exam_stats",{"target":keys[0]},"verified_statistic")

    def run(self):
        if (verified:=self._pure_facts()) is not None:
            return self._finish(verified,"answer","verified_local")
        for k in self.tools.ctx.exact_now[:2]:
            # Local canonical address first; no upstream LLM just to reopen an already known item.
            self.do_tool("get_exact_item",{"id_or_ref":k,"include_solution":not self.tools.ctx.hint},"verified_current_anchor")
        if not self.tools.ctx.exact_now and self.history and _KNOWN_FOLLOWUP.search(self.q.question):
            last=self.history[-1]
            base=getattr(self.base,"q",{}) or {}
            keys=unique(k for k in (last.get("ids") or last.get("source_ids") or []) if k in base)
            if len(keys)==1:
                self.do_tool("get_exact_item",{"id_or_ref":keys[0],"include_solution":not self.tools.ctx.hint},"verified_prior_reference")
        self._prefetch_archive()
        self.bundle.prepare()
        if not self.model or not self.budget.left:
            if not self.bundle.packet:
                self._gap_tool();self.bundle.prepare()
            return self._finish("下面是本机查到的相关原文。" if self.bundle.packet else "可以把要查的题或公式选中再问。",
                          "evidence_only" if self.bundle.packet else "clarify","verified_local")

        if self.bundle.packet and any(f.get("kind") in {"book_overview","book_applications","chapter_supplements","exam_coverage"}
            or (f.get("kind")=="chapter_outline" and f.get("chapter")==3 and f.get("representative_ids"))
            for f in self.bundle.facts):return self._final()
        if any(f.get("kind")=="exam_statistics" for f in self.bundle.facts) and not re.search(r"比较|分别查两|再查|还想|同时查",self.q.question):
            return self._final()
        native=getattr(self.model,"native_tools_supported",False) is True
        if native:
            # Known complete evidence can lead directly to a streamed answer; no mandatory planning pass.
            while self.budget.left>1 and self.rounds<MAX_TOOL_ROUNDS and len(self.calls)<MAX_TOOLS:
                self.bundle.prepare()
                cautious=self.failed_exact or not self._has_good_material()
                msgs=_messages(self.q,self.base,self.bundle,self.history,self.feedback,
                               ANSWER if not cautious else "先选择源工具。若上轮未命中，改用真实搜索后再作答。")
                if self.native:msgs.extend(self.native)
                before=self.visible_count
                packed=self.bundle.prompt()
                step=self.budget.step(msgs,"agent",tools=TOOL_SPECS,
                       maximum=_MAX_NEW_TOKENS if not cautious else 750,
                       visible=None if cautious else self.visible,cancel=self.cancel)
                if step["status"]=="native_tools_unsupported":
                    native=False;break
                if self.visible_count>before:self._sent_to_answer(step,packed)
                if step["calls"]:
                    if self.visible_count>before:
                        # Some gateways interleave prose and unfinished calls; keep the received text but avoid appending a conflicting second draft.
                        return self._final({**step,"status":"partial","calls":step["calls"]},True)
                    self._install_native(step["calls"])
                    continue
                if step["status"] not in {"ok","partial"}:
                    # Keep any real partial body. A provider error cannot trigger a silent duplicate generation.
                    if step["text"]:self._sent_to_answer(step,packed)
                    return self._final(step)
                if self.failed_exact:
                    self._gap_tool()
                elif step["text"] and (not cautious or not self.bundle.missing_slots() and not self.bundle.packet and
                                       (self.q.selections() or not any(v["name"] in {"search_exams","get_chapter_outline"} for v in self.calls))):
                    if not cautious:return self._final(step,True)
                    # Let the answer be streamed once for an independent derivation rather than simulating timing.
                break
        if not native:
            while self.budget.left>1 and self.rounds<MAX_TOOL_ROUNDS and len(self.calls)<MAX_TOOLS:
                self.bundle.prepare()
                route=self.budget.step(_messages(self.q,self.base,self.bundle,self.history,self.feedback,JSON_PLANNER),
                                       "structured_tools",maximum=750,cancel=self.cancel)
                try:struct=unwrap_json(route.get("text",""))
                except ArgumentError:break
                self.bundle.require(struct.get("needs",[]) if isinstance(struct.get("needs"),list) else [])
                if not struct.get("calls"):break
                self._install_json(struct["calls"])
                self.bundle.prepare()
                if not self.bundle.missing_slots() and not self.failed_exact:break
        if self.failed_exact and len(self.calls)<MAX_TOOLS:self._gap_tool()
        return self._final()


def unique_paths(paths):
    out={}
    for item in rows(paths):
        k=item.get("id")
        if isinstance(k,str) and k not in out:out[k]=item
    return list(out.values())[:24]


class AnswerEngine:
    def __init__(self,corpus,model=None,*,use_retrieval_models=True):
        self.corpus=corpus;self.model=model;self.use_retrieval_models=use_retrieval_models

    def answer(self,q,history=(),emit=lambda z:None,cancel=None,keep_snapshot=False):
        turn=Run(self.corpus,self.model,q,list(history),emit,cancel,self.use_retrieval_models)
        out=turn.run()
        snapshot={"question":q.question,"mode":turn.bundle.mode,"markdown":out.get("markdown",""),
                  "passages":turn.sent_packet or turn.bundle.prompt(),"facts":[_markdown_scope(t) for t in turn.bundle.facts[:8]],
                  "evidence_map":out["evidence_map"],"citations":out["citations"]}
        if q.verify and out.get("completion") in {"answer","partial"}:
            emit({"event":"verify","status":"started"})
            out["review"]=self.verify(snapshot)
            if out["review"]["status"] in {"verified","revised"}:
                out["origin"]="model_reviewed"
            metrics=out["metrics"]
            if out["review"].get("llm_called"):metrics["model_call_count"]+=1
            metrics["verification_ms"]=out["review"].get("elapsed_ms")
        return (out,snapshot) if keep_snapshot else out

    def prepare_evidence(self,q,*,actions=None,use_models=False):
        """Retrieval-only QA packing (same tools and Bundle, no answer/plan model).
        Caller may choose declared tools for a benchmark task; this never accepts required evidence/source IDs from gold.
        """
        t=Run(self.corpus,None,q,[],lambda _z:None,use_retrieval_models=False)
        t.tools.use_models=bool(use_models)
        for k in t.tools.ctx.exact_now[:2]:
            t.do_tool("get_exact_item",{"id_or_ref":k,"include_solution":not t.tools.ctx.hint},"verified_current_anchor")
        for a in rows(actions)[:4]:
            if a.get("name") in SCHEMAS:t.do_tool(a["name"],a.get("arguments") or {},"retrieval_benchmark")
        if not actions:
            t._prefetch_archive()
            if t.bundle.retrieved:pass
            elif not t.tools.ctx.exact_now:
                t._gap_tool()
            else:
                t.do_tool("search_textbook",{"query":q.question[:1200],"top_k":8},"retrieval_benchmark")
        t.bundle.prepare()
        return {"chat_contract":CONTRACT,"tool_calls":t.calls,"facts":t.bundle.facts,
                "evidence_trace":t.bundle.trace(),"prepared_evidence":t.bundle.prompt(),
                "model_calls":0,"llm_called":False}

    def verify(self,snapshot):
        if self.model is None:return {"status":"unavailable","note":"本机暂未连接在线复核。","llm_called":False}
        clock=monotonic()
        payload={k:v for k,v in snapshot.items() if k in {"question","mode","markdown","passages","facts"}}
        check=Budget(self.model,1)
        result=check.step([{"role":"system","content":REVIEW},{"role":"user","content":_encode(payload)}],
                          "verify_on_demand",maximum=1800)
        try:
            x=unwrap_json(result["text"])
            if x.get("status") not in {"verified","revised","unconfirmed"} or not isinstance(x.get("note"),str):
                raise ArgumentError("malformed_review")
        except ArgumentError:
            return {"status":"unconfirmed","note":"这次独立复核未完成，保留原答复。","llm_called":True,"elapsed_ms":_uptime(clock)}
        note=normalize_markdown(x["note"])[:900]
        out={"status":x["status"],"note":note,"llm_called":True,"elapsed_ms":_uptime(clock)}
        if x["status"]=="revised" and isinstance(x.get("markdown"),str) and x["markdown"].strip():
            m=normalize_markdown(x["markdown"])
            s=snapshot.get("evidence_map") or {}
            marks=unique(k for k in re.findall(r"\[(E[1-9]\d*)\]",m) if k in s)
            w=set(o.get("source_id") for k in marks if isinstance(o:=s.get(k),dict))
            out["body"]=[{"text":m,"citation_ids":list(w)}]
            out["citations"]=[c for c in rows(snapshot.get("citations")) if c.get("id") in w]
        return out

