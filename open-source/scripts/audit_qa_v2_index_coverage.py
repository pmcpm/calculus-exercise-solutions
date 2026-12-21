"""Read-only acceptance of authoritative TeX blocks in the real unified SQLite retriever.
python -B scripts/audit_qa_v2_index_coverage.py [--write-report]
"""
from pathlib import Path
import argparse,collections,json,sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from server.qa_agent.retrieval import Corpus
from qa_v2_tex_corpus import OUT, atomic_file
def run():
    p=OUT
    manifest=json.loads((p/'textbook_owner_blocks.json').read_text('utf-8'))
    original=[]
    for name in ('textbook_blocks.jsonl','textbook_supplement_blocks.jsonl'):
        original.extend(json.loads(s) for s in (p/name).read_text('utf-8').splitlines() if s)
    c=Corpus(ROOT,dense=False,provider=None)
    if c.persistence!='sqlite':raise ValueError('No unified SQLite snapshot. The in-memory fallback does not verify persisted evidence.')
    source_ids={x['owner_id'] for x in original};indexed=collections.defaultdict(list)
    stale=[];errors=[]
    for v in c.docs.values():
        if v['owner_id'] in source_ids:
            if not v.get('overlay'):
                stale.append(v['id'])
                continue
            indexed[v['id'].split('~',1)[0]].append(v)
    for row in original:
        pieces=sorted(indexed[row['id']],key=lambda x:x['span'].get('sub_offset_start',0))
        if ''.join(x['text'] for x in pieces)!=row['text']:errors.append('incomplete source block '+row['id'])
        if any((x['owner_id'],x['source_id'],x['kind'])!=(row['owner_id'],row['source_id'],row['kind']) for x in pieces):
            errors.append('wrong source, owner, role '+row['id'])
    valid=aid=empty=0
    for id,owner in manifest.items():
        item=c.get_item(id,True)
        expected=bool(owner['solution_block_ids'])
        if item.get('status')!='ok' or bool(item.get('solution','').strip())!=expected or item.get('has_worked_solution')!=expected:
            errors.append('wrong exact solution '+id)
        elif expected:valid+=1
        else:empty+=1
        if owner['solution_status']=='shared_parent' and item.get('solution_ref')!=owner['solution_ref']:
            errors.append('unresolved shared source '+id)
        safe=c.get_item(id,False)
        if (safe.get('solution') or safe.get('alternatives') or safe.get('answers') or safe.get('supporting_chunks') or
            any(x['kind'] in ('solution','alternative','method','answer','editor_note','notice') for x in safe.get('chunks',()))):
            errors.append('no-spoiler mode exposes solution '+id)
        else:aid+=1
    report={'passed':not (stale or errors),'sqlite_verified':True,'row_source_blocks':len(original),'persisted_source_ids':sum(1 for key,val in indexed.items() if val),
            'exact_exercises_opened':len(manifest),'worked_solutions_present':valid,'true_original_absence':empty,'hint_no_solution_leak':aid,
            'legacy_rows_on_covered_sources':len(stale),'legacy_residual':stale,'errors':errors}
    return report
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--write-report',action='store_true');a=ap.parse_args()
    res=run()
    if a.write_report:atomic_file(OUT/'textbook_sqlite_audit.json',json.dumps(res,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in res.items() if k not in ('legacy_residual','errors')},ensure_ascii=False));print('errors',res['errors'][:10],'stale',res['legacy_residual'][:6]);raise SystemExit(not res['passed'])

