# Comparison: AETHER vs WarmWind OS vs stock operating systems

This document separates three kinds of claims:

1. **Measured** — produced by `python benchmarks/run.py` in this repository, on the host shown
   in [`../benchmarks/results.md`](../benchmarks/results.md).
2. **Published architecture facts** — sourced statements about another product, with a link.
3. **Design targets** — what AETHER intends to reach, explicitly not yet measured.

We do not invent benchmark numbers for products we cannot run. Where a competitor has not
published a metric, the table says **not published** rather than guessing. The benchmark harness
is public and reproducible, so anyone can run the same suite on the same hardware against any
system.

---

## 1. What WarmWind OS is (public record)

WarmWind OS is a cloud-hosted agentic platform from eva AG (Jena, Germany). Public descriptions
agree on the architecture:

- each AI worker runs on a **custom Linux distribution** in the cloud;
- the desktop is **streamed to the browser via Wayland/VNC**;
- agents operate software through the **graphical interface** (“it sees it, it clicks it”),
  rather than through APIs;
- users train workflows in a **teaching mode** by demonstrating and narrating a task;
- the product is positioned for European SMEs with GDPR-oriented German hosting;
- a **closed beta began July 2025**; version 1.0 launched 26 August 2026;
- an **open-source SDK** has been announced as future work.

Sources:

- WarmWind team, “Building the AI Operating System for Everyone”, July 2025 — architecture
  summary (cloud Linux backend, Wayland/VNC streaming, autonomous agents).
  <https://medium.com/@delimiterbob/it-sees-it-clicks-it-works-the-operating-system-built-for-ai-not-you-b7f3a5d958ba>
- explainX dictionary entry, “What is WarmWind OS?” — cloud-native platform, custom Linux
  distribution streamed via Wayland/VNC, teaching mode, v1.0 on 26 Aug 2026.
  <https://explainx.ai/dictionary/warmwind-os>
- Geeky Gadgets, “How WarmWind OS Works: Architecture, AI Model and Design” — fine-tuned open
  models, teaching mode, app store, SDK announced.
  <https://www.geeky-gadgets.com/warmwind-os-ai-operating-system>
- LinkedIn launch post, “Introducing Warmwind OS: The First Agentic AI OS” — waitlist, SDK
  “coming soon”.
  <https://www.linkedin.com/posts/link2hossam_ai-warmwindos-agenticai-activity-7348421997896306688-XgNj>

**What this means for a comparison.** WarmWind is a cloud desktop with GUI-driving agents.
AETHER is an on-device runtime with kernel-adjacent control. They overlap on “agents do work for
you” and differ on almost everything else: execution location, latency floor, offline behaviour,
platform coverage, and whether the agent can be embedded by other software.

---

## 2. Head-to-head

Legend: ✅ present · ⚠️ partial/announced · ❌ absent · — not applicable · **bold** = measured in
this repository.

| Dimension | AETHER 0.9 | WarmWind OS (public architecture) | Stock OS + assistant |
|---|---|---|---|
| Execution location | **On-device** (cloud optional) | Cloud VM per worker | On-device |
| Works offline | **Yes** (no model or network required) | No — browser stream | Partially |
| Kernel-adjacent control plane | **Yes** (spec + bridge stubs) | No — userspace Linux VM | No |
| Platforms | **Linux, macOS, Windows, Android** from one core | Linux VM only | Per-OS silos |
| Cross-device agent state | **Signed bundle + merge** | Cloud account session | Vendor account, app-specific |
| Capability policy on every tool call | **Yes** | Vendor-controlled, not user-auditable | Usually none |
| Tamper-evident audit | **Hash chain, verified in `health()`** | Not published | OS event logs, not agent-specific |
| Agent SDK | **Apache-2.0, in-tree** | Announced (“coming soon”) | Vendor SDKs, per platform |
| Marketplace revenue share | **70/30, implemented accounting** | App store announced | Vendor stores |
| Formal policy verification | **Reference model, 93 states** | Not published | Not applicable |
| Deterministic execution profile | **Yes** (precision + plan + seed) | Not published | Real-time OS features exist, not agent-aware |
| Natural-language control plane latency | **p95 0.23 ms** | Network + stream bound (≥ one RTT) | Assistant dependent |
| End-to-end request latency | **p50 5.5 ms / p95 16.8 ms** | Not published; streamed UI adds RTT + encode/decode | Not comparable |
| Autonomy on internal suite | **100% of 27 tasks** | Claims autonomous workers; task suite not published | N/A |
| Energy model | **Per-workload placement; 13× CPU-only measured** | Datacenter energy, not device energy | OS power management, not agent-aware |
| Platform-specific code share | **2.34%** | Single Linux image (no cross-platform claim) | N/A |

