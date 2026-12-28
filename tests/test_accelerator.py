"""Contract tests. No downloads, real startup entries or server termination."""
import contextlib
import io
import json
from pathlib import Path
import sys
import threading
import time
from unittest.mock import patch

import manage
import changes
import control
import panel
import service
import shortcuts
from local import statistics
from ollama_bridge import Server
from runtime import worker_slot
from test_bridge import Base


class Accelerator(Base):
    def setUp(self):
        super().setUp()
        self.home = self.state.parent
        self.config = self.home / "config.toml"
        self.config.write_text(f'[plugins."{control.PLUGIN}"]\nenabled = true\n')
        self.controller = panel.Panel(self.state, True)
        self.server = Server(self.controller.worker()[0], self.controller)
        self.stop = threading.Event()
        self.save("add", path=str(self.cwd))

    def save(self, action, **data):
        control.save(self.state, control.load(self.state)[1], action, data)

    def project(self, **kw):
        base = dict(path=str(self.cwd), enabled=True, write=False, overrides={}, profiles=[])
        self.save("project", **{**base, **kw})

    def call(self, name="inspect_workspace", **kw):
        args = {"cwd": str(self.cwd), **kw}
        return self.server.call(name, args, self.stop)["structuredContent"]

    def test_project_switch_and_independent_grants(self):
        other = self.root / "other"
        other.mkdir()
        child = self.cwd / "nested"
        child.mkdir()
        self.save("add", path=str(other))
        self.assertFalse(self.call(operation="smoke")["writable"])
        self.project(enabled=False, write=True)
        for cwd in (self.cwd, child, self.cwd / ".." / "other"):
            with self.assertRaises(ValueError):
                self.call(operation="smoke", cwd=str(cwd))
            with self.assertRaises(ValueError):
                self.call("delegate_ollama_agent", task="blocked", cwd=str(cwd))
        self.assertFalse(self.call(cwd=str(other), operation="smoke")["writable"])
        self.project(write=True)
        self.assertTrue(self.call(operation="smoke")["writable"])
        self.project()
        with self.assertRaises(ValueError):
            self.call("delegate_ollama_agent", sandbox="workspace-write", task="blocked", expected_files=["a"])
        self.save("settings", enabled=False)
        with self.assertRaises(ValueError):
            self.call(operation="smoke", cwd=str(other))
        self.save("settings", enabled=True)
        self.save("remove", path=str(self.cwd))
        with self.assertRaises(ValueError):
            self.call(operation="smoke")

    def test_profiles_context_and_disallowed_state(self):
        self.project(overrides=dict(tools=False, context=8192, mode="max"), profiles=["unittest"])
        with self.assertRaises(ValueError):
            self.call(operation="smoke")
        with self.assertRaises(ValueError):
            self.call("delegate_ollama_agent", context=16384, task="blocked")
        for bad in (dict(overrides={"host": "http://example.org"}), dict(write=1),
                    dict(profiles=["exec"]), dict(overrides=dict(corrections=20))):
            with self.assertRaises(ValueError):
                self.project(**bad)
        with self.assertRaises(ValueError):
            self.call(operation="smoke", cwd=".")
        with self.assertRaises(ValueError):
            self.call(operation="tests", cwd=str(self.root))
        with self.assertRaises(ValueError):
            self.save("settings", codex="other")
        with self.assertRaises(ValueError):
            self.save("add", path=str(self.cwd), write=True)
        with self.assertRaises(ValueError):
            self.save("add", path=str(self.root))
        self.assertEqual(self.controller.worker()[0].profiles[str(self.cwd)], ["unittest"])

    def test_integrity_revocation_and_lost_updates(self):
        worker, revision = self.controller.worker()
        self.save("settings", auto_start=True)
        with self.assertRaises(ValueError):
            control.save(self.state, revision, "settings", dict(auto_start=False))
        with self.assertRaises(ValueError):
            worker.current()
        (self.state / "settings.json").write_text("{}")
        with self.assertRaises(ValueError):
            self.call(operation="smoke")

    def test_lifecycle_and_duplicate_guard(self):
        for config in ("", '[mcp_servers.ollama_bridge]\ncommand="other"\n'):
            self.config.write_text(config)
            with self.assertRaises(ValueError):
                self.call(operation="smoke")

    def test_revoke_before_publication(self):
        self.project(write=True)
        worker = self.controller.worker()[0]

        def draft(stage):
            (stage / "sample").write_text("proposed")
            self.project(write=False)
            return "proposal", {}

        with patch("changes.git_state", return_value=None), self.assertRaises(ValueError):
            changes.propose(worker, self.cwd, ["sample"], draft, self.stop, time.monotonic()+10, {})
        self.assertFalse((self.cwd / "sample").exists())

    def test_withhold_failed_behavior(self):
        self.project(write=True)

        def draft(stage):
            (stage / "sample").write_text("proposed")
            return "bad", {}

        with patch("changes.git_state", return_value=None), patch("changes.inspect", return_value={"passed":False}):
            for check in ("exact", "tests"):
                _, metrics = changes.propose(self.controller.worker()[0], self.cwd, ["sample"], draft,
                    self.stop, time.monotonic()+10, {}, verify=check, target="expected")
                self.assertTrue(metrics["withheld"])
                self.assertFalse((self.cwd / "sample").exists())

    def test_statistics_partition(self):
        statistics(self.state, "verified", dict(seconds=1, project=control.project_id(self.cwd)))
        statistics(self.state, "failed", dict(seconds=5))
        self.assertEqual(panel.usage(self.state, "7")["worker_seconds"], 6)
        self.assertEqual(panel.usage(self.state, "1", control.project_id(self.cwd))["worker_seconds"], 1)

    def test_panel_resource_and_status(self):
        self.server.legacy = "2025-11-25"
        with patch.object(self.server, "send") as send:
            self.server.handle(dict(jsonrpc="2.0", id=1, method="resources/read",
                                    params=dict(uri=panel.RESOURCE["uri"])))
            item = send.call_args.args[1]["contents"][0]
            self.assertEqual(item["mimeType"], "text/html;profile=mcp-app")
            for label in ("Start Server", "Restart Server", "Free GPU Memory", "Save Project", "Run Benchmark"):
                self.assertIn(label, item["text"])
        with patch("service.online", return_value=None):
            self.assertFalse(self.call("get_accelerator_status")["online"])

    def test_busy_operations(self):
        with worker_slot(self.state, 1, False), patch("service.stop") as stop:
            for action in ("stop", "restart", "free", "benchmark"):
                with self.assertRaises(ValueError):
                    service.action(self.controller.worker()[0], action)
            stop.assert_not_called()

    def test_refuse_external_and_stale(self):
        w = self.controller.worker()[0]
        with patch("service.listening", return_value=True):
            with self.assertRaisesRegex(ValueError, "External"):
                service.stop(w)
            with patch("service.online", return_value=None), self.assertRaisesRegex(ValueError, "occupied"):
                service.start(w)
        record = dict(url=w.api.url, pid=111, created=111, exe=sys.executable)
        (self.state/"server.json").write_text(json.dumps(record))
        with patch("service.executable", return_value=sys.executable), patch("service.process") as proc:
            proc.return_value.__enter__.return_value = ((112, Path(sys.executable)), self.fail)
            self.assertIsNone(service.ownership(self.state, w.api, terminate=True))

    def test_auto_pause_and_reuse(self):
        w = self.controller.worker()[0]
        with patch("service.online", return_value=None), patch("service.listening", return_value=False):
            service.stop(w)
            with self.assertRaisesRegex(ValueError, "paused"):
                service.start(w, automatic=True)
        with patch("service.online", return_value="1"), patch("service.subprocess.Popen") as popen:
            service.start(w)
            popen.assert_not_called()
        self.assertFalse((self.state / "paused").exists())

    def test_targeted_unload(self):
        w = self.controller.worker()[0]
        with patch.object(w.api, "verify"), patch.object(w.api, "request") as post, \
                patch.object(w.api, "residency", side_effect=[{"resident":True},{"resident":False}]), \
                patch("service.online", return_value="1"), patch("service.hardware", return_value={}):
            self.assertEqual(service.unload(w)["unloaded"], w.model)
            self.assertEqual(post.call_args.args[1], dict(model=w.model, keep_alive=0, stream=False))

    def test_login_cleanup_refuses_unrelated_links(self):
        link = self.root / "test.lnk"
        link.write_bytes(b"personal")
        with patch("shortcuts.WINDOWS", True), patch("shortcuts.links", return_value={link:"auto"}):
            with self.assertRaises(ValueError):
                shortcuts.update(self.state, True, False)
            self.assertEqual(link.read_bytes(), b"personal")


