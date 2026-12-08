"""Flake 頁畫圖的輔助（v0.42）：

  ‧ 下一點：畫矩形 / 多邊形 / 路徑時直接打座標（像 AutoCAD）：
        x, y        絕對座標
        @dx, dy     相對上一點
        @長度<角度   相對上一點，用長度和角度（角度：0 = 往右，逆時針為正）
        長度<角度    同上（沒有 @ 也當相對）
    每個數字都可以是公式、用變數（W*2、gap+0.5…）
  ‧ 對稱畫：畫好的矩形 / 多邊形 / 路徑自動在對稱軸另一邊再加一份（左右、上下、四向）
  ‧ 偏移：選的路徑 → 旁邊等距的平行路徑；多邊形 → 往外 / 往內等距的外框（可以一次好幾份）
"""
from __future__ import annotations

import math
import re

import numpy as np

from ..layout import geom
from ..layout import offset as O
from ..layout import params as PR

SYM_MODES = {"off": "關", "x": "左右對稱", "y": "上下對稱", "xy": "四向對稱"}


# ---------------------------------------------------------------------------- 下一點
def parse_point(text, last=None, vars=None):
    """→ (x, y)；看不懂丟 ValueError（訊息給人看）。last = 上一點（相對座標要用）。"""
    t = str(text or "").strip().replace("，", ",").replace("＜", "<").replace("＠", "@")
    if not t:
        raise ValueError("先打座標")
    rel = t.startswith("@")
    if rel:
        t = t[1:].strip()
    if "<" in t:
        a, b = t.split("<", 1)
        L, ang = PR.num(a, vars), PR.num(b, vars)
        if L is None or ang is None:
            raise ValueError(f"看不懂「{text}」：長度<角度，例如 @20<45")
        if last is None:
            raise ValueError("還沒有上一點：第一點要打 x, y 或在畫布上點")
        r = math.radians(ang)
        return (last[0] + L * math.cos(r), last[1] + L * math.sin(r))
    parts = [p for p in re.split(r"[,\s;]+", t) if p]
    if len(parts) != 2:
        raise ValueError(f"看不懂「{text}」：x, y、@dx, dy 或 @長度<角度")
    x, y = PR.num(parts[0], vars), PR.num(parts[1], vars)
    if x is None or y is None:
        raise ValueError(f"看不懂「{text}」（公式裡的變數要先定義）")
    if rel:
        if last is None:
            raise ValueError("還沒有上一點：第一點要打 x, y 或在畫布上點")
        return (last[0] + x, last[1] + y)
    return (x, y)


def type_point(pg, text):
    """「下一點」欄位按 Enter：照現在的模式加一點（矩形：第一個角 / 第二個角）。→ 加的點或 None。"""
    m = pg.mode
    vars_ = pg.var_values()
    try:
        if m == "rect":
            last = pg.rect.p0
            p = parse_point(text, last, vars_)
            if pg.rect.p0 is None:
                pg.rect.p0 = pg.rect.p1 = p
                pg.rect.dragged = False
                pg.app.status(f"第一個角 ({p[0]:g}, {p[1]:g})：再打第二個角（例如 @寬,高）", "info")
            else:
                pg.rect.p1 = p
                pg.rect.finish()
        elif m == "path":
            p = parse_point(text, pg.path_pts[-1] if pg.path_pts else None, vars_)
            pg.path_pts.append(p)
            pg.app.status(f"路徑第 {len(pg.path_pts)} 點 ({p[0]:g}, {p[1]:g})：繼續打，Enter（空白）或雙擊結束", "info")
        elif m == "poly" and pg.mode_arg in ("free", None):
            p = parse_point(text, pg.poly_pts[-1] if pg.poly_pts else None, vars_)
            pg.poly_pts.append(p)
            pg.app.status(f"多邊形第 {len(pg.poly_pts)} 點 ({p[0]:g}, {p[1]:g})：繼續打，空白按 Enter 結束", "info")
        else:
            pg.app.status("先按「▭ 矩形」「⬠ 多邊形」或「〰 路徑」，再打下一點", "warn")
            return None
    except ValueError as ex:
        pg.app.status(str(ex), "warn")
        return None
    pg.canvas.redraw_soon()
    return p


