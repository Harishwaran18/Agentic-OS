"""Linux adapter — io_uring transport, seccomp-bpf confinement, cgroup v2."""

from __future__ import annotations

from aether.platform_adapters.base import (
    KernelTransport,
    PlatformAdapter,
    SandboxProfile,
)


class LinuxAdapter(PlatformAdapter):
    name = "linux"
    os_family = "posix"
    kernel = "linux"
    syscall_table = {
        "open": "openat",
        "read": "read",
        "write": "write",
        "close": "close",
        "spawn": "clone3+execve",
        "map": "mmap",
        "socket": "socket",
        "poll": "epoll_wait",
        "signal": "rt_sigaction",
        "stat": "statx",
        "clock_gettime": "clock_gettime",
        "ioctl": "ioctl",
    }
    flag_table = {"read": 0, "write": 1, "create": 64, "truncate": 512, "append": 1024}

    def kernel_transport(self) -> KernelTransport:
        return KernelTransport(
            name="io_uring+shared-ring",
            ring_entries=4096,
            zero_copy=True,
            isolation="seccomp-bpf",
            latency_budget_us=120,
        )

    def sandbox(self) -> SandboxProfile:
        return SandboxProfile(
            mechanism="landlock+seccomp",
            filesystem="mount-namespace allow-list",
            network="net-namespace, deny-by-default",
            syscall_filter="seccomp-bpf allow-list",
        )

    def power_state(self) -> dict:
        return {"source": "ac", "battery_percent": None, "thermal": "nominal", "api": "/sys/class/power_supply"}
