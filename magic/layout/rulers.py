"""尺規（量距離留在畫面上的那些）：形狀、量到的值、文字 —— 純計算，不碰 Tk（v0.53）。

種類照 KLayout 的尺規選單（名稱、點法都一樣）：
  line     尺（Ruler）         點兩點
  poly     多段尺（Multi-ruler） 一直點，雙擊 / Enter 結束；每一段都標長度，最後寫總長
  cross    十字（Cross）        點一下：十字線 + 座標
  gap      自動量（Measure）     點一下：游標在形狀裡 = 量寬度，在兩個形狀中間 = 量間距
  edge     量邊長（Measure edge） 點一條邊：整條邊的長度
  angle    角度（Angle）         點三點：邊 1 的端點、頂點、邊 2 的端點
  radius   半徑（Radius）        點圓弧上的三點：畫出那段圓弧，標半徑
  ellipse  橢圓（Ellipse）       點兩點（外框的對角）：畫橢圓，標長軸、短軸
  box      方框（Box）           點兩點（對角）：標寬、高、面積

資料：舊的尺 = [[x1, y1], [x2, y2]]；其他 = {"kind": 種類, "pts": [[x, y], …]}（存點擊的點，其他都算出來）。
"量邊長"、"自動量" 存成一般的尺（兩點），所以舊版也看得懂。
"""
from __future__ import annotations

import math

import numpy as np

KINDS = (("line", "尺"), ("poly", "多段尺"), ("cross", "十字"), ("gap", "自動量"), ("edge", "量邊長"),
         ("angle", "角度"), ("radius", "半徑"), ("ellipse", "橢圓"), ("box", "方框"))
NAMES = dict(KINDS)
# 點幾下就完成（poly：雙擊 / Enter；gap / edge：點一下由頁面直接處理）
CLICKS = {"line": 2, "cross": 1, "angle": 3, "radius": 3, "ellipse": 2, "box": 2}
HELP = {"line": "尺：點兩點（Shift = 鎖水平 / 垂直 / 45°）",
        "poly": "多段尺：一直點，每段都標長度；雙擊或 Enter 結束",
        "cross": "十字：點一下，標出那一點的座標",
        "gap": "自動量：滑鼠在形狀裡 = 量寬度、在兩個形狀中間 = 量間距；點一下留下來",
        "edge": "量邊長：滑鼠移到一條邊上（會變粗），點一下標出整條邊的長度",
        "angle": "角度：點三點（邊 1 的端點、頂點、邊 2 的端點）",
        "radius": "半徑：點圓弧上的三點，畫出圓弧並標半徑",
        "ellipse": "橢圓：點兩點（外框的對角），標長軸、短軸",
        "box": "方框：點兩點（對角），標寬、高、面積"}


def parse(r):
    """尺規 → (種類, 點 [(x, y)])。"""
    if isinstance(r, dict):
        return str(r.get("kind", "line")), [(float(q[0]), float(q[1])) for q in r.get("pts", [])]
    return "line", [(float(q[0]), float(q[1])) for q in r]


def circle3(a, b, c):
    """三點 → (圓心 (x, y), 半徑) ；三點在一直線上 → None。"""
    ax, ay = a
    bx, by = b
    cx, cy = c
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    s = max(abs(ax - bx), abs(ay - by), abs(bx - cx), abs(by - cy), 1e-30)
    if abs(d) < 1e-9 * s * s:
        return None
    a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    return (ux, uy), math.hypot(ax - ux, ay - uy)


def arc3(a, b, c, n=64):
    """從 a 經過 b 到 c 的那段圓弧（折線）；三點一直線 → [a, c]。"""
    cr = circle3(a, b, c)
    if cr is None:
        return [tuple(a), tuple(c)]
    (ux, uy), R = cr
    t0, t1, t2 = (math.atan2(p[1] - uy, p[0] - ux) for p in (a, b, c))
    ccw = (t1 - t0) % (2 * math.pi) <= (t2 - t0) % (2 * math.pi)       # 逆時針從 a 走，會先遇到 b
    span = (t2 - t0) % (2 * math.pi)
    if not ccw:
        span -= 2 * math.pi
    k = max(8, int(n * abs(span) / (2 * math.pi)) + 2)
    return [(ux + R * math.cos(t0 + span * i / k), uy + R * math.sin(t0 + span * i / k)) for i in range(k + 1)]


def angle_of(a, v, b):
    u1 = np.asarray(a, float) - np.asarray(v, float)
    u2 = np.asarray(b, float) - np.asarray(v, float)
    n1, n2 = float(np.hypot(*u1)), float(np.hypot(*u2))
    if n1 < 1e-12 or n2 < 1e-12:
        return 0.0
    return math.degrees(math.acos(max(-1.0, min(1.0, float(u1 @ u2) / (n1 * n2)))))


def ellipse_pts(a, b, n=72):
    x0, x1 = sorted((a[0], b[0]))
    y0, y1 = sorted((a[1], b[1]))
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]


def box_pts(a, b):
    return [(a[0], a[1]), (b[0], a[1]), (b[0], b[1]), (a[0], b[1]), (a[0], a[1])]


