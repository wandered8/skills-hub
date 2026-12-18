"""验证主库跨盘切换、批量移除及失败恢复；目录联接使用隔离替身。"""
import unittest
from unittest.mock import patch
from pathlib import Path
import test_clients, test_hub
import library, server,hub

class Library(unittest.TestCase):
    def setUp(self):
        self.original=test_clients.Clients()
        self.original.setUp()
        self.addCleanup(self.original.doCleanups)
        self.h=self.original.h
        self.root=self.h.home
        self.api=self.original.api
        self.patch=patch.object(library,"points_to",test_hub.fake_points)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.h.apply(self.h.scan())

    def plan(self,op="migrate",target="intl",names=None,pick=False):
        data=self.api("/api/list",dict(target=target))
        proposal=self.api("/api/plan",dict(revision=data["revision"],op=op,target=target,names=names,pick=pick))
        return dict(target=target,ticket=proposal["ticket"])
    def execute(self,*args,**kwargs):
        self.api("/api/execute",self.plan(*args,**kwargs))

    def undo(self):
        self.api("/api/undo",dict(id=next(h["id"] for h in self.api("/api/history",{})["history"] if h["status"]!="undone")))

    def test_preview_without_activation(self):
        data=self.api("/api/list",dict(target="auto"))
        self.assertEqual(data["target"],"library")
        self.assertEqual([r["status"] for r in data["rows"]],["待复制","待复制"])
        self.assertFalse(self.h.library.exists())
        test_hub.package(self.h.library,"alpha","old")
        test_hub.package(self.h.library,"extra","standalone")
        data=self.api("/api/list",dict(target="library"))
        self.assertEqual({r["name"]:r["status"] for r in data["rows"]},
                         {"alpha":"同名待核验","bravo":"待复制","extra":"仅拟用目录"})
        for route in ("choose","install","targets","share","plan"):
            with self.assertRaisesRegex(ValueError,"启用公共库"):
                self.api("/api/"+route,dict(target="library",revision=data["revision"],op="remove",names=["alpha"]))
        self.assertEqual((self.h.library/"alpha/data").read_text(),"old")
        self.assertEqual((self.h.cn/"alpha/data").read_text(),"v1")

    def test_activation_from_library(self):
        self.execute("migrate","library")
        view=self.api("/api/list",dict(target="library"))
        self.assertTrue(view["independent"])
        self.assertEqual([r["status"] for r in view["rows"]],["已共享","已共享"])
        self.undo()
        self.assertFalse(self.api("/api/list",dict(target="library"))["independent"])

    def test_migrate_remove_restore(self):
        self.execute()
        view=self.api("/api/list",dict(target="auto"))
        self.assertEqual(view["target"],"library")
        self.assertEqual(view["rows"][0]["consumers"],["cn","intl"])
        self.assertEqual(self.h.roots["dsh"].joinpath("alpha/data").read_text(),"old")
        self.execute("remove","cn",["alpha"])
        self.assertFalse((self.h.cn/"alpha").exists())
        self.assertTrue((self.h.intl/"alpha").exists())
        self.assertTrue((self.h.library/"alpha").exists())
        self.undo()
        self.execute("remove","library",["alpha","bravo"])
        self.assertFalse((self.h.cn/"alpha").exists())
        self.assertFalse((self.h.intl/"bravo").exists())
        self.assertFalse((self.h.library/"bravo").exists())
        self.assertTrue((self.h.roots["dsh"]/"alpha/data").is_file())
        self.undo()
        self.assertTrue((self.h.library/"alpha").exists())
        self.undo()
        self.assertFalse(hub.Hub(self.root).independent)
        self.assertTrue((self.h.cn/"alpha/data").exists())
        self.assertTrue(test_hub.fake_points(self.h.intl/"alpha",self.h.cn/"alpha"))
        self.assertTrue((self.h.library/"alpha").exists())

    def test_move_to_custom_and_restore(self):
        self.execute()
        dest=self.root/"中文 新目录"
        dest.mkdir()
        with patch.object(server,"choose_folder",return_value=str(dest)):
            self.execute("migrate","library",pick=True)
        self.assertTrue(test_hub.fake_points(self.h.cn/"alpha",dest/"alpha"))
        self.assertEqual(hub.Hub(self.root).master,dest)
        self.undo()
        self.assertTrue(test_hub.fake_points(self.h.cn/"alpha",self.h.library/"alpha"))

    def test_client_only_delete(self):
        self.execute("remove","dsh",["extra"])
        self.assertFalse((self.h.roots["dsh"]/"extra").exists())
        self.assertTrue((self.h.roots["agy"]/"extra").exists())
        self.undo()
        self.assertTrue((self.h.roots["dsh"]/"extra").exists())

    def test_refuse_invalid_dir(self):
        for location in [self.h.cn,self.root/".codex"/"skills",self.root/"..",self.root]:
            with patch.object(server,"choose_folder",return_value=str(location)),self.assertRaises(ValueError):
                self.plan(pick=True)

    def test_recheck_delete(self):
        self.execute()
        request=self.plan("remove","library",["alpha"])
        (self.h.cn/"alpha").rename(self.root/"changed")
        with self.assertRaises(ValueError): self.api("/api/execute",request)
        self.assertTrue((self.h.library/"alpha").exists())
        self.assertTrue((self.h.intl/"alpha").exists())

    def test_failed_link(self):
        with patch.object(library,"stage_share",side_effect=PermissionError("blocked")),self.assertRaises(PermissionError):
            self.execute()
        self.assertTrue(test_hub.fake_points(self.h.intl/"alpha",self.h.cn/"alpha"))
        self.assertFalse(hub.Hub(self.root).independent)
        self.execute()
        self.assertTrue(hub.Hub(self.root).independent)

    def test_different_existing(self):
        test_hub.package(self.h.library,"alpha","old")
        with self.assertRaises(ValueError):self.execute()
        self.assertEqual((self.h.library/"alpha/data").read_text(),"old")
        self.assertEqual((self.h.cn/"alpha/data").read_text(),"v1")

    def test_import_library_and_rollback(self):
        self.execute()
        h=hub.Hub(self.root,"library")
        update=test_hub.package(self.root/"incoming","alpha","v2")
        h.apply(h.scan(),"alpha",update)
        self.assertEqual((h.library/"alpha/data").read_text(),"v2")
        self.undo()
        self.assertEqual((h.library/"alpha/data").read_text(),"v1")
        extra=test_hub.package(self.root/"incoming","charlie")
        h.apply(h.scan(),"charlie",extra)
        self.assertFalse((self.h.cn/"charlie").exists())
        cn=hub.Hub(self.root,"cn")
        cn.apply(cn.scan(),"charlie")
        self.assertTrue((self.h.cn/"charlie").exists())

if __name__=="__main__":
    unittest.main(verbosity=2)
