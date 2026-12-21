"""Read-only independent census of raw TeX -> the refactor's evidence blocks."""
from pathlib import Path
import json,re,sys,argparse
from collections import Counter,defaultdict
from hashlib import sha256
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
R=ROOT/"kg/qa_v2_data"; Q=ROOT/"kg/local/stage2/questions.json"

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--out",type=Path);parser.add_argument("--runtime",action="store_true")
    args=parser.parse_args()
    def load(p):return json.loads(p.read_text("utf-8-sig"))
    rows=[json.loads(l) for l in (R/"textbook_blocks.jsonl").open(encoding="utf-8") if l.strip()]
    B={o["id"]:o for o in rows}; O=load(R/"textbook_owner_blocks.json"); exact={k for k,v in load(Q).items() if v["source_type"]=="textbook_exercise"}
    assert len(B)==len(rows) and set(O)==exact and len(exact)==2101
    sources={};blocks=defaultdict(list);owners=defaultdict(list);supps=defaultdict(list)
    for h in load(ROOT/"kg/corpus_parsed.json")["conclusions"]:
        supps[h["href"].split(".")[0]].append(h)
    errors=[];markers=Counter(); span_count=0
    for k,o in O.items():
        if not o["parent_id"]:owners[o["source"]].append(o)
        if any(i not in B or B[i]["owner_id"]!=k for i in o["block_ids"]):errors.append(("broken_owner_block",k))
        if seed:=o.get("solution_ref"):
            if seed not in O or not o["solution_block_ids"] or not all(
                i in B and B[i]["owner_id"]==seed and B[i]["kind"]=="solution" for i in o["solution_block_ids"]
            ):errors.append(("broken_shared_solution",k))
    for b in B.values():
        ref=b["source_ref"];p=ref["path"]
        if p not in sources:sources[p]=(ROOT/p).read_text("utf-8-sig")
        t=sources[p];fragment=[];end=-1
        for n in ref["spans"]:
            a,c=n["start"],n["end"];span_count+=1
            if not 0<=a<c<=len(t) or end>a or t.count("\n",0,a)+1!=n["line_start"] or t.count("\n",0,c-1)+1!=n["line_end"]:
                errors.append(("broken_span",b["id"],a,c))
            end=c; fragment.append(t[a:c]);blocks[p].append((a,c,b["kind"],b["id"]))
        if b["tex"] not in ("\n".join(fragment),"".join(fragment)):errors.append(("not_original_tex",b["id"]))
        if not (b.get("text") or "").strip():errors.append(("empty_displayable_block",b["id"]))
    for p,s in sources.items():
        for m in re.finditer(r"\\(gsqsolutionmarknote|gsqsolutiondisp|gsqsolutionlead|gsqsubdisp|gsqsolutionmark)\b",s):
            line=s[:m.start()].split("\n")[-1]
            if "%" in line:continue
            host=next((o for o in owners[p] if o["question_span"][0]<=m.start()<o["question_span"][1]),None)
            if not host:continue
            names={k for a,z,k,i in blocks[p] if a<=m.start()<z}
            if names&{"solution","method"}:
                markers[m[1]+"/"+",".join(sorted(names))]+=1;continue
            if m[1]=="gsqsolutionmark" and any(m.end()<=a<host["question_span"][1] and k in {"solution","method"} for a,z,k,i in blocks[p]):
                markers[m[1]+"/style_marker_followed_by_work"]+=1;continue
            pfx=s[m.start():m.start()+95]
            if m[1]=="gsqsolutionmarknote" and any(pfx in n["body_tex"] for n in supps[Path(p).stem]):
                markers[m[1]+"/supplement_separated"]+=1;continue
            errors.append(("uncovered_solution_marker",p,s.count("\n",0,m.start())+1,host["id"],m[1]))
    exact_ids=[]
    if args.runtime:
        from server.qa_agent.retrieval import Corpus
        c=Corpus(ROOT,dense=False)
        for text,section,want in [("习题 8-3 第 5 题第（2）小问",None,["xiti8-3#q-5-s2"]),
            ("习题8-3第5题的第（2）小问",None,["xiti8-3#q-5-s2"]),("第5题第（2）小问","xiti8-3",["xiti8-3#q-5-s2"]),
            ("5(2)","xiti8-3",["xiti8-3#q-5-s2"]),("第5题(2)","xiti8-3",["xiti8-3#q-5-s2"]),
            ("习题8-3第5题第(99)问",None,[]),("AII 期中 2024–2025 第 5 题",None,["aii_midterm_2024_2025#一-5"])]:
            got=c.resolve_exact(text,reader_section=section);exact_ids.append({"text":text,"section":section,"expected":want,"got":got})
            if got!=want:errors.append(("runtime_exact_anchor",text))
    o=O["xiti2-1#q-9"]
    a=[B[i] for i in o["solution_block_ids"] if B[i]["kind"]=="solution"]
    if not any(x["text"].count(r"\lim")>=2 and "1000!" in x["text"] for x in a):errors.append(("known_missing_macro","xiti2-1#q-9"))
    result={"schema":"qa-refactor-v2-independent-source-census","tex_files":len(sources),"exercise_records":len(O),
            "blocks":len(B),"source_spans":span_count,"roles":dict(Counter(x["kind"] for x in B.values())),
            "statuses":dict(Counter(x["solution_status"] for x in O.values())),"active_solution_markers":dict(markers),
            "true_shared":sum(bool(x.get("solution_ref")) for x in O.values()),"exact_checks":exact_ids,"errors":errors,
            "files_sha256":{p.name:sha256(p.read_bytes()).hexdigest() for p in (R/"textbook_blocks.jsonl",R/"textbook_owner_blocks.json",Q)}}
    if args.out:
        p=(ROOT/args.out).resolve();assert p.parent==(ROOT/"kg/benchmarks/results").resolve() and not p.exists()
        with p.open("x",encoding="utf8",newline="\n") as f:json.dump(result,f,ensure_ascii=False,indent=2);f.write("\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 1 if errors else 0
if __name__=="__main__":raise SystemExit(main())
