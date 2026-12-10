"""v0.62：自我測試最後列「最花時間的 5 項」、收更新時寫「預計還要幾分鐘」。"""
from magic import selftest as S


def test_slowest_and_eta():
    rec = [("gui:_gui_a", 30.0, 10.0, "A"), ("gui:_gui_b", 5.0, 5.0, "B"), ("check:c", 50.0, 15.0, "C"),
           ("gui:_gui_a", 4.0, 4.0, "A"), ("check:d", 1.0, 1.0, "D"), ("gui:_gui_e", 2, 2, "E"), ("gui:_gui_f", 3, 3, "F")]
    top = S.slowest(rec, 5)
    assert [l for _s, l in top] == ["C", "A", "B", "F", "E"] and top[1][0] == 14.0
    assert S.eta_minutes(0, 0, 10) is None
    assert abs(S.eta_minutes(600, 120, 120) - 8.0) < 1e-9          # 和上次一樣快：剩 480 秒
    assert abs(S.eta_minutes(600, 120, 240) - 16.0) < 1e-9         # 這次慢一倍
    assert abs(S.eta_minutes(600, 120, 1200) - 16.0) < 1e-9        # 最多算慢 2 倍
    assert S.eta_minutes(600, 700, 700) == 0.0
    assert S.eta_text(0.4) == "不到 1 分鐘" and S.eta_text(6.6) == "約 7 分鐘" and S.eta_text(None) == ""


def test_times_roundtrip(tmp_path):
    rec = [("gui:_gui_a", 30.0, 10.0, "A"), ("gui:_gui_a", 4.0, 4.0, "A"), ("check:c", 50.0, 15.0, "C")]
    S.save_times(str(tmp_path), rec)
    assert S.load_times(str(tmp_path)) == {"gui:_gui_a": 14.0, "check:c": 15.0}
    assert S.load_times(str(tmp_path / "nope")) == {}


def test_gui_tests_are_timed():
    assert getattr(S._gui_flake, "__wrapped__", None) is not None
    assert getattr(S._gui_in_traceback, "__wrapped__", None) is None     # 不是測試的不包
    S.eta_reset(None, {"gui:_gui_x": 3.0})
    t0 = S._eta_begin()
    t1 = S._eta_begin()
    S._eta_end("gui:_gui_inner", t1, "inner")
    S._eta_end("gui:_gui_x", t0, "x")
    keys = [r[0] for r in S._ETA["rec"]]
    assert keys == ["gui:_gui_inner", "gui:_gui_x"] and S._ETA["done"] == 3.0
    assert S._ETA["rec"][1][2] <= S._ETA["rec"][1][1]                  # 外層「自己花的」扣掉裡面的
    S._ETA["on"] = False


def test_already_tested_and_receive_eta(tmp_path):
    """v0.62：同一個 commit 在這台電腦完整測過 → 收更新不用重跑；整個收更新還要幾分鐘。"""
    import json
    import time
    from magic import updater as U
    p = str(tmp_path / "selftest_passed.json")
    assert U.already_tested("abc", path=p) is None
    U.mark_tested("abc", "0.62.0", path=p)
    rec = U.already_tested("abc", path=p)
    assert rec and rec["version"] == "0.62.0"
    assert U.already_tested("def", path=p) is None and U.already_tested("", path=p) is None
    assert U.already_tested("abc", path=p, now=time.time() + 15 * 86400) is None     # 太久以前的不算
    (tmp_path / "selftest_times.json").write_text(json.dumps({"total": 480, "items": {}}), encoding="utf-8")
    assert abs(U.local_test_minutes(str(tmp_path)) - 8.5) < 1e-9
    assert U.local_test_minutes(str(tmp_path / "no")) is None
    assert U.cloud_minutes_in("還剩 Windows、Mac（約 3 分鐘）") == 3.0
    assert U.cloud_minutes_in("還剩 Mac（不到 1 分鐘）") == 1.0 and U.cloud_minutes_in("快好了") == 0.25
    assert U.cloud_minutes_in("全部通過") is None
