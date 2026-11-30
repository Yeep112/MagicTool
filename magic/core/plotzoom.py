"""matplotlib 子圖的放大縮小（不需要 Tk，介面在 magic/gui/zoom.py）。"""
from __future__ import annotations

import weakref

import numpy as np

STEP = 1.25                 # 滾一格放大 / 縮小 1.25 倍
_HOME = weakref.WeakKeyDictionary()      # 子圖 → (原本的 x 範圍, y 範圍, 資料範圍)


def _zoom_lim(lo, hi, c, f, scale):
    if scale == "log" and lo > 0 and hi > 0 and c > 0:
        lo, hi, c = np.log10(lo), np.log10(hi), np.log10(c)
        return 10 ** (c - (c - lo) * f), 10 ** (c + (hi - c) * f)
    return c - (c - lo) * f, c + (hi - c) * f


def _span(lo, hi, scale):
    if scale == "log" and lo > 0 and hi > 0:
        return abs(np.log10(hi) - np.log10(lo))
    return abs(hi - lo)


def zoom_axes(ax, x, y, f):
    """以 (x, y) 為中心把子圖的範圍乘上 f（< 1 放大、> 1 縮小）。縮到比原本大就回到原本的範圍。
    回傳 True = 現在是原本的範圍（沒有放大）。"""
    data = tuple(np.round(ax.dataLim.bounds, 12))
    home = _HOME.get(ax)
    if home is None or home[2] != data:                 # 第一次縮放，或圖重畫過了：現在的範圍當作原本
        home = (ax.get_xlim(), ax.get_ylim(), data)
        _HOME[ax] = home
    (hx0, hx1), (hy0, hy1) = home[0], home[1]
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    xs, ys = ax.get_xscale(), ax.get_yscale()
    nx0, nx1 = _zoom_lim(x0, x1, x, f, xs)
    ny0, ny1 = _zoom_lim(y0, y1, y, f, ys)
    if f > 1 and (_span(nx0, nx1, xs) >= _span(hx0, hx1, xs) * 0.999 or
                  _span(ny0, ny1, ys) >= _span(hy0, hy1, ys) * 0.999):
        ax.set_xlim(hx0, hx1)
        ax.set_ylim(hy0, hy1)
        return True
    ax.set_xlim(nx0, nx1)
    ax.set_ylim(ny0, ny1)
    return False


def reset_axes(ax):
    home = _HOME.get(ax)
    if home is not None:
        ax.set_xlim(*home[0])
        ax.set_ylim(*home[1])
