"""Automatic precision selection with an explicit accuracy budget.

Each precision has a speed multiplier and a measured-style accuracy risk.
The selector picks the fastest precision that stays inside the caller's
accuracy budget, is supported by the device, and (when the workload demands
it) is bit-reproducible.
"""

from __future__ import annotations

from dataclasses import dataclass

from aether.hal.device import Device

SPEEDUP = {"fp32": 1.0, "fp16": 2.0, "bf16": 1.9, "int8": 4.0, "int4": 8.0}
ACCURACY_RISK = {"fp32": 0.0, "fp16": 0.001, "bf16": 0.002, "int8": 0.010, "int4": 0.050}
ENERGY_FACTOR = {"fp32": 1.0, "fp16": 0.6, "bf16": 0.62, "int8": 0.35, "int4": 0.22}
DETERMINISTIC = {"fp32", "bf16", "int8"}

PRECISIONS = ("fp32", "bf16", "fp16", "int8", "int4")


@dataclass(frozen=True, slots=True)
class PrecisionChoice:
    precision: str
    speedup: float
    accuracy_risk: float
    reason: str


def choose(device: Device, max_accuracy_loss: float = 0.01, require_deterministic: bool = False) -> PrecisionChoice:
    candidates = [p for p in PRECISIONS if p in device.flops]
    if not candidates:
        best_key = max(device.flops, key=device.flops.get)
        return PrecisionChoice(best_key, 1.0, 0.0, f"device only advertises {best_key}")

    def allowed(p: str) -> bool:
        if ACCURACY_RISK[p] > max_accuracy_loss:
            return False
        if require_deterministic and p not in DETERMINISTIC:
            return False
        return True

    usable = [p for p in candidates if allowed(p)]
    if not usable:
        fallback = max(candidates, key=lambda p: SPEEDUP[p])
        return PrecisionChoice(
            fallback,
            1.0,
            ACCURACY_RISK[fallback],
            "accuracy/determinism budget forbids the faster options",
        )

    best = max(usable, key=lambda p: (SPEEDUP[p], -ACCURACY_RISK[p]))
    reason = (
        f"{best} gives {SPEEDUP[best]:.1f}x over fp32 with {ACCURACY_RISK[best] * 100:.1f}% "
        f"accuracy risk (budget {max_accuracy_loss * 100:.1f}%)"
    )
    return PrecisionChoice(best, SPEEDUP[best], ACCURACY_RISK[best], reason)
