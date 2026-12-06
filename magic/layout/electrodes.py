"""Contact 陣列、樣板（Hall bar / 四點 / 兩點 / 自訂）、往外拉的漸寬引線、U 形接到外圍引線。

Contact 陣列（等寬、等距，可以解鎖個別調整）：
    cx, cy = 陣列中心（µm，到 1 nm）；angle = 逆時針旋轉（度，和 KLayout 一樣）
    角度 0：陣列沿 x 排開，每條 contact 從陣列線往 +y 延伸（anchor = inner：陣列線在 flake 上、往外伸出 flake）
    lengths = 每條的長度（可以各自不同，例如配合 flake 邊緣）
每條電極匯出時是「一個」多邊形：contact → 漸寬引線 → U 形（不重疊，電子束不會重複曝光）。
"""
from __future__ import annotations

import copy
import math
import uuid

import numpy as np

from . import geom

DEFAULT_TAPER = {"w1": 7.0, "d1": 60.0, "w2": 12.0, "d2": 200.0}     # 60 µm 外約 7 µm、200 µm 外 12 µm
DEFAULT_LANDING = {"L": 120.0, "b": 5.0, "mode": "U", "ov": 20.0}   # U 形：沿外圍引線包多長、邊框多寬；
#                                                                      v0.49 mode = "overlap"：直接疊在外圍引線上 ov µm


def new_id(prefix="c"):
    return prefix + uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# Contact 陣列
# ---------------------------------------------------------------------------
def make_array(n=4, w=1.0, s=2.0, L=6.0, angle=0.0, cx=0.0, cy=0.0, layer=(11, 11, "LC"), anchor="inner",
               overhang=1.0, group=""):
    a = {"id": new_id("a"), "n": int(n), "w": float(w), "s": float(s), "L": float(L), "angle": float(angle),
         "cx": float(cx), "cy": float(cy), "layer": list(layer), "anchor": anchor, "overhang": float(overhang),
         "uniform": True, "lengths": [float(L)] * int(n), "widths": None, "offsets": None, "group": group,
         "names": None}
    return a


def _rot(deg):
    t = math.radians(deg)
    return np.array([math.cos(t), math.sin(t)]), np.array([-math.sin(t), math.cos(t)])


def axes(a):
    """(p, d)：p = 陣列排開的方向，d = contact 延伸的方向（anchor=inner 時是往 flake 外）。"""
    p, d = _rot(a["angle"])
    return p, d


def widths(a):
    n = a["n"]
    if not a.get("uniform", True) and a.get("widths") and len(a["widths"]) == n:
        return [float(v) for v in a["widths"]]
    return [float(a["w"])] * n


def offsets(a):
    n = a["n"]
    if not a.get("uniform", True) and a.get("offsets") and len(a["offsets"]) == n:
        return [float(v) for v in a["offsets"]]
    pitch = float(a["w"]) + float(a["s"])
    return [(i - (n - 1) / 2) * pitch for i in range(n)]


def tilts(a):
    """v0.36：每條 contact 自己再轉幾度（相對整組的角度、逆時針為正；繞它在陣列線上的那一端轉）。"""
    n = a["n"]
    t = a.get("tilts") or []
    if not t:
        return [0.0] * n
    return [float(v) for v in (list(t) + [0.0] * n)[:n]]


def axes_i(a, i):
    """第 i 條的 (p, d)：整組的方向再轉它自己的角度。"""
    t = tilts(a)[i] if a.get("tilts") else 0.0
    return _rot(float(a["angle"]) + t) if t else axes(a)


def lengths(a):
    n = a["n"]
    L = a.get("lengths") or []
    if len(L) != n:
        L = (list(L) + [a["L"]] * n)[:n]
        a["lengths"] = L
    return [float(v) for v in L]


