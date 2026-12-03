# macOS integration

**Status:** 📐 specification. The userspace adapter (`DarwinAdapter`) is implemented and tested.

AETHER on macOS runs as a privileged helper plus a system extension. It does not ship a kernel
extension (kext); Apple’s supported path is EndpointSecurity and a Mach service.

---

## Components

| Component | Type | Responsibility |
|---|---|---|
| `AetherDaemon` | launchd agent | hosts the runtime, serves the API |
| `AetherSecurity` | system extension (EndpointSecurity) | observes process/file/network events |
| `AetherRing` | Mach service | shared-memory ring between daemon and extension |

---

## Design

- The daemon runs as a launchd agent in the user session for consumer use, and as a privileged
  helper (`SMJobBless` / `SMAppService`) for system-wide use.
- The security extension subscribes to `ES_EVENT_TYPE_AUTH_EXEC`, `AUTH_OPEN`,
  `AUTH_MOUNT` and `NOTIFY_EXIT`. It consults a compiled allow-list derived from the sandbox
  descriptor and answers `ES_AUTH_RESULT_ALLOW/DENY`.
- The ring uses a Mach memory object shared between the two processes; frames follow
  `platform/shared/aether_ring.h`.
- Seatbelt profiles confine agent workloads launched by the runtime:
  `(version 1)(deny default)(allow file-read* (subpath "/Users/.../sandbox"))...`

### Security notes

- EndpointSecurity requires the `com.apple.developer.endpoint-security.client` entitlement,
  granted by Apple. Apply early; this is the critical-path risk for macOS.
- The extension must fail closed: if the daemon is unreachable, `AUTH_*` events return
  `ES_AUTH_RESULT_DENY` for AETHER-tagged processes.
- Notarisation and hardened runtime are required for distribution.

---

## Build and install (when the extension lands)

```bash
xcodebuild -scheme AetherSecurity -configuration Release
codesign --deep --options runtime --sign "Developer ID Application: ..." AetherSecurity.systemextension
sudo cp -R AetherSecurity.systemextension /Library/SystemExtensions/
systemextensionsctl install /Library/SystemExtensions/AetherSecurity.systemextension
launchctl bootstrap gui/$UID ~/Library/LaunchAgents/dev.aether.daemon.plist
```

Userspace mode today:

```python
from aether import AetherRuntime
rt = AetherRuntime().start()   # DarwinAdapter, Seatbelt descriptor, no extension
```

---

## Conformance checklist

- [ ] 10k round-trips, p99 < 140 µs
- [ ] replay/tamper/sequence-gap rejected
- [ ] 40 Seatbelt escape attempts denied
- [ ] daemon kill → extension fails closed
- [ ] notarised build launches on macOS 13 and 14
- [ ] 72 h soak with no panic
