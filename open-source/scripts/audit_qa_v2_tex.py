"""Independent book-source gate. Reads original TeX and source offsets; never calls its extractor.
python -B scripts/audit_qa_v2_tex.py --write-report
"""
from __future__ import annotations
import argparse,bisect,collections,hashlib,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/'kg/qa_v2_data'
def read(p):return p.read_text(encoding='utf-8-sig')
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def blank(m):return re.sub(r'[^\n]',' ',m[0])
def skip(src):return re.sub(r'(?<!\\)%[^\n]*|\\begin\{gsqconclusion\}[\s\S]*?\\end\{gsqconclusion\}',blank,src)
def group(s,pos):
    while pos<len(s) and s[pos].isspace():pos+=1
    if s[pos:pos+1]!='{': raise ValueError(s[pos:pos+80])
    level=1;begin=pos+1;i=begin
    while i<len(s):
        if s[i]=='\\':i+=2;continue
        if s[i]=='{':level+=1
        elif s[i]=='}':
            level-=1
            if level==0:return begin,i,i+1
        i+=1
    raise ValueError('unbalanced '+s[pos:pos+75])
def canonical(s):
    s=s.strip()
    for cold,hot in ((r'\dm',r'\displaystyle'),(r'\symbfit',r'\boldsymbol'),('{dcases}','{cases}'),(r'\gsqangle',r'\overparen')):
        s=s.replace(cold,hot)
    s=re.sub(r'\\gsq(?:red|blue|bblue|green|purple|teal|orange|gray[A-D])(?=\{)','',s)
    s=re.sub(r'\\gsqstop\s*(?:\{\})?', '.',s)
    s=re.sub(r'\\gsqrefnumcircle\{(\d+)\}',lambda m:chr(0x245f+int(m[1])) if 1<=int(m[1])<=20 else '('+m[1]+')',s)
    s=re.sub(r'(\\\\\[\s*[-+]?\d*\.?\d+)\s*bp(\s*\])',r'\1pt\2',s)
    return re.sub(r'\s+','',s)
MA=re.compile(r'\\(gsqsolutiondisp|gsqleftdisp|gsqsubdisp|gsqdispwide|gsqdisp|gsqsubcontinuation|gsqsubmath)(?![a-zA-Z])|\${1,2}|\\[\[(]')
SEM=re.compile(r'\\(gsqsolutiondisp|gsqsolutionmarknote|gsqsolutionlead|gsqsubdisp|gsqsub|gsqpara\*?|gsqdispwide|gsqleftdisp|gsqdisp|gsqsubmath|gsqsubcontinuation|gsqproof|gsqanalysis|gsqmethodinline|gsqmethod|gsqnotice|gsqeditornote|gsqanswer)(?![a-zA-Z@])')
ROLE={'gsqnotice':('notice',),'gsqeditornote':('editor_note',),'gsqanswer':('answer',),'gsqsolutiondisp':('solution',)}
def formulas(s,start,end):
    def escaped(i):
        n=0
        while i>0 and s[i-1]=='\\':n+=1;i-=1
        return n%2
    pos=start
    while (m:=MA.search(s,pos,end)):
        if escaped(m.start()): pos=m.end();continue
        if m[1]:
            a,e,pos=group(s,m.end())
            if m[1]=='gsqsubdisp':a,e,pos=group(s,pos)
        else:
            le=m[0];ri={'\\[':'\\]','\\(':'\\)'}.get(le,le)
            hit=next((h for h in re.compile(re.escape(ri)).finditer(s,m.end(),end) if not escaped(h.start())),None)
            if not hit:raise ValueError('unclosed math '+s[m.start():m.start()+95])
            a,e,pos=m.end(),hit.start(),hit.end()
        yield m.start(),a,e,pos,m[0]
def formula_balanced(s):
    p=0
    while m:=re.search(r'(?<!\\)\\[\[(\])]',s[p:]):
        i=p+m.start();t=s[i:i+2]
        if t not in (r'\(',r'\['):return False
        close=r'\)' if t==r'\(' else r'\]'
        m=re.compile(r'(?<!\\)'+re.escape(close)).search(s,i+2)
        if not m:return False
        p=m.end()
    return True