def set_count(a, n):
    n = max(1, int(n))
    L = lengths(a)
    a["lengths"] = (L + [a["L"]] * n)[:n]
    if a.get("widths"):
        a["widths"] = (list(a["widths"]) + [a["w"]] * n)[:n]
    if a.get("offsets"):
        a["offsets"] = None
        a["uniform"] = True if not a.get("widths") else a["uniform"]
    if a.get("names"):
        a["names"] = (list(a["names"]) + [""] * n)[:n]
    if a.get("tilts"):
        a["tilts"] = (list(a["tilts"]) + [0.0] * n)[:n]
    a["n"] = n
    return a


def unlock(a):
    """解除「等寬等距」：把目前的寬度、位置寫進每一條，之後可以個別改。"""
    a["widths"] = widths(a)
    a["offsets"] = offsets(a)
    a["uniform"] = False
    return a


def lock(a):
    a["uniform"] = True
    a["widths"] = None
    a["offsets"] = None
    return a


def segment(a, i):
    """第 i 條 contact 的中心線：(起點, 終點)。起點 = 陣列線上，終點 = 往 d 方向 L_i。"""
    p, _ = axes(a)
    _, d = axes_i(a, i)                   # 每條可以自己再轉（v0.36）：繞陣列線上那一端
    c = np.array([a["cx"], a["cy"]], float)
    base = c + p * offsets(a)[i]
    L = lengths(a)[i]
    if a.get("anchor", "inner") == "outer":
        return base + d * L, base         # 外側對齊：陣列線在外面，contact 往 -d 伸進 flake；起點在 flake 上
    return base, base + d * L


def tip_r(a):
    """v0.48：contact 在樣品上那一端的圓角半徑 µm（0 = 直角）。曝光時直角容易 cracking、讓相鄰的 contact 連在一起。"""
    try:
        return max(0.0, float(a.get("tip_r") or 0.0))
    except (TypeError, ValueError):
        return 0.0


def round_start(pts, s0, d, r, k=6):
    """多邊形的第一點和最後一點是起點那一端的兩個角（pts[0]、pts[-1]，都在 s0 旁邊）→ 把這兩個角改成半徑 r 的圓角。
    d = 從起點往裡面的方向。r 會被限制在半寬以內（= 半寬時是半圓頭）。直接算出圓角，不用畫好再擦掉多的。"""
    pts = [np.asarray(q, float) for q in pts]
    if r <= 0 or len(pts) < 4:
        return np.array(pts)
    s0 = np.asarray(s0, float)
    d = np.asarray(d, float)
    d = d / (np.linalg.norm(d) or 1.0)
    A, Bc = pts[0], pts[-1]
    h = float(np.linalg.norm(A - s0))
    if h <= 1e-9:
        return np.array(pts)
    u = (A - s0) / h                                       # 往 A 那一側
    L = float(np.dot(pts[1] - s0, d)) if len(pts) > 1 else h
    r = min(float(r), h, max(L, 0.0) / 2 if L > 0 else h)
    if r <= 1e-9:
        return np.array(pts)
    cB = s0 + d * r - u * (h - r)
    cA = s0 + d * r + u * (h - r)
    arc = []
    for t in np.linspace(0, math.pi / 2, k + 1):            # B 角：從 -u 轉到 -d
        arc.append(cB + r * (math.cos(t) * -u + math.sin(t) * -d))
    for t in np.linspace(0, math.pi / 2, k + 1):            # A 角：從 -d 轉到 +u
        arc.append(cA + r * (math.cos(t) * -d + math.sin(t) * u))
    out = arc + pts[1:-1]
    return geom.dedupe(np.array(out), 1e-7)


def contact_poly(a, i):
    p, d = axes_i(a, i)
    s, e = segment(a, i)
    h = widths(a)[i] / 2
    poly = np.array([s - p * h, e - p * h, e + p * h, s + p * h])
    r = tip_r(a)
    if r > 0:
        poly = round_start(poly, s, e - s, r)
    return geom.snap(poly)


