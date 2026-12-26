"""形狀屬性（像 KLayout 的 Object Properties）：在形狀上雙擊 → 列出每一個點的座標，可以直接改、複製（v0.53）。

‧ 自己畫的形狀、flake：改了按「✓ 確定」就套用（一步復原）
‧ 範本形狀（版圖的 marker / pad）：看得到座標；改了按「✓ 確定」會先轉成自己畫的形狀再套用（Ctrl+Z 退回範本）
‧ 路徑：列的是外框的點（唯讀）；改中心線、寬度在右邊的屬性欄
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import coords as CO
from ..layout import geom
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"
KIND_NAME = {"free": "自己畫的形狀", "flake": "flake", "tpl": "範本形狀"}


def target_at(pg, e, x, y):
    """雙擊的位置有哪個形狀 → (kind, oid) 或 None：先找邊 / 頂點，再找點在裡面的（最小的）。"""
    pe = pg.pe
    h = pe.hit(e.x, e.y)
    if h is None:
        h = pe.shape_at(x, y)
    return None if h is None else (h[1], h[2])


def open_for(pg, kind, oid):
    old = getattr(pg, "_shape_props", None)
    try:
        if old is not None and old.winfo_exists():
            old.destroy()
    except tk.TclError:
        pass
    ob = pg.pe._obj(kind, oid)
    if ob is None:
        return None
    pg._shape_props = ShapePropsDialog(pg, kind, oid)
    return pg._shape_props


class ShapePropsDialog(tk.Toplevel):
    _tip_scope = "ShapePropsDialog"

    def __init__(self, pg, kind, oid):
        super().__init__(pg.app.root)
        self.pg, self.kind, self.oid = pg, kind, oid
        ob = pg.pe._obj(kind, oid)
        self.orig = [(float(q[0]), float(q[1])) for q in ob["pts"]]
        self.path = kind == "free" and bool(ob.get("path"))
        self.title("形狀屬性")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(pg.app.root)
        fit_window(self, T.px(440), T.px(470), T.px_min(320), T.px_min(280))
        self.minsize(T.px_min(320), T.px_min(280))
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        self.btns = WrapRow(bot, bg=T.CARD, padx=4)
        self.btns.pack(side="right")
        self.ok_btn = self.btns.add(ttk.Button(self.btns, text="✓ 確定", style=f"{KEY}.Accent.TButton", command=self.apply))
        self.btns.add(ttk.Button(self.btns, text="⧉ 複製座標", style=f"{KEY}.Small.TButton", command=self.copy))
        self.btns.add(ttk.Button(self.btns, text="取消", style=f"{KEY}.Ghost.TButton", command=self.cancel))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        body = sf.body
        ly = ob.get("layer") if isinstance(ob, dict) else None
        if kind == "tpl":
            sh = pg.pe._tpl().get(oid)
            ly = [int(sh[0].layer), int(sh[0].datatype), sh[0].name or ""] if sh is not None else None
        lay = f"{ly[0]}/{ly[1]} {ly[2] if len(ly) > 2 else ''}".strip() if ly else ""
        name = ob.get("name", "") if kind == "flake" else ""
        from .dialog_head import add_head
        add_head(self, f"{KIND_NAME.get(kind, kind)} {name}".strip(), KEY, sub=f"圖層 {lay}" if lay else "", icon="polygon", before=sf)
        note = ("路徑：這裡是外框的點（只能看）；改中心線、寬度在右邊的屬性欄" if self.path else
                "範本形狀：改了按「✓ 確定」會轉成自己畫的形狀（範本原本那個匯出時拿掉，Ctrl+Z 退回）" if kind == "tpl" else
                "每行一個點：x、y（µm，Tab 或空白分開；可以直接貼 Excel 的兩欄）")
        fit_label(tk.Label(body, text=note, bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"),
                  6).pack(fill="x", pady=(2, 4))
        tf = tk.Frame(body, bg=T.CARD)
        tf.pack(fill="both", expand=True)
        self.text = tk.Text(tf, height=12, width=30, font=T.mono(10), wrap="none", undo=True,
                            bg=T.FIELD, fg=T.TEXT, insertbackground=T.TEXT, relief="flat", bd=0, highlightthickness=1, highlightbackground=T.LINE, padx=6, pady=4)
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.insert("1.0", CO.format_xy(self.orig, 4))
        if self.path:
            self.text.configure(state="disabled")
        self.text.bind("<<Modified>>", self._modified)
        self.info = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left"), 6)
        self.info.pack(fill="x", pady=(6, 0))
        self.bind("<Escape>", lambda e: self.cancel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self._modified()
        self.after(50, self._focus)

    def _focus(self):
        try:
            if self.winfo_exists() and not self.path:
                self.text.focus_set()
        except tk.TclError:
            pass

    def points(self):
        return CO.parse_xy(self.text.get("1.0", "end"))

    def changed(self):
        new = self.points()
        return len(new) != len(self.orig) or any(abs(a[0] - b[0]) > 1e-6 or abs(a[1] - b[1]) > 1e-6
                                                 for a, b in zip(new, self.orig))

    def _modified(self, e=None):
        try:
            self.text.edit_modified(False)
        except tk.TclError:
            return
        pts = self.points()
        if len(pts) < 3:
            self.info.configure(text=f"讀到 {len(pts)} 個點：多邊形至少要 3 個點", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
            return
        p = np.asarray(pts, float)
        per = geom.path_length(np.vstack([p, p[:1]]))
        self.info.configure(text=f"{len(pts)} 個點；面積 {abs(geom.area(p)):,.3f} µm²、周長 {per:,.3f} µm" +
                            ("（改過了，按「✓ 確定」套用）" if self.changed() else ""), fg=T.TEXT)
        self.ok_btn.state(["!disabled"])

    def copy(self):
        txt = CO.format_xy(self.points() or self.orig, 4)
        try:
            self.clipboard_clear()
            self.clipboard_append(txt)
        except tk.TclError:
            pass
        self.pg.app.status(f"複製了 {len(self.points() or self.orig)} 個點的座標（x、y 用 Tab 分開，可以直接貼到 Excel）", "ok")
        return txt

    def apply(self):
        pg = self.pg
        if self.path or not self.changed():
            self.destroy()
            return False
        pts = self.points()
        if len(pts) < 3:
            return False
        kind, oid = self.kind, self.oid
        if kind == "tpl":
            from .flake_edit import tpl_to_free
            new = tpl_to_free(pg, [("tpl", oid)])               # 這一步就記了復原
            if not new:
                return False
            kind, oid = new[0]
        else:
            pg.snapshot("改點的座標")
        ob = pg.pe._obj(kind, oid)
        if ob is None:
            return False
        ob["pts"] = geom.snap(np.asarray(pts, float)).tolist()
        if kind == "free":
            from . import flake_shapes as FS
            ob["kind"] = "rect" if FS.is_rect(ob["pts"]) else "poly"
        pg.changed()
        pg._fill_flakes()
        pg.fill_props()
        pg.canvas.redraw_soon()
        pg.app.status(f"改好了 {len(pts)} 個點的座標（Ctrl+Z 復原）", "ok")
        self.destroy()
        return True

    def cancel(self):
        self.destroy()
        self.pg.app.status("沒有改", "info")
