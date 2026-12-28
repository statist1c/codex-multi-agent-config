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

    def edit(self, action, scope=None, **options):
        def run(binary, stage, *args):
            self.assertNotEqual(stage, self.cwd)
            action(stage)
            return "proposal", {}
        args = dict(task="apply", cwd=str(self.cwd), sandbox="workspace-write", **options)
        if scope is not None:
            args["expected_files"] = scope
        with patch.object(self.worker, "turn", run):
            return self.worker.execute(args, threading.Event())

    def test_literal_newlines_withheld_before_syntax_publication(self):
        result = self.edit(lambda stage: (stage / "bad.py").write_text(r"def f():\n return 1"),
                           ["bad.py"], verify="syntax", target="bad.py")
        self.assertFalse((self.cwd / "bad.py").exists())
        self.assertTrue(result["metrics"]["withheld"])
        self.assertFalse(result["metrics"]["verified"])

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


class ReleaseSafety(Base):
    def test_profile_authorization(self):
        import profiles
        from checks import sandbox_check
        worker = Worker(self.state, dict(self.settings, tools=True, profiles={str(self.cwd): ["pytest","cargo"]}))
        args = dict(cwd=str(self.cwd), operation="profile")
        with self.assertRaises(ValueError):
            worker.inspect(dict(args, profile="npm"), threading.Event())
        with self.assertRaises(ValueError):
            worker.inspect(dict(args, profile="cargo"), threading.Event())
        with patch("checks.run_tree", return_value=0) as runner:
            worker.inspect(dict(args, profile="pytest"), threading.Event())
            self.assertIn(":read-only", runner.call_args.args[0])
            self.assertIn("pytest", runner.call_args.args[0])
        self.assertEqual(profiles.totals("Ran 4 tests in 0s\nFAILED (errors=1, skipped=1)"),
                         dict(passed=2, failed=1, skipped=1))
        self.assertEqual(manage.statistics(self.state)["summary"]["operations"], {"profile": 3})
        with self.assertRaises(ValueError):
            profiles.command("shell", self.cwd, {})

    def test_protected_directories_and_links(self):
        worker = Worker(self.state, dict(self.settings, tools=True))
        dotgit = self.cwd / ".git"
        dotgit.mkdir()
        with self.assertRaises(ValueError):
            worker.directory(dict(cwd=str(dotgit)))
        with self.assertRaises(ValueError):
            Worker(self.state, {"workspace":str(dotgit)})
        first = self.root / "file"
        first.touch()
        linked = self.state / "settings.json"
        os.link(first, linked)
        with self.assertRaises(ValueError):
            manage.read(linked)

    def test_profile_migration_with_dirty_user_config(self):
        import tomllib
        home = self.state.parent
        config = home / "config.toml"
        initial = b'model="custom"\nmodel_reasoning_effort="high"\n[mcp_servers.user]\ncommand="keep"\n'
        config.write_bytes(initial)
        (home / "auth.json").write_bytes(b"untouched")
        (home / "AGENTS.md").write_bytes(b"local rules")
        other = self.root / "Second"
        other.mkdir()
        def install(*extra):
            with patch.object(sys, "argv", ["manage.py","install","--home",str(home),"--codex",sys.executable,*extra]), \
                    patch("builtins.print"):
                manage.main()
        install("--workspace",str(self.cwd),"--allow-write")
        install("--add-workspace",str(other))
        manage.statistics(self.state, "success", {"seconds": 1})
        # Emulate an older, integrity-tracked installation without the new modules.
        owner = json.loads((home / manage.OWNER).read_bytes())
        for module in ("profiles.py", "changes.py"):
            (self.state / module).unlink()
            owner["owned"].pop(manage.STATE + "/" + module)
        path = self.state / "settings.json"
        settings = json.loads(path.read_bytes())
        settings.pop("profiles")
        path.write_bytes(manage.encode(settings))
        owner["owned"]["ollama-bridge/settings.json"] = manage.digest(path.read_bytes())
        (home / manage.OWNER).write_bytes(manage.encode(owner))
        install("--profiles","unittest","--production")
        plan = list((home / manage.ARCHIVE).glob("*Z"))
        install()
        self.assertEqual(plan, list((home / manage.ARCHIVE).glob("*Z")))
        new = json.loads(path.read_bytes())
        self.assertEqual((new["context"],new["corrections"],new["tools"],new["sessions"]), (32768,1,True,False))
        self.assertEqual(new["profiles"], {str(self.cwd): ["unittest"]})
        self.assertTrue(new["allow_write"])
        self.assertFalse(new["additional"][0]["write"])
        self.assertEqual(manage.statistics(self.state)["delegations"],1)
        self.assertEqual((home / "auth.json").read_bytes(), b"untouched")
        self.assertTrue((home / "AGENTS.md").read_bytes().startswith(b"local rules"))
        self.assertTrue(config.read_bytes().startswith(initial))
        self.assertIn("user", tomllib.loads(config.read_text(encoding="utf-8"))["mcp_servers"])

    def test_no_assumed_allowance(self):
        import compare
        lane = dict(compare.template(), everyday=True, weekly_points=9, seconds=100)
        self.assertIsNone(compare.score(lane)["weekly_points"])
        lane["meter_isolated_exact_no_reset"] = True
        self.assertEqual(compare.score(lane)["weekly_points"],9)

    def test_allocator_requires_all_slots(self):
        from runtime import worker_slot
        with worker_slot(self.state, 2, False) as held:
            with worker_slot(self.state, 2, False):
                with self.assertRaises(ValueError):
                    with worker_slot(self.state, 2, True, held):
                        self.fail()


