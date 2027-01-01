# Contributing to FalseDiff

Thanks for helping make `falsediff` sharper and more reliable.

## How to contribute
1. Fork the repository and create a branch from `main` (e.g., `fix/rule-edge-case` or `feat/new-check`).
2. Keep changes focused and dependency-free (standard library only for the core CLI and MCP server).
3. Run the test suite before opening a PR:
   ```bash
   python3 -m unittest discover -s tests
   ```
4. Open a pull request describing the rule, false-positive/false-negative case, and test coverage added.

## Reporting bugs or false positives
Please open an issue with:
- A minimal `git diff` snippet that triggers the issue
- Expected vs. actual finding output (JSON or SARIF)
- Your Python version
