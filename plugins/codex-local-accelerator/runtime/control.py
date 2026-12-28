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

PLUGIN = "codex-local-accelerator@statist1c-local"
SETTINGS = "ollama-bridge/settings.json"
OWNER = "ollama-bridge/installed.json"
DEFAULTS = dict(enabled=True, mode="smart", model=DEFAULT_MODEL, context=16384,
                workers=1, reasoning="auto", corrections=1, keep_alive=300,
                tools=True, sessions=False, auto_start=False, idle=True,
                windows_sandbox="mxc", host=DEFAULT_HOST, profiles={})
OVERRIDES = {"mode", "reasoning", "corrections", "context", "tools"}
GLOBAL = OVERRIDES | {"enabled", "workers", "keep_alive", "sessions", "auto_start", "idle", "model"}


def project_id(root):
    return hashlib.sha256(os.fsencode(os.path.normcase(str(root)))).hexdigest()[:24]


def plugin_state(runtime):
    # The cache location identifies custom homes even when MCP strips CODEX_HOME.
    package = runtime.parent
    if (package.parent.name != PLUGIN.split("@")[0] or package.parents[1].name != "statist1c-local"
            or package.parents[2].name != "cache" or package.parents[3].name != "plugins"):
        raise ValueError("Install through the statist1c-local marketplace")
    return package.parents[4] / "ollama-bridge"


def safe_dir(path):
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("Refusing redirected state")
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def lock(state):
    return lease(safe_dir(state.parent / ARCHIVE) / "maintenance.lock")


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
    return values, digest(raw)


def registered(state, plugin):
    raw = read(state.parent / "config.toml") or b""
    config = tomllib.loads(raw.decode("utf-8-sig"))
    standalone = "ollama_bridge" in config.get("mcp_servers", {})
    enabled = config.get("plugins", {}).get(PLUGIN, {}).get("enabled", False)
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
        if key == "model":
            model_id(value)
        elif key in ("mode", "reasoning"):
            if value not in (("smart", "max", "hybrid") if key == "mode" else ("auto", "low", "medium", "high")):
                raise ValueError("Invalid selection")
        elif key in ("context", "workers", "corrections", "keep_alive"):
            integer(value, *dict(context=(2048, 131072), workers=(1, 8),
                                 corrections=(0, 2), keep_alive=(1, 3600))[key])
        elif type(value) is not bool:
            raise ValueError("Expected switch")


def edit(state, values, action, changes):
    if action == "settings":
        validate(changes, GLOBAL)
        values.update(changes)
        return
    if action not in ("add", "remove", "project") or not isinstance(changes, dict):
        raise ValueError("Unknown action")
    rows = entries(values)
    path = changes["path"]
    row = next((e for e in rows if e["path"] == path), None)
    if action == "add":
        if row or set(changes) != {"path"}:
            raise ValueError("Choose a new project")
        rows.append(dict(path=str(projects.workspace(path)), write=False))
    elif not row:
        raise ValueError("Unknown project")
    elif action == "remove":
        rows.remove(row)
        values.setdefault("profiles", {}).pop(path, None)
        values.setdefault("project_settings", {}).pop(path, None)
    else:
        if set(changes) != {"path", "enabled", "write", "profiles", "overrides"}:
            raise ValueError("Incomplete project settings")
        validate({k: changes[k] for k in ("enabled", "write")}, {"enabled", "write"})
        validate(changes["overrides"], OVERRIDES)
        selected = changes["profiles"]
        if not isinstance(selected, list) or any(x not in profiles.PROFILES for x in selected):
            raise ValueError("Invalid test profiles")
        values.setdefault("profiles", {})[path] = sorted(set(selected))
        row["write"] = changes["write"]
        values.setdefault("project_settings", {})[path] = dict(enabled=changes["enabled"], **changes["overrides"])
    values.update(workspace=rows[0]["path"] if rows else None,
                  allow_write=rows[0]["write"] if rows else False, additional=rows[1:])
    if rows:
        projects.registry(state, values)


def save(state, revision, action, changes):
    with lock(state):
        values, current = load(state)
        if current != revision:
            raise ValueError("Settings changed. Refresh and retry.")
        edit(state, values, action, changes)
        values.update(schema=2, revision=uuid.uuid4().hex)
        home = state.parent
        before = {name: read(home / name) for name in (SETTINGS, OWNER)}
        owner = json.loads(before[OWNER]) if before[OWNER] else dict(owned={}, blocks={}, absent=[])
        data = encode(values)
        owner["owned"][SETTINGS] = digest(data)
        transaction(home, {SETTINGS: data, OWNER: encode(owner)}, before, False)
