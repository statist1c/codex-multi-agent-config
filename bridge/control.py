"""One local authority for both installation types. No caller-supplied state path."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tomllib
import uuid

import profiles
import projects
from local import DEFAULT_HOST, DEFAULT_MODEL, integer, model_id
from runtime import lease
from storage import ARCHIVE, digest, encode, read, transaction

VERSIONS = json.loads(Path(__file__).with_name("version.json").read_bytes())
PLUGIN = "codex-local-accelerator@statist1c-local"
LOCAL_PLUGIN = "codex-local-accelerator@accelerator-installed"
SETTINGS = "ollama-bridge/settings.json"
OWNER = "ollama-bridge/installed.json"
DEFAULTS = dict(turn_reports=True,turn_notice=True,native_ui=True,auto_model=False,alternate_model="",aux_path="",aux_device="off",intel_gpu=False,intel_npu=False,index_files=256,index_mib=8,index_paused=False,models_dir="",codex="",gpu=True,cpu=True,automatic_hardware=True,performance="custom",paused_inference=False,theme="system",refresh=5,timeout=900,enabled=True, discovery=True, discovery_limit=2000, discovery_timeout=12, discover_archived=False, mode="auto", model=DEFAULT_MODEL, context=16384,
                workers=1, reasoning="auto", corrections=1, keep_alive=300,
                tools=True, sessions=False, auto_start=False, idle=True, release_disable=False,
                windows_sandbox="mxc", host=DEFAULT_HOST, profiles={})
OVERRIDES = {"mode", "reasoning", "corrections", "context", "tools"}
GLOBAL = OVERRIDES | {"turn_reports","turn_notice","native_ui","auto_model","alternate_model","aux_path","aux_device","intel_gpu","intel_npu","index_files","index_mib","index_paused","host","models_dir","codex","windows_sandbox","gpu","cpu","automatic_hardware","performance","paused_inference","theme","refresh","timeout","discovery","discovery_limit","discovery_timeout","discover_archived","enabled", "workers", "keep_alive", "sessions", "auto_start", "idle", "model", "release_disable"}


def project_id(root):
    return hashlib.sha256(os.fsencode(os.path.normcase(str(root)))).hexdigest()[:24]


def safe_dir(path):
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("Refusing redirected state")
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def lock(state):
    return lease(safe_dir(state.parent / ARCHIVE) / "maintenance.lock")


def compatible(values):
    """Keep 2.3's /restore path usable without widening grants it cannot express."""
    legacy=copy.deepcopy(values)
    keys=("mode","enabled","project_settings","profiles","auto_start")
    for group in (legacy,*legacy.get("project_settings",{}).values()):
        if group.get("mode") in ("auto","local-first","cloud"):
            group["mode"]="smart"
    if (legacy!=values or values.get("profile_policy") or values.get("paused_inference")
            or values.get("performance")=="gaming" or not all(values.get(k,True) for k in ("gpu","cpu"))):
        legacy.update(enabled=False,profiles={},auto_start=False)
        legacy["preferences24"]=dict(revision=values.get("revision"),
                                      values={k:values[k] for k in keys if k in values})
    return legacy


def unpack(values):
    extra=values.pop("preferences24",None)
    if extra and extra["revision"]==values.get("revision"):
        for key in ("mode","enabled","project_settings","profiles","auto_start"):
            values.pop(key,None)
        values.update(extra["values"])
    return values


def load(state):
    raw = read(state / "settings.json")
    meta = read(state / "installed.json")
    if raw is None and meta is None:
        return copy.deepcopy(DEFAULTS), "new"
    if not raw or not meta or json.loads(meta)["owned"].get(SETTINGS) != digest(raw):
        raise ValueError("Settings integrity mismatch. Check backups before continuing.")
    values = json.loads(raw)
    if values.get("schema", 1) not in (1, 2):
        raise ValueError("Unsupported settings version")
    return unpack(values), digest(raw)


def registered(state, plugin):
    raw = read(state.parent / "config.toml") or b""
    config = tomllib.loads(raw.decode("utf-8-sig"))
    standalone = "ollama_bridge" in config.get("mcp_servers", {})
    enabled = sum(config.get("plugins", {}).get(key, {}).get("enabled") is True
                  for key in (PLUGIN, LOCAL_PLUGIN)) == 1
    if plugin:
        return bool(enabled and not standalone)
    owner = json.loads(read(state / "installed.json") or b"{}")
    return (standalone and "ollama-bridge/panel.py" in owner.get("owned", {})
            and "config.toml" in owner.get("blocks", {}))


