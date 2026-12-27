# Windows 11 hardware validation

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
