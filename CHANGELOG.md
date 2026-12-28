# Codex Local Accelerator 2.3.0 · Unified preview

- One bridge runtime with a versioned plugin adapter, per-user Windows installer, Installed apps support, repair, rollback and separate uninstall download.
- Added Linux and portable packages, bounded GitHub release checks, SHA-256 verification and explicit approval for unsigned updates.
- Added per-task feedback, adaptive routing, failed-turn metrics and device-specific counters. Preserved explicit project grants and isolated local workers.
- [Upgrade and recovery](docs/unified.md) · [Test evidence and limitations](docs/validation-23.md). Desktop UI verification and optional Intel execution remain open.

# Smart Hybrid 2.2.0 · Plugin preview

- New local marketplace package with seven skills and a shared Windows/Linux runtime.
- The interactive dashboard supports Ollama lifecycle, project grants, modes, idle memory, hardware readings and filtered usage.
- Settings changes check revisions, create backups and invalidate pending writes. The plugin and standalone registration can be switched reversibly.
- **Upgrade note** — MCP edits now require exact `expected_files`. Approve the unittest profile for tests. Requested test, syntax and exact checks can withhold proposals before publication. Multi-file publication remains sequential.
- Windows preview tested with Codex app-server and a real Edge panel. Native Desktop rendering and automatic routing remain open. See [validation](docs/windows-validation.md) and [migration](docs/accelerator.md).

# Smart Hybrid 2.1.0

This release promotes the Windows port from v2.0.0-beta.1 and includes the
Smart Hybrid 2.0 development work.

- One global MCP installation supports separate trusted project roots,
  individual write permissions and opt-in test profiles.
- Workers propose file edits in a temporary copy. Dirty or out-of-scope
  proposals are withheld. Handover distinguishes change evidence, Git checks,
  syntax checks and test outcomes.
- The bridge adds deterministic inspection, per-call reasoning and context,
  bounded read-only correction and optional short-lived evidence reuse.
- The Windows production preset uses a 32K server budget, one local worker,
  deterministic tools and no report cache. The existing cloud model and
  login remain selected.
- New diagnostics summarize measured performance. The offline scorecard
  leaves unknown subscription usage blank. See the [RTX 5080 validation](docs/windows-validation.md).
- Upgrade by rerunning the installer from this version, without uninstalling.
  Keep the matching checkout for rollback. See the [guide](README.md).

The automatic CLI routing trial selected local tools, but noninteractive
approvals blocked execution. Direct Desktop app-server calls worked. Verify
interactive approvals before relying on delegation. No quota savings are
claimed. Build profiles depend on installed toolchains and sandbox access.
