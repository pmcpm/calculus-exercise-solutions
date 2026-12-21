"""Verified source cards and a slot-balanced evidence packet; no output-format fatal gate."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass,field
import re

from .schema import HINT_KINDS,BODY_KINDS,SOURCE_RE

PDF=re.compile(r"^\.\./(?:study|pdf)/(aii?_(?:midterm|final))\.pdf#page=([1-9][0-9]{0,3})$")
BOOK=re.compile(r"^(?:reader/[A-Za-z0-9_-]+\.html(?:#[A-Za-z0-9_-]+)?|/docs/[A-Za-z0-9_-]+\.html(?:#[A-Za-z0-9_-]+)?|graph\.html#[A-Za-z0-9_-]+)$")
CITE=re.compile(r"(?<![A-Za-z0-9_])\[(E[1-9]\d{0,2})\](?!\()")
FAKE_REF=re.compile(r"\[E(?:0\d*|\d{4,})\]")
_LINK=re.compile(r"\[([^\]\n]{1,200})\]\((?:[a-z][a-z0-9+.-]*:|//|/|\.\./)[^)\n]*\)",re.I)
_HTML=re.compile(r"<\s*/?\s*(?:script|iframe|object|embed|svg|img|a|style|video)\b[^>]*>",re.I)
_EMBEDDED=re.compile(r"(?is)<\s*(script|style|iframe|object)\b[^>]*>.*?</\s*\1\s*>")
_MATH=re.compile(r"\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$\$[\s\S]*?\$\$|(?<!\\)\$[^$\n]+(?<!\\)\$")
_ESCAPE_CURRENCY=re.compile(r"(?<!\\)\$(?=\d{1,4}(?:[,.]|$))")
_GLYPHS={"α":r"\alpha ","β":r"\beta ","θ":r"\theta ","ε":r"\varepsilon ","π":r"\pi ",
         "λ":r"\lambda ","∞":r"\infty ","∂":r"\partial ","∫":r"\int ","≤":r"\le ","≥":r"\ge ",
         "≠":r"\ne ","≈":r"\approx ","→":r"\to ","·":r"\cdot ","×":r"\times ","−":"-", "√":r"\sqrt"}
_KINDS={"stem":"题干","solution":"原解析","alternative":"另解","answer":"原答案","editor_note":"编者注",
        "conclusion":"补充结论","definition":"知识点","notice":"注意","method":"方法","term":"术语","relation":"图谱线索","scope":"范围"}
MAX_CHARS=18000
MAX_CHUNKS=12
SLOTS=("A","B","C","D")
SLOT_TITLES={"A":"精确锚点与同题材料","B":"教材知识点与补充结论","C":"代表真题原题与原解","D":"易错、反例与跨章线索"}
_NEEDS=frozenset(SLOTS)


def rows(value):
    if isinstance(value,dict):return []
    return [v for v in (value or []) if isinstance(v,dict)]


def unique(values):return list(dict.fromkeys(values))


def source_card(base,key):
    if not isinstance(key,str) or not SOURCE_RE.fullmatch(key):return None
    s=(getattr(base,"sources",{}) or {}).get(key) or {}
    if not isinstance(s,dict):return None
    href=s.get("href") or s.get("url") or ""
    n=getattr(base,"n",{}) or {}; q=getattr(base,"q",{}) or {}
    if not href and key in n:
        href="graph.html#"+key
    if not isinstance(href,str):return None
    pdf=PDF.fullmatch(href)
    if not (pdf or BOOK.fullmatch(href)):return None
    page=s.get("page")
    typ=q.get(key,{}).get("source_type") or s.get("source_type") or ("past_exam" if pdf else "textbook")
    collection=q.get(key,{}).get("collection")
    if pdf and (page is not None and str(page)!=pdf[2] or collection and collection!=pdf[1]):return None
    title=str(s.get("title") or n.get(key,{}).get("n") or q.get(key,{}).get("title") or key)
    title=re.sub(r"[\x00-\x1f]"," ",title)[:210]
    out={"id":key,"title":title,"href":href,"kind":s.get("kind") or ("真题原卷" if pdf else "教材"),
         "source_type":typ}
    if pdf:out.update(pdf_physical_page=int(pdf[2]),page=int(pdf[2]),collection=pdf[1])
    return out


@dataclass(frozen=True)
class Passage:
    id:str
    source_id:str
    role:str
    kind:str
    text:str
    slot:str
    order:int=0
    required:bool=False
    refs:tuple[str,...]=()

    @property
    def stable(self):return (self.id,self.source_id)

    def trace(self):return {"id":self.id,"source_id":self.source_id,
                             "source_ids":unique([self.source_id,*self.refs]),"kind":self.kind,
                             "slot":self.slot,"role":self.role,"characters":len(self.text),"required":self.required}


def local_passage(base,data,slot=None,*,required=False,order=0,default_owner=None):
    if not isinstance(data,dict):return None
    kind=data.get("kind") or data.get("type")
    if kind not in BODY_KINDS|{"relation"}:return None
    candidates=data.get("source_ids") or data.get("citation_ids") or []
    if not isinstance(candidates,(list,tuple)):candidates=[]
    refs=unique(v for v in (data.get("owner_id"),data.get("source_id"),default_owner,*candidates)
                if isinstance(v,str) and source_card(base,v))
    if not refs:return None
    k=refs[0]
    src=source_card(base,k)
    body=data.get("text") or data.get("tex") or data.get("excerpt")
    if not isinstance(body,str) or not body.strip():return None
    eid=data.get("id") or k+"::"+kind
    if not isinstance(eid,str) or len(eid)>260 or "\x00" in eid:return None
    role=data.get("archive_evidence_role") or data.get("role") or _KINDS.get(kind,kind)
    if not isinstance(role,str):role=_KINDS.get(kind,kind)
    if src.get("source_type")=="past_exam" and kind=="solution" and (
       data.get("provenance") in {"independent","inferred"} or data.get("solution_source") in {"textbook","inferred"}):
        role="并非原卷解析"
    if slot not in SLOTS:
        slot=("C" if src.get("pdf_physical_page") else "B" if kind in {"definition","conclusion","term"}
              else "D" if kind in {"notice","relation"} else "A")
    return Passage(eid,k,role[:90],kind,body.strip(),slot,order,required,tuple(refs[1:6]))


def _is_shortish_chunk(p):
    return len(p.text)<=20000


@dataclass
class Bundle:
    base:object
    mode:str
    retrieved:dict=field(default_factory=dict)
    planned_slots:set=field(default_factory=set)
    facts:list=field(default_factory=list)
    paths:list=field(default_factory=list)
    edges:dict=field(default_factory=dict)
    notes:list=field(default_factory=list)
    packet:dict=field(default_factory=dict)
    discarded:dict=field(default_factory=dict)

    def add(self,rr):
        for p in rr.get("passages",[]):
            if not isinstance(p,Passage):continue
            if self.mode=="hint" and p.kind not in HINT_KINDS:continue
            old=self.retrieved.get(p.stable)
            if old is None or p.required and not old.required or p.required==old.required and len(p.text)>len(old.text):
                self.retrieved[p.stable]=p
        for f in rows(rr.get("facts")):
            if f not in self.facts:self.facts.append(f)
        self.paths.extend(rows(rr.get("paths")))
        self.edges.update(rr.get("edge_map") or {})
        self.notes.extend(x for x in (rr.get("warnings") or []) if isinstance(x,str))
        self.planned_slots.update(x for x in (rr.get("required_slots") or []) if x in SLOTS)

    def require(self,needs):
        self.planned_slots.update(x for x in (needs or []) if x in _NEEDS)

    def prepare(self,char_budget=MAX_CHARS,chunk_budget=MAX_CHUNKS):
        char_budget=max(1200,min(20000,int(char_budget)))
        if any(f.get("kind")=="book_overview" for f in self.facts) and chunk_budget==MAX_CHUNKS:
            chunk_budget=16
        else:chunk_budget=max(1,min(12,int(chunk_budget)))
        pick={}; used=0; self.discarded={}
        current=list(self.retrieved.values())
        def rank(p):
            return (not p.required,p.order,0 if p.kind=="stem" else 1 if p.kind in {"solution","definition","conclusion"} else 2,p.id)
        def add(group):
            nonlocal used
            other=[p for p in group if p.stable not in pick]
            if not other:return True
            c=sum(len(p.text) for p in other)
            if any(not _is_shortish_chunk(p) for p in other) or used+c>char_budget or len(pick)+len(other)>chunk_budget:
                return False
            for p in other:pick[p.stable]=p
            used+=c
            return True
        buckets={s:sorted((p for p in current if p.slot==s),key=rank) for s in SLOTS}
        pairs={}
        for slot in SLOTS:
            owners=defaultdict(list)
            for p in buckets[slot]:
                if p.kind in {"stem","solution","method"}:
                    owners[p.source_id].append(p)
                    if p.role=="教材明确引用的共用解析":
                        for key in p.refs:owners[key].append(p)
            pairs[slot]=[]
            for ds in owners.values():
                stem=next((z for z in ds if z.kind=="stem"),None)
                sol=next((z for z in ds if z.kind in {"solution","method"} and z.role!="并非原卷解析"),None)
                if stem and sol:pairs[slot].append([stem,sol])
        # First protect the lead pair in A and C, and the independently requested knowledge/condition slots.
        for slot in SLOTS:
            if slot not in self.planned_slots and not any(p.required for p in buckets[slot]):continue
            if slot in ("A","C") and pairs[slot]:
                add(pairs[slot][0])
            elif buckets[slot]:
                add([buckets[slot][0]])
        for p in sorted((p for p in current if p.required),key=lambda p:(SLOTS.index(p.slot),*rank(p))):
            add([p])
        # Take another complete worked example if bounded. Do not send a random later solution ahead of its stem.
        for slot in ("A","C"):
            for pair in pairs[slot][:2]:
                if len(pick)>=chunk_budget:break
                add(pair)
        for i in range(max((len(x) for x in buckets.values()),default=0)):
            for slot in SLOTS:
                if i<len(buckets[slot]):add([buckets[slot][i]])
        missing=[p for p in current if p.stable not in pick]
        self.discarded={x.id:"oversized_source_chunk" if not _is_shortish_chunk(x) else "whole_chunk_budget" for x in missing}
        self.packet={"E"+str(i+1):p for i,p in enumerate(pick.values())}
        return self.packet

    def _paired(self,slot,stack):
        by=defaultdict(set)
        for p in stack:
            if p.slot==slot and p.role!="并非原卷解析":
                by[p.source_id].add("solution" if p.kind=="method" else p.kind)
                if p.role=="教材明确引用的共用解析":
                    for key in p.refs:by[key].add("solution")
        return [k for k,v in by.items() if {"stem","solution"}<=v]

    def missing_slots(self):
        packet=list(self.packet.values())
        out=[]
        for slot in sorted(self.planned_slots):
            p=[r for r in packet if r.slot==slot]
            if not p:out.append(slot);continue
            if slot in {"A","C"} and self.mode!="hint" and slot=="C" and not self._paired(slot,p):out.append(slot)
            elif slot=="A" and self.mode!="hint":
                # A known exact source can have only a short answer; preserve that truth instead of fabricating a solution.
                targets={r.source_id for r in self.retrieved.values() if r.slot=="A" and r.required and r.kind=="solution"}
                if not targets.issubset({r.source_id for r in p if r.kind=="solution"}):out.append(slot)
        return out

    def prompt(self):
        out=[]
        for label,p in self.packet.items():
            s=source_card(self.base,p.source_id) or {}
            out.append({"ref":label,"id":p.id,"source_id":p.source_id,"source_ids":unique([p.source_id,*p.refs]),
                        "title":s.get("title",p.source_id),"kind":p.kind,"role":p.role,"slot":p.slot,
                        "pdf_physical_page":s.get("pdf_physical_page"),"text":p.text})
        return out

    def trace(self,cited=()):
        cited=set(cited);out={}
        for slot in SLOTS:
            a=[p for p in self.retrieved.values() if p.slot==slot]
            b=[p for p in self.packet.values() if p.slot==slot]
            out[slot]={"title":SLOT_TITLES[slot],"required":slot in self.planned_slots,
                       "retrieved":[x.trace() for x in a],
                       "packed":[{**x.trace(),"ref":k} for k,x in self.packet.items() if x.slot==slot],
                       "cited":[x.trace() for k,x in self.packet.items() if x.slot==slot and k in cited],
                       "paired_retrieved":self._paired(slot,a),"paired_packed":self._paired(slot,b),
                       "missing":slot in self.missing_slots(),
                       "discarded":{x.id:self.discarded[x.id] for x in a if x.id in self.discarded}}
        return {"slots":out,"missing_slots":self.missing_slots(),"model_characters":sum(len(x.text) for x in self.packet.values()),
                "model_chunks":len(self.packet)}

    def matching_sources(self,keys):
        return [x for k in unique(keys) if (x:=source_card(self.base,k))]


def normalize_markdown(text):
    """Only safe, reversible display adjustments; unknown TeX never invalidates a whole answer."""
    if not isinstance(text,str):return ""
    text=text.replace("\x00","").replace("\r\n","\n").replace("\r","\n")
    text=_EMBEDDED.sub("",text);text=_HTML.sub("",text)
    text=_LINK.sub(lambda m:m[1],text)
    def math(m):
        z=m[0]
        if z.startswith("$$"):
            op,cl=r"\[",r"\]";v=z[2:-2]
        elif z.startswith("$"):
            op,cl=r"\(",r"\)";v=z[1:-1]
        else:op,cl=z[:2],z[-2:];v=z[2:-2]
        # Preserve unsafe/ambiguous Unicode spellings of a radical as text, not an invented operand.
        v="".join(_GLYPHS.get(c,c) if c!="√" else c for c in v)
        return op+v+cl
    text=_MATH.sub(math,text)
    return text.strip()


def present(markdown,bundle):
    raw=normalize_markdown(markdown)
    labels=bundle.packet
    raw=FAKE_REF.sub("",raw)
    raw=re.sub(r"\[E\d+(?:\s*[,，]\s*E\d+)+\]",lambda m:"".join("["+k+"]" for k in re.findall(r"E\d+",m[0])),raw)
    raw=CITE.sub(lambda m:m[0] if m[1] in labels else "",raw)
    citations=[];used=[];body=[]
    for para in re.split(r"\n\s*\n",raw) if raw else []:
        active=unique(m[1] for m in CITE.finditer(para) if m[1] in labels)
        used.extend(active)
        keys=unique(labels[k].source_id for k in active)
        if para.strip():body.append({"text":para,"citation_ids":keys})
        citations.extend(keys)
    groups={}
    cited=set(citations)
    for p in bundle.retrieved.values():
        card=source_card(bundle.base,p.source_id)
        if not card:continue
        group="real_exams" if card.get("pdf_physical_page") else "book_items" if p.kind in {"stem","solution","answer","alternative"} else "book_terms"
        g=groups.setdefault(group,{"id":group,"title":{"real_exams":"真题原卷","book_items":"教材原题与原解","book_terms":"教材知识点与补充结论"}[group],"items":[]})
        if all(x["id"]!=card["id"] for x in g["items"]) and len(g["items"])<18:
            g["items"].append({**card,"role":"cited" if card["id"] in cited else "retrieved"})
    if bundle.notes:groups["scope"]={"id":"scope","title":"范围和说明","items":[],"notes":unique(bundle.notes)[:6]}
    return {"markdown":raw,"body":body,"paragraphs":body,"citations":bundle.matching_sources(citations),
            "evidence_map":{k:{"source_id":p.source_id,"source_ids":[p.source_id,*p.refs],"kind":p.kind} for k,p in labels.items()},
            "source_groups":list(groups.values()),"evidence_trace":bundle.trace(unique(used))}

