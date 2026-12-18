import pathlib,threading,subprocess
from test_clients import Clients
from server import LocalServer
import library, test_hub
from unittest.mock import patch
library.points_to=test_hub.fake_points
test=Clients()
test.setUp()
try:
 for key in ['cn','intl']:
  p=test.h.roots[key].parent/'app/app-config.json'
  p.write_text(p.read_text().replace('before','按项目已有风格编写代码。先核对需求和现有实现，再开始修改。'),encoding="utf8")
 pkg=test_hub.package(test.root/"incoming","extra-public","first")
 update=test_hub.package(test.root/"incoming-v2","extra-public","second")
 (pkg/"obsolete").write_text('remove with update')
 with LocalServer(0,test.h) as s, patch("server.choose_folder",side_effect=[str(pkg),str(update)]):
  threading.Thread(target=s.serve_forever,daemon=True).start()
  subprocess.run(['node','work/library.cjs','http://'+s.host+'/'],check=True,timeout=33)
  s.shutdown()
finally:test.doCleanups()
