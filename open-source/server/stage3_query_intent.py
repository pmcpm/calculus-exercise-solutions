"""Local multi-label query intent, validated textbook/exam focus, and explicit archive filters."""
from __future__ import annotations

import re
from collections.abc import Mapping
from .stage3_math import formulas, TEX
from .stage3_index import uniq
from .stage3_retrieval import unpad, norm

VERSION="v9-local-intent-1"
FREQ=re.compile(r"考频|考查频率|考试频率|出题频率|考了几[次道题套份]|考几[次道题套份]|有几[道套份](?:真题|原卷|卷子)|(?:真题|考试|期[中末]).{0,10}有几[道次套份]|出场(?:次数|频率)|多少(?:次|题|套|份)|(?:考|出|出现)过(?:几|多少|没|吗|没有)|(?:近|历|往)年.{0,12}(?:常考|考过|高频|出现)|高频考点|常考(?:吗|么|不)|考[得的]?(?:多|少)(?:不(?:多|少))?|出得(?:多|少)|(?:真题|考试|原卷).{0,12}(?:占比|频率|覆盖|出现状况)|有多常考")
ARCHIVE=re.compile(r"真题|原卷|试卷|历年|考试|期中|期末|卷[子中次]|真卷")
LOOK=re.compile(r"(?:查|找|翻|列|挑|有|给|哪(?:[一两几]?[年套份道题]|些)|对应|见过|考过).{0,11}(?:真题|原卷|试卷|考试题|卷次|往年题)|(?:真题|原卷|历年|试卷).{0,16}(?:查找|查一|题单|题号|例子|哪[一年几套些道]|对应|列出|有(?:哪些|没有)|能找到)|考过(?:哪些|哪[一几]?[年套题]|的题)|哪(?:[一几]?[年套份]).{0,10}(?:考|出)过")
HINT=re.compile(r"别剧透|不剧透|不要剧透|(?:只|仅)(?:想|要|想要|给我?|需|需要)?(?:一个|一点|一步|开头|第一步)?\s*(?:提示|思路)|开头给(?:个|一句)?提示|先给(?:我)?(?:一个|一点|一步)?提示|(?:别|不要|别直接|不要直接)(?:告诉我|给出?|公布|说出?|写出?|透露|报|算出?)\s*(?:最终的?|正确的?|具体的?)?(?:答案|结果|选项|最[大小][点值])|不(?:必|要|用)(?:直接)?(?:算出|给出|告诉我)(?:最终)?(?:答案|结果|选项)")
EXPLAIN=re.compile(r"讲解|解释|什么意思|为什么|怎么(?:理解|想|证明|算|做|变|凑|看|换)|如何|哪里|这一步|哪一步|哪一项")
ALTERNATIVE=re.compile(r"还有(?:别|其他|另一|没有别).*?(?:法|路)|另解|另一(?:种|个)(?:解法|方法|做法)|其他(?:方法|解法)|法[一二三四五六七八九十\d]|第[一二三四五六七八九十\d]种(?:解法|方法)|不(?:用|借助).{0,18}(?:还能|能不能|怎么|可以)|先.+?再.+?")
EXAMPLE=re.compile(r"举(?:个|一[个道]|两个|例)|例[题子]|同(?:类|样|型).{0,10}题|对应(?:哪[个道]|的?)题|再找一道|换一个例")
DEFINITION=re.compile(r"是什么|叫(?:做|作)什么|定义|怎么定义|定理(?:的)?内容|说法|说的是什么")
CONDITION=re.compile(r"条?条件|适用(?:范围|条件)?|可以用|何时|什么时候|可不可以|能否(?:用|使)|成立(?:吗|么)|什么时候")
PITFALL=re.compile(r"易错|陷阱|误区|错(?:在哪|了|误|解)|哪里错|为什么不能|会不会错|常犯|遗漏|少了(?:个|一)|易漏|小心|反例")
COMPARE=re.compile(r"区别|异同|比较|区别|联系|对比|相比|一回事|一[不]?样|分别(?:干嘛|讲讲|解释|看|给|怎么|有)|相同|有啥不同")
ANAPHOR=re.compile(r"(?:这个|这类|这种|这道|该|此|同类|那么这|那种|那类|刚才那|上一(?:条|轮|问)的?)(?:题(?:型|目)?|做法|方法|知识点|概念|定理|例|步|式子)|(?:刚才|方才|上面|前面|你刚说的|上(?:一|轮|条|问)|这(?:一|个)步|这条式(?:子)?|这个式子|那(?:一|个)步|这(?:种|类)(?:复合|组合)?题(?:式|型))|它(?:还是|呢|又|的|为什么|为何|怎么|也|会|考|出过|在.{0,8}(?:真题|考试|试卷))|(?:它|这个|那个|这样)(?:呢|？|\?|(?:考试|真题|期[末中])\s*(?:考|出)|考[得的]?|(?:会|要)(?:常)?考)")
EXAM_REFERENCE=re.compile(r"(?:[这那](?:样|类|种)|同(?:样|型|类)|类似|相似)(?:的)?(?:题(?:型|目)?(?:的)?)?\s*(?:(?:A[ -]*(?:II|2|I|1)|高(?:等)?数(?:学)?|往年|历年|近年|上次|期末|期中|考试|历届)\s*){0,5}(?:真题|试题|原卷|试卷)|(?:[这那](?:样|类|种)|同(?:样|型|类)|类似|相似)(?:的)?(?:题(?:型|目)?|方程).{0,12}(?:真题|期[中末]题|试卷)",re.I)
EXAM_EXAMPLE_ASK=re.compile(r"(?:给|找|列|看|来|有|练).{0,23}(?:真题|期[中末]试题|原卷|原试卷)|(?:真题|期[中末]试题).{0,8}(?:有哪些|有没有|哪几道|哪几题)")
REPLACED_REFERENCE=re.compile(r"(?:不要|不想|别找|别给|别看|不找|不看|排除|换掉)(?:再)?(?:要|看|找|练|做|这次)?\s*(?:[这那](?:样|类|种)|同(?:型|类))(?:的)?(?:题|方程|期[中末]|真题)|(?:换|改)查(?:个|一个|别的|另一种)(?:题型|知识点)")
ONLY_SCOPE=re.compile(r"^(?:那|如果|再|继续|只|仅|按|限定|改成|换成|想看|看看|只看|只算|那只看|再看|那期末|期末|期中|这[个些]年份|这一类试卷).{0,40}(?:期中|期末|学年|近.{1,4}年|卷|选择|填空|AII|AI).{0,12}$",re.I)
METHOD_WORD=re.compile(r"方法|做法|策略|套路|公式|定理|这个点|知识点|换序法")
COMBINATION=re.compile(r"先.{1,30}(?:然后|再|随后|后).{0,35}(?:求|算|用|证|判|取|比较|判断)|(?:两步|整套|这种题型|题干形态|带极限的|复合题式|连在一起|两个步骤|先后顺序|叠加).*(?:考|真题)|(?:原题|复合题式|两个步骤|都用上).{0,16}(?:原样|同样|同类|一起|同一道)")
TYPE_ONLY=re.compile(r"只(?:想|要)?(?:看|算|问|查|统计)(?:一下)?(?:这[个种类道]|同一类|原题的)?(?:题型|方程|同型)|不(?:问|管|统计)(?:用什么|哪种)?(?:方法|解法)|题型(?:而不是|不论).{0,6}(?:方法|解法)")
METHOD_LENS=re.compile(r"单(?:独)?(?:查|看|统计).{0,12}(?:解法|方法|原解|法)|只(?:查|算|问|看|统计).{0,12}(?:解法|方法|原解|法)|(?:方法|解法|法)(?:本身|作答是否要求|是否规定)|是否(?:必须|限定|指定|要求)(?:使用|用)|(?:明确|必须|规定|指定).{0,8}(?:使用|采用|用)")
DIRECT_ONLY=re.compile(r"(?:只|单|单独|就|只看|只算|仅看|仅统计)(?:看|统计|查|用|讲)?(?:这个|这种|这类|这条|这项)?.{0,7}(?:方法|做法|公式|定理|主题)|直接(?:考查|考察|作主考点)|只看主考点")
COMBO_ONLY=re.compile(r"(?:只|仅)(?:看|算|统计|查)?.{0,14}(?:复合|组合|这个题型|这样考|原样|先.+?再)")
GENERIC_NAMES={"第一","第二","一类","二类","极限","积分","中值","换元","一型","二型","曲面","曲线"}
OUTSIDE=re.compile(r"考研|研究生入学|全国统考|高考|专升本|自考|(?<!高)数[一二三](?=的?(?:真题|考研|统考))|数学[一二三](?!重|型|学)|考博|国外|外校|其他学校|(?:北京|清华|复旦|浙江|武汉|南京|中山|南开|天津|厦门|山东|四川|湖南|重庆|同济|东南|华中科技|中国人民|北京科技|北京理工|哈尔滨工业|上海交通|西安交通|中国科学院|北京航空航天)[\u4e00-\u9fff]{0,7}大学|(?:北大|清华|北科大|北理工|北航|上交大|浙大|复旦|南大|武大|人大|哈工大)(?=[^a-z]{0,8}(?:真题|期中|期末|试卷|历年|考|的))")
COURSE=re.compile(r"(?<![A-Za-z])A[ 　-]*(II|2|I|1)(?![A-Za-z])|高(?:等)?数(?:学)?\s*([一二12])(?:级|课程|[（( ]|期[中末]|$)",re.I)
YEAR=re.compile(r"(?<!\d)(19\d{2}|20\d{2})\s*(?:年?\s*(?:[-—~～至到])\s*(19\d{2}|20\d{2})\s*年?)?(?!\d)")
NEGATIVE_EXAM=re.compile(r"(?:别|不必|无需|不用|先不|不要|不想|不)(?:再)?\s*(?:查|算|统计|讲|说|看|找|给|要|报)?\s*(?:真题(?:的)?(?:考频|频率)|考试频率|出题频率|考频|次数|频率|真题|原卷)[^，。；！？,;]*")
YEAR_RECENT=re.compile(r"(?:最)?近\s*([一二两三四五六七八九十\d]+)(?:个)?\s*(?:学年|年)")
SINGLE_GOALS={
 "limit":re.compile(r"(?:求|算|计算|取|判(?:断)?)\s*(?:两侧|单侧|原式|这个|该)?\s*极限|极限题|变限积分.{0,10}极限|求极限的题|再.{0,9}极限"),
 "differentiate":re.compile(r"(?:求导|微分|求导数|导数题)"),
 "prove":re.compile(r"证明|求证|证出|证毕")
}

