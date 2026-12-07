"""v0.50 Flake 工具列的圖示（像 KLayout 那一排：選取、移動、量測、局部、矩形…）。

用 Pillow 畫（4 倍大畫再縮小 = 邊緣平滑），不用附圖檔；螢幕縮放 125%、150% 會照比例畫大。
draw(name, size) → PIL.Image（RGBA）；photo(name, size) → ImageTk.PhotoImage（要自己留著參考）。
"""
from __future__ import annotations

from PIL import Image, ImageDraw

INK = (51, 65, 85, 255)          # 線
BLUE = (37, 99, 235, 255)
SKY = (191, 219, 254, 255)
ORANGE = (245, 158, 11, 255)
AMBER = (253, 230, 138, 255)
TAN = (217, 180, 120, 255)
GREEN = (22, 163, 74, 255)
MINT = (187, 247, 208, 255)
RED = (225, 29, 72, 255)
WHITE = (255, 255, 255, 255)

SS = 4                           # 先畫 4 倍大


def _arrow(d, s):
    p = [(0.22, 0.10), (0.22, 0.82), (0.40, 0.65), (0.53, 0.92), (0.65, 0.86), (0.52, 0.60), (0.76, 0.60)]
    d.polygon([(x * s, y * s) for x, y in p], fill=SKY, outline=INK, width=max(1, s // 16))


def _move(d, s):
    c, a, w = 0.5 * s, 0.42 * s, 0.07 * s
    h = 0.15 * s
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        x1, y1 = c + dx * a, c + dy * a
        d.line([(c, c), (c + dx * (a - h * 0.8), c + dy * (a - h * 0.8))], fill=ORANGE, width=int(w * 1.6))
        px, py = -dy, dx
        d.polygon([(x1, y1), (x1 - dx * h + px * h * 0.8, y1 - dy * h + py * h * 0.8),
                   (x1 - dx * h - px * h * 0.8, y1 - dy * h - py * h * 0.8)], fill=ORANGE, outline=INK)
    r = 0.07 * s
    d.ellipse([c - r, c - r, c + r, c + r], fill=WHITE, outline=INK, width=max(1, s // 24))


def _partial(d, s):
    p = [(0.15, 0.30), (0.62, 0.15), (0.85, 0.55), (0.45, 0.85), (0.18, 0.72)]
    pts = [(x * s, y * s) for x, y in p]
    d.polygon(pts, fill=AMBER, outline=INK, width=max(1, s // 18))
    r = 0.075 * s
    for i, (x, y) in enumerate(pts):
        col = RED if i == 2 else ORANGE
        d.rectangle([x - r, y - r, x + r, y + r], fill=col, outline=INK, width=max(1, s // 28))


def _measure(d, s):
    import math
    ang = math.radians(-35)
    cx, cy, L, W = 0.5 * s, 0.52 * s, 0.86 * s, 0.24 * s
    ca, sa = math.cos(ang), math.sin(ang)

    def rot(x, y):
        return cx + x * ca - y * sa, cy + x * sa + y * ca
    d.polygon([rot(-L / 2, -W / 2), rot(L / 2, -W / 2), rot(L / 2, W / 2), rot(-L / 2, W / 2)], fill=TAN,
              outline=INK, width=max(1, s // 18))
    for k in range(1, 8):
        x = -L / 2 + k * L / 8
        t = W * (0.45 if k % 2 == 0 else 0.25)
        d.line([rot(x, -W / 2), rot(x, -W / 2 + t)], fill=INK, width=max(1, s // 24))


def _pan(d, s):
    w = max(1, s // 18)
    # 手：手掌 + 四根手指 + 大拇指
    d.rounded_rectangle([0.28 * s, 0.45 * s, 0.76 * s, 0.90 * s], radius=0.14 * s, fill=AMBER, outline=INK, width=w)
    for i, top in enumerate((0.22, 0.12, 0.14, 0.24)):
        x0 = (0.30 + i * 0.115) * s
        d.rounded_rectangle([x0, top * s, x0 + 0.10 * s, 0.60 * s], radius=0.05 * s, fill=AMBER, outline=INK,
                            width=w)
    d.rounded_rectangle([0.12 * s, 0.48 * s, 0.36 * s, 0.62 * s], radius=0.06 * s, fill=AMBER, outline=INK, width=w)
    d.rectangle([0.31 * s, 0.50 * s, 0.73 * s, 0.70 * s], fill=AMBER)


def _box(d, s):
    d.rectangle([0.14 * s, 0.26 * s, 0.86 * s, 0.76 * s], fill=AMBER, outline=INK, width=max(1, s // 14))


def _polygon(d, s):
    p = [(0.14, 0.84), (0.14, 0.40), (0.48, 0.14), (0.86, 0.32), (0.66, 0.56), (0.86, 0.84)]
    pts = [(x * s, y * s) for x, y in p]
    d.polygon(pts, fill=MINT, outline=INK, width=max(1, s // 16))
    r = 0.05 * s
    for x, y in pts:
        d.ellipse([x - r, y - r, x + r, y + r], fill=GREEN)


def _path(d, s):
    p = [(0.12, 0.80), (0.42, 0.80), (0.42, 0.26), (0.86, 0.26)]
    pts = [(x * s, y * s) for x, y in p]
    d.line(pts, fill=INK, width=int(0.17 * s), joint="curve")
    d.line(pts, fill=ORANGE, width=int(0.11 * s), joint="curve")


def _text(d, s):
    w = int(0.10 * s)
    d.line([(0.18 * s, 0.86 * s), (0.50 * s, 0.12 * s), (0.82 * s, 0.86 * s)], fill=INK, width=w, joint="curve")
    d.line([(0.32 * s, 0.60 * s), (0.68 * s, 0.60 * s)], fill=BLUE, width=int(w * 0.8))


def _merge(d, s):
    w = max(1, s // 16)
    a = [0.12 * s, 0.14 * s, 0.62 * s, 0.62 * s]
    b = [0.38 * s, 0.38 * s, 0.88 * s, 0.86 * s]
    d.rectangle(a, fill=SKY)
    d.rectangle(b, fill=SKY)
    # 外框 = 聯集的輪廓
    pts = [(a[0], a[1]), (a[2], a[1]), (a[2], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]), (b[0], a[3]), (a[0], a[3])]
    d.polygon(pts, outline=BLUE, width=w)


def _subtract(d, s):
    w = max(1, s // 16)
    a = [0.12 * s, 0.14 * s, 0.70 * s, 0.70 * s]
    b = [0.42 * s, 0.42 * s, 0.88 * s, 0.86 * s]
    d.rectangle(a, fill=SKY, outline=BLUE, width=w)
    d.rectangle(b, fill=WHITE, outline=INK, width=w)
    d.line([(b[0], b[1]), (b[2], b[3])], fill=RED, width=w)


def _layer(d, s):
    w = max(1, s // 18)
    for k, (fill, out) in enumerate(((MINT, GREEN), (SKY, BLUE))):
        y = (0.50 - k * 0.24) * s
        d.polygon([(0.10 * s, y + 0.12 * s), (0.42 * s, y), (0.74 * s, y + 0.12 * s), (0.42 * s, y + 0.24 * s)],
                  fill=fill, outline=out, width=w)
    d.line([(0.70 * s, 0.30 * s), (0.88 * s, 0.30 * s), (0.88 * s, 0.70 * s)], fill=ORANGE, width=int(0.07 * s))
    h = 0.10 * s
    d.polygon([(0.88 * s - h, 0.66 * s), (0.88 * s + h, 0.66 * s), (0.88 * s, 0.84 * s)], fill=ORANGE)


ICONS = {"select": _arrow, "move": _move, "partial": _partial, "measure": _measure, "pan": _pan, "box": _box,
         "polygon": _polygon, "path": _path, "text": _text, "merge": _merge, "subtract": _subtract, "layer": _layer}


# ---- v0.51：自訂工具列可以加的
def _intersect(d, s):
    w = max(1, s // 16)
    a = [0.12 * s, 0.14 * s, 0.62 * s, 0.62 * s]
    b = [0.38 * s, 0.38 * s, 0.88 * s, 0.86 * s]
    d.rectangle([b[0], b[1], a[2], a[3]], fill=BLUE)
    d.rectangle(a, outline=INK, width=w)
    d.rectangle(b, outline=INK, width=w)


def _moveto(d, s):
    w = max(1, s // 14)
    c, r = 0.5 * s, 0.30 * s
    d.ellipse([c - r, c - r, c + r, c + r], outline=ORANGE, width=w)
    d.line([(c, 0.08 * s), (c, 0.92 * s)], fill=INK, width=max(1, s // 22))
    d.line([(0.08 * s, c), (0.92 * s, c)], fill=INK, width=max(1, s // 22))
    r2 = 0.07 * s
    d.ellipse([c - r2, c - r2, c + r2, c + r2], fill=RED)


def _rotate(d, s):
    w = int(0.09 * s)
    d.arc([0.16 * s, 0.16 * s, 0.84 * s, 0.84 * s], start=200, end=500 - 60, fill=BLUE, width=w)
    h = 0.14 * s
    x, y = 0.80 * s, 0.30 * s
    d.polygon([(x - h, y - h * 0.2), (x + h * 0.6, y - h * 0.9), (x + h * 0.5, y + h * 0.9)], fill=BLUE)


def _array(d, s):
    w = max(1, s // 24)
    for i in range(3):
        for j in range(3):
            x0, y0 = (0.12 + i * 0.28) * s, (0.12 + j * 0.28) * s
            d.rectangle([x0, y0, x0 + 0.20 * s, y0 + 0.20 * s], fill=AMBER if (i, j) != (0, 0) else ORANGE,
                        outline=INK, width=w)


def _offset(d, s):
    w = max(1, s // 16)
    d.rounded_rectangle([0.08 * s, 0.10 * s, 0.92 * s, 0.90 * s], radius=0.12 * s, outline=BLUE, width=w)
    d.rectangle([0.28 * s, 0.30 * s, 0.72 * s, 0.70 * s], fill=AMBER, outline=INK, width=w)


def _fit(d, s):
    w = int(0.08 * s)
    L = 0.24 * s
    for cx, cy, sx, sy in ((0.12, 0.12, 1, 1), (0.88, 0.12, -1, 1), (0.12, 0.88, 1, -1), (0.88, 0.88, -1, -1)):
        x, y = cx * s, cy * s
        d.line([(x + sx * L, y), (x, y), (x, y + sy * L)], fill=INK, width=w, joint="curve")
    d.rectangle([0.38 * s, 0.38 * s, 0.62 * s, 0.62 * s], fill=SKY, outline=BLUE, width=max(1, s // 22))


def _turn(d, s, flip):
    w = int(0.09 * s)
    box = [0.18 * s, 0.22 * s, 0.86 * s, 0.90 * s]
    d.arc(box, start=180, end=360 + 60, fill=INK, width=w)
    h = 0.15 * s
    x, y = 0.18 * s + w / 2, 0.56 * s
    d.polygon([(x - h, y - h * 0.6), (x + h, y - h * 0.6), (x, y + h * 0.8)], fill=INK)


def _undo(d, s):
    _turn(d, s, False)


def _redo(d, s):
    big = d.im.size[0]
    tmp = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    _turn(ImageDraw.Draw(tmp), big, True)
    d._image.paste(tmp.transpose(Image.FLIP_LEFT_RIGHT), (0, 0), tmp.transpose(Image.FLIP_LEFT_RIGHT))


def _save(d, s):
    w = max(1, s // 16)
    d.rounded_rectangle([0.12 * s, 0.12 * s, 0.88 * s, 0.88 * s], radius=0.08 * s, fill=SKY, outline=INK, width=w)
    d.rectangle([0.28 * s, 0.12 * s, 0.70 * s, 0.38 * s], fill=WHITE, outline=INK, width=w)
    d.rectangle([0.26 * s, 0.56 * s, 0.74 * s, 0.88 * s], fill=WHITE, outline=INK, width=w)


def _check(d, s):
    w = int(0.08 * s)
    c, r = 0.42 * s, 0.28 * s
    d.ellipse([c - r, c - r, c + r, c + r], fill=WHITE, outline=INK, width=w)
    d.line([(c + r * 0.7, c + r * 0.7), (0.90 * s, 0.90 * s)], fill=INK, width=int(w * 1.4))
    d.line([(0.30 * s, 0.43 * s), (0.40 * s, 0.53 * s), (0.56 * s, 0.32 * s)], fill=GREEN, width=w, joint="curve")


def _section(d, s):
    w = max(1, s // 22)
    for k, col in enumerate((AMBER, MINT, SKY)):
        y = (0.34 + k * 0.18) * s
        d.rectangle([0.10 * s, y, 0.90 * s, y + 0.16 * s], fill=col, outline=INK, width=w)
    d.line([(0.10 * s, 0.18 * s), (0.90 * s, 0.18 * s)], fill=RED, width=int(0.06 * s))
    for x in (0.10, 0.90):
        r = 0.06 * s
        d.ellipse([x * s - r, 0.18 * s - r, x * s + r, 0.18 * s + r], fill=RED)


def _curve(d, s):
    import math
    pts = [((0.10 + 0.8 * t / 40) * s, (0.5 - 0.30 * math.sin(t / 40 * 2 * math.pi)) * s) for t in range(41)]
    d.line(pts, fill=INK, width=int(0.14 * s), joint="curve")
    d.line(pts, fill=BLUE, width=int(0.08 * s), joint="curve")


def _gear(d, s):
    import math
    c = 0.5 * s
    pts = []
    for k in range(32):
        ang = k / 32 * 2 * math.pi
        r = (0.44 if (k // 2) % 2 == 0 else 0.32) * s
        pts.append((c + r * math.cos(ang), c + r * math.sin(ang)))
    d.polygon(pts, fill=(148, 163, 184, 255), outline=INK, width=max(1, s // 24))
    r = 0.13 * s
    d.ellipse([c - r, c - r, c + r, c + r], fill=WHITE, outline=INK, width=max(1, s // 24))


def _diff(d, s):
    """v0.53 互斥（XOR）：兩個方塊，重疊的地方挖空。"""
    w = max(1, s // 16)
    a = [0.12 * s, 0.14 * s, 0.62 * s, 0.62 * s]
    b = [0.38 * s, 0.38 * s, 0.88 * s, 0.86 * s]
    d.rectangle(a, fill=SKY)
    d.rectangle(b, fill=SKY)
    d.rectangle([b[0], b[1], a[2], a[3]], fill=WHITE)
    d.rectangle(a, outline=BLUE, width=w)
    d.rectangle(b, outline=BLUE, width=w)


ICONS.update({"intersect": _intersect, "moveto": _moveto, "rotate": _rotate, "array": _array, "offset": _offset,
              "fit": _fit, "undo": _undo, "redo": _redo, "save": _save, "check": _check, "section": _section,
              "curve": _curve, "gear": _gear, "diff": _diff})


def draw(name, size=20):
    size = max(8, int(size))
    big = size * SS
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ICONS[name](ImageDraw.Draw(im), big)
    return im.resize((size, size), Image.LANCZOS)


def photo(name, size=20, master=None):
    from PIL import ImageTk
    return ImageTk.PhotoImage(draw(name, size), master=master)
