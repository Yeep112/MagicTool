"""說明卡片的插圖怎麼畫（v0.107.0，「薄膜」外觀的同一套畫法）。

help_cards.py 裡每張小圖是一個 draw(c, w, h, a)：a = 那一頁的主色。c 以前是 Tk 畫布（線有鋸齒、方角、每張圖自己配色），
現在是這裡的 Ink：同樣的 create_line / create_rectangle …，但是先用 PIL 畫大 3 倍再縮小，並且
  ‧ 顏色換成同一組（TONE）；基板、flake 用 core/film.py 算出來的薄膜顏色；
  ‧ 方塊有圓角、白紙有淡淡的影子、箭頭和虛線自己畫；
  ‧ 圖都在 220×110 的格子上畫，再照螢幕縮放放大（以前格子跟著縮放、裡面的位置沒有，150% 時會歪）。
字最後才用 Tk 寫上去（系統的中文字最清楚）；底下的顏色太接近時自動換成白色或深色。
新的小圖：照舊寫 draw(c, w, h, a)，另外可以用 c.photo()、c.flake()、c.panel()、c.area()、c.pill()。
"""
from __future__ import annotations

import functools
import math

from ..core import film
from . import theme as T

W, H, SS = 220, 110, 3
INK, GREY, LIGHT, RED = "#2a2148", "#77718f", "#b3aec4", "#df3b57"
SUB, GOLD = film.hex_at(0), "#f2c14e"                         # 基板（SiO₂ 285 nm）、金
FLAKE = film.hex_at(20)
# 以前每張圖各自寫的顏色 → 同一組
TONE = {"#111827": INK, "#6b7280": GREY, "#4b5563": GREY, "#374151": INK, "#9ca3af": LIGHT, "#d1d5db": "#dcd8e8", "#e5e7eb": "#e4e1ee",
        "#dc2626": RED, "#ef4444": RED, "#b91c1c": RED, "#e4572e": RED, "#f87171": "#f28a9b", "#e3b341": GOLD, "#fbbf24": GOLD,
        "#c8b6e2": SUB, "#1d9e75": FLAKE, "#5eead4": film.hex_at(28), "#c4b5fd": film.hex_at(6), "#f1f5f9": "#ece9f5",
        "#f3f4f6": "#ece9f5", "#eef2ff": "#ece9f5", "#c7d2fe": SUB, "#d1d5db ": "#dcd8e8"}
FILMS = {FLAKE, film.hex_at(28), film.hex_at(6), "#f28a9b"}


def rgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    p, q = rgb(a), rgb(b)
    return "#%02x%02x%02x" % tuple(int(round(x + (y - x) * t)) for x, y in zip(p, q))


def lum(c):
    v = [(x / 255 / 12.92) if x / 255 <= .03928 else ((x / 255 + .055) / 1.055) ** 2.4 for x in (rgb(c) if isinstance(c, str) else c)]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def contrast(a, b):
    x, y = sorted((lum(a), lum(b)))
    return (y + .05) / (x + .05)


def _pts(xy):
    xy = xy[0] if len(xy) == 1 else xy
    if xy and isinstance(xy[0], (tuple, list)):
        return [(float(x), float(y)) for x, y in xy]
    return [(float(xy[i]), float(xy[i + 1])) for i in range(0, len(xy) - 1, 2)]


