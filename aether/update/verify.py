"""Static and formal gates for self-generated code.

Two independent checks must pass before a patch can be staged:

1. an AST audit that rejects imports, calls and attribute access outside a
   small allow-list;
2. the formal security model check, so a patch cannot be staged while the
   zero-trust state machine has a reachable violation.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

from aether.security.verification import verify_security_model

SAFE_MODULES = {
    "math",
    "json",
    "re",
    "dataclasses",
    "typing",
    "collections",
    "statistics",
    "time",
    "functools",
    "itertools",
    "enum",
    "hashlib",
    "hmac",
    "secrets",
    "struct",
    "pathlib",
    "datetime",
}

FORBIDDEN_MODULES = {
    "os",
    "sys",
    "subprocess",
    "socket",
    "ctypes",
    "pickle",
    "marshal",
    "importlib",
    "shutil",
    "signal",
    "threading",
    "multiprocessing",
    "urllib",
    "http",
    "requests",
}

FORBIDDEN_NAMES = {
    "eval",
    "exec",
    "compile",
    "__import__",
    "globals",
    "locals",
    "setattr",
    "delattr",
    "open",
    "input",
    "breakpoint",
}


@dataclass(frozen=True)
class Issue:
    severity: str
    code: str
    message: str
    line: int = 0

    def as_dict(self) -> dict:
        return {"severity": self.severity, "code": self.code, "message": self.message, "line": self.line}


@dataclass
class PatchVerification:
    ok: bool
    issues: list[Issue] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)
    formal: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "issues": [issue.as_dict() for issue in self.issues],
            "metrics": self.metrics,
            "formal": self.formal,
        }


class _Auditor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.nodes = 0
        self.max_depth = 0
        self.depth = 0
        self.functions = 0

    def _issue(self, severity: str, code: str, message: str, node: ast.AST) -> None:
        self.issues.append(Issue(severity, code, message, getattr(node, "lineno", 0)))

    def generic_visit(self, node: ast.AST) -> None:
        self.nodes += 1
        self.depth += 1
        self.max_depth = max(self.max_depth, self.depth)
        super().generic_visit(node)
        self.depth -= 1

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            root = alias.name.split(".")[0]
            if root in FORBIDDEN_MODULES:
                self._issue("high", "forbidden-import", f"import of {root!r} is not allowed", node)
            elif root not in SAFE_MODULES:
                self._issue("medium", "unknown-import", f"import of {root!r} needs review", node)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        root = (node.module or "").split(".")[0]
        if root in FORBIDDEN_MODULES:
            self._issue("high", "forbidden-import", f"import from {root!r} is not allowed", node)
        elif root and root not in SAFE_MODULES:
            self._issue("medium", "unknown-import", f"import from {root!r} needs review", node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Name) and func.id in FORBIDDEN_NAMES:
            self._issue("high", "forbidden-call", f"call to {func.id}() is not allowed", node)
        if isinstance(func, ast.Attribute) and func.attr.startswith("__"):
            self._issue("high", "dunder-call", f"call to {func.attr}() is not allowed", node)
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr.startswith("__") and node.attr.endswith("__"):
            self._issue("high", "dunder-access", f"access to {node.attr} is not allowed", node)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.functions += 1
        self.generic_visit(node)


def verify_source(source: str, max_lines: int = 400) -> PatchVerification:
    issues: list[Issue] = []
    lines = source.count("\n") + 1
    if lines > max_lines:
        issues.append(Issue("high", "too-large", f"patch has {lines} lines (limit {max_lines})", 0))
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return PatchVerification(False, issues + [Issue("high", "syntax", str(exc), exc.lineno or 0)], {"lines": lines})

    auditor = _Auditor()
    auditor.visit(tree)
    issues.extend(auditor.issues)

    metrics = {
        "lines": lines,
        "nodes": auditor.nodes,
        "max_depth": auditor.max_depth,
        "functions": auditor.functions,
    }
    blocking = [issue for issue in issues if issue.severity in ("high", "medium")]
    return PatchVerification(not blocking, issues, metrics)


def verify_patch(source: str) -> PatchVerification:
    result = verify_source(source)
    formal = verify_security_model()
    result.formal = formal.as_dict()
    if not formal.ok:
        result.ok = False
        result.issues.append(Issue("high", "formal-violation", "security model has a reachable violation"))
    return result
