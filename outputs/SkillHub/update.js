'use strict';
// 检查 GitHub 发布并更新程序文件；只替换程序文件，不改动公共技能库、客户端目录和操作历史。
function checkForUpdate(){
  run(async()=>{
    const info=await api('update/check');
    if(!info.hasUpdate){toast('当前已是最新版本 v'+info.current+'。');return;}
    ask('发现新版本 v'+esc(info.version),
      '<p>当前版本　v'+esc(info.current)+'　→　最新版本　<b>v'+esc(info.version)+'</b></p>'+
      (info.publishedAt?'<p>发布时间　'+esc(info.publishedAt.slice(0,10))+'</p>':'')+
      (info.notes?'<details open><summary>更新说明</summary><pre>'+esc(info.notes)+'</pre></details>':'')+
      '<div class="note">更新会从 GitHub 下载发行包并核对 SHA-256，只替换 SkillHub 目录内的程序文件，不会修改公共技能库、客户端目录、提示词或操作历史。下载完成后还需要再次确认，随后服务自动重启并刷新页面。</div>',
      '下载更新',()=>downloadUpdate());
  },'正在检查更新…');
}
function downloadUpdate(){
  run(async()=>{
    const plan=await api('update/prepare');
    ask('确认更新到 v'+esc(plan.version),
      '<p>更新包　'+esc(plan.name)+'（'+Number(plan.size).toLocaleString()+' 字节）</p>'+
      '<p>SHA-256</p><pre>'+esc(plan.sha256)+'</pre>'+
      '<div class="note">确认后替换程序文件并重启服务，旧文件会备份在本机更新目录。请先保存其他标签页中的草稿，更新期间不要关闭服务。</div>',
      '确认更新并重启',()=>run(()=>applyUpdate(plan.ticket,plan.version),'正在更新并重启服务…'));
  },'正在下载并校验更新包…');
}
async function applyUpdate(ticket,version){
  await api('update/apply',{ticket,version});
  connection('正在更新并重启',false);
  for(let i=0;i<80;i++){
    await new Promise(resolve=>setTimeout(resolve,300));
    try{
      const response=await fetch('/health',{cache:'no-store',signal:AbortSignal.timeout(1200)});
      const next=await response.json();
      if(next.app?.startsWith('skillhub-local-')&&next.version===version&&next.instance){window.location.reload();return;}
    }catch(error){
      if(!(error instanceof TypeError)&&error.name!=='TimeoutError')throw error;
    }
  }
  connection('服务未连接',false);
  throw Error('未检测到更新后的服务，请双击 Skill Hub 快捷方式或 Skill Hub.pyw 重新打开。');
}
$('checkUpdate').onclick=()=>{if(!busy&&!preview)checkForUpdate();};
