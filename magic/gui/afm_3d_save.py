"""3D 視窗的畫面 → 存圖小視窗（v0.33）：選視角、Z 放大、背景、要畫的東西、標題、大小，預覽和存出來一樣。

預覽：在主執行緒用小的大小畫（取樣少、字跟著縮小，所以看起來就是存出來的樣子縮小）。
存檔：大圖（例如 1800 × 1080、期刊 600 dpi）在背景畫（render3d 只用 numpy + PIL），標題用 matplotlib 加（中文字、PDF 也可以）。
v0.34：「存幾張」：這一張 / 一組三張分開存（斜看、正上方、側面，檔名加 _斜看…）/ 一組排成一張比較圖
（左邊大的斜看，右邊上下是正上方、側面，每格左上角寫是哪個視角）。
v0.35：比較圖可以自己選每一格的視角（多了斜看另一邊、低角度、現在的視角），版面三格或 2 × 2 四格；
分開存也照這些視角（三格存 3 張、四格存 4 張）。記在 AFM 頁的設定（v3d_grid）。
"""
from __future__ import annotations

import os
import tkinter as tk

import numpy as np

from ..afm import render3d as R

KEY = "AFM"
VIEWS = {"斜看": (-55.0, 32.0), "正上方": (0.0, 90.0), "側面 x": (0.0, 2.0), "側面 y": (-90.0, 2.0),
         "斜看（另一邊）": (125.0, 32.0), "斜看（低角度）": (-55.0, 15.0)}
NOW = "現在的視角"
SLOT_CHOICES = [NOW] + list(VIEWS)
LAYOUTS = {"3": "三格（左邊大的）", "4": "2 × 2 四格"}
DEFAULT_SLOTS = ["斜看", "正上方", "側面 x", "側面 y"]
DARK = (16, 17, 20)
SET3 = ("斜看", "正上方", "側面 x")


def grid_boxes(W, Hc, layout="3"):
    """比較圖的格子（pixel，從標題下面算起）→ [(x, y, w, h)]。
    layout "3"：左邊大的、右邊上下兩格；"4"：2 × 2。"""
    h1 = Hc // 2
    if layout == "4":
        w1 = W // 2
        return [(0, 0, w1, h1), (w1, 0, W - w1, h1), (0, h1, w1, Hc - h1), (w1, h1, W - w1, Hc - h1)]
    lw = int(round(W * 0.62))
    rw = W - lw
    return [(0, 0, lw, Hc), (lw, 0, rw, h1), (lw, h1, rw, Hc - h1)]


def slot_file(name):
    """視角名 → 檔名用的字（拿掉空白、括號）。"""
    return "".join(ch for ch in name if ch not in " （）()")


