"""v0.48 髒東西（氣泡、殘膠、小顆粒）：在 OM 照片上自動找、分級。不碰 Tk。

做法：每個 pixel 和「附近的背景」（大範圍中位數濾波）比顏色，差很多、又是一小塊的 = 髒東西。
  ‧ 背景是局部的：基板上的髒點、flake 上的氣泡都找得到（不是只和基板比）
  ‧ 描好的 flake、範本（marker）的邊緣附近不算（邊緣本來就和背景差很多）；外面的 flake 整片不算
  ‧ 太大的一塊（沒描的 flake 邊緣、外框）不算；太小的（雜訊）不算
分級（d["dirt"] 每一個的 level）：auto = 照設計的預設（d["dirt_level"]）；must / soft / ignore 和外面的 flake 一樣。
"""
from __future__ import annotations

import math

import numpy as np
from scipy import ndimage

from . import flakes as FL
from . import geom

DEFAULTS = {"bg_um": 8.0,       # 背景（中位數濾波）的範圍 µm：要比髒東西大很多
            "k": 5.0,           # 顏色差 > 雜訊 × k 才算（越大越不靈敏）
            "min_thr": 12.0,    # 顏色差（RGB 距離）至少這麼多
            "min_um2": 0.15,    # 比這個小 = 雜訊
            "max_um2": 60.0,    # 比這個大 = 不是髒東西（沒描的 flake、外框）
            "edge_um": 0.5,     # 描好的 flake / marker 邊緣往內外各多少 µm 不找（背景已經分區算，只要擋鋸齒）
            "max_n": 400}
LEVELS = {"must": "必須避開", "soft": "盡量避開", "ignore": "只標記（不用避開）"}
COLOR = "#a16207"


def params(p=None):
    out = dict(DEFAULTS)
    for k, v in (p or {}).items():
        if k in DEFAULTS and v is not None:
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                pass
    return out


def _odd(n):
    n = max(3, int(round(n)))
    return n if n % 2 else n + 1


