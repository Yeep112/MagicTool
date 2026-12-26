"""Flake 頁 v0.43：編輯與曲線、二維材料專用、規則、檢視與互通、區塊與匯出。

這個檔案放「動作」和小視窗；flake_page.py 只負責把按鈕、右鍵、畫布接過來。
  ‧ 編輯：鎖定 / 隱藏 / 群組、選取過濾、倒角、路徑延伸 / 修剪、錐形路徑 / 轉角圓角、曲線（平滑 / 三點圓弧）、
          批次改路徑寬、拖曳時的智慧參考線
  ‧ 二維材料：依 flake 建議 Hall bar、沿 flake 外框、等電阻寬度、角度限制、寫場、每層規則與即時檢查
  ‧ 檢視與互通：剖面、3D、第二個視窗、極座標格點、照片亮度 / 對比、SVG / PNG 匯入、PDF / SVG 匯出、兩版比較、
                Python 腳本與巨集錄製、自訂快捷鍵
"""
from __future__ import annotations

import copy
import math
import re
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import boolean as B
from ..layout import electrodes as E
from ..layout import geom
from ..layout import offset as O
from ..layout import params as PR
from ..layout import project as P
from . import theme as T

KEY = "Flake"
SEL_FILTERS = {"all": "全部", "free": "自己畫的", "electrode": "電極（contact / 引線）", "text": "文字", "inst": "區塊",
               "flake": "flake", "tpl": "範本"}
ANGLE_LOCKS = {"any": "任意", "90": "90°", "45": "45°", "22.5": "22.5°"}
FIELDS = {"0": "關", "100": "100 µm", "200": "200 µm", "500": "500 µm", "1000": "1000 µm"}
GRID_KINDS = {"square": "方格", "polar": "極座標"}
THICK = {"wafer": 0.0, "marker": 60.0, "flake": 20.0, "electrode": 60.0, "other": 30.0}     # 剖面 / 3D 的預設厚度 nm


def _free(pg, gid):
    return next((g for g in pg.d.get("free", []) if g["id"] == gid), None)


# ============================================================================ 鎖定 / 隱藏 / 群組 / 選取過濾
def is_locked(pg, it):
    if it and it[0] == "free":
        g = _free(pg, it[1])
        return bool(g and (g.get("locked") or g.get("hidden")))
    return False


def kind_ok(pg, it):
    f = pg.st.get("sel_filter") or "all"
    if f == "all" or it is None:
        return True
    k = it[0]
    return {"electrode": k in ("array", "lead"), "tpl": k == "tpl"}.get(f, k == f)


def filter_items(pg, items):
    return [it for it in items if kind_ok(pg, it) and not is_locked(pg, it)]


def set_flag(pg, ids, flag, on):
    n = 0
    pg.snapshot("鎖定" if flag == "locked" else "隱藏")
    for g in pg.d.get("free", []):
        if g["id"] in ids:
            if on:
                g[flag] = True
            else:
                g.pop(flag, None)
            n += 1
    if flag in ("locked", "hidden") and on:
        pg.sel, pg.gs.items = None, []
    pg.changed()
    pg.fill_props()
    return n


def show_all_hidden(pg):
    ids = [g["id"] for g in pg.d.get("free", []) if g.get("hidden") or g.get("locked")]
    if ids:
        pg.snapshot("全部顯示")
        for g in pg.d["free"]:
            g.pop("hidden", None)
            g.pop("locked", None)
        pg.changed()
    pg.app.status(f"{len(ids)} 個藏起來 / 鎖住的形狀都恢復了" if ids else "沒有藏起來 / 鎖住的形狀", "info")
    return len(ids)


def group(pg, ids):
    if len(ids) < 2:
        pg.app.status("選兩個以上自己畫的形狀才能組成群組", "warn")
        return None
    gid = E.new_id("g")
    pg.snapshot("組成群組")
    for g in pg.d["free"]:
        if g["id"] in ids:
            g["grp"] = gid
    pg.changed()
    pg.app.status(f"{len(ids)} 個組成群組：點其中一個 = 整組選起來（解散：右邊「解散群組」）", "ok")
    return gid


def ungroup(pg, ids):
    grps = {g.get("grp") for g in pg.d["free"] if g["id"] in ids and g.get("grp")}
    if not grps:
        return 0
    pg.snapshot("解散群組")
    n = 0
    for g in pg.d["free"]:
        if g.get("grp") in grps:
            g.pop("grp", None)
            n += 1
    pg.changed()
    pg.fill_props()
    return n


def group_members(pg, gid_shape):
    g = _free(pg, gid_shape)
    if not g:
        return []
    grp = g.get("grp")
    pid = (g.get("param") or {}).get("pid")
    if grp:
        return [x["id"] for x in pg.d["free"] if x.get("grp") == grp]
    if pid:                                                    # 參數化元件：點一塊 = 整組
        return [x["id"] for x in pg.d["free"] if (x.get("param") or {}).get("pid") == pid]
    return [gid_shape]


# ============================================================================ 智慧參考線
def snap_others(pg, bb0):
    """拖曳開始時算一次：別的東西的範圍（拖的那些自己不算）。v0.44：以前每動一下都重算全部形狀（大設計會卡）。"""
    try:
        _polys, bbs = pg.gs.snap_polys()
    except Exception:                                          # noqa: BLE001
        return np.zeros((0, 4))
    if not len(bbs):
        return np.zeros((0, 4))
    bbs = np.asarray(bbs, float)
    inside = (bbs[:, 0] >= bb0[0] - 1e-6) & (bbs[:, 2] <= bb0[2] + 1e-6) & (bbs[:, 1] >= bb0[1] - 1e-6) & \
             (bbs[:, 3] <= bb0[3] + 1e-6)
    return bbs[~inside]


def smart_snap(pg, bb0, dx, dy, tol_px=6, others=None):
    """拖曳時：選的東西的左 / 中 / 右（上 / 中 / 下）靠近別的東西的邊或中心 → 吸過去，畫參考線。
    others：snap_others() 先算好的（拖曳中不用每次重算）。→ (dx, dy, 參考線 [(x0, y0, x1, y1)])。"""
    o = snap_others(pg, bb0) if others is None else others
    if not len(o):
        return dx, dy, None
    tol = tol_px / pg.canvas.s
    xs = np.r_[o[:, 0], o[:, 2], (o[:, 0] + o[:, 2]) / 2]
    ys = np.r_[o[:, 1], o[:, 3], (o[:, 1] + o[:, 3]) / 2]
    mx = np.array([bb0[0], bb0[2], (bb0[0] + bb0[2]) / 2]) + dx
    my = np.array([bb0[1], bb0[3], (bb0[1] + bb0[3]) / 2]) + dy
    guides = []
    ddx = (xs[None, :] - mx[:, None])
    i, j = np.unravel_index(np.argmin(np.abs(ddx)), ddx.shape)
    if abs(ddx[i, j]) < tol:
        dx += float(ddx[i, j])
        x = float(xs[j])
        guides.append((x, min(bb0[1] + dy, float(ys.min())), x, max(bb0[3] + dy, float(ys.max()))))
    ddy = (ys[None, :] - my[:, None])
    i, j = np.unravel_index(np.argmin(np.abs(ddy)), ddy.shape)
    if abs(ddy[i, j]) < tol:
        dy += float(ddy[i, j])
        y = float(ys[j])
        guides.append((min(bb0[0] + dx, float(xs.min())), y, max(bb0[2] + dx, float(xs.max())), y))
    return dx, dy, guides or None


def draw_guides(pg, cv):
    for x0, y0, x1, y1 in getattr(pg, "_guides", None) or []:
        cv.poly([(x0, y0), (x1, y1)], outline="#ec4899", width=1, closed=False, dash=(4, 3))


# ============================================================================ 倒角、路徑延伸 / 修剪、曲線
def chamfer(pts, c):
    """每個角切掉 c（兩邊各退 c，接一條斜線）。"""
    p = np.asarray(pts, float)
    n = len(p)
    out = []
    for i in range(n):
        a, b, d = p[i - 1], p[i], p[(i + 1) % n]
        u, v = a - b, d - b
        lu, lv = float(np.hypot(*u)), float(np.hypot(*v))
        k = min(c, lu * 0.45, lv * 0.45)
        if k <= 1e-9:
            out.append(b)
            continue
        out.append(b + u / lu * k)
        out.append(b + v / lv * k)
    return np.asarray(out, float)


def _seg_hit(p, d, a, b):
    """射線 p + t d（t > 0）和線段 ab 的交點 → t 或 None。"""
    e = b - a
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 1e-12:
        return None
    w = a - p
    t = (w[0] * e[1] - w[1] * e[0]) / den
    s = (w[0] * d[1] - w[1] * d[0]) / den
    return t if t > 1e-9 and -1e-9 <= s <= 1 + 1e-9 else None


def boundary_edges(pg, skip_id=None):
    edges = []
    for s in P.electrode_shapes(pg.d, pg.tips):
        if (s.meta or {}).get("id") == skip_id:
            continue
        q = np.asarray(s.pts, float)
        edges += [(q[i], q[(i + 1) % len(q)]) for i in range(len(q))]
    for f in pg.d.get("flakes", []):
        q = np.asarray(f["pts"], float)
        edges += [(q[i], q[(i + 1) % len(q)]) for i in range(len(q))]
    return edges


def extend_path(pg, gid, which="both", trim=False):
    """路徑的頭 / 尾延伸到最近碰到的邊（trim = 剪到第一個交點）。→ 改了幾端。"""
    g = _free(pg, gid)
    if not g or not g.get("path"):
        return 0
    cl = np.asarray(g["path"]["pts"], float)
    if len(cl) < 2:
        return 0
    edges = boundary_edges(pg, gid)
    ends = {"start": [0], "end": [1], "both": [0, 1]}[which]
    n = 0
    new = cl.copy()
    for e in ends:
        p, q = (cl[0], cl[1]) if e == 0 else (cl[-1], cl[-2])
        d = p - q
        L = float(np.hypot(*d))
        if L < 1e-12:
            continue
        d = d / L
        if trim:                                               # 往回找：最後一段上離端點最近的交點
            ts = [t for a, b in edges for t in [_seg_hit(p, -d, a, b)] if t is not None and t < L - 1e-6]
            if not ts:
                continue
            new_pt = p - d * min(ts)
        else:
            ts = [t for a, b in edges for t in [_seg_hit(p, d, a, b)] if t is not None]
            if not ts:
                continue
            new_pt = p + d * min(ts)
        if e == 0:
            new[0] = new_pt
        else:
            new[-1] = new_pt
        n += 1
    if n:
        pg.snapshot("修剪路徑" if trim else "延伸路徑")
        g["path"]["pts"] = [[round(float(a), 4), round(float(b), 4)] for a, b in new]
        g["pts"] = geom.snap(O.path_shape(g["path"])).tolist()
        pg.changed()
        pg.fill_props()
    return n


