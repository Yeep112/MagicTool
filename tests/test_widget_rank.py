"""v0.63：收更新報告列出元件最多的幾頁（只提醒），蝕刻動畫重量的那一行也進報告。"""
from magic import updater
from magic.selftest import WIDGET_WARN, widget_rank


def test_widget_rank_orders_and_flags():
    panes = {"Flake": [(50, 60), (40, 80), (10, 16)], "Raman": [(20, 40), (70, 82), (10, 30)],
             "Etching": [(30, 90)], "AFM": [(5, 10), (5, 10), (5, 10)]}
    lines = widget_rank(panes, top=3)
    assert lines[0].strip().startswith("元件最多的 3 頁")
    assert "Flake" in lines[1] and "156 個" in lines[1] and "⚠ 偏多" in lines[1]
    assert "Raman" in lines[2] and "中 82" in lines[2]
    assert "Etching" in lines[3] and "整頁 90" in lines[3] and "偏多" not in lines[3]
    assert len(lines) == 4 and widget_rank({}) == []
    assert WIDGET_WARN == 150


def test_report_keeps_widget_rank_and_anim_redo():
    lines = ["✗ 介面流暢度：AssertionError: 切換機台最慢 161 ms（> 150 ms）",
             "    元件最多的 2 頁（切過去要畫的元件；超過 150 個先瘦下來，比較不會超過切換門檻）：",
             "      Flake    156 個（左 60、中 80、右 16）　⚠ 偏多",
             "      Raman    152 個（左 40、中 82、右 30）　⚠ 偏多",
             "",
             "    （蝕刻動畫第一次最長一格 736 ms 超過門檻，自動重量一次：12 ms；兩次都超過才算沒過）",
             ""]
    rep = updater.make_report(lines, ok=False, version="0.63.0")
    assert "Flake    156 個" in rep and "Raman    152 個" in rep
    assert "自動重量一次：12 ms" in rep
