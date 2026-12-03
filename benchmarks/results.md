# Aether benchmark results — 0.9.0 "Helios"

Host: `Linux-6.8.0-1055-gke-x86_64-with-glibc2.41` · Python `3.13.15` · generated 2026-12-03T14:39:41Z

Every value below is produced by `python benchmarks/run.py` on the host above.

## Headline metrics

| Metric | Measured | Target |
|---|---:|---:|
| Natural-language intent p95 | 0.236 ms | < 100 ms |
| Natural-language intent p99 | 0.299 ms | < 100 ms |
| End-to-end request p50 | 5.42 ms | < 500 ms |
| End-to-end request p95 | 16.23 ms | < 1500 ms |
| Throughput (single process) | 164 asks/s | > 20 asks/s |
| Task completion without intervention | 100.0% | > 95% |
| Time to first agent | 0.01 s | < 5 s |
| Memory retrieval p95 | 4.79 ms | < 25 ms |
| Kernel channel round-trip p99 | 0.077 ms | < 5 ms |
| Agent-to-agent handshake p50 | 10.330 ms | < 15 ms |
| Formal security model check | 0.81 ms | < 50 ms |
| Patch verification gate | 0.91 ms | < 100 ms |
| Self-healing cycle | 0.02 ms | < 100 ms |
| Energy efficiency (best placement) | 1111.11 GFLOP/J | maximize |
| Energy efficiency vs CPU-only | 13.00x | > 5x |
| Cross-platform feature parity | 100.0% | 100% |
| Platform-specific code share | 2.35% | < 15% |

## Scheduler: learned policy vs FIFO

| Policy | Average wait |
|---|---:|
| FIFO baseline | 16.301 |
| Learned (RL) | 14.506 |
| Improvement (average wait) | 11.01% |
| Deadline misses: FIFO → learned | 1039 → 889 (14.44% fewer) |

Decisions evaluated: 160 · learned states: 16 · training: 0.04 s

## Hardware placement

| Power mode | Device | Precision | Latency | Energy | GFLOP/J | SLA |
|---|---|---|---:|---:|---:|---|
| eco | npu0 | int8 | 0.87 ms | 0.0009 J | 1111.11 | met |
| balanced | gpu0 | int8 | 0.15 ms | 0.0039 J | 256.41 | met |
| performance | gpu0 | int8 | 0.15 ms | 0.0039 J | 256.41 | met |

## Cross-platform adapters

| Adapter | Canonical syscalls | Sandbox | Transport | Roots | Open translation |
|---|---:|---|---|---:|---|
| linux | 12 | yes | yes | 6 | yes |
| android | 12 | yes | yes | 6 | yes |
| windows | 12 | yes | yes | 6 | yes |
| macos | 12 | yes | yes | 6 | yes |

Feature parity: **100.0%** across 4 adapters and 5 features.

Platform-specific code: **200** lines of 8520 total (**2.35%**).

## Reliability

- Forged kernel frames rejected: 20/20
- Health probe: ok
- Formal model: 93 states, no reachable violation
- Autonomy failures observed: 0
