"""v0.83.0：畫不出圖時寫在圖上的原因。"""
import pytest


def test_blank_reason():
    pytest.importorskip("tkinter")
    from magic.gui.page import blank_reason
    t = "⚠ 沒有填線寬的 1 筆不列入（編號 1）\n\n選到的紀錄都沒有線寬。新增紀錄時在「樣品」填 pattern 線寬。"
    assert blank_reason(t).startswith("選到的紀錄都沒有線寬")
    assert blank_reason("⚠ 只有警告") == "只有警告"
    assert blank_reason("", ["資料太少"]) == "資料太少"
    assert blank_reason(None) == ""
    assert len(blank_reason("字" * 500)) == 120 and blank_reason("字" * 500).endswith("…")
