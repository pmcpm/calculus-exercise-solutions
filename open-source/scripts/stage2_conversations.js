/* Browser-local conversation continuity. Never turn unverified or replaced answers into request history. */
(()=>{'use strict';
const KEY='gsq.study.chats.v4',LEGACY='stage2-book-chat.v3';
const id=()=>globalThis.crypto?.randomUUID?.()||Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)+'-'+Math.random().toString(36).slice(2);
const validId=x=>typeof x==='string'&&/^[a-zA-Z\d_-]{8,100}$/.test(x);
function readFrom(area,key=KEY){try{const data=JSON.parse(window[area].getItem(key)||'null');return data&&typeof data==='object'?data:null}catch{return null}}
function current(){const x=readFrom('localStorage'),y=readFrom('sessionStorage');return (x&&(!y||x.updated>=y.updated)?x:y)||{updated:0,active:null,dialogs:{}}}
function saveAll(d){let a=false,b=false;d.updated=Date.now();const val=JSON.stringify(d);try{localStorage.setItem(KEY,val);a=true}catch{}try{sessionStorage.setItem(KEY,val);b=true}catch{}return a||b}
function trim(t){const x={...t};if(Array.isArray(x.answer?.paths)&&x.answer.paths.length>60)x.answer={...x.answer,paths:x.answer.paths.slice(0,60)};return x}
function make(version){return {conversation_id:id(),version,items:[],context:[],draft:'',mode:'answer',supplement:false,title:'新对话',updated:Date.now(),seq:0,lastStart:''}}
function get(version){
 const s=current();let dlg=s.dialogs?.[s.active];
 if(dlg?.version!==version||!Array.isArray(dlg.items))dlg=null;
 const legacy=readFrom('sessionStorage',LEGACY);
 if(!dlg){dlg=make(version);
  if(!s.migrated&&legacy?.version===version&&Array.isArray(legacy.turns)){
   dlg.items=legacy.turns.slice(-20).map((a,i)=>({turn_id:id(),turn_no:i+1,question:String(a.question||'已保存的问题'),context:Array.isArray(a.context_labels)?a.context_labels:[],mode:a.request_mode||'answer',supplement:!!a.supplement,answer:a,run:{state:'finished'},createdAt:Date.now()-(20-i)}));
   dlg.seq=dlg.items.length;dlg.context=Array.isArray(legacy.context)?legacy.context:[];if(dlg.items.length)dlg.title=dlg.items[0].question.slice(0,26);
  }
  s.migrated=true;s.dialogs??={};s.dialogs[dlg.conversation_id]=dlg;s.active=dlg.conversation_id;saveAll(s)
 }
 return dlg
}
function persist(dlg,active=true){const d=current();d.dialogs??={};const past=d.dialogs[dlg.conversation_id];if(past&&past.updated>dlg.updated&&past.items?.length){
 // Protect newer receipts when another view of this same chat is still open.
 const by=new Map(past.items.map(z=>[z.turn_id,z]));
 for(const a of dlg.items){const b=by.get(a.turn_id);if(!b||Number(a.revisedAt||a.createdAt)>=Number(b.revisedAt||b.createdAt))by.set(a.turn_id,a)}
 dlg.items=[...by.values()].sort((a,b)=>a.turn_no-b.turn_no||(a.createdAt||0)-(b.createdAt||0));dlg.seq=Math.max(dlg.seq,past.seq||0);
 }
 dlg.updated=Date.now();d.dialogs[dlg.conversation_id]={...dlg,items:dlg.items.slice(-40).map(trim)};if(active||!d.active)d.active=dlg.conversation_id;
 const old=Object.entries(d.dialogs).filter(([k])=>k!==d.active).sort((a,b)=>b[1].updated-a[1].updated);
 for(const [k] of old.slice(7))delete d.dialogs[k];
 if(saveAll(d))return true;
 // A nearly-full browser can keep less visual history without losing the active conversation.
 for(const [k] of old.slice(3))delete d.dialogs[k];
 if(d.dialogs[dlg.conversation_id])d.dialogs[dlg.conversation_id].items=d.dialogs[dlg.conversation_id].items.slice(-20).map(z=>({...z,answer:z.answer?{...z.answer,paths:z.answer.paths?.slice(0,20)||[]}:z.answer}));
 return saveAll(d)
}
function getBy(id,version){const s=current(),v=s.dialogs?.[id];return v?.version===version?v:null}
function list(version){return Object.values(current().dialogs||{}).filter(d=>d.version===version).sort((a,b)=>b.updated-a.updated).map(d=>({id:d.conversation_id,title:d.title,count:d.items.length}))}
function history(dlg,before){
 const rows=[],blocked=new Set();
 for(const t of [...dlg.items].sort((a,b)=>a.turn_no-b.turn_no)){const h=t.history_turn;if(!(t.turn_no<before)||!h||typeof h.receipt!=='string'||h.turn_id!==t.turn_id||h.turn_no!==t.turn_no)continue;
  if(t.stale||t.skipMemory||(h.parent_attempt_id&&blocked.has(h.parent_attempt_id))){blocked.add(h.attempt_id);continue}rows.push(h)}
 const out=[];for(const h of rows.slice(-6).reverse()){if(JSON.stringify([h,...out]).length>5800)break;out.unshift(h)}return out
}
window.GSQDialogs={id,validId,get,getBy,make,list,persist,history,key:KEY};
})();