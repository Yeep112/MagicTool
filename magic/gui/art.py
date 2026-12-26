"""首頁的圖（v0.106.0）：薄片大圖（assets/hero.jpg，tools/make_art.py 產生）和六張卡片的插圖。

插圖是深色的「螢幕」上一條亮線，顏色就是那一頁的干涉色；用 Pillow 畫 3 倍大再縮小（Tk 畫布自己畫的線在 Windows 上有鋸齒）。
"""
from __future__ import annotations

import functools
import math
import os

from .colors import mix, to_rgb

SS = 3
INK = "#231d3a"
HOT = "#ff9d7a"                                              # 圖裡要人看的那一點
ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets")


def _lanczos():
    from PIL import Image
    return getattr(getattr(Image, "Resampling", Image), "LANCZOS")


@functools.lru_cache(maxsize=1)
def _hero_file():
    from PIL import Image
    try:
        with Image.open(os.path.join(ASSETS, "hero.jpg")) as im:
            return im.convert("RGB")
    except OSError:                                          # 圖不見了：素色
        return Image.new("RGB", (1360, 300), "#5b4f94")


def hero(w, h):
    """w × h 的大圖：照比例放滿，切掉的是上下和左邊（右邊的薄片留著）。"""
    im = _hero_file()
    k = max(w / im.width, h / im.height)
    cw, ch = min(im.width, w / k), min(im.height, h / k)
    x1, y0 = im.width, (im.height - ch) / 2
    return im.resize((int(w), int(h)), _lanczos(), box=(x1 - cw, y0, x1, y0 + ch), reducing_gap=2.0)


class _Pic:
    def __init__(self, w, h, color):
        from PIL import Image, ImageDraw
        self.w, self.h, self.c = w, h, color
        self.im = Image.new("RGB", (w * SS, h * SS), INK)
        self.d = ImageDraw.Draw(self.im)
        self.u = h / 104.0                                   # 粗細跟著圖的高度

    def grid(self):
        c = to_rgb(mix(INK, "#ffffff", 0.07))
        for k in range(1, 8):
            x = self.w * k / 8 * SS
            self.d.line([x, 0, x, self.h * SS], fill=c, width=SS)
        for k in range(1, 4):
            y = self.h * k / 4 * SS
            self.d.line([0, y, self.w * SS, y], fill=c, width=SS)

    def line(self, p, c=None, w=2.4):
        q = [(x * SS, y * SS) for x, y in p]
        ww = w * self.u * SS
        self.d.line(q, fill=to_rgb(c or self.c), width=max(1, int(ww)), joint="curve")
        for x, y in (q[0], q[-1]):
            self.d.ellipse([x - ww / 2, y - ww / 2, x + ww / 2, y + ww / 2], fill=to_rgb(c or self.c))

    def curve(self, f, c=None, w=2.4, n=260, x0=0.06, x1=0.94, fill=0.0):
        p = [(self.w * (x0 + (x1 - x0) * k / n), self.h * (0.88 - 0.74 * f(k / n))) for k in range(n + 1)]
        if fill:                                             # 線下面淡淡的一層
            self.d.polygon([(x * SS, y * SS) for x, y in p] + [(p[-1][0] * SS, self.h * SS), (p[0][0] * SS, self.h * SS)], fill=to_rgb(mix(INK, c or self.c, fill)))
        self.line(p, c, w)

    def at(self, u, v, x0=0.06, x1=0.94):
        return self.w * (x0 + (x1 - x0) * u), self.h * (0.88 - 0.74 * v)

    def dot(self, x, y, r=4.5, c=None, ring=None):
        r *= self.u * SS
        x, y = x * SS, y * SS
        if ring:
            q = r * 1.9
            self.d.ellipse([x - q, y - q, x + q, y + q], fill=to_rgb(ring))
        self.d.ellipse([x - r, y - r, x + r, y + r], fill=to_rgb(c or self.c))

    def dash(self, x0, y0, x1, y1, c, w=1.3, on=4, off=4):
        L = math.hypot(x1 - x0, y1 - y0)
        k = 0.0
        while k < L:
            a, b = k / L, min(1, (k + on) / L)
            self.line([(x0 + (x1 - x0) * a, y0 + (y1 - y0) * a), (x0 + (x1 - x0) * b, y0 + (y1 - y0) * b)], c, w)
            k += on + off


