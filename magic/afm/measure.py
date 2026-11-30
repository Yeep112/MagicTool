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


# ---------------------------------------------------------------------------
# v0.10.1：台階高度（可以看到每一步怎麼算、可以調）
# ---------------------------------------------------------------------------
def default_margin(d):
    """邊緣附近不算的寬度（µm）：長度的 4%，至少 4 個點（AFM 針尖讓邊緣變斜，邊上的點不是平台）。"""
    d = np.asarray(d, float)
    n = max(len(d) - 1, 1)
    span = float(np.ptp(d)) or 1.0
    return max(0.04 * span, 4 * span / n)


def _stat(v, how):
    v = np.asarray(v, float)
    if v.size == 0:
        return np.nan
    return float(np.mean(v)) if how == "mean" else float(np.median(v))


def _runs(mask):
    """連續的 True → [(起, 迄)]（index，含頭含尾）。"""
    out = []
    i, n = 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j + 1 < n and mask[j + 1]:
                j += 1
            out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def profile_step(d, v, method="baseline", margin=None, spans=None, stat="median"):
    """line profile → 台階高度，回傳每一步的細節。

    method
      baseline  兩側基板拉成水平（推薦）：基板在 flake 兩邊各有一段時，用這兩段擬合一條直線當基準（沿著線的傾斜去掉，
                左右基板一定等高），高度 = flake 頂（扣掉基準線）的中位數；另外算左、右邊緣各自的高度（頂面不平時會不一樣）
      common    兩個平台 + 共同斜率：基板和頂面用同一個斜率一起擬合（舊的做法，和 Etching 的台階一樣）
    spans  自己選的範圍 [(起 µm, 迄 µm, "sub" / "top")]；有給就不自動判斷
    margin 邊緣附近不算的寬度（µm）；None = 自動
    """
    from ..etching.afm import _fit_levels, _transition_mask
    d, v = np.asarray(d, float), np.asarray(v, float)
    n = d.size
    out = {"ok": False, "h": np.nan, "s_h": np.nan, "method": method, "reason": "", "manual": bool(spans)}
    if n < 10:
        out["reason"] = "點太少"
        return out
    margin = default_margin(d) if margin is None else float(margin)
    out["margin"] = margin
    if spans:
        sub = np.zeros(n, bool)
        top = np.zeros(n, bool)
        for a, b, kind in spans:
            m = (d >= min(a, b)) & (d <= max(a, b))
            if kind == "top":
                top |= m
            else:
                sub |= m
        sub &= ~top
        excl = ~(sub | top)
        high = top.copy()
    else:
        high = classify(d, v, margin)
        if high is None:
            out["reason"] = "找不到兩個平台（高度差和雜訊差不多）：可以自己選範圍"
            return out
        use = _transition_mask(d, high, margin)
        sub, top = use & ~high, use & high
        excl = ~use
    if sub.sum() < 3 or top.sum() < 3:
        out["reason"] = "基板或 flake 頂的點太少（每邊至少 3 點）：把線拉長一點、或把「邊緣不算」調小、或自己選範圍"
        return out
    idx = np.arange(n)
    ti = idx[top]
    left = sub & (idx < ti.min())
    right = sub & (idx > ti.max())
    two_sided = left.sum() >= 3 and right.sum() >= 3
    out["two_sided"] = bool(two_sided)
    if method == "common" or not two_sided:
        # 共同斜率：z = a + b·x + h·(頂)（只用基板與頂）
        a, b, h, sh, noise = _fit_levels(d, v, top, sub | top)
        base = a + b * (d - d.mean())
        if method != "common":
            out["reason"] = "flake 只有一邊有基板：沿著線的傾斜改用「共同斜率」估計（把線拉到兩邊都有基板會更準）"
        out["method_used"] = "common"
    else:
        c = np.polyfit(d[sub], v[sub], 1)
        base = np.polyval(c, d)
        b = float(c[0])
        out["method_used"] = "baseline"
    r = v - base
    s0 = _stat(r[sub], stat)
    h = _stat(r[top], stat) - s0
    rms_sub = float(np.std(r[sub]))
    rms_top = float(np.std(r[top]))
    # 頂面自己的斜率 → 左、右邊緣各自的高度
    ct = np.polyfit(d[top], r[top], 1) if top.sum() >= 3 else (0.0, _stat(r[top], stat))
    edges = []
    for i0, i1 in _runs(high):
        if i0 > 0:
            edges.append(0.5 * (d[i0 - 1] + d[i0]))
        if i1 < n - 1:
            edges.append(0.5 * (d[i1] + d[i1 + 1]))
    if not edges:
        edges = [float(d[ti.min()]), float(d[ti.max()])]
    hl = float(np.polyval(ct, min(edges)) - s0)
    hr = float(np.polyval(ct, max(edges)) - s0)
    # 不確定度：兩邊平台的雜訊 / √(獨立點數)（profile 每個 pixel 取 2 點 → 點數除以 2）
    n_top, n_sub = int(top.sum()), int(sub.sum())
    s_h = float(np.sqrt(rms_top ** 2 / max(n_top / 2, 1) + rms_sub ** 2 / max(n_sub / 2, 1)))
    out.update(ok=True, h=float(h), s_h=s_h, h_left=hl, h_right=hr, slope=float(b),
               angle=float(np.degrees(np.arctan(b * 1e-3))), top_slope=float(ct[0]), rms_sub=rms_sub, rms_top=rms_top,
               n_sub=n_sub, n_top=n_top, sub=sub, top=top, excl=excl, base=base, edges=edges, left=left, right=right,
               d=d, v=v, stat=stat)
    if not spans and abs(h) < 3 * max(rms_sub, rms_top):
        out["reason"] = f"台階 {abs(h):.2f} nm 和平台的起伏（{max(rms_sub, rms_top):.2f} nm）差不多：結果不可靠，建議自己選範圍"
    return out


