"""文字 → 多邊形（v0.38）：簡單的筆畫字型（數字、英文大寫、- _ . / + : ( ) #），每一筆變成有寬度的線，
匯出 GDS / DXF 時是一般的封閉多邊形（曝光、蝕刻得出來）。字高 = 大寫字母的高度（µm）。不碰 Tk。

格子：寬 4、高 6（底線 y = 0）；小寫字母當成大寫。中文、其他符號沒有筆畫的 → 畫成一個小框（不會不見）。
v0.41：小寫字母、方塊字（點陣）、系統字型（預設 標楷體，中文也畫得出來）。
"""
from __future__ import annotations

import numpy as np

from . import geom

# 每個字：[[(x, y), …], …]（一筆一條折線）
GLYPHS = {
    "0": [[(0, 0), (4, 0), (4, 6), (0, 6), (0, 0)], [(0, 0), (4, 6)]],
    "1": [[(1, 5), (2, 6), (2, 0)], [(1, 0), (3, 0)]],
    "2": [[(0, 5), (1, 6), (3, 6), (4, 5), (4, 4), (0, 0), (4, 0)]],
    "3": [[(0, 6), (4, 6), (2, 3.5), (4, 2.5), (4, 1), (3, 0), (1, 0), (0, 1)]],
    "4": [[(3, 0), (3, 6), (0, 2), (4, 2)]],
    "5": [[(4, 6), (0, 6), (0, 3.5), (3, 3.5), (4, 2.5), (4, 1), (3, 0), (0, 0)]],
    "6": [[(4, 6), (1, 6), (0, 5), (0, 1), (1, 0), (3, 0), (4, 1), (4, 2.5), (3, 3.5), (0, 3.5)]],
    "7": [[(0, 6), (4, 6), (1.5, 0)]],
    "8": [[(1, 3), (0, 4), (0, 5), (1, 6), (3, 6), (4, 5), (4, 4), (3, 3), (1, 3), (0, 2), (0, 1), (1, 0), (3, 0), (4, 1),
           (4, 2), (3, 3)]],
    "9": [[(0, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 3.5), (1, 2.5), (4, 2.5)]],
    "A": [[(0, 0), (0, 4), (2, 6), (4, 4), (4, 0)], [(0, 2.5), (4, 2.5)]],
    "B": [[(0, 0), (0, 6), (3, 6), (4, 5), (4, 4), (3, 3), (0, 3)], [(3, 3), (4, 2), (4, 1), (3, 0), (0, 0)]],
    "C": [[(4, 5), (3, 6), (1, 6), (0, 5), (0, 1), (1, 0), (3, 0), (4, 1)]],
    "D": [[(0, 0), (0, 6), (2.5, 6), (4, 4.5), (4, 1.5), (2.5, 0), (0, 0)]],
    "E": [[(4, 6), (0, 6), (0, 0), (4, 0)], [(0, 3), (3, 3)]],
    "F": [[(4, 6), (0, 6), (0, 0)], [(0, 3), (3, 3)]],
    "G": [[(4, 5), (3, 6), (1, 6), (0, 5), (0, 1), (1, 0), (3, 0), (4, 1), (4, 2.5), (2.5, 2.5)]],
    "H": [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    "I": [[(1, 6), (3, 6)], [(2, 6), (2, 0)], [(1, 0), (3, 0)]],
    "J": [[(4, 6), (4, 1), (3, 0), (1, 0), (0, 1)]],
    "K": [[(0, 0), (0, 6)], [(4, 6), (0, 2.5)], [(1.3, 3.5), (4, 0)]],
    "L": [[(0, 6), (0, 0), (4, 0)]],
    "M": [[(0, 0), (0, 6), (2, 3), (4, 6), (4, 0)]],
    "N": [[(0, 0), (0, 6), (4, 0), (4, 6)]],
    "O": [[(1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5), (4, 1), (3, 0), (1, 0)]],
    "P": [[(0, 0), (0, 6), (3, 6), (4, 5), (4, 4), (3, 3), (0, 3)]],
    "Q": [[(1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5), (4, 1), (3, 0), (1, 0)], [(2.5, 1.5), (4, 0)]],
    "R": [[(0, 0), (0, 6), (3, 6), (4, 5), (4, 4), (3, 3), (0, 3)], [(2, 3), (4, 0)]],
    "S": [[(4, 5), (3, 6), (1, 6), (0, 5), (0, 4), (1, 3), (3, 3), (4, 2), (4, 1), (3, 0), (1, 0), (0, 1)]],
    "T": [[(0, 6), (4, 6)], [(2, 6), (2, 0)]],
    "U": [[(0, 6), (0, 1), (1, 0), (3, 0), (4, 1), (4, 6)]],
    "V": [[(0, 6), (2, 0), (4, 6)]],
    "W": [[(0, 6), (1, 0), (2, 3), (3, 0), (4, 6)]],
    "X": [[(0, 0), (4, 6)], [(0, 6), (4, 0)]],
    "Y": [[(0, 6), (2, 3), (4, 6)], [(2, 3), (2, 0)]],
    "Z": [[(0, 6), (4, 6), (0, 0), (4, 0)]],
    "-": [[(0.5, 3), (3.5, 3)]],
    "_": [[(0, 0), (4, 0)]],
    ".": [[(1.6, 0), (2.4, 0), (2.4, 0.8), (1.6, 0.8), (1.6, 0)]],
    "/": [[(0, 0), (4, 6)]],
    "+": [[(0.5, 3), (3.5, 3)], [(2, 1.5), (2, 4.5)]],
    ":": [[(1.6, 1), (2.4, 1), (2.4, 1.8), (1.6, 1.8), (1.6, 1)], [(1.6, 4), (2.4, 4), (2.4, 4.8), (1.6, 4.8), (1.6, 4)]],
    "(": [[(3, 6), (2, 5), (2, 1), (3, 0)]],
    ")": [[(1, 6), (2, 5), (2, 1), (1, 0)]],
    "#": [[(1, 0), (1.5, 6)], [(2.5, 0), (3, 6)], [(0, 2), (4, 2)], [(0, 4), (4, 4)]],
    "=": [[(0.5, 2), (3.5, 2)], [(0.5, 4), (3.5, 4)]],
    "°": [[(1, 6), (2, 6), (2, 5), (1, 5), (1, 6)]],
}
# v0.41：小寫字母（x 高度 4、下伸到 -2）。舊的文字（沒有 font）照舊用大寫，新的文字才分大小寫
LOWER = {
    "a": [[(4, 4), (4, 0)], [(4, 3), (3, 4), (1, 4), (0, 3), (0, 1), (1, 0), (3, 0), (4, 1)]],
    "b": [[(0, 6), (0, 0)], [(0, 3), (1, 4), (3, 4), (4, 3), (4, 1), (3, 0), (1, 0), (0, 1)]],
    "c": [[(4, 3.5), (3, 4), (1, 4), (0, 3), (0, 1), (1, 0), (3, 0), (4, 0.5)]],
    "d": [[(4, 6), (4, 0)], [(4, 3), (3, 4), (1, 4), (0, 3), (0, 1), (1, 0), (3, 0), (4, 1)]],
    "e": [[(0, 2), (4, 2), (4, 3), (3, 4), (1, 4), (0, 3), (0, 1), (1, 0), (3.5, 0)]],
    "f": [[(3.5, 6), (2.5, 6), (1.5, 5), (1.5, 0)], [(0, 4), (3, 4)]],
    "g": [[(4, 4), (4, -1), (3, -2), (1, -2), (0, -1.5)], [(4, 3), (3, 4), (1, 4), (0, 3), (0, 1), (1, 0), (3, 0), (4, 1)]],
    "h": [[(0, 6), (0, 0)], [(0, 3), (1, 4), (3, 4), (4, 3), (4, 0)]],
    "i": [[(2, 4), (2, 0)], [(2, 5.2), (2, 5.9)]],
    "j": [[(3, 4), (3, -1), (2, -2), (1, -2), (0, -1.5)], [(3, 5.2), (3, 5.9)]],
    "k": [[(0, 6), (0, 0)], [(4, 4), (0, 1.5)], [(1.5, 2.4), (4, 0)]],
    "l": [[(1.5, 6), (1.5, 1), (2.5, 0), (3, 0)]],
    "m": [[(0, 0), (0, 4)], [(0, 3), (0.5, 4), (1.5, 4), (2, 3), (2, 0)], [(2, 3), (2.5, 4), (3.5, 4), (4, 3), (4, 0)]],
    "n": [[(0, 0), (0, 4)], [(0, 3), (1, 4), (3, 4), (4, 3), (4, 0)]],
    "o": [[(1, 0), (0, 1), (0, 3), (1, 4), (3, 4), (4, 3), (4, 1), (3, 0), (1, 0)]],
    "p": [[(0, 4), (0, -2)], [(0, 3), (1, 4), (3, 4), (4, 3), (4, 1), (3, 0), (1, 0), (0, 1)]],
    "q": [[(4, 4), (4, -2)], [(4, 3), (3, 4), (1, 4), (0, 3), (0, 1), (1, 0), (3, 0), (4, 1)]],
    "r": [[(0, 0), (0, 4)], [(0, 2.5), (1.5, 4), (3, 4), (4, 3.5)]],
    "s": [[(4, 3.5), (3, 4), (1, 4), (0, 3.2), (1, 2), (3, 2), (4, 0.8), (3, 0), (1, 0), (0, 0.5)]],
    "t": [[(1.5, 5.5), (1.5, 1), (2.5, 0), (3.5, 0)], [(0, 4), (3.5, 4)]],
    "u": [[(0, 4), (0, 1), (1, 0), (3, 0), (4, 1)], [(4, 4), (4, 0)]],
    "v": [[(0, 4), (2, 0), (4, 4)]],
    "w": [[(0, 4), (1, 0), (2, 2.5), (3, 0), (4, 4)]],
    "x": [[(0, 0), (4, 4)], [(0, 4), (4, 0)]],
    "y": [[(0, 4), (2, 0)], [(4, 4), (1, -2), (0, -2)]],
    "z": [[(0, 4), (4, 4), (0, 0), (4, 0)]],
}

# v0.41：字型。None = 舊的文字（筆畫、全部大寫）；"stroke" 筆畫（分大小寫）；"block" 方塊（點陣）；其他 = 系統字型名稱
STROKE, BLOCK = "stroke", "block"
DEFAULT_FONT = "標楷體"
KAI = ["DFKai-SB", "標楷體", "BiauKai", "BiauKaiTC", "BiauKaiHK", "TW-Kai", "TW-Kai-98_1", "AR PL UKai TW",
       "AR PL UKai TW MBE", "AR PL UKai CN", "Kaiti TC", "STKaiti", "KaiTi"]
CJK = ["Microsoft JhengHei", "PingFang TC", "Heiti TC", "Noto Sans CJK TC", "Noto Sans TC", "Source Han Sans TW",
       "Noto Sans CJK JP", "WenQuanYi Zen Hei", "Arial Unicode MS"]
LINE_GAP = 1.5            # 系統字型：行距 = 字高 × 1.5
ADV = 5.5          # 一個字往右走多少格（字寬 4 + 間隔）


def supported(ch, font=None):
    if font not in (None, STROKE, BLOCK):
        try:
            return ch.isspace() or _covers(font_path(font), ch) or _covers(font_path(DEFAULT_FONT), ch)
        except Exception:
            return True
    return ch == " " or ch.upper() in GLYPHS


def _glyph(ch, lower):
    if lower and ch in LOWER:
        return LOWER[ch]
    return GLYPHS.get(ch) or GLYPHS.get(ch.upper())


def strokes(text, h=10.0, lower=False):
    """→ [[(x, y), …], …]（還沒轉、沒平移；左下角在 (0, 0)；h = 字高 µm）。不會畫的字畫成小框。"""
    k = float(h) / 6.0
    out = []
    x = 0.0
    for line_no, line in enumerate(str(text or "").split("\n")):
        x = 0.0
        y0 = -line_no * 9.0 * k
        for ch in line:
            if ch == " ":
                x += ADV * k
                continue
            g = _glyph(ch, lower)
            if g is None:
                g = [[(0, 0), (4, 0), (4, 6), (0, 6), (0, 0)]]
            for st in g:
                out.append([(x + px * k, y0 + py * k) for px, py in st])
            x += ADV * k
    return out


def size(text, h=10.0):
    """(寬, 高)：外框（不含筆畫寬度）。"""
    lines = str(text or "").split("\n")
    n = max((len(s) for s in lines), default=0)
    k = float(h) / 6.0
    w = max(0.0, (n * ADV - (ADV - 4)) * k) if n else 0.0
    return w, float(h) + (len(lines) - 1) * 9.0 * k


ANCHORS = {"ll": (0, 0), "lc": (0.5, 0), "c": (0.5, 0.5), "lr": (1, 0), "ul": (0, 1)}


def _place(polys, w, hh, h, x, y, angle, anchor, mirror):
    ymin, ymax = float(h) - hh, float(h)                 # 第一行的底線在 y = 0，下面的行往下排
    ax, ay = ANCHORS.get(anchor, (0, 0))
    ox = -ax * w
    oy = -(ymin + ay * (ymax - ymin)) if anchor != "ll" else 0.0
    out = []
    for q in polys:
        p = np.asarray(q, float) + (ox, oy)
        if mirror:
            p[:, 0] = -p[:, 0]
            p = p[::-1]
        p = geom.rotate(p, angle) + np.array([x, y], float)
        out.append(geom.snap(p))
    return out


def text_polys(text, x=0.0, y=0.0, h=10.0, stroke=None, angle=0.0, anchor="ll", mirror=False, font=None):
    """文字 → 封閉多邊形的清單（筆畫字：每一筆一個；筆畫寬度預設 = 字高 / 7）。(x, y) = anchor 那一點的位置。
    font：None 舊的筆畫字（大寫）、"stroke" 筆畫字（分大小寫）、"block" 方塊字、其他 = 系統字型（例如 標楷體）。"""
    if font == BLOCK:
        polys, w, hh = block_local(text, h)
        return _place(polys, w, hh, h, x, y, angle, anchor, mirror) if polys else []
    if font not in (None, STROKE):
        try:
            polys, w, hh = ttf_local(text, h, font)
        except Exception:                               # 找不到字型、字型壞掉：改用筆畫字（不會不見）
            polys = None
        if polys is not None:
            return _place(polys, w, hh, h, x, y, angle, anchor, mirror) if polys else []
        font = STROKE
    stroke = float(stroke) if stroke else max(float(h) / 7.0, 1e-3)
    st = strokes(text, h, lower=font == STROKE)
    if not st:
        return []
    w, hh = size(text, h)
    ymin, ymax = float(h) - hh, float(h)                 # 第一行的底線在 y = 0，下面的行往下排
    ax, ay = ANCHORS.get(anchor, (0, 0))
    ox = -ax * w
    oy = -(ymin + ay * (ymax - ymin)) if anchor != "ll" else 0.0
    out = []
    for s in st:
        p = np.asarray(s, float) + (ox, oy)
        if mirror:
            p[:, 0] = -p[:, 0]
        p = geom.rotate(p, angle) + np.array([x, y], float)
        closed = len(p) >= 4 and np.allclose(p[0], p[-1])
        if closed:                                       # 封閉的小點、框：照外框加粗
            poly = geom.offset_polyline(np.vstack([p, p[1:2]]), [stroke] * (len(p) + 1))
        else:
            poly = geom.offset_polyline(p, [stroke] * len(p))
        if len(poly) >= 3:
            out.append(geom.snap(_extend_caps(poly, p, stroke) if not closed else poly))
    return out


def _extend_caps(poly, line, w):
    """筆畫的頭尾往外延長半個線寬（字比較飽滿，筆畫接得起來）。"""
    p = np.asarray(line, float)
    if len(p) < 2:
        return poly
    q = np.asarray(poly, float).copy()
    n = len(p)
    d0 = p[0] - p[1]
    d1 = p[-1] - p[-2]
    l0, l1 = float(np.hypot(*d0)), float(np.hypot(*d1))
    if l0 > 0:
        q[0] += d0 / l0 * w / 2
        q[-1] += d0 / l0 * w / 2
    if l1 > 0:
        q[n - 1] += d1 / l1 * w / 2
        q[n] += d1 / l1 * w / 2
    return q


# ---------------------------------------------------------------------------
# v0.41：方塊字（5 × 7 點陣：從筆畫字算出來，每個點是一個小方塊；同一行連著的接成長條）
# ---------------------------------------------------------------------------
_BLOCK = {}


def _seg_dist(px, py, a, b):
    ax_, ay_ = a
    bx, by = b
    dx, dy = bx - ax_, by - ay_
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((px - ax_) * dx + (py - ay_) * dy) / L))
    return ((ax_ + t * dx - px) ** 2 + (ay_ + t * dy - py) ** 2) ** 0.5


