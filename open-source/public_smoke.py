from pathlib import Path
import os
os.environ["QA_DISABLE_RETRIEVAL_MODELS"]="1"
os.environ["QA_SAVE_LOGS"]="0"
from server.qa_agent.retrieval import Corpus
from server.qa_agent.engine import AnswerEngine
from server.qa_agent.schema import QAAsk

root=Path(__file__).resolve().parent
lib=Corpus(root,provider=None,dense=False)
assert len(lib.q)==2101
assert not lib._papers
assert all(q.get("source_type")=="textbook_exercise" for q in lib.q.values())
assert not any(d.get("source_type")=="past_exam" for d in lib.docs.values())
engine=AnswerEngine(lib,None,use_retrieval_models=False)
for question in ("习题3-3第1题","泰勒公式的常见应用"):
    evidence=engine.prepare_evidence(QAAsk(question=question),use_models=False)
    assert evidence
    print("evidence prepared:",question)
print("questions:",len(lib.q),"nodes:",len(lib.n),"chunks:",len(lib.docs),"past exam questions:",len(lib._papers))
print("PUBLIC_SMOKE_PASS")
