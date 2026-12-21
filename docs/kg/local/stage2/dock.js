/* Book-side bridge: no permanent question decorations, no automatic model calls. */
(()=>{'use strict';
if(document.getElementById('kg-dock')||new URL(location.href).searchParams.get('embed')==='1')return;
const script=document.currentScript,loc=new URL(location.href),original=script?.dataset.studyTheme==='reader',base=new URL(script?.dataset.studyBase||'.',script?.src||loc.href);
const reader=original||/\/reader\/[^/]+\.html$/i.test(loc.pathname),graph=/\/graph\.html$/i.test(loc.pathname),en=encodeURIComponent,$=s=>document.querySelector(s),url=s=>new URL(s,base).href;
const large=matchMedia('(min-width: 721px)'), split=matchMedia('(min-width:1200px)');
const MIME='application/x-gsq-quote';
function dec(s){try{return decodeURIComponent(s||'')}catch{return ''}}
function el(t,attrs={},s){const e=document.createElement(t);for(const [k,v] of Object.entries(attrs))if(v!=null)e.setAttribute(k,v);if(s)e.textContent=s;return e}
function btn(s,fn,attrs={}){const e=el('button',{type:'button',...attrs},s);e.addEventListener('click',fn);return e}
function a(s,href){return el('a',{href},s)}
const style=original?new URL('study-dock.css?v=learn5',loc).href:url('reader-stage.css?v=learn5');
if(![...document.querySelectorAll('link[rel=stylesheet]')].some(l=>l.href===style))document.head.append(el('link',{rel:'stylesheet',href:style}));
if(original)document.body.classList.add('kg-original-reader');
const slug=loc.pathname.split('/').pop().replace(/\.html$/i,'');
function atReader(e){
 const supp=e?.closest?.('.conclusion[id^="supp-"]');if(supp)return supp.id;
 const q=e?.closest?.('article.exercise');if(!q?.id)return '';
 const unit=e?.closest?.('[data-study-anchor],.sub,.question-text'),part=unit?.matches('[data-study-anchor]')?unit:unit?.querySelector('[data-study-anchor]');
 return slug+'#'+(part?.id||q.id)
}
function currentID(){const k=dec(location.hash.slice(1));if(reader){if(!k)return '';if(k.startsWith('supp-'))return k;return /^(?:q|exam)-/.test(k)?slug+'#'+k:''}if(graph||/\/index\.html$/.test(loc.pathname))return k;return ''}
if(reader){const content=$('#content .book-paper');if(content)window.KGMath?.scanText(content);
 for(const m of document.querySelectorAll('.math,.display-math')){const t=m.textContent.trim();if(t&&!m.querySelector('mjx-container'))m.dataset.kgTex=t}
}
let bubbleSelection=null;
const toggle=btn('问AI',()=>{const pick=bubbleSelection||(document.getSelection()?.isCollapsed?null:selected);bubbleSelection=null;open(pick);before=toggle},{id:'kg-dock-toggle','aria-haspopup':'dialog','title':'打开教材问答','aria-expanded':'false','aria-controls':'kg-dock'}),panel=el('section',{id:'kg-dock',role:'dialog','aria-label':'教材问答'});panel.hidden=true;
const shade=el('div',{id:'kg-dock-shade',hidden:'','aria-hidden':'true'});shade.addEventListener('click',close);
const head=el('div',{class:'kg-dock-head'}),book=el('span',{class:'kg-dock-mark','aria-hidden':'true'},'∫'), heading=el('div',{class:'kg-dock-heading'}),full=a('独立打开 ↗',url('chat.html')),closeBtn=btn('收起',close,{'aria-label':'收起学习助手',class:'kg-dock-close'});
heading.append(el('strong',{},'教材问答'));full.target='_blank';full.rel='noopener';head.append(book,heading,full,closeBtn);
const quick=el('nav',{class:'kg-dock-quick','aria-label':'学习工具'});
for(const [title,href]of [['教材',new URL('../../../index.html',base).href],['知识图谱',url('graph.html')],['自主组卷',url('exam.html')]]){const link=a(title,href);link.target='_blank';link.rel='noopener';link.title='在新标签打开，保留此处对话';quick.append(link)}
const here=btn('引用链接中的题目',()=>{const id=currentID();if(id)open({id})},{title:'仅加入上下文，不会发送问题'});quick.append(here);
const account=a('我的学习',new URL('../../../account/',base).href);
account.className='kg-account';account.target='_top';quick.append(account);
const grab=el('div',{id:'kg-dock-resizer',role:'separator',tabindex:'0','aria-orientation':'vertical','aria-label':'调整问答侧栏宽度','aria-controls':'kg-dock','aria-valuemin':330});
const selBtn=btn('加入问答',()=>{const pick=selected;if(pick){open(pick);selected=null;selBtn.hidden=true}},{id:'kg-quote-selection','aria-label':'把选中文字加入问答'});selBtn.hidden=true;
panel.append(grab,head,quick);document.body.append(toggle,selBtn,shade,panel);
let frame=null,ready=false,pending=[],before=null,selected=null,frameWait=null,dragWidth=null,savedWidth=0;
try{savedWidth=Math.round(Number(localStorage.getItem('gsq-panel-width')))||0}catch{}
const wideMax=()=>Math.max(330,Math.min(950,Math.floor(innerWidth*(split.matches?.62:.86))));
function setWidth(n,keep=false){if(!large.matches){document.body.style.removeProperty('--study-shift');return}if(!Number.isFinite(n)||n<=0)return;const w=Math.min(wideMax(),Math.max(330,Math.round(n)));document.body.style.setProperty('--study-shift',w+'px');grab.setAttribute('aria-valuemax',String(wideMax()));grab.setAttribute('aria-valuenow',String(w));if(keep){savedWidth=w;try{localStorage.setItem('gsq-panel-width',String(w))}catch{}}}
window.addEventListener('resize',()=>setWidth(savedWidth));
grab.addEventListener('pointerdown',e=>{if(!large.matches||e.button!==0)return;e.preventDefault();dragWidth={x:e.clientX,width:panel.getBoundingClientRect().width,id:e.pointerId};grab.setPointerCapture(e.pointerId);document.body.classList.add('kg-sizing')});
grab.addEventListener('pointermove',e=>{if(dragWidth?.id===e.pointerId)setWidth(dragWidth.width+dragWidth.x-e.clientX)});
function stopWidth(e){if(dragWidth?.id!==e.pointerId)return;setWidth(panel.getBoundingClientRect().width,true);dragWidth=null;document.body.classList.remove('kg-sizing')}
grab.addEventListener('pointerup',stopWidth);grab.addEventListener('pointercancel',stopWidth);grab.addEventListener('lostpointercapture',stopWidth);
grab.addEventListener('keydown',e=>{const step=e.shiftKey?40:16,start=panel.getBoundingClientRect().width;const n={ArrowLeft:start+step,ArrowRight:start-step,Home:330,End:wideMax()}[e.key];if(n!==undefined){e.preventDefault();setWidth(n,true)}});
const fail=el('div',{class:'kg-dock-message',hidden:'',role:'status'});fail.append(el('p',{},'问答暂未打开。请从完整目录浏览，或使用“独立打开”。'));panel.append(fail);
function showHere(){here.hidden=!currentID()}
function open(ctx){if(ctx?.id||ctx?.text||ctx?.selection_spans?.length)pending.push(ctx);showHere();
 if(panel.hidden){before=document.activeElement;panel.hidden=false;shade.hidden=false;setWidth(savedWidth);document.body.classList.add('kg-study-open');toggle.hidden=true;toggle.setAttribute('aria-expanded','true');closeBtn.focus({preventScroll:true})}
 if(!frame){frame=el('iframe',{title:'教材问答',class:'kg-chat-frame',src:url('chat.html?embed=1'+(original?'&reader=1':''))});panel.append(frame);frameWait=setTimeout(()=>{if(!ready)fail.hidden=false},14000)}
 full.href=url('chat.html'+(original?'?reader=1':''))+(ctx?.id?'#'+en(ctx.id):'');if(ready)flush()
}
function close(){if(panel.hidden)return;panel.hidden=true;shade.hidden=true;document.body.classList.remove('kg-study-open');toggle.hidden=false;toggle.setAttribute('aria-expanded','false');(before?.isConnected?before:toggle).focus({preventScroll:true})}
function flush(){while(ready&&pending.length){const ctx=pending.shift();try{frame.contentWindow.postMessage({type:'kg-context-add',...ctx},location.protocol==='file:'?'*':location.origin)}catch{pending.unshift(ctx);break}}}
window.addEventListener('message',ev=>{if(ev.source!==frame?.contentWindow||!(location.protocol==='file:'?['null','file://'].includes(ev.origin):ev.origin===location.origin))return;if(ev.data?.type==='kg-chat-ready'){ready=true;fail.hidden=true;clearTimeout(frameWait);flush()}if(ev.data?.type==='kg-chat-close')close()});
window.addEventListener('hashchange',showHere);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!panel.hidden){e.preventDefault();close()}});
document.addEventListener('click',ev=>{if(ev.defaultPrevented||ev.ctrlKey||ev.metaKey||ev.shiftKey||ev.altKey)return;const raw=ev.target.closest?.('[data-ask-raw]'),b=ev.target.closest?.('[data-ask]');if(raw||b){ev.preventDefault();open({id:raw?raw.dataset.askRaw:dec(b.dataset.ask)});return}
 const l=ev.target.closest?.('a[href]');if(l){const u=new URL(l.href);if(u.pathname===new URL('chat.html',base).pathname&&u.origin===loc.origin&&u.hash&&!l.closest('#kg-dock')){ev.preventDefault();open({id:dec(u.hash.slice(1))})}}
});
if(reader){
 const selectionRoot=$('#content .book-paper')||$('#content')||$('main');
 const selector=selectionRoot&&selectionV13(selectionRoot,{slug,atReader});
 function capture(){const sel=document.getSelection();if(!selector||!sel||sel.isCollapsed||!sel.rangeCount)return null;
  const range=sel.getRangeAt(0),pick=selector.capture(range);if(!pick)return null;
  const rects=Array.from(range.getClientRects()),rect=rects.reverse().find(r=>r.height&&r.bottom>=54&&r.top<innerHeight)||range.getBoundingClientRect();
  return {...pick,rect}
 }
 toggle.addEventListener('pointerdown',()=>{bubbleSelection=capture()?.entry||null});
 function place(){const data=capture();if(!data){if(document.activeElement!==selBtn){selBtn.hidden=true;selected=null}return}
  const r=data.rect;if(r.bottom<54||r.top>innerHeight){selBtn.hidden=true;return}selected=data.entry||null;selBtn.hidden=false;selBtn.textContent=data.error||'加入问答';selBtn.title=data.error||'把选中文字加入问答';selBtn.setAttribute('aria-label',selBtn.title);selBtn.setAttribute('aria-disabled',String(!!data.error));
  selBtn.style.left=Math.max(8,Math.min(innerWidth-selBtn.offsetWidth-8,r.right-selBtn.offsetWidth))+'px';selBtn.style.top=Math.max(58,Math.min(innerHeight-selBtn.offsetHeight-8,r.bottom+8))+'px'
 }
 let task;const slow=()=>{cancelAnimationFrame(task);task=requestAnimationFrame(place)};
 document.addEventListener('selectionchange',slow);document.addEventListener('scroll',()=>{if(!selBtn.hidden)slow()},{passive:true});selBtn.addEventListener('pointerdown',e=>e.preventDefault());
 document.addEventListener('dragstart',e=>{const state=capture();if(!state||!e.dataTransfer)return;if(state.error){e.preventDefault();place();return}e.dataTransfer.setData(MIME,JSON.stringify(state.entry));e.dataTransfer.effectAllowed='copy';selBtn.hidden=true},true);
}
if(graph){const controls=$('#space .bar');if(controls)controls.append(btn('问这个知识点',()=>{const id=currentID();if(id)open({id})},{class:'btn kg-graph-ask'}));
 const script=src=>new Promise((ok,no)=>{const s=el('script',{src:url(src)});s.onload=ok;s.onerror=()=>no(new Error('本地文件不可用：'+src));document.head.append(s)});let active=false,weakTerms=new Set(),loaded=null;
 function mark(){for(const b of document.querySelectorAll('#list [data-go],#plot [data-go],#info [data-go]')){const on=active&&weakTerms.has(b.dataset.go);b.classList.toggle('kg-weak-node',on);if(on&&!b.querySelector('.kg-weak-badge'))b.append(el('small',{class:'kg-weak-badge'},'薄弱'));else if(!on)b.querySelector('.kg-weak-badge')?.remove()}}
 const show=btn('标出薄弱点',async()=>{show.disabled=true;try{if(!active){loaded=loaded||Promise.all([window.Study||script('state.js'),window.KG?.Q||script('data.js')]);await loaded;const w=await window.Study.entries('weak:'),m=await window.Study.entries('mastery:');weakTerms=new Set();for(const [key,v] of Object.entries(w)){const id=key.slice(5);if(v===true&&(!Object.hasOwn(m,'mastery:'+id)||m['mastery:'+id]==='weak'))for(const k of window.KG.Q[id]?.main||[])weakTerms.add(k)}
 for(const [key,v] of Object.entries(m))if(v==='weak')for(const k of window.KG.Q[key.slice(8)]?.main||[])weakTerms.add(k)}
 active=!active;show.textContent=active?'隐藏薄弱点（'+weakTerms.size+'）':'标出薄弱点';show.setAttribute('aria-pressed',String(active));mark()}catch(e){loaded=null;show.textContent='重试薄弱点';show.title=e.message}finally{show.disabled=false}},{class:'btn kg-heat','aria-pressed':'false'});if(controls)controls.append(show);
 let timer;new MutationObserver(rs=>{if(active&&rs.some(r=>[...r.addedNodes].some(n=>n.nodeType===1&&!n.matches('.kg-weak-badge,.kg-formula,*[class^="mjx"]')))){clearTimeout(timer);timer=setTimeout(mark,0)}}).observe(document.querySelector('main')||document.body,{childList:true,subtree:true})
}

