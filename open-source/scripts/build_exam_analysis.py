"""Rebuild agy's four analysis files using local, reviewable inputs. No API calls."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
KG = ROOT / "kg"
GROUPS = ("ai_midterm", "ai_final", "aii_midterm", "aii_final")
REFERENCE = dict(zip(GROUPS, ("2025-2026", "2025-2026", "2024-2025", "2024-2025")))
def check(ok, message):
    if not ok:
        raise ValueError(str(message))


def load_json(p):
    return json.loads(p.read_text(encoding="utf-8"))


def study_copy(key, exams):
    """Apply authored edits only after the historical counts have been computed."""
    changes = yaml.safe_load((KG/"curation"/"editions.yaml").read_text(encoding="utf8"))
    items = {q["id"]:q for e in exams for q in e["questions"]}
    decisions = []
    for qid, entry in changes.items():
        if not qid.startswith(key+"_"):
            continue
        q = items[qid]
        digest = sha256(json.dumps(q, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        check(entry["source_sha256"] == digest and entry["page"] == q["source_page"],
              f"{qid}: source changed; review the edit before reapplying")
        decisions.append(dict(exam_q_id=qid, **{f:entry[f] for f in ("item","status","change","page")}))
        if entry["status"] == "retained":
            continue
        q["edition"] = entry["status"]
        prompt = entry["prompt"]
        if q["question_type"] == "choice":
            opts = entry["options"]
            check(len(opts)==4 and entry["answer"] in "ABCD", qid)
            tail = "".join(f"\n({c}) {s}" for c,s in zip("ABCD", opts))
            q["options_tex"] = dict(zip("ABCD", opts))
        else:
            tail = ""
        q["practice_stem"] = prompt + ("（____）" if "answer" in entry else "") + tail
        q["stem"] = prompt + ("（"+entry["answer"]+"）" if "answer" in entry else "") + tail
        if "answer" in entry:
            q["inline_answer"] = entry["answer"]
            q["inline_answers"] = [entry["answer"]]
        if "solution" in entry:
            q["solution"] = entry["solution"]
            q["has_worked_solution"] = True
    return decisions


def render(key, corpus):
    exams = load_json(KG / "exams" / f"{key}_raw.json")
    source = KG / "curation"
    info = yaml.safe_load((source / f"{key}.yaml").read_text(encoding="utf-8"))
    tags = load_json(source / f"{key}_tags.json")
    bank, catalog = tags["questions"], tags["topics"]
    sections = {s["slug"]: s["textbook_title"] for s in corpus["sections"]}
    refs = {q["id"]: q for ex in corpus["exercises"] for q in [ex, *ex["subquestions"]]}
    check(info["collection"] == key and key == info["course"].lower()+"_"+info["term"], key)
    lookup = {v["topic"]: t for t, v in catalog.items()}
    for qid, fixes in info.pop("tag_overrides", {}).items():
        check(set(fixes) <= {"topics", "chapter", "difficulty", "qtype"}, fixes)
        if "topics" in fixes:
            bank[qid]["topic_ids"] = [lookup.get(t, t) for t in fixes.pop("topics")]
        bank[qid].update(fixes)
    qs = {q["id"]: q for e in exams for q in e["questions"]}
    check(len(qs) == sum(e["question_count"] for e in exams), key+" duplicate ID")
    check(qs.keys() == bank.keys(), qs.keys() ^ bank.keys())
    year = {e["exam_id"]: e["academic_year"] for e in exams}
    combined = [e["exam_id"] for e in exams if e["is_competition_combined"]]
    # Pending cases apply to the study edition. The seven legacy flags now have decisions.
    blocked = info.get("pending_review", {})
    check(blocked.keys() <= qs.keys(), blocked)
    by_topic, yearly, by_id = defaultdict(list), [], {}
    for e in exams:
        eid = e["exam_id"]
        check([q["q_num"] for q in e["questions"]] == list(range(1, e["question_count"]+1)), eid)
        summary = []
        for sec in e["sections"]:
            items = [q for q in e["questions"] if q["sec_num"] == sec["sec_num"]]
            check(len(items) == sec["question_count"] and items, eid)
            quota = Counter(bank[q["id"]]["chapter"] for q in items)
            summary.append(dict(section=sec["sec_num"], type=sec["question_type"],
                                count=len(items), required_count=sec["required_count"],
                                printed_points=sec["total_points"], points_basis=sec["points_basis"],
                                chapter_quota=dict(sorted(quota.items()))))
        yearly.append(dict(exam_id=eid, year=e["academic_year"], pages=e["pages"],
                           competition=e["is_competition_combined"], question_count=e["question_count"],
                           sections=summary, scoring_note=e["scoring_note"]))
        for q in e["questions"]:
            qid = q["id"]
            check(qid == f"{eid}#{q['sec_num']}-{q['q_num']}" and q["exam_id"]==eid, qid)
            check(q["stem"] and q["points"] and (q["solution"] or q["inline_answer"]), qid)
            check(e["pages"][0] <= q["source_page"] <= e["pages"][1], qid)
            if q["question_type"] in ("fill", "choice"):
                check("____" in q["practice_stem"] and q["inline_answer"], qid)
            label = bank[qid]
            check(label["chapter"] in range(1,11) and label["difficulty"] in range(1,6), qid)
            check(label["qtype"] in {"fill","choice","calc","proof","comprehensive"}, qid)
            ids = label["topic_ids"]
            check(ids and len(ids)==len(set(ids)) and set(ids) <= catalog.keys(), (qid, ids))
            for tid in ids:
                by_topic[tid].append(qid)
            by_id[qid] = dict(**label, pdf_page=q["source_page"], points=q["points"],
                              points_basis=q["points_basis"], has_worked_solution=q["has_worked_solution"],
                              review_required=qid in blocked)
    check(by_topic.keys() == catalog.keys(), catalog.keys() - by_topic.keys())
    blueprint = info["canonical_blueprint"]
    check(blueprint["total_points"] == sum(s["total_points"] for s in blueprint["sections"]) == 100, key)
    base = next(e for e in yearly if e["year"]==REFERENCE[key])
    blueprint["reference_exam_id"] = base["exam_id"]
    for s, actual in zip(blueprint["sections"], base["sections"], strict=True):
        check(s["count"] * s["points_each"] == s["total_points"] == actual["printed_points"], s)
        check(sum(s["chapter_quota"].values()) == s["count"] == actual["count"], s)
        check(s["chapter_quota"] == actual["chapter_quota"] and s["type"] == actual["type"], (s,actual))
    topics = []
    for tid, ids in by_topic.items():
        item = catalog[tid]
        check(item["sections"] and set(item["sections"]) <= sections.keys(), item)
        yr_counts = Counter(year[qs[x]["exam_id"]] for x in ids)
        types = Counter(bank[x]["qtype"] for x in ids)
        levels = [bank[x]["difficulty"] for x in ids]
        reg = [x for x in ids if qs[x]["exam_id"] not in combined]
        sample = []
        for qid in sorted(ids, key=lambda x: (x in blocked, qs[x]["exam_id"] in combined)):
            if qid not in blocked and qs[qid]["exam_id"] not in [qs[z]["exam_id"] for z in sample]:
                sample.append(qid)
        ordered = sample + [x for x in ids if x not in sample and x not in blocked]
        check(ordered, f"{tid}: all examples need review")
        note = item["notes"]
        if combined and len(reg) < len(ids):
            note += f"其中{len(ids)-len(reg)}题来自竞赛合考卷。"
        topics.append(dict(topic_id=tid, **{k:item[k] for k in ("topic","chapter","sections")},
            appearances=len(ids), exam_years_count=len(yr_counts),
            regular_appearances=len(reg), regular_exam_count=len({qs[x]["exam_id"] for x in reg}),
            typical_qtypes=[t for t, _ in types.most_common()],
            qtype_counts=dict(types.most_common()), difficulty_range=[min(levels), max(levels)],
            sample_exam_ids=ordered[:4], notes=note, year_counts=dict(yr_counts), exam_q_ids=ids))
    topics.sort(key=lambda t: (-t["appearances"], -t["exam_years_count"], t["chapter"], t["topic_id"]))
    final = key.endswith("final")
    check((25 <= len(topics) <= 40) if final else (20 <= len(topics) <= 35), key)
    pitfalls = info["classic_exam_pitfalls"]
    check((12 <= len(pitfalls) <= 18) if final else (10 <= len(pitfalls) <= 15), key)
    for entry in pitfalls:
        check(entry["sample_exam_ids"] and set(entry["sample_exam_ids"]) <= qs.keys(), entry)
    for link in info["textbook_origin_links"]:
        check(link["exam_q_id"] in qs and link["textbook_ref"] in refs, link)
        check(link["relation"] in ("exact","adapted","analogous","explicit"), link)
        link["href"] = refs[link["textbook_ref"]]["href"]
    notes = info["tail_notes_highlights"]
    check(Counter(x["year"] for x in notes) == Counter(e["academic_year"] for e in exams if e["tail_note"]), notes)
    methods = info["curated_method_boxes"]
    freq = Counter(qid for m in methods for qid in m["source_exam_ids"])
    check(set(freq) == {qid for qid,q in qs.items() if q["method_boxes"]}, (key, "method IDs"))
    for entry in methods:
        ids = entry["source_exam_ids"]
        check(ids and len(ids)==len(set(ids)), entry)
        count = 0
        for qid in ids:
            n = len(qs[qid]["method_boxes"])
            check(freq[qid] in (1,n), qid)
            count += n if freq[qid] == 1 else 1
        check(count == entry["count_in_pdf"], (count,entry))
    box_count = sum(len(e["method_boxes"]) for e in exams)
    check(sum(m["count_in_pdf"] for m in methods) == box_count, key)
    decisions = study_copy(key, exams)
    for d in decisions:
        by_id[d["exam_q_id"]]["editorial_status"] = d["status"]
    for link in info["textbook_origin_links"]:
        if qs[link["exam_q_id"]].get("edition") == "adapted":
            link["study_relation"] = "adapted"
    analysis = dict(collection=key, course=info["course"], term=info["term"],
        exam_count=len(exams), question_count=len(qs), coverage_chapters=info["coverage_chapters"],
        observed_chapters=sorted({v["chapter"] for v in bank.values()}), method_box_count=box_count,
        canonical_blueprint=blueprint, blueprint_evolution_notes=info["blueprint_evolution_notes"],
        counting_notes="按题号统计，同题可关联多个考点，单个考点每题只计一次。难度为1至5级的初步标注。年度分布按收录学年统计，常规统计剔除合考卷。章节配额按主章计，选做题均纳入考频。",
        competition_exam_ids=combined, high_frequency_topics=topics,
        method_box_count_basis=info.get("method_box_count_basis","计入重复印刷和指向其他页的框。按内容归类，同题可有多个框。"),
        curated_method_boxes=methods, textbook_origin_links=info["textbook_origin_links"],
        classic_exam_pitfalls=pitfalls, tail_notes_highlights=notes,
        review_required=[dict(exam_q_id=x, pdf_page=qs[x]["source_page"],reason=s) for x,s in blocked.items()],
        inline_answer_only=[x for x,q in qs.items() if not q["solution"]],
        annual_blueprints=yearly, schema_version="1.1", editorial_decisions=decisions,
        edition_notes="考频、教材关联及原页以原始汇编为准。练习题、答案和解析取 study。改编题沿用原题号，不重复计数。",
        sources=dict(study=f"kg/exams/{key}_study.json", study_pdf=f"kg/local/study/{key}.pdf",
                     raw=f"kg/exams/{key}_raw.json", annotations=f"kg/exams/{key}_annotations.json",
                     textbook="kg/corpus_parsed.json", pdf=f"kg/local/pdf/{key}.pdf",
                     version=exams[0]["source_version"], page_header_version=exams[0]["page_header_version"]))
    return analysis, by_id, exams


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify outputs without changing files")
    args = parser.parse_args()
    corpus = load_json(KG / "corpus_parsed.json")
    for section in corpus["sections"]:
        check(sha256((ROOT / section["rel_path"]).read_bytes()).hexdigest() == section["sha256"],
              f"{section['slug']} changed; rerun parse_tex_corpus.py")
    pending = {}
    for key in GROUPS:
        report, rows, study = render(key, corpus)
        pending[KG / "exams" / f"{key}_study.json"] = json.dumps(study, ensure_ascii=False, indent=2)+"\n"
        buf = yaml.safe_dump(report, allow_unicode=True, sort_keys=False, width=110, default_flow_style=False)
        check(yaml.safe_load(buf) == report, key)
        pending[KG / "work" / f"exam_analysis_{key}.yaml"] = buf
        pending[KG / "exams" / f"{key}_annotations.json"] = json.dumps(rows, ensure_ascii=False, indent=2)+"\n"
        print(key, len(rows), "questions,", len(report["high_frequency_topics"]), "topics,",
              len(report["textbook_origin_links"]), "textbook links,", report["method_box_count"], "boxes")
    edits = yaml.safe_load((KG/"curation/editions.yaml").read_text(encoding="utf8"))
    check(all(any(q.startswith(k+"_") for k in GROUPS) for q in edits), "unknown exam collection")
    for path, buf in pending.items():
        if args.check:
            check(path.read_text(encoding="utf-8") == buf, f"stale output: {path}")
        else:
            path.write_text(buf, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()

