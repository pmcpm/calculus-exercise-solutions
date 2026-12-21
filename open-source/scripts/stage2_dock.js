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
const style=original?new URL('study-dock.css',loc).href:url('reader-stage.css');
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
const toggle=btn('问答',()=>open(),{id:'kg-dock-toggle','aria-expanded':'false','aria-controls':'kg-dock'}),panel=el('section',{id:'kg-dock',role:'dialog','aria-label':'教材问答'});panel.hidden=true;
const shade=el('div',{id:'kg-dock-shade',hidden:'','aria-hidden':'true'});shade.addEventListener('click',close);
const head=el('div',{class:'kg-dock-head'}),book=el('span',{class:'kg-dock-mark','aria-hidden':'true'},'∫'), heading=el('div',{class:'kg-dock-heading'}),full=a('独立打开 ↗',url('chat.html')),closeBtn=btn('收起',close,{'aria-label':'收起学习助手',class:'kg-dock-close'});
heading.append(el('strong',{},'教材问答'));full.target='_blank';full.rel='noopener';head.append(book,heading,full,closeBtn);
const quick=el('nav',{class:'kg-dock-quick','aria-label':'学习工具'});
for(const [title,href]of [['教材',new URL('../../../docs/index.html',base).href],['知识图谱',url('graph.html')],['自主组卷',url('exam.html')]]){const link=a(title,href);link.target='_blank';link.rel='noopener';link.title='在新标签打开，保留此处对话';quick.append(link)}
const here=btn('引用链接中的题目',()=>{const id=currentID();if(id)open({id})},{title:'仅加入上下文，不会发送问题'});quick.append(here);
const grab=el('div',{id:'kg-dock-resizer',role:'separator',tabindex:'0','aria-orientation':'vertical','aria-label':'调整问答侧栏宽度','aria-controls':'kg-dock','aria-valuemin':330});
const selBtn=btn('加入问答',()=>{const pick=selected;if(pick){open(pick);selected=null;selBtn.hidden=true}},{id:'kg-quote-selection','aria-label':'把选中文字加入问答'});selBtn.hidden=true;
panel.append(grab,head,quick);document.body.append(toggle,selBtn,shade,panel);
let titleButton=null;const mast=reader?$('.masthead nav'):null;
if(mast){titleButton=btn('问答',()=>panel.hidden?open():close(),{class:'kg-title-ask','aria-expanded':'false','aria-controls':'kg-dock','aria-label':'打开教材问答'});mast.prepend(titleButton);if(original)toggle.classList.add('kg-reader-toggle')}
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
function open(ctx){if(ctx?.id||ctx?.text)pending.push(ctx);showHere();
 if(panel.hidden){before=document.activeElement;panel.hidden=false;shade.hidden=false;setWidth(savedWidth);document.body.classList.add('kg-study-open');toggle.hidden=true;toggle.setAttribute('aria-expanded','true');titleButton?.setAttribute('aria-expanded','true');closeBtn.focus({preventScroll:true})}
 if(!frame){frame=el('iframe',{title:'教材问答',class:'kg-chat-frame',src:url('chat.html?embed=1'+(original?'&reader=1':''))});panel.append(frame);frameWait=setTimeout(()=>{if(!ready)fail.hidden=false},14000)}
 full.href=url('chat.html'+(original?'?reader=1':''))+(ctx?.id?'#'+en(ctx.id):'');if(ready)flush()
}
function close(){if(panel.hidden)return;panel.hidden=true;shade.hidden=true;document.body.classList.remove('kg-study-open');toggle.hidden=false;toggle.setAttribute('aria-expanded','false');titleButton?.setAttribute('aria-expanded','false');(before?.isConnected?before:toggle).focus({preventScroll:true})}
function flush(){while(ready&&pending.length){const ctx=pending.shift();try{frame.contentWindow.postMessage({type:'kg-context-add',...ctx},location.protocol==='file:'?'*':location.origin)}catch{pending.unshift(ctx);break}}}
window.addEventListener('message',ev=>{if(ev.source!==frame?.contentWindow||!(location.protocol==='file:'?['null','file://'].includes(ev.origin):ev.origin===location.origin))return;if(ev.data?.type==='kg-chat-ready'){ready=true;fail.hidden=true;clearTimeout(frameWait);flush()}if(ev.data?.type==='kg-chat-close')close()});
window.addEventListener('hashchange',showHere);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!panel.hidden){e.preventDefault();close()}});
document.addEventListener('click',ev=>{if(ev.defaultPrevented||ev.ctrlKey||ev.metaKey||ev.shiftKey||ev.altKey)return;const raw=ev.target.closest?.('[data-ask-raw]'),b=ev.target.closest?.('[data-ask]');if(raw||b){ev.preventDefault();open({id:raw?raw.dataset.askRaw:dec(b.dataset.ask)});return}
 const l=ev.target.closest?.('a[href]');if(l){const u=new URL(l.href);if(u.pathname===new URL('chat.html',base).pathname&&u.origin===loc.origin&&u.hash&&!l.closest('#kg-dock')){ev.preventDefault();open({id:dec(u.hash.slice(1))})}}
});
if(reader){function parent(e){return e.nodeType===1?e:e.parentElement}
 function capture(){const sel=document.getSelection();if(!sel||sel.isCollapsed||!sel.rangeCount)return null;const range=sel.getRangeAt(0),inside=parent(range.commonAncestorContainer);
  if(!inside?.closest('#content,main')||inside.closest('nav,#kg-dock'))return null;
  const f=range.cloneContents();for(const m of f.querySelectorAll('[data-kg-tex]'))m.replaceWith(document.createTextNode(m.dataset.kgSource||m.dataset.kgTex));const single=inside.closest('[data-kg-tex]'),text=(single?.dataset.kgSource||single?.dataset.kgTex||f.textContent||sel.toString()).trim().slice(0,900);if(text.length<2&&/^\s*$/.test(text))return null;
  const a=atReader(parent(range.startContainer)),b=atReader(parent(range.endContainer)),id=(a&&a===b?a:atReader(inside))||'',frag=id.includes('#')?id.split('#')[1]:id;const sourceHref='reader/'+slug+'.html'+(frag?'#'+en(frag):'');
  const rects=range.getClientRects(),rect=rects[rects.length-1]||range.getBoundingClientRect();return {entry:{id:id||undefined,text,source:document.title,sourceHref},rect}
 }
 function place(){const data=capture();if(!data){if(document.activeElement!==selBtn){selBtn.hidden=true;selected=null}return}
  const r=data.rect;if(r.bottom<54||r.top>innerHeight){selBtn.hidden=true;return}selected=data.entry;selBtn.hidden=false;
  selBtn.style.left=Math.max(8,Math.min(innerWidth-selBtn.offsetWidth-8,r.right-selBtn.offsetWidth))+'px';selBtn.style.top=Math.max(58,Math.min(innerHeight-selBtn.offsetHeight-8,r.bottom+8))+'px'
 }
 let task;const slow=()=>{cancelAnimationFrame(task);task=requestAnimationFrame(place)};
 document.addEventListener('selectionchange',slow);document.addEventListener('scroll',()=>{if(!selBtn.hidden)slow()},{passive:true});selBtn.addEventListener('pointerdown',e=>e.preventDefault());
 document.addEventListener('dragstart',e=>{const state=capture();if(!state||!e.dataTransfer)return;e.dataTransfer.setData(MIME,JSON.stringify(state.entry));e.dataTransfer.effectAllowed='copy';selBtn.hidden=true},true);
}
if(graph){const controls=$('#space .bar');if(controls)controls.append(btn('问这个知识点',()=>{const id=currentID();if(id)open({id})},{class:'btn kg-graph-ask'}));
 const script=src=>new Promise((ok,no)=>{const s=el('script',{src:url(src)});s.onload=ok;s.onerror=()=>no(new Error('本地文件不可用：'+src));document.head.append(s)});let active=false,weakTerms=new Set(),loaded=null;
 function mark(){for(const b of document.querySelectorAll('#list [data-go],#plot [data-go],#info [data-go]')){const on=active&&weakTerms.has(b.dataset.go);b.classList.toggle('kg-weak-node',on);if(on&&!b.querySelector('.kg-weak-badge'))b.append(el('small',{class:'kg-weak-badge'},'薄弱'));else if(!on)b.querySelector('.kg-weak-badge')?.remove()}}
 const show=btn('标出薄弱点',async()=>{show.disabled=true;try{if(!active){loaded=loaded||Promise.all([window.Study||script('state.js'),window.KG?.Q||script('data.js')]);await loaded;const w=await window.Study.entries('weak:'),m=await window.Study.entries('mastery:');weakTerms=new Set();for(const [key,v] of Object.entries(w)){const id=key.slice(5);if(v===true&&(!Object.hasOwn(m,'mastery:'+id)||m['mastery:'+id]==='weak'))for(const k of window.KG.Q[id]?.main||[])weakTerms.add(k)}
 for(const [key,v] of Object.entries(m))if(v==='weak')for(const k of window.KG.Q[key.slice(8)]?.main||[])weakTerms.add(k)}
 active=!active;show.textContent=active?'隐藏薄弱点（'+weakTerms.size+'）':'标出薄弱点';show.setAttribute('aria-pressed',String(active));mark()}catch(e){loaded=null;show.textContent='重试薄弱点';show.title=e.message}finally{show.disabled=false}},{class:'btn kg-heat','aria-pressed':'false'});if(controls)controls.append(show);
 let timer;new MutationObserver(rs=>{if(active&&rs.some(r=>[...r.addedNodes].some(n=>n.nodeType===1&&!n.matches('.kg-weak-badge,.kg-formula,*[class^="mjx"]')))){clearTimeout(timer);timer=setTimeout(mark,0)}}).observe(document.querySelector('main')||document.body,{childList:true,subtree:true})
}window.KGDrawer={open,close};})();
