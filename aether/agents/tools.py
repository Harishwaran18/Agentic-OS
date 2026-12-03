"""Built-in tools.

Every tool returns a :class:`ToolResult`; failures are values, not exceptions,
so the executor can decide between retrying, backtracking, or surfacing the
error.  None of these tools touch the network unless configuration allows it.
"""

from __future__ import annotations

import ast
import csv
import io
import json
import math
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from typing import Any

from aether.agents.base import AgentContext, Tool, ToolResult
from aether.memory.embeddings import tokenize
from aether.security.zerotrust import Risk


def _path_resource(ctx: AgentContext, args: dict[str, Any]) -> str:
    try:
        return str(ctx.sandbox.resolve(args.get("path", ".")))
    except Exception:
        return str(args.get("path", "*"))


# -- filesystem -----------------------------------------------------------
def fs_list(ctx: AgentContext, path: str = ".") -> ToolResult:
    try:
        entries = ctx.sandbox.list_dir(path)
    except Exception as exc:
        return ToolResult.failure(f"cannot list {path!r}: {exc}")
    return ToolResult.success(
        {"path": path, "count": len(entries), "entries": entries},
        evidence=[e["path"] for e in entries[:10]],
    )


def fs_read(ctx: AgentContext, path: str) -> ToolResult:
    try:
        text = ctx.sandbox.read_text(path)
    except Exception as exc:
        return ToolResult.failure(f"cannot read {path!r}: {exc}")
    return ToolResult.success(
        {"path": path, "chars": len(text), "text": text},
        evidence=[path],
    )


def fs_write(ctx: AgentContext, path: str, content: str) -> ToolResult:
    try:
        written = ctx.sandbox.write_text(path, content)
    except Exception as exc:
        return ToolResult.failure(f"cannot write {path!r}: {exc}")
    return ToolResult.success({"path": str(written), "bytes": len(content.encode())}, evidence=[str(written)])


# -- text -----------------------------------------------------------------
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n{2,}")


def summarise_text(text: str, max_sentences: int = 5) -> dict[str, Any]:
    sentences = [s.strip() for s in _SENTENCE_RE.split(text) if s.strip()]
    if not sentences:
        return {"summary": "", "sentences": 0, "compression": 0.0, "keywords": []}
    frequencies = Counter(tokenize(text))
    scored = []
    for index, sentence in enumerate(sentences):
        tokens = tokenize(sentence)
        if not tokens:
            continue
        score = sum(frequencies[t] for t in tokens) / math.sqrt(len(tokens))
        scored.append((score, index, sentence))
    top = sorted(scored, reverse=True)[:max_sentences]
    chosen = [sentence for _, _, sentence in sorted(top, key=lambda item: item[1])]
    summary = " ".join(chosen)
    keywords = [word for word, _ in frequencies.most_common(8) if "_" not in word]
    return {
        "summary": summary,
        "sentences": len(sentences),
        "selected": len(chosen),
        "compression": round(1 - len(summary) / max(1, len(text)), 3),
        "keywords": keywords,
    }


def text_summarise(ctx: AgentContext, text: str, max_sentences: int = 5) -> ToolResult:
    if not text:
        return ToolResult.failure("nothing to summarise")
    return ToolResult.success(summarise_text(text, max_sentences))


def text_analyse(ctx: AgentContext, text: str) -> ToolResult:
    words = text.split()
    sentences = [s for s in _SENTENCE_RE.split(text) if s.strip()]
    frequencies = Counter(tokenize(text))
    analysis = {
        "characters": len(text),
        "words": len(words),
        "sentences": len(sentences),
        "avg_words_per_sentence": round(len(words) / max(1, len(sentences)), 2),
        "reading_time_s": round(len(words) / 3.5, 1),
        "top_terms": [w for w, _ in frequencies.most_common(10) if "_" not in w],
        "unique_ratio": round(len(set(words)) / max(1, len(words)), 3),
    }
    return ToolResult.success(analysis)


def calc(ctx: AgentContext, expression: str) -> ToolResult:
    try:
        tree = ast.parse(expression, mode="eval")
        value = _eval_node(tree.body)
    except Exception as exc:
        return ToolResult.failure(f"invalid expression: {exc}")
    return ToolResult.success({"expression": expression, "value": value})