def contact_polys(a):
    return [contact_poly(a, i) for i in range(a["n"])]


def outer_end(a, i):
    """(點, 方向)：引線從這裡接出去。"""
    s, e = segment(a, i)
    v = e - s
    L = float(np.linalg.norm(v)) or 1.0
    return e, v / L


def trim_to_flake(a, flake_pts, overhang=None, which=None):
    """每條 contact 的長度 = 從陣列線到 flake 邊緣的距離 + 超出量。回傳改了幾條。"""
    if flake_pts is None or len(flake_pts) < 3:
        return 0
    ov = float(a.get("overhang", 1.0) if overhang is None else overhang)
    p, d = axes(a)
    c = np.array([a["cx"], a["cy"]], float)
    L = lengths(a)
    n_ok = 0
    outer = a.get("anchor", "inner") == "outer"
    for i in range(a["n"]):
        if which is not None and i not in which:
            continue
        base = c + p * offsets(a)[i]
        d = axes_i(a, i)[1]
        if outer:
            hits = geom.ray_hit(flake_pts, base, -d)      # 從外面往 flake 打：第一次碰到邊緣
            if hits:
                L[i] = round(hits[0] + ov, 3)
                n_ok += 1
            continue
        inside = bool(geom.inside(flake_pts, base[0], base[1]))
        hits = geom.ray_hit(flake_pts, base, d)
        if inside and hits:
            L[i] = round(hits[0] + ov, 3)
            n_ok += 1
        elif not inside and len(hits) >= 2:
            L[i] = round(hits[1] + ov, 3)                # 起點在外面：穿過 flake 到另一邊
            n_ok += 1
    a["lengths"] = L
    return n_ok


def explode(a):
    """v0.36：把一組 contact 拆成每條一組（n = 1）：位置、寬、長、方向（含自己轉的角度）都一樣，之後可以各自移動、旋轉。
    → [(第幾條, 新的陣列)]"""
    p, _ = axes(a)
    c = np.array([a["cx"], a["cy"]], float)
    W, L, O, T = widths(a), lengths(a), offsets(a), tilts(a)
    names = a.get("names") or []
    out = []
    for i in range(a["n"]):
        base = c + p * O[i]
        b = make_array(n=1, w=W[i], s=float(a["s"]), L=L[i], angle=round((float(a["angle"]) + T[i]) % 360.0, 4),
                       cx=round(float(base[0]), 4), cy=round(float(base[1]), 4), layer=tuple(a.get("layer") or (11, 11, "LC")),
                       anchor=a.get("anchor", "inner"), overhang=float(a.get("overhang", 1.0)),
                       group=a.get("group") or a["id"])
        if i < len(names) and names[i]:
            b["names"] = [names[i]]
        if a.get("tip_r"):
            b["tip_r"] = float(a["tip_r"])                # v0.48：末端圓角跟著
        out.append((i, b))
    return out


def mirror_array(a, axis, c):
    """左右翻（axis = "x"：繞 x = c）/ 上下翻（"y"：繞 y = c）一組 contact（原地改）。→ 第 i 條變成第幾條（引線要跟著改編號）。
    鏡像後陣列的方向：左右翻 = −角度、上下翻 = 180° − 角度；等寬等距的照順序反過來排，不是的把位置變號。"""
    n = a["n"]
    if axis == "x":
        a["cx"] = round(2 * float(c) - float(a["cx"]), 4)
        a["angle"] = round((-float(a["angle"])) % 360.0, 4)
    else:
        a["cy"] = round(2 * float(c) - float(a["cy"]), 4)
        a["angle"] = round((180.0 - float(a["angle"])) % 360.0, 4)
    t = [-v for v in tilts(a)]
    if a.get("uniform", True):
        order = list(range(n))[::-1]                      # 新的第 k 條 = 原本的第 n-1-k 條
        a["lengths"] = [lengths(a)[i] for i in order]
        if a.get("widths"):
            a["widths"] = [a["widths"][i] for i in order]
        if a.get("names"):
            a["names"] = [a["names"][i] for i in order]
        t = [t[i] for i in order]
        remap = {i: n - 1 - i for i in range(n)}
    else:
        a["offsets"] = [-float(v) for v in offsets(a)]
        remap = {i: i for i in range(n)}
    a["tilts"] = t if any(abs(v) > 1e-12 for v in t) else []
    return remap


