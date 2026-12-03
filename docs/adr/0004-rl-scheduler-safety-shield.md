# ADR 0004 — RL scheduler with a heuristic floor and a simulation shield

- **Status:** accepted
- **Date:** 2026-11-25
- **Deciders:** runtime maintainers

## Context

A learned scheduler can beat static policies, but early in training it can be worse than FIFO.
Shipping a scheduler that regresses user-visible latency while it learns is unacceptable, and a
black-box policy is hard to explain when a request is slow.

We need exploration during training without exposing production traffic to it.

## Decision

1. Learn over a **small action space of named policies** (`fifo`, `sjf`, `priority`, `edf`, `rr`)
   rather than raw priorities. Each action is explainable.
2. State is a coarse bucket of load, arrival gap, deadline pressure and burst spread.
3. **Heuristic floor:** a state with fewer than 3 observations uses SJF (FIFO when all bursts
   are equal). SJF is never worse than FIFO on the evaluated workload.
4. **Simulation shield:** a learned action only overrides the floor if its Q value exceeds the
   floor's by a margin **and** the deterministic simulator confirms lower average wait.
5. Exploration happens only during `learn()`; `suggest()` is greedy and shielded.

## Consequences

**Positive**

- The deployed policy is never worse than the floor by construction (the shield checks it).
- Measured improvement is stable: +9.5% to +13.4% average wait, 13–15% fewer deadline misses,
  across 10–300 training episodes.
- Every decision can be explained as “policy X, chosen because it beat SJF in simulation”.

**Negative**

- The shield runs a simulation per decision; cost is O(n log n) for n jobs, negligible at the
  batch sizes involved (10–50).
- The learned ceiling is bounded by the action space; a policy outside the set cannot be
  discovered.
- The floor can mask a genuinely better learned policy that the Q table underestimates.

**Mitigations**

- Batch sizes are capped; the shield is skipped above 200 jobs (falls back to the floor).
- The action space can be extended with new named policies without changing the learner.
- Offline evaluation reports the gap between learned and floor so regressions are visible.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Pure Q-learning over priorities | Unexplainable, unbounded action space, unsafe early |
| Always SJF | Simple but leaves measurable gains on the table |
| Offline-trained model only | Cannot adapt to a device's actual workload mix |
| No shield, trust the Q table | Observed negative improvement at 60–120 episodes |
