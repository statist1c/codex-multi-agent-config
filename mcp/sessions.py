"""Opt-in bounded continuity using local evidence, never CLI credentials or thread IDs."""

import hashlib
import json
import os
from pathlib import Path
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


class Session:
    def __init__(self, worker, cwd, name, model, effort, context, task, stop, deadline):
        if not worker.sessions or not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", name):
            raise ValueError("Invalid or disabled local session")
        self.db = worker.state / "evidence.sqlite3"
        self.key = digest([str(cwd), name, model, effort, context, worker.settings])
        self.task = digest(task)
        self.root = next(root for root in worker.projects if cwd.is_relative_to(root))
        self.stop, self.deadline = stop, deadline
        self.version = snapshot(self.root, stop, deadline)
        self.previous = None
        self.hit = False
        if self.version:
            db = sqlite3.connect(self.db, timeout=2)
            try:
                with db:
                    db.execute("PRAGMA secure_delete=ON")
                    db.execute("""CREATE TABLE IF NOT EXISTS reports (
                        id TEXT PRIMARY KEY, version TEXT, task TEXT, at INTEGER, report TEXT)""")
                    db.execute("DELETE FROM reports WHERE at < ?", (time.time() - 600,))
                    row = db.execute("SELECT task, report FROM reports WHERE id=? AND version=?",
                                     (self.key, self.version)).fetchone()
                    if row:
                        self.hit, self.previous = self.task == row[0], row[1]
            finally:
                db.close()

    def save(self, report):
        if not self.version or self.version != snapshot(self.root, self.stop, self.deadline):
            return
        db = sqlite3.connect(self.db, timeout=2)
        try:
            with db:
                db.execute("INSERT OR REPLACE INTO reports VALUES (?,?,?,?,?)",
                           (self.key, self.version, self.task, int(time.time()), report[:4096]))
                db.execute("DELETE FROM reports WHERE rowid NOT IN "
                           "(SELECT rowid FROM reports ORDER BY at DESC, rowid DESC LIMIT 8)")
        finally:
            db.close()
