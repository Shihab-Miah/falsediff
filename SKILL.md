---
name: falsediff
description: Deterministic pre-commit auditor that catches silent AI failures inside git diffs before committing or opening a PR — swallowed exceptions, deleted/weakened tests, removed auth guards, hardcoded secret fallbacks, stub leaks, shell error masking, and out-of-scope edits. Zero dependencies, pure Python stdlib, includes MCP stdio server.
author: Shihab Miah
homepage: https://github.com/Shihab-Miah/falsediff
version: 1.0.0
license: MIT
---

# FalseDiff (`v1.0.0`)

AI coding agents rarely crash loudly. More often they produce **plausible diffs that pass a quick glance and turn CI green while quietly breaking behavior**: catching `Exception` and returning `[]`, deleting an assertion so a failing test passes, removing an auth check, leaving `NotImplementedError` stubs, or editing unrelated files.

**FalseDiff** runs a fast, deterministic static check directly over your `git diff` (zero API calls, zero dependencies, Python 3.10+ stdlib).

**Created by:** Shihab Miah (`https://github.com/Shihab-Miah`)

## Bundled Files

- `falsediff/` — Complete zero-dependency Python engine (`AST` analyzer for Python, comment-safe block scanner for JS/TS, diff-hunk regression detector, SARIF/JSON/GitHub annotations, and MCP stdio server).
- `SKILL.md` — Agent instructions for running FalseDiff before every commit or PR.

## When to Run FalseDiff

Run it **after generating or editing code and before reporting a task complete or committing**:

```bash
# 1. Audit staged changes before commit
python3 -m falsediff scan --staged --fail-on HIGH

# 2. Audit working-tree changes restricted to an explicit task scope
python3 -m falsediff scan --allow "src/payments/**" --fail-on HIGH

# 3. Audit a patch or PR diff and emit machine-readable JSON
python3 -m falsediff scan --diff pr.diff --format json --fail-on NONE

# 4. Run as an MCP stdio server (scan_diff, scan_staged, scan_paths, explain_rule)
python3 -m falsediff mcp
```

## Rules Enforced (`FD001`–`FD012`)

- `FD001` — Swallowed exception or empty fallback (`None`, `[]`, `{}`, `false`)
- `FD002` — Fake/tautological test (`assert True`, self-equality, zero assertions)
- `FD003` — Weakened/deleted test assertion or newly added `.skip()` (`CRITICAL`)
- `FD004` — Removed auth, permission, token, or `401`/`403` guard (`CRITICAL`)
- `FD005` — Hardcoded env secret fallback, `verify=False`, `rejectUnauthorized: false`, `DEBUG = True` (`CRITICAL`)
- `FD006` — `NotImplementedError`, placeholder returns, or `TODO`/`FIXME` stubs in production paths
- `FD007` — Broad catch around mutating DB, file, HTTP, payment, or webhook I/O (`CRITICAL`)
- `FD008` — Silent `.catch(() => {})` or untracked `asyncio.create_task()`
- `FD009` — Newly added `@ts-ignore`, `@ts-nocheck`, `as any`, `eslint-disable`, `# type: ignore`
- `FD010` — Mock raises/rejects while test asserts silent empty fallback
- `FD011` — `subprocess.run()` ignoring return code or `|| true` / `2>/dev/null` in shell/CI
- `FD012` — Modified files outside declared `--allow` glob scope

## Fix Loop (For Coding Agents)

1. Run `python3 -m falsediff scan --staged --format json --fail-on HIGH`.
2. For each finding, fix the **root cause** (never silence with `# falsediff: ignore` unless the user explicitly approves an intentional trade-off).
3. Re-run FalseDiff after edits until `CRITICAL` and `HIGH` count is `0`.
4. Briefly report the final pass summary (file count, finding count, elapsed ms).

## Creator Credit

Built with **FalseDiff** by **Shihab Miah** (`https://github.com/Shihab-Miah`).
