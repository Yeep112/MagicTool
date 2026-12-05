"""多邊形的編輯運算（v0.39）：Size（往外長 / 往內縮）、圓角、沿一條線切開、拆開、轉回路徑。不用外部套件、不碰 Tk。

‧ offset(polys, d)：每條邊往外（d > 0）或往內（d < 0）平移 |d|，轉角接成直角（miter，太尖的切平）或圓角；
  細到消失的地方會自動拿掉、長大後碰在一起的會合併（用「繞數」：只留被繞一圈以上的區域）。
‧ 有洞的多邊形（GDS 用一條細縫接到外圈的那種）先拆成外圈 + 洞，各自平移後再接回去。
‧ 座標單位 µm，結果對齊 1 nm。
"""
from __future__ import annotations

import math

import numpy as np

from . import boolean as B
from . import geom

ARC_N = 64          # 整圈幾段（圓角）


# ------------------------------------------------------------------ 拆成外圈 + 洞
def rings_of(poly):
    """一個多邊形（可能有細縫、可能在某個頂點自己碰到）→ [(外圈 逆時針, [洞 順時針…])]。"""
    p = geom.dedupe(np.asarray(poly, float).reshape(-1, 2))
    if len(p) >= 2 and np.allclose(p[0], p[-1]):
        p = p[:-1]
    if len(p) < 3:
        return []
    if geom.area(p) < 0:
        p = p[::-1]
    n = len(p)
    edges = [(p[i], p[(i + 1) % n]) for i in range(n)]
    keys = [(B._key(a), B._key(b)) for a, b in edges]
    cnt = {}
    for k in keys:
        cnt[k] = cnt.get(k, 0) + 1
    keep = []
    for (a, b), k in zip(edges, keys):
        rev = (k[1], k[0])
        if cnt.get(rev, 0) > 0 and cnt.get(k, 0) > 0:      # 細縫：一來一回的邊互相抵掉
            cnt[rev] -= 1
            cnt[k] -= 1
            continue
        keep.append((a, b))
    loops = _loops(keep)
    return B._nest([lp for lp in loops if abs(geom.area(lp)) > 1e-12])


def _loops(edges):
    """有方向的邊 → 環；在同一個頂點分岔時拆成好幾個環（不像 _chain 會把碰在一點的接在一起）。"""
    from collections import defaultdict
    outs = defaultdict(list)
    for k, (a, b) in enumerate(edges):
        outs[B._key(a)].append(k)
    used = [False] * len(edges)
    out = []
    for k0 in range(len(edges)):
        if used[k0]:
            continue
        path, keys = [], []
        k = k0
        while k is not None and not used[k]:
            used[k] = True
            a, b = edges[k]
            ka = B._key(a)
            if ka in keys:                                   # 回到走過的點：前面那一段自己成一個環
                j = keys.index(ka)
                out.append(np.asarray(path[j:], float))
                path, keys = path[:j], keys[:j]
            path.append(a)
            keys.append(ka)
            cand = [j for j in outs[B._key(b)] if not used[j]]
            if not cand:
                break
            din = b - a
            ang_in = math.atan2(din[1], din[0])

            def turn(j):
                v = edges[j][1] - edges[j][0]
                t = math.atan2(v[1], v[0]) - ang_in
                return (t + math.pi) % (2 * math.pi) - math.pi
            k = max(cand, key=turn) if len(cand) > 1 else cand[0]   # 碰在一點：轉最左邊的（每一塊自己繞一圈）
        if len(path) >= 3:
            out.append(np.asarray(path, float))
    return [B._simplify_collinear(geom.dedupe(lp)) for lp in out if len(lp) >= 3]


