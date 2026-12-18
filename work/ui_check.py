import pathlib,threading,subprocess
from test_clients import Clients
from server import LocalServer
test=Clients()
test.setUp()
try:
 for key in ['cn','intl']:
  p=test.h.roots[key].parent/'app/app-config.json'
  p.write_text(p.read_text().replace('before','按项目已有风格编写代码。先核对需求和现有实现，再开始修改。'),encoding="utf8")
 with LocalServer(0,test.h) as s:
  threading.Thread(target=s.serve_forever,daemon=True).start()
  subprocess.run(['node','work/clients.cjs','http://'+s.host+'/'],check=True,timeout=33)
  s.shutdown()
finally:test.doCleanups()
