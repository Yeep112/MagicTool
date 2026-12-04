"""多邊形的布林運算（合併 / 相減 / 取交集），不用外部套件（v0.38）。

做法：兩邊的邊在交點切開 → 每一段看中點在不在對方裡面（在邊上的看方向）→ 留下要的那些段 → 接成封閉的環。
有洞的結果（例如回字形）用一條切線把洞接到外圈（GDS / DXF 的多邊形不能有洞，KLayout、AutoCAD 也是這樣存）。
座標單位 µm，對齊 1 nm（geom.snap）。只處理不自己交叉的多邊形（畫的、描的都是）。不碰 Tk。
"""
from __future__ import annotations

import math

import numpy as np

from . import geom

EPS = 1e-7


def _ring(p):
    p = geom.dedupe(np.asarray(p, float).reshape(-1, 2))
    if len(p) >= 2 and np.allclose(p[0], p[-1]):
        p = p[:-1]
    if len(p) < 3 or abs(geom.area(p)) < 1e-12:
        return None
    return p if geom.area(p) > 0 else p[::-1]             # 一律逆時針


def _key(q):
    return (round(float(q[0]) * 1e5), round(float(q[1]) * 1e5))       # 0.01 nm


def _seg_inter(p, r, q, s):
    """線段 p→p+r 和 q→q+s 的交點參數（t, u）；平行回 None。"""
    rxs = r[0] * s[1] - r[1] * s[0]
    if abs(rxs) < 1e-15:
        return None
    qp = q - p
    t = (qp[0] * s[1] - qp[1] * s[0]) / rxs
    u = (qp[0] * r[1] - qp[1] * r[0]) / rxs
    return t, u


def _split(ring, others):
    """ring 的每條邊在和 others（環的清單）的交點、共線重疊的端點切開 → [(a, b)]。"""
    out = []
    n = len(ring)
    oth = [(o[k], o[(k + 1) % len(o)]) for o in others for k in range(len(o))]
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        r = b - a
        L2 = float(r @ r)
        ts = {0.0, 1.0}
        bb = (min(a[0], b[0]) - EPS, min(a[1], b[1]) - EPS, max(a[0], b[0]) + EPS, max(a[1], b[1]) + EPS)
        for c, d in oth:
            if max(c[0], d[0]) < bb[0] or min(c[0], d[0]) > bb[2] or max(c[1], d[1]) < bb[1] or min(c[1], d[1]) > bb[3]:
                continue
            s = d - c
            hit = _seg_inter(a, r, c, s)
            if hit is not None:
                t, u = hit
                if -EPS <= t <= 1 + EPS and -EPS <= u <= 1 + EPS:
                    ts.add(min(1.0, max(0.0, t)))
            else:                                          # 平行：共線的話，對方的端點落在這條邊上 → 切開
                for e in (c, d):
                    w = e - a
                    if abs(r[0] * w[1] - r[1] * w[0]) < 1e-9 * max(1.0, math.sqrt(L2)):
                        t = float(w @ r) / L2 if L2 > 0 else 0.0
                        if 0 < t < 1:
                            ts.add(t)
        ts = sorted(ts)
        pts = [a + t * r for t in ts]
        for k in range(len(pts) - 1):
            if np.hypot(*(pts[k + 1] - pts[k])) > 1e-9:
                out.append((pts[k], pts[k + 1]))
    return out


def _inside_any(x, y, rings):
    return sum(1 for r in rings if geom.inside(r, x, y)) % 2 == 1


def _on_edge(m, rings, tol=1e-7):
    """中點在不在 rings 的某條邊上 → 那條邊的方向（單位向量）或 None。"""
    for r in rings:
        n = len(r)
        for k in range(n):
            c, d = r[k], r[(k + 1) % n]
            s = d - c
            L = float(np.hypot(*s))
            if L < 1e-12:
                continue
            w = m - c
            if abs(s[0] * w[1] - s[1] * w[0]) / L < tol:
                t = float(w @ s) / (L * L)
                if -1e-9 <= t <= 1 + 1e-9:
                    return s / L
    return None


def _classify(segs, rings):
    """每一段 → ("in" / "out" / "same" / "opp", a, b)：在對方裡面、外面、在對方的邊上（同方向 / 反方向）。"""
    out = []
    for a, b in segs:
        m = (a + b) / 2
        e = _on_edge(m, rings)
        if e is not None:
            d = (b - a) / max(float(np.hypot(*(b - a))), 1e-15)
            out.append(("same" if float(d @ e) > 0 else "opp", a, b))
        else:
            out.append(("in" if _inside_any(m[0], m[1], rings) else "out", a, b))
    return out


