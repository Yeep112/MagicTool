"""AFM 量測：line profile（可以設寬度取平均）、台階高度（兩個平台）、厚度直方圖、粗糙度 Ra / Rq。"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

from ..etching.afm import step_height as _step
from .process import otsu


def profile(z, p0, p1, width=1, dx=1.0, dy=1.0, n=None):
    """p0、p1：(col, row)（pixel，可以有小數）；width：垂直方向取幾個 pixel 平均。
    → (距離 µm, 高度)"""
    z = np.asarray(z, float)
    c0, r0 = map(float, p0)
    c1, r1 = map(float, p1)
    L = float(np.hypot(c1 - c0, r1 - r0))
    if L < 1e-9:
        return np.zeros(1), np.array([z[int(r0), int(c0)]])
    n = int(n or max(2, round(L * 2)))
    t = np.linspace(0, 1, n)
    cc = c0 + (c1 - c0) * t
    rr = r0 + (r1 - r0) * t
    w = max(1, int(width))
    nc, nr = -(r1 - r0) / L, (c1 - c0) / L               # 垂直方向（pixel）
    acc = np.zeros(n)
    offs = np.arange(w) - (w - 1) / 2
    for o in offs:
        acc += ndimage.map_coordinates(z, [rr + nr * o, cc + nc * o], order=1, mode="nearest")
    vals = acc / len(offs)
    # 距離：pixel → µm（x、y 的 pixel 大小可能不同）
    dist = np.hypot((cc - c0) * dx, (rr - r0) * dy)
    return dist, vals


def step(dist, vals, low=None, high=None):
    """台階高度：自動找兩個平台，或給兩個範圍 (a, b)（距離 µm）。"""
    return _step(dist, vals, low, high)


def histogram_thickness(z, region=None, bins=200):
    """厚度直方圖：把高度分成兩群（基板、flake），兩群的峰值相減 = 厚度。
    region：bool 陣列（只看這一塊）。"""
    v = np.asarray(z, float)
    if region is not None:
        v = v[np.asarray(region, bool)]
    v = v[np.isfinite(v)].ravel()
    out = {"ok": False, "thickness": np.nan, "low": np.nan, "high": np.nan, "thr": np.nan,
           "hist": None, "edges": None, "frac": np.nan}
    if v.size < 50:
        out["reason"] = "點太少"
        return out
    lo_c, hi_c = np.percentile(v, [0.5, 99.5])
    v = v[(v >= lo_c) & (v <= hi_c)]
    h, e = np.histogram(v, bins)
    out["hist"], out["edges"] = h, e
    t = otsu(v)
    a, b = v[v <= t], v[v > t]
    if a.size < 20 or b.size < 20:
        out["reason"] = "看不到兩群高度（可能整張都是基板或都是 flake）"
        return out
    out["low"], out["high"] = _peak(a), _peak(b)
    out["thr"] = t
    out["thickness"] = out["high"] - out["low"]
    out["frac"] = b.size / v.size
    out["ok"] = True
    return out


def _peak(v, bins=80):
    h, e = np.histogram(v, bins)
    h = ndimage.gaussian_filter1d(h.astype(float), 1.5)
    i = int(np.argmax(h))
    # 峰值附近用拋物線找更準的位置
    if 0 < i < len(h) - 1:
        y0, y1, y2 = h[i - 1], h[i], h[i + 1]
        den = y0 - 2 * y1 + y2
        off = 0.5 * (y0 - y2) / den if den else 0.0
    else:
        off = 0.0
    c = (e[:-1] + e[1:]) / 2
    return float(c[i] + off * (c[1] - c[0]))


def roughness(z, region=None):
    v = np.asarray(z, float)
    if region is not None:
        v = v[np.asarray(region, bool)]
    v = v[np.isfinite(v)]
    if v.size == 0:
        return {"Ra": np.nan, "Rq": np.nan, "Rmax": np.nan, "n": 0}
    d = v - v.mean()
    return {"Ra": float(np.mean(np.abs(d))), "Rq": float(np.sqrt(np.mean(d ** 2))), "Rmax": float(np.ptp(v)),
            "n": int(v.size)}


def rect_mask(shape, c0, r0, c1, r1):
    m = np.zeros(shape, bool)
    a, b = sorted((int(round(r0)), int(round(r1))))
    c, d = sorted((int(round(c0)), int(round(c1))))
    m[max(0, a):b + 1, max(0, c):d + 1] = True
    return m
