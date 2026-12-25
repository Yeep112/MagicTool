"""v0.64：圖的縮放 / 平移工具列畫在一個 tk.Canvas 上。

matplotlib 原本的 NavigationToolbar2Tk 是 7 個按鈕 + 2 個分隔 + 2 個標籤（11 個小視窗）；
PPMS、SQUID、Raman、蝕刻每一頁的右欄都有一條，切換機台時一個一個重畫。
在使用者的電腦上每個元件約 1 ms，換成一個 Canvas 每頁少 10 個元件（約快 10 ms）。

功能照舊：回到全部範圍、上一個 / 下一個縮放範圍、平移、框選放大、子圖間距、存圖；
右邊照樣顯示滑鼠位置的座標；滑鼠停在圖示上時，右邊改成這個圖示的說明。
"""
from __future__ import annotations

import tkinter as tk

from matplotlib.backend_bases import NavigationToolbar2
from matplotlib.backends.backend_tkagg import NavigationToolbar2Tk

from ..core.panes import fit_text
from . import theme as T

TIPS = {
    "Home": "⌂ 回到全部範圍",
    "Back": "上一個縮放範圍",
    "Forward": "下一個縮放範圍",
    "Pan": "平移：左鍵拖曳移動，右鍵拖曳縮放（再按一次關掉）",
    "Zoom": "框選放大：左鍵框選放大、右鍵框選縮小（再按一次關掉）",
    "Subplots": "調整圖的邊界、子圖間距",
    "Save": "存圖",
    "Copy": "複製這張圖：可以直接貼到 PowerPoint、Word、LINE（Ctrl+Shift+C）",
    "Focus": "只看圖：把左邊兩欄收起來，圖變大（F11；再按一次回來）",
}
GLYPH = {"Home": "⌂", "Back": "◀", "Forward": "▶", "Pan": "✥", "Zoom": "⊕", "Subplots": "☷", "Save": "⇩", "Copy": "⧉", "Focus": "⤢"}


