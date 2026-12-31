"""Shared panel controller. MCP apps and a short-lived, authenticated browser fallback."""
import ctypes
import datetime
import http.server
import json
import os
from pathlib import Path
import platform
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from urllib.parse import parse_qs

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import control
from storage import encode, replace
import profiles
import projects
import reports
import outcomes
import updates
import devices
import service
import shortcuts
from local import hardware, statistics
from runtime import WINDOWS, HIDDEN, codex_binary, executable, lease
from worker import Worker

RESOURCE = dict(uri="ui://accelerator/dashboard-v2.html", name="Local Accelerator",
                mimeType="text/html;profile=mcp-app")
POLICY = {mode:label for mode,label in (
    ("max","Maximum Savings"),("local-first","Local-First"),("smart","Smart Hybrid"),
    ("auto","Automatic"),("hybrid","Primary first"),("cloud","Deterministic checks only"))}
STARTED = int(time.time())
TABS = ("Overview","Projects","Activity","Settings","Statistics","Hardware","Models","Benchmarks","Maintenance")


def html():
    return Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")


def activity(state, prefix="worker"):
    busy = 0
    for i in range(8):
        try:
            with lease(state / f"{prefix}-{i}.lock"):
                pass
        except BlockingIOError:
            busy += 1
    # A CPU operation is also active work for maintenance and device changes.
    if not busy:
        for i in range(4):
            try:
                with lease(state/f"cpu-{prefix}-{i}.lock"):
                    pass
            except BlockingIOError:
                busy+=1
    return busy


def usage(state, period="all", project=None):
    today = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    since = {"all": 0, "session": STARTED, **{
        str(n): int((today-datetime.timedelta(days=n-1)).timestamp()) for n in (1, 7, 30)}}[period]
    data = statistics(state, since=since, project=project, session=outcomes.SESSION if period == "session" else None)
    summary = data.get("summary", {})
    counts = summary.get("outcomes", {})
    summary.update(delegations=data.get("delegations", 0),
                   successful=sum(counts.get(k, 0) for k in ("verified", "success")),
                   worker_seconds=round(sum(data.get(k, {}).get("seconds") or 0 for k in
                       ("success", "verified", "needs_review", "timeout", "partial", "failed", "cancelled", "escalate")), 3))
    summary["categories"] = data.get("by_category", {})
    return summary


def diagnose(worker):
    result = dict(os=platform.platform(), python=sys.version.split()[0], ollama=bool(executable("ollama")),
                  sandbox=worker.windows_sandbox if WINDOWS else "Linux", desktop=None)
    try:
        binary = codex_binary(worker.override)
        result["executable"] = binary
        result["cli"] = subprocess.check_output([binary, "--version"], timeout=8, creationflags=HIDDEN,
                                                stderr=subprocess.DEVNULL, text=True).strip()[:100]
        if WINDOWS:
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            result["desktop"] = subprocess.check_output([str(shell), "-NoProfile", "-NonInteractive",
                "-Command", "(Get-AppxPackage OpenAI.Codex | Select-Object -First 1).Version.ToString()"],
                timeout=10, creationflags=HIDDEN, stderr=subprocess.DEVNULL, text=True).strip()
    except (ValueError, OSError, subprocess.SubprocessError):
        result["guidance"] = "Check CLI and Desktop installation. Run codex --version."
    try:
        limits = {}
        worker.api.verify(worker.model, limits=limits)
        result.update(tools_supported=True, **limits)
    except ValueError as exc:
        result["model_check"] = str(exc)
    return result


class ReviewRequired(Exception):
    """Suspend a change until the host or browser returns a decision."""


def differences(before, after):
    return "\n".join(f"{key} · {before.get(key,'inherit')} → {after.get(key,'inherit')}"
                     for key in sorted(before.keys() | after.keys()) if before.get(key)!=after.get(key))


