"""Compile checked role tables, authoritative YAML, source anchors and offline index."""
from pathlib import Path
import json, re, sys, hashlib, yaml, html, shutil
from collections import Counter, defaultdict
from urllib.parse import quote

root=Path(__file__).resolve().parents[1]
K=root/'kg'; S=root/'scripts'; L=K/'local'; D=L/'stage2'; A=K/'curation/stage2'
if '--check' not in sys.argv:D.mkdir(exist_ok=True)
def read(p):return p.read_text(encoding='utf-8-sig')
def y(p):return yaml.load(read(p),Loader=getattr(yaml,'CSafeLoader',yaml.SafeLoader))
def j(p):return json.loads(read(p))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def js(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
def write(p,s):
 if '--check' in sys.argv:assert p.is_file() and read(p)==s,p
 else:
  p.parent.mkdir(parents=True,exist_ok=True)
  p.write_text(s,encoding='utf8',newline='\n')
def sy(p,obj):
 write(D/p,yaml.dump(obj,Dumper=getattr(yaml,'CSafeDumper',yaml.SafeDumper),allow_unicode=True,sort_keys=False,width=160))
def uniq(a):return list(dict.fromkeys(a))
def key(x):return x.replace('xiti','').replace('zong','z').replace('#q-','/').replace('#exam-','/e').replace('-s','.')
cor=j(K/'corpus_parsed.json');T=y(K/'taxonomy.yaml');X=y(K/'cross_chapter.yaml');M=y(L/'taxonomy/exam_topic_map.yaml')
assert sha(K/'corpus_parsed.json')==T['corpus_sha256']==X['corpus_sha256']==M['corpus_sha256']
sections={s['slug']:s for s in cor['sections']}
for sec in sections.values():
 f=root/sec['rel_path']
 assert sha(f)==sec['sha256'] or hashlib.sha256(read(f).encode()).hexdigest()==sec['sha256'],f
allq={s['id']:s for q in cor['exercises']for s in [q]+q['subquestions']}
rev={key(k):k for k in allq}
studies=sorted((K/'exams').glob('*_study.json'))
eq={q['id']:q for f in studies for paper in j(f) for q in paper['questions']}
mq=M['questions']
assert len(allq)==len(rev)==2101 and len(eq)==844 and eq.keys()==mq.keys()
g=json.JSONDecoder().raw_decode(read(L/'taxonomy/知识图谱.html').split('const {N,E,R,Q,I,C,H}=',1)[1])[0]
N,E,R,exam0=[g[z]for z in ('N','E','R','Q')]
terms={t['id']:t for t in T['terms']}
assert set(N)==set(terms)|{t['id']for t in T['conclusions']}
assert all(N[k]['n']==v['name'] and N[k]['d']==v['scope']for k,v in terms.items())
assert [r['id']for r in T['within_chapter']+X['edges']]==[e[5]for e in E[:len(T['within_chapter'])+len(X['edges'])]]
for a in [T,X]:a.update(status='complete',schema_version='2.2')
T.update(source_index='term_questions.json',exercise_source='questions.json')
for i,line in enumerate(read(A/'extensions.txt').splitlines()):
 k,name,alias,scope,refs,other,why=line.split('|');ch=int(k[1:])//100
 scope=scope.replace('abs(xₘ−xₙ)','|xₘ−xₙ|')
 evidence=[rev[r]for r in refs.split(',')]
 assert k not in N and other in N
 node=N[k]=dict(n=name,c=ch,d=scope,a=alias.split('、'),r=evidence,x=[])
 term=terms[k]=dict(id=k,type='Concept' if k[0]=='C' else 'Method',chapter=ch,name=name,aliases=node['a'],scope=scope,sections=uniq(q.split('#')[0] for q in evidence),evidence=evidence)
 T['terms'].append(term)
 a,b=(k,other) if k in ('C0141','C0334','M1027') else (other,k)
 target=T['within_chapter'] if N[a]['c']==N[b]['c'] else X['edges']
 theme=['H01','H07','H01','H07','H07','H01','H09','H09','H06'][i]
 relation='前章铺垫 → 后章复用' if target is X['edges'] else '解法联系'
 link=dict(id='S2L%02d'%(i+1),theme=theme,source=a,target=b,relation=relation,basis='解法推断',source_ref=N[a]['r'][0],target_ref=N[b]['r'][0],explanation=why,condition=scope)
 target.append(link)
 E.append([a,b,relation,why,scope,link['id'],link['source_ref'],link['target_ref'],theme])
ids={int(k[1:]):k for k in terms if k[0]!='P'}
roles=['main','methods','prerequisites','warnings','alternatives']
tables=[A/('ch%02d.tsv'%i)for i in range(1,11)]+[A/'exams.tsv']
tab={}
for f in tables:
 for row in read(f).splitlines():
  k,*cols=row.split('\t')
  assert len(cols) in (6,7,8) and k not in tab,k
  tab[k]={role:val.split(',')if val else []for role,val in zip(roles,cols)}
  if cols[5]:tab[k]['note']=cols[5]
  if len(cols)>=7 and cols[6]:tab[k]['related']=cols[6].split(',')
  if len(cols)==8 and cols[7]:
   assert k in eq and cols[5],k
   tab[k]['prior_topic_terms']=cols[7].split(',')
assert tab.keys()==allq.keys()|eq.keys()
# These are background concepts only. Do not count them as a use of a method.
def rules(s):
 return {int(x):[int(v) for v in vals.split('.')] for x,vals in (v.split(':') for v in s.split())}
background=rules("""108:107 110:109 111:120 112:109.105 113:109 115:109 117:116 118:116 119:116.109 121:107.116 122:120 125:124.134 126:120 128:121 130:116 131:129 132:129 133:123.105 136:129 137:131 140:109
202:201 203:201.129 207:201 209:208 212:107 213:208.212 214:201.202.203 215:212 216:212 217:212 218:217 219:206 221:220.211 222:217.220 223:106.212 224:220 225:201.220
301:129.201 302:129.201 303:129.201 304:301 306:301 307:302 308:135 310:116 313:312.124 314:312 315:312 316:312.313 317:312.220 318:314 319:135 320:201 325:324 327:326.312 329:220 331:329
409:408 410:129 411:410.424 412:124 413:401 414:408 415:212 417:211 424:409 425:402 427:430 428:401 429:330 432:401 433:116 434:116 442:406 443:407 444:434 445:433
503:501 507:501 508:501 509:501 512:501 513:501 515:514 516:515 517:515.529.530 518:515 520:514 522:521 524:409 525:524 526:524 528:524 530:529
603:602 604:602 607:601 608:607 609:601 610:609.607 611:607 614:612.607 615:612.613 616:613 617:613.607 618:612 619:612 620:613 621:612.613 622:613 623:613 625:624 628:627
704:703 705:703.702 706:703 707:111.703 709:708 710:704.708 711:708 712:708.212 713:709 714:708 715:711.712 716:709.708 717:709 719:708.718 720:613.612 721:612.613.708 722:619.721 724:708 725:711.724 726:708 727:724 729:711.312 730:710.703
802:801 803:802 804:801 805:804 806:804 807:801 808:801 809:808 811:802 813:812.801 814:812 815:812.808 816:812 817:812 819:801.708 825:410.708 826:825 830:812
902:901.330 903:901 904:901 906:905.609 907:905 911:910 912:910 913:910.801.708 914:913 915:910.708 916:915.709 917:913 920:918 921:918 923:918.609 924:918.812.708 925:924 926:918.910.708.928.612 927:708 928:708 929:924 931:406
1005:1004 1008:1007 1009:1007 1010:1007 1012:1011.709 1013:1011 1014:220 1015:212 1017:1018 1019:1018 1020:1019 1022:1019 1023:1019 1024:410 1025:518 1027:1007""")
precautions=rules("""113:101 121:103 136:105 214:202 222:206 320:304 325:305 326:306 424:402 428:405 503:501 508:503 509:503 517:504 525:506 608:601 609:602 619:604 616:605 628:606 711:732 717:733 725:736 805:830 914:932 915:933 917:942 921:934 931:941 1004:1028 1015:1029 1017:1030 1024:1031""")
warned=defaultdict(list);examples=defaultdict(list)
for k,t in terms.items():
 for r in t['evidence']+t.get('related_examples',[]):
  (warned if k[0]=='P' else examples)[r].append(k)
Q={};idx={k:defaultdict(list) for k in N}
def process(k,row):
 v=tab[k];main=v['main'];used=main+v['methods'];seen=used+v['alternatives']+v['prerequisites']
 assert main and all(t in terms and t[0]!='P'for t in used+v['prerequisites']),k
 assert all(t in N and t[0]!='P'for t in v['alternatives']),k
 assert len(set(seen))==len(seen),(k,seen)
 v['prerequisites']+= [t for t in uniq(ids[n] for a in used for n in background.get(int(a[1:]),[]))if t not in seen]
 v['warnings']=uniq(v['warnings']+warned[k]+['P%04d'%n for a in used for n in precautions.get(int(a[1:]),[])])
 assert all(t in N and t.startswith('P')for t in v['warnings'])
 explicit=v.get('related',[])
 assert all(t in N and not t.startswith('P') for t in explicit),k
 v['related']= [t for t in uniq(explicit+examples[k]) if t not in seen+v['prerequisites']]
 # No worked solution exists for these occurrences. Never count a move inferred
 # from the printed stem as an actual method used by the original author.
 if row.get('solution_source')=='stem' and v['methods']:
  v['inferred_methods'],v['methods']=v['methods'],[]
 row.update(v)
 Q[k]=row
 for role in roles+['inferred_methods','related','supp_refs','attached_conclusions']:
  for t in row.get(role,[]):idx[t][role].append(k)
def clean(s):return re.sub(r'\\gsqstop\{\}', '。',s or '').strip()
def caption(q):
 s=re.sub(r'[\$\^\{\}*]','',q['label'])
 return q['section_label']+' · '+('第 '+('*' if q['starred'] else '')+s+' 题' if s.isnumeric() else s)
for parent in cor['exercises']:
 ch=parent['chapter_index'];slug=parent['slug']
 for q in [parent]+parent['subquestions']:
  k=q['id'];sub=q is not parent
  title=caption(parent)
  if sub:
   # The source texts number these two only in the solution, not in the stem.
   if k=='xiti4-8#exam-12-s0':title+=' · 题干首问：证明积分收敛（解析标作 0）'
   elif k=='xiti1-3#q-7-s3':title+=' · 题干末问：讨论双侧极限（解析标作 3）'
   else:title+=('*' if q['starred'] else '')+f"（{q['num']}）"
  href='reader/'+slug+'.html#'+k.split('#')[1]
  r=dict(title=title,chapter=ch,part=parent.get('part',''),starred=bool(parent.get('starred') or q.get('starred')),source_type='textbook_exercise',section=slug,href=href,
     solution_ref=q.get('solution_ref',k),solution_source=q.get('solution_source','exercise'),
     supp_refs=uniq(q['supp_refs']),attached_conclusions=q.get('attached_conclusions',[]))
  if q.get('answer_tex'):r['answer_tex']=clean(q['answer_tex'])
  if q.get('solution_plain') and r['solution_source']!='parent':r['solution_plain']=q['solution_plain']
  if parent.get('figures'):r.update(figures=parent['figures'],figure_scope='parent' if sub else 'exercise')
  if parent['starred']:r['parent_starred']=True
  if sub and q['starred']:r['subquestion_starred']=True
  if sub:r['parent_id']=parent['id']
  elif q['subquestions']:r['children']=[s['id']for s in q['subquestions']]
  r['stem']=r['tex']=clean(q['stem_tex'] or q['stem_plain'])
  if sub:
   if key(k) not in ('4-8/e12.0','1-3/7.3'):r['tex']=clean(parent['prompt_tex'])+' '+r['tex']
   if q['choices']:r['tex']+='　'+'　'.join('('+chr(65+i)+') '+c for i,c in enumerate(q['choices']))
   r['stem']=r['tex']
  R[k]=[title,href]
  process(k,r)
citations={'ai_midterm_2025_2026#一-2':('xiti1-5#q-2-s3','相似解法'),'ai_final_2017_2018#四-18':('zongxiti1#q-9','引用结论')}
assert {k for k,q in eq.items()if q['textbook_refs']}==citations.keys()
for k,t in mq.items():
 q=eq[k];gq=exam0[k]
 prior=tab[k].get('prior_topic_terms',[]) # preserved historical topic suggestions, not learner-facing roles
 assigned=set(sum([tab[k][f]for f in roles],[])+tab[k].get('related',[]))
 assert set(prior)==set(t['terms'])-assigned and all(z in N for z in prior),k
 assert q['source_page']==t['page'],k
 r={a:t[a]for a in ('collection','year','number','page','competition','topics','group','answer','edition','checks')if a in t}
 r.update(title=gq[0],source_type='past_exam',chapter=N[tab[k]['main'][0]]['c'],href='../study/'+gq[1],stem=q['practice_stem']or q['stem'],tex='',points=q['points'],solution_source='exam' if q['has_worked_solution']else 'stem',solution_ref=k,exam_id=q['exam_id'],question_type=q['question_type'])
 if q['inline_answers']:r['inline_answers']=q['inline_answers']
 if q['has_worked_solution'] and q.get('solution'):r['solution_excerpt']=q['solution']
 if k in citations:
  target,kind=citations[k];r['textbook_refs']=[dict(id=target,relation=kind,quote=q['textbook_refs'][0])]
  Q[target].setdefault('exam_refs',[]).append(dict(id=k,relation=kind))
 process(k,r)
 gq[3]=r['alternatives']
for k,t in N.items():
 if k.startswith('supp-'):R[k][1]='reader/'+R[k][1]
 assert all(r in R for r in t['r']+t['x'])
assert all(a in N and b in N and m in R and n in R for a,b,_,_,_,_,m,n,_ in E)
assert len(set(e[5] for e in E))==len(E)
assert len(set(tuple(sorted(e[:2]))for e in E))==len(E)

sys.path.insert(0,str(S))
from build_site import args, GRID
def printable(s):
 s=s.replace(r'\gsqunicodefont','')
 pat=re.compile(r'\\gsq([a-z]+)\b')
 while (m:=pat.search(s)):
  cmd=m[1];n=2*GRID[cmd[4:]] if cmd.startswith('grid') and cmd[4:] in GRID else (2 if cmd.endswith('pair') or cmd=='sub' else 4 if cmd=='choices' else 1)
  vs,pos=args(s,m.end()+int(s[m.end():].startswith("*")),n);v=vs[0]
  if cmd in ('editornote','notice'):v=''
  elif cmd.endswith('pair'):v='\n'.join(vs)
  elif cmd.startswith('grid'):v='\n'.join('('+a+') '+b for a,b in zip(vs[::2],vs[1::2]))
  elif cmd=='choices':v='　'.join('('+a+') '+b for a,b in zip('ABCD',vs))
  elif cmd=='sub':v=' '.join(vs)
  elif cmd=='disp':v='\\['+v+'\\]'
  elif cmd=='angle':v='\\overset{\\frown}{'+v+'}'
  elif cmd=='suppref':v='补充结论 '+v
  s=s[:m.start()]+v+s[pos:]
 return re.sub(r'\n\s*\n','\n',s).strip()
for k in allq:
 q=Q[k];q['tex']=q['stem']=printable(q['tex'])
 assert q['tex'],k
# Keep section, chapter, term and source indexes independent of display limits.
ver=hashlib.sha256(js([N,E,Q]).encode()).hexdigest()[:16]
meta=dict(schema_version='2.2',status='complete',graph_version=ver)
data=dict(**meta,N=N,E=E,Q=Q,C=g['C'],R=R,H=g['H'],I=idx)
write(D/'data.js','window.KG='+js(data)+';\n')
write(D/'questions.json',js(Q));write(D/'term_questions.json',js(idx))
write(D/'graph.json',js({k:v for k,v in data.items() if k not in ['Q','I']}))
for a in (T,X):a['graph_version']=ver
sy('taxonomy.yaml',T);sy('cross_chapter.yaml',X)
def small(k):return {f:v for f,v in Q[k].items()if f not in ['tex','stem','answer_tex','solution_plain','solution_excerpt']}
for ch,title in T['chapters'].items():
 sy('exercises/ch%02d.yaml'%ch,dict(**meta,chapter=ch,title=title,sections=[{f:s[f]for f in ['slug','textbook_title','rel_path','sha256','exercise_ids','conclusion_ids']}for s in sections.values()if s['chapter_index']==ch],questions={k:small(k) for k in allq if Q[k]['chapter']==ch}))
for group in uniq(t['collection'] for t in mq.values()):
 sy('exams/'+group+'.yaml',dict(**meta,collection=group,topics=[t for t in M['topics']if t['collection']==group],questions={k:small(k)for k in mq if mq[k]['collection']==group}))
for a,b in [('stage2_state.js','state.js'),('stage2_exam.html','exam.html')]:write(D/b,read(S/a))

# Integrate a private reading copy. Public docs never import the local exam bank.
from stage2_reader_overlay import annotate
def reader_page(slug,src):
 src=annotate(slug,src,Q,N,original=False)
 src=src.replace('src="figures/','src="../../../../docs/figures/').replace('href="reader.css"','href="../../../../docs/reader.css"').replace('src="cover.png"','src="../../../../docs/cover.png"')
 src=re.sub(r'<a [^>]*href="calculus-exercises-a4.pdf[^"]*"[^>]*>.*?</a>','',src)
 return src.replace('</head>','<link rel="stylesheet" href="../reader-stage.css"></head>').replace('</body>','<script src="../math.js" data-math-mode="reader"></script><script src="../dock.js"></script></body>')
for p in sorted((root/'docs').glob('*.html')):
 write(D/'reader'/p.name,reader_page(p.stem,read(p)))
write(D/'reader/reader.js',read(root/'docs/reader.js').replace('"vendor/mathjax','"../../../../docs/vendor/mathjax'))
for k,(_,u) in R.items():
 path,anchor=u.split('#')
 assert (D/path).exists() and ('id="'+anchor+'"')in read(D/path),k
exam_index={k:uniq(q for r in roles+['inferred_methods'] for q in ii.get(r,[]) if q in eq) for k,ii in idx.items()}
g['I']=exam_index
graph=read(S/'graph_view.html').replace('审阅.html','index.html').replace('审阅页 ↗','逐题关联 ↗').replace('在审阅页核对本条','查看相关习题、真题与方法').replace('../../../docs/','')
graph=graph.replace('</head>','<script src="math.js"></script></head>').replace('</body>','<script src="dock.js"></script></body>')
write(D/'graph.html',graph.replace('/*GRAPH*/',js(g)))
for a,b in [('stage2_index.html','index.html'),('stage2_chat.html','chat.html'),('stage2_dock.js','dock.js'),('stage2_reader.css','reader-stage.css'),('stage2_query.js','query.js'),('stage2_exam_core.js','exam-core.js'),('stage2_chat.css','chat.css'),('stage2_chat_live.js','chat-live.js'),('stage2_math.js','math.js'),('stage2_conversations.js','chat-conversations.js')]:
 if not (S/a).is_file():raise FileNotFoundError('阶段 2 入口源文件缺失：'+a)
 write(D/b,read(S/a))
# Coverage baseline counts IDs as mentioned in prior sources, regardless of role.
initial=set(r for t in T['terms'][:-9]for r in t['evidence']+t.get('related_examples',[]))
for e in T['within_chapter']+X['edges']:
 if e['id'].startswith('S2'):continue
 initial.update([e['source_ref'],e['target_ref']]+e.get('extra_refs',[]))
report=dict(**meta,sections=len(sections),parents=len(cor['exercises']),split_parents=sum('children'in v for v in Q.values()),children=sum('parent_id'in v for v in Q.values()),shared_solutions=sum(t['solution_source']=='parent'for t in Q.values()),papers=len(set(t['exam_id'] for t in eq.values())),exam_occurrences=len(eq),exam_groups=len({v['group']for v in mq.values()}),stem_only=sum(t['solution_source']=='stem' for t in Q.values()),roles={r:sum(len(t.get(r,[]))for t in Q.values())for r in roles+['inferred_methods','related','supp_refs','attached_conclusions']},types=dict(Counter(t['type']for t in T['terms']+T['conclusions'])),nodes=len(N),edges=len(E),chapters={},inputs={f.relative_to(root).as_posix():sha(f)for f in tables+studies+[A/'extensions.txt',K/'taxonomy.yaml',K/'cross_chapter.yaml',K/'corpus_parsed.json',L/'taxonomy/exam_topic_map.yaml']})
for ch in T['chapters']:
 qset=[k for k in allq if Q[k]['chapter']==ch]
 report['chapters'][ch]=dict(parents=sum('parent_id'not in Q[k]for k in qset),children=sum('parent_id'in Q[k]for k in qset),previous_mentions=len(set(qset)&initial),linked=len(qset),distinct_practice=sum('children'not in Q[k]for k in qset))
write(D/'coverage.json',json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(ver,len(Q),'records',report['roles'],len(N),'nodes',len(E),'edges')
