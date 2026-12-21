/* Local study typography. Rendering only: keep data, IDs, URLs and TeX source intact.
   PDF-derived text retains its original order; never infer missing numerator/denominator. */
(function(out,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else out.KGMath=api})(typeof window==='undefined'?globalThis:window,()=>{
'use strict';
const map=(s,v)=>Object.fromEntries(Array.from(s,(c,i)=>[c,v.split(' ')[i]]));
const greek=map('αβγδεϵζηθϑικλμνξοπρστυφϕχψωΓΔ∆ΘΛΞΠΣΥΦΨΩ','alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi o pi rho sigma tau upsilon phi varphi chi psi omega Gamma Delta Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega');
const op=map('±∓×÷·⋅∗∈∉∋⊂⊆⊃⊇∩∪∅∀∃≤≥⩽⩾≠≈∼≃≡∞∂∇∑∏∫∬∭∮√→←↔⇒⇐⇔⟺↦∝⋯⋮⋱‖∥⟂⊥∠∣∘⟨⟩□','pm mp times div cdot cdot ast in notin ni subset subseteq supset supseteq cap cup varnothing forall exists leq geq leqslant geqslant ne approx sim simeq equiv infty partial nabla sum prod int iint iiint oint surd to leftarrow leftrightarrow Rightarrow Leftarrow Leftrightarrow Longleftrightarrow mapsto propto cdots vdots ddots Vert parallel perp perp angle vert circ langle rangle square');
const special={...Object.fromEntries(Object.entries({...greek,...op}).map(([k,v])=>[k,'\\'+(k==='ο'?'mathrm{o}':v)+' '])), '−':'-', '–':'-', '∶':':', '′':"'", '″':"''", '‴':"'''", 'ℝ':'\\mathbb{R}', 'ℤ':'\\mathbb{Z}', 'ℚ':'\\mathbb{Q}', 'ℕ':'\\mathbb{N}', 'ℂ':'\\mathbb{C}', '°':'{}^{\\circ}', '∯':'\\unicode{x222F}', '∰':'\\unicode{x2230}'};
for(const c of '⎧⎨⎩⎛⎜⎝⎞⎟⎠⎡⎢⎣⎤⎥⎦⎫⎬⎭⎷') special[c]='\\unicode{x'+c.codePointAt(0).toString(16).toUpperCase()+'}';
const sup=map('⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱʲᵏᵐʳˢᵗᵘᵛʷˣʸᶻᵃᵇᶜᵈᵉᶠᵍʰᵒᵖᑫ','0 1 2 3 4 5 6 7 8 9 + - = ( ) n i j k m r s t u v w x y z a b c d e f g h o p q');
const sub=map('₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓᵧ','0 1 2 3 4 5 6 7 8 9 + - = ( ) a e h i j k l m n o p r s t u v x y');
const func=new Set('sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh coth exp ln log lg lim limsup liminf max min sup inf det arg ker dim gcd mod'.split(' '));
const named=new Set(Object.values(greek).filter(x=>x!=='o').concat(['infty','varepsilon','aleph']));
const oper=new Set('grad div rot curl sgn rank tr diam sinc'.split(' '));
const product=new Set('ax bx ay az ab bc ac xy xz yz xyz Ah Bk Kg kF xt te Rh cR OP OA OB OC NB AB AC BC xOy xOz yOz yOx zOx zOy Oxyz Oxy Oyz Oyzx HS RHS LHS xdy ydx zdy zdx'.split(' '));
const diff=/^(?:d[xyztsurvVQRSABCP])+$/;
const unicode=c=>Object.hasOwn(special,c)||Object.hasOwn(sup,c)||Object.hasOwn(sub,c);
const isFunc=s=>func.has(s)||func.has(s.replace(/\d+$/,''))||[...func].some(f=>s.length===f.length+1&&s.startsWith(f)&&/^[xyzutvn]$/.test(s.slice(-1)));
const word=s=>isFunc(s)||named.has(s)||oper.has(s)||s==='sqrt'||s==='abs'?3:/^[A-Za-z]$/.test(s)||diff.test(s)||product.has(s)||/^[xyzufgnmstpqrhkaABCRPQSDEXY]\d{1,3}$/.test(s)?2:0;
const token=/\\[A-Za-z]+|\\[%_{}&$;,! ]|[A-Za-z][A-Za-z\d]*|(?:\d+(?:\.\d+)?|\.\d+)|[ \t\u00a0\u3000]+|./gus;
const protect=/https?:\/\/[^\s，。；、<>"”]+|(?:[a-z]{2,}[_-])+[\w-]+#[\w\-一二三四五六七八九十]+|(?:zongxiti|xiti)\d+(?:-\d+)?#[\w-]+|(?:Qwen|GPT)[\w.-]*|[CMP]\d{4}|v\d+\.\d+(?:\.\d+)?|(?<!\d)\d{4}[-–—]\d{4}(?!\d)|(?<![A-Za-z])(?:PDF|SVG|HTML|TeX|LaTeX|MathJax|API|Ctrl|AI|AII|HTTP|ASCII|NDJSON|ID|UID|PNG|XeLaTeX)(?![A-Za-z])/gu;
const delimiters=/(?<!\\)\\\[[\s\S]*?(?<!\\)\\\]|(?<!\\)\\\([\s\S]*?(?<!\\)\\\)|(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$|(?<![\\$])\$(?!\$)(?:\\[\s\S]|[^$])+?(?<!\\)\$(?!\$)|\x60[^\x60\r\n]+\x60/g;
const part=(text,tex=null,display=false)=>({text,tex,display});
function groups(s,i,n){const out=[];for(let k=0;k<n;k++){while(/\s/.test(s[i]||''))i++;if(s[i]!=='{')return null;const a=++i;let level=1;for(;i<s.length&&level;i++){if(s[i]==='\\'){i++;continue}if(s[i]==='{')level++;else if(s[i]==='}')level--}if(level)return null;out.push(s.slice(a,i-1))}return {index:i,groups:out}}
function mathCells(text){return text.replace(/(?<!\\)\$\$?|\\\(|\\\)|\\\[(?![0-9])|\\\]/g,'').trim()}
function stripTables(t){
 const tr=/\\begin\{tabular\}/g,end='\\end{tabular}';let lines='',at=0;
 for(const m of t.matchAll(tr)){if(m.index<at)continue;const g=groups(t,m.index+m[0].length,1);if(!g)continue;const spec=g.groups[0].replace(/@\{[^{}]*\}/g,'');const close=t.indexOf(end,g.index);
  if(close<0||!/^[lcr| ]+$/.test(spec))continue;lines+=t.slice(at,m.index)+'\\[\\begin{array}{'+spec+'}'+mathCells(t.slice(g.index,close))+'\\end{array}\\]';at=close+end.length
 }t=lines+t.slice(at);
 const re=/\\gsqintegrationtable\b/g;let out='',i=0;for(const m of t.matchAll(re)){if(m.index<i)continue;const g=groups(t,m.index+m[0].length,4);if(!g)continue;const [n,a,b]=g.groups;if(!/^[23456]$/.test(n.trim()))continue;out+=t.slice(i,m.index)+'\\[\\begin{array}{'+'c'.repeat(+n)+'}'+mathCells(a)+'\\\\'+mathCells(b)+'\\end{array}\\]';i=g.index}return out+t.slice(i)
}
function excerptWrappers(t){
 const ranges=[...t.matchAll(delimiters)].map(m=>[m.index,m.index+m[0].length]);
 const re=/\\(makebox|mbox|textcolor|gsqurlb|gsqurl|gsqfigpair|gsqfig|gsqinclude|gsqwrap|includegraphics)\b(?:\[[^\]\r\n]*\]){0,2}/g;
 let pos=0,out='';for(const m of t.matchAll(re)){if(m.index<pos||ranges.some(z=>m.index>=z[0]&&m.index<z[1]))continue;
  const k=m[1],n=k==='gsqfigpair'?4:/^(?:textcolor|gsqurlb|gsqurl)$/.test(k)?2:1,g=groups(t,m.index+m[0].length,n);if(!g)continue;
  out+=t.slice(pos,m.index)+(k.startsWith('gsqfig')||/^(gsqinclude|gsqwrap|includegraphics)$/.test(k)?'〔配图见教材〕':k.startsWith('gsqurl')?'〔原书注释链接〕':excerptWrappers(g.groups.at(-1)));pos=g.index
 }return out+t.slice(pos)
}
function cleanup(t){return excerptWrappers(stripTables(t)).replace(/\\(?:begin|end)\{(?:center|flushleft|flushright|figure|tabular)\}/g,'').replace(/\[\s*图[:：]\s*[^\]\r\n]+\.(?:svg|png|jpe?g)\s*\]/gi,'〔配图见教材〕').replace(/\\LaTeX(?:\{\})?\b/g,'LaTeX').replace(/\\(?:begin|end)\{gsq(?:keep|pairstart)\}/g,'').replace(/\\begin\{minipage\}(?:\[[tcb]\])?\{(?:[\d.]+)\\linewidth\}|\\end\{minipage\}/g,'').replace(/\\(?:addvspace|vspace)\*?\{\s*[\d.]+\s*(?:pt|cm|mm|em)\s*\}/g,'').replace(/\\(?:noindent|gsqsongfont|gsqunicodefont)\b/g,'').replace(/\\par\b/g,'\n').replace(/\\underline\s*\{\s*\\hspace\s*\{[\d.]+(?:cm|em|mm)\}\s*\}/g,'________').replace(/\\gsqstop(?:\{\})?/g,'。')
.replace(/\\quads\.t\./g,'\\quad\\text{s.t.}').replace(/\\Rightarrowy(?=_1')/g,'\\Rightarrow y').replace(/\$\$\s*\\begin\{aligned\}\s*\$\$\s*(&=\\int_0\^\{\\pi\}[^$]+?\\end\{aligned\})\}(?=\s*【注意】\s*标红部分)/g,(_,b)=>'$$ \\begin{aligned}\\phantom{\\mathrm{HS}}'+b+' $$')}
function closeParen(s,start){let depth=0;for(let j=start;j<s.length;j++){if(s[j]==='\\'){j++;continue}if(s[j]==='(')depth++;if(s[j]===')'&&!--depth)return j}return -1}
function calls(s){let out='';for(let i=0;i<s.length;){const m=s.slice(i).match(/^(sqrt|abs)\s*\(/);if(m&&(i===0||!/[a-zA-Z\\]/.test(s[i-1]))){const a=i+m[0].length-1,b=closeParen(s,a);if(b>=0){out+=(m[1]==='sqrt'?'\\sqrt{':'\\left|')+calls(s.slice(a+1,b))+(m[1]==='sqrt'?'}':'\\right|');i=b+1;continue}}
 const c=s[i++];if(c==='^'||c==='_'){const m=s.slice(i).match(/^\s*\(/);if(m){const a=i+m[0].length-1,b=closeParen(s,a);if(b>a){out+=c+'{'+calls(s.slice(a+1,b))+'}';i=b+1;continue}}}out+=c}return out}
function chars(s,explicit=false){let out='',stack=[false],text=false;for(let i=0;i<s.length;){const c=s[i], cmd=c==='\\'&&s.slice(i).match(/^\\(?:[A-Za-z]+|.)/s);
  if(cmd){if(stack.at(-1)&&/^\\(?:text|textrm|textup|textit|textbf)$/.test(cmd[0])){const child=groups(s,i+cmd[0].length,1);if(child){out+=child.groups[0];i=child.index;continue}}out+=cmd[0];text=/^\\(?:text|mbox|textrm|textup|textit|textbf|textsf|texttt)$/.test(cmd[0]);i+=cmd[0].length;continue}
  if(c==='{'){stack.push(text||stack.at(-1));text=false;out+=c;i++;continue}
  if(c==='}'){if(stack.length>1)stack.pop();text=false;out+=c;i++;continue}if(!/\s/.test(c))text=false;if(stack.at(-1)){out+=c;i++;continue}
  const scr=Object.hasOwn(sup,c)?sup:Object.hasOwn(sub,c)?sub:null;if(scr){let j=i,val='';while(j<s.length&&Object.hasOwn(scr,s[j]))val+=scr[s[j++]];out+=(scr===sup?'^':'_')+'{'+val+'}';i=j;continue}
  if((c==='^'||c==='_')&&s[i+1]){const next=s[i+1],m=s.slice(i+1).match(/^\d{2,}/)?.[0];if(m||Object.hasOwn(special,next)){out+=c+'{'+chars(m||next,true)+'}';i+=(m||next).length+1;continue}}
  if(Object.hasOwn(special,c)){out+=special[c];i++;continue}
  if(/[\u3400-\u9fff，。、；！？：]/.test(c)){let j=i+1;while(j<s.length&&/[\u3400-\u9fff，。、；！？：]/.test(s[j]))j++;out+='\\text{'+s.slice(i,j)+'}';i=j;continue}
  if(!explicit&&/[A-Za-z]/.test(c)){const m=s.slice(i).match(/^[A-Za-z]+/)[0],fn=func.has(m)?m:[...func].find(f=>m.length===f.length+1&&m.startsWith(f)&&/^[xyzutvn]$/.test(m.slice(-1)));
   if(fn)out+='\\'+fn+' '+m.slice(fn.length);
   else if(oper.has(m))out+='\\operatorname{'+m+'}';
   else if(named.has(m))out+='\\'+m+' ';
   else if(diff.test(m))out+=m.replace(/d([A-Za-z])/g,'\\mathrm{d}$1\\,').replace(/\\,$/,'');
   else if(/^(HS|LHS|RHS)$/.test(m))out+='\\mathrm{'+m+'}';
   else out+=m;i+=m.length;continue
  }out+=c;i++
 }return out.trim()}
function quoteLooseBraces(s){const loose=new Set(),stack=[];for(let i=0;i<s.length;i++){if(s[i]==='\\'){i++;continue}if(s[i]==='{')stack.push(i);else if(s[i]==='}'){if(!stack.length)loose.add(i);else stack.pop()}}for(const i of stack)loose.add(i);if(!loose.size)return s;
 let out='';for(let i=0;i<s.length;i++)out+=(loose.has(i)?'\\':'')+s[i];return out
}
function tex(s,explicit){const raw=(explicit?s.trim():quoteLooseBraces(s.trim())).replace(/(\\\\)\[\s*[-\d.]+\s*(?:bp|pt|em|ex)\s*\]/g,'$1').replace(/(?<!\\)_{2,}/g,'\\underline{\\hspace{2.2em}}').replace(/\\(textcolor|color)\{(gsqaccent|gsqgreen|gsqorange2|gsqcurvepurple)\}/g,(_,cmd,k)=>'\\'+cmd+'{'+({gsqaccent:'#166970',gsqgreen:'#166970',gsqorange2:'#C45911',gsqcurvepurple:'#704096'})[k]+'}');return chars(explicit?raw:calls(raw),explicit).replace(/\\(?:href|url|style|class|cssId|require|includegraphics|input|htmlStyle|htmlClass|htmlId|newcommand|renewcommand|def)\b/g,'\\text{［命令略］}')}
function scan(s){const seq=[...s.matchAll(token)].map(m=>m[0]),out=[];let m='',p='',strength=0,stack=[];
 function text(){if(p){out.push(part(p));p=''}}
 function finish(){if(!m)return;const l=m.match(/^\s*/)[0],r=m.match(/\s*$/)[0];let t=m.trim();const suffix=t.match(/[;,.:]+$/)?.[0]||'';if(suffix)t=t.slice(0,-suffix.length);
  if(t&&strength&&(strength>1||t.length>1||word(t)>0||unicode(t[0]))&&!/^[-–— ]*\d{1,4}(?:[-–—]\d{1,4})?$/u.test(t)){p+=l;text();out.push(part(t,tex(t,false)));p+=suffix+r}
  else p+=m;m='';strength=0;stack=[]
 }
 for(let i=0;i<seq.length;i++){const t=seq[i],n=seq[i+1]||'';if(/[\r\n]/.test(t)){finish();p+=t;continue}
  if(t==='·'||t==='–'){const previous=seq.slice(0,i).findLast(x=>x.trim())||'',next=seq.slice(i+1).find(x=>x.trim())||'';if(!((word(previous)||unicode(previous)||/^[\d.)\]}]+$/.test(previous))&&(word(next)||unicode(next)||/^[\d.(\[{]+$/.test(next)))){finish();p+=t;continue}}
  const w=t[0]==='\\'?3:word(t)||(Array.from(t).length===1&&unicode(t)?3:0);
  if(/^[ \t\u00a0\u3000]+$/.test(t)||/^[\d.]+$/.test(t)){m+=t;continue}
  if(w){m+=t;strength+=w;continue}
  if(t.length===1&&/[([{]/.test(t)){m+=t;stack.push(t);continue}
  if(t.length===1&&/[)\]}]/.test(t)){if(stack.length){m+=t;stack.pop();continue}finish();p+=t;continue}
  if(t===','&&stack.length){m+=t;continue}
  if(t.length===1&&/[=+^_*/<>|'-]/.test(t)){if(t==='_'&&!strength&&!m.trim()){p+=t;continue}m+=t;if(/[=^*+\/<>]/.test(t)&&/\d/.test(m)&&/^[\d.]+$/.test(n))strength+=2;continue}
  finish();p+=t
 }finish();text();return out}
function plain(s){const out=[];let i=0;for(const m of s.matchAll(protect)){if(m.index>i)out.push(...scan(s.slice(i,m.index)));out.push(part(m[0]));i=m.index+m[0].length}if(i<s.length)out.push(...scan(s.slice(i)));return out}
function segments(s,opt={}){s=String(s??'');if(opt.clean!==false)s=cleanup(s);
 s=s.replace(/∑\(\s*([a-z])\s*=\s*(\d+)\s*(?:至|到)\s*(∞|\d+)\s*\)\s*([0-9a-z]+\/[a-z][⁰¹²³⁴⁵⁶⁷⁸⁹]+)?/g,(_,v,l,r,a)=>'\\(\\sum_{'+v+'='+l+'}^{'+(r==='∞'?'\\infty':r)+'} '+(a||'')+'\\)');
 if(opt.answerChoice&&/^\s*[(（]?[A-D](?:[、,， ]+[A-D])*[)）]?\s*$/.test(s))return [part(s,s.trim().replace(/[A-D]/g,x=>'\\mathrm{'+x+'}').replace(/[、，]/g,','))];
 if(opt.answerChoice&&/^\s*[+−-]?\d+(?:[./]\d+)?\s*$/.test(s))return [part(s,tex(s,false))];
 const detect=t=>opt.detect===false?[part(t)]:plain(t),out=[];let i=0;
 for(const m of s.matchAll(delimiters)){if(m.index>i)out.push(...detect(s.slice(i,m.index)));const t=m[0],d=t.startsWith('\\[')||t.startsWith('$$'),q=t.charCodeAt(0)===96,n=(d||t[0]==='\\')?2:1,raw=t.slice(n,-n);
 if(q)out.push(...detect(raw));else out.push(part(t,tex(raw,true),d));i=m.index+t.length}
 if(i<s.length)out.push(...detect(s.slice(i)));return out.filter(t=>t.text||t.tex)
}
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function fit(s,opt){let left=opt?.limit;if(!left)return segments(s,opt);const out=[];for(const p of segments(s,opt)){const n=p.tex?Math.min(17,Array.from(p.text).length):Array.from(p.text).length;if(n>left){if(p.tex&&!out.some(x=>x.tex))out.push(p);else if(!p.tex&&left>0)out.push(part(Array.from(p.text).slice(0,left).join('')));out.push(part('…'));break}out.push(p);left-=n}return out}
const markup=p=>p.tex?'<span class="kg-formula'+(p.display?' kg-formula-block':'')+'" data-kg-tex="'+esc(p.tex)+'" data-kg-source="'+esc(p.text)+'"></span>':esc(p.text);
const html=(s,opt)=>fit(s,opt).map(markup).join('');
if(typeof document==='undefined')return {segments,fit,html,markup,cleanup,tex};
const own=document.currentScript,source=own?.dataset.mathSrc||new URL('../../../docs/vendor/mathjax/es5/tex-chtml.js',own?.src||location.href).href,reader=own?.dataset.mathMode==='reader';
const st=document.createElement('style');st.textContent='.kg-formula{display:inline-block;max-width:100%;vertical-align:baseline;color:inherit}.kg-formula:empty{min-width:.55em;min-height:.86em;vertical-align:middle}.kg-formula-block{display:block;max-width:100%;overflow:auto;overscroll-behavior:contain}.kg-formula-block>mjx-container{margin:.4em auto!important}.kg-formula[data-kg-state=error]{font:500 .83em/1.25 system-ui,sans-serif}.kg-svg-label{width:100%;height:100%;display:flex;align-items:center;justify-content:center;text-align:center;line-height:1.14;overflow:hidden;pointer-events:none;font:12px/1.14 var(--sans,system-ui,sans-serif);color:var(--ink,#1e2b34)}.kg-svg-label>span{display:block;max-width:100%;overflow-wrap:anywhere}.diagram .root .kg-svg-label{color:white}';document.head.append(st);
// Overlay a ring on MathJax's double integral using only the bundled TeX fonts.
// Match the different widths of the display and inline integral glyphs.
const oiint=String.raw`\mathop{\mathrlap{\mathchoice
  {\mkern6mu\bigcirc}{\mkern5mu\scriptstyle\bigcirc}
  {\mkern5mu\scriptscriptstyle\bigcirc}{\mkern3mu\scriptscriptstyle\bigcirc}}\iint}\nolimits`;
// Anchor the ellipse to the integral glyph, not the subscript or operator box.
// The TeX strokes sit slightly right of the midpoint of the font's advance.
st.textContent+=`
mjx-c.kg-oiint{position:relative}
mjx-c.kg-oiint::after{
 content:"";position:absolute;left:52.8%;top:50%;transform:translate(-50%,-50%);
 width:.78em;height:.43em;box-sizing:border-box;border:.045em solid currentColor;border-radius:50%
}
mjx-c.kg-oiint.TEX-S2::after{left:52%;width:1.12em;height:.62em}
`;
function fitSurfaceRing(root){
 for(const integral of root.querySelectorAll('mjx-c.mjx-c222C')){
  const ring=integral.parentElement.previousElementSibling?.querySelector('mjx-mpadded .mjx-c25EF');
  if(!ring)continue;
  ring.style.visibility='hidden';
  integral.classList.add('kg-oiint')
 }
}
const mods=['mathtools','color','unicode','textmacros'],config={loader:{load:mods.map(k=>'[tex]/'+k)},tex:{packages:{'[-]':['autoload','require','newcommand'],'[+]':mods},macros:{oiint,dm:['{\\displaystyle #1}',1],gsqangle:['\\overset{\\frown}{#1}',1],symbfit:['\\boldsymbol{#1}',1],gsqstop:'。',xlongequal:['\\mathrel{\\overset{#2}{\\underset{#1}{=}}}',2,''],gsqred:['{\\color{#166970}{#1}}',1],gsqblue:['{\\color{#166970}{#1}}',1],gsqgreen:['{\\color{#166970}{#1}}',1],gsqteal:['{\\color{#166970}{#1}}',1],gsqorange:['{\\color{#A45B2A}{#1}}',1],gsqpurple:['{\\color{#704096}{#1}}',1],gsqaccent:['{\\color{#166970}{#1}}',1],gsqrefnumcircle:['\\text{(#1)}',1]}},startup:{typeset:false}};
let jaxPromise,running=null;const waiting=new Set(),memo=new Map();let styleSheet=null;
function jax(){if(jaxPromise)return jaxPromise;return jaxPromise=(async()=>{
 if(reader&&document.readyState==='loading')await new Promise(r=>document.addEventListener('DOMContentLoaded',r,{once:true}));
 if(window.MathJax?.startup?.promise)await window.MathJax.startup.promise;
 if(window.MathJax?.tex2chtmlPromise)return window.MathJax;
 if(reader&&[...document.scripts].some(s=>s.src.includes('tex-chtml.js'))){if(document.readyState!=='complete')await new Promise(r=>window.addEventListener('load',r,{once:true}));if(window.MathJax?.startup?.promise)await window.MathJax.startup.promise;if(window.MathJax?.tex2chtmlPromise)return window.MathJax}
 window.MathJax=config;await new Promise((ok,no)=>{const v=document.createElement('script');v.src=source;v.onload=ok;v.onerror=no;document.head.append(v)});await window.MathJax.startup.promise;return window.MathJax
 })()}
function failure(s){s.textContent='［公式见原文］';s.dataset.kgState='error';s.title='此式未能排版，请到所附教材或原卷核对。'}
async function pump(){let mj=null;try{mj=await jax()}catch{}
 while(waiting.size){const batch=[...waiting].slice(0,300);for(const s of batch){waiting.delete(s);if(!s.isConnected||s.dataset.kgState)continue;const source=s.dataset.kgTex,d=s.classList.contains('kg-formula-block'),key=(d?'D':'I')+source;
  if(!mj||!source){failure(s);continue}
  try{let rendered=memo.get(key);if(!rendered){rendered=await mj.tex2chtmlPromise(source,{display:d});if(rendered.querySelector('mjx-merror,[data-mjx-error]'))throw new Error('TeX');if(source.includes('\\oiint'))fitSurfaceRing(rendered);if(memo.size>1800)memo.delete(memo.keys().next().value);memo.set(key,rendered)}
   if(s.isConnected){s.replaceChildren(rendered.cloneNode(true));s.dataset.kgState='done'}
  }catch{failure(s)}
 }
 if(mj?.chtmlStylesheet){const fresh=mj.chtmlStylesheet();if(fresh!==styleSheet||!styleSheet?.isConnected){const old=fresh.id&&document.getElementById(fresh.id);if(old&&old!==fresh)old.replaceWith(fresh);else if(!fresh.isConnected)document.head.append(fresh);styleSheet=fresh}}
 }}
function queue(root=document){const sel='.kg-formula[data-kg-tex]:not([data-kg-state])';if(root.nodeType===1&&root.matches(sel))waiting.add(root);for(const el of root.querySelectorAll?.(sel)||[])waiting.add(el);
 if(waiting.size&&!running)running=pump().finally(()=>{running=null;if(waiting.size)queue()});return running||Promise.resolve()
}
function fill(el,s,opt){el.innerHTML=html(s,opt);queue(el);return el}
function append(el,s,opt){el.insertAdjacentHTML('beforeend',html(s,opt));queue(el);return el}
function scanText(root){if(!root||root.nodeType!==1)return;const walk=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),jobs=[];for(let n;(n=walk.nextNode());){const p=n.parentElement;if(!p||p.closest('.math,.display-math,.kg-formula,mjx-container,script,style,textarea,input,option,select,code,a[href^="http"],svg,.id,.code,.kg-skip-math,.part-title,.question-number,.exam-tag,.sub-label,.kg-label,.nav-chapter'))continue;const z=segments(n.nodeValue,{clean:false});if(z.some(p=>p.tex))jobs.push([n,z])}for(const [n,z]of jobs){const t=document.createElement('template');t.innerHTML=z.map(markup).join('');n.replaceWith(t.content)}queue(root)}
function start(){queue();const o=new MutationObserver(rs=>{for(const r of rs)for(const el of r.addedNodes)if(el.nodeType===1)queue(el)});o.observe(document.body,{subtree:true,childList:true})}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start,{once:true});else start();
return {segments,fit,html,markup,fill,append,queue,scanText,cleanup,tex};
});
