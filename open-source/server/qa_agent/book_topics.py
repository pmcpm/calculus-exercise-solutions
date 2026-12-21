"""Directory alignment, kept separate from question/solution and archive evidence."""
from __future__ import annotations
import hashlib
import json
from collections import Counter
from pathlib import Path

ROLES = ("main", "methods", "prerequisites", "alternatives", "warnings", "related")
VERSION = "book-section-topics-20261220.1"

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def uniq(values):
    return list(dict.fromkeys(values))

def role_state(row):
    return {role: list(row.get(role, ())) for role in ROLES}

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def scope_of(row):
    if row["section"].startswith("zongxiti"):
        return "chapter_review"
    return "editor_extension" if any(t in row["title"].split("·",1)[-1] for t in ("推广","拓展")) else "regular"

def directory_ids(section, row, key=None):
    # A section with several branches is not a claim that every problem uses every branch.
    used = set(row.get("main", ())) | set(row.get("methods", ()))
    drop=set(section.get("exceptions",{}).get(key,{}).get("drop_shared",()))
    return uniq([*(t for t in section.get("shared",()) if t not in drop), *(x for x in section.get("facets",()) if x in used)])

def apply_checks(questions, nodes, corrections):
    seen = set(); changes = {}
    for fix in corrections:
        key = fix["id"]
        if key in seen: raise ValueError("duplicate review record: "+key)
        seen.add(key)
        q = questions.get(key, {})
        if q.get("source_type")!="textbook_exercise": raise ValueError("not a textbook row: "+key)
        old = role_state(q)
        if not fix.get("evidence","").strip(): raise ValueError("missing evidence: "+key)
        for action in ("remove","add"):
            for role, ids in fix.get(action,{}).items():
                if role not in ROLES or not isinstance(ids,list) or not set(ids)<=nodes.keys():
                    raise ValueError("invalid role or graph node: "+key+" "+str((role,ids)))
                values = list(q.get(role, ()))
                if action=="remove":
                    unknown=set(ids)-set(values)
                    if unknown: raise ValueError(f"stale removal {key} {role}: {unknown}")
                    values=[i for i in values if i not in ids]
                else: values=uniq(values+ids)
                q[role]=values
        if not q.get("main"):raise ValueError("no main topic after review: "+key)
        if old!=role_state(q): changes[key]={"before":old,"after":role_state(q),"evidence":fix["evidence"]}
    return changes

def apply_book_topics(root, questions, nodes):
    p=Path(root)/"kg/curation/book_topics"
    if not (p/"catalog.json").is_file():return {"version":None,"sections":{},"changes":{},"counts":{}}
    full=load(p/"catalog.json");sections=full["sections"]
    for term,aliases in full.get("term_aliases",{}).items():
        if term not in nodes:raise ValueError("unknown term alias owner: "+term)
        nodes[term]["a"]=uniq([*nodes[term].get("a",()),*aliases])
    for slug,s in sections.items():
        if not set(s["shared"]+s["facets"])<=nodes.keys():raise ValueError("unknown directory graph ID: "+slug)
    sidecar=p/"corrections.json"
    reviewed=load(sidecar) if sidecar.is_file() else {"items":[]}
    items=reviewed.get("items",[])
    for fix in items:
        if "baseline_roles_sha256" in fix and digest(role_state(questions.get(fix["id"],{})))!=fix["baseline_roles_sha256"]:
            raise ValueError("review source changed: "+fix["id"])
    changes=apply_checks(questions,nodes,items)
    # Remove stale curated *examples* only if their previously asserted original usage was explicitly corrected.
    for k,v in changes.items():
        former=set(v["before"]["main"]+v["before"]["methods"]);current=set(v["after"]["main"]+v["after"]["methods"])
        for t in former-current:
            for bucket in ("r","x"):
                if k in nodes[t].get(bucket,[]):nodes[t][bucket]=[y for y in nodes[t][bucket] if y!=k]
    parts=p/"printed_parts.json"
    if parts.is_file():
        for z in load(parts)["items"]:
            par=questions.get(z["parent_id"],{})
            if par.get("source_type")!="textbook_exercise" or not set(z["verified_topic_ids"])<=nodes.keys():
                raise ValueError("invalid parent-only printed part: "+str(z))
            par.setdefault("printed_parts",[]).append({k:z[k] for k in ("printed_part","verified_topic_ids","evidence","href","anchor_status","source_path","question_lines","solution_lines","source_stem","source_solution") if k in z})
    stems=p/"stem_repairs.json"
    if stems.is_file():
        for z in load(stems)["items"]:
            par=questions.get(z["id"],{})
            if par.get("source_type")!="textbook_exercise" or digest(par.get("stem",""))!=z["baseline_stem_sha256"]:
                raise ValueError("changed source stem: "+z["id"])
            par["stem"]=par["tex"]=par["repaired_stem"]=z["stem_tex"]
    missing=set();counts=Counter()
    for key,q in questions.items():
        if q.get("source_type")!="textbook_exercise":continue
        slug=q["section"]; scope=scope_of(q); counts[scope]+=1
        if scope=="chapter_review":continue
        if slug not in sections:missing.add(slug);continue
        s=sections[slug]
        q["section_source"]="section:"+slug
        q["section_title"]=s["title"]
        q["section_topics"]=directory_ids(s,q,key)
        if key in s.get("exceptions",{}):q["section_topic_exception"]=s["exceptions"][key]["evidence"]
    if missing:raise ValueError("unmapped book sections: "+str(sorted(missing)))
    return {"version":VERSION,"sections":sections,"changes":changes,"counts":dict(counts)}

