"""暫存資料用完就刪（magic/yeep_core/tmpfiles.py，和 LowTempAnalysis 共用）。"""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from magic.yeep_core import tmpfiles as TMP  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_mkdtemp_remove_tracked():
    d = TMP.mkdtemp(prefix="magic_unit_")
    assert os.path.basename(d).startswith("magic_unit_") and d in TMP.tracked()
    with open(os.path.join(d, "x.txt"), "w", encoding="utf-8") as f:
        f.write("暫存")
    assert TMP.remove(d) and not os.path.exists(d) and d not in TMP.tracked()
    assert TMP.remove(d)                                  # 已經不在也沒關係


@pytest.mark.parametrize("bad", ["", "magic"])
def test_prefix_required(bad):
    with pytest.raises(ValueError):
        TMP.mkdtemp(prefix=bad)
    with pytest.raises(ValueError):
        TMP.sweep_old("")


def test_sweep_old_only_old_and_own_prefix(tmp_path):
    old_d, new_d, other = (tmp_path / n for n in ("magic_selftest_old", "magic_ppt_new", "keep_me"))
    for p in (old_d, new_d, other):
        (p / "sub").mkdir(parents=True)
    old_f = tmp_path / "magic_hang_1.txt"
    old_f.write_text("x", encoding="utf-8")
    past = time.time() - 3 * 86400
    for p in (old_d, old_f, other):
        os.utime(p, (past, past))
    assert TMP.sweep_old("magic_", root=str(tmp_path)) == 2
    assert not old_d.exists() and not old_f.exists() and new_d.exists() and other.exists()


def test_no_raw_mkdtemp_in_magic():
    """程式裡要建暫存資料夾一律用 yeep_core/tmpfiles.mkdtemp()（會記下來、用完 / 結束時刪掉）。"""
    bad = []
    for dp, _dn, files in os.walk(os.path.join(ROOT, "magic")):
        for name in files:
            if not name.endswith(".py") or name == "tmpfiles.py":
                continue
            p = os.path.join(dp, name)
            src = open(p, encoding="utf-8").read()
            for pat in ("tempfile." + "mkdtemp(", "mkstemp("):
                if pat in src:
                    bad.append(f"{os.path.relpath(p, ROOT)}：{pat}")
    assert not bad, "請改用 magic.yeep_core.tmpfiles.mkdtemp()（用完會刪）：" + "、".join(bad)
