"""验证各客户端独立忽略、恢复比对与首次迁移的边界。"""
import unittest
from unittest.mock import patch
import test_transfer, test_hub, server, hub

class IgnoreTests(unittest.TestCase):
    def setUp(self):
        self.case=test_transfer.Transfer()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.h=self.case.h
        self.view=self.case.view
        self.api=self.case.api

    def ignore(self,target,names,ignore=True):
        return self.api('/api/ignore',dict(target=target,revision=self.view(target)['revision'],ignore=ignore,names=names))

    def test_per_client_alignment(self):
        self.ignore("opencode",["alpha","bravo","extra"])
        data=self.view("opencode")
        self.assertEqual(data["rows"],[])
        self.assertEqual(self.view('agy')['ignored'],[])
        self.assertEqual(hub.Hub(self.h.home,'opencode').scan(),{})
        self.ignore('opencode',['bravo'],False)
        self.api('/api/share',dict(target='opencode',revision=self.view('opencode')['revision'],all=True))
        self.assertEqual((self.h.roots['opencode']/'alpha/data').read_text(),'old')
        self.assertTrue((self.h.roots['opencode']/'bravo/target').exists())
        self.assertTrue((self.h.roots['opencode']/'extra/data').exists())
        self.ignore('opencode',['alpha','extra'],False)
        self.assertEqual(len(self.view('opencode')['rows']),3)

    def test_legacy_archive_skip(self):
        self.ignore('intl',['legacy'])
        self.api('/api/share',dict(target='intl',revision=self.view('intl')['revision'],all=True))
        self.assertTrue((self.h.intl/'legacy/data').exists())

    def test_skip_conflict_first_activation(self):
        old=test_hub.package(self.h.library,'alpha','different')
        self.ignore('library',['alpha'])
        self.assertEqual(self.view('cn')['ignored'],['alpha'])
        self.assertEqual([r['name'] for r in self.view('library')['rows']],['bravo'])
        self.assertIn('alpha',[r['name'] for r in self.view('opencode')['rows']])
        proposal=self.api('/api/plan',dict(target='library',op='migrate',revision=self.view('library')['revision']))
        self.assertEqual(proposal['skipped'],['alpha'])
        self.assertEqual(proposal['names'],['bravo'])
        self.case.submit(dict(target='library',ticket=proposal['ticket']))
        self.assertEqual((self.h.cn/'alpha/data').read_text(),'v1')
        self.assertFalse((self.h.cn/'alpha/target').exists())
        self.assertEqual((old/'data').read_text(),'different')
        self.assertEqual(len(self.view('library')['rows']),2)
        self.assertEqual(self.view('library')['ignored'],[])
        self.assertEqual(self.view('cn')['ignored'],['alpha'])
        self.ignore('cn',['alpha'],False)
        self.assertEqual(self.view('cn')['rows'][0]['status'],'待替换')
        self.case.undo()
        self.assertFalse(self.view('library')['independent'])

    def test_skip_missing_and_only_destination(self):
        self.ignore('cn',['alpha'])
        self.case.migrate()
        self.assertFalse((self.h.library/'alpha').exists())
        self.assertTrue((self.h.cn/'alpha/data').exists())
        with self.assertRaises(ValueError):self.ignore('library',['bravo'])
        self.case.undo()
        test_hub.package(self.h.library,'unrelated')
        with self.assertRaises(ValueError):self.ignore('library',['unrelated'])
        with self.assertRaises(ValueError):self.case.migrate()

    def test_target_hidden_after_transfer_plan(self):
        ticket=self.case.plan(targets=['agy'])
        test_hub.package(self.h.roots['agy'],'special','existing')
        self.ignore('agy',['special'])
        choices=self.api('/api/targets',dict(target='dsh',revision=self.view('dsh')['revision'],name='special'))
        self.assertFalse(next(r for r in choices['options'] if r['id']=='agy')['enabled'])
        with self.assertRaises(ValueError):self.case.submit(ticket)
        with self.assertRaises(ValueError):self.case.plan(targets=['agy'])
        self.assertEqual((self.h.roots['agy']/'special/data').read_text(),'existing')

    def test_stale_plan_and_invalid_names(self):
        ticket=self.case.plan('library','migrate')
        data=self.view('cn')
        self.ignore('cn',['bravo'])
        with self.assertRaises(ValueError):self.case.submit(ticket)
        with self.assertRaises(ValueError):self.api('/api/ignore',dict(target='cn',revision=data['revision'],names=['alpha'],ignore=True))
        for bad in (['../oops'],['unknown'],['alpha',None],[],'alpha'):
            with self.assertRaises(ValueError):self.ignore('cn',bad)
        self.assertEqual(self.view('cn')['ignored'],['bravo'])
        self.assertFalse(self.h.library.exists())

    def test_ignored_signed_package_cannot_be_imported(self):
        self.ignore('dsh',['special'])
        with patch.object(server,'choose_folder',return_value=str(self.case.src)),self.assertRaises(ValueError):
            self.api('/api/choose',dict(target='dsh',revision=self.view('dsh')['revision']))
        self.assertTrue((self.case.src/'data').exists())

if __name__=='__main__':unittest.main(verbosity=2)
