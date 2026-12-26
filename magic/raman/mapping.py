"""Raman mapping（分布圖）：每一點的光譜找峰 → 峰位、峰寬、強度、兩峰間距 / 比值、層數、石墨烯應變 / 摻雜、
主峰 / Si 強度比（厚度）的分布圖＋直方圖；點地圖上任一點看那一點的光譜。

逐點擬合在背景做（compute），畫面不會卡住。「快速」用每一點的最高點附近二次內插（幾千點一秒內），
「Lorentz 擬合」每一點都用和單一光譜一樣的擬合（比較準、比較慢；點太多時會先提醒）。
"""
from __future__ import annotations

import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core.registry import P, Result, analysis
from . import materials as M
from .strain_doping import decompose

QTY = ["峰位", "峰寬（FWHM）", "強度（高度）", "面積", "兩峰間距", "兩峰強度比", "層數（依材料規則）",
       "應變 ε（石墨烯）", "摻雜 n（石墨烯）", "主峰 / Si 強度比", "厚度（強度比校正）"]
METHODS = ["快速（最高點內插）", "Lorentz 擬合（慢）"]
CMAPS = ["viridis", "cividis", "magma", "coolwarm", "RdBu_r", "plasma"]
UNITS = {"峰位": "cm⁻¹", "峰寬（FWHM）": "cm⁻¹", "強度（高度）": "counts", "面積": "counts·cm⁻¹", "兩峰間距": "cm⁻¹",
         "兩峰強度比": "", "應變 ε（石墨烯）": "%", "摻雜 n（石墨烯）": "10¹² cm⁻²", "主峰 / Si 強度比": "",
         "厚度（強度比校正）": "nm", "層數（依材料規則）": ""}
MAX_FIT = 20000
WIDEN = 1.5
OM_CHOICES = ["不疊", "OM 照片（Flake 定位的對位）"]
# 疊 OM 照片：Flake 定位頁登記一個函式 get(mapping 檔路徑) → dict(photo=照片路徑, M=2×3（mapping 座標 µm → 照片 pixel）) 或 None。
# 在背景執行緒呼叫：只能讀 Flake 頁事先準備好的資料（不能碰 Tk）。
OVERLAY = {"get": None}
_CACHE = []                    # 逐點找峰的結果（換區域、色盤時不用重算）：[(key, 結果)]，最多 _CACHE_N 個
_CACHE_N = 3
_PHOTOS = []                   # 疊圖用的照片（最多 2 張）


