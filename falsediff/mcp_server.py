"""Pure Python stdlib MCP stdio server (JSON-RPC 2.0) for FalseDiff."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from falsediff import __version__
from falsediff.diff_parser import read_git_root, run_git_diff
from falsediff.rules import RULES
from falsediff.scanner_diff import scan_diff_text, scan_directory_or_files

TOOLS: list[dict[str, Any]] = [
    {
        "name": "scan_diff",
        "description": "Audit unified git diff text for silent AI failures (swallowed exceptions, deleted guards, fake/weakened tests, stub leaks, scope drift).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "diff_text": {"type": "string", "description": "Unified git diff text."},
                "allow_globs": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of allowed file globs for FD012 scope-drift detection.",
                },
                "min_severity": {
                    "type": "string",
                    "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"],
                    "default": "LOW",
                },
            },
            "required": ["diff_text"],
        },
    },
    {
        "name": "scan_staged",
        "description": "Scan the currently staged git diff inside a local repository before committing.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "default": "."},
                "allow_globs": {"type": "array", "items": {"type": "string"}},
                "min_severity": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"], "default": "LOW"},
            },
        },
    },
    {
        "name": "scan_paths",
        "description": "Scan Python, JS/TS, or shell files/directories directly for silent-failure anti-patterns.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}, "description": "Files or folders to scan."},
                "min_severity": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"], "default": "LOW"},
            },
            "required": ["paths"],
        },
    },
    {
        "name": "explain_rule",
        "description": "Look up details, CWE, rationale, and fix guidance for a FalseDiff rule ID (FD001-FD012) or list all rules.",
        "inputSchema": {
            "type": "object",
            "properties": {"rule_id": {"type": "string", "description": "Optional rule ID like FD001."}},
        },
    },
]


def _handle_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "scan_diff":
        findings = scan_diff_text(
            str(args.get("diff_text", "")),
            allow_globs=args.get("allow_globs"),
            min_severity=str(args.get("min_severity", "LOW")),
        )
        return {"total": len(findings), "findings": [f.to_dict() for f in findings]}

    if name == "scan_staged":
        start = Path(str(args.get("repo_path", "."))).resolve()
        root = read_git_root(start)
        if root is None:
            raise ValueError(f"Not a git repository: {start}")
        diff_text = run_git_diff(root, staged=True)
        findings = scan_diff_text(
            diff_text,
            repo_root=root,
            allow_globs=args.get("allow_globs"),
            min_severity=str(args.get("min_severity", "LOW")),
        )
        return {"repo": str(root), "total": len(findings), "findings": [f.to_dict() for f in findings]}

    if name == "scan_paths":
        paths = [Path(str(p)) for p in args.get("paths", [])]
        findings = scan_directory_or_files(paths, min_severity=str(args.get("min_severity", "LOW")))
        return {"total": len(findings), "findings": [f.to_dict() for f in findings]}

    if name == "explain_rule":
        rid = str(args.get("rule_id", "")).strip().upper()
        if not rid:
            return {"rules": {k: vars(v) for k, v in RULES.items()}}
        if rid not in RULES:
            raise ValueError(f"Unknown rule ID '{rid}'. Valid IDs: {', '.join(RULES)}")
        return vars(RULES[rid])

    raise ValueError(f"Unknown tool: {name}")


def _send(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def run_mcp_stdio() -> int:
    """Serve FalseDiff MCP tools over newline-delimited JSON-RPC 2.0 stdin/stdout."""
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            continue
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if req_id is None:
            # Notifications like notifications/initialized do not receive replies
            continue

        try:
            if method == "initialize":
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "falsediff", "version": __version__},
                        },
                    }
                )
            elif method == "tools/list":
                _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
            elif method == "tools/call":
                tname = str(params.get("name", ""))
                targs = params.get("arguments") or {}
                res = _handle_tool(tname, targs)
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"content": [{"type": "text", "text": json.dumps(res, indent=2)}]},
                    }
                )
            elif method == "ping":
                _send({"jsonrpc": "2.0", "id": req_id, "result": {}})
            else:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Method not found: {method}"},
                    }
                )
        except Exception as exc:
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                    },
                }
            )
    return 0