def spline(pts, per=12):
    """Catmull-Rom 平滑曲線，通過每一個點。"""
    p = np.asarray(pts, float)
    if len(p) < 3:
        return p
    q = np.vstack([p[0] * 2 - p[1], p, p[-1] * 2 - p[-2]])
    out = []
    for i in range(1, len(q) - 2):
        p0, p1, p2, p3 = q[i - 1], q[i], q[i + 1], q[i + 2]
        for t in np.linspace(0, 1, per, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(p[-1])
    return np.asarray(out, float)


def arc3(a, b, c, n=48):
    """通過三點的圓弧（a → b → c）；三點一直線 → 直線。"""
    a, b, c = (np.asarray(v, float) for v in (a, b, c))
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-12:
        return np.vstack([a, c])
    ux = ((a @ a) * (b[1] - c[1]) + (b @ b) * (c[1] - a[1]) + (c @ c) * (a[1] - b[1])) / d
    uy = ((a @ a) * (c[0] - b[0]) + (b @ b) * (a[0] - c[0]) + (c @ c) * (b[0] - a[0])) / d
    o = np.array([ux, uy])
    r = float(np.hypot(*(a - o)))
    ta, tb, tc = (math.atan2(*(v - o)[::-1]) for v in (a, b, c))
    ccw = ((b - a)[0] * (c - a)[1] - (b - a)[1] * (c - a)[0]) > 0
    if ccw:
        while tc <= ta:
            tc += 2 * math.pi
    else:
        while tc >= ta:
            tc -= 2 * math.pi
    ts = np.linspace(ta, tc, max(8, int(n * abs(tc - ta) / (2 * math.pi)) + 2))
    return np.c_[o[0] + r * np.cos(ts), o[1] + r * np.sin(ts)]


def curve_points(kind, pts):
    if kind == "arc" and len(pts) >= 3:
        out = arc3(pts[0], pts[1], pts[2])
        for k in range(3, len(pts) - 1, 2):                    # 接著的圓弧：每兩點再一段
            out = np.vstack([out, arc3(pts[k - 1], pts[k], pts[k + 1])[1:]])
        return out
    return spline(pts)


# ============================================================================ 批次改、等電阻
def batch_path(pg, ids, w=None, ends=None):
    n = 0
    shapes = [g for g in pg.d["free"] if g["id"] in ids and g.get("path")]
    if not shapes:
        return 0
    pg.snapshot("批次改路徑")
    for g in shapes:
        if w:
            g["path"]["w"] = round(float(w), 4)
        if ends:
            if ends == "flat":
                g["path"].pop("ends", None)
            else:
                g["path"]["ends"] = ends
        g["pts"] = geom.snap(O.path_shape(g["path"])).tolist()
        n += 1
    pg.changed()
    pg.fill_props()
    return n


def path_len(path):
    p = np.asarray(path["pts"], float)
    return float(np.sum(np.hypot(*np.diff(p, axis=0).T))) if len(p) > 1 else 0.0


def equal_resistance(pg, ids):
    """選的路徑（引線）照長度調寬度：寬 ∝ 長，每條電阻一樣（最短那條寬度不變）。→ [(id, 舊寬, 新寬)]。"""
    shapes = [g for g in pg.d["free"] if g["id"] in ids and g.get("path")]
    if len(shapes) < 2:
        pg.app.status("選兩條以上的路徑", "warn")
        return []
    Ls = [path_len(g["path"]) for g in shapes]
    i0 = int(np.argmin(Ls))
    ratio = float(shapes[i0]["path"]["w"]) / max(Ls[i0], 1e-9)
    pg.snapshot("等電阻寬度")
    out = []
    for g, L in zip(shapes, Ls):
        w0 = float(g["path"]["w"])
        g["path"]["w"] = round(ratio * L, 4)
        g["pts"] = geom.snap(O.path_shape(g["path"])).tolist()
        out.append((g["id"], w0, g["path"]["w"]))
    pg.changed()
    pg.fill_props()
    pg.app.status(f"{len(out)} 條路徑照長度調寬度（每條電阻一樣）：最細 {min(o[2] for o in out):g}、最寬 "
                  f"{max(o[2] for o in out):g} µm", "ok")
    return out


# ============================================================================ 二維材料：Hall bar 建議、沿外框
def flake_axes(pts):
    """flake 的主軸：→ (中心, 角度°, 長, 寬)。"""
    p = np.asarray(pts, float)
    c = p.mean(axis=0)
    u, s, vt = np.linalg.svd(p - c, full_matrices=False)
    ax = vt[0]
    ang = math.degrees(math.atan2(ax[1], ax[0]))
    q = geom.rotate(p - c, -ang)
    L, W = float(np.ptp(q[:, 0])), float(np.ptp(q[:, 1]))
    cc = (q.min(axis=0) + q.max(axis=0)) / 2
    c2 = geom.rotate(cc[None, :], ang)[0] + c
    return c2, ang, L, W


def suggest_hallbar(pts):
    """在 flake 裡放得下的 Hall bar 參數（沿長軸；通道寬 = flake 寬的 40%）。"""
    c, ang, L, W = flake_axes(pts)
    ch_w = max(0.2, round(W * 0.4, 2))
    pad = max(0.5, round(min(L * 0.18, W * 0.8), 2))
    ch_l = max(1.0, round(L - 2 * pad - 0.1 * L, 2))
    arm_l = max(0.2, round((W - ch_w) / 2 * 0.85, 2))
    arm_w = max(0.2, round(min(ch_l / 8, ch_w * 0.6), 2))
    n = 2 if ch_l > 6 * arm_w else 1
    v = {"L": f"{ch_l:g}", "W": f"{ch_w:g}", "arm_w": f"{arm_w:g}", "arm_l": f"{arm_l:g}", "n": str(n),
         "pad": f"{pad:g}", "x": f"{c[0]:.3f}", "y": f"{c[1]:.3f}", "angle": f"{ang:.2f}"}
    return v


def add_hallbar_for(pg, fid, layer=None):
    from . import flake_shapes as FS
    f = pg.flake(fid)
    if not f:
        return None
    v = suggest_hallbar(f["pts"])
    polys = FS.param_polys("pc_hallbar", v, pg.var_values())
    if not polys:
        pg.app.status("這片 flake 太小或形狀太怪，放不下 Hall bar", "warn")
        return None
    ly = layer or pg.new_layer() or pg._electrode_layer()
    pm = FS.make_param("pc_hallbar", v)
    if len(polys) == 1:
        g = pg.add_shape(polys[0], kind="poly", layer=ly, ask=layer is None and pg.new_layer() is None,
                         what="Hall bar", extra={"param": pm})
        pg.app.status(f"依 flake 放了 Hall bar（通道 {v['L']} × {v['W']} µm，沿長軸 {float(v['angle']):.1f}°）："
                      "右邊可以改參數", "ok")
        return [g]
    return pg.add_param_group(polys, pm, ly, "Hall bar")


def outline_of(pg, fid, d, layer=None):
    """沿 flake 外框往外（d > 0）/ 往內（d < 0）偏移 d 的形狀（例如 etch mask、contact 區）。"""
    f = pg.flake(fid)
    if not f:
        return None
    try:
        res = O.offset([np.asarray(f["pts"], float)], float(d))
    except Exception:
        res = []
    res = [q for q in res if len(q) >= 3 and abs(geom.area(q)) > 1e-9]
    if not res:
        pg.app.status("偏移後沒有形狀了（往內太多？）", "warn")
        return None
    ly = layer or pg.new_layer() or pg._electrode_layer()
    g = pg.add_shape(max(res, key=lambda q: abs(geom.area(q))), kind="poly", layer=ly,
                     ask=layer is None and pg.new_layer() is None, what="flake 外框")
    pg.app.status(f"沿 flake 外框{'往外' if d > 0 else '往內'} {abs(d):g} µm 加了一個形狀", "ok")
    return g


# ============================================================================ 角度限制、極座標格點、寫場
def lock_angle(pg, prev, x, y):
    k = pg.st.get("angle_lock") or "any"
    if k == "any" or not prev:
        return x, y
    step = float(k)
    p0 = prev[-1]
    dx, dy = x - p0[0], y - p0[1]
    L = math.hypot(dx, dy)
    if L < 1e-12:
        return x, y
    a = math.degrees(math.atan2(dy, dx))
    a = round(a / step) * step
    r = math.radians(a)
    return p0[0] + L * math.cos(r), p0[1] + L * math.sin(r)


def polar_snap(pg, x, y):
    g = pg.grid()
    from . import flake_draw as FD
    cx, cy = FD.sym_center(pg)
    r = math.hypot(x - cx, y - cy)
    a = math.degrees(math.atan2(y - cy, x - cx))
    r = round(r / g) * g
    st = float(pg.st.get("polar_step") or 15.0)
    a = math.radians(round(a / st) * st)
    return cx + r * math.cos(a), cy + r * math.sin(a)


def draw_polar(pg, cv):
    g = pg.grid()
    if not g or (pg.st.get("grid_kind") or "square") != "polar":
        return
    from . import flake_draw as FD
    cx, cy = FD.sym_center(pg)
    x0, y0, x1, y1 = cv.view_box()
    rmax = max(math.hypot(x - cx, y - cy) for x in (x0, x1) for y in (y0, y1))
    step = next((g * m for m in (1, 5, 10, 50, 100, 500, 1000) if g * m * cv.s >= 12), None)
    if step is None:
        return
    k = 1
    while k * step <= rmax and k < 200:
        r = k * step
        pts = [(cx + r * math.cos(t), cy + r * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 96)]
        cv.poly(pts, outline="#cbd5e1", width=1, closed=True)
        k += 1
    st = float(pg.st.get("polar_step") or 15.0)
    for a in np.arange(0, 360, max(st, 5.0)):
        r_ = math.radians(a)
        cv.poly([(cx, cy), (cx + rmax * math.cos(r_), cy + rmax * math.sin(r_))], outline="#e2e8f0", width=1,
                closed=False)


def field_size(pg):
    try:
        return float(pg.st.get("write_field") or 0)
    except (TypeError, ValueError):
        return 0.0


def draw_fields(pg, cv):
    f = field_size(pg)
    if f <= 0:
        return
    x0, y0, x1, y1 = cv.view_box()
    if (x1 - x0) / f > 80:
        return
    i0, i1 = math.floor(x0 / f), math.ceil(x1 / f)
    j0, j1 = math.floor(y0 / f), math.ceil(y1 / f)
    for i in range(i0, i1 + 1):
        cv.poly([(i * f, y0), (i * f, y1)], outline="#f59e0b", width=1, closed=False, dash=(10, 6))
    for j in range(j0, j1 + 1):
        cv.poly([(x0, j * f), (x1, j * f)], outline="#f59e0b", width=1, closed=False, dash=(10, 6))
    for x, y in field_crossings(pg)[:200]:
        cv.cross(x, y, 7, "#f59e0b", "")


def field_crossings(pg):
    """跨過寫場邊界的形狀（拼接的地方容易錯位）→ [(x, y)]（形狀的中心）。"""
    f = field_size(pg)
    if f <= 0:
        return []
    key = (getattr(pg, "_rev", 0), f)
    c = getattr(pg, "_field_cache", None)
    if c and c[0] == key:
        return c[1]
    out = []
    for s in P.electrode_shapes(pg.d, pg.tips):
        b = geom.bbox(s.pts)
        if math.floor(b[0] / f) != math.floor((b[2] - 1e-9) / f) or math.floor(b[1] / f) != math.floor((b[3] - 1e-9) / f):
            out.append(tuple(geom.centroid(s.pts)))
    pg._field_cache = (key, out)
    return out


# ============================================================================ 每層規則、即時檢查
def rules(pg):
    r = pg.st.get("drc_rules")
    if not isinstance(r, dict):
        r = {}
        pg.st["drc_rules"] = r
    return r


def check_all(d, tpl, defaults, layer_rules):
    """每一層用自己的最小線寬 / 間距（沒設的用預設）。→ issues（每個多一個 layer）。"""
    from ..layout import drc
    out = []
    base = {k: d.get(k) for k in d}
    done = set()
    for key, r in (layer_rules or {}).items():
        try:
            ly, dt = (int(v) for v in str(key).split("/"))
        except ValueError:
            continue
        sub = dict(base)
        sub["free"] = [g for g in d.get("free", []) if list(g.get("layer") or [])[:2] == [ly, dt]]
        sub["arrays"] = [a for a in d.get("arrays", []) if list(a.get("layer") or [])[:2] == [ly, dt]]
        sub["leads"] = {k: v for k, v in (d.get("leads") or {}).items() if any(a["id"] == str(k).split(":")[0]
                                                                              for a in sub["arrays"])}
        sub["texts"] = [t for t in d.get("texts", []) if list(t.get("layer") or [])[:2] == [ly, dt]]
        sub["insts"] = []
        for i in drc.check(sub, tpl, float(r.get("w", defaults[0])), float(r.get("s", defaults[1]))):
            i["layer"] = key
            out.append(i)
        done.add((ly, dt))
    rest = dict(base)
    rest["free"] = [g for g in d.get("free", []) if tuple(list(g.get("layer") or [0, 0])[:2]) not in done]
    rest["arrays"] = [a for a in d.get("arrays", []) if tuple(list(a.get("layer") or [0, 0])[:2]) not in done]
    rest["texts"] = [t for t in d.get("texts", []) if tuple(list(t.get("layer") or [0, 0])[:2]) not in done]
    out += drc.check(rest, tpl, defaults[0], defaults[1])
    return out


def live_check_soon(pg):
    if not pg.st.get("live_drc"):
        return
    j = getattr(pg, "_live_job", None)
    if j is not None:
        try:
            pg.app.root.after_cancel(j)
        except tk.TclError:
            pass
    pg._live_job = pg.app.root.after(900, lambda: _live_run(pg))


def _live_run(pg):
    pg._live_job = None
    keys = ("free", "arrays", "leads", "texts", "insts", "cells", "flakes", "wafer", "taper", "landing", "template")
    d = copy.deepcopy({k: pg.d[k] for k in keys if k in pg.d})
    tpl = pg.tpl
    dfl = (pg.num(pg.drc_w_var.get(), 0.3) if hasattr(pg, "drc_w_var") else 0.3,
           pg.num(pg.drc_s_var.get(), 0.3) if hasattr(pg, "drc_s_var") else 0.3)
    lr = copy.deepcopy(rules(pg))
    rev = getattr(pg, "_rev", 0)
    from . import flake_fab as FF                       # v0.48：製程規則一起即時檢查
    fin, tips = FF.check_inputs(pg), list(pg.tips)

    def work():
        res = check_all(d, tpl, dfl, lr)
        try:
            res = sorted(res + FF.check_d(d, tips, fin), key=lambda r: 0 if r["level"] == "error" else 1)
        except Exception:                               # noqa: BLE001
            pass
        pg.app.post(("call", lambda: _live_done(pg, res, rev)))
    pg.app.submit(work)


def _live_done(pg, res, rev):
    pg._live_issues = res
    pg._live_seen = (rev, res)
    pg.say()
    pg.canvas.redraw_soon()
    fill_issue_list(pg)
    n_e = sum(1 for i in res if i["level"] == "error")
    if res:
        pg.app.status(f"即時檢查：{n_e} 個錯誤、{len(res) - n_e} 個注意（畫布上紅色 / 橘色 ✕）", "warn" if n_e else "info")


def fill_issue_list(pg):
    """右邊的問題清單：有問題才出現（在「選取的物件」上面），沒問題 / 關掉即時檢查就收起來。"""
    box = getattr(pg, "live_box", None)
    if box is None:
        return
    res = (getattr(pg, "_live_issues", None) or []) if pg.st.get("live_drc") else []
    t = pg.live_tree
    t.delete(*t.get_children())
    if not res:
        if box.winfo_manager():
            box.pack_forget()
        return
    for k, i in enumerate(res[:200]):
        ly = f"[{i['layer']}] " if i.get("layer") else ""
        t.insert("", "end", iid=str(k), values=("✕" if i["level"] == "error" else "！",
                                               f"{ly}{i.get('kind', '')}：{i.get('text') or i.get('msg', '')}"))
    n_e = sum(1 for i in res if i["level"] == "error")
    pg.live_lab.configure(text=f"即時檢查：{n_e} 個錯誤、{len(res) - n_e} 個注意", fg=T.ERROR if n_e else T.WARNING)
    if not box.winfo_manager():
        box.pack(fill="x", pady=(0, 4), before=pg.prop_host)


def goto_issue(pg, i, half=15.0):
    """跳到問題的位置（放大到附近 ±15 µm），在那裡畫一個圈。"""
    at = i.get("at")
    if not at:
        return False
    x, y = float(at[0]), float(at[1])
    pg.canvas.fit((x - half, y - half, x + half, y + half), 0.0)
    pg._issue_mark = (x, y)
    pg.canvas.redraw_soon()
    pg.app.status(f"{i.get('kind', '')}：{i.get('text') or i.get('msg', '')}", "warn" if i["level"] == "error" else "info")
    return True


def goto_issue_sel(pg):
    sel = pg.live_tree.selection()
    res = getattr(pg, "_live_issues", None) or []
    if sel and int(sel[0]) < len(res):
        return goto_issue(pg, res[int(sel[0])])
    return False


def draw_live(pg, cv):
    m = getattr(pg, "_issue_mark", None)
    if m:
        cv.cross(m[0], m[1], 14, "#dc2626", "")
    if not pg.st.get("live_drc"):
        return
    for i in (getattr(pg, "_live_issues", None) or [])[:300]:
        at = i.get("at")
        if at:
            cv.cross(at[0], at[1], 8, "#dc2626" if i["level"] == "error" else "#f59e0b", "")


class RulesDialog(tk.Toplevel):
    """「⌕ 規則…」：每一層自己的最小線寬 / 間距；整組規則可以存成「電子束 lift-off」這類組合。"""

    def __init__(self, pg):
        super().__init__(pg.app.root)
        from .widgets import ScrollFrame, WrapRow, fit_label, fit_window
        self.pg = pg
        self.title("設計規則")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(pg.app.root)
        fit_window(self, T.px(470), T.px(440), T.px_min(340), T.px_min(320))
        self.minsize(T.px_min(340), T.px_min(320))
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        br.add(ttk.Button(br, text="⌕ 現在檢查", style=f"{KEY}.Accent.TButton", command=pg.run_drc))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy))
        from .dialog_head import add_head
        add_head(self, "⌕ 每一層的規則", KEY)
        sf = ScrollFrame(self, bg=T.CARD)                     # 視窗縮小時可以捲動
        sf.pack(fill="both", expand=True)
        body = sf.body
        fit_label(tk.Label(body, text="沒設的圖層用第 5 步的預設（最小線寬 / 間距）。勾「即時檢查」後，畫的時候就標出違規的地方。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x", pady=(2, 6))
        sets = WrapRow(body, bg=T.CARD, padx=4)
        sets.pack(side="bottom", fill="x", pady=(6, 0))
        sets.add(tk.Label(sets, text="規則組合", bg=T.CARD))
        self.set_var = tk.StringVar(value="")
        self.set_cb = sets.add(ttk.Combobox(sets, textvariable=self.set_var, values=list(self._sets()), width=12))
        sets.add(ttk.Button(sets, text="套用組合", style=f"{KEY}.Ghost.TButton", command=self.load_set))
        sets.add(ttk.Button(sets, text="☆ 存成組合", style=f"{KEY}.Ghost.TButton", command=self.save_set))
        ed = WrapRow(body, bg=T.CARD, padx=4)
        ed.pack(side="bottom", fill="x", pady=(6, 0))
        self.v_ly, self.v_w, self.v_s = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ed.add(tk.Label(ed, text="圖層", bg=T.CARD))
        self.ly_cb = ed.add(ttk.Combobox(ed, textvariable=self.v_ly, width=10,
                                         values=[f"{int(e['layer'])}/{int(e['datatype'])}" for e in pg.layers.entries]))
        ed.add(tk.Label(ed, text="最小線寬", bg=T.CARD))
        ed.add(ttk.Entry(ed, textvariable=self.v_w, width=6))
        ed.add(tk.Label(ed, text="間距", bg=T.CARD))
        ed.add(ttk.Entry(ed, textvariable=self.v_s, width=6))
        ed.add(ttk.Button(ed, text="儲存這條規則", style=f"{KEY}.Ghost.TButton", command=self.save_rule))
        ed.add(ttk.Button(ed, text="刪除", style=f"{KEY}.Danger.TButton", command=self.delete_rule))
        self.live_var = tk.BooleanVar(value=bool(pg.st.get("live_drc")))
        ttk.Checkbutton(body, text="即時檢查（畫的時候就標出來）", variable=self.live_var, style=f"{KEY}.TCheckbutton",
                        command=self.toggle_live).pack(side="bottom", anchor="w")
        self.tree = ttk.Treeview(body, columns=("ly", "w", "s"), show="headings", height=5, style=f"{KEY}.Treeview")
        for c, t_, w in (("ly", "圖層", 100), ("w", "最小線寬 µm", 110), ("s", "最小間距 µm", 110)):
            self.tree.heading(c, text=t_)
            self.tree.column(c, width=T.px(w), anchor="w")
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._pick())
        self.fill()

    def _sets(self):
        s = self.pg.app.state.get("drc_sets")
        if not isinstance(s, dict):
            s = {}
            self.pg.app.state["drc_sets"] = s
        return s

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        for k, r in sorted(rules(self.pg).items()):
            self.tree.insert("", "end", iid=k, values=(k, f"{float(r['w']):g}", f"{float(r['s']):g}"))

    def _pick(self):
        sel = self.tree.selection()
        if sel:
            r = rules(self.pg)[sel[0]]
            self.v_ly.set(sel[0])
            self.v_w.set(f"{float(r['w']):g}")
            self.v_s.set(f"{float(r['s']):g}")

    def save_rule(self, ly=None, w=None, s=None):
        ly = str(self.v_ly.get() if ly is None else ly).strip()
        w = self.pg.num(self.v_w.get() if w is None else w)
        s = self.pg.num(self.v_s.get() if s is None else s)
        if not re.fullmatch(r"\d+/\d+", ly) or not w or not s or w <= 0 or s <= 0:
            self.pg.app.status("圖層要像 11/11，線寬、間距要 > 0", "warn")
            return False
        rules(self.pg)[ly] = {"w": float(w), "s": float(s)}
        self.pg.app.save_state_soon()
        self.fill()
        live_check_soon(self.pg)
        return True

    def delete_rule(self):
        sel = self.tree.selection()
        if sel:
            rules(self.pg).pop(sel[0], None)
            self.fill()

    def toggle_live(self):
        self.pg.st["live_drc"] = bool(self.live_var.get())
        if self.pg.st["live_drc"]:
            live_check_soon(self.pg)
        else:
            self.pg._live_issues = None
            self.pg._issue_mark = None
            self.pg.canvas.redraw_soon()
        fill_issue_list(self.pg)

    def save_set(self, name=None):
        nm = str(self.set_var.get() if name is None else name).strip()
        if not nm:
            return False
        self._sets()[nm] = copy.deepcopy(rules(self.pg))
        self.set_cb.configure(values=list(self._sets()))
        self.pg.app.save_state_soon()
        self.pg.app.status(f"規則存成組合「{nm}」", "ok")
        return True

    def load_set(self, name=None):
        nm = str(self.set_var.get() if name is None else name).strip()
        r = self._sets().get(nm)
        if r is None:
            return False
        self.pg.st["drc_rules"] = copy.deepcopy(r)
        self.fill()
        live_check_soon(self.pg)
        return True


