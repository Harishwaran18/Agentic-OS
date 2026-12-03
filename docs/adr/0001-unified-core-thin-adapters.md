# ADR 0001 — One platform-agnostic core, thin per-OS adapters

- **Status:** accepted
- **Date:** 2026-11-18
- **Deciders:** runtime and platform maintainers

## Context

AETHER must run on Android, Windows, macOS and Linux. The obvious approach is a port per
platform, or a lowest-common-denominator abstraction that hides kernel differences. Both fail:
ports duplicate the agent, policy and memory logic four times; a leaky abstraction forces
`if os == ...` branches into the core and makes behaviour diverge silently.

We need a structure where the semantics are shared and only the mechanical translation differs.

## Decision

1. The core (`aether/{core,nlu,agents,memory,security,hal,sdk,update,api}`) contains **no OS
   conditionals**.
2. Platform differences are expressed as **data** in a `PlatformAdapter`:
   - `syscall_table`: canonical → native call names;
   - `sandbox()`: mechanism descriptor;
   - `kernel_transport()`: ring type, entries, isolation, latency budget;
   - `roots()`, `power_state()`, `translate_*()`.
3. A small number of adapter classes live in `aether/platform_adapters/`; selection happens once
   in `core/platform.py`.
4. Any behaviour that cannot be expressed as data must be added to the adapter interface, not
   branched in the core.
5. The share of platform-specific code is a tracked metric with a hard budget of 15%.

## Consequences

**Positive**

- One test suite covers all platforms; a bug fixed once is fixed everywhere.
- Adding a platform means implementing a descriptor and a driver, not porting an agent stack.
- The measured platform-specific share is 2.37%, leaving headroom for driver glue.

**Negative**

- The adapter interface can lag a platform feature (e.g. a new sandbox primitive); the core
  cannot use it until the interface grows.
- Adapter descriptors can drift from driver reality; the conformance suite is mandatory.

**Mitigations**

- Parity is measured in `benchmarks/run.py` (100% required).
- `platform/<os>/README.md` documents the driver contract each adapter assumes.
- New adapter fields are additive and defaulted, so old adapters keep working.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Separate ports per OS | 4× duplication; divergent policy and memory semantics |
| POSIX-only core with translation shims | Windows NT is not POSIX; shims leak into the core |
| WebAssembly sandbox for everything | Cannot drive kernel-adjacent capabilities or accelerators natively |
