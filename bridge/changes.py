"""Isolate proposed edits and publish only clean, permitted file changes."""

import base64
import checks
from html.parser import HTMLParser
import re
import json
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile
import time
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
                    out.flush()
                    os.fsync(out.fileno())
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


REVIEW_LIMIT = 65536


def proposal_text(stage, rel, expected, stop, deadline, limit=REVIEW_LIMIT):
    checks.development(rel)
    info = checks.source(stage, rel, limit).stat()
    text = "".join(checks.lines(stage, rel, info, stop, deadline, limit))
    raw = text.encode("utf-8")
    if len(raw) != info.st_size:
        raw = b"\xef\xbb\xbf" + raw
        text = "\ufeff" + text
    if hashlib.sha256(raw).digest() != expected[0] or checks.sensitive(text, True):
        raise ValueError("Unsafe or changed proposal")
    return text


def binding(worker, cwd, scope):
    """Tie a review to this grant, directory chain and original file identities."""
    worker.current()
    worker.directory(dict(cwd=str(cwd), sandbox="workspace-write"))
    identities = {}
    for rel in scope:
        for part in (*reversed(rel.parents), rel):
            path = cwd / part
            if os.path.lexists(path):
                st = plain(path).stat()
                identities[part] = (st.st_dev, st.st_ino, st.st_mode,
                                    st.st_mtime_ns if part == rel else None,
                                    st.st_ctime_ns if part == rel else None)
    return worker.project, worker.values.get("revision"), identities


def review_valid(worker, cwd, review, stop, deadline):
    scope, original, snapshot, _ = review
    return (binding(worker, cwd, scope) == original
            and all(unchanged(cwd, p, snapshot, stop, deadline) for p in scope))


def review_copy(worker, cwd, stage, scope, original, before, after, changed, stop, deadline):
    # No disk cache, recovery journal or token that can apply this content.
    remaining = REVIEW_LIMIT
    parts = []
    for rel in sorted(changed):
        if rel not in after:
            parts.append(dict(path=rel.as_posix(), deleted=True))
            continue
        text = proposal_text(stage, rel, after[rel], stop, deadline, remaining)
        remaining -= len(text.encode("utf-8"))
        for pos in range(0, max(1, len(text)), 2048):
            parts.append(dict(path=rel.as_posix(), offset=pos, text=text[pos:pos+2048],
                              sha256=after[rel][0].hex()))
    review = (scope, original, {p: before[p] for p in scope if p in before}, parts)
    if review_valid(worker, cwd, review, stop, deadline):
        worker.review = review