def independent_audit(out=DATA):
    load=lambda f:json.loads(read(out/f))
    owners=load('textbook_owner_blocks.json'); refs=load('textbook_solution_refs.json')
    docs=[json.loads(x) for x in read(out/'textbook_blocks.jsonl').splitlines()]
    byid={d['id']:d for d in docs};groups=collections.defaultdict(list);pieces=collections.defaultdict(list)
    ownerqa=collections.defaultdict(list);rows=[];errors=[];stats=collections.Counter();no=[];shared=[]
    def check(ok,msg):
        if not ok:errors.append(msg)
        return ok
    for d in docs:
        if not check(d['owner_id'] in owners,d['id']+' missing owner'):continue
        p=owners[d['owner_id']]['parent_id'] or d['owner_id'];groups[p].append(d)
        check(bool(d['text'].strip()) and formula_balanced(d['text']),d['id']+' empty/unterminated equation')
        check(d['source_id']==d['owner_id'],d['id']+' mismatched anchor')
        check(d['id']==d['owner_id']+'::'+d['kind']+'::'+str(d['ordinal']),d['id']+' id/ordinal')
    check(len(docs)==len(byid),'Nonunique block IDs')
    sources={};printed=set()
    catalog=json.loads(read(ROOT/'kg/local/stage2/questions.json'))
    roster={k for k,q in catalog.items() if q['source_type']=='textbook_exercise'}
    check(roster==set(owners),'Released exercise IDs differ from new corpus IDs')
    # Source manifests and hashes below are a cross-check, not a gold standard for coverage.
    manifest=load('textbook_source_manifest.json');sections=set(re.findall(r'\\input\{(tex/chapters/[^}]+)\}',read(ROOT/'main.tex')))
    for rel in sorted(sections):
        p=ROOT/rel; raw=read(p);s=skip(raw);stem=p.stem
        check(digest(p)==manifest['source_sha256'].get(rel),rel+' source hash')
        page=ROOT/'docs'/(stem+'.html');fallback=ROOT/'kg/local/stage2/reader'/(stem+'.html')
        anchors=[set(re.findall(r'\bid="([^"]+)"',read(f))) for f in (page,fallback)]
        ql=list(re.finditer(r'\\gsq(examquestion|question)(?![A-Za-z@])',s));seq=collections.Counter()
        for ix,m in enumerate(ql):
            aa,bb,endhead=group(s,m.end());label=s[aa:bb].strip();seq[label]+=1
            anch='q-'+label if label.isdecimal() else 'exam-'+str(ix+1)
            if seq[label]>1:anch+='-'+str(seq[label])
            w=stem+'#'+anch;printed.add(w);qs=m.start();qe=ql[ix+1].start() if ix+1<len(ql) else len(s)
            boundary=re.compile(r'\\gsqpart\b').search(s,endhead,qe)
            if boundary:qe=boundary.start()
            scan_start=endhead
            if m[1]=='question':scan_start,_,endhead=group(s,endhead)
            os=owners.get(w,{})
            if not check(bool(os),w+' absent parent'):continue
            kids={id.split('-s')[-1]:id for id in os['children']}
            for labelchild,target in kids.items():
                check(target in roster and catalog[target]['parent_id']==w,target+' parent mismatch')
            rs=s[qs:qe]
            if not check(os['question_span']==[qs,qe],w+' raw parent boundary disagreement'): continue
            subowner={w,*kids.values()}; pdocs=groups[w]
            for x in subowner:
                frag=x.split('#',1)[1]
                for j,anchor in enumerate(anchors):check(frag in anchor,x+' broken '+('docs','stage2')[j]+' anchor')
                check(owners[x]['source']==rel,x+' wrong TeX file')
            for d in pdocs:
                sr=d['source_ref'];sp=sr['spans'];trim=[];previous=-1
                check(sr['path']==rel,d['id']+' wrong source file')
                for z in sp:
                    a,e=z['start'],z['end'];trim.append(raw[a:e])
                    check(qs<=a<e<=qe and previous<=a,d['id']+' source span order')
                    previous=a
                    check(0<=z['text_start']<z['text_end']<=z['rendered_chars'],d['id']+' fragment ranges')
                    check(raw.count('\n',0,a)+1==z['line_start'] and raw.count('\n',0,e-1)+1==z['line_end'],d['id']+' line offset mismatch')
                check('\n'.join(trim)==d['tex'],d['id']+' verbatim TeX/offset mismatch')
                check((sp[0]['line_start'],sp[-1]['line_end'])==(sr['line_start'],sr['line_end']),d['id']+' header line mismatch')
            def nearby(a,e,roles=None):
                return [d for d in pdocs if (roles is None or d['kind'] in roles) and any(z['start']<e and a<z['end'] for z in d['source_ref']['spans'])]
            # Independent raw source classification: the existence of a heading by
            # itself is not a proof. The selective "only (4),(6)" and unlabelled cases
            # are traced to original paragraphs, not ontology or an old index.
            starts=list(re.compile(r'\\gsqsolution(?:disp|lead|marknote|mark|head)\b').finditer(s,endhead,qe))
            if starts:begin=starts[0].start()
            else:
                implicit=re.compile(r'\\gsqpara\{对于\$\s*\\mathrm\{LHS\}').search(s,endhead,qe)
                begin=implicit.start() if implicit else None
            marked=set();markers=[]
            if begin is not None:
                for g in re.compile(r'\\gsqsub(?:disp)?\s*\{').finditer(s,begin,qe):
                    ga,gb,_=group(s,g.end()-1);lab=s[ga:gb]
                    mm=re.search(r'\((\d+)\)|（(\d+)）',lab)
                    if mm:
                        name=next(x for x in mm.groups() if x);marked.add(name)
                        if name in kids:markers.append((g.start(),kids[name]))
            focus=bool(re.search(r'下面(?:只|重点)看第\s*[（(]',s[endhead:qe]))
            sequential=(w=='xiti5-1#q-4' and len(kids)==6 and begin is not None and not marked
                        and len(list(re.compile(r'\\gsq(?:disp|para)\s*\{').finditer(s,begin,qe)))==7)
            if sequential:
                local=list(re.compile(r'\\gsq(?:disp|para)\s*\{').finditer(s,begin,qe))
                markers=[(z.start(),kids[str(min(j+1,6))]) for j,z in enumerate(local)]
            for sid in [w,*kids.values()]:
                local=sid!=w and sid.split('-s')[-1] in marked
                expected=(begin is not None) and (sid==w or local or sequential or not focus)
                readids=owners[sid]['solution_block_ids']
                check(all(i in byid for i in readids),sid+' invalid pointer')
                check(bool(readids)==expected,sid+' raw expected solution='+str(expected))
                for did in readids:
                    if did not in byid:continue
                    d=byid[did]
                    check(d['kind'] in ('solution','method') and d['text'].strip(),sid+' wrong role as original '+did)
                    check(d['owner_id'] in (subowner if sid==w else {sid,w}),sid+' sibling leakage '+did)
                is_shared=(sid!=w and expected and not local and not sequential)
                check(is_shared==(sid in refs),sid+' shared mismatch')
                if is_shared:
                    shared.append(sid)
                    check(refs.get(sid)==w and readids==owners[w]['own_solution_ids'],sid+' invalid inherited target')
                if not expected:no.append(sid)
                rows.append({'id':sid,'source':rel,'question_lines':os['question_lines'],'source_class':('no_original_solution' if not expected else 'shared' if is_shared else 'printed_original'),'resolved_original_blocks':readids,'checked':True})
            # Every actual math expression (not a tiny diagnostic random sample)
            # must occur wholly in a block touching the same physical source span.
            for start,a,e,end,command in formulas(s,scan_start,qe):
                f=canonical(s[a:e])
                if not f:continue
                ds=nearby(a,e)
                if begin is not None and start>=begin:
                    expected_owner=w
                    for loc,scope in markers:
                        if loc>start:break
                        expected_owner=scope
                    # Numbered answers are bounded boxes split at the printed labels.
                    # All source solution formulas must match specifically at the active
                    # leaf, even when the parent also has an identical equation.
                    if not any(d['kind']=='answer' for d in ds):
                        ds=[d for d in ds if d['owner_id']==expected_owner]
                if not check(any(f in canonical(d['text']) for d in ds),f'{w} line {s.count(chr(10),0,a)+1} lost formula {command} '+f[:80]):
                    continue
                stats['source_formulas']+=1
                if command==r'\gsqsolutiondisp':
                    stats['direct_display_solutions']+=1
                    check(any(d['kind']=='solution' and f in canonical(d['text']) for d in ds),w+' direct solution incorrectly attributed')
            # Verify substantive prose at its source location, and bounded boxes /
            # method headers separately from neighboring original mathematics.
            for g in SEM.finditer(s,scan_start,qe):
                name=g[1]; x,y,ep=group(s,g.end())
                if name in ['gsqsolutionlead','gsqsub','gsqsubdisp']:
                    _,_,ep=group(s,ep)
                ds=nearby(x,ep,ROLE.get(name));val=s[x:ep]
                if name in ('gsqmethod','gsqmethodinline'):
                    alt=re.match(r'.{0,3}(?:法[二三四五六七八九十]|另解|第二种方法|解法二)',s[x:y])
                    if alt:ds=[d for d in ds if d['kind']=='alternative']
                    elif re.match(r'法一',s[x:y]): ds=[d for d in ds if d['kind']=='method']
                prose=''.join(d['text'] for d in ds)
                for token in set(re.findall(r'[\u3400-\u9fff]{2,}',val)):
                    check(token in prose,f'{w} line {s.count(chr(10),0,x)+1} {name} prose missing '+token[:36])
                stats['semantic_macros']+=1
    check(printed=={k for k in owners if not owners[k]['parent_id']},'raw parent ID set differs')
    check(len(roster)==len(rows)==2101 and len(printed)==830 and len(sections)==75,'release size changed; explicitly review before accepting')
    stats.update({'textbook_records':len(rows),'parents':len(printed),'subquestions':len(rows)-len(printed),
                  'with_source_original':len(rows)-len(no),'truly_answer_only':len(no),'shared_from_parent':len(shared),'blocks':len(docs),
                  'source_files':len(sections),'valid_reader_anchors_checked':2*len(rows)})
    return dict(stats),errors,rows,no,shared
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--write-report',action='store_true');a=ap.parse_args()
    st,err,rows,no,shared=independent_audit()
    print(json.dumps(st,ensure_ascii=False));print('ERRORS:',len(err));print('\n'.join(err[:45]))
    if a.write_report:
        report={'scope':'Original local TeX versus isolated QA corpus; no LLM/network, no legacy index as gold.','stats':st,'passed':not err,'errors':err,'no_original_solution':no,'shared':shared}
        (DATA/'textbook_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        (DATA/'textbook_audit_rows.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows),encoding='utf-8')
    raise SystemExit(bool(err))
if __name__=='__main__':main()

