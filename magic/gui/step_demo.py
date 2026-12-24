"""Flake 每一步上面的小動畫：用簡單的圖形示範這一步在做什麼（不用角色）。

  layout     晶片出現 → 範本（pad 一圈、中間 marker）滑到樣品位置
  align      照片縮放、平移貼到設計圖上 → marker 一個一個亮起來 → ✓
  trace      在 flake 上點一下 → 長出綠色的輪廓 → 旁邊的髒點、別的 flake 變成紅色斜線（要避開）
  electrode  電極從 flake 一條一條長出去，繞過紅色的地方，接到外圍引線的端點
  export     圖形收進 DXF / GDS 檔

v0.108.0 起和說明卡片同一套畫法（help_art.Ink）：不會動的（基板、flake、影子）先畫成一張底圖，每一格只在底圖上加會動的東西，
再縮成畫面的大小貼到同一張 PhotoImage 上（一格約 5–15 ms）。
第一次進到這一步自動播一次（記在設定），之後點動畫或 ▶ 重播。每格 ≤ 60 ms，畫面看不到時就停。
"""
from __future__ import annotations

import math
import tkinter as tk

from . import theme as T
from .help_art import FLAKE, GOLD, INK, LIGHT, RED, SUB, Ink, mix
from .help_pics import GREEN, _blob, _marker

FRAME_MS = 50
DURATION = {"layout": 2.4, "align": 3.0, "trace": 2.8, "electrode": 3.0, "export": 2.2}
CAPTION = {"layout": "範本放到樣品的位置，座標就都有了",
           "align": "照片貼到設計圖上，marker 對上就好了",
           "trace": "點一下長出輪廓；紅圈是要避開的",
           "electrode": "電極從 flake 繞開紅色的地方，接到外圍引線",
           "export": "存成 DXF / GDS，直接拿去曝光"}

def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def seg(t, a, b):
    """t 在 [a, b] 之間 → 0..1（之前 0、之後 1）。"""
    return ease((t - a) / max(b - a, 1e-6))


