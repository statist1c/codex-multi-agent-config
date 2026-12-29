# 2.5.0-rc.1 · Setup and acceptance

[Release and checksums](https://github.com/statist1c/codex-multi-agent-config/releases/tag/v2.5.0-rc.1) · [Full operating guide](candidate-guide.md) · [Prior 2.5 evidence](validation-25.md)

## Safe installation

Use a disposable Windows x64 profile or clean VM first. Keep Defender, SmartScreen and host approvals enabled. This candidate is unsigned. No model weights, credentials or OpenVINO runtime are bundled. Use Python 3.11+ with pythonw, Codex Desktop and an existing local Ollama model.

1. For an existing installation, finish all jobs. Exit the tray, stop the panel and close Codex normally. Back up the entire Codex home to a private, access-controlled local location, including the bridge folder, statistics and settings. Protect that backup like your credentials. Keep your prior Setup EXE. Do not remove the working installation.
2. In 2.4 use **Start → Codex Local Accelerator → Maintenance**. Enable **Include previews** then **Save Preferences**. Check for Updates, Refresh, Download Update, then Refresh until verification finishes. The earlier panel needs manual refresh. The RC automatically checks while the panel is open at the configured interval. Signing is unavailable. Verify the release source and digest before approving **Update Now**. The Windows prompt only authorizes opening Setup. You can also download Setup from the linked release.
3. For a manual download compare the output below with the Setup entry in SHA256SUMS.txt. Stop on any mismatch. Run Setup as the same Windows user, retain existing settings and review optional startup choices. Keep **Create Start menu launcher** selected. Close and reopen Codex after maintenance.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\CodexLocalAccelerator-Setup-2.5.0-rc.1-x64.exe
```

4. Verify one enabled plugin and matching bridge and installed component versions. Confirm model, context, projects, grants and statistics. New folders begin untrusted. Keep auxiliary inference off unless testing it separately.

## Dashboard access and refresh

Pin **Codex Local Accelerator** from Start to the taskbar for one-click access without a conversation. It opens an authenticated local dashboard, with the same nine sections and backend as the inline view. Its private browser session expires after 30 minutes. Relaunch from Start instead of bookmarking the URL. The last tab is remembered across launches. The browser has no view of the executing Desktop plugin version. Inline UI can identify its own adapter.

The [documented plugin format](https://developers.openai.com/plugins/build/plugins) and [MCP App UI](https://developers.openai.com/plugins/build/chatgpt-ui) support a tool-associated resource. I found no documented local plugin tile activation callback or persistent custom plugin settings page. The plugin's inline dashboard remains tool-launched. The Start launcher is a separate surface. No host files are patched. Host approval choices remain under Codex control. See [narrow-tool permissions](validation-25.md#routing-and-approval).

Settings → Refresh dashboard controls visible-tab polling. Hidden pages pause until shown. The overview samples Ollama and hardware, Projects refreshes counts and periodically refreshes discovery, and the Hardware tab refreshes memory and GPU counters. Detailed engine sampling remains manual. Settings shows persisted values separately from pending edits. The panel refuses stale writes. Maintenance uses the configured release interval, polls progress during downloads and revalidates the release before manual installation. Dashboard refresh uses local calls without an AI request. A GitHub release check needs network access.

## Routing evidence

One ordinary CLI test asked for three addition edge cases. The bundled CLI inherited user configuration and ordinary tools. A process-only substitution replaced the live 2.4 plugin with the isolated RC bootstrap. No tool allowlist or new approval override was supplied. The trial used low reasoning effort and a read-only sandbox. The first attempt overlapped a settings change during preload and failed before returning a report. A separate repeat produced valid methods for zero, negative and large integers. Astra used the shell, status and local_read. The GPU produced a report in 18.28 seconds. Total time was 40.76 seconds. Cloud input was 82,200 tokens including 64,957 cached, with 403 output. Feedback was denied because exec lacks interactive approval. No additional primary benchmark was run.

The host chooses tools. A shell action can also load skill instructions or support independent checks. Tool coordination still includes the primary context. Neither the prior five-hour allowance use nor a savings percentage can be attributed to local token counts. A successful CLI trial cannot establish Desktop reliability.

## Remaining manual acceptance

- In a clean Windows environment check missing prerequisite messages, the graphical wizard, shortcuts, installed apps and actual login launch. Test tray colors, actions, duplicate prevention, exit and restart.
- In the isolated Desktop profile open Plugins, verify activation and reopen the inline panel. Compare its versions and settings with the Start launcher. Leave an edit unsaved through two refresh cycles, save and reopen. Check Activity, Hardware, Projects, Statistics and Maintenance.
- Pin a coding conversation with a local folder. Verify discovery before granting access. Review the recommended tests once. In separate fresh Local-First and Auto chats with standard tools ask “Review test_example.py and propose three short Python unittest cases for edge cases of addition. Show just the test methods.” Check the methods, actual local inference, elapsed time and feedback. Confirm disabling the project prevents further local work. Record any host approval prompts.
- Test rollback after exiting active tasks and the tray. Use the RC dashboard's **Maintenance → Rollback** or run the installed RC **Maintenance.exe /previous** for a previous unified installation. Keep the prior installer and backups. Never run the old Previous.exe directly against the new home. Verify the restored plugin and statistics before resuming work. For a first installation without a previous version, use standard uninstall, which preserves data. Avoid purge.
