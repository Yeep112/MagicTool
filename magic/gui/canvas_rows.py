"""用一個 Canvas 畫一整排 / 一整列小東西（v0.63）：切到 Flake 頁時少排、少畫很多元件。

Windows 上每個 Tk 元件切頁時都要各自顯示、重畫一次（Flake 頁大約每個 0.6 ms）。
  StepList   左欄的 5 個步驟（原本每一步一個 Frame + 4 個 Label = 25 個元件 → 1 個）
  TabStrip   工具列的分頁名稱「檢視｜畫圖｜編輯…」（原本每個分頁 3 個元件 = 15 個 → 1 個）
外觀、點一下的行為和原本一樣；字放不下時副標題自動縮短（…），不會被切掉。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont

from ..core.panes import fit_text
from . import skin as K
from . import keynav
from . import theme as T


class MFont(tkfont.Font):
    """量過的字寬、行高記著（同一個字型、同一串字每次切頁都會再量一次；每次問 Tk 約 0.1–0.5 ms）。"""

    def measure(self, text, displayof=None):
        c = self.__dict__.setdefault("_w", {})
        w = c.get(text)
        if w is None:
            if len(c) > 2000:
                c.clear()
            w = c[text] = super().measure(text, displayof)
        return w

    def metrics(self, *options, **kw):
        if len(options) != 1 or kw:
            return super().metrics(*options, **kw)
        c = self.__dict__.setdefault("_m", {})
        if options[0] not in c:
            c[options[0]] = super().metrics(*options)
        return c[options[0]]


class _CanvasRow(tk.Canvas):
    def __init__(self, parent, bg, **kw):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, cursor="hand2", **kw)
        self._fonts = {}
        self._last_w = 0
        self.bind("<Configure>", self._on_conf, add="+")
        from .tips import canvas_tips
        canvas_tips(self)                                  # v0.122：停在一格上跳出說明
        keynav.attach(self, lambda: self.key_boxes(), lambda: self.key_start())   # v0.127.0：Tab、方向鍵、Enter 也用得到

    def key_boxes(self):
        """鍵盤走得到哪些格 [(x0, y0, x1, y1)]。"""
        return keynav.plain_boxes(self)

    def key_start(self):
        """Tab 走進來時先停在第幾格（選單、分頁：現在選的那一格）。"""
        return 0

    def _font(self, size, weight="normal"):
        k = (size, weight)
        f = self._fonts.get(k)
        if f is None:
            f = self._fonts[k] = MFont(root=self, font=T.font(size, weight))
        return f

    def _on_conf(self, e):
        if e.width != self._last_w:
            self._last_w = e.width
            self.redraw()

    def redraw(self):
        raise NotImplementedError


def menu_xy(btn):
    """按鈕的選單要從哪裡跳出來（螢幕座標，按鈕左下角）。按鈕畫在畫布上時（真的按鈕不排出來）用畫的那一格算。"""
    px = getattr(btn, "_flash_proxy", None)
    if not btn.winfo_ismapped() and px is not None and hasattr(px, "box_of"):
        b = px.box_of(btn)
        if b is not None:
            return px.winfo_rootx() + int(b[0]), px.winfo_rooty() + int(b[3])
    return btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height()


def _fit(font, text, width):
    """text 縮短到 width 像素以內（結尾加 …）；一個字都放不下 → ""。"""
    return fit_text(font.measure, text, width)


class StepList(_CanvasRow):
    """左欄的步驟清單。steps：[(key, 標題, 副標題)]；on_pick(i)。paint(目前第幾步, [做完了沒], 顏色)。"""

    def __init__(self, parent, steps, on_pick):
        super().__init__(parent, bg=T.CARD)
        self.steps = list(steps)
        self.on_pick = on_pick
        self.cur, self.done, self.a = 0, [False] * len(self.steps), None
        f_t, f_s = self._font(10, "bold"), self._font(8)
        self.pady, self.padx, self.gap = T.px(4), T.px(8), 2
        self.row_h = max(f_t.metrics("linespace"), self._font(9, "bold").metrics("linespace")) + 2 * self.pady
        self.num_w = self._font(9, "bold").measure("00") + T.px(4)
        need = self.padx * 2 + self.num_w + T.px(8) + max((f_t.measure(t) for _, t, _s in self.steps), default=0) + \
            T.px(26)
        self.configure(height=len(self.steps) * (self.row_h + self.gap), width=need)
        self.bind("<Button-1>", self._click)

    def key_boxes(self):
        w, h = max(self.winfo_width(), 1), self.row_h + self.gap
        return [(0, i * h, w, i * h + self.row_h) for i in range(len(self.steps))]

    def key_start(self):
        return self.cur

    def row_at(self, y):
        i = int(y // (self.row_h + self.gap))
        return i if 0 <= i < len(self.steps) else None

    def _click(self, e):
        i = self.row_at(e.y)
        if i is not None:
            self.on_pick(i)

    def paint(self, cur, done, a):
        self.cur, self.done, self.a = cur, list(done), a
        self.redraw()

    def redraw(self):
        a = self.a or {"soft": T.SUBTLE, "main": T.BORDER, "text": T.TEXT}
        w = max(self.winfo_width(), int(self.cget("width")))
        self.delete("all")
        f_t, f_s, f_n, f_ok = self._font(10, "bold"), self._font(8), self._font(9, "bold"), self._font(9, "bold")
        ok_w = f_ok.measure("✓") + T.px(4)
        for i, (_k, title, sub) in enumerate(self.steps):
            on, dn = i == self.cur, bool(self.done[i]) if i < len(self.done) else False
            y0 = i * (self.row_h + self.gap) + self.gap // 2
            y1, ym = y0 + self.row_h, y0 + self.row_h / 2
            bg = a["soft"] if on else T.SUBTLE
            K.rr(self, 0, y0, w, y1, bg)
            x = self.padx
            nh = f_n.metrics("linespace")
            K.rr(self, x, ym - nh / 2, x + self.num_w, ym + nh / 2, a["main"] if on else (T.SUCCESS if dn else T.BORDER), r=nh / 2, on=bg)
            self.create_text(x + self.num_w / 2, ym, text=str(i + 1), font=f_n,
                             fill="white" if (on or dn) else T.TEXT)
            x += self.num_w + T.px(8)
            right = w - self.padx - ok_w
            t = _fit(f_t, title, right - x)
            self.create_text(x, ym, text=t, anchor="w", font=f_t, fill=a["text"] if on else T.TEXT)
            x += f_t.measure(t) + T.px(6)
            s = _fit(f_s, sub, right - x)
            if s:
                self.create_text(x, ym, text=s, anchor="w", font=f_s, fill=T.FAINT)
            if dn:
                self.create_image(w - self.padx, ym, image=K.I.photo(self, "check", T.px(13), T.SUCCESS, on=bg), anchor="e")


class StatTiles(_CanvasRow):
    """v0.116.0：幾格「圖示＋大數字＋一句話」（Flake 右欄還沒選東西時的摘要；以前是四行小字）。
    set_items([(圖示, 名稱, 數字, 說明, 狀態)])：狀態 "ok" = 說明前面打勾、"todo" = 橘色、"" = 灰。on_click(第幾格)。"""

    def __init__(self, parent, accent, soft, on_click=None, title="", bg=None):
        super().__init__(parent, bg=bg or T.CARD)
        self.accent, self.soft, self.on_click = accent, soft, on_click
        self.items, self.title, self.boxes, self._hot = [], title, [], None
        self.f_n, self.f_t, self.f_s = self._font(17, "bold"), self._font(9, "bold"), self._font(8)
        self.tile_h = T.px(10) + self.f_n.metrics("linespace") + self.f_s.metrics("linespace") + T.px(12)
        self.configure(width=T.px(200), height=10)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", lambda e: self._light(self._at(e)))
        self.bind("<Leave>", lambda e: self._light(None))

    def set_items(self, items, title=None):
        self.items = list(items)
        if title is not None:
            self.title = title
        self.redraw()

    def redraw(self):
        W = max(self.winfo_width(), T.px(120))
        self.delete("all")
        self.boxes, self._hot = [], None
        y, gap = 0, T.px(6)
        if self.title:
            self.create_text(1, 0, text=fit_text(self.f_t.measure, self.title, W - 2), font=self.f_t, fill=T.TEXT, anchor="nw")
            y = self.f_t.metrics("linespace") + T.px(5)
        cols = 2 if W >= T.px(210) else 1
        tw, s = (W - gap * (cols - 1)) // cols, T.px(24)
        for k, (icon, name, num, sub, state) in enumerate(self.items):
            x0, y0 = (k % cols) * (tw + gap), y + (k // cols) * (self.tile_h + gap)
            card = K.rr(self, x0, y0, x0 + tw, y0 + self.tile_h, T.SUBTLE, r=T.px(8))
            self.boxes.append((x0, y0, x0 + tw, y0 + self.tile_h, card))
            K.rr(self, x0 + T.px(8), y0 + T.px(9), x0 + T.px(8) + s, y0 + T.px(9) + s, self.soft, r=T.px(6), on=T.SUBTLE)
            self.create_image(x0 + T.px(8) + s // 2, y0 + T.px(9) + s // 2, image=K.I.photo(self, icon, T.px(14), self.accent, on=self.soft))
            self.create_text(x0 + T.px(16) + s, y0 + T.px(9) + s // 2, text=fit_text(self.f_t.measure, name, tw - s - T.px(26) - self.f_n.measure(num)),
                             font=self.f_t, fill=T.MUTED, anchor="w")
            self.create_text(x0 + tw - T.px(10), y0 + T.px(9) + s // 2, text=num, font=self.f_n, fill=T.TEXT if num != "0" else T.FAINT, anchor="e")
            col = {"ok": T.SUCCESS, "todo": T.WARNING}.get(state, T.FAINT)
            sx, sy = x0 + T.px(10), y0 + self.tile_h - T.px(6) - self.f_s.metrics("linespace") // 2
            if state == "ok":
                self.create_image(sx, sy, image=K.I.photo(self, "check", T.px(11), col, on=T.SUBTLE), anchor="w")
                sx += T.px(14)
            self.create_text(sx, sy, text=fit_text(self.f_s.measure, sub, x0 + tw - T.px(6) - sx), font=self.f_s, fill=col, anchor="w")
        rows = -(-len(self.items) // cols)
        h = y + rows * (self.tile_h + gap) - gap if rows else y
        if h != int(float(self.cget("height"))):
            self.configure(height=max(1, h))

    def _at(self, e):
        return next((k for k, b in enumerate(self.boxes) if b[0] <= e.x <= b[2] and b[1] <= e.y <= b[3]), None)

    def _light(self, k):
        if k == self._hot:
            return
        for i, on in ((self._hot, False), (k, True)):
            if i is not None and i < len(self.boxes):
                b = self.boxes[i]
                K.rr_set(self, b[4], b[2] - b[0], b[3] - b[1], T.SUBTLE, self.accent if on and self.on_click else "", r=T.px(8))
        self._hot = k

    def _click(self, e):
        k = self._at(e)
        if k is not None and self.on_click:
            self.on_click(k)


class TabStrip(_CanvasRow):
    """工具列的分頁名稱。tabs：[(key, 名稱, 說明)]；on_select(key)。set_active(key)。"""

    def __init__(self, parent, tabs, accent, on_select, bg=None):
        self.bg = bg or T.SUBTLE
        super().__init__(parent, bg=self.bg)
        self.tabs = list(tabs)
        self.accent = accent
        self.on_select = on_select
        self.active = None
        self.hover = None
        f = self._font(10, "bold")
        self.padx, self.pady = T.px(8), 1
        self.widths = [f.measure(t) + 2 * self.padx for _k, t, _tip in self.tabs]
        self.h = f.metrics("linespace") + 2 * self.pady + 2
        self.configure(width=sum(self.widths), height=self.h)
        self._tip_text = "\n".join(f"{t}：{tip}" for _k, t, tip in self.tabs if tip)     # 滑鼠停上去：每一頁有什麼
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion, add="+")
        self.bind("<Leave>", lambda e: self._set_hover(None), add="+")

    def key_boxes(self):
        out, x = [], 0
        for w in self.widths:
            out.append((x, 0, x + w, self.h))
            x += w
        return out

    def key_start(self):
        return next((i for i, t in enumerate(self.tabs) if t[0] == self.active), 0)

    def key_at(self, x):
        acc = 0
        for (k, _t, _tip), w in zip(self.tabs, self.widths):
            if acc <= x < acc + w:
                return k
            acc += w
        return None

    def _click(self, e):
        k = self.key_at(e.x)
        if k is not None:
            self.on_select(k)

    def _motion(self, e):
        self._set_hover(self.key_at(e.x))

    def _set_hover(self, k):
        if k != self.hover:
            self.hover = k
            self.redraw()

    def set_active(self, key):
        self.active = key
        self.redraw()

    def redraw(self):
        self.delete("all")
        f = self._font(10, "bold")
        x = 0
        for (k, t, _tip), w in zip(self.tabs, self.widths):
            on = k == self.active
            fg = self.accent if on else (T.TEXT if k == self.hover else T.MUTED)
            self.create_text(x + w / 2, self.pady + f.metrics("linespace") / 2, text=t, font=f, fill=fg)
            if on:
                self.create_rectangle(x + self.padx, self.h - 2, x + w - self.padx, self.h, fill=self.accent, outline="")
            x += w


class ChipFlow(_CanvasRow):
    """Raman「處理流程」的格子：標題 ＋ 每一步一格（① 去宇宙射線：開 → ② …），放不下自動換到下一行。
    原本標題和每一格各是一個 Label（6 個元件）→ 1 個。set_items([(字, 開著嗎, 名稱)])；點一格 → on_click(名稱)。"""

    def __init__(self, parent, head, accent, on_click):
        super().__init__(parent, bg=T.CARD)
        self.head = head
        self.on_bg = T.mix_color(accent, "#ffffff", 0.82)
        self.on_click = on_click
        self.items = []
        self.boxes = []
        self.padx, self.pady, self.gap = T.px(6), 2, T.px(4)
        self.ch = self._font(9).metrics("linespace") + 2 * self.pady + 2
        self.configure(height=self.ch, width=self._font(9, "bold").measure(head) + T.px(60))
        self.bind("<Button-1>", self._click)

    def set_items(self, items):
        self.items = list(items)
        self.redraw()

    def _click(self, e):
        for (x0, y0, x1, y1), name in self.boxes:
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                self.on_click(name)
                return

    def redraw(self):
        self.delete("all")
        self.boxes = []
        if not self.items:
            return
        w = max(self.winfo_width(), 1)
        if w <= 1:
            w = int(self.cget("width"))
        f, fh = self._font(9), self._font(9, "bold")
        x = y = 0
        hw = fh.measure(self.head)
        self.create_text(0, y + self.ch / 2, text=self.head, anchor="w", font=fh, fill=T.TEXT)
        x = hw + self.gap
        for text, on, name in self.items:
            t = _fit(f, text, w - 2 * self.padx - 2)
            cw = f.measure(t) + 2 * self.padx + 2
            if x > 0 and x + cw > w:
                x, y = 0, y + self.ch + self.gap
            K.rr(self, x, y, x + cw - 1, y + self.ch - 1, self.on_bg if on else "", "" if on else T.BORDER, r=self.ch / 2)
            self.create_text(x + cw / 2, y + self.ch / 2, text=t, font=f, fill=T.TEXT if on else T.FAINT)
            self.boxes.append(((x, y, x + cw, y + self.ch), name))
            x += cw + self.gap
        h = y + self.ch
        if int(self.cget("height")) != h:
            self.configure(height=h)                # 換行變高 / 變矮：外面跟著重排（寬度沒變就不會再畫一次）


class MenuStrip(_CanvasRow):
    """Flake 的選單列「檔案 編輯 顯示 樣品 繪圖 電極 工具 說明」（v0.64）：原本每個選單一個 Menubutton
    （8 個 + 外框 = 9 個元件）→ 1 個。items：[(名稱, 說明)]；menus[名稱] = tk.Menu（之後放進來）。
    點名稱 → 選單從那個字下面跳出來；放不下自動換到下一行（不會被切掉）；滑鼠停上去說明那個選單有什麼。"""

    def __init__(self, parent, items, bg=None):
        self.bg = bg or T.SUBTLE
        super().__init__(parent, bg=self.bg)
        self.items = list(items)
        self.menus = {}
        self.boxes = []
        self.hover = None
        f = self._font(10)
        self.padx, self.gap = T.px(8), 0
        self.ch = f.metrics("linespace") + T.px(4)
        self.widths = [f.measure(n) + 2 * self.padx for n, _t in self.items]
        self.configure(width=sum(self.widths), height=self.ch)
        self._tip_text = "選單列：" + "；".join(n for n, _t in self.items)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion, add="+")
        self.bind("<Leave>", lambda e: self._set_hover(None), add="+")

    def name_at(self, x, y):
        for (x0, y0, x1, y1), name in self.boxes:
            if x0 <= x < x1 and y0 <= y < y1:
                return name
        return None

    def box_of(self, name):
        return next((b for b, n in self.boxes if n == name), None)

    def _click(self, e):
        name = self.name_at(e.x, e.y)
        if name is not None:
            self.post(name)

    def post(self, name):
        """打開那個選單（從名稱下面跳出來）。→ 選單（沒有 → None）。"""
        m = self.menus.get(name)
        if m is None:
            return None
        b = self.box_of(name) or (0, 0, 0, self.ch)
        try:
            m.tk_popup(self.winfo_rootx() + int(b[0]), self.winfo_rooty() + int(b[3]))
        except tk.TclError:
            pass
        finally:
            try:
                m.grab_release()
            except tk.TclError:
                pass
        return m

    def _motion(self, e):
        self._set_hover(self.name_at(e.x, e.y))

    def _set_hover(self, name):
        if name == self.hover:
            return
        self.hover = name
        tip = next((t for n, t in self.items if n == name), "")
        self._tip_text = f"{name}：{tip}" if name else "選單列：" + "；".join(n for n, _t in self.items)
        self.redraw()

    def redraw(self):
        self.delete("all")
        self.boxes = []
        w = max(self.winfo_width(), 1)
        if w <= 1:
            w = int(self.cget("width"))
        f = self._font(10)
        x = y = 0
        for (name, _tip), cw in zip(self.items, self.widths):
            if x > 0 and x + cw > w:                         # 放不下：換到下一行
                x, y = 0, y + self.ch + self.gap
            if name == self.hover:
                K.rr(self, x, y, x + cw - 1, y + self.ch - 1, T.BTN_HOVER)
            self.create_text(x + cw / 2, y + self.ch / 2, text=name, font=f, fill=T.TEXT)
            self.boxes.append(((x, y, x + cw, y + self.ch), name))
            x += cw
        h = y + self.ch
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)


class RadioFlow(_CanvasRow):
    """一排單選（◉ 選著的 ○ 沒選的），放不下自動換行（v0.64；AFM「量測」的 5 種方法）：
    原本外框 + 5 個 Radiobutton = 6 個元件 → 1 個。options：[(值, 字)]；var：StringVar；點一個 → var.set、command()。
    真的 Radiobutton 另外放在不排出來的框裡（功能搜尋、導覽照樣找得到），要指它時閃這一排（_flash_proxy）。"""

    def __init__(self, parent, options, var, command=None, accent=None, bg=None):
        self.bg = bg or T.CARD
        super().__init__(parent, bg=self.bg)
        self.options = list(options)
        self.var = var
        self.command = command
        self.accent = accent or T.TEXT
        self.boxes = []
        self.hover = None
        f = self._font(10)
        self.padx, self.gap = T.px(4), T.px(8)
        self.ch = f.metrics("linespace") + T.px(6)
        fb = self._font(10, "bold")
        self.widths = [max(f.measure(t), fb.measure(t)) + T.px(20) + 2 * self.padx for _k, t in self.options]
        self.configure(width=min(sum(self.widths) + self.gap * len(self.widths), T.px(360)), height=self.ch)
        self._tip_text = "選一種：" + "、".join(t for _k, t in self.options)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion, add="+")
        self.bind("<Leave>", lambda e: self._set_hover(None), add="+")
        self._trace = var.trace_add("write", lambda *a: self.redraw())
        self.bind("<Destroy>", self._untrace, add="+")

    def _untrace(self, e):
        if e.widget is self:
            try:
                self.var.trace_remove("write", self._trace)
            except (tk.TclError, ValueError):
                pass

    def key_at(self, x, y):
        for (x0, y0, x1, y1), k in self.boxes:
            if x0 <= x < x1 and y0 <= y < y1:
                return k
        return None

    def box_of(self, key):
        return next((b for b, k in self.boxes if k == key), None)

    def flash_region(self, w):
        """導覽要指收起來的 Radiobutton：只閃那一個選項（tips.flash）。"""
        try:
            b = self.box_of(str(w.cget("value")))
        except (tk.TclError, AttributeError):
            return None
        return None if b is None else (b[0], b[1], b[2] - b[0], b[3] - b[1])

    def pick(self, key):
        """選一個（和點那個 Radiobutton 一樣）。"""
        if key is None or key not in [k for k, _t in self.options]:
            return
        self.var.set(key)
        if self.command is not None:
            self.command()

    def key_start(self):
        cur = self.var.get()
        return next((i for i, (_b, k) in enumerate(self.boxes) if k == cur), 0)

    def _click(self, e):
        self.pick(self.key_at(e.x, e.y))

    def _motion(self, e):
        self._set_hover(self.key_at(e.x, e.y))

    def _set_hover(self, k):
        if k == self.hover:
            return
        self.hover = k
        self.redraw()

    def redraw(self):
        try:
            cur = self.var.get()
        except tk.TclError:
            return
        self.delete("all")
        self.boxes = []
        w = max(self.winfo_width(), 1)
        if w <= 1:
            w = int(float(self.cget("width")))
        f, fb = self._font(10), self._font(10, "bold")
        x = y = 0
        for (k, t), cw in zip(self.options, self.widths):
            if x > 0 and x + cw > w:                         # 放不下：換到下一行
                x, y = 0, y + self.ch
            on = k == cur
            if k == self.hover and not on:
                K.rr(self, x, y + 1, x + cw, y + self.ch - 1, T.HOVER)
            K.check(self, x + self.padx, y + self.ch / 2, on, self.accent, radio=True, bg=T.HOVER if k == self.hover and not on else None)
            self.create_text(x + self.padx + T.px(20), y + self.ch / 2, anchor="w", text=t,
                             font=fb if on else f, fill=self.accent if on else T.TEXT)
            self.boxes.append(((x, y, x + cw, y + self.ch), k))
            x += cw + self.gap
        h = y + self.ch
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)
