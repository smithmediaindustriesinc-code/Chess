"""Tests the installer with a pretend GitHub. Run: .venv\\Scripts\\python.exe -m unittest"""

import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import installer
from installer import Problem


class Answer(io.BytesIO):
    headers = {}


def package(**files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return data.getvalue()


GOOD = package(**{"Chess.exe": "program", "_internal/x.txt": "x"})


def asset(name, data=b"data"):
    return {"name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
            "browser_download_url": f"https://example.test/{name}"}


RELEASES = [
    {"tag_name": "v1.2", "assets": [asset("Chess-Windows.zip", GOOD), asset("Chess-Installer.exe"),
                                    asset("Chess-Android.apk"), asset("notes.txt")]},
    {"tag_name": "v9", "draft": True, "assets": [asset("secret.zip")]},
    {"tag_name": "v1.1", "assets": []},
]


class InstallerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "Chess"
        self.app = installer.read_releases(RELEASES)[0]

    def serve(self, data):
        patch = mock.patch.object(installer, "open_url", lambda url, timeout=0: Answer(data))
        patch.start()
        self.addCleanup(patch.stop)

    def install(self, data=GOOD):
        self.serve(data)
        installer.install(self.app, self.folder, register=False)

    def test_lists_everything_except_itself(self):
        self.serve(json.dumps(RELEASES).encode())
        found = [(d.version, d.name, d.installs) for d in installer.get_downloads()]
        self.assertEqual(found, [
            ("1.2", "Chess for Windows", True), ("1.2", "Chess for Android", False), ("1.2", "notes.txt", False),
            ("1.2", "Source code", False), ("1.1", "Source code", False)])

    def test_bad_answers_are_explained(self):
        for answer in (b"", b"<html>", b'{"message": "x"}', b"[1]", b'[{"x": 1}]'):
            self.serve(answer)
            with self.assertRaises(Problem):
                installer.get_downloads()

    def test_only_safe_addresses(self):
        with self.assertRaises(Problem):
            installer.open_url("http://example.test/")

    def test_installs_and_updates(self):
        self.install()
        self.assertEqual(installer.installed_version(self.folder), "1.2")
        (self.folder / "old file").write_text("x")
        self.install()
        self.assertFalse((self.folder / "old file").exists())
        self.assertEqual([path.name for path in self.folder.parent.iterdir()], ["Chess"])

    def test_damaged_or_wrong_downloads_keep_the_old_version(self):
        self.install()
        for data in (GOOD[:-1], b"x" * len(GOOD)):
            with self.assertRaises(Problem):
                self.install(data)
        wrong = package(**{"other.txt": "x"})
        self.app = installer.read_releases([{"tag_name": "v2", "assets": [asset("Windows.zip", wrong)]}])[0]
        with self.assertRaises(Problem):
            self.install(wrong)
        self.assertEqual(installer.installed_version(self.folder), "1.2")
        self.assertEqual([path.name for path in self.folder.parent.iterdir()], ["Chess"])

    def test_refuses_while_the_game_is_open(self):
        self.install()
        with open(self.folder / "Chess.exe"), self.assertRaises(Problem) as caught:
            self.install()
        self.assertIn("Close it", str(caught.exception))
        self.assertEqual(installer.installed_version(self.folder), "1.2")

    def test_existing_downloads_are_kept(self):
        self.folder.mkdir()
        (self.folder / "a.apk").write_text("x")
        self.assertEqual(installer.free_name(self.folder / "a.apk").name, "a (2).apk")


if __name__ == "__main__":
    unittest.main()
