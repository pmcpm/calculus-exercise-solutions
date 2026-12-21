"""Extract and structure all 41 USTB past midterm/final exam papers from the 4 PDFs."""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_PDFS = {
    "ai_midterm": {
        "path": ROOT / "kg" / "local" / "pdf" / "ai_midterm.pdf",
        "course": "AI",
        "term": "midterm",
        "label": "高等数学 AI 历年期中试卷",
        "version": "v3.4.0",
    },
    "ai_final": {
        "path": ROOT / "kg" / "local" / "pdf" / "ai_final.pdf",
        "course": "AI",
        "term": "final",
        "label": "高等数学 AI 历年期末试卷",
        "version": "v0.8.3",
    },
    "aii_midterm": {
        "path": ROOT / "kg" / "local" / "pdf" / "aii_midterm.pdf",
        "course": "AII",
        "term": "midterm",
        "label": "高等数学 AII 历年期中试卷",
        "version": "v1.3.5",
    },
    "aii_final": {
        "path": ROOT / "kg" / "local" / "pdf" / "aii_final.pdf",
        "course": "AII",
        "term": "final",
        "label": "高等数学 AII 历年期末试卷",
        "version": "v2.4.0",
    },
}

# Normalize ONLY Unicode Mathematical Alphanumeric Symbols (U+1D400..U+1D7FF) and letterlike math
def normalize_math_unicode(text: str) -> str:
    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        if 0x1D400 <= cp <= 0x1D7FF or ch in ("ℎ", "ℝ", "ℕ", "ℤ", "ℚ", "ℂ", "ℓ", "ℯ", "ⅈ"):
            out.append(unicodedata.normalize("NFKC", ch))
        elif ch == "\uf19d":
            out.append("【方法框】")
        elif ch == "\u2212":  # minus sign
            out.append("-")
        else:
            out.append(ch)
    s = "".join(out)
    # Clean stray combining vector arrows that split across lines
    s = re.sub(r"\u20d7+", "→", s)
    return s


def extract_clean_page_text(page: pymupdf.Page) -> str:
    """Keep PDF line geometry until question and solution boundaries are identified."""
    lines = []
    blocks = page.get_text("dict", clip=pymupdf.Rect(0, 56, page.rect.width, 780),
                           flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]
    for block in blocks:
        for line in block.get("lines", []):
            if line["dir"][0] < .98:
                continue  # vertical binding strip
            spans = line["spans"]
            first = spans[0]
            x0, _, x1, _ = line["bbox"]
            if x1 < 44 or x0 > page.rect.width - 44:
                continue  # individual characters in the exam-honesty strip
            text = normalize_math_unicode("".join(s["text"] for s in spans)).strip()
            if "《北京科技大学数学竞赛》试题" in text or text.startswith("②视频讲解见"):
                continue
            if not text or text in ("得分", "评卷人", "阅卷人", "课程考核成绩"):
                continue
            # A formula can end in a line consisting of "3.". Real item numbers
            # use the text font, at one of four indents on recto/verso pages.
            if (first["font"] == "NewCM10-Book" and round(first["origin"][0]) in {58, 63, 94, 99}
                    and re.match(r"^\d{1,2}\.", text)):
                text = f"@Q{page.number + 1}@" + text
            if first["font"] in {"FandolHei-Bold", "FandolSong-Bold"} and first["text"].strip() in {"解析", "解", "证明"}:
                text = "@SOL@" + text
            if "@SOL@" not in text and any(s["color"] == 255 for s in spans):
                # Mark blue inline answers separately from black problem text.
                marked = "".join(("⟦" + s["text"] + "⟧") if s["color"] == 255 else s["text"] for s in spans)
                text = (text[:text.index("@", 1)+1] if text.startswith("@Q") else "") + normalize_math_unicode(marked).strip()
            lines.append(text)
    return "\n".join(lines)


SECTION_RE = re.compile(r"^([一二三四五六七])、\s*([^\n（(]+?)(?:[（(]([^\n）)]+)[）)])?\s*$", re.M)
QUESTION_START_RE = re.compile(r"^@Q(\d+)@(\d{1,2})\.[ \t]*", re.M)


def parse_section_points(header_detail: str) -> tuple[int | None, int | None]:
    total_m = re.search(r"(?:共|满分|^)\s*(\d+)\s*分", header_detail)
    per_m = re.search(r"每(?:小)?题\s*(\d+)\s*分", header_detail)
    return (int(total_m[1]) if total_m else None, int(per_m[1]) if per_m else None)


