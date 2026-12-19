"""用独立目录验证主库保护、可逆开关和批量分发。"""
import unittest
from pathlib import Path
from unittest.mock import patch
import test_adopt, test_hub
import hub, library, transfer


class Stability(unittest.TestCase):
    def setUp(self):
        self.t=test_adopt.Adopt()
        self.t.setUp()
        self.addCleanup(self.t.doCleanups)
        self.h=self.t.h
        self.t.enable_library()

    def switch(self,key,name,enabled,op):
        plan=self.t.api('/api/plan',dict(target=key,name=name,op=op,enabled=enabled,
                                         revision=self.t.view(key)['revision']))
        self.t.api('/api/execute',dict(target=key,ticket=plan['ticket']))

    def test_changed_target_or_source(self):
        for root in (self.h.roots["codex"],self.h.library):
            p=self.t.plan("adopt",client="codex")
            (root/"alpha/data").write_text("changed")
            with self.assertRaises(ValueError):
                self.t.submit(p)
            self.assertEqual((root/"alpha/data").read_text(),"changed")

    def test_non_skill_conflict(self):
        (self.h.roots["codex"]/"bravo").mkdir()
        with self.assertRaises(ValueError):
            self.t.plan("adopt",client="codex")

    def test_pending_adoption(self):
        p=self.t.plan("adopt",client="codex")
        with patch.object(library,"stage_share",side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.t.submit(p)
        self.t.undo()
        self.assertEqual(hub.Hub(self.h.home).library,self.h.library)
        self.assertEqual((self.h.roots["codex"]/"alpha/data").read_text(),"old")
        self.assertFalse((self.h.roots["codex"]/"bravo").exists())

    def test_activate_and_undo(self):
        hub.set_workbuddy_value(self.h.home,"intl","bravo","off")
        self.switch("intl","bravo",True,"activate")
        self.assertTrue(hub.read_skill_enabled(self.h.home,"intl","bravo"))
        self.assertTrue(test_hub.fake_points(self.h.intl/"bravo",self.h.library/"bravo"))
        self.t.undo()
        self.assertFalse((self.h.intl/"bravo").exists())
        self.assertEqual(hub.workbuddy_override_value(self.h.home,"intl","bravo"),"off")

    def test_same_boolean_different_setting(self):
        self.switch("cn","alpha",False,"toggle")
        hub.set_workbuddy_value(self.h.home,"cn","alpha","off")
        with self.assertRaises(ValueError):
            self.t.undo()
        self.assertEqual(hub.workbuddy_override_value(self.h.home,"cn","alpha"),"off")

    def test_pause_resume(self):
        path=self.h.roots["opencode"]/"extra/data"
        self.switch("opencode","extra",False,"pause")
        self.assertFalse(path.exists())
        row=next(r for r in self.t.view("opencode")["rows"] if r["name"]=="extra")
        self.assertEqual(row["status"],"已暂存")
        self.switch("opencode","extra",True,"pause")
        self.assertEqual(path.read_text(),"local")
        self.t.undo()
        self.assertFalse(path.exists())
        self.t.undo()
        self.assertEqual(path.read_text(),"local")

    def test_matrix(self):
        p=self.t.plan("matrix",names=["alpha","bravo"],targets=["opencode","dsh","cn"])
        self.assertEqual(len(p["skips"]),2)
        self.assertEqual(len(p["changes"]),4)
        self.t.submit(p)
        for key in ("opencode","dsh"):
            for name in ("alpha","bravo"):
                self.assertTrue(test_hub.fake_points(self.h.roots[key]/name,self.h.library/name))
        self.t.undo()
        for key in ("opencode","dsh"):
            self.assertEqual((self.h.roots[key]/"alpha/data").read_text(),"old")
            self.assertFalse((self.h.roots[key]/"bravo").exists())

    def test_matrix_protection(self):
        self.switch("opencode","alpha",False,"pause")
        p=self.t.plan("matrix",names=["alpha","bravo"],targets=["opencode","dsh"])
        self.assertIn(["opencode","alpha","已暂存"],p["skips"])
        (self.h.roots["dsh"]/"alpha/data").write_text("new")
        with self.assertRaises(ValueError):
            self.t.submit(p)
        self.assertFalse((self.h.roots["opencode"]/"bravo").exists())

    def test_matrix_failure_after_publish(self):
        p=self.t.plan("matrix",names=["alpha","bravo"],targets=["opencode","dsh"])
        publish=transfer.publish
        def fail(*args):
            publish(*args)
            raise OSError("test")
        with patch.object(transfer,"publish",side_effect=fail), self.assertRaises(OSError):
            self.t.submit(p)
        for key in ("opencode","dsh"):
            self.assertEqual((self.h.roots[key]/"alpha/data").read_text(),"old")
            self.assertFalse((self.h.roots[key]/"bravo").exists())

    def test_binding_gap(self):
        p=self.t.plan("adopt",client="codex")
        rename=Path.rename
        def interrupt(path,dst):
            renamed=rename(path,dst)
            if path==self.h.store/"active":
                raise KeyboardInterrupt
            return renamed
        with patch.object(Path,"rename",interrupt), self.assertRaises(KeyboardInterrupt):
            self.t.submit(p)
        self.assertFalse((self.h.store/"active").exists())
        self.t.undo()
        self.assertTrue(hub.Hub(self.h.home).independent)
        self.assertEqual((self.h.roots["codex"]/"alpha/data").read_text(),"old")

    def test_external_setting_during_staging(self):
        hub.set_workbuddy_value(self.h.home,"intl","bravo","off")
        def external(*args):
            hub.set_workbuddy_value(self.h.home,"intl","bravo",None)
        with patch.object(hub,"stage_share",side_effect=external), self.assertRaises(ValueError):
            self.switch("intl","bravo",True,"activate")
        self.assertIsNone(hub.workbuddy_override_value(self.h.home,"intl","bravo"))
        self.assertFalse((self.h.intl/"bravo").exists())

    def test_matrix_ignore_and_manual(self):
        self.t.api("/api/ignore",dict(target="dsh",names=["alpha"],ignore=True,
                                       revision=self.t.view("dsh")["revision"]))
        hub.set_workbuddy_value(self.h.home,"intl","bravo","user-invocable-only")
        p=self.t.plan("matrix",names=["alpha","bravo"],targets=["dsh","intl"])
        self.assertIn(["dsh","alpha","已忽略"],p["skips"])
        self.assertTrue(any(r["mode"]=="仅手动" for r in p["changes"]))
        self.t.submit(p)
        self.assertEqual(hub.workbuddy_override_value(self.h.home,"intl","bravo"),"user-invocable-only")
        self.assertEqual((self.h.roots["dsh"]/"alpha/data").read_text(),"old")
