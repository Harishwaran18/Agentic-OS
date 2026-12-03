# Linux integration

**Status:** 📐 specification + reference skeleton. The userspace adapter
(`LinuxAdapter`) is implemented and tested.

AETHER on Linux has two modes:

1. **Userspace mode (default, works today).** The runtime runs as a service; sandboxing uses
   seccomp-bpf, landlock and namespaces. No module required.
2. **Bridge mode (roadmap Q3).** An out-of-tree module plus eBPF observability gives a
   zero-copy ring and kernel-side frame verification.

---

## Userspace mode

```bash
python -m aether serve --port 8765 --token "$AETHER_TOKEN"
```

| Concern | Implementation |
|---|---|
| Sandbox | seccomp-bpf allow-list, landlock path rules, mount namespace |
| Transport | in-process ring (`SecureChannel`), descriptor `io_uring+shared-ring` |
| Observability | `/proc`, `/sys`, optional eBPF tracepoints |
| Power | `power_state()` reads `/sys/class/power_supply` and `cpufreq` |

The descriptor is honest about the intended transport; the userspace backend uses the same frame
protocol so behaviour is identical when the module arrives.

---

## Bridge mode (Q3)

### Module

```
aether_bridge.ko
├── misc device /dev/aether
├── per-session ring (memfd or mmap'd vmalloc region)
├── io_uring registration for the fast path
├── frame HMAC verification (key from keyring)
└── debugfs counters: sent, verified, rejected, dropped, p50/p99
```

Design rules:

- `ioctl(AETHER_IOC_ATTACH)` maps a ring created by the daemon; size validated against
  `entries * sizeof(aether_frame_desc_t) + data_size`.
- `poll()` waits for a frame; `read()` copies a descriptor and payload; `write()` submits a
  response.
- The module verifies the MAC before dereferencing `payload_off`.
- The key is provisioned through the kernel keyring at daemon start and rotated on session
  boundary.
- `rmmod` drains the ring and fails in-flight operations cleanly.

### eBPF subset

For observability without a module, a set of eBPF programs (CO-RE) can:

- trace agent syscalls and emit `FrameReceived` equivalents;
- enforce a seccomp-equivalent allow-list for tagged processes;
- export latency histograms through a BPF map.

This subset is read-mostly; enforcement of the ring protocol requires the module.

---

## Build and load (when the module lands)

```bash
make -C platform/linux M=$PWD/platform/linux modules
sudo insmod platform/linux/aether_bridge.ko ring_entries=4096
sudo chmod 0600 /dev/aether
python -m aether serve --bridge /dev/aether
```

No `Makefile` or module source ships in 0.9; the module design and ABI are specified here and in
`../shared/aether_ring.h`. CI builds against Ubuntu 22.04/24.04 and Fedora 40 kernel headers once
the module lands; a load test runs in a VM.

---

## Conformance checklist

- [ ] 10k round-trips, p99 < 120 µs
- [ ] replay rejected
- [ ] tampered MAC rejected
- [ ] sequence gap detected
- [ ] landlock/seccomp escape suite denied (40 cases)
- [ ] daemon kill leaves no stuck io_uring request
- [ ] `rmmod` clean, no leaked ring
- [ ] 72 h soak