def array_bbox(a):
    return geom.bbox_union([geom.bbox(p) for p in contact_polys(a)])


def handles(a):
    """編輯用的把手：center、rotate（旋轉）、ends（每條的外端）。"""
    p, d = axes(a)
    c = np.array([a["cx"], a["cy"]], float)
    ends = [segment(a, i)[1] for i in range(a["n"])]
    span = max(abs(o) for o in offsets(a)) + max(widths(a))
    rot = c - d * (max(4.0, span * 0.6))
    return {"center": c, "rotate": rot, "ends": ends}


# ---------------------------------------------------------------------------
# 樣板
# ---------------------------------------------------------------------------
TEMPLATES = {
    "hall": "Hall bar",
    "four": "四點",
    "two": "兩點",
}


def template_arrays(kind, cx=0.0, cy=0.0, angle=0.0, layer=(11, 11, "LC"), **p):
    """樣板 → [contact 陣列]（全部繞 (cx, cy) 一起旋轉 angle）。"""
    w = float(p.get("w", 1.0))
    if kind == "two":
        arrs = [make_array(2, p.get("w", 2.0), p.get("gap", 3.0), p.get("L", 6.0), 0, 0, 0, layer, group="兩點")]
    elif kind == "four":
        arrs = [make_array(4, w, p.get("s", 2.0), p.get("L", 6.0), 0, 0, 0, layer, group="四點")]
    elif kind == "hall":
        n = int(p.get("probes", 2))                    # 每邊幾條電壓探針
        s = float(p.get("s", 3.0))                     # 探針之間的間距
        Lc = float(p.get("channel", 8.0))              # 通道長（source 到 drain）
        Wc = float(p.get("width", 3.0))                # 通道寬
        L = float(p.get("L", 5.0))
        top = make_array(n, w, s, L, 0, 0, Wc / 2 - 0.5, layer, group="Hall bar")
        bot = make_array(n, w, s, L, 180, 0, -Wc / 2 + 0.5, layer, group="Hall bar")
        sd_w = float(p.get("sd_w", max(w, Wc * 0.8)))
        left = make_array(1, sd_w, 0, L, 90, -Lc / 2 + 0.5, 0, layer, group="Hall bar")
        right = make_array(1, sd_w, 0, L, -90, Lc / 2 - 0.5, 0, layer, group="Hall bar")
        arrs = [left, top, right, bot]
    else:
        raise ValueError(kind)
    return place_group(arrs, cx, cy, angle)


def place_group(arrs, cx, cy, angle, origin=(0.0, 0.0)):
    """把一組陣列（以 origin 為中心）旋轉 angle、移到 (cx, cy)。"""
    out = []
    for a in arrs:
        b = copy.deepcopy(a)
        b["id"] = new_id("a")
        q = geom.rotate([[a["cx"] - origin[0], a["cy"] - origin[1]]], angle)[0]
        b["cx"], b["cy"] = round(float(q[0] + cx), 3), round(float(q[1] + cy), 3)
        b["angle"] = (a["angle"] + angle) % 360
        out.append(b)
    return out


def group_center(arrs):
    if not arrs:
        return (0.0, 0.0)
    c = np.mean([[a["cx"], a["cy"]] for a in arrs], axis=0)
    return float(c[0]), float(c[1])


