"""Strict unified diff parser + git invocation helpers (zero dependencies)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from falsediff.models import DiffFile, Hunk

_DIFF_HEADER = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def parse_unified_diff(text: str) -> list[DiffFile]:
    """Parse standard git unified diff text into structured DiffFile records."""
    files: list[DiffFile] = []
    cur: DiffFile | None = None
    hunk: Hunk | None = None
    old_ln = 0
    new_ln = 0

    for raw in text.splitlines():
        m_diff = _DIFF_HEADER.match(raw)
        if m_diff:
            cur = DiffFile(old_path=m_diff.group(1), new_path=m_diff.group(2))
            files.append(cur)
            hunk = None
            continue

        if cur is None:
            if raw.startswith("--- "):
                old_p = _strip_prefix(raw[4:].strip())
                cur = DiffFile(old_path=old_p, new_path=old_p)
                files.append(cur)
            continue

        if raw.startswith("new file mode"):
            cur.status = "added"
            continue
        if raw.startswith("deleted file mode"):
            cur.status = "deleted"
            continue
        if raw.startswith("rename from "):
            cur.status = "renamed"
            cur.old_path = raw[len("rename from "):].strip()
            continue
        if raw.startswith("rename to "):
            cur.new_path = raw[len("rename to "):].strip()
            continue
        if raw.startswith("--- "):
            cur.old_path = _strip_prefix(raw[4:].strip())
            continue
        if raw.startswith("+++ "):
            cur.new_path = _strip_prefix(raw[4:].strip())
            continue

        m_hunk = _HUNK_HEADER.match(raw)
        if m_hunk:
            old_ln = int(m_hunk.group(1))
            new_ln = int(m_hunk.group(2))
            hunk = Hunk(old_start=old_ln, new_start=new_ln)
            cur.hunks.append(hunk)
            continue

        if hunk is None:
            continue
        if raw.startswith("\\"):  # "\ No newline at end of file"
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            hunk.added.append((new_ln, raw[1:]))
            new_ln += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            hunk.removed.append((old_ln, raw[1:]))
            old_ln += 1
        elif raw.startswith(" "):
            hunk.context.append((new_ln, raw[1:]))
            old_ln += 1
            new_ln += 1

    return files


def _strip_prefix(path: str) -> str:
    if path == "/dev/null":
        return path
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path


def run_git_diff(
    repo_root: Path,
    *,
    staged: bool = False,
    rev: str | None = None,
    unified: int = 3,
) -> str:
    """Invoke git diff safely without shell interpolation."""
    cmd = ["git", "-C", str(repo_root), "diff", f"-U{unified}", "--no-color", "--no-ext-diff"]
    if staged:
        cmd.append("--cached")
    elif rev:
        cmd.append(rev)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"git diff failed (exit {res.returncode})")
    return res.stdout


def read_git_root(start: Path) -> Path | None:
    res = subprocess.run(
        ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return None
    return Path(res.stdout.strip())