def finish_typed(pg):
    """「下一點」空白按 Enter = 結束多邊形 / 路徑。"""
    if pg.mode == "path":
        return pg.finish_path()
    if pg.mode == "poly" and pg.mode_arg in ("free", None) and len(pg.poly_pts) >= 3:
        return pg.finish_poly()
    return None


# ---------------------------------------------------------------------------- 對稱畫
def sym_center(pg):
    """對稱中心：自己設的（st["sym_c"]）→ 目標 flake 的中心 → 畫面中心。"""
    c = pg.st.get("sym_c")
    if isinstance(c, (list, tuple)) and len(c) == 2:
        return float(c[0]), float(c[1])
    cx, cy = pg._flake_center()
    return float(cx), float(cy)


def mirror_pts(pts, mode, c):
    p = np.asarray(pts, float).copy()
    if mode == "x":
        p[:, 0] = 2 * c[0] - p[:, 0]
    elif mode == "y":
        p[:, 1] = 2 * c[1] - p[:, 1]
    return p


def mirror_variants(mode):
    return {"x": ["x"], "y": ["y"], "xy": ["x", "y", "xy"]}.get(mode, [])


def sym_copies(pg, g):
    """畫好的形狀 g：照對稱設定再加幾份（不另外記復原：和 g 是同一步）。→ 新加的。"""
    mode = pg.st.get("sym") or "off"
    if mode == "off":
        return []
    c = sym_center(pg)
    out = []
    for v in mirror_variants(mode):
        pts = np.asarray(g["pts"], float)
        for ax in v:
            pts = mirror_pts(pts, "x" if ax == "x" else "y", c)
        pts = pts[::-1] if len(v) % 2 else pts                   # 翻一次方向會反過來
        ng = {"id": pg._new_id("e"), "layer": list(g["layer"]), "pts": geom.snap(pts).tolist(), "kind": g.get("kind")}
        if g.get("path"):
            cl = np.asarray(g["path"]["pts"], float)
            for ax in v:
                cl = mirror_pts(cl, "x" if ax == "x" else "y", c)
            ng["path"] = dict(g["path"], pts=[[round(float(q[0]), 4), round(float(q[1]), 4)] for q in cl])
        pg.d["free"].append(ng)
        out.append(ng)
    return out


def draw_axis(pg, cv):
    mode = pg.st.get("sym") or "off"
    if mode == "off" or pg.mode not in ("rect", "poly", "path"):
        return
    cx, cy = sym_center(pg)
    x0, y0, x1, y1 = cv.view_box()
    if mode in ("x", "xy"):
        cv.poly([(cx, y0), (cx, y1)], outline="#0ea5e9", width=1, closed=False, dash=(8, 4))
    if mode in ("y", "xy"):
        cv.poly([(x0, cy), (x1, cy)], outline="#0ea5e9", width=1, closed=False, dash=(8, 4))


# ---------------------------------------------------------------------------- 偏移
def parallel_line(pts, d):
    """折線往左（d > 0；往右 d < 0）平移 d 的平行線（轉角斜接）。"""
    p = np.asarray(pts, float)
    n = len(p)
    if n < 2:
        return p
    segs = p[1:] - p[:-1]
    L = np.hypot(segs[:, 0], segs[:, 1])
    L[L == 0] = 1.0
    nrm = np.stack([-segs[:, 1] / L, segs[:, 0] / L], axis=1)       # 左手邊的法向量
    out = [p[0] + nrm[0] * d]
    for i in range(1, n - 1):
        m = nrm[i - 1] + nrm[i]
        lm = math.hypot(*m)
        if lm < 1e-9:
            out.append(p[i] + nrm[i] * d)
            continue
        m = m / lm
        cosh = float(np.dot(m, nrm[i]))
        out.append(p[i] + m * d / max(cosh, 0.25))
    out.append(p[-1] + nrm[-1] * d)
    return np.asarray(out, float)


