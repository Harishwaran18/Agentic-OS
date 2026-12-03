"""Plan execution with retries, approval gates and plan-level backtracking."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

from aether.agents.base import AgentContext, ToolResult
from aether.agents.planner import Hypothesis, Plan, PlanStep


@dataclass
class StepRecord:
    step_id: int
    tool: str
    agent: str
    ok: bool
    description: str
    output: Any = None
    error: str | None = None
    attempts: int = 1
    confidence: float = 0.0
    policy: str = ""
    duration_ms: float = 0.0
    evidence: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "step": self.step_id,
            "tool": self.tool,
            "agent": self.agent,
            "ok": self.ok,
            "description": self.description,
            "output": _short(self.output),
            "error": self.error,
            "attempts": self.attempts,
            "confidence": round(self.confidence, 3),
            "policy": self.policy,
            "duration_ms": round(self.duration_ms, 2),
            "evidence": self.evidence,
        }


@dataclass
class ExecutionOutcome:
    ok: bool
    output: Any
    hypothesis: Hypothesis | None
    records: list[StepRecord] = field(default_factory=list)
    confidence: float = 0.0
    error: str | None = None
    backtracks: int = 0
    pending_approval: list[dict[str, Any]] = field(default_factory=list)
    attempts: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "output": _short(self.output),
            "hypothesis": self.hypothesis.name if self.hypothesis else None,
            "confidence": round(self.confidence, 3),
            "error": self.error,
            "backtracks": self.backtracks,
            "pending_approval": self.pending_approval,
            "records": [r.as_dict() for r in self.records],
            "attempts": self.attempts,
        }


class StepFailure(Exception):
    def __init__(self, message: str, record: StepRecord, approval: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.record = record
        self.approval = approval


class Executor:
    def __init__(self, registry: Any, max_retries: int = 1) -> None:
        self.registry = registry
        self.max_retries = max_retries

    def run(self, plan: Plan, ctx: AgentContext) -> ExecutionOutcome:
        attempts: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        backtracks = 0

        for hypothesis in plan.ordered():
            try:
                output, records = self._execute(hypothesis, ctx)
                attempts.append({"hypothesis": hypothesis.name, "ok": True, "records": len(records)})
                confidence = self._confidence(hypothesis, records)
                return ExecutionOutcome(
                    ok=True,
                    output=output,
                    hypothesis=hypothesis,
                    records=records,
                    confidence=confidence,
                    backtracks=backtracks,
                    attempts=attempts,
                )
            except StepFailure as failure:
                backtracks += 1
                if failure.approval:
                    pending.append(failure.approval)
                    attempts.append(
                        {
                            "hypothesis": hypothesis.name,
                            "ok": False,
                            "error": str(failure),
                            "failed_step": failure.record.as_dict(),
                        }
                    )
                    # A blocked approval is a decision for the human, not a
                    # reason to quietly try a weaker fallback plan.
                    return ExecutionOutcome(
                        ok=False,
                        output=None,
                        hypothesis=None,
                        confidence=0.0,
                        error=f"approval required: {failure.approval['action']}",
                        backtracks=backtracks,
                        pending_approval=pending,
                        attempts=attempts,
                    )
                attempts.append(
                    {
                        "hypothesis": hypothesis.name,
                        "ok": False,
                        "error": str(failure),
                        "failed_step": failure.record.as_dict(),
                    }
                )

        return ExecutionOutcome(
            ok=False,
            output=None,
            hypothesis=None,
            confidence=0.0,
            error=pending[-1]["reason"] if pending else "all hypotheses failed",
            backtracks=backtracks,
            pending_approval=pending,
            attempts=attempts,
        )

    def _execute(self, hypothesis: Hypothesis, ctx: AgentContext) -> tuple[Any, list[StepRecord]]:
        outputs: dict[int, Any] = {}
        records: list[StepRecord] = []
        for step in hypothesis.steps:
            args = {key: self._resolve(value, outputs) for key, value in step.args.items()}
            agent, tool = self.registry.resolve(step.tool)
            if tool is None:
                record = StepRecord(step.id, step.tool, "none", False, step.description, error="no provider")
                raise StepFailure(f"no agent provides {step.tool!r}", record)

            resource = tool.resolve_resource(ctx, args)
            decision = ctx.security.authorize(
                ctx.principal, tool.action, resource, tool.risk, tool.layer
            )
            if not decision.allow:
                record = StepRecord(
                    step.id, step.tool, agent.name, False, step.description, error=decision.reason, policy=decision.reason
                )
                raise StepFailure(f"policy denied {step.tool}: {decision.reason}", record)

            if decision.requires_approval:
                approval = {
                    "action": tool.action,
                    "resource": resource,
                    "risk": tool.risk.name,
                    "reason": decision.reason,
                    "step": step.id,
                }
                if not ctx.request_approval(tool.action, resource, tool.risk.name, decision.reason):
                    record = StepRecord(
                        step.id,
                        step.tool,
                        agent.name,
                        False,
                        step.description,
                        error="approval required",
                        policy=decision.reason,
                    )
                    raise StepFailure(f"approval required for {tool.action}", record, approval)

            started = time.perf_counter()
            result: ToolResult = ToolResult.failure("not executed")
            attempts = 0
            for attempts in range(1, self.max_retries + 2):
                result = agent.execute(step.tool, ctx, **args)
                if result.ok:
                    break
            duration = (time.perf_counter() - started) * 1000
            record = StepRecord(
                step_id=step.id,
                tool=step.tool,
                agent=agent.name,
                ok=result.ok,
                description=step.description,
                output=result.output,
                error=result.error,
                attempts=attempts,
                confidence=step.confidence if result.ok else 0.0,
                policy=decision.reason,
                duration_ms=duration,
                evidence=list(result.meta.get("evidence", [])),
            )
            records.append(record)
            if not result.ok:
                raise StepFailure(f"{step.tool} failed: {result.error}", record)
            outputs[step.id] = result.output

        final = outputs.get(hypothesis.steps[-1].id) if hypothesis.steps else None
        if isinstance(final, dict) and "summary" in final:
            final = final["summary"]
        return final, records

    @staticmethod
    def _resolve(value: Any, outputs: dict[int, Any]) -> Any:
        if not isinstance(value, str):
            return value
        match = re.fullmatch(r"\$(prev|\d+)(?:\.(\w+))?", value)
        if not match:
            return value
        ref, key = match.group(1), match.group(2)
        if ref == "prev":
            source = outputs[max(outputs)] if outputs else None
        else:
            source = outputs.get(int(ref))
        if key and isinstance(source, dict):
            return source.get(key)
        return source

    @staticmethod
    def _confidence(hypothesis: Hypothesis, records: list[StepRecord]) -> float:
        if not records:
            return 0.0
        base = sum(r.confidence for r in records) / len(records)
        retries = sum(max(0, r.attempts - 1) for r in records)
        return round(max(0.0, min(0.99, base * (0.95**retries))), 3)


def _short(value: Any, limit: int = 400) -> Any:
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + "…"
    if isinstance(value, dict):
        return {k: _short(v, 120) for k, v in list(value.items())[:8]}
    if isinstance(value, list):
        return [_short(v, 120) for v in value[:6]]
    return value
