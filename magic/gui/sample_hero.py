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


# ---------------------------------------------------------------------------------------------- 點了一步：這一步改了什麼（v0.118.0）
class StepBand(tk.Canvas):
    """這一步的剖面（新加的照原色、以前的變淡、蝕刻掉的畫虛線）＋一句話，右邊可以直接看上一步、下一步。"""
    H = 112

    def __init__(self, parent, rec, i, on_step=None):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, bd=0, height=T.px(self.H), width=T.px(200), takefocus=0)
        self.steps, self.i, self.on_step = (rec or {}).get("steps") or [], i, on_step
        self.ch = SA.change(rec, i)
        self.boxes, self._hot, self._drawn = [], None, None
        self._tip_text = self._tip0 = "這一步之後的剖面（照紀錄畫的示意圖，不照比例）：亮的是這一步加的，淡的是以前就有的，虛線是這一步蝕刻掉的"
        self.bind("<Configure>", self._draw, add="+")
        self.bind("<Motion>", lambda e: self._light(self._at(e)))
        self.bind("<Leave>", lambda e: self._light(None))
        self.bind("<Button-1>", self._click)

    def says(self):
        """一句話：這一步對剖面做了什麼。"""
        add = "、".join(m for m, _c in self.ch["added"])
        if add and self.ch["removed"]:
            return f"蝕刻掉一部分，再加上 {add}"
        return f"加上 {add}" if add else "蝕刻掉一部分" if self.ch["removed"] else "剖面沒有變"

    def _draw(self, e=None):
        from PIL import ImageTk
        W, H = self.winfo_width(), T.px(self.H)
        if W == self._drawn or W < T.px(120):
            return
        self._drawn = W
        ink = T.mix_color(T.CARD, "#ffffff", 0.07) if T.DARK else T.INK_ART
        self.delete("all")
        self.boxes, self._hot = [], None
        K.rr(self, 0, 0, W, H, ink, r=T.px(10))
        art = int(min(W * 0.5, T.px(300)))
        self._img = ImageTk.PhotoImage(SA.step_image(self.ch, self.i, art - T.px(12), H - T.px(12), ink), master=self)
        self.create_image(T.px(6), T.px(6), image=self._img, anchor="nw")
        from tkinter import font as tkfont
        fb, f = tkfont.Font(root=self, font=T.font(11, "bold")), tkfont.Font(root=self, font=T.font(9))
        self._fonts = (fb, f)
        mb, m = char_measure(fb.measure), char_measure(f.measure)
        x, room, y = art + T.px(10), W - art - T.px(22), T.px(14)
        self.create_text(x, y, text=fit_text(m, f"第 {self.i + 1} 步，共 {len(self.steps)} 步", room), font=f, fill=T.ART_MUTED, anchor="nw")
        y += f.metrics("linespace") + T.px(3)
        self.create_text(x, y, text=fit_text(mb, self.says(), room), font=fb, fill="#ffffff", anchor="nw")
        y = H - T.px(12) - f.metrics("linespace") - T.px(6)
        bh, half = f.metrics("linespace") + T.px(8), (room - T.px(8)) // 2
        named = half >= T.px(80)                              # 很窄就只有箭頭（停上去有名字）
        for k, (j, icon) in enumerate(((self.i - 1, "left"), (self.i + 1, "right"))):
            if not 0 <= j < len(self.steps):
                continue
            t = fit_text(m, SA.K.step_name(self.steps[j]), half - T.px(34)) if named else ""
            bw = m(t) + T.px(34 if t else 26)
            x0 = x if k == 0 else x + T.px(8) + (self.boxes[0][2] - self.boxes[0][0] if self.boxes else 0)
            fill = T.mix_color(ink, "#ffffff", 0.13)
            box = K.rr(self, x0, y, x0 + bw, y + bh, fill, r=T.px(6), on=ink)
            self.create_image(x0 + (T.px(13) if k == 0 else bw - T.px(13)), y + bh // 2, image=I.photo(self, icon, T.px(13), "#ffffff", on=fill))
            if t:
                self.create_text(x0 + (T.px(24) if k == 0 else T.px(10)), y + bh // 2, text=t, font=f, fill="#ffffff", anchor="w")
            self.boxes.append((x0, y, x0 + bw, y + bh, j, box, fill))

    def _at(self, e):
        return next((b for b in self.boxes if b[0] <= e.x <= b[2] and b[1] <= e.y <= b[3]), None)

    def _light(self, b):
        if b is not self._hot:
            self._hot = b
            self.configure(cursor="hand2" if b else "")
            self._tip_text = self._tip0 if b is None else f"到第 {b[4] + 1} 步：{SA.K.step_name(self.steps[b[4]])}"

    def _click(self, e):
        b = self._at(e)
        if b is not None and self.on_step:
            self.on_step(self.steps[b[4]])
