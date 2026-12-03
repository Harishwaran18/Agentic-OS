"""Shared contract for every platform adapter.

Adapters are deliberately *thin*.  All policy, scheduling, memory and agent
logic lives above this boundary, which is what keeps platform-specific code
below the 15% duplication budget measured by ``scripts/parity_report.py``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

CANONICAL_SYSCALLS: tuple[str, ...] = (
    "open",
    "read",
    "write",
    "close",
    "spawn",
    "map",
    "socket",
    "poll",
    "signal",
    "stat",
    "clock_gettime",
    "ioctl",
)


@dataclass(frozen=True, slots=True)
class TranslatedCall:
    canonical: str
    native: str
    args: tuple[Any, ...]
    notes: str = ""


@dataclass(frozen=True, slots=True)
class KernelTransport:
    """How the AI engine talks to the in-kernel helper module."""

    name: str
    ring_entries: int
    zero_copy: bool
    isolation: str
    latency_budget_us: int


@dataclass(frozen=True, slots=True)
class SandboxProfile:
    mechanism: str
    filesystem: str
    network: str
    syscall_filter: str


class PlatformAdapter:
    """Base adapter; subclasses override only the tables below."""

    name: str = "generic"
    os_family: str = "posix"
    kernel: str = "unknown"
    arch: str = "unknown"

    syscall_table: Mapping[str, str] = {}
    flag_table: Mapping[str, int] = {}
    path_roots: Mapping[str, str] = {}

    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        self.env = dict(os.environ if env is None else env)
        self.arch = self.env.get("AETHER_ARCH") or _machine()

    # -- identity ---------------------------------------------------------
    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "os_family": self.os_family,
            "kernel": self.kernel,
            "arch": self.arch,
            "syscalls_mapped": len(self.syscall_table),
            "coverage": round(
                len(self.syscall_table) / len(CANONICAL_SYSCALLS) * 100, 1
            ),
        }

    # -- syscall translation ---------------------------------------------
    def translate(self, op: str, *args: Any) -> TranslatedCall:
        native = self.syscall_table.get(op)
        if native is None:
            raise KeyError(f"{self.name}: no mapping for canonical syscall {op!r}")
        return TranslatedCall(canonical=op, native=native, args=args)

    def translate_open(self, path: str, flags: Iterable[str] = ("read",)) -> TranslatedCall:
        flag_bits = 0
        for flag in flags:
            flag_bits |= self.flag_table.get(flag, 0)
        return TranslatedCall(
            canonical="open",
            native=self.syscall_table["open"],
            args=(path, flag_bits, 0o644),
            notes=f"flags={','.join(sorted(flags))}",
        )

    # -- kernel transport -------------------------------------------------
    def kernel_transport(self) -> KernelTransport:
        return KernelTransport(
            name="generic-hmac-ring",
            ring_entries=1024,
            zero_copy=False,
            isolation="process",
            latency_budget_us=500,
        )

    # -- confinement ------------------------------------------------------
    def sandbox(self) -> SandboxProfile:
        return SandboxProfile(
            mechanism="directory-jail",
            filesystem="allow-list",
            network="deny-by-default",
            syscall_filter="none",
        )

    # -- platform services ------------------------------------------------
    def spawn_argv(self, argv: list[str]) -> list[str]:
        return list(argv)

    def power_state(self) -> dict[str, Any]:
        return {"source": "unknown", "battery_percent": None, "thermal": "nominal"}

    def roots(self) -> dict[str, Path]:
        home = Path(self.env.get("HOME") or self.env.get("USERPROFILE") or ".")
        mapping = {
            "home": home,
            "data": home / ".aether",
            "cache": home / ".cache" / "aether",
            "plugins": home / ".aether" / "plugins",
            "models": home / ".aether" / "models",
            "logs": home / ".aether" / "logs",
        }
        for key, raw in self.path_roots.items():
            mapping[key] = Path(self.env.get(key.upper(), raw)).expanduser()
        return mapping


def _machine() -> str:
    try:
        return os.uname().machine  # type: ignore[attr-defined]
    except AttributeError:
        return os.environ.get("PROCESSOR_ARCHITECTURE", "x86_64").lower()