class Document(HTMLParser):
    """Conservative structure check for complete, explicitly closed HTML. Never render it."""
    void = set("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self):
        super().__init__()
        self.stack = []
        self.sections = []

    def handle_starttag(self, tag, attrs):
        if tag in ("html", "head", "body"):
            if self.stack != ([] if tag == "html" else ["html"]):
                raise ValueError("Invalid document section")
            self.sections.append(tag)
        elif len(self.stack) < 2:
            raise ValueError("Missing document section")
        if tag not in self.void:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError("Mismatched HTML")

    def handle_startendtag(self, tag, attrs):
        if tag not in self.void:
            raise ValueError("Expected an explicit closing tag")
        self.handle_starttag(tag, attrs)

    def handle_data(self, data):
        if len(self.stack) < 2 and data.strip():
            raise ValueError("Unexpected text outside document sections")

    def valid(self, text):
        if (not re.match(r"(?i)<!doctype\s+html\s*>", text.lstrip("\ufeff \t\r\n"))
                or not text.rstrip().lower().endswith("</html>") or "\ufffd" in text):
            return False
        self.feed(text.removeprefix("\ufeff"))
        self.close()
        return not self.stack and self.sections == ["html", "head", "body"]


def stage_html(directory, name, text, turn):
    path = directory / relative(name)
    if turn.get("context_warning") or turn.get("report_truncated") or not text:
        turn.update(verified=False, withheld=True)
        return "Incomplete HTML generation.", turn
    if len(text.encode("utf-8")) > REVIEW_LIMIT:
        turn.update(verified=False, withheld=True)
        return "HTML exceeds the 64 KiB limit.", turn
    path.parent.mkdir(parents=True, exist_ok=True)
    plain(path.parent)
    with path.open("xb") as out:
        out.write(text.encode("utf-8"))
    return "Created one HTML document. Structure checked. Browser behavior untested.", turn


def propose(worker, cwd, scope, run, stop, deadline, evidence, syntax=None, verify=None, target=None, create_html=False):
    allowed = {relative(p) for p in scope}
    initial = git_state(worker, cwd, stop, deadline)
    if initial is not None:
        evidence["existing"] = classify(initial)
    with staging() as stage:
        if stage.is_relative_to(cwd):
            raise ValueError("Workspace contains staging directory")
        before = scan(cwd, stop, deadline, stage)
        if create_html and (allowed & before.keys() or any(
                p in (initial or {}) for rel in allowed for p in (rel, *rel.parents))):
            raise ValueError("HTML creation requires a new file")
        original = binding(worker, cwd, allowed) if allowed and len(allowed) <= 8 and worker.tools else None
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
        if (not report or unexpected or dirty or len(changed) > 64 or not changed
                or turn.get("exit_code", 0) != 0 or any(turn.get(k) for k in (
                    "security_violation", "incomplete_execution", "context_warning", "report_truncated",
                    "invalid_report", "withheld"))):
            turn["withheld"] = True
            return report, turn

        def withhold():
            turn["withheld"] = True
            if original:
                try:
                    if initial != git_state(worker, cwd, stop, deadline):
                        return report, turn
                    review_copy(worker, cwd, stage, allowed, original, before, after, changed, stop, deadline)
                except (TimeoutError, InterruptedError):
                    raise
                except (ValueError, OSError):
                    pass  # Only credential-screened, unchanged plain text can leave staging.
            return report, turn

        failures = turn.get("failed_commands", 0)
        if (turn.get("command_review") or len(report) > 4096 or turn.get("verified") is False
                or turn.get("unresolved_commands") or failures and (
                    turn.get("exit_code") != 0 or not allowed or not worker.tools or
                    failures != turn.get("harmless_commands", 0) + turn.get("recovered_commands", 0))):
            return withhold()
        single = next(iter(changed)) if len(changed) == 1 else None
        new_html = (single is not None and single.suffix.lower() == ".html"
                    and single not in before and allowed == changed)
        try:
            if create_html or new_html and failures:
                if not new_html or not Document().valid(proposal_text(stage, single, after[single], stop, deadline)):
                    raise ValueError("HTML structure check failed")
                turn["proposal_check"] = "html"
            elif failures and verify != "tests" and not (syntax and changed == {relative(syntax)}):
                return withhold()
            if verify == "exact" and report != target:
                raise ValueError("Report mismatch")
            if verify in ("tests", "git") or syntax:
                # The isolated copy has no .git. Git checks the live baseline here, then
                # checks the published diff again. It cannot certify untracked content.
                folder = cwd if verify == "git" else stage
                op = "syntax" if syntax else verify
                if (syntax and relative(syntax) not in changed) or not inspect(
                        worker, folder, {"operation": op, "path": syntax}, stop, deadline)["passed"]:
                    raise ValueError("Verification failed")
            if verify == "git":
                for rel in sorted(changed & before.keys() & after.keys()):
                    pair = (plain(cwd / rel), plain(stage / rel))
                    if not sandbox_check(worker, cwd, "proposal_diff", stop, deadline, pair=pair)["passed"]:
                        raise ValueError("Proposed diff failed Git checks")
            if verify in ("tests", "exact", "syntax"):
                turn["proposal_check"] = verify
            if verify in ("tests", "exact") and after != scan(stage, stop, deadline):
                turn.update(withheld=True, verified=False)
                return report, turn
        except (TimeoutError, InterruptedError):
            raise
        except (OSError, ValueError):
            turn["verified"] = False
            return withhold()
        if ((original and binding(worker, cwd, allowed) != original)
                or initial != git_state(worker, cwd, stop, deadline)
                or not all(unchanged(cwd, p, before, stop, deadline) for p in changed)):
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
            record_data=prepare_recovery(worker,cwd,stage,changed,before,after,stop,deadline)
            def record(applied):
                replace(journal,encode(dict(record_data,applied=applied)))
            worker.current()
            # Recheck the whole set after staging recovery data, before the first change.
            if not all(unchanged(cwd,p,before,stop,deadline) and
                       unchanged(stage,p,after,stop,deadline) for p in changed):
                raise ValueError("Files changed during publication preflight")
            record([])
            publish(cwd, stage, changed, before, after, stop, deadline, evidence,record)
            journal.unlink()
        if failures:
            turn["commands_resolved"] = True
        if turn.get("proposal_check") == "html" and not verify:
            turn["verified"] = True
        evidence["changes"] = evidence.pop("proposal")
        del evidence["applied"]
        final = git_state(worker, cwd, stop, deadline)
        if final is not None:
            evidence["git_after"] = classify({p: s for p, s in final.items() if s != initial.get(p)})
        return report, turn


def prepare_recovery(worker,cwd,stage,changed,before,after,stop,deadline):
    """Keep limited before/after images only during a multi-file publication."""
    import projects
    names=sorted(p.as_posix() for p in changed)
    record=dict(project=worker.project,expected=names)
    if len(changed)<2 or cwd not in worker.projects:
        return record
    images={}
    remaining=4<<20
    for rel in sorted(changed):
        pair=[]
        for folder,snapshot in ((cwd,before),(stage,after)):
            checkpoint(stop,deadline)
            if rel not in snapshot:
                pair.append(None)
                continue
            path=plain(folder/rel)
            if path.stat().st_size>remaining:
                return record
            with path.open("rb") as stream:
                raw=stream.read(remaining+1)
            if len(raw)>remaining or hashlib.sha256(raw).digest()!=snapshot[rel][0]:
                raise ValueError("File changed before journal creation")
            remaining-=len(raw)
            pair.append([base64.b64encode(raw).decode(),snapshot[rel][1]])
        images[rel.as_posix()]=pair
    record.update(images=images,identity=projects.identity(cwd),revision=worker.values.get("revision"))
    return record


def recovery_record(state,key):
    from storage import read
    import re
    if not isinstance(key,str) or not re.fullmatch(r"[a-f0-9]{32}",key):
        raise ValueError("Invalid publication reference")
    path=state/("publication-"+key+".json")
    if path.stat().st_size>7<<20:
        raise ValueError("Oversized publication record")
    raw=read(path)
    return path,json.loads(raw),hashlib.sha256(raw).hexdigest()


def recover(worker,options):
    """Authenticated panel only. Recheck all paths before resuming or reversing."""
    import control,projects,threading
    from runtime import worker_slot
    stop=threading.Event()
    deadline=time.monotonic()+60
    with worker_slot(worker.state,8,True),control.lock(worker.state):
        worker.current()
        journal,data,checksum=recovery_record(worker.state,options.get("id"))
        root=next((p for p in worker.projects if control.project_id(p)==data.get("project")),None)
        images=data.get("images",{})
        if (not root or not worker.projects[root] or not projects.available(root,worker.values)
                or not isinstance(images,dict) or not images or len(images)>64
                or options.get("digest")!=checksum or options.get("direction") not in ("resume","rollback")
                or data.get("revision")!=worker.values.get("revision") or data["identity"]!=projects.identity(root)
                or sorted(images)!=data["expected"]):
            raise ValueError("Unverified or stale publication. Review manually.")
        worker.directory(dict(cwd=str(root),sandbox="workspace-write"))
        before,after={},{}
        with staging() as stage:
            if stage.is_relative_to(root):
                raise ValueError("Unsafe recovery directory")
            for name,pair in images.items():
                rel=relative(name)
                if rel.as_posix()!=name or len(pair)!=2:
                    raise ValueError("Invalid recovery path")
                if options["direction"]=="rollback":
                    pair=pair[::-1]
                for i,item in enumerate(pair):
                    if item is None:
                        continue
                    raw=base64.b64decode(item[0],validate=True)
                    mode=item[1]
                    if type(mode)!=int or mode<0 or mode>0o777:
                        raise ValueError("Review file permissions manually")
                    (before if i==0 else after)[rel]=(hashlib.sha256(raw).digest(),mode)
                    if i:
                        path=stage/rel
                        path.parent.mkdir(parents=True,exist_ok=True)
                        with path.open("xb") as out:
                            out.write(raw)
                        path.chmod(mode)
            pending=set()
            for rel in before.keys()|after.keys():
                if unchanged(root,rel,after,stop,deadline):
                    continue
                if not unchanged(root,rel,before,stop,deadline):
                    raise ValueError("Independent change found. No recovery started.")
                pending.add(rel)
            worker.current()
            publish(root,stage,pending,before,after,stop,deadline,{})
            journal.unlink()
        return "Publication recovery completed"