def fast_peaks(w, spec, lo, hi):
    """spec：(N, nw)。在 [lo, hi] 內每一列找一個峰：直線背景（範圍兩端）→ 最高點 → 二次內插。
    回傳 dict(pos, height, fwhm, area, snr)，每個都是長度 N。"""
    w = np.asarray(w, float)
    m = (w >= lo) & (w <= hi)
    N = spec.shape[0]
    nan = np.full(N, np.nan)
    if m.sum() < 7:
        return dict(pos=nan, height=nan.copy(), fwhm=nan.copy(), area=nan.copy(), snr=nan.copy())
    ws = w[m]
    S = np.asarray(spec[:, m], float)
    k = max(2, ws.size // 8)
    left = np.nanmedian(S[:, :k], axis=1)
    right = np.nanmedian(S[:, -k:], axis=1)
    xl, xr = ws[:k].mean(), ws[-k:].mean()
    base = left[:, None] + (right - left)[:, None] * (ws[None, :] - xl) / max(xr - xl, 1e-9)
    C = S - base
    C = np.where(np.isfinite(C), C, -np.inf)
    i = np.argmax(C, axis=1)
    rows = np.arange(N)
    i_c = np.clip(i, 1, ws.size - 2)
    y0, y1, y2 = C[rows, i_c - 1], C[rows, i_c], C[rows, i_c + 1]
    den = y0 - 2 * y1 + y2
    with np.errstate(all="ignore"):
        dx = np.where(np.abs(den) > 1e-12, 0.5 * (y0 - y2) / den, 0.0)
    dx = np.clip(dx, -1, 1)
    step = float(np.median(np.diff(ws)))
    pos = ws[i_c] + dx * step
    height = y1 - 0.25 * (y0 - y2) * dx
    # 半高寬：最高點往兩邊找第一個低於一半的點（線性內插）
    half = height / 2
    idx = np.arange(ws.size)[None, :]
    below = C < half[:, None]
    lmask = below & (idx < i_c[:, None])
    rmask = below & (idx > i_c[:, None])
    li = np.where(lmask.any(axis=1), ws.size - 1 - np.argmax(lmask[:, ::-1], axis=1), -1)
    ri = np.where(rmask.any(axis=1), np.argmax(rmask, axis=1), -1)

    def cross(a, b):
        ya, yb = C[rows, a], C[rows, b]
        with np.errstate(all="ignore"):
            t = (half - ya) / (yb - ya)
        return ws[a] + np.clip(t, 0, 1) * (ws[b] - ws[a])
    ok = (li >= 0) & (ri >= 0)
    la = np.clip(li, 0, ws.size - 2)
    ra = np.clip(ri, 1, ws.size - 1)
    xl_ = cross(la, np.clip(la + 1, 0, ws.size - 1))
    xr_ = cross(np.clip(ra - 1, 0, ws.size - 1), ra)
    fwhm = np.where(ok, xr_ - xl_, np.nan)
    Cp = np.where(np.isfinite(C), np.clip(C, 0, None), 0)
    area = np.trapezoid(Cp, ws, axis=1) if hasattr(np, "trapezoid") else np.trapz(Cp, ws, axis=1)
    edge = np.concatenate([S[:, :k] - left[:, None], S[:, -k:] - right[:, None]], axis=1)
    noise = np.nanstd(np.diff(edge, axis=1), axis=1) / np.sqrt(2)
    with np.errstate(all="ignore"):
        snr = height / np.where(noise > 0, noise, np.nan)
    return dict(pos=pos, height=height, fwhm=fwhm, area=area, snr=snr)


def fit_peaks(w, spec, peak, others=(), profile="Lorentzian", progress=None, label=""):
    """每一列用 materials.fit_group 擬合（和單一光譜一樣）。"""
    N = spec.shape[0]
    out = {k: np.full(N, np.nan) for k in ("pos", "height", "fwhm", "area", "snr", "pos_err")}
    grp = None
    for g in M.groups([peak] + list(others)):
        if any(q["name"] == peak["name"] for q in g["peaks"]):
            grp = g
    for r in range(N):
        y = spec[r]
        if not np.isfinite(y).any():
            continue
        res, _, _ = M.fit_group(w, y, grp, profile)
        f = res.get(peak["name"])
        if f:
            for k in out:
                out[k][r] = f.get(k, np.nan)
        if progress and r % 50 == 0:
            progress(r, N, label)
    return out


def set_overlay_provider(fn):
    OVERLAY["get"] = fn


def parse_roi(text):
    """「x,y; x,y; …」（µm）→ N × 2 陣列（至少 3 點），格式不對 → None。"""
    pts = []
    for part in str(text or "").replace("；", ";").split(";"):
        part = part.strip()
        if not part:
            continue
        try:
            a, b = [float(v) for v in part.replace("，", ",").replace(" ", ",").split(",") if v.strip()][:2]
        except (ValueError, TypeError):
            return None
        pts.append((a, b))
    return np.array(pts, float) if len(pts) >= 3 else None


def roi_text(pts, nd=2):
    return "; ".join(f"{x:.{nd}f},{y:.{nd}f}" for x, y in np.asarray(pts, float))


def roi_mask(xs, ys, pts):
    """每一點（中心）在不在多邊形裡：ny × nx 的 bool。"""
    from matplotlib.path import Path
    X, Y = np.meshgrid(xs, ys)
    inside = Path(np.asarray(pts, float)).contains_points(np.c_[X.ravel(), Y.ravel()])
    return inside.reshape(len(ys), len(xs))


def match_cats(cats, text):
    """「只看哪幾類」：用「、」「,」分開；類別名稱裡有那幾個字就算（「1 層」也會選到「可能 1 層」）。
    回傳 (選到的類別編號 list, 沒對到的字 list)。"""
    toks = [t.strip() for t in str(text or "").replace("，", "、").replace(",", "、").replace(";", "、").split("、")]
    toks = [t for t in toks if t]
    sel, miss = [], []
    for t in toks:
        hit = [k for k, c in enumerate(cats) if t == c or t in c]
        if hit:
            sel += [k for k in hit if k not in sel]
        else:
            miss.append(t)
    return sel, miss


def warp_photo(photo, M, ext, max_side=900):
    """照片轉到 mapping 的座標：ext = (x0, x1, y0, y1)（µm），M：mapping 座標 → 照片 pixel（2×3）。
    回傳 uint8 陣列（第一列 = y 最大的那一邊，imshow 用 origin="upper"）。"""
    from PIL import Image
    x0, x1, y0, y1 = ext
    W, H = abs(x1 - x0), abs(y1 - y0)
    k = max_side / max(W, H, 1e-9)
    w, h = max(2, int(round(W * k))), max(2, int(round(H * k)))
    su, sv = W / w, H / h
    M = np.asarray(M, float)
    # 輸出 pixel (i, j) → mapping 座標 (x0 + (i+0.5) su, y1 − (j+0.5) sv) → 照片 pixel
    a, b, c = M[0, 0] * su, -M[0, 1] * sv, M[0, 0] * (x0 + 0.5 * su) + M[0, 1] * (y1 - 0.5 * sv) + M[0, 2]
    d, e, f = M[1, 0] * su, -M[1, 1] * sv, M[1, 0] * (x0 + 0.5 * su) + M[1, 1] * (y1 - 0.5 * sv) + M[1, 2]
    im = photo if isinstance(photo, Image.Image) else Image.fromarray(np.asarray(photo, np.uint8))
    out = im.convert("RGB").transform((w, h), Image.AFFINE, (a, b, c, d, e, f), resample=Image.BILINEAR,
                                      fillcolor=(235, 235, 235))
    return np.asarray(out)


def _photo(path):
    for p, im in _PHOTOS:
        if p == path:
            return im
    from PIL import Image
    with Image.open(path) as f:
        im = f.convert("RGB")
    _PHOTOS.append((path, im))
    del _PHOTOS[:-2]
    return im


def _peak(m, name, laser_ev):
    ps = M.shifted(m, laser_ev)
    name = (name or "").strip() or m["main"]
    q = next((q for q in ps if q["name"].lower() == name.lower()), None)
    if q is None and name.lower() == "si":
        q = M._pk("Si", 520.7, 10)
    return q


def compute_map(ds, p, progress=None):
    mp = ds.header.get("map")
    if not mp:
        raise ValueError("這個檔案不是 mapping（只有一條光譜）")
    m = M.get(p["material"])
    laser = M.LASERS.get(p.get("laser"), 2.331)
    w, cube = mp["w"], mp["cube"]
    ny, nx = cube.shape[:2]
    spec = cube.reshape(-1, w.size)
    qty = p["qty"]
    need = []
    rule = m.get("layer") or {}
    if qty in ("應變 ε（石墨烯）", "摻雜 n（石墨烯）"):
        need = ["G", "2D"]
    elif qty in ("兩峰間距", "兩峰強度比"):
        a = p.get("peak") or (rule.get("a") if rule.get("kind") == "diff" else m["main"])
        b = p.get("peak2") or (rule.get("b") if rule.get("kind") == "diff" else "")
        need = [a, b]
    elif qty == "層數（依材料規則）":
        kind = rule.get("kind")
        need = {"diff": [rule.get("a"), rule.get("b")], "presence": [rule.get("need"), rule.get("peak")],
                "position": [rule.get("peak")], "hbn": ["E2g"], "graphene": ["G", "2D"]}.get(kind, [m["main"]])
    elif qty in ("主峰 / Si 強度比", "厚度（強度比校正）"):
        need = [p.get("peak") or m["main"], "Si"]
    else:
        need = [p.get("peak") or m["main"]]
    only = str(p.get("only") or "").strip()
    lneed = []
    if only and qty != "層數（依材料規則）":                 # 只看某幾類：要多找判斷層數用的峰
        kind = rule.get("kind")
        lneed = {"diff": [rule.get("a"), rule.get("b")], "presence": [rule.get("need"), rule.get("peak")],
                 "position": [rule.get("peak")], "hbn": ["E2g"], "graphene": ["G", "2D"]}.get(kind, [])
    peaks = []
    for nm in need + [x for x in lneed if x and x not in need]:
        q = _peak(m, nm, laser)
        if q is None:
            raise ValueError(f"「{p['material']}」沒有叫「{nm}」的峰（可以用的：{'、'.join(x['name'] for x in m['peaks'])}）")
        peaks.append(q)
    out = [q["name"] for q in peaks if not w[0] < q["pos"] < w[-1]]
    if out:                                                    # v0.104：以前是一張空白的分布圖，不知道為什麼
        from ..core.suggest import guess_material
        mat = guess_material(w, np.nanmean(spec, axis=0))[0]
        raise ValueError(f"這個檔的光譜只有 {w[0]:.0f} 到 {w[-1]:.0f} cm⁻¹，沒有「{p['material']}」的 {'、'.join(out)} 峰。"
                         + (f"看起來是 {mat}：把中間的「材料」改成 {mat}" if mat and mat != p["material"] else "請換「材料」或「峰」"))
    slow = p.get("method") == METHODS[1]
    if slow and spec.shape[0] > MAX_FIT:
        raise ValueError(f"{spec.shape[0]} 點太多（Lorentz 擬合最多 {MAX_FIT} 點）：請用「快速」")
    feats = {}
    for k, q in enumerate(peaks):
        if slow:
            others = [o for o in M.shifted(m, laser) if o["name"] != q["name"]]
            feats[q["name"]] = fit_peaks(w, spec, q, others, progress=progress, label=f"擬合 {q['name']}")
        else:
            hw = q["hw"] * WIDEN                           # mapping 裡峰位的變化比較大（應變、摻雜）：範圍放寬一點
            feats[q["name"]] = fast_peaks(w, spec, q["pos"] - hw, q["pos"] + hw)
        if progress:
            progress(k + 1, len(peaks), f"{q['name']} 完成")
    thr = float(p.get("min_snr") or 0)
    f0 = feats[peaks[0]["name"]]
    valid = np.isfinite(f0["snr"]) & (f0["snr"] >= thr)
    cats = None
    note = ""
    if qty in ("峰位", "峰寬（FWHM）", "強度（高度）", "面積"):
        key = {"峰位": "pos", "峰寬（FWHM）": "fwhm", "強度（高度）": "height", "面積": "area"}[qty]
        val = f0[key]
    elif qty == "兩峰間距":
        f1 = feats[peaks[1]["name"]]
        val = f0["pos"] - f1["pos"]
        valid &= np.isfinite(f1["snr"]) & (f1["snr"] >= thr)
        note = f"{peaks[0]['name']} − {peaks[1]['name']}"
    elif qty == "兩峰強度比":
        f1 = feats[peaks[1]["name"]]
        with np.errstate(all="ignore"):
            val = f0["height"] / f1["height"]
        valid &= np.isfinite(f1["snr"]) & (f1["snr"] >= thr)
        note = f"I({peaks[0]['name']}) / I({peaks[1]['name']})"
    elif qty in ("應變 ε（石墨烯）", "摻雜 n（石墨烯）"):
        g, d2 = feats[peaks[0]["name"]], feats[peaks[1]["name"]]
        valid &= np.isfinite(d2["snr"]) & (d2["snr"] >= thr)
        origin = (1581.6, 2676.9 + 100.0 * (laser - 2.410))
        eps, n = decompose(g["pos"], d2["pos"], origin)
        val = eps if qty.startswith("應變") else n
        note = f"原點 ({origin[0]:.1f}, {origin[1]:.1f}) cm⁻¹；Lee 2012 的係數；只適用電洞摻雜"
    elif qty in ("主峰 / Si 強度比", "厚度（強度比校正）"):
        si = feats[peaks[1]["name"]]
        with np.errstate(all="ignore"):
            val = f0["area"] / si["area"]
        valid &= np.isfinite(si["snr"]) & (si["snr"] >= 3)
        if qty.startswith("厚度"):
            d = M.load_cal()
            out = np.full(val.size, np.nan)
            for i in np.where(valid)[0]:
                r = M.thickness_from_ratio(d, p["material"], p.get("setup"), float(val[i]))
                out[i] = r["t_nm"] if r.get("ok") else np.nan
            if not np.isfinite(out).any():
                note = M.thickness_from_ratio(d, p["material"], p.get("setup"), float(np.nanmedian(val[valid]))
                                              if valid.any() else np.nan).get("note", "")
            val = out
    else:                                                   # 層數（依材料規則）
        val, cats, note = _layer_map(m, rule, feats, peaks, thr)
        valid = np.isfinite(val)
    val = np.where(valid, val, np.nan).astype(float)
    only_note, keep = "", None
    if only:
        try:
            lval, lcats = (val, cats) if qty == "層數（依材料規則）" else _layer_map(m, rule, feats, peaks, thr)[:2]
        except (ValueError, KeyError) as e:
            lval, lcats = None, None
            only_note = f"「只看哪幾類」用不了：{e}"
        if lcats:
            sel, miss = match_cats(lcats, only)
            if sel:
                keep = np.isin(lval, sel)
                val = np.where(keep, val, np.nan)
                only_note = "只看：" + "、".join(lcats[k] for k in sel)
            if miss:
                only_note = (only_note + "；" if only_note else "") + \
                    f"沒有叫「{'、'.join(miss)}」的類別（有：{'、'.join(lcats)}）"
    return dict(val=val.reshape(ny, nx), x=mp["x"], y=mp["y"], w=w, cube=cube, feats={k: {kk: vv.reshape(ny, nx)
                for kk, vv in v.items()} for k, v in feats.items()}, peaks=peaks[:max(1, len(need))], cats=cats,
                note=note, only_note=only_note, keep=None if keep is None else keep.reshape(ny, nx),
                n=int(np.isfinite(val).sum()), total=int(spec.shape[0]), unit=UNITS.get(qty, ""))


def _layer_map(m, rule, feats, peaks, thr):
    kind = rule.get("kind")
    n = len(next(iter(feats.values()))["pos"])
    if kind == "diff":
        a, b = feats[rule["a"]], feats[rule["b"]]
        d = a["pos"] - b["pos"]
        ok = (a["snr"] >= thr) & (b["snr"] >= thr)
        cats = [t for _, t in rule["table"]] + [rule.get("above", "多層")]
        val = np.full(n, np.nan)
        lims = [lim for lim, _ in rule["table"]]
        val[ok] = np.searchsorted(lims, d[ok], side="right")
        return val, cats, f"{rule['a']} − {rule['b']}：" + "、".join(f"< {lim:g} = {t}" for lim, t in rule["table"])
    if kind == "presence":
        need, q = feats[rule["need"]], feats[rule["peak"]]
        ok = need["snr"] >= thr
        val = np.full(n, np.nan)
        val[ok] = np.where(q["snr"][ok] >= max(thr, 4), 1, 0)
        return val, [rule["absent"].split("（")[0], rule["present"].split("（")[0]], f"看 {rule['peak']} 有沒有出現"
    if kind == "graphene":
        g, d2 = feats["G"], feats["2D"]
        ok = (g["snr"] >= thr) & (d2["snr"] >= thr)
        with np.errstate(all="ignore"):
            ratio = d2["height"] / g["height"]
        val = np.full(n, np.nan)
        val[ok] = np.where((d2["fwhm"][ok] <= 35) & (ratio[ok] >= 1.5), 0, 1)
        return val, ["可能單層", "多層 / 有應力摻雜"], "2D FWHM ≤ 35 且 I(2D)/I(G) ≥ 1.5 → 可能單層"
    if kind == "hbn":
        e = feats["E2g"]
        ok = e["snr"] >= thr
        d = e["pos"] - rule.get("bulk", 1366.0)
        val = np.full(n, np.nan)
        val[ok] = np.where(d[ok] >= 2.5, 0, np.where(d[ok] >= 0.8, 1, 2))
        return val, ["可能 1 層", "可能 2 層", "多層"], "E2g 相對塊材 1366 的位移"
    if kind == "position":
        q = feats[rule["peak"]]
        ok = q["snr"] >= thr
        lims = [lim for lim, _ in rule["table"]]
        val = np.full(n, np.nan)
        val[ok] = np.searchsorted(lims, q["pos"][ok], side="right")
        return val, [t for _, t in rule["table"]] + [rule.get("above", "多層")], f"{rule['peak']} 位置（參考）"
    raise ValueError("這個材料沒有自動判斷層數的規則" + (f"（{rule.get('text')}）" if (rule or {}).get("text") else ""))


COMPUTE_KEYS = ("material", "qty", "peak", "peak2", "method", "min_snr", "laser", "setup", "only")


def _key(ds, p):
    mp = ds.header.get("map") or {}
    cube = mp.get("cube")
    if cube is None:
        return None
    probe = cube.reshape(-1)[::max(1, cube.size // 97)]
    return (id(cube), cube.shape, float(np.nansum(probe))) + tuple(str(p.get(k)) for k in COMPUTE_KEYS)


def compute_cached(ds, p, progress=None):
    """compute_map，同一個檔、同樣的找峰參數就用上次的結果（換區域、底圖、色盤時不用重找每一點的峰）。"""
    key = _key(ds, p)
    if key is not None:
        for k, v in _CACHE:
            if k == key:
                return v
    r = compute_map(ds, p, progress)
    if key is not None:
        _CACHE.append((key, r))
        del _CACHE[:-_CACHE_N]
    return r


def overlay_for(path, r):
    """疊 OM：(照片陣列 或 None, 說明)。"""
    get = OVERLAY.get("get")
    info = get(path) if get else None
    if not info:
        return None, ("這個 mapping 還沒在 Flake 定位頁放到照片上（Flake → 第 2 步 →「⌗ 疊 Raman mapping」）"
                      if get else "要在軟體裡（Flake 定位頁）放好 mapping 的位置才能疊 OM 照片")
    xs, ys = r["x"], r["y"]
    dx = (xs[1] - xs[0]) if xs.size > 1 else 1.0
    dy = (ys[1] - ys[0]) if ys.size > 1 else 1.0
    ext = (xs[0] - dx / 2, xs[-1] + dx / 2, ys[0] - dy / 2, ys[-1] + dy / 2)
    try:
        return warp_photo(_photo(info["photo"]), info["M"], ext), f"底圖：{info.get('label') or info['photo']}"
    except (OSError, ValueError) as e:
        return None, f"讀不了 OM 照片：{e}"


def _compute(items, p, progress):
    out = []
    for k, it in enumerate(items):
        try:
            r = dict(item=it, **compute_cached(it.data, p, progress))
            if p.get("om") == OM_CHOICES[1]:
                r["om_img"], r["om_note"] = overlay_for(it.path, r)
            out.append(r)
        except ValueError as e:
            out.append(dict(item=it, error=str(e)))
        progress(k + 1, len(items), it.label)
    return out


def _parse_point(text):
    try:
        a, b = [float(v) for v in str(text).replace("，", ",").replace(" ", ",").split(",") if v.strip()][:2]
        return a, b
    except (ValueError, TypeError):
        return None


@analysis("Raman", "Raman mapping（分布圖）", group="參數萃取", icon="▦", order=40,
          params=[P("material", "材料", "石墨烯 / 石墨", choices=M.NAMES),
                  P("qty", "畫什麼", QTY[0], choices=QTY,
                    tip="層數：依材料資料庫的規則（MoS₂ 看 A1g − E2g、MoSe₂ / WSe₂ 看 B2g、石墨烯看 2D）；"
                        "應變 / 摻雜要石墨烯的 G 和 2D；厚度要先在「⟷ 厚度校正」加校正點"),
                  P("peak", "峰（空白 = 這個材料的主峰）", "", tip="資料庫裡的峰名稱，例如 A1g、E2g、2D"),
                  P("peak2", "第二個峰（間距、比值用）", "", tip="空白：MoS₂ 自動用 E2g（A1g − E2g）"),
                  P("method", "擬合方式", METHODS[0], choices=METHODS,
                    tip="快速：每一點取最高點附近二次內插（幾千點一秒內）；Lorentz：每一點都擬合（準、但慢很多）"),
                  P("min_snr", "訊號門檻（高度 ÷ 雜訊）", 5.0, tip="低於門檻的點（基板、太弱）不畫"),
                  P("laser", "雷射", "532 nm", choices=list(M.LASERS)),
                  P("point", "看哪一點的光譜（x, y；空白 = 最強的點）", "",
                    tip="也可以直接在分布圖上點一下"),
                  P("only", "只看哪幾類（層數；空白 = 全部）", "",
                    tip="依材料的層數規則分類後只留這幾類，例如「1 層」「2 層」或「單層」；用「、」分開。"
                        "峰位、應變這些分布圖也會只畫那幾類的地方，右下改成那些點的平均光譜"),
                  P("roi", "區域（空白 = 全部）", "",
                    tip="在分布圖上按住滑鼠拖一圈就會填進來；格式 x,y; x,y; …（µm）。統計、直方圖、平均光譜只算區域裡的點。"
                        "Flake 定位頁可以用描好的 flake 當區域"),
                  P("om", "底圖", OM_CHOICES[0], choices=OM_CHOICES,
                    tip="把分布圖疊在 OM 照片上：先在 Flake 定位頁（第 2 步）用「⌗ 疊 Raman mapping」放好位置"),
                  P("alpha", "分布圖不透明度（疊 OM 時）", 0.65, adv=True),
                  P("cmap", "色盤", CMAPS[0], choices=CMAPS, adv=True),
                  P("clim", "色條範圍（空白 = 自動）", "", kind="range", adv=True),
                  P("setup", "量測設定（厚度校正用）", "預設", adv=True)],
          compute=_compute,
          help="mapping 檔（每一點一條光譜）的分布圖：峰位、峰寬、強度、兩峰間距 / 比值、層數、石墨烯的應變 / 摻雜、"
               "主峰 / Si 強度比或厚度。右上是直方圖，右下是點選那一點的光譜（按住拖一圈 = 那一區的平均光譜）。"
               "可以只看某幾個層數、疊在 OM 照片上。逐點找峰在背景做。")
def raman_map(fig, items, p, data=None):
    rows = data or []
    if not rows:
        return Result(text="沒有資料")
    r = next((x for x in rows if "error" not in x), None)
    if r is None:
        msg = rows[0]["error"]                             # 不畫：畫面上會把原因用大字寫出來（Page._blank_reason）
        return Result(text=msg)
    warns = [f"{x['item'].label}：{x['error']}" for x in rows if "error" in x]
    if len(rows) > 1:
        warns.append("一次只畫一個 mapping（第一個能讀的）")
    val, xs, ys = r["val"], r["x"], r["y"]
    roi_raw = str(p.get("roi") or "").strip()
    roi = parse_roi(roi_raw) if roi_raw else None
    if roi_raw and roi is None:
        warns.append("區域的格式不對（要 x,y; x,y; x,y …，至少 3 點）：先畫全部")
    rmask = roi_mask(xs, ys, roi) if roi is not None else None
    om_img = r.get("om_img")
    if p.get("om") == OM_CHOICES[1] and om_img is None and r.get("om_note"):
        warns.append(r["om_note"])
    alpha = float(p.get("alpha") or 0.65) if om_img is not None else 1.0
    alpha = min(1.0, max(0.05, alpha))
    gs = fig.add_gridspec(2, 2, width_ratios=[1.35, 1], hspace=0.45, wspace=0.32)
    ax = fig.add_subplot(gs[:, 0])
    axh = fig.add_subplot(gs[0, 1])
    axs = fig.add_subplot(gs[1, 1])
    dx = (xs[1] - xs[0]) if xs.size > 1 else 1.0
    dy = (ys[1] - ys[0]) if ys.size > 1 else 1.0
    ext = (xs[0] - dx / 2, xs[-1] + dx / 2, ys[0] - dy / 2, ys[-1] + dy / 2)
    if om_img is not None:
        ax.imshow(om_img, origin="upper", extent=ext, interpolation="bilinear", zorder=0, aspect="equal")
    sel = np.isfinite(val) & (rmask if rmask is not None else True)
    finite = val[sel]
    unit = r["unit"]
    title = p["qty"] + (f"（{unit}）" if unit else "")
    if r["cats"]:
        from matplotlib.colors import BoundaryNorm, ListedColormap
        cols = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00"][:len(r["cats"])]
        cmap = ListedColormap(cols)
        norm = BoundaryNorm(np.arange(-0.5, len(r["cats"]) + 0.5), cmap.N)
        im = ax.imshow(val, origin="lower", extent=ext, cmap=cmap, norm=norm, interpolation="nearest", aspect="equal",
                       alpha=alpha, zorder=1)
        cb = fig.colorbar(im, ax=ax, ticks=range(len(r["cats"])), fraction=0.046, pad=0.03)
        cb.ax.set_yticklabels(r["cats"], fontsize=7)
        counts = [int(np.sum(finite == i)) for i in range(len(r["cats"]))]
        axh.barh(range(len(counts)), counts, color=cols)
        axh.set_yticks(range(len(counts)))
        axh.set_yticklabels(r["cats"], fontsize=7)
        axh.set_xlabel("點數")
    else:
        lo, hi = p.get("clim") or (None, None)
        if finite.size:
            lo = np.nanpercentile(finite, 1) if lo is None else lo
            hi = np.nanpercentile(finite, 99) if hi is None else hi
        im = ax.imshow(val, origin="lower", extent=ext, cmap=p.get("cmap") or CMAPS[0], vmin=lo, vmax=hi,
                       interpolation="nearest", aspect="equal", alpha=alpha, zorder=1)
        cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
        cb.set_label(title, fontsize=8)
        if finite.size:
            axh.hist(finite, bins=min(40, max(8, finite.size // 10)), color="#0072B2", alpha=0.85)
            axh.axvline(np.median(finite), color="#D55E00", lw=1)
        axh.set_xlabel(title, fontsize=8)
        axh.set_ylabel("點數")
    ax.set_xlabel("x (µm)")
    ax.set_ylabel("y (µm)")
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.set_title(f"{r['item'].label}：{p['qty']}", fontsize=9)
    axh.set_title("分布" + ("（區域裡）" if rmask is not None else ""), fontsize=9)
    if roi is not None:
        ring = np.vstack([roi, roi[:1]])
        ax.plot(ring[:, 0], ring[:, 1], "-", color="#111827", lw=2.2, zorder=3, gid="nohover")
        ax.plot(ring[:, 0], ring[:, 1], "--", color="#ffffff", lw=1.2, zorder=4, gid="nohover")
    # ---- 一點的光譜（點地圖可以換點）
    cube, w = r["cube"], r["w"]
    f0 = r["feats"][r["peaks"][0]["name"]]
    pt = _parse_point(p.get("point"))
    if pt is not None:
        i = int(np.argmin(np.abs(xs - pt[0])))
        j = int(np.argmin(np.abs(ys - pt[1])))
    else:
        h = np.where(np.isfinite(f0["height"]), f0["height"], -np.inf)
        j, i = np.unravel_index(int(np.argmax(h)), h.shape)
    marker = ax.plot([xs[i]], [ys[j]], "s", ms=8, mfc="none", mec="#ffffff", mew=1.5, gid="nohover")[0]
    lo_w = min(q["pos"] - 3 * q["hw"] for q in r["peaks"])
    hi_w = max(q["pos"] + 3 * q["hw"] for q in r["peaks"])

    def _frame():
        axs.set_xlabel("Raman shift (cm$^{-1}$)", fontsize=8)
        axs.tick_params(labelsize=7)
        for q in r["peaks"]:
            axs.axvspan(q["pos"] - q["hw"], q["pos"] + q["hw"], color="#E69F00", alpha=0.12, lw=0)

    def show(ii, jj):
        axs.clear()
        mw = (w >= lo_w) & (w <= hi_w)
        axs.plot(w[mw], cube[jj, ii, mw], color="#374151", lw=1)
        for q in r["peaks"]:
            fq = r["feats"][q["name"]]
            if np.isfinite(fq["pos"][jj, ii]):
                axs.axvline(fq["pos"][jj, ii], color="#D55E00", lw=0.8, ls="--")
        v = val[jj, ii]
        vt = (r["cats"][int(v)] if r["cats"] and np.isfinite(v) else qd.nice(v)) if np.isfinite(v) else "—（低於門檻 / 沒選到）"
        axs.set_title(f"({xs[ii]:g}, {ys[jj]:g})：{vt}", fontsize=8)
        _frame()
        marker.set_data([xs[ii]], [ys[jj]])
        marker.set_visible(True)

    def show_region(mask, what):
        """區域（或只看的那幾類）裡有效點的平均光譜 ± 標準差。回傳點數。"""
        axs.clear()
        mw = (w >= lo_w) & (w <= hi_w)
        m = mask & np.isfinite(val)
        n = int(m.sum())
        if n:
            S = cube[m][:, mw].astype(float)
            mu, sd = S.mean(axis=0), S.std(axis=0)
            axs.fill_between(w[mw], mu - sd, mu + sd, color="#0072B2", alpha=0.18, lw=0)
            axs.plot(w[mw], mu, color="#0072B2", lw=1.2)
            axs.set_title(f"{what}平均光譜（{n} 點，帶狀 = ±1σ）", fontsize=8)
        else:
            axs.text(0.5, 0.5, f"{what}沒有有效的點", ha="center", va="center", transform=axs.transAxes, fontsize=8)
            axs.set_title(f"{what}平均光譜", fontsize=8)
        _frame()
        marker.set_visible(False)
        return n
    region = None
    if rmask is not None:
        region = (rmask, "區域")
    elif r.get("keep") is not None:
        region = (np.ones_like(rmask if rmask is not None else val, bool), "只看的那幾類 ")
    if region is not None and pt is None:
        region_n = show_region(*region)
    else:
        region_n = None
        show(i, j)
    for cid in getattr(fig, "_map_cids", []) + ([fig._map_cid] if getattr(fig, "_map_cid", None) is not None else []):
        try:
            fig.canvas.mpl_disconnect(cid)
        except Exception:
            pass
    fig._map_cid = None
    lasso = {"pts": None, "px": None, "line": None}

    def busy_tool():
        tb = getattr(fig.canvas, "toolbar", None)
        return bool(tb is not None and str(getattr(tb, "mode", "") or ""))

    def on_press(ev):
        if ev.inaxes is not ax or ev.xdata is None or ev.button != 1 or busy_tool():
            return
        lasso["pts"], lasso["px"] = [(ev.xdata, ev.ydata)], [(ev.x, ev.y)]

    def on_move(ev):
        if lasso["pts"] is None or ev.inaxes is not ax or ev.xdata is None:
            return
        lasso["pts"].append((ev.xdata, ev.ydata))
        lasso["px"].append((ev.x, ev.y))
        P_ = np.array(lasso["pts"])
        if lasso["line"] is None:
            lasso["line"] = ax.plot(P_[:, 0], P_[:, 1], "-", color="#f97316", lw=1.5, zorder=5, gid="nohover")[0]
        else:
            lasso["line"].set_data(P_[:, 0], P_[:, 1])
        fig.canvas.draw_idle()

    def on_release(ev):
        pts, px = lasso["pts"], lasso["px"]
        lasso["pts"] = lasso["px"] = None
        if lasso["line"] is not None:
            try:
                lasso["line"].remove()
            except Exception:
                pass
            lasso["line"] = None
        if pts is None:
            return
        if ev.inaxes is ax and ev.xdata is not None:
            pts.append((ev.xdata, ev.ydata))
            px.append((ev.x, ev.y))
        P_ = np.array(pts)
        span = np.ptp(np.array(px), axis=0) if len(px) > 1 else np.zeros(2)
        if len(pts) < 3 or max(span) < 8:                    # 只是點一下：看那一點的光譜
            ii = int(np.argmin(np.abs(xs - P_[-1, 0])))
            jj = int(np.argmin(np.abs(ys - P_[-1, 1])))
            show(ii, jj)
            fig.canvas.draw_idle()
            return
        P_ = P_[::max(1, len(P_) // 60)]                    # 最多約 60 個頂點
        text = roi_text(P_)
        cb = getattr(fig, "_on_roi", None)
        if cb is not None:
            cb(text)                                         # 軟體裡：填進「區域」參數、重畫（統計、直方圖跟著變）
            return
        ring = np.vstack([P_, P_[:1]])
        ax.plot(ring[:, 0], ring[:, 1], "--", color="#ffffff", lw=1.2, zorder=4, gid="nohover")
        show_region(roi_mask(xs, ys, P_), "區域")
        fig.canvas.draw_idle()
    try:
        fig._map_cids = [fig.canvas.mpl_connect("button_press_event", on_press),
                         fig.canvas.mpl_connect("motion_notify_event", on_move),
                         fig.canvas.mpl_connect("button_release_event", on_release)]
    except Exception:
        fig._map_cids = []
    # ---- 文字、卡片、表格
    lines = [f"{r['item'].label}：{xs.size} × {ys.size} 點，有效 {r['n']} 點（訊號門檻 {p.get('min_snr')}）"]
    card = []
    if r["note"]:
        lines.append(r["note"])
    if r.get("only_note"):
        lines.append(r["only_note"])
        if "沒有叫" in r["only_note"]:
            warns.append(r["only_note"].split("；")[-1])
    if om_img is not None:
        lines.append(r.get("om_note", ""))
    if rmask is not None:
        lines.append(f"區域：{len(roi)} 個頂點，裡面 {int(rmask.sum())} 點、有效 {finite.size} 點（統計、直方圖只算區域裡）")
    if r["cats"]:
        for k, name in enumerate(r["cats"]):
            c = int(np.sum(finite == k))
            lines.append(f"  {name}：{c} 點（{100 * c / max(1, finite.size):.0f}%）")
        best = int(np.argmax([np.sum(finite == k) for k in range(len(r["cats"]))])) if finite.size else None
        if best is not None:
            card.append(("最多的是", r["cats"][best], f"{r['n']} 點裡 {int(np.sum(finite == best))} 點"))
    elif finite.size:
        lines.append(f"  平均 {qd.nice(np.mean(finite))} ± {qd.nice(np.std(finite))} {unit}；中位數 {qd.nice(np.median(finite))}；"
                     f"範圍 {qd.nice(np.min(finite))} – {qd.nice(np.max(finite))}")
        card.append((p["qty"].split("（")[0] + (" 區域平均" if rmask is not None else " 平均"),
                     f"{qd.nice(np.mean(finite))} {unit}".strip(), f"± {qd.nice(np.std(finite))}"))
    if rmask is not None:
        card.append(("區域裡的點", f"{finite.size} / {int(rmask.sum())}", "有效 / 全部"))
    else:
        card.append(("有效點數", f"{r['n']} / {r['total']}", ""))
    Xg, Yg = np.meshgrid(xs, ys)
    tab = {"x (µm)": Xg.ravel(), "y (µm)": Yg.ravel(), p["qty"]: val.ravel()}
    if rmask is not None:
        tab["在區域內"] = rmask.ravel()
    for name, fq in r["feats"].items():
        tab[f"{name} 峰位"] = fq["pos"].ravel()
        tab[f"{name} FWHM"] = fq["fwhm"].ravel()
        tab[f"{name} 高度"] = fq["height"].ravel()
        tab[f"{name} S/N"] = fq["snr"].ravel()
    summ = {"n": r["n"], "total": r["total"], "qty": p["qty"]}
    if rmask is not None:
        summ["roi_n"] = int(finite.size)
    if region_n is not None:
        summ["region_spectrum_n"] = region_n
    if om_img is not None:
        summ["om"] = True
    if finite.size and not r["cats"]:
        summ.update(mean=float(np.mean(finite)), std=float(np.std(finite)), median=float(np.median(finite)))
    if r["cats"]:
        summ["counts"] = {name: int(np.sum(finite == k)) for k, name in enumerate(r["cats"])}
    return Result(text="\n".join(lines), tables={"map": pd.DataFrame(tab)}, summary=summ, warnings=warns,
                  card=card, hint="在分布圖上點一下：右下顯示那一點的光譜；按住拖一圈：那一區的平均光譜和統計")