def infer_sec_type(sec_title: str) -> str:
    if "选择" in sec_title:
        return "choice"
    if "填空" in sec_title:
        return "fill"
    if "与证明" in sec_title:
        return "comprehensive"
    if "证明" in sec_title:
        return "proof"
    if "综合" in sec_title or "应用" in sec_title:
        return "comprehensive"
    if "计算" in sec_title or "解答" in sec_title:
        return "calc"
    return "other"


def extract_textbook_refs(text: str) -> list[str]:
    refs = []
    for m in re.finditer(r"(?:教材|课本|习题集|习题全解|上册|下册)?[^\n。；，]{0,12}(?:总?习题\s*[一二三四五六七八九十\d]+(?:-\d+)?[^\n。；，]{0,18})", text):
        cand = re.sub(r"\s+", " ", m.group(0)).strip("，。；：()（） ")
        if cand and cand not in refs:
            refs.append(cand)
    return refs


def compact(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("@SOL@", "").replace("⟦", "").replace("⟧", "")).strip()


def extract_method_boxes(text: str) -> list[str]:
    # Count every icon. Never let an adjacent box disappear into the previous one.
    return [compact(part.split("@SOL@")[0]) for part in text.split("【方法框】")[1:]]


# Preserve inconsistent printed headers. Do not silently invent missing questions.
SCORE_NOTES = {
    "ai_midterm_2017_2018": "证明题两题任选一题，各题可得6分，整卷只计一次。",
    "aii_midterm_2025_2026": "第三部分仅注10分，却收录两题。按百分制模拟卷推定每题10分，卷面未逐题注明。",
    "aii_midterm_2018_2019": "两道证明题共10分，单题分值按等分估计。",
    "aii_final_2016_2017": "两道综合题共12分，单题分值按等分估计。",
    "aii_midterm_2016_2017": "填空标10空40分，实收9题；选择标9题36分，实收10题。填空第5题有两空，依每空4分计8分。按所收选择题逐题计分则全卷104分。",
    "aii_final_2022_2023": "选择标24分，每题4分，实收5题后即为填空第6题。可见题目合计96分。",
    "aii_final_2014_2015": "选择标6题24分，实收第6至10题。按可见题目每题4分，全卷100分，表头合计104分。",
}


