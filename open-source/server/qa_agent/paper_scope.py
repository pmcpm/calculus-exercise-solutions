"""Resolve academic start years from exam wording and the actual archive."""
from datetime import datetime, timedelta, timezone
import re, unicodedata

def inferred_year(text, questions, collections):
    s=unicodedata.normalize('NFKC',text)
    if not collections or not re.search('考|卷|期中|期末|真题',s):return None
    if re.search(r'(?<!\d)(?:19|20)\d\d(?!\d)',s):return None
    pairs=re.findall(r'(?<![\d./])(\d{2})\s*[-~/～–—]\s*(\d{2})(?!\d)',s)
    if pairs:
        if len(pairs)!=1 or re.search('习题|第.{0,4}章',s):return None
        y,z=map(int,pairs[0])
        return 2000+y if y+1==z else None
    if re.search(r'上(?:一|个|一个)?学年|去年',s) and not re.search('前年|今年|历年|以来|前后|去年至|去年到',s):
        now=datetime.now(timezone(timedelta(hours=8)))
        return now.year-1 if '去年' in s else now.year-1-int(now.month<9)
    if not re.search(r'最新|最近(?:的)?一[套次份年]|最后一套',s) or len(collections)!=1:return None
    if re.search(r'历年|最近[二三四五六七八九十\d]|最新[二三四五六七八九十\d]|近[几二三四五六七八九十\d]年|排除|不要|不看|除了|不含',s):return None
    return max((int(str(q['year'])[:4]) for q in questions.values()
        if q.get('collection') in collections and q.get('source_type')=='past_exam'
        and re.match(r'^\d{4}',str(q.get('year')))),default=None)

def recent_topic_doc(c,query,scope,allowed,raw):
    """One representative of a verified topic, within a single unbounded paper series."""
    cols=scope.get('collections') or []
    if len(cols)!=1 or scope.get('year_start') or scope.get('year_end'):return
    if re.search(r'\d{4}|历年最早|除外|不要|不含|排除|最早|^第.{1,4}题',query):return
    def clean(x):
        return re.sub(r'[\s的求]','',x).replace('二阶','高阶').replace('可导性判定','可导性')
    q=clean(query)
    topic=re.sub('(?:高阶|一阶|三阶)导数','导',q)
    nodes=set()
    for i,v in c.n.items():
        for label in (v.get('n') or '',*(v.get('a') or [])):
            s=clean(label)
            if len(s)>=4 and (s in q or s in topic):nodes.add(i);break
    if not nodes:return
    def relevant(x):
        tags=set((x.get('main') or [])+(x.get('methods') or []))
        if not tags.intersection(nodes):return False
        if '隐函数' in query and ('高阶' in q or '二次' in q):
            return any('高阶导数' in c.n.get(t,{}).get('n','') for t in tags.union(x.get('prerequisites',[]))) or '二阶' in x.get('stem','')
        return True
    years=[str(x.get('year','')) for x in c.q.values() if x.get('collection')==cols[0]]
    if not years:return
    newest=max(years)
    docs=[k for k in allowed if c.docs[k]['kind']=='stem' and
          (x:=c.q.get(c.docs[k]['owner_id'],{})).get('collection')==cols[0] and str(x.get('year'))==newest and relevant(x)]
    if docs:return max(docs,key=lambda k:(bool(nodes.intersection(c.q[c.docs[k]["owner_id"]].get("main",[]))),raw.get(k,0),k))

