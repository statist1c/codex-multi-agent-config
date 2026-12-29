# Codex Local Accelerator 2.5.1

[Official release](https://github.com/statist1c/codex-multi-agent-config/releases/tag/v2.5.1) · [SHA-256 checksums](https://github.com/statist1c/codex-multi-agent-config/releases/download/v2.5.1/SHA256SUMS.txt) · [Signing and privacy](signing.md)

**Actual Codex subscription savings remain unproven.** Use normal project work to monitor useful results, uncached input, output, primary requests, errors and corrections. Compare similar tasks over time. Token share, local processing time and delegation counts cannot be converted into a subscription percentage. Small tasks can cost more to coordinate than to solve directly.

## Reviewing changes

- **Browser dashboard** · Check the paths, settings and proposed access, then choose **Confirm** or **Cancel**. Cancel keeps pending edits. Checking a folder identity or inspecting manifests grants no access. The subsequent grant specifies read access, writes and saved test profiles. Disabled, stale or unavailable profiles remain subject to the existing execution checks.
- **Embedded dashboard and plugin preferences** · On compatible hosts Codex presents the [MCP confirmation form](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation). Select **Confirm** and submit it, or cancel. Codex controls the wording and appearance of host buttons. The bridge checks the one-use decision against the operation, scope and revision. A panel token or an app-supplied confirmation flag cannot approve a change.
- **Local browser security** · Use a current browser such as Edge. Review tickets expire after three minutes and are consumed once. The existing private loopback session also requires a same-origin, user-activated form navigation. A browser without the required Fetch Metadata headers cannot complete a protected change. Reopen the dashboard in a supported browser. Keep the session link private. These checks protect the browser flow and cannot establish the identity of arbitrary local programs.
- **Windows tray and Setup** · Use the tray submenu for disruptive actions. Permanent data deletion has its own review page inside Uninstall. Cancel returns to the choices. Normal uninstall keeps settings and statistics.
- **External confirmations** · Windows retains one default-No prompt for protected embedded or plugin changes when the host lacks confirmation forms. Use the private browser dashboard on other platforms or for a long review. Launching a downloaded installer from the browser or a host without forms retains a separate native check because web requests cannot safely authorize running an unsigned program. Compatible hosts handle that review after verification. Review the version, signature status and SHA-256. Opening Setup and applying changes in the wizard are separate decisions.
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

Both Local-First and Maximum Savings support `local_read` for direct, read-only work without a shell. Pass exact requirements and up to six relative source files together. Use a range such as `module.py#L10-L40` for a large file. A successful answer still needs review. The bridge never retries edits. Smart Hybrid and explicit Cloud First fallback also support bounded reads. Cloud Only blocks local inference.

The configured timeout now applies to direct work. Generation reserves prompt space and caps output including reasoning at 2,048 tokens on Low or 4,096 on Medium and High, subject to remaining context. A length-limited empty answer may use the configured read-only correction allowance. The recent quality signal uses up to 24 matching events over seven days. It excludes timeouts, unreviewed operational failures and missing feedback. Older statistics remain stored. A routine success needs no extra model turn to record acceptance.

## Install, update and recover

1. Use the same Windows account as Codex with Python 3.11+ including pythonw, Codex CLI and Ollama. Finish ongoing work. Back up your Codex home privately, keep the previous installer, exit the tray and close Codex normally.
2. Open **Start → Codex Local Accelerator → Maintenance** and check for updates. Existing 2.5.0 installations can discover 2.5.1 on the stable channel. Download and review the verified package. Unsigned updates require manual approval. For manual installation, download Setup and SHA256SUMS.txt from the release. Compare `Get-FileHash -Algorithm SHA256 .\CodexLocalAccelerator-Setup-2.5.1-x64.exe` with its exact entry. Stop on mismatch. The checksum verifies file integrity. It cannot authenticate the publisher. Keep Windows protections enabled.
3. Choose **Update Now** or run the verified installer. Retain the current settings. Restart Codex and open a fresh conversation. Confirm the plugin and bridge report 2.5.1. If an old client cached its catalogue, exit all Codex instances normally, run Setup with `/repair` and reopen. Keep unrelated plugin caches intact.
4. For rollback to a previous unified installation, finish jobs and close the tray, dashboard and Codex. Run the installed 2.5.1 `Maintenance.exe /previous`. Reopen Codex and check settings, grants and statistics. Standard uninstall keeps settings and statistics. Setup and Uninstall use the same binary under different filenames. Keep their original names.
5. The plugin package requires the matching installed bridge. The portable ZIP contains the distribution sources. For Linux, extract the archive to a trusted location, install Python 3.11+ with a `python` command, Codex CLI and Ollama, then run `sh install-unified.sh`. Update with the verified Linux archive. Use `python unified.py repair` or `python unified.py uninstall` for maintenance.

## Reading reports

A completed worker call is separate from the human or primary review of its answer. A returned answer can later be rejected or corrected. The report separates successful calls, failures, timeouts, cancellations, access denials and other outcomes needing review. It shows review decisions separately.

The existing [Codex hooks](https://developers.openai.com/codex/hooks) collect observed counters. For an MCP error the bridge can also match [Codex request metadata](https://github.com/openai/codex/blob/main/codex-rs/core/src/mcp_tool_call.rs) to an already open report. Duplicate hook delivery is ignored. No additional inference, service or database is required. Only numeric data, flags and hashed correlation keys are retained for these reports.

Counts cover observed events. A host refusal before dispatch, a missing identifier or a cancelled session can leave information unavailable. No event is attributed by timing alone. Unknown token totals are not estimated. Existing reports cannot be reconstructed retroactively. Check a normal coding turn and a conversation-only turn in Statistics after reviewing the hooks. Notice visibility depends on the client.

Feature development is frozen after 2.5.0. Maintenance is limited to demonstrated inefficiencies, bug fixes and real-world usage statistics.