def _small_num(s):
    d="零一二三四五六七八九"
    if s.isdigit():return int(s)
    if s=="两":return 2
    if "十" in s:
        a,b=s.split("十",1)
        return (d.find(a) if a else 1)*10+(d.find(b) if b else 0)
    return d.find(s)

def _topic_norm(text):
    text=norm(text)
    text=re.sub(r"(?:交(?:换|调)|调换|改(?:变|写)|换)((?:二重|三重|多重)积分)(?:的)?(?:次序|顺序)",r"\1交换积分次序",text)
    text=re.sub(r"(?:交(?:换|调)|调换|改(?:变|写)|换)(?:积分)?(?:的)?(?:次序|顺序)|积分换序|换序","交换积分次序",text)
    text=text.replace("二重交换积分次序","二重积分交换积分次序").replace("三重交换积分次序","三重积分交换积分次序")
    text=re.sub(r"求(?:一阶)?导数|求导", "导数",text)
    return unpad(text.replace("的",""))

def _select_terms(retriever,query):
    clean=_topic_norm(TEX.sub(" ",query))
    syn=set(_topic_norm(x) for x in retriever._synonyms(query)) if hasattr(retriever,"_synonyms") else set()
    out=[]
    for k,n in retriever.n.items():
        if k.startswith("supp-") and not (n["n"] in query or k in query):continue
        variants=[]
        for name in [n["n"],*n.get("a",[])]:
            v=_topic_norm(name)
            if len(v)>=2 and v not in GENERIC_NAMES:variants.append((v,0))
            if len(v)>=5 and v.endswith("法"):variants.append((v[:-1],-.35))
            if len(v)>=5 and v.endswith("法则"):variants.append((v[:-2],-.35))
            if len(v)>=6 and v.endswith("换元"):variants.append((v[:-2],-.4))
        for v,bonus in variants:
            pos=clean.find(v)
            if pos>=0:out.append((len(v)+bonus,pos,pos+len(v),k,"explicit_term_name"))
            elif v in syn:out.append((len(v)-.3,-1,-1,k,"controlled_synonym"))
    chosen=[];used=set()
    for score,a,b,k,basis in sorted(out,key=lambda x:(-x[0],x[1],x[3])):
        if k in used:continue
        if a>=0 and any(x>=0 and (a>=x and b<=y or max(a,x)<min(b,y) and max(b,y)-min(a,x)<=max(b-a,y-x)+1) for _,x,y,_,_ in chosen):continue
        used.add(k);chosen.append((score,a,b,k,basis))
    chosen.sort(key=lambda x:(x[1] if x[1]>=0 else len(clean)+1,-x[0],x[3]))
    if chosen:return [(k,b) for _,_,_,k,b in chosen][:5]
    if len(clean)>=5 and re.search(r"交换积分次序|绘制积分域",clean):
        words="交换积分次序"
        return [(k,"ambiguous_family") for k,n in retriever.n.items()
                if words in _topic_norm(n["n"]) and k.startswith("M")][:5]
    return []

