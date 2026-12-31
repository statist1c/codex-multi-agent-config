"""Fixed, non-model operations. No arbitrary commands, globs or regular expressions."""

import re
from collections import deque
import heapq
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
from runtime import SlotTimeout, codex_binary, executable, run_tree

CPU_OPS = frozenset(("search","compare","summary","logs","json","csv","xml","syntax","evidence","smoke"))
OPS = ["context", "command", "search", "compare", "summary", "logs", "json", "csv", "xml", "syntax", "git", "tests", "evidence", "smoke", "profile"]
LIMIT = 64 * 1024 * 1024
SKIP = {".git", ".codex", ".ssh", ".aws", ".gnupg", ".venv", "node_modules", "__pycache__"}


def blocked(name):
    name = name.lower()
    return name in SKIP or name.startswith(".env") or name.endswith((".key", ".pem", ".pfx")) or name == "auth.json"


FILE_LIMIT = 16 << 20
TEXT_LIMIT = 1 << 20
MAX_FILES = 16
GENERATED = {"build","target","dist","out","vendor","coverage","obj","bin","generated","__pycache__"}
CONFIG = {".json",".jsonl",".jsonc",".properties",".yaml",".yml",".toml",".ini",".cfg",".conf",".config",".xml"}
FORMATS = CONFIG | set((".py .pyi .md .txt .js .ts .java .kt .cs .ps1 .log .csv .c .h .cpp .rs .go .xml "
                        ".css .html .sh .tsx .jsx .mjs .cjs .gradle .kts .qml .mk .cmake .cc .cxx .hpp .ino "
                        ".s .asm .ld .dts .dtsi .proto .sql .rst .bat .cmd .swift .dart .rb .vue .scss").split())
PLAIN = {"dockerfile","makefile","gnumakefile","cmakelists.txt","readme","license","licence","notice",
         "changelog","authors","contributing","copying","kconfig","jenkinsfile","procfile","gemfile"}
PRIVATE = re.compile(r"(?:^|[._-])(?:secrets?|credentials?|passwords?|keystore|auth|tokens?|private[-_]?key|"
                     r"id_rsa|id_ed25519|service[-_]?account|signing|google-services|(?:key|local)\.properties)(?:[._-]|$)",re.I)
IMPLEMENTATION = FORMATS-CONFIG-{".md",".rst",".csv",".txt",".log",".html",".css",".scss",".bat",".cmd",".sh",".ps1"}
IMPLEMENTATION_NAMES = re.compile(r"(?:^|[._-])(?:auth|tokens?|signing)(?=[._-]|$)",re.I)
SECRET = re.compile(r"-----BEGIN [\w ]*PRIVATE KEY|(?:gh[pousr]_|github_pat_|sk-)[\w-]{16,}|AKIA[A-Z0-9]{16}"
                    r"|://[^/:\s]+:[^/\s]+@",re.I)
CONFIG_SECRET = re.compile(r"(?:password|passwd|api[_-]?key|secret|token|private[_-]?key|authorization|access[_-]?key|connection[_-]?string)"
                           r"""['"]?\s*[:=]\s*(?=\S)""",re.I)
# Only whole variable lookups. A fallback or appended literal is still inspected.
REFERENCE = re.compile(r"""(?P<q>['"]?)(?:\$\{\{\s*(?:secrets|github|env|vars)\.[\w.-]+\s*\}\}"""
                       r"""|\$\{[A-Za-z_][\w.]*\}|\$[A-Za-z_]\w*|process\.env\.\w+"""
                       r"""|(?:System|os)\.getenv\(['"][\w.-]+['"]\))(?P=q)\s*[,;]?\s*$""")


class SourceIssue(ValueError):
    """A per-input policy decision, separate from workspace and OS permissions."""
    def __init__(self,kind,message):
        self.kind=kind
        super().__init__(message)


# In script source only, the scheme is a constant and the value is a variable.
# Require the complete expression. Never exempt the rest of the line or file.
AUTH_REFERENCE=re.compile(
    r"""(?P<q>['"])Bearer (?P=q)\s*\+\s*(?:[A-Za-z_$][\w$]*\.)*(?:token|accessToken|access_token)\s*(?=[,};)]|$)""")
SCHEMA_TYPE=re.compile(r'\{\s*"type"\s*:\s*"string"\s*\}\s*(?=[,}]|$)')


