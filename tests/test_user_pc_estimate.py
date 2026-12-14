"""v0.64：雲端 Windows 的切換時間換算成使用者電腦的速度（只提醒），收更新前就知道哪一頁可能超過 150 ms。"""
from magic.selftest import USER_PC_LIMIT, USER_PC_RATIO, user_pc_estimate


def test_estimate_flags_pages_over_limit():
    moves = [((None, "Samples"), 10), (("Samples", "AFM"), 73), (("Etching", "AFM"), 60),
             (("AFM", "Raman"), 55), (("Raman", "PPMS"), 40)]
    panes = {"AFM": [(16, 29), (43, 110), (5, 10)]}
    lines = user_pc_estimate(moves, panes, ratio=2.2, limit=150)
    assert "最慢 切到 AFM（從 Samples）約 161 ms" in lines[0] and "⚠" in lines[0]
    assert len(lines) == 2 and "AFM" in lines[1] and "149 個元件" in lines[1]   # 同一頁只列最慢的一次
    ok = user_pc_estimate([(("A", "B"), 50)], ratio=2.2)
    assert len(ok) == 1 and "✓" in ok[0] and "110 ms" in ok[0]
    assert user_pc_estimate([]) == [] and user_pc_estimate([((None, "A"), 5)]) == []


def test_defaults():
    assert 1.5 <= USER_PC_RATIO <= 3 and USER_PC_LIMIT == 150
