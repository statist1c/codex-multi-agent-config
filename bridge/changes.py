"""Isolate proposed edits and publish only clean, permitted file changes."""

import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile
import uuid
from contextlib import contextmanager

from checks import blocked, checkpoint, sandbox_check, inspect
from projects import plain


def relative(value):
    path = Path(value)
    if (path.anchor or not path.parts or ".." in path.parts
            or any(blocked(p) or ":" in p or p.endswith((" ", ".")) for p in path.parts)):
        raise ValueError("Scope must contain ordinary relative project files")
    return path


def parse_status(data, prefix):
    """Git porcelain v1 -z --no-renames is repository relative even below the root."""
    if data and not data.endswith(b"\0"):
        raise ValueError("Incomplete Git status")
    result = {}
    for entry in data.split(b"\0")[:-1]:
        if entry[2:3] != b" " or len(entry) < 4:
            raise ValueError("Unreadable Git status")
        path = Path(entry[3:].decode("utf-8"))
        if path.anchor or ".." in path.parts or not path.is_relative_to(prefix):
            raise ValueError("Unexpected Git status path")
        result[path.relative_to(prefix)] = entry[:2].decode("ascii")
    return result


def git_state(worker, cwd, stop, deadline):
    for base in (cwd, *cwd.parents):
        if os.path.lexists(base / ".git"):
            plain(base / ".git")
            raw = sandbox_check(worker, cwd, "status", stop, deadline)
            prefix = cwd.relative_to(base)
            state = parse_status(raw, prefix)
            flags = sandbox_check(worker, cwd, "index", stop, deadline)
            for record in flags.split(b"\0")[:-1]:
                path = Path(record[2:].decode("utf-8")).relative_to(prefix)
                if record[:1].islower() or record.startswith(b"S "):
                    state.setdefault(path, "!!")
            return state
    return None


def classify(status):
    return {k: sorted(p.as_posix() for p, code in status.items() if match(code))
            for k, match in {
                "staged": lambda s: s[0] not in " ?!",
                "unstaged": lambda s: s[1] not in " ?!",
                "untracked": lambda s: s == "??",
            }.items()}


def content(path, stop, deadline, copy=None):
    info = plain(path).stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 64 << 20:
        raise ValueError("Unsafe or oversized file in writable scope")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 256):
            checkpoint(stop, deadline)
            size += len(chunk)
            if size > info.st_size:
                raise ValueError("File grew during snapshot")
            digest.update(chunk)
            if copy:
                copy.write(chunk)
    if size != info.st_size:
        raise ValueError("File changed during snapshot")
    return digest.digest(), stat.S_IMODE(info.st_mode)


def scan(root, stop, deadline, dest=None):
    result = {}
    count = total = 0
    stack = [root]
    while stack:
        with os.scandir(plain(stack.pop())) as entries:
            for entry in entries:
                checkpoint(stop, deadline)
                count += 1
                if count > 15000:
                    raise ValueError("Use a smaller working directory (15,000 entry limit)")
                path = Path(entry.path)
                rel = path.relative_to(root)
                if blocked(entry.name):
                    if dest is None and entry.name.lower() not in ("__pycache__", ".pytest_cache"):
                        raise ValueError("Proposal includes a restricted file or directory")
                    continue
                plain(path)
                if path.is_dir():
                    if dest:
                        (dest / rel).mkdir()
                    stack.append(path)
                    continue
                relative(rel)
                total += path.stat().st_size
                if total > 256 << 20:
                    raise ValueError("Use a smaller working directory (256 MiB limit)")
                if dest:
                    with (dest / rel).open("xb") as out:
                        result[rel] = content(path, stop, deadline, out)
                    (dest / rel).chmod(result[rel][1])
                else:
                    result[rel] = content(path, stop, deadline)
    return result


def remove_copy(path):
    def retry(fn, name, exc):
        item = plain(Path(name))
        if (os.name != "nt" or not item.is_relative_to(path) or not item.is_file()
                or item.stat().st_nlink != 1 or not isinstance(exc[1], PermissionError)):
            raise exc[1]
        item.chmod(stat.S_IWRITE)
        fn(name)
    shutil.rmtree(path, onerror=retry)


@contextmanager
def staging():
    # Windows 0700 temp ACLs prevent the restricted token from reading input.
    path = Path(tempfile.gettempdir()).resolve() / ("bridge-edit-" + uuid.uuid4().hex)
    path.mkdir(mode=0o755 if os.name == "nt" else 0o700)
    try:
        yield path
    finally:
        if path.exists() and plain(path).is_dir():
            remove_copy(path)


def delta(before, after):
    created = sorted(after.keys() - before.keys())
    deleted = sorted(before.keys() - after.keys())
    modified = sorted(p for p in before.keys() & after.keys() if before[p] != after[p])
    moved = []
    for old in deleted[:64]:
        matches = [p for p in created if before[old] == after[p]]
        if len(matches) == 1 and sum(before[p] == before[old] for p in deleted) == 1:
            moved.append([old.as_posix(), matches[0].as_posix()])
    return {"created": [p.as_posix() for p in created],
            "deleted": [p.as_posix() for p in deleted],
            "modified": [p.as_posix() for p in modified], "possible_renames": moved}


