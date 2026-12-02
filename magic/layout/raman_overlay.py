"""疊 Raman 分布圖的座標和畫圖（不用 Tk，pytest 可以測）：mapping 座標（µm）↔ 設計圖座標（µm）、
兩點對齊、把數值畫成 RGBA 照片、Raman 頁疊 OM 照片要用的轉換。介面在 magic/gui/flake_raman_ui.py。"""
from __future__ import annotations

import math
import os
import time

import numpy as np

CAT_COLORS = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00"]
MAX_STORE = 40000                    # 存進設計檔的點數上限（太大的 mapping 隔點存）


# ============================================================================================ 座標
def grid_of(rec):
    x0, dx, nx, y0, dy, ny = rec["grid"]
    return float(x0), float(dx), int(nx), float(y0), float(dy), int(ny)


def map_center(rec):
    x0, dx, nx, y0, dy, ny = grid_of(rec)
    return np.array([x0 + dx * (nx - 1) / 2, y0 + dy * (ny - 1) / 2])


def linear(pl):
    """place → 2×2（mapping 座標的向量 → 設計圖向量）：先上下翻轉、再旋轉、再縮放。"""
    th = math.radians(float(pl.get("rot", 0.0)))
    s = float(pl.get("scale", 1.0)) or 1.0
    R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]]) * s
    F = np.diag([1.0, -1.0 if pl.get("flip") else 1.0])
    return R @ F


def to_design(rec, pts):
    """mapping 座標（µm）→ 設計圖座標（µm）。"""
    pl = rec["place"]
    L = linear(pl)
    c = np.array([pl["cx"], pl["cy"]], float)
    P = np.asarray(pts, float).reshape(-1, 2)
    return (P - map_center(rec)) @ L.T + c


def to_map(rec, pts):
    """設計圖座標 → mapping 座標。"""
    pl = rec["place"]
    L = linear(pl)
    c = np.array([pl["cx"], pl["cy"]], float)
    P = np.asarray(pts, float).reshape(-1, 2)
    return (P - c) @ np.linalg.inv(L).T + map_center(rec)


def matrix(rec):
    """2×3：mapping 座標 → 設計圖座標。"""
    pl = rec["place"]
    L = linear(pl)
    t = np.array([pl["cx"], pl["cy"]], float) - L @ map_center(rec)
    return np.c_[L, t]


def solve_two(rec, pairs):
    """pairs = [(mapping 座標, 設計圖座標), …]（1 或 2 組）：1 組只移動；2 組再算旋轉和比例（上下翻轉照目前的）。
    回傳新的 place。"""
    pl = dict(rec["place"])
    mc = map_center(rec)
    F = np.diag([1.0, -1.0 if pl.get("flip") else 1.0])
    if len(pairs) >= 2:
        (m1, d1), (m2, d2) = pairs[:2]
        va = F @ (np.asarray(m2, float) - np.asarray(m1, float))
        vd = np.asarray(d2, float) - np.asarray(d1, float)
        if np.hypot(*va) > 1e-9 and np.hypot(*vd) > 1e-9:
            pl["scale"] = float(np.hypot(*vd) / np.hypot(*va))
            pl["rot"] = float(math.degrees(math.atan2(vd[1], vd[0]) - math.atan2(va[1], va[0])))
            pl["rot"] = (pl["rot"] + 180.0) % 360.0 - 180.0
    m1, d1 = pairs[0]
    L = linear(pl)
    c = np.asarray(d1, float) - L @ (np.asarray(m1, float) - mc)
    pl["cx"], pl["cy"] = float(c[0]), float(c[1])
    return pl


def footprint(rec):
    """分布圖四個角（設計圖座標）。"""
    x0, dx, nx, y0, dy, ny = grid_of(rec)
    xa, xb = x0 - dx / 2, x0 + dx * (nx - 0.5)
    ya, yb = y0 - dy / 2, y0 + dy * (ny - 0.5)
    return to_design(rec, [(xa, ya), (xb, ya), (xb, yb), (xa, yb)])


# ============================================================================================ 從 Raman 頁拿分布圖
def _round(v):
    return None if not np.isfinite(v) else float(f"{v:.5g}")


