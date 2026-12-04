"""OM 照片自動對位（不用點三點、不用查座標）。

  1. 設計圖 ↔ 照片（design_match）：照片裡金色的東西（marker、引線、pad）和 DXF 範本畫成的圖比對形狀，
     找出縮放、旋轉（0 / 90 / 180 / 270°）、平移。用的是整個形狀（不只中心點）：每個 marker 長得不一樣
     （編碼 marker）時位置是唯一的；長得一樣排成格子時會給好幾個可能，讓人挑。
  2. 照片 ↔ 照片（register）：不同倍率的同一個地方。高倍率照片縮小後在低倍率照片裡找位置（縮放比例也一起找），
     所以只要一張對到設計圖（通常是看得到 pad 的低倍率），其他倍率一張接一張自動對好（chain）。
  3. 精修（refine）：照片裡每個完整的 marker（被照片邊緣切到的不算）都配到設計圖上的那一個，
     用全部的點最小平方擬合，列出每個 marker 的誤差。

照片右下角的比例尺（藍線 + 白底的字）會先蓋掉，不然兩張照片的比例尺會互相對上。
座標慣例和 affine.py 一樣：pixel 的連續座標（第 i 個 pixel 佔 [i, i+1)）→ µm（y 向上）。全部在背景執行緒做，不碰 Tk。
"""
from __future__ import annotations

import math

import numpy as np
from scipy import ndimage

from . import flakes as FL
from .affine import Affine

ROTS = (0, 90, 180, 270)


# ---------------------------------------------------------------------------------------------- 比例尺、顏色
def scalebar(img):
    """照片上的比例尺（純藍色的橫線，上面白底的字）→ dict(p1, p2, px, box) 或 None。box = 要蓋掉的範圍。"""
    a = FL.as_rgb(img)
    R, G, B = a[..., 0], a[..., 1], a[..., 2]
    blue = (B > 170) & (R < 90) & (G < 90) & (B - np.maximum(R, G) > 110)
    if not blue.any():
        return None
    lab, n = ndimage.label(blue)
    best = None
    for sl in ndimage.find_objects(lab):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if w >= 25 and h <= max(14, w / 6) and (best is None or w > best[1].stop - best[1].start):
            best = sl
    if best is None:
        return None
    H, W = a.shape[:2]
    y0, y1, x0, x1 = best[0].start, best[0].stop, best[1].start, best[1].stop
    pad = max(6, int(0.01 * max(H, W)))
    box = (max(0, x0 - pad), max(0, y0 - int(0.06 * H) - pad), min(W, x1 + pad), min(H, y1 + pad))
    yc = (y0 + y1) / 2
    return {"p1": [float(x0), float(yc)], "p2": [float(x1), float(yc)], "px": float(x1 - x0), "box": box}


def overlay_mask(shape, sb):
    """True = 可以用的 pixel（比例尺的範圍是 False）。"""
    ok = np.ones(shape[:2], bool)
    if sb:
        x0, y0, x1, y1 = sb["box"]
        ok[y0:y1, x0:x1] = False
    return ok


def gold(img, sb=None):
    """金色（marker、引線、pad）→ bool。比例尺蓋掉。"""
    m = FL.gold_mask(img)
    if sb:
        m &= overlay_mask(m.shape, sb)
    return m


def gray(img, sb=None):
    """灰階（比例尺的範圍填中位數）。"""
    a = FL.as_rgb(img)
    g = a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114
    if sb:
        ok = overlay_mask(g.shape, sb)
        g = np.where(ok, g, np.median(g[ok]))
    return g.astype(np.float32)


def _resize(a, shape):
    """面積平均縮放（縮小時不會漏掉細的 marker）。shape = (列, 欄)。"""
    from PIL import Image
    a = np.asarray(a, np.float32)
    im = Image.fromarray(a, mode="F")
    return np.asarray(im.resize((max(1, int(shape[1])), max(1, int(shape[0]))), Image.BOX), np.float32)


def _rot(a, k):
    return np.rot90(a, k) if k % 4 else a


def _rot_map(k, W, H):
    """照片的連續座標 (c, r) → 轉 k×90° 後陣列的連續座標：回傳 2×3 矩陣 [c', r'] = M @ [c, r, 1]。"""
    k %= 4
    return [np.array([[1, 0, 0], [0, 1, 0]], float), np.array([[0, 1, 0], [-1, 0, W]], float),
            np.array([[-1, 0, W], [0, -1, H]], float), np.array([[0, -1, H], [1, 0, 0]], float)][k]


