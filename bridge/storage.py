"""Common atomic storage and backup protocol."""
from datetime import datetime, timezone
import hashlib
import json
import os
import sys
from pathlib import Path
import stat
import tempfile
import tomllib

ARCHIVE = "ollama-bridge-backups"


def read(path):
    if path.is_symlink() or getattr(path.lstat() if path.exists() else None,
                                    "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Refusing linked file {path.name}")
    if path.exists() and path.stat().st_nlink != 1:
        raise ValueError(f"Refusing hard-linked file {path.name}")
    return path.read_bytes() if path.exists() else None


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def replace(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        if path.exists():
            temporary.chmod(stat.S_IMODE(path.stat().st_mode))
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def encode(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def timestamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def transaction(home, desired, before, dry, stamp=None):
    changed = {k: v for k, v in desired.items() if v != before[k]}
    if not changed:
        print("Already up to date.", file=sys.stderr)
        return
    print("Planned files:", ", ".join(changed), file=sys.stderr)
    if dry:
        return
    stamp = stamp or timestamp()
    backup = home / ARCHIVE / stamp
    backup.mkdir(mode=0o700)
    manifest = {}
    for name, data in changed.items():
        old = before[name]
        if old is not None:
            replace(backup / name, old)
        manifest[name] = [digest(old), digest(data)]
    replace(backup / "manifest.json", encode(manifest))
    print("Backup:", backup, file=sys.stderr)
    applied = []
    try:
        for name, data in changed.items():
            if read(home / name) != before[name]:
                raise ValueError(f"Concurrent edit to {name}. Retry when idle.")
            replace(home / name, data)
            applied.append(name)
        replace(backup / "complete", b"")
    except BaseException:
        for name in reversed(applied):
            if read(home / name) == changed[name]:
                replace(home / name, before[name])
        raise