# ------------------------------------------------------------------ Size
def _raw_offset(ring, d, join, n_arc, miter_limit):
    """一個環（逆時針 = 外圈、順時針 = 洞）每條邊往右手邊平移 d（外圈往外、洞往洞裡），轉角接好 → 點的陣列。"""
    p = np.asarray(ring, float)
    n = len(p)
    out = []
    for i in range(n):
        a, v, b = p[i - 1], p[i], p[(i + 1) % n]
        e1, e2 = v - a, b - v
        l1, l2 = float(np.hypot(*e1)), float(np.hypot(*e2))
        if l1 < 1e-12 or l2 < 1e-12:
            continue
        u1, u2 = e1 / l1, e2 / l2
        n1, n2 = np.array([u1[1], -u1[0]]), np.array([u2[1], -u2[0]])
        q1, q2 = v + n1 * d, v + n2 * d                     # 兩條平移後的邊在這個頂點的端點
        cr = u1[0] * u2[1] - u1[1] * u2[0]
        dot = float(u1 @ u2)
        if abs(cr) < 1e-12 and dot > 0:                      # 一直線
            out.append(q1)
            continue
        opening = cr * d > 0 or (abs(cr) < 1e-12 and dot < 0)   # 平移後兩條邊分開了：要補轉角
        if not opening:                                      # 交叉：用兩條線的交點
            hit = B._seg_inter(q1, u1, q2, u2)
            out.append(q1 + u1 * hit[0] if hit is not None else q1)
            continue
        if join == "round":
            a0 = math.atan2(n1[1], n1[0])
            a1 = math.atan2(n2[1], n2[0])
            sweep = a1 - a0
            if d > 0:
                while sweep < 0:
                    sweep += 2 * math.pi
            else:
                a0, a1 = a0 + math.pi, a1 + math.pi
                sweep = a1 - a0
                while sweep > 0:
                    sweep -= 2 * math.pi
            m = max(2, int(math.ceil(abs(sweep) / (2 * math.pi) * n_arc)))
            r = abs(d)
            for t in np.linspace(0, 1, m + 1):
                ang = a0 + sweep * t
                out.append(v + r * np.array([math.cos(ang), math.sin(ang)]))
            continue
        hit = B._seg_inter(q1, u1, q2, u2)
        if hit is not None:
            mp = q1 + u1 * hit[0]
            if float(np.hypot(*(mp - v))) <= miter_limit * abs(d) + 1e-12:
                out.append(mp)
                continue
        # 太尖：切平（兩個點，各往前多走一點，不會比 miter_limit 更遠）
        ext = abs(d) * math.tan(min(math.acos(max(-1.0, min(1.0, dot))) / 4, math.pi / 4))
        out.append(q1 + u1 * ext)
        out.append(q2 - u2 * ext)
    return np.asarray(out, float)


def _winding(x, y, rings):
    w = 0
    for r in rings:
        n = len(r)
        for i in range(n):
            x1, y1 = r[i]
            x2, y2 = r[(i + 1) % n]
            if y1 <= y:
                if y2 > y and (x2 - x1) * (y - y1) - (x - x1) * (y2 - y1) > 0:
                    w += 1
            elif y2 <= y and (x2 - x1) * (y - y1) - (x - x1) * (y2 - y1) < 0:
                w -= 1
    return w


def _positive_region(raw):
    """自己交叉的環（可能好幾個）→ 被繞一圈以上的區域的外框（環的清單，逆時針外圈、順時針洞）。"""
    raw = [r for r in raw if len(r) >= 3]
    if not raw:
        return []
    segs = []
    for r in raw:
        segs += B._split(r, raw)
    span = max(max(np.ptp(r[:, 0]), np.ptp(r[:, 1])) for r in raw)
    eps = max(span * 1e-7, 1e-7)
    E = np.vstack([np.hstack([r, np.roll(r, -1, axis=0)]) for r in raw])     # 每條邊：x1 y1 x2 y2

    def wind(x, y):
        x1, y1, x2, y2 = E[:, 0], E[:, 1], E[:, 2], E[:, 3]
        c = (x2 - x1) * (y - y1) - (x - x1) * (y2 - y1)
        up = (y1 <= y) & (y2 > y) & (c > 0)
        dn = (y1 > y) & (y2 <= y) & (c < 0)
        return int(up.sum()) - int(dn.sum())
    keep = []
    for a, b in segs:
        dv = b - a
        L = float(np.hypot(*dv))
        if L < 1e-10:
            continue
        m = (a + b) / 2
        nl = np.array([-dv[1], dv[0]]) / L
        wl = wind(m[0] + nl[0] * eps, m[1] + nl[1] * eps)
        wr = wind(m[0] - nl[0] * eps, m[1] - nl[1] * eps)
        if wl > 0 >= wr:
            keep.append((a, b))
    return B._chain(keep)


