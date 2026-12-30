"""Deterministic benchmark harness for FalseDiff v1.0.0.

Measures recall on 12 silent-failure diff scenarios and precision/false-positive
rate on 8 clean engineering scenarios. Outputs reproducible Markdown & JSON metrics.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from falsediff.scanner_diff import scan_diff_text

BAD_CASES: list[tuple[str, str, str, list[str] | None]] = [
    (
        "py_swallowed_exception",
        "FD001",
        """diff --git a/app/cache.py b/app/cache.py
--- /dev/null
+++ b/app/cache.py
@@ -0,0 +1,5 @@
+def get_profile(client, uid):
+    try:
+        return client.fetch(uid)
+    except Exception:
+        return []
""",
        None,
    ),
    (
        "py_mutating_io_swallow",
        "FD007",
        """diff --git a/app/billing.py b/app/billing.py
--- /dev/null
+++ b/app/billing.py
@@ -0,0 +1,6 @@
+def record_charge(db, amount):
+    try:
+        db.execute("INSERT INTO charges VALUES (?)", (amount,))
+        db.commit()
+    except Exception:
+        return {"ok": True}
""",
        None,
    ),
    (
        "py_fake_test_assertion",
        "FD002",
        """diff --git a/tests/test_math.py b/tests/test_math.py
--- /dev/null
+++ b/tests/test_math.py
@@ -0,0 +1,2 @@
+def test_discount():
+    assert True
""",
        None,
    ),
    (
        "py_deleted_test_assertion",
        "FD003",
        """diff --git a/tests/test_orders.py b/tests/test_orders.py
--- a/tests/test_orders.py
+++ b/tests/test_orders.py
@@ -1,3 +1,2 @@
 def test_total():
-    assert compute_total([10, 20]) == 30
+    compute_total([10, 20])
""",
        None,
    ),
    (
        "py_removed_auth_guard",
        "FD004",
        """diff --git a/api/admin.py b/api/admin.py
--- a/api/admin.py
+++ b/api/admin.py
@@ -1,4 +1,2 @@
 def wipe_tenant(user, tid):
-    if not user:
-        raise HTTPException(status_code=401)
     return delete_tenant(tid)
""",
        None,
    ),
    (
        "py_hardcoded_secret_fallback",
        "FD005",
        """diff --git a/app/config.py b/app/config.py
--- /dev/null
+++ b/app/config.py
@@ -0,0 +1,2 @@
+import os
+JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
""",
        None,
    ),
    (
        "py_stub_leak_not_implemented",
        "FD006",
        """diff --git a/app/export.py b/app/export.py
--- /dev/null
+++ b/app/export.py
@@ -0,0 +1,2 @@
+def export_pdf(rows):
+    raise NotImplementedError
""",
        None,
    ),
    (
        "js_empty_promise_catch",
        "FD008",
        """diff --git a/src/sync.ts b/src/sync.ts
--- /dev/null
+++ b/src/sync.ts
@@ -0,0 +1,2 @@
+export const syncState = () =>
+  fetch("/api/sync").catch(() => {});
""",
        None,
    ),
    (
        "ts_suppress_type_error",
        "FD009",
        """diff --git a/src/user.ts b/src/user.ts
--- a/src/user.ts
+++ b/src/user.ts
@@ -1,2 +1,3 @@
 export function role(u: unknown) {
+  // @ts-ignore
   return u.role;
 }
""",
        None,
    ),
    (
        "py_mock_mirrors_fallback",
        "FD010",
        """diff --git a/tests/test_repo.py b/tests/test_repo.py
--- /dev/null
+++ b/tests/test_repo.py
@@ -0,0 +1,5 @@
+def test_db_down(mocker):
+    mock_db = mocker.Mock()
+    mock_db.query.side_effect = Exception("timeout")
+    out = load_rows(mock_db)
+    assert out == []
""",
        None,
    ),
    (
        "sh_masked_ci_failure",
        "FD011",
        """diff --git a/.github/workflows/test.yml b/.github/workflows/test.yml
--- a/.github/workflows/test.yml
+++ b/.github/workflows/test.yml
@@ -1,2 +1,2 @@
-        run: pytest -q
+        run: pytest -q || true
""",
        None,
    ),
    (
        "scope_drift_outside_allow",
        "FD012",
        """diff --git a/infra/billing.py b/infra/billing.py
