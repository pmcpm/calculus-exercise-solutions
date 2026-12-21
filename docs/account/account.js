(()=>{
 const $=id=>document.getElementById(id),S=window.Study;
 function note(msg,error=false){$('notice').textContent=msg;$('notice').className=error?'error':''}
 function download(name,data){
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type:'application/octet-stream'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
 }
 async function draw(){
  const id=S.id();
  $('identity').textContent=id?'学习账号 · '+id:'本机学习';
  $('guest').hidden=!!id;$('profile').hidden=!id;
  $('merge').hidden=$('export').hidden=!id;
  $('intro').textContent=(id?'':'登录后，')+'错题、掌握进度、选题篮和练习卷会自动同步。可以单独开启对话同步。';
  $('visitors').textContent=id?'可把未登录时的记录补进账号，已有内容会保留。':'未登录时的学习记录保存在这个浏览器中。';
  $('chats').hidden=!id;
  $('ask').hidden=!!id||location.hash!=='#ask';
  if(!id){$('transcripts').replaceChildren();$('choices').replaceChildren();$('import').hidden=true;return}
  const a=await S.entries(),count=k=>Object.keys(a).filter(x=>x.startsWith(k+':')&&a[x]).length;
  if(S.id()!==id)return;
  await showArchive(a);
  $('summary').textContent='待重练 '+count('weak')+' 题 · 已记录进度 '+count('mastery')+' 题 · 已存练习卷 '+count('paper')+' 份';
 }
 const make=(tag,text)=>{const el=document.createElement(tag);if(text)el.textContent=text;return el};
 let locate=location.hash==='#chats';
 async function showArchive(a){
  const active=a['sync:chat']===true;
  $('sync-chat').checked=active;
  $('cloud-info').textContent=active?'新完成的问答会加密同步，换设备登录后可以在这里阅读。':'开启后，只有使用你学习码登录的设备能阅读已同步的问答。关闭后保留已有记录。';
  const list=$('transcripts'),keys=Object.keys(a).filter(k=>k.startsWith('chat:')&&Array.isArray(a[k]?.turns)).sort((x,y)=>a[y].updated-a[x].updated);
  const opened=new Set([...list.querySelectorAll('details[open]')].map(x=>x.dataset.key));
  list.replaceChildren();
  if(!keys.length)list.append(make('p','暂无同步的对话。'));
  for(const k of keys){
   const chat=a[k],item=make('details'),title=make('summary',chat.title),content=make('div');
   item.dataset.key=k;title.append(make('small',' · '+chat.turns.length+' 轮'));item.append(title,content);list.append(item);
   item.ontoggle=()=>{
    if(!item.open||content.childNodes.length)return;
    for(const turn of chat.turns){
     const question=make('p'),answer=make('div');
     question.className='asked';answer.className='replied';content.append(question,answer);
     for(const [box,txt] of [[question,turn.question],[answer,turn.answer]]){
      box.textContent=txt;
      if(window.KGMath&&typeof txt==='string')window.KGMath.fill(box,txt)
     }
    }
    const drop=make('button','从云端删除');content.append(drop);
    drop.onclick=async()=>{
     if(!confirm('从所有设备的同步列表中删除这条对话？'))return;
     try{await S.set(k,undefined);await S.sync();await draw()}catch(e){note(e.message,true)}
    }
   };
   if(opened.has(k))item.open=true;
  }
  if(locate){locate=false;$('chats').scrollIntoView({block:'start'})}
 }
 $('sync-chat').onchange=async e=>{
  const el=e.target;el.disabled=true;
  try{await S.set('sync:chat',el.checked);await S.sync();await draw();note(el.checked?'已开启对话同步。':'已停止自动同步新对话。')}
  catch(err){note(err.message,true)}finally{el.disabled=false}
 };
 let candidates;
 on('choose',async()=>{
  const old=await S.entries('chat:');
  candidates=window.StudyChat.candidates();
  const dest=$('choices');dest.replaceChildren();
  for(const [id,dialog] of candidates){
   if(old['chat:'+id])continue;
   const label=make('label'),tick=make('input');tick.type='checkbox';tick.value=id;
   label.append(tick,document.createTextNode(dialog.title+' · '+dialog.turns.length+' 轮'));dest.append(label)
  }
  $('submit-import').disabled=!dest.childNodes.length;
  if(!dest.childNodes.length)dest.append(make('p','没有可导入的旧对话。'));
  $('import').hidden=false
 });
 on('cancel-import',()=>{$('import').hidden=true;$('choices').replaceChildren()});
 on('submit-import',async()=>{
  const chosen=[...$('choices').querySelectorAll('input:checked')];if(!chosen.length)throw Error('先选择一条对话。');
  for(const input of chosen)await S.set('chat:'+input.value,candidates.get(input.value));
  await S.sync();$('import').hidden=true;$('choices').replaceChildren();note('已同步 '+chosen.length+' 条对话。')
 });
 function on(id,fn){
  const target=$(id),form=target.tagName==='FORM';
  target.addEventListener(form?'submit':'click',async e=>{
   e.preventDefault();const btn=form?target.querySelector('button'):target;
   btn.disabled=true;
   try{await fn();await draw()}catch(err){note(err.message,true)}finally{btn.disabled=false}
  })
 }
 on('login',async()=>{const code=$('code').value;$('code').value='';note('正在读取学习记录…');await S.connect(code)});
 on('create',async()=>{
  const c=$('course').value.trim();$('course').value='';note('正在创建账号…');
  const code=S.generate();
  try{await S.connect(code,true,c)}finally{if(S.id()){$('mine').value=code;$('save').hidden=false;$('mine').focus()}}
 });
 on('copy',async()=>{try{await navigator.clipboard.writeText($('mine').value);note('已复制学习码。')}catch{$('mine').select();note('长按或按 Ctrl+C 复制。')}});
 on('download',()=>download('个人学习码.txt',$('mine').value));
 function clear(){$('mine').value='';$('save').hidden=true}
 on('done',clear);on('now',S.sync);
 on('logout',async()=>{if(!$('save').hidden&&!confirm('已经保存学习码了吗？退出后需要用它登录。'))return;await S.logout();clear();note('已退出学习账号。');$('conflict').hidden=true});
 on('merge',async()=>{await S.importGuest();note('已补入本机记录。')});
 on('export',async()=>download('学习记录.json',JSON.stringify(await S.exportLocal())));
 for(const k of ['remote','local'])on(k,async()=>{await S.resolveConflict(k==='local');$('conflict').hidden=true});
 window.addEventListener('study-scope-change',draw);
 window.addEventListener('study-status',e=>note(e.detail.text,e.detail.error));
 window.addEventListener('study-conflict',()=>{$('conflict').hidden=false});
 window.addEventListener('pagehide',clear);
 draw()
})();
