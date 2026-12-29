"""Fixed, non-model operations. No arbitrary commands, globs or regular expressions."""

import re
import profiles
import csv
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
from xml.etree import ElementTree

from projects import plain
from runtime import codex_binary, executable, run_tree

OPS = ["context", "command", "search", "compare", "summary", "logs", "json", "csv", "xml", "syntax", "git", "tests", "evidence", "smoke", "profile"]
LIMIT = 64 * 1024 * 1024
SKIP = {".git", ".codex", ".ssh", ".aws", ".gnupg", ".venv", "node_modules", "__pycache__"}


def blocked(name):
    name = name.lower()
    return name in SKIP or name.startswith(".env") or name.endswith((".key", ".pem", ".pfx")) or name == "auth.json"


def source(cwd, name, limit=LIMIT):
    rel = Path(name)
    if rel.anchor or not rel.parts or any(blocked(p) for p in rel.parts):
        raise ValueError("Expected a relative project file")
    path = plain(cwd / rel)
    meta = path.stat()
    if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_size > limit:
        raise ValueError("Expected a single, bounded regular file")
    return path


def checkpoint(stop, deadline):
    if stop.is_set():
        raise InterruptedError()
    if time.monotonic() >= deadline:
        raise TimeoutError()


def search(cwd, query, stop, deadline):
    if not query or len(query) > 256:
        raise ValueError("Provide a short literal query")
    hits, scanned, skipped, seen = [], 0, 0, 0
    stack = [cwd]
    while stack:
        with os.scandir(plain(stack.pop())) as entries:
            for entry in entries:
                checkpoint(stop, deadline)
                seen += 1
                if seen > 5000 or scanned >= LIMIT:
                    return dict(hits=hits, truncated=True, skipped=skipped)
                if blocked(entry.name):
                    continue
                try:
                    path = plain(Path(entry.path))
                    if path.is_dir():
                        stack.append(path)
                        continue
                    rel = str(path.relative_to(cwd))
                    path = source(cwd, rel, 1024 * 1024)
                    with path.open("rb") as stream:
                        data = stream.read(1024 * 1024 + 1)
                    if len(data) > 1024 * 1024:
                        raise ValueError("Input grew")
                    scanned += len(data)
                    if b"\x00" in data:
                        skipped += 1
                        continue
                    for i, line in enumerate(data.decode("utf-8-sig").splitlines(), 1):
                        if query in line:
                            hits.append([rel[:240], i, line[:120]])
                            if len(hits) >= 10:
                                return dict(hits=hits, truncated=True, skipped=skipped)
                except (OSError, ValueError):
                    skipped += 1
    return dict(hits=hits, skipped=skipped, truncated=False)


def summarize(path, query, field, stop, deadline):
    lines = matches = total = numbers = consumed = 0
    first = last = first_id = last_id = None
    if len(query) > 256 or len(field) > 64:
        raise ValueError("Filter or field too long")
    with path.open(encoding="utf-8-sig") as file:
        while line := file.readline(65537):
            checkpoint(stop, deadline)
            consumed += len(line)
            if consumed > LIMIT or len(line) > 65536:
                raise ValueError("Line too long")
            lines += 1
            if query not in line:
                continue
            matches += 1
            first = first or lines
            last = lines
            # IDs can be nonconsecutive. Never substitute line numbers for missing IDs.
            match = re.search(r"(?:^|\s)id=([0-9]{1,16})(?=\s|$)",line)
            last_id = match[1] if match else None
            if matches==1:
                first_id=last_id
            if field:
                for word in line.split():
                    key, sep, value = word.partition("=")
                    if key == field and sep and len(value) <= 16 and value.removeprefix("-").isdecimal():
                        total += int(value)
                        numbers += 1
                        break
    return dict(first_id=first_id,last_id=last_id,bytes=path.stat().st_size, lines=lines, matches=matches, first_line=first,
                last_line=last, numeric_rows=numbers, total=total if numbers else None)


def extract(path, op, field):
    with path.open("rb") as stream:
        raw = stream.read(1048577)
    if len(raw) > 1048576:
        raise ValueError("Input grew")
    text = raw.decode("utf-8-sig")
    try:
        if op == "json":
            value = json.loads(text)
            if field:
                for part in field.split("."):
                    value = value[int(part)] if isinstance(value, list) else value[part]
            sample = list(value)[:5] if isinstance(value, (dict, list)) else [value]
            return dict(count=len(value) if isinstance(value, (dict, list)) else 1,
                        sample=[json.dumps(x, ensure_ascii=False)[:320] for x in sample])
        if op == "xml":
            if "<!" in text.upper() or "\0" in text:
                raise ValueError()
            root = ElementTree.fromstring(text)
            rows = (e.text or "" for e in root.iter(field or None))
        else:
            reader = csv.DictReader(io.StringIO(text, newline=""))
            if not field or field not in (reader.fieldnames or []):
                raise ValueError()
            rows = (row[field] or "" for row in reader)
        sample, count = [], 0
        for count, value in enumerate(rows, 1):
            if count <= 8:
                sample.append(value[:240])
        return dict(count=count, sample=sample)
    except (ValueError, KeyError, TypeError, IndexError, RecursionError, csv.Error, ElementTree.ParseError):
        raise ValueError("Invalid input or field") from None