def offset_shape(g, dist, n=1, side="both"):
    """→ [(pts, path 或 None)]：路徑 → 旁邊的平行路徑；多邊形 → 往外（dist > 0）/ 往內等距的外框。"""
    out = []
    if g.get("path"):
        cl = np.asarray(g["path"]["pts"], float)
        w = float(g["path"]["w"])
        ends = g["path"].get("ends", "flat")
        sides = {"left": [1], "right": [-1], "both": [1, -1]}.get(side, [1, -1])
        for k in range(1, int(n) + 1):
            for sgn in sides:
                c2 = parallel_line(cl, sgn * k * float(dist))
                poly = O.path_polygon(c2, w, ends, g["path"].get("ext"))
                if len(poly) >= 3:
                    out.append((poly, {"pts": [[round(float(q[0]), 4), round(float(q[1]), 4)] for q in c2], "w": w,
                                       **({"ends": ends} if ends != "flat" else {})}))
        return out
    for k in range(1, int(n) + 1):
        d = float(dist) * k * (1 if side != "right" else -1)
        try:
            res = O.offset([np.asarray(g["pts"], float)], d)
        except Exception:
            res = []
        for q in res:
            if len(q) >= 3 and abs(geom.area(q)) > 1e-9:
                out.append((np.asarray(q, float), None))
    return out


def offset_items(pg, dist, n=1, side="both", items=None):
    """選的自己畫的形狀都做偏移（新的放同一層、一步復原）。→ 新加的形狀。"""
    items = items if items is not None else pg.selected_free_ids()
    shapes = [g for g in pg.d["free"] if g["id"] in set(items)]
    if not shapes or not dist:
        return []
    made = []
    for g in shapes:
        for pts, path in offset_shape(g, dist, n, side):
            ng = {"id": pg._new_id("e"), "layer": list(g["layer"]), "pts": geom.snap(pts).tolist(),
                  "kind": "path" if path else "poly"}
            if path:
                ng["path"] = path
            made.append(ng)
    if not made:
        return []
    pg.snapshot("偏移")
    pg.d["free"].extend(made)
    pg.sel, pg.multi = None, []
    pg.gs.items = [("free", g["id"]) for g in made]
    pg.changed()
    pg.fill_props()
    return made


# ---------------------------------------------------------------------------- 偏移的小視窗
SIDES = {"both": "兩邊（路徑）/ 往外（多邊形）", "left": "左邊 / 往外", "right": "右邊 / 往內"}


