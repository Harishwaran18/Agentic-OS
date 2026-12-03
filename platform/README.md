# Platform integration

The AETHER core is platform-agnostic. This directory holds everything that is not: the kernel
bridge contract, per-OS drivers, sandbox profiles and packaging notes.

> **Status:** specifications and reference skeletons. No signed driver ships in 0.9. The
> userspace runtime works on all four platforms today through the adapters in
> `aether/platform_adapters/`.

---

## The bridge contract

A bridge module implements five operations and nothing else:

```c
aether_ring_t *aether_ring_attach(uint32_t entries);
int  aether_ring_poll(aether_ring_t *ring, aether_frame_t *out);
int  aether_ring_submit(aether_ring_t *ring, const aether_frame_t *in);
int  aether_syscall_translate(uint32_t native_nr, uint32_t *canonical, void **args);
int  aether_sandbox_apply(const aether_sandbox_t *profile);
```

It must **not**:

- parse natural language or agent intent;
- make capability or policy decisions;
- call back into user mode synchronously;
- allocate unbounded memory or block indefinitely.

It **must**:

- verify the frame HMAC before dispatching;
- enforce strictly monotonic sequence numbers;
- expose read-only counters (sent, verified, rejected, latency);
- drain safely to a stop if the AI engine disappears.

Frame layout, op codes and the shared-memory protocol are in
[`shared/aether_ring.h`](shared/aether_ring.h). They mirror
`aether/core/kernel_bus.py` byte-for-byte.

---

## Per-platform status

| Platform | Transport | Sandbox | Driver status | Spec |
|---|---|---|---|---|
| Linux | `io_uring` + shared ring | seccomp-bpf + landlock | 📐 skeleton | [linux/](linux/README.md) |
| Android | Binder + ashmem ring | SELinux domain | 📐 skeleton | [android/](android/README.md) |
| Windows | ALPC + section ring | AppContainer + job | 📐 skeleton | [windows/](windows/README.md) |
| macOS | Mach port + shared ring | Seatbelt | 📐 skeleton | [macos/](macos/README.md) |

---

## Conformance suite (required for a driver to be “supported”)

A driver is supported when it passes, on real hardware:

1. **Frame conformance** — 10,000 round-trips, zero corruption, p99 within the platform budget.
2. **Replay** — a replayed frame is rejected and counted.
3. **Tamper** — a modified payload or MAC is rejected and counted.
4. **Sequence gap** — a dropped frame is detected; the ring recovers or fails closed.
5. **Sandbox** — 40 escape attempts (path traversal, symlink, socket, fork, ptrace, module load)
   are denied and audited.
6. **Crash safety** — killing the runtime mid-flight leaves no stuck operation.
7. **Unload** — the module unloads cleanly with no leaked ring or device object.
8. **Soak** — 72 hours under synthetic load with no leak and no panic.

The suite lives in `tests/` for the userspace path; hardware runs are tracked in the roadmap
(Q2–Q3).

---

## Security notes

- The bridge is part of the trusted computing base. It gets a separate review and a fuzzing
  target before it is enabled by default.
- Keys are provisioned from the platform keystore at boot and rotated per session.
- A compromised kernel defeats the runtime; the threat model says so explicitly.
