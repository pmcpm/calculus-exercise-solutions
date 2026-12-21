"""Public request and tool contracts for the unified local textbook assistant."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONTRACT="qa-agent-v2"
SELECTION_MAX=12000
SPAN_MAX=6000
ID_RE=r"^[A-Za-z0-9_-]{6,90}$"
SOURCE_RE=re.compile(r"^[A-Za-z0-9_:#\-\u3400-\u9fff]{1,180}$")
COLLECTIONS=("ai_midterm","ai_final","aii_midterm","aii_final")
MODES=("answer","hint","explain","compare")
KINDS=("stem","solution","alternative","answer","editor_note","conclusion","definition","notice","method","term","relation","scope")
ROLE_NAMES={"main":"主考点","methods":"原解明确采用","alternatives":"另解","prerequisites":"先修","inferred_methods":"按题干推得","similar":"相似候选"}
BODY_KINDS={"stem","solution","alternative","answer","editor_note","conclusion","definition","notice","method","term"}
HINT_KINDS={"stem","definition","term"}


class QuoteBlock(BaseModel):
    model_config=ConfigDict(extra="forbid")
    text:str=Field(default="",max_length=SPAN_MAX)
    anchor:str|None=Field(default=None,max_length=180)
    partial:bool=False


class QuoteSpan(BaseModel):
    model_config=ConfigDict(extra="forbid")
    id:str|None=Field(default=None,max_length=180)
    href:str|None=Field(default=None,max_length=480)
    text:str=Field(default="",max_length=SPAN_MAX)
    blocks:list[QuoteBlock]=Field(default_factory=list,max_length=24)
    source_length:int=Field(default=0,ge=0,le=200000)

    @model_validator(mode="after")
    def selected_limits(self):
        if not self.text and not self.id and not any(r.text for r in self.blocks):
            raise ValueError("没有选中的原文。")
        if sum(len(r.text) for r in self.blocks)>SELECTION_MAX:
            raise ValueError("选区太长，请缩小选区；这一轮没有截断发送。")
        return self


class QAAsk(BaseModel):
    model_config=ConfigDict(extra="ignore")
    question:str=Field(min_length=1,max_length=2400)
    ids:list[str]=Field(default_factory=list,max_length=8)
    selected_text:str=Field(default="",max_length=SELECTION_MAX)
    selection_spans:list[QuoteSpan]=Field(default_factory=list,max_length=4)
    reader_section:str|None=Field(default=None,pattern=r"^(?:xiti\d{1,2}-\d{1,2}|zongxiti\d{1,2})$")
    mode:Literal["answer","hint","explain","compare"]="answer"
    conversation_id:str|None=Field(default=None,pattern=ID_RE)
    turn_id:str|None=Field(default=None,pattern=ID_RE)
    attempt_id:str|None=Field(default=None,pattern=ID_RE)
    turn_no:int|None=Field(default=None,ge=1,le=1_000_000)
    history:list[dict]=Field(default_factory=list,max_length=6)
    request_kind:Literal["natural","location","statistics"]="natural"
    verify:bool=False
    quality_opt_in:bool=Field(default=False,strict=True)
    debug_evidence:bool=False
    model_budget:int=Field(default=4,ge=0,le=4)

    @model_validator(mode="after")
    def budgets(self):
        if not self.question.strip() or any(not SOURCE_RE.fullmatch(k) for k in self.ids):
            raise ValueError("问题应有内容，来源标识须为本机题号或节点。")
        if any(x is not None for x in self.identity_fields) and any(x is None for x in self.identity_fields):
            raise ValueError("不完整的会话、轮次或尝试标识。")
        chosen=self.selections()
        if len("\n\n".join(r["text"] for r in chosen if r["text"]))>SELECTION_MAX:
            raise ValueError("选区合计超过上限；没有截断发送。")
        if len(json.dumps(self.history,ensure_ascii=False))>24000:
            raise ValueError("会话摘要超出本机上限。")
        return self

    @property
    def identity_fields(self):
        return self.conversation_id,self.turn_id,self.attempt_id,self.turn_no

    @property
    def identity(self):
        return self.identity_fields if self.conversation_id is not None else None

    def selections(self):
        out=[];seen=set()
        for cur in self.selection_spans:
            key=cur.id if cur.id and SOURCE_RE.fullmatch(cur.id) else None
            bits=[{"anchor":v.anchor if v.anchor and SOURCE_RE.fullmatch(v.anchor) else None,
                  "text":v.text,"partial":v.partial} for v in cur.blocks if v.text]
            selected=cur.text or "\n\n".join(v["text"] for v in bits)
            marker=(key,selected,tuple((v["anchor"],v["partial"]) for v in bits))
            if marker in seen:continue
            seen.add(marker)
            if selected or key:out.append({"source_id":key,"text":selected,"blocks":bits})
        if self.selected_text and not any(x["text"] for x in out):
            out.append({"source_id":None,"text":self.selected_text,"blocks":[]})
        return out


class VerifyAsk(BaseModel):
    model_config=ConfigDict(extra="forbid")
    conversation_id:str=Field(pattern=ID_RE)
    turn_id:str=Field(pattern=ID_RE)
    attempt_id:str=Field(pattern=ID_RE)
    verify_receipt:str=Field(min_length=16,max_length=160)
    @property
    def identity(self):return self.conversation_id,self.turn_id,self.attempt_id


def _schema(name,description,required,props):
    return {"type":"function","function":{"name":name,"description":description,
      "parameters":{"type":"object","properties":props,"required":required,"additionalProperties":False}}}

_TEXT={"type":"string","minLength":1,"maxLength":1200}
_REF={"type":"string","minLength":1,"maxLength":300}
_KIND={"type":"array","items":{"type":"string","enum":list(KINDS)},"maxItems":8}
_COL={"type":"array","items":{"type":"string","enum":list(COLLECTIONS)},"maxItems":4}
MIN_YEAR,MAX_YEAR=1900,2100
_YEAR={"type":"integer","minimum":MIN_YEAR,"maximum":MAX_YEAR,
       "description":"仅按用户指定的学年填写起始年。未指定年份时省略 year_start 和 year_end。"}
_CH={"type":"integer","minimum":1,"maximum":10}
_TOP={"type":"integer","minimum":1,"maximum":12}
_SCOPE={"collections":_COL,"year_start":_YEAR,"year_end":_YEAR,"chapter":_CH}

TOOL_SPECS=[
    _schema("get_exact_item","仅打开当前问句、选区、会话上下文或已核搜索结果中的唯一已知题。按考法找未知题请用 search_exams；本工具找不到时也请补搜。",
       ["id_or_ref"],{"id_or_ref":_REF,"include_solution":{"type":"boolean"}}),
    _schema("search_textbook","找未知教材知识点、步骤、补充结论或真实应用习题；可用公式和自然描述。",
       ["query"],{"query":_TEXT,"chapter":_CH,"kinds":_KIND,"top_k":_TOP}),
    _schema("search_exams","按考法、题型、公式或方法找尚未知题号的代表真题；候选不是考频。",
       ["query"],{"query":_TEXT,**_SCOPE,"top_k":_TOP}),
    _schema("get_exam_stats","确定性核计知识点在实际卷库的角色频次。区分主考、原解、另解和先修。只统计用户指定的范围。不从知识点所属章节推断 chapter，未限定章节和年份则省略这些字段。",
       ["target"],{"target":_REF,**_SCOPE}),
    _schema("get_chapter_outline","提供章/节教材骨架、核心概念及指定卷型的真实题干与原解；根据原题解释考法，不照抄清单。",
       ["chapter"],{"chapter":_CH,"section":{"type":"string","maxLength":28},"exam_collections":_COL,
        "year_start":_YEAR,"year_end":_YEAR,"with_exams":{"type":"boolean"}}),
    _schema("get_graph_neighbors","实际图谱的有向关系、条件、可点节点和出处；只做导航线索，不能替代证明或计数。",
       ["node_id"],{"node_id":_REF,"rel_types":{"type":"array","items":{"type":"string","maxLength":50},"maxItems":8},
        "hops":{"type":"integer","minimum":1,"maximum":6}}),
]
SCHEMAS={v["function"]["name"]:v["function"]["parameters"] for v in TOOL_SPECS}


class ArgumentError(ValueError):pass


def _pairs(rows):
    d={}
    for k,v in rows:
        if k in d:raise ArgumentError("duplicate_field")
        d[k]=v
    return d


def unwrap_json(raw):
    if isinstance(raw,dict):return raw
    if not isinstance(raw,str) or len(raw)>24000:raise ArgumentError("invalid_json")
    t=raw.strip()
    m=re.fullmatch(r"\x60{3}(?:json)?\s*([\s\S]+?)\s*\x60{3}",t,re.I)
    if m:t=m[1].strip()
    try:v=json.loads(t,object_pairs_hook=_pairs)
    except (ValueError,TypeError,RecursionError):raise ArgumentError("invalid_json") from None
    if not isinstance(v,dict):raise ArgumentError("invalid_object")
    return v


def validate_args(name,raw):
    v=unwrap_json(raw)
    if name not in SCHEMAS:raise ArgumentError("unknown_tool")
    schema=SCHEMAS[name]
    # Some standard tool clients serialize an optional not-selected filter as null, empty text or an empty list.
    # Absence here cannot override separately verified explicit user scope.
    v={k:x for k,x in v.items() if k in schema["required"] or k not in schema["properties"]
       or not (x is None or x=="" or x==[])}
    if set(v)-set(schema["properties"]) or not set(schema["required"])<=set(v):
        raise ArgumentError("unknown_or_missing_field")
    def check(x,p):
        t=p["type"]
        if t=="string":
            if not isinstance(x,str) or not p.get("minLength",0)<=len(x)<=p.get("maxLength",1200) or "\x00" in x:
                raise ArgumentError("text_out_of_limit")
        elif t=="integer":
            if type(x) is not int or not p["minimum"]<=x<=p["maximum"]:raise ArgumentError("number_out_of_limit")
        elif t=="boolean":
            if type(x) is not bool:raise ArgumentError("not_boolean")
        elif t=="array":
            if not isinstance(x,list) or len(x)>p["maxItems"]:raise ArgumentError("array_out_of_limit")
            return [check(a,p["items"]) for a in x]
        if "enum" in p and x not in p["enum"]:raise ArgumentError("enum_out_of_limit")
        return x
    return {k:check(x,schema["properties"][k]) for k,x in v.items()}


@dataclass(frozen=True)
class Goal:
    """Output request, not a routing wall. Goals can coexist and tools can repair missing evidence."""
    intent:str
    needs:tuple[str,...]=()
    stop:str=""
    domain:str="textbook"

    def as_dict(self):return {"intent":self.intent,"needs":list(self.needs),"stop":self.stop,"domain":self.domain}

