"""Android adapter.

Android is Linux underneath, so it inherits the Linux syscall table and only
overrides the deltas that actually differ: Binder IPC, SELinux confinement,
the Android power/thermal HAL and job scheduling.  This is the concrete
demonstration that a new platform costs tens of lines, not thousands.
"""

from __future__ import annotations

from aether.platform_adapters.base import KernelTransport, SandboxProfile
from aether.platform_adapters.linux import LinuxAdapter


class AndroidAdapter(LinuxAdapter):
    name = "android"
    kernel = "android-linux"

    syscall_table = {**LinuxAdapter.syscall_table, "poll": "epoll_pwait"}

    def kernel_transport(self) -> KernelTransport:
        return KernelTransport(
            name="binder+ashmem-ring",
            ring_entries=2048,
            zero_copy=True,
            isolation="selinux-domain",
            latency_budget_us=180,
        )

    def sandbox(self) -> SandboxProfile:
        return SandboxProfile(
            mechanism="selinux+isolated-process",
            filesystem="app-scoped storage",
            network="INTERNET permission + per-uid firewall",
            syscall_filter="seccomp-bpf (zygote policy)",
        )

    def power_state(self) -> dict:
        return {
            "source": "battery",
            "battery_percent": None,
            "thermal": "nominal",
            "api": "android.os.PowerManager + ThermalService",
            "doze_aware": True,
        }
