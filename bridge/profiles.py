"""Fixed argv profiles only. Run project code exclusively via Codex sandbox."""

import os
from pathlib import Path
import re
import sys

from projects import plain
from runtime import WINDOWS, executable

PROFILES = ("unittest", "pytest", "gradle", "android-test", "android-build", "npm",
            "vitest", "jest", "cmake", "ctest", "cargo", "pester")
WRITERS = {"gradle", "android-test", "android-build", "cmake", "cargo"}


def configure(values, options):
    paths = [values["workspace"], *(e["path"] for e in values.get("additional", []))]
    existing = values.get("profiles", {})
    allowed = {p: existing[p] for p in paths if p in existing}
    if options.profiles is not None:
        if options.remove_workspace:
            raise ValueError("Configure profiles separately from removal")
        selected = options.profiles
        target = next(p for p in paths if Path(p) == Path(options.add_workspace or paths[0]))
        if selected == ["none"]:
            allowed.pop(target, None)
        elif any(item not in PROFILES for item in selected):
            raise ValueError("Unknown profile. Use none to clear this project's profiles.")
        else:
            allowed[target] = sorted(set(selected))
    values["profiles"] = allowed


def program(name):
    result = executable(name)
    if not result:
        raise ValueError(f"{name} unavailable on trusted PATH")
    return result


def command(profile, cwd, env):
    if profile == "pytest":
        return [sys.executable, "-I", "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q"]
    if profile in ("gradle", "android-test", "android-build"):
        task = {"gradle": "test", "android-test": "testDebugUnitTest",
                "android-build": "assembleDebug"}[profile]
        wrapper = plain(cwd / ("gradlew.bat" if WINDOWS else "gradlew"))
        cmd = ([str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe"), "/d", "/c", "gradlew.bat"]
               if WINDOWS else [str(wrapper)])
        return [*cmd, "--offline", "--no-daemon", "--console=plain", task]
    if profile == "npm":
        env.update(npm_config_offline="true", npm_config_audit="false", npm_config_fund="false")
        if WINDOWS:
            node = program("node")
            return [node, str(plain(Path(node).parent / "node_modules/npm/bin/npm-cli.js")), "test"]
        return [program("npm"), "test"]
    if profile in ("vitest", "jest"):
        script, flag = ("vitest/vitest.mjs", "run") if profile == "vitest" else ("jest/bin/jest.js", "--ci")
        return [program("node"), str(plain(cwd / "node_modules" / script)), flag]
    if profile == "cmake":
        return [program("cmake"), "--build", "build"]
    if profile == "ctest":
        return [program("ctest"), "--test-dir", "build", "--output-on-failure"]
    if profile == "cargo":
        return [program("cargo"), "test", "--offline", "--locked"]
    if profile == "pester":
        return [program("pwsh"), "-NoProfile", "-NonInteractive", "-Command",
                "$ErrorActionPreference='Stop'; $r=Invoke-Pester -Path . -PassThru; "
                "if (!$r.TotalCount -or $r.Result -ne 'Passed') {exit 1}"]
    raise ValueError("Unsupported profile")


def totals(text):
    counts = {}
    match = re.search(r"Ran (\d+) tests? in ", text)
    if match:
        fields = dict(re.findall(r"(failures|errors|skipped)=(\d+)", text))
        failed = int(fields.get("failures", 0)) + int(fields.get("errors", 0))
        skipped = int(fields.get("skipped", 0))
        return dict(passed=max(0, int(match[1])-failed-skipped), failed=failed, skipped=skipped)
    for count, label in re.findall(r"(\d+)\s+(passed|failed|skipped)\b", text, re.I):
        counts[label.lower()] = int(count)
    return counts or None
