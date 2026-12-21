/* Browser contract for localhost GraphRAG. No provider keys, direct model calls or file uploads. */
(()=>{'use strict';
const allowed=/^https?:$/.test(location.protocol)&&['127.0.0.1','localhost','::1','[::1]'].includes(location.hostname);
const rawModel=r=>String(r?.served_model||r?.model||'').slice(0,90);
const family=r=>/^qwen/i.test(rawModel(r))?'Qwen':/^(?:deepseek|ds)[- ]?v4[- ]?flash$/i.test(rawModel(r))?'DeepSeek':rawModel(r)==='gpt-6.2-sol'?'GPT':'';
const modelName=r=>family(r)==='DeepSeek'?'DeepSeek V4 Flash':rawModel(r);
const safeModel=r=>!!family(r);
function accepts(r,phase){
 if(r?.provider==='apinebula')return r.model==='gpt-6.2-sol'&&(phase==='status'?r.thinking_required===false&&r.review_required===true:r.served_model==='gpt-6.2-sol'&&['verified','revised'].includes(r.review?.status));
 return r?.provider==='cstcloud'&&['Qwen','DeepSeek'].includes(family(r))&&(phase==='status'?r.thinking_required===true:r.thinking_enabled===true&&r.thinking_observed===true)
}
const messages={
 disabled:'在线答疑尚未开启，仍可浏览教材。', missing_key:'本机在线答疑尚未配置。',
 provider_rate_limited:'在线答疑暂时繁忙，稍后可重试。', provider_route_missing:'在线答疑暂未连通，可继续浏览教材。',
 local_busy:'本机正在处理其他问题，请稍后再试。', thinking_not_observed:'这次答复没有通过核对，可重试或查看教材。',
 citation_contract:'这次回答的出处没有通过核对，未显示未经核对的内容。',local_index:'本机知识索引尚未就绪。',
 request_schema:'本机与问答服务的接口版本不一致。', invalid_chat:'这次没有收到可用的正式回答。'
};
function err(body,fallback){const d=body?.detail||body?.error;if(d&&typeof d==='object')return new Error(messages[d.code]||((typeof d.message==='string'&&!/(?:https?:|api[_-]?key|bearer\s|traceback)/i.test(d.message))?d.message.slice(0,130):fallback));return new Error(fallback)}
async function json(path,opts){let res;try{res=await fetch(path,{...opts,credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json',...(opts?.body?{'Content-Type':'application/json'}:{})}})}catch(e){if(e.name==='AbortError')throw e;throw new Error('暂未连到本机问答服务。')}let result=null;try{result=await res.json()}catch{}if(!res.ok||!result)throw err(result,res.status===404?'当前打开方式只支持本地查证。':'这次没有收到可用的本机服务响应。');return result}
async function status(verify=false){if(!allowed)return {available:false,message:'离线阅读 · 可查原题和图谱'};const controller=new AbortController(),clock=setTimeout(()=>controller.abort(),verify?21000:5000);try{
 const r=await json('/api/chat/status'+(verify?'?verify=true':''),{signal:controller.signal});if(!r.available)return {available:false,message:err(r,'在线答疑暂不可用，可继续查阅教材。').message};
 if(!accepts(r,'status'))return {available:false,message:'问答连接暂不可用，仍可查阅本地教材。'};
 return {available:true,verified:r.provider_config_verified===true,model:modelName(r),family:family(r),embedding:r.embedding_model,rerank:r.rerank_model,streaming:r.streaming_supported===true,replay:r.attempt_replay_supported===true,experimental:r.experimental===true};
 }catch(e){return {available:false,message:e.name==='AbortError'?'连接检查暂未返回，可用本地查证。':e.message}}finally{clearTimeout(clock)}
}
function validPath(p,engine){return p&&typeof p.id==='string'&&Array.isArray(p.nodes)&&p.nodes.length<=4&&Array.isArray(p.edges)&&Array.isArray(p.directions)&&Array.isArray(p.source_ids)&&engine.validate(p)}
function external(r){if(!r||r.kind!=='external_reference'||typeof r.href!=='string')return null;try{const u=new URL(r.href);if(u.protocol!=='https:'||u.hostname!=='dlmf.nist.gov'||u.port||u.username||u.password||u.search||!/^\/\d+(?:\.\d+)+(?:\.E\d+)?$/.test(u.pathname)||u.hash&&!/^#E\d+$/.test(u.hash))return null;return {href:u.href,label:String(r.title||r.label||'DLMF').slice(0,135)}}catch{return null}}
function normalise(r,question,mode,engine,localHref){if(r.graph_version!==engine.graph_version)throw new Error('接口与教材图谱版本不一致，请刷新页面。');
 const insuff=r.mode==='insufficient',on=r.mode==='graphrag'&&accepts(r,'answer');
 if(!insuff&&!on)throw new Error('这次没有收到通过核对的完整答复。');
 const clean=(x,n)=>typeof x==='string'?x.trim().slice(0,n):'',ids=x=>Array.isArray(x)?x.filter(k=>typeof k==='string'):[],pair=p=>({text:clean(p?.text,4000),source_ids:ids(p?.citation_ids),evidence_ids:ids(p?.evidence_ids)});
 const c=new Map();for(const x of Array.isArray(r.citations)?r.citations:[]){const id=clean(x?.id,180),href=localHref(x?.href);if(id&&href&&!c.has(id))c.set(id,{id,href,label:clean(x.title||x.label,145)||id,kind:clean(x.kind,85)||(href.includes('.pdf#')?'原卷页码':'教材原文')})}
 const pp=(Array.isArray(r.paragraphs)?r.paragraphs:[]).slice(0,4).map(pair).filter(p=>p.text);
 if(!pp.length||!insuff&&pp.some(p=>!p.source_ids.length||p.source_ids.some(i=>!c.has(i))))throw new Error('这次回答中有无法回到本地原文的引用，未予显示。');
 if(mode!=='hint'&&!insuff)for(const p of pp)p.source_ids=[...new Set(p.source_ids)];
 const extra=!insuff&&mode!=='hint'&&Array.isArray(r.supplement?.paragraphs)?r.supplement.paragraphs.slice(0,1).map(pair).map(p=>({...p,source_ids:p.source_ids.filter(z=>c.has(z))})).filter(p=>p.text):[];
 const used=new Set([...pp,...extra].flatMap(p=>p.source_ids)),paths=insuff?[]:(Array.isArray(r.paths)?r.paths:[]).slice(0,400);
 const safe=paths.filter(p=>validPath(p,engine)).map(p=>{const cited=p.cited===true;return {...p,score:Number(p.score)||0,cited,kind:cited?'cited':'retrieved'}});
 return {mode:r.mode,evidence_only:r.status==='evidence_only',history_turn:r.status==='answered'&&typeof r.history_turn?.receipt==='string'?r.history_turn:null,review_status:['verified','revised','unverified','not_requested'].includes(r.review?.status)?r.review.status:null,graph_version:r.graph_version,answer_id:/^[a-zA-Z0-9_-]{1,90}$/.test(r.answer_id||'')?r.answer_id:'answer-'+(globalThis.crypto?.randomUUID?.()||Date.now().toString(36)),question,request_mode:mode,model:on?modelName(r):null,provider_family:on?family(r):null,thinking_enabled:on&&r.thinking_enabled===true,thinking_observed:on&&r.thinking_observed===true,experimental:r.experimental===true,root_ids:insuff?[]:ids(r.root_ids).filter(engine.valid).slice(0,8),default_hops:[1,2,3].includes(r.default_hops)?r.default_hops:2,citations:[...c.values()].filter(x=>used.has(x.id)),paragraphs:pp,scope_note:clean(r.scope_note,900),external_references:(Array.isArray(r.external_references)?r.external_references:[]).slice(0,4).map(external).filter(Boolean),supplement:extra.length?{label:'AI 拓展',paragraphs:extra}:null,paths:safe,graph_warning:safe.length<paths.length?'与本地图谱不一致的路径未绘制。':''};
}

async function streamed(payload,input,ctx,engine,localHref,signal,onProgress){
 let res;try{res=await fetch('/api/chat/stream',{method:'POST',body:JSON.stringify(payload),signal,credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/x-ndjson','Content-Type':'application/json'}})}catch(e){if(e.name==='AbortError')throw e;throw new Error('暂未连到本机问答服务。')}
 if(res.status===404||res.status===405)return null; // This version has no stream endpoint; no model call was accepted.
 if(!res.ok){let r;try{r=await res.json()}catch{}const e=err(r,'这次没有收到可用的本机服务响应。');e.terminal=true;throw e}
 if(!res.body||!res.headers.get('content-type')?.includes('ndjson'))throw new Error('本机返回的回答进度格式不正确。');
 const reader=res.body.getReader(),decoder=new TextDecoder();
 let pending='';
 function line(raw){if(!raw.trim())return;let v;try{v=JSON.parse(raw)}catch{throw new Error('本机的回答流不完整。')}
   if(v.event==='answer')return normalise(v.data,input,ctx.mode,engine,localHref);
   if(v.event==='error'){const e=err(v,'本次答复没有完成。');e.terminal=true;throw e}
   if(v.event==='retrieval'){const count=Number.isFinite(v.count)?Math.max(0,Math.min(10000,Math.round(v.count))):0,sources=(Array.isArray(v.sources)?v.sources:[]).slice(0,4).map(x=>({href:localHref(x?.href),label:String(x?.title||x?.label||'').slice(0,90),kind:'待核对的检索来源'})).filter(x=>x.href&&x.label);onProgress?.({phase:'retrieval',count,sources});return}
   if(v.event==='review'){onProgress?.({phase:'review'});return}
   if(v.event==='generation'||v.event==='generate'||(v.event==='stage'&&v.phase==='generation')){onProgress?.({phase:'generation'});return}
   if(v.event==='heartbeat')onProgress?.({phase:'heartbeat',seconds:Math.max(0,Math.min(999,Math.floor(Number(v.seconds)||0)))});
   else if(v.event==='start')onProgress?.({phase:'start'});
 }
 try{while(true){const {done,value}=await reader.read();pending+=decoder.decode(value,{stream:!done});if(pending.length>2200000)throw new Error('本机回答超过可处理大小。');let e;while((e=pending.indexOf('\n'))>=0){const raw=pending.slice(0,e);pending=pending.slice(e+1);const reply=line(raw);if(reply)return reply}
 if(done){const reply=line(pending);if(reply)return reply;break}}throw new Error('本机连接已断开，未收到完整答复。')}finally{try{await reader.cancel()}catch{}}
}
async function answer(input,ctx,engine,localHref,signal,supportsStream=false,onProgress,identity={}){if(!allowed)throw new Error('当前是离线阅读，未连接本机模型接口。');
 const payload={question:input,ids:ctx.ids,selected_text:ctx.text,mode:ctx.mode,supplement:ctx.supplement,...identity};
 if(supportsStream){const reply=await streamed(payload,input,ctx,engine,localHref,signal,onProgress);if(reply)return reply}
 const r=await json('/api/chat/answer',{method:'POST',signal,body:JSON.stringify(payload)});return normalise(r,input,ctx.mode,engine,localHref)
}
window.KGChatLive={allowed,status,answer,normalise};
})();