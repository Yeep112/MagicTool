"""Ctrl + 滾輪放大縮小圖（以滑鼠為中心；縮回原本的範圍就停住；對數座標也可以）。"""
import matplotlib

matplotlib.use("Agg")
import numpy as np                       # noqa: E402
from matplotlib.figure import Figure    # noqa: E402

from magic.core import plotzoom as Z    # noqa: E402


def _ax(log=False):
    fig = Figure()
    ax = fig.add_subplot()
    x = np.linspace(1, 100, 50)
    ax.plot(x, x ** 2)
    if log:
        ax.set_xscale("log")
        ax.set_yscale("log")
    ax.set_xlim(1, 100)
    ax.set_ylim(1, 1e4)
    return ax


def test_zoom_in_keeps_point_under_mouse():
    ax = _ax()
    assert not Z.zoom_axes(ax, 20, 2000, 1 / Z.STEP)
    (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
    assert abs((x1 - x0) - 99 / Z.STEP) < 1e-9
    assert abs((20 - x0) / (x1 - x0) - 19 / 99) < 1e-9          # 滑鼠下的那一點位置不變
    assert abs((2000 - y0) / (y1 - y0) - 1999 / 9999) < 1e-9


def test_zoom_out_stops_at_home():
    ax = _ax()
    for _ in range(3):
        Z.zoom_axes(ax, 50, 5000, 1 / Z.STEP)
    at_home = False
    for _ in range(6):
        at_home = Z.zoom_axes(ax, 10, 100, Z.STEP)
    assert at_home and ax.get_xlim() == (1, 100) and ax.get_ylim() == (1, 1e4)


def test_log_axes():
    ax = _ax(log=True)
    Z.zoom_axes(ax, 10, 100, 1 / Z.STEP)
    x0, x1 = ax.get_xlim()
    assert x0 > 1 and x1 < 100 and abs(np.log10(x1 / x0) - 2 / Z.STEP) < 1e-9


def test_redraw_resets_home():
    """頁面重畫（資料變了）：新的範圍當作原本，不會縮回舊的範圍。"""
    ax = _ax()
    Z.zoom_axes(ax, 50, 5000, 1 / Z.STEP)
    ax.clear()
    ax.plot([0, 1000], [0, 10])
    ax.set_xlim(0, 1000)
    ax.set_ylim(0, 10)
    Z.zoom_axes(ax, 500, 5, 1 / Z.STEP)
    assert Z.zoom_axes(ax, 500, 5, Z.STEP * Z.STEP) and ax.get_xlim() == (0, 1000)
