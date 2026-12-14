"""v0.64：雲端 Windows 的切換時間換算成使用者電腦的速度（只提醒），收更新前就知道哪一頁可能超過 150 ms。"""
from magic.selftest import USER_PC_LIMIT, USER_PC_RATIO, user_pc_estimate


def test_estimate_uses_median_per_page_and_flags():
    # AFM 第一次 167（雲端偶發卡住）、另外兩次 70 / 72 → 中位數 72 × 2.2 = 158 → ⚠
    moves = [((None, "Samples"), 0), (("Etching", "AFM"), 167), (("Raman", "AFM"), 70), (("PPMS", "AFM"), 72),
             (("AFM", "Raman"), 55), (("SQUID", "Raman"), 50), (("Samples", "Raman"), 60)]
    panes = {"AFM": [(16, 29), (43, 110), (5, 10)]}
    lines = user_pc_estimate(moves, panes, ratio=2.2, limit=150)
    assert "最慢 切到 AFM 約 158 ms" in lines[0] and "⚠" in lines[0], lines
    assert len(lines) == 2 and "AFM" in lines[1] and "3 次的中位數" in lines[1] and "149 個元件" in lines[1]


def test_one_slow_outlier_is_not_flagged():
    moves = [(("A", "B"), 167), (("C", "B"), 50), (("D", "B"), 52)]
    ok = user_pc_estimate(moves, ratio=2.2)
    assert len(ok) == 1 and "✓" in ok[0] and "114 ms" in ok[0], ok
    assert user_pc_estimate([]) == [] and user_pc_estimate([((None, "A"), 5)]) == []
    two = user_pc_estimate([(("A", "B"), 60), (("C", "B"), 80)], ratio=2.0)
    assert "140 ms" in two[0]


def test_defaults():
    assert 1.5 <= USER_PC_RATIO <= 3 and USER_PC_LIMIT == 150
