"""Agent engine: contracts, tools, planning, execution, orchestration."""

from __future__ import annotations

from aether.agents.base import Agent, AgentContext, AgentResult, Capability, Tool, ToolResult
from aether.agents.builtins import BUILTIN_AGENTS, default_agents
from aether.agents.executor import ExecutionOutcome, Executor, StepRecord
from aether.agents.orchestrator import OrchestrationResult, Orchestrator
from aether.agents.planner import Hypothesis, Plan, Planner, PlanStep, Reasoner
from aether.agents.registry import AgentRegistry
from aether.agents.tools import build_tools, tool_catalogue

__all__ = [
    "Agent",
    "AgentContext",
    "AgentRegistry",
    "AgentResult",
    "BUILTIN_AGENTS",
    "Capability",
    "ExecutionOutcome",
    "Executor",
    "Hypothesis",
    "OrchestrationResult",
    "Orchestrator",
    "Plan",
    "PlanStep",
    "Planner",
    "Reasoner",
    "StepRecord",
    "Tool",
    "ToolResult",
    "build_tools",
    "default_agents",
    "tool_catalogue",
]