# ============================================================================ 剖面、3D、第二個視窗
def thickness(pg, ly):
    e = pg.layers.find(ly[0], ly[1]) or {}
    try:
        return float(e.get("thick", THICK.get(e.get("role"), 30.0)))
    except (TypeError, ValueError):
        return 30.0


def parse_other_thick(text):
    """AFM 那一步的「其他厚度」：「graphene 1.20 nm; Bi 30 nm」→ {"graphene": 1.2, "bi": 30.0}。"""
    out = {}
    for part in re.split(r"[;；,，\n]", str(text or "")):
        m = re.match(r"\s*([^\d\s][^\d]*?)\s*([-+]?\d+(?:\.\d+)?)\s*(nm)?\s*$", part)
        if m:
            out[m.group(1).strip().lower()] = float(m.group(2))
    return out


def afm_from_record(rec):
    """樣品紀錄 → AFM 量到的厚度 {材料（小寫）: nm}（越後面的 AFM 那一步越新，蓋過前面的）。"""
    out = {}
    for st in (rec or {}).get("steps", []):
        if st.get("kind") != "afm":
            continue
        p = st.get("params") or {}
        try:
            if p.get("hbn_nm") not in (None, ""):
                out["hbn"] = float(p["hbn_nm"])
        except (TypeError, ValueError):
            pass
        out.update(parse_other_thick(p.get("x_其他厚度")))
    return out