def align_document(doc, row, nodes, changed):
    if not row or row.get("source_type")!="textbook_exercise":return []
    if row.get("repaired_stem") and doc.get("kind")=="stem":
        # One verified small-question stem had lost a displayed condition. The index stores only its old prefix.
        doc["text"]=doc["tex"]=row["repaired_stem"]
    if changed:
        # SQLite full-text bytes and vectors stay immutable; repair stale role metadata after reading.
        rm=dict(doc.get("role_map") or {})
        for r in ROLES:
            if row.get(r):rm[r]=list(row[r])
            else:rm.pop(r,None)
        doc["role_map"]=rm
        terms=uniq(x for xs in rm.values() for x in xs if x in nodes)
        doc["terms"]=terms
        doc["topic_names"]=uniq(nodes[x]["n"] for x in terms if not x.startswith(("P","supp-")))
    if not row.get("section_source"):return []
    doc["section_source"]=row["section_source"];doc["section_topics"]=row["section_topics"]
    if doc.get("kind")!="stem":return []
    return [*([row["section_title"]] if not row.get("section_topic_exception") else []),*[nodes[x]["n"] for x in row["section_topics"]]]

def section_fact(row, nodes):
    if not row or not row.get("section_source"):return None
    return {"kind":"textbook_section_context","source_id":row["section_source"],
        "title":row["section_title"],"topics":[{"id":i,"title":nodes[i]["n"]} for i in row["section_topics"]],
        "role":"目录所属主题；不作为原解采用某方法或历年考频的依据"}

def book_address(corpus, value, reader_section=None):
    """Resolve real printed question numbers, including starred rows and source-confirmed unsplit leaves.
    Never let an editorial example with a matching ordinal replace a numbered exercise.
    Returns the actual hyperlink-bearing id, optionally with an explicitly qualified parent-only part.
    """
    import re,unicodedata
    from scripts.qa_v2_tex_corpus import normalize_book_ref,section_name,number,NUM
    raw=unicodedata.normalize("NFKC",str(value or "")).strip()
    if not raw:return None
    norm=lambda txt,sec=None:normalize_book_ref(txt,sec,root=corpus.root)
    # Do not infer identities from text matches across several references.
    inner=re.search(r"(?P<prefix>.*(?:-s[0-9]+|\([0-9一二三四五六七八九十]+\)|[0-9一二三四五六七八九十]+\s*(?:小问|小题)))\s*(?:的|中|第|种|情况|情形|\s)*\((?P<part>i{1,3}|iv|v)\)",raw,re.I)
    if inner:
        resolved=book_address(corpus,inner["prefix"],reader_section)
        if resolved and resolved[0] in corpus.q:
            for p in corpus.q[resolved[0]].get("printed_parts",()):
                if p["printed_part"].strip().strip("()（）").lower()==inner["part"].lower():return (resolved[0],p)
        return (None,None)
    exact=norm(raw,reader_section)
    if exact is not None and exact in corpus.q:return (exact,None)
    expr=rf'(?P<sec>(?:习题\s*|xiti)?\d+\s*[-–—]\s*\d+|(?:总习题|zongxiti)\s*{NUM})\s*(?:[,，:：]\s*)?\s*(?:的\s*)?(?:第\s*|q\s*-?)?(?P<num>{NUM})\s*(?:题)?\s*(?:的\s*)?(?:第\s*)?(?:\(\s*(?P<part>{NUM})\s*\)|(?P<part2>{NUM})\s*(?:小问|小题|问))'
    candidates=list(re.finditer(expr,raw))
    rel=rf'(?:第\s*)?(?P<num>{NUM})\s*(?:题)?\s*(?:的\s*)?(?:第\s*)?(?:\(\s*(?P<part>{NUM})\s*\)|(?P<part2>{NUM})\s*(?:小问|小题|问))'
    if len(candidates)>1:return None
    if candidates:
        m=candidates[0]; sec=section_name(m['sec'])
    elif (m:=re.fullmatch(r'(xiti\d+-\d+|zongxiti\d+)#(q|exam)-(\d+)-s(\d+)',raw)):
        direct=f"{m[1]}#{m[2]}-{int(m[3])}"; parent=norm(direct,reader_section)
        return _printed_child(corpus,parent,int(m[4]))
    elif reader_section and (m:=re.fullmatch(rel,raw)):
        sec=section_name(reader_section)
    elif reader_section and (hits:=list(re.finditer(r"第\s*"+rel,raw))) and len(hits)==1:
        sec=section_name(reader_section);m=hits[0]
    else:
        solo=list(re.finditer(rf'(?P<sec>(?:习题\s*|xiti)?\d+\s*[-–—]\s*\d+|(?:总习题|zongxiti)\s*{NUM})\s*(?:第\s*)?(?P<num>{NUM})\s*题',raw))
        if len(solo)==1 and not re.match(r'\s*(?:的\s*)?(?:第\s*)?(?:[(]|[一二三四五六七八九十0-9]+\s*问)',raw[solo[0].end():]):
            hit=norm(f"{section_name(solo[0]['sec'])}#q-{number(solo[0]['num'])}")
            if hit in corpus.q:return (hit,None)
        return None
    if not sec:return None
    num=number(m['num']); part=number(m['part'] or m['part2'])
    ident=norm(f"{sec}#q-{num}-s{part}")
    if ident in corpus.q:return (ident,None)
    return _printed_child(corpus,norm(f"{sec}#q-{num}"),part)

