(() => {
  'use strict';
  const root = '/calculus-exercise-solutions/pdf-view/';
  const supported = /^\/calculus-exercise-solutions\/(?:calculus-exercises-a4|kg\/local\/(?:pdf|study)\/aii?_(?:midterm|final))\.pdf$/i;
  let host = window;
  try {
    while (host.parent !== host && host.parent.location.origin === location.origin) host = host.parent;
  } catch {}
  function describe(link) {
    if (!link) return;
    const u = new URL(link.href,location.href);
    if (u.origin !== location.origin || !supported.test(u.pathname)) return;
    const file = u.pathname;
    const section = location.pathname.split('/').pop().replace(/\.html$/,'');
    const ref = location.hash.slice(1);
    const fallback = file.startsWith('/calculus-exercise-solutions/calculus-exercises-') ?
       (bookPages[ref] || bookPages[section] || 1) : 1;
    const page = Number(new URLSearchParams(u.hash.slice(1)).get('page')) || fallback;
    return {file,page};
  }
  const bookPages = {"index": 1, "conclusions": 9, "preface-v1": 5, "preface-v2": 3, "supp-1": 15, "supp-10": 50, "supp-11": 59, "supp-12": 61, "supp-13": 77, "supp-14": 78, "supp-15": 82, "supp-16": 84, "supp-17": 85, "supp-18": 86, "supp-19": 89, "supp-2": 16, "supp-20": 93, "supp-21": 102, "supp-22": 102, "supp-23": 112, "supp-24": 125, "supp-25": 126, "supp-26": 126, "supp-27": 130, "supp-28": 131, "supp-29": 146, "supp-3": 18, "supp-30": 147, "supp-31": 153, "supp-32": 154, "supp-33": 155, "supp-34": 160, "supp-35": 168, "supp-36": 179, "supp-37": 185, "supp-38": 196, "supp-39": 199, "supp-4": 23, "supp-40": 200, "supp-41": 205, "supp-42": 208, "supp-43": 216, "supp-44": 229, "supp-45": 239, "supp-46": 258, "supp-47": 258, "supp-48": 266, "supp-49": 299, "supp-5": 24, "supp-50": 302, "supp-51": 314, "supp-52": 317, "supp-53": 322, "supp-54": 326, "supp-55": 333, "supp-56": 335, "supp-57": 344, "supp-58": 347, "supp-59": 350, "supp-6": 29, "supp-60": 351, "supp-61": 360, "supp-62": 366, "supp-63": 370, "supp-64": 382, "supp-65": 387, "supp-66": 399, "supp-67": 426, "supp-68": 427, "supp-69": 443, "supp-7": 33, "supp-70": 452, "supp-71": 455, "supp-72": 463, "supp-73": 464, "supp-74": 465, "supp-75": 470, "supp-76": 471, "supp-77": 472, "supp-78": 486, "supp-79": 491, "supp-8": 34, "supp-80": 492, "supp-81": 495, "supp-82": 497, "supp-83": 501, "supp-84": 514, "supp-85": 515, "supp-86": 516, "supp-87": 518, "supp-88": 518, "supp-89": 542, "supp-9": 40, "supp-90": 544, "supp-91": 559, "supp-92": 570, "supp-93": 585, "xiti1-1": 10, "xiti1-2": 16, "xiti1-3": 25, "xiti1-4": 29, "xiti1-5": 33, "xiti1-6": 42, "zongxiti1": 51, "xiti2-1": 56, "xiti2-2": 62, "xiti2-3": 64, "xiti2-4": 69, "xiti2-5": 73, "zongxiti2": 79, "xiti3-1": 84, "xiti3-2": 95, "xiti3-3": 101, "xiti3-4": 113, "xiti3-5": 124, "xiti3-6": 130, "xiti3-7": 135, "zongxiti3": 138, "xiti4-1": 144, "xiti4-2": 146, "xiti4-3": 153, "xiti4-4": 168, "xiti4-5": 184, "xiti4-6": 194, "xiti4-7": 208, "xiti4-8": 229, "zongxiti4": 238, "xiti5-1": 254, "xiti5-2": 257, "xiti5-3": 265, "xiti5-4": 272, "xiti5-5": 280, "zongxiti5": 290, "xiti6-1": 301, "xiti6-2": 306, "xiti6-3": 310, "xiti6-4": 319, "xiti6-5": 330, "zongxiti6": 348, "xiti7-1": 358, "xiti7-2": 359, "xiti7-3": 365, "xiti7-4": 377, "xiti7-5": 383, "xiti7-6": 392, "xiti7-7": 397, "xiti7-8": 405, "xiti7-9": 412, "zongxiti7": 415, "xiti8-1": 422, "xiti8-2": 425, "xiti8-3": 454, "xiti8-4": 463, "xiti8-5": 470, "zongxiti8": 478, "xiti9-1": 486, "xiti9-2": 491, "xiti9-3": 501, "xiti9-4": 508, "xiti9-5": 514, "xiti9-6": 521, "xiti9-7": 528, "zongxiti9": 530, "xiti10-1": 546, "xiti10-2": 547, "xiti10-3": 553, "xiti10-4": 558, "xiti10-5": 564, "xiti10-6": 567, "xiti10-7": 569, "xiti10-8": 578, "zongxiti10": 580};
  document.addEventListener('click', e => {
    const a=e.target.closest?.('a[href]');
    if(!a || a.hasAttribute('download')) return;
    const ref=describe(a);
    if(!ref) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if(ref.file.endsWith('/calculus-exercises-a4.pdf')){
      host.location.assign(ref.file+'#page='+ref.page);
      return;
    }
    (host.openStudyPDF || window.openStudyPDF)(ref);
  }, true);
  const label = file => {
    if(file.startsWith('/calculus-exercise-solutions/calculus-exercises-')) return '高等数学习题全解';
    return '微积分 '+(file.includes('/aii_')?'AII':'AI')+(file.includes('final')?' 期末':' 期中')+
      (file.includes('/study/')?' · 学习版':' · 原卷');
  };
  let active=null, modulePromise;
  const key='calculusPdfView';
  function hide() {
    if(!active)return;
    const old=active;
    active=null;
    old.render?.cancel();
    old.task?.destroy().catch(()=>{});
    old.panel.close();
    old.panel.remove();
    document.documentElement.style.overflow=old.overflow;
    old.focus?.focus?.({preventScroll:true});
    window.scrollTo(old.x,old.y);
  }
  function display(ref) {
    if (!ref || !supported.test(ref.file)) return;
    hide();
    const panel=document.createElement('dialog');
    panel.className='calc-pdf'; panel.setAttribute('aria-label','PDF 阅读器');
    panel.innerHTML='<header><button type="button" data-act="back">← 返回</button><strong></strong>'+
      '<div><button data-act="prev" aria-label="上一页">‹</button><input aria-label="PDF 页码" type="text" inputmode="numeric" size="3"> / <span data-total>…</span><button data-act="next" aria-label="下一页">›</button></div>'+
      '<div><button data-act="minus" aria-label="缩小">−</button><button data-act="fit">适宽</button><button data-act="plus" aria-label="放大">+</button></div></header>'+
      '<section tabindex="0" aria-label="PDF 正文"></section><output role="status">正在打开 PDF…</output>';
    const v=active={panel,ref:{...ref},zoom:1,focus:document.activeElement,x:scrollX,y:scrollY,overflow:document.documentElement.style.overflow,seq:0};
    const $=s=>panel.querySelector(s), btn=name=>$('[data-act="'+name+'"]');
    const box=$('section'), status=$('output'), field=$('input');
    $('strong').textContent=label(ref.file);
    field.value=ref.page;
    document.body.append(panel);
    panel.showModal();
    document.documentElement.style.overflow='hidden';
    function back() {
      if(history.state?.[key]) history.back();
      else hide();
    }
    panel.oncancel=e=>{e.preventDefault();back()};
    btn('back').onclick=back;
    function notice(text){status.textContent=text;status.hidden=!text}
    function fail(){
      if(active!==v)return;
      notice('PDF 未能载入。');
      const retry=document.createElement('button');retry.textContent='重试';
      retry.onclick=()=>display(v.ref);status.append(retry);
    }
    async function render(n,reset=true) {
      if(active!==v || !v.pdf)return;
      const seq=++v.seq;
      n=Math.max(1,Math.min(v.pdf.numPages,Math.trunc(Number(n))||v.ref.page));
      v.ref.page=n;field.value=n;btn('prev').disabled=n===1;btn('next').disabled=n===v.pdf.numPages;
      history.replaceState({...history.state,[key]:v.ref},'');
      v.render?.cancel();
      notice('正在打开第 '+n+' 页…');
      try {
        const page=await v.pdf.getPage(n);
        if(active!==v || seq!==v.seq)return;
        const dim=page.getViewport({scale:1});
        const width=Math.max(160,Math.min(1060,box.clientWidth-(box.clientWidth<640?12:42))*v.zoom);
        const ratio=Math.min(window.devicePixelRatio||1,2.5,Math.sqrt(11000000*dim.width/dim.height)/width);
        const viewport=page.getViewport({scale:width*ratio/dim.width});
        const c=document.createElement('canvas');
        c.setAttribute('aria-label',label(ref.file)+'，第 '+n+' 页');
        c.width=Math.ceil(viewport.width);c.height=Math.ceil(viewport.height);
        c.style.width=width+'px';
        v.render=page.render({canvasContext:c.getContext('2d'),viewport});
        await v.render.promise;
        if(active!==v || seq!==v.seq)return;
        box.replaceChildren(c);
        if(reset)box.scrollTo(0,0);
        panel.dataset.page=String(n);
        notice('');
        page.cleanup();
      } catch(err){if(seq===v.seq && err.name!=='RenderingCancelledException')fail()}
    }
    const go=delta=>render(v.ref.page+delta);
    btn('prev').onclick=()=>go(-1);btn('next').onclick=()=>go(1);
    for(const [a,m] of [['minus',0.8],['fit',0],['plus',1.25]])
      btn(a).onclick=()=>{v.zoom=m?Math.min(4,Math.max(.5,v.zoom*m)):1;render(v.ref.page,false)};
    field.onfocus=()=>field.select();
    field.onchange=()=>render(field.value);
    field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();field.blur();box.focus()}};
    panel.addEventListener('keydown',e=>{
      if(e.target===field||e.altKey||e.ctrlKey||e.metaKey)return;
      if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();go(e.key==='ArrowLeft'?-1:1)}
    });
    let timer;
    const size=()=>{clearTimeout(timer);timer=setTimeout(()=>render(v.ref.page,false),180)};
    window.addEventListener('resize',size);
    panel.onclose=()=>{clearTimeout(timer);window.removeEventListener('resize',size)};
    (async()=>{
      const lib=await (modulePromise ||= import(root+'pdf.min.mjs'));
      if(v!==active)return;
      lib.GlobalWorkerOptions.workerSrc=root+'pdf.worker.min.mjs';
      v.task=lib.getDocument({url:ref.file,cMapUrl:root+'cmaps/',cMapPacked:true,
         standardFontDataUrl:root+'standard_fonts/',wasmUrl:root+'wasm/',isEvalSupported:false});
      v.pdf=await v.task.promise;
      if(v!==active)return;
      $('[data-total]').textContent=v.pdf.numPages;
      await render(v.ref.page);
    })().catch(fail);
  }
  window.openStudyPDF=ref=>{
    if(!supported.test(ref?.file))return;
    if(active)history.replaceState({...history.state,[key]:ref},'');
    else history.pushState({...history.state,[key]:ref},'');
    display(ref);
  };
  window.addEventListener('popstate',e=>{
    if(!active && !e.state?.[key])return;
    if(e.state?.[key])display(e.state[key]);else hide();
  });
  if(history.state?.[key]) display(history.state[key]);
})();
