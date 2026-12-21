"""Lossless source extraction for the unified textbook QA engine (no legacy writes).

python -B scripts/qa_v2_tex_corpus.py --build
Textbook TeX is the source of truth. The reader's edition-aware split policy supplies
public question identities only; NEVER infer an original solution from old index text.
"""
from __future__ import annotations
import argparse, bisect, collections, functools, hashlib, html, json, re, sys, unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT/'scripts') not in sys.path: sys.path.insert(0,str(ROOT/'scripts'))
import build_site as bs
import parse_tex_corpus as edition
OUT=ROOT/'kg/qa_v2_data'
CN='零〇一二三四五六七八九十百两'
NUM=rf'(?:[0-9]+|[{CN}]+)'
def number(s):
    if s.isdecimal(): return int(s)
    dic={c:i for i,c in enumerate('零一二三四五六七八九')}; dic.update(两=2,〇=0)
    n=v=0
    for c in s:
        if c in '十百': n+=(v or 1)*(10 if c=='十' else 100);v=0
        elif c in dic: v=dic[c]
        else: raise ValueError(s)
    return n+v
def section_name(v):
    s=unicodedata.normalize('NFKC',str(v or '')).strip()
    if re.search(r'(?:^|/)(?:xiti\d+-\d+|zongxiti\d+)\.html(?:#.*)?$',s):
        s=s.split('/')[-1].split('.html')[0]
    elif re.fullmatch(r'(?:xiti\d+-\d+|zongxiti\d+)#(?:q|exam)-[\d_s-]+',s):s=s.split('#')[0]
    c=re.fullmatch(rf'第\s*({NUM})\s*章\s*第\s*({NUM})\s*节',s)
    if c:return f'xiti{number(c[1])}-{number(c[2])}'
    m=re.fullmatch(r'(?:习题\s*|xiti)?(\d+)\s*[-–—.]\s*(\d+)',s,re.I)
    if m:return f'xiti{int(m[1])}-{int(m[2])}'
    m=re.fullmatch(rf'(?:总习题|zongxiti)\s*({NUM})',s,re.I)
    return ('zongxiti'+str(number(m[1]))) if m else None
@functools.lru_cache(maxsize=4)
def alias_index(root):
    f=Path(root)/'kg/qa_v2_data/textbook_aliases.json'
    if f.exists():return json.loads(f.read_text('utf-8-sig'))
    # Identity metadata only. No legacy answers, solutions, or source judgments.
    c=json.loads((Path(root)/'kg/corpus_parsed.json').read_text('utf-8-sig'))
    return aliases(c)
def aliases(c):
    x={}
    for q in c['exercises']:
        if q['number'] is None:continue
        key=q['slug']+'#q-'+str(q['number'])
        for k,v in [(key,q['id']),*((key+'-s'+str(s['num']),s['id']) for s in q['subquestions'])]:
            if k in x and x[k]!=v:x[k]=None
            else:x[k]=v
    return x
