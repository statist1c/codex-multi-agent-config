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
from storage import encode, digest, read, replace, transaction, timestamp

MARKET = "accelerator-installed"
PLUGIN = control.LOCAL_PLUGIN
VERSION = control.VERSIONS["product"]
FILES = (*manage.FILES, manage.OWNER)


def cli(home, *args):
    prefs = json.loads(read(home/control.SETTINGS) or b"{}")
    proc = subprocess.run([codex_binary(prefs.get("codex")), "plugin", *args, "--json"],
                          cwd=home, env=dict(os.environ, CODEX_HOME=str(home)),
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=60, creationflags=HIDDEN)
    if proc.returncode:
        raise ValueError(f"Codex plugin {args[0]} failed. Check CLI, permissions and marketplace.")
    return json.loads(proc.stdout)


def smoke(home, adapter, version=VERSION):
    # Exercise the actual stdio protocol from the installed plugin cache.
    requests = [dict(jsonrpc="2.0", id=1, method="initialize", params={"protocolVersion":"2025-11-25"}),
                dict(jsonrpc="2.0", id=2, method="tools/list", params={})]
    result = subprocess.run([sys.executable, "-I", "-B", "-S", str(adapter)],
        input="".join(json.dumps(item)+"\n" for item in requests), timeout=15, capture_output=True,
        encoding="utf-8", cwd=home, creationflags=HIDDEN, env=dict(os.environ, CODEX_HOME=str(home)))
    frames = [json.loads(line)["result"] for line in result.stdout.splitlines()]
    required={"get_accelerator_status","delegate_ollama_agent","open_accelerator_dashboard"}
    if tuple(map(int,version.split("-")[0].split("."))) >= (2,5,0):
        required.add("local_read")
    if (result.returncode or len(frames) != 2 or frames[0]["serverInfo"]["version"] != version
            or not required
            <= {entry["name"] for entry in frames[1]["tools"]}):
        raise ValueError("Bridge handshake failed. Repair the matching package.")


def activate(home, source, version=VERSION):
    if MARKET not in manage.config(read(home/"config.toml")).get("marketplaces", {}):
        response = cli(home, "marketplace", "add", str(source))
        if response["marketplaceName"] != MARKET:
            raise ValueError("Unexpected marketplace")
    data = cli(home, "add", PLUGIN)
    target = home / "plugins/cache" / MARKET / "codex-local-accelerator" / version
    if data["version"] != version or Path(data["installedPath"]).resolve() != target:
        raise ValueError("Plugin cache layout or version mismatch")
    manifest=source/"plugins"/"codex-local-accelerator"
    if target.resolve()!=target or json.loads(read(manifest/"plugin.json"))["version"]!=version:
        raise ValueError("Unexpected marketplace version or redirected plugin cache")
    for path in manifest.rglob("*"):
        if not path.is_file():
            continue
        cached=target/path.relative_to(manifest)
        if cached.resolve()!=cached or read(cached)!=read(path):
            raise ValueError("Installed plugin differs from the verified marketplace. Repair with Codex closed.")
    listed=cli(home,"list","-m",MARKET)["installed"]
    rows=[row for row in listed if row["pluginId"]==PLUGIN]
    if (len(rows)!=1 or rows[0].get("version")!=version or not rows[0].get("enabled")
            or Path(rows[0]["source"]["path"]).resolve()!=manifest.resolve()):
        raise ValueError("Codex did not select the expected local plugin. Close Codex and repair.")
    smoke(home, target / "bootstrap.py",version)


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


