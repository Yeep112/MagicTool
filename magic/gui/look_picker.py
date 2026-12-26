"""圖表樣式的選擇（v0.116.0）：每一種樣子一張小圖，點一張就換（以前是文字下拉選單，選之前不知道差在哪裡）。

放在 FormFlow 的那一列裡：平常由 FormFlow 用 paint() 把它畫在自己的畫布上（不多一個元件），滑鼠移過去才是這個元件本身。
小圖畫的是真的差別：清爽只有左、下兩條軸＋淡格線；期刊四邊有框、刻度朝內、沒有格線；經典是 v0.113 以前的樣子。
"""
from __future__ import annotations

import functools
import tkinter as tk

from . import theme as T

W, H, GAP = 50, 32, 6                     # 一張小圖（100% 縮放時）
TIPS = {"清爽": "只留左、下兩條軸，淡淡的格線", "期刊": "四邊有框、刻度朝內、沒有格線（投稿用）", "經典": "v0.113 以前的樣子"}


@functools.lru_cache(maxsize=60)
def mini(look, w, h, color, line, on, picked):
    """這種樣子的小圖 → PIL 圖。圖本身一律白底（和真的圖一樣）；picked = 選到的，框粗一點、用這一頁的顏色。"""
    from PIL import Image, ImageDraw

    from .colors import to_rgb
    s = 4
    im = Image.new("RGB", (w * s, h * s), to_rgb(on))
    d = ImageDraw.Draw(im)
    b = (2.0 if picked else 1.0) * s * w / W
    d.rounded_rectangle([0, 0, w * s - 1, h * s - 1], radius=5 * s * w / W, fill=to_rgb(line))
    d.rounded_rectangle([b, b, w * s - 1 - b, h * s - 1 - b], radius=(5 * s * w / W) - b, fill=(255, 255, 255))
    x0, x1, y0, y1 = 0.17 * w * s, 0.88 * w * s, 0.18 * h * s, 0.78 * h * s
    ink, grid = (75, 85, 99), (226, 231, 238)
    lw = max(1, int(round(0.9 * s * w / W)))
    if look != "期刊":
        for k in (1, 2, 3):
            x = x0 + (x1 - x0) * k / 4
            d.line([x, y0, x, y1], fill=grid, width=lw)
        for k in (1, 2):
            y = y1 + (y0 - y1) * k / 3
            d.line([x0, y, x1, y], fill=grid, width=lw)
    n = 40
    pts = []
    for k in range(n + 1):                                    # 超導轉變的樣子
        u = k / n
        v = 0.06 + 0.60 / (1 + 2.718281828 ** (-(u - 0.36) * 26)) + 0.22 * max(0.0, u - 0.36)
        pts.append((x0 + (x1 - x0) * u, y1 + (y0 - y1) * v))
    d.line(pts, fill=to_rgb(color), width=int(round(2.0 * s * w / W)), joint="curve")
    d.line([x0, y0, x0, y1, x1, y1], fill=ink, width=lw)
    if look != "清爽":
        d.line([x0, y0, x1, y0, x1, y1], fill=ink if look == "期刊" else (163, 172, 185), width=lw)
    t = 2.6 * s * w / W * (-1 if look == "清爽" else 1)       # 刻度：清爽朝外，其他朝內
    for k in (1, 2, 3):
        x = x0 + (x1 - x0) * k / 4
        d.line([x, y1, x, y1 - t], fill=ink, width=lw)
        if look == "期刊":
            d.line([x, y0, x, y0 + t], fill=ink, width=lw)
    for k in (1, 2):
        y = y1 + (y0 - y1) * k / 3
        d.line([x0, y, x0 + t, y], fill=ink, width=lw)
        if look == "期刊":
            d.line([x1, y, x1 - t, y], fill=ink, width=lw)
    return im.resize((w, h), getattr(getattr(Image, "Resampling", Image), "LANCZOS"))


class LookPicker(tk.Canvas):
    def __init__(self, parent, looks, var, on_pick, key, bg):
        self.looks, self.var, self.on_pick, self.a, self._bg = list(looks), var, on_pick, T.accent(key), bg
        self._hot = None
        from .canvas_rows import MFont
        self._f = MFont(font=T.font(8))
        self.tw, self.th, self.gap = T.px(W), T.px(H), T.px(GAP)
        self.full_h = self.th + T.px(2) + self._f.metrics("linespace")
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, cursor="hand2",
                         width=len(self.looks) * (self.tw + self.gap) - self.gap, height=self.full_h)
        self._tip_text = self._tip0 = "圖表樣式（每一頁共用，存出來的圖也一樣）：" + "；".join(f"{k} = {TIPS.get(k, '')}" for k in self.looks)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", lambda e: self._light(self.at(e.x)))
        self.bind("<Leave>", lambda e: self._light(None))
        var.trace_add("write", lambda *a: self.redraw())
        self.redraw()

    def at(self, x):
        k = int(x // (self.tw + self.gap))
        return self.looks[k] if 0 <= k < len(self.looks) and x - k * (self.tw + self.gap) <= self.tw else None

    def paint(self, cv, x, y, tags=()):
        """畫在 cv 的 (x, y)：自己、FormFlow 都用這個。"""
        from PIL import ImageTk
        cur = str(self.var.get())
        for k, look in enumerate(self.looks):
            on, hot = look == cur, look == self._hot
            line = self.a["main"] if on else (T.MUTED if hot else T.LINE)
            arg = (look, self.tw, self.th, self.a["main"], line, self._bg, on)
            cache = cv._root().__dict__.setdefault("_magic_looks", {})
            if arg not in cache:
                cache[arg] = ImageTk.PhotoImage(mini(*arg), master=cv._root())
            x0 = x + k * (self.tw + self.gap)
            cv.create_image(x0, y, image=cache[arg], anchor="nw", tags=tags)
            cv.create_text(x0 + self.tw / 2, y + self.th + T.px(2), text=look, font=self._f, fill=self.a["text"] if on else T.MUTED, anchor="n", tags=tags)

    def redraw(self):
        try:
            self.delete("all")
            self.paint(self, 0, 0)
        except tk.TclError:
            pass

    def _light(self, look):
        if look != self._hot:
            self._hot = look
            self._tip_text = f"{look}：{TIPS.get(look, '')}" if look else self._tip0
            self.redraw()

    def _click(self, e):
        look = self.at(e.x)
        if look:
            self.on_pick(look)


__all__ = ["LookPicker", "mini"]
