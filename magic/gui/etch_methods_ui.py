"""蝕刻率的「每個算法一個區塊」介面：

  StackDiagram   剖面示意圖（蝕刻前 / 蝕刻後並排），每個要填的量是一支有名字的箭頭；
                 亮起來的箭頭 = 這個算法（或這個欄位）用到的量。點箭頭會跳到對應的欄位。
  MethodsView    變數總表 → 總表（每個算法的結果）→ 吃穿與剩餘時間 → 每個算法一塊（示意圖 + 計算過程，預設收起來）
  MethodsDialog  獨立視窗（新增 / 修改紀錄的「∑ 計算過程」、紀錄表的「∑ 計算過程」）

算法本身在 magic/etching/methods.py（不用 Tk）。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..etching import methods as MT
from ..etching import model as MODEL
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window, set_if_changed

KEY = "Etching"
COL = {"sio2": "#d1d5db", "sio2_line": "#6b7280", "bot": "#bbf7d0", "bot_line": "#16a34a", "top": "#bfdbfe",
       "top_line": "#2563eb", "resist": "#e9d5ff", "resist_line": "#9333ea", "marker": "#fed7aa",
       "marker_line": "#ea580c", "dim": "#9ca3af", "hi": "#dc2626", "text": "#111827", "mat": "#bbf7d0"}
# 箭頭 → 對應的欄位（點箭頭跳過去）
ARROW_FIELD = {("before", "T_bot"): "bot_before", ("before", "T_top"): "top_before", ("before", "T_m"): "marker_before",
               ("before", "P_h"): "ph_before", ("before", "P_m"): "pm_before", ("after", "H_bot"): "bot_out",
               ("after", "H_tot"): "tot_out", ("after", "H_m"): "marker_out", ("after", "P_h"): "ph_after",
               ("after", "P_m"): "pm_after", ("after", "H_res"): "res_step",
               ("before", "T"): "mat_before", ("after", "S"): "mat_step", ("after", "H_out"): "mat_out",
               ("after", "S_SiO2"): "sio2_step"}
FIELD_ARROW = {v: k for k, v in ARROW_FIELD.items()}
LABELS = {("before", "P_h"): "P_h0", ("before", "P_m"): "P_m0"}


class StackDiagram(tk.Canvas):
    """左：蝕刻前（顯影後）；右：蝕刻後。不按比例，只表示「哪個量是從哪裡量到哪裡」。"""

    def __init__(self, parent, kind="stack", on_click=None, height=None, compact=False):
        super().__init__(parent, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER,
                         height=height or T.px(250), width=T.px(200))
        self.kind = kind
        self.on_click = on_click
        self.compact = compact
        self.highlight = set()          # {(階段, 箭頭)}
        self.filled = set()             # 已經填了的欄位（箭頭旁打勾）
        self.marker_resist = "half"
        self.show_res = False
        self.only = None                # 選了某個算法：只畫它用到的箭頭（None = 全部）
        self.phases = None              # 只畫其中一邊（("before",) / ("after",)）：參數卡的小圖
        self._hit = []
        self._job = None
        self.bind("<Configure>", lambda e: self.redraw_soon())
        self.bind("<Button-1>", self._click)

    # ------------------------------------------------------------------ 狀態
    def set_state(self, kind=None, highlight=None, filled=None, marker_resist=None):
        if kind is not None:
            self.kind = kind
        if highlight is not None:
            self.highlight = set(highlight)
        if filled is not None:
            self.filled = set(filled)
        if marker_resist is not None:
            self.marker_resist = marker_resist
        self.show_res = ("after", "H_res") in self.highlight or "res_step" in self.filled
        self.redraw_soon()

    def redraw_soon(self):
        if self._job is None:
            self._job = self.after(30, self.redraw)

    def _click(self, e):
        for x0, y0, x1, y1, key in self._hit:
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                if self.on_click and key in ARROW_FIELD:
                    self.on_click(ARROW_FIELD[key])
                return

    # ------------------------------------------------------------------ 畫
    def redraw(self):
        self._job = None
        if not self.winfo_exists():
            return
        self.delete("all")
        self._hit = []
        W, H = max(self.winfo_width(), 60), max(self.winfo_height(), 60)
        self._W = W
        gap = 10
        both = (("before", "蝕刻前（顯影後）" if self.kind == "stack" else "蝕刻前（塗光阻前）"),
                ("after", "蝕刻後（光阻還在）" if self.kind == "stack" else "蝕刻後（去光阻）"))
        if self.phases:                                   # 小圖：只畫一邊，左邊留位置給箭頭的名字
            phase, title = next(p for p in both if p[0] == self.phases[0])
            lm = min(T.px(26), W * 0.18)
            self.create_text(4, 3, text=title, anchor="nw", font=T.font_exact(7, "bold"), fill=T.MUTED)
            (self._stack if self.kind == "stack" else self._test)(phase, lm, 15, W - lm - 2, H - 17)
            return
        pw = (W - gap) / 2
        for k, (phase, title) in enumerate(both):
            x0 = k * (pw + gap)
            self.create_text(x0 + 6, 4, text=title, anchor="nw", font=T.font_exact(8, "bold"), fill=T.MUTED)
            (self._stack if self.kind == "stack" else self._test)(phase, x0, 18, pw, H - 22)
        self.create_line(pw + gap / 2, 4, pw + gap / 2, H - 4, fill=T.BORDER, dash=(3, 3))

    def _arrow(self, phase, name, x, y0, y1, side="w"):
        key = (phase, name)
        if self.only is not None and key not in self.only:
            return
        hi = key in self.highlight
        any_hi = bool(self.highlight)
        col = COL["hi"] if hi else (COL["dim"] if any_hi else COL["text"])
        w = 2 if hi else 1
        if abs(y1 - y0) < 6:
            y0, y1 = (y0 + y1) / 2 - 3, (y0 + y1) / 2 + 3
        self.create_line(x, y0, x, y1, fill=col, width=w, arrow="both", arrowshape=(5, 6, 2))
        label = LABELS.get(key, name)
        field = ARROW_FIELD.get(key)
        if field in self.filled:
            label += " ✓"
        tx = x - 4 if side == "w" else x + 4
        font = T.font(8, "bold" if hi else "normal")
        tid = self.create_text(tx, (y0 + y1) / 2, text=label, anchor="e" if side == "w" else "w", font=font, fill=col)
        bb = self.bbox(tid)
        W = getattr(self, "_W", 0) or self.winfo_width()
        if bb and ((side == "w" and bb[0] < 1) or (side != "w" and W > 1 and bb[2] > W - 1)):   # 名字會被切掉：換到另一邊
            self.delete(tid)
            tid = self.create_text(x + 4 if side == "w" else x - 4, (y0 + y1) / 2, text=label,
                                   anchor="w" if side == "w" else "e", font=font, fill=col)
            bb = self.bbox(tid)
        if bb:
            self._hit.append((min(bb[0], x - 4), min(bb[1], min(y0, y1)), max(bb[2], x + 4), max(bb[3], max(y0, y1)), key))

    def _leader(self, x0, x1, y):
        self.create_line(x0, y, x1, y, fill=COL["dim"], dash=(2, 2))

    def _rect(self, x0, y0, x1, y1, kind, text=""):
        self.create_rectangle(x0, y0, x1, y1, fill=COL[kind], outline=COL[kind + "_line"])
        if text and (x1 - x0) > 34 and (y1 - y0) > 11:
            self.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=text, font=T.font_exact(7), fill=COL[kind + "_line"])

    def _stack(self, phase, ox, oy, w, h):
        """疊層：bottom hBN（左邊多出一段只有 bottom）、top hBN、右邊一半蓋光阻、最右邊是 marker。"""
        after = phase == "after"
        u = h / 200.0                                   # 垂直單位
        X = lambda f: ox + f * w                        # noqa: E731
        base = oy + h - 26 * u                          # 原本的 SiO2 表面
        d_s, d_h = (14 * u, 20 * u) if after else (0.0, 0.0)
        floor = base + d_s
        t_bot, t_top, t_m, p_r = 50 * u, 32 * u, 34 * u, (44 * u if after else 56 * u)
        xa, xb, xc, xd = X(0.20), X(0.36), X(0.50), X(0.64)      # ledge 左、top 左、光阻左、疊層右
        mx0, mx1 = X(0.76), X(0.94)
        mxm = (mx0 + mx1) / 2
        # SiO2：地板，被保護的地方留下墊高的一塊
        self.create_rectangle(ox + 2, floor, ox + w - 2, oy + h, fill=COL["sio2"], outline=COL["sio2_line"])
        if after:
            for a, b_ in ((xa, xd), (mx0, mx1)):
                self.create_rectangle(a, base, b_, floor, fill=COL["sio2"], outline=COL["sio2_line"])
        self.create_text(ox + w / 2, (floor + oy + h) / 2, text="SiO2", font=T.font_exact(7), fill=COL["sio2_line"])
        # bottom hBN
        self._rect(xa, base - t_bot + d_h, xb, base, "bot")
        self._rect(xb, base - t_bot, xd, base, "bot", "bottom hBN")
        # top hBN：開口裡（xb..xc）被吃掉 d_h，光阻下（xc..xd）不變
        top_y = base - t_bot - t_top
        self._rect(xb, top_y + d_h, xc, base - t_bot, "top")
        self._rect(xc, top_y, xd, base - t_bot, "top", "top")
        # 光阻
        self._rect(xc, top_y - p_r, xd, top_y, "resist", "光阻")
        # marker
        self._rect(mx0, base - t_m, mx1, base, "marker", "marker")
        mr = self.marker_resist
        if mr == "half":
            self._rect(mxm, base - t_m - p_r, mx1, base - t_m, "resist")
        elif mr == "full":
            self._rect(mx0, base - t_m - p_r, mx1, base - t_m, "resist", "光阻")
        ax1, ax2 = X(0.07), X(0.145)
        if not after:
            self._leader(ax2, xa, base - t_bot)
            self._arrow(phase, "T_bot", ax2, base, base - t_bot)
            self._leader(ax1, xb, top_y)
            self._arrow(phase, "T_top", ax1, base - t_bot, top_y)
            if mr != "full":
                self._arrow(phase, "T_m", mx0 - 5, base, base - t_m)
        else:
            self._leader(ax2, xa, base - t_bot + d_h)
            self._arrow(phase, "H_bot", ax2, floor, base - t_bot + d_h)
            self._leader(ax1, xb, top_y + d_h)
            self._arrow(phase, "H_tot", ax1, floor, top_y + d_h)
            if mr != "full":
                self._arrow(phase, "H_m", mx0 - 5, floor, base - t_m)
            if self.show_res:
                rx0, rx1 = X(0.66), X(0.73)
                self.create_rectangle(rx0, floor - 8 * u, rx1, floor, fill=COL["sio2"], outline=COL["sio2_line"])
                self._arrow(phase, "H_res", rx1 + 4, floor, floor - 8 * u, side="e")
        # 光阻台階
        px = (xb + xc) / 2 + 4
        self._leader(px, xc, top_y - p_r)
        self._arrow(phase, "P_h", px, top_y - p_r, top_y + d_h, side="w")
        if mr == "half":
            qx = (mx0 + mxm) / 2
            self._leader(qx, mxm, base - t_m - p_r)
            self._arrow(phase, "P_m", qx, base - t_m - p_r, base - t_m, side="w")

    def _test(self, phase, ox, oy, w, h):
        """測試片：單一材料、去光阻後量。"""
        after = phase == "after"
        u = h / 200.0
        X = lambda f: ox + f * w                        # noqa: E731
        base = oy + h - 26 * u
        d_s, d_h = (14 * u, 26 * u) if after else (0.0, 0.0)
        floor = base + d_s
        t, t_m = 70 * u, 36 * u
        xa, xm, xb = X(0.22), X(0.42), X(0.62)
        mx0, mx1 = X(0.76), X(0.94)
        self.create_rectangle(ox + 2, floor, ox + w - 2, oy + h, fill=COL["sio2"], outline=COL["sio2_line"])
        if after:
            for a, b_ in ((xa, xb), (mx0, mx1), (X(0.03), X(0.12))):
                self.create_rectangle(a, base, b_, floor, fill=COL["sio2"], outline=COL["sio2_line"])
        self.create_text(ox + w / 2, (floor + oy + h) / 2, text="SiO2", font=T.font_exact(7), fill=COL["sio2_line"])
        self._rect(xa, base - t + d_h, xm, base, "bot")
        self._rect(xm, base - t, xb, base, "bot", "材料")
        self._rect(mx0, base - t_m, mx1, base, "marker", "marker")
        if not after:
            self._arrow(phase, "T", xa - 5, base, base - t)
            self._arrow(phase, "T_m", mx0 - 5, base, base - t_m)
        else:
            self._arrow(phase, "H_out", xa - 5, floor, base - t + d_h)
            self._leader(xm - 12, xm, base - t)
            self._arrow(phase, "S", xm - 12, base - t, base - t + d_h)
            self._arrow(phase, "H_m", mx0 - 5, floor, base - t_m)
            self._arrow(phase, "S_SiO2", X(0.12) + 5, base, floor, side="e")


# 實際樣品的流程（左邊的分頁）：每一步要做什麼、會量到哪幾格
STACK_STAGES = [
    ("①", "顯影後", "曝光、顯影完先不要蝕刻。開口要跨過 hBN 的邊緣（一邊是 SiO2、一邊是 hBN），marker 旁邊也留一段沒有光阻的地方，"
                   "等一下掃 AFM 才看得到每一階。光阻（紫色）留在要保護的地方，蝕刻時會跟著變薄。"),
    ("②", "掃 AFM（蝕刻前）", "AFM（tapping mode）沿著開口、垂直跨過 hBN 的邊緣掃一條線（看探針）。在 AFM 軟體（Gwyddion / XEI）"
                           "先做平面校正（只用 SiO2 的地方當基準），再拉 line profile：每一階兩邊各取一段平的地方（上面圖裡的粗線）"
                           "平均、相減，就是台階高度。由低到高依序填：T_bot（SiO2 → bottom hBN）、T_top（bottom → top hBN）、"
                           "P_h0（光阻頂 → 開口裡的 hBN）；marker 那邊：T_m、P_m0。看不到 SiO2（開口整個在 hBN 上）就留空。"),
    ("③", "蝕刻", "蝕刻 t 秒：開口裡露出來的 top / bottom hBN 一起被吃（同一種材料，吃得一樣快）、露出的 SiO2 也被吃（地板變低），"
                 "光阻變薄；marker 預設不變（會變的話右邊選「marker 高度會變」）。吃太久 bottom hBN 會被吃穿，下面會提醒。"),
    ("④", "掃 AFM（蝕刻後）", "光阻還在，同一條線再掃一次（同樣先平面校正）。地板 = 被吃過的 SiO2。填：H_bot（地板 → bottom hBN）、"
                           "H_tot（地板 → top hBN）、P_h（光阻頂 → 開口裡的 hBN，量平台中間、不要量邊緣）；marker：H_m、P_m。"
                           "不用全部填：填得越多，能用的算法越多，可以互相檢查。"),
    ("⑤", "每個量對照", "蝕刻前、後並排：每個要填的量是一支有名字的箭頭。紅色 = 現在選的算法用到的量；點箭頭會跳到那一格。"),
]


class StackAnim(tk.Canvas):
    """實際樣品的卡通示意圖（一次一個階段）：顯影後 → 掃 AFM（探針沿著表面走，上面畫出 profile、量到的台階）
    → 蝕刻（電漿打下來、露出的 hBN 和 SiO2 變低、光阻變薄）→ 再掃一次。不按比例。"""

    STEPS = {"before": [("T_bot", "xa"), ("T_top", "xb"), ("P_h", "xc"), ("T_m", "mx0"), ("P_m", "mxm")],
             "after": [("H_bot", "xa"), ("H_tot", "xb"), ("P_h", "xc"), ("H_m", "mx0"), ("P_m", "mxm")]}

    def __init__(self, parent, on_click=None):
        super().__init__(parent, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER,
                         height=T.px(250), width=T.px(200))
        self.on_click = on_click
        self.stage = 1
        self.tau = 0.0                  # 蝕刻進度 0 → 1
        self.tip = None                 # 探針的位置（0 → 1，None = 不畫）
        self.particles = []
        self.highlight = set()
        self.filled = set()
        self.marker_resist = "half"
        self.only = None
        self._hit = []
        self._job = None
        self.bind("<Configure>", lambda e: self.redraw_soon())
        self.bind("<Button-1>", self._click)

    def set_state(self, stage=None, tau=None, tip=..., highlight=None, filled=None, marker_resist=None):
        if stage is not None:
            self.stage = stage
        if tau is not None:
            self.tau = max(0.0, min(1.0, tau))
        if tip is not ...:
            self.tip = tip
        if highlight is not None:
            self.highlight = set(highlight)
        if filled is not None:
            self.filled = set(filled)
        if marker_resist is not None:
            self.marker_resist = marker_resist
        self.redraw_soon()

    def redraw_soon(self):
        if self._job is None:
            self._job = self.after(30, self.redraw)

    def _click(self, e):
        for x0, y0, x1, y1, key in self._hit:
            if x0 <= e.x <= x1 and y0 <= e.y <= y1 and self.on_click and key in ARROW_FIELD:
                self.on_click(ARROW_FIELD[key])
                return

    # ------------------------------------------------------------------ 幾何
    def geometry(self):
        """目前這一步的剖面：[(x0, y0, x1, y1, 種類)]、各個位置、地板。"""
        W, H = max(self.winfo_width(), 80), max(self.winfo_height(), 80)
        top_band = H * 0.36 if self.stage in (1, 3) else H * 0.12      # 掃 AFM 時上面留給 profile
        oy, h = top_band, H - top_band - 4
        u = h / 170.0
        X = lambda f: 8 + f * (W - 16)                  # noqa: E731
        after = self.stage >= 3
        k = 1.0 if self.stage == 3 else (self.tau if self.stage == 2 else 0.0)
        base = oy + h - 24 * u
        d_s, d_h, d_r = 14 * u * k, 20 * u * k, 12 * u * k
        floor = base + d_s
        t_bot, t_top, t_m, p_r = 46 * u, 30 * u, 32 * u, 52 * u - d_r
        g = dict(W=W, H=H, oy=oy, u=u, base=base, floor=floor, after=after,
                 xa=X(0.22), xb=X(0.38), xc=X(0.52), xd=X(0.66), mx0=X(0.78), mx1=X(0.95))
        g["mxm"] = (g["mx0"] + g["mx1"]) / 2
        xa, xb, xc, xd, mx0, mx1, mxm = (g[k_] for k_ in ("xa", "xb", "xc", "xd", "mx0", "mx1", "mxm"))
        R = [(2, floor, W - 2, H - 2, "sio2")]
        if d_s > 0.5:
            R += [(xa, base, xd, floor, "sio2"), (mx0, base, mx1, floor, "sio2")]
        top_y = base - t_bot - t_top
        R += [(xa, base - t_bot + d_h, xb, base, "bot"), (xb, base - t_bot, xd, base, "bot"),
              (xb, top_y + d_h, xc, base - t_bot, "top"), (xc, top_y, xd, base - t_bot, "top"),
              (xc, top_y - p_r, xd, top_y, "resist"), (mx0, base - t_m, mx1, base, "marker")]
        if self.marker_resist == "half":
            R.append((mxm, base - t_m - p_r, mx1, base - t_m, "resist"))
        elif self.marker_resist == "full":
            R.append((mx0, base - t_m - p_r, mx1, base - t_m, "resist"))
        g.update(R=R, top_y=top_y, d_h=d_h, p_r=p_r, t_bot=t_bot, t_m=t_m)
        return g

    @staticmethod
    def surface(g, x):
        """x 這裡最上面的表面（探針碰到的高度，畫布座標：越小越高）。"""
        y = g["H"]
        for x0, y0, x1, y1, _ in g["R"]:
            if x0 <= x <= x1:
                y = min(y, y0)
        return y

    # ------------------------------------------------------------------ 畫
    def redraw(self):
        self._job = None
        if not self.winfo_exists():
            return
        self.delete("all")
        self._hit = []
        g = self.geometry()
        for x0, y0, x1, y1, kind in g["R"]:
            self.create_rectangle(x0, y0, x1, y1, fill=COL[kind], outline=COL[kind + "_line"])
        for (x0, y0, x1, y1, kind), text in zip(g["R"][-6:], ("", "bottom hBN", "", "top", "光阻", "marker")):
            if text and x1 - x0 > 30 and y1 - y0 > 10:
                self.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=text, font=T.font_exact(7), fill=COL[kind + "_line"])
        self.create_text(g["W"] / 2, (g["floor"] + g["H"]) / 2, text="SiO2", font=T.font_exact(7), fill=COL["sio2_line"])
        title = {0: "① 顯影後（還沒蝕刻）", 1: "② 沿著開口掃 AFM（蝕刻前）", 2: f"③ 蝕刻中（{self.tau * 100:.0f}%）",
                 3: "④ 同一條線再掃一次（蝕刻後，光阻還在）"}.get(self.stage, "")
        self.create_text(8, 4, text=title, anchor="nw", font=T.font_exact(9, "bold"), fill=T.TEXT)
        if self.stage == 0:
            y = g["base"] + 10 * g["u"]
            self.create_line(g["xa"] - 30, g["oy"] + 20, g["xc"], g["oy"] + 20, fill=COL["hi"], width=2, arrow="last")
            self.create_text(g["xa"] - 30, g["oy"] + 6, text="開口要跨過 hBN 的邊緣（看得到 SiO2 → bottom → top）",
                             anchor="w", font=T.font_exact(8), fill=COL["hi"])
            _ = y
        elif self.stage == 2:
            self._plasma(g)
        elif self.stage in (1, 3):
            self._afm(g, "before" if self.stage == 1 else "after")

    def _plasma(self, g):
        """電漿：離子往下打到沒有光阻的地方（只畫幾顆，表示方向）。"""
        import random
        rnd = random.Random(int(self.tau * 40))
        for _ in range(22):
            x = rnd.uniform(4, g["W"] - 4)
            y = rnd.uniform(g["oy"] - 10, self.surface(g, x) - 14)
            if y < 16:
                continue
            self.create_line(x, y, x, y + 9, fill="#f59e0b", width=2, arrow="last", arrowshape=(4, 5, 2))
        self.create_text(g["W"] - 8, 4, text="電漿（離子、自由基）→ 沒有光阻的地方被吃", anchor="ne", font=T.font_exact(8),
                         fill="#b45309")

    def _afm(self, g, phase):
        """探針沿著表面走；上面畫出量到的 profile，走過的台階標出名字（= 右邊的格子）。"""
        W, oy = g["W"], g["oy"]
        tip = 1.0 if self.tip is None else self.tip
        xs = [4 + i * (W - 8) / 160 for i in range(161)]
        xt = 4 + tip * (W - 8)
        # profile 圖：上面一條帶子，y 越上面越高
        p0, p1 = 22, oy - 6
        ys = [self.surface(g, x) for x in xs]
        lo, hi = max(ys), min(ys)
        span = max(lo - hi, 1.0)
        py = lambda y: p1 - (lo - y) / span * (p1 - p0)        # noqa: E731
        self.create_rectangle(4, p0 - 2, W - 4, p1 + 2, outline=T.BORDER, fill=T.TEXT_BG)
        self.create_text(8, p0, text="AFM line profile（高度 vs 位置）", anchor="nw", font=T.font_exact(7), fill=T.MUTED)
        pts = [(x, py(y)) for x, y in zip(xs, ys) if x <= xt]
        if len(pts) > 1:
            self.create_line(*[c for p in pts for c in p], fill=COL["hi"], width=2)
        # 掃描線（AFM 走過的路徑）
        self.create_line(4, oy - 1, xt, oy - 1, fill="#fca5a5", dash=(3, 3))
        # 每一階：探針走過去以後標出來；兩邊的粗線 = 軟體裡取平均的平坦區
        for name, xk in self.STEPS[phase]:
            if name == "P_m" and self.marker_resist != "half":
                continue
            if name in ("T_m", "H_m") and self.marker_resist == "full":
                continue
            if self.only is not None and (phase, name) not in self.only:
                continue
            x = g[xk]
            if xt < x + 6:
                continue
            ya, yb = self.surface(g, x - 6), self.surface(g, x + 6)
            if name in ("H_bot", "H_tot", "H_m"):            # 蝕刻後的「地板 →」：從地板量上去
                ya = g["floor"]
            if name.startswith("P_"):
                ya, yb = self.surface(g, x - 6), self.surface(g, x + 6)
            key = (phase, name)
            hi_ = key in self.highlight
            col = COL["hi"] if hi_ else T.TEXT
            for x0, x1, y in ((x - 18, x - 5, py(ya)), (x + 5, x + 18, py(yb))):
                self.create_line(x0, y, x1, y, fill="#2563eb", width=3)
            self.create_line(x + 1, py(ya), x + 1, py(yb), fill=col, width=2 if hi_ else 1, arrow="both",
                             arrowshape=(4, 5, 2))
            label = LABELS.get(key, name) + (" ✓" if ARROW_FIELD.get(key) in self.filled else "")
            tid = self.create_text(x + 5, (py(ya) + py(yb)) / 2, text=label, anchor="w",
                                   font=T.font_exact(8, "bold" if hi_ else "normal"), fill=col)
            bb = self.bbox(tid)
            if bb:
                self._hit.append((bb[0] - 4, bb[1] - 2, bb[2] + 2, bb[3] + 2, key))
        # 探針（懸臂 + 針尖）
        ys_ = self.surface(g, xt)
        self.create_polygon(xt, ys_ - 1, xt - 6, ys_ - 16, xt + 6, ys_ - 16, fill="#475569", outline="#1f2937")
        self.create_rectangle(xt - 4, ys_ - 22, xt + 40, ys_ - 16, fill="#94a3b8", outline="#1f2937")
        if tip < 0.25:
            self.create_text(xt + 44, ys_ - 19, text="AFM 探針", anchor="w", font=T.font_exact(8), fill="#334155")


class ParamIcon(tk.Canvas):
    """沒有箭頭的量的小圖：蝕刻時間（電漿 + 時鐘）、以前的紀錄（筆記本）、marker 變化、膜厚儀。"""

    def __init__(self, parent, key="t", sym="", width=None, height=None):
        super().__init__(parent, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER,
                         width=width or T.px(150), height=height or T.px(92))
        self.key, self.sym = key, sym
        self._job = None
        self.bind("<Configure>", lambda e: self.redraw_soon())

    def set_param(self, key, sym=""):
        self.key, self.sym = key, sym
        self.redraw_soon()

    def redraw_soon(self):
        if self._job is None:
            self._job = self.after(30, self.redraw)

    def redraw(self):
        self._job = None
        if not self.winfo_exists():
            return
        self.delete("all")
        W, H = max(self.winfo_width(), 60), max(self.winfo_height(), 50)
        k = self.key
        cx, cy = W / 2, H / 2
        r = min(W, H) * 0.28
        txt = lambda x, y, t, **kw: self.create_text(x, y, text=t, font=kw.pop("font", T.font_exact(8)),   # noqa: E731
                                                       fill=kw.pop("fill", COL["text"]), **kw)
        if k == "t":                                              # 電漿往下打 + 時鐘
            sub = H * 0.78
            self.create_rectangle(4, sub, W - 4, H - 4, fill=COL["sio2"], outline=COL["sio2_line"])
            for i in range(7):
                x = W * (0.1 + 0.13 * i)
                self.create_line(x, H * 0.12, x - 4, sub - 4, fill="#ec4899" if i % 2 else "#3b82f6", arrow="last",
                                 arrowshape=(4, 5, 2))
            ox, oy, rr = W * 0.78, H * 0.36, r * 0.75
            self.create_oval(ox - rr, oy - rr, ox + rr, oy + rr, fill="white", outline=COL["text"], width=2)
            self.create_line(ox, oy, ox, oy - rr * 0.75, width=2, fill=COL["text"])
            self.create_line(ox, oy, ox + rr * 0.55, oy, width=2, fill=COL["hi"])
            txt(ox, oy + rr + 8, "t 秒", font=T.font(8, "bold"))
        elif k in ("r_sio2_ref", "r_resist_ref"):                 # 以前的紀錄
            x0, y0, x1, y1 = W * 0.2, H * 0.12, W * 0.8, H * 0.88
            self.create_rectangle(x0, y0, x1, y1, fill="#fffbeb", outline="#b45309", width=2)
            self.create_line(x0 + 6, y0, x0 + 6, y1, fill="#b45309")
            for i in range(4):
                y = y0 + (y1 - y0) * (0.35 + 0.15 * i)
                self.create_line(x0 + 12, y, x1 - 8, y, fill="#d6d3d1")
            txt((x0 + x1) / 2, y0 + (y1 - y0) * 0.18, "以前同配方", font=T.font(7, "bold"), fill="#92400e")
            txt((x0 + x1) / 2 + 3, y0 + (y1 - y0) * 0.58, self.sym or ("r_SiO2" if k == "r_sio2_ref" else "r_PMMA"),
                font=T.font(9, "bold"), fill=COL["hi"])
        elif k in ("marker_delta", "marker_after_own"):           # marker 高度變了
            base = H * 0.82
            self.create_rectangle(4, base, W - 4, H - 4, fill=COL["sio2"], outline=COL["sio2_line"])
            mx0, mx1 = W * 0.32, W * 0.68
            h0, h1 = H * 0.5, H * 0.38
            self.create_rectangle(mx0, base - h1, mx1, base, fill=COL["marker"], outline=COL["marker_line"])
            self.create_rectangle(mx0, base - h0, mx1, base - h1, outline=COL["marker_line"], dash=(3, 2))
            ax = mx1 + 10
            if k == "marker_delta":
                self.create_line(ax, base - h0, ax, base - h1, fill=COL["hi"], width=2, arrow="both", arrowshape=(4, 5, 2))
                txt(ax + 4, base - (h0 + h1) / 2, "Δ_m", anchor="w", font=T.font(8, "bold"), fill=COL["hi"])
                txt(mx0 - 4, base - h0, "蝕刻前", anchor="e", font=T.font(7), fill=T.MUTED)
            else:
                self.create_line(ax, base, ax, base - h1, fill=COL["hi"], width=2, arrow="both", arrowshape=(4, 5, 2))
                txt(ax + 4, base - h1 / 2, "T'_m", anchor="w", font=T.font(8, "bold"), fill=COL["hi"])
            txt((mx0 + mx1) / 2, base - h1 / 2, "marker", font=T.font(7), fill=COL["marker_line"])
        else:                                                     # 膜厚儀（sio2_before / sio2_after）
            top = H * (0.45 if k == "sio2_before" else 0.55)
            self.create_rectangle(4, top, W - 4, H - 4, fill=COL["sio2"], outline=COL["sio2_line"])
            txt(W * 0.25, (top + H) / 2, "SiO2", font=T.font(7), fill=COL["sio2_line"])
            self.create_line(W * 0.42, H * 0.08, W * 0.52, top, fill="#f59e0b", width=2, arrow="last", arrowshape=(5, 6, 2))
            self.create_line(W * 0.52, top, W * 0.62, H * 0.08, fill="#f59e0b", width=2, arrow="last", arrowshape=(5, 6, 2))
            self.create_line(W * 0.82, top, W * 0.82, H - 4, fill=COL["hi"], width=2, arrow="both", arrowshape=(4, 5, 2))
            txt(W * 0.82 - 4, (top + H) / 2, self.sym or "h", anchor="e", font=T.font(8, "bold"), fill=COL["hi"])
            txt(W * 0.52, H * 0.06, "膜厚儀", anchor="n", font=T.font(7), fill=T.MUTED)


def param_thumb(parent, card, kind="stack", height=None):
    """參數卡的小圖：有箭頭的量 → 只畫那一邊、只畫那一支箭頭；沒有箭頭的 → ParamIcon。"""
    h = height or T.px(92)
    ar = card.get("arrow")
    if ar is None:
        return ParamIcon(parent, card["key"], card["sym"], height=h)
    d = StackDiagram(parent, kind, height=h)
    d.configure(width=T.px(150))
    d.phases = (ar[0],)
    d.only = {ar}
    d.set_state(highlight={ar}, marker_resist="half")
    return d


class ParamCards(tk.Frame):
    """每個量一張卡：左邊小圖（只亮那一支箭頭），右邊「物理意義」「為什麼要它」和這一筆的數值。
    游標停在卡上 → on_hover(箭頭)；離開 → on_hover(None)。"""

    def __init__(self, parent, cards, kind="stack", values=None, on_hover=None):
        super().__init__(parent, bg=T.CARD)
        self.cards = list(cards or [])
        self.rows = []
        self.on_hover = on_hover
        values = values or {}
        self.columnconfigure(1, weight=1)
        for i, c in enumerate(self.cards):
            row = tk.Frame(self, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
            row.grid(row=i, column=0, columnspan=2, sticky="ew", pady=(0, 4))
            row.columnconfigure(1, weight=1)
            th = param_thumb(row, c, kind)
            th.grid(row=0, column=0, rowspan=3, sticky="nw", padx=(4, 8), pady=4)
            v = values.get(c["key"])
            head = f"{c['sym']}　{c['name']}" + ("　（選填）" if c["optional"] else "")
            head += f"　= {v}" if v else "　（還沒填）"
            fit_label(tk.Label(row, text=head, bg=T.CARD, fg=T.TEXT if v else T.MUTED, font=T.font(9, "bold"), anchor="w",
                               justify="left")).grid(row=0, column=1, sticky="ew", pady=(4, 0))
            fit_label(tk.Label(row, text="物理意義：" + c["meaning"], bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                               justify="left")).grid(row=1, column=1, sticky="ew")
            if c["why"]:
                fit_label(tk.Label(row, text="為什麼要它：" + c["why"], bg=T.CARD, fg=T.accent(KEY)["text"], font=T.font(9),
                                   anchor="w", justify="left")).grid(row=2, column=1, sticky="ew", pady=(0, 4))
            for w in (row,) + tuple(row.winfo_children()):
                w.bind("<Enter>", lambda e, a=c.get("arrow"): self._hover(a), add="+")
            row.bind("<Leave>", lambda e: self._hover(None), add="+")
            self.rows.append((row, th, c))

    def _hover(self, arrow):
        if self.on_hover is not None:
            self.on_hover(arrow)


class _Section(tk.Frame):
    """一個算法：標題列（點一下展開 / 收起）＋ 示意圖 ＋ 計算過程。"""

    def __init__(self, parent, block, kind, mat, marker_resist):
        super().__init__(parent, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        self.block, self.kind, self.mat, self.marker_resist = block, kind, mat, marker_resist
        self.open = False
        self.body = None
        head = tk.Frame(self, bg=T.SUBTLE, cursor="hand2")
        head.pack(fill="x")
        self.arrow = tk.Label(head, text="▸", bg=T.SUBTLE, fg=T.MUTED, font=T.font(10), width=2)
        self.arrow.pack(side="left")
        state = "★ 主要" if block.primary else ("✓" if block.agree else "⚠ 差太多" if block.agree is False else "")
        col = T.TEXT if block.ok else T.MUTED
        tf = tk.Frame(head, bg=T.SUBTLE)
        tf.pack(side="left", fill="x", expand=True, pady=4)
        fit_label(tk.Label(tf, text=f"{block.title}　［{block.category}］　{state}".rstrip(), bg=T.SUBTLE, fg=col,
                           font=T.font(10, "bold"), anchor="w", justify="left")).pack(fill="x")
        fit_label(tk.Label(tf, text=block.result_text(mat) + (f"　（d = {block.d:.2f} ± {block.sd:.2f} nm）" if block.ok else ""),
                           bg=T.SUBTLE, fg=T.WARNING if (block.agree is False or block.lower_bound) else col,
                           font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        for w in (head, self.arrow, tf) + tuple(tf.winfo_children()):
            w.bind("<Button-1>", lambda e: self.toggle())

    def toggle(self, to=None):
        self.open = (not self.open) if to is None else bool(to)
        self.arrow.configure(text="▾" if self.open else "▸")
        if self.open and self.body is None:
            self._build()
        if self.body is not None:
            (self.body.pack(fill="x", padx=8, pady=6) if self.open else self.body.pack_forget())

    def _build(self):
        b = self.block
        self.body = tk.Frame(self, bg=T.CARD)
        d = StackDiagram(self.body, self.kind, height=T.px(190))
        d.set_state(highlight=b.arrows, marker_resist=self.marker_resist)
        d.pack(fill="x")
        if b.key in MT.DERIVE:                                  # 實際樣品的算法：一步一步的動畫（式子怎麼來、代入數字）
            ab = ttk.Button(self.body, text="▶ 看這個算法怎麼算（動畫）", style=f"{KEY}.Small.TButton",
                            command=lambda: MethodAnimDialog(self, b.key, getattr(self, "st", None), self.mat,
                                                             self.marker_resist, autoplay=True))
            ab._tip_text = "按一下就自動播：每個量是什麼、為什麼要它 → 怎麼量 → 式子怎麼推出來 → 代入這筆的數字"
            ab.pack(anchor="w", pady=(4, 0))
            self.anim_btn = ab
        fit_label(tk.Label(self.body, text="紅色的箭頭 = 這個算法用到的量", bg=T.CARD, fg=T.FAINT, font=T.font(8),
                           anchor="w", justify="left")).pack(fill="x")
        if b.params:                                            # 每個量：小圖 + 物理意義 + 為什麼要它
            tk.Label(self.body, text="每個量是什麼、為什麼要它（游標停在卡片上，上面的圖只亮那一個）", bg=T.CARD,
                     fg=T.accent(KEY)["text"], font=T.font(9, "bold"), anchor="w").pack(fill="x", pady=(6, 2))
            st = getattr(self, "st", None)
            vals = {c["key"]: MT.card_value(c, st) for c in b.params}

            def hover(ar, d=d, b=b):
                d.set_state(highlight={ar} if ar else b.arrows)
            self.cards = ParamCards(self.body, b.params, self.kind, vals, on_hover=hover)
            self.cards.pack(fill="x")
        body = "\n".join(b.text(self.mat, expanded=True).split("\n")[1:])
        txt = tk.Text(self.body, height=min(max(body.count("\n") + 1, 3), 26), font=(T.MONO_FAMILY, 9), bg=T.TEXT_BG,
                      fg=T.TEXT, bd=0, wrap="word", highlightthickness=1, highlightbackground=T.BORDER, padx=6, pady=4)
        txt.insert("1.0", body)
        txt.configure(state="disabled")
        txt.pack(fill="x", pady=(4, 0))
        self.text = txt


class MethodsView(tk.Frame):
    """變數總表、總表、吃穿提示、每個算法一塊。show(inp, res) 重畫。"""

    def __init__(self, parent):
        super().__init__(parent, bg=T.CARD)
        bar = WrapRow(self, bg=T.CARD, padx=4)
        bar.pack(fill="x", pady=(0, 4))
        bar.add(ttk.Button(bar, text="全部展開", style=f"{KEY}.Small.TButton", command=lambda: self.expand_all(True)),
                padx=0)
        bar.add(ttk.Button(bar, text="全部收起", style=f"{KEY}.Small.TButton", command=lambda: self.expand_all(False)))
        bar.add(ttk.Button(bar, text="複製全部", style=f"{KEY}.Small.TButton", command=self.copy_all))
        self.sf = ScrollFrame(self, bg=T.CARD)
        self.sf.pack(fill="both", expand=True)
        self.sections = []
        self.full_text = ""

    def expand_all(self, on):
        for s in self.sections:
            s.toggle(on)

    def copy_all(self):
        self.clipboard_clear()
        self.clipboard_append(self.full_text)
        return self.full_text

    def _title(self, text):
        tk.Label(self.sf.body, text=text, bg=T.CARD, fg=T.accent(KEY)["text"], font=T.font(11, "bold"), anchor="w").pack(
            fill="x", pady=(10, 2))

    def show(self, inp, res):
        body = self.sf.body
        for w in body.winfo_children():
            w.destroy()
        self.sections = []
        st = getattr(res, "stack", None) if res is not None else None
        if st is None:
            fit_label(tk.Label(body, text="還不能算：先把右邊的欄位填好。", bg=T.CARD, fg=T.MUTED, font=T.font(10),
                               anchor="w", justify="left")).pack(fill="x", pady=8)
            self.full_text = ""
            return
        kind = "stack" if getattr(inp, "sample_kind", "test") == "stack" else "test"
        mat = inp.material or "hBN"
        mr = getattr(inp, "marker_resist", "half") if kind == "stack" else "none"
        self.full_text = (f"{mat}　t = {res.t_total:g} s　主要：{st.primary.title if st.primary else '—'}\n"
                          + st.text(mat, expanded=True, params=True))
        # ---- v0.63 結果卡：先看答案（蝕刻率、有沒有蝕穿 / 吃穿多少、選擇比），再往下看怎麼算的
        if getattr(res, "r_mat", None) is not None:
            from .etch_result_card import ResultCard
            self._title("答案")
            self.card = ResultCard(body, T.accent(KEY)["text"])
            self.card.pack(fill="x", pady=(0, 4))
            self.card.show(res, mat)
            from ..etching.model import process_lines
            self.full_text = "\n".join(ln for ln, _t in process_lines(res, mat)) + "\n\n" + self.full_text
        # ---- 變數總表（圖 + 表）
        self._title("① 變數：每個量是從哪裡量到哪裡")
        d = StackDiagram(body, kind, height=T.px(230))
        filled = [k for k in MT.STACK_KEYS + ["mat_before", "mat_step", "mat_out", "sio2_step"]
                  if str(getattr(inp, k, "") or "").strip()]
        d.set_state(filled=filled, marker_resist=mr)
        d.pack(fill="x")
        self.overview = d
        if kind == "stack":
            g = tk.Frame(body, bg=T.CARD)
            g.pack(fill="x", pady=(4, 0))
            g.columnconfigure(2, weight=1)
            for r, key in enumerate(MT.STACK_KEYS):
                sym, name, how, _ = MT.FIELDS[key]
                m = st.measures.get(key)
                val = "—（沒填）" if m is None else m.text() + " nm"
                fg = T.MUTED if m is None else T.TEXT
                tk.Label(g, text=sym, bg=T.CARD, fg=fg, font=T.font(9, "bold"), anchor="w").grid(row=r, column=0, sticky="nw",
                                                                                               padx=(0, 8))
                tk.Label(g, text=val, bg=T.CARD, fg=fg, font=T.font(9), anchor="w").grid(row=r, column=1, sticky="nw",
                                                                                        padx=(0, 8))
                fit_label(tk.Label(g, text=how, bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left")).grid(
                    row=r, column=2, sticky="ew")
        # ---- 總表
        self._title("② 總表：每個算法的結果")
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x")
        g.columnconfigure(0, weight=1)
        for r, (title, result, state) in enumerate(st.summary_rows(mat)):
            warn = "⚠" in state
            fit_label(tk.Label(g, text=title.replace("　", " "), bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                               justify="left")).grid(row=2 * r, column=0, sticky="ew")
            fit_label(tk.Label(g, text=f"　{result}　{state}".rstrip(), bg=T.CARD,
                               fg=T.WARNING if warn else (T.accent(KEY)["text"] if state == "主要" else T.MUTED),
                               font=T.font(9, "bold" if state == "主要" else "normal"), anchor="w", justify="left")).grid(
                row=2 * r + 1, column=0, sticky="ew")
        for w in st.warnings:
            fit_label(tk.Label(body, text="⚠ " + w, bg=T.CARD, fg=T.WARNING, font=T.font(9), anchor="w",
                               justify="left")).pack(fill="x", pady=(4, 0))
        # ---- 吃穿
        if st.timing:
            self._title("③ 吃穿與剩餘時間")
            for s in st.timing:
                fit_label(tk.Label(body, text="• " + s, bg=T.CARD, fg=T.WARNING if "已經吃穿" in s else T.TEXT,
                                   font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        if st.checks:
            self._title("④ 檢查")
            for ok, s in st.checks:
                fit_label(tk.Label(body, text=("✓ " if ok else "⚠ ") + s, bg=T.CARD, fg=T.MUTED if ok else T.WARNING,
                                   font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        # ---- 每個算法
        self._title("⑤ 每個算法（點一下展開示意圖和計算過程）")
        for b in st.blocks:
            s = _Section(body, b, kind, mat, mr)
            s.st = st
            s.pack(fill="x", pady=2)
            self.sections.append(s)
        if st.primary is not None:
            next(s for s in self.sections if s.block is st.primary).toggle(True)     # 主要的先展開


class MethodsDialog(tk.Toplevel):
    def __init__(self, parent, inp, res, title=""):
        super().__init__(parent)
        self.title("計算過程（每個算法）" + (f"　{title}" if title else ""))
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(parent.winfo_toplevel())
        fit_window(self, T.px(760), T.px(820), T.px_min(460), T.px_min(420))
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        from .dialog_head import DialogHead
        DialogHead(self, "◫ 計算過程", KEY, sub=title or "每個算法怎麼算").pack(fill="x", pady=(0, T.px(8)))
        self.view = MethodsView(self)
        self.view.pack(fill="both", expand=True)
        self.view.show(inp, res)
        self.bind("<Escape>", lambda e: self.destroy())


class MethodAnimDialog(tk.Toplevel):
    """「▶ 這個算法怎麼算」：按一下就自動播（autoplay）。先一個一個介紹要量的量（圖上只亮那一支箭頭：物理意義、為什麼要它），
    再播推導（蝕刻前怎麼掃 → 蝕刻 → 蝕刻後怎麼掃 → 前後對照、式子怎麼來），最後代入你填的數字。
    可以暫停、上一步 / 下一步；取消勾「先介紹每個量」就直接從推導開始。"""

    STEP_MS = 1800                        # 一步最少停多久（1×）
    SPEEDS = ("0.75×", "1×", "1.5×", "2×")
    intro_default = True                  # 「先介紹每個量」：這次開著的選擇（整個程式共用）
    speed_default = "1×"                  # 播放速度：這次選的（整個程式共用）

    def __init__(self, parent, key, st=None, mat="hBN", marker_resist="half", on_choose=None, autoplay=False):
        super().__init__(parent)
        self.st, self.mat, self.marker_resist, self.on_choose = st, mat, marker_resist, on_choose
        self.key = key if key in MT.DERIVE else "R1b"
        self._build_shell()
        top = self._top
        tk.Label(top, text="算法", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold")).pack(side="left")
        self.sel = tk.StringVar(value=MT.PRIMARY[self.key])
        cb = ttk.Combobox(top, textvariable=self.sel, values=[MT.PRIMARY[k] for k in MT.AUTO_ORDER], state="readonly",
                          width=30)
        cb.pack(side="left", padx=(6, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self.set_method(
            next(k for k in MT.AUTO_ORDER if MT.PRIMARY[k] == self.sel.get())))
        self.use_btn = ttk.Button(top, text="✓ 用這個算法", style=f"{KEY}.Small.TButton", command=self._use)
        self.use_btn._tip_text = "回到精靈，把這個算法設成主要算法（右邊只顯示它要的欄位）"
        if on_choose is not None:
            self.use_btn.pack(side="right")
        host = self._host
        self.anim = StackAnim(host)
        self.diagram = StackDiagram(host, "stack")
        self.icon = ParamIcon(host, height=T.px(180))
        self.set_method(self.key)
        if autoplay:
            self.play()                                       # 一鍵：打開就開始播（第一步先停一下再往下）

    # ------------------------------------------------------------------ 共用的版面
    def _build_shell(self):
        self._tip_scope = "MethodAnimDialog"
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(self.master.winfo_toplevel())
        fit_window(self, T.px(860), T.px(740), T.px_min(560), T.px_min(520))
        self.i = 0
        self._job = None
        self._anim = None
        self.playing = False
        self.finished = False
        a = T.accent(KEY)
        self._top = tk.Frame(self, bg=T.CARD)
        self._top.pack(fill="x")
        row2 = WrapRow(self, bg=T.CARD, padx=0)                 # 窄的時候換行（勾選和「第幾步」不會擠在一起被切掉）
        row2.pack(fill="x", pady=(4, 0))
        self.intro = tk.BooleanVar(value=MethodAnimDialog.intro_default)
        self.intro_cb = ttk.Checkbutton(row2, text="先介紹每個量（物理意義、為什麼要它）", variable=self.intro,
                                        style=f"{KEY}.TCheckbutton", command=self._intro_changed)
        row2.add(self.intro_cb, padx=0)
        self.phase_lab = tk.Label(row2, text="", bg=T.CARD, fg=a["text"], font=T.font(9, "bold"))
        row2.add(self.phase_lab, side="right")
        self.step_lab = self.phase_lab                          # 「第幾步」寫在同一行（下面的按鈕列在最小視窗放不下）
        bf = tk.Frame(self, bg=T.CARD)                          # 先排：視窗矮的時候縮的是圖
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        self.prev_btn = ttk.Button(bf, text="◀ 上一步", style=f"{KEY}.Small.TButton", command=lambda: self.go(self.i - 1))
        self.prev_btn.pack(side="left")
        self.play_btn = ttk.Button(bf, text="▶ 自動播放", style=f"{KEY}.Small.TButton", command=self.toggle_play)
        self.play_btn.pack(side="left", padx=4)
        self.next_btn = ttk.Button(bf, text="下一步 ▶", style=f"{KEY}.Small.TButton", command=lambda: self.go(self.i + 1))
        self.next_btn.pack(side="left")
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.close).pack(side="right")
        self.speed = tk.StringVar(value=MethodAnimDialog.speed_default)
        sp = ttk.Combobox(bf, textvariable=self.speed, values=self.SPEEDS, state="readonly", width=5)
        sp.pack(side="right", padx=(0, 8))
        sp.bind("<<ComboboxSelected>>", lambda e: self._speed_changed())
        sp._tip_text = "播放速度：快一點選 1.5× 或 2×，第一次看可以選 0.75×"
        self.speed_cb = sp
        tk.Label(bf, text="速度", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="right", padx=(8, 2))
        self.formula = tk.Text(self, height=6, font=(T.MONO_FAMILY, 10), bg=T.TEXT_BG, fg=T.TEXT, bd=0, wrap="word",
                               highlightthickness=1, highlightbackground=T.BORDER, padx=8, pady=6)
        self.formula.tag_configure("now", foreground=a["text"], font=(T.MONO_FAMILY, 10, "bold"))
        self.formula.tag_configure("num", foreground="#1d4ed8")
        self.formula.pack(side="bottom", fill="x", pady=(6, 0))
        self.caption = tk.Label(self, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(10), anchor="w", justify="left",
                                padx=10, pady=8, wraplength=max(T.px(860) - 50, 200))
        self.caption.pack(side="bottom", fill="x", pady=(6, 0))
        # 說明的字數每一步都不一樣：跟著視窗寬度換行（綁在視窗上，不綁在 label 自己身上，才不會越排越窄）
        self.bind("<Configure>", lambda e: e.widget is self and self._wrap_caption(e.width), add="+")
        self._host = tk.Frame(self, bg=T.CARD)
        self._host.pack(fill="both", expand=True, pady=(6, 0))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self.bind("<Right>", lambda e: self.go(self.i + 1))
        self.bind("<Left>", lambda e: self.go(self.i - 1))

    def _wrap_caption(self, width=None):
        """說明換行的寬度 = 視窗寬度 − 邊界。還沒顯示時（Mac 不一定會再送 <Configure>）用 geometry 設定的寬度。"""
        w = width or self.winfo_width()
        if not w or w <= 1:
            try:
                w = int(str(self.geometry()).split("x")[0])
            except (ValueError, tk.TclError):
                w = T.px(860)
        set_if_changed(self.caption, wraplength=max(int(w) - 50, 200))

    def _intro_changed(self):
        MethodAnimDialog.intro_default = bool(self.intro.get())
        was = self.playing
        self.stop()
        self.go(0)
        if was:
            self.play()

    # ------------------------------------------------------------------ 腳本
    def cards(self):
        b = self.st.block(self.key) if self.st is not None else None
        if b is not None and b.params:
            return b.params
        return MT.param_cards(self.key, delta=bool(self.st is not None and (self.st.values or {}).get("dm")))

    def card_value(self, c):
        return MT.card_value(c, self.st)

    def intro_steps(self):
        if not self.intro.get():
            return []
        cards = self.cards()
        out = []
        for n, c in enumerate(cards):
            v = self.card_value(c)
            out.append(dict(view="param", card=c, hi=[c["arrow"]] if c.get("arrow") else [], intro=True,
                            caption=f"要量的第 {n + 1} / {len(cards)} 個：{c['sym']}　{c['name']}"
                                    + ("（選填）" if c["optional"] else "")
                                    + f"\n• 物理意義：{c['meaning']}" + (f"\n• 為什麼要它：{c['why']}" if c["why"] else ""),
                            formula=f"{c['sym']} = {v or '（還沒填）'}"))
        return out

    def steps(self):
        out = self.intro_steps()
        der = list(MT.DERIVE[self.key])
        out += der
        b = self.st.block(self.key) if self.st is not None else None
        if b is not None and b.ok:
            nums = list(b.steps)
            cap = f"代入你填的數字：{b.result_text(self.mat)}（d = {b.d:.2f} ± {b.sd:.2f} nm）"
        elif b is not None:
            nums = ["還缺：" + "、".join(b.missing)]
            cap = "代入你的數字：這個算法還缺資料（填好右邊的格子就會算出來）"
        else:
            nums = []
            cap = "代入你的數字：在精靈裡填好格子就會算出來"
        out.append(dict(view="compare", hi=der[-1]["hi"], caption=cap, formula="", nums=nums))
        return out

    def set_method(self, key):
        self.stop()
        self.key = key
        self.sel.set(MT.PRIMARY[key])
        self.title(f"這個算法怎麼算：{MT.PRIMARY[key]}")
        self.go(0)

    def _use(self):
        if self.on_choose is not None:
            self.on_choose(self.key)
        self.close()

    # ------------------------------------------------------------------ 播
    def _cancel_anim(self):
        if self._anim is not None:
            try:
                self.after_cancel(self._anim)
            except tk.TclError:
                pass
            self._anim = None

    def _show(self, s):
        """把這一步畫出來（實際樣品：參數 → 示意圖 / 小圖；推導 → 卡通動畫或前後對照）。"""
        hi = s["hi"]
        view = s["view"]
        only = set(MT.method_arrows(self.key)) | set(hi)
        for w in (self.anim, self.diagram, self.icon):
            w.pack_forget()
        if view == "param" and not hi:
            self.icon.set_param(s["card"]["key"], s["card"]["sym"])
            self.icon.pack(fill="both", expand=True)
        elif view in ("compare", "param"):
            self.diagram.pack(fill="both", expand=True)
            self.diagram.only = only
            self.diagram.set_state(highlight=hi, marker_resist=self.marker_resist)
            self.diagram.show_res = (self.key == "R4" and view == "compare") or ("after", "H_res") in set(hi)
            self.diagram.redraw_soon()
        else:
            self.anim.pack(fill="both", expand=True)
            self.anim.only = only
            stage = {"before": 1, "etch": 2, "after": 3}[view]
            self.anim.set_state(stage=stage, tau=0.0 if stage == 2 else 1.0, tip=0.0 if stage != 2 else None,
                                highlight=hi, marker_resist=self.marker_resist)
            self._tick(stage, 0.0)

    def go(self, i):
        steps = self.steps()
        i = max(0, min(i, len(steps) - 1))
        self.i = i
        s = steps[i]
        self._cancel_anim()
        self._show(s)
        n_intro = sum(1 for x in steps if x.get("intro"))
        self.phase_lab.configure(text=(f"① 要量的量 {i + 1} / {n_intro}" if s.get("intro")
                                       else "③ 代入你的數字" if i == len(steps) - 1
                                       else f"② 推導 {i - n_intro + 1} / {len(steps) - n_intro - 1}")
                                 + f"　（第 {i + 1} / {len(steps)} 步）")
        self.caption.configure(text=f"{i + 1}. {s['caption']}")
        self._wrap_caption()
        self.formula.configure(state="normal")
        self.formula.delete("1.0", "end")
        for k, st in enumerate(steps[:i + 1]):
            if st.get("formula"):
                self.formula.insert("end", st["formula"] + "\n", "now" if k == i else "")
            for line in st.get("nums", []):
                self.formula.insert("end", line + "\n", "num")
        self.formula.see("end")
        self.formula.configure(state="disabled")
        self.prev_btn.state(["disabled"] if i == 0 else ["!disabled"])
        self.next_btn.state(["disabled"] if i == len(steps) - 1 else ["!disabled"])
        return s

    def factor(self):
        """播放速度的倍數（1× = 1.0）。"""
        try:
            return max(0.25, float(str(self.speed.get()).rstrip("×")))
        except (ValueError, AttributeError, tk.TclError):
            return 1.0

    def _speed_changed(self):
        MethodAnimDialog.speed_default = self.speed.get()
        if self.playing:                                         # 播放中改速度：這一步重新計時
            if self._job is not None:
                try:
                    self.after_cancel(self._job)
                except tk.TclError:
                    pass
            self._job = self.after(self.step_ms(self.steps()[self.i]), self._auto)

    def _frame_step(self):
        """卡通動畫每一格前進多少：1× 約 1.2 秒播完，跟著速度變快變慢。"""
        return min(1.0, self.factor() / 36.0)

    def _tick(self, stage, v):
        if not self.winfo_exists():
            return
        v = min(v + self._frame_step(), 1.0)
        self.anim.set_state(**({"tau": v} if stage == 2 else {"tip": v}))
        self._anim = self.after(33, lambda: self._tick(stage, v)) if v < 1.0 else None

    def step_ms(self, s):
        """這一步停多久（1×）：字多的停久一點（約每秒 20 個字，最少 1.8 秒、最多 7 秒），再除以播放速度。"""
        n = len(s.get("caption", "")) + 8 * len(s.get("nums", []))
        return int(min(7000, max(self.STEP_MS, 900 + 50 * n)) / self.factor())

    def play(self):
        """一鍵播：從現在這一步（播完了就從頭）自動播到最後。"""
        if self.playing or not self.winfo_exists():
            return
        if self.finished or self.i >= len(self.steps()) - 1:
            self.go(0)
        self.finished = False
        self.playing = True
        self.play_btn.configure(text="‖ 暫停")
        self._job = self.after(self.step_ms(self.steps()[self.i]), self._auto)

    def toggle_play(self):
        if self.playing:
            self.stop()
        else:
            self.play()

    def _auto(self):
        self._job = None
        if not self.playing or not self.winfo_exists():
            return
        steps = self.steps()
        if self.i >= len(steps) - 1:
            self.stop(done=True)
            return
        s = self.go(self.i + 1)
        if self.i >= len(steps) - 1:                            # 最後一步：停下來讓你看數字
            self.stop(done=True)
            return
        self._job = self.after(self.step_ms(s), self._auto)

    def stop(self, done=False):
        self.playing = False
        self.finished = bool(done)
        j = getattr(self, "_job", None)
        if j is not None:
            try:
                self.after_cancel(j)
            except tk.TclError:
                pass
            self._job = None
        try:
            self.play_btn.configure(text="↻ 再播一次" if done else "▶ 自動播放")
        except (tk.TclError, AttributeError):
            pass

    def close(self):
        self.stop()
        self._cancel_anim()
        self.destroy()


class TestMethodAnimDialog(MethodAnimDialog):
    """測試片（去光阻後量）：選的 SiO2 量法 + 材料量法。先介紹每個要量的量，再播蝕刻深度怎麼推出來，最後代入你的數字。"""

    BEFORE = {"mat_before", "marker_before"}             # 蝕刻前（① 準備樣品）就畫得出來的箭頭；其他的在 ⑦ 量測

    def __init__(self, parent, sio2_method, mat_method, vals=None, explain=None, warn="", measures=None, autoplay=False):
        self.sm, self.mm = sio2_method, mat_method
        self.vals = dict(vals or {})
        self.explain = list(explain or [])
        self.warn = warn
        self.measures = dict(measures or {})
        self.on_choose = None
        self.st = None
        self.key = None
        tk.Toplevel.__init__(self, parent)
        self._build_shell()
        self.title(f"這個量法怎麼算：SiO2「{MODEL.SIO2_METHODS.get(sio2_method, '')}」＋ 材料「{MODEL.MAT_METHODS.get(mat_method, '')}」")
        fit_label(tk.Label(self._top, text=f"SiO2：{MODEL.SIO2_METHODS.get(sio2_method, '—')}　｜　"
                                           f"材料：{MODEL.MAT_METHODS.get(mat_method, '—')}",
                           bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w", justify="left")).pack(
            side="left", fill="x", expand=True)
        from .etch_schematic import Schematic
        self.sch = Schematic(self._host)
        self.sch.pack(fill="both", expand=True)
        self.sch.set_values(self.vals)
        self.icon = ParamIcon(self._host, height=T.px(180))
        self._set_only()
        self.go(0)
        if autoplay:
            self.play()                                       # 一鍵：打開就開始播（第一步先停一下再往下）

    def _set_only(self):
        self.sch.only = {k for s in self.steps() for k in s["hi"]} | {"mat_before"}

    def _intro_changed(self):
        self._set_only()
        super()._intro_changed()

    def cards(self):
        return MT.param_cards_test(self.sm, self.mm)

    def card_value(self, c):
        m = self.measures.get(c["key"])
        if m is not None:
            return m.text() + " nm"
        if c["key"] == "t" and self.vals.get("t") and not self.vals.get("_demo"):
            return f"{float(self.vals['t']):g} s"
        return None

    def intro_steps(self):
        out = []
        for s in super().intro_steps():
            k = s["card"]["key"]
            s = dict(s, stage=4 if k == "t" else 0 if k in self.BEFORE else 6, hi=[] if k == "t" else [k])
            out.append(s)
        return out

    def steps(self):
        sio2 = [] if self.mm == "inside" and self.sm == "none" else list(MT.DERIVE_TEST_SIO2.get(self.sm, []))
        der = sio2 + list(MT.DERIVE_TEST_MAT.get(self.mm, []))
        nums = self.explain or [self.warn or "在精靈裡填好格子就會算出來"]
        last = dict(stage=6, hi=der[-1]["hi"] if der else [], caption="代入你填的數字（和精靈下面的算式一樣），蝕刻率 = 深度 ÷ 時間。",
                    formula="r = d / t", nums=nums)
        return self.intro_steps() + der + [last]

    def _show(self, s):
        k = s.get("card", {}).get("key")
        if s.get("intro") and k not in (None, "t") and k not in self._schematic_keys():
            self.sch.pack_forget()                               # Schematic 上沒有這個量（膜厚儀、marker 自己的厚度）：小圖
            self.icon.set_param(k, s["card"]["sym"])
            self.icon.pack(fill="both", expand=True)
            return
        self.icon.pack_forget()
        self.sch.pack(fill="both", expand=True)
        self.sch.highlight = set(s["hi"])
        if s["stage"] == 4:
            self.sch.set_stage(4, 0.0)
            self._etch(0.0)
        else:
            self.sch.set_stage(s["stage"])

    @staticmethod
    def _schematic_keys():
        """Schematic 畫得出箭頭的量。"""
        return {"mat_before", "mat_step", "mat_out", "sio2_step", "marker_before", "marker_out", "sio2_before",
                "sio2_after", "marker_after_own"}

    def _etch(self, v):
        if not self.winfo_exists():
            return
        t = float(self.vals.get("t", 30.0) or 30.0)
        v = min(v + self._frame_step(), 1.0)
        self.sch.set_stage(4, v * t)
        self._anim = self.after(33, lambda: self._etch(v)) if v < 1.0 else None
