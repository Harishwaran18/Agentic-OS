"""Hardware abstraction: heterogeneous devices, precision, placement."""

from __future__ import annotations

from aether.hal.device import AccelType, Device, DeviceRegistry, detect_devices
from aether.hal.dispatcher import (
    POWER_MODES,
    Dispatcher,
    HALManager,
    Placement,
    WorkloadProfile,
)
from aether.hal.precision import ACCURACY_RISK, PRECISIONS, SPEEDUP, PrecisionChoice, choose

__all__ = [
    "ACCURACY_RISK",
    "POWER_MODES",
    "PRECISIONS",
    "SPEEDUP",
    "AccelType",
    "Device",
    "DeviceRegistry",
    "Dispatcher",
    "HALManager",
    "Placement",
    "PrecisionChoice",
    "WorkloadProfile",
    "choose",
    "detect_devices",
]
