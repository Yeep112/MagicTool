"""v0.117.0：最重要的數字放在標題右邊、五個分析補上重點數字、長說明只留第一句、背景在算時畫圖不會被拖慢。"""
import os
import sys
import threading
import time

import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ------------------------------------------------------------------------------------------ 背景在算、主執行緒在畫圖
@pytest.fixture
def share(monkeypatch):
    from magic.core import gilshare as G
    monkeypatch.setattr(G, "MANY", 0.002)                    # Linux 上兩種間隔一樣：分開才看得出用的是哪一種
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    was = G._on
    G.uninstall()
    G.install()
    yield G
    G.uninstall()
    if was:
        G.install()


def _iv():
    return round(sys.getswitchinterval(), 6)


def test_drawing_does_not_use_the_shortest_interval(share):
    """最短的間隔會讓背景那一條一直把鎖要回去：Windows 上 250 ms 的圖要畫 1.2 秒（v0.115.0）。"""
    G = share
    assert _iv() == G.SOLO
    with G.drawing():
        assert _iv() == G.MANY
        with G.drawing():
            pass
        assert _iv() == G.MANY, "裡面那一層結束，外面還在畫"
        with G.working():
            assert _iv() == G.MANY
        assert _iv() == G.MANY
    assert _iv() == G.SOLO and G._main == 0
    with pytest.raises(ValueError):                          # 畫圖出錯也要還原
        with G.drawing():
            raise ValueError
    assert _iv() == G.SOLO and G._free.is_set()


def test_drawing_in_a_background_thread_changes_nothing(share):
    """存圖、整批在背景畫圖：不是主執行緒，不算。"""
    G, seen = share, []

    def work():
        with G.drawing():
            seen.append((_iv(), G._main, G._free.is_set()))
    t = threading.Thread(target=work)
    t.start()
    t.join(5)
    assert seen == [(G.SOLO, 0, True)]


def test_small_pictures_wait_until_the_figure_is_drawn(share):
    G, done = share, []

    def work():
        G.give_way(5)
        done.append(time.perf_counter())
    t0 = time.perf_counter()
    G.give_way(5)
    assert time.perf_counter() - t0 < 0.5, "沒有在畫圖就不用等"
    with G.drawing():
        t = threading.Thread(target=work)
        t.start()
        time.sleep(0.15)
        assert not done
        end = time.perf_counter()
    t.join(5)
    assert done and done[0] >= end
    with G.drawing():
        t0 = time.perf_counter()
        th = threading.Thread(target=lambda: G.give_way(0.1))
        th.start()
        th.join(5)
        assert time.perf_counter() - t0 < 2, "最多等一下，不會一直卡著"
    with open(os.path.join(ROOT, "magic/gui/list_thumbs.py"), encoding="utf-8") as fh:
        assert "gilshare.give_way()" in fh.read()
    for p, what in (("magic/gui/figure_panel.py", "gilshare.drawing()"), ("magic/gui/page.py", "gilshare.drawing()")):
        with open(os.path.join(ROOT, p), encoding="utf-8") as fh:
            assert what in fh.read(), p


# ------------------------------------------------------------------------------------------ 長說明
def test_first_part():
    from magic.gui.widgets import first_part
    assert first_part("短的") == "短的"
    assert first_part("只有一句話，沒有別的。") == "只有一句話，沒有別的。"
    a = "扣背景後找 G、2D 峰，算出比值。選好幾個檔案時會畫在一起比較，也列成表。"
    assert first_part(a) == "扣背景後找 G、2D 峰，算出比值"
    b = "照片裡的金色 marker（也可以是 pad；形狀要一樣）和範本比對，三個點自動填好；對不上再用下面的三點手動對位。"
    assert first_part(b).endswith("自動填好"), "括號裡面的分號不算"
    assert first_part("第一句話夠長了的樣子。再短") == "第一句話夠長了的樣子。再短", "後面剩不多就不用收"
    assert first_part(None) == "" == first_part("")


def test_every_analysis_help_starts_with_what_it_does():
    """收起來只看得到第一句：第一句要說得出它在做什麼（不能太短，也不能還是一大段）。"""
    from magic.core.registry import load_analyses
    from magic.gui.widgets import first_part
    for key, items in load_analyses().items():
        for a in items:
            s = first_part(a.help)
            assert 8 <= len(s) <= 140, (key, a.name, len(s), s)


# ------------------------------------------------------------------------------------------ 重點數字
def test_curie_weiss_does_not_claim_a_sign_it_cannot_see():
    from magic.squid.curie_weiss import tendency
    assert tendency(-20, 1.5) == "反鐵磁傾向" and tendency(30, 2) == "鐵磁傾向" and tendency(0.3, 0.1) == "接近 0"
    assert "看不出" in tendency(-1.53, 1.9e4) and "看不出" in tendency(8, 5)
    assert tendency(-20) == "反鐵磁傾向", "沒有誤差時照舊"


def test_compare_shows_the_highest_and_the_lowest():
    from types import SimpleNamespace as N

    from magic.core import qd
    a, b, c = N(label="A"), N(label="B"), N(label="C")
    rows = [dict(item=a, tc=7.0, res={"ok": True}), dict(item=a, tc=7.2, res={"ok": True}), dict(item=b, tc=3.4, res={"ok": True}),
            dict(item=c, tc=float("nan"), res={"ok": False})]
    assert qd.best_card(rows) == [("最高 Tc", "7.1 K", "A"), ("最低 Tc", "3.4 K", "B")]
    assert qd.best_card(rows[:2]) == [] == qd.best_card([])


def test_etching_numbers():
    import pandas as pd

    from magic.etching.trend import trend_card
    df = pd.DataFrame({"#": [1, 2, 3], "DateTime_parsed": pd.to_datetime(["2026-01-03", "2026-01-09", "2026-01-05"])})
    y = np.array([0.5, 0.8, 1.1])
    got = trend_card(df, [("R", y, y * 0)], np.array([False, True, False]))
    assert got == [("最近一筆", "≥ 0.8 nm/s", "#2（蝕穿，下限）"), ("範圍", "0.5–1.1 nm/s", "3 筆")], "最近 = 日期最晚的，不是最後一列；蝕穿的只是下限"
    got = trend_card(df.assign(DateTime_parsed=pd.NaT), [("R", np.array([0.5, 0.8, np.nan]), y)], np.zeros(3, bool))
    assert got[0] == ("最近一筆", "0.8 nm/s", "#2"), "沒有日期就用最後一筆有數值的"
    assert trend_card(df, [("R", y * np.nan, y)], np.zeros(3, bool)) == []


def test_analyses_that_give_numbers_put_them_on_top(tmp_path):
    """有算出數字的分析，最重要的幾個要給 card（標題右邊的大字）；每一格都要短，窄的欄位才放得下。"""
    from magic.runner import run
    from magic.testdata import write_all
    paths = write_all(str(tmp_path))
    csv = str(paths["etching"])      # 資料夾裡不只一個 csv；iterdir 的順序每台電腦不一樣，會拿到別的那個（v0.127.0）
    for name in ("蝕刻速率趨勢", "條件比較（平均 ± 標準差）", "多時間線性擬合"):
        _f, res = run("Etching", name, csv)
        assert res.card, name
        for label, value, note in res.card:
            assert value and len(value) <= 24 and len(label) <= 24 and len(note) <= 30, (name, label, value, note)
    assert paths
