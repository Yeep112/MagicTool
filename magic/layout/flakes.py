"""從 OM 照片描 flake：魔術棒（點一下長出同顏色的區域）、自動找外面的其他 flake、marker（金色）。

座標都是 pixel（x 向右、y 向下）；轉到 µm 用 affine.Affine。
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

from . import geom


def as_rgb(img):
    a = np.asarray(img)
    if a.ndim == 2:
        a = np.stack([a] * 3, axis=-1)
    if a.shape[-1] == 4:
        a = a[..., :3]
    return a.astype(np.float32)


def contours(mask, level=0.5):
    """二值圖 → 輪廓（pixel 座標，x = 欄、y = 列）。"""
    import contourpy
    m = np.pad(np.asarray(mask, dtype=np.float32), 1)
    gen = contourpy.contour_generator(z=m, line_type=contourpy.LineType.Separate)
    out = []
    for ln in gen.lines(level):
        ln = np.asarray(ln, float) - 1.0
        if len(ln) >= 4:
            out.append(ln)
    return out


def _clean(mask, open_it=1, close_it=2):
    if open_it:
        mask = ndimage.binary_opening(mask, iterations=open_it)
    if close_it:
        mask = ndimage.binary_closing(mask, iterations=close_it)
    return ndimage.binary_fill_holes(mask)


def magic_wand(img, seed, tol=12.0, blur=1.0, simplify_px=0.8, limit=None):
    """點一下 → 和那一點顏色差不多（RGB 距離 ≤ tol）且連在一起的區域 → 多邊形（pixel）。
    limit：(x0, y0, x1, y1) 只在這個範圍裡找（大照片比較快）。"""
    a = as_rgb(img)
    H, W = a.shape[:2]
    sx, sy = int(round(seed[0])), int(round(seed[1]))
    if not (0 <= sx < W and 0 <= sy < H):
        return None
    ox = oy = 0
    if limit is not None:
        x0, y0, x1, y1 = [int(round(v)) for v in limit]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(W, x1), min(H, y1)
        a = a[y0:y1, x0:x1]
        ox, oy = x0, y0
        sx, sy = sx - x0, sy - y0
    if blur:
        a = ndimage.gaussian_filter(a, sigma=(blur, blur, 0))
    r = 2
    c = a[max(0, sy - r):sy + r + 1, max(0, sx - r):sx + r + 1].reshape(-1, 3).mean(axis=0)
    d = np.sqrt(((a - c) ** 2).sum(axis=2))
    mask = d <= tol
    lab, _ = ndimage.label(mask)
    k = lab[sy, sx]
    if k == 0:
        return None
    reg = _clean(lab == k)
    lab2, _ = ndimage.label(reg)
    k2 = lab2[sy, sx] or (np.bincount(lab2.ravel())[1:].argmax() + 1 if lab2.max() else 0)
    if not k2:
        return None
    reg = lab2 == k2
    cs = contours(reg)
    if not cs:
        return None
    best = max(cs, key=lambda c: abs(geom.area(c)))
    poly = geom.simplify(best, simplify_px) + np.array([ox, oy])
    return poly if len(poly) >= 3 else None


def substrate_color(img, sample=200_000):
    """基板顏色：照片裡最多的顏色（先粗分格找最多的那格，再取附近的平均）。"""
    a = as_rgb(img).reshape(-1, 3)
    if len(a) > sample:
        idx = np.random.default_rng(0).choice(len(a), sample, replace=False)
        a = a[idx]
    q = (a // 16).astype(int)
    key = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    mode = np.bincount(key).argmax()
    sel = a[key == mode]
    c = sel.mean(axis=0)
    d = np.sqrt(((a - c) ** 2).sum(axis=1))
    near = a[d < 14]
    return near.mean(axis=0) if len(near) > 50 else c


def gold_mask(img):
    """金色的 marker / 引線（亮、偏黃）。"""
    a = as_rgb(img)
    R, G, B = a[..., 0], a[..., 1], a[..., 2]
    return (R > 190) & (G > 170) & (B < R - 30) & (R - B > 30)


def auto_flakes(img, thr=None, min_area_px=60, exclude=None, blur=1.2, simplify_px=1.0, max_n=60):
    """自動找照片裡「不是基板顏色」的區域（外面的其他 flake）→ [多邊形（pixel）]，由大到小。
    exclude：不算的地方（bool 陣列，例如 marker、已經描好的 flake）。thr：顏色差多少算 flake（沒給 → 自動）。"""
    a = as_rgb(img)
    if blur:
        a = ndimage.gaussian_filter(a, sigma=(blur, blur, 0))
    c = substrate_color(a)
    d = np.sqrt(((a - c) ** 2).sum(axis=2))
    if thr is None:
        base = d[d < np.percentile(d, 60)]
        noise = float(np.std(base)) if base.size else 3.0
        thr = max(10.0, 4.0 * noise)
    mask = d > thr
    mask &= ~gold_mask(a)
    if exclude is not None:
        mask &= ~np.asarray(exclude, bool)
    mask = _clean(mask, 1, 1)
    lab, n = ndimage.label(mask)
    if n == 0:
        return []
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    order = np.argsort(sizes)[::-1]
    out = []
    for i in order[:max_n]:
        if sizes[i] < min_area_px:
            break
        cs = contours(lab == i + 1)
        if not cs:
            continue
        best = max(cs, key=lambda c: abs(geom.area(c)))
        poly = geom.simplify(best, simplify_px)
        if len(poly) >= 3:
            out.append(poly)
    return out


def rasterize_lines(polys, shape, width=3):
    """多邊形的外框線（pixel，寬 width）→ bool 陣列（只擋線，不塗滿裡面）。"""
    from PIL import Image, ImageDraw
    H, W = shape[:2]
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    for p in polys:
        p = np.asarray(p, float)
        if len(p) >= 2:
            xy = [tuple(q) for q in p.tolist()]
            d.line(xy + xy[:1], fill=255, width=int(width))
    return np.asarray(im) > 0


def rasterize(polys, shape):
    """多邊形（pixel）→ bool 陣列。"""
    from PIL import Image, ImageDraw
    H, W = shape[:2]
    im = Image.new("L", (W, H), 0)
    dr = ImageDraw.Draw(im)
    for p in polys:
        if p is not None and len(p) >= 3:
            dr.polygon([tuple(map(float, q)) for q in p], fill=255, outline=255)
    return np.asarray(im) > 0


def gold_blobs(img, min_area=40):
    """金色的點（marker）→ [(cx, cy, 面積)]（pixel）：對位時吸附用。"""
    m = ndimage.binary_opening(gold_mask(img), iterations=1)
    lab, n = ndimage.label(m)
    if n == 0:
        return []
    idx = range(1, n + 1)
    sizes = ndimage.sum(m, lab, idx)
    cms = ndimage.center_of_mass(m, lab, idx)
    return [(float(c[1]), float(c[0]), float(s)) for c, s in zip(cms, sizes) if s >= min_area]
