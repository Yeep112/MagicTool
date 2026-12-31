"""v0.126.0：檔名標籤、下拉選單打字找、換行平均、± 那一欄、圖區的骨架。"""
import pytest

from magic.core import filetags as FT


def test_common_words():
    names = [f"901_RT_{i:03d}.dat" for i in range(6)] + [f"902_RH_2K_{i}.dat" for i in range(4)] + ["20251201_x.dat"]
    got = dict(FT.common(names))
    assert got["901"] == 6 or got["RT"] == 6, got
    assert "20251201" not in got and "x" not in got and "dat" not in got
    assert len(got) == len({frozenset(n for n in names if w.lower() in n.lower()) for w in got}), "同一批檔案只留一個"
    for w, n in got.items():
        assert n == sum(w.lower() in f.lower() for f in names), "標籤的數字 = 點下去剩幾個"
    assert FT.common(names[:5]) == [], "檔案少：不用"
    assert FT.common([f"same_{i}.dat" for i in range(20)]) == [], "每個檔都有的字沒有用"
    assert ("MoS2", 5) in FT.common([f"MoS2_{i}.txt" for i in range(5)] + [f"hBN_{i}.txt" for i in range(5)]), "照檔名的大小寫"


def test_toggle_keeps_what_was_typed():
    assert FT.toggle("", "RT") == "RT" and FT.toggle("901 rt", "RT") == "901" and FT.toggle("901", "RT") == "901 RT"
    assert FT.active("901 rt", "RT") and not FT.active("901rt", "RT")


def test_dropdown_match():
    pytest.importorskip("tkinter")
    from magic.gui.combo_find import match
    v = ["Temperature (K)", "Magnetic Field (Oe)", "Bridge 1 Resistance", "Bridge 2 Resistance"]
    assert match(v, "b") == 2 and match(v, "b", 3) == 3 and match(v, "RES") == 2 and match(v, "field") == 1
    assert match(v, "zzz") is None and match([], "a") is None and match(v, " ") is None


def test_balanced_lines():
    from magic.gui.cjk_wrap import balanced, wrap
    t = "還沒有紀錄檔：下面是依資料夾與試算表自動產生的初版，按「建立紀錄檔」存起來。"
    w = len(t) - 4
    assert len(wrap(t, w, len).split("\n")[1]) <= 6
    a, b = balanced(t, w, len).split("\n")
    assert a.endswith("，") and b.startswith("按「") and a + b == t and max(len(a), len(b)) <= w
    assert balanced("短的", 20, len) == "短的" and balanced(t, 12, len) == wrap(t, 12, len), "一行、三行以上照舊"
    s = "一二三四五六七八九十，" * 2
    assert balanced(s, 14, len) == wrap(s, 14, len), "本來就差不多長：不動"


def test_small_errors_are_not_cut():
    pytest.importorskip("tkinter")
    from magic.gui.records_panel import short_err
    assert [short_err(v) for v in (0.0331, 0.00038, 0.00001, 0.0)] == ["0.033", "0.0004", "<0.0001", "0"]


@pytest.mark.parametrize("key", ["PPMS", "SQUID", "Raman", "AFM", "Etching"])
def test_ghost_is_not_a_plot(key):
    from matplotlib.figure import Figure

    from magic.core import ghost
    x, y = ghost.shape(key)
    assert 0 <= y.min() and y.max() <= 1
    for face in ("#ffffff", "#181b21"):
        f = Figure(figsize=(7, 5), dpi=100, facecolor=face)
        ghost.waiting(f, key, "#888888", "正在計算…")
        ghost.idle(f, key, "#888888")
        assert not f.axes and f.artists or f.lines
    assert ghost.idle(Figure(figsize=(7, 2), dpi=100), key, "#000000") == (0.56, 0.44), "很矮：只寫字"


def test_scipy_is_loaded_by_one_thread_at_a_time(monkeypatch):
    """第一張圖和背景載入同時第一次用 scipy：後來的要等先來的載完（以前偶爾會拿到載入到一半的模組）。"""
    import builtins
    import threading
    import time

    from magic.core import libs
    monkeypatch.setattr(libs, "_done", False)
    real, inside, most = builtins.__import__, [0], [0]

    def slow(name, *a, **k):
        if name.startswith("scipy."):
            inside[0] += 1
            most[0] = max(most[0], inside[0])
            time.sleep(0.02)
            inside[0] -= 1
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", slow)
    done = []
    ts = [threading.Thread(target=lambda: (libs.ensure(), done.append(libs._done))) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert done == [True] * 5 and most[0] == 1, (done, most)


def test_background_work_goes_through_the_loader():
    import inspect

    pytest.importorskip("tkinter")
    from magic.gui import app, page
    src = inspect.getsource(app.App.submit) + inspect.getsource(app.App.start_background)
    assert "libs.ensure()" in src and "libs.wait_if_loading()" in src and "import scipy" not in src
    assert "sci=not records" in inspect.getsource(page)