def _icon(widget, image_file, size, color):
    """matplotlib 內建的圖示（黑色）改成主題的文字顏色、縮成 size；每個 Tk 視窗快取一份。讀不到 → None（改畫文字）。"""
    from . import icons
    name = {"home": "home", "back": "left", "forward": "right", "move": "move", "zoom_to_rect": "search", "subplots": "sliders", "filesave": "save",
            "copy": "copy", "expand": "expand"}.get(image_file)
    if name:                                                 # v0.106.0：和其他按鈕同一套圖示
        return icons.photo(widget, name, size, color)       # 底色會變（滑過、按下）：這幾個小圖保持半透明
    root = widget._root()
    cache = root.__dict__.setdefault("_navbar_icons", {})
    key = (image_file, size, color)
    if key in cache:
        return cache[key]
    img = None
    try:
        from matplotlib import cbook
        from PIL import Image, ImageTk
        path = None
        for name in (f"images/{image_file}_large.png", f"images/{image_file}.png"):
            p = cbook._get_data_path(name)
            if p.exists():
                path = p
                break
        if path is not None:
            with Image.open(path) as im0:
                im = im0.convert("RGBA")
            rgb = widget.winfo_rgb(color)
            r, g, b = (v // 256 for v in rgb)
            alpha = im.getchannel("A")
            solid = Image.new("RGBA", im.size, (r, g, b, 255))
            solid.putalpha(alpha)
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
            img = ImageTk.PhotoImage(solid.resize((size, size), resample), master=root)
    except Exception:
        img = None
    cache[key] = img
    return img


class CanvasToolbar(NavigationToolbar2, tk.Canvas):
    """NavigationToolbar2 的工具列：整條是一個 Canvas（不是 11 個小視窗）。介面和 NavigationToolbar2Tk 一樣：
    pack / pack_forget、mode、pan()、zoom()、home()、update()（清掉縮放紀錄）、set_message()。"""

    # 框選的虛線框、子圖間距、存圖：直接用 matplotlib Tk 版的（不同版本的 matplotlib 都能用）
    draw_rubberband = NavigationToolbar2Tk.draw_rubberband
    remove_rubberband = NavigationToolbar2Tk.remove_rubberband
    save_figure = NavigationToolbar2Tk.save_figure

    def __init__(self, canvas, window=None, *, pack_toolbar=True, accent=None):
        if window is None:
            window = canvas.get_tk_widget().master
        self._size = T.px(18)
        h = self._size + T.px(10)
        tk.Canvas.__init__(self, master=window, bg=T.CARD, highlightthickness=0, bd=0, height=h, width=1,
                           cursor="hand2")
        a = accent or {}
        self._colors = {"fg": T.TEXT, "off": T.FAINT, "hover": T.CHIP, "on": a.get("soft", T.SUBTLE),
                        "on_line": a.get("main", T.BORDER)}
        self._items = []                       # [{"name", "cb", "x0", "x1", "bg", "icon", "img", "img_off"}]
        self._hover = None
        self._msg = ""
        self._enabled = {}
        pad, bw, x = T.px(3), self._size + T.px(8), T.px(2)
        for text, _tip, image_file, callback in self.toolitems:
            if text is None:
                x += T.px(8)
                continue
            if not hasattr(self, callback):
                continue
            bg = self.create_rectangle(x, 1, x + bw, h - 1, fill=T.CARD, outline=T.CARD, width=1)
            img = _icon(self, image_file, self._size, self._colors["fg"])
            img_off = _icon(self, image_file, self._size, self._colors["off"]) if text in ("Back", "Forward") else img
            cx, cy = x + bw / 2, h / 2
            if img is not None:
                icon = self.create_image(cx, cy, image=img)
            else:
                icon = self.create_text(cx, cy, text=GLYPH.get(text, text[:1]), fill=self._colors["fg"],
                                        font=T.font(11))
            self._items.append({"name": text, "cb": callback, "x0": x, "x1": x + bw, "bg": bg, "icon": icon,
                                "img": img, "img_off": img_off})
            x += bw + pad
        self._msg_x0 = x + T.px(6)
        self._msg_id = self.create_text(0, h / 2, text="", anchor="e", fill=T.MUTED, font=T.font(8))
        self.bind("<Configure>", self._on_conf)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._set_hover(None))
        NavigationToolbar2.__init__(self, canvas)
        if pack_toolbar:
            self.pack(side=tk.BOTTOM, fill=tk.X)

    # ---- 畫
    def item(self, name):
        return next((it for it in self._items if it["name"] == name), None)

    def item_at(self, x):
        return next((it for it in self._items if it["x0"] <= x <= it["x1"]), None)

    def _paint(self, it):
        name = it["name"]
        on = (name == "Pan" and str(self.mode) == "pan/zoom") or (name == "Zoom" and str(self.mode) == "zoom rect") or \
            (name == "Focus" and getattr(self, "focus_on", False))
        enabled = self._enabled.get(name, True)
        if on:
            fill, line = self._colors["on"], self._colors["on_line"]
        elif it is self._hover and enabled:
            fill = line = self._colors["hover"]
        else:
            fill = line = T.CARD
        try:
            self.itemconfigure(it["bg"], fill=fill, outline=line)
            if it["img"] is not None:
                want = it["img"] if enabled else it["img_off"]
                if want is not None:
                    self.itemconfigure(it["icon"], image=want)
            else:
                self.itemconfigure(it["icon"], fill=self._colors["fg"] if enabled else self._colors["off"])
        except tk.TclError:
            pass

    def _paint_all(self):
        for it in self._items:
            self._paint(it)

    def _on_conf(self, e):
        try:
            self.coords(self._msg_id, max(e.width - T.px(4), self._msg_x0), e.height / 2)
            self._show_msg()
        except tk.TclError:
            pass

    def _show_msg(self):
        """右邊的文字：滑鼠停在圖示上 → 這個圖示的說明；否則 → 座標（太長就截掉，不會蓋到圖示）。"""
        text = TIPS.get(self._hover["name"], "") if self._hover else self._msg
        text = " ".join(str(text or "").split())
        try:
            room = self.winfo_width() - self._msg_x0 - T.px(4)
            if room < T.px(20):
                text = ""
            else:
                from tkinter import font as tkfont
                f = getattr(self, "_msg_font", None)
                if f is None:
                    f = self._msg_font = tkfont.Font(root=self, font=T.font(8))
                text = fit_text(f.measure, text, room)
            if self.itemcget(self._msg_id, "text") != text:
                self.itemconfigure(self._msg_id, text=text)
        except tk.TclError:
            pass

    # ---- 滑鼠
    def _click(self, e):
        it = self.item_at(e.x)
        if it is None or not self._enabled.get(it["name"], True):
            return
        getattr(self, it["cb"])()

    def click(self, name):
        """測試用、說明卡片用：按一下某個圖示（Home、Back、Forward、Pan、Zoom、Subplots、Save）。"""
        it = self.item(name)
        if it is not None:
            getattr(self, it["cb"])()

    def _motion(self, e):
        self._set_hover(self.item_at(e.x))

    def _set_hover(self, it):
        if it is self._hover:
            return
        old, self._hover = self._hover, it
        for x in (old, it):
            if x is not None:
                self._paint(x)
        self._show_msg()

    # ---- NavigationToolbar2 要的
    def set_message(self, s):
        self._msg = s
        if self._hover is None:
            self._show_msg()

    def _update_buttons_checked(self):
        for name in ("Pan", "Zoom"):
            it = self.item(name)
            if it is not None:
                self._paint(it)

    def pan(self, *args):
        NavigationToolbar2.pan(self, *args)
        self._update_buttons_checked()

    def zoom(self, *args):
        NavigationToolbar2.zoom(self, *args)
        self._update_buttons_checked()

    def set_history_buttons(self):
        stack = getattr(self, "_nav_stack", None)
        if stack is None:
            return
        try:
            pos, n = stack._pos, len(stack)
            self._enabled["Back"] = pos > 0
            self._enabled["Forward"] = pos < n - 1
        except Exception:
            self._enabled["Back"] = self._enabled["Forward"] = True
        for name in ("Back", "Forward"):
            it = self.item(name)
            if it is not None:
                self._paint(it)

    def _rescale(self):
        """螢幕 DPI 改了（matplotlib 的視窗管理才會呼叫）：圖示大小是開啟時決定的，不用重排。"""
        return None
