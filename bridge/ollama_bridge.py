#!/usr/bin/env python3
"""Ollama worker bridge for Codex. Stdout carries only UTF-8 MCP frames."""

import hashlib
import secrets
import json
import os
from pathlib import Path
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import native
import reports
import outcomes
import control
import panel
import profiles
import checks
from local import statistics
from worker import Worker, CATEGORIES
from runtime import SlotTimeout, worker_slot

INFO = {"name": "ollama-bridge", "version": control.VERSIONS["bridge"],
        "icons":[{"mimeType":"image/svg+xml","src":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA2NCA2NCI+PHJlY3Qgd2lkdGg9IjY0IiBoZWlnaHQ9IjY0IiByeD0iMTYiIGZpbGw9IiMwODc5NjgiLz48cGF0aCBkPSJNMTIgMThsMTQgMTQtMTQgMTRNMjkgMThsMTQgMTQtMTQgMTQiIHN0cm9rZT0id2hpdGUiIGZpbGw9Im5vbmUiIHN0cm9rZS13aWR0aD0iNiIvPjxwYXRoIHN0cm9rZT0iI2JhZmY4OSIgc3Ryb2tlLXdpZHRoPSI1IiBkPSJNNDAgNDdoMTMiLz48L3N2Zz4="}]}
MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
DELEGATE = "delegate_ollama_agent"
READ = "local_read"
WORK = (DELEGATE, "inspect_workspace", READ)
SEARCH_OPTIONS={"offset":{"type":"integer","minimum":0,"maximum":100000},
                "ignore_case":{"type":"boolean"},"surrounding":{"type":"integer","minimum":0,"maximum":2}}
SAFE_OPS = ("search", "logs", "summary", "compare", "syntax", "json", "csv", "xml", "context")


def read_request(args):
    # This boundary must stay independent of host approval hints and model input.
    if "operation" in args:
        if args["operation"] not in SAFE_OPS or args.keys() - {"cwd","operation","path","other","query","field"} - (
                SEARCH_OPTIONS.keys() if args["operation"]=="search" else set()):
            raise ValueError("Expected one read operation")
        return "inspect_workspace", args
    if not args.get("task") or args.keys() - {"cwd","task","source_files","category"}:
        raise ValueError("Expected a bounded task and optional source_files")
    return DELEGATE, dict(args, source_files=args.get("source_files", []), sandbox="read-only",
                          _retrieve="source_files" not in args)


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
            "Verify locally. Absolute cwd. Use approved tests/profile, git, syntax or exact data checks. "
            "Relative path. Evidence pages use evidence_id and offset.",
            {"operation": {"type": "string", "enum": checks.OPS},
             "profile": {"type": "string", "enum": list(profiles.PROFILES)},
             "evidence_id": {"type": "string", "maxLength": 32},
             **SEARCH_OPTIONS,
             **{k: {"type": "string", "maxLength": 1024}
                for k in ("cwd", "path", "other", "query", "field")}}, ["operation", "cwd"]))
    return [
        *optional,
        tool(DELEGATE, "Delegate a complete sandbox task. Absolute cwd. For edits use workspace-write, exact expected_files and approved verify. Never retry writes.",
             {"task": {"type": "string", "minLength": 1, "maxLength": 65536},
              "cwd": {"type": "string"}, "model": {"type": "string", "default": worker.model},
              "sandbox": {"type": "string", "enum": modes, "default": "read-only"},
              "source_files": {"type":"array","items":{"type":"string","maxLength":240},"minItems":0,"maxItems":checks.MAX_FILES},
              **({"create_html": {"type": "boolean", "description": "Use for one new self-contained HTML file. No shell or project inputs. Structure check only."}}
                 if worker.tools and worker.write else {}),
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
    if not spec:
        return True
    if spec["type"]=="boolean":
        return type(value) is bool
    if spec["type"]=="object":
        fields=spec["properties"]
        return (isinstance(value,dict) and bool(value) and value.keys()<=fields.keys()
                and all(valid(fields[k],v) for k,v in value.items()))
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
            launch = tool("open_local_panel", "Open a private local browser panel on user request.",
                          {**optional,"tab":{"type":"string","enum":list(panel.TABS)}})
            feedback = tool("record_local_outcome", "Optional review or escalation by ID. No automatic acceptance.",
                          {**optional, "delegation_id":{"type":"string","maxLength":32},
                           "outcome":{"type":"string","enum":["accepted","corrected","rejected","escalated"]},
                           "reason":{"type":"string","enum":outcomes.REASONS}},
                          ["cwd","delegation_id","outcome"])
            self.tools = {spec["name"]: spec for spec in (*catalog(schema), dashboard, action, status, launch, feedback)}
            props = self.tools[DELEGATE]["inputSchema"]["properties"]
            safe = tool(READ, "Local analysis without shell. Give objective and absolute cwd for project discovery. "
                        "Optional source_files (up to 16, #L10-L40), [] for self-contained. Or exact operation.",
                        {**SEARCH_OPTIONS,**{k:props[k] for k in ("cwd","task","category","source_files")},
                         **{k:{"type":"string","maxLength":1024} for k in ("path","query","field","other")},
                         "operation":{"type":"string","enum":list(SAFE_OPS)}}, ["cwd"])
            safe["annotations"] = {"readOnlyHint":True,"openWorldHint":False}
            self.tools[READ] = safe
            # Keep app entry points and supported legacy calls without advertising
            # administrative schemas as coding choices on UI-aware hosts.
            for name,entry in self.tools.items():
                if name not in (*WORK,"open_accelerator_dashboard","open_local_panel"):
                    entry.setdefault("_meta",{}).setdefault("ui",{})["visibility"]=["app"]
        self.capabilities={"tools":{},"resources":{}}
        if controller:
            reports.register(self.tools,tool)
        if controller and worker.values.get("native_ui",True):
            native.register(self.tools,tool)
            self.capabilities["extensions"]=native.CAP
        self.lock = threading.RLock()
        self.pending = {}
        self.reviews = {}
        self.silent = set()
        self.legacy = None

    def send(self, key, result=None, error=None, modern=False):
        frame = {"jsonrpc": "2.0", "id": key}
        if error:
            frame["error"] = error
        else:
            if modern:
                result.setdefault("resultType","complete")
            frame["result"] = result
        with self.lock:
            print(json.dumps(frame, ensure_ascii=False, separators=(",", ":")), flush=True)

    def error(self, key, code, message, **extra):
        self.send(key, error={"code": code, "message": message, **extra})

    def cancel(self, key, silent=False):
        with self.lock:
            entry = self.pending.get(key)
            if not entry or (not silent and entry[2] not in WORK):
                return False
            if silent:
                self.silent.add(key)
            entry[0].set()
            return True

    def host_review(self, name, args, modern, params):
        # Only the MCP host supplies protocol-level inputs. Tool arguments and
        # dashboard JSON (including the UI key) never carry a decision.
        caps=params.get("_meta",{}).get("io.modelcontextprotocol/clientCapabilities",{})
        elicitation=caps.get("elicitation") if isinstance(caps,dict) else None
        supported=modern and isinstance(elicitation,dict) and isinstance(elicitation.get("form"),dict)
        resumed="requestState" in params or "inputResponses" in params
        if resumed:
            ticket=params.get("requestState")
            with self.lock:
                saved=self.reviews.pop(ticket,None) if isinstance(ticket,str) else None
            if not supported or not saved or saved[0]<=time.monotonic():
                raise ValueError("Review expired. Request the change again.")
            responses=params.get("inputResponses")
            decision=responses.get("review") if isinstance(responses,dict) else None
            if (not isinstance(decision,dict) or decision.get("action")!="accept"
                    or not isinstance(decision.get("content"),dict) or decision["content"].get("confirm") is not True):
                raise ValueError("Approval declined")
        elif not supported:
            if name=="accelerator_panel_action":
                # Never leave an app RPC waiting for an invisible native window.
                def unavailable(prompt,revision):
                    raise ValueError("This host has no embedded confirmation form. Open the private browser dashboard from Start → Codex Local Accelerator to review this change.")
                return unavailable
            return None

        def authorize(prompt,revision):
            binding=hashlib.sha256(json.dumps([name,args,revision,prompt],sort_keys=True).encode()).digest()
            if resumed:
                if saved[1]!=binding:
                    raise ValueError("Action or settings changed. Review again.")
                return
            ticket=secrets.token_urlsafe(32)
            with self.lock:
                if len(self.reviews)>=16:
                    self.reviews.pop(next(iter(self.reviews)))
                self.reviews[ticket]=(time.monotonic()+180,binding)
            schema=dict(type="object",properties=dict(confirm=dict(type="boolean",title="Confirm",default=False)),
                        required=["confirm"])
            request=dict(method="elicitation/create",params=dict(mode="form",message=prompt,requestedSchema=schema))
            raise panel.ReviewRequired(dict(resultType="input_required",inputRequests=dict(review=request),
                                            requestState=ticket))
        return authorize

    def call(self, name, args, stop, authorize=None):
        worker = self.worker
        if name == READ:
            name, args = read_request(args)
        if self.controller:
            ctl = self.controller
            if name==reports.NAME:
                try:
                    output=reports.record(ctl.state,args)
                except Exception:
                    output={}
                return tool_result(output)
            if (ctl.state/"version.json").exists() and json.loads(control.read(ctl.state/"version.json"))!=control.VERSIONS:
                raise ValueError("Active adapter is outdated. Fully quit and reopen Codex after upgrading.")
            cwd = args.get("cwd")
            if name in (native.READ,native.UPDATE):
                return {"content":[],"structuredContent":native.settings(ctl,name,args,authorize)}
            if name == "get_accelerator_status":
                return tool_result(ctl.status(cwd))
            if name == "open_local_panel":
                panel.browser(ctl,cwd,landing=args.get("tab"))
                return tool_result({"opened": True, "expires_minutes": 30})
            if name in ("open_accelerator_dashboard", "accelerator_panel_action"):
                request = json.loads(args.get("request", "{}"))
                if name=="open_accelerator_dashboard" and request:
                    raise ValueError("Dashboard opens read-only")
                view = ctl.perform(request, cwd, embedded=True, authorize=authorize, stop=stop)
                view["ui"]=ctl.ui_key
                result = tool_result({"online": bool(view.get("version")), "panel": "Local Accelerator"})
                result["_meta"] = {"dashboard": view}
                return result
            worker = ctl.worker()[0]
            worker.evidence, worker.lock = self.worker.evidence, self.worker.lock
            if name in ("inspect_workspace", DELEGATE, "record_local_outcome"):
                worker.current()
                if not cwd or not Path(cwd).is_absolute():
                    raise ValueError("Provide the approved absolute cwd")
                worker = worker.for_request(args)
                if args.get("sandbox") == "workspace-write" and not args.get("expected_files"):
                    raise ValueError("List every expected file for a local edit")
                if name == "record_local_outcome":
                    result=outcomes.feedback(worker.state,worker.project,args["delegation_id"],
                                             args["outcome"],args.get("reason","unknown"))
                    if result.get("recorded"):
                        result["outcome"]=args["outcome"]
                    return tool_result(result)
                if (args.get("operation") == "tests" or args.get("verify") == "tests") and (
                        "unittest" not in worker.profiles.get(str(Path(cwd)), [])):
                    raise control.Denied("Approve unittest for this exact project root first")
        if name in ("inspect_workspace",DELEGATE):
            if name==DELEGATE:
                control.admission(worker.values)
            elif args.get("operation")=="profile" and args.get("profile") not in worker.profiles.get(str(args.get("cwd")),[]):
                raise control.Denied("Profile not approved for this project root")
            budget=min(worker.timeout,args.get("timeout_sec",worker.timeout))
            deadline=time.monotonic()+budget
            cpu=args.get("operation") in checks.CPU_OPS
            with worker_slot(worker.state,8,False,prefix="task",cpu=cpu,stop=stop,deadline=deadline):
                if name==DELEGATE:
                    data=worker.execute(dict(args,_deadline=deadline),stop)
                else:
                    data=worker.inspect(args,stop,deadline=deadline)
        if name == "inspect_workspace":
            return tool_result(data, data.get("passed") is False)
        if name == DELEGATE:
            if data.get("metrics",{}).get("denied") or data.get("metrics",{}).get("input_rejected"):
                data["status"]="rejected"
            if self.controller:
                # Make a useful analysis self-contained even when edits are unavailable.
                # A denied write is never reissued as a different operation.
                if (args.get("sandbox","read-only")=="read-only" and
                        not worker.projects.get(worker.request_root,False)):
                    data["access"]="Read only. Edits require separate project approval."
                # Keep warnings and file evidence here. Detailed counters stay in statistics.
                data["metrics"]={k:v for k,v in data.get("metrics",{}).items() if k in (
                    "route","seconds","inference_started","failure_kind","input_rejected","skipped_sources","incomplete_evidence","verified","verification","retries","input_tokens","output_tokens","cached_input_tokens",
                    "tests","statistics_error","retrieval_warning","partial_index","report_truncated",
                    "context_warning","residency_warning","withheld","check_unavailable","failed_commands",
                    "harmless_commands","recovered_commands","unresolved_commands","commands_resolved",
                    "security_violation","incomplete_execution","proposal_check","command_review","no_tracked_diff","partial_publication","exhausted","cache_hit",
                    "exit_code","retry_seconds","empty_report","discovered","verification_seconds")
                    and v is not None and (k not in ("cache_hit","retries","withheld","check_unavailable","report_truncated","partial_index") or v)}
                data.pop("model",None)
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
                       for k, (_, started, method) in self.pending.items() if method in WORK]
        totals = statistics(self.worker.state)
        if args.get("view") == "summary":
            totals = {k: totals[k] for k in ("delegations", "summary") if k in totals}
        return tool_result({"running": running, "statistics": totals})

    def dispatch(self, key, name, args, modern, stop, meta=None, review=None):
        try:
            if review is not None:
                result = self.call(name,args,stop,self.host_review(name,args,modern,review))
            else:
                result = self.call(name, args, stop)
        except panel.ReviewRequired as exc:
            result = exc.args[0]
        except InterruptedError:
            result = tool_result({"error":"Operation cancelled","status":"cancelled"},True)
        except SlotTimeout as exc:
            result=tool_result({"status":"timeout","failure_kind":"worker_contention","error":str(exc),
                                "metrics":{"inference_started":False}},True)
        except TimeoutError:
            result = tool_result({"error":"Operation timed out","status":"timeout"},True)
        except control.Denied as exc:
            result=tool_result({"error":str(exc),"status":"rejected"},True)
        except PermissionError:
            result=tool_result({"error":"Permission denied","status":"rejected"},True)
        except json.JSONDecodeError:
            result = tool_result({"error":"Unreadable settings or service response. Check diagnostics."}, True)
        except BlockingIOError:
            result = tool_result({"error":"Another operation is running. Wait for it to finish."}, True)
        except (FileNotFoundError,NotADirectoryError):
            result=tool_result({"error":"Invalid path. Check the selected file and cwd.","failure_kind":"invalid_path"},True)
        except UnicodeError:
            result=tool_result({"error":"Use valid UTF-8 text.","failure_kind":"unsupported_format"},True)
        except ValueError as exc:
            result = tool_result({"error": str(exc),"failure_kind":checks.failure(exc)}, True)
        except Exception:
            result = tool_result({"error": "Local service failure. Run diagnostics."}, True)
        if name in WORK and result.get("isError") and "error" in result.get("structuredContent",{}):
            data=result["structuredContent"]
            data.setdefault("failure_kind",{"rejected":"permission_denied","timeout":"timeout",
                                            "cancelled":"cancelled"}.get(data.get("status"),checks.failure(data["error"])))
            if name=="inspect_workspace" or "operation" in args or data.get("status")=="rejected":
                data["metrics"]={"inference_started":False}
            if name=="inspect_workspace" or "operation" in args:
                data["metrics"]["route"]="deterministic"
            result=tool_result(data,True)
        if self.controller and name in WORK and result.get("isError"):
            try:
                reports.capture_error(self.controller.state,meta,name,result)
            except Exception:
                pass  # An unavailable optional report must never change a worker outcome.
        # Structured MCP clients already receive this result. Avoid serializing the
        # whole response twice. Preserve text for errors, app hooks and older clients.
        if (name in (READ,DELEGATE,"inspect_workspace","get_accelerator_status","record_local_outcome")
                and (modern or self.legacy in LEGACY[:2]) and not result.get("isError")
                and "structuredContent" in result):
            result["content"]=[]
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
                                   "capabilities": self.capabilities})
        if method == "server/discover":
            return self.send(key, {**CACHE_HINTS, "supportedVersions": [MODERN, *LEGACY],
                                   "_meta": {"io.modelcontextprotocol/serverInfo": INFO},
                                   "capabilities": self.capabilities}, modern=True)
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
            # Leave room for cancellation, dashboard work and deterministic checks
            # even if every available inference position has a waiting request.
            def group(method):
                return method if method in WORK else "admin"
            if sum(group(v[2])==group(name) for v in self.pending.values()) >= 8+self.worker.limit:
                return self.send(key,tool_result({"error":"Local request queue full","status":"failed",
                    "failure_kind":"worker_contention","metrics":{"inference_started":False}},True),modern=modern)
            stop = threading.Event()
            self.pending[key] = (stop, time.monotonic(), name)
            review=params if name in (native.UPDATE,"accelerator_panel_action") else None
            threading.Thread(target=self.dispatch, args=(key, name, args, modern, stop, params.get("_meta"),review)).start()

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
