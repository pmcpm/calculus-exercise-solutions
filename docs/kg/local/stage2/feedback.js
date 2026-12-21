(()=>{
 const labels=['有帮助','解答有误','漏掉考点','引用不准','讲解不清','其他'];
 window.attachRating=(turn,actions)=>{
  const a=turn.answer;if(!a||turn.run?.state==='pending')return;
  const id=a.answer_id||turn.turn_id;
  const flag='calc.rating.'+id;
  const button=document.createElement('button');button.type='button';button.textContent=sessionStorage.getItem(flag)?'已反馈':'评价回答';
  actions.append(button);
  button.onclick=()=>{
   const d=document.createElement('dialog');d.className='rating-dialog';
   d.innerHTML='<form><strong>这条回答怎么样？</strong><div class="ratings"></div><label>补充说明（选填）<textarea maxlength="300" rows="3" placeholder="例如，漏掉了哪一年的考题？"></textarea></label><small>仅提交评价和补充说明，帮助改进解答。</small><p role="status"></p><footer><button type="button">取消</button><button type="submit">提交评价</button></footer></form>';
   const form=d.querySelector('form'),note=d.querySelector('textarea'),msg=d.querySelector('p'),send=d.querySelector('[type=submit]');
   for(const item of labels){
    const label=document.createElement('label'),input=document.createElement('input');
    input.type='radio';input.name='rating';input.value=item;input.required=true;
    input.checked=sessionStorage.getItem(flag)===item;label.append(input,document.createTextNode(item));d.querySelector('.ratings').append(label)
   }
   const mode=a.mode==='exam_frequency'?'真题考频':/chapter|review/.test(a.mode)?'章节复习':turn.context?.length?'题目解答':'其他';
   d.querySelector('footer button').onclick=()=>d.close();d.onclose=()=>d.remove();
   form.onsubmit=async e=>{
    e.preventDefault();send.disabled=true;msg.textContent='提交中…';
    try{
     const kind=form.elements.rating.value;
     const ok=await window.KGChatLive.rate({answer:id,mode,kind,note:note.value.trim()});
     if(!ok){msg.textContent='连接课堂后即可提交。';return}
     sessionStorage.setItem(flag,kind);button.textContent='已反馈';d.close()
    }catch{msg.textContent='暂时无法提交，请稍后再试。'}finally{send.disabled=false}
   };
   document.body.append(d);d.showModal()
  }
 }
})();
