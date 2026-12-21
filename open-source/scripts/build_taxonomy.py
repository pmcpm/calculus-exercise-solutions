"""Rebuild review candidates, never write to the textbook, site or user decisions."""
from collections import Counter,defaultdict
from pathlib import Path
import sys, json, hashlib, re, yaml

ROOT=Path(__file__).resolve().parents[1]
K=ROOT/'kg'
A=K/'curation'
L=K/'local'/'taxonomy'
L.mkdir(exist_ok=True,parents=True)
def read(f): return f.read_text(encoding='utf-8-sig')
def dump(f,text):
    if '--check' in sys.argv:
        assert f.is_file() and read(f)==text, f
    else:
        f.write_text(text,encoding='utf-8',newline='\n')
def js(z): return json.dumps(z,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
def out(f,obj):
    y=yaml.safe_dump(obj,allow_unicode=True,sort_keys=False,width=180)
    assert yaml.safe_load(y)==obj
    dump(f,y)
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def csv(s):return [x.strip() for x in s.split(',') if x.strip()]
def short_id(s):
    if s.isdecimal():return 'supp-'+s
    sec,num=s.split('/')
    return ('zongxiti'+sec[1:] if sec.startswith('z') else 'xiti'+sec)+('#exam-'+num[1:] if num.startswith('e') else '#q-'+num)
def line(s):return s.replace('；','。').rstrip('。')+'。'
def rows(f):
    for row in read(A/f).splitlines():
        if row.strip() and not row.startswith('#'):yield [v.strip() for v in row.split('|')]

cor=json.loads(read(K/'corpus_parsed.json'))
secs={s['slug']:s for s in cor['sections']}
chap={s['chapter_index']:s['title'] for s in cor['chapters']}
src={s['id']:s for s in cor['exercises']+cor['conclusions']}
byref={}
texts={}
for slug,s in secs.items():
    assert s['sha256']==sha(ROOT/s['rel_path']),slug
    html=ROOT/'docs'/f'{slug}.html'
    if html.is_file():texts[slug]=set(re.findall(r'\bid="([^"]+)"',read(html)))
for key,q in src.items():
    slug=q['slug']
    if slug in texts:assert q['href'].split('#')[-1] in texts[slug],key
    title=('补充结论 '+q['number']+' · '+q['plain_title'] if key.startswith('supp-') else
           q['section_label'].replace(' ','')+' 第 '+str(q['label'])+' 题')
    byref[key]=dict(title=title,href=q['href'],chapter=q['chapter_index'],section=slug)
notes=[]
for ref,q in list(secs.items())+list(src.items()):
    for field,label in [('editor_notes','编者注'),('notices','注意')]:
        for i,t in enumerate(q.get(('intro_' if ref in secs else '')+field,[]),1):
            notes.append(dict(id=f"{ref}/{field}/{i}",source=ref,kind=label,text=t))
assert Counter(n['kind'] for n in notes)=={'编者注':347,'注意':156}
terms={};maps={};sup=defaultdict(list)
for f in ['terms_123.txt','terms_456.txt','terms_710.txt','terms_review.txt']:
    for row in rows(f):
        k=row[0]
        if k.startswith('@'):
            g,tid,targets,why=row
            assert (g[1:],tid) not in maps
            maps[g[1:],tid]=(csv(targets),line(why))
            continue
        assert len(row) in (6,7) and k not in terms and re.fullmatch('[MCP][0-9]{4}',k),row
        _,name,aliases,desc,refs,nums,*warn=row
        ch=int(k[1:3])
        for n in csv(nums):sup['supp-'+n].append(k)
        refs=list(dict.fromkeys(csv(refs)+['supp-'+n for n in csv(nums)]))
        assert refs and all(src[r]['chapter_index']==ch for r in refs),row
        keys=list(dict.fromkeys(src[r]['slug'] for r in refs))
        term=dict(id=k,type=dict(C='Concept',M='Method',P='Pitfall')[k[0]],chapter=ch,name=name,
                  aliases=[a.strip() for a in aliases.split('、') if a.strip()],scope=line(desc),
                  sections=keys,evidence=refs)
        if k[0]=='P':
            term['warns_about']=csv(warn[0])
            assert term['warns_about']
        terms[k]=term
assert len({x['name'] for x in terms.values()})==len(terms)
assert set(secs)=={s for x in terms.values() for s in x['sections']}
for t in terms.values():
    for r in t.get('warns_about',[]):assert terms[r]['type'] in ['Concept','Method']
assert set(sup)=={x['id'] for x in cor['conclusions']}
conclusions=[dict(id=q['id'],type='Conclusion',chapter=q['chapter_index'],name=q['plain_title'],href=q['href'],
                  terms=sup[q['id']]) for q in cor['conclusions']]
# Cross-chapter examples remain attached to their original sources.
for ref,ids in {'supp-7':'C0312 C0315','supp-21':'C0134 M0125','supp-18':'C0135',
        'supp-4':'C0310','supp-45':'M0507 M0509','supp-65':'M0716',
        'supp-61':'M0730','supp-63':'M0716 M0717','supp-86':'C0926',
        'xiti1-6#q-9':'M0318','xiti3-3#q-15':'C0137','zongxiti6#q-12':'C0116 M0122',
        'xiti4-6#q-15':'C0404'}.items():
    for tid in ids.split():
        if ref not in terms[tid]['evidence']:
            terms[tid].setdefault('related_examples',[]).append(ref)
            if ref.startswith('supp-'):
                next(c for c in conclusions if c['id']==ref).setdefault('related_terms',[]).append(tid)
numbered={int(k[1:]):k for k in terms if k[0]!='P'}
for entry in rows('examples_review.txt'):
    q,*ids=entry[0].split()
    ref=short_id(q)
    assert ref in src and ids
    for n in ids:
        t=terms[numbered[int(n)]]
        if ref not in t['evidence']+t.get('related_examples',[]):
            t.setdefault('related_examples',[]).append(ref)
themes=[];edges=[]
for row in rows('themes.txt'):
    if row[0].startswith('H'):
        h,title,ask=row
        themes.append(dict(id=h,type='Theme',name=title,question=ask))
        continue
    rid,a,b,proof,rel,why,guard,u,v=row
    assert re.fullmatch(r"R[0-9]{3}", rid) and all(e["id"] != rid for e in edges)
    a,b=short_id(a),short_id(b)
    assert src[a]['chapter_index']==terms[u]['chapter']<terms[v]['chapter']==src[b]['chapter_index'],row
    if proof=='引':
        assert a in src[b]['supp_refs'] or (a=='xiti4-6#q-8' and '习题 4-6 第 8(1)' in src[b]['body_tex'])
    tags={'引':'直接引用','注':'作者提示','推':'解法推断'}
    quote=''
    if proof=='注':
        candidates=src[a]['editor_notes']+src[a]['notices']
        if a=='supp-10':quote=src[a]['notices'][0]
        else:quote=next(x for x in candidates if re.search('下册|后面|后续|乘子法|Taylor|后文|以后|第九章',x))
    if b=='supp-75':quote='补充结论 75 的例 1 重新计算习题 4-6 第 8(1) 题。'
    edge=dict(id=rid,theme=h,source=u,target=v,
              relation={'前置':'前置依赖','复用':'前章铺垫 → 后章复用','类比':'跨章类比与延伸'}[rel],
              basis=tags[proof],source_ref=a,target_ref=b,explanation=why,condition=guard)
    if quote:edge['source_note']=quote
    edges.append(edge)
assert len({(e['source_ref'],e['target_ref']) for e in edges})==len(edges)
assert len({x['id'] for x in themes})==len(themes)
assert {t['id'] for t in themes}=={e['theme'] for e in edges}
from review_graph import extend, exam_index, decisions, uniq
intra=extend(terms,edges,byref,cor,short_id)
assert {e['theme'] for e in edges+intra}=={e['id'] for e in themes}
groups=dict(ai_midterm='AI 期中',ai_final='AI 期末',aii_midterm='AII 期中',aii_final='AII 期末')
exam=[];files={};orig=set()
for g,title in groups.items():
    path=K/'work'/f'exam_analysis_{g}.yaml'
    files[path.name]=sha(path)
    report=yaml.safe_load(read(path))
    questions={q['id']:q for ex in json.loads(read(K/'exams'/f'{g}_study.json')) for q in ex['questions']}
    orig.update(questions)
    for topic in report['high_frequency_topics']:
        tid=topic['topic_id']
        targets,why=maps.pop((g,tid))
        assert any(not t.startswith('P') for t in targets) and all(t in terms for t in targets) and len(set(targets))==len(targets)
        assert set(topic['exam_q_ids'])<=questions.keys()
        assert len(set(topic['exam_q_ids']))==topic['appearances']
        exam.append(dict(id=g+':'+tid,collection=g,topic_id=tid,name=topic['topic'].replace('差商极限','按定义求极限'),chapter=topic['chapter'],
                   targets=[x for x in targets if not x.startswith('P')],warnings=[x for x in targets if x.startswith('P')],
                   rationale=why,original_count=topic['appearances'],regular_count=topic['regular_appearances'],
                   exam_q_ids=topic['exam_q_ids'],pages={i:questions[i]['source_page'] for i in topic['exam_q_ids']}))
assert not maps and len(exam)==129 and len(orig)==844
byq,index,repeats=exam_index(orig,exam,terms)
marks=decisions(terms,edges+intra,exam,byq,byref)
common=dict(schema_version='2.1',status='draft',corpus_sha256=sha(K/'corpus_parsed.json'))
out(K/'taxonomy.yaml',dict(**common,chapters=chap,redirects={'M0527':'C0524'},alias_policy='按语境检索，不作跨章自动合并。',themes=themes,
    terms=list(terms.values()),conclusions=conclusions,within_chapter=intra,cross_chapter_source='cross_chapter.yaml',exercise_source='corpus_parsed.json#exercises',
    source_index='work/term_sources.yaml'))
out(K/'cross_chapter.yaml',dict(**common,orientation='按前章到后章排列。类比不表示必要依赖。',edges=edges))
out(K/'work/term_sources.yaml',dict(**common,sources=byref,notes=notes))
out(L/'exam_topic_map.yaml',dict(**common,inputs=files,count_policy='原标签按题号去重。组卷按 group 折叠复现，考频按实际卷次。词条按逐题候选关联建立倒索引。',topics=exam,questions=byq,term_questions=index,repeats=repeats))
out(L/'review_actions.yaml',dict(**common,entries=list(marks.values())))
payload=dict(intra=intra,marks=marks,byq=byq,index=index,repeats=repeats,chap=chap,sections={k:v['textbook_title'] for k,v in secs.items()},refs=byref,terms=terms,
             themes=themes,edges=edges,exam=exam,conclusions=conclusions,groups=groups)
html=read(ROOT/'scripts/taxonomy_review.html').replace('/*DATA*/',js(payload))
dump(L/'审阅.html',html)
from graph_view import export_graph
export_graph(payload,ROOT,L,read,dump,js)
print(Counter(k[0] for k in terms),len(themes),len(edges),Counter(e['basis'] for e in edges),len(exam),len(notes))

# Reader-facing companion. The full text is also available without JavaScript.
def review(id,title):return f'[{title}](审阅.html#{id})'
def ref(k):
    r=byref[k]
    return f"[{r['title']}](../../../docs/{r['href']})"
def table(text):
    return text.replace('|','\\|').replace('\n',' ')
summary=['# 高等数学知识体系 · 第三轮审阅','',
         '[进入审阅页](审阅.html)　·　[全书词表](../../taxonomy.yaml)　·　[跨章联系](../../cross_chapter.yaml)　·　[真题映射](exam_topic_map.yaml)','',
         '先从[首轮意见落实清单](首轮意见落实.md)查看 69 条批注。审阅页的真题映射列出全部题号和 PDF 链接，复现的卷次分别保留。','',
         '| 章 | 概念与定理 | 方法 | 易错 | 补充结论 | 真题标签（原主章） |','|---|---:|---:|---:|---:|---:|']
for n,title in chap.items():
    vals=[sum(t['chapter']==n and t['id'][0]==p for t in terms.values()) for p in 'CMP']
    vals+=[sum(t['chapter']==n for t in data) for data in (conclusions,exam)]
    summary.append('| '+str(n)+' '+title+' | '+' | '.join(map(str,vals))+' |')
summary+=['','## 跨章主题与证据','',
          '箭头从前章指向后章。作者提示有时只点出后续方法，配对的训练题由整理者选择。解法推断均待审。']
for theme in themes:
    summary+=['','### '+review(theme['id'],theme['name']),'',theme['question'],'']
    for e in edges:
        if e['theme']!=theme['id']:continue
        name=terms[e['source']]['name']+' → '+terms[e['target']]['name']
        summary+=[f"- **{review(e['id'],name)}**　{e['basis']} · {e['relation']}",
                  f"  - {e['explanation']} {e['condition']}",
                  f"  - {ref(e['source_ref'])} → {ref(e['target_ref'])}"]
summary+=['','## 章内联系','']
for e in intra:
    name=terms[e['source']]['name']+' → '+terms[e['target']]['name']
    summary.append(f"- **{review(e['id'],name)}**　{e['basis']} · {e['relation']}。{e['explanation']} {e['condition']}")
summary+=['','## 分章词表','','点击词名可审阅，点题号可核对原文。星号节沿用教材标识。']
for n,title in chap.items():
    summary+=['',f'### 第 {n} 章　{title}','','| 词条 | 范围与条件 | 教材依据 |','|---|---|---|']
    for t in terms.values():
        if t['chapter']!=n:continue
        summary.append('| '+' | '.join(map(table,[review(t['id'],t['id']+' '+t['name']),t['scope'],'、'.join(map(ref,t['evidence']))]))+' |')
summary+=['','## 真题标签映射','','题数属于原标签。点击原标签查看全部卷次。细词条的逐题候选以 exam_topic_map.yaml 的 term_questions 为准。']
for g,title in groups.items():
    summary+=['','### '+title,'','| 原标签 | 常规 / 全部题数 | 对应词条 | 划分说明 |','|---|---:|---|---|']
    for t in exam:
        if t['collection']!=g:continue
        summary.append('| '+' | '.join(map(table,[review(t['id'],t['name']),f"{t['regular_count']} / {t['original_count']}",'、'.join(terms[i]['name'] for i in t['targets']),t['rationale']]))+' |')
dump(L/'全书总览.md','\n'.join(summary)+'\n')

def qlink(k):
    q=byq[k]
    return f"[{groups[q['collection']]} {q['year']} {k.split('#')[1]}](../study/{q['collection']}.pdf#page={q['page']})"
names={t['id']:t['name'] for t in [*terms.values(),*exam,*themes]}
for e in edges+intra:names[e['id']]=names[e['source']]+' → '+names[e['target']]
def lookup(k):
    if k in names:return review(k,names[k])
    if k in byref:return ref(k)
    return qlink(k)
changes=['# 首轮意见落实清单','',
    '[打开交互审阅页](审阅.html)　·　[全书总览](全书总览.md)　·　[真题全量索引](真题全量索引.md)','',
    '首轮共 306 项标记。以下包括 68 项需修改及 1 项已通过但附有意见的记录。首轮决定按原样保存，新意见独立记录。','',
    '## 重点真题','']
for k,r in byq.items():
    if not r.get('checks'):continue
    changes+=['### '+qlink(k)+'　答案 '+r['answer'],'']
    for o,s,tags in r['checks']:changes+=['- **'+o+'**　'+s+'　'+'、'.join(map(lookup,tags))]
    changes+=['']
changes+=['## 逐条对应','']
for k,r in marks.items():
    if 'action' not in r:continue
    changes+=['### '+lookup(k)+'　'+k,'','> '+r['note'].replace('\n','\n> '),'',r['action'],'','　·　'.join(map(lookup,r['refs'])),'']
dump(L/'首轮意见落实.md','\n'.join(changes)+'\n')
qmd=['# 真题全量索引','',f'共 {len(byq)} 个卷次题号，{len(repeats)} 组复现，按已核对的同题关系折叠为 {len(set(q["group"] for q in byq.values()))} 组。考频使用原题号，卷次之间不抹去记录。各考点内先按题号去重，跨考点保留同一题的多重归属。','', '## 复现题组','']
qmd[3:3]=['## 另解标注','']+[qlink(k)+'　'+q['reason']+'　'+ '、'.join(names[t] for t in q['alternative_terms'])+'\n' for k,q in byq.items() if q.get('alternative_terms')]+['']
for r in repeats:qmd.append('- '+'　·　'.join(map(qlink,r)))
for g,title in groups.items():
    qmd+=['','## '+title,'']
    for t in exam:
        if t['collection']!=g:continue
        qmd+=['### '+lookup(t['id'])+f"　{t['original_count']} 题 / {t['unique_count']} 组",'']
        bank=defaultdict(list)
        for k in uniq(t['featured_ids']+t['exam_q_ids']):bank[byq[k]['group']].append(k)
        for ids in bank.values():
            qmd.append('- '+'、'.join(map(qlink,ids))+'　'+' · '.join(names[i]for i in uniq(i for k in ids for i in byq[k]['terms'])))
        qmd.append('')
dump(L/'真题全量索引.md','\n'.join(qmd)+'\n')
print('within',len(intra),'topic occurrences',sum(t['original_count']for t in exam),'repeats',len(repeats),'groups',len(set(q['group']for q in byq.values())),'links',sum(map(len,index.values())))
