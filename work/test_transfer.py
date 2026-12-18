"""验证双模式源视图、选择性整包同步和单客户端批量移除。"""
import unittest
from pathlib import Path
from unittest.mock import patch
import test_hub, test_clients
import library, transfer, server, hub

class Transfer(unittest.TestCase):
    def setUp(self):
        self.env=test_clients.Clients()
        self.env.setUp()
        self.addCleanup(self.env.doCleanups)
        self.h=self.env.h
        self.api=self.env.api
        for mod in [library,transfer]:
            ctx=patch.object(mod,"points_to",test_hub.fake_points)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.src=test_hub.package(self.h.roots['dsh'],'special','custom')
    def view(self,target):
        return self.api('/api/list',dict(target=target))
    def plan(self,target="dsh",op="transfer",**kwargs):
        data=dict(target=target,op=op,revision=self.view(target)["revision"],**kwargs)
        if op=='transfer':
            data.setdefault("name","special")
        v=self.api('/api/plan',data)
        return dict(target=target,ticket=v['ticket'])
    def submit(self,body):
        self.api('/api/execute',body)
    def migrate(self):
        self.submit(self.plan('intl','migrate'))
    def undo(self):
        row=next(h for h in self.api('/api/history',{})['history'] if h['status']!='undone')
        self.api('/api/undo',dict(id=row['id']))

    def test_domestic_before_and_after(self):
        self.assertEqual(len(self.view("cn")['rows']),2)
        with self.assertRaises(ValueError):self.plan("cn","remove",names=["bravo"])
        self.submit(self.plan("cn",targets=["dsh","opencode"],name="bravo"))
        self.assertTrue(test_hub.fake_points(self.h.roots['dsh']/'bravo',self.h.cn/'bravo'))
        self.migrate()
        self.assertTrue(self.view("cn")['independent'])
        self.assertTrue(test_hub.fake_points(self.h.cn/'bravo',self.h.library/'bravo'))
        self.assertTrue(test_hub.fake_points(self.h.roots['dsh']/'bravo',self.h.library/'bravo'))

    def test_temporary_sync_and_conflicts(self):
        prior=test_hub.package(self.h.roots["opencode"],"special","previous")
        (prior/'obsolete').write_text("old")
        view=self.view('dsh')
        options=self.api('/api/targets',dict(target='dsh',name='special',revision=view['revision']))['options']
        self.assertEqual(next(o['state'] for o in options if o['id']=='opencode'),'替换同名项')
        self.submit(self.plan(targets=["opencode","agy"]))
        self.assertFalse((prior/"obsolete").exists())
        self.assertEqual((prior/"data").read_text(),"custom")
        self.assertFalse((self.h.cn/"special").exists())
        self.assertFalse((self.h.library/"special").exists())
        self.undo()
        self.assertTrue((prior/"obsolete").is_file())
        self.assertFalse((self.h.roots["agy"]/"special").exists())

    def test_collect_only(self):
        self.migrate()
        self.submit(self.plan(targets=[],collect=True))
        self.assertTrue(test_hub.fake_points(self.src,self.h.library/"special"))
        self.assertTrue((self.h.library/'special/data').is_file())
        for k in ('opencode','cn','agy','intl'):
            self.assertFalse((self.h.roots[k]/'special').exists())
        self.undo()
        self.assertFalse((self.h.library/'special').exists())
        self.assertEqual((self.src/'data').read_text(),"custom")

    def test_collect_and_share(self):
        self.migrate()
        self.submit(self.plan(targets=['cn','intl','opencode'],collect=True))
        for k in ['cn','intl','opencode','dsh']:
            self.assertTrue(test_hub.fake_points(self.h.roots[k]/'special',self.h.library/'special'))
        self.assertFalse((self.h.roots['agy']/'special').exists())
        self.undo()
        self.assertFalse((self.h.cn/'special').exists())

    def test_active_copy_only(self):
        self.migrate()
        self.submit(self.plan(targets=['cn'],collect=False))
        self.assertFalse((self.h.library/'special').exists())
        self.assertTrue((self.h.cn/'special/data').exists())

    def test_ignore_invalid_targets(self):
        for targets in [[],["dsh"],["cursor"],["cn","cn"],["library"],["../x"]]:
            with self.assertRaises(ValueError):self.plan(targets=targets)
        with self.assertRaises(ValueError):self.plan(targets=[],collect=True)
        with self.assertRaises(ValueError):self.plan(name="../extra",targets=["agy"])
        self.assertIsNone(self.h.latest())

    def test_changed_sources_and_replay(self):
        action=self.plan(targets=['agy'])
        (self.src/"data").write_text('changed')
        with self.assertRaises(ValueError):self.submit(action)
        with self.assertRaises(ValueError):self.submit(action)
        self.assertFalse((self.h.roots["agy"]/"special").exists())

    def test_abort_on_second_target(self):
        self.migrate()
        action=self.plan(targets=['cn','agy'],collect=True)
        rename=Path.rename
        def rename_or_fail(path,dest):
            if dest==self.h.roots["agy"]/"special":
                raise PermissionError("busy")
            return rename(path,dest)
        with patch.object(Path,"rename",rename_or_fail),self.assertRaises(PermissionError):
            self.submit(action)
        self.assertFalse((self.h.cn/'special').exists())
        self.assertFalse((self.h.library/'special').exists())
        self.assertEqual((self.src/'data').read_text(),'custom')

    def test_opencode_remove_eight_before_and_after(self):
        names=['dingtalk-'+s for s in 'aicard aisearch aitable calendar chat contact doc drive'.split()]
        for n in names:
            test_hub.package(self.h.cn,n)
            for k in ('opencode','intl'):test_hub.fake_link(self.h.cn/n,self.h.roots[k]/n)
        for active in (False,True):
            if active:self.migrate()
            original={n:hub.manifest(self.h.cn/n) for n in names}
            self.submit(self.plan('opencode','remove',names=names))
            for n in names:
                self.assertFalse((self.h.roots["opencode"]/n).exists())
                self.assertEqual(original[n],hub.manifest(self.h.cn/n))
                self.assertTrue((self.h.intl/n/'data').exists())
                if active:self.assertTrue((self.h.library/n/'data').exists())
            self.undo()
            self.assertTrue(all((self.h.roots["opencode"]/n/'data').exists() for n in names))

if __name__=='__main__':unittest.main(verbosity=2)