def entries(values):
    if not values.get("workspace"):
        return []
    return [dict(path=values["workspace"], write=values.get("allow_write", False)),
            *values.get("additional", [])]


def controls(values, root):
    return values.get("project_settings", {}).get(str(root), {})


def validate(change, allowed):
    if not isinstance(change, dict) or change.keys() - allowed:
        raise ValueError("Unknown setting")
    for key, value in change.items():
        if key=="aux_device":
            if value not in ("off","CPU","GPU","NPU"):
                raise ValueError("Select an available auxiliary target")
        elif key=="aux_path":
            if not isinstance(value,str) or len(value)>1024 or (value and
                    (not Path(value).is_absolute() or any(ord(c)<32 for c in value))):
                raise ValueError("Provide the absolute trusted bundle folder")
        elif key in ("index_files","index_mib"):
            integer(value, *((10,2000) if key=="index_files" else (1,32)))
        elif key=="host":
            from local import Ollama
            if not isinstance(value,str):
                raise ValueError("Invalid address")
            Ollama(value)
        elif key=="windows_sandbox":
            if value not in ("mxc","elevated","unelevated"):
                raise ValueError("Unsupported Windows sandbox")
        elif key in ("models_dir","codex"):
            if not isinstance(value,str) or len(value)>1024 or any(ord(c)<32 for c in value):
                raise ValueError("Invalid location")
            if value:
                path=Path(value)
                if (not path.is_absolute() or value.startswith(("//",chr(92)*2)) or
                        path.resolve()!=path or not (path.is_dir() if key=="models_dir" else
                        path.is_file() and path.name.lower() in (("codex.exe",) if os.name=="nt" else ("codex",)))):
                    raise ValueError("Select an existing absolute local directory or trusted Codex executable")
        elif key=="performance":
            if value not in tuple(PRESETS):
                raise ValueError("Unknown performance profile")
        elif key=="theme":
            if value not in ("system","light","dark"):
                raise ValueError("Unknown theme")
        elif key in ("discovery_limit","discovery_timeout"):
            integer(value,*( (100,5000) if key=="discovery_limit" else (3,30) ))
        elif key in ("refresh","timeout"):
            integer(value,2 if key=="refresh" else 1,120 if key=="refresh" else 3600)
        elif key=="alternate_model":
            if value!="":
                model_id(value)
        elif key == "model":
            model_id(value)
        elif key in ("mode", "reasoning"):
            if value not in (("smart", "max", "hybrid","cloud","auto","local-first") if key == "mode" else ("auto", "low", "medium", "high")):
                raise ValueError("Invalid selection")
        elif key in ("context", "workers", "corrections", "keep_alive"):
            integer(value, *dict(context=(2048, 131072), workers=(1, 8),
                                 corrections=(0, 2), keep_alive=(1, 3600))[key])
        elif type(value) is not bool:
            raise ValueError("Expected switch")


def available_for_index(values,path):
    prefs=controls(values,path)
    return (values.get("enabled",True) and prefs.get("enabled",True)
            and prefs.get("tools",values.get("tools",False)) and projects.available(path,values))