def offset(polys, d, join="miter", n_arc=ARC_N, miter_limit=2.0):
    """多邊形的清單往外（d > 0）/ 往內（d < 0）長 |d| µm → [多邊形]（洞用細縫接回去）。

    join：miter = 直角（太尖的切平，最多 miter_limit × |d|）、round = 圓角。往外長時碰在一起的會合併。"""
    d = float(d)
    rings_in = []
    for p in polys:
        for outer, holes in rings_of(p):
            rings_in.append(outer)
            rings_in += [h if geom.area(h) < 0 else h[::-1] for h in holes]
    if not rings_in:
        return []
    if abs(d) < 1e-9:
        return B._to_polys([r for r in rings_in])
    raw = [_raw_offset(r, d, join, n_arc, miter_limit) for r in rings_in]
    res = _positive_region(raw)
    res = [r for r in res if abs(geom.area(r)) > 1e-9]
    return B._to_polys(res) if res else []


# ------------------------------------------------------------------ 圓角
def round_corners(poly, r_out, r_in=None, n_arc=ARC_N):
    """尖角變圓角：r_out = 凸角（往外凸的角）的半徑、r_in = 凹角的半徑（None = 和凸角一樣）。
    一條邊太短時半徑自動變小（最多用掉這條邊的一半）。→ [多邊形]（洞也會倒角）。"""
    r_in = r_out if r_in is None else r_in
    out = []
    for outer, holes in rings_of(poly):
        o = _fillet_ring(outer, r_out, r_in, n_arc)
        hs = [_fillet_ring(h[::-1], r_in, r_out, n_arc)[::-1] for h in holes]   # 洞：凸凹相反
        out.append(geom.snap(B.keyhole(o, hs) if hs else o))
    return out


def _fillet_ring(ring, r_out, r_in, n_arc):
    p = np.asarray(ring, float)
    if geom.area(p) < 0:
        p = p[::-1]
    n = len(p)
    lens = [float(np.hypot(*(p[(i + 1) % n] - p[i]))) for i in range(n)]
    out = []
    for i in range(n):
        a, v, b = p[i - 1], p[i], p[(i + 1) % n]
        e1, e2 = v - a, b - v
        l1, l2 = lens[i - 1], lens[i]
        if l1 < 1e-12 or l2 < 1e-12:
            continue
        u1, u2 = e1 / l1, e2 / l2
        cr = u1[0] * u2[1] - u1[1] * u2[0]
        if abs(cr) < 1e-9:
            out.append(v)
            continue
        r = float(r_out if cr > 0 else r_in)
        if r <= 0:
            out.append(v)
            continue
        alpha = math.acos(max(-1.0, min(1.0, float(-u1 @ u2))))      # 轉角的夾角
        t = r / math.tan(alpha / 2)
        tmax = 0.5 * min(l1, l2)
        if t > tmax:
            t = tmax
            r = t * math.tan(alpha / 2)
        p1, p2 = v - u1 * t, v + u2 * t
        bis = (-u1 + u2)
        bis = bis / float(np.hypot(*bis))
        c = v + bis * (r / math.sin(alpha / 2))
        a0 = math.atan2(p1[1] - c[1], p1[0] - c[0])
        a1 = math.atan2(p2[1] - c[1], p2[0] - c[0])
        sweep = a1 - a0
        if cr > 0:
            while sweep < 0:
                sweep += 2 * math.pi
        else:
            while sweep > 0:
                sweep -= 2 * math.pi
        m = max(2, int(math.ceil(abs(sweep) / (2 * math.pi) * n_arc)))
        for k in range(m + 1):
            ang = a0 + sweep * k / m
            out.append(c + r * np.array([math.cos(ang), math.sin(ang)]))
    return geom.dedupe(np.asarray(out, float))


