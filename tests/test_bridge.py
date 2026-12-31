import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from unittest.mock import patch

import manage  # Adds the repository's MCP modules to sys.path.
import runtime
from local import DEFAULT_MODEL, Ollama, statistics
from ollama_bridge import MODERN, VERSION_KEY, Server
from worker import Worker, command, environment, sandbox_home, scratch_directory, workspace


class Fixture(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.respond({
            "/api/tags": {"models": [{"name": DEFAULT_MODEL, "digest": getattr(self.server, "digest", "fixture")}, {"name": "other:cloud"}]},
            "/api/ps": {"models": [{"model": DEFAULT_MODEL, "context_length": 16384,
                                    "size_vram": 1000, "size": 1200}]},
        }[self.path])

    def respond(self, value):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(value).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, body, self.headers.get("Authorization")))
        if self.path == "/api/show":
            return self.respond(self.server.details)
        if self.path == "/api/generate":
            return self.respond({"done": True, "eval_count": 24, "eval_duration": 2000000000,
                                 "prompt_eval_count": 12, "load_duration": 10000000})
        if self.path != "/v1/responses":
            return self.send_error(404)
        self.server.started.set()
        if self.server.delay:
            self.server.release.wait(15)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        message = {"type": "message", "id": "m1", "role": "assistant", "status": "completed",
                   "content": [{"type": "output_text", "text": "проверка OK"}]}
        if getattr(self.server, "tool_command", None) and self.server.started_tool is False:
            self.server.started_tool = True
            message = {"type": "function_call", "name": "exec_command",
                       "id": "fc_1", "call_id": "call_1",
                       "arguments": json.dumps({"cmd": self.server.tool_command})}
        events = [
            {"type": "response.created", "response": {"id": "r1"}},
            {"type": "response.output_item.done", "output_index": 0, "item": message},
            {"type": "response.completed", "response": {
                "id": "r1", "status": "completed", "output": [message],
                "usage": {"input_tokens": 20, "output_tokens": 3, "total_tokens": 23}}},
        ]
        for event in events:
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="работа with spaces ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cwd = self.root / "project"
        self.state = self.root / "home" / "ollama-bridge"
        self.cwd.mkdir()
        self.state.mkdir(parents=True)
        self.settings = {"workspace": str(self.cwd), "codex": sys.executable}

    def mock_server(self):
        api = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        api.details = {"model_info": {"general.architecture": "gptoss"}, "capabilities": ["tools"]}
        api.calls, api.delay = [], False
        api.started, api.release = threading.Event(), threading.Event()
        threading.Thread(target=api.serve_forever, kwargs={"poll_interval": .03}, daemon=True).start()
        self.addCleanup(api.server_close)
        self.addCleanup(api.shutdown)
        self.addCleanup(api.release.set)
        self.settings["host"] = f"http://127.0.0.1:{api.server_port}"
        return api


