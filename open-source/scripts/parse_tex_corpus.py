"""Parse all 75 LaTeX chapter files into a structured corpus for KG & GraphRAG."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_site as bs  # noqa: E402

# Textbook section titles from 胡志兴/苏永美《高等数学》上、下册目录
TEXTBOOK_SECTION_TITLES: dict[str, str] = {
    "xiti1-1": "变量与函数",
    "xiti1-2": "数列的极限",
    "xiti1-3": "函数的极限",
    "xiti1-4": "函数极限的四则运算与复合函数的极限",
    "xiti1-5": "重要极限与无穷小的比较",
    "xiti1-6": "函数的连续性与间断点",
    "zongxiti1": "总习题一",
    "xiti2-1": "导数的概念",
    "xiti2-2": "微分的概念",
    "xiti2-3": "函数的微分法",
    "xiti2-4": "隐函数及由参数方程确定的函数的导数",
    "xiti2-5": "高阶导数与高阶微分",
    "zongxiti2": "总习题二",
    "xiti3-1": "微分中值定理",
    "xiti3-2": "洛必达法则",
    "xiti3-3": "泰勒公式",
    "xiti3-4": "函数的单调性与极值判定",
    "xiti3-5": "曲线的凹凸性与拐点",
    "xiti3-6": "函数图形的描绘",
    "xiti3-7": "曲率",
    "zongxiti3": "总习题三",
    "xiti4-1": "定积分的概念",
    "xiti4-2": "定积分的性质",
    "xiti4-3": "微积分基本公式与基本定理",
    "xiti4-4": "不定积分的基本积分法",
    "xiti4-5": "有理函数的积分",
    "xiti4-6": "定积分的计算法",
    "xiti4-7": "定积分的应用",
    "xiti4-8": "反常积分",
    "zongxiti4": "总习题四",
    "xiti5-1": "常数项级数的概念与性质",
    "xiti5-2": "常数项级数的审敛法",
    "xiti5-3": "幂级数",
    "xiti5-4": "函数展开成幂级数及其应用",
    "xiti5-5": "傅里叶级数",
    "zongxiti5": "总习题五",
    "xiti6-1": "向量及其线性运算",
    "xiti6-2": "向量的坐标",
    "xiti6-3": "向量的乘积",
    "xiti6-4": "平面与直线",
    "xiti6-5": "空间曲面与空间曲线",
    "zongxiti6": "总习题六",
    "xiti7-1": "平面点集与多元函数",
    "xiti7-2": "多元函数的极限与连续性",
    "xiti7-3": "全微分与偏导数",
    "xiti7-4": "多元复合函数的微分法",
    "xiti7-5": "隐函数的微分法",
    "xiti7-6": "方向导数与梯度",
    "xiti7-7": "微分法在几何上的应用",
    "xiti7-8": "多元函数的极值",
    "xiti7-9": "*二元函数的泰勒公式",
    "zongxiti7": "总习题七",
    "xiti8-1": "二重积分的概念与性质",
    "xiti8-2": "二重积分的计算",
    "xiti8-3": "三重积分",
    "xiti8-4": "重积分的应用",
    "xiti8-5": "*含参变量积分",
    "zongxiti8": "总习题八",
    "xiti9-1": "第一型曲线积分——对弧长的曲线积分",
    "xiti9-2": "第一型曲面积分——对面积的曲面积分",
    "xiti9-3": "第二型曲线积分——对坐标的曲线积分",
    "xiti9-4": "格林公式及其应用",
    "xiti9-5": "第二型曲面积分——对坐标的曲面积分",
    "xiti9-6": "高斯公式与斯托克斯公式",
    "xiti9-7": "场论初步",
    "zongxiti9": "总习题九",
    "xiti10-1": "微分方程的基本概念",
    "xiti10-2": "可变量分离的微分方程",
    "xiti10-3": "一阶线性微分方程与常数变易法",
    "xiti10-4": "全微分方程",
    "xiti10-5": "某些特殊类型的高阶方程",
    "xiti10-6": "高阶线性微分方程",
    "xiti10-7": "常系数线性微分方程",
    "xiti10-8": "*常微分方程幂级数解法",
    "zongxiti10": "总习题十",
}

# Explicit overrides for multi-part questions whose sub-parts are independent parallel items
# even though their stem doesn't contain "下列"
PARALLEL_STEM_PATTERNS = re.compile(
    r"下列|下面|以下|填空题|单项选择题|选择题|计算题|证明题|判断题|解答题|"
    r"求由下|求各|判别下|判断下|讨论下|展开下|化下|验证下|作下|画下|描下|"
    r"利用对称性计算|求转动惯量|求引力|求极限|应用斯托克斯公式计算|"
    r"求满足初值条件的解|讨论函数在.*处的|化三重积分.*其中|表示为极坐标.*其中|"
    r"将第二型曲面积分.*其中|证明：当.*时，有"
)

# Multi-part questions with a shared concrete object/proof where sub-parts depend on each other
ATOMIC_OVERRIDE_IDS = {
    "xiti1-3#q-2",
    "xiti4-2#q-3",
    "xiti4-3#q-18",
    "xiti4-4#q-6",
    "xiti4-6#q-6",
    "xiti4-6#q-16",
    "xiti4-7#q-12",
    "xiti4-7#q-14",
    "xiti4-7#exam-22",
    "zongxiti4#q-4",
    "zongxiti4#q-22",
    "zongxiti4#q-27",
    "zongxiti4#q-28",
    "zongxiti4#q-29",
    "xiti5-2#q-7",
    "xiti5-5#q-6",
    "zongxiti5#q-9",
    "zongxiti5#q-10",
    "xiti6-3#q-3",
    "xiti6-3#q-6",
    "xiti6-3#q-7",
    "xiti7-3#q-17",
    "xiti7-4#q-12",
    "xiti7-6#q-12",
    "zongxiti7#q-9",
    "zongxiti7#q-13",
    "xiti9-3#q-5",
    "xiti9-7#q-1",
    "xiti9-7#q-2",
    "zongxiti9#q-4",
    "zongxiti9#q-10",
    "xiti10-5#q-4",
    "xiti10-7#q-7",
}

EDITOR_COMMANDS = {"gsqeditor", "gsqeditornote"}
CALLOUT_COMMANDS = EDITOR_COMMANDS | {"gsqnotice"}
PART = re.compile(r"\\gsqpart\b")
STAR_TEX = r"\$(?:\{\})?\^\{\*\}\$?"
INLINE_STARRED_ITEM = re.compile(r"\\qquad\s*" + STAR_TEX + r"[（(](\d+)[)）]\s*")

# These numbered solution items have their prompts in the main question's argument.
PROMPT_SUBITEMS = {
    "xiti1-3#q-7": ("3", r"并(讨论极限.+?是否存在\\gsqstop\{\})"),
    "xiti4-8#exam-12": ("0", r"^(证明：.+?收敛\\gsqstop\{\})"),
}


def extract_cmd_spans(src: str, cmd_names: set[str]) -> Iterator[tuple[str, str, int, int]]:
    """Yield the argument and source span of each matching TeX command."""
    for match in re.finditer(r"\\([A-Za-z@]+|[^A-Za-z@\s])", src):
        name = match.group(1)
        if name in cmd_names:
            value, end = bs.group(src, match.end())
            yield name, value.strip(), match.start(), end


def extract_cmd_blocks(src: str, cmd_names: set[str]) -> list[tuple[str, str]]:
    return [(name, value) for name, value, _, _ in extract_cmd_spans(src, cmd_names)]


def extract_callouts(src: str) -> tuple[list[str], list[str]]:
    editors, notices = [], []
    for name, value in extract_cmd_blocks(src, CALLOUT_COMMANDS):
        target = editors if name in EDITOR_COMMANDS else notices
        target.append(clean_tex_to_readable(value))
    return editors, notices


def extract_intro_callouts(src: str) -> tuple[list[str], list[str]]:
    """Keep each opening note together with its unlabelled TeX continuation."""
    notices = []
    editors = []
    spans = list(extract_cmd_spans(src, CALLOUT_COMMANDS))
    for index, (name, value, _, end) in enumerate(spans):
        if name == "gsqnotice":
            notices.append(clean_tex_to_readable(value))
        elif name == "gsqeditornote":
            editors.append(clean_tex_to_readable(value))
        else:
            # A part heading, worked example, or another opening note starts a new block.
            boundary = re.search(r"\\(?:gsqpart|gsqsuppexample|gsqpairstart)\b|\\begin\{gsqpairstart\}", src[end:])
            stop = end + boundary.start() if boundary else len(src)
            continuation = [value]
            cursor = end
            for following_name, _, start, following_end in spans[index + 1:]:
                if start >= stop or following_name == "gsqeditor":
                    stop = min(stop, start)
                    break
                if start >= cursor:
                    continuation.append(src[cursor:start])
                    cursor = following_end
            continuation.append(src[cursor:stop])
            editors.append(clean_tex_to_readable("\n".join(continuation)))
    return editors, notices


def extract_conclusions_and_strip(src: str) -> tuple[list[dict], str]:
    """Extract all gsqconclusion environments from src and return (list, stripped_src)."""
    found: list[dict] = []
    out: list[str] = []
    pos = 0
    pat = re.compile(r"\\begin\{gsqconclusion\}")
    end_tag = r"\end{gsqconclusion}"
    while True:
        m = pat.search(src, pos)
        if not m:
            out.append(src[pos:])
            break
        out.append(src[pos:m.start()])
        cur = m.end()
        number, cur = bs.optional(src, cur)
        title_tex, cur = bs.group(src, cur)
        end_idx = src.find(end_tag, cur)
        if end_idx < 0:
            raise ValueError(f"Unclosed gsqconclusion [{number}]")
        body_tex = src[cur:end_idx].strip()
        found.append({
            "number": number.strip(),
            "title_tex": title_tex.strip(),
            "plain_title": bs.plain_conclusion_title(number.strip(), title_tex.strip()),
            "body_tex": body_tex,
        })
        pos = end_idx + len(end_tag)
    return found, "".join(out)


def extract_supp_refs(src: str) -> list[str]:
    refs: list[str] = []
    for m in re.finditer(r"\\gsqsuppref\{([^}]+)\}", src):
        refs.append(f"supp-{m.group(1).strip()}")
    for m in re.finditer(r"\\gsqsupprefrange\{([^}]+)\}\{([^}]+)\}", src):
        a, b = m.group(1).strip(), m.group(2).strip()
        if a.isdigit() and b.isdigit():
            for n in range(int(a), int(b) + 1):
                refs.append(f"supp-{n}")
        else:
            refs.extend([f"supp-{a}", f"supp-{b}"])
    return list(dict.fromkeys(refs))


def extract_figures(src: str) -> list[str]:
    figs: list[str] = []
    pat = re.compile(r"\\(gsqfig|gsqinclude|gsqwrap|gsqbigfig|gsqbigfigtrim|includegraphics|gsqfigpair)(?![A-Za-z@])")
    pos = 0
    while True:
        m = pat.search(src, pos)
        if not m:
            break
        name = m.group(1)
        cur = m.end()
        if name == "gsqfigpair":
            vals, cur = bs.args(src, cur, 4)
            figs.extend([vals[1].strip(), vals[3].strip()])
        else:
            _, cur = bs.optional(src, cur)
            vals, cur = bs.args(src, cur, 2 if name == "gsqbigfigtrim" else 1)
            figs.append(vals[0].strip())
        pos = cur
    return list(dict.fromkeys(figs))


def clean_tex_to_readable(src: str) -> str:
    """Convert raw gsq TeX into clean readable Markdown+LaTeX text (keeping math intact)."""
    text = src
    # Remove wrapper environments
    text = re.sub(r"\\(?:begin|end)\{(?:gsqpairstart|gsqkeep|gsqbox|gsqsubflow|center|adjustbox|minipage|wrapfigure)\}(?:\[[^\]]*\])*(?:\{[^}]*\})*", " ", text)
    # Remove layout commands
    text = re.sub(r"\\gsqclearwrap\b|\\noindent\b|\\centering\b|\\smallskip\b|\\medskip\b|\\bigskip\b|\\raggedright\b|\\relax\b|\\hfill\b|\\ignorespaces\b|\\protect\b|\\WFclear\b|\\nopagebreak(?:\[[^\]]*\])?|\\pagebreak(?:\[[^\]]*\])?", " ", text)
    text = re.sub(r"\\(?:hspace|vspace|gsqneedspace|vphantom|phantom|label|addvspace)\*?\{[^}]*\}", " ", text)
    text = re.sub(r"\\gsqstop\s*(?:\{\})?", "。", text)
    # Normalize custom math macros
    text = re.sub(r"\\dm\{", r"{", text)
    # Unwrap color & style macros cleanly
    for macro in (
        "gsqpara", "gsqindentpara", "gsqcenter", "gsqformulaentry",
        "gsqred", "gsqblue", "gsqbblue", "gsqgreen", "gsqteal", "gsqorange", "gsqpurple",
        "gsqgrayA", "gsqgrayB", "gsqgrayC", "gsqgrayD",
        "gsqmethodinline", "gsqtablelabel", "textbf", "emph", "textit", "underline", "textup", "mbox",
    ):
        pat = re.compile(r"\\" + macro + r"(?![A-Za-z@])" + (r"\*?" if macro == "gsqpara" else ""))
        pos = 0
        out = []
        while True:
            m = pat.search(text, pos)
            if not m:
                out.append(text[pos:])
                break
            out.append(text[pos:m.start()])
            nxt = bs.WS.match(text, m.end()).end()
            if text[nxt:nxt + 1] == "{":
                val, end_pos = bs.group(text, nxt)
                if macro in ("gsqpara", "gsqindentpara"):
                    out.append("\n" + val + "\n")
                else:
                    out.append(val)
                pos = end_pos
            else:
                pos = m.end()
        text = "".join(out)

    # Display math macros
    for macro in ("gsqdisp", "gsqdispwide", "gsqsolutiondisp", "gsqleftdisp", "gsqsubmath", "gsqsubcontinuation"):
        pat = re.compile(r"\\" + macro + r"(?![A-Za-z@])")
        pos = 0
        out = []
        while True:
            m = pat.search(text, pos)
            if not m:
                out.append(text[pos:])
                break
            out.append(text[pos:m.start()])
            nxt = bs.WS.match(text, m.end()).end()
            if text[nxt:nxt + 1] == "{":
                val, end_pos = bs.group(text, nxt)
                out.append(f" $$ {val.strip()} $$ ")
                pos = end_pos
            else:
                pos = m.end()
        text = "".join(out)

    # Callout wrappers
    for macro, lbl in [
        ("gsqanswer", "【答案】"),
        ("gsqanalysis", "【分析】"),
        ("gsqproof", "【证明】"),
        ("gsqmethod", "【方法】"),
        ("gsqnotice", "【注意】"),
        ("gsqeditornote", "【编者注】"),
        ("gsqeditor", "【编者注】"),
        ("gsqsolutionmarknote", "【解析】"),
    ]:
        pat = re.compile(r"\\" + macro + r"(?![A-Za-z@])")
        pos = 0
        out = []
        while True:
            m = pat.search(text, pos)
            if not m:
                out.append(text[pos:])
                break
            out.append(text[pos:m.start()])
            nxt = bs.WS.match(text, m.end()).end()
            if text[nxt:nxt + 1] == "{":
                val, end_pos = bs.group(text, nxt)
                out.append(f"\n{lbl} {val.strip()}\n")
                pos = end_pos
            else:
                pos = m.end()
        text = "".join(out)

    # Two-arg commands
    for macro in ("gsqsolutionlead", "gsqsub", "gsqsubdisp"):
        pat = re.compile(r"\\" + macro + r"(?![A-Za-z@])")
        pos = 0
        out = []
        while True:
            m = pat.search(text, pos)
            if not m:
                out.append(text[pos:])
                break
            out.append(text[pos:m.start()])
            try:
                vals, end_pos = bs.args(text, m.end(), 2)
                if macro == "gsqsolutionlead":
                    out.append(f"\n【解析】 {vals[0].strip()} {vals[1].strip()}\n")
                elif macro == "gsqsubdisp":
                    out.append(f"\n{vals[0].strip()} $$ {vals[1].strip()} $$\n")
                else:
                    out.append(f"\n{vals[0].strip()} {vals[1].strip()}\n")
                pos = end_pos
            except ValueError:
                pos = m.end()
        text = "".join(out)

    text = re.sub(r"\\gsqsolutionmark\b", "\n【解析】", text)
    text = re.sub(r"\\gsqsuppref\{([^}]+)\}", r"[补充结论 \1]", text)
    text = re.sub(r"\\gsqsupprefrange\{([^}]+)\}\{([^}]+)\}", r"[补充结论 \1–\2]", text)
    text = re.sub(r"\\gsqrefnumcircle\{(\d+)\}", r"(\1)", text)
    text = re.sub(r"\\gsqcircled\{([^}]+)\}", r"(\1)", text)
    text = re.sub(r"\\(?:gsqfig|gsqinclude|gsqwrap|gsqbigfig|gsqbigfigtrim|includegraphics)(?:\[[^\]]*\])?\{([^}]+)\}(?:\{[^}]*\})?", r"[图:\1]", text)
    text = re.sub(r"\\par\b", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def extract_stem_subitems(stem_extra: str) -> list[dict]:
    """Extract sub-items from \\gsqgrid*, \\gsqchoices, \\gsqintegralrow, or \\gsqsub in stem_extra."""
    items: list[dict] = []
    pat = re.compile(
        r"\\(gsqgrid(?:one|two|three|four|rowthree|rowfour|fourpair|threepair)|gsqchoices|gsqintegralrow|gsqsub(?:disp)?)(?![A-Za-z@])"
    )
    pos = 0
    while True:
        m = pat.search(stem_extra, pos)
        if not m:
            break
        name = m.group(1)
        cur = m.end()
        if name in ("gsqgridfourpair", "gsqgridthreepair"):
            vals, cur = bs.args(stem_extra, cur, 2)
            for v in vals:
                items.extend(extract_stem_subitems(v))
        elif name.startswith("gsqgrid") and name[7:] in bs.GRID:
            cnt = bs.GRID[name[7:]]
            vals, cur = bs.args(stem_extra, cur, cnt * 2)
            for num, body in zip(vals[::2], vals[1::2]):
                clean_num = num.strip().strip("()（）")
                if not clean_num and not body.strip():
                    continue
                # A starred item can share the previous item's printed grid cell.
                parts = INLINE_STARRED_ITEM.split(body)
                items.append({"num": clean_num, "stem_tex": parts[0].strip(), "choices": []})
                for inline_num, inline_stem in zip(parts[1::2], parts[2::2]):
                    items.append({"num": inline_num, "stem_tex": inline_stem.strip(), "choices": [], "starred": True})
        elif name == "gsqintegralrow":
            vals, cur = bs.args(stem_extra, cur, 4)
            items.append({"num": vals[0].strip().strip("()（）"), "stem_tex": vals[1].strip(), "choices": []})
            items.append({"num": vals[2].strip().strip("()（）"), "stem_tex": vals[3].strip(), "choices": []})
        elif name == "gsqchoices":
            vals, cur = bs.args(stem_extra, cur, 4)
            if items:
                items[-1]["choices"] = [v.strip() for v in vals]
            else:
                items.append({"num": "1", "stem_tex": "", "choices": [v.strip() for v in vals]})
        elif name in ("gsqsub", "gsqsubdisp"):
            vals, cur = bs.args(stem_extra, cur, 2)
            raw_lbl = vals[0].strip()
            m_num = re.search(r"(\d+)", raw_lbl)
            if m_num:
                items.append({
                    "num": m_num.group(1),
                    "stem_tex": vals[1].strip() if name == "gsqsub" else f"$${vals[1].strip()}$$",
                    "choices": [],
                    "starred": bool(re.search(STAR_TEX, raw_lbl)),
                })
        pos = cur
    return items


def split_solution_by_sub(sol_tex: str) -> dict[str, str]:
    """Slice solution_tex by top-level \\gsqsub{(k)} / \\gsqsubdisp{(k)} markers."""
    pat = re.compile(r"\\(gsqsub|gsqsubdisp)(?![A-Za-z@])")
    markers: list[tuple[int, str]] = []
    pos = 0
    while True:
        m = pat.search(sol_tex, pos)
        if not m:
            break
        try:
            vals, end_pos = bs.args(sol_tex, m.end(), 2)
        except ValueError:
            pos = m.end()
            continue
        lbl = vals[0].strip()
        # Match (1), (2), ..., （1）
        m_num = re.fullmatch(r"(?:\\gsq[a-z]+\{)?(?:" + STAR_TEX + r")?\s*[（(]\s*(\d+)\s*[)）]\}?", lbl)
        if m_num:
            markers.append((m.start(), m_num.group(1)))
        pos = end_pos

    if not markers:
        return {}
    slices: dict[str, str] = {}
    for i, (start_idx, num) in enumerate(markers):
        end_idx = markers[i + 1][0] if i + 1 < len(markers) else len(sol_tex)
        chunk = sol_tex[start_idx:end_idx].strip()
        if num in slices:
            slices[num] += "\n" + chunk
        else:
            slices[num] = chunk
    return slices


def split_answer_by_sub(answer_tex: str) -> dict[str, str]:
    """Best-effort split of \\gsqanswer{(1) ...；(2) ...} into per-subquestion answers."""
    if not answer_tex:
        return {}
    # Find (1) ... (2) ... at brace/math depth 0
    markers: list[tuple[int, int, str]] = []
    depth = 0
    in_math = ""
    pos = 0
    n = len(answer_tex)
    while pos < n:
        ch = answer_tex[pos]
        if ch == "\\":
            pos += 2
            continue
        if ch == "$":
            delim = "$$" if answer_tex.startswith("$$", pos) else "$"
            if in_math == delim:
                in_math = ""
            elif not in_math:
                in_math = delim
            pos += len(delim)
            continue
        if not in_math:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
            elif depth == 0 and ch in ("(", "（"):
                m = re.match(r"[（(](\d+)[)）]", answer_tex[pos:])
                if m:
                    markers.append((pos, pos + m.end(), m.group(1)))
                    pos += m.end()
                    continue
        pos += 1
    if len(markers) < 2:
        return {}
    out: dict[str, str] = {}
    for i, (s, e, num) in enumerate(markers):
        nxt_s = markers[i + 1][0] if i + 1 < len(markers) else n
        val = answer_tex[e:nxt_s].strip().rstrip("；;，,。.")
        out[num] = val
    return out


def infer_question_type(stmt_plain: str, has_choices: bool) -> str:
    if has_choices or "单项选择题" in stmt_plain or "选择题" in stmt_plain:
        return "choice"
    if "填空题" in stmt_plain or r"\underline" in stmt_plain:
        return "fill"
    if re.search(r"证明|试证|证：", stmt_plain):
        return "proof"
    return "calc"


def parse_all() -> dict:
    main = bs.read(ROOT / "main.tex")
    version = re.search(r"\\BookVersion\{([^}]+)\}", main).group(1)
    parts = re.split(r"\\chapter\{([^}]+)\}", main)

    chapters_out: list[dict] = []
    sections_out: list[dict] = []
    conclusions_out: list[dict] = []
    exercises_out: list[dict] = []

    for ch_idx, (ch_title, ch_text) in enumerate(zip(parts[1::2], parts[2::2]), 1):
        rel_files = re.findall(r"\\input\{(tex/chapters/[^}]+)\}", ch_text)
        ch_slugs: list[str] = []

        for rel in rel_files:
            path = ROOT / rel
            slug = path.stem
            ch_slugs.append(slug)
            raw_bytes = path.read_bytes()
            sha256 = hashlib.sha256(raw_bytes).hexdigest()
            src = bs.strip_comments(bs.read(path))

            m_sec = re.search(r"\\gsqsection\b", src)
            sec_vals, sec_end = bs.args(src, m_sec.end(), 3)
            sec_code = sec_vals[1].strip()
            author = sec_vals[2].strip()
            sec_label = f"习题 {sec_code}" if "-" in sec_code else f"总习题 {sec_code}"
            body = src[sec_end:]

            qs = list(bs.QUESTION.finditer(body))
            first_q_start = qs[0].start() if qs else len(body)
            intro_raw = body[:first_q_start]

            # Extract intro conclusions (before first question)
            intro_concs, intro_stripped = extract_conclusions_and_strip(intro_raw)
            sec_conc_ids: list[str] = []

            def append_conclusion(c: dict, after_exercise_id: str | None) -> str:
                cid = f"supp-{c['number']}"
                sec_conc_ids.append(cid)
                source = c["title_tex"] + "\n" + c["body_tex"]
                editors, notices = extract_callouts(source)
                conclusions_out.append({
                    **c,
                    "id": cid,
                    "slug": slug,
                    "href": f"{slug}.html#{cid}",
                    "chapter_index": ch_idx,
                    "chapter_title": ch_title,
                    "section_label": sec_label,
                    "after_exercise_id": after_exercise_id,
                    "body_plain": clean_tex_to_readable(c["body_tex"]),
                    "editor_notes": editors,
                    "notices": notices,
                    "supp_refs": extract_supp_refs(source),
                })
                return cid

            for c in intro_concs:
                append_conclusion(c, None)

            intro_editors, intro_notices = extract_intro_callouts(intro_stripped)

            # Track current part (A / B) via \gsqpart positions across body
            part_markers = []
            for pm in PART.finditer(body):
                pval, _ = bs.group(body, pm.end())
                part_markers.append((pm.start(), pval.strip()))

            def part_at(offset: int) -> str:
                cur_p = ""
                for ppos, pval in part_markers:
                    if ppos <= offset:
                        cur_p = pval
                    else:
                        break
                return cur_p

            numbers: Counter[str] = Counter()
            sec_ex_ids: list[str] = []

            for idx, marker in enumerate(qs):
                vals, qstart = bs.args(body, marker.end(), 2 if marker.group(1) == "question" else 1)
                label = vals[0].strip()
                stmt_tex = vals[1].strip() if len(vals) > 1 else ""
                stop = qs[idx + 1].start() if idx + 1 < len(qs) else len(body)
                bnd = PART.search(body, qstart, stop)
                qend = bnd.start() if bnd else stop
                content = body[qstart:qend]

                numbers[label] += 1
                anchor = "q-" + label if label.isdecimal() else f"exam-{idx + 1}"
                if numbers[label] > 1:
                    anchor += f"-{numbers[label]}"
                ex_id = f"{slug}#{anchor}"
                sec_ex_ids.append(ex_id)
                number_match = re.fullmatch(r"(?:" + STAR_TEX + r")?(\d+)\$?", label)

                # Separate any conclusions attached to this exercise
                attached_concs, content_no_conc = extract_conclusions_and_strip(content)
                attached_conc_ids = [append_conclusion(c, ex_id) for c in attached_concs]

                sol_m = bs.SOLUTION.search(content_no_conc)
                if sol_m:
                    division = sol_m.start()
                elif label == "拓展·第十届预赛":
                    division = content_no_conc.index(r"\gsqpara{对于$\mathrm{LHS}$")
                else:
                    raise ValueError(f"{slug} {label}: missing solution boundary")

                stem_extra = content_no_conc[:division].strip()
                sol_part = content_no_conc[division:].strip()

                # Extract \gsqanswer if present in sol_part
                ans_blocks = extract_cmd_blocks(sol_part, {"gsqanswer"})
                answer_tex = "；".join(v for _, v in ans_blocks)

                exercise_tex = stmt_tex + "\n" + content_no_conc
                ex_editors, ex_notices = extract_callouts(exercise_tex)

                full_stem_tex = (stmt_tex + ("\n" + stem_extra if stem_extra else "")).strip()
                stem_plain = clean_tex_to_readable(stmt_tex)
                full_stem_plain = clean_tex_to_readable(full_stem_tex)
                sol_plain = clean_tex_to_readable(sol_part)

                # Smart 2-level sub-question split decision
                stem_subitems = extract_stem_subitems(stem_extra)
                if ex_id in PROMPT_SUBITEMS:
                    num, pattern = PROMPT_SUBITEMS[ex_id]
                    match = re.search(pattern, stmt_tex, re.DOTALL)
                    if match:
                        stem_subitems.append({"num": num, "stem_tex": match.group(1), "choices": []})
                        stem_subitems.sort(key=lambda item: int(item["num"]))
                has_choices = any(it["choices"] for it in stem_subitems)
                # Don't split if there's only 1 item (e.g., single multiple-choice question)
                should_split = False
                if len(stem_subitems) >= 2 and ex_id not in ATOMIC_OVERRIDE_IDS:
                    if PARALLEL_STEM_PATTERNS.search(stmt_tex):
                        should_split = True
                    elif has_choices:
                        should_split = True
                    elif len(stem_subitems) >= 4:
                        # 4+ parallel grid items in exercises are almost always independent drill batches
                        should_split = True

                subquestions: list[dict] = []
                if should_split:
                    sol_slices = split_solution_by_sub(sol_part)
                    # This edition prints six series solutions consecutively without
                    # numbered solution markers. Keep the last two paragraphs together.
                    if ex_id == "xiti5-1#q-4" and not sol_slices:
                        parts = extract_cmd_blocks(sol_part, {"gsqdisp", "gsqpara"})
                        if [a for a, _ in parts] != ["gsqdisp"]*3+["gsqpara"]*2+["gsqdisp","gsqpara"]:
                            raise ValueError("Check unnumbered solutions in xiti5-1#q-4")
                        blocks = ["\\"+cmd+"{"+body+"}" for cmd, body in parts]
                        sol_slices = {str(i+1): block for i, block in enumerate(blocks[:5])}
                        sol_slices["6"] = "\n".join(blocks[5:])
                    ans_slices = split_answer_by_sub(answer_tex)
                    seen_nums: Counter[str] = Counter()
                    for item in stem_subitems:
                        num = item["num"]
                        seen_nums[num] += 1
                        sub_key = f"{num}" if seen_nums[num] == 1 else f"{num}_{seen_nums[num]}"
                        sub_anchor = f"{anchor}-s{sub_key}"
                        s_sol = sol_slices.get(num, "")
                        s_source = "\n".join((item["stem_tex"], *item["choices"], s_sol))
                        s_editors, s_notices = extract_callouts(s_source)
                        subquestions.append({
                            "id": f"{slug}#{sub_anchor}",
                            "parent_id": ex_id,
                            "sub_anchor": sub_anchor,
                            "href": f"{slug}.html#{anchor}",
                            "num": num,
                            "starred": item.get("starred", False),
                            "stem_tex": item["stem_tex"],
                            "stem_plain": clean_tex_to_readable(item["stem_tex"]),
                            "choices": item["choices"],
                            "answer_tex": ans_slices.get(num, ""),
                            "solution_tex": s_sol,
                            "solution_source": "subquestion" if s_sol else "parent",
                            "solution_ref": f"{slug}#{sub_anchor}" if s_sol else ex_id,
                            "solution_plain": clean_tex_to_readable(s_sol),
                            "notices": s_notices,
                            "editor_notes": s_editors,
                            "supp_refs": extract_supp_refs(s_source),
                        })

                exercises_out.append({
                    "id": ex_id,
                    "slug": slug,
                    "anchor": anchor,
                    "href": f"{slug}.html#{anchor}",
                    "chapter_index": ch_idx,
                    "chapter_title": ch_title,
                    "section_label": sec_label,
                    "part": part_at(marker.start()),
                    "label": label,
                    "number": int(number_match.group(1)) if number_match else None,
                    "starred": bool(number_match and re.search(STAR_TEX, label)),
                    "source_macro": "gsq" + marker.group(1),
                    "question_type": infer_question_type(stem_plain + " " + full_stem_tex, has_choices),
                    "prompt_tex": stmt_tex,
                    "stem_tex": full_stem_tex,
                    "stem_plain": full_stem_plain,
                    "answer_tex": answer_tex,
                    "solution_tex": sol_part,
                    "solution_plain": sol_plain,
                    "editor_notes": ex_editors,
                    "notices": ex_notices,
                    "supp_refs": extract_supp_refs(exercise_tex),
                    "attached_conclusions": attached_conc_ids,
                    "figures": extract_figures(exercise_tex),
                    "split_mode": "split_subquestions" if should_split else "atomic",
                    "subquestions": subquestions,
                })

            sections_out.append({
                "slug": slug,
                "chapter_index": ch_idx,
                "chapter_title": ch_title,
                "section_label": sec_label,
                "textbook_title": TEXTBOOK_SECTION_TITLES.get(slug, ""),
                "rel_path": rel,
                "sha256": sha256,
                "author": author,
                "intro_editor_notes": intro_editors,
                "intro_notices": intro_notices,
                "conclusion_ids": sec_conc_ids,
                "exercise_ids": sec_ex_ids,
            })

        chapters_out.append({
            "chapter_index": ch_idx,
            "title": ch_title,
            "sections": ch_slugs,
        })

    split_ex_count = sum(1 for e in exercises_out if e["split_mode"] == "split_subquestions")
    subq_count = sum(len(e["subquestions"]) for e in exercises_out)
    atomic_items = sum(len(e["subquestions"]) if e["split_mode"] == "split_subquestions" else 1 for e in exercises_out)
    # Child items expose the callouts within their slice of the parent exercise.
    callout_owners = exercises_out + conclusions_out
    total_editors = sum(len(s["intro_editor_notes"]) for s in sections_out) + sum(len(e["editor_notes"]) for e in callout_owners)
    total_notices = sum(len(s["intro_notices"]) for s in sections_out) + sum(len(e["notices"]) for e in callout_owners)

    corpus = {
        "version": version,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stats": {
            "chapters": len(chapters_out),
            "sections": len(sections_out),
            "exercises": len(exercises_out),
            "split_exercises": split_ex_count,
            "atomic_exercises": len(exercises_out) - split_ex_count,
            "subquestions": subq_count,
            "total_kg_problem_items": atomic_items,
            "conclusions": len(conclusions_out),
            "editor_notes": total_editors,
            "notices": total_notices,
        },
        "chapters": chapters_out,
        "sections": sections_out,
        "conclusions": conclusions_out,
        "exercises": exercises_out,
    }
    return corpus


def write_chapter_digests(corpus: dict, out_dir: Path) -> None:
    """Write compact per-chapter markdown digests for parallel subagent taxonomy extraction."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sec_by_slug = {s["slug"]: s for s in corpus["sections"]}
    conc_by_id = {c["id"]: c for c in corpus["conclusions"]}
    ex_by_id = {e["id"]: e for e in corpus["exercises"]}

    for ch in corpus["chapters"]:
        idx = ch["chapter_index"]
        lines = [
            f"# 第 {idx} 章：{ch['title']}",
            "",
            "## 章节目录（对齐教材）",
        ]
        for slug in ch["sections"]:
            s = sec_by_slug[slug]
            lines.append(
                f"- `{slug}` **{s['section_label']}** — {s['textbook_title']} "
                f"（{len(s['exercise_ids'])} 题，{len(s['conclusion_ids'])} 条补充结论）"
            )
        lines.append("")

        for slug in ch["sections"]:
            s = sec_by_slug[slug]
            lines.append(f"---")
            lines.append(f"## {s['section_label']}：{s['textbook_title']} (`{slug}`)")
            if s["intro_editor_notes"]:
                lines.append("### 节首编者注")
                for note in s["intro_editor_notes"]:
                    lines.append(f"> {note.replace(chr(10), ' ')}")
            if s["intro_notices"]:
                lines.append("### 节首注意")
                for note in s["intro_notices"]:
                    lines.append(f"- ⚠️ {note.replace(chr(10), ' ')}")

            if s["conclusion_ids"]:
                lines.append("### 本节补充结论")
                for cid in s["conclusion_ids"]:
                    c = conc_by_id[cid]
                    body_one = c["body_plain"].replace("\n", " ")
                    if len(body_one) > 420:
                        body_one = body_one[:420] + " ..."
                    ref_s = f" [引用: {', '.join(c['supp_refs'])}]" if c["supp_refs"] else ""
                    after_s = f"（位于 `{c['after_exercise_id']}` 后）" if c["after_exercise_id"] else "（节首）"
                    lines.append(f"- **{cid}**（{c['plain_title']}）{after_s}{ref_s}：{body_one}")
                    for note in c["editor_notes"]:
                        lines.append(f"  - 编者注：{note.replace(chr(10), ' ')}")
                    for note in c["notices"]:
                        lines.append(f"  - 注意：{note.replace(chr(10), ' ')}")

            lines.append("### 本节习题概览")
            for eid in s["exercise_ids"]:
                e = ex_by_id[eid]
                part_tag = f"[{e['part']}]" if e["part"] else ""
                mode_tag = f"split:{len(e['subquestions'])}小题" if e["split_mode"] == "split_subquestions" else "atomic"
                stem_short = clean_tex_to_readable(e["prompt_tex"]).replace("\n", " ")
                if e["split_mode"] == "split_subquestions":
                    sub_preview = " | ".join(
                        f"{'*' if sq['starred'] else ''}({sq['num']}) {sq['stem_plain'].replace(chr(10), ' ')[:85]}"
                        for sq in e["subquestions"][:8]
                    )
                    if len(e["subquestions"]) > 8:
                        sub_preview += f" | ...共{len(e['subquestions'])}小题"
                    stem_line = f"{stem_short} => {sub_preview}"
                else:
                    stem_line = e["stem_plain"].replace("\n", " ")
                    if len(stem_line) > 260:
                        stem_line = stem_line[:260] + " ..."

                # Extract key solution hint (first 240 chars) + any method markers
                sol_one = e["solution_plain"].replace("\n", " ")
                sol_preview = sol_one[:240] + (" ..." if len(sol_one) > 240 else "")
                refs_tag = f" | 引用:{','.join(e['supp_refs'])}" if e["supp_refs"] else ""
                lines.append(f"- `{eid}` {part_tag} ({e['question_type']}, {mode_tag}){refs_tag}")
                lines.append(f"  - 题干：{stem_line}")
                lines.append(f"  - 解析摘录：{sol_preview}")
                for ed in e["editor_notes"]:
                    lines.append(f"  - 编者注：{ed.replace(chr(10), ' ')}")
                for nt in e["notices"]:
                    lines.append(f"  - 注意：{nt.replace(chr(10), ' ')}")
            lines.append("")

        out_path = out_dir / f"ch{idx:02d}.md"
        out_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    # Explicit opt-in: the legacy build and its output files remain unchanged.
    if "--qa-v2" in sys.argv[1:]:
        from qa_v2_tex_corpus import Extraction, OUT, emit
        from qa_v2_tex_supplements import extract, audit
        from qa_v2_tex_corpus import atomic_file, dump
        x = Extraction().run()
        manifest = emit(x, OUT)
        extra, owners, regions = extract()
        stats, failures = audit(extra, owners, regions)
        if failures:
            raise ValueError(f"Supplement source check: {failures[:5]}")
        atomic_file(OUT / "textbook_supplement_blocks.jsonl", "".join(dump(t) + "\n" for t in extra.docs))
        print(f"QA v2: {len(x.owners)} exercise IDs, {len(x.docs)} source blocks, {len(extra.docs)} supplemental blocks; legacy output untouched.")
        return
    corpus = parse_all()
    kg_dir = ROOT / "kg"
    kg_dir.mkdir(parents=True, exist_ok=True)
    out_json = kg_dir / "corpus_parsed.json"
    out_json.write_text(json.dumps(corpus, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    write_chapter_digests(corpus, kg_dir / "work")

    print("=== TeX Corpus Parse Summary ===")
    for k, v in corpus["stats"].items():
        print(f"  {k}: {v}")
    # Check conclusion numbering 1..93 completeness
    nums = sorted(int(c["number"]) for c in corpus["conclusions"] if c["number"].isdigit())
    missing = sorted(set(range(1, 94)) - set(nums))
    print(f"  conclusion_numbers: min={min(nums)}, max={max(nums)}, count={len(nums)}, missing={missing}")
    # Check subquestion solution coverage
    total_sq = 0
    sq_with_sol = 0
    sq_with_ans = 0
    for e in corpus["exercises"]:
        for sq in e["subquestions"]:
            total_sq += 1
            if sq["solution_tex"]:
                sq_with_sol += 1
            if sq["answer_tex"]:
                sq_with_ans += 1
    print(f"  subquestions: total={total_sq}, with_sol={sq_with_sol} ({sq_with_sol/max(1,total_sq)*100:.1f}%), with_ans={sq_with_ans} ({sq_with_ans/max(1,total_sq)*100:.1f}%)")
    # Print digest sizes
    for p in sorted((kg_dir / "work").glob("ch*.md")):
        print(f"  digest {p.name}: {p.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
