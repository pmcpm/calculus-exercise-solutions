"""Compact, offline graph derived from the same objects as the YAML files."""
def export_graph(p, root, local, read, dump, js):
    terms=p['terms']
    nodes={k:dict(n=t['name'],c=t['chapter'],a=t['aliases'],d=t['scope'],
                  r=t['evidence'],x=t.get('related_examples',[])) for k,t in terms.items()}
    links=[[e['source'],e['target'],e['relation'],e['explanation'],e['condition'],e['id'],
            e['source_ref'],e['target_ref'],e['theme']] for e in p['intra']+p['edges']]
    for k,t in terms.items():
        for a in t.get('warns_about',[]):
            links.append([a,k,'易错警示',t['scope'],'',a+'-'+k,terms[a]['evidence'][0],t['evidence'][0],''])
    for t in p['conclusions']:
        k=t['id']
        nodes[k]=dict(n=t['name'],c=t['chapter'],a=['补充结论 '+k[5:]],d='沿连线查看这条结论的用法，下方可打开原文。',r=[k],x=[])
        for a in t['terms']+t.get('related_terms',[]):
            links.append([k,a,'补充结论','相关应用。'+terms[a]['scope'] if a in t.get('related_terms',[]) else terms[a]['scope'],'',k+'-'+a,k,terms[a]['evidence'][0],''])
    assert len({tuple(sorted(e[:2])) for e in links})==len(links)
    assert {k for e in links for k in e[:2]}==nodes.keys()
    refset={r for t in nodes.values() for r in t['r']+t['x']}|{r for e in links for r in e[6:8]}
    refs={r:[p['refs'][r]['title'],p['refs'][r]['href']] for r in sorted(refset)}
    exams={k:[p['groups'][v['collection']]+' '+v['year']+' 第 '+str(v['number'])+' 题',
              v['collection']+'.pdf#page='+str(v['page']),v['group'],v.get('alternative_terms',[]),
              v.get('reason','')] for k,v in p['byq'].items()}
    assert set(exams)=={q for ids in p['index'].values() for q in ids}
    graph=dict(N=nodes,E=links,R=refs,Q=exams,I=p['index'],C=p['chap'],
               H={t['id']:t['name'] for t in p['themes']})
    template=read(root/'scripts/graph_view.html')
    dump(local/'知识图谱.html',template.replace('/*GRAPH*/',js(graph)))