def _filter_spec(text):
    filters={}
    text=TEX.sub(" ",text)
    courses=[];terms=[];ex_courses=[];ex_terms=[]
    def negative(pos):
        return bool(re.search(r"(?:不(?:看|算|含|包括|要|统计|查)|去掉|排除|除(?:去)?)\s*$",text[max(0,pos-10):pos]))
    for m in COURSE.finditer(text):
        v=m[1] or m[2]
        k="aii" if v.upper() in {"II","2","二"} else "ai"
        (ex_courses if negative(m.start()) else courses).append(k)
    for m in re.finditer(r"期中|期末",text):
        key="midterm" if m[0]=="期中" else "final"
        (ex_terms if negative(m.start()) else terms).append(key)
    collections=[c+"_"+t for c in ("ai","aii") for t in ("midterm","final") if
        (not courses or c in courses) and c not in ex_courses and (not terms or t in terms) and t not in ex_terms]
    if courses or terms or ex_courses or ex_terms:filters["collections"]=collections
    if courses or ex_courses:filters["course_filter"]=[c for c in ("ai","aii") if (not courses or c in courses) and c not in ex_courses]
    if terms or ex_terms:filters["term_filter"]=[t for t in ("midterm","final") if (not terms or t in terms) and t not in ex_terms]
    start_end=sorted({int(y) for m in YEAR.finditer(text) for y in m.groups() if y})
    if start_end:
        if len(start_end)==2 and start_end[1]==start_end[0]+1 and re.search(r"\d\s*[-—~～]\s*\d",text):
            filters["y_start"]=filters["y_end"]=start_end[0]
            filters["year_interpretation"]="academic_year"
        elif len(start_end)>=2:
            filters["y_start"],filters["y_end"]=start_end[0],start_end[-1]
            filters["year_interpretation"]="academic_start_in_range"
        else:
            year=start_end[0]
            if re.search(r"以前|之前|往前|不晚于|最晚|及以前",text):
                filters["y_end"]=year-(1 if re.search(r"严格早于|不含",text) else 0)
            elif re.search(r"以后|之后|起|不早于|及之后",text):
                filters["y_start"]=year+(1 if re.search(r"严格晚于|不含",text) else 0)
            else:filters["y_start"]=filters["y_end"]=year
            filters["year_interpretation"]="academic_start_year"
    if not start_end and (rel:=re.search(r"今年|去年|前年|明年|本学期|这学期|上学期|下学期",text)):
        filters["relative_calendar_word"]=rel[0]
    if not start_end and re.search(r"近几年|最近几年|近些年|近些学年",text):filters["last_years"]=5
    if m:=YEAR_RECENT.search(text):
        y=_small_num(m[1])
        if 1<=y<=30:filters["last_years"]=y
    if re.search(r"(?:最新|最近的)(?:一套|一份|一届|学年|年份|试卷)",text):filters["last_years"]=1
    if re.search(r"排除.{0,5}竞赛|不(?:算|含|要|包括).{0,4}竞赛|不看合并卷",text):filters["competition"]="exclude_combined"
    elif re.search(r"竞赛合并卷|合并卷|竞赛(?:试卷|原卷)",text):filters["competition"]="only_combined"
    kinds=[]
    for m in re.finditer(r"选择题|填空题|证明题|计算题|解答题|客观题|判断题",text):
        fields={"选择题":["choice"],"填空题":["fill"],"证明题":["proof"],"计算题":["calc","calculation","compute"],
                "解答题":["proof","calc","calculation","compute","comprehensive","solution","unknown"],"客观题":["choice","fill","judgment"],
                "判断题":["judgment"]}[m[0]]
        if not negative(m.start()):kinds.extend(fields)
    if kinds:filters["question_types"]=uniq(kinds)
    return filters