def _printed_child(corpus,parent,part):
    if parent not in corpus.q:return None
    for p in corpus.q[parent].get("printed_parts",()):
        if p["printed_part"].strip().strip("()（）").strip()==str(part):
            return (parent,p)
    return None

def excerpt_part(result, p, enabled):
    """A printed subpart whose only public anchor is the parent. No fake source id or sibling solution."""
    import re
    k=result["id"]
    def block(kind,text,lines):
        return {"id":f"{k}::printed-{p['printed_part']}::{kind}", "owner_id":k,"source_id":k,
            "source_ids":[k],"kind":kind,"role":"同一原题所印小问（链接定位到所属题）","text":text,
            "source_ref":{"path":p.get("source_path"),"lines":lines}}
    # A single authored line may contain a grid of adjacent stems. It is quoted as source context.
    prompt=p.get("source_stem") or result.get("statement",""); answer=p.get("source_solution") if enabled else None
    def split_parts(txt):
        # Match printed list markers at line starts only, never mathematical factors (x) inside a formula.
        marks=list(re.finditer(r'(?m)^\s*[（(]([0-9]+|i{1,3}|iv)[)）]\s*(?=\n|[^\W_])',txt or ""))
        if not marks:return ("",{})
        pieces={m[1].lower():(txt or "")[m.end():(marks[i+1].start() if i+1<len(marks) else len(txt))].strip() for i,m in enumerate(marks)}
        return (txt[:marks[0].start()].strip(),pieces)
    wanted=str(p["printed_part"]).strip("()（）").lower()
    parent_intro,_=split_parts(result.get("statement",""))
    own_intro,own=split_parts(prompt)
    if wanted in own:
        prompt="\n".join(dict.fromkeys(a for a in (parent_intro,own_intro,own[wanted]) if a))
    if re.fullmatch(r"i{1,3}|iv|v",wanted,re.I):
        # The source line often prints all main subquestions on one grid; use the already-selected, real leaf.
        source=result.get("statement","")
        def roman(txt):
            marks=list(re.finditer(r"(?<![A-Za-z\\])\((i{1,3}|iv|v)\)|(?m:^\s*(i{1,3}|iv|v)[.、])",txt,re.I))
            if not marks:return "",{}
            return txt[:marks[0].start()].strip(),{(m[1] or m[2]).lower():txt[m.end():(marks[i+1].start() if i+1<len(marks) else len(txt))].strip(" ,，；;\n") for i,m in enumerate(marks)}
        intro,conditions=roman(source)
        if wanted in conditions:prompt=intro.rstrip(" ,，；;")+"\n"+conditions[wanted]
        if answer:
            _,answers=roman(answer)
            if wanted in answers:answer=answers[wanted]
    if answer:
        _,pieces=split_parts(answer)
        if wanted in pieces:answer=pieces[wanted]
    chunks=[block("stem",prompt,p.get("question_lines"))] if prompt else []
    if answer:chunks.append(block("solution",answer,p.get("solution_lines")))
    meta={x:p[x] for x in ("printed_part","href","anchor_status","source_path","question_lines") if x in p}
    if enabled:meta.update({x:p[x] for x in ("verified_topic_ids","evidence","solution_lines") if x in p})
    return {**result,"record":{**{a:v for a,v in result.get("record",{}).items() if a not in ("children","printed_parts")}, "matched_printed_part":meta},
        "printed_part":meta,"text":prompt,"statement":prompt,"stem":prompt,"solution":answer or "",
        "answers":[],"alternatives":[],"editor_notes":[],"notices":[],"chunks":chunks,"supporting_chunks":[],
        "supporting_solution_refs":[],"has_worked_solution":bool(answer) if enabled else None}
