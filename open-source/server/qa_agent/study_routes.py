"""Study questions use existing textbook edges and their printed witnesses."""
from collections import defaultdict
import re
from .evidence import local_passage,source_card,unique

WHOLE=re.compile(r"全书|整[本部]?书|整套教材|全教材|整[本部]教材|跨章|(?:前面|前[几一]?[章节册]|上册|先学).{0,26}(?:后面|后[续几]?[章节]|下册|以后)")
SECTION=re.compile(r"(?<![\d.\-])(?:习题\s*)?(10|[1-9])\s*[-－–—]\s*([1-9]\d?)(?![\d.\-])")

def section_in(text,base):
    if not re.search(r"习题|具体|这节|小节|考点|复习|考什么|考哪些|(?:^|那|看|到)\s*\d+\s*[-－—–]",text):return
    if re.search(r"第\s*\d+\s*题|小问|原解|原题|解答|怎么做|解题|怎么算",text):return
    m=SECTION.search(text)
    if m:
        slug="xiti"+m[1]+"-"+m[2]
        if "section:"+slug in getattr(base,"sources",{}):return slug

def resolve(ctx,history,base):
    from .tools import _chapter_address,_direct_constraints
    text=ctx.question
    if WHOLE.search(text):
        ctx.whole=True
        ctx.chapter_address=_chapter_address(text,None,base)
        return
    section=section_in(text,base)
    chapter=_chapter_address(text,None,base)
    follow=re.search(r"这[一]?章|本章|该章|刚才那章|这[一]?节|本节|该节|这一小节|该小节",text)
    if section:
        chapter=int(section[4:].split("-")[0])
    if follow or section:
        for h in reversed(history[-6:]):
            t=h.get("question","")
            if WHOLE.search(t):break
            prev=section_in(t,base)
            old=_chapter_address(t,None,base) or (int(prev[4:].split("-")[0]) if prev else None)
            if not old:continue
            if not chapter:
                chapter=old
                if "节" in follow[0]:section=prev
            if chapter==old and not ctx.scope and not re.search(r"全部|所有|不限",text):
                ctx.scope.update(_direct_constraints(t))
            break
    if chapter:ctx.chapter_address=chapter
    ctx.section_address=section

def path(base,start,edges):
    nodes=[start];directions=[];refs=[]
    for key in edges:
        e=base.edge_map[key]
        direction=1 if e["a"]==nodes[-1] else -1 if e["b"]==nodes[-1] else 0
        if not direction:return
        peer=e["b"] if direction==1 else e["a"]
        if peer in nodes:return
        nodes.append(peer);directions.append(direction)
        refs.extend(k for k in e.get("source_ids",[]) if source_card(base,k))
    if not refs:return
    return dict(id="study:"+":".join(edges),nodes=nodes,edges=list(edges),directions=directions,
                source_ids=unique(refs),cited=False)

def response(base,paths,passages,fact):
    paths=[p for p in paths if p]
    return dict(status="ok" if passages else "no_results",paths=paths,passages=passages,
                facts=[fact] if passages else [],edge_map={key:base.edge_map[key] for p in paths for key in p["edges"]},
                sources=[source_card(base,k) for k in unique(p.source_id for p in passages)])

def overview(base):
    # Sample by mathematical theme, not by the first matching chapter. Keep source and destination names.
    families=defaultdict(list)
    for a,b,r,w,c,eid,sa,sb,*tags in base.g["E"]:
        if eid not in base.edge_map or not tags or tags[0] not in base.g["H"]:continue
        if base.n[a]["c"]>=base.n[b]["c"] or a.startswith("P") or b.startswith("P"):continue
        families[tags[0]].append((a,b,eid,sa,sb,w,c))
    routes=[];passages=[]
    for h,pool in sorted(families.items()):
        # Keep the spatial reflections, both orders of integration and the two different ds uses together.
        targets={"H08":["C0605"],"H09":["M0440","C0410"],"H10":["C0330"]}
        selected=[z for z in pool if z[0] in targets.get(h,[]) and
                  (h!="H09" or z[1]=="M0805")] or pool[:1]
        if h=="H08":selected.sort(key=lambda z:base.n[z[1]]["c"])
        lines=[];refs=[]
        for a,b,eid,sa,sb,w,c in selected[:6]:
            left,right=base.n[a],base.n[b]
            lines.append(f"第{left['c']}章{left['n']}（{base.sources[sa]['title']}）→ 第{right['c']}章{right['n']}（{base.sources[sb]['title']}）。{w} {c}")
            refs.extend([sa,sb])
            if len(lines)<=2 or h=="H09" or (h=="H08" and b in {"M0903","M0907"}):routes.append(path(base,a,[eid]))
            if sa=="xiti4-3#q-15":
                refs.insert(0,sa)
                lines.append("习题4-3第15题的原解直接用洛必达法则逐层去掉积分。按编者提示用第八章换序另解（自行推导）："
                    "分子换序得 I(x)=1/2 ∫₁ˣ (u²−x²)f(u)du，I′(x)=−x∫₁ˣ f(u)du。对 I(x)/(1−x)³ 用一次洛必达，"
                    "提出趋于 1/3 的 x/3 后，再对 ∫₁ˣ f(u)du/(x−1)² 用一次洛必达。余下 f(x)/(2(x−1)) 趋于 f′(1)/2=1/2，结果为1/6。")
        p=local_passage(base,dict(id="theme:"+h,source_id=refs[0],source_ids=refs,
            role="跨章应用与例题",kind="relation",text=base.g["H"][h]+"\n"+"\n".join(lines)),"D",order=len(passages))
        if p:passages.append(p)
    return response(base,routes,passages,dict(kind="book_overview",themes=len(passages),
        instruction="按数学联系分组，覆盖上、下册。每组指出先学什么、后面哪一步使用和实例。覆盖坐标反射与重积分及线面积分、累次积分换序后回做极限、弧长元等。不要声称列尽整书。"))

