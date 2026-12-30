"""Python AST-based silent-failure detector (zero dependencies)."""

from __future__ import annotations

import ast
import re
from pathlib import PurePosixPath

from falsediff.models import Finding
from falsediff.rules import RULES

_BENIGN_FALLBACK_TYPES = (ast.Constant, ast.List, ast.Dict, ast.Tuple, ast.Set)
_LOGGING_NAMES = {"log", "logger", "logging", "print", "warn", "warning", "error", "debug", "info", "exception"}
_MUTATING_IO_TOKENS = (
    "db.", "session.", "cursor.", "conn.", "sql", "execute", "executemany",
    "commit", "insert", "update", "delete", "unlink", "rmtree", "write_text",
    "write_bytes", "requests.", "httpx.", "urllib.", "stripe.", "payment",
    "charge", "refund", "webhook", "send_mail", "smtp", "publish",
)
_STUB_RE = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b", re.IGNORECASE)
_PLACEHOLDER_RET_RE = re.compile(r"^(mock|dummy|placeholder|fake|todo|sample_result|stub)$", re.IGNORECASE)
_SECRET_NAME_RE = re.compile(r"(secret|token|password|passwd|api_?key|jwt|signing_key|private_key)", re.IGNORECASE)
_SAFE_DEFAULT_RE = re.compile(r"^$")


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name.lower()
    parts = {part.lower() for part in p.parts}
    return (
        name.startswith("test_")
        or name.endswith(("_test.py", ".test.ts", ".test.tsx", ".test.js", ".test.jsx", ".spec.ts", ".spec.tsx", ".spec.js", ".spec.jsx"))
        or "tests" in parts
        or "__tests__" in parts
    )


def _make_finding(rule_id: str, file_path: str, line: int, snippet: str, title: str | None = None, severity: str | None = None) -> Finding:
    meta = RULES[rule_id]
    return Finding(
        rule_id=rule_id,
        severity=severity or meta.severity,  # type: ignore[arg-type]
        file=file_path,
        line=line,
        title=title or meta.name,
        snippet=snippet.strip()[:160],
        why=meta.why,
        fix=meta.fix,
        category=meta.category,
        cwe=meta.cwe,
    )


def _get_line(lines: list[str], lineno: int) -> str:
    if 1 <= lineno <= len(lines):
        return lines[lineno - 1]
    return ""


def _is_broad_handler(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    if isinstance(handler.type, ast.Name) and handler.type.id in {"Exception", "BaseException"}:
        return True
    if isinstance(handler.type, ast.Tuple):
        return any(
            isinstance(elt, ast.Name) and elt.id in {"Exception", "BaseException"}
            for elt in handler.type.elts
        )
    return False


def _is_benign_literal(node: ast.expr | None) -> bool:
    if node is None:
        return True
    if isinstance(node, ast.Constant) and node.value in (None, False, True, 0, "", 0.0):
        return True
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)) and len(node.elts) == 0:
        return True
    if isinstance(node, ast.Dict) and len(node.keys) == 0:
        return True
    # e.g., {"ok": True} or {"status": "ok"} or {"error": None}
    if isinstance(node, ast.Dict) and len(node.keys) == 1:
        k = node.keys[0]
        v = node.values[0]
        if isinstance(k, ast.Constant) and str(k.value).lower() in {"ok", "success", "error", "data", "items"}:
            if isinstance(v, ast.Constant) and v.value in (True, False, None, "ok", ""):
                return True
            if isinstance(v, ast.List) and not v.elts:
                return True
    return False


def _is_logging_call(stmt: ast.stmt) -> bool:
    if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
        return False
    func = stmt.value.func
    if isinstance(func, ast.Name):
        return func.id.lower() in _LOGGING_NAMES
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name) and func.value.id.lower() in _LOGGING_NAMES:
            return True
        return func.attr.lower() in {"error", "warning", "warn", "exception", "info", "debug"}
    return False


def _has_raise(nodes: list[ast.stmt]) -> bool:
    for stmt in nodes:
        for child in ast.walk(stmt):
            if isinstance(child, ast.Raise):
                return True
    return False


def _handler_swallows(handler: ast.ExceptHandler) -> tuple[bool, bool]:
    """Return (swallows_silently, returns_benign_fallback)."""
    if _has_raise(handler.body):
        return (False, False)
    returns_fallback = False
    only_silent = True
    for stmt in handler.body:
        if isinstance(stmt, (ast.Pass, ast.Continue)):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
            continue
        if _is_logging_call(stmt):
            continue
        if isinstance(stmt, ast.Return) and _is_benign_literal(stmt.value):
            returns_fallback = True
            continue
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and _is_benign_literal(stmt.value):
            # e.g., result = []
            continue
        only_silent = False
        break
    return (only_silent, returns_fallback)


