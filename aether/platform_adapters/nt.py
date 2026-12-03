"""Windows NT adapter — ALPC transport, WDF helper driver, AppContainer."""

from __future__ import annotations

from aether.platform_adapters.base import (
    KernelTransport,
    PlatformAdapter,
    SandboxProfile,
)


class WindowsAdapter(PlatformAdapter):
    name = "windows"
    os_family = "nt"
    kernel = "windows-nt"

    syscall_table = {
        "open": "NtCreateFile",
        "read": "NtReadFile",
        "write": "NtWriteFile",
        "close": "NtClose",
        "spawn": "NtCreateUserProcess",
        "map": "NtMapViewOfSection",
        "socket": "NtDeviceIoControlFile(AFD)",
        "poll": "NtWaitForMultipleObjects",
        "signal": "NtContinue",
        "stat": "NtQueryInformationFile",
        "clock_gettime": "NtQuerySystemTime",
        "ioctl": "NtDeviceIoControlFile",
    }
    flag_table = {"read": 0x80000000, "write": 0x40000000, "create": 0x2, "truncate": 0x4, "append": 0x8}

    def spawn_argv(self, argv: list[str]) -> list[str]:
        return ["cmd.exe", "/c", *argv]

    def kernel_transport(self) -> KernelTransport:
        return KernelTransport(
            name="alpc+section-ring",
            ring_entries=4096,
            zero_copy=True,
            isolation="appcontainer+job",
            latency_budget_us=150,
        )

    def sandbox(self) -> SandboxProfile:
        return SandboxProfile(
            mechanism="appcontainer+job-object",
            filesystem="brokered file access (capability SIDs)",
            network="Windows Filtering Platform, deny-by-default",
            syscall_filter="WDAC policy + token integrity level",
        )

    def power_state(self) -> dict:
        return {"source": "ac", "battery_percent": None, "thermal": "nominal", "api": "powercfg / CallNtPowerInformation"}
