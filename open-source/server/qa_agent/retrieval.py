"""Full-text corpus access, hybrid retrieval and archive facts for the unified QA agent."""
from __future__ import annotations
from collections import Counter, defaultdict, OrderedDict
from contextlib import closing
import math
from pathlib import Path
import re
import sqlite3
from threading import RLock
from time import monotonic
import unicodedata
from ..stage3_math import formulas, tokens, formula_signal
from .coverage import asks_example, distinct_focuses
from ..stage3_retrieval import Retriever, cnnum, unpad
from ..stage3_provider import ProviderError, EMBED_MODEL, RERANK_MODEL
from ..stage3_index import ROLE_TITLES, load as load_json, uniq
from .fulltext_index import (DIMENSION,DESCRIPTOR_VERSION,PROOF_KINDS,SOURCE_KINDS, FullTextQwen,
                             compile_docs, connect, db_path, read_snapshot, complete_status, vector_matrix, split_body)

COLLECTIONS=frozenset({"ai_midterm","ai_final","aii_midterm","aii_final"})
HINT_KINDS=frozenset({"stem","definition","relation"})
KIND_ORDER={k:i for i,k in enumerate(("stem","definition","conclusion","solution","method","alternative","answer","editor_note","notice","relation"))}
STAT_ROLES=("main","methods","alternatives","prerequisites","inferred_methods")
_CN="零〇一二三四五六七八九十两"
_LEAF=rf"(?:第\s*)?[（(]?\s*([\d{_CN}]+)\s*[)）]?\s*(?:小问|问)?"
_BOOK=rf"(?:习题\s*)?(\d{{1,2}})\s*-\s*(\d{{1,2}})\s*(?:[·,:：/]|第|\s)\s*(?:第\s*)?(\d{{1,3}})\s*题?"
_FULL_BOOK=re.compile(rf"^\s*{_BOOK}\s*(?:(?:的\s*)?(?:[（(]\s*([\d{_CN}]+)\s*[)）]\s*(?:小问|小题|问)?|第\s*{_LEAF}))?\s*$")
_BOOK_LEAF_IN_QUESTION=re.compile(rf"(?<!\d){_BOOK}\s*(?:的\s*)?(?:第\s*)?(?:\(\s*([\d{_CN}]+)\s*\)\s*(?:小问|小题|问)?|([\d{_CN}]+)\s*(?:小问|小题|问))")
_RELATIVE_LEAF=re.compile(rf"(?:第\s*)?(\d{{1,3}})\s*(?:题)?\s*(?:的\s*)?(?:第\s*)?(?:\(\s*([\d{_CN}]+)\s*\)\s*(?:小问|小题|问)?|([\d{_CN}]+)\s*(?:小问|小题|问))")
_PAPER_REF=re.compile(r"^\s*(AII|AI)\s*(期中|期末)\s*(\d{4})(?:\s*[-/—至]\s*(\d{4}))?\s*(?:学年)?\s*第\s*(\d+)\s*题\s*$",re.I)

def _numeric(x):
    x=str(x or "").replace("〇","零").replace("两","二")
    return cnnum(x) if x else 0

def _key_order(x):
    return tuple((0,int(p)) if p.isdigit() else (1,p) for p in re.findall(r"\d+|\D+",str(x)))

def _year(x):
    m=re.search(r"\b(20\d{2})\b",str(x or ""))
    return int(m[1]) if m else None

def _seconds(start):
    return round((monotonic()-start)*1000,2)

def _kept(doc):
    return {k:v for k,v in doc.items() if k not in {"semantic_text","content_hash","formula_tokens","aliases","tex"}}

from .schema import MIN_YEAR, MAX_YEAR
from .method_checks import checked_methods


def _scope(*,chapter=None,collections=None,year_start=None,year_end=None):
    if collections is not None:
        if isinstance(collections,str):collections=[collections]
        if set(collections)-COLLECTIONS:return None
        collections=sorted(set(collections))
    if chapter is not None:
        try:chapter=int(chapter)
        except (ValueError,TypeError):return None
        if not 1<=chapter<=10:return None
    try:
        year_start=int(year_start) if year_start is not None else None
        year_end=int(year_end) if year_end is not None else None
    except (ValueError,TypeError):return None
    if (any(y is not None and not MIN_YEAR<=y<=MAX_YEAR for y in (year_start,year_end))
        or year_start is not None and year_end is not None and year_start>year_end):
        return None
    return {"chapter":chapter,"collections":collections,"year_start":year_start,"year_end":year_end}

def _exam_scope(q,scope,*,chapter=True):
    if scope["collections"] is not None and q.get("collection") not in scope["collections"]:return False
    year=_year(q.get("year") or q.get("academic_year"))
    if scope["year_start"] is not None and (not year or year<scope["year_start"]):return False
    if scope["year_end"] is not None and (not year or year>scope["year_end"]):return False
    return not chapter or scope["chapter"] is None or scope["chapter"]==q.get("chapter")