def _tc(p):
    p.grid()

    def f(u):
        return 0.02 + (0.52 + 0.42 * max(0, u - 0.3)) / (1 + math.exp(-(u - 0.3) * 95))
    p.curve(f, fill=0.16)
    x, y = p.at(0.3, f(0.3))
    p.dash(x, p.h * 0.10, x, p.h * 0.94, HOT)
    p.dot(x, y, 5, HOT, mix(INK, HOT, 0.35))


def _raman(p):
    p.grid()
    p.curve(lambda u: 0.05 + 0.40 / (1 + ((u - .24) / .011) ** 2) + 0.90 / (1 + ((u - .76) / .017) ** 2), n=700, fill=0.16)


def _afm(p):
    """AFM 的偽色圖：左邊低、中間一片高台，下面是剖面線。"""
    from PIL import ImageDraw
    p.im.paste(to_rgb(mix(INK, p.c, 0.10)), (0, 0, p.w * SS, p.h * SS))
    p.d = ImageDraw.Draw(p.im)
    q = [(0.30, -0.1), (0.74, -0.1), (0.80, 0.52), (0.62, 0.80), (0.34, 0.66), (0.24, 0.30)]
    p.d.polygon([(x * p.w * SS, y * p.h * SS) for x, y in q], fill=to_rgb(mix(INK, p.c, 0.42)))
    q = [(0.46, 0.02), (0.68, -0.1), (0.72, 0.36), (0.56, 0.52), (0.44, 0.34)]
    p.d.polygon([(x * p.w * SS, y * p.h * SS) for x, y in q], fill=to_rgb(mix(INK, p.c, 0.72)))

    def f(u):
        s = [1 / (1 + math.exp(-max(min((u - m) * 130, 60), -60))) for m in (0.26, 0.45, 0.70, 0.80)]
        return 0.05 + 0.30 * s[0] + 0.28 * s[1] - 0.28 * s[2] - 0.30 * s[3] + 0.006 * math.sin(u * 170)
    p.curve(f, c="#ffffff", w=2.0, n=500)
    x, y0 = p.at(0.57, f(0.57))
    y1 = p.at(0, f(0.1))[1]
    p.line([(x, y0 + 4 * p.u), (x, y1)], HOT, 1.8)
    for y, s in ((y0 + 4 * p.u, 1), (y1, -1)):
        p.line([(x - 4 * p.u, y + 5 * p.u * s), (x, y), (x + 4 * p.u, y + 5 * p.u * s)], HOT, 1.8)


def _flake(p):
    """顯微鏡照片的一角＋金電極。"""
    im = _hero_file()
    k = im.width / 1360.0
    w = 330 * k
    h = w * p.h / p.w
    cx, cy = 1222 * k, 104 * k
    x0, y0 = min(max(cx - w / 2, 0), im.width - w), min(max(cy - h / 2, 0), im.height - h)
    p.im.paste(im.resize((p.w * SS, p.h * SS), _lanczos(), box=(x0, y0, x0 + w, y0 + h)), (0, 0))
    gold = "#ffd76a"
    fx, fy = (1222 * k - x0) / w * p.w, (102 * k - y0) / h * p.h
    for a, b, c in (((0.03, 0.20), (0.20, 0.20), (-34, -8)), ((0.03, 0.82), (0.24, 0.82), (-24, 12)), ((0.97, 0.16), (0.82, 0.16), (26, -14)), ((0.97, 0.84), (0.80, 0.84), (24, 14))):
        q = [(a[0] * p.w, a[1] * p.h), (b[0] * p.w, b[1] * p.h), (fx + c[0] * p.u, fy + c[1] * p.u)]
        p.line(q, gold, 5.2)
        s = 7 * p.u
        x, y = q[0][0] + 3 * p.u, q[0][1]
        p.d.rectangle([(x - s) * SS, (y - s) * SS, (x + s) * SS, (y + s) * SS], fill=to_rgb(gold))


