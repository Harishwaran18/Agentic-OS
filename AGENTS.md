# Repository guide for AI agents

AETHER is a dependency-free Python reference implementation of an agentic OS core. Read
`docs/ARCHITECTURE.md` before changing subsystem boundaries.

## Commands

```bash
python -m unittest discover -s tests -t . -v   # 81 tests, ~3 s
python benchmarks/run.py --quick               # ~2 s
python benchmarks/run.py                       # full, ~10 s, rewrites results.{json,md}
python -m aether ask "calculate 6*7"
python -m aether health --json
```

## Layout

```
aether/core            platform detection, kernel channel, event bus, errors
aether/platform_adapters  Linux / Android / Windows / macOS descriptors (keep thin)
aether/nlu             intent parser, dialogue sessions, interpreter + latency stats
aether/agents          tools, builtins, planner, executor, orchestrator, registry
aether/memory          SQLite store, episodic/semantic/procedural, sync bundles
aether/security        policy, audit chain, anomaly detection, X25519/AEAD, formal model
aether/runtime         engine, resources, RL scheduler, self-healing, sandbox, sessions
aether/hal             device registry, dispatcher, precision selection
aether/sdk             declarative definitions, sandboxed agents, marketplace
aether/update          AST patch audit, signed releases, staged rollout
aether/api             HTTP server, typed client, OpenAPI
aether/web             single-file console
```

## Invariants (do not break)

1. Every tool call goes through `security.authorize`; denial is final; approval is final (the
   executor must not fall back to a weaker plan after an approval gate).
2. Every decision is appended to the hash-chained audit log.
3. Platform adapters carry data, not logic; the core must not branch on OS.
4. High-risk actions require approval under `supervised` autonomy.
5. Generated patches are never executed; they are audited, staged and gated.

## CI

Linux and Windows run Python 3.11–3.13. macOS runs 3.13 and is
`continue-on-error`: GitHub's shared macOS pool often queues past the 15-minute
cancellation limit. Check the macOS job itself, not just the run colour.

## VM demo

`vm/run_demo.py` boots Alpine 3.22 in QEMU, mounts the repo read-only over 9p,
installs `python3` from `https://dl-cdn.alpinelinux.org/alpine/v3.22/main`
(the ISO's own repo at `/media/cdrom/apks` has no python3), runs
`python3 -m aether demo`, starts `aether serve`, then calls the guest API on
host port 8766. Without `/dev/kvm` it uses `-accel tcg,thread=multi`.

## Gotchas

- `Frame` is a frozen dataclass with slots. To simulate tampering in tests use
  `dataclasses.replace(frame, payload=...)`, not attribute assignment.
- `AuditLog.verify()` returns `(intact, first_bad_seq)`; `first_bad_seq == 0` means intact. Use
  `audit.count()` for the entry count.
- `SemanticMemory.neighbors()` returns `{"depth1": [Triple, ...], "depth2": [...]}`, not a list.
- The scheduler uses a heuristic floor plus a simulation shield; do not remove the shield without
  rerunning `RLScheduler.evaluate()` across 10–300 episodes.
- HAL `eco` weights energy 0.9 / latency 0.1; changing them changes placement tests.
- Tests use `tests.helpers.runtime()`, which creates a temp data dir and cleans it up. Never point
  tests at the real `~/.aether`.
- `Settings.extra` carries `scheduler_episodes`; keep test runs small.
- All file IO pins `encoding="utf-8"`. Windows defaults to cp1252 and will fail on arrows and
  non-ASCII content otherwise.
- `PolicyEngine.authorize` normalizes `\` to `/` before glob matching, so resource rules stay
  platform-neutral. Keep new rules in POSIX form.
- `aether/cli.py` and `benchmarks/run.py` reconfigure stdout/stderr to UTF-8; do not remove this
  or Windows consoles raise `UnicodeEncodeError`.

## Style

- Standard library only in `aether/`.
- Type hints on public functions, `from __future__ import annotations`.
- Comments explain why, not what. No changelog comments.
- Dataclasses with `slots=True` for hot-path records.
- New subsystem ⇒ tests + benchmark entry + docs.
