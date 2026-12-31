"""Platform-specific discovery, leases and subprocess containment."""

import contextlib
import ctypes
import os
from pathlib import Path
import signal
import secrets
import subprocess
import sys
import time

WINDOWS = os.name == "nt"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def executable(name):
    """Never use a batch shim or an implicit current-directory search on Windows."""
    filename = name + ".exe" if WINDOWS else name
    for directory in os.get_exec_path():
        base = Path(directory.strip('"'))
        if not base.is_absolute():
            continue
        path = base / filename
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
        if WINDOWS and name == "codex" and (base / "codex.cmd").is_file():
            package = base / "node_modules/@openai/codex"
            for vendor in (package, *package.glob("node_modules/@openai/codex-win32-*")):
                for binary in vendor.glob("vendor/*-pc-windows-msvc/codex/codex.exe"):
                    if binary.is_file():
                        return str(binary)
    if WINDOWS and name == "ollama" and os.getenv("LOCALAPPDATA"):
        path = Path(os.environ["LOCALAPPDATA"]) / "Programs/Ollama/ollama.exe"
        if path.is_file():
            return str(path)
    if name == "codex" and WINDOWS:
        # Store package paths change on every Desktop upgrade.
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        try:
            base = subprocess.check_output(
                [str(shell), "-NoProfile", "-NonInteractive", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                 "(Get-AppxPackage OpenAI.Codex | Select-Object -First 1).InstallLocation"],
                env={k:v for k,v in os.environ.items() if k.upper()!="PSMODULEPATH"},
                stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, creationflags=HIDDEN,
            ).decode("utf-8-sig").strip()
            path = Path(base) / "app/resources/codex.exe"
            if path.is_absolute() and path.is_file():
                return str(path)
        except (OSError, UnicodeError, subprocess.SubprocessError):
            pass
    return None


def codex_binary(override=None):
    value = override or os.getenv("OLLAMA_BRIDGE_CODEX") or executable("codex")
    if not value or not Path(value).is_absolute() or not Path(value).is_file():
        raise ValueError("Codex CLI missing. Specify an absolute executable path.")
    if WINDOWS and Path(value).suffix.lower() != ".exe":
        raise ValueError("Select codex.exe, not a shell shim")
    return str(Path(value).resolve())


@contextlib.contextmanager
def lease(path):
    """Kernel locks survive neither crashes nor reboots. No stale PID cleanup."""
    with path.open("a+b") as handle:
        if WINDOWS:
            import msvcrt
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise BlockingIOError("busy") from exc
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class SlotTimeout(TimeoutError):
    """No execution started while awaiting capacity."""


def _reserve(stack,state,prefix,limit,write,held,cpu):
    # A writer takes every inference and CPU lease, or releases the entire set.
    if write:
        for i in range(8):
            if i!=held:
                try:
                    stack.enter_context(lease(state/f"{prefix}-{i}.lock"))
                except BlockingIOError:
                    # Two existing inference owners must never wait for each other.
                    if held is not None:
                        raise ValueError("Model allocation busy with another inference") from None
                    raise
        for i in range(4):
            stack.enter_context(lease(state/f"cpu-{prefix}-{i}.lock"))
        return held
    for i in range(4 if cpu else limit):
        try:
            stack.enter_context(lease(state/f"{'cpu-'+prefix if cpu else prefix}-{i}.lock"))
            return i
        except BlockingIOError:
            continue
    raise BlockingIOError()


def _ticket(state, prefix, kind):
    # The admission lease serializes issuance across processes. On coarse clocks
    # a random suffix alone can put a later reader ahead of a queued writer.
    start = f"wait-{prefix}-"
    sequence = time.monotonic_ns()
    for path in state.glob(start + "*.lock"):
        stamp = path.name[len(start):].partition("-")[0]
        if len(stamp) == 20 and stamp.isascii() and stamp.isdecimal():
            sequence = max(sequence, int(stamp) + 1)
    return state / f"{start}{sequence:020}-{secrets.token_hex(8)}-{kind}.lock"


def _ahead(state,prefix,ticket,kind):
    # A ticket counts only while its owner holds a kernel lock. Ignore crashed
    # processes. Independent CPU readers may pass a waiting inference, never a writer.
    for path in state.glob(f"wait-{prefix}-*.lock"):
        other=path.stem.rsplit("-",1)[-1]
        if path==ticket or (ticket and path.name>ticket.name and other!="upgrade"):
            continue
        if kind=="upgrade" and other!="upgrade":
            continue
        if kind in ("cpu","model") and other in ("cpu","model") and kind!=other:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with lease(path):
                pass
        except BlockingIOError:
            return True
        except FileNotFoundError:
            continue
    return False


