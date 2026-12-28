"""Plugin adapter. Execute only an installed, compatible, verified bridge."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tomllib

ROOT = Path(__file__).resolve().parent
VERSION = json.loads((ROOT / "plugin.json").read_bytes())["version"]
MESSAGE = "Install or repair Codex Local Accelerator " + VERSION + " from the project's GitHub Releases. Reopen Codex."


def locate(root):
    if (root.parent.name != "codex-local-accelerator" or root.parents[1].name not in ("statist1c-local", "accelerator-installed")
            or root.parents[2].name != "cache" or root.parents[3].name != "plugins"):
        raise ValueError("unexpected marketplace layout")
    return root.parents[4] / "ollama-bridge"


def check(state):
    if state.resolve() != state or state.is_symlink():
        raise ValueError("redirected bridge directory")
    record = json.loads((state / "installed.json").read_bytes())
    version = record.get("versions", {})
    if (version.get("bridge") != VERSION or version.get("protocol") != 1
            or version.get("settings") != 2 or version.get("statistics") != 2):
        raise ValueError("incompatible bridge")
    if record.get("blocks", {}).get("config.toml"):
        raise ValueError("direct bridge active")
    cfg = tomllib.loads((state.parent / "config.toml").read_text(encoding="utf-8-sig"))
    enabled = [key for key, value in cfg.get("plugins", {}).items()
               if key.startswith("codex-local-accelerator@") and value.get("enabled")]
    if ("ollama_bridge" in cfg.get("mcp_servers", {}) or
            enabled != ["codex-local-accelerator@" + ROOT.parents[1].name]):
        raise ValueError("conflicting registration or disabled plugin")
    required = json.loads((ROOT / "bridge-files.json").read_bytes())
    if not required or "ollama_bridge.py" not in required:
        raise ValueError("incomplete plugin")
    for name, fingerprint in required.items():
        path = state / name
        if (path.parent != state or path.resolve() != path or path.stat().st_nlink != 1
                or record["owned"].get("ollama-bridge/" + name) != fingerprint
                or hashlib.sha256(path.read_bytes()).hexdigest() != fingerprint):
            raise ValueError("bridge integrity mismatch")
    if json.loads((state / "version.json").read_bytes()) != version:
        raise ValueError("version record mismatch")
    return version


def unavailable(reason):
    # No state-changing or inference tools until installation is complete.
    info = {"enabled": False, "plugin": VERSION, "compatible": False,
            "reason": reason, "instructions": MESSAGE}
    for line in sys.stdin.buffer:
        try:
            frame = json.loads(line)
            if "id" not in frame:
                continue
            method = frame["method"]
            response = {"jsonrpc":"2.0", "id":frame["id"]}
            if method == "initialize":
                data = {"serverInfo":{"name":"accelerator-setup","version":VERSION},
                        "protocolVersion":"2025-11-25","capabilities":{"tools":{}}}
            elif method == "tools/list":
                data = {"tools":[{"name":"get_accelerator_status","description":MESSAGE,
                                  "inputSchema":{"type":"object","properties":{"cwd":{"type":"string"}}}}]}
            elif method == "tools/call" and frame["params"]["name"] == "get_accelerator_status":
                data = {"content":[{"type":"text","text":json.dumps(info)}],"structuredContent":info}
            elif method == "ping":
                data = {}
            else:
                data = None
                response["error"] = {"code":-32601, "message":MESSAGE}
            if data is not None:
                response["result"] = data
            print(json.dumps(response),flush=True)
        except (ValueError, KeyError, TypeError):
            continue


if __name__ == "__main__":
    if os.getenv("OLLAMA_BRIDGE_WORKER"):
        sys.exit("Nested delegation disabled")
    try:
        state = locate(ROOT)
        check(state)
    except FileNotFoundError:
        unavailable("Bridge missing or incomplete")
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        unavailable("Incompatible, damaged or conflicting bridge installation")
    else:
        script = state / "ollama_bridge.py"
        sys.argv = [str(script), "--plugin"]
        runpy.run_path(str(script), run_name="__main__")
