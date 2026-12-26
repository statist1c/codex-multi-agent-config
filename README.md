# Codex local workers for Windows 11 and Linux

Keep the primary model selected in Codex Desktop or CLI and give it an MCP tool
for short, bounded tasks on a local Ollama server. The primary agent reviews
results and makes decisions. If GPT-6.3 Astra (`gpt-6.3-astra`) is already
selected, it stays selected. The installer leaves ChatGPT login, model,
provider and existing MCP settings alone. No OpenAI API key or WSL is required.

**Validation status.** Tested on Windows 11 with GPT-OSS-20B, a laptop
RTX 5080, Ollama 0.40.25 and the Desktop app-server. The 16K short probe
averaged 111 generated tokens/s warm. Results still need review, and no
subscription savings were measured. See [hardware results](docs/windows-validation.md),
[test coverage](#testing) and [the source audit](docs/audit.md).

## Windows quick start

Use Windows PowerShell 5.1 or PowerShell 7, Python 3.11+ with SQLite,
[Codex](https://developers.openai.com/codex/) Desktop or a current native CLI,
and [Ollama for Windows](https://docs.ollama.com/windows). Review the checkout
before running any installer. Use your normal Windows account. Close existing
Codex sessions before applying changes. Replace the example workspace with
one existing, trusted project directory outside your Codex home.

```powershell
git clone --branch windows-support https://github.com/statist1c/codex-multi-agent-config.git
Set-Location codex-multi-agent-config
.\install.ps1 -Workspace 'D:\Work\My App' -DryRun
.\install.ps1 -Workspace 'D:\Work\My App'
```

If dependencies are missing, `-InstallMissing` opts into WinGet for missing
Python, Codex CLI or Ollama packages. Reopen PowerShell after PATH changes and
rerun the command. Dry-run never installs packages. An existing Codex CLI is
required for the merge. Ollama can be started later. The installer never pulls
a model. If policy blocks scripts, use the Python command below or consult
your administrator. No global execution policy change is necessary.

For the requested laptop baseline, quit the Ollama tray app before starting a
dedicated server in a separate PowerShell window. These variables apply to
that process. Use a current Ollama release with cloud features disabled.

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_CONTEXT_LENGTH = '16384'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_NO_CLOUD = '1'
ollama serve
```

In the first window, check installed models. Only run the pull if you accept
the [roughly 14 GB download](https://ollama.com/library/gpt-oss:20b).

```powershell
ollama list
# Optional download, if the model is missing
ollama pull gpt-oss:20b
.\diagnostics.ps1
.\benchmark.ps1 -Contexts 16384,8192,32768
```

Fully restart Desktop or start a new CLI session using the same `CODEX_HOME`.
Open the approved project. Check `codex mcp get ollama_bridge` if the CLI is
on PATH. Ask Codex to call `ollama_health`, then try **Use the local worker
read-only to list this project's entry points with file paths. Verify one.**
Look for an MCP tool call, a short report and an entry in `worker_status`.
Workers run as separate CLI processes and do not appear as Desktop subthreads.

### Settings

Run the installer again to change a setting. Unspecified settings persist.
The first installation scopes tasks to the specified workspace or, if omitted,
the current directory. Each installation serves one root. Explicitly pass
`cwd` within that root for every delegation. Writes require an absolute `cwd`. Restart
Codex after changes.

```powershell
.\install.ps1 -Mode smart -Model gpt-oss:20b -Context 16384 -Workers 1 -TimeoutSec 900
.\install.ps1 -AllowWrite                 # opt in for this trusted workspace
.\install.ps1 -ReadOnly                   # disable worker edits again
.\install.ps1 -CodexHome 'D:\Codex Home' -Workspace 'D:\Work\Project A' -DryRun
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
  calls can use 1–8 slots. A writer must reserve every slot. Busy calls fail
  promptly. Use the same model for parallel reads to avoid VRAM churn.
- `-WindowsSandbox elevated` is the default Windows fallback for the worker.
  Configure [Windows sandbox support](https://learn.chatgpt.com/docs/windows/windows-sandbox)
  first. If elevated setup is unavailable and policy permits, try
  `-WindowsSandbox unelevated`. This legacy mode has weaker network isolation.
  The Windows tests exercised both modes.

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
`needs_review` means the worker returned a report after one or more failed
commands. Check for partial edits before retrying. `success` only measures
execution and cannot guarantee factual accuracy.

## Hardware and benchmarking

Start with one worker on a 16 GB NVIDIA GPU and 32 GB RAM. Extra RAM helps
other applications and CPU offload. It does not increase VRAM. Leave room for
the OS, context cache and other GPU users. On smaller GPUs try a smaller
tool-capable model such as `qwen3:4b` or upstream's `gemma4:e4b`. Supply a
local, explicitly tagged model that advertises tools and supports Ollama's
Responses API. Alternative models require their own tests.

`-Context` sets the Codex worker budget (2048–131072). Set the **server**
context separately as shown above and verify `loaded_context`. The Responses
API can use a different context from the benchmark. [Ollama recommends at
least 64K for Codex](https://docs.ollama.com/integrations/codex). The 16K
starting point is a memory experiment. Keep tasks small and check for
truncation. Benchmark larger windows only with adequate memory.

The benchmark uses a fixed short generation with `num_ctx` for each requested
size. Run twice to compare cold and warm starts. Compare load milliseconds,
tokens per second, reported context and VRAM bytes from
[Ollama ps](https://docs.ollama.com/api/ps). `gpu_offload: true` indicates
some GPU residency. Compare `vram_bytes` with `size_bytes` and inspect
`ollama ps` for partial CPU offload. The short probe measures generation
and allocation. It does not validate long-context accuracy or agent quality.

### Monitoring and cancellation

| MCP tool | Purpose |
| --- | --- |
| `delegate_ollama_agent(task, cwd?, model?, sandbox?, timeout_sec?)` | Run a local task and return status, bounded summary and metrics |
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
self-reported. Statistics contain no prompts or worker reports.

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
- Requests cannot select unrestricted access. The bridge resolves directories,
  including links and junctions. Codex enforces shell permissions. Read-only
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
files across tasks. Task databases and reports use temporary storage.
Do not log in with the worker home or modify its Windows permissions.
Package installations,
model downloads and worker edits are independent of configuration rollback.

## Linux and direct Python

```bash
./install.sh --workspace "$HOME/src/my-app" --mode smart --dry-run
./install.sh --workspace "$HOME/src/my-app" --mode smart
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
policies, role definitions and Linux installer. Upstream declares the MIT license.
