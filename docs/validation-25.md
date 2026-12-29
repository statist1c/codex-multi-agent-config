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

## Experimental local context

Enable Local context index on an individual trusted project. Disable it before clearing to prevent recreation. Rebuild runs on demand. A task in local_read with no source_files refreshes an enabled index at the exact root. Pass [] to opt out or use operation=context and a query for verified ranges only. The scanner rechecks eligible files each time, spends at most 16 MiB of accepted source, uses up to 2,048 chunks of 20 lines, skips oversized chunks and embeds changed unique content only. Only names, hashes, model identity and optional vectors persist under ollama-bridge/index-<project>.json. Embeddings can reveal information. Standard uninstall keeps them. Clear before forgetting a project. No continuous background crawler. Exclusion heuristics are fallible. Never enable on confidential trees. Treat returned evidence as untrusted.

Lexical ranking works without dependencies. Hardware offers registration of an existing trusted local bundle with lib/ (isolated NumPy and OpenVINO), model.onnx and vocab.txt. Use only a verified external folder protected from project writes. Inspect dependencies before trusting them. The digest pins those executable libraries on approval, not their provenance. The child uses isolated Python, disabled telemetry and temporary runtime directories. This is process isolation, not a network sandbox for arbitrary native code. Removal forgets the registration and leaves owner-managed files intact. No automatic download. The tested model is the MiniLM revision referenced in [2.4 validation](validation-24.md). Limited English WordPiece tokenizer and 64-token inputs can miss details. Execution requires explicit device permission. Failure returns lexical results with a warning when possible. Keep optional inference off by default.

| Target reported by OpenVINO | Initial refresh and query, seconds | Unchanged refresh and query, seconds |
| --- | ---: | ---: |
| Lexical | 0.292 | 0.048 |
| CPU | 4.346 | 2.997 |
| GPU.0 (Intel graphics) | 7.182 | 5.465 |
| NPU.0 (Intel AI Boost) | 4.680 | 3.954 |

Isolated copy of bridge, tests, docs and installer sources. One pass per device, OpenVINO 2026.5.1. 360 unique chunks, 765,695 bytes for CPU index. Unchanged passes embedded zero source chunks and one query. Repeated integrity checks, process startup and compilation dominate. Keep RTX for generation. No automatic auxiliary scheduling justified.

After rank fusion and file diversity changes, 357 chunks, ten hand-selected questions targeting a single implementation file each. Lexical retrieval hit 5/10 within four excerpts, pure vectors 4/10, hybrid 7/10. CPU vectors reused for this ranking comparison. Mean 6,978 excerpt bytes from 381,360 scanned bytes. Hybrid missed profile checks, session expiry and sandbox test execution. This is a development sample, not a held-out evaluation or proof of task correctness. Exact search remains essential.

## Follow-up validation

Two further ordinary CLI requests used the actual isolated plugin bootstrap with only status and local_read exposed. No permission override was added. Python test generation invoked bounded GPU inference in 9.766 s plus one 14 ms search. The final methods covered zero, negative and large integers in 25.76 s total. Input 55,614 including 43,927 cached, output 337. Log aggregation returned 141 errors, first ID 17, last ID 2397, total 564 ms. The local operation took 2 ms and the turn took 11.72 s. Input 32,765 including 21,535 cached, output 163. Both also used the shell. Across the three trials the narrow tool was selected three times, with two inference tasks. Tool availability was deliberately restricted for the experiment. No full-catalog Desktop reliability claim follows.

With a dedicated disposable server, GPT-OSS-20B returned the correct one-line implementation twice. One launch overlapped the NPU job window. Generation measured 112.77 and 114.90 tokens/s, sampled system RAM 18,388 and 18,578 MiB and VRAM 13,180 MiB in both. The NPU batch finished in 5.297 s including startup. Individual hardware kernels were not traced. This tiny pair does not justify auto-concurrency. A separate MXC workspace-write trial created exactly twice.py, passed syntax verification and returned twice the input. Free GPU memory changed measured use from 13,182 MiB to zero. Reload, Gaming unload, admission refusal, restore and reload passed. The test stopped only its own server.

The managed offline bundle test copied the isolated runtime, encoded a 384-component vector on CPU, removed the copy and preserved the original. A separate four-target comparison on 367 chunks found the expected publication source in all four cases. Full refresh took 0.309 s lexical, 4.238 s CPU, 7.897 s Intel GPU and 4.717 s NPU. No persistent index was overwritten by the comparison.

## Deployment decision

| Check | Result |
| --- | --- |
| Native Windows | 127 passed, two symlink skips on this account. Includes real Codex CLI, local mock inference, MXC and publication fixtures. A nested read-only unittest profile failed with 26 errors or failures. This suite includes installer and worker orchestration that a nested sandbox cannot validate. |
| CI | [Windows and Ubuntu on Python 3.11 and 3.14, packaging](https://github.com/statist1c/codex-multi-agent-config/actions/runs/52415410524) passed at 32d7364. Check the latest PR run for subsequent changes. |
| Windows isolated install | Published 2.4 installer matched the release digest. Upgraded with no Git or codex.exe on the installer process PATH. Repair passed. Direct previous 2.4 /restore failed on new ownership entries. New 2.5 /previous restored the matching bridge and plugin under current file checks, followed by a successful upgrade. Reinstalled after a standard uninstall and verified the retained project, statistics, dummy credentials and unrelated configuration. Verified registry icon and ownership at each version and registry removal after uninstall. |
| Browser | Real Edge in headless mode, nine tabs, project refresh, two activation toggles, one unittest approval and ordinary appearance change. No extra confirmation on toggles or appearance. |
| Tray | All seven ICO groups loaded in System.Drawing. Lock acquired, duplicate launch rejected and exit released the lock. Three actual .lnk files in a redirected fixture referenced the app ICO or Maintenance executable. Visible badge and menu interactions remain unverified. |
| Desktop | Metadata comparison passed. The Windows UI driver exposed neither Codex nor the shell notification area. Isolated CLI registration is insufficient evidence of activation, inline actions or normal Desktop routing. Do not replace the running host's bridge to test this. |
| Remaining hardware | No second real coding model comparison or automatic scheduling proven. No GPU validation on Linux. No thermal stress test or power savings claim. |
| Windows clean installation | Blocked without a clean Windows image. Full wizard, missing dependencies and actual login launch remain open. |
| Linux | Ubuntu CI only. No live Linux installation, inference or desktop lifecycle. |
| Release | Hold stable publication and in-place replacement. Signing skipped. No trusted publisher approval. See [owner checklist](signing.md) and [manual validation](candidate-guide.md). |
