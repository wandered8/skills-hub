"""验证每个客户端的目录边界、独立指令和多目标回滚。"""
import json
import unittest
from unittest.mock import patch
import test_hub
import prompts
import server


class Clients(unittest.TestCase):
    def setUp(self):
        self.files=test_hub.Tests()
        self.files.setUp()
        self.addCleanup(self.files.doCleanups)
        self.h=self.files.h
        self.root=self.h.home
        for key in ("opencode","dsh","agy","codex","claude"):
            test_hub.package(self.h.roots[key],"alpha","old")
            test_hub.package(self.h.roots[key],"extra","local")
        self.personal={"locale":"zh","personalization":{"customPrompt":"before","toneStyle":"original"}}
        for key in ("cn","intl"):
            app=self.h.roots[key].parent/"app"
            app.mkdir()
            (app/"app-config.json").write_text(json.dumps(self.personal))
        (self.root/".dsh"/"AGENTS.md").write_bytes(b"DSH\r\n")
        (self.root/".gemini"/"GEMINI.md").write_bytes(b"\xef\xbb\xbfGEMINI\n")
        (self.root/".codex"/"AGENTS.md").write_bytes(b"CODEX\r\n")
        (self.root/".claude"/"CLAUDE.md").write_text("CLAUDE\n",encoding="utf8")
        (self.root/".opencode").mkdir()
        (self.root/".opencode/AGENTS.md").write_text("oldfile")
        self.api=server.Manager(self.h).action

    def save(self,*keys,text="after"):
        return {"targets":{r["id"]:r["revision"] for r in self.api("/api/prompts",{})["clients"] if r["id"] in keys},"text":text}

    def test_client_destinations_and_undo(self):
        for key in ("opencode","agy","dsh","codex","claude"):
            view=self.api("/api/list",dict(target=key))
            self.assertEqual(self.api("/api/share",dict(target=key,revision=view["revision"],all=True))["message"],"已处理并核验 2 个技能。")
            self.assertFalse((self.h.intl/"bravo").exists())
            self.assertEqual((self.h.roots[key]/"extra/data").read_text(),"local")
            self.assertEqual(len([r for r in self.api("/api/list",dict(target=key))["rows"] if r["status"]=="已共享"]),2)
            self.h.undo(self.h.latest()[0])
            self.assertEqual((self.h.roots[key]/"alpha/data").read_text(),"old")
        self.assertFalse((self.root/".cursor").exists())

    def test_ready_platforms(self):
        data=self.api("/api/list",dict(target="auto"))
        self.assertTrue(all(c["ready"] for c in data["clients"]))
        self.assertTrue(all(c["ready"] for c in self.api("/api/prompts",{})["clients"]))

    def test_target_mismatch(self):
        rev=self.api("/api/list",{"target":"dsh"})["revision"]
        with self.assertRaises(ValueError):
            self.api("/api/share",{"target":"agy","all":True,"revision":rev})
        with self.assertRaises(ValueError):
            self.api("/api/list",{"target":"cursor"})
        with self.assertRaises(ValueError):
            self.api("/api/save-prompts",{"targets":{"cursor":"x"},"text":"a"})

    def test_all_prompts_undo(self):
        self.assertEqual(self.api("/api/legacy",{})["text"],"oldfile")
        self.api("/api/save-prompts",self.save("cn","intl","opencode","agy","dsh","codex","claude",text="中文测试"))
        self.assertEqual({i["text"] for i in self.api("/api/prompts",{})["clients"]},{"中文测试"})
        self.assertNotIn("before",str(self.api("/api/history",{})))
        self.assertEqual((self.root/".opencode/AGENTS.md").read_text(),"oldfile")
        self.assertEqual((self.root/".config/opencode/AGENTS.md").read_text(encoding="utf8"),"中文测试")
        self.assertEqual((self.root/".codex/AGENTS.md").read_text(encoding="utf8"),"中文测试")
        self.assertEqual((self.root/".claude/CLAUDE.md").read_text(encoding="utf8"),"中文测试")
        f=self.root/".workbuddy/app/app-config.json"
        config=json.loads(f.read_bytes())
        self.assertEqual(config["personalization"]["toneStyle"],"original")
        config["locale"]="en"
        f.write_text(json.dumps(config))
        self.h.undo(self.h.latest()[0])
        self.assertEqual(json.loads(f.read_bytes()),dict(self.personal,locale="en"))
        self.assertFalse((self.root/".config/opencode/AGENTS.md").exists())
        self.assertEqual((self.root/".gemini/GEMINI.md").read_bytes(),b"\xef\xbb\xbfGEMINI\n")
        self.assertEqual((self.root/".dsh/AGENTS.md").read_bytes(),b"DSH\r\n")
        self.assertEqual((self.root/".codex/AGENTS.md").read_bytes(),b"CODEX\r\n")
        self.assertEqual((self.root/".claude/CLAUDE.md").read_text(encoding="utf8"),"CLAUDE\n")

    def test_failure_after_first_write(self):
        real=prompts.write_prompt
        def fail(home,key,expected,value):
            if key=="dsh":raise PermissionError("locked")
            return real(home,key,expected,value)
        with patch.object(prompts,"write_prompt",fail),self.assertRaises(PermissionError):
            self.api("/api/save-prompts",self.save("cn","dsh"))
        self.assertEqual(prompts.read_prompt(self.root,"cn")[3],"before")
        self.assertIsNone(self.h.latest())

    def test_revision_guard_and_limit(self):
        payload=self.save("dsh","cn")
        (self.root/".dsh/AGENTS.md").write_text("external")
        with self.assertRaises(ValueError):
            self.api("/api/save-prompts",payload)
        for text in ("","  ","😀"*751,"x"*1501):
            with self.assertRaises(ValueError):
                self.api("/api/save-prompts",self.save("cn","agy",text=text))
        self.assertIsNone(self.h.latest())
        self.api("/api/save-prompts",self.save("cn",text="x"*1500))
        self.assertEqual(prompts.read_prompt(self.root,"intl")[3],"before")

    def test_protect_external_prompt(self):
        self.api("/api/save-prompts",self.save("dsh"))
        (self.root/".dsh/AGENTS.md").write_text("external")
        with self.assertRaises(ValueError):
            self.h.undo(self.h.latest()[0])
        self.assertEqual((self.root/".dsh/AGENTS.md").read_text(),"external")

    def test_protect_paths(self):
        with patch("hub.linked",side_effect=lambda p:p.name=="AGENTS.md"):
            self.assertTrue(next(r for r in self.api("/api/prompts",{})["clients"] if r["id"]=="dsh").get("error"))
            with self.assertRaises(ValueError):
                self.api("/api/legacy",{})

if __name__=="__main__":
    unittest.main()