def applications(base,topic):
    # Look through prerequisite as well as method edges. A question on a neighbouring
    # concept is a candidate only; its own solution must support the use.
    choices={};first=[];routes=[];passages=[]
    def collect(node,prefix):
        for eid in base.adj.get(node,[]):
            e=base.edge_map[eid]
            if e.get("role") not in ("main","methods","prerequisites"):continue
            k=e["a"];row=base.q.get(k,{})
            if row.get("source_type")!="textbook_exercise" or not source_card(base,k):continue
            sol=row.get("solution_plain") or ""
            if not sol:continue
            stem=row.get("stem","")
            if topic=="C0330":
                match=re.search(r"弧微分|弧长|\\(?:mathrm|text)\{d\}\s*s|(?<![a-z])ds\b|圆盘半径",sol)
                if not match and prefix:continue
                if prefix and not re.search(r"弧长|微分|长度|旋转|曲线积分|质量|曲率|形心|\\mathrm\{d\}s",stem+sol[:260]):continue
            elif prefix and not any(name in sol for name in [base.n[topic]["n"],*base.n[topic].get("a",[])]):continue
            if k not in choices or len(prefix)+1<len(choices[k]):choices[k]=[*prefix,eid]
    collect(topic,[])
    for eid in base.adj.get(topic,[]):
        edge=base.edge_map[eid]
        if edge["type"]!="graph" or edge["a"]!=topic:continue
        other=edge["b"]
        if base.n[other]["c"]<base.n[topic]["c"]:continue
        first.append((eid,other))
        collect(other,[eid])
        if topic=="C0330":
            for second in base.adj.get(other,[]):
                e=base.edge_map[second]
                if e["type"]=="graph" and e["a"]==other and e["b"]=="M0823":
                    collect(e["b"],[eid,second])
    def priority(k):
        row=base.q[k];t=row["stem"]
        return (not ("旋转" in t and ("斜" in row["solution_plain"] or "直线" in t)),
                len(choices[k]),len(t),k)
    picked=[];sections=set()
    for k in sorted(choices,key=priority):
        row=base.q[k];section=row.get("section")
        if section in sections:continue
        sections.add(section);picked.append(k)
        if len(picked)>=7:break
    for k in picked:
        row=base.q[k];sol=row["solution_plain"]
        i=0
        if topic=="C0330":
            match=re.search(r"弧微分|弧长|\\mathrm\{d\}\s*s|(?<![a-z])ds\b",sol)
            if match:i=max(0,match.start()-240)
        text=row["stem"][:410]+"\n原解节选："+sol[i:i+950]
        p=local_passage(base,dict(source_id=k,kind="solution",id=k+"::application",text=text,
                            role="教材应用实例，限题干和原解节选"),"A",order=len(passages))
        if p:passages.append(p);routes.append(path(base,topic,choices[k]))
    for eid,other in first:
        e=base.edge_map[eid]
        if base.n[other]["n"].startswith("用弧长代替"):continue
        refs=e.get("source_ids",[])
        if not refs:continue
        p=local_passage(base,dict(source_id=refs[-1],source_ids=refs,id="use:"+eid,kind="relation",
            text=base.n[other]["n"]+"。"+e.get("explanation","")+" "+(e.get("condition") or "")),"D",order=len(passages))
        if p:passages.append(p);routes.append(path(base,topic,[eid]))
    for p in routes:
        if p and p["nodes"][-1] in picked:
            p["score"]=10-picked.index(p["nodes"][-1])
    return response(base,routes,passages,dict(kind="book_applications",concept=base.n[topic]["n"],
        instruction="按章节讲清在哪一步用到，覆盖不同实例。涉及斜轴时单列旋转体体积和旋转曲面面积，前者取垂足沿轴的长度，后者取母线弧长。" if topic=="C0330" else "按章说明用法及例题。"))

