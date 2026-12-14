"""v0.64：Flake 對位「三點手動對位」的表畫在一個 tk.Canvas 上。

原本每一點一個框：標題、pixel 狀態、3 個按鈕、x / y 兩個輸入框和單位 ≈ 14 個元件，4 點 56 個；
打開三點時切到 Flake 要畫 155 個元件（使用者的電腦上 1 個元件約 1 ms）。現在整張表 = 1 個 Canvas：

- 每一點：「點 1　pixel (…)」、[⊙ 在照片上點選] [從設計圖] [從對好的照片]、x [   ] y [   ] µm
- 點按鈕那一格 = 按那個按鈕（按鈕本身還在，放在不排出來的 holder 裡：導覽、功能搜尋、測試照樣找得到、按得到）；
  導覽要指某個按鈕時只閃那一格（flash_region）。
- 點 x / y 那一格才放一個真的輸入框上去（同一個 ttk.Entry，原本的 Enter / 離開欄位存座標照舊），打完就收起來。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont

from . import theme as T

BTN_TEXT = ("⊙ 在照片上點選", "從設計圖", "從對好的照片")


class PointTable(tk.Canvas):
    def __init__(self, parent, n=4, bg=None):
        super().__init__(parent, bg=bg or T.CARD, highlightthickness=0, bd=0, height=10, width=T.px(260),
                         cursor="hand2")
        self.n = n
        self.holder = tk.Frame(self, bg=T.CARD)              # 不排出來：裡面的按鈕、pixel 標籤只是找得到、按得到
        self.rows = []                                       # [{"pxl", "btns", "vx", "vy", "ex", "ey"}]
        self.boxes = []                                      # [((x0, y0, x1, y1), 種類, 第幾點, 第幾個)]
        self.editing = None                                  # (第幾點, 0 = x / 1 = y, canvas window id)
        self.hover = None
        self._pending = False
        self._fonts = {}
        self._width = 0
        self.bind("<Configure>", self._on_conf)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self._tip_text = "三點手動對位：點按鈕那一格 = 按那個按鈕；點 x / y 那一格打座標（µm）"

    # ---- 建立（flake_page 呼叫）
    def add_row(self, title, commands, vx, vy, style, entry_binds):
        """加一點。commands：(點選, 從設計圖, 從對好的照片) 的指令；entry_binds(entry) 接上原本的存座標。→ (pxl, 按鈕們, ex, ey)"""
        pxl = tk.Label(self.holder, text="未點選", bg=T.CARD, fg=T.FAINT, font=T.font(8))
        btns = []
        for t, cmd in zip(BTN_TEXT, commands):
            b = ttk_button(self.holder, t, style, cmd)
            b._flash_proxy = self
            btns.append(b)
        ex = ttk_entry(self, vx)
        ey = ttk_entry(self, vy)
        for e in (ex, ey):
            entry_binds(e)
            e.bind("<Return>", lambda ev: self.end_edit(), add="+")
            e.bind("<FocusOut>", lambda ev: self.end_edit(), add="+")
            e.bind("<Escape>", lambda ev: self.end_edit(), add="+")
        for e in (ex, ey):
            e._flash_proxy = self
        for v in (vx, vy):
            v.trace_add("write", lambda *a: self.redraw_soon())
        self.rows.append({"title": title, "pxl": pxl, "btns": btns, "vx": vx, "vy": vy, "ex": ex, "ey": ey,
                          "bg": T.SUBTLE if len(self.rows) < 3 else T.CARD})
        self.redraw_soon()
        return pxl, btns, ex, ey

    # ---- 畫
    def _font(self, size, bold=False):
        k = (size, bold)
        if k not in self._fonts:
            self._fonts[k] = tkfont.Font(root=self, font=T.font(size, "bold") if bold else T.font(size))
        return self._fonts[k]

    def _on_conf(self, e):
        if e.width != self._width:
            self._width = e.width
            self.redraw()

    def redraw_soon(self):
        if not self._pending:
            self._pending = True
            try:
                self.after_idle(self._run_redraw)
            except tk.TclError:
                self._pending = False

    def _run_redraw(self):
        self._pending = False
        self.redraw()

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1:
            w = int(float(self.cget("width")))
        editing = self.editing
        self.delete("d")                                     # 打字中的輸入框（window）不刪：刪了會失去焦點
        self.boxes = []
        fb, f, fs = self._font(9, True), self._font(9), self._font(8)
        lh = f.metrics("linespace")
        pad, gap = T.px(6), T.px(4)
        y = 0
        for i, r in enumerate(self.rows):
            y0 = y
            items = []                                       # 這一點的內容（先排，最後才畫底色）
            x, yy = pad, y0 + T.px(4)
            items.append(("text", x, yy, r["title"], fb, T.TEXT))
            x += fb.measure(r["title"]) + T.px(8)
            try:
                ptxt, pfg = str(r["pxl"].cget("text")), str(r["pxl"].cget("fg"))
            except tk.TclError:
                ptxt, pfg = "", T.FAINT
            items.append(("text", x, yy + 1, ptxt, fs, pfg))
            yy += lh + T.px(4)
            x = pad
            bh = lh + T.px(6)
            for j, b in enumerate(r["btns"]):
                t = str(b.cget("text"))
                bw = f.measure(t) + T.px(14)
                if x > pad and x + bw > w - pad:             # 放不下：換行（不會被切掉）
                    x, yy = pad, yy + bh + gap
                items.append(("btn", x, yy, x + bw, yy + bh, t, i, j))
                x += bw + gap
            yy += bh + gap
            x = pad
            ew = max(T.px(70), f.measure("-00000.000") + T.px(10))
            for j, (lab, var) in enumerate((("x", r["vx"]), ("y", r["vy"]))):
                need = f.measure(lab) + T.px(4) + ew + T.px(8)
                if x > pad and x + need > w - pad:
                    x, yy = pad, yy + bh + gap
                items.append(("text", x, yy + T.px(3), lab, f, T.MUTED))
                x += f.measure(lab) + T.px(4)
                try:
                    val = var.get()
                except tk.TclError:
                    val = ""
                items.append(("field", x, yy, x + ew, yy + bh, val, i, j))
                x += ew + T.px(8)
            items.append(("text", x, yy + T.px(3), "µm", f, T.MUTED))
            yy += bh + T.px(4)
            self.create_rectangle(0, y0, w, yy, fill=r["bg"], outline=T.BORDER if r["bg"] == T.CARD else r["bg"],
                                  tags=("d",))
            for it in items:
                if it[0] == "text":
                    _k, tx, ty, t, fn, fg = it
                    self.create_text(tx, ty, text=t, font=fn, fill=fg, anchor="nw", tags=("d",))
                elif it[0] == "btn":
                    _k, x0, y0_, x1, y1, t, ii, jj = it
                    hov = self.hover == ("btn", ii, jj)
                    self.create_rectangle(x0, y0_, x1, y1, fill=T.CARD if not hov else T.CHIP, outline=T.BORDER,
                                          tags=("d",))
                    self.create_text((x0 + x1) / 2, (y0_ + y1) / 2, text=t, font=f, fill=T.TEXT, tags=("d",))
                    self.boxes.append(((x0, y0_, x1, y1), "btn", ii, jj))
                else:
                    _k, x0, y0_, x1, y1, t, ii, jj = it
                    self.create_rectangle(x0, y0_, x1, y1, fill="white", outline=T.BORDER, tags=("d",))
                    self.create_text(x0 + T.px(4), (y0_ + y1) / 2, text=t, font=f, fill=T.TEXT, anchor="w",
                                     tags=("d",))
                    self.boxes.append(((x0, y0_, x1, y1), "field", ii, jj))
            y = yy + T.px(4)
        if editing is not None:                              # 正在打字：輸入框搬到同一格（換行時位置會變）
            b = self.box_of("field", editing[0], editing[1])
            if b is not None:
                try:
                    self.coords(editing[2], b[0], b[1])
                    self.itemconfigure(editing[2], width=b[2] - b[0], height=b[3] - b[1])
                except tk.TclError:
                    pass
        h = max(int(y), 10)
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)

    # ---- 滑鼠
    def hit(self, x, y):
        for (x0, y0, x1, y1), kind, i, j in self.boxes:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return kind, i, j
        return None

    def box_of(self, kind, i, j):
        return next((b for b, k, ii, jj in self.boxes if (k, ii, jj) == (kind, i, j)), None)

    def _click(self, e):
        h = self.hit(e.x, e.y)
        if h is None:
            return
        kind, i, j = h
        if kind == "btn":
            self.rows[i]["btns"][j].invoke()
        else:
            self.edit(i, j)

    def _motion(self, e):
        h = self.hit(e.x, e.y)
        self._set_hover(h if h is not None and h[0] == "btn" else None)

    def _set_hover(self, h):
        if h == self.hover:
            return
        self.hover = h
        if h is not None:
            self._tip_text = str(self.rows[h[1]]["btns"][h[2]].cget("text"))
        else:
            self._tip_text = "三點手動對位：點按鈕那一格 = 按那個按鈕；點 x / y 那一格打座標（µm）"
        self.redraw_soon()

    # ---- 打座標
    def _place_entry(self, i, j):
        b = self.box_of("field", i, j)
        if b is None:
            return None
        if self.editing is not None and self.editing[:2] == (i, j):
            return self.rows[i]["ex" if j == 0 else "ey"]
        e = self.rows[i]["ex" if j == 0 else "ey"]
        x0, y0, x1, y1 = b
        wid = self.create_window(x0, y0, window=e, anchor="nw", width=x1 - x0, height=y1 - y0)
        self.editing = (i, j, wid)
        return e

    def edit(self, i, j):
        """點 x / y 那一格：放一個真的輸入框上去、游標放在最後（打完 Enter 或離開就存、收起來）。→ 輸入框"""
        if self.editing is not None and self.editing[:2] != (i, j):
            self.end_edit()
        e = self._place_entry(i, j)
        if e is not None:
            try:
                e.focus_set()
                e.icursor("end")
            except tk.TclError:
                pass
        return e

    def end_edit(self):
        if self.editing is None:
            return
        _i, _j, wid = self.editing
        self.editing = None
        try:
            self.delete(wid)
        except tk.TclError:
            pass
        self.redraw_soon()

    def flash_region(self, w):
        """導覽要指收在這張表裡的按鈕：只閃那一格（tips.flash）。→ (x, y, 寬, 高)（相對這張表）或 None"""
        for i, r in enumerate(self.rows):
            for j, b in enumerate(r["btns"]):
                if b is w:
                    bx = self.box_of("btn", i, j)
                    return None if bx is None else (bx[0], bx[1], bx[2] - bx[0], bx[3] - bx[1])
            for j, e in enumerate((r["ex"], r["ey"])):
                if e is w:
                    bx = self.box_of("field", i, j)
                    return None if bx is None else (bx[0], bx[1], bx[2] - bx[0], bx[3] - bx[1])
        return None


def ttk_button(parent, text, style, command):
    from tkinter import ttk
    return ttk.Button(parent, text=text, style=style, command=command)


def ttk_entry(parent, var):
    from tkinter import ttk
    return ttk.Entry(parent, textvariable=var, width=10)