# unittest writes to stderr by default. Keep failures in the captured stdout.
TEST = """
import os,sys,unittest
sys.path.insert(0, os.getcwd())
suite = unittest.defaultTestLoader.discover("tests" if os.path.isdir("tests") and not os.path.isfile("tests/__init__.py") else ".")
if not suite.countTestCases():
    print("No tests discovered")
    sys.exit(2)
result = unittest.TextTestRunner(stream=sys.stdout).run(suite)
sys.exit(0 if result.wasSuccessful() and len(result.skipped)<result.testsRun else 1)
"""


def sandbox_check(worker, cwd, op, stop, deadline, profile=None):
    from worker import environment, sandbox_home, scratch_directory, WINDOWS
    with scratch_directory() as scratch:
        home = (sandbox_home(worker.state)
                if WINDOWS and worker.windows_sandbox == "elevated" else scratch)
        env = environment(home, worker.api.url)
        mode = ":workspace" if profile in profiles.WRITERS else ":read-only"
        cmd = [codex_binary(worker.override), "sandbox", "--include-managed-config", "-P", mode, "-C", str(cwd),
               "-c", "sandbox_workspace_write.network_access=false"]
        if WINDOWS:
            cmd += ["-c", "windows.sandbox=" + json.dumps(worker.windows_sandbox)]
        if op == "probe":
            commands = [[sys.executable, "-I", "-B", "-S", "-c", "pass"]]
        elif op == "profile" and profile != "unittest":
            commands = [profiles.command(profile, cwd, env)]
        elif op in ("tests", "profile"):
            commands = [[sys.executable, "-I", "-B", "-S", "-c", TEST]]
        else:
            git = executable("git")
            if not git or not any(os.path.lexists(p / ".git") for p in (cwd, *cwd.parents)):
                raise ValueError("Use a Git checkout")
            env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0")
            base = [git, "--no-pager", "-c", "core.fsmonitor=false", "diff",
                    "--no-ext-diff", "--no-textconv", "--ignore-submodules=all"]
            commands = [base + flag + [mode, "--", "."] for flag in ([], ["--cached"])
                        for mode in ("--check", "--stat")]
            if op == "index":
                commands = [base[:4] + ["ls-files", "--full-name", "-v", "-z", "--", "."]]
            if op == "status":
                commands = [base[:4] + ["status", "--porcelain=v1", "--no-renames", "-z",
                                       "--untracked-files=all", "--ignored=matching", "--", "."]]
        output, codes = [], []
        for args in commands:
            checkpoint(stop, deadline)
            with tempfile.TemporaryFile(dir=scratch) as out:
                code = run_tree([*cmd, "--", *args], cwd, env, " ", out, deadline, stop, capture_errors=op not in ("status", "index"))
                codes.append(code)
                size = out.tell()
                if op in ("status", "index"):
                    if code or size > 1024 * 1024:
                        raise ValueError("Cannot verify bounded Git status")
                    out.seek(0)
                    raw = out.read()
                    if raw and not raw.endswith(b"\0"):
                        raise ValueError("Incomplete Git output")
                    return raw
                out.seek(max(0, size - 3000))
                lines = out.read(3000).decode("utf-8", "replace").splitlines()
                text = "\n".join(line for line in lines if not line.startswith("WARNING: proceeding,"))
                output.append(text[-(2400 if op in ("tests", "profile") else 600):])
        ok = not any(codes)
        counts = profiles.totals(output[-1]) if op in ("tests", "profile") else None
        return dict(passed=ok, exit_codes=codes, output=output, **({"tests": counts} if counts else {}),
                    failures=[line[:200] for line in "\n".join(output).splitlines()
                              if any(s in line.lower() for s in ("fail", "error", "exception"))][:5])


