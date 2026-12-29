For the 2.5 development branch, see [architecture and operating changes](candidate-guide.md) and [validation](validation-25.md).

# Smart Hybrid 2.2 preview archive

For 2.3 follow the [unified guide](unified.md). The registration commands below apply to the historical preview only.

# Codex Local Accelerator user guide

## Choose an installation

Use one active registration per Codex home. [Plugin quick start](unified.md)
covers a fresh machine. The CLI and Desktop must use the same local home.
Use Git and a CLI with `codex plugin`. The plugin calls `python -I -B -S`.
The interpreter must be Python 3.11+ on the host's PATH. Install prerequisites
before onboarding. No hooks, external inference service or API keys are required.

For local testing, extract the release ZIP including the hidden `.agents` folder.
Run these commands from its root in a fresh terminal. Do not copy a plugin into
the cache by hand. This test home starts with no project permissions.

```powershell
$env:CODEX_HOME = Join-Path $env:TEMP ("accelerator-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $env:CODEX_HOME
codex plugin marketplace add .
codex plugin add codex-local-accelerator@statist1c-local
codex plugin list
.\Open-Accelerator.ps1 -CodexHome $env:CODEX_HOME
```

On Linux use `export CODEX_HOME="$(mktemp -d)"` and the same plugin commands.
Use `python3 -I -B -S manage.py server --operation panel` in a graphical session.
Close that terminal before working with your normal configuration. Do not
copy auth files. A separate home may require a separate interactive login for cloud work.