def _etch(p):
    p.grid()
    p.curve(lambda u: max(0.0, 0.98 * (u - 0.05)), w=2.0, fill=0.13)
    for u, d in ((0.22, 0.05), (0.40, -0.05), (0.56, 0.04)):
        x, y = p.at(u, 0.98 * (u - 0.05) + d)
        p.dot(x, y, 3.8, "#ffffff")
    x, y = p.at(0.76, 0.98 * 0.71)
    p.dash(p.w * 0.06, y, x, y, HOT)
    p.dash(x, y, x, p.h * 0.94, HOT)
    p.dot(x, y, 5, HOT, mix(INK, HOT, 0.35))


def _stack(p):
    """hBN / 石墨烯 / hBN 疊層的剖面＋金電極，右邊是一步一步的時間軸。"""
    w, h = p.w, p.h
    lay = (("#8478c4", 0.0, 1.0, 0.80, 1.0), ("#3fc6ca", 0.10, 0.52, 0.62, 0.80), ("#ffffff", 0.13, 0.47, 0.585, 0.62),
           ("#009bcd", 0.15, 0.42, 0.36, 0.585))
    for c, x0, x1, y0, y1 in lay:
        p.d.rectangle([x0 * w * SS, y0 * h * SS, x1 * w * SS, y1 * h * SS], fill=to_rgb(c))
    p.d.polygon([(x * w * SS, y * h * SS) for x, y in ((0.36, 0.20), (0.43, 0.20), (0.48, 0.60), (0.60, 0.62), (0.60, 0.80), (0.52, 0.80), (0.47, 0.70), (0.42, 0.62), (0.36, 0.36))],
                fill=to_rgb("#ffd76a"))
    y = 0.40 * h
    xs = [w * (0.64 + 0.075 * k) for k in range(5)]
    p.line([(xs[0], y), (xs[-1], y)], mix(INK, p.c, 0.6), 2.0)
    for k, x in enumerate(xs):
        p.dot(x, y, 4.6 if k < 4 else 6.5, p.c, None if k < 4 else mix(INK, p.c, 0.45))


def _loop(p):
    """超導體的 M–H 迴線：來回掃磁場，兩條不重疊。"""
    p.grid()

    def f(u, s):
        v = 2 * u - 1
        return 0.5 + s * 0.40 * math.exp(-abs(v) * 2.6) * (1 - 0.25 * v * s) - 0.10 * v
    up = [p.at(k / 160, f(k / 160, 1)) for k in range(161)]
    dn = [p.at(k / 160, f(k / 160, -1)) for k in range(161)]
    p.d.polygon([(x * SS, y * SS) for x, y in up + dn[::-1]], fill=to_rgb(mix(INK, p.c, 0.20)))
    p.line(up, w=2.4)
    p.line(dn, w=2.4)
    x, y = up[80]
    p.dot(x, y, 5, HOT, mix(INK, HOT, 0.35))


START = {"PPMS": "tc", "SQUID": "loop", "Raman": "raman", "AFM": "afm", "Etching": "etch", "Samples": "stack", "Flake": "flake"}      # 每一頁「還沒有資料」時的圖
PICS = {"loop": _loop, "stack": _stack, "tc": _tc, "raman": _raman, "afm": _afm, "flake": _flake, "etch": _etch}


@functools.lru_cache(maxsize=48)
def picture(name, w, h, color):
    p = _Pic(int(w), int(h), color)
    PICS[name](p)
    return p.im.resize((int(w), int(h)), _lanczos())


@functools.lru_cache(maxsize=48)
def card(name, w, h, art, r, color, fill, line, lw=1):
    """一整張卡片：上面是插圖、下面是白底（字另外用畫布寫），圓角、細框。→ RGBA"""
    from .skin import pil_rr
    w, h, art = int(w), int(h), int(art)
    im = pil_rr(w, h, r, fill, "")
    q = picture(name, w, art, color)
    m = im.getchannel("A").crop((0, 0, w, art))
    im.paste(q.convert("RGBA"), (0, 0), m)
    if line:
        o = pil_rr(w, h, r, "", line, lw)
        im.alpha_composite(o)
    return im
