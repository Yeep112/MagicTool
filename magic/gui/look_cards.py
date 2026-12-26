"""設定 → 外觀：用看的選（v0.119.0）。以前是文字下拉選單，選之前不知道長什麼樣子，還要重新開啟才看得到。

  ThemeCards    四種外觀各一張小小的主視窗（真的用那種外觀的顏色畫）
  PaletteCards  每一組曲線配色各一張小圖（照順序疊幾條曲線，看得出來分不分得開）

都是一個 Canvas：點一張就選；鍵盤 Tab 移過來、← → 換。選到的外框粗一點、右上角打勾。
"""
from __future__ import annotations

import functools
import tkinter as tk

from . import icons as I
from . import theme as T

NOTES = {"D": "hBN\u00a0薄片的干涉色", "A": "白色標頭，最清爽", "B": "深藍標頭", "C": "晚上看比較不刺眼；圖表維持淺色"}


def _rgb(c):
    from .colors import to_rgb
    return to_rgb(c)


def _down(im, w, h):
    from PIL import Image
    return im.resize((w, h), getattr(getattr(Image, "Resampling", Image), "LANCZOS"))


@functools.lru_cache(maxsize=16)
def theme_image(key, w, h):
    """這種外觀的主視窗縮小成 w×h → PIL 圖（標頭、分頁、左邊清單、右邊一張圖）。"""
    from PIL import Image, ImageDraw

    from ..core import film
    s = 3
    W, H = w * s, h * s
    t = T.THEMES[key]
    im = Image.new("RGB", (W, H), _rgb(t["BG"]))
    d = ImageDraw.Draw(im)
    main = T._deep(film.hex_at(T.FILM_NM["PPMS"])) if key == "D" else "#2563eb"
    hh = int(H * 0.17)
    d.rectangle([0, 0, W, hh], fill=_rgb(t["HEADER"]))
    if key == "D":                                            # 標頭下面那條干涉色
        for x in range(0, W, s):
            d.rectangle([x, hh, x + s, hh + 1.6 * s], fill=_rgb(film.hex_at(300.0 * x / W)))
    else:
        d.line([0, hh, W, hh], fill=_rgb(t["BORDER"]), width=s)
    m = hh * 0.24
    d.rounded_rectangle([m, m, hh - m, hh - m], radius=2 * s, fill=_rgb(main))
    x = hh + W * 0.05
    for k in range(3):                                        # 分頁：第二個是選到的
        tw = W * (0.13 if k == 1 else 0.10)
        if k == 1 and t["TAB_STYLE"] == "pill":
            d.rounded_rectangle([x, hh * 0.2, x + tw, hh * 0.8], radius=2 * s, fill=_rgb(main))
            d.rounded_rectangle([x + tw * 0.2, hh * 0.45, x + tw * 0.8, hh * 0.55], radius=s, fill=(255, 255, 255))
        else:
            c = main if k == 1 else t["HEADER_MUTED"]
            d.rounded_rectangle([x + tw * 0.12, hh * 0.45, x + tw * 0.88, hh * 0.55], radius=s, fill=_rgb(c))
            if k == 1:
                d.rectangle([x + tw * 0.05, hh - 1.6 * s, x + tw * 0.95, hh], fill=_rgb(main))
        x += tw + W * 0.025
    top, g, r = hh + H * 0.075, W * 0.03, 3 * s
    lx, rx, by = W * 0.36, W - g, H - H * 0.07

    def card(x0, y0, x1, y1):
        d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=_rgb(t["BORDER"]))
        d.rounded_rectangle([x0 + s * 0.7, y0 + s * 0.7, x1 - s * 0.7, y1 - s * 0.7], radius=r - 1, fill=_rgb(t["CARD"]))
    card(g, top, lx, by)
    card(lx + g * 0.8, top, rx, by)
    y, rh = top + H * 0.055, (by - top) * 0.135
    for k in range(6):                                        # 清單
        if y + rh > by - s * 2:
            break
        if k == 1:
            d.rounded_rectangle([g + 2.4 * s, y - rh * 0.12, lx - 2.4 * s, y + rh * 0.92], radius=1.4 * s, fill=_rgb(T.mix(main, t["CARD"], 0.82)))
        c = main if k == 1 else t["MUTED"] if k else t["TEXT"]
        wd = (0.62, 0.50, 0.66, 0.42, 0.58, 0.5)[k]
        d.rounded_rectangle([g + 4.6 * s, y + rh * 0.28, g + 4.6 * s + (lx - g - 9 * s) * wd, y + rh * 0.52], radius=s, fill=_rgb(c))
        y += rh
    px0, py0 = lx + g * 0.8 + 5 * s, top + H * 0.055
    d.rounded_rectangle([px0, py0 + s, px0 + W * 0.17, py0 + 3.2 * s], radius=s, fill=_rgb(t["TEXT"]))
    d.rounded_rectangle([rx - 5 * s - W * 0.12, py0, rx - 5 * s, py0 + 4.6 * s], radius=1.6 * s, fill=_rgb(main))
    fy0, fy1, fx1 = py0 + 9 * s, by - 5 * s, rx - 5 * s      # 圖表：四種外觀都是淺色的
    if t["DARK"]:
        d.rounded_rectangle([px0 - 1.6 * s, fy0 - 1.8 * s, fx1 + 1.6 * s, fy1 + 1.6 * s], radius=2 * s, fill=(255, 255, 255))
    for k in (1, 2, 3):
        yy = fy1 + (fy0 - fy1) * k / 3.6
        d.line([px0, yy, fx1, yy], fill=(231, 233, 240), width=max(1, s // 2))
    d.line([px0, fy0, px0, fy1, fx1, fy1], fill=(130, 138, 152), width=max(1, s // 2 + 1))
    pts = []
    for k in range(41):
        u = k / 40
        v = 0.05 + 0.66 / (1 + 2.718281828 ** (-(u - 0.34) * 26)) + 0.24 * max(0.0, u - 0.34)
        pts.append((px0 + (fx1 - px0) * u, fy1 + (fy0 - fy1) * v))
    d.line(pts, fill=_rgb(main), width=int(1.5 * s), joint="curve")
    return _down(im, w, h)


@functools.lru_cache(maxsize=16)
def palette_image(colors, w, h):
    """一組配色的小圖：照順序幾條曲線（白底，和真的圖一樣）→ PIL 圖。"""
    import math

    from PIL import Image, ImageDraw
    s = 3
    W, H = w * s, h * s
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    n = min(len(colors), 7)
    x0, x1 = 5 * s, W - 5 * s
    for k in reversed(range(n)):
        base = H * (0.90 - 0.66 * k / max(n - 1, 1))
        pts = []
        for i in range(49):
            u = i / 48
            pts.append((x0 + (x1 - x0) * u, base - H * 0.17 * math.exp(-((u - 0.32 - 0.055 * k) / 0.085) ** 2)))
        d.line(pts, fill=_rgb(colors[k]), width=int(1.7 * s), joint="curve")
    return _down(im, w, h)


class _Cards(tk.Canvas):
    """一排可以點的卡片（放不下就換行）。items = [(值, 名稱, 說明)]；var = 選到的值（StringVar）。"""
    W, H = 150, 94

    def __init__(self, parent, items, var, say=""):
        self.items, self.var, self._hot, self._cols = list(items), var, None, 0
        bg = str(parent.cget("bg"))
        self.w, self.h, self.gap = T.px(self.W), T.px(self.H), T.px(12)
        self.f, self.fs = T.font(9, "bold"), T.font(8)
        from tkinter import font as tkfont
        self.line = tkfont.Font(font=self.f).metrics("linespace")
        self.line2 = tkfont.Font(font=self.fs).metrics("linespace")
        self.cell = self.h + T.px(6) + self.line + (self.line2 * 2 if any(x[2] for x in self.items) else 0) + T.px(8)
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, cursor="hand2", takefocus=1, width=self.w * 2 + self.gap + T.px(4), height=self.cell)
        self._tip_text = say
        self.bind("<Configure>", lambda e: self.redraw(), add="+")
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", lambda e: self._light(self.at(e.x, e.y)))
        self.bind("<Leave>", lambda e: self._light(None))
        for seq, step in (("<Left>", -1), ("<Right>", 1), ("<Up>", -1), ("<Down>", 1)):
            self.bind(seq, lambda e, s=step: self._step(s))
        for seq in ("<FocusIn>", "<FocusOut>"):
            self.bind(seq, lambda e: self.redraw(True), add="+")
        self._trace = var.trace_add("write", lambda *a: self.redraw(True))

    def picture(self, value):
        raise NotImplementedError

    def cget(self, k):
        return "、".join(x[1] for x in self.items) if k == "text" else super().cget(k)

    def place(self, k):
        c = max(self._cols, 1)
        return T.px(2) + (k % c) * (self.w + self.gap), T.px(2) + (k // c) * self.cell

    def at(self, x, y):
        for k, it in enumerate(self.items):
            x0, y0 = self.place(k)
            if x0 <= x <= x0 + self.w and y0 <= y <= y0 + self.cell - T.px(8):
                return it[0]
        return None

    def redraw(self, force=False):
        from PIL import ImageTk

        from .skin import rr
        try:
            W = self.winfo_width()
        except tk.TclError:
            return
        if W < self.w:
            return
        cols = max(1, min(len(self.items), (W + self.gap - T.px(4)) // (self.w + self.gap)))
        if cols == self._cols and not force:
            return
        self._cols = cols
        rows = -(-len(self.items) // cols)
        self.configure(height=rows * self.cell + T.px(2))
        self.delete("all")
        self._ims = getattr(self, "_ims", {})
        bg, cur = str(self.cget("bg")), self.var.get()
        try:
            focus = self.focus_get() is self
        except (KeyError, tk.TclError):
            focus = False
        for k, (value, name, note) in enumerate(self.items):
            x, y = self.place(k)
            on, hot = value == cur, value == self._hot
            b = T.px(2) if on else 1
            rr(self, x - b, y - b, x + self.w + b, y + self.h + b, T.CHECK_ON if on else (T.MUTED if hot or (focus and on) else T.BORDER), r=T.px(7), on=bg)
            if (value, on) not in self._ims:
                self._ims[value, on] = ImageTk.PhotoImage(_card(self.picture(value), T.px(6), on), master=self)
            self.create_image(x, y, image=self._ims[value, on], anchor="nw")
            ty = y + self.h + T.px(6)
            self.create_text(x, ty, text=name, font=self.f, fill=T.TEXT if on or hot else T.MUTED, anchor="nw", width=self.w)
            if note:
                self.create_text(x, ty + self.line, text=note, font=self.fs, fill=T.MUTED, anchor="nw", width=self.w)

    def _light(self, v):
        if v != self._hot:
            self._hot = v
            self.redraw(True)

    def _click(self, e):
        self.focus_set()
        v = self.at(e.x, e.y)
        if v is not None:
            self.var.set(v)

    def _step(self, s):
        vals = [x[0] for x in self.items]
        k = vals.index(self.var.get()) if self.var.get() in vals else 0
        self.var.set(vals[(k + s) % len(vals)])
        return "break"

    def destroy(self):
        try:
            self.var.trace_remove("write", self._trace)
        except (tk.TclError, AttributeError):
            pass
        super().destroy()


def _card(im, r, on):
    """四個角切成圓的（角落補外框的顏色；不用透明，Tk 畫起來才快）；選到的右上角打勾。"""
    from PIL import Image

    from .skin import pil_rr
    base = Image.new("RGB", im.size, _rgb(T.CHECK_ON if on else T.BORDER))
    base.paste(im, (0, 0), pil_rr(im.width, im.height, r, "#000000", "").getchannel("A"))
    if on:
        s, m = T.px(18), T.px(5)
        at = (im.width - s - m, m)
        disc = pil_rr(s, s, s // 2, T.CHECK_ON, "#ffffff", max(1, T.px(1)))
        base.paste(disc, at, disc)
        tick = I.image("check", T.px(12), "#ffffff")
        base.paste(tick, (at[0] + (s - tick.width) // 2, at[1] + (s - tick.height) // 2), tick)
    return base


class ThemeCards(_Cards):
    """四種外觀。值 = T.theme_choices() 的名稱（和以前的下拉選單一樣，存檔的程式不用改）。"""

    def __init__(self, parent, var):
        self.keys = {label: k for label, k in T.theme_choices()}
        super().__init__(parent, [(label, label, NOTES.get(k, "")) for label, k in T.theme_choices()], var,
                         "整個軟體的配色（點一張就選；重新開啟後套用）")

    def picture(self, value):
        return theme_image(self.keys[value], self.w, self.h)


class PaletteCards(_Cards):
    """曲線配色。"""
    W, H = 150, 62

    def __init__(self, parent, var, palettes):
        self.pal = {k: tuple(v) for k, v in palettes.items()}
        super().__init__(parent, [(k, k, "") for k in palettes], var, "好幾條曲線疊在一起時照這個順序上色（點一張就選）")

    def picture(self, value):
        return palette_image(self.pal[value], self.w, self.h)


__all__ = ["ThemeCards", "PaletteCards", "theme_image", "palette_image"]
