import json
import os
from pathlib import Path
import sys
import subprocess
import threading
import unittest
from unittest.mock import patch

import manage
from test_bridge import Base
from worker import Worker, command, workspace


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
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(manage.ROOT / "manage.py"), "rollback",
             "--home", str(self.state.parent)], capture_output=True, check=True, timeout=30)
        self.assertIn(str(self.state.parent), result.stdout.decode("utf-8"))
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


class Deterministic(Base):
    def setUp(self):
        super().setUp()
        self.worker = Worker(self.state, dict(self.settings, tools=True))
        self.stop = threading.Event()

    def inspect(self, operation, **args):
        return self.worker.inspect(dict(operation=operation, cwd=str(self.cwd), **args), self.stop)

    def test_log_fixture_and_search(self):
        import workloads
        content = workloads.CASES["logs"][0].split("\n", 1)[1]
        (self.cwd / "large.log").write_text(content)
        result = self.inspect("logs", path="large.log", field="ms", query="level=ERROR")
        self.assertEqual([result[k] for k in ("matches", "total", "first_line", "last_line")],
                         workloads.CASES["logs"][1])
        self.assertEqual(self.inspect("summary", path="large.log")["lines"], 120)
        self.assertTrue(self.inspect("search", query="level=")["truncated"])
        self.assertFalse(workloads.correct("android", "[1,0,1]"))
        self.stop.set()
        with self.assertRaises(InterruptedError):
            self.inspect("summary", path="large.log")

    def test_extract_and_compare(self):
        for op, text, field in (("xml", "<x><key>47</key></x>", "key"),
                                ("json", '{"a":[47]}', "a.0"), ("csv", "x,key\n1,47", "key")):
            (self.cwd / op).write_text(text)
            self.assertEqual(self.inspect(op, path=op, field=field)["sample"], ["47"])
        self.assertFalse(self.inspect("compare", path="xml", other="json")["equal"])
        self.assertTrue(self.inspect("compare", path="csv", other="csv")["equal"])
        (self.cwd / "xml").write_text("<!DOCTYPE x><x/>")
        with self.assertRaises(ValueError):
            self.inspect("xml", path="xml")

    def test_syntax_and_paths(self):
        file = self.cwd / "code.py"
        file.write_text("raise RuntimeError('must never execute')")
        self.assertTrue(self.inspect("syntax", path="code.py")["passed"])
        file.write_text("x = ")
        self.assertFalse(self.inspect("syntax", path="code.py")["passed"])
        secret = self.root / "private"
        secret.write_text("secret")
        os.link(secret, self.cwd / "alias")
        for path in ("../private", str(secret), "alias", ".env", ".git/config", "auth.json"):
            with self.assertRaises(ValueError):
                self.inspect("summary", path=path)
        with patch("checks.run_tree", return_value=1) as run:
            self.assertFalse(self.inspect("tests")["passed"])
            cmd = run.call_args.args[0]
            self.assertIn(":read-only", cmd)
            self.assertIn("sandbox", cmd)

    def test_disabled_and_schema(self):
        from ollama_bridge import Server, valid
        disabled = Worker(self.state, self.settings)
        self.assertNotIn("inspect_workspace", Server(disabled).tools)
        with self.assertRaises(ValueError):
            disabled.inspect({"operation": "tests"}, self.stop)
        schema = Server(self.worker).tools["delegate_ollama_agent"]["inputSchema"]["properties"]
        for key, value in [("reasoning", "max"), ("context", True), ("context", 512),
                           ("corrections", 1), ("category", "free text")]:
            self.assertFalse(valid(schema[key], value))


class Adaptive(Base):
    def setUp(self):
        super().setUp()
        self.mock = self.mock_server()
        self.worker = Worker(self.state, dict(self.settings, allow_write=True, sessions=True,
                                               tools=True, corrections=1))
        self.turn = self.enterContext(patch.object(self.worker, "turn", return_value=("7", {})))
        self.enterContext(patch("worker.hardware", return_value={}))
        self.stop = threading.Event()

    def go(self, **args):
        return self.worker.execute({"task": "count", **args}, self.stop)

    def test_reasoning_and_capacity(self):
        self.mock.details["serving_context_length"] = 16384
        self.mock.details["thinking"] = {"values": ["medium", "low"]}
        self.assertEqual(self.go(reasoning="high")["status"], "failed")
        self.assertIn("context_warning", self.go(context=32768)["metrics"])
        with patch.object(self.worker.api, "allocate") as preload:
            self.assertEqual(self.go(context=8192, reasoning="medium")["status"], "success")
            preload.assert_not_called()
        self.turn.assert_called_once()
        self.assertEqual(self.turn.call_args.args[3:5], (8192, "medium"))
        self.assertIn('model_reasoning_effort="high"', command(
                          "codex", "gpt-oss:20b", 8192, "read-only", "out", "elevated", "high"))

    def test_load_and_context_warnings(self):
        with patch.object(self.worker.api, "residency", side_effect=[
                {"resident": False}, {"loaded_context": 16384}, {"loaded_context": 8192}]):
            result = self.go()
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["metrics"]["load_ms"], 10)
            self.assertEqual(self.mock.calls[-1][1]["keep_alive"], "300s")
        with patch("worker.hardware", return_value={"ram_free_mib": 512}):
            self.assertEqual(self.go()["status"], "failed")
        self.turn.assert_called_once()

    def test_correction_and_verification(self):
        from local import statistics
        self.turn.side_effect = [("8", {"output_tokens": 2}), ("7", {"output_tokens": 3})]
        result = self.go(verify="exact", target="7", category="logs")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["metrics"]["output_tokens"], 5)
        self.assertEqual(result["metrics"]["retries"], 1)
        self.assertEqual(statistics(self.state)["by_category"]["logs"]["checks_passed"], 1)
        self.turn.side_effect = None
        self.assertEqual(self.go(verify="exact", target="6")["status"], "escalate")
        self.assertEqual(self.turn.call_count, 4)

    def test_never_retry_writes(self):
        args = dict(cwd=str(self.cwd), sandbox="workspace-write", verify="exact", target="9")
        self.assertEqual(self.go(**args)["status"], "needs_review")
        self.assertEqual(self.go(**args, session="demo")["status"], "failed")
        self.turn.assert_called_once()

    def test_session_scope_and_invalidation(self):
        self.go()
        self.assertFalse((self.state / "evidence.sqlite3").exists())
        self.go(session="demo")
        self.assertTrue(self.go(session="demo")["metrics"]["cache_hit"])
        (self.cwd / ".git").mkdir()
        (self.cwd / ".git/HEAD").write_text("new")
        self.assertFalse(self.go(session="demo")["metrics"]["cache_hit"])
        (self.cwd / "a.txt").write_text("new")
        self.assertFalse(self.go(session="demo")["metrics"]["cache_hit"])
        other = self.root / "second"
        other.mkdir()
        self.worker.projects[other] = False
        self.assertFalse(self.go(cwd=str(other), session="demo")["metrics"]["cache_hit"])
        self.assertEqual(self.turn.call_count, 5)


