"""The agents that ship with the runtime.

Each agent is a thin bundle of tools.  Where two agents expose the same tool
(``text.summarise`` is offered by both ``text`` and ``research``) the registry
picks the least-loaded provider, which is the simplest useful form of
capability negotiation.
"""

from __future__ import annotations

from aether.agents.base import Agent
from aether.agents.tools import build_tools

_CATALOGUE = {tool.name: tool for tool in build_tools()}


def _tools(*names: str):
    return [_CATALOGUE[name] for name in names]


class FileAgent(Agent):
    name = "files"
    description = "Reads, lists and writes files inside the sandbox"
    tools = _tools("fs.list", "fs.read", "fs.write")


class TextAgent(Agent):
    name = "text"
    description = "Summarises and analyses text, and evaluates arithmetic"
    tools = _tools("text.summarise", "text.analyse", "calc")


class MemoryAgent(Agent):
    name = "memory"
    description = "Stores, retrieves and explores long-term memory"
    tools = _tools("memory.remember", "memory.recall", "memory.graph")


class ResearchAgent(Agent):
    name = "research"
    description = "Searches the web and condenses the results"
    tools = _tools("web.search", "text.summarise")


class SystemAgent(Agent):
    name = "system"
    description = "Reports status, heals components and plans hardware placement"
    tools = _tools("system.status", "system.heal", "hal.plan", "schedule.create", "plugin.install")


class DataAgent(Agent):
    name = "data"
    description = "Summarises CSV datasets"
    tools = _tools("data.csv")


class HelpAgent(Agent):
    name = "help"
    description = "Explains available agents and opens applications"
    tools = _tools("greet", "help.list", "app.open")


class MetaAgent(Agent):
    name = "meta"
    description = "Delegates goals to child orchestrators"
    tools = _tools("agent.delegate")


BUILTIN_AGENTS = (
    FileAgent,
    TextAgent,
    MemoryAgent,
    ResearchAgent,
    SystemAgent,
    DataAgent,
    HelpAgent,
    MetaAgent,
)


def default_agents() -> list[Agent]:
    return [factory() for factory in BUILTIN_AGENTS]
