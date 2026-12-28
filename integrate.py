"""Coordinate the installed bridge with one CLI-managed local marketplace."""
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import manage
import control
import sync
from runtime import codex_binary, HIDDEN, worker_slot
from storage import encode, digest, read, replace, transaction

MARKET = "accelerator-installed"
PLUGIN = control.LOCAL_PLUGIN
VERSION = control.VERSIONS["product"]
FILES = (*manage.FILES, manage.OWNER)


def cli(home, *args):
    proc = subprocess.run([codex_binary(), "plugin", *args, "--json"],
                          cwd=home, env=dict(os.environ, CODEX_HOME=str(home)),
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=60, creationflags=HIDDEN)
    if proc.returncode:
        raise ValueError(f"Codex plugin {args[0]} failed. Check CLI, permissions and marketplace.")
    return json.loads(proc.stdout)


def smoke(home, adapter):
    # Exercise the actual stdio protocol from the installed plugin cache.
    requests = [dict(jsonrpc="2.0", id=1, method="initialize", params={"protocolVersion":"2025-11-25"}),
                dict(jsonrpc="2.0", id=2, method="tools/list", params={})]
    result = subprocess.run([sys.executable, "-I", "-B", "-S", str(adapter)],
        input="".join(json.dumps(item)+"\n" for item in requests), timeout=15, capture_output=True,
        encoding="utf-8", cwd=home, creationflags=HIDDEN, env=dict(os.environ, CODEX_HOME=str(home)))
    frames = [json.loads(line)["result"] for line in result.stdout.splitlines()]
    if (result.returncode or len(frames) != 2 or frames[0]["serverInfo"]["version"] != VERSION
            or not {"get_accelerator_status", "delegate_ollama_agent", "open_accelerator_dashboard"}
            <= {entry["name"] for entry in frames[1]["tools"]}):
        raise ValueError("Bridge handshake failed. Repair the matching package.")


def activate(home, source):
    if MARKET not in manage.config(read(home/"config.toml")).get("marketplaces", {}):
        response = cli(home, "marketplace", "add", str(source))
        if response["marketplaceName"] != MARKET:
            raise ValueError("Unexpected marketplace")
    data = cli(home, "add", PLUGIN)
    target = home / "plugins/cache" / MARKET / "codex-local-accelerator" / VERSION
    if data["version"] != VERSION or Path(data["installedPath"]).resolve() != target:
        raise ValueError("Plugin cache layout or version mismatch")
    smoke(home, target / "bootstrap.py")


def uninstall_plugin(home):
    cfg = manage.config(read(home/"config.toml"))
    if PLUGIN in cfg.get("plugins", {}):
        cli(home, "remove", PLUGIN)
    if MARKET in cfg.get("marketplaces", {}):
        cli(home, "marketplace", "remove", MARKET)


def unrelated(cfg):
    for name, key in (("plugins", PLUGIN), ("marketplaces", MARKET)):
        if name in cfg:
            cfg[name].pop(key, None)
            if not cfg[name]:
                cfg.pop(name)
    return cfg


def plan(home, before, source, action, options):
    cfg = manage.config(before["config.toml"])
    record = json.loads(before[manage.OWNER] or b"{}")
    old = record.get("owned", {})
    if cfg.get("plugins", {}).get(control.PLUGIN, {}).get("enabled"):
        raise ValueError("Disable the marketplace preview first. Your data will be preserved.")
    if (MARKET in cfg.get("marketplaces", {}) or PLUGIN in cfg.get("plugins", {})) and not record.get("product"):
        raise ValueError("Existing unmanaged registration. No changes made.")
    if MARKET in cfg.get("marketplaces", {}):
        entry = cfg["marketplaces"][MARKET]
        location = Path(entry["source"].removeprefix("\\\\?\\"))
        if entry.get("source_type") != "local" or location.resolve() != Path(record["product"]["market"]):
            raise ValueError("Marketplace ownership mismatch")
    if action == "uninstall" and not record.get("product"):
        raise ValueError("No owned product to uninstall")
    if record.get("product") and Path(record["product"]["market"]) != source:
        raise ValueError("Use the existing installation location")
    if not record and before[control.SETTINGS]:
        raise ValueError("Unmanaged settings. Restore ownership metadata first.")
    for name, expected in old.items():
        if name not in before or not name.startswith("ollama-bridge/") and not name.startswith("agents/"):
            raise ValueError("Unknown ownership entry")
        if digest(before[name]) != expected and not (
                action == "repair" and name.startswith("ollama-bridge/") and name != control.SETTINGS):
            raise ValueError("Managed file changed. Use Repair for runtime damage.")
    desired = {}
    if record.get("blocks"):
        for name in manage.SHARED:
            desired[name] = manage.base_file(name, before[name], record)
    if "ollama_bridge" in manage.config(desired.get("config.toml", before["config.toml"])).get("mcp_servers", {}):
        raise ValueError("Unmanaged bridge registration")
    if action == "uninstall":
        for name in old:
            if name != control.SETTINGS:
                desired[name] = None
        desired[manage.OWNER] = encode(dict(owned={control.SETTINGS: old[control.SETTINGS]}, blocks={}, absent=[]))
        return desired
    values, _ = control.load(home/manage.STATE)
    if not record:
        values.update(schema=2, context=options.get("context", 16384))
    for key in ("auto_start", "models_dir", "host"):
        if options.get(key) is not None:
            values[key] = options[key]
    if values.get("models_dir") and not Path(values["models_dir"]).is_dir():
        raise ValueError("Existing model library unavailable")
    manage.Worker(home/manage.STATE, values)
    desired[control.SETTINGS] = encode(values)
    for module in manage.MODULES:
        key = f"{manage.STATE}/{module}"
        if key not in old and before[key] is not None:
            raise ValueError(f"Refusing unowned file {module}")
        desired[key] = (ROOT / "bridge" / module).read_bytes()
    record.update(versions=control.VERSIONS, blocks={}, product=dict(market=str(source), version=VERSION, files=options.get("files", {}),
                                                          previous=options.get("previous")))
    record.setdefault("absent", [])
    record.setdefault("owned", {}).update({name:digest(data) for name,data in desired.items()
                                           if name.startswith("ollama-bridge/")})
    desired[manage.OWNER] = encode(record)
    return desired


def apply(home, source, action, options=None, lock=True):
    """The CLI owns plugin cache and registration. Never edit private Codex databases."""
    home.mkdir(parents=True, exist_ok=True)
    state = control.safe_dir(home / manage.STATE)
    control.safe_dir(home/"agents")
    with (control.lock(state) if lock else contextlib.nullcontext()), (worker_slot(state, 8, True) if lock else contextlib.nullcontext()):
        before = {name:read(home/name) for name in FILES}
        desired = plan(home, before, source, action, options or {})
        expected = unrelated(manage.config(desired.get("config.toml", before["config.toml"])))
        transaction(home, desired, before, False)
        try:
            if action == "uninstall":
                uninstall_plugin(home)
            else:
                activate(home, source)
            if unrelated(manage.config(read(home/"config.toml"))) != expected:
                raise ValueError("Codex changed unrelated settings")
        except Exception:
            if not json.loads(before[manage.OWNER] or b"{}").get("product"):
                with contextlib.suppress(Exception):
                    uninstall_plugin(home)
            for name in [*desired, "config.toml"]:
                current = read(home/name)
                if current == before[name]:
                    continue
                if current == desired.get(name) or (name == "config.toml" and
                        unrelated(manage.config(current)) == expected):
                    replace(home/name, before[name])
            raise
