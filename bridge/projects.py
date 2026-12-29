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


# Only project and thread list metadata. Never request turns or thread/read.
def pages(call, method, limit, archived=False):
    cursor, seen, found = None, set(), []
    for seq in range(2, 102):
        params = dict(limit=50, cursor=cursor)
        if method=="thread/list":
            params.update(useStateDbOnly=True, archived=archived, sortKey="updated_at", modelProviders=[])
        page = call(seq, method, params)
        for item in page["data"]:
            recent = item.get("recencyAt") or item.get("updatedAt")
            paths = [item.get("cwd")] if method=="thread/list" else (r["path"] for r in item["roots"])
            for path in paths:
                if isinstance(path,str) and path:
                    if len(found)>=limit:
                        return found, True
                    title=item.get("name")
                    title=" ".join(title.split())[:96] if isinstance(title,str) else ""
                    found.append((path,recent,title) if title else (path,recent))
        cursor = page.get("nextCursor")
        if not cursor:
            return found, False
        if not isinstance(cursor,str) or cursor in seen or len(found)>=limit:
            break
        seen.add(cursor)
    return found, True


def metadata(state, method, override=None, *, limit=2000, timeout=12, archived=False, warnings=None):
    import json
    import subprocess
    import threading
    from runtime import HIDDEN, codex_binary

    if method not in ("project/list", "thread/list", "account/rateLimits/read"):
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

        timer = threading.Timer(timeout, proc.kill)
        timer.start()
        try:
            call(1, "initialize", dict(clientInfo=dict(name="accelerator_inventory", version="1.0"),
                                       capabilities=dict(experimentalApi=True)))
            send(method="initialized", params={})
            if method == "account/rateLimits/read":
                data = call(2, method, {}).get("rateLimits") or {}
                return [{k:w.get(k) for k in ("windowDurationMins","usedPercent","resetsAt")}
                        for w in (data.get("primary"), data.get("secondary")) if isinstance(w,dict)]
            found, partial = pages(call, method, limit, archived)
            if partial and warnings is not None:
                warnings.append(method+" incomplete (limit or repeated cursor)")
            return found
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
            replace(path, encode(dict(list(data.items())[-2000:])))
    except (OSError,ValueError,TypeError,AttributeError):
        pass


def canonical(raw, state):
    if not candidate(raw,state):
        return None
    root=Path(raw)
    try:
        # Discovery can merge aliases. Every grant still requires a plain path.
        resolved=root.resolve(strict=True)
        if not candidate(str(resolved),state):
            return None
        return resolved
    except (OSError,ValueError,RuntimeError):
        return root


def inventory(state, override, settings=None):
    import json
    import time
    import tomllib
    from storage import read,replace,encode
    settings=settings or {}
    limit=settings.get("discovery_limit",2000)
    timeout=settings.get("discovery_timeout",12)
    found, warnings = {}, []
    cache=state/"inventory.json"
    previous={}
    def add(raw, source, recent=None, title=None):
        root=canonical(raw,state)
        if root is None:
            return
        if len(found)>=limit and root not in found:
            if "inventory limit reached" not in warnings:
                warnings.append("inventory limit reached")
            return
        record=found.setdefault(root,dict(path=str(root),source=source,recent=None,sources=[]))
        if title and ("title" not in record or isinstance(recent,(int,float)) and recent>(record["recent"] or 0)):
            record["title"]=title
        if source not in record["sources"]:
            record["sources"].append(source)
        if type(recent) in (int,float) and 0<recent<10**11:
            record["recent"]=max(record["recent"] or 0,recent)
    try:
        previous=json.loads(read(cache) or b"{}")
        if not isinstance(previous,dict):
            raise ValueError()
    except (ValueError,OSError):
        previous={}
        warnings.append("cache unreadable")
    sources=[("project/list","Project"),("thread/list","Thread")]
    if settings.get("discover_archived"):
        sources.append(("thread/list","Archived"))
    for method,label in sources:
        try:
            for path,recent,*title in metadata(state,method,override,limit=limit,timeout=timeout,
                                        archived=label=="Archived",warnings=warnings):
                add(path,label,recent,*title)
        except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError):
            warnings.append(label+" list unavailable (check CLI version or timeout)")
    try:
        for row in json.loads(read(state/"observed.json") or b"{}").values():
            add(row["path"],"Observed",row["recent"])
    except (ValueError,TypeError,KeyError,OSError,AttributeError):
        warnings.append("observed history unavailable")
    try:
        for path in tomllib.loads((read(state.parent/"config.toml") or b"").decode("utf-8-sig")).get("projects",{}):
            add(path,"Configured")
    except (ValueError,TypeError,KeyError,OSError,AttributeError):
        warnings.append("configuration unavailable")
    last=previous.get("last")
    if type(last)!=int or not 0<last<4102444800:
        last=None
    if warnings:
        for row in (previous.get("rows") or [])[:limit] if isinstance(previous.get("rows"),list) else []:
            if isinstance(row,dict) and row.get("source")!="Archived":
                add(row.get("path"),"Cached",row.get("recent"))
    else:
        last=int(time.time())
        try:
            replace(cache,encode(dict(last=last,rows=[{k:v for k,v in row.items() if k!="title"}
                                                     for row in found.values()])))
        except OSError:
            warnings.append("cannot persist inventory")
    for row in found.values():
        row["source"]=" + ".join(row["sources"])
    stamp=time.strftime("%Y-%m-%d %H:%M",time.localtime(last)) if last else "never"
    status="Partial · "+", ".join(warnings) if warnings else "Host lists refreshed"
    return found,status+" · Last successful refresh "+stamp+" · Sidebar pins not identified"


def identity(path):
    info = workspace(path).stat()
    return f"{info.st_dev}:{info.st_ino}"


def available(path, values):
    try:
        actual = identity(path)
        return values.get("identities",{}).get(str(path),actual) == actual
    except (ValueError,OSError):
        return False


def conflict(path,values):
    root=Path(path)
    for row in ([values.get("workspace")]+[r["path"] for r in values.get("additional",[])]):
        if not row:
            continue
        parent=Path(row)
        if root.is_relative_to(parent):
            return "Already inside registered folder "+str(parent)+". Manage that scope or forget it before granting a narrower root."
        if parent.is_relative_to(root):
            return "Contains registered folder "+str(parent)+". Choose a separate repository or manage that registration first."
    return ""


def repositories(root,state):
    """Offer explicit alternatives only during a user-requested folder inspection."""
    import itertools
    found=[]
    queue=[(root,0)]
    budget=160
    while queue and budget>0 and len(found)<12:
        base,depth=queue.pop(0)
        try:
            with os.scandir(base) as items:
                for item in itertools.islice(items,min(60,budget)):
                    budget-=1
                    if item.name.startswith(".") or item.name in ("node_modules","build","vendor","target","dist"):
                        continue
                    child=Path(item.path)
                    if not candidate(str(child),state) or not item.is_dir(follow_symlinks=False):
                        continue
                    try:
                        child=plain(child)
                        marker=child/".git"
                        if marker.exists() and plain(marker)==marker:
                            found.append(str(child))
                            if len(found)==12:
                                break
                        elif depth<2 and (item.name.lower() in ("work","src","repos","projects","outputs","source") or depth):
                            queue.append((child,depth+1))
                    except (OSError,ValueError):
                        continue
        except OSError:
            continue
    return found
