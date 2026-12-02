"""AFM 頁的其他工具視窗：PSD / 自相關、3D 檢視、論文用圖（期刊尺寸＋比例尺）、整批粗糙度。

計算在 magic/afm/extras.py；大的計算（整批）在背景做，結果用 app.post 回主執行緒。
"""
from __future__ import annotations

import csv
import os
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..afm import extras as X
from . import theme as T
from .widgets import fit_label, fit_window

CMAPS = ["afmhot", "gray", "cividis", "viridis", "magma", "copper"]
KEY = "AFM"


def _need(page):
    if page.z is None or page.img is None:
        page.app.status("先選一個 AFM 檔", "warn")
        return False
    return True


class _FigWindow(tk.Toplevel):
    """放一張 matplotlib 圖的小視窗（工具列、可以存圖）。"""

    def __init__(self, page, title, w=760, h=520):
        super().__init__(page.app.root)
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        from matplotlib.figure import Figure
        self.page = page
        self.title(title)
        self.configure(bg=T.CARD, padx=10, pady=8)
        self.transient(page.app.root)
        fit_window(self, T.px(w), T.px(h), T.px_min(420), T.px_min(320))
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        self.note = fit_label(tk.Label(bf, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
        self.note.pack(side="left", fill="x", expand=True)
        self.fig = Figure(figsize=(6, 4), layout="constrained")
        self.canvas = FigureCanvasTkAgg(self.fig, self)
        tb = NavigationToolbar2Tk(self.canvas, self, pack_toolbar=False)
        tb.pack(side="bottom", fill="x")
        self.canvas.get_tk_widget().pack(fill="both", expand=True)


class PsdWindow(_FigWindow):
    def __init__(self, page):
        super().__init__(page, f"PSD / 自相關：{os.path.basename(page.img.path)}")
        z, img = page.z, page.img
        k, p = X.psd_1d(z, img.dx)
        lag, ac, corr = X.acf_1d(z, img.dx)
        a1 = self.fig.add_subplot(1, 2, 1)
        a2 = self.fig.add_subplot(1, 2, 2)
        a1.loglog(k, p, color="#b45309", lw=1)
        a1.set_xlabel("空間頻率 (1/µm)")
        a1.set_ylabel(f"PSD ({img.unit}²·µm)")
        a1.set_title("1D 功率譜密度（每一行平均）", fontsize=9)
        m = lag <= lag[-1] / 2
        a2.plot(lag[m], ac[m], color="#2563eb", lw=1.2)
        a2.axhline(1 / np.e, color="#9ca3af", ls=":", lw=0.8)
        if np.isfinite(corr):
            a2.axvline(corr, color="#e4572e", ls="--", lw=1)
        a2.set_xlabel("位移 (µm)")
        a2.set_ylabel("自相關（正規化）")
        a2.set_title("自相關（虛線 = 相關長度）", fontsize=9)
        self.result = dict(corr_um=corr, k=k, p=p)
        self.note.configure(text=f"相關長度（降到 1/e）≈ {corr:.3g} µm；用的是校正後的影像（快掃方向）。"
                                 "PSD 的斜率可以看表面是不是自我相似（碎形），峰代表有週期性的結構。")
        self.canvas.draw_idle()


class View3D(_FigWindow):
    MAXPX = 100                     # 100×100 個面：旋轉一次 ~0.1 s（舊電腦模式 64×64）

    def __init__(self, page):
        super().__init__(page, f"3D：{os.path.basename(page.img.path)}", 720, 620)
        top = tk.Frame(self, bg=T.CARD)
        top.pack(side="top", fill="x", before=self.canvas.get_tk_widget())
        tk.Label(top, text="Z 放大", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.zvar = tk.StringVar(value="自動")
        cb = ttk.Combobox(top, textvariable=self.zvar, values=["自動", "1", "5", "20", "100"], state="readonly", width=6)
        cb.pack(side="left", padx=(4, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self.draw())
        if getattr(page.app, "low_power", False):
            self.MAXPX = 64
        self.draw()
        self.note.configure(text=f"拖曳可以旋轉、滾輪縮放；為了順暢，最多畫 {self.MAXPX}×{self.MAXPX} 點"
                                 "（看形狀用，量數值請回主畫面）。")

    def draw(self):
        page = self.page
        z, img = page.z, page.img
        sy = max(1, int(np.ceil(z.shape[0] / self.MAXPX)))
        sx = max(1, int(np.ceil(z.shape[1] / self.MAXPX)))
        zz = z[::sy, ::sx]
        x = np.linspace(0, img.xreal, zz.shape[1])
        y = np.linspace(0, img.yreal, zz.shape[0])
        Xg, Yg = np.meshgrid(x, y)
        self.fig.clear()
        ax = self.fig.add_subplot(projection="3d")
        lo, hi = np.percentile(zz, [1, 99.5])
        ax.plot_surface(Xg, Yg, np.clip(zz, lo, hi), cmap=page.st.get("cmap", "afmhot"), linewidth=0,
                        antialiased=False, rcount=zz.shape[0], ccount=zz.shape[1])
        span_xy = max(img.xreal, img.yreal) * 1000.0 if img.unit == "nm" else max(img.xreal, img.yreal)
        zr = (hi - lo) or 1.0
        f = self.zvar.get()
        scale = (0.25 * span_xy / zr) if f == "自動" else float(f)
        ax.set_box_aspect((img.xreal, img.yreal, max(zr * scale / (span_xy / max(img.xreal, img.yreal)), 1e-3)))
        ax.set_xlabel("x (µm)")
        ax.set_ylabel("y (µm)")
        ax.set_zlabel(f"z ({img.unit})")
        ax.invert_yaxis()
        self.canvas.draw_idle()


def paper_figure(page, width_mm=89.0):
    """論文用圖：只有影像 + 色條 + 內嵌比例尺，期刊單欄寬、字 7 pt。回傳 Figure（還沒存）。"""
    from matplotlib.figure import Figure
    img, z = page.img, page.z
    ratio = img.yreal / img.xreal if img.xreal else 1.0
    w_in = width_mm / 25.4
    fig = Figure(figsize=(w_in, w_in * min(1.2, ratio) * 0.86 + 0.15), dpi=100)
    ax = fig.add_axes([0.02, 0.04, 0.78, 0.92])
    cax = fig.add_axes([0.84, 0.12, 0.035, 0.76])
    lo, hi = np.percentile(z, [1, 99.5])
    im = ax.imshow(z, cmap=page.st.get("cmap", "afmhot"), origin="upper", extent=(0, img.xreal, img.yreal, 0),
                   vmin=lo, vmax=hi, interpolation="nearest")
    ax.set_axis_off()
    bar = _nice_len(img.xreal * 0.25)
    x0, y0 = img.xreal * 0.05, img.yreal * 0.93
    ax.plot([x0, x0 + bar], [y0, y0], color="white", lw=2.2, solid_capstyle="butt")
    ax.text(x0 + bar / 2, y0 - img.yreal * 0.025, f"{bar:g} µm", color="white", ha="center", va="bottom", fontsize=7)
    cb = fig.colorbar(im, cax=cax)
    cb.set_label(f"高度 ({img.unit})", fontsize=7)
    cb.ax.tick_params(labelsize=6)
    return fig


def _nice_len(v):
    if v <= 0:
        return 1.0
    e = 10 ** np.floor(np.log10(v))
    for m in (5, 2, 1):
        if m * e <= v:
            return float(m * e)
    return float(e)


def export_paper(page, folder=None, on_done=None):
    """存論文用圖（600 dpi PNG ＋ PDF）。畫圖、存檔在背景做（600 dpi 的大圖在舊電腦要好幾百毫秒）；
    回傳要存的 PNG 路徑，存好後 on_done(路徑或 None) 在主執行緒呼叫。"""
    if not _need(page):
        return None
    folder = folder or page._out_dir()
    base = os.path.join(folder, page._base() + "_論文")
    fig = paper_figure(page)                        # 只建圖（快）；轉成點陣、寫檔在背景
    app = page.app

    def work():
        err = None
        try:
            os.makedirs(folder, exist_ok=True)
            fig.savefig(base + ".png", dpi=600)
            fig.savefig(base + ".pdf")
        except Exception as e:                      # 資料夾不能寫、檔案被開著…
            err = e

        def done():
            if err is None:
                app.status(f"已存論文用圖（單欄 89 mm、字 7 pt、600 dpi；也存了 PDF）：{base}.png", "ok", open_path=folder)
            else:
                app.status(f"存不了論文用圖：{err}", "error")
            if on_done:
                on_done(None if err else base + ".png")
        app.post(("call", done))
    app.submit(work)
    app.status("存論文用圖（600 dpi）…", "info")
    return base + ".png"


def run_batch(page, on_done=None):
    """同一組校正套到資料夾裡每個檔案：Sa、Sq、Sz 總表 + 每個檔案的縮圖（背景做）。"""
    if not page.files:
        page.app.status("先選 AFM 資料夾（裡面要有好幾個檔案）", "warn")
        return None
    paths = [f["path"] for f in page.files]
    params = page.current_params()
    params["three"] = None                         # 三點校正是這一張的位置：整批不用
    out = os.path.join(page._out_dir(), "整批_" + __import__("time").strftime("%Y%m%d_%H%M%S"))
    app = page.app

    def prog(k, n):
        app.post(("call", lambda: app.status(f"AFM 整批：{k} / {n}", "info")))

    def work():
        os.makedirs(out, exist_ok=True)
        recs = X.batch_roughness(paths, params, prog)
        from matplotlib.figure import Figure
        for r in recs:
            if "z" not in r:
                continue
            fig = Figure(figsize=(3, 3), dpi=100)
            ax = fig.add_axes([0, 0, 1, 1])
            lo, hi = np.percentile(r["z"], [1, 99.5])
            ax.imshow(r["z"], cmap=page.st.get("cmap", "afmhot"), extent=r["ext"], vmin=lo, vmax=hi)
            ax.set_axis_off()
            fig.savefig(os.path.join(out, os.path.splitext(os.path.basename(r["檔案"]))[0] + ".png"), dpi=100)
        cols = ["檔案", "通道", "大小", "Sa", "Sq", "Sz", "單位", "校正", "錯誤"]
        with open(os.path.join(out, "summary.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in recs:
                w.writerow({k: (os.path.basename(r[k]) if k == "檔案" else r.get(k, "")) for k in cols})
        n_ok = sum(1 for r in recs if "Sq" in r and r["Sq"] is not None)

        def done():
            app.status(f"AFM 整批完成：{n_ok} / {len(recs)} 個檔案（summary.csv、縮圖）：{out}", "ok", open_path=out)
            if on_done:
                on_done(recs, out)
        app.post(("call", done))
    app.submit(work)
    app.status(f"AFM 整批：{len(paths)} 個檔案，用目前的校正參數（在背景做）…", "info")
    return out
