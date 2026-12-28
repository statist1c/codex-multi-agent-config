# 2.4.0 validation report

**Release decision · preview.** The product passed real Windows tests in separate Codex homes. Desktop 2.4 interactions, reliable automatic delegation in ordinary chats and a clean Windows wizard run are still open. Keep the existing stable release and recovery assets. [Earlier validation](validation-23.md) used different samples.

## Routing and measured effectiveness

The original upstream policy delegated almost all mechanical I/O. The Windows 2.0 policy kept one worker, specified trust boundaries and recommended local routine work. By 2.3.1 the instructions combined a status call, conditional advice, manual task sizing and optional diagnostics with review and feedback. The original Cloud First behavior prioritizes the primary agent. Its saved value remains `hybrid`. No primary-model or subscription setting was changed for this comparison.

**Why delegation can look worse** · permission failure, the primary agent choosing a local shell, and a worker failing after dispatch are different events. Only the last one is a worker attempt. Adding a routing hint cannot grant host permission. A status call alone establishes no delegation.

Three ordinary prompts were run using the real bundled Codex executable, Astra, a read-only synthetic repository and a process-scoped connection to the isolated 2.4 plugin. The prompts requested log totals, Bulgarian release notes and Python tests, with no mention of MCP. Status succeeded in all three. With default noninteractive approvals, three inspection calls, one delegation and a handoff call failed before the expected records appeared. Primary shell fallback produced usable responses. This is evidence of host friction. The initial client did not retain the precise denial messages.

With explicitly authorized process-only tool approvals, the log aggregate completed in 18 ms. It reported 141 errors and 564 ms across 2,400 rows. The primary session then hit its usage limit before its reply. After reset the other two requests used status and shell commands and finished without selecting model inference. Their reported cloud usage was 44,603 and 43,595 input tokens, including 32,813 and 32,463 cached, plus 256 and 215 output tokens. Host context, tool definitions and other processing contribute to these values. No permissions were persisted. The later exact helper also returns first and last numeric IDs separately from line numbers. [Codex MCP approvals](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) remain a host decision.

### Same ten short tasks on the same laptop

| Explicit MCP worker path | Exact and accepted | Rejected | Total worker seconds | Reported local input / output | Cached input reported | Measured coordination seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sandbox, explicit 8K–32K budgets and low/medium effort | 8 | 2 | 111.208 | 18,160 / 889 | 11,099 | 1.328 |
| Local-First, bounded data, automatic budgets and low effort | 9 | 1 | 16.253 | 1,432 / 604 | unavailable | 2.465 |

These are single sequential passes, each starting with an unloaded model. Elapsed time includes 5.820 and 6.237 seconds of preload respectively. One sandbox timeout lasted 90 seconds and lacked token data. Excluding that task from both passes gives 21.208 versus 15.124 seconds for the other nine. The processing paths, prompts, effort, context and measurement APIs differ. The CLI reports turn usage and the bounded path reports Ollama prompt and generation counters. Coordination is recorded worker time outside generation, preload and verification where available. It increased in this sample. These numbers cannot predict subscription savings.

- Both passed audio log interpretation, an assertion, Kotlin null handling, PowerShell count, changelog correction, JavaScript nullish fallback, test method discovery and test generation.
- The synthetic MGU ownership-change task timed out in the sandbox. Providing just the named text returned the correct changed UID. Both returned an unsimplified conditional for the Python refactor. The exact check caught it. A rejected report was never applied.
- The 20 explicit attempts recorded 17 accepted, three rejected, zero corrected, zero unreviewed and zero linked escalations. No automatic corrections were allowed in this comparison. The isolated database contained four deterministic events before the final aggregate run, including a seeded preservation record. A separate installed-bridge documentation trial gave an inaccurate interpretation of the allowance failure and was rejected. An earlier tooltip draft was accepted.
- The earlier five-task 2.3 sample covered only easy cases. No matched historical production or primary-only baseline exists. Nothing here proves a version-wide regression, a fixed acceptance rate, or actual allowance savings. The new bounded path was tested through explicit MCP requests. Automatic Desktop selection still needs independent validation.

## Hardware and model

Windows 11 build 26300, Core Ultra 9 275HX, 32,189 MiB RAM, RTX 5080 Laptop GPU with 16,303 MiB VRAM, NVIDIA driver 621.47. Ollama 0.40.26 served local GPT-OSS-20B. MXC sandbox, one worker. The server reported 32,768 context and 12,763,078,327 bytes in both size and VRAM fields. This is placement evidence. It does not imply continuous GPU utilization.

