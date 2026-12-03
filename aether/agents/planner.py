"""Goal decomposition, hypothesis generation and confidence scoring.

The planner is deliberately inspectable.  It produces several competing
hypotheses — the primary decomposition, alternative intents from the NLU
layer, and a memory-only fallback — scores each, and hands them to the
executor in confidence order.  If the best hypothesis fails mid-plan the
executor backtracks and tries the next one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from aether.nlu.intent import Interpretation


@dataclass
class PlanStep:
    id: int
    tool: str
    args: dict[str, Any]
    description: str
    confidence: float = 0.8

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tool": self.tool,
            "args": self.args,
            "description": self.description,
            "confidence": round(self.confidence, 3),
        }


@dataclass
class Hypothesis:
    name: str
    rationale: str
    steps: list[PlanStep]
    confidence: float
    intent: str = ""
    skill: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "rationale": self.rationale,
            "intent": self.intent,
            "skill": self.skill,
            "confidence": round(self.confidence, 3),
            "steps": [s.as_dict() for s in self.steps],
        }


@dataclass
class Plan:
    goal: str
    intent: str
    hypotheses: list[Hypothesis] = field(default_factory=list)

    @property
    def best(self) -> Hypothesis | None:
        return max(self.hypotheses, key=lambda h: h.confidence) if self.hypotheses else None

    def ordered(self) -> list[Hypothesis]:
        return sorted(self.hypotheses, key=lambda h: h.confidence, reverse=True)

    def as_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "intent": self.intent,
            "hypotheses": [h.as_dict() for h in self.hypotheses],
        }


# intent -> (tool, arg templates, description, base confidence)
DECOMPOSITIONS: dict[str, list[tuple[str, dict[str, Any], str, float]]] = {
    "read_file": [("fs.read", {"path": "{path}"}, "read the requested file", 0.85)],
    "list_dir": [("fs.list", {"path": "{path}"}, "list the requested directory", 0.85)],
    "write_file": [
        ("fs.write", {"path": "{path}", "content": "{content}"}, "write content to the requested file", 0.8)
    ],
    "summarise": [
        ("fs.read", {"path": "{target}"}, "load the document", 0.85),
        ("text.summarise", {"text": "$1.text"}, "extract the key sentences", 0.85),
    ],
    "analyse": [
        ("memory.recall", {"query": "{text}"}, "gather relevant context", 0.7),
        ("text.analyse", {"text": "{text}"}, "compute structural and keyword statistics", 0.8),
    ],
    "calculate": [("calc", {"expression": "{expression}"}, "evaluate the arithmetic expression", 0.9)],
    "search_web": [("web.search", {"query": "{query}"}, "search the web for the query", 0.75)],
    "smalltalk": [("greet", {}, "welcome the user and offer the available capabilities", 0.6)],
    "remember": [("memory.remember", {"statement": "{fact}"}, "store the fact in memory", 0.85)],
    "recall": [("memory.recall", {"query": "{text}"}, "retrieve matching memories", 0.85)],
    "system_status": [("system.status", {}, "collect a full status report", 0.9)],
    "install_plugin": [("plugin.install", {"name": "{plugin}"}, "install the plugin", 0.8)],
    "schedule": [("schedule.create", {"when": "{when}", "text": "{text}"}, "schedule the task", 0.8)],
    "help": [("help.list", {}, "list agents and capabilities", 0.9)],
    "open_app": [("app.open", {"app": "{app}"}, "ask the shell to open the application", 0.8)],
    "run_agent": [("agent.delegate", {"goal": "{text}"}, "delegate to a child orchestrator", 0.7)],
}

FALLBACK_STEPS = [("memory.recall", {"query": "{text}"}, "look for relevant prior knowledge", 0.5)]


def fill(template: Any, entities: dict[str, Any], goal: str) -> Any:
    if not isinstance(template, str):
        return template
    if template == "{text}":
        return entities.get("text") or goal
    if template == "{fact}":
        return entities.get("fact") or entities.get("quoted") or goal

    def substitute(match: re.Match[str]) -> str:
        key = match.group(1)
        value = entities.get(key)
        if value is not None and value != "":
            return str(value)
        if key == "path":
            return "."
        if key == "content":
            return entities.get("quoted") or goal
        if key == "expression":
            return entities.get("expression") or goal
        return goal if key in ("text", "target", "query", "fact") else ""

    return re.sub(r"\{(\w+)\}", substitute, template)


class Reasoner:
    def hypothesise(self, goal: str, interp: Interpretation, memory: Any) -> list[Hypothesis]:
        entities = dict(interp.entities)
        entities.setdefault("text", goal)
        hypotheses: list[Hypothesis] = []

        candidates = [(interp.intent, interp.confidence)]
        candidates.extend(interp.alternatives[:2])

        seen_intents: set[str] = set()
        for intent, confidence in candidates:
            if intent in seen_intents:
                continue
            seen_intents.add(intent)
            steps_spec = DECOMPOSITIONS.get(intent)
            if not steps_spec:
                continue
            steps = [
                PlanStep(
                    index + 1,
                    tool,
                    {key: fill(value, entities, goal) for key, value in args.items()},
                    description,
                    round(min(0.95, base * (0.97**index)), 3),
                )
                for index, (tool, args, description, base) in enumerate(steps_spec)
            ]
            hypotheses.append(
                Hypothesis(
                    name=f"decompose:{intent}",
                    rationale=f"intent '{intent}' scored {confidence:.2f} in the NLU layer",
                    steps=steps,
                    confidence=self._score(confidence, steps, memory, goal),
                    intent=intent,
                )
            )

        skill = self._matching_skill(goal, interp, memory)
        if skill is not None:
            for hypothesis in hypotheses:
                if hypothesis.intent == interp.intent:
                    hypothesis.skill = skill.name
                    hypothesis.confidence = min(0.99, hypothesis.confidence + 0.07)
                    hypothesis.rationale += (
                        f"; reinforced by skill '{skill.name}' ({skill.success_rate:.0%} success over {skill.trials} runs)"
                    )

        if not hypotheses or interp.confidence < 0.8:
            steps = [
                PlanStep(
                    i + 1,
                    tool,
                    {key: fill(value, entities, goal) for key, value in args.items()},
                    description,
                    base,
                )
                for i, (tool, args, description, base) in enumerate(FALLBACK_STEPS)
            ]
            hypotheses.append(
                Hypothesis(
                    name="fallback:memory",
                    rationale="low confidence in any specific intent; answer from memory instead of guessing",
                    steps=steps,
                    confidence=self._score(0.45, steps, memory, goal),
                    intent="recall",
                )
            )

        return hypotheses

    def _score(self, base: float, steps: list[PlanStep], memory: Any, goal: str) -> float:
        factor = 0.97 ** max(0, len(steps) - 1)
        boost = 0.0
        try:
            hits = memory.search(goal, k=3)
            boost = min(0.12, 0.04 * len(hits))
        except Exception:
            boost = 0.0
        return round(max(0.05, min(0.99, base * factor + boost)), 3)

    def _matching_skill(self, goal: str, interp: Interpretation, memory: Any):
        try:
            for hit in memory.search(goal, k=5, kinds=("procedural",)):
                if hit.score >= 0.3:
                    return memory.procedural.get(hit.id)
        except Exception:
            return None
        return None

    def explain(self, plan: Plan) -> str:
        best = plan.best
        if best is None:
            return "no plan could be formed"
        lines = [f"chose '{best.name}' at confidence {best.confidence:.2f}: {best.rationale}"]
        for step in best.steps:
            lines.append(f"  {step.id}. {step.tool} — {step.description}")
        rejected = [h for h in plan.hypotheses if h is not best]
        for hypothesis in rejected:
            lines.append(f"  rejected '{hypothesis.name}' at {hypothesis.confidence:.2f}")
        return "\n".join(lines)


class Planner:
    def __init__(self, memory: Any, reasoner: Reasoner | None = None) -> None:
        self.memory = memory
        self.reasoner = reasoner or Reasoner()

    def plan(self, goal: str, interp: Interpretation) -> Plan:
        hypotheses = self.reasoner.hypothesise(goal, interp, self.memory)
        plan = Plan(goal=goal, intent=interp.intent, hypotheses=hypotheses)
        if not hypotheses:
            plan.hypotheses.append(
                Hypothesis(
                    name="fallback:empty",
                    rationale="no decomposition matched",
                    steps=[PlanStep(1, "memory.recall", {"query": goal}, "search memory", 0.4)],
                    confidence=0.4,
                    intent="recall",
                )
            )
        return plan