def _chain(edges):
    """有方向的邊 → 封閉的環（接起來；同一個點有好幾條出去的時候，挑轉得最右邊的那條，結果不會交叉）。"""
    from collections import defaultdict
    outs = defaultdict(list)
    for k, (a, b) in enumerate(edges):
        outs[_key(a)].append(k)
    used = [False] * len(edges)
    rings = []
    for k0 in range(len(edges)):
        if used[k0]:
            continue
        ring = []
        k = k0
        while k is not None and not used[k]:
            used[k] = True
            a, b = edges[k]
            ring.append(a)
            cand = [j for j in outs[_key(b)] if not used[j]]
            if not cand:
                k = None
                break
            if len(cand) == 1:
                k = cand[0]
            else:                                          # 好幾條：轉最右（順時針最多）那條
                din = (b - a)
                ang_in = math.atan2(din[1], din[0])

                def turn(j):
                    v = edges[j][1] - edges[j][0]
                    t = math.atan2(v[1], v[0]) - ang_in
                    return (t + math.pi) % (2 * math.pi) - math.pi
                k = min(cand, key=turn)
        r = _ring(ring)
        if r is not None or (ring and len(ring) >= 3):
            rr = geom.dedupe(np.asarray(ring, float))
            rr = _simplify_collinear(rr)
            if len(rr) >= 3 and abs(geom.area(rr)) > 1e-12:
                rings.append(rr)
    return rings


def _simplify_collinear(p):
    """拿掉在一直線上的中間點（切開時多出來的）。"""
    p = list(p)
    changed = True
    while changed and len(p) > 3:
        changed = False
        for i in range(len(p)):
            a, b, c = np.asarray(p[i - 1]), np.asarray(p[i]), np.asarray(p[(i + 1) % len(p)])
            u, v = b - a, c - b
            if abs(u[0] * v[1] - u[1] * v[0]) < 1e-10 * max(1.0, float(np.hypot(*u)) * float(np.hypot(*v))) and float(u @ v) > 0:
                del p[i]
                changed = True
                break
    return np.asarray(p, float)


def _op(A, B, mode):
    """A、B：環的清單（各自已經合併好、不重疊）。mode：union / inter / diff（A − B）。"""
    sa, sb = _split_all(A, B), _split_all(B, A)
    ca, cb = _classify(sa, B), _classify(sb, A)
    edges = []
    if mode == "union":
        edges += [(a, b) for c, a, b in ca if c in ("out", "same")]
        edges += [(a, b) for c, a, b in cb if c == "out"]
    elif mode == "inter":
        edges += [(a, b) for c, a, b in ca if c in ("in", "same")]
        edges += [(a, b) for c, a, b in cb if c == "in"]
    else:
        edges += [(a, b) for c, a, b in ca if c in ("out", "opp")]
        edges += [(b, a) for c, a, b in cb if c == "in"]
    return _chain(edges)


def _split_all(A, B):
    out = []
    for r in A:
        out += _split(r, B)
    return out


def _nest(rings):
    """環 → [(外圈, [洞…])]：逆時針的是外圈、順時針的是洞（放進包住它的最小外圈）。"""
    outer = [r for r in rings if geom.area(r) > 0]
    holes = [r for r in rings if geom.area(r) < 0]
    groups = [(o, []) for o in outer]
    for h in holes:
        x, y = h[0]
        best = None
        for gi, (o, _) in enumerate(groups):
            if geom.inside(o, float(x), float(y)) or _on_edge(np.asarray(h[0], float), [o]) is not None:
                a = abs(geom.area(o))
                if best is None or a < best[0]:
                    best = (a, gi)
        if best is not None:
            groups[best[1]][1].append(h)
    return groups


def keyhole(outer, holes):
    """有洞的多邊形 → 一個沒有洞的多邊形（從洞最右邊的點切一刀接到外圈）。"""
    p = [tuple(q) for q in outer]
    for h in sorted(holes, key=lambda r: -float(np.max(r[:, 0]))):
        h = [tuple(q) for q in h]
        i = int(np.argmax([q[0] for q in h]))
        hx, hy = h[i]
        # 外圈上往右看、最近的頂點（直接連過去；外圈逆時針、洞順時針）
        cand = sorted(range(len(p)), key=lambda j: (p[j][0] < hx - 1e-12, math.hypot(p[j][0] - hx, p[j][1] - hy)))
        j = next((j for j in cand if not _cross_any((hx, hy), p[j], p, h)), cand[0])
        hole_seq = h[i:] + h[:i] + [h[i]]
        p = p[:j + 1] + hole_seq + p[j:]
    return np.asarray(p, float)


