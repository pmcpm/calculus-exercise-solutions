"""Source-role preserving extraction of supplement examples and section opening notes.
All files in the book and existing indexes stay untouched. --build writes an additive
JSONL beside textbook_blocks. Compile/audit from the repository root with Python -B.
"""
from __future__ import annotations
import argparse,bisect,collections,hashlib,json,re
from pathlib import Path
from qa_v2_tex_corpus import ROOT,OUT,ARITY,BOXS,Atom,Extraction,atomic_file,bs,clean,dump,effective,inline_method,mask,method_kind,reader,spgroup
from audit_qa_v2_tex import canonical,formulas,formula_balanced,SEM
EVENT=re.compile(r'(?m)(?:^[ \t]*|(?<=&)[ \t]*)\\(?P<m>gsqsuppexample|gsqpart|gsqsolution(?:head|marknote|mark|lead|disp)|gsqanswer|gsqeditor(?:note)?|gsqnotice|gsqmethod|gsqsub(?:disp)?|gsqpara\*?|gsqindentpara|gsqproof|gsqanalysis|gsqdispwide|gsqleftdisp|gsqdisp|gsqsubcontinuation|gsqsubmath)(?![A-Za-z@])')
CENV=re.compile(r'\\begin\{gsqconclusion\}[\s\S]*?\\end\{gsqconclusion\}')
def extract(root=ROOT):
    data=Extraction(root);scanned=[];ranges=[];actual={}
    ex=dict(ARITY,gsqsuppexample=3);scount=0
    def region(owner,src,raw,rel,start,end,default,title=None):
        nonlocal scount
        xlist=[];mode=default;detail='';eid=''
        def add(role,a,b,text,tag=None):
            if role and effective(text):
                xlist.append(Atom(owner,role,a,b,text,tag if tag is not None else detail))
        def render_gap(a,b):
            if b>a:
                text=clean(src[a:b])
                if effective(text):add(mode or 'definition',a,b,text)
        if title:
            a,b=title;val=clean(src[a:b]);add('conclusion',a,b,'补充结论 '+owner.split('-')[1]+'：'+val,'标题')
        i=start
        while i<end:
            m=EVENT.search(src,i,end);cut=m.start() if m else end
            render_gap(i,cut)
            if not m:break
            cmd=m['m'];n=ex.get(cmd,1);p=m.end();args=[]
            for _ in range(n):
                a,b,p=spgroup(src,p);args.append((a,b))
            rawcmd=src[m.start():p];i=p
            if cmd=='gsqpart':
                mode=default;detail='';continue
            if cmd=='gsqsuppexample':
                a,b=args[0];eid='例'+src[a:b].strip()
                add('stem',m.start(),p,clean(rawcmd),eid+' 题干')
                mode='solution';detail=eid+' 原解';continue
            if cmd in BOXS or cmd=='gsqanswer':
                a,b=args[0];named=BOXS.get(cmd,'answer')
                add(named,m.start(),p,clean(src[a:b]),eid+(' '+named if eid else ''))
                if cmd=='gsqeditor' and owner.startswith('section:'):
                    mode='editor_note';detail='节首编者注'
                continue
            if cmd.startswith('gsqsolution'):
                mode='solution';detail=(eid+' 原解').strip()
                if n==0:continue
            if cmd in ('gsqanalysis','gsqproof') and eid:mode='solution';detail=eid+' 原解'
            if cmd=='gsqmethod':
                a,b=args[0];h=src[a:b];mode=method_kind(h);detail=' '.join(x for x in (eid,clean(h)) if x)
            add(mode or 'definition',m.start(),p,clean(rawcmd))
        group=[];size=0;order=0;lines=[0]+[m.end() for m in re.finditer('\n',raw)]
        for x in xlist:
            if group and (group[-1].sig()!=x.sig() or size+len(x.text)+1>1500):
                data.writeblock(group,rel,src,raw,lines,order);order+=1;group=[];size=0
            group.append(x);size+=len(x.text)+1
        if group:data.writeblock(group,rel,src,raw,lines,order)
        ranges.append((owner,src,rel,(title[0] if title else start),end))
    for rel in re.findall(r'\\input\{(tex/chapters/[^}]+)\}',(root/'main.tex').read_text('utf-8-sig')):
        path=root/rel;t=path.read_text('utf-8-sig');src=re.sub(r'(?<!\\)%[^\n]*',mask,t);slug=path.stem
        for env in CENV.finditer(src):
            mark=env.start()+len(r'\begin{gsqconclusion}')
            num,mark=bs.optional(src,mark);a,b,begin=spgroup(src,mark);end=env.end()-len(r'\end{gsqconclusion}')
            reader().current_supp=num;owner='supp-'+num
            region(owner,src,t,rel,begin,end,'conclusion',(a,b));scanned.append(owner)
        reader().current_supp=None
        other=CENV.sub(mask,src);m=re.search(r'\\gsqsection\b',other);_,begin=bs.args(other,m.end(),3)
        qm=re.compile(r'\\gsq(?:exam)?question\b').search(other,begin)
        end=qm.start() if qm else len(other)
        region('section:'+slug,other,t,rel,begin,end,None)
    return data,scanned,ranges
