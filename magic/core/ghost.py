"""還沒有圖時，圖區畫的淡淡示意（v0.126.0）：
‧ waiting()：正在讀、正在算 → 圖的「骨架」（座標軸、刻度、一條淡線），位置和等一下的圖差不多，換上去不會跳。
‧ idle()：還沒選資料 → 小圓點底紋上一條這台機台常見的曲線，下面寫要做什麼。
只畫線和點（不建座標軸：fig.axes 是空的 = 還沒有圖，很多地方靠這個判斷），顏色是底色加一點點字的顏色，四種外觀都看得出來又不搶眼。"""
from __future__ import annotations

import numpy as np

SMALL_PX = 250               # 圖區比這個矮：只寫字


def _mix(fig, ink, t):
    from matplotlib.colors import to_rgb
    a, b = np.array(to_rgb(fig.get_facecolor())), np.array(to_rgb(ink))
    return tuple(a + (b - a) * t)


def shape(key, n=160):
    """這台機台常見的曲線：x、y 都是 0–1。"""
    x = np.linspace(0, 1, n)
    if key == "PPMS":                                      # R–T：低溫是 0，過了 Tc 往上
        y = 0.12 + (0.42 + 0.38 * x) / (1 + np.exp(-(x - 0.3) * 45))
    elif key == "SQUID":                                   # M–T：低溫抗磁
        y = 0.82 - 0.66 / (1 + np.exp((x - 0.36) * 26))
    elif key == "Raman":                                   # G、2D
        y = 0.14 + 0.36 / (1 + ((x - 0.3) / 0.018) ** 2) + 0.7 / (1 + ((x - 0.74) / 0.03) ** 2)
    elif key == "AFM":                                     # 台階
        y = 0.25 + 0.45 / (1 + np.exp(-(x - 0.32) * 60)) - 0.45 / (1 + np.exp(-(x - 0.7) * 60))
    else:                                                  # 蝕刻深度對時間
        y = 0.12 + 0.72 * x
    return x, y


def _line(fig, x, y, c, lw, **kw):
    from matplotlib.lines import Line2D
    fig.add_artist(Line2D(x, y, transform=fig.transFigure, color=c, lw=lw, solid_capstyle="round", **kw))


def _tall(fig):
    return fig.get_figheight() * fig.dpi >= SMALL_PX


def waiting(fig, key, ink, title, detail=""):
    x0, x1, y0, y1 = 0.09, 0.97, 0.14, 0.95
    axis, soft = _mix(fig, ink, 0.16), _mix(fig, ink, 0.09)
    if _tall(fig):
        _line(fig, [x0, x0, x1], [y1, y0, y0], axis, 1.0)
        for k in range(1, 5):
            t = k / 5
            _line(fig, [x0 + (x1 - x0) * t - 0.014, x0 + (x1 - x0) * t + 0.014], [y0 - 0.045] * 2, soft, 6)      # 刻度的字
            _line(fig, [x0 - 0.045, x0 - 0.022], [y0 + (y1 - y0) * t] * 2, soft, 6)
        x, y = shape(key)
        _line(fig, x0 + (x1 - x0) * (0.03 + 0.94 * x), y0 + (y1 - y0) * (0.04 + 0.7 * y), soft, 3)
    fig.text(0.53, 0.9, title, ha="center", va="top", fontsize=12, color=_mix(fig, ink, 0.75), weight="bold")
    if detail:
        fig.text(0.53, 0.84, detail, ha="center", va="top", fontsize=9.5, color=_mix(fig, ink, 0.55))


def idle(fig, key, ink):
    """→ (標題的 y, 說明的 y)；太矮時不畫、字放中間。"""
    if not _tall(fig):
        return 0.56, 0.44
    w, h = fig.get_figwidth() * fig.dpi, fig.get_figheight() * fig.dpi
    bw, bh = min(0.7, 340 / w), min(0.36, 150 / h)
    x0, y0 = 0.5 - bw / 2, 0.5
    nx, ny = max(2, int(bw * w / 17)), max(2, int(bh * h / 17))
    gx, gy = np.meshgrid(x0 + bw * np.arange(nx + 1) / nx, y0 + bh * np.arange(ny + 1) / ny)
    _line(fig, gx.ravel(), gy.ravel(), _mix(fig, ink, 0.17), 0, marker="o", ms=1.6, mew=0)
    x, y = shape(key)
    _line(fig, x0 + bw * (0.04 + 0.92 * x), y0 + bh * (0.06 + 0.86 * y), _mix(fig, ink, 0.3), 2.2)
    return 0.41, 0.33
