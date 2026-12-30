"""Diff-level semantic guard checks + unified scan orchestrator."""

from __future__ import annotations

import fnmatch
import json
import re
from pathlib import Path

from falsediff.diff_parser import parse_unified_diff
from falsediff.models import DiffFile, Finding, SEVERITY_RANK
from falsediff.rules import RULES
from falsediff.scanner_js import scan_js_source
from falsediff.scanner_py import is_test_path, scan_python_source

_PY_EXTS = {".py", ".pyi"}
_JS_EXTS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
_SH_EXTS = {".sh", ".bash", ".yml", ".yaml"}

_TEST_ASSERT_RE = re.compile(
    r"(\bassert\b|\bself\.assert|\bpytest\.raises|\bexpect\s*\(|\.toThrow\b|\.toEqual\b|\.toBe\b)"
)
_TEST_SKIP_RE = re.compile(
    r"(@pytest\.mark\.skip|@unittest\.skip|\bpytest\.skip\s*\(|\b(?:it|test|describe)\.skip\s*\(|\bxit\s*\(|\bit\.todo\s*\()"
)
_TAUTOLOGY_ASSERT_RE = re.compile(
    r"(\bassert\s+True\b|\bassert\s+(\w+)\s*==\s*\2\b|\bexpect\s*\(\s*(true|false|\d+)\s*\)\s*\.\s*(?:toBe|toEqual)\s*\(\s*\3\s*\))"
)
_FALLBACK_RETURN_RE = re.compile(
    r"^return\s*(?:None|\[\]|\{\}|False|True|\"\"|''|0|\{\s*['\"](?:ok|success|error|status)['\"]\s*:\s*(?:True|False|None|['\"]ok['\"])\s*\})?\s*$"
)
_FALLBACK_IO_RE = re.compile(
    r"\b(db\.|session\.|cursor\.|execute\(|commit\(|stripe|payment|charge|refund|webhook|requests\.|httpx\.|write_text|unlink)\b",
    re.IGNORECASE,
)
_GUARD_FAMILIES: dict[str, re.Pattern[str]] = {
    "auth": re.compile(
        r"(\brequire_auth\b|\bisAuthenticated\b|\bverify_token\b|"
        r"\bHTTPException\s*\([^)]*401|\bstatus\s*\(\s*401\s*\)|"
        r"\bif\s+not\s+(?:user|current_user|session|token|auth)\b|"
        r"\bif\s*\(\s*!\s*(?:user|session|token|isAuth|req\.user)\b)"
    ),
    "permission": re.compile(
        r"(\bcheck_permission\b|\bHTTPException\s*\([^)]*403|\bstatus\s*\(\s*403\s*\)|"
        r"\brole\s*[!=]==|\buser\.is_admin\b)"
    ),
    "csrf": re.compile(r"\bcsrf\b", re.IGNORECASE),
    "signature": re.compile(r"\bhmac\.compare_digest\b"),
}
_PY_SUPPRESS_RE = re.compile(r"#\s*(type:\s*ignore|noqa|pylint:\s*disable)\b")
_SH_SILENCE_RE = re.compile(r"(\|\|\s*true\b|\|\|\s*:\s*$|2>\s*/dev/null)")
_DEBUG_TRUE_RE = re.compile(r"\bDEBUG\s*=\s*True\b")
_IGNORE_RE = re.compile(r"falsediff:\s*ignore(?:\s+([A-Z0-9,\s-]+))?", re.IGNORECASE)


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


def load_config(root: Path) -> dict[str, object]:
    """Load optional .falsediff.json config from repo root."""
    cfg_path = root / ".falsediff.json"
    if not cfg_path.exists():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _matches_any(path: str, patterns: list[str]) -> bool:
    norm = path.replace("\\", "/")
    return any(fnmatch.fnmatch(norm, pat) or fnmatch.fnmatch(norm, pat.rstrip("/") + "/*") for pat in patterns)


def _line_suppressed(line_text: str, rule_id: str) -> bool:
    m = _IGNORE_RE.search(line_text)
    if not m:
        return False
    codes = (m.group(1) or "").strip()
    if not codes:
        return True
    allowed = {tok.strip().upper() for tok in re.split(r"[,\s]+", codes) if tok.strip()}
    return rule_id.upper() in allowed


