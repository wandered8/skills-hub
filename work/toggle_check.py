import json, threading, subprocess
from test_clients import Clients
from server import LocalServer
import hub, test_hub
test=Clients()
test.setUp()
try:
    cfg=test.root/'.codex'/'config.toml'
    extra=str(test.h.roots['codex']/'extra'/'SKILL.md')
    cfg.write_text(f"# keep\n[[skills.config]]\npath = '{extra}'\nenabled = false\n",encoding='utf8')
    (test.root/'.workbuddy-ai'/'settings.json').write_text(json.dumps({'skillOverrides':{'alpha':'off'}}),encoding='utf8')
    with LocalServer(0,test.h) as s:
        threading.Thread(target=s.serve_forever,daemon=True).start()
        result=subprocess.run(['node','work/toggle.cjs','http://'+s.host+'/'],capture_output=True,text=True,timeout=33)
        s.shutdown()
    if result.returncode!=0:
        print(result.stdout); print(result.stderr); raise SystemExit(result.returncode)
    print(result.stdout)
    assert '# keep' in cfg.read_text(encoding='utf8')
    assert hub.read_skill_enabled(test.h.home,'codex','alpha') is True
    assert hub.read_skill_enabled(test.h.home,'codex','extra') is True
    assert hub.read_skill_enabled(test.h.home,'intl','alpha') is True
    print('TOGGLE PASS')
finally:
    try:test.doCleanups()
    except SystemExit:pass
