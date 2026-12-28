"""Installer and operator commands shared by Windows and Linux (Python 3.11+)."""

import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "plugins/codex-local-accelerator/runtime"))
from local import DEFAULT_CONTEXT, DEFAULT_HOST, DEFAULT_MODEL, Ollama, hardware, statistics
from runtime import codex_binary, executable, lease, worker_slot
import sessions
import profiles
import projects
import workloads
from worker import Worker, workspace

STATE = "ollama-bridge"
ARCHIVE = "ollama-bridge-backups"
SHARED = ("config.toml", "AGENTS.md")
MODULES = ("ollama_bridge.py", "local.py", "worker.py", "runtime.py", "workloads.py", "projects.py", "checks.py", "sessions.py", "changes.py", "profiles.py")
POLICIES = {"smart": "AGENTS.smart.md", "max": "AGENTS.md", "hybrid": "AGENTS.hybrid.md"}
ROLES = ("default", "explorer", "worker")
FILES = (*SHARED, *(f"agents/{name}.toml" for name in ROLES),
         *(f"{STATE}/{name}" for name in MODULES), f"{STATE}/settings.json")
OWNER = f"{STATE}/installed.json"


def read(path):
    if path.is_symlink() or getattr(path.lstat() if path.exists() else None,
                                    "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Refusing linked file {path.name}")
    if path.exists() and path.stat().st_nlink != 1:
        raise ValueError(f"Refusing hard-linked file {path.name}")
    return path.read_bytes() if path.exists() else None


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def replace(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        if path.exists():
            temporary.chmod(stat.S_IMODE(path.stat().st_mode))
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def encode(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def block(name, body):
    marker = "codex-ollama-bridge managed"
    start, end = [f"# {tag} {marker}" if name == "config.toml" else f"<!-- {tag} {marker} -->"
                  for tag in ("BEGIN", "END")]
    return f"\n\n{start}\n{body.strip()}\n{end}\n".encode()


def base_file(name, current, previous):
    content = current or b""
    content.decode("utf-8-sig")
    if previous:
        managed = previous["blocks"][name].encode()
        if content.count(managed) != 1:
            raise ValueError(f"Managed block changed in {name}. Review it before continuing.")
        content = content.replace(managed, b"", 1)
    if b"codex-ollama-bridge managed" in content:
        raise ValueError(f"Unrecognized managed block in {name}")
    return content


def config(data):
    try:
        return tomllib.loads((data or b"").decode("utf-8-sig"))
    except tomllib.TOMLDecodeError:
        raise ValueError("Invalid or conflicting config.toml. No merge performed.") from None


def plan(home, options):
    previous = read(home / OWNER)
    owner = json.loads(previous) if previous else {}
    desired = {}
    original = {}
    for name in SHARED:
        original[name] = read(home / name)
        desired[name] = base_file(name, original[name], owner)
    parsed = config(desired["config.toml"])
    if "ollama_bridge" in parsed.get("mcp_servers", {}):
        raise ValueError("Existing unmanaged ollama_bridge registration. Review it manually.")
    absent = owner.get("absent", [k for k in SHARED if original[k] is None])
    for name, fingerprint in owner.get("owned", {}).items():
        if name not in FILES or name in SHARED or digest(read(home / name)) != fingerprint:
            raise ValueError(f"Managed file changed. Review {name} before continuing.")
        desired[name] = None
    if options.action == "uninstall":
        if not owner:
            return {}
        for name in absent:
            if name in SHARED and not desired[name]:
                desired[name] = None
        desired[OWNER] = None
        return desired

    state = home / STATE
    old = json.loads(read(state / "settings.json")) if owner else {}
    values = {"model": DEFAULT_MODEL, "context": DEFAULT_CONTEXT, "workers": 1,
              "timeout": 900, "mode": "smart", "host": DEFAULT_HOST,
              "windows_sandbox": "elevated", "allow_write": False, "tools": False,
              "sessions": False, "corrections": 0, "keep_alive": 300, "reasoning": "auto", **old}
    if options.production:
        if not old and not options.workspace:
            raise ValueError("Provide the first trusted project explicitly")
        values.update(mode="smart", model=DEFAULT_MODEL, reasoning="auto", context=32768, workers=1,
                      tools=True, corrections=1, keep_alive=300, sessions=False, windows_sandbox=(
                          "mxc" if old.get("windows_sandbox") == "mxc" else "elevated"))
    projects.update(values, options)
    profiles.configure(values, options)
    for key in (*values, "codex"):
        if key in ("workspace", "allow_write", "additional", "profiles"):
            continue
        if (value := getattr(options, key, None)) is not None:
            values[key] = value
    worker = Worker(state, values)
    print("Workspace:", worker.root, "| Policy:", values["mode"], "| Model:", worker.model)
    for project, write in worker.projects.items():
        print("Trusted:", project, "workspace-write" if write else "read-only")
    print("Codex:", codex_binary(worker.override))
    print("Ollama:", executable("ollama") or "CLI not found. Start a local server before use.")
    print("Existing config:", original["config.toml"] is not None,
          "| Existing servers:", len(parsed.get("mcp_servers", {})))
    print(json.dumps(hardware(), ensure_ascii=False))
    files = {f"{STATE}/{name}": (ROOT / "plugins/codex-local-accelerator/runtime" / name).read_bytes() for name in MODULES}
    files[f"{STATE}/settings.json"] = encode(values)
    if values["mode"] == "hybrid":
        for role in ROLES:
            name = f"agents/{role}.toml"
            if name in desired or read(home / name) is None:
                files[name] = (ROOT / name).read_bytes()
    for name in files:
        if name not in desired and read(home / name) is not None:
            raise ValueError(f"Refusing to overwrite unmanaged {name}")
    desired.update(files)
    args = ["-I", "-B", "-S", str(state / "ollama_bridge.py")]
    snippet = (
        "[mcp_servers.ollama_bridge]\n"
        f"command = {json.dumps(sys.executable, ensure_ascii=False)}\n"
        f"args = {json.dumps(args, ensure_ascii=False)}\n"
        f"tool_timeout_sec = {worker.timeout + 60}"
    )
    policy = (ROOT / POLICIES[values["mode"]]).read_text(encoding="utf-8")
    blocks = {"config.toml": block("config.toml", snippet), "AGENTS.md": block("AGENTS.md", policy)}
    for name in SHARED:
        desired[name] += blocks[name]
    merged = config(desired["config.toml"])
    merged["mcp_servers"].pop("ollama_bridge")
    if "mcp_servers" not in parsed:
        del merged["mcp_servers"]
    if parsed != merged:
        raise ValueError("Configuration merge changed unrelated settings")
    desired[OWNER] = encode({"absent": absent, "blocks": {k: v.decode() for k, v in blocks.items()},
                             "owned": {k: digest(v) for k, v in files.items()}})
    return desired


def transaction(home, desired, before, dry):
    changed = {k: v for k, v in desired.items() if v != before[k]}
    if not changed:
        print("Already up to date.")
        return
    print("Planned files:", ", ".join(changed))
    if dry:
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    backup = home / ARCHIVE / stamp
    backup.mkdir(mode=0o700)
    manifest = {}
    for name, data in changed.items():
        old = before[name]
        if old is not None:
            replace(backup / name, old)
        manifest[name] = [digest(old), digest(data)]
    replace(backup / "manifest.json", encode(manifest))
    print("Backup:", backup)
    applied = []
    try:
        for name, data in changed.items():
            if read(home / name) != before[name]:
                raise ValueError(f"Concurrent edit to {name}. Retry when idle.")
            replace(home / name, data)
            applied.append(name)
        replace(backup / "complete", b"")
    except BaseException:
        for name in reversed(applied):
            if read(home / name) == changed[name]:
                replace(home / name, before[name])
        raise


def rollback(home, before, stamp, dry):
    folder = home / ARCHIVE
    snapshots = sorted(p for p in folder.glob("*Z") if not (p / "restored").exists()
                       and (p / "manifest.json").exists())
    if not snapshots or (stamp and snapshots[-1].name != stamp):
        raise ValueError("No matching latest backup. Restore in reverse order.")
    backup = snapshots[-1]
    manifest = json.loads(read(backup / "manifest.json"))
    restore = {}
    for name, (old, new) in manifest.items():
        if name not in before or digest(before[name]) not in (old, new):
            raise ValueError(f"Rollback would overwrite a later edit to {name}")
        data = read(backup / name)
        if digest(data) != old:
            raise ValueError("Backup integrity check failed")
        if digest(before[name]) != old:
            restore[name] = data
    print("Restore:", backup, ", ".join(restore))
    if dry:
        return
    # Retrying after an interruption accepts either side of each verified change.
    for name, data in restore.items():
        if read(home / name) != before[name]:
            raise ValueError("Concurrent edit during rollback")
        replace(home / name, data)
    replace(backup / "restored", b"")


def maintain(home, options):
    for name in (STATE, ARCHIVE, "agents"):
        path = home / name
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(f"Refusing linked directory {name}")
    with contextlib.ExitStack() as stack:
        if not options.dry_run:
            (home / ARCHIVE).mkdir(parents=True, exist_ok=True, mode=0o700)
            stack.enter_context(lease(home / ARCHIVE / "maintenance.lock"))
            if (home / STATE).exists():
                stack.enter_context(worker_slot(home / STATE, 8, True))
        before = {name: read(home / name) for name in (*FILES, OWNER)}
        if options.action == "rollback":
            rollback(home, before, options.backup, options.dry_run)
        else:
            transaction(home, plan(home, options), before, options.dry_run)


def inspect_service(home, options):
    state = home / STATE
    settings = json.loads(read(state / "settings.json") or b"{}")
    api = Ollama(options.host or settings.get("host", DEFAULT_HOST))
    model = options.model or settings.get("model", DEFAULT_MODEL)
    if options.action == "diagnostics":
        print(json.dumps({"installed": (home / OWNER).exists(), "home": str(home),
                          "ollama": executable("ollama"), "endpoint": api.url,
                          "statistics": statistics(state), **hardware()}, indent=2))
        print("Codex:", codex_binary(settings.get("codex")))
        print("Local tags:", api.models())
        print("Verified:", api.verify(model), api.residency(model))
    else:
        if not (home / OWNER).is_file():
            raise ValueError("Install the bridge before benchmarking")
        with worker_slot(state, 8, True):
            for size in options.contexts or [settings.get("context", DEFAULT_CONTEXT)]:
                if options.retrieval:
                    for effort in options.retrieval:
                        result = api.benchmark(model, size, effort=effort)
                        statistics(state, "retrieval", result)
                        print(json.dumps(result), flush=True)
                    continue
                for case in (workloads.CASES if options.suite else [None]):
                    result = api.benchmark(model, size, case)
                    statistics(state, "suite" if case else "benchmark", result)
                    print(json.dumps(result), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prerequisites", "install", "uninstall", "rollback", "diagnostics", "benchmark", "cache"])
    parser.add_argument("--home", default=os.getenv("CODEX_HOME") or str(Path.home() / ".codex"))
    roots = parser.add_mutually_exclusive_group()
    for flag in ("workspace", "add-workspace", "remove-workspace"):
        roots.add_argument("--" + flag)
    roots.add_argument("--list-workspaces", action="store_true")
    for flag in ("tools", "sessions"):
        parser.add_argument("--" + flag, action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--reasoning", choices=["auto", "low", "medium", "high"])
    parser.add_argument("--mode", choices=POLICIES)
    parser.add_argument("--allow-write", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--windows-sandbox", choices=["elevated", "unelevated", "mxc"])
    for key in ("backup", "host", "model", "codex"):
        parser.add_argument("--" + key)
    for key in ("workers", "context", "timeout", "corrections", "keep-alive"):
        parser.add_argument("--" + key, type=int)
    probes = parser.add_mutually_exclusive_group()
    probes.add_argument("--suite", action="store_true")
    probes.add_argument("--retrieval", nargs="+", choices=("low", "medium", "high"))
    parser.add_argument("--contexts", nargs="+", type=int)
    parser.add_argument("--production", action="store_true")
    parser.add_argument("--profiles", nargs="+")
    parser.add_argument("--clear", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    options = parser.parse_args()
    if options.action == "prerequisites":
        print(json.dumps({key: bool(executable(key)) for key in ("codex", "ollama")}))
        return
    home = Path(options.home).expanduser().resolve()
    if options.action == "cache":
        state = home / STATE
        if not state.is_dir() or state.resolve() != state or options.dry_run:
            raise ValueError("Expected installed bridge directory and no dry-run")
        root = workspace(options.workspace) if options.workspace else None
        with worker_slot(state, 8, True):
            print(json.dumps(sessions.cache_info(state, root, options.clear)))
        return
    if options.list_workspaces:
        settings = json.loads(read(home / STATE / "settings.json") or b"{}")
        if settings:
            print("Primary:", settings["workspace"], "write:", settings.get("allow_write", False))
            for item in settings.get("additional", []):
                print("Additional:", item["path"], "write:", item["write"])
        else:
            print("No installation found")
        return
    if options.action in ("diagnostics", "benchmark"):
        inspect_service(home, options)
    else:
        maintain(home, options)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Bridge: {error}")
