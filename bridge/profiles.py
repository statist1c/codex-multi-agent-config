"""Fixed argv profiles only. Run project code exclusively via Codex sandbox."""

import os
from pathlib import Path
import re
import sys

from projects import plain
from runtime import WINDOWS, executable

PROFILES = ("unittest", "pytest", "gradle", "android-test", "android-build", "npm",
            "vitest", "jest", "cmake", "ctest", "cargo", "pester", "dotnet")
WRITERS = {"gradle", "android-test", "android-build", "cmake", "cargo", "dotnet"}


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
    if profile == "dotnet":
        return [program("dotnet"),"test","--no-restore"]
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


# Presentation and detection never supply command lines to the executor.
LABELS = {
    "unittest": "Python standard library · unittest discovery from the project root",
    "pytest": "Python with pytest · python -m pytest -p no:cacheprovider -q",
    "gradle": "Gradle wrapper and JDK · offline test",
    "android-test": "Android SDK, JDK and Gradle wrapper · offline testDebugUnitTest",
    "android-build": "Android SDK, JDK and Gradle wrapper · offline assembleDebug",
    "npm": "Node and npm · offline npm test",
    "vitest": "Node with local Vitest · vitest run",
    "jest": "Node with local Jest · jest --ci",
    "cmake": "CMake · cmake --build build in an isolated workspace",
    "ctest": "CTest · ctest --test-dir build --output-on-failure",
    "cargo": "Rust toolchain · cargo test --offline --locked",
    "pester": "PowerShell with Pester · Invoke-Pester -Path .",
    "dotnet": ".NET SDK · dotnet test --no-restore"
}


