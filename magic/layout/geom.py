"""多邊形的小工具（不用 shapely）：面積、重心、點在不在裡面、線段交點、距離、簡化、旋轉平移。

多邊形 = [(x, y), ...]（不重複第一點）；numpy 陣列也可以。
"""
from __future__ import annotations

import math

import numpy as np


def arr(pts):
    a = np.asarray(pts, dtype=float).reshape(-1, 2)
    if len(a) > 1:
        # 頭尾同一點（封閉寫法）→ 拿掉最後一點。和 np.allclose(a[0], a[-1]) 一樣的判斷，但快很多（重畫時每個形狀都會叫）
        x0, y0 = float(a[0, 0]), float(a[0, 1])
        x1, y1 = float(a[-1, 0]), float(a[-1, 1])
        if abs(x0 - x1) <= 1e-8 + 1e-5 * abs(x1) and abs(y0 - y1) <= 1e-8 + 1e-5 * abs(y1):
            a = a[:-1]
    return a


def area(pts):
    """有號面積（逆時針為正）。"""
    a = arr(pts)
    if len(a) < 3:
        return 0.0
    x, y = a[:, 0], a[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def centroid(pts):
    a = arr(pts)
    if len(a) == 0:
        return (0.0, 0.0)
    A = area(a)
    if abs(A) < 1e-12:
        m = a.mean(axis=0)
        return (float(m[0]), float(m[1]))
    x, y = a[:, 0], a[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    c = x * y1 - x1 * y
    return (float(((x + x1) * c).sum() / (6 * A)), float(((y + y1) * c).sum() / (6 * A)))


def bbox(pts):
    a = np.asarray(pts, dtype=float).reshape(-1, 2)      # 頭尾重複的點不影響範圍：不用先 arr()
    mn, mx = a.min(axis=0), a.max(axis=0)
    return (float(mn[0]), float(mn[1]), float(mx[0]), float(mx[1]))


def bbox_union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def ccw(pts):
    a = arr(pts)
    return a if area(a) >= 0 else a[::-1].copy()


def inside(pts, x, y):
    """點（或一堆點）在多邊形裡面嗎（射線法）。x, y 可以是陣列。"""
    a = arr(pts)
    xs = np.asarray(x, dtype=float)
    ys = np.asarray(y, dtype=float)
    res = np.zeros(np.broadcast(xs, ys).shape, dtype=bool)
    n = len(a)
    if n < 3:
        return res
    j = n - 1
    for i in range(n):
        xi, yi = a[i]
        xj, yj = a[j]
        cond = (yi > ys) != (yj > ys)
        with np.errstate(divide="ignore", invalid="ignore"):
            xc = (xj - xi) * (ys - yi) / (yj - yi) + xi
        res ^= cond & (xs < xc)
        j = i
    return res


def seg_point_dist(p, a, b):
    p, a, b = np.asarray(p, float), np.asarray(a, float), np.asarray(b, float)
    ab = b - a
    L = float(ab @ ab)
    t = 0.0 if L < 1e-18 else min(1.0, max(0.0, float((p - a) @ ab) / L))
    return float(np.linalg.norm(p - (a + t * ab)))


def points_to_segments(P, A, B):
    """每個點到一堆線段的最短距離（向量化）。P: (n,2)，A、B: (m,2) → (n,)"""
    P = np.asarray(P, float).reshape(-1, 2)
    A = np.asarray(A, float).reshape(-1, 2)
    B = np.asarray(B, float).reshape(-1, 2)
    if len(P) == 0 or len(A) == 0:
        return np.full(len(P), np.inf)
    AB = B - A
    L = (AB ** 2).sum(axis=1)
    L[L < 1e-18] = 1e-18
    AP = P[:, None, :] - A[None, :, :]
    t = np.clip((AP * AB[None]).sum(axis=2) / L[None], 0, 1)
    C = A[None] + t[..., None] * AB[None]
    return np.sqrt(((P[:, None, :] - C) ** 2).sum(axis=2)).min(axis=1)


def _edges(a):
    return a, np.roll(a, -1, axis=0)


def segments_intersect(p1, p2, p3, p4):
    d1 = _cross(p3, p4, p1)
    d2 = _cross(p3, p4, p2)
    d3 = _cross(p1, p2, p3)
    d4 = _cross(p1, p2, p4)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def poly_dist(P, Q):
    """兩個多邊形的最短距離（重疊 → 0）。"""
    a, b = arr(P), arr(Q)
    if len(a) == 0 or len(b) == 0:
        return math.inf
    if inside(b, a[:1, 0], a[:1, 1]).any() or inside(a, b[:1, 0], b[:1, 1]).any():
        return 0.0
    A0, A1 = _edges(a)
    B0, B1 = _edges(b)
    # 邊有交叉 → 0
    if _any_cross(A0, A1, B0, B1):
        return 0.0
    return float(min(points_to_segments(a, B0, B1).min(), points_to_segments(b, A0, A1).min()))


def _any_cross(A0, A1, B0, B1):
    if len(A0) * len(B0) > 4_000_000:          # 太大就分段算
        step = max(1, 4_000_000 // max(1, len(B0)))
        return any(_any_cross(A0[i:i + step], A1[i:i + step], B0, B1) for i in range(0, len(A0), step))
    def cr(a, b, c):
        return (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0])
    a0, a1 = A0[:, None, :], A1[:, None, :]
    b0, b1 = B0[None, :, :], B1[None, :, :]
    d1, d2 = cr(b0, b1, a0), cr(b0, b1, a1)
    d3, d4 = cr(a0, a1, b0), cr(a0, a1, b1)
    return bool(np.any(((d1 > 0) != (d2 > 0)) & ((d3 > 0) != (d4 > 0))))


def ray_hit(pts, origin, direction):
    """從 origin 沿 direction 打出去，碰到多邊形邊界的距離（由近到遠）。"""
    a = arr(pts)
    o = np.asarray(origin, float)
    d = np.asarray(direction, float)
    d = d / (np.linalg.norm(d) or 1.0)
    A0, A1 = _edges(a)
    e = A1 - A0
    den = d[0] * e[:, 1] - d[1] * e[:, 0]
    ok = np.abs(den) > 1e-15
    w = A0 - o
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / den
        u = (w[:, 0] * d[1] - w[:, 1] * d[0]) / den
    hit = ok & (t >= -1e-9) & (u >= -1e-12) & (u <= 1 + 1e-12)
    return sorted(float(x) for x in t[hit])


def rotate(pts, deg, center=(0.0, 0.0)):
    a = arr(pts)
    th = math.radians(deg)
    c, s = math.cos(th), math.sin(th)
    cx, cy = center
    x, y = a[:, 0] - cx, a[:, 1] - cy
    return np.c_[cx + c * x - s * y, cy + s * x + c * y]


def translate(pts, dx, dy):
    return arr(pts) + np.array([dx, dy], float)


def simplify(pts, tol):
    """Ramer–Douglas–Peucker（封閉多邊形）。"""
    a = arr(pts)
    if len(a) <= 4 or tol <= 0:
        return a
    # 從最遠的兩點切成兩半，各自簡化
    i0 = 0
    d = np.linalg.norm(a - a[i0], axis=1)
    i1 = int(np.argmax(d))
    part1 = _rdp(a[i0:i1 + 1], tol)
    part2 = _rdp(np.vstack([a[i1:], a[:1]]), tol)
    out = np.vstack([part1[:-1], part2[:-1]])
    return out if len(out) >= 3 else a


def _rdp(a, tol):
    if len(a) <= 2:
        return a
    keep = np.zeros(len(a), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(a) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        seg = a[[i, j]]
        d = points_to_segments(a[i + 1:j], seg[:1], seg[1:])
        k = int(np.argmax(d))
        if d[k] > tol:
            m = i + 1 + k
            keep[m] = True
            stack.append((i, m))
            stack.append((m, j))
    return a[keep]


def rect(cx, cy, w, h, deg=0.0):
    p = np.array([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)])
    return rotate(p, deg) + np.array([cx, cy])


def snap(v, grid=0.001):
    """對齊到 1 nm（µm 的小數第三位），避免浮點數尾巴。"""
    return np.round(np.asarray(v, float) / grid) * grid


def offset_polyline(pts, widths, miter_limit=3.0):
    """把中心線（開放折線）依每一點的寬度變成多邊形（斜接）。widths：每一點的寬度。"""
    p = np.asarray(pts, float)
    w = np.asarray(widths, float)
    n = len(p)
    if n < 2:
        return np.zeros((0, 2))
    left, right = [], []
    seg = np.diff(p, axis=0)
    L = np.linalg.norm(seg, axis=1)
    L[L < 1e-12] = 1e-12
    t = seg / L[:, None]
    nrm = np.c_[-t[:, 1], t[:, 0]]
    for i in range(n):
        h = w[i] / 2
        if i == 0:
            m = nrm[0]
            k = 1.0
        elif i == n - 1:
            m = nrm[-1]
            k = 1.0
        else:
            m = nrm[i - 1] + nrm[i]
            ml = np.linalg.norm(m)
            if ml < 1e-9:
                m = nrm[i]
                k = 1.0
            else:
                m = m / ml
                cosh = float(m @ nrm[i])
                k = min(1.0 / max(cosh, 1e-6), miter_limit)
        left.append(p[i] + m * h * k)
        right.append(p[i] - m * h * k)
    return np.vstack([left, right[::-1]])


def path_length(pts):
    p = np.asarray(pts, float)
    if len(p) < 2:
        return 0.0
    return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())


def turn_angles(pts):
    """折線每個轉角的角度（度，0 = 直走）。"""
    p = np.asarray(pts, float)
    if len(p) < 3:
        return []
    v = np.diff(p, axis=0)
    L = np.linalg.norm(v, axis=1)
    out = []
    for i in range(len(v) - 1):
        if L[i] < 1e-9 or L[i + 1] < 1e-9:
            continue
        c = float(np.clip(v[i] @ v[i + 1] / L[i] / L[i + 1], -1, 1))
        out.append(math.degrees(math.acos(c)))
    return out


def dedupe(pts, eps=1e-6):
    a = arr(pts)
    if len(a) == 0:
        return a
    keep = [0]
    for i in range(1, len(a)):
        if np.linalg.norm(a[i] - a[keep[-1]]) > eps:
            keep.append(i)
    a = a[keep]
    if len(a) > 1 and np.linalg.norm(a[0] - a[-1]) <= eps:
        a = a[:-1]
    return a


def nearest_vertex(pts, x, y):
    a = arr(pts)
    d = np.hypot(a[:, 0] - x, a[:, 1] - y)
    i = int(np.argmin(d))
    return i, float(d[i])


def fillet(pts, r, n=6):
    """v0.49：折線的每個轉角換成半徑 r 的圓弧（頭尾兩點不動）；r 會被限制在相鄰兩段一半的長度以內。"""
    a = arr(pts)
    if r is None or r <= 0 or len(a) < 3:
        return a
    out = [a[0]]
    for i in range(1, len(a) - 1):
        p0, p1, p2 = a[i - 1], a[i], a[i + 1]
        v1, v2 = p0 - p1, p2 - p1
        L1, L2 = float(np.hypot(*v1)), float(np.hypot(*v2))
        if L1 < 1e-9 or L2 < 1e-9:
            continue
        u1, u2 = v1 / L1, v2 / L2
        c = float(np.clip(u1 @ u2, -1.0, 1.0))
        theta = math.acos(c)                         # 兩段之間的夾角（180° = 直線）
        if theta > math.pi - 1e-3:
            out.append(p1)
            continue
        t = r / math.tan(theta / 2)                  # 切點離轉角多遠
        t = min(t, L1 / 2, L2 / 2)
        rr = t * math.tan(theta / 2)
        a1, a2 = p1 + u1 * t, p1 + u2 * t
        bis = u1 + u2
        bis = bis / (np.hypot(*bis) or 1.0)
        cen = p1 + bis * (rr / math.sin(theta / 2))
        s1, s2 = a1 - cen, a2 - cen
        ang1, ang2 = math.atan2(s1[1], s1[0]), math.atan2(s2[1], s2[0])
        d = (ang2 - ang1 + math.pi) % (2 * math.pi) - math.pi
        for k in range(n + 1):
            ang = ang1 + d * k / n
            out.append(cen + rr * np.array([math.cos(ang), math.sin(ang)]))
    out.append(a[-1])
    return dedupe(np.array(out), 1e-7)