@unittest.skipUnless(os.name == "nt" and os.getenv("TEST_CODEX_CLI") and os.getenv("TEST_WINDOWS_SANDBOX"),
                     "Optional Windows CLI and sandbox")
class RealGit(Base):
    def test_unborn_dirty_subdir_and_linked_worktree(self):
        import subprocess
        import uuid
        base = Path.cwd() / ("тест release " + uuid.uuid4().hex)
        base.mkdir()
        self.addCleanup(changes.remove_copy, base)
        repo = base / "repo"
        repo.mkdir()

        def git(*args):
            env = {k: v for k,v in os.environ.items() if not k.startswith("GIT_")}
            env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
            result = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgsign=false", *args], cwd=repo, env=env, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        git("init")
        nested = repo / "sub folder"
        nested.mkdir()
        original = nested / "пример.py"
        original.write_text("a = 1")
        git("add", ".")
        worker = Worker(self.state, dict(workspace=str(repo), codex=os.environ["TEST_CODEX_CLI"],
                                         windows_sandbox="unelevated"))
        def state(cwd):
            return changes.git_state(worker, cwd, threading.Event(), time.monotonic()+25)
        self.assertEqual(state(nested), {Path(original.name): "A "})
        git("commit", "-m", "baseline")
        git("worktree", "add", "--detach", str(base / "linked"))
        self.assertEqual(state(base / "linked"), {})
        git("update-index", "--assume-unchanged", "--", str(original))
        self.assertEqual(state(nested)[Path(original.name)], "!!")
        git("update-index", "--no-assume-unchanged", "--", str(original))
        original.write_text("a = 2")
        (nested / "new.txt").touch()
        self.assertEqual(state(nested), {Path("new.txt"): "??", Path(original.name): " M"})

class SandboxPolicy(Base):
    def test_writer_uses_managed_workspace_profile(self):
        import checks
        worker = Worker(self.state, dict(self.settings, windows_sandbox="mxc"))
        with patch("checks.run_tree", return_value=0) as run, patch("profiles.command", return_value=["test"]):
            checks.sandbox_check(worker, self.cwd, "profile", threading.Event(), time.monotonic()+15, "cargo")
            cmd = run.call_args.args[0]
            self.assertIn(":workspace", cmd)
            self.assertIn("--include-managed-config", cmd)
            self.assertIn("sandbox_workspace_write.network_access=false", cmd)

    def test_stale_elevated_setup_stops_inference(self):
        self.mock_server()
        (self.state / "settings.json").write_text(json.dumps(self.settings))
        worker = Worker(self.state, self.settings)
        with patch("worker.WINDOWS", True), patch("checks.sandbox_check", return_value={"passed":False}), \
                patch.object(worker, "turn") as turn:
            result = worker.execute({"task":"test"}, threading.Event())
            self.assertIn("Elevated sandbox unavailable", result["summary"])
            turn.assert_not_called()