def block_bitmap(ch):
    """→ 7 列 × 5 行的 0/1（列 0 = 最下面）。小寫的下伸部分壓進來（點陣字只有大小寫字高一樣高）。"""
    got = _BLOCK.get(ch)
    if got is not None:
        return got
    g = _glyph(ch, True)
    if g is None:
        g = [[(0, 0), (4, 0), (4, 6), (0, 6), (0, 0)]]
    lo = min(py for st in g for _, py in st)
    sy = 6.0 / (6.0 - lo) if lo < 0 else 1.0
    segs = []
    for st in g:
        pts = [(px, (py - min(lo, 0)) * sy) for px, py in st]
        if len(pts) == 1:
            pts = pts * 2
        segs += list(zip(pts[:-1], pts[1:]))
    bm = [[1 if any(_seg_dist(i, j, a, b) < 0.5 for a, b in segs) else 0 for i in range(5)] for j in range(7)]
    _BLOCK[ch] = bm
    return bm


def block_local(text, h=10.0):
    """方塊字 → (多邊形, 寬, 總高)。點陣一格 = 字高 / 7；一個字往右走 6 格。"""
    k = float(h) / 7.0
    out = []
    lines = str(text or "").split("\n")
    n = max((len(s) for s in lines), default=0)
    for line_no, line in enumerate(lines):
        y0 = -line_no * 10.0 * k
        for c, ch in enumerate(line):
            if ch == " ":
                continue
            bm = block_bitmap(ch)
            x0 = c * 6.0 * k
            runs = []                                    # 每列連著的點 → 長條；上下一樣的長條再接起來
            for j in range(7):
                i = 0
                while i < 5:
                    if bm[j][i]:
                        i1 = i
                        while i1 + 1 < 5 and bm[j][i1 + 1]:
                            i1 += 1
                        runs.append([i, i1, j, j])
                        i = i1 + 1
                    else:
                        i += 1
            merged = []
            for r in runs:
                m = next((q for q in merged if q[0] == r[0] and q[1] == r[1] and q[3] == r[2] - 1), None)
                if m is not None:
                    m[3] = r[3]
                else:
                    merged.append(r)
            for i0, i1, j0, j1 in merged:
                xa, xb = x0 + i0 * k, x0 + (i1 + 1) * k
                ya, yb = y0 + j0 * k, y0 + (j1 + 1) * k
                out.append([(xa, ya), (xb, ya), (xb, yb), (xa, yb)])
    w = max(0.0, (n * 6 - 1) * k) if n else 0.0
    return out, w, float(h) + (len(lines) - 1) * 10.0 * k


