import threading, subprocess
from test_clients import Clients
from server import LocalServer
import test_hub
test=Clients()
test.setUp()
try:
    for i in range(1,76):
        test_hub.package(test.h.cn,f"skill-{i:02d}","v1")
    with LocalServer(0,test.h) as s:
        threading.Thread(target=s.serve_forever,daemon=True).start()
        result=subprocess.run(['node','work/pager.cjs','http://'+s.host+'/'],capture_output=True,text=True,timeout=33)
        s.shutdown()
    if result.returncode!=0:
        print(result.stdout); print(result.stderr); raise SystemExit(result.returncode)
    print(result.stdout)
    print('PAGER PASS')
finally:
    try:test.doCleanups()
    except SystemExit:pass
