"""Allow only installed local roots and plain paths below them."""

import os
from pathlib import Path
import stat


def plain(path):
    path = Path(path)
    if ".." in path.parts or (os.name == "nt" and (
            path.drive.startswith("\\") or any(":" in p or p.endswith((" ", "."))
                                                 for p in path.parts[1:]))):
        raise ValueError("Invalid local path")
    if os.name == "nt" and (os.path.isreserved(path) if hasattr(os.path, "isreserved")
                            else path.is_reserved()):
        raise ValueError("Reserved Windows path")
    for item in (*reversed(path.parents), path):
        st = item.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked paths are not permitted")
    resolved = path.resolve(strict=True)
    if path != resolved:
        raise ValueError("Use the canonical path")
    return resolved


def workspace(root, cwd=None):
    base = Path(root)
    if not base.is_absolute():
        raise ValueError("An absolute workspace root is required")
    target = base / (cwd or ".")
    if base == Path(base.anchor) or not target.is_relative_to(base):
        raise ValueError("Working directory outside permitted workspace")
    plain(base)
    target = plain(target)
    if not target.is_dir():
        raise ValueError("Expected project directory")
    return target


def registry(state, settings, *, tolerate_missing=False):
    projects = {}
    home = state.parent.resolve()
    for entry in [{"path": settings["workspace"], "write": settings.get("allow_write")},
                  *settings.get("additional", [])]:
        root = Path(entry["path"])
        if tolerate_missing and not available(root, settings):
            continue
        root = workspace(root)
        if (Path.home().resolve().is_relative_to(root) or any(p.lower() in (".git", ".ssh", ".codex", ".aws", ".gnupg", ".azure", ".kube", ".password-store", ".config", ".docker")
                                                for p in root.parts)):
            raise ValueError("Choose an individual project outside sensitive directories")
        if home.is_relative_to(root) or root.is_relative_to(home):
            raise ValueError("Keep the workspace separate from CODEX_HOME")
        if any(root.is_relative_to(p) or p.is_relative_to(root) for p in projects):
            raise ValueError("Trusted workspaces must not overlap")
        projects[root] = entry.get("write") is True
    return projects


def update(values, options):
    """Keep the original single-root settings format usable on upgrades."""
    primary = values.get("workspace")
    extra = values.get("additional", [])
    if options.add_workspace or options.remove_workspace:
        if not primary:
            raise ValueError("Install a primary workspace first")
        entries = [{"path": primary, "write": values["allow_write"]}, *extra]
        path = Path(options.add_workspace or options.remove_workspace)
        if not path.is_absolute():
            raise ValueError("Specify an absolute workspace")
        match = next((e for e in entries if Path(e["path"]) == path), None)
        if options.remove_workspace:
            if not match or len(entries) == 1:
                raise ValueError("Unknown or last workspace. Uninstall to remove the last root.")
            entries.remove(match)
        elif match:
            if options.allow_write is not None:
                match["write"] = options.allow_write
        else:
            entries.append({"path": str(workspace(path)), "write": options.allow_write is True})
        values.update(workspace=entries[0]["path"], allow_write=entries[0]["write"],
                      additional=entries[1:])
    else:
        path = options.workspace or primary or str(Path.cwd())
        new = workspace(Path(path).absolute())
        if primary and new != Path(primary):
            values["allow_write"] = False
        values["workspace"] = str(new)
        if options.allow_write is not None:
            values["allow_write"] = options.allow_write