def _merge_followup_scope(previous,explicit,query):
    old=dict(previous or {})
    if re.search(r"全(?:库|档案|范围)|所有(?:收录的)?试卷|不限(?:学年|考次|卷型|课程)",query):old={}
    keep={}
    for key in ("competition","question_types"):
        if key in explicit:keep[key]=explicit[key]
        elif key in old:keep[key]=old[key]
    year_fields={"y_start","y_end","last_years","year_interpretation"}
    keep.update({k:v for k,v in (explicit if year_fields&explicit.keys() else old).items() if k in year_fields})
    courses=explicit.get("course_filter")
    terms=explicit.get("term_filter")
    old_coll=old.get("collections")
    if courses is None:courses=old.get("course_filter")
    if terms is None:terms=old.get("term_filter")
    if courses is None and isinstance(old_coll,list):courses=uniq(k.split("_")[0] for k in old_coll if k in {"ai_midterm","ai_final","aii_midterm","aii_final"})
    if terms is None and isinstance(old_coll,list):terms=uniq(k.split("_")[1] for k in old_coll if k in {"ai_midterm","ai_final","aii_midterm","aii_final"})
    if courses is not None or terms is not None:
        if courses is not None:keep["course_filter"]=courses
        if terms is not None:keep["term_filter"]=terms
        keep["collections"]=[c+"_"+t for c in ("ai","aii") for t in ("midterm","final") if (courses is None or c in courses) and (terms is None or t in terms)]
    return keep

