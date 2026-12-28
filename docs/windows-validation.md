# Windows 11 hardware validation

## Smart Hybrid 2.2 preview

Windows 11 build 26300, Python 3.15.2, Ollama 0.40.26, Desktop
26.1218.6710.0 and bundled CLI 0.180.0-alpha.5.1. The RTX 5080 Laptop GPU
reported 16,303 MiB with 32,189 MiB of system RAM.

- Both portable JSON files passed their Agent Plugins 1.0.0 schemas. The actual CLI installed from a local checkout in a Unicode home with spaces and from the GitHub development branch. The app-server reported seven enabled skills and eleven tools. Disabling removed the tools on a new session. Refresh, re-add, removal, migration of an isolated 2.1 installation and rollback were exercised. An early migration attempt rejected CLI-inserted marketplace tables. The corrected migration checks the unchanged managed bytes and verifies the remaining parsed configuration.
- Edge exercised the actual cached runtime through its authenticated browser interface. Registration began read-only. Write permission, project enablement and the global switch were toggled and saved. Start, restart, status, diagnostics, benchmark, free and stop returned live results. [Overview](overview.png), [settings](settings.png) and [statistics](stats.png) are real browser captures from separate isolated trials.
- A 32K GPT-OSS-20B benchmark reported 79 prompt tokens, 192 output tokens, 14.15 s load, 16.79 s overall and **106.39 generation tokens/s**. Peak sampled GPU load was 93% with 13,180 MiB device memory in use. All 12,763,078,327 model bytes were GPU resident. Free confirmed removal while the endpoint remained online. Device-wide counters vary with other workloads.
- Through a fresh CLI app-server, an explicitly requested local MXC worker returned the exact expected marker in 26.855 s including on-demand startup from offline. That server disappeared when the parent app-server closed. A subsequent free request correctly failed. Starting independently from PowerShell preserved the endpoint after the caller and the next app-server exited. The same check then took 16.832 s. Separate processes successfully unloaded, restarted and stopped the intended listener. The external tray instance remained separate.
- Python unittest discovery with native CLI and Windows sandbox probes ran 75 cases. 73 passed and two symlink cases skipped for lack of privilege. Tests include simulated services, permission changes during proposals, failed staged checks, configuration integrity and ownership mismatch. CI uses Windows and Ubuntu with Python 3.11 and 3.14. CI does not validate the GPU or Desktop UI.
- Native Plugins screen placement, inline MCP App interaction, ordinary prompt routing, Windows login, shortcut creation, double-click file association and Linux hardware still require hands-on validation. No login entries or desktop shortcuts were created. Current distribution is a preview.

### Using the 2.1 accelerator during development

At 10:37 local time on 28 December 2026 the trusted project passed smoke.
The dedicated endpoint was offline. The existing launcher restored it. The
evaluation below compares the same live 2.1 SQLite counters before and after
development. Isolated 2.2 tests and benchmarks are excluded.

| Metric | Initial | Final | Added |
| --- | ---: | ---: | ---: |
| Delegations | 2 | 6 | 4 |
| Successful including verified | 2 | 5 | 3 |
| Verified | 2 | 2 | 0 |
| Failed | 0 | 1 | 1 |
| Deterministic | 4 | 6 | 2 |
| Reported input tokens | 9,761 | 18,435 | 8,674 |
| Reported output tokens | 3,558 | 5,395 | 1,837 |
| Worker wall seconds | 54.771 | 149.153 | 94.382 |
| Retries and cache hits | 0 | 0 | 0 |
| Manual cloud escalations | 0 | 3 | 3 |

The deterministic Git and syntax checks helped. Exploration returned an empty
report after 71.845 s without token counters. A malformed category on a later
call was rejected before dispatch and corrected. Two completed local drafts
invented commands or test APIs and required the primary agent to redo that
work. One tightly constrained troubleshooting rewrite stayed within supplied
facts. No generated patches were automatically accepted. Astra handled the
architecture, research, migration, security, implementation and release review.
This illustrates why process success and verified usefulness are tracked
separately. The 2.2 worker retains available metrics on empty reports. CLI
turn time is separate from task wall time. Neither is pure inference time.

There was no reliable five-hour or weekly allowance reading or equivalent
Astra-only comparison. Actual cloud savings are unknown.

## Earlier hardware validation