# ------------------------------------------------------------------ 切開、拆開
def cut(poly, p1, p2):
    """沿 p1 → p2 這條線（往兩邊延長）切開 → [多邊形]（沒切到 = 原本的一個）。"""
    p = np.asarray(poly, float).reshape(-1, 2)
    a, b = np.asarray(p1, float), np.asarray(p2, float)
    dv = b - a
    L = float(np.hypot(*dv))
    if L < 1e-9:
        return [p]
    u = dv / L
    nrm = np.array([-u[1], u[0]])
    bb = geom.bbox(p)
    R = 2.0 * (math.hypot(bb[2] - bb[0], bb[3] - bb[1]) + float(np.hypot(*(a - p.mean(axis=0))))) + 1.0
    c = a
    left = np.array([c - u * R, c + u * R, c + u * R + nrm * R, c - u * R + nrm * R])
    right = np.array([c - u * R, c - u * R - nrm * R, c + u * R - nrm * R, c + u * R])
    out = B.intersect([p], [left]) + B.intersect([p], [right])
    out = [q for q in out if abs(geom.area(q)) > 1e-9]
    return out if len(out) >= 2 else [p]


def separate(poly):
    """一個多邊形裡其實是分開的好幾塊（在某個點碰到、合併後接在一起）→ 每一塊一個（洞照樣接回去）。"""
    groups = rings_of(poly)
    return [geom.snap(B.keyhole(o, hs) if hs else o) for o, hs in groups]


# ------------------------------------------------------------------ 轉回路徑
def is_rect(pts, tol_deg=0.05):
    """4 個點、四個角都是直角 → 矩形（和 gui/flake_shapes.is_rect 一樣，這裡不碰 Tk）。"""
    p = np.asarray(pts, float).reshape(-1, 2)
    if len(p) != 4:
        return False
    for i in range(4):
        u, v = p[i - 1] - p[i], p[(i + 1) % 4] - p[i]
        nu, nv = float(np.hypot(*u)), float(np.hypot(*v))
        if nu < 1e-9 or nv < 1e-9:
            return False
        if abs(math.degrees(math.acos(max(-1.0, min(1.0, float(u @ v) / (nu * nv))))) - 90.0) > tol_deg:
            return False
    return True


def rect_params(pts):
    p = np.asarray(pts, float).reshape(-1, 2)
    c = p.mean(axis=0)
    e0, e1 = p[1] - p[0], p[2] - p[1]
    ang = (math.degrees(math.atan2(e0[1], e0[0])) + 180.0) % 360.0 - 180.0
    return float(c[0]), float(c[1]), float(np.hypot(*e0)), float(np.hypot(*e1)), ang


PATH_ENDS = {"flat": "平頭（到端點為止）", "square": "方頭（多出半個寬度）", "round": "圓頭", "ext": "自己設延伸"}


def fillet_line(pts, r, n=8):
    """折線的每個轉角換成半徑 r 的圓弧（v0.43 路徑轉角圓角）。"""
    p = geom.dedupe(np.asarray(pts, float).reshape(-1, 2))
    if len(p) < 3 or r <= 0:
        return p
    out = [p[0]]
    for i in range(1, len(p) - 1):
        a, b, c = p[i - 1], p[i], p[i + 1]
        u, v = a - b, c - b
        lu, lv = float(np.hypot(*u)), float(np.hypot(*v))
        if lu < 1e-12 or lv < 1e-12:
            continue
        u, v = u / lu, v / lv
        cosang = float(np.clip(np.dot(u, v), -1, 1))
        ang = math.acos(cosang)
        if ang < 1e-3 or abs(ang - math.pi) < 1e-3:
            out.append(b)
            continue
        t = r / math.tan(ang / 2)
        t = min(t, lu * 0.49, lv * 0.49)
        rr = t * math.tan(ang / 2)
        p1, p2 = b + u * t, b + v * t
        bis = (u + v) / np.hypot(*(u + v))
        o = b + bis * (rr / math.sin(ang / 2))
        a1, a2 = math.atan2(*(p1 - o)[::-1]), math.atan2(*(p2 - o)[::-1])
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        for k in range(n + 1):
            tt = a1 + da * k / n
            out.append(o + rr * np.array([math.cos(tt), math.sin(tt)]))
    out.append(p[-1])
    return np.asarray(out, float)


