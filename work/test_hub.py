"""在独立临时目录验证事务。沙箱不能创建联接，用标记目录模拟联接语义。"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import shutil
sys.path.insert(0,str(Path("outputs/SkillHub").resolve()))
import hub

def package(path, name, version="v1"):
    folder = path / name
    folder.mkdir(parents=True)
    (folder/"SKILL.md").write_text(f"---\nname: {name}\n---\n{version}",encoding="utf8")
    (folder/"data").write_text(version)
    return folder

def fake_link(src, dst):
    shutil.copytree(src, dst)
    (dst/"target").write_text(str(src),encoding="utf8")

def fake_points(dst, src):
    marker = dst/"target"
    return marker.exists() and marker.read_text(encoding="utf8")==str(src)

real_same = Path.samefile
def fake_same(a,b):
    return real_same(a,b) or fake_points(a.parent,b.parent) or fake_points(b.parent,a.parent)

class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="work")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.h = hub.Hub(self.root)
        self.a, self.b = self.h.cn, self.h.intl
        package(self.a,"alpha")
        package(self.a,"bravo")
        package(self.b,"alpha","old")
        package(self.b,"legacy")
        (self.b/"migration.json").write_text("keep")
        for ctx in (patch.object(hub,"make_link",fake_link),patch.object(hub,"points_to",fake_points),
                    patch.object(Path,"samefile",fake_same)):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_align_idempotent_and_restore(self):
        old = self.h.scan()
        self.assertEqual(3,self.h.apply(old))
        self.assertEqual(self.h.scan(),{"alpha":"已共享","bravo":"已共享"})
        self.assertEqual(self.h.apply(self.h.scan()),0)
        self.h.undo(self.h.latest()[0])
        self.assertEqual(old,self.h.scan())
        self.assertEqual((self.b/"alpha"/"data").read_text(),"old")
        self.assertEqual((self.b/"migration.json").read_text(),"keep")

    def test_import_update_and_undo(self):
        self.h.apply(self.h.scan(),"alpha")
        v2 = package(self.root/"incoming","alpha","v2")
        self.h.apply(self.h.scan(),"alpha",v2)
        self.assertEqual((self.a/"alpha"/"data").read_text(),"v2")
        new = package(self.root/"incoming","charlie")
        self.h.apply(self.h.scan(),"charlie",new)
        self.assertEqual(self.h.scan()["charlie"],"已共享")
        self.h.undo(self.h.latest()[0])
        self.assertNotIn("charlie",self.h.scan())
        self.h.undo(self.h.latest()[0])
        self.assertEqual((self.a/"alpha"/"data").read_text(),"v1")
        self.h.undo(self.h.latest()[0])
        self.assertIsNone(self.h.latest())

    def test_failed_link_restores_previous(self):
        old = self.h.scan()
        def create(src,dst):
            if src.name=="bravo":
                raise PermissionError("blocked")
            fake_link(src,dst)
        with patch.object(hub,"make_link",create), self.assertRaises(PermissionError):
            self.h.apply(old)
        self.assertEqual(self.h.scan(),old)
        self.assertEqual((self.b/"alpha"/"data").read_text(),"old")

    def test_partial_rename_recovery(self):
        real = Path.rename
        def fail(path,dest):
            if path.parent.name=="new-intl" and dest==self.b/"alpha":
                raise PermissionError("busy")
            return real(path,dest)
        old = self.h.scan()
        with patch.object(Path,"rename",fail), self.assertRaises(PermissionError):
            self.h.apply(old)
        self.assertEqual(self.h.scan(),old)

    def test_unexpected_destination_blocks_undo(self):
        self.h.apply(self.h.scan())
        (self.b/"bravo").rename(self.root/"interloper")
        package(self.b,"bravo","third party")
        with self.assertRaises(RuntimeError):
            self.h.undo(self.h.latest()[0])
        self.assertEqual((self.b/"bravo"/"data").read_text(),"third party")
        self.assertFalse((self.b/"legacy").exists())

    def test_corrupt_reserved_and_traversal(self):
        for name in ["../x","C:/x","nul","foo.","a:b"]:
            with self.assertRaises(ValueError):
                hub.valid(name)
        (self.a/"alpha"/"SKILL.md").write_text("bad")
        with self.assertRaises(ValueError):
            self.h.scan()

    def test_changed_plan_and_non_skill(self):
        old=self.h.scan()
        package(self.b,"bravo")
        with self.assertRaises(RuntimeError):
            self.h.apply(old)
        (self.b/"bravo"/"SKILL.md").unlink()
        with self.assertRaises(RuntimeError):
            self.h.scan()

    def test_interrupted_batch_can_be_undone(self):
        before=self.h.scan()
        real = Path.rename
        def interrupt(src,dst):
            if src.name=="bravo" and src.parent.name=="new-intl":
                raise KeyboardInterrupt()
            return real(src,dst)
        with patch.object(Path,"rename",interrupt), self.assertRaises(KeyboardInterrupt):
            self.h.apply(before)
        self.assertEqual(self.h.latest()[1]["status"],"pending")
        self.assertEqual(self.h.scan()["alpha"],"已共享")
        self.h.undo(self.h.latest()[0])
        self.assertEqual(before,self.h.scan())

    def test_new_import_link_failure_reverts_master(self):
        pkg = package(self.root/"downloads","third")
        before = self.h.scan()
        with patch.object(hub,"make_link",side_effect=PermissionError("blocked")), self.assertRaises(PermissionError):
            self.h.apply(before,"third",pkg)
        self.assertEqual(before,self.h.scan())
        self.assertFalse((self.a/"third").exists())

    def test_single_archive_preserves_other_skills(self):
        self.h.apply(self.h.scan(),"legacy")
        self.assertNotIn("legacy",self.h.scan())
        self.assertEqual((self.b/"alpha"/"data").read_text(),"old")
        self.h.undo(self.h.latest()[0])
        self.assertTrue((self.b/"legacy").is_dir())

    def test_empty_library(self):
        (self.a/"alpha").rename(self.root/"alpha")
        (self.a/"bravo").rename(self.root/"bravo")
        with self.assertRaises(RuntimeError):
            self.h.apply(self.h.scan())
        self.assertTrue((self.b/"legacy").exists())

if __name__=="__main__":
    unittest.main(verbosity=2)
