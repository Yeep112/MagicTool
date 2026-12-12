"""兩邊共用的程式碼（docs/shared-code.md）：正本改了卻沒更新紀錄 → 失敗，提醒兩個 repo 的 worklog 都要記一筆。"""
import hashlib
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(ROOT, "docs", "shared-code.md")

# 表格裡的共用模組 → 這個 repo 裡的位置（2026-12-12 起正本在 Yeep112/yeep-core，這裡是 vendor 複製的；見 tests/test_v0640.py）
CANONICAL = {"numbering.py": "magic/yeep_core/numbering.py", "tmpfiles.py": "magic/yeep_core/tmpfiles.py",
             "testtiming.py": "magic/yeep_core/testtiming.py", "netstate.py": "magic/yeep_core/netstate.py",
             "sharedqueue.py": "magic/yeep_core/sharedqueue.py", "helprefs.py": "magic/yeep_core/helprefs.py"}


def fingerprint(path):
    with open(path, "rb") as f:
        data = f.read().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()[:12]


def test_shared_code_doc_exists_and_mentions_rule():
    text = open(DOC, encoding="utf-8").read()
    assert "兩個 repo 的 `docs/worklog.md` 都要記一筆" in text


def test_canonical_fingerprints_match_record():
    text = open(DOC, encoding="utf-8").read()
    for name, rel in CANONICAL.items():
        row = next((l for l in text.splitlines() if l.startswith(f"| `{name}`")), None)
        assert row, f"docs/shared-code.md 的表格裡沒有 {name}"
        recorded = re.findall(r"`([0-9a-f]{12})`", row)
        actual = fingerprint(os.path.join(ROOT, rel))
        assert recorded and recorded[-1] == actual, (
            f"{rel} 改過了（指紋 {actual}，紀錄是 {recorded[-1] if recorded else '沒有'}）："
            "這是和 LowTempAnalysis 共用的程式碼，請更新兩個 repo 的 docs/shared-code.md（指紋、最近一次改），"
            "並在兩個 repo 的 docs/worklog.md 都記一筆")
