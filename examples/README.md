# Examples

Run from the repository root with the package importable:

```bash
python -m pip install -e .        # once
python examples/hello_aether.py
python examples/api_client.py
```

If you have not installed the package, put the repository root on `PYTHONPATH`:

```bash
PYTHONPATH=. python examples/hello_aether.py
PYTHONPATH=. python examples/api_client.py
```

| File | Shows |
|---|---|
| `hello_aether.py` | start, ask, memory, status, explain, stop |
| `api_client.py` | HTTP server + typed client + marketplace |
| `agents/summarizer.json` | minimal declarative agent |
| `agents/csv_analyst.json` | declarative agent with a write step and budgets |

Loading an example agent:

```python
from aether import AetherRuntime
from aether.sdk import AgentDefinition, build_agent

rt = AetherRuntime().start()
rt.registry.add(build_agent(AgentDefinition.from_file("examples/agents/summarizer.json")))
print(rt.ask("summarise notes.txt").text)
rt.stop()
```