class Comparison(unittest.TestCase):
    def test_matched_cloud_only_comparison(self):
        import compare
        baseline=dict(compare.template(),everyday=True,acceptance_passed=True,cloud_input_tokens=200,
                      cached_cloud_input_tokens=100,local_input_tokens=0,local_output_tokens=0)
        lane=dict(baseline,cloud_input_tokens=276,cached_cloud_input_tokens=200,completed_inference=8,local_input_tokens=20)
        def result():
            return compare.compare(dict(astra=baseline,smart=lane))["smart"]
        self.assertIsNone(result()["uncached_cloud_input_reduction_percent"])
        lane["matched_cloud_only"]=True
        self.assertEqual(result()["notice"],"Accelerator: 24% less uncached cloud input · 8 local tasks completed.")
        lane.update(cloud_input_tokens=312,completed_inference=2)
        self.assertEqual(result()["notice"],"Accelerator: 12% more uncached cloud input · 2 local tasks completed.")
        for invalid in (dict(acceptance_passed=False),dict(cached_cloud_input_tokens=None),
                        dict(cached_cloud_input_tokens=201),dict(cloud_input_tokens=100),dict(local_input_tokens=12)):
            self.assertIsNone(compare.compare(dict(astra={**baseline,**invalid},smart=lane))[
                "smart"]["uncached_cloud_input_reduction_percent"])

    def test_manual_comparison_keeps_missing_usage_unknown(self):
        import compare
        baseline = compare.template()
        hybrid = compare.template()
        hybrid["answers"]["python"] = [-3, 9, 12]
        baseline["seconds"], hybrid["seconds"] = 20, 15
        result = compare.compare({"astra": baseline, "smart": hybrid})
        self.assertEqual(result["smart"]["correct"], 1)
        self.assertEqual(result["astra_minus_smart"]["seconds"], 5)
        self.assertIsNone(result["astra_minus_smart"]["weekly_points"])
        hybrid["meter_isolated_exact_no_reset"] = True
        hybrid["weekly_points"] = -1
        with self.assertRaises(ValueError):
            compare.score(hybrid)

    def test_admission(self):
        from local import pressure
        with self.assertRaises(ValueError):
            pressure({"ram_free_mib": 4096, "vram_free_mib": 4096}, {}, 8192, 13000)
        with self.assertRaises(ValueError):
            pressure({"vram_free_mib": 100}, {}, 8192)
        pressure({"vram_free_mib": 100}, {"resident": True, "loaded_context": 8192}, 8192)

    def test_usage_compaction(self):
        import io
        from worker import usage
        self.assertIn("context_warning", usage(io.BytesIO(b'{"type":"context_compacted"}\n')))


@unittest.skipUnless(os.name == "nt" and os.getenv("TEST_CODEX_CLI") and os.getenv("TEST_WINDOWS_SANDBOX"),
                     "Optional Windows Codex sandbox integration")
class NativeCheck(Base):
    def test_sandbox_blocks_test_writes_and_reports_failure(self):
        import uuid
        # Inherit normal checkout ACLs so the restricted token can read fixtures.
        cwd = Path.cwd() / ("sandbox-check-" + uuid.uuid4().hex)
        cwd.mkdir()
        self.addCleanup(cwd.rmdir)
        self.addCleanup((cwd / "test_failure.py").unlink, missing_ok=True)
        self.addCleanup((cwd / "denied").unlink, missing_ok=True)
        with self.subTest(sandbox="read-only"):
            worker = Worker(self.state, dict(workspace=str(cwd), tools=True, codex=os.environ["TEST_CODEX_CLI"],
                                             windows_sandbox="unelevated"))
            (cwd / "test_failure.py").write_text(
                "import unittest, pathlib\nclass Check(unittest.TestCase):\n"
                " def test_denial(self): pathlib.Path('denied').touch()\n")
            result = worker.inspect({"operation": "tests", "cwd": str(cwd)}, threading.Event())
            self.assertFalse(result["passed"], result)
            self.assertFalse((cwd / "denied").exists())
            self.assertTrue(result["failures"], result)
