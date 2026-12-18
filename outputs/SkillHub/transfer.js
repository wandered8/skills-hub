'use strict';
// 每次打开同步窗口都重新读取其他客户端的同名条目，默认不勾选目标。
function chooseRecipients(name){
  if(preview||busy)return;
  run(async()=>{
    const {options}=await api('targets',{target,name,revision});
    const canCollect=independent&&!sourceView();
    const collectChoice=canCollect?'<label class="receiver"><input id="collect" type="checkbox" checked><strong>加入公共库</strong><small>可不选其他客户端</small></label>':'';
    const collecting=()=>canCollect&&$('collect').checked;
    const note=()=>sourceView()?'所选客户端会联接到当前主库，后续更新会一起生效。':
      collecting()?'来源端会改用公共库的联接。只收录时，请将下方客户端全部留空。':
      (independent?'未选择收录。':'请先在技能库顶部启用公共库，才能收录。')+'本次只复制给勾选的客户端，独立副本不会自动更新。';
    const choices=options.map(o=>'<label class="receiver '+(o.enabled?'':'fixed')+'"><input type="checkbox" value="'+esc(o.id)+'" '+(o.enabled?'':'disabled')+'>'+
      '<span>'+esc(o.label)+'</span><small class="'+(o.state==='替换同名项'?'conflict':'')+'">'+esc(o.state)+'</small></label>').join('');
    const header='<p>来源　'+esc(labels[target])+'</p><h4>'+esc(name)+'</h4>';
    const pick=()=>Array.from($('receiverList').querySelectorAll('input:checked'),el=>el.value);
    ask(canCollect?'收录与同步':'同步到其他客户端',header+collectChoice+'<div class="note" id="syncNote"></div><h4>选择接收客户端</h4><div id="receiverList">'+choices+'</div>',
      '预览同步',()=>previewRecipients(name,pick(),header,collecting()));
    const validate=()=>{
      const n=pick().length;
      $('syncNote').textContent=note();
      $('accept').disabled=!n&&!collecting();
      $('accept').textContent=n?'预览同步 ('+n+')':collecting()?'仅加入公共库':'预览同步';
    };
    $('receiverList').onchange=validate;
    if(canCollect)$('collect').onchange=validate;
    validate();
  },'正在检查其他客户端…');
}

// 确认前锁定选中范围与文件指纹；已有同名包总是单独标明。
function previewRecipients(name,targets,header,collect){
  run(async()=>{
    const plan=await api('plan',{op:'transfer',name,targets,target,revision,collect});
    const note=collect?'技能将写入公共库，来源端和选中的客户端将共享此包。来源端原包会备份。':
      plan.mode==='copy'?'仅复制整包，不创建共享联接，不会自动更新。':'通过目录联接共享，后续更新会一起生效。';
    const replacements=plan.recipients.some(o=>o.state==='替换同名项');
    const body=plan.recipients.map(o=>'<div class="pair"><strong>'+esc(o.label)+'</strong><span class="'+
      (o.state==='替换同名项'?'conflict':'')+'">'+esc(o.state)+'</span></div>').join('');
    const message=replacements?'同名包会先备份再整包替换，不合并原文件。':'';
    ask(targets.length?'确认同步 '+targets.length+' 个客户端？':'确认加入公共库？',header+body+'<div class="note">'+note+
        '<br>'+message+'未选客户端保持不变，可在操作历史中回滚。</div>',replacements?'确认替换并同步':targets.length?'确认同步':'确认收录',()=>{
          if(plan.mode==='promote')filter=0;
          commit('execute',{ticket:plan.ticket});
        });
  },'正在核对源包和目标文件…');
}
