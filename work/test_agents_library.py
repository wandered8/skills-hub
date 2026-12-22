"""验证原生公共目录与 WorkBuddy 两端的真实 Windows 联接及回滚。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_hub
import hub
import library
import server
import transfer


class AgentsLibrary(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="work")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        h = hub.Hub(self.home)
        binding = h.store/"active"
        binding.mkdir(parents=True)
        (binding/"location.txt").write_text(str(h.roots["codex"]), encoding="utf8")
        self.h = hub.Hub(self.home, "library")
        self.dest = h.roots["agents"]
        self.skill = test_hub.package(self.h.master, "shared")
        test_hub.package(self.h.master, "private")
        test_hub.package(self.dest, "probe")
        for key in ("cn","intl","agy","opencode","dsh"):
            root = h.roots[key]
            test_hub.package(root, "local")
            hub.make_link(self.skill, root/"shared")

    def migrate(self):
        preview = library.plan(self.h,"migrate",destination=self.dest)
        self.assertEqual(preview["skipped"], ["private"])
        library.execute(self.h,"migrate",None,preview["signature"],self.dest)
        return hub.Hub(self.home,"library")

    def test_shared_and_undo(self):
        h = self.migrate()
        self.assertEqual(h.master,self.dest)
        self.assertFalse((self.dest/"private").exists())
        for key in hub.NATIVE_CLIENTS:
            client = hub.Hub(self.home,key)
            self.assertEqual(client.scan()["shared"], "原生共享")
            self.assertEqual(client.apply(client.scan()), 0)
            self.assertFalse((client.dest/"shared").exists())
            self.assertTrue((client.dest/("private" if key=="codex" else "local")).exists())
            server.Manager(client).view()
        for key in ("cn","intl"):
            self.assertTrue(hub.points_to(h.roots[key]/"shared",self.dest/"shared"))
            self.assertTrue((h.roots[key]/"local").exists())
        with self.assertRaisesRegex(ValueError,"没有可分发"):
            transfer.matrix_plan(h,["shared"],["codex"])
        h.undo(h.latest()[0])
        self.assertTrue(self.skill.is_dir())
        self.assertFalse((self.dest/"shared").exists())
        self.assertTrue((self.dest/"probe").exists())
        self.assertTrue(hub.points_to(h.cn/"shared",self.skill))

    def test_failure_reverts_published_packages(self):
        with patch.object(library,"stage_share",side_effect=OSError("blocked")):
            with self.assertRaises(OSError):
                self.migrate()
        self.assertTrue(self.skill.exists())
        self.assertFalse((self.dest/"shared").exists())

    def test_external_and_conflict(self):
        external = test_hub.package(self.home/"third-party","shared")
        hub.make_link(external,self.dest/"shared")
        h = self.migrate()
        self.assertEqual(h.scan()["shared"],"外部托管")
        self.assertTrue(hub.points_to(self.dest/"shared",external))
        test_hub.package(h.roots["agy"],"shared","private")
        client = hub.Hub(self.home,"agy")
        self.assertEqual(client.scan()["shared"],"本端同名")
        self.assertEqual(client.apply(client.scan()),0)
        self.assertEqual((client.dest/"shared/data").read_text(),"private")
