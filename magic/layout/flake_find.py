"""框選一塊範圍 → 自動找裡面的 flake，用 OM 顏色校正估厚度，挑出目標厚度的（不用一點一點描）。

步驟（座標都是照片 pixel）：
  1. 基板顏色：框外面多抓一圈，取最多的顏色（框裡面幾乎都是 flake 時也抓得到）。
  2. 每一點的光學對比 C = (I − I_基板) / I_基板（R、G、B）。
  3. 有校正點：每一點換成厚度（om_thickness.estimate_many），厚度相近（同一層）的連在一起的算一片；
     沒有校正點：依顏色分群（顏色差不多 = 同一個厚度），一樣連在一起的算一片。
  4. 太小的去掉、補洞、平滑 → 輪廓 → 多邊形（之後在畫布上可以拖頂點、加點、刪點）。
不碰 Tk，可以在背景執行緒跑。
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

from . import flakes as FL
from . import geom
from . import om_thickness as OM

MAX_SIDE = 900          # 框太大時先縮小（多邊形再放大回去），舊電腦也很快


def _crop(img, box, pad):
    a = FL.as_rgb(img)
    H, W = a.shape[:2]
    x0, y0, x1, y1 = box
    x0, x1 = sorted((int(round(x0)), int(round(x1))))
    y0, y1 = sorted((int(round(y0)), int(round(y1))))
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise ValueError("框太小（至少要幾十個 pixel）")
    px0, py0 = max(0, x0 - pad), max(0, y0 - pad)
    px1, py1 = min(W, x1 + pad), min(H, y1 + pad)
    return a, (x0, y0, x1, y1), (px0, py0, px1, py1)


def _cluster_colors(C, k_max=5, seed=0):
    """很簡單的 k-means（不用 sklearn）：對比的顏色分群，回傳每一點的群編號、群中心。"""
    rng = np.random.default_rng(seed)
    X = np.asarray(C, float)
    if len(X) == 0:
        return np.zeros(0, int), np.zeros((0, 3))
    sample = X[rng.choice(len(X), min(len(X), 20000), replace=False)]
    best = None
    for k in range(1, k_max + 1):
        cen = sample[rng.choice(len(sample), k, replace=False)]
        for _ in range(25):
            lab = np.argmin(((sample[:, None, :] - cen[None]) ** 2).sum(axis=2), axis=1)
            new = np.array([sample[lab == i].mean(axis=0) if np.any(lab == i) else cen[i] for i in range(k)])
            if np.allclose(new, cen, atol=1e-5):
                break
            cen = new
        inertia = float(((sample - cen[lab]) ** 2).sum()) / len(sample)
        # 多一群要讓分散度少很多才值得（避免把雜訊分成好幾群）
        if best is not None and inertia > 0.75 * best[0]:
            break
        best = (inertia, cen)
    cen = best[1]
    lab = np.argmin(((X[:, None, :] - cen[None]) ** 2).sum(axis=2), axis=1)
    return lab, cen


def _split_by_hist(t, nbins=120):
    """厚度直方圖平滑後找峰，相鄰兩個峰之間最低的地方當邊界 → 每一點的段編號（0、1、2…）。"""
    from scipy.signal import find_peaks
    t = np.asarray(t, float)
    ok = np.isfinite(t)
    if ok.sum() < 10:
        return np.zeros(t.size, int)
    lo, hi = np.percentile(t[ok], [0.2, 99.8])
    if hi - lo < 1e-6:
        return np.zeros(t.size, int)
    h, e = np.histogram(t[ok], bins=nbins, range=(lo, hi))
    hs = ndimage.gaussian_filter1d(h.astype(float), 2.0)
    pk, _ = find_peaks(np.r_[0, hs, 0], prominence=max(3.0, 0.0015 * hs.sum()))
    pk = pk - 1
    if len(pk) < 2:
        return np.zeros(t.size, int)
    edges = [e[a + int(np.argmin(hs[a:b + 1]))] for a, b in zip(pk[:-1], pk[1:])]
    out = np.digitize(np.where(ok, t, lo), edges)
    return out.astype(int)


def find_in_box(img, box, cal=None, material="", setup=None, tmin=None, tmax=None, exclude=None,
                min_area_px=40, simplify_px=1.2):
    """回傳 dict(sub (基板 RGB), calibrated, flakes=[dict(poly (pixel), area_px, C, t_nm, spread, in_range)])。"""
    a, (x0, y0, x1, y1), (px0, py0, px1, py1) = _crop(img, box, pad=40)
    big = a[py0:py1, px0:px1]
    sub = FL.substrate_color(big)
    roi = a[y0:y1, x0:x1]
    k = int(np.ceil(max(roi.shape[:2]) / MAX_SIDE))
    if k > 1:
        roi = roi[::k, ::k]
    roi = ndimage.gaussian_filter(roi, sigma=(1.0, 1.0, 0))
    s = np.where(sub > 1e-6, sub, 1e-6)
    C = (roi - s) / s
    d = np.sqrt(((roi - sub) ** 2).sum(axis=2))
    base = d[d < np.percentile(d, 40)]
    noise = float(np.std(base)) if base.size else 3.0
    fg = d > max(4.0, 3.5 * noise)                      # 薄的 hBN 對比只有幾 %：門檻跟著雜訊走
    fg &= ~FL.gold_mask(roi)
    if exclude is not None:
        ex = np.asarray(exclude, bool)[y0:y1, x0:x1]
        fg &= ~(ex[::k, ::k] if k > 1 else ex)
    fg = ndimage.binary_opening(fg, iterations=1)
    # 顏色差不多（= 厚度差不多）分成一群；同一群裡連在一起的算一片。有校正點時每一片再換算厚度。
    calibrated = cal is not None and bool(material) and len(OM.points_for(cal, material, setup)) >= 2
    labels = np.zeros(fg.shape, int)
    if calibrated:                                        # 有校正：每一點換成厚度，厚度直方圖的谷分開不同的層
        t, _ = OM.estimate_many(cal, material, C[fg], setup)
        labels[fg] = _split_by_hist(t) + 1
    else:                                                 # 沒有校正：顏色分群
        lab, cen = _cluster_colors(C[fg])
        labels[fg] = lab + 1
    out = []
    taken = np.zeros(fg.shape, bool)                      # 已經算過的地方（邊緣的過渡色不要變成另一片）
    regions = []
    for v in np.unique(labels[labels > 0]):
        raw = labels == v
        mask = ndimage.binary_fill_holes(ndimage.binary_closing(raw, iterations=1))
        lab_cc, n = ndimage.label(mask)
        if n == 0:
            continue
        sizes = ndimage.sum(mask, lab_cc, range(1, n + 1))
        solid = ndimage.sum(raw, lab_cc, range(1, n + 1))
        for i in range(n):
            if sizes[i] * k * k >= min_area_px and solid[i] >= 0.55 * sizes[i]:   # 只有一圈邊（過渡色）的不算
                regions.append((float(sizes[i]), lab_cc == i + 1))
    regions.sort(key=lambda r: -r[0])
    for size, reg in regions:
        inner = reg & taken
        if inner.sum() > 0.9 * size and not (reg & ~taken).any():
            pass                                          # 整片在另一片裡面（較薄 / 較厚的一階）：也列出來
        elif inner.sum() > 0.4 * size:                    # 和更大的一片大部分重疊、又跑出去：多半是邊緣的過渡色
            continue
        taken |= reg
        cs = FL.contours(reg)
        if not cs:
            continue
        best = max(cs, key=lambda c: abs(geom.area(c)))
        poly = geom.simplify(best, simplify_px / k) * k + np.array([x0, y0])
        if len(poly) < 3:
            continue
        cmed = np.median(C[reg & fg], axis=0) if (reg & fg).any() else np.median(C[reg], axis=0)
        rec = dict(poly=poly, area_px=float(size * k * k), C=tuple(float(v) for v in cmed), t_nm=None,
                   spread=None, in_range=None)
        if calibrated:
            est = OM.estimate(cal, material, cmed, setup)
            if est.get("ok"):
                rec["t_nm"], rec["spread"] = est["t_nm"], est["spread"]
                rec["note"] = est.get("note", "")
                lo = -np.inf if tmin is None else tmin
                hi = np.inf if tmax is None else tmax
                rec["in_range"] = bool(lo <= est["t_nm"] <= hi)
        out.append(rec)
    out.sort(key=lambda r: (not r["in_range"] if r["in_range"] is not None else 1, -r["area_px"]))
    return dict(sub=tuple(float(v) for v in sub), calibrated=calibrated, flakes=out[:40], noise=noise,
                scale=k)


def reestimate(res, cal, material, setup, tmin=None, tmax=None):
    """校正點變了（例如剛用 AFM 量過的一片加了校正）：每一片用它的顏色重新換算厚度、是不是在目標範圍裡。
    描好的邊不變。回傳 res（原地改）。"""
    calibrated = cal is not None and bool(material) and len(OM.points_for(cal, material, setup)) >= 2
    res["calibrated"] = calibrated
    lo = -np.inf if tmin is None else tmin
    hi = np.inf if tmax is None else tmax
    for f in res["flakes"]:
        f["t_nm"], f["spread"], f["in_range"] = None, None, None
        f["note"] = ""
        if not calibrated:
            continue
        est = OM.estimate(cal, material, f["C"], setup)
        if est.get("ok"):
            f["t_nm"], f["spread"] = est["t_nm"], est["spread"]
            f["note"] = est.get("note", "")
            f["in_range"] = bool(lo <= est["t_nm"] <= hi)
    return res