def sensitive(text,config,*,script=False,structured=False):
    if SECRET.search(text):
        return True
    for match in CONFIG_SECRET.finditer(text):
        if REFERENCE.fullmatch(text,match.end()):
            continue
        if (script and not config and match[0].lower().startswith("authorization")
                and (match.start()==0 or text[match.start()-1] in " \t,{\"'")
                and AUTH_REFERENCE.match(text,match.end())):
            continue
        if structured:
            # JSON object members may have another member or closing braces after a lookup.
            if SCHEMA_TYPE.match(text,match.end()):
                continue
            if text.startswith('"$',match.end()):
                end=text.find('"',match.end()+1)
                if end>0 and REFERENCE.fullmatch(text,match.end(),end+1) and text[end+1:].lstrip().startswith((",", "}", "]")):
                    continue
        if config or text[match.end()] in ("'",'"',chr(96)):
            return True
    return False


def source(cwd, name, limit=LIMIT):
    rel = Path(name)
    if rel.anchor or not rel.parts or ".." in rel.parts:
        raise ValueError("Invalid path. Use a relative project file.")
    if any(blocked(p) for p in rel.parts):
        raise ValueError("Restricted file path")
    path = plain(cwd / rel)
    meta = path.stat()
    if not stat.S_ISREG(meta.st_mode):
        raise ValueError("Invalid file type. Select a regular file.")
    if meta.st_nlink != 1:
        raise ValueError("Hard-linked files are not permitted")
    if meta.st_size > limit:
        raise ValueError(f"Input too large. File exceeds {limit} bytes.")
    return path


def development(rel):
    """Only explicit bounded reads get these exceptions. Discovery and edits stay separate."""
    if rel.anchor or ".." in rel.parts or not rel.parts:
        raise ValueError("Invalid source path")
    suffix=rel.suffix.lower()
    parts=[p.lower() for p in rel.parts]
    workflow=(len(parts)==3 and parts[:2]==[".github","workflows"] and suffix in (".yaml",".yml"))
    code=suffix in IMPLEMENTATION
    for i,part in enumerate(parts):
        if part=="auth.json" or part.startswith(".env") or part.endswith((".key",".pem",".pfx",".p12",".jks")):
            raise SourceIssue("sensitive_file","Credential or key file. Supply a sanitized example.")
        if blocked(part) or (part.startswith(".") and not (workflow and i==0)):
            raise SourceIssue("restricted_location","Protected location. Choose an ordinary project source.")
        if PRIVATE.search(part):
            # A token parser is code. A credential store or private key stays excluded.
            if not code or PRIVATE.search(IMPLEMENTATION_NAMES.sub("",part)):
                raise SourceIssue("sensitive_file","Credential-related path. Supply a sanitized example.")
        if part in GENERATED and not code:
            raise SourceIssue("generated_artifact","Build output. Name the source implementation instead.")
    if parts[-1].endswith((".min.js",".min.css",".map",".class",".pyc",".jar",".apk",".o",".so",".dll",".exe")):
        raise SourceIssue("generated_artifact","Compiled or bundled artifact. Name the original source.")
    if suffix not in FORMATS and parts[-1] not in PLAIN and not parts[-1].startswith("dockerfile."):
        raise SourceIssue("unsupported_format","Unsupported file format. Select development text.")


