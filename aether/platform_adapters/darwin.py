"""macOS adapter — Mach port transport, Seatbelt sandbox, IOKit power."""

from __future__ import annotations

from aether.platform_adapters.base import (
    KernelTransport,
    PlatformAdapter,
    SandboxProfile,
)


class DarwinAdapter(PlatformAdapter):
    name = "macos"
    os_family = "posix"
    kernel = "xnu"

    syscall_table = {
        "open": "open",
        "read": "read",
        "write": "write",
        "close": "close",
        "spawn": "posix_spawn",
        "map": "mmap",
        "socket": "socket",
        "poll": "kevent",
        "signal": "sigaction",
        "stat": "fstatat",
        "clock_gettime": "mach_absolute_time",
        "ioctl": "ioctl",
    }
    flag_table = {"read": 0, "write": 1, "create": 512, "truncate": 1024, "append": 8}

    def kernel_transport(self) -> KernelTransport:
        return KernelTransport(
            name="mach-port+shared-ring",
            ring_entries=2048,
            zero_copy=True,
            isolation="seatbelt-profile",
            latency_budget_us=140,
        )

    def sandbox(self) -> SandboxProfile:
        return SandboxProfile(
            mechanism="seatbelt (sandbox_init)",
            filesystem="sandbox-profile allow-list",
            network="sandbox-profile, deny-by-default",
            syscall_filter="seatbelt + hardened runtime",
        )

    def power_state(self) -> dict:
        return {"source": "ac", "battery_percent": None, "thermal": "nominal", "api": "IOKit IOPMrootDomain"}
