"""Allow only installed local roots and plain paths below them."""

import os
from pathlib import Path
import stat


def plain(path):
    path = Path(path)
    if ".." in path.parts or (os.name == "nt" and (
            path.drive.startswith("\\") or any(":" in p or p.endswith((" ", "."))
                                                 for p in path.parts[1:]))):
        raise ValueError("Invalid local path")
    if os.name == "nt" and (os.path.isreserved(path) if hasattr(os.path, "isreserved")
                            else path.is_reserved()):
        raise ValueError("Reserved Windows path")
    for item in (*reversed(path.parents), path):
        st = item.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked paths are not permitted")
    resolved = path.resolve(strict=True)
    if path != resolved:
        raise ValueError("Use the canonical path")
    return resolved


def workspace(root, cwd=None):
    base = Path(root)
    if not base.is_absolute():
        raise ValueError("An absolute workspace root is required")
    target = base / (cwd or ".")
    if base == Path(base.anchor) or not target.is_relative_to(base):
        raise ValueError("Working directory outside permitted workspace")
    plain(base)
    target = plain(target)
    if not target.is_dir():
        raise ValueError("Expected project directory")
    return target


def registry(state, settings):
    projects = {}
    home = state.parent.resolve()
    for entry in [{"path": settings["workspace"], "write": settings.get("allow_write")},
                  *settings.get("additional", [])]:
        root = workspace(entry["path"])
        if (Path.home().resolve().is_relative_to(root) or any(p.lower() in (".git", ".ssh", ".codex", ".aws", ".gnupg", ".azure", ".kube", ".password-store", ".config", ".docker")
                                                for p in root.parts)):
            raise ValueError("Choose an individual project outside sensitive directories")
        if home.is_relative_to(root) or root.is_relative_to(home):
            raise ValueError("Keep the workspace separate from CODEX_HOME")
        if any(root.is_relative_to(p) or p.is_relative_to(root) for p in projects):
            raise ValueError("Trusted workspaces must not overlap")
        projects[root] = entry.get("write") is True
    return projects


def update(values, options):
    """Keep the original single-root settings format usable on upgrades."""
    primary = values.get("workspace")
    extra = values.get("additional", [])
    if options.add_workspace or options.remove_workspace:
        if not primary:
            raise ValueError("Install a primary workspace first")
        entries = [{"path": primary, "write": values["allow_write"]}, *extra]
        path = Path(options.add_workspace or options.remove_workspace)
        if not path.is_absolute():
            raise ValueError("Specify an absolute workspace")
        match = next((e for e in entries if Path(e["path"]) == path), None)
        if options.remove_workspace:
            if not match or len(entries) == 1:
                raise ValueError("Unknown or last workspace. Uninstall to remove the last root.")
            entries.remove(match)
        elif match:
            if options.allow_write is not None:
                match["write"] = options.allow_write
        else:
            entries.append({"path": str(workspace(path)), "write": options.allow_write is True})
        values.update(workspace=entries[0]["path"], allow_write=entries[0]["write"],
                      additional=entries[1:])
    else:
        path = options.workspace or primary or str(Path.cwd())
        new = workspace(Path(path).absolute())
        if primary and new != Path(primary):
            values["allow_write"] = False
        values["workspace"] = str(new)
        if options.allow_write is not None:
            values["allow_write"] = options.allow_write
