<p align="center">
  <img src="assets/hero_banner.png" alt="FalseDiff — Catch silent AI failures before commit" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-16181B?style=flat-square&logo=python&logoColor=34D399" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-0%20(stdlib)-1F7A5C?style=flat-square" alt="Zero Dependencies">
  <img src="https://img.shields.io/badge/MCP-stdio%20server-16181B?style=flat-square" alt="MCP Server">
  <img src="https://img.shields.io/badge/output-Terminal%20%7C%20JSON%20%7C%20SARIF-D63A2E?style=flat-square" alt="SARIF Support">
  <a href="https://www.agensi.io/skills/falsediff-silent-ai-bug-diff-auditor"><img src="https://img.shields.io/badge/Agensi-Free_Skill-1F7A5C?style=flat-square" alt="Agensi Free Skill"></a>
  <a href="https://www.agensi.io/skills/falsediff-pro-framework-qa-review-pack"><img src="https://img.shields.io/badge/Agensi_Pro-%249.00-E8AC30?style=flat-square" alt="Agensi Pro QA Pack"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-F5F1E8?style=flat-square" alt="MIT License"></a>
</p>

<p align="center">
  <img src="assets/demo.svg" alt="FalseDiff animated terminal audit demo" width="100%">
</p>

AI coding agents rarely fail loudly. More often they hand back clean-looking diffs that pass a quick glance and turn CI green while quietly breaking behavior: catching `Exception` and returning `[]`, swapping a failing assertion for `assert True`, dropping a 401 guard, or editing unrelated files outside your task.

**FalseDiff** runs a deterministic static check straight on your `git diff` before you commit. No LLM calls. No API keys. No pip dependencies. Just Python 3.10+ stdlib (`ast` for Python, comment-safe block scanning for JS/TS, hunk-level regression checks for tests, guards, and CI scripts).

---

## Quick Start (30 seconds)

```bash
git clone https://github.com/Shihab-Miah/falsediff.git
cd falsediff

# Audit staged changes before committing (exits 1 on HIGH / CRITICAL)
python3 -m falsediff scan --staged

# Or install locally so `falsediff` works anywhere
pip install -e .
falsediff init              # installs .git/hooks/pre-commit
falsediff scan --staged --allow "src/payments/**"
```

Need GitHub PR checks instead of a local hook?

```bash
falsediff init --ci > .github/workflows/falsediff.yml
```

*(Formats: `--format terminal`, `--format json`, `--format sarif`, `--format github`.)*

---

## What It Catches (`FD001`–`FD012`)

| Rule | Severity | CWE | What it catches |
|---|---|---|---|
| `FD001` | HIGH | CWE-390 | Broad `except:` / `catch` that swallows errors or returns `None`, `[]`, `{}`, `false` |
| `FD002` | HIGH | CWE-570 | Fake tests: `assert True`, `x == x`, or test functions with zero assertions |
| `FD003` | CRITICAL | CWE-570 | Test assertions dropped, swapped for `assert True`, or `.skip()` added in a diff |
| `FD004` | CRITICAL | CWE-862 | Auth, permission, CSRF, or signature guard family removed without replacement |
| `FD005` | CRITICAL | CWE-798 | Hardcoded secret fallbacks, `verify=False`, `rejectUnauthorized: false`, `DEBUG = True` |
| `FD006` | HIGH | CWE-1164 | `NotImplementedError`, `"mock"` returns, or new `TODO`/`FIXME` stubs in production code |
| `FD007` | CRITICAL | CWE-755 | Broad catch around mutating DB, file, HTTP, webhook, or payment calls |
| `FD008` | MEDIUM | CWE-390 | Silent `.catch(() => {})` handlers and untracked `asyncio.create_task()` calls |
| `FD009` | MEDIUM | CWE-1164 | Added `@ts-ignore`, `@ts-nocheck`, `as any`, `eslint-disable`, `# type: ignore` |
| `FD010` | HIGH | CWE-570 | Mock raises/rejects while the test asserts an empty silent fallback (`[]`, `None`) |
| `FD011` | HIGH | CWE-252 | `subprocess.run()` ignoring exit code, `\|\| true`, or `2>/dev/null` in shell/CI |
| `FD012` | HIGH | CWE-668 | Modified files outside declared `--allow` globs (agent scope drift) |