def record_from_result(row, p, center):
    """row：Raman mapping 的計算結果（一個檔）；p：參數；center：分布圖中心先放在設計圖哪裡。"""
    val = np.asarray(row["val"], float)
    xs, ys = np.asarray(row["x"], float), np.asarray(row["y"], float)
    if xs.size > 1 and xs[0] > xs[-1]:
        xs, val = xs[::-1], val[:, ::-1]
    if ys.size > 1 and ys[0] > ys[-1]:
        ys, val = ys[::-1], val[::-1]
    step = 1
    while val[::step, ::step].size > MAX_STORE:
        step += 1
    val, xs, ys = val[::step, ::step], xs[::step], ys[::step]
    dx = float(xs[1] - xs[0]) if xs.size > 1 else 1.0
    dy = float(ys[1] - ys[0]) if ys.size > 1 else 1.0
    fin = val[np.isfinite(val)]
    lo, hi = p.get("clim") or (None, None)
    if fin.size and not row.get("cats"):
        lo = float(np.percentile(fin, 1)) if lo is None else lo
        hi = float(np.percentile(fin, 99)) if hi is None else hi
    return {"id": f"rm-{int(time.time() * 1000) % 10 ** 9}", "path": os.path.abspath(row["item"].path),
            "label": row["item"].label, "qty": p.get("qty", ""), "unit": row.get("unit", ""),
            "grid": [float(xs[0]), dx, int(xs.size), float(ys[0]), dy, int(ys.size)],
            "val": tuple(_round(v) for v in val.ravel()), "cats": row.get("cats"), "cmap": p.get("cmap") or "viridis",
            "clim": [lo, hi], "place": {"cx": float(center[0]), "cy": float(center[1]), "rot": 0.0, "scale": 1.0,
                                        "flip": False},
            "alpha": 0.6, "visible": True}


def render(rec):
    """→ (RGBA 照片, 2×3：照片 pixel → 設計圖座標)。沒有數值的點是透明的。"""
    from matplotlib import colormaps
    from PIL import Image
    x0, dx, nx, y0, dy, ny = grid_of(rec)
    val = np.array([np.nan if v is None else v for v in rec["val"]], float).reshape(ny, nx)[::-1]   # 第一列 = y 最大
    rgba = np.zeros((ny, nx, 4), np.uint8)
    ok = np.isfinite(val)
    if rec.get("cats"):
        cols = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in CAT_COLORS], np.uint8)
        k = np.clip(np.nan_to_num(val, nan=0).astype(int), 0, len(cols) - 1)
        rgba[..., :3] = cols[k]
    else:
        lo, hi = rec.get("clim") or (None, None)
        fin = val[ok]
        lo = float(np.nanmin(fin)) if lo is None and fin.size else (lo if lo is not None else 0.0)
        hi = float(np.nanmax(fin)) if hi is None and fin.size else (hi if hi is not None else 1.0)
        t = np.clip((np.nan_to_num(val, nan=lo) - lo) / max(hi - lo, 1e-12), 0, 1)
        try:
            cm = colormaps[rec.get("cmap") or "viridis"]
        except KeyError:
            cm = colormaps["viridis"]
        rgba[..., :3] = (cm(t)[..., :3] * 255).astype(np.uint8)
    rgba[..., 3] = np.where(ok, 255, 0)
    k = max(1, int(math.ceil(400 / max(nx, ny))))           # 放大（最近鄰）：每一點在畫布上是一格方塊，不會糊掉
    img = Image.fromarray(rgba, "RGBA").resize((nx * k, ny * k), Image.NEAREST)
    xa, yb = x0 - dx / 2, y0 + dy * (ny - 0.5)
    G = np.array([[dx / k, 0.0, xa], [0.0, -dy / k, yb]])   # 照片 pixel → mapping 座標
    A = matrix(rec)
    M = np.c_[A[:, :2] @ G[:, :2], A[:, :2] @ G[:, 2] + A[:, 2]]
    return img, M


def render_matrix(rec, img):
    """已經畫好的照片（大小不變）配上目前的位置。"""
    x0, dx, nx, y0, dy, ny = grid_of(rec)
    k = img.width / nx
    xa, yb = x0 - dx / 2, y0 + dy * (ny - 0.5)
    G = np.array([[dx / k, 0.0, xa], [0.0, -dy / k, yb]])
    A = matrix(rec)
    return img, np.c_[A[:, :2] @ G[:, :2], A[:, :2] @ G[:, 2] + A[:, 2]]


def provider_snapshot(d, current_photo=None):
    """每個 mapping 檔要疊哪張照片（蓋到 mapping 中心、已對位的；目前這張優先）和 mapping 座標 → 照片 pixel：
    {正規化路徑: dict(photo, M (2×3), label)}。"""
    from .affine import Affine
    photos = [ph for ph in d.get("photos", []) if ph.get("affine") and os.path.isfile(ph.get("path", ""))]
    if current_photo in photos:
        photos.remove(current_photo)
        photos.insert(0, current_photo)
    snap = {}
    for rec in d.get("raman_maps", []):
        c = to_design(rec, [map_center(rec)])[0]
        for ph in photos:
            inv = Affine(ph["affine"]).inverse()
            px = inv(np.array([c], float))[0]
            w, h = ph.get("size") or (None, None)
            if w is not None and not (0 <= px[0] <= w and 0 <= px[1] <= h):
                continue
            A = matrix(rec)
            Mi = inv.M
            M = np.c_[Mi[:, :2] @ A[:, :2], Mi[:, :2] @ A[:, 2] + Mi[:, 2]]
            snap[norm(rec["path"])] = {"photo": ph["path"], "M": M.tolist(), "label": os.path.basename(ph["path"])}
            break
    return snap


def norm(path):
    return os.path.normcase(os.path.abspath(path))
