/* Stage 2 | Offline evidence retrieval. No network, inference API, generated edges or study-state writes.
   API: KGQuery.create(window.KG).ask(text,{ids,text}); returns a versioned, serializable snapshot.
   Paths contain original edge IDs and signed traversal directions (1 follows, -1 reverses).
   Dijkstra-like relevance ordering is for discovery, not a measure of mathematical implication. */
(function(env){
'use strict';
const uniq=x=>[...new Set(x.filter(Boolean))], normal=s=>String(s||'').normalize('NFKC').toLowerCase(), tight=s=>normal(s).replace(/[\s\p{P}\p{S}]/gu,'');
const stop=/请问|请解释|请说明|请帮我|我想知道|有什么|是什么|为什么|怎么办|怎么|这个|这里|这道题|这一题|这题|之间|时候|哪些|一下|使用了|相关的|请|如何/g;
const roleNames={main:'主考点',methods:'原解采用',inferred_methods:'据题干推断的方法',prerequisites:'所需基础',warnings:'关联易错点',alternatives:'另解或拓展',related:'关联例题',supp_refs:'题中引用结论',attached_conclusions:'随题补充结论'};
const cues=['法向 定向 单位法向量 右手 正向 负向 逆时针 顺时针 方向余弦 第二型曲面积分 上侧 下侧 换侧 取向 走向','极坐标 圆域 圆盘 面积元 极坐标代换 半径 最后怎么积分 最后积分','平均数 平均值 加权平均 两个不同点 介值','另解 法二 方法二 第二种方法 其他解法','收敛 发散 判敛 敛散','前置 前提 适用条件 假设','易错 陷阱 错因 注意','闭区间 连续函数 零点 介值','驻点 极值 极大 极小','余项 展开 泰勒 麦克劳林','法向 梯度 切平面','原卷 试卷 真题'].map(x=>x.split(' '));
function payload(s){return normal(s).replace(stop,'').replace(/[？?！!：:,\s，。；;、（）()·]/g,' ').trim()}
function chunks(s){return normal(s).match(/[\u3400-\u9fff]+|[a-z]+|\d+(?:[.-]\d+)*/g)||[]}
function grams(s){const a=[];for(const w of chunks(s)){if(/^[\u3400-\u9fff]/.test(w)){for(let i=1;i<w.length;i++)a.push(w.slice(i-1,i+1))}else if(w.length>1)a.push(w)}return uniq(a)}
function cnnum(s){if(/^\d+$/.test(s))return +s;const d='零一二三四五六七八九';if(s.includes('十')){let [x,y]=s.split('十');return(x?d.indexOf(x):1)*10+(y?d.indexOf(y):0)}return d.indexOf(s)}
function uniqueId(){return (typeof crypto!=='undefined'&&crypto.randomUUID)?crypto.randomUUID():Date.now().toString(36)+'-'+(++uniqueId.i).toString(36)+'-'+Math.random().toString(36).slice(2,7)} uniqueId.i=0;
function create(g){
 const {N,Q,E,R}=g, names={},termEntries=Object.entries(N),questionEntries=Object.entries(Q),adj=new Map(),edges=new Map(),docFreq=new Map(),docs=new Map();
 const src=id=>Q[id]?{id,label:Q[id].title,href:Q[id].href,kind:Q[id].source_type==='past_exam'?'原卷 / 第 '+Q[id].page+' 页':'教材原题'}:R[id]?{id,label:R[id][0],href:R[id][1],kind:id.startsWith('supp-')?'补充结论原文':'书内出处'}:null;
 const valid=id=>Object.hasOwn(Q,id)||Object.hasOwn(N,id);
 const label=id=>Q[id]?.title||N[id]?.n||id;
 function addEdge(e){if(!valid(e.a)||!valid(e.b)||edges.has(e.id))return; edges.set(e.id,e);for(let n of [e.a,e.b]) {if(!adj.has(n))adj.set(n,[]);adj.get(n).push(e)}}
 for(const [a,b,rel,why,condition,id,r1,r2,theme] of E){
  if(!src(r1)||!src(r2))continue;
  addEdge({a,b,rel,why,condition,id,theme,refs:uniq([r1,r2]),type:'graph'})
 }
 const qRole=(q,r)=>['methods','inferred_methods'].includes(r)&&q.source_type==='past_exam'&&q.solution_source==='stem'?'据题干推断的方法':roleNames[r];
 for(const [q,v] of questionEntries){
  for(let r of Object.keys(roleNames))for(let t of v[r]||[]){
    if(!Object.hasOwn(N,t))continue;
    addEdge({a:q,b:t,id:'role:'+q+':'+r+':'+t,rel:qRole(v,r),why:'题目索引将「'+label(t)+'」列为「'+qRole(v,r)+'」。',condition:r==='inferred_methods'||(r==='methods'&&qRole(v,r)==='据题干推断的方法')?'原卷没有完整解答；该方法由题干推断。':'',refs:[q],type:'role',role:r})
  }
  for(const a of v.textbook_refs||[])if(Object.hasOwn(Q,a.id))addEdge({a:q,b:a.id,id:'ref:'+q+':'+a.id,rel:a.relation,why:a.quote||a.relation,condition:'原卷明示的教材出处。',refs:[q,a.id],type:'reference'});
 }
 for(const [id,n] of termEntries){const ns=[n.n,...(n.a||[])].map(tight).filter(s=>s.length>=2);names[id]=ns;const st=tight(n.d);docs.set(id,st);const bins=new Set([...grams(n.n),...(n.a||[]).flatMap(grams),...grams(n.d)]);for(let z of bins)docFreq.set(z,(docFreq.get(z)||0)+1)}
 function parts(input){
  const clean=payload(input),q=tight(clean),gs=grams(clean),groups=cues.filter(a=>a.some(k=>q.includes(tight(k))));
  return {clean,q,gs,words:uniq(groups.flat()),direct:uniq(chunks(clean).map(tight).filter(s=>s.length>=2))}
 }
 function wordScore(raw,p){const text=tight(raw);if(!text||!p.q)return 0;let s=0;
  for(let x of p.gs)if(text.includes(x))s+=Math.min(5,Math.log(1+termEntries.length/(docFreq.get(x)||1)))*1.1;
  for(let w of p.words)if(text.includes(tight(w)))s+=1.9;
  return Math.min(s,55);
 }
 function nodeScore(id,p){
  if(!p.q||!N[id])return 0;
  const ns=names[id],d=docs.get(id),mx=Math.max(0,...ns.map(t=>{
   if(t===p.q)return 180;
   if(t.length>=2&&p.q.includes(t))return 92+Math.min(22,t.length*1.8);
   if(p.q.length>=2&&t.includes(p.q))return 71+(t.startsWith(p.q)?13:0)-Math.min(9,t.length-p.q.length);
   return Math.max(0,...p.direct.filter(z=>z.length>=2&&t.includes(z)).map(z=>((z.length>=3)?22:10)+(t.startsWith(z)?3:0)))
  }));
  const cueTitle=Math.max(0,...p.words.filter(w=>w.length>=2&&ns.some(t=>t.includes(tight(w)))).map(w=>Math.min(54,22+w.length*5)));
  return mx+cueTitle+Math.min(50,wordScore(ns.join(' '),p)*2)+Math.min(16,wordScore(d,p)*.55)
 }
 function explicit(input){
  const s=normal(input).replace(/[–—－]/g,'-');
  const out=[];let address=false;
  for(let m of s.matchAll(/(?:zongxiti|xiti)\d+(?:-\d+)?#(?:q|exam)-\d+(?:-s\d+)?|a(?:i|ii)_(?:midterm|final)_\d{4}_\d{4}#[一二三四五六七八九十]+-\d+|supp-\d+|[cmp]\d{4}/g)){address=true;const v=/^[cmp]\d/.test(m[0])?m[0].toUpperCase():m[0];if(valid(v))out.push(v)}
  const add=(id)=>{address=true;if(valid(id))out.push(id)};
  const re=/(总习题|习题总复习|复习题)\s*([零一二三四五六七八九十\d]+)\s*[·,，:：]?\s*(?:第\s*)?([零一二三四五六七八九十\d]+)\s*(?:题)?\s*(?:[（(]\s*(\d+)\s*[)）]|第\s*(\d+)\s*[小问])?/g;
  for (let m of s.matchAll(re))add('zongxiti'+cnnum(m[2])+'#q-'+cnnum(m[3])+((m[4]||m[5])?'-s'+(+(m[4]||m[5])):''));
  for(let m of s.matchAll(/(?:习题\s*)?(\d{1,2})\s*-\s*(\d{1,2})\s*(?:[·/:,，]|\s|第)\s*(?:第\s*)?(\d{1,3})\s*(?:题)?\s*(?:[（(]\s*(\d+)\s*[)）]|第\s*(\d+)\s*[小问])?/g)) {
   if(m.index>0&&/\d/.test(s[m.index-1]))continue;
   add('xiti'+(+m[1])+'-'+(+m[2])+'#q-'+(+m[3])+((m[4]||m[5])?'-s'+(+(m[4]||m[5])):''))
  }
  for(let m of s.matchAll(/补充结论\s*([零一二三四五六七八九十\d]+)/g))add('supp-'+cnnum(m[1]));
  const em=s.match(/\b(a\s*[iⅠ]{1,2})\s*(期中|期末)\s*(\d{4})\s*[-~至/]\s*(\d{4})\s*(?:学年)?\s*(?:第|q)\s*(\d+)\s*题?/i);
  if(em){address=true;const eid=em[1].replace(/\s/g,'')+'_'+(em[2]==='期中'?'midterm':'final')+'_'+em[3]+'_'+em[4];for(const [id,v] of questionEntries)if(v.exam_id===eid&&v.number===+em[5])out.push(id)}
  return {ids:uniq(out),address}
 }
 function lexical(text){const p=parts(text),rank=termEntries.map(([id])=>[id,nodeScore(id,p)]).sort((a,b)=>b[1]-a[1]),top=rank[0]?.[1]||0;
  let result=rank.filter(([id,score])=>score>=Math.max(31,top*.73)&&(names[id].some(n=>p.q.includes(n)||p.q.length>=2&&n.includes(p.q))||score>=45)).slice(0,3);
  // Two actively named terms form two starts; do not assume a spurious union of partial matches.
  const named=rank.filter(([id])=>names[id].some(n=>p.q.includes(n)));
  if(named.length){const got=[];for(let r of named)if(!got.some(x=>names[x[0]].some(a=>names[r[0]].some(b=>a!==b&&a.includes(b)&&p.q.includes(a)))))got.push(r);result=got.slice(0,4)}
  if(!named.length&&!/比较|区别|和|关系|联系|与|分别/.test(text)&&result.length)result=result.slice(0,1);
  if(result.length)return result.map(x=>x[0]);
  const needle=tight(payload(text));if(needle.length<4)return [];
  const match=questionEntries.filter(([id,v])=>tight(v.title).includes(needle)||tight(v.stem).includes(needle)).slice(0,4);return match.map(x=>x[0])
 }
 const priority={main:23,methods:13,inferred_methods:9,alternatives:9,prerequisites:6,warnings:3,related:1,supp_refs:10,attached_conclusions:8};
 function edgeScore(e,from,p,roots,focusText){const to=from===e.a?e.b:e.a;let score=N[to]?nodeScore(to,p)*.65:0;
  if(e.type==='graph'){score+=7+wordScore([e.why,e.condition,e.rel].join(' '),p)*.9;
   if(roots.some(id=>Q[id])){
    const ground=roots.filter(id=>Q[id]),mapped=ground.some(id=>{const vs=Object.keys(roleNames).flatMap(r=>Q[id][r]||[]);return vs.includes(e.a)&&vs.includes(e.b)});
    if(e.refs.some(r=>ground.includes(r)))score+=44;else if(e.refs.some(r=>ground.some(id=>Q[id].parent_id===r)))score+=31;
    if(mapped)score+=21;else if(!e.refs.some(r=>ground.some(id=>r===id||Q[id].parent_id===r)))score-=36
   }
   if(/前提|前置|条件/.test(focusText)&&e.rel.includes('前置'))score+=18;
  }else if(e.type==='reference')score+=/教材|原卷|引用|来源|出处/.test(focusText)?48:14;
  else {
   score+=(priority[e.role]||0)+(from===e.a?0:-13);
   if(/法二|另解|第二种|其他解法/.test(focusText)&&e.role==='alternatives')score+=62;
   if(/易错|错因|误区|陷阱/.test(focusText)&&e.role==='warnings')score+=60;
   if(/补充结论|引用|出处/.test(focusText)&&['supp_refs','attached_conclusions'].includes(e.role))score+=50;
   if(/前置|需要.*基础/.test(focusText)&&e.role==='prerequisites')score+=35;
   if(/例题|真题|哪.*题|练习|如何用/.test(focusText)&&Q[to])score+=((/真题/.test(focusText)&&Q[to].source_type==='past_exam')?35:16);
  }
  if(roots.includes(to))score+=30;return score
 }
 function nexts(from,p,roots,focusText,includeQuestions=false){const all=adj.get(from)||[];return all.filter(e=>includeQuestions||!N[from]||e.type==='graph').map(e=>({e,n:e.a===from?e.b:e.a,s:edgeScore(e,from,p,roots,focusText)})).sort((a,b)=>b.s-a.s||a.e.id.localeCompare(b.e.id))}
 function make(ids,ee,score=0){return {id:ee.length?ids[0]+':'+ee.map(x=>x.id).join('>'):'solo:'+ids[0],nodes:ids,edges:ee.map(e=>e.id),directions:ee.map((e,i)=>ids[i]===e.a?1:-1),source_ids:uniq([...ids.filter(x=>Q[x]||R[x]),...ee.flatMap(e=>e.refs),...(!ee.length?N[ids[0]]?.r||[]:[])]),score,cited:false}}
 function route(from,to){const queue=[[from]],parent=new Map([[from,null]]);for(let i=0;i<queue.length;i++){const seg=queue[i];if(seg.length>3)continue;const end=seg.at(-1);
  for(let e of adj.get(end)||[]){if(e.type!=='graph')continue;const after=e.a===end?e.b:e.a;if(parent.has(after))continue;parent.set(after,[end,e]);if(after===to){let at=to,chain=[];while(at!==from){let [pr,ed]=parent.get(at);chain.unshift(ed);at=pr}return make([...seg,to],chain,180)}queue.push([...seg,after])}}
  return null
 }
 function validate(path){return path.nodes.length===path.edges.length+1&&path.edges.length===path.directions.length&&new Set(path.nodes).size===path.nodes.length&&path.nodes.every(valid)&&path.source_ids.every(k=>!!src(k))&&path.edges.every((k,i)=>{const e=edges.get(k);return e&&(path.directions[i]===1?e.a===path.nodes[i]&&e.b===path.nodes[i+1]:path.directions[i]===-1&&e.b===path.nodes[i]&&e.a===path.nodes[i+1])})}
 function retrieve(roots,p,focusText,depth){
  let routes=[];if(roots.length>1)for(let i=0;i<roots.length;i++)for(let j=i+1;j<roots.length;j++)if(N[roots[i]]&&N[roots[j]]){let r=route(roots[i],roots[j]);if(r)routes.push(r)}
  let all=routes.map(r=>({...r,bridge:true}));const example=/练习|例题|真题|考过|哪.*题/.test(focusText);
  for(let start of roots){let frontier=[{n:[start],e:[],s:0}];for(let h=1;h<=3;h++){let newF=[];
    for(const f of frontier){const from=f.n.at(-1);if(h>1&&Q[from])continue;
     const choices=nexts(from,p,roots,focusText,example&&h===1).filter(x=>!f.n.includes(x.n)).slice(0,h===1?12:6);
     for(let x of choices){if(h>=3&&x.s<15)continue;let v={n:[...f.n,x.n],e:[...f.e,x.e],s:f.s+x.s};newF.push(v);
      // Compare within a depth; a longer, loosely matching walk should not displace a direct match.
      const found=make(v.n,v.e,v.s/h+(h===depth?5:0));all.push(found)}
    }
    newF.sort((a,b)=>b.s-a.s);frontier=newF.slice(0,18)
   }}
  const seen=new Set(),pool=[];for(let a of all.sort((a,b)=>Number(!!b.bridge)-Number(!!a.bridge)||b.score-a.score||a.id.localeCompare(b.id))){if(seen.has(a.id)||!validate(a))continue;seen.add(a.id);pool.push(a)}
  // Preserve complete branches in each layer and for each independent start.
  const retained=[],per=new Map();for(let p of pool){let key=p.nodes[0]+'|'+p.edges.length;const n=per.get(key)||0;if(n>=8&&!p.bridge)continue;per.set(key,n+1);retained.push(p)}
  for(let r of roots)if(!retained.some(p=>p.nodes[0]===r))retained.push(make([r],[]));return retained
 }
 function ask(text,context={}){
  text=String(text||'').trim().slice(0,1500);const selected=uniq((context.ids||[]).filter(valid)).slice(0,4),selection=String(context.text||'').slice(0,900),addr=explicit(text);
  let roots=uniq([...addr.ids,...selected]);
  if(!roots.length&&!addr.address){
   if(/比较|区别|联系|关系|与.+有何不同/.test(text)){
    const pieces=text.replace(/请?(?:比较|解释|说明)/g,'').replace(/(?:有什么|有何|是什么|的)?(?:区别|关联|联系|关系|不同).*$/,'').split(/以及|和|与|、|跟|相比/).map(s=>s.trim()).filter(Boolean);
    if(pieces.length>=2){let each=pieces.map(s=>lexical(s)[0]);if(each.every(Boolean))roots=uniq(each).slice(0,4)}
   }
   if(!roots.length)roots=lexical([text,selection].filter(Boolean).join(' '))
  }
  if(!roots.length&&selection&&!addr.address)roots=lexical(selection);
  const version=g.graph_version;
  const result={answer_id:'answer-'+uniqueId(),graph_version:version,mode:'offline-retrieval',question:text,selected_text:selection,root_ids:roots,paths:[],citations:[],paragraphs:[],default_hops:1};
  const used=new Set();function say(s,ids=[],path_id=null){const refs=uniq(ids).filter(k=>!!src(k));refs.forEach(k=>used.add(k));result.paragraphs.push({text:s,source_ids:refs,path_id})}
  if(!roots.length){say(addr.address?'未找到这个题号或词条。请核对章、节、小问；部分题只在整题中保留小问。':'没有找到可以引用的教材词条或原题。可以输入一个知识点、题目原句，或指定“习题 9-6 第 2 题（1）”。');return result}
  // Strip resolved addresses before semantic scoring so "第、题、习题" aren't treated as the topic of the question.
  const clean=text.replace(/(?:总习题|习题)?\s*[零一二三四五六七八九十\d]+(?:\s*[-－]\s*\d+)?\s*第?\s*[零一二三四五六七八九十\d]+\s*题\s*(?:[（(]\d+[)）])?/g,' ').replace(/(?:zongxiti|xiti)\d+(?:-\d+)?#(?:q|exam)-\d+(?:-s\d+)?|[CMP]\d{4}/ig,' ');
  const focus=(clean+' '+selection).trim(),p=parts(focus);let depth= roots.some(k=>Q[k])&&/为什么|怎么|为何|选择|取上侧|取下侧|法向|法二|另解|最后|分析|原因|依据/.test(focus)?2:/比较|区别|联系|路径|关系|跨章|为什么|先修/.test(focus)?2:1;
  let pool=retrieve(roots,p,focus,depth);
  if(pool.some(v=>v.bridge&&v.edges.length===3))depth=3;
  const candidates=pool.filter(v=>v.edges.length<=depth);
  const picked=[];function pick(x){if(!x||picked.includes(x))return;const last=edges.get(x.edges.at(-1));if(last?.type==='graph'&&picked.some(t=>t.edges.at(-1)===last.id))return;picked.push(x)}
  for(let x of candidates.filter(x=>x.bridge))pick(x);
  for(let root of roots){if(picked.some(p=>p.bridge&&p.nodes.includes(root)))continue;const here=candidates.filter(v=>v.nodes[0]===root);let first=here.find(v=>v.bridge)||here.find(v=>v.edges.length===depth&&(!v.edges.length||v.score>12))||here[0];pick(first)}
  for(let x of candidates){if(picked.some(p=>p.bridge)||picked.length>=Math.max(3,roots.length))break;
   if(!picked.some(k=>k.nodes.at(-1)===x.nodes.at(-1))&&x.edges.length===depth)pick(x)}
  if(roots.length===1&&Q[roots[0]]&&depth>1){
   const one=candidates.filter(x=>x.edges.length===1).sort((a,b)=>b.score-a.score)[0];
   if(one&&!picked.some(x=>x.nodes[1]===one.nodes[1])){if(picked.length>=3)picked.pop();pick(one)}
  }
  if(!picked.length&&pool[0])pick(pool[0]);
  for(let k of roots){
    if(Q[k]){let q=Q[k];say(q.title+(q.note?'：'+q.note:'。索引主考点：'+q.main.map(label).join('、')+'。'),[k]);
     const evidenceQ=(q.solution_plain||q.solution_excerpt)?q:(Q[q.solution_ref]||q), excerpt=evidenceQ.solution_plain||evidenceQ.solution_excerpt||'';
     if(excerpt){const readable=String(excerpt).trim(),math=[];const masked=readable.replace(/\$\$[\s\S]*?\$\$|\$(?:\\.|[^$\n])+\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)/g,s=>{math.push(s);return '\uE000'+(math.length-1)+'\uE001'});
      const expand=s=>s.replace(/\uE000(\d+)\uE001/g,(_,i)=>math[+i]);
      let sentences=(masked.match(/[^。！？；\n]+[。！？；]?/g)||[masked]).map(s=>expand(s.trim())).filter(Boolean);
      function affinity(s){const extra=(/\\(?:rho|theta|cos|sin)\b/.test(s)?' 极坐标 半径 ':'')+(/\\(?:iint|int)\b/.test(s)?' 积分 ':'')+(/法向量|右手/.test(s)?' 法向 定向 ':'');return wordScore(s+' '+extra,p)}
      let best=sentences.filter(s=>s.length<=1050).map((s,i)=>[s,i,affinity(s)]).sort((a,b)=>b[2]-a[2]||a[1]-b[1])[0];
      if(best){let part=best[0];if(part.length>350&&!/[$\\]/.test(part))part=part.slice(0,339)+'…';say((evidenceQ!==q?'整题共享解析摘录：':'原解摘录：')+part,[evidenceQ!==q?q.solution_ref:k])}}
     if(q.source_type==='past_exam'&&q.solution_source==='stem')say('本题的卷面只提供题干；下文若列出推断方法，请与原解标注区分。',[k])
    }else{let n=N[k];say(n.n+'：'+n.d,uniq([...(src(k)?[k]:[]),...(n.r||[])]).slice(0,2))}
  }
  for(let path of picked){path.cited=true;
   if(!path.edges.length)continue;const es=path.edges.map(id=>edges.get(id)),last=es.at(-1),to=path.nodes.at(-1);
   const qRoots=roots.filter(id=>Q[id]),tailGeneral=last.type==='graph'&&qRoots.length>0&&!qRoots.some(id=>last.refs.some(r=>r===id||r===Q[id].parent_id)||[last.a,last.b].every(t=>Object.keys(roleNames).some(role=>(Q[id][role]||[]).includes(t))));
   const joins=es.map(e=>e.type==='role'?label(e.a)+' · '+e.rel+'：'+label(e.b)+'。':e.type==='reference'?label(e.a)+'指向'+label(e.b)+'（'+e.rel+'）：'+e.why:(e.why||label(e.a)+'与'+label(e.b)+'属于「'+e.rel+'」关系。')+(e.condition?' 条件：'+e.condition:''));
   if(last.type==='role'&&N[to]&&!N[to].d.startsWith('沿连线查看'))joins.push(N[to].d);
   say((tailGeneral?'一般知识联系（见所引例题）：':'')+joins.join(' '),path.source_ids,path.id)
  }
  result.paths=pool;result.default_hops=Math.max(1,...picked.map(v=>v.edges.length));
  result.citations=Array.from(used,src);return result
 }
 function explore(id,answer){if(!valid(id))return [];
  const p=parts(answer?.question||''),existing=new Map();for(const v of answer?.paths||[])for(const x of v.edges)if(!existing.has(x)||v.cited)existing.set(x,v.cited?'cited':'retrieved');const all=nexts(id,p,[],answer?.question||'',true);
  const pick=(x)=>{let path=make([id,x.n],[x.e],x.s);path.kind=existing.get(x.e.id)||'explored';return path};
  // Mix concept neighbours and linked exercises/exams so long source indexes never bury graph edges.
  let graph=all.filter(x=>x.e.type==='graph'),book=all.filter(x=>Q[x.n]?.source_type==='textbook_exercise'),exams=all.filter(x=>Q[x.n]?.source_type==='past_exam'),misc=all.filter(x=>!graph.includes(x)&&!book.includes(x)&&!exams.includes(x));
  const mix=uniq([...graph.slice(0,4),...misc.slice(0,3),...book.slice(0,1),...exams.slice(0,1),...all]);
  return mix.map(pick).filter(validate)
 }
 return {ask,explore,validate,edge:id=>edges.get(id),source:src,label,valid,node:id=>N[id]||Q[id],graph_version:g.graph_version,explicit,lexical,roleNames}
}
env.KGQuery={create,roleNames};
})(typeof window==='undefined'?globalThis:window);
