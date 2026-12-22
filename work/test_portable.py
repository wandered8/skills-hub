"""覆盖其他用户首次使用、空库初始化、旧设置兼容与异常目录。"""
import tempfile
import unittest
from pathlib import Path
import test_hub
from server import Hub, Manager

class Portable(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="work")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.app = Manager(Hub(self.home))
        self.call = self.app.action

    def plan(self):
        data = self.call('/api/list',dict(target='auto'))
        self.assertTrue(data["noSource"])
        return self.call('/api/plan',dict(target='library',revision=data['revision'],op='migrate'))

    def test_first_run(self):
        ticket = self.plan()
        self.assertFalse(self.app.hub.cn.exists())
        self.assertEqual(ticket["names"],[])
        self.assertEqual(Path(ticket['destination']),self.home/'.agents/skills')
        self.call('/api/execute',dict(target='library',ticket=ticket['ticket']))
        self.assertFalse(self.app.hub.cn.exists())
        current = self.call('/api/list',dict(target='auto'))
        self.assertTrue(current["independent"])
        self.assertEqual(current["rows"],[])
        self.assertTrue((self.home/'.agents/skills').is_dir())
        self.call('/api/undo',dict(id=current['history'][0]['id']))
        self.assertFalse(Hub(self.home).independent)

    def test_no_unrelated_dir(self):
        (self.home/'.agents/skills').mkdir(parents=True)
        note=self.home/'.agents/skills'/'keep.txt'
        note.write_text('keep')
        with self.assertRaises(ValueError):self.plan()
        self.assertEqual(note.read_text(),'keep')
        self.assertFalse(self.app.hub.store.exists())

    def test_client_platforms_follow_local_dirs(self):
        data=self.call('/api/list',dict(target='auto'))
        self.assertEqual([c['id'] for c in data['clients']],['cn','intl','opencode','dsh','agy','codex','claude'])
        self.assertFalse(any(c['ready'] for c in data['clients']))
        self.assertFalse(any(c['ready'] for c in self.call('/api/prompts',{})['clients']))
        (self.home/'.config/opencode/skills').mkdir(parents=True)
        data=self.call('/api/list',dict(target='auto'))
        self.assertEqual([c['id'] for c in data['clients'] if c['ready']],['opencode'])
        self.assertEqual([c['id'] for c in self.call('/api/prompts',{})['clients'] if c['ready']],['opencode'])
        (self.home/'.codex/skills').mkdir(parents=True)
        (self.home/'.claude/skills').mkdir(parents=True)
        data=self.call('/api/list',dict(target='auto'))
        self.assertEqual([c['id'] for c in data['clients'] if c['ready']],['opencode','codex','claude'])

    def test_initialized_location(self):
        store=self.app.hub.store/'active'
        store.mkdir(parents=True)
        dest=self.home/'selected'
        dest.mkdir()
        (store/'location.txt').write_text(str(dest),encoding="utf8")
        self.assertEqual(Hub(self.home).master,dest)
