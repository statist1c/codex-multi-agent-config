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
