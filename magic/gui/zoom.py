"""圖的放大縮小：按住 Ctrl（Mac 也可以用 ⌘）+ 滑鼠滾輪，以滑鼠指的地方為中心放大 / 縮小。

- install_mpl_zoom(canvas)：matplotlib 的圖（PPMS、SQUID、Raman、AFM、樣品示意圖…），每個子圖各自縮放；
  縮回原本的範圍就停住（= 回到整張）。對數座標也可以。
- ZoomImage：照片（OM、AFM 照片…）：Ctrl + 滾輪（或直接滾輪）放大縮小、拖曳移動、連點兩下回到整張。
- wheel_under_pointer(widget, handler)：Windows 的滾輪事件只會送到「有焦點」的元件；
  這個讓滑鼠指著就能用（不用先點一下）。
- is_zoom_wheel(event)：這次滾輪有沒有按住 Ctrl / ⌘（捲動區塊看到就不要捲，讓給圖縮放）。
"""
from __future__ import annotations

import sys
import tkinter as tk

import numpy as np

from ..core.plotzoom import STEP, reset_axes, zoom_axes  # noqa: F401（給其他頁面用）
from . import theme as T


def is_zoom_mod(state):
    """Tk 事件的 state：有按 Ctrl（Mac：Ctrl 或 ⌘）。"""
    try:
        state = int(state)
    except (TypeError, ValueError):
        return False
    return bool(state & 0x4) or (sys.platform == "darwin" and bool(state & 0x8))


def is_zoom_wheel(event):
    return is_zoom_mod(getattr(event, "state", 0))


def _wheel_steps(event):
    """滾輪的方向：+1 = 往上（放大）、-1 = 往下（縮小）。"""
    num = getattr(event, "num", None)
    if num == 4:
        return 1
    if num == 5:
        return -1
    d = getattr(event, "delta", 0) or 0
    return 1 if d > 0 else -1 if d < 0 else 0


# ---------------------------------------------------------------------------
# matplotlib（計算在 magic/core/plotzoom.py）
# ---------------------------------------------------------------------------
def install_mpl_zoom(canvas, on_zoom=None):
    """matplotlib 的畫布：Ctrl（或 ⌘）+ 滾輪放大縮小滑鼠指的那個子圖。on_zoom(ax, 回到原本的範圍)。"""
    if getattr(canvas, "_magic_zoom", False):
        return canvas
    canvas._magic_zoom = True

    def on_scroll(ev):
        mods = set(getattr(ev, "modifiers", None) or ())
        gui = getattr(ev, "guiEvent", None)
        if not (mods & {"ctrl", "cmd"} or (gui is not None and is_zoom_wheel(gui))):
            return
        ax = ev.inaxes
        if ax is None or ev.xdata is None or ev.ydata is None or not ax.get_navigate():
            return
        step = getattr(ev, "step", 0) or 0
        if step == 0:
            return
        at_home = zoom_axes(ax, ev.xdata, ev.ydata, 1 / STEP if step > 0 else STEP)
        canvas.draw_idle()
        if on_zoom:
            on_zoom(ax, at_home)
    canvas.mpl_connect("scroll_event", on_scroll)
    return canvas


# ---------------------------------------------------------------------------
# Tk 的滾輪：滑鼠指著就有效（Windows 預設送給有焦點的元件）
# ---------------------------------------------------------------------------
class _Ev:
    def __init__(self, e, widget):
        self.widget = widget
        self.delta = getattr(e, "delta", 0)
        self.num = getattr(e, "num", None)
        self.state = getattr(e, "state", 0)
        self.x = e.x_root - widget.winfo_rootx()
        self.y = e.y_root - widget.winfo_rooty()
        self.x_root, self.y_root = e.x_root, e.y_root


def wheel_under_pointer(widget, handler):
    """滑鼠在 widget 上面滾輪時呼叫 handler(event)（event.x / y 是 widget 裡的座標），不管焦點在哪裡。"""
    top = widget.winfo_toplevel()

    def on(e):
        try:
            if not widget.winfo_exists():
                return None
            w = widget.winfo_containing(e.x_root, e.y_root)
        except (tk.TclError, KeyError):      # KeyError：Tk 內部建立的元件（例如下拉選單）
            return None
        while w is not None and w is not widget:
            w = getattr(w, "master", None)
        if w is None:
            return None
        handler(_Ev(e, widget))
        return "break"
    for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        top.bind(seq, on, add="+")
    # 焦點在別的視窗時（toplevel 的綁定收不到）：全域的滾輪處理（widgets.wheel_dispatch）看到這個就交給它
    widget._own_wheel = lambda e: handler(_Ev(e, widget))
    for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):    # 焦點就在 widget 上時（或 X11 直接送到這裡）
        widget.bind(seq, lambda e: (handler(_Ev(e, widget)), "break")[1], add="+")
    return on