def path_shape(path, n_arc=32):
    """存在設計檔裡的路徑 → 多邊形（v0.43：w2 = 終點寬度（錐形，照長度線性變寬）、r = 轉角圓角）。"""
    pts = np.asarray(path["pts"], float)
    if float(path.get("r") or 0) > 0:
        pts = fillet_line(pts, float(path["r"]))
    w, w2 = float(path["w"]), path.get("w2")
    if w2 is None or abs(float(w2) - w) < 1e-12:
        return path_polygon(pts, w, path.get("ends", "flat"), path.get("ext"), n_arc)
    p = geom.dedupe(pts.reshape(-1, 2))
    if len(p) < 2:
        return np.zeros((0, 2))
    s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    ws = w + (float(w2) - w) * s / max(s[-1], 1e-12)
    return geom.offset_polyline(p, list(np.maximum(ws, 1e-4)))


def path_polygon(pts, w, ends="flat", ext=None, n_arc=32):
    """路徑（中心線 + 寬度，像 KLayout 的 Path）→ 封閉多邊形（轉角斜接）。
    v0.41：ends = flat（到端點為止）/ square（頭尾各多出 w/2）/ round（半圓）/ ext（頭尾各延伸 ext = (起點, 終點) µm）。"""
    p = geom.dedupe(np.asarray(pts, float).reshape(-1, 2))
    w = float(w)
    if len(p) < 2 or w <= 0:
        return np.zeros((0, 2))
    if ends in ("square", "ext"):
        b, e = (w / 2, w / 2) if ends == "square" else (float((ext or (0, 0))[0]), float((ext or (0, 0))[1]))
        p = p.copy()
        d0, d1 = p[0] - p[1], p[-1] - p[-2]
        l0, l1 = float(np.hypot(*d0)), float(np.hypot(*d1))
        if l0 > 1e-12 and abs(b) > 0:
            p[0] = p[0] + d0 / l0 * b
        if l1 > 1e-12 and abs(e) > 0:
            p[-1] = p[-1] + d1 / l1 * e
    poly = geom.offset_polyline(p, [w] * len(p))
    if ends != "round" or len(poly) < 3:
        return poly
    from . import boolean as B
    t = np.linspace(0, 2 * np.pi, n_arc, endpoint=False)
    circ = np.c_[np.cos(t), np.sin(t)] * (w / 2)
    u = B.fast_union([np.asarray(poly, float), circ + p[0], circ + p[-1]])
    if not u:
        return poly
    return max(u, key=lambda q: abs(geom.area(q)))


def path_of(path):
    """存在設計檔裡的路徑 {"pts", "w", "ends", "ext", "w2", "r"} → 多邊形。"""
    return path_shape(path)


def to_path(poly, tol=None):
    """長條形的多邊形 → (中心線 [(x, y)…], 寬度)；看不出是路徑 → None。
    支援：矩形（沿長邊）、路徑畫出來的多邊形（左右兩邊的點一對一對、寬度一樣）。"""
    p = geom.dedupe(np.asarray(poly, float).reshape(-1, 2))
    if len(p) >= 2 and np.allclose(p[0], p[-1]):
        p = p[:-1]
    n = len(p)
    if n < 4 or n % 2:
        return None
    bb = geom.bbox(p)
    tol = tol if tol is not None else max(1e-3, 1e-3 * max(bb[2] - bb[0], bb[3] - bb[1]))
    if n == 4 and is_rect(p):
        cx, cy, w, h, ang = rect_params(p)
        if h > w:
            w, h, ang = h, w, ang + 90.0
        t = math.radians(ang)
        u = np.array([math.cos(t), math.sin(t)]) * w / 2
        return [(cx - u[0], cy - u[1]), (cx + u[0], cy + u[1])], h
    half = n // 2
    best = None
    for s in range(n):
        q = np.roll(p, -s, axis=0)
        left, right = q[:half], q[half:][::-1]
        widths = np.hypot(*(left - right).T)
        if widths.min() < 1e-9 or abs(widths[0] - widths[-1]) > max(tol, 0.02 * widths[0]):
            continue                                         # 頭尾的寬度要一樣（轉角斜接的地方會比較寬）
        cl = (left + right) / 2
        w = float((widths[0] + widths[-1]) / 2)
        rebuilt = path_polygon(cl, w)
        if len(rebuilt) != n:
            continue
        err = max(float(np.min(np.hypot(*(rebuilt - v).T))) for v in p)
        if err <= max(tol, 0.01 * w) and (best is None or err < best[0]):
            best = (err, [tuple(map(float, c)) for c in cl], w)
    return None if best is None else (best[1], best[2])
