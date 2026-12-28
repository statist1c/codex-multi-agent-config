"""Opt-in, per-user Windows shortcuts. Never replace someone else's link."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys

from runtime import HIDDEN, WINDOWS, lease
from storage import encode, digest, read, replace

DESKTOP = {"Start Local AI": "start", "Stop Local AI": "stop", "Restart Local AI": "restart",
           "Free GPU Memory": "free", "Local AI Status": "panel"}


def links(login):
    path = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 2 if login == "menu" else 7 if login else 16, None, 0, path):
        raise ValueError("Windows user folder unavailable")
    items = {"Codex Local Accelerator": "panel"} if login == "menu" else {"Codex Local Accelerator": "auto"} if login else DESKTOP
    return {Path(path.value) / (name+".lnk"): action for name, action in items.items()}


def update(state, login, enable):
    if not WINDOWS or type(enable) is not bool:
        raise ValueError("Windows only")
    marker = state / ("menu.json" if login == "menu" else "login.json" if login else "shortcuts.json")
    with lease(state / "links.lock"):
        hashes = json.loads(read(marker) or b"{}")
        for path, action in links(login).items():
            if path.exists():
                if digest(read(path)) != hashes.get(path.name):
                    raise ValueError("Unmanaged or changed shortcut. Review " + path.name)
                if enable:
                    continue
                path.unlink()
            if enable:
                shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
                target = Path(sys.executable).with_name("pythonw.exe")
                if not target.is_file():
                    raise ValueError("Install Python with pythonw.exe")
                args = subprocess.list2cmdline(["-I", "-B", "-S", str(state / "panel.py"),
                                               action, str(state)])
                script = ("$ErrorActionPreference='Stop';"
                          "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK_FILE);"
                          "$s.TargetPath=$env:LINK_PYTHON;$s.Arguments=$env:LINK_ARGS;$s.Save()")
                subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", script],
                               env=dict(os.environ, LINK_FILE=str(path), LINK_PYTHON=str(target), LINK_ARGS=args),
                               check=True, timeout=12, creationflags=HIDDEN, stdout=subprocess.DEVNULL)
                hashes[path.name] = digest(read(path))
                replace(marker, encode(hashes))
        if not enable:
            replace(marker, None)
    return "Windows shortcuts updated"
