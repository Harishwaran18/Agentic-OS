"""Predictive maintenance: anticipate failure, then act before it lands.

A component is tracked against a failure threshold.  When the trend projects
a crossing inside the lead-time window the engine opens a work order; work
orders above the risk ceiling wait for human approval, everything else is
remediated automatically.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from aether.runtime.resources import TrendForecaster
from aether.security.zerotrust import Risk

SEVERITY = {"info": 1, "warning": 2, "critical": 3}


@dataclass
class WorkOrder:
    component: str
    metric: str
    reason: str
    severity: str
    eta_ticks: float | None
    actions: list[str]
    status: str = "open"
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    created: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "component": self.component,
            "metric": self.metric,
            "reason": self.reason,
            "severity": self.severity,
            "eta_ticks": None if self.eta_ticks is None else round(self.eta_ticks, 1),
            "actions": self.actions,
            "status": self.status,
        }


@dataclass
class Tracked:
    component: str
    metric: str
    threshold: float
    lead_time: float
    remedy: Callable[[], Any]
    risk: Risk = Risk.LOW
    forecaster: TrendForecaster = field(default_factory=TrendForecaster)


class PredictiveMaintenance:
    def __init__(self) -> None:
        self.tracked: dict[tuple[str, str], Tracked] = {}
        self.orders: list[WorkOrder] = []

    def track(
        self,
        component: str,
        metric: str,
        threshold: float,
        remedy: Callable[[], Any],
        lead_time: float = 8.0,
        risk: Risk | str = Risk.LOW,
    ) -> None:
        self.tracked[(component, metric)] = Tracked(
            component, metric, threshold, lead_time, remedy, Risk.parse(risk)
        )

    def observe(self, component: str, metric: str, value: float) -> None:
        tracked = self.tracked.get((component, metric))
        if tracked is None:
            raise KeyError(f"{component}/{metric} is not tracked")
        tracked.forecaster.observe(value)

    def predict(self) -> list[WorkOrder]:
        orders: list[WorkOrder] = []
        for tracked in self.tracked.values():
            eta = tracked.forecaster.remaining_until(tracked.threshold)
            if eta is None or eta > tracked.lead_time:
                continue
            severity = "critical" if eta <= tracked.lead_time / 3 else "warning"
            orders.append(
                WorkOrder(
                    component=tracked.component,
                    metric=tracked.metric,
                    reason=(
                        f"{tracked.metric} trending to {tracked.threshold:.1f} "
                        f"in ~{eta:.1f} ticks (lead time {tracked.lead_time:.0f})"
                    ),
                    severity=severity,
                    eta_ticks=eta,
                    actions=[f"preventive:{tracked.risk.name.lower()}"],
                )
            )
        self.orders.extend(orders)
        return orders

    def remediate(self, order: WorkOrder, autonomy: str = "supervised") -> dict[str, Any]:
        tracked = self.tracked.get((order.component, order.metric))
        if tracked is None:
            return {"ok": False, "reason": "untracked"}
        if tracked.risk >= Risk.HIGH and autonomy != "unbounded":
            order.status = "awaiting_approval"
            return {"ok": False, "reason": "requires human approval", "risk": tracked.risk.name}
        try:
            tracked.remedy()
        except Exception as exc:
            order.status = "failed"
            return {"ok": False, "reason": repr(exc)}
        order.status = "remediated"
        return {"ok": True, "component": order.component, "metric": order.metric}

    def run(self, autonomy: str = "supervised") -> list[dict[str, Any]]:
        return [self.remediate(order, autonomy) for order in self.predict()]

    def stats(self) -> dict[str, Any]:
        return {
            "tracked": len(self.tracked),
            "orders": len(self.orders),
            "open": sum(1 for o in self.orders if o.status == "open"),
            "remediated": sum(1 for o in self.orders if o.status == "remediated"),
            "awaiting_approval": sum(1 for o in self.orders if o.status == "awaiting_approval"),
        }
