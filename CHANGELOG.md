# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.9.0] — “Helios” — 2026-12-03

First public reference release. Everything below is implemented, tested and benchmarked.

### Added

- **Runtime** — `AetherRuntime` with `start`, `ask`, `health`, `status`, `export_state`,
  `import_state`; synchronous control plane with per-request explanation.
- **Platform core** — detection for Linux, Android, Windows and macOS; 12 canonical syscalls
  with per-OS translation tables; sandbox and transport descriptors.
- **Kernel channel** — HMAC-SHA256 authenticated frames, strict sequence numbers, replay and
  tamper rejection, per-channel p50/p99 latency counters.
- **NLU** — 20 intents, entity extraction, slot completion, clarification sessions, lexical
  language detection for eight languages, parse cache, <100 ms budget enforcement.
- **Agents** — 8 built-in agents, 20 typed tools, hierarchical orchestrator with scoped child
  registries, planner with ranked hypotheses and confidence scoring, executor with backtracking
  and approval gates.
- **Memory** — episodic, semantic (triple store with BFS), procedural (skill success tracking),
  checkpoints, ranked search, signed cross-device sync bundles.
- **Security** — capability policy with risk ceilings and trust floor, hash-chained audit log,
  Welford anomaly detection with federated aggregation, X25519 + HKDF + AEAD sessions,
  exhaustive reference-model verification (93 states).
- **Agentic OS services** — predictive resource manager with admission control, tabular
  Q-learning scheduler with heuristic warm start and simulation shield, three-tier self-healing
  with snapshots and rollback.
- **HAL** — heterogeneous device registry (CPU/GPU/NPU/TPU/neuromorphic), SLA- and energy-aware
  placement, power modes, precision selection with accuracy and determinism budgets.
- **SDK** — declarative agent definitions, sandboxed execution with call/time/byte budgets,
  capability discovery, signed marketplace with 70/30 revenue accounting.
- **Updates** — AST allow-list audit, formal policy gate, signed releases, 5%→25%→100% cohort
  rollout with automatic rollback, critical-patch human approval.
- **API** — HTTP JSON server with optional bearer auth, Python client, OpenAPI document,
  single-file web console.
- **CLI** — `chat`, `ask`, `status`, `health`, `agents`, `catalogue`, `install`, `sync`, `serve`,
  `bench`, `demo`.
- **Benchmarks** — reproducible suite covering latency, throughput, autonomy, scheduler, HAL,
  parity, security and self-healing; committed results.
- **Docs** — architecture, comparison, 24-month roadmap, security policy, SDK guide, benchmark
  methodology, four ADRs, per-platform integration specs.
- **VM harness** — `vm/run_demo.py` boots Alpine Linux in QEMU, mounts the repository over 9p,
  runs the demo and calls the guest HTTP API from the host.

### Security

- Default deny policy; every tool call authorised and audited.
- HIGH/CRITICAL actions require human approval under supervision.
- Writes confined to the sandbox root.
- Marketplace listings signature-verified.
- Critical patches cannot be applied without explicit approval.

### Fixed

- Windows: policy resource paths are normalised before glob matching, and zero time budgets are
  enforced instead of silently ignored.
- Windows: all text file IO pins UTF-8, and the CLI and benchmark runner reconfigure console
  output, so arrows and box drawing characters no longer raise `UnicodeEncodeError`.
- Language detection is on by default (`language = "auto"`); the previous `"en"` default pinned
  every request to English.
- `install <listing>` fills the plugin slot without requiring the word "plugin", so the approval
  gate and install run directly.
- A recall request is no longer stored as an episode before it is answered, so memory recall
  stops returning the query itself as the top hit.
- CI runs without a run-level concurrency group and with a 30 minute job timeout, so one
  unschedulable matrix leg cannot block later runs.

### Known limitations

- Kernel bridges are specifications and stubs; no signed driver ships in 0.9.
- Cryptography is pure Python and not constant-time; use a native backend in production.
- The default planner uses deterministic heuristics; a local model backend is a Q4 roadmap item.
- Cross-device sync is last-writer-wins with a conflict log; CRDTs are future work.

[0.9.0]: https://github.com/Harishwaran18/Agentic-OS/releases/tag/v0.9.0