def afm_thickness(pg):
    """這份設計連到的樣品，AFM 量到的厚度（有快取；樣品頁還沒讀過就先不讀，回傳空的）。"""
    lab = str(pg.d.get("sample") or "").strip()
    if not lab:
        return {}
    try:
        sp = pg.app.page("Samples")
    except Exception:                                          # noqa: BLE001
        sp = None
    lib = getattr(sp, "lib", None)
    if lib is None:
        return {}
    key = (lab, id(lib), getattr(lib, "rev", None))
    c = getattr(pg, "_afm_cache", None)
    if c and c[0] == key:
        return c[1]
    out = {}
    try:
        s_ = sp.find(lab)
        if s_ is not None:
            out = afm_from_record(sp.record(s_))
    except Exception:                                          # noqa: BLE001
        out = {}
    pg._afm_cache = (key, out)
    return out


def flake_material(pg, f):
    m = str(f.get("material") or "").strip()
    if not m:
        ly = list(f.get("layer") or [])
        e = pg.layers.find(int(ly[0]), int(ly[1])) if len(ly) >= 2 else None
        m = str((e or {}).get("name") or (ly[2] if len(ly) > 2 else ""))
    return m


def flake_thick(pg, f):
    """一片 flake 的厚度 → (nm, 從哪裡來)：自己填的 → AFM 量的（照材料）→ 圖層表 → 預設。"""
    try:
        if f.get("thick_nm") not in (None, ""):
            return float(f["thick_nm"]), "自己填的"
    except (TypeError, ValueError):
        pass
    mat = flake_material(pg, f).lower()
    afm = afm_thickness(pg)
    for k, v in afm.items():
        if k and mat and (k == mat or k in mat or mat in k):
            return float(v), "AFM"
    ly = list(f.get("layer") or [5, 0])
    return thickness(pg, (int(ly[0]), int(ly[1]))), "圖層表"


def stack_items(pg, only_view=False):
    """剖面 / 3D 用：[(layer, 多邊形, 厚度 nm, 來源)]；flake 用自己的厚度（AFM），其他用圖層表。"""
    items = []
    for f in pg.d.get("flakes", []):
        if f.get("role") == "other":
            continue
        t, src = flake_thick(pg, f)
        items.append((tuple(int(v) for v in list(f.get("layer") or [5, 0])[:2]), np.asarray(f["pts"], float), t, src))
    for s_ in P.electrode_shapes(pg.d, pg.tips):
        ly = (int(s_.layer), int(s_.datatype))
        items.append((ly, np.asarray(s_.pts, float), thickness(pg, ly), "圖層表"))
    return items


def _z_levels(pg, items):
    """每一層的底在多高：下面那幾層的最大厚度累加（同一層不同 flake 厚度可以不一樣）。"""
    order = {k: i for i, k in enumerate(pg.layers.draw_order())}
    lys = sorted({it[0] for it in items}, key=lambda k: order.get(k, -1))
    z, out = 0.0, {}
    for ly in lys:
        out[ly] = z
        z += max((it[2] for it in items if it[0] == ly and math.isfinite(it[2])), default=0.0)   # NaN 厚度不算
    return out, z


def section_data(pg, p1, p2):
    """沿 p1 → p2 每一塊碰到的區間：[(layer, [(s0, s1, 厚度, 來源)…])]（s = 離 p1 的距離 µm），照畫的順序（下面先）。"""
    p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
    d = p2 - p1
    L = float(np.hypot(*d))
    if L < 1e-9:
        return [], 0.0
    xs = np.linspace(0, 1, 400)
    pts = p1 + np.outer(xs, d)
    by = {}
    for ly, q, t, src in stack_items(pg):
        b = geom.bbox(q)
        if b[2] < min(p1[0], p2[0]) or b[0] > max(p1[0], p2[0]) or b[3] < min(p1[1], p2[1]) or b[1] > max(p1[1], p2[1]):
            continue
        inside = np.array([geom.inside(q, float(x), float(y)) for x, y in pts])
        if not inside.any():
            continue
        on, s0 = False, 0.0
        for k, v in enumerate(inside):
            if v and not on:
                on, s0 = True, xs[k] * L
            elif not v and on:
                on = False
                by.setdefault(ly, []).append((s0, xs[k] * L, t, src))
        if on:
            by.setdefault(ly, []).append((s0, L, t, src))
    order = {k: i for i, k in enumerate(pg.layers.draw_order())}
    return sorted(by.items(), key=lambda kv: order.get(kv[0], -1)), L


def show_section(pg, p1, p2):
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
    from matplotlib.patches import Rectangle
    from .widgets import fit_window
    data, L = section_data(pg, p1, p2)
    w = tk.Toplevel(pg.app.root)
    w._tip_scope = "SectionView"
    w.title("剖面")
    fit_window(w, T.px(720), T.px(380), T.px_min(420), T.px_min(260))
    fig = Figure(figsize=(7, 3.2), dpi=100)
    ax = fig.add_subplot(111)
    flat = [(ly, a, b, t, src) for ly, segs in data for a, b, t, src in segs]
    zs, ztop = _z_levels(pg, [(ly, None, t, src) for ly, a, b, t, src in flat]) if flat else ({}, 0.0)
    srcs = set()
    for ly, segs in data:
        e = pg.layers.find(*ly) or {}
        col = e.get("color", "#888888")
        hmax = 0.0
        for s0, s1, t, src in segs:
            ax.add_patch(Rectangle((s0, zs[ly]), s1 - s0, t, fc=col, ec="#1f2937", lw=0.5, alpha=0.85))
            if src == "AFM":
                ax.text((s0 + s1) / 2, zs[ly] + t / 2, f"{t:g} nm", ha="center", va="center", fontsize=7)
            hmax = max(hmax, t)
            srcs.add(src)
        ax.text(L * 1.01, zs[ly] + hmax / 2, f"{ly[0]}/{ly[1]} {e.get('name', '')}", va="center", fontsize=7)
    ax.set_xlim(0, L * 1.18 if L else 1)
    ax.set_ylim(0, max(ztop, 1) * 1.1)
    ax.set_xlabel("沿剖面線的距離 (µm)")
    ax.set_ylabel("厚度 (nm)")
    how = "flake 用 AFM 量的厚度" if "AFM" in srcs else "厚度照圖層表（示意）"
    ax.set_title(f"剖面：{len(data)} 層（{how}）", fontsize=9)
    fig.tight_layout()
    cvs = FigureCanvasTkAgg(fig, w)
    cvs.get_tk_widget().pack(fill="both", expand=True)
    cvs.draw()
    pg._section_win = w
    return w, data


