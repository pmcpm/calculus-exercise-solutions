"""Generate the static reading pages from the A4 edition."""
from __future__ import annotations

import argparse
import shutil
import re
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
WRAPPERS = {"gsqpairstart", "gsqsubflow", "gsqkeep", "gsqbox", "center", "adjustbox", "minipage"}


def read(path):
    return path.read_text(encoding="utf-8-sig")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def group(src, pos, left="{", right="}"):
    pos = WS.match(src, pos).end()
    if src[pos:pos+1] != left:
        raise ValueError(f"Expected {left}: {src[pos:pos+100]!r}")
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
        if char == right:
            depth -= 1
            if depth == 0:
                return src[start:pos], pos+1
        pos += 1
    raise ValueError(f"Unclosed {left}: {src[start:start+100]!r}")


def args(src, pos, count=1):
    values = []
    for _ in range(count):
        value, pos = group(src, pos)
        values.append(value)
    return values, pos


def optional(src, pos):
    start = WS.match(src, pos).end()
    return group(src, start, "[", "]") if src[start:start+1] == "[" else ("", pos)


def split_cells(source, sep):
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


class Reader:
    def __init__(self, paths):
        figures = read(ROOT / "style/gsq-svg-map.tex")
        self.figures = dict(re.findall(r"\\gsqSvgFigure\{([^}]+)\}\{([^}]+)\}", figures))
        self.labels = dict(re.findall(r"\\gsqSvgFigureLabel\{([^}]+)\}\{([^}]+)\}", figures))
        self.supplements = {
            n: f"{file.stem}.html#supp-{n}" for file in paths
            for n in re.findall(r"\\begin\{gsqconclusion\}\[(\d+)\]", read(file))
        }
        self.used = {}
        self.unknown = Counter()
        self.formulas = 0

    def math(self, text, display=False):
        self.formulas += 1
        text = text.strip().replace("{dcases}", "{cases}")
        text = re.sub(r"(\\\\\[\s*[-+]?\d*\.?\d+)\s*bp(\s*\])", r"\1pt\2", text)
        text = re.sub(r"\\gsqrefnumcircle\{(\d+)\}",
                      lambda m: chr(0x245f+int(m[1])) if 1 <= int(m[1]) <= 20 else f"({m[1]})", text)
        colors = {"gsqgreen": "#23704e", "gsqred": "#a32d36", "gsqorange2": "#a05319",
                  "gsqgreen2": "#23704e", "gsqaccent": "#166970", "gsqaccentdark": "#104e54",
                  "gsqcurvepurple": "#754b88", "minorNegative": "#cc3131",
                  "minorViolet": "#92278f", "minorExcluded": "#bdbdbd"}
        text = re.sub(r"(\\(?:textcolor|color)\{)([A-Za-z0-9]+)(\})",
                      lambda m: m[1] + colors.get(m[2], m[2]) + m[3], text)
        text = re.sub(r"\\text\{\\text\{([^{}]+)\}", r"\\text{\1", text)
        text = re.sub(r"\\gsqstop\s*(?:\{\})?", ".", text)
        if display:
            return r'<div class="display-math">\[' + escape(text) + r"\]</div>"
        return r'<span class="math">\(' + escape(text) + r"\)</span>"

    def figure(self, original, caption="", trim=""):
        name = original.strip()
        suffix = "-" + re.sub(r"[^0-9]+", "-", trim).strip("-") if trim else ""
        file = Path(name).stem + suffix + ".png"
        self.used[file] = (name, trim)
        label = self.labels.get(name, "").replace(r"\enspace", " ")
        caption_html = " ".join(filter(None, (escape(label), self.render(caption))))
        return (f'<figure><img loading="lazy" decoding="async" src="figures/{file}"'
                f' alt="{escape(label or "习题插图")}">'
                + (f"<figcaption>{caption_html}</figcaption>" if caption_html else "") + "</figure>")

    def table(self, rows, overlay=""):
        cells = []
        for row in rows:
            row = re.sub(r"\\(?:toprule|midrule|bottomrule|hline)(?:\[[^\]]*\])?", "", row)
            row = re.sub(r"^\s*\[[\d.+-]+(?:pt|em|ex|mm|bp)\]", "", row)
            if row.strip():
                cells.append("<tr>" + "".join(f"<td>{self.render(c)}</td>" for c in split_cells(row, "&")) + "</tr>")
        return '<div class="table-scroll"><div class="table-inner"><table><tbody>' + "".join(cells) + "</tbody></table>" + overlay + "</div></div>"

    def render(self, src):
        out = []
        pos = 0
        while pos < len(src):
            char = src[pos]
            if char == "%":
                end = src.find("\n", pos)
                pos = len(src) if end < 0 else end+1
                continue
            if char == "$":
                delim = "$$" if src.startswith("$$", pos) else "$"
                start = pos+len(delim)
                match = re.search(r"(?<!\\)" + re.escape(delim), src[start:])
                if not match:
                    raise ValueError(f"Unclosed math: {src[pos:pos+100]!r}")
                out.append(self.math(src[start:start+match.start()], delim == "$$"))
                pos = start+match.end()
                continue
            if char == "{":
                value, pos = group(src, pos)
                out.append(self.render(value))
                continue
            command = CMD.match(src, pos)
            if not command:
                stop = TEXT_END.search(src, pos+1)
                end = stop.start() if stop else len(src)
                out.append(escape(src[pos:end].replace("~", "\N{NO-BREAK SPACE}")))
                pos = end
                continue
            name, pos = command[1].rstrip("*") or "*", command.end()
            if name in ("[", "("):
                close = r"\]" if name == "[" else r"\)"
                end = src.index(close, pos)
                out.append(self.math(src[pos:end], name == "["))
                pos = end+2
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
                    pos = end+len(close)
                elif env == "gsqconclusion":
                    if name == "begin":
                        number, pos = optional(src, pos)
                        title, pos = group(src, pos)
                        out.append(f'<aside class="conclusion" id="supp-{escape(number)}">'
                                   f'<h3>补充结论 {escape(number)} · {self.render(title)}</h3><div>')
                    else:
                        out.append("</div></aside>")
                elif env in ("adjustbox", "minipage") and name == "begin":
                    for _ in range(3 if env == "minipage" else 1):
                        _, pos = optional(src, pos)
                    _, pos = group(src, pos)
                elif env not in WRAPPERS:
                    self.unknown[f"{name}:{env}"] += 1
            elif name in ("gsqdisp", "gsqdispwide", "gsqsolutiondisp", "gsqleftdisp", "gsqsubdisp", "gsqsubmath"):
                values, pos = args(src, pos, 2 if name == "gsqsubdisp" else 1)
                formula = self.math(values[-1], True)
                out.append(self.sub(values[0], formula) if len(values) == 2 else formula)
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
                values, pos = args(src, pos, GRID[name[7:]]*2)
                out.append('<ol class="part-grid">' + "".join(
                    f"<li>{self.sub(f'({n})', self.render(v))}</li>" for n,v in zip(values[::2],values[1::2])) + "</ol>")
            elif name == "gsqchoices":
                values, pos = args(src, pos, 4)
                out.append('<ol class="part-grid">' + "".join(
                    f"<li>{self.sub(f'{n}.', self.render(v))}</li>" for n,v in zip("ABCD",values)) + "</ol>")
            elif name == "gsqsub":
                (label, value), pos = args(src, pos, 2)
                out.append(self.sub(self.render(label), self.render(value)))
            elif name in ("gsqpara", "gsqindentpara", "gsqcenter", "gsqformulaentry"):
                value, pos = group(src, pos)
                out.append(f'<div class="{name[3:]}">{self.render(value)}</div>')
            elif name in ("gsqanswer", "gsqanalysis", "gsqproof", "gsqeditor", "gsqnotice", "gsqeditornote", "gsqmethod"):
                value, pos = group(src, pos)
                label = {"gsqanswer":"答案", "gsqanalysis":"分析", "gsqproof":"证明", "gsqeditor":"编者注",
                         "gsqnotice":"注意", "gsqeditornote":"编者注", "gsqmethod":""}[name]
                out.append(f'<div class="{name[3:]}">' + (f"<strong>{label}</strong> " if label else "")
                           + self.render(value) + "</div>")
            elif name in ("gsqsolutionlead", "gsqsolutionmarknote"):
                values, pos = args(src, pos, 2 if name == "gsqsolutionlead" else 1)
                out.append("<div class=\"para\">" + " ".join(self.render(v) for v in values) + "</div>")
            elif name == "gsqsuppexample":
                (number, attribution, value), pos = args(src, pos, 3)
                suffix = " · " + self.render(attribution) if attribution else ""
                out.append(f'<div class="example"><strong>例 {escape(number)}{suffix}</strong> {self.render(value)}</div>')
            elif name == "gsqpart":
                value, pos = group(src, pos)
                out.append(f'<h2 class="part-title" id="part-{escape(value)}">({escape(value)})</h2>')
            elif name in ("gsqsuppref", "gsqsupprefrange"):
                values, pos = args(src, pos, 2 if name.endswith("range") else 1)
                out.append("–".join(
                    f'<a href="{self.supplements[v]}">补充结论 {escape(v)}</a>'
                    if v in self.supplements else f"补充结论 {escape(v)}" for v in values))
            elif name == "gsqintegrationtable":
                (_, a, b, lines), pos = args(src, pos, 4)
                marks = "".join(f'<i aria-hidden="true" class="{kind} {color}" style="--at:{float(where)*100:.3f}%"></i>'
                                for kind,color,where in re.findall(r"\\gsq(diag|vline)\{(\w+)\}\{([0-9.]+)\}", lines))
                out.append(self.table([a,b], marks))
            elif name in ("gsqstop", " ", ",", ";", "!", "quad", "qquad", "enspace", "thinspace"):
                if name == "gsqstop":
                    _, pos = group(src, pos)
                    out.append(".")
                else:
                    out.append(" ")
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
            elif name in ("gsqurlb", "href", "url"):
                values, pos = args(src, pos, 1 if name == "url" else 2)
                url = values[0]
                text = self.render(values[1]) if len(values) == 2 else escape(url)
                out.append(f'<a href="{escape(url)}">{text}</a>' if urlsplit(url).scheme in ("http","https","mailto") else text)
            elif name in ("gsqrefnumcircle", "gsqcircled"):
                value, pos = group(src, pos)
                out.append(f'<span class="circled">{self.render(value)}</span>')
            elif name in ("textbf", "emph", "textit", "underline", "text", "textrm", "gsqmethodinline", "gsqtablelabel",
                          "gsqblue", "gsqbblue", "gsqred", "gsqorange", "gsqgrayA", "gsqgrayB", "gsqgrayC", "gsqgrayD", "gsqgreen"):
                value, pos = group(src, pos)
                tag = ("strong" if name in ("textbf","gsqmethodinline","gsqtablelabel") else
                       "em" if name in ("emph","textit") else "u" if name == "underline" else "span")
                out.append(f'<{tag} class="{name}">{self.render(value)}</{tag}>')
            elif name in ("hspace", "vspace", "vphantom", "phantom", "label", "setlength", "rule", "gsqneedspace"):
                _, pos = args(src, pos, 2 if name in ("setlength","rule") else 1)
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
            elif name not in ("gsqclearwrap","gsqsolutionmark","gsqsongfont","gsqunicodefont","gsqtitle","noindent","centering",
                              "smallskip","medskip","bigskip","raggedright","relax","small","normalsize","bfseries",
                              "itshape","hfill","ignorespaces","protect","endgraf","WFclear","begingroup","endgroup"):
                self.unknown[name] += 1
        return "".join(out)

    @staticmethod
    def sub(label, value):
        return f'<div class="sub"><span>{label}</span><div>{value}</div></div>'

    def section(self, source, slug):
        start = re.search(r"\\gsqsection\b", source).end()
        _, start = args(source, start, 3)
        source = source[start:]
        questions = list(QUESTION.finditer(source))
        chunks = []
        numbers = Counter()
        cursor = 0
        for index, marker in enumerate(questions):
            chunks.append(self.render(source[cursor:marker.start()]))
            values, start = args(source, marker.end(), 2 if marker[1] == "question" else 1)
            label = values[0]
            stop = questions[index+1].start() if index+1 < len(questions) else len(source)
            boundary = re.search(r"\\gsqpart\b", source[start:stop])
            cursor = start+boundary.start() if boundary else stop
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
            key = "q-" + label if label.isdecimal() else f"exam-{index+1}"
            if numbers[label] > 1:
                key += f"-{numbers[label]}"
            number = escape(label.zfill(2)) if label.isdecimal() else self.render(label)
            statement = self.render(values[1]) if len(values) > 1 else ""
            chunks.append(f'<article class="exercise" id="{key}"><header class="question">'
                          f'<a class="question-number" href="#{key}" aria-label="链接到本题">{number}</a>'
                          f'<div>{statement}</div></header>{self.render(content[:division])}'
                          f'<details class="solution"><summary>解析</summary><div class="solution-body">'
                          f'{self.render(content[division:])}</div></details></article>')
        chunks.append(self.render(source[cursor:]))
        return "".join(chunks), len(questions)

    def export_images(self, pdf):
        destination = SITE / "figures"
        destination.mkdir(parents=True, exist_ok=True)
        for file, (original, trim) in self.used.items():
            source = self.figures.get(original)
            if not source:
                candidates = [ROOT/"tex/figures/legacy"/original, ROOT/"tex/frontmatter/assets"/original]
                source = next((p for p in candidates if p.is_file()), None)
            if not source:
                raise FileNotFoundError(original)
            with pymupdf.open(ROOT/source) as image:
                page = image[0]
                clip = page.rect
                dimensions = re.findall(r"([-+]?\d*\.?\d+)\s*(?:bp|pt)?", trim)
                if len(dimensions) == 4:
                    left,bottom,right,top = map(float, dimensions)
                    candidate = pymupdf.Rect(clip.x0+left,clip.y0+top,clip.x1-right,clip.y1-bottom)
                    if not candidate.is_empty:
                        clip = candidate
                scale = min(3, 1000/clip.width)
                page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False).save(destination/file)
        with pymupdf.open(pdf) as document:
            document[0].get_pixmap(matrix=pymupdf.Matrix(.66,.66), alpha=False).save(SITE/"cover.png")


