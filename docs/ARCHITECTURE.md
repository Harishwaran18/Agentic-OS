# AETHER Architecture

**Version 0.9.0 “Helios”** · Status: runnable reference implementation + per-platform kernel specification.

This document describes the whole system: the AI engine, kernel integration, agentic OS
services, natural-language interface, security, memory, SDK, HAL, and update mechanism. It also
states the 24-month roadmap, the hard technical problems and their mitigations, hardware tiers,
and how AETHER scales from a phone to a cloud region.

> **Status legend**
> ✅ implemented and covered by tests in this repository
> 🧩 implemented as a userspace reference (real protocol, simulated backend)
> 📐 specified here and in `platform/`, with a stub or no production driver yet
>
> Every performance number quoted here comes from `python benchmarks/run.py` on the reference
> host. See [`BENCHMARKS.md`](BENCHMARKS.md) for methodology and [`../benchmarks/results.md`](../benchmarks/results.md)
> for the raw run.

---

## Contents

1. [Scope and principles](#1-scope-and-principles)
2. [System topology](#2-system-topology)
3. [Core AI engine](#3-core-ai-engine)
4. [Kernel integration](#4-kernel-integration)
5. [Agentic OS layer](#5-agentic-os-layer)
6. [Natural-language interface](#6-natural-language-interface)
7. [Security framework](#7-security-framework)
8. [Memory system](#8-memory-system)
9. [SDK and API](#9-sdk-and-api)
10. [Hardware abstraction](#10-hardware-abstraction)
11. [Update and evolution](#11-update-and-evolution)
12. [Determinism, explainability, scaling](#12-determinism-explainability-scaling)
13. [Feasibility: roadmap, risks, hardware](#13-feasibility-roadmap-risks-hardware)
14. [Non-goals](#14-non-goals)

---

## 1. Scope and principles

AETHER is not a bootloader, a scheduler replacement, or a microkernel. It is the **agentic
control plane** that sits between applications and the kernel, and it is designed to be embedded
in three deployment shapes:

| Shape | What ships | Kernel relationship |
|---|---|---|
| **Full agentic OS** | AETHER + system services + shell | Native bridge module in kernel (WDF / LKM / Binder service) |
| **OS integration layer** | AETHER as a system daemon on stock Windows/Android/macOS/Linux | Uses existing sandbox and IPC primitives |
| **Edge/cloud runtime** | AETHER as a container or unikernel service | No kernel module; hardware via HAL backends |

The same Python package powers all three. Kernel bridges are deliberately thin: they translate
canonical syscalls, expose a ring buffer, and enforce the sandbox profile. They contain no agent
logic and no policy decisions.

### Five invariants

1. **Authorise every action.** A tool call without an allow decision never executes
   (`aether/agents/executor.py`). Deny, allow and approval outcomes are appended to a
   hash-chained audit log (`aether/security/audit.py`).
2. **Explain every decision.** `RuntimeResult` carries intent, confidence, the winning
   hypothesis, every step record, rejected alternatives, and a natural-language rationale
   (`aether/agents/planner.py::Reasoner.explain`).
3. **Reversible state changes.** Patches, releases and healing actions each have an explicit
   rollback path (`aether/update/manager.py`, `aether/runtime/selfheal.py`).
4. **Thin platform code.** OS-specific modules are limited to syscall tables, sandbox
   descriptors and transport descriptors. Measured share: **2.34%** of runtime lines.
5. **Determinism on request.** A workload that asks for deterministic execution gets a
   bit-reproducible precision and a refusal for non-reproducible accelerators
   (`aether/hal/precision.py`).

### Why Python first

The reference runtime is dependency-free Python so that the semantics — policy, planning,
memory, audit, sync — are executable, reviewable and testable on every developer machine. The
performance-critical parts are isolated behind narrow interfaces (`SecureChannel`, `Dispatcher`,
`MemoryStore`) so a Rust/C++ implementation can replace them without changing the contract. The
roadmap puts the Rust core in Q3–Q4 of year one (see §13).

---

## 2. System topology

```mermaid
flowchart LR
    subgraph L0["Layer 0 — hardware"]
        CPU[CPU] --- GPU[GPU] --- NPU[NPU/TPU] --- NM[Neuromorphic]
    end
    subgraph L1["Layer 1 — kernel"]
        K1[Linux / Android kernel]
        K2[Windows NT kernel]
        K3[XNU / macOS kernel]
    end
    subgraph L2["Layer 2 — bridge (thin)"]
        B1[io_uring + seccomp]
        B2[WDF + ALPC + AppContainer]
        B3[Mach ports + Seatbelt]
    end
    subgraph L3["Layer 3 — AETHER core"]
        BUS[Secure kernel channel]
        POL[Policy + audit]
        SCH[Resources + RL scheduler]
        HEAL[Self-healing]
        HAL[HAL dispatcher]
        MEM[Memory system]
        AG[Agents + planner + executor]
        NL[NLU + dialogue]
    end
    subgraph L4["Layer 4 — surfaces"]
        APP[Apps and automations]
        DEV[SDK / marketplace]
        API[HTTP API + console]
    end

    L0 --> L1 --> L2 --> BUS
    BUS --> POL
    POL --> AG
    AG --> MEM
    AG --> HAL
    SCH --> HAL
    HEAL --> SCH
    NL --> AG
    APP --> NL
    DEV --> AG
    API --> NL
```

### Request lifecycle

```
text ──► NLU parse ──► clarification (if a required slot is missing)
         │
         ├─► planner: N hypotheses, each a DAG of typed steps
         │      score = base confidence × memory skill prior × decomposition prior
         │
         ├─► executor: best hypothesis first
         │      per step: resolve resource → policy.authorize → approval? → sandbox call
         │      on failure: record step, backtrack to next hypothesis (bounded)
         │
         ├─► memory: record episode, extract fact, reinforce skill
         │
         └─► result: text + explanation + confidence + records + pending approvals
```

The engine is synchronous per request and lock-free on the hot path except for the memory store
and audit log. This is what keeps the control plane in the low-millisecond range without a
thread pool.

---

## 3. Core AI engine

Modules: `aether/agents/{base,builtins,tools,planner,executor,orchestrator,registry}.py`.

### 3.1 Modular agent framework

An agent is a named bundle of typed tools plus a system prompt and a capability profile:

```python
@dataclass(frozen=True, slots=True)
class Tool:
    name: str            # "fs.read"
    description: str
    action: str          # capability checked by policy
    layer: str           # app | agent | service | kernel | network
    risk: Risk           # LOW..CRITICAL
    handler: Callable
    deterministic: bool
```

Built-in agents (8) and their tools:

| Agent | Responsibility | Example tools |
|---|---|---|
| `files` | filesystem work inside the sandbox | `fs.list`, `fs.read`, `fs.write` |
| `text` | deterministic text analytics and arithmetic | `text.summarise`, `text.analyse`, `calc` |
| `memory` | recall, retention and graph exploration | `memory.remember`, `memory.recall`, `memory.graph` |
| `research` | search + summarisation pipeline | `web.search`, `text.summarise` |
| `system` | status, healing, placement, scheduling, plugins | `system.status`, `system.heal`, `hal.plan`, `schedule.create`, `plugin.install` |
| `data` | tabular inspection | `data.csv` |
| `help` | capability discovery and app launch | `help.list`, `greet`, `app.open` |
| `meta` | delegation | `agent.delegate` |

Third-party agents use the same `Agent` base class through the SDK (§9), so the executor does
not distinguish first- and third-party code.

### 3.2 Hierarchical orchestration

`Orchestrator` is a tree node: it owns a registry and a planner, and can spawn children with
narrower registries.

```
aether (level 0)
├── research (level 1)  → research, text, files
└── ops      (level 1)  → system, data
```

Rules:

- A child only sees the agents assigned to it, which bounds blast radius and context size.
- Delegation is itself a tool (`agent.delegate`) with `Risk.MEDIUM`, so it is audited like any
  other action.
- Depth is capped (default 3). A delegation cycle is rejected by name.
- Child results return `ExecutionOutcome` objects; the parent merges confidence and step records
  so the final explanation still contains the whole tree.

Verified by `tests/test_agents.py::test_delegation_to_child_orchestrator`.

### 3.3 Reasoning: hypotheses, backtracking, confidence

The planner does **not** produce one plan. It produces ranked hypotheses:

```
H1  decompose:summarise   steps: fs.read → text.summarise      conf 0.86
H2  direct:research       steps: research.brief                conf 0.71
H3  fallback:memory       steps: memory.recall                 conf 0.57
```

Scoring combines:

| Signal | Effect |
|---|---|
| Intent confidence from NLU | base |
| Decomposition template match | ×1.05 |
| Procedural memory success rate for the goal | ×(0.7 + 0.3·rate) |
| Missing tool providers | −0.25 and a lower rank |
| Ambiguity (multiple plausible intents) | widens the hypothesis set |

Execution is depth-first with backtracking:

1. Try the highest-confidence hypothesis.
2. On `StepFailure`, record the failed step, increment `backtracks`, move to the next
   hypothesis.
3. A **policy denial is final** — the executor does not try to route around the policy.
4. An **approval requirement is final** — it returns to the human instead of silently falling
   back to a weaker plan. This is deliberate: silently substituting a different action after a
   human gate would defeat the gate.

Confidence of a successful run is the hypothesis score adjusted by step outcomes, and is
reported in the result and in the explanation.

`tests/test_agents.py::test_executor_backtracks_when_a_tool_is_missing` exercises a plan whose
first hypothesis needs a missing agent and verifies that the fallback succeeds with
`backtracks ≥ 1`.

### 3.4 Context and situational awareness

Context is assembled per turn from four sources, in priority order:

1. **Session state** — last intent, last confidence, pending clarification slot, turn count.
2. **Episodic reconstruction** — compressed timeline of the current session.
3. **Semantic context** — top-k knowledge-graph facts related to the query.
4. **Procedural hints** — skills whose description matches the goal, with success rates.

The session object is serialisable, which is what makes cross-device handoff possible (§8.5).
Device identity is derived from a stable hash of the data directory, so two runtimes on the same
device share a state namespace while a different device gets its own.

### 3.5 Autonomy levels

| Level | Behaviour | Use |
|---|---|---|
| `suggest` | Plans and explains; never executes a write or high-risk action | Review mode, regulated environments |
| `supervised` (default) | Executes low/medium risk; pauses for human approval on HIGH/CRITICAL | Consumer default |
| `autonomous` | Executes up to the capability ceiling; records obligations | Automation, CI, kiosk |

The level is a property of the principal, not a global switch, so a supervised user can still
delegate a scoped task to an autonomous service principal.

Measured autonomy on the reference suite: **100% of 27 tasks completed without intervention**
(`benchmarks/results.md`).

---

## 4. Kernel integration

Modules: `aether/platform_adapters/`, `aether/core/kernel_bus.py`; specs in `platform/`.

### 4.1 What is platform-specific, and what is not

| Concern | Where it lives | Platform-specific? |
|---|---|---|
| Intent, planning, policy, memory, audit, SDK | `aether/*` | No |
| Canonical syscall names and semantics | `platform_adapters/base.py` | No (contract) |
| Native syscall mapping | each adapter's `syscall_table` | Yes |
| Sandbox mechanism descriptor | `adapter.sandbox()` | Yes (data, not code) |
| Transport descriptor | `adapter.kernel_transport()` | Yes (data, not code) |
| Ring buffer implementation | kernel module / userspace backend | Yes |
| Frame format and authentication | `core/kernel_bus.py` | **No** |

The adapters are data-heavy and code-light. Measured: **200 lines of platform-specific adapter
code out of 8,547 runtime lines = 2.34%**, well under the 15% target.

### 4.2 Canonical syscall surface

Twelve canonical operations cover the control plane:

```
open  read  write  close  spawn  map  socket  poll  signal  stat  clock_gettime  ioctl
```

Each adapter maps these to native entry points and records the mapping in `syscall_table`.
Unmapped calls raise `KernelChannelError` rather than falling through, so a new platform cannot
silently inherit Linux semantics.

Translation is explicit and inspectable:

```python
call = adapter.translate_open("/tmp/aether.txt", ("read", "write"))
# TranslatedCall(canonical="open", native="openat", args=(...), notes="...")
```

### 4.3 Secure kernel channel

The channel is a fixed-layout, authenticated frame protocol designed to be mirrored byte-for-byte
in a C kernel helper.

```
┌──────────┬────────┬─────────────┬─────────┐
│ seq (u64)│ op_len │ payload_len │ ts (ms) │  header = struct "<QHII" (18 bytes)
└──────────┴────────┴─────────────┴─────────┘
│ op (op_len bytes) │ payload (payload_len bytes) │ mac (32 bytes) │
```

Properties:

| Property | Mechanism |
|---|---|
| Integrity + authenticity | HMAC-SHA256 over `header ‖ op ‖ payload` |
| Replay resistance | strict monotonic sequence; any gap or repeat is rejected |
| Reordering resistance | same sequence check |
| Bounded memory | payload ≤ 1 MiB, op ≤ 64 bytes |
| Zero-copy path | shared ring on Linux/Android/Windows/macOS descriptors |
| Observability | per-channel p50/p99 latency, sent/verified/rejected counters |

Measured on the reference host: **round-trip p99 = 0.071 ms**, and **20/20 forged frames
rejected** (`benchmarks/results.md`).

The userspace backend runs the same state machine in-process, which is why tests can exercise
replay and tampering without a kernel module.

### 4.4 Per-platform transports

| Platform | Transport | Isolation | Ring entries | Latency budget |
|---|---|---|---:|---:|
| Linux | `io_uring + shared ring` | seccomp-bpf + landlock | 4096 | 120 µs |
| Android | `Binder + ashmem ring` | SELinux domain | 2048 | 180 µs |
| Windows | `ALPC + section ring` | AppContainer + job object | 4096 | 150 µs |
| macOS | `Mach port + shared ring` | Seatbelt profile | 2048 | 140 µs |

These are descriptors today and driver stubs in `platform/`. The contract they must satisfy is
in §4.5.

### 4.5 Kernel module contract (📐)

A bridge module, regardless of OS, implements exactly five operations:

```c
aether_ring_t *aether_ring_attach(u32 entries);      // map shared ring
int  aether_ring_poll(aether_ring_t *, frame_t *);   // dequeue one authenticated frame
int  aether_ring_submit(aether_ring_t *, frame_t *);// enqueue a response
int  aether_syscall_translate(u32 native, u32 *canonical, void **args);
int  aether_sandbox_apply(const sandbox_profile_t *);
```

Rules for the module:

- It never parses agent intent and never makes policy decisions.
- It verifies the frame MAC before dispatch; the key is provisioned at boot from the
  platform keystore and rotated on session boundaries.
- It exposes counters through a read-only debugfs / ETW / Binder interface.
- It must be able to run with the AI engine dead: the ring drains to a safe stop, and all
  in-flight operations are either completed or rolled back.

**Windows NT specifics.** A KMDF driver creates a control device and a section-backed ring;
user mode attaches through `DeviceIoControl` with a handle opened under an AppContainer SID.
ETW providers mirror the audit stream. The driver is WHQL-signable and uses
`WdfRequestCompleteWithInformation` for zero-copy completion. Kernel-mode code never calls
into user mode synchronously.

**Android specifics.** A system service (`os.aether.AetherService`) exposes an AIDL interface
over Binder; the ring is an `ashmem`/`memfd` region shared with the native `aetherd` process.
SELinux policy places the service in its own domain with `binder_call` only to allow-listed
clients. The HAL bridge uses `libhardware` for NPU/GPU discovery.

**Linux specifics.** An out-of-tree module (or eBPF program for the observability subset)
registers a misc device and a ring; `io_uring` handles the fast path. seccomp-bpf and landlock
enforce the sandbox for agent workloads.

**macOS specifics.** A system extension using EndpointSecurity for observation plus a Mach
service for the ring; Seatbelt profiles confine agent workloads. Distribution requires
notarisation.

### 4.6 Hardware virtualization containers

Agent workloads that need stronger isolation than a process sandbox run in a micro-VM:

| Tier | Mechanism | Boot | Use |
|---|---|---|---|
| Process | seccomp/landlock, AppContainer, SELinux | 0 ms | Default tools |
| Container | namespaces + cgroups v2 | ~30 ms | Untrusted plugins |
| Micro-VM | Firecracker / Hyper-V / AVF | ~120 ms | Third-party native code |
| Device passthrough | VFIO / Windows GPU-PV | ~500 ms | Accelerator-heavy agents |

The runtime selects the tier from the tool's declared requirements and the principal's trust
score; the choice is recorded in the step record so it is auditable.

---

## 5. Agentic OS layer

Modules: `aether/runtime/{resources,scheduler,selfheal}.py`.

### 5.1 Predictive resource allocation

`ResourceManager` tracks capacity and utilisation for CPU, memory, I/O and GPU, fits a
short-horizon forecast (exponentially weighted, with a trend term), and admits or throttles
requests:

```
forecast[t+1] = α·observed[t] + (1−α)·forecast[t] + β·(observed[t] − observed[t−1])
pressure      = max over resources of (forecast / capacity)
admit if pressure < 0.85, throttle if < 0.95, reject otherwise
```

Admission decisions and pressure are exposed in `status()` and are used by the scheduler as a
feature. The model is intentionally simple and explainable; a learned forecaster can be dropped
in behind the same interface.

### 5.2 Reinforcement-learning scheduler

`scheduler.py` is a tabular Q-learner over a small, explainable action space of **policies**
rather than raw priorities:

| Element | Definition |
|---|---|
| State | `load bucket × arrival-gap bucket × deadline-pressure bucket × burst-spread bucket` |
| Action | `fifo`, `sjf`, `priority`, `edf`, `rr` |
| Reward | `−(avg_wait / mean_burst) − 2·(missed / n)` |
| Update | standard Q-learning, α=0.25, γ=0.85, ε decayed 0.15→0.05 |

Two safety mechanisms make the learner deployable from day one:

1. **Warm-start heuristic.** A state with fewer than 3 observations uses SJF (or FIFO when all
   bursts are equal), which is never worse than FIFO by construction on the evaluated workload.
2. **Simulation shield.** A learned action only overrides the heuristic if its Q value exceeds
   the heuristic's by a margin **and** the deterministic simulator confirms it has lower average
   wait. The shield bounds regret; the policy can always explain “I chose X because it beat the
   SJF floor in simulation”.

Measured over 40 evaluation batches: **+11.0% average-wait improvement and 14% fewer deadline
misses vs FIFO**, stable across 10–300 training episodes (9.5–13.4% wait improvement).

### 5.3 Predictive maintenance

The runtime samples component health (app shell, scheduler service, kernel helper) and keeps a
short history. A component is marked degrading when its error rate or latency trend crosses a
threshold before it fails. The maintenance loop emits a `maintenance.predicted` event with the
component, the signal and a recommended remedy, so operators can act before users see failure.

### 5.4 Multi-tier self-healing

| Tier | Examples | Remedy | Rollback |
|---|---|---|---|
| App | shell, agent worker | restart worker, reload last checkpoint | restore checkpoint snapshot |
| Service | scheduler, memory, API | restart service, rebuild index, drain queue | revert to last good config |
| Kernel | ring helper, HAL bridge | reset ring, reattach device, fail over to userspace path | unload/reload module, restore previous module version |

`SelfHealingEngine.run_cycle()` walks components in tier order, applies the registered remedy,
records an `Incident`, and escalates if the remedy fails twice. Every remedy has a snapshot
registered before it runs, so `restore()` is always available.

Measured: a seeded app-tier fault is healed in **0.02 ms** of control-plane time (the remedy is
a state transition, not a process restart; process-level restarts are the next tier).

---

## 6. Natural-language interface

Modules: `aether/nlu/{intent,dialogue,interpreter}.py`.

### 6.1 Pipeline and latency budget

```
normalise → language detect → keyword/pattern score → entity extract → slot completion
          → confidence calibration → clarification decision
```

| Stage | Budget | Measured p95 |
|---|---:|---:|
| Normalise + language detect | 2 ms | < 0.01 ms |
| Intent scoring (20 intents) | 15 ms | 0.05 ms |
| Entity extraction (paths, URLs, durations, quoted text, e-mail) | 10 ms | 0.06 ms |
| Slot completion + clarification | 5 ms | 0.02 ms |
| Cache hit path | 1 ms | 0.01 ms |
| **Total** | **100 ms** | **0.23 ms** |

The interpreter caches parses by normalised text, records p50/p95/p99, and reports
`within_budget`. It is deterministic and needs no model download, which is why the runtime works
offline; a transformer classifier can be plugged in as a second scorer without changing the
contract.

### 6.2 Multi-turn disambiguation

When a required slot is missing, the interpreter opens a `ClarificationSession` with a ranked
list of questions. The session:

- asks one question at a time, with a typed slot and a natural-language prompt;
- accepts free text, extracts the value with the same entity extractor, and validates it;
- expires after N turns or a timeout, returning control with a partial interpretation;
- records the exchange in episodic memory so a later turn can reconstruct why it asked.

Example:

```
user: list files
aether: Which directory should I list? (slot: path)
user: docs
aether: [runs fs.list on <sandbox>/docs]
```

### 6.3 Persistent conversational memory

Three layers cooperate:

| Layer | Content | Retrieval |
|---|---|---|
| Working | current session turns, last intent, pending slot | direct |
| Episodic | timestamped events per session | reconstruct + compress |
| Semantic | facts and relations | graph traversal + lexical rank |

Episodic compression keeps the first turn, the last N turns, and any turn containing an entity
or decision, so reconstruction stays bounded while preserving causal anchors.

### 6.4 Multilingual and cultural adaptation

The intent table ships keyword sets for English, Spanish, French, German, Hindi, Tamil, Chinese
and Arabic, plus locale-aware formatting for dates, numbers and currency. Language detection is
lexical and runs in microseconds. Cultural adaptation is expressed as policy defaults (date
order, address form, approval expectations) selected from the locale, not hard-coded in the
engine.

---

## 7. Security framework

Modules: `aether/security/{zerotrust,audit,anomaly,crypto,verification,manager}.py`.

### 7.1 Zero trust at every layer

Every call carries `(principal, action, resource, risk, layer)`. The decision algorithm:

```
1. reject unknown layer
2. reject revoked (principal, action, resource)
3. reject failed device attestation
4. find capability rules matching principal/action/resource/layer (fnmatch)
5. no match → deny (default deny)
6. risk > rule ceiling → deny
7. principal trust < 0.30 → deny
8. risk ≥ HIGH and autonomy in {suggest, supervised} → allow with human approval
9. otherwise allow, attach obligations (explain_decision, record_audit)
```

Risk levels: `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`. Layers: `app`, `agent`, `service`, `kernel`,
`network`. The shipped policy grants read-only introspection broadly, confines writes to the
sandbox, and requires approval for HIGH actions under supervision.

### 7.2 Behavioural anomaly detection with federated learning

`BehavioralAnomalyDetector` keeps per-`(principal, action)` running statistics (Welford) over
latency, step count and confidence. A request is anomalous when its z-score exceeds a threshold
on any feature. Alerts are emitted with the feature and the observed value.

Federation: each device exports only its **statistics**, never raw events. Peers merge updates
with `federated_aggregate()`, which is a weighted merge of means and variances. This gives
cross-device baselines without centralising sensitive traces.

### 7.3 Agent-to-agent encryption

`aether/security/crypto.py` implements the primitives in pure Python so the protocol is testable
without native dependencies:

| Primitive | Implementation | Verified against |
|---|---|---|
| Key agreement | X25519 | RFC 7748 test vectors (`tests/test_security.py`) |
| Key derivation | HKDF-SHA256 | internal vectors |
| AEAD | HMAC-SHA256 keystream + encrypt-then-MAC | round-trip + tamper tests |
| Handshake | ephemeral X25519 → per-direction keys → transcript binding | `Handshake` |
| Forward secrecy | ephemeral keys per session; no long-term key reuse | design |

Production swaps the AEAD for AES-256-GCM or ChaCha20-Poly1305 via the same `SecureSession`
interface. Measured handshake (both sides, pure Python): **p50 11 ms**; with a native backend the
budget is < 1 ms.

### 7.4 Audit chain

Every decision appends an entry:

```
entry_hash = SHA256(prev_hash ‖ seq ‖ ts ‖ principal ‖ action ‖ resource ‖ risk ‖ outcome ‖ reason)
```

`verify()` recomputes the chain and returns `(intact, first_bad_seq)`. Tampering with any field
breaks verification at that entry. The runtime exposes the entry count and the first bad
sequence in `health()`, and the test suite tampers with a log to prove detection.

### 7.5 Formal verification

`security/verification.py` models the policy state machine as a finite transition system and
explores its reachable state space exhaustively (93 states in the current model), checking
invariants such as:

- no `CRITICAL` action is reachable without an approval or an autonomous principal;
- a revoked capability cannot be re-entered;
- a denied principal cannot transition to allowed without a policy change;
- audit append is total (every allowed transition has a recorded entry).

The same check gates code patches (§11). This is a reference model, not a proof of the C
implementation; the roadmap includes a refinement proof (F*/Coq) for the kernel-side policy
enforcement in year two.

---

## 8. Memory system

Modules: `aether/memory/{store,episodic,semantic,procedural,sync}.py`.

### 8.1 Storage

SQLite in WAL mode, four tables:

```sql
episodes(id, ts, session, actor, kind, content, meta, embedding_hint)
facts(subject, predicate, object, confidence, source, ts)
skills(name, description, steps, success, failure, version, updated)
checkpoints(id, ts, label, payload)
```

Indexes on `(session, ts)`, `(subject)`, `(object)`, and a lexical index for retrieval. The
store is a single file, so backup and cross-device transfer are trivial.

### 8.2 Episodic memory

Records `(session, actor, kind, content)`. Supports:

- `reconstruct(session)` → chronological timeline;
- `compress(session)` → bounded summary preserving first/last/decision turns;
- `search(query)` → ranked hits used by the memory agent.

### 8.3 Semantic memory

A triple store with confidence and provenance. `remember(s, p, o)` upserts, `about(s)` returns
facts, `neighbors(s, depth)` performs bounded BFS, and `to_context(query)` renders the top-k
facts for prompt injection. Contradictions are kept with their confidence rather than
overwritten, so the reasoner can see disagreement.

### 8.4 Procedural memory

A skill is `(name, description, steps, success, failure, version)`. The executor reinforces a
skill after a successful run and penalises it after a failure. The planner multiplies hypothesis
confidence by the skill's success rate, which is how the system gets better at repeated tasks
without retraining a model. Skills can be exported and shared through the marketplace.

### 8.5 Cross-memory inference and RAG

Retrieval-augmented generation is assembled from all three stores:

```
score = 0.5·lexical(query, episode) + 0.3·graph_distance(query, fact) + 0.2·skill_match(query)
context = compress(top_episodes) ‖ render(top_facts) ‖ render(top_skills)
```

Cross-memory inference examples:

- an episode mentioning “launch” is linked to the semantic fact `launch.date = 2026-09-01`;
- a skill that repeatedly fails on a file type produces a semantic fact about that limitation;
- a semantic contradiction raises a clarification question instead of guessing.

### 8.6 Cross-device synchronisation

`export_bundle(store, device)` produces a versioned JSON bundle of episodes, facts, skills and
checkpoints, with counts and a device identity. `import_bundle` merges idempotently by primary
key. The bundle is signed in transit by the agent-to-agent session (§7.3); the receiving runtime
rejects unknown versions.

Measured sync round-trip is covered by `tests/test_runtime.py::test_state_sync_between_devices`.

---

## 9. SDK and API

Modules: `aether/sdk/{definition,marketplace}.py`, `aether/api/{server,client}.py`.

### 9.1 Declarative agent definition

```json
{
  "name": "data_analyst",
  "description": "Profiles CSV files and summarises findings",
  "version": "1.0.0",
  "author": "Aether Labs",
  "tools": ["fs.read", "data.profile", "text.summarise"],
  "limits": {"max_calls": 12, "max_seconds": 30, "max_bytes": 1048576},
  "autonomy": "supervised",
  "prompt": "You are a careful data analyst."
}
```

`AgentDefinition.validate()` rejects unknown tools, empty tool lists, invalid limits and unsafe
names. `build_agent()` produces a `SandboxedAgent` that enforces the tool allow-list at call
time — a definition cannot escape its declared capabilities even if the planner asks for more.

### 9.2 Sandboxed execution

| Control | Enforcement |
|---|---|
| Tool allow-list | `SandboxedAgent.execute` rejects anything not declared |
| Call budget | `max_calls` counter per run |
| Time budget | `max_seconds` deadline checked between steps |
| Byte budget | tool-level payload limit |
| Filesystem | sandbox root + policy resource glob |
| Process | no shell, no `eval`, no network unless `net.fetch` is declared |

### 9.3 Capability discovery and negotiation

`AgentRegistry.capability_index()` maps each tool to the agents that provide it. A caller can:

- ask which agent provides a capability (`registry.resolve("text.summarise")`);
- request a capability and receive a ranked list of providers with trust and cost;
- negotiate limits (calls, time, bytes) before execution; the tighter of caller and provider
  limits wins.

This is what makes multi-agent composition work without hard-coded wiring.

### 9.4 Marketplace

`Marketplace` ships a signed catalogue (HMAC-SHA256 over the canonical definition). Install
verifies the signature, validates the definition, copies it into the plugin directory, and
registers the agent. Tampering with a listing invalidates the signature and the install fails.

Revenue model (implemented as accounting, not payments):

| Party | Share |
|---|---:|
| Author | 70% |
| Platform (hosting, review, distribution) | 30% |

`revenue_report()` returns gross, platform and per-author totals; the reference listing price is
$4.99.

### 9.5 HTTP API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness + component health (public) |
| GET | `/api/status` | full runtime status |
| POST | `/api/ask` | run a request (`{"text": ..., "approve": bool}`) |
| GET | `/api/agents` | agent and tool inventory |
| GET | `/api/catalogue` | marketplace listings |
| POST | `/api/install` | install a plugin |
| GET | `/api/search?q=` | memory search |
| GET/POST | `/api/sync/export`, `/api/sync/import` | cross-device state |
| GET | `/api/openapi.json` | machine-readable schema |
| GET | `/` | web console |

Bearer-token authentication is optional; when set, every endpoint except `/api/health` requires
it. The server is `ThreadingHTTPServer` with per-request error isolation; a failing request never
kills the process.

---

## 10. Hardware abstraction

Modules: `aether/hal/{device,dispatcher,precision}.py`.

### 10.1 Device model

```python
Device(
    id, kind,                     # cpu | gpu | npu | tpu | neuromorphic | fpga
    flops={precision: TFLOPS},    # per-precision throughput
    memory_gb, bandwidth_gbps,
    power_w, latency_us,
    capabilities={dense, sparse, tensor, always-on, deterministic},
    vendor,
)
```

Discovery merges static CPU detection with environment/probe hooks (`AETHER_GPU`,
`AETHER_NPU`, `AETHER_NEUROMORPHIC`, `TPU_NAME`), so the same code path works on a laptop, a
phone and a cloud node.

### 10.2 Placement

For each candidate device:

```
precision = fastest precision inside the accuracy budget (and deterministic if required)
compute_s = flops / throughput(precision)
memory_s  = memory_gb / bandwidth_gbps
latency   = compute_s + memory_s + device.latency_us
energy    = power_w · latency · energy_factor(precision)

score = w_latency·(latency / SLA) + w_energy·(energy / budget) + 0.15·load
        + 2.0 if SLA missed + 1.0 if energy budget exceeded
```

Power modes:

| Mode | Latency weight | Energy weight | Typical choice |
|---|---:|---:|---|
| `eco` | 0.10 | 0.90 | NPU |
| `balanced` | 0.60 | 0.40 | GPU |
| `performance` | 0.95 | 0.05 | GPU/TPU |

Measured for a 1 GFLOP inference: eco → NPU at **1111 GFLOP/J**, balanced/performance → GPU at
256 GFLOP/J, CPU-only at 85 GFLOP/J (**13× ratio**).

### 10.3 Precision selection

| Precision | Speedup | Accuracy risk | Energy factor | Deterministic |
|---|---:|---:|---:|---|
| fp32 | 1.0× | 0.0% | 1.00 | yes |
| bf16 | 1.9× | 0.2% | 0.62 | yes |
| fp16 | 2.0× | 0.1% | 0.60 | no |
| int8 | 4.0× | 1.0% | 0.35 | yes |
| int4 | 8.0× | 5.0% | 0.22 | no |

The selector picks the fastest option inside the caller's accuracy budget; if the budget or
determinism requirement forbids all fast options, it returns the fastest *safe* option and
explains why. This is the mechanism behind the determinism invariant.

### 10.4 Horizontal scaling

| Tier | Devices | Placement source | Sync |
|---|---|---|---|
| Phone | CPU + NPU + GPU | local probe | peer-to-peer bundle |
| Laptop/desktop | CPU + dGPU + NPU | local probe | peer-to-peer or LAN |
| Edge node | CPU + accelerators | local probe + cluster hints | cluster controller |
| Cloud region | heterogeneous pool | scheduler service | replicated memory store |

The dispatcher interface is identical at every tier; only the device registry and the transport
change. Workloads can be split across devices by calling `place()` per sub-workload and
aggregating results, which is how a single request can use an NPU for embedding and a GPU for
generation.

---

## 11. Update and evolution

Modules: `aether/update/{verify,manager}.py`.

### 11.1 Pipeline

```
propose → static AST audit → formal policy check → sign → stage → cohort rollout → health gate
             │                    │                                  │
             └─ reject            └─ reject                          └─ rollback
```

### 11.2 Static audit

`verify_source` parses the patch and rejects:

- imports outside a safe allow-list (`math`, `json`, `re`, `dataclasses`, `typing`, ...);
- forbidden modules (`os`, `sys`, `subprocess`, `socket`, `ctypes`, `pickle`, ...);
- forbidden names (`eval`, `exec`, `compile`, `__import__`);
- dunder attribute access (`x.__class__`, `__globals__`);
- dynamic attribute writes and network calls.

The patch is also required to parse and to define at least one function.

### 11.3 Formal gate

The same finite-state model from §7.5 must verify before a patch can be staged. This prevents a
patch from being rolled out while the policy machine has a reachable violation.

### 11.4 Signed staged rollout

Releases are signed with HMAC-SHA256 over `(version, channel, artifact_hash, notes)`. Rollout
walks cohorts (default 5% → 25% → 100%); each cohort runs a health gate. A failing gate triggers
an automatic rollback, recorded in history, and the running version is unchanged.

### 11.5 Human-in-the-loop

Critical patches (kernel, policy, crypto) are marked `critical=True` and cannot be applied
without an explicit `approve=True`. The approval is recorded in the audit log with the patch id,
the diff hash and the approver principal.

Measured: patch verification gate **0.90 ms**, formal model check **0.79 ms** — fast enough to
run on every patch, not just at release time.

---

## 12. Determinism, explainability, scaling

### 12.1 Determinism

| Mechanism | Guarantee |
|---|---|
| Deterministic precision filter | fp16/int4 refused when the workload asks for reproducibility |
| Deterministic planner | no sampling; hypothesis order is total and stable |
| Seeded scheduler | Q-learning RNG is seeded; simulation shield is deterministic |
| Ordered audit | append-only chain with monotonic sequence |
| Replayable channel | strict sequence numbers; duplicates rejected |
| Sandbox | no ambient time/network unless declared |

For safety-critical workloads the runtime exposes a `deterministic` execution profile: fixed
precision, no exploratory scheduler action, no network tools, and a recorded seed. The result is
reproducible given the same inputs and device.

### 12.2 Explainability

Every result includes:

- `intent` and `confidence`;
- `hypothesis` (the chosen plan) and `alternatives` (rejected plans with reasons);
- `records` (per-step tool, agent, outcome, policy reason);
- `explanation` (natural-language rationale);
- `pending_approval` (when a human gate blocked execution).

The `explain` intent replays the last decision. The audit log makes the same information
available after the fact.

### 12.3 Horizontal scaling

- **Stateless control plane.** Planning and policy are pure functions of the request + memory
  snapshot; any node can serve any request.
- **Shared memory store.** SQLite for a single device; the store interface is the seam for
  Postgres/object storage in a cluster.
- **Partitioned devices.** The HAL registry is per-node; a cluster scheduler can aggregate
  placements.
- **Bounded fan-out.** Orchestrator depth and child count are capped, so a request cannot
  explode into unbounded sub-agents.
- **Backpressure.** Admission control rejects at 95% pressure instead of degrading.

---

## 13. Feasibility: roadmap, risks, hardware

### 13.1 24-month roadmap (summary)

| Quarter | Theme | Exit criteria |
|---|---|---|
| Q1 | Core hardening | 1.0 API freeze, 200+ tests, Rust `SecureChannel` + `Dispatcher`, reproducible benchmarks in CI |
| Q2 | Windows + Android bridges | Signed KMDF driver on Win11, AIDL service on Android 14, end-to-end ring on both |
| Q3 | Linux + macOS bridges | io_uring/eBPF module, EndpointSecurity extension, sandbox conformance suite |
| Q4 | Model integration | Pluggable local LLM (GGUF/ONNX), embedding index, RAG eval harness, fallback to heuristics |
| Q5 | Multi-device | Signed state sync over A2A sessions, conflict resolution, device mesh discovery |
| Q6 | Marketplace + SDK 1.0 | Third-party agents, revenue accounting, review pipeline, sandbox escape bounty |
| Q7 | Formal + safety | Refinement proof of kernel policy enforcement, deterministic profile certification |
| Q8 | Scale + GA | Cluster scheduler, cloud tier, 1.0 release, LTS support policy |

Detailed milestones, deliverables and risks: [`ROADMAP.md`](ROADMAP.md).

### 13.2 Critical challenges and mitigations

| # | Challenge | Why it is hard | Mitigation |
|---|---|---|---|
| 1 | Kernel ABI stability across OS versions | NT and Linux internal APIs change | Versioned bridge contract, capability probing at load, CI against LTS kernels + Win11 builds |
| 2 | Sub-100 ms NLU without a cloud model | Large models are slow on device | Deterministic fast path (measured 0.2 ms) + optional model scorer; cache; budget enforcement |
| 3 | Safe self-modification | Generated code can be malicious or wrong | AST allow-list, formal gate, signed staging, cohort rollout, automatic rollback, HITL for critical |
| 4 | Cross-device state conflicts | Concurrent edits on two devices | Versioned bundles, last-writer-wins per record with conflict log, CRDT path for skills |
| 5 | Determinism with accelerators | Vendor kernels are non-deterministic | Deterministic precision filter, refuse unsupported devices, record device+driver versions |
| 6 | Formal verification cost | Full kernel proof is expensive | Verify the reference policy model now; refinement proof scoped to the enforcement shim |
| 7 | Federated anomaly privacy | Statistics can leak behaviour | Export aggregates only, add noise floor, minimum cohort size, no raw traces |
| 8 | Marketplace supply chain | Third-party agents are untrusted | Signed listings, sandbox tiers, capability allow-list, review + revocation list |
| 9 | Energy/performance tradeoff | Accelerator choice is workload-dependent | Measured placement model, power modes, per-workload SLA and energy budget |
| 10 | Python performance ceiling | GIL and interpreter overhead | Narrow hot interfaces, Rust rewrite path, process-per-agent option, measured budgets |

### 13.3 Minimum viable hardware

| Tier | CPU | RAM | Storage | Accelerator | OS |
|---|---|---|---|---|---|
| **Consumer phone** | 4× Cortex-A78 class | 6 GB | 64 GB | NPU ≥ 5 TOPS (optional) | Android 12+ |
| **Consumer PC** | 4 cores / 8 threads | 8 GB | 128 GB | integrated GPU; NPU optional | Windows 11 22H2+, macOS 13+, Ubuntu 22.04+ |
| **Prosumer** | 8 cores | 16 GB | 512 GB | dGPU 8 GB or NPU ≥ 40 TOPS | same |
| **Enterprise edge** | 16 cores | 64 GB | 2 TB | 1–4 accelerators, ECC | Linux LTS / Windows Server 2022+ |
| **Cloud region** | autoscaled | autoscaled | object store | heterogeneous pool | Kubernetes / bare metal |

The reference runtime itself runs in ~40 MB RSS with no model; a local 7B model needs ~8 GB
(quantised) and is optional.

---

## 14. Non-goals

- **Not a bootloader or a replacement kernel.** AETHER integrates with existing kernels; it
  does not reimplement memory management or device drivers.
- **Not a cloud-only product.** The core must work offline; cloud is an optional scaling tier.
- **Not an unconstrained autonomous agent.** High-risk actions are gated by policy and, by
  default, by a human.
- **Not a model vendor.** The runtime is model-agnostic; the default is deterministic
  heuristics, and a local model is a plug-in.
- **Not a certification claim.** The formal model verifies the reference policy machine, not a
  shipping kernel binary. Certification is a roadmap item, not a present claim.
