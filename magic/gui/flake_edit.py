"""Flake 頁 v0.39：編輯和量測。

  ‧ Size（往外長 / 往內縮）、圓角、放大縮小、對齊 / 等距、一次換很多個東西的 layer
  ‧ 拖邊 / 點（Partial edit，框住好幾個點一起拖 = Stretch）、沿一條線切開、拆開、轉回路徑
  ‧ 整層 Boolean（OR / AND / NOT / XOR，可以先長大、可以拿範本 marker 當減的那一個，存成常用）
  ‧ 範本的 marker / pad 可以刪（匯出拿掉）、換 layer、轉成自己畫的形狀
  ‧ 量測：量間距（自動找兩條邊）、角度尺、折線尺；選一組時的總面積、周長
  ‧ 復原歷史（每一步有名字）、快捷鍵表

全部「先選、再按」：按鈕在右邊屬性欄、右鍵選單；有小視窗的都先畫紫色虛線預覽，按「✓ 套用」才改，可以 Ctrl+Z。
"""
from __future__ import annotations

import copy
import math
import re
import sys
import time
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import boolean as B
from ..layout import electrodes as E
from ..layout import geom
from ..layout import offset as O
from ..layout import project as P
from . import flake_shapes as FS
from . import hotkeys as HK
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"
GHOST = "#7c3aed"
HOT = "#f97316"
SAME = "（同一層）"
ALT_MASK = 0x20000 if sys.platform == "win32" else (0x0010 if sys.platform == "darwin" else 0x0008)
# 單一字母快捷鍵要排除的組合鍵：Windows 的 0x0008 是 NumLock（不能算 Alt，不然開著 NumLock 快捷鍵全部沒反應）
MOD_MASK = (0x0004 | 0x20000) if sys.platform == "win32" else \
    ((0x0004 | 0x0008 | 0x0010) if sys.platform == "darwin" else (0x0004 | 0x0008))


def _num(s, d=None):
    try:
        return float(str(s).replace(",", "").strip())
    except (ValueError, TypeError, tk.TclError):
        return d


def free_of(pg, gid):
    return next((g for g in pg.d["free"] if g["id"] == gid), None)


def item_polys(pg, it, cache=None):
    """這個東西的封閉多邊形（照片不算；contact 組 = contact + 接出去的引線）。"""
    if it[0] == "photo":
        return []
    return [np.asarray(p, float) for p, closed in pg.gs.polys(it, cache) if closed and len(p) >= 3]


def item_layer(pg, it):
    ly = pg.gs.layer_of(it)
    if ly is None:
        return None
    e = pg.layers.find(*ly) or {}
    return [int(ly[0]), int(ly[1]), e.get("name", "")]


def _new_free(pg, pts, layer, kind=None):
    g = {"id": E.new_id("e"), "layer": list(layer), "pts": geom.snap(np.asarray(pts, float)).tolist(),
         "kind": kind or ("rect" if FS.is_rect(pts) else "poly")}
    pg.d["free"].append(g)
    return g


def _select(pg, items):
    pg.sel, pg.multi = None, []
    pg.gs.items = list(items)
    if len(items) == 1 and items[0][0] in ("free", "flake", "text", "inst"):
        pg.sel, pg.gs.items = tuple(items[0]), []
    pg.fill_props()
    pg.canvas.redraw_soon()


def _targets(pg):
    return list(pg.gs._take_single())