def show_3d(pg, limit=300):
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from .widgets import fit_window
    x0, y0, x1, y1 = pg.canvas.view_box()
    items = [it for it in stack_items(pg) if len(it[1]) >= 3 and geom.bbox(it[1])[2] >= x0 and geom.bbox(it[1])[0] <= x1
             and geom.bbox(it[1])[3] >= y0 and geom.bbox(it[1])[1] <= y1]
    order = {k: i for i, k in enumerate(pg.layers.draw_order())}
    items.sort(key=lambda it: order.get(it[0], -1))
    items = items[:limit]
    w = tk.Toplevel(pg.app.root)
    w._tip_scope = "View3D"
    w.title("3D 疊層（畫面範圍）")
    fit_window(w, T.px(720), T.px(560), T.px_min(420), T.px_min(320))
    fig = Figure(figsize=(7, 5.5), dpi=100)
    ax = fig.add_subplot(111, projection="3d")
    k = max(x1 - x0, 1) * 0.05 / 1000.0                       # nm → 畫面上的高度（放大看得出來）
    zs, ztop = _z_levels(pg, items) if items else ({}, 0.0)
    for ly, q, t, src in items:
        e = pg.layers.find(*ly) or {}
        z0, h = zs.get(ly, 0.0) * k, t * k
        if not (np.all(np.isfinite(np.asarray(q, float))) and math.isfinite(z0) and math.isfinite(h)):
            continue                                       # v0.51：厚度 / 座標壞掉（NaN）的不畫，不要整個 3D 打不開
        top = [(x, y, z0 + h) for x, y in q]
        bot = [(x, y, z0) for x, y in q]
        faces = [top, bot] + [[bot[i], bot[(i + 1) % len(q)], top[(i + 1) % len(q)], top[i]] for i in range(len(q))]
        col = Poly3DCollection(faces, facecolor=e.get("color", "#888888"), edgecolor="#111827", linewidths=0.2, alpha=0.8)
        try:                                               # v0.51：範圍下面自己設，不要每加一塊就自動算一次
            ax.add_collection3d(col, autolim=False)        # （又慢；遇到退化的面還會算出 NaN 範圍）
        except TypeError:                                  # 舊的 matplotlib 沒有 autolim
            ax.add_collection3d(col)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_zlim(0, max(ztop * k if math.isfinite(ztop * k) else 0.0, 1e-3) * 1.2)
    ax.set_xlabel("x (µm)")
    ax.set_ylabel("y (µm)")
    n_afm = sum(1 for it in items if it[3] == "AFM")
    ax.set_title(f"{len(items)} 個形狀（{n_afm} 片 flake 用 AFM 厚度；高度有放大）", fontsize=9)
    cvs = FigureCanvasTkAgg(fig, w)
    cvs.get_tk_widget().pack(fill="both", expand=True)
    cvs.draw()
    pg._3d_win = w
    return w, len(items)


def open_second_view(pg):
    from .flake_canvas import LayoutCanvas
    from .widgets import fit_window
    old = getattr(pg, "_view2", None)
    if old is not None and old.winfo_exists():
        old.lift()
        return old
    w = tk.Toplevel(pg.app.root)
    w._tip_scope = "SecondView"
    w.title("第二個視窗（同一份設計）")
    fit_window(w, T.px(640), T.px(520), T.px_min(360), T.px_min(300))
    cv = LayoutCanvas(w)
    cv.layers_fn = pg.draw_layers
    cv.dyn_fn = pg.draw_dynamic                     # v0.44：拖曳中會動的（主畫面不畫在設計圖那一層）
    cv.overlay_fn = lambda c: None
    cv.photos = pg.canvas.photos
    cv.pack(fill="both", expand=True)
    w._cv = cv
    w._rev = None

    def tick():
        try:
            if not w.winfo_exists():
                return
            if w._rev != getattr(pg, "_rev", 0):
                w._rev = getattr(pg, "_rev", 0)
                cv.redraw_soon()
            w.after(500, tick)
        except tk.TclError:
            pass
    w.after(200, lambda: (cv.fit(pg.canvas.view_box(), 0.0), tick()))
    pg._view2 = w
    return w


