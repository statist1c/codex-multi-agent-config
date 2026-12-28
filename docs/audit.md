# Windows port audit

Both main branches resolved to 5ccb2290d4350e708105ade205848d896bc63840.
Credit to [impacte-tech](https://github.com/impacte-tech/codex-multi-agent-config)
for the delegation design, original policies, roles, installer and bridge.
The upstream README declares MIT. The tree contained no separate license file.

| Reviewed input | Finding and port decision |
| --- | --- |
| install.sh, config-snippet.toml | Bash, grep, cp, curl, a fixed Unix interpreter and unescaped paths. Only config was backed up. Replace copying with one cross-platform transaction and PowerShell/Bash entry points. |
| AGENTS.md, AGENTS.hybrid.md | A single Gemma tag and parallel fan-out contradict a one-worker laptop. Keep max and cloud-first policies, add smart, keep policy separate from the user's text. |
| agents/default.toml, explorer.toml, worker.toml | Existing names can collide. Preserve user roles. Ship upstream templates as optional hybrid roles. The installed model catalog included gpt-5.6-terra and gpt-5.6-sol. Availability varies. |
| README.md | Model tags disagree with bridge defaults. Linux sandbox escape advice, provider claims and assumed quota savings should not be carried forward. |
| mcp/ollama_bridge.py | Synchronous stdin loop prevents cancellation. The worker inherits secrets, accepts arbitrary directories, endpoints and unrestricted sandbox, defaults to writes, exposes prompt in argv and returns stderr. No process-tree control, concurrency bounds, provider locality proof or durable metrics. Preserve the two original tool names and isolated headless execution. |

## Compatibility evidence

Desktop CLI 0.180.0-alpha.5.1 on Windows 11 advertised exec, --oss,
--local-provider, --sandbox, --json, --ephemeral and stdin via a dash.
The existing selection and model catalog included gpt-6.3-astra. No global
provider, login or model change is needed. A disposable CODEX_HOME with
model_provider="ollama" and CODEX_OSS_BASE_URL pointing at a mock server
sent POST /v1/responses with model gpt-oss:20b. Keep this explicit built-in
provider path to avoid interactive selection and implicit model pulls.
Recheck with the integration test on other CLI builds. This is not a GPU test.

Reviewed [Codex configuration](https://developers.openai.com/codex/config-advanced/),
[Windows sandbox](https://learn.chatgpt.com/docs/windows/windows-sandbox),
[MCP discovery](https://modelcontextprotocol.io/specification/2026-07-28/server/discover),
[stdio cancellation](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/cancellation),
[Ollama Windows](https://docs.ollama.com/windows),
[context and residency](https://docs.ollama.com/faq),
[generate metrics](https://docs.ollama.com/api/generate) and
[GPT-OSS 20B](https://ollama.com/library/gpt-oss:20b).

## Smart Hybrid 2.0 review

Audited the Windows port at `d3b2857` before editing the separate
`smart-hybrid-v2` branch. The baseline local suite ran 29 tests with four
optional cases skipped. Existing provider pinning, filtered subprocess
environment, Windows job object, Linux process group and backup transaction
remain in use. No new model provider, orchestrator or package is required.

| Area | Finding and change |
| --- | --- |
| Worker and local client | Fixed low effort and an independent CLI context could conceal an undersized server. Validate effort against Ollama metadata where available. Coordinate with serving capacity, check post-run allocation and expose compaction warnings. Never derive context pressure from cumulative token totals. |
| Scheduling | Preserve one slot by default. Allocation changes reserve remaining slots. Refuse under 1,536 MiB available RAM, growth under 768 MiB available VRAM or clearly oversized cold loads given known combined memory. Heuristics cannot guarantee fit. Other installations, apps and server users do not share these locks. |
| Installer and runtime | Previous single-root settings upgrade through the same hashed transaction. Approval is per disjoint canonical local directory. Reject symlinks, junctions and Codex home overlap. Require an absolute cwd across roots and re-read settings under the task lease. |
| MCP and verification | Existing six tools remain available. The optional seventh tool uses fixed operations. Git and unittest use the native Codex read-only sandbox. Ordinary parsing uses bounded regular files directly. The filesystem is assumed trusted and stable during access. Path validation cannot prevent malicious concurrent replacement. |
| Evidence and escalation | Previously a report could count as success with no checks. Now distinguish named checks, review, partial output and failed correction. Never retry writes. A recommendation to escalate makes no remote request. |
| Statistics | Preserve existing SQLite events. Separate category checks from actual scored benchmark answers and explicit handoff counts. Timing and local tokens are independent of subscription usage. |

### Why keep the CLI ephemeral?

[Codex non-interactive execution](https://developers.openai.com/codex/noninteractive/)
supports resume. On this build `codex exec resume --help` does not expose
the same explicit sandbox and working-directory controls as a fresh launch.
Persisting full transcripts also retains paths, commands and tool output.
[Ollama Responses compatibility](https://docs.ollama.com/api/openai-compatibility)
does not provide stateful Responses continuation or a per-request context
size. Use fresh workers and an opt-in bounded local report cache instead.
File and Git fingerprints include the index, refs and project configuration.
A named report can be stale for dependencies outside the tree or after a
model is replaced under the same tag. Keep the cache disabled for sensitive
projects and use fresh independent checks.

A live experiment also showed that an [Ollama generate](https://docs.ollama.com/api/generate)
preload alone cannot force a larger window on the Responses route. Prefer an
explicit server setting and reject known oversize requests. The
[hardware report](windows-validation.md#smart-hybrid-20) records the failed
trial and retest. Silent truncation remains possible on older backends.

## Smart Hybrid 2.1 release audit

Starting revision `fa3b876` matched the latest development branch. Main was
`d3b2857`. The upstream revision still declares MIT in its README without a
separate license file. The distribution includes the standard MIT terms,
original project credit and fork attribution. No Codex binaries, Ollama
weights, third-party SDKs or credentials are bundled.

| Finding | Resolution and residual limits |
| --- | --- |
| Git whitespace checks could miss new files and pre-existing changes | Compare bounded file snapshots against a temporary proposal, plus sandboxed [Git porcelain](https://git-scm.com/docs/git-status) and index flags. Protect dirty files and reject unexpected scope. Stage outside the source tree. No Git reset or cleanup commands. |
| Paths and process limits | Reject linked and special paths, hard-linked source files, oversized inspections and restricted cwd components. Bound subprocess output and keep process groups/job objects. External actors can race path checks. Only use trusted code and avoid concurrent external edits. |
| Response quality | Separate syntax, exact text, tests and Git evidence. A failed shell command withholds publication. Requested Python syntax must pass on the proposed file first. Evidence pages are short lived. Repeated read-only correction is bounded. |
| Sandbox drift | This CLI expects `:workspace` for the sandbox command and `workspace-write` for exec. Include managed configuration for checks. [Explicit MXC](https://learn.chatgpt.com/docs/windows/windows-sandbox) avoids stale legacy account state on supported Windows systems. Keep automatic retries away from failed legacy setup. |
| Profiles | Pin argv and root-scoped approvals. No input shell strings. Fixed offline flags where available. Builds use isolated copies and sandbox policy. Project scripts themselves can execute arbitrary code within the sandbox. Never treat a profile as safe on untrusted input. |
| Cache correctness | Tie reuse to model digest, metadata, CLI version, bridge source, root identity, settings and file hashes. Missing identity disables reuse. Clear by project or globally. Cached reports remain sensitive. |
| Telemetry | Keep paths and task content out of statistics. Count deterministic operations separately from model requests. CLI summaries rely on available signals, not every file read or compaction is observable. |
| Upgrade | Preserve original authentication and model settings, user blocks, profile grants, history and rollback manifests. Rehearse upgrades from legacy files with new modules absent. Use the new installer for rollback. |

Tests separate noninteractive approval denial from direct MCP success. No
automatic approval override is installed. See the [Codex MCP settings](https://developers.openai.com/codex/mcp/)
and [local measurement procedure](windows-validation.md#smart-hybrid-21).