Tested with the Desktop-bundled Codex CLI 0.180.0-alpha.5.1, Python 3.15.2,
Ollama 0.40.25, an RTX 5080 Laptop GPU (16,303 MiB) and 32,189 MiB of
system RAM. The local model was `gpt-oss:20b`, MXFP4, ID `f38aa0c53da5`.
The server used loopback, cloud features disabled, one loaded model and
one parallel request. A separate Codex home registered the bridge with the
Smart Hybrid policy and allowed edits only in a disposable project.

## Generation benchmark

Start the local server with the settings in the [quick start](../README.md).
With an installed bridge and an existing model, run this in another PowerShell
window pointed at the same server. Use a dedicated test instance so stopping
the model cannot interrupt other work.

```powershell
foreach ($size in 16384,8192,32768) {
    ollama stop gpt-oss:20b
    # Confirm the previous instance has unloaded before the next group.
    ollama ps
    .\benchmark.ps1 -Contexts $size,$size,$size
    ollama ps
}
```

The workload was a fixed 79-token prompt with 192 generated tokens per
request. The first request in each group included model loading. The last
two reused the resident model. Generation speed is Ollama's output token count
divided by evaluation time. Peaks are device-wide samples across each group.

| Context loaded | First request (s) | Reported load (s) | Warm generation (tokens/s) | Peak VRAM (MiB) | Peak RAM (MiB) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16,384 | 102.00 | 60.13 | 113.39, 108.54 | 12,780 | 26,067 |
| 8,192 | 12.87 | 10.34 | 111.72, 110.11 | 12,580 | 26,475 |
| 32,768 | 13.95 | 10.88 | 109.23, 108.97 | 13,180 | 26,204 |

Ollama reported **100% GPU** at all three sizes. Each API residency sample
had equal model size and VRAM size. The 16K run was the first ever load in
the test, so its cold time cannot establish a context-size penalty.
The warm runs were close. Keep 16K and one worker as the starting point.
Try 32K when a task actually needs more context and other applications leave
enough GPU memory. Change both the server context and the worker budget.
These measurements do not establish accuracy on long prompts, sustained
thermal performance or speed on other hardware.

## Real agent tasks

The Codex app-server discovered all six tools in an ephemeral test thread.
Direct MCP calls to the installed server ran headless Codex workers against
local Ollama with the elevated Windows sandbox. No cloud model turn was made.

- A small log produced the correct run ID, three errors and a 451 ms sum.
  A second log contained 1,800 rows, 12 errors and a 1,356 ms error duration
  total. The final run returned all three plus the first and last error IDs.
- The worker read a UTF-8 Bulgarian note and translated it into English,
  retaining the count of 47 records. The workspace name included Cyrillic
  letters and a space.
- The worker implemented interval merging and generated two sets of three
  unit tests. Independent execution passed all six. An independent reference
  implementation also matched all 3,616 ordered inputs of zero to three
  intervals with integer endpoints from −2 through 2, using lists and iterators.
- Four consecutive cancellation exercises rejected a concurrent writer,
  acknowledged cancellation, enforced a two-second task timeout and ended
  with no running requests. The final three repeated runs left no additional
  task directories.

## Failure analysis and limits

Earlier runs misread a column, missed a run ID and encountered PowerShell
encoding errors. The bridge now gives explicit sample-read, field-selection
and UTF-8 guidance and uses low reasoning effort for this model. One translation
attempt still reported that the file was inaccessible, followed by two successful
repeats. A test coverage summary also missed an existing nested case. A process
exit code cannot verify a model's answer. Check assumptions, compare numeric
claims to source data, and rerun tests before accepting changes.

Simulated tests separately exercised Windows sandbox denials and the native
app-server handshake. Live testing found missing MCP cache fields, Windows
service-owned sandbox files and transient SQLite sharing violations. The bridge
now handles those cases and flags reports with failed shell commands for review.

This exercise did not drive the graphical Desktop UI or measure automatic routing
by a subscription model. It did not measure five-hour or weekly allowance savings.
Local token counts include repeated context across calls and cannot be converted
into cloud quota.

## Smart Hybrid 2.0

Same Windows laptop, driver 621.47, Desktop CLI 0.180.0-alpha.5.1 and model
as above. The dedicated loopback Ollama server used a 16K serving default.
With the model initially unloaded, run
`.\benchmark.ps1 -Suite -Contexts 8192,16384,32768,65536` in the test home.
Each requested size was confirmed via `/api/ps`. [Raw measurements](rtx5080-suite.jsonl)
contain the 20 local calls. These are direct generations with low reasoning,
seed 42, temperature 0 and a 768-token output limit.