_ALLOWED_OPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
    ast.Pow: lambda a, b: a**b,
}


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_OPS:
        return _ALLOWED_OPS[type(node.op)](_eval_node(node.left), _eval_node(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval_node(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    raise ValueError("expression contains a disallowed construct")


# -- data -----------------------------------------------------------------
def data_csv(ctx: AgentContext, path: str) -> ToolResult:
    try:
        text = ctx.sandbox.read_text(path)
    except Exception as exc:
        return ToolResult.failure(f"cannot read {path!r}: {exc}")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return ToolResult.failure("csv has no data rows")
    columns = list(rows[0].keys())
    numeric: dict[str, dict[str, float]] = {}
    for column in columns:
        values = []
        for row in rows:
            try:
                values.append(float(row[column]))
            except (TypeError, ValueError):
                continue
        if values:
            numeric[column] = {
                "count": len(values),
                "mean": round(sum(values) / len(values), 4),
                "min": round(min(values), 4),
                "max": round(max(values), 4),
            }
    return ToolResult.success({"rows": len(rows), "columns": columns, "numeric": numeric}, evidence=[path])


# -- memory ---------------------------------------------------------------
def memory_remember(ctx: AgentContext, statement: str) -> ToolResult:
    subject, predicate, obj = _as_triple(statement)
    ctx.memory.remember(subject, predicate, obj, confidence=0.9, source="agent")
    ctx.memory.record(ctx.session_id, "agent", "memory.remember", statement, salience=0.8)
    return ToolResult.success({"statement": statement, "triple": [subject, predicate, obj]})


def _as_triple(statement: str) -> tuple[str, str, str]:
    for marker in (" is ", " has ", " owns ", " depends on "):
        if marker in statement:
            subject, _, obj = statement.partition(marker)
            return subject.strip(), marker.strip(), obj.strip()
    return "user_note", "says", statement.strip()


def memory_recall(ctx: AgentContext, query: str) -> ToolResult:
    hits = ctx.memory.search(query, k=6)
    inferences = ctx.memory.infer(query, k=6)
    return ToolResult.success(
        {
            "hits": [{"kind": h.kind, "text": h.text, "score": round(h.score, 3)} for h in hits],
            "inferences": [i.as_dict() for i in inferences],
        },
        evidence=[h.id for h in hits],
    )


def memory_graph(ctx: AgentContext, entity: str) -> ToolResult:
    neighbourhood = ctx.memory.semantic.neighbors(entity, depth=2)
    return ToolResult.success({"entity": entity, "neighbourhood": {k: [t.text() for t in v] for k, v in neighbourhood.items()}})


# -- research -------------------------------------------------------------
def web_search(ctx: AgentContext, query: str, max_results: int = 5) -> ToolResult:
    if not getattr(ctx.settings, "allow_network", False):
        return ToolResult.failure("network access is disabled by configuration")
    url = "https://duckduckgo.com/html/?q=" + urllib.parse.quote(query)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "AetherOS/0.9 (+agentic)"})
        with urllib.request.urlopen(request, timeout=6) as response:
            html = response.read(400_000).decode("utf-8", "replace")
    except Exception as exc:
        return ToolResult.failure(f"search failed: {exc}")
    results = []
    for match in re.finditer(r'<a rel="nofollow" class="result__a" href="([^"]+)">(.*?)</a>', html):
        href, title = match.group(1), re.sub(r"<[^>]+>", "", match.group(2))
        results.append({"title": title.strip(), "url": href})
        if len(results) >= max_results:
            break
    if not results:
        return ToolResult.failure("no results parsed")
    return ToolResult.success({"query": query, "results": results}, evidence=[r["url"] for r in results])


# -- system ---------------------------------------------------------------
def system_status(ctx: AgentContext) -> ToolResult:
    report = {
        "resources": ctx.resources.stats(),
        "hal": ctx.hal.status(),
        "security": ctx.security.status(),
        "kernel": ctx.kernel.stats(),
        "memory": ctx.memory.stats(),
        "timestamp": time.time(),
    }
    return ToolResult.success(report)


def system_heal(ctx: AgentContext) -> ToolResult:
    engine = ctx.extra.get("selfheal")
    if engine is None:
        return ToolResult.failure("self-healing engine is not attached")
    incidents = engine.run_cycle()
    return ToolResult.success({"incidents": [i.as_dict() for i in incidents], "health": engine.health()})


def hal_plan(
    ctx: AgentContext,
    flops: float = 1e10,
    memory_gb: float = 0.5,
    latency_sla_ms: float = 100.0,
    energy_budget_j: float = 1.0,
) -> ToolResult:
    from aether.hal import WorkloadProfile

    profile = WorkloadProfile("request", flops, memory_gb, latency_sla_ms, energy_budget_j)
    return ToolResult.success(ctx.hal.plan(profile))


def schedule_create(ctx: AgentContext, when: str, text: str) -> ToolResult:
    ctx.memory.remember(f"scheduled:{text[:40]}", "runs_at", when, confidence=0.8, source="agent")
    ctx.memory.record(ctx.session_id, "agent", "schedule.create", f"{text} @ {when}", salience=0.7)
    return ToolResult.success({"scheduled": text, "when": when})


def plugin_install(ctx: AgentContext, name: str) -> ToolResult:
    marketplace = ctx.extra.get("marketplace")
    if marketplace is None:
        return ToolResult.failure("marketplace is not attached")
    result = marketplace.install(name)
    if result.get("ok"):
        registry = ctx.extra.get("agent_registry")
        if registry is not None:
            marketplace.load_agents(registry)
        return ToolResult.success(result)
    return ToolResult.failure(result.get("reason", "install failed"))


def greet(ctx: AgentContext) -> ToolResult:
    registry = ctx.extra.get("agent_registry")
    capabilities = len(registry.capability_index()) if registry else 0
    return ToolResult.success(
        {
            "message": (
                "Hello. I can read and summarise files, search the web, remember facts, "
                "analyse data, report system status and plan hardware placement."
            ),
            "capabilities": capabilities,
        }
    )


def help_list(ctx: AgentContext) -> ToolResult:
    registry = ctx.extra.get("agent_registry")
    agents = registry.all() if registry else []
    return ToolResult.success(
        {"agents": [a.as_dict() for a in agents]},
        evidence=[a.name for a in agents],
    )


def app_open(ctx: AgentContext, app: str) -> ToolResult:
    known = {"browser", "editor", "terminal", "calculator", "photos", "mail", "calendar"}
    if app.lower() not in known:
        return ToolResult.failure(f"unknown application {app!r}")
    ctx.memory.record(ctx.session_id, "agent", "app.open", f"requested {app}", salience=0.4)
    return ToolResult.success({"app": app, "launched": False, "note": "UI launch is delegated to the platform shell adapter"})


def delegate(ctx: AgentContext, goal: str, agent: str = "child") -> ToolResult:
    sub = (ctx.extra.get("sub_orchestrators") or {}).get(agent)
    if sub is None:
        return ToolResult.failure(f"no sub-orchestrator named {agent!r}")
    result = sub.handle_goal(goal, ctx)
    return ToolResult.success(result.as_dict()) if result.ok else ToolResult.failure(result.error or "delegation failed")


def build_tools() -> list[Tool]:
    return [
        Tool("fs.list", "list files in a directory", fs_list, "fs.list", "app", Risk.LOW, _path_resource),
        Tool("fs.read", "read a text file", fs_read, "fs.read", "app", Risk.LOW, _path_resource),
        Tool("fs.write", "write a text file inside the sandbox", fs_write, "fs.write", "app", Risk.MEDIUM, _path_resource),
        Tool("text.summarise", "produce an extractive summary", text_summarise, "compute", "app", Risk.LOW),
        Tool("text.analyse", "analyse text statistics and keywords", text_analyse, "compute", "app", Risk.LOW),
        Tool("calc", "evaluate an arithmetic expression safely", calc, "compute", "app", Risk.LOW),
        Tool("data.csv", "summarise a CSV file with numeric statistics", data_csv, "fs.read", "app", Risk.LOW, _path_resource),
        Tool("memory.remember", "store a fact in long-term memory", memory_remember, "memory.write", "agent", Risk.LOW),
        Tool("memory.recall", "retrieve relevant memories and inferences", memory_recall, "memory.read", "agent", Risk.LOW),
        Tool("memory.graph", "expand the knowledge graph around an entity", memory_graph, "memory.read", "agent", Risk.LOW),
        Tool("web.search", "search the web for current information", web_search, "net.fetch", "network", Risk.HIGH),
        Tool("system.status", "report runtime, hardware and security status", system_status, "system.status", "service", Risk.LOW),
        Tool("system.heal", "run the self-healing cycle", system_heal, "system.heal", "service", Risk.HIGH),
        Tool("hal.plan", "choose a device and precision for a workload", hal_plan, "hal.dispatch", "service", Risk.LOW),
        Tool("schedule.create", "schedule a recurring task", schedule_create, "schedule.create", "service", Risk.MEDIUM),
        Tool("plugin.install", "install a plugin from the marketplace", plugin_install, "plugin.install", "service", Risk.HIGH),
        Tool("greet", "welcome the user and summarise capabilities", greet, "help.read", "agent", Risk.LOW),
        Tool("help.list", "list available agents and capabilities", help_list, "help.read", "agent", Risk.LOW),
        Tool("app.open", "request that the platform shell open an application", app_open, "app.open", "app", Risk.MEDIUM),
        Tool("agent.delegate", "delegate a goal to a child orchestrator", delegate, "agent.delegate", "agent", Risk.MEDIUM),
    ]


def tool_catalogue() -> dict[str, str]:
    return {tool.name: tool.description for tool in build_tools()}


def dump_catalogue() -> str:
    return json.dumps(tool_catalogue(), indent=2, sort_keys=True)
