# Windows NT integration

**Status:** 📐 specification + reference skeleton. Not built in CI, not signed, not shipped.

AETHER on Windows has two components:

| Component | Type | Responsibility |
|---|---|---|
| `aether_bridge.sys` | KMDF driver | section ring, frame verification, sandbox handle, ETW |
| `aetherd.exe` | Windows service | hosts the runtime, owns the ring, serves the API |

---

## Driver design

### Objects

```
\Device\AetherBridge                  control device
\Device\AetherBridge\Ring0            section-backed ring (one per session)
\BaseNamedObjects\AetherRing0         section name for user-mode mapping
```

- The driver creates a control device in `DriverEntry` and registers a `WDFQUEUE` for
  `IRP_MJ_CREATE`, `IRP_MJ_DEVICE_CONTROL`, `IRP_MJ_CLEANUP` and `IRP_MJ_CLOSE`.
- `IOCTL_AETHER_RING_ATTACH` maps a section object created by the service; the driver validates
  the section size against `entries * sizeof(aether_frame_desc_t) + data_size`.
- `IOCTL_AETHER_RING_WAIT` completes asynchronously when a frame is available (inverted call),
  so the service does not poll.
- `IOCTL_AETHER_SANDBOX_APPLY` accepts an `aether_sandbox_t` and installs an AppContainer SID
  plus a job object with memory/CPU limits.

### Security

- The device SDDL grants access only to `SYSTEM` and the AppContainer SID of the service:
  `D:P(A;;GA;;;SY)(A;;GA;;;AC)`.
- The driver verifies the frame HMAC **before** reading `payload_off`, so a malicious descriptor
  cannot cause an out-of-bounds read.
- All user pointers are probed with `WdfRequestRetrieveInputBuffer` /
  `WdfRequestRetrieveOutputBuffer`; no raw `ProbeForRead`.
- Ring indices are validated against `entries` on every access; a torn index fails the request
  and increments `rejected`.
- The driver never blocks on user mode. If the service dies, pending waits are cancelled and the
  ring is detached.

### ETW

Provider `Aether-Bridge` emits:

| Event | Fields |
|---|---|
| `FrameReceived` | seq, op, payload_len, qpc |
| `FrameRejected` | seq, reason (`mac`, `seq`, `bounds`, `sandbox`) |
| `SandboxApply` | kind, flags, path_count |
| `RingReset` | dropped, rejected |

The audit chain in user mode consumes these events so kernel-side rejections are visible in the
same log as policy decisions.

---

## Build and install (when the driver lands)

```powershell
# Requires WDK 10.0.22621+ and Visual Studio 2022
msbuild platform\windows\driver\aether_bridge.vcxproj /p:Configuration=Release /p:Platform=x64
inf2cat /driver:platform\windows\driver /os:10_X64
signtool sign /fd SHA256 /a /tr http://timestamp.digicert.com /td SHA256 aether_bridge.sys
pnputil /add-driver aether_bridge.inf /install
sc.exe create AetherDaemon binPath= "C:\Program Files\Aether\aetherd.exe" start= auto
```

The `.vcxproj`, `.inf` and signing files are not in this repository yet; 0.9 ships the skeleton
C file and this build plan. WHQL submission is a Q2 roadmap item. Until then, use the userspace
adapter:

```python
from aether import AetherRuntime
rt = AetherRuntime().start()   # WindowsAdapter, AppContainer descriptor, no driver required
```

---

## Conformance checklist

- [ ] 10k round-trips, zero corruption, p99 < 150 µs
- [ ] replayed frame rejected
- [ ] tampered payload/MAC rejected
- [ ] sequence gap detected
- [ ] 40 sandbox escape attempts denied
- [ ] forced service kill leaves no stuck IRP
- [ ] driver unload leaves no device object or section
- [ ] 72 h soak with no pool leak
