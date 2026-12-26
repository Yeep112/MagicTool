"""小視窗的表單（v0.119.0）：一組一組的欄位——左邊名稱、右邊欄位（跟著視窗變寬）、下面一行說明（自己換行）。

以前每個視窗各排各的：⚙ 樣品設定的欄位寫死 58 個字寬，視窗打開只有 420 點，右邊的「選…」整個看不到，也不能左右捲。

    f = Form(sf.body, KEY)
    f.group("☁ 試算表", "選用")
    f.entry("網址", var, "貼瀏覽器上的網址", button=ttk.Button(f.box, text="選…", …))
    f.add(某個元件)            # 放在右邊那一欄
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import icons as I
from . import theme as T
from .widgets import WrapRow, fit_label


def button_row(parent, close, main=None, tools=(), prefix="Neutral.", close_text="關閉"):
    """小視窗最下面那一排（v0.119）：不常用的靠左，主要的和「關閉」靠右；視窗窄時換行，不會剩「關閉」自己掉在第二行中間。
    main / tools = (文字, 指令)。→ (那一排, 主要的按鈕, [工具的按鈕])"""
    row = WrapRow(parent, bg=str(parent.cget("bg")), padx=T.px(6), pady=T.px(4))
    ts = [row.add(ttk.Button(row, text=t, style=f"{prefix}Small.TButton", command=c)) for t, c in tools]
    m = row.add(ttk.Button(row, text=main[0], style=f"{prefix}Accent.TButton", command=main[1]), side="right") if main else None
    row.add(ttk.Button(row, text=close_text, style=f"{prefix}Ghost.TButton", command=close), side="right")
    return row, m, ts


class EmptyNote(tk.Canvas):
    """清單是空的時候：一個淡色的圓圖示、一句標題、一句怎麼開始（以前是一大片空白）。"""

    def __init__(self, parent, icon, title, text, key=None, width=380):
        from tkinter import font as tkfont
        bg = I.hexof(parent, parent.cget("bg"))
        w, s = T.px(width), T.px(54)
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, width=w, height=10)
        from .skin import rr
        a = T.accent(key) if key else {"main": T.CHECK_ON}
        soft = T.mix_color(a["main"], bg, 0.86)
        rr(self, (w - s) // 2, 1, (w - s) // 2 + s, 1 + s, soft, r=s // 2)
        self.create_image(w // 2, 1 + s // 2, image=I.photo(self, icon, T.px(26), a["main"], on=soft))
        f = tkfont.Font(root=self, font=T.font(11, "bold"))
        y = s + T.px(10)
        self.create_text(w // 2, y, text=title, font=f, fill=T.TEXT, anchor="n", width=w, justify="center")
        y += f.metrics("linespace") + T.px(4)
        it = self.create_text(w // 2, y, text=text, font=T.font(9), fill=T.MUTED, anchor="n", width=w - T.px(8), justify="center")
        self.configure(height=self.bbox(it)[3] + T.px(2))


class GroupHead(tk.Canvas):
    """一組的標題：小圖示＋粗體字＋小字備註，後面一條淡淡的線到底。"""

    def __init__(self, parent, text, key=None, note="", bg=None):
        from tkinter import font as tkfont
        self.text, self.note, self.key = text, note, key
        self._f = tkfont.Font(root=parent, font=T.font(10, "bold"))
        self._f2 = tkfont.Font(root=parent, font=T.font(8))
        self._w0 = 0
        super().__init__(parent, bg=bg or parent.cget("bg"), highlightthickness=0, bd=0, width=T.px(120), height=self._f.metrics("linespace") + T.px(6))
        self.bind("<Configure>", self._draw, add="+")

    def cget(self, k):
        return self.text if k == "text" else super().cget(k)       # 字是畫的：說明對照、測試照樣讀得到（和 DialogHead 一樣）

    def _draw(self, e=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w == self._w0 or w < T.px(40):
            return
        self._w0 = w
        self.delete("all")
        name, rest = I.split(self.text)
        ink = T.accent(self.key)["text"] if self.key else T.TEXT
        x, cy = 0, h // 2
        if name:
            s = T.px(15)
            self.create_image(x + s // 2 + 1, cy, image=I.photo(self, name, s, ink, on=str(self.cget("bg"))))
            x += s + T.px(7)
        t = rest if name else self.text
        self.create_text(x, cy, text=t, font=self._f, fill=ink, anchor="w")
        x += self._f.measure(t) + T.px(8)
        if self.note and x + self._f2.measure(self.note) < w:
            self.create_text(x, cy, text=self.note, font=self._f2, fill=T.MUTED, anchor="w")
            x += self._f2.measure(self.note) + T.px(8)
        if x < w - T.px(12):
            self.create_line(x, cy, w, cy, fill=T.BORDER)


class Form:
    """欄位排在 box 裡（grid：0 = 名稱、1 = 欄位、2 = 旁邊的按鈕）。"""

    def __init__(self, box, key=None):
        self.box, self.key, self.r = box, key, 0
        self.bg = str(box.cget("bg"))
        box.columnconfigure(1, weight=1)

    def group(self, text, note=""):
        g = GroupHead(self.box, text, self.key, note, self.bg)
        g.grid(row=self.r, column=0, columnspan=3, sticky="ew", pady=(T.px(16) if self.r else 0, T.px(4)))
        self.r += 1
        return g

    def label(self, text):
        tk.Label(self.box, text=text, bg=self.bg, fg=T.TEXT, font=T.font(10), anchor="w").grid(row=self.r, column=0, sticky="w", pady=T.px(3), padx=(0, T.px(12)))

    def hint(self, text, indent=0, fg=None):
        """欄位下面的說明：跟著寬度換行。"""
        lab = fit_label(tk.Label(self.box, text=text, bg=self.bg, fg=fg or T.MUTED, font=T.font(8), anchor="w", justify="left"))
        lab.grid(row=self.r, column=1, columnspan=2, sticky="ew", padx=(indent, 0), pady=(0, T.px(3)))
        self.r += 1
        return lab

    def add(self, widget, label="", hint="", button=None, stretch=False):
        """一列：widget 放右邊那一欄（stretch = 跟著變寬），button 放在它旁邊。"""
        if label:
            self.label(label)
        widget.grid(row=self.r, column=1, columnspan=1 if button is not None else 2, sticky="ew" if stretch else "w", pady=T.px(3))
        if button is not None:
            button.grid(row=self.r, column=2, padx=(T.px(6), 0), pady=T.px(3))
        self.r += 1
        if hint:
            self.hint(hint)
        return widget

    def entry(self, label, var, hint="", button=None, width=20, **kw):
        """輸入框：最少 width 個字寬，視窗多寬就多寬。"""
        return self.add(ttk.Entry(self.box, textvariable=var, width=width, **kw), label, hint, button, stretch=True)

    def check(self, text, var, hint="", style="Neutral.TCheckbutton"):
        """勾選＋下面的說明（勾選框的字不會換行，長的放說明）。"""
        c = ttk.Checkbutton(self.box, text=text, variable=var, style=style)
        c.grid(row=self.r, column=1, columnspan=2, sticky="w", pady=(T.px(6), 0))
        self.r += 1
        if hint:
            self.hint(hint, indent=T.px(22))
        return c


__all__ = ["Form", "GroupHead", "EmptyNote", "button_row"]