class StepDemo(tk.Canvas):
    def __init__(self, parent, key, page=None, height=None):
        self.H = height or T.px(104)
        super().__init__(parent, height=self.H, bg=T.SUBTLE, highlightthickness=0, cursor="hand2")
        self.key = key
        self.page = page
        self.t = 1.0
        self._job = None
        self._t0 = None
        self.frames = 0
        self.slowest = 0.0
        self._base = (None, None)                         # (步驟大小, 不會動的底圖)
        self._img = None
        self.bind("<Button-1>", lambda e: self.play())
        self.bind("<Configure>", lambda e: self.draw(self.t))
        self._tip_text = "點一下重播這一步的示範動畫"

    # ------------------------------------------------------------------ 播放
    def maybe_autoplay(self):
        """第一次看到這一步才自動播（記在 Flake 頁的設定）。"""
        st = self.page.st if self.page is not None else {}
        seen = st.setdefault("demo_seen", [])
        if self.key in seen:
            self.draw(1.0)
            return False
        seen.append(self.key)
        self.after(120, self.play)
        return True

    def play(self, _tries=0):
        import time
        self.stop()
        try:
            mapped = self.winfo_ismapped()
        except tk.TclError:
            return
        if not mapped:                                # 剛切到這一步、還沒畫出來：等一下再播
            if _tries < 10:
                self._job = self.after(60, lambda: self.play(_tries + 1))
            return
        self._t0 = time.perf_counter()
        self.t = 0.0
        self._tick()

    def stop(self):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _tick(self):
        import time
        self._job = None
        try:
            if not self.winfo_ismapped():             # 看不到了：停（不要在背景一直畫）
                self.t = 1.0
                return
        except tk.TclError:
            return
        t0 = time.perf_counter()
        self.t = min(1.0, (t0 - self._t0) / DURATION.get(self.key, 2.5))
        self.draw(self.t)
        dt = time.perf_counter() - t0
        self.frames += 1
        self.slowest = max(self.slowest, dt)
        if self.t < 1.0:
            self._job = self.after(FRAME_MS, self._tick)

    @property
    def playing(self):
        return self._job is not None

    # ------------------------------------------------------------------ 畫
    def _caption(self, width):
        """說明只有一行的位置：放不下就用「…」（以前換成兩行，第二行被切掉）。"""
        from tkinter import font as tkfont

        from ..core.panes import fit_text
        k = (self.key, int(width))
        if getattr(self, "_cap", (None, ""))[0] != k:
            self._cap = (k, fit_text(tkfont.Font(root=self, font=T.font_exact(8)).measure, CAPTION.get(self.key, ""), width, always=True))
        return self._cap[1]

    def draw(self, t):
        from PIL import ImageTk
        W = max(self.winfo_width(), T.px(220))
        H = self.H
        cap_h = T.px(18)
        k = T.px(100) / 100
        w, h = W / k, (H - cap_h) / k
        a = T.accent("Flake")["main"]
        name = self.key if hasattr(self, f"_d_{self.key}") else "layout"
        sig = (name, W, H, a, T.SUBTLE)
        if self._base[0] != sig:
            ink = Ink(a, k, w, h, ss=2)
            getattr(self, f"_b_{name}")(ink, w, h)
            self._base = (sig, ink.im)
        ink = Ink(a, k, w, h, ss=2, base=self._base[1])
        getattr(self, f"_d_{name}")(ink, t, w, h)
        im, texts = ink.finish(T.SUBTLE, r=8)
        if self._img is None or (self._img.width(), self._img.height()) != im.size:
            self._img = ImageTk.PhotoImage(im, master=self)
        else:
            self._img.paste(im)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self._img)
        for x, y, text, anchor, font, color in texts:
            self.create_text(x, y, text=text, anchor=anchor, font=font, fill=color)
        self.create_text(T.px(8), H - cap_h / 2, text=self._caption(W - T.px(34)), anchor="w", fill=T.MUTED,
                         font=T.font_exact(8))
        self.create_text(W - T.px(8), H - cap_h / 2, text="▶" if t >= 1.0 else "", anchor="e", fill=T.TEXT,
                         font=T.font_exact(9, "bold"))

    # 每一步兩個：_b_ = 不會動的底圖（畫一次）、_d_ = 會動的（每一格）
    @staticmethod
    def _ring(c, cx, cy, r, color=GOLD, n=10, size=4.2):
        """外圍一圈 pad ＋ 往中間的引線。"""
        for i in range(n):
            q = 2 * math.pi * i / n + math.pi / n
            x, y = cx + 1.7 * r * math.cos(q), cy + r * math.sin(q)
            c.create_line(x, y, cx + .75 * r * math.cos(q), cy + .45 * r * math.sin(q), fill=mix(color, INK, .12), width=1.3)
            c.rrect(x - size * 1.25, y - size, x + size * 1.25, y + size, color, "", 1.6)

    @staticmethod
    def _grid(c, cx, cy, step, r=2.6, n=3, lit=0):
        k = 0
        for i in range(n):
            for j in range(n):
                x, y = cx + (i - (n - 1) / 2) * step, cy + (j - (n - 1) / 2) * step
                _marker(c, x, y, r)
                if k < lit:
                    c.create_oval(x - r * 1.9, y - r * 1.9, x + r * 1.9, y + r * 1.9, outline="#7df0ac", width=1.6)
                k += 1

    def _b_layout(self, c, w, h):
        c.panel(w * .5 - h * .92, 6, w * .5 + h * .92, h - 6, r=5)

    def _d_layout(self, c, t, w, h):
        m = seg(t, 0.08, 0.6)
        cx, cy = w * .5 - w * .5 * (1 - m), h * .5
        self._ring(c, cx, cy, h * .33)
        self._grid(c, cx, cy, 9)
        if t > .62:
            r = 5 + 9 * (1 - seg(t, .62, .82))
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=RED, width=2)
        if t > .8:
            c.pill(min(w - 34, cx + h * .92 + 6), 16, "樣品位置", RED, 7)

    def _b_align(self, c, w, h):
        cx, cy = w * .6, h * .5
        self._ring(c, cx, cy, h * .36, mix(LIGHT, "#ffffff", .35))
        s = Ink(c.a, c.k, h * 1.5, h * .74, ss=2)               # 照片：先畫好一張，每一格只改大小和位置
        s.photo(0, 0, s.w, s.h, r=0)
        s.flake(_blob(s.w * .74, s.h * .5, 9, 7), FLAKE)
        self._photo = s.im

    def _d_align(self, c, t, w, h):
        from PIL import Image, ImageDraw
        cx, cy = w * .6, h * .5
        m = seg(t, .05, .55)
        z = 1.35 - .55 * m
        px, py = cx - w * .36 * (1 - m), cy + h * .08 * (1 - m)
        pw, ph = h * 1.5 * z, h * .74 * z
        size = max(1, int(pw * c.s)), max(1, int(ph * c.s))
        photo = self._photo.resize(size, getattr(Image, "Resampling", Image).BILINEAR)
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=int(5 * c.s), fill=255)
        c.im.paste(photo, (int((px - pw / 2) * c.s), int((py - ph / 2) * c.s)), mask)
        self._grid(c, px, py, 17 * z, 3.4 * z, lit=int(9 * seg(t, .6, .9)) if t > .6 else 0)
        if t > .92:
            c.pill(42, 16, "✓ 自動對好", GREEN, 8, 68)
        elif t < .55:
            c.pill(42, 16, "縮放、平移", INK, 7, 62)

    SPECKS = ((.80, .26, 4.5), (.16, .74, 5.5), (.74, .80, 3.6), (.22, .22, 3))

    def _b_trace(self, c, w, h):
        c.photo(0, 0, w, h, r=0)
        c.flake(self._shape(w * .46, h * .5, h * .34), FLAKE, mix(FLAKE, "#ffffff", .2), 1)
        for x, y, r in self.SPECKS:
            c.create_oval(w * x - r, h * y - r, w * x + r, h * y + r, fill="#e9e4f6", outline="")

    @staticmethod
    def _shape(cx, cy, s):
        return [(cx + s * x, cy + s * y) for x, y in ((-1.35, -.2), (-.5, -.85), (.9, -.68), (1.4, .12), (.45, .86), (-.9, .62))]

    def _d_trace(self, c, t, w, h):
        cx, cy = w * .46, h * .5
        base = self._shape(cx, cy, h * .34)
        g = seg(t, .22, .6)
        if g > 0:
            pts = [(cx + (x - cx) * g, cy + (y - cy) * g) for x, y in base]
            c.create_line(pts + pts[:2], fill="#ffffff", width=2.4)
            if g >= 1:
                for x, y in pts:
                    c.create_rectangle(x - 2.6, y - 2.6, x + 2.6, y + 2.6, fill="#ffffff", outline=INK, width=1.1)
        if .04 < t < .4:                                     # 點一下
            r = 11 * seg(t, .08, .25)
            c.create_line(cx, cy - 9, cx, cy + 9, fill="#ffffff", width=2)
            c.create_line(cx - 9, cy, cx + 9, cy, fill="#ffffff", width=2)
            if r > 2:
                c.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#ffffff", width=1.6)
        if t > .62:
            c.pill(cx, cy, "目標", INK, 8)
        q = seg(t, .65, .9)
        if q > 0:
            for x, y, r in self.SPECKS:
                rr = r + 4.5 * q
                c.create_oval(w * x - rr, h * y - rr, w * x + rr, h * y + rr, outline="#ff8296", width=2)
        if t > .9:
            c.pill(w * .80 + 6, h * .26 + 18, "避開", RED, 7)

    def _b_electrode(self, c, w, h):
        c.photo(0, 0, w, h, r=0)
        c.flake(self._shape(w * .38, h * .54, h * .25), FLAKE)
        x, y = w * .6, h * .42
        c.create_oval(x - 4.5, y - 4.5, x + 4.5, y + 4.5, fill="#e9e4f6", outline="")
        c.create_oval(x - 11, y - 11, x + 11, y + 11, outline="#ff8296", width=1.8, dash=(4, 3))
        for px, py in self._ends(w, h):
            c.create_rectangle(px - 9, py - 7, px + 9, py + 7, fill=GOLD, outline="")

    @staticmethod
    def _ends(w, h):
        return (w * .93, h * .15), (w * .93, h * .84), (w * .07, h * .16)

    def _d_electrode(self, c, t, w, h):
        cx, cy, s = w * .38, h * .54, h * .25
        e = self._ends(w, h)
        routes = ([(cx + .7 * s, cy - .35 * s), (w * .5, h * .18), (w * .66, h * .15), e[0]],
                  [(cx + .5 * s, cy + .3 * s), (w * .56, h * .84), e[1]],
                  [(cx - .8 * s, cy - .1 * s), (w * .2, h * .2), e[2]])
        for k, route in enumerate(routes):
            pts = _part(route, seg(t, .08 + .25 * k, .38 + .25 * k))
            if len(pts) >= 2:
                c.create_line(pts, fill=GOLD, width=4.6)
        if t > .92:
            c.pill(w * .19, h * .84, "✓ 都接好了", GREEN, 8, 68)

    def _b_export(self, c, w, h):
        x = w - 62
        c.panel(x - 24, 7, x + 24, h - 7, r=5)
        c.create_polygon(x + 11, 7, x + 24, 20, x + 11, 20, fill=mix(c.a, "#ffffff", .55), outline="")
        c.create_line(w * .5, h * .5, x - 36, h * .5, fill=mix(c.a, "#ffffff", .5), width=2, arrow="last", dash=None)

    def _d_export(self, c, t, w, h):
        x, y = w - 62, h * .5
        for k, (u, v, kind) in enumerate(((.12, .3, 0), (.24, .68, 1), (.36, .32, 2), (.18, .52, 3))):
            g = seg(t, .08 + .14 * k, .48 + .14 * k)
            if g >= .98:
                continue
            px, py, z = w * u + (x - w * u) * g, h * v + (y - h * v) * g, 1 - .6 * g
            if kind == 0:
                _marker(c, px, py, 9 * z)
            elif kind == 1:
                c.create_line([(p, q) for p, q in _blob(px, py, 15 * z, 11 * z)] + _blob(px, py, 15 * z, 11 * z)[:2], fill=mix(FLAKE, INK, .2), width=1.6)
                c.d.polygon(c._q(_blob(px, py, 15 * z, 11 * z)), fill=FLAKE)
            elif kind == 2:
                c.create_line(px - 13 * z, py + 7 * z, px - 2 * z, py - 6 * z, px + 13 * z, py - 6 * z, fill=GOLD, width=5 * z)
            else:
                c.create_rectangle(px - 9 * z, py - 6 * z, px + 9 * z, py + 6 * z, fill=SUB, outline="")
        n = int(t > .6) + int(t > .78)
        for i, (s, col) in enumerate((("DXF", "#3c6fd8"), ("GDS", "#8a4fd0"))):
            yy = h * .5 + 1 + i * 18
            c.rrect(x - 17, yy - 7, x + 17, yy + 7, col if i < n else "#e4e1ee", "", 3)
            if i < n:
                c.create_text(x, yy, text=s, fill="#ffffff", font=T.font_exact(7, "bold"))
        if t > .92:
            c.pill(w * .25, h * .5, "✓ 可以拿去曝光", GREEN, 8, 88)


def _part(route, g):
    """折線的前 g（0–1）那一段。"""
    if g <= 0:
        return []
    lens = [math.dist(a, b) for a, b in zip(route, route[1:])]
    left, pts = g * sum(lens), [route[0]]
    for (a, b), n in zip(zip(route, route[1:]), lens):
        f = min(1.0, left / max(n, 1e-6))
        pts.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
        left -= n
        if left <= 0:
            break
    return pts
