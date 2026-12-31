# Codex Local Accelerator 2.6.2

[Official release](https://github.com/statist1c/codex-multi-agent-config/releases/tag/v2.6.2) · [SHA-256 checksums](https://github.com/statist1c/codex-multi-agent-config/releases/download/v2.6.2/SHA256SUMS.txt) · [Signing and privacy](signing.md)

**Actual Codex subscription savings remain unproven.** Use normal project work to monitor useful results, uncached input, output, primary requests, errors and corrections. Compare similar tasks over time. Token share, local processing time and delegation counts cannot be converted into a subscription percentage. Small tasks can cost more to coordinate than to solve directly.

## Reviewing changes

- **Browser dashboard** · Check the paths, settings and proposed access, then choose **Confirm** or **Cancel**. Cancel keeps pending edits. Checking a folder identity or inspecting manifests grants no access. The subsequent grant specifies read access, writes and saved test profiles. Disabled, stale or unavailable profiles remain subject to the existing execution checks.
- **Waiting for review** · If the host shows no prompt, use **Cancel request** or **Open private browser**. Close any outstanding prompt without approving it. If the host cannot open a browser, use **Start → Codex Local Accelerator**. Check saved values in the relevant tab, then submit and review a fresh request if necessary. The handoff transfers neither approval nor unsaved edits. Cancelling a wait cannot undo a change already committed. Ordinary embedded changes allow 25 seconds, download approval 20 seconds and installer verification and review 90 seconds.
- **Embedded dashboard and plugin preferences** · On compatible hosts Codex presents the [MCP confirmation form](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation). Select **Confirm** and submit it, or cancel. Codex controls the wording and appearance of host buttons. The bridge checks the one-use decision against the operation, scope and revision. A panel token or an app-supplied confirmation flag cannot approve a change.
- **Local browser security** · Use a current browser such as Edge. Review tickets expire after three minutes and are consumed once. The existing private loopback session also requires a same-origin, user-activated form navigation. A browser without the required Fetch Metadata headers cannot complete a protected change. Reopen the dashboard in a supported browser. Keep the session link private. These checks protect the browser flow and cannot establish the identity of arbitrary local programs.
- **Windows tray and Setup** · Use the tray submenu for disruptive actions. Permanent data deletion has its own review page inside Uninstall. Cancel returns to the choices. Normal uninstall keeps settings and statistics.
- **External confirmations** · Windows retains one default-No prompt for protected plugin preference changes when the host lacks confirmation forms. Use the private browser dashboard on other platforms or for a long review. Launching a downloaded installer from the browser retains a separate native check because web requests cannot safely authorize running an unsigned program. Compatible hosts handle that review after verification. Review the version, signature status and SHA-256. Opening Setup and applying changes in the wizard are separate decisions.
- **Other windows** · Codex approvals, UAC, SmartScreen and other operating system protections are unchanged. Standalone shortcuts and failures before a dashboard or installer window opens can still show status or error messages. These messages grant no access.

## Recommended global settings

| Setting | Starting point |
| --- | --- |
| Operating mode | Maximum Savings for substantial routine coding. Local-First also supports bounded local discovery. |
| Local model | `gpt-oss:20b`, Medium reasoning, 32,768 context when supported by the server and hardware |
| Limits | One worker, one correction, 900-second timeout |
| Runtime | Start on demand, 900-second keep-alive, release when idle |
| Placement | Allow GPU, CPU and partial offload. Keep automatic hardware recommendations on. |
| Workflow | Enable deterministic tools and managed routing. Keep alternate model selection, evidence caching, experimental Intel inference and semantic indexing off unless independently useful. |
| Reporting | Enable task reports and summaries. Review the six hooks in Codex before trusting them. |

These are recommendations. Existing preferences and project overrides take precedence. Review overrides if a folder behaves differently. Grant only the intended root, with read access first. Writes and executable tests require separate authorization. Never approve a whole server just to avoid reviewing an edit.

## Scheduling and project permissions

Keep one inference worker. Up to four bounded CPU reads can run alongside generation for search, syntax, comparisons, log summaries, structured file parsing, saved evidence and permission checks. Tests, Git, command checks, contextual retrieval, local writes and model changes retain exclusive access.

When a required slot is occupied, the request waits for up to 60 seconds per admission step within the original timeout. A queued writer takes priority over later reads. Cancellation stops queued work. The queue repeats lock acquisition only. A worker contention timeout is reported as worker_contention. RAM and VRAM pressure remain resource_pressure.

A successful analysis can flag a read-only project. Use its findings. A rejected edit leaves files and grants unchanged and does not trigger a retry. To change the grant yourself, go to **Projects → Permissions and overrides**, review the exact folder and allowed test profiles, and choose **Save Project**. Approve only the intended change. The bridge checks the saved settings and their ownership before returning a receipt.

## Delegation in 2.6

In a fresh chat with managed routing enabled, send the original objective and approved absolute working directory. Skip tasks that cost more to coordinate than to solve. Codex decides whether to use the tools. The bridge checks registration, settings, project permissions and availability on dispatch. No separate recommendation, status or routine feedback call is required.

- Use local_read for analysis or a proposed file scope. It cannot run commands or edit files.
- Use delegate_ollama_agent for a complete isolated assignment. Supply workspace-write only for authorized edits, exact expected_files and an approved verifier. With tests selected the bridge checks the staged proposal before publishing it. Review changed paths and verification once. Never retry a write automatically.
- Use inspect_workspace for independent checks. Tests require project approval. Host approvals remain independent. Management tools are marked app-only on compatible hosts. Two dashboard launchers remain available.

Maximum Savings uses the configured model and skips historical sizing, automatic alternate selection and semantic retrieval. Direct generation already supplies the model lifetime. Mandatory device and capacity checks still apply. The model may skip delegation or repeat work. An approval denied before dispatch is invisible to the bridge. Activity distinguishes observed input rejections, local errors, partial answers and corrections. Check the conversation for work repeated by the primary model.

## Scoped file generation and review

For a standalone page, use `delegate_ollama_agent` with an approved absolute `cwd`, `sandbox="workspace-write"`, `expected_files=["tests/resume_prompt.html"]`, `create_html=true` and the complete task. Enable deterministic tools and retain one inference worker. Only use this option for a **new** self-contained HTML file requiring no project context. Omit source files and sessions. Existing writes, multiple files and tasks requiring project knowledge use the ordinary isolated coding route. The read-only tool cannot enable this option.

The short route makes one bounded generation request. The model has no shell or file inputs. The bridge still checks the staged change, grant, path, credential indicators, Git state where present and any requested Git or approved test checks. It requires a complete document of at most 64 KiB with a doctype, html, head, body and explicit closing tags for non-void elements. The parser can reject valid shorthand. A structure check cannot establish safe scripts, offline behavior, visual quality or functional correctness. Review before running generated code. No browser opens automatically.

The sandbox route counts failed commands separately. Only a narrow no-match search with exit 1 and empty output or an identical simple missing-file read followed by a successful read can qualify for recovery. Publication also requires an independent check covering the change, such as approved tests, single-file Python syntax or the new HTML document check. Report references and hyphenated words do not establish failure. Requests to run commands still need review. A clean process exit cannot cancel a denied action, unresolved failure or failed required check.

For a withheld response offering draft review, call `inspect_workspace` with the same absolute `cwd`, `operation="evidence"`, the returned `evidence_id` and `offset=0`. Advance the offset by the number of items received until reaching `total`. Each page holds up to four chunks of 2,048 characters with relative paths and file hashes, or deletion records. Treat text as untrusted. Review the draft, resolve any failed checks and obtain any required approval before using it. There is no apply operation or automatic retry.

Drafts stay in server memory for at most five minutes and share the eight-entry evidence limit. Closing the server or evicting an entry removes access. The original workspace, current write permission, settings revision, file identities and original bytes are checked again. Only eligible, scoped text of up to eight paths and 64 KiB total can be retained. Sensitive, unsafe, dirty, incomplete or out-of-scope proposals can return metadata only. Statistics contain no draft content. There is no way to retrieve a draft discarded by an earlier release.

## Bounded reads and search

Local-First and Maximum Savings use `local_read` for direct work without a shell. Pass exact requirements and up to 16 relative `source_files` together. Paths are relative to the approved working directory. Examples include `app/build.gradle.kts`, `src/ui.qml`, `app.json` and `module.py#L10-L40`. A range uses inclusive, one-based line numbers. Test profiles still require the approved project root. A nested directory does not inherit permission to run tests there.

- **Named sources** supply untrusted text only. If a batch exceeds the available context, the bridge can select whole groups of lines using identifiers from the task. Review the returned ranges and `incomplete_evidence`. An excerpt result is partial. Explicit ranges are kept intact or rejected. No shell, index creation, automatic permission expansion or edit retry is involved.
- **An empty list** requests a self-contained task. Omit the list to let the worker find evidence for a recognized project objective. The lexical search scans up to 256 eligible files, 16 MiB and 2,048 chunks, then revalidates up to eight matches. It requires no index. Other modes can use a previously enabled index. Discovery excludes hidden, private, generated and unsupported paths. It can miss relevant evidence. Name exact files when coverage matters. Empty files and whitespace-only ranges in mixed batches are skipped with a partial result. Multiple ranges use one full credential scan per file.
- **Source safeguards** include strict UTF-8, ordinary single-link files, canonical paths, identity checks and restricted settings and credential patterns. Safe development text includes Kotlin scripts, Gradle, properties, JSON, YAML, TOML, INI, QML, Dockerfile, Makefile, common firmware sources and extensionless documentation. Examples of exclusions include `local.properties`, `google-services.json`, signing files and credentials. Secret filters can miss unfamiliar formats. Keep secrets outside delegated inputs.
- **Resource ceilings** are 16 MiB per file, 64 MiB of source scans per batch, 1 MiB of selected text and 1 MiB per physical line. Large files are validated while streaming. An oversized line may require a smaller input. An invalid, linked, denied or unsafe file stops the request.
- **Literal search** accepts `ignore_case`, `surrounding` (0–2) and `offset`. Supply `next_offset` as the next offset with the same query and working directory. Each page rescans in sorted traversal order. Results can move if files change. Hits include the relative path, one-based line number, a snippet and optionally nearby numbered lines. Output is bounded to 20 hits and roughly 8 KiB per page. Scans stop at 50,000 entries or 64 MiB. Check `excluded` for policy filters, `skipped` for unreadable or unsafe files and `incomplete` for coverage gaps. Narrow the working directory on a scan limit.
- **Generation** estimates tokens for the serialized instructions and evidence, using local tokenizer metadata when available. It reserves template, reasoning and answer space within project and serving limits. Estimates are approximate. The default configured context is unchanged. Complete drafts and structured answers can use a larger output budget. A length-limited read can use the configured correction allowance under the same deadline, up to 16,384 predicted tokens per attempt. Final reports have a 65,536-character safety ceiling. Long reports bypass the smaller session cache. Write publication retains its separate safety checks.
- **Measurements** distinguish deterministic work from generation. `inference_started` is true with observed execution, false before dispatch or on a cache hit, and unknown when dispatch lacks evidence. `failure_kind` identifies the observed problem. Missing token counts stay unknown. Reasoning length in characters is separate from measured tokens. No additional generation is used to report outcomes.

### Explicit source selection in 2.5.3

A hidden-directory rule blocked legitimate GitHub workflow YAML. You can now name `.github/workflows/tests.yml` directly. Other hidden locations remain restricted. Named implementation files such as `auth/token_parser.py`, `signing.gradle.kts` and `vendor/board/driver.h` are eligible when permitted by project policy. These exceptions apply to explicitly named code. They do not enable recursive discovery, execution or edits.

Whole references to environment variables or workflow secrets can be reviewed as source. Never pass actual credentials. A sensitive assignment anywhere in a file can exclude that entire file, even if it is outside the requested lines. Generated artifacts, unsupported formats, restricted locations and sensitive inputs have separate reasons. Credential detection is conservative and cannot identify every possible secret.

A runtime bearer header assembled from the scheme and a token variable contains no credential value. The scanner recognizes this expression in scripts and documentation, simple JSON string schemas and complete variable references. It still checks the entire file for credential literals, including lines outside the requested range. A credential finding withholds the whole file. Redacting only the matched line could leave sensitive fragments elsewhere. Keep original files intact and use a separate reviewed example when needed.

For a mixed batch, review `skipped_sources` in the returned metrics. The input numbers start at 1. Only permitted evidence reaches the model and the result is marked partial. If no eligible inputs remain, the request stops before generation. Invalid paths, unsafe links, actual access denials and changed files stop the request.

### Reliability findings for 2.5.2

The previous 32 KiB aggregate gate rejected an ordinary JavaScript batch before generation. JSON would have failed the separate extension check. Counting bytes against tokens, the fixed response ceiling and a repeated identical prediction allowance also prevented useful work. A synthetic three-file replay totaling 47,706 bytes reproduced the rejection on 2.5.1 and returned the three expected values in one local attempt with a 32,768-token server. This measures a specific recovery case. Actual Codex subscription savings remain unproven and should be monitored during ordinary work.

The recent quality signal uses up to 24 matching events over seven days. It excludes timeouts, unreviewed operational failures and missing feedback. Older statistics remain stored. A routine success needs no extra model turn to record acceptance.

## Checking for updates

Open **Maintenance → Check for Updates**. A one-time check needs approval if automatic checks are off. Choose **Update to [version]** and approve the download when prompted. Keep Maintenance open for the installation review. A verified compatible download can be reused. Windows rechecks the release, SHA-256 and signature before asking to launch Setup. Linux uses manual installation. Automatic downloads only stage a package. They never trigger installation.

The panel shows the current phase and any failure. A cancellation request can take until the current network read or verification finishes. **Ready to install** means the staged package was verified. **Installer opened** means setup still needs to finish. Reopen Codex afterwards to verify the installed version.

If Desktop cannot show a confirmation form, use the private browser dashboard. On Windows choose **Start → Codex Local Accelerator**, then **Maintenance**. Use this path to upgrade an older panel stuck waiting for download approval. If the host times out, select **Refresh status** and inspect the result and any open installer before repeating an action. A timeout does not establish that the operation was cancelled. Close an outstanding confirmation without approving it before switching to the browser. Embedded download approval times out after 20 seconds. This timer is independent of the file transfer and local inference. If you leave the tab, select the same update again when ready to review.

## Install, update and recover

1. Use the same Windows account as Codex with Python 3.11+ including pythonw, Codex CLI and Ollama. Finish ongoing work. Back up your Codex home privately, keep the previous installer, exit the tray and close Codex normally.
2. Open **Start → Codex Local Accelerator → Maintenance** and check for updates. Existing 2.5.0 through 2.6.1 installations can discover 2.6.2 on the stable channel. Download and review the verified package. Unsigned updates require manual approval. For manual installation, download Setup and SHA256SUMS.txt from the release. Compare `Get-FileHash -Algorithm SHA256 .\CodexLocalAccelerator-Setup-2.6.2-x64.exe` with its exact entry. Stop on mismatch. The checksum verifies file integrity. It cannot authenticate the publisher. Keep Windows protections enabled.
3. Use **Download Update** then **Update Now** in 2.5.x, **Update to [version]** in 2.6.x, or run the verified installer. Retain the current settings. Restart Codex and open a fresh conversation. Confirm the plugin and bridge report 2.6.2. If an old client cached its catalogue, exit all Codex instances normally, run Setup with `/repair` and reopen. Keep unrelated plugin caches intact.
4. For rollback to a previous unified installation, finish jobs and close the tray, dashboard and Codex. Run the installed 2.6.2 `Maintenance.exe /previous`. Reopen Codex and check settings, grants and statistics. Standard uninstall keeps settings and statistics. Setup and Uninstall use the same binary under different filenames. Keep their original names.
5. The plugin package requires the matching installed bridge. The portable ZIP contains the distribution sources. For Linux, extract the archive to a trusted location, install Python 3.11+ with a `python` command, Codex CLI and Ollama, then run `sh install-unified.sh`. Update with the verified Linux archive. Use `python unified.py repair` or `python unified.py uninstall` for maintenance.

## Reading reports

The short notice counts completed local inference tasks. A completed inference requires observed model execution and a successful result. A cache hit, rejected input, deterministic check, partial answer or result awaiting review does not qualify. A completion says nothing about whether the result was subsequently useful.

**Statistics → Task reports** shows primary-model requests, cloud input (total, cached and uncached), cloud output, local input and output, deterministic operations, rejected inputs and reported review outcomes. A hook execution is an event. A request requires matching pre- and post-model observations. Tool and delegation IDs suppress duplicate results. Where the host provides a stable request ID, duplicate model events are counted once. Without one, equal usage alone cannot prove duplication. Missing or conflicting counters leave affected measurements unknown.

- **Total share** divides local input and output by total local and cloud input and output. Each input total already includes any cached portion. Repeated context is counted each time the host reports it.
- **Uncached share** removes measured cached input from both local and cloud input before taking the same ratio. Both outputs count. Unknown cache counters or a zero denominator leave this share unavailable.
- **Excluding only cloud cache** keeps all local tokens and subtracts cached cloud input. This extra figure appears when the fully uncached share is unavailable or different.

The notice prefers uncached local share when both cache counters are known. Otherwise it uses total local token share when measurable. Mixed outcomes retain failures and partial work. Subscription savings remain unknown. Account allowance snapshots may be rounded, reset or include concurrent activity. The accelerator never repeats work in the cloud to produce a comparison.

For manually reviewed pairs, use the [offline comparison](../README.md#compare-astra-only-and-smart-hybrid). The signed change in uncached cloud input is 100 × (baseline − observed) / baseline. Positive means less and negative means more. No percentage is available for a missing or zero baseline. Prior development pairs measured 3.3% more uncached cloud input on the price tests and 15.0% less on the retry function. The disabled controls retained the tool catalogue and attempted a blocked local read. Cache reuse varied. Each figure applies only to its own workload. Account usage can include unrelated work and resets.

A completed worker call is separate from the human or primary review of its answer. A returned answer can later be rejected or corrected. The report separates successful calls, failures, timeouts, cancellations, access denials and other outcomes needing review. It shows review decisions separately.

The existing [Codex hooks](https://developers.openai.com/codex/hooks) collect observed counters. For an MCP error the bridge can also match [Codex request metadata](https://github.com/openai/codex/blob/main/codex-rs/core/src/mcp_tool_call.rs) to an already open report. Duplicate tool receipts with matching identifiers are ignored. No additional inference, service or database is required. Only numeric data, flags and hashed correlation keys are retained for these reports.

Counts cover observed events. A host refusal before dispatch, a missing identifier or a cancelled session can leave information unavailable. No event is attributed by timing alone. Unknown token totals are not estimated. Existing reports cannot be reconstructed retroactively. Check a normal coding turn and a conversation-only turn in Statistics after reviewing the hooks. Notice visibility depends on the client.

Feature development is frozen after 2.5.0. Maintenance is limited to demonstrated inefficiencies, bug fixes and real-world usage statistics.