def lines(cwd,rel,before,stop,deadline,limit=FILE_LIMIT):
    """Callers must exhaust this iterator before exposing any evidence."""
    config=rel.suffix.lower() in CONFIG or rel.suffix.lower()==".gradle" or not rel.suffix
    kotlin=rel.suffix.lower()==".kts"
    script=rel.suffix.lower() in (".html",".js",".ts",".mjs",".cjs",".jsx",".tsx",".vue",".md",".rst")
    structured=rel.suffix.lower() in (".json",".jsonl",".jsonc")
    workflow=tuple(p.lower() for p in rel.parts[:2])==(".github","workflows") and rel.suffix.lower() in (".yml",".yaml")
    total=0
    def opener(path,flags):
        return os.open(path,flags|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0))
    with open(cwd/rel,"rb",opener=opener) as stream:
        opened=os.fstat(stream.fileno())
        if not os.path.samestat(before,opened) or opened.st_nlink!=1:
            raise ValueError("File identity changed")
        while True:
            checkpoint(stop,deadline)
            raw=stream.readline(TEXT_LIMIT+1)
            if not raw:
                break
            if len(raw)>TEXT_LIMIT:
                raise ValueError("Input too large. A line exceeds 1 MiB.")
            text=raw.decode("utf-8" if total else "utf-8-sig")
            total+=len(raw)
            if total>limit or total>before.st_size:
                raise ValueError("File grew during read")
            if re.search(rb"[\x00-\x08\x0e-\x1f]",raw):
                raise ValueError("Unsupported binary file")
            # Kotlin script parameter types such as "token: String" are not values.
            if kotlin:
                text_to_check=re.sub(r"(?i)\b(token|password|secret|apiKey)\s*:\s*String\??(?=\s*[,)=])",r"\1",text)
            else:
                text_to_check=text
            if workflow and re.fullmatch(r"\s*id-token:\s*(?:read|write|none)\s*",text):
                text_to_check=""
            if sensitive(text_to_check,config or kotlin,script=script,structured=structured):
                raise SourceIssue("sensitive_content","Possible credential material. Supply a sanitized file.")
            yield text
        after=source(cwd,rel,limit).stat()
        if (total!=before.st_size or not os.path.samestat(before,after)
                or before.st_mtime_ns!=after.st_mtime_ns or before.st_ctime_ns!=after.st_ctime_ns):
            raise ValueError("Source changed during read")


def failure(error):
    """Stable public reasons for failures without recording paths or exception text."""
    if isinstance(error,SourceIssue):
        return error.kind
    if isinstance(error,InterruptedError):
        return "cancelled"
    if isinstance(error,SlotTimeout):
        return "worker_contention"
    if isinstance(error,TimeoutError):
        return "timeout"
    if isinstance(error,PermissionError):
        return "permission_denied"
    if isinstance(error,(FileNotFoundError,NotADirectoryError)):
        return "invalid_path"
    if isinstance(error,UnicodeError):
        return "unsupported_format"
    message=str(error).lower()
    for kind,terms in (
        ("permission_denied",("restricted","permission","not approved","disabled","outside trusted")),
        ("input_too_large",("too large","exceeds the safety","at most 16","oversized")),
        ("invalid_file_type",("file type",)),
        ("unsafe_link",("hard-linked","linked paths")),
        ("invalid_path",("path","relative project","directory","scope","source range")),
        ("unsupported_format",("format","binary","utf-8")),
        ("missing_evidence",("missing evidence","no matching indexed","empty source")),
        ("worker_contention",("busy","worker slot")),
        ("resource_pressure",(" ram","vram","memory","cpu spill")),
        ("insufficient_context",("context","output budget")),
        ("incomplete_generation",("generation","report","output limit","bounded response")),
        ("model_unavailable",("model","ollama")),
        ("verification_failure",("verification","failed a check")),
        ("changed",("changed","grew","replaced"))):
        if any(term in message for term in terms):
            return kind
    return "operation_failed"


def checkpoint(stop, deadline):
    if stop is not None and stop.is_set():
        raise InterruptedError()
    if time.monotonic() >= deadline:
        raise TimeoutError()