class Packaging(Base):
    def test_manifest_and_runtime(self):
        p = manage.ROOT / "plugins/codex-local-accelerator"
        market = json.loads((manage.ROOT / ".agents/plugins/marketplace.json").read_bytes())
        spec = json.loads((p/"plugin.json").read_bytes())
        self.assertEqual(market["plugins"][0]["source"]["path"], "./plugins/"+spec["name"])
        self.assertEqual(len(list(p.glob("skills/*/SKILL.md"))), 7)
        self.assertTrue((p/spec["extensions"]["com.openai"]["onboardingSkill"]).is_file())
        self.assertEqual({f.name for f in (manage.ROOT/"bridge").iterdir() if f.is_file()}, set(manage.MODULES))
        mcp = json.loads((p/"mcp.json").read_bytes())["mcpServers"]["ollama_bridge"]
        self.assertEqual(mcp["args"], ["-I","-B","-S","${PLUGIN_ROOT}/bootstrap.py"])
        import runpy
        adapter = runpy.run_path(str(p/"bootstrap.py"))
        cache = self.state.parent / "plugins/cache/statist1c-local" / p.name / spec["version"]
        self.assertEqual(adapter["locate"](cache), self.state)
        with self.assertRaises(ValueError):
            adapter["locate"](p)
        with self.assertRaises(FileNotFoundError):
            adapter["check"](self.state)

    def test_bidirectional_migration(self):
        home = self.state.parent
        auth = home / "auth.json"
        auth.write_bytes(b"preserve")
        config = home / "config.toml"
        initial = 'model="preserve"\n[mcp_servers.other]\ncommand="keep"\n'
        config.write_text(initial)
        (home/"AGENTS.md").write_text("Personal")
        def run(action, *args):
            with patch.object(sys, "argv", ["manage",action,"--home",str(home),*args]), \
                    contextlib.redirect_stdout(io.StringIO()):
                manage.main()
        run("install","--workspace",str(self.cwd),"--codex",sys.executable,"--allow-write","--profiles","unittest")
        # Reproduce CLI insertion *inside* the trailing managed comment.
        config.write_bytes(config.read_bytes().replace(b"# END",
            f'\n[plugins."{control.PLUGIN}"]\nenabled=true\n# END'.encode()))
        original = config.read_bytes()
        run("migrate")
        self.assertTrue(control.registered(self.state, True))
        self.assertEqual((home/"AGENTS.md").read_text(), "Personal")
        self.assertEqual(control.load(self.state)[0]["profiles"][str(self.cwd)], ["unittest"])
        run("rollback")
        self.assertEqual(config.read_bytes(), original)
        run("migrate")
        run("policy", "--policy", "smart")
        self.assertIn("get_accelerator_status", (home/"AGENTS.md").read_text())
        run("policy", "--policy", "off")
        self.assertEqual((home/"AGENTS.md").read_text(), "Personal")
        config.write_text(initial)
        run("install")
        self.assertTrue(control.registered(self.state, False))
        self.assertTrue(control.load(self.state)[0]["allow_write"])
        self.assertEqual(auth.read_bytes(), b"preserve")
