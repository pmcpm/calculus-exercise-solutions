"""Source-specific audit supplements archive roles without modifying the frozen corpus.

Only positive, reproducible steps are counted here. These are lower bounds.
A matching excerpt must belong to the original proof, before any appendix/next item.
"""
from functools import lru_cache
from pathlib import Path
import json
import re


@lru_cache(maxsize=1)
def _checks():
    return json.loads(Path(__file__).with_name("method_checks.json").read_text(encoding="utf-8"))


def original(text):
    return re.split(r"□|■|∎|【方法框】",text or "",maxsplit=1)[0].strip()


def checked_methods(corpus,topic,questions):
    result=[]
    for key,record in _checks().get(topic,{}).items():
        if key not in questions or not record["used"]:continue
        proof=original(corpus.get_item(key).get("solution"))
        if not record["excerpt"] or record["excerpt"] not in proof:continue
        result.append({**corpus._exam_fact(key),"role":"reviewed_methods",
                       "basis":"checked_step","excerpt":record["excerpt"],"step":record["step"]})
    return result
