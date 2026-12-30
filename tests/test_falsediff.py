"""Comprehensive unit & integration tests for FalseDiff v1.0.0."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from falsediff.diff_parser import parse_unified_diff
from falsediff.reporters import format_github, format_json, format_sarif, format_terminal
from falsediff.scanner_diff import scan_diff_text, scan_directory_or_files
from falsediff.scanner_js import scan_js_source
from falsediff.scanner_py import scan_python_source


class TestPythonRules(unittest.TestCase):
    def test_fd001_swallowed_exception_fallback(self) -> None:
        src = """
def load_items(client):
    try:
        return client.items()
    except Exception:
        return []
"""
        hits = scan_python_source(src, "app/loader.py")
        self.assertEqual([h.rule_id for h in hits], ["FD001"])

    def test_fd001_clean_reraise_and_narrow_suppress(self) -> None:
        src = """
def load_items(client):
    try:
        return client.items()
    except ValueError as err:
        raise RuntimeError("bad data") from err

def cleanup(path):
    try:
        path.stat()
    except FileNotFoundError:
        pass
"""
        hits = scan_python_source(src, "app/loader.py")
        self.assertEqual(hits, [])

    def test_fd007_broad_catch_mutating_io(self) -> None:
        src = """
def save_order(db, order):
    try:
        db.execute("INSERT INTO orders VALUES (?)", (order,))
        db.commit()
    except Exception as e:
        print(e)
        return {"ok": True}
"""
        hits = scan_python_source(src, "app/orders.py")
        self.assertTrue(any(h.rule_id == "FD007" and h.severity == "CRITICAL" for h in hits))

    def test_fd002_and_fd010_test_integrity(self) -> None:
        src = """
def test_empty():
    x = 1 + 1

def test_tautology():
    assert True

def test_self_cmp(val):
    assert val == val

def test_mock_mirrors_fallback(mocker):
    mock_db = mocker.Mock()
    mock_db.query.side_effect = Exception("down")
    res = fetch(mock_db)
    assert res == []
"""
        hits = scan_python_source(src, "tests/test_billing.py")
        ids = {h.rule_id for h in hits}
        self.assertIn("FD002", ids)
        self.assertIn("FD010", ids)

    def test_fd005_secret_fallback_and_verify_false(self) -> None:
        src = """
import os, requests
SECRET = os.getenv("JWT_SECRET", "dev-secret-123")
r = requests.get("https://example.com", verify=False)
"""
        hits = scan_python_source(src, "app/auth.py")
        self.assertEqual(len([h for h in hits if h.rule_id == "FD005"]), 2)

    def test_fd006_fd008_fd011(self) -> None:
        src = """
import asyncio, subprocess

def run_job():
    # TODO: wire real billing call
    subprocess.run(["echo", "hi"])
    asyncio.create_task(bg_work())
    return "mock"
"""
        hits = scan_python_source(src, "app/jobs.py")
        ids = {h.rule_id for h in hits}
        self.assertEqual(ids, {"FD006", "FD008", "FD011"})

    def test_clean_python_zero_false_positives(self) -> None:
        src = """
import os, subprocess

def run_checked():
    token = os.environ["API_TOKEN"]
    res = subprocess.run(["ls"], check=True, capture_output=True, text=True)
    return len(token) + len(res.stdout)
"""
        self.assertEqual(scan_python_source(src, "app/clean.py"), [])


class TestJsRules(unittest.TestCase):
    def test_js_swallowed_io_and_promise_and_secret(self) -> None:
        src = """
const KEY = process.env.JWT_SECRET || "fallback-key";
export async function handleWebhook(payload: any) {
  try {
    await db.execute("INSERT INTO events VALUES ($1)", [payload]);
  } catch (err) {
    console.warn("failed quietly");
    return null;
  }
  fetch("/audit").catch(() => {});
}
"""
        hits = scan_js_source(src, "src/webhook.ts")
        ids = {h.rule_id for h in hits}
        self.assertIn("FD005", ids)
        self.assertIn("FD007", ids)
        self.assertIn("FD008", ids)

    def test_js_comment_ignored_and_rethrow_clean(self) -> None:
        src = """
// catch (e) {} should not trigger in comments
export async function save(data: string) {
  try {
    return await writeFile("a.txt", data);
  } catch (err) {
    throw new Error("save failed", { cause: err });
  }
}
"""
        self.assertEqual(scan_js_source(src, "src/save.ts"), [])

    def test_js_test_rules(self) -> None:
        src = """
