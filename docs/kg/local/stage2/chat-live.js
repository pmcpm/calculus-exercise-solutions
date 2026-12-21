/* Localhost transport only. Provider credentials and model calls stay server-side. */
(()=>{'use strict';
const allowed=location.protocol==='https:'||(['localhost','127.0.0.1','[::1]'].includes(location.hostname)&&location.protocol==='http:');
let browserId,needCode=false;
try{browserId=localStorage.getItem('calc-v2-client')}catch{}
if(!/^[a-f0-9]{32}$/.test(browserId||'')){
 browserId=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
 try{localStorage.setItem('calc-v2-client',browserId)}catch{}
}
/* GitHub Pages course connection: course-wide passphrase accepted only in the local modal. */
const pagesService="https://pmcpm233-calculus-exercise-solutions.ms.show",pagesMode="root";
const pagesGrantKey='gsq.pages.grant.v1:'+pagesMode, pagesGrantRE=/^[A-Za-z0-9_-]{43}$/;
let pagesGrant='',pagesUntil=0,pagesPending=null;
function pagesReady(){return pagesGrantRE.test(pagesGrant)&&Date.now()<pagesUntil}
function pagesPaint(){
 const button=document.getElementById('pages-connection');if(!button)return;
 button.textContent=pagesReady()?'断开问答':'连接问答';button.title=pagesReady()?'断开此标签页的课堂连接':'在这里输入课程口令';
}
function pagesForget(){pagesGrant='';pagesUntil=0;try{sessionStorage.removeItem(pagesGrantKey)}catch{}pagesPaint()}
function pagesRemember(grant,ttl){
 if(typeof grant!=='string'||!pagesGrantRE.test(grant)||!Number.isInteger(ttl)||ttl<10||ttl>7200)return false;
 pagesGrant=grant;pagesUntil=Date.now()+ttl*1000-3000;
 try{sessionStorage.setItem(pagesGrantKey,JSON.stringify({browser:browserId,until:pagesUntil,value:grant,quality_notice:'quality-v1'}))}catch{}
 pagesPaint();return true
}
try{
 const x=JSON.parse(sessionStorage.getItem(pagesGrantKey)||'null');
 if(x&&x.quality_notice==='quality-v1'&&x.browser===browserId&&typeof x.value==='string'&&pagesGrantRE.test(x.value)&&Number.isFinite(x.until)&&x.until>Date.now()&&x.until<Date.now()+7200*1000){pagesGrant=x.value;pagesUntil=x.until}
 else if(x)pagesForget()
}catch{pagesForget()}
const pagesReply=(status,code)=>new Response(JSON.stringify({detail:{code}}),{status,headers:{'Content-Type':'application/json','Cache-Control':'no-store'}});
const pagesPost=(route,body,signal)=>fetch(pagesService+'/api/pages/'+route,{method:'POST',mode:'cors',credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',signal,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
function pagesConnect(signal){
 if(pagesReady())return Promise.resolve(true);
 if(pagesPending)return pagesPending;
 if(signal?.aborted)return Promise.reject(new DOMException('Aborted','AbortError'));
 const d=document.createElement('dialog');d.className='pages-connect';d.id='pages-connect-dialog';d.setAttribute('aria-labelledby','pages-connect-title');
 // No link or form action. Never give the password field a name or let it reach a default submission.
 d.innerHTML='<form autocomplete="off" novalidate><span class="pc-kicker">教材问答</span><h2 id="pages-connect-title">连接课堂问答</h2><p>输入老师发给本班的课程口令，就能在这里继续问。</p><label for="pc-code">课程口令</label><input id="pc-code" type="password" maxlength="128" autocomplete="off" spellcheck="false" autocapitalize="none" required><small style="display:block;margin-top:5px;font-size:12px;line-height:1.45;color:inherit;opacity:.82">问答内容会用于质量改进（脱敏后由管理员查看，最多保存30天）。请勿填写个人敏感信息。</small><div class="pc-msg" role="status" aria-live="polite"></div><div class="pc-actions"><button type="button" data-cancel>取消</button><button type="submit" class="pc-submit">连接</button></div></form>';
 const form=d.querySelector('form'),input=d.querySelector('input'),msg=d.querySelector('.pc-msg'),submit=d.querySelector('.pc-submit');
 const ctrl=new AbortController();let sending=false,done=false;
 const job=new Promise((resolve,reject)=>{
  const finish=(ok,killed=false)=>{
   if(done)return;done=true;input.value='';ctrl.abort();signal?.removeEventListener('abort',abort);window.removeEventListener('pagehide',hide);
   if(d.open)d.close();d.remove();if(killed)reject(new DOMException('Aborted','AbortError'));else resolve(ok)
  };
  const abort=()=>finish(false,true),hide=()=>finish(false);
  signal?.addEventListener('abort',abort,{once:true});window.addEventListener('pagehide',hide,{once:true});
  d.addEventListener('cancel',e=>{e.preventDefault();finish(false)});d.querySelector('[data-cancel]').addEventListener('click',()=>finish(false));
  form.addEventListener('submit',async e=>{
   e.preventDefault();e.stopPropagation();if(done||sending)return;
   if(!input.value.length||input.value.length>128){input.value='';msg.textContent='请输入本班的课程口令。';input.focus();return}
   sending=true;submit.disabled=true;msg.textContent='正在连接课堂…';
   try{
    // JSON is made synchronously for this one request only. No retained code variable, logging, storage or retry.
    let pending;try{pending=pagesPost('connect',{browser:browserId,code:input.value,quality_notice:'quality-v1'},ctrl.signal)}finally{input.value=''}
    const r=await pending;if(done)return;
    if(!r.ok){msg.textContent=r.status===401?'课程口令不正确，请重新输入。':r.status===403?'当前页面不能连接课堂，请从教材正式入口打开。':r.status===429?'尝试次数较多，请稍后再试。':'暂时连不上课堂，请稍后重试。';return}
    const x=await r.json();if(done)return;
    if(pagesRemember(x?.grant,x?.ttl)){finish(true);return}
    msg.textContent='这次连接没有成功，请稍后再试。'
   }catch(err){if(!done&&err.name!=='AbortError')msg.textContent='没有连上课堂，请检查网络后重试。'}
   finally{sending=false;if(!done){submit.disabled=false;input.focus()}}
  });
  document.body.append(d);d.showModal();input.focus()
 });
 pagesPending=job.finally(()=>{pagesPending=null;pagesPaint()});return pagesPending
}
const pagesButton=document.getElementById('pages-connection');
if(pagesButton){pagesPaint();pagesButton.addEventListener('click',async()=>{
 if(pagesReady()){
  if(!confirm('断开本次问答连接？已保存的对话会保留。'))return;
  const prior=pagesGrant;pagesForget();try{await pagesPost('signout',{browser:browserId,grant:prior},AbortSignal.timeout(8000))}catch{}
 }else{await pagesConnect().catch(()=>{})}
})}
window.addEventListener('pageshow',pagesPaint);
async function cloudFetch(url,opts={}){
 const hit=/^\/api\/chat\/(status|stream|answer|verify)(?:\?verify=true)?$/.exec(url);
 if(!hit)return pagesReply(404,'request_schema');const route=hit[1];
 if(route==='status')return fetch(pagesService+'/api/chat/status',{mode:'cors',credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',signal:opts.signal});
 if(opts.method!=='POST')return pagesReply(405,'request_schema');
 if(!pagesReady()&&!await pagesConnect(opts.signal))return pagesReply(401,'access_cancel');
 let req;try{req=JSON.parse(opts.body)}catch{return pagesReply(400,'request_schema')}
 const envelope={browser:browserId,grant:pagesGrant,request:req};
 const session=window.Study?.chatSession?.();
 if(session)envelope.study_session=session;
 const cursor=new Headers(opts.headers||{}).get('Last-Event-Id');
 if(route==='stream'&&cursor!==null&&/^(0|[1-9]\d{0,7})$/.test(cursor))envelope.last_seq=Number(cursor);
 const r=await pagesPost(route,envelope,opts.signal);
 if(r.status===401){pagesForget();return pagesReply(401,'pages_session_expired')}
 return r
}
const rawModel=r=>String(r?.served_model||r?.model||'').slice(0,90);
const family=r=>/^qwen/i.test(rawModel(r))?'Qwen':/^(?:deepseek|ds)[- ]?v4[- ]?flash$/i.test(rawModel(r))?'DeepSeek':rawModel(r)==='gpt-6.2-sol'?'GPT':'';
const modelName=r=>family(r)==='DeepSeek'?'DeepSeek V4 Flash':rawModel(r);
function accepts(r,phase){
 if(phase==='status'&&r?.chat_contract==='qa-agent-v2')return r.available===true;
 if(r?.provider==='apinebula')return r.model==='gpt-6.2-sol'&&(phase==='status'?r.thinking_required===false&&r.review_required===true:r.served_model==='gpt-6.2-sol'&&['verified','revised'].includes(r.review?.status));
 return r?.provider==='cstcloud'&&['Qwen','DeepSeek'].includes(family(r))&&(phase==='status'?r.thinking_required===true:r.thinking_enabled===true&&r.thinking_observed===true);
}
// Keep the wire object intact, including a signed absence of textbook focus.
function focusReceipt(x){
 if(!x||typeof x!=='object'||Array.isArray(x))return null;
 try{const s=JSON.stringify(x);return s.length>2&&s.length<=65536?x:null}catch{return null}
}
const messages={
 guest_quota:'游客的 5 次 AI 调用已用完，请在「我的学习」绑定账号后继续。',
 study_session_expired:'学习账号登录已过期，请重新登录。',
 account_calls:'今天的个人 AI 调用次数已用完，明天再来吧。',
 budget_exhausted:'本期在线答疑额度已用完。',budget_busy:'当前答疑人数较多，请稍后再试。',
 access_denied:'请重新输入课程口令。',access_cancel:'已取消连接，问题仍在对话中。',pages_session_expired:'课堂连接到期了，请重新连接，再点重试。',
 disabled:'在线答疑尚未开启，仍可浏览教材。',missing_key:'在线答疑尚未配置。',
 provider_rate_limited:'在线答疑暂时繁忙，稍后可重试。',provider_route_missing:'在线答疑暂未连通，可继续浏览教材。',
 local_busy:'正在处理其他问题，请稍后再试。',thinking_not_observed:'这次答复没有通过核对，可重试或查看教材。',
 citation_contract:'这次回答的出处没有通过核对，未显示未经核对的内容。',local_index:'知识索引尚未就绪。',
 request_schema:'与问答服务的接口版本不一致。',invalid_chat:'这次没有收到可用的正式回答。',
 invalid_history:'之前的回答已更新，刷新对话后可重试。',attempt_conflict:'这轮的请求已更新，请重新打开对话后重试。'
};
function err(body,fallback){const d=body?.detail||body?.error;const msg=d&&typeof d==='object'&&typeof d.code==='string'&&Object.hasOwn(messages,d.code)?messages[d.code]:fallback;return Object.assign(new Error(msg),{quota:d?.code==='guest_quota'||d?.code==='study_session_expired'?d.code:null})}
async function json(path,opts,onBody){let res;
 try{res=await cloudFetch(path,{...opts,credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json',...(opts?.body?{'Content-Type':'application/json'}:{})}})}
 catch(e){if(e.name==='AbortError')throw e;throw new Error('暂未连到问答服务。')}
 let result=null;try{result=await res.json()}catch{}
 if(result)onBody?.(result);
 if(!res.ok||!result){const e=err(result,res.status===404?'当前打开方式只支持本地查证。':'这次没有收到可用的服务响应。');if(!res.ok)e.terminal=true;throw e}
 return result;
}
async function status(verify=false){if(!allowed)return {available:false,message:'离线阅读，可查原题和图谱。'};const controller=new AbortController(),clock=setTimeout(()=>controller.abort(),verify?30000:20000);try{
 const r=await json('/api/chat/status'+(verify?'?verify=true':''),{signal:controller.signal});
 needCode=!!r.online_advice_available;
 if(!needCode)return {available:false,message:'在线问答暂未开放，仍可查阅教材。'};
 if(!r.available)return {available:false,message:err(r,'在线答疑暂不可用，可继续查阅教材。').message};
 if(!accepts(r,'status'))return {available:false,message:'问答连接暂不可用，仍可查阅本地教材。'};
 return {available:true,verified:r.provider_config_verified===true,model:modelName(r),family:family(r),embedding:r.embedding_model,rerank:r.rerank_model,streaming:r.streaming_supported===true||r.delta_supported===true,delta:r.delta_supported===true,verifyOnDemand:r.verify_on_demand===true,contract:r.chat_contract||r.dialogue_contract||'',replay:r.attempt_replay_supported===true,focus:r.focus_receipt_supported===true,frequency:r.exam_frequency_supported===true,readerSection:r.reader_section_supported===true||r.chat_contract==='qa-agent-v2'||['intent-focus-exam-review-v10','subject-task-scope-v13'].includes(r.dialogue_contract),selectionSpans:r.selection_spans_supported===true||r.chat_contract==='qa-agent-v2'||r.dialogue_contract==='subject-task-scope-v13',experimental:r.experimental===true};
 }catch(e){return {available:false,message:e.name==='AbortError'?'连接检查暂未返回，可用本地查证。':e.message}}finally{clearTimeout(clock)}
}
function getPath(p,engine,c,wire,used){
 if(!p||typeof p.id!=='string'||!p.id||p.id.length>600||!Array.isArray(p.nodes)||p.nodes.length<2||p.nodes.length>7||
    !Array.isArray(p.edges)||p.edges.length!==p.nodes.length-1||!Array.isArray(p.directions)||!Array.isArray(p.source_ids))return null;
 const known=[...new Set(p.source_ids.filter(k=>typeof k==='string'&&(engine.source(k)||c.has(k))))];
 if(!known.length||!engine.validate({...p,source_ids:known.filter(k=>engine.source(k))}))return null;
 // Match the server's versioned edge endpoints with the independent bundled graph. A new edge
 // cannot enter this view solely from model text or a candidate with a lookalike ID.
 if(wire&&p.edges.some(k=>{if(!Object.hasOwn(wire,k))return false;const w=wire[k],b=engine.edge(k);return !w||!b||w.a!==b.a||w.b!==b.b}))return null;
 const cited=p.cited===true&&known.some(id=>used.has(id));
 return {id:p.id,nodes:p.nodes,edges:p.edges,directions:p.directions,source_ids:known,
   score:Number.isFinite(p.score)?p.score:0,cited,kind:cited?'cited':'retrieved',bridge:p.bridge===true};
}
function external(r){if(!r||r.kind!=='external_reference'||typeof r.href!=='string')return null;try{const u=new URL(r.href);if(u.protocol!=='https:'||u.hostname!=='dlmf.nist.gov'||u.port||u.username||u.password||u.search||!/^\/\d+(?:\.\d+)+(?:\.E\d+)?$/.test(u.pathname)||u.hash&&!/^#E\d+$/.test(u.hash))return null;return {href:u.href,label:String(r.title||r.label||'DLMF').slice(0,135)}}catch{return null}}
const clean=(x,n)=>typeof x==='string'?x.trim().slice(0,n):'',ids=x=>Array.isArray(x)?x.filter(k=>typeof k==='string'):[],
 sections=new Set(['coverage','problem_type','method','priority','example','book_priority','study_priority','exam_direct','worked_methods','exam_method','limited_topic','book_only','scope','topic','objective','example_only','exam_method_examples','study_priorities','limited_topics','overview','archive_scope','index_limits','book_outline','textbook_only','scope_correction','book_basis','coverage_scope','no_verified_examples','chapter_point','teaching','exam_answer']),
 pair=p=>({text:clean(typeof p==='string'?p:p?.text||p?.markdown,60000),source_ids:ids(p?.citation_ids||p?.source_ids),evidence_ids:ids(p?.evidence_ids),section:sections.has(p?.section)?p.section:null});
const adviceStatuses=new Set(['generated','timeout','unavailable','rejected','no_evidence','not_requested','pending']);
function readAdvice(raw,c,early){
 if(!raw||typeof raw!=='object')return null;
 const attempted=typeof raw.attempted==='boolean'?raw.attempted:null;
 let status=raw.status==='advised'?'generated':raw.status;
 if(status==='skipped')return {status:'not_produced',attempted,paragraphs:[]}; // V9 did not distinguish why.
 if(!adviceStatuses.has(status))return null;
 if(status==='pending'&&!early)status='unavailable';
 if(status!=='generated'||early)return status==='generated'?null:{status,attempted,paragraphs:[]};
 const ps=Array.isArray(raw.paragraphs)?raw.paragraphs.slice(0,8).map(pair):[];
 if(!ps.length||ps.some(p=>!p.text||!p.source_ids.length||p.source_ids.some(i=>!c.has(i)))){
  return {status:'rejected',attempted,paragraphs:[]};
 }
 for(const p of ps)p.source_ids=[...new Set(p.source_ids)];
 return {status,attempted,paragraphs:ps};
}
function linkedSource(id,c,engine,localHref){
 if(typeof id!=='string'||!id)return null;
 const x=c.get(id)||engine.source(id),href=localHref(x?.href),label=clean(x?.label||x?.title,190);
 return href&&label?{id,href,label}:null;
}
function chapterDetails(chapter,c,engine,localHref){
 const archive=typeof chapter.exam_status==='string'?chapter.exam_status:'',denom=chapter.denominator||{};
 const sections=(Array.isArray(chapter.sections)?chapter.sections:[]).slice(0,20).map(x=>{
  const title=clean(x?.title,160),label=clean(x?.label,85);
  const src=linkedSource(x?.source_id,c,engine,localHref);
  const topics=(Array.isArray(x?.topics)?x.topics:[]).slice(0,6).map(k=>clean(typeof k==='string'?k:k?.title,125)).filter(Boolean);
  return {title,label,src,topics};
 }).filter(x=>(x.title||x.label)&&(x.topics.length||x.src));
 return {archive,sectionCards:sections,paper_count:Number.isSafeInteger(denom.papers)&&denom.papers>0?denom.papers:null};
}
function readObjectives(r,safe,c,engine,localHref){
 const raw=[r.objective_parts,r.learning_plan?.objective_parts,r.retrieval?.objective_parts,r.learning_plan?.objectives,r.learning_plan?.parts].find(x=>Array.isArray(x)&&x.length);
 if(!raw)return [];
 const byId=new Map(safe.map(p=>[p.id,p])),out=[],seen=new Set();
 for(const [index,x] of raw.slice(0,6).entries()){
  const id=clean(x?.id,90)||'objective-'+(index+1),title=clean(x?.title||x?.label,150);
  if(!id||!title||seen.has(id))continue;seen.add(id);
  const paths=[...new Set(ids(x?.path_ids))].filter(k=>byId.has(k)).slice(0,60);
  const nodes=new Set(paths.flatMap(k=>byId.get(k).nodes)), roots=ids(x?.root_ids).filter(k=>nodes.has(k)).slice(0,8);
  const refs=[...new Set(ids(x?.source_ids).concat(paths.flatMap(k=>byId.get(k).source_ids)))].slice(0,12).map(k=>linkedSource(k,c,engine,localHref)).filter(Boolean).slice(0,5);
  out.push({id,title,path_ids:paths,root_ids:roots,sources:refs});
 }
 return out;
}
function frequencyView(r,engine,localHref,c){
 const frequency=r.frequency||r.exam_frequency||{}, chapter=r.chapter_review||{}, scope=chapter.scope,
  rawScope=typeof scope==='string'?scope:scope?.kind||chapter.level||'';
 const scopeTitle=clean(scope?.title,150);
 const kind=r.frequency_subtype==='chapter_review'?'review':r.frequency_subtype==='exact_exam_lookup'?'exact':r.frequency_subtype==='agent_exam_case_evidence_v121'?'exam_cases':frequency.problem_type&&typeof frequency.problem_type==='object'?'dual':'frequency';
 const chapterInfo=kind==='review'?chapterDetails(chapter,c,engine,localHref):null;
 const check=chapterInfo&&(!chapterInfo.archive||['ok','empty_question_type'].includes(chapterInfo.archive));
 const scopes=check?{section:'本节真题复习提要',chapter:'本章真题复习提要',book:'全书真题复习提要',all:'全书真题复习提要'}:{section:'本节复习提要',chapter:'本章复习提要',book:'全书复习提要',all:'全书复习提要'};
 const focusId=clean(r.focus?.source_id||frequency.focus?.source_id,180);
 const entry=focusId?engine.source(focusId):null,href=entry?.kind==='教材原题'?localHref(entry.href):'';
 return {kind,title:kind==='review'&&Object.hasOwn(scopes,rawScope)?scopes[rawScope]:null,scopeTitle:kind==='review'?scopeTitle:null,chapter:chapterInfo,focus:href?{id:focusId,href,label:clean(entry.label,180)}:null};
}

const completed=new Set(['answer','partial','evidence_only','clarify']),origins=new Set(['verified_local','model_answer','model_reviewed','mixed']);
const verifyToken=x=>typeof x==='string'&&x.length>0&&x.length<=18000?x:focusReceipt(x);
function verifiedMap(r,c){
 const out=Object.create(null),raw=r.evidence_map??r.citation_map??r.evidence_labels??r.evidence_index;
 const cards=Array.isArray(raw)?raw.map(x=>[x?.label||x?.key,x]):Object.entries(raw||{});
 for(const [label,value]of cards.slice(0,128)){
  if(!/^E[1-9]\d{0,3}$/.test(label))continue;
  const key=typeof value==='string'?value:value?.source_id||value?.id||(Array.isArray(value?.source_ids)?value.source_ids[0]:null);
  if(c.has(key))out[label]=key;
 }
 return out;
}
function readCitations(raw,localHref){
 const c=new Map();
 for(const x of Array.isArray(raw)?raw.slice(0,160):[]){
  const id=clean(x?.id,180),href=localHref(x?.href);
  if(!id||!href||c.has(id))continue;
  const exam=href.includes('.pdf#'),physical=Number(href.split('#page=')[1]);
  if(exam&&x.pdf_physical_page!=null&&x.pdf_physical_page!==physical)continue;
  c.set(id,{id,href,label:clean(x.title||x.label,240)||id,kind:clean(x.kind,85)||(exam?'真题原卷':'教材原文')});
 }
 return c;
}
async function verify(ids,engine,localHref,signal){
 const token=verifyToken(ids?.verification_receipt||ids?.verify_receipt);
 if(!allowed||!token)throw new Error('这条回答没有可复核的材料。');
 const r=await json('/api/chat/verify',{method:'POST',signal,body:JSON.stringify({conversation_id:ids.conversation_id,turn_id:ids.turn_id,attempt_id:ids.attempt_id,verify_receipt:token})});
 const status=['verified','revised','unconfirmed','unavailable'].includes(r?.status)?r.status:'unconfirmed';
 const c=readCitations(r.citations,localHref),raw=Array.isArray(r.body)?r.body:Array.isArray(r.paragraphs)?r.paragraphs:[];
 const rows=raw.slice(0,40).map(pair).map(p=>({...p,source_ids:p.source_ids.filter(i=>c.has(i))})).filter(p=>p.text);
 const markdown=typeof r.markdown==='string'?r.markdown.slice(0,60000):typeof r.body==='string'?r.body.slice(0,60000):'';
 return {status,quota:r.guest_exhausted===true?'guest_last':null,note:clean(r.note,4500),markdown,paragraphs:rows,citations:[...c.values()],evidence_map:verifiedMap(r,c)};
}

function normalise(r,question,mode,engine,localHref,early=false){
 if(!r||r.graph_version!==engine.graph_version)throw new Error('接口与教材图谱版本不一致，请刷新页面。');
 const modern=completed.has(r.completion)&&origins.has(r.origin);
 const facts=r.mode==='exam_frequency'&&(modern?['answer','partial'].includes(r.completion):['answered','factual_answer'].includes(r.status)),clarify=modern?r.completion==='clarify':r.mode==='clarify'&&['insufficient','clarify','needs_clarification'].includes(r.status);
 const insuff=modern?r.completion==='evidence_only':r.mode==='insufficient',
       on=modern?!facts&&!clarify&&!insuff:r.mode==='graphrag'&&accepts(r,'answer');
 if(early&&!facts||!modern&&!insuff&&!on&&!facts&&!clarify)throw new Error('这次没有收到可用的正式答复。');
 const c=readCitations(r.citations,localHref),emap=verifiedMap(r,c);
 const markdown=modern?clean(typeof r.markdown==='string'?r.markdown:typeof r.body==='string'?r.body:'',160000):'';
 const usedInline=new Set([...markdown.matchAll(/\[E\d{1,4}(?:\s*[,，]\s*E\d{1,4})*\]/g)].flatMap(m=>m[0].match(/E\d{1,4}/g)||[]).map(k=>emap[k]).filter(Boolean));
 const localCard=insuff&&r.local_method_card===true&&r.learning_plan&&typeof r.learning_plan==='object';
 const caseEvidence=facts&&r.frequency_subtype==='agent_exam_case_evidence_v121';
 const canGraph=modern||on||localCard||caseEvidence;
 const multi=canGraph&&(Array.isArray(r.objective_parts)||Array.isArray(r.retrieval?.objective_parts)||Array.isArray(r.learning_plan?.parts)||Array.isArray(r.learning_plan?.objective_parts)||!!r.learning_plan);
 const body=Array.isArray(r.body)?r.body:Array.isArray(r.body?.paragraphs)?r.body.paragraphs:null,raw=(body?.length?body:r.paragraphs);
 const all=(Array.isArray(raw)?raw:[]).slice(0,modern?256:body?.length?60:facts?36:multi?16:4).map(pair).filter(p=>p.text);
 const v13=!!body?.length;
 let pp=!modern&&(facts||localCard)?all.filter(p=>p.source_ids.every(i=>c.has(i))):all;
 if(!modern&&(!pp.length||on&&pp.some(p=>!p.source_ids.length||p.source_ids.some(i=>!c.has(i)))))throw new Error('这次回答中有无法回到本地原文的引用，未予显示。');
 const candidates=(r.frequency||r.exam_frequency)?.similar_candidates;
 const related=new Set(facts&&Array.isArray(candidates)?candidates.map(x=>x?.id).filter(i=>typeof i==='string'):[]);
 for(const p of pp){
  p.source_ids=[...new Set(p.source_ids.filter(i=>c.has(i)))];
   if(modern)for(const m of p.text.matchAll(/\[E\d{1,4}(?:\s*[,，]\s*E\d{1,4})*\]/g))for(const k of m[0].match(/E\d{1,4}/g)||[]){const id=emap[k];if(id)usedInline.add(id)}
  if(p.source_ids.length&&p.source_ids.every(i=>related.has(i)))p.section='similar_examples';
 }
 const notesSections={coverage:'other',scope:'other',archive_scope:'other',scope_correction:'other',coverage_scope:'other',index_limits:'other',book_basis:'knowledge'};
 const referenceNotes=!v13&&facts?pp.filter(p=>Object.hasOwn(notesSections,p.section)).map(p=>({text:p.text,group:notesSections[p.section]})):[];
 if(referenceNotes.length&&pp.some(p=>!Object.hasOwn(notesSections,p.section)))pp=pp.filter(p=>!Object.hasOwn(notesSections,p.section));
 const extra=on&&mode!=='hint'&&Array.isArray(r.supplement?.paragraphs)?r.supplement.paragraphs.slice(0,1).map(pair).map(p=>({...p,source_ids:p.source_ids.filter(z=>c.has(z))})).filter(p=>p.text):[];
 const advice=facts?readAdvice(r.advice,c,early):null;
 // An archived case can support a real relation, but a similar/retrieved item is not an exam citation.
 const minimum=Array.isArray(r.minimum_bundles)?r.minimum_bundles:[];
 const verifiedRoles=new Set(['printed_exam_task','verified_specified_method','worked_original','worked_combination']);
 const verified=new Set(caseEvidence?minimum.filter(x=>verifiedRoles.has(x?.role)).map(x=>x.id):[]);
 const examples=new Set(caseEvidence?pp.filter(p=>p.section==='example').flatMap(p=>p.source_ids).filter(id=>verified.has(id)&&c.get(id)?.href.includes('.pdf#')):[]);
 const used=new Set([[...pp,...extra,...(advice?.paragraphs||[])].flatMap(p=>p.source_ids),[...usedInline]].flat()),paths=!canGraph||r.graph_status==='unavailable'?[]:(Array.isArray(r.paths)?r.paths:[]).slice(0,400);
 const graphMap=r.edge_map&&typeof r.edge_map==='object'&&!Array.isArray(r.edge_map)?r.edge_map:null;
 const found=paths.filter(p=>!caseEvidence||Array.isArray(p?.nodes)&&p.nodes.some(k=>examples.has(k)))
  .map(p=>getPath(caseEvidence?{...p,cited:false}:p,engine,c,graphMap,used)).filter(Boolean), pool=new Map(found.map(p=>[p.id,p]));
 // Keep at least one vetted path per learning objective through the browser's saved history cap.
 const first=readObjectives(r,found,c,engine,localHref).flatMap(part=>part.path_ids.slice(0,1));
 const safe=[...new Set([...first,...found.map(p=>p.id)])].slice(0,60).map(id=>pool.get(id));
 const chartNodes=new Set(safe.flatMap(p=>p.nodes)), primaries=[...new Set(ids(r.root_ids).filter(k=>chartNodes.has(k)).concat(safe.map(p=>p.nodes[0])))].slice(0,10);
 const objectives=canGraph&&!caseEvidence?readObjectives(r,safe,c,engine,localHref):[],
  displayablePaths=paths.filter(p=>Array.isArray(p?.edges)&&p.edges.length&&(!caseEvidence||Array.isArray(p.nodes)&&p.nodes.some(k=>examples.has(k))));
 const answerMode=modern?(facts?'exam_frequency':clarify?'clarify':insuff?'insufficient':'graphrag'):r.mode;
 return {mode:answerMode,modern,quota:r.budget_reason==='guest_quota'?'guest_quota':r.guest_exhausted===true?'guest_last':null,completion:modern?r.completion:null,origin:modern?r.origin:null,llm_called:modern?r.llm_called===true:null,
   tool_calls:modern&&Array.isArray(r.tool_calls)?r.tool_calls.slice(0,40):[],evidence_trace:modern&&r.evidence_trace&&typeof r.evidence_trace==='object'?r.evidence_trace:null,
   markdown,evidence_map:emap,verification_receipt:modern?verifyToken(r.verification_receipt):null,
   verification_attempt_id:modern&&typeof r.attempt_id==='string'?r.attempt_id:null,
   local_method_card:!!localCard,evidence_only:modern?r.completion==='evidence_only':r.status==='evidence_only',
   history_turn:(modern?r.completion==='answer':(on||facts)&&['answered','factual_answer'].includes(r.status))&&typeof r.history_turn?.receipt==='string'?r.history_turn:null,
  review_status:['verified','revised','unverified','not_requested'].includes(r.review?.status)?r.review.status:null,graph_version:r.graph_version,
  answer_id:/^[a-zA-Z0-9_-]{1,90}$/.test(r.answer_id||'')?r.answer_id:'answer-'+(globalThis.crypto?.randomUUID?.()||Date.now().toString(36)),
  question,request_mode:mode,model:on?modelName(r):null,provider_family:on?family(r):null,thinking_enabled:on&&r.thinking_enabled===true,
  thinking_observed:on&&r.thinking_observed===true,experimental:on&&r.experimental===true,root_ids:primaries,
  default_hops:[1,2,3,4,5,6].includes(r.default_hops)?r.default_hops:3,citations:[...c.values()].filter(x=>used.has(x.id)||facts&&x.href.includes('.pdf#')),
  paragraphs:pp,v13_body:v13,source_groups:window.KGReferencesV13.normalise(r.source_groups,c,on||facts||localCard?used:new Set(),localHref,external),reference_notes:referenceNotes,scope_note:clean(r.scope_note,900),external_references:on&&(Array.isArray(r.external_references))?r.external_references.slice(0,4).map(external).filter(Boolean):[],
  supplement:extra.length?{label:'AI 拓展',paragraphs:extra}:null,advice,frequency_view:facts?frequencyView(r,engine,localHref,c):null,
  frequency_warning:facts&&all.length!==pp.length,paths:safe,objective_parts:objectives,graph_status:canGraph?(safe.length?'available':'unavailable'):null,
  graph_warning:found.length&&found.length<displayablePaths.length?'部分联系暂无法核对，未画入图中。':''};
}
function receiveFocus(obj,onProgress){const x=focusReceipt(obj?.focus_receipt);if(x)onProgress?.({phase:'focus',receipt:x})}
async function streamed(payload,input,ctx,engine,localHref,signal,onProgress){
 let res;try{res=await cloudFetch('/api/chat/stream',{method:'POST',body:JSON.stringify(payload),signal,credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/x-ndjson','Content-Type':'application/json'}})}catch(e){if(e.name==='AbortError')throw e;throw new Error('暂未连到问答服务。')}
 if(res.status===404||res.status===405){const e=new Error('这个站点暂未开放在线问答。');e.terminal=true;throw e}
 if(!res.ok){let r;try{r=await res.json()}catch{}receiveFocus(r,onProgress);const e=err(r,'这次没有收到可用的服务响应。');e.terminal=true;throw e}
 if(!res.body||!res.headers.get('content-type')?.includes('ndjson'))throw new Error('返回的回答进度格式不正确。');
 const reader=res.body.getReader(),decoder=new TextDecoder();
 let pending='';
 function line(raw){if(!raw.trim())return;let v;try{v=JSON.parse(raw)}catch{return}
   if(!v||typeof v!=='object')return;
    if(v.event==='delta'&&typeof v.text==='string'){onProgress?.({phase:'delta',text:v.text,elapsed_ms:v.elapsed_ms});return}
    if(v.event==='tool'){onProgress?.({phase:'tool',name:v.name,status:v.status,elapsed_ms:v.elapsed_ms});return}
   if(v.event==='focus'){receiveFocus(v,onProgress);return}
   if(v.event==='answer'){
    receiveFocus(v.data,onProgress);
    try{return normalise(v.data,input,ctx.mode,engine,localHref)}catch(e){e.terminal=true;throw e}
   }
   if(v.event==='error'){receiveFocus(v,onProgress);const e=err(v,'本次答复没有完成，可重试或查阅教材。');e.terminal=true;throw e}
   if(v.event==='facts'){
    const d=v.data;receiveFocus(d,onProgress);
    let a;try{a=normalise(d,input,ctx.mode,engine,localHref,true)}catch{return}
    onProgress?.({phase:'facts',answer:a});return;
   }
   if(v.event==='retrieval'&&v.purpose==='related_exam_examples'){onProgress?.({phase:'related-exam'});return}
   if(v.event==='retrieval'){const count=Number.isFinite(v.count)?Math.max(0,Math.min(10000,Math.round(v.count))):0,sources=(Array.isArray(v.sources)?v.sources:[]).slice(0,4).map(x=>({href:localHref(x?.href),label:String(x?.title||x?.label||'').slice(0,90),kind:'待核对的检索来源'})).filter(x=>x.href&&x.label);onProgress?.({phase:'retrieval',count,sources});return}
   if(v.event==='review'){onProgress?.({phase:'review'});return}
   if(v.event==='generation'||v.event==='generate'||(v.event==='stage'&&v.phase==='generation')){
    const isAdvice=v.purpose==='study_advice'||v.phase==='exam_advice';
    onProgress?.({phase:isAdvice?'study-advice':'generation'});return;
   }
   if(v.event==='heartbeat')onProgress?.({phase:'heartbeat',seconds:Math.max(0,Math.min(999,Math.floor(Number(v.seconds)||0)))});
   else if(v.event==='start')onProgress?.({phase:'start'});
 }
 try{while(true){const {done,value}=await reader.read();pending+=decoder.decode(value,{stream:!done});if(pending.length>2200000)throw new Error('回答超过可处理大小。');let e;
 while((e=pending.indexOf('\n'))>=0){const raw=pending.slice(0,e);pending=pending.slice(e+1);const reply=line(raw);if(reply)return reply}
 if(done){const reply=line(pending);if(reply)return reply;break}}throw new Error('连接已断开，未收到完整答复。')}finally{try{await reader.cancel()}catch{}}
}
async function answer(input,ctx,engine,localHref,signal,supportsStream=false,onProgress,identity={}){if(!allowed)throw new Error('当前是离线阅读，未连接模型接口。');
 const spans=Array.isArray(ctx.selection_spans)?ctx.selection_spans:[];
 const payload={question:input,ids:ctx.ids,selected_text:spans.length&&Array.from(ctx.text).length>1200?'':Array.from(ctx.text).slice(0,1500).join(''),mode:ctx.mode,supplement:ctx.supplement,...identity};
 if(spans.length)payload.selection_spans=spans;
 if(supportsStream){const reply=await streamed(payload,input,ctx,engine,localHref,signal,onProgress);if(reply)return reply}
 const r=await json('/api/chat/answer',{method:'POST',signal,body:JSON.stringify(payload)},x=>receiveFocus(x,onProgress));try{return normalise(r,input,ctx.mode,engine,localHref)}catch(e){e.terminal=true;throw e}
}
async function rate(feedback){
 if(!pagesReady()&&!await pagesConnect())return false;
 const r=await fetch(pagesService+'/api/learn/feedback',{method:'POST',credentials:'omit',redirect:'error',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify({...feedback,browser:browserId,grant:pagesGrant})});
 if(r.status===401){pagesForget();return false}
 if(!r.ok||!(await r.json()).ok)throw Error();
 return true
}
window.KGChatLive={rate,allowed,status,answer,normalise,focusReceipt,verify};
})();
