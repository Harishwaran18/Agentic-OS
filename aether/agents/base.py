"""Agent and tool contracts.

A *tool* is the unit of capability.  An *agent* is a bundle of tools with a
description used for discovery.  The orchestrator resolves plan steps by
capability name, not by agent name, so a new agent that provides the same
tool transparently takes over — that is the capability-negotiation seam.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from aether.security.zerotrust import Principal, Risk


@dataclass
class AgentContext:
    session_id: str
    principal: Principal
    memory: Any
    sandbox: Any
    security: Any
    kernel: Any
    hal: Any
    resources: Any
    bus: Any
    settings: Any
    approve: Callable[[Any], bool] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def request_approval(self, action: str, resource: str, risk: str, reason: str) -> bool:
        if self.approve is None:
            return False
        return bool(
            self.approve({"action": action, "resource": resource, "risk": risk, "reason": reason})
        )


@dataclass(frozen=True, slots=True)
class ToolResult:
    ok: bool
    output: Any = None
    error: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def success(cls, output: Any, **meta: Any) -> "ToolResult":
        return cls(True, output, None, meta)

    @classmethod
    def failure(cls, error: str, **meta: Any) -> "ToolResult":
        return cls(False, None, error, meta)


ToolFn = Callable[..., ToolResult]
ResourceFn = Callable[[AgentContext, dict[str, Any]], str]


@dataclass
class Tool:
    name: str
    description: str
    fn: ToolFn
    action: str
    layer: str = "app"
    risk: Risk = Risk.LOW
    resource: str | ResourceFn = "*"
    deterministic: bool = True

    def resolve_resource(self, ctx: AgentContext, args: dict[str, Any]) -> str:
        if callable(self.resource):
            try:
                return self.resource(ctx, args)
            except Exception:
                return "*"
        return self.resource

    def __call__(self, ctx: AgentContext, **kwargs: Any) -> ToolResult:
        return self.fn(ctx, **kwargs)


@dataclass(frozen=True, slots=True)
class Capability:
    name: str
    description: str
    risk: Risk = Risk.LOW
    deterministic: bool = True


@dataclass
class AgentResult:
    ok: bool
    output: Any
    agent: str
    confidence: float
    explanation: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "output": self.output,
            "agent": self.agent,
            "confidence": round(self.confidence, 3),
            "explanation": self.explanation,
            "steps": self.steps,
        }


class Agent:
    name: str = "agent"
    description: str = "generic agent"
    tools: list[Tool] = []

    def __init__(self, name: str | None = None, tools: list[Tool] | None = None) -> None:
        if name:
            self.name = name
        if tools is not None:
            self.tools = tools
        self._by_name = {tool.name: tool for tool in self.tools}

    # -- discovery --------------------------------------------------------
    def capabilities(self) -> list[Capability]:
        return [Capability(t.name, t.description, t.risk, t.deterministic) for t in self.tools]

    def tool(self, name: str) -> Tool | None:
        return self._by_name.get(name)

    def score(self, goal: str) -> float:
        """Lexical capability match, used for discovery and load balancing."""
        words = {w for w in goal.lower().replace("_", " ").replace(".", " ").split() if len(w) > 2}
        if not words:
            return 0.0
        best = 0.0
        for tool in self.tools:
            haystack = f"{tool.name} {tool.description}".lower()
            hits = sum(1 for w in words if w in haystack)
            best = max(best, hits / len(words))
        return round(best, 3)

    def execute(self, tool_name: str, ctx: AgentContext, **kwargs: Any) -> ToolResult:
        tool = self.tool(tool_name)
        if tool is None:
            return ToolResult.failure(f"{self.name} does not provide {tool_name!r}")
        return tool(ctx, **kwargs)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "tools": [
                {
                    "name": t.name,
                    "description": t.description,
                    "risk": t.risk.name,
                    "layer": t.layer,
                    "deterministic": t.deterministic,
                }
                for t in self.tools
            ],
        }