def parse_exam_text(meta: dict, full_text: str) -> dict:
    exam_id = meta["exam_id"]
    # Answer markers are relevant only before the first solution of each item.
    chunks = re.split(r"(?=^@Q\d+@)", full_text, flags=re.M)
    marked_stems = {}
    unmarked = []
    for part in chunks:
        qstart = QUESTION_START_RE.match(part)
        if qstart:
            marked_stems[int(qstart[2])] = part[qstart.end():].split("@SOL@")[0].split("【方法框】")[0]
        unmarked.append(part.replace("⟦", "").replace("⟧", ""))
    full_text = "".join(unmarked)
    tail = re.search(r"(?:【\s*尾\s*注\s*】|尾注\s*[：:])", full_text)
    tail_note = compact(full_text[tail.end():]) if tail else ""
    body = full_text[:tail.start()] if tail else full_text
    matches = list(SECTION_RE.finditer(body))
    sections, questions = [], []
    for index, sm in enumerate(matches):
        num, title, detail = sm[1], sm[2].strip(), (sm[3] or "").strip()
        total, per = parse_section_points(detail)
        kind = infer_sec_type(title)
        chunk = body[sm.end():matches[index+1].start() if index+1 < len(matches) else len(body)]
        starts = list(QUESTION_START_RE.finditer(chunk))
        if not starts:
            raise ValueError(f"{exam_id} {num} 未识别题号")
        count = len(starts)
        required = 1 if "任选一题" in detail else count
        basis = "printed" if per is not None else "unresolved"
        if (exam_id, num) == ("aii_midterm_2025_2026", "三"):
            per, basis = 10, "inferred"
        elif per is None and total is not None and "每空" not in detail:
            if total % required == 0:
                per = total // required
                basis = "section_total" if required == 1 else "estimated_equal_split"
        if "每空" in detail:
            basis = "per_blank"
        sections.append(dict(sec_num=num, title=title.rstrip(",，"), detail=detail, question_type=kind,
                             total_points=total, points_per_question=per, question_count=count,
                             required_count=required, points_basis=basis))
        for i, m in enumerate(starts):
            page, number = int(m[1]), int(m[2])
            if number != len(questions)+1:
                raise ValueError(f"{exam_id} p.{page} 题号跳跃 {number}")
            q = chunk[m.end():starts[i+1].start() if i+1 < count else len(chunk)]
            stem, _, sol = q.partition("@SOL@")
            if "【方法框】" in stem:
                stem, aside = stem.split("【方法框】", 1)
                if exam_id == "ai_final_2014_2015" and number == 11:
                    # Float printed after the next stem on p.98.
                    assert "无穷项相乘" in aside
                    questions[-1]["method_boxes"].append(compact(aside))
                    questions[-1]["solution"] += " 【方法框】" + compact(aside)
                    q = q.replace("【方法框】" + aside, "", 1)
            if exam_id == "ai_final_2017_2018" and number == 19:
                # The reference mark is in #18. The footnote is typeset below #19.
                sol, marker, note = sol.partition("①此处用到")
                if marker:
                    questions[-1]["solution"] += " " + compact(marker + note)
                    questions[-1]["textbook_refs"] = extract_textbook_refs(marker + note)
                    q = q.partition(marker)[0]
            marked = marked_stems[number]
            blue = re.compile(r"(?:⟦.*?⟧\s*)+")
            answers = [compact(match[0].replace("⟧⟦", " ")) for match in blue.finditer(marked)]
            practice = blue.sub("____ ", marked)
            points, score_basis = per, basis
            if kind == "fill" and (per_blank := re.search(r"每空\s*(\d+)\s*分", detail)):
                points, score_basis = len(answers) * int(per_blank[1]), "per_blank"
            if not compact(stem):
                raise ValueError(f"{exam_id} {number} 空题干")
            if kind in ("fill", "choice") and not answers:
                raise ValueError(f"{exam_id} {number} 未识别卷内作答")
            if kind == "comprehensive" and "与证明" in title:
                item_kind = "proof" if ("证明" in stem or "试证" in stem or "说明理由" in compact(stem).replace(" ", "")) else "calc"
            else:
                item_kind = kind
            questions.append(dict(id=f"{exam_id}#{num}-{number}", exam_id=exam_id,
                sec_num=num, q_num=number, question_type=item_kind, points=points,
                points_basis=score_basis, source_page=page, stem=compact(stem),
                practice_stem=compact(practice) if answers and kind in ("fill","choice") else None,
                inline_answers=answers if kind in ("fill", "choice") else [],
                inline_answer=" ；".join(answers) if answers and kind in ("fill","choice") else None,
                solution=compact(sol), has_worked_solution=bool(compact(sol)), method_boxes=extract_method_boxes(q),
                textbook_refs=extract_textbook_refs(q)))
    boxes = [box for q in questions for box in q["method_boxes"]]
    if not questions or len(boxes) != full_text.count("【方法框】") or not all(boxes):
        raise ValueError(f"{exam_id}: 检查题目或方法框边界")
    return {
        **meta, "is_competition_combined": exam_id in {"aii_midterm_2020_2021", "aii_midterm_2022_2023"},
        "sections": sections, "question_count": len(questions), "questions": questions,
        "method_boxes": boxes, "textbook_refs": extract_textbook_refs(full_text),
        "tail_note": tail_note, "scoring_note": SCORE_NOTES.get(exam_id, ""),
    }