def to_template(arrs, name):
    """目前選的陣列 → 自訂樣板（以它們的中心為原點）。"""
    cx, cy = group_center(arrs)
    items = []
    for a in arrs:
        b = copy.deepcopy(a)
        b["cx"], b["cy"] = round(a["cx"] - cx, 3), round(a["cy"] - cy, 3)
        b.pop("id", None)
        items.append(b)
    return {"name": name, "arrays": items, "version": 1}


def from_template(t, cx, cy, angle=0.0, layer=None):
    arrs = []
    for a in t.get("arrays", []):
        b = copy.deepcopy(a)
        b.setdefault("id", new_id("a"))
        if layer is not None:
            b["layer"] = list(layer)
        for k, v in make_array().items():
            b.setdefault(k, v)
        arrs.append(b)
    return place_group(arrs, cx, cy, angle)


# ---------------------------------------------------------------------------
# 外圍引線的尖端（範本 1/1 的大多邊形）與 U 形
# ---------------------------------------------------------------------------
def find_tips(shapes, center, min_size=100.0, max_tip=80.0, layer=(1, 1)):
    """範本裡往外接到 pad 的引線：每個大多邊形離中心最近的那條短邊 = 尖端。"""
    c = np.asarray(center, float)
    tips = []
    for k, s in enumerate(shapes):
        if (s.layer, s.datatype) != tuple(layer) or len(s.pts) < 4:
            continue
        a = geom.arr(s.pts)
        if max(np.ptp(a, axis=0)) < min_size:
            continue
        d = np.linalg.norm(a - c, axis=1)
        order = np.argsort(d)
        i, j = int(order[0]), int(order[1])
        P, Q = a[i], a[j]
        w = float(np.linalg.norm(P - Q))
        if w > max_tip or w < 1:
            continue
        n = len(a)

        def out_dir(idx, other):
            cand = [a[(idx - 1) % n], a[(idx + 1) % n]]
            nb = max(cand, key=lambda v: np.linalg.norm(v - a[other]) if not np.allclose(v, a[other]) else -1)
            v = nb - a[idx]
            return v / (np.linalg.norm(v) or 1)
        uP, uQ = out_dir(i, j), out_dir(j, i)
        mid = (P + Q) / 2
        t = (Q - P) / w
        nrm = np.array([-t[1], t[0]])
        cen = np.array(geom.centroid(a))
        if (cen - mid) @ nrm < 0:
            nrm = -nrm                       # axis：從尖端指向引線裡面
        # 讓 P 在 axis 的左邊、Q 在右邊（逆時針）
        if nrm[0] * (P - mid)[1] - nrm[1] * (P - mid)[0] < 0:
            P, Q, uP, uQ = Q, P, uQ, uP
        ang = math.degrees(math.atan2(*(mid - c)[::-1]))
        tips.append({"id": f"t{k}", "shape": k, "P": P.tolist(), "Q": Q.tolist(), "uP": uP.tolist(),
                     "uQ": uQ.tolist(), "mid": mid.tolist(), "axis": nrm.tolist(), "width": w, "angle": ang})
    tips.sort(key=lambda t: t["angle"])
    return tips


def _line_x(p1, d1, p2, d2):
    """兩條直線（點 + 方向）的交點。"""
    A = np.array([d1, -np.asarray(d2)]).T
    if abs(np.linalg.det(A)) < 1e-12:
        return np.asarray(p1, float)
    t = np.linalg.solve(A, np.asarray(p2, float) - np.asarray(p1, float))
    return np.asarray(p1, float) + t[0] * np.asarray(d1, float)


def make_landing(tip, lp=None):
    """v0.49：照設定接到外圍引線 → (多邊形或 None, 終點, 方向)。
    mode "U"：U 形包住尖端（終點 = U 形底邊外側中點）；"overlap"：引線直接疊上去，終點 = 尖端往引線裡面 ov µm。"""
    lp = dict(DEFAULT_LANDING, **(lp or {}))
    if lp.get("mode") == "overlap":
        return landing_overlap(tip, lp.get("ov"))
    return landing(tip, lp["L"], lp["b"])


