# Agent SDK guide

AETHER agents are declarative. You describe **what tools an agent may use and under what
limits**; the runtime provides planning, policy, sandboxing, memory and explanation.

```python
from aether.sdk import AgentDefinition, build_agent

definition = AgentDefinition.from_file("examples/agents/summarizer.json")
agent = build_agent(definition)
```

---

## 1. Definition format

```json
{
  "name": "summarizer",
  "description": "Reads a document and returns a short summary",
  "version": "1.0.0",
  "author": "Aether Labs",
  "tools": ["fs.read", "text.summarise"],
  "limits": {
    "max_calls": 8,
    "max_seconds": 20,
    "max_bytes": 1048576
  },
  "autonomy": "supervised",
  "prompt": "You are a precise summariser. Never invent facts."
}
```

| Field | Type | Required | Rules |
|---|---|---|---|
| `name` | string | yes | `^[a-z][a-z0-9_-]{1,40}$` (2–41 chars), unique in the registry |
| `description` | string | yes | 10–500 characters |
| `version` | string | yes | semver |
| `author` | string | no | displayed in the marketplace |
| `tools` | string[] | yes | at least one; each must exist in the tool catalogue |
| `limits.max_calls` | int | no | 1–1000, default 20 |
| `limits.max_seconds` | number | no | 1–3600, default 60 |
| `limits.max_bytes` | int | no | 1–100 MiB, default 1 MiB |
| `autonomy` | enum | no | `suggest` \| `supervised` \| `autonomous` |
| `prompt` | string | no | ≤ 4000 characters |

`AgentDefinition.validate()` is strict: unknown tools, empty tool lists, bad names, out-of-range
limits and non-semver versions are rejected with a `DefinitionError` before anything runs.

---

## 2. Tool catalogue

Tools are the only way an agent touches the world. Each tool declares a capability, a layer and
a risk level:

| Tool | Capability | Layer | Risk | Deterministic |
|---|---|---|---|---|
| `fs.list` | `fs.list` | app | LOW | yes |
| `fs.read` | `fs.read` | app | LOW | yes |
| `fs.write` | `fs.write` | app | MEDIUM | yes |
| `text.summarise` | `compute` | app | LOW | yes |
| `text.analyse` | `compute` | app | LOW | yes |
| `calc` | `compute` | app | LOW | yes |
| `data.csv` | `fs.read` | app | LOW | yes |
| `memory.remember` | `memory.write` | agent | LOW | yes |
| `memory.recall` | `memory.read` | agent | LOW | yes |
| `memory.graph` | `memory.read` | agent | LOW | yes |
| `web.search` | `net.fetch` | network | HIGH | yes |
| `system.status` | `system.status` | service | LOW | yes |
| `system.heal` | `system.heal` | service | HIGH | yes |
| `hal.plan` | `hal.dispatch` | service | LOW | yes |
| `schedule.create` | `schedule.create` | service | MEDIUM | yes |
| `plugin.install` | `plugin.install` | service | HIGH | yes |
| `greet` | `help.read` | agent | LOW | yes |
| `help.list` | `help.read` | agent | LOW | yes |
| `app.open` | `app.open` | app | MEDIUM | yes |
| `agent.delegate` | `agent.delegate` | agent | MEDIUM | yes |

`AgentRegistry.capability_index()` returns the current mapping at runtime, so documentation and
behaviour cannot drift.

---

## 3. Sandbox guarantees

A `SandboxedAgent` enforces its definition at call time:

| Guarantee | Mechanism |
|---|---|
| No undeclared tool | `execute()` returns a failure for any tool not in `tools` |
| Call budget | counter compared with `max_calls` |
| Time budget | monotonic deadline checked before each call |
| Byte budget | payload size check |
| Filesystem | sandbox root resolution; escapes raise |
| Network | only if `net.fetch` is declared and granted by policy |
| Shell | never; no `subprocess`, no `eval` |