# ============================================================================ SVG / PNG 匯入、PDF / SVG 匯出、兩版比較
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def svg_paths(text):
    """簡單的 SVG：path（M L H V Z C Q，曲線切成小段）、polygon、polyline、rect、circle、ellipse → [多邊形]（SVG 座標，y 往下）。"""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(text)
    except ET.ParseError as ex:
        raise ValueError(f"讀不了 SVG：{ex}") from ex
    out = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        a = el.attrib
        try:
            if tag == "rect":
                x, y, w, h = (float(a.get(k, 0)) for k in ("x", "y", "width", "height"))
                out.append(np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], float))
            elif tag in ("circle", "ellipse"):
                cx, cy = float(a.get("cx", 0)), float(a.get("cy", 0))
                rx = float(a.get("r", a.get("rx", 0)))
                ry = float(a.get("r", a.get("ry", rx)))
                t = np.linspace(0, 2 * math.pi, 64, endpoint=False)
                out.append(np.c_[cx + rx * np.cos(t), cy + ry * np.sin(t)])
            elif tag in ("polygon", "polyline"):
                v = [float(x) for x in re.findall(_NUM, a.get("points", ""))]
                if len(v) >= 6:
                    out.append(np.asarray(v[: len(v) // 2 * 2], float).reshape(-1, 2))
            elif tag == "path":
                out += _path_d(a.get("d", ""))
        except (ValueError, TypeError):
            continue
    return [p for p in out if len(p) >= 3]


def _path_d(d):
    toks = re.findall(r"[MmLlHhVvZzCcQqSsTtAa]|" + _NUM, d)
    polys, cur, pos, start, cmd, i = [], [], np.zeros(2), np.zeros(2), None, 0

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v
    while i < len(toks):
        t = toks[i]
        if re.fullmatch(r"[A-Za-z]", t):
            cmd = t
            i += 1
            if cmd in "Zz":
                if len(cur) >= 3:
                    polys.append(np.asarray(cur, float))
                cur, pos = [], start.copy()
                continue
        if cmd is None:
            break
        rel = cmd.islower()
        c = cmd.upper()
        base = pos if rel else np.zeros(2)
        if c == "M":
            if len(cur) >= 3:
                polys.append(np.asarray(cur, float))
            pos = base + (num(), num())
            start = pos.copy()
            cur = [pos.copy()]
            cmd = "l" if rel else "L"
        elif c == "L":
            pos = base + (num(), num())
            cur.append(pos.copy())
        elif c == "H":
            pos = np.array([(pos[0] if rel else 0) + num(), pos[1]])
            cur.append(pos.copy())
        elif c == "V":
            pos = np.array([pos[0], (pos[1] if rel else 0) + num()])
            cur.append(pos.copy())
        elif c in "CS":
            if c == "C":
                p1 = base + (num(), num())
            else:
                p1 = pos.copy()
            p2 = base + (num(), num())
            p3 = base + (num(), num())
            for tt in np.linspace(0, 1, 10)[1:]:
                q = (1 - tt) ** 3 * pos + 3 * (1 - tt) ** 2 * tt * p1 + 3 * (1 - tt) * tt ** 2 * p2 + tt ** 3 * p3
                cur.append(q)
            pos = p3
        elif c in "QT":
            p1 = base + (num(), num()) if c == "Q" else pos.copy()
            p2 = base + (num(), num())
            for tt in np.linspace(0, 1, 8)[1:]:
                cur.append((1 - tt) ** 2 * pos + 2 * (1 - tt) * tt * p1 + tt ** 2 * p2)
            pos = p2
        elif c == "A":
            for _ in range(5):
                num()
            pos = base + (num(), num())
            cur.append(pos.copy())
        else:
            i += 1
    if len(cur) >= 3:
        polys.append(np.asarray(cur, float))
    return polys


def png_polys(path, threshold=0.5, max_side=600):
    """PNG / JPG → 黑色（暗的）部分的多邊形（像素座標，y 往下）。有洞的切一刀接起來。"""
    import contourpy
    from PIL import Image

    from ..layout import textfont as TF
    im = Image.open(path).convert("L")
    s = max(im.size) / max_side
    if s > 1:
        im = im.resize((int(im.size[0] / s), int(im.size[1] / s)))
    else:
        s = 1.0
    a = np.asarray(im, float) / 255.0
    z = np.pad((a < threshold).astype(float), 1)
    gen = contourpy.contour_generator(z=z)
    rings = [np.asarray(ln, float)[:, ::-1][:, ::-1] for ln in gen.lines(0.5) if len(ln) >= 4]
    rings = [(r - 1) * s for r in rings]
    out = []
    for o, holes in TF._depth_rings(rings):
        out.append(B.keyhole(o, holes) if holes else o)
    return [geom.dedupe(p) for p in out if len(p) >= 3 and abs(geom.area(p)) > s * s * 4]


def place_imported(pg, polys, size_um, center=None, layer=None, flip_y=True):
    """匯入的形狀：放大縮小成寬 size_um、放在 center（預設畫面中心），加到 layer（一步復原）。"""
    if not polys:
        return []
    allp = np.vstack(polys)
    b = (allp.min(axis=0), allp.max(axis=0))
    w = float(max(b[1][0] - b[0][0], 1e-9))
    k = float(size_um) / w
    mid = (b[0] + b[1]) / 2
    if center is None:
        x0, y0, x1, y1 = pg.canvas.view_box()
        center = ((x0 + x1) / 2, (y0 + y1) / 2)
    ly = list(layer or pg.new_layer() or pg._electrode_layer())
    pg.snapshot("匯入圖形")
    made = []
    for p in polys:
        q = (np.asarray(p, float) - mid) * k
        if flip_y:
            q[:, 1] = -q[:, 1]
            q = q[::-1]
        q = q + np.asarray(center, float)
        g = {"id": E.new_id("e"), "layer": ly, "pts": geom.snap(q).tolist(), "kind": "poly"}
        pg.d["free"].append(g)
        made.append(g)
    pg.sel, pg.multi = None, []
    pg.gs.items = [("free", g["id"]) for g in made]
    pg.changed()
    pg.fill_props()
    return made


def import_vector(pg):
    from tkinter import simpledialog

    from . import filehints as FH
    path = FH.ask_open("vector_import", pg.app.root, "匯入圖形（SVG / PNG）")
    if not path:
        return None
    try:
        if str(path).lower().endswith(".svg"):
            with open(path, encoding="utf-8") as f:
                polys = svg_paths(f.read())
        else:
            polys = png_polys(path)
    except (ValueError, OSError) as ex:
        pg.app.status(f"{ex}　{FH.explain('vector_import')}", "error")
        return None
    if not polys:
        pg.app.status("檔案裡找不到形狀（PNG：要黑白清楚的圖；SVG：要有填色的形狀）", "warn")
        return None
    size = simpledialog.askstring("匯入圖形", f"找到 {len(polys)} 個形狀。整個要多寬（µm）？", initialvalue="50",
                                  parent=pg.app.root)
    w = pg.num(size or "")
    if not w or w <= 0:
        return None
    made = place_imported(pg, polys, w)
    pg.app.status(f"匯入 {len(made)} 個形狀（寬 {w:g} µm，放在畫面中間；選著，可以直接拖、換圖層）", "ok")
    return made


def export_figure(pg, path):
    """設計圖存成 PDF / SVG（顏色照圖層，放進簡報 / 論文）。"""
    from matplotlib.figure import Figure
    from matplotlib.patches import Polygon
    fig = Figure(figsize=(7, 7), dpi=150)
    ax = fig.add_subplot(111)
    order = {k: i for i, k in enumerate(pg.layers.draw_order())}
    items = [(tuple(list(f.get("layer") or [5, 0])[:2]), f["pts"]) for f in pg.d.get("flakes", []) if f.get("role") != "other"]
    items += [((s.layer, s.datatype), s.pts) for s in P.electrode_shapes(pg.d, pg.tips)]
    items.sort(key=lambda it: order.get(it[0], -1))
    x0, y0, x1, y1 = pg.canvas.view_box()
    for ly, q in items:
        e = pg.layers.find(*ly) or {}
        col = e.get("color", "#888888")
        ax.add_patch(Polygon(np.asarray(q, float), closed=True, fc=col, ec=col, alpha=0.75, lw=0.4))
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.set_xlabel("x (µm)")
    ax.set_ylabel("y (µm)")
    fig.tight_layout()
    fig.savefig(path)
    return path


def compare_design(pg, other):
    """和另一份設計比：每一層 XOR → 多出來的（綠）、少掉的（紅）。→ {"added": [...], "removed": [...], "layers": n}。"""
    def by_layer(d):
        out = {}
        for s in P.electrode_shapes(d, P.placed_tips(d, pg.tpl)):
            out.setdefault((s.layer, s.datatype), []).append(np.asarray(s.pts, float))
        return out
    A, Bd = by_layer(pg.d), by_layer(other)
    added, removed, n = [], [], 0
    for ly in set(A) | set(Bd):
        a, b = A.get(ly, []), Bd.get(ly, [])
        try:
            add = B.subtract(a, b) if a else []
            rem = B.subtract(b, a) if b else []
        except Exception:
            continue
        add = [p for p in add if abs(geom.area(p)) > 1e-4]
        rem = [p for p in rem if abs(geom.area(p)) > 1e-4]
        if add or rem:
            n += 1
        added += add
        removed += rem
    res = {"added": added, "removed": removed, "layers": n}
    pg._compare = res
    pg.canvas.redraw_soon()
    return res


def draw_compare(pg, cv):
    c = getattr(pg, "_compare", None)
    if not c:
        return
    for p in c["added"][:500]:
        cv.poly(p, outline="#16a34a", width=2)
    for p in c["removed"][:500]:
        cv.poly(p, outline="#dc2626", width=2, dash=(4, 2))


def compare_dialog(pg):
    from . import filehints as FH
    path = FH.ask_open("flake_design", pg.app.root, "選要比較的另一份設計", multiple=False)
    if not path:
        return None
    try:
        other = P.load(path)
    except Exception as ex:                                    # noqa: BLE001
        pg.app.status(f"讀不了：{ex}", "error")
        return None
    res = compare_design(pg, other)
    pg.app.status(f"和「{path.split('/')[-1]}」比：{res['layers']} 層不一樣；綠 = 這份多的、紅虛線 = 這份少的"
                  "（再按一次「⇄ 比較」選同一份可以更新；Esc 清掉）", "info")
    return res


# ============================================================================ Python 腳本、巨集錄製
class Api:
    """腳本用的設計 API（只改這份設計；整段腳本是一步，可以 Ctrl+Z 復原）。"""

    def __init__(self, pg):
        self.pg = pg
        self.made = 0
        self.vars = pg.var_values()

    def _ly(self, layer):
        if layer is None:
            return list(self.pg.new_layer() or self.pg._electrode_layer())
        ly = list(layer)
        e = self.pg.layers.find(int(ly[0]), int(ly[1]) if len(ly) > 1 else 0) or {}
        return [int(ly[0]), int(ly[1]) if len(ly) > 1 else 0, e.get("name", "")]

    def poly(self, pts, layer=None):
        q = np.asarray(pts, float)
        g = {"id": E.new_id("e"), "layer": self._ly(layer), "pts": geom.snap(q).tolist(), "kind": "poly"}
        self.pg.d["free"].append(g)
        self.made += 1
        return g["id"]

    def rect(self, cx, cy, w, h, angle=0.0, layer=None):
        return self.poly(geom.rect(cx, cy, w, h, angle), layer)

    def path(self, pts, w, layer=None, ends="flat"):
        path = {"pts": [[float(a), float(b)] for a, b in pts], "w": float(w)}
        if ends != "flat":
            path["ends"] = ends
        g = {"id": E.new_id("e"), "layer": self._ly(layer), "pts": geom.snap(O.path_shape(path)).tolist(),
             "kind": "path", "path": path}
        self.pg.d["free"].append(g)
        self.made += 1
        return g["id"]

    def text(self, s, x, y, h=10.0, layer=None, font=None):
        t = {"id": E.new_id("t"), "layer": self._ly(layer), "text": str(s), "x": float(x), "y": float(y), "h": float(h),
             "stroke": None, "angle": 0.0, "anchor": "ll", "mirror": False}
        if font:
            t["font"] = font
        self.pg.d.setdefault("texts", []).append(t)
        self.made += 1
        return t["id"]

    def pcell(self, kind, x, y, angle=0.0, layer=None, **params):
        from ..layout import pcells as PC
        vals = {k: float(v) for k, v in PC.defaults(kind).items()}
        vals.update({k: float(v) for k, v in params.items()})
        return [self.poly(q, layer) for q in PC.generate(kind, vals, x, y, angle)]

    def selected(self):
        """選著的東西（v0.43）：[{kind, id, pts, center, bbox, layer}]；contact 一個一個列出來（kind = "contact"）。"""
        pg = self.pg
        items = list(pg.gs.items)
        if pg.sel and pg.sel not in items:
            items.append(pg.sel)
        out = []

        def add(kind, oid, pts, layer, **kw):
            q = np.asarray(pts, float)
            b = geom.bbox(q)
            out.append(dict(kind=kind, id=oid, pts=[tuple(map(float, p)) for p in q], layer=list(layer or [])[:3],
                            center=((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), bbox=tuple(b), **kw))
        for k, oid in items:
            if k == "free":
                g = _free(pg, oid)
                if g:
                    add("free", oid, g["pts"], g.get("layer"), path=copy.deepcopy(g.get("path")))
            elif k == "array":
                a = next((x for x in pg.d.get("arrays", []) if x["id"] == oid), None)
                if a:
                    for n, q in enumerate(E.contact_polys(a)):
                        add("contact", f"{oid}:{n}", q, a.get("layer"), array=oid, index=n)
            elif k == "text":
                t = next((x for x in pg.d.get("texts", []) if x["id"] == oid), None)
                if t:
                    for q in P.text_polys_of(t)[:1]:
                        add("text", oid, q, t.get("layer"), text=t.get("text", ""))
            elif k == "inst":
                i = next((x for x in pg.d.get("insts", []) if x["id"] == oid), None)
                if i:
                    parts = P.inst_parts(pg.d, i)
                    if parts:
                        allp = np.vstack([p for _, p in parts])
                        b = geom.bbox(allp)
                        add("inst", oid, [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])], parts[0][0])
            elif k == "flake":
                f = pg.flake(oid)
                if f:
                    add("flake", oid, f["pts"], f.get("layer"))
        return out

    def flakes(self):
        return [dict(id=f["id"], name=f.get("name", ""), pts=[tuple(p) for p in f["pts"]], role=f.get("role"))
                for f in self.pg.d.get("flakes", [])]

    def var(self, name):
        return self.vars[name]


SAFE_BUILTINS = {k: __builtins__[k] if isinstance(__builtins__, dict) else getattr(__builtins__, k)
                 for k in ("range", "len", "min", "max", "abs", "round", "float", "int", "str", "list", "tuple",
                           "dict", "enumerate", "zip", "sum", "sorted", "print", "isinstance", "bool", "map", "filter",
                           "any", "all", "reversed")}


def run_script(pg, code, out=None, cursor=None, each=False):
    """跑使用者的腳本（只給設計 API、math、numpy；一步復原）。→ (新增幾個, 訊息)。
    cursor：巨集快捷鍵按下時游標的位置（腳本裡的 CURSOR）；each：對選的每一個各跑一次（腳本裡的 s）。"""
    api = Api(pg)
    lines = []

    def _print(*a, **k):
        lines.append(" ".join(str(x) for x in a))
    env = {"__builtins__": dict(SAFE_BUILTINS, print=_print), "math": math, "np": np, "design": api,
           "rect": api.rect, "poly": api.poly, "path": api.path, "text": api.text, "pcell": api.pcell,
           "flakes": api.flakes, "var": api.var, "V": dict(api.vars), "selected": api.selected,
           "CURSOR": tuple(cursor) if cursor else None}
    targets = api.selected() if each else [None]
    if each and not targets:
        return 0, "✗ 先選要執行的東西（可以框選好幾個；contact 會一個一個跑）"
    pg.snapshot("腳本")
    try:
        prog = compile(code, "<腳本>", "exec")
        for k, tgt in enumerate(targets):
            env["s"], env["i"] = tgt, k
            exec(prog, env)                                     # noqa: S102  使用者自己的腳本（像 KLayout 的 macro）
    except Exception as ex:                                     # noqa: BLE001
        pg.undo()
        return 0, "✗ " + f"{type(ex).__name__}: {ex}"
    if not api.made:
        pg.undo_stack.pop() if pg.undo_stack else None
    pg.changed()
    pg.fill_props()
    return api.made, "\n".join(lines[-50:])


def record_start(pg):
    pg._rec = {"free": {g["id"] for g in pg.d.get("free", [])}, "texts": {t["id"] for t in pg.d.get("texts", [])}}
    pg.app.status("● 開始錄製：之後畫的形狀、文字會變成腳本（按「■ 停止」）", "info")


def record_stop(pg):
    """停止錄製 → 腳本（形狀相對於第一個形狀的中心；ox, oy 改一下就能放到別的地方）。"""
    rec = getattr(pg, "_rec", None)
    pg._rec = None
    if not rec:
        return ""
    new_f = [g for g in pg.d.get("free", []) if g["id"] not in rec["free"]]
    new_t = [t for t in pg.d.get("texts", []) if t["id"] not in rec["texts"]]
    if not new_f and not new_t:
        return "# 沒有錄到新的形狀\n"
    pts0 = np.asarray(new_f[0]["pts"] if new_f else [[new_t[0]["x"], new_t[0]["y"]]], float)
    ox, oy = (float(v) for v in pts0.mean(axis=0))
    out = [f"# 錄製的巨集：{len(new_f)} 個形狀、{len(new_t)} 段文字",
           f"ox, oy = CURSOR or ({ox:.3f}, {oy:.3f})   # 用快捷鍵跑 = 放在游標的位置；也可以直接改這裡"]
    for g in new_f:
        ly = list(g["layer"])[:2]
        if g.get("path"):
            pts = ", ".join(f"(ox{p[0] - ox:+.3f}, oy{p[1] - oy:+.3f})" for p in g["path"]["pts"])
            out.append(f"path([{pts}], {g['path']['w']:g}, layer={ly})")
        else:
            pts = ", ".join(f"(ox{p[0] - ox:+.3f}, oy{p[1] - oy:+.3f})" for p in g["pts"])
            out.append(f"poly([{pts}], layer={ly})")
    for t in new_t:
        out.append(f"text({t['text']!r}, ox{t['x'] - ox:+.3f}, oy{t['y'] - oy:+.3f}, h={t['h']:g}, "
                   f"layer={list(t['layer'])[:2]})")
    return "\n".join(out) + "\n"


EXAMPLES = {
    "每個 contact 加一個 pad": """# 選好 contact（可以框選），按「▶ 對選的每一個」：每個 contact 往上接一段引線和一個 pad
# s = 這一個（s["center"]、s["bbox"]、s["layer"]）；i = 第幾個
x, y = s["center"]
top = s["bbox"][3]
path([(x, top), (x, top + 20)], 2, layer=(11, 11))
rect(x, top + 20 + 10, 20, 20, layer=(11, 11))
""",
    "每個形狀旁邊標編號": """# 選好形狀，按「▶ 對選的每一個」：每個旁邊寫上編號
x0, y0, x1, y1 = s["bbox"]
text(f"{i + 1}", x1 + 2, y0, h=5, layer=(11, 11))
""",
    "沿 x 排漸寬的線": None,
}


EXAMPLE = """# 例子：沿 x 排 5 個寬度漸增的線（W 是變數表裡的變數，沒有的話先在「ƒ 變數…」加）
for i in range(5):
    rect(100 + i * 10, 100, 1 + 0.5 * i, 20, layer=(11, 11))
# 其他：poly([(x, y), …]), path([(x, y), …], 寬), text("S1", x, y, h=10), pcell("hallbar", x, y, L=20)
"""


class ScriptDialog(tk.Toplevel):
    """「⌨ 腳本…」：用 Python 產生圖形（像 KLayout 的 macro）；可以錄製巨集、存起來下次再跑。"""

    def __init__(self, pg):
        super().__init__(pg.app.root)
        from .widgets import WrapRow, fit_label, fit_window
        self.pg = pg
        self.title("腳本與巨集")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(pg.app.root)
        fit_window(self, T.px(620), T.px(560), T.px_min(380), T.px_min(340))
        self.minsize(T.px_min(380), T.px_min(340))
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(fill="x")
        br.add(ttk.Button(br, text="▶ 執行", style=f"{KEY}.Accent.TButton", command=self.run))
        br.add(ttk.Button(br, text="▶ 對選的每一個", style=f"{KEY}.Ghost.TButton", command=lambda: self.run(each=True)))
        self.rec_btn = br.add(ttk.Button(br, text="● 錄製", style=f"{KEY}.Ghost.TButton", command=self.toggle_rec))
        br.add(ttk.Button(br, text="☆ 存起來", style=f"{KEY}.Ghost.TButton", command=self.save))
        br.add(ttk.Button(br, text="⌨ 綁數字鍵…", style=f"{KEY}.Ghost.TButton", command=self.bind_key))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy), side="right")
        from .dialog_head import add_head
        add_head(self, "⌨ 腳本與巨集", KEY)
        fit_label(tk.Label(self, text="可以用 rect、poly、path、text、pcell、flakes()、V（變數）、math、np。整段是一步，"
                                      "Ctrl+Z 復原。「● 錄製」= 之後畫的形狀變成腳本，下次改 ox, oy 就能放到別的地方。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x", pady=(2, 4))
        sr = WrapRow(self, bg=T.CARD, padx=4)
        sr.pack(fill="x")
        sr.add(tk.Label(sr, text="存過的", bg=T.CARD))
        self.pick_var = tk.StringVar(value="")
        self.pick_cb = sr.add(ttk.Combobox(sr, textvariable=self.pick_var, values=list(self._saved()), state="readonly",
                                           width=16))
        self.pick_cb.bind("<<ComboboxSelected>>", lambda e: self.load(self.pick_var.get()))
        sr.add(tk.Label(sr, text="例子", bg=T.CARD))
        self.ex_var = tk.StringVar(value="")
        ex_cb = sr.add(ttk.Combobox(sr, textvariable=self.ex_var, values=list(EXAMPLES), state="readonly", width=16))
        ex_cb.bind("<<ComboboxSelected>>", lambda e: self.load_example(self.ex_var.get()))
        self.keys_lab = sr.add(tk.Label(sr, text=self._keys_text(), bg=T.CARD, fg=T.FAINT, font=T.font(8)))
        self.msg = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6)
        self.msg.pack(side="bottom", fill="x")
        self.text = tk.Text(self, height=14, font=(T.MONO_FAMILY, 9), wrap="none", bg=T.FIELD, fg=T.TEXT, insertbackground=T.TEXT, relief="flat", bd=0, highlightthickness=1, highlightbackground=T.LINE, padx=6, pady=4, undo=True)
        self.text.pack(fill="both", expand=True, pady=(4, 0))
        self.text.insert("1.0", pg.st.get("script_last") or EXAMPLE)

    def _saved(self):
        s = self.pg.app.state.get("scripts")
        if not isinstance(s, dict):
            s = {}
            self.pg.app.state["scripts"] = s
        return s

    def code(self):
        return self.text.get("1.0", "end")

    def run(self, each=False):
        code = self.code()
        self.pg.st["script_last"] = code
        n, msg = run_script(self.pg, code, each=each)
        self.msg.configure(text=(msg or "") + ("\n" if msg else "") + f"新增 {n} 個", fg=T.ERROR if msg.startswith("✗") else T.MUTED)
        if n:
            self.pg.app.status(f"腳本新增了 {n} 個（Ctrl+Z 一次復原）", "ok")
        return n

    def toggle_rec(self):
        if getattr(self.pg, "_rec", None):
            code = record_stop(self.pg)
            self.text.delete("1.0", "end")
            self.text.insert("1.0", code)
            self.rec_btn.configure(text="● 錄製")
            self.msg.configure(text="錄好了：改 ox, oy 再按「▶ 執行」就能在別的地方再做一次；「☆ 存起來」下次用", fg=T.MUTED)
        else:
            record_start(self.pg)
            self.rec_btn.configure(text="■ 停止")
            self.msg.configure(text="錄製中：到畫布上畫形狀、加文字，畫好按「■ 停止」", fg=T.WARNING)

    def save(self, name=None):
        from tkinter import simpledialog
        nm = name or simpledialog.askstring("存起來", "名稱：", parent=self)
        if not nm:
            return None
        self._saved()[nm] = self.code()
        self.pick_cb.configure(values=list(self._saved()))
        self.pg.app.save_state_soon()
        self.msg.configure(text=f"存成「{nm}」", fg=T.MUTED)
        return nm

    def load_example(self, nm):
        code = EXAMPLES.get(nm) or EXAMPLE
        self.text.delete("1.0", "end")
        self.text.insert("1.0", code)

    def _keys_text(self):
        mk = macro_keys(self.pg.app)
        return ("數字鍵：" + "、".join(f"{k}={v}" for k, v in sorted(mk.items()))) if mk else ""

    def bind_key(self, digit=None, name=None):
        """把存過的腳本（巨集）綁到數字鍵 1–9：在畫布上按那個數字 = 在游標的位置跑一次。"""
        from tkinter import simpledialog
        nm = name or self.pick_var.get() or self.save()
        if not nm or nm not in self._saved():
            self.msg.configure(text="先「☆ 存起來」或在「存過的」選一個，再綁數字鍵", fg=T.WARNING)
            return None
        d = digit or simpledialog.askstring("綁數字鍵", f"「{nm}」要用哪個數字鍵（1–9；空白 = 取消綁定）？", parent=self)
        if d is None:
            return None
        err = set_macro_key(self.pg, str(d).strip(), nm)
        self.msg.configure(text=err or f"在畫布上按「{d}」= 在游標的位置跑「{nm}」", fg=T.WARNING if err else T.MUTED)
        self.keys_lab.configure(text=self._keys_text())
        return err is None

    def load(self, nm):
        code = self._saved().get(nm)
        if code is not None:
            self.text.delete("1.0", "end")
            self.text.insert("1.0", code)


