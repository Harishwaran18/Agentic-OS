# ADR 0002 — Python reference runtime first, Rust hot path second

- **Status:** accepted
- **Date:** 2026-11-20
- **Deciders:** runtime maintainers

## Context

The hard parts of an agentic OS are semantics: policy decisions, planning, backtracking,
memory consistency, audit integrity, cross-device sync. These must be reviewable by security and
product people, testable on any laptop, and changeable quickly while the design is still moving.

A C++/Rust-first implementation would be faster but would slow down the design loop, exclude
contributors, and make the security review harder during the period when the model is least
stable.

## Decision

1. Ship a **dependency-free Python reference runtime** as the normative implementation of the
   semantics.
2. Isolate performance-critical seams behind narrow interfaces:
   - `SecureChannel` (frame codec + MAC),
   - `Dispatcher` (placement scoring),
   - `MemoryStore` (SQLite),
   - `PolicyEngine` (decision function).
3. Reimplement those seams in Rust behind the same interfaces, starting Q1 of year one, with
   **differential testing** against the Python reference.
4. Python remains the reference for semantics and the fallback when the native module is absent.

## Consequences

**Positive**

- Zero-dependency install; runs on a phone, a CI runner and a laptop identically.
- Security review can read the policy and audit code directly.
- Contributors can change behaviour without a toolchain.
- Benchmarks are honest about the interpreter's cost, which motivates the Rust work.

**Negative**

- Pure-Python crypto is not constant-time and X25519 is ~2.5 ms per operation.
- Throughput is bounded by the GIL for CPU-bound work.
- Two implementations must stay in sync during the transition.

**Mitigations**

- Native crypto backend is a documented production requirement.
- Differential tests compare Rust and Python on randomised inputs before the default switches.
- The Rust work is scoped to four seams, not a rewrite.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Rust-only from day one | Slower design iteration; higher contributor barrier during unstable design |
| C++ core | Memory-safety risk in the security-critical path |
| Python with C extensions everywhere | Build complexity on four platforms; harder review |