# ---------------------------------------------------------------------------
# v0.41：系統字型（matplotlib 的 TextPath：曲線變成很多小段；有洞的字（口、o）切一刀接起來，GDS 才放得下）
# ---------------------------------------------------------------------------
_FONT_PATH = {}
_TTF_CACHE = {}


def font_path(name):
    """字型名稱 → 字型檔路徑；「標楷體」會試 DFKai-SB、BiauKai… 都沒有再試其他中文字型、最後 DejaVu Sans。"""
    name = str(name or DEFAULT_FONT)
    got = _FONT_PATH.get(name)
    if got is not None:
        return got
    from matplotlib import font_manager as fm
    tries = ([name] + KAI + CJK) if name in (DEFAULT_FONT, "DFKai-SB", "BiauKai") else [name] + CJK
    path = None
    for nm in tries + ["DejaVu Sans"]:
        try:
            path = fm.findfont(fm.FontProperties(family=nm), fallback_to_default=False)
            break
        except Exception:
            continue
    if path is None:
        path = fm.findfont(fm.FontProperties())
    _FONT_PATH[name] = path
    return path


def font_found(name):
    """這台電腦真的有這個字型嗎（沒有的話會用替代的）。"""
    from matplotlib import font_manager as fm
    try:
        fm.findfont(fm.FontProperties(family=str(name)), fallback_to_default=False)
        return True
    except Exception:
        return False


