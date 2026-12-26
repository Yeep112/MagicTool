"""v0.112.0：很多檔案的清單不卡、流暢度重量一次（門檻不變）、開設計檔時大照片在背景讀、三頁的複製圖。全部用編的資料。"""
import os

import pytest


# ---------------------------------------------------------------------------------------------- 檔名：每個字只量一次
def test_many_file_names_ask_tk_once_per_character():
    """v0.111.0 每個檔名整串一直量：300 個檔要問 Tk 約 2700 次，清單每次更新卡 1.9 秒。"""
    from magic.core.panes import char_measure, fit_middle
    calls = []
    tk_measure = lambda s: calls.append(s) or 7 * len(s)            # noqa: E731
    m = char_measure(tk_measure)
    names = [f"hBN_graphene_TaS2_cooldown{i:04d}_sampleA_RT_field_sweep_2K.dat" for i in range(3000)]
    short = [fit_middle(m, n, 200) for n in names]
    assert len(calls) <= 70, f"問了 Tk {len(calls)} 次"
    assert short[:50] == [fit_middle(tk_measure, n, 200) for n in names[:50]], "結果要和整串量的一樣"


# ---------------------------------------------------------------------------------------------- 流暢度：重量一次
def _run(first, second, usual=110.0, limit=150.0):
    from magic.selftest import remeasure_if_slow
    n, waited = [], []
    got = remeasure_if_slow(lambda: n.append(1) or second, first, usual, limit, wait=waited.append)
    return got, len(n), len(waited)


def _blocked(bench, worst, usual=110.0, limit=150.0):
    from magic.core.perfhist import BUSY, BUSY_CAP
    return worst > limit * (min(bench / usual, BUSY_CAP) if bench > usual * BUSY else 1.0)


def test_slow_pc_then_normal_passes():
    got, n, w = _run((311, 232), (115, 90))                          # 使用者 12/26 15:18 的數字
    assert (n, w) == (1, 1) and got["worst"] == (232, 90) and not _blocked(115, 90)


def test_slow_twice_is_still_blocked_and_measured_only_once_more():
    got, n, _w = _run((311, 232), (305, 240))
    assert n == 1 and got["worst"][1] == 240 and _blocked(305, 240)


def test_heavy_page_is_still_blocked():
    got, n, _w = _run((112, 190), (110, 80))                         # 電腦不慢、頁面真的變重：不重量、照樣擋
    assert got is None and n == 0 and _blocked(112, 190)
    got, n, _w = _run((311, 400), (112, 190))                        # 電腦慢的時候碰巧蓋住：恢復之後量到還是重
    assert n == 1 and _blocked(*[got[k][1] for k in ("bench", "worst")])


def test_no_remeasure_when_it_passed_or_nothing_to_compare():
    assert _run((311, 200), (1, 1))[:2] == (None, 0)                 # 沒超過換算後的門檻（225）
    assert _run((311, 232), (1, 1), usual=None)[:2] == (None, 0)     # 雲端、第一次：沒有平常的速度可以比
    assert _run((None, 232), (1, 1))[:2] == (None, 0)


def test_second_result_replaces_the_first_even_if_worse():
    got, _n, _w = _run((311, 226), (300, 260))
    assert got["worst"][1] == 260, "不能挑比較好的那一次"


def test_wait_stops_when_better_or_time_is_up():
    from magic.selftest import wait_pc_better
    t = [0.0]
    sl = lambda s: t.__setitem__(0, t[0] + s)                        # noqa: E731
    vals = iter([300, 280, 120, 90])
    assert wait_pc_better(lambda: next(vals), lambda b: b < 150, sleep=sl, clock=lambda: t[0]) == 120 and t[0] == 90
    t[0] = 0.0
    assert wait_pc_better(lambda: 300, lambda b: b < 150, sleep=sl, clock=lambda: t[0]) == 300 and t[0] == 300


def test_limits_did_not_move():
    from magic.core import perfhist
    from magic.selftest import PC_SLOW
    assert perfhist.BUSY_CAP == 1.5 and perfhist.BUSY == 1.25 and PC_SLOW == 1.5


# ---------------------------------------------------------------------------------------------- 開軟體的紀錄
def test_startup_summary_says_it_is_not_from_this_receive(tmp_path):
    from magic.gui import startup_trace as ST
    p = tmp_path / "startup.log"
    p.write_text(ST.HEAD + "2026-12-26 09:30:00　v0.110.0\n  前 20 秒最長卡住：4482 ms（App._prebuild）\n"
                 "   19.35 s   4482 ms  建好 Flake 頁\n", encoding="utf-8")
    line = next(x for x in ST.last_summary(str(p)) if "最長卡住" in x)
    assert "12-26 09:30" in line and "v0.110.0" in line and "不是這次收更新量的" in line


# ---------------------------------------------------------------------------------------------- 照片、複製圖
def test_shrink_keeps_small_photos_and_reports_factor():
    from PIL import Image

    from magic.gui.flake_page import _shrink
    im = Image.new("RGB", (400, 300))
    assert _shrink(im, 1000) == (im, 1.0)
    small, f = _shrink(im, 100)
    assert small.size == (100, 75) and f == pytest.approx(4.0)


def test_scale_bar_is_a_round_number():
    from magic.gui.flake_shot import bar_length
    for wide in (0.7, 13, 90, 480, 3000, 9000):
        L = bar_length(wide)
        assert wide / 6 * 0.99 <= L <= wide / 2.3 and str(f"{L:e}")[0] in "125"
    assert bar_length(0) == 0.0


def test_copy_from_reports_and_never_raises(monkeypatch):
    from PIL import Image

    from magic.gui import clip, tips
    said = []

    class App:
        class root:
            winfo_id = staticmethod(lambda: 0)
        status = staticmethod(lambda msg, kind="info", **k: said.append((msg, kind)))
    monkeypatch.setattr(tips, "mark_used", lambda *a, **k: None)
    assert clip.copy_from(App, lambda: None) is False and "還沒有圖" in said[-1][0]
    assert clip.copy_from(App, lambda: 1 / 0, "請用「匯出圖」") is False and "匯出圖" in said[-1][0]
    monkeypatch.setattr(clip, "copy_image", lambda im, **k: (True, f"{im.size}"))
    assert clip.copy_from(App, lambda: Image.new("RGB", (3, 2))) is True and said[-1] == ("(3, 2)", "ok")


def test_flake_copy_never_grabs_the_screen():
    """複製的是重畫的圖，不是擷取螢幕（擷取螢幕會把別的視窗、通知一起拍進去）。"""
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "magic", "gui")
    for name in ("flake_shot.py", "clip.py"):
        src = open(os.path.join(root, name), encoding="utf-8").read()
        assert "ImageGrab" not in src and "BitBlt" not in src, name