# ---------------------------------------------------------------------------------------------- NCC（FFT）
def _box(a, th, tw):
    """每個位置（樣板左上角）往右下 th × tw 的總和（只算樣板完全在裡面的位置）。"""
    c = np.pad(np.cumsum(np.cumsum(a, 0), 1), ((1, 0), (1, 0)))
    return c[th:, tw:] - c[:-th, tw:] - c[th:, :-tw] + c[:-th, :-tw]


def ncc(D, T):
    """零均值正規化相關（樣板 T 完全在 D 裡面的每個位置）→ (分數圖, 樣板的能量)。"""
    D = np.asarray(D, np.float64)
    T = np.asarray(T, np.float64)
    h, w = D.shape
    th, tw = T.shape
    if th > h or tw > w or th < 2 or tw < 2:
        return None
    t = T - T.mean()
    et = float((t * t).sum())
    if et <= 1e-12:
        return None
    F = np.fft.rfft2(D) * np.conj(np.fft.rfft2(t, s=(h, w)))
    num = np.fft.irfft2(F, s=(h, w))[: h - th + 1, : w - tw + 1]
    n = th * tw
    s1 = _box(D, th, tw)
    s2 = _box(D * D, th, tw)
    var = np.maximum(s2 - s1 * s1 / n, 0)
    den = np.sqrt(var * et)
    out = np.where(den > 1e-9 * max(et, 1.0), num / np.maximum(den, 1e-30), 0.0)
    return out


def _peak(m):
    i = int(np.argmax(m))
    y, x = divmod(i, m.shape[1])
    v = float(m[y, x])
    dy = dx = 0.0
    if 0 < y < m.shape[0] - 1:
        a, b, c = m[y - 1, x], m[y, x], m[y + 1, x]
        d = a - 2 * b + c
        dy = 0.5 * (a - c) / d if d < 0 else 0.0
    if 0 < x < m.shape[1] - 1:
        a, b, c = m[y, x - 1], m[y, x], m[y, x + 1]
        d = a - 2 * b + c
        dx = 0.5 * (a - c) / d if d < 0 else 0.0
    return v, y + max(-0.5, min(0.5, dy)), x + max(-0.5, min(0.5, dx))


def _peaks(m, k=4, rad=6):
    """前 k 個峰（彼此相隔 rad 以上）。"""
    m = m.copy()
    out = []
    for _ in range(k):
        v, y, x = _peak(m)
        if not np.isfinite(v) or v <= -1:
            break
        out.append((v, y, x))
        yi, xi = int(round(y)), int(round(x))
        m[max(0, yi - rad):yi + rad + 1, max(0, xi - rad):xi + rad + 1] = -2
    return out


# ---------------------------------------------------------------------------------------------- 設計圖
def raster(polys, x0, ytop, res, shape, ss=2):
    """µm 的多邊形 → 0–1 的圖（左上角 (x0, ytop)、每 pixel res µm、y 向下）。ss = 超取樣（邊緣是灰階）。"""
    from PIL import Image, ImageDraw
    H, W = int(shape[0]), int(shape[1])
    im = Image.new("L", (W * ss, H * ss), 0)
    dr = ImageDraw.Draw(im)
    x1, ybot = x0 + W * res, ytop - H * res
    for p in polys:
        p = np.asarray(p, float)
        if len(p) < 3:
            continue
        if p[:, 0].max() < x0 or p[:, 0].min() > x1 or p[:, 1].max() < ybot or p[:, 1].min() > ytop:
            continue
        q = np.c_[(p[:, 0] - x0) / res * ss, (ytop - p[:, 1]) / res * ss]
        if np.abs(q).max() > 1e7:
            continue
        dr.polygon([tuple(v) for v in q], fill=255)
    a = np.asarray(im, np.float32) / 255.0
    if ss > 1:
        a = a.reshape(H, ss, W, ss).mean(axis=(1, 3))
    return a


def _bbox(polys):
    pts = np.vstack([np.asarray(p, float) for p in polys if len(p)])
    return pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()


