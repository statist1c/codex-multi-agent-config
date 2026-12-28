#!/usr/bin/env python3
"""Ollama worker bridge for Codex. Stdout carries only UTF-8 MCP frames."""

import json
import os
from pathlib import Path
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import outcomes
import control
import panel
import profiles
import checks
from local import statistics
from worker import Worker, CATEGORIES

INFO = {"name": "ollama-bridge", "version": control.VERSIONS["bridge"]}
MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
DELEGATE = "delegate_ollama_agent"
# Discovery and the tool list depend on this installation's current permissions.
CACHE_HINTS = {"ttlMs": 0, "cacheScope": "private"}


def tool(name, description, properties=None, required=()):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "additionalProperties": False,
                            "properties": properties or {}, "required": list(required)}}


def catalog(worker):
    modes = ["read-only", "workspace-write"] if worker.write else ["read-only"]
    optional = []
    if worker.tools:
        optional.append(tool("inspect_workspace",
            "Local deterministic operations without a model. Use absolute cwd, relative path. "
            "search: literal query. compare: path and other. logs/summary: optional substring query "
            "and integer key=value field. json: dotted field. csv: column. xml: tag. syntax: Python. "
            "git: staged/unstaged checks. tests: Python unittest. profile: explicitly authorized test profile. "
            "smoke: check registration. evidence: pass evidence_id and offset.",
            {"operation": {"type": "string", "enum": checks.OPS},
             "profile": {"type": "string", "enum": list(profiles.PROFILES)},
             "evidence_id": {"type": "string", "maxLength": 32},
             "offset": {"type": "integer", "minimum": 0, "maximum": 100000},
             **{k: {"type": "string", "maxLength": 1024}
                for k in ("cwd", "path", "other", "query", "field")}}, ["operation", "cwd"]))
    return [
        *optional,
        tool(DELEGATE, "Run one local Ollama task. Pass a self-contained task and a "
             "directory inside an approved workspace. Omit model, context and reasoning for defaults. "
             "Auto or Local-First: source_files supplies up to 6 short relative text files, [] for self-contained. "
             "This is read-only without shell access. Omit for exploration or edits. "
             "Use verify=syntax with a relative Python target or exact with the expected text. "
             "Check the returned report.",
             {"task": {"type": "string", "minLength": 1, "maxLength": 65536},
              "cwd": {"type": "string"}, "model": {"type": "string", "default": worker.model},
              "sandbox": {"type": "string", "enum": modes, "default": "read-only"},
              "source_files": {"type":"array","items":{"type":"string","maxLength":240},"minItems":0,"maxItems":6},
              "expected_files": {"type": "array", "items": {"type": "string", "maxLength": 240},
                                 "minItems": 1, "maxItems": 64},
              "category": {"type": "string", "enum": CATEGORIES},
              "reasoning": {"type": "string", "enum": ["low", "medium", "high"]},
              "context": {"type": "integer", "minimum": 2048, "maximum": 131072},
              "corrections": {"type": "integer", "minimum": 0, "maximum": worker.corrections},
              **({"session": {"type": "string", "maxLength": 48}} if worker.sessions else {}),
              **({"verify": {"type": "string", "enum": ["syntax", "git", "tests", "exact"]},
                  "target": {"type": "string", "maxLength": 1024}} if worker.tools else {}),
              "timeout_sec": {"type": "integer", "minimum": 1, "maximum": worker.timeout}},
             ["task"]),
        tool("list_ollama_models", "List local model tags. Tool support is checked at dispatch."),
        tool("ollama_health", "Check Codex, local model, hardware and Ollama residency."),
        tool("worker_status", "Show in-flight request IDs and install totals. Use view=summary for concise totals.",
             {"view": {"type": "string", "enum": ["summary", "full"]}}),
        tool("cancel_worker", "Cancel a local worker on this connection.",
             {"request_id": {"type": ["integer", "string"]}}, ["request_id"]),
        tool("record_cloud_escalation", "Count a manual escalation. Sends no task to the cloud."),
    ]


