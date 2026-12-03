"""Behavioural anomaly detection with federated aggregation.

Each principal/action pair keeps streaming statistics per feature.  An event
is anomalous when any feature deviates beyond ``z_threshold`` standard
deviations from the learned baseline.  Devices exchange only aggregate
sufficient statistics (count, mean, M2) — never raw events — which is the
privacy property federated learning is chosen for.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RunningStats:
    count: int = 0
    mean: float = 0.0
    m2: float = 0.0

    def update(self, value: float) -> None:
        self.count += 1
        delta = value - self.mean
        self.mean += delta / self.count
        self.m2 += delta * (value - self.mean)

    @property
    def variance(self) -> float:
        return self.m2 / (self.count - 1) if self.count > 1 else 0.0

    @property
    def stddev(self) -> float:
        return math.sqrt(self.variance)

    def merge(self, other: "RunningStats") -> None:
        if other.count == 0:
            return
        if self.count == 0:
            self.count, self.mean, self.m2 = other.count, other.mean, other.m2
            return
        total = self.count + other.count
        delta = other.mean - self.mean
        self.mean = (self.mean * self.count + other.mean * other.count) / total
        self.m2 += other.m2 + delta * delta * self.count * other.count / total
        self.count = total

    def as_dict(self) -> dict[str, float | int]:
        return {"count": self.count, "mean": self.mean, "m2": self.m2}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RunningStats":
        return cls(int(data["count"]), float(data["mean"]), float(data["m2"]))


@dataclass(frozen=True, slots=True)
class AnomalyAlert:
    principal: str
    action: str
    score: float
    feature: str
    value: float
    baseline: float
    severity: str


@dataclass
class BehavioralAnomalyDetector:
    z_threshold: float = 4.0
    warmup: int = 8
    _stats: dict[tuple[str, str], dict[str, RunningStats]] = field(default_factory=dict)
    alerts: list[AnomalyAlert] = field(default_factory=list)

    def observe(
        self, principal: str, action: str, features: dict[str, float], record_alert: bool = True
    ) -> AnomalyAlert | None:
        key = (principal, action)
        bucket = self._stats.setdefault(key, {})
        worst: AnomalyAlert | None = None

        for name, value in features.items():
            stats = bucket.setdefault(name, RunningStats())
            if stats.count >= self.warmup and stats.stddev > 1e-9:
                z = abs(value - stats.mean) / stats.stddev
                if z >= self.z_threshold and (worst is None or z > worst.score):
                    worst = AnomalyAlert(
                        principal=principal,
                        action=action,
                        score=round(z, 2),
                        feature=name,
                        value=round(value, 3),
                        baseline=round(stats.mean, 3),
                        severity="critical" if z > 2 * self.z_threshold else "warning",
                    )
            stats.update(value)

        if worst is not None and record_alert:
            self.alerts.append(worst)
            if len(self.alerts) > 5000:
                del self.alerts[:1000]
        return worst

    def score(self, principal: str, action: str, features: dict[str, float]) -> float:
        bucket = self._stats.get((principal, action), {})
        worst = 0.0
        for name, value in features.items():
            stats = bucket.get(name)
            if stats and stats.count >= self.warmup and stats.stddev > 1e-9:
                worst = max(worst, abs(value - stats.mean) / stats.stddev)
        return round(worst, 3)

    # -- federated learning ----------------------------------------------
    def export_update(self) -> dict[str, dict[str, dict[str, float | int]]]:
        """Sufficient statistics only; raw observations never leave the device."""
        return {
            f"{principal}|{action}": {name: stats.as_dict() for name, stats in features.items()}
            for (principal, action), features in self._stats.items()
        }

    def federated_aggregate(
        self, updates: list[dict[str, dict[str, dict[str, float | int]]]]
    ) -> int:
        """Merge peer statistics into the local model; returns merged bucket count."""
        merged = 0
        for update in updates:
            for bucket_key, features in update.items():
                principal, _, action = bucket_key.partition("|")
                bucket = self._stats.setdefault((principal, action), {})
                for name, data in features.items():
                    bucket.setdefault(name, RunningStats()).merge(RunningStats.from_dict(data))
                merged += 1
        return merged

    def summary(self) -> dict[str, Any]:
        return {
            "buckets": len(self._stats),
            "alerts": len(self.alerts),
            "recent_alerts": [a.__dict__ for a in self.alerts[-5:]],
        }
