/* V13: render only local evidence and distinguish links actually cited from other reading. */
(()=>{'use strict';
const groupNames={knowledge:'教材知识点',exercise:'教材习题',exam:'真题原卷',other:'其他资料'};
const string=(x,limit=8000)=>typeof x==='string'?x.trim().slice(0,limit):'';
const list=x=>Array.isArray(x)?x:[];
const names=['knowledge','exercise','exam','other'];
const anchor=/^kgq-(?:content|supp-\d{1,4}|q-\d{1,4}(?:-s\d{1,3})?)-[pmi]\d{1,4}(?:-r\d{1,3})?$/;
function sectionOf(raw,href='',hint=''){
 const path=href.split('#')[0],f=href.split('#')[1]||'',t=String(raw||'')+' '+String(hint||'');
 if(/\.pdf$/i.test(path)&&!/^https:/.test(href))return 'exam';
 if(path.startsWith('reader/')){
  if(/^q-\d+/.test(f))return 'exercise';
  if(/^supp-\d+/.test(f)||f==='content'||/(?:knowledge|supplement|教材知识|补充结论|教材术语|节首)/i.test(t))return 'knowledge';
  if(/(?:exercise|教材习题|教材原题)/i.test(t))return 'exercise';
  return 'knowledge';
 }
 if(/^(?:knowledge|book_knowledge|textbook_knowledge|book_supplement|textbook_supplement)$/.test(raw))return 'knowledge';
 if(/^(?:exercise|book_exercise|textbook_exercise|textbook_question)$/.test(raw))return 'exercise';
 if(/^(?:exam|exam_paper|exam_case|original_exam)$/.test(raw))return 'exam';
 return 'other';
}
function normalise(raw,c,used,knownHref,external){
 const byKey=new Map(), notes=new Map(names.map(k=>[k,new Set()]));
 const add=(x,hint='')=>{
  const id=string(x?.id,180),known=c.get(id),requestedRole=string(x?.role,20),origin=known?.href||x?.href;
  const local=knownHref(origin), ext=!local&&x?.kind==='external_reference'?external(x):null;
  const href=local||ext?.href||'',title=known?.label||string(x?.title||x?.label,300)||ext?.label||'';
  if(!href||!title)return;
  const kind=sectionOf(x?.kind,href,hint),cid=known?.id||id,role=cid&&used.has(cid)?'cited':requestedRole==='selected'?'selected':'retrieved';
  const key=href;let old=byKey.get(key);const excerpt=string(x?.excerpt,3500);
  if(!old){byKey.set(key,{id:cid,title,href,kind,role,excerpt,external:!!ext});return}
  if(role==='cited'&&old.role!=='cited')byKey.set(key,{...old,id:cid,title,role,excerpt:excerpt||old.excerpt});
  else if(!old.excerpt&&excerpt)old.excerpt=excerpt;
 };
 for(const g of list(raw).slice(0,15)){
  const hint=string(g?.id,70)+' '+string(g?.title,70);
  for(const x of list(g?.items).slice(0,48))add(x,hint);
  const k=sectionOf(g?.id,'',hint), ns=typeof g?.notes==='string'?[g.notes]:list(g?.notes);
  for(const n of ns.slice(0,10)){const s=string(typeof n==='string'?n:n?.text,3500);if(s)notes.get(k).add(s)}
 }
 for(const x of c.values())add(x);
 return names.map(id=>({id,title:groupNames[id],items:[...byKey.values()].filter(x=>x.kind===id),notes:[...notes.get(id)]})).filter(g=>g.items.length||g.notes.length);
}
function combine(answers, supplied, note, knownHref){
 const groups=new Map(names.map(id=>[id,{id,title:groupNames[id],items:new Map(),notes:new Set()}]));
 const allowedExternal=(x)=>{try{const u=new URL(x.href);return x.external===true&&u.origin==='https://dlmf.nist.gov'&&!u.username&&!u.password&&!u.search&&/^\/\d+(?:\.\d+)+(?:\.E\d+)?$/.test(u.pathname)&&(!u.hash||/^#E\d+$/.test(u.hash))}catch{return false}};
 const canonical=(href)=>knownHref(href)||'';
 const add=(x)=>{
  if(!x||!string(x.title||x.label))return;
  const local=canonical(x.href),external=allowedExternal(x),href=local||external&&x.href;
  if(!href)return;
  const k=sectionOf(x.kind,href),g=groups.get(k),p={...x,href,title:x.title||x.label,external};
  const old=g.items.get(href);
  if(!old||old.role!=='cited'&&p.role==='cited')g.items.set(href,p);
 };
 const remarks=(id,n)=>{if(string(n))groups.get(groups.has(id)?id:'other').notes.add(n)};
 for(const a of answers){
  if(!a)continue;
  if(Array.isArray(a.source_groups)){for(const g of a.source_groups){for(const x of list(g.items))add(x);for(const n of list(g.notes))remarks(g.id,n)}}
  else{
   const cited=new Set([...list(a.paragraphs),...list(a.supplement?.paragraphs),...list(a.advice?.paragraphs)].flatMap(p=>list(p.source_ids)));
   for(const x of list(a.citations))add({...x,role:cited.has(x.id)&&!a.fallback?'cited':'retrieved'});
  }
  if(a.frequency_view?.focus)add({...a.frequency_view.focus,role:'selected'});
  for(const x of list(a.external_references))add({...x,external:true,role:'retrieved'});
  remarks('other',a.scope_note);
  for(const p of list(a.reference_notes)){if(p?.text)remarks(p.group||'other',p.text)}
 }
 for(const x of list(supplied))add({...x,role:'retrieved'});
 remarks('other',note);
 return [...groups.values()].map(g=>({...g,items:[...g.items.values()],notes:[...g.notes]})).filter(g=>g.items.length||g.notes.length);
}
function numbering(items){
 const numbers=new Map();
 for(const x of items)if(x.href&&!numbers.has(x.href))numbers.set(x.href,numbers.size+1);
 return numbers;
}
// Number the *rendered* citations, not the retrieval/provider array. This also handles
// repeated destinations under different evidence IDs, legacy paragraphs, reviews, and saved turns.
function numberTurn(bubble,groups){
 const links=[...bubble.querySelectorAll('sup.qa-inline-citation a[data-source-href], .cites a[data-source-href]')];
 const numbers=numbering(links.map(el=>({href:el.dataset.sourceHref})));
 for(const el of links){
  const href=el.dataset.sourceHref,label='['+numbers.get(href)+']';
  el.textContent=label;
  const accessible=el.getAttribute('aria-label')||'';
  if(accessible)el.setAttribute('aria-label',accessible.replace(/^\[\d+\]/,label));
 }
 // Unused retrievals still belong in the collapsed list, after references actually read.
 for(const group of groups)for(const item of group.items)if(item.href&&!numbers.has(item.href))numbers.set(item.href,numbers.size+1);
 return numbers;
}
function render(groups,{node,rich,sourceLink,numbers=new Map()}){
 if(!groups?.length)return null;
 const d=node('details',null,'refs reference-panel'),n=groups.reduce((t,g)=>t+g.items.length,0);
 d.append(node('summary',n?'参考资料（'+n+'）':'参考资料'));
 const box=node('div',null,'reference-groups');
 // List cited sources in their first-use order, then the other material.
 const entries=new Map(),ol=node('ol',null,'reference-group');
 for(const g of groups)for(const x of g.items){
  if(!entries.has(x.href))entries.set(x.href,{x,g});
  if(!numbers.has(x.href))numbers.set(x.href,numbers.size+1);
 }
 for(const [href,{x,g}] of [...entries].sort(([l],[r])=>numbers.get(l)-numbers.get(r))){
  const li=node('li',null,'reference-item'),row=node('div',null,'reference-item-title');
  li.dataset.kind=g.id;li.dataset.role=x.role;
  let a;if(x.external){a=rich('a',x.title);a.href=href;a.target='_blank';a.rel='noopener noreferrer'}else a=sourceLink({...x,label:x.title});
  row.append(node('span','['+numbers.get(href)+']','reference-number'),a);
  li.append(row);
  if(x.excerpt)li.append(rich('p',x.excerpt,'reference-excerpt'));
  ol.append(li)
 }
 if(entries.size)box.append(ol);
 for(const g of groups)for(const n of g.notes)box.append(rich('p',n,'reference-note'));
 d.querySelector('summary').textContent=entries.size?'参考资料（'+entries.size+'）':'参考资料';
 d.append(box);return d
}
window.KGReferencesV13={normalise,combine,render,anchor,numbering,numberTurn};
})();