def inspect(worker, cwd, args, stop, deadline):
    op = args["operation"]
    field = args.get("field", "")
    query = args.get("query", "")
    checkpoint(stop, deadline)
    if op == "context":
        import retrieval
        if not query.strip():
            raise ValueError("Provide a context query")
        return retrieval.query(worker,cwd,query,stop,deadline)
    if op == "command":
        return command_evidence(worker, args.get("query",""))
    if op == "smoke":
        return {"trusted": True, "writable": worker.projects[next(
            p for p in worker.projects if cwd.is_relative_to(p))], "tools": worker.tools}
    if op == "profile":
        profile = args.get("profile")
        if profile not in worker.profiles.get(str(cwd), []) or profile not in profiles.PROFILES:
            from control import Denied
            raise Denied("Profile not approved for this project root")
        if profile in profiles.WRITERS:
            from changes import staging, scan
            if not worker.projects[cwd]:
                from control import Denied
                raise Denied("This profile requires a writable project")
            with staging() as stage:
                if stage.is_relative_to(cwd):
                    raise ValueError("Workspace contains staging directory")
                scan(cwd, stop, deadline, stage)
                return sandbox_check(worker, stage, op, stop, deadline, profile)
        return sandbox_check(worker, cwd, op, stop, deadline, profile)
    if op in ("git", "tests"):
        return sandbox_check(worker, cwd, op, stop, deadline)
    if op == "search":
        return search(cwd, query, stop, deadline)
    path = source(cwd, args.get("path", ""), LIMIT if op in ("compare", "logs", "summary") else 1048576)
    if op in ("logs", "summary"):
        return summarize(path, query, field, stop, deadline)
    if op == "compare":
        other = source(cwd, args.get("other", ""))
        offset = 0
        with path.open("rb") as a, other.open("rb") as b:
            while True:
                checkpoint(stop, deadline)
                left, right = a.read(65536), b.read(65536)
                if left != right:
                    index = next((i for i, (x, y) in enumerate(zip(left, right)) if x != y),
                                 min(len(left), len(right)))
                    return dict(equal=False, first_different_byte=offset + index)
                if not left:
                    return dict(equal=True)
                offset += len(left)
                if offset > LIMIT:
                    raise ValueError("Input grew")
    if op == "syntax":
        if path.suffix != ".py":
            raise ValueError("Use a Python file")
        try:
            compile(path.read_text(encoding="utf-8-sig"), "<project>", "exec", dont_inherit=True)
            return dict(passed=True)
        except (SyntaxError, ValueError, RecursionError, OverflowError) as exc:
            return dict(passed=False, line=getattr(exc, "lineno", None))
    if op in ("json", "csv", "xml"):
        return extract(path, op, field)
    raise ValueError("Unknown operation")

def command_evidence(worker, query):
    """Match only known command prefixes. Never run suggested arguments."""
    import subprocess
    from runtime import executable, HIDDEN
    parts = query.strip().split()
    prefix = " ".join(word for word in parts if not word.startswith("-"))
    allowed = {"codex", "codex exec", "codex sandbox", "codex plugin", "codex plugin add",
               "codex plugin remove", "codex plugin list", "codex plugin marketplace add",
               "ollama", "ollama run", "ollama serve", "ollama list", "ollama ps"}
    if prefix not in allowed:
        return {"passed":False, "reason":"Unsupported prefix. Supply a known command and flags without values."}
    base = prefix.split()
    binary = codex_binary(worker.override) if base[0] == "codex" else executable("ollama")
    if not binary:
        return {"passed":False, "reason":"Executable missing"}
    result = subprocess.run([binary, *base[1:], "--help"], cwd=worker.state, stdin=subprocess.DEVNULL,
                            timeout=6, capture_output=True, encoding="utf-8", errors="replace", creationflags=HIDDEN)
    flags = set(re.findall(r"(?<![a-zA-Z0-9-])--?[a-zA-Z][a-zA-Z0-9-]*",result.stdout))
    unknown = [word for word in parts if word.startswith("-") and word not in flags]
    return {"passed":result.returncode == 0 and not unknown, "unconfirmed_flags":unknown,
            "check":"Help listing only. No target command executed."}

def bounded_files(cwd, names):
    """Read only explicitly named, distinct, small project texts. Never truncate evidence."""
    from changes import relative
    if not isinstance(names,list) or len(names)>6:
        raise ValueError("Supply at most six short text files")
    remaining=32768
    result={}
    for name in names:
        if not isinstance(name,str):
            raise ValueError("Invalid source name")
        section=re.fullmatch(r"(.+)#L([1-9]\d{0,6})-L([1-9]\d{0,6})",name)
        rel=relative(section[1] if section else name)
        if any(p.startswith(".") or p.lower() in {"credentials","secrets","build","target","dist"}
               for p in rel.parts) or rel.suffix.lower() not in {
                ".py",".md",".txt",".js",".ts",".java",".kt",".cs",".ps1",".log",".csv",
                ".c",".h",".cpp",".rs",".go",".xml",".css",".html",".sh",".tsx",".jsx"}:
            raise ValueError("Use ordinary text, source or log files")
        key=rel.as_posix() + (name[len(section[1]):] if section else "")
        if key in result:
            continue
        limit=1048576 if section else remaining
        path=source(cwd,rel,limit)
        before=path.stat()
        with path.open("rb") as stream:
            data=stream.read(limit+1)
        after=source(cwd,rel,limit).stat()
        if (len(data)>limit or b"\0" in data or not os.path.samestat(before,after)
                or before.st_mtime_ns!=after.st_mtime_ns):
            raise ValueError("Changed, invalid or oversized evidence")
        text=data.decode("utf-8-sig")
        if section:
            first,last=map(int,section.groups()[1:])
            lines=text.splitlines(keepends=True)
            if not first<=last<=len(lines):
                raise ValueError("Source range outside file")
            text="".join(lines[first-1:last])
        remaining-=len(text.encode())
        if remaining<0:
            raise ValueError("Split evidence into smaller ranges")
        result[key]=text
    return result
