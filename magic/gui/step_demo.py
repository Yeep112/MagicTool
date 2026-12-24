"""Flake 每一步上面的小動畫：用簡單的圖形示範這一步在做什麼（不用角色）。

  layout     晶片出現 → 範本（pad 一圈、中間 marker）滑到樣品位置
  align      照片縮放、平移貼到設計圖上 → marker 一個一個亮起來 → ✓
  trace      在 flake 上點一下 → 長出綠色的輪廓 → 旁邊的髒點、別的 flake 變成紅色斜線（要避開）
  electrode  電極從 flake 一條一條長出去，繞過紅色的地方，接到外圍引線的端點
  export     圖形收進 DXF / GDS 檔

第一次進到這一步自動播一次（記在設定），之後點動畫或 ▶ 重播。每格 ≤ 60 ms，畫面看不到時就停。
"""
from __future__ import annotations

import math
import tkinter as tk

from . import theme as T

FRAME_MS = 50
DURATION = {"layout": 2.4, "align": 3.0, "trace": 2.8, "electrode": 3.0, "export": 2.2}
CAPTION = {"layout": "範本放到樣品的位置：marker、pad、引線端點都有座標",
           "align": "照片自動縮放、貼到設計圖上：marker 對上就好了",
           "trace": "點一下 flake 長出輪廓；髒點、別的 flake 標成紅色（要避開）",
           "electrode": "電極從 flake 繞開紅色的地方，接到外圍引線",
           "export": "存成 DXF / GDS，直接拿去曝光"}

