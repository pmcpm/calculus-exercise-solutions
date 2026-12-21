"""Generate the static reading pages from the A4 edition."""
from __future__ import annotations

import argparse
import re
import shutil
from collections import Counter
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs"
CMD = re.compile(r"\\([A-Za-z@]+\*?|.)", re.S)
WS = re.compile(r"\s*")
TEXT_END = re.compile(r"[\\$%{]")
QUESTION = re.compile(r"\\gsq(question|examquestion)\b")
SOLUTION = re.compile(r"\\gsq(?:solution(?:marknote|mark|lead|disp)|answer)\b")
GRID = {"one": 1, "two": 2, "three": 3, "four": 4, "rowthree": 3, "rowfour": 4}
WRAPPERS = {"gsqpairstart", "gsqkeep", "gsqbox", "center", "adjustbox", "minipage"}

# Exact color palette from style/gsquanjie-eb.cls
PDF_COLORS = {
    "gsqink": "#1E2B34",
    "gsqaccent": "#166970",
    "gsqaccentdark": "#104E54",
    "gsqaccentlight": "#DCECEB",
    "gsqwarm": "#A45B2A",
    "gsqrule": "#D4E0E1",
    "gsqmuted": "#647480",
    "gsqblue": "#166970",
    "gsqred": "#166970",
    "gsqbblue": "#166970",
    "gsqteal": "#166970",
    "gsqgreen": "#166970",
    "gsqgreen2": "#166970",
    "gsqlink": "#166970",
    "gsqorange": "#A45B2A",
    "gsqorange2": "#C45911",
    "gsqgrayA": "#BFBFBF",
    "gsqgrayB": "#A6A6A6",
    "gsqgrayC": "#D9D9D9",
    "gsqgrayD": "#7F807F",
    "gsqpurple": "#1E2B34",
    "gsqcurvepurple": "#704096",
    "minorNegative": "#cc3131",
    "minorViolet": "#92278f",
    "minorExcluded": "#bdbdbd",
}

MATH_COLOR_MACROS = {
    "gsqred": PDF_COLORS["gsqred"],
    "gsqblue": PDF_COLORS["gsqblue"],
    "gsqbblue": PDF_COLORS["gsqbblue"],
    "gsqgreen": PDF_COLORS["gsqgreen"],
    "gsqteal": PDF_COLORS["gsqteal"],
    "gsqorange": PDF_COLORS["gsqorange"],
    "gsqpurple": PDF_COLORS["gsqpurple"],
    "gsqgrayA": PDF_COLORS["gsqgrayA"],
    "gsqgrayB": PDF_COLORS["gsqgrayB"],
    "gsqgrayC": PDF_COLORS["gsqgrayC"],
    "gsqgrayD": PDF_COLORS["gsqgrayD"],
}

# Plain-text titles for sidebar conclusion links matching PDF bookmarks in gsquanjie-eb.cls
PLAIN_CONCLUSION_TITLES = {
    "9": "1^∞ 型极限的统一公式",
    "13": "f(x) = x^n|x| 的可导性",
    "28": "(1+x)^(1/x) 的 Maclaurin 展开",
    "49": "用 Parseval 等式求 ∑(n=1 至 ∞) 1/n⁴",
    "52": "n 维 Cauchy 不等式",
    "64": "欧拉定理（k 次齐次函数的性质）",
}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def strip_comments(text: str) -> str:
    return re.sub(r"(?<!\\)%[^\n]*", "", text)


def group(src: str, pos: int, left: str = "{", right: str = "}") -> tuple[str, int]:
    pos = WS.match(src, pos).end()
    if src[pos:pos + 1] != left:
        raise ValueError(f"Expected {left}: {src[pos:pos + 100]!r}")
    pos += 1
    start = pos
    depth = 1
    while pos < len(src):
        char = src[pos]
        if char == "\\":
            pos += 2
            continue
        if char == left:
            depth += 1
        elif char == right:
            depth -= 1
            if depth == 0:
                return src[start:pos], pos + 1
        pos += 1
    raise ValueError(f"Unclosed {left}: {src[start:start + 100]!r}")


def args(src: str, pos: int, count: int = 1) -> tuple[list[str], int]:
    values = []
    for _ in range(count):
        value, pos = group(src, pos)
        values.append(value)
    return values, pos


def optional(src: str, pos: int) -> tuple[str, int]:
    start = WS.match(src, pos).end()
    return group(src, start, "[", "]") if src[start:start + 1] == "[" else ("", pos)


def split_cells(source: str, sep: str):
    depth = 0
    pos = start = 0
    while pos < len(source):
        if depth == 0 and source.startswith(sep, pos):
            yield source[start:pos]
            pos += len(sep)
            start = pos
            continue
        if source[pos] == "\\":
            pos += 2
            continue
        depth += (source[pos] == "{") - (source[pos] == "}")
        pos += 1
    yield source[start:]