def landing_overlap(tip, ov=None):
    ov = float(DEFAULT_LANDING["ov"] if ov is None else ov)
    ax = np.array(tip["axis"], float)
    ax = ax / (np.linalg.norm(ax) or 1.0)
    mid = np.array(tip["mid"], float)
    return None, mid + ax * max(ov, 0.0), ax


def landing(tip, L=None, b=None):
    """U 形（8 點）：底邊跨在尖端上、兩臂沿著引線兩側的邊（跨在邊上），長 L、寬 b。
    回傳 (多邊形, 底邊外側中點, 接近方向)。"""
    L = float(DEFAULT_LANDING["L"] if L is None else L)
    b = float(DEFAULT_LANDING["b"] if b is None else b)
    h = b / 2
    P, Q = np.array(tip["P"]), np.array(tip["Q"])
    uP, uQ = np.array(tip["uP"]), np.array(tip["uQ"])
    ax = np.array(tip["axis"])
    t = (Q - P) / (np.linalg.norm(Q - P) or 1)
    # 每條邊往外（離開引線）的法向量
    nP = np.array([-uP[1], uP[0]])
    if nP @ (P - Q) < 0:
        nP = -nP
    nQ = np.array([-uQ[1], uQ[0]])
    if nQ @ (Q - P) < 0:
        nQ = -nQ
    nB = -ax                                         # 底邊往外（朝 flake）
    # 外側線、內側線
    lo, li = (P + nP * h, uP), (P - nP * h, uP)      # 左臂
    ro, ri = (Q + nQ * h, uQ), (Q - nQ * h, uQ)      # 右臂
    bo, bi = (P + nB * h, t), (P - nB * h, t)        # 底
    pts = [li[0] + li[1] * L,
           _line_x(*li, *bi), _line_x(*bi, *ri),
           ri[0] + ri[1] * L,
           ro[0] + ro[1] * L,
           _line_x(*ro, *bo), _line_x(*bo, *lo),
           lo[0] + lo[1] * L]
    entry = (_line_x(*bo, *lo) + _line_x(*ro, *bo)) / 2
    return geom.snap(np.array(pts)), entry, ax


# ---------------------------------------------------------------------------
# 引線：中心線 + 漸寬 → 一個多邊形（含 contact 與 U 形）
# ---------------------------------------------------------------------------
def width_at(s, w0, taper=None):
    t = dict(DEFAULT_TAPER, **(taper or {}))
    w1, d1, w2, d2 = float(t["w1"]), float(t["d1"]), float(t["w2"]), float(t["d2"])
    if s <= 0:
        return w0
    if s <= d1:
        return w0 + (w1 - w0) * s / max(d1, 1e-9)
    if s <= d2:
        return w1 + (w2 - w1) * (s - d1) / max(d2 - d1, 1e-9)
    return w2


def _resample(pts, marks):
    """在中心線上 arc length = marks 的位置插入點（讓漸寬的轉折剛好在點上）。"""
    p = [np.asarray(pts[0], float)]
    s_list = [0.0]
    s = 0.0
    for k in range(1, len(pts)):
        a, b = np.asarray(pts[k - 1], float), np.asarray(pts[k], float)
        L = float(np.linalg.norm(b - a))
        for m in marks:
            if s < m < s + L - 1e-9:
                p.append(a + (b - a) * (m - s) / L)
                s_list.append(m)
        s += L
        p.append(b)
        s_list.append(s)
    return np.array(p), np.array(s_list)