def edit(state, values, action, changes):
    if action == "settings":
        validate(changes, GLOBAL)
        if "aux_path" in changes:
            import retrieval
            folder=changes["aux_path"]
            if folder and any(Path(folder).is_relative_to(Path(e["path"])) for e in entries(values)):
                raise ValueError("Keep the trusted runtime outside project roots")
            values["aux_digest"]=retrieval.fingerprint(folder) if folder else None
        if any(values.get(k,DEFAULTS[k])!=v for k,v in changes.items()):
            values["previous_preferences"]={k:(values.get(k) if values.get(k) is not None else DEFAULTS[k]) for k in changes}
        if changes.get("performance")=="gaming" and values.get("performance")!="gaming":
            values["before_gaming"]=values.get("performance","custom")
        values.update(changes)
        return
    if not isinstance(changes, dict):
        raise ValueError("Invalid change")
    if action=="authorize":
        batch=changes.get("items")
        if (set(changes)!={"items"} or not isinstance(batch,list) or not 1<=len(batch)<=12
                or any(not isinstance(item,dict) or set(item)!={"path","identity"} for item in batch)):
            raise ValueError("Review up to twelve separate read-only folders.")
        for item in batch:
            edit(state,values,"add",item)
        return
    rows = entries(values)
    grants = values.setdefault("profiles", {})
    prefs = values.setdefault("project_settings", {})
    policies = values.setdefault("profile_policy", {})
    ids = values.setdefault("identities", {})
    if action == "toggle":
        paths, enabled = changes.get("paths"), changes.get("enabled")
        if (type(enabled) is not bool or not isinstance(paths,list) or not paths
                or len(paths)>300 or set(changes)!={"paths","enabled"}):
            raise ValueError("Choose trusted projects")
        for path in paths:
            if not any(path==e["path"] for e in rows) or enabled and not projects.available(path,values):
                raise ValueError("Missing or replaced project. Forget it and review the new location.")
            prefs.setdefault(path,{})["enabled"]=enabled
        return
    path = changes.get("path")
    if not isinstance(path,str) or not path:
        raise ValueError("Choose a project directory")
    row = next((e for e in rows if e["path"] == path), None)
    if action == "add":
        if values.get("aux_path") and Path(values["aux_path"]).is_relative_to(Path(path)):
            raise ValueError("Keep the trusted runtime outside project roots")
        if row or set(changes) - {"path","profiles","fingerprint","identity"}:
            raise ValueError("Choose a new project")
        root = projects.workspace(path)
        if not projects.candidate(str(root),state):
            raise ValueError("Choose an individual project outside sensitive locations")
        conflict=projects.conflict(root,values)
        if conflict:
            raise ValueError("Trusted workspaces must not overlap. "+conflict)
        path = str(root)
        values.get("indexes",{}).pop(path,None)
        row = dict(path=path, write=False)
        rows.append(row)
        ids[path] = projects.identity(root)
        if "identity" in changes and changes["identity"] != ids[path]:
            raise ValueError("Directory changed. Review again.")
        report = profiles.detect(root)
        selected = changes.get("profiles",[])
        if (not isinstance(selected,list) or any(x not in report["recommended"] for x in selected)
                or selected and changes.get("fingerprint")!=report["fingerprint"]):
            raise ValueError("Profile evidence changed. Review again.")
        grants[path] = sorted(set(selected))
        policies[path] = dict(mode="auto",fingerprint=report["fingerprint"],denied=[])
    elif not row:
        raise ValueError("Unknown project")
    elif action=="rename":
        name=changes.get("name")
        if set(changes)!={"path","name"} or not isinstance(name,str) or len(name)>96 or not all(c.isprintable() for c in name):
            raise ValueError("Use up to 96 printable characters for this display name")
        values.setdefault("display_names",{})[path]=name.strip()
        return
    elif action=="index":
        if (set(changes)!={"path","enabled"} or type(changes["enabled"]) is not bool
                or changes["enabled"] and (not available_for_index(values,path))):
            raise ValueError("Choose an enabled, trusted project")
        values.setdefault("indexes",{})[path]=changes["enabled"]
        if changes["enabled"]:
            ids[path]=projects.identity(path)
    elif action == "remove":
        values.get("indexes",{}).pop(path,None)
        rows.remove(row)
        for group in (grants,prefs,policies,ids,values.get("display_names",{})):
            group.pop(path,None)
    elif action == "project":
        required = {"path", "enabled", "write", "profiles", "overrides"}
        if not required<=changes.keys() or changes.keys()-required-{"profile_mode","fingerprint","denied"}:
            raise ValueError("Incomplete project settings")
        validate({k: changes[k] for k in ("enabled", "write")}, {"enabled", "write"})
        validate(changes["overrides"], OVERRIDES)
        selected, denied = changes["profiles"],changes.get("denied",[])
        mode = changes.get("profile_mode","manual")
        if mode not in ("auto","manual","disabled") or any(not isinstance(group,list) or any(
                x not in profiles.PROFILES for x in group) for group in (selected,denied)):
            raise ValueError("Invalid test profiles")
        if not projects.available(path,values):
            raise ValueError("Missing or replaced project. Forget it before trusting another location.")
        report = profiles.detect(Path(path))
        if (mode=="auto" and "fingerprint" not in changes or
                changes.get("fingerprint",report["fingerprint"])!=report["fingerprint"]):
            raise ValueError("Profile evidence changed. Detect again.")
        policies[path]=dict(mode=mode, fingerprint=report["fingerprint"], denied=sorted(set(denied)))
        grants[path] = sorted(set(selected)-set(denied))
        row["write"] = changes["write"]
        prefs[path] = dict(enabled=changes["enabled"], **changes["overrides"])
        ids[path]=projects.identity(path)
    else:
        raise ValueError("Unknown action")
    values.update(workspace=rows[0]["path"] if rows else None,
                  allow_write=rows[0]["write"] if rows else False, additional=rows[1:])
    if rows:
        projects.registry(state, values, tolerate_missing=True)


