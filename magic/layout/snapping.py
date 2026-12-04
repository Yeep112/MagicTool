"""吸附（v0.39）：游標附近的頂點、邊的中點、兩條邊的交點、形狀的中心、邊上最近的點。不碰 Tk。

find(polys, x, y, tol) → (x, y, 種類) 或 None；種類 = vertex / mid / cross / center / edge：
點類（頂點、中點、交點、中心）挑最近的（一樣近照這個順序），都沒有才吸到邊上最近的點。polys：[(點的陣列, 封閉?, 要不要算中心)]，只看範圍在游標 tol 以內的。
"""
from __future__ import annotations

import numpy as np

KINDS = ("vertex", "mid", "cross", "center", "edge")
MARK = {"vertex": "頂點", "mid": "中點", "cross": "交點", "center": "中心", "edge": "邊上", "grid": "格點"}


def _near(p, x, y, tol):
    return (p[:, 0].min() - tol <= x <= p[:, 0].max() + tol) and (p[:, 1].min() - tol <= y <= p[:, 1].max() + tol)


def _edges(p, closed):
    if closed and len(p) >= 3:
        return p, np.roll(p, -1, axis=0)
    return p[:-1], p[1:]


def find(polys, x, y, tol, kinds=KINDS):
    q = np.array([x, y], float)
    tol2 = tol * tol
    cand = {k: [] for k in KINDS}
    segs = []
    for item in polys:
        pts, closed = item[0], item[1]
        center = item[2] if len(item) > 2 else False
        p = np.asarray(pts, float).reshape(-1, 2)
        if len(p) == 0 or not _near(p, x, y, tol):
            continue
        dd = ((p - q) ** 2).sum(axis=1)
        k = int(np.argmin(dd))
        if dd[k] <= tol2:
            cand["vertex"].append((float(dd[k]), p[k]))
        if len(p) < 2:
            continue
        a, b = _edges(p, closed)
        m = (a + b) / 2
        dm = ((m - q) ** 2).sum(axis=1)
        k = int(np.argmin(dm))
        if dm[k] <= tol2:
            cand["mid"].append((float(dm[k]), m[k]))
        ab = b - a
        L2 = (ab ** 2).sum(axis=1)
        L2[L2 < 1e-24] = 1e-24
        t = np.clip(((q - a) * ab).sum(axis=1) / L2, 0, 1)
        proj = a + ab * t[:, None]
        de = ((proj - q) ** 2).sum(axis=1)
        k = int(np.argmin(de))
        if de[k] <= tol2:
            cand["edge"].append((float(de[k]), proj[k]))
        near = de <= tol2 * 4
        for i in np.nonzero(near)[0]:
            segs.append((a[i], b[i]))
        if center and closed and len(p) >= 3:
            c = _centroid(p)
            dc = float(((c - q) ** 2).sum())
            if dc <= tol2:
                cand["center"].append((dc, c))
    if "cross" in kinds and len(segs) >= 2:
        for i in range(len(segs)):
            a1, b1 = segs[i]
            r = b1 - a1
            for j in range(i + 1, len(segs)):
                a2, b2 = segs[j]
                s = b2 - a2
                rxs = r[0] * s[1] - r[1] * s[0]
                if abs(rxs) < 1e-15:
                    continue
                w = a2 - a1
                t = (w[0] * s[1] - w[1] * s[0]) / rxs
                u = (w[0] * r[1] - w[1] * r[0]) / rxs
                if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9:
                    if min(t, 1 - t) < 1e-6 and min(u, 1 - u) < 1e-6:
                        continue                              # 兩條邊共用的頂點（已經算頂點了）
                    c = a1 + r * t
                    dc = float(((c - q) ** 2).sum())
                    if dc <= tol2:
                        cand["cross"].append((dc, c))
    # 點類（頂點、中點、交點、中心）：挑最近的（一樣近照 KINDS 的順序）；都沒有才吸到邊上
    best = None
    for k in kinds:
        if k == "edge" or not cand.get(k):
            continue
        d, p = min(cand[k], key=lambda v: v[0])
        if best is None or d < best[0] - 1e-18:
            best = (d, p, k)
    if best is None and "edge" in kinds and cand.get("edge"):
        d, p = min(cand["edge"], key=lambda v: v[0])
        best = (d, p, "edge")
    if best is None:
        return None
    return float(best[1][0]), float(best[1][1]), best[2]


def _centroid(p):
    x, y = p[:, 0], p[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    c = x * y1 - x1 * y
    a = c.sum() / 2
    if abs(a) < 1e-12:
        return p.mean(axis=0)
    return np.array([((x + x1) * c).sum() / (6 * a), ((y + y1) * c).sum() / (6 * a)])