class Ink:
    """和 Tk 畫布一樣的畫法（說明卡片用到的那幾種），畫在 220×110 的格子上。k = 螢幕縮放。"""

    def __init__(self, a, k=1.0, w=W, h=H, ss=SS, base=None):
        """w、h = 格子的大小（步驟小動畫比較寬）；ss = 先畫大幾倍；base = 從這張畫好的底圖接著畫（動畫的每一格）。"""
        from PIL import Image, ImageDraw
        self.a, self.k = a, k
        self.w, self.h = w, h
        self.s = ss * k
        self.paper = mix(a, "#ffffff", .925)
        self.im = base.copy() if base is not None else Image.new("RGB", (int(round(w * self.s)), int(round(h * self.s))), rgb(self.paper))
        self.d = ImageDraw.Draw(self.im)
        self.texts = []

    # ------------------------------------------------------------------ 小工具
    def tone(self, c):
        return TONE.get(str(c).lower(), c) if c else ""

    def _q(self, pts):
        return [(x * self.s, y * self.s) for x, y in pts]

    def _mask(self, draw, blur=0.0):
        from PIL import Image, ImageDraw, ImageFilter
        m = Image.new("L", self.im.size, 0)
        draw(ImageDraw.Draw(m))
        return m.filter(ImageFilter.GaussianBlur(blur * self.s)) if blur else m

    def shade(self, draw, strength=.16, blur=2.2, dy=1.4, color=INK):
        """影子：形狀往下移一點、模糊。"""
        from PIL import Image, ImageChops
        m = self._mask(draw, blur)
        m = ImageChops.offset(m, 0, int(dy * self.s)).point(lambda v: int(v * strength))
        self.im.paste(Image.new("RGB", self.im.size, rgb(color)), (0, 0), m)

    def _stroke(self, pts, color, width):
        r = width * self.s / 2
        q = self._q(pts)
        if len(q) > 1:
            self.d.line(q, fill=color, width=max(1, int(round(2 * r))), joint="curve")
        if r > 1:
            for x, y in (q[0], q[-1]):
                self.d.ellipse([x - r, y - r, x + r, y + r], fill=color)

    def _dashed(self, pts, color, width, dash):
        on, off = max(dash[0], 2.4), (dash[1] if len(dash) > 1 else dash[0]) + width * .8
        draw, left = True, on
        cur = [pts[0]]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            L = math.hypot(x1 - x0, y1 - y0)
            t = 0.0
            while L - t > left:
                t += left
                p = (x0 + (x1 - x0) * t / L, y0 + (y1 - y0) * t / L)
                if draw:
                    self._stroke(cur + [p], color, width)
                cur, draw = [p], not draw
                left = on if draw else off
            left -= L - t
            cur.append((x1, y1))
        if draw and len(cur) > 1:
            self._stroke(cur, color, width)

    # ------------------------------------------------------------------ 這一套自己的東西
    def rrect(self, x0, y0, x1, y1, fill="", outline="", r=5, width=1.2):
        box = [min(x0, x1) * self.s, min(y0, y1) * self.s, max(x0, x1) * self.s, max(y0, y1) * self.s]
        self.d.rounded_rectangle(box, radius=max(0, r * self.s), fill=fill or None, outline=outline or None,
                                 width=max(1, int(round(width * self.s))) if outline else 0)

    def panel(self, x0, y0, x1, y1, outline="", r=6, fill="#ffffff", width=1.2):
        """一張白紙：圓角、淡淡的影子。"""
        s = self.s
        self.shade(lambda d: d.rounded_rectangle([x0 * s, y0 * s, x1 * s, y1 * s], radius=r * s, fill=255))
        self.rrect(x0, y0, x1, y1, fill, outline or mix(self.a, "#ffffff", .78), r, width if outline else .8)

    def photo(self, x0, y0, x1, y1, base=SUB, r=6):
        """顯微鏡照片：左上亮一點、右下暗一點。"""
        from PIL import Image
        s = self.s
        w, h = max(1, int((x1 - x0) * s)), max(1, int((y1 - y0) * s))
        g = Image.new("RGB", (2, 2))
        lo, mid, hi = mix(base, "#000000", .16), base, mix(base, "#ffffff", .16)
        g.putdata([rgb(hi), rgb(mid), rgb(mid), rgb(lo)])
        g = g.resize((w, h), getattr(Image, "Resampling", Image).BICUBIC)
        full = Image.new("RGB", self.im.size)
        full.paste(g, (int(x0 * s), int(y0 * s)))
        self.im.paste(full, (0, 0), self._mask(lambda d: d.rounded_rectangle([x0 * s, y0 * s, x1 * s - 1, y1 * s - 1], radius=r * s, fill=255)))

    def flake(self, pts, color=FLAKE, outline="", width=1.4):
        """一片薄膜：自己的顏色、亮的邊、小小的影子。"""
        q = self._q(pts)
        self.shade(lambda d: d.polygon(q, fill=255), .30, 1.4, 1.0)
        self.d.polygon(q, fill=color)
        cx, cy = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
        self.d.polygon(self._q([(cx + (x - cx) * .62 - 1.5, cy + (y - cy) * .62 - 1.2) for x, y in pts]), fill=mix(color, "#ffffff", .10))
        self._stroke(pts + [pts[0], pts[1]], outline or mix(color, "#ffffff", .45), width)

    def area(self, pts, base, color, t=.80):
        """曲線下面淡淡的一塊。"""
        q = self._q([(pts[0][0], base)] + list(pts) + [(pts[-1][0], base)])
        from PIL import Image
        self.im.paste(Image.new("RGB", self.im.size, rgb(color)), (0, 0), self._mask(lambda d: d.polygon(q, fill=int(255 * (1 - t)))))

    def pill(self, cx, cy, text, color=None, size=8, w=None, h=17):
        """小標籤：實心圓角＋白字。w = 寬（預設照字數估）。"""
        color = color or self.a
        n = sum(1.0 if ord(ch) > 0x2e7f else .58 for ch in text)
        w = w or n * size * 1.36 + 14
        self.rrect(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, color, "", h / 2)
        self.create_text(cx, cy, text=text, fill="#ffffff", font=T.font_exact(size, "bold"))

    def dot(self, x, y, r=3.2, color=None):
        self.create_oval(x - r, y - r, x + r, y + r, fill=color or self.a, outline="#ffffff", width=1.1)

    # ------------------------------------------------------------------ Tk 畫布的寫法
    def create_rectangle(self, *xy, fill="", outline="black", width=1.0, dash=None, stipple="", **_kw):
        (x0, y0), (x1, y1) = _pts(xy)
        raw, fill, outline = str(fill).lower(), self.tone(fill), self.tone(outline)
        w, h = abs(x1 - x0), abs(y1 - y0)
        if stipple:
            from PIL import Image
            self.im.paste(Image.new("RGB", self.im.size, rgb(fill)), (0, 0), self._mask(
                lambda d: d.rectangle([x0 * self.s, y0 * self.s, x1 * self.s, y1 * self.s], fill=150)))
            return
        W, H = self.w, self.h
        big = w > W - 24 and h > H - 20
        if raw == "#c8b6e2":
            return self.photo(*((0, 0, W, H) if big else (x0, y0, x1, y1)), r=0 if big else 6)
        if big and not outline and raw in ("#f8fafc", "#ffffff"):
            return self.panel(8, 7, W - 8, H - 7)
        if raw in ("#ffffff", "#f8fafc", "#fff7ed", "#fdf2f8") and min(w, h) > 26 and not dash:
            return self.panel(x0, y0, x1, y1, outline if outline not in (LIGHT, "#e4e1ee") else "", width=1.4)
        r = 0 if min(w, h) <= 14.01 else min(7, max(2.5, min(w, h) * .2))
        if min(w, h) <= 14.01 and (w > 30 or outline) and h > 5:
            r = 3
        if min(w, h) < 9:
            r = 1.2 if h > w * 1.5 or outline else 0
        if dash:
            if fill:
                self.rrect(x0, y0, x1, y1, fill, "", r)
            self._dashed([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], outline, max(width, 1.2), dash)
        else:
            self.rrect(x0, y0, x1, y1, fill, outline, r, max(1.1, width))

    def create_oval(self, *xy, fill="", outline="black", width=1.0, dash=None, **_kw):
        (x0, y0), (x1, y1) = _pts(xy)
        fill, outline = self.tone(fill), self.tone(outline)
        if dash:
            cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
            self._dashed([(cx + rx * math.cos(t * math.pi / 40), cy + ry * math.sin(t * math.pi / 40)) for t in range(81)], outline, max(1.1, width), dash)
            return
        box = [x0 * self.s, y0 * self.s, x1 * self.s, y1 * self.s]
        self.d.ellipse(box, fill=fill or None, outline=outline or None, width=max(1, int(round(max(1.1, width) * self.s))) if outline else 0)

    def create_polygon(self, *xy, fill="black", outline="", width=1.0, dash=None, **_kw):
        pts = _pts(xy)
        fill, outline = self.tone(fill), self.tone(outline)
        if fill in FILMS:
            return self.flake(pts, fill, outline, max(1.4, width))
        if fill:
            self.d.polygon(self._q(pts), fill=fill)
            if not outline:
                self._stroke(pts + [pts[0], pts[1]], fill, 1.6)            # 尖角磨圓一點
        if outline:
            ring = pts + [pts[0]]
            self._dashed(ring, outline, max(1.2, width), dash) if dash else self._stroke(ring + [pts[1]], outline, max(1.2, width))

    def create_line(self, *xy, fill="black", width=1.0, arrow="", dash=None, arrowshape=None, **_kw):
        pts, fill = _pts(xy), self.tone(fill)
        width = max(1.1, float(width))
        n = 4.6 + 1.3 * width
        heads = []
        for at, (i, j) in (("first", (0, 1)), ("last", (-1, -2))):
            if arrow in (at, "both"):
                (x, y), (u, v) = pts[i], pts[j]
                L = math.hypot(x - u, y - v) or 1
                m = min(n, L * .55)
                dx, dy = (x - u) / L * m, (y - v) / L * m
                heads.append([(x, y), (x - dx - dy * .5, y - dy + dx * .5), (x - dx * .78, y - dy * .78), (x - dx + dy * .5, y - dy - dx * .5)])
                pts = list(pts)
                pts[i] = (x - dx * .7, y - dy * .7)
        if dash:
            self._dashed(pts, fill, width, dash)
        else:
            self._stroke(pts, fill, width)
        for hd in heads:
            self.d.polygon(self._q(hd), fill=fill)

    def create_text(self, x, y, text="", anchor="center", font=None, fill=INK, **_kw):
        self.texts.append((float(x), float(y), text, anchor, font or T.font_exact(8), self.tone(fill)))

    # ------------------------------------------------------------------ 完成
    def finish(self, card, r=9):
        """→ (縮好的圖（四角和卡片底色混好）, [(x, y, 字, anchor, 字型, 顏色)])。"""
        from PIL import Image
        W, H = self.w, self.h
        w, h = int(round(W * self.k)), int(round(H * self.k))
        im = self.im.resize((w, h), getattr(Image, "Resampling", Image).LANCZOS)
        from .skin import _mask
        out = Image.new("RGB", (w, h), rgb(card))
        out.paste(im, (0, 0), _mask(w, h, int(r * self.k), 0))
        ts = []
        for x, y, text, anchor, font, color in self.texts:
            size = abs(int(font[1]))
            tw = max((sum(1.0 if ord(ch) > 0x2e7f else .56 for ch in ln) for ln in text.split("\n")), default=1) * size * 1.3
            cx = x + (tw / 2 if "w" in anchor else -tw / 2 if "e" in anchor and anchor != "center" else 0)
            th = size * .9
            cy = y + (th if anchor.startswith("n") else -th if anchor.startswith("s") else 0)
            box = [int(max(0, min(W - 2, v)) * self.k) for v in (cx - tw * .4, cx + tw * .4)] + [int(max(0, min(H - 2, v)) * self.k) for v in (cy - 3, cy + 3)]
            under = out.crop((box[0], box[2], max(box[1], box[0] + 1), max(box[3], box[2] + 1))).resize((1, 1), getattr(Image, "Resampling", Image).BOX).getpixel((0, 0))
            if contrast(color, under) < 3.2:
                deep = mix(color, INK, .55)
                color = "#ffffff" if lum(under) < .30 else (deep if contrast(deep, under) >= 4 else INK)
            ts.append((x * self.k, y * self.k, text, anchor, font, color))
        return out, ts


@functools.lru_cache(maxsize=160)
def render(draw, a, card, k):
    ink = Ink(a, k)
    draw(ink, W, H, a)
    return ink.finish(card)


def paint(cv, draw, a):
    """把一張小圖畫到 Tk 畫布上（畫布大小 = 220×110 × 縮放）。"""
    from PIL import ImageTk
    k = round(float(int(float(cv.cget("width"))) / W), 3)
    im, texts = render(draw, a, T.CARD, k)
    cv._art = ImageTk.PhotoImage(im, master=cv)                             # 留著參考，不然圖會不見
    cv.delete("all")
    cv.create_image(0, 0, anchor="nw", image=cv._art)
    for x, y, text, anchor, font, color in texts:
        cv.create_text(x, y, text=text, anchor=anchor, font=font, fill=color, justify="center" if anchor == "center" else "left")