def search(cwd, query, stop, deadline, offset=0, ignore_case=False, surrounding=0):
    if not query or len(query)>256 or not 0<=offset<=100000 or not 0<=surrounding<=2:
        raise ValueError("Use a short literal query and valid search bounds")
    hits, scanned, skipped, seen, matched, excluded = [], 0, 0, 0, 0, 0
    needle=query.casefold() if ignore_case else query
    stack=[cwd]
    def finish(cut=False,more=False):
        result=dict(hits=hits,skipped=skipped,excluded=excluded,truncated=cut or more,
                    incomplete=bool(skipped or cut or more))
        if more:
            if offset+len(hits)<=100000:
                result["next_offset"]=offset+len(hits)
            else:
                result["limit"]="Page limit reached. Narrow cwd."
        if cut:
            result["limit"]="Scan budget reached. Narrow cwd."
        return result

    while stack:
        paths=[]
        try:
            listing=os.scandir(plain(stack.pop()))
        except (OSError,ValueError):
            skipped+=1
            continue
        with listing as entries:
            for entry in entries:
                checkpoint(stop,deadline)
                seen+=1
                if seen>50000:
                    return finish(True)
                if (blocked(entry.name) or entry.name.startswith(".") or PRIVATE.search(entry.name)
                        or entry.name.lower() in GENERATED or entry.name.lower().endswith((".min.js",".min.css",".map",".class",".pyc",".jar",".apk",".zip",".exe",".dll",".so",".o"))):
                    excluded+=1
                    continue
                paths.append(Path(entry.path))
        for path in sorted(paths):
            checkpoint(stop,deadline)
            try:
                path=plain(path)
                if path.is_dir():
                    stack.append(path)
                    continue
                rel=path.relative_to(cwd)
                before=source(cwd,rel,FILE_LIMIT).stat()
                if scanned+before.st_size>LIMIT:
                    return finish(True)
                scanned+=before.st_size
                count=0
                page=[]
                previous=deque(maxlen=surrounding)
                for i,text in enumerate(lines(cwd,rel,before,stop,deadline),1):
                    if len(hits)+len(page)>20:
                        continue  # Still validate the rest of the file.
                    text=text.rstrip("\r\n")
                    for hit in page[-surrounding:] if surrounding else ():
                        if i-hit[1]<=surrounding:
                            hit[3].append([i,text[:120]])
                    pos=(text.casefold() if ignore_case else text).find(needle)
                    if pos>=0:
                        count+=1
                        if matched+count>offset:
                            start=max(0,pos-60)
                            hit=[rel.as_posix(),i,("…" if start else "")+text[start:start+320]]
                            if surrounding:
                                hit.append(list(previous))
                            page.append(hit)
                    if surrounding:
                        previous.append([i,text[:120]])
                matched+=count
                for hit in page:
                    if len(hits)>=20 or hits and len(json.dumps([*hits,hit],ensure_ascii=False).encode())>8192:
                        return finish(more=True)
                    hits.append(hit)
            except (InterruptedError,TimeoutError):
                raise
            except (OSError,ValueError):
                skipped+=1
    checkpoint(stop,deadline)
    return finish()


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


def sandbox_check(worker, cwd, op, stop, deadline, profile=None, *, pair=None):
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
            if op == "proposal_diff":
                if WINDOWS:
                    base[4:4] = ["-c", "core.whitespace=cr-at-eol"]
                commands = [base + ["--no-index", "--check", "--", str(pair[0]), str(pair[1])]]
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
                size = out.tell()
                codes.append(code)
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
                # --no-index returns 1 for a clean difference, 3 for whitespace errors.
                # Other failures and diagnostics remain blocking.
                if op == "proposal_diff" and code == 1 and size <= 3000 and not text:
                    codes[-1] = 0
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
        return search(cwd,query,stop,deadline,args.get("offset",0),args.get("ignore_case",False),args.get("surrounding",0))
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

def excerpts(texts,task,budget,stop,deadline,cost):
    """Select whole line groups fairly. Never shorten an explicitly requested range."""
    fixed={k:v for k,v in texts.items() if re.search(r"#L\d+-L\d+$",k)}
    remaining=budget-sum(cost(k)+cost(v)+8 for k,v in fixed.items())
    if len(fixed)==len(texts) or remaining<128*(len(texts)-len(fixed)):
        raise ValueError("Insufficient context for required evidence. Narrow the requested ranges.")
    per=remaining//(len(texts)-len(fixed))
    result=dict(fixed)
    for name,value in texts.items():
        if name in fixed:
            continue
        if cost(name)+cost(value)+8<=per:
            result[name]=value
            continue
        result.update(select(name,io.StringIO(value),task,per,stop,deadline,cost))
    return result


