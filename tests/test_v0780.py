"""v0.78.0：RRR、ZFC / FC 分岔溫度、表格排序的鍵、上次閃退。只用合成資料。"""
import numpy as np

from magic.core.transition import bifurcation, rrr
from magic.yeep_core import tmpfiles


def test_rrr_room_only():
    T = np.linspace(2, 300, 600)
    R = 10 + T / 10
    assert abs(rrr(T, R, 10.0) - 4.0) < 0.05
    assert np.isnan(rrr(T[T < 200], R[T < 200], 10.0)), "沒量到室溫不外插"
    assert np.isnan(rrr(T, R, 0.0))


def test_bifurcation():
    T = np.linspace(2, 10, 300)
    step = np.clip(np.tanh((3.4 - T) * 3), 0, None)
    t = bifurcation(T, -step, T[::-1], -0.3 * step[::-1])
    assert 3.2 < t < 3.6
    assert np.isnan(bifurcation(T, -step, T, -step)), "兩條一樣 = 沒有分岔"
    assert np.isnan(bifurcation(T, -step, T, -step + 1.0)), "最高溫就不一樣不算"
    assert np.isnan(bifurcation(T[:3], T[:3], T, T))


def test_tc_table_rrr_last_column():
    from magic.core import qd

    class It:
        label = "f"
    res = dict(T90=1.0, T50=1.0, T10=1.0, width=0.0, T_deriv=1.0, y_n=1.0, y_s=0.0, reason="", rrr=3.0)
    rows = [dict(item=It(), name="降溫", tc=1.0, res=res)]
    t = qd.tc_table(rows, "50%", "R")
    assert t.columns[-1].startswith("RRR") and t.iloc[0, -1] == 3.0
    assert list(t.columns[:3]) == list(qd.tc_table(rows, "50%", "M").columns[:3])
    assert not any(c.startswith("RRR") for c in qd.tc_table(rows, "50%", "M").columns)


def test_sort_key_numbers_before_text():
    import pytest
    pytest.importorskip("tkinter")
    from magic.gui.widgets import _sort_key
    vals = ["10", "9", "abc", "2.5", "B", "1,200"]
    assert sorted(vals, key=_sort_key) == ["2.5", "9", "10", "1,200", "abc", "B"]


def test_last_crash():
    import os

    from magic.gui.launcher import last_crash
    d = tmpfiles.mkdtemp("magic_v0780_")
    try:
        p = os.path.join(d, "crash.log")
        assert last_crash(p) == ""
        with open(p, "w", encoding="utf-8") as f:
            f.write("\n===== 2026-01-01 10:00:00 啟動\nFatal Python error: Segmentation fault\n")
        assert last_crash(p) == "2026-01-01 10:00:00"
        with open(p, "a", encoding="utf-8") as f:
            f.write("\n===== 2026-01-02 10:00:00 啟動\n")
        assert last_crash(p) == "", "上一次正常結束就不提醒"
    finally:
        tmpfiles.remove(d)
