/* Shared private knowledge reader. Curated packets are data, never HTML or generated on click. */
(()=>{'use strict';
const node=(tag,txt,cls)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(txt!=null)x.textContent=txt;return x};
const text=(s,n=8000)=>typeof s==='string'&&s.length<=n?s.trim():'';
const list=x=>Array.isArray(x)?x:[];
function rich(tag,s,cl){const x=node(tag,null,cl);if(window.KGMath)window.KGMath.fill(x,s);else x.textContent=s.replace(/\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$[^$\r\n]+\$/g,'［公式见原文］');return x}
function localHref(raw,original=false){
 if(typeof raw!=='string'||raw.length>255)return '';
 const h=raw.replace(/^\/kg\/local\/stage2\//,'').replace(/^\/kg\/local\/(study|pdf)\//,'../$1/');
 const m=/^(?:reader\/)?((?:xiti(?:10|[1-9])-\d{1,2}|zongxiti(?:10|[1-9])|index|conclusions|preface-v[12])\.html)(#[\w-]{1,110})?$/.exec(h);
 if(m)return (original?'../../../':'reader/')+m[1]+(m[2]||'');
 return /^\.\.\/(?:study|pdf)\/a(?:i|ii)_(?:midterm|final)\.pdf#page=[1-9]\d{0,3}$/i.test(h)?h:'';
}
function anchors(o){
 const m=new Map();
 function put(row,id){if(window.GSQBookTopics?.filtered(o.id,id)||window.GSQExamTopics?.filtered(o.id,id))return;const href=localHref(row?.href,o.original),caption=text(row?.title||row?.label,240);if(!id||!href||!caption)return;const prev=m.get(id);if(prev&&prev.href!==href)return;m.set(id,{href,caption,id})}
 for(const i of list(o.node.r).concat(list(o.node.x))){const x=o.source?.(i);if(x)put(x,i)}
 for(const row of list(o.packet?.sources)){const id=text(row?.id,200);if(!id)continue;const known=o.source?.(id);
  if(known&&localHref(known.href,o.original)!==localHref(row.href,o.original))continue;
  put(row,id)
 }
 return m
}
function link(i,cn='knowledge-ref'){
 const a=rich('a',i.caption,cn);a.href=i.href;a.target='_blank';a.rel='noopener';return a
}
function citationLinks(box,ids,refs){
 const row=node('div',null,'knowledge-sources'),seen=new Set();
 for(const id of list(ids)){if(seen.has(id))continue;seen.add(id);const ref=refs.get(id);if(ref)row.append(link(ref))}
 if(row.childElementCount)box.append(row)
}
const labels={textbook_definition:'教材中的定义',textbook_theorem:'教材原文',textbook_note:'教材说明',textbook_condition:'适用条件',
 textbook_method:'解题方法',textbook_solution:'例题解法',textbook_exercise:'教材例题',textbook_supplement:'补充结论',
 exam_example:'真题例子',editorial_explanation:'基于教材的解读',method:'解题方法',condition:'适用条件',example:'例题',supplement:'补充结论'};
function canonicalData(o){
 const p=window.GSQKnowledgeData;
 return p&&p.graph_version===o.version&&p.nodes&&Object.hasOwn(p.nodes,o.id)&&p.nodes[o.id]?.id===o.id?p.nodes[o.id]:null;
}
// Keep the original TeX and accessible MathML. Break only the visual equation.
function fitEquation(formula,width){
 const math=formula.querySelector('mjx-math');
 if(!math)return;
 math.querySelectorAll('br.knowledge-break').forEach(br=>br.remove());
 const mark=math.querySelector('.knowledge-stop');
 if(mark){formula.after(mark.firstChild);mark.remove()}
 formula.classList.remove('knowledge-split','knowledge-scroll');
 if(math.classList.contains('knowledge-scaled')){
  math.classList.remove('knowledge-scaled');
  math.style.removeProperty('font-size')
 }
 const tail=formula.nextSibling;
 const stop=tail?.nodeType===3&&/^[。；，]/.test(tail.data);
 const padding=stop?parseFloat(getComputedStyle(formula).fontSize):0;
 if(math.offsetWidth+padding<=width-1)return;
 const equal=math.querySelector(':scope > mjx-mo > .mjx-c3D')?.parentElement;
 if(equal){
  equal.before(node('br',null,'knowledge-break'));
  formula.classList.add('knowledge-split');
  // A sentence-ending mark belongs with the last line, not the next paragraph.
  if(stop){
   if(tail.length>1)tail.splitText(1);
   const end=node('span',null,'knowledge-stop');
   end.append(tail);math.append(end)
  }
 }
 // A long sum on either side can need additional lines. Only split between
 // top-level MathJax tokens, never inside a fraction, a subscript or a matrix.
 if(equal&&math.offsetWidth>width*1.12){
  for(const sign of math.querySelectorAll(':scope > mjx-mo > .mjx-c2B')){
   const plus=sign.parentElement;
   let end=plus;
   while(end.nextElementSibling){
    const next=end.nextElementSibling;
    if(next.matches('br')||next.firstElementChild?.classList.contains('mjx-c2B'))break;
    end=next
   }
   const right=end.getBoundingClientRect().right-math.getBoundingClientRect().left;
   if(right>width-1)plus.before(node('br',null,'knowledge-break'))
  }
 }
 if(math.offsetWidth>width-1){
  math.classList.add('knowledge-scaled');
  math.style.fontSize=Math.max(.86,(width-2)/math.offsetWidth)+'em';
  if(math.offsetWidth>width)formula.classList.add('knowledge-scroll')
 }
}
async function layoutEquations(section){
 if(!window.KGMath)return;
 await KGMath.queue(section);
 if(document.fonts)await document.fonts.ready;
 if(!section.isConnected)return;
 for(const text of section.querySelectorAll('.knowledge-text')){
  const equations=text.querySelectorAll('.kg-formula:not(.kg-formula-block)');
  if(!equations.length)continue;
  let lastWidth=0;
  function layout(){
   const width=text.clientWidth;
   if(!width||width===lastWidth)return;
   lastWidth=width;
   equations.forEach(f=>fitEquation(f,width))
  }
  layout();
  if(window.ResizeObserver)new ResizeObserver(layout).observe(text)
 }
}
function render(host,o){
 if(!host||!o?.node||typeof o.id!=='string')return null;
 const packet=canonicalData(o),refs=anchors({...o,packet});
 const section=node('section',null,'knowledge-content');
 section.setAttribute('aria-label','知识点内容');section.dataset.knowledgeNode=o.id;
 const definition=packet?.definition;
 const def=text(definition?.text)||text(o.node.d);
 const rootIsSupplement=o.id.startsWith('supp-');
 if(def){
  const box=node('div',null,'knowledge-overview'),citeIds=list(definition?.citation_ids);
  const isBook=typeof definition?.kind==='string'&&definition.kind.startsWith('textbook_')&&citeIds.some(k=>refs.has(k));
  box.append(node('h3',isBook?(labels[definition.kind]||'教材原文'):rootIsSupplement?'结论说明':'知识点说明','knowledge-label'));
  box.append(rich('div',def,'knowledge-text'));citationLinks(box,citeIds,refs);section.append(box)
 }
 let visible=0;
 const used=new Set(list(definition?.citation_ids).filter(x=>refs.has(x)));
 for(const b of list(packet?.blocks)){
  const s=text(b?.text);
  const ks=list(b?.citation_ids).filter(x=>refs.has(x));
  if(!s||!ks.length)continue;
  const box=node('section',null,'knowledge-block');box.dataset.kind=text(b.kind,40);
  const label=text(b.label,110)||labels[b.kind]||'教材相关内容';
  box.append(rich('h3',label,'knowledge-label'));
  box.append(rich('div',s,'knowledge-text'));citationLinks(box,ks,refs);
  ks.forEach(x=>used.add(x));section.append(box);visible++;
 }
 const extra=[...refs.values()].filter(x=>!used.has(x.id));
 if(extra.length){
  const box=node('section',null,'knowledge-block knowledge-extra'),files=node('div',null,'knowledge-sources');
  box.append(node('h3','可回查的教材与原卷','knowledge-label'));extra.forEach(x=>files.append(link(x)));box.append(files);section.append(box)
 }
 if(!visible){
  const message=text(packet?.note,450)||(!def?'这条知识点还没有独立的内容说明。':'这条目前只有图谱中的简要说明。')+(refs.size?' 完整定义或例题可打开上方出处核对。':' 当前没有可打开的教材出处。');
  section.append(rich('p',message,'knowledge-note'))
 }
 const book=window.GSQBookTopics?.render(o.id,!!o.original);if(book)section.append(book);
 const exams=window.GSQExamTopics?.render(o.id,!!o.original);if(exams)section.append(exams);
 if(o.compact)section.classList.add('knowledge-compact');
 host.replaceChildren(section);
 layoutEquations(section);
 return section;
}
function viewport(plot,bar){
 if(!plot||!bar)return null;
 const stage=node('div',null,'kg-graph-world'),controls=node('div',null,'kg-map-controls');
 controls.setAttribute('role','group');controls.setAttribute('aria-label','图谱视图');
 plot.replaceChildren(stage);plot.classList.add('kg-map-viewport');
 let pose={x:0,y:0,k:1},gesture=null,cancelClick=0;
 const fingers=new Map(),clamp=(v,a,b)=>Math.max(a,Math.min(v,b));
 function apply(){
  pose.x=clamp(pose.x,-Math.max(1,pose.k)*plot.clientWidth*.88,plot.clientWidth*.86);
  pose.y=clamp(pose.y,-Math.max(1,pose.k)*plot.clientHeight*.88,plot.clientHeight*.86);
  stage.style.transform='translate('+pose.x+'px,'+pose.y+'px) scale('+pose.k+')';
  plot.dataset.zoom=pose.k.toFixed(3);plot.dataset.panX=pose.x.toFixed(1);plot.dataset.panY=pose.y.toFixed(1);
 }
 function reset(){cancelClick=0;pose={x:0,y:0,k:1};apply()}
 const relative=(x,y)=>{const r=plot.getBoundingClientRect();return {x:x-r.left,y:y-r.top}};
 const center=()=>({x:plot.clientWidth/2,y:plot.clientHeight/2});
 function scale(point,value){const k=clamp(value,.67,3.4),p=k/pose.k;pose={x:point.x-(point.x-pose.x)*p,y:point.y-(point.y-pose.y)*p,k};apply()}
 function button(label,help,action){const b=node('button',label,'btn');b.type='button';b.setAttribute('aria-label',help);b.title=help;b.addEventListener('click',action);controls.append(b)}
 button('−','缩小图谱',()=>scale(center(),pose.k/1.22));
 button('＋','放大图谱',()=>scale(center(),pose.k*1.22));
 button('重置','重置图谱视图',reset);
 bar.append(controls);
 plot.addEventListener('wheel',e=>{e.preventDefault();scale(relative(e.clientX,e.clientY),pose.k*Math.exp(-clamp(e.deltaY,-190,190)*.0028))},{passive:false});
 function pinch(){const [a,b]=[...fingers.values()];return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))}}
 function capture(id){try{plot.setPointerCapture(id)}catch{}}
 plot.addEventListener('pointerdown',e=>{
  if(e.button!==0)return;if(!fingers.size)cancelClick=0;const p=relative(e.clientX,e.clientY);fingers.set(e.pointerId,p);
  if(fingers.size===1)gesture={type:'pan',...p,pose:{...pose},moved:false};
  if(fingers.size>=2){gesture={type:'pinch',...pinch(),pose:{...pose},moved:true};plot.classList.add('kg-panning');for(const id of fingers.keys())capture(id);e.preventDefault()}
 });
 plot.addEventListener('pointermove',e=>{
  if(!fingers.has(e.pointerId)||!gesture)return;
  const p=relative(e.clientX,e.clientY);fingers.set(e.pointerId,p);
  if(gesture.type==='pinch'&&fingers.size>=2){
   const b=pinch(),k=clamp(gesture.pose.k*b.d/gesture.d,.67,3.4),f=k/gesture.pose.k;
   pose={x:b.x-(gesture.x-gesture.pose.x)*f,y:b.y-(gesture.y-gesture.pose.y)*f,k};apply();e.preventDefault();return
  }
  if(gesture.type==='pan'){
   const dx=p.x-gesture.x,dy=p.y-gesture.y;
   if(!gesture.moved&&Math.hypot(dx,dy)>=5){gesture.moved=true;plot.classList.add('kg-panning');capture(e.pointerId)}
   if(gesture.moved){pose={x:gesture.pose.x+dx,y:gesture.pose.y+dy,k:gesture.pose.k};apply();e.preventDefault()}
  }
 });
 function finish(e){
  if(!fingers.has(e.pointerId))return;
  if(gesture?.moved)cancelClick=performance.now()+180;
  fingers.delete(e.pointerId);
  if(fingers.size===1){const p=[...fingers.values()][0];gesture={type:'pan',...p,pose:{...pose},moved:true}}
  else if(!fingers.size){gesture=null;plot.classList.remove('kg-panning')}
 }
 for(const k of ['pointerup','pointercancel','lostpointercapture'])plot.addEventListener(k,finish);
 plot.addEventListener('click',e=>{if(e.detail&&performance.now()<cancelClick){e.stopImmediatePropagation();e.preventDefault()}},true);
 reset();
 return {paint(markup){stage.innerHTML=markup;apply()},reset};
}
window.KGKnowledge={render,viewport};
})();