def normalize_book_ref(raw, reader_section=None, *, root=ROOT):
    """Resolve unique printed textbook refs, never infer a section from prior intent.
    Accept the reader section slug or section number for otherwise local '5(2)'.
    Returns None for ambiguous / invalid / unresolved refs including multiple refs.
    """
    s=unicodedata.normalize('NFKC',str(raw or '')).strip().lower()
    direct=re.fullmatch(r'(xiti\d+-\d+|zongxiti\d+)#(q|exam)-(\d+)(?:-s(\d+))?',s)
    lookup=alias_index(str(root))
    if direct:
        key=f'{direct[1]}#{direct[2]}-{int(direct[3])}'+(f'-s{int(direct[4])}' if direct[4] is not None else '')
        if key in lookup:return lookup[key]
        if key in lookup.values(): return key
        # "exam-N" also labels unnumbered extension questions with no printed alias.
        if direct[2]=='exam' and direct[4] is None:
            qmap=Path(root)/'kg/qa_v2_data/textbook_owner_blocks.json'
            if qmap.exists() and key in json.loads(qmap.read_text('utf-8')): return key
            return key if key in set(_unnumbered(str(root))) else None
        return None
    m=re.match(rf'(?:习题\s*|xiti)?(?P<num>\d+\s*[-–—.]\s*\d+)(?=\s|第|[,，#:]|q)|(?P<tot>(?:总习题|zongxiti)\s*{NUM})',s)
    if not m:m=re.match(rf'第\s*{NUM}\s*章\s*第\s*{NUM}\s*节',s)
    if m: section=section_name(m[0]); rest=re.sub(r'^[\s,，#:]*(?:的\s*)?','',s[m.end():])
    else: section=section_name(reader_section); rest=s
    if section is None:return None
    # No search() on a free-form list: a multi-question request is not one exact item.
    m=re.fullmatch(rf'(?:第\s*|q\s*-?)?({NUM})\s*(?:题)?\s*(?:的\s*)?(?:第?\s*[(]\s*({NUM})\s*[)]\s*(?:小问|问|小题)?|第\s*({NUM})\s*(?:小问|问|小题))?',rest)
    if not m:return None
    k=f'{section}#q-{number(m[1])}'; v=m[2] or m[3]
    return lookup.get(k+(f'-s{number(v)}' if v else ''))
@functools.lru_cache(maxsize=2)
def _unnumbered(root):
    return tuple(q['id'] for q in json.loads((Path(root)/'kg/corpus_parsed.json').read_text('utf-8-sig'))['exercises'] if q['number'] is None)

class TextHTML(HTMLParser):
    """Reader fragments are local, trusted math/paragraphs, never execute markup."""
    def __init__(self):
        super().__init__(convert_charrefs=True);self.parts=[]
    def handle_data(self,x): self.parts.append(x)
    def handle_starttag(self,t,attrs):
        if t in ('div','p','li','tr','br','section','figure'): self.parts.append('\n')
        if t=='td': self.parts.append(' ')
    def handle_endtag(self,t):
        if t in ('div','p','li','tr','section','figure'): self.parts.append('\n')
class Reader(bs.Reader):
    def math(self,text,display=False,extra_class=''):
        # Expand only document-specific presentation macros, not semantic TeX operators.
        t=re.sub(r'\\dm(?=\s*\{)',r'\\displaystyle ',text.strip())
        t=re.sub(r'\\gsqstop\s*(?:\{\})?', '.',t).replace(r'\symbfit',r'\boldsymbol').replace('{dcases}','{cases}').replace(r'\gsqangle',r'\overparen')
        t=re.sub(r'\\(?:gsq(?:red|blue|bblue|teal|green|purple|orange|gray[A-D]))(?=\{)','',t)
        t=re.sub(r'\\gsqrefnumcircle\{(\d+)\}',lambda m:chr(0x245F+int(m[1])) if 1<=int(m[1])<=20 else '('+m[1]+')',t)
        t=re.sub(r'(\\\\\[\s*[-+]?\d*\.?\d+)\s*bp(\s*\])',r'\1pt\2',t)
        return html.escape((r'\['+t+r'\]') if display else (r'\('+t+r'\)'))
    def figure(self,original,caption='',trim=''):
        nm=self.labels.get(original.strip(),original.strip())
        return ' [图：'+html.escape(nm.replace(r'\enspace',' '))+'] '+(self.render(caption) if caption else '')
