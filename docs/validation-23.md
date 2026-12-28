# Smart Hybrid 2.3 Windows validation

28 December 2026 · [Operating guide](unified.md) · [Earlier baselines and long-context retrieval](windows-validation.md)

## What ran

Windows 11 build 26300, Python 3.15.2, Ollama 0.40.26, Desktop 26.1218.6710.0, bundled CLI 0.180.0-alpha.5.1 and Windows MXC. Testing used separate Codex homes and a separate loopback port with the existing local model library.

- **Real installer** — x64 WinForms Setup ran unattended from an EXE. A fresh home and installation directory contained spaces and Cyrillic. Verified the per-user Windows uninstall key and CLI registration. Corrupting an owned worker and running Repair restored it. Standard uninstall kept settings. Reinstallation and explicit data deletion left an unrelated authentication fixture intact. The [welcome image](wizard23.png) is an offscreen render of the compiled form. No fresh Windows VM or full mouse-driven wizard trial.
- **Migration** — installed the 2.2 preview from its tag in an isolated home, imported it, repaired it and rolled back. All tracked legacy files matched their original bytes, also with Git removed from the test process PATH. A synthetic version bump tested previous-installer retention, restoration and settings equality. This was a local fixture, not a released upgrade.
- **Real Codex CLI** — the app-server discovered one bridge, 13 tools and seven skills. It returned live status and dashboard metadata. The [Edge panel](overview23.png) exercised adding a synthetic project read-only, toggling writes, project and global enablement, settings persistence, diagnostics, log filtering, version checks, server start, restart, free and stop. Unloading reduced device usage from 13,182 MiB to zero. A query timeout was addressed by limiting driver discovery and isolating probe input. [The resulting device sample](hardware23.png) includes CPU and both adapters.
- **Tests** — Windows unittest discovery with native CLI and sandbox probes ran 93 cases, 91 passing and two symlink tests skipped for privilege. Simulations include corrupted packages, false signatures, interrupted downloads, routing thresholds, stale permissions and failed workers. GitHub Actions uses Python 3.11 and 3.14 on Ubuntu and Windows with package verification on Windows. The matrix does not exercise Desktop or the GPU.
- **Unverified** — inline Desktop card rendering, the Plugins screen, unattended tool selection in ordinary chats, clean Windows without developer tools, login and shortcut launches, real Linux GPU use, power-loss recovery and an end-to-end update from a newer published release. No authorized signing certificate. This is a preview.

## Workload evidence

The pre-development 2.2 installation still held the earlier six attempts, two verified, three completed without verification, one failed, six deterministic operations and three recorded escalations. Worker wall time was 149.153 s. The approximate 149.93 s total included other operations. Recorded input and output were 18,435 and 5,395. The four development attempts contributed 94.382 s and 8,674 input and 1,837 output tokens. Two drafts needed substantial intervention. The failed exploration ended after 71.845 s without a report. Its original failure mechanism is unknown. The old empty-report path dropped available metrics. No tokens can be reconstructed for that event.

A live pre-change 2.2 cold probe took 19.39 s, including 16.187 s preload, with 2,191 input and 61 output tokens. The model was fully resident at 32K and the GPU reached 95%. This probe and the short checks below differ in complexity. Their timing cannot establish a speedup.

| Installed 2.3 synthetic task | Requested budget | Wall seconds | Review |
| --- | ---: | ---: | --- |
| MGU audio retry log | 8,192 | 17.534 | Exact, accepted |
| Python assertion | 16,384 | 2.978 | Exact, accepted |
| JavaScript to Kotlin null fallback | 16,384 | 1.067 | Exact, accepted |
| PowerShell array count | 8,192 | 1.056 | Exact, accepted |
| Changelog spelling | 32,768 | 0.950 | Exact, accepted |

[Local counters](stats23.png) show five reviewed successes, no corrections, rejections, retries or escalations. A separate deterministic command check ran. GPT-OSS-20B served at 32K. All five together took 23.585 s, comprising 14.825 s cold preload, 8.015 s generation-process wall time and 0.745 s remaining orchestration. Mean warm wall time was 1.513 s. The local CLI reported 8,997 input and 441 output tokens. Cached input was 3,907. Historical cached input was 5,455 of 8,674 (62.9%). These are CLI usage fields, distinct from evidence-cache hits. The backend cache mechanism and time saved are unknown.

Peak sampled GPU usage was 94%, VRAM 13,182 MiB and whole-system RAM 22,460 MiB with full model residency and no reported CPU offload. Memory includes other applications. Task budgets are independent of serving capacity. Each short answer avoided redrafting that answer after review. These tasks do not establish reliability on substantial coding changes or net savings against an equivalent primary-only run. No measured quota, retrieval improvement, context reduction or concurrent-workload benefit is available. See the [earlier retrieval trial](windows-validation.md#smart-hybrid-21) for the separate 32K vs 64K results.

## Hardware decisions

- **NVIDIA** — GeForce RTX 5080 Laptop GPU, 16,303 MiB, driver 621.47. Verified local inference with GPT-OSS-20B through Ollama. Other installed local tool-capable models require independent testing.
- **System** — Core Ultra 9 275HX, 32,189 MiB RAM. Intel Graphics driver 32.0.101.8860, Intel AI Boost 32.0.100.4841. Samples associate Windows GPU counters by [DXGI adapter identity](https://learn.microsoft.com/en-us/windows/win32/api/dxgi/ns-dxgi-dxgi_adapter_desc1). An idle sample showed 4% Intel 3D, 0% compute and 1,638.5 MiB shared. No reliable NPU utilization value. Windows hybrid graphics, power settings and drivers were left intact.
- **Deferred** — Intel NPU and iGPU inference, semantic index, retrieval and auxiliary scheduling. No installed OpenVINO or ONNX Runtime in the test Python environment. No extra model, runtime or driver installed. Device presence establishes no throughput or benefit. CPU/RAM impact of indexing, retrieval accuracy, competition with the RTX and actual NPU execution remain unmeasured.

[Processor specifications](https://www.intel.com/content/www/us/en/products/sku/242293/intel-core-ultra-9-processor-275hx-36m-cache-up-to-5-40-ghz/specifications.html), [OpenVINO requirements](https://docs.openvino.ai/2026/about-openvino/release-notes-openvino/system-requirements.html), [NPU inference](https://docs.openvino.ai/2026/openvino-workflow-generative/inference-with-genai/inference-with-genai-on-npu.html) and [embedding examples](https://docs.openvino.ai/2026/model-server/ovms_demos_embeddings.html) inform future separate experiments. [Windows ML](https://learn.microsoft.com/en-us/windows/ai/new-windows-ml/overview), [ONNX Runtime](https://onnxruntime.ai/docs/execution-providers/OpenVINO-ExecutionProvider.html) and [Ollama hardware support](https://docs.ollama.com/gpu) are additional candidate paths. None is used to silently change inference providers.
