"""設計規則檢查（DRC）：匯出 DXF / GDS 前先看電極會不會做壞。

和 KLayout 的 DRC 一樣檢查最基本的幾條：
  ‧ 線寬：contact、引線最細的地方 ≥ 最小線寬（曝光、lift-off 做得出來）
  ‧ 間距：不同電極之間 ≥ 最小間距；碰在一起 = 短路
  ‧ 外面的 flake：電極壓到（不是要量的那片）→ 可能經過它短路
  ‧ 晶片外框：電極超出破片
"""
from __future__ import annotations

import numpy as np

from . import electrodes as E
from . import geom
from . import project as P

DEFAULTS = {"min_width": 0.3, "min_space": 0.3}


def check(d, tpl=None, min_width=0.3, min_space=0.3):
    """回傳 [dict(level='error'|'warn', kind, text, at=(x, y))]（依嚴重程度排序）。"""
    out = []
    shapes = P.electrode_shapes(d, P.placed_tips(d, tpl))
    names = {}
    for s in shapes:
        m = s.meta or {}
        names[id(s)] = (f"電極 {m.get('array', '')[-4:]}-{m.get('i', 0) + 1}" if "array" in m else
                        "文字" if s.tag == "text" else "區塊" if s.tag == "inst" else "自己畫的形狀")
    # 線寬：參數化的 contact 寬度、引線起點寬度（漸寬只會變寬）
    for a in d.get("arrays", []):
        for i, w in enumerate(E.widths(a)):
            if w < min_width - 1e-9:
                c = E.segment(a, i)
                out.append(dict(level="error", kind="線寬", at=_mid(c),
                                text=f"contact {i + 1}（陣列 {a['id'][-4:]}）寬 {w:g} µm < 最小線寬 {min_width:g} µm"))
    for s in shapes:
        if s.tag == "free":
            w = _min_width_estimate(s.pts)
            if np.isfinite(w) and w < min_width - 1e-9:
                out.append(dict(level="warn", kind="線寬", at=tuple(geom.centroid(s.pts)),
                                text=f"自己畫的形狀最細約 {w:.2f} µm < {min_width:g} µm（估計）"))
    # 間距 / 短路
    n = len(shapes)
    boxes = [geom.bbox(s.pts) for s in shapes]
    B = np.asarray(boxes, float).reshape(-1, 4)
    for i in range(n):
        # v0.44：先用範圍一次挑出可能太近的（以前兩兩一個一個比，幾百個形狀要很久）
        bi = boxes[i]
        near = np.nonzero((B[i + 1:, 0] - min_space <= bi[2]) & (bi[0] - min_space <= B[i + 1:, 2]) &
                          (B[i + 1:, 1] - min_space <= bi[3]) & (bi[1] - min_space <= B[i + 1:, 3]))[0] + i + 1
        for j in near.tolist():
            bj = boxes[j]
            if (shapes[i].tag in ("text", "inst") and shapes[i].tag == shapes[j].tag
                    and (shapes[i].meta or {}).get("id") == (shapes[j].meta or {}).get("id")):
                continue                                 # v0.38：同一段文字的筆畫、同一個區塊裡的形狀本來就連在一起
            if ((shapes[i].tag in ("text", "inst") or shapes[j].tag in ("text", "inst"))
                    and (shapes[i].layer, shapes[i].datatype) != (shapes[j].layer, shapes[j].datatype)):
                continue                                 # 文字、區塊放在別層（例如標記層）：不算短路
            if bi[0] - min_space > bj[2] or bj[0] - min_space > bi[2] or bi[1] - min_space > bj[3] or bj[1] - min_space > bi[3]:
                continue
            dist = geom.poly_dist(shapes[i].pts, shapes[j].pts)
            if dist <= 1e-9:
                out.append(dict(level="error", kind="短路", at=_between(shapes[i].pts, shapes[j].pts),
                                text=f"{names[id(shapes[i])]} 和 {names[id(shapes[j])]} 碰在一起（短路）"))
            elif dist < min_space - 1e-9:
                out.append(dict(level="error", kind="間距", at=_between(shapes[i].pts, shapes[j].pts),
                                text=f"{names[id(shapes[i])]} 和 {names[id(shapes[j])]} 只差 {dist:.3f} µm < 最小間距 {min_space:g} µm"))
    # 外面的 flake
    from . import obstacles as OB                       # v0.26：不用避開的（太小、太遠）不警告
    tgt = next((f for f in d.get("flakes", []) if f.get("role") == "target"), None)
    tpts = None if tgt is None else np.asarray(tgt["pts"], float)
    others = [f for f in d.get("flakes", []) if f.get("role") == "other"
              and OB.grade(f, tpts, d.get("avoid"))["level"] != "ignore"]
    for f in others:
        fb = geom.bbox(f["pts"])
        for s, b in zip(shapes, boxes):
            if b[0] > fb[2] or fb[0] > b[2] or b[1] > fb[3] or fb[1] > b[3]:
                continue
            if geom.poly_dist(s.pts, f["pts"]) <= 1e-9:
                out.append(dict(level="warn", kind="外面的 flake", at=tuple(geom.centroid(f["pts"])),
                                text=f"{names[id(s)]} 壓到外面的 flake（{f.get('name', '')}）：可能經過它短路"))
    # 晶片外框
    try:
        wb = geom.bbox(P.wafer_shape(d).pts)
        for s, b in zip(shapes, boxes):
            if b[0] < wb[0] or b[1] < wb[1] or b[2] > wb[2] or b[3] > wb[3]:
                out.append(dict(level="warn", kind="超出晶片", at=tuple(geom.centroid(s.pts)),
                                text=f"{names[id(s)]} 超出晶片外框"))
    except Exception:
        pass
    order = {"error": 0, "warn": 1}
    out.sort(key=lambda r: order.get(r["level"], 2))
    return out


