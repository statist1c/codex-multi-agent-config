# Codex Local Accelerator 2.4 operating guide

For the unreleased 2.5 candidate, use the [new setup and changes guide](candidate-guide.md). The installer links and rollback commands on this page refer to 2.4.

## Windows installation

[Get the 2.4 preview](https://github.com/statist1c/codex-multi-agent-config/releases/tag/v2.4.0). Run the x64 Setup EXE as the account that runs Codex. The EXE contains the application. It needs no checkout, WSL, administrator account, Git or cloud API key. Check your copy locally.

```powershell
Get-FileHash .\CodexLocalAccelerator-Setup-2.4.0-x64.exe -Algorithm SHA256
Get-AuthenticodeSignature .\CodexLocalAccelerator-Setup-2.4.0-x64.exe
python --version
codex plugin --help
ollama --version
```

Compare the hash to the matching filename in SHA256SUMS.txt. The binaries are unsigned. Stop on any mismatch. Windows may show an unknown publisher warning. Never disable SmartScreen or antivirus. No dependency download runs inside Setup. Install missing [Python](https://www.python.org/downloads/windows/) with python.exe on PATH, [Codex](https://developers.openai.com/codex/) with local plugin support and [Ollama](https://ollama.com/download/windows) from their publishers. Reopen Codex and Setup after PATH changes. The Microsoft Store alias alone is insufficient. Model downloads require an explicit action. Use an existing library when possible.

![Actual Setup welcome form rendered offscreen from the compiled executable](wizard23.png)

Review prerequisites, choose the installation directory and select only the options you need. The default location is a per-home directory under `%LOCALAPPDATA%\CodexLocalAccelerator`. The plugin, bridge and maintenance tools install together. The Start menu option adds panel, server, diagnostics, repair and uninstall commands. Desktop controls and login startup are separate options. No workspaces are scanned. The final wizard page follows a CLI registration and MCP handshake check. Finish active work, then fully quit and reopen Codex.

For a **fresh custom installation**, this unattended example requests no shortcuts, logon entry or downloads. Use an empty, local installation directory separate from the Codex home. Use the same CODEX_HOME as Codex. Paths may contain spaces and Unicode. Choose a free loopback port if the Ollama tray already owns the default port.

```powershell
$setup = Resolve-Path .\CodexLocalAccelerator-Setup-2.4.0-x64.exe
$p = Start-Process $setup -Wait -PassThru -ArgumentList '/silent /context=32768 /endpoint=http://127.0.0.1:11435 /models="D:\Models\Ollama" /dir="D:\Local AI\Accelerator"'
$p.ExitCode
```

Use an existing models directory, or omit `/models` to use the normal Ollama library. Omit `/endpoint` for port 11434. Other switches include `/home=`, `/migrate`, `/menu`, `/desktop`, `/login`, `/tray`, `/traylogin`, `/auto` and `/open`. Review the local result in `%TEMP%\CodexLocalAccelerator-setup.log`. Zero means successful completion for the downloaded EXE. Installed maintenance launchers hand off to a temporary copy. Wait for the wizard or completion log before judging the result.

## Migration and architecture

- Back up the existing Codex home securely. Do not copy personal configuration, databases or logs into a public issue. Stop active workers. Leave external Ollama processes alone.
- For a managed direct bridge, use **Import existing bridge settings** or `/migrate`. Only the owned direct MCP entry is removed. An existing managed routing block is refreshed once, with project policy taking precedence. The installer preserves unrelated instructions and checks parsed settings around CLI changes. Existing grants, test profiles, selected model, reasoning level and history remain in the same home. Supply `/models` when the old server used a custom environment outside the bridge.
- If the earlier community plugin is enabled, disable that plugin before installing the unified registration. Keep its original marketplace if used elsewhere. Do not activate both. A plugin-only 2.2 install may need its original home and matching 2.2 release to recover. Unmanaged or modified registrations require manual reconciliation.
- Source in `bridge/` is canonical. The installed runtime is `CODEX_HOME/ollama-bridge`, with settings, SQLite counters, optional evidence, bounded logs, locks and the ownership manifest in distinct files. Timestamped transaction backups live under `CODEX_HOME/ollama-bridge-backups`. The per-user installation directory holds the local marketplace and maintenance executables. Model weights stay with Ollama.
- The [Codex plugin](https://developers.openai.com/codex/plugins/) provides skills, the MCP declaration and an adapter. Setup uses `codex plugin marketplace add` and `codex plugin add`. The adapter requires one enabled registration and checks its cache location, bridge hashes, exact version, protocol 1 and settings/statistics compatibility 2. On mismatch it exposes setup status only. The plugin ZIP is for distribution of that adapter. It cannot install the runtime alone. No private Codex database is modified directly.
- Verify with `codex plugin list --marketplace accelerator-installed --json` and ask Codex to check **get_accelerator_status** for the current absolute folder. The installed name is `codex-local-accelerator@accelerator-installed`. A stale session can retain old tools. Finish work and restart. This is a community marketplace.

## Everyday use

Open a project in Codex and ask **Use open_local_panel for this project**. Alternatively use **Open Accelerator** in a host supporting the inline MCP App. The private browser panel binds to loopback for up to 30 minutes. Do not share its launch URL. The Windows Start menu shortcut can open the same interface independently. With the plugin disabled, use the installed panel for recovery. A terminal fallback is available.

```powershell
$homePath = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$state = Join-Path $homePath 'ollama-bridge'
python -I -B -S "$state\panel.py" panel "$state"
```

Replace the first `panel` argument after the script path with `status`, `diagnostics`, `start`, `restart`, `free` or `stop`. The installed Python bridge remains usable without the interactive card. The standalone scripts are a separate registration option. Never run both installations over one another.

| Tab | What to do |
| --- | --- |
| Overview | Start or reuse a local endpoint. Run Diagnostics before loading a model. Free GPU Memory unloads the selected model and checks residency again. It can affect other apps sharing that model. Stop and Restart require proof of server ownership. |
| Projects | Add the current directory or enter the absolute trusted root. Use Accelerate project to suspend routing. Allow local writes and each executable test profile independently. Save Project. Removing a grant leaves project files alone. |
| Settings | Choose the global mode, model, context budget, reasoning, workers, idle retention and startup. Start at 16K with one worker. On the tested laptop use 32K server capacity, then 8K or 16K task budgets when sufficient. |
| Activity | Observe real stages, elapsed time, task IDs and cancellation. Filter recent events by project or stage. Keep the host running while monitoring. |
| Models | Inspect local tags for digest, quantization, tool support and context. Only installed local tool-capable models can run. Choose one explicitly. |
| Benchmarks | Run quick Python, five-case Complete or context retrieval on an idle server. Watch Activity, cancel there and refresh results. |
| Statistics | Select project and date range. Session means one bridge process. Older events without identifiers stay under All projects. Export summary writes numeric counters locally. Reset routing history sets a cutoff and retains measurements. |
| Hardware | Read device counters on demand. Driver presence, device-wide utilization, allocated memory and inference residency have different meanings. Missing readings show as unavailable. |
| Maintenance | Review the latest compatible release, notes, verification, progress and previous installer. Refresh after background checks. Reopen Codex after applying changes. |

The dedicated server uses local-only Ollama, one loaded model and one parallel request. Start on demand and startup at login are opt-in. Manual Stop pauses automatic starts until Start Server. Free leaves Ollama available. Start the server from the independent shortcut or terminal if the host ends child processes on exit. Changing the context of a running external server may require restarting it through its own controls. An offline endpoint or failed probe never authorizes switching to a cloud model.

## Discovery and permissions

Projects uses the host's experimental project list when available. It also checks configured paths, directories observed during status calls and the current folder. It never uses conversation previews. The host may omit recent or untrusted projects. Use Refresh Projects or add a path manually. Project names alone never establish trust. Turn off discovery under Settings. Disabled or missing roots cannot accept work. Forget replaced roots before reviewing the new directory.

Review access inspects a bounded set of manifests, tests and CI files. Python, Node, Android/Gradle, CMake/CTest, Rust, PowerShell and .NET projects can suggest different profiles. Detection can miss deep monorepos. Review the file evidence and tooltip before approval. **Auto** intersects approved profiles with current recommendations. **Manual** keeps the explicit selection. **Disabled** blocks execution. A changed tracked manifest suspends fingerprinted approvals until you redetect and save. This samples configuration, never the full dependency chain. Project code and tests may change independently. Grant only trusted profiles. Writer profiles require permission and use a temporary copy. Existing legacy grants retain their prior scope until reviewed.

Use **Settings → Managed routing instructions** to add or remove a managed global block on the plugin path. A new conversation picks up these instructions. Human confirmation is separate from the [host's MCP tool approvals](https://learn.chatgpt.com/docs/extend/mcp?surface=cli). If status succeeds but no event appears, check host permissions and project activation before diagnosing Ollama. Do not blanket-approve the server. Use an interactive trusted session when the host needs approval.

## Delegation and evidence

Smart Hybrid uses deterministic inspection for exact work and local inference for bounded routine tasks. Max savings prefers more suitable local work. Original hybrid defaults to the primary model. Keep security decisions, architecture, complex debugging, critical changes and final verification with the selected primary agent. Routing remains advisory.

Try **Use inspect_workspace to count errors in the approved log. Then use one local worker to explain the top two patterns. Check its evidence.** Prefer short summaries to resending whole files. For edits specify exact relative expected_files and an approved check. Local proposals are isolated. Review applied and withheld changes and any partial publication. Multi-file publication remains sequential. A passed check has only its stated scope. Never retry a write blindly.

Use `recommend_route` for ambiguous work. Six matching attempts are required before applying a historical penalty. It considers at most 24 attempts within 30 days for the same project, category, model digest, context and reasoning. Failures, failed checks, failed commands and rejected or corrected work count one. A retry, escalation or duration over 90 seconds counts a quarter when no stronger signal applies. A score of 40% favors the primary model. These are conservative rules, not a learned guarantee. Manual preferences cannot grant access. Verify server and memory availability at dispatch.

Record an actual review with `record_local_outcome` using the returned delegation ID and cwd. Choose accepted, corrected or rejected. A separate escalated outcome marks a real handoff once. Use the legacy escalation tool only when no ID is available. Missing reviews remain unknown. Completion alone supplies no acceptance signal. Local input, output and cached input come from reported CLI usage. Cached input can be a subset of input. Missing counters remain unknown. No quota conversion is available.

### Local-First and Auto

The primary model still decides when to call MCP. Check status once per project, repeat on changes and consult route advice only when ambiguous. Submit a small self-contained task with `source_files=[]` or name up to six distinct relative text files totaling at most 32 KiB. Only use non-sensitive files. The bridge checks regular files, path boundaries, links, extensions and remaining context. Oversized evidence fails explicitly. Bounded generation uses local Ollama without a shell or tools and supports exact verification. Omit the field for sandbox exploration, sessions or edits. Both paths use the configured local model, admission checks and worker locks. No automatic alternative model or cloud fallback is selected.

Automatic sandbox budgets start at 8K for small requests and 16K for code or longer tasks, capped by the project. Short bounded inputs start with low effort on GPT-OSS. Model capacity may be larger than the task budget. Use manual reasoning and context overrides only where supported. Explicit budgets win. Status checks cannot guarantee future availability. Report incomplete results and verify locally before accepting. A failed bounded check never authorizes an edit.

### Controls and recovery

- **Overview** has start on demand and profile presets. Balanced, Quality, Savings and Battery change the listed global values only. Custom leaves them alone. Gaming pauses inference and unloads the selected managed model once idle. Restore previous profile to leave Gaming. Project overrides still apply.
- **Hardware** controls Ollama weight placement. GPU-only refuses an unconfirmed or partial allocation before generation. CPU-only needs a dedicated managed restart. If both are off, exact tools can still run. Hardware advice can discourage CPU spill. It cannot change Windows display routing. Intel embeddings remain [isolated research](validation-24.md).
- **Benchmarks** use installed models and synthetic data. Keep the panel open. Measured candidates require all five checks correct at full GPU placement, sufficient context, a current model digest, matching runtime and hardware identity, and results no older than 30 days. Review selected changes, export measurements as text or leave settings unchanged. Single-pass measurements cannot establish the fastest device.
- **Settings** includes appearance, timeout, cache, worker count and Advanced paths. Stop the dedicated server before changing its location or library. Never select an untrusted executable. Review portable settings import, restore defaults or undo the last preference change. Paths, grants and security choices are excluded from portable export. Statistics are retained until archived and pruned. Activity retains up to 120 recent events. Benchmarks retain 15 runs.
- **Windows integration** can start the optional tray now or at login. It uses the same management operations and does not require elevation. Exit closes the notification icon independently of Ollama. Login startup for Ollama is separate. Close the tray before downgrading. Remove its startup shortcut first if moving back to a version without tray controls.
- **Interrupted edits** leave a publication record in the state folder. Compare expected and recorded applied paths with your actual working tree. A crash between a file replacement and journal write may leave the last file unrecorded. Preserve your changes. No destructive source rollback is automatic.
- **Downgrades** to 2.3 use a conservative disabled state when older code cannot represent newer permissions or modes. Re-upgrade before changing preferences to recover the stored 2.4 choices. Changes saved with old software take precedence.

## Updates, recovery and uninstall

Maintenance checks the [repository releases](https://github.com/statist1c/codex-multi-agent-config/releases) on panel use, normally once per day. Change the interval, turn off notifications or checks, include previews or enable downloads explicitly. No continuously running updater is required. Download Update stages a bounded package. Update Now rechecks the release and SHA-256, inspects Authenticode and requires confirmation. Release text is displayed as text only. Checksums cannot establish an independent publisher identity. Automatic installation stays unavailable without a pinned, authorized publisher. Retry interrupted or rate-limited downloads later.

1. For a damaged runtime or missing plugin, use **Repair Installation**, Installed apps → Modify or the matching downloaded Setup with `/repair`. Repair replaces owned application files and preserves settings and history. If the CLI or Python is missing, restore the prerequisite first.
2. For an incompatible upgrade, use **Rollback**. With the UI unavailable, verify the recorded hash before running the retained `Previous.exe /restore` in the same home. For a migrated direct installation, stop the managed server and use the matching downloaded Setup with `/rollback`. Add `/home="..."` for a custom home. Recovery checks the former runtime, migration hashes and subsequent settings changes. It may refuse if Codex or the user later edited configuration. Reconcile those edits against the timestamped backup instead of replacing the entire home. It never rewinds project files.
3. If interrupted, inspect the last setup result, Installed apps, the owned file list in installed.json, marketplace source and the latest complete backup. Retry Repair using the same version and location. Restore missing ownership records only from your corresponding verified backup. Do not delete unknown plugin entries, startup links or user files. Changed links and stale registrations may need manual review. Power loss during registration is outside the file transaction.
4. For removal, stop the owned server and use Installed apps → Uninstall, the Start menu or the separate versioned Uninstall EXE. Standard removal keeps configuration and history. Check the deletion option and confirm to remove active settings, evidence, statistics and product logs. Protected backups, unknown files, some inactive caches or locks and Ollama weights may remain. Authentication, projects, other plugins and Python stay in place. Unattended data deletion requires both `/uninstall` and `/delete-accelerator-data` on Setup. Use only after making a secure backup.

## Linux and building

Extract the Linux archive in a trusted directory. Use a current Codex CLI, Python 3.11+ available as `python` and Ollama. Run `sh install-unified.sh` or `python unified.py install --migrate`. Use `python unified.py repair`, `python unified.py rollback` for a compatible direct migration, or `python unified.py uninstall`. Run the matching downloaded Linux package manually for updates. Windows registry, shortcuts, installer and driver counters are platform-specific.

Developers run `python sync.py --write` after changing the bridge. Review the manifest and commit all inputs before running `python build.py dist` on x64 Windows. Build uses tracked sources, checks package contents for sensitive patterns and emits five distributions and checksums. The portable ZIP contains the scripts for advanced administration and recovery. Setup and the separate uninstall download share the same executable and select the operation by filename or switch. Retain the original filename.

The [WinForms](https://learn.microsoft.com/en-us/dotnet/desktop/winforms/overview/) wizard uses the Windows .NET Framework compiler and the same Python maintenance path as Linux. [WiX](https://docs.firegiant.com/wix/using-wix/), [Inno Setup](https://jrsoftware.org/files/is/license.txt) and [NSIS](https://nsis.sourceforge.io/License) were considered. This approach avoids a second installer toolchain and keeps CLI registration, backup and rollback in one place. It requires a working Python installation throughout maintenance. Bundling a second interpreter would also require maintaining patches and matching the plugin's python command. No signing key is stored here. See [Microsoft signing guidance](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool).
