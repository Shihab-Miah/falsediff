"""CLI entrypoint for FalseDiff."""

from __future__ import annotations

import argparse
import os
import stat
import sys
import time
from pathlib import Path

from falsediff import __version__
from falsediff.diff_parser import read_git_root, run_git_diff
from falsediff.models import SEVERITY_RANK
from falsediff.reporters import format_github, format_json, format_sarif, format_terminal
from falsediff.rules import RULES
from falsediff.scanner_diff import load_config, scan_diff_text, scan_directory_or_files

_PRE_COMMIT_HOOK = """#!/usr/bin/env sh
# Installed by FalseDiff — blocks commits with HIGH/CRITICAL silent AI failures
exec falsediff scan --staged --fail-on HIGH
"""

_CI_WORKFLOW = """name: FalseDiff PR Audit
on:
  pull_request:
    branches: [main, master]

permissions:
  contents: read
  security-events: write

jobs:
  falsediff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Install FalseDiff
        run: pip install git+https://github.com/Shihab-Miah/falsediff.git
      - name: Audit PR diff
        run: |
          git diff origin/${{ github.base_ref }}...HEAD > pr.diff
          falsediff scan --diff pr.diff --format sarif --fail-on HIGH > falsediff.sarif
      - name: Upload SARIF
        if: always()
        uses: github/codeql-action/upload-sarif@v3
        with:
          sarif_file: falsediff.sarif
"""


def _render_output(findings, fmt: str, *, no_color: bool, elapsed_ms: float) -> str:
    if fmt == "json":
        return format_json(findings, elapsed_ms=elapsed_ms)
    if fmt == "sarif":
        return format_sarif(findings)
    if fmt == "github":
        return format_github(findings)
    use_color = (not no_color) and sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
    return format_terminal(findings, color=use_color, elapsed_ms=elapsed_ms)


def _cmd_scan(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    cwd = Path.cwd()
    repo_root = read_git_root(cwd)
    cfg = load_config(repo_root or cwd)

    cfg_ignore = set(str(r).upper() for r in (cfg.get("ignore_rules") or []))  # type: ignore[union-attr]
    cli_ignore = {r.strip().upper() for r in (args.ignore or "").split(",") if r.strip()}
    ignore_rules = cfg_ignore | cli_ignore

    cfg_allow = list(cfg.get("allow") or []) if isinstance(cfg.get("allow"), list) else []
    allow_globs = list(args.allow or []) or [str(p) for p in cfg_allow]

    min_sev = (args.min_severity or str(cfg.get("min_severity", "LOW"))).upper()
    fail_on = (args.fail_on or str(cfg.get("fail_on", "HIGH"))).upper()

    if args.paths:
        targets = [Path(p) for p in args.paths]
        findings = scan_directory_or_files(targets, ignore_rules=ignore_rules, min_severity=min_sev)
    elif args.diff:
        diff_text = sys.stdin.read() if args.diff == "-" else Path(args.diff).read_text(encoding="utf-8", errors="ignore")
        findings = scan_diff_text(
            diff_text,
            repo_root=None if args.no_context_read else repo_root,
            allow_globs=allow_globs or None,
            ignore_rules=ignore_rules,
            min_severity=min_sev,
        )
    else:
        if repo_root is None:
            print("ERROR: Not inside a git repository. Pass --diff <file> or file paths to scan.", file=sys.stderr)
            return 2
        diff_text = run_git_diff(repo_root, staged=args.staged, rev=args.rev)
        findings = scan_diff_text(
            diff_text,
            repo_root=repo_root,
            allow_globs=allow_globs or None,
            ignore_rules=ignore_rules,
            min_severity=min_sev,
        )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    print(_render_output(findings, args.format, no_color=args.no_color, elapsed_ms=elapsed_ms))

    if fail_on == "NONE":
        return 0
    threshold = SEVERITY_RANK.get(fail_on, 3)
    hit = any(SEVERITY_RANK.get(f.severity, 0) >= threshold for f in findings)
    return 1 if hit else 0


def _cmd_init(args: argparse.Namespace) -> int:
    if args.ci:
        print(_CI_WORKFLOW)
        return 0
    root = read_git_root(Path.cwd())
    if root is None:
        print("ERROR: Run 'falsediff init' inside a git repository.", file=sys.stderr)
        return 2
    hooks_dir = root / ".git" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "pre-commit"
    hook_path.write_text(_PRE_COMMIT_HOOK, encoding="utf-8")
    hook_path.chmod(hook_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"Installed FalseDiff pre-commit hook at {hook_path}")
    return 0


def _cmd_rules(_args: argparse.Namespace) -> int:
    for meta in RULES.values():
        print(f"{meta.id} [{meta.severity:<8}] {meta.name} ({meta.cwe})")
        print(f"  Why: {meta.why}")
        print(f"  Fix: {meta.fix}\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="falsediff",
        description="Deterministic auditor catching silent AI failures in git diffs before commit.",
    )
    p.add_argument("--version", action="version", version=f"falsediff {__version__}")
    sub = p.add_subparsers(dest="command")

    sc = sub.add_parser("scan", help="Scan a git diff, staged changes, or paths.")
    sc.add_argument("paths", nargs="*", help="Optional files or directories to audit directly.")
    sc.add_argument("--staged", action="store_true", help="Scan staged git diff (--cached).")
    sc.add_argument("--rev", help="Scan git diff against revision/range (e.g. HEAD~1 or origin/main...HEAD).")
    sc.add_argument("--diff", help="Path to unified diff file (or '-' for stdin).")
    sc.add_argument("--no-context-read", action="store_true", help="Scan standalone patch text without reading checkout files.")
    sc.add_argument("--allow", action="append", help="Allowed file glob for FD012 scope-drift check (repeatable).")
    sc.add_argument("--ignore", help="Comma-separated rule IDs to skip (e.g. FD006,FD009).")
    sc.add_argument("--min-severity", choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"], help="Filter reported findings.")
    sc.add_argument("--fail-on", choices=["NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL"], default="HIGH", help="Exit 1 when finding meets threshold (default: HIGH).")
    sc.add_argument("--format", choices=["terminal", "json", "sarif", "github"], default="terminal")
    sc.add_argument("--no-color", action="store_true")
    sc.set_defaults(func=_cmd_scan)

    ini = sub.add_parser("init", help="Install git pre-commit hook or print GitHub Actions CI workflow.")
    ini.add_argument("--ci", action="store_true", help="Print GitHub Actions SARIF workflow YAML.")
    ini.set_defaults(func=_cmd_init)

    rl = sub.add_parser("rules", help="List all FalseDiff rules (FD001-FD012).")
    rl.set_defaults(func=_cmd_rules)

    mc = sub.add_parser("mcp", help="Run FalseDiff as a pure-stdlib MCP stdio server.")
    mc.set_defaults(func=lambda _a: __import__("falsediff.mcp_server", fromlist=["run_mcp_stdio"]).run_mcp_stdio())
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    # Allow shorthand: `falsediff --staged` defaults to `scan`
    raw = list(sys.argv[1:] if argv is None else argv)
    known = {"scan", "init", "rules", "mcp", "-h", "--help", "--version"}
    if not raw or raw[0] not in known:
        raw = ["scan"] + raw
    args = parser.parse_args(raw)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
