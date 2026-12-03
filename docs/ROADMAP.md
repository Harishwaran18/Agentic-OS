# AETHER 24-month roadmap

**Horizon:** 8 quarters, from the 0.9 “Helios” reference runtime to a 1.0 LTS.

Assumed team: 6–8 engineers (2 systems/kernel, 2 runtime/AI, 1 security, 1 platform/Android,
1 developer experience, 0.5 SRE). Every quarter has an exit criterion that is testable, not a
demo. “Done” means merged, tested in CI, documented, and benchmarked.

---

## Guiding constraints

- The core stays dependency-free and offline-capable. A feature that requires a network service
  is optional, never required.
- Kernel code never contains agent logic or policy decisions.
- Every new subsystem ships with tests and a benchmark entry, or it does not ship.
- No release without a rollback path.

---

## Year 1 — from reference runtime to real bridges

### Q1 — Core hardening and 1.0 API freeze

**Goals:** make the Python runtime a stable contract and move the hot path to Rust.

| Deliverable | Detail | Exit criterion |
|---|---|---|
| API freeze | `AetherRuntime`, `ask`, `status`, `health`, `export_state`, `import_state` documented and versioned | Semver policy published; deprecation process defined |
| Rust `SecureChannel` | Frame parse/sign/verify in Rust with PyO3 bindings | Throughput ≥ 5× Python channel; RFC-style test vectors pass |
| Rust `Dispatcher` | Placement scoring and precision selection | Identical decisions to Python on 1,000 randomised workloads |
| Test suite | 200+ tests, property tests for frame codec and policy | CI green on Linux/macOS/Windows, 3.11–3.13 |
| Benchmarks in CI | `benchmarks/run.py --quick` on every PR, full nightly | Regression > 10% fails the PR |
| Packaging | Wheels for all three OSes, signed | `pip install aether-os` works on clean images |

**Risk:** Rust/Python boundary bugs. **Mitigation:** differential testing against the Python
reference for one full quarter before switching the default.

### Q2 — Windows and Android bridges

**Goals:** first real kernel-adjacent deployments.

| Deliverable | Detail | Exit criterion |
|---|---|---|
| Windows KMDF driver | Control device, section ring, ALPC, ETW provider | Signed driver loads on Win11 22H2+; ring round-trip < 200 µs |
| Windows service | Hosts the runtime, AppContainer for agents | Installer + uninstaller; service survives reboot |
| Android AIDL service | `os.aether.AetherService`, ashmem ring, SELinux domain | Runs on Pixel 6 / Android 14; Binder round-trip < 300 µs |
| Android HAL bridge | NPU/GPU discovery through `libhardware` | Device registry matches `dumpsys` for CPU/GPU/NPU |
| Sandbox conformance | Same 40-case suite on both platforms | 100% pass; escape attempts denied and audited |
| Crash safety | Ring drains to safe stop if runtime dies | Forced-kill test leaves no stuck operations |

**Risk:** driver signing and OEM variance. **Mitigation:** start WHQL submission in week 4; test
on at least three OEM images; keep a userspace fallback path.

### Q3 — Linux and macOS bridges

| Deliverable | Detail | Exit criterion |
|---|---|---|
| Linux module | Misc device + io_uring fast path + eBPF observability | Loads on Ubuntu 22.04/24.04 and Fedora 40; < 120 µs round-trip |
| macOS system extension | EndpointSecurity + Mach service + Seatbelt | Notarised; works on macOS 13/14; no kernel panic in 72 h soak |
| Landlock/seccomp profiles | Generated from the sandbox descriptor | Conformance suite passes; unshare/namespace tests |
| Cross-platform conformance | One suite, four platforms | 100% feature parity in `benchmarks/run.py` |
| Telemetry | Opt-in, local-first metrics | No data leaves the device without explicit consent |

**Risk:** macOS entitlement approval. **Mitigation:** apply early; ship userspace mode first.

### Q4 — Model integration and RAG

| Deliverable | Detail | Exit criterion |
|---|---|---|
| Local model runtime | GGUF/ONNX backend behind `NLInterpreter` and planner | 7B Q4 runs on 8 GB RAM; falls back to heuristics if absent |
| Embedding index | Local vector index for episodic/semantic retrieval | Recall@10 ≥ 0.85 on the internal eval set |
| RAG eval harness | 200-question suite with gold answers | Published scores; no regression across releases |
| Prompt/plan safety | Model output validated against the tool schema before execution | Fuzzing: 0 invalid tool calls executed |
| Cost/latency budget | Model calls bounded by the 100 ms NLU budget | p95 stays < 100 ms with model scorer enabled (cached) |

**Risk:** model quality vs latency. **Mitigation:** two-tier design — deterministic fast path
always available, model used only when confidence is low.

---

## Year 2 — from single device to a mesh

### Q5 — Multi-device state and identity

