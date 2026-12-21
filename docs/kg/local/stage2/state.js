/* Study state: include this script on each page. Study.open() opens settings. */
(() => {
  'use strict';
  if (window.Study) return;
  const memory=new Map();
  let dbPromise,current=null,timer=null,syncing=null;
  function db() {
    if (!dbPromise) dbPromise = new Promise(resolve => {
      try {
        const req = indexedDB.open('study-stage2', 1);
        req.onupgradeneeded = () => req.result.createObjectStore('states');
        req.onsuccess = () => resolve(req.result);
        req.onerror = req.onblocked = () => resolve(null);
      } catch (_) { resolve(null); }
    });
    return dbPromise;
  }
  async function read(namespace) {
    const database = await db();
    if (!database) return structuredClone(memory.get(namespace) || {});
    return new Promise(resolve => {
      const tx = database.transaction('states', 'readonly');
      const req = tx.objectStore('states').get(namespace);
      req.onsuccess = () => resolve(req.result || {});
      req.onerror = () => resolve({});
    });
  }
  async function mutate(namespace, change) {
    const database = await db();
    if (!database) { const v = memory.get(namespace) || {}; change(v); memory.set(namespace, v); return; }
    return new Promise((resolve, reject) => {
      const tx = database.transaction('states', 'readwrite');
      const store = tx.objectStore('states');
      const req = store.get(namespace);
      req.onsuccess = () => { const value = req.result || {}; change(value); store.put(value, namespace); };
      tx.oncomplete = resolve;
      tx.onerror = tx.onabort = () => reject(tx.error || new Error('本地保存失败'));
    });
  }
  const sessionKey='calc.study.session3',base='https://pmcpm233-calculus-exercise-solutions.ms.show/api/';
  const namespace=s=>s?'profile:'+s.id:'guest';
  const encoder=new TextEncoder(),decoder=new TextDecoder();
  function b64(bytes){let s='';for(let i=0;i<bytes.length;i+=8192)s+=String.fromCharCode(...bytes.subarray(i,i+8192));return btoa(s)}
  const binary=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
  const hex=b=>Array.from(b,x=>x.toString(16).padStart(2,'0')).join('');
  const supported=k=>k==='sync:chat'||/^chat:[a-zA-Z0-9_-]{8,100}$/.test(k)||k==='basket'||/^(weak|mastery|paper):.{1,200}$/.test(k);
  const select=o=>Object.fromEntries(Object.entries(o).filter(([k,v])=>supported(k)&&v&&Number.isFinite(v.updatedAt)&&typeof v.deleted==='boolean'));
  function status(text,error=false){window.dispatchEvent(new CustomEvent('study-status',{detail:{text,error}}))}
  try{current=JSON.parse(sessionStorage.getItem(sessionKey)||'null')}catch{}
  if(!current?.session||!current?.key||!current?.id)current=null;
  async function post(path,obj){
    let res;
    try{res=await fetch(base+path,{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',body:JSON.stringify(obj),signal:AbortSignal.timeout(20000)})}
    catch{throw Error('暂时连不上云端，请稍后重试。')}
    const data=await res.json().catch(()=>null);
    if(!res.ok||!data||data.ErrorCode){
      const msg=path==='pages/connect'?'课程口令有误，请重新输入。':path==='learn/login'?'学习码有误，请核对后重试。':'请重新登录，再同步本机记录。';
      throw Object.assign(Error(({401:msg,409:'其他设备刚刚保存了记录，请再同步一次。',413:'同步空间已满，请在我的学习中移除部分旧记录。',429:'操作较频繁，请稍后再试。'})[res.status]||'暂时无法同步，请稍后重试。'),{status:res.status})
    }return data;
  }
  async function pack(key,obj){
    const iv=crypto.getRandomValues(new Uint8Array(12)),k=await crypto.subtle.importKey('raw',binary(key),'AES-GCM',false,['encrypt']);
    let raw=encoder.encode(JSON.stringify({version:1,items:obj}));
    if(raw.length>8192&&globalThis.CompressionStream&&globalThis.DecompressionStream){
      raw=new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer())
    }
    const enc=new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv},k,raw));
    const out=new Uint8Array(12+enc.length);out.set(iv);out.set(enc,12);
    const payload=b64(out);if(payload.length>240000)throw Error('同步空间已满，请在我的学习中移除部分旧记录。');return payload
  }
  async function unpack(key,data){
    try{const all=binary(data),k=await crypto.subtle.importKey('raw',binary(key),'AES-GCM',false,['decrypt']);
      const raw=await crypto.subtle.decrypt({name:'AES-GCM',iv:all.slice(0,12)},k,all.slice(12));
      let bytes=new Uint8Array(raw);
      if(bytes[0]===31&&bytes[1]===139){
        if(!globalThis.DecompressionStream)throw Error('请升级浏览器后查看同步记录。');
        bytes=new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer())
      }
      const obj=JSON.parse(decoder.decode(bytes));if(obj.version!==1)throw Error();
      return select(obj.items)
    }catch(e){if(e.message.startsWith('请升级'))throw e;throw Error('学习码不完整，请重新粘贴。')}
  }
  function decode(code){
    let bytes;try{bytes=binary(code.trim().replace(/\s/g,'').replace(/-/g,'+').replace(/_/g,'/'))}catch{}
    if(bytes?.length!==32)throw Error('请粘贴完整的个人学习码。');
    return {secret:hex(bytes.slice(0,16)),key:b64(bytes.slice(16))}
  }
  async function course(code){
    let browser=localStorage.getItem('calc-v2-client');
    if(!/^[a-f0-9]{32}$/.test(browser||'')){browser=hex(crypto.getRandomValues(new Uint8Array(16)));localStorage.setItem('calc-v2-client',browser)}
    const name='gsq.pages.grant.v1:root';
    const old=JSON.parse(sessionStorage.getItem(name)||'null');
    if(!code&&old?.browser===browser&&old.until>Date.now())return {browser,grant:old.value};
    if(!code)throw Error('请输入老师提供的课程口令。');
    const x=await post('pages/connect',{browser,code,quality_notice:'quality-v1'});
    sessionStorage.setItem(name,JSON.stringify({browser,until:Date.now()+1000*x.ttl-3000,value:x.grant,quality_notice:'quality-v1'}));
    return {browser,grant:x.grant};
  }
  async function connect(code,create=false,courseCode=''){
    if(current)throw Error('请先退出当前账号。');
    const {secret,key}=decode(code);
    const auth=create?await course(courseCode):{};
    const row=await post(create?'learn/new':'learn/login',{...auth,secret,...(create?{data:await pack(key,{})}:{})});
    const items=await unpack(key,row.data);
    const s={session:row.session,id:row.id,key};
    sessionStorage.setItem(sessionKey,JSON.stringify(s));current=s;
    await accept(s,items,row.rev);
    await sync();
    window.dispatchEvent(new Event('study-scope-change'))
  }
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  // A dirty key carries the remote value it was based on. Concurrent changes stay
  // pending until the student chooses which version to keep.
  async function accept(s,items,rev,sent={}){
    let changed=false;
    await mutate(namespace(s),state=>{
      for(const [k,v] of Object.entries(state)){
        if(v?.dirty&&sent[k]&&same(v,sent[k]))delete state[k];
        else if(v?.dirty&&sent[k])v.base=items[k]||null;
      }
      for(const [k,v] of Object.entries(items)){
        if(!state[k]?.dirty&&!same(state[k],v)){state[k]=v;changed=true}
      }
      state._rev=rev
    });
    if(changed&&s===current)window.dispatchEvent(new Event('study-scope-change'))
  }
  function indicator(message,error){
    if(location.pathname.includes('/account/'))return;
    let el=document.getElementById('study-indicator');
    if(!el){
      const btn=document.getElementById('settings');if(!btn)return;
      el=document.createElement('a');el.id='study-indicator';el.href='/calculus-exercise-solutions/account/';
      el.style.cssText='font-size:13px;display:inline-block;margin:0 5px;line-height:1.5;max-width:14em';
      btn.after(el)
    }
    el.style.color=error?'#9d4829':'#32685f';
    el.textContent=error?'待同步 · 查看详情':message;el.title=message;
    if(error&&message.includes('重新登录'))el.textContent='登录已到期 · 重新登录'
  }
  window.addEventListener('study-status',e=>indicator(e.detail.text,e.detail.error));
  let queued=null;
  function schedule(){if(!current)return;clearTimeout(timer);timer=setTimeout(()=>sync().catch(()=>{}),400)}
  async function sync(){
    if(syncing){
      const pending=syncing;
      if(!queued)queued=pending.then(()=>{queued=null;return sync()},error=>{queued=null;throw error});
      return queued
    }
    clearTimeout(timer);
    const s=current;if(!s)return;
    syncing=(async()=>{
      for(let i=0;i<4&&s===current;i++){
        const state=await read(namespace(s)),local=select(state);
        const row=await post('learn/read',{session:s.session,rev:state._rev});
        if(current!==s)return;
        const cloud=row.data?await unpack(s.key,row.data):null;
        const items=cloud||Object.fromEntries(Object.entries(local).filter(([k,v])=>!v.dirty));
        const sent={};let conflicts=0;
        for(const [k,v] of Object.entries(local)){
          if(!v.dirty)continue;
          if(cloud&&!same(v.base||null,cloud[k]||null)){conflicts++;continue}
          items[k]={value:v.value,updatedAt:v.updatedAt,deleted:v.deleted};sent[k]=v
        }
        if(conflicts){status('两台设备都改过同一项，请选择要保留的版本。',true);window.dispatchEvent(new Event('study-conflict'));throw Error('有记录需要选择版本。')}
        let rev=row.rev;
        if(Object.keys(sent).length){
          try{rev=(await post('learn/save',{session:s.session,rev,data:await pack(s.key,items)})).rev}
          catch(e){if(e.status===409)continue;throw e}
        }
        if(current!==s)return;
        await accept(s,items,rev,sent);
        status('已同步 · '+new Date().toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}));
        return
      }
      throw Error('请稍后再同步一次。')
    })().catch(e=>{
      status(e.message,true);
      if(e.status===401&&s===current){sessionStorage.removeItem(sessionKey);current=null;window.dispatchEvent(new Event('study-scope-change'))}
      throw e
    }).finally(()=>{syncing=null});
    return syncing
  }
  async function resolveConflict(local){
    const s=current,row=await post('learn/read',{session:s.session}),remote=await unpack(s.key,row.data);
    await mutate(namespace(s),state=>{
      for(const [k,v] of Object.entries(select(state))){
        if(!v.dirty||same(v.base||null,remote[k]||null))continue;
        if(local)v.base=remote[k]||null;else if(remote[k])state[k]=remote[k];else delete state[k]
      }
      delete state._rev;
    });
    await sync();window.dispatchEvent(new Event('study-scope-change'))
  }
  const open=()=>{location.href='/calculus-exercise-solutions/account/'};
  window.Study={
    async get(key){const x=(await read(namespace(current)))[key];return x&&!x.deleted?x.value:undefined},
    async entries(prefix=''){return Object.fromEntries(Object.entries(select(await read(namespace(current)))).filter(([k,v])=>k.startsWith(prefix)&&!v.deleted).map(([k,v])=>[k,v.value]))},
    async set(k,value){
      if((k.startsWith('chat:')||k==='sync:chat')&&!current)throw Error('请先登录学习账号。');
      if(!supported(k))throw Error('未知学习记录');
      const s=current;
      if(k.startsWith('chat:')&&value!==undefined){
        // Check capacity before making a chat dirty so an oversized transcript
        // cannot block saving exercises or signing out.
        const records=select(await read(namespace(s)));
        const next=Object.fromEntries(Object.entries(records).map(([key,{value,updatedAt,deleted}])=>[key,{value,updatedAt,deleted}]));
        next[k]={value,updatedAt:Date.now(),deleted:false};
        const encoded=await pack(s.key,next);
        if(encoded.length>224000)throw Error('同步空间快满了，请在我的学习中移除部分旧对话。');
        if(s!==current)throw Error('请重新登录。')
      }
      await mutate(namespace(s),state=>{
        const old=state[k],deleted=value===undefined;
        const v={value:deleted?null:structuredClone(value),deleted,updatedAt:Math.max(Date.now(),(old?.updatedAt||0)+1)};
        if(s){v.dirty=true;v.base=old?.dirty?old.base:(old||null)}
        state[k]=v;
      });
      schedule()
    },
    async importGuest(){
      const s=current,g=select(await read('guest'));if(!s)return;
      await mutate(namespace(s),x=>{for(const [k,v] of Object.entries(g))if(!k.startsWith('chat:')&&k!=='sync:chat'&&!x[k]&&!v.deleted)x[k]={...v,dirty:true,base:null}});
      await sync()
    },
    async logout(){
      const s=current;if(!s)return;
      if(Object.values(select(await read(namespace(s)))).some(x=>x.dirty))await sync();
      await post('learn/logout',{session:s.session});
      current=null;sessionStorage.removeItem(sessionKey);
      // Keep unsynced conversations in this account's local namespace.
      await mutate(namespace(s),x=>{for(const k of Object.keys(x))if(!x[k]?.dirty)delete x[k]});
      window.dispatchEvent(new Event('study-scope-change'))
    },
    async exportLocal(){return {version:1,format:'calculus-study-portable',items:Object.fromEntries(Object.entries(await this.entries()).filter(([k,v])=>!k.startsWith('chat:')&&k!=='sync:chat'&&v!=null&&!(k.startsWith("weak:")&&v===false))) }},
    chatSession:()=>current?.session,
    identity:()=>current?.id,
    async removed(k){return !!(await read(namespace(current)))[k]?.deleted},
    id:()=>current?.id?.slice(0,8),open,sync,connect,resolveConflict,
    generate:()=>b64(crypto.getRandomValues(new Uint8Array(32))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')
  };
  window.addEventListener('online',schedule);
  window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)schedule()});
  setInterval(()=>{if(!document.hidden)schedule()},45000);
  if(current)schedule();
})();
