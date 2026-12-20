/* Grow paths from verified graph edges. Never infer a link from screen proximity. */
window.KGWalk=(()=>{
 const uniq=xs=>[...new Set(xs)];
 function walker(engine,answer){
  const cache=new Map(),seed=answer.paths.filter(p=>p.edges.length&&engine.validate(p));
  function links(id){
   if(!cache.has(id)){
    const all=engine.explore(id,answer);
    const allowed=answer.request_mode==='hint'?all.filter(x=>{
     const e=engine.edge(x.edges[0]);return e.type==='graph'||['main','prerequisites'].includes(e.role)
    }):all;
    cache.set(id,allowed)
   }
   return cache.get(id)
  }
  const isTopic=id=>!!engine.node(id)?.n;
  function append(p,step){
   if(!p)return {...step,kind:step.kind||'explored'};
   const edges=p.edges.concat(step.edges),nodes=p.nodes.concat(step.nodes[1]);
   return {id:nodes[0]+'|'+edges.join('|'),nodes,edges,directions:p.directions.concat(step.directions),
    source_ids:uniq(p.source_ids.concat(step.source_ids)),kind:'explored',cited:false};
  }
  function grow(view,width){
   const compact=width<460,depth=view.hop,extra=view.more*4;
   const pool=seed.slice().sort((a,b)=>Number(b.cited)-Number(a.cited)||(b.score||0)-(a.score||0));
   const shown=[],seen=new Set(),used=new Set(),origins=new Set();
   const cap=(compact?8:11)+Math.max(0,depth-3)*2+extra;
   const put=p=>{
    if(!p||!engine.validate(p)||p.edges.some(e=>!engine.edge(e)))return false;
    if(p.edges.every(e=>used.has(e)))return false;
    shown.push(p);p.nodes.forEach(x=>seen.add(x));p.edges.forEach(x=>used.add(x));
    return true;
   };
   let more=false;
   if(view.focus){origins.add(view.focus);seen.add(view.focus)}
   else for(const p of pool){
    const count=Math.min(p.edges.length,depth);
    const cut=count===p.edges.length?p:{...p,nodes:p.nodes.slice(0,count+1),edges:p.edges.slice(0,count),directions:p.directions.slice(0,count)};
    if(seen.size>=cap-3||(!seen.has(p.nodes[0])&&origins.size>=2+view.more)){more=true;continue}
    if(put(cut))origins.add(p.nodes[0])
   }
   // Reserve space for deeper knowledge links before introducing extra leaves.
   let frontier=shown.slice();
   for(const id of origins)frontier.push({nodes:[id],edges:[],directions:[],source_ids:[]});
   let surplus=[];
   for(let level=1;level<=depth;level++){
    const next=[],visited=new Set();
    for(const p of frontier.filter(p=>p.edges.length===level-1)){
     const last=p.nodes.at(-1);
     if(visited.has(last)||level>1&&!isTopic(last))continue;
     visited.add(last);
     const choices=links(last).filter(x=>!seen.has(x.nodes[1])&&!p.nodes.includes(x.nodes[1]));
     const graph=choices.filter(x=>isTopic(x.nodes[1])),leaves=choices.filter(x=>!isTopic(x.nodes[1]));
     const ordered=graph.slice(0,2).concat(leaves.slice(0,1),graph.slice(2),leaves.slice(1));
     for(const step of ordered){
      const candidate=append(p.edges.length?p:null,step);
      const quota=level===1?3+view.more:2+view.more;
      if(next.length>=quota||seen.size>=cap-(depth-level)){
       surplus.push(candidate);continue
      }
      if(put(candidate))next.push(candidate)
     }
    }
    frontier=frontier.filter(p=>p.edges.length>=level).concat(next)
   }
   for(const p of surplus){
    if(seen.has(p.nodes.at(-1)))continue;
    if(seen.size>=cap){more=true;break}
    put(p)
   }
   // Include true links between visible branches, but never pretend an unrelated pair is linked.
   const degree=new Map();
   for(const id of seen)if(isTopic(id)&&shown.length<cap+2){
    for(const step of links(id)){
     const peer=step.nodes[1];
     if(!isTopic(peer)||!seen.has(peer)||used.has(step.edges[0])||degree.has(peer)||degree.has(id))continue;
     if(put(step)){degree.set(id,1);degree.set(peer,1);break}
    }
   }
   return {paths:shown,more,roots:[...origins]};
  }
  return {grow,links};
 }
 // Order each depth by the location of its parent. Wrap wide layers into short rows.
 function layout(ids,roots,paths,width){
  const adj=new Map(ids.map(id=>[id,new Set()]));
  for(const p of paths)p.edges.forEach((_,i)=>{let a=p.nodes[i],b=p.nodes[i+1];adj.get(a).add(b);adj.get(b).add(a)});
  const w=Math.max(242,width),cols=Math.max(2,Math.min(6,Math.floor(w/148))),nodeWidth=Math.min(154,w/cols-22),nodeH=46;
  const pos=new Map(),depth=new Map(),levels=[];
  let queue=roots.filter(x=>adj.has(x));
  for(const k of queue)depth.set(k,0);
  while(queue.length){
   const k=queue.shift(),d=depth.get(k);(levels[d]??=[]).push(k);
   for(const v of adj.get(k))if(!depth.has(v)){depth.set(v,d+1);queue.push(v)}
  }
  let y=34;
  for(const a of levels){
   const parent=id=>[...adj.get(id)].map(k=>pos.get(k)).filter(Boolean)[0]?.x||0;
   a.sort((l,r)=>parent(l)-parent(r));
   for(let i=0;i<a.length;i+=cols){
    let row=a.slice(i,i+cols);
    row.forEach((k,j)=>pos.set(k,{x:w*(j+.5)/row.length,y}));
    y+=83;
   }
   y+=9
  }
  return {w,h:y-46,pos,nodeWidth,nodeH};
 }
 return {walker,layout};
})();
