"""Build the portable plugin's exact compatibility manifest. Check it in CI."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
PLUGIN = ROOT / "plugins/codex-local-accelerator"


def sync(check=True):
    bridge = ROOT / "bridge"
    versions = json.loads((bridge / "version.json").read_bytes())
    assert all(versions[k] == versions["product"] for k in ("plugin", "bridge", "installer"))
    catalog = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
               for p in sorted(bridge.iterdir()) if p.is_file()}
    manifest = json.loads((PLUGIN / "plugin.json").read_bytes())
    manifest["version"] = versions["product"]
    for name, data in [("bridge-files.json",catalog), ("plugin.json",manifest)]:
        path = PLUGIN / name
        if check:
            if json.loads(path.read_bytes()) != data:
                raise ValueError("Run python sync.py --write after bridge changes")
        else:
            path.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sync("--write" not in sys.argv)
