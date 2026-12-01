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
    """index 座標（pixel i 的中心在 i）的框 → 中心落在框裡的 pixel。
    （以前用四捨五入：剛好在 x.5 的邊會因為「四捨六入五成雙」時進時出。）框小到沒有包含任何中心時取最近的一個 pixel。"""
    m = np.zeros(shape, bool)
    a, b = sorted((float(r0), float(r1)))
    c, d = sorted((float(c0), float(c1)))
    ia, ib = int(np.ceil(a - 1e-9)), int(np.floor(b + 1e-9))
    ic, idd = int(np.ceil(c - 1e-9)), int(np.floor(d + 1e-9))
    if ib < ia:
        ia = ib = int(round((a + b) / 2))
    if idd < ic:
        ic = idd = int(round((c + d) / 2))
    m[max(0, ia):max(0, ib + 1), max(0, ic):max(0, idd + 1)] = True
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


# ---------------------------------------------------------------------------
# v0.10.3：平台框選的自動框
# ---------------------------------------------------------------------------
def max_rect(free):
    """二值影像裡最大的實心長方形 → (r0, c0, r1, c1)（半開區間，index）；沒有就 None。"""
    free = np.asarray(free, bool)
    if not free.any():
        return None
    rows = np.flatnonzero(free.any(1))
    cols = np.flatnonzero(free.any(0))
    ro, co = int(rows[0]), int(cols[0])
    sub = free[ro:rows[-1] + 1, co:cols[-1] + 1]
    ny, nx = sub.shape
    h = np.zeros(nx, int)
    best_a, best = 0, None
    for r in range(ny):
        h = np.where(sub[r], h + 1, 0)
        stack = []                                  # (起點, 高度)，高度遞增
        for c in range(nx + 1):
            cur = int(h[c]) if c < nx else 0
            start = c
            while stack and stack[-1][1] >= cur:
                s0, hh = stack.pop()
                a = hh * (c - s0)
                if a > best_a:
                    best_a, best = a, (r - hh + 1, s0, r + 1, c)
                start = s0
            stack.append((start, cur))
    if best is None:
        return None
    r0, c0, r1, c1 = best
    return r0 + ro, c0 + co, r1 + ro, c1 + co


SIDES = (("left", "左邊"), ("right", "右邊"), ("top", "上面"), ("bottom", "下面"))


