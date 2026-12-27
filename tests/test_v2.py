import json
import os
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

import manage
from test_bridge import Base
from worker import Worker, workspace


class Projects(Base):
    def install(self, *args):
        with patch.object(sys, "argv", ["manage.py", "install", "--home", str(self.state.parent),
                                       "--codex", sys.executable, *args]), patch("builtins.print"):
            manage.main()
        return Worker(self.state, json.loads((self.state / "settings.json").read_bytes()))

    def test_registry(self):
        second = self.root / "втори"
        second.mkdir()
        self.install("--workspace", str(self.cwd), "--allow-write")
        worker = self.install("--add-workspace", str(second))
        with self.assertRaises(ValueError):
            worker.directory({})
        self.assertEqual(worker.directory({"cwd": str(second)}), second)
        with self.assertRaises(ValueError):
            worker.directory({"cwd": str(second), "sandbox": "workspace-write"})
        self.assertEqual(worker.directory({"cwd": str(self.cwd), "sandbox": "workspace-write"}), self.cwd)
        self.install("--add-workspace", str(second))
        with self.assertRaises(ValueError):
            self.install("--add-workspace", str(self.state))
        child = second / "child"
        child.mkdir()
        with self.assertRaises(ValueError):
            self.install("--add-workspace", str(child))
        changed = self.install("--remove-workspace", str(self.cwd))
        self.assertEqual(changed.root, second)
        self.assertFalse(changed.write)
        with self.assertRaises(ValueError):
            worker.current()
        with self.assertRaises(ValueError):
            self.install("--remove-workspace", str(second))
        with patch.object(sys, "argv", ["manage.py", "rollback", "--home", str(self.state.parent)]):
            manage.main()
        worker.current()

    def test_reject_parent_and_linked_root(self):
        with self.assertRaises(ValueError):
            workspace(self.cwd, "../project")
        link = self.root / "link"
        try:
            link.symlink_to(self.cwd, target_is_directory=True)
        except OSError:
            self.skipTest("symlink permission")
        with self.assertRaises(ValueError):
            self.install("--workspace", str(link))
