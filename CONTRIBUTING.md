# Contributing to AETHER

Thanks for helping build an open agentic OS. This guide keeps contributions fast to review and
safe to ship.

---

## Ground rules

- Be respectful — see [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
- Security issues go to the private channel in [`SECURITY.md`](SECURITY.md), never a public issue.
- Every change needs a test. A bug fix needs a test that fails before the fix.
- Keep the core dependency-free. New runtime dependencies need an RFC (see `docs/adr/`).
- Platform-specific code belongs in `aether/platform_adapters/` or `platform/`; the core must
  never branch on the OS name.

---

## Development setup

```bash
git clone https://github.com/Harishwaran18/Agentic-OS.git
cd Agentic-OS
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -t . -v
python benchmarks/run.py --quick
```

Requirements: Python 3.11+. No services, no GPU, no network needed for the test suite.

---

## What to work on

| Label | Meaning |
|---|---|
| `good first issue` | Small, well-scoped, has acceptance criteria |
| `help wanted` | Maintainers want a contributor to own it |
| `kernel` | Driver/bridge work; requires platform expertise |
| `security` | Needs review from the security maintainer |
| `docs` | Documentation-only |

Good first issues include: new intent phrasings with tests, additional declarative agent
examples, adapter feature parity checks, benchmark tasks, and documentation fixes.

---

## Pull request process

1. Fork and branch from `main` (`feat/...`, `fix/...`, `docs/...`).
2. Keep the diff focused. One logical change per PR.
3. Add or update tests. Run the full suite.
4. Update docs if behaviour or public API changes.
5. Open a PR with:
   - what changed and why;
   - a before/after example or diagram for non-trivial changes;
   - test evidence (command + result);
   - risk notes (security, compatibility, performance).
6. Address review comments; resolve threads only after pushing a fix or documenting a decision.

### Commit messages

Conventional Commits, imperative mood:

```
feat(hal): add neuromorphic placement for sparse workloads
fix(executor): stop falling back after an approval gate
docs(architecture): specify Windows ALPC ring
test(memory): cover sync conflict logging
```

Add `Co-authored-by:` trailers when pairing.

### Definition of done

- [ ] Tests pass locally and in CI (Linux, macOS, Windows; Python 3.11–3.13)
- [ ] New behaviour is covered by a test
- [ ] Public API changes are documented and versioned
- [ ] No new runtime dependency without an RFC
- [ ] Benchmarks show no unexplained regression > 10%
- [ ] Security-relevant changes reviewed by a security maintainer

---

## Code style

- Standard library only in `aether/` unless an RFC approves otherwise.
- Type hints on public functions; `from __future__ import annotations` at the top.
- Small modules with a single responsibility; keep the platform adapters thin.
- Comments explain **why**, not **what**. No changelog comments in source.
- No bare `except:`; catch specific exceptions and add context.
- Prefer dataclasses with `slots=True` for hot-path records.
- Never log secrets, tokens, file contents or personal data.

Run a quick lint pass before pushing:

```bash
python -m compileall -q aether tests benchmarks
python -m unittest discover -s tests -t .
```

---

## Adding a platform adapter

1. Subclass `PlatformAdapter` in `aether/platform_adapters/<os>.py`.
2. Fill `syscall_table` for all 12 canonical calls.
3. Implement `sandbox()`, `kernel_transport()`, `roots()`, `power_state()`.
4. Register it in `ADAPTERS`.
5. Add a parity test; `benchmarks/run.py` must still report 100%.
6. Document the driver contract in `platform/<os>/README.md`.

---

## Adding a benchmark

See [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md). Keep it offline, under two seconds in `--quick`,
and add the metric definition to the table.

---

## RFCs and ADRs

Architectural changes start as an ADR in `docs/adr/`:

```
docs/adr/0005-my-decision.md
```

Use the existing files as a template: context, decision, consequences, alternatives. Open a PR
with status `proposed`; maintainers move it to `accepted` on merge.

---

## Release process

1. Update `CHANGELOG.md` and the version in `pyproject.toml` and `aether/__init__.py`.
2. Run the full suite and the full benchmark; commit `benchmarks/results.{json,md}`.
3. Tag `vX.Y.Z`; CI builds signed wheels and attaches them to the release.
4. Announce with the benchmark delta and any migration notes.

---

## Getting help

- Open a discussion for design questions.
- Open an issue for bugs with a minimal reproduction.
- For security, use the private advisory flow.
