"""AFM 影像處理（對照 Gwyddion）：
    平面校正（Level → Plane level / Polynomial / Three-point）
    逐行校正（Align rows：median / mean / 一次多項式 / median of differences）
    遮罩（Mask：flake 不參與校正；自動 Otsu 或手動門檻）
    去刮痕（Remove scars）
    歸零（Fix zero：基板的中位數 = 0）
每一步都可以單獨開關、改參數。
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

DEFAULTS = {
    "level": "plane",          # none / plane / poly2 / poly3 / three
    "three": None,             # 三點校正：[(col, row), ...]（pixel）
    "rows": "median",          # none / median / mean / poly1 / mdiff
    "mask": "auto",            # none / auto / manual
    "mask_thr": None,          # 手動門檻（nm，高於這個 = flake）
    "mask_grow": 2,            # 遮罩往外擴幾個 pixel（邊緣不要算進基板）
    "mask_invert": False,      # 反過來（量的是比較低的東西，例如蝕刻的洞）
    "scars": False,
    "scar_k": 4.0,             # 比上下列差多少倍雜訊算刮痕
    "scar_len": 8,             # 至少多長（pixel）
    "zero": "substrate",       # none / substrate / min / mean
    "iter": 3,
}


def otsu(v, bins=256):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if v.size < 2 or np.ptp(v) == 0:
        return float(v.mean()) if v.size else 0.0
    h, e = np.histogram(v, bins)
    c = (e[:-1] + e[1:]) / 2
    w = np.cumsum(h).astype(float)
    m = np.cumsum(h * c)
    mt = m[-1]
    w2 = w[-1] - w
    ok = (w > 0) & (w2 > 0)
    s = np.zeros_like(c)
    s[ok] = (mt * w[ok] / w[-1] - m[ok]) ** 2 / (w[ok] * w2[ok])
    return float(c[np.argmax(s)])


def _design(shape, order):
    ny, nx = shape
    yy, xx = np.mgrid[:ny, :nx]
    x = (xx - nx / 2) / max(nx, 1)
    y = (yy - ny / 2) / max(ny, 1)
    cols = []
    for i in range(order + 1):
        for j in range(order + 1 - i):
            cols.append((x ** i) * (y ** j))
    return np.stack(cols, axis=-1)


def poly_level(z, order=1, use=None):
    """多項式背景（order = 1 → 平面）。use：哪些點拿來擬合（True = 用）。"""
    z = np.asarray(z, float)
    A = _design(z.shape, order)
    m = np.isfinite(z) if use is None else (use & np.isfinite(z))
    if m.sum() < A.shape[-1] + 1:
        m = np.isfinite(z)
    coef, *_ = np.linalg.lstsq(A[m], z[m], rcond=None)
    return z - A @ coef, coef


def three_point(z, pts):
    """三點校正：三個點（col, row）定義的平面拿掉。"""
    z = np.asarray(z, float)
    P = np.array([(c, r, _local(z, c, r)) for c, r in pts[:3]], float)
    M = np.c_[P[:, :2], np.ones(3)]
    if abs(np.linalg.det(M)) < 1e-9:
        raise ValueError("三個點不能在同一直線上")
    a, b, c = np.linalg.solve(M, P[:, 2])
    ny, nx = z.shape
    yy, xx = np.mgrid[:ny, :nx]
    return z - (a * xx + b * yy + c)


def _local(z, c, r, k=2):
    c, r = int(round(c)), int(round(r))
    sl = z[max(0, r - k):r + k + 1, max(0, c - k):c + k + 1]
    return float(np.nanmedian(sl))


def align_rows(z, method="median", use=None):
    """逐行校正：每一列減掉自己的中位數（只用基板的點，flake 不算）。"""
    z = np.asarray(z, float).copy()
    if method in (None, "none"):
        return z
    ny, nx = z.shape
    use = np.ones_like(z, bool) if use is None else use
    xs = np.arange(nx) - nx / 2
    if method == "mdiff":
        d = np.diff(z, axis=0)
        ok = use[1:] & use[:-1]
        off = np.zeros(ny)
        for i in range(1, ny):
            v = d[i - 1][ok[i - 1]]
            off[i] = off[i - 1] + (np.median(v) if v.size > 3 else np.median(d[i - 1]))
        return z - off[:, None]
    for i in range(ny):
        r, m = z[i], use[i]
        if m.sum() < max(5, nx // 20):
            m = np.ones(nx, bool)
        if method == "median":
            z[i] = r - np.median(r[m])
        elif method == "mean":
            z[i] = r - np.mean(r[m])
        elif method == "poly1":
            c = np.polyfit(xs[m], r[m], 1)
            z[i] = r - np.polyval(c, xs)
    return z


def remove_scars(z, k=4.0, min_len=8):
    """去刮痕：某一列有一段比上下兩列都高（或低）很多 → 用上下兩列的平均取代。"""
    z = np.asarray(z, float).copy()
    if z.shape[0] < 3:
        return z, 0
    up, dn = z[:-2], z[2:]
    mid = z[1:-1]
    ref = (up + dn) / 2
    diff = mid - ref
    noise = 1.4826 * np.median(np.abs(np.diff(z, axis=1))) + 1e-12
    same_side = np.sign(mid - up) == np.sign(mid - dn)
    bad = same_side & (np.abs(diff) > k * noise)
    n = 0
    for i in range(bad.shape[0]):
        row = bad[i]
        if not row.any():
            continue
        lab, cnt = ndimage.label(row)
        for j in range(1, cnt + 1):
            idx = np.where(lab == j)[0]
            if idx.size >= min_len:
                z[i + 1, idx] = ref[i, idx]
                n += 1
    return z, n


def auto_mask(z, invert=False, grow=2):
    """flake 遮罩：Otsu 分成高 / 低兩群，高的 = flake（invert → 低的）。"""
    t = otsu(z)
    m = z > t if not invert else z < t
    m = ndimage.binary_opening(m, iterations=1)
    m = ndimage.binary_fill_holes(m) if not invert else m
    if grow:
        m = ndimage.binary_dilation(m, iterations=int(grow))
    return m, t


def process(z, params=None):
    """→ (處理後, 遮罩（True = flake / 不參與校正）, 紀錄 [文字])"""
    p = dict(DEFAULTS, **(params or {}))
    z0 = np.asarray(z, float)
    log = []
    mask = np.zeros(z0.shape, bool)
    out = z0.copy()
    order = {"plane": 1, "poly2": 2, "poly3": 3}.get(p["level"])
    n_it = max(1, int(p["iter"])) if p["mask"] == "auto" else 1
    for it in range(n_it):
        use = ~mask
        cur = z0.copy()
        if p["level"] == "three" and p.get("three") and len(p["three"]) >= 3:
            cur = three_point(cur, p["three"])
        elif order:
            cur, _ = poly_level(cur, order, use)
        cur = align_rows(cur, p["rows"], use)
        if p["mask"] == "auto":
            mask, thr = auto_mask(cur, p["mask_invert"], p["mask_grow"])
        elif p["mask"] == "manual" and p.get("mask_thr") is not None:
            sub = cur[~mask] if mask.any() else cur
            base = float(np.median(sub))
            thr = float(p["mask_thr"]) + base
            mask = (cur > thr) if not p["mask_invert"] else (cur < thr)
            if p["mask_grow"]:
                mask = ndimage.binary_dilation(mask, iterations=int(p["mask_grow"]))
        else:
            mask = np.zeros(z0.shape, bool)
        out = cur
        # 遮罩太大或太小 → 不用遮罩
        frac = mask.mean()
        if frac > 0.95 or frac < 0.0005:
            mask = np.zeros(z0.shape, bool)
    lv = {"plane": "平面校正", "poly2": "二次曲面校正", "poly3": "三次曲面校正", "three": "三點校正"}.get(p["level"])
    if lv:
        log.append(lv)
    if p["rows"] not in (None, "none"):
        log.append({"median": "逐行校正（中位數）", "mean": "逐行校正（平均）", "poly1": "逐行校正（一次）",
                    "mdiff": "逐行校正（相鄰差中位數）"}.get(p["rows"], "逐行校正"))
    if mask.any():
        log.append(f"遮罩：flake 佔 {mask.mean() * 100:.0f}%（不參與校正）")
    if p["scars"]:
        out, n = remove_scars(out, p["scar_k"], p["scar_len"])
        log.append(f"去刮痕 {n} 段")
    if p["zero"] == "substrate":
        sub = out[~mask] if mask.any() else out
        out = out - float(np.median(sub))
        log.append("基板 = 0")
    elif p["zero"] == "min":
        out = out - float(np.nanmin(out))
        log.append("最低點 = 0")
    elif p["zero"] == "mean":
        out = out - float(np.nanmean(out))
        log.append("平均 = 0")
    return out, mask, log
