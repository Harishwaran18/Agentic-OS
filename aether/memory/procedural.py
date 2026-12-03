"""Procedural memory: skills that improve with use.

A skill is a named, ordered plan plus a success/failure record.  The record
drives two behaviours: the planner prefers skills with a good track record,
and skills whose success rate falls below a threshold are flagged for
revision rather than being silently retried.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from aether.memory.embeddings import embed, to_bytes
from aether.memory.store import MemoryStore

REVISION_THRESHOLD = 0.5
MIN_OBSERVATIONS = 3


@dataclass(frozen=True, slots=True)
class Skill:
    name: str
    description: str
    steps: list[str]
    success: int = 0
    failure: int = 0
    version: int = 1

    @property
    def trials(self) -> int:
        return self.success + self.failure

    @property
    def success_rate(self) -> float:
        return self.success / self.trials if self.trials else 0.0

    @property
    def needs_revision(self) -> bool:
        return self.trials >= MIN_OBSERVATIONS and self.success_rate < REVISION_THRESHOLD

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "steps": self.steps,
            "success": self.success,
            "failure": self.failure,
            "version": self.version,
            "success_rate": round(self.success_rate, 3),
            "needs_revision": self.needs_revision,
        }


class ProceduralMemory:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def learn(
        self,
        name: str,
        description: str,
        steps: list[str],
        success: int = 0,
        failure: int = 0,
        version: int = 1,
    ) -> Skill:
        if not steps:
            raise ValueError("a skill needs at least one step")
        self.store.upsert_skill(
            name,
            description,
            steps,
            to_bytes(embed(f"{name} {description} {' '.join(steps)}")),
            success,
            failure,
            version,
        )
        return Skill(name, description, list(steps), success, failure, version)

    def get(self, name: str) -> Skill | None:
        for row in self.store.skills(limit=10000):
            if row["name"] == name:
                return _row_to_skill(row)
        return None

    def all(self) -> list[Skill]:
        return [_row_to_skill(r) for r in self.store.skills(limit=10000)]

    def record_outcome(self, name: str, success: bool) -> None:
        if self.get(name) is None:
            raise KeyError(f"unknown skill {name!r}")
        self.store.bump_skill(name, success)

    def refine(self, name: str, steps: list[str], description: str | None = None) -> Skill:
        """Promote a revised plan to a new version, resetting the score."""
        current = self.get(name)
        if current is None:
            raise KeyError(f"unknown skill {name!r}")
        return self.learn(
            name,
            description or current.description,
            steps,
            success=0,
            failure=0,
            version=current.version + 1,
        )

    def needing_revision(self) -> list[Skill]:
        return [s for s in self.all() if s.needs_revision]

    def best(self, limit: int = 5) -> list[Skill]:
        ranked = sorted(self.all(), key=lambda s: (s.success_rate, s.trials), reverse=True)
        return ranked[:limit]


def _row_to_skill(row) -> Skill:
    return Skill(
        name=row["name"],
        description=row["description"],
        steps=json.loads(row["steps"]),
        success=row["success"],
        failure=row["failure"],
        version=row["version"],
    )