def classify(d, v, margin):
    """每一點是「高（flake 頂）」還是「低（基板）」。兩種起點都試（不去傾斜 / 用頭尾去傾斜），
    各自反覆「擬合兩個平台 + 共同斜率 → 重新分類」，取台階 / 雜訊比最大的那個。
    （只有一邊有基板時，用頭尾去傾斜會把台階當成斜坡，所以不能只用那一種。）"""
    from ..etching.afm import _clean_runs, _fit_levels, _transition_mask
    d, v = np.asarray(d, float), np.asarray(v, float)
    n = d.size
    best = None
    k = max(n // 10, 3)
    ends = np.r_[0:k, n - k:n]
    inits = [v]
    if np.ptp(v[ends]) > 0:
        b0 = np.polyfit(d[ends], v[ends], 1)[0]
        inits.append(v - b0 * (d - d.mean()))
    for zd in inits:
        lo, hi = np.percentile(zd, [10, 90])
        if hi - lo <= 0:
            continue
        high = zd > 0.5 * (lo + hi)
        h = noise = None
        for _ in range(15):
            high = _clean_runs(high, 4)
            use = _transition_mask(d, high, margin)
            if use[high].sum() < 3 or use[~high].sum() < 3:
                h = None
                break
            a, b, h, sh, noise = _fit_levels(d, v, high, use)
            resid = v - a - b * (d - d.mean())
            new = resid > 0.5 * h if h > 0 else resid < 0.5 * h      # 標「高」的那群（h < 0 時其實比較低）
            if np.array_equal(new, high):
                break
            high = new
        if h is None or noise is None:
            continue
        if h < 0:
            high, h = ~high, -h
        score = h / max(noise, 1e-9)
        if best is None or score > best[0]:
            best = (score, high.copy())
    return None if best is None else best[1]


def step_height_raw(d, v):
    """沿用 Etching 的自動兩平台（共同斜率）判斷，回傳擬合參數。"""
    st = _step(d, v)
    if st.get("ok"):
        st["xm"] = float(np.mean(np.asarray(d, float)))
    return st


def box_step(z, boxes, dx=1.0, dy=1.0, level=True, stat="median"):
    """平台高度差（框選）：boxes = [(種類 "sub" / "top", c0, r0, c1, r1)]（pixel）。

    level=True 而且基板框有兩個以上：用所有基板框的點擬合一個平面（z = a + b·x + c·y）再扣掉
    → 像 Gwyddion 的三點校正，但每一「點」是一整塊的平均，不會被雜訊或灰塵影響。
    高度 = flake 框（扣掉平面後）的中位數 − 基板框的中位數。"""
    z = np.asarray(z, float)
    ny, nx = z.shape
    yy, xx = np.mgrid[:ny, :nx]
    items = []
    sub = np.zeros(z.shape, bool)
    top = np.zeros(z.shape, bool)
    for kind, c0, r0, c1, r1 in boxes:
        m = rect_mask(z.shape, c0, r0, c1, r1)
        if not m.any():
            continue
        items.append({"kind": kind, "mask": m, "box": (c0, r0, c1, r1)})
        if kind == "top":
            top |= m
        else:
            sub |= m
    out = {"ok": False, "h": np.nan, "s_h": np.nan, "boxes": items, "reason": ""}
    n_sub_boxes = sum(1 for it in items if it["kind"] != "top")
    if not sub.any() or not top.any():
        out["reason"] = "至少要一個「基板」框和一個「flake」框"
        return out
    sub_only = sub & ~top
    plane = np.zeros(z.shape)
    coef = (float(_stat(z[sub_only], stat)), 0.0, 0.0)
    planar = False
    if level and n_sub_boxes >= 2:
        A = np.c_[np.ones(sub_only.sum()), xx[sub_only], yy[sub_only]]
        if np.linalg.matrix_rank(A) == 3:
            c, *_ = np.linalg.lstsq(A, z[sub_only], rcond=None)
            coef = tuple(float(v) for v in c)
            planar = True
    plane = coef[0] + coef[1] * xx + coef[2] * yy
    zl = z - plane
    for it in items:
        vals = zl[it["mask"]]
        it.update(med=_stat(vals, stat), std=float(np.std(vals)), n=int(vals.size))
    s0 = _stat(zl[sub_only], stat)
    for it in items:
        it["h"] = it["med"] - s0
    tv, sv = zl[top], zl[sub_only]
    h = _stat(tv, stat) - s0
    s_h = float(np.sqrt(np.var(tv) / max(tv.size, 1) + np.var(sv) / max(sv.size, 1)))
    meds = [it["med"] for it in items if it["kind"] != "top"]
    spread = float(np.ptp(meds)) if len(meds) > 1 else 0.0
    out.update(ok=True, h=float(h), s_h=s_h, planar=planar, slope_x=coef[1] / dx, slope_y=coef[2] / dy,
               spread=spread, rms_sub=float(np.std(sv)), rms_top=float(np.std(tv)), n_sub=int(sv.size),
               n_top=int(tv.size), zl=zl, sub=sub_only, top=top, stat=stat)
    if n_sub_boxes == 1 and level:
        out["reason"] = "只有一個基板框：只扣掉高度、沒有去傾斜（在 flake 另一邊再框一塊基板會更準）"
    return out


# ---------------------------------------------------------------------------
# v0.10.2：厚度分布圖（頂面不平時看哪裡最厚、最薄、平均在哪）
# ---------------------------------------------------------------------------
def thickness_map(z, flake, sub=None, others=None, erode=2, smooth=1.0, ring=(3, 15), dx=1.0, dy=1.0, grow=0):
    """flake（bool）範圍內每一點的厚度 = 高度 − 基板平面。

    基板平面：sub（bool，例如平台框選的藍框）有給就用它；沒有 → flake 外面一圈（第 ring[0]～ring[1] 個 pixel，
    其他凸起的東西 others 不算）擬合 z = a + b·x + c·y。
    erode：邊緣往內縮幾個 pixel 不算（針尖讓邊緣變斜）；grow：遮罩本來就往外擴了幾個 pixel（一起扣掉，
    所以 erode 是從 flake 真正的邊算）；smooth：找最厚 / 最薄前先用高斯平滑（pixel），避免抓到單一雜訊點。"""
    z = np.asarray(z, float)
    flake = np.asarray(flake, bool)
    ny, nx = z.shape
    out = {"ok": False, "reason": ""}
    if flake.sum() < 10:
        out["reason"] = "flake 的範圍太小"
        return out
    if sub is None or not np.asarray(sub, bool).any():
        sub = ndimage.binary_dilation(flake, iterations=int(ring[1])) & ~ndimage.binary_dilation(flake, iterations=int(ring[0]))
        if others is not None:
            sub &= ~ndimage.binary_dilation(np.asarray(others, bool), iterations=2)
        src = "flake 周圍一圈"
    else:
        sub = np.asarray(sub, bool) & ~flake
        src = "基板框"
    if sub.sum() < 20:
        out["reason"] = "找不到夠多的基板點（flake 太靠近影像邊緣？可以改用平台框選畫藍框）"
        return out
    yy, xx = np.mgrid[:ny, :nx]
    A = np.c_[np.ones(sub.sum()), xx[sub], yy[sub]]
    coef, *_ = np.linalg.lstsq(A, z[sub], rcond=None)
    plane = coef[0] + coef[1] * xx + coef[2] * yy
    t = z - plane
    t -= float(np.median(t[sub]))
    # 圓形內縮（到邊的真實距離），角落和直邊縮一樣多
    dist = ndimage.distance_transform_edt(np.pad(flake, 1))[1:-1, 1:-1]
    cut = max(0.0, float(erode) + float(grow))
    core = dist > cut
    if core.sum() < 5:
        core = flake.copy()
        cut = 0.0
    ts = t
    look = core
    if smooth and smooth > 0:
        # 只在內縮後的範圍裡平滑（邊緣的斜坡、外面的基板都不要混進來）：加權平均
        w = ndimage.gaussian_filter(core.astype(float), smooth)
        ts = ndimage.gaussian_filter(np.where(core, t, 0.0), smooth) / np.maximum(w, 1e-9)
        # 最邊上的點平均到的點比較少、雜訊比較大，最厚 / 最薄會偏向邊上 → 找的時候只看平滑視窗 3/4 以上在範圍內的點
        look = core & (w >= 0.75)
        if look.sum() < 5:
            look = core
    vals = t[core]
    mean, std = float(np.mean(vals)), float(np.std(vals))
    idx = np.flatnonzero(look.ravel())
    svals = ts[look]
    i_max = idx[int(np.argmax(svals))]
    i_min = idx[int(np.argmin(svals))]
    # 「平均」的位置：平滑後最接近平均值的點裡面，離 flake 中心最近的那個
    cy, cx = ndimage.center_of_mass(core)
    close = np.abs(svals - mean)
    tol = max(float(np.percentile(close, 5)), 1e-9)
    cand = idx[close <= tol]
    cr, cc = np.divmod(cand, nx)
    i_avg = cand[int(np.argmin((cr - cy) ** 2 + (cc - cx) ** 2))]
    pos = {k: tuple(float(v) for v in np.divmod(i, nx)[::-1]) for k, i in (("max", i_max), ("min", i_min), ("avg", i_avg))}
    # 內縮後的邊緣一圈（2 pixel）和中間比：明顯比較低 → 可能還在台階的斜坡上（比較高 → 邊緣翹起或回饋過衝）
    band = core & (dist <= cut + 2)
    inner = core & (dist > cut + 2)
    edge_diff, at_edge = 0.0, []
    if band.sum() >= 10 and inner.sum() >= 10:
        sd = 1.4826 * float(np.median(np.abs(vals - np.median(vals))))
        edge_diff = float(np.median(t[band]) - np.median(t[inner]))
        med = float(np.median(vals))
        if abs(edge_diff) > max(sd, 0.02 * abs(mean), 1e-9):
            at_edge = ["edge"] + [k for k, i in (("max", i_max), ("min", i_min))
                                  if band.ravel()[i] and (edge_diff > 0) == (k == "max")]
        else:
            # 整圈沒問題，但最厚 / 最薄是邊上的單一個怪點（遮罩的邊不整齊，斜坡漏進來一小塊）
            at_edge = [k for k, i in (("max", i_max), ("min", i_min))
                       if band.ravel()[i] and abs(float(ts.ravel()[i]) - med) > max(5 * sd, 0.05 * abs(mean))]
    out.update(ok=True, t=np.where(core, t, np.nan), ts=np.where(core, ts, np.nan), core=core, sub=sub, src=src,
               mean=mean, std=std, median=float(np.median(vals)), tmax=float(ts.ravel()[i_max]),
               tmin=float(ts.ravel()[i_min]), p5=float(np.percentile(vals, 5)), p95=float(np.percentile(vals, 95)),
               pos=pos, n=int(core.sum()), area=float(core.sum() * dx * dy), slope_x=float(coef[1] / dx),
               slope_y=float(coef[2] / dy), rms_sub=float(np.std(t[sub])), at_edge=at_edge, edge_diff=edge_diff, cut=cut)
    return out


def largest(mask):
    """遮罩裡最大的那一片 → (那一片, 其他)。"""
    mask = np.asarray(mask, bool)
    lab, n = ndimage.label(mask)
    if n == 0:
        return mask.copy(), np.zeros_like(mask)
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    big = lab == int(np.argmax(sizes)) + 1
    return big, mask & ~big


def parallel_lines(line, n, spacing, shape):
    """一條線 → n 條平行線（垂直方向等間距、以原本那條為中心）。超出影像的不要。
    line：((c0, r0), (c1, r1))；spacing：pixel。回傳 [(offset_index, line)]。"""
    (c0, r0), (c1, r1) = line
    L = float(np.hypot(c1 - c0, r1 - r0)) or 1.0
    nc, nr = -(r1 - r0) / L, (c1 - c0) / L
    ny, nx = shape
    out = []
    for k in range(int(n)):
        o = (k - (int(n) - 1) / 2) * float(spacing)
        a = (c0 + nc * o, r0 + nr * o)
        b = (c1 + nc * o, r1 + nr * o)
        if all(0 <= p[0] <= nx and 0 <= p[1] <= ny for p in (a, b)):
            out.append((k, (a, b)))
    return out