# Project inventory uses the CLI's negotiated app-server schema. Never read threads.
def metadata(state, method, override=None):
    import json
    import subprocess
    import threading
    from runtime import HIDDEN, codex_binary

    if method not in ("project/list", "account/rateLimits/read"):
        raise ValueError("Unsupported metadata request")
    env = dict(os.environ, CODEX_HOME=str(state.parent))
    with subprocess.Popen([codex_binary(override), "app-server", "--stdio"], cwd=state,
                          env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=HIDDEN) as proc:
        def send(**frame):
            proc.stdin.write(json.dumps(frame).encode()+b"\n")
            proc.stdin.flush()

        def call(seq, action, params):
            send(id=seq, method=action, params=params)
            for _ in range(64):
                line = proc.stdout.readline(2 << 20)
                if not line.endswith(b"\n"):
                    break
                msg = json.loads(line)
                if "method" in msg and "id" in msg:
                    send(id=msg["id"], error={"code":-32601, "message":"Unsupported"})
                elif msg.get("id") == seq:
                    if "result" in msg:
                        return msg["result"]
                    break
            raise ValueError("Host metadata unavailable")

        timer = threading.Timer(9, proc.kill)
        timer.start()
        try:
            call(1, "initialize", dict(clientInfo=dict(name="accelerator_inventory", version="1.0"),
                                       capabilities=dict(experimentalApi=True)))
            send(method="initialized", params={})
            if method == "account/rateLimits/read":
                data = call(2, method, {}).get("rateLimits") or {}
                return [{k:w.get(k) for k in ("windowDurationMins","usedPercent","resetsAt")}
                        for w in (data.get("primary"), data.get("secondary")) if isinstance(w,dict)]
            cursor, found = None, []
            for seq in range(2, 6):
                page = call(seq, method, dict(limit=50,cursor=cursor))
                for item in page["data"]:
                    found.extend((root["path"], item.get("recencyAt")) for root in item["roots"][:16])
                cursor = page.get("nextCursor")
                if not cursor:
                    break
            return found[:200]
        finally:
            timer.cancel()
            proc.stdin.close()
            try:
                proc.wait(1)
            except subprocess.TimeoutExpired:
                proc.kill()


def candidate(path, state):
    if not isinstance(path, str) or not path or len(path)>2048 or any(ord(c)<32 for c in path):
        return False
    root = Path(path)
    return (root.is_absolute() and not root.drive.startswith("\\") and ".." not in root.parts
            and not Path.home().is_relative_to(root) and not state.parent.is_relative_to(root)
            and not root.is_relative_to(state.parent) and root != Path(root.anchor)
            and not any(p.lower() in (".git",".ssh",".codex",".aws",".gnupg",".azure",".kube",
                                      ".password-store",".config",".docker") for p in root.parts))


def observe(state, cwd):
    import json
    import time
    from runtime import lease
    from storage import read, replace, encode
    if not candidate(cwd,state):
        return
    path = state/"observed.json"
    try:
        with lease(state/"observed.lock"):
            data = json.loads(read(path) or b"{}")
            key = os.path.normcase(str(Path(cwd)))
            now = int(time.time())
            if now - data.get(key,{}).get("recent",0) < 300:
                return
            data.pop(key,None)
            data[key] = dict(path=str(Path(cwd)), recent=now)
            replace(path, encode(dict(list(data.items())[-100:])))
    except (OSError,ValueError,TypeError,AttributeError):
        pass


def inventory(state, override):
    import json
    import tomllib
    from storage import read
    found = {}
    def add(raw, source, recent=None):
        if candidate(raw,state) and len(found)<300:
            root = Path(raw)
            found.setdefault(root, dict(path=str(root), source=source, recent=recent))
    try:
        for path, recent in metadata(state,"project/list",override):
            add(path, "Codex", recent)
        status = "Codex project list and observed directories"
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        status = "Host list unavailable · using configuration and observed directories"
    try:
        for row in json.loads(read(state/"observed.json") or b"{}").values():
            add(row["path"],"Observed",row["recent"])
        for path in tomllib.loads((read(state.parent/"config.toml") or b"").decode("utf-8-sig")).get("projects",{}):
            add(path,"Configured")
    except (ValueError,TypeError,KeyError,OSError,AttributeError):
        pass
    return found,status


def identity(path):
    info = workspace(path).stat()
    return f"{info.st_dev}:{info.st_ino}"


def available(path, values):
    try:
        actual = identity(path)
        return values.get("identities",{}).get(str(path),actual) == actual
    except (ValueError,OSError):
        return False
