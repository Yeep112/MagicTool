"""3D 視窗的畫面 → 存圖小視窗（v0.33）：選視角、Z 放大、背景、要畫的東西、標題、大小，預覽和存出來一樣。

預覽：在主執行緒用小的大小畫（取樣少、字跟著縮小，所以看起來就是存出來的樣子縮小）。
存檔：大圖（例如 1800 × 1080、期刊 600 dpi）在背景畫（render3d 只用 numpy + PIL），標題用 matplotlib 加（中文字、PDF 也可以）。
"""
from __future__ import annotations

import os
import tkinter as tk

import numpy as np

from ..afm import render3d as R

KEY = "AFM"
VIEWS = {"斜看": (-55.0, 32.0), "正上方": (0.0, 90.0), "側面 x": (0.0, 2.0), "側面 y": (-90.0, 2.0)}
DARK = (16, 17, 20)


def font_for(h_px):
    """字的大小跟著圖的高度（預覽小、字就小：看起來和存出來一樣）。"""
    return max(4, int(round(0.022 * h_px)))


def compose(img, size_in, dpi, title, bg, fp, fmt):
    """3D 的 PIL 圖 + 標題 → fp（matplotlib：中文字、PDF 都可以）。圖剛好佔標題以下的地方，pixel 對齊。"""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    w_in, h_in = size_in
    H = int(h_in * dpi + 1e-6)
    title_px = title_height(H) if title else 0
    face = tuple(c / 255 for c in bg)
    fig = Figure(figsize=(w_in, h_in), facecolor=face)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1 - title_px / H])
    ax.imshow(np.asarray(img), interpolation="nearest", aspect="auto")
    ax.set_axis_off()
    if title:
        ink = "#ebebeb" if sum(bg) < 300 else "#28282f"
        fig.text(0.5, 1 - title_px / 2 / H, title, ha="center", va="center", color=ink,
                 fontsize=title_px * 0.5 / dpi * 72)
    fig.savefig(fp, dpi=dpi, facecolor=face, format=fmt)
    return fp


def title_height(H):
    return max(8, int(round(0.08 * H)))


