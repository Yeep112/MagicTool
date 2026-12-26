"""樣品頁右欄最上面的大圖（v0.114.0）：這顆樣品現在的剖面 + 用了哪些材料。一張畫布（一個元件），點一下看每一步怎麼長出來。

剖面照紀錄裡的步驟畫（和「示意圖」同一份計算），是示意圖：不照比例、厚度沒有記的用常見值畫，所以這裡不寫數字。"""
from __future__ import annotations

import tkinter as tk

from ..core.panes import char_measure, fit_text
from . import icons as I
from . import skin as K
from . import stepart as SA
from . import theme as T

HEIGHT = 156


class SampleHero(tk.Canvas):
    def __init__(self, parent, sec, title, sub, rec, on_click=None):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, bd=0, height=T.px(HEIGHT), width=T.px(200), cursor="hand2")
        self.sec, self.title, self.sub, self.rec = sec, title, sub, rec
        self.mats = SA.materials(rec, sec)
        self._drawn = None
        self._img = None
        self.on_click = on_click
        self._tip_text = "照這顆樣品的紀錄畫的剖面（示意，不照比例）。點一下：看每一步怎麼長出來"
        self.bind("<Configure>", self._draw, add="+")
        if on_click:
            self.bind("<Button-1>", lambda e: on_click())

    def _font(self, size, bold=False):
        from tkinter import font as tkfont
        f = tkfont.Font(root=self, font=T.font(size, "bold") if bold else T.font(size))
        return f, char_measure(f.measure)

    def _draw(self, e=None):
        W = self.winfo_width()
        if W == self._drawn or W < T.px(120):
            return
        self._drawn = W
        H = T.px(HEIGHT)
        ink = T.mix_color(T.CARD, "#ffffff", 0.07) if T.DARK else T.INK_ART
        self.delete("all")
        K.rr(self, 0, 0, W, H, ink, r=T.px(10))
        art = int(min(W * 0.58, T.px(400)))
        pad = T.px(12)
        from PIL import ImageTk
        im = SA.section_image(self.sec, art - pad, H - 2 * T.px(6), ink)
        self._img = ImageTk.PhotoImage(im, master=self)
        self.create_image(T.px(6), T.px(6), image=self._img, anchor="nw")
        x, y, room = art + T.px(10), T.px(16), W - art - T.px(24)
        f1, m1 = self._font(12, True)
        f2, m2 = self._font(9)
        self._fonts = (f1, f2)
        self.create_text(x, y, text=fit_text(m1, self.title, room), font=f1, fill="#ffffff", anchor="nw")
        y += f1.metrics("linespace") + T.px(2)
        self.create_text(x, y, text=fit_text(m2, self.sub, room), font=f2, fill=T.ART_MUTED, anchor="nw")
        y += f2.metrics("linespace") + T.px(8)
        link = H - T.px(12) - f2.metrics("linespace")
        cx, line, dot = x, f2.metrics("linespace") + T.px(5), T.px(9)
        for k, (name, col) in enumerate(self.mats):              # 材料：色點 + 名稱，一行放不下就換行
            t = fit_text(m2, name, room - dot - T.px(6))
            w = dot + T.px(5) + m2(t) + T.px(12)
            if cx > x and cx + w - T.px(12) > x + room:
                cx, y = x, y + line
            if y + line > link:                                  # 放不下的不硬塞
                break
            K.rr(self, cx, y + (line - T.px(5) - dot) / 2, cx + dot, y + (line - T.px(5) + dot) / 2, col, outline=T.mix_color(col, "#ffffff", 0.35), r=T.px(3), on=ink)
            self.create_text(cx + dot + T.px(5), y, text=t, font=f2, fill="#e6e1f2", anchor="nw")
            cx += w
        steps = (self.rec or {}).get("steps") or []
        if steps and y + line + T.px(8) < link:                  # 做過的每一步：一格一步，顏色 = 類別（和看板的卡片一樣）
            gap = T.px(2)
            cw = min(T.px(14), (room + gap) / len(steps) - gap)
            yy = link - T.px(16)
            for i, st in enumerate(steps):
                a = x + i * (cw + gap)
                self.create_rectangle(a, yy, a + max(1, cw), yy + T.px(5), fill=T.mix_color(SA.K.color(st.get("kind")), "#ffffff", 0.18), outline="")
        ic = I.photo(self, "play", T.px(12), "#ffffff", on=ink)
        t = fit_text(m2, "看每一步怎麼長出來", room - T.px(17))
        self.create_image(x, link + f2.metrics("linespace") // 2, image=ic, anchor="w")
        self.create_text(x + T.px(17), link, text=t, font=f2, fill="#ffffff", anchor="nw")