class Panel:
    def __init__(self, state, plugin=None):
        self.state, self.plugin = control.safe_dir(state), plugin
        self.last_error = None
        self.landing = None
        self.refresh_after = 0
        self.ui_key = secrets.token_urlsafe(32)
        self.active=set()
        self.decisions={}  # Short-lived operation state, never authority to approve.
        self.requests_lock=threading.Lock()

    def worker(self):
        values, revision = control.load(self.state)
        worker = Worker(self.state, values)
        worker.registration = self.plugin
        return worker, revision

    def status(self, cwd=None):
        w, _ = self.worker()
        active = self.plugin is None or control.registered(self.state, self.plugin)
        data = dict(versions=control.VERSIONS, compatible=True, enabled=active and w.values.get("enabled", True), registered=active,
                    online=bool(service.online(w.api)), model=w.model,
                    auto_start=w.values.get("auto_start", False), paused=(self.state/"paused").exists())
        if cwd:
            if w.values.get("discovery", True):
                projects.observe(self.state,cwd)
            if not Path(cwd).is_absolute():
                raise ValueError("Provide the absolute project directory")
            try:
                scoped = w.for_request({"cwd": cwd})
                mode = scoped.values.get("mode", "smart")
                try:
                    control.admission(scoped.values)
                    data["inference"]=True
                except ValueError as exc:
                    data.update(inference=False,reason=str(exc),paused=True)
                if data.get("inference"):
                    data["inference"]=bool(active and not data["paused"] and (data["online"] or data["auto_start"]))
                data.update(mode=mode, policy=POLICY[mode], tools=scoped.tools, context=scoped.context,
                            write=scoped.projects[next(p for p in scoped.projects if Path(cwd).is_relative_to(p))])
            except (OSError, ValueError):
                data.update(enabled=False, policy="Skip local work in this project.")
        return data

    def components(self):
        state=self.state
        installed=json.loads(control.read(state/"installed.json") or b"{}")
        registration=("Plugin" if control.registered(state,True) else
                      "Standalone" if control.registered(state,False) else "Inactive or conflicting")
        versions=installed.get("versions",{})
        product=installed.get("product",{})
        def manifest(folder):
            try:
                file=folder/"plugin.json"
                if file.resolve()==file:
                    return json.loads(control.read(file) or b"{}").get("version")
            except (OSError,ValueError,TypeError,AttributeError):
                return None
        version=versions.get("plugin")
        source=cache=None
        if product.get("market") and isinstance(version,str) and version==control.VERSIONS["plugin"]:
            source=manifest(Path(product["market"])/"plugins"/"codex-local-accelerator")
            cache=manifest(state.parent/"plugins/cache/accelerator-installed/codex-local-accelerator"/version)
        return dict(installation=registration,installed=versions,source_version=source,cache_version=cache,
                    restart=bool(versions and versions.get("bridge")!=control.VERSIONS["bridge"]),
                    routing="AGENTS.md" in installed.get("blocks",{}),
                    tray=shortcuts.running(state),tray_login=(state/"tray.json").exists(),
                    login=(state/"login.json").exists(),shortcuts=(state/"shortcuts.json").exists())

    def model_state(self,api,timeline):
        resident=api.request("ps")["models"]
        return dict(models=api.models(),loaded=[item.get("name") for item in resident],
                    expirations={i["name"]:i.get("expires_at") for i in resident if i.get("name")},
                    active_models=[v.get("model") for v in timeline["active"] if v.get("stage")=="Generating"])

    def poll(self, request, cwd, w, revision):
        """Refresh only visible data. Never load a model or execute a project test."""
        tab=request.get("tab")
        if tab not in TABS:
            raise ValueError("Unknown panel tab")
        period,project=request.get("period","all"),request.get("project")
        state=self.state
        with self.requests_lock:
            waiting=request.get("waiting")
            pending=waiting in self.active
            receipt=self.decisions.get(waiting)
            saved=receipt[1] if receipt and receipt[0]>time.monotonic() else None
        if request.get("revision")!=revision or (tab=="Projects" and
                w.values.get("discovery",True) and time.monotonic()>=self.refresh_after):
            return dict(snapshot=self.snapshot(cwd,period,project),pending_action=pending,saved_revision=saved)
        updates.schedule(state)
        data=dict(updates=updates.status(state),pending_action=pending,saved_revision=saved)
        if tab=="Activity":
            data.update(timeline=outcomes.timeline(state))
        elif tab=="Statistics":
            data.update(stats=usage(state,period,project),turns=reports.recent(state))
        elif tab=="Projects":
            data.update(project_ticks={control.project_id(root): usage(state,period,control.project_id(root))["delegations"]
                                       for root in w.projects})
        if tab in ("Settings","Overview","Maintenance"):
            data.update(self.components())
        if tab=="Models":
            version=service.online(w.api)
            data.update(version=version,models=[],loaded=[],active_models=[],expirations={})
            if version:
                data.update(self.model_state(w.api,outcomes.timeline(state)))
        if tab in ("Overview","Hardware","Maintenance","Models"):
            data.update(tasks=activity(state,"task"),slots=activity(state))
        if tab in ("Overview","Hardware"):
            version=service.online(w.api)
            data.update(hardware=hardware(),version=version,owner=service.ownership(state,w.api),
                        paused=(state/"paused").exists(),resident=False,loaded=[],loaded_context=None,
                        size_bytes=None,vram_bytes=None,cpu_offload=None)
            if version:
                data.update(loaded=[item.get("name") for item in w.api.request("ps")["models"]])
                data.update(w.api.residency(w.model))
        return data

    def snapshot(self, cwd=None, period="all", project=None):
        w, rev = self.worker()
        updates.schedule(self.state)
        values = {**control.DEFAULTS, **w.values}
        for key in ("models_dir","codex"):
            values[key]=values.get(key) or ""
        values.update(windows_sandbox=w.windows_sandbox,context=w.context,tools=w.tools,
                      reasoning=w.reasoning,model=w.model)
        if "mode" not in w.values:
            values["mode"]="smart"
        state, api = self.state, w.api
        version = service.online(api)
        landing=self.landing or (control.read(state/"dashboard-tab") or b"").decode("ascii","ignore")
        data = dict(updates=updates.status(state), versions=control.VERSIONS, revision=rev, endpoint=api.url, version=version, paused=(state/"paused").exists(),
                    owner=service.ownership(state, api), models=[], loaded=[], cwd=cwd,
                    hardware=hardware(), error=self.last_error, slots=activity(state), tasks=activity(state, "task"),
                    landing=landing if landing in TABS else "Overview", **self.components(),
                    windows=WINDOWS,defaults={k:control.DEFAULTS[k] for k in control.GLOBAL},
                    previous=values.get("previous_preferences",{}),settings={k: values[k] for k in control.GLOBAL},
                    sandbox=w.windows_sandbox, profiles=list(profiles.PROFILES),
                    stats=usage(state, period, project), turns=reports.recent(state)[:10], projects=[])
        if version:
            data.update(self.model_state(api,outcomes.timeline(state)))
            data.update(api.residency(w.model))
        elif service.listening(api.port):
            data["error"] = "Endpoint busy or incompatible"
        data.update(benchmarks=service.history(state),interrupted=sum(1 for _ in state.glob("publication-*.json")),timeline=outcomes.timeline(state), presets=control.PRESETS,
                    previous_profile=values.get("before_gaming","custom"))
        data["profile_help"] = {key: label+" · Executes project code · "+(
            "Requires write permission" if key in profiles.WRITERS else "Read-only sandbox")
            for key,label in profiles.LABELS.items()}
        import changes
        data["recovery"]=[]
        for file in list(state.glob("publication-*.json"))[:10]:
            try:
                key=file.stem.split("-")[1]
                _,record,checksum=changes.recovery_record(state,key)
                root=next((p for p in w.projects if control.project_id(p)==record.get("project")),None)
                if root and record.get("images"):
                    data["recovery"].append(dict(id=key,digest=checksum,path=str(root),files=record["expected"]))
            except (ValueError,OSError,KeyError,TypeError,AttributeError,RecursionError):
                continue
        data["managed_aux"]=(state/"openvino-owner.json").is_file()
        data["context_benchmark"]=None
        try:
            comparison=json.loads(control.read(state/"context-benchmark.json") or b"null")
            if isinstance(comparison,dict) and isinstance(comparison.get("samples"),list):
                data["context_benchmark"]=comparison
        except (ValueError,OSError,RecursionError):
            data["error"]="Context benchmark unreadable. Run the comparison again."
        data["discovered"] = []
        data["discovery_status"] = "Automatic discovery off"
        found = {}
        if values.get("discovery",True):
            if time.monotonic() >= self.refresh_after or getattr(self,"discovery_rev",None)!=rev:
                self.discovery = projects.inventory(state,w.override,values)
                self.discovery_rev=rev
                self.refresh_after = time.monotonic()+60
            found,status = self.discovery
            data["discovery_status"]=status
            found = {root:dict(row) for root,row in found.items()}
            current=projects.canonical(cwd,state)
            if current:
                record=found.setdefault(current,dict(path=str(current),sources=[]))
                record.update(current=True,recent=int(time.time()))
                record["source"]=" + ".join(["Current"]+record["sources"])
        for row in control.entries(values):
            root=Path(row["path"])
            trusted=root in w.projects
            prefs=dict(control.controls(values,root))
            enabled=prefs.pop("enabled",True)
            key=control.project_id(root)
            record=found.pop(root,{})
            report={}
            if trusted and enabled and values["enabled"]:
                try:
                    report=profiles.detect(root)
                except (OSError,ValueError):
                    pass
            selection=profiles.selection(values,root,report)
            if not report:
                selection["effective"]=[]
            data["projects"].append(dict(id=key,path=str(root),name=values.get("display_names",{}).get(str(root)) or record.get("title") or root.name,write=row.get("write",False),
                indexed=bool(values.get("indexes",{}).get(str(root))),available=trusted,current=record.get("current",False),legacy=profiles.legacy(prefs,selection,report),source=record.get("source","Registered"),recent=record.get("recent"),
                enabled=enabled and trusted, overrides=prefs, profiles=selection["approved"],
                effective_settings={k:prefs.get(k,values[k]) for k in sorted(control.OVERRIDES)},
                tasks=usage(state,period,key)["delegations"],**(report or dict(recommended=[],technologies=[],reasons={},fingerprint=None)),**selection))
        for root,entry in found.items():
            data["discovered"].append(dict(entry,name=entry.get("title") or root.name,conflict=projects.conflict(root,values),available=projects.available(root,{})))
        return data

    def confirm_preferences(self, prompt):
        if not WINDOWS or len(prompt)>1600:
            raise ValueError("Review this change in the authenticated browser dashboard.")
        if ctypes.windll.user32.MessageBoxW(None,prompt,"Codex Local Accelerator",0x10134)!=6:
            raise ValueError("Approval declined")

    def access(self,w,path,change=None):
        row=next((x for x in control.entries(w.values) if x["path"]==path),None)
        if not row and change is None:
            return "unregistered"
        prefs=control.controls(w.values,path)
        policy=w.values.get("profile_policy",{}).get(path,{})
        change=change or {}
        enabled=change.get("enabled",prefs.get("enabled",True))
        write=change.get("write",(row or {}).get("write",False))
        tests=change.get("profiles",w.values.get("profiles",{}).get(path,[]))
        denied=change.get("denied",policy.get("denied",[]))
        mode=change.get("profile_mode",policy.get("mode","manual" if row else "auto"))
        granted=", ".join(sorted(set(tests)-set(denied))) or "none"
        return (("enabled" if enabled else "disabled")+" · "+("read and write" if write else "read only")
                +f" · saved sandboxed tests ({mode}) · {granted}")

    def permission(self, w, action, changes, update=None):
        path=changes.get("path","")
        if not isinstance(path,str) or (path and not path.isprintable()):
            raise ValueError("Invalid directory")
        if action in ("load","free"):
            from local import model_id
            selected=model_id(changes.get("model",w.model))
            return ("Load " if action=="load" else "Unload ")+selected+" at "+w.api.url+"? Other Ollama clients may be affected."
        if action=="install-aux":
            return "Copy and trust executable libraries from "+path+"?"
        if action=="remove-aux":
            return "Delete the accelerator-owned copy of OpenVINO and MiniLM in "+str(self.state)+"?"
        if action=="index":
            return f"Local indexing · {path}\n{w.values.get('indexes',{}).get(path,False)} → {changes['enabled']}"
        if action in ("clear-index","rebuild-index","benchmark-index"):
            return action.replace("-"," ").capitalize()+" · "+path
        if action in ("detect-many","authorize","toggle"):
            paths=[i["path"] for i in changes["items"]] if action=="authorize" else changes.get("paths")
            if action=="toggle":
                if not isinstance(paths,list) or not 1<=len(paths)<=300 or any(not p.isprintable() for p in paths):
                    raise ValueError("Choose trusted projects")
                return "Change project activation?\n"+"\n".join(
                    f"{p}\n{self.access(w,p)} → {self.access(w,p,changes)}" for p in paths)
            if not isinstance(paths,list) or not 1<=len(paths)<=12 or any(
                    not p.isprintable() or not projects.candidate(p,self.state) for p in paths):
                raise ValueError("Choose 1–12 local project folders.")
            return ("Check folder identities once without granting access?" if action=="detect-many" else
                    "Unregistered → read only. No edits or test execution. Reports may enter chat.")+"\n"+"\n".join(paths)
        if action=="rename":
            return f"Rename project · {path}\n{w.values.get('display_names',{}).get(path,Path(path).name)} → {changes['name']}"
        if action=="detect":
            return "Inspect manifests, nested repository names and test metadata once? No execution.\n"+path
        if action in ("add","project","remove"):
            label={"add":"Trust project? Reports may enter chat.","project":"Change project permissions?",
                   "remove":"Forget project permissions? Files stay in place."}[action]
            after="unregistered" if action=="remove" else self.access(w,path,changes)
            lines=[label,path,self.access(w,path)+" → "+after]
            if changes.get("profiles") and changes.get("profile_mode")!="disabled":
                lines.append("Approved tests can run project code when active. Review the selected profiles.")
            if action=="project":
                before={k:v for k,v in control.controls(w.values,path).items() if k!="enabled"}
                lines.append(differences(before,changes.get("overrides",{})))
            return "\n".join(filter(None,lines))
        if action=="settings":
            gaming=changes.get("performance")=="gaming"
            risks={"auto_model":"Automatic alternate selection","alternate_model":"Permit alternate model","aux_path":"Trust executable OpenVINO libraries in this folder", "intel_gpu":"Change Intel graphics permission",
                   "intel_npu":"Change Intel NPU permission", "aux_device":"Change auxiliary target","codex":"Trust this executable to run with local user privileges",
                   "gpu":"Change GPU permission","cpu":"Change CPU permission","host":"Change the local endpoint","models_dir":"Change the model library",
                   "windows_sandbox":"Change the Windows sandbox","auto_start":"Enable automatic server startup",
                   "discover_archived":"Change archived folder discovery","sessions":"Allow local evidence caching"}
            control.validate(changes,control.GLOBAL)
            before={k:w.values.get(k,control.DEFAULTS.get(k)) for k in changes}
            questions=["Apply global settings?",differences(before,changes)]
            questions.extend(label for k,label in risks.items() if changes.get(k) and changes[k]!=before[k])
            if changes.get("aux_path") and changes["aux_path"]==w.values.get("aux_path"):
                questions.append("Reauthorize executable bundle "+changes["aux_path"])
            if gaming:
                questions.append("Pause local generation and unload "+w.model+" for Gaming?")
            if changes.get("enabled") is False and changes.get("release_disable"):
                questions.append("Unload "+w.model+" if managed here.")
            return "\n".join(questions)
        if action in ("refresh","discover","diagnostics","logs","hardware","usage","models","update-install"):
            return ""
        if action=="recover":
            from changes import recovery_record
            _,record,checksum=recovery_record(self.state,changes["id"])
            root=next((p for p in w.projects if control.project_id(p)==record.get("project")),None)
            if not root or checksum!=changes["digest"]:
                raise ValueError("Recovery changed. Refresh first.")
            return f"{changes['direction']} file changes in {root}?\n"+"\n".join(record["expected"])
        if action.startswith("update-"):
            status=update or updates.status(self.state)
            options=status["options"]
            info=status["result"]
            if action=="update-options":
                return "Change GitHub update preferences?\n"+differences(options,changes)
            if action=="update-download":
                return "Download and verify this release? Installation requires separate approval. Version · "+str(info.get("latest","unknown"))
            if action=="update-check":
                if options["check"]:
                    return None
                return "Check GitHub for updates?" + (" Download compatible updates for review." if options["download"] else "")
            if action=="update-cancel":
                return "Cancel the current GitHub update check or download?"
            if action in ("update-repair","update-rollback"):
                operation="repair" if action=="update-repair" else "roll back to "+str(status["previous"] or "unavailable")
                return f"Open setup to {operation}?\n{self.state.parent}"
        if action in ("login","tray_login","tray","shortcuts","routing"):
            target={"login":"server at login","tray_login":"tray at login","tray":"tray",
                    "shortcuts":"accelerator shortcuts","routing":"managed routing in global AGENTS.md"}[action]
            return ("Enable " if changes.get("enabled") else "Disable ")+target+" for this user?"
        if action in ("start","stop","restart"):
            return action.capitalize()+" managed Ollama at "+w.api.url+"? Other clients may be affected."
        return {"cancel":"Interrupt local task "+str(changes.get("id"))+"? Review any already published files.",
                "export":"Save anonymous counters to "+str(self.state/"usage-summary.json")+"?",
                "retention":"Back up statistics and delete events older than "+str(changes.get("days"))+" days?",
                "run-suite":"Use local memory for a synthetic "+str(changes.get("suite"))+" benchmark of "+
                str(changes.get("model"))+" at "+str(changes.get("context"))+"? This can replace the loaded model.",
                "benchmark":"Load "+w.model+" and run a local benchmark? This consumes GPU memory.",
                "reset":"Reset routing history? Statistics remain intact."}.get(action,
                 "Confirm "+action.replace("-"," ")+" for the local accelerator?")

    def settle_review(self,key,saved=None):
        """Under requests_lock. Expired host tickets cannot be resumed."""
        now=time.monotonic()
        self.decisions={k:v for k,v in self.decisions.items() if v[0]>now}
        if key not in self.decisions and len(self.decisions)>=512:
            raise ValueError("Too many pending changes. Wait for older reviews to expire.")
        self.decisions[key]=(now+185,saved)

    def perform(self, request, cwd=None, embedded=False, authorize=None, stop=None):
        # A request ID tracks outstanding work. It carries no authority.
        key=request.get("operation")
        if embedded and request.get("action")=="dismiss-review":
            if not secrets.compare_digest(str(request.get("ui","")).encode(),self.ui_key.encode()):
                raise ValueError("Reopen the dashboard.")
            if not isinstance(key,str) or not key or len(key)>80:
                raise ValueError("Missing review ID")
            with self.requests_lock:
                if key not in self.decisions:
                    self.settle_review(key)
                return dict(pending_action=key in self.active,saved_revision=self.decisions[key][1])
        if key is not None and (not isinstance(key,str) or not key or len(key)>80):
            raise ValueError("Invalid operation ID")
        if key is None:
            return self._perform(request,cwd,embedded,authorize,stop)
        with self.requests_lock:
            if embedded and self.decisions.get(key,(0,))[0]>time.monotonic():
                raise ValueError("Review already closed. Refresh before continuing.")
            if key in self.active:
                raise ValueError("Operation already in progress. Refresh first.")
            self.active.add(key)
        try:
            return self._perform(request,cwd,embedded,authorize,stop)
        finally:
            with self.requests_lock:
                self.active.discard(key)

    def _perform(self, request, cwd, embedded, authorize, stop):
        def current():
            if stop is not None and stop.is_set():
                raise InterruptedError()
            if "expires" in request and time.time()*1000>=request["expires"]:
                raise ValueError("Request expired. Refresh before retrying.")

        action = request.get("action", "refresh")
        changes = request.get("changes", {})
        w, revision = self.worker()
        result = None
        try:
            if action=="poll":
                # A disconnected host may drop the dismissal RPC. Reconcile
                # withdrawal before unlocking the UI, never replay the change.
                if embedded and request.get("withdraw") and request.get("waiting"):
                    if not secrets.compare_digest(str(request.get("ui","")).encode(),self.ui_key.encode()):
                        raise ValueError("Reopen the dashboard.")
                    waiting=request["waiting"]
                    if not isinstance(waiting,str) or len(waiting)>80:
                        raise ValueError("Invalid operation ID")
                    with self.requests_lock:
                        if waiting not in self.decisions:
                            self.settle_review(waiting)
                return self.poll(request,cwd,w,revision)
            if action=="remember-tab":
                if embedded and not secrets.compare_digest(str(request.get("ui","")).encode(),self.ui_key.encode()):
                    raise ValueError("Open the interactive panel first")
                tab=request.get("tab")
                if tab not in TABS:
                    raise ValueError("Unknown panel tab")
                path=self.state/"dashboard-tab"
                if control.read(path)!=tab.encode():
                    replace(path,tab.encode())
                return dict(landing=tab)
            if action=="activity":
                return dict(timeline=outcomes.timeline(self.state))
            if action=="discover":
                self.refresh_after=0
            elif action=="usage":
                result=projects.metadata(self.state,"account/rateLimits/read",w.override)
            elif action=="model-info":
                result=service.details(w,changes.get("model",w.model))
            elif action=="recommendation":
                result=service.recommendation(w,changes.get("id"))
            elif action == "hardware":
                result = devices.report()
            elif action == "logs":
                import re
                # Only expose bounded request timing, method, status and known endpoint names.
                path = self.state/"ollama.log"
                if not path.is_file() or path.resolve()!=path or path.stat().st_nlink!=1:
                    raise ValueError("No managed log available")
                with path.open("rb") as stream:
                    stream.seek(max(0,path.stat().st_size-32768))
                    lines=stream.read(32768).decode("utf-8","replace").splitlines()
                result = [s for s in lines if re.fullmatch(
                    r'\[GIN\] [\d/ :|-]+[\d.µa-z| ]+127\.0\.0\.1 \| (GET|POST) +"(/api/(ps|version|tags|generate|show)|/v1/responses)"',s)][-15:]
            elif action == "diagnostics":
                result = diagnose(w)
            elif action != "refresh":
                if request.get("revision") != revision:
                    raise ValueError("Stale settings. Refresh before continuing.")
                w.current()
                # A panel token travels in UI-only metadata. It never authorizes increased access.
                if embedded and not secrets.compare_digest(str(request.get("ui","")).encode(),self.ui_key.encode()):
                    raise ValueError("Use the interactive panel to make changes")
                current()
                update=updates.status(self.state) if action.startswith("update-") else None
                if update and (action=="update-options" or "options" in request) and request.get("options")!=update["options"] and (embedded or authorize):
                    raise ValueError("Update preferences changed. Reload before saving.")
                if action in ("update-download","update-install") and "offer" in request:
                    if request["offer"]!=[update["result"].get(k) for k in ("latest","sha","size")]:
                        raise ValueError("Release changed. Refresh first.")
                if action=="recover" and embedded:
                    raise ValueError("Use the authenticated browser dashboard for recovery")

                def review(prompt):
                    if authorize:
                        authorize(prompt,revision)
                    elif embedded:
                        self.confirm_preferences(prompt)
                    current()
                    w.current()
                    if embedded and request.get("operation"):
                        with self.requests_lock:
                            key=request["operation"]
                            if self.decisions.get(key,(0,))[0]>time.monotonic():
                                raise ValueError("Review cancelled or already completed.")
                            self.settle_review(key)
                    return True

                prompt=self.permission(w,action,changes,update)
                if prompt:
                    review(prompt)
                if action in ("install-aux","remove-aux"):
                    import retrieval
                    if action=="install-aux":
                        result=retrieval.install_bundle(self.state,revision,changes.get("path",""))
                    else:
                        result=retrieval.remove_bundle(self.state,revision)
                elif action=="recover":
                    from changes import recover
                    result=recover(w,changes)
                elif action=="routing":
                    result=control.policy(self.state,revision,changes.get("enabled"))
                elif action in ("rebuild-index","clear-index","benchmark-index"):
                    import retrieval
                    root=Path(changes["path"])
                    if root not in w.projects:
                        raise ValueError("Use a trusted root")
                    if action=="clear-index":
                        with lease(self.state/"index.lock"):
                            retrieval.location(self.state,root).unlink(missing_ok=True)
                        result="Index cleared. Disable indexing to prevent recreation."
                    else:
                        result=retrieval.start_job(w,root,changes,action=="benchmark-index")
                elif action=="run-suite":
                    if activity(self.state) or activity(self.state,"task"):
                        raise ValueError("Finish active tasks first")
                    result=service.start_benchmark(w,changes)
                elif action=="cancel":
                    result=outcomes.cancel_task(self.state,changes.get("id"))
                elif action=="detect-many":
                    records=[]
                    for path in changes["paths"]:
                        root=projects.workspace(path)
                        issue=projects.conflict(root,w.values)
                        if issue:
                            raise ValueError(issue)
                        if any(root.is_relative_to(Path(i["path"])) or Path(i["path"]).is_relative_to(root) for i in records):
                            raise ValueError("Overlapping selections. Choose either the parent or child folder.")
                        records.append(dict(path=str(root),identity=projects.identity(root)))
                    result={"batch":records}
                elif action=="detect":
                    root=projects.workspace(changes["path"])
                    if not projects.candidate(str(root),self.state):
                        raise ValueError("Choose an individual project outside sensitive locations")
                    existing=next((e for e in control.entries(w.values) if Path(e["path"])==root),None)
                    if existing and (root not in w.projects or not control.controls(w.values,root).get("enabled",True)):
                        raise ValueError("Project disabled or unavailable")
                    issue=projects.conflict(root,w.values) if not existing else ""
                    if issue:
                        raise ValueError(issue)
                    result=dict(path=str(root),identity=projects.identity(root),repositories=projects.repositories(root,self.state)
                                if not existing else [],**profiles.detect(root))
                elif action.startswith("update-"):
                    result = updates.command(self.state, action, changes, expected_options=update["options"],
                                             confirm=review if embedded else None, current=current, offer=update["result"])
                    return dict(partial=True,updates=updates.status(self.state),result=result,
                                tasks=activity(self.state,"task"),slots=activity(self.state))
                elif action=="retention":
                    from local import integer
                    import sqlite3,contextlib
                    days=integer(changes.get("days"),30,3650)
                    database=self.state/"statistics.sqlite3"
                    if not database.is_file() or database.resolve()!=database or database.stat().st_nlink!=1:
                        raise ValueError("No statistics database available")
                    with control.lock(self.state),contextlib.closing(sqlite3.connect(database)) as db:
                        archive=control.safe_dir(self.state.parent/control.ARCHIVE)
                        target=archive/("statistics-"+secrets.token_hex(10)+".sqlite3")
                        with contextlib.closing(sqlite3.connect(target)) as backup:
                            db.backup(backup)
                        with db:
                            removed=db.execute("DELETE FROM events WHERE at<?",(int(time.time())-days*86400,)).rowcount
                        result=f"Archived statistics and removed {removed} older events."
                elif action == "reset":
                    outcomes.reset(self.state)
                    result = "Earlier history excluded from routing."
                elif action == "export":
                    summary = usage(self.state)
                    data = {k:v for k,v in summary.items() if type(v) in (float,int)}
                    replace(self.state/"usage-summary.json", encode(data))
                    result = "Saved anonymous counters in ollama-bridge/usage-summary.json"
                elif action in ("settings", "project", "add", "remove", "toggle", "index", "rename", "authorize"):
                    if action=="settings":
                        control.validate(changes,control.GLOBAL)
                        if any(k in changes and changes[k]!=(w.values.get(k) or control.DEFAULTS[k])
                               for k in ("host","models_dir")) and service.ownership(self.state,w.api):
                            raise ValueError("Stop managed Ollama before changing its address or library")
                        if any(k in changes and changes[k]!=w.values.get(k,True) for k in ("gpu","cpu","intel_gpu","intel_npu","aux_path","aux_device")) and (
                                activity(self.state) or activity(self.state,"task")):
                            raise ValueError("Finish active work before changing permitted devices")
                    if action=="settings" and changes.get("performance")=="gaming":
                        if activity(self.state) or activity(self.state,"task"):
                            raise ValueError("Finish or cancel active work before Gaming")
                        if service.online(w.api) and w.api.residency(w.model)["resident"]:
                            if not service.ownership(self.state,w.api):
                                raise ValueError("Unload the externally managed model first")
                            service.action(w,"free")
                    current()
                    saved=control.save(self.state,revision,action,changes)
                    if embedded and request.get("operation"):
                        with self.requests_lock:
                            self.settle_review(request["operation"],saved)
                    outcomes.notice(self.state,"Changed "+action,project=control.project_id(changes["path"])
                                    if changes.get("path") else None)
                    result = "Saved. New requests use these settings."
                    if action == "settings" and changes.get("enabled") is False and changes.get("release_disable"):
                        try:
                            result = dict(saved=True,release=service.action(self.worker()[0],"free"))
                        except (ValueError,OSError) as exc:
                            result = dict(saved=True,release_error=str(exc))
                    # A slow inventory refresh must not obscure a successful commit.
                    if request.get("receipt") is True:
                        return dict(saved_revision=saved,result=result)
                elif action=="tray":
                    if changes.get("enabled") is True:
                        result=shortcuts.tray(self.state,True)
                    else:
                        (self.state/"exit-tray").touch()
                        result="Exit requested. Allow up to 6 seconds."
                elif action=="tray_login":
                    result=shortcuts.update(self.state,"tray",changes["enabled"])
                elif action in ("login", "shortcuts"):
                    result = shortcuts.update(self.state, action == "login", changes["enabled"])
                elif action in ("start", "stop", "restart", "free", "load", "benchmark"):
                    if action in ("load","free") and "model" in changes:
                        if changes["model"] not in w.api.models():
                            raise ValueError("Choose an installed local model.")
                        w.model=changes["model"]
                    result = service.action(w, action)
                    outcomes.notice(self.state,action,model=w.model)
                else:
                    raise ValueError("Unknown panel action")
                self.last_error = None
            if action in ("detect","detect-many") and request.get("review_only") is True:
                return dict(review=result)
            return dict(self.snapshot(cwd, request.get("period", "all"), request.get("project")), result=result)
        except ValueError as exc:
            self.last_error = str(exc)
            raise