def build(pdf):
    main = read(ROOT/"main.tex")
    parts = re.split(r"\\chapter\{([^}]+)\}", main)
    chapters = []
    for n, (title, text) in enumerate(zip(parts[1::2],parts[2::2]),1):
        files = re.findall(r"\\input\{(tex/chapters/[^}]+)\}", text)
        chapters.append((title, [(ROOT/file, f"总习题 {n}" if Path(file).stem.startswith("zong")
                                   else "习题 "+Path(file).stem.removeprefix("xiti")) for file in files]))
    paths = [file for _,sections in chapters for file,_ in sections]
    if not paths:
        raise ValueError("No chapter sources found")
    reader = Reader(paths)
    version = re.search(r"\\BookVersion\{([^}]+)\}", main)[1]
    release = f"https://github.com/pmcpm/calculus-exercise-solutions/releases/tag/{version}"
    template = read(ROOT/"scripts/page.html")

    def page(name, title, body, current="", current_chapter=0):
        nav = []
        for i, (chapter, sections) in enumerate(chapters,1):
            opened = " open" if i == current_chapter else ""
            links = []
            for file, label in sections:
                active = ' aria-current="page"' if current == file.stem else ""
                links.append(f'<a href="{file.stem}.html"{active}>{label}</a>')
            nav.append(f'<details class="nav-chapter"{opened}><summary><b>{i:02}</b>{escape(chapter)}</summary>'
                       f'<div>{"".join(links)}</div></details>')
        values = {"TITLE":escape(title),"BODY":body,"NAV":"".join(nav),"VERSION":version,"RELEASE":release}
        write(SITE/name, re.sub(r"@@([A-Z]+)@@", lambda match: values[match[1]], template))

    total = 0
    cards = []
    for i, (chapter, sections) in enumerate(chapters,1):
        cards.append(f'<a class="chapter-card" href="{sections[0][0].stem}.html"><b>{i:02}</b>'
                     f'<span>{escape(chapter)}<small>{len(sections)} 节</small></span><i aria-hidden="true">→</i></a>')
        for file,label in sections:
            source = re.sub(r"(?<!\\)%[^\n]*", "", read(file))
            try:
                body,count = reader.section(source,file.stem)
            except Exception as error:
                raise ValueError(f"Failed to convert {file.name}: {error}") from error
            total += count
            idx = paths.index(file)
            previous = f'<a href="{paths[idx-1].stem}.html">← 上一节</a>' if idx else ""
            following = f'<a href="{paths[idx+1].stem}.html">下一节 →</a>' if idx+1<len(paths) else ""
            heading = (f'<div class="section-heading"><p>第 {i} 章 · {escape(chapter)}</p><h1>{label}</h1>'
                       f'<div class="section-tools"><span>{count} 道题</span>'
                       '<button id="toggle-solutions" type="button">展开全部解析</button></div></div>')
            page(file.stem+".html",label,heading+body+f'<nav class="adjacent">{previous}{following}</nav>',file.stem,i)

    summary=f"{len(chapters)} 章 · {len(paths)} 节 · {total} 道题"
    page("index.html","在线习题解析",read(ROOT/"scripts/home.html").replace("@@SUMMARY@@",summary).replace("@@CARDS@@","".join(cards)))
    page("pdf.html","在线 PDF",read(ROOT/"scripts/pdf.html").replace("@@DOWNLOAD@@",release.replace("/tag/", "/download/") + "/calculus-exercises-a4.pdf"))
    reader.export_images(pdf)
    dest=SITE/"calculus-exercises-a4.pdf"
    if dest.resolve()!=pdf.resolve():
        shutil.copy2(pdf,dest)
    write(SITE/".nojekyll","")
    print(f"{summary} · {reader.formulas} formulas · {len(reader.supplements)} conclusions · {len(reader.used)} figures")
    if reader.unknown:
        print("Other TeX commands:",dict(reader.unknown))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf",type=Path)
    build(parser.parse_args().pdf)
