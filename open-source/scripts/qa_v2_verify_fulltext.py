"""Read-only validation for the completed QA-v2 full-text vector snapshot."""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from server.qa_agent.fulltext_index import (
    EMBED_MODEL,DESCRIPTOR_VERSION,DIMENSION,db_path,connect,read_snapshot,complete_status,
    full_text,digest,OVERLAY_KINDS)

def check(root):
    path=db_path(root)
    with closing(connect(path,read_only=True)) as db:
        db.execute("BEGIN")
        docs,src,owners,refs,meta=read_snapshot(db)
        status=complete_status(db)
        active={d["content_hash"] for d in docs.values()}
        missing=active.copy()
        finite=0
        max_norm_error=0.0
        malformed=[]
        for key,dims,data in db.execute("SELECT hash,dims,values32 FROM qa_vectors WHERE model=? AND version=?",(EMBED_MODEL,DESCRIPTOR_VERSION)):
            if key not in active:continue
            if dims!=DIMENSION or len(data)!=4*DIMENSION:malformed.append(key);continue
            v=np.frombuffer(data,dtype="<f4")
            if not np.isfinite(v).all():
                malformed.append(key);continue
            finite+=1
            err=abs(float(np.linalg.norm(v))-1.0)
            max_norm_error=max(max_norm_error,err)
            if err>2e-5:malformed.append(key);continue
            missing.discard(key)
        good_content=sum(d["semantic_text"]==full_text(d) and d["content_hash"]==digest(d["semantic_text"])
                         and d["source_id"] in src for d in docs.values())
        older_owners=sum(d["owner_id"] in owners and d["kind"] in OVERLAY_KINDS and not d.get("overlay")
                         for d in docs.values())
        ok=db.execute("PRAGMA quick_check").fetchone()==("ok",)
        db.rollback()
    sums=[]
    wave={"max_batch":0,"rows":0,"keys":set(),"failures":0,"observed_latency_ms":[]}
    logfile=path.parent/"embedding_batches.jsonl"
    def finish(w):
        if not w["max_batch"]:return
        lat=sorted(w["observed_latency_ms"])
        keys=w["keys"]
        sums.append({"batches_successful":len(lat),"batches_failed":w["failures"],
             "rows_stored":w["rows"],"active_keys_reused":len(keys&active),
             "nonactive_committed_rows":len(keys-active),"median_batch_ms":lat[len(lat)//2] if lat else None})
    if logfile.exists():
      with logfile.open(encoding="utf-8") as fp:
        for l in fp:
            try:r=json.loads(l)
            except (ValueError,TypeError):continue
            if r.get("version")!=DESCRIPTOR_VERSION:continue
            b=r["batch"]
            if b<=2 and wave["max_batch"]>8:
                finish(wave);wave={"max_batch":0,"rows":0,"keys":set(),"failures":0,"observed_latency_ms":[]}
            wave["max_batch"]=max(wave["max_batch"],b)
            if r.get("ok"):
                wave["rows"]+=r["stored"];wave["keys"].update(r["hashes_sha256"]);wave["observed_latency_ms"].append(r["elapsed_ms"])
            else:wave["failures"]+=1
      finish(wave)
    verified=(ok and good_content==len(docs) and not older_owners and not missing and not malformed and status["complete"])
    return {"verified":verified,"sqlite_quick_check":ok,"active_rows_finite":finite,
            "active_document_hashes_verified":good_content,"active_bad_vectors":len(malformed),
            "active_hashes_missing":len(missing),"max_active_norm_error":max_norm_error,
            "legacy_overlay_duplicates":older_owners,"status":status,
            "db_size_bytes":path.stat().st_size,"embedding_run_summaries":sums}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=ROOT)
    a=p.parse_args()
    r=check(a.root)
    print(json.dumps(r,ensure_ascii=False,indent=2))
    raise SystemExit(0 if r["verified"] else 1)