def _scope_only(q,filters):
    if filters.get("relative_calendar_word") and re.fullmatch(r"(?:那|再|只(?:看|算)?|仅)?\s*(?:今年|去年|前年|明年|本学期|这学期|上学期|下学期)\s*(?:A[II12]+\s*)?(?:期中|期末)?(?:呢|吗|的呢)?[？?。]?",q,re.I):
        return True
    return bool(filters and (ONLY_SCOPE.search(q) or re.fullmatch(r"(?:那|再|继续|现在|另外)?(?:只(?:看|算)?|仅|换成|改成|按|看看)?\s*(?:A[II12]+)?\s*(?:期中|期末|最近[一二两三四五六七八九十\d]+年|近[一二两三四五六七八九十\d]+年|20\d{2}(?:-\d{4})?学年|选择题|填空题|今年|去年|前年|明年|本学期|这学期|上学期|下学期)(?:呢|吗|的呢|的)?[？?。]?",q,re.I)))

def _goals(text,qsource=None):
    tags=[name for name,regex in SINGLE_GOALS.items() if regex.search(text)]
    if qsource:
        exact_source=qsource.get("tex") or qsource.get("stem") or ""
        if any("lim" in x for x in formulas(exact_source,cap=28)) and "limit" not in tags:tags.append("limit")
    return uniq(tags)