def detect(root):
    """Bounded, shallow metadata sampling. Never import project modules or follow links."""
    import hashlib
    import itertools
    import json
    from projects import workspace
    from storage import read
    root = workspace(root)
    names, tech, reasons, fingerprints = set(), set(), {}, {}
    samples, configs = [], {}
    folders = [".","tests","test","src","app","app/src/main","src/main",".github/workflows","src/test","src/main/kotlin",
               "src/test/kotlin","app/src/main/kotlin","app/src/test","gradle","__tests__","spec"]
    # Include bounded first-level test projects in mixed .NET solutions.
    with os.scandir(root) as entries:
        for entry in itertools.islice(entries,128):
            if (entry.name.lower().endswith((".tests",".test")) and
                    entry.is_dir(follow_symlinks=False) and len(folders)<24):
                folders.append(entry.name)
    budget = 768 * 1024
    for folder in folders:
        try:
            directory = plain(root/folder)
            with os.scandir(directory) as stream:
                files = list(itertools.islice(stream,256))
        except (ValueError,OSError):
            continue
        for entry in sorted(files,key=lambda x:x.name):
            name = entry.name.lower()
            if not entry.is_file(follow_symlinks=False):
                continue
            try:
                path = plain(Path(entry.path))
                if path.stat().st_nlink != 1:
                    continue
                names.add(name)
                manifest = (name in {"pyproject.toml","package.json","pytest.ini","requirements.txt",
                    "setup.cfg","build.gradle","build.gradle.kts","settings.gradle","settings.gradle.kts",
                    "cmakelists.txt","cmakepresets.json","cargo.toml","gradlew","gradlew.bat","setup.py","libs.versions.toml","tox.ini","conftest.py"}
                    or name.endswith((".csproj",".sln","tests.ps1")) or name.startswith(("vitest.config.","jest.config.")))
                test = name.endswith(".py") and (folder in ("tests","test") or name.startswith("test") or name.endswith("_test.py"))
                ci = folder==".github/workflows" and name.endswith((".yml",".yaml"))
                if not (manifest or test or ci):
                    continue
                size = path.stat().st_size
                if size>min(98304,budget):
                    if manifest:
                        fingerprints[str(path.relative_to(root))] = str(path.stat().st_mtime_ns)
                    continue
                raw = read(path)
                if raw is None:
                    continue
                budget -= len(raw)
                text = raw.decode("utf-8","replace")
                if manifest:
                    fingerprints[str(path.relative_to(root))] = hashlib.sha256(raw).hexdigest()
                    configs[name]=text
                if test or ci:
                    samples.append(text)
            except (OSError,ValueError):
                continue
    def has(*suffix):
        return any(n.endswith(suffix) for n in names)
    def rec(key,why):
        reasons[key]=why
    sample = "\n".join(samples)
    if has(".py","pyproject.toml","requirements.txt","pytest.ini"):
        tech.add("Python")
        if re.search(r"(?m)^\s*(?:from unittest|import .*unittest)|-m unittest\b",sample):
            rec("unittest","unittest imports or CI step")
        if ({"pytest.ini","conftest.py"} & names or "pytest" in configs.get("tox.ini","") or re.search(r"(?m)^\s*(?:from pytest|import .*pytest)|-m pytest\b",sample) or re.search(r"\bpytest\b",configs.get("pyproject.toml","")+
                configs.get("requirements.txt","")+configs.get("setup.cfg","")) or
                re.search(r"^def test_",sample,re.M)):
            rec("pytest","pytest configuration, tests or CI")
    for language, ext in {"JavaScript":(".js",".jsx",".mjs",".cjs"),"TypeScript":(".ts",".tsx",".cts",".mts","tsconfig.json"),
                          "Kotlin":(".kt",".kts"),"Java":(".java",),"C":(".c",),"C++":(".cpp",".hpp",".cc"),
                          "PowerShell":(".ps1",".psm1"),".NET":(".sln",".csproj",".cs")}.items():
        if has(*ext):
            tech.add(language)
    if "package.json" in names:
        tech.add("Node.js")
        try:
            package=json.loads(configs.get("package.json","{}"))
            script=package["scripts"]["test"]
            if not isinstance(script,str):
                script=""
        except (KeyError,TypeError,ValueError,RecursionError):
            script=""
        for runner in ("vitest","jest"):
            if has(runner+".config.js",runner+".config.ts",runner+".config.mjs") or re.search(r"\b"+runner+r"\b",script):
                rec(runner,"Runner config or package test script")
        if script.strip() and "no test specified" not in script and not ({"jest","vitest"} & reasons.keys()):
            rec("npm","package.json test script")
    android = "androidmanifest.xml" in names or any("com.android." in t for n,t in configs.items() if "gradle" in n or n=="libs.versions.toml")
    if android:
        tech.add("Android")
    if has(".gradle",".gradle.kts"):
        tech.add("Gradle")
        if ("gradlew.bat" if WINDOWS else "gradlew") in names:
            if android:
                rec("android-test","Android Gradle wrapper")
                rec("android-build","Android Gradle wrapper")
            else:
                rec("gradle","Gradle wrapper")
    if "cmakelists.txt" in names or "cmakepresets.json" in names:
        tech.add("CMake")
        rec("cmake","CMake project")
        if re.search(r"enable_testing|add_test|include\s*\(\s*CTest",configs.get("cmakelists.txt",""),re.I):
            rec("ctest","CTest configuration")
    if "cargo.toml" in names:
        tech.add("Rust")
        rec("cargo","Cargo manifest")
    if has(".tests.ps1"):
        rec("pester","PowerShell tests")
    if has(".csproj",".sln") and (has("tests.csproj","test.csproj") or any(
            "Microsoft.NET.Test.Sdk" in v for v in configs.values()) or "dotnet test" in sample):
        rec("dotnet","Test project or CI step")
    if not tech and has(".md",".rst"):
        tech.add("Documentation")
    signature=hashlib.sha256(json.dumps(fingerprints,sort_keys=True).encode()).hexdigest()
    return dict(technologies=sorted(tech), recommended=sorted(reasons), reasons=reasons,
                fingerprint=signature, sampled=len(names))


def selection(values, root, report=None):
    key = str(root)
    approved = values.get("profiles",{}).get(key,[])
    policy = values.get("profile_policy",{}).get(key,{"mode":"manual"})
    mode = policy["mode"]
    if report is None and policy.get("fingerprint"):
        report = detect(root)
    stale = bool(policy.get("fingerprint") and report and policy["fingerprint"] != report["fingerprint"])
    effective = set(approved)
    if mode=="auto":
        effective.intersection_update((report or {}).get("recommended",[]))
    if mode=="disabled" or stale:
        effective.clear()
    effective.difference_update(policy.get("denied",[]))
    from control import entries, controls
    grant = next((e for e in entries(values) if Path(e["path"])==root),{})
    if not grant.get("write"):
        effective.difference_update(WRITERS)
    if not values.get("enabled",True) or not controls(values, root).get("enabled",True):
        effective.clear()
    return dict(profile_mode=mode, approved=approved, effective=sorted(effective), stale=stale,
                denied=policy.get("denied",[]))


def legacy(overrides,selection,report):
    notes=[]
    if overrides.get("mode"):
        notes.append("Explicit mode override. Review whether to inherit the global mode.")
    if selection["stale"]:
        notes.append("Changed executable configuration. Review approvals.")
    if report:
        unused=set(selection["approved"])-set(report["recommended"])
        if unused:
            notes.append("No matching evidence for "+", ".join(sorted(unused))+". Review before removing.")
        if selection["profile_mode"]=="manual":
            notes.append("Consider Auto to restrict approved profiles to detected tools.")
    return notes