class View3DProvider:
    """Height3D 的畫面。"""
    formats = ("png", "jpg", "pdf")
    remember = ("view", "zs", "bg", "over")
    remember_title = True
    has_title = True
    has_views = False

    def __init__(self, w3):
        from .save_fig import SAMPLE_SIZES
        self.w3 = w3
        self.page = w3.page
        self.key = KEY
        self.mem_key = "AFM 3D 畫面"
        self.panels = []
        zs = w3.zs_var.get()
        self.groups = [
            ("視角", "view", [("now", "現在的視角（和視窗一樣，含縮放、平移）")] + [(k, k) for k in VIEWS], "now"),
            ("Z 放大", "zs", [("now", f"和視窗一樣（{zs}）"), ("自動", "自動"), ("1", "1（真實比例）"), ("5", "5 倍"),
                            ("20", "20 倍")], "now"),
            ("背景", "bg", [("now", "和視窗一樣"), ("white", "白底"), ("black", "黑底")], "now"),
            ("畫上去的", "over", [("all", "線、框、平面、點、軸都畫"), ("axes", "只有軸和比例尺"), ("none", "只有表面")], "all"),
        ]
        self.sizes = list(SAMPLE_SIZES)
        vs = self.page.st.get("v3d_save_size")
        self.size_default = vs if vs in SAMPLE_SIZES else self.sizes[0]
        self._size = self.size_default
        base = os.path.splitext(os.path.basename(self.page.img.path))[0]
        self.title_on = False
        self.title_default = f"{base} 3D"
        self._title = (False, self.title_default)
        self.fmt_default = "png"
        self.jobs = []                            # 背景存的大圖：{"path", "done", "error"}

    def ready(self):
        try:
            return bool(self.w3.winfo_exists()) and self.w3.res is not None
        except tk.TclError:
            return False

    def set_title(self, show, text):
        self._title = (bool(show), text)

    def shown_title(self, show, text):
        return text.strip() if show else ""

    def set_size(self, mode):
        self._size = mode
        self.page.st["v3d_save_size"] = mode
        return 50

    def save_dpi(self):
        from .save_fig import SAMPLE_MM
        base = int(self.page.app.settings.get("dpi", 200))
        return max(600, base) if self._size in SAMPLE_MM else max(200, base)

    def size_text(self, mode):
        from .save_fig import SAMPLE_MM, SAMPLE_SIZES
        mm = SAMPLE_MM.get(mode)
        if mm:
            return f"期刊尺寸：{mm[0]:g} × {mm[1]:g} mm、{max(600, int(self.page.app.settings.get('dpi', 200)))} dpi（大圖在背景畫）"
        w, h = SAMPLE_SIZES[mode]
        return f"{w:g} × {h:g} 英寸、{max(200, int(self.page.app.settings.get('dpi', 200)))} dpi（大圖在背景畫）"

    def mm(self, mode):
        from .save_fig import SAMPLE_MM
        return SAMPLE_MM.get(mode)

    def params(self, o, w_px, h_px):
        """畫這張要的 render3d 參數（Tk 的值在主執行緒讀好）。"""
        w3 = self.w3
        p = dict(w3._params())
        cw, ch = w3._size()
        if o.get("view", "now") != "now":
            p["az"], p["el"] = VIEWS[o["view"]]
            p["zoom"], p["pan"] = 1.0, (0.0, 0.0)
        else:
            s = w_px / max(cw, 1)
            p["pan"] = (p["pan"][0] * s, p["pan"][1] * s)
        zs = o.get("zs", "now")
        if zs != "now":
            p["zscale"] = "auto" if zs == "自動" else float(zs)
        bg = o.get("bg", "now")
        if bg == "white":
            p["bg"] = (255, 255, 255)
        elif bg == "black":
            p["bg"] = DARK
        over = o.get("over", "all")
        if over in ("axes", "none"):
            p.update(plane=None, marks=[], line=None, box=None, excl=[], plines=[])
        if over == "none":
            p["axes"] = False
        p["font_px"] = font_for(h_px)
        return p

    def _sizes(self, dpi):
        from .save_fig import SAMPLE_SIZES
        w_in, h_in = SAMPLE_SIZES[self._size]
        W, H = int(w_in * dpi + 1e-6), int(h_in * dpi + 1e-6)
        show, text = self._title
        title = text.strip() if show else ""
        return (w_in, h_in), W, H - (title_height(H) if title else 0), title

    def render(self, o, fp, fit):
        from .save_fig import SAMPLE_SIZES, _px
        size = SAMPLE_SIZES[self._size]
        dpi = fit(*size)
        size_in, w, h, title = self._sizes(dpi)
        p = self.params(o, w, h)
        sc = self.w3.scene
        if title:
            from ..core import plotstyle
            plotstyle.apply()                     # 標題的中文字型
        img = R.render(sc, w, h, n=int(min(max(sc.H, sc.W), max(64, 0.9 * max(w, h)))), **p)["img"]
        compose(img, size_in, dpi, title, p["bg"], fp, "png")
        return dpi, self.save_dpi(), _px(*size, self.save_dpi())

    def default_name(self, o):
        return f"{os.path.splitext(os.path.basename(self.page.img.path))[0]}_3D"

    def out_dir(self):
        return self.page._out_dir()

    def save(self, o, path, on_done=None):
        """大圖在背景畫、存；回傳要存的路徑（做完 on_done(路徑或 None) 在主執行緒呼叫）。"""
        if not self.ready():
            self.page.app.status("3D 視窗關掉了：存不了", "warn")
            return None
        dpi = self.save_dpi()
        size_in, w, h, title = self._sizes(dpi)
        p = self.params(o, w, h)
        sc = self.w3.scene
        n = int(min(max(sc.H, sc.W), max(200, 0.9 * max(w, h))))
        fmt = {"jpg": "jpeg"}.get(os.path.splitext(path)[1].lstrip(".").lower(), None) or \
            os.path.splitext(path)[1].lstrip(".").lower() or "png"
        if title:
            from ..core import plotstyle
            plotstyle.apply()                     # 標題的中文字型（rcParams 在主執行緒設好）
        job = {"path": path, "done": False, "error": None}
        self.jobs.append(job)
        app = self.page.app
        app.status(f"存 3D 圖中…（{w} × {h} 在背景畫）", "info")

        def work():
            try:
                img = R.render(sc, w, h, n=n, **p)["img"]
                compose(img, size_in, dpi, title, p["bg"], path, fmt)
            except Exception as e:                        # noqa: BLE001
                job["error"] = e

            def done():
                job["done"] = True
                if job["error"] is None:
                    app.status(f"已存 3D 圖：{path}", "ok", open_path=path)
                else:
                    app.status(f"存不了 3D 圖：{job['error']}", "error")
                if on_done:
                    on_done(None if job["error"] else path)
            app.post(("call", done))
        app.submit(work)
        return path