def system_fonts(limit=400):
    """這台電腦的字型名稱（排序、不重複）。"""
    try:
        from matplotlib import font_manager as fm
        names = sorted({f.name for f in fm.fontManager.ttflist})
    except Exception:
        names = []
    return names[:limit]


def _depth_rings(rings):
    """環 → [(外圈 逆時針, [洞 順時針])]：用「被幾個環包住」決定是外圈還是洞（字型的方向不一定）。"""
    rs = [np.asarray(r, float) for r in rings if len(r) >= 3 and abs(geom.area(r)) > 1e-12]
    depth = []
    for i, r in enumerate(rs):
        x, y = r[0]
        depth.append(sum(1 for j, o in enumerate(rs) if j != i and abs(geom.area(o)) > abs(geom.area(r)) and
                         geom.inside(o, float(x), float(y))))
    outs = []
    for i, r in enumerate(rs):
        if depth[i] % 2 == 0:
            outs.append([i, r if geom.area(r) > 0 else r[::-1], []])
    for i, r in enumerate(rs):
        if depth[i] % 2 == 1:
            x, y = r[0]
            best = None
            for o in outs:
                if depth[o[0]] == depth[i] - 1 and geom.inside(o[1], float(x), float(y)):
                    a = abs(geom.area(o[1]))
                    if best is None or a < best[0]:
                        best = (a, o)
            if best is not None:
                best[1][2].append(r if geom.area(r) < 0 else r[::-1])
    return [(o[1], o[2]) for o in outs]


