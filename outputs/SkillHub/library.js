'use strict';
// 勾选仅用于当前目标，切换库、客户端或刷新后清空。
const checked=new Set();
// 拟用目录与国内版共用国内版的忽略清单。启用后只在各客户端管理。
let ignoredNames=[];
const canIgnore=()=>target!=='library'||pendingLibrary();
const ignoreClient=()=>labels[pendingLibrary()?'cn':target];
// 公共库始终可见，确认接管后才开放整包管理和跨客户端删除。
function renderStorage(data){
  $('openMatrix').hidden=!independent;
  const library=sourceView();
  $('catalog').querySelector('h1').textContent=target==='library'?'公共技能库':'技能库';
  $('catalog').classList.toggle('pending',pendingLibrary());
  ignoredNames=data.ignored;
  $('ignoredList').hidden=!canIgnore();
  $('ignoredList').textContent=(pendingLibrary()?'国内版已忽略':'已忽略')+' ('+ignoredNames.length+')';
  $('ignoredList').disabled=!ignoredNames.length;
  $('destpath').hidden=target==='library';
  $('catalog').classList.toggle('master',library);
  $('location').textContent=data.library;
  document.querySelector('.columns table').classList.toggle('noToggle',!toggleView());
  $('enabledCol').textContent='当前启用';
  $('enabledCol').title=toggleView()?labels[target]+' 中是否启用':'';
  $('rootLabel').textContent=independent?(masterClient?'主库（'+labels[masterClient]+'）':'公共目录'):'拟用公共目录';
  $('storageHint').textContent=independent?(masterClient?labels[masterClient]+' 的技能目录就是主库，在其中更新技能会同步给已共享的客户端。':'更换目录会核验完整技能包，并切换已有联接。'):'当前由国内版提供技能。启用后，国内版也从公共库接收更新。';
  $('summary').textContent=domesticSource()?'国内版正在提供主库文件。选择技能后可同步给其他客户端。':library?'统一维护整包，已共享的客户端同时更新。':'对比'+(independent?'公共库':'国内版主库')+'与当前客户端，独立副本可单独管理。';
  $('masterCol').textContent=library?'共享范围':independent?'公共库':'国内版主库';
  $('clientCol').textContent=library?'文件更新日':labels[target];
  if(data.agentsRoot)$('storageHint').textContent='Codex、OpenCode、DeepSeek Harness 和 Antigravity 直接读取公共目录。WorkBuddy 两个版本按需联接，专属技能保留在各端。';
  $('migrate').hidden=independent&&data.agentsRoot;
  $('migrate').textContent=independent?'切换到 ~/.agents/skills':data.noSource?'创建公共库':'启用公共库';
  $('pickRoot').disabled=$('migrate').disabled=preview;
  const candidates=readyPlatforms().filter(c=>c.id!==masterClient);
  $('pickMaster').hidden=!candidates.length;
  $('pickMaster').textContent=independent?'切换主库客户端':'设为客户端主库';
  $('pickMaster').disabled=preview;
  if(pendingLibrary()){
    $('summary').textContent='当前为启用前预览。启用后可在这里导入、整包更新、分发和删除公共技能。';
    $('storageHint').textContent='国内版仍是主库。启用时会逐包核验，内容不一致时停止，保留原文件。';
    $('masterCol').textContent='国内版来源';
    $('clientCol').textContent='拟用公共目录';
    if(data.noSource){
      $('summary').textContent='首次使用可从空库开始，随后导入技能或收录已安装客户端的独有技能。';
      $('storageHint').textContent='未找到 WorkBuddy 国内版技能目录。请选择空目录，创建公共库不会修改任何客户端。';
      $('ignoredList').hidden=true;
    }
  }
}
function skillRow(r){
  const master=sourceView(),enabled=!['仅拟用目录','原生共享','外部托管','本端同名'].includes(r.status);
  const check='<input type="checkbox" aria-label="选择 '+esc(r.name)+'" value="'+esc(r.name)+'" '+(checked.has(r.name)?'checked ':'')+(enabled&&!preview?'':'disabled')+'>';
  const peers=readyPlatforms().filter(c=>c.id!==masterClient).length;
  const first=master&&!pendingLibrary()?r.consumers.length+' / '+peers+(domesticSource()?' 个其他客户端':' 个客户端'):esc(r.cn||'—');
  const second=master&&!pendingLibrary()?esc(r.date):esc(r.intl||'—');
  const quick=canSend(r)&&!master?'<button class="inlineSync" data-send="'+esc(r.name)+'" '+(preview?'disabled':'')+'>同步</button>':icon('right',15);
  const toggle=toggleView()?'<td class="toggleCell">'+toggleButton(r)+'</td>':'<td class="toggleCell"></td>';
  return '<tr data-key="'+esc(r.name)+'" class="'+(selected===r.name?'current':'')+'"><td><div class="rowtitle">'+check+'<button class="skill" title="'+esc(r.name)+'">'+glyph(r.name)+'<span>'+esc(r.name)+'</span></button></div></td><td>'+first+'</td><td>'+second+'</td><td>'+pill(r.status)+'</td>'+toggle+'<td>'+quick+'</td></tr>';
}
function skillSources(r,idx){
  if(pendingLibrary()){
    const tip=['','启用时会把国内版整包复制到公共目录。','两边有同名目录，启用时将比较全部文件。内容一致才会复用。','此技能仅在拟用目录中。请先核对来源或另选空目录，启用时不会覆盖它。'];
    return route('WorkBuddy 国内版',r.cn,'folder')+route('拟用公共目录',r.intl,'folder')+'<div class="note">'+tip[idx]+'</div>';
  }
  const master=sourceView();
  const locations=master?readyPlatforms().filter(c=>c.id!==target&&c.id!==masterClient).map(c=>route(c.label,r.native?.includes(c.id)?'原生共享':r.consumers.includes(c.id)?'已共享':'未连接','link')).join(''):
    route(independent?'公共库':'WorkBuddy 国内版',r.cn,'folder')+route(labels[target],r.intl,'globe');
  const tip=r.status==='原生共享'?'客户端直接读取公共目录，无需创建联接。':r.status==='外部托管'?'该入口由外部程序维护，对齐时保留。':r.status==='本端同名'?'本端存在同名入口，自动对齐会保留它。':r.status==='已暂存'?'独立包已暂存，打开开关可恢复。全部对齐会跳过此项。':master?'整包更新会应用到所有已共享的客户端。独立副本保持原样。':r.status==='本端独有'?'主库未收录此项。可选择其他客户端同步，全部对齐会保留此项。':hints[idx].replace('国内版主库',independent?'公共库':'国内版主库');
  const locked=target===masterClient;
  const remove=!['已暂存','外部托管','原生共享','本端同名'].includes(r.status)&&!domesticSource()&&!locked&&(master||r.intl)?'<button class="remove" id="remove" '+(preview?'disabled':'')+'>'+(master?'从公共库删除':'从此客户端移除')+'</button>':'';
  const publish=!locked&&!canSend(r)&&actionable(r)?'<button class="primary" id="share">'+icon(symbols[idx])+(idx===3?'归档此项':'分发此项')+'</button>':'';
  const send=canSend(r)?'<button class="primary" id="sendSkill" '+(preview?'disabled':'')+'>'+icon('send')+(independent&&!master?'加入公共库 / 同步':'同步到其他客户端')+'</button>':'';
  const update='<button id="update">'+icon('box')+'整包更新</button>';
  const note='<div class="note">'+tip+'</div>';
  if(master)return send+'<div class="actions">'+update+remove+'</div><hr><h4>共享范围</h4>'+locations+note;
  return send+locations+note+'<div class="actions">'+update+publish+'</div>'+remove;
}
function selectionState(){
  const items=[...$('rows').querySelectorAll('input:enabled')],count=items.filter(i=>i.checked).length;
  $('checkPage').disabled=!items.length;
  $('checkPage').checked=!!count&&count===items.length;
  $('checkPage').indeterminate=count>0&&count<items.length;
  $('ignoreBatch').hidden=!checked.size||!canIgnore();
  $('ignoreBatch').textContent='忽略已选 ('+checked.size+')';
  // 待分发的条目没有本端目录，只能忽略，避免将其误提交为删除。
  $('bulk').hidden=!checked.size||pendingLibrary()||target===masterClient||domesticSource()||
    (target!=='library'&&rows.some(r=>checked.has(r.name)&&!r.intl));
  $('bulk').textContent=(target==='library'?'从公共库删除':'从本端移除')+' ('+checked.size+')';
}
$('rows').onchange=e=>{
  const i=e.target;if(i.type!=='checkbox')return;
  if(i.checked)checked.add(i.value);else checked.delete(i.value);
  selectionState();
};
// 用户确认后仅保存名单，刷新时重新计算统计、筛选和可对齐范围。
function ignoreSkills(names){
  if(busy||preview||!names.length)return;
  const hint=pendingLibrary()||domesticSource()?
    '首次启用公共库将跳过这些技能。国内版原目录和联接保持不变，公共目录已有的同名包会保留，可在公共库单独管理。':
    '这些技能将退出本端比对和全部对齐，其他客户端的忽略设置保持不变。';
  ask('在 '+ignoreClient()+' 忽略 '+names.length+' 项？',
    '<p>'+hint+'</p>'+fileList('忽略技能',names).replace('<details>','<details open>')+
    '<div class="note">不会删除文件或断开共享。已共享的技能仍会随源文件更新。随时可在「已忽略」中恢复比对。</div>',
    '确认忽略',()=>commit('ignore',{ignore:true,names}));
}
$('ignoreOne').onclick=()=>ignoreSkills([selected]);
$('ignoreBatch').onclick=()=>ignoreSkills([...checked]);
// 恢复只让技能重新参与比对，不自动执行分发或替换。
$('ignoredList').onclick=()=>{
  if(busy||!ignoredNames.length)return;
  const list=ignoredNames.map(n=>'<label class="receiver"><input type="checkbox" value="'+esc(n)+'"><span>'+esc(n)+'</span></label>').join('');
  const chosen=()=>Array.from($('restoreList').querySelectorAll('input:checked'),i=>i.value);
  ask(ignoreClient()+' · 已忽略 ('+ignoredNames.length+')',
    '<p>勾选需要恢复比对的技能。恢复不会自动分发或替换文件。</p><div id="restoreList">'+list+'</div>',
    '恢复比对',()=>commit('ignore',{ignore:false,names:chosen()}));
  $('accept').disabled=true;
  $('restoreList').onchange=()=>{$('accept').disabled=preview||!chosen().length;};
};
$('checkPage').onchange=e=>{
  for(const i of $('rows').querySelectorAll('input:enabled')){
    i.checked=e.target.checked;
    if(i.checked)checked.add(i.value);else checked.delete(i.value);
  }
  selectionState();
};
function undoHint(kind){
  const hints={matrix:'将整批撤回新增联接，并恢复被替换的独立副本。客户端启用配置不变。',pause:'恢复独立包之前的存放位置。',transfer:'将恢复同步前的客户端目录和公共库状态，未选客户端保持原样。',migrate:'恢复原主库设置和客户端联接，迁入 ~/.agents/skills 时会撤回本批新增包，其他迁移保留复制文件。',adopt:'恢复原主库位置和客户端联接，新主库中的同名包将恢复原状，切换时补入的包会撤回。',remove:'恢复原目录和对应联接。如果位置已经被占用，回滚会停止。',prompt:'恢复原提示词。此次新建的提示词文件也将撤销。',enable:'恢复该技能原有的启用配置，并撤回本批次新增的联接。'};
  return '<p>'+(hints[kind]||'将恢复原目录和原联接，撤回的版本保留在历史目录。')+'</p>';
}
// 先由服务端生成受影响清单，再用一次性凭据提交相同范围。
function planChange(op,names,pick=false,client=null,toggle=false){
  run(async()=>{
    const plan=await api('plan',{op,names,pick,client,target,revision});
    if(plan.cancelled)return;
    const migrate=op==='migrate',adopt=op==='adopt',global=target==='library';
    const impact=Object.entries(plan.counts).filter(([,n])=>n>0).map(([k,n])=>'<div class="pair"><strong>'+esc(k)+'</strong><span>'+n+' 项</span></div>').join('');
    let title,body,label;
    if(adopt){
      const a=plan.adopt;
      title='设为 '+a.label+' 主库？';
      label='确认切换';
      body='<p>当前主库　'+esc(plan.fromPath)+'</p><p>新主库　'+esc(plan.destination)+'</p>'+
        '<p>主库技能 '+plan.names.length+' 项：保留 '+a.keep.length+'，替换 '+a.replace.length+'，补入 '+a.add.length+'；新主库独有 '+a.extra.length+' 项。</p>'+
        fileList('内容不同或为联接，将按当前主库整包覆盖（新主库原条目备份到历史）',a.replace)+
        fileList('当前主库有、新主库缺失，将复制到新主库',a.add)+
        fileList('新主库独有，进入主库但默认未分发',a.extra)+
        impact+
        '<div class="note">切换后 '+esc(a.label)+' 的技能目录就是主库，在其中更新技能会同步给已共享的客户端。原主库目录保留，操作可在操作历史回滚。</div>';
    }else if(migrate){
      title=independent?'更换公共目录':'启用公共库';
      label='核验并切换';
      if(plan.agents){
        body='<p>目标　'+esc(plan.destination)+'</p><p>迁移 '+plan.names.length+' 项。原生客户端将直接读取公共目录，旧的重复入口会归档。WorkBuddy 等客户端的已有共享联接会改指新目录。</p>'+impact+
          fileList('保留在原位的独有、外部或忽略项',plan.skipped)+fileList('优先使用公共目录现有外部版本，原包归档',plan.reuse)+
          '<div class="note">所有支持公共目录的客户端均可发现这些技能。请先退出相关客户端，迁移可按批次回滚。</div>';
      }else if(!independent&&!plan.names.length&&!plan.skipped.length){
        title='创建空白公共库';
        label='确认创建';
        body='<p>公共目录　'+esc(plan.destination)+'</p><div class="note">创建后可导入技能或从其他客户端收录。此操作不会创建或修改客户端目录。</div>';
      }else body='<p>来源　'+esc(plan.fromPath)+'</p><p>目标　'+esc(plan.destination)+'</p><p>共 '+plan.names.length+' 个技能，包含 '+plan.external+' 个外部链接。逐包复制实际内容，不改外部源文件。</p>'+impact+
        (plan.skipped.length?fileList('国内版已忽略，跳过迁移',plan.skipped).replace('<details>','<details open>')+'<p>跳过项的原联接保持不变，公共目录已有的同名包将保留。</p>':'')+
        '<div class="note">请退出相关客户端。已有文件只在内容一致时复用，冲突会中止。切换后原目录或备份会保留。</div>';
    }else{
      title=global?'从公共库删除 '+names.length+' 项？':toggle?'在 '+labels[target]+' 停用 '+names[0]+'？':'从 '+labels[target]+' 移除 '+names.length+' 项？';
      label=global?'确认删除':toggle?'确认停用':'确认移除';
      const effect=global?'将归档公共库整包，并移除列出的共享联接。独立副本和外部来源保留。':
        toggle?'停用只归档本客户端中的目录或联接，公共目录和其他客户端保持原样；之后可再次点击开关启用，或使用全部对齐恢复。':
        '仅归档本客户端的目录或链接，公共目录和其他客户端保持原样。再次全部对齐可能重新分发。'+
        (target==='opencode'?'OpenCode 仍可能从 ~/.agents/skills 等兼容目录发现同名技能。':'');
      body='<p>'+esc(plan.destination)+'</p>'+(global?'<div class="pair"><strong>公共技能库</strong><span>'+plan.names.length+' 项</span></div>':'')+impact+
        '<div class="note">'+effect+' 可在操作历史回滚。</div>';
    }
    body+=fileList('涉及技能',plan.names).replace('<details>','<details open>');
    ask(title,body,label,()=>run(async()=>{
      const response=await api('execute',{target,ticket:plan.ticket});
      if(migrate||adopt){page=1;filter=0;$('q').value='';$('group').value='';}
      await refresh(migrate||adopt?'library':target);
      toast(response.message);
    },migrate?'正在逐包核验并切换共享联接，可能需要几分钟，请勿关闭服务…':adopt?'正在写入新主库并切换共享联接，请勿关闭服务…':'正在归档并核验…'));
    $('accept').classList.toggle('destructive',!migrate&&!adopt);
  },pick?'请选择公共技能文件夹…':'正在检查影响范围…');
}
// 选择持有独立技能包的客户端作为新主库，预览前不写入任何文件。
function chooseMaster(){
  if(busy||preview)return;
  const candidates=readyPlatforms().filter(c=>c.id!==masterClient);
  if(!candidates.length)return;
  const list=candidates.map(c=>'<label class="receiver"><input type="radio" name="masterPick" value="'+esc(c.id)+'"><span>'+esc(c.label)+'</span><small>'+esc(c.path||'')+'</small></label>').join('');
  let chosen='';
  ask(independent?'切换主库客户端':'设为客户端主库',
    '<p>选择持有独立技能包的客户端作为新主库。它的技能目录将直接成为公共库，其他客户端通过联接共享同一份内容。</p>'+
    '<div id="masterList">'+list+'</div>'+
    '<div class="note">当前主库内容会写入或覆盖到新主库，其他已共享客户端改为联接新主库。操作会先备份原条目，可在操作历史回滚。技能目录含外部联接的客户端需先处理这些联接。</div>',
    '预览切换',()=>{if(chosen)planChange('adopt',null,false,chosen);});
  $('accept').disabled=true;
  $('masterList').onchange=()=>{chosen=$('masterList').querySelector('input:checked')?.value||'';$('accept').disabled=!chosen;};
}
$('pickMaster').onclick=chooseMaster;
$('confirm').addEventListener('close',()=>$('accept').classList.remove('destructive'));
const removeSkills=names=>planChange('remove',names);
$('bulk').onclick=()=>removeSkills([...checked]);
$('migrate').onclick=()=>planChange('migrate');
$('pickRoot').onclick=()=>planChange('migrate',null,true);
