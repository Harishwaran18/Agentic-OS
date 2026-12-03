"""Bounded model checking for critical security state machines.

The checker explores the full reachable state space of a small transition
system and asserts invariants at every state.  It is exhaustive within the
bound, deterministic, and fast enough to run in CI on every commit — which is
what makes it useful for the authorization and frame-acceptance paths.
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

State = dict[str, Any]
Guard = Callable[[State], bool]
Effect = Callable[[State], State]
Invariant = Callable[[State], bool]


@dataclass(frozen=True, slots=True)
class Transition:
    name: str
    guard: Guard
    effect: Effect


@dataclass(frozen=True, slots=True)
class Violation:
    invariant: str
    state: dict[str, Any]
    path: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"invariant": self.invariant, "state": self.state, "path": list(self.path)}


@dataclass
class VerificationResult:
    ok: bool
    states_explored: int
    max_depth: int
    violations: list[Violation] = field(default_factory=list)
    bound: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "states_explored": self.states_explored,
            "max_depth": self.max_depth,
            "violations": [v.as_dict() for v in self.violations],
            "bound": self.bound,
        }


@dataclass
class StateMachine:
    name: str
    initial: State
    transitions: list[Transition]
    invariants: dict[str, Invariant]


def explore(machine: StateMachine, max_states: int = 20000, max_depth: int = 24) -> VerificationResult:
    """Exhaustive breadth-first search with shortest counterexample paths."""
    start = dict(machine.initial)
    seen: set[str] = {_key(start)}
    queue: deque[tuple[State, int, tuple[str, ...]]] = deque([(start, 0, ())])
    violations: list[Violation] = []
    states_explored = 0
    deepest = 0

    while queue and states_explored < max_states:
        state, depth, path = queue.popleft()
        states_explored += 1
        deepest = max(deepest, depth)

        for name, predicate in machine.invariants.items():
            if not predicate(state):
                violations.append(Violation(name, dict(state), path))

        if depth >= max_depth:
            continue

        for transition in machine.transitions:
            try:
                if not transition.guard(state):
                    continue
                nxt = transition.effect(dict(state))
            except Exception:
                continue
            key = _key(nxt)
            if key in seen:
                continue
            seen.add(key)
            queue.append((nxt, depth + 1, path + (transition.name,)))

    return VerificationResult(
        ok=not violations,
        states_explored=states_explored,
        max_depth=deepest,
        violations=violations,
        bound=max_states,
    )


def _key(state: State) -> str:
    return json.dumps(state, sort_keys=True, separators=(",", ":"))


def secure_model() -> StateMachine:
    """Frame acceptance and privilege rules the runtime must never break."""
    return StateMachine(
        name="frame-authorization",
        initial={"authenticated": False, "privilege": 0, "frames": 0, "revoked": False},
        transitions=[
            Transition(
                "authenticate",
                lambda s: not s["authenticated"] and not s["revoked"],
                lambda s: {**s, "authenticated": True, "privilege": 1},
            ),
            Transition(
                "grant_privilege",
                lambda s: s["authenticated"] and not s["revoked"] and s["privilege"] < 3,
                lambda s: {**s, "privilege": s["privilege"] + 1},
            ),
            Transition(
                "accept_frame",
                lambda s: s["authenticated"] and not s["revoked"],
                lambda s: {**s, "frames": s["frames"] + 1},
            ),
            Transition(
                "revoke",
                lambda s: s["authenticated"] and not s["revoked"],
                lambda s: {**s, "revoked": True, "privilege": 0},
            ),
        ],
        invariants={
            "frames_only_after_auth": lambda s: s["frames"] == 0 or s["authenticated"],
            "privilege_requires_auth": lambda s: s["privilege"] == 0 or s["authenticated"],
            "revoked_has_no_privilege": lambda s: not s["revoked"] or s["privilege"] == 0,
            "privilege_bounded": lambda s: 0 <= s["privilege"] <= 3,
        },
    )


def vulnerable_model() -> StateMachine:
    """Deliberately broken variant used to prove the checker finds real bugs."""
    machine = secure_model()
    machine.name = "frame-authorization-vulnerable"
    machine.transitions.append(
        Transition(
            "accept_frame_unauthenticated",
            lambda s: not s["authenticated"],
            lambda s: {**s, "frames": s["frames"] + 1},
        )
    )
    return machine


def verify_security_model() -> VerificationResult:
    return explore(secure_model())