class Safety(Base):
    def test_windows_discovery(self):
        with patch.object(runtime, "WINDOWS", True), patch("os.get_exec_path", return_value=[str(self.cwd)]):
            (self.cwd / "codex.cmd").touch()
            native = self.cwd / "node_modules/@openai/codex/vendor/x86_64-pc-windows-msvc/codex/codex.exe"
            native.parent.mkdir(parents=True)
            native.touch()
            self.assertEqual(runtime.executable("codex"), str(native))
            with self.assertRaises(ValueError):
                runtime.codex_binary(str(self.cwd / "codex.cmd"))
            standalone = self.cwd / "codex.exe"
            standalone.touch(mode=0o755)
            self.assertEqual(runtime.executable("codex"), str(standalone))

    def test_store_discovery(self):
        exe = self.root / "app/resources/codex.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        with patch.object(runtime, "WINDOWS", True), patch("os.get_exec_path", return_value=[]), \
                patch.dict(os.environ, {"SystemRoot": str(self.root)}), \
                patch("subprocess.check_output", return_value=str(self.root).encode()):
            self.assertEqual(runtime.executable("codex"), str(exe))

    def test_boundaries(self):
        self.assertEqual(workspace(str(self.cwd), "."), self.cwd)
        for bad in ("..", str(self.state), self.cwd.anchor):
            with self.assertRaises(ValueError):
                workspace(self.cwd, bad)
        with self.assertRaises(ValueError):
            Worker(self.state, {"workspace": str(self.root)})

    def test_symlink_escape(self):
        try:
            (self.cwd / "link").symlink_to(self.state, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks not available")
        with self.assertRaises(ValueError):
            workspace(self.cwd, "link")

    def test_recursion_and_permissions(self):
        worker = Worker(self.state, self.settings)
        for mode in ("danger-full-access", "workspace-write", "disabled"):
            result = worker.execute({"task": "x", "sandbox": mode}, threading.Event())
            self.assertIn("Sandbox", result["summary"])
        with patch.dict(os.environ, OLLAMA_BRIDGE_WORKER="1"):
            result = worker.execute({"task": "x"}, threading.Event())
            self.assertIn("Nested", result["summary"])
        self.assertEqual(statistics(self.state)["failed"]["count"], 4)

    def test_windows_cleanup_retries_transient_sharing_violation(self):
        locked = PermissionError("test lock")
        locked.winerror = 32
        with patch("worker.tempfile.TemporaryDirectory") as factory, patch("worker.time.sleep"):
            directory = factory.return_value
            directory.name = str(self.root / "scratch")
            directory.cleanup.side_effect = [locked, locked, None]
            with self.assertRaises(TimeoutError), scratch_directory():
                raise TimeoutError("deadline")
            self.assertEqual(directory.cleanup.call_count, 3)
            directory.cleanup.side_effect = PermissionError("permanent failure")
            with self.assertRaises(PermissionError), scratch_directory():
                pass
            self.assertEqual(directory.cleanup.call_count, 4)

    def test_command_error_keeps_report_and_marks_for_review(self):
        worker = Worker(self.state, self.settings)

        def recovered(args, stop, start, metrics):
            metrics["failed_commands"] = 1
            return "Recovered after a failed attempt"

        with patch.object(worker, "_run", recovered):
            result = Server(worker).call("delegate_ollama_agent", {"task": "test"}, threading.Event())
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["status"], "needs_review")
        self.assertEqual(statistics(self.state)["delegations"], 1)

    def test_sandbox_state_is_separate_from_disposable_task_data(self):
        home = sandbox_home(self.state)
        self.assertEqual(home, sandbox_home(self.state))
        self.assertEqual(home.parent, self.state)
        cmd = command("codex", DEFAULT_MODEL, 16384, "read-only", self.cwd / "last", "elevated")
        self.assertIn("sqlite_home=" + json.dumps(str(self.cwd)), cmd)
        self.assertIn("features.plugins=false", cmd)
        self.assertIn("features.hooks=false", cmd)
        for name in ("config.toml", "auth.json", "AGENTS.md"):
            unexpected = home / name
            unexpected.touch()
            with self.assertRaises(ValueError):
                sandbox_home(self.state)
            unexpected.unlink()
        (home / ".ollama-bridge").unlink()
        with self.assertRaises(ValueError):
            sandbox_home(self.state)

    def test_write_needs_explicit_absolute_target(self):
        worker = Worker(self.state, dict(self.settings, allow_write=True))
        for cwd in ("", "."):
            result = worker.execute({"task": "x", "sandbox": "workspace-write", "cwd": cwd},
                                    threading.Event())
            self.assertIn("absolute cwd", result["summary"])

    def test_provider_and_environment(self):
        cmd = command("codex", DEFAULT_MODEL, 16384, "workspace-write", "out", "elevated")
        self.assertIn('model_provider="ollama"', cmd)
        self.assertIn("mcp_servers={}", cmd)
        self.assertIn("model_context_window=16384", cmd)
        self.assertIn('model_reasoning_effort="low"', cmd)
        other = command("codex", "other:4b", 8192, "read-only", "out", "elevated")
        self.assertFalse(any(arg.startswith("model_reasoning_effort=") for arg in other))
        self.assertIn("workspace-write", cmd)
        self.assertNotIn("danger-full-access", cmd)
        with patch.dict(os.environ, OPENAI_API_KEY="secret", HTTPS_PROXY="secret",
                        CODEX_OSS_BASE_URL="secret", CODEX_HOME="secret"):
            env = environment(self.state, "http://127.0.0.1:1234")
            self.assertNotIn("secret", env.values())
            self.assertEqual(env["CODEX_OSS_BASE_URL"], "http://127.0.0.1:1234/v1")
            self.assertEqual(env["OLLAMA_BRIDGE_WORKER"], "1")

    def test_no_remote_or_unsupported(self):
        for bad in ("https://localhost", "http://localhost@evil.com", "0.0.0.0",
                    "http://127.0.0.1:1234/x", "https://ollama.com", "127.0.0.2"):
            with self.assertRaises(ValueError):
                Ollama(bad)
        server = self.mock_server()
        client = Worker(self.state, self.settings).api
        self.assertEqual(client.models(), [DEFAULT_MODEL])
        for bad in ("test:cloud", "gpt-oss", "--help", "missing:1"):
            with self.assertRaises(ValueError):
                client.verify(bad)
        for field in ("remote_host", "remote_model", "capabilities", "model_info"):
            with patch.dict(server.details, {field: "remote" if field.startswith("remote") else []}):
                with self.assertRaises(ValueError):
                    client.verify(DEFAULT_MODEL)

    def test_benchmark(self):
        server = self.mock_server()
        with patch("local.hardware", return_value={}):
            result = Ollama(self.settings["host"]).benchmark(DEFAULT_MODEL, 16384)
        self.assertEqual(result["tokens_per_second"], 12)
        self.assertEqual(result["load_ms"], 10)
        self.assertTrue(result["gpu_offload"])
        self.assertEqual(server.calls[-1][1]["options"]["num_ctx"], 16384)

    def test_changed_install_invalidates_old_server(self):
        path = self.state / "settings.json"
        path.write_text(json.dumps(self.settings), encoding="utf-8")
        worker = Worker(self.state, self.settings)
        path.write_bytes(b"{}")
        response = worker.execute({"task": "test"}, threading.Event())
        self.assertIn("Restart", response["summary"])
        self.assertEqual(statistics(self.state)["delegations"], 1)

    def test_writer_exclusion(self):
        with runtime.worker_slot(self.state, 2, False):
            with runtime.worker_slot(self.state, 2, False):
                with self.assertRaises(ValueError):
                    with runtime.worker_slot(self.state, 2, False):
                        self.fail()
            with self.assertRaises(ValueError):
                with runtime.worker_slot(self.state, 2, True):
                    self.fail()
        with runtime.worker_slot(self.state, 2, True):
            with self.assertRaises(ValueError):
                with runtime.worker_slot(self.state, 2, False):
                    self.fail()

    def test_timeout_and_cancel_kill_grandchildren(self):
        child = "import time,pathlib;time.sleep(1.6);pathlib.Path('leaked').touch()"
        parent = ("import sys,subprocess,time,pathlib;"
                  "subprocess.Popen([sys.executable,'-c',sys.argv[1]]);"
                  "pathlib.Path('started').touch();time.sleep(20)")
        for cancel in (False, True):
            with self.subTest(cancel=cancel):
                stop = threading.Event()
                if cancel:
                    threading.Timer(.7, stop.set).start()
                with self.assertRaises(InterruptedError if cancel else TimeoutError):
                    runtime.run_tree([sys.executable, "-c", parent, child], self.cwd,
                                     os.environ.copy(), "задача", subprocess.DEVNULL,
                                     time.monotonic() + (6 if cancel else .9), stop)
                self.assertTrue((self.cwd / "started").exists())
                (self.cwd / "started").unlink()
        time.sleep(1.9)
        self.assertFalse((self.cwd / "leaked").exists())