# ---------------------------------------------------------------------------
# 照片
# ---------------------------------------------------------------------------
class ZoomImage(tk.Canvas):
    """可以放大縮小的照片：Ctrl + 滾輪（或直接滾輪）以滑鼠為中心縮放、拖曳移動、連點兩下回到整張。"""

    MAX_SCALE = 16.0

    def __init__(self, parent, image=None, bg=None, **kw):
        bg = bg or T.CHIP
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, **kw)
        self.img = image                  # PIL.Image
        self.s = 1.0
        self.ox = self.oy = 0.0
        self._fitted = False
        self._tk = None
        self._drag = None
        self._job = None
        self.bind("<Configure>", lambda e: self._on_configure())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        self.bind("<Double-Button-1>", lambda e: self.fit())
        wheel_under_pointer(self, self._wheel)

    def set_image(self, image):
        self.img = image
        self._fitted = False
        self.fit()

    def fit_scale(self):
        if self.img is None:
            return 1.0
        w, h = max(self.winfo_width(), 2), max(self.winfo_height(), 2)
        return min(w / self.img.width, h / self.img.height)

    def fit(self):
        if self.img is None:
            return
        w, h = max(self.winfo_width(), 2), max(self.winfo_height(), 2)
        self.s = self.fit_scale()
        self.ox = (w - self.img.width * self.s) / 2
        self.oy = (h - self.img.height * self.s) / 2
        self._fitted = True
        self.render()

    def _on_configure(self):
        if not self._fitted or self.s <= self.fit_scale() * 1.0001:
            self.fit()                       # 還是整張：跟著視窗大小
        else:
            self.render_soon()

    def zoom_at(self, u, v, f):
        if self.img is None:
            return
        lo = self.fit_scale()
        ns = min(max(self.s * f, lo), max(lo, self.MAX_SCALE))
        if ns <= lo * 1.0001:
            self.fit()
            return
        x, y = (u - self.ox) / self.s, (v - self.oy) / self.s
        self.s = ns
        self.ox, self.oy = u - x * ns, v - y * ns
        self.render_soon()

    def _wheel(self, e):
        n = _wheel_steps(e)
        if n:
            self.zoom_at(e.x, e.y, STEP if n > 0 else 1 / STEP)

    def _press(self, e):
        self._drag = (e.x, e.y, self.ox, self.oy)

    def _move(self, e):
        if self._drag and self.s > self.fit_scale() * 1.0001:
            x, y, ox, oy = self._drag
            self.ox, self.oy = ox + e.x - x, oy + e.y - y
            self.render_soon()

    def render_soon(self, ms=10):
        if self._job is None:
            self._job = self.after(ms, self.render)

    def render(self):
        """只把看得到的那一塊縮放後畫出來（放很大也不會慢）。"""
        self._job = None
        self.delete("img")
        if self.img is None:
            return
        try:
            from PIL import Image, ImageTk
        except ImportError:
            return
        w, h = max(self.winfo_width(), 2), max(self.winfo_height(), 2)
        x0 = max(0.0, -self.ox / self.s)
        y0 = max(0.0, -self.oy / self.s)
        x1 = min(float(self.img.width), (w - self.ox) / self.s)
        y1 = min(float(self.img.height), (h - self.oy) / self.s)
        if x1 <= x0 or y1 <= y0:
            return
        box = (int(x0), int(y0), int(np.ceil(x1)), int(np.ceil(y1)))
        crop = self.img.crop(box)
        dw = max(1, int(round((box[2] - box[0]) * self.s)))
        dh = max(1, int(round((box[3] - box[1]) * self.s)))
        method = Image.NEAREST if self.s >= 3 else Image.BILINEAR
        crop = crop.resize((dw, dh), method)
        self._tk = ImageTk.PhotoImage(crop)
        self.create_image(self.ox + box[0] * self.s, self.oy + box[1] * self.s, image=self._tk, anchor="nw",
                          tags="img")
