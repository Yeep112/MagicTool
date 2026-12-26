"""小視窗的標題列（v0.114.0）：每個視窗同一種樣子——深色圓角的一條，左邊圖示＋標題（和一句說明），右邊是薄片的圖慢慢淡出。

以前每個視窗各做各的（有的只有粗體字、有的一整條主色、有的沒有標題）。用法和 Label / Frame 一樣：
    DialogHead(self, "＋ 新樣品", KEY).pack(fill="x")
    head = DialogHead(self, "▥ 整批跑", KEY); ttk.Button(head, text="關閉", style="Header.TButton").pack(side="right")
標題最前面的符號會換成畫出來的圖示。視窗很矮時自動變窄，把高度留給內容。"""
from __future__ import annotations

import tkinter as tk

from . import icons as I
from . import skin as K
from . import theme as T

TALL, SHORT = 48, 36
_ART = {}


def ink():
    """底色：深色標頭的外觀用標頭的顏色；標頭是白的（A）用小圖的深色底。"""
    r, g, b = (int(T.HEADER[i:i + 2], 16) for i in (1, 3, 5))
    return T.HEADER if 0.3 * r + 0.59 * g + 0.11 * b < 110 else T.INK_ART


def _band(w, h, color, outer, art_w, r):
    """整條標題列的底（一張不透明的圖）：圓角、右邊的薄片往左淡出。→ PIL（RGB）"""
    k = (w, h, color, outer, art_w)
    if k not in _ART:
        from PIL import Image

        from . import art
        from .colors import to_rgb
        im = Image.new("RGB", (w, h), to_rgb(color))
        if art_w > 8:
            pic = art.hero(art_w * 2, h * 3).crop((art_w, h, art_w * 2, h * 2))
            fade = Image.linear_gradient("L").rotate(90).resize((art_w, h)).point(lambda v: int(min(255, max(0, v - 24) * 1.1)))
            im.paste(pic, (w - art_w, 0), fade)
        base = Image.new("RGB", (w, h), to_rgb(outer))
        base.paste(im, (0, 0), K.pil_rr(w, h, r, "#000000", "").getchannel("A"))
        if len(_ART) > 24:
            _ART.clear()
        _ART[k] = base
    return _ART[k]


def add_head(win, text, key=None, sub="", icon="", before=None):
    """在小視窗最上面加標題列（v0.120：Flake 的小視窗也統一）。before = 已經排好的內容（標題要排在它前面）。→ 標題"""
    h = DialogHead(win, text, key, sub=sub, icon=icon)
    h.pack(side="top", fill="x", pady=(0, T.px(8)), **({"before": before} if before is not None else {}))
    return h


class DialogHead(tk.Canvas):
    def __init__(self, parent, text, key=None, sub="", outer=None, icon=""):
        self._ink, self.icon = ink(), icon
        super().__init__(parent, bg=self._ink, highlightthickness=0, bd=0, height=T.px(TALL), width=T.px(120))
        self.pack_propagate(False)
        self.text, self.sub, self.key = text, sub, key
        self._out = outer or str(parent.cget("bg"))
        self._size = None
        self._fonts = None
        self.bind("<Configure>", self._draw, add="+")
        self.winfo_toplevel().bind("<Configure>", self._fit, add="+")

    def winfo_class(self):
        return "Frame"                                       # 排版檢查：裡面的按鈕照一般的框檢查，不當成「捲得到」

    def configure(self, cnf=None, **kw):
        if "text" in kw or "sub" in kw:
            self.text, self.sub = kw.pop("text", self.text), kw.pop("sub", self.sub)
            self._size = None
            self.after_idle(self._draw)
            if not kw and not cnf:
                return None
        return super().configure(cnf, **kw)

    config = configure

    def cget(self, k):
        return self.text if k == "text" else super().cget(k)

    def _fit(self, e):
        try:
            if e.widget is not self.winfo_toplevel():
                return
            want = T.px(TALL if e.height >= T.px(420) else SHORT)
            if int(float(super().cget("height"))) != want:
                super().configure(height=want)
        except tk.TclError:
            pass

    def _draw(self, e=None):
        from tkinter import font as tkfont

        from PIL import ImageTk

        from ..core.panes import fit_text
        try:
            w, h = self.winfo_width(), self.winfo_height()
        except tk.TclError:
            return
        if (w, h) == self._size or w < T.px(40) or h < 10:
            return
        self._size = (w, h)
        if self._fonts is None:
            self._fonts = (tkfont.Font(root=self, font=T.font(12, "bold")), tkfont.Font(root=self, font=T.font(9)))
        f1, f2 = self._fonts
        self.delete("all")
        used = sum(c.winfo_reqwidth() + T.px(16) for c in self.pack_slaves())      # 右邊的按鈕
        aw = int(min(w * 0.42, T.px(320)))
        aw = aw if aw > T.px(60) and not used else 0
        self._im = ImageTk.PhotoImage(_band(w, h, self._ink, self._out, aw, T.px(10)), master=self)
        self.create_image(0, 0, image=self._im, anchor="nw")
        name, rest = (self.icon, self.text) if self.icon else I.split(self.text)
        x, s = T.px(10), h - T.px(18)
        if name:
            main = T.accent(self.key)["main"] if self.key else T.CHECK_ON
            K.rr(self, x, T.px(9), x + s, T.px(9) + s, main, r=T.px(7), on=self._ink)
            self.create_image(x + s / 2, h / 2, image=I.photo(self, name, max(T.px(12), int(s * 0.58)), "#ffffff", on=main))
            x += s + T.px(10)
        room = w - x - used - T.px(12)
        t = fit_text(f1.measure, rest if name else self.text, room)
        self.create_text(x, h / 2, text=t, font=f1, fill="#ffffff", anchor="w")
        x1 = x + f1.measure(t) + T.px(12)
        left = (w - aw * 0.6 if aw else w - used - T.px(12)) - x1
        if self.sub and left > T.px(70):
            self.create_text(x1, h / 2, text=fit_text(f2.measure, self.sub, left), font=f2, fill=T.ART_MUTED, anchor="w")
