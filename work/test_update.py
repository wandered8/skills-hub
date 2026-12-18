"""在临时目录验证检查更新、下载校验、替换与失败还原，不访问网络。"""
import hashlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path("outputs/SkillHub").resolve()))
import update

REAL_FILES = update.PROGRAM_FILES
FILES = ("server.py", "app.js", "prompts.py")


def old_files():
    return {"server.py": b'VERSION = "1.2.0"\nold server\n', "app.js": b"old app", "prompts.py": b"old prompts"}


def new_files(version="9.9.9"):
    return {"server.py": f'VERSION = "{version}"\nnew server\n'.encode(), "app.js": b"new app", "prompts.py": b"new prompts"}


def make_zip(files, prefix="SkillHub/"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(prefix + name, content)
    return buffer.getvalue()


def release(version, data):
    return {"tag_name": "v" + version, "body": "更新说明", "html_url": "https://example.invalid/release",
            "published_at": "2026-12-18T00:00:00Z",
            "assets": [{"name": update.ASSET_NAME, "size": len(data),
                        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                        "browser_download_url": "https://example.invalid/SkillHub-Windows.zip"}]}


class Update(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="work")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / "home"
        self.home.mkdir()
        self.base = Path(temp.name).resolve() / "SkillHub"
        self.base.mkdir()
        self.originals = old_files()
        for name, content in self.originals.items():
            (self.base / name).write_bytes(content)
        ctx = patch.object(update, "PROGRAM_FILES", FILES)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.data = make_zip(new_files())
        self.info = release("9.9.9", self.data)

    def prepare(self, info=None, data=None):
        info = self.info if info is None else info
        data = self.data if data is None else data
        with patch.object(update, "fetch_release", return_value=info), \
                patch.object(update, "download_asset", return_value=data):
            return update.prepare(self.home, "1.2.0")

    def test_manifest_matches_source(self):
        actual = {p.name for p in Path("outputs/SkillHub").iterdir() if p.is_file()}
        self.assertEqual(set(REAL_FILES), actual)

    def test_check_versions(self):
        with patch.object(update, "fetch_release", return_value=self.info):
            newer = update.check("1.2.0")
            same = update.check("9.9.9")
        self.assertTrue(newer["hasUpdate"])
        self.assertEqual(newer["version"], "9.9.9")
        self.assertTrue(newer["asset"]["digest"].startswith("sha256:"))
        self.assertFalse(same["hasUpdate"])
        with self.assertRaises(ValueError):
            update.parse_version("latest")

    def test_prepare_and_apply(self):
        public, state = self.prepare()
        self.assertEqual(public["version"], "9.9.9")
        self.assertEqual(public["sha256"], hashlib.sha256(self.data).hexdigest())
        result = update.apply(self.home, self.base, state, public["ticket"], "9.9.9")
        self.assertIn("已更新到 v9.9.9", result["message"])
        self.assertEqual((self.base / "server.py").read_bytes(), new_files()["server.py"])
        self.assertEqual((self.base / "app.js").read_bytes(), b"new app")
        self.assertFalse(Path(state["stage"]).exists())
        backups = list((self.home / "AppData" / "Local" / "SkillHub" / "update").glob("backup-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "app.js").read_bytes(), b"old app")

    def test_prepare_rejects_bad_packages(self):
        wrong_digest = release("9.9.9", self.data)
        wrong_digest["assets"][0]["digest"] = "sha256:" + "0" * 64
        with self.assertRaises(ValueError):
            self.prepare(wrong_digest)
        with self.assertRaises(ValueError):
            self.prepare(data=make_zip(dict(new_files(), extra=b"x")))
        with self.assertRaises(ValueError):
            self.prepare(data=make_zip({k: v for k, v in new_files().items() if k != "app.js"}))
        with self.assertRaises(ValueError):
            self.prepare(data=make_zip(new_files("1.0.0")))
        missing = release("9.9.9", self.data)
        missing["assets"] = []
        with self.assertRaises(ValueError):
            self.prepare(missing)

    def test_apply_rejects_tampered_or_stale_ticket(self):
        public, state = self.prepare()
        with self.assertRaises(ValueError):
            update.apply(self.home, self.base, state, "wrong", "9.9.9")
        with self.assertRaises(ValueError):
            update.apply(self.home, self.base, state, public["ticket"], "1.0.0")
        state["created"] -= update.TICKET_SECONDS + 1
        with self.assertRaises(ValueError):
            update.apply(self.home, self.base, state, public["ticket"], "9.9.9")
        state["created"] += update.TICKET_SECONDS + 1
        (Path(state["stage"]) / "app.js").write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            update.apply(self.home, self.base, state, public["ticket"], "9.9.9")
        self.assertEqual((self.base / "app.js").read_bytes(), b"old app")

    def test_apply_restores_on_write_failure(self):
        public, state = self.prepare()
        real = update.replace_file

        def fail(base, name, content):
            if name == "prompts.py":
                raise OSError("locked")
            return real(base, name, content)

        with patch.object(update, "replace_file", fail), self.assertRaises(RuntimeError):
            update.apply(self.home, self.base, state, public["ticket"], "9.9.9")
        for name, content in self.originals.items():
            self.assertEqual((self.base / name).read_bytes(), content, name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