def outline(kind, pts, arm=None):
    """尺規 → 線（[[(x, y), …], …]）：碰到判斷、匯出用。arm = 十字的半臂長（µm）。"""
    if kind == "cross" and len(pts) >= 1:
        x, y = pts[0]
        h = float(arm if arm is not None else 5.0)
        return [[(x - h, y), (x + h, y)], [(x, y - h), (x, y + h)]]
    if kind == "radius" and len(pts) == 3:
        cr = circle3(*pts)
        arc = arc3(*pts)
        return [arc] + ([[cr[0], pts[1]]] if cr is not None else [])
    if kind == "ellipse" and len(pts) == 2:
        (x0, y0), (x1, y1) = pts
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        return [ellipse_pts(*pts), [(x0, cy), (x1, cy)], [(cx, y0), (cx, y1)]]
    if kind == "box" and len(pts) == 2:
        return [box_pts(*pts)]
    if kind in ("angle", "poly") and len(pts) >= 2:
        return [list(pts)]
    if len(pts) >= 2:
        return [list(pts[:2])]
    return []


def values(kind, pts):
    """量到的值（dict）。"""
    if kind == "cross" and pts:
        return {"x": pts[0][0], "y": pts[0][1]}
    if kind == "angle" and len(pts) == 3:
        return {"deg": angle_of(*pts)}
    if kind == "poly" and len(pts) >= 2:
        seg = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        return {"segs": seg, "total": float(sum(seg))}
    if kind == "radius" and len(pts) == 3:
        cr = circle3(*pts)
        if cr is None:
            return {"r": float("inf")}
        return {"r": cr[1], "cx": cr[0][0], "cy": cr[0][1], "d": 2 * cr[1]}
    if kind in ("ellipse", "box") and len(pts) == 2:
        w, h = abs(pts[1][0] - pts[0][0]), abs(pts[1][1] - pts[0][1])
        out = {"w": w, "h": h}
        out["area"] = math.pi * w * h / 4 if kind == "ellipse" else w * h
        return out
    if len(pts) >= 2:
        a, b = pts[:2]
        return {"len": math.dist(a, b), "dx": b[0] - a[0], "dy": b[1] - a[1]}
    return {}


def label(kind, pts):
    """畫面上 / 匯出的文字。"""
    v = values(kind, pts)
    if not v:
        return ""
    if kind == "cross":
        return f"x {v['x']:,.3f}  y {v['y']:,.3f}"
    if kind == "angle":
        return f"{v['deg']:.2f}°"
    if kind == "poly":
        return f"共 {v['total']:,.3f} µm（{len(v['segs'])} 段）"
    if kind == "radius":
        return "三點在一直線上（沒有圓）" if not math.isfinite(v["r"]) else f"R = {v['r']:,.3f} µm（直徑 {v['d']:,.3f}）"
    if kind == "ellipse":
        return f"{v['w']:,.3f} × {v['h']:,.3f} µm"
    if kind == "box":
        return f"W {v['w']:,.3f}  H {v['h']:,.3f} µm（{v['area']:,.3f} µm²）"
    return f"{v['len']:,.3f} µm"


def label_ascii(kind, pts):
    """匯出到 GDS / DXF 的文字（只用 ASCII，舊的看圖軟體才不會亂碼）。"""
    v = values(kind, pts)
    if not v:
        return ""
    if kind == "cross":
        return f"x {v['x']:.3f} y {v['y']:.3f}"
    if kind == "angle":
        return f"{v['deg']:.2f} deg"
    if kind == "poly":
        return f"total {v['total']:.3f} um"
    if kind == "radius":
        return f"R {v['r']:.3f} um" if math.isfinite(v["r"]) else "R inf"
    if kind == "ellipse":
        return f"{v['w']:.3f} x {v['h']:.3f} um"
    if kind == "box":
        return f"W {v['w']:.3f} H {v['h']:.3f} um"
    return f"{v['len']:.3f} um"


def anchor(kind, pts):
    """文字放哪裡（世界座標）。"""
    if kind == "cross" and pts:
        return pts[0]
    if kind == "radius" and len(pts) == 3:
        cr = circle3(*pts)
        if cr is not None:
            return ((cr[0][0] + pts[1][0]) / 2, (cr[0][1] + pts[1][1]) / 2)
    if kind in ("ellipse", "box") and len(pts) == 2:
        return ((pts[0][0] + pts[1][0]) / 2, max(pts[0][1], pts[1][1]))
    if kind == "poly" and pts:
        return pts[-1]
    if kind == "angle" and len(pts) == 3:
        return pts[1]
    if len(pts) >= 2:
        return ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2)
    return pts[0] if pts else (0.0, 0.0)


def nearest_edge(polys, x, y, tol):
    """量邊長：離 (x, y) 最近的那條邊（距離 ≤ tol）→ ((x1, y1), (x2, y2)) 或 None。polys = [N×2 陣列]。"""
    q = np.array([x, y], float)
    best = None
    for p in polys:
        p = np.asarray(p, float)
        if len(p) < 2:
            continue
        a, b = p, np.roll(p, -1, axis=0)
        ab = b - a
        L2 = (ab ** 2).sum(axis=1)
        ok = L2 > 1e-24
        if not ok.any():
            continue
        t = np.clip(((q - a) * ab).sum(axis=1) / np.where(ok, L2, 1.0), 0, 1)
        d = np.hypot(*(a + ab * t[:, None] - q).T)
        d[~ok] = np.inf
        k = int(np.argmin(d))
        if d[k] <= tol and (best is None or d[k] < best[0]):
            best = (float(d[k]), (tuple(map(float, a[k])), tuple(map(float, b[k]))))
    return None if best is None else best[1]
