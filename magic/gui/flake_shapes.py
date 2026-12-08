"""Flake 頁：畫矩形 / 多邊形、打座標加形狀、每個點的座標都可以改、新增時選圖層（v0.37）。

  ‧ 工具列「新增到」選圖層：新增的矩形、多邊形、contact 都放在這一層；選「（新增完再問）」→ 加好之後跳出小視窗問要放哪一層
    （可以勾「之後都用這一層」；「取消」= 不要剛剛加的）。
  ‧ 「▭ 矩形」：在畫布上拖一個框（或點兩下：兩個角）；Shift = 正方形；會吸附到頂點 / marker 的角。畫完還在矩形模式，Esc 結束。
  ‧ 「⬠ 多邊形」：一點一點點，雙擊或 Enter 結束（和以前的「自己畫電極」一樣）。
  ‧ 「⌨ 打座標…」：矩形（兩個角 / 中心、寬高、角度）或多邊形（貼上一行一個「x, y」，可以從 Excel 複製），先預覽再加。
  ‧ 選了矩形 / 多邊形（或 flake）：右邊每個點的 x, y 都可以打數字改；矩形還可以直接改中心、寬、高、角度。
"""
from __future__ import annotations

import math
import re
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import electrodes as E
from ..layout import geom
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"
ASK = "（新增完再問）"
GHOST = "#7c3aed"
MAX_ROWS = 60


# ---------------------------------------------------------------------------- 幾何（不碰 Tk，pytest 直接測）
from ..layout.coords import is_box, box_corners, box_pts   # noqa: E402,F401  v0.57（不碰 Tk，pytest 測得到）


def is_rect(pts, tol_deg=0.05):
    """4 個點、四個角都是直角 → 矩形。"""
    p = np.asarray(pts, float).reshape(-1, 2)
    if len(p) != 4:
        return False
    for i in range(4):
        a, b, c = p[i - 1], p[i], p[(i + 1) % 4]
        u, v = a - b, c - b
        nu, nv = np.linalg.norm(u), np.linalg.norm(v)
        if nu < 1e-9 or nv < 1e-9:
            return False
        if abs(math.degrees(math.acos(max(-1.0, min(1.0, float(u @ v) / (nu * nv))))) - 90.0) > tol_deg:
            return False
    return True


def rect_params(pts):
    """矩形的 (中心 x, 中心 y, 寬, 高, 角度°)：寬 = 第 1 → 2 點那一邊，角度 = 那一邊的方向。"""
    p = np.asarray(pts, float).reshape(-1, 2)
    c = p.mean(axis=0)
    e0, e1 = p[1] - p[0], p[2] - p[1]
    ang = math.degrees(math.atan2(e0[1], e0[0]))
    ang = (ang + 180.0) % 360.0 - 180.0
    return float(c[0]), float(c[1]), float(np.linalg.norm(e0)), float(np.linalg.norm(e1)), ang


def rect_from_corners(p0, p1, square=False):
    """兩個角 → 4 個點（左下開始、逆時針）。square：取比較長的邊做正方形（方向跟著拖的方向）。"""
    x0, y0 = float(p0[0]), float(p0[1])
    x1, y1 = float(p1[0]), float(p1[1])
    if square:
        s = max(abs(x1 - x0), abs(y1 - y0))
        x1 = x0 + math.copysign(s, (x1 - x0) or 1.0)
        y1 = y0 + math.copysign(s, (y1 - y0) or 1.0)
    xa, xb, ya, yb = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
    return np.array([(xa, ya), (xb, ya), (xb, yb), (xa, yb)], float)


_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def parse_coords(text):
    """貼上的座標（一行一個點：「x, y」「x<Tab>y」「(x; y)」，可以有標題列、空行）→ [(x, y)]。"""
    out = []
    for line in str(text or "").splitlines():
        nums = _NUM.findall(line.replace("，", ","))
        if len(nums) >= 2:
            out.append((float(nums[0]), float(nums[1])))
    if len(out) >= 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 1e-9:
        out = out[:-1]                                   # 最後一點和第一點一樣（封閉的寫法）
    return out


def snap_grid(x, y, grid):
    """格點吸附（grid ≤ 0 = 關）。"""
    if not grid or grid <= 0:
        return float(x), float(y)
    return round(round(x / grid) * grid, 6), round(round(y / grid) * grid, 6)


def ortho(p0, p, step=45.0):
    """從 p0 到 p：鎖在最近的 step 度方向（Shift：水平 / 垂直 / 45°），長度用投影。"""
    dx, dy = float(p[0]) - float(p0[0]), float(p[1]) - float(p0[1])
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return float(p[0]), float(p[1])
    a = math.radians(round(math.degrees(math.atan2(dy, dx)) / step) * step)
    L = dx * math.cos(a) + dy * math.sin(a)
    return float(p0[0]) + L * math.cos(a), float(p0[1]) + L * math.sin(a)


def mirror_pts(pts, axis, c):
    """左右翻（axis = "x"：繞 x = c 的直線）或上下翻（"y"：繞 y = c）；點的順序反過來（多邊形方向不變）。"""
    p = np.asarray(pts, float).reshape(-1, 2).copy()
    if axis == "x":
        p[:, 0] = 2 * float(c) - p[:, 0]
    else:
        p[:, 1] = 2 * float(c) - p[:, 1]
    return p[::-1]


def ellipse_pts(cx, cy, rx, ry=None, n=64, deg=0.0):
    """圓 / 橢圓（多邊形近似，n 邊；ry 沒給 = 圓）。"""
    ry = rx if ry is None else ry
    n = max(8, int(n))
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    p = np.c_[rx * np.cos(t), ry * np.sin(t)]
    return geom.rotate(p, deg) + np.array([cx, cy], float)


def _seg_n(sweep_deg, n_full):
    return max(2, int(math.ceil(abs(sweep_deg) / 360.0 * max(8, int(n_full)))))


def donut_pts(cx, cy, r_out, r_in, n=64):
    """v0.38 圓環：外圈逆時針、內圈順時針，在 0° 那裡用一條沒有寬度的切線接起來（GDS 不能有洞，這樣曝光出來是環）。"""
    r_out, r_in = float(r_out), float(r_in)
    if r_in <= 0:
        return ellipse_pts(cx, cy, r_out, r_out, n)
    n = max(8, int(n))
    t = np.linspace(0, 2 * math.pi, n + 1)
    outer = np.c_[r_out * np.cos(t), r_out * np.sin(t)]          # 0 → 360°（頭尾都在 0°）
    inner = np.c_[r_in * np.cos(t), r_in * np.sin(t)][::-1]     # 360° → 0°
    return np.vstack([outer, inner]) + np.array([cx, cy], float)


