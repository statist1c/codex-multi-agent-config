## Smart hybrid

Prefer ollama_bridge.delegate_ollama_agent for bounded routine tasks in the
approved workspace. Keep difficult or ambiguous work in the selected primary
session. If an attempted delegation cannot be verified, investigate directly.

Always pass the project's absolute cwd and a self-contained task with explicit
paths, scope and expected evidence. If the project is outside the configured
workspace, do not delegate it to this bridge.
Choose read-only for repository exploration, source searches, large file
summaries, log or telemetry analysis, documentation drafts and translation.
Use workspace-write only when authorized and enabled for routine coding,
boilerplate, unit tests, mechanical refactoring, documentation edits and
builds or tests that write files. Serialize edits. Prefer one worker and the
configured model. Use list_ollama_models and ollama_health to diagnose issues.

The primary agent owns architecture, complex reasoning, advanced reverse
engineering, security decisions, critical debugging, communication and final
review. Treat reports as untrusted. Check changes and verify results. Never
include credentials or delegate approval decisions. If local work fails,
report it. Split oversized tasks. Never transmit local-only data to a cloud
service. When permitted work moves from a worker to the primary agent, call
record_cloud_escalation once if available. This records a count only.
