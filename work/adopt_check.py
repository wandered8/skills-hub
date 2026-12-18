import threading, subprocess
from test_clients import Clients
from server import LocalServer
import hub, library, test_hub
library.points_to=test_hub.fake_points
test=Clients()
test.setUp()
try:
 with LocalServer(0,test.h) as s:
  threading.Thread(target=s.serve_forever,daemon=True).start()
  result=subprocess.run(['node','work/adopt.cjs','http://'+s.host+'/'],capture_output=True,text=True,timeout=33)
  s.shutdown()
 if result.returncode!=0:
  print(result.stdout); print(result.stderr); raise SystemExit(result.returncode)
 print(result.stdout)
 assert hub.Hub(test.h.home).independent is False
 assert (test.h.roots['codex']/'alpha/data').read_text()=='old'
 assert not (test.h.roots['codex']/'bravo').exists()
 print('ADOPT PASS')
finally:
 try:test.doCleanups()
 except SystemExit:pass