_COVER = {}


def _covers(path, text):
    chars = {c for c in str(text) if not c.isspace()}
    if not chars:
        return True
    try:
        f = _COVER.get(path)
        if f is None:
            from matplotlib.ft2font import FT2Font
            f = _COVER[path] = FT2Font(path)
        return all(f.get_char_index(ord(c)) for c in chars)
    except Exception:
        return True


def ttf_local(text, h, font):
    """系統字型 → (多邊形, 寬, 總高)。h = 大寫 H 的高度（和筆畫字一樣）。有快取。"""
    key = (str(text), float(h), str(font))
    got = _TTF_CACHE.get(key)
    if got is not None:
        return got
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath

    from . import boolean as B
    path = font_path(font)
    if not _covers(path, text):                          # 這個字型沒有某些字（例如英文字型打中文）：整段改用中文字型
        path = font_path(DEFAULT_FONT)
        if not _covers(path, text):                      # 這台電腦沒有中文字型：改用筆畫字（沒有的字畫成小框，很快）
            raise ValueError("沒有字型畫得出這些字")
    prop = FontProperties(fname=path)
    cap = TextPath((0, 0), "H", size=1.0, prop=prop).get_extents().height or 0.7
    size = float(h) / cap
    out, w = [], 0.0
    lines = str(text or "").split("\n")
    for line_no, line in enumerate(lines):
        if not line.strip():
            continue
        tp = TextPath((0, -line_no * LINE_GAP * float(h)), line, size=size, prop=prop)
        w = max(w, float(tp.get_extents().x1))
        rings = [r[:-1] if len(r) > 1 and np.allclose(r[0], r[-1]) else r for r in tp.to_polygons(closed_only=True)]
        for o, holes in _depth_rings(rings):
            out.append(B.keyhole(o, holes) if holes else o)
    res = (out, w, float(h) + (len(lines) - 1) * LINE_GAP * float(h))
    if len(_TTF_CACHE) > 400:
        _TTF_CACHE.clear()
    _TTF_CACHE[key] = res
    return res


def font_label(font):
    if font is None or font == STROKE:
        return "筆畫字（細線）"
    if font == BLOCK:
        return "方塊字（點陣）"
    return str(font)


def font_key(label):
    t = str(label or "").strip()
    if t.startswith("筆畫字"):
        return STROKE
    if t.startswith("方塊字"):
        return BLOCK
    return t or DEFAULT_FONT


def bbox(text, x=0.0, y=0.0, h=10.0, angle=0.0, anchor="ll", mirror=False, font=None):
    ps = text_polys(text, x, y, h, None, angle, anchor, mirror, font)
    if not ps:
        return (x, y, x, y)
    return geom.bbox_union([geom.bbox(p) for p in ps])


def angle_of(a):
    return (float(a) + 180.0) % 360.0 - 180.0