GOLD, GOLD_D = "#e8c860", "#a07a1e"
SUB = "#6c5fc7"
FLAKE, FLAKE_D = "#8fe0b0", "#1d8a5c"
RED = "#e24b4a"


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
        self.delete("all")
        W = max(self.winfo_width(), T.px(220))
        H = self.H
        cap_h = T.px(18)
        h = H - cap_h
        getattr(self, f"_d_{self.key}", self._d_layout)(t, W, h)
        self.create_text(T.px(8), H - cap_h / 2, text=self._caption(W - T.px(34)), anchor="w", fill=T.MUTED,
                         font=T.font_exact(8))
        self.create_text(W - T.px(8), H - cap_h / 2, text="▶" if t >= 1.0 else "", anchor="e", fill=T.TEXT,
                         font=T.font_exact(9, "bold"))

    def _pads(self, cx, cy, r, size, col=GOLD, out=GOLD_D, n=8, alpha=1.0):
        for k in range(n):
            a = 2 * math.pi * k / n + math.pi / n
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            self.create_rectangle(x - size, y - size * 0.75, x + size, y + size * 0.75, fill=col, outline=out)
            if alpha:
                x2, y2 = cx + r * 0.42 * math.cos(a), cy + r * 0.42 * math.sin(a)
                self.create_line(x, y, x2, y2, fill=out, width=1)

    def _marks(self, cx, cy, step, n=3, size=3, lit=None, col=GOLD, out=GOLD_D):
        k = 0
        for i in range(n):
            for j in range(n):
                x = cx + (i - (n - 1) / 2) * step
                y = cy + (j - (n - 1) / 2) * step
                on = lit is None or k < lit
                self.create_rectangle(x - size, y - size, x + size, y + size,
                                      fill=col if on else "", outline=out if on else T.BORDER)
                k += 1

    def _d_layout(self, t, W, h):
        cx, cy = W * 0.5, h * 0.52
        a = seg(t, 0.0, 0.3)
        cw = h * 0.86
        self.create_rectangle(cx - cw * 0.9 * a, cy - cw / 2 * a, cx + cw * 0.9 * a, cy + cw / 2 * a,
                              fill=T.CARD, outline=T.BORDER)
        m = seg(t, 0.3, 0.75)
        sx = cx - W * 0.45 * (1 - m)
        if t > 0.3:
            self._pads(sx, cy, h * 0.3, h * 0.07)
            self._marks(sx, cy, h * 0.08, lit=int(9 * seg(t, 0.6, 0.95)) if t > 0.6 else 0, size=max(2, h * 0.02))
        if t > 0.8:
            self.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, outline=RED, width=2)
            self.create_text(cx + h * 0.42, cy - h * 0.36, text="樣品位置", fill=T.TEXT, font=T.font_exact(8), anchor="w")

    def _d_align(self, t, W, h):
        cx, cy = W * 0.62, h * 0.5
        r = h * 0.34
        self._pads(cx, cy, r, h * 0.065, col="", out=T.FAINT)
        self._marks(cx, cy, h * 0.1, col="", out=T.FAINT, size=max(2, h * 0.022))
        m = seg(t, 0.05, 0.55)
        s = 1.7 - 0.7 * m                                    # 照片從大、偏左慢慢縮放到位
        px, py = cx - W * 0.42 * (1 - m), cy + h * 0.1 * (1 - m)
        pw, ph = r * 1.25 * s, r * 0.95 * s
        self.create_rectangle(px - pw, py - ph, px + pw, py + ph, fill=SUB, outline="", stipple="gray75")
        step = h * 0.1 * s
        lit = int(9 * seg(t, 0.6, 0.9)) if t > 0.6 else 0
        k = 0
        for i in range(3):
            for j in range(3):
                x, y = px + (i - 1) * step, py + (j - 1) * step
                sz = max(2, h * 0.022 * s)
                self.create_rectangle(x - sz, y - sz, x + sz, y + sz, fill=GOLD, outline=GOLD_D)
                if k < lit:
                    self.create_oval(x - sz * 2.2, y - sz * 2.2, x + sz * 2.2, y + sz * 2.2, outline=T.SUCCESS, width=2)
                k += 1
        if t > 0.92:
            self.create_text(W * 0.08, h * 0.18, text="✓ 自動對好", fill=T.SUCCESS, font=T.font_exact(10, "bold"), anchor="w")
        elif t < 0.55:
            self.create_text(W * 0.08, h * 0.18, text="縮放、平移…", fill=T.MUTED, font=T.font_exact(9), anchor="w")

    def _flake_pts(self, cx, cy, s):
        return [cx - 1.0 * s, cy - 0.2 * s, cx - 0.4 * s, cy - 0.75 * s, cx + 0.7 * s, cy - 0.55 * s,
                cx + 1.05 * s, cy + 0.15 * s, cx + 0.3 * s, cy + 0.7 * s, cx - 0.65 * s, cy + 0.5 * s]

    def _d_trace(self, t, W, h):
        cx, cy = W * 0.45, h * 0.5
        s = h * 0.32
        self.create_rectangle(W * 0.1, h * 0.05, W * 0.9, h * 0.95, fill=SUB, outline="")
        base = self._flake_pts(cx, cy, s)
        self.create_polygon(base, fill="#7fd0a2", outline="")
        specks = [(W * 0.78, h * 0.25, 5), (W * 0.2, h * 0.75, 7), (W * 0.72, h * 0.78, 4), (W * 0.25, h * 0.2, 3)]
        for x, y, r in specks:
            self.create_oval(x - r, y - r, x + r, y + r, fill="#c9b07a", outline="")
        c = seg(t, 0.1, 0.25)
        if 0.05 < t < 0.4:                                   # 游標點一下
            self.create_line(cx, cy - 12, cx, cy + 12, fill="#ffffff", width=2)
            self.create_line(cx - 12, cy, cx + 12, cy, fill="#ffffff", width=2)
            self.create_oval(cx - 10 * c, cy - 10 * c, cx + 10 * c, cy + 10 * c, outline="#ffffff", width=2)
        g = seg(t, 0.25, 0.6)
        if g > 0:
            pts = [cx + (base[i] - cx) * g if i % 2 == 0 else cy + (base[i] - cy) * g for i in range(len(base))]
            self.create_polygon(pts, fill="", outline=FLAKE_D, width=3)
        r = seg(t, 0.65, 0.9)
        if r > 0:
            for x, y, rr in specks:
                q = rr * (1 + 1.2 * r)
                self.create_oval(x - q, y - q, x + q, y + q, outline=RED, width=2, fill=RED, stipple="gray25")

    def _d_electrode(self, t, W, h):
        cx, cy = W * 0.36, h * 0.52
        s = h * 0.24
        self.create_polygon(self._flake_pts(cx, cy, s), fill=FLAKE, outline=FLAKE_D)
        obst = (W * 0.6, h * 0.35, 9)
        x, y, r = obst
        self.create_oval(x - r, y - r, x + r, y + r, outline=RED, width=2, fill=RED, stipple="gray25")
        tips = [(W * 0.92, h * 0.12), (W * 0.92, h * 0.88), (W * 0.06, h * 0.12)]
        for tx, ty in tips:
            self.create_rectangle(tx - 6, ty - 6, tx + 6, ty + 6, fill=GOLD, outline=GOLD_D)
        routes = [[(cx + 0.9 * s, cy - 0.3 * s), (W * 0.52, h * 0.2), (W * 0.7, h * 0.12), tips[0]],
                  [(cx + 0.5 * s, cy + 0.5 * s), (W * 0.62, h * 0.8), tips[1]],
                  [(cx - 0.8 * s, cy - 0.3 * s), (W * 0.18, h * 0.22), tips[2]]]
        for k, route in enumerate(routes):
            g = seg(t, 0.1 + 0.25 * k, 0.4 + 0.25 * k)
            if g <= 0:
                continue
            lens = [math.dist(route[i], route[i + 1]) for i in range(len(route) - 1)]
            want = g * sum(lens)
            pts = [route[0]]
            for i, L in enumerate(lens):
                if want >= L:
                    pts.append(route[i + 1])
                    want -= L
                else:
                    a, b = route[i], route[i + 1]
                    f = want / max(L, 1e-6)
                    pts.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
                    break
            if len(pts) >= 2:
                self.create_line(*[v for p in pts for v in p], fill=GOLD_D, width=4, capstyle="round",
                                 joinstyle="round")

    def _d_export(self, t, W, h):
        fx, fy = W * 0.78, h * 0.5
        fw, fh = h * 0.28, h * 0.36
        self.create_polygon(fx - fw, fy - fh, fx + fw * 0.4, fy - fh, fx + fw, fy - fh * 0.55, fx + fw, fy + fh,
                            fx - fw, fy + fh, fill=T.CARD, outline=T.TEXT, width=2)
        self.create_text(fx, fy + fh * 0.2, text="DXF\nGDS", fill=T.TEXT, font=T.font_exact(8, "bold"), justify="center")
        items = [(W * 0.15, h * 0.3, GOLD), (W * 0.25, h * 0.65, FLAKE), (W * 0.35, h * 0.35, GOLD), (W * 0.2, h * 0.5, RED)]
        for k, (x, y, col) in enumerate(items):
            g = seg(t, 0.1 + 0.15 * k, 0.5 + 0.15 * k)
            xx, yy = x + (fx - x) * g, y + (fy - y) * g
            sz = 9 * (1 - 0.7 * g)
            if g < 0.98:
                self.create_rectangle(xx - sz, yy - sz, xx + sz, yy + sz, fill=col, outline="")
        if t > 0.9:
            self.create_text(W * 0.1, h * 0.15, text="✓ 匯出", fill=T.SUCCESS, font=T.font_exact(10, "bold"), anchor="w")