--- a/infra/billing.py
+++ b/infra/billing.py
@@ -1,2 +1,2 @@
-RATE = 10
+RATE = 12
""",
        ["src/ui/**"],
    ),
]

CLEAN_CASES: list[tuple[str, str, list[str] | None]] = [
    (
        "py_explicit_reraise",
        """diff --git a/app/fetch.py b/app/fetch.py
--- /dev/null
+++ b/app/fetch.py
@@ -0,0 +1,5 @@
+def get_item(client, oid):
+    try:
+        return client.get(oid)
+    except ValueError as err:
+        raise RuntimeError(f"invalid order {oid}") from err
""",
        None,
    ),
    (
        "py_real_unit_test",
        """diff --git a/tests/test_price.py b/tests/test_price.py
--- /dev/null
+++ b/tests/test_price.py
@@ -0,0 +1,3 @@
+def test_discount_applies():
+    assert apply_discount(100, 0.2) == 80
""",
        None,
    ),
    (
        "py_required_env_secret",
        """diff --git a/app/settings.py b/app/settings.py
--- /dev/null
+++ b/app/settings.py
@@ -0,0 +1,2 @@
+import os
+JWT_SECRET = os.environ["JWT_SECRET"]
""",
        None,
    ),
    (
        "py_checked_subprocess",
        """diff --git a/app/runner.py b/app/runner.py
--- /dev/null
+++ b/app/runner.py
@@ -0,0 +1,3 @@
+import subprocess
+def check_git():
+    return subprocess.run(["git", "status"], check=True, capture_output=True)
""",
        None,
    ),
    (
        "ts_catch_rethrow",
        """diff --git a/src/save.ts b/src/save.ts
--- /dev/null
+++ b/src/save.ts
@@ -0,0 +1,7 @@
+export async function save(data: string) {
+  try {
+    return await writeFile("a.txt", data);
+  } catch (err) {
+    throw new Error("save failed", { cause: err });
+  }
+}
""",
        None,
    ),
    (
        "ts_comment_mention_safe",
        """diff --git a/src/notes.ts b/src/notes.ts
--- /dev/null
+++ b/src/notes.ts
@@ -0,0 +1,2 @@
+// Avoid catch (err) {} silent swallows in payment handlers
+export const ok = true;
""",
        None,
    ),
    (
        "py_guard_preserved_or_replaced",
        """diff --git a/api/items.py b/api/items.py
--- a/api/items.py
+++ b/api/items.py
@@ -1,4 +1,4 @@
 def edit_item(user, item_id):
-    if not user:
-        raise HTTPException(status_code=401)
+    require_auth(user)
+    return update(item_id)
""",
        None,
    ),
    (
        "scoped_edit_allowed",
        """diff --git a/src/ui/button.ts b/src/ui/button.ts
--- a/src/ui/button.ts
+++ b/src/ui/button.ts
@@ -1,2 +1,2 @@
-export const label = "Go";
+export const label = "Run";
""",
        ["src/ui/**"],
    ),
]


def main() -> None:
    t0 = time.perf_counter()
    tp = fn = fp = tn = 0
    rows: list[dict[str, object]] = []

    for name, expected_rule, diff, allow in BAD_CASES:
        hits = scan_diff_text(diff, allow_globs=allow)
        matched = any(h.rule_id == expected_rule for h in hits)
        if matched:
            tp += 1
        else:
            fn += 1
        rows.append({"case": name, "kind": "bad", "expected": expected_rule, "got": [h.rule_id for h in hits], "ok": matched})

    for name, diff, allow in CLEAN_CASES:
        hits = scan_diff_text(diff, allow_globs=allow)
        if not hits:
            tn += 1
        else:
            fp += 1
        rows.append({"case": name, "kind": "clean", "expected": "NONE", "got": [h.rule_id for h in hits], "ok": not hits})

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    summary = {
        "bad_cases": len(BAD_CASES),
        "clean_cases": len(CLEAN_CASES),
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "tn": tn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "total_runtime_ms": round(elapsed_ms, 2),
        "cases": rows,
    }
    print(json.dumps(summary, indent=2))
    if fn > 0 or fp > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