@functools.lru_cache(maxsize=1)
def reader():return Reader([])
def clean(raw):
    if not raw.strip():return ''
    # A horizontal solution row can put separately owned subquestions in
    # cells of the same TeX table. Only its formatting preamble crosses the slice.
    for m in list(re.finditer(r'\\begin\{(tabular\*?)\}',raw))[::-1]:
        if r'\end{'+m[1]+'}' not in raw[m.end():]:
            u=m.end()
            if m[1].endswith('*'):_,u=bs.group(raw,u)
            _,u=bs.optional(raw,u);_,u=bs.group(raw,u)
            raw=raw[:m.start()]+' '+raw[u:]
    h=TextHTML();h.feed(reader().render(raw))
    t=''.join(h.parts)
    return re.sub(r'[ \t]*\n(?:\s*\n)*[ \t]*','\n',re.sub(r'[ \t]+',' ',t)).strip()
O_RE=re.compile(r'(?<!\\)%[^\n]*|\\begin\{gsqconclusion\}[\s\S]*?\\end\{gsqconclusion\}')
def mask(m):return ''.join('\n' if c=='\n' else ' ' for c in m[0])
def content_source(raw):return O_RE.sub(mask,raw)
def spgroup(s,pos):
    v,end=bs.group(s,pos);return (end-1-len(v),end-1,end)
def textspan(src,a,b,needle,start=None):
    n=needle.strip()
    if not n:return None
    for v in dict.fromkeys([n,n.removeprefix('$$').removesuffix('$$').strip()]):
        for off in dict.fromkeys([start if start is not None else a,a]):
            pos=src.find(v,off,b)
            if pos>=0:return pos,pos+len(v)
        # Minor whitespace or a TeX end-of-line comment between original lines.
        pat=r'\s+'.join(map(re.escape,re.split(r'\s+',v)))
        if pat:
            m=re.compile(pat).search(src,a,b)
            if m:return m.span()
    raise ValueError('cannot locate source '+n[:110])
