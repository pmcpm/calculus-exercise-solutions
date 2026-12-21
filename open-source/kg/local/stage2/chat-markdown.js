/* Safe Markdown for the unified textbook answer. No model HTML is interpreted. */
(()=>{'use strict';
const D='\x1d',END='\x1e',BACK=String.fromCharCode(96),FENCE=BACK.repeat(3),states=new WeakMap(),MAX=160000;
const el=(tag,cls)=>{const x=document.createElement(tag);if(cls)x.className=cls;return x};
const escapeAt=(s,i)=>{let n=0;while(i&&s[--i]==='\\')n++;return n%2!==0};
function close(s,token,start){
 for(let at=s.indexOf(token,start);at>=0;at=s.indexOf(token,at+token.length)){
  if(!escapeAt(s,at)&&(token!=='$'||s[at-1]!=='$'&&s[at+1]!=='$'))return at;
 }
 return -1;
}
const quote=s=>String(s||'').replace(/[\x1d\x1e\u0000]/g,'');
function protect(raw,live){
 const s=quote(raw),tokens=[],segments=[];let i=0,start=0;
 const put=(at,end,kind,text,display=false)=>{
  segments.push(s.slice(start,at),D+tokens.length+END);tokens.push({kind,text,display});start=end;i=end;
 };
 while(i<s.length){
  if(s[i]==='<'){
   const tag=/^<\/?[A-Za-z][A-Za-z0-9-]*(?:[ \t]+[^<>\n]*)?\s*\/?>/.exec(s.slice(i));
   if(tag){put(i,i+tag[0].length,'literal',tag[0]);continue}
  }
  if(s.startsWith(FENCE,i)&&(i===0||s[i-1]==='\n')){
   const head=s.indexOf('\n',i+3);
   if(head<0){put(i,s.length,live?'pending':'code',s.slice(i+3),true);break}
   const end=s.indexOf('\n'+FENCE,head);
   if(end<0){put(i,s.length,'code',s.slice(head+1),true);break}
   put(i,end+4,'code',s.slice(head+1,end),true);continue
  }
  if(s[i]===BACK&&!escapeAt(s,i)){
   const j=close(s,BACK,i+1);
   if(j>i+1&&!s.slice(i,j).includes('\n')){put(i,j+1,'code',s.slice(i+1,j));continue}
  }
  let left='',right='',display=false;
  if(s.startsWith('\\[',i)&&!escapeAt(s,i)){left='\\[';right='\\]';display=true}
  else if(s.startsWith('\\(',i)&&!escapeAt(s,i)){left='\\(';right='\\)'}
  else if(s.startsWith('$$',i)&&!escapeAt(s,i)){left='$$';right='$$';display=true}
  else if(s[i]==='$'&&s[i-1]!=='$'&&!escapeAt(s,i)){left='$';right='$'}
  if(left){
   const e=close(s,right,i+left.length);
   if(e>=i+left.length&&s.slice(i+left.length,e).trim()&&(display||!s.slice(i+left.length,e).includes('\n'))){
    put(i,e+right.length,'math',(display?'\\[':'\\(')+s.slice(i+left.length,e)+(display?'\\]':'\\)'),display);continue
   }
   if(e<0&&live){put(i,s.length,'pending','',display);break}
  }
  i++;
 }
 segments.push(s.slice(start));return {text:segments.join(''),tokens};
}
function inline(host,raw,env,depth=0){
 const {tokens,km,link,live}=env;
 if(depth>5){host.append(raw);return}
 const finder=/(?:\x1d(\d{1,7})\x1e)|(\[E\d{1,4}(?:\s*[,，]\s*E\d{1,4})*\])|(?:\*\*([^*\n]+)\*\*|__([^_\n]+)__)|(?:\*([^*\n]+)\*)|(?:\[([^\]\n]{1,200})\]\(([^\n)]{1,800})\))/g;
 let idx=0,m;
 const text=s=>{if(!s)return;if(km)km.append(host,s);else host.append(s)};
 while((m=finder.exec(raw))){
  text(raw.slice(idx,m.index));idx=finder.lastIndex;
  if(m[1]!=null){const t=tokens[+m[1]];
   if(!t)continue;
   if(t.kind==='math'){if(km)km.append(host,t.text,{clean:false});else{const c=el('code');c.textContent=t.text;host.append(c)}}
   else if(t.kind==='code'){const c=el('code');c.textContent=t.text;host.append(c)}
   else if(t.kind==='literal')host.append(t.text);
   else if(t.kind==='pending'){const c=el('span','qa-math-pending');c.textContent='…';c.setAttribute('aria-label','公式正在输出');host.append(c)}
  }else if(m[2]){
   // Evidence is resolved only against the server's locally verified map, never a model URL.
   for(const label of m[2].match(/E\d{1,4}/g)||[]){const ref=link?.(label);if(ref)host.append(ref)}
  }else if(m[3]||m[4]||m[5]){
   const x=el(m[5]?'em':'strong');inline(x,m[3]||m[4]||m[5],env,depth+1);host.append(x)
  }else if(m[6]){
   // Plain model Markdown links display their label; verified evidence links are added above.
   inline(host,m[6],env,depth+1)
  }
 }
 // A split citation streamed in chunks is not a user-facing citation.
 text(live?raw.slice(idx).replace(/\[E\d{0,4}(?:\s*[,，]\s*E?\d{0,4})*$/,''):raw.slice(idx));
}
const bullet=s=>/^([ ]{0,3})([-+*]|\d+[.)])\s+(.+)$/.exec(s);
const heading=s=>/^(#{1,6})\s+(.+?)\s*#*$/.exec(s);
const tableLine=s=>s.trim().replace(/^\||\|$/g,'').split('|').map(c=>c.trim());
const divider=s=>/^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$/.test(s);
function markdown(raw,opt={}){
 const {text,tokens}=protect(raw,opt.live),env={...opt,tokens},fragment=document.createDocumentFragment(),lines=text.replace(/\r\n?/g,'\n').split('\n');
 for(let i=0;i<lines.length;){
  const line=lines[i],trim=line.trim();if(!trim){i++;continue}
  const token=/^\x1d(\d+)\x1e$/.exec(trim),t=token&&tokens[+token[1]],h=heading(line),b=bullet(line);
  if(t?.kind==='code'&&t.display){const p=el('pre','qa-code');inline(p,trim,env);fragment.append(p);i++;continue}
  if(t?.display){const p=el('div','qa-display');inline(p,trim,env);fragment.append(p);i++;continue}
  if(h){const p=el('h'+Math.min(6,h[1].length+2),'qa-heading');inline(p,h[2],env);fragment.append(p);i++;continue}
  if(b){
   const ordered=/^\d/.test(b[2]),p=el(ordered?'ol':'ul','qa-list');let v;
   if(ordered&&parseInt(b[2],10)>1)p.start=Math.min(9999,parseInt(b[2],10));
   while(i<lines.length&&(v=bullet(lines[i]))&&/^\d/.test(v[2])===ordered){const x=el('li');inline(x,v[3],env);p.append(x);i++}
   fragment.append(p);continue
  }
  if(line.includes('|')&&divider(lines[i+1]||'')){
   const outer=el('div','qa-table-wrap'),table=el('table','qa-table'),head=el('thead'),body=el('tbody'),labels=tableLine(line);
   function add(row,parent,tag){const tr=el('tr');for(const c of row.slice(0,20)){const td=el(tag);if(tag==='th')td.scope='col';inline(td,c,env);tr.append(td)}parent.append(tr)}
   add(labels,head,'th');i+=2;
   while(i<lines.length&&lines[i].includes('|')&&tableLine(lines[i]).length===labels.length)add(tableLine(lines[i++]),body,'td');
   table.append(head,body);outer.append(table);fragment.append(outer);continue
  }
  if(/^\s*>/.test(line)){
   const p=el('blockquote','qa-quote');const seq=[];
   while(i<lines.length&&/^\s*>/.test(lines[i]))seq.push(lines[i++].replace(/^\s*>\s?/, ''));
   inline(p,seq.join('\n'),env);fragment.append(p);continue
  }
  if(/^\s*[-*_]{3,}\s*$/.test(line)){fragment.append(el('hr','qa-rule'));i++;continue}
  const para=el('p','rich');const seq=[line];i++;
  while(i<lines.length&&lines[i].trim()&&!bullet(lines[i])&&!heading(lines[i])&&!/^\s*>/.test(lines[i])&&!/^\x1d\d+\x1e$/.test(lines[i].trim())&&!(lines[i].includes('|')&&divider(lines[i+1]||'')))seq.push(lines[i++]);
  inline(para,seq.join('\n').replace(/ {2,}\n/g,'\n'),env);fragment.append(para)
 }
 return fragment
}
function cut(s){
 // Close once complete token/paragraph boundaries are known; preserve unclosed alignment/fences.
 const {tokens}=protect(s,true);if(tokens.at(-1)?.kind==='pending'||s.split(FENCE).length%2===0)return -1;
 return s.lastIndexOf('\n\n')
}
function preview(root,raw,opt={}){
 let x=states.get(root);
 if(!x){const stable=el('div','qa-stream-complete'),tail=el('div','qa-stream-tail');root.replaceChildren(stable,tail);x={stable,tail,last:'',committed:'',task:0};states.set(root,x)}
 x.next=quote(raw).slice(0,MAX);if(x.task)return;
 x.task=requestAnimationFrame(()=>{x.task=0;if(!root.isConnected)return;
  const s=x.next;if(s===x.last)return;x.last=s;
  if(!s.startsWith(x.committed)){x.stable.replaceChildren();x.committed=''}
  const rest=s.slice(x.committed.length),at=cut(rest);
  if(at>=0){
   const part=rest.slice(0,at+2),stableBefore=protect(part,true);
   if(stableBefore.tokens.at(-1)?.kind!=='pending'&&part.split(FENCE).length%2!==0){x.stable.append(markdown(part,opt));x.committed+=part}
  }
  x.tail.replaceChildren(markdown(s.slice(x.committed.length),{...opt,live:true}));
  opt.after?.()
 })
}
window.KGChatMarkdown={markdown,preview,maxLength:MAX};
})();