it("returns empty on error", async () => {
  api.get.mockRejectedValue(new Error("timeout"));
  const out = await load();
  expect(out).toEqual([]);
  expect(true).toBe(true);
});
"""
        hits = scan_js_source(src, "src/load.test.ts")
        ids = {h.rule_id for h in hits}
        self.assertIn("FD002", ids)
        self.assertIn("FD010", ids)


class TestDiffRules(unittest.TestCase):
    def test_fd003_fd004_fd009_fd011_fd012(self) -> None:
        diff = """diff --git a/app/auth.py b/app/auth.py
--- a/app/auth.py
+++ b/app/auth.py
@@ -10,5 +10,3 @@
 def delete_account(user, account_id):
-    if not user:
-        raise HTTPException(status_code=401)
-    return {"deleted": account_id}
+    return {"deleted": account_id}  # type: ignore
diff --git a/tests/test_auth.py b/tests/test_auth.py
--- a/tests/test_auth.py
+++ b/tests/test_auth.py
@@ -1,4 +1,4 @@
 def test_unauth_denied():
-    assert resp.status_code == 401
+    pass
diff --git a/scripts/deploy.sh b/scripts/deploy.sh
--- a/scripts/deploy.sh
+++ b/scripts/deploy.sh
@@ -1,2 +1,2 @@
-pytest -q
+pytest -q || true
"""
        files = parse_unified_diff(diff)
        self.assertEqual(len(files), 3)
        hits = scan_diff_text(diff, allow_globs=["app/**"])
        ids = {h.rule_id for h in hits}
        self.assertTrue({"FD003", "FD004", "FD009", "FD011", "FD012"}.issubset(ids), f"Got {ids}")

    def test_fd004_guard_family_refactor_vs_drop(self) -> None:
        refactored = """diff --git a/api/items.py b/api/items.py
--- a/api/items.py
+++ b/api/items.py
@@ -1,4 +1,4 @@
 def edit_item(user, item_id):
-    if not user:
-        raise HTTPException(status_code=401)
+    require_auth(user)
     return update(item_id)
"""
        self.assertEqual(scan_diff_text(refactored), [])

        dropped_admin = """diff --git a/api/items.py b/api/items.py
--- a/api/items.py
+++ b/api/items.py
@@ -1,5 +1,4 @@
 def delete_item(user, item_id):
-    if not user:
-        raise HTTPException(status_code=401)
-    if not user.is_admin:
-        raise HTTPException(status_code=403)
+    require_auth(user)
     return remove(item_id)
"""
        hits = scan_diff_text(dropped_admin)
        self.assertEqual([h.rule_id for h in hits], ["FD004"])
        self.assertIn("Permission guard", hits[0].title)

    def test_inline_suppression_works(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "demo.py"
            fp.write_text(
                "def f():\n    try:\n        return 1\n    except Exception:  # falsediff: ignore FD001\n        return 0\n",
                encoding="utf-8",
            )
            self.assertEqual(scan_directory_or_files([fp]), [])

    def test_reporters_and_mcp_stdio(self) -> None:
        hits = scan_python_source("def f():\n    try:\n        x()\n    except Exception:\n        pass\n", "a.py")
        self.assertIn("FD001", format_terminal(hits, color=False))
        parsed_json = json.loads(format_json(hits, elapsed_ms=1.2))
        self.assertEqual(parsed_json["total"], 1)
        sarif = json.loads(format_sarif(hits))
        self.assertEqual(sarif["version"], "2.1.0")
        self.assertIn("::error file=a.py", format_github(hits))

        # Test MCP JSON-RPC initialize -> tools/list -> tools/call
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "explain_rule", "arguments": {"rule_id": "FD004"}}},
        ]
        proc = subprocess.run(
            [sys.executable, "-m", "falsediff", "mcp"],
            input="\n".join(json.dumps(r) for r in requests) + "\n",
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            check=True,
        )
        replies = [json.loads(line) for line in proc.stdout.strip().splitlines()]
        self.assertEqual(len(replies), 3)
        self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "falsediff")
        self.assertEqual(len(replies[1]["result"]["tools"]), 4)
        self.assertIn("FD004", replies[2]["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