def legacy_restore(home, before):
    """Validate the migration snapshot and refuse to discard later user edits."""
    import re
    meta = json.loads(before[manage.OWNER])
    stamp = meta["product"].get("legacy", "")
    if not stamp or not re.fullmatch(r"[0-9]{8}T[0-9]{6}\.[0-9]{6}Z", stamp):
        raise ValueError("No direct installation snapshot")
    folder = home/manage.ARCHIVE/stamp
    if folder.resolve() != folder or read(folder/"complete") != b"":
        raise ValueError("Incomplete migration")
    manifest = json.loads(read(folder/"manifest.json"))
    if not {"config.toml", manage.OWNER} <= manifest.keys():
        raise ValueError("Missing migration record")
    restored = {}
    for key, (old, new) in manifest.items():
        path = folder/key
        if key not in before or path.resolve() != path:
            raise ValueError("Invalid migration path")
        data = read(path)
        if digest(data) != old:
            raise ValueError("Invalid migration backup")
        if key == "config.toml":
            new = read(folder/"activated.sha256").decode("ascii")
        if key in (*manage.SHARED, control.SETTINGS) and digest(before[key]) != new:
            raise ValueError("Later configuration edits detected. Review the migration backup manually.")
        restored[key] = data
    prior = json.loads(restored[manage.OWNER])
    if not prior.get("blocks", {}).get("config.toml"):
        raise ValueError("No former direct registration")
    for name in meta["owned"]:
        if name not in prior["owned"]:
            restored[name] = None
    for name, fingerprint in prior["owned"].items():
        if name not in before or digest(restored.get(name, before[name])) != fingerprint:
            raise ValueError("Cannot reconstruct the complete former runtime")
    return restored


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
    if record.get("blocks") and (action == "uninstall" or not record.get("product")):
        for name in manage.SHARED:
            desired[name] = manage.base_file(name, before[name], record)
    if "ollama_bridge" in manage.config(desired.get("config.toml", before["config.toml"])).get("mcp_servers", {}):
        raise ValueError("Unmanaged bridge registration")
    if action == "rollback":
        return legacy_restore(home, before)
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
    if action == "install" and record.get("versions",{}).get("product") != VERSION:
        import projects
        for row in control.entries(values):
            key = row["path"]
            if key not in values.get("identities",{}):
                values.setdefault("identities",{})[key] = projects.identity(key) if projects.available(key,values) else "missing"
    manage.Worker(home/manage.STATE, values)
    desired[control.SETTINGS] = encode(control.compatible(values))
    payload=options.get("payload")
    versions=json.loads(payload["bridge/version.json"]) if payload else control.VERSIONS
    for module in manage.MODULES:
        key = f"{manage.STATE}/{module}"
        if key not in old and before[key] is not None:
            raise ValueError(f"Refusing unowned file {module}")
        desired[key] = payload.get("bridge/"+module) if payload else (ROOT / "bridge" / module).read_bytes()
    # Retain exactly one routing policy when importing an existing managed policy.
    blocks = dict(record.get("blocks", {}))
    blocks.pop("config.toml", None)
    if "AGENTS.md" in blocks:
        if "AGENTS.md" not in desired:
            desired["AGENTS.md"] = manage.base_file("AGENTS.md",before["AGENTS.md"],record)
        name=manage.POLICIES["smart"]
        policy = payload[str(name)].decode("utf-8") if payload else (ROOT/name).read_text(encoding="utf-8")
        managed = manage.block("AGENTS.md", policy)
        desired["AGENTS.md"] += managed
        blocks["AGENTS.md"] = managed.decode()
    record.update(versions=versions, blocks=blocks, product=dict(market=str(source), version=versions["product"], files=options.get("files", {}),
                                                          previous=options.get("previous"), legacy=options.get("legacy") or record.get("product",{}).get("legacy")))
    record.setdefault("absent", [])
    record.setdefault("owned", {}).update({name:digest(data) for name,data in desired.items()
                                           if name.startswith("ollama-bridge/")})
    for name,value in desired.items():
        if value is None:
            record["owned"].pop(name,None)
    desired[manage.OWNER] = encode(record)
    return desired


def apply(home, source, action, options=None, lock=True):
    """The CLI owns plugin cache and registration. Never edit private Codex databases."""
    home.mkdir(parents=True, exist_ok=True)
    state = control.safe_dir(home / manage.STATE)
    control.safe_dir(home/"agents")
    with (control.lock(state) if lock else contextlib.nullcontext()), (worker_slot(state, 8, True) if lock else contextlib.nullcontext()):
        before = {name:read(home/name) for name in FILES}
        prior = json.loads(before[manage.OWNER] or b"{}")
        options = dict(options or {})
        stamp = timestamp()
        migration = bool(prior.get("blocks", {}).get("config.toml"))
        if migration:
            options["legacy"] = stamp
        desired = plan(home, before, source, action, options)
        expected = unrelated(manage.config(desired.get("config.toml", before["config.toml"])))
        if action != "rollback":
            transaction(home, desired, before, False, stamp)
        try:
            if action == "rollback":
                uninstall_plugin(home)
                current = read(home/"config.toml")
                if unrelated(manage.config(before["config.toml"])) != manage.config(current):
                    raise ValueError("Codex changed unrelated settings")
                transaction(home, desired, {**before, "config.toml":current}, False)
                return
            if action == "uninstall":
                uninstall_plugin(home)
            else:
                if options.get("payload"):
                    activate(home,source,json.loads(options["payload"]["bridge/version.json"])["product"])
                else:
                    activate(home, source)
            active = read(home/"config.toml")
            if migration:
                replace(home/manage.ARCHIVE/stamp/"activated.sha256", digest(active).encode("ascii"))
            if unrelated(manage.config(active)) != expected:
                raise ValueError("Codex changed unrelated settings")
        except Exception:
            if action == "rollback":
                expected = unrelated(manage.config(before["config.toml"]))
            if not prior.get("product"):
                with contextlib.suppress(Exception):
                    uninstall_plugin(home)
            for name in dict.fromkeys([*desired, "config.toml"]):
                current = read(home/name)
                if current == before[name]:
                    continue
                if current == desired.get(name) or (name == "config.toml" and
                        unrelated(manage.config(current)) == expected):
                    replace(home/name, before[name])
            raise