def _mid(seg):
    a, b = (np.asarray(p, float) for p in seg)
    return tuple((a + b) / 2)


def _between(P_, Q_):
    a, b = geom.arr(P_), geom.arr(Q_)
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    return tuple((ca + cb) / 2)


_MW_CACHE = {}


def _rect_width(a):
    """四個角都是直角的四邊形（任意角度的矩形）→ 短邊長；不是 → None。"""
    if len(a) != 4:
        return None
    e = np.roll(a, -1, axis=0) - a
    L = np.hypot(e[:, 0], e[:, 1])
    if L.min() <= 1e-12:
        return None
    u = e / L[:, None]
    dots = np.abs(np.sum(u * np.roll(u, -1, axis=0), axis=1))
    if dots.max() > 1e-6:
        return None
    return float(min(L[0], L[1]))


def _min_width_estimate(pts, res=None):
    """多邊形最細的地方（估計）：柵格化後距離轉換，取骨架附近的最小值 × 2。
    v0.44：矩形直接用短邊（精確、快）；算過的形狀記住（即時檢查、匯出前檢查不用重算）。"""
    a = geom.arr(pts)
    if len(a) < 3:
        return np.nan
    w = _rect_width(a)
    if w is not None:
        return w
    key = (np.round(a, 6).tobytes(), res)
    got = _MW_CACHE.get(key)
    if got is not None:
        return got
    if len(_MW_CACHE) > 5000:
        _MW_CACHE.clear()
    got = _MW_CACHE[key] = _min_width_raster(a, res)
    return got


def _min_width_raster(a, res=None):
    from scipy import ndimage
    x0, y0, x1, y1 = geom.bbox(a)
    span = max(x1 - x0, y1 - y0)
    res = res or max(span / 400, 0.01)
    nx, ny = int((x1 - x0) / res) + 3, int((y1 - y0) / res) + 3
    if nx * ny > 2_000_000:
        return np.nan
    xs = x0 - res + np.arange(nx) * res
    ys = y0 - res + np.arange(ny) * res
    X, Y = np.meshgrid(xs, ys)
    m = geom.inside(a, X.ravel(), Y.ravel()).reshape(ny, nx)
    if m.sum() < 4:
        return np.nan
    dt = ndimage.distance_transform_edt(m) * res
    ridge = (dt == ndimage.maximum_filter(dt, size=3)) & m & (dt > res)
    if not ridge.any():
        return float(2 * dt.max())
    # 角落的骨架很短、距離很小：只看距離 ≥ 骨架上中位數 30% 的點，避免角落誤判
    vals = dt[ridge]
    vals = vals[vals >= 0.3 * np.median(vals)]
    return float(2 * vals.min()) if vals.size else float(2 * dt.max())


def summary(issues):
    ne = sum(1 for r in issues if r["level"] == "error")
    nw = len(issues) - ne
    if not issues:
        return "設計規則檢查：沒有問題"
    return f"設計規則檢查：{ne} 個錯誤、{nw} 個提醒"
