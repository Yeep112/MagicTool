"""樣品頁右欄最上面的大圖（v0.114.0）：這顆樣品現在的剖面 + 用了哪些材料。一張畫布（一個元件），點一下看每一步怎麼長出來。
v0.116.0：視窗夠寬時，右邊接著畫「怎麼長出來的」：剖面有變化的每一步一張小圖，點哪一張就到時間軸的那一步。

剖面照紀錄裡的步驟畫（和「示意圖」同一份計算），是示意圖：不照比例、厚度沒有記的用常見值畫，所以這裡不寫數字。"""
from __future__ import annotations

import tkinter as tk

from ..core.panes import char_measure, fit_text
from . import icons as I
from . import skin as K
from . import stepart as SA
from . import theme as T

HEIGHT = 156
TEXT_W, TILE_W, TILE_H, TILE_GAP = 212, 86, 62, 16            # 文字那一欄、每一步的小圖（100% 縮放時）


class SampleHero(tk.Canvas):
    def __init__(self, parent, sec, title, sub, rec, on_click=None, on_step=None):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, bd=0, height=T.px(HEIGHT), width=T.px(200), cursor="hand2")
        self.sec, self.title, self.sub, self.rec = sec, title, sub, rec
        self.mats = SA.materials(rec, sec)
        self._drawn = None
        self._img = None
        self.on_click, self.on_step = on_click, on_step
        self._tip_text = self._tip0 = "照這顆樣品的紀錄畫的剖面（示意，不照比例）。點一下：看每一步怎麼長出來"
        self.tiles, self._hot, self._stages, self._job = [], None, None, None      # tiles = [(x0, y0, x1, y1, 步驟, 框)]
        self.bind("<Configure>", self._draw, add="+")
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", lambda e: self._light(None))
        self.bind("<Button-1>", self._click)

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
        self.tiles, self._hot, self._pics = [], None, []
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None
        K.rr(self, 0, 0, W, H, ink, r=T.px(10))
        wide = W >= T.px(960) and len((self.rec or {}).get("steps") or []) >= 2       # 夠寬：右邊留給「怎麼長出來的」
        art = T.px(360) if wide else int(min(W * 0.58, T.px(400)))
        pad = T.px(12)
        from PIL import ImageTk
        im = SA.section_image(self.sec, art - pad, H - 2 * T.px(6), ink)
        self._img = ImageTk.PhotoImage(im, master=self)
        self.create_image(T.px(6), T.px(6), image=self._img, anchor="nw")
        x, y, room = art + T.px(10), T.px(16), W - art - T.px(24)
        tw, gap = T.px(TILE_W), T.px(TILE_GAP)
        n = int((room - T.px(TEXT_W) - T.px(4) + gap) // (tw + gap)) if wide else 0
        if n >= 2:                                               # 晚一點點畫：點樣品的時候不用等它
            room = T.px(TEXT_W)
            self._job = self.after(30, lambda: self._growth(x + room, W - T.px(14), n, ink))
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

    # ---------------------------------------------------------------- 怎麼長出來的（v0.116.0）
    def _growth(self, x0, x1, n, ink):
        """剖面有變化的每一步一張小圖，靠右排；最後一張 = 現在。"""
        from PIL import ImageTk
        self._job = None
        if self._stages is None:
            self._stages = SA.stages(self.rec)
        if len(self._stages) < 2:
            return
        show = SA.pick(self._stages, n)
        tw, th, gap = T.px(TILE_W), T.px(TILE_H), T.px(TILE_GAP)
        fd, md = self._font(9)
        fs, ms = self._font(8)
        self._fonts2 = (fd, fs)
        full = len(show) * tw + (len(show) - 1) * gap
        x, y = max(x0, x1 - full), T.px(18)
        more = len(self._stages) - len(show)
        self.create_text(x, y, text="怎麼長出來的" + (f"（{len(self._stages)} 個階段，挑 {len(show)} 個）" if more else ""), font=fd, fill=T.ART_MUTED, anchor="nw")
        y += fd.metrics("linespace") + T.px(8)
        paper = T.mix_color(ink, "#ffffff", 0.05)
        for k, (i, st, sec) in enumerate(show):
            name = SA.K.step_name(st)
            col = T.mix_color(SA.K.color(st.get("kind")), "#ffffff", 0.18)
            box = K.rr(self, x - T.px(2), y - T.px(2), x + tw + T.px(2), y + th + T.px(2), paper, outline=T.mix_color(ink, "#ffffff", 0.16), r=T.px(5), on=ink)
            im = ImageTk.PhotoImage(SA.section_image(sec, tw - T.px(4), th - T.px(4), paper), master=self)
            self._pics.append(im)
            self.create_image(x + T.px(2), y + T.px(2), image=im, anchor="nw")
            ty = y + th + T.px(9)
            r = T.px(4)
            mid = ty + fs.metrics("linespace") // 2
            K.rr(self, x, mid - r, x + 2 * r, mid + r, col, r=r, on=ink)
            self.create_text(x + 2 * r + T.px(5), ty, text=fit_text(ms, name, tw - 2 * r - T.px(5)), font=fs, fill="#e6e1f2", anchor="nw")
            if k:
                self.create_image(x - gap // 2, y + th // 2, image=I.photo(self, "right", T.px(12), T.ART_MUTED, on=ink))
            self.tiles.append((x - T.px(2), y - T.px(2), x + tw + T.px(2), y + th + T.px(26), i, st, box))
            x += tw + gap

    def _at(self, e):
        return next((t for t in self.tiles if t[0] <= e.x <= t[2] and t[1] <= e.y <= t[3]), None)

    def _light(self, t):
        if t is self._hot:
            return
        ink = T.mix_color(T.CARD, "#ffffff", 0.07) if T.DARK else T.INK_ART
        paper = T.mix_color(ink, "#ffffff", 0.05)
        for q, on in ((self._hot, False), (t, True)):
            if q is not None:
                try:
                    K.rr_set(self, q[6], q[2] - q[0], T.px(TILE_H) + 2 * T.px(2), paper, T.mix_color(SA.K.color(q[5].get("kind")), "#ffffff", 0.3) if on else T.mix_color(ink, "#ffffff", 0.16), r=T.px(5), on=ink)
                except tk.TclError:
                    pass
        self._hot = t
        self._tip_text = self._tip0 if t is None else f"第 {t[4] + 1} 步：{SA.K.step_name(t[5])}。點一下：到時間軸的這一步，看參數、照片"

    def _move(self, e):
        self._light(self._at(e))

    def _click(self, e):
        t = self._at(e)
        if t is not None and self.on_step:
            return self.on_step(t[5])
        if self.on_click:
            self.on_click()
