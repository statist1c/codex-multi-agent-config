import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import tomllib
import unittest
from unittest.mock import patch

import manage
from test_bridge import Base
from worker import environment


class Lifecycle(Base):
    def setUp(self):
        super().setUp()
        self.home = self.state.parent
        self.config = self.home / "config.toml"
        self.agents = self.home / "AGENTS.md"
        self.role = self.home / "agents/explorer.toml"
        self.role.parent.mkdir()
        self.role.write_bytes(b'# my custom role\n')
        self.original = (b'# preserve comments\r\nmodel = "gpt-6.3-astra"\r\n'
                         b'[mcp_servers.other]\r\ncommand = "something"\r\n')
        self.config.write_bytes(self.original)
        self.agents.write_bytes("Потребител".encode())
        (self.home / "auth.json").write_bytes(b"fixture")
        self.addCleanup(self.check_auth)

    def check_auth(self):
        self.assertEqual((self.home / "auth.json").read_bytes(), b"fixture")
        self.assertFalse(list((self.home / manage.ARCHIVE).rglob("auth.json")))
        self.assertEqual(self.role.read_bytes(), b'# my custom role\n')

    def invoke(self, action="install", *args):
        argv = ["manage.py", action, "--workspace", str(self.cwd), "--codex", sys.executable, *args]
        with patch.object(sys, "argv", argv), patch.dict(os.environ, CODEX_HOME=str(self.home)), \
                patch.object(manage, "hardware", return_value={}), contextlib.redirect_stdout(io.StringIO()):
            manage.main()

    def test_merge_backup_idempotence_upgrade_and_rollback(self):
        self.invoke("install", "--dry-run")
        self.assertFalse((self.home / manage.ARCHIVE).exists())
        self.invoke()
        config = tomllib.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(config["model"], "gpt-6.3-astra")
        self.assertEqual(config["mcp_servers"]["other"], {"command": "something"})
        self.assertIn(str(self.state), config["mcp_servers"]["ollama_bridge"]["args"][-1])
        self.assertTrue(self.config.read_bytes().startswith(self.original))
        self.invoke()
        snapshots = list((self.home / manage.ARCHIVE).glob("*Z"))
        self.assertEqual(len(snapshots), 1)
        self.assertEqual((snapshots[0] / "config.toml").read_bytes(), self.original)
        self.invoke("install", "--mode", "hybrid", "--allow-write", "--workers", "2")
        self.assertTrue((self.home / "agents/worker.toml").exists())
        self.assertIn(b"When local fallback is requested", self.agents.read_bytes())
        self.invoke("rollback")
        self.assertFalse((self.home / "agents/worker.toml").exists())
        self.assertIn(b"delegate the objective first", self.agents.read_bytes())
        self.invoke("rollback")
        self.assertEqual(self.config.read_bytes(), self.original)
        self.assertEqual(self.agents.read_bytes(), "Потребител".encode())
        self.assertFalse((self.state / "ollama_bridge.py").exists())

    def test_uninstall_preserves_later_edits(self):
        self.invoke("install", "--mode", "max")
        for path in (self.config, self.agents):
            path.write_bytes(path.read_bytes() + b"\n# my new comments\n")
        with self.assertRaises(ValueError):
            self.invoke("rollback")
        self.invoke("uninstall")
        self.invoke("uninstall")
        self.assertEqual(self.config.read_bytes(), self.original + b"\n# my new comments\n")
        self.assertEqual(self.agents.read_bytes(), "Потребител\n# my new comments\n".encode())
        self.invoke("rollback")
        self.assertIn(b"delegate the objective first", self.agents.read_bytes())

    def test_invalid_config_and_name_collision(self):
        for bad in (b"[typo", b'[mcp_servers."ollama_bridge"]\ncommand="my-app"\n'):
            self.config.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.invoke()
            self.assertEqual(self.config.read_bytes(), bad)
            self.assertFalse((self.state / "settings.json").exists())

    def test_backup_tamper(self):
        self.invoke()
        next((self.home / manage.ARCHIVE).glob("*Z/config.toml")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.invoke("rollback")
        self.assertTrue((self.state / "settings.json").exists())

    def test_failure_during_publish_restores_before_image(self):
        replace = manage.replace

        def fail(path, data):
            if path == self.agents:
                raise PermissionError("test")
            replace(path, data)

        with patch("storage.replace", fail), self.assertRaises(PermissionError):
            self.invoke()
        self.assertEqual(self.config.read_bytes(), self.original)
        self.assertEqual(self.agents.read_bytes(), "Потребител".encode())

    def test_installed_server_stdio(self):
        self.mock_server()
        self.invoke("install", "--host", self.settings["host"])
        entry = manage.config(self.config.read_bytes())["mcp_servers"]["ollama_bridge"]
        with subprocess.Popen([entry["command"], *entry["args"]], cwd=self.cwd,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True, encoding="utf-8") as process:
            def request(key, method, params):
                process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": key, "method": method,
                                                 "params": params}) + "\n")
                process.stdin.flush()
                frame = json.loads(process.stdout.readline())
                self.assertEqual(frame["id"], key)
                return frame["result"]

            metadata = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}
            for key, method in enumerate(("server/discover", "tools/list"), start=10):
                frame = request(key, method, metadata)
                self.assertEqual(frame["resultType"], "complete")
                self.assertEqual(frame["cacheScope"], "private")
                self.assertEqual(frame["ttlMs"], 0)
            result = request(1, "initialize", {"protocolVersion": "2025-11-25"})
            self.assertEqual(result["protocolVersion"], "2025-11-25")
            process.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
            listing = request(2, "tools/list", {})
            self.assertNotIn("recommend_route",{t["name"] for t in listing["tools"]})
            hidden={t["name"] for t in listing["tools"]
                    if t.get("_meta",{}).get("ui",{}).get("visibility")==["app"]}
            self.assertEqual({t["name"] for t in listing["tools"]}-hidden,
                             {"local_read","inspect_workspace","delegate_ollama_agent",
                              "open_accelerator_dashboard","open_local_panel"})
            self.assertEqual(result["capabilities"]["extensions"]["openai/settings"]["readTool"],
                             "accelerator_settings_read")
            narrow=next(t for t in listing["tools"] if t["name"]=="local_read")
            self.assertTrue(narrow["annotations"]["readOnlyHint"])
            self.assertNotIn("sandbox", narrow["inputSchema"]["properties"])
            self.assertNotIn("cacheScope", listing)
            models = request(3, "tools/call", {"name": "list_ollama_models"})
            self.assertEqual(models["structuredContent"]["models"], ["gpt-oss:20b"])
            process.stdin.close()
            self.assertEqual(process.wait(5), 0)

    @unittest.skipUnless(os.getenv("TEST_CODEX_CLI"), "Requires the native Codex app-server")
    def test_codex_app_server_can_call_installed_tool(self):
        """Use Codex as the MCP client. No cloud turn or real model is needed."""
        self.mock_server()
        # Isolate this probe from the fixture's placeholder credentials and other server.
        isolated = self.root / "app-server-home"
        with patch.object(self, "home", isolated):
            self.invoke("install", "--host", self.settings["host"])
        child_env = environment(isolated, self.settings["host"])
        child_env.pop("OLLAMA_BRIDGE_WORKER")
        cli = manage.codex_binary(os.environ["TEST_CODEX_CLI"])
        with subprocess.Popen([cli, "app-server", "--stdio"], cwd=self.cwd, env=child_env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, encoding="utf-8") as proc:
            timer = threading.Timer(45, proc.kill)
            timer.start()

            def send(message):
                proc.stdin.write(json.dumps(message) + "\n")
                proc.stdin.flush()

            def request(key, method, **params):
                send({"id": key, "method": method, "params": params})
                for line in proc.stdout:
                    frame = json.loads(line)
                    if "method" in frame and "id" in frame:
                        self.fail("Unexpected app-server approval request")
                    if frame.get("id") == key:
                        self.assertNotIn("error", frame, frame.get("error"))
                        return frame["result"]
                self.fail(f"Codex app-server stopped during {method}")

            try:
                request(1, "initialize", clientInfo={"name": "bridge_test", "version": "1.0"},
                        capabilities={"experimentalApi": True})
                send({"method": "initialized", "params": {}})
                result = request(2, "thread/start", cwd=str(self.cwd), ephemeral=True,
                                 sandbox="read-only", approvalPolicy="never")
                thread_id = result["thread"]["id"]
                response = request(3, "mcpServer/tool/call", threadId=thread_id,
                                   server="ollama_bridge", tool="list_ollama_models", arguments={})
                self.assertEqual(response["structuredContent"]["models"], ["gpt-oss:20b"])
            finally:
                proc.stdin.close()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                timer.cancel()

    @unittest.skipUnless(os.name == "nt", "Windows junctions")
    def test_junction_escape(self):
        junction = self.cwd / "linked"
        result = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                                 "New-Item -ItemType Junction -Path linked -Target ../home | Out-Null"],
                                cwd=self.cwd, capture_output=True)
        if result.returncode and b"Access is denied" in result.stderr:
            self.skipTest("Junction creation denied by sandbox")
        result.check_returncode()
        self.assertTrue(junction.exists())
        with self.assertRaises(ValueError):
            manage.workspace(self.cwd, "linked")

    def test_native_entry_points(self):
        env = dict(os.environ, CODEX_HOME=str(self.home), OLLAMA_BRIDGE_CODEX=sys.executable)
        self.mock_server()
        host = self.settings["host"]
        if os.name == "nt":
            shell = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
            commands = [
                [*shell, "install.ps1", "-Workspace", str(self.cwd), "-DryRun"],
                [*shell, "install.ps1", "-Workspace", str(self.cwd), "-OllamaHost", host],
                [*shell, "diagnostics.ps1"], [*shell, "benchmark.ps1", "-Contexts", "8192"],
                [*shell, "uninstall.ps1"], [*shell, "rollback.ps1"],
            ]
        else:
            commands = [["bash", "install.sh", "--workspace", str(self.cwd), "--host", host],
                        [sys.executable, "manage.py", "uninstall"],
                        [sys.executable, "manage.py", "rollback"]]
        for cmd in commands:
            result = subprocess.run(cmd, env=env, cwd=manage.ROOT, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
        self.assertTrue((self.state / "settings.json").exists())
