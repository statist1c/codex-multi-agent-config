"""Per-user deployment shared by setup, maintenance and portable distributions."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import integrate as engine
import manage
import control
import panel
import updates
import service
import devices
import shortcuts
import sync
from runtime import HIDDEN, WINDOWS, executable, worker_slot
from storage import read, digest, replace, encode

NAME = "Codex Local Accelerator"
VERSION = engine.VERSION
EXE = "Maintenance.exe"
OLDER = "Previous.exe"
DATA = ("turns.sqlite3", "dashboard-tab", "context-benchmark.json","benchmarks.json", "activity.sqlite3", "observed.json", "inventory.json", "settings.json", "statistics.sqlite3", "evidence.sqlite3", "ollama.log",
        "ollama.previous.log", "usage-summary.json", "server.json", "last-start", "paused",
        "maintenance.json", "update-state.json", "update-options.json", "installed.json")


def registry_path(home):
    return r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CodexLocalAccelerator-" + control.project_id(home)


def register(home, base, remove=False, version=VERSION):
    if not WINDOWS:
        return
    import winreg
    key = registry_path(home)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as entry:
            if winreg.QueryValueEx(entry, "AcceleratorHome")[0] != str(home):
                raise ValueError("Unmanaged Installed apps entry")
    except FileNotFoundError:
        if remove:
            return
    if remove:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        return
    command = subprocess.list2cmdline([str(base/EXE), "/home="+str(home)])
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as entry:
        for name, value in dict(DisplayName=NAME, DisplayVersion=version, Publisher="statist1c",
                                InstallLocation=str(base), DisplayIcon=str(base/EXE), AcceleratorHome=str(home),
                                UninstallString=command+" /uninstall", QuietUninstallString=command+" /uninstall /silent",
                                ModifyPath=command+" /repair").items():
            winreg.SetValueEx(entry, name, 0, winreg.REG_SZ, value)


def package(setup):
    files = {}
    for p in (ROOT/"plugins").rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
            files[p.relative_to(ROOT).as_posix()] = read(p)
    marketplace = json.loads((ROOT/".agents/plugins/marketplace.json").read_bytes())
    marketplace["name"] = engine.MARKET
    files[".agents/plugins/marketplace.json"] = encode(marketplace)
    if setup:
        files[EXE] = read(Path(setup))
    return files


def previous_payload(base,product):
    """Read the retained managed resource in memory. Never execute it to downgrade."""
    import io,zipfile
    path=target(base,OLDER)
    if not product.get("previous") or path.stat().st_size>64<<20:
        raise ValueError("No compatible previous package")
    raw=read(path)
    if digest(raw)!=product["files"].get(OLDER):
        raise ValueError("Previous installer ownership mismatch")
    start=raw.find(b"PK\x03\x04")
    end=start+int.from_bytes(raw[start-4:start],"little")
    if start<4 or end>len(raw) or raw[end-22:end-18]!=b"PK\x05\x06":
        raise ValueError("Unsupported previous package format")
    with zipfile.ZipFile(io.BytesIO(raw[start:end])) as archive:
        if sum(item.file_size for item in archive.infolist())>32<<20:
            raise ValueError("Previous payload too large")
        payload={name:archive.read(name) for name in archive.namelist()}
    versions=json.loads(payload["bridge/version.json"])
    if (versions["product"]!=product["previous"] or versions.get("settings")!=2
            or versions.get("protocol")!=1 or versions.get("statistics")!=2):
        raise ValueError("Incompatible previous runtime")
    manifest=json.loads(payload["plugins/codex-local-accelerator/bridge-files.json"])
    if (not manifest or not set(manifest)<=set(manage.MODULES)
            or any(digest(payload["bridge/"+key])!=value for key,value in manifest.items())):
        raise ValueError("Incompatible previous manifest")
    files={name:data for name,data in payload.items() if name.startswith("plugins/codex-local-accelerator/")}
    catalog=".agents/plugins/marketplace.json"
    files[catalog]=encode(dict(json.loads(payload[catalog]),name=engine.MARKET))
    files[EXE]=raw
    return files,payload


def target(base, name):
    rel = Path(name)
    if (rel.is_absolute() or rel.anchor or ".." in rel.parts or not rel.parts or ":" in name or
            not (name in (EXE,OLDER,".agents/plugins/marketplace.json") or
                 name.startswith("plugins/codex-local-accelerator/"))):
        raise ValueError("Unsafe ownership record")
    path = base/rel
    if path.resolve() != path or base == Path(base.anchor):
        raise ValueError("Refusing redirected installation path")
    return path


def destination(home, options, product):
    default = (Path(os.environ["LOCALAPPDATA"]) if WINDOWS else Path.home()/".local/share")
    default = default/"CodexLocalAccelerator"/control.project_id(home)
    base = Path(product.get("market") or options.directory or default)
    if options.directory and base != Path(options.directory):
        raise ValueError("Location changed. Use the existing installation directory.")
    if (not base.is_absolute() or base.resolve() != base or base == Path(base.anchor) or
            home.is_relative_to(base) or base.is_relative_to(home) or
            (WINDOWS and base.drive.startswith("\\"))):
        raise ValueError("Choose an independent local installation directory")
    return base


def prerequisites(home):
    state = home/manage.STATE
    meta = json.loads(read(home/manage.OWNER) or b"{}")
    settings = json.loads(read(home/control.SETTINGS) or b"{}")
    w = manage.Worker(state, settings)
    info = panel.diagnose(w)
    info.update(architecture=platform.machine(), existing=meta.get("versions",{}).get("product","legacy" if meta else "none"),
                free_MiB=shutil.disk_usage(home.anchor).free >> 20,
                plugin=control.registered(state,True), **devices.report())
    info.pop("engines", None)
    info["configuration"] = bool(read(home/"config.toml"))
    if executable("ollama"):
        with contextlib.suppress(Exception):
            info["ollama_version"] = subprocess.check_output([executable("ollama"),"--version"],
                timeout=6, creationflags=HIDDEN, stderr=subprocess.DEVNULL, text=True).strip()[:100]
    if service.online(w.api):
        info["models"] = w.api.models()
    # List the important checks first. Omit machine paths and configuration contents.
    fields = ("os","architecture","python","desktop","cli","ollama_version","existing","plugin",
              "configuration","gpu","nvidia_driver","vram_free_mib","ram_mib","free_MiB","models",
              "tools_supported","model_check","guidance")
    print("\n".join(f"{key.replace('_',' ').capitalize()}    {info[key]}" for key in fields
                    if info.get(key) is not None))
    if not info.get("cli"):
        raise ValueError("Install Codex Desktop or CLI with plugin support from developers.openai.com/codex")
    if not executable("ollama"):
        raise ValueError("Install Ollama from https://ollama.com/download and reopen Setup")


def restore_files(base, snapshot, published):
    for name in reversed(list(snapshot)):
        path = target(base, name)
        if read(path) == published.get(name):
            replace(path, snapshot[name])


def cleanup_data(home):
    state = home/manage.STATE
    saved = read(state/"update-state.json")
    if (state/"openvino-owner.json").exists():
        import retrieval
        try:
            stamp=json.loads(read(state/"openvino-owner.json"))["digest"]
            retrieval.discard_verified_bundle(state,stamp)
        except (ValueError,TypeError,OSError,KeyError):
            print("Optional bundle could not be verified and may need manual review.")
    for name in DATA:
        path = state/name
        if path.is_file() and not path.is_symlink() and path.resolve() == path and path.stat().st_nlink == 1:
            path.unlink()
    import re
    for path in state.glob("index-*.json"):
        if (re.fullmatch(r"index-[0-9a-f]{24}\.json",path.name) and path.is_file()
                and not path.is_symlink() and path.resolve()==path and path.stat().st_nlink==1):
            path.unlink()
    updates = state/"updates"
    if updates.resolve() == updates and saved:
        for name in ("setup.exe","linux.tar.gz"):
            path = updates/name
            if path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1 and digest(read(path)) == json.loads(saved).get("sha"):
                path.unlink()
    # Do not recurse into user data. Keep unknown files and shared config backups.


def deploy(home, opts):
    action = opts.action
    removing = action in ("uninstall", "rollback")
    if action == "probe":
        return prerequisites(home)
    if (home.is_symlink() or home.resolve() != home or home == Path(home.anchor)
            or home == Path.home() or not home.is_absolute()):
        raise ValueError("Use a canonical Codex home")
    home.mkdir(parents=True,exist_ok=True)
    state = control.safe_dir(home/manage.STATE)
    with control.lock(state), worker_slot(state,8,True,prefix="task"), worker_slot(state,8,True):
        previous = json.loads(read(home/manage.OWNER) or b"{}")
        product = previous.get("product",{})
        base = destination(home,opts,product)
        if action in ("repair","uninstall","rollback") and not product:
            raise ValueError("No matching installation for this Codex home")
        if action == "repair" and product.get("version") != VERSION:
            raise ValueError("Use the matching installer to repair")
        if previous.get("blocks",{}).get("config.toml") and not opts.migrate:
            raise ValueError("Legacy registration found. Select Import existing bridge or use --migrate.")
        if product and updates.version(product["version"]) > updates.version(VERSION) and not opts.restore:
            raise ValueError("Downgrade blocked. Use the verified rollback command.")
        if not product and base.exists() and any(base.iterdir()):
            raise ValueError("Choose an empty installation directory")
        if WINDOWS and not opts.setup:
            raise ValueError("Run the Windows setup executable")
        if not removing:
            sync.sync()
            if not executable("ollama"):
                raise ValueError("Install Ollama from https://ollama.com/download")
            if shutil.disk_usage(base.anchor).free < 128 << 20:
                raise ValueError("At least 128 MiB of free space required")
        old = product.get("files",{})
        payload=None
        version=VERSION
        if action=="previous":
            if product.get("version")!=VERSION or shortcuts.running(state):
                raise ValueError("Exit the tray and use matching Maintenance to restore the previous release")
            files,payload=previous_payload(base,product)
            version=product["previous"]
        else:
            files = {} if removing else package(opts.setup)
        if not removing and EXE in old:
            if opts.restore and old.get(OLDER) != digest(files[EXE]):
                raise ValueError("Previous installer ownership mismatch")
            if product["version"] != version and digest(read(base/EXE)) == old[EXE]:
                files[OLDER] = read(base/EXE)
            elif OLDER in old and digest(read(base/OLDER)) == old[OLDER]:
                files[OLDER] = read(base/OLDER)
        snapshot = {}
        for name in sorted(set(old) | set(files)):
            path = target(base,name)
            data = read(path)
            if name not in old and data is not None:
                raise ValueError("Refusing unowned file "+name)
            if name in old and digest(data) != old[name] and data is not None and action != "repair":
                raise ValueError("Owned package changed. Repair before continuing.")
            snapshot[name] = data
        controls = dict(files={k:digest(v) for k,v in files.items()}, previous=(
            product.get("version") if product.get("version") != version else product.get("previous")
            ) if OLDER in files else None)
        if payload:
            controls["payload"]=payload
        if opts.auto:
            controls["auto_start"] = True
        if opts.models:
            controls["models_dir"] = str(Path(opts.models).resolve(strict=True))
        if opts.endpoint:
            controls["host"] = opts.endpoint
        if opts.context:
            controls["context"] = opts.context
        if removing:
            w = manage.Worker(state, control.load(state)[0])
            if service.ownership(state,w.api):
                raise ValueError("Stop the managed server first. External services are left alone.")
            for marker, kind in [("menu","menu"),("shortcuts",False),("login",True),("tray","tray")]:
                if (state/(marker+".json")).exists():
                    shortcuts.update(state,kind,False,base,check=True)
        # Run the ownership and config preflight before any side effects.
        before = {name:read(home/name) for name in engine.FILES}
        engine.plan(home, before, base, action, controls)
        changed_links = []
        try:
            if not removing:
                for name in snapshot:
                    if read(target(base,name)) != snapshot[name]:
                        raise ValueError("Concurrent package change")
                    if files.get(name) != snapshot[name]:
                        replace(target(base,name),files.get(name))
                for flag, kind, marker in [(opts.menu,"menu","menu"),(opts.desktop,False,"shortcuts"),(opts.login,True,"login"),(getattr(opts,"traylogin",False),"tray","tray")]:
                    if flag and not (state/(marker+".json")).exists():
                        changed_links.append(kind)
                        shortcuts.update(state,kind,True,base)
                register(home,base,version=version)
            engine.apply(home,base,action,controls,lock=False)
        except Exception:
            if product:
                with contextlib.suppress(OSError):
                    replace(state/"maintenance.json",encode(dict(action=action,version=VERSION,result="failed",at=int(time.time()))))
            restore_files(base,snapshot,files)
            for kind in changed_links:
                with contextlib.suppress(Exception):
                    shortcuts.update(state,kind,False,base)
            if not product and WINDOWS and not removing:
                with contextlib.suppress(Exception):
                    register(home,base,True)
            if product:
                with contextlib.suppress(Exception):
                    register(home,base,version=product["version"])
                    engine.cli(home,"add",engine.PLUGIN)
            raise
        if removing:
            for marker, kind in [("menu","menu"),("shortcuts",False),("login",True),("tray","tray")]:
                if (state/(marker+".json")).exists():
                    shortcuts.update(state,kind,False,base)
            register(home,base,True)
            for name,data in snapshot.items():
                path=target(base,name)
                if data is not None and read(path)==data:
                    replace(path,None)
                for parent in path.parents:
                    if parent == base.parent:
                        break
                    with contextlib.suppress(OSError):
                        parent.rmdir()
            if opts.purge and action == "uninstall":
                cleanup_data(home)
        if not removing:
            with contextlib.suppress(OSError):
                replace(state/"maintenance.json",encode(dict(action=action,version=version,result="verified",at=int(time.time()))))
        print(action,"verified",version)
    if WINDOWS and not removing and getattr(opts,"tray",False):
        shortcuts.tray(state,True)
    if opts.open and WINDOWS and not removing:
        subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")),"-I","-B","-S",str(state/"panel.py"),
                          "panel",str(state)],creationflags=HIDDEN,stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action", choices=["probe","install","repair","uninstall","rollback","previous"])
    parser.add_argument("--home",default=os.getenv("CODEX_HOME") or str(Path.home()/".codex"))
    for name in ("directory","setup","models","endpoint"):
        parser.add_argument("--"+name)
    parser.add_argument("--context",type=int)
    for name in ("auto","menu","desktop","login","tray","traylogin","migrate","open","restore"):
        parser.add_argument("--"+name,action="store_true")
    parser.add_argument("--purge",choices=["DELETE-ACCELERATOR-DATA"])
    options=parser.parse_args()
    deploy(Path(options.home),options)


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except Exception as exc:
        print(type(exc).__name__,str(exc)[:480])
        sys.exit(1)
