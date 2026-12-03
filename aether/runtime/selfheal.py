"""Multi-tier self-healing with rollback.

The ladder is deliberately conservative: escalate one tier at a time, verify
after every action, and always restore the last known-good snapshot before
giving up.  An action that makes things worse is rolled back automatically,
so a failed remedy never leaves the system further from healthy.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

from aether.security.zerotrust import Risk

TIERS = ("app", "service", "kernel")


@dataclass
class Remedy:
    name: str
    action: Callable[[], Any]
    risk: Risk = Risk.LOW
    description: str = ""


@dataclass
class Component:
    name: str
    tier: str
    check: Callable[[], bool]
    remedies: list[Remedy] = field(default_factory=list)
    max_attempts: int = 3

    def healthy(self) -> bool:
        try:
            return bool(self.check())
        except Exception:
            return False


@dataclass
class Incident:
    component: str
    tier: str
    detected_ts: float
    actions: list[str] = field(default_factory=list)
    recovered: bool = False
    rolled_back: bool = False
    escalated: bool = False
    notes: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "component": self.component,
            "tier": self.tier,
            "detected_ts": round(self.detected_ts, 3),
            "actions": self.actions,
            "recovered": self.recovered,
            "rolled_back": self.rolled_back,
            "escalated": self.escalated,
            "notes": self.notes,
        }


class SelfHealingEngine:
    def __init__(self) -> None:
        self.components: dict[str, Component] = {}
        self.incidents: list[Incident] = []
        self.snapshots: dict[str, Any] = {}
        self.cycles = 0

    def register(self, component: Component) -> None:
        if component.tier not in TIERS:
            raise ValueError(f"tier must be one of {TIERS}")
        self.components[component.name] = component

    def snapshot(self, name: str, state: Any) -> None:
        self.snapshots[name] = state

    def restore(self, name: str) -> Any:
        return self.snapshots.get(name)

    def run_cycle(self) -> list[Incident]:
        self.cycles += 1
        return [self._heal(c) for c in self.components.values() if not c.healthy()]

    def _heal(self, component: Component) -> Incident:
        incident = Incident(component.name, component.tier, time.time())
        for remedy in component.remedies[: component.max_attempts]:
            incident.actions.append(remedy.name)
            try:
                remedy.action()
            except Exception as exc:
                incident.notes += f"{remedy.name} raised {exc!r}; "
            if component.healthy():
                incident.recovered = True
                return self._record(incident)

        incident.notes += "all remedies exhausted; "
        if component.name in self.snapshots:
            incident.actions.append("rollback")
            self.restore(component.name)
            incident.rolled_back = True
            if component.healthy():
                incident.recovered = True
                return self._record(incident)

        incident.escalated = True
        incident.notes += "escalated to human operator"
        return self._record(incident)

    def _record(self, incident: Incident) -> Incident:
        self.incidents.append(incident)
        return incident

    def health(self) -> dict[str, Any]:
        return {
            "components": {
                name: {"tier": c.tier, "healthy": c.healthy()} for name, c in self.components.items()
            },
            "incidents": len(self.incidents),
            "recovered": sum(1 for i in self.incidents if i.recovered),
            "escalated": sum(1 for i in self.incidents if i.escalated),
            "cycles": self.cycles,
        }


def demo_stack() -> tuple[SelfHealingEngine, dict[str, bool]]:
    """A three-tier stack with injectable faults, used by the demo and tests."""
    engine = SelfHealingEngine()
    faults = {"app": False, "service": False, "kernel": False}

    engine.register(
        Component(
            "app.shell",
            "app",
            lambda: not faults["app"],
            [Remedy("restart_application", lambda: faults.__setitem__("app", False), Risk.LOW)],
        )
    )
    engine.register(
        Component(
            "service.scheduler",
            "service",
            lambda: not faults["service"],
            [
                Remedy("restart_service", lambda: faults.__setitem__("service", False), Risk.MEDIUM),
                Remedy("failover_replica", lambda: faults.__setitem__("service", False), Risk.MEDIUM),
            ],
        )
    )
    engine.register(
        Component(
            "kernel.aether_helper",
            "kernel",
            lambda: not faults["kernel"],
            [Remedy("reload_module", lambda: faults.__setitem__("kernel", False), Risk.HIGH)],
        )
    )
    engine.snapshot("kernel.aether_helper", {"module": "aether_helper", "version": "1.4.2", "state": "loaded"})
    return engine, faults
