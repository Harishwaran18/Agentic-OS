# Android integration

**Status:** 📐 specification + reference skeleton. The userspace adapter (`AndroidAdapter`) is
implemented and tested; the Binder service and native bridge are not built in CI.

AETHER on Android is a **system service** plus a native daemon. Applications talk to it over
Binder; the service talks to the kernel through a Binder/ashmem ring.

---

## Components

| Component | Type | Responsibility |
|---|---|---|
| `os.aether.AetherService` | system service (Kotlin) | Binder surface, lifecycle, foreground notification |
| `aetherd` | native daemon (C++) | ring, frame verification, sandbox, HAL probes |
| `libaether_jni.so` | JNI bridge | marshals Binder calls to the daemon |
| SELinux policy | `aether.te` | domain isolation and allow-list |

```
app ──Binder──► AetherService ──JNI──► aetherd ──ring──► kernel / HAL
```

---

## Binder surface

See [`app/src/main/aidl/os/aether/IAetherService.aidl`](app/src/main/aidl/os/aether/IAetherService.aidl):

```aidl
String ask(String text, boolean approve);
String status();
String health();
byte[] exportState();
void importState(in byte[] bundle);
```

`ask` is synchronous for the reference implementation. A production service should expose an
asynchronous `askAsync` with a callback and a per-caller timeout, because a HIGH-risk action may
wait on user approval.

---

## SELinux

```te
type aether, domain;
type aether_exec, exec_type, file_type, vendor_file_type;
init_daemon_domain(aether)

# Binder access is allow-listed per client domain, not to everyone.
allow aether system_server:binder call;
allow aether aether_service:service_manager find;
allow aether aether_data_file:dir rw_dir_perms;
allow aether aether_data_file:file create_file_perms;

# No raw block device, no module load, no ptrace.
neverallow aether { block_device }:dir *;
neverallow aether self:capability sys_module;
```

The service runs in its own domain with `binder_call` only to allow-listed clients. Agent
workloads run in an isolated process with a reduced seccomp filter and no network unless
`net.fetch` is granted.

---

## HAL and accelerators

- `libhardware` enumerates GPU/NPU; `AETHER_NPU=1` and vendor properties feed `detect_devices`.
- NNAPI is used for quantised inference when a model backend is configured; the reference runtime
  does not require it.
- The power model reads `PowerManager` thermal status and current limits, so `eco` mode can
  defer background work.

---

## Build (when the service lands)

```bash
# AOSP tree
m os.aether.AetherService
m aetherd
adb push out/target/product/$DEVICE/system/bin/aetherd /data/local/tmp/
adb shell su -c 'setenforce 0'   # development only
adb shell am startservice os.aether/.AetherService
```

No Gradle project files ship in 0.9. The Kotlin and AIDL sources are reference
implementations to drop into your platform tree or app module; add a `build.gradle.kts` with the
`aidl` and `externalNativeBuild` options enabled.

The service must be a privileged app (`privapp-permissions`) or a system service to hold the
Binder name at boot.

---

## Conformance checklist

- [ ] Binder round-trip < 300 µs on a mid-range device
- [ ] replay/tamper/sequence-gap rejected in the native ring
- [ ] SELinux denial suite passes (no unexpected `avc: denied`)
- [ ] service survives low-memory kill and re-registers
- [ ] Doze/thermal behaviour respects `eco`
- [ ] 72 h soak with no fd leak
