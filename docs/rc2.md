# 2.5.0-rc.2 · Windows preview

[Download and checksums](https://github.com/statist1c/codex-multi-agent-config/releases/tag/v2.5.0-rc.2) · [Operation](candidate-guide.md) · [Earlier validation](validation-25.md)

## Update and recovery

1. Finish work, exit the tray and close Codex normally. Back up your Codex home privately, including settings and statistics. Keep the prior installer. Use the same Windows account, Python 3.11+ with pythonw, Codex CLI and Ollama.
2. Open **Start → Codex Local Accelerator → Maintenance**. Select **Include previews**, save preferences, check for updates and download RC2. Wait for verification. This build is unsigned. Review the release source and compare `Get-FileHash -Algorithm SHA256 .\CodexLocalAccelerator-Setup-2.5.0-rc.2-x64.exe` with SHA256SUMS.txt for a manual download. Stop on mismatch. Keep Windows protections enabled.
3. Choose **Update Now** or run the verified Setup manually. Retain the existing settings. Close the old browser panel. Reopen Codex and start a fresh thread. Confirm RC2 in Plugins and component details, then verify the active bridge has `local_read`. If stale, exit all Codex instances normally, run RC2 Setup with `/repair`, then reopen. Leave unrelated caches and private databases alone.
4. To roll back, close active jobs, tray, panel and Codex. Run the installed RC2 `Maintenance.exe /previous` to restore the previous unified installation. Reopen Codex, check version, grants and statistics. Keep the private backup until satisfied.

## What to check in Desktop

An RC1 installation had current files and a fresh RC1 adapter while an older open session still exposed 2.4 without local_read. A stale tool catalogue can affect routing. Setup checks the selected plugin, cache and handshake. A running client can retain old tools across an upgrade.

- In Plugins open Local Accelerator, check the preferences, change the theme and verify the Windows confirmation and dashboard value. Use **Open Local Accelerator**. Check global and thread entries and try `codex://plugins/codex-local-accelerator@accelerator-installed/app/open_accelerator_dashboard?path=%2Fprojects` in a supporting client. Routes select known tabs only. Access to these [extensions](https://developers.openai.com/plugins/build/extensions) depends on host support for the [specification](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md). Browser and tray remain available. Native integration can be switched off in Settings and takes effect on restart.
- In Projects choose **Review access**. Verify the canonical path, select a suggested nested repository if appropriate and choose **Authorize read-only**. For several folders, select up to 12 separate roots and use **Review selected folders**. Verify the list before confirming. Overlapping scopes are rejected. Check write and test permissions remain off. Pinning never grants access. Display names do not change scope.
- In Models check the server and installed model separately. Use **Load Model** and **Unload Model**. Compare residency and expiration with Ollama. A refresh should leave an unloaded model alone. Active work reflects this accelerator's observed generation.
- Review [plugin hooks](https://developers.openai.com/codex/hooks) in Codex or `/hooks` before trusting them. Numeric reports and notices default on, with separate dashboard controls. Test one ordinary coding prompt with the usual tool catalogue, one conversational prompt with zero local calls and one interrupted turn. Check the end notice and Statistics. Verify an accepted or corrected result. No hook asks a model to produce the report.
- Keep host approvals intact. Where [plugin tool policies](https://learn.chatgpt.com/docs/extend/mcp) are supported, an administrator can review a single tool under `[plugins."codex-local-accelerator@accelerator-installed".mcp_servers.ollama_bridge.tools.local_read]`. An explicit `approval_mode = "approve"` allows that tool without per-call review, including reading authorized source and returning results to chat. Setup does not enable this. Never extend it to writes, execution or the entire server.
- Before stable release, also check interactive Setup in a clean Windows profile, launch at sign-in, visible tray state transitions, exit, recovery and uninstall.

## Reporting limits

The existing bridge handles UserPromptSubmit, PreModelRequest, PostModelRequest, matched PostToolUse, Stop and Interrupt. PostToolUse supplies the result and tool ID. A separate PreToolUse callback would add work without supplying the result. Untrusted hooks do not run. The local database retains up to 150 reports with numeric counters, timestamps, flags and hashed correlation keys. No prompts, tool arguments, source or transcripts are saved for reporting. Statistics shows the latest ten completed entries.

Local token share divides local input plus output by all observed local and host input plus output. Cached host input is included once. Host counts describe the configured Codex provider. Local time share divides one observed delegation duration by elapsed turn time. Missing counts, ambiguous timing across multiple calls or an unknown set of eligible tasks limit the available percentages. An applicable-operation percentage is unavailable. Token share measures neither work quality nor allowance saved.

## Small Windows comparison

One warm-up and 12 samples per path on the same machine, using installed stdio bridges. Median exact JSON read was 10.55 ms on RC1 and 10.80 ms on RC2. Tool listing took 0.09 and 0.11 ms. Model-visible catalogue JSON grew from 7,606 to 7,713 bytes. RC2 settings reads took 1.48 ms. A simulated five-event reporting cycle took 19.25 ms median and 30.26 ms maximum. These exclude host scheduling and UI time.

A single ordinary full-catalogue CLI coding sample on RC2 used one exact read and one GPU inference (8.7 seconds, 174 input and 197 output tokens). Total elapsed was 35.83 seconds with 96,973 host input tokens including 80,170 cached, plus 393 output. RC1's comparable sample took 40.76 seconds with 82,200 input including 64,957 cached, plus 403 output. The host denied noninteractive outcome feedback. These samples used CLI and bridge counters. Hook trust was left untouched. They establish neither a Desktop delegation rate nor an allowance reduction.

Windows native tests passed 137 with two symlink permission skips. Fresh app-server checks on Desktop 26.1218.14179.0 with CLI 0.180.0-alpha.5.1 found the RC2 plugin, 17 tools including local_read, settings capability, app entry metadata and six hooks awaiting trust. Actual Desktop rendering, approved hook delivery and routine Desktop routing remain manual gates.
