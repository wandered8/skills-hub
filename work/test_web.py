"""通过回环 HTTP 测试网页接口，仅模拟本机选择框与目录联接。"""
import http.client
import json
import threading
import unittest
from unittest.mock import patch
import test_hub
import server


class BrowserApi(unittest.TestCase):
    def setUp(self):
        self.files=test_hub.Tests()
        self.files.setUp()
        self.addCleanup(self.files.doCleanups)
        self.h=self.files.h
        srv=self.server=server.LocalServer(0,self.h)
        self.addCleanup(srv.server_close)
        worker=threading.Thread(target=srv.serve_forever,kwargs={"poll_interval":0.02},daemon=True)
        worker.start()
        self.addCleanup(srv.shutdown)
        self.revision=self.post("list")["revision"]

    def post(self,route,data=None,code=200,**extra):
        conn=http.client.HTTPConnection(server.HOST,self.server.server_port,timeout=3)
        headers={"Origin":"http://"+self.server.host,"X-Skill-Hub":self.server.token,"Content-Type":"application/json"}
        headers.update(extra)
        conn.request("POST","/api/"+route,json.dumps(data or {}),headers)
        response=conn.getresponse()
        body=json.loads(response.read())
        conn.close()
        self.assertEqual(response.status,code,body)
        return body

    def prepare(self):
        self.pkg=test_hub.package(self.files.root/"incoming","alpha","v2")
        (self.h.cn/"alpha"/"obsolete.txt").write_text("old")
        (self.pkg/"added.txt").write_text("new")
        with patch.object(server,"choose_folder",return_value=str(self.pkg)):
            pack=self.post("choose",{"name":"alpha","revision":self.revision})
        self.assertEqual(pack["removed"],["obsolete.txt"])
        self.assertEqual(pack["changed"],2)
        self.assertEqual(pack["added"],1)
        return {"revision":self.revision,"ticket":pack["ticket"]}

    def test_login_switch(self):
        """只操作替身注册表，验证读写、冲突、预览限制和固定路径。"""
        values={}
        def query(key,name):
            if name not in values:
                raise FileNotFoundError()
            return values[name]
        with patch.object(server,"winreg") as reg:
            reg.QueryValueEx.side_effect=query
            reg.SetValueEx.side_effect=lambda k,n,z,t,v: values.update({n:(v,t)})
            reg.DeleteValue.side_effect=lambda k,n:values.pop(n)
            self.assertFalse(self.post("startup")["enabled"])
            self.post("startup",{"enabled":"true"},400)
            self.post("startup",{"enabled":True,"path":"bad"},400)
            self.post("startup",{"enabled":True},403,Origin="https://example.invalid")
            self.assertTrue(self.post("startup",{"enabled":True})["enabled"])
            self.assertIn('Skill Hub.pyw" --background --login',values[server.RUN_NAME][0])
            self.assertFalse(self.post("startup",{"enabled":False})["enabled"])
            values[server.RUN_NAME]=("other",reg.REG_SZ)
            self.post("startup",{"enabled":False},400)
            self.assertEqual(values[server.RUN_NAME][0],"other")
            self.server.preview=True
            self.post("startup",{"enabled":True},403)

    def test_brand_png(self):
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port)
        conn.request("GET","/favicon.ico")
        response=conn.getresponse()
        self.assertEqual(response.status,200)
        self.assertTrue(response.read().startswith(b"\x89PNG"))
        conn.close()

    def test_full_replace_and_restore(self):
        payload=self.prepare()
        self.post("install",payload)
        self.assertFalse((self.h.cn/"alpha"/"obsolete.txt").exists())
        self.assertTrue((self.h.cn/"alpha"/"added.txt").exists())
        self.post("install",payload,400)
        history=self.post("history")["history"]
        self.post("undo",{"id":history[0]["id"]})
        self.assertTrue((self.h.cn/"alpha"/"obsolete.txt").exists())
        self.assertFalse((self.h.cn/"alpha"/"added.txt").exists())
        self.assertEqual(self.post("history")["history"][0]["status"],"undone")

    def test_changed_incoming(self):
        body=self.prepare()
        (self.pkg/"data").write_text("modified")
        self.post("install",body,400)
        self.assertEqual((self.h.cn/"alpha"/"data").read_text(),"v1")

    def test_changed_current(self):
        body=self.prepare()
        (self.h.cn/"alpha"/"data").write_text("keep")
        self.post("install",body,400)
        self.assertEqual((self.h.cn/"alpha"/"data").read_text(),"keep")

    def test_prevent_cross_site(self):
        for header in [{"Origin":"https://example.invalid"},{"Host":"example.invalid"},{"X-Skill-Hub":"wrong"}]:
            self.post("share",{"all":True,"revision":self.revision},403,**header)
        self.assertFalse(self.h.history.exists())

    def test_readonly(self):
        self.server.preview=True
        self.post("share",{"all":True,"revision":self.revision},403)
        self.post("restart",code=403)
        self.assertFalse(self.server.closing)
        self.assertFalse(self.h.history.exists())

    def test_restart_guard(self):
        self.post("restart",code=403,Origin="https://example.invalid")
        with self.server.guard:
            self.post("restart",code=409)
        self.assertFalse(self.server.closing)
        self.assertEqual(self.post("restart")["instance"],self.server.instance)
        self.assertTrue(self.server.closing)
        self.assertTrue(self.server.restart)

    def test_share_requires_explicit_action(self):
        self.post("share",{"revision":self.revision},400)
        self.post("share",{"revision":self.revision,"name":"../escape"},400)
        self.post("share",{"revision":self.revision,"all":True})
        self.assertEqual({r["status"] for r in self.post("list")["rows"]},{"已共享"})
        self.post("share",{"revision":self.revision,"all":True},400)

    def test_mismatch_name_and_cancel(self):
        with patch.object(server,"choose_folder",return_value=""):
            self.assertTrue(self.post("choose",{"revision":self.revision})["cancelled"])
        with patch.object(server,"choose_folder",return_value=str(self.h.cn/"bravo")):
            self.post("choose",{"revision":self.revision,"name":"alpha"},400)
        self.assertFalse(self.h.history.exists())

    def test_update_routes(self):
        with patch.object(server,"check_update",return_value={"current":"1.2.0","version":"1.3.0","hasUpdate":True}):
            self.assertEqual(self.post("update/check")["version"],"1.3.0")
        with patch.object(server,"prepare_update",return_value=({"ticket":"t","version":"1.3.0"},{"ticket":"t"})):
            self.assertEqual(self.post("update/prepare")["ticket"],"t")
        with patch.object(server,"apply_update",return_value={"message":"已更新到 v1.3.0，服务正在重启。"}):
            result=self.post("update/apply",{"ticket":"t","version":"1.3.0"})
            self.assertIn("已更新",result["message"])
        self.assertTrue(self.server.closing)
        self.assertTrue(self.server.restart)

    def test_update_blocked_in_preview(self):
        self.server.preview=True
        self.post("update/check",code=403)
        self.assertFalse(self.server.closing)

    def test_update_blocked_by_pending_batch(self):
        self.h.history.mkdir(parents=True, exist_ok=True)
        folder=self.h.batch()
        self.h.save(folder,{"title":"未完成","status":"pending","items":[]})
        with patch.object(server,"apply_update",return_value={"message":"ok"}) as mocked:
            body=self.post("update/apply",{"ticket":"t","version":"1.3.0"},400)
            self.assertIn("恢复",body["error"])
        self.assertFalse(self.server.closing)
        mocked.assert_not_called()

if __name__=="__main__":
    unittest.main(verbosity=2)
