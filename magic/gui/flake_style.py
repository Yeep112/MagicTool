"""Flake 頁：圖層樣式（v0.38）——每一層自己的填色花紋和透明度，contact 底下的 flake 也看得到。

圖層表的每一層可以設：
  ‧ alpha：0 ～ 1（1 = 不透明；預設 0.45，疊在 flake 上還看得到 flake）
  ‧ pattern："solid" 全填、"hatch" 斜線、"cross" 交叉線、"dots" 點點、"none" 只畫外框

Tk 的 canvas 沒有真的透明（stipple 在 Mac 上沒有作用），所以填色用 PIL 畫成一張半透明的圖貼在畫布上：
同一層的形狀先畫成一張遮罩，乘上花紋、透明度，再疊起來（整個畫面一張圖，不會因為形狀多就變慢很多）。
"""
from __future__ import annotations

# v0.41：8 種花紋 + 只畫外框
PATTERNS = {"solid": "全填", "hatch": "斜線 /", "back": "斜線 \\", "cross": "交叉線", "horiz": "橫線", "vert": "直線",
            "grid": "方格", "dots": "點點", "none": "只畫外框"}
LINES = {"solid": "實線", "dash": "虛線", "dot": "點線"}
DASH = {"solid": None, "dash": (6, 3), "dot": (2, 3)}
DEFAULT_ALPHA = 0.45
_TILE = 8                      # 花紋一格幾個 pixel
_tiles = {}                    # (pattern, w, h) → 花紋遮罩（L）
_MAX_TILES = 12


def style_of(entry):
    """圖層 → (alpha 0～1, pattern)。"""
    e = entry or {}
    try:
        a = float(e.get("alpha", DEFAULT_ALPHA))
    except (TypeError, ValueError):
        a = DEFAULT_ALPHA
    p = e.get("pattern") or "solid"
    return max(0.0, min(1.0, a)), (p if p in PATTERNS else "solid")


def line_of(entry):
    """圖層 → (外框線寬 1～4 pixel, dash 或 None)。"""
    e = entry or {}
    try:
        w = int(e.get("width", 1))
    except (TypeError, ValueError):
        w = 1
    ln = e.get("line") or "solid"
    return max(1, min(4, w)), DASH.get(ln if ln in LINES else "solid")


def line_label(k):
    return LINES.get(k or "solid", LINES["solid"])


def line_key(label):
    return next((k for k, v in LINES.items() if v == label), "solid")


def pattern_label(p):
    return PATTERNS.get(p or "solid", PATTERNS["solid"])


def pattern_key(label):
    return next((k for k, v in PATTERNS.items() if v == label), "solid")


def _tile_mask(pattern, w, h):
    """整個畫面大小的花紋遮罩（255 = 填、0 = 不填）；有快取（大小變了才重做）。"""
    from PIL import Image, ImageDraw
    key = (pattern, w, h)
    m = _tiles.get(key)
    if m is not None:
        return m
    t = Image.new("L", (_TILE, _TILE), 0)
    d = ImageDraw.Draw(t)
    if pattern == "hatch":
        for k in range(-_TILE, _TILE * 2, _TILE):
            d.line([(k, _TILE), (k + _TILE, 0)], fill=255, width=2)
    elif pattern == "cross":
        for k in range(-_TILE, _TILE * 2, _TILE):
            d.line([(k, _TILE), (k + _TILE, 0)], fill=255, width=1)
            d.line([(k, 0), (k + _TILE, _TILE)], fill=255, width=1)
    elif pattern == "back":
        for k in range(-_TILE, _TILE * 2, _TILE):
            d.line([(k, 0), (k + _TILE, _TILE)], fill=255, width=2)
    elif pattern == "horiz":
        d.line([(0, _TILE // 2), (_TILE, _TILE // 2)], fill=255, width=1)
    elif pattern == "vert":
        d.line([(_TILE // 2, 0), (_TILE // 2, _TILE)], fill=255, width=1)
    elif pattern == "grid":
        d.line([(0, _TILE // 2), (_TILE, _TILE // 2)], fill=255, width=1)
        d.line([(_TILE // 2, 0), (_TILE // 2, _TILE)], fill=255, width=1)
    elif pattern == "dots":
        d.rectangle([2, 2, 4, 4], fill=255)
    else:
        t = Image.new("L", (_TILE, _TILE), 255)
    import numpy as np
    a = np.asarray(t, dtype=np.uint8)
    reps = (h // _TILE + 1, w // _TILE + 1)
    m = Image.fromarray(np.ascontiguousarray(np.tile(a, reps)[:h, :w]), "L")
    if len(_tiles) >= _MAX_TILES:
        _tiles.clear()
    _tiles[key] = m
    return m


def _rgb(col):
    c = str(col).lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    try:
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except (ValueError, IndexError):
        return 59, 130, 246


_last = [None, None]            # 上一張：(key, 圖)。畫面和形狀都沒變（選取、移游標的重畫）就不用重畫


def render(groups, size):
    """groups：[(顏色, alpha, pattern, [畫面座標的多邊形 (n, 2)])]（照畫的順序）→ PIL RGBA 或 None（沒東西要填）。"""
    import hashlib

    import numpy as np
    w, h = int(size[0]), int(size[1])
    if w < 2 or h < 2:
        return None
    hs = hashlib.blake2b(digest_size=16)
    for col, alpha, pattern, polys in groups:
        hs.update(f"{col}|{alpha:.4f}|{pattern}|{len(polys)};".encode())
        for p in polys:
            hs.update(np.ascontiguousarray(np.asarray(p, dtype=np.float32)).tobytes())
    key = (w, h, hs.digest())
    if _last[0] == key:
        return _last[1]
    out = _render(groups, w, h)
    _last[0], _last[1] = key, out
    return out


def _render(groups, w, h):
    import numpy as np
    from PIL import Image, ImageChops, ImageDraw
    out = None
    for col, alpha, pattern, polys in groups:
        if pattern == "none" or alpha <= 0.0 or not polys:
            continue
        mask = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(mask)
        for p in polys:
            if len(p) >= 3:
                d.polygon(np.asarray(p, float).ravel().tolist(), fill=255)
        if pattern != "solid":
            mask = ImageChops.multiply(mask, _tile_mask(pattern, w, h))
        if alpha < 0.999:
            k = float(alpha)
            mask = mask.point(lambda v, k=k: int(v * k + 0.5))
        layer = Image.new("RGBA", (w, h), _rgb(col) + (0,))
        layer.putalpha(mask)
        if out is None:
            out = layer
        else:
            out.alpha_composite(layer)
    return out
