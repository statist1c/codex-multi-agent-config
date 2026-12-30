"""Opt-in bounded continuity using local evidence, never CLI credentials or thread IDs."""

import hashlib
import json
import os
import tempfile
from pathlib import Path
from runtime import run_tree
import re
import sqlite3
import time

from checks import checkpoint
from projects import plain


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def snapshot(root, stop, deadline):
    """Fail closed on links, oversized projects, submodules and external worktrees."""
    total = entries = 0
    tree = hashlib.sha256()
    stack = [root]
    try:
        while stack:
            folder = stack.pop()
            with os.scandir(plain(folder)) as listing:
                names = []
                for item in listing:
                    entries += 1
                    if entries > 5000:
                        return None
                    names.append(item.name)
            for name in sorted(names):
                checkpoint(stop, deadline)
                path = plain(folder / name)
                rel = path.relative_to(root)
                tree.update(digest(rel.parts).encode())
                if path.is_dir():
                    if rel.as_posix() != ".git/objects":
                        stack.append(path)
                    continue
                meta = path.stat()
                total += meta.st_size
                if name == ".git" or not path.is_file() or meta.st_nlink != 1 or total > 64 << 20:
                    return None
                with path.open("rb") as stream:
                    tree.update(hashlib.file_digest(stream, "sha256").digest())
    except (TimeoutError, InterruptedError):
        raise
    except (ValueError, OSError):
        return None
    return tree.hexdigest()


def open_cache(path):
    if os.path.lexists(path):
        if plain(path).stat().st_nlink != 1:
            raise ValueError("Unsafe evidence database")
    db = sqlite3.connect(path, timeout=2)
    try:
        with db:
            db.execute("PRAGMA secure_delete=ON")
            # Legacy rows have no workspace identifier and cannot be safely reused.
            columns = {row[1] for row in db.execute("PRAGMA table_info(reports)")}
            if columns and "workspace" not in columns:
                db.execute("DROP TABLE reports")
            db.execute("""CREATE TABLE IF NOT EXISTS reports (
                id TEXT PRIMARY KEY, version TEXT, task TEXT, at INTEGER, report TEXT, workspace TEXT)""")
            db.execute("DELETE FROM reports WHERE at < ? OR at > ?", (time.time()-600, time.time()))
        return db
    except BaseException:
        db.close()
        raise


def cache_info(state, root=None, clear=False):
    path = state / "evidence.sqlite3"
    if not os.path.lexists(path):
        return {"entries": 0, "database_bytes": 0}
    db = open_cache(path)
    try:
        where, args = (" WHERE workspace=?", (digest(str(root)),)) if root else ("", ())
        with db:
            if clear:
                db.execute("DELETE FROM reports" + where, args)
            count, size = db.execute(
                "SELECT count(*), coalesce(sum(length(cast(report as blob))),0) FROM reports" + where,
                args).fetchone()
        if clear:
            db.execute("VACUUM")
        return {"entries": count, "report_bytes": size, "database_bytes": path.stat().st_size}
    finally:
        db.close()


def cli_version(worker, binary, stop, deadline):
    from worker import environment, scratch_directory
    with scratch_directory() as scratch, tempfile.TemporaryFile(dir=scratch) as out:
        code = run_tree([binary, "--version"], scratch, environment(scratch, worker.api.url),
                        " ", out, min(deadline, time.monotonic()+5), stop)
        out.seek(0)
        return None if code else out.read(256).decode("utf-8", "replace").strip()


class Session:
    def __init__(self, worker, cwd, name, model, effort, context, task, stop, deadline, identity, binary):
        if not worker.sessions or not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", name):
            raise ValueError("Invalid or disabled local session")
        self.db = worker.state / "evidence.sqlite3"
        version = cli_version(worker, binary, stop, deadline) if identity else None
        self.task = digest(task)
        self.root = next(root for root in worker.projects if cwd.is_relative_to(root))
        stat = self.root.stat()
        self.workspace = digest(str(self.root))
        bridge = [hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(__file__).parent.glob("*.py"))]
        self.key = digest([str(cwd), name, model, effort, context, worker.settings, identity,
                           stat.st_dev, stat.st_ino, version, bridge])
        self.stop, self.deadline = stop, deadline
        self.version = snapshot(self.root, stop, deadline) if version else None
        self.previous = None
        self.hit = False
        if self.version:
            db = open_cache(self.db)
            try:
                with db:
                    row = db.execute("SELECT task, report FROM reports WHERE id=? AND version=?",
                                     (self.key, self.version)).fetchone()
                    if row:
                        self.hit, self.previous = self.task == row[0], row[1]
            finally:
                db.close()

    def save(self, report):
        if len(report)>4096 or not self.version or self.version != snapshot(self.root, self.stop, self.deadline):
            return
        db = open_cache(self.db)
        try:
            with db:
                db.execute("INSERT OR REPLACE INTO reports VALUES (?,?,?,?,?,?)",
                           (self.key, self.version, self.task, int(time.time()), report, self.workspace))
                db.execute("DELETE FROM reports WHERE rowid NOT IN "
                           "(SELECT rowid FROM reports ORDER BY at DESC, rowid DESC LIMIT 8)")
        finally:
            db.close()