def unchanged(cwd, rel, before, stop, deadline):
    path = cwd / rel
    parent = path.parent
    while not os.path.lexists(parent):
        parent = parent.parent
    plain(parent)
    if rel in before:
        return os.path.lexists(path) and content(path, stop, deadline) == before[rel]
    return not os.path.lexists(path)


def publish(cwd, stage, changed, before, after, stop, deadline, evidence, journal=None):
    applied = []
    evidence["applied"] = applied
    for rel in sorted(changed, key=lambda p: (p not in after, str(p))):
        checkpoint(stop, deadline)
        path = cwd / rel
        if not unchanged(cwd, rel, before, stop, deadline):
            raise ValueError("Concurrent edit detected. Inspect applied paths.")
        if rel not in after:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            plain(path.parent)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
                temp = Path(out.name)
                try:
                    if content(stage / rel, stop, deadline, out) != after[rel]:
                        raise ValueError("Staged content changed")
                except BaseException:
                    out.close()
                    temp.unlink(missing_ok=True)
                    raise
            try:
                temp.chmod(after[rel][1])
                if not unchanged(cwd, rel, before, stop, deadline):
                    raise ValueError("Concurrent edit detected. Inspect applied paths.")
                if rel in before:
                    os.replace(temp, path)
                else:
                    os.link(temp, path)  # exclusive create, never clobber a late arrival
            finally:
                temp.unlink(missing_ok=True)
        applied.append(rel.as_posix())
        if journal:
            journal(applied)


def propose(worker, cwd, scope, run, stop, deadline, evidence, syntax=None, verify=None, target=None):
    allowed = {relative(p) for p in scope}
    initial = git_state(worker, cwd, stop, deadline)
    if initial is not None:
        evidence["existing"] = classify(initial)
    with staging() as stage:
        if stage.is_relative_to(cwd):
            raise ValueError("Workspace contains staging directory")
        before = scan(cwd, stop, deadline, stage)
        report, turn = run(stage)
        after = scan(stage, stop, deadline)
        changed = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
        proposal = delta(before, after)
        evidence["proposal"] = proposal
        unexpected = changed - allowed if allowed else set()
        dirty = {p for p in changed if any(q in (initial or {}) for q in (p, *p.parents))}
        # A non-Git project has no baseline for existing files. Require exact opt-in.
        if initial is None and not allowed:
            dirty.update(changed & before.keys())
        if not allowed:
            unexpected.update(before.keys() - after.keys())
        if unexpected:
            evidence["unexpected"] = sorted(p.as_posix() for p in unexpected)
        if dirty:
            evidence["protected"] = sorted(p.as_posix() for p in dirty)
        if (not report or turn.get("command_review") or turn.get("failed_commands") or turn.get("context_warning") or len(report) > 4096
                or unexpected or dirty or len(changed) > 64 or not changed):
            turn["withheld"] = True
            return report, turn
        if verify in ("tests", "exact"):
            try:
                passed = (report == target if verify == "exact" else
                          inspect(worker, stage, {"operation": "tests"}, stop, deadline)["passed"])
            except (TimeoutError, InterruptedError):
                raise
            except (OSError, ValueError):
                passed = False
            if not passed or after != scan(stage, stop, deadline):
                turn.update(withheld=True, verified=False)
                return report, turn
            turn["proposal_check"] = verify
        if syntax:
            try:
                passed = (relative(syntax) in changed and
                          inspect(worker, stage, {"operation": "syntax", "path": syntax},
                                  stop, deadline)["passed"])
            except (TimeoutError, InterruptedError):
                raise
            except (OSError, ValueError):
                passed = False
            if not passed:
                turn.update(withheld=True, verified=False)
                return report, turn
        if initial != git_state(worker, cwd, stop, deadline) or not all(
                unchanged(cwd, p, before, stop, deadline) for p in changed):
            evidence["concurrent_edit"] = True
            turn["withheld"] = True
            return report, turn
        from control import lock
        with lock(worker.state):
            worker.current()
            from storage import encode, replace
            live=getattr(worker,"live",None)
            if live:
                live.stage("Publishing")
            journal=worker.state/("publication-"+uuid.uuid4().hex+".json")
            def record(applied):
                replace(journal,encode(dict(project=worker.project,applied=applied,
                    expected=sorted(p.as_posix() for p in changed))))
            record([])
            publish(cwd, stage, changed, before, after, stop, deadline, evidence,record)
            journal.unlink()
        evidence["changes"] = evidence.pop("proposal")
        del evidence["applied"]
        final = git_state(worker, cwd, stop, deadline)
        if final is not None:
            evidence["git_after"] = classify({p: s for p, s in final.items() if s != initial.get(p)})
        return report, turn
