"""Local Ollama lifecycle. No command, PID or endpoint parameters from tools."""
import contextlib
import ctypes
import json
import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from control import load, safe_dir
from local import Ollama, hardware, statistics
from runtime import WINDOWS, HIDDEN, executable, worker_slot
from storage import encode, read, replace


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def online(api):
    if not listening(api.port):
        return None
    try:
        version = api.request("version", timeout=2).get("version")
        if not version or not isinstance(api.request("ps", timeout=2)["models"], list):
            raise ValueError("Invalid Ollama service")
        return version
    except (ValueError, KeyError, TypeError):
        return None


def windows_listener(port, pid):
    size = ctypes.c_uint32()
    query = ctypes.windll.iphlpapi.GetExtendedTcpTable
    query(None, ctypes.byref(size), False, socket.AF_INET, 3, 0)
    buf = ctypes.create_string_buffer(size.value + 4096)
    size.value = len(buf)
    if query(buf, ctypes.byref(size), False, socket.AF_INET, 3, 0):
        return False
    for i in range(struct.unpack_from("<I", buf)[0]):
        _, address, local, _, _, owner = struct.unpack_from("<6I", buf, 4+i*24)
        if address == 0x0100007f and socket.ntohs(local & 65535) == port and owner == pid:
            return True
    return False


def linux_listener(port, pid):
    target = f"0100007F:{port:04X}"
    sockets = {f"socket:[{row[9]}]" for line in Path("/proc/net/tcp").read_text().splitlines()[1:]
               if (row := line.split())[1] == target and row[3] == "0A"}
    for path in Path(f"/proc/{pid}/fd").iterdir():
        with contextlib.suppress(FileNotFoundError):
            if os.readlink(path) in sockets:
                return True
    return False


@contextlib.contextmanager
def process(pid, port):
    """Hold an OS handle over identity check and termination to exclude PID reuse."""
    if WINDOWS:
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(k.OpenProcess(0x1001, False, pid))
        if not handle:
            raise OSError("Process unavailable")
        try:
            times = (ctypes.c_uint64 * 4)()
            name = ctypes.create_unicode_buffer(32768)
            length = ctypes.c_uint32(len(name))
            if not (k.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(length))
                    and k.GetProcessTimes(handle, *[ctypes.byref(times, i*8) for i in range(4)])
                    and windows_listener(port, pid)):
                raise OSError("Listener mismatch")
            yield (times[0], Path(name.value).resolve()), lambda: k.TerminateProcess(handle, 0)
        finally:
            k.CloseHandle(handle)
    else:
        if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
            raise OSError("Linux pidfd required")
        fd = os.pidfd_open(pid)
        try:
            proc = Path("/proc") / str(pid)
            born = (proc / "stat").read_text().rsplit(")", 1)[1].split()[19]
            if not linux_listener(port, pid):
                raise OSError("Listener mismatch")
            yield (born, (proc / "exe").resolve(strict=True)), lambda: signal.pidfd_send_signal(fd, signal.SIGTERM)
        finally:
            os.close(fd)


def ownership(state, api, terminate=False):
    try:
        record = json.loads(read(state / "server.json") or b"{}")
        binary = executable("ollama")
        if not binary or record.get("url") != api.url or type(record.get("pid")) is not int:
            return None
        with process(record["pid"], api.port) as ((born, path), stop):
            if (path == Path(binary).resolve() == Path(record["exe"]) and record["created"] == born
                    and record["file"] == fingerprint(path)):
                if terminate:
                    stop()
                return record["pid"]
    except (KeyError, ValueError, OSError, TypeError, OverflowError):
        pass
    return None


def fingerprint(path):
    stat = path.stat()
    return [stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size]