def split_paragraphs(source: str) -> list[str]:
    """Split TeX text on top-level blank lines or \\par commands (outside braces and math)."""
    parts: list[str] = []
    depth = 0
    in_math = ""
    pos = start = 0
    n = len(source)
    while pos < n:
        ch = source[pos]
        if ch == "\\":
            if not in_math and depth == 0:
                m = re.match(r"\\par(?![A-Za-z@])", source[pos:])
                if m:
                    seg = source[start:pos].strip()
                    if seg:
                        parts.append(seg)
                    pos += m.end()
                    start = pos
                    continue
            pos += 2
            continue
        if ch == "$":
            delim = "$$" if source.startswith("$$", pos) else "$"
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
            elif depth == 0 and ch in ("\r", "\n"):
                m = re.match(r"\r?\n[ \t]*\r?\n+", source[pos:])
                if m:
                    seg = source[start:pos].strip()
                    if seg:
                        parts.append(seg)
                    pos += m.end()
                    start = pos
                    continue
        pos += 1
    tail = source[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def expand_math_color_macros(text: str) -> str:
    """Replace \\gsqred{...}, \\gsqblue{...}, etc. inside math mode with {\\color{#HEX}...}."""
    pattern = re.compile(r"\\(" + "|".join(MATH_COLOR_MACROS) + r")(?![A-Za-z@])")
    out = []
    pos = 0
    while pos < len(text):
        match = pattern.search(text, pos)
        if not match:
            out.append(text[pos:])
            break
        out.append(text[pos:match.start()])
        macro = match.group(1)
        color_hex = MATH_COLOR_MACROS[macro]
        after = WS.match(text, match.end()).end()
        if text[after:after + 1] == "{":
            inner, next_pos = group(text, after)
            inner = expand_math_color_macros(inner)
            out.append(f"{{\\color{{{color_hex}}}{inner}}}")
            pos = next_pos
        else:
            out.append(f"\\color{{{color_hex}}}")
            pos = match.end()
    return "".join(out)


def extract_section_label(path: Path, chapter_index: int) -> str:
    src = strip_comments(read(path))
    match = re.search(r"\\gsqsection\b", src)
    if match:
        values, _ = args(src, match.end(), 3)
        code = values[1].strip()
        return f"习题 {code}" if "-" in code else f"总习题 {code}"
    stem = path.stem
    return f"总习题 {chapter_index}" if stem.startswith("zong") else "习题 " + stem.removeprefix("xiti")


def plain_conclusion_title(number: str, title_tex: str) -> str:
    if number in PLAIN_CONCLUSION_TITLES:
        return PLAIN_CONCLUSION_TITLES[number]
    text = title_tex
    text = re.sub(r"\\gsqstop\s*(?:\{\})?", ".", text)
    text = re.sub(r"\\(?:textbf|emph|textit|textrm|text|mathrm)\{([^{}]+)\}", r"\1", text)
    text = text.replace("$", "").replace("\\,", " ").replace("\\;", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


class Reader:
    def __init__(self, sections_meta: list[dict]):
        figures = read(ROOT / "style/gsq-svg-map.tex")
        self.figures = dict(re.findall(r"\\gsqSvgFigure\{([^}]+)\}\{([^}]+)\}", figures))
        self.labels = dict(re.findall(r"\\gsqSvgFigureLabel\{([^}]+)\}\{([^}]+)\}", figures))
        self.supplements: dict[str, str] = {}
        self.conclusions: list[dict] = []
        self.current_supp: str | None = None
        self.used: dict[str, tuple[str, str]] = {}
        self.unknown: Counter[str] = Counter()
        self.formulas = 0

        for meta in sections_meta:
            file = meta["path"]
            src = strip_comments(read(file))
            pos = 0
            while True:
                match = re.search(r"\\begin\{gsqconclusion\}", src[pos:])
                if not match:
                    break
                cur = pos + match.end()
                number, cur = optional(src, cur)
                title_tex, cur = group(src, cur)
                href = f"{file.stem}.html#supp-{number}"
                self.supplements[number] = href
                self.conclusions.append({
                    "number": number,
                    "href": href,
                    "slug": file.stem,
                    "section_label": meta["label"],
                    "chapter_index": meta["chapter_index"],
                    "chapter_title": meta["chapter_title"],
                    "title_tex": title_tex,
                    "plain_title": plain_conclusion_title(number, title_tex),
                })
                pos = cur

    def math(self, text: str, display: bool = False, extra_class: str = "") -> str:
        self.formulas += 1
        text = text.strip().replace("{dcases}", "{cases}")
        text = re.sub(r"(\\\\\[\s*[-+]?\d*\.?\d+)\s*bp(\s*\])", r"\1pt\2", text)
        text = re.sub(
            r"\\gsqrefnumcircle\{(\d+)\}",
            lambda m: chr(0x245F + int(m[1])) if 1 <= int(m[1]) <= 20 else f"({m[1]})",
            text,
        )
        text = re.sub(r"\\symbfit\b", r"\\boldsymbol", text)
        text = expand_math_color_macros(text)
        text = re.sub(
            r"(\\(?:textcolor|color)\{)([A-Za-z0-9]+)(\})",
            lambda m: m[1] + PDF_COLORS.get(m[2], m[2]) + m[3],
            text,
        )
        text = re.sub(r"\\text\{\\text\{([^{}]+)\}", r"\\text{\1", text)
        text = re.sub(r"\\gsqstop\s*(?:\{\})?", ".", text)
        if display:
            cls = f"display-math {extra_class}".strip()
            return f'<div class="{cls}">\\[' + escape(text) + r"\]</div>"
        return r'<span class="math">\(' + escape(text) + r"\)</span>"

    def figure(self, original: str, caption: str = "", trim: str = "") -> str:
        name = original.strip()
        suffix = "-" + re.sub(r"[^0-9]+", "-", trim).strip("-") if trim else ""
        mapped = self.figures.get(name)
        is_vector = bool(mapped and Path(mapped).suffix.lower() == ".pdf")
        ext = ".svg" if is_vector else ".png"
        file = Path(name).stem + suffix + ext
        self.used[file] = (name, trim)
        raw_label = self.labels.get(name, "")
        if r"\thegsqsupp" in raw_label:
            if not self.current_supp:
                raise ValueError(f"Unresolved \\thegsqsupp in figure label for {name!r}")
            raw_label = raw_label.replace(r"\,\thegsqsupp", f" {self.current_supp}")
            raw_label = raw_label.replace(r"\thegsqsupp", self.current_supp)
        label = raw_label.replace(r"\enspace", " ").replace(r"\,", " ")
        label = re.sub(r"\s+", " ", label).strip()
        caption_html = " ".join(filter(None, (escape(label), self.render(caption))))
        alt_text = label or "习题插图"
        return (
            f'<figure><img loading="lazy" decoding="async" src="figures/{file}"'
            f' alt="{escape(alt_text)}">'
            + (f"<figcaption>{caption_html}</figcaption>" if caption_html else "")
            + "</figure>"
        )

    def table(self, rows, overlay: str = "") -> str:
        cells = []
        for row in rows:
            row = re.sub(r"\\(?:toprule|midrule|bottomrule|hline)(?:\[[^\]]*\])?", "", row)
            row = re.sub(r"^\s*\[[\d.+-]+(?:pt|em|ex|mm|bp)\]", "", row)
            if row.strip():
                cells.append(
                    "<tr>" + "".join(f"<td>{self.render(c)}</td>" for c in split_cells(row, "&")) + "</tr>"
                )
        return (
            '<div class="table-scroll"><div class="table-inner"><table><tbody>'
            + "".join(cells)
            + "</tbody></table>"
            + overlay
            + "</div></div>"
        )

    def render(self, src: str) -> str:
        out = []
        pos = 0
        while pos < len(src):
            char = src[pos]
            if char == "%":
                end = src.find("\n", pos)
                pos = len(src) if end < 0 else end + 1
                continue
            if char == "$":
                delim = "$$" if src.startswith("$$", pos) else "$"
                start = pos + len(delim)
                match = re.search(r"(?<!\\)" + re.escape(delim), src[start:])
                if not match:
                    raise ValueError(f"Unclosed math: {src[pos:pos + 100]!r}")
                out.append(self.math(src[start:start + match.start()], delim == "$$"))
                pos = start + match.end()
                continue
            if char == "{":
                value, pos = group(src, pos)
                out.append(self.render(value))
                continue
            command = CMD.match(src, pos)
            if not command:
                stop = TEXT_END.search(src, pos + 1)
                end = stop.start() if stop else len(src)
                out.append(escape(src[pos:end].replace("~", "\N{NO-BREAK SPACE}")))
                pos = end
                continue
            name, pos = command[1].rstrip("*") or "*", command.end()
            if name in ("[", "("):
                close = r"\]" if name == "[" else r"\)"
                end = src.index(close, pos)
                out.append(self.math(src[pos:end], name == "["))
                pos = end + 2
            elif name in ("begin", "end"):
                env, pos = group(src, pos)
                if env in ("tabular", "tabular*", "gsqformulatable") and name == "begin":
                    if env == "tabular*":
                        _, pos = group(src, pos)
                    _, pos = optional(src, pos)
                    _, pos = group(src, pos)
                    close = r"\end{" + env + "}"
                    end = src.index(close, pos)
                    out.append(self.table(split_cells(src[pos:end], r"\\")))
                    pos = end + len(close)
                elif env == "gsqconclusion":
                    if name == "begin":
                        number, pos = optional(src, pos)
                        title, pos = group(src, pos)
                        self.current_supp = number
                        out.append(
                            f'<aside class="conclusion" id="supp-{escape(number)}">'
                            f'<div class="conclusion-head">'
                            f'<h3>补充结论 {escape(number)}：{self.render(title)}</h3>'
                            f'<a class="back-to-loc" href="conclusions.html#loc-{escape(number)}">返回目录</a>'
                            f'</div><div class="conclusion-body">'
                        )
                    else:
                        self.current_supp = None
                        out.append("</div></aside>")
                elif env == "gsqsubflow":
                    out.append('<div class="subflow">' if name == "begin" else "</div>")
                elif env == "wrapfigure":
                    if name == "begin":
                        _, pos = args(src, pos, 2)
                        out.append('<div class="preface-wrap">')
                    else:
                        out.append("</div>")
                elif env in ("adjustbox", "minipage") and name == "begin":
                    for _ in range(3 if env == "minipage" else 1):
                        _, pos = optional(src, pos)
                    _, pos = group(src, pos)
                elif env not in WRAPPERS:
                    self.unknown[f"{name}:{env}"] += 1
            elif name in ("gsqdisp", "gsqdispwide", "gsqsolutiondisp", "gsqleftdisp", "gsqsubdisp", "gsqsubmath", "gsqsubcontinuation"):
                values, pos = args(src, pos, 2 if name == "gsqsubdisp" else 1)
                extra = ""
                if name in ("gsqleftdisp", "gsqsubdisp", "gsqsubmath"):
                    extra = "left-disp"
                elif name == "gsqsubcontinuation":
                    extra = "sub-continuation"
                formula = self.math(values[-1], True, extra_class=extra)
                if len(values) == 2:
                    out.append(self.sub(values[0], formula, extra_class="sub-disp"))
                elif name == "gsqsolutiondisp" and self.current_supp:
                    out.append('<div class="supp-solution-head"><span class="solution-pill solution-pill-static">解析</span></div>' + formula)
                else:
                    out.append(formula)
            elif name == "gsqintegralrow":
                (n1, e1, n2, e2), pos = args(src, pos, 4)
                out.append(
                    '<div class="integral-row">'
                    f'<div class="integral-cell"><span class="integral-num">({escape(n1)})</span>'
                    f'<div class="integral-expr">{self.render(e1)}</div></div>'
                    f'<div class="integral-cell"><span class="integral-num">({escape(n2)})</span>'
                    f'<div class="integral-expr">{self.render(e2)}</div></div>'
                    "</div>"
                )
            elif name == "gsqfactorrow":
                (n1, e1, n2, e2), pos = args(src, pos, 4)
                out.append(
                    '<div class="integral-row factor-row">'
                    f'<div class="integral-cell factor-cell"><span class="circled">{escape(n1)}</span>'
                    f'<div class="integral-expr">{self.render(e1)}</div></div>'
                    f'<div class="integral-cell factor-cell"><span class="circled">{escape(n2)}</span>'
                    f'<div class="integral-expr">{self.render(e2)}</div></div>'
                    "</div>"
                )
            elif name in ("gsqfig", "gsqinclude", "gsqwrap", "gsqbigfig", "gsqbigfigtrim", "includegraphics"):
                _, pos = optional(src, pos)
                values, pos = args(src, pos, 2 if name == "gsqbigfigtrim" else 1)
                out.append(self.figure(values[0], trim=values[1] if len(values) == 2 else ""))
            elif name == "gsqfigpair":
                (cap1, img1, cap2, img2), pos = args(src, pos, 4)
                out.append('<div class="figure-pair">' + self.figure(img1, cap1) + self.figure(img2, cap2) + "</div>")
            elif name in ("gsqgridfourpair", "gsqgridthreepair"):
                values, pos = args(src, pos, 2)
                out.extend(self.render(v) for v in values)
            elif name.startswith("gsqgrid") and name[7:] in GRID:
                values, pos = args(src, pos, GRID[name[7:]] * 2)
                out.append(
                    '<ol class="part-grid">'
                    + "".join(f"<li>{self.sub(f'({n})', self.render(v))}</li>" for n, v in zip(values[::2], values[1::2]))
                    + "</ol>"
                )
            elif name == "gsqchoices":
                values, pos = args(src, pos, 4)
                out.append(
                    '<ol class="part-grid">'
                    + "".join(f"<li>{self.sub(f'({n})', self.render(v))}</li>" for n, v in zip("ABCD", values))
                    + "</ol>"
                )
            elif name == "gsqsub":
                (label, value), pos = args(src, pos, 2)
                out.append(self.sub(self.render(label), self.render(value)))
            elif name in ("gsqpara", "gsqindentpara", "gsqcenter", "gsqformulaentry"):
                value, pos = group(src, pos)
                out.append(f'<div class="{name[3:]}">{self.render(value)}</div>')
            elif name == "gsqeditor":
                value, pos = group(src, pos)
                out.append(
                    '<section class="editor">'
                    '<h2 class="editor-heading">编者注</h2>'
                    f'<div class="editor-body"><div class="indentpara">{self.render(value)}</div></div>'
                    "</section>"
                )
            elif name in ("gsqnotice", "gsqeditornote"):
                value, pos = group(src, pos)
                label = "注意" if name == "gsqnotice" else "编者注"
                paras = split_paragraphs(value) or [value]
                rendered_paras = []
                for idx_p, para_src in enumerate(paras):
                    para_html = self.render(para_src)
                    para_html = re.sub(r"<br>\s*(<div class=\"display-math\")", r"\1", para_html)
                    if idx_p == 0:
                        rendered_paras.append(f'<div class="callout-para"><strong>{label}</strong> {para_html}</div>')
                    else:
                        rendered_paras.append(f'<div class="callout-para">{para_html}</div>')
                out.append(f'<div class="callout {name[3:]}">{"".join(rendered_paras)}</div>')
            elif name == "gsqanswer":
                value, pos = group(src, pos)
                out.append(f'<div class="answer"><span class="answer-pill">答案</span> {self.render(value)}</div>')
            elif name in ("gsqanalysis", "gsqproof", "gsqmethod"):
                value, pos = group(src, pos)
                label = {"gsqanalysis": "分析", "gsqproof": "证明", "gsqmethod": ""}[name]
                out.append(
                    f'<div class="{name[3:]}">'
                    + (f"<strong>{label}</strong> " if label else "")
                    + self.render(value)
                    + "</div>"
                )
            elif name in ("gsqsolutionlead", "gsqsolutionmarknote"):
                values, pos = args(src, pos, 2 if name == "gsqsolutionlead" else 1)
                prefix = '<span class="solution-pill solution-pill-static">解析</span> ' if self.current_supp else ""
                out.append('<div class="para supp-solution">' + prefix + " ".join(self.render(v) for v in values) + "</div>" if self.current_supp else '<div class="para">' + " ".join(self.render(v) for v in values) + "</div>")
            elif name == "gsqsolutionmark":
                if self.current_supp:
                    out.append('<div class="supp-solution-head"><span class="solution-pill solution-pill-static">解析</span></div>')
            elif name == "gsqsuppexample":
                (number, attribution, value), pos = args(src, pos, 3)
                attr_html = f'<span class="exam-tag">{self.render(attribution)}</span>' if attribution.strip() else ""
                out.append(
                    '<div class="example">'
                    f'<span class="question-number example-pill">例 {escape(number)}</span>'
                    f'<div class="example-body">{attr_html}{self.render(value)}</div>'
                    "</div>"
                )
            elif name == "gsqpart":
                value, pos = group(src, pos)
                out.append(f'<h2 class="part-title" id="part-{escape(value)}"><span>({escape(value)})</span></h2>')
            elif name in ("gsqsuppref", "gsqsupprefrange"):
                values, pos = args(src, pos, 2 if name.endswith("range") else 1)
                out.append(
                    "–".join(
                        f'<a class="supp-ref" href="{self.supplements[v]}">补充结论 {escape(v)}</a>'
                        if v in self.supplements
                        else f"补充结论 {escape(v)}"
                        for v in values
                    )
                )
            elif name == "gsqintegrationtable":
                (_, a, b, lines), pos = args(src, pos, 4)
                marks = "".join(
                    f'<i aria-hidden="true" class="{kind} {color}" style="--at:{float(where) * 100:.3f}%"></i>'
                    for kind, color, where in re.findall(r"\\gsq(diag|vline)\{(\w+)\}\{([0-9.]+)\}", lines)
                )
                out.append(self.table([a, b], marks))
            elif name in ("gsqstop", " ", ",", ";", "!", "quad", "qquad", "enspace", "thinspace"):
                if name == "gsqstop":
                    # Consume optional empty braces \gsqstop{}
                    nxt = WS.match(src, pos).end()
                    if src[nxt:nxt + 2] == "{}":
                        pos = nxt + 2
                    out.append(".")
                else:
                    out.append(" ")
            elif name == "LaTeX":
                nxt = WS.match(src, pos).end()
                if src[nxt:nxt + 2] == "{}":
                    pos = nxt + 2
                out.append("LaTeX")
            elif name == "textasciitilde":
                nxt = WS.match(src, pos).end()
                if src[nxt:nxt + 2] == "{}":
                    pos = nxt + 2
                out.append("~")
            elif name == "gsqifreplica":
                values, pos = args(src, pos, 2)
                out.append(self.render(values[1]))
            elif name == "ifcsname":
                end = src.find(r"\fi", pos)
                pos = end + 3 if end >= 0 else len(src)
            elif name in ("newlength", "gsqsignw", "gsqsignwv"):
                # Skip length declarations used in preface signatures
                if name == "newlength":
                    nxt = WS.match(src, pos).end()
                    m = CMD.match(src, nxt)
                    if m:
                        pos = m.end()
            elif name == "settowidth":
                _, pos = args(src, pos, 2)
            elif name == "makebox":
                for _ in range(2):
                    _, pos = optional(src, pos)
                value, pos = group(src, pos)
                out.append(self.render(value))
            elif name in ("adjustbox", "textcolor", "renewcommand"):
                values, pos = args(src, pos, 2)
                if name != "renewcommand":
                    out.append(self.render(values[1]))
            elif name in ("color", "definecolor", "addvspace"):
                _, pos = args(src, pos, 3 if name == "definecolor" else 1)
            elif name in ("mbox", "textup", "nolinkurl"):
                value, pos = group(src, pos)
                out.append(self.render(value) if name != "nolinkurl" else escape(value))
            elif name in ("gsqurlb", "gsqurl", "href", "url"):
                values, pos = args(src, pos, 1 if name == "url" else 2)
                url = values[0]
                text = self.render(values[1]) if len(values) == 2 else escape(url)
                if urlsplit(url).scheme in ("http", "https", "mailto"):
                    out.append(f'<a href="{escape(url)}" target="_blank" rel="noopener">{text}</a>')
                else:
                    out.append(text)
            elif name in ("gsqrefnumcircle", "gsqcircled"):
                value, pos = group(src, pos)
                out.append(f'<span class="circled">{self.render(value)}</span>')
            elif name in (
                "textbf", "emph", "textit", "underline", "text", "textrm", "gsqmethodinline", "gsqtablelabel",
                "gsqblue", "gsqbblue", "gsqred", "gsqorange", "gsqgrayA", "gsqgrayB", "gsqgrayC", "gsqgrayD",
                "gsqgreen", "gsqteal", "gsqpurple",
            ):
                value, pos = group(src, pos)
                tag = (
                    "strong" if name in ("textbf", "gsqmethodinline", "gsqtablelabel")
                    else "em" if name in ("emph", "textit")
                    else "u" if name == "underline"
                    else "span"
                )
                out.append(f'<{tag} class="{name}">{self.render(value)}</{tag}>')
            elif name in ("hspace", "vspace", "vphantom", "phantom", "label", "setlength", "rule", "gsqneedspace"):
                _, pos = args(src, pos, 2 if name in ("setlength", "rule") else 1)
                if name == "hspace":
                    out.append('<span class="space"></span>')
            elif name in ("nopagebreak", "pagebreak", "linebreak"):
                _, pos = optional(src, pos)
                if name == "linebreak":
                    out.append("<br>")
            elif name in ("\\", "par", "newline"):
                _, pos = optional(src, pos)
                out.append("<br>")
            elif name in ("%", "_", "&", "#", "$", "{", "}"):
                out.append(escape(name))
            elif name not in (
                "gsqclearwrap", "gsqsongfont", "gsqunicodefont", "gsqtitle", "noindent",
                "centering", "smallskip", "medskip", "bigskip", "raggedright", "relax", "small", "normalsize",
                "bfseries", "itshape", "hfill", "ignorespaces", "protect", "endgraf", "WFclear",
                "begingroup", "endgroup",
            ):
                self.unknown[name] += 1
        return "".join(out)

    @staticmethod
    def sub(label: str, value: str, extra_class: str = "") -> str:
        cls = f"sub {extra_class}".strip()
        return f'<div class="{cls}"><span class="sub-label">{label}</span><div class="sub-content">{value}</div></div>'

    def render_preface(self, path: Path) -> str:
        src = strip_comments(read(path))
        # Replace TeX right-aligned signature blocks with clean semantic HTML markers
        sig_pattern = re.compile(
            r"(?:\\newlength\\gsqsignw[a-z]*\s*(?:\\settowidth\{\\gsqsignw[a-z]*\}\{[^}]*\})?\s*)?"
            r"\\par\\noindent\\hfill\\makebox\[\\gsqsignw[a-z]*\]\[c\]\{([^}]+)\}\\par\s*"
            r"\\noindent\\hfill\s*([^\r\n\\]+?)\\par",
            re.S,
        )
        signatures: list[tuple[str, str]] = []

        def stash_sig(match):
            idx = len(signatures)
            signatures.append((match.group(1).strip(), match.group(2).strip()))
            return f"@@GSQSIG{idx}@@"

        src = sig_pattern.sub(stash_sig, src)
        # Clean stray \par\bigskip or \vspace{...} between paragraphs
        src = re.sub(r"\\par\s*\\bigskip", "", src)
        src = re.sub(r"\\vspace\*?\{[^}]*\}", "", src)
        html = self.render(src)
        for idx, (author, date) in enumerate(signatures):
            sig_html = (
                '<div class="preface-sign">'
                '<div class="preface-sign-box">'
                f'<span class="sign-author">{escape(author)}</span>'
                f'<span class="sign-date">{escape(date)}</span>'
                "</div></div>"
            )
            html = html.replace(f"@@GSQSIG{idx}@@", sig_html)
        return html

    def section(self, source: str, slug: str) -> tuple[str, int]:
        start = re.search(r"\\gsqsection\b", source).end()
        _, start = args(source, start, 3)
        source = source[start:]
        questions = list(QUESTION.finditer(source))
        chunks = []
        numbers: Counter[str] = Counter()
        cursor = 0
        for index, marker in enumerate(questions):
            chunks.append(self.render(source[cursor:marker.start()]))
            values, start = args(source, marker.end(), 2 if marker[1] == "question" else 1)
            label = values[0]
            stop = questions[index + 1].start() if index + 1 < len(questions) else len(source)
            boundary = re.search(r"\\gsqpart\b", source[start:stop])
            cursor = start + boundary.start() if boundary else stop
            content = source[start:cursor]
            solution = SOLUTION.search(content)
            if solution:
                division = solution.start()
            elif label == "拓展·第十届预赛":
                # This worked example begins its proof without a heading in the PDF.
                division = content.index(r"\gsqpara{对于$\mathrm{LHS}$")
            else:
                raise ValueError(f"{slug} {label}: missing solution boundary")
            numbers[label] += 1
            key = "q-" + label if label.isdecimal() else f"exam-{index + 1}"
            if numbers[label] > 1:
                key += f"-{numbers[label]}"
            number = escape(label.zfill(2)) if label.isdecimal() else self.render(label)
            statement = self.render(values[1]) if len(values) > 1 else ""
            chunks.append(
                f'<article class="exercise" id="{key}"><header class="question">'
                f'<a class="question-number" href="#{key}" aria-label="链接到本题">{number}</a>'
                f'<div class="question-text">{statement}</div></header>{self.render(content[:division])}'
                f'<details class="solution"><summary><span class="solution-pill">解析</span></summary>'
                f'<div class="solution-body">{self.render(content[division:])}</div></details></article>'
            )
        chunks.append(self.render(source[cursor:]))
        return "".join(chunks), len(questions)

    def export_images(self, pdf: Path) -> None:
        destination = SITE / "figures"
        destination.mkdir(parents=True, exist_ok=True)
        # Remove obsolete generated images (e.g., old PNGs replaced by vector SVGs)
        for existing in destination.iterdir():
            if existing.is_file() and existing.name not in self.used:
                existing.unlink()
        for file, (original, trim) in self.used.items():
            source = self.figures.get(original)
            if not source:
                candidates = [ROOT / "tex/figures/legacy" / original, ROOT / "tex/frontmatter/assets" / original]
                source = next((p for p in candidates if p.is_file()), None)
            if not source:
                raise FileNotFoundError(original)
            source_path = source if isinstance(source, Path) else (ROOT / source)
            if source_path.suffix.lower() in (".png", ".jpg", ".jpeg") and not trim:
                shutil.copy2(source_path, destination / file)
                continue
            with pymupdf.open(source_path) as image:
                page = image[0]
                clip = page.rect
                dimensions = re.findall(r"([-+]?\d*\.?\d+)\s*(?:bp|pt)?", trim)
                if len(dimensions) == 4:
                    left, bottom, right, top = map(float, dimensions)
                    candidate = pymupdf.Rect(clip.x0 + left, clip.y0 + top, clip.x1 - right, clip.y1 - bottom)
                    if not candidate.is_empty:
                        clip = candidate
                        page.set_cropbox(clip)
                if file.endswith(".svg"):
                    svg_text = page.get_svg_image(text_as_path=True)
                    write(destination / file, svg_text)
                else:
                    scale = min(3, 1000 / clip.width)
                    page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False).save(destination / file)
        with pymupdf.open(pdf) as document:
            document[0].get_pixmap(matrix=pymupdf.Matrix(0.66, 0.66), alpha=False).save(SITE / "cover.png")


def reader_typography(name: str, html: str) -> str:
    """Protect prose labels from the reader's automatic variable detection."""
    if name in ("xiti3-3.html", "xiti4-7.html", "conclusions.html"):
        html = re.sub(r'(?<=，)s\.t\.(?=\s*<span class="math">)',
                      '<span class="kg-skip-math upright-label">s.t.</span>', html)
        html = re.sub(r'<span class="gsqbblue">([ivx]+\.)</span>',
                      r'<span class="gsqbblue kg-skip-math upright-label">\1</span>', html)
    if name in ("xiti4-3.html","conclusions.html"):
        # The last formula belongs in the same scrollable grid as the other eight.
        html = re.sub(r'</tbody></table></div></div>\s*<div class="para">(<span class="circled">9</span> <span class="math">\\\(\\dm\{\\int_\{0\}\^\{1\}f\(x\).*?</span>)</div>',
                      r'<tr><td colspan="2">\1</td></tr></tbody></table></div></div>', html)
    return html


def build(pdf: Path, *, local_study: bool = False) -> None:
    global SITE
    SITE = ROOT / ("kg/local/qa-agent-web/docs" if local_study else "docs")
    main = read(ROOT / "main.tex")
    parts = re.split(r"\\chapter\{([^}]+)\}", main)
    chapters = []
    sections_meta = []
    for n, (title, text) in enumerate(zip(parts[1::2], parts[2::2]), 1):
        files = re.findall(r"\\input\{(tex/chapters/[^}]+)\}", text)
        sec_list = []
        for file in files:
            path = ROOT / file
            label = extract_section_label(path, n)
            sec_list.append((path, label))
            sections_meta.append({
                "path": path,
                "label": label,
                "chapter_index": n,
                "chapter_title": title,
            })
        chapters.append((title, sec_list))
    paths = [meta["path"] for meta in sections_meta]
    if not paths:
        raise ValueError("No chapter sources found")

    reader = Reader(sections_meta)
    version = re.search(r"\\BookVersion\{([^}]+)\}", main)[1]
    release = f"https://github.com/pmcpm/calculus-exercise-solutions/releases/tag/{version}"
    template = read(ROOT / "scripts/page.html")

    # Pre-render sidebar conclusion titles with compact inline MathJax (no \displaystyle)
    sidebar_conclusion_titles = [
        reader.render(re.sub(r"\\displaystyle\b", "", item["title_tex"]))
        for item in reader.conclusions
    ]

    def build_nav(current: str = "", current_chapter: int = 0) -> str:
        nav = []
        # 1. Preface group
        preface_open = " open" if current in ("preface-v2", "preface-v1") else ""
        pref_v2_cur = ' aria-current="page"' if current == "preface-v2" else ""
        pref_v1_cur = ' aria-current="page"' if current == "preface-v1" else ""
        nav.append(
            f'<details class="nav-chapter nav-front"{preface_open}>'
            f'<summary><b>序</b>序言</summary>'
            f'<div>'
            f'<a href="preface-v2.html"{pref_v2_cur}>第二版序</a>'
            f'<a href="preface-v1.html"{pref_v1_cur}>序</a>'
            f'</div></details>'
        )

        # 2. Supplementary conclusions group (TOC page + 93 quick-jump items)
        conc_open = " open" if current == "conclusions" else ""
        conc_cur = ' aria-current="page"' if current == "conclusions" else ""
        conc_links = [f'<a class="nav-conclusions-all" href="conclusions.html"{conc_cur}>全部补充结论目录（{len(reader.conclusions)} 条）</a>']
        for item, rendered_title in zip(reader.conclusions, sidebar_conclusion_titles):
            conc_links.append(
                f'<a href="{item["href"]}">补充结论 {escape(item["number"])}：{rendered_title}</a>'
            )
        nav.append(
            f'<details class="nav-chapter nav-conclusions"{conc_open}>'
            f'<summary><b>结</b>补充结论</summary>'
            f'<div class="nav-conclusions-list">{"".join(conc_links)}</div></details>'
        )

        # 3. Chapters 1..10
        for i, (chapter, sections) in enumerate(chapters, 1):
            opened = " open" if i == current_chapter else ""
            links = []
            for file, label in sections:
                active = ' aria-current="page"' if current == file.stem else ""
                links.append(f'<a href="{file.stem}.html"{active}>{escape(label)}</a>')
            nav.append(
                f'<details class="nav-chapter"{opened}><summary><b>{i:02}</b>{escape(chapter)}</summary>'
                f'<div>{"".join(links)}</div></details>'
            )
        return "".join(nav)

    if not local_study:
        import json
        from stage2_reader_overlay import annotate
        public_index = json.loads(read(SITE / "kg/local/stage2/questions.json"))

    def page(name: str, title: str, body: str, current: str = "", current_chapter: int = 0, main_class: str = "") -> None:
        values = {
            "TITLE": escape(title),
            "BODY": reader_typography(name, body),
            "NAV": build_nav(current, current_chapter),
            "VERSION": escape(version),
            "RELEASE": escape(release),
            "MAINCLASS": main_class,
        }
        html = re.sub(r"@@([A-Z]+)@@", lambda match: values[match[1]], template)
        if not local_study:
            html = annotate(Path(name).stem, html, public_index, {}, original=True)
            html = html.replace('data-study-base="../kg/local/stage2/"', 'data-study-base="kg/local/stage2/"')
            for asset in ("study-dock.css", "study-dock.js"):
                html = html.replace(f'"{asset}"', f'"{asset}?v=learn5"')
            html = html.replace("</head>", '<link rel="stylesheet" href="/calculus-exercise-solutions/pdf-view/pdf-view.css">'
                 '<script defer src="/calculus-exercise-solutions/pdf-view/pdf-view.js?v=learn5"></script>'
                 '<link rel="stylesheet" href="campus.css"><script defer src="campus.js"></script></head>')
        write(SITE / name, html)

    # Build preface pages
    preface_v2_html = (
        '<article class="book-paper preface-paper">'
        '<header class="preface-header"><h1>第二版序</h1><div class="section-rule" aria-hidden="true"></div></header>'
        f'<div class="preface-content">{reader.render_preface(ROOT / "tex/frontmatter/preface-v2.tex")}</div>'
        '<nav class="adjacent"><a href="index.html">← 返回首页</a><a href="preface-v1.html">序 →</a></nav>'
        "</article>"
    )
    page("preface-v2.html", "第二版序", preface_v2_html, current="preface-v2", main_class="reading-page")

    preface_v1_html = (
        '<article class="book-paper preface-paper">'
        '<header class="preface-header"><h1>序</h1><div class="section-rule" aria-hidden="true"></div></header>'
        f'<div class="preface-content">{reader.render_preface(ROOT / "tex/frontmatter/preface-long.tex")}</div>'
        '<nav class="adjacent"><a href="preface-v2.html">← 第二版序</a><a href="conclusions.html">补充结论目录 →</a></nav>'
        "</article>"
    )
    page("preface-v1.html", "序", preface_v1_html, current="preface-v1", main_class="reading-page")

    # Build supplementary conclusions directory page (mirroring PDF page VII)
    conc_items = []
    for item in reader.conclusions:
        title_html = reader.render(item["title_tex"])
        conc_items.append(
            f'<li class="loc-item" id="loc-{escape(item["number"])}">'
            f'<a href="{item["href"]}">'
            f'<span class="loc-title">补充结论 {escape(item["number"])}：{title_html}</span>'
            f'<span class="loc-dots" aria-hidden="true"></span>'
            f'<span class="loc-sec">{escape(item["section_label"])}</span>'
            f"</a></li>"
        )
    conclusions_html = (
        '<article class="book-paper loc-paper">'
        '<header class="loc-header">'
        '<p class="chapter-kicker">全书索引</p>'
        '<h1>补充结论</h1>'
        f'<p class="loc-subtitle">共收录 {len(reader.conclusions)} 条补充结论，点击可直接跳转至对应章节位置</p>'
        "</header>"
        f'<ol class="loc-grid">{"".join(conc_items)}</ol>'
        '<nav class="adjacent"><a href="preface-v1.html">← 序</a><a href="xiti1-1.html">习题 1-1 →</a></nav>'
        "</article>"
    )
    page("conclusions.html", "补充结论", conclusions_html, current="conclusions", main_class="reading-page")

    # Build all 75 section pages
    total = 0
    cards = []
    for i, (chapter, sections) in enumerate(chapters, 1):
        cards.append(
            f'<a class="chapter-card" href="{sections[0][0].stem}.html"><b>{i:02}</b>'
            f'<span>{escape(chapter)}<small>{len(sections)} 节</small></span><i aria-hidden="true">→</i></a>'
        )
        for file, label in sections:
            source = strip_comments(read(file))
            try:
                body, count = reader.section(source, file.stem)
            except Exception as error:
                raise ValueError(f"Failed to convert {file.name}: {error}") from error
            total += count
            idx = paths.index(file)
            previous = f'<a href="{paths[idx - 1].stem}.html">← 上一节</a>' if idx else '<a href="conclusions.html">← 补充结论</a>'
            following = f'<a href="{paths[idx + 1].stem}.html">下一节 →</a>' if idx + 1 < len(paths) else ""
            heading = (
                '<div class="section-heading">'
                f'<p class="section-chapter">第 {i} 章 {escape(chapter)}</p>'
                f'<h1>{escape(label)}</h1>'
                '<div class="section-rule" aria-hidden="true"></div>'
                f'<div class="section-tools"><span>共 {count} 道题</span>'
                '<button id="toggle-solutions" type="button">展开全部解析</button></div>'
                "</div>"
            )
            page_body = (
                '<div class="book-paper">'
                + heading
                + body
                + f'<nav class="adjacent">{previous}{following}</nav>'
                + "</div>"
            )
            page(file.stem + ".html", label, page_body, current=file.stem, current_chapter=i, main_class="reading-page")

    summary = f"共 {len(chapters)} 章、{len(paths)} 节、{total} 道题、{len(reader.conclusions)} 条补充结论"
    home_html = (
        read(ROOT / "scripts/home.html")
        .replace("@@SUMMARY@@", summary)
        .replace("@@SUPPCOUNT@@", str(len(reader.conclusions)))
        .replace("@@CARDS@@", "".join(cards))
    )
    if not local_study:
        target = '<a class="front-card" href="conclusions.html">'
        home_html = home_html.replace(target, '<a class="front-card" href="backup/"><b>存</b>'
          '<span>本机学习记录备份<small>导出错题、进度与练习卷，换设备时再导入</small></span><i aria-hidden="true">→</i></a>' + target)
    page("index.html", "在线习题解析", home_html, main_class="home-page")

    reader.export_images(pdf)
    dest = SITE / "calculus-exercises-a4.pdf"
    if dest.resolve() != pdf.resolve():
        shutil.copy2(pdf, dest)
    write(SITE / ".nojekyll", "")
    if local_study:
        from stage2_reader_overlay import install
        install(ROOT, SITE)
    print(f"{summary} | {reader.formulas} formulas | {len(reader.used)} figures")
    if reader.unknown:
        print("Other TeX commands:", dict(reader.unknown))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local-study", action="store_true", help="生成教材阅读页时接入本地知识图谱问答")
    mode.add_argument("--refresh-local-study", action="store_true", help="刷新 8768 本机问答副本，不重编 PDF")
    args = parser.parse_args()
    if args.refresh_local_study:
        SITE = ROOT / "kg/local/qa-agent-web/docs"
        if args.pdf is not None:
            parser.error("--refresh-local-study 不接受 PDF 参数")
        from stage2_reader_overlay import install
        print(f"本机问答已接入 {install(ROOT, SITE)} 个教材阅读页")
    elif args.pdf is None:
        parser.error("请提供源 PDF，或使用 --refresh-local-study")
    else:
        build(args.pdf, local_study=args.local_study)
