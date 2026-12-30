# Codex Local Accelerator 2.5.4

[Official release](https://github.com/statist1c/codex-multi-agent-config/releases/tag/v2.5.4) · [SHA-256 checksums](https://github.com/statist1c/codex-multi-agent-config/releases/download/v2.5.4/SHA256SUMS.txt) · [Signing and privacy](signing.md)

**Actual Codex subscription savings remain unproven.** Use normal project work to monitor useful results, uncached input, output, primary requests, errors and corrections. Compare similar tasks over time. Token share, local processing time and delegation counts cannot be converted into a subscription percentage. Small tasks can cost more to coordinate than to solve directly.

## Reviewing changes

- **Browser dashboard** · Check the paths, settings and proposed access, then choose **Confirm** or **Cancel**. Cancel keeps pending edits. Checking a folder identity or inspecting manifests grants no access. The subsequent grant specifies read access, writes and saved test profiles. Disabled, stale or unavailable profiles remain subject to the existing execution checks.
- **Embedded dashboard and plugin preferences** · On compatible hosts Codex presents the [MCP confirmation form](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation). Select **Confirm** and submit it, or cancel. Codex controls the wording and appearance of host buttons. The bridge checks the one-use decision against the operation, scope and revision. A panel token or an app-supplied confirmation flag cannot approve a change.
- **Local browser security** · Use a current browser such as Edge. Review tickets expire after three minutes and are consumed once. The existing private loopback session also requires a same-origin, user-activated form navigation. A browser without the required Fetch Metadata headers cannot complete a protected change. Reopen the dashboard in a supported browser. Keep the session link private. These checks protect the browser flow and cannot establish the identity of arbitrary local programs.
- **Windows tray and Setup** · Use the tray submenu for disruptive actions. Permanent data deletion has its own review page inside Uninstall. Cancel returns to the choices. Normal uninstall keeps settings and statistics.
- **External confirmations** · Windows retains one default-No prompt for protected plugin preference changes when the host lacks confirmation forms. Use the private browser dashboard on other platforms or for a long review. Launching a downloaded installer from the browser retains a separate native check because web requests cannot safely authorize running an unsigned program. Compatible hosts handle that review after verification. Review the version, signature status and SHA-256. Opening Setup and applying changes in the wizard are separate decisions.
- **Other windows** · Codex approvals, UAC, SmartScreen and other operating system protections are unchanged. Standalone shortcuts and failures before a dashboard or installer window opens can still show status or error messages. These messages grant no access.

## Recommended global settings

| Setting | Starting point |
| --- | --- |
| Operating mode | Local-First. Choose Maximum Savings when you prefer to delegate whole suitable tasks even if local processing is slower. |
| Local model | `gpt-oss:20b`, Medium reasoning, 32,768 context when supported by the server and hardware |
| Limits | One worker, one correction, 900-second timeout |
| Runtime | Start on demand, 900-second keep-alive, release when idle |
| Placement | Allow GPU, CPU and partial offload. Keep automatic hardware recommendations on. |
| Workflow | Enable deterministic tools and managed routing. Keep alternate model selection, evidence caching, experimental Intel inference and semantic indexing off unless independently useful. |
| Reporting | Enable task reports and summaries. Review the six hooks in Codex before trusting them. |

These are recommendations. Existing preferences and project overrides take precedence. Review overrides if a folder behaves differently. Grant only the intended root, with read access first. Writes and executable tests require separate authorization. Never approve a whole server just to avoid reviewing an edit.

## Bounded reads and search

Local-First and Maximum Savings use `local_read` for direct work without a shell. Pass exact requirements and up to 16 relative `source_files` together. Paths are relative to the approved working directory. Examples include `app/build.gradle.kts`, `src/ui.qml`, `app.json` and `module.py#L10-L40`. A range uses inclusive, one-based line numbers. Test profiles still require the approved project root. A nested directory does not inherit permission to run tests there.

- **Named sources** supply untrusted text only. If a batch exceeds the available context, the bridge can select whole groups of lines using identifiers from the task. Review the returned ranges and `incomplete_evidence`. An excerpt result is partial. Explicit ranges are kept intact or rejected. No shell, index creation, automatic permission expansion or edit retry is involved.
- **An empty list** requests a self-contained task. **Omission** allows existing retrieval if the project already has it enabled. Common project analysis requests without evidence fail before generation. Intent detection is heuristic. Name the files for repository work and verify the resulting coverage. A successful answer alone cannot establish that the model inspected a repository.
- **Source safeguards** include strict UTF-8, ordinary single-link files, canonical paths, identity checks and restricted settings and credential patterns. Safe development text includes Kotlin scripts, Gradle, properties, JSON, YAML, TOML, INI, QML, Dockerfile, Makefile, common firmware sources and extensionless documentation. Examples of exclusions include `local.properties`, `google-services.json`, signing files and credentials. Secret filters can miss unfamiliar formats. Keep secrets outside delegated inputs.
- **Resource ceilings** are 16 MiB per file, 64 MiB of source scans per batch, 1 MiB of selected text and 1 MiB per physical line. Large files are validated while streaming. An oversized line may require a smaller input. An invalid, linked, denied or unsafe file stops the request.
- **Literal search** accepts `ignore_case`, `surrounding` (0–2) and `offset`. Supply `next_offset` as the next offset with the same query and working directory. Each page rescans in sorted traversal order. Results can move if files change. Hits include the relative path, one-based line number, a snippet and optionally nearby numbered lines. Output is bounded to 20 hits and roughly 8 KiB per page. Scans stop at 50,000 entries or 64 MiB. Check `excluded` for policy filters, `skipped` for unreadable or unsafe files and `incomplete` for coverage gaps. Narrow the working directory on a scan limit.
- **Generation** estimates tokens for the serialized instructions and evidence, using local tokenizer metadata when available. It reserves template, reasoning and answer space within project and serving limits. Estimates are approximate. The default configured context is unchanged. Complete drafts and structured answers can use a larger output budget. A length-limited read can use the configured correction allowance under the same deadline, up to 16,384 predicted tokens per attempt. Final reports have a 65,536-character safety ceiling. Long reports bypass the smaller session cache. Write publication retains its separate safety checks.
- **Measurements** distinguish deterministic work from generation. `inference_started` is true with observed execution, false before dispatch or on a cache hit, and unknown when dispatch lacks evidence. `failure_kind` identifies the observed problem. Missing token counts stay unknown. Reasoning length in characters is separate from measured tokens. No additional generation is used to report outcomes.

### Explicit source selection in 2.5.3

A hidden-directory rule blocked legitimate GitHub workflow YAML. You can now name `.github/workflows/tests.yml` directly. Other hidden locations remain restricted. Named implementation files such as `auth/token_parser.py`, `signing.gradle.kts` and `vendor/board/driver.h` are eligible when permitted by project policy. These exceptions apply to explicitly named code. They do not enable recursive discovery, execution or edits.

Whole references to environment variables or workflow secrets can be reviewed as source. Never pass actual credentials. A sensitive assignment anywhere in a file can exclude that entire file, even if it is outside the requested lines. Generated artifacts, unsupported formats, restricted locations and sensitive inputs have separate reasons. Credential detection is conservative and cannot identify every possible secret.

For a mixed batch, review `skipped_sources` in the returned metrics. The input numbers start at 1. Only permitted evidence reaches the model and the result is marked partial. If no eligible inputs remain, the request stops before generation. Invalid paths, unsafe links, actual access denials and changed files stop the request.

### Reliability findings for 2.5.2

The previous 32 KiB aggregate gate rejected an ordinary JavaScript batch before generation. JSON would have failed the separate extension check. Counting bytes against tokens, the fixed response ceiling and a repeated identical prediction allowance also prevented useful work. A synthetic three-file replay totaling 47,706 bytes reproduced the rejection on 2.5.1 and returned the three expected values in one local attempt with a 32,768-token server. This measures a specific recovery case. Actual Codex subscription savings remain unproven and should be monitored during ordinary work.

The recent quality signal uses up to 24 matching events over seven days. It excludes timeouts, unreviewed operational failures and missing feedback. Older statistics remain stored. A routine success needs no extra model turn to record acceptance.

## Checking for updates

Open **Maintenance → Check for Updates**. With **Automatic checks** enabled, the bridge can already read public GitHub release information. If checks are disabled, a one-time check needs approval. **Automatic downloads** permits staging a compatible package for review. Otherwise choose **Download Update** and approve it. A check never opens Setup. **Update Now** rechecks the release, SHA-256 and Windows signature before asking to launch the installer.

The panel shows the current phase and any failure. A cancellation request can take until the current network read or verification finishes. **Ready to install** means the staged package was verified. **Installer opened** means setup still needs to finish. Reopen Codex afterwards to verify the installed version.

If Desktop cannot show a confirmation form, use the private browser dashboard. On Windows choose **Start → Codex Local Accelerator**, then **Maintenance**. Use this path to upgrade a stuck 2.5.3 panel. If the host times out, select **Refresh status** and inspect the result and any open installer before repeating an action. A timeout does not establish that the operation was cancelled. Close an outstanding confirmation without approving it before switching to the browser.

## Install, update and recover

1. Use the same Windows account as Codex with Python 3.11+ including pythonw, Codex CLI and Ollama. Finish ongoing work. Back up your Codex home privately, keep the previous installer, exit the tray and close Codex normally.
2. Open **Start → Codex Local Accelerator → Maintenance** and check for updates. Existing 2.5.0 through 2.5.3 installations can discover 2.5.4 on the stable channel. Download and review the verified package. Unsigned updates require manual approval. For manual installation, download Setup and SHA256SUMS.txt from the release. Compare `Get-FileHash -Algorithm SHA256 .\CodexLocalAccelerator-Setup-2.5.4-x64.exe` with its exact entry. Stop on mismatch. The checksum verifies file integrity. It cannot authenticate the publisher. Keep Windows protections enabled.
3. Choose **Update Now** or run the verified installer. Retain the current settings. Restart Codex and open a fresh conversation. Confirm the plugin and bridge report 2.5.4. If an old client cached its catalogue, exit all Codex instances normally, run Setup with `/repair` and reopen. Keep unrelated plugin caches intact.
4. For rollback to a previous unified installation, finish jobs and close the tray, dashboard and Codex. Run the installed 2.5.4 `Maintenance.exe /previous`. Reopen Codex and check settings, grants and statistics. Standard uninstall keeps settings and statistics. Setup and Uninstall use the same binary under different filenames. Keep their original names.
5. The plugin package requires the matching installed bridge. The portable ZIP contains the distribution sources. For Linux, extract the archive to a trusted location, install Python 3.11+ with a `python` command, Codex CLI and Ollama, then run `sh install-unified.sh`. Update with the verified Linux archive. Use `python unified.py repair` or `python unified.py uninstall` for maintenance.

## Reading reports

The short notice shows whether local acceleration was observed. If savings cannot be measured, it can show the local token share and number of completed inference tasks. A completed inference requires observed model execution and a successful result. A cache hit, rejected input, deterministic check, partial answer or result awaiting review does not qualify. Statistics keeps the individual counters and Activity shows input reasons without recording source text or paths. Older turns may lack the newer counters.

Local token share divides reported local input and output by total observed local and cloud input and output. Cloud input already includes cached input. Uncached input is the difference when both are known. Check cloud output and request counts separately. Missing observations can make the share unavailable.

A savings estimate needs the same workload, comparable context and cache state, equivalent results and a measured cloud-only run. The hooks do not establish that match. Earlier paired samples went in opposite directions on uncached input. Account rate-limit snapshots may include other tasks and resets. The accelerator cannot attribute a subscription allowance change to an individual turn. It never repeats a task in the cloud to produce a notice.

A completed worker call is separate from the human or primary review of its answer. A returned answer can later be rejected or corrected. The report separates successful calls, failures, timeouts, cancellations, access denials and other outcomes needing review. It shows review decisions separately.

The existing [Codex hooks](https://developers.openai.com/codex/hooks) collect observed counters. For an MCP error the bridge can also match [Codex request metadata](https://github.com/openai/codex/blob/main/codex-rs/core/src/mcp_tool_call.rs) to an already open report. Duplicate hook delivery is ignored. No additional inference, service or database is required. Only numeric data, flags and hashed correlation keys are retained for these reports.

Counts cover observed events. A host refusal before dispatch, a missing identifier or a cancelled session can leave information unavailable. No event is attributed by timing alone. Unknown token totals are not estimated. Existing reports cannot be reconstructed retroactively. Check a normal coding turn and a conversation-only turn in Statistics after reviewing the hooks. Notice visibility depends on the client.

Feature development is frozen after 2.5.0. Maintenance is limited to demonstrated inefficiencies, bug fixes and real-world usage statistics.