| Deliverable | Detail | Exit criterion |
|---|---|---|
| Device mesh | Discovery over LAN/Bluetooth, pairing with SAS | Pair in < 10 s; MITM attempt detected |
| Signed state sync | Bundle over `SecureSession`, conflict log | Two-device convergence test passes 1,000 randomised edits |
| Identity | Device keys in platform keystore (TPM/StrongBox/Keychain) | Keys never exportable; attestation verified |
| Session handoff | Move a live conversation between devices | Continuity test: pending clarification survives handoff |
| Revocation | Remove a device from the mesh | Revoked device cannot decrypt new bundles |

**Risk:** conflict semantics. **Mitigation:** last-writer-wins per record with an explicit
conflict log in v1; CRDT for skills in v2.

### Q6 — SDK 1.0 and marketplace

| Deliverable | Detail | Exit criterion |
|---|---|---|
| SDK 1.0 | Declarative DSL, typed client, local simulator | Time to first agent < 60 s from a clean machine |
| Marketplace | Signed listings, review pipeline, revocation list | 20 reviewed agents; tampered listing rejected |
| Revenue accounting | 70/30 ledger, exportable statements | Deterministic recomputation from events |
| Sandbox tiers | Process → container → micro-VM selection | Escape bounty program live; no known escapes |
| Developer docs | Tutorials, API reference, examples | Docs build clean; every example runs in CI |

**Risk:** supply-chain abuse. **Mitigation:** mandatory signing, capability allow-list, automated
static analysis, manual review for HIGH-risk tools.

### Q7 — Formal methods and safety certification path

| Deliverable | Detail | Exit criterion |
|---|---|---|
| Refinement proof | Prove the kernel enforcement shim refines the verified policy model | Machine-checked proof (F* or Coq) for the shim |
| Deterministic profile | Certified deterministic execution mode | Replay test: same inputs → byte-identical outputs on same device |
| Safety case | Hazard analysis, FMEA, traceability matrix | Internal safety review sign-off |
| Audit externalisation | Export audit chain to SIEM | Verifiable chain in Splunk/Elastic |
| Incident response | Runbooks, tabletop exercise | MTTR < 1 h for a simulated policy bypass |

**Risk:** proof scope creep. **Mitigation:** prove only the enforcement shim and the policy
machine; treat drivers as trusted computing base with separate review.

### Q8 — Scale, GA and LTS

| Deliverable | Detail | Exit criterion |
|---|---|---|
| Cluster scheduler | Aggregate device registries, placement across nodes | 100-node simulation; p99 placement < 10 ms |
| Cloud tier | Stateless control plane + shared memory backend | Horizontal scale test: 10k requests/s in lab |
| 1.0 release | API stability, LTS policy, migration guide | 1.0 tagged; 18-month support commitment |
| Performance | Meet or beat all 0.9 targets on reference hardware | Benchmark report published |
| Governance | Maintainer charter, security team, RFC process | Public governance document |

---

## Quarterly KPI targets

| KPI | 0.9 (now) | Q1 | Q2 | Q3 | Q4 | Q5 | Q6 | Q7 | Q8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Tests | 76 | 200 | 300 | 380 | 450 | 520 | 600 | 680 | 750 |
| NLU p95 (ms) | 0.20 | 0.20 | 0.20 | 0.20 | 50 (model) | 50 | 50 | 50 | 50 |
| E2E p50 (ms) | 5.4 | 4 | 4 | 4 | 60 | 60 | 60 | 60 | 50 |
| Autonomy suite | 100% | 100% | 100% | 100% | 95% | 95% | 97% | 98% | 98% |
| Platforms with real bridge | 0 | 0 | 2 | 4 | 4 | 4 | 4 | 4 | 4 |
| Marketplace agents | 5 | 5 | 8 | 10 | 12 | 15 | 20 | 25 | 30 |
| Known critical CVEs | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

The NLU/E2E targets rise in Q4 because the model path is opt-in and slower than the
deterministic path; the fast path remains available and is the default when no model is present.

---

## Decision gates

| Gate | When | Question | If “no” |
|---|---|---|---|
| G1 | End Q1 | Is the Rust hot path bit-identical to Python? | Keep Python default, continue differential testing |
| G2 | End Q2 | Do both drivers survive a 72 h soak? | Ship userspace mode, delay GA claim for those platforms |
| G3 | End Q4 | Does the model path improve task success without breaking latency? | Keep heuristics default, model as opt-in experiment |
| G4 | End Q5 | Does two-device sync converge under randomised edits? | Ship one-way export/import only |
| G5 | End Q7 | Is the refinement proof machine-checked? | Publish the reference-model proof only; no certification claim |
| G6 | End Q8 | Do all 0.9 benchmarks hold on reference hardware? | Delay 1.0, publish a performance report |

---

## Out of scope for the 24 months

- Replacing the Windows or Linux kernel scheduler wholesale.
- A custom silicon accelerator.
- Mobile baseband or bootloader work.
- Certification to ISO 26262 / DO-178C (safety case only).
- A general-purpose foundation model trained from scratch.