def audit(data,scanned,ranges):
    by=collections.defaultdict(list);errors=[];stats=collections.Counter()
    for d in data.docs:
        by[d['owner_id']].append(d)
        if not formula_balanced(d['text']):errors.append(d['id']+': unbalanced math')
    if sorted(scanned,key=lambda x:int(x[5:]))!=['supp-'+str(i) for i in range(1,94)]:errors.append('supplement roster is not 1..93')
    for w,s,rel,a,b in ranges:
        ds=by[w];est=canonical
        def overlap(doc,i,j):
            return any(z['start']<j and i<z['end'] for z in doc['source_ref']['spans'])
        for _,fi,fe,se,cmd in formulas(s,a,b):
            f=est(s[fi:fe])
            if not f:continue
            stats['source_formulas']+=1
            if not any(f in est(d['text']) for d in ds if overlap(d,fi,fe)):
                errors.append(f'{w}:lost formula at {s.count(chr(10),0,fi)+1} {cmd} {f[:70]}')
        more=re.compile(r'\\(gsqeditor|gsqindentpara|gsqformulaentry)(?![A-Za-z@])')
        for g in [*SEM.finditer(s,a,b),*more.finditer(s,a,b)]:
            tag=g[1];ga,gb,ge=spgroup(s,g.end())
            if tag in ['gsqsolutionlead','gsqsub','gsqsubdisp']:_,_,ge=spgroup(s,ge)
            kind=BOXS.get(tag,'answer' if tag=='gsqanswer' else '')
            relevant=[d['text'] for d in ds if overlap(d,ga,ge) and (not kind or d['kind']==kind)]
            for token in set(re.findall(r'[\u3400-\u9fff]{2,}',s[ga:ge])):
                if token not in ''.join(relevant):errors.append(f'{w} {tag}:missing prose {token[:35]}')
            stats['source_semantic_macros']+=1
        for m in re.compile(r'\\gsqsuppexample\b').finditer(s,a,b):
            aa,bb,p=spgroup(s,m.end());_,_,p=spgroup(s,p);ga,gb,ge=spgroup(s,p)
            if not any(d['kind']=='stem' and overlap(d,ga,gb) and '例'+s[aa:bb].strip() in d['details'] for d in ds):
                errors.append(f'{w} missing labelled example '+s[aa:bb])
            stats['labelled_examples']+=1
    return dict(stats),errors
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--build',action='store_true');args=ap.parse_args()
    d,sg,rg=extract();st,err=audit(d,sg,rg)
    stats={'supplements':len(sg),'section_openings_with_text':len({x['owner_id'] for x in d.docs if x['owner_id'].startswith('section:')}),'blocks':len(d.docs),
           'roles':dict(collections.Counter(x['kind'] for x in d.docs)),**st,'passed':not err,'errors':err}
    print(json.dumps({k:v for k,v in stats.items() if k!='errors'},ensure_ascii=False));print('\n'.join(err[:30]))
    if not err and args.build:
        atomic_file(OUT/'textbook_supplement_blocks.jsonl',''.join(dump(x)+'\n' for x in d.docs))
        atomic_file(OUT/'textbook_supplement_audit.json',json.dumps(stats,ensure_ascii=False,indent=2))
    raise SystemExit(bool(err))

