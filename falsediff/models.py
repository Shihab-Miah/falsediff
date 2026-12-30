"""Data models shared across FalseDiff scanners, reporters, and MCP server."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]

SEVERITY_RANK: dict[str, int] = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "CRITICAL": 4,
}


@dataclass(frozen=True)
class RuleMeta:
    id: str
    name: str
    severity: Severity
    category: str
    cwe: str
    why: str
    fix: str


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: Severity
    file: str
    line: int
    title: str
    snippet: str
    why: str
    fix: str
    category: str = "reliability"
    cwe: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "file": self.file,
            "line": self.line,
            "title": self.title,
            "snippet": self.snippet,
            "why": self.why,
            "fix": self.fix,
            "category": self.category,
            "cwe": self.cwe,
        }


@dataclass
class Hunk:
    old_start: int
    new_start: int
    added: list[tuple[int, str]] = field(default_factory=list)
    removed: list[tuple[int, str]] = field(default_factory=list)
    context: list[tuple[int, str]] = field(default_factory=list)


@dataclass
class DiffFile:
    old_path: str
    new_path: str
    status: str = "modified"  # added | deleted | modified | renamed
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def path(self) -> str:
        return self.new_path if self.new_path != "/dev/null" else self.old_path

    @property
    def added_lines(self) -> set[int]:
        out: set[int] = set()
        for h in self.hunks:
            for ln, _ in h.added:
                out.add(ln)
        return out