def electrode_poly(contact_seg, w0, route, taper=None, land=None, end_max=None, tip_r=0.0):
    """contact_seg = (內端, 外端)；route = 外端之後的中心線點（最後一點 = U 形底邊外側中點）；
    land = landing() 的結果（沒有 → 引線直接結束）；tip_r = 樣品上那一端的圓角（v0.48）。回傳一個多邊形。"""
    s0, e0 = np.asarray(contact_seg[0], float), np.asarray(contact_seg[1], float)
    route = [np.asarray(q, float) for q in (route or [])]
    if not route:
        h = w0 / 2
        v = e0 - s0
        v = v / (np.linalg.norm(v) or 1)
        n = np.array([-v[1], v[0]])
        poly = np.array([s0 - n * h, e0 - n * h, e0 + n * h, s0 + n * h])
        if tip_r and tip_r > 0:
            poly = round_start(poly, s0, v, tip_r)
        return geom.snap(poly)
    t = dict(DEFAULT_TAPER, **(taper or {}))
    pts, s = _resample([e0] + route, [t["d1"], t["d2"]])
    w = np.array([width_at(v, w0, t) for v in s])
    if end_max:
        w = np.minimum(w, end_max)
    w[0] = w0
    center, widths = _dedupe_line(np.vstack([s0, pts]), np.r_[w0, w])
    poly = geom.offset_polyline(center, widths)
    rr = float(tip_r or 0.0)
    if land is None:
        if rr > 0:
            poly = round_start(poly, center[0], center[1] - center[0], rr)
        return geom.snap(poly)
    U, entry, ax = land
    if U is None:                                    # v0.49：直接疊在外圍引線上（沒有 U 形）
        if rr > 0:
            poly = round_start(poly, center[0], center[1] - center[0], rr)
        return geom.snap(poly)
    n = len(center)
    left, right = poly[:n], poly[n:][::-1]          # 左邊（沿前進方向）由頭到尾、右邊由頭到尾
    # U 形 8 點：0 左臂內遠端、1 左內角、2 右內角、3 右臂內遠端、4 右臂外遠端、5 右外角、6 左外角、7 左臂外遠端
    # 前進方向 = ax；左邊對應 U 的左側（P 那邊）
    out = list(left[:-1]) + [left[-1]]
    out += [U[6], U[7], U[0], U[1], U[2], U[3], U[4], U[5]]
    out += [right[-1]] + list(right[:-1][::-1])
    out = geom.dedupe(np.array(out))
    if rr > 0:
        out = round_start(out, center[0], center[1] - center[0], rr)
    return geom.snap(out)


def _dedupe_line(pts, w, eps=1e-6):
    keep = [0]
    for i in range(1, len(pts)):
        if np.linalg.norm(pts[i] - pts[keep[-1]]) > eps:
            keep.append(i)
    return pts[keep], np.asarray(w)[keep]


def default_route(contact_end, direction, length=20.0):
    """還沒有繞線時：從 contact 外端直直往外拉一段。"""
    e = np.asarray(contact_end, float)
    return [e + np.asarray(direction, float) * length]


# ---------------------------------------------------------------------------
# v0.48 沿 flake 長邊排一排 contact（像 KLayout 裡畫一條、轉角度、Move 複製成一排，一次做好）
# ---------------------------------------------------------------------------
def long_axis(pts):
    """flake 的長軸：最小外接矩形（凸包的每一條邊試一次）→ (中心, 長軸角度°, 長, 寬)。"""
    a = geom.arr(pts)
    if len(a) < 3:
        return None
    try:
        from scipy.spatial import ConvexHull
        h = a[ConvexHull(a).vertices]
    except Exception:                                    # noqa: BLE001 - 退化的（一條線）：直接用全部的點
        h = a
    best = None
    for k in range(len(h)):
        e = h[(k + 1) % len(h)] - h[k]
        L = float(np.hypot(*e))
        if L < 1e-12:
            continue
        u = e / L
        v = np.array([-u[1], u[0]])
        pu, pv = h @ u, h @ v
        area = (pu.max() - pu.min()) * (pv.max() - pv.min())
        if best is None or area < best[0] - 1e-12:
            best = (area, u, v, pu.min(), pu.max(), pv.min(), pv.max())
    if best is None:
        return None
    _, u, v, u0, u1, v0, v1 = best
    if (u1 - u0) < (v1 - v0):                            # u 一定是長的那一邊
        u, v, u0, u1, v0, v1 = v, -u, v0, v1, -u1, -u0
    c = u * (u0 + u1) / 2 + v * (v0 + v1) / 2
    ang = math.degrees(math.atan2(u[1], u[0])) % 180.0
    return c, ang, float(u1 - u0), float(v1 - v0)


