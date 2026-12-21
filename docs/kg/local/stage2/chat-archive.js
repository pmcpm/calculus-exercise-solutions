/* Keep only finished questions and readable answers. Credentials, selected passages
   and signed model receipts never cross devices through the archive. */
(()=>{
 const S=window.Study, owner=S.identity();
 window.addEventListener('study-scope-change',()=>{
  if(document.getElementById('log')&&owner!==S.identity())location.reload()
 });
 const valid=id=>typeof id==='string'&&/^[a-zA-Z0-9_-]{8,100}$/.test(id);
 const enabled=async()=>!!owner&&owner===S.identity()&&await S.get('sync:chat')===true;
 const body=a=>typeof a?.markdown==='string'&&a.markdown.trim()||
  (Array.isArray(a?.paragraphs)?a.paragraphs.map(p=>typeof p?.text==='string'?p.text:'').filter(Boolean).join('\n'):'');
 function transcript(dialog){
  if(!valid(dialog?.conversation_id)||!Array.isArray(dialog.items))return null;
  const turns=[];
  for(const t of dialog.items){
   if(t?.stale||typeof t?.question!=='string'||!t.answer||t.run?.state&&t.run.state!=='finished')continue;
   if(['partial','error','cancelled','interrupted'].includes(t.answer.completion))continue;
   const answer=body(t.answer);
   if(answer)turns.push({question:t.question,answer})
  }
  if(!turns.length)return null;
  return {title:String(dialog.title||turns[0].question).slice(0,100),turns,updated:Date.now()}
 }
 async function finished(dialog){
  const snapshot=transcript(dialog);
  if(!snapshot||!await enabled())return;
  const name='chat:'+dialog.conversation_id;
  if(await S.removed(name))return;
  await S.set(name,snapshot);await S.sync()
 }
 async function edit(id,title){
  if(!owner||owner!==S.identity()||!valid(id))return;
  const k='chat:'+id,old=await S.get(k);
  if(!old)return;
  await S.set(k,title?{...old,title,updated:Date.now()}:undefined);await S.sync()
 }
 function candidates(){
  const result=new Map();
  const owner=S.identity();if(!owner)return result;
  for(const prefix of ['','study.'+owner+'.']){
   for(const area of [sessionStorage,localStorage]){
    let dialogs;
    try{dialogs=JSON.parse(area.getItem(prefix+'gsq.study.chats.v4')||'null')?.dialogs}catch{continue}
    for(const [id,d] of Object.entries(dialogs||{})){
     if(!valid(id)||d?.conversation_id!==id)continue;
     const gone=prefix+'gsq.study.chat-deleted.v1:'+id;
     if(localStorage.getItem(gone)||sessionStorage.getItem(gone))continue;
     const x=transcript(d);
     if(!x||result.get(id)?.updated>=d.updated)continue;
     x.updated=d.updated||Date.now();
     for(const a of [sessionStorage,localStorage])try{
      const n=JSON.parse(a.getItem(prefix+'gsq.study.chat-name.v1:'+id)||'null');
      if(n?.title)x.title=String(n.title).slice(0,100)
     }catch{}
     result.set(id,x)
    }
   }
  }
  return result
 }
 window.StudyChat={enabled,finished,edit,candidates,transcript};
})();
