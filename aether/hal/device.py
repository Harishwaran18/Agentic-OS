"""Device model and local capability discovery.

Discovery is deliberately conservative and side-effect free: it inspects
standard device nodes and environment hints rather than shelling out to
vendor tools.  Missing hardware simply means fewer devices in the registry,
never a failure.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Mapping


class AccelType(str, Enum):
    CPU = "cpu"
    GPU = "gpu"
    NPU = "npu"
    TPU = "tpu"
    NEUROMORPHIC = "neuromorphic"


@dataclass
class Device:
    id: str
    kind: AccelType
    flops: dict[str, float]
    memory_gb: float
    bandwidth_gbps: float
    power_w: float
    latency_us: float = 10.0
    available: bool = True
    vendor: str = "generic"
    capabilities: set[str] = field(default_factory=lambda: {"dense"})

    def throughput(self, precision: str) -> float:
        return self.flops.get(precision, self.flops.get("fp32", 1.0))

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind.value,
            "memory_gb": self.memory_gb,
            "bandwidth_gbps": self.bandwidth_gbps,
            "power_w": self.power_w,
            "latency_us": self.latency_us,
            "available": self.available,
            "vendor": self.vendor,
            "precision": {p: round(v, 2) for p, v in self.flops.items()},
            "capabilities": sorted(self.capabilities),
        }


class DeviceRegistry:
    def __init__(self) -> None:
        self._devices: dict[str, Device] = {}

    def register(self, device: Device) -> None:
        self._devices[device.id] = device

    def unregister(self, device_id: str) -> None:
        self._devices.pop(device_id, None)

    def devices(self, kind: AccelType | None = None, available_only: bool = True) -> list[Device]:
        result = list(self._devices.values())
        if kind is not None:
            result = [d for d in result if d.kind == kind]
        if available_only:
            result = [d for d in result if d.available]
        return result

    def get(self, device_id: str) -> Device | None:
        return self._devices.get(device_id)

    def summary(self) -> dict:
        counts: dict[str, int] = {}
        for device in self._devices.values():
            counts[device.kind.value] = counts.get(device.kind.value, 0) + 1
        return {
            "devices": len(self._devices),
            "by_kind": counts,
            "total_tflops_fp32": round(sum(d.flops.get("fp32", 0.0) for d in self._devices.values()), 2),
            "total_power_w": round(sum(d.power_w for d in self._devices.values()), 1),
        }


def detect_devices(env: Mapping[str, str] | None = None) -> list[Device]:
    env = dict(os.environ if env is None else env)
    devices: list[Device] = []

    cores = os.cpu_count() or 1
    devices.append(
        Device(
            id="cpu0",
            kind=AccelType.CPU,
            flops={"fp32": cores * 0.05, "fp16": cores * 0.1, "int8": cores * 0.2, "int4": cores * 0.3},
            memory_gb=8.0,
            bandwidth_gbps=51.2,
            power_w=15.0 if cores <= 8 else 45.0,
            latency_us=5.0,
            vendor="generic",
            capabilities={"dense", "deterministic", "scalar"},
        )
    )

    gpu_nodes = [Path("/dev/nvidia0"), Path("/dev/dri/renderD128")]
    if any(node.exists() for node in gpu_nodes) or env.get("AETHER_GPU"):
        devices.append(
            Device(
                id="gpu0",
                kind=AccelType.GPU,
                flops={"fp32": 12.0, "fp16": 24.0, "bf16": 24.0, "int8": 48.0, "int4": 96.0},
                memory_gb=8.0,
                bandwidth_gbps=448.0,
                power_w=75.0,
                latency_us=18.0,
                vendor="discrete",
                capabilities={"dense", "tensor"},
            )
        )

    if any(Path(f"/dev/accel{i}").exists() for i in range(4)) or env.get("AETHER_NPU"):
        devices.append(
            Device(
                id="npu0",
                kind=AccelType.NPU,
                flops={"fp16": 6.0, "int8": 12.0, "int4": 24.0},
                memory_gb=2.0,
                bandwidth_gbps=64.0,
                power_w=3.0,
                latency_us=8.0,
                vendor="mobile",
                capabilities={"dense", "always-on"},
            )
        )

    if env.get("TPU_NAME") or env.get("AETHER_TPU"):
        devices.append(
            Device(
                id="tpu0",
                kind=AccelType.TPU,
                flops={"bf16": 180.0, "int8": 360.0},
                memory_gb=16.0,
                bandwidth_gbps=1200.0,
                power_w=200.0,
                latency_us=25.0,
                vendor="cloud",
                capabilities={"dense", "tensor"},
            )
        )

    if env.get("AETHER_NEUROMORPHIC"):
        devices.append(
            Device(
                id="neuromorphic0",
                kind=AccelType.NEUROMORPHIC,
                flops={"int4": 0.5, "event": 5.0},
                memory_gb=0.5,
                bandwidth_gbps=8.0,
                power_w=0.05,
                latency_us=1.0,
                vendor="loihi-class",
                capabilities={"sparse", "event-driven", "ultra-low-power"},
            )
        )

    return devices