def write_collection_md(coll_key: str, coll_label: str, exams: list[dict], out_path: Path) -> None:
    lines = [
        f"# {coll_label}（共 {len(exams)} 套）",
        "",
        "## 历年试卷总览与蓝图",
    ]
    for ex in exams:
        bp = " + ".join(
            f"{s['sec_num']}·{s['title']}({s['question_count']}题/{s['total_points'] or '?'}分)"
            for s in ex["sections"]
        )
        comp = " [含校数学竞赛]" if ex["is_competition_combined"] else ""
        lines.append(f"- `{ex['exam_id']}` ({ex['academic_year']}){comp}：{ex['question_count']} 题 | {bp}")
    lines.append("")

    for ex in exams:
        lines.append("---")
        lines.append(f"## {ex['academic_year']} — {ex['title']} (`{ex['exam_id']}`)")
        if ex["scoring_note"]:
            lines.append(f'> **计分说明** {ex["scoring_note"]}')
        if ex["tail_note"]:
            lines.append(f"> **【尾注】** {ex['tail_note']}")
        if ex["textbook_refs"]:
            lines.append(f"- **教材溯源提及**：{'；'.join(ex['textbook_refs'])}")
        for s in ex["sections"]:
            lines.append(f"### {s['sec_num']}、{s['title']}（{s['detail']}，共 {s['question_count']} 题）")
            sec_qs = [q for q in ex["questions"] if q["sec_num"] == s["sec_num"]]
            for q in sec_qs:
                pts_s = f"[PDF p.{q['source_page']}]"
                if q["points"]:
                    prefix = "估" if q["points_basis"] in {"inferred", "estimated_equal_split"} else ""
                    pts_s += f"[{prefix}{q['points']}分]"
                stem_s = q["stem"][:320] + (" ..." if len(q["stem"]) > 320 else "")
                sol_s = q["solution"][:240] + (" ..." if len(q["solution"]) > 240 else "")
                lines.append(f"- `{q['id']}` {pts_s} {stem_s}")
                if sol_s:
                    lines.append(f"  - 解析：{sol_s}")
                for mb in q["method_boxes"]:
                    lines.append(f"  - 方法框：{mb[:220]}")
                if q["textbook_refs"]:
                    lines.append(f"  - 教材出处：{'；'.join(q['textbook_refs'])}")
        lines.append("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    exams_dir = ROOT / "kg" / "exams"
    work_dir = ROOT / "kg" / "work"
    exams_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    all_collections: dict[str, list[dict]] = {}
    total_exams = 0
    total_questions = 0
    total_mboxes = 0
    total_tbrefs = 0

    for coll_key, cfg in DEFAULT_PDFS.items():
        doc = pymupdf.open(cfg["path"])
        # The version history and running header differ in the AII midterm volume.

        toc = [t for t in doc.get_toc() if "北京科技大学" in t[1]]
        header = re.search(r"[vV]\d+\.\d+\.\d+", doc[toc[0][2]-1].get_text())
        coll_exams: list[dict] = []

        for idx, (lvl, title, start_page) in enumerate(toc):
            end_page = toc[idx + 1][2] - 1 if idx + 1 < len(toc) else len(doc)
            m_yr = re.search(r"(\d{4})[–-](\d{4})", title)
            acad_year = f"{m_yr.group(1)}-{m_yr.group(2)}" if m_yr else f"exam{idx+1}"
            exam_id = f"{coll_key}_{acad_year.replace('-', '_')}"

            page_texts = [extract_clean_page_text(doc[p - 1]) for p in range(start_page, end_page + 1)]
            full_text = "\n".join(page_texts)

            meta = {
                "exam_id": exam_id,
                "collection": coll_key,
                "course": cfg["course"],
                "term": cfg["term"],
                "academic_year": acad_year,
                "title": title.strip(),
                "source_version": cfg["version"],
                "page_header_version": header[0].lower() if header else None,
                "pages": [start_page, end_page],
            }
            parsed = parse_exam_text(meta, full_text)
            coll_exams.append(parsed)
            total_exams += 1
            total_questions += parsed["question_count"]
            total_mboxes += len(parsed["method_boxes"])
            total_tbrefs += len(parsed["textbook_refs"])

        doc.close()
        all_collections[coll_key] = coll_exams
        (exams_dir / f"{coll_key}_raw.json").write_text(
            json.dumps(coll_exams, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
        )
        write_collection_md(coll_key, cfg["label"], coll_exams, work_dir / f"exams_{coll_key}.md")
        print(
            f"  {coll_key:12s}: {len(coll_exams):2d} exams, "
            f"{sum(e['question_count'] for e in coll_exams):3d} questions, "
            f"{sum(len(e['method_boxes']) for e in coll_exams):3d} method_boxes, "
            f"{sum(len(e['textbook_refs']) for e in coll_exams):2d} textbook_refs"
        )

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_exams": total_exams,
        "total_questions": total_questions,
        "total_method_boxes": total_mboxes,
        "total_textbook_refs": total_tbrefs,
        "collections": {k: [e["exam_id"] for e in v] for k, v in all_collections.items()},
    }
    (exams_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
    )
    print(f"=== TOTAL: {total_exams} exams, {total_questions} questions, {total_mboxes} method_boxes, {total_tbrefs} textbook_refs ===")
    for p in sorted(work_dir.glob("exams_*.md")):
        print(f"  digest {p.name}: {p.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
