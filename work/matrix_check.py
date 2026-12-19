import subprocess, threading
from test_adopt import Adopt
from server import LocalServer
import test_hub
test=Adopt()
test.setUp()
try:
    test.enable_library()
    test.adopt('codex')
    for name in ['calendar','cli-tools','docs','frontend','notes','report','review','sample','workflow']:
        test_hub.package(test.h.roots['codex'],name)
    with LocalServer(0,test.h) as s:
        threading.Thread(target=s.serve_forever,daemon=True).start()
        try:
            subprocess.run(['node','work/matrix.cjs','http://'+s.host+'/'],check=True,timeout=32)
        finally:
            s.shutdown()
    assert (test.h.roots['opencode']/'alpha/data').read_text()=='old'
    assert not (test.h.roots['dsh']/'bravo').exists()
finally:
    test.doCleanups()