def _recover_focus(retriever,previous):
    if not isinstance(previous,Mapping):return None
    if "focus" in previous and isinstance(previous["focus"],Mapping):
        previous={**previous["focus"],"last_intent":previous.get("kind") or previous.get("last_intent")}
    k=previous.get("method_id"); s=previous.get("source_id")
    if not isinstance(k,str) or k not in retriever.n:k=None
    if not isinstance(s,str) or not retriever.valid(s):s=None
    if not (k or s):return None
    raw_goal=previous.get("process_tags") or []
    goals=[x for x in raw_goal if isinstance(x,str) and x in SINGLE_GOALS] if isinstance(raw_goal,(tuple,list)) else []
    src=retriever.q.get(s,{})
    return {"source_id":s,"method_id":k,"method_title":retriever.n[k]["n"] if k else None,
            "source_basis":"prior_verified_focus","process_tags":uniq([*goals,*_goals("",src)]),
            "last_intent":previous.get("last_intent"),"original_is_distinct":bool(previous.get("original_is_distinct"))}

def _focus(e,qid=None,term=None,basis=None,goals=(),kind=None):
    return {"source_id":qid,"method_id":term,
            "method_title":e.n[term]["n"] if term in e.n else None,"source_basis":basis,
            "process_tags":uniq(goals),"last_intent":kind}

def _question_terms(e,qid):
    x=e.q.get(qid)
    if not x:return []
    # Keep the narrower annotated main topic; a method used incidentally is not the same topic.
    return uniq(x.get("main",[]) or x.get("methods",[]) or x.get("inferred_methods",[]))

def _labels(q,model_mode):
    labels=[]
    if HINT.search(q) or model_mode=="hint":labels.append("hint")
    if EXPLAIN.search(q) or model_mode=="explain":labels.append("explanation")
    if ALTERNATIVE.search(q):labels.append("alternative_solution")
    if EXAMPLE.search(q):labels.append("example")
    positive=NEGATIVE_EXAM.sub("",q)
    if FREQ.search(positive) and (ARCHIVE.search(positive) or re.search(r"考|卷|出场",positive)):labels.append("exam_frequency")
    if LOOK.search(positive):labels.append("exam_lookup")
    if DEFINITION.search(q):labels.append("definition")
    if CONDITION.search(q):labels.append("conditions")
    if PITFALL.search(q):labels.append("pitfalls")
    if COMPARE.search(q) or model_mode=="compare":labels.append("comparison")
    return labels or ["explanation"]