def open_script(pg):
    d = getattr(pg, "_script_dlg", None)
    if d is not None and d.winfo_exists():
        d.lift()
        return d
    pg._script_dlg = ScriptDialog(pg)
    return pg._script_dlg


# ============================================================================ 自訂快捷鍵
KEY_ACTIONS = [
    ("select", "選取模式", "s", lambda pg: pg.start_mode("select")),           # v0.50 工具模式
    ("move", "移動模式（按哪裡都拖選著的）", "v", lambda pg: pg.start_mode("move")),
    ("rect", "畫矩形", "b", lambda pg: pg.start_mode("rect")),
    ("poly", "畫多邊形", "p", lambda pg: pg.start_mode("poly", "free")),
    ("path", "畫路徑", "a", lambda pg: pg.start_mode("path")),
    ("curve", "畫曲線", "c", lambda pg: pg.start_mode("path", "curve")),
    ("text", "加文字", "t", None),
    ("measure", "量距離", "r", lambda pg: pg.start_mode("measure")),
    ("partial", "局部（拖邊 / 點、加頂點）", "l", lambda pg: pg.start_mode("partial")),
    ("moveto", "移到座標", "m", lambda pg: pg.gs.start_move_to()),
    ("moveby", "移動距離（指定 dx, dy）", "", lambda pg: pg.gs.start_move_by()),            # v0.53
    ("rotate", "旋轉", "o", lambda pg: pg.gs.start_rotate()),
    ("grid", "格點開關", "g", None),
    ("section", "剖面", "x", lambda pg: pg.start_mode("section")),
]


