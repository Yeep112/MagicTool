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
    assert len(ok) == 1 and "✓" in ok[0] and "112 ms" in ok[0], ok      # 167 比中位數慢 3 倍以上：不算 → (50+52)/2 × 2.2
    assert user_pc_estimate([]) == [] and user_pc_estimate([((None, "A"), 5)]) == []
    two = user_pc_estimate([(("A", "B"), 60), (("C", "B"), 80)], ratio=2.0)
    assert "140 ms" in two[0]


def test_defaults():
    assert 1.5 <= USER_PC_RATIO <= 3 and USER_PC_LIMIT == 150


def test_ratio_from_speed_baseline():
    from magic.selftest import user_pc_ratio
    r, why = user_pc_ratio(20.0, baseline=50.0, scale=1.0)
    assert abs(r - 2.5) < 1e-9 and "50.0" in why and "20.0" in why
    r, _ = user_pc_ratio(13.8, baseline=110.0, scale=0.45)     # 2026-12-14 的實際數字 → 約 3.6 倍
    assert 3.3 < r < 3.9
    assert user_pc_ratio(1.0, baseline=100.0, scale=1.0)[0] == 8.0          # 限制在 1.2–8
    assert user_pc_ratio(100.0, baseline=50.0, scale=1.0)[0] == 1.2
    assert user_pc_ratio(None, baseline=50.0, scale=1.0)[0] == USER_PC_RATIO   # 雲端沒量到：固定倍數
    assert user_pc_ratio(20.0, baseline=0, scale=1.0)[0] == USER_PC_RATIO
    lines = user_pc_estimate([(("A", "B"), 50)], ratio=2.5, why="你電腦的速度基準 50.0 ms ÷ 這台雲端 20.0 ms")
    assert "× 2.5" in lines[0] and "速度基準" in lines[0]


def test_baseline_file_is_valid():
    import json
    import os
    import magic
    p = os.path.join(os.path.dirname(magic.__file__), "perf_baseline.json")
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    assert float(d["user_bench_ms"]) >= 0 and 0.1 <= float(d.get("scale", 1)) <= 2


def test_page_medians_skip_stalls():
    from magic.selftest import page_medians
    moves = [(("A", "B"), 40), (("C", "B"), 280), (("D", "B"), 44), (("B", "E"), 60), (("A", "E"), 62),
             (("C", "E"), 58), ((None, "A"), 0)]
    meds = dict(page_medians(moves))
    assert meds == {"B": 42.0, "E": 60.0}, meds                  # 280 是偶發卡住（> 3 × 中位數）
    slow = dict(page_medians([(("A", "B"), 300), (("C", "B"), 310)]))
    assert slow == {"B": 305.0}                                  # 全部都慢就照算