def auto_boxes(mask, gap=4, inset=3, width=None, grow=0, min_px=3):
    """依遮罩自動框：遮罩裡最大的那一片當 flake。
    - flake 框（top）：flake 從真正的邊（扣掉遮罩外擴 grow）往內縮 inset pixel 後，放得下的最大長方形。
    - 基板框（sub）：flake 的上下左右各一個，離遮罩 gap pixel 以外，避開所有遮罩到的東西（別的 flake、髒東西）；
      旁邊被擋住就再往外找（最多兩個框寬）。
    回傳 dict：ok、boxes [(種類, c0, r0, c1, r1)]（顯示座標：pixel i 佔 [i, i+1]）、skipped [(位置, 原因)]、
    n_others（避開的其他東西有幾片）、others（遮罩）、width、reason。"""
    mask = np.asarray(mask, bool)
    out = dict(ok=False, boxes=[], skipped=[], n_others=0, others=None, width=0, reason="")
    if not mask.any():
        out["reason"] = "遮罩裡沒有東西：先把遮罩設成「自動」或調門檻"
        return out
    ny, nx = mask.shape
    flake, others = largest(mask)
    out["others"] = others
    out["n_others"] = int(ndimage.label(others)[1]) if others.any() else 0
    rows = np.flatnonzero(flake.any(1))
    cols = np.flatnonzero(flake.any(0))
    rmin, rmax, cmin, cmax = int(rows[0]), int(rows[-1]), int(cols[0]), int(cols[-1])
    hf, wf = rmax - rmin + 1, cmax - cmin + 1
    boxes, skipped = [], []
    # ---- flake 頂
    dist = ndimage.distance_transform_edt(np.pad(flake, 1))[1:-1, 1:-1]
    core = dist > float(inset) + float(grow)
    rt = max_rect(core)
    if rt is not None and min(rt[2] - rt[0], rt[3] - rt[1]) >= min_px:
        boxes.append(("top", float(rt[1]), float(rt[0]), float(rt[3]), float(rt[2])))
    else:
        skipped.append(("flake", f"flake 太小或太窄：內縮 {inset} pixel 後放不下框（把內縮改小）"))
    # ---- 基板
    w = int(width) if width else int(np.clip(round(0.25 * min(hf, wf)), 6, 25))
    out["width"] = w
    block = ndimage.binary_dilation(mask, iterations=int(gap)) if gap > 0 else mask.copy()
    free = ~block
    free[0, :] = free[-1, :] = False                # 影像最外圈常有掃描的怪點，不要
    free[:, 0] = free[:, -1] = False
    for side, name in SIDES:
        found, edge = None, False
        for k in range(3):
            a, b = gap + k * w, gap + (k + 1) * w     # 離遮罩邊 a～b pixel 的一條帶子
            if side == "left":
                c0, c1, r0, r1 = cmin - b, cmin - a, rmin, rmax + 1
            elif side == "right":
                c0, c1, r0, r1 = cmax + 1 + a, cmax + 1 + b, rmin, rmax + 1
            elif side == "top":
                c0, c1, r0, r1 = cmin, cmax + 1, rmin - b, rmin - a
            else:
                c0, c1, r0, r1 = cmin, cmax + 1, rmax + 1 + a, rmax + 1 + b
            c0, c1 = max(c0, 0), min(c1, nx)
            r0, r1 = max(r0, 0), min(r1, ny)
            if c1 - c0 < min_px or r1 - r0 < min_px:
                edge = True
                break
            band = np.zeros_like(free)
            band[r0:r1, c0:c1] = True
            rr = max_rect(free & band)
            if rr is None:
                continue
            h_, w_ = rr[2] - rr[0], rr[3] - rr[1]
            if min(h_, w_) >= min_px and h_ * w_ >= max(16, 0.25 * (r1 - r0) * (c1 - c0)):
                found = rr
                break
        if found is not None:
            boxes.append(("sub", float(found[1]), float(found[0]), float(found[3]), float(found[2])))
        else:
            skipped.append((side, f"{name}太靠近影像邊緣" if edge else f"{name}被別的東西擋住（或基板太窄）"))
    out.update(boxes=boxes, skipped=skipped)
    n_sub = sum(1 for b_ in boxes if b_[0] == "sub")
    if n_sub == 0:
        out["reason"] = "flake 周圍找不到乾淨的基板"
    elif not any(b_[0] == "top" for b_ in boxes):
        out["reason"] = "flake 上放不下框"
    else:
        out["ok"] = True
    return out


# ---------------------------------------------------------------- 面粗糙度（ISO 25178）與顆粒（氣泡、殘膠）
def _region_values(z, region):
    z = np.asarray(z, float)
    m = np.isfinite(z) if region is None else (np.asarray(region, bool) & np.isfinite(z))
    return z, m


def level_region(z, region=None):
    """區域裡的點擬合一個平面、扣掉（只看區域內的起伏）。回傳 (扣掉後的整張, 區域)。"""
    z, m = _region_values(z, region)
    out = np.full(z.shape, np.nan)
    n = int(m.sum())
    if n == 0:
        return out, m
    rr, cc = np.nonzero(m)
    v = z[m]
    if n >= 3:
        A = np.c_[cc, rr, np.ones(n)]
        coef, *_ = np.linalg.lstsq(A, v, rcond=None)
        v = v - A @ coef
    else:
        v = v - v.mean()
    out[m] = v
    return out, m


