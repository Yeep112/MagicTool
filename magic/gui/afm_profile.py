"""3D 視窗的剖面圖（v0.32）：放大成獨立視窗、用「存圖」小視窗存出來（報告、簡報用）。

  ‧ ProfileWindow：大大的剖面圖，跟著 3D 視窗的剖面線、平行線、量測（點、段）一起更新；
    在大圖上也可以點兩點 = 高度差、拖一段 = 平均（兩段 = 台階），量得比小圖準。
  ‧ ProfileProvider：給 save_fig.PreviewSaveDialog 用：內容（剖面 + 量測 / 只有剖面）、好幾條時（每一條都畫 / 只畫量測用的那條）、
    標題、大小（簡報 / 期刊）、格式；預覽 = 存出來的樣子。
  ‧ draw_profile：兩個都用同一個畫法（matplotlib，在主執行緒）。
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk

import numpy as np

from . import theme as T
from .widgets import WrapRow, fit_label, fit_window

KEY = "AFM"
EACH_COLORS = ["#93c5fd", "#86efac", "#fcd34d", "#c4b5fd", "#fda4af", "#67e8f9", "#bef264", "#fdba74", "#d8b4fe"]
SPAN_COLORS = ("#2563eb", "#dc2626")


def draw_profile(ax, data, what="full", lines="all", fs=9):
    """把 3D 視窗的剖面（Height3D.profile_data()）畫在 ax 上。
    what = "full"（剖面 + 量測的段、點、台階）/ "plain"（只有剖面）；lines = "all"（平行線每一條都畫，淡的）/ "main"。"""
    d, h, hs = data["d"], data["h"], data["hs"]
    unit = data["unit"]
    if lines == "all" and len(hs) > 1:
        for k, hk in enumerate(hs):
            if data["how"] == "each" and k == data["main"]:
                continue
            ax.plot(d, hk, color=EACH_COLORS[k % len(EACH_COLORS)] if data["how"] == "each" else "#cbd5e1",
                    lw=0.9 if data["how"] == "each" else 0.7, zorder=2)
    ax.plot(d, h, color="#db2777", lw=1.6, zorder=3)
    pm = data.get("pm") if what == "full" else None
    if pm:
        for k, st in enumerate(pm.get("spans") or []):
            c = SPAN_COLORS[k % 2]
            ax.axvspan(st["x0"], st["x1"], color=c, alpha=0.13, lw=0, zorder=1)
            ax.hlines(st["mean"], st["x0"], st["x1"], colors=c, lw=1.8, zorder=4)
        sp = pm.get("spans") or []
        if len(sp) == 2 and pm.get("step") is not None:          # 台階：兩段平均的差，箭頭畫在兩段中間
            a, b = sorted(sp, key=lambda s: s["x0"])
            xm = (a["x1"] + b["x0"]) / 2 if a["x1"] < b["x0"] else (a["x0"] + b["x1"]) / 2
            y0, y1 = sp[0]["mean"], sp[1]["mean"]
            ax.annotate("", xy=(xm, y1), xytext=(xm, y0), arrowprops=dict(arrowstyle="<->", color="#111827", lw=0.9),
                        zorder=5)
            ax.text(xm, (y0 + y1) / 2, f"  {abs(pm['step']):.2f} {unit}", fontsize=fs, va="center", zorder=5)
        for k, (x, y) in enumerate(pm.get("pts") or []):
            ax.plot([x], [y], "o", ms=5, color="#7c3aed", mec="white", zorder=6)
            ax.annotate(f"P{k + 1}", (x, y), xytext=(3, 4), textcoords="offset points", fontsize=fs - 1, color="#7c3aed")
    ax.set_xlim(0, max(float(d[-1]), 1e-6))
    allh = np.concatenate(hs) if (lines == "all" and len(hs) > 1) else np.asarray(h)
    lo, hi = float(np.min(allh)), float(np.max(allh))
    pad = 0.08 * (hi - lo) + 1e-6
    ax.set_ylim(lo - pad, hi + pad)
    ax.set_xlabel("距離 (µm)", fontsize=fs)
    ax.set_ylabel(f"高度 ({unit})", fontsize=fs)
    ax.tick_params(labelsize=fs - 1)
    ax.grid(True, alpha=0.25, lw=0.6)


# ============================================================================================ 大視窗
class ProfileWindow(tk.Toplevel):
    def __init__(self, win3d):
        page = win3d.page
        super().__init__(page.app.root)
        self.w3, self.app = win3d, page.app
        self.title(f"剖面圖：{os.path.basename(page.img.path)}")
        self.configure(bg=T.CARD)
        self.transient(page.app.root)
        fit_window(self, T.px(900), T.px(560), T.px_min(520), T.px_min(380))
        self._job = None
        self._drag = None
        self.draws = 0
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", padx=10, pady=(4, 8))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        br.add(ttk.Button(br, text="⇩ 存圖…", style=f"{KEY}.Accent.TButton", command=self.save_fig))
        br.add(ttk.Button(br, text="▯ 存剖面 CSV…", style=f"{KEY}.Small.TButton", command=lambda: self.w3.save_profile()))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy))
        self.info = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left"), 10)
        self.info.pack(side="top", fill="x", padx=12, pady=(8, 2))
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        self.fig = Figure(figsize=(8, 4.5), dpi=100, layout="constrained")
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        cw = self.canvas.get_tk_widget()
        cw.configure(cursor="crosshair")
        cw.pack(fill="both", expand=True, padx=10)
        self.canvas.mpl_connect("button_press_event", self._press)
        self.canvas.mpl_connect("motion_notify_event", self._move)
        self.canvas.mpl_connect("button_release_event", self._release)
        self.redraw()

    def redraw_soon(self, ms=60):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        try:
            self._job = self.after(ms, self.redraw)
        except tk.TclError:
            self._job = None

    def redraw(self):
        self._job = None
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        data = self.w3.profile_data() if self.w3.winfo_exists() else None
        self.ax.clear()
        if data is None:
            self.ax.text(0.5, 0.5, "3D 視窗還沒有剖面線（⟷ 剖面線 或 ⟂ 垂直邊緣）", ha="center", va="center",
                         transform=self.ax.transAxes, fontsize=10, color="#6b7280")
            self.ax.set_axis_off()
            self.info.configure(text="")
        else:
            self.ax.set_axis_on()
            draw_profile(self.ax, data, "full", "all", fs=10)
            hint = "在圖上點兩點 = 高度差；拖一段 = 那段的平均（拖兩段 = 台階高度）"
            pm = self.w3.pm_lab.cget("text") if self.w3.pm else ""
            self.info.configure(text=(pm + "\n" if pm else "") + hint)
        self.canvas.draw_idle()
        self.draws += 1

    # ---- 在大圖上量（和 3D 視窗的小圖一樣：點 = 點、拖 = 段）
    def _x(self, e):
        return float(e.xdata) if (e.inaxes is self.ax and e.xdata is not None) else None

    def _press(self, e):
        if self.w3.prof is None or e.button != 1 or self._x(e) is None:
            return
        self._drag = {"x0": self._x(e), "px": e.x, "x1": self._x(e), "art": None}

    def _move(self, e):
        g = self._drag
        if g is None or self._x(e) is None:
            return
        g["x1"] = self._x(e)
        if abs(e.x - g["px"]) >= 4:
            if g["art"] is not None:
                g["art"].remove()
            g["art"] = self.ax.axvspan(min(g["x0"], g["x1"]), max(g["x0"], g["x1"]), color="#fde68a", alpha=0.6, lw=0)
            self.canvas.draw_idle()

    def _release(self, e):
        g, self._drag = self._drag, None
        if g is None:
            return
        if g["art"] is not None:
            g["art"].remove()
        x1 = self._x(e) if self._x(e) is not None else g["x1"]
        if abs(e.x - g["px"]) < 4:
            self.w3.add_point(g["x0"])
        else:
            self.w3.add_span(g["x0"], x1)
        self.redraw()

    def save_fig(self):
        return self.w3.save_profile_fig()


# ============================================================================================ 存圖
class ProfileProvider:
    """3D 剖面圖 → 存圖小視窗。"""
    formats = ("png", "pdf", "svg")
    remember = ("what", "lines")
    remember_title = True
    has_title = True
    has_views = False

    def __init__(self, win3d):
        from .save_fig import SAMPLE_SIZES
        self.w3 = win3d
        self.page = win3d.page
        self.key = KEY
        self.mem_key = "AFM 3D 剖面"
        self.panels = []
        data = win3d.profile_data()
        self.groups = [("內容", "what", [("full", "剖面 + 量測（段、點、台階）"), ("plain", "只有剖面")], "full")]
        if data and len(data["hs"]) > 1:
            self.groups.append(("好幾條時", "lines", [("all", "每一條都畫（淡的）"), ("main", "只畫量測用的那條")], "all"))
        self.sizes = list(SAMPLE_SIZES)
        vs = self.page.st.get("prof_save_size")
        self.size_default = vs if vs in SAMPLE_SIZES else self.sizes[0]
        self._size = self.size_default
        self.title_on = False
        self.title_default = f"{os.path.splitext(os.path.basename(self.page.img.path))[0]} 剖面"
        self._title = (False, self.title_default)
        self.fmt_default = "png"

    def ready(self):
        try:
            return bool(self.w3.winfo_exists()) and self.w3.prof is not None
        except tk.TclError:
            return False

    def set_title(self, show, text):
        self._title = (bool(show), text)

    def shown_title(self, show, text):
        return text.strip() if show else ""

    def set_size(self, mode):
        self._size = mode
        self.page.st["prof_save_size"] = mode
        return 50

    def save_dpi(self):
        from .save_fig import SAMPLE_MM
        base = int(self.page.app.settings.get("dpi", 200))
        return max(600, base) if self._size in SAMPLE_MM else max(200, base)

    def size_text(self, mode):
        from .save_fig import SAMPLE_MM, SAMPLE_SIZES
        mm = SAMPLE_MM.get(mode)
        if mm:
            return f"期刊尺寸：{mm[0]:g} × {mm[1]:g} mm、{max(600, int(self.page.app.settings.get('dpi', 200)))} dpi、字 7 pt"
        w, h = SAMPLE_SIZES[mode]
        return f"{w:g} × {h:g} 英寸、{max(200, int(self.page.app.settings.get('dpi', 200)))} dpi（簡報、報告用）"

    def mm(self, mode):
        from .save_fig import SAMPLE_MM
        return SAMPLE_MM.get(mode)

    def figure(self, o):
        """→ (Figure, 英寸大小)；還沒有剖面時 None。"""
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from ..core import plotstyle
        from .save_fig import SAMPLE_MM, SAMPLE_SIZES
        data = self.w3.profile_data()
        if data is None:
            return None, None
        plotstyle.apply()
        size = SAMPLE_SIZES[self._size]
        fs = 7 if self._size in SAMPLE_MM else 11
        fig = Figure(figsize=size)
        FigureCanvasAgg(fig)
        ax = fig.add_subplot(111)
        draw_profile(ax, data, o.get("what", "full"), o.get("lines", "all"), fs=fs)
        show, text = self._title
        if show and text.strip():
            ax.set_title(text.strip(), fontsize=fs + 2)
        fig.tight_layout()
        return fig, size

    def render(self, o, fp, fit):
        from .save_fig import _px
        fig, size = self.figure(o)
        dpi = fit(*size)
        fig.savefig(fp, format="png", dpi=dpi, facecolor="white")
        return dpi, self.save_dpi(), _px(*size, self.save_dpi())

    def default_name(self, o):
        return f"{os.path.splitext(os.path.basename(self.page.img.path))[0]}_3D剖面"

    def out_dir(self):
        return self.page._out_dir()

    def save(self, o, path):
        if not self.ready():
            self.page.app.status("3D 視窗關掉了（或沒有剖面線）：存不了剖面圖", "warn")
            return None
        fig, _ = self.figure(o)
        fmt = os.path.splitext(path)[1].lstrip(".").lower() or "png"
        fig.savefig(path, dpi=self.save_dpi(), facecolor="white", format=fmt)
        self.page.app.status(f"已存剖面圖：{path}", "ok", open_path=path)
        return path
