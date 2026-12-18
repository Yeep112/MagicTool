"""`.github/claim_cleanup.py`（清掉用完的 claim 分支）：只刪版本號已經在 pending／main 上的，別的都不碰。"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("claim_cleanup", os.path.join(ROOT, ".github", "claim_cleanup.py"))
CC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CC)


class ClaimCleanupTest(unittest.TestCase):
    def test_versions_from_commit_subjects(self):
        v = CC.subject_version
        self.assertEqual(v("Magic Tool v0.64.0：加到 Claude Desktop 前先看（yeep-core 1.5.0）"), (0, 64, 0))
        self.assertEqual(v("YeepHub v0.15.0：收更新的固定入口"), (0, 15, 0))
        self.assertEqual(v("v2.53.0 簽章"), (2, 53, 0))
        self.assertEqual(v("Tallomi 1.81.27：測試 runner"), (1, 81, 27))
        self.assertEqual(v("inspectr-launcher v1.5.6: 收更新"), (1, 5, 6))
        self.assertIsNone(v("修 Python 3.9 的語法"))
        self.assertIsNone(v("Merge branch 'pending'"))
        self.assertIsNone(v("LowTempAnalysis：換成 yeep-core 1.5.0"))       # 冒號後面才提到的版本不算
        self.assertIsNone(v("YeepHub v0.15.0.b：奇怪的"))

    def test_only_used_claims_go(self):
        subjects = ["YeepHub v0.15.0：b", "YeepHub v0.15.0：a", "YeepHub v0.14.0：x", "合併"]
        branches = ["claim/v0.13.0", "claim/v0.15.0", "claim/v0.16.0", "claim/0.9.1", "claim/v0.2.0",
                    "claim/next", "claude/v0150", "pending", "main", "claim/v0.15.0-b"]
        self.assertEqual(CC.to_delete(branches, subjects),
                         ["claim/0.9.1", "claim/v0.13.0", "claim/v0.15.0", "claim/v0.2.0"])

    def test_nothing_found_deletes_nothing(self):
        self.assertEqual(CC.to_delete(["claim/v0.1.0"], ["合併", "修錯字"]), [])
        self.assertEqual(CC.to_delete([], ["YeepHub v9.0.0：x"]), [])

    def test_compares_numbers_not_text(self):
        self.assertEqual(CC.to_delete(["claim/v0.9.0", "claim/v0.10.0", "claim/v0.11.0"], ["X v0.10.0：y"]),
                         ["claim/v0.10.0", "claim/v0.9.0"])

    def test_merged_claude_only(self):
        anc = {"a1": True, "b2": False, "c3": None}
        heads = [("claude/x", "a1"), ("claude/y", "b2"), ("claude/z", "c3"), ("claim/v0.1.0", "a1"),
                 ("main", "a1"), ("claude/w", "a1"), ("claude/", "a1")]
        self.assertEqual(CC.merged_claude(heads, lambda s: anc.get(s)), ["claude/w", "claude/x"])

    def test_workflow_calls_it(self):
        with open(os.path.join(ROOT, ".github", "workflows", "claim-cleanup.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("python3 .github/claim_cleanup.py", text)
        self.assertIn("contents: write", text)
        self.assertIn("branches: [pending, main]", text)


if __name__ == "__main__":
    unittest.main()
