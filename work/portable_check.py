"""解压交付包，以临时用户目录和随机端口验证无窗口启动、创建空库、网页重启与退出。"""
import json, os, socket, subprocess, tempfile, sys, time, zipfile, urllib.request, re
from pathlib import Path
from urllib.error import URLError
from contextlib import closing
with closing(socket.socket()) as sock:
    sock.bind(('127.0.0.1',0))
    port=sock.getsockname()[1]
base=f'http://127.0.0.1:{port}'
def get(path):
    with urllib.request.urlopen(base+path,timeout=1) as r:
        return r.read().decode('utf8')
def stop():
    token=re.search(r'name="session" content="([^"]+)"',get('/'))[1]
    request=urllib.request.Request(base+'/api/stop',b'{}',{'X-Skill-Hub':token,'Content-Type':'application/json','Origin':base})
    with urllib.request.urlopen(request,timeout=2) as r:
        return json.load(r)
with tempfile.TemporaryDirectory(dir="work") as t:
    root=Path(t).resolve()
    home=root/'模拟 用户'
    home.mkdir()
    with zipfile.ZipFile("outputs/SkillHub-Windows.zip") as z:z.extractall(root)
    app=root/'SkillHub'
    script=app/'server.py'
    original=script.read_text(encoding='utf8')
    code=original.replace('HOST, PORT = "127.0.0.1", 18761',f'HOST, PORT = "127.0.0.1", {port}')
    assert original!=code and port!=18761
    script.write_text(code,encoding="utf8")
    env={**os.environ,"USERPROFILE":str(home),"HOME":str(home)}
    pyw=Path(sys.executable).with_name('pythonw.exe')
    cmd=[str(pyw),'-B','-X','utf8',str(app/'Skill Hub.pyw'),'--background']
    def launch():
        return subprocess.Popen(cmd,env=env,cwd=home,creationflags=subprocess.CREATE_NO_WINDOW)
    process=launch()
    try:
        for _ in range(25):
            try:
                current=json.loads(get('/health'))
                break
            except URLError:time.sleep(.1)
        assert current['app']=='skillhub-local-v10' and current['version']=='1.5.0'
        assert launch().wait(6)==0
        assert json.loads(get('/health'))['instance']==current['instance']
        js=Path("work/clients.cjs").read_text(encoding="utf8")
        js=js[:js.index("for (const k of")].replace('document.querySelector("tr[data-key]")!==null','document.getElementById("migrate")?.textContent==="创建公共库"')+"""
await waitFor("!busy&&target==='library'&&rows.length===0&&$('location').textContent.includes('模拟 用户')")
await snap('first-run')
await click('migrate')
await waitFor("!busy&&$('confirm').open&&$('title').textContent==='创建空白公共库'")
await click('accept')
await waitFor("!busy&&independent&&rows.length===0")
const previous=await ev("token")
await click("restart")
await waitFor("$('confirm').open&&$('title').textContent.includes('重启')")
await click('accept')
await waitFor("typeof token==='string'&&token!=='"+previous+"'&&!busy&&independent&&target==='library'")
await snap("after-restart")
console.log("PORTABLE RESTART PASS")
"""+js[js.index("ws.close()"):]
        Path("work/restart.cjs").write_text(js,encoding="utf8")
        subprocess.run(["node","work/restart.cjs",base+'/'],timeout=26,check=True)
        assert process.wait(4)==0
        new=json.loads(get('/health'))
        assert current['instance']!=new['instance']
        assert (home/'SharedSkills').is_dir()
        assert not (home/'.workbuddy').exists()
        print("REUSE, NEW USER, RESTART PASS")
    finally:
        try:stop()
        except URLError:pass
        time.sleep(1.1)
        if process.poll() is None:process.terminate()
