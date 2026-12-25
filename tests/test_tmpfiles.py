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
                if (os.path.basename(dp), name, pat) == ("yeep_core", "updategate.py", "mkstemp("):
                    continue        # 跳視窗問的那段文字；這個檔要能單獨跑（Magpie 只複製它一個），所以自己在 finally 刪：見下一個測試
                if pat in src:
                    bad.append(f"{os.path.relpath(p, ROOT)}：{pat}")
    assert not bad, "請改用 magic.yeep_core.tmpfiles.mkdtemp()（用完會刪）：" + "、".join(bad)


def test_clean_reports_and_empty_python_tmp(tmp_path):
    """「清理暫存」：找到幾個、刪了幾個、空出多少；空的 tmpXXXXXXXX 才清，有東西的、名字不像的不碰。"""
    ours = tmp_path / "magic_fab_abc"
    (ours / "sub").mkdir(parents=True)
    (ours / "sub" / "a.bin").write_bytes(b"x" * 2048)
    empty_py, full_py, odd = tmp_path / "tmp_3uqqey1", tmp_path / "tmpab12cd34", tmp_path / "tmpdir_of_other_app"
    for p in (empty_py, full_py, odd):
        p.mkdir()
    (full_py / "keep.txt").write_text("別的程式的", encoding="utf-8")
    past = time.time() - 2 * 3600
    for p in (ours, empty_py, full_py, odd):
        os.utime(p, (past, past))
    # 沒開 empty_tmp：只動 magic_
    assert TMP.find_old("magic_", TMP.MANUAL_AGE_S, root=str(tmp_path)) == [str(ours)]
    r = TMP.clean("magic_", TMP.MANUAL_AGE_S, root=str(tmp_path), empty_tmp=True)
    assert r["found"] == 2 and r["deleted"] == 2 and not r["failed"] and r["bytes"] == 2048
    assert not ours.exists() and not empty_py.exists() and full_py.exists() and odd.exists()
    assert "找到 2 個" in TMP.describe(r) and "刪了 2 個" in TMP.describe(r)
    assert "乾淨" in TMP.describe({"found": 0, "deleted": 0, "failed": [], "bytes": 0})
    assert "正在用" in TMP.describe({"found": 3, "deleted": 2, "failed": ["x"], "bytes": 3 * 1024 * 1024})


def test_recent_not_touched(tmp_path):
    """剛建的（可能正在用）不清：按鈕用 1 小時、自動清理用兩天。"""
    fresh = tmp_path / "magic_live_x"
    fresh.mkdir()
    (tmp_path / "tmpfresh123").mkdir()
    assert TMP.clean("magic_", TMP.MANUAL_AGE_S, root=str(tmp_path), empty_tmp=True)["found"] == 0
    assert fresh.exists()



def test_pytest_temp_is_ours(tmp_path):
    """pytest 的暫存放在 magic_pytest_ 開頭的資料夾（tests/conftest.py），不再出現 pytest-of-<使用者>；
    跑完會刪（tmpfiles 有記下來），當掉留下的也會被 sweep_old("magic_") 清掉。"""
    parts = os.path.normpath(str(tmp_path)).split(os.sep)
    assert any(p.startswith("magic_pytest_") for p in parts), tmp_path


@pytest.mark.parametrize("how", ["yes", "no", "crash"])
def test_update_question_leaves_no_file(how, tmp_path, monkeypatch):
    """收更新跳視窗問的時候會寫一個小文字檔：回答、關掉、開不起來都要刪掉。"""
    import tempfile
    from magic.yeep_core import updategate as UG
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    seen = []

    class P:
        def __init__(self, cmd, **k):
            seen.append(os.path.exists(cmd[-1]))
            if how == "crash":
                raise OSError("x")

        def wait(self, timeout=None):
            return UG.YES if how == "yes" else 1
    assert UG.ask_window("t", "T", popen=P) is (how == "yes")
    assert seen == [True] and not list(tmp_path.iterdir())
