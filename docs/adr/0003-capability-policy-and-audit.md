# ADR 0003 — Capability policy on every call, hash-chained audit

- **Status:** accepted
- **Date:** 2026-11-22
- **Deciders:** security maintainers

## Context

An agent runtime executes actions chosen by a model. The model is untrusted: it can be confused
by prompt injection, hallucinate a tool, or be manipulated by content it reads. A per-session
"allow the agent" decision is too coarse; a sandbox alone does not express intent or risk.

We need an authorisation model that is (a) enforced on every action, (b) explainable to a user,
(c) auditable after the fact, and (d) simple enough to verify formally.

## Decision

1. **Capability-based, default deny.** A decision is a function of
   `(principal, action, resource, risk, layer)`. Rules are glob patterns with a risk ceiling.
2. **Risk tiers** `LOW < MEDIUM < HIGH < CRITICAL`, with a trust floor of 0.30.
3. **Human approval** for `risk ≥ HIGH` when autonomy is `suggest` or `supervised`.
4. **Obligations** on allow: `explain_decision`, `record_audit`.
5. **Hash-chained audit** of every decision:
   `entry_hash = SHA256(prev_hash ‖ seq ‖ ts ‖ principal ‖ action ‖ resource ‖ risk ‖ outcome ‖ reason)`.
6. **Formal model** of the policy machine, exhaustively checked, used as a merge gate.
7. **Approval is final.** The executor must not fall back to a weaker plan after an approval
   gate; doing so would silently bypass the human.

## Consequences

**Positive**

- A compromised model cannot exceed the principal's capability ceiling.
- Users can see exactly why an action was allowed, denied or paused.
- Tampering with the audit log is detectable.
- The state machine is small enough to verify exhaustively.

**Negative**

- Policy administration is real work; a bad rule can block legitimate flows.
- Glob matching on resources can be surprising; documentation and tests are required.
- The audit chain detects tampering but not truncation without an external checkpoint.

**Mitigations**

- A default policy ships with least-privilege grants and is covered by tests.
- `security.status()` exposes rule count and decision counters.
- Operators are told to export checkpoints (see `SECURITY.md`).

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Allow-list per session | Too coarse; cannot express per-resource risk |
| Sandbox only | Confines damage but does not express intent or approval |
| Model-based guardrails | Probabilistic; not a security boundary |
| Signed action logs only | Detection without prevention |
