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
  $('intro').textContent=(id?'':'登录后，')+'错题、掌握进度、选题篮和练习卷会自动同步。对话留在本机。';
  $('visitors').textContent=id?'可把未登录时的记录补进账号，已有内容会保留。':'未登录时的学习记录保存在这个浏览器中。';
  if(!id)return;
  const a=await S.entries(),count=k=>Object.keys(a).filter(x=>x.startsWith(k+':')&&a[x]).length;
  $('summary').textContent='待重练 '+count('weak')+' 题 · 已记录进度 '+count('mastery')+' 题 · 已存练习卷 '+count('paper')+' 份';
 }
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
