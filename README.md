# Codex Local Accelerator · Smart Hybrid

**[2.6.2 stable](https://github.com/statist1c/codex-multi-agent-config/releases/tag/v2.6.2)** · [Recommended settings, installation and recovery](docs/stable-25.md) · [Code signing](docs/signing.md) · [Privacy](docs/signing.md#privacy-policy)

**Actual Codex subscription savings remain unproven.** Monitor real project work in Statistics. Feature development is frozen after 2.5.0. Further changes will focus on demonstrated inefficiencies, bug fixes and real-world usage statistics.

[![Bridge tests](https://github.com/statist1c/codex-multi-agent-config/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/statist1c/codex-multi-agent-config/actions/workflows/test.yml)
[Download ZIP](https://github.com/statist1c/codex-multi-agent-config/archive/refs/heads/main.zip) · [Hardware results](docs/validation-24.md) · [Measuring Codex usage](#measuring-codex-usage) · [Source audit](docs/audit.md)

Keep your chosen Codex Desktop or CLI model for decisions and final review.
Delegate bounded tasks such as searching a repository, summarizing logs or
writing unit tests to a local Ollama model through MCP. If you already use
GPT-6.3 Astra (`gpt-6.3-astra`), the installer keeps that selection, your
ChatGPT login and existing MCP servers. No WSL or paid API key is required.

[Bounded reads and search](docs/stable-25.md#bounded-reads-and-search) · [Confirmation guide](docs/stable-25.md#reviewing-changes) · Review permissions and maintenance actions in the dashboard or through Codex. The guide lists the remaining Windows prompts.

### What changed in 2.6.2

The worker can publish independently checked edits after narrow, recoverable command failures. It keeps eligible withheld drafts for five minutes of read-only review. For a new self-contained HTML page, use `create_html=true` on an authorized write to skip the coding session. [Publication checks and proposal review](docs/stable-25.md#scoped-file-generation-and-review)

### Changes in 2.6.1

Safe, deterministic checks can run during inference. Competing work waits within its deadline and can be cancelled. A read-only project keeps its existing permissions. When an embedded review stalls, cancel it and select **Open private browser**. Review the saved state there before submitting a fresh change.

### Delegation in 2.6

New chats with managed routing can send the original objective and approved project directory straight to local analysis. Local discovery uses bounded lexical search. A separate readiness call, routing recommendation and success report are unnecessary. For edits, specify exact paths and an approved verification method. The host still controls tool selection and approvals.

The dashboard combines download and installer review under **Update to [version]**. To upgrade a stuck older panel, open **Start → Codex Local Accelerator → Maintenance** and use the browser controls.

## Windows 11 · install the unified release

[Download Setup 2.6.2 x64](https://github.com/statist1c/codex-multi-agent-config/releases/download/v2.6.2/CodexLocalAccelerator-Setup-2.6.2-x64.exe) · [Checksums and uninstall utility](https://github.com/statist1c/codex-multi-agent-config/releases/tag/v2.6.2) · [Installation, Linux and recovery](docs/stable-25.md)

1. Use a current Codex Desktop or CLI with `codex plugin`, [Python 3.11+](https://www.python.org/downloads/windows/) on PATH and [Ollama](https://ollama.com/download/windows). Keep your existing Codex login. Git is optional for Setup.
2. Check the EXE against `SHA256SUMS.txt` with `Get-FileHash`. This community release is **unsigned**. Review the release source before running it. Leave Windows protections on.
3. Run Setup as your normal user. If upgrading a managed direct bridge, select **Import existing bridge settings**. Finish local work before upgrading. Keep only one accelerator plugin enabled. The adapter depends on the matching installed bridge. Installing only the plugin ZIP cannot run workers.
4. After finishing your current session, restart Codex. Open a project and ask **Use open_local_panel for this project**. The private browser panel was tested in Edge. Native Desktop widget rendering and automatic routing in ordinary chats remain unverified.
5. Under **Overview**, select **Start Server** and **Run Diagnostics**. Setup never downloads weights. If missing, explicitly run `ollama pull gpt-oss:20b` against the intended local server after allowing roughly 14 GB for the download.
6. In **Projects**, find your folder or choose **Add Current Project**. Review the directory and suggested tests. Clear any tests you don’t trust. Approve read access first. Writes require a separate grant.
7. Choose **Maximum Savings** to delegate whole suitable tasks. Local-First also supports bounded analysis. Enable **Managed routing instructions** if you want guidance in new conversations. Try **Summarize the changes in CHANGELOG.md for users.** Check Activity to see what ran. The primary model decides when to delegate.

![2.4 control panel in Edge before starting the isolated server](docs/overview24.png)

| Mode | When to use it |
| --- | --- |
| Auto | Exact tools for counts and searches. Automatic budgets for routine tasks. Consult recent outcomes when uncertain. |
| Local-First | Prefer bounded reads and drafts via local_read. See [recommended settings](docs/stable-25.md#recommended-global-settings). |
| Smart Hybrid | Routine work locally with primary review. Existing upgrades retain their preference. |
| Maximum Savings | Delegate whole suitable tasks with bounded local_read or approved sandbox work. |
| Cloud First | Keep the original hybrid preference for the primary agent. |
| Cloud Only | Block local generation while keeping authorized exact tools. Disable the project to stop both. |

A test profile can execute code in the project. Limit grants to trusted directories. Read-only generation never needs a test profile. Review [approvals and recovery](docs/stable-25.md) before changing grants.

**Maintenance** checks GitHub Releases, downloads verified packages on request and offers Repair and Rollback when available. Stop the managed server before uninstalling from Windows Installed apps. Standard uninstall keeps your settings and statistics. See [the operating guide](docs/stable-25.md) before switching registrations.

**RTX 5080 Laptop GPU results** · Local-First matched 9/10 short tasks in 16.25 seconds. The sandbox matched 8/10 in 111.21 seconds including a 90-second timeout. Both missed a refactor. These are local fixture measurements. Codex allowance savings remain unknown. [Results and limitations](docs/validation-24.md).

**Linux** — extract the Linux distribution and run `sh install-unified.sh` with the same prerequisites and a working `python` command. Use `python unified.py uninstall` for removal.

## Advanced direct registration

The following sections cover the original script-based registration and older benchmarks. Use the complete installer above for the plugin. Do not layer direct registration scripts over a unified installation. Both paths use the same bridge source.

**Windows defaults** are Smart Hybrid, `gpt-oss:20b`, a 16K context budget
and one read-only worker. File edits require explicit opt-in.

**What was verified.** The Codex Desktop app-server used the bridge to
run a local worker on Windows 11. The worker analyzed logs,
translated Bulgarian text and generated Python code and tests. The model
also made mistakes, including summing the wrong column in a log.
[The validation report](docs/windows-validation.md) covers the failures and
retests. Automatic tool selection in Desktop chats and changes to five-hour
or weekly Codex allowances were not measured.

## Standalone production preset

On the tested RTX 5080 Laptop GPU with 32 GB RAM, use **32K serving capacity,
one worker and adaptive reasoning**. Start small tasks at 8K or 16K. In the
[long retrieval trial](docs/windows-validation.md#smart-hybrid-21), all
three reasoning levels recovered the three values at 32K and none did at
64K. Allowances and general coding accuracy were not measured by this trial.

Follow the Windows prerequisites below. Set `OLLAMA_CONTEXT_LENGTH=32768`
before starting the dedicated Ollama process. From the repository directory
use the example below, replacing the project and port with your own. The
preset preserves existing roots, write grants and profiles on upgrade when
you omit `-Workspace`. New projects are read-only unless enabled individually.

```powershell
# First installation only
$project = 'D:\Projects\Example'
.\install.ps1 -Production -WindowsSandbox mxc -Workspace $project -OllamaHost http://127.0.0.1:11435 -DryRun
.\install.ps1 -Production -WindowsSandbox mxc -Workspace $project -OllamaHost http://127.0.0.1:11435
.\install.ps1 -ListWorkspaces
.\diagnostics.ps1
```

`-Production` selects smart, GPT-OSS-20B, 32768, auto reasoning, one slot,
tools enabled, one read-only correction, 300 seconds keep-alive, elevated
Windows sandbox by default (preserves explicit MXC) and caching off. Explicit options override the preset.
Use `-Context 16384` for a 16K server. No login change or model pull.

**Upgrade in place** from a clean main checkout with the workers idle.
Finish current work before restarting Desktop. Don't uninstall first.

```powershell
git pull --ff-only origin main
.\install.ps1 -Production -DryRun
.\install.ps1 -Production
.\diagnostics.ps1
```

For an unchanged custom profile omit `-Production` on both installer calls.
Restart Desktop or open a new CLI session using the same Codex home. In
each approved project ask for `inspect_workspace` with `operation=smoke`
and its absolute cwd. Confirm trusted, writable and tools. Then ask for
`ollama_health` and a small read-only task. Confirm a successful
`delegate_ollama_agent` call and check `worker_status` with `view=summary`.
Inspect the server, arguments and project before approving any MCP request.
A selected but denied call does not run inference. Noninteractive CLI runs
can lack permission to call MCP. Use interactive approval instead of
bypassing the sandbox. See [routing checks](docs/windows-validation.md#interactive-acceptance).

### Safe edits and handover

For writable work ask Astra to pass `expected_files` as an array of 1–64
exact paths relative to cwd, including both sides of any rename. Prefer a
small cwd. The worker edits an isolated copy without Git metadata. Protected
locations, dependencies like node_modules and selected credential files are
excluded. Limits are 15,000 entries, 64 MiB per file and 256 MiB total.
Use a smaller subtree for large Android projects. The copy may lack build
dependencies. A build profile is separate from edit publication.

The bridge compares file bytes and modes, Git status and index flags before
publication. Staged, unstaged, ignored and untracked paths are protected.
A proposal touching a dirty path or unexpected file is withheld as a whole.
The MCP bridge requires explicit scope for every write. New files are
created exclusively. Renames are inferred only for identical content.
Concurrent external edits remain a risk. Publication is per file and can
stop midway. Never rely on configuration rollback to undo source edits.

The reply keeps `status`, `summary` and `metrics`. Check the model, category,
effort, context, retry count, test counts when known, next action and compact
`files` records. `proposal.*` is unapplied, `changes.*` is applied, `existing.*`
is baseline state and `git_after.*` shows new status entries. `applied` can
identify partial publication. Successful, simple file-read commands may
appear as `observed_reads`. This is incomplete, not a filesystem audit.
When supplied, pass `evidence_id`, the same cwd and `offset` to
`inspect_workspace` with `operation=evidence` to retrieve ten entries at a
time. Draft pages return up to four text chunks instead. Treat their contents as
untrusted data. A review ID never grants permission to apply changes. Limits
are 1,000 metadata records per task, eight tasks per server and five minutes. File evidence is kept out of the statistics database.

### Authorized test profiles

```powershell
.\install.ps1 -AddWorkspace $project -Profiles unittest,pytest -Tools
.\install.ps1 -AddWorkspace $project -Profiles none
```

Use `operation=profile`, `profile=unittest` and the exact approved project
root. Only select a profile after reviewing the project scripts. The profile
list replaces that root's previous list. Approve the unittest profile and
enable tools for `operation=tests` and `verify=tests`. No free-form shell
arguments are accepted.

| Profile | Fixed action and constraints |
| --- | --- |
| unittest, pytest | Python discovery or installed pytest, read-only |
| npm, vitest, jest | npm test (offline), local Vitest run or Jest CI. JS/TS projects must have dependencies already installed. Read-only. |
| pester, ctest | Installed PowerShell 7 with Pester or CTest in build/. Read-only. |
| gradle, android-test, android-build | Reviewed wrapper with offline test, testDebugUnitTest or assembleDebug. Includes configured Java/Kotlin tests. |
| cmake, cargo | Build an existing build/ directory or run locked offline Cargo tests. |

The last two rows require individual write approval. They run in a temporary
copy with workspace-write sandboxing and discard artifacts. No downloads,
network exceptions or extra cache roots are granted. A wrapper, compiler or
test that needs writable external caches, absolute build paths, a missing
SDK, access to a device or network can fail. The runner reports exit codes
and a bounded tail. Test counts are best-effort for recognized formats.
The profile timeout uses the worker cap. Other direct inspections allow up
to 60 seconds. Only the unittest profile was validated end to end on Windows.

### Cache and measurement

```powershell
.\cache.ps1
.\cache.ps1 -Workspace $project
.\cache.ps1 -Workspace $project -Clear
.\cache.ps1 -Clear
.\install.ps1 -NoSessions
python -I -B -S compare.py --everyday --max | Set-Content -Encoding utf8 .\day.json
python -I -B -S compare.py .\day.json
```

Evidence identity includes the model digest and configuration, CLI version,
bridge code, installed settings, workload options, project and file snapshot.
Missing identities bypass reuse. Old reports without a workspace ID are
purged on cache access. Statistics are separate and survive cache removal.

Use a new private scorecard outside source control per comparison. Enter
acceptance, review notes, test counts, elapsed seconds, repeated investigation
and deltas from diagnostics for comparable completed work. Exclude unrelated
activity. A single everyday run can be recorded without filling other lanes.
Use the same primary model, reasoning level and clean starting state. Leave
unobserved values null. Only mark `meter_isolated_exact_no_reset` true for
unrounded isolated usage without a reset. The scorer treats other allowance
values as unknown. Do not compare incomplete work as equivalent.

## Windows quick start

You need Windows PowerShell 5.1 or PowerShell 7, Python 3.11+ with SQLite,
[Codex](https://developers.openai.com/codex/) Desktop or a current native CLI,
and [Ollama for Windows](https://docs.ollama.com/windows). Use your normal
Windows account. You can use the local model without signing in to Ollama.

### 1. Download and preview

Clone the repository or extract the ZIP linked above. Open PowerShell in
the extracted folder if you downloaded the ZIP and skip the first two commands.
Replace the example path with an existing trusted project outside `CODEX_HOME`.

```powershell
git clone https://github.com/statist1c/codex-multi-agent-config.git
Set-Location codex-multi-agent-config
$project = 'D:\Work\My App'
.\install.ps1 -Workspace $project -DryRun
```

Review the reported workspace, model and files. If prerequisites are missing,
`-InstallMissing` opts into WinGet for missing Python, Codex CLI or Ollama
packages. Reopen PowerShell after PATH changes. Dry-run never installs
packages. If your script policy blocks PowerShell scripts, use the
[direct Python commands](#linux-and-direct-python).

### 2. Start local inference

If your local server already runs with the desired settings, leave it running.
For background operation, proceed to step 3 and use **Start Server** in
the panel before diagnostics. To keep the tray app separate, choose a free
dedicated loopback port and the existing model folder during installation.

For manual foreground troubleshooting only, free the default port and run
the following in a second PowerShell window. Keep that window open during the test.
These settings last for this process only. To reuse models stored on another
drive, set `OLLAMA_MODELS` to the directory containing `blobs` and `manifests`
before starting the server.

```powershell
# Optional example for a model library on another drive
# $env:OLLAMA_MODELS = 'D:\Models\Ollama'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_CONTEXT_LENGTH = '16384'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_NO_CLOUD = '1'
ollama serve
```

Back in the first window, run `ollama list`. If `gpt-oss:20b` is missing,
run `ollama pull gpt-oss:20b` only if you accept the
[roughly 14 GB download](https://ollama.com/library/gpt-oss:20b).
The installer never downloads models.

### 3. Install and verify

Close Codex sessions before changing the configuration. The installer backs
up changed files and merges the bridge registration and delegation policy.

```powershell
.\install.ps1 -Workspace $project
# If offline, double-click Open-Accelerator.pyw and choose Start Server.
.\diagnostics.ps1
# Optional short benchmark with one initial and two warm requests
.\benchmark.ps1 -Contexts 16384,16384,16384
```

Restart Codex Desktop or open a fresh CLI session with the same `CODEX_HOME`.
Open the approved project. If the CLI is on PATH, `codex mcp get ollama_bridge`
shows the registration. Try this in a new chat.

> Call ollama_health, then use the local worker in read-only mode to find the
> project’s entry points. Give me the file paths and verify one yourself.

Look for a `delegate_ollama_agent` call and a short report. Use `worker_status`
to check the outcome. Workers run as separate CLI processes and do not appear
as Desktop subthreads.

### Settings

Run the installer again to change a setting. Unspecified settings persist.
The first installation scopes tasks to the specified workspace or, if omitted,
the current directory. `-Workspace` replaces only the primary root. A new
primary starts read-only unless explicitly enabled. Use `-AddWorkspace` to
keep the primary. Pass an absolute `cwd` for every delegation. It is required
for writes or when multiple roots are registered.
Restart Codex after changes.

```powershell
.\install.ps1 -Mode smart -Model gpt-oss:20b -Context 16384 -Workers 1 -TimeoutSec 900
.\install.ps1 -AllowWrite                 # opt in for the primary root
.\install.ps1 -ReadOnly                   # disable edits on the primary root
.\install.ps1 -CodexHome 'D:\Custom Home' -Workspace 'D:\Work\Project A' -DryRun
```

- All scripts honor `-CodexHome`, then `CODEX_HOME`, then `~/.codex`. Set
  Desktop and CLI to the same home separately. `-CodexHome` only targets
  this installation. The interpreter and bridge paths are absolute.
- Automatic CLI lookup checks PATH, common npm native binaries and the
  Windows Desktop Store package. `-CodexPath 'C:\Tools\codex.exe'` pins a
  trusted binary. Avoid versioned Desktop paths if automatic lookup works.
  The environment override `OLLAMA_BRIDGE_CODEX` works when passed to the server.
- `-OllamaHost http://127.0.0.1:11434` changes the loopback port. Pass the
  same host to diagnostics and benchmarks or let them read the stored value.
- `-TimeoutSec` caps each task at 1–3600 seconds. A call may request less.
  MCP allows 60 extra seconds for preflight, metrics and cleanup. Read-only
  inference uses the configured worker limit. Keep one worker for Maximum
  Savings. File checks use separate CPU slots. Writes and executable checks
  require exclusive access. Contended work waits up to 60 seconds per
  admission step within the task deadline. See [scheduling](docs/stable-25.md#scheduling-and-project-permissions).
- On compatible PCs prefer explicit `-WindowsSandbox mxc`. The current
  [Windows sandbox guide](https://learn.chatgpt.com/docs/windows/windows-sandbox)
  includes a compatibility probe. MXC fails closed if unavailable. The legacy
  `elevated` backend remains available and requires working setup.
  Do not repeat failed sandbox logons, modify service-owned state or weaken
  isolation to get past a setup error. Legacy `unelevated` has weaker
  network isolation and is never selected automatically.

## Smart Hybrid 2.0 on multiple projects

Use one checkout of this installer. From PowerShell in that checkout, set the
paths to **individual, existing project roots**. Start the server as above.
The example enables edits only for the app. Preview before applying.

```powershell
$app = 'D:\Projects\AndroidApp'
$logs = 'D:\Projects\Diagnostics'
.\install.ps1 -Workspace $app -Mode smart -Tools -Corrections 1 -AllowWrite -DryRun
.\install.ps1 -Workspace $app -Mode smart -Tools -Corrections 1 -AllowWrite
.\install.ps1 -AddWorkspace $logs -ReadOnly
.\install.ps1 -ListWorkspaces
.\diagnostics.ps1
```

Restart Codex after installer changes. Panel grants apply on the next request. Open the **individual project** and try one of
these requests with synthetic or non-sensitive data.

> Use inspect_workspace to summarize events.log for level=ERROR and sum
> the ms field. Show the matching row count and how many had numeric values.

> In this app, delegate one small unit test for the existing parser locally.
> Use medium reasoning, 16K context and workspace-write. Review the diff
> yourself and run the relevant tests before accepting it.

Look for a tool call. Use `worker_status` to see actual delegations. To change
permissions on an existing entry, repeat `-AddWorkspace` with that exact
path and `-ReadOnly` or `-AllowWrite`. Remove one project with
`.\install.ps1 -RemoveWorkspace $logs`. Removing the primary promotes the
next entry. Uninstall to remove the last. Registrations are global to this
Codex home. Any session with this MCP server can address **any approved
root** by absolute path. Use separate homes for different trust boundaries.
Never approve a whole projects drive or a folder containing secrets.

### Optional controls

| Installer setting | Behavior |
| --- | --- |
| `-Tools` / `-NoTools` | Enable or disable the model-free tool and explicit verification. Off by default. |
| `-Reasoning auto` | Low for GPT-OSS-20B, model default elsewhere. Set `low`, `medium` or `high` globally or per call when supported. |
| `-Corrections 1` | At most one extra read-only attempt after a shell failure or exact mismatch. Range 0–2, default 0. No automatic replay of edits, test suites or Git checks. |
| `-KeepAlive 480` | Ask Ollama to retain the allocation for 480 seconds. Range 1–3600. Default 300 on preload, then server default for Responses. Other consumers and memory pressure can evict it. |
| `-Sessions` / `-NoSessions` | Enable or disable named read-only report reuse. Off by default. |

With tools enabled, `inspect_workspace` takes absolute `cwd`, an `operation`
and optional **relative** file paths. It never calls a model.

| Operation | Inputs and scope |
| --- | --- |
| `search` | Literal query under cwd. Optional ignore_case, surrounding (0–2) and offset. Follow next_offset. Up to 20 hits per page, 50,000 entries, 16 MiB per file and 64 MiB scanned. Check skipped, excluded and incomplete. |
| `compare` | `path` and `other`, byte equality and first differing offset |
| `summary`, `logs` | `path`, optional literal `query` and optional integer `field` in whitespace-delimited key=value logs. Counts, first/last matching line and sum. Check numeric row count. |
| `json`, `csv`, `xml` | `path` and `field` as dotted JSON key/index, CSV column or XML tag. Count and small sample. XML declarations containing `<!` are rejected. |
| `syntax` | Compile a UTF-8 Python `path` without executing it |
| `git` | From a normal checkout root, check staged and unstaged tracked diffs for whitespace and return short stats. Excludes untracked files. |
| `tests` | Python standard-library unittest discovery from cwd. Returns exit status, output tail and failure lines. Zero tests and all skipped fail. |

File limit is 64 MiB for comparisons and streaming log summaries (64 Ki
characters per line), 1 MiB for structured extraction and syntax. Use UTF-8.
Search omits selected sensitive and generated directories, not every secret.
Git and tests require a CLI supporting `codex sandbox --include-managed-config -P :read-only`.
They run with a filtered environment and **no unsandboxed fallback**. Git checks retain a 60-second ceiling. Approved tests and searches use the configured timeout. Tests execute repository code. Use only
trusted projects. Tests needing dependencies, writes or builds may require
a separate explicitly authorized worker task.

### Scoped reuse

With `-Sessions` enabled, ask for a named read-only exploration session
(e.g. `session="parser"`). Each Codex launch stays ephemeral. The bridge
keeps up to eight last reports of up to 4,096 characters in plaintext in
`CODEX_HOME/ollama-bridge/evidence.sqlite3`. Reuse expires after ten minutes.
Expired rows are pruned on the next eligible session lookup. The file may
remain after disabling sessions or uninstalling. Close Codex and delete this
specific cache file to purge reports. Do not opt in for sensitive work.

A matching task can reuse its report. A different task in the same session
can receive a short excerpt. Project, cwd, task settings, installation settings
and file contents including Git refs and index determine reuse. Large trees
(over 5,000 entries or 64 MiB excluding Git object contents), links and
external worktrees bypass caching. External state, remote branches and
changing services are outside the fingerprint. Request fresh checks for
them. Sessions cannot be used for writes or verification.

## Delegation modes

| Mode | Routine work | Difficult work |
| --- | --- | --- |
| `smart` (recommended, Windows default) | Prefer the local worker | Primary agent |
| `max` (Linux installer default) | Delegate all suitable routine work locally | Primary agent |
| `hybrid` (original) | Subscription sub-agents first, local fallback on limits or request | Primary agent |

The installer merges a policy into global `AGENTS.md`. These are instructions
for Codex. Project rules, explicit user requests, account features and the
model's judgment affect tool choice. There is no automatic quota meter.
Hybrid adds missing upstream role templates using `gpt-5.6-terra` where
available. Existing role files are preserved. Model availability varies by account.

Local work includes source searches, file and log summaries, telemetry
analysis, translation, documentation, boilerplate, routine changes, refactors,
test generation and permitted builds or tests. The primary agent owns
architecture, advanced reverse engineering, security decisions, critical
debugging and final verification. A successful process can still give a wrong
answer. Review changes and test results, including any `failed_commands`.
Use `category`, `reasoning`, `context` and `corrections` on individual
delegations. With tools enabled, use `verify="tests"`, `verify="git"`,
`verify="syntax"` with a relative Python `target`, or `verify="exact"` with an
independently known text target. Writes at a Git root default to Git checks
when tools are enabled. Check for partial edits before retrying.

| Worker status | Interpretation |
| --- | --- |
| `success` | Report returned, correctness unchecked. Look for `cache_hit`. |
| `verified` | Named check passed. Syntax or whitespace checks alone cannot establish behavior. |
| `needs_review` | Failed command, missing evidence, unavailable or failed check. Review even if later steps worked. |
| `partial` | Check for partial publication first. Reports may also be clipped or context uncertain. |
| `escalate` | Local correction exhausted. The primary should review. No automatic forwarding. |
| `failed`, `timeout`, `cancelled` | No reliable final report. Inspect any edits. |

## Hardware and benchmarking

### Measured on an NVIDIA GeForce RTX 5080 Laptop GPU

The Windows 11 test machine had 16 GB of VRAM and 32 GB of system RAM.
Ollama 0.40.25 reported 100% GPU residency at all three context sizes
with GPT-OSS-20B and one worker. Warm speeds are the mean of two short
generations per size, rounded to the nearest token per second.

| Context | Warm tokens/s | Peak device VRAM |
| ---: | ---: | ---: |
| 8K | 111 | 12,580 MiB |
| **16K** | **111** | **12,780 MiB** |
| 32K | 109 | 13,180 MiB |

The first 16K request took 102 seconds including initial setup. Generation
speed alone cannot predict how long a coding task will take.
[See the full test procedure and cold starts](docs/windows-validation.md).

**Smart Hybrid 2.0 scored suite.** The same GPU also held 64K at a sampled
13,982 MiB peak. All four settings scored 4/5 on the short synthetic tasks.
All missed the log question. The deterministic parser got it right.
[See measurements and limits](docs/windows-validation.md#smart-hybrid-20).

```powershell
.\benchmark.ps1 -Suite -Contexts 8192,16384,32768,65536
```

This changes the active Ollama allocation. Use a dedicated test server.
Check `loaded_context` and `cpu_offload` for every size.

### Compare Astra-only and Smart Hybrid

Use the same primary model and effort, clean project copies and fresh chats.
The offline scorer makes no cloud calls. Print synthetic prompts for Android,
Python, Windows, BMW MGU and log processing and prepare a blank scorecard.

```powershell
python -I -B -S compare.py
python -I -B -S compare.py --template | Set-Content -Encoding utf8 .\observations.json
# After completing the two runs and entering observations
python -I -B -S compare.py .\observations.json
```

Use a new scorecard filename per pair. Run each prompt in a separate chat
outside this checkout so the answer key is unavailable. In one batch explicitly
request Astra only, without local tools or workers. In the other request Smart
Hybrid and check actual routing. Record final arrays in `answers` or null for a
failure. Include retries and review in elapsed seconds. Alternate order on
repeat pairs. Only enter observed percentage **points consumed** per batch
when the corresponding meter is precise and isolated from resets and other
activity. Otherwise keep null. Compare scores before timing or usage deltas.
The included local suite is a separate direct Ollama run.

For existing matched observations, record `cloud_input_tokens`, `cached_cloud_input_tokens`, `cloud_output_tokens` and `completed_inference` per lane. For ordinary work use the `--everyday` template. Confirm equivalent work, model, effort, starting context, cache conditions and final quality before setting `matched_cloud_only` on the accelerated lane. Set `acceptance_passed` on both lanes and enter observed zero local input and output for the cloud-only baseline. The scorer reports the percentage change in uncached cloud input separately from elapsed time and isolated subscription percentage points. Leave unknown fields null. No task replay is needed.

### Measuring Codex usage

[Task reports](docs/stable-25.md#reading-reports) separate completed local inference, deterministic checks, rejected inputs and access denials. The short notice shows savings as unmeasurable without an equivalent baseline. Local token share describes observed processing only.

Compare similar tasks over time with the same primary model and reasoning level. Record total and cached input, output, primary request counts, local results and corrections. Check the subscription meter when available. Allow for concurrent work and cache differences.

In two small paired development samples, local processing reduced uncached input on the larger task and increased it on the smaller one. Combined primary requests rose from 10 to 13. These samples do not establish allowance savings. The primary should review useful local results without repeating the entire task.

### Choosing a model and context

Start with one worker on a 16 GB NVIDIA GPU and 32 GB RAM. Extra RAM helps
other applications and CPU offload. It does not increase VRAM. Leave room for
the OS, context cache and other GPU users. On smaller GPUs try a smaller
tool-capable model such as `qwen3:4b` or upstream's `gemma4:e4b`. Supply a
local, explicitly tagged model that advertises tools and supports Ollama's
Responses API. Alternative models require their own tests.

`-Context` sets the default worker budget (2048–131072). A task can request
a smaller or larger budget within the serving limit. The bridge reads
`serving_context_length` when available, rejects larger requests, preloads
the server capacity when needed and checks residency again after generation.
A smaller budget limits Codex context, while the Ollama runner can stay
larger. The [Responses API](https://docs.ollama.com/api/openai-compatibility)
does not set runner size. For 32K or 64K restart the dedicated server with
`OLLAMA_CONTEXT_LENGTH` set accordingly. On older versions check
`loaded_context` and watch for warnings. CLI compaction and capacity signals
cannot detect every silent truncation. [Ollama recommends at
least 64K for Codex](https://docs.ollama.com/integrations/codex). The 16K
starting point is a memory experiment. Keep tasks small and check for
truncation. Benchmark larger windows only with adequate memory.

The benchmark uses a fixed short generation with `num_ctx` for each requested
size. Repeat a size to compare the initial request with a warm run. Compare load milliseconds,
tokens per second, reported context and VRAM bytes from
[Ollama ps](https://docs.ollama.com/api/ps). `gpu_offload: true` indicates
some GPU residency. Compare `vram_bytes` with `size_bytes` and inspect
`ollama ps` for partial CPU offload. The short probe measures generation
and allocation. It does not validate long-context accuracy or agent quality.

### Monitoring and cancellation

| MCP tool | Purpose |
| --- | --- |
| `inspect_workspace` (optional) | Bounded local file, Git and test operations without inference |
| `delegate_ollama_agent` | Run a local task and return status, bounded summary and metrics |
| `list_ollama_models` | Discover candidate local tags. Dispatch verifies the selected model. |
| `ollama_health` | Check CLI, model, memory and residency |
| `worker_status` | List running IDs on this connection and historical totals across this home |
| `cancel_worker(request_id)` | Cancel a running request on the same connection. MCP cancellation and EOF also stop work. |
| `record_cloud_escalation` | Count a reported escalation without submitting any work |

`diagnostics.ps1` reads local counters from `ollama-bridge/statistics.sqlite3`.
It reports delegation counts, outcomes, elapsed time, latest metrics and
available Codex JSON token counts. Benchmark input/output counts, speed and
load time come from [Ollama generation](https://docs.ollama.com/api/generate).
GPU utilization, VRAM and RAM are sampled device-wide roughly every two
seconds. Peaks may miss short activity or include other processes. NVIDIA
readings require `nvidia-smi`. Missing counters mean unknown. Escalations are
self-reported. Statistics contain no prompts or worker reports. The separate
opt-in evidence cache does contain reports. Category totals distinguish
check outcomes, retries, warnings and cache hits. Suite scores count exact
fixture matches. Neither quantity measures general coding accuracy.

**Local token counts do not measure OpenAI allowance savings.** The primary
agent still spends tokens planning, delegating, reading summaries and reviewing.
No conversion to five-hour or weekly savings is assumed.

## Security and recovery

- Use trusted projects, binaries and a trusted local Ollama instance. The bridge
  rejects remote endpoints, redirects, cloud tags, remote aliases reported by
  Ollama and models lacking local metadata or tools. It has no paid fallback.
  The worker uses the built-in `ollama` provider, a pinned local Responses
  URL, isolated Codex home, filtered environment and private UTF-8 stdin.
  It disables MCP, sub-agents, web search and approval escalation.
- Requests cannot select unrestricted access. The bridge rejects linked paths and junctions
  at registration and during path selection. Codex enforces shell permissions. Read-only
  and workspace-write can still allow reads outside the project. This is
  unsuitable for hostile repositories or secret material. Tool results return
  to the primary cloud session. Never include secrets. Locks coordinate this
  installation only. Avoid simultaneous external edits. Cancellation stops
  processes and cannot undo already written files.
- Keep backups private. `config.toml` can contain sensitive settings. The
  installer writes timestamped before-images and SHA-256 manifests under
  `CODEX_HOME/ollama-bridge-backups`. It never reads or copies `auth.json`.
  Invalid TOML, conflicting unmanaged registrations and edited managed files
  stop the operation. Manually reconcile an old upstream registration first.
- With Codex closed, choose uninstall to remove managed changes or rollback
  to undo one transaction. Preview either with `-DryRun`.

```powershell
.\uninstall.ps1 -DryRun
.\uninstall.ps1
.\rollback.ps1 -DryRun   # here this previews undoing the uninstall
.\rollback.ps1
```

Rollback verifies file contents and works newest first. `-Backup` optionally
requires the latest timestamp by name. Repeat to unwind earlier installs.
Uninstall preserves later edits outside managed blocks. Backups, statistics,
lock files and empty directories remain for recovery. On elevated Windows
the dedicated `ollama-bridge/sandbox-home` retains service-managed setup
files across tasks. Task databases and reports use temporary storage unless
explicit report caching is enabled.
Do not log in with the worker home or modify its Windows permissions.
Configuration rollback leaves installed packages, model downloads and worker
edits in place.

## Linux and direct Python

```bash
./install.sh --workspace "$HOME/src/my-app" --mode smart --dry-run
./install.sh --workspace "$HOME/src/my-app" --mode smart
python3 -I -B -S manage.py install --add-workspace "$HOME/src/other" --tools --corrections 1
python3 -I -B -S manage.py diagnostics
python3 -I -B -S manage.py benchmark --contexts 16384 8192
python3 -I -B -S manage.py uninstall --dry-run
```

Use `python -I -B -S manage.py install --workspace "D:\Work\My App"` on
Windows without PowerShell. Run `manage.py --help` for flags. Linux requires
a functioning Codex sandbox with permitted user namespaces and bubblewrap.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Missing tool | Restart Codex, check MCP settings, workspace trust, home and executable paths. Older clients may need an upgrade. |
| Local model absent | Check `ollama list`, the exact tag, endpoint, tool support and server version. The bridge never pulls on demand. |
| Worker cannot run a command | Check Windows sandbox setup, inherited directory permissions, security policy and write opt-in. Avoid nesting sandboxes. |
| Timeouts or unexpected output | Check context, other GPU users, `ollama ps` and available memory. Split tasks before raising the timeout. |
| Config conflict | Review the reported file and backups. Keep user-owned entries intact. Restart after any change. |

## Testing

```powershell
python -m unittest discover -s tests -v
# Optional. Run from a normal terminal in a trusted checkout.
$env:TEST_CODEX_CLI = (Get-Command codex.exe).Source
$env:TEST_WINDOWS_SANDBOX = '1'
python -m unittest discover -s tests -v
```

CI runs Python 3.11 and 3.14 on Windows and Ubuntu with loopback fixtures.
The optional integration uses the actual CLI with simulated Responses events,
calls an installed tool through Codex app-server and tests sandbox boundaries
with disposable file writes. Those tests use no model or subscription. The
[separate hardware exercise](docs/windows-validation.md) used real inference.
Before deployment, run diagnostics, benchmark and verify a local read and a
disposable edit on your hardware.

## Credits

Based on [impacte-tech/codex-multi-agent-config](https://github.com/impacte-tech/codex-multi-agent-config)
at `5ccb229`. Thanks to the upstream authors for the MCP delegation pattern,
policies, role definitions and Linux installer. Upstream declares the [MIT license](LICENSE). See [CHANGELOG.md](CHANGELOG.md) for release notes.
