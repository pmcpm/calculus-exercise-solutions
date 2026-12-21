"""Conservative typography-level normalization for math retrieval; never prove equivalence."""
from __future__ import annotations
import re
import unicodedata
from functools import lru_cache

# NFKC alone would silently turn x² into x2 and ₂ into 2.
SUPER = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ", "0123456789+-=()ni"))
SUB = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ", "0123456789+-=()aehijklmnoprstuvx"))
SUP = re.compile(f"[{''.join(SUPER)}]+")
INF = re.compile(f"[{''.join(SUB)}]+")
CJK = re.compile(r"[\u3400-\u9fff\uF900-\uFAFF]+")
CHAR = {"∞":"inf","∫":"int","∬":"iint","∭":"iiint","∮":"oint","∯":"oiint",
    "∑":"sum","∏":"prod","→":"to","↦":"mapsto","⇒":"implies","⇔":"iff","↔":"leftrightarrow",
    "∈":"in","∉":"notin","⊂":"subset","⊆":"subseteq","⊃":"supset","⊇":"supseteq",
    "∪":"cup","∩":"cap","∂":"partial","∇":"nabla","≤":"le","≥":"ge","≠":"ne","≈":"approx",
    "√":"sqrt","∛":"cbrt","∝":"propto","×":"times","⋅":"mul","·":"mul","÷":"/",
    "−":"-","–":"-","—":"-","’":"'","′":"'","″":"''","‴":"'''","±":"pm","∓":"mp",
    "…":"dots","⋯":"dots","⋮":"vdots","∣":"|","∥":"norm","‖":"norm","∀":"forall",
    "∃":"exists","ℝ":"bbR","ℤ":"bbZ","ℚ":"bbQ","ℕ":"bbN","ℂ":"bbC","∅":"emptyset"}