def _scan_hunk_diff_rules(df: DiffFile) -> list[Finding]:
    """Compare removed vs added lines inside each hunk for silent regressions."""
    findings: list[Finding] = []
    path = df.path
    ext = Path(path).suffix.lower()
    test_file = is_test_path(path)

    for hunk in df.hunks:
        rem_asserts = sum(1 for _, txt in hunk.removed if _TEST_ASSERT_RE.search(txt) and not txt.lstrip().startswith(("#", "//")))
        add_asserts = sum(
            1
            for _, txt in hunk.added
            if _TEST_ASSERT_RE.search(txt)
            and not txt.lstrip().startswith(("#", "//"))
            and not _TAUTOLOGY_ASSERT_RE.search(txt)
        )

        # FD003: Deleted / weakened test assertions
        if test_file and rem_asserts > add_asserts and df.status != "deleted":
            first_rem = next(((ln, t) for ln, t in hunk.removed if _TEST_ASSERT_RE.search(t)), None)
            if first_rem:
                ln_hint = hunk.added[0][0] if hunk.added else first_rem[0]
                findings.append(
                    _make_finding(
                        "FD003",
                        path,
                        ln_hint,
                        f"- {first_rem[1].strip()}",
                        title=f"Test assertions dropped ({rem_asserts} removed, {add_asserts} added)",
                    )
                )

        # FD003: Test skip marker added
        if test_file:
            for ln, txt in hunk.added:
                if _TEST_SKIP_RE.search(txt) and not _line_suppressed(txt, "FD003"):
                    findings.append(
                        _make_finding("FD003", path, ln, txt, title="Test skipped/disabled in diff")
                    )

        # FD004: Auth / permission / CSRF / signature guard family removed without replacement
        if not test_file and df.status != "deleted":
            rem_fams: dict[str, tuple[int, str]] = {}
            add_fams: set[str] = set()
            for ln, t in hunk.removed:
                for fam, pat in _GUARD_FAMILIES.items():
                    if pat.search(t) and fam not in rem_fams:
                        rem_fams[fam] = (ln, t)
            for _, t in hunk.added:
                for fam, pat in _GUARD_FAMILIES.items():
                    if pat.search(t):
                        add_fams.add(fam)
            for fam, (sample_ln, sample_txt) in rem_fams.items():
                if fam not in add_fams:
                    report_ln = hunk.added[0][0] if hunk.added else sample_ln
                    findings.append(
                        _make_finding(
                            "FD004",
                            path,
                            report_ln,
                            f"- {sample_txt.strip()}",
                            title=f"{fam.capitalize()} guard removed without replacement",
                        )
                    )

        # Added-line checks that don't need full AST
        for ln, txt in hunk.added:
            stripped = txt.lstrip()
            if ext in _PY_EXTS and _PY_SUPPRESS_RE.search(txt) and not _line_suppressed(txt, "FD009"):
                findings.append(_make_finding("FD009", path, ln, txt, title="Python type/lint suppression added"))
            if ext in _SH_EXTS and not stripped.startswith("#"):
                if _SH_SILENCE_RE.search(txt) and not _line_suppressed(txt, "FD011"):
                    findings.append(_make_finding("FD011", path, ln, txt, title="Shell/CI error masked with '|| true' or '2>/dev/null'"))
            if not test_file and ext in (_PY_EXTS | _JS_EXTS) and _DEBUG_TRUE_RE.search(txt) and not _line_suppressed(txt, "FD005"):
                findings.append(_make_finding("FD005", path, ln, txt, title="DEBUG = True enabled in diff", severity="HIGH"))

    return findings


def _dedupe_findings(findings: list[Finding]) -> list[Finding]:
    seen: set[tuple[str, str, int]] = set()
    out: list[Finding] = []
    for f in findings:
        key = (f.rule_id, f.file, f.line)
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    out.sort(key=lambda f: (-SEVERITY_RANK.get(f.severity, 0), f.file, f.line, f.rule_id))
    return out


def _filter_findings(
    findings: list[Finding],
    *,
    ignore_rules: set[str],
    min_severity: str,
    file_lines_map: dict[str, list[str]],
) -> list[Finding]:
    min_rank = SEVERITY_RANK.get(min_severity.upper(), 1)
    out: list[Finding] = []
    for f in findings:
        if f.rule_id.upper() in ignore_rules:
            continue
        if SEVERITY_RANK.get(f.severity, 0) < min_rank:
            continue
        lines = file_lines_map.get(f.file, [])
        if 1 <= f.line <= len(lines) and _line_suppressed(lines[f.line - 1], f.rule_id):
            continue
        out.append(f)
    return _dedupe_findings(out)