def macro_keys(app):
    mk = app.state.get("macro_keys")
    if not isinstance(mk, dict):
        mk = {}
        app.state["macro_keys"] = mk
    return mk


def set_macro_key(pg, digit, name):
    """→ None（成功）或錯誤訊息。空白 = 拿掉這個巨集的綁定。"""
    mk = macro_keys(pg.app)
    if not digit:
        for k in [k for k, v in mk.items() if v == name]:
            mk.pop(k)
    elif not re.fullmatch(r"[1-9]", digit):
        return "要是 1 到 9 的數字"
    else:
        for k in [k for k, v in mk.items() if v == name]:
            mk.pop(k)
        mk[digit] = name
    pg.app.save_state_soon()
    pg.rebind_keys()
    return None


def cursor_xy(pg):
    """游標在畫布上的位置（µm）；游標不在畫布上 → 畫面中心。"""
    cv = pg.canvas
    try:
        px, py = cv.cv.winfo_pointerxy()
        u, v = px - cv.cv.winfo_rootx(), py - cv.cv.winfo_rooty()
        if 0 <= u <= cv.cv.winfo_width() and 0 <= v <= cv.cv.winfo_height():
            x, y = cv.s2w(u, v)
            return (pg.grid_xy(x, y) if pg.grid(snap=True) else (float(x), float(y)))
    except tk.TclError:
        pass
    x0, y0, x1, y1 = cv.view_box()
    return ((x0 + x1) / 2, (y0 + y1) / 2)


def run_macro(pg, name, at=None):
    code = (pg.app.state.get("scripts") or {}).get(name)
    if not code:
        pg.app.status(f"找不到巨集「{name}」（在「⌨ 腳本…」存過才能用）", "warn")
        return 0
    at = at or cursor_xy(pg)
    n, msg = run_script(pg, code, cursor=at)
    if msg.startswith("✗"):
        pg.app.status(f"巨集「{name}」出錯：{msg[2:]}", "error")
    else:
        pg.app.status(f"巨集「{name}」放在 ({at[0]:,.2f}, {at[1]:,.2f})：新增 {n} 個（Ctrl+Z 復原）", "ok")
    return n


def key_map(pg):
    m = {a: d for a, _, d, _ in KEY_ACTIONS}
    for a, k in (pg.st.get("keys") or {}).items():
        if a in m:
            m[a] = str(k or "").lower()[:1]
    return m


def bind_keys(pg, cv, extra):
    """照自訂的對照綁快捷鍵（單一字母；畫布有焦點時才有效）。extra：{動作: 函式}（文字、格點這些要 page 自己的）。"""
    for seq in getattr(pg, "_bound_keys", []):
        try:
            cv.unbind(seq)
        except tk.TclError:
            pass
    pg._bound_keys = []
    fns = {a: (extra.get(a) or (lambda f=f: f(pg))) for a, _, _, f in KEY_ACTIONS if f or extra.get(a)}
    for a, k in key_map(pg).items():
        if not k or a not in fns or not re.fullmatch(r"[a-z]", k):
            continue
        for kk in (k, k.upper()):
            seq = f"<KeyPress-{kk}>"
            cv.bind(seq, lambda e, fn=fns[a]: pg._key_cmd(e, fn))
            pg._bound_keys.append(seq)
    for d, name in macro_keys(pg.app).items():               # 巨集：數字鍵 = 在游標的位置跑一次
        if re.fullmatch(r"[1-9]", str(d)):
            seq = f"<KeyPress-{d}>"
            cv.bind(seq, lambda e, nm=name: pg._key_cmd(e, lambda: run_macro(pg, nm)))
            pg._bound_keys.append(seq)


def set_key(pg, action, key):
    """→ None（成功）或錯誤訊息。"""
    k = str(key or "").strip().lower()
    if k and not re.fullmatch(r"[a-z]", k):
        return "快捷鍵要是一個英文字母（空白 = 不用）"
    m = key_map(pg)
    other = next((a for a, kk in m.items() if kk == k and a != action), None) if k else None
    if other:
        lab = next(t for a, t, _, _ in KEY_ACTIONS if a == other)
        return f"「{k.upper()}」已經是「{lab}」的快捷鍵"
    pg.st.setdefault("keys", {})[action] = k
    pg.app.save_state_soon()
    pg.rebind_keys()
    return None


class KeysEditDialog(tk.Toplevel):
    def __init__(self, pg):
        super().__init__(pg.app.root)
        from .widgets import ScrollFrame, WrapRow, fit_label, fit_window
        self.pg = pg
        self.title("改快捷鍵")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(pg.app.root)
        fit_window(self, T.px(380), T.px(460), T.px_min(300), T.px_min(320))
        self.minsize(T.px_min(300), T.px_min(320))
        from .dialog_head import add_head
        add_head(self, "⌨ 改快捷鍵", KEY, sub="畫布上的單一字母")
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        br.add(ttk.Button(br, text="↺ 回到預設", style=f"{KEY}.Ghost.TButton", command=self.reset))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy))
        sf = ScrollFrame(self, bg=T.CARD)                     # 視窗縮小時可以捲動
        sf.pack(fill="both", expand=True)
        body = sf.body
        fit_label(tk.Label(body, text="每個動作一個英文字母（畫布有焦點時按）；打好按 Enter。重複的會提醒。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x")
        self.msg = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6)
        self.msg.pack(side="bottom", fill="x")
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="both", expand=True, pady=(6, 0))
        self.vars = {}
        m = key_map(pg)
        for r, (a, lab, _d, _f) in enumerate(KEY_ACTIONS):
            tk.Label(g, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=1)
            v = tk.StringVar(value=m.get(a, "").upper())
            e = ttk.Entry(g, textvariable=v, width=4)
            e.grid(row=r, column=1, sticky="w", padx=(8, 0))
            e.bind("<Return>", lambda ev, a=a: self.apply(a))
            e.bind("<FocusOut>", lambda ev, a=a: self.apply(a))
            self.vars[a] = v

    def apply(self, a):
        err = set_key(self.pg, a, self.vars[a].get())
        self.msg.configure(text=err or "改好了", fg=T.WARNING if err else T.MUTED)
        if err:
            self.vars[a].set(key_map(self.pg).get(a, "").upper())
        return err is None

    def reset(self):
        self.pg.st["keys"] = {}
        self.pg.rebind_keys()
        for a, v in self.vars.items():
            v.set(key_map(self.pg).get(a, "").upper())
        self.msg.configure(text="回到預設了", fg=T.MUTED)


# ============================================================================ 從別的設計匯入、跨設計貼上
def import_design(pg, path):
    """把另一份設計的自己畫的形狀、文字、區塊加進來（區塊定義一起帶過來）。→ 加了幾個。"""
    other = P.load(path)
    pg.snapshot("從別的設計匯入")
    ids = {}
    for c in other.get("cells", []):
        nc = copy.deepcopy(c)
        ids[c["id"]] = nc["id"] = E.new_id("c")
        pg.d.setdefault("cells", []).append(nc)
    for c in pg.d.get("cells", []):
        for s in c.get("insts", []):
            if s.get("cell") in ids:
                s["cell"] = ids[s["cell"]]
    n = 0
    for g in other.get("free", []):
        ng = copy.deepcopy(g)
        ng["id"] = E.new_id("e")
        ng.get("param", {}).pop("pid", None) if isinstance(ng.get("param"), dict) else None
        pg.d["free"].append(ng)
        n += 1
    for t in other.get("texts", []):
        nt = copy.deepcopy(t)
        nt["id"] = E.new_id("t")
        pg.d.setdefault("texts", []).append(nt)
        n += 1
    for i in other.get("insts", []):
        ni = copy.deepcopy(i)
        ni["id"] = E.new_id("i")
        ni["cell"] = ids.get(i.get("cell"), i.get("cell"))
        pg.d.setdefault("insts", []).append(ni)
        n += 1
    for k, v in (other.get("vars") or {}).items():
        pg.d.setdefault("vars", {}).setdefault(k, v)
    pg.changed()
    pg.fill_props()
    return n


def clip_add_cells(pg):
    """Ctrl+C 之後：複製的區塊把區塊定義也帶著（貼到別的設計也找得到）。"""
    clip = getattr(pg, "clip", None)
    if not clip:
        return
    need = {o.get("cell") for k, o in clip.get("items", []) if k == "inst"}
    clip["cells"] = [copy.deepcopy(c) for c in pg.d.get("cells", []) if c["id"] in need]


def clip_ensure_cells(pg):
    """Ctrl+V 之前：這份設計沒有的區塊（從別的設計複製來的）先加進來。"""
    clip = getattr(pg, "clip", None)
    if not clip:
        return 0
    have = {c["id"] for c in pg.d.get("cells", [])}
    n = 0
    for c in clip.get("cells", []):
        if c["id"] not in have:
            pg.d.setdefault("cells", []).append(copy.deepcopy(c))
            n += 1
    return n


def install(pg):
    """把需要包一層的地方接起來（複製帶區塊定義、貼上補區塊）。"""
    gs = pg.gs
    if getattr(gs, "_more_installed", False):
        return
    gs._more_installed = True
    raw_copy, raw_paste = gs.copy, gs.paste

    def copy_(*a, **k):
        r = raw_copy(*a, **k)
        clip_add_cells(pg)
        return r

    def paste_(*a, **k):
        clip_ensure_cells(pg)
        return raw_paste(*a, **k)
    gs.copy, gs.paste = copy_, paste_
    raw_find = gs.find_in_box

    def find_(*a, **k):
        return filter_items(pg, raw_find(*a, **k))
    gs.find_in_box = find_