GREEK = dict(zip("αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΦΨΩ",
    "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split()))
GREEK.update({"ϵ":"varepsilon","ϑ":"vartheta","ϕ":"varphi","ς":"varsigma","ϱ":"varrho"})
CHAR.update(GREEK)
CMD_MAP = dict(zip(
    "leq leqslant geq geqslant neq infty rightarrow longrightarrow Leftarrow Rightarrow Longrightarrow Leftrightarrow cdot cdotp lvert rvert vert Vert lVert rVert ldots cdots dotsc times divide dfrac tfrac ge le ne".split(),
    "le le ge ge ne inf to to Leftarrow implies implies iff mul mul | | | norm norm norm dots dots dots times / frac frac ge le ne".split()))
# Positive matches for supported TeX are not affected by these visual-only size/layout macros.
VISUAL = set(r"""displaystyle textstyle scriptstyle scriptscriptstyle left right middle
big Big bigg Bigg bigl bigr bigm Bigl Bigr Bigm biggl biggr biggm Biggl Biggr Biggm
limits nolimits quad qquad enspace ens space hfill thinspace medspace thickspace
allowbreak nobreak smallskip medskip bigskip """.split())
WRAP = set("mathrm mathit mathsf mathtt mathnormal operatorname mathop dm gsqred gsqblue gsqgreen gsqviolet gsqblack gsqpurple gsqcolor boldsymbol symbfit".split())
FUNCTIONS = set("sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh log ln lg exp lim sup inf max min limsup liminf grad div rot".split())
TEX = re.compile(r"\$\$([\s\S]+?)\$\$|(?<!\\)\$((?:\\.|[^$\n])+?)\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)")
IDENT = re.compile(r"[A-Za-z]+")
NUM = re.compile(r"\d+(?:\.\d+)?(?:[eE][+-]\d+)?")
MATH_TRIGGER = re.compile(r"\\[A-Za-z]+|[=≤≥≠≈+*/^_<>±∫∬∮∑∏√∂∇∞⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉−′″]|(?<=[A-Za-z0-9])-(?=[A-Za-z0-9])|\b(?:sin|cos|tan|ln|log|lim|exp)\s*[(\[]")
FLOW = re.compile(r"(?:^|\s)(?:where|which|when|then|now|prove|find|with|and|note|the|or|is|at|of|in|from)\b", re.I)

def _normal(s: str) -> str:
    s = SUP.sub(lambda m: "^{" + "".join(SUPER[c] for c in m[0]) + "}", s)
    s = INF.sub(lambda m: "_{" + "".join(SUB[c] for c in m[0]) + "}", s)
    # Keep Unicode Greek variants and blackboard-bold set IDs distinct before NFKC.
    return "".join(c if c in CHAR else unicodedata.normalize("NFKC", c) for c in s)

def _lex(s: str) -> list[str]:
    out=[]; i=0
    while i<len(s) and len(out)<1100:
        c=s[i]
        if c.isspace():i+=1;continue
        if c=="\\":
            m=IDENT.match(s,i+1)
            if m:
                k=m[0];i=m.end()
                if k not in VISUAL:out.append("\\"+k)
            elif i+1<len(s):
                k=s[i+1];i+=2
                if k not in ",;! :":out.append("\\\\" if k=="\\" else ("\\"+k if k in "{}" else k))
            else:i+=1
            continue
        if c in CHAR:
            out.append(CHAR[c]);i+=1;continue
        m=NUM.match(s,i)
        if m:out.append(m[0]);i=m.end();continue
        m=IDENT.match(s,i)
        if m:
            k=m[0]; i=m.end()
            # \mathrm{d}x and dx share a token sequence, but x2 != x^2.
            # Known functions are atomic; ordinary product juxtaposition remains separate variables.
            if k in FUNCTIONS or k.startswith("bb") and len(k)==3:out.append(k)
            else:
                ext=next((f for f in sorted(FUNCTIONS,key=lambda x:(-len(x),x)) if len(k)==len(f)+1 and k.startswith(f)),None)
                out.extend([ext,k[-1]] if ext else list(k))
            continue
        m=CJK.match(s,i)
        if m:out.append(m[0]);i=m.end();continue
        out.append(c);i+=1
    return out

def _group(xs: list[str], start: int, level: int) -> tuple[list[str],int]:
    if start>=len(xs):return [],start
    if xs[start]!="{":return [xs[start]],start+1
    j=start+1;cnt=1
    while j<len(xs):
        cnt+=(xs[j]=="{")-(xs[j]=="}")
        if cnt==0:return _walk(xs[start+1:j],level+1),j+1
        j+=1
    # Preserve malformed source rather than silently closing a different expression.
    return ["{",*_walk(xs[start+1:],level+1)],len(xs)

def _arg(xs: list[str], start: int, level: int) -> tuple[list[str],int]:
    if start<len(xs) and xs[start]!="{" and xs[start].startswith("\\"):
        return _walk(xs[start:start+1],level+1),start+1
    return _group(xs,start,level)

def _wrap(x: list[str]) -> list[str]:
    return x if len(x)==1 or (x and x[0]=="(" and x[-1]==")" and balanced(x[1:-1])) else ["(",*x,")"]

def balanced(x: list[str]) -> bool:
    n=0
    for t in x:
        n+=(t=="(")-(t==")")
        if n<0:return False
    return not n

def _walk(xs: list[str],level:int=0) -> list[str]:
    if level>24:return xs
    i=0;out=[]
    while i<len(xs):
        t=xs[i];i+=1
        if t=="{":
            a,i=_group(xs,i-1,level);out.extend(a)
        elif t in {"_","^"}:
            a,i=_arg(xs,i,level);out.extend([t,*_wrap(a)])
        elif t.startswith("\\"):
            k=t[1:];k=CMD_MAP.get(k,k)
            if k in WRAP:
                a,i=_arg(xs,i,level);out.extend(a)
            elif k=="frac":
                a,i=_arg(xs,i,level);b,i=_arg(xs,i,level)
                out.extend([*_wrap(a),"/",*_wrap(b)])
            elif k=="sqrt":
                # \sqrt[3]x and \sqrt{x} must not accidentally merge.
                if i<len(xs) and xs[i]=="[" and "]" in xs[i:]:
                    end=xs.index("]",i);out.extend(["sqrt","[",*_walk(xs[i+1:end],level+1),"]"]);i=end+1
                else:out.append("sqrt")
                a,i=_arg(xs,i,level);out.extend(["(",*a,")"] if not(a and a[0]=="(" and a[-1]==")" and balanced(a[1:-1])) else a)
            elif k in {"begin","end"}:
                a,i=_group(xs,i,level);out.append(k+":"+"".join(a))
            elif k=="mathbb":
                a,i=_group(xs,i,level);out.append("bb"+"".join(a))
            elif k in {"text","mbox"}:
                a,i=_group(xs,i,level);out.append("text:"+"".join(a))
            elif k=="gsqstop":
                if i+1<len(xs) and xs[i:i+2]==["{","}"]:i+=2
            else:out.append(k)
        elif t=="sqrt" or t=="cbrt":
            if i<len(xs) and xs[i]=="(":
                out.append(t)
            else:
                a,i=_arg(xs,i,level);out.extend([t,"(",*a,")"])
        else:out.append(t)
    return out

@lru_cache(maxsize=14000)
def normalize_formula(s: str) -> tuple[str,...]:
    """Return comparable tokens, keeping sign, coefficients, variables, scripts and bounds."""
    x=_walk(_lex(_normal(s.strip().strip("$"))))
    while x and x[-1] in {",","，","。","；",";"}:x.pop()
    return tuple(x)

def _alpha_num(c: str) -> bool:
    return any(x.isalpha() or x.isdigit() or x in "+-" for x in c)

def _pieces(raw: str) -> list[str]:
    groups=list(TEX.finditer(raw))
    out=[next(x for x in m.groups() if x is not None) for m in groups]
    # Also parse Unicode/OCR formulae outside explicitly delimited TeX, including a lone expression.
    rest=TEX.sub("\n",raw)
    for piece in re.split(r"[\u3400-\u9fff\uF900-\uFAFF！，。；：？、\n\t$]+",rest):
        for q in FLOW.split(piece):
            q=q.strip(" .:?!'\"　")
            if 3<=len(q)<=350 and (MATH_TRIGGER.search(q) or re.search(r"[⁺⁻ⁿₙ∣∥]",q)) and _alpha_num(q):
                # A year span, source ID or section tag is not a mathematical expression.
                if re.fullmatch(r"(?:\d+[-/]\d+(?:-\d+)?|\d{4}-\d{4}|(?:zong)?xiti[\w#-]+|\S+\.html#\S+)",q,re.I):continue
                if re.search(r"[A-Za-z]{12,}",q) and "\\" not in q:continue
                out.append(q)
    return out

def formulas(text: str, cap: int=80) -> tuple[tuple[str,...],...]:
    vals=[]
    for s in _pieces(text):
        t=normalize_formula(s)
        if len(t)<3 or len(t)>900 or t in vals:continue
        vals.append(t)
        if len(vals)>=cap:break
    return tuple(vals)

def formula_signal(a: tuple[tuple[str,...],...],b: tuple[tuple[str,...],...]) -> tuple[float,str,list[str]]:
    # Weak partial evidence is explicitly labeled; lexical rank cannot substitute it for an exact formula.
    exact=[];contained=[];partial=0
    for x in a:
        if any(x==y for y in b):exact.append(" ".join(x));continue
        for y in b:
            if len(x)>=5 and len(y)>=len(x)+2 and any(y[j:j+len(x)]==x for j in range(len(y)-len(x)+1)):
                contained.append(" ".join(x));break
        else:
            if len(x)>=5:
                xa={x[i:i+4] for i in range(len(x)-3)}
                for y in b:
                    ya={y[i:i+4] for i in range(len(y)-3)}
                    if xa and ya:partial=max(partial,len(xa&ya)/len(xa|ya))
    if exact:return 34+min(15,len(exact)*7)+.15*max(map(len,a)), "exact", exact
    if contained:return 12+min(8,len(contained)*4), "contained", contained
    return (4*partial,"related",[]) if partial>=.2 else (0.0,"none",[])

# Formatting-independent rare phrases help lexical recall and maintain equation identities.
CJK_STOP = {"一下","请问","这里","这个","这道","什么","什么样","可以","是否","有人","还是","应当","怎么",
    "如何","应该","其中","可能","能够","然后","因此","如果","就是","一个","哪些","为啥","求解","求出",
    "关于","因为","例子","还是","第几","解释","一下子","题的","详解"}
WORD = re.compile(r"[a-zA-Z][a-zA-Z0-9]{1,30}|\d{1,8}(?:\.\d+)?")
TEX_CMD = re.compile(r"\\[A-Za-z]+\*?")
@lru_cache(maxsize=28000)
def tokens(text: str) -> tuple[str,...]:
    s=unicodedata.normalize("NFKC",str(text or "")).lower()
    s=TEX.sub(" ",s)
    s=TEX_CMD.sub(" ",s)
    out=[]
    for m in CJK.finditer(s):
        t=m[0]
        for k in [2,3]:
            out.extend(t[i:i+k] for i in range(len(t)-k+1) if t[i:i+k] not in CJK_STOP)
    out.extend(m[0] for m in WORD.finditer(s) if not m[0].isdigit() or len(m[0])>=2)
    return tuple(out)