def serve(state):
    """Bounded log drain, lifetime tied to the child. Never inherits MCP stdio."""
    values, _ = load(state)
    api = Ollama(values["host"])
    binary = executable("ollama")
    if not binary or listening(api.port):
        return
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT", "WINDIR",
        "SYSTEMDRIVE", "HOME", "TEMP", "TMP", "LD_LIBRARY_PATH", "CUDA_VISIBLE_DEVICES",
        "ROCR_VISIBLE_DEVICES", "OLLAMA_MODELS", "OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE"}}
    if values.get("models_dir"):
        folder = Path(values["models_dir"])
        if not folder.is_absolute() or not folder.is_dir():
            raise ValueError("Model directory unavailable")
        env.update(OLLAMA_MODELS=str(folder))
        temp = safe_dir(folder.parent / "tmp")
        env.update(TEMP=str(temp), TMP=str(temp))
    if not values.get("gpu",True):
        env.update(CUDA_VISIBLE_DEVICES="-1",ROCR_VISIBLE_DEVICES="-1",HIP_VISIBLE_DEVICES="-1",
                   OLLAMA_VULKAN="0")
    env.update(OLLAMA_HOST=api.url, OLLAMA_NO_CLOUD="1", OLLAMA_NUM_PARALLEL="1",
               OLLAMA_MAX_LOADED_MODELS="1", OLLAMA_CONTEXT_LENGTH=str(values["context"]),
               OLLAMA_KEEP_ALIVE=str(values["keep_alive"])+"s" if values.get("idle", True) else "-1")
    log = state / "ollama.log"
    if log.exists() and log.stat().st_size > 1024 * 1024:
        raise ValueError("Oversized log. Archive it before startup.")
    read(log)
    with subprocess.Popen([binary, "serve"], cwd=state, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=HIDDEN) as child:
        try:
            deadline = time.monotonic() + 16
            while child.poll() is None and time.monotonic() < deadline:
                if listening(api.port):
                    with process(child.pid, api.port) as ((born, path), _):
                        if path != Path(binary).resolve():
                            raise ValueError("Executable mismatch")
                        replace(state / "server.json", encode(dict(pid=child.pid, url=api.url,
                                gpu=values.get("gpu",True),created=born, exe=str(path), file=fingerprint(path))))
                    break
                time.sleep(.15)
            else:
                return
            while chunk := child.stdout.read1(8192):
                if log.exists() and log.stat().st_size >= 512 * 1024:
                    os.replace(log, state / "ollama.previous.log")
                with log.open("ab") as stream:
                    stream.write(chunk)
        finally:
            if child.poll() is None:
                child.terminate()


