"""`.github/claim_cleanup.py`（清掉用完的 claim 分支）：只刪版本號已經在 pending／main 上的，別的都不碰。"""
import importlib.util
import os
import unittest
from unittest import mock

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

    def test_old_claude_branches(self):
        """`claude/*`（v0.92.0）：夠舊的才往下查；真的刪一次的測試（假的 GitHub）在 yeep-core 的 tests/test_claim_cleanup.py。"""
        day, now = 86400, 100 * 86400
        branches = {"claude/old": "a", "claude/new": "b", "claude/rules": "c", "claude/just-opened": "m", "claude/no-date": "d", "pending": "p"}
        dates = {"claude/old": now - 15 * day, "claude/new": now - 13 * day, "claude/rules": 0, "claude/just-opened": 0, "pending": 0}
        self.assertEqual(CC.old_enough(branches, dates, {"m", "p"}, now), ["claude/old"])

    def test_not_sure_means_keep(self):
        h, answers = "a" * 40, {}

        def git(*args, check=True):
            return answers.get(args[0], (1, "fatal"))
        with mock.patch.object(CC, "_git", git):
            self.assertFalse(CC.published(h))                                     # 什麼都查不到
            answers.update({"rev-list": (0, ""), "cherry": (0, f"- {h}\n- {h}\n")})
            self.assertTrue(CC.published(h))                                      # 每個 commit main 上都有一樣的
            for said in (f"- {h}\n+ {h}\n", "", "warning: 看不懂\n"):
                answers["cherry"] = (0, said)
                self.assertFalse(CC.published(h), said)
            answers.update({"cherry": (0, f"- {h}\n"), "rev-list": (0, h)})        # 裡面有合併的 commit：可能有手動改的
            self.assertFalse(CC.published(h))

    def test_workflow_calls_it(self):
        with open(os.path.join(ROOT, ".github", "workflows", "claim-cleanup.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("python3 .github/claim_cleanup.py", text)
        self.assertIn("contents: write", text)
        self.assertIn("branches: [pending, main]", text)


if __name__ == "__main__":
    unittest.main()