function selectionV13(root, { slug, atReader }) {
 // Stable reader-only positions. The canonical textbook anchor remains the source identity.
 const mathSel='.display-math,.math,[data-kg-tex]';
 const blockSel='p,li,h2,h3,h4,.para,.indentpara,.question-text,.part-title,.conclusion-head,.sub-label,figcaption';
 const controls='script,style,nav,button,input,textarea,select,[hidden],mjx-assistive-mml,.kg-skip-math';
 const rowsSel='mjx-mtr,mjx-mlabeledtr';
 const prefix='kgq-',len=s=>Array.from(s).length;
 const anchors=new WeakMap(), targets=new Map();
 const ancestor=(n)=>n.nodeType===1?n:n.parentElement;
 const source=(n)=>n.dataset.kgSource||n.dataset.kgTex||n.textContent;
 const extend=(x)=>{ x=String(x||'').trim(); return /^(?:\\\(|\\\[|\$)/.test(x)?x:'\\('+x+'\\)' };
 const owner=(n)=>{const id=atReader(n)||'',hash=(id.includes('#')?id.slice(id.indexOf('#')+1):id)||'content';return {id,hash}};
 function index(){
  const counts=new Map();targets.clear();
  const list=root.querySelectorAll(mathSel+','+blockSel);
  for(const node of list){
   if(node.closest(controls))continue;
   const math=node.matches(mathSel);
   if(node.parentElement?.closest(mathSel))continue;
   const {hash}=owner(node),key=hash+'-'+(math?(node.matches('.display-math,.kg-formula-block')?'m':'i'):'p'),n=1+(counts.get(key)||0);
   counts.set(key,n);const a=prefix+key+n;anchors.set(node,a);targets.set(a,node);
  }
 }
 function toSource(){
  const a=new URLSearchParams(location.search).get('kgq');
  if(!a||!/^kgq-(?:content|supp-\d{1,4}|q-\d{1,4}(?:-s\d{1,3})?)-[pmi]\d{1,4}(?:-r\d{1,3})?$/.test(a))return;
  const focus=()=>{index();const [,part]=/^(.*?)(?:-r(\d+))?$/.exec(a);let target=targets.get(part);
   if(target&&part!==a)target=mathRows(target)[Number(a.slice(part.length+2))-1]||target;
   if(target){root.querySelector('[data-kgq-current]')?.removeAttribute('data-kgq-current');target.dataset.kgqCurrent='1';target.style.outline='2px solid #43857b';target.style.outlineOffset='4px';target.scrollIntoView({block:'center'});}
  };
  window.addEventListener('load',focus,{once:true});
  // Local MathJax may finish after the native hash scroll.
  (window.MathJax?.startup?.promise||Promise.resolve()).then(()=>requestAnimationFrame(focus)).catch(()=>{});
 }
 function mathRows(n){const table=n.querySelector('mjx-mtable');return table?[...table.querySelectorAll(rowsSel)].filter(r=>r.closest('mjx-mtable')===table):[]}
 function splitAligned(raw){
  const s=String(raw||'').trim().replace(/^(?:\\\[|\\\(|\$\$|\$)\s*/,'').replace(/\s*(?:\\\]|\\\)|\$\$|\$)$/,'').trim();
  const m=/^\\begin\{(aligned|gathered|alignedat)\}(\{[1-9]\d*\})?([\s\S]*?)\\end\{\1\}$/.exec(s);
  if(!m||m[1]==='alignedat'&&!m[2]||m[1]!=='alignedat'&&m[2])return null;
  const body=m[3],rows=[];let depth=0,env=0,start=0;
  for(let i=0;i<body.length;i++){const k=body[i];if(k==='\\'){
    const e=/^\\(begin|end)\{[^}]+\}/.exec(body.slice(i));
    if(e){env+=e[1]==='begin'?1:-1;i+=e[0].length-1;continue}
    if(body[i+1]==='\\'&&!depth&&!env){
     rows.push(body.slice(start,i).trim());i++;const opts=/^\*?(?:\[[^\]\n]+\])?/.exec(body.slice(i+1))[0];i+=opts.length;start=i+1;continue;
    }
    if(/[{}\\]/.test(body[i+1]||' '))i++;
   }else if(k==='{')depth++;else if(k==='}')depth--;
  }
  rows.push(body.slice(start).trim());if(depth||env||rows.some(x=>!x))return null;
  return {env:m[1],count:m[2]||'',rows};
 }
 const rowTex=(m,t)=>'\\[\\begin{'+m.env+'}'+m.count+' '+t+'\\end{'+m.env+'}\\]';
 function capture(range) {
  if(!range||range.collapsed||!root.contains(range.startContainer)||!root.contains(range.endContainer))return null;
  const inside=ancestor(range.commonAncestorContainer);
  if(!inside||inside.closest(controls))return null;
  index();
  const all=[],group=new Map();let uncertain=false,snapped=false;
  const isTouch=(n)=>{try{return range.intersectsNode(n)}catch{return false}};
  function put(el,value,anchor,partial,kind='text'){
   if(!value)return;
   const {id,hash}=owner(el),key=id||'@'+hash;
   let s=group.get(key);
   if(!s){s={id:id||undefined,href:'reader/'+slug+'.html#'+hash,blocks:[],source_length:0};all.push(s);group.set(key,s)}
   const prev=s.blocks.at(-1);
   if(prev&&prev.anchor===anchor&&prev.kind==='text'&&kind==='text')prev.text+=value;
   else s.blocks.push({anchor,text:value,partial:!!partial,kind});
  }
  function visitMath(m){
   const raw=source(m)?.trim();if(!raw)return;
   const anchor=anchors.get(m);if(!anchor)return;
   if(range.startContainer===m&&range.endContainer===m&&range.startOffset===0&&range.endOffset===m.childNodes.length){
    put(m,extend(raw),anchor,false,'math');return
   }
   const rendered=m.querySelector('mjx-container')||m,d=document.createRange();d.selectNodeContents(rendered);
   const a=range.compareBoundaryPoints(Range.START_TO_START,d),b=range.compareBoundaryPoints(Range.END_TO_END,d);
   if(a<=0&&b>=0){put(m,extend(raw),anchor,false,'math');return}
   const uiRows=mathRows(m),parsed=splitAligned(raw);
   if(uiRows.length>1){
    if(!parsed||parsed.rows.length!==uiRows.length){uncertain=true;return}
    const visible=uiRows.map((r,i)=>isTouch(r)?i:-1).filter(i=>i>=0);
    if(!visible.length){uncertain=true;return}
    if(visible.length===uiRows.length){put(m,extend(raw),anchor,false,'math');return}
    snapped=true;for(const row of visible)put(m,rowTex(parsed,parsed.rows[row]),anchor+'-r'+(row+1),true,'math');
   }else if(parsed?.rows.length>1){uncertain=true}
   else {snapped=true;put(m,extend(raw),anchor,true,'math')}
  }
  function walk(n){
   if(!isTouch(n))return;
   if(n.nodeType===3){
    let a=n===range.startContainer?range.startOffset:0,b=n===range.endContainer?range.endOffset:n.length;
    const el=n.parentElement,par=el?.closest(blockSel)||el;
    if(!el||!par||a===b)return;
    put(el,n.data.slice(a,b),anchors.get(par)||'',a>0||b<n.length);
    return
   }
   if(n.nodeType!==1||n.closest(controls))return;
   if(n.matches(mathSel)){visitMath(n);return}
   if(n.nodeName==='BR'){const p=n.closest(blockSel);put(n,'\n',anchors.get(p)||'',false);return}
   for(const ch of n.childNodes)walk(ch)
  }
  walk(inside.closest(mathSel)||inside);
  for(const s of all){s.blocks=s.blocks.map(({kind,...p})=>({...p,text:p.text.trim()})).filter(x=>x.text);
   s.text=s.blocks.map(p=>p.text).join('\n');s.source_length=len(s.text)}
  const spans=all.filter(x=>x.text);
  if(uncertain)return {error:'这组公式请整块选中，或分开选择各条公式。'};
  if(!spans.length)return null;
  if(spans.length>4||spans.some(s=>s.blocks.length>24||s.source_length>6000)||spans.reduce((n,s)=>n+s.source_length,Math.max(0,spans.length-1)*2)>12000)return {error:'选区过长，请缩小范围或分几次提问。'};
  return {entry:{id:spans[0].id,text:spans[0].text,sourceHref:spans[0].href,source:document.title,selection_spans:spans,selectionSnap:snapped}};
 }
 toSource();
 return {capture,splitAligned};
}

window.KGDrawer={open,close};})();