def design_match(img, polys, center, radius, scales=None, rots=(0,), sb=None, tw=160, max_d=900, top=6,
                 progress=None):
    """照片 ↔ 設計圖（金色的形狀）→ [dict(aff, score, s, rot, center)]，分數由高到低（不同位置的可能各一個）。

    polys：設計圖上會鍍金的形狀（µm）；center / radius：照片中心大概在哪裡、差多遠以內（µm）；
    scales：要試的 µm/pixel（None = 依搜尋範圍自動，從很高倍率到很低倍率）；tw：比對時照片縮成幾 pixel 寬。"""
    H, W = np.asarray(img).shape[:2]
    m = gold(img, sb).astype(np.float32)
    if m.mean() < 1e-4:
        return []
    if scales is None:
        scales = np.exp(np.linspace(math.log(0.04 * radius / W), math.log(3.0 * radius / W), 48))
    cand = []
    tot = len(scales) * len(rots)
    k = 0
    for rot in rots:
        kk = (rot // 90) % 4
        mr = _rot(m, kk)
        Hr, Wr = mr.shape
        for s in scales:
            k += 1
            if progress:
                progress(k, tot)
            half = np.array([Wr, Hr]) * s / 2
            span = 2 * radius + 2 * half
            rd = max(s * Wr / tw, span.max() / max_d)    # 樣板 1 pixel = rd µm（搜尋範圍大時解析度降一點）
            z = s / rd                                    # 照片 → 樣板
            tw_s, th = int(round(Wr * z)), max(2, int(round(Hr * z)))
            if tw_s < 40:                                 # 樣板太小、看不出形狀：這個倍率不試
                continue
            T = _resize(mr, (th, tw_s))
            if T.max() <= 0:
                continue
            Wd, Hd = int(math.ceil(span[0] / rd)) + 2, int(math.ceil(span[1] / rd)) + 2
            x0 = center[0] - radius - half[0] - rd
            ytop = center[1] + radius + half[1] + rd
            D = raster(polys, x0, ytop, rd, (Hd, Wd))
            if D.max() <= 0:
                continue
            sc = ncc(D, T)
            if sc is None:
                continue
            for v, oy, ox in _peaks(sc, 3, rad=max(3, tw_s // 10)):
                M = _rot_map(kk, W, H)
                X0, Y0 = x0 + ox * rd, ytop - oy * rd
                A = np.array([[s, 0, X0], [0, -s, Y0]], float)
                full = A[:, :2] @ M[:, :2]
                aff = Affine(np.c_[full, A[:, :2] @ M[:, 2] + A[:, 2]])
                cand.append({"aff": aff, "score": float(v), "s": float(s), "rot": int(rot),
                             "center": aff(np.array([W / 2, H / 2])).tolist()})
    cand.sort(key=lambda c: -c["score"])
    out = []
    for c in cand:                                        # 同一個位置（差不到照片寬的 1/8）只留一個
        if all(np.hypot(*(np.subtract(c["center"], o["center"]))) > max(W, H) * c["s"] / 8 or o["rot"] != c["rot"]
               for o in out):
            out.append(c)
        if len(out) >= top:
            break
    return out


def design_refine_scale(img, polys, c, sb=None, tw=320, steps=9, span=0.12):
    """design_match 找到的位置附近，用細一點的縮放步長、大一點的樣板再找一次（更準）。"""
    s0 = c["s"]
    H, W = np.asarray(img).shape[:2]
    rad = max(W, H) * s0 * 0.15
    best = c
    for s in s0 * np.exp(np.linspace(-span, span, steps)):
        r = design_match(img, polys, c["center"], rad, scales=[s], rots=(c["rot"],), sb=sb, tw=tw, max_d=1400, top=1)
        if r and r[0]["score"] > best["score"]:
            best = r[0]
    return best


# ---------------------------------------------------------------------------------------------- 精修：每個 marker
def photo_blobs(img, sb=None, min_px=12):
    """照片裡完整的金色區塊（碰到照片邊緣、比例尺的不算）→ [dict(c (連續座標), area, bbox)]。"""
    m = ndimage.binary_opening(gold(img, sb), iterations=1)
    lab, n = ndimage.label(m)
    if n == 0:
        return []
    H, W = m.shape
    ok = overlay_mask(m.shape, sb)
    out = []
    objs = ndimage.find_objects(lab)
    idx = range(1, n + 1)
    areas = ndimage.sum(m, lab, idx)
    cms = ndimage.center_of_mass(m, lab, idx)
    for sl, a, cm, i in zip(objs, areas, cms, idx):
        if a < min_px:
            continue
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        if y0 <= 1 or x0 <= 1 or y1 >= H - 1 or x1 >= W - 1:
            continue
        ring = ndimage.binary_dilation(lab[max(0, y0 - 3):y1 + 3, max(0, x0 - 3):x1 + 3] == i, iterations=3)
        if not ok[max(0, y0 - 3):y1 + 3, max(0, x0 - 3):x1 + 3][ring].all():
            continue
        out.append({"c": (float(cm[1]) + 0.5, float(cm[0]) + 0.5), "area": float(a), "bbox": (x0, y0, x1, y1)})
    return out


def design_marks(polys, gap=1.0, max_size=None):
    """設計圖上的形狀：靠在一起（相距 gap µm 以內）的多邊形合成一個 marker → [dict(c, area, bbox)]。"""
    from . import geom
    items = []
    for p in polys:
        p = np.asarray(p, float)
        if len(p) < 3:
            continue
        a = abs(geom.area(p))
        if a <= 0:
            continue
        items.append((p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max(), a, np.array(geom.centroid(p))))
    n = len(items)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    order = sorted(range(n), key=lambda i: items[i][0])
    for a_i, i in enumerate(order):                   # 掃描線：只比 x 範圍重疊的
        xi0, yi0, xi1, yi1 = items[i][:4]
        for j in order[a_i + 1:]:
            if items[j][0] > xi1 + gap:
                break
            xj0, yj0, xj1, yj1 = items[j][:4]
            if yj0 <= yi1 + gap and yi0 <= yj1 + gap:
                parent[find(i)] = find(j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    out = []
    for g in groups.values():
        if len(g) > 1:                                # 合起來的 marker 裡每一塊也留著（照片裡斜對角的兩格常常是分開的兩塊）
            for i in g:
                x0, y0, x1, y1, a, c = items[i]
                if not max_size or max(x1 - x0, y1 - y0) <= max_size:
                    out.append({"c": (float(c[0]), float(c[1])), "area": float(a), "bbox": (x0, y0, x1, y1), "part": True})
        A = sum(items[i][4] for i in g)
        c = sum(items[i][5] * items[i][4] for i in g) / A
        bb = (min(items[i][0] for i in g), min(items[i][1] for i in g), max(items[i][2] for i in g),
              max(items[i][3] for i in g))
        if max_size and max(bb[2] - bb[0], bb[3] - bb[1]) > max_size:
            continue
        out.append({"c": (float(c[0]), float(c[1])), "area": float(A), "bbox": bb})
    return out


def refine(img, aff, marks, sb=None, iters=3, blobs=None):
    """用每個完整的 marker 精修 → dict(ok, aff, pairs [(px, µm)], res (µm), rms, n, note)。"""
    blobs = photo_blobs(img, sb) if blobs is None else blobs
    out = {"ok": False, "aff": aff, "pairs": [], "res": [], "rms": np.nan, "n": 0, "note": ""}
    if not blobs or not marks:
        out["note"] = "照片裡沒有完整的 marker（被邊緣切到的不算）"
        return out
    mc = np.array([m["c"] for m in marks])
    ma = np.array([m["area"] for m in marks])
    from scipy.spatial import cKDTree
    tree = cKDTree(mc)
    cur = aff
    pairs = []
    for it in range(iters):
        s = math.sqrt(abs(np.linalg.det(cur.M[:, :2])))
        pairs = []
        used = set()
        for b in sorted(blobs, key=lambda b: -b["area"]):
            q = cur(np.array(b["c"]))
            area_um = b["area"] * s * s
            tol = max(4 * s, 0.35 * math.sqrt(area_um)) * (2.0 if it == 0 else 1.0)
            best = None
            for d, j in zip(*tree.query(q, k=6, distance_upper_bound=tol)):
                if not np.isfinite(d) or j in used:
                    continue
                r = abs(math.log(area_um / ma[j]))       # 面積最像的那一個（整個 marker 或其中一塊）
                if r < math.log(2.0) and (best is None or r < best[0]):
                    best = (r, j)
            if best is not None:
                pairs.append((b["c"], tuple(mc[best[1]])))
                used.add(best[1])
        if len(pairs) >= 3:
            px = np.array([p for p, _ in pairs])
            um = np.array([q for _, q in pairs])
            try:
                cur = Affine.solve(px, um)
                res = np.linalg.norm(cur(px) - um, axis=1)
                keep = res <= max(3 * np.median(res), 0.5 * s)  # 配錯的（誤差特別大的）拿掉再擬合一次
                if 3 <= keep.sum() < len(pairs):
                    pairs = [p for p, k in zip(pairs, keep) if k]
                    cur = Affine.solve(px[keep], um[keep])
            except ValueError:
                break
        elif len(pairs) == 2:                          # 只有兩個：只修平移、縮放、旋轉（相似轉換）
            cur = similarity(np.array([p for p, _ in pairs]), np.array([q for _, q in pairs]), cur)
    if not pairs:
        out["note"] = "照片裡的 marker 配不到設計圖上的 marker"
        return out
    px = np.array([p for p, _ in pairs])
    um = np.array([q for _, q in pairs])
    res = np.linalg.norm(cur(px) - um, axis=1)
    out.update(ok=len(pairs) >= 2, aff=cur, pairs=[(list(map(float, p)), list(map(float, q))) for p, q in pairs],
               res=res.tolist(), rms=float(np.sqrt(np.mean(res ** 2))), n=len(pairs))
    if len(pairs) < 3:
        out["note"] = f"只有 {len(pairs)} 個 marker 配得到：用相似轉換（不修歪斜）"
    return out


def similarity(px, um, keep=None):
    """兩個點以上 → 相似轉換（縮放 + 旋轉 + 平移；照片 y 向下，所以會翻 y）。"""
    px = np.asarray(px, float)
    um = np.asarray(um, float)
    z1 = (px[:, 0] - px[:, 0].mean()) + 1j * -(px[:, 1] - px[:, 1].mean())
    z2 = (um[:, 0] - um[:, 0].mean()) + 1j * (um[:, 1] - um[:, 1].mean())
    a = (np.conj(z1) @ z2) / max(float(np.real(np.conj(z1) @ z1)), 1e-12)
    L = np.array([[a.real, a.imag], [a.imag, -a.real]])     # [x, -y] 乘上 a
    t = um.mean(axis=0) - L @ px.mean(axis=0)
    return Affine(np.c_[L, t])


# ---------------------------------------------------------------------------------------------- 照片 ↔ 照片
def _prep(g):
    g = ndimage.gaussian_filter(g, 1.0) - ndimage.uniform_filter(g, size=max(7, min(g.shape) // 10))
    return g.astype(np.float32)


def _scan(R, gn, ks, f):
    """在 R（已經縮放、帶通）裡找 gn（原尺寸灰階）縮成 k 倍、再乘 f 的樣板 → (最好的, [(k, 分數)])。"""
    Hn, Wn = gn.shape
    best, curve = None, []
    for k in ks:
        tw, th = int(round(Wn * k * f)), int(round(Hn * k * f))
        if tw < 24 or th < 18 or tw >= R.shape[1] or th >= R.shape[0]:
            continue
        sc = ncc(R, _prep(_resize(gn, (th, tw))))
        if sc is None:
            continue
        v, oy, ox = _peak(sc)
        curve.append((k, v))
        if best is None or v > best[0]:
            best = (v, k, oy, ox, tw, th)
    return best, curve


def _crop(g, cx, cy, hw, hh):
    H, W = g.shape
    x0, x1 = int(max(0, cx - hw)), int(min(W, cx + hw))
    y0, y1 = int(max(0, cy - hh)), int(min(H, cy + hh))
    return g[y0:y1, x0:x1], x0, y0


def register(ref, new, ref_sb=None, new_sb=None, k_range=(0.1, 0.85), work=480, steps=40, progress=None):
    """new（高倍率）在 ref（低倍率）裡的位置和縮放 → dict(ok, score, k, M (new 的 pixel → ref 的 pixel，2×3))。
    k = new 的 1 pixel 是 ref 的幾 pixel（< 1）。三段：粗找（縮小的整張）→ 細找 → 精找（原尺寸附近）。"""
    gr = gray(ref, ref_sb)
    gn = gray(new, new_sb)
    Hr, Wr = gr.shape
    Hn, Wn = gn.shape
    f = work / max(Hr, Wr)
    R = _prep(_resize(gr, (round(Hr * f), round(Wr * f))))
    ks = np.exp(np.linspace(math.log(k_range[0]), math.log(k_range[1]), steps))
    if progress:
        progress(0, 3)
    best, _ = _scan(R, gn, ks, f)
    if best is None:
        return {"ok": False, "score": 0.0}
    v, k, oy, ox, tw, th = best
    cx, cy = (ox + tw / 2) / f, (oy + th / 2) / f       # 在 ref 原尺寸的中心
    score, M = v, np.array([[tw / f / Wn, 0, ox / f], [0, th / f / Hn, oy / f]], float)
    for stage, (mul, span, n) in enumerate(((2.0, 0.06, 9), (4.0, 0.016, 9))):
        if progress:
            progress(stage + 1, 3)
        fs = min(1.0, mul * f)
        crop, x0, y0 = _crop(gr, cx, cy, Wn * k * 0.7 + 24 / fs, Hn * k * 0.7 + 24 / fs)
        Rc = _prep(_resize(crop, (round(crop.shape[0] * fs), round(crop.shape[1] * fs))))
        b2, curve = _scan(Rc, gn, k * np.exp(np.linspace(-span, span, n)), fs)
        if b2 is None or b2[0] < score * 0.9:
            break
        vv, kk, oyy, oxx, tw2, th2 = b2
        if len(curve) >= 3:                               # 分數對 log k 拋物線 → k 再準一點（位置照最好的那一格）
            lk = np.log([c[0] for c in curve])
            vs = np.array([c[1] for c in curve])
            a2, a1, _ = np.polyfit(lk, vs, 2)
            if a2 < 0:
                kp = math.exp(-a1 / (2 * a2))
                if abs(math.log(kp / kk)) < span:
                    kk = kp
        sx, sy = tw2 / fs / Wn, th2 / fs / Hn
        x_off, y_off = x0 + oxx / fs, y0 + oyy / fs
        # 樣板大小是整數 pixel：中心放在找到的位置，縮放用拋物線的 k
        cxn, cyn = x_off + sx * Wn / 2, y_off + sy * Hn / 2
        M = np.array([[kk, 0, cxn - kk * Wn / 2], [0, kk, cyn - kk * Hn / 2]], float)
        score, k, cx, cy = vv, kk, cxn, cyn
    if score > 0.3:
        M = _quad_refine(gr, gn, M, min(1.0, 4 * f))
    return {"ok": bool(score > 0.3), "score": float(score), "k": float(math.sqrt(abs(np.linalg.det(M[:, :2])))), "M": M}


def _quad_refine(gr, gn, M, fs, rounds=2):
    """把高倍率照片切成 3×3 塊，每一塊各自在低倍率照片裡找位置（樣板小、只在預測位置附近找），
    用這些點的位置算相似轉換：縮放、旋轉比只用整張找準很多。紋理太少的塊不用。"""
    Hn, Wn = gn.shape
    for _ in range(rounds):
        k = math.sqrt(abs(np.linalg.det(M[:, :2])))
        src, dst = [], []
        for gy in range(3):
            for gx in range(3):
                x0, x1 = int(gx * Wn / 3), int((gx + 1) * Wn / 3)
                y0, y1 = int(gy * Hn / 3), int((gy + 1) * Hn / 3)
                sub = gn[y0:y1, x0:x1]
                if sub.std() < 1e-3:
                    continue
                tw, th = int(round(sub.shape[1] * k * fs)), int(round(sub.shape[0] * k * fs))
                if tw < 16 or th < 12:
                    continue
                c_new = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
                c_ref = M[:, :2] @ c_new + M[:, 2]
                hw, hh = sub.shape[1] * k * 0.5 + 12 / fs, sub.shape[0] * k * 0.5 + 12 / fs
                crop, cx0, cy0 = _crop(gr, c_ref[0], c_ref[1], hw * 1.6, hh * 1.6)
                if crop.shape[0] < 8 or crop.shape[1] < 8:
                    continue
                Rc = _prep(_resize(crop, (round(crop.shape[0] * fs), round(crop.shape[1] * fs))))
                T = _prep(_resize(sub, (th, tw)))
                sc = ncc(Rc, T)
                if sc is None:
                    continue
                v, oy, ox = _peak(sc)
                if v < 0.45:
                    continue
                sx, sy = tw / fs / sub.shape[1], th / fs / sub.shape[0]
                got = np.array([cx0 + ox / fs + sx * sub.shape[1] / 2, cy0 + oy / fs + sy * sub.shape[0] / 2])
                src.append(c_new)
                dst.append(got)
        if len(src) < 3:
            return M
        src, dst = np.array(src), np.array(dst)
        # 相似轉換（照片之間只有縮放、旋轉、平移；兩張 y 都向下）
        z1 = (src[:, 0] - src[:, 0].mean()) + 1j * (src[:, 1] - src[:, 1].mean())
        z2 = (dst[:, 0] - dst[:, 0].mean()) + 1j * (dst[:, 1] - dst[:, 1].mean())
        a = (np.conj(z1) @ z2) / max(float(np.real(np.conj(z1) @ z1)), 1e-12)
        L = np.array([[a.real, -a.imag], [a.imag, a.real]])
        t = dst.mean(axis=0) - L @ src.mean(axis=0)
        res = np.linalg.norm(src @ L.T + t - dst, axis=1)
        if len(src) >= 4 and res.max() > 3 * max(np.median(res), 0.3):   # 拿掉配錯的那一塊
            keep = res <= 3 * max(np.median(res), 0.3)
            if keep.sum() >= 3:
                src, dst = src[keep], dst[keep]
                z1 = (src[:, 0] - src[:, 0].mean()) + 1j * (src[:, 1] - src[:, 1].mean())
                z2 = (dst[:, 0] - dst[:, 0].mean()) + 1j * (dst[:, 1] - dst[:, 1].mean())
                a = (np.conj(z1) @ z2) / max(float(np.real(np.conj(z1) @ z1)), 1e-12)
                L = np.array([[a.real, -a.imag], [a.imag, a.real]])
                t = dst.mean(axis=0) - L @ src.mean(axis=0)
        if abs(math.log(abs(a) / k)) > 0.1:            # 差太多：不像是同一個解，不改
            return M
        M = np.c_[L, t]
    return M


def compose(ref_aff, M):
    """new 的 pixel →（M）→ ref 的 pixel →（ref_aff）→ µm。"""
    L = ref_aff.M[:, :2] @ M[:, :2]
    t = ref_aff.M[:, :2] @ M[:, 2] + ref_aff.M[:, 2]
    return Affine(np.c_[L, t])


def register_any(a, b, a_sb=None, b_sb=None, progress=None):
    """a、b 哪一張倍率高都可以：先試 b 在 a 裡面，再試 a 在 b 裡面 → dict(ok, score, M (b 的 pixel → a 的 pixel))。"""
    r1 = register(a, b, a_sb, b_sb, progress=progress)
    if r1["ok"] and r1["score"] > 0.6:
        return r1
    r2 = register(b, a, b_sb, a_sb, progress=progress)
    if r2.get("ok") and r2["score"] > r1.get("score", 0):
        M = r2["M"]                                       # a 的 pixel → b 的 pixel：反過來
        L = np.linalg.inv(M[:, :2])
        return dict(r2, M=np.c_[L, -L @ M[:, 2]], k=1.0 / r2["k"])
    return r1


# ---------------------------------------------------------------------------------------------- 一串照片
def chain(images, anchors, sbs=None, order=None, progress=None, min_score=0.45, refine_fn=None):
    """images：[照片陣列]；anchors：{編號: Affine}（已經對好的）；order：照片的順序（例如拍照時間：倍率通常一張接一張變），
    先試順序上最靠近的已對好的照片。一次對一張，對好的馬上可以當下一張的參考。
    → {編號: dict(aff, ref, score, k)}（對不上的不在裡面）。"""
    n = len(images)
    sbs = sbs or [None] * n
    done = {i: {"aff": a, "ref": None, "score": 1.0, "k": 1.0} for i, a in anchors.items()}
    order = list(order) if order else list(range(n))
    tried = set()
    while len(done) < n:
        pairs = []
        for i in order:
            if i in done:
                continue
            for ref in done:
                if (ref, i) not in tried:
                    pairs.append((abs(order.index(ref) - order.index(i)), -done[ref]["score"], ref, i))
        if not pairs:
            break
        pairs.sort()
        _, _, ref, i = pairs[0]
        tried.add((ref, i))
        r = register_any(images[ref], images[i], sbs[ref], sbs[i])
        if progress:
            progress(len(done), n)
        if r.get("ok") and r["score"] >= min_score:
            aff = compose(done[ref]["aff"], r["M"])
            if refine_fn is not None:                     # 例如用這張照片自己的 marker 精修：下一張接著用更準的
                aff = refine_fn(i, aff) or aff
            done[i] = {"aff": aff, "ref": ref, "score": r["score"], "k": r["k"]}
    return {i: v for i, v in done.items() if i not in anchors}


def synth_points(aff, W, H):
    """沒有 marker 可以配時（從別張照片配準來的）：照片上三點和檢查點 → (px, µm)，讓三點欄位也填得上。"""
    px = [(0.2 * W, 0.2 * H), (0.8 * W, 0.25 * H), (0.45 * W, 0.8 * H), (0.75 * W, 0.7 * H)]
    return [(list(p), aff(np.array(p)).tolist()) for p in px]


def pick_points(pairs, k=4):
    """配到的點裡挑分得最開的 k 個（三個對位點 + 檢查點）。"""
    if len(pairs) <= k:
        return list(pairs)
    px = np.array([p for p, _ in pairs])
    chosen = [int(np.argmax(np.linalg.norm(px - px.mean(axis=0), axis=1)))]
    while len(chosen) < k:
        d = np.min(np.linalg.norm(px[:, None, :] - px[chosen][None, :, :], axis=2), axis=1)
        if len(chosen) == 2:                         # 第三點：離前兩點連線最遠（不要三點一線）
            a, b = px[chosen[0]], px[chosen[1]]
            ab = b - a
            d = np.abs(ab[0] * (px[:, 1] - a[1]) - ab[1] * (px[:, 0] - a[0])) / max(np.linalg.norm(ab), 1e-9)
        d[chosen] = -1
        chosen.append(int(np.argmax(d)))
    return [pairs[i] for i in chosen]


# ---------------------------------------------------------------------------------------------- 每個 marker 的誤差（可以編輯）
def fit_pairs(pairs, fallback=None):
    """pairs = [{"px": 照片 pixel, "um": 設計圖 µm, "on": 要不要用}] → 用「要用」的重新擬合。
    → dict(ok, aff, res [(dx, dy) µm：照片算出來的位置 − 設計圖，全部的 pair 都算], err [µm], rms, max, n, note)。
    三個以上：一般的仿射（可以修歪斜）；兩個：相似轉換；更少：用 fallback（原本的轉換）只算誤差。"""
    pairs = list(pairs or [])
    out = {"ok": False, "aff": fallback, "res": [], "err": [], "rms": float("nan"), "max": float("nan"), "n": 0, "note": ""}
    on = [p for p in pairs if p.get("on", True) and p.get("px") is not None and p.get("um") is not None]
    out["n"] = len(on)
    aff = fallback
    if len(on) >= 3:
        try:
            aff = Affine.solve(np.array([p["px"] for p in on], float), np.array([p["um"] for p in on], float))
            out["ok"] = True
        except ValueError:
            out["note"] = "要用的 marker 排成一直線，沒辦法擬合"
    elif len(on) == 2:
        aff = similarity(np.array([p["px"] for p in on], float), np.array([p["um"] for p in on], float))
        out["ok"] = True
        out["note"] = "只用 2 個 marker：相似轉換（不修歪斜）"
    else:
        out["note"] = "要用的 marker 少於 2 個：沒有重新擬合"
    if aff is None:
        return out
    out["aff"] = aff
    res = []
    for p in pairs:
        q = aff(np.asarray(p["px"], float))
        res.append((float(q[0] - p["um"][0]), float(q[1] - p["um"][1])))
    out["res"] = res
    out["err"] = [math.hypot(*r) for r in res]
    e_on = [e for e, p in zip(out["err"], pairs) if p.get("on", True)]
    if e_on:
        out["rms"] = float(np.sqrt(np.mean(np.square(e_on))))
        out["max"] = float(max(e_on))
    return out


NICE_GAINS = (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000)


def arrow_gain(errs, um_per_screen_px, target_px=40.0):
    """箭頭要放大幾倍：最長的箭頭大約 target_px 個螢幕 pixel（取整齊的數字：1、2、5、10、20…）。"""
    e = max([x for x in errs if np.isfinite(x)] or [0.0])
    if e <= 0 or um_per_screen_px <= 0:
        return NICE_GAINS[0]
    want = target_px * um_per_screen_px / e
    best = NICE_GAINS[0]
    for g in NICE_GAINS:
        if g <= want:
            best = g
    return best


def err_level(err_um, um_per_px):
    """誤差幾個照片 pixel：ok（< 1）、warn（1–3）、bad（> 3）。"""
    if not np.isfinite(err_um):
        return "bad"
    k = err_um / max(um_per_px, 1e-12)
    return "ok" if k < 1.0 else ("warn" if k < 3.0 else "bad")


def outliers(pairs, k=3.0, min_px=1.0, um_per_px=None, min_keep=4, max_frac=1 / 3):
    """離群的 marker → [編號]（最離譜的先）。
    每一輪：現在誤差最大的那一個先拿掉，用其他的重新擬合，看它離那個擬合多遠：
    比其他的 RMS 大 k 倍以上、而且超過 min_px 個照片 pixel → 離群，拿掉再找下一個。
    （用「不含它」的擬合來比：離譜的那一個不會把擬合拉過去、把自己的誤差藏起來）
    至少留 min_keep 個、最多拿掉 max_frac。"""
    pairs = [dict(p) for p in pairs]
    on = [i for i, p in enumerate(pairs) if p.get("on", True)]
    if um_per_px is None:
        r0 = fit_pairs(pairs)
        um_per_px = math.sqrt(abs(np.linalg.det(r0["aff"].M[:, :2]))) if r0.get("aff") is not None else 0.0
    floor = float(min_px) * float(um_per_px or 0.0)
    out = []
    limit = max(0, int(len(on) * max_frac))

    def fit_on(idx):
        for i, p in enumerate(pairs):
            p["on"] = i in idx
        return fit_pairs(pairs)
    while len(on) - 1 >= min_keep and len(out) < limit:
        r = fit_on(on)
        if not r["ok"]:
            break
        j = max(on, key=lambda i: r["err"][i])
        rest = [i for i in on if i != j]
        r2 = fit_on(rest)
        if not r2["ok"]:
            break
        e_j = r2["err"][j]
        rms_rest = float(np.sqrt(np.mean(np.square([r2["err"][i] for i in rest]))))
        if e_j > k * rms_rest and e_j > floor:
            out.append(j)
            on = rest
        else:
            break
    return out