class GraphCatalog:
    """Canonical graph and exact-ref methods, without building or consulting a legacy RAG index."""
    valid=Retriever.valid
    add_edge=Retriever.add_edge
    exact_ids=Retriever.exact_ids
    _synonyms=Retriever._synonyms
    term_match=Retriever.term_match

    def __init__(self,g,q,sources):
        self.g,self.q,self.sources=g,q,sources
        self.n=g["N"];self.version=g["graph_version"]
        self.node_set=set(self.n)|set(self.q)
        self.edge_map={};self.adj=defaultdict(list)
        self.names={k:uniq(unpad(v) for v in [x["n"],*x.get("a",[])] if len(unpad(v))>=2) for k,x in self.n.items()}
        for a,b,r,w,c,eid,sa,sb,*_ in g["E"]:
            if a in self.n and b in self.n and sa in sources and sb in sources:
                self.add_edge(eid,a,b,r,"graph",uniq([sa,sb]),w,c)
        for k,x in q.items():
            for role,title in ROLE_TITLES.items():
                for node in x.get(role,[]):
                    if node in self.n:self.add_edge(f"role:{k}:{role}:{node}",k,node,title,"role",[k],role=role)
            source=x.get('section_source')
            if source in sources and x.get('source_type')=='textbook_exercise':
                self.node_set.add(source)
                self.add_edge(f'book-section:{k}', k,source,'所属教材章节','section',[k,source],role='book_section')
                for node in x.get('section_topics',()):
                    if node in self.n:self.add_edge(f'book-topic:{k}:{node}',k,node,'本节主题','section',[k,source],
                        '根据目录标题与题目所属一节标引，不是原解方法或考试采用记录。',role='section_topics')
            if x.get("source_type")=="textbook_exercise":
                for p in x.get("printed_parts",()):
                    part=p["printed_part"]
                    for n in p["verified_topic_ids"]:
                        self.add_edge(f"printed-part:{k}:{part}:{n}",k,n,f"纸本小问 {part} 的知识点","printed_part",[k],
                            "链接定位至所属原题，小问没有单独网页锚点。",role="printed_part_topics")
            for ref in x.get("textbook_refs",[]):
                if ref["id"] in q:self.add_edge(f"ref:{k}:{ref['id']}",k,ref["id"],ref["relation"],"ref",[k],ref.get("quote",""))
        for parts in self.adj.values():parts.sort()

