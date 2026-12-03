"""Declarative agent definition language.

Definitions are plain data (JSON or TOML) so they can be reviewed, signed and
diffed.  A definition may only reference tools that already exist in the
runtime catalogue; it cannot introduce executable code.  That constraint is
what makes third-party agents safe to install without a code audit.
"""

from __future__ import annotations

import json
import re
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aether.agents.base import Agent, AgentContext, Tool, ToolResult
from aether.agents.tools import build_tools

_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,40}$")


class DefinitionError(ValueError):
    pass


@dataclass
class AgentDefinition:
    name: str
    description: str = ""
    version: str = "0.1.0"
    author: str = "unknown"
    license: str = "Apache-2.0"
    tools: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    limits: dict[str, Any] = field(default_factory=dict)
    autonomy: str = "supervised"
    prompt: str = ""

    def validate(self, catalogue: dict[str, Tool] | None = None) -> None:
        if not _NAME_RE.match(self.name):
            raise DefinitionError("name must be 2-41 chars, lowercase alphanumeric with - or _")
        if not self.tools and not self.steps:
            raise DefinitionError("an agent needs at least one tool or step")
        catalogue = catalogue or {tool.name: tool for tool in build_tools()}
        unknown = [tool for tool in self.tools if tool not in catalogue]
        if unknown:
            raise DefinitionError(f"unknown tools: {', '.join(sorted(unknown))}")
        if self.autonomy not in ("suggest", "supervised", "autonomous"):
            raise DefinitionError("autonomy must be suggest, supervised or autonomous")
        if len(self.prompt) > 4000:
            raise DefinitionError("prompt must be at most 4000 characters")
        for key in ("max_calls", "max_seconds", "max_bytes", "timeout_s"):
            if key in self.limits and not isinstance(self.limits[key], (int, float)):
                raise DefinitionError(f"limits.{key} must be numeric")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "author": self.author,
            "license": self.license,
            "tools": list(self.tools),
            "steps": list(self.steps),
            "limits": dict(self.limits),
            "autonomy": self.autonomy,
            "prompt": self.prompt,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentDefinition":
        allowed = {f for f in cls.__dataclass_fields__}
        unknown = set(data) - allowed
        if unknown:
            raise DefinitionError(f"unknown fields: {', '.join(sorted(unknown))}")
        return cls(**{key: data[key] for key in data if key in allowed})

    @classmethod
    def from_file(cls, path: Path | str) -> "AgentDefinition":
        path = Path(path)
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".toml":
            data = tomllib.loads(text)
        elif path.suffix in (".json", ""):
            data = json.loads(text)
        else:
            raise DefinitionError(f"unsupported definition format: {path.suffix}")
        return cls.from_dict(data)


class SandboxedAgent(Agent):
    """Enforces the definition's tool allow-list and call budget."""

    def __init__(self, definition: AgentDefinition, tools: list[Tool]) -> None:
        super().__init__(name=definition.name, tools=tools)
        self.definition = definition
        self.calls = 0
        self.max_calls = int(definition.limits.get("max_calls", 500))
        self.max_seconds = float(definition.limits.get("max_seconds", definition.limits.get("timeout_s", 60)))
        self.max_bytes = int(definition.limits.get("max_bytes", 1 << 20))
        self.deadline = time.monotonic() + self.max_seconds
        self.bytes_used = 0

    def execute(self, tool_name: str, ctx: AgentContext, **kwargs: Any) -> ToolResult:
        if tool_name not in {tool.name for tool in self.tools}:
            return ToolResult.failure(f"{self.name} is not permitted to use {tool_name!r}")
        if self.calls >= self.max_calls:
            return ToolResult.failure(f"{self.name} exceeded its call budget of {self.max_calls}")
        if time.monotonic() >= self.deadline:
            return ToolResult.failure(f"{self.name} exceeded its time budget of {self.max_seconds:g}s")
        size = len(json.dumps(kwargs, default=str).encode())
        if self.bytes_used + size > self.max_bytes:
            return ToolResult.failure(f"{self.name} exceeded its byte budget of {self.max_bytes}")
        self.calls += 1
        self.bytes_used += size
        return super().execute(tool_name, ctx, **kwargs)


def build_agent(definition: AgentDefinition, catalogue: dict[str, Tool] | None = None) -> SandboxedAgent:
    definition.validate(catalogue)
    catalogue = catalogue or {tool.name: tool for tool in build_tools()}
    return SandboxedAgent(definition, [catalogue[name] for name in definition.tools])