def compose_grid(panels, size_in, dpi, title, bg, fp, fmt, layout="3"):
    """[(視角名, PIL 圖)] 排成比較圖（grid_boxes 的位置）+ 標題 → fp。"""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    w_in, h_in = size_in
    W, H = int(w_in * dpi + 1e-6), int(h_in * dpi + 1e-6)
    title_px = title_height(H) if title else 0
    face = tuple(c / 255 for c in bg)
    ink = "#ebebeb" if sum(bg) < 300 else "#28282f"
    fig = Figure(figsize=(w_in, h_in), facecolor=face)
    FigureCanvasAgg(fig)
    for (label, img), (x, y, w, h) in zip(panels, grid_boxes(W, H - title_px, layout)):
        ax = fig.add_axes([x / W, 1 - (title_px + y + h) / H, w / W, h / H])
        ax.imshow(np.asarray(img), interpolation="nearest", aspect="auto")
        ax.set_axis_off()
        ax.text(0.02, 0.97, label, transform=ax.transAxes, ha="left", va="top", color=ink,
                fontsize=max(4.0, h * 0.045 / dpi * 72))
    if title:
        fig.text(0.5, 1 - title_px / 2 / H, title, ha="center", va="center", color=ink,
                 fontsize=title_px * 0.5 / dpi * 72)
    fig.savefig(fp, dpi=dpi, facecolor=face, format=fmt)
    return fp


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
    remember = ("view", "zs", "bg", "over", "count")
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
            ("存幾張", "count", [("one", "這一張"), ("set3", "一組分開存（下面選的視角，一個一個檔）"),
                              ("grid", "一組排成一張比較圖")], "one"),
        ]
        g = self.page.st.get("v3d_grid") if isinstance(self.page.st.get("v3d_grid"), dict) else {}
        self.layout = g.get("layout") if g.get("layout") in LAYOUTS else "3"
        sl = [x for x in (g.get("slots") or []) if x in SLOT_CHOICES]
        self.slots = (sl + DEFAULT_SLOTS[len(sl):])[:4]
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

    # ---- 比較圖的版面、每一格的視角（v0.35）
    def views(self):
        """這一組要的視角名（三格 3 個、四格 4 個）。"""
        return self.slots[:4 if self.layout == "4" else 3]

    def set_grid(self, layout=None, slots=None):
        if layout in LAYOUTS:
            self.layout = layout
        if slots is not None:
            sl = [x for x in slots if x in SLOT_CHOICES]
            self.slots = (sl + DEFAULT_SLOTS[len(sl):])[:4]
        self.page.st["v3d_grid"] = {"layout": self.layout, "slots": list(self.slots)}

    def build_extra(self, dlg, parent, accent):
        """存圖小視窗裡的「比較圖的視角」：版面、每一格的視角（選一組時用）。"""
        from tkinter import ttk

        from . import theme as T
        from .widgets import WrapRow, fit_label
        dlg._sec(parent, "比較圖的視角", accent)
        lr = WrapRow(parent, bg=T.CARD, padx=4)
        lr.pack(fill="x")
        lr.add(tk.Label(lr, text="版面", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.layout_var = tk.StringVar(value=LAYOUTS[self.layout])
        cb = lr.add(ttk.Combobox(lr, textvariable=self.layout_var, values=list(LAYOUTS.values()), state="readonly",
                                 width=14))
        self.slot_vars, self.slot_cbs = [], []

        def changed(_=None):
            inv = {v: k for k, v in LAYOUTS.items()}
            self.set_grid(inv.get(self.layout_var.get(), "3"), [v.get() for v in self.slot_vars])
            for k, c in enumerate(self.slot_cbs):
                c.state(["!disabled"] if k < len(self.views()) else ["disabled"])
            dlg.refresh_soon(50)
        cb.bind("<<ComboboxSelected>>", changed)
        self._grid_changed = changed
        for k in range(4):
            r = WrapRow(parent, bg=T.CARD, padx=4)
            r.pack(fill="x", pady=(1, 0))
            r.add(tk.Label(r, text=f"第 {k + 1} 格", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
            v = tk.StringVar(value=self.slots[k])
            c = r.add(ttk.Combobox(r, textvariable=v, values=SLOT_CHOICES, state="readonly", width=14))
            c.bind("<<ComboboxSelected>>", changed)
            self.slot_vars.append(v)
            self.slot_cbs.append(c)
        for k, c in enumerate(self.slot_cbs):
            c.state(["!disabled"] if k < len(self.views()) else ["disabled"])
        fit_label(tk.Label(parent, text="「存幾張」選一組時用：比較圖排成這個版面；分開存 = 每個視角一個檔（檔名加視角）",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left", wraplength=T.px(280)),
                  6).pack(fill="x")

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
        if o.get("view") == NOW:
            o = dict(o, view="now")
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

    def _panels(self, o, W, Hc, cap):
        """一組的視角，各自畫成比較圖那一格的大小 → ([(名, 圖)], 背景色)。"""
        sc = self.w3.scene
        out, bg = [], None
        for name, (x, y, w, h) in zip(self.views(), grid_boxes(W, Hc, self.layout)):
            p = self.params(dict(o, view=name), w, h)
            bg = p["bg"]
            out.append((name, R.render(sc, w, h, n=int(min(max(sc.H, sc.W), max(64, cap * max(w, h)))), **p)["img"]))
        return out, bg

    def render(self, o, fp, fit):
        from .save_fig import SAMPLE_SIZES, _px
        size = SAMPLE_SIZES[self._size]
        dpi = fit(*size)
        size_in, w, h, title = self._sizes(dpi)
        sc = self.w3.scene
        if title:
            from ..core import plotstyle
            plotstyle.apply()                     # 標題的中文字型
        if o.get("count", "one") == "one":
            p = self.params(o, w, h)
            img = R.render(sc, w, h, n=int(min(max(sc.H, sc.W), max(64, 0.9 * max(w, h)))), **p)["img"]
            compose(img, size_in, dpi, title, p["bg"], fp, "png")
        else:                                     # 一組：預覽都畫成比較圖（分開存時看得到三張長什麼樣子）
            W = int(size_in[0] * dpi + 1e-6)
            panels, bg = self._panels(o, W, h, 0.9)
            compose_grid(panels, size_in, dpi, title, bg, fp, "png", self.layout)
        return dpi, self.save_dpi(), _px(*size, self.save_dpi())

    def set3_paths(self, path):
        """一組分開存的檔名：原本的檔名加 _斜看、_正上方、_側面x…（照選的視角；有同名的就加 _2）。"""
        from .save_fig import unique_path
        folder, fn = os.path.split(path)
        stem, ext = os.path.splitext(fn)
        return [unique_path(folder, f"{stem}_{slot_file(name)}", ext.lstrip(".") or "png") for name in self.views()]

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
        count = o.get("count", "one")
        p = self.params(o, w, h)
        sc = self.w3.scene
        n = int(min(max(sc.H, sc.W), max(200, 0.9 * max(w, h))))
        fmt = {"jpg": "jpeg"}.get(os.path.splitext(path)[1].lstrip(".").lower(), None) or \
            os.path.splitext(path)[1].lstrip(".").lower() or "png"
        W = int(size_in[0] * dpi + 1e-6)
        paths = self.set3_paths(path) if count == "set3" else [path]
        layout = self.layout
        if count == "set3":                       # 分開存：每張都是整張的大小
            per = [(name, self.params(dict(o, view=name), w, h)) for name in self.views()]
        elif count == "grid":
            per = [(name, self.params(dict(o, view=name), bw, bh))
                   for name, (bx, by, bw, bh) in zip(self.views(), grid_boxes(W, h, layout))]
        if title:
            from ..core import plotstyle
            plotstyle.apply()                     # 標題的中文字型（rcParams 在主執行緒設好）
        job = {"path": paths[0], "paths": paths, "done": False, "error": None}
        self.jobs.append(job)
        app = self.page.app
        app.status(f"存 3D 圖中…（{len(paths) if count == 'set3' else 1} 張、{w} × {h}，在背景畫）", "info")

        def work():
            try:
                if count == "one":
                    img = R.render(sc, w, h, n=n, **p)["img"]
                    compose(img, size_in, dpi, title, p["bg"], path, fmt)
                elif count == "set3":
                    for fp, (name, pp) in zip(paths, per):
                        img = R.render(sc, w, h, n=n, **pp)["img"]
                        compose(img, size_in, dpi, f"{title}　{name}" if title else "", pp["bg"], fp, fmt)
                else:
                    panels = []
                    for (name, pp), (bx, by, bw, bh) in zip(per, grid_boxes(W, h, layout)):
                        nn = int(min(max(sc.H, sc.W), max(200, 0.9 * max(bw, bh))))
                        panels.append((name, R.render(sc, bw, bh, n=nn, **pp)["img"]))
                    compose_grid(panels, size_in, dpi, title, p["bg"], path, fmt, layout)
            except Exception as e:                        # noqa: BLE001
                job["error"] = e

            def done():
                job["done"] = True
                if job["error"] is None:
                    app.status(f"已存 3D 圖（{len(paths)} 張）：{paths[0]}" if len(paths) > 1 else f"已存 3D 圖：{path}",
                               "ok", open_path=paths[0])
                else:
                    app.status(f"存不了 3D 圖：{job['error']}", "error")
                if on_done:
                    on_done(None if job["error"] else paths[0])
            app.post(("call", done))
        app.submit(work)
        return paths[0]

