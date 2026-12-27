import json
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

import manage
import changes
from test_bridge import Base
from worker import Worker


class Publication(Base):
    def setUp(self):
        super().setUp()
        self.mock_server()
        self.worker = Worker(self.state, dict(self.settings, allow_write=True, tools=True))
        self.enterContext(patch("worker.hardware", return_value={}))
        self.git = self.enterContext(patch("changes.git_state", return_value={}))
        self.original = self.cwd / "работа file.py"
        self.original.write_text("a = 1")

    def edit(self, action, scope=None):
        def run(binary, stage, *args):
            self.assertNotEqual(stage, self.cwd)
            action(stage)
            return "proposal", {}
        args = dict(task="apply", cwd=str(self.cwd), sandbox="workspace-write")
        if scope is not None:
            args["expected_files"] = scope
        with patch.object(self.worker, "turn", run):
            return self.worker.execute(args, threading.Event())

    def test_scoped_rename_and_new_file(self):
        def edit(folder):
            (folder / self.original.name).rename(folder / "next.py")
            (folder / "test.py").write_text("ok")
        result = self.edit(edit, [self.original.name, "next.py", "test.py"])
        self.assertIn(["changes.possible_renames", [self.original.name, "next.py"]], result["files"])
        self.assertFalse(self.original.exists())
        self.assertEqual((self.cwd / "next.py").read_text(), "a = 1")
        self.assertNotIn("next.py", json.dumps(result["metrics"]))

    def test_dirty_and_unexpected_edits_never_publish(self):
        for state in (" M", "M ", "MM", "??", "!!", " D", "D "):
            self.git.return_value = {Path(self.original.name): state}
            result = self.edit(lambda stage: (stage / self.original.name).write_text("bad"))
            self.assertTrue(result["metrics"]["withheld"])
            self.assertEqual(self.original.read_text(), "a = 1")
        self.git.return_value = {}
        result = self.edit(lambda stage: (stage / "extra").write_text("x"), ["target"])
        self.assertIn(["unexpected", "extra"], result["files"])
        self.assertFalse((self.cwd / "extra").exists())

    def test_unrelated_dirty_file_and_concurrent_change(self):
        self.git.return_value = {Path("other"): " M"}
        result = self.edit(lambda stage: (stage / self.original.name).write_text("good"))
        self.assertIn(["changes.modified", self.original.name], result["files"])

        def race(stage):
            (stage / self.original.name).write_text("bad")
            self.original.write_text("concurrent")
        result = self.edit(race)
        self.assertTrue(result["metrics"]["withheld"])
        self.assertEqual(self.original.read_text(), "concurrent")

    def test_hardlink_and_scope_traversal(self):
        for path in ("../x", ".git/config", ".env", "x:secret"):
            with self.assertRaises(ValueError):
                changes.relative(path)
        os.link(self.original, self.cwd / "linked")
        self.assertEqual(self.edit(lambda _: None)["status"], "failed")

    def test_nested_git_status_and_unborn_index(self):
        data = "A  nested/работа x\0?? nested/new\0 M nested/old\0".encode()
        parsed = changes.parse_status(data, Path("nested"))
        self.assertEqual(changes.classify(parsed), dict(staged=["работа x"], untracked=["new"],
                                                        unstaged=["old"]))
        with self.assertRaises(ValueError):
            changes.parse_status(data[:-1], Path("nested"))

    def test_selective_evidence(self):
        self.git.return_value = {Path(str(i)): "??" for i in range(30)}
        result = self.edit(lambda stage: (stage / "created").touch())
        args = dict(operation="evidence", cwd=str(self.cwd), evidence_id=result["evidence_id"])
        self.assertEqual(len(result["files"]), 8)
        self.assertEqual(len(self.worker.inspect(args, threading.Event())["items"]), 10)
        other = self.cwd / "other"
        other.mkdir()
        with self.assertRaises(ValueError):
            self.worker.inspect(dict(args, cwd=str(other)), threading.Event())

class Evidence(Base):
    def test_digest_version_and_purge(self):
        import sessions
        api = self.mock_server()
        worker = Worker(self.state, dict(self.settings, sessions=True))
        def hit():
            return worker.execute({"task": "lookup", "session": "x"}, threading.Event())["metrics"]["cache_hit"]
        with patch.object(worker, "turn", return_value=("report", {})), patch("worker.hardware", return_value={}), \
                patch("sessions.cli_version", return_value="1") as version:
            self.assertFalse(hit())
            self.assertTrue(hit())
            api.digest = "replaced"
            self.assertFalse(hit())
            version.return_value = "2"
            self.assertFalse(hit())
            api.details["parameters"] = "temperature 0.1"
            self.assertFalse(hit())
            self.assertEqual(sessions.cache_info(self.state, self.cwd)["entries"], 4)
            self.assertEqual(sessions.cache_info(self.state, self.cwd, True)["entries"], 0)
            self.assertFalse(hit())
            self.assertEqual(sessions.cache_info(self.state, clear=True)["entries"], 0)
            api.digest = None
            self.assertFalse(hit())
            self.assertFalse(hit())