A definition cannot escalate by asking the planner for a different tool. The executor resolves
the tool from the agent's own registry; the definition's allow-list is authoritative.

---

## 4. Capability discovery and negotiation

```python
registry = rt.registry
providers = registry.providers("text.summarise")   # ranked by trust and cost
agent, tool = registry.resolve("text.summarise")   # first provider
```

Negotiation rules:

- the caller declares required limits;
- the provider declares its own limits;
- the **tighter** limit wins;
- if the caller requires a capability the provider does not have, negotiation fails before any
  side effect.

This is how composite agents are assembled without hard-coded imports.

---

## 5. Lifecycle

```
define → validate → build → register → plan → execute → reinforce → publish
```

1. **Define** a JSON file (or a Python `AgentDefinition`).
2. **Validate** against the tool catalogue.
3. **Build** a `SandboxedAgent`.
4. **Register** it with the runtime registry (`rt.registry.add(agent)`).
5. **Plan** — the orchestrator may select it for a matching intent or a delegation.
6. **Execute** under policy.
7. **Reinforce** — success/failure updates procedural memory.
8. **Publish** — sign and list it in the marketplace.

---

## 6. Marketplace

```python
from aether.sdk import Marketplace

market = Marketplace(data_dir / "plugins")
market.catalogue()                 # listings with signature status
market.install("research-pack")    # verify → validate → copy → register
market.revenue_report()            # gross, platform, per-author
market.uninstall("research-pack")
```

| Rule | Behaviour |
|---|---|
| Signature | HMAC-SHA256 over the canonical definition; tampering rejects the install |
| Tool validation | unknown tools reject the listing |
| Revenue | 70% author / 30% platform, computed from install events |
| Revocation | a revoked listing cannot be installed or loaded |

The reference catalogue ships four listings: `research-pack` (free), `data-analyst` ($4.99),
`memory-curator` ($2.99) and `system-ops` ($9.99). Each install registers its agent with the
runtime and records the transaction for revenue accounting.

---

## 7. HTTP API and client

```python
from aether.api import AetherClient

client = AetherClient("http://127.0.0.1:8765", token="secret")
client.health()
client.ask("summarise report.md")
client.agents()
client.install("research-pack")
client.search("launch date")
bundle = client.export_state()
client.import_state(bundle)
```

The client is a thin `urllib` wrapper with typed helpers and a single `_request` path for error
handling. It has no third-party dependencies.

---

## 8. Best practices

1. **Request the smallest tool set.** Every extra tool widens the attack surface.
2. **Set budgets.** `max_calls` and `max_seconds` are the difference between a bug and an
   outage.
3. **Prefer deterministic tools** for anything that must be reproducible.
4. **Do not put secrets in `prompt`.** Prompts are stored and may be exported in a state bundle.
5. **Version your definition.** The marketplace and the audit log both key on version.
6. **Test with the real registry.** `build_agent(definition)` validates against the live tool
   catalogue, so a typo fails at build time.
7. **Handle `pending_approval`.** Under supervision, a HIGH-risk action returns an approval
   request instead of executing; surface it to the user.

---

## 9. Example: a CSV analyst

```json
{
  "name": "csv_analyst",
  "description": "Profiles a CSV file and writes a short findings note",
  "version": "1.0.0",
  "author": "Aether Labs",
  "tools": ["fs.read", "data.profile", "text.summarise", "fs.write"],
  "limits": {"max_calls": 10, "max_seconds": 30, "max_bytes": 2097152},
  "autonomy": "supervised",
  "prompt": "Profile the data, state assumptions, and keep the note under 200 words."
}
```

Run it:

```python
from aether import AetherRuntime
from aether.sdk import AgentDefinition, build_agent

rt = AetherRuntime().start()
rt.registry.add(build_agent(AgentDefinition.from_file("examples/agents/csv_analyst.json")))
rt.sandbox.write_text("sales.csv", "region,revenue\nEMEA,120\nAPAC,90\n")
print(rt.ask("analyse sales.csv").text)
```
