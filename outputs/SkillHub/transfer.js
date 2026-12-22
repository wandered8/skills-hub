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

// 矩阵只保留本次打开时的快照和勾选；服务端预览与提交时分别核验。
let matrixData=null;
const matrixNames=new Set(), matrixTargets=new Set();
const distributable=cell=>['未安装','独立副本'].includes(cell.state);
function matrixRows(){
  const q=$('matrixSearch').value.trim().toLowerCase(),state=$('matrixFilter').value;
  return matrixData.names.filter(n=>n.toLowerCase().includes(q)&&(!state||
    matrixData.clients.some(c=>[c.cells[n].state,c.cells[n].mode].includes(state))));
}
// 隐藏的选择单独提示，整批范围以实际勾选为准。
function countMatrix(){
  const visible=matrixRows(),count=visible.filter(n=>matrixNames.has(n)).length;
  $('matrixAll').checked=!!count&&count===visible.length;
  $('matrixAll').indeterminate=!!count&&count<visible.length;
  $('matrixAll').disabled=!visible.length||preview;
  const hidden=matrixNames.size-count;
  $('matrixCount').textContent='已选 '+matrixNames.size+' 个技能'+(hidden?'（含筛选外 '+hidden+' 个）':'')+' · '+matrixTargets.size+' 个接收端';
  $('matrixApply').disabled=preview||!matrixNames.size||!matrixTargets.size;
}
function renderMatrix(){
  const {clients}=matrixData;
  const box=(key,v,on)=>'<input type="checkbox" data-'+key+'="'+esc(v)+'" '+(on?'checked ':'')+(preview?'disabled':'')+'>';
  $('matrixHead').innerHTML='<tr><th scope="col"><label><input type="checkbox" id="matrixAll">公共技能</label></th>'+
    clients.map(c=>'<th scope="col"><label>'+(c.master?'':box('client',c.id,matrixTargets.has(c.id)))+esc(c.label)+'</label></th>').join('')+'</tr>';
  $('matrixBody').innerHTML=matrixRows().map(name=>'<tr><th scope="row"><label>'+box('skill',name,matrixNames.has(name))+esc(name)+'</label></th>'+
    clients.map(c=>{
      const cell=c.cells[name],send=distributable(cell),s=cell.state;
      const tone=({'主库':'violet','已共享':'green','原生共享':'green','本端同名':'amber','独立副本':'amber','未安装':'blue','目录冲突':'red'})[s]||'';
      const action=send?'预览分发':'查看技能';
      const disabled=['已忽略','目录冲突'].includes(s)||(send&&preview);
      return '<td><button class="'+tone+'" data-client="'+c.id+'" data-name="'+esc(name)+'" title="'+(disabled?s:action)+'" aria-label="'+
        esc(c.label+' · '+name+' · '+s+' '+cell.mode+(disabled?'':' · '+action))+'" '+(disabled?'disabled':'')+'>'+s+
        (cell.mode?'<small>'+cell.mode+'</small>':'')+'</button></td>';
    }).join('')+'</tr>').join('')||'<tr><td colspan="'+(clients.length+1)+'">没有匹配的公共技能</td></tr>';
  countMatrix();
}
$('matrixGrid').onchange=e=>{
  const el=e.target;
  if(el.id==='matrixAll'){
    for(const n of matrixRows())el.checked?matrixNames.add(n):matrixNames.delete(n);
    renderMatrix();$('matrixAll').focus();return;
  }
  const set=el.dataset.skill?matrixNames:matrixTargets,key=el.dataset.skill||el.dataset.client;
  el.checked?set.add(key):set.delete(key);
  countMatrix();
};
$('matrixSearch').oninput=$('matrixFilter').onchange=renderMatrix;
$('matrixReset').onclick=()=>{matrixNames.clear();matrixTargets.clear();renderMatrix();};
$('matrixClose').onclick=()=>$('matrix').close();
$('openMatrix').onclick=()=>run(async()=>{
  matrixData=await api('matrix',{target:'library'});
  $('matrixSearch').value=$('matrixFilter').value='';
  $('matrixError').hidden=true;
  $('matrixReset').click();
  $('matrix').showModal();$('matrixSearch').focus();
},'正在核对各客户端…');
// 预览失败时保留勾选并在对话框内显示原因。
function matrixTask(task,message){
  run(async()=>{
    $('matrixError').hidden=true;
    $('matrixCount').textContent=message;
    try{await task();}
    catch(e){
      if(!$('matrix').open)throw e;
      $('matrixError').textContent=e.message;
      $('matrixError').hidden=false;
    }finally{countMatrix();}
  });
}
// 矩阵只管理联接，不改变客户端原先的启用策略。
function previewMatrix(names,targets){
  if(preview)return;
  matrixTask(async()=>{
    const plan=await api('plan',{target:'library',op:'matrix',names,targets,revision:matrixData.revision});
    if(!$('matrix').open)return;
    const format=r=>labels[r.key]+'  /  '+r.name+(r.mode?'（'+r.mode+'）':'');
    const replace=plan.changes.filter(r=>r.replace);
    const body=fileList('新增联接',plan.changes.filter(r=>!r.replace).map(format))+
      fileList('备份并整包替换',replace.map(format))+
      fileList('跳过',plan.skips.map(([key,name,state])=>labels[key]+'  /  '+name+'（'+state+'）'))+
      '<div class="note">请先退出相关客户端。本次只建立公共库联接，保留停用和仅手动等配置。可在操作历史中整批回滚。</div>';
    ask('确认分发到 '+plan.changes.length+' 处？',body,replace.length?'确认替换并分发':'确认分发',()=>matrixTask(async()=>{
      const result=await api('execute',{target:'library',ticket:plan.ticket});
      $('matrix').close();await refresh();toast(result.message);
    },'正在分发并核验…'));
  },'正在核对整包内容…');
}
$('matrixApply').onclick=()=>previewMatrix([...matrixNames],[...matrixTargets]);
$('matrixBody').onclick=e=>{
  const button=e.target.closest('button[data-name]');
  if(!button||busy)return;
  const {client,name}=button.dataset;
  const cell=matrixData.clients.find(c=>c.id===client).cells[name];
  if(distributable(cell))return previewMatrix([name],[client]);
  $('matrix').close();
  run(async()=>{
    await refresh(client);
    $('q').value=name;$('group').value='';filter=0;page=1;selected=name;draw();
  });
};
