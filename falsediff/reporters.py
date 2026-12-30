"""Terminal ANSI, JSON, GitHub PR annotation, and SARIF 2.1.0 formatters."""

from __future__ import annotations

import json
from collections import Counter

from falsediff import __version__
from falsediff.models import Finding
from falsediff.rules import RULES

_COLORS = {
    "CRITICAL": "\033[1;97;41m",
    "HIGH": "\033[1;31m",
    "MEDIUM": "\033[1;33m",
    "LOW": "\033[36m",
    "DIM": "\033[2m",
    "BOLD": "\033[1m",
    "GREEN": "\033[1;32m",
    "RESET": "\033[0m",
}


def format_terminal(findings: list[Finding], *, color: bool = True, elapsed_ms: float | None = None) -> str:
    def c(name: str, text: str) -> str:
        return f"{_COLORS[name]}{text}{_COLORS['RESET']}" if color else text

    if not findings:
        timing = f" ({elapsed_ms:.1f} ms)" if elapsed_ms is not None else ""
        return f"{c('GREEN', 'PASS')} No silent AI failures detected.{timing}"

    counts = Counter(f.severity for f in findings)
    out: list[str] = []
    hdr = f"FalseDiff v{__version__} — {len(findings)} silent-failure signal(s) found"
    if elapsed_ms is not None:
        hdr += f" in {elapsed_ms:.1f} ms"
    out.append(c("BOLD", hdr))
    out.append("")

    for f in findings:
        badge = f" {f.severity} " if color else f"[{f.severity}]"
        out.append(f"{c(f.severity, badge)} {c('BOLD', f.rule_id)} {f.title}")
        out.append(f"  {c('DIM', f'{f.file}:{f.line}')}" + (f"  {c('DIM', f'({f.cwe})')}" if f.cwe else ""))
        if f.snippet:
            out.append(f"  | {f.snippet}")
        out.append(f"  {c('DIM', 'Why:')} {f.why}")
        out.append(f"  {c('DIM', 'Fix:')} {f.fix}")
        out.append("")

    summary_parts = [f"{counts[s]} {s.lower()}" for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW") if counts.get(s)]
    out.append(c("BOLD", "Summary: ") + ", ".join(summary_parts))
    return "\n".join(out)


def format_json(findings: list[Finding], *, elapsed_ms: float | None = None) -> str:
    counts = Counter(f.severity for f in findings)
    payload: dict[str, object] = {
        "tool": "falsediff",
        "version": __version__,
        "total": len(findings),
        "counts": dict(counts),
        "findings": [f.to_dict() for f in findings],
    }
    if elapsed_ms is not None:
        payload["elapsed_ms"] = round(elapsed_ms, 2)
    return json.dumps(payload, indent=2)


def format_github(findings: list[Finding]) -> str:
    """GitHub Actions workflow command annotations."""
    lines: list[str] = []
    for f in findings:
        level = "error" if f.severity in ("CRITICAL", "HIGH") else "warning"
        msg = f"[{f.rule_id}] {f.title} — {f.fix}".replace("%", "%25").replace("\n", " ")
        lines.append(f"::{level} file={f.file},line={f.line},title=FalseDiff {f.rule_id}::{msg}")
    return "\n".join(lines)


def format_sarif(findings: list[Finding]) -> str:
    """SARIF 2.1.0 output compatible with GitHub Code Scanning."""
    rules_list = [
        {
            "id": meta.id,
            "name": meta.name,
            "shortDescription": {"text": meta.name},
            "fullDescription": {"text": meta.why},
            "help": {"text": f"{meta.why}\n\nFix: {meta.fix}"},
            "properties": {
                "tags": ["ai-reliability", meta.category] + ([meta.cwe] if meta.cwe else []),
                "security-severity": "9.0" if meta.severity == "CRITICAL" else ("7.5" if meta.severity == "HIGH" else "5.0"),
            },
        }
        for meta in RULES.values()
    ]
    results = [
        {
            "ruleId": f.rule_id,
            "level": "error" if f.severity in ("CRITICAL", "HIGH") else "warning",
            "message": {"text": f"{f.title}. {f.fix}"},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": f.file.replace("\\", "/")},
                        "region": {"startLine": max(1, f.line)},
                    }
                }
            ],
        }
        for f in findings
    ]
    doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "FalseDiff",
                        "version": __version__,
                        "informationUri": "https://github.com/Shihab-Miah/falsediff",
                        "rules": rules_list,
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(doc, indent=2)