def _body_has_mutating_io(stmts: list[ast.stmt], source: str) -> bool:
    for stmt in stmts:
        try:
            seg = ast.get_source_segment(source, stmt) or ""
        except (ValueError, IndexError, TypeError):
            seg = ""
        low = seg.lower()
        if any(tok in low for tok in _MUTATING_IO_TOKENS):
            return True
    return False


def _expr_equal(a: ast.expr, b: ast.expr) -> bool:
    return ast.dump(a, include_attributes=False) == ast.dump(b, include_attributes=False)


def _has_real_assertion(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for node in ast.walk(func_node):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute):
                if node.func.attr.startswith("assert") or node.func.attr in {"raises", "warns", "fail", "assert_called", "assert_called_once", "assert_called_with", "assert_awaited"}:
                    return True
            elif isinstance(node.func, ast.Name) and node.func.id in {"fail"}:
                return True
        if isinstance(node, ast.With) or isinstance(node, ast.AsyncWith):
            for item in node.items:
                txt = ast.dump(item.context_expr)
                if "raises" in txt or "warns" in txt:
                    return True
    return False


def _is_mock_exception_setup(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for node in ast.walk(func_node):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Attribute) and tgt.attr == "side_effect":
                    val = node.value
                    if isinstance(val, ast.Call) and isinstance(val.func, ast.Name) and "error" in val.func.id.lower() or (
                        isinstance(val, ast.Call) and isinstance(val.func, ast.Name) and val.func.id == "Exception"
                    ):
                        return True
                    if isinstance(val, ast.Name) and val.id in {"Exception", "RuntimeError", "ValueError", "TimeoutError", "OSError", "ConnectionError"}:
                        return True
    return False


def _asserts_benign_fallback(node: ast.Assert) -> bool:
    test = node.test
    if isinstance(test, ast.Compare) and len(test.comparators) == 1:
        op = test.ops[0]
        comp = test.comparators[0]
        if isinstance(op, (ast.Eq, ast.Is)) and _is_benign_literal(comp):
            return True
    return False