### Why not just run Ruff / ESLint / Semgrep?
Standard linters scan whole files for style or known signatures. FalseDiff only cares about **what changed in your diff** and compares *removed vs added* hunk lines—so it spots things a single-file AST pass cannot see, like deleting `if not user.is_admin: raise HTTPException(403)` while keeping `require_auth(user)`, or replacing a real `assert` with `assert True`.

It pairs well with Ruff, ESLint, `tsc`, and Semgrep rather than replacing them.

---

## Use Inside Claude Code, Cursor, Codex, or AntiGem (MCP + `SKILL.md`)

FalseDiff ships a pure-stdlib **MCP stdio server** exposing four tools: `scan_diff`, `scan_staged`, `scan_paths`, and `explain_rule`.

```json
{
  "mcpServers": {
    "falsediff": {
      "command": "python3",
      "args": ["-m", "falsediff", "mcp"]
    }
  }
}
```

Or copy `SKILL.md` into your agent skills folder so your agent audits its own staged diff before telling you a task is finished.

---

## Verification & Honest Benchmarks

Run the suite yourself:

```bash
python3 -m unittest discover -s tests -v   # 14 tests (0.29s)
python3 benchmark/run_benchmark.py          # 20 diff fixtures
```

Current results on this commit:
- **Unit tests:** `14/14` passing (`0.29s`)
- **Synthetic regression suite (`benchmark/run_benchmark.py`):** `12/12` true positives, `0` false negatives, `0` false positives, `8/8` clean controls (`F1 = 1.00`, `10.8 ms` total). *Note: these are curated unit-regression diffs covering `FD001`–`FD012`, not an external wild-repo study.*
- **Dogfooding catch:** On the very first self-audit (`falsediff scan falsediff`), FalseDiff flagged its own `except Exception:` block in `falsediff/scanner_py.py:143` (fixed to catch narrow `(ValueError, IndexError, TypeError)`).
- **Real project check:** `0` findings on `fluidframe-motion-studio/scripts` (`86.9 ms`).

---

## Suppression & Config

Add an inline opt-out when a fallback is intentional:

```python
except Exception:  # falsediff: ignore FD001
    return default_theme
```

Or place a `.falsediff.json` at repo root:

```json
{
  "allow": ["src/**", "tests/**"],
  "ignore_rules": ["FD006"],
  "min_severity": "MEDIUM",
  "fail_on": "HIGH"
}
```

---

## Optional Framework QA Pack

The CLI, MCP server, all 12 rules, GitHub Action SARIF output, and `SKILL.md` in this repo are **free forever under MIT**. If you want ready-made isolated-reviewer rubrics and presets for FastAPI/Django, Next.js/TypeScript, Stripe/webhooks, SQL migrations, and async concurrency, an optional **FalseDiff Pro QA Pack** will be listed on [Agensi](https://www.agensi.io/creators/shihab-miah).

---

## Limitations (Known Trade-offs)
- JS/TS analysis uses a comment-safe lexical block scanner rather than a full TypeScript AST parser, so heavily nested template edge cases can slip through.
- Scope drift (`FD012`) requires passing `--allow` (or setting `"allow"` in `.falsediff.json`).
- Guard-family detection (`FD004`) uses explicit naming heuristics; custom internal middleware names can be tracked by adding your own patterns later.

## Author

Built by **Shihab Miah** — Global IT Engineering student at Kyungsung University (Busan, South Korea).  
More open-source tools & agent skills: [github.com/Shihab-Miah](https://github.com/Shihab-Miah)
