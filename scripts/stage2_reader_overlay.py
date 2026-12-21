"""Keep book question anchors stable for the Pages reader and local V2 overlay."""
from __future__ import annotations

from html import escape
import json
from pathlib import Path
import re
from urllib.parse import quote

BLOCK = re.compile(r"<!-- local-study:begin -->.*?<!-- local-study:end -->", re.S)
SPLIT = re.compile(r'<span id="(?:q|exam)-[^"]+" data-study-anchor="" data-study-inline="">(\(\d+\))</span>')
ANCHOR = re.compile(r' id="(?:q|exam)-[^"]+" data-study-anchor=""')
ART = re.compile(r'<article class="exercise" id="([^"]+)">.*?</article>', re.S)
CHILDK = re.compile(r"-(s\d+)$")
FRONT = ("index", "preface-v1", "preface-v2", "conclusions")

def strip_local_study(src):
    return ANCHOR.sub("", SPLIT.sub(r"\1 ", BLOCK.sub("", src)))

def mark(s):
    return "<!-- local-study:begin -->" + s + "<!-- local-study:end -->"

def annotate(slug, src, Q, N, *, original):
    """Annotate the existing HTML, never regenerate or replace an exercise's contents."""
    src = strip_local_study(src)
    keyset = {k for k, q in Q.items() if q.get("section") == slug and not q.get("parent_id")}

    # The stable IDs remain available for selections and links. No controls are inserted into question stems.

    found = set()
    def article(m):
        qid = slug + "#" + m[1]
        if qid not in keyset:
            raise ValueError(("阅读版题号与图谱不一致，请先重建题库", qid))
        found.add(qid)
        together = m[0]
        lef, tail = together.split('<details class="solution">', 1)
        for sub in Q[qid].get("children", []):
            suffix = sub.split("#", 1)[1]
            num = str(int(CHILDK.search(suffix)[1][1:])) if CHILDK.search(suffix) else ""
            tag = f' id="{suffix}" data-study-anchor=""'
            # These two stand-alone prompts are the user's designated first/only subsection.
            if suffix == "exam-12-s0" and slug == "xiti4-8" or suffix == "q-7-s3" and slug == "xiti1-3":
                token = '<div class="question-text">'
                if token not in lef: raise ValueError(sub)
                lef = lef.replace(token, token[:-1] + tag + ">", 1)
            else:
                pat = rf'(<span class="sub-label">(?:<span class="math">.*?</span>)?\({num}\)</span>)(<div class="sub-content">)?'
                def label(a):
                    target = a[1].replace("<span ", "<span" + tag + " ", 1)
                    return target + (a[2] or "")
                lef, count = re.subn(pat, label, lef, count=1)
                if not count:
                    token = "</span>(" + num + ") "
                    if sub not in ("xiti4-5#q-2-s4", "xiti10-7#q-3-s4") or token not in lef:
                        raise ValueError(("小问锚点没有找到", sub))
                    # Some source layouts use inline fragments instead of a separate sub-label.
                    lef = lef.replace(token, f'</span><span{tag} data-study-inline="">({num})</span>', 1)
            if lef.count(tag) != 1: raise ValueError(("小问锚点重复", sub))
        return lef + '<details class="solution">' + tail

    if keyset:
        src = ART.sub(article, src)
        if found != keyset:
            raise ValueError(("阅读版缺少原题", slug, sorted(keyset - found)))
    if original:
        src = src.replace("</head>", mark('<link rel="stylesheet" href="study-dock.css">') + "</head>", 1)
        src = src.replace("</body>", mark('<script src="study-math.js" data-math-mode="reader" data-math-src="vendor/mathjax/es5/tex-chtml.js"></script><script src="study-dock.js" data-study-base="../kg/local/stage2/" data-study-theme="reader"></script>') + "</body>", 1)
    return src

def install(root: Path, site: Path):
    stage = root / "kg/local/stage2"
    def load(name):
        return json.loads((stage / name).read_text(encoding="utf-8-sig"))
    Q, N = load("questions.json"), load("graph.json")["N"]
    sections = {q["section"] for q in Q.values() if q.get("section")}
    # Validate all pages first, then write; a stale question index must never half-install.
    outputs = {}
    for slug in sorted(sections | set(FRONT)):
        p = site / (slug + ".html")
        outputs[p] = annotate(slug, p.read_text(encoding="utf-8-sig"), Q, N, original=True)
    for name, source in {"study-dock.js": "stage2_dock.js", "study-dock.css": "stage2_reader.css", "study-math.js": "stage2_math.js"}.items():
        outputs[site / name] = (root / "scripts" / source).read_text(encoding="utf-8-sig")
    for p,s in outputs.items():
        if not p.is_file() or p.read_text(encoding="utf-8-sig") != s:
            p.write_text(s, encoding="utf-8", newline="\n")
    return len(outputs) - 3