| Loaded | Exact arrays | First load (s) | Mean warm tokens/s | Peak VRAM (MiB) | Peak RAM (MiB) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 8,192 | 4/5 | 34.78 | 111.34 | 12,582 | 19,154 |
| 16,384 | 4/5 | 7.48 | 109.94 | 12,782 | 18,627 |
| 32,768 | 4/5 | 6.26 | 105.42 | 13,182 | 18,609 |
| 65,536 | 4/5 | 6.71 | 100.94 | 13,982 | 18,753 |

Each group started with an Android Kotlin permissions expression. The mean
is the arithmetic average of the next four generation rates. All sizes had
equal resident and VRAM bytes. Memory peaks are device-wide samples.
The order was fixed and the first load is especially sensitive to cold startup.
These short tasks exercise allocation, not retrieval across a full 64K prompt.

Android, Python interval arithmetic, Windows PowerShell filtering and synthetic
BMW MGU registration tracking matched at all sizes. None of the four direct
generations matched the 120-row log answer. The model-free log tool measured
7 matches and 7 numeric fields totaling 28 ms, first and last on lines 17 and
119. In the fixture those line numbers equal the IDs. No vehicle was involved.

### Desktop app-server and real inference

Used a temporary installation with two disposable roots, one writable and one
read-only. The Desktop app-server discovered seven tools. Direct calls showed
the following behavior.

- The log, unittest and Git operations ran without inference. The test runner
  passed a one-test fixture. A separate restricted-token test caught an
  attempted file write and returned the failure.
- At low effort and an 8K worker budget, two log counts returned 7 after one
  retry each. Both required review due to failed shell commands. Medium
  effort at 16K returned 7 in 4.071 s and passed an exact-text check. High
  effort at 16K passed a simple arithmetic check. These tasks cannot rank
  reasoning levels.
- A 32K high-effort trial with a 16K server reverted to 16K and timed out
  at 120 s. That prompted a serving-capacity guard. Repeating the oversized
  budget after the fix failed before launch in 0.038 s. An 8K task can
  still use a resident 16K runner.
- One named exploration reported the test method in 3.845 s. The identical
  request on an unchanged tree reused that report in 0.036 s. This single
  cache hit does not predict speed on larger repositories.
- Medium effort produced a new Python addition function. A syntax check
  passed. Independent checks matched all 441 integer pairs from −10 through
  10. A write request against the second project was rejected before launch.
- With the runner unloaded, reading the new file and identifying the function
  took 9.583 s including 5.189 s of preload wall time. Ollama supplied no
  load-duration metric for that empty prompt. Reinstall was idempotent and
  four rollback operations restored the initial isolated configuration.

