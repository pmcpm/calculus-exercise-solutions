"""Small, corpus-independent coverage constraints for ranked educational evidence."""
from __future__ import annotations
import re
from ..stage3_math import TEX

_EXAMPLE=re.compile(
    r"哪(?:一|几)?(?:道|个)?(?:教材|课后|书内|书中|本书)?(?:例|原)?题|"
    r"(?:给|找|举|列|选|用|看)[^。；！？]{0,13}(?:例题|实例|算例|例子|反例|一道|几道|教材题|书内题|课后题)|"
    r"(?:哪里|哪一节)(?:学|练)(?:到|这个|这种)?|教材[^。；！？]{0,8}怎么用"
)
_SPLIT=re.compile(r"[。；；!?！？\n]|，|(?:与此同时|同时|以及|另一方面|另外)")
_ROUTE=re.compile(r"^\s*(?:从|由)\s*([^。，；!?！？]{4,28}?)\s*(?:推广到|过渡到|迁移到|到)\s*([^。，；!?！？]{4,28})")
_CJK=re.compile(r"[\u3400-\u9fff]")
_STOP=re.compile(r"^(?:该|这|那|它|请|用原书|给一道|给个|哪道|哪一|给我|能不能|应该额外检查|为什么|怎么|怎么做|如何|哪些)")

def asks_example(text):
    return bool(_EXAMPLE.search(text))

def distinct_focuses(text):
    """Use only explicit lexical boundaries outside math; raw full query remains first."""
    covered=[m.span() for m in TEX.finditer(text)]
    valid=lambda i:not any(a<i<b for a,b in covered)
    pieces=[]
    if m:=_ROUTE.match(text):
        if valid(m.start(2)):pieces.extend((m[1],m[2]))
    p=0
    for m in _SPLIT.finditer(text):
        if not valid(m.start()):continue
        pieces.append(text[p:m.start()]);p=m.end()
    pieces.append(text[p:])
    out=[]
    for part in pieces:
        part=part.strip()
        if not part or len(part)>260 or _STOP.search(part):continue
        if len(_CJK.findall(part))<6 and not TEX.search(part):continue
        if any(part==x or part in x or x in part for x in out):continue
        out.append(part)
    return out[:3] if len(out)>=2 else []