def browser(panel, cwd=None, *, block=False, launch=webbrowser.open, landing=None):
    if getattr(panel, "browser_thread", None) and panel.browser_thread.is_alive():
        panel.browser_stop.set()
    closed = threading.Event()
    panel.browser_stop = closed
    token = secrets.token_urlsafe(32)

    # The single-threaded loopback server keeps the proposed operation private.
    # Only a same-origin, user-activated form navigation can consume its ticket.
    pending = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(4)

        def reply(self, body, mime):
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", mime+"; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; connect-src 'self'; frame-src 'self'; form-action 'self'; "
                             "base-uri 'none'; frame-ancestors "+("'self'" if self.path=="/confirm" else "'none'"))
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path != "/" or self.headers.get("Host") != host:
                return self.send_error(404)
            self.reply(html(), "text/html")

        def do_POST(self):
            form=self.path=="/confirm"
            if self.headers.get("Host")!=host or self.headers.get("Origin")!=origin:
                return self.send_error(403)
            if form:
                if (self.headers.get_content_type()!="application/x-www-form-urlencoded"
                        or self.headers.get("Sec-Fetch-Site")!="same-origin"
                        or self.headers.get("Sec-Fetch-Mode")!="navigate"
                        or self.headers.get("Sec-Fetch-Dest")!="iframe"
                        or self.headers.get("Sec-Fetch-User")!="?1"):
                    return self.reply(json.dumps(dict(failure="Confirm directly in a supported browser.")),"text/plain")
            elif self.path not in ("/action","/dismiss") or not secrets.compare_digest(
                    self.headers.get("Authorization","").encode(),("Bearer "+token).encode()):
                return self.send_error(403)
            try:
                n = int(self.headers["Content-Length"])
                if not 0 < n <= 16384:
                    return self.send_error(413)
                body=self.rfile.read(n)
                if form:
                    fields=parse_qs(body.decode(),strict_parsing=True,max_num_fields=2)
                    if set(fields)!={"ticket","token"} or not secrets.compare_digest(fields["token"][0].encode(),token.encode()):
                        return self.send_error(403)
                    saved=pending.pop(fields["ticket"][0],None)
                    if not saved or time.monotonic()>=saved[0]:
                        raise ValueError("Review expired. Request the change again.")
                    _,request,expected=saved

                    def review(prompt,revision):
                        if prompt!=expected:
                            raise ValueError("Scope changed. Review again.")
                    result=panel.perform(request,cwd,authorize=review)
                elif self.path=="/dismiss":
                    pending.pop(json.loads(body)["ticket"],None)
                    result={}
                else:
                    request=json.loads(body)

                    def propose(prompt,revision):
                        pending.clear()
                        ticket=secrets.token_urlsafe(32)
                        pending[ticket]=(time.monotonic()+180,request,prompt)
                        raise ReviewRequired(dict(ticket=ticket,message=prompt))
                    result=panel.perform(request,cwd,authorize=propose)
                    if request.get("action")=="refresh" and landing in TABS:
                        result["landing"]=landing
            except ReviewRequired as exc:
                result=dict(confirmation=exc.args[0])
            except json.JSONDecodeError:
                result = {"failure": "Unreadable settings or service response. Check diagnostics and repair if necessary."}
            except BlockingIOError:
                result = {"failure": "Another operation is running. Wait for it to finish."}
            except ValueError as exc:
                result = {"failure": str(exc)}
            except Exception:
                result = {"failure": "Local operation failed. Refresh or check diagnostics."}
            self.reply(json.dumps(result), "text/plain" if form else "application/json")

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    host = f"127.0.0.1:{server.server_port}"
    origin = "http://" + host
    server.timeout = 1

    def run():
        with server:
            end = time.monotonic()+1800
            while not closed.is_set() and time.monotonic() < end:
                server.handle_request()

    thread = threading.Thread(target=run, daemon=True)
    panel.browser_thread = thread
    thread.start()
    if not launch(origin+"/#"+token):
        closed.set()
        raise ValueError("No desktop browser available")
    if block:
        thread.join()