class Protocol(Base):
    def test_discovery_legacy_errors_and_escalation(self):
        server = Server(Worker(self.state, self.settings))
        sent = []
        server.send = lambda key, result=None, error=None, **kw: sent.append(result or error)
        for method, params in [
            ("server/discover", {"_meta": {VERSION_KEY: MODERN}}),
            ("initialize", {"protocolVersion": "2025-06-18"}), ("tools/list", {}),
            ("tools/call", {"name": "unknown"}), ("tools/list", {"_meta": {VERSION_KEY: "bad"}})
        ]:
            server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        self.assertIn(MODERN, sent[0]["supportedVersions"])
        self.assertEqual(sent[1]["protocolVersion"], "2025-06-18")
        self.assertEqual(len(sent[2]["tools"]), 6)
        self.assertEqual(sent[3]["code"], -32602)
        self.assertEqual(sent[4]["code"], -32022)
        server.call("record_cloud_escalation", {}, None)
        self.assertEqual(statistics(self.state)["cloud_escalation"]["count"], 1)

    def test_tool_cancel_completes_original_request(self):
        worker = Worker(self.state, self.settings)
        bridge = Server(worker)
        reply = threading.Event()
        frames = []

        def capture(key, result, **kwargs):
            frames.append((key, result["structuredContent"]["status"]))
            reply.set()

        def run(args, stop):
            return {"status": "cancelled" if stop.wait(3) else "timeout"}

        with patch.object(worker, "execute", run), patch.object(bridge, "send", capture):
            bridge.handle({"jsonrpc": "2.0", "method": "tools/call", "id": 6,
                           "params": {"_meta": {VERSION_KEY: MODERN},
                                      "name": "delegate_ollama_agent", "arguments": {"task": "x"}}})
            result = bridge.call("cancel_worker", {"request_id": 6}, None)
            self.assertTrue(result["structuredContent"]["cancel_requested"])
            self.assertTrue(reply.wait(1))
            self.assertEqual(frames, [(6, "cancelled")])

    def test_stdio_cancellation(self):
        worker = Worker(self.state, self.settings)
        bridge = Server(worker)
        done = threading.Event()
        started = threading.Event()

        def run(args, stop):
            started.set()
            stop.wait(3)
            done.set()
            return {"status": "cancelled"}

        with patch.object(worker, "execute", run), patch.object(bridge, "send") as send:
            bridge.handle({"jsonrpc": "2.0", "method": "tools/call", "id": 5,
                           "params": {"_meta": {VERSION_KEY: MODERN},
                                      "name": "delegate_ollama_agent", "arguments": {"task": "x"}}})
            self.assertTrue(started.wait(2))
            status = bridge.call("worker_status", {}, None)["structuredContent"]
            self.assertEqual(status["running"][0]["request_id"], 5)
            bridge.handle({"jsonrpc": "2.0", "method": "notifications/cancelled",
                           "params": {"requestId": 5}})
            self.assertTrue(done.wait(1))
            send.assert_not_called()


