"""v0.94.0：很高的視窗裡，圖下面的文字結果預設高一點；一般螢幕不變。"""
from magic.core.panes import TEXT_CAP, tall_pane


def test_normal_screens_keep_the_old_default():
    assert tall_pane(650, 120) == 120          # 1500×900 的視窗（自我測試、排版檢查用的大小）
    assert tall_pane(900, 120) == 120
    assert tall_pane(1, 120) == 120 and tall_pane(0, 120) == 120 and tall_pane(None, 120) == 120


def test_tall_window_gets_more_but_capped():
    assert 180 <= tall_pane(1500, 120) <= 220  # 使用者的 4K（3862×2110）：圖 + 文字大約 1500 高
    assert tall_pane(10000, 120) == int(120 * TEXT_CAP)
    assert tall_pane(1500, 180) >= 180         # 介面放大（base 變大）也不會比預設小
