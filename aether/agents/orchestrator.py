"""Hierarchical orchestration.

A parent orchestrator plans and executes a goal.  A ``agent.delegate`` step
hands a sub-goal to a child orchestrator with its own agent subset, its own
plan and its own confidence score.  The tree is explicit and inspectable:
every level reports the hypothesis it chose, why, and how confident it was.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from aether.agents.base import AgentContext
from aether.agents.executor import Executor
from aether.agents.planner import Planner, Reasoner
from aether.agents.registry import AgentRegistry
from aether.nlu.intent import Interpretation


@dataclass
class OrchestrationResult:
    ok: bool
    output: Any
    confidence: float
    explanation: str
    intent: str = ""
    language: str = "en"
    steps: list[dict[str, Any]] = field(default_factory=list)
    alternatives: list[tuple[str, float]] = field(default_factory=list)
    pending_approval: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    latency_ms: float = 0.0
    backtracks: int = 0
    level: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "output": self.output,
            "confidence": round(self.confidence, 3),
            "explanation": self.explanation,
            "intent": self.intent,
            "language": self.language,
            "steps": self.steps,
            "alternatives": [(name, round(score, 3)) for name, score in self.alternatives],
            "pending_approval": self.pending_approval,
            "error": self.error,
            "latency_ms": round(self.latency_ms, 2),
            "backtracks": self.backtracks,
            "level": self.level,
        }


class Orchestrator:
    def __init__(
        self,
        name: str,
        registry: AgentRegistry,
        memory: Any,
        security: Any,
        bus: Any = None,
        level: int = 0,
        max_retries: int = 1,
    ) -> None:
        self.name = name
        self.registry = registry
        self.memory = memory
        self.security = security
        self.bus = bus
        self.level = level
        self.planner = Planner(memory)
        self.reasoner = Reasoner()
        self.executor = Executor(registry, max_retries=max_retries)
        self.children: dict[str, "Orchestrator"] = {}
        self.handled = 0
        self.confidences: list[float] = []

    # -- hierarchy --------------------------------------------------------
    def spawn(self, name: str, agents: list[Any], max_retries: int = 1) -> "Orchestrator":
        child = Orchestrator(
            name=name,
            registry=AgentRegistry(agents),
            memory=self.memory,
            security=self.security,
            bus=self.bus,
            level=self.level + 1,
            max_retries=max_retries,
        )
        self.children[name] = child
        return child

    # -- execution --------------------------------------------------------
    def handle(self, goal: str, interp: Interpretation, ctx: AgentContext) -> OrchestrationResult:
        started = time.perf_counter()
        self.handled += 1
        self._emit("agent.plan.start", goal=goal, intent=interp.intent, level=self.level)

        if interp.intent == "cancel":
            return OrchestrationResult(
                ok=True,
                output="Cancelled.",
                confidence=0.99,
                explanation="cancel intent detected; nothing was executed",
                intent=interp.intent,
                language=interp.language,
                level=self.level,
                latency_ms=(time.perf_counter() - started) * 1000,
            )

        plan = self.planner.plan(goal, interp)
        ctx.extra.setdefault("sub_orchestrators", self.children)
        outcome = self.executor.run(plan, ctx)

        best = plan.best
        explanation_lines = [self.reasoner.explain(plan)]
        for record in outcome.records:
            explanation_lines.append(
                f"  step {record.step_id} [{record.agent}] {record.tool}: "
                f"{'ok' if record.ok else 'failed'} ({record.duration_ms:.1f} ms) — {record.policy}"
            )
        explanation_lines.append(
            f"final confidence {outcome.confidence:.2f} after {outcome.backtracks} backtrack(s)"
        )
        explanation = "\n".join(explanation_lines)

        if outcome.ok:
            self.memory.record(
                ctx.session_id,
                f"agent:{self.name}",
                "result",
                _summarise_output(interp.intent, outcome.output),
                salience=0.65,
                meta={"intent": interp.intent, "confidence": outcome.confidence, "steps": len(outcome.records)},
            )
            self._emit("agent.plan.done", ok=True, confidence=outcome.confidence, level=self.level)
        else:
            self._emit("agent.plan.failed", error=outcome.error, level=self.level)

        self.confidences.append(outcome.confidence)
        alternatives = [(h.name, h.confidence) for h in plan.ordered() if h is not best]
        return OrchestrationResult(
            ok=outcome.ok,
            output=outcome.output,
            confidence=outcome.confidence,
            explanation=explanation,
            intent=interp.intent,
            language=interp.language,
            steps=[r.as_dict() for r in outcome.records],
            alternatives=alternatives,
            pending_approval=outcome.pending_approval,
            error=outcome.error,
            latency_ms=(time.perf_counter() - started) * 1000,
            backtracks=outcome.backtracks,
            level=self.level,
        )

    def handle_goal(self, goal: str, ctx: AgentContext) -> OrchestrationResult:
        interpreter = ctx.extra.get("interpreter")
        if interpreter is None:
            from aether.nlu.interpreter import NLInterpreter

            interpreter = NLInterpreter()
        interp = interpreter.interpret(goal)
        return self.handle(goal, interp, ctx)

    # -- introspection ----------------------------------------------------
    def tree(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "level": self.level,
            "handled": self.handled,
            "agents": [a.name for a in self.registry.all()],
            "children": {name: child.tree() for name, child in self.children.items()},
        }

    def stats(self) -> dict[str, Any]:
        average = sum(self.confidences) / len(self.confidences) if self.confidences else 0.0
        return {
            "name": self.name,
            "level": self.level,
            "handled": self.handled,
            "avg_confidence": round(average, 3),
            "children": list(self.children),
            "registry": self.registry.stats(),
        }

    def _emit(self, topic: str, **payload: Any) -> None:
        if self.bus is not None:
            self.bus.publish(topic, **payload)


def _summarise_output(intent: str, value: Any) -> str:
    if isinstance(value, str):
        return value[:600]
    if intent == "recall" and isinstance(value, dict):
        return f"recalled {len(value.get('hits', []))} memories and {len(value.get('inferences', []))} inferences"
    if isinstance(value, dict) and "summary" in value:
        return str(value["summary"])[:600]
    return str(value)[:600]
