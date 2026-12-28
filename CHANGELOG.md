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