def select(name,stream,task,limit,stop,deadline,cost=None):
    terms=set(re.findall(r"[\w$]{4,}",task.casefold())[:128])-{"with","from","this","that","file","code","function"}
    best=[]
    block=[]
    size=0
    def offer(first,last):
        if not block:
            return
        body="".join(block)
        words=set(re.findall(r"[\w$]{4,}",body.casefold()))
        score=4*len(terms & words)+(first==1)
        item=(score,-first,last,body)
        if len(best)<min(512,limit//128+1):
            heapq.heappush(best,item)
        elif item>best[0]:
            heapq.heapreplace(best,item)
    first=1
    i=0
    for i,line in enumerate(stream,1):
        checkpoint(stop,deadline)
        n=len(line.encode())
        if size+n>min(2048,limit) or len(block)>=24:
            offer(first,i-1)
            first,block,size=i,[],0
        if n>min(8192,limit):
            first=i+1
            continue
        block.append(line)
        size+=n
    offer(first,i)
    chosen={}
    for _,neg,last,body in sorted(best,reverse=True):
        key=f"{name}#L{-neg}-L{last}"
        n=cost(body)+cost(key)+8 if cost else len(body.encode())
        if n<=limit and len(chosen)<16:
            chosen[key]=body
            limit-=n
    if not chosen:
        raise ValueError("Input too large for line excerpts. Supply smaller source sections.")
    return chosen


def bounded_files(cwd,names,stop=None,deadline=float("inf"),*,task="",metrics=None):
    """Validate all paths and identities before using evidence. No implicit execution."""
    from changes import relative
    if not isinstance(names,list) or len(names)>MAX_FILES:
        raise ValueError(f"Input too large. Supply at most {MAX_FILES} files or ranges.")
    plans={}
    total=0
    skipped=[]

    def skip(index,issue):
        reason=SourceIssue(issue.kind,f"Source {index} · {issue}")
        if metrics is None:
            raise reason
        skipped.append((index,reason))

    for index,name in enumerate(names,1):
        checkpoint(stop,deadline)
        if not isinstance(name,str) or not name.isprintable() or "\x00" in name:
            raise ValueError("Invalid source path")
        section=re.fullmatch(r"(.+)#L([1-9]\d{0,7})-L([1-9]\d{0,7})",name)
        raw=section[1] if section else name
        try:
            development(Path(raw))
        except SourceIssue as exc:
            skip(index,exc)
            continue
        rel=relative(raw)
        key=rel.as_posix()+(name[len(section[1]):] if section else "")
        if rel not in plans:
            before=source(cwd,rel,FILE_LIMIT).stat()
            total+=before.st_size
            if total>LIMIT:
                raise ValueError("Input too large. Batch scan exceeds 64 MiB.")
            plans[rel]=(before,{})
        first,last=map(int,section.groups()[1:]) if section else (1,0)
        plans[rel][1].setdefault(key,(index,first,last))
    result={}
    remaining=TEXT_LIMIT
    whole=sum(1 for _,group in plans.values() for _,_,last in group.values() if not last)
    for rel,(before,group) in plans.items():
        # Consume the entire validated stream once, even for overlapping ranges.
        full=next((k for k,(_,_,last) in group.items() if not last),None)
        excerpt=full and total>TEXT_LIMIT and before.st_size>TEXT_LIMIT//len(plans) and metrics is not None
        buffers={k:io.StringIO() for k in group if not excerpt or k!=full}
        used=i=0
        def collect():
            nonlocal used,i
            for i,line in enumerate(lines(cwd,rel,before,stop,deadline),1):
                for k,buf in buffers.items():
                    _,first,last=group[k]
                    if not last or first<=i<=last:
                        used+=len(line.encode())
                        if used>remaining:
                            raise ValueError("Input too large. Selected text exceeds 1 MiB.")
                        buf.write(line)
                yield line
        picked={}
        try:
            if excerpt:
                picked=select(full,collect(),task,32768//whole,stop,deadline)
                used+=sum(len(v.encode()) for v in picked.values())
                metrics["incomplete_evidence"]=True
            else:
                deque(collect(),maxlen=0)
        except SourceIssue as exc:
            for index,_,_ in group.values():
                skip(index,exc)
            continue
        for k,buf in buffers.items():
            index,first,last=group[k]
            if last and not first<=last<=i:
                raise ValueError("Invalid source range. Check line numbers.")
            value=buf.getvalue()
            if metrics is not None and not value.strip():
                skip(index,SourceIssue("missing_evidence","Missing evidence. Empty source file or range."))
            else:
                picked[k]=value
        remaining-=used
        if remaining<0:
            raise ValueError("Input too large. Selected text exceeds 1 MiB.")
        result.update(picked)
    if skipped:
        metrics["skipped_sources"]=[[n,issue.kind] for n,issue in sorted(skipped)]
        if not result:
            raise skipped[0][1]
        metrics["incomplete_evidence"]=True
    return result
