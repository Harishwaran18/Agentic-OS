# Security policy

AETHER is an agent runtime that can read files, run tools and change system state. We treat its
security properties as part of the product, not as a feature added later.

---

## Reporting a vulnerability

**Do not open a public issue for a vulnerability.**

- Use GitHub private vulnerability reporting:
  <https://github.com/Harishwaran18/Agentic-OS/security/advisories/new>
- Or e-mail the maintainers listed in [`NOTICE`](NOTICE) with subject `AETHER SECURITY`.

Please include:

1. affected version and platform;
2. a minimal reproduction (script or steps);
3. impact assessment (what an attacker gains);
4. whether the issue is already public.

**Response targets**

| Stage | Target |
|---|---|
| Acknowledgement | 72 hours |
| Triage + severity | 7 days |
| Fix or mitigation plan | 30 days for HIGH/CRITICAL |
| Public advisory | after a fix ships, coordinated with the reporter |

We credit reporters in the advisory unless they ask to stay anonymous.

---

## Supported versions

| Version | Supported |
|---|---|
| 0.9.x (“Helios”) | ✅ security fixes |
| < 0.9 | ❌ |

---

## Threat model

### Assets

- user files and application data reachable from the sandbox;
- agent credentials and device identity keys;
- the audit log and policy configuration;
- the kernel bridge ring and its shared memory;
- cross-device state bundles.

### Adversaries

| Adversary | Capability | Primary controls |
|---|---|---|
| Malicious prompt / content | Controls text the agent processes | Tool schema validation, capability policy, no implicit tool selection from model output |
| Malicious third-party agent | Supplies a declarative definition and tools | Signed listings, tool allow-list, sandbox tiers, call/time/byte budgets |
| Compromised peer device | Holds a valid device key | Per-session ephemeral keys, revocation list, bundle signature, conflict log |
| Local unprivileged process | Can read world-readable files, attempt IPC | Sandbox profile, frame authentication, no ambient authority |
| Malicious kernel module | Full kernel privilege | Out of scope for the runtime; bridge is part of the TCB and reviewed separately |
| Supply-chain attacker | Modifies a release or dependency | Signed releases, pinned builds, reproducible wheels, no runtime dependencies |

### Trust boundaries

```
user text ──► NLU ──► planner ──► executor ──► tool ──► sandbox ──► OS
                    │            │
                    │            └── policy decision (authoritative)
                    └── model output is untrusted input, never an authorisation
```

The model (when one is configured) is **untrusted**. It can propose a plan, but the planner
validates tool names and arguments against the registry, and the executor re-checks every call
against policy. A model cannot grant itself a capability.

---

## Controls

### Capability policy

Every tool call is `(principal, action, resource, risk, layer)`. Default deny. Rules use glob
matching on principal, action and resource. Risk ceilings per rule. Trust floor 0.30. HIGH and
CRITICAL actions require human approval under `suggest`/`supervised` autonomy. Revocation is
exact-match and checked before rules.

See [`docs/ARCHITECTURE.md` §7](docs/ARCHITECTURE.md#7-security-framework).

### Audit chain

Append-only, hash-chained:

```
entry_hash = SHA256(prev_hash ‖ seq ‖ ts ‖ principal ‖ action ‖ resource ‖ risk ‖ outcome ‖ reason)
```

`verify()` recomputes the chain and reports the first bad sequence. Tampering is detectable;
deletion of a suffix is detectable by comparing the entry count against an external checkpoint
(recommended for production).

### Cryptography

| Purpose | Primitive | Notes |
|---|---|---|
| Agent-to-agent key agreement | X25519 (RFC 7748) | ephemeral per session, forward secrecy |
| Key derivation | HKDF-SHA256 | per-direction keys, transcript binding |
| AEAD | HMAC-SHA256 keystream + encrypt-then-MAC | reference implementation; swap for AES-256-GCM / ChaCha20-Poly1305 in production |
| Kernel frame integrity | HMAC-SHA256 | full 32-byte tag, monotonic sequence |
| Release signature | HMAC-SHA256 | key provisioned out of band; asymmetric signing is a roadmap item |
| Marketplace listing | HMAC-SHA256 over canonical JSON | tamper detection |

The pure-Python primitives exist so the protocol is testable everywhere and matches RFC vectors.
They are **not** constant-time in the way a native library is; production deployments must use a
native backend (libsodium, BoringSSL, platform crypto). This is stated rather than hidden.

### Sandboxing

| Platform | Mechanism |
|---|---|
| Linux | seccomp-bpf + landlock + namespaces |
| Android | SELinux domain + app sandbox |
| Windows | AppContainer + job object |
| macOS | Seatbelt profile |

The runtime never executes shell strings from model output. Tool arguments are validated against
the tool schema; paths are resolved inside the sandbox root; symlink escapes are rejected.

### Self-modification

Generated code is never executed in-process. It goes through:

1. AST allow-list audit (no `os`, `sys`, `subprocess`, `eval`, dunder access, network);
2. formal policy model check;
3. signature + staging;
4. cohort rollout with health gates;
5. human approval for critical patches;
6. automatic rollback on failure.

### Federated anomaly detection

Only aggregate statistics leave a device (mean/variance per `(principal, action)` bucket), never
raw events. Minimum cohort size and a noise floor are recommended before enabling federation
across tenants.

---

## Security-relevant defaults

| Setting | Default | Rationale |
|---|---|---|
| Autonomy | `supervised` | HIGH/CRITICAL actions pause for a human |
| Network tools | denied unless granted | `net.fetch` is a HIGH-risk capability |
| Filesystem writes | sandbox root only | policy resource glob `*/sandbox/*` |
| API auth | off for localhost, on when `--token` is set | explicit opt-in for remote exposure |
| Audit | always on | every decision appended |
| Plugin install | signature required | tampered listings rejected |
| Critical patches | human approval required | cannot be automated away |

---

## Known limitations

- The reference crypto is pure Python and not constant-time; use a native backend in production.
- The formal model verifies the reference policy machine, not the shipping kernel binary.
- Kernel drivers are stubs; the bridge is part of the trusted computing base once implemented.
- The audit chain detects tampering but not truncation unless an external checkpoint is kept.
- Denial-of-service against a local agent is bounded by budgets but not eliminated.
- Prompt injection can waste budget or produce a bad plan; it cannot exceed the principal's
  capability ceiling.

---

## Hardening checklist for operators

- [ ] Run with `--token` and TLS termination in front of the HTTP API.
- [ ] Keep autonomy at `supervised` for interactive users.
- [ ] Review the capability policy for your environment; remove unused grants.
- [ ] Export audit checkpoints to an external system.
- [ ] Pin plugin versions and verify signatures.
- [ ] Use a native crypto backend for agent-to-agent sessions.
- [ ] Keep the runtime and plugins patched; watch advisories.