def add_answer_paths(run,rendered):
    b=run.base;bundle=run.bundle
    if not hasattr(b,"adj"):return
    ids=[c["id"] for c in rendered["citations"]]
    candidates=unique([*run.tools.ctx.exact_now,*ids,*[v.source_id for v in bundle.packet.values()]])
    if not candidates and not bundle.paths and getattr(b,"n",{}):
        topic=book_topic(run.tools.ctx,b)
        if topic:candidates=[topic]
    if not any(f.get("kind") in {"book_applications","book_overview","exam_coverage"} for f in bundle.facts):
        for k in candidates[:9]:
            if any(k in item.get("nodes",[]) for item in bundle.paths):continue
            links=[]
            for eid in b.adj.get(k,[]):
                edge=b.edge_map[eid]
                if bundle.mode=="hint" and edge.get("role") not in ("main","prerequisites"):continue
                peer=edge["b"] if edge["a"]==k else edge["a"]
                if peer in b.q and peer not in candidates:continue
                if edge["type"]=="ref":continue
                links.append((peer not in candidates,edge.get("role")!="main",eid))
            for _,_,eid in sorted(links)[:2]:
                p=path(b,k,[eid])
                if p:bundle.paths.append(p);bundle.edges[eid]=b.edge_map[eid]
    for p in bundle.paths:
        p["cited"]=bool(set(p["source_ids"])&set(ids))

def supplements(tools,chapter):
    from .tools import _archive_match
    b=tools.base;scope=tools.ctx.scope
    # Group related supplements by topic. An example of a topic does not establish
    # that the original solution used a particular shortcut from a supplement.
    groups=defaultdict(list)
    for edge in b.g["E"]:
        a,z=edge[:2]
        if a.startswith("supp-") and b.n[a]["c"]==chapter and b.n[z]["c"]==chapter:
            groups[z].append((a,edge[5]))
    candidates=[]
    for z,items in groups.items():
        keys=[k for k,r in b.q.items() if z in r.get("main",[])+r.get("methods",[]) and _archive_match(b,k,scope)]
        if not keys:continue
        keys.sort(key=lambda k:("证明" not in b.q[k]["stem"],not b.q[k].get("solution_excerpt"),k))
        candidates.append((len(keys),z,items,keys))
    passages=[];routes=[];topics=[]
    # Include the best-supported topic of each major section before near-duplicates.
    seen=set()
    def section(z):
        return next((b.q[x].get("section") for x in b.n[z].get("r",[]) if x in b.q),z)
    chosen=[]
    for item in sorted(candidates,reverse=True):
        _,z,items,keys=item
        if section(z) in seen:continue
        seen.add(section(z));chosen.append(item)
    for count,z,items,keys in chosen[:6]:
        key=keys[0];row=b.q[key]
        ids=[k for k,_ in items]
        names=[k.replace("supp-","补充结论 ")+ " "+b.n[k]["n"] for k in ids]
        topics.append(dict(topic=b.n[z]["n"],supplements=names,related_problems=count,
                           papers=len({b.q[k]["exam_id"] for k in keys}),example=key))
        for k,eid in items:
            routes.append(path(b,k,[eid]))
        text="、".join(names)+"。相关考点："+b.n[z]["n"]+"。"+b.n[z]["d"]
        passages.append(local_passage(b,dict(id="study:"+z,kind="relation",source_id=ids[0],source_ids=ids,
            text=text),"D",order=len(topics)))
        passages.append(local_passage(b,dict(id=key+"::study:"+z,kind="stem",source_id=key,
            text=row["stem"][:520]+"\n原解节选："+(row.get("solution_excerpt") or "")[:520]),"C",order=len(topics)))
        for eid in b.adj[key]:
            if b.edge_map[eid]["b"]==z:
                routes.append(path(b,key,[eid]));break
    return response(b,routes,[x for x in passages if x],dict(kind="chapter_supplements",chapter=chapter,
        scope=scope,topics=topics,instruction="建议优先看哪些补充结论，为什么，真题怎么考。次数仅指相关考点，不能当作使用某个具体技巧的次数，不把同组所有结论都说成常考。"))

def book_topic(ctx,b):
    matches=[(len(name),k) for k,v in b.n.items() for name in [v["n"],*v.get("a",[])]
             if len(name)>=3 and name in ctx.question]
    return max(matches)[1] if matches else next((k for k in ctx.exact_now if k in b.n),None)
