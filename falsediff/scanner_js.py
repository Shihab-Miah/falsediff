"""Lexical block scanner for JavaScript / TypeScript silent AI failures."""

from __future__ import annotations

import re

from falsediff.models import Finding
from falsediff.rules import RULES
from falsediff.scanner_py import is_test_path

_CATCH_RE = re.compile(r"\bcatch\s*(?:\([^)]*\))?\s*\{")
_MUTATING_IO_RE = re.compile(
    r"\b(fetch\s*\(|axios\.|prisma\.|db\.|pool\.query|execute\s*\(|commit\s*\(|"
    r"writeFile|unlink|rmSync|stripe\.|payment|refund|webhook|sendMail|publish)\b",
    re.IGNORECASE,
)
_SILENT_RETURN_RE = re.compile(
    r"^\s*(?:return\s+(?:null|undefined|false|true|0|''|\"\"|\[\]|\{\})\s*;?\s*)?$"
)
_CONSOLE_ONLY_RE = re.compile(
    r"^\s*(?:(?:console\.(?:log|warn|error|info|debug)|logger\.(?:log|warn|error|info|debug))\s*\([^;]*\)\s*;?\s*)*"
    r"(?:return\s+(?:null|undefined|false|true|0|''|\"\"|\[\]|\{\})\s*;?\s*)?$"
)
_EMPTY_PROMISE_CATCH_RE = re.compile(
    r"\.catch\s*\(\s*(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*(?:\{\s*\}|null|undefined|false|''|\"\"|\[\]|\{\}|console\.(?:log|warn|error)\([^)]*\))\s*\)"
)
_ENV_SECRET_FALLBACK_RE = re.compile(
    r"process\.env\.([A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|JWT|PRIVATE_KEY)[A-Z0-9_]*)\s*(?:\|\||\?\?)\s*['\"][^'\"]+['\"]"
)
_REJECT_UNAUTH_RE = re.compile(r"rejectUnauthorized\s*:\s*false")
_TAUTOLOGY_JS_RE = re.compile(
    r"expect\s*\(\s*(true|false|\d+|'[^']*'|\"[^\"]*\")\s*\)\s*\.\s*(?:toBe|toEqual|toStrictEqual)\s*\(\s*\1\s*\)"
)
_MOCK_REJECT_RE = re.compile(r"\b(mockRejectedValue|mockRejectedValueOnce|mockImplementation\s*\([^)]*throw)\b")
_EXPECT_FALLBACK_RE = re.compile(r"expect\s*\([^)]*\)\s*\.\s*(?:toEqual\s*\(\s*(?:\[\]|\{\})\s*\)|toBeNull\s*\(|toBeUndefined\s*\(|toBe\s*\(\s*(?:null|undefined|false)\s*\))")
_STUB_COMMENT_RE = re.compile(r"//.*\b(TODO|FIXME|XXX|HACK)\b", re.IGNORECASE)
_SUPPRESS_RE = re.compile(r"(@ts-ignore|@ts-nocheck|eslint-disable|\bas\s+any\b)")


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


