'use strict';
// 草稿只在内存中保存，不把提示词写入浏览器缓存。
let clients=[],currentId='cn';
const currentClient=()=>clients.find(c=>c.id===currentId);
const normal=s=>s.replace(/\r\n?/g,'\n');
const changed=()=>!$('promptPage').hidden&&currentClient()&&$('draft').value!==normal(currentClient().text);
const leaveEditor=()=>!changed()||window.confirm('当前提示词有未保存的修改，确定放弃草稿？');
const recipients=()=>[...$('recipients').querySelectorAll('input:checked')].map(el=>clients.find(c=>c.id===el.value));
// 提示词默认按 Markdown 预览，切换到编辑时仍操作原 textarea，保存与校验逻辑不变。
let promptMode='preview';
// 行内 Markdown 只处理常见语法：先转义 HTML，再替换行内代码、加粗、斜体和链接。
function inlineMarkdown(text){
  const codes=[];
  let html=esc(text).replace(/`([^`]+)`/g,(m,code)=>{codes.push(code);return '\u0001'+(codes.length-1)+'\u0001';});
  html=html.replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/\*([^*\n]+)\*/g,'<em>$1</em>');
  html=html.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,'<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  return html.replace(/\u0001(\d+)\u0001/g,(m,i)=>'<code>'+codes[Number(i)]+'</code>');
}
// 块级 Markdown 支持标题、围栏代码块、引用、有序/无序列表、分隔线与段落，不执行原始 HTML。
function renderMarkdown(source){
  const lines=String(source??'').replace(/\r\n?/g,'\n').split('\n');
  const out=[],paragraph=[];
  const flush=()=>{if(paragraph.length){out.push('<p>'+paragraph.map(inlineMarkdown).join('<br>')+'</p>');paragraph.length=0;}};
  let i=0;
  while(i<lines.length){
    const line=lines[i];
    if(/^\s*```/.test(line)){
      flush();
      const code=[];i++;
      while(i<lines.length&&!/^\s*```\s*$/.test(lines[i])){code.push(lines[i]);i++;}
      if(i<lines.length)i++;
      out.push('<pre><code>'+esc(code.join('\n'))+'</code></pre>');
      continue;
    }
    if(!line.trim()){flush();i++;continue;}
    const heading=/^(#{1,6})\s+(.*)$/.exec(line);
    if(heading){flush();const level=heading[1].length;out.push('<h'+level+'>'+inlineMarkdown(heading[2].trim())+'</h'+level+'>');i++;continue;}
    if(/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)){flush();out.push('<hr>');i++;continue;}
    if(/^\s*>/.test(line)){
      flush();const quote=[];
      while(i<lines.length&&/^\s*>/.test(lines[i])){quote.push(lines[i].replace(/^\s*>\s?/,''));i++;}
      out.push('<blockquote>'+quote.map(l=>'<p>'+inlineMarkdown(l)+'</p>').join('')+'</blockquote>');
      continue;
    }
    const item=/^(\s*)([-*+]|\d+\.)\s+(.*)$/.exec(line);
    if(item){
      flush();
      const ordered=/\d/.test(item[2]),tag=ordered?'ol':'ul',items=[];
      while(i<lines.length){
        const next=/^(\s*)([-*+]|\d+\.)\s+(.*)$/.exec(lines[i]);
        if(!next||(/\d/.test(next[2])!==ordered))break;
        items.push('<li>'+inlineMarkdown(next[3])+'</li>');i++;
      }
      out.push('<'+tag+'>'+items.join('')+'</'+tag+'>');
      continue;
    }
    paragraph.push(line);i++;
  }
  flush();
  return out.join('');
}
function renderPreview(){
  const text=$('draft').value;
  $('mdPreview').innerHTML=text.trim()?renderMarkdown(text):'<p class="dim">暂无提示词内容，点击“编辑”填写。</p>';
}
function setPromptMode(mode,focus=false){
  promptMode=mode==='edit'?'edit':'preview';
  const editing=promptMode==='edit';
  $('mdPreview').hidden=editing;
  $('draft').hidden=!editing;
  $('modePreview').classList.toggle('chosen',!editing);
  $('modeEdit').classList.toggle('chosen',editing);
  $('modePreview').setAttribute('aria-pressed',String(!editing));
  $('modeEdit').setAttribute('aria-pressed',String(editing));
  if(editing){if(focus)$('draft').focus();}
  else renderPreview();
}

// 回读当前文件版本，只有用户进入提示词页才读取提示词内容。
async function loadPrompts(){
  const data=await api('prompts');
  clients=data.clients;preview=data.preview;
  // 只展示本机已初始化用户目录的客户端，当前目标不存在时切到第一个可用项。
  const ready=clients.filter(c=>c.ready);
  if(!ready.some(c=>c.id===currentId))currentId=ready[0]?.id||'';
  $('catalog').hidden=true;$('history').hidden=true;$('promptPage').hidden=false;
  for(const tab of ['library','prompts','logs'])$(tab).classList.toggle('active',tab==='prompts');
  chooseClient(currentId);
}
function chooseClient(id){
  currentId=id;
  const doc=currentClient();
  const ready=clients.filter(c=>c.ready);
  $('clients').innerHTML=ready.map(c=>'<button data-key="'+c.id+'" class="'+(c.id===id?'chosen':'')+'" aria-pressed="'+(c.id===id)+'"><span class="icon '+({cn:'violet',intl:'blue',opencode:'cyan',dsh:'blue',agy:'green',codex:'cyan',claude:'amber'})[c.id]+'">'+icon(({cn:'box',intl:'globe',opencode:'terminal',dsh:'code',agy:'send',codex:'terminal',claude:'send'})[c.id])+'</span><span>'+esc(c.label)+'<small>'+(c.error?'暂不可用':!c.exists?'尚未配置':c.text.length.toLocaleString()+' 字符')+'</small></span></button>').join('')||'<div class="empty">本机尚未初始化任何客户端。请先启动要使用的客户端。</div>';
  if(!doc){
    $('agentName').textContent='全局提示词';
    $('legacy').hidden=true;
    $('promptPath').textContent='';
    $('promptHint').textContent='';
    $('draft').value='';$('draft').disabled=true;$('draft').hidden=true;
    $('mdModes').hidden=true;$('mdPreview').hidden=true;
    $('recipients').innerHTML='';
    $('count').textContent='';$('dirty').textContent='';$('saveHint').textContent='';
    $('savePrompt').disabled=true;
    return;
  }
  $('agentName').textContent=doc.label;
  $('legacy').hidden=id!=='opencode'||!!doc.error;
  $('promptPath').textContent=doc.path;
  $('promptHint').textContent=doc.error||({
    cn:'只更新个性化设置中的自定义指令。请先退出 WorkBuddy，避免客户端覆盖修改。',
    intl:'只更新国际版的自定义指令，保留语言、风格和工作区等设置。',
    opencode:'使用 OpenCode 2 的全局文件。可从 ~/.opencode/AGENTS.md 载入旧版内容作为草稿。',
    agy:'Antigravity 应用和 CLI 共用此文件，其他读取 GEMINI.md 的工具也可能受影响。',
    dsh:'管理 DeepSeek Harness 的全局 AGENTS.md。项目内指令保持原样。',
    codex:'管理 Codex 的用户级 AGENTS.md。项目内 AGENTS.md 和 AGENTS.override.md 保持原样。',
    claude:'管理 Claude Code 的用户级 CLAUDE.md。项目内 CLAUDE.md 保持原样。'
  })[id];
  $('draft').value=doc.text;
  $('draft').disabled=!!doc.error||preview;
  $('mdModes').hidden=false;
  setPromptMode(promptMode);
  $('recipients').innerHTML=ready.map(c=>'<label><input type="checkbox" value="'+c.id+'" '+(id===c.id&&!c.error?'checked ':'')+(c.error||preview?'disabled':'')+'>'+esc(c.label)+'</label>').join('');
  validateDraft();
}
// 对勾选的最小输入上限做前置校验，绝不截断内容。
function validateDraft(){
  if(!currentClient())return;
  const text=$('draft').value,targets=recipients();
  const over=targets.some(c=>c.limit&&text.length>c.limit);
  const limited=targets.find(c=>c.limit);
  $('count').textContent=text.length.toLocaleString()+(limited?' / '+limited.limit.toLocaleString():'')+' 字符';
  $('count').classList.toggle('danger',over);
  $('dirty').textContent=changed()?'有未保存的修改':currentClient().exists?'已读取本机配置':'尚未写入';
  const count=targets.filter(c=>normal(c.text)!==text).length;
  $('saveHint').textContent=preview?'当前为只读预览':over?'超过 WorkBuddy 上限，请精简或取消勾选。':!targets.length?'请选择写入目标。':!text.trim()?'请输入提示词。':'将更新 '+count+' 个客户端';
  $('savePrompt').disabled=preview||over||!text.trim()||!count||!!currentClient().error;
}
$('prompts').onclick=$('readAgain').onclick=()=>{if(!busy&&leaveEditor())run(loadPrompts);};
$('clients').onclick=e=>{
  const id=e.target.closest('button')?.dataset.key;
  if(!busy&&id&&id!==currentId&&leaveEditor())chooseClient(id);
};
$('legacy').onclick=()=>{if(!busy&&leaveEditor())run(async()=>{
  const draft=await api('legacy');
  $('draft').value=draft.text;validateDraft();renderPreview();toast('已载入旧版草稿，尚未保存。');
});};
$('modePreview').onclick=()=>{if(!busy)setPromptMode('preview');};
$('modeEdit').onclick=()=>{if(!busy)setPromptMode('edit',true);};
$('draft').oninput=$('recipients').onchange=validateDraft;
window.addEventListener('beforeunload',e=>{if(changed()){e.preventDefault();e.returnValue=true;}});
// 仅发送明确选择且内容有变化的客户端，携带各自原始版本用于冲突检测。
$('savePrompt').onclick=()=>{
  if(busy)return;
  const text=$('draft').value;
  const edits=recipients().filter(c=>normal(c.text)!==text);
  const targets=Object.fromEntries(edits.map(c=>[c.id,c.revision]));
  const summary=edits.map(c=>'<div class="pair"><strong>'+esc(c.label)+'</strong><span>'+(c.exists?c.text.length+' 字符':'新建')+' → '+text.length+' 字符</span></div>'+
    (c.text?'<details><summary>查看原提示词</summary><pre>'+esc(c.text)+'</pre></details>':'')).join('');
  ask('保存全局提示词？',summary+'<details><summary>查看新提示词</summary><pre>'+esc(text)+'</pre></details><div class="note">将完整替换上列客户端的用户级指令。原提示词会备份在本机，可从操作历史回滚。请先退出相关客户端。</div>','确认保存',()=>{
    run(async()=>{
      $('draft').readOnly=true;
      try{
        const result=await api('save-prompts',{targets,text});
        const keep=changed()&&!targets[currentId];
        await loadPrompts();
        if(keep){$('draft').value=text;validateDraft();renderPreview();}
        toast(result.message);
      }finally{$('draft').readOnly=false;}
    },'正在保存并核验提示词…');
  });
};