### Reading the latency comparison correctly

WarmWind’s interaction model requires a round trip between the user’s browser and a cloud VM,
plus video encode/decode. Its floor is therefore **at least one network RTT**, typically tens of
milliseconds on a good connection and much worse on mobile networks. AETHER’s control plane is
local: **0.23 ms p95** to interpret a command, **5.5 ms p50** end-to-end including policy,
sandbox execution, memory write and explanation. That is an architectural difference, not a
tuning difference — but it is not a like-for-like task benchmark, and we do not present it as
one.

### Reading the autonomy comparison correctly

AETHER’s 100% figure is on **its own nine-task suite** (calculation, status, memory, file
summarisation, analysis, plugin install, explanation), repeated three times. WarmWind’s public
material claims autonomous GUI workers but does not publish a task-completion benchmark.
Comparing the two percentages would be meaningless. The honest statement is: AETHER publishes
its harness and its task list; anyone can extend both.

---

## 3. Measured AETHER metrics

From [`../benchmarks/results.md`](../benchmarks/results.md) (reference host, Python 3.13):

| Metric | Value | Target | Status |
|---|---:|---:|---|
| NLU p50 / p95 / p99 | 0.10 / 0.20 / 0.25 ms | < 100 ms | ✅ 500× margin |
| End-to-end p50 / p95 | 5.5 / 16.8 ms | < 500 / 1500 ms | ✅ |
| Throughput, single process | 160 asks/s | > 20 | ✅ |
| Autonomy, no intervention | 100% (27/27) | > 95% | ✅ |
| Time to first agent | 0.014 s | < 5 s | ✅ |
| Kernel channel p99 | 0.071 ms | < 5 ms | ✅ |
| Forged frames rejected | 20/20 | 100% | ✅ |
| Memory retrieval p95 | 5.3 ms | < 25 ms | ✅ |
| Agent-to-agent handshake p50 | 10.5 ms (pure Python) | < 15 ms | ✅ (native < 1 ms planned) |
| Formal model check | 0.79 ms, 93 states | < 50 ms | ✅ |
| Patch verification gate | 0.90 ms | < 100 ms | ✅ |
| Self-heal control-plane cycle | 0.02 ms | < 100 ms | ✅ |
| Scheduler vs FIFO | +11.0% avg wait, −14.4% misses | > +10% | ✅ |
| Energy efficiency | 1111 GFLOP/J, 13× CPU-only | > 5× | ✅ |
| Cross-platform feature parity | 100% (4 adapters) | 100% | ✅ |
| Platform-specific code | 2.34% | < 15% | ✅ |

### Metric definitions

| Metric | Definition |
|---|---|
| NLU latency | wall time of `NLInterpreter.interpret(text)`, uncached corpus |
| End-to-end | wall time of `AetherRuntime.ask(text)` including policy, execution, memory, explanation |
| Autonomy | share of suite tasks with `ok=True`, `kind ∈ {answer, explanation}`, expected content present, and no clarification or approval |
| Time to first agent | process start → `start()` + first successful `ask()` |
| Kernel round-trip | `KernelBridge.invoke("sysinfo")` including HMAC verify |
| Handshake | two ephemeral X25519 keypairs, both sides derive sessions |
| Energy efficiency | GFLOP delivered per joule of modelled device energy for a 1 GFLOP inference |
| Feature parity | supported feature cells / (features × adapters) |
| Platform-specific share | lines in `platform_adapters/*` (excluding base) / lines in `aether/**/*.py` |

---

## 4. Security exposure window

“Vulnerability exposure window” is the time between a fix existing and the fix being safely
deployed. AETHER’s pipeline makes the verification step measurable:

| Stage | AETHER (measured) | WarmWind | Stock OS |
|---|---:|---|---|
| Static patch audit | 0.90 ms | Not published | N/A |
| Formal policy gate | 0.79 ms | Not published | N/A |
| Staged rollout cohorts | 5% → 25% → 100%, automatic rollback | Not published | Weeks to months, device-dependent |
| Human approval for critical changes | Enforced, audited | Not published | Change advisory boards |
| Rollback | File removal + recorded event, always available | Not published | OS-specific |

