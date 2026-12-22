'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s??'').replace(/[&<>"']/g, ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const paths = {
  grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  history:'M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v5l3 2',
  power:'M12 3v9 M6 5a9 9 0 1 0 12 0',refresh:'M20 10A8 8 0 1 0 19 17 M20 4v6h-6',
  sync:'M3 7h17l-4-4 M21 17H4l4 4',plus:'M12 5v14 M5 12h14',
  search:'M18 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15.5 15.5L21 21',
  left:'M15 6l-6 6 6 6',right:'M9 6l6 6-6 6',
  copy:'M9 8h12v13H9z M15 5V3H3v13h3',
  box:'M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5',
  send:'M3 10l18-7-7 18-3-8z M11 13L21 3',
  archive:'M3 4h18v5H3z M5 9v11h14V9 M10 13h4',
  check:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M8 12l3 3 5-6',
  code:'M8 6l-6 6 6 6 M16 6l6 6-6 6 M14 3l-4 18',
  data:'M4 6C4 1 20 1 20 6S4 11 4 6V18C4 23 20 23 20 18V6 M4 12C4 17 20 17 20 12',
  book:'M12 6C10 4 6 4 2 5v14c4-1 8-1 10 1 2-2 6-2 10-1V5c-4-1-8-1-10 1v14',
  globe:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M3 12h18 M12 3c-5 5-5 13 0 18 5-5 5-13 0-18',
  terminal:'M3 4h18v16H3z M7 9l3 3-3 3 M13 15h4',
  shield:'M12 2l8 4v6c0 4-4 8-8 10-4-2-8-6-8-10V6z M8 12l3 3 5-6',
  link:'M9 15l6-6 M8 11l-3 3a4 4 0 0 0 5 5l3-3 M16 13l3-3a4 4 0 0 0-5-5l-3 3',
  folder:'M2 6h8l2 2h10v12H2z M2 8V4h7l2 2'
};
function icon(name,size=17) {
  return '<svg aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[name]+'"/></svg>';
}
document.querySelectorAll('[data-i]').forEach(el=>el.innerHTML=icon(el.dataset.i));
// 实际状态来自主库扫描，筛选和翻页仅影响视图。
// 默认打开公共技能库，启用前仅展示拟用目录与国内版的差异。
let target='auto',independent=false,masterClient='',enableMode=null,enableError='';
const labels={library:'公共库',cn:'WorkBuddy 国内版',intl:'WorkBuddy 国际版',dsh:'DeepSeek Harness',opencode:'OpenCode',agy:'Antigravity',codex:'Codex',claude:'Claude Code'};
// 后端按本机初始化状态返回客户端清单，只展示已存在的平台。
let platforms=[];
const readyPlatforms=()=>platforms.filter(c=>c.ready);
function renderTargets(){
  const items=[{id:'library',label:'公共技能库',library:true},...readyPlatforms()];
  $('destinations').innerHTML=items.map(c=>'<button data-target="'+c.id+'">'+(c.library?icon('folder'):'')+esc(c.label)+'</button>').join('');
}
// 未切换时国内版是实际主库，拟用目录不能分发或删除。
const pendingLibrary=()=>target==='library'&&!independent;
const domesticSource=()=>target==='cn'&&!independent;
const sourceView=()=>target==='library'||target===masterClient||domesticSource();
// 只有查看具体客户端时才有“当前 agent 是否启用”的开关；公共库与启用前预览不显示。
const toggleView=()=>target!=='library'&&!!labels[target];
// 当前客户端开关：开启=客户端配置未停用该技能且目录中存在技能包；关闭=配置停用或尚未分发。
function toggleButton(r,withText=false){
  if(!toggleView())return '';
  if(r.status==='原生共享'&&target!=='codex'||['外部托管','本端同名'].includes(r.status))return '<small>'+esc(r.status)+'</small>';
  const on=!!r.enabled,configMode=enableMode==='config';
  const locked=target===masterClient&&!configMode;
  const tip=r.status==='已暂存'?'恢复原始独立包':!configMode&&['本端独有','待替换'].includes(r.status)&&!locked?'暂存独立包，可用开关恢复':r.manual&&r.present?'仅手动调用，点击恢复自动调用':enableError?enableError:locked?'此客户端是主库且没有独立启用配置，需先切换主库才能停用':!r.present&&!on?(configMode?'未启用且尚未分发，点击分发并启用':'未启用，点击启用（联接主库）'):configMode?(on?'已启用，点击停用（写入客户端配置，不删除技能文件）':'已停用，点击启用（写入客户端配置）'):(on?'已启用，点击停用（仅从此客户端归档，可回滚）':'未启用，点击启用（联接主库）');
  return '<button type="button" class="toggle'+(locked?' locked':'')+'" role="switch" data-toggle="'+esc(r.name)+'" aria-checked="'+on+'" aria-label="'+esc((on?'停用 ':'启用 ')+r.name+' 在 '+labels[target]+' 中')+'" title="'+esc(tip)+'" '+(locked||preview||!!enableError?'disabled':'')+'><span class="track"></span>'+(withText?'<span class="toggleText">'+(r.manual&&r.present?'仅手动调用':on?'已启用':'未启用')+'</span>':'')+'</button>';
}
// 配置型客户端直接写启用配置；目录型客户端沿用分发联接或本端归档；未分发项先走分发流程。
function toggleSkill(name){
  if(busy||preview||!toggleView()||enableError)return;
  const r=rows.find(x=>x.name===name);
  if(!r)return;
  const configMode=enableMode==='config';
  if(target===masterClient&&!configMode)return;
  if(configMode){toggleConfig(name,!r.enabled,!r.present);return;}
  if(['已暂存','本端独有','待替换'].includes(r.status)){
    const resume=r.status==='已暂存';
    run(async()=>{
      const plan=await api('plan',{op:'pause',name,enabled:resume,target,revision});
      const message=resume?'将原包恢复到客户端目录，不覆盖同名文件。':'原包将移到 Skill Hub 暂存区，仍会显示在列表中。再次打开开关即可恢复，全部对齐会跳过此项。';
      ask((resume?'恢复':'暂存')+' '+name+'？','<p>'+message+'</p>',resume?'恢复启用':'确认暂存',()=>commit('execute',{ticket:plan.ticket}));
    });
    return;
  }
  if(r.enabled)planChange('remove',[name],false,null,true);
  else share(name,true);
}
// 确认后写入 Codex config.toml 或 WorkBuddy settings.json，由服务端生成一次性凭据。
function toggleConfig(name,enabled,missing){
  run(async()=>{
    const plan=await api('plan',{op:missing?'activate':'toggle',name,enabled,target,revision});
    const label=labels[target];
    const title=(enabled?'在 '+label+' 启用 ':'在 '+label+' 停用 ')+esc(name)+'？';
    const body='<p>配置文件　<code>'+esc(plan.configPath)+'</code></p><div class="note">'+(missing?'将分发主库联接并启用该技能。':enabled?'将恢复该技能的启用状态。':target==='codex'?'将停用该技能，不删除技能文件。':'将关闭自动调用，仍可手动调用。')+'请先退出 '+esc(label)+'，避免客户端覆盖修改。操作可在操作历史回滚。</div>';
    ask(title,body,enabled?'确认启用':'确认停用',()=>run(async()=>{
      const response=await api('execute',{target,ticket:plan.ticket});
      await refresh(target);
      toast(response.message);
    },'正在写入启用配置并核验…'));
  },'正在检查启用状态…');
}
const canSend=r=>sourceView()||['本端独有','仅国际版'].includes(r.status);
const actionable=r=>['待分发','待替换','仅国际版'].includes(r.status);
let states=[];
const colors=['violet','blue','amber','rose','green'], symbols=['box','send','sync','archive','check'];
const hints=['','目标专用目录尚未接入。分发后将直接读取主库文件。','目标端已有同名项。分发时先备份已有目录或链接，再接入主库。','主库没有这个技能。对齐时会将国际版旧目录移入历史记录，可按批次回滚。','已连接国内版主库。整包更新后，所有已接入的客户端都会使用新版。'];
let rows=[],historyRows=[],revision='',selected='',filter=0,page=1,busy=false,preview=false,noticeTimer;
let limit=10;
const token=document.querySelector('meta[name=session]').content;
// 当前页面版本，用于确认正在运行的服务与磁盘程序一致。
const VERSION=document.querySelector('meta[name=version]').content;
function group(name) {
  return name.startsWith('ecode-')?'e-code':name.startsWith('dingtalk-')?'钉钉':name.startsWith('ecology9-')?'Ecology 9 旧版':name.includes('e10')?'E10':name.includes('e9')?'E9':'其他';
}
function glyph(name,large=false){
  const [symbol,color]=name.includes('security')?['shield','green']:name.includes('cli')?['terminal','cyan']:name.includes('dictionary')?['data','blue']:name.includes('knowledge')||name.includes('reference')?['book','amber']:name.includes('review')?['check','blue']:name.includes('dingtalk')?['send','blue']:name.includes('browser')?['globe','green']:name.includes('development')?['code','violet']:['box','cyan'];
  return '<span class="icon '+color+'">'+icon(symbol,large?24:17)+'</span>';
}
function pill(status){return '<span class="pill '+(colors[states.indexOf(status)]||'amber')+'">'+(status==='仅国际版'?'本端独有':sourceView()&&status==='待分发'?'未分发':esc(status))+'</span>';}
function toast(text){clearTimeout(noticeTimer);$('toast').textContent=text;$('toast').hidden=false;noticeTimer=setTimeout(()=>$('toast').hidden=true,4200);}
function warning(message){$('warning').textContent=message;$('warning').hidden=!message;}
function connection(label,online){$('live').textContent=label;$('live').classList.toggle('online',online);}
// 所有数据访问绑定页面会话，服务端再次核对确认前的清单签名。
async function api(action,data={}) {
  const res=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Skill-Hub':token},body:JSON.stringify(data)});
  const body=await res.json();
  if(!res.ok) throw Error(body.error||'操作未完成，请刷新。');
  return body;
}
async function run(task,message){
  if(busy)return;
  busy=true;warning('');
  if(message){$('toast').textContent=message;clearTimeout(noticeTimer);$('toast').hidden=false;}
  try{await task();}
  catch(e){
    if(e instanceof TypeError){connection('服务未连接',false);warning('无法连接到本机服务。请双击 Skill Hub 快捷方式或 Skill Hub.pyw 重新打开。');}
    else warning(e.message);
    window.scrollTo(0,0);
  }finally{busy=false;if($('toast').textContent===message)$('toast').hidden=true;}
}
async function refresh(next=target){
  // 当前目标未初始化（例如客户端目录被移除）时回到公共库，避免请求不存在的目录。
  if(next!=='auto'&&next!=='library'&&!platforms.some(c=>c.id===next&&c.ready))next='auto';
  const data=await api('list',{target:next});
  platforms=data.clients||[];
  renderTargets();
  next=data.target;checked.clear();
  if(next!==target||independent!==data.independent||masterClient!==(data.masterClient||'')){page=1;filter=0;selected='';$('q').value='';$('group').value='';}
  independent=data.independent;
  masterClient=data.masterClient||'';
  enableMode=data.enableMode||null;
  enableError=data.enableError||'';
  target=next;
  preview=data.preview;
  $('restart').disabled=preview;
  $('checkUpdate').disabled=preview;
  states=pendingLibrary()?['全部技能','待复制','同名待核验','仅拟用目录']:
    ['全部技能','待分发','待替换',target==='intl'&&!independent?'仅国际版':'本端独有','已共享'];
  renderStorage(data);
  $('destpath').textContent=data.destination;
  for(const b of $('destinations').children){
    const active=b.dataset.target===target;
    b.classList.toggle('chosen',active);b.setAttribute('aria-pressed',active);
  }

  connection(preview?'只读预览':'本机运行中',true);
  revision=data.revision;historyRows=data.history;
  const order=['e-code','E10','E9','其他','钉钉','Ecology 9 旧版'];
  rows=data.rows.sort((a,b)=>order.indexOf(group(a.name))-order.indexOf(group(b.name))||a.name.localeCompare(b.name));
  const prev=$('group').value;
  $('group').innerHTML='<option value="">全部类型</option>'+order.filter(g=>rows.some(r=>group(r.name)===g)).map(g=>'<option>'+g+'</option>').join('');
  $('group').value=prev;
  if(!selected&&rows.some(r=>r.name==='ecode-development'))selected='ecode-development';
  $('add').disabled=preview;
  $('add').hidden=pendingLibrary();
  $('sync').hidden=sourceView();
  $('sync').disabled=preview||!rows.some(actionable);
  draw();renderHistory();
  if(preview)warning('当前是只读预览。请双击 Skill Hub 快捷方式或 Skill Hub.pyw 打开本机服务。');
  if(historyRows.some(h=>['pending','restoring'].includes(h.status)))warning('上次变更未完成，请进入操作历史回滚。');
}
// 原生使用公共目录的条目与已联接条目同时计入共享筛选。
function matchesState(row,state){
  return row.status===state||(state==='已共享'&&row.status==='原生共享');
}
function draw(){
  $('stats').innerHTML=states.map((s,i)=>'<button data-state="'+i+'" aria-pressed="'+(filter===i)+'" class="'+(filter===i?'selected':'')+'"><span class="icon '+colors[i]+'">'+icon(symbols[i],22)+'</span><span><small>'+(s==='仅国际版'?'本端独有':s==='待分发'&&sourceView()?'未分发':s)+'</small><strong>'+rows.filter(r=>!i||matchesState(r,s)).length+'</strong></span></button>').join('');
  if(sourceView()&&independent)for(const i of [2,3])$('stats').children[i].hidden=true;
  if(domesticSource())for(const i of [1,2])$('stats').children[i].hidden=true;
  const q=$('q').value.trim().toLowerCase(), g=$('group').value;
  const subset=rows.filter(r=>(!filter||matchesState(r,states[filter]))&&(!g||g===group(r.name))&&(r.name+' '+r.description).toLowerCase().includes(q));
  const pages=Math.max(1,Math.ceil(subset.length/limit));
  page=Math.min(pages,Math.max(1,page));
  const current=subset.slice((page-1)*limit,page*limit);
  if(!current.some(r=>r.name===selected))selected=current[0]?.name||'';
  $('rows').innerHTML=current.map(skillRow).join('')||'<tr><td class="empty" colspan="6">没有匹配的技能</td></tr>';
  selectionState();
  $('total').textContent='共 '+subset.length+' 项';
  $('prev').disabled=page===1;$('next').disabled=page===pages;
  $('pages').innerHTML=pageNumbers(page,pages).map(p=>p?'<button type="button" data-page="'+p+'" '+(p===page?'aria-current="page"':'')+' aria-label="第 '+p+' 页">'+p+'</button>':'<span class="ellipsis" aria-hidden="true">…</span>').join('');
  details();
}
function route(title,source,symbol){
  return '<div class="route"><span>'+icon(symbol,15)+'</span><b>'+title+'</b><small>'+esc(source||'未安装')+'</small></div>';
}
function details(){
  const r=rows.find(r=>r.name===selected);
  $('ignoreOne').hidden=!r||!canIgnore()||r.status==='仅拟用目录';
  $('ignoreOne').disabled=preview;
  $('copy').disabled=!r;
  if(!r){$('detail').innerHTML='<div class="empty">选择一项查看详情</div>';return;}
  const idx=states.indexOf(r.status);
  const enabledLine=toggleView()?'<div class="pair"><span>在 '+esc(labels[target])+' 中</span>'+toggleButton(r,true)+'</div>'+(enableMode==='config'&&!enableError?'<div class="note">启用状态来自 '+esc(labels[target])+' 自身配置，停用不会删除技能文件。</div>':enableMode==='folder'?'<div class="note">该客户端没有独立的技能启用配置，按技能目录中是否存在判断。</div>':enableError?'<div class="note">'+esc(enableError)+'</div>':''):'';
  $('detail').innerHTML='<div class="pair">'+glyph(r.name,true)+pill(r.status)+'</div><h3>'+esc(r.name)+'</h3><p class="desc">'+esc(r.description||'暂无说明')+'</p>'+enabledLine+
    '<div class="pair">声明版本<strong>'+esc(r.version||'未声明')+'</strong></div><div class="pair">说明文件更新于<strong>'+esc(r.date)+'</strong></div><hr><h4>'+(pendingLibrary()?'启用前检查':target==='library'?'管理公共技能':domesticSource()?'管理国内版技能':'客户端来源')+'</h4>'+
    skillSources(r,idx);
  if(pendingLibrary())return;
  if($('sendSkill'))$('sendSkill').onclick=()=>chooseRecipients(r.name);
  if($('remove'))$('remove').onclick=()=>removeSkills([r.name]);
  $('update').disabled=preview||['已暂存','外部托管','本端同名'].includes(r.status);$('update').onclick=()=>importSkill(r.name);
  if($('share')){$('share').disabled=preview;$('share').onclick=()=>share(r.name);}
}
function fileList(title,names){
  return names.length?'<details><summary>'+esc(title)+' · '+names.length+'</summary><pre>'+names.map(esc).join('\n')+'</pre></details>':'';
}
function renderHistory(){
  const top=historyRows.find(h=>h.status!=='undone');
  $('records').innerHTML=historyRows.map(h=>'<div class="record"><span class="icon violet">'+icon('history')+'</span><div><b>'+esc(h.title)+'</b><br><small>'+esc(h.date)+'</small>'+fileList(h.kind==='prompt'?'查看客户端':'查看技能',h.names)+'</div><span class="dim">'+({done:'已完成',undone:'已回滚',pending:'待恢复',restoring:'恢复中'})[h.status]+'</span>'+(h===top?'<button id="undo">回滚此批次</button>':'')+'</div>').join('')||'<div class="empty">暂无操作记录。分发和整包更新完成后，可在这里回滚。</div>';
  if($('undo')){$('undo').disabled=preview;$('undo').onclick=()=>ask('回滚此批次？','<p>'+esc(top.title)+' · '+esc(top.date)+'</p>'+fileList('影响范围',top.names)+undoHint(top.kind),'确认回滚',()=>commit('undo',{id:top.id}));}
}
// 写入前必须经独立对话框确认，取消和 Esc 不发起请求。
function ask(title,body,label,fn){
  $('title').textContent=title;$('body').innerHTML=body;$('accept').textContent=label;
  $('cancel').onclick=()=>$('confirm').close();
  $('accept').disabled=false;
  $('accept').onclick=()=>{$('confirm').close();fn();};
  $('confirm').showModal();$('cancel').focus();
}
function commit(action,data){
  run(async()=>{
    const result=await api(action,{revision,target,...data});
    if(action==='undo'){target='auto';historyRows=(await api('history')).history;renderHistory();}
    else await refresh();
    toast(result.message);
  },'正在处理并核验文件，请勿关闭服务…');
}
function share(name,enabling=false){
  if(busy)return;
  const plan=rows.filter(r=>actionable(r)&&(!name||r.name===name));
  const parts=states.slice(1,4).map((s,i)=>fileList(['新增到目标端','替换目标端同名项','归档国际版独有技能'][i],plan.filter(r=>r.status===s).map(r=>r.name))).join('');
  const title=enabling?'在 '+labels[target]+' 启用 '+esc(name)+'？':name?'处理单个技能':'对齐到'+(independent?'公共库':'国内版');
  const lead=enabling?'<p>目标　<b>'+esc(labels[target])+'</b></p><p>'+esc(name)+' 将联接主库内容，启用后该客户端可直接使用；其他已共享的客户端读取同一份文件。</p>':'<p>目标　<b>'+labels[target]+'</b></p><p>'+esc(name||'将处理全部 '+plan.length+' 个差异项，包含筛选之外的技能。')+'</p>';
  ask(title,lead+parts+'<div class="note">请先退出相关客户端并暂停其他工具同步。原目录和链接会备份。共享后修改源文件会影响所有已接入的客户端。</div>',enabling?'确认启用':'确认执行',()=>commit('share',name?{name}:{all:true}));
}
function importSkill(name){
  run(async()=>{
    const pack=await api('choose',{revision,name,target});
    if(pack.cancelled)return;
    const old=rows.find(r=>r.name===pack.name);
    const detail='<p><b>'+esc(pack.name)+'</b> · '+pack.count+' 个文件</p><p>'+esc(pack.source)+'</p>'+
      (old?'<p>版本　'+esc(old.version||'未声明')+' → '+esc(pack.version||'未声明')+'</p>':'')+
      '<p>新增 '+pack.added+'　修改 '+pack.changed+'　移除 '+pack.removed.length+'</p>'+fileList('旧包中将被移走的文件',pack.removed)+
      '<div class="note">整包写入'+(independent?'公共库':'国内版主库')+(sourceView()?'':'，分发到 '+labels[target])+'。已共享该技能的客户端都会更新。旧包将归档，配置不会自动合并。</div>';
    ask(old?'确认整包更新':'确认导入技能',detail,sourceView()?'写入主库':old?'替换并分发':'导入并分发',()=>commit('install',{ticket:pack.ticket}));
  },'请选择本机技能文件夹，随后将逐文件比较内容…');
}
$('destinations').onclick=e=>{
  const button=e.target.closest('button');
  if(button&&!busy)run(()=>refresh(button.dataset.target),'正在比对技能目录…');
};
function switchTab(logs){
  if(busy||!leaveEditor())return;
  $('promptPage').hidden=true;$('prompts').classList.remove('active');

  $('history').hidden=!logs;$('catalog').hidden=logs;
  $('library').classList.toggle('active',!logs);$('logs').classList.toggle('active',logs);
  if(logs)run(async()=>{const data=await api('history');historyRows=data.history;preview=data.preview;renderHistory();});
  else run(refresh);
}
$('library').onclick=()=>switchTab(false);$('logs').onclick=()=>switchTab(true);
$('reload').onclick=()=>switchTab(true);$('refresh').onclick=()=>run(refresh,'正在刷新…');
$('q').oninput=$('group').onchange=()=>{page=1;draw();};
$('stats').onclick=e=>{const el=e.target.closest('button');if(el){filter=Number(el.dataset.state);page=1;draw();$('stats').children[filter].focus({preventScroll:true});}};
function pageNumbers(current,total){
  if(total<=7)return Array.from({length:total},(_,i)=>i+1);
  const items=[1],start=Math.max(2,current-1),end=Math.min(total-1,current+1);
  if(start>2)items.push(0);
  for(let p=start;p<=end;p++)items.push(p);
  if(end<total-1)items.push(0);
  items.push(total);
  return items;
}
$('prev').onclick=()=>{page--;draw();};$('next').onclick=()=>{page++;draw();};
$('pageSize').onchange=e=>{limit=Number(e.target.value)||10;page=1;draw();};
$('pages').onclick=e=>{const b=e.target.closest('button[data-page]');if(b){page=Number(b.dataset.page);draw();}};
$('rows').onclick=e=>{
  if(e.target.matches('input'))return;
  const toggle=e.target.closest('[data-toggle]');
  if(toggle){if(!toggle.disabled)toggleSkill(toggle.dataset.toggle);return;}
  const send=e.target.closest('[data-send]');
  if(send){chooseRecipients(send.dataset.send);return;}
  const tr=e.target.closest('tr[data-key]');if(!tr)return;
  selected=tr.dataset.key;
  document.querySelectorAll('tr[data-key]').forEach(row=>row.classList.toggle('current',row===tr));
  details();
  if(matchMedia('(max-width:980px)').matches)$('detail').parentElement.scrollIntoView({behavior:'smooth'});
};
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(selected);toast('技能名称已复制');}catch{toast('复制失败，请手动选择名称');}};
$('detail').addEventListener('click',e=>{const toggle=e.target.closest('[data-toggle]');if(toggle&&!toggle.disabled)toggleSkill(toggle.dataset.toggle);});
$('sync').onclick=()=>share(null);$('add').onclick=()=>importSkill(null);
// 只在新实例已接管后重新载入，旧服务回应或短暂断开均继续等待。
async function restartService(){
  const previous=await api('restart');
  connection('正在重启',false);
  for(let i=0;i<40;i++){
    await new Promise(resolve=>setTimeout(resolve,300));
    try{
      const response=await fetch('/health',{cache:'no-store',signal:AbortSignal.timeout(1200)});
      const next=await response.json();
      if(next.app?.startsWith('skillhub-local-')&&next.instance&&next.instance!==previous.instance){
        window.location.reload();
        return;
      }
    }catch(error){
      if(!(error instanceof TypeError)&&error.name!=='TimeoutError')throw error;
    }
  }
  connection('服务未连接',false);
  throw Error('未检测到重启后的服务，请双击 Skill Hub 快捷方式或 Skill Hub.pyw 重新打开。');
}
$('restart').onclick=()=>{
  if(!busy&&leaveEditor())ask('重启本机服务？','<p>服务会重新加载本地程序，当前页面将自动刷新。请先保存其他标签页中的草稿。</p>',
    '确认重启',()=>run(restartService,'正在重启本机服务…'));
};
$('stop').onclick=()=>{if(!busy&&leaveEditor())ask('停止本机服务？','<p>已共享的技能仍可使用。下次管理时，请双击 Skill Hub 快捷方式或 Skill Hub.pyw。</p>','停止服务',()=>run(async()=>{await api('stop');connection('服务已停止',false);warning('服务已停止，可以关闭本页。');document.querySelectorAll('button').forEach(b=>b.disabled=true);}));};
document.addEventListener('keydown',e=>{if(e.key==='/'&&!document.querySelector('dialog[open]')&&!$('catalog').hidden&&document.activeElement!==$('q')){e.preventDefault();$('q').focus();}});
// 新静态页面可能先于旧进程更新，禁止把新目标发给只识别国际版的旧服务。
window.addEventListener('DOMContentLoaded',()=>run(async()=>{
  const info=await (await fetch('/health')).json();
  if(info.app!=='skillhub-local-v13'||info.version!==VERSION){
    connection('需要更新服务',false);
    document.querySelectorAll('button:not(#stop),select,input').forEach(el=>el.disabled=true);
    warning('旧版服务仍在运行。请双击 Skill Hub 快捷方式或 Skill Hub.pyw 切换到新版，随后使用新打开的页面。');
    return;
  }
  await refresh();
  if(!preview)await loadStartup();
}));

// 独立读取启动项，注册表不可用时仍允许管理技能。
async function loadStartup(data={}){
  const control=$('startup');
  control.disabled=true;
  try{
    const {enabled}=await api('startup',data);
    control.setAttribute('aria-checked',String(enabled));
    control.title=enabled?'已开启，登录 Windows 后静默启动':'登录 Windows 后自动在后台运行';
    control.disabled=false;
    if('enabled' in data)toast(enabled?'已开启开机自启':'已关闭开机自启，当前服务继续运行');
  }catch(e){
    control.title=e.message;
    control.classList.add('unavailable');
    if('enabled' in data)throw e;
  }
}
$('startup').onclick=()=>{
  if(busy||preview)return;
  const enable=$('startup').getAttribute('aria-checked')!=='true';
  ask(enable?'开启开机自启？':'关闭开机自启？',enable?
    '<p>仅为当前 Windows 用户设置。登录后在后台运行，不打开浏览器或命令窗口。移动程序前请先关闭自启。</p>':
    '<p>下次登录后需手动启动，当前服务会继续运行。</p>',
    enable?'确认开启':'确认关闭',()=>run(()=>loadStartup({enabled:enable})));
};
