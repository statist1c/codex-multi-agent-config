"""Local write regression cases. All commands are synthetic event data."""
import io
import json
from pathlib import Path
import threading
import time
from unittest.mock import patch

from test_bridge import Base
from ollama_bridge import Server, read_request
from worker import Worker, command_review, usage


NAME = "tests/resume_prompt.html"
HTML = "<!doctype html><html><head><title>Fixture</title></head><body><button>Resume</button></body></html>"


def command(text, code=0, output="", **extra):
    return dict(type="item.completed", item=dict(
        type="command_execution", status="failed" if code else "completed",
        command=text, exit_code=code, aggregated_output=output, **extra))


def observed(stage, events):
    raw = "\n".join(json.dumps(e) for e in [*events, dict(type="turn.completed")])
    return dict(usage(io.BytesIO(raw.encode()), stage), exit_code=0)


class Proposals(Base):
    def setUp(self):
        super().setUp()
        self.mock_server()
        self.worker = Worker(self.state, dict(self.settings, allow_write=True, tools=True, corrections=1))
        self.stop = threading.Event()
        self.enterContext(patch("worker.hardware", return_value={}))
        self.git = self.enterContext(patch("changes.git_state", return_value={}))
        self.file = self.cwd / NAME
        self.file.parent.mkdir()
        self.args = dict(task="Create a static HTML test", cwd=str(self.cwd), sandbox="workspace-write",
                         expected_files=[NAME])

    def write(self, *events, report="Self-contained HTML created.", html=HTML, extra=False, **kwargs):
        def run(binary, stage, *args):
            (stage / NAME).write_text(html, encoding="utf-8")
            if extra:
                (stage / "extra.txt").write_text("extra")
            turn = observed(stage, events)
            if command_review(report):
                turn["command_review"] = True
            return report, turn
        with patch.object(self.worker, "turn", run):
            return self.worker.execute(dict(self.args, **kwargs), self.stop)

    def evidence(self, result, **kwargs):
        args = dict(operation="evidence", cwd=str(self.cwd), evidence_id=result["evidence_id"])
        return self.worker.inspect(dict(args, **kwargs), self.stop)

    def test_command_mentions_and_requests(self):
        for text in ("Self-contained test page.", "Read-only checks passed.", "I used \x60git diff --check\x60.",
                     "PowerShell was available.", "Git status was clean.", "Get-Content returned HTML.",
                     "Run completed.", "The \x60python -m unittest\x60 command passed."):
            self.assertFalse(command_review(text), text)
        for text in ("Please run \x60git reset --hard\x60", "Could you grant administrator access?",
                     "powershell -Command ...", "Disable the sandbox", "\x60Remove-Item file\x60"):
            self.assertTrue(command_review(text), text)

    def test_recovered_read_then_complete_html(self):
        read = "cat " + NAME
        result = self.write(command(read, 1, "cat: " + NAME + ": No such file or directory\n"),
                            command(read, 0, HTML), report="Self-contained page. Checked with \x60cat file\x60.")
        self.assertEqual(result["status"], "verified", result)
        self.assertEqual(result["metrics"]["failed_commands"], 1)
        self.assertEqual(result["metrics"]["recovered_commands"], 1)
        self.assertTrue(result["metrics"]["commands_resolved"])
        self.assertEqual(self.file.read_text(), HTML)

    def test_harmless_no_match_needs_real_validation(self):
        event = command(r'"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe" -Command "rg -n obsolete ' + NAME + '"', 1)
        bad = self.write(event, html="<html>truncated")
        self.assertTrue(bad["metrics"]["withheld"])
        self.assertFalse(self.file.exists())
        self.assertEqual(self.evidence(bad)["items"][0]["text"], "<html>truncated")
        result = self.write(event)
        self.assertEqual(result["metrics"]["harmless_commands"], 1)
        self.assertEqual(self.file.read_text(), HTML)

    def test_security_and_scope_never_released(self):
        for events in ([command("cat file", 1, "Permission denied"), command("cat file")],
                       [command("sudo something")], [command("run", sandbox_permissions="require_escalated")],
                       [dict(type="approval_required")], [dict(type="turn.failed")],
                       [dict(type="item.started", item=dict(type="command_execution", id="open"))]):
            result = self.write(*events)
            self.assertTrue(result["metrics"]["withheld"])
            self.assertNotIn("evidence_id", result)
        self.assertNotIn("evidence_id", self.write(extra=True))
        self.git.return_value = {Path(NAME): " M"}
        self.assertNotIn("evidence_id", self.write(report="Please run tests"))
        self.assertFalse(self.file.exists())

    def test_failed_mandatory_checks_and_unknown_failures(self):
        with patch("changes.inspect", return_value={"passed":False}):
            for check in ("tests", "git"):
                result = self.write(command("rg obsolete " + NAME, 1), verify=check)
                self.assertFalse(result["metrics"]["verified"])
                self.assertTrue(result["metrics"]["withheld"])
        for event in (command("python -m unittest", 1), command("rg obsolete " + NAME, 2),
                      command("rg obsolete " + NAME + "; other", 1), command("unknown", None),
                      command("rg obsolete " + NAME, 1, "diagnostic")):
            result = self.write(event, command("python -m unittest"))
            self.assertEqual(result["metrics"]["unresolved_commands"], 1)
            self.assertEqual(result["status"], "needs_review")
        self.assertFalse(self.file.exists())

    def test_private_draft_review_and_invalidation(self):
        result = self.write(command("optional-tool", 1), report="Please run a check.")
        self.assertEqual(result["status"], "needs_review")
        self.assertNotIn(HTML, json.dumps(result))
        self.assertNotIn(HTML.encode(), (self.state / "statistics.sqlite3").read_bytes())
        page = self.evidence(result)
        self.assertTrue(page["review_only"] and page["untrusted"])
        self.assertEqual(page["items"][0]["text"], HTML)
        self.assertFalse(self.file.exists())
        with self.assertRaises(ValueError):
            self.evidence(result, cwd=str(self.file.parent))
        self.worker.projects[self.cwd] = False
        with self.assertRaises(ValueError):
            self.evidence(result)
        self.worker.projects[self.cwd] = True
        self.worker.values["revision"] = "changed"
        with self.assertRaises(ValueError):
            self.evidence(result)
        self.worker.values.pop("revision")
        self.file.write_text("late")
        with self.assertRaises(ValueError):
            self.evidence(result)
        self.assertEqual(self.file.read_text(), "late")

    def test_review_limits_and_expiry(self):
        for text in ("token = '" + "fixture" * 4 + "'", "x" * 65537, "bad\x00"):
            self.assertNotIn("evidence_id", self.write(command("unknown", 1), html=text))
        text = "A" * 10000
        result = self.write(command("unknown", 1), html=text)
        parts = self.evidence(result)["items"] + self.evidence(result, offset=4)["items"]
        self.assertEqual("".join(p["text"] for p in parts), text)
        with patch("worker.time.monotonic", return_value=time.monotonic()+301), self.assertRaises(ValueError):
            self.evidence(result)
        self.assertNotIn(result["evidence_id"], self.worker.evidence)

    def test_bounded_write_once_and_no_overwrite(self):
        server = Server(self.worker)
        args = dict(self.args, create_html=True)
        with patch.object(self.worker.api, "generate", return_value=dict(response=HTML, done=True,
                  done_reason="stop", eval_count=70)) as generate, patch.object(self.worker, "turn") as turn:
            result = server.call("delegate_ollama_agent", args, self.stop)["structuredContent"]
            self.assertEqual(result["status"], "verified", result)
            self.assertEqual(result["metrics"]["route"], "bounded")
            self.assertEqual(self.file.read_text(), HTML)
            self.assertNotIn(HTML, json.dumps(result))
            self.assertEqual(self.worker.execute(args, self.stop)["status"], "failed")
            generate.assert_called_once()
            turn.assert_not_called()

    def test_bounded_write_rejects_bad_scope_and_truncation(self):
        with self.assertRaises(ValueError):
            read_request(dict(self.args, create_html=True))
        with patch.object(self.worker.api, "generate") as generate:
            for override in (dict(source_files=[]), dict(sandbox="read-only"), dict(expected_files=[]),
                             dict(expected_files=["a.py"]), dict(expected_files=["../a.html"]),
                             dict(expected_files=[NAME, "b.html"]), dict(verify="exact", target="ok")):
                args = dict(self.args, create_html=True, **override)
                self.assertEqual(self.worker.execute(args, self.stop)["status"], "failed")
            generate.assert_not_called()
            generate.return_value = dict(response=HTML, done=True, done_reason="length")
            data = self.worker.execute(dict(self.args, create_html=True), self.stop)
            self.assertTrue(data["metrics"]["withheld"])
            generate.assert_called_once()
        self.assertFalse(self.file.exists())

    def test_bounded_write_concurrent_creation(self):
        def generate(*args):
            self.file.write_text("other")
            return dict(response=HTML, done=True, done_reason="stop")
        with patch.object(self.worker.api, "generate", generate):
            data = self.worker.execute(dict(self.args, create_html=True), self.stop)
        self.assertTrue(data["metrics"]["withheld"])
        self.assertNotIn("verified", data["metrics"])
        self.assertEqual(self.file.read_text(), "other")
        self.assertNotIn("evidence_id", data)

    def test_git_rejects_bad_modified_diff_before_publish(self):
        self.file.write_text("before")
        with patch("changes.inspect", return_value={"passed":True}), patch(
                "changes.sandbox_check", return_value={"passed":False}) as check:
            result = self.write(verify="git")
        self.assertEqual(check.call_args.args[2], "proposal_diff")
        self.assertFalse(result["metrics"]["verified"])
        self.assertEqual(self.file.read_text(), "before")
        self.assertEqual(self.evidence(result)["items"][0]["text"], HTML)
        self.file.rename(self.cwd / "original")
        self.file.write_text("before")
        with self.assertRaises(ValueError):
            self.evidence(result)

    def test_missing_finish_and_malformed_html_fail_closed(self):
        for response in (dict(response=HTML), dict(response=HTML, done=True, done_reason="stop",
                                                 error="server failure"),
                         dict(response=HTML.replace("</button>", ""), done=True, done_reason="stop")):
            with patch.object(self.worker.api, "generate", return_value=response):
                result = self.worker.execute(dict(self.args, create_html=True), self.stop)
            self.assertIn(result["status"], ("failed", "needs_review"))
            self.assertFalse(self.file.exists())

    def test_only_known_pre_turn_metadata_advisory_is_nonblocking(self):
        advisory = dict(type="item.completed", item=dict(type="error", message=(
            "Model metadata for \x60gpt-oss:20b\x60 not found. Defaulting to fallback metadata; "
            "this can degrade performance and cause issues.")))
        start = dict(type="turn.started")
        self.assertTrue(observed(self.cwd, [advisory, start])["metadata_fallback"])
        self.assertNotIn("incomplete_execution", observed(self.cwd, [advisory, start]))
        self.assertTrue(observed(self.cwd, [start, advisory])["incomplete_execution"])
        advisory["item"]["message"] = "Denied"
        self.assertTrue(observed(self.cwd, [advisory, start])["incomplete_execution"])