The five-case 16K benchmark returned 110.97, 107.30, 120.05, 104.21 and 103.95 generated tokens/s for Android, Python, Windows, MGU and synthetic log aggregation respectively. Only the log calculation failed. Automatic application of the configuration was refused. Prefer exact aggregation for logs. Sampled system peaks reached 18,077 MiB RAM and 12,782 MiB VRAM. These include unrelated processes. An actual retrieval benchmark was cancelled through the activity database. Managed restart, stop, GPU unloading, Gaming and restoring preferences were exercised. An external Ollama listener was left alone.

### Experimental Intel measurements

An isolated OpenVINO 2026.5.1 installation and [MiniLM-L6-v2 ONNX](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41) were used outside the product. The same 64-token input shape, six short English documents and six unambiguous queries were used on every device. Direct vocabulary tokens, masked mean pooling, unit normalization and cosine similarity. Five repeats gave 60 timed inferences per device. The timer excludes tokenization and pooling.

| Confirmed execution target | Compile s | First ms | Median warm ms | p95 ms |
| --- | ---: | ---: | ---: | ---: |
| CPU | 0.164 | 5.43 | 4.29 | 4.86 |
| Intel Graphics GPU.0 | 2.081 | 4.39 | 2.63 | 3.09 |
| Intel AI Boost NPU.0 | 1.524 | 129.06 | 2.31 | 3.42 |

Every device returned all six expected first matches in each repeat. Minimum cosine similarity to the matching CPU vector exceeded 0.99999. A simultaneous launch of the iGPU and NPU probes gave medians of 3.07 and 2.75 ms. Execution overlap was not instrumented. No speedup, energy savings, RTX coexistence or large-repository quality claim follows. Keep RTX for coding. The NPU is a candidate for warm embeddings. Neither Intel device was tested with GPT-OSS. See [OpenVINO device documentation](https://docs.openvino.ai/2026/openvino-workflow/running-inference/inference-devices-and-modes.html).

No project was indexed. Repository retrieval precision, missed files, incremental invalidation and memory overhead remain unknown. No semantic backend, background index, experimental driver or autonomous scheduler ships. Use exact tools and bounded evidence.

## Validation matrix

| Area | Outcome |
| --- | --- |
| Native Windows regression suite | Passed with two symlink skips on this account. Includes real bundled CLI, local mock Responses endpoint and native sandbox checks. See Actions for the Windows and Ubuntu Python matrix. |
| Windows setup and recovery | Passed isolated upgrade using the published 2.3.1 EXE, separate Unicode locations, no Git or codex.exe on the new process PATH, repair, rollback, re-upgrade and uninstall. Verified dummy auth, unrelated config, a read-only project and historical statistics. Older runtime initially rejected Auto. The repeat passed with safe compatibility storage. |
| Installer on a clean Windows image | Blocked. No Windows Sandbox or VM available. No complete interactive wizard, actual sign-in startup or physical shortcut launch verified. Existing dependencies were reused. |
| Plugin and Desktop | Partial. Real plugin CLI registration and adapter handshake, real independent Edge UI and prior 2.3.1 inline display. Desktop 2.4 Plugins screen and inline controls were not exposed to the UI test driver. No forced restart. |
| Projects and approvals | Real CLI project inventory, fallback fixture, read-only registration, on/off without prompts and one confirmation for unittest in Edge. Unknown roots remain untrusted. Device changes, tampered state, stale policy and malicious inputs also have automated tests. |
| Windows tray | Tray process and lifetime lock observed in a disposable install. Visual menu interaction and login launch unverified. |
| Local workload | Passed placement and cancellation checks. Mixed model results above. No large production write benchmark or ordinary-chat acceptance proof. |
| Linux | Automated tests and archive checks. No end-to-end Linux Desktop, model, physical GPU or login test. |
| Update and recovery | Mocked bad checksum, signature, cancellation, ownership and migration checks. Actual Windows package verification and isolated maintenance. Hard power loss, every interrupted install boundary and fully atomic multi-file publication untested. |
| Signing | Unsigned. No authorized certificate, protected signing environment or provider credentials. See [Code signing policy](signing.md). |
| Quota | Actual account windows can be read when available. Consumption includes all account work. Savings unknown. |