def _strip_comments_keep_lines(src: str) -> str:
    """Blank out // and /* */ comments while preserving newline offsets."""
    out: list[str] = []
    i, n = 0, len(src)
    in_str: str | None = None
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if src[i] == "*" and i + 1 < n and src[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if src[i] == "\n" else " ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _find_matching_brace(text: str, open_idx: int) -> int:
    depth = 0
    in_str: str | None = None
    i, n = open_idx, len(text)
    while i < n:
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _offset_to_line(text: str, idx: int) -> int:
    return text.count("\n", 0, idx) + 1


def scan_js_source(
    source: str,
    file_path: str,
    *,
    only_lines: set[int] | None = None,
) -> list[Finding]:
    """Scan JS/TS source for silent AI failure patterns."""
    findings: list[Finding] = []
    raw_lines = source.splitlines()
    clean = _strip_comments_keep_lines(source)
    test_file = is_test_path(file_path)

    def in_scope(lineno: int) -> bool:
        return only_lines is None or lineno in only_lines

    def get_line(ln: int) -> str:
        return raw_lines[ln - 1] if 1 <= ln <= len(raw_lines) else ""

    # FD001 & FD007: Swallowed catch blocks
    for m in _CATCH_RE.finditer(clean):
        open_idx = m.end() - 1
        close_idx = _find_matching_brace(clean, open_idx)
        if close_idx == -1:
            continue
        lineno = _offset_to_line(clean, m.start())
        if not in_scope(lineno):
            continue
        body = clean[open_idx + 1 : close_idx].strip()
        if re.search(r"\bthrow\b", body):
            continue
        is_silent = (not body) or bool(_SILENT_RETURN_RE.match(body)) or bool(_CONSOLE_ONLY_RE.match(body))
        if not is_silent:
            continue
        # Look back ~450 chars inside the preceding try block to detect mutating I/O
        try_window = clean[max(0, m.start() - 450) : m.start()]
        if _MUTATING_IO_RE.search(try_window):
            findings.append(
                _make_finding("FD007", file_path, lineno, get_line(lineno), title="Catch block swallows error around mutating I/O", severity="CRITICAL")
            )
        else:
            findings.append(
                _make_finding("FD001", file_path, lineno, get_line(lineno), title="Catch block silently swallows error or returns fallback")
            )

    # FD008: .catch(() => {}) / .catch(() => null)
    for m in _EMPTY_PROMISE_CATCH_RE.finditer(clean):
        ln = _offset_to_line(clean, m.start())
        if in_scope(ln):
            findings.append(_make_finding("FD008", file_path, ln, get_line(ln), title="Promise .catch() silently swallows rejection"))

    # FD005: Hardcoded env secret fallback & rejectUnauthorized: false
    for m in _ENV_SECRET_FALLBACK_RE.finditer(clean):
        ln = _offset_to_line(clean, m.start())
        if in_scope(ln):
            findings.append(
                _make_finding("FD005", file_path, ln, get_line(ln), title=f"Hardcoded fallback default for process.env.{m.group(1)}")
            )
    for m in _REJECT_UNAUTH_RE.finditer(clean):
        ln = _offset_to_line(clean, m.start())
        if in_scope(ln):
            findings.append(_make_finding("FD005", file_path, ln, get_line(ln), title="TLS verification disabled (rejectUnauthorized: false)"))

    # FD002 & FD010: Test integrity
    if test_file:
        has_mock_reject = bool(_MOCK_REJECT_RE.search(clean))
        for m in _TAUTOLOGY_JS_RE.finditer(clean):
            ln = _offset_to_line(clean, m.start())
            if in_scope(ln):
                findings.append(_make_finding("FD002", file_path, ln, get_line(ln), title="Tautological test assertion always passes"))
        if has_mock_reject:
            for m in _EXPECT_FALLBACK_RE.finditer(clean):
                ln = _offset_to_line(clean, m.start())
                if in_scope(ln):
                    findings.append(
                        _make_finding("FD010", file_path, ln, get_line(ln), title="Mock rejects but test asserts silent empty fallback")
                    )

    # Line-level checks: FD006 TODOs in non-tests + FD009 type/lint suppressions
    for idx, raw in enumerate(raw_lines, start=1):
        if not in_scope(idx):
            continue
        if "falsediff:" in raw.lower():
            continue
        if not test_file and _STUB_COMMENT_RE.search(raw):
            findings.append(_make_finding("FD006", file_path, idx, raw, title="TODO/FIXME/HACK marker left in production code", severity="MEDIUM"))
        sup = _SUPPRESS_RE.search(raw)
        if sup:
            findings.append(_make_finding("FD009", file_path, idx, raw, title=f"Static check suppression added ({sup.group(1)})"))

    return findings