def scan_diff_text(
    diff_text: str,
    *,
    repo_root: Path | None = None,
    allow_globs: list[str] | None = None,
    ignore_rules: set[str] | None = None,
    min_severity: str = "LOW",
) -> list[Finding]:
    """Scan unified diff text using diff-level rules + full AST on touched files."""
    files = parse_unified_diff(diff_text)
    findings: list[Finding] = []
    file_lines_map: dict[str, list[str]] = {}
    ignores = {r.upper() for r in (ignore_rules or set())}

    for df in files:
        path = df.path
        if allow_globs and df.status != "deleted" and not _matches_any(path, allow_globs):
            first_ln = df.hunks[0].added[0][0] if (df.hunks and df.hunks[0].added) else 1
            findings.append(
                _make_finding(
                    "FD012",
                    path,
                    first_ln,
                    f"Modified file outside --allow ({', '.join(allow_globs)})",
                    title=f"Out-of-scope file modified: {path}",
                )
            )

        findings.extend(_scan_hunk_diff_rules(df))

        ext = Path(path).suffix.lower()
        if df.status == "deleted" or ext not in (_PY_EXTS | _JS_EXTS):
            continue

        added_lines = df.added_lines
        if not added_lines:
            continue

        disk_source: str | None = None
        if repo_root is not None:
            fp = repo_root / path
            if fp.is_file():
                try:
                    disk_source = fp.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    disk_source = None

        if disk_source is not None:
            file_lines_map[path] = disk_source.splitlines()
            if ext in _PY_EXTS:
                findings.extend(scan_python_source(disk_source, path, only_lines=added_lines))
            elif ext in _JS_EXTS:
                findings.extend(scan_js_source(disk_source, path, only_lines=added_lines))
        else:
            # Fallback when scanning standalone patch text without checkout: reconstruct added lines only
            rebuilt = _reconstruct_added_snippet(df)
            file_lines_map[path] = rebuilt.splitlines()
            if ext in _PY_EXTS:
                # For Python snippets, still catch AST issues on valid fragments; otherwise scan line patterns
                res = scan_python_source(rebuilt, path, only_lines=None)
                if res:
                    findings.extend(res)
                else:
                    findings.extend(_fallback_snippet_py_scan(df))
            elif ext in _JS_EXTS:
                findings.extend(scan_js_source(rebuilt, path, only_lines=None))

    return _filter_findings(findings, ignore_rules=ignores, min_severity=min_severity, file_lines_map=file_lines_map)


def _reconstruct_added_snippet(df: DiffFile) -> str:
    """Place hunk added/context lines into rough line numbers so reports stay accurate."""
    max_ln = max((ln for h in df.hunks for ln, _ in (h.added + h.context)), default=1)
    buf = [""] * max_ln
    for h in df.hunks:
        for ln, txt in h.context:
            if 1 <= ln <= max_ln:
                buf[ln - 1] = txt
        for ln, txt in h.added:
            if 1 <= ln <= max_ln:
                buf[ln - 1] = txt
    return "\n".join(buf)


def _fallback_snippet_py_scan(df: DiffFile) -> list[Finding]:
    """Minimal fallback when raw patch fragment is not syntactically standalone Python."""
    out: list[Finding] = []
    for h in df.hunks:
        ctx_text = "\n".join(t for _, t in (h.context + h.added))
        mutating = bool(_FALLBACK_IO_RE.search(ctx_text))
        for idx, (ln, txt) in enumerate(h.added):
            if re.match(r"^\s*except\s*(?:Exception|BaseException)?\s*(?:as\s+\w+)?\s*:\s*$", txt):
                nxt = h.added[idx + 1][1].strip() if idx + 1 < len(h.added) else ""
                if nxt in {"pass", "...", "continue"} or _FALLBACK_RETURN_RE.match(nxt):
                    if mutating:
                        out.append(_make_finding("FD007", df.path, ln, txt, title="Broad exception swallowed around mutating I/O", severity="CRITICAL"))
                    else:
                        out.append(_make_finding("FD001", df.path, ln, txt, title="Broad exception silently swallowed"))
    return out


def scan_directory_or_files(
    targets: list[Path],
    *,
    ignore_rules: set[str] | None = None,
    min_severity: str = "LOW",
    exclude_dirs: set[str] | None = None,
) -> list[Finding]:
    """Scan full files/directories directly (used by benchmarks and full audits)."""
    skip = exclude_dirs or {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
    findings: list[Finding] = []
    file_lines_map: dict[str, list[str]] = {}
    ignores = {r.upper() for r in (ignore_rules or set())}

    def visit(p: Path) -> None:
        if p.is_dir():
            for child in sorted(p.iterdir()):
                if child.name in skip:
                    continue
                visit(child)
            return
        ext = p.suffix.lower()
        if ext not in (_PY_EXTS | _JS_EXTS | _SH_EXTS):
            return
        try:
            src = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return
        rel = p.as_posix()
        lines = src.splitlines()
        file_lines_map[rel] = lines
        if ext in _PY_EXTS:
            findings.extend(scan_python_source(src, rel))
            for ln, txt in enumerate(lines, start=1):
                if _PY_SUPPRESS_RE.search(txt):
                    findings.append(_make_finding("FD009", rel, ln, txt, title="Python type/lint suppression added"))
        elif ext in _JS_EXTS:
            findings.extend(scan_js_source(src, rel))
        elif ext in _SH_EXTS:
            for ln, txt in enumerate(lines, start=1):
                if not txt.lstrip().startswith("#") and _SH_SILENCE_RE.search(txt):
                    findings.append(_make_finding("FD011", rel, ln, txt, title="Shell/CI error masked with '|| true' or '2>/dev/null'"))

    for t in targets:
        if t.exists():
            visit(t)

    return _filter_findings(findings, ignore_rules=ignores, min_severity=min_severity, file_lines_map=file_lines_map)