def resolve_intent(question, *, ids=(), selected_text="", prior_focus=None, retriever, mode="answer"):
    """No remote classification; all named entities & scopes are validated against the live project."""
    e=retriever
    query=norm(question).strip()[:1500]; selected=norm(selected_text).strip()[:650]
    explicit,unknown,rest=e.exact_ids(query)
    current=uniq(k for k in ids or () if isinstance(k,str) and e.valid(k))[:4]
    primary=[k for k in explicit if k in e.q]; noun_ids=[k for k in explicit if k in e.n]
    anchored=uniq([*primary,*[k for k in current if k in e.q]])[:4]
    sid=anchored[0] if len(anchored)==1 else None
    prior=_recover_focus(e,prior_focus)
    tags=_labels(query,mode)
    has_exam=any(t in tags for t in ("exam_frequency","exam_lookup"))
    family_only=bool(TYPE_ONLY.search(query));method_only=bool(DIRECT_ONLY.search(query) or METHOD_LENS.search(query))
    archive_follow=bool(prior and prior.get("last_intent") in {"exam_frequency","exam_lookup"})
    refer_exam=bool(ARCHIVE.search(query) and EXAM_REFERENCE.search(query) and not REPLACED_REFERENCE.search(query))
    if not has_exam and refer_exam and EXAM_EXAMPLE_ASK.search(query) and not NEGATIVE_EXAM.search(query):
        tags.append("exam_lookup");has_exam=True
    if not has_exam and not NEGATIVE_EXAM.search(query) and (
            (archive_follow and (family_only or method_only)) or
            (ARCHIVE.search(query) and method_only and re.search(r"限定|指定|规定|要求|必须|使用",query))):
        tags.append("exam_frequency");has_exam=True
    exact_exam=[k for k in primary if e.q[k].get("source_type")=="past_exam"]
    positive=NEGATIVE_EXAM.sub("",rest or query)
    exact_lookup=bool(exact_exam and re.search(r"原卷|原题|题干|哪一?页|页码|链接|打开|查找|找出",positive)
                      and not EXPLAIN.search(positive) and not FREQ.search(positive)
                      and not re.search(r"同类|类似|其他试卷|哪[一几]年也",positive))
    if exact_lookup:
        if "exam_lookup" not in tags:tags.append("exam_lookup")
        has_exam=True
    question_detail=bool(anchored and any(e.q[k].get("source_type")=="past_exam" for k in anchored)
                         and EXPLAIN.search(rest) and not FREQ.search(query) and not re.search(r"同类|类似|例[题子]|哪[一几]?[年套]",rest))
    filters=_filter_spec(query)
    vague_follow=bool(prior and prior.get("last_intent") in {"exam_frequency","exam_lookup"} and _scope_only(query,filters) and not NEGATIVE_EXAM.search(query))
    if vague_follow and not has_exam:tags.append("exam_frequency");has_exam=True
    explicit_terms=[(k,"explicit_term_id") for k in noun_ids]
    terms=explicit_terms+[(k,b) for k,b in _select_terms(e,rest or query) if k not in noun_ids]
    if not terms and selected and not anchored:
        terms=[(k,"selected_text") for k,b in _select_terms(e,selected) if b!="ambiguous_family"]
    terms=terms or [(k,"selected_term_id") for k in current if k in e.n]
    compare=bool("comparison" in tags or re.search(r"分别|各自|都(?:有|考|找)",query))
    anaphor=bool((ANAPHOR.search(query) and not REPLACED_REFERENCE.search(query)) or vague_follow
                 or (archive_follow and family_only) or (has_exam and refer_exam))
    used_prior=False
    if prior and anaphor and not primary and not current:
        if family_only and has_exam and prior.get("source_id") in e.q:
            sid=prior["source_id"];anchored=[sid];used_prior=True
            pm=prior.get("method_id")
            terms=[(pm,"prior_verified_focus")] if pm else []
        elif not terms or all(a[1]=="ambiguous_family" for a in terms):
            pm=prior.get("method_id")
            if pm and (not terms or any(k==pm for k,_ in terms)):
                terms=[(pm,"prior_verified_focus")];used_prior=True
                sid=prior.get("source_id")
                if sid and sid in e.q:anchored=[sid]
        elif len(terms)==1 and terms[0][0]==prior.get("method_id") and re.search(r"(?:这种|这类|刚才|那个|上一)",query):
            used_prior=True;sid=prior.get("source_id")
    if has_exam and method_only and not sid and not primary and not current and archive_follow and prior:
        pm=prior.get("method_id")
        if pm and len(terms)==1 and terms[0][0]==pm and prior.get("source_id") in e.q:
            sid=prior["source_id"];anchored=[sid];used_prior=True
    if has_exam and family_only and sid and not used_prior:
        owned=[k for k in e.q[sid].get("main",[]) if k in e.n]
        if len(owned)==1:terms=[(owned[0],"question_main_role")]
    if not terms and sid:
        # If the author suggested several methods, only the signed focus makes "this method" unambiguous.
        terms=[(k,"question_main_role") for k in _question_terms(e,sid)]
    if has_exam and (vague_follow or used_prior) and isinstance(prior_focus,Mapping):
        prior_filters=prior_focus.get("filters")
        if not isinstance(prior_filters,Mapping) and isinstance(prior_focus.get("focus"),Mapping):prior_filters=prior_focus["focus"].get("filters")
        if isinstance(prior_filters,Mapping):filters=_merge_followup_scope(prior_filters,filters,query)
    focus_source=e.q.get(sid,{})
    process=uniq([*_goals(query,focus_source if (anaphor or COMBINATION.search(query)) else None),
                  *((prior.get("process_tags") or []) if used_prior else [])])
    structure=bool(COMBINATION.search(query) or re.search(r"这种(?:题|套路)|同类题|这道的题型|完全一样",query) and process)
    scope="combined" if COMBO_ONLY.search(query) and (not family_only or process) else "direct" if method_only else (
        "both" if structure or bool(process and has_exam and (used_prior or anaphor) and not DIRECT_ONLY.search(query)) else "direct")
    kind="exam_frequency" if has_exam and not question_detail else "answer"
    preferred="hint" if "hint" in tags else "compare" if "comparison" in tags and mode=="answer" else mode
    if preferred not in {"answer","hint","compare","explain"}:preferred="answer"
    targets=[_focus(e,sid,k,b,process,("exam_lookup" if "exam_lookup" in tags and "exam_frequency" not in tags else kind))
             for k,b in terms]
    target=targets[0] if targets else _focus(e,sid,None,"explicit_question" if sid else None,process,kind)
    warning=None;pending=[]
    target["filters"]=filters
    lens="method"
    if has_exam and sid:
        lens="problem_type" if family_only else "method" if method_only else "both"
    if kind=="exam_frequency":
        if OUTSIDE.search(query):warning="这次要查的范围不在本地真题库的明确标签中。可以按本地 AI/AII 期中、期末试卷查，但不能把样本当成考研或其他院校的考频。"
        elif unknown and not explicit:warning="没能定位你给的题号；可以告诉我是哪个知识点，或者给出完整的课程、学年和题号。"
        elif filters.get("relative_calendar_word") or (re.search(r"今年|去年|前年|明年|本学期|这学期|上学期|下学期",query) and not YEAR.search(query)):
            warning="真题档案按学年收录，只有学年没有公历考试日期。你说的是哪个学年？比如 2024–2025 或 2025–2026。"
        elif not targets and not exact_lookup:warning="你想查的是哪个知识点或哪个题型？给我一个术语，或者从教材题里发起追问。"
        elif len(targets)>1 and not exact_lookup and (not compare or any(t["source_basis"]=="ambiguous_family" for t in targets)):
            pending=[{"id":t["method_id"],"label":t["method_title"]} for t in targets[:4]]
            warning="这句话可能指不止一种方法。你是要查："+ "、".join(x["label"] for x in pending)+"，还是按它们分别统计？"
        elif scope=="combined" and (not process or len(targets)>1):
            warning="你说的复合题式具体是哪两个步骤？知道先做什么、再做什么后，才能与仅考其中一种方法分开统计。"
    elif unknown and not explicit:
        warning="没能定位你给的题号。请核对章、节及小问，或从原题页点「问这题」。"
    elif anaphor and not (current or prior or anchored or targets or selected) and len(unpad(query))<=15:
        warning="这里的「它」或「这一步」指哪道题、哪个式子？补上题号或上一行就能接着讲。"
    return {"kind":"clarify" if warning else kind,"tags":tags,"intent_tags":tags,"mode":preferred,
            "focus":target,"targets":targets[:3],"scope":scope,"filters":filters,"clarification":warning,
            "choices":pending,"needs_clarification":bool(warning),"unresolved":unknown,"context_ids":anchored,
            "used_prior_focus":used_prior,"lookup_ids":exact_exam if exact_lookup else [],"frequency_lens":lens,"version":VERSION}

def plan_intent(retriever,question,context=None,history=None):
    ctx=dict(context or {})
    prev=ctx.get("prior_focus") or (history[-1] if isinstance(history,(tuple,list)) and history else None)
    return resolve_intent(question,ids=ctx.get("ids",()),selected_text=ctx.get("selected_text") or ctx.get("text",""),
                          prior_focus=prev,retriever=retriever,mode=ctx.get("mode","answer"))