def tool_result(data, failed=False):
    return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False,separators=(",",":"))}],
            "structuredContent": data, "isError": failed}


def valid(spec, value):
    if spec["type"] == "array":
        return (isinstance(value, list) and spec["minItems"] <= len(value) <= spec["maxItems"]
                and all(valid(spec["items"], item) for item in value))
    if spec["type"] == "integer":
        return type(value) is int and spec["minimum"] <= value <= spec["maximum"]
    return (isinstance(value, str) and len(value) <= spec.get("maxLength", 65536)
            and ("enum" not in spec or value in spec["enum"]))


class Server:
    def __init__(self, worker, controller=None):
        self.controller = controller
        self.worker = worker
        self.tools = {spec["name"]: spec for spec in catalog(worker)}
        if controller:
            # Stable schemas across live permission changes. Dispatch checks every grant.
            import copy
            schema = copy.copy(worker)
            schema.write = schema.tools = schema.sessions = True
            schema.corrections = 2
            schema.timeout = 3600
            optional = {"cwd": {"type": "string", "maxLength": 1024}}
            dashboard = tool("open_accelerator_dashboard", "Render local controls. Pass current absolute cwd.", optional)
            dashboard["_meta"] = {"ui": {"resourceUri": panel.RESOURCE["uri"]}}
            action = tool("accelerator_panel_action", "Interactive panel only. Changes require desktop confirmation.",
                          {**optional, "request": {"type": "string", "maxLength": 16384}}, ["request"])
            action["_meta"] = {"ui": {"visibility": ["app"]}}
            status = tool("get_accelerator_status", "Check local availability and policy. Pass absolute cwd.", optional)
            status["annotations"] = {"readOnlyHint": True}
            launch = tool("open_local_panel", "Open a private local browser panel on user request.", optional)
            route = tool("recommend_route", "Advisory route for an enabled project. Never changes permissions.",
                         {**optional, "category":{"type":"string","enum":CATEGORIES},
                          "reasoning":{"type":"string","enum":["low","medium","high"]},
                          "context":{"type":"integer","minimum":2048,"maximum":131072},
                          "complexity":{"type":"string","enum":["exact","routine","critical"]},
                          "override":{"type":"string","enum":["auto","primary","local"]}},
                         ["cwd","category","complexity"])
            feedback = tool("record_local_outcome", "Record one reviewed result and optionally a separate escalation.",
                          {**optional, "delegation_id":{"type":"string","maxLength":32},
                           "outcome":{"type":"string","enum":["accepted","corrected","rejected","escalated"]},
                           "reason":{"type":"string","enum":outcomes.REASONS}},
                          ["cwd","delegation_id","outcome"])
            self.tools = {spec["name"]: spec for spec in (*catalog(schema), dashboard, action, status, launch, route, feedback)}
        self.lock = threading.RLock()
        self.pending = {}
        self.silent = set()
        self.legacy = None

    def send(self, key, result=None, error=None, modern=False):
        frame = {"jsonrpc": "2.0", "id": key}
        if error:
            frame["error"] = error
        else:
            if modern:
                result["resultType"] = "complete"
            frame["result"] = result
        with self.lock:
            print(json.dumps(frame, ensure_ascii=False, separators=(",", ":")), flush=True)

    def error(self, key, code, message, **extra):
        self.send(key, error={"code": code, "message": message, **extra})

    def cancel(self, key, silent=False):
        with self.lock:
            entry = self.pending.get(key)
            if not entry or (not silent and entry[2] not in (DELEGATE, "inspect_workspace")):
                return False
            if silent:
                self.silent.add(key)
            entry[0].set()
            return True

    def call(self, name, args, stop):
        worker = self.worker
        if self.controller:
            ctl = self.controller
            cwd = args.get("cwd")
            if name == "get_accelerator_status":
                return tool_result(ctl.status(cwd))
            if name == "open_local_panel":
                panel.browser(ctl, cwd)
                return tool_result({"opened": True, "expires_minutes": 30})
            if name in ("open_accelerator_dashboard", "accelerator_panel_action"):
                request = json.loads(args.get("request", "{}"))
                if name=="open_accelerator_dashboard" and request:
                    raise ValueError("Dashboard opens read-only")
                view = ctl.perform(request, cwd, embedded=True)
                view["ui"]=ctl.ui_key
                result = tool_result({"online": bool(view.get("version")), "panel": "Local Accelerator"})
                result["_meta"] = {"dashboard": view}
                return result
            worker = ctl.worker()[0]
            worker.evidence, worker.lock = self.worker.evidence, self.worker.lock
            if name in ("inspect_workspace", DELEGATE, "recommend_route", "record_local_outcome"):
                worker.current()
                if not cwd or not Path(cwd).is_absolute():
                    raise ValueError("Provide the approved absolute cwd")
                if args.get("sandbox") == "workspace-write" and not args.get("expected_files"):
                    raise ValueError("List every expected file for a local edit")
                worker = worker.for_request(args)
                if name == "recommend_route":
                    advice=outcomes.guidance(worker,args["category"],args["complexity"],args.get("context"),
                                             args.get("reasoning"),args.get("override","auto"))
                    outcomes.notice(worker.state,"Advice",project=worker.project,category=args["category"],
                                    recommendation=advice["recommendation"])
                    return tool_result(advice)
                if name == "record_local_outcome":
                    return tool_result(outcomes.feedback(worker.state, worker.project, args["delegation_id"],
                                                        args["outcome"], args.get("reason","unknown")))
                if (args.get("operation") == "tests" or args.get("verify") == "tests") and (
                        "unittest" not in worker.profiles.get(str(Path(cwd)), [])):
                    raise ValueError("Approve unittest for this exact project root first")
        if name == "inspect_workspace":
            data = worker.inspect(args, stop)
            return tool_result(data, data.get("passed") is False)
        if name == DELEGATE:
            data = worker.execute(args, stop)
            if worker.values.get("mode") in ("auto","local-first") and data["status"] in ("success","verified"):
                # The full measurements remain in local statistics. Keep exceptions and file evidence intact.
                data["metrics"]={k:v for k,v in data["metrics"].items() if k in (
                    "route","device","seconds","verified","verification","context","reasoning","retries",
                    "input_tokens","output_tokens","cached_input_tokens","cache_hit","tests","statistics_error")}
            # A worker can recover after a shell error. Preserve the final report and
            # flag it for review without suggesting an automatic retry of edits.
            return tool_result(data, data["status"] not in ("success", "needs_review", "verified", "partial"))
        if name == "list_ollama_models":
            return tool_result({"models": worker.api.models()})
        if name == "ollama_health":
            return tool_result(worker.health())
        if name == "cancel_worker":
            return tool_result({"cancel_requested": self.cancel(args["request_id"])})
        if name == "record_cloud_escalation":
            statistics(self.worker.state, "cloud_escalation", {})
            return tool_result({"recorded": True})
        with self.lock:
            running = [{"request_id": k, "seconds": round(time.monotonic() - started, 2)}
                       for k, (_, started, method) in self.pending.items() if method in (DELEGATE, "inspect_workspace")]
        totals = statistics(self.worker.state)
        if args.get("view") == "summary":
            totals = {k: totals[k] for k in ("delegations", "summary") if k in totals}
        return tool_result({"running": running, "statistics": totals})

    def dispatch(self, key, name, args, modern, stop):
        try:
            if name in ("inspect_workspace", DELEGATE):
                from runtime import worker_slot
                with worker_slot(self.worker.state, 8, False, prefix="task"):
                    result = self.call(name, args, stop)
            else:
                result = self.call(name, args, stop)
        except (InterruptedError, TimeoutError):
            result = tool_result({"error": "Operation cancelled or timed out"}, True)
        except ValueError as exc:
            result = tool_result({"error": str(exc)}, True)
        except Exception:
            result = tool_result({"error": "Local service failure. Run diagnostics."}, True)
        with self.lock:
            del self.pending[key]
            if key in self.silent:
                self.silent.discard(key)
            else:
                self.send(key, result, modern=modern)

    def handle(self, msg):
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return self.error(None, -32600, "Invalid request")
        key, method, params = msg.get("id"), msg.get("method"), msg.get("params", {})
        if "id" not in msg:
            if method == "notifications/cancelled" and isinstance(params, dict):
                target = params.get("requestId")
                if type(target) in (str, int):
                    self.cancel(target, silent=True)
            return
        if type(key) not in (int, str) or not isinstance(method, str):
            return self.error(None, -32600, "Invalid request")
        if not isinstance(params, dict) or not isinstance(params.get("_meta", {}), dict):
            return self.error(key, -32602, "Invalid params")
        version = params.get("_meta", {}).get(VERSION_KEY)
        modern = version == MODERN
        if version is not None and not modern:
            return self.error(key, -32022, "Unsupported protocol version",
                              data={"requested": version, "supported": [MODERN, *LEGACY]})
        if method == "initialize":
            requested = params.get("protocolVersion")
            self.legacy = requested if requested in LEGACY else LEGACY[0]
            return self.send(key, {"protocolVersion": self.legacy, "serverInfo": INFO,
                                   "capabilities": {"tools": {}, "resources": {}}})
        if method == "server/discover":
            return self.send(key, {**CACHE_HINTS, "supportedVersions": [MODERN, *LEGACY],
                                   "_meta": {"io.modelcontextprotocol/serverInfo": INFO},
                                   "capabilities": {"tools": {}, "resources": {}}}, modern=True)
        if method == "ping":
            return self.send(key, {}, modern=modern)
        if not modern and not self.legacy:
            return self.error(key, -32600, "Initialize or supply protocol version")
        if method == "resources/list":
            return self.send(key, {"resources": [panel.RESOURCE]}, modern=modern)
        if method == "resources/templates/list":
            return self.send(key, {"resourceTemplates": []}, modern=modern)
        if method == "resources/read":
            if params.get("uri") != panel.RESOURCE["uri"]:
                return self.error(key, -32002, "Unknown resource")
            return self.send(key, {"contents": [{**panel.RESOURCE, "text": panel.html()}]}, modern=modern)
        if method == "tools/list":
            listing = {"tools": list(self.tools.values())}
            if modern:
                listing.update(CACHE_HINTS)
            return self.send(key, listing, modern=modern)
        if method != "tools/call":
            return self.error(key, -32601, "Method not found")
        name, args = params.get("name"), params.get("arguments", {})
        if not isinstance(name, str) or name not in self.tools or not isinstance(args, dict):
            return self.error(key, -32602, "Invalid tool or arguments")
        schema = self.tools[name]["inputSchema"]
        if (args.keys() - schema["properties"].keys() or set(schema["required"]) - args.keys()
                or any(type(v) not in (int, str) if k == "request_id" else
                       not valid(schema["properties"][k], v) for k, v in args.items())):
            return self.error(key, -32602, "Invalid arguments")
        with self.lock:
            if key in self.pending:
                return self.error(key, -32600, "Duplicate request ID")
            if len(self.pending) >= self.worker.limit + 8:
                return self.send(key, tool_result({"error": "Busy"}, True), modern=modern)
            stop = threading.Event()
            self.pending[key] = (stop, time.monotonic(), name)
            threading.Thread(target=self.dispatch, args=(key, name, args, modern, stop)).start()

    def serve(self):
        try:
            for line in sys.stdin.buffer:
                try:
                    self.handle(json.loads(line.decode("utf-8")))
                except (ValueError, RecursionError):
                    self.error(None, -32700, "Parse error")
        finally:
            with self.lock:
                self.silent.update(self.pending)
                for stop, _, _ in self.pending.values():
                    stop.set()


if __name__ == "__main__":
    if os.getenv("OLLAMA_BRIDGE_WORKER"):
        sys.exit("Nested delegation disabled")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    plugin = sys.argv[1:] == ["--plugin"]
    state = control.safe_dir(HERE)
    controller = panel.Panel(state, plugin)
    Server(controller.worker()[0], controller).serve()