def cn(s):return re.sub(r'\s+','',s)
HARD=1500
MATHREG=re.compile(r'\\\[(?:[\s\S]*?)(?<!\\)\\\]|\\\((?:[\s\S]*?)(?<!\\)\\\)')
def split_text(text,limit=HARD):
    """Lossless, contiguous slices; an indivisible formula may exceed the limit."""
    prot=[m.span() for m in MATHREG.finditer(text)]
    safe=lambda i:not any(a<i<b for a,b in prot)
    points=sorted({m.end() for m in re.finditer(r'[\n。；！？]|(?<=\.)\s+',text) if safe(m.end())}|{x for p in prot for x in p}|{len(text)})
    a=0
    while a<len(text):
        if len(text)-a<=limit: yield a,len(text);break
        candidates=[i for i in points if a<i<=a+limit]
        if candidates:e=max(candidates)
        else:
            # Whole equations are never split. For unpunctuated natural text,
            # prefer punctuation/space, then a safe character boundary.
            e=a+limit
            while e>a and not safe(e): e-=1
            if e==a:e=next(b for x,b in prot if x<=a<b)
            elif len(text[a:e])>=limit//2:
                places=[m.end()+a for m in re.finditer(r'[，,、\s]',text[a:e]) if safe(m.end()+a) and m.end()>limit//2]
                if places:e=places[-1]
        yield a,e;a=e
@dataclass
class Atom:
    owner:str;kind:str;a:int;b:int;text:str;detail:str=''
    def sig(self):return self.owner,self.kind,self.detail
def effective(txt):
    return bool(re.search(r'[A-Za-z0-9\u3400-\u9fff=+∞±∫∑]',txt))
def inline_method(t):
    m=re.search(r'\\gsqmethodinline\s*\{',t)
    return bs.group(t,m.end()-1)[0] if m else ''
def method_kind(header):
    q=re.search(r'(?:(?:第\s*)?([一二三四五六七八九十0-9]+)\s*(?:种)?(?:方法|解法)|(?:方法|法|解)\s*([一二三四五六七八九十0-9]+))',header)
    if re.search(r'另解|其他解法|其它解法',header) or (q and (q[1] or q[2]) not in ('一','1','01')):return 'alternative'
    return 'method' if q or not re.fullmatch(r'\s*(?:分析|证明|解析)\s*',header) else 'solution'
BMARK=re.compile(r'(?m)(?:^[ \t]*|(?<=&)[ \t]*)\\(?P<m>gsqsolution(?:head|marknote|mark|lead|disp)|gsqanswer|gsqeditor(?:note)?|gsqnotice|gsqmethod|gsqsub(?:disp)?|gsqpara\*?|gsqindentpara|gsqproof|gsqanalysis|gsqdispwide|gsqleftdisp|gsqdisp|gsqsubcontinuation|gsqsubmath)(?![A-Za-z@])')
ARITY={'gsqsolutionhead':0,'gsqsolutionmark':0,'gsqsolutionlead':2,'gsqsub':2,'gsqsubdisp':2}
BOXS={'gsqnotice':'notice','gsqeditornote':'editor_note','gsqeditor':'editor_note'}
def ans_ranges(src,a,b):
    """Only numbered answers outside math and nested TeX groups count."""
    out=[];i=a;depth=0;math=''
    while i<b:
        c=src[i]
        if c=='\\':
            if not math and src[i:i+2] in (r'\(',r'\['):math=r'\)' if src[i+1]=='(' else r'\]';i+=2;continue
            if math in (r'\)',r'\]') and src.startswith(math,i):i+=2;math='';continue
            i+=2;continue
        if c=='$':
            k='$$' if src.startswith('$$',i) else '$';math='' if math==k else (math or k);i+=len(k);continue
        if not math:
            if c=='{':depth+=1
            elif c=='}':depth-=1
            elif not depth and c in '(（':
                m=re.match(r'[(（]\s*(\d+)\s*[)）]',src[i:b])
                if m:out.append((int(m[1]),i,i+m.end()));i+=m.end();continue
        i+=1
    return [(str(num),s,(out[k+1][1] if k+1<len(out) else b)) for k,(num,_,s) in enumerate(out)] if len(out)>1 else []
class Extraction:
    def __init__(self,root=ROOT):
        self.root=Path(root);self.docs=[];self.owners={};self.refs={};self.files={};self.sources={};self.count=collections.Counter();self.audit_marks=[];self.issues=[]
    def logical(self,src,q,a,b,sol,maskers):
        pid=q['id'];by_num={s['num']:s['id'] for s in q['subquestions']}
        side=[]; atom=lambda who,k,x,y,t,d='': side.append(Atom(who,k,x,y,t,d)) if effective(t) else None
        where=pid;kind='solution';detail='';i=a
        # One edition section prints several proofs consecutively without their
        # numbers. Its verified edition mapping comes from parse_all() on fresh TeX.
        unnumbered={}
        if by_num and not re.search(r'(?m)^\s*\\gsqsub(?:disp)?\s*\{\s*[\(（]',src[a:b]):
            for sq in q['subquestions']:
                p=sq['solution_tex']
                if p.strip():
                    first=p.splitlines()[0].strip()
                    pos=textspan(src,a,b,first)[0]
                    unnumbered[pos]=sq['id']
        while i<b:
            m=BMARK.search(src,i,b)
            end=m.start() if m else b
            if end>i:
                raw=src[i:end];txt=clean(raw)
                if effective(txt):atom(where,kind,i,end,txt,detail)
            if m is None:break
            name=m['m']; pos=m.end(); arg=[]
            for _ in range(ARITY.get(name,1)):
                aa,bb,pos=spgroup(src,pos);arg.append((aa,bb))
            if pos>b:raise ValueError(f'{pid}: {name} crosses question')
            left=m.start();i=pos
            if left in unnumbered:where=unnumbered[left];kind='solution';detail=''
            if name in BOXS:
                atom(where,BOXS[name],left,i,clean(src[arg[0][0]:arg[0][1]]))
                continue
            if name=='gsqanswer':
                aa,bb=arg[0];ans=ans_ranges(src,aa,bb)
                if where==pid and ans and all(num in by_num for num,_,_ in ans):
                    for n,x,y in ans:atom(by_num[n],'answer',x,y,clean(src[x:y]).strip(' ；;'))
                else:atom(where,'answer',left,i,clean(src[aa:bb]))
                continue
            if name.startswith('gsqsolution'):
                kind='solution';detail=''
                if name in ('gsqsolutionhead','gsqsolutionmark'):continue
            if name in ('gsqsub','gsqsubdisp'):
                lbl=src[arg[0][0]:arg[0][1]]
                n=re.search(r'[（(]\s*(\d+)\s*[)）]',lbl)
                if n:
                    # 'atomic' multi-part questions keep one identity in this edition,
                    # but each new printed subpart still resets the previous method.
                    kind='solution';detail=''
                    if n[1] in by_num:where=by_num[n[1]]
                if name=='gsqsubdisp':
                    payload=src[arg[1][0]:arg[1][1]];label='' if where!=pid else clean(lbl)+' '
                    atom(where,kind,left,i,label+clean(r'\gsqdisp{'+payload+'}'),detail);continue
            raw=src[left:i]
            header=src[arg[0][0]:arg[0][1]] if name=='gsqmethod' else inline_method(raw)
            if header:
                kind=method_kind(header);detail=clean(header)
            t=clean(raw)
            if name=='gsqsub' and where!=pid:
                t=clean(src[arg[1][0]:arg[1][1]])
            atom(where,kind,left,i,t,detail)
        return side
    def writeblock(self,group,path,src,raw,ls,order):
        joined='\n'.join(x.text for x in group)
        owner,kind,detail=group[0].sig()
        for a,b in split_text(joined):
            text=joined[a:b]
            if not text.strip():continue
            spans=[];off=0
            for x in group:
                hi=off+len(x.text)
                if max(off,a)<min(b,hi):
                    spans.append({'start':x.a,'end':x.b,'line_start':bisect.bisect_right(ls,x.a),'line_end':bisect.bisect_right(ls,max(x.a,x.b-1)),
                                  'text_start':max(a,off)-off,'text_end':min(b,hi)-off,'rendered_chars':len(x.text)})
                off=hi+1
            first,last=spans[0],spans[-1];self.count[owner,kind]+=1;nn=self.count[owner,kind]
            doc={'id':f'{owner}::{kind}::{nn}','owner_id':owner,'source_id':owner,'kind':kind,'ordinal':nn,'order':order,
                 'text':text,'tex':'\n'.join(raw[x['start']:x['end']] for x in spans),
                 'source_ref':{'path':path,'line_start':first['line_start'],'line_end':last['line_end'],'spans':spans},
                 'details':detail}
            self.docs.append(doc)
    def one(self,src,raw,path,q,qstart,qend,start,ls):
        pid=q['id'];kids=q['subquestions'];by={s['id']:s for s in kids};meta={pid:q,**by}
        t=bs.SOLUTION.search(src,start,qend)
        if t: cut=t.start()
        else:
            # Unlabelled proof is an established readable source in this edition.
            sol=q['solution_tex'].strip()
            if not sol:cut=qend
            else:cut=textspan(src,start,qend,sol.splitlines()[0])[0]
        stmt=q['prompt_tex'];stem=[];extra=[];z=src[start:cut]
        def note_aware(who,a,b):
            pos=a
            for m in re.finditer(r'\\(gsqeditor(?:note)?|gsqnotice)\b',src[a:b]):
                xx=a+m.start()
                if xx<pos:continue
                aa,bb,end=spgroup(src,a+m.end())
                if end>b:continue
                if xx>pos:stem.append(Atom(who,'stem',pos,xx,clean(src[pos:xx])))
                extra.append(Atom(who,BOXS[m[1]],xx,end,clean(src[aa:bb])))
                pos=end
            if pos<b:stem.append(Atom(who,'stem',pos,b,clean(src[pos:b])))
        if stmt:
            sa,sb=textspan(src,qstart,start,stmt);note_aware(pid,sa,sb)
        if start<cut:note_aware(pid,start,cut)
        # An actual child's statement/choices: locate originals, not a rendered
        # remnant, and never concatenate another child's choices through indexing.
        cursor=qstart
        for s in kids:
            for j,txt in enumerate([s['stem_tex'],*s['choices']]):
                if not txt.strip():continue
                sa,sb=textspan(src,qstart,cut,txt,cursor);cursor=sb
                # subdisp stems acquired $$ from the layout parser.
                if j==0 and txt.startswith('$$') and not src[sa:sb].startswith('$$'):
                    val=clean(r'\gsqdisp{'+src[sa:sb]+'}')
                else:val=clean(src[sa:sb])
                if j:val='('+chr(64+j)+') '+val
                stem.append(Atom(s['id'],'stem',sa,sb,val))
        atoms=stem+extra+self.logical(src,q,cut,qend,cut,None)
        atoms=[x for x in atoms if effective(x.text)]
        for k in meta:
            self.owners[k]={'id':k,'parent_id':None if k==pid else pid,
                'children':list(by) if k==pid else [],'source':path,'common_prompt':clean(stmt) if stmt else '',
                'question_lines':[bisect.bisect_right(ls,qstart),bisect.bisect_right(ls,max(qstart,qend-1))],
                'question_span':[qstart,qend]}
        # Group adjacent same-role atoms. Do not split any intact displayed equation.
        group=[];n=0;order=0
        for x in atoms:
            if group and (x.sig()!=group[-1].sig() or n+len(x.text)+1>HARD):
                self.writeblock(group,path,src,raw,ls,order);order+=1;group=[];n=0
            group.append(x);n+=len(x.text)+1
        if group:self.writeblock(group,path,src,raw,ls,order)
    def run(self):
        c=edition.parse_all()  # edition-aware public IDs; no file/cache is read from kg
        self.aliases=aliases(c)
        questions={q['id']:q for q in c['exercises']}
        for sec in c['sections']:
            rel=sec['rel_path'];p=self.root/rel
            raw=p.read_text(encoding='utf-8-sig');src=content_source(raw)
            ls=[0]+[m.end() for m in re.finditer(r'\n',src)];self.files[rel]=hashlib.sha256(p.read_bytes()).hexdigest()
            qs=list(bs.QUESTION.finditer(src))
            if len(qs)!=len(sec['exercise_ids']):raise ValueError(f'{rel}: question count')
            for i,(m,pid) in enumerate(zip(qs,sec['exercise_ids'])):
                _,start=bs.args(src,m.end(),2 if m[1]=='question' else 1)
                qend=qs[i+1].start() if i+1<len(qs) else len(src)
                part=edition.PART.search(src,start,qend)
                if part:qend=part.start()
                try:self.one(src,raw,rel,questions[pid],m.start(),qend,start,ls)
                except Exception as err:raise ValueError(f'{pid}, {rel}:{bisect.bisect_right(ls,m.start())}: {err}') from err
        self.link()
        return self
def local_blocks(group,w):
    return [b['id'] for b in group.get(w,()) if b['kind'] in ('solution','method')]

def link(self):
    group=collections.defaultdict(list);byid={d['id']:d for d in self.docs}
    for d in self.docs:group[d['owner_id']].append(d)
    for w,o in self.owners.items():
        own=local_blocks(group,w)
        o.update(block_ids=[b['id'] for b in group[w]],own_solution_ids=own,solution_ref=None)
        p=o['parent_id']
        if p:
            if own:sol=own; status='own'
            else:
                common=local_blocks(group,p)
                # An explicit "only work ... subparts" heading is scope, not an
                # inherited derivation for every omitted, answer-only subquestion.
                if len(common)==1 and re.fullmatch(r'下面(?:只|重点)看第.+?小问[.。]?',byid[common[0]]['text'].strip()):
                    common=[]
                if common:
                    sol=common;status='shared_parent';self.refs[w]=p;o['solution_ref']=p
                else:sol=[];status='no_original_solution'
        elif o['children']:
            involved=[b for k in [w,*o['children']] for b in group[k] if b['kind'] in ('solution','method')]
            involved.sort(key=lambda b:(b['source_ref']['spans'][0]['start'],b['ordinal']))
            sol=[b['id'] for b in involved];status=('own_and_children' if own and len(sol)>len(own) else 'children' if sol and not own else 'own' if own else 'no_original_solution')
        else:sol=own;status='own' if own else 'no_original_solution'
        o['solution_status']=status;o['solution_block_ids']=sol
        if p and own:
            # Parent's separate common lead is available as context but never labelled
            # as the child's local original or a derivation belonging to a sibling.
            o['common_context_ids']=local_blocks(group,p)
        if not any(b['kind']=='stem' for b in group[w]):self.issues.append((w,'empty_stem'))
    # Only resolve a printed cross-reference, never invent an analogous method.
    # It remains explicitly "support from another question", not this leaf's own mathematics.
    for p in [o for o in self.owners.values() if o['children']]:
        kids=p['children']; bynum={k.rsplit('-s',1)[-1]:k for k in kids}
        for n,k in enumerate(kids):
            row=self.owners[k];body=' '.join(byid[d]['text'] for d in row['own_solution_ids']).strip()
            m=re.fullmatch(r'(?:正确[.。]\s*|错误[.。]\s*)?同(?:上|[（(]\s*(\d+)\s*[)）])\s*[.。；;]?',body)
            if not m:continue
            target=bynum.get(m[1]) if m[1] else (kids[n-1] if n else None)
            if target and target!=k:
                row['explicit_solution_crossrefs']=[target]
                row['supporting_solution_ids']=list(dict.fromkeys(self.owners[target]['solution_block_ids']+
                      self.owners[target].get('supporting_solution_ids',[])))
Extraction.link=link
def atomic_file(path,data):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix(path.suffix+'.building')
    tmp.write_text(data,encoding='utf-8',newline='\n');tmp.replace(path)
def dump(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def emit(data,out):
    counts=collections.Counter(o['solution_status'] for o in data.owners.values())
    result={'schema':'source-tex-v2.1','textbook_owners':len(data.owners),'blocks':len(data.docs),'roles':dict(collections.Counter(d['kind'] for d in data.docs)),
            'source_solution_status':dict(counts),'shared_parent_refs':len(data.refs),'issues':data.issues,
            'source_sha256':data.files,'offset_convention':'Unicode code points, UTF-8 with optional BOM decoded, newlines normalized to LF; offsets are [start,end). Lines are 1-based inclusive.'}
    if (len(data.owners),len(data.files))!=(2101,75) or data.issues:raise ValueError(f'coverage gate: {result["textbook_owners"]}, {data.issues[:12]}')
    if out:
        atomic_file(out/'textbook_blocks.jsonl',''.join(dump(x)+'\n' for x in data.docs))
        atomic_file(out/'textbook_solution_refs.json',dump(data.refs))
        atomic_file(out/'textbook_owner_blocks.json',dump(data.owners))
        atomic_file(out/'textbook_aliases.json',dump(data.aliases))
        atomic_file(out/'textbook_source_manifest.json',json.dumps(result,ensure_ascii=False,indent=2))
    return result
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--build',action='store_true',help='Write isolated QA-v2 data only');ap.add_argument('--out',type=Path,default=OUT);args=ap.parse_args()
    d=Extraction().run();stats=emit(d,args.out if args.build else None)
    print(dump({k:v for k,v in stats.items() if k!='source_sha256'}))