@contextlib.contextmanager
def worker_slot(state, limit, write, held=None, *, prefix="worker", cpu=False, stop=None, deadline=None):
    """Bounded admission across bridge processes. Never repeat the caller's work."""
    if cpu and write:
        raise ValueError("Invalid CPU lease")
    kind="upgrade" if held is not None else "write" if write else "cpu" if cpu else "model"
    end=min(deadline,time.monotonic()+60) if deadline is not None else None
    ticket=None
    with contextlib.ExitStack() as slots:
        with contextlib.ExitStack() as queue:
            while True:
                if stop is not None and stop.is_set():
                    raise InterruptedError()
                if end is not None and time.monotonic()>=end:
                    raise SlotTimeout("Local workers are still busy. The bounded wait expired before execution.")
                try:
                    with lease(state/f"admit-{prefix}.lock"):
                        try:
                            if _ahead(state,prefix,ticket,kind):
                                raise BlockingIOError()
                            index=_reserve(slots,state,prefix,limit,write,held,cpu)
                            queue.close()
                            break
                        except BlockingIOError:
                            slots.close()
                            if end is None:
                                raise ValueError("Workspace busy, retry when workers finish") from None
                            if ticket is None:
                                ticket=_ticket(state, prefix, kind)
                                def cleanup():
                                    with contextlib.suppress(OSError):
                                        ticket.unlink(missing_ok=True)
                                queue.callback(cleanup)
                                queue.enter_context(lease(ticket))
                except BlockingIOError:
                    if end is None:
                        raise ValueError("Workspace busy, retry when workers finish") from None
                time.sleep(min(.05,max(0,end-time.monotonic())))
        if stop is not None and stop.is_set():
            raise InterruptedError()
        yield index


def _windows_job(proc):
    from ctypes import wintypes as w

    class Limits(ctypes.Structure):
        _fields_ = [
            ("per_process", ctypes.c_longlong), ("per_job", ctypes.c_longlong),
            ("flags", w.DWORD), ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t),
            ("active", w.DWORD), ("affinity", ctypes.c_size_t),
            ("priority", w.DWORD), ("scheduling", w.DWORD),
            ("io", ctypes.c_ulonglong * 6), ("memory", ctypes.c_size_t * 4),
        ]

    class Accounting(ctypes.Structure):
        _fields_ = [
            ("times", ctypes.c_longlong * 4),
            ("faults", w.DWORD), ("total", w.DWORD),
            ("active", w.DWORD), ("terminated", w.DWORD),
        ]

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateJobObjectW.argtypes = [w.LPVOID, w.LPCWSTR]
    api.CreateJobObjectW.restype = w.HANDLE
    api.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
    api.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    api.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
    api.QueryInformationJobObject.argtypes = [
        w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPDWORD,
    ]
    api.CloseHandle.argtypes = [w.HANDLE]
    job = api.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = Limits()
    limits.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (api.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            and api.AssignProcessToJobObject(job, int(proc._handle))):
        error = ctypes.WinError(ctypes.get_last_error())
        api.CloseHandle(job)
        raise error

    def stop():
        # Closing the job alone kills children asynchronously. The gate can exit
        # while Codex still holds its SQLite files open, racing scratch cleanup.
        try:
            api.TerminateJobObject(job, 1)
            counters = Accounting()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                if not api.QueryInformationJobObject(
                        job, 1, ctypes.byref(counters), ctypes.sizeof(counters), None):
                    break
                if not counters.active:
                    break
                time.sleep(0.02)
        finally:
            api.CloseHandle(job)  # kill-on-close also covers failed termination

    return stop


# The Windows child cannot spawn descendants before job assignment. The prompt
# travels through a private pipe, never the MCP stream or the command line.
_GATE = """
import subprocess, sys
data = sys.stdin.buffer.read()
if not data:
    sys.exit(1)
sys.exit(subprocess.run(sys.argv[1:], input=data).returncode)
"""


def run_tree(command, cwd, env, prompt, output, deadline, cancel, *, capture_errors=False):
    if WINDOWS:
        command = [sys.executable, "-I", "-S", "-c", _GATE, *command]
    proc = subprocess.Popen(
        command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=output,
        stderr=subprocess.STDOUT if capture_errors else subprocess.DEVNULL,
        start_new_session=not WINDOWS, creationflags=HIDDEN,
    )
    close_job = None
    try:
        if WINDOWS:
            close_job = _windows_job(proc)
        data = prompt.encode("utf-8")
        while True:
            if cancel.is_set():
                raise InterruptedError("Task cancelled")
            if (hasattr(output, "fileno") and
                    os.fstat(output.fileno()).st_size > (4 if capture_errors else 32) * 1024 * 1024):
                raise ValueError("Sandbox output exceeded the capture limit")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Worker timeout")
            try:
                # Python 3.11 on Windows closes stdin on the first communicate().
                if WINDOWS and data is None:
                    proc.wait(timeout=min(remaining, 0.2))
                else:
                    proc.communicate(data, timeout=min(remaining, 0.2))
                return proc.returncode
            except subprocess.TimeoutExpired:
                data = None
    finally:
        if close_job:
            close_job()
        elif not WINDOWS:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
        proc.wait(timeout=5)
        proc.stdin.close()