def _cross_any(a, b, outer, hole):
    a, b = np.asarray(a, float), np.asarray(b, float)
    for ring in (outer, hole):
        n = len(ring)
        for k in range(n):
            c, d = np.asarray(ring[k], float), np.asarray(ring[(k + 1) % n], float)
            if np.allclose(c, b) or np.allclose(d, b) or np.allclose(c, a) or np.allclose(d, a):
                continue
            hit = _seg_inter(a, b - a, c, d - c)
            if hit is not None and 1e-9 < hit[0] < 1 - 1e-9 and 1e-9 < hit[1] < 1 - 1e-9:
                return True
    return False


def _to_polys(rings):
    out = []
    for o, hs in _nest(rings):
        poly = keyhole(o, hs) if hs else o
        out.append(geom.snap(poly))
    return out


def _prep(polys):
    rs = [_ring(p) for p in polys]
    return [r for r in rs if r is not None]


def union(polys):
    """全部合併 → [多邊形]（分開的還是分開；中間圍出來的洞用切線接）。"""
    rings = _prep(polys)
    if not rings:
        return []
    acc = [rings[0]]
    for r in rings[1:]:
        acc = _op(acc, [r], "union")
    return _to_polys(acc)


def intersect(a_polys, b_polys):
    """A ∩ B（A、B 各自先合併）→ [多邊形]。"""
    A, B = _merged(a_polys), _merged(b_polys)
    if not A or not B:
        return []
    return _to_polys(_op(A, B, "inter"))


def subtract(a_polys, b_polys):
    """A − B（A、B 各自先合併）→ [多邊形]（挖出來的洞用切線接到外圈）。"""
    A, B = _merged(a_polys), _merged(b_polys)
    if not A:
        return []
    if not B:
        return _to_polys(A)
    return _to_polys(_op(A, B, "diff"))


def _merged(polys):
    rings = _prep(polys)
    if not rings:
        return []
    acc = [rings[0]]
    for r in rings[1:]:
        acc = _op(acc, [r], "union")
    return acc


def area(polys):
    return float(sum(abs(geom.area(p)) for p in polys))


# ------------------------------------------------------------------ v0.39：整層運算（很多形狀時先依範圍分組，快很多）
def _bb(p, tol=1e-9):
    a = np.asarray(p, float)
    return (float(a[:, 0].min()) - tol, float(a[:, 1].min()) - tol, float(a[:, 0].max()) + tol, float(a[:, 1].max()) + tol)


def _overlap(a, b):
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def clusters(polys):
    """範圍有重疊（連鎖）的分成一組 → [[第幾個…]]。依 x 排序掃過去，幾千個也很快。"""
    bbs = [_bb(p) for p in polys]
    order = sorted(range(len(polys)), key=lambda i: bbs[i][0])
    parent = list(range(len(polys)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    active = []
    for i in order:
        x0 = bbs[i][0]
        active = [j for j in active if bbs[j][2] >= x0]
        for j in active:
            if _overlap(bbs[i], bbs[j]):
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[ri] = rj
        active.append(i)
    groups = {}
    for i in range(len(polys)):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def fast_union(polys, progress=None):
    """union，但只把範圍重疊的放在一起算（分開的直接留著）。progress(做了幾組, 全部幾組)。"""
    polys = [p for p in polys if _ring(p) is not None]
    out = []
    groups = clusters(polys)
    for k, g in enumerate(groups):
        if len(g) == 1:
            out.append(geom.snap(_ring(polys[g[0]])))
        else:
            out += union([polys[i] for i in g])
        if progress is not None:
            progress(k + 1, len(groups))
    return out


def _pairwise(A, B, fn):
    out = []
    bbs = [_bb(b) for b in B]
    for a in A:
        ba = _bb(a)
        near = [B[j] for j, bb in enumerate(bbs) if _overlap(ba, bb)]
        out += fn(a, near)
    return out


def layer_op(A, B, op, progress=None):
    """整層對整層：op = or（合併）/ and（取交集）/ not（A − B）/ xor（只留不重疊的）。→ [多邊形]。"""
    mA = fast_union(A) if A else []
    if op == "or":
        return fast_union(list(mA) + list(B), progress)
    mB = fast_union(B) if B else []
    if op == "and":
        return _pairwise(mA, mB, lambda a, near: intersect([a], near) if near else [])
    if op == "not":
        return _pairwise(mA, mB, lambda a, near: subtract([a], near) if near else [geom.snap(a)])
    if op == "xor":
        d1 = _pairwise(mA, mB, lambda a, near: subtract([a], near) if near else [geom.snap(a)])
        d2 = _pairwise(mB, mA, lambda b, near: subtract([b], near) if near else [geom.snap(b)])
        return d1 + d2
    raise ValueError(op)