class OffsetDialog:
    """「⫽ 偏移…」：距離、幾份、哪一邊；畫布上紫色虛線預覽，「✓ 套用」加上去（一步復原）。"""

    def __init__(self, pg):
        import tkinter as tk
        from tkinter import ttk

        from . import theme as T
        from .widgets import ScrollFrame, WrapRow, fit_label, fit_window
        KEY = "Flake"
        self.pg = pg
        self.win = w = tk.Toplevel(pg.app.root)
        w._tip_scope = "OffsetDialog"                    # 說明（guide.TIPS）照這個名字找
        w.title("偏移")
        w.configure(bg=T.CARD, padx=12, pady=10)
        w.transient(pg.app.root)
        fit_window(w, T.px(380), T.px(330), T.px_min(300), T.px_min(260))
        w.minsize(T.px_min(300), T.px_min(260))
        bot = tk.Frame(w, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        self.ok_btn = br.add(ttk.Button(br, text="✓ 套用", style=f"{KEY}.Accent.TButton", command=self.apply))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.close))
        sf = ScrollFrame(w, bg=T.CARD)                     # 視窗縮小時可以捲動（不會被切掉）
        sf.pack(fill="both", expand=True)
        w_outer, w = w, sf.body
        tk.Label(w, text="⫽ 偏移", bg=T.CARD, fg=T.accent(KEY)["text"], font=T.font(11, "bold"), anchor="w").pack(fill="x")
        fit_label(tk.Label(w, text="路徑 → 旁邊等距的平行路徑（寬度、端點一樣）；多邊形 → 往外 / 往內等距的外框。"
                                   "距離可以打公式、用變數。", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                           justify="left"), 6).pack(fill="x", pady=(2, 6))
        st = pg.st.get("offset_dlg") or {}
        g = tk.Frame(w, bg=T.CARD)
        g.pack(fill="x")
        self.v_d = tk.StringVar(value=str(st.get("d", "2")))
        self.v_n = tk.StringVar(value=str(st.get("n", "1")))
        self.v_side = tk.StringVar(value=SIDES.get(st.get("side", "both"), SIDES["both"]))
        for r, (lab, var, unit) in enumerate((("距離", self.v_d, "µm（中心到中心）"), ("幾份", self.v_n, "份"))):
            tk.Label(g, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=1)
            ttk.Entry(g, textvariable=var, width=10).grid(row=r, column=1, sticky="we", padx=(8, 4))
            tk.Label(g, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=r, column=2, sticky="w")
        tk.Label(g, text="哪一邊", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=2, column=0, sticky="w", pady=1)
        ttk.Combobox(g, textvariable=self.v_side, values=list(SIDES.values()), state="readonly", width=18).grid(
            row=2, column=1, columnspan=2, sticky="we", padx=(8, 4))
        g.columnconfigure(1, weight=1)
        self.info = fit_label(tk.Label(w, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left"), 6)
        self.info.pack(fill="x", pady=(6, 0))
        for v in (self.v_d, self.v_n, self.v_side):
            v.trace_add("write", lambda *x: self.preview())
        w_outer.bind("<Escape>", lambda e: self.close())
        w_outer.protocol("WM_DELETE_WINDOW", self.close)
        self.preview()

    def values(self):
        d = PR.num(self.v_d.get(), self.pg.var_values())
        n = PR.num(self.v_n.get(), self.pg.var_values())
        side = next((k for k, t in SIDES.items() if t == self.v_side.get()), "both")
        if d is None or not d or n is None or n < 1 or n > 50:
            return None
        return float(d), int(n), side

    def preview(self):
        from . import theme as T
        v = self.values()
        ids = set(self.pg.selected_free_ids())
        shapes = [g for g in self.pg.d["free"] if g["id"] in ids]
        if not shapes:
            self.info.configure(text="先選自己畫的路徑或多邊形（可以框選好幾個）", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
            self.pg._edit_ghost = None
        elif v is None:
            self.info.configure(text="距離要是不等於 0 的數字、份數 1 ～ 50", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
            self.pg._edit_ghost = None
        else:
            polys = [p for g in shapes for p, _ in offset_shape(g, *v)]
            self.pg._edit_ghost = polys
            self.info.configure(text=f"會加 {len(polys)} 個（紫色虛線）；按「✓ 套用」", fg=T.TEXT)
            self.ok_btn.state(["!disabled"] if polys else ["disabled"])
        self.pg.canvas.redraw_soon(15)

    def apply(self):
        v = self.values()
        if v is None:
            return []
        self.pg.st["offset_dlg"] = {"d": self.v_d.get(), "n": self.v_n.get(), "side": v[2]}
        made = offset_items(self.pg, *v)
        self.pg._edit_ghost = None
        if made:
            self.pg.app.status(f"偏移加了 {len(made)} 個（新的選著；Ctrl+Z 復原）", "ok")
        self.preview()
        return made

    def close(self):
        self.pg._edit_ghost = None
        self.pg.canvas.redraw_soon()
        try:
            self.win.destroy()
        except Exception:
            pass
        if getattr(self.pg, "_offset_dlg", None) is self:
            self.pg._offset_dlg = None


def open_offset(pg):
    d = getattr(pg, "_offset_dlg", None)
    if d is not None and d.win.winfo_exists():
        d.win.lift()
        return d
    pg._offset_dlg = OffsetDialog(pg)
    return pg._offset_dlg
