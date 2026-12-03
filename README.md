# AETHER

**Agentic Execution & Heterogeneous Environment Runtime** — a cross-platform agentic OS core.

AETHER is an open-source reference implementation of an AI-native operating system layer: a
single platform-agnostic runtime that schedules work, manages memory, brokers capabilities,
enforces zero-trust policy, and drives hierarchical agents on **Linux, macOS, Windows and
Android** from one codebase.

[![CI](https://github.com/Harishwaran18/Agentic-OS/actions/workflows/ci.yml/badge.svg)](https://github.com/Harishwaran18/Agentic-OS/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)
[![Tests](https://img.shields.io/badge/tests-81%20passing-brightgreen.svg)](tests)

---

## Why AETHER exists

Current "AI operating systems" are either (a) a cloud desktop streamed into a browser tab, or
(b) a normal OS with a chatbot bolted on. AETHER takes the third path: **the agent runtime is
the operating system layer**. Every request is parsed into intent, planned into a typed tool
graph, authorised by capability policy, executed in a sandbox, recorded in an episodic memory,
and explained afterwards — on the device, offline, at microsecond-scale control-plane latency.

| Property | AETHER | Cloud-streamed agentic OS | Stock OS + assistant |
|---|---|---|---|
| Runs offline / on-device | **Yes** | No (stream round-trip) | Partially |
| Kernel-adjacent control plane | **Yes (spec + bridge)** | No (userspace VM) | No |
| Platform coverage | **Linux, macOS, Windows, Android** | Linux VM only | Per-OS silos |
| Agent state sync across devices | **Built in** (signed bundle) | Cloud account | Vendor silo |
| Capability policy + audit chain | **Every tool call** | Vendor-controlled | Usually none |
| Open source core | **Apache-2.0** | SDK announced | No |

Full, source-linked comparison: [`docs/COMPARISON.md`](docs/COMPARISON.md).

---

## Quickstart

```bash
git clone https://github.com/Harishwaran18/Agentic-OS.git
cd Agentic-OS
python -m pip install -e .
```

```python
from aether import AetherRuntime

rt = AetherRuntime()
rt.start()

print(rt.ask("calculate 18*24+96").text)      # 528.0
print(rt.ask("system status").text)            # JSON status
print(rt.ask("remember that launch is 2026-09-01").ok)
print(rt.ask("what do you remember about launch").text)

rt.stop()
```

### CLI

```bash
aether ask "summarise report.md" --file report.md
aether chat
aether status --json
aether health
aether agents
aether install research-pack
aether serve --port 8765            # HTTP API + web console at http://127.0.0.1:8765/
aether bench                        # reproducible benchmark suite
aether demo                         # scripted end-to-end tour
```

### Run it in a VM

```bash
sudo apt install qemu-system-x86 && pip install pexpect
python vm/run_demo.py
```

Boots Alpine Linux in QEMU, mounts this repository read-only, installs Python 3,
runs `aether demo`, starts `aether serve`, and calls the guest API from the host
through a forwarded port. See [`vm/README.md`](vm/README.md) for flags and scope.

### HTTP API

```bash
curl -s localhost:8765/api/health
curl -s -X POST localhost:8765/api/ask \
  -H 'content-type: application/json' \
  -d '{"text":"calculate 6*7"}'
```

Endpoints: `/api/health`, `/api/status`, `/api/ask`, `/api/agents`, `/api/catalogue`,
`/api/install`, `/api/search`, `/api/sync/export`, `/api/sync/import`, `/api/openapi.json`.
The single-file web console is served at `/`.

---

## Architecture at a glance

```mermaid
flowchart TB
    subgraph Clients
        CLI[CLI / chat]
        HTTP[HTTP API + Web console]
        SDK[Third-party agents]
    end

    subgraph Core["AETHER core (platform-agnostic)"]
        NLU[NLU + clarification\n<100 ms budget]
        ORCH[Hierarchical orchestrator]
        PLAN[Planner: hypotheses,\nconfidence, backtracking]
        EXEC[Sandboxed executor]
        MEM[(Episodic · Semantic · Procedural)]
        SEC[Zero-trust policy +\naudit chain]
        RES[Predictive resources +\nRL scheduler + shield]
        HEAL[Self-healing\napp → service → kernel]
        HAL[Heterogeneous dispatcher\nCPU · GPU · NPU · TPU · neuromorphic]
        UPD[Signed updates +\nformal patch gate]
    end

    subgraph Bridges["Kernel bridges (thin, per-platform)"]
        L[Linux: io_uring / eBPF]
        W[Windows: WDF + ETW]
        A[Android: Binder + SELinux]
        M[macOS: EndpointSecurity]
    end

    CLI --> NLU
    HTTP --> NLU
    SDK --> ORCH
    NLU --> ORCH --> PLAN --> EXEC
    EXEC --> SEC
    EXEC --> MEM
    ORCH --> RES
    RES --> HAL
    HEAL --> RES
    SEC --> Bridges
    EXEC --> Bridges
    Bridges --> HAL
    UPD --> SEC
```

| Subsystem | Module | Doc |
|---|---|---|
| Platform adapters + kernel channel | `aether/core/`, `aether/platform_adapters/` | [§4](docs/ARCHITECTURE.md#4-kernel-integration) |
| NLU, dialogue, interpreter | `aether/nlu/` | [§6](docs/ARCHITECTURE.md#6-natural-language-interface) |
| Agents, planner, executor, orchestrator | `aether/agents/` | [§3](docs/ARCHITECTURE.md#3-core-ai-engine) |
| Episodic / semantic / procedural memory | `aether/memory/` | [§8](docs/ARCHITECTURE.md#8-memory-system) |
| Policy, audit, anomaly detection, crypto, formal model | `aether/security/` | [§7](docs/ARCHITECTURE.md#7-security-framework) |
| Resources, RL scheduler, self-healing | `aether/runtime/` | [§5](docs/ARCHITECTURE.md#5-agentic-os-layer) |
| HAL + precision selection | `aether/hal/` | [§10](docs/ARCHITECTURE.md#10-hardware-abstraction) |
| Agent SDK + marketplace | `aether/sdk/` | [§9](docs/ARCHITECTURE.md#9-sdk-and-api) |
| Signed updates + patch verification | `aether/update/` | [§11](docs/ARCHITECTURE.md#11-update-and-evolution) |
| HTTP API, client, web console | `aether/api/`, `aether/web/` | [§9](docs/ARCHITECTURE.md#9-sdk-and-api) |

---

## Measured performance

Every figure is produced by `python benchmarks/run.py` on the host that runs it; the table below
is from the reference run in [`benchmarks/results.md`](benchmarks/results.md).

| Metric | Measured | Target |
|---|---:|---:|
| Natural-language intent p95 | **0.23 ms** | < 100 ms |
| End-to-end request p50 / p95 | **5.8 / 14.7 ms** | < 500 / 1500 ms |
| Single-process throughput | **172 asks/s** | > 20 asks/s |
| Task completion without intervention | **100%** (27/27) | > 95% |
| Time to first agent | **0.014 s** | < 5 s |
| Kernel channel round-trip p99 | **0.065 ms** | < 5 ms |
| Memory retrieval p95 | **4.2 ms** | < 25 ms |
| RL scheduler vs FIFO | **+11.0% avg wait, −14.4% deadline misses** | > +10% |
| Energy efficiency (best placement) | **1111 GFLOP/J, 13× CPU-only** | > 5× |
| Cross-platform feature parity | **100%** (4 adapters) | 100% |
| Platform-specific code share | **2.34%** | < 15% |
| Patch verification gate | **0.90 ms** | < 100 ms |

See [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) for definitions, methodology and caveats.

---

## What is implemented vs specified

This repository is an honest, runnable **reference implementation**. It is explicit about the
line between code that runs today and kernel work that must be done per platform.

| Area | Status |
|---|---|
| Runtime, NLU, agents, planner, executor, memory, security, HAL, SDK, updates, API, CLI, web console | **Implemented and tested** (81 tests) |
| Linux / Android / Windows / macOS adapters and syscall translation | **Implemented (userspace)** |
| Kernel bridges (io_uring, WDF, Binder, EndpointSecurity) | **Specified + stubs** in [`platform/`](platform/) |
| Formal verification of the policy model | **Implemented** (exhaustive state-space check of the reference model) |
| Production-grade ML models | **Pluggable**; the default is deterministic heuristics so the runtime works offline with zero dependencies |
| 24-month product roadmap | [`docs/ROADMAP.md`](docs/ROADMAP.md) |

No claim in this repository depends on a private service, a GPU, or network access.

---

## Design invariants

1. **Every action is authorised.** No tool executes without a capability decision; denials and
   approvals are appended to a hash-chained audit log.
2. **Every decision is explainable.** Each answer carries intent, confidence, the chosen
   hypothesis, the steps executed and why alternatives were rejected.
3. **Every state change is reversible.** Patches, releases and self-healing actions have an
   explicit rollback path.
4. **Platform code stays thin.** Adapters translate syscalls and describe sandbox/transport;
   the core never branches on OS.
5. **Determinism is opt-in and enforced.** Safety-critical workloads request deterministic
   precision and a deterministic execution profile; the HAL refuses non-reproducible kernels.

---

## Repository layout

```
aether/            runtime package (core, nlu, agents, memory, security, hal, sdk, update, api, web)
tests/             81 unit/integration tests (stdlib unittest, no network)
benchmarks/        reproducible benchmark suite + committed results
docs/              architecture, comparison, roadmap, security, SDK, ADRs
platform/          per-OS integration specs and reference stubs
examples/          declarative agents and API examples
scripts/           developer helpers
```

---

## Contributing

Contributions are welcome. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md), pick a
[`good first issue`](https://github.com/Harishwaran18/Agentic-OS/labels/good%20first%20issue),
and run `python -m unittest discover -s tests -t .` before opening a PR.

## License

Apache License 2.0 — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
