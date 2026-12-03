"""Agent registry and capability negotiation.

Resolution is capability-first: a plan step names a tool, the registry finds
every agent that provides it, and picks the least-loaded one.  Duplicate
providers therefore act as a pool rather than a conflict.
"""

from __future__ import annotations

from typing import Any, Iterable

from aether.agents.base import Agent, Tool


class AgentRegistry:
    def __init__(self, agents: Iterable[Agent] | None = None) -> None:
        self._agents: dict[str, Agent] = {}
        self._usage: dict[str, int] = {}
        for agent in agents or ():
            self.register(agent)

    def register(self, agent: Agent) -> None:
        self._agents[agent.name] = agent
        self._usage.setdefault(agent.name, 0)

    def unregister(self, name: str) -> None:
        self._agents.pop(name, None)

    def all(self) -> list[Agent]:
        return list(self._agents.values())

    def get(self, name: str) -> Agent | None:
        return self._agents.get(name)

    def providers(self, tool_name: str) -> list[Agent]:
        return [agent for agent in self._agents.values() if agent.tool(tool_name) is not None]

    def resolve(self, tool_name: str) -> tuple[Agent | None, Tool | None]:
        candidates = self.providers(tool_name)
        if not candidates:
            return None, None
        chosen = min(candidates, key=lambda a: self._usage.get(a.name, 0))
        self._usage[chosen.name] = self._usage.get(chosen.name, 0) + 1
        return chosen, chosen.tool(tool_name)

    def discover(self, goal: str, k: int = 5) -> list[dict[str, Any]]:
        ranked = sorted(
            ({"agent": a.name, "score": a.score(goal), "tools": [t.name for t in a.tools]} for a in self.all()),
            key=lambda item: item["score"],
            reverse=True,
        )
        return ranked[:k]

    def capability_index(self) -> dict[str, list[str]]:
        index: dict[str, list[str]] = {}
        for agent in self._agents.values():
            for tool in agent.tools:
                index.setdefault(tool.name, []).append(agent.name)
        return index

    def stats(self) -> dict[str, Any]:
        return {
            "agents": len(self._agents),
            "tools": len(self.capability_index()),
            "usage": dict(self._usage),
            "shared_capabilities": {
                tool: providers for tool, providers in self.capability_index().items() if len(providers) > 1
            },
        }