def scan_python_source(
    source: str,
    file_path: str,
    *,
    only_lines: set[int] | None = None,
) -> list[Finding]:
    """Parse Python source via AST and return deterministic findings."""
    findings: list[Finding] = []
    lines = source.splitlines()
    test_file = is_test_path(file_path)

    def in_scope(lineno: int) -> bool:
        return only_lines is None or lineno in only_lines

    try:
        tree = ast.parse(source, filename=file_path)
    except SyntaxError:
        return findings

    for node in ast.walk(tree):
        # FD001 & FD007: Swallowed exceptions & broad catch on mutating I/O
        if isinstance(node, ast.Try):
            mutating = _body_has_mutating_io(node.body, source)
            for handler in node.handlers:
                if not in_scope(handler.lineno):
                    continue
                if not _is_broad_handler(handler):
                    # Also flag bare `pass` on specific exceptions in non-test code
                    if not test_file and len(handler.body) == 1 and isinstance(handler.body[0], ast.Pass):
                        pass  # allow intentional narrow suppression like `except FileNotFoundError: pass`
                    continue
                swallows, returns_fb = _handler_swallows(handler)
                if not swallows:
                    continue
                if mutating:
                    findings.append(
                        _make_finding(
                            "FD007",
                            file_path,
                            handler.lineno,
                            _get_line(lines, handler.lineno),
                            title="Broad exception swallowed around mutating I/O",
                            severity="CRITICAL",
                        )
                    )
                else:
                    label = (
                        "Broad exception swallowed returning empty fallback"
                        if returns_fb
                        else "Broad exception silently swallowed"
                    )
                    findings.append(
                        _make_finding(
                            "FD001",
                            file_path,
                            handler.lineno,
                            _get_line(lines, handler.lineno),
                            title=label,
                            severity="HIGH",
                        )
                    )

        # FD002 & FD010: Test integrity & mock-mirrors-fallback
        if test_file and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            if in_scope(node.lineno) and not _has_real_assertion(node):
                findings.append(
                    _make_finding(
                        "FD002",
                        file_path,
                        node.lineno,
                        _get_line(lines, node.lineno),
                        title=f"Test '{node.name}' has no assertions",
                    )
                )
            if _is_mock_exception_setup(node):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Assert) and in_scope(sub.lineno) and _asserts_benign_fallback(sub):
                        findings.append(
                            _make_finding(
                                "FD010",
                                file_path,
                                sub.lineno,
                                _get_line(lines, sub.lineno),
                                title="Mock raises exception but test asserts silent fallback",
                            )
                        )

        if test_file and isinstance(node, ast.Assert) and in_scope(node.lineno):
            if isinstance(node.test, ast.Constant) and node.test.value is True:
                findings.append(
                    _make_finding("FD002", file_path, node.lineno, _get_line(lines, node.lineno), title="Tautological 'assert True'")
                )
            elif isinstance(node.test, ast.Compare) and len(node.test.ops) == 1 and len(node.test.comparators) == 1:
                if isinstance(node.test.ops[0], (ast.Eq, ast.Is)) and _expr_equal(node.test.left, node.test.comparators[0]):
                    findings.append(
                        _make_finding("FD002", file_path, node.lineno, _get_line(lines, node.lineno), title="Self-comparing assertion always passes")
                    )

        # FD005: Hardcoded secret fallback & verify=False
        if isinstance(node, ast.Call) and in_scope(node.lineno):
            # os.getenv("SECRET_KEY", "dev-secret") / os.environ.get("JWT_SECRET", "changeme")
            is_env_get = (
                isinstance(node.func, ast.Attribute)
                and node.func.attr in {"getenv", "get"}
                and (
                    (isinstance(node.func.value, ast.Name) and node.func.value.id == "os")
                    or (isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "environ")
                )
            )
            if is_env_get and len(node.args) >= 2:
                key_arg, def_arg = node.args[0], node.args[1]
                if (
                    isinstance(key_arg, ast.Constant)
                    and isinstance(key_arg.value, str)
                    and _SECRET_NAME_RE.search(key_arg.value)
                    and isinstance(def_arg, ast.Constant)
                    and isinstance(def_arg.value, str)
                    and not _SAFE_DEFAULT_RE.match(def_arg.value)
                ):
                    findings.append(
                        _make_finding(
                            "FD005",
                            file_path,
                            node.lineno,
                            _get_line(lines, node.lineno),
                            title=f"Hardcoded fallback default for env secret '{key_arg.value}'",
                        )
                    )
            for kw in node.keywords:
                if kw.arg == "verify" and isinstance(kw.value, ast.Constant) and kw.value.value is False:
                    findings.append(
                        _make_finding("FD005", file_path, node.lineno, _get_line(lines, node.lineno), title="TLS verification disabled (verify=False)")
                    )

            # FD011: subprocess.run(..., check=False) or missing check= when returncode unused
            is_subproc = (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "run"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "subprocess"
            )
            if is_subproc:
                has_check_true = any(
                    kw.arg == "check" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                    for kw in node.keywords
                )
                has_check_false = any(
                    kw.arg == "check" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                    for kw in node.keywords
                )
                if has_check_false:
                    findings.append(
                        _make_finding("FD011", file_path, node.lineno, _get_line(lines, node.lineno), title="subprocess.run(..., check=False) ignores exit status")
                    )
                elif not has_check_true:
                    # Only flag bare expression calls (return value completely discarded!)
                    line_txt = _get_line(lines, node.lineno)
                    if not re.search(r"=\s*subprocess\.run\b|return\s+subprocess\.run\b", line_txt):
                        findings.append(
                            _make_finding("FD011", file_path, node.lineno, line_txt, title="subprocess.run() discards return code without check=True")
                        )

        # FD006: NotImplementedError or placeholder returns in production code
        if not test_file:
            if isinstance(node, ast.Raise) and in_scope(node.lineno):
                exc = node.exc
                is_ni = (
                    (isinstance(exc, ast.Name) and exc.id == "NotImplementedError")
                    or (isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name) and exc.func.id == "NotImplementedError")
                )
                if is_ni:
                    findings.append(
                        _make_finding("FD006", file_path, node.lineno, _get_line(lines, node.lineno), title="Unimplemented stub (raise NotImplementedError)")
                    )
            if isinstance(node, ast.Return) and in_scope(node.lineno):
                if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str) and _PLACEHOLDER_RET_RE.match(node.value.value.strip()):
                    findings.append(
                        _make_finding("FD006", file_path, node.lineno, _get_line(lines, node.lineno), title=f"Placeholder string returned: '{node.value.value}'")
                    )

        # FD008: Bare asyncio.create_task(...) expression statement (untracked reference)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and in_scope(node.lineno):
            func = node.value.func
            if isinstance(func, ast.Attribute) and func.attr == "create_task":
                findings.append(
                    _make_finding(
                        "FD008",
                        file_path,
                        node.lineno,
                        _get_line(lines, node.lineno),
                        title="Untracked asyncio.create_task() loses reference and exceptions",
                    )
                )

    # Comment-level TODO/FIXME stub check on added lines in production code
    if not test_file:
        for idx, raw in enumerate(lines, start=1):
            if not in_scope(idx):
                continue
            if "#" in raw:
                comment = raw.split("#", 1)[1]
                if _STUB_RE.search(comment) and "falsediff:" not in comment.lower():
                    findings.append(
                        _make_finding("FD006", file_path, idx, raw, title="TODO/FIXME/HACK marker left in production code", severity="MEDIUM")
                    )

    return findings
