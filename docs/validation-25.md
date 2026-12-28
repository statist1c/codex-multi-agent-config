# 2.5.0 candidate validation

## Routing and approval

2.0 preferred a bounded worker and left verification to the primary session. 2.1 added planning and explicit routing decisions. 2.3.1 checked project status, then exposed advice, tuning and feedback. 2.4 shortened this and introduced no-shell inference, but both delegation and exact inspection still shared host tool names with executable actions. The prior [2.4 measurements](validation-24.md) show approval losses and primary shell selection even with process approvals. Historical attempts cannot establish a regression without matched ordinary prompts.

The candidate adds local_read. This fixed interface has no edit, executable profile, command, session or sandbox fallback. Use operation for literal search and aggregates. For inference give task and up to six relative text files, optionally file.py#L20-L45. Selected evidence stays within 32 KiB and source files within 1 MiB per range. The context check counts UTF-8 bytes conservatively. Omitted sources mean a self-contained request. Explicit sandbox exploration and edits use delegate_ollama_agent. No proposal shortcut was enabled because safe publication still needs staging and verification. The local worker uses loopback Ollama or isolated Codex with the Ollama provider.

**Host configuration** · Open a fresh chat after installing or enabling managed routing. Review the server identity in the Codex permission dialog and use a remembered choice only if offered. For a separately configured CLI server named ollama_bridge the owner can set these [per-tool overrides](https://learn.chatgpt.com/docs/extend/mcp) in their existing user configuration if allowed by policy. Do not register a second server alongside the plugin. Plugin-specific Desktop support is unverified. Only opt in if local reads, local inference (including on-demand loading), and feedback records are wanted.

```toml
[mcp_servers.ollama_bridge.tools.get_accelerator_status]
approval_mode = "approve"
[mcp_servers.ollama_bridge.tools.local_read]
approval_mode = "approve"
[mcp_servers.ollama_bridge.tools.record_local_outcome]
approval_mode = "approve"
```

Leave broader tool approvals separate. No override was applied. A disabled project, missing registration or unavailable inference can be diagnosed via status. If the policy or schema is stale, reopen Codex and start a fresh chat. No bridge attempt can mean host refusal or no selection. Check the client event before assigning a cause. Failed worker, failed verification, rejected review and unknown outcome are distinct. Isolated runs use separate databases.

**Isolated Windows results** · Same ten short 2.4 fixtures and exact targets, zero corrections, warm 32K GPT-OSS-20B. Local-First 9/10 in 7.872 s, Auto 9/10 in 7.425 s, 1,432 input and 604 generated tokens each. Coordination totals 1.395 and 1.538 s. Both retained a redundant conditional. No cold-start comparison or superiority claim. Ollama reported 12,763,078,327 bytes in VRAM, equal to total model size.

One ordinary Bulgarian release-note request with the bundled CLI, selected Astra model, low test effort, read-only synthetic repo and only the three narrow tools exposed. No approval overrides. Status and local_read succeeded. Database confirms GPU translation, 482 input and 246 output tokens in 3.192 s. Four correct final bullets. The primary also used four exec calls. Outcome recording failed with interactive approval unavailable in exec mode. 20.14 s total, 55,798 cloud input including 51,422 cached, 349 output. No primary-only rerun, quota delta or reliable savings estimate. One selection does not establish reliability or Desktop behavior.

## Discovery

The installed CLI schema offers project/list and thread/list with useStateDbOnly, interactive sources, all providers and explicit archive selection. No pin flag. The list envelope can contain unused previews. Only directory and recency are extracted. No thread/read, transcript search or private database access. The Desktop connector independently exposes pinned items for this validation. That connector is unavailable inside the distributed bridge.

Snapshot · two formal local roots, 30 active thread rows, 26 distinct active folders, four duplicate references and 25 outside formal projects. Zero archived. 27 distinct combined folders versus three via 2.4. The defect was missing thread coverage. The old page limits were not reached. All 15 local pinned conversations mapped to 12 matching folders outside formal projects. Three pinned ChatGPT items had no cwd. Both local project roots and all three local recent rows matched. Two remote-host Unix paths are outside local Windows scope. These counts can change.

Settings controls per-list timeouts, inventory and row caps and archive opt-in. The server stops after 100 pages and surfaces truncation, nonadvancing cursors or errors. Last successful folders serve as fallback. Refresh Projects retries host discovery. Physical aliases merge for display. Authorization still requires the canonical folder. A missing or replaced registered folder remains unavailable. Discovery does not grant access.

Review Legacy Configuration found a Smart override and 12 manual approvals without matching evidence on one project. To migrate, open Permissions and overrides, choose Use global default, Apply Recommended Profiles, inspect the selections, then Save Project. The review did not modify any grant. The accelerator repo retained Auto with unittest.
