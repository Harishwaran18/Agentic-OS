"""Predictive resource allocation.

Two cheap, explainable forecasters are enough for admission control:
an EWMA for level and a least-squares slope for direction.  Together they
answer the only question the scheduler needs before admitting work: *will
there still be headroom in a few ticks, or am I about to queue?*
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Iterable

METRICS = ("cpu", "memory", "io", "gpu")


@dataclass
class EwmaForecaster:
    alpha: float = 0.3
    value: float | None = None

    def observe(self, sample: float) -> None:
        self.value = sample if self.value is None else self.alpha * sample + (1 - self.alpha) * self.value

    def forecast(self, horizon: int = 1) -> float:
        return self.value or 0.0


@dataclass
class TrendForecaster:
    window: int = 32
    samples: deque[float] = field(default_factory=lambda: deque(maxlen=32))

    def observe(self, sample: float) -> None:
        self.samples.append(sample)

    def slope(self) -> float:
        n = len(self.samples)
        if n < 2:
            return 0.0
        xs = range(n)
        mean_x = (n - 1) / 2
        mean_y = sum(self.samples) / n
        numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, self.samples))
        denominator = sum((x - mean_x) ** 2 for x in xs)
        return numerator / denominator if denominator else 0.0

    def forecast(self, horizon: int = 1) -> float:
        if not self.samples:
            return 0.0
        return max(0.0, self.samples[-1] + self.slope() * horizon)

    def remaining_until(self, threshold: float) -> float | None:
        """Ticks until the trend crosses ``threshold``; None if it never will."""
        if not self.samples:
            return None
        slope = self.slope()
        if abs(slope) <= 1e-9:
            return None
        eta = (threshold - self.samples[-1]) / slope
        return eta if eta >= 0 else None


@dataclass
class Workload:
    name: str
    demand: dict[str, float]
    priority: int = 3
    duration: float = 1.0


@dataclass
class Admission:
    admitted: bool
    reason: str
    forecast: dict[str, float]
    headroom: dict[str, float]
    throttle: float = 1.0


class ResourceManager:
    def __init__(self, capacity: dict[str, float] | None = None) -> None:
        self.capacity = {"cpu": 100.0, "memory": 100.0, "io": 100.0, "gpu": 100.0}
        self.capacity.update(capacity or {})
        self.ewma = {metric: EwmaForecaster() for metric in METRICS}
        self.trend = {metric: TrendForecaster() for metric in METRICS}
        self.utilisation = {metric: 0.0 for metric in METRICS}
        self.admissions = {"admitted": 0, "throttled": 0, "rejected": 0}

    def observe(self, metric: str, value: float) -> None:
        if metric not in METRICS:
            raise KeyError(metric)
        self.utilisation[metric] = value
        self.ewma[metric].observe(value)
        self.trend[metric].observe(value)

    def forecast(self, horizon: int = 3) -> dict[str, float]:
        return {
            metric: round(max(self.ewma[metric].forecast(horizon), self.trend[metric].forecast(horizon)), 2)
            for metric in METRICS
        }

    def headroom(self, horizon: int = 3) -> dict[str, float]:
        return {metric: round(self.capacity[metric] - value, 2) for metric, value in self.forecast(horizon).items()}

    def admit(self, workload: Workload, horizon: int = 3) -> Admission:
        forecast = self.forecast(horizon)
        headroom = self.headroom(horizon)
        pressure = {
            metric: workload.demand.get(metric, 0.0) / max(1e-9, headroom[metric]) for metric in METRICS
        }
        worst = max(pressure.values())
        if worst <= 1.0:
            self.admissions["admitted"] += 1
            return Admission(True, "headroom sufficient", forecast, headroom)
        if worst <= 1.6 and workload.priority <= 2:
            self.admissions["throttled"] += 1
            return Admission(True, "admitted with throttling", forecast, headroom, throttle=round(1 / worst, 2))
        self.admissions["rejected"] += 1
        metric = max(pressure, key=pressure.get)
        return Admission(False, f"insufficient {metric} headroom (need {workload.demand.get(metric, 0):.1f}, have {headroom[metric]:.1f})", forecast, headroom)

    def allocate(self, workloads: Iterable[Workload]) -> dict[str, dict[str, float]]:
        """Proportional-fair split of remaining headroom by priority weight."""
        pending = list(workloads)
        headroom = self.headroom()
        weights = {w.name: 1.0 / max(1, w.priority) for w in pending}
        total_weight = sum(weights.values()) or 1.0
        allocation: dict[str, dict[str, float]] = {}
        for workload in pending:
            share = weights[workload.name] / total_weight
            allocation[workload.name] = {
                metric: round(max(0.0, min(headroom[metric] * share, workload.demand.get(metric, 0.0))), 2)
                for metric in METRICS
            }
        return allocation

    def pressure_index(self) -> float:
        return round(max(self.forecast()[m] / self.capacity[m] for m in METRICS), 3)

    def stats(self) -> dict:
        return {
            "capacity": self.capacity,
            "utilisation": {k: round(v, 2) for k, v in self.utilisation.items()},
            "forecast": self.forecast(),
            "headroom": self.headroom(),
            "pressure_index": self.pressure_index(),
            "admissions": dict(self.admissions),
        }
