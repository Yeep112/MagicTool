"""薄膜干涉色（v0.106.0「薄膜」外觀的顏色來源）：hBN 薄片放在 SiO₂ / Si 上，光學顯微鏡下看到的顏色。

介面的顏色不是挑的，是算的：垂直入射、空氣 / hBN（厚度 d）/ SiO₂ 285 nm / Si 的反射率 R(λ)（傳輸矩陣），
乘上 D65 光源和 CIE 1931 配色函數（Wyman 2013 的解析近似）→ sRGB。
折射率：SiO₂、hBN 用 Cauchy 式，Si 用 Aspnes 1983 的幾個點內插。只當配色用：真的顯微鏡會因為物鏡、白平衡、相機不同而不一樣，
不能拿來判斷厚度。
"""
from __future__ import annotations

import functools

OX_NM = 285.0
GAIN = 1.25                                                 # 曝光（1 = 白紙的亮度）


@functools.lru_cache(maxsize=1)
def _tables():
    import numpy as np
    lam = np.arange(400.0, 701.0, 5.0)

    def g(m, s1, s2):
        return np.exp(-0.5 * ((lam - m) / np.where(lam < m, s1, s2)) ** 2)
    x = 1.056 * g(599.8, 37.9, 31.0) + 0.362 * g(442.0, 16.0, 26.7) - 0.065 * g(501.1, 20.4, 26.2)
    y = 0.821 * g(568.8, 46.9, 40.5) + 0.286 * g(530.9, 16.3, 31.1)
    z = 1.217 * g(437.0, 11.8, 36.0) + 0.681 * g(459.0, 26.0, 13.8)
    sl = [400, 425, 450, 475, 500, 525, 550, 575, 600, 625, 650, 675, 700]
    sn = [5.57, 4.96, 4.68, 4.45, 4.30, 4.18, 4.08, 4.00, 3.94, 3.90, 3.85, 3.81, 3.78]
    sk = [.387, .20, .149, .10, .073, .055, .041, .034, .025, .021, .018, .015, .012]
    n_si = np.interp(lam, sl, sn) - 1j * np.interp(lam, sl, sk)
    n_ox = 1.4580 + 3540.0 / lam ** 2
    n_bn = 2.10 + 0.02 * (550.0 / lam) ** 2
    d65 = np.interp(lam, [400, 450, 500, 550, 600, 650, 700], [82.8, 117.0, 109.4, 104.0, 90.0, 80.0, 71.6])
    return np, lam, np.stack([x, y, z]), n_si, n_ox, n_bn, d65


def reflect(d, ox=OX_NM):
    """hBN 厚度 d（nm，可以是陣列）→ 每個波長的反射率。"""
    np, lam, _cmf, n_si, n_ox, n_bn, _d65 = _tables()
    d = np.atleast_1d(np.asarray(d, float))[..., None]

    def layer(n, t):
        b = 2 * np.pi * n * t / lam
        return np.cos(b), 1j * np.sin(b) / n, 1j * np.sin(b) * n
    c1, s1, t1 = layer(n_bn, d)
    c2, s2, t2 = layer(n_ox, ox)
    b = c1 * c2 + s1 * t2 + (c1 * s2 + s1 * c2) * n_si
    c = t1 * c2 + c1 * t2 + (t1 * s2 + c1 * c2) * n_si
    return np.abs((b - c) / (b + c)) ** 2


def rgb(d, ox=OX_NM, gain=GAIN):
    """hBN 厚度（nm）→ sRGB（0–1），形狀 (…, 3)。"""
    np, _lam, cmf, _si, _ox, _bn, d65 = _tables()
    r = reflect(d, ox) * d65
    xyz = np.stack([(r * c).sum(-1) for c in cmf], -1) / (cmf[1] * d65).sum() * gain
    m = np.array([[3.2406, -1.5372, -.4986], [-.9689, 1.8758, .0415], [.0557, -.2040, 1.0570]])
    lin = np.clip(xyz @ m.T, 0, 1)
    return np.where(lin <= .0031308, 12.92 * lin, 1.055 * np.maximum(lin, 1e-9) ** (1 / 2.4) - .055)


def hex_at(d):
    """hBN 厚度（nm）→ "#rrggbb"。"""
    return "#" + "".join(f"{int(round(float(v) * 255)):02x}" for v in rgb(d)[0])