Prefer the [PowerShell](../README.md#windows-quick-start) or
[Linux](../README.md#linux-and-direct-python) standalone installer for a pinned
Python path, custom endpoint or existing automation. Both load the same files from
`plugins/codex-local-accelerator/runtime`. To set up a dedicated Windows server,
supply `-OllamaHost http://127.0.0.1:11435` and optionally `-ModelsDir` with
the absolute path to the existing model library during installation. Keep one
worker and use `-WindowsSandbox mxc` on a compatible machine. Run diagnostics
and an approved smoke test before trusting a project.

## Daily controls

Ask Codex to **Open Accelerator** with the current absolute directory.
The MCP App resource is intended for compatible conversation hosts.
If no card appears, request **open_local_panel**. This opens a private tab on
the computer running the bridge. It expires after 30 minutes or when that
bridge exits. Reopen through the tool instead of refreshing the browser URL.
Use **Refresh Status** inside the panel. No model loads during refresh.

If Python is associated with .pyw, double-click **Open-Accelerator.pyw** in a
trusted release checkout outside Codex for an independent Windows panel.
The optional **Local AI Status** desktop shortcut opens the same controls.
Windows integration uses the current user's Startup and Desktop folders only.
It requires pythonw.exe and Windows PowerShell. No administrator rights are needed.
Linux users can open the browser panel for configuration changes.

![Settings in the Windows browser](settings.png)

**Overview** shows real local endpoint and worker state. Use Diagnostics to
check versions, selected sandbox, local model capabilities and advertised
capacity. A configured sandbox alone cannot prove containment. Run a small
approved operation. Benchmark runs a bounded generation on the selected model
and reports generation speed and loading separately. It can change residency.

**Settings** controls the default policy, corrections, context, reasoning,
worker limit, deterministic tools and optional evidence cache. Save to apply
on the next call. For a 16 GB RTX 5080 start with one worker, 32768 serving
capacity and low effort for simple tasks. For other hardware start at 16K
or smaller. Restart a managed server after changing serving capacity.
Model choices come from local tags. Only verified, locally backed tool models
can run. Install weights separately. No automatic model pull.

**Projects** lists registered roots. Add Current Project uses the directory
supplied with the tool request. Check the full path yourself, or type the
canonical absolute directory and choose Add Project Directory. The host
provides no authenticated project inventory to this tool. No filesystem scan
is performed. Every new project is read-only. Save Project applies changes.

- Switch off **Accelerate project** to deny both deterministic processing and delegation, including subdirectories. Other projects retain their grants. Turning it back on restores that project's prior choices.
- **Allow local writes** separately authorizes scoped proposals. Turn it off and save to revoke. Do this before re-enabling a previously writable project if you want read-only access.
- Overrides inherit global settings by default. Test profiles execute repository code. Approve only reviewed profiles. Approve unittest for tests and use the exact project root.
- Remove Project forgets grants and overrides. Files and historical counts remain. A missing or moved trusted directory can invalidate validation. Restore it temporarily before removing the grant.

Global disable stops new project work. Manual diagnostics and operator controls remain available. A request already running may finish reading. A new settings revision invalidates unpublished proposals. Settings writes and publication share an exclusive lock. If busy, refresh before retrying. Completed edits stay on disk. Existing CLI connections can require a refresh after lifecycle changes.

**Statistics** separates measured worker wall time from local token counts,
load time and CLI turn time. The latter includes CLI overhead and tool calls.
Today, seven days and 30 days use local calendar days. Session means since
the bridge process started. Older rows without project hashes and unassigned
escalations are visible under All projects. A successful response may be
wrong. Verified covers only the named check.

![Statistics from isolated local requests](stats.png)

## Background server

The installer leaves existing launchers untouched. A new plugin uses
127.0.0.1 port 11434 unless it inherits existing settings. Start reuses a
responding Ollama endpoint or launches a loopback-only process with cloud
features disabled, one parallel request and one loaded model. Reuse cannot
prove an external service's environment. Keep other clients off a dedicated
endpoint. Start rejects incompatible listeners. The status check cannot
identify all external inference jobs.

Start on demand is opt-in. Failed starts cool down for a minute. Manual Stop
pauses demand starts until Start Server. Idle release uses Ollama keep-alive
after the last use. Disabling idle release requests indefinite residency.
Other clients or an external server's defaults can change that behavior.
Free GPU Memory unloads only the selected resident model, checks residency
and leaves the endpoint up. Use it after disabling acceleration if you need
memory immediately. No background polling or idle server shutdown.

Stop and Restart refuse busy accelerator slots, other loaded models and
unverified ownership. Only a managed listener with matching creation time,
PID, binary identity and endpoint can be stopped. Windows unloads the model
before bounded termination by handle. Linux uses pidfd and SIGTERM. A host
can terminate its own child tree on exit. Use **Start Local AI** from the
Desktop, Start at Windows Login, or the independent panel if you want the
server to outlive that host. Never disable a sandbox to keep a process alive.

PowerShell equivalents are `Start-LocalOllama.ps1`, `Stop-LocalOllama.ps1`,
`Restart-LocalOllama.ps1`, `Get-LocalOllamaStatus.ps1` and
`Free-LocalOllamaMemory.ps1`. All accept `-CodexHome`. Linux equivalents use
`python3 -I -B -S manage.py server --operation` followed by
`start`, `stop`, `restart`, `status`, `free` or `panel`.
The rotating log pair lives under `ollama-bridge`. Treat logs as private.

## Migration and recovery

1. Test the plugin in a separate home first. Confirm the tools, skill list, dashboard and a real delegation on your machine. Keep working standalone if these checks fail. Finish all Codex work and close old clients before switching.
2. In your normal home register the marketplace and install the plugin as shown in the README. Do not start a new coding session during the switch. The plugin refuses work while a standalone registration exists.
3. From the 2.2 checkout run the following. Omit the model directory if Ollama uses its normal path. Substitute your own path otherwise.

```powershell
python -I -B -S manage.py migrate --models-dir 'D:\Models\Ollama' --dry-run
python -I -B -S manage.py migrate --models-dir 'D:\Models\Ollama'
```

4. Refresh or reopen Codex. Check for one `ollama_bridge`, verify projects, primary model and login, and try an enabled and a disabled folder. Managed standalone instructions are removed during migration. The plugin skill provides routing guidance. For optional global instructions after setup run `python -I -B -S manage.py policy --policy smart` from the checkout. Use `--policy off` before disabling or removing the plugin. No mandatory lifecycle hooks are installed.
5. For immediate rollback, close clients and use `python -I -B -S manage.py rollback` before removing the plugin. Undo later panel changes first, newest backup first. Then run `codex plugin remove codex-local-accelerator@statist1c-local`. Confirm one standalone server before resuming. If migration never committed, remove the plugin and check the existing registration. If the CLI inserted tables inside the old managed block, use the 2.2 installer with dry-run to reconcile. Never force a changed backup over later user edits.

**Return to standalone with current settings** by removing the optional policy,
disabling login and shortcuts, stopping the managed server, removing the plugin,
then running `.\install.ps1 -DryRun` and `.\install.ps1` from this checkout.
Supply an explicit workspace if no registered projects remain. The installer
preserves settings unless overridden. On Linux use `python3 -I -B -S manage.py install`.
Keep your previous backup archive. Uninstall standalone with `.\uninstall.ps1`.

**Update** by disabling shortcuts first, running
`codex plugin marketplace upgrade statist1c-local` and repeating
`codex plugin add codex-local-accelerator@statist1c-local`. Reopen Codex and
recreate shortcuts for the new version. For local marketplaces update the
checkout first. To disable, use the host's plugin toggle where available,
then refresh. For removal use the command in step 5. Optional recovery actions
`manage.py server --operation remove-login` and `remove-shortcuts` check
ownership before cleanup. No uninstall hook removes persistent data.
Keep backups private. Delete data only after separate review.

## Security and integration notes

- The versioned runtime resolves its installed cache under the named marketplace to the owning Codex home. MCP callers cannot select a state directory. Use the supported marketplace name and layout. The shared state folder holds settings, portable grants, separate ownership records, locks, worker scratch state, SQLite metrics and optional evidence. Backups are under `ollama-bridge-backups`. Settings and ownership are individually replaced atomically. Digest mismatches fail closed. Restore after an interrupted transaction. The local OS account is trusted.
- Embedded writes require a Windows confirmation dialog. Linux uses the local browser for changes. The fallback uses a random session secret, a loopback-only listener, exact Host and Origin checks, no CORS, no remote assets and no URL logging. Never share panel URLs. Local processes and browser extensions running as you are outside this boundary.
- The model cannot approve its own settings by supplying a confirmation flag. Tool approval in Codex is separate. Tool output and model reports returned to Astra may enter a cloud conversation. Keep secrets out of tasks, projects, snippets and evidence. See [sandbox details](../README.md#security-and-recovery).
- The bridge validates target directories. Codex does not authenticate the originating project to this stdio server. A session can request another independently approved root. Use separate Codex homes for strict isolation. Settings enforce permissions even when catalog schemas show all options.
- Worker checks can withhold failing staged proposals. Git review occurs on the real tree. Publication is sequential and other programs can race it. Inspect applied paths and the working diff after interruption. Never repeat a write automatically.

The package follows OpenAI's [plugin format](https://developers.openai.com/plugins/build/plugins),
[skills](https://developers.openai.com/plugins/build/skills),
[local MCP](https://developers.openai.com/plugins/build/mcp-server),
[desktop execution](https://developers.openai.com/plugins/deploy/desktop-only) and
[interactive UI](https://developers.openai.com/plugins/build/chatgpt-ui) documentation.
This is a community marketplace. Public distribution would need a separate
[review and submission](https://developers.openai.com/plugins/deploy/submission),
privacy disclosures and compatibility testing. No public directory submission or
[remote ChatGPT connection](https://developers.openai.com/plugins/deploy/connect-chatgpt) is required here.
