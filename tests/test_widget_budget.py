"""v0.64：每頁元件數上限（雲端擋：任何改動讓某頁變重就不能推，不用等收更新才發現切頁變慢）。"""
from magic.selftest import load_widget_budget, widget_budget_check

PAGES = ("Samples", "Flake", "Etching", "AFM", "PPMS", "SQUID", "Raman")


def test_budget_file_covers_every_page():
    b = load_widget_budget()
    assert set(PAGES) - {"Flake"} <= set(b), b           # v0.64：Flake 定位在自己的視窗，不算主視窗切頁
    assert "Flake" not in b, b
    assert all(10 <= v <= 200 for v in b.values()), b


def test_check_over_and_lower():
    panes = {"AFM": [(9, 29), (19, 65), (3, 10)], "Flake": [(30, 130)], "PPMS": [(3, 8), (22, 40), (10, 28)]}
    over, lower = widget_budget_check(panes, {"AFM": 100, "Flake": 130, "PPMS": 93})
    assert over == [("AFM", 104, 100)]                  # 104 > 100 + 3
    assert lower == [("PPMS", 76, 93)]                  # 瘦了 17 個：提醒把上限降下來
    over, _ = widget_budget_check(panes, {"AFM": 102})  # 多 2 個（換行多一列）不算
    assert over == []
