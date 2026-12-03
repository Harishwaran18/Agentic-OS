"""Heterogeneous placement and power-performance optimisation.

Scoring is a weighted sum of estimated latency and energy, with hard
penalties for missing the latency SLA or exceeding the energy budget.  The
weights change with the power mode, which is how the same dispatcher serves
a battery-powered phone and a wall-powered workstation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from aether.hal.device import AccelType, Device, DeviceRegistry, detect_devices
from aether.hal.precision import ACCURACY_RISK, ENERGY_FACTOR, choose

POWER_MODES = {
    "eco": {"latency": 0.1, "energy": 0.9},
    "balanced": {"latency": 0.6, "energy": 0.4},
    "performance": {"latency": 0.95, "energy": 0.05},
}


@dataclass(frozen=True, slots=True)
class WorkloadProfile:
    name: str
    flops: float
    memory_gb: float = 0.5
    latency_sla_ms: float = 100.0
    energy_budget_j: float = 1.0
    max_accuracy_loss: float = 0.01
    deterministic: bool = False
    prefers: AccelType | None = None
    sparse: bool = False


@dataclass(frozen=True, slots=True)
class Placement:
    workload: str
    device_id: str
    kind: str
    precision: str
    latency_ms: float
    energy_j: float
    score: float
    meets_sla: bool
    rationale: str

    def as_dict(self) -> dict:
        return {
            "workload": self.workload,
            "device": self.device_id,
            "kind": self.kind,
            "precision": self.precision,
            "latency_ms": round(self.latency_ms, 3),
            "energy_j": round(self.energy_j, 4),
            "score": round(self.score, 4),
            "meets_sla": self.meets_sla,
            "rationale": self.rationale,
        }


class Dispatcher:
    def __init__(self, registry: DeviceRegistry | None = None, power_mode: str = "balanced") -> None:
        self.registry = registry or DeviceRegistry()
        self.power_mode = power_mode if power_mode in POWER_MODES else "balanced"
        self.load: dict[str, float] = {}
        self.placements = 0

    # -- scoring ----------------------------------------------------------
    def _estimate(self, device: Device, workload: WorkloadProfile):
        choice = choose(device, workload.max_accuracy_loss, workload.deterministic)
        effective = device.throughput(choice.precision)
        if effective <= 0:
            return None
        compute_s = workload.flops / (effective * 1e12)
        memory_s = workload.memory_gb / max(1e-9, device.bandwidth_gbps)
        latency_ms = compute_s * 1000 + memory_s * 1000 + device.latency_us / 1000
        energy_j = device.power_w * (latency_ms / 1000) * ENERGY_FACTOR[choice.precision]
        return choice, latency_ms, energy_j

    def place(self, workload: WorkloadProfile, devices: Iterable[Device] | None = None) -> Placement | None:
        devices = list(devices or self.registry.devices())
        if workload.prefers is not None:
            preferred = [d for d in devices if d.kind == workload.prefers]
            devices = preferred or devices
        if workload.sparse:
            neuromorphic = [d for d in devices if d.kind == AccelType.NEUROMORPHIC]
            devices = neuromorphic or devices
        if not devices:
            return None

        weights = POWER_MODES[self.power_mode]
        best: Placement | None = None
        for device in devices:
            estimate = self._estimate(device, workload)
            if estimate is None:
                continue
            choice, latency_ms, energy_j = estimate
            latency_norm = latency_ms / max(workload.latency_sla_ms, 1e-6)
            energy_norm = energy_j / max(workload.energy_budget_j, 1e-6)
            score = weights["latency"] * latency_norm + weights["energy"] * energy_norm
            score += self.load.get(device.id, 0.0) * 0.15
            meets_sla = latency_ms <= workload.latency_sla_ms
            if not meets_sla:
                score += 2.0
            if energy_j > workload.energy_budget_j:
                score += 1.0
            rationale = (
                f"{device.kind.value} {device.id} at {choice.precision}: "
                f"{latency_ms:.2f} ms, {energy_j:.4f} J, SLA {'met' if meets_sla else 'missed'}"
            )
            candidate = Placement(
                workload.name,
                device.id,
                device.kind.value,
                choice.precision,
                latency_ms,
                energy_j,
                score,
                meets_sla,
                rationale,
            )
            if best is None or candidate.score < best.score:
                best = candidate

        if best is not None:
            self.load[best.device_id] = self.load.get(best.device_id, 0.0) + 1.0
            self.placements += 1
        return best

    def distribute(self, workloads: Iterable[WorkloadProfile]) -> list[Placement]:
        ordered = sorted(workloads, key=lambda w: w.latency_sla_ms)
        return [p for w in ordered if (p := self.place(w)) is not None]

    def release(self, device_id: str, amount: float = 1.0) -> None:
        self.load[device_id] = max(0.0, self.load.get(device_id, 0.0) - amount)

    def stats(self) -> dict:
        return {
            "power_mode": self.power_mode,
            "placements": self.placements,
            "load": {k: round(v, 2) for k, v in self.load.items()},
            "devices": self.registry.summary(),
        }


class HALManager:
    """Facade the runtime talks to."""

    def __init__(self, power_mode: str = "balanced", devices: Iterable[Device] | None = None) -> None:
        self.registry = DeviceRegistry()
        for device in devices if devices is not None else detect_devices():
            self.registry.register(device)
        self.dispatcher = Dispatcher(self.registry, power_mode)

    def plan(self, workload: WorkloadProfile) -> dict:
        placement = self.dispatcher.place(workload)
        return placement.as_dict() if placement else {"error": "no suitable device"}

    def status(self) -> dict:
        return {"registry": self.registry.summary(), "dispatcher": self.dispatcher.stats()}

    def precision_table(self) -> dict:
        return {
            "speedup": dict(SPEEDUP),
            "accuracy_risk": dict(ACCURACY_RISK),
        }
