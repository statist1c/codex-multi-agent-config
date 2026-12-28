"""Double-click from a trusted checkout for a host-independent Windows session."""
import sys

if not sys.flags.isolated:
    import os
    os.execv(sys.executable, [sys.executable, "-I", "-B", "-S", os.path.abspath(__file__)])

import ctypes
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "plugins/codex-local-accelerator/runtime"))

import panel

try:
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
    panel.command(home / "ollama-bridge", "panel")
except Exception as error:
    ctypes.windll.user32.MessageBoxW(None, str(error), "Codex Local Accelerator", 16)
