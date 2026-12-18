"""验证把客户端技能目录切换为主库、重新联接、回滚与后续迁移。"""
import unittest
from pathlib import Path
from unittest.mock import patch
import test_hub, test_clients
import library, transfer, server, hub


class Adopt(unittest.TestCase):
    def setUp(self):
        self.env=test_clients.Clients()
        self.env.setUp()
        self.addCleanup(self.env.doCleanups)
        self.h=self.env.h
        self.api=self.env.api
        for mod in (library,transfer):
            ctx=patch.object(mod,"points_to",test_hub.fake_points)
            ctx.start()
            self.addCleanup(ctx.stop)

    def view(self,target="library"):
        return self.api('/api/list',dict(target=target))

    def plan(self,op,**data):
        return self.api('/api/plan',dict(target='library',op=op,revision=self.view()['revision'],**data))

    def submit(self,proposal):
        self.api('/api/execute',dict(target='library',ticket=proposal['ticket']))

    def adopt(self,client):
        proposal=self.plan('adopt',client=client)
        self.submit(proposal)
        return proposal

    def enable_library(self):
        self.submit(self.plan('migrate'))

    def undo(self):
        row=next(h for h in self.api('/api/history',{})['history'] if h['status']!='undone')
        self.api('/api/undo',dict(id=row['id']))

    def test_adopt_client_after_library_enabled(self):
        self.enable_library()
        proposal=self.adopt('codex')
        self.assertEqual(proposal['adopt']['replace'],['alpha'])
        self.assertEqual(proposal['adopt']['add'],['bravo'])
        self.assertEqual(proposal['adopt']['extra'],['extra'])
        self.assertEqual(proposal['adopt']['keep'],[])
        self.assertEqual(hub.Hub(self.h.home).library,self.h.roots['codex'])
        self.assertTrue(hub.Hub(self.h.home).independent)
        self.assertEqual((self.h.roots['codex']/'alpha/data').read_text(),'v1')
        self.assertEqual((self.h.roots['codex']/'bravo/data').read_text(),'v1')
        self.assertEqual((self.h.roots['codex']/'extra/data').read_text(),'local')
        self.assertTrue(test_hub.fake_points(self.h.roots['cn']/'alpha',self.h.roots['codex']/'alpha'))
        self.assertTrue(test_hub.fake_points(self.h.roots['cn']/'bravo',self.h.roots['codex']/'bravo'))
        view=self.view()
        self.assertEqual(view['masterClient'],'codex')
        self.assertEqual(view['destination'],str(self.h.roots['codex']))
        self.assertEqual({r['name']:r['status'] for r in view['rows']},
                         {'alpha':'已共享','bravo':'已共享','extra':'待分发'})
        self.assertEqual(self.view('codex')['rows'][0]['status'] in ('已共享','待分发'),True)
        self.undo()
        self.assertEqual(hub.Hub(self.h.home).library,self.h.library)
        self.assertEqual((self.h.roots['codex']/'alpha/data').read_text(),'old')
        self.assertFalse((self.h.roots['codex']/'bravo').exists())
        self.assertTrue(test_hub.fake_points(self.h.roots['cn']/'alpha',self.h.library/'alpha'))

    def test_adopt_before_library_enabled(self):
        proposal=self.adopt('codex')
        self.assertEqual(proposal['adopt']['replace'],['alpha'])
        self.assertEqual(proposal['adopt']['add'],['bravo'])
        self.assertTrue(hub.Hub(self.h.home).independent)
        self.assertEqual(hub.Hub(self.h.home).library,self.h.roots['codex'])
        self.assertEqual((self.h.roots['codex']/'alpha/data').read_text(),'v1')
        self.assertTrue(test_hub.fake_points(self.h.roots['cn']/'alpha',self.h.roots['codex']/'alpha'))
        self.assertTrue(test_hub.fake_points(self.h.roots['cn']/'bravo',self.h.roots['codex']/'bravo'))
        self.undo()
        self.assertFalse(hub.Hub(self.h.home).independent)
        self.assertEqual((self.h.roots['cn']/'alpha/data').read_text(),'v1')
        self.assertFalse((self.h.roots['codex']/'bravo').exists())
        self.assertEqual((self.h.roots['codex']/'alpha/data').read_text(),'old')

    def test_adopt_then_migrate_to_folder(self):
        self.enable_library()
        self.adopt('codex')
        dest=self.h.home/'新库'
        dest.mkdir()
        with patch.object(server,'choose_folder',return_value=str(dest)):
            proposal=self.api('/api/plan',dict(target='library',op='migrate',revision=self.view()['revision'],pick=True))
        self.submit(proposal)
        self.assertEqual(hub.Hub(self.h.home).library,dest)
        self.assertEqual((dest/'alpha/data').read_text(),'v1')
        self.assertEqual((dest/'extra/data').read_text(),'local')
        self.assertTrue(test_hub.fake_points(self.h.roots['codex']/'alpha',dest/'alpha'))
        self.assertTrue(test_hub.fake_points(self.h.roots['cn']/'alpha',dest/'alpha'))
        self.undo()
        self.assertEqual(hub.Hub(self.h.home).library,self.h.roots['codex'])
        self.assertTrue((self.h.roots['codex']/'alpha/data').is_file())

    def test_invalid_and_blocked_targets(self):
        for client in ('library','store','../x','cn'):
            with self.assertRaises(ValueError):
                self.plan('adopt',client=client)
        test_hub.fake_link(test_hub.package(self.h.home/'external','foreign'),self.h.roots['claude']/'foreign')
        real=library.linked
        with patch.object(library,'linked',side_effect=lambda p: (p/'target').exists() or real(p)):
            with self.assertRaisesRegex(ValueError,'foreign'):
                self.plan('adopt',client='claude')
        self.assertFalse(hub.Hub(self.h.home).independent)

    def test_master_client_cannot_be_recipient(self):
        self.enable_library()
        self.adopt('codex')
        h=hub.Hub(self.h.home,'codex')
        options=transfer.choices(h,'alpha')
        self.assertNotIn('codex',[o['id'] for o in options])
        with self.assertRaises(ValueError):
            self.api('/api/plan',dict(target='codex',op='transfer',name='alpha',targets=['codex'],revision=self.view('codex')['revision']))

    def test_second_adopt_switches_master_again(self):
        self.enable_library()
        self.adopt('codex')
        self.h=hub.Hub(self.h.home)
        proposal=self.adopt('opencode')
        self.assertEqual(proposal['adopt']['replace'],['alpha'])
        self.assertEqual(proposal['adopt']['add'],['bravo'])
        self.assertEqual(proposal['adopt']['keep'],['extra'])
        self.assertEqual(hub.Hub(self.h.home).library,self.h.roots['opencode'])
        self.assertEqual((self.h.roots['opencode']/'alpha/data').read_text(),'v1')
        self.assertTrue(test_hub.fake_points(self.h.roots['codex']/'alpha',self.h.roots['opencode']/'alpha'))
        self.assertTrue(test_hub.fake_points(self.h.roots['cn']/'alpha',self.h.roots['opencode']/'alpha'))
        self.undo()
        self.assertEqual(hub.Hub(self.h.home).library,self.h.roots['codex'])
        self.assertEqual((self.h.roots['codex']/'alpha/data').read_text(),'v1')
        self.assertEqual((self.h.roots['opencode']/'alpha/data').read_text(),'old')

    def test_master_client_toggle_lock(self):
        self.enable_library()
        self.adopt('codex')
        view=self.view('codex')
        self.assertEqual(view['masterClient'],'codex')
        self.assertTrue(view['rows'] and all(r['enabled'] for r in view['rows']))
        with self.assertRaisesRegex(ValueError,'主库'):
            self.api('/api/plan',dict(target='codex',op='remove',names=['alpha'],revision=view['revision']))
        # 主库客户端仍可单独停用自己配置中的技能，不删除共享文件也不影响其他客户端。
        proposal=self.api('/api/plan',dict(target='codex',op='toggle',name='alpha',enabled=False,revision=view['revision']))
        self.api('/api/execute',dict(target='codex',ticket=proposal['ticket']))
        self.assertEqual({r['name']:r['enabled'] for r in self.view('codex')['rows']}['alpha'],False)
        self.assertTrue((self.h.roots['codex']/'alpha'/'SKILL.md').is_file())
        self.assertEqual({r['name']:r['enabled'] for r in self.view('opencode')['rows']}['alpha'],True)
        self.undo()
        self.assertEqual({r['name']:r['enabled'] for r in self.view('codex')['rows']}['alpha'],True)
        other=self.view('opencode')
        self.assertEqual({r['name']:r['enabled'] for r in other['rows']},
                         {'alpha':True,'bravo':False,'extra':True})
        proposal=self.api('/api/plan',dict(target='opencode',op='remove',names=['alpha'],revision=other['revision']))
        self.api('/api/execute',dict(target='opencode',ticket=proposal['ticket']))
        self.assertFalse((self.h.roots['opencode']/'alpha').exists())
        self.assertTrue((self.h.roots['codex']/'alpha'/'SKILL.md').is_file())

if __name__=='__main__':
    unittest.main(verbosity=2)
