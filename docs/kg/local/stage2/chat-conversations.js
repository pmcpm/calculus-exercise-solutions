/* Browser-local conversation continuity and title/deletion metadata.
   Chat content keeps its existing storage key and version. Receipts are never edited here. */
(()=>{'use strict';
const account=window.Study?.identity(),scope=account?'study.'+account+'.':'';
const KEY=scope+'gsq.study.chats.v4',LEGACY=scope+'stage2-book-chat.v3',NAME=scope+'gsq.study.chat-name.v1:',GONE=scope+'gsq.study.chat-deleted.v1:',LOCK=scope+'gsq.study.chat-io.v1:';
const REPLAY_MS=30*60*1000+5000, memoryDeleted=new Set(),memoryTitles=new Map(),localOps=new Set();
const id=()=>globalThis.crypto?.randomUUID?.()||Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)+'-'+Math.random().toString(36).slice(2);
const validId=x=>typeof x==='string'&&/^[a-zA-Z\d_-]{8,100}$/.test(x);
const obj=x=>x&&typeof x==='object'&&!Array.isArray(x);
function readKey(area,key){try{return window[area].getItem(key)}catch{return null}}
function readFrom(area,key=KEY){try{const d=JSON.parse(readKey(area,key)||'null');return obj(d)?d:null}catch{return null}}
function writeBoth(key,value){let a=false,b=false;try{localStorage.setItem(key,value);a=true}catch{}try{sessionStorage.setItem(key,value);b=true}catch{}return a||b}
function eraseBoth(key){try{localStorage.removeItem(key)}catch{}try{sessionStorage.removeItem(key)}catch{}}
function deleted(k){return validId(k)&&(memoryDeleted.has(k)||!!readKey('localStorage',GONE+k)||!!readKey('sessionStorage',GONE+k))}
function nameInfo(k){
 if(!validId(k))return null;
 const old=readFrom('localStorage',NAME+k),other=readFrom('sessionStorage',NAME+k),now=memoryTitles.get(k);
 return [now,old,other].filter(x=>obj(x)&&typeof x.title==='string'&&x.title&&Number.isFinite(x.updated)).sort((a,b)=>b.updated-a.updated)[0]||null
}
function withTitle(v){const n=nameInfo(v?.conversation_id);if(n){v.title=n.title;v.title_edited=true}return v}
function validDialog(d,k){return validId(k)&&obj(d)&&d.conversation_id===k&&Array.isArray(d.items)}
function current(){
 const x=readFrom('localStorage'),y=readFrom('sessionStorage'),d=(x&&(!y||x.updated>=y.updated)?x:y)||{updated:0,active:null,dialogs:{}};
 d.dialogs=obj(d.dialogs)?d.dialogs:{};for(const k of Object.keys(d.dialogs)){
  if(deleted(k)||!validDialog(d.dialogs[k],k))delete d.dialogs[k];
 }
 if(!Object.hasOwn(d.dialogs,d.active))d.active=null;
 return d
}
function saveAll(d){d.updated=Math.max(Date.now(),(Number(d.updated)||0)+1);return writeBoth(KEY,JSON.stringify(d))}
function trim(t){const x={...t};if(Array.isArray(x.answer?.paths)&&x.answer.paths.length>60)x.answer={...x.answer,paths:x.answer.paths.slice(0,60)};return x}
function newestFocus(a,b){
 const valid=x=>x&&Number.isSafeInteger(x.turn_no)&&x.turn_no>0&&Number.isFinite(x.receivedAt)&&x.receipt&&typeof x.receipt==='object'&&!Array.isArray(x.receipt);
 if(!valid(a))return valid(b)?b:null;
 if(!valid(b))return a;
 return a.turn_no!==b.turn_no?(a.turn_no>b.turn_no?a:b):(a.receivedAt>=b.receivedAt?a:b)
}
function make(version){return {conversation_id:id(),version,items:[],context:[],draft:'',mode:'answer',supplement:false,title:'新对话',updated:Date.now(),seq:0,lastStart:'',focus:null}}
function newest(d,version){
 return Object.values(d.dialogs).filter(v=>v.version===version).sort((a,b)=>b.updated-a.updated)[0]||null
}
function get(version){
 const s=current();let dlg=s.dialogs?.[s.active];
 if(dlg?.version===version)return withTitle(dlg);
 dlg=newest(s,version);if(dlg){s.active=dlg.conversation_id;saveAll(s);return withTitle(dlg)}
 const legacy=readFrom('sessionStorage',LEGACY);dlg=make(version);
 if(!s.migrated&&legacy?.version===version&&Array.isArray(legacy.turns)){
  dlg.items=legacy.turns.slice(-20).map((a,i)=>({turn_id:id(),turn_no:i+1,question:String(a.question||'已保存的问题'),context:Array.isArray(a.context_labels)?a.context_labels:[],mode:a.request_mode||'answer',supplement:!!a.supplement,answer:a,run:{state:'finished'},createdAt:Date.now()-(20-i)}));
  dlg.seq=dlg.items.length;dlg.context=Array.isArray(legacy.context)?legacy.context:[];if(dlg.items.length)dlg.title=dlg.items[0].question.slice(0,26)
 }
 s.migrated=true;s.dialogs[dlg.conversation_id]=dlg;s.active=dlg.conversation_id;saveAll(s);return dlg
}
function persist(dlg,active=true){
 const k=dlg?.conversation_id;if(!validId(k)||deleted(k))return false;
 const d=current(),past=d.dialogs[k];
 if(past&&past.updated>dlg.updated&&past.items?.length){
  // Newer receipts in another open view of the same conversation win.
  const by=new Map(past.items.map(z=>[z.turn_id,z]));
  for(const a of dlg.items){const b=by.get(a.turn_id);if(!b||Number(a.revisedAt||a.createdAt)>=Number(b.revisedAt||b.createdAt))by.set(a.turn_id,a)}
  dlg.items=[...by.values()].sort((a,b)=>a.turn_no-b.turn_no||(a.createdAt||0)-(b.createdAt||0));dlg.seq=Math.max(dlg.seq,past.seq||0)
 }
 dlg.focus=newestFocus(dlg.focus,past?.focus);withTitle(dlg);
 dlg.updated=Math.max(Date.now(),(Number(d.updated)||0)+1);
 d.dialogs[k]={...dlg,items:dlg.items.slice(-40).map(trim)};if(active||!d.active)d.active=k;
 const old=Object.entries(d.dialogs).filter(([i])=>i!==d.active).sort((a,b)=>b[1].updated-a[1].updated);
 for(const [i] of old.slice(7))delete d.dialogs[i];
 if(deleted(k))return false;
 if(saveAll(d))return true;
 // When close to quota, keep the conversation and its recent readable history.
 for(const [i] of old.slice(3))delete d.dialogs[i];
 if(d.dialogs[k])d.dialogs[k].items=d.dialogs[k].items.slice(-20).map(z=>({...z,answer:z.answer?{...z.answer,paths:z.answer.paths?.slice(0,20)||[]}:z.answer}));
 return !deleted(k)&&saveAll(d)
}
function getBy(k,version){if(!validId(k)||deleted(k))return null;const s=current(),v=s.dialogs[k];return v?.version===version?withTitle(v):null}
function inProgress(d,stamp=Date.now()){
 return (d?.items||[]).some(t=>{
  const r=t.run;
  if(!r||!r.dispatched||!['pending','stopped'].includes(r.state))return false;
  const start=Number(r.startedAt)||Number(t.createdAt)||0;
  return start>0&&stamp-start<REPLAY_MS
 })
}
function list(version){return Object.values(current().dialogs).filter(d=>d.version===version).sort((a,b)=>b.updated-a.updated).map(d=>({id:d.conversation_id,title:withTitle(d).title,count:d.items.length,busy:inProgress(d)}))}
function activate(dlg){
 const d=current(),k=dlg?.conversation_id;
 if(!validId(k)||deleted(k))return false;
 if(!d.dialogs[k])return persist(dlg);
 d.active=k;return saveAll(d)
}
function normalizedName(value){
 const name=String(value??'').replace(/[\u0000-\u001f\u007f-\u009f]/g,' ').trim();
 const n=Array.from(name).length;
 return n>=1&&n<=60?name:''
}
function rename(k,version,value){
 const name=normalizedName(value);if(!name)return {ok:false,reason:'invalid'};
 const s=current(),v=s.dialogs[k];
 if(!validId(k)||deleted(k)||v?.version!==version)return {ok:false,reason:'missing'};
 const prior=nameInfo(k),entry={title:name,updated:Math.max(Date.now(),(prior?.updated||0)+1)};
 if(!writeBoth(NAME+k,JSON.stringify(entry)))return {ok:false,reason:'unavailable'};
 memoryTitles.set(k,entry);
 if(deleted(k)){eraseBoth(NAME+k);memoryTitles.delete(k);return {ok:false,reason:'missing'}}
 // Isolated title metadata lets active requests, drafts and prior receipts keep their identity.
 withTitle(v);saveAll(s);
 return {ok:true,title:name}
}
function forgetGraphViews(v){
 // Remove only view state whose answer IDs belong to the conversation being deleted.
 for(const t of v.items)for(const a of [t.answer,t.run?.facts,t.run?.evidence]){
  if(!a?.answer_id||!v.version)continue;
  const prefix='stage2-book-chat.v4:';
  try{
   sessionStorage.removeItem(prefix+'objective:'+v.version+':'+a.answer_id);
   sessionStorage.removeItem(prefix+'explore:'+v.version+':'+a.answer_id);
   for(let i=0;i<Math.min(6,a.objective_parts?.length||0);i++)sessionStorage.removeItem(prefix+'explore:'+v.version+':'+a.answer_id+'-part'+i)
  }catch{}
 }
}
function remove(k,version,selectNext=false){
 const s=current(),v=s.dialogs[k];if(!validId(k)||deleted(k)||v?.version!==version)return {ok:false,reason:'missing'};
 if(inProgress(v))return {ok:false,reason:'busy'};
 if(!writeBoth(GONE+k,String(Date.now())))return {ok:false,reason:'unavailable'};
 memoryDeleted.add(k);memoryTitles.delete(k);eraseBoth(NAME+k);forgetGraphViews(v);
 // Re-read to preserve changes in unrelated conversations. The tombstone makes a stale save harmless.
 const d=current();delete d.dialogs[k];let next=d.dialogs[d.active];if(next?.version!==version)next=newest(d,version);
 if(selectNext||s.active===k){
  if(!next){next=make(version);d.dialogs[next.conversation_id]=next}
  d.active=next.conversation_id
 }
 saveAll(d);
 return {ok:true,next:next?withTitle(next):null}
}
async function exclusive(k,work){
 if(!validId(k)||deleted(k))return {ok:false,reason:'missing'};
 const start=async()=>{
  if(deleted(k))return {ok:false,reason:'missing'};
  if(localOps.has(k))return {ok:false,reason:'busy'};
  localOps.add(k);try{return {ok:true,value:await work()}}finally{localOps.delete(k)}
 };
 if(typeof navigator.locks?.request!=='function')return start();
 let entered=false;
 try{return await navigator.locks.request(LOCK+k,{ifAvailable:true},lock=>{entered=true;return lock?start():{ok:false,reason:'busy'}})}
 catch(e){if(entered)throw e;return start()}
}
function history(dlg,before){
 const rows=[],blocked=new Set();
 for(const t of [...dlg.items].sort((a,b)=>a.turn_no-b.turn_no)){const h=t.history_turn;if(!(t.turn_no<before)||!h||typeof h.receipt!=='string'||h.turn_id!==t.turn_id||h.turn_no!==t.turn_no)continue;
  if(t.stale||t.skipMemory||(h.parent_attempt_id&&blocked.has(h.parent_attempt_id))){blocked.add(h.attempt_id);continue}rows.push(h)}
 const out=[];for(const h of rows.slice(-6).reverse()){if(JSON.stringify([h,...out]).length>5800)break;out.unshift(h)}return out
}
function mutationKey(k){return k===KEY||typeof k==='string'&&(k.startsWith(NAME)||k.startsWith(GONE))}
window.GSQDialogs={id,validId,get,getBy,make,list,persist,activate,rename,remove,deleted,inProgress,exclusive,normalizedName,history,newestFocus,mutationKey,key:KEY};
})();