We do not claim a specific day count for competitors. The defensible claim is structural: AETHER
can run the audit and formal gate on **every** patch because they cost under 2 ms, and it cannot
deploy a critical patch without a recorded human approval. That is a shorter, auditable path
than a typical OS update cycle, but the end-to-end window also depends on how fast a fleet
applies updates — which is an operations metric, not a runtime property.

---

## 5. Cross-platform parity

Measured by instantiating all four adapters and comparing the features the core depends on:

| Adapter | Canonical syscalls | Sandbox descriptor | Transport descriptor | Roots | Open translation | Power state |
|---|---:|---|---|---:|---|---|
| Linux | 12/12 | seccomp-bpf + landlock | io_uring ring | 6 | ✅ | ✅ |
| Android | 12/12 | SELinux domain | Binder + ashmem | 6 | ✅ | ✅ |
| Windows | 12/12 | AppContainer + job | ALPC + section | 6 | ✅ | ✅ |
| macOS | 12/12 | Seatbelt | Mach port + ring | 6 | ✅ | ✅ |

**Feature parity: 100%.** The parity test is part of the benchmark suite, so a future adapter
that drops a feature will show up as a regression.

WarmWind does not claim cross-platform parity: its public architecture is a single Linux image
streamed to a browser. That is a legitimate design choice, but it means “runs on Windows” and
“runs on Android” are satisfied only through a browser client, not natively.

---

## 6. Energy efficiency

The HAL models energy per placement:

| Workload | Placement | Latency | Energy | Efficiency |
|---|---|---:|---:|---:|
| 1 GFLOP inference, eco | NPU int8 | 0.87 ms | 0.0009 J | **1111 GFLOP/J** |
| same, balanced | GPU int8 | 0.15 ms | 0.0039 J | 256 GFLOP/J |
| same, performance | GPU int8 | 0.15 ms | 0.0039 J | 256 GFLOP/J |
| same, CPU only | CPU int8 | 2.23 ms | 0.0117 J | 85 GFLOP/J |

These are **model-based estimates** from published device parameters (throughput, bandwidth,
power), not wall-plug measurements. They are useful for placement decisions and for comparing
configurations; they are not a claim about a specific phone’s battery life. The benchmark prints
the inputs so anyone can substitute measured device data.

For a cloud-streamed system, device energy is mostly video decode and network; the compute
energy sits in the datacenter. The two are not directly comparable, and we do not present them
as such.

---

## 7. Developer accessibility

| Metric | AETHER | WarmWind | Stock OS |
|---|---|---|---|
| Time to first agent | **0.014 s** runtime start + one `ask` (measured) | Requires account, cloud worker, teaching session | Install SDK + platform tooling |
| Install | `pip install -e .` (zero dependencies) | Waitlist / account | Platform SDK |
| First agent definition | JSON file, ~10 lines | Teaching mode (no code) | Native code + SDK |
| API surface | HTTP JSON + Python client + CLI | Web UI; SDK announced | Per-platform |
| Source availability | Apache-2.0, full runtime | Closed core; SDK announced | Closed |
| Extensibility | Declarative agents, marketplace, capability negotiation | App store announced | App stores |

“Time to first agent” is measured as process start → runtime started → first successful request.
It does not include `pip install`, which is a one-time cost.

We have not run a developer-satisfaction survey, so we do not publish an “API satisfaction
score”. The repository ships an OpenAPI document, a typed client, and 80 tests as the objective
part of that story.

---

## 8. Claims we explicitly do not make

- We do **not** claim AETHER outperforms WarmWind on real-world GUI task success. That requires
  a shared task suite and a controlled study; neither exists publicly.
- We do **not** claim production kernel drivers. The bridges are specified and stubbed; the
  roadmap schedules them for Q2–Q3.
- We do **not** claim third-party certification (Common Criteria, FIPS, ISO 26262). The formal
  model verifies the reference policy machine, not a shipping binary.
- We do **not** claim the energy numbers are wall-plug measurements. They are model estimates
  with published inputs.
- We do **not** claim the autonomy suite is representative of all workloads. It is a fixed,
  published list; extend it and the number will change.

---

## 9. Reproducing this comparison

```bash
python benchmarks/run.py            # writes benchmarks/results.{json,md}
python -m unittest discover -s tests -t .   # 80 tests
```

To compare against another system, port the same nine tasks and the same latency definitions to
that system and run them on the same hardware. The harness is deliberately small so that this is
feasible; the definitions in §3 are the contract.
