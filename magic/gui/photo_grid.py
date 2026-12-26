"""樣品步驟的照片格（v0.119.0）：一張畫布畫全部的縮圖，寬度多少就排幾欄。

以前固定三欄、每張照片三個元件：視窗窄的時候第三張在外面，也不能左右捲（v0.119 的排版檢查才抓到）。
每一格的介面和 Label 一樣（cget("text")、configure(text=…, image=…)、winfo_exists()），載入縮圖的程式不用改。
"""
from __future__ import annotations

import os
import tkinter as tk

from . import theme as T


class Cell:
    """一格：用起來像 Label。"""

    def __init__(self, grid, path, name):
        self.g, self.path, self.name = grid, path, name
        self.text, self.fg, self.image = "…", T.FAINT, None

    def winfo_exists(self):
        try:
            return bool(self.g.winfo_exists())
        except tk.TclError:
            return False

    def cget(self, k):
        return self.text if k == "text" else ""

    def configure(self, **kw):
        self.text, self.fg, self.image = kw.get("text", self.text), kw.get("fg", self.fg), kw.get("image", self.image)
        self.g.draw_cell(self.path)

    config = configure


class PhotoGrid(tk.Canvas):
    def __init__(self, parent, items, size, on_open, key=None):
        """items = [(資料夾, 路徑)]；size = 縮圖的大小（px）；on_open(路徑, 資料夾)"""
        super().__init__(parent, bg=str(parent.cget("bg")), highlightthickness=0, bd=0, width=T.px(200), height=10, takefocus=0)
        self.items, self.size, self.on_open, self.key = list(items), size, on_open, key
        self.cells = {p: Cell(self, p, os.path.basename(p)) for _f, p in self.items}
        self.cols, self._hot, self.at = 0, None, {}
        from .canvas_rows import MFont
        self._f = MFont(root=self, font=T.font(8))
        self.gap, self.cap = T.px(8), self._f.metrics("linespace") + T.px(6)
        self.bind("<Configure>", lambda e: self.layout(), add="+")
        self.bind("<Motion>", lambda e: self._light(self.hit(e)))
        self.bind("<Leave>", lambda e: self._light(None))
        self.bind("<Button-1>", self._click)

    def layout(self):
        w, h = self.size
        W = self.winfo_width()
        cols = max(1, min(len(self.items), (W + self.gap) // (w + self.gap)))
        if W <= 1 or cols == self.cols:
            return
        self.cols = cols
        self.at = {p: ((k % cols) * (w + self.gap), (k // cols) * (h + self.cap + self.gap)) for k, (_f, p) in enumerate(self.items)}
        self.configure(height=-(-len(self.items) // cols) * (h + self.cap + self.gap))
        self.delete("all")
        for p in self.at:
            self.draw_cell(p)

    def draw_cell(self, path):
        from ..core.panes import fit_middle
        from .skin import rr
        if path not in self.at:
            return
        try:
            c, (x, y), (w, h), tag = self.cells[path], self.at[path], self.size, f"c{list(self.at).index(path)}"
            self.delete(tag)
            hot = path == self._hot
            edge = T.accent(self.key)["main"] if hot and self.key else T.BORDER
            if c.image:
                self.create_image(x + w // 2, y + h // 2, image=c.image, tags=(tag,))
                self.create_rectangle(x, y, x + w - 1, y + h - 1, outline=edge, width=2 if hot else 1, tags=(tag,))
            else:
                rr(self, x, y, x + w, y + h, T.SUBTLE, edge, r=T.px(6), tags=(tag,))
                self.create_text(x + w // 2, y + h // 2, text=c.text, font=self._f, fill=c.fg, width=w - T.px(10), justify="center", tags=(tag,))
            self.create_text(x, y + h + T.px(3), text=fit_middle(self._f.measure, c.name, w), font=self._f, fill=T.TEXT if hot else T.MUTED, anchor="nw", tags=(tag,))
        except tk.TclError:
            pass

    def hit(self, e):
        w, h = self.size
        return next((p for p, (x, y) in self.at.items() if x <= e.x <= x + w and y <= e.y <= y + h + self.cap), None)

    def _light(self, p):
        if p != self._hot:
            old, self._hot = self._hot, p
            for q in (old, p):
                if q is not None:
                    self.draw_cell(q)
            self.configure(cursor="hand2" if p else "")
            self._tip_text = f"{os.path.basename(p)}（{next(f for f, q in self.items if q == p)}）：點一下放大" if p else ""

    def _click(self, e):
        p = self.hit(e)
        if p is not None:
            self.on_open(p, next(f for f, q in self.items if q == p))


__all__ = ["PhotoGrid"]