class Corpus:
    def __init__(self,root,provider=None,*,source=None,dense=True):
        self.root=Path(root).resolve();self.path=Path(source) if source else db_path(self.root)
        self.provider=provider
        # Only open the canonical public graph metadata; do not generate legacy descriptor/retrieval structures.
        self.g=load_json(self.root/"kg/local/stage2/graph.json")
        self.q=load_json(self.root/"kg/local/stage2/questions.json")
        self.n=self.g["N"];self.graph_version=self.g["graph_version"]
        self.version=DESCRIPTOR_VERSION
        self.persistence="memory";self.index_failure=None
        if self.path.exists():
            try:
                with closing(connect(self.path,read_only=True)) as db:
                    db.execute("BEGIN")
                    self.docs,self.sources,self.owners,self.shared,self.index_meta=read_snapshot(db)
                    if self.index_meta["graph_version"]!=self.graph_version:
                        raise ValueError("graph and full-text index versions differ")
                    self.index_meta=complete_status(db)
                    db.rollback()
                self.persistence="sqlite"
            except (sqlite3.Error,ValueError) as exc:
                self.index_failure=type(exc).__name__
        if self.persistence!="sqlite":
            self.docs,self.sources,self.owners,self.shared,self.index_meta=compile_docs(self.root)
            self.index_meta.update({"keys_target":len({d["content_hash"] for d in self.docs.values()}),
                                    "keys_validated":0,"chunks_with_vectors":0,"complete":False})
        from .exam_topics import apply_audit
        self.exam_updates=apply_audit(self.root,self.q,self.n)
        from .book_topics import apply_book_topics, align_document
        self.book_topics=apply_book_topics(self.root,self.q,self.n)
        self.base=GraphCatalog(self.g,self.q,self.sources)
        self.base.book_topics=self.book_topics
        self.edge_map,self.adj=self.base.edge_map,self.base.adj
        self._whole_source_blocks=defaultdict(list)
        self._dense_enabled=dense
        self._dense_matrix=None
        self._mutex=RLock();self._embed_cache=OrderedDict()
        self._hash_docs=defaultdict(list);self.q_sources=defaultdict(list)
        self._formula_index=defaultdict(set);self._post=defaultdict(dict);self._doclen={}
        for k,d in self.docs.items():
            bookrow=self.q.get(d["owner_id"],{})
            context_fields=align_document(d,bookrow,self.n,d["owner_id"] in self.book_topics["changes"])
            if d["kind"]=="stem" and bookrow.get("repaired_stem"):
                d["formula_tokens"]=formulas(d["text"])
            d["formula_tokens"]=tuple(tuple(x) for x in d["formula_tokens"])
            self.q_sources[d["owner_id"]].append(k);self._hash_docs[d["content_hash"]].append(k)
            self._whole_source_blocks[k.split("~",1)[0]].append(k)
            for f in d["formula_tokens"]:
                if len(f)>=3:self._formula_index[f].add(k)
            content=Counter(tokens(d["text"]))
            fields=Counter(tokens(" ".join([d["title"],*d["topic_names"],*d.get("aliases",[])])))
            directory_tokens=set(tokens(" ".join(context_fields))) if context_fields else set()
            self._doclen[k]=max(5,sum(content.values())+.33*sum(fields.values()))
            for t in content.keys() | fields.keys() | directory_tokens:self._post[t][k]=content[t]+.30*min(fields[t],5)+(.12 if t in directory_tokens else 0.)
        for ids in self.q_sources.values():ids.sort(key=lambda k:(self.docs[k].get("source_order",0),_key_order(k)))
        self.base.docs,self.base.q_sources=self.docs,self.q_sources
        self._avg=sum(self._doclen.values())/max(1,len(self._doclen))
        self._idf={t:math.log1p((len(self.docs)-len(rows)+.5)/(len(rows)+.5)) for t,rows in self._post.items()}
        self.base.idf=self._idf  # vocabulary-only scores from the new corpus
        self._papers={q["exam_id"]:{"exam_id":q["exam_id"],"year":q["year"],"collection":q["collection"]}
                      for q in self.q.values() if q.get("source_type")=="past_exam"}

    def index_status(self):
        return {**self.index_meta,"persistence":self.persistence,"failure":self.index_failure,
                "book_annotation_version":self.book_topics["version"],"book_corrected_records":len(self.book_topics["changes"])}

    def book_address(self,value,reader_section=None):
        from .book_topics import book_address
        return book_address(self,value,reader_section)

    def resolve_exact(self,value,*,reader_section=None):
        raw=unicodedata.normalize("NFKC",str(value or "")).strip().replace("—","-").replace("–","-")
        if raw in self.sources:return [raw]
        if raw.upper() in self.n:return [raw.upper()]
        mapped=self.book_address(raw,reader_section)
        if mapped:return [mapped[0]] if mapped[0] in self.sources else []
        if reader_section and re.fullmatch(r"(?:xiti\d{1,2}-\d{1,2}|zongxiti\d{1,2})",str(reader_section)):
            relative=_RELATIVE_LEAF.fullmatch(raw)
            if not relative:
                hits=[m for m in _RELATIVE_LEAF.finditer(raw) if m.group().lstrip().startswith("第")]
                relative=hits[0] if len(hits)==1 and not _BOOK_LEAF_IN_QUESTION.search(raw) else None
            if relative:
                ident=f"{reader_section}#q-{int(relative[1])}-s{_numeric(relative[2] or relative[3])}"
                return [ident] if ident in self.q else []
        if m:=_FULL_BOOK.fullmatch(raw):
            a,b,c,p1,p2=m.groups();leaf=_numeric(p1 or p2);tag=f"xiti{int(a)}-{int(b)}#q-{int(c)}"
            ident=tag+(f"-s{leaf}" if leaf else "")
            if ident in self.q:return [ident]
            # An explicitly specified leaf is not its mother question.
            return []
        if m:=_PAPER_REF.fullmatch(raw):
            course,term,start,end,qno=m.groups()
            paper=course.lower()+"_"+("midterm" if term=="期中" else "final")+f"_{start}_{end or int(start)+1}"
            return [k for k,q in self.q.items() if q.get("exam_id")==paper and str(q.get("number"))==str(int(qno))]
        specific=[]
        for m in _BOOK_LEAF_IN_QUESTION.finditer(raw):
            leaf=_numeric(m[4] or m[5])
            if leaf<=0:return []
            exact=f"xiti{int(m[1])}-{int(m[2])}#q-{int(m[3])}-s{leaf}"
            if exact not in self.q:return []
            specific.append(exact)
        found,unknown,_=self.base.exact_ids(raw)
        if unknown and not specific:return []
        parents={x.rsplit("-s",1)[0] for x in specific}
        return uniq([*specific,*[x for x in found if x not in parents]])

    def _source(self, key):
        return dict(self.sources.get(key) or self.base.sources.get(key) or {"id":key})

    def _row(self,doc):
        d=_kept(doc)
        d["href"]=doc.get("source",{}).get("href")
        d["pdf_physical_page"]=doc.get("source",{}).get("page") if doc["source_type"]=="past_exam" else None
        if d["pdf_physical_page"]:
            d["page"]=d["pdf_physical_page"]
        return d


    def _shared_owner(self,key):
        ref=self.shared.get(key)
        if isinstance(ref,dict):
            if ref.get("verified") is False:return None
            ref=ref.get("owner_id") or ref.get("source_id") or ref.get("solution_ref") or ref.get("parent_id")
        if not ref and key not in self.owners:
            ref=self.q.get(key,{}).get("solution_ref")
        return ref if ref in self.q and ref!=key else None

    def _owned_chunks(self,key):
        return [self.docs[k] for k in self.q_sources.get(key,())]

    def _proof_docs(self,key,seen=None):
        seen=set() if seen is None else seen
        if key in seen:return []
        seen.add(key)
        q=self.q.get(key,{})
        owner=self.owners.get(key,{})
        if "solution_block_ids" in owner:
            return [self.docs[k] for bid in owner["solution_block_ids"] for k in self._whole_source_blocks.get(bid,())
                    if self.docs[k]["kind"] in PROOF_KINDS]
        docs=[d for d in self._owned_chunks(key) if d["kind"] in PROOF_KINDS]
        for child in q.get("children",[]):
            docs.extend(self._proof_docs(child,seen))
        if ref:=self._shared_owner(key):
            # Only include the exact shared parent block, never all of its sibling solutions.
            docs.extend(d for d in self._owned_chunks(ref) if d["kind"] in PROOF_KINDS)
        return list({d["id"]:d for d in docs}.values())

    def get_item(self,source_id,include_solution=True,*,reader_section=None):
        ids=self.resolve_exact(source_id,reader_section=reader_section)
        if len(ids)!=1:
            return {"status":"not_found_use_search","candidates":ids,
                    "hint":"未找到唯一题号或原文锚点。可改用教材或真题全文检索。"}
        k=ids[0]
        matched=self.book_address(source_id,reader_section) if source_id not in self.sources else None
        source=self._source(k); q=self.q.get(k,{})
        d=self._owned_chunks(k)
        proof=self._proof_docs(k) if include_solution else []
        if include_solution:
            for child in q.get("children",[]):
                d.extend(x for x in self._owned_chunks(child) if x["kind"] not in PROOF_KINDS|{"stem"})
            d.extend(proof)
        else:
            d=[x for x in d if x["kind"] in HINT_KINDS or x["kind"]=="conclusion" and not q]
        owner=self.owners.get(k,{})
        common_prompt="";parent=owner.get("parent_id") or q.get("parent_id")
        if parent:
            parent_meta=self.owners.get(parent)
            if isinstance(parent_meta,dict):common_prompt=str(parent_meta.get("common_prompt") or "")
            else:d.extend(x for x in self._owned_chunks(parent) if x["kind"]=="stem")
        if q.get("children") and k not in self.owners:
            for child in q["children"]:
                d.extend(x for x in self._owned_chunks(child) if x["kind"]=="stem")
        d=list({x["id"]:x for x in d}.values())
        def texts(*kinds):return [v["text"] for v in d if v["kind"] in kinds]
        statement="\n\n".join(x for x in [common_prompt,*texts("stem","definition","conclusion")] if x) or str(q.get("tex") or q.get("stem") or "")
        supporting=[]
        if include_solution:
            for bid in owner.get("supporting_solution_ids",[]):
                for docid in self._whole_source_blocks.get(bid,()):
                    src=self.docs[docid]
                    if src["owner_id"]==k or src["kind"] not in PROOF_KINDS:continue
                    supporting.append(self._row({**src,"role":"原书明确援引的小问原解",
                                        "source_ids":uniq([src["source_id"],k,*src["source_ids"]])}))
        references=uniq([k,*[s for x in [*d,*supporting] for s in x.get("source_ids",[]) if s in self.sources]])
        native_worked=any(x["kind"] in {"solution","method"} for x in proof)
        result={"status":"ok","id":k,"source_id":k,"owner_id":k,**source,"record":{a:q[a] for a in
                ("chapter","collection","year","number","exam_id","group","question_type","parent_id","children","solution_source","section_source","section_title","section_topics","section_topic_exception","printed_parts") if a in q},
                "text":statement,"statement":statement,"stem":statement,
                "pdf_physical_page":source.get("page") if q.get("source_type")=="past_exam" else None,
                "solution":"\n\n".join(texts("solution","method")),"alternatives":texts("alternative"),
                "answers":texts("answer"),"editor_notes":texts("editor_note"),"notices":texts("notice"),
                "has_worked_solution":native_worked if include_solution else None,
                "solution_ref":self._shared_owner(k) if include_solution else None,
                "solution_owner_id":(self._shared_owner(k) or (k if native_worked else None)) if include_solution else None,
                "chunks":[self._row(x) for x in d],"supporting_chunks":supporting,
                "supporting_solution_refs":list(owner.get("explicit_solution_crossrefs",[])) if include_solution else [],"source_ids":references,
                "sources":{s:self._source(s) for s in references},"graph_version":self.graph_version}

        if "printed_parts" in result["record"]:
            result["record"]["printed_parts"]=[{a:p[a] for a in ("printed_part","anchor_status","href","source_path","question_lines") if a in p}
                for p in q["printed_parts"]]
        if matched and matched[0]==k and matched[1]:
            from .book_topics import excerpt_part
            return excerpt_part(result,matched[1],include_solution)
        return result

    def _exam_fact(self,k):
        q=self.q[k];s=self._source(k)
        return {"id":k,"source_id":k,"title":s.get("title",k),"href":s.get("href"),
                "pdf_physical_page":q["page"],"page":q["page"],"collection":q["collection"],"year":q["year"],
                "paper_id":q["exam_id"],"number":q["number"],"group_id":q.get("group") or k,
                "chapter":q["chapter"],"source_type":"past_exam","has_original_solution":q.get("solution_source")=="exam"}

    def _stat_target(self,target):
        if isinstance(target,dict):target=target.get("id") or target.get("target") or target.get("label")
        if not isinstance(target,str) or not target.strip():return []
        exact=[k for k in self.resolve_exact(target) if k in self.n]
        if exact:return exact
        a=unpad(target)
        return [k for k,n in self.n.items() if a and a in {unpad(x) for x in [n["n"],*n.get("a",[])]}]

    def exam_stats(self,target,*,collections=None,year_start=None,year_end=None,chapter=None,include_related=True):
        scope=_scope(chapter=chapter,collections=collections,year_start=year_start,year_end=year_end)
        if scope is None:return {"status":"invalid_scope"}
        ids=self._stat_target(target)
        if len(ids)!=1:
            return {"status":"ambiguous" if ids else "not_found","scope":scope,
                    "candidates":[{"id":k,"title":self.n[k]["n"],"href":self._source(k).get("href")} for k in ids]}
        target=ids[0]
        books=sorted(k for k,q in self._papers.items() if _exam_scope(q,scope,chapter=False))
        # A subject chapter is a concept filter. Exams are whole papers; their historical
        # single chapter classification must not hide solutions drawing on another chapter.
        population={k:q for k,q in self.q.items() if q.get("source_type")=="past_exam" and _exam_scope(q,scope,chapter=False)}
        family_ch=self.n[target].get("c")
        def involves_ch(q):
            return q.get("chapter")==scope["chapter"] or any(self.n.get(t,{}).get("c")==scope["chapter"]
                for r in (*STAT_ROLES,"related","printed_alternatives") for t in q.get(r,[]))
        all_q=(population if scope["chapter"] is None or scope["chapter"]==family_ch else
               {k:q for k,q in population.items() if involves_ch(q)})
        def totals(rows):
            return {"occurrences":len(rows),"papers":len({x["paper_id"] for x in rows}),"groups":len({x["group_id"] for x in rows})}
        def against(topic):
            bins={role:[] for role in (*STAT_ROLES,"printed_alternatives","possible_alternatives","reviewed_methods")}
            other=[];unverified=[];reviewed={}
            for k,q in all_q.items():
                a=q.get("_audit",{});printed=topic in q.get("printed_alternatives",[])
                signs=[r for r in STAT_ROLES if topic in q.get(r,[])]
                if not signs and not printed and not any(topic in q.get(r,[]) for r in ("related","supp_refs","warnings")):continue
                card=self._exam_fact(k);safe=topic not in a.get("exclude_example_topics",[])
                card={**card,"example_suitable":safe}
                for r in signs:
                    if r=="methods" and (not card["has_original_solution"] or topic in a.get("unreliable_printed_methods",{})):
                        unverified.append(card);continue
                    info={**card,"role":r,"basis":"archive_role_v2"}
                    if r=="methods" and topic in a.get("verified_methods",{}):
                        info.update(basis="checked_original_solution",step=a["verified_methods"][topic])
                        reviewed[k]=dict(info,role="reviewed_methods")
                    bins[r].append(info)
                if printed:bins["printed_alternatives"].append({**card,"role":"printed_alternatives",
                    "basis":"printed_solution_alternative","step":a.get("printed_alternatives",{}).get(topic,"")})
                if "alternatives" in signs and not printed:bins["possible_alternatives"].append({**card,
                    "role":"possible_alternatives","basis":"other_alternative","step":a.get("alternative",{}).get(topic,"")})
                if not signs and not printed:other.append({**card,"role":"related_only","basis":"graph_annotation"})
            for card in checked_methods(self,topic,all_q):
                q=all_q[card["id"]];a=q.get("_audit",{})
                if topic in a.get("exclude_example_topics",[]) or topic in q.get("printed_alternatives",[]) and topic not in q.get("methods",[]):continue
                reviewed.setdefault(card["id"],{**card,"example_suitable":True})
            bins["reviewed_methods"]=list(reviewed.values())
            byid={c["id"]:c for c in bins["methods"]}
            for key,val in reviewed.items():byid.setdefault(key,dict(val,role="methods"))
            bins["methods"]=list(byid.values())
            for role,records in bins.items():
                records.sort(key=lambda a:(a.get("example_suitable",True),a["year"],a["paper_id"],a["page"],a["number"]),reverse=True)
            return {role:{**totals(records),"items":records,"counted_as_main":role=="main"}
                    for role,records in bins.items()} | {"related_only":{"items":other,"counted_as_main":False},
                      "method_unverified":{"items":unverified,"counted_as_main":False}}
        related=[]
        if include_related and target.startswith("supp-"):
            for edge_id in self.adj.get(target,()):
                edge=self.edge_map[edge_id]
                if edge["type"]!="graph" or edge["relation"]!="补充结论":continue
                peer=edge["a"] if edge["b"]==target else edge["b"]
                if peer in self.n and peer.startswith(("C","M")):
                    related.append({"id":peer,"title":self.n[peer]["n"],"edge_id":edge_id,
                      "edge":{"relation":edge["relation"],"condition":edge["condition"],
                              "explanation":edge["explanation"],"source_ids":edge["source_ids"]},
                      "same_chapter":self.n[peer]["c"]==self.n[target]["c"],
                      "roles":against(peer),"merged_into_target":False})
        related.sort(key=lambda x:(not x["same_chapter"],x["id"]))
        denom_cards=[self._exam_fact(k) for k in population]
        return {"status":"ok","target":{"id":target,"title":self.n[target]["n"],"href":self._source(target).get("href")},
                "scope":scope,"scope_papers":books,"denominator":{**totals(denom_cards),"papers_in_scope":len(books)},
                "roles":against(target),"linked_topics":related,
                "similar":{"computed":False,"items":[],"counted_as_main":False},
                "count_basis":"canonical archive annotations only; roles are separate and may overlap; similar results are never counted"}


    def _allowed(self,domain,kinds,scope,include_solution):
        if kinds is not None:
            if isinstance(kinds,str):kinds=[kinds]
            kinds=set(kinds)
            if kinds-SOURCE_KINDS:return None
        else:
            kinds=set(SOURCE_KINDS)-{"relation"}
        if not include_solution:kinds&=HINT_KINDS
        allowed=set()
        for k,d in self.docs.items():
            past=d["source_type"]=="past_exam"
            if (domain=="exam" and not past) or (domain=="textbook" and past) or d["kind"] not in kinds:
                continue
            if past and not _exam_scope(self.q.get(d["owner_id"],{}),scope):continue
            if not past and scope["chapter"] is not None and scope["chapter"]!=d["chapter"]:continue
            allowed.add(k)
        return allowed

    def _lexical(self,query,allowed):
        score=defaultdict(float)
        qs=Counter(tokens(query))
        for t,fq in qs.items():
            idf=self._idf.get(t,0)
            weight=idf*(1+math.log1p(fq-1))
            for k,f in self._post.get(t,{}).items():
                if k not in allowed:continue
                length=self._doclen[k]/self._avg
                score[k]+=weight*2.3*f/(f+1.3*(.28+.72*length))
        return score

    def _formula_scores(self,query,pool,allowed):
        fs=formulas(query)
        candidates=set(pool)
        for fx in fs:
            candidates.update(self._formula_index.get(fx,()) & allowed if isinstance(self._formula_index.get(fx),set) else ())
        out={}
        for k in candidates:
            val,kind,matched=formula_signal(fs,self.docs[k]["formula_tokens"])
            if val:out[k]=(float(val),kind,matched)
        return out

    def _dense(self,queries,allowed,trace):
        if not self._dense_enabled or self.persistence!="sqlite":
            trace["dense"]="no_vector_index";return {}
        try:
            import numpy as np
            with self._mutex:
                if self._dense_matrix is None:
                    with closing(connect(self.path,read_only=True)) as db:
                        db.execute("BEGIN")
                        self._dense_matrix=vector_matrix(db)
                        db.rollback()
                keys, matrix=self._dense_matrix
            if not keys:
                trace["dense"]="no_vectors_available";return {}
            t0=monotonic()
            # Contents of these exact strings are never logged or stored outside the approved API.
            instruction=[f"Instruct: Retrieve the evidence or worked exercise relevant to this calculus question.\nQuery: {t}" for t in queries]
            cache_key=tuple(instruction)
            with self._mutex: raw=self._embed_cache.get(cache_key)
            if raw is None:
                raw=self.provider.embed(instruction)
                if len(raw)!=len(queries):raise ValueError("invalid query embedding count")
                with self._mutex:
                    self._embed_cache[cache_key]=raw
                    if len(self._embed_cache)>48:self._embed_cache.popitem(last=False)
                trace["model_calls"].append({"operation":"embedding","requested_model":EMBED_MODEL,
                      "served_model":getattr(self.provider,"served_models",{}).get("embedding"),
                      "query_parts":len(instruction),"elapsed_ms":_seconds(t0)})
            else:trace["query_embedding_cache_hit"]=True
            query=np.asarray(raw,dtype="float32")
            norms=np.linalg.norm(query,axis=1)
            if query.shape!=(len(queries),DIMENSION) or np.any(norms<=0) or not np.all(np.isfinite(query)):
                raise ValueError("invalid query embedding dimensions")
            scores=matrix @ (query/norms[:,None]).T
            found={}
            for col in range(len(queries)):
                count=0
                for i in np.argsort(-scores[:,col],kind="stable"):
                    ids=[k for k in self._hash_docs.get(keys[int(i)],[]) if k in allowed]
                    if not ids:continue
                    for k in ids:found[k]=max(float(scores[i,col]),found.get(k,-1.0))
                    count+=1
                    if count>=80:break
            trace["dense"]="full_source_vectors";trace["vectors_active"]=len(keys)
            return found
        except (ProviderError,ValueError,ImportError,sqlite3.Error,OSError) as exc:
            trace["dense"]="degraded";trace["model_errors"].append({"op":"embedding","code":getattr(exc,"code",type(exc).__name__)})
            return {}

    def _graph_candidates(self,query,anchors,allowed,seed_docs=()):
        known=[];paths=[]
        for a in anchors:
            if a in self.n:known.append(a)
            else:
                q=self.q.get(a,{})
                known+=q.get("main",[])+q.get("methods",[])+q.get("section_topics",[])
        plain=unpad(query)
        strong=[k for k,_ in self.base.term_match(query) if
                any(len(s)>=3 and s in plain for s in self.base.names.get(k,[]))]
        inferred=uniq(self.docs[d]["owner_id"] for d in seed_docs if self.docs[d]["kind"] in {"definition","conclusion"}
                 and self.docs[d]["owner_id"] in self.n)
        known=uniq([*known,*strong,*inferred[:3]])[:9]
        bonus={}
        safe={"适用方法","补充结论","前章铺垫 → 后章复用","跨章类比与延伸","易错警示","前置依赖","解法联系"}
        for n in known:
            for d in self.q_sources.get(n,[]):
                if d in allowed:bonus[d]=max(.55,bonus.get(d,0))
            for eid in self.adj.get(n,[]):
                e=self.edge_map[eid];peer=e["b"] if e["a"]==n else e["a"]
                if e["type"]=="graph" and e["relation"] in safe:
                    for d in self.q_sources.get(peer,[]):
                        if d in allowed:bonus[d]=max(.18,bonus.get(d,0))
                    paths.append((n,peer,eid))
                elif e.get("role") in {"section_topics","printed_part_topics"} and peer in self.q and (n in anchors or n in strong):
                    # Browse a topic through its actual classroom section; weak candidate only.
                    for d in self.q_sources.get(peer,[]):
                        if d in allowed and self.docs[d]["kind"]=="stem":bonus[d]=max(.12 if e["role"]=="printed_part_topics" else .08,bonus.get(d,0))
                    paths.append((n,peer,eid))
                elif e["type"]=="role" and e.get("role") in {"main","methods","alternatives","related","prerequisites"} and peer in self.q:
                    for d in self.q_sources.get(peer,[]):
                        if d in allowed and self.docs[d]["kind"] in {"stem","solution","method"}:
                            bonus[d]=max(.28 if e["role"] in {"main","methods"} else .19,bonus.get(d,0))
                    paths.append((n,peer,eid))
        return bonus,paths

    def _family(self,docid):
        owner=self.docs[docid]["owner_id"]
        return self.owners.get(owner,{}).get("parent_id") or self.q.get(owner,{}).get("parent_id") or owner

    def _parents(self,order,allowed,anchors,raw):
        families=defaultdict(dict)
        for k in order[:20]:
            owner=self.docs[k]["owner_id"]; family=self._family(k)
            if owner==family or owner in anchors or family not in self.q:continue
            families[family].setdefault(owner,k)
        chosen=[]
        for family,members in families.items():
            if len(members)<2 or any(x in anchors for x in self.q[family].get("children",[])):continue
            stems=[k for k in self.q_sources.get(family,()) if k in allowed and self.docs[k]["kind"]=="stem"]
            if not stems:continue
            k=max(stems,key=lambda z:raw.get(z,0))
            strength=max(raw[x] for x in members.values())
            raw[k]=max(raw.get(k,0),.94*strength)
            chosen.append((k,len(members),strength))
        return sorted(chosen,key=lambda p:(-p[1],-p[2],p[0]))[:2]

    def _example_pair(self,docid):
        d=self.docs[docid];key=d["owner_id"]
        return bool(key in self.q and d["kind"] in {"stem","solution","method"} and
                    any(s["kind"] in {"solution","method"} for s in self._proof_docs(key)) and
                    any(s["kind"]=="stem" for s in self._owned_chunks(key)))

    def _records(self,ids):
        return [{"id":k,"owner_id":self.docs[k]["owner_id"],"kind":self.docs[k]["kind"],
                 "source_id":self.docs[k]["source_id"]} for k in ids if k in self.docs]

    def _packed_paths(self,potentials,picked):
        out=[];seen=set();covered=defaultdict(list);edgekeys={}
        for k in picked:
            d=self.docs[k]
            covered[d["owner_id"]].append(k)
        for a,b,eid in potentials:
            if eid in seen or b not in covered:continue
            edge=self.edge_map[eid]
            if not all(s in self.sources for s in edge["source_ids"]):continue
            seen.add(eid);edgekeys[eid]=edge
            out.append({"id":"qa2:"+eid,"nodes":[a,b],"node_ids":[a,b],"edges":[eid],"edge_ids":[eid],
                        "hops":1,"source_ids":edge["source_ids"],"evidence_ids":covered[b],
                        "basis":"canonical_graph_path"})
            if len(out)>=8:break
        return out,edgekeys


    def search(self,query,*,domain="textbook",chapter=None,kinds=None,collections=None,year_start=None,year_end=None,
               top_k=8,source_ids=(),include_solution=True,use_models=True,selected_text="",include_candidates=False,
               with_graph=True,with_bundles=True,coverage_policy="classic"):
        start=monotonic()
        trace={"version":self.version,"model_calls":[],"model_errors":[],"stages":{},"embedding_index":self.index_meta.get("keys_validated",0),
               "budget":{"coarse":30,"returned":max(1,min(int(top_k),12))},"graph_candidates":bool(with_graph)}
        status=lambda s:{"status":s,"results":[],"evidence":[],"hits":[],"sources":{},"trace":trace}
        if coverage_policy not in {"balanced","classic"}:return status("invalid_coverage_policy")
        balanced=coverage_policy=="balanced"
        trace["coverage_policy"]=coverage_policy;trace["coverage_added"]=[]
        if not isinstance(query,str) or not isinstance(selected_text,str) or domain not in {"all","textbook","exam"}:
            return status("invalid_query")
        scope=_scope(chapter=chapter,collections=collections,year_start=year_start,year_end=year_end)
        if scope is None:return status("invalid_scope")
        allowed=self._allowed(domain,kinds,scope,include_solution)
        if allowed is None:return status("invalid_kinds")
        if not allowed:return status("empty_scope")
        if not query.strip() and not selected_text.strip() and not source_ids:return status("empty_query")
        if len(query)+len(selected_text)>18000:return status("selection_limit")
        auto=self.resolve_exact(query)
        if isinstance(source_ids,str):source_ids=[source_ids]
        anchors=uniq([k for k in [*source_ids,*auto] if k in self.sources])
        # The partition of the raw user/selection across model-side query chunks is lossless.
        joint=query+"\n\n[教材选区]\n"+selected_text if selected_text.strip() else query
        parts=[x for _,_,x in split_body(joint,limit=3900) if x.strip()] or [query.strip()]
        facets=distinct_focuses(query) if balanced else []
        semantic_queries=uniq([*parts,*facets])
        needs_example=balanced and include_solution and asks_example(query)
        trace["facets"]=[len(p) for p in facets]
        trace.update({"scope":scope,"selected_text_chars":len(selected_text),"query_chars":len(joint),
                      "query_parts":[len(x) for x in parts],"exact_anchors":anchors,"allowed_chunks":len(allowed)})
        lexical=self._lexical(joint,allowed)
        # Preserve a short question's signal when it is accompanied by a large selected proof.
        if selected_text and query.strip():
            for k,s in self._lexical(query,allowed).items():
                lexical[k]+=.65*s
        ranked_lex=sorted(lexical,key=lambda k:(-lexical[k],k))[:120]
        fm=self._formula_scores(joint,ranked_lex[:85],allowed)
        ranked_fm=sorted(fm,key=lambda k:(-fm[k][0],k))
        dense=self._dense(semantic_queries,allowed,trace) if use_models and self.provider is not None else {}
        if not (use_models and self.provider is not None):trace["dense"]="model_disabled"
        ranked_dense=sorted(dense,key=lambda k:(-dense[k],k))[:120]
        graph,possible_paths=self._graph_candidates(joint,anchors,allowed,seed_docs=[*ranked_lex[:8],*ranked_dense[:5]]) if with_graph else ({},[])
        anchored={}
        for s in anchors:
            for k in self.q_sources.get(s,[]):
                d=self.docs[k]
                if k in allowed:anchored[k]=.15 if d["kind"] in {"stem","definition","conclusion"} else .07 if d["kind"] in PROOF_KINDS else .02
            if include_solution:
                for d in self._proof_docs(s):
                    k=d["id"]
                    if k in allowed:anchored[k]=max(.066,anchored.get(k,0))
        raw=defaultdict(float)
        for i,k in enumerate(ranked_lex):raw[k]+=1.15/(12+i)
        for i,k in enumerate(ranked_dense):raw[k]+=1.03/(12+i)
        for i,k in enumerate(ranked_fm[:120]):
            strength,kind,_=fm[k]
            raw[k]+=min(1.1,strength/5)/(10+i)
        for k,v in graph.items():raw[k]+=.042*v
        for k,v in anchored.items():raw[k]+=v
        lexmax=max(lexical.values(),default=1)
        for k in raw:raw[k]+=.016*lexical.get(k,0)/lexmax
        facet_heads=[]
        for facet in facets:
            sem=self._lexical(facet,allowed)
            ranked=sorted(sem,key=lambda k:(-sem[k],KIND_ORDER[self.docs[k]["kind"]],k))
            narrow=[]; seen_families=set()
            for k in ranked:
                family=self._family(k)
                if family in seen_families:continue
                narrow.append(k);seen_families.add(family)
                if len(narrow)>=5:break
            if narrow:
                facet_heads.append(narrow)
                for i,k in enumerate(narrow):raw[k]+=.031/(i+1)
        recent=None
        if domain=="exam" and not anchors and with_graph and trace["budget"]["returned"]>=4:
            from .paper_scope import recent_topic_doc
            recent=recent_topic_doc(self,query,scope,allowed,raw)
            if recent:raw[recent]=max(raw[recent],max(raw.values(),default=0)*.65)
        ordered=sorted(raw,key=lambda k:(-raw[k],KIND_ORDER[self.docs[k]["kind"]],k))
        parents=self._parents(ordered,allowed,anchors,raw) if needs_example else []
        if parents:ordered=sorted(raw,key=lambda k:(-raw[k],KIND_ORDER[self.docs[k]["kind"]],k))
        reserved=uniq([k for k,_,_ in parents]+[k for ids0 in facet_heads for k in ids0[:2]])
        if recent and recent not in reserved:reserved.append(recent)
        head=list(reserved)
        owners=Counter(self.docs[k]["owner_id"] for k in head)
        families=Counter(self._family(k) for k in head)
        claimed=set(head)
        for k in ordered:
            if k in claimed:continue
            own=self.docs[k]["owner_id"];family=self._family(k)
            if owners[own]>=3 or balanced and families[family]>=4 and own not in anchors:continue
            owners[own]+=1;families[family]+=1;head.append(k);claimed.add(k)
            if len(head)>=30:break
        if len(head)<30:
            head+= [k for k in ordered if k not in head][:30-len(head)]
        trace["stages"]={"bm25":self._records(ranked_lex[:30]),"formula":self._records(ranked_fm[:30]),
                         "dense":self._records(ranked_dense[:30]),"candidates":self._records(head)}
        if not head:return status("no_match")
        reranks=defaultdict(float)
        usable=False
        if use_models and self.provider is not None:
            payload=[self.docs[k]["semantic_text"] for k in head]
            for part in parts:
                t0=monotonic()
                try:
                    answer=self.provider.rerank(part,payload,top_n=len(payload))
                    if len(answer)!=len(head) or len({m["index"] for m in answer})!=len(head):
                        raise ValueError("reranker incomplete")
                    order=sorted(answer,key=lambda x:(-x["relevance_score"],x["index"]))
                    for i,row in enumerate(order):
                        k=head[row["index"]]
                        reranks[k]=max(reranks[k],1.25/(10+i))
                    trace["model_calls"].append({"operation":"rerank","requested_model":RERANK_MODEL,
                       "served_model":getattr(self.provider,"served_models",{}).get("rerank"),"query_chars":len(part),
                       "documents":len(payload),"document_chars":sum(map(len,payload)),"elapsed_ms":_seconds(t0)})
                    usable=True
                except (ProviderError,ValueError,KeyError,IndexError,TypeError,OSError) as exc:
                    trace["model_errors"].append({"op":"rerank","code":getattr(exc,"code",type(exc).__name__)})
                    break
        order=sorted(head,key=lambda k:(-(.67*raw[k]+reranks.get(k,0)) if usable else -raw[k],KIND_ORDER[self.docs[k]["kind"]],k))
        picked=[];counts=Counter()
        limit=trace["budget"]["returned"];family_counts=Counter()
        for k in order:
            own=self.docs[k]["owner_id"]; hard=own in anchors;family=self._family(k)
            if not hard and (counts[own]>=2 or balanced and family_counts[family]>=2):continue
            picked.append(k);counts[own]+=1;family_counts[family]+=1
            if len(picked)>=limit:break
        if len(picked)<limit:
            picked+= [k for k in order if k not in picked][:limit-len(picked)]
        if balanced and limit>2:
            protected={picked[0],*[k for k in picked if self.docs[k]["owner_id"] in anchors]}
            def keep(k,role):
                if k not in picked:
                    for i in range(len(picked)-1,0,-1):
                        if picked[i] not in protected:
                            kicked=picked.pop(i);picked.append(k)
                            trace["coverage_added"].append({"role":role,"id":k,"instead_of":kicked})
                            break
                if k in picked:protected.add(k)
            if needs_example:
                reachable=[k for k in order if raw[k]>=.30*raw[order[0]] and self._example_pair(k)]
                representative=next((k for k,n,_ in parents if n>=3 and k in reachable and
                                     any(self._family(x)==self._family(k) for x in picked)),None)
                if representative:
                    keep(representative,"representative_parent_statement")
                elif not any(k in reachable for k in picked) and reachable:
                    keep(reachable[0],"paired_actual_exercise")
            protected_families=set()
            for lh in facet_heads:
                suitable=[k for k in order if k in lh and self._family(k) not in protected_families]
                if not suitable:continue
                current=next((k for k in picked if k in suitable),None)
                k=current or suitable[0]
                keep(k,"independent_focus")
                if k in picked:protected_families.add(self._family(k))
            trace["stages"]["facet_candidates"]=[self._records(k) for k in facet_heads]
        if recent and recent in order and all(self.docs[k]["owner_id"]!=self.docs[recent]["owner_id"] for k in picked):
            # Prefer replacing a duplicate excerpt. The original question and its solution are bundled.
            pos=next((i for i in range(len(picked)-1,0,-1) if counts[self.docs[picked[i]]["owner_id"]]>1),len(picked)-1)
            if pos>0:
                trace["coverage_added"].append({"role":"recent_topic","id":recent,"instead_of":picked[pos]})
                picked[pos]=recent
        refs=uniq(s for k in picked for s in self.docs[k]["source_ids"] if s in self.sources)
        result_rows=[]
        for k in picked:
            d=self.docs[k];row=self._row(d)
            row["scores"]={"bm25":round(lexical.get(k,0),5),"dense":dense.get(k),"formula":fm.get(k,(0,"",[]))[1],
                           "fused":round(raw[k],5),"rerank_rrf":reranks.get(k)}
            if with_bundles and d["owner_id"] in self.q:
                owner=d["owner_id"]
                # Keep a same-owner pair available without letting candidate proof displace its own prompt.
                pool=[*self._owned_chunks(owner),*self._proof_docs(owner)] if include_solution else self._owned_chunks(owner)
                add=[]
                for kinds0 in ({"stem"},{"solution","method"}) if include_solution else ({"stem"},):
                    want=[x for x in pool if x["kind"] in kinds0]
                    if want:
                        x=max(want,key=lambda x:(x["id"]==k,x["owner_id"]==owner,raw.get(x["id"],0),-len(x["text"])))
                        if x["id"]!=k:add.append(self._row(x))
                if add:
                    row["bundle"]=add
                    refs=uniq([*refs,*[s for x in add for s in x.get("source_ids",[]) if s in self.sources]])
            result_rows.append(row)
        paths,edge_map=self._packed_paths(possible_paths,picked)
        trace["stages"]["reranked"]=self._records(order);trace["stages"]["returned"]=self._records(picked)
        trace["rerank"]="full_source_text" if usable else "offline_lexical_formula"
        trace["elapsed_ms"]=_seconds(start)
        return {"status":"ok","results":result_rows,"hits":result_rows,"evidence":result_rows,
                "sources":{s:self._source(s) for s in refs},"paths":paths,"edge_map":edge_map,"root_ids":anchors,
                "graph_version":self.graph_version,"trace":trace,
                **({"candidate_rows":[self._row(self.docs[k]) for k in order]} if include_candidates else {})}