def iso_roughness(z, region=None, dx=1.0, dy=1.0, level=True):
    """ISO 25178 面粗糙度（和 Gwyddion 的 Statistical Quantities 一樣，先扣掉區域內的平面）：
        Sa 算術平均、Sq 均方根、Sp 最高峰、Sv 最深谷（正值）、Sz = Sp + Sv、Ssk 偏斜度、Sku 峰度。"""
    zz, m = (level_region(z, region) if level else _region_values(z, region))
    v = np.asarray(zz, float)[m]
    n = int(v.size)
    nan = float("nan")
    out = {"Sa": nan, "Sq": nan, "Sp": nan, "Sv": nan, "Sz": nan, "Ssk": nan, "Sku": nan, "n": n,
           "area": n * float(dx) * float(dy)}
    if n < 3:
        return out
    d = v - v.mean()
    sq = float(np.sqrt(np.mean(d ** 2)))
    out.update(Sa=float(np.mean(np.abs(d))), Sq=sq, Sp=float(d.max()), Sv=float(-d.min()), Sz=float(d.max() - d.min()))
    if sq > 0:
        out.update(Ssk=float(np.mean(d ** 3) / sq ** 3), Sku=float(np.mean(d ** 4) / sq ** 4))
    return out


def _merge_shallow(lab, hs, dh):
    """相鄰的兩塊：中間的鞍點只比矮的那個高點低一點點（< dh，雜訊造成的高點）→ 併成一塊。
    每一輪每塊最多併一次、從最淺的開始（像 h-maxima：真的兩個顆粒中間有明顯的凹谷，不會被併掉）。"""
    n = int(lab.max())
    if n < 2:
        return lab
    peak = np.full(n + 1, -np.inf)
    np.maximum.at(peak, lab.ravel(), hs.ravel())
    pa, pb, ps = [], [], []
    for a, b, ha, hb in ((lab[:, :-1], lab[:, 1:], hs[:, :-1], hs[:, 1:]),
                         (lab[:-1, :], lab[1:, :], hs[:-1, :], hs[1:, :])):
        sel = (a > 0) & (b > 0) & (a != b)
        pa.append(a[sel])
        pb.append(b[sel])
        ps.append(np.minimum(ha, hb)[sel])
    A, B, S = np.concatenate(pa), np.concatenate(pb), np.concatenate(ps)
    if A.size == 0:
        return lab
    root = np.arange(n + 1)
    for _ in range(n):
        ra, rb = root[A], root[B]
        d = ra != rb
        if not d.any():
            break
        lo, hi, s_ = np.minimum(ra, rb)[d], np.maximum(ra, rb)[d], S[d]
        key = lo.astype(np.int64) * (n + 1) + hi
        o = np.lexsort((s_, key))
        key, lo, hi, s_ = key[o], lo[o], hi[o], s_[o]
        last = np.r_[key[1:] != key[:-1], True]               # 每一對的最高鞍點
        lo, hi, s_ = lo[last], hi[last], s_[last]
        gp = np.full(n + 1, -np.inf)
        np.maximum.at(gp, root, peak)
        depth = np.minimum(gp[lo], gp[hi]) - s_
        cand = np.argsort(depth)
        cand = cand[depth[cand] < dh]
        if cand.size == 0:
            break
        used = set()
        for j in cand:
            x, y = int(lo[j]), int(hi[j])
            if x in used or y in used:
                continue
            used.update((x, y))
            root[root == y] = x
    return root[lab]


def _split_touching(m, h, sep=3, dh=0.0):
    """黏在一起的顆粒分開：每個高點當種子，連在一起的區域裡每一點分給最近的種子（只在同一塊裡分）；
    中間的凹谷比 dh 淺的（雜訊造成的高點，例如 flake 平平的頂面）再併回一塊。"""
    comp, nc = ndimage.label(m)
    if nc == 0:
        return comp, 0
    hs = ndimage.gaussian_filter(np.where(m, h, np.nanmin(h[m]) if m.any() else 0.0), 1.0)
    size = max(3, 2 * int(sep) + 1)
    seeds = (hs == ndimage.maximum_filter(hs, size=size)) & m
    sl, ns = ndimage.label(seeds)
    if ns < 2:
        return comp, nc
    per = np.bincount(comp[seeds], minlength=nc + 1)
    _, idx = ndimage.distance_transform_edt(sl == 0, return_indices=True)
    near, near_comp = sl[idx[0], idx[1]], comp[idx[0], idx[1]]
    use = m & (per[comp] >= 2) & (near_comp == comp)
    out = np.zeros(comp.shape, np.int64)
    out[use] = near[use] + nc
    keep = m & ~use
    out[keep] = comp[keep]
    if dh > 0:
        out = _merge_shallow(out, hs, dh)
    u, inv = np.unique(out, return_inverse=True)
    out = inv.reshape(out.shape)
    if u[0] != 0:                                    # 0 = 背景
        out = out + 1
    return out, int(out.max())