def rounded_rect_pts(cx, cy, w, h, r, deg=0.0, n=64):
    """v0.38 圓角矩形：r = 圓角半徑（最大到短邊的一半）；n = 整圈幾邊（每個角 n/4 段）。"""
    w, h = float(w), float(h)
    r = max(0.0, min(float(r), w / 2, h / 2))
    if r <= 1e-9:
        return geom.rect(cx, cy, w, h, deg)
    k = max(2, int(n) // 4)
    out = []
    for (sx, sy), a0 in (((1, 1), 0), ((-1, 1), 90), ((-1, -1), 180), ((1, -1), 270)):
        ox, oy = sx * (w / 2 - r), sy * (h / 2 - r)
        for t in np.linspace(math.radians(a0), math.radians(a0 + 90), k + 1):
            out.append((ox + r * math.cos(t), oy + r * math.sin(t)))
    p = geom.dedupe(np.asarray(out, float))
    return geom.rotate(p, deg) + np.array([cx, cy], float)


def arc_pts(cx, cy, r_out, r_in, a0, a1, n=64):
    """v0.38 圓弧（環的一段）：a0 → a1（度，逆時針）；r_in = 0 → 扇形。"""
    r_out, r_in = float(r_out), max(0.0, float(r_in))
    a0, a1 = float(a0), float(a1)
    sweep = a1 - a0
    if abs(sweep) >= 360.0 - 1e-9:
        return donut_pts(cx, cy, r_out, r_in, n)
    if sweep < 0:
        sweep += 360.0
    m = _seg_n(sweep, n)
    t = np.radians(np.linspace(a0, a0 + sweep, m + 1))
    outer = np.c_[r_out * np.cos(t), r_out * np.sin(t)]
    if r_in > 0:
        inner = np.c_[r_in * np.cos(t), r_in * np.sin(t)][::-1]
        p = np.vstack([outer, inner])
    else:
        p = np.vstack([outer, [[0.0, 0.0]]])
    return p + np.array([cx, cy], float)


def path_polygon(pts, w, ends="flat", ext=None):
    """路徑（中心線 + 寬度，像 KLayout 的 Path）→ 封閉的多邊形（轉角斜接；v0.41 可以方頭、圓頭、延伸）。"""
    from ..layout import offset as _O
    return _O.path_polygon(pts, w, ends, ext)


# ---------------------------------------------------------------------------- 畫矩形的工具
class RectTool:
    def __init__(self, page):
        self.pg = page
        self.p0 = None                # 第一個角
        self.p1 = None                # 現在的角
        self.dragged = False

    def reset(self):
        self.p0 = self.p1 = None
        self.dragged = False

    def _snap(self, x, y):
        sx, sy, _ = self.pg.gs.snap(x, y, tol_px=10)
        return sx, sy

    def press(self, e, x, y):
        x, y = self._snap(x, y)
        if self.p0 is None:
            self.p0, self.p1, self.dragged = (x, y), (x, y), False
        else:                                            # 點兩下的第二下：完成
            self.p1 = (x, y)
            self.finish(bool(getattr(e, "state", 0) & 0x0001))
        self.pg.canvas.redraw_soon()

    def drag(self, e, x, y):
        if self.p0 is None:
            return
        self.p1 = self._snap(x, y)
        u0, v0 = self.pg.canvas.w2s(*self.p0)
        u1, v1 = self.pg.canvas.w2s(*self.p1)
        if abs(u1 - u0) + abs(v1 - v0) > 4:
            self.dragged = True
        self._status(e)
        self.pg.canvas.redraw_soon(15, light=True)       # v0.44：畫到一半的矩形在上面那一層：只重畫它

    def motion(self, e, x, y):
        if self.p0 is not None and not self.dragged:
            self.p1 = self._snap(x, y)
            self._status(e)
            self.pg.canvas.redraw_soon(20, light=True)

    def release(self, e, x, y):
        if self.p0 is None:
            return
        if self.dragged:
            self.p1 = self._snap(x, y)
            self.finish(bool(getattr(e, "state", 0) & 0x0001))
        # 沒拖：等第二下（點兩個角）

    def _status(self, e):
        pts = rect_from_corners(self.p0, self.p1, bool(getattr(e, "state", 0) & 0x0001))
        w, h = np.ptp(pts, axis=0)
        self.pg.app.status(f"矩形 {w:,.3f} × {h:,.3f} µm（Shift = 正方形；Esc 取消）", "info")

    def finish(self, square=False):
        pg = self.pg
        pts = rect_from_corners(self.p0, self.p1, square)
        self.reset()
        w, h = np.ptp(pts, axis=0)
        if w * pg.canvas.s < 2 or h * pg.canvas.s < 2:
            pg.app.status("矩形太小：拖大一點，或點兩個角", "warn")
            pg.canvas.redraw_soon()
            return None
        from . import flake_extra as FX
        combine = FX.combine_mode(pg) != "add" and pg.new_layer() is not None
        g = pg.add_shape(pts, kind="rect", ask=True, what="矩形", sym=True, refresh=not combine)
        if g is not None and combine:                      # v0.53：組合方式（照 KLayout 的 Add / Merge / Erase / Mask / Diff）
            if FX.apply_combine(pg, g) is None:            # 沒有組合到：右邊照「加了一個矩形」填（v0.56：只填一次）
                pg.fill_props()
        pg.canvas.redraw_soon()
        return g

    def draw(self, cv):
        if self.p0 is None or self.p1 is None:
            return
        pts = rect_from_corners(self.p0, self.p1)
        cv.poly(pts, outline=GHOST, width=2, dash=(5, 3))
        w, h = np.ptp(pts, axis=0)
        cv.text(float(pts[:, 0].mean()), float(pts[:, 1].max()), f"{w:,.3f} × {h:,.3f} µm", GHOST, 8, anchor="s")


# ---------------------------------------------------------------------------- 右邊：每個點的座標
def vertex_editor(page, host, get_pts, on_apply, title="每個點的座標（µm）", kind="free", oid=None, min_n=3, as_box=False):
    """點的表格：#i、x、y 都可以打；Enter / 離開欄位 = 套用。「＋ 在後面加一點」「－ 刪這一點」照目前游標所在的那一列。
    get_pts() → 現在的點（東西不在了 = None）；on_apply(新的點) → 寫回去（呼叫的人負責 snapshot / changed）。
    點太多（> MAX_ROWS）只顯示說明。"""
    pts = get_pts() or []
    can_box = bool(as_box) and is_box(pts)                   # v0.57：沒轉角度的矩形 → 可以換成「左下 / 右上」
    head = tk.Frame(host, bg=T.CARD)
    head.pack(fill="x", pady=(8, 0))
    title_lab = tk.Label(head, text=title, bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold"), anchor="w")
    title_lab.pack(side="left", fill="x", expand=True)
    n = len(pts)
    if n > MAX_ROWS:
        fit_label(tk.Label(host, text=f"{n} 個點太多，不列出來：在畫布上拖白色方塊改；或先「簡化頂點」。", bg=T.CARD,
                           fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x")
        return None
    box = tk.Frame(host, bg=T.CARD)
    box.pack(fill="x")
    rows = []
    state = {"cur": 0}

    def _oid():                                       # v0.46：oid 可以是函式（右欄換選同樣子的形狀）
        return oid() if callable(oid) else oid

    def focus(i):
        state["cur"] = i
        page._vx_hl = (kind, _oid(), i)
        page.canvas.redraw_soon(20)

    def read():
        out = []
        for vx, vy in rows:
            try:
                out.append((float(str(vx.get()).replace(",", "").strip()), float(str(vy.get()).replace(",", "").strip())))
            except ValueError:
                return None
        return out

    def apply(_e=None):
        new = read()
        if new is None:
            page.app.status("座標要是數字（µm）", "warn")
            return False
        now = get_pts()
        if now is None or len(now) != len(new):          # 東西不在了，或表格是舊的（點數不一樣）：不要寫回去
            return False
        old = [(round(float(p[0]), 4), round(float(p[1]), 4)) for p in now]
        new = [(round(x, 4), round(y, 4)) for x, y in new]
        if new == old:
            return False
        on_apply(new)
        return True

    for c, ax in ((1, "x"), (2, "y")):                 # v0.57：欄位上面寫 x、y
        tk.Label(box, text=ax, bg=T.CARD, fg=T.MUTED, font=T.font(9, "bold")).grid(row=0, column=c, sticky="w", padx=(6, 0))
    for i, p in enumerate(pts):
        tk.Label(box, text=f"#{i + 1}", bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=i + 1, column=0, sticky="w")
        vx, vy = tk.StringVar(value=f"{float(p[0]):.3f}"), tk.StringVar(value=f"{float(p[1]):.3f}")
        for c, v in ((1, vx), (2, vy)):
            ent = ttk.Entry(box, textvariable=v, width=10)
            ent.grid(row=i + 1, column=c, sticky="we", padx=(4, 0), pady=1)
            ent.bind("<Return>", apply)
            ent.bind("<FocusOut>", apply)
            ent.bind("<FocusIn>", lambda e, i=i: focus(i))
        rows.append((vx, vy))
    box.columnconfigure(1, weight=1)
    box.columnconfigure(2, weight=1)
    bx = None                                             # v0.57：左下 (lower) / 右上 (upper) 的 x、y（像 KLayout 的 Box）
    if can_box:
        bx = {"frame": tk.Frame(host, bg=T.CARD), "vars": {}}
        b0 = box_corners(pts)
        for c_, ax in ((1, "x"), (2, "y")):            # v0.57：兩欄上面寫 x、y
            tk.Label(bx["frame"], text=ax, bg=T.CARD, fg=T.MUTED, font=T.font(9, "bold")).grid(row=0, column=c_, sticky="w",
                                                                                              padx=(6, 0))
        for r_, (k_, lab_) in enumerate((("l", "Lower（左下）"), ("u", "Upper（右上）")), start=1):
            tk.Label(bx["frame"], text=lab_, bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=r_, column=0, sticky="w")
            for c_, ax in ((1, "x"), (2, "y")):
                val = b0[(0 if k_ == "l" else 2) + (0 if ax == "x" else 1)]
                v_ = bx["vars"][k_ + ax] = tk.StringVar(value=f"{val:.3f}")
                ent = ttk.Entry(bx["frame"], textvariable=v_, width=10)
                ent.grid(row=r_, column=c_, sticky="we", padx=(4, 0), pady=1)
                ent.bind("<Return>", lambda e: apply_box())
                ent.bind("<FocusOut>", lambda e: apply_box())
        bx["frame"].columnconfigure(1, weight=1)
        bx["frame"].columnconfigure(2, weight=1)

    def apply_box():
        if bx is None:
            return False
        try:
            v = {k_: float(str(x.get()).replace(",", "").strip()) for k_, x in bx["vars"].items()}
        except ValueError:
            page.app.status("左下 / 右上要是數字（µm）", "warn")
            return False
        x0, x1 = sorted((v["lx"], v["ux"]))
        y0, y1 = sorted((v["ly"], v["uy"]))
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            page.app.status("左下和右上要是不同的點（寬、高要大於 0）", "warn")
            return False
        now = get_pts()
        if now is None or len(now) != 4:
            return False
        if np.allclose(box_corners(now), [x0, y0, x1, y1], atol=5e-5):
            return False
        on_apply(box_pts(now, x0, y0, x1, y1))
        return True

    def sync(new_pts):
        """換選同樣子的形狀：表格的數字跟著換（欄位不重建）。"""
        for (vxv, vyv), p_ in zip(rows, new_pts):
            vxv.set(f"{float(p_[0]):.3f}")
            vyv.set(f"{float(p_[1]):.3f}")
        if bx is not None and is_box(new_pts):
            b_ = box_corners(new_pts)
            for k_, val in zip(("lx", "ly", "ux", "uy"), b_):
                bx["vars"][k_].set(f"{val:.3f}")

    def show_mode(m=None):
        """「pts」= 每個點；「box」= 左下 / 右上。記在設定裡（下次選矩形照上次的看法）。"""
        if bx is None:
            return "pts"
        m = m or ("box" if page.st.get("rect_coord") == "box" else "pts")
        page.st["rect_coord"] = m
        if m == "box":
            box.pack_forget()
            bx["frame"].pack(fill="x", after=head)
            title_lab.configure(text="矩形的兩個角（µm）")
            tog.configure(text="⇄ 每個點")
        else:
            bx["frame"].pack_forget()
            box.pack(fill="x", after=head)
            title_lab.configure(text=title)
            tog.configure(text="⇄ 左下 / 右上")
        return m
    tog = None
    if bx is not None:
        tog = ttk.Button(head, text="⇄ 左下 / 右上", style=f"{KEY}.Small.TButton",
                         command=lambda: show_mode("pts" if page.st.get("rect_coord") == "box" else "box"))
        tog.pack(side="right")
        show_mode()

    def insert():
        cur = read()
        if cur is None:
            return
        i = min(state["cur"], len(cur) - 1)
        if min_n == 2 and i == len(cur) - 1:             # 路徑的最後一點：往外延長一段
            a, b = np.asarray(cur[i - 1]), np.asarray(cur[i])
            cur.append(tuple(b + (b - a) * 0.5))
        else:
            a, b = np.asarray(cur[i]), np.asarray(cur[(i + 1) % len(cur)])
            cur.insert(i + 1, tuple((a + b) / 2))
        page._vx_hl = (kind, _oid(), i + 1)
        on_apply(cur)

    def remove():
        cur = read()
        if cur is None:
            return
        if len(cur) <= min_n:
            page.app.status(f"至少要留 {min_n} 個點", "warn")
            return
        i = min(state["cur"], len(cur) - 1)
        del cur[i]
        page._vx_hl = None
        on_apply(cur)
    def copy_pts():                                   # v0.50：複製成「x<Tab>y」：貼到 Excel 剛好兩欄
        from ..layout import coords as CO
        cur = get_pts()
        if not cur:
            return None
        txt = CO.format_xy(cur)
        try:
            host.clipboard_clear()
            host.clipboard_append(txt)
        except tk.TclError:
            pass
        page.app.status(f"{len(cur)} 個點的座標複製好了（x、y 兩欄，可以貼到 Excel）", "ok")
        return txt

    def paste_pts(text=None):
        """v0.50：貼上 Excel 的兩欄座標（x、y）→ 一次換掉全部的點（點數可以不一樣）。"""
        from ..layout import coords as CO
        if text is None:
            try:
                text = host.clipboard_get()
            except tk.TclError:
                text = ""
        new = CO.parse_xy(text)
        if len(new) < min_n:
            page.app.status(f"剪貼簿裡看不到座標（要每一列 x、y 兩個數字，至少 {min_n} 列；"
                            "在 Excel 選 x、y 兩欄按 Ctrl+C 再按這裡）", "warn")
            return None
        if len(new) > 5000:
            page.app.status("點太多（超過 5000 個），沒有貼上", "warn")
            return None
        if get_pts() is None:
            return None
        page._vx_hl = None
        on_apply([(round(x, 4), round(y, 4)) for x, y in new])
        page.app.status(f"貼上 {len(new)} 個點（Ctrl+Z 復原）", "ok")
        return new
    r = WrapRow(host, bg=T.CARD, padx=4)
    r.pack(fill="x", pady=(2, 0))
    r.add(ttk.Button(r, text="＋ 在後面加一點", style=f"{KEY}.Small.TButton", command=insert))
    r.add(ttk.Button(r, text="－ 刪這一點", style=f"{KEY}.Danger.TButton", command=remove))
    r.add(ttk.Button(r, text="⧉ 複製座標", style=f"{KEY}.Small.TButton", command=copy_pts))
    r.add(ttk.Button(r, text="⎘ 貼上座標", style=f"{KEY}.Small.TButton", command=paste_pts))
    return {"rows": rows, "apply": apply, "insert": insert, "remove": remove, "focus": focus,
            "copy": copy_pts, "paste": paste_pts, "sync": sync, "box": bx, "apply_box": apply_box,
            "show_mode": show_mode, "toggle": tog}


def rect_editor(page, host, get_pts, on_apply):
    """矩形：中心 x, y、寬、高、角度（°，逆時針）→ 打數字改。"""
    cx, cy, w, h, ang = rect_params(get_pts())
    tk.Label(host, text="矩形", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold"), anchor="w").pack(fill="x", pady=(6, 0))
    fm = page._form(host)
    vs = {}
    hold = {}
    for k, lab, val, unit in (("cx", "中心 x", cx, "µm"), ("cy", "中心 y", cy, "µm"), ("w", "寬", w, "µm"),
                              ("h", "高", h, "µm"), ("ang", "角度", ang, "°（逆時針）")):
        txt = f"{val:.3f}" if k != "ang" else (f"{val:.3f}".rstrip("0").rstrip(".") or "0")
        vs[k] = page._field(fm, lab, txt, 11, lambda: hold["apply"](), unit)

    def apply(_e=None):
        try:
            v = {k: float(str(x.get()).replace(",", "").strip()) for k, x in vs.items()}
        except ValueError:
            page.app.status("矩形的數字看不懂", "warn")
            return False
        if v["w"] <= 0 or v["h"] <= 0:
            page.app.status("寬、高要大於 0", "warn")
            return False
        now = get_pts()
        if now is None or len(now) != 4:
            return False
        if np.allclose(np.array(rect_params(now)), [v["cx"], v["cy"], v["w"], v["h"], v["ang"]], atol=5e-4):
            return False
        new = geom.rect(v["cx"], v["cy"], v["w"], v["h"], v["ang"])
        on_apply([tuple(map(float, q)) for q in new])
        return True
    hold["apply"] = apply
    return {"vars": vs, "apply": apply}


# ---------------------------------------------------------------------------- 問要放哪一層
def layer_choices(page, electrode_first=False):
    """[(標籤, [layer, datatype, name])]（電極層先列，給 contact 用）。"""
    ents = list(page.layers.entries)
    if electrode_first:
        ents.sort(key=lambda e: (e.get("role") != "electrode", int(e["layer"]), int(e["datatype"])))
    return [(page.layers.label(e), [int(e["layer"]), int(e["datatype"]), e.get("name", "")]) for e in ents]


class LayerAskDialog(tk.Toplevel):
    """新增完才問：「這個矩形要放在哪一層？」選好按「✓ 放這一層」；「取消（不要新增）」= 把剛剛加的拿掉（復原）。"""

    def __init__(self, page, objs, what="新增的東西", electrode_first=False):
        super().__init__(page.app.root)
        self.pg, self.objs = page, list(objs)
        self.title("放在哪一層？")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(380), T.px(380), T.px_min(300), T.px_min(260))
        self.minsize(T.px_min(300), T.px_min(260))
        a = T.accent(KEY)
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="bottom", anchor="e")
        self.ok_btn = br.add(ttk.Button(br, text="✓ 放這一層", style=f"{KEY}.Accent.TButton", command=self.ok))
        br.add(ttk.Button(br, text="取消（不要新增）", style=f"{KEY}.Ghost.TButton", command=self.cancel))
        self.remember = tk.BooleanVar(value=False)
        ttk.Checkbutton(bot, text="之後新增都用這一層", variable=self.remember,          # 自己一列（小視窗時不會被按鈕擠掉）
                        style=f"{KEY}.TCheckbutton").pack(side="top", anchor="w", pady=(0, 4))
        fit_label(tk.Label(self, text=f"這個{what}要放在哪一層？", bg=T.CARD, fg=a["text"], font=T.font(11, "bold"),
                           anchor="w", justify="left"), 6).pack(fill="x")
        fit_label(tk.Label(self, text="（工具列的「新增到」先選好圖層，以後就不會問）", bg=T.CARD, fg=T.FAINT, font=T.font(8),
                           anchor="w", justify="left"), 6).pack(fill="x")
        self.choices = layer_choices(page, electrode_first)
        cur = self._current_layer()
        tf = tk.Frame(self, bg=T.CARD)
        tf.pack(fill="both", expand=True, pady=(6, 0))
        self.tree = ttk.Treeview(tf, columns=("ly",), show="tree", selectmode="browse", style=f"{KEY}.Treeview")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        for k, (lab, ly) in enumerate(self.choices):
            e = page.layers.find(ly[0], ly[1]) or {}
            tag = f"c{k}"
            self.tree.insert("", "end", iid=str(k), text=lab, tags=(tag,))
            self.tree.tag_configure(tag, foreground=e.get("color", T.TEXT))
        pick = next((k for k, (_, ly) in enumerate(self.choices) if cur and ly[:2] == list(cur[:2])), 0)
        if self.choices:
            self.tree.selection_set(str(pick))
            self.tree.see(str(pick))
        self.tree.bind("<Double-1>", lambda e: self.ok())
        self.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.cancel())
        self.protocol("WM_DELETE_WINDOW", self.close_keep)
        self.after(60, lambda: self.winfo_exists() and self.tree.focus_set())

    def _current_layer(self):
        for k, oid in self.objs:
            o = self.pg.array(oid) if k == "array" else next((g for g in self.pg.d["free"] if g["id"] == oid), None)
            if o is not None:
                return o.get("layer")
        return None

    def chosen(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return self.choices[int(sel[0])][1]

    def pick(self, key):
        """程式用（自我測試）：選 (layer, datatype)。"""
        k = next((i for i, (_, ly) in enumerate(self.choices) if ly[:2] == [int(key[0]), int(key[1])]), None)
        if k is not None:
            self.tree.selection_set(str(k))
        return k is not None

    def ok(self):
        ly = self.chosen()
        if ly is None:
            return False
        self.pg.set_objs_layer(self.objs, ly)
        if self.remember.get():
            self.pg.set_new_layer(ly)
        self.pg.app.status(f"放在 {ly[0]}/{ly[1]} {ly[2]}".strip(), "ok")
        self.destroy()
        return True

    def cancel(self):
        """不要剛剛加的：復原（剛剛加的時候記的那一步）。"""
        self.destroy()
        self.pg.undo()
        self.pg.app.status("沒有新增（已經拿掉）", "info")

    def close_keep(self):
        self.destroy()
        self.pg.app.status("先放在預設的那一層（右邊可以改）", "info")


# ---------------------------------------------------------------------------- v0.41：參數化形狀
# 用「打座標加形狀」加的矩形 / 圓 / 圓環 / 圓弧 / 圓角矩形記住參數：之後在右邊改半徑、寬高就重新產生；可以存成樣板
# v0.42：更多形狀（正多邊形、星形、十字、L、T）、參數化元件（Hall bar、van der Pauw、TLM、叉指、螺旋、上閘極），
#        欄位可以打公式、用設計的變數（W*2、gap+0.5…），改變數全部跟著重新產生
from ..layout import params as PR
from ..layout import pcells as PC

PARAM_FIELDS = {
    "corners": (("x0", "角 1　x"), ("y0", "角 1　y"), ("x1", "角 2　x"), ("y1", "角 2　y")),
    "center": (("cx", "中心 x"), ("cy", "中心 y"), ("w", "寬"), ("h", "高"), ("ang", "角度 °")),
    "ellipse": (("ex", "中心 x"), ("ey", "中心 y"), ("rx", "半徑 x"), ("ry", "半徑 y（空白 = 圓）"), ("en", "幾邊"),
                ("ea", "角度 °")),
    "rrect": (("rcx", "中心 x"), ("rcy", "中心 y"), ("rw", "寬"), ("rh", "高"), ("rr", "圓角半徑"), ("ra", "角度 °")),
    "donut": (("dcx", "中心 x"), ("dcy", "中心 y"), ("dro", "外半徑"), ("dri", "內半徑"), ("dn", "幾邊")),
    "arc": (("acx", "中心 x"), ("acy", "中心 y"), ("aro", "外半徑"), ("ari", "內半徑（0 = 扇形）"), ("aa0", "從 °"),
            ("aa1", "到 °（逆時針）"), ("an", "整圈幾邊")),
    "regpoly": (("pcx", "中心 x"), ("pcy", "中心 y"), ("pr", "外接圓半徑"), ("pn", "幾邊"), ("pa", "角度 °")),
    "star": (("scx", "中心 x"), ("scy", "中心 y"), ("sro", "外半徑"), ("sri", "內半徑"), ("sn", "幾個角"), ("sa", "角度 °")),
    "cross": (("ccx", "中心 x"), ("ccy", "中心 y"), ("cl", "全長"), ("cw", "臂寬"), ("ca", "角度 °")),
    "lshape": (("lcx", "中心 x"), ("lcy", "中心 y"), ("lw", "寬"), ("lh", "高"), ("lt", "粗細"), ("la", "角度 °")),
    "tshape": (("tcx", "中心 x"), ("tcy", "中心 y"), ("tw", "上面寬"), ("th", "全高"), ("tt", "粗細"), ("ta", "角度 °")),
}
PARAM_DEFAULTS = {"en": "64", "ea": "0", "ra": "0", "rr": "2", "dn": "64", "ari": "0", "aa0": "0", "aa1": "90",
                  "an": "64", "ang": "0", "pn": "6", "pa": "0", "sn": "5", "sa": "0", "ca": "0", "la": "0", "ta": "0",
                  "pr": "5", "sro": "6", "sri": "2.5", "cl": "10", "cw": "2", "lw": "8", "lh": "8", "lt": "2", "tw": "8",
                  "th": "8", "tt": "2"}
PARAM_NAMES = {"corners": "矩形", "center": "矩形", "ellipse": "圓 / 橢圓", "rrect": "圓角矩形", "donut": "圓環",
               "arc": "圓弧", "regpoly": "正多邊形", "star": "星形", "cross": "十字", "lshape": "L 形", "tshape": "T 形"}
PARAM_CENTER = {"center": ("cx", "cy"), "ellipse": ("ex", "ey"), "rrect": ("rcx", "rcy"), "donut": ("dcx", "dcy"),
                "arc": ("acx", "acy"), "regpoly": ("pcx", "pcy"), "star": ("scx", "scy"), "cross": ("ccx", "ccy"),
                "lshape": ("lcx", "lcy"), "tshape": ("tcx", "tcy")}
for _k, (_nm, _fields, _fn) in PC.PCELLS.items():                # 參數化元件：元件自己的欄位 + 中心、角度
    PARAM_FIELDS["pc_" + _k] = tuple((f, lab) for f, lab, _ in _fields) + (("x", "中心 x"), ("y", "中心 y"),
                                                                         ("angle", "角度 °"))
    PARAM_NAMES["pc_" + _k] = _nm
    PARAM_CENTER["pc_" + _k] = ("x", "y")


def field_default(k, f):
    """這種形狀這個欄位的預設值（參數化元件照元件自己的預設）。"""
    if k.startswith("pc_") and k[3:] in PC.PCELLS:
        return "0" if f == "angle" else PC.defaults(k[3:]).get(f, "")
    return PARAM_DEFAULTS.get(f, "")


# 「打座標加形狀」的種類（照順序；▦ = 參數化元件）
KIND_LIST = (("corners", "矩形：兩個角"), ("center", "矩形：中心、寬高、角度"), ("rrect", "圓角矩形"),
             ("ellipse", "圓 / 橢圓：中心、半徑"), ("donut", "圓環"), ("arc", "圓弧（環的一段 / 扇形）"),
             ("regpoly", "正多邊形"), ("star", "星形"), ("cross", "十字"), ("lshape", "L 形"), ("tshape", "T 形"),
             ("poly", "多邊形：貼上座標")) + tuple(("pc_" + k, "▦ " + v[0]) for k, v in PC.PCELLS.items())


def _pf(v, k, vars=None):
    """欄位 → 數字（可以是公式、用變數）；看不懂 → None。"""
    return PR.num(v.get(k, ""), vars)


def _star_pts(cx, cy, ro, ri, n, deg):
    a0 = math.radians(deg) + math.pi / 2
    pts = []
    for i in range(2 * n):
        r = ro if i % 2 == 0 else ri
        a = a0 + math.pi * i / n
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return np.asarray(pts, float)


def _place(local, cx, cy, deg):
    return geom.rotate(np.asarray(local, float), deg or 0.0) + np.array([cx, cy], float)


def param_polys(k, v, vars=None):
    """參數 → [多邊形]（一般形狀一個；參數化元件可能好幾個）；填得不對 → None。"""
    if k.startswith("pc_"):
        kind = k[3:]
        if kind not in PC.PCELLS:
            return None
        vals = {f: _pf(v, f, vars) for f, _ in PARAM_FIELDS[k]}
        if any(vals[f] is None for f, _, _ in PC.PCELLS[kind][1]) or vals["x"] is None or vals["y"] is None:
            return None
        try:
            return PC.generate(kind, vals, vals["x"], vals["y"], vals.get("angle") or 0.0)
        except (ValueError, ZeroDivisionError):
            return None
    q = param_points(k, v, vars)
    return None if q is None else [np.asarray(q, float)]


def param_points(k, v, vars=None):
    """參數（字串或數字的 dict）→ 點；填得不對 → None。"""
    f = (lambda key: _pf(v, key, vars))
    if k == "corners":
        a = [f(x) for x in ("x0", "y0", "x1", "y1")]
        if None in a or abs(a[0] - a[2]) < 1e-9 or abs(a[1] - a[3]) < 1e-9:
            return None
        return rect_from_corners(a[:2], a[2:])
    if k == "center":
        a = [f(x) for x in ("cx", "cy", "w", "h", "ang")]
        if None in a[:4] or a[2] <= 0 or a[3] <= 0:
            return None
        return geom.rect(a[0], a[1], a[2], a[3], a[4] or 0.0)
    if k == "ellipse":
        ex, ey, rx, en, ea = (f(x) for x in ("ex", "ey", "rx", "en", "ea"))
        ry = f("ry") if str(v.get("ry", "")).strip() else rx
        if None in (ex, ey, rx, ry) or rx <= 0 or ry <= 0:
            return None
        return ellipse_pts(ex, ey, rx, ry, max(3, int(en or 64)), ea or 0.0)
    if k == "rrect":
        a = [f(x) for x in ("rcx", "rcy", "rw", "rh", "rr", "ra")]
        if None in a[:4] or a[2] <= 0 or a[3] <= 0:
            return None
        return rounded_rect_pts(a[0], a[1], a[2], a[3], a[4] or 0.0, a[5] or 0.0)
    if k == "donut":
        a = [f(x) for x in ("dcx", "dcy", "dro", "dri", "dn")]
        if None in a[:4] or a[2] <= 0 or a[3] < 0 or a[3] >= a[2]:
            return None
        return donut_pts(a[0], a[1], a[2], a[3], max(3, int(a[4] or 64)))
    if k == "arc":
        a = [f(x) for x in ("acx", "acy", "aro", "ari", "aa0", "aa1", "an")]
        if None in a[:3] or a[2] <= 0 or None in a[4:6]:
            return None
        ri = a[3] or 0.0
        if ri < 0 or ri >= a[2] or abs(a[5] - a[4]) < 1e-6:
            return None
        return arc_pts(a[0], a[1], a[2], ri, a[4], a[5], max(3, int(a[6] or 64)))
    if k == "regpoly":
        cx, cy, r, n, ang = (f(x) for x in ("pcx", "pcy", "pr", "pn", "pa"))
        if None in (cx, cy, r) or r <= 0 or n is None or not 3 <= int(n) <= 512:
            return None
        t = np.linspace(0, 2 * math.pi, int(n), endpoint=False) + math.radians((ang or 0.0) + 90.0)
        return np.c_[cx + r * np.cos(t), cy + r * np.sin(t)]
    if k == "star":
        cx, cy, ro, ri, n, ang = (f(x) for x in ("scx", "scy", "sro", "sri", "sn", "sa"))
        if None in (cx, cy, ro, ri) or ro <= 0 or ri <= 0 or ri >= ro or n is None or not 3 <= int(n) <= 100:
            return None
        return _star_pts(cx, cy, ro, ri, int(n), ang or 0.0)
    if k == "cross":
        cx, cy, L, w, ang = (f(x) for x in ("ccx", "ccy", "cl", "cw", "ca"))
        if None in (cx, cy, L, w) or L <= 0 or w <= 0 or w >= L:
            return None
        a, b = L / 2, w / 2
        loc = [(-b, -a), (b, -a), (b, -b), (a, -b), (a, b), (b, b), (b, a), (-b, a), (-b, b), (-a, b), (-a, -b), (-b, -b)]
        return _place(loc, cx, cy, ang)
    if k in ("lshape", "tshape"):
        p_ = "l" if k == "lshape" else "t"
        cx, cy, w, h, t, ang = (f(p_ + x) for x in ("cx", "cy", "w", "h", "t", "a"))
        if None in (cx, cy, w, h, t) or min(w, h, t) <= 0 or t >= min(w, h):
            return None
        if k == "lshape":
            loc = [(0, 0), (w, 0), (w, t), (t, t), (t, h), (0, h)]
        else:
            loc = [(w / 2 - t / 2, 0), (w / 2 + t / 2, 0), (w / 2 + t / 2, h - t), (w, h - t), (w, h), (0, h), (0, h - t),
                   (w / 2 - t / 2, h - t)]
        loc = np.asarray(loc, float) - (w / 2, h / 2)
        return _place(loc, cx, cy, ang)
    return None


def make_param(k, v):
    """→ 存在形狀上的 {"kind", "v": {欄位: 字串}}（只留這種形狀用得到的欄位）。"""
    if k not in PARAM_FIELDS:
        return None
    return {"kind": k, "v": {f: str(v.get(f, "")).strip() for f, _ in PARAM_FIELDS[k]}}


def _fmt(x):
    return f"{x:.4f}".rstrip("0").rstrip(".")


def param_sync(g, vars=None):
    """形狀的參數還對得上它現在的點嗎？只被移動過 → 中心跟著改、回傳新的參數；被轉、縮放、改過點 → None（參數不能用了）。
    參數化元件的每一塊（part）各自比對自己那一塊。"""
    pm = g.get("param") if isinstance(g, dict) else None
    if not pm or pm.get("kind") not in PARAM_FIELDS:
        return None
    k, v = pm["kind"], dict(pm.get("v") or {})
    polys = param_polys(k, v, vars)
    part = int(pm.get("part", 0) or 0)
    if not polys or part >= len(polys):
        return None
    pts = np.asarray(polys[part], float)
    cur = np.asarray(g.get("pts") or [], float)
    if cur.shape != pts.shape:
        return None
    out = {"kind": k, "v": v}
    for key in ("part", "pid"):
        if key in pm:
            out[key] = pm[key]
    if np.allclose(pts, cur, atol=1e-3):
        return out
    d = cur[0] - pts[0]
    if not np.allclose(pts + d, cur, atol=1e-3):
        return None
    if k == "corners":
        for a, b in (("x0", 0), ("y0", 1), ("x1", 0), ("y1", 1)):
            v[a] = _fmt(_pf(v, a, vars) + d[b])
    else:
        cx, cy = PARAM_CENTER[k]
        v[cx] = _fmt(_pf(v, cx, vars) + d[0])
        v[cy] = _fmt(_pf(v, cy, vars) + d[1])
    return out


def template_from(pm):
    """參數 → 樣板（中心 / 角拿掉，放的時候再給位置）。"""
    k = pm["kind"]
    v = dict(pm["v"])
    if k == "corners":
        x0, y0, x1, y1 = (_pf(v, a) for a in ("x0", "y0", "x1", "y1"))
        return {"kind": "center", "v": {"cx": "", "cy": "", "w": f"{abs(x1 - x0):g}", "h": f"{abs(y1 - y0):g}",
                                        "ang": "0"}}
    for c in PARAM_CENTER.get(k, ()):
        v[c] = ""
    return {"kind": k, "v": v}


def shape_templates(app):
    lst = app.state.get("shape_templates")
    if not isinstance(lst, list):
        lst = []
        app.state["shape_templates"] = lst
    return lst


def save_template(app, name, pm):
    """存成樣板（同名的覆蓋）→ 樣板。"""
    t = template_from(pm)
    t["name"] = str(name).strip() or PARAM_NAMES.get(pm["kind"], "形狀")
    lst = shape_templates(app)
    lst[:] = [x for x in lst if x.get("name") != t["name"]] + [t]
    del lst[:-30]                                                   # 最多 30 個
    app.save_state_soon()
    return t


# ---------------------------------------------------------------------------- 打座標加形狀
class ShapeDialog(tk.Toplevel):
    """⌨ 打座標加形狀：矩形、圓、圓環、圓弧、正多邊形、星形、十字、L / T、多邊形（貼上座標），
    v0.42 還有參數化元件（Hall bar、van der Pauw、TLM、叉指、螺旋、上閘極）。欄位可以打公式、用設計的變數。"""

    KINDS = KIND_LIST
    # v0.38：圓環、圓角矩形、圓弧的欄位（key, 名稱, 預設）—— 舊的寫法留著（自我測試、樣板都照這些 key）
    MORE = {"rrect": (("rcx", "中心 x", ""), ("rcy", "中心 y", ""), ("rw", "寬", ""), ("rh", "高", ""),
                      ("rr", "圓角半徑", "2"), ("ra", "角度 °", "0")),
            "donut": (("dcx", "中心 x", ""), ("dcy", "中心 y", ""), ("dro", "外半徑", ""), ("dri", "內半徑", ""),
                      ("dn", "幾邊", "64")),
            "arc": (("acx", "中心 x", ""), ("acy", "中心 y", ""), ("aro", "外半徑", ""), ("ari", "內半徑（0 = 扇形）", "0"),
                    ("aa0", "從 °", "0"), ("aa1", "到 °（逆時針）", "90"), ("an", "整圈幾邊", "64"))}

    def __init__(self, page):
        super().__init__(page.app.root)
        self.pg = page
        self.title("打座標加形狀")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(440), T.px(520), T.px_min(320), T.px_min(300))
        self.minsize(T.px_min(320), T.px_min(300))
        a = T.accent(KEY)
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        self.ok_btn = br.add(ttk.Button(br, text="✓ 加上去", style=f"{KEY}.Accent.TButton", command=self.add))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.close))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        body = sf.body
        tk.Label(body, text="⌨ 打座標加形狀", bg=T.CARD, fg=a["text"], font=T.font(11, "bold"), anchor="w").pack(fill="x")
        st = page.st.get("shape_dlg") or {}
        # v0.41：存過的樣板（右邊屬性欄「存成樣板」）：選一個 = 填好欄位，只要再給位置
        tl = shape_templates(page.app)
        if tl:
            trow = tk.Frame(body, bg=T.CARD)
            trow.pack(fill="x", pady=(4, 2))
            tk.Label(trow, text="樣板", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
            self.tpl_var = tk.StringVar(value="")
            self.tpl_cb = ttk.Combobox(trow, textvariable=self.tpl_var, values=[t["name"] for t in tl], state="readonly",
                                       width=16)
            self.tpl_cb.pack(side="left", fill="x", expand=True, padx=(6, 0))
            self.tpl_cb.bind("<<ComboboxSelected>>", lambda e: self.use_template(self.tpl_var.get()))
        # v0.42：種類很多：用下拉選（▦ = 參數化元件）
        kr = tk.Frame(body, bg=T.CARD)
        kr.pack(fill="x", pady=(4, 2))
        tk.Label(kr, text="形狀", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
        k0 = st.get("kind", "corners")
        self.kind = tk.StringVar(value=k0 if k0 in dict(self.KINDS) else "corners")
        self.kind_lab = tk.StringVar(value=dict(self.KINDS)[self.kind.get()])
        self.kind_cb = ttk.Combobox(kr, textvariable=self.kind_lab, values=[t for _, t in self.KINDS], state="readonly",
                                    width=20)
        self.kind_cb.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.kind_cb.bind("<<ComboboxSelected>>", lambda e: self._kind_picked())
        self.kind.trace_add("write", lambda *x: self.kind_lab.set(dict(self.KINDS).get(self.kind.get(), "")))
        lr = tk.Frame(body, bg=T.CARD)
        lr.pack(fill="x", pady=(6, 2))
        tk.Label(lr, text="放在", bg=T.CARD, fg=T.TEXT, font=T.font(10)).pack(side="left")
        self.choices = layer_choices(page)
        cur = page.new_layer() or page._electrode_layer()
        self.layer_var = tk.StringVar(value=next((lab for lab, ly in self.choices if ly[:2] == list(cur[:2])),
                                                 self.choices[0][0] if self.choices else ""))
        self.layer_cb = ttk.Combobox(lr, textvariable=self.layer_var, values=[c[0] for c in self.choices],
                                     state="readonly", width=16)
        self.layer_cb.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.layer_cb.bind("<<ComboboxSelected>>", lambda e: self.update_preview())
        self.vars = {}
        self.forms = {}
        f1 = tk.Frame(body, bg=T.CARD)
        for r, (k, lab) in enumerate((("x0", "角 1　x"), ("y0", "角 1　y"), ("x1", "角 2　x"), ("y1", "角 2　y"))):
            self._row(f1, r, k, lab, st.get(k, ""))
        f2 = tk.Frame(body, bg=T.CARD)
        for r, (k, lab) in enumerate((("cx", "中心 x"), ("cy", "中心 y"), ("w", "寬"), ("h", "高"), ("ang", "角度 °"))):
            self._row(f2, r, k, lab, st.get(k, "0" if k == "ang" else ""))
        f4 = tk.Frame(body, bg=T.CARD)
        for r, (k, lab) in enumerate((("ex", "中心 x"), ("ey", "中心 y"), ("rx", "半徑 x"), ("ry", "半徑 y（空白 = 圓）"),
                                      ("en", "幾邊"), ("ea", "角度 °"))):
            self._row(f4, r, k, lab, st.get(k, {"en": "64", "ea": "0"}.get(k, "")))
        more = {}
        for kind, rows in self.MORE.items():
            fm = tk.Frame(body, bg=T.CARD)
            for r, (k, lab, dv) in enumerate(rows):
                self._row(fm, r, k, lab, st.get(k, dv))
            more[kind] = fm
        # v0.42：新的形狀、參數化元件：照 PARAM_FIELDS 自動做表單（參數化元件的欄位前面加 種類. 分開，名稱一樣也不會混）
        cx0, cy0 = page._flake_center()
        for kind, _t in self.KINDS:
            if kind in more or kind in ("corners", "center", "ellipse", "poly"):
                continue
            fm = tk.Frame(body, bg=T.CARD)
            for r, (f, lab) in enumerate(PARAM_FIELDS[kind]):
                dv = field_default(kind, f)
                if kind in PARAM_CENTER and f in PARAM_CENTER[kind]:
                    dv = f"{(cx0 if f == PARAM_CENTER[kind][0] else cy0):.3f}"
                self._row(fm, r, self._vk(kind, f), lab, st.get(self._vk(kind, f), dv))
            more[kind] = fm
        f3 = tk.Frame(body, bg=T.CARD)
        fit_label(tk.Label(f3, text="一行一個點：x, y（µm；Tab、空白、分號分開都可以，可以從 Excel 複製兩欄貼上；有標題列沒關係）",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x")
        self.text = tk.Text(f3, height=7, width=30, font=(T.MONO_FAMILY, 9), wrap="none", relief="solid", bd=1)
        self.text.pack(fill="both", expand=True, pady=(2, 0))
        self.text.insert("1.0", st.get("poly", ""))
        self.text.bind("<<Modified>>", self._text_changed)
        self.forms = {"corners": f1, "center": f2, "ellipse": f4, "poly": f3, **more}
        self.info = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 6)
        self.info.pack(side="bottom", fill="x", pady=(6, 0))
        fit_label(tk.Label(body, text="數字欄位可以打公式、用變數（例如 W*2、gap+0.5、sqrt(2)*L；變數在「ƒ 變數…」）。",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left"), 6).pack(
            side="bottom", fill="x", pady=(4, 0))
        for v in self.vars.values():
            v.trace_add("write", lambda *x: self.update_preview())
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._kind_changed()

    @staticmethod
    def _vk(kind, f):
        return f"{kind}.{f}" if kind.startswith("pc_") or kind in ("regpoly", "star", "cross", "lshape", "tshape") else f

    def values(self, kind=None):
        """這種形狀的欄位 {欄位: 字串}（參數化元件的拿掉前面的 種類.）。"""
        kind = kind or self.kind.get()
        return {f: self.vars[self._vk(kind, f)].get() for f, _ in PARAM_FIELDS.get(kind, ())
                if self._vk(kind, f) in self.vars}

    def _kind_picked(self):
        lab = self.kind_lab.get()
        k = next((k for k, t in self.KINDS if t == lab), "corners")
        if self.kind.get() != k:
            self.kind.set(k)
        self._kind_changed()

    def use_template(self, name):
        t = next((t for t in shape_templates(self.pg.app) if t.get("name") == name), None)
        if t is None or t.get("kind") not in PARAM_FIELDS:
            return False
        self.kind.set(t["kind"])
        for k, val in (t.get("v") or {}).items():
            vk = self._vk(t["kind"], k)
            if vk in self.vars and str(val) != "":
                self.vars[vk].set(str(val))
        self._kind_changed()
        self.pg.app.status(f"樣板「{name}」：填好了，再給中心位置（可以在畫布上量）就能加上去", "info")
        return True

    def _row(self, f, r, k, lab, val):
        tk.Label(f, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=1)
        self.vars[k] = tk.StringVar(value=str(val))
        ttk.Entry(f, textvariable=self.vars[k], width=12).grid(row=r, column=1, sticky="we", padx=(8, 4))
        base = k.split(".")[-1]
        unit = ("°" if ("°" in lab or base in ("ang", "angle")) else
                "邊" if base in ("en", "dn", "an", "pn") else
                "個" if base in ("n", "sn") or lab.startswith("幾") else
                "圈" if base == "turns" else "µm")
        if base in ("ang", "ea", "ra"):
            unit = "°（逆時針）"
        tk.Label(f, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=r, column=2, sticky="w")
        f.columnconfigure(1, weight=1)

    def _text_changed(self, _e=None):
        try:
            self.text.edit_modified(False)
        except tk.TclError:
            return
        self.update_preview()

    def _kind_changed(self):
        for k, f in self.forms.items():
            if k == self.kind.get():
                f.pack(fill="both" if k == "poly" else "x", expand=k == "poly", pady=(4, 0), before=self.info)
            else:
                f.pack_forget()
        self.update_preview()

    def _num(self, k):
        return PR.num(self.vars[k].get(), self.pg.var_values())

    def polys(self):
        """→ [多邊形] 或 None（參數化元件可能好幾塊）。"""
        k = self.kind.get()
        if k == "poly":
            pts = parse_coords(self.text.get("1.0", "end"))
            if len(pts) < 3 or abs(geom.area(np.asarray(pts, float))) < 1e-9:
                return None
            return [np.asarray(pts, float)]
        return param_polys(k, self.values(k), self.pg.var_values())

    def points(self):
        ps = self.polys()
        return None if not ps else ps[0]

    def layer(self):
        i = self.layer_cb.current()
        return self.choices[i][1] if 0 <= i < len(self.choices) else None

    def update_preview(self):
        ps = self.polys()
        ly = self.layer()
        if not ps or ly is None:
            self.info.configure(text="還沒填好：矩形要兩個不同的角（或寬、高 > 0）；圓環 / 圓弧的內半徑要比外半徑小；"
                                     "多邊形至少 3 點、面積不是 0；公式裡的變數要先在「ƒ 變數…」定義", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
            self.pg._shape_ghost = None
        else:
            b = geom.bbox_union([geom.bbox(q) for q in ps])
            area = sum(abs(geom.area(q)) for q in ps)
            what = f"{len(ps)} 塊" if len(ps) > 1 else f"{len(ps[0])} 個點"
            self.info.configure(text=f"{what}，範圍 {b[2] - b[0]:,.3f} × {b[3] - b[1]:,.3f} µm，"
                                     f"面積 {area:,.3f} µm²；放在 {ly[0]}/{ly[1]} {ly[2]}\n"
                                     "畫布上紫色虛線是要加的形狀；按「✓ 加上去」", fg=T.TEXT)
            self.ok_btn.state(["!disabled"])
            self.pg._shape_ghost = ps
        self.pg.canvas.redraw_soon(15)
        return None if not ps else ps[0]

    def add(self):
        ps = self.polys()
        ly = self.layer()
        if not ps or ly is None:
            return None
        st = {k: v.get() for k, v in self.vars.items()}
        k = self.kind.get()
        st["kind"] = k
        st["poly"] = self.text.get("1.0", "end").strip()
        self.pg.st["shape_dlg"] = st
        pm = make_param(k, self.values(k)) if k != "poly" else None   # v0.41：記住參數（右邊可以改半徑、寬高）
        nm = PARAM_NAMES.get(k, "多邊形")
        if len(ps) == 1:
            g = self.pg.add_shape(ps[0], kind="rect" if k in ("corners", "center") else "poly", layer=ly, ask=False,
                                  what="形狀", extra={"param": pm} if pm else None)
            self.pg.app.status(f"加了一個{nm}（{ly[0]}/{ly[1]}）：右邊可以改參數；這個視窗可以繼續加", "ok")
            return g
        return self.pg.add_param_group(ps, pm, ly, nm)

    def close(self):
        self.pg._shape_ghost = None
        self.pg.canvas.redraw_soon()
        self.destroy()
