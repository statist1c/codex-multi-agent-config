# Codex Local Accelerator 2.5.0-rc.1

[Start here for installation, refresh behavior and remaining checks](rc1.md).

This is an unsigned development build. Keep the published recovery installer. Do not use the candidate as a stable replacement yet. [Measurements and limitations](validation-25.md) · [Signing](signing.md) · [Published 2.4 instructions](unified.md).

## First use

1. On a disposable Windows x64 profile with Codex Desktop, Python 3.11+ including pythonw and Ollama installed, compare the Setup SHA-256 with the package checksum and independently verify the release source. Keep Windows security checks enabled. Use a separate machine or Windows account for Desktop tests.
2. Run Setup as that user. The wizard checks prerequisites. Review the destination, on-demand server and optional shortcut, tray and login choices. No model is downloaded. Keep your preferred local tool model installed in Ollama. The installer uses the Desktop CLI if it is absent from PATH.
3. Reopen Codex, check Plugins for one enabled Codex Local Accelerator, then open its control panel. The separate browser panel is also available from the launcher. Settings controls the routing policy for new chats. Review host permissions separately using the [narrow tool instructions](validation-25.md#routing-and-approval).
4. Open Projects. Review the canonical directory and applicable tests. Approving a profile permits execution of project code. Leave edits off unless needed. Use the acceleration switch for one project or Bulk select for a group. Review Legacy Configuration is advisory.
5. In Settings choose Auto or Local-First, one worker and a serving budget supported by your hardware. Start a fresh conversation in a trusted folder. Check Activity and Statistics for actual operations and reviewed outcomes.

## How a task runs

The plugin verifies the installed runtime manifest and active registration. The bridge takes a fresh settings snapshot, checks membership and project overrides, and enforces device and resource limits. A narrow local_read operation supports deterministic queries and no-shell generation. Named ranges such as src/app.py#L10-L40 keep large files out of prompts. Use an empty list for self-contained tasks. Omit source files to use enabled automatic context at the project root. With indexing disabled this gives a self-contained request. For sandbox exploration, verified proposals or explicitly scoped edits use delegate_ollama_agent. Checks and executable profiles remain separate. The primary model chooses tools, evaluates evidence and records outcomes when authorized. Never rely on a response or similarity score without verification.

Auto can reuse one explicitly approved resident alternate for direct inference. Opt in under Settings. An unloaded preferred model, fresh complete passing GPU benchmark, matching runtime and digest, sufficient serving capacity and no recent category rejection are required. Manual model and reasoning choices take priority. No background swap or download. GPU-only checks residency. CPU-only coding requires restarting the dedicated managed server with GPU disabled. Turning off inference leaves normal checks available. Gaming pauses local generation and unloads the selected managed model. Restore the prior profile when done.

## Discovery

Opening Projects refreshes the host lists. Filter by source or recent activity. Archive discovery is optional. Thread labels indicate indexed working directories. The standard app-server response does not identify pins. Host list previews are ignored. Support for experimental metadata varies by CLI version. On partial results, check the last successful refresh, limits, timeout and CLI. Observed directories, configuration, cached results and manual registration provide fallbacks. Discovery never migrates permissions to a moved folder. Review a new location separately.

## Optional retrieval

Start with lexical search. In Projects enable the context index for an authorized, non-sensitive folder. The next supported request refreshes it. Rebuild, pause under Hardware, cancel through Activity, or clear after disabling. File names, hashes and optional vectors stay in the managed bridge folder. This location is fixed to keep ownership and link checks in one place. Limits are adjustable. The index is not a backup.

To test embeddings, prepare a trusted offline directory with a Python-compatible isolated lib folder, MiniLM model.onnx and vocab.txt. Use the exact [tested revision](validation-24.md#experimental-intel-measurements). Never select a project directory or unreviewed binaries. Hardware can register external components or install a managed copy. Repair by restoring trusted files and re-verifying registration. For a damaged managed copy, avoid deleting unknown files. Remove registration to revert to lexical search. Remove managed copy deletes only a verified accelerator-owned installation. External bundles remain yours.

Allow the required device, select the embedding target and apply. Benchmarks compares full rebuilds against one question and expected relative file on permitted devices. Monitor or cancel in Activity and refresh results. Inspect device, time, hit and any fallback warning. The experimental encoder is slower on the tested repository. No optional device is enabled by default for embeddings.

## Recovery

- Finish local tasks and exit the tray before maintenance. Repair replaces owned runtime files. Browser Maintenance → Rollback uses the current Maintenance.exe with /previous for a previous unified Windows release. It verifies the retained installer and its manifest, applies changes with ownership checks and tests the previous plugin handshake. Do not run 2.4 Previous.exe directly against a 2.5 home. Direct-bridge migration rollback remains a separate /rollback action.
- Standard uninstall preserves user data and model weights. Purge requires explicit selection. Recovery backups and unknown files are retained. The updater verifies release metadata and checksums. Unsigned updates require user review. Automatic execution remains unavailable.
- Multi-file writes are sequential. A local journal can hold up to 4 MiB of before/after contents for root-level publications. Protect the state directory. After interruption review each listed path in the authenticated browser's Maintenance tab. Resume or roll back only the intended change. A different project identity, stale settings, independent content or mode change blocks recovery. Larger or nested operations may need manual reconciliation. Never overwrite later work from a backup.

## Desktop acceptance test

Use the isolated Desktop profile. Verify Plugins and the inline and browser panels show the candidate version. Check a pinned local folder in Projects before granting read access. Toggle it twice and verify a single permission review when enabling unittest. In separate new chats under Local-First and Auto try ordinary requests such as “Summarize sample.log with error count, first and last IDs and total ms” and “Propose three edge cases for test_example.py.” Compare with the fixture. Verify actual GPU inference for suitable work, reviewed feedback, no unexpected approval and no calls after disabling the project. Verify tray color and actions, no duplicate after restart, Gaming and restore, and update checks. Record tool selection, failures, elapsed time and correctness separately. A visible panel or status alone cannot pass the release gate.
