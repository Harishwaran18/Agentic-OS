## What changed and why

<!-- One paragraph. Link the issue. -->

## How it was verified

<!-- Commands and results. Paste the relevant test/benchmark output. -->

```
python -m unittest discover -s tests -t .
python benchmarks/run.py --quick
```

## Risk

- [ ] Security-sensitive (policy, crypto, audit, sandbox, update)
- [ ] Public API change (documented + versioned)
- [ ] Performance-sensitive (benchmark delta below)
- [ ] Platform-specific (Linux / macOS / Windows / Android)

## Checklist

- [ ] Tests added or updated
- [ ] Docs updated (`README`, `docs/`, ADR if architectural)
- [ ] No new runtime dependency without an RFC
- [ ] Benchmark regression explained, if any
- [ ] Commit messages follow Conventional Commits