def start(worker, automatic=False):
    state, api = worker.state, worker.api
    pause = state / "paused"
    if online(api):
        if not automatic:
            pause.unlink(missing_ok=True)
        return "Reused online Ollama"
    if listening(api.port):
        raise ValueError("Port occupied by an incompatible or unresponsive service")
    attempt = state / "last-start"
    if automatic and (pause.exists() or attempt.exists() and time.time()-attempt.stat().st_mtime < 60):
        raise ValueError("Auto-start paused or cooling down. Use Start Server.")
    if not executable("ollama"):
        raise ValueError("Install Ollama and refresh Codex")
    attempt.touch()
    proc = subprocess.Popen([sys.executable, "-I", "-B", "-S", str(Path(__file__).resolve()), str(state)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            cwd=state, creationflags=HIDDEN, start_new_session=not WINDOWS)
    # Reap the supervisor when this long-lived MCP host outlives Ollama.
    import threading
    threading.Thread(target=proc.wait, daemon=True).start()
    deadline = time.monotonic()+20
    while time.monotonic() < deadline and proc.poll() is None:
        if ownership(state, api) and online(api):
            pause.unlink(missing_ok=True)
            return "Started managed Ollama"
        time.sleep(.25)
    raise ValueError("Startup failed. Check Ollama installation, model directory and launch permissions.")


def unload(worker):
    api, model = worker.api, worker.model
    api.verify(model)
    if not api.residency(model)["resident"]:
        return "Model already unloaded"
    before = hardware().get("vram_used_mib")
    api.request("generate", {"model": model, "keep_alive": 0, "stream": False}, timeout=15)
    for _ in range(40):
        if not api.residency(model)["resident"] and online(api):
            return dict(unloaded=model, before_mib=before, after_mib=hardware().get("vram_used_mib"))
        time.sleep(.25)
    raise ValueError("Unload not confirmed")


def stop(worker):
    state, api = worker.state, worker.api
    if listening(api.port):
        if not ownership(state, api) or not online(api):
            raise ValueError("External or unverified server. Use its own controls.")
        loaded = api.request("ps")["models"]
        if any(worker.model not in (m.get("model"), m.get("name")) for m in loaded):
            raise ValueError("Other models are loaded. Close them first.")
        if loaded:
            unload(worker)
        if not ownership(state, api, terminate=True):
            raise ValueError("Process identity changed")
        for _ in range(40):
            if not listening(api.port):
                break
            time.sleep(.25)
        else:
            raise ValueError("Shutdown not confirmed")
    (state / "paused").touch()
    (state / "server.json").unlink(missing_ok=True)
    return "Stopped. Automatic startup suspended until Start Server."


def action(worker, name, *, cancel=None, deadline=None):
    with worker_slot(worker.state,8,True,stop=cancel,deadline=deadline):
        worker.current()
        if name in ("load","auto","benchmark"):
            from control import admission
            admission(getattr(worker,"values",{}))
        if name in ("stop", "restart"):
            result = stop(worker)
            if name == "stop":
                return result
        if name in ("start", "restart", "auto"):
            return start(worker, name == "auto")
        if name == "free":
            return unload(worker)
        if name in ("load","benchmark"):
            permitted(worker)
        if name == "load":
            import threading
            from local import pressure
            limits = {}
            worker.api.verify(worker.model,limits=limits)
            pressure(hardware(),worker.api.residency(worker.model),worker.context,limits.get("model_mib"))
            worker.api.allocate(worker.model,worker.context,worker.keep_alive,time.monotonic()+120,threading.Event())
            result=worker.api.residency(worker.model)
            permitted(worker,result)
            if not result.get("resident"):
                raise ValueError("Residency not confirmed")
            return result
        if name == "benchmark":
            result = measure(worker,worker.model,worker.context)
            statistics(worker.state, "benchmark", result)
            return result
        raise ValueError("Unknown server action")


def permitted(w,resident=None):
    """Check policy before preloading and require affirmative placement before generation."""
    from control import admission,device
    values=getattr(w,"values",{})
    admission(values)
    gpu,cpu=values.get("gpu",True),values.get("cpu",True)
    if not gpu:
        if not ownership(w.state,w.api) or json.loads(read(w.state/"server.json")).get("gpu",True):
            raise ValueError("CPU only requires restarting the dedicated managed server with GPU off")
        if resident is not None and device(resident)!="CPU":
            raise ValueError("CPU placement could not be verified")
    if not cpu and resident is not None and (device(resident)!="GPU" or resident.get("cpu_offload") is not False):
        raise ValueError("Full GPU placement required. Reduce context or free VRAM.")


def measure(w,model,context,case=None,effort=None,stop=None):
    import threading
    permitted(w)
    stop=stop or threading.Event()
    if not w.values.get("gpu",True) or not w.values.get("cpu",True):
        from local import pressure
        limits={}
        w.api.verify(model,effort,limits)
        pressure(hardware(),w.api.residency(model),context,limits.get("model_mib"))
        w.api.allocate(model,context,w.keep_alive,time.monotonic()+120,stop)
        permitted(w,w.api.residency(model))
    result=w.api.benchmark(model,context,case,effort,stop)
    permitted(w,result)
    return result


def details(w,model):
    limits={}
    w.api.verify(model,limits=limits)
    info=w.api.request("show",{"model":model})
    maximum=max((v for k,v in info.get("model_info",{}).items()
                 if k.endswith(".context_length") and type(v) is int),default=None)
    return dict(model=model,quantization=info.get("details",{}).get("quantization_level"),
                maximum=maximum,runtime=online(w.api),**limits)


def identity(w,model):
    import devices
    hw=devices.report()
    return dict(details(w,model),**{k:hw.get(k) for k in ("gpu","cpu","vram_mib","nvidia_driver","ram_mib")},
                permissions=[w.values.get(k,True) for k in ("gpu","cpu")])


def history(state):
    return json.loads(read(state/"benchmarks.json") or b"[]")


def start_benchmark(w,options):
    import threading,uuid,workloads,outcomes,control
    from local import integer,model_id
    mode=options.get("suite","quick")
    model=model_id(options.get("model",w.model))
    context=integer(options.get("context",w.context),2048,65536)
    cases={"quick":["python"],"complete":list(workloads.CASES),"retrieval":["retrieval"]}.get(mode)
    if not cases or mode=="retrieval" and context<8192:
        raise ValueError("Select a supported benchmark. Retrieval requires at least 8K.")
    permitted(w)
    key=uuid.uuid4().hex
    job=outcomes.Activity(w.state,threading.Event(),dict(delegation_id=key,model=model,context=context,category="benchmark"))
    def run():
        try:
            with worker_slot(w.state,8,True),worker_slot(w.state,8,True,prefix="task"):
                w.current()
                job.stage("Benchmark · inventory")
                config=identity(w,model)
                samples=[]
                for i,case in enumerate(cases,1):
                    if job.is_set():
                        raise InterruptedError()
                    w.current()
                    job.stage(f"Benchmark · {i}/{len(cases)} · {case}")
                    result=measure(w,model,context,case if case!="retrieval" else None,
                                   "low" if case=="retrieval" else None,job)
                    if job.is_set():
                        raise InterruptedError()
                    result["device"]=control.device(result)
                    statistics(w.state,"benchmark",result)
                    samples.append(result)
                if job.is_set():
                    raise InterruptedError()
                record=dict(id=key,at=int(time.time()),config=config,context=context,suite=mode,samples=samples)
                replace(w.state/"benchmarks.json",encode([record,*history(w.state)[:14]]))
                job.stage("Benchmark complete · refresh results")
        except InterruptedError:
            job.stage("Benchmark cancelled")
        except (ValueError,OSError,KeyError,TypeError):
            job.stage("Benchmark failed · check server, task slots, device and model")
        finally:
            job.close()
    with worker_slot(w.state,8,True):
        w.current()
        details(w,model)
    threading.Thread(target=run,daemon=True).start()
    return "Benchmark requested. Follow or cancel in Activity and refresh results when complete."


def resident_choice(w,category):
    """Reuse only an authorized, already warm alternative. Never evict to switch."""
    import sqlite3,contextlib
    preferred=w.model
    alt=w.values.get("alternate_model")
    if (not alt or alt==preferred or not w.values.get("auto_model") or
            w.values.get("mode")!="auto" or w.reasoning!="auto"):
        return preferred
    try:
        if w.api.residency(preferred).get("resident"):
            return preferred
        live=w.api.residency(alt)
        if (not live.get("resident") or live.get("cpu_offload") is not False
                or (live.get("loaded_context") or 0)<w.context):
            return preferred
        for row in history(w.state):
            if row["config"]["model"]!=alt or row.get("suite")!="complete":
                continue
            if row["context"]<w.context or recommendation(w,row["id"])["model"]!=alt:
                break
            if row["config"].get("server_context",w.context)!=live["loaded_context"]:
                break
            # A reviewed rejection for this digest/category vetoes reuse until
            # a later acceptance. Missing history leaves the benchmark in charge.
            database=w.state/"statistics.sqlite3"
            if database.exists():
                with contextlib.closing(sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)) as db:
                    decision=db.execute("""SELECT json_extract(f.data,'$.outcome') FROM events e
                        JOIN events f ON f.kind='feedback' AND json_extract(f.data,'$.delegation_id')=
                        json_extract(e.data,'$.delegation_id') WHERE json_extract(e.data,'$.model_digest')=?
                        AND json_extract(e.data,'$.category')=? ORDER BY f.rowid DESC LIMIT 1""",
                        (row["config"]["model_digest"],category)).fetchone()
                    if decision and decision[0]!="accepted":
                        break
            return alt
    except (ValueError,TypeError,KeyError,AttributeError,OSError,sqlite3.Error):
        pass
    return preferred


def recommendation(w,key):
    item=next((x for x in history(w.state) if x["id"]==key),None)
    if not item or item["suite"]!="complete" or len(item["samples"])<5:
        raise ValueError("Run a complete benchmark first")
    settings=item["config"]
    if (not 0<=time.time()-item["at"]<=30*86400 or not settings.get("model_digest") or
            identity(w,settings["model"])!=settings):
        raise ValueError("Stale results. Repeat after model, runtime or device changes.")
    if not all(s.get("correct") and s["device"]=="GPU" and s.get("tokens_per_second")
               and s.get("loaded_context",0)>=item["context"] for s in item["samples"]):
        raise ValueError("Require correct answers and confirmed GPU residency at this context")
    return dict(model=settings["model"],context=item["context"],workers=1)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