def grains(z, region=None, method="otsu", thr=None, pits=False, split=False, min_px=4, dx=1.0, dy=1.0):
    """標出顆粒（突起：氣泡、殘膠；pits=True 改找凹洞）。高度先扣掉區域內的平面、以中位數為 0。
    method："otsu" 自動門檻（區域裡高度的 Otsu，雜訊太大時至少取 3σ）；"manual" 用 thr（nm，高於 0 的距離）。
    split=True：黏在一起的分開（像 Gwyddion 的分水嶺）。回傳 dict(labels, items, thr, coverage, …)。"""
    zz, m = level_region(z, region)
    v = zz[m]
    res = {"ok": False, "labels": np.zeros(np.shape(z), np.int64), "items": [], "thr": None, "n": 0,
           "coverage": 0.0, "area": int(m.sum()) * float(dx) * float(dy), "reason": ""}
    if v.size < 10:
        res["reason"] = "範圍裡的點太少（框大一點）"
        return res
    med = float(np.median(v))
    h = np.where(m, (zz - med) * (-1.0 if pits else 1.0), np.nan)
    hv = h[m]
    sig = float(1.4826 * np.median(np.abs(hv - np.median(hv))))      # 雜訊（用中位數絕對偏差，顆粒不影響）
    if method == "manual" and thr is not None:
        t = float(thr)
    else:
        t = max(otsu(hv), 3.0 * sig)
    res["thr"], res["noise"] = t, sig
    mk = m & np.isfinite(h) & (h > t)
    if min_px > 1:
        mk = ndimage.binary_opening(mk, iterations=1) if mk.sum() > 0 else mk
    dh = max(2.0 * sig, 0.1 * abs(t))                # 分水嶺：凹谷至少這麼深才算兩個（雜訊的高點不算）
    lab, n = (_split_touching(mk, np.where(mk, h, 0.0), dh=dh) if split else ndimage.label(mk))
    items = []
    keep = np.zeros(n + 1, bool)
    if n:
        idx = np.arange(1, n + 1)
        cnt = ndimage.sum(np.ones_like(h), lab, idx)
        hmax = ndimage.maximum(np.nan_to_num(h), lab, idx)
        hmean = ndimage.mean(np.nan_to_num(h), lab, idx)
        cen = ndimage.center_of_mass(np.ones_like(h), lab, idx)
        for k, c, a_, b_, (cr, cc) in zip(idx, cnt, hmax, hmean, cen):
            if c < min_px:
                continue
            keep[k] = True
            area = float(c) * float(dx) * float(dy)
            items.append({"i": len(items) + 1, "label": int(k), "px": int(c), "area": area,
                          "diam": float(2 * np.sqrt(area / np.pi)), "hmax": float(a_), "hmean": float(b_),
                          "c": float(cc), "r": float(cr)})
    lab = np.where(keep[lab], lab, 0)
    items.sort(key=lambda g: -g["area"])
    for j, g in enumerate(items, 1):
        g["i"] = j
    covered = int((lab > 0).sum())
    res.update(ok=True, labels=lab, items=items, n=len(items), coverage=covered / max(int(m.sum()), 1),
               pits=bool(pits), split=bool(split), method=method)
    if not items:
        res["reason"] = f"沒有高於門檻 {t:.2f} 的{'凹洞' if pits else '顆粒'}（表面很乾淨，或門檻太高）"
    return res
