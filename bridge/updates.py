"""Bounded GitHub release checks. No shell, API key or automatic unsigned execution."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import urlsplit, urljoin

import control
from runtime import WINDOWS, HIDDEN, lease, worker_slot
from storage import encode, read, replace, digest

REPO = "statist1c/codex-multi-agent-config"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
LIMIT = 64 << 20
VERSION = control.VERSIONS["product"]
DEFAULT = dict(check=True, download=False, experimental=False, notify=True, interval=24)
CHANNEL = "update-state.json"
# There is no authorized signing identity pinned in this release.
PUBLISHER_THUMBPRINT = None


def version(text):
    match = re.fullmatch(r"v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?",text)
    if not match:
        raise ValueError("Invalid version")
    pre = match[4]
    parts = tuple((0,int(p)) if p.isdigit() else (1,p) for p in pre.split(".")) if pre else ()
    return (*map(int,match.groups()[:3]),not pre,parts)


def fetch(url, limit, progress=None):
    if url != API and not url.startswith(f"https://github.com/{REPO}/releases/download/"):
        raise ValueError("Unexpected release URL")
    for _ in range(4):
        parts=urlsplit(url)
        if (parts.scheme!="https" or parts.netloc not in
                ("api.github.com","github.com","release-assets.githubusercontent.com","objects.githubusercontent.com")):
            raise ValueError("Untrusted redirect")
        conn=http.client.HTTPSConnection(parts.netloc,timeout=12)
        try:
            conn.request("GET",parts.path+("?"+parts.query if parts.query else ""),
                         headers={"User-Agent":"CodexLocalAccelerator/"+VERSION})
            r=conn.getresponse()
            if r.status in (301,302,303,307,308):
                url=urljoin(url,r.getheader("Location"))
                continue
            if r.status in (403,429):
                raise ValueError("GitHub rate limited. Try later.")
            if r.status!=200 or int(r.getheader("Content-Length",0))>limit:
                raise ValueError("Release unavailable or oversized")
            data=bytearray()
            while chunk:=r.read(65536):
                data.extend(chunk)
                if len(data)>limit:
                    raise ValueError("Release too large")
                if progress:
                    progress(len(data))
            return bytes(data)
        finally:
            conn.close()
    raise ValueError("Too many redirects")


def choose(releases, experimental=False):
    candidates=[]
    for item in releases:
        tag=item["tag_name"]
        if item.get("draft") or not re.fullmatch(r"v\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?",tag):
            continue
        if not experimental and (item.get("prerelease") or "-" in tag):
            continue
        notes=item.get("body") or ""
        minimum=re.search(r"(?m)^Minimum accelerator version ([0-9.]+)$",notes)
        if minimum and version(minimum[1])>version(VERSION):
            continue
        target=tag[1:]
        name=(f"CodexLocalAccelerator-Setup-{target}-x64.exe" if WINDOWS
              else f"CodexLocalAccelerator-Linux-{target}.tar.gz")
        asset=next((x for x in item["assets"] if x["name"]==name),None)
        if not asset or not 0<asset["size"]<=LIMIT:
            continue
        url=f"https://github.com/{REPO}/releases/download/{tag}/{name}"
        if asset["browser_download_url"]!=url or not re.fullmatch(r"sha256:[0-9a-f]{64}",asset.get("digest") or ""):
            continue
        candidates.append(dict(latest=target,available=version(target)>version(VERSION),notes=notes[:4000],
                               size=asset["size"],sha=asset["digest"][7:],url=url))
    return max(candidates,key=lambda x:version(x["latest"]),default={"available":False})


def state_info(state):
    config=json.loads(read(state/"update-options.json") or b"{}")
    return {**DEFAULT,**config},json.loads(read(state/CHANNEL) or b"{}")


def product(state):
    return json.loads(read(state/"installed.json") or b"{}").get("product",{})


def status(state):
    installed = product(state)
    last=json.loads(read(state/"maintenance.json") or b"{}")
    try:
        with lease(state/"update.lock"):
            settings,result=state_info(state)
            busy=False
    except BlockingIOError:
        settings,result=state_info(state)
        busy=True
    status=result.get("status")
    active=status in ("Checking","Downloading","Verifying")
    failed=status and status not in ("Available","No compatible newer release","Ready for review","Cancelled") and not active
    if active and not busy:
        result=dict(status="Interrupted. Check for updates again.",checked=result.get("checked"))
        phase="Interrupted"
    elif failed or status=="Cancelled":
        phase="Cancelled" if status=="Cancelled" else "Failed"
        if not result.get("offer_checked"):
            result={k:v for k,v in result.items() if k in ("checked","status")}
    elif active:
        phase=status
    else:
        phase="Not checked" if not status else "Up to date"
    available = bool(result.get("available") and result.get("latest")
                     and version(result["latest"]) > version(VERSION)
                     and (settings["experimental"] or "-" not in result["latest"]))
    result["available"]=available
    staged = state/"updates"/("setup.exe" if WINDOWS else "linux.tar.gz")
    ready = False
    if available and result.get("status")=="Ready for review":
        try:
            ready = (staged.resolve()==staged and staged.is_file() and staged.stat().st_nlink==1
                     and staged.stat().st_size==result.get("size") and bool(result.get("verification"))
                     and staged.stat().st_mtime_ns==result.get("verified_mtime"))
        except OSError:
            pass
        if not ready:
            result["status"]="Staged file changed or missing. Download again."
            phase="Failed"
    if ready:
        phase="Ready to install" if WINDOWS else "Ready for manual installation"
    elif phase=="Up to date":
        if available:
            phase="Update available"
        else:
            result["status"]="No compatible newer release"
    if not available:
        for key in ("received","size","sha","url","notes","verified_mtime","verification"):
            result.pop(key,None)
    elif not ready:
        result.pop("verification",None)
    result["phase"]=phase
    return dict(busy=busy,cancellable=busy and active,can_download=available and not busy and not ready,
                can_install=WINDOWS and bool(installed) and ready and not busy,
                options=settings, result=result, last=last, maintenance=bool(installed), previous=installed.get("previous") or ("Direct bridge" if installed.get("legacy") else None),
                auto_install=False, signing_available=bool(PUBLISHER_THUMBPRINT))


def verify(path, info):
    if (path.resolve()!=path or path.stat().st_nlink!=1 or path.stat().st_size!=info["size"]
            or info["size"]>LIMIT or digest(read(path))!=info["sha"]):
        raise ValueError("Package checksum or size mismatch")
    if not WINDOWS:
        return "Checksum matched. Manual Linux installation only."
    shell=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    # PowerShell 7 can export a PSModulePath incompatible with Windows PowerShell.
    # Load only the OS verifier from the system shell. Never run downloaded scripts.
    env = {k:v for k,v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    env["CLA_FILE"] = str(path)
    code = ("$ErrorActionPreference='Stop';"
            r"Import-Module -Name ($PSHOME+'\Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1');"
            r"$s=Microsoft.PowerShell.Security\Get-AuthenticodeSignature -LiteralPath $env:CLA_FILE;"
            "Write-Output ($s.Status.ToString()+'|'+$s.SignerCertificate.Thumbprint)")
    try:
        line = subprocess.check_output([str(shell),"-NoProfile","-NonInteractive","-Command",code],
            stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env,creationflags=HIDDEN,
            timeout=15,text=True).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Windows signature check unavailable. Installation blocked.") from exc
    if line=="NotSigned|":
        return "Unsigned. SHA-256 matched. Manual approval required."
    if not line.startswith("Valid|"):
        raise ValueError("Invalid Authenticode signature")
    return "Valid Authenticode signature. Publisher approval required."


def check(state, download=False, *, automatic=False, expected=None, started=None, offer=None):
    with lease(state/"update.lock"):
        settings,last=state_info(state)
        if expected is not None and settings!=expected:
            raise ValueError("Update preferences changed. Refresh first.")
        if automatic and not due(settings,last):
            return
        info=dict(checked=int(time.time()),status="Checking")
        flag=state/"cancel-update"
        flag.unlink(missing_ok=True)
        def save():
            # A Windows reader can briefly block atomic replacement during polling.
            for delay in (.01,.03,.09,None):
                try:
                    replace(state/CHANNEL,encode(info))
                    return
                except PermissionError as exc:
                    if delay is None or getattr(exc,"winerror",None) not in (5,32):
                        raise
                    time.sleep(delay)
        def progress(n):
            if flag.exists():
                raise ValueError("Cancelled")
            info.update(received=n,status="Downloading")
            save()
        save()
        if started:
            started.set()
        try:
            info.update(choose(json.loads(fetch(API,3<<20)),settings["experimental"]))
            if offer and any(info.get(k)!=offer.get(k) for k in ("latest","sha","url","size")):
                raise ValueError("Release changed. Check again before downloading.")
            info["offer_checked"]=True
            if flag.exists():
                raise ValueError("Cancelled")
            info["status"]="Available" if info["available"] else "No compatible newer release"
            if (info["available"] and last.get("status")=="Ready for review"
                    and all(info[k]==last.get(k) for k in ("latest","sha","size","url")) and not download):
                cached = state/"updates"/("setup.exe" if WINDOWS else "linux.tar.gz")
                if cached.is_file():
                    info.update(status="Verifying",received=info["size"])
                    save()
                    message=verify(cached,info)
                    if flag.exists():
                        raise ValueError("Cancelled")
                    info.update(verification=message,status="Ready for review",verified_mtime=cached.stat().st_mtime_ns)
                    return
            if info["available"] and (download or settings["download"]):
                if shutil.disk_usage(state).free<info["size"]+(128<<20):
                    raise ValueError("Insufficient staging space")
                folder=control.safe_dir(state/"updates")
                path=folder/("setup.exe" if WINDOWS else "linux.tar.gz")
                progress(0)
                data=fetch(info["url"],info["size"],progress)
                if len(data)!=info["size"] or digest(data)!=info["sha"]:
                    raise ValueError("Download truncated or incorrect SHA-256")
                if flag.exists():
                    raise ValueError("Cancelled")
                replace(path,data)
                info["status"]="Verifying"
                save()
                message=verify(path,info)
                if flag.exists():
                    raise ValueError("Cancelled")
                info.update(verification=message,status="Ready for review",verified_mtime=path.stat().st_mtime_ns)
        except json.JSONDecodeError:
            info["status"]="GitHub returned unreadable release information. Try again later."
        except ValueError as exc:
            info["status"]=str(exc)[:160]
        except Exception:
            info["status"]="Network or verification failure. Retry later."
        finally:
            save()


def due(settings,last):
    elapsed=time.time()-last.get("checked",0)
    return settings["check"] and (elapsed<0 or elapsed>=settings["interval"]*3600)


def schedule(state, manual=False, download=False, *, expected=None, offer=None):
    settings,last=state_info(state)
    if not manual and not due(settings,last):
        return
    # For manual requests acknowledge startup only once Checking is persisted.
    started=threading.Event()
    errors=[]
    def run():
        try:
            check(state,download,automatic=not manual,expected=expected,started=started,offer=offer)
        except (ValueError,OSError) as exc:
            errors.append(exc)
        finally:
            started.set()
    threading.Thread(target=run,daemon=True).start()
    if manual:
        if not started.wait(2):
            raise TimeoutError("Update startup not confirmed. Refresh first.")
        if errors:
            raise errors[0]


# Keep the process handle while setup is running, across dashboard refreshes.
_launches={}


def command(state, action, changes, *, expected_options=None, confirm=None, current=None, offer=None):
    if action=="update-options":
        if (not isinstance(changes,dict) or changes.keys()!=DEFAULT.keys() or
                type(changes["interval"]) is not int or not 1<=changes["interval"]<=720 or
                any(type(v) is not bool for k,v in changes.items() if k!="interval")):
            raise ValueError("Invalid update preferences")
        with lease(state/"update.lock"):
            if expected_options is not None and expected_options!=state_info(state)[0]:
                raise ValueError("Update preferences changed. Reload before saving.")
            replace(state/"update-options.json",encode(changes))
            replace(state/CHANNEL,None)
        return "Updated release preferences"
    if action=="update-cancel":
        (state/"cancel-update").touch()
        return "Cancellation requested"
    if action in ("update-check","update-download"):
        snapshot=status(state)
        download=action=="update-download"
        if download and not snapshot["can_download"]:
            raise ValueError("Check for a newer compatible release before downloading.")
        if snapshot["busy"]:
            raise ValueError("An update is already in progress.")
        schedule(state,True,download,expected=expected_options,offer=(offer or snapshot["result"]) if download else None)
        return "Update requested"
    if not WINDOWS:
        raise ValueError("Use the Linux maintenance script")
    with lease(state/"update.lock"), worker_slot(state,8,True):
        prior=_launches.get(state)
        if prior is not None and prior.poll() is None:
            raise ValueError("Installer already open. Finish setup first.")
        owner=product(state)
        if not owner:
            raise ValueError("Use the full installer for maintenance")
        args=["/home="+str(state.parent)]
        if action in ("update-repair","update-rollback"):
            legacy = action=="update-rollback" and not owner.get("previous") and owner.get("legacy")
            key="Maintenance.exe"
            exe=Path(owner["market"])/key
            if not owner["files"].get(key) or digest(read(exe))!=owner["files"][key]:
                raise ValueError("Owned installer unavailable. Use the release recovery guide.")
            args.append("/repair" if action=="update-repair" else "/rollback" if legacy else "/previous")
        elif action=="update-install":
            settings,info=state_info(state)
            if info.get("status")!="Ready for review":
                raise ValueError("Download and verify first")
            if offer and any(info.get(k)!=offer.get(k) for k in ("latest","sha","url","size")):
                raise ValueError("Staged release changed. Refresh first.")
            exe=state/"updates/setup.exe"
            try:
                latest=choose(json.loads(fetch(API,3<<20)),settings["experimental"])
                if not latest["available"] or any(info.get(k)!=latest[k] for k in ("latest","sha","url","size")):
                    raise ValueError("Release changed. Check again.")
                message=verify(exe,latest)
            except (ValueError,OSError,http.client.HTTPException) as exc:
                reason=str(exc)[:160] if isinstance(exc,ValueError) else "Network or verification failure. Check again."
                replace(state/CHANNEL,encode(dict(status=reason,checked=int(time.time()))))
                raise ValueError(reason) from exc
            import ctypes
            question=f"{message}\nOpen GitHub release {latest['latest']}?\nSHA-256 {latest['sha']}"
            question+="\nInstallation folder · "+str(state.parent)
            if confirm:
                if confirm(question) is not True:
                    raise ValueError("Cancelled")
            elif ctypes.windll.user32.MessageBoxW(None,question,"Review installer",0x134)!=6:
                raise ValueError("Cancelled")
            if settings!=state_info(state)[0]:
                raise ValueError("Update preferences changed. Review again.")
            if digest(read(exe))!=latest["sha"]:
                raise ValueError("Staged package changed")
        else:
            raise ValueError("Unknown update action")
        if current:
            current()
        _launches[state]=subprocess.Popen([str(exe),*args],cwd=state,stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return "Installer opened. Finish setup and reopen Codex to verify activation."
