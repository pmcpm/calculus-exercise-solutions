"""Reproducible stem-only exact-alias baseline; curated question roles are a comparison, not independent gold."""
from pathlib import Path
from collections import Counter
import json, re, sys, unicodedata
D=Path(__file__).resolve().parents[1]/'kg/local/stage2'
def norm(s):return ''.join(unicodedata.normalize('NFKC',s or '').lower().split())
def measure():
    g=json.loads((D/'graph.json').read_text(encoding='utf8'));N=g['N'];q=json.loads((D/'questions.json').read_text(encoding='utf8'))
    aliases={k:sorted({norm(s) for s in [n['n']]+list(n['a']) if len(re.findall(r'[\u3400-\u9fff]',s))>=2},key=lambda s:(-len(s),s)) for k,n in N.items() if k[0] in ('C','M')}
    groups={'textbook_distinct':[r for r in q.values() if r['source_type']=='textbook_exercise' and not r.get('children')],'exam_occurrences':[r for r in q.values() if r['source_type']=='past_exam']}
    result={}
    for source,rows in groups.items():
        c=Counter()
        for r in rows:
            stem=norm(r['stem']);hit=[]
            for k,ns in aliases.items():
                s=next((a for a in ns if a in stem),None)
                if s:hit.append((-len(s),k))
            predicted=set(k for _,k in sorted(hit)[:2]);reference=set(r['main']);c.update(questions=1,reference_labels=len(reference),predicted_labels=len(predicted),matching_labels=len(reference&predicted),questions_with_a_prediction=bool(predicted),questions_with_a_matching_label=bool(predicted&reference))
        c['no_literal_match']=c['questions']-c['questions_with_a_prediction']
        result[source]=dict(c,precision_vs_reference=round(c['matching_labels']/max(1,c['predicted_labels']),4),recall_vs_reference=round(c['matching_labels']/max(1,c['reference_labels']),4))
    return dict(graph_version=g['graph_version'],mode='stem_only_exact_alias_top2',notes='仅题面；词表名/别名含至少2个汉字，规范化后逐字匹配；取命中词最长的2个词条，同长按ID。参考是本轮主考点，不是独立金标。',results=result)
if __name__=='__main__':
    data=json.dumps(measure(),ensure_ascii=False,indent=2)+'\n';p=D/'rule_baseline.json'
    if '--save' in sys.argv:p.write_text(data,encoding='utf8',newline='\n')
    if '--check' in sys.argv:assert p.read_text(encoding='utf8')==data
    print(data,end='')