Local automated testing with native CLI and Windows sandbox switches ran
44 tests, with 42 passes and two symlink tests skipped for Windows permissions.
The junction test ran. CI uses simulated inference on Windows and Ubuntu.
No paid API call, automated cloud routing test or paired Astra allowance
measurement was performed. Use the [paired protocol](../README.md#compare-astra-only-and-smart-hybrid)
for observations on your own account.

## Smart Hybrid 2.1

On the same RTX 5080 Laptop GPU and 32 GB RAM, the dedicated server
used one runner with a 32K serving default. Run the following on an idle
test server with the existing model, then run a worker to return to serving
capacity. The workload in `mcp/workloads.py` looks up three numeric
constants near the beginning, middle and end of synthetic Python input.

```powershell
.\benchmark.ps1 -Retrieval low,medium,high -Contexts 8192,16384,32768,65536
```

[Measured JSON lines](rtx5080-retrieval.jsonl) include each request's load
duration, prompt processing time, wall time, generation rate, output cap and
device readings. Each row below lists low / medium / high in that order.
The first request per size pays for loading. Token counts are Ollama's.
The pass criterion is an exact ordered JSON array. Temperature 0, seed 42,
768 output tokens, one pass each.

| Window | Input tokens | Correct | Prompt seconds | Total seconds | Generated tokens/s | Peak VRAM / RAM MiB |
| --- | ---: | --- | --- | --- | --- | --- |
| 8K | 7,398 | Yes / Yes / Yes | 2.14 / 1.52 / 1.50 | 16.36 / 2.69 / 6.60 | 86.8 / 78.6 / 95.6 | 12,582 / 19,025 |
| 16K | 15,399 | Yes / Yes / No | 4.39 / 3.54 / 3.47 | 12.56 / 6.12 / 12.02 | 75.8 / 90.7 / 91.5 | 12,782 / 19,138 |
| 32K | 30,694 | Yes / Yes / Yes | 8.91 / 7.97 / 7.97 | 18.07 / 11.77 / 14.04 | 70.8 / 86.3 / 89.7 | 13,182 / 19,800 |
| 64K | 61,277 | No / No / No | 21.55 / 20.75 / 20.71 | 32.67 / 31.22 / 31.00 | 78.5 / 77.2 / 78.6 | 13,982 / 21,230 |

No CPU offload reported. High hit the output cap at 16K. Both medium and
high hit the cap at 64K. Low missed at 64K without hitting that cap.
Prefer 32K available for larger tasks and smaller actual inputs. Medium
is a reasonable first try on multistep tasks. This is a fixed-order
retrieval exercise, not evidence that 32K is universally faster or more
accurate, or that cloud allowance changed.

### Integration findings

- In the Desktop app-server an explicit MCP log call returned seven errors
  totaling 28 ms. The authorized unittest profile ran one passing test.
  A real local Python lookup passed its exact check. A scoped multiplication
  fixture passed 441 independent checks.
- A later elevated sandbox run encountered stale service-owned setup state
  followed by Windows error 1909. Testing stopped on that backend. No
  account changes or ACL repairs were performed. The bridge now checks the
  elevated sandbox before inference on installed profiles. The tested host
  supports explicit MXC. Restricted-token tests and the MXC probe separated
  writes inside and outside the disposable folder. Loopback connection probes
  did not connect under either MXC permission profile.
- One attempted Python edit contained literal backslash-n text. Syntax
  failed. This led to verification of requested syntax before publication.
  Another proposal with command errors was withheld. A new task with MXC
  created one authorized file in 6.776 s. The syntax check passed. A separate
  run checked the increment function on −500 through 500 inclusive. Existing
  untracked files were reported separately. An MXC read returned the right
  function name in 2.536 s. No worker was given write access to user projects.
- A single real Astra High CLI turn on synthetic inputs selected
  inspect_workspace and delegate_ollama_agent without a routing instruction.
  Noninteractive approval restrictions denied both. An escalation record
  was also denied. Astra used shell commands and returned the right sum,
  count and translation. No local inference ran on that turn, so there was
  no duplicate successful analysis. This does not verify unattended or
  graphical Desktop routing. Subscription meter changes are unknown.
- The full local run with native CLI switches passed 58/60. Two Windows
  symlink creation tests skipped due to missing permissions. Junction,
  real Git linked worktree, nested Unicode directory, missing first commit,
  protected index flags, process-tree termination, migration and rollback
  tests passed. CI uses mocked inference. Optional CLI, Windows sandbox and
  app-server tests require their environment switches. Windows-only tests
  skip on Linux. No Android SDK build, Pester, npm, Cargo, CTest or pytest
  acceptance run was performed.

### Interactive acceptance

In a fresh interactive Desktop or CLI chat with an approved test root and
Astra High, use ordinary requests. Review MCP approvals when offered.
Record actual tool names and completed calls, check for repeated inspection,
compare independent results and note any escalation. Use the everyday
scorecard. Avoid sending private logs or actual vehicle identifiers.

| Trial | Example request and acceptance |
| --- | --- |
| Python | Fix a one-line off-by-one bug and add boundary tests. Check the diff and run unittest. |
| Android and Kotlin | Find the SDK guard in a sample app and add tests for API 32/33. Review the condition and run the authorized Android profile offline. |
| JavaScript and TypeScript | Locate an empty-list bug and add a test. Run the reviewed local test script and confirm only intended paths changed. |
| PowerShell | Explain a sample script's parameter defaults and verify against source and Pester if installed. |
| Synthetic MGU telemetry | Count ERROR rows and sum ms. Compare with the known 7 and 28 from the log fixture. |
| Repository investigation | Find the installer entry points and supported flags. Verify one reported location independently. |
| Documentation | Translate a short Bulgarian note preserving numerical facts. Check wording and that a read-only request made no edits. |

Expected selection is model-free inspection for exact counts and searches,
local inference where substantial drafting is useful, primary review for
risk and acceptance. A blocked or skipped call is not a successful delegation.