def command(state, action):
    if action in ("remove-login", "remove-shortcuts"):
        return shortcuts.update(state, action == "remove-login", False)
    active = control.registered(state, True)
    recovery = json.loads(control.read(state/"installed.json") or b"{}").get("product")
    if not active and not recovery and not control.registered(state, False):
        raise ValueError("Install or upgrade to 2.3 before opening this panel")
    panel = Panel(state, None if recovery and not active else active)
    if action == "panel":
        browser(panel, block=True)
        return
    if action=="tray":
        return shortcuts.tray(state)
    w,rev=panel.worker()
    if action=="indicator":
        online=service.online(w.api)
        active=len(outcomes.timeline(state)["active"])
        paused=w.values.get("performance")=="gaming" or w.values.get("paused_inference") or (state/"paused").exists()
        label="Disabled" if not w.values.get("enabled",True) else "Paused" if paused else (
            "Offline" if not online else "Active" if active else
            "Model loaded" if w.api.residency(w.model)["resident"] else "Online, idle")
        result=f"{label} | {active} active"
        if updates.status(state)["result"].get("available"):
            result+=" | Update available"
        if sys.stdout:
            print(result)
            return
    elif action=="check":
        updates.check(state)
        result=updates.status(state)["result"]["status"]
    elif action in ("enable","disable","pause","resume","game","restore"):
        if action=="restore" and w.values.get("performance")!="gaming":
            return
        prefs={"enable":dict(enabled=True),"disable":dict(enabled=False,release_disable=w.values.get("release_disable",False)),
               "pause":dict(paused_inference=True),"resume":dict(paused_inference=False),
               "game":dict(performance="gaming"),"restore":dict(performance=w.values.get("before_gaming","custom"))}
        result=panel.perform(dict(action="settings",changes=prefs[action],revision=rev))["result"]
    elif action == "diagnostics":
        result = diagnose(panel.worker()[0])
    else:
        result = panel.snapshot() if action == "status" else service.action(panel.worker()[0], action)
    if sys.stdout:
        print(json.dumps(result, indent=2))
    elif action != "auto":
        ctypes.windll.user32.MessageBoxW(None, str(result), "Local AI", 0)


if __name__ == "__main__":
    try:
        command(Path(sys.argv[2]), sys.argv[1])
    except Exception as error:
        if os.getenv("CLA_TRAY_OUTPUT") and sys.stderr:
            print(str(error),file=sys.stderr)
            sys.exit(1)
        if WINDOWS and sys.argv[1] not in ("auto","indicator"):
            ctypes.windll.user32.MessageBoxW(None, str(error), "Local AI", 16)
        else:
            raise
