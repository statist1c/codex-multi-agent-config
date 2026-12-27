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