def save(state, revision, action, changes):
    if state.parent/SETTINGS!=state/"settings.json":
        raise ValueError("Unexpected settings directory")
    with lock(state):
        values, current = load(state)
        if current != revision:
            raise ValueError("Settings changed. Refresh and retry.")
        edit(state, values, action, changes)
        values.update(schema=2, revision=uuid.uuid4().hex)
        home = state.parent
        before = {name: read(home / name) for name in (SETTINGS, OWNER)}
        owner = json.loads(before[OWNER]) if before[OWNER] else dict(owned={}, blocks={}, absent=[])
        data = encode(compatible(values) if owner.get("product") else values)
        owner["owned"][SETTINGS] = digest(data)
        transaction(home, {SETTINGS: data, OWNER: encode(owner)}, before, False)
        # Verify the committed bytes and ownership together before acknowledging a save.
        persisted,confirmed=load(state)
        if confirmed!=digest(data) or persisted!=values:
            raise ValueError("Could not verify the saved settings. Refresh and check the current values.")
        return confirmed

def device(resident):
    if not resident.get("resident"):
        return "Unloaded"
    if resident.get("gpu_offload") is False:
        return "CPU"
    if resident.get("gpu_offload"):
        return "GPU + CPU" if resident.get("cpu_offload") else "GPU"
    return "Unknown"


PRESETS = {"local-first":dict(mode="local-first",reasoning="auto",workers=1),
           "smart":dict(mode="smart",reasoning="auto",workers=1),
           "cloud-first":dict(mode="hybrid"),"cloud-only":dict(mode="cloud",auto_start=False),
           "auto":dict(mode="auto",reasoning="auto",workers=1),
           "balanced":dict(mode="smart",reasoning="auto",workers=1,keep_alive=300),
           "savings":dict(mode="max",reasoning="auto",workers=1),
           "quality":dict(mode="hybrid",reasoning="medium",workers=1),
           "gaming":{}, "battery":dict(mode="cloud",auto_start=False,idle=True,keep_alive=30),
           "custom":{}}


class Denied(ValueError):
    """The configured policy disallows this operation."""


def admission(values):
    if not values.get("enabled",True):
        raise Denied("Acceleration disabled")
    if values.get("paused_inference") or values.get("performance")=="gaming":
        raise Denied("Inference paused")
    if values.get("mode")=="cloud":
        raise Denied("Cloud Only disables local inference")
    if not values.get("gpu",True) and not values.get("cpu",True):
        raise Denied("No permitted inference device")

# Kept in the verified runtime so a marketplace path cannot supply instructions.
ROUTING = """## Local work
For substantial routine work, delegate the objective first with absolute cwd and original requirements. Use local_read for no-shell analysis and proposed file scope, delegate_ollama_agent for sandbox work with explicit expected_files for writes, inspect_workspace for approved checks. Review evidence and diffs once. Skip trivial work, unavailable tools and denials. Never grant access, send secrets, retry edits or repeat verified work. Keep architecture, security and hard debugging primary."""


def policy(state,revision,enabled):
    """Edit only an exact, owned block. Never infer ownership from a marker."""
    with lock(state):
        if type(enabled) is not bool or load(state)[1]!=revision or not registered(state,True):
            raise ValueError("Refresh the active plugin first")
        home=state.parent
        name="AGENTS.md"
        before={key:read(home/key) for key in (OWNER,name)}
        owner=json.loads(before[OWNER])
        content=before[name] or b""
        content.decode("utf-8-sig")
        previous=owner["blocks"].pop(name,None)
        if previous:
            if content.count(previous.encode())!=1:
                raise ValueError("Local instructions changed. Review your edits before continuing.")
            content=content.replace(previous.encode(),b"",1)
        if b"codex-ollama-bridge managed" in content:
            raise ValueError("Foreign policy marker. Review the existing installation.")
        if enabled:
            block="\n\n<!-- BEGIN codex-ollama-bridge managed -->\n"+ROUTING+"\n<!-- END codex-ollama-bridge managed -->\n"
            content+=block.encode()
            owner["blocks"][name]=block
        transaction(home,{name:content,OWNER:encode(owner)},before,False)
        return "Routing instructions updated. Start a new conversation."