def background(a, size_px):
    """局部背景（每個顏色各自中位數濾波）。大範圍的中位數很慢 → 先縮小算、再放大回來。"""
    H, W = a.shape[:2]
    f = max(1, int(size_px // 9))
    if f > 1:
        small = a[::f, ::f]
        k = _odd(size_px / f)
        bs = np.stack([ndimage.median_filter(small[..., c], size=k, mode="nearest") for c in range(3)], axis=-1)
        zy, zx = H / bs.shape[0], W / bs.shape[1]
        bg = np.stack([ndimage.zoom(bs[..., c], (zy, zx), order=1, mode="nearest") for c in range(3)], axis=-1)
        return bg[:H, :W] if bg.shape[0] >= H and bg.shape[1] >= W else np.pad(
            bg, ((0, max(0, H - bg.shape[0])), (0, max(0, W - bg.shape[1])), (0, 0)), mode="edge")[:H, :W]
    k = _odd(size_px)
    return np.stack([ndimage.median_filter(a[..., c], size=k, mode="nearest") for c in range(3)], axis=-1)


def region_background(a, size_px, regions=None):
    """背景分區算：每片描好的 flake 裡面只用 flake 自己的顏色、外面只用外面的（不然 flake 邊緣、角落附近的背景
    會混到兩邊的顏色，邊緣都被當成髒東西）。後面的多邊形蓋過前面的（例如 graphene 在 hBN 上）。"""
    if not regions:
        return background(a, size_px)
    H, W = a.shape[:2]
    lab = np.zeros((H, W), np.int32)
    for k, poly in enumerate(regions, 1):
        m = FL.rasterize([poly], (H, W))
        lab[m] = k
    bg = np.empty_like(a)
    for v in np.unique(lab):
        m = lab == v
        if not m.any():
            continue
        fill = a.copy()
        fill[~m] = np.median(a[m], axis=0)
        b = background(fill, size_px)
        bg[m] = b[m]
    return bg


def detect(img, um_px, exclude=None, edges=None, p=None, bands=None):
    """照片 → [dict(px=多邊形（pixel）, area=µm², contrast=顏色差)]（由大到小）。
    exclude：整片不找的地方（bool 陣列；外面的 flake、照片上的比例尺…）；
    edges：描好的 flake（pixel）：背景分區算、邊緣附近不找；bands：只有邊緣附近不找（marker 等範本形狀）。"""
    p = params(p)
    a = FL.as_rgb(img)
    if a.ndim != 3 or a.shape[0] < 8 or a.shape[1] < 8:
        return []
    um_px = max(float(um_px), 1e-6)
    a = ndimage.gaussian_filter(a, sigma=(0.7, 0.7, 0))
    bg = region_background(a, p["bg_um"] / um_px, edges)
    diff = np.sqrt(((a - bg) ** 2).sum(axis=2))
    skip = np.zeros(diff.shape, bool)
    if exclude is not None:
        skip |= np.asarray(exclude, bool)
    skip |= FL.gold_mask(a)
    lines = list(edges or []) + list(bands or [])
    if lines:
        band = FL.rasterize_lines(lines, diff.shape, width=max(3, int(round(2 * p["edge_um"] / um_px)) + 1))
        skip |= band
    vals = diff[~skip]
    if vals.size < 50:
        return []
    med = float(np.median(vals))
    mad = float(np.median(np.abs(vals - med))) * 1.4826
    thr = max(p["min_thr"], med + p["k"] * max(mad, 0.5))
    mask = (diff > thr) & ~skip
    mask = ndimage.binary_opening(mask, iterations=1) if (p["min_um2"] / um_px ** 2) > 6 else mask
    mask = ndimage.binary_fill_holes(mask)
    lab, n = ndimage.label(mask)
    if n == 0:
        return []
    px_area = um_px ** 2
    idx = np.arange(1, n + 1)
    sizes = ndimage.sum(mask, lab, idx)
    peak = ndimage.maximum(diff, lab, idx)
    min_px = max(2.0, p["min_um2"] / px_area)
    max_px = p["max_um2"] / px_area
    keep = [(int(i), float(s), float(pk)) for i, s, pk in zip(idx, sizes, peak) if min_px <= s <= max_px]
    keep.sort(key=lambda t: -t[1])
    keep = keep[:int(p["max_n"])]
    objs = ndimage.find_objects(lab)
    out = []
    for i, s, pk in keep:
        sl = objs[i - 1]
        if sl is None:
            continue
        hgt, wid = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if max(hgt, wid) > 8 * max(1, min(hgt, wid)) and s > 40:      # 細長一條：多半是邊緣，不是髒東西
            continue
        y0, x0 = max(0, sl[0].start - 1), max(0, sl[1].start - 1)
        sub = lab[y0:sl[0].stop + 1, x0:sl[1].stop + 1] == i
        poly = None
        if s >= 12:
            cs = FL.contours(sub)
            if cs:
                best = max(cs, key=lambda c: abs(geom.area(c)))
                q = geom.simplify(best, 0.6)
                if len(q) >= 3 and abs(geom.area(q)) > 1:
                    poly = q + np.array([x0, y0], float)
        if poly is None:                                   # 很小一顆：用一個小八邊形包住
            ys, xs = np.nonzero(sub)
            cx, cy = xs.mean() + x0, ys.mean() + y0
            r = max(1.0, math.sqrt(s / math.pi)) + 0.5
            t = np.linspace(0, 2 * math.pi, 8, endpoint=False)
            poly = np.column_stack((cx + r * np.cos(t), cy + r * np.sin(t)))
        out.append({"px": poly, "area": s * px_area, "contrast": pk})
    return out


def level_of(dt, default="soft"):
    lv = dt.get("level") or "auto"
    if lv == "auto":
        lv = default if default in LEVELS else "soft"
    return lv


def split(dirt, default="soft"):
    """→ (必須避開, 盡量避開, 只標記) 的多邊形（µm）。"""
    must, soft, ign = [], [], []
    for dt in dirt or []:
        pts = np.asarray(dt.get("pts") or [], float)
        if len(pts) < 3:
            continue
        lv = level_of(dt, default)
        (must if lv == "must" else soft if lv == "soft" else ign).append(pts)
    return must, soft, ign


def merge_near(items, tol_um=0.3):
    """一樣的髒東西（不同照片找到、或手動又標一次）只留一個：中心距離 < 兩者半徑和的一半 + tol。"""
    out = []
    for it in items:
        q = np.asarray(it["pts"], float)
        c = geom.centroid(q)
        r = math.sqrt(abs(geom.area(q)) / math.pi)
        dup = False
        for o in out:
            if abs(o["_c"][0] - c[0]) > o["_r"] + r + tol_um or abs(o["_c"][1] - c[1]) > o["_r"] + r + tol_um:
                continue
            if math.hypot(o["_c"][0] - c[0], o["_c"][1] - c[1]) < 0.5 * (o["_r"] + r) + tol_um:
                dup = True
                break
        if not dup:
            it = dict(it)
            it["_c"], it["_r"] = c, r
            out.append(it)
    for o in out:
        o.pop("_c", None)
        o.pop("_r", None)
    return out