def comb(flake_pts, n=4, w=1.0, s=2.0, overhang=1.0, sides="one", layer=(11, 11, "LC"), tip_r=0.0, flip=False,
         avoid=(), shift_max=None):
    """沿 flake 長邊排 n 條 contact，每條都橫跨 flake（兩邊各超出 overhang），引線從一邊（sides="one"）
    或兩邊交錯（"two"）出去。avoid：要避開的髒東西（µm 多邊形）→ 整排沿長邊小幅移動，壓到最少個。
    → (陣列 list, 資訊 dict(angle, length, width, hits, shift, fit))"""
    ax = long_axis(flake_pts)
    if ax is None:
        return [], {"fit": False}
    c, ang, Lf, Wf = ax
    fp = geom.arr(flake_pts)
    t = math.radians(ang)
    u = np.array([math.cos(t), math.sin(t)])
    v = np.array([-math.sin(t), math.cos(t)])
    if flip:
        v = -v
    pv = (fp - c) @ v
    n = max(1, int(n))
    pitch = float(w) + float(s)
    span = (n - 1) * pitch + float(w)

    def build(shift):
        arrs = []
        ts = [(k - (n - 1) / 2) * pitch + shift for k in range(n)]
        groups = [list(range(n))] if sides != "two" else [list(range(0, n, 2)), list(range(1, n, 2))]
        for gi, ks in enumerate(groups):
            if not ks:
                continue
            tm = sum(ts[k] for k in ks) / len(ks)
            side_v = v if gi == 0 else -v
            base_off = (pv.min() if gi == 0 else -pv.max()) - float(overhang)   # 起點在對面那一邊外面
            cen = c + u * tm + side_v * base_off
            ang_a = math.degrees(math.atan2(side_v[1], side_v[0])) - 90.0        # 角度 0 = contact 往 +y 伸
            sp = (2 * pitch - float(w)) if sides == "two" else float(s)
            a = make_array(len(ks), w, sp, Wf + 2 * float(overhang), ang_a % 360.0, cen[0], cen[1], layer,
                           overhang=overhang, group="沿長邊")
            a["tip_r"] = float(tip_r)
            trim_to_flake(a, fp)
            arrs.append(a)
        return arrs

    def hits(arrs):
        if not avoid:
            return 0
        k = 0
        for a in arrs:
            for i in range(a["n"]):
                cp = contact_poly(a, i)
                cb = geom.bbox(cp)
                for q in avoid:
                    qb = geom.bbox(q)
                    if cb[0] > qb[2] or qb[0] > cb[2] or cb[1] > qb[3] or qb[1] > cb[3]:
                        continue
                    if geom.poly_dist(cp, q) <= 1e-9:
                        k += 1
                        break
        return k
    best = None
    lim = pitch / 2 if shift_max is None else float(shift_max)
    lim = max(0.0, min(lim, max(0.0, (Lf - span) / 2)))
    steps = [0.0]
    if avoid and lim > 0:
        k = 1
        while k * 0.25 <= lim + 1e-9:
            steps += [k * 0.25, -k * 0.25]
            k += 1
    for sh in steps:
        arrs = build(sh)
        h = hits(arrs)
        if best is None or h < best[0]:
            best = (h, sh, arrs)
        if h == 0:
            break
    h, sh, arrs = best
    return arrs, {"angle": ang, "length": Lf, "width": Wf, "hits": h, "shift": sh, "fit": span <= Lf + 1e-9}