@unittest.skipUnless(os.getenv("TEST_CODEX_CLI"), "Set TEST_CODEX_CLI to run real CLI with mock inference")
class DesktopCLI(Base):
    @unittest.skipUnless(os.name == "nt" and os.getenv("TEST_WINDOWS_SANDBOX"),
                         "Requires Windows outside a nested sandbox")
    def test_native_sandbox(self):
        # Private Windows temp directories can block restricted user tokens.
        # Create a disposable directory inheriting the checkout's normal ACL.
        cwd = Path.cwd() / ("тест project " + uuid.uuid4().hex)
        cwd.mkdir()
        self.addCleanup(cwd.rmdir)
        target = cwd / "sentinel.txt"
        self.addCleanup(target.unlink, missing_ok=True)
        other = cwd.parent / ("outside-" + uuid.uuid4().hex)
        self.addCleanup(other.unlink, missing_ok=True)
        server = self.mock_server()
        worker = Worker(self.state, dict(self.settings, workspace=str(cwd), allow_write=True,
                                         codex=os.environ["TEST_CODEX_CLI"],
                                         windows_sandbox="unelevated"))
        for sandbox, path, allowed in (("read-only", target, False),
                                       ("workspace-write", target, True),
                                       ("workspace-write", other, False)):
            with self.subTest(sandbox=sandbox, path=path):
                server.started_tool = False
                # Authorized writes now execute in a disposable copy using relative paths.
                escaped = (path.name if allowed else str(path)).replace("'", "''")
                server.tool_command = f"Set-Content -LiteralPath '{escaped}' -Value test -ErrorAction Stop"
                result = worker.execute({"task": "sandbox fixture", "sandbox": sandbox, "cwd": str(cwd),
                                         "timeout_sec": 25}, threading.Event())
                self.assertEqual(result["status"], "success" if allowed else "needs_review", result)
                self.assertTrue(server.started_tool)
                self.assertEqual(path.exists(), allowed)
                if not allowed:
                    self.assertGreater(result["metrics"].get("failed_commands", 0), 0)

    def test_loopback_responses(self):
        server = self.mock_server()
        self.settings["codex"] = runtime.codex_binary(os.environ["TEST_CODEX_CLI"])
        worker = Worker(self.state, self.settings)
        result = worker.execute({"task": "Здравей", "timeout_sec": 25, "reasoning": "high"}, threading.Event())
        self.assertEqual(result["status"], "success", result)
        self.assertEqual(result["summary"], "проверка OK")
        self.assertEqual(result["metrics"]["input_tokens"], 20)
        route, data, auth = server.calls[-1]
        self.assertEqual(route, "/v1/responses")
        self.assertEqual(data["model"], DEFAULT_MODEL)
        self.assertEqual(data["reasoning"]["effort"], "high")
        self.assertIn("Здравей", json.dumps(data, ensure_ascii=False))
        self.assertIsNone(auth)
        self.assertFalse(any("mcp__" in str(t) or "spawn_agent" in str(t) for t in data["tools"]))