# ================================================================== 小視窗共用
class _EditDialog(tk.Toplevel):
    """預覽（紫色虛線）→ ✓ 套用 / 關閉；中間可以捲，按鈕在最下面。"""

    TITLE = ""
    W, H = 400, 420

    def _build(self, page):
        self.pg = page
        self.items = _targets(page)
        self.title(self.TITLE)
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(self.W), T.px(self.H), T.px_min(300), T.px_min(260))
        self.minsize(T.px_min(300), T.px_min(260))
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        self.btns = WrapRow(bot, bg=T.CARD, padx=4)
        self.btns.pack(side="right")
        self.ok_btn = self.btns.add(ttk.Button(self.btns, text="✓ 套用", style=f"{KEY}.Accent.TButton", command=self.apply))
        self.btns.add(ttk.Button(self.btns, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.close))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        self.body = sf.body
        tk.Label(self.body, text=self.TITLE, bg=T.CARD, fg=T.accent(KEY)["text"], font=T.font(11, "bold"),
                 anchor="w").pack(fill="x")
        self.vars = {}
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Destroy>", lambda e: _drop_ghost(self, e), add="+")
        return self.body

    def _grid(self, rows):
        g = tk.Frame(self.body, bg=T.CARD)
        g.pack(fill="x", pady=(6, 0))
        g.columnconfigure(1, weight=1)
        for r, (k, lab, val, unit) in enumerate(rows):
            tk.Label(g, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=1)
            self.vars[k] = tk.StringVar(value=val)
            ttk.Entry(g, textvariable=self.vars[k], width=10).grid(row=r, column=1, sticky="we", padx=(8, 4))
            tk.Label(g, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=r, column=2, sticky="w")
            self.vars[k].trace_add("write", lambda *a: self.preview_soon())
        return g

    def preview_soon(self, ms=250):
        """打字時不要每個字都重算（形狀多的時候會卡）：停 0.25 秒才算。"""
        job = getattr(self, "_pv_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        try:
            self._pv_job = self.after(ms, self._preview_now)
        except tk.TclError:
            self._pv_job = None

    def _preview_now(self):
        self._pv_job = None
        try:
            if self.winfo_exists():
                self.update_preview()
        except tk.TclError:
            pass

    def _info(self):
        self.info = fit_label(tk.Label(self.body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 6)
        self.info.pack(fill="x", pady=(8, 0))

    def set_ghost(self, polys):
        self.pg._edit_ghost = polys or None
        self.pg.canvas.redraw_soon(15)

    def close(self):
        self.pg._edit_ghost = None
        self.pg.canvas.redraw_soon()
        if getattr(self.pg, "_edit_dlg", None) is self:
            self.pg._edit_dlg = None
        try:
            self.destroy()
        except tk.TclError:
            pass

    def update_preview(self):
        raise NotImplementedError

    def apply(self):
        raise NotImplementedError


def _drop_ghost(dlg, e):
    """小視窗不管怎麼被關掉（Esc、右上角 ✕、程式直接 destroy）：畫布上的紫色預覽都拿掉。"""
    if e.widget is not dlg:
        return
    job = getattr(dlg, "_pv_job", None)
    if job is not None:
        try:
            dlg.after_cancel(job)
        except tk.TclError:
            pass
        dlg._pv_job = None
    pg = dlg.pg
    if getattr(pg, "_edit_ghost", None) is not None:
        pg._edit_ghost = None
        try:
            pg.canvas.redraw_soon()
        except tk.TclError:
            pass


def open_dialog(pg, cls):
    d = getattr(pg, "_edit_dlg", None)
    try:
        if d is not None and d.winfo_exists():
            d.close()
    except tk.TclError:
        pass
    if not _targets(pg):
        pg.app.status("先選東西（點一下，或在空白處拖一個框框選）", "warn")
        return None
    pg._edit_dlg = cls(pg)
    return pg._edit_dlg


# ================================================================== Size
class SizeDialog(_EditDialog):
    """⤢ 長大 / 縮小：每條邊往外（正）/ 往內（負）平移；直角或圓角；可以另外加一份、放到別層。"""

    TITLE = "長大 / 縮小（Size）"

    def __init__(self, page):
        super().__init__(page.app.root)
        st = page.st.get("size_dlg") or {}
        self._build(page)
        self._grid([("d", "距離（正 = 往外、負 = 往內）", f"{float(st.get('d', 0.5)):g}", "µm")])
        self.join = tk.StringVar(value=st.get("join", "miter"))
        jr = tk.Frame(self.body, bg=T.CARD)
        jr.pack(fill="x", pady=(4, 0))
        tk.Label(jr, text="轉角", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
        for k, t in (("miter", "直角"), ("round", "圓角")):
            ttk.Radiobutton(jr, text=t, value=k, variable=self.join, style=f"{KEY}.TRadiobutton",
                            command=self.update_preview).pack(side="left", padx=(8, 0))
        self.copy_var = tk.BooleanVar(value=bool(st.get("copy", True)))
        ttk.Checkbutton(self.body, text="另外加一份（原本的留著）", variable=self.copy_var, style=f"{KEY}.TCheckbutton",
                        command=self.update_preview).pack(anchor="w", pady=(4, 0))
        lr = tk.Frame(self.body, bg=T.CARD)
        lr.pack(fill="x", pady=(4, 0))
        tk.Label(lr, text="放到", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
        self.choices = FS.layer_choices(page)
        self.layer_var = tk.StringVar(value=st.get("layer_label") if st.get("layer_label") in
                                      [c[0] for c in self.choices] else SAME)
        self.layer_cb = ttk.Combobox(lr, textvariable=self.layer_var, values=[SAME] + [c[0] for c in self.choices],
                                     state="readonly", width=16)
        self.layer_cb.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.layer_cb.bind("<<ComboboxSelected>>", lambda e: self.update_preview())
        self._info()
        fit_label(tk.Label(self.body, text="做 etch mask、留 overlap：選 contact →「另外加一份」→ 放到 etch 層。"
                                           "往內縮時太細的地方會不見；長大後碰在一起的會合併。contact、範本形狀、文字、區塊本身不會變，"
                                           "一定是另外加一份。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x", pady=(4, 0))
        self.update_preview()

    def out_layer(self):
        i = self.layer_cb.current()
        return None if i <= 0 else self.choices[i - 1][1]

    def _inputs(self):
        """主執行緒：讀欄位、拿到要偏移的多邊形（複製一份，背景算的時候設計改了也沒關係）。→ (key, 輸入) 或 None。"""
        d = _num(self.vars["d"].get())
        if d is None or abs(d) < 1e-6 or abs(d) > 1000:
            return None
        pg = self.pg
        cache = {}
        src = []
        for it in self.items:
            ps = item_polys(pg, it, cache)
            if ps:
                src.append((it, [np.array(p, float) for p in ps], item_layer(pg, it) or pg._electrode_layer()))
        join = self.join.get()
        key = (d, join, tuple(self.items), getattr(pg, "_rev", 0), id(pg.d))
        return key, (d, join, src)

    @staticmethod
    def _calc(inp):
        """背景也可以跑：每個東西往外 / 往內偏移。→ (d, [(item, [新的多邊形], 圖層)])"""
        d, join, src = inp
        return d, [(it, O.offset(ps, d, join), ly) for it, ps, ly in src]

    def compute(self):
        """v0.45：預覽算好的（同樣的距離、轉角、選取、設計沒改）直接用；沒有才現在算。"""
        r = self._inputs()
        if r is None:
            return None
        key, inp = r
        got = getattr(self, "_res", None)
        if got is not None and got[0] == key:
            return got[1]
        out = self._calc(inp)
        self._res = (key, out)
        return out

    def update_preview(self):
        """v0.45：預覽在背景算（形狀多的時候打字、改轉角不會卡），算好才畫紫色虛線。"""
        r = self._inputs()
        if r is None:
            self._show(None)
            return None
        key, inp = r
        got = getattr(self, "_res", None)
        if got is not None and got[0] == key:
            return self._show(got[1])
        self._want = key
        self.info.configure(text="計算中…", fg=T.MUTED)
        app = self.pg.app

        def work():
            out = self._calc(inp)
            app.post(("call", lambda: self._got(key, out)))
        app.submit(work)
        return None

    def _got(self, key, out):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self._res = (key, out)
        if getattr(self, "_want", None) == key:
            self._show(out)

    def _show(self, r):
        if r is None:
            self.set_ghost(None)
            self.info.configure(text="打一個距離（例如 0.5 = 往外 0.5 µm、-0.2 = 往內 0.2 µm）", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
            return None
        d, res = r
        polys = [p for _, ps, _ in res for p in ps]
        self.set_ghost(polys)
        gone = sum(1 for _, ps, _ in res if not ps)
        self.info.configure(text=f"{len(res)} 個東西 → {len(polys)} 個形狀，面積 {B.area(polys):,.3f} µm²" +
                                 (f"；{gone} 個縮到不見了" if gone else "") + "\n畫布上紫色虛線是結果", fg=T.TEXT)
        self.ok_btn.state(["!disabled"] if polys else ["disabled"])
        return r

    def apply(self):
        r = self.compute()
        if r is None:
            return None
        d, res = r
        pg = self.pg
        out_ly = self.out_layer()
        copy_ = bool(self.copy_var.get())
        pg.st["size_dlg"] = {"d": d, "join": self.join.get(), "copy": copy_, "layer_label": self.layer_var.get()}
        pg.snapshot("長大 / 縮小")
        new, by_layer, n_copy = [], {}, 0
        for it, ps, ly in res:
            k, oid = it
            target = list(out_ly or ly)
            inplace = (not copy_) and out_ly is None and k in ("free", "flake")
            if inplace and k == "free":
                g = free_of(pg, oid)
                if ps:
                    g["pts"] = geom.snap(ps[0]).tolist()
                    g.pop("path", None)
                    g["kind"] = "rect" if FS.is_rect(ps[0]) else "poly"
                    new.append(("free", oid))
                    for p in ps[1:]:
                        new.append(("free", _new_free(pg, p, g["layer"])["id"]))
                else:
                    pg.d["free"] = [x for x in pg.d["free"] if x["id"] != oid]
                continue
            if inplace and k == "flake":
                f = pg.flake(oid)
                if ps:
                    f["pts"] = geom.snap(ps[0]).tolist()
                    new.append(("flake", oid))
                continue
            n_copy += 1
            by_layer.setdefault(tuple(target), []).extend(ps)
        for ly, ps in by_layer.items():
            for p in B.fast_union(ps):
                new.append(("free", _new_free(pg, p, list(ly))["id"]))
        pg.changed()
        pg._fill_flakes()
        _select(pg, new)
        pg.app.status(f"{'長大' if d > 0 else '縮小'} {abs(d):g} µm：{len(new)} 個形狀" +
                      ("（另外加的，原本的留著）" if n_copy else "") + "（Ctrl+Z 復原）", "ok")
        self.close()
        return new


# ================================================================== 圓角
class RoundDialog(_EditDialog):
    TITLE = "尖角變圓角"

    def __init__(self, page):
        super().__init__(page.app.root)
        st = page.st.get("round_dlg") or {}
        self._build(page)
        self._grid([("ro", "凸角（往外凸的角）半徑", f"{float(st.get('ro', 1)):g}", "µm"),
                    ("ri", "凹角半徑", f"{float(st.get('ri', st.get('ro', 1))):g}", "µm")])
        self._info()
        fit_label(tk.Label(self.body, text="自己畫的形狀、flake 都可以（不只矩形）；一條邊太短時半徑會自動變小。"
                                           "contact、範本形狀先「⤢ 長大 / 縮小」另外加一份再倒角。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x", pady=(4, 0))
        self.update_preview()

    def compute(self):
        ro, ri = _num(self.vars["ro"].get()), _num(self.vars["ri"].get())
        if ro is None or ri is None or ro < 0 or ri < 0 or (ro == 0 and ri == 0):
            return None
        res = []
        for it in self.items:
            if it[0] == "free":
                g = free_of(self.pg, it[1])
                pts = g["pts"] if g else None
            elif it[0] == "flake":
                f = self.pg.flake(it[1])
                pts = f["pts"] if f else None
            else:
                continue
            if pts:
                res.append((it, O.round_corners(pts, ro, ri)))
        return ro, ri, res

    def update_preview(self):
        r = self.compute()
        if r is None or not r[2]:
            self.set_ghost(None)
            self.info.configure(text="打半徑（> 0）；要選自己畫的矩形 / 多邊形或 flake", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
            return None
        self.set_ghost([p for _, ps in r[2] for p in ps])
        skip = len(self.items) - len(r[2])
        self.info.configure(text=f"{len(r[2])} 個形狀會倒角" + (f"（{skip} 個不是自己畫的形狀 / flake，不會動）" if skip else ""),
                            fg=T.TEXT)
        self.ok_btn.state(["!disabled"])
        return r

    def apply(self):
        r = self.compute()
        if r is None or not r[2]:
            return None
        ro, ri, res = r
        pg = self.pg
        pg.st["round_dlg"] = {"ro": ro, "ri": ri}
        pg.snapshot("圓角")
        for (k, oid), ps in res:
            if not ps:
                continue
            if k == "free":
                g = free_of(pg, oid)
                g["pts"] = geom.snap(ps[0]).tolist()
                g.pop("path", None)
                g["kind"] = "poly"
            else:
                pg.flake(oid)["pts"] = geom.snap(ps[0]).tolist()
        pg.changed()
        pg.fill_props()
        pg.app.status(f"{len(res)} 個形狀倒了圓角（Ctrl+Z 復原）", "ok")
        self.close()
        return res


# ================================================================== 放大縮小
class ScaleDialog(_EditDialog):
    TITLE = "放大縮小（Scale）"

    def __init__(self, page):
        super().__init__(page.app.root)
        st = page.st.get("scale_dlg") or {}
        self._build(page)
        self._grid([("f", "倍率", f"{float(st.get('f', 2)):g}", "×（0.5 = 縮成一半）")])
        self.pivot = tk.StringVar(value=st.get("pivot", "center"))
        pr = tk.Frame(self.body, bg=T.CARD)
        pr.pack(fill="x", pady=(4, 0))
        tk.Label(pr, text="中心", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
        for k, t in (("center", "選取的中心"), ("ll", "選取的左下角")):
            ttk.Radiobutton(pr, text=t, value=k, variable=self.pivot, style=f"{KEY}.TRadiobutton",
                            command=self.update_preview).pack(side="left", padx=(8, 0))
        self._info()
        fit_label(tk.Label(self.body, text="contact 組：數量不變，寬、間距、長度跟著變；文字：字高跟著變；區塊只移位置（裡面的形狀"
                                           "大小不變）；範本形狀、照片不會縮放。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x", pady=(4, 0))
        self.update_preview()

    def pivot_xy(self):
        b = self.pg.gs.core_bbox(self.items)
        if b is None:
            return None
        return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) if self.pivot.get() == "center" else (b[0], b[1])

    def update_preview(self):
        f = _num(self.vars["f"].get())
        pv = self.pivot_xy()
        if f is None or f <= 0 or abs(f - 1) < 1e-9 or f > 1000 or pv is None:
            self.set_ghost(None)
            self.info.configure(text="打倍率（> 0、不是 1）", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
            return None
        c = np.asarray(pv, float)
        polys = [c + (p - c) * f for it in self.items if it[0] not in ("tpl", "photo") for p in item_polys(self.pg, it)]
        self.set_ghost(polys)
        self.info.configure(text=f"× {f:g}，中心 ({pv[0]:,.3f}, {pv[1]:,.3f})", fg=T.TEXT)
        self.ok_btn.state(["!disabled"] if polys else ["disabled"])
        return f, pv

    def apply(self):
        r = self.update_preview()
        if r is None:
            return False
        f, pv = r
        pg = self.pg
        pg.st["scale_dlg"] = {"f": f, "pivot": self.pivot.get()}
        scale_items(pg, self.items, f, pv)
        self.close()
        return True


def scale_items(pg, items, f, pv):
    c = np.asarray(pv, float)

    def S(pts):
        return geom.snap(c + (np.asarray(pts, float) - c) * f).tolist()
    pg.snapshot("放大縮小")
    n = skip = 0
    for k, oid in items:
        if k == "free":
            g = free_of(pg, oid)
            g["pts"] = S(g["pts"])
            if g.get("path"):
                g["path"]["pts"] = S(g["path"]["pts"])
                g["path"]["w"] = round(float(g["path"]["w"]) * f, 4)
                if g["path"].get("ext"):                         # v0.41：延伸也跟著放大縮小
                    g["path"]["ext"] = [round(float(v) * f, 4) for v in g["path"]["ext"]]
        elif k == "flake":
            pg.flake(oid)["pts"] = S(pg.flake(oid)["pts"])
        elif k == "array":
            a = pg.array(oid)
            q = c + (np.array([a["cx"], a["cy"]], float) - c) * f
            a["cx"], a["cy"] = round(float(q[0]), 4), round(float(q[1]), 4)
            a["w"], a["s"] = round(float(a["w"]) * f, 4), round(float(a["s"]) * f, 4)
            a["lengths"] = [round(float(v) * f, 4) for v in E.lengths(a)]
            a["L"] = round(float(a.get("L", 0)) * f, 4)
            a["overhang"] = round(float(a.get("overhang", 0)) * f, 4)
            for kk in ("widths", "offsets"):
                if a.get(kk):
                    a[kk] = [round(float(v) * f, 4) for v in a[kk]]
            for key, ld in pg.d["leads"].items():
                if key.rsplit(":", 1)[0] == oid and ld.get("pts"):
                    ld["pts"] = S(ld["pts"])
        elif k in ("text", "inst"):
            ob = (pg.gs._text if k == "text" else pg.gs._inst)(oid)
            q = c + (np.array([ob["x"], ob["y"]], float) - c) * f
            ob["x"], ob["y"] = round(float(q[0]), 4), round(float(q[1]), 4)
            if k == "text":
                ob["h"] = round(float(ob["h"]) * f, 4)
                if ob.get("stroke"):
                    ob["stroke"] = round(float(ob["stroke"]) * f, 4)
        else:
            skip += 1
            continue
        n += 1
    pg.changed()
    pg._fill_array_fields()
    pg.fill_props()
    pg.app.status(f"× {f:g}：{n} 個" + (f"（{skip} 個範本形狀 / 照片不能縮放，沒動）" if skip else "") + "（Ctrl+Z 復原）", "ok")
    return n


# ================================================================== 對齊、等距
ALIGNS = (("left", "靠左"), ("hcenter", "水平置中"), ("right", "靠右"),
          ("top", "靠上"), ("vcenter", "垂直置中"), ("bottom", "靠下"))


def _item_bbox(pg, it, cache):
    bs = [geom.bbox(p) for p, _ in pg.gs.copy_polys(it, cache) if len(p)]
    return geom.bbox_union(bs) if bs else None


def align(pg, kind, ref="bbox", items=None):
    """對齊：ref = bbox（選取範圍）/ last（最後選的那一個不動，其他對齊它）。"""
    items = list(items) if items is not None else list(pg.gs.items)
    cache = {}
    bbs = [(it, _item_bbox(pg, it, cache)) for it in items]
    bbs = [(it, b) for it, b in bbs if b is not None]
    if len(bbs) < 2:
        pg.app.status("對齊要選兩個以上（框選或 Shift 加選）", "warn")
        return False
    if ref == "last":
        R = bbs[-1][1]
        movers = bbs[:-1]
    else:
        R = geom.bbox_union([b for _, b in bbs])
        movers = bbs
    pg.snapshot("對齊")
    gs = pg.gs
    for it, b in movers:
        dx = dy = 0.0
        if kind == "left":
            dx = R[0] - b[0]
        elif kind == "right":
            dx = R[2] - b[2]
        elif kind == "hcenter":
            dx = (R[0] + R[2]) / 2 - (b[0] + b[2]) / 2
        elif kind == "bottom":
            dy = R[1] - b[1]
        elif kind == "top":
            dy = R[3] - b[3]
        elif kind == "vcenter":
            dy = (R[1] + R[3]) / 2 - (b[1] + b[3]) / 2
        if abs(dx) > 1e-9 or abs(dy) > 1e-9:
            o = gs.orig([it])
            gs.apply(o, dx, dy)
            gs._after_move(o)
    pg.changed()
    pg._fill_array_fields()
    pg.fill_props()
    pg.app.status(f"{dict(ALIGNS).get(kind, kind)}：對齊到" + ("最後選的那一個" if ref == "last" else "選取範圍") + "（Ctrl+Z 復原）", "ok")
    return True


def distribute(pg, axis, items=None):
    """等距排列：最左（最下）和最右（最上）的不動，中間的讓邊到邊的空隙一樣。"""
    items = list(items) if items is not None else list(pg.gs.items)
    cache = {}
    bbs = [(it, _item_bbox(pg, it, cache)) for it in items]
    bbs = [(it, b) for it, b in bbs if b is not None]
    if len(bbs) < 3:
        pg.app.status("等距排列要選三個以上", "warn")
        return False
    i0, i1 = (0, 2) if axis == "x" else (1, 3)
    bbs.sort(key=lambda v: (v[1][i0] + v[1][i1]) / 2)
    total = sum(b[i1] - b[i0] for _, b in bbs)
    span = bbs[-1][1][i1] - bbs[0][1][i0]
    gap = (span - total) / (len(bbs) - 1)
    pg.snapshot("等距排列")
    pos = bbs[0][1][i1] + gap
    gs = pg.gs
    for it, b in bbs[1:-1]:
        dv = pos - b[i0]
        o = gs.orig([it])
        gs.apply(o, dv if axis == "x" else 0.0, dv if axis == "y" else 0.0)
        gs._after_move(o)
        pos += (b[i1] - b[i0]) + gap
    pg.changed()
    pg._fill_array_fields()
    pg.fill_props()
    pg.app.status(f"{'水平' if axis == 'x' else '垂直'}等距：空隙 {gap:,.3f} µm（Ctrl+Z 復原）", "ok")
    return True


# ================================================================== 換 layer
def set_layer_items(pg, items, ly):
    """選的東西全部換到 ly（自己畫的形狀、文字、contact、flake、範本形狀；區塊不能換，裡面的形狀各自有圖層）。"""
    ly = [int(ly[0]), int(ly[1]), ly[2] if len(ly) > 2 else ""]
    pg.snapshot("換 layer")
    n = skip = 0
    edits = pg.d["template"].setdefault("edits", {})
    for k, oid in items:
        if k == "free":
            free_of(pg, oid)["layer"] = list(ly)
        elif k == "text":
            pg.gs._text(oid)["layer"] = list(ly)
        elif k == "array":
            pg.array(oid)["layer"] = list(ly)
        elif k == "flake":
            pg.flake(oid)["layer"] = list(ly)
        elif k == "tpl":
            edits.setdefault(str(oid), {})["layer"] = list(ly)
        else:
            skip += 1
            continue
        n += 1
    pg._tpl_cache = None
    pg.changed()
    pg._fill_flakes()
    pg.fill_props()
    pg.app.status(f"{n} 個換到 {ly[0]}/{ly[1]} {ly[2]}".strip() + (f"（{skip} 個區塊 / 照片不能換）" if skip else "") +
                  "（Ctrl+Z 復原）", "ok")
    from . import flake_modes as FMo                          # v0.50：碰到另一次曝光 → 馬上提醒（可以設成故意連在一起）
    FMo.after_layer_change(pg, items)
    return n


# ================================================================== 範本形狀：刪、轉成自己畫的
def tpl_delete(pg, idx, absorbed=False):
    """範本形狀標成刪掉（匯出時拿掉）。absorbed=True（v0.55）：被合併 / 組合 / 轉成自己畫的吃掉了：
    新的形狀已經包含它，畫面上不畫灰色虛線、也選不到（Delete 刪的才留虛線，可以選了加回來）。"""
    edits = pg.d["template"].setdefault("edits", {})
    for i in idx:
        ed = edits.setdefault(str(i), {})
        ed["del"] = True
        if absorbed:
            ed["absorbed"] = True
        else:
            ed.pop("absorbed", None)
    pg._tpl_cache = None
    pg.gs._tm = (None, {})


def tpl_to_free(pg, items=None):
    """選的範本形狀 → 自己畫的形狀（之後可以改點、倒角、切開…）；範本裡原本那個標成刪掉（匯出只會有新的）。"""
    items = list(items) if items is not None else list(pg.gs.items)
    tm = pg.gs.tpl_items()
    use = [oid for k, oid in items if k == "tpl" and oid in tm]
    if not use:
        pg.app.status("先選範本的 marker / pad（點一下或框選）", "warn")
        return []
    pg.snapshot("範本轉成自己畫的")
    new = []
    for i in use:
        s = tm[i][0]
        if not s.closed or len(s.pts) < 3:
            continue
        new.append(("free", _new_free(pg, s.pts, [int(s.layer), int(s.datatype), s.name or ""])["id"]))
    tpl_delete(pg, use, absorbed=True)
    pg._update_tips()
    pg.changed()
    _select(pg, new)
    pg.app.status(f"{len(new)} 個範本形狀轉成自己畫的形狀（範本原本的那個匯出時拿掉）：可以改點、倒角、切開", "ok")
    return new


# ================================================================== 切開、拆開、轉回路徑
def _single_shape(pg):
    if pg.sel and pg.sel[0] in ("free", "flake"):
        return tuple(pg.sel)
    its = [it for it in pg.gs.items if it[0] in ("free", "flake")]
    return its[0] if len(its) == 1 else None


def start_cut(pg):
    it = _single_shape(pg)
    if it is None:
        pg.app.status("先選一個自己畫的形狀或 flake，再按「✂ 切開」", "warn")
        return False
    if pg.mode != "select":
        pg.cancel_mode()
    pg.start_mode("cut", it)
    return True


def cut_click(pg, e, x, y):
    it = pg.mode_arg
    q = pg._draw_pt(e, x, y, pg.measure)
    pg.measure.append(q)
    if len(pg.measure) < 2:
        pg.canvas.redraw_soon()
        return None
    p1, p2 = pg.measure
    pg.measure = []
    k, oid = it
    ob = free_of(pg, oid) if k == "free" else pg.flake(oid)
    if ob is None:
        pg.cancel_mode()
        return None
    pieces = O.cut(ob["pts"], p1, p2)
    if len(pieces) < 2:
        pg.app.status("這條線沒有穿過形狀（線會往兩邊延長）：再點兩點", "warn")
        pg.canvas.redraw_soon()
        return None
    pg.snapshot("切開")
    new = [it]
    ob["pts"] = geom.snap(pieces[0]).tolist()
    if k == "free":
        ob.pop("path", None)
        ob["kind"] = "rect" if FS.is_rect(pieces[0]) else "poly"
        for p in pieces[1:]:
            new.append(("free", _new_free(pg, p, ob["layer"])["id"]))
    else:
        for j, p in enumerate(pieces[1:], 2):
            f = copy.deepcopy(ob)
            f["id"] = E.new_id("f")
            f["pts"] = geom.snap(p).tolist()
            f["name"] = f"{ob.get('name', 'flake')}_{j}"
            pg.d["flakes"].append(f)
            new.append(("flake", f["id"]))
    pg.cancel_mode()
    pg.changed()
    pg._fill_flakes()
    _select(pg, new)
    pg.app.status(f"切成 {len(new)} 塊（都選著，可以分別拖；Ctrl+Z 復原）", "ok")
    return new


def separate_selected(pg, items=None):
    items = list(items) if items is not None else list(pg.gs._take_single())
    frees = [oid for k, oid in items if k == "free"]
    if not frees:
        pg.app.status("先選自己畫的形狀", "warn")
        return []
    res = [(oid, O.separate(free_of(pg, oid)["pts"])) for oid in frees]
    res = [(oid, ps) for oid, ps in res if len(ps) >= 2]
    if not res:
        pg.app.status("選的形狀都是一整塊，不用拆", "info")
        return []
    pg.snapshot("拆開")
    new = []
    for oid, ps in res:
        g = free_of(pg, oid)
        g["pts"] = geom.snap(ps[0]).tolist()
        g.pop("path", None)
        g["kind"] = "rect" if FS.is_rect(ps[0]) else "poly"
        new.append(("free", oid))
        for p in ps[1:]:
            new.append(("free", _new_free(pg, p, g["layer"])["id"]))
    pg.changed()
    _select(pg, new)
    pg.app.status(f"拆成 {len(new)} 塊（Ctrl+Z 復原）", "ok")
    return new


def to_path_selected(pg, items=None):
    items = list(items) if items is not None else list(pg.gs._take_single())
    frees = [free_of(pg, oid) for k, oid in items if k == "free"]
    frees = [g for g in frees if g is not None and not g.get("path")]
    if not frees:
        pg.app.status("先選自己畫的長條形（已經是路徑的不用轉）", "warn")
        return 0
    res = [(g, O.to_path(g["pts"])) for g in frees]
    ok = [(g, r) for g, r in res if r is not None]
    if not ok:
        pg.app.status("看不出是路徑：要是長條形（矩形，或左右兩邊的點一對一對、寬度一樣）", "warn")
        return 0
    pg.snapshot("轉成路徑")
    for g, (cl, w) in ok:
        g["path"] = {"pts": [[round(p[0], 4), round(p[1], 4)] for p in cl], "w": round(float(w), 4)}
        g["pts"] = geom.snap(O.path_polygon(cl, w)).tolist()
        g["kind"] = "path"
    pg.changed()
    pg.fill_props()
    pg.app.status(f"{len(ok)} 個轉成路徑（右邊可以改寬度和轉折點）" +
                  (f"；{len(frees) - len(ok)} 個看不出是路徑，沒動" if len(ok) < len(frees) else ""), "ok")
    return len(ok)


# ================================================================== Partial edit（拖邊 / 點）
class PartialTool:
    """「⬚ 拖邊 / 點」：靠近一條邊 → 變粗變橘，拖 = 整條邊平移（相鄰的邊方向不變，只是拉長縮短；Shift = 自由移動）；
    點一個頂點 = 選它（Shift 加選），拖 = 選的頂點一起動；空白處拖框 = 框選頂點（可以跨好幾個形狀 = Stretch）。
    自己畫的形狀、flake 可以；contact 用原本的把手。
    v0.53：範本形狀（版圖的 marker / pad）也抓得到：第一次動它（拖、點邊加點）會自動轉成自己畫的形狀
    （範本原本那個匯出時拿掉；Ctrl+Z 可以退回去）。
    v0.50：點一下邊（沒拖）= 在那裡加一個頂點；Ctrl + 拖邊 = 加一個頂點並拖它（拉出尖角）；
    拖頂點、加頂點都會吸附到別的形狀的頂點 / 邊的中點（按住 Alt 不吸附）；滑過頂點狀態列寫座標。"""

    def __init__(self, page):
        self.pg = page
        self.reset()

    def reset(self):
        self.hover = None             # ("e", kind, oid, i) / ("v", kind, oid, i)
        self.verts = []               # [(kind, oid, i)]
        self.drag = None
        self.box = None
        self.mark = None              # v0.50：吸到哪裡 (x, y, 種類)
        self._targets = None
        self._adopted = False         # v0.53：這一下是不是把範本形狀轉成自己畫的

    # ---- v0.50 吸附：別的形狀的頂點 / 邊的中點（自己正在改的那幾個不算）
    def _snap_targets(self, exclude):
        pg = self.pg
        try:
            polys, bbs = pg.gs.snap_polys()
        except Exception:                                    # noqa: BLE001 - 吸附只是方便，失敗就不吸
            return [], np.zeros((0, 4))
        ex = []
        for kind, oid in exclude:
            ob = self._obj(kind, oid)
            if ob is not None and len(ob["pts"]):
                ex.append(np.asarray(ob["pts"], float))
        keep = []
        for i, it in enumerate(polys):
            p = it[0]
            if any(len(p) == len(q) and np.allclose(p, q, atol=1e-6) for q in ex):
                continue
            keep.append(i)
        return [polys[i] for i in keep], (bbs[keep] if len(keep) else np.zeros((0, 4)))

    def snap(self, x, y, tol_px=10):
        """→ (x, y, 種類) 或 None：最近的頂點 / 邊的中點（Alt = 不吸）。"""
        from ..layout import snapping as SN
        pg = self.pg
        if getattr(pg, "_no_snap", False) or self._targets is None:
            return None
        polys, bbs = self._targets
        if not len(bbs):
            return None
        tol = tol_px / pg.canvas.s
        m = (bbs[:, 0] - tol <= x) & (bbs[:, 2] + tol >= x) & (bbs[:, 1] - tol <= y) & (bbs[:, 3] + tol >= y)
        near = [polys[i] for i in np.nonzero(m)[0][:400]]
        return SN.find(near, x, y, tol, kinds=("vertex", "mid")) if near else None

    def insert_at(self, kind, oid, i, x, y):
        """第 i 條邊上加一個頂點（點在 (x, y) 投影到邊上；附近有別的形狀的頂點 / 中點 → 對齊它）。→ 新頂點的編號或 None。"""
        from ..layout import coords as CO
        ob = self._obj(kind, oid)
        if ob is None:
            return None
        self._targets = self._snap_targets([(kind, oid)])
        hit = self.snap(x, y)
        n = len(ob["pts"])
        a, b = ob["pts"][i % n], ob["pts"][(i + 1) % n]
        q = (hit[0], hit[1]) if hit is not None else (x, y)
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)          # 自己這條邊的中點也吸
        if hit is None and math.hypot(x - mid[0], y - mid[1]) * self.pg.canvas.s <= 8 and not getattr(self.pg, "_no_snap", False):
            q, hit = mid, (mid[0], mid[1], "mid")
        res = CO.insert_on_edge(ob["pts"], i, q)
        self.mark = hit
        if res is None:
            return None
        new, j = res
        self._set(kind, ob, new)
        self.verts = [(kind, oid, j)]
        return j

    # ---- 形狀
    def _shapes(self, tpl=True, near=None):
        pg = self.pg
        hid = pg.hidden_layers()
        out = []
        if pg.show.get("electrode", True):
            for g in pg.d["free"]:
                if hid and (int(g["layer"][0]), int(g["layer"][1])) in hid:
                    continue
                out.append(("free", g["id"], g["pts"]))
        if pg.show.get("flake", True):
            for f in pg.d["flakes"]:
                if f.get("visible", True) and not (hid and (int(f["layer"][0]), int(f["layer"][1])) in hid):
                    out.append(("flake", f["id"], f["pts"]))
        if tpl:                                                   # v0.53：範本形狀（一動就轉成自己畫的）
            for i, (sh, b) in self._tpl().items():
                if near is not None and (b[0] - near[2] > near[0] or b[2] + near[2] < near[0] or
                                         b[1] - near[2] > near[1] or b[3] + near[2] < near[1]):
                    continue                                      # 範本可能有上千個：先用外框篩掉遠的
                if sh.closed and len(sh.pts) >= 3 and not sh.meta.get("deleted"):
                    out.append(("tpl", i, sh.pts))
        return out

    def _tpl(self):
        try:
            return self.pg.gs.tpl_items()
        except Exception:                                    # noqa: BLE001 - 沒有範本就當沒有
            return {}

    def _obj(self, kind, oid):
        if kind == "tpl":                                    # 範本形狀：唯讀（要改先 _adopt）
            it = self._tpl().get(oid)
            return {"pts": [[float(q[0]), float(q[1])] for q in it[0].pts]} if it is not None else None
        return free_of(self.pg, oid) if kind == "free" else self.pg.flake(oid)

    def _adopt(self, e, h):
        """v0.53：抓到的是範本形狀 → 先轉成自己畫的形狀，再重新找滑鼠下面那個點 / 邊。→ 新的 hit 或 None。"""
        if h is None or h[1] != "tpl":
            return h
        pg = self.pg
        it = pg.gs.tpl_items().get(h[2])
        if it is None or not it[0].closed or len(it[0].pts) < 3:
            return None
        sh = it[0]
        pg.snapshot("範本轉成自己畫的")                       # 不用 tpl_to_free：它會換選取、重填右邊（拖到一半不要動到）
        g = _new_free(pg, sh.pts, [int(sh.layer), int(sh.datatype), sh.name or ""])
        tpl_delete(pg, [h[2]], absorbed=True)
        pg._update_tips()
        pg.changed()
        new = [("free", g["id"])]
        pg.app.status("範本形狀轉成自己畫的形狀（範本原本那個匯出時拿掉；Ctrl+Z 退回）", "info")
        self._adopted = True
        if h[0] == "in":                                      # 點在形狀裡面：直接用轉好的那個
            return ("in", new[0][0], new[0][1], 0)
        ob = self._obj(*new[0])
        if ob is not None and 0 <= h[3] < len(ob["pts"]):      # 轉好的點順序一樣：同一條邊 / 同一個頂點
            return (h[0], new[0][0], new[0][1], h[3])
        h2 = self.hit(e.x, e.y)
        return h2 if h2 is not None and h2[1] != "tpl" else None

    def shape_at(self, x, y):
        """v0.53（像 KLayout 的局部模式）：點在形狀裡面（不是邊、頂點）→ ("in", kind, oid, 0)；最小的那個優先。"""
        best = None
        for kind, oid, pts in self._shapes(near=(x, y, 0.0)):
            if len(pts) < 3:
                continue
            p = np.asarray(pts, float)
            if geom.inside(p, x, y):
                a = abs(geom.area(p))
                if best is None or a < best[0]:
                    best = (a, ("in", kind, oid, 0))
        return None if best is None else best[1]

    def hit(self, u, v):
        cv = self.pg.canvas
        best_v = best_e = None
        wx, wy = cv.s2w(u, v)
        for kind, oid, pts in self._shapes(near=(wx, wy, 12.0 / max(cv.s, 1e-12))):
            if len(pts) < 2:
                continue
            sp = cv.pts2s(pts)
            if (sp[:, 0].min() - 10 > u or sp[:, 0].max() + 10 < u or sp[:, 1].min() - 10 > v or sp[:, 1].max() + 10 < v):
                continue
            dd = np.hypot(sp[:, 0] - u, sp[:, 1] - v)
            k = int(np.argmin(dd))
            if dd[k] <= 7 and (best_v is None or dd[k] < best_v[0]):
                best_v = (dd[k], ("v", kind, oid, k))
            a, b = sp, np.roll(sp, -1, axis=0)
            ab = b - a
            L2 = (ab ** 2).sum(axis=1)
            L2[L2 < 1e-12] = 1e-12
            t = np.clip(((np.array([u, v]) - a) * ab).sum(axis=1) / L2, 0, 1)
            de = np.hypot(*(a + ab * t[:, None] - np.array([u, v])).T)
            k = int(np.argmin(de))
            if de[k] <= 8 and (best_e is None or de[k] < best_e[0]):
                best_e = (de[k], ("e", kind, oid, k))
        if best_v is not None:
            return best_v[1]
        return best_e[1] if best_e is not None else None

    # ---- 滑鼠
    def motion(self, e, x, y):
        h = self.hit(e.x, e.y)
        if h != self.hover:
            self.hover = h
            if h is not None and h[0] == "v":                 # v0.50：滑過頂點 = 狀態列寫座標
                ob = self._obj(h[1], h[2])
                if ob is not None and 0 <= h[3] < len(ob["pts"]):
                    q = ob["pts"][h[3]]
                    self.pg.app.status(f"頂點 #{h[3] + 1}：x {float(q[0]):,.3f}、y {float(q[1]):,.3f} µm（拖 = 移動；"
                                       "會吸附到別的形狀的頂點 / 中點，Alt 不吸）", "info")
            elif h is not None:
                self.pg.app.status("邊：拖 = 整條邊平移（Shift 自由移動）；點一下 = 在這裡加一個頂點；"
                                   "Ctrl + 拖 = 加一個頂點拉出去", "info")
            if h is not None and h[1] == "tpl":                 # v0.53
                self.pg.app.status("範本形狀：一動（拖、點邊加點）就會轉成自己畫的形狀，範本原本那個匯出時拿掉"
                                   "（Ctrl+Z 退回）", "info")
            self.pg.canvas.redraw_soon(15, light=True)       # v0.44：滑過去的邊 / 點：只重畫上面那一層

    def press(self, e, x, y):
        pg = self.pg
        shift = bool(getattr(e, "state", 0) & 0x0001)
        h = self.hit(e.x, e.y)
        self._adopted = False
        if h is not None and h[1] == "tpl":
            h = self._adopt(e, h)
            if h is None:
                pg.canvas.redraw_soon()
                return
        self.hover = h
        if h is None:
            inside = self.shape_at(x, y)                      # v0.53：點在形狀裡面 = 整個形狀（所有頂點）一起選、拖
            if inside is not None and inside[1] == "tpl":
                inside = self._adopt(e, inside)
            if inside is not None:
                _, kind, oid, _ = inside
                ob = self._obj(kind, oid)
                allv = [(kind, oid, i) for i in range(len(ob["pts"]))] if ob is not None else []
                if shift:
                    self.verts += [v for v in allv if v not in self.verts]
                else:
                    self.verts = allv
                if allv:
                    pg.snapshot("拖形狀")
                    self._start_vdrag(x, y, allv[0])
                    pg.app.status(("範本形狀轉成自己畫的形狀；" if self._adopted else "") +
                                  f"選了整個形狀（{len(allv)} 個頂點）：拖 = 整個移動；點邊 / 頂點 = 只動那裡", "info")
                pg.canvas.redraw_soon()
                return
            if not shift:
                self.verts = []
            self.box = [(x, y), (x, y)]
            pg.canvas.redraw_soon()
            return
        if h[0] == "v":
            vk = (h[1], h[2], h[3])
            if shift:
                if vk in self.verts:
                    self.verts.remove(vk)
                else:
                    self.verts.append(vk)
                pg.canvas.redraw_soon()
                return
            if vk not in self.verts:
                self.verts = [vk]
            pg.snapshot("拖頂點")
            self._start_vdrag(x, y, vk)
        else:
            _, kind, oid, i = h
            ob = self._obj(kind, oid)
            if bool(getattr(e, "state", 0) & 0x0004):        # v0.50：Ctrl + 拖邊 = 加一個頂點，拖它拉出去
                pg.snapshot("加頂點")
                j = self.insert_at(kind, oid, i, x, y)
                if j is not None:
                    self._start_vdrag(x, y, (kind, oid, j), inserted=True)
                    pg.changed()
                    pg.canvas.redraw_soon()
                    return
                pg.undo_stack.pop() if pg.undo_stack else None
            pg.snapshot("拖邊")
            self.verts = []
            self.drag = {"kind": "e", "x0": x, "y0": y, "orig": {(kind, oid): copy.deepcopy(ob["pts"])},
                         "edge": (kind, oid, i), "moved": False}
        pg.canvas.redraw_soon()

    def _start_vdrag(self, x, y, vk, inserted=False):
        orig = {}
        for kind, oid, _ in self.verts:
            ob = self._obj(kind, oid)
            if ob is not None:
                orig[(kind, oid)] = copy.deepcopy(ob["pts"])
        ob = self._obj(vk[0], vk[1])
        base = tuple(map(float, ob["pts"][vk[2]])) if ob is not None and 0 <= vk[2] < len(ob["pts"]) else (x, y)
        self._targets = self._snap_targets(list(orig))
        self.drag = {"kind": "v", "x0": x, "y0": y, "orig": orig, "moved": inserted, "lead": vk, "base": base,
                     "inserted": inserted}

    def drag_to(self, e, x, y):
        pg = self.pg
        if self.box is not None:
            self.box[1] = (x, y)
            pg.canvas.redraw_soon(20, light=True)
            return
        dr = self.drag
        if dr is None:
            return
        dx, dy = x - dr["x0"], y - dr["y0"]
        if not dr["moved"] and math.hypot(dx, dy) * pg.canvas.s < 3:
            return
        dr["moved"] = True
        shift = bool(getattr(e, "state", 0) & 0x0001)
        self.mark = None
        hit = None
        if dr["kind"] == "v" and not shift and dr.get("base") is not None:   # v0.50：拖的那個頂點吸到別的形狀
            bx, by = dr["base"]
            hit = self.snap(bx + dx, by + dy)
            if hit is not None:
                dx, dy = hit[0] - bx, hit[1] - by
                self.mark = hit
        if pg.grid(snap=True) and hit is None:
            dx, dy = pg.grid_xy(dx, dy)
        if dr["kind"] == "v":
            if shift:                                             # Shift：鎖水平 / 垂直
                if abs(dx) >= abs(dy):
                    dy = 0.0
                else:
                    dx = 0.0
            for (kind, oid), pts in dr["orig"].items():
                ob = self._obj(kind, oid)
                if ob is None:
                    continue
                new = [list(q) for q in pts]
                for k2, o2, i in self.verts:
                    if (k2, o2) == (kind, oid) and 0 <= i < len(new):
                        new[i] = [round(pts[i][0] + dx, 4), round(pts[i][1] + dy, 4)]
                self._set(kind, ob, new)
            from ..layout.snapping import MARK
            pg.app.status(f"拖 {len(self.verts)} 個頂點：Δx {dx:+,.3f}、Δy {dy:+,.3f} µm" +
                          (f"（吸到{MARK.get(hit[2], '')}）" if hit is not None else ""), "info")
        else:
            kind, oid, i = dr["edge"]
            pts = dr["orig"][(kind, oid)]
            ob = self._obj(kind, oid)
            new, s = move_edge(pts, i, dx, dy, free=shift)
            self._set(kind, ob, new)
            pg.app.status(f"拖邊：{'Δx %+.3f、Δy %+.3f' % (dx, dy) if shift else '往外 %+.3f' % s} µm"
                          "（Shift = 自由移動）", "info")
        pg.changed()

    def _set(self, kind, ob, new):
        ob["pts"] = geom.snap(np.asarray(new, float)).tolist()
        if kind == "free":
            if ob.pop("path", None) is not None or ob.get("kind") == "rect":
                ob["kind"] = "rect" if FS.is_rect(ob["pts"]) else "poly"

    def release(self, e, x, y):
        pg = self.pg
        if self.box is not None:
            (x0, y0), _ = self.box
            self.box = None
            bx = (min(x0, x), min(y0, y), max(x0, x), max(y0, y))
            shift = bool(getattr(e, "state", 0) & 0x0001)
            got = []
            for kind, oid, pts in self._shapes(tpl=False):           # 範本形狀不框（要改先點它一下 = 轉成自己畫的）
                for i, q in enumerate(pts):
                    if bx[0] <= q[0] <= bx[2] and bx[1] <= q[1] <= bx[3]:
                        got.append((kind, oid, i))
            self.verts = (self.verts + [g for g in got if g not in self.verts]) if shift else got
            pg.app.status(f"選了 {len(self.verts)} 個頂點：拖其中一個 = 全部一起動（Shift 鎖水平 / 垂直）", "info")
            pg.canvas.redraw_soon()
            return
        dr = self.drag
        self.drag = None
        self.mark = None
        if dr is None:
            return
        if not dr["moved"]:
            if pg.undo_stack:
                pg.undo_stack.pop()
            if dr["kind"] == "e":                            # v0.50：點一下邊（沒拖）= 在這裡加一個頂點
                kind, oid, i = dr["edge"]
                pg.snapshot("加頂點")
                j = self.insert_at(kind, oid, i, dr["x0"], dr["y0"])
                if j is None:
                    if pg.undo_stack:
                        pg.undo_stack.pop()
                    pg.app.status("太靠近頂點了：在邊的中間點一下才會加點", "warn")
                    pg.canvas.redraw_soon()
                    return
                ob = self._obj(kind, oid)
                q = ob["pts"][j]
                pg.changed()
                pg._fill_flakes()
                pg.fill_props()
                pg.app.status(("範本形狀轉成自己畫的形狀，" if getattr(self, "_adopted", False) else "") +
                              f"加了頂點 #{j + 1}：x {float(q[0]):,.3f}、y {float(q[1]):,.3f} µm（已選著，可以直接拖；"
                              "Ctrl+Z 復原）", "ok")
            return
        pg.changed()                                     # v0.44：拖曳中略過的（存檔記號、步驟打勾）放開時更新
        pg._fill_flakes()
        pg.fill_props()

    def draw(self, cv):
        h = self.hover
        if h is not None:
            ob = self._obj(h[1], h[2])
            if ob is not None and 0 <= h[3] < len(ob["pts"]):
                q = ob["pts"][h[3]]
                if h[0] == "e":
                    q2 = ob["pts"][(h[3] + 1) % len(ob["pts"])]
                    cv.poly([q, q2], outline=HOT, width=4, closed=False)
                else:
                    cv.handle(q[0], q[1], r=6, fill="#ffffff", outline=HOT)
        for kind, oid, i in self.verts:
            ob = self._obj(kind, oid)
            if ob is not None and 0 <= i < len(ob["pts"]):
                q = ob["pts"][i]
                cv.handle(q[0], q[1], r=5, fill=HOT, outline="#7c2d12")
        if self.box is not None:
            (x0, y0), (x1, y1) = self.box
            cv.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], outline=HOT, width=1, dash=(4, 3))
        mk = self.mark                                        # v0.50：吸到別的形狀的頂點 / 中點
        if mk is not None:
            u, v = cv.w2s(mk[0], mk[1])
            col = "#e11d48"
            if mk[2] == "vertex":
                cv.cv.create_rectangle(u - 6, v - 6, u + 6, v + 6, outline=col, width=2)
            else:
                cv.cv.create_polygon(u, v - 7, u + 7, v + 6, u - 7, v + 6, outline=col, fill="", width=2)


def move_edge(pts, i, dx, dy, free=False):
    """第 i 條邊（點 i → i+1）平移：free = 兩個端點都加 (dx, dy)；不然沿邊的法線移（拖的量投影上去），
    兩個端點各沿相鄰的邊滑動（相鄰的邊方向不變，矩形還是矩形）。→ (新的點, 往外移了多少)。"""
    p = np.asarray(pts, float)
    n = len(p)
    a, b = p[i], p[(i + 1) % n]
    ev = b - a
    L = float(np.hypot(*ev))
    new = p.copy()
    if free or L < 1e-12:
        new[i] = a + (dx, dy)
        new[(i + 1) % n] = b + (dx, dy)
        return new.tolist(), 0.0
    u = ev / L
    nrm = np.array([u[1], -u[0]])
    if geom.area(p) < 0:
        nrm = -nrm                                      # 外面 = 法線的方向
    s = float(np.array([dx, dy]) @ nrm)
    off = nrm * s
    a2, b2 = a + off, b + off
    pa, pb = p[i - 1], p[(i + 2) % n]                  # 相鄰兩條邊的另一端
    for idx, q, base, far in ((i, a2, a, pa), ((i + 1) % n, b2, b, pb)):
        dv = base - far                                   # 相鄰的邊的方向（不變）
        hit = B._seg_inter(q, u, far, dv) if float(np.hypot(*dv)) > 1e-12 else None
        new[idx] = q + u * hit[0] if hit is not None else q
    return new.tolist(), s


# ================================================================== 量測
from ..layout import rulers as RU                             # v0.53：尺的種類照 KLayout

RULER_KINDS = RU.KINDS


def ruler_kind(pg):
    k = pg.st.get("ruler_kind", "line")
    return k if k in dict(RULER_KINDS) else "line"


def measure_click(pg, e, x, y):
    """量距離的點（照 KLayout 的尺：尺 / 多段尺 / 十字 / 自動量 / 量邊長 / 角度 / 半徑 / 橢圓 / 方框）
    → 點夠了就留下一條尺規。回傳 True = 處理了（尺 = 頁面原本的兩點量法）。"""
    from . import flake_extra as FX
    k = ruler_kind(pg)
    if k == "line":
        return False
    if k == "edge":                                           # v0.53 量邊長
        ed = edge_at(pg, x, y)
        if ed is None:
            pg.app.status("附近沒有邊：把滑鼠移到一條邊上（會變粗）再點", "warn")
            return True
        FX.add_ruler(pg, ed[0], ed[1])
        pg._edge_preview = None
        pg.app.status(f"邊長 {math.dist(ed[0], ed[1]):,.3f} µm：留在畫面上了", "ok")
        pg.canvas.redraw_soon()
        return True
    if k == "gap":
        g = gap_at(pg, x, y)
        if g is None:
            pg.app.status("找不到附近的兩條邊：把滑鼠移到兩個形狀中間（量間距）或形狀裡面（量寬度）", "warn")
            return True
        FX.add_ruler(pg, g[0], g[1])
        pg.app.status(f"{'寬度' if g[2] == 'width' else '間距'} {math.hypot(g[1][0] - g[0][0], g[1][1] - g[0][1]):.3f} µm："
                      "留在畫面上了", "ok")
        return True
    q = pg._draw_pt(e, x, y, pg.measure)
    if k in ("box", "ellipse") and pg.measure and getattr(e, "state", 0) & 0x0001:
        q = _square(pg.measure[0], q)                          # Shift：正方形 / 圓
    pg.measure.append(q)
    need = RU.CLICKS.get(k)
    if need and len(pg.measure) >= need:
        pts = list(pg.measure[:need])
        pg.measure = []
        pg._rubber = None
        if k in ("box", "ellipse") and (abs(pts[1][0] - pts[0][0]) < 1e-9 or abs(pts[1][1] - pts[0][1]) < 1e-9):
            pg.app.status("兩點要拉開（寬、高都不能是 0）：再點一次", "warn")
        elif k == "radius" and RU.circle3(*pts) is None:
            pg.app.status("三點在一直線上，畫不出圓：再點三點", "warn")
        else:
            add_ruler_kind(pg, k, pts)
            pg.app.status(f"{RU.NAMES[k]}：{RU.label(k, pts)}（留在畫面上了）", "ok")
    elif need and need > 1:
        pg.app.status(f"{RU.NAMES[k]}：第 {len(pg.measure)} / {need} 點（Backspace 退一點、Esc 取消）", "info")
    pg.canvas.redraw_soon()
    return True


def _square(a, b):
    s = max(abs(b[0] - a[0]), abs(b[1] - a[1]))
    return (a[0] + math.copysign(s, (b[0] - a[0]) or 1.0), a[1] + math.copysign(s, (b[1] - a[1]) or 1.0))


def edge_at(pg, x, y, tol_px=10):
    """量邊長：滑鼠附近那條邊（範本、自己畫的、flake）→ ((x1, y1), (x2, y2)) 或 None。"""
    R = tol_px / pg.canvas.s
    return RU.nearest_edge(_gap_polys(pg, x, y, R), x, y, R)


def finish_poly_ruler(pg):
    if ruler_kind(pg) != "poly" or len(pg.measure) < 2:
        return False
    pts = [tuple(q) for q in geom.dedupe(np.asarray(pg.measure, float))]
    pg.measure = []
    if len(pts) >= 2:
        add_ruler_kind(pg, "poly", pts)
        pg.app.status(f"折線總長 {geom.path_length(np.asarray(pts, float)):,.3f} µm（{len(pts) - 1} 段）：留在畫面上了", "ok")
    pg.canvas.redraw_soon()
    return True


def add_ruler_kind(pg, kind, pts):
    pg.snapshot("加尺規")
    r = {"kind": kind, "pts": [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in pts]}
    pg.d.setdefault("rulers", []).append(r)
    pg.changed()
    return r


def angle_of(a, v, b):
    return RU.angle_of(a, v, b)


def _gap_polys(pg, x, y, R):
    out = []
    for s, b in pg.placed():
        if s.tag == "template" and s.closed and not s.meta.get("deleted") and not (b[2] < x - R or b[0] > x + R or b[3] < y - R or b[1] > y + R):
            out.append(np.asarray(s.pts, float))
    for s in P.electrode_shapes(pg.d, pg.tips) + P.flake_shapes(pg.d):
        p = np.asarray(s.pts, float)
        if len(p) >= 3:
            bb = geom.bbox(p)
            if not (bb[2] < x - R or bb[0] > x + R or bb[3] < y - R or bb[1] > y + R):
                out.append(p)
    return out


def _nearest_on(p, q):
    a, b = p, np.roll(p, -1, axis=0)
    ab = b - a
    L2 = (ab ** 2).sum(axis=1)
    L2[L2 < 1e-24] = 1e-24
    t = np.clip(((q - a) * ab).sum(axis=1) / L2, 0, 1)
    pr = a + ab * t[:, None]
    d = np.hypot(*(pr - q).T)
    k = int(np.argmin(d))
    return pr[k], float(d[k]), ab[k]


def gap_at(pg, x, y, R_px=80):
    """游標在形狀裡 → 量寬度（最近的邊垂直穿過去）；在外面 → 量最近的兩個形狀之間的間距。→ (p1, p2, 'width' / 'gap') 或 None。"""
    R = R_px / pg.canvas.s
    q = np.array([x, y], float)
    polys = _gap_polys(pg, x, y, R)
    if not polys:
        return None
    inside = [p for p in polys if geom.inside(p, x, y)]
    if inside:
        p = min(inside, key=lambda pp: abs(geom.area(pp)))
        q1, _, e = _nearest_on(p, q)
        nrm = np.array([-e[1], e[0]])
        nrm = nrm / (float(np.hypot(*nrm)) or 1.0)
        if float((q - q1) @ nrm) < 0:
            nrm = -nrm
        hits = [t for t in geom.ray_hit(p, q1 + nrm * 1e-6, nrm) if t > 1e-6]
        if not hits:
            return None
        return tuple(q1), tuple(q1 + nrm * (hits[0] + 1e-6)), "width"
    near = sorted(((_nearest_on(p, q), p) for p in polys), key=lambda v: v[0][1])
    (q1, d1, e), p1 = near[0]
    if d1 > R:
        return None
    nrm = (q - q1)
    nrm = nrm / (float(np.hypot(*nrm)) or 1.0)
    best = None
    for (_, _, _), p in near[1:]:
        for t in geom.ray_hit(p, q1, nrm):
            if t > 1e-6 and t < 2 * R and (best is None or t < best):
                best = t
    if best is None:
        others = [(v[0], v[1]) for v in near[1:]]
        if not others:
            return None
        q2 = _nearest_on(others[0][1], q1)[0]
        return tuple(q1), tuple(q2), "gap"
    return tuple(q1), tuple(q1 + nrm * best), "gap"


def draw_measure(pg, cv):
    """量距離時：角度 / 折線畫到一半的樣子、量間距的預覽。"""
    k = ruler_kind(pg)
    rub = getattr(pg, "_rubber", None)
    if k in ("angle", "poly") and pg.measure:
        pts = list(pg.measure) + ([rub] if rub else [])
        cv.poly(pts, outline="#0ea5e9", width=2, closed=False)
        for q in pg.measure:
            cv.handle(q[0], q[1], r=3, fill="#ffffff", outline="#0369a1")
        if k == "angle" and len(pts) == 3:
            cv.text(pts[1][0], pts[1][1], f"  {angle_of(*pts):.2f}°", "#0369a1", 9, anchor="w")
        if k == "poly" and len(pts) >= 2:
            L = geom.path_length(np.asarray(pts, float))
            cv.text(pts[-1][0], pts[-1][1], f"  共 {L:,.3f} µm", "#0369a1", 9, anchor="w")
    if k in ("radius", "box", "ellipse") and pg.measure:       # v0.53：畫到一半的樣子
        pts = list(pg.measure) + ([rub] if rub else [])
        for q in pg.measure:
            cv.handle(q[0], q[1], r=3, fill="#ffffff", outline="#0369a1")
        need = RU.CLICKS[k]
        if len(pts) >= need:
            for ln in RU.outline(k, pts[:need]):
                cv.poly(ln, outline="#0ea5e9", width=2, closed=False)
            a = RU.anchor(k, pts[:need])
            cv.text(a[0], a[1], f"  {RU.label(k, pts[:need])}", "#0369a1", 9, anchor="w")
        elif len(pts) >= 2:
            cv.poly(pts, outline="#0ea5e9", width=1, closed=False, dash=(4, 2))
    ed = getattr(pg, "_edge_preview", None)
    if k == "edge" and ed is not None:                         # v0.53：量邊長：滑到的邊變粗
        cv.poly([ed[0], ed[1]], outline="#0ea5e9", width=4, closed=False)
        m = ((ed[0][0] + ed[1][0]) / 2, (ed[0][1] + ed[1][1]) / 2)
        cv.text(m[0], m[1], f"  {math.dist(ed[0], ed[1]):,.3f} µm", "#0369a1", 9, anchor="w")
    g = getattr(pg, "_gap_preview", None)
    if k == "gap" and g is not None:
        cv.poly([g[0], g[1]], outline="#0ea5e9", width=2, closed=False, dash=(4, 2))
        d = math.hypot(g[1][0] - g[0][0], g[1][1] - g[0][1])
        cv.text((g[0][0] + g[1][0]) / 2, (g[0][1] + g[1][1]) / 2, f"  {d:.3f} µm", "#0369a1", 9, anchor="w")


_AREA = {}                    # v0.40：總面積的快取（整組移動時形狀的相對位置不變：不用重算）


def _area_key(ps):
    import hashlib
    h = hashlib.blake2b(digest_size=16)
    o = np.asarray(ps[0], float)[0]
    for p in ps:
        h.update(np.round(np.asarray(p, float) - o, 5).astype(np.float64).tobytes())
        h.update(b"|")
    return h.digest()


def area_summary(pg, items, limit=400):
    """選的東西：總面積（重疊只算一次）、總周長 → (面積, 周長) 或 None（太多不算）。"""
    cache = {}
    ps = [p for it in items for p in item_polys(pg, it, cache)]
    if not ps or len(ps) > limit:
        return None
    return _area_of(ps)


def _area_of(ps):
    key = _area_key(ps)
    if key in _AREA:
        return _AREA[key]
    u = B.fast_union(ps)
    per = 0.0
    for p in u:
        for o, hs in O.rings_of(p):
            for r in [o] + list(hs):
                per += geom.path_length(np.vstack([r, r[:1]]))
    if len(_AREA) > 64:
        _AREA.clear()
    _AREA[key] = (B.area(u), per)
    return _AREA[key]


def area_summary_async(pg, items, show, limit=400):
    """右邊屬性欄的總面積：算過的（或形狀很少）直接給；多的在背景算，算好再 show(文字)。→ 現在要顯示的文字。"""
    cache = {}
    ps = [p for it in items for p in item_polys(pg, it, cache)]
    if not ps or len(ps) > limit:
        return ""

    def text(r):
        return f"總面積 {r[0]:,.3f} µm²（重疊只算一次）、周長 {r[1]:,.3f} µm"
    key = _area_key(ps)
    if key in _AREA:
        return text(_AREA[key])
    if len(ps) == 1 and len({tuple(np.round(v, 6)) for v in np.asarray(ps[0], float)}) == len(ps[0]):
        # v0.56：一塊（沒有挖洞的切縫）不用聯集，當場算；兩塊以上一律背景算
        a = np.asarray(ps[0], float)                       # （以前 ≤12 塊當場算：陣列套用後 3 個矩形的聯集在雲端 Windows 要 200 ms）
        return text((abs(geom.area(a)), geom.path_length(np.vstack([a, a[:1]]))))
    ps = [np.array(p, float) for p in ps]

    def work():
        r = _area_of(ps)
        pg.app.post(("call", lambda: show(text(r))))
    pg.app.submit(work)
    return "總面積：計算中…"


def covered_area(pg, f):
    """flake 被 contact / 電極蓋住的面積。"""
    return covered_area_of(f["pts"], [np.asarray(s.pts, float) for s in P.electrode_shapes(pg.d, pg.tips)])


def covered_area_of(fpts, shapes):
    """背景也可以跑：flake 外框 fpts 被 shapes（電極多邊形）蓋住的面積；太多（> 400 個碰到的）→ None。"""
    fp = np.asarray(fpts, float)
    fb = geom.bbox(fp)
    el = [s for s in shapes
          if not (lambda b: b[2] < fb[0] or b[0] > fb[2] or b[3] < fb[1] or b[1] > fb[3])(geom.bbox(s))]
    if not el or len(el) > 400:
        return 0.0 if not el else None
    return B.area(B.intersect([fp], el))


# ================================================================== 整層 Boolean
OPS = (("or", "合併（OR）"), ("and", "取交集（AND）"), ("not", "相減 A − B（NOT）"), ("xor", "只留不重疊的（XOR）"))
SEL = "選起來的東西"


def presets(pg):
    lst = pg.app.state.get("flake_bool_presets")
    if not isinstance(lst, list):
        lst = []
        pg.app.state["flake_bool_presets"] = lst
    return lst


def layer_polys(pg, ly):
    """某一層全部的封閉多邊形（範本的、flake、自己畫的、contact、文字、區塊；刪掉的範本形狀不算）。"""
    out = []
    for s in P.all_shapes(pg.d, pg.tpl, pg.tips):
        if s.tag in ("wafer", "field") or not s.closed or len(s.pts) < 3:
            continue
        if (int(s.layer), int(s.datatype)) == (int(ly[0]), int(ly[1])):
            out.append(np.asarray(s.pts, float))
    return out


class BooleanDialog(tk.Toplevel):
    """⊕ Boolean…：A（某一層或選起來的，可以先長大）○ B（某一層或選起來的）→ 放到哪一層；常用的組合存起來一鍵做。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.pg = page
        self.sel_items = [it for it in page.gs.targets() if it[0] != "photo"]
        self.title("整層 Boolean")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(460), T.px(560), T.px_min(340), T.px_min(320))
        self.minsize(T.px_min(340), T.px_min(320))
        a = T.accent(KEY)
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        self.ok_btn = br.add(ttk.Button(br, text="✓ 套用", style=f"{KEY}.Accent.TButton", command=self.apply))
        self.pv_btn = br.add(ttk.Button(br, text="預覽", style=f"{KEY}.Small.TButton", command=self.preview))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.close))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        body = sf.body
        tk.Label(body, text="⊕ 整層 Boolean", bg=T.CARD, fg=a["text"], font=T.font(11, "bold"), anchor="w").pack(fill="x")
        pr = tk.Frame(body, bg=T.CARD)
        pr.pack(fill="x", pady=(6, 0))
        tk.Label(pr, text="常用", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
        self.preset_var = tk.StringVar(value="")
        self.preset_cb = ttk.Combobox(pr, textvariable=self.preset_var, state="readonly", width=18)
        self.preset_cb.pack(side="left", fill="x", expand=True, padx=(6, 4))
        self.preset_cb.bind("<<ComboboxSelected>>", lambda e: self.load_preset())
        pr2 = WrapRow(body, bg=T.CARD, padx=4)
        pr2.pack(fill="x", pady=(2, 0))
        pr2.add(ttk.Button(pr2, text="☆ 存成常用", style=f"{KEY}.Small.TButton", command=self.save_preset))
        pr2.add(ttk.Button(pr2, text="刪除常用", style=f"{KEY}.Danger.TButton", command=self.delete_preset))
        self.choices = FS.layer_choices(page)
        labs = [c[0] for c in self.choices]
        src = ([f"{SEL}（{len(self.sel_items)} 個）"] if self.sel_items else []) + labs
        self.src_vals = src
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x", pady=(8, 0))
        g.columnconfigure(1, weight=1)
        el = page._electrode_layer()
        dflt_a = src[0] if self.sel_items else next((lb for lb, ly in self.choices if ly[:2] == list(el[:2])), labs[0])
        mk = next((lb for lb, ly in self.choices if (page.layers.find(*ly[:2]) or {}).get("role") == "marker"), labs[0])
        self.a_var, self.b_var = tk.StringVar(value=dflt_a), tk.StringVar(value=mk)
        self.op_var = tk.StringVar(value="not")
        self.size_var = tk.StringVar(value="0")
        self.out_var = tk.StringVar(value=next((lb for lb, ly in self.choices if ly[:2] == list(el[:2])), labs[0]))
        rows = (("A", self.a_var, src), ("A 先長大", None, None), ("運算", None, None), ("B", self.b_var, src),
                ("放到", self.out_var, labs))
        r = 0
        for lab, var, vals in rows:
            tk.Label(g, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="nw", pady=2)
            if lab == "A 先長大":
                f = tk.Frame(g, bg=T.CARD)
                ttk.Entry(f, textvariable=self.size_var, width=8).pack(side="left")
                tk.Label(f, text="µm（0 = 不變，負 = 縮小）", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left", padx=4)
                f.grid(row=r, column=1, sticky="w", padx=(8, 0))
            elif lab == "運算":
                f = tk.Frame(g, bg=T.CARD)
                for k, t in OPS:
                    ttk.Radiobutton(f, text=t, value=k, variable=self.op_var, style=f"{KEY}.TRadiobutton",
                                    command=self._changed).pack(anchor="w")
                f.grid(row=r, column=1, sticky="w", padx=(8, 0))
            else:
                cb = ttk.Combobox(g, textvariable=var, values=vals, state="readonly", width=20)
                cb.grid(row=r, column=1, sticky="we", padx=(8, 0), pady=2)
                cb.bind("<<ComboboxSelected>>", lambda e: self._changed())
            r += 1
        self.keep_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(body, text="保留原本的（只加結果）", variable=self.keep_var, style=f"{KEY}.TCheckbutton").pack(
            anchor="w", pady=(6, 0))
        self.info = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 6)
        self.info.pack(fill="x", pady=(6, 0))
        fit_label(tk.Label(body, text="範例：etch mask = A「11/11」先長大 0.5 µm、相減、B「1/1 marker」、放到 etch 層 →「☆ 存成常用」，"
                                      "之後在「常用」選它按「✓ 套用」就好。範本的層（marker、pad）也可以選；刪掉的範本形狀不算。"
                                      "「不保留原本的」只會拿掉自己畫的形狀。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x", pady=(4, 0))
        self.size_var.trace_add("write", lambda *a: self._changed())
        self.result = None
        self._gen = 0
        self._fill_presets()
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Destroy>", lambda e: _drop_ghost(self, e) if e.widget is self else None, add="+")
        self._changed()

    # ---- 常用
    def _fill_presets(self):
        self.preset_cb.configure(values=[p.get("name", "") for p in presets(self.pg)])

    def spec(self):
        return {"a": self.a_var.get(), "b": self.b_var.get(), "op": self.op_var.get(), "size": self.size_var.get(),
                "out": self.out_var.get(), "keep": bool(self.keep_var.get())}

    def save_preset(self):
        from .flake_dialogs import AskText

        def ok(name):
            name = str(name or "").strip()
            if not name:
                return
            lst = presets(self.pg)
            lst[:] = [p for p in lst if p.get("name") != name]
            sp = self.spec()
            if sp["a"].startswith(SEL):
                sp["a"] = SEL
            if sp["b"].startswith(SEL):
                sp["b"] = SEL
            lst.append(dict(sp, name=name))
            self.pg.app.save_state_soon()
            self._fill_presets()
            self.preset_var.set(name)
            self.pg.app.status(f"存成常用「{name}」：之後在「常用」選它按「✓ 套用」", "ok")
        return AskText(self, "存成常用", "這個組合叫什麼？（例如：做 etch mask）", "做 etch mask", ok)

    def load_preset(self):
        p = next((x for x in presets(self.pg) if x.get("name") == self.preset_var.get()), None)
        if p is None:
            return False
        for var, k in ((self.a_var, "a"), (self.b_var, "b")):
            v = p.get(k, "")
            if v == SEL:
                v = next((s for s in self.src_vals if s.startswith(SEL)), self.src_vals[0])
            if v in self.src_vals:
                var.set(v)
        self.op_var.set(p.get("op", "not"))
        self.size_var.set(str(p.get("size", "0")))
        if p.get("out") in [c[0] for c in self.choices]:
            self.out_var.set(p["out"])
        self.keep_var.set(bool(p.get("keep", True)))
        self._changed()
        return True

    def delete_preset(self):
        lst = presets(self.pg)
        n = len(lst)
        lst[:] = [p for p in lst if p.get("name") != self.preset_var.get()]
        if len(lst) != n:
            self.pg.app.save_state_soon()
            self.preset_var.set("")
            self._fill_presets()
        return len(lst) != n

    # ---- 計算
    def _src(self, label):
        if label.startswith(SEL):
            cache = {}
            return [p for it in self.sel_items for p in item_polys(self.pg, it, cache)]
        ly = next((ly for lb, ly in self.choices if lb == label), None)
        return layer_polys(self.pg, ly) if ly else []

    def _changed(self):
        self.result = None
        self._gen += 1
        self.pg._edit_ghost = None
        self.pg.canvas.redraw_soon()
        self.info.configure(text="按「預覽」看結果（形狀多的話會在背景算幾秒）", fg=T.TEXT)

    def preview(self, on_done=None, sync=False):
        size = _num(self.size_var.get(), None)
        if size is None:
            self.info.configure(text="「A 先長大」要打數字（0 = 不變）", fg=T.WARNING)
            return False
        A, Bp = self._src(self.a_var.get()), self._src(self.b_var.get())
        op = self.op_var.get()
        if not A and op != "or":
            self.info.configure(text="A 是空的（那一層沒有形狀）", fg=T.WARNING)
            return False
        self._gen += 1
        gen = self._gen
        self.info.configure(text=f"計算中…（A {len(A)} 個、B {len(Bp)} 個）", fg=T.TEXT)
        pg = self.pg

        def work():
            t0 = time.perf_counter()
            AA = O.offset(A, size) if abs(size) > 1e-9 else A
            res = B.layer_op(AA, Bp, op)
            dt = time.perf_counter() - t0

            def done():
                if gen != self._gen or not self.winfo_exists():
                    return
                self.result = res
                pg._edit_ghost = res
                pg.canvas.redraw_soon()
                self.info.configure(text=f"結果 {len(res)} 個形狀、面積 {B.area(res):,.3f} µm²（算了 {dt:.1f} 秒）"
                                         "\n畫布上紫色虛線是結果；按「✓ 套用」加進設計", fg=T.TEXT)
                if on_done:
                    on_done(res)
            if sync:
                done()
            else:
                pg.app.post(("call", done))
        if sync:
            work()
        else:
            pg.app.submit(work)
        return True

    def apply(self):
        if self.result is None:
            return self.preview(on_done=lambda res: self.apply())
        pg = self.pg
        out = next((ly for lb, ly in self.choices if lb == self.out_var.get()), pg._electrode_layer())
        pg.snapshot("整層 Boolean")
        removed = 0
        if not self.keep_var.get():
            gone = set()
            for lab in (self.a_var.get(), self.b_var.get()):
                if lab.startswith(SEL):
                    gone |= {oid for k, oid in self.sel_items if k == "free"}
                else:
                    ly = next((ly for lb, ly in self.choices if lb == lab), None)
                    if ly:
                        gone |= {g["id"] for g in pg.d["free"] if [int(v) for v in g["layer"][:2]] == ly[:2]}
            removed = len(gone)
            pg.d["free"] = [g for g in pg.d["free"] if g["id"] not in gone]
        new = [("free", _new_free(pg, p, out)["id"]) for p in self.result]
        pg.changed()
        _select(pg, new)
        pg.app.status(f"Boolean：加了 {len(new)} 個形狀到 {out[0]}/{out[1]}" + (f"，拿掉原本的 {removed} 個" if removed else "") +
                      "（Ctrl+Z 復原）", "ok")
        self.close()
        return new

    def close(self):
        self._gen += 1
        self.pg._edit_ghost = None
        self.pg.canvas.redraw_soon()
        if getattr(self.pg, "_bool_dlg", None) is self:
            self.pg._bool_dlg = None
        try:
            self.destroy()
        except tk.TclError:
            pass


def open_boolean(pg):
    d = getattr(pg, "_bool_dlg", None)
    try:
        if d is not None and d.winfo_exists():
            d.close()
    except tk.TclError:
        pass
    pg._bool_dlg = BooleanDialog(pg)
    return pg._bool_dlg


# ================================================================== 復原歷史
LABELS = {"move_by": "移動", "rotate_items": "旋轉", "make_copies": "複製", "delete": "刪除", "paste": "貼上",
          "mirror_items": "翻轉", "_start_drag": "拖曳", "add_shape": "加形狀", "add_text": "加文字",
          "boolean_op": "合併 / 相減 / 交集", "make_cell": "存成區塊", "place_inst": "放區塊", "explode_inst": "拆開區塊",
          "save_back": "存回區塊", "delete_cell": "刪除區塊", "rename_cell": "區塊改名", "add_ruler": "加尺規",
          "clear_rulers": "清尺規", "delete_ruler": "刪尺規", "_click": "點選 / 拖曳", "delete_selected": "刪除",
          "nudge": "微調位置", "add_array": "加 contact", "place_template": "放樣板", "add_flake": "加 flake",
          "apply_routes": "套用路線", "clear_routes": "清除路線", "reset_tpl": "範本回原位", "reset_photos": "照片回原位",
          "insert_vertex": "加頂點", "delete_vertex": "刪頂點", "set_pts": "改座標", "set_path": "改路徑",
          "explode_selected": "拆成單條", "rotate_selected": "整組旋轉", "reset_tilts": "每條轉回 0°",
          "trim_selected": "裁到 flake 邊緣", "duplicate_selected": "複製", "set_layer": "換圖層", "apply": "改屬性"}


def label_for(caller):
    return LABELS.get(caller, "編輯")


def history_menu(pg, widget=None):
    """◷ 步驟：最近做過的每一步（最新在上），點一步 = 回到做那一步之前。"""
    m = tk.Menu(pg.canvas.cv, tearoff=False)
    stack = pg.undo_stack
    if not stack:
        m.add_command(label="（還沒有可以復原的步驟）", state="disabled")
    for k, snap in enumerate(reversed(stack[-30:])):
        n = k + 1
        lab = snap.get("__label__", "編輯")
        t = snap.get("__time__")
        ts = time.strftime("%H:%M:%S", time.localtime(t)) if t else ""
        m.add_command(label=f"{ts}　復原「{lab}」" + (f"（往回 {n} 步）" if n > 1 else ""),
                      command=lambda n=n: undo_n(pg, n))
    if pg.redo_stack:
        m.add_separator()
        lab = pg.redo_stack[-1].get("__label__", "編輯")
        m.add_command(label=f"重做「{lab}」", command=pg.redo)
    try:
        w = widget or pg.canvas.cv
        m.tk_popup(w.winfo_rootx(), w.winfo_rooty() + w.winfo_height())
    except tk.TclError:
        pass
    finally:
        try:
            m.grab_release()
        except tk.TclError:
            pass
    return m


def undo_n(pg, n):
    k = 0
    while k < n and pg.undo_stack:
        pg.undo()
        k += 1
    pg.app.status(f"往回 {k} 步（Ctrl+Y 重做）", "ok")
    return k


# ================================================================== 快捷鍵
SHORTCUTS = [
    ("檔案", "Ctrl+S", "存設計檔"), ("檔案", "Ctrl+E", "匯出"), ("檔案", "F1 / Ctrl+K", "⌕ 找功能"),
    ("檔案", "Ctrl+1～6、Ctrl+0", "切換頁面（Flake 是 Ctrl+5）"),
    ("復原", "Ctrl+Z", "復原"), ("復原", "Ctrl+Y / Ctrl+Shift+Z", "重做"),
    ("畫圖", "B", "畫矩形"), ("畫圖", "P", "畫多邊形"), ("畫圖", "A", "畫路徑"), ("畫圖", "T", "加文字"),
    ("畫圖", "Shift（畫的時候按住）", "正方形；鎖水平、垂直、45°"),
    ("畫圖", "Enter / 雙擊", "結束多邊形、路徑、折線尺"), ("畫圖", "Backspace", "刪最後一點"),
    ("畫圖", "Alt（按住）", "暫時不吸附"),
    ("編輯", "Ctrl+C / Ctrl+V / Ctrl+D / Ctrl+A", "複製 / 貼在滑鼠的地方 / 原地複製一份 / 全選"),
    ("編輯", "Ctrl+Shift+C", "複製游標 / 滑到的頂點的座標（貼到 Excel 是兩欄）"), ("編輯", "Delete", "刪除選的東西"), ("編輯", "方向鍵 / Shift + 方向鍵", "微調 1 µm / 0.1 µm"),
    ("編輯", "S / V", "選取模式 / 移動模式（按哪裡都拖選著的）"), ("編輯", "Ctrl+L", "換圖層"),
    ("編輯", "M", "移到座標"), ("編輯", "O", "旋轉…"), ("編輯", "L", "局部（拖邊 / 點；點一下邊 = 加頂點）"),
    ("編輯", "Ctrl+G / Ctrl+Shift+G", "存成區塊 / 拆開區塊"), ("編輯", "Esc", "取消正在做的事、取消選取"),
    ("量測", "R", "量距離（尺規）"),
    ("檢視", "F2", "看全部"), ("檢視", "Shift+F2", "縮放到選取的東西"), ("檢視", "Alt + ← / →", "上一個 / 下一個視角"),
    ("檢視", "G", "格點開 / 關"), ("檢視", "F5", "重畫"), ("檢視", "滾輪 / Ctrl + 滾輪", "縮放"),
    ("檢視", "中鍵或右鍵拖曳", "平移"), ("檢視", "右鍵點一下", "選單"), ("說明", "? 或 Ctrl+/", "這張快捷鍵表"),
]


class ShortcutDialog(tk.Toplevel):
    """⌨ 快捷鍵表：分組、可以搜尋。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.pg = page
        self.title("快捷鍵")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(520), T.px(560), T.px_min(360), T.px_min(320))
        self.minsize(T.px_min(360), T.px_min(320))
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bot, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        ttk.Button(bot, text="⌨ 自己加快捷鍵…", style=f"{KEY}.Ghost.TButton",          # v0.47
                   command=lambda: HK.open_dialog(page.app, "Flake")).pack(side="right", padx=(0, 6))
        tk.Label(self, text="⌘ Flake 頁的快捷鍵（單一字母只在畫布上有效，打字時不會誤觸）", bg=T.CARD, fg=T.accent(KEY)["text"],
                 font=T.font(10, "bold"), anchor="w", justify="left", wraplength=T.px(460)).pack(fill="x")
        sr = tk.Frame(self, bg=T.CARD)
        sr.pack(fill="x", pady=(6, 4))
        tk.Label(sr, text="找", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
        self.q = tk.StringVar()
        e = ttk.Entry(sr, textvariable=self.q)
        e.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.q.trace_add("write", lambda *a: self.fill())
        tf = tk.Frame(self, bg=T.CARD)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=("key", "what"), show="tree headings", style=f"{KEY}.Treeview")
        self.tree.heading("#0", text="分組")
        self.tree.heading("key", text="按鍵")
        self.tree.heading("what", text="做什麼")
        self.tree.column("#0", width=T.px(70), stretch=False)
        self.tree.column("key", width=T.px(170), stretch=False)
        self.tree.column("what", width=T.px(220), stretch=True)
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.bind("<Escape>", lambda ev: self.destroy())
        e.focus_set()
        self.fill()

    def fill(self):
        q = self.q.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        groups = {}
        n = 0
        for g, k, w in SHORTCUTS:
            if q and q not in (g + k + w).lower():
                continue
            if g not in groups:
                groups[g] = self.tree.insert("", "end", text=g, open=True)
            self.tree.insert(groups[g], "end", text="", values=(k, w))
            n += 1
        for lab, k in sorted(HK.page_map(self.pg.app, "Flake").items(), key=lambda t: t[1]):     # v0.47：自己加的
            w = f"按「{HK.guide.norm(lab)}」"
            if q and q not in ("自訂" + k + w).lower():
                continue
            if "自訂" not in groups:
                groups["自訂"] = self.tree.insert("", "end", text="自訂", open=True)
            self.tree.insert(groups["自訂"], "end", text="", values=(k, w))
            n += 1
        return n


def builtin_key_names(pg):
    """v0.47：Flake 頁本來的快捷鍵 → 做什麼（自己加快捷鍵時檢查有沒有撞到）。"""
    from . import flake_more as FM_
    out = {}
    for _g, k, w in SHORTCUTS:
        for piece in k.split(" / "):
            piece = piece.replace(" + ", "+").strip()
            if not piece or re.search(r"[\u4e00-\u9fff（）]", piece):
                continue
            if piece == "←" or piece == "→":
                continue
            out.setdefault(HK.norm_seq(piece), w)
    for a, lab, _d, _f in FM_.KEY_ACTIONS:                 # 畫布的單一字母（照自己改過的）
        kk = FM_.key_map(pg).get(a)
        if kk:
            out[kk.upper()] = lab
            out["Shift+" + kk.upper()] = lab
    for d, name in FM_.macro_keys(pg.app).items():
        out[str(d)] = f"巨集「{name}」"
    for k in ("←", "→", "↑", "↓"):
        out[k] = "微調"
        out["Shift+" + k] = "微調"
        out["Alt+" + k] = "上一個 / 下一個視角"
    out["Delete"] = "刪除選的東西"
    return out


def open_shortcuts(pg):
    d = getattr(pg, "_keys_dlg", None)
    try:
        if d is not None and d.winfo_exists():
            d.lift()
            return d
    except tk.TclError:
        pass
    pg._keys_dlg = ShortcutDialog(pg)
    return pg._keys_dlg


def zoom_selection(pg):
    items = pg.gs.targets()
    b = pg.gs.bbox(items) if items else None
    if b is None:
        pg.app.status("先選東西（Shift+F2 = 縮放到選取的東西）", "warn")
        return False
    m = max(b[2] - b[0], b[3] - b[1]) * 0.15 + 2.0
    pg.canvas.fit((b[0] - m, b[1] - m, b[2] + m, b[3] + m), 0.02)
    return True


def toggle_grid(pg):
    g = pg.grid()
    if g:
        pg.st["grid_last"] = "auto" if pg.grid_is_auto() else g
        pg.set_grid(0)
        pg.app.status("格點關掉了（G 再打開）", "info")
    else:
        last = pg.st.get("grid_last") or 1.0
        pg.set_grid("auto" if last == "auto" else float(last))
        pg.app.status(("格點自動（跟著縮放）" if pg.grid_is_auto() else f"格點 {pg.grid():g} µm") + "（G 關掉）", "info")
    return pg.grid()


# ================================================================== 右邊屬性欄、右鍵選單的按鈕
def group_buttons(pg, row, items):
    kinds = {k for k, _ in items}
    shapes = kinds & {"free", "flake"}
    if kinds - {"photo"}:
        row.add(ttk.Button(row, text="◫ 長大 / 縮小…", style=f"{KEY}.Small.TButton",
                           command=lambda: open_dialog(pg, SizeDialog)))
    if shapes:
        row.add(ttk.Button(row, text="◠ 圓角…", style=f"{KEY}.Small.TButton", command=lambda: open_dialog(pg, RoundDialog)))
    if kinds & {"free", "flake", "array", "text", "inst"}:
        row.add(ttk.Button(row, text="⇲ 放大縮小…", style=f"{KEY}.Small.TButton",
                           command=lambda: open_dialog(pg, ScaleDialog)))
    if sum(1 for k, _ in items if k in ("free", "flake")) == 1:
        row.add(ttk.Button(row, text="✂ 切開", style=f"{KEY}.Small.TButton", command=lambda: start_cut(pg)))
    if "free" in kinds:
        row.add(ttk.Button(row, text="拆開", style=f"{KEY}.Small.TButton", command=lambda: separate_selected(pg)))
        if any(not (free_of(pg, oid) or {}).get("path") for k, oid in items if k == "free"):
            row.add(ttk.Button(row, text="轉成路徑", style=f"{KEY}.Small.TButton", command=lambda: to_path_selected(pg)))
    if "tpl" in kinds:
        row.add(ttk.Button(row, text="✎ 轉成自己畫的形狀", style=f"{KEY}.Small.TButton", command=lambda: tpl_to_free(pg)))


def group_extras(pg, host, items):
    """框選一組時：對齊 / 等距（兩個以上）、換到哪一層。"""
    free_ids = [oid for k, oid in items if k == "free"]
    if free_ids:                                             # v0.43：鎖定 / 隱藏 / 群組 / 倒角
        pg._flags_row(host, free_ids)
    paths = [g for g in pg.d.get("free", []) if g["id"] in set(free_ids) and g.get("path")]
    if paths:                                                # v0.43：批次改路徑寬、端點、等電阻
        from . import flake_more as FM
        pr = tk.Frame(host, bg=T.CARD)
        pr.pack(fill="x", pady=(4, 0))
        tk.Label(pr, text=f"{len(paths)} 條路徑：寬", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left")
        wv = tk.StringVar(value=f"{float(paths[0]['path']['w']):g}")
        we = ttk.Entry(pr, textvariable=wv, width=6)
        we.pack(side="left", padx=(4, 2))
        tk.Label(pr, text="µm", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left")

        def set_w(e=None):
            w = pg.num(wv.get())
            if w and w > 0 and any(abs(float(g["path"]["w"]) - w) > 1e-9 for g in paths):
                n = FM.batch_path(pg, set(free_ids), w=w)
                pg.app.status(f"{n} 條路徑寬度改成 {w:g} µm", "ok")
        we.bind("<Return>", set_w)
        pg._batch_w, pg._batch_set_w = wv, set_w
        if len(paths) >= 2:
            br2 = WrapRow(host, bg=T.CARD, padx=4)
            br2.pack(fill="x", pady=(2, 0))
            br2.add(ttk.Button(br2, text="≈ 等電阻寬度", style=f"{KEY}.Small.TButton",
                               command=lambda: FM.equal_resistance(pg, set(free_ids))))
    movable = [it for it in items if it[0] != "photo"]
    if len(movable) >= 2:
        rr = tk.Frame(host, bg=T.CARD)
        rr.pack(fill="x")
        tk.Label(rr, text="對齊到", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left")
        refs = (("bbox", "選取範圍"), ("last", "最後選的"))
        cur = pg.st.get("align_ref", "bbox")
        rv = tk.StringVar(value=dict(refs).get(cur, "選取範圍"))
        cb = ttk.Combobox(rr, textvariable=rv, values=[t for _, t in refs], state="readonly", width=10)
        cb.pack(side="left", padx=(6, 0))

        def set_ref(e=None):
            pg.st["align_ref"] = next((k for k, t in refs if t == rv.get()), "bbox")
        cb.bind("<<ComboboxSelected>>", set_ref)
        ar = WrapRow(host, bg=T.CARD, padx=3)
        ar.pack(fill="x")
        for k, t in ALIGNS:
            ar.add(ttk.Button(ar, text=t, style=f"{KEY}.Small.TButton",
                              command=lambda k=k: align(pg, k, pg.st.get("align_ref", "bbox"))))
        if len(movable) >= 3:
            ar.add(ttk.Button(ar, text="水平等距", style=f"{KEY}.Small.TButton", command=lambda: distribute(pg, "x")))
            ar.add(ttk.Button(ar, text="垂直等距", style=f"{KEY}.Small.TButton", command=lambda: distribute(pg, "y")))
    if any(k in ("free", "text", "array", "flake", "tpl") for k, _ in items):
        lr = tk.Frame(host, bg=T.CARD)
        lr.pack(fill="x", pady=(6, 0))
        tk.Label(lr, text="換到哪一層", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left")
        ch = FS.layer_choices(pg)
        lv = tk.StringVar(value="")
        cbl = ttk.Combobox(lr, textvariable=lv, values=[c[0] for c in ch], state="readonly", width=14)
        cbl.pack(side="left", fill="x", expand=True, padx=(6, 0))
        pg._layer_to_cb = cbl

        def pick(e=None):
            i = cbl.current()
            if 0 <= i < len(ch):
                set_layer_items(pg, list(pg.gs.items), ch[i][1])
        cbl.bind("<<ComboboxSelected>>", pick)


def context_items(pg, m, items):
    kinds = {k for k, _ in items}
    m.add_separator()
    if kinds - {"photo"}:
        m.add_command(label="◫ 長大 / 縮小…", command=lambda: open_dialog(pg, SizeDialog))
    if kinds & {"free", "flake"}:
        m.add_command(label="◠ 圓角…", command=lambda: open_dialog(pg, RoundDialog))
    if kinds & {"free", "flake", "array", "text", "inst"}:
        m.add_command(label="⇲ 放大縮小…", command=lambda: open_dialog(pg, ScaleDialog))
    if sum(1 for k, _ in items if k in ("free", "flake")) == 1:
        m.add_command(label="✂ 沿一條線切開", command=lambda: start_cut(pg))
    if "tpl" in kinds:
        m.add_command(label="✎ 轉成自己畫的形狀", command=lambda: tpl_to_free(pg))
    m.add_command(label="⊕ Boolean…（整層 / 選的）", command=lambda: open_boolean(pg))
    if kinds & {"free", "text", "array", "flake", "tpl"}:
        sub = tk.Menu(m, tearoff=False)
        for lab, ly in FS.layer_choices(pg):
            sub.add_command(label=lab, command=lambda ly=ly: set_layer_items(pg, list(pg.gs._take_single()), ly))
        m.add_cascade(label="換到哪一層", menu=sub)
