"""AFM 3D 高度分析視窗（像 Gwyddion 的 3D 視窗，再加上高度分析）。

  ‧ 拖曳旋轉、Shift + 拖曳平移、滾輪縮放、雙擊回到初始；方向鍵也可以轉。斜看 / 正上方 / 側面 一鍵切換。
  ‧ Z 放大（自動 = 高低差畫成長邊的 25 %；1 = 真實比例）、色盤、光影、軸與 Z 比例尺、黑底。
  ‧ 高度平面：平面以下變藍；平面以上的面積、佔多少、平均高出多少、體積；「✧ 自動找台階」= 高度分兩群（基板 / flake），
    平面放在分界、寫出台階高度。
  ‧ 點表面讀 x / y / z；點兩點 = 高度差、距離。
  ‧ v0.29：⟷ 剖面線（右邊畫高度、存 CSV）、⬚ 框範圍（自動找台階只算框裡）。
  ‧ v0.30：剖面圖上點兩點 = 高度差、拖一段 = 平均（兩段 = 台階）；平行的好幾條剖面線（平均 / 中位數 / 各自畫）；
    框範圍可以改成「排除框起來的」（可以框好幾塊髒點）；剖面線送到 AFM 頁的 line profile（台階擬合、層數、寫入樣品）。
  ‧ v0.31：⟂ 垂直邊緣（點 flake 邊緣一下 → 垂直於邊緣的剖面 + 自動放兩段量台階）；線、框、段存成這個檔案的紀錄
    （AFM 頁的 page.v3d → 量測紀錄的「最後一次的設定」），下次打開同一個檔案放回去。
  ‧ v0.32：剖面圖「⤢ 放大」成獨立視窗（afm_profile.ProfileWindow，跟著更新、上面也能量）、「⇩ 存剖面圖…」用存圖小視窗存。
  ‧ v0.33：「⇩ 存圖…」用存圖小視窗（afm_3d_save.View3DProvider：視角、Z 放大、背景、要畫的東西、標題、大小）。
  ‧ 存圖（2 倍解析度 PNG）、存旋轉 GIF（簡報、組會用）。
畫圖在 magic/afm/render3d.py（numpy + PIL）：拖曳時畫快速版（主執行緒，一格幾十 ms），停下來再在背景畫完整的。
"""
from __future__ import annotations

import math
import os
import time
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..afm import render3d as R
from . import theme as T
from .widgets import Paned, ScrollFrame, WrapRow, fit_label, fit_window

KEY = "AFM"
CMAPS = ["afmhot", "gray", "cividis", "viridis", "magma", "copper"]
ZS = ["自動", "1", "2", "5", "10", "20", "50", "100", "500"]
VIEWS = {"斜看": (-55.0, 32.0), "正上方": (0.0, 90.0), "側面 x": (0.0, 2.0), "側面 y": (-90.0, 2.0)}
NLINES = ["1", "3", "5", "7", "9"]
COMBINE = {"平均": "mean", "中位數（避開髒點）": "median", "各自畫": "each"}
PM_HINT = "在上面的圖點兩點 = 高度差；拖一段 = 那段的平均（拖兩段 = 台階高度，比看兩端準）"
BOX_HINT = {"keep": "在表面上框一塊（避開髒點、刮痕）：自動找台階、平面以上的面積 / 體積只算框裡",
            "drop": "在表面上把髒點、刮痕框起來（可以框好幾塊）：自動找台階、面積 / 體積都不算框起來的"}


class Height3D(tk.Toplevel):
    def __init__(self, page):
        super().__init__(page.app.root)
        self.page, self.app = page, page.app
        img, z = page.img, page.z
        self.title(f"3D 高度：{os.path.basename(img.path)}")
        self.configure(bg=T.CARD)
        self.transient(page.app.root)
        fit_window(self, T.px(1120), T.px(740), T.px_min(660), T.px_min(480))
        self.scene = R.Scene(z, img.xreal, img.yreal, img.unit, cmap=page.st.get("cmap", "afmhot"))
        st = page.st.setdefault("v3d", {})
        self.az, self.el = float(st.get("az", -55.0)), float(st.get("el", 32.0))
        self.zoom, self.pan = 1.0, (0.0, 0.0)
        low = bool(getattr(page.app, "low_power", False))
        self.fast_n = 80 if low else 110
        self.full_cap = 360 if low else 900
        self.zs_var = tk.StringVar(value=st.get("z", "自動") if st.get("z", "自動") in ZS else "自動")
        self.cmap_var = tk.StringVar(value=page.st.get("cmap", "afmhot"))
        self.light_var = tk.BooleanVar(value=bool(st.get("light", True)))
        self.axes_var = tk.BooleanVar(value=bool(st.get("axes", True)))
        self.dark_var = tk.BooleanVar(value=bool(st.get("dark", False)))
        self.plane_var = tk.BooleanVar(value=False)
        self.step = R.auto_step(self.scene.z)
        h0 = self.step["h"] if np.isfinite(self.step["h"]) else (self.scene.lo + self.scene.hi) / 2
        self.h_var = tk.DoubleVar(value=float(h0))
        self.marks = []                       # [(列, 行)]
        self.line = None                      # 剖面線 ((列, 行), (列, 行))
        self.box = None                       # 框的範圍（自動找台階、平面統計只算這裡）
        self.excl = []                        # 排除的框（髒點、刮痕）：自動找台階、平面統計不算
        self.box_step = None
        self.box_mode = tk.StringVar(value=st.get("box_mode", "keep") if st.get("box_mode") in ("keep", "drop") else "keep")
        self.prof = None                      # (距離 µm, 高度)：量測用的那一條（平均 / 中位數 / 中間那條）
        self.profs = None                     # R.profiles 的結果（每一條）
        self.nl_var = tk.StringVar(value=str(st.get("nlines", "1")) if str(st.get("nlines", "1")) in NLINES else "1")
        self.sp_var = tk.IntVar(value=int(st.get("spacing", 3)))
        cb = st.get("combine", "平均")
        self.comb_var = tk.StringVar(value=cb if cb in COMBINE else "平均")
        self.pm_x = {"pts": [], "spans": []}  # 剖面圖上的量測（µm）：點兩點、拖的段
        self.pm = None                        # 量測的結果
        self._pdrag = None
        self._pm_art = []
        self._path = page.img.path
        self.cut_var = tk.DoubleVar(value=float(st.get("cut_um") or round(0.25 * min(img.xreal, img.yreal), 2)))
        self.restored = False
        self.tool_var = tk.StringVar(value="rotate")
        self._prof_t = 0.0
        self.res = None
        self.gen = 0
        self.frames = 0
        self.slowest = 0.0
        self.full_done = 0
        self._img_tk = None
        self._drag = None
        self._fast_job = None
        self._full_job = None
        self._last_fast = 0.0
        self._inflight = False
        self._again = False
        self._build()
        self.bind("<Destroy>", lambda e: self._on_destroy() if e.widget is self else None, add="+")
        self._restore()
        self.after(30, lambda: self.request(full=True))

    # ------------------------------------------------------------------ 版面
    def _build(self):
        a = T.accent(KEY)
        top = WrapRow(self, bg=T.CARD, padx=4)
        top.pack(fill="x", padx=10, pady=(8, 4))
        self.tool_rbs = {}
        for val, text in (("rotate", "↻ 旋轉"), ("line", "⟷ 剖面線"), ("edge", "⟂ 垂直邊緣"), ("box", "⬚ 框範圍")):
            self.tool_rbs[val] = top.add(ttk.Radiobutton(top, text=text, value=val, variable=self.tool_var,
                                                         style=f"{KEY}.TRadiobutton", command=self._tool_changed))
        self.view_btns = {}
        for name, icon in (("斜看", "↗"), ("正上方", "↓"), ("側面 x", "→"), ("側面 y", "↓")):
            self.view_btns[name] = top.add(ttk.Button(top, text=f"{icon} {name}", style=f"{KEY}.Small.TButton",
                                                      command=lambda n=name: self.set_view(n)))
        top.add(tk.Label(top, text="Z 放大", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.zs_cb = top.add(ttk.Combobox(top, textvariable=self.zs_var, values=ZS, state="readonly", width=6))
        self.zs_cb.bind("<<ComboboxSelected>>", lambda e: self.request(full=True))
        top.add(tk.Label(top, text="色盤", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.cmap_cb = top.add(ttk.Combobox(top, textvariable=self.cmap_var, values=CMAPS, state="readonly", width=8))
        self.cmap_cb.bind("<<ComboboxSelected>>", lambda e: self.request(full=True))
        for text, var in (("光影", self.light_var), ("軸、比例尺", self.axes_var), ("黑底", self.dark_var)):
            top.add(ttk.Checkbutton(top, text=text, variable=var, style=f"{KEY}.TCheckbutton",
                                    command=lambda: self.request(full=True)))
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", padx=10, pady=(4, 8))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        self.png_btn = br.add(ttk.Button(br, text="⇩ 存圖…", style=f"{KEY}.Small.TButton", command=self.save_view))
        self.gif_btn = br.add(ttk.Button(br, text="◩ 存旋轉 GIF…", style=f"{KEY}.Small.TButton", command=self.save_gif))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy))
        self.info = fit_label(tk.Label(bot, text="拖曳旋轉、Shift + 拖曳平移、滾輪縮放、雙擊回到初始；點表面讀高度（點兩點 = 高度差）",
                                       bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 8)
        self.info.pack(side="left", fill="x", expand=True)
        pw = Paned(self, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=10)
        left = tk.Frame(pw, bg=T.BORDER, padx=1, pady=1)
        self.cv = tk.Canvas(left, bg="#ffffff", highlightthickness=0, cursor="fleur", width=T.px(420), height=T.px(300))
        self.cv.pack(fill="both", expand=True)
        right = ScrollFrame(pw, bg=T.CARD)
        pw.add_pane(left, stretch=True, minsize=T.px(320))
        pw.add_pane(right, stretch=False, size=T.px(290), minsize=T.px(230))
        self.panel = right
        b = right.body
        self._sec(b, "高度平面", a)
        ttk.Checkbutton(b, text="顯示高度平面（平面以下變藍）", variable=self.plane_var, style=f"{KEY}.TCheckbutton",
                        command=self._plane_changed).pack(anchor="w")
        lo, hi = self.scene.lo, self.scene.hi
        self.h_scale = ttk.Scale(b, from_=lo, to=hi, variable=self.h_var, command=lambda v: self._plane_moved())
        self.h_scale.pack(fill="x", pady=(4, 0))
        hr = WrapRow(b, bg=T.CARD, padx=4)
        hr.pack(fill="x", pady=(2, 0))
        self.h_lab = hr.add(tk.Label(hr, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold")))
        self.auto_btn = hr.add(ttk.Button(hr, text="✧ 自動找台階", style=f"{KEY}.Accent.TButton", command=self.auto_plane))
        self.stats_lab = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                            wraplength=T.px(240)), 6)
        self.stats_lab.pack(fill="x", pady=(4, 0))
        xr = WrapRow(b, bg=T.CARD, padx=4)
        xr.pack(fill="x", pady=(2, 0))
        self.box_btn = xr.add(ttk.Button(xr, text="⬚ 框範圍", style=f"{KEY}.Small.TButton",
                                         command=lambda: self.set_tool("box")))
        self.clear_box_btn = xr.add(ttk.Button(xr, text="清除框", style=f"{KEY}.Small.TButton", command=self.clear_box))
        mr = WrapRow(b, bg=T.CARD, padx=4)
        mr.pack(fill="x", pady=(2, 0))
        mr.add(tk.Label(mr, text="框的用法", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        for val, text in (("keep", "只算框裡"), ("drop", "排除框起來的")):
            mr.add(ttk.Radiobutton(mr, text=text, value=val, variable=self.box_mode, style=f"{KEY}.TRadiobutton",
                                   command=self._box_mode_changed))
        self.box_hint = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left",
                                           wraplength=T.px(240)), 6)
        self.box_hint.pack(fill="x")
        self._sec(b, "剖面線", a)
        er = WrapRow(b, bg=T.CARD, padx=4)
        er.pack(fill="x")
        er.add(tk.Label(er, text="垂直切的長度", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.cut_spin = er.add(ttk.Spinbox(er, from_=0.1, to=max(1.0, round(max(self.scene.xreal, self.scene.yreal), 1)),
                                           increment=0.5, textvariable=self.cut_var, width=5))
        er.add(tk.Label(er, text="µm", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        nr = WrapRow(b, bg=T.CARD, padx=4)
        nr.pack(fill="x")
        nr.add(tk.Label(nr, text="平行線", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.nl_cb = nr.add(ttk.Combobox(nr, textvariable=self.nl_var, values=NLINES, state="readonly", width=3))
        self.nl_cb.bind("<<ComboboxSelected>>", lambda e: self._lines_changed())
        nr.add(tk.Label(nr, text="條，間隔", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.sp_spin = nr.add(ttk.Spinbox(nr, from_=1, to=30, textvariable=self.sp_var, width=3,
                                          command=self._lines_changed))
        self.sp_spin.bind("<Return>", lambda e: self._lines_changed())
        self.sp_spin.bind("<FocusOut>", lambda e: self._lines_changed())
        nr.add(tk.Label(nr, text="點", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        cr_ = WrapRow(b, bg=T.CARD, padx=4)
        cr_.pack(fill="x", pady=(2, 0))
        cr_.add(tk.Label(cr_, text="好幾條時", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.comb_cb = cr_.add(ttk.Combobox(cr_, textvariable=self.comb_var, values=list(COMBINE), state="readonly",
                                            width=16))
        self.comb_cb.bind("<<ComboboxSelected>>", lambda e: self._lines_changed())
        self.band_lab = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left",
                                           wraplength=T.px(240)), 6)
        self.band_lab.pack(fill="x")
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        self.pfig = Figure(figsize=(T.px(260) / 100, T.px(175) / 100), dpi=100)
        self.pax = self.pfig.add_axes([0.2, 0.24, 0.76, 0.68])
        self.pax.tick_params(labelsize=7)
        self.pax.set_xlabel("距離 (µm)", fontsize=8)
        self.pax.set_ylabel(f"高度 ({self.scene.unit})", fontsize=8)
        (self.pline,) = self.pax.plot([], [], color="#db2777", lw=1.4, zorder=3)
        self._pextra = []
        self.pcanvas = FigureCanvasTkAgg(self.pfig, master=b)
        pw_ = self.pcanvas.get_tk_widget()
        pw_.pack(fill="x")
        pw_.configure(cursor="crosshair")
        self.pcanvas.mpl_connect("button_press_event", self._p_press)
        self.pcanvas.mpl_connect("motion_notify_event", self._p_move)
        self.pcanvas.mpl_connect("button_release_event", self._p_release)
        self.prof_lab = fit_label(tk.Label(b, text="按「⟷ 剖面線」，在表面上從 1 拉到 2：這裡畫那條線的高度",
                                           bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                           wraplength=T.px(240)), 6)
        self.prof_lab.pack(fill="x")
        self.pm_lab = fit_label(tk.Label(b, text=PM_HINT, bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w",
                                         justify="left", wraplength=T.px(240)), 6)
        self.pm_lab.pack(fill="x")
        lr = WrapRow(b, bg=T.CARD, padx=4)
        lr.pack(fill="x", pady=(2, 0))
        self.line_btn = lr.add(ttk.Button(lr, text="⟷ 剖面線", style=f"{KEY}.Small.TButton",
                                          command=lambda: self.set_tool("line")))
        self.edge_btn = lr.add(ttk.Button(lr, text="⟂ 垂直邊緣", style=f"{KEY}.Small.TButton",
                                          command=lambda: self.set_tool("edge")))
        self.clear_line_btn = lr.add(ttk.Button(lr, text="清除線", style=f"{KEY}.Small.TButton", command=self.clear_line))
        self.clear_pm_btn = lr.add(ttk.Button(lr, text="清除量測", style=f"{KEY}.Small.TButton", command=self.clear_pm))
        self.csv_btn = lr.add(ttk.Button(lr, text="▯ 存剖面 CSV…", style=f"{KEY}.Small.TButton", command=self.save_profile))
        sr = WrapRow(b, bg=T.CARD, padx=4)
        sr.pack(fill="x", pady=(2, 0))
        self.big_btn = sr.add(ttk.Button(sr, text="⤢ 放大剖面圖", style=f"{KEY}.Small.TButton",
                                         command=self.open_profile_window))
        self.pfig_btn = sr.add(ttk.Button(sr, text="⇩ 存剖面圖…", style=f"{KEY}.Small.TButton",
                                          command=self.save_profile_fig))
        self.send_btn = sr.add(ttk.Button(sr, text="→ AFM 頁 profile", style=f"{KEY}.Accent.TButton",
                                          command=self.send_to_page))
        self.write_btn = sr.add(ttk.Button(sr, text="✍ 寫入樣品…", style=f"{KEY}.Small.TButton", command=self.write_sample))
        self.send_lab = fit_label(tk.Label(b, text="送到 AFM 頁：同一條線（和平行線）做台階擬合、算層數，再寫進樣品紀錄",
                                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left",
                                           wraplength=T.px(240)), 6)
        self.send_lab.pack(fill="x")
        self._sec(b, "量兩點", a)
        self.pick_lab = fit_label(tk.Label(b, text="在表面上點一下 = A，再點一下 = B（高度差、距離）", bg=T.CARD,
                                           fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                           wraplength=T.px(240)), 6)
        self.pick_lab.pack(fill="x")
        cr = WrapRow(b, bg=T.CARD, padx=4)
        cr.pack(fill="x", pady=(2, 0))
        self.clear_btn = cr.add(ttk.Button(cr, text="清除點", style=f"{KEY}.Small.TButton", command=self.clear_marks))
        self._sec(b, "這張", a)
        s = self.step
        z = self.scene.z
        fit_label(tk.Label(b, text=f"{self.scene.xreal:.3g} × {self.scene.yreal:.3g} µm、{self.scene.W} × {self.scene.H} 點\n"
                                   f"高度 {np.min(z):.3g} – {np.max(z):.3g} {self.scene.unit}（色盤 1–99.5 %："
                                   f"{self.scene.lo:.3g} – {self.scene.hi:.3g}）",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left", wraplength=T.px(240)),
                  6).pack(fill="x")
        if np.isfinite(s["step"]):
            fit_label(tk.Label(b, text=f"自動分兩群：台階約 {s['step']:.3g} {self.scene.unit}（上面佔 {s['frac'] * 100:.0f} %）",
                               bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left",
                               wraplength=T.px(240)), 6).pack(fill="x")
        cv = self.cv
        cv.bind("<Configure>", lambda e: self.request(full=True))
        cv.bind("<ButtonPress-1>", self._press)
        cv.bind("<B1-Motion>", self._move)
        cv.bind("<ButtonRelease-1>", self._release)
        cv.bind("<Double-Button-1>", lambda e: self.reset())
        cv.bind("<Motion>", self._hover)
        cv.bind("<MouseWheel>", lambda e: self.zoom_by(1.12 if e.delta > 0 else 1 / 1.12))
        cv.bind("<Button-4>", lambda e: self.zoom_by(1.12))
        cv.bind("<Button-5>", lambda e: self.zoom_by(1 / 1.12))
        for k, (da, de) in (("Left", (-10, 0)), ("Right", (10, 0)), ("Up", (0, 5)), ("Down", (0, -5))):
            self.bind(f"<{k}>", lambda e, da=da, de=de: self.rotate(da, de))
        self.box_hint.configure(text=BOX_HINT[self.box_mode.get()])
        self._band_text()
        self._plane_text()

    def _sec(self, parent, text, a):
        tk.Label(parent, text=text, bg=T.CARD, fg=a["text"], font=T.font(10, "bold"), anchor="w").pack(fill="x", pady=(10, 2))

    # ------------------------------------------------------------------ 視角
    def set_view(self, name):
        self.az, self.el = VIEWS[name]
        self.zoom, self.pan = 1.0, (0.0, 0.0)
        self.request(full=True)

    def reset(self):
        self.set_view("斜看")

    def rotate(self, daz, del_):
        self.az = (self.az + daz) % 360.0
        self.el = float(np.clip(self.el + del_, 0.0, 90.0))
        self.request(full=False)

    def zoom_by(self, f):
        self.zoom = float(np.clip(self.zoom * f, 0.3, 12.0))
        self.request(full=False)

    def _remember(self):
        st = self.page.st.setdefault("v3d", {})
        st.update(az=round(self.az, 1), el=round(self.el, 1), z=self.zs_var.get(), light=bool(self.light_var.get()),
                  axes=bool(self.axes_var.get()), dark=bool(self.dark_var.get()), box_mode=self.box_mode.get(),
                  nlines=self.nl_var.get(), spacing=self._spacing(), combine=self.comb_var.get(), cut_um=self._cut_len())
        try:
            self.app.save_state_soon()
        except Exception:
            pass

    # ------------------------------------------------------------------ 畫
    def _params(self):
        zs = self.zs_var.get()
        return dict(az=self.az, el=self.el, zscale="auto" if zs == "自動" else float(zs), zoom=self.zoom, pan=self.pan,
                    light=bool(self.light_var.get()), cmap=self.cmap_var.get(), axes=bool(self.axes_var.get()),
                    bg=(16, 17, 20) if self.dark_var.get() else (255, 255, 255),
                    plane=float(self.h_var.get()) if self.plane_var.get() else None,
                    marks=[(r, c, "AB"[i]) for i, (r, c) in enumerate(self.marks)], font_px=max(10, T.px(12)),
                    line=self.line, box=self.box, excl=list(self.excl), plines=self._plines())

    def _plines(self):
        """平行的剖面線（除了中間那條）→ 畫在 3D 上（細的）。"""
        if not self.profs or len(self.profs["lines"]) < 2:
            return []
        return [ln for k, ln in enumerate(self.profs["lines"]) if k != self.profs["main"]]

    def _size(self):
        return max(64, self.cv.winfo_width()), max(64, self.cv.winfo_height())

    def request(self, full=True):
        """full=False：馬上畫快速版（拖曳中），停下來 0.18 秒後在背景畫完整的。"""
        if not self.winfo_exists():
            return
        if not full:
            now = time.perf_counter()
            if now - self._last_fast < 0.03:
                if self._fast_job is None:
                    self._fast_job = self.after(30, self._fast_now)
            else:
                self._fast_now()
        if self._full_job is not None:
            self.after_cancel(self._full_job)
        self._full_job = self.after(40 if full else 180, self._full)

    def _fast_now(self):
        self._fast_job = None
        w, h = self._size()
        p = self._params()
        t0 = time.perf_counter()
        res = R.render(self.scene, w, h, n=self.fast_n, **p)
        dt = time.perf_counter() - t0
        self.frames += 1
        self.slowest = max(self.slowest, dt)
        self._last_fast = time.perf_counter()
        self.gen += 1
        self._show(res, self.gen)

    def _full(self):
        self._full_job = None
        if not self.winfo_exists():
            return
        if self._inflight:                               # 上一張還在畫：畫完再畫最新的（舊電腦不會疊好幾張一起算）
            self._again = True
            return
        self._inflight = True
        self.gen += 1
        gen = self.gen
        w, h = self._size()
        p = self._params()
        n = int(min(self.full_cap, max(self.scene.H, self.scene.W), max(96, 0.9 * max(w, h) * max(1.0, self.zoom))))
        scene, app = self.scene, self.app

        def work():
            try:
                res = R.render(scene, w, h, n=n, **p)
            except Exception as e:                       # pragma: no cover
                res = e
            app.post(("call", lambda: self._full_done(res, gen)))
        app.submit(work)

    def _full_done(self, res, gen):
        self._inflight = False
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if self._again:
            self._again = False
            self._full()
            return
        self._show(res, gen, full=True)

    def _show(self, res, gen, full=False):
        if isinstance(res, Exception):
            self.info.configure(text=f"畫不出來：{res}", fg=T.ERROR)
            return
        if gen != self.gen or not self.winfo_exists():
            return                                       # 期間又轉了：這張已經過時
        from PIL import ImageTk
        self.res = res
        self._img_tk = ImageTk.PhotoImage(res["img"])
        self.cv.delete("all")
        self.cv.create_image(0, 0, image=self._img_tk, anchor="nw")
        self.cv.configure(bg="#101114" if self.dark_var.get() else "#ffffff")
        if full:
            self.full_done += 1

    # ------------------------------------------------------------------ 滑鼠
    def _press(self, e):
        self.cv.focus_set()
        tool = self.tool_var.get()
        if tool in ("line", "box") and not (e.state & 0x0001):
            rc = R.pick(self.res, e.x, e.y) if self.res is not None else None
            if rc is None:
                self.info.configure(text="從表面上開始拉（背景、側面不行）", fg=T.WARNING)
                self._drag = None
                return
            self._drag = {"tool": tool, "a": rc, "moved": False, "x": e.x, "y": e.y,
                          "drop": tool == "box" and self.box_mode.get() == "drop"}
            return
        self._drag = {"x": e.x, "y": e.y, "az": self.az, "el": self.el, "pan": self.pan, "moved": False,
                      "shift": bool(e.state & 0x0001), "edge": tool == "edge"}

    def _move(self, e):
        d = self._drag
        if d is None:
            return
        if d.get("tool"):
            if not d["moved"] and math.hypot(e.x - d["x"], e.y - d["y"]) < 3:
                return
            rc = R.pick(self.res, e.x, e.y) if self.res is not None else None
            if rc is None:
                return
            if not d["moved"] and d["tool"] == "line":
                self.pm_x = {"pts": [], "spans": []}             # 新的線：剖面圖上的量測清掉
            if not d["moved"] and d["drop"]:
                self.excl.append((d["a"], rc))
            d["moved"] = True
            if d["tool"] == "line":
                self.line = (d["a"], rc)
                if time.perf_counter() - self._prof_t > 0.06:
                    self._profile_update()
            elif d["drop"]:
                self.excl[-1] = (d["a"], rc)
            else:
                self.box = (d["a"], rc)
            self._overlay_now()
            return
        dx, dy = e.x - d["x"], e.y - d["y"]
        if not d["moved"] and math.hypot(dx, dy) < 3:
            return
        d["moved"] = True
        if d["shift"]:
            self.pan = (d["pan"][0] + dx, d["pan"][1] + dy)
        else:
            self.az = (d["az"] - dx * 0.5) % 360.0
            self.el = float(np.clip(d["el"] + dy * 0.35, 0.0, 90.0))
        self.request(full=False)

    def _release(self, e):
        d, self._drag = self._drag, None
        if d is None:
            return
        if d.get("tool"):
            if not d["moved"]:
                return
            if d["tool"] == "line":
                self._profile_update()
                self._save_record()
            else:
                self._box_done(d["drop"])
            self.request(full=True)
            return
        if d["moved"]:
            self.request(full=True)
            return
        if d.get("edge"):
            self.edge_at(e.x, e.y)                       # 垂直邊緣：點一下邊緣 = 垂直切
            return
        self.pick_at(e.x, e.y)                           # 旋轉工具：點一下 = 讀高度、量兩點

    # ------------------------------------------------------------------ 工具（v0.29）
    def _tool_changed(self):
        self.cv.configure(cursor="fleur" if self.tool_var.get() == "rotate" else
                          "hand2" if self.tool_var.get() == "edge" else "crosshair")
        hint = {"rotate": "拖曳旋轉、Shift + 拖曳平移、滾輪縮放、雙擊回到初始；點表面讀高度（點兩點 = 高度差）",
                "line": "在表面上從 1 拉到 2：右邊畫那條線的高度（正上方看最好拉；Shift + 拖曳還是平移）",
                "edge": "點 flake 的邊緣一下：自動拉一條垂直於邊緣的剖面（基板 → 頂面），放好兩段量台階（拖曳還是旋轉）",
                "box": ("在表面上框一塊：自動找台階、平面統計只算框裡（避開髒點、刮痕）" if self.box_mode.get() == "keep"
                         else "在表面上把髒點、刮痕框起來：不算框起來的（可以框好幾塊；「清除框」全部拿掉）")}[self.tool_var.get()]
        self.info.configure(text=hint, fg=T.MUTED)

    def set_tool(self, tool):
        self.tool_var.set(tool)
        self._tool_changed()

    def _overlay_now(self):
        """只重畫線、框這些（表面不用重畫）。"""
        if self.res is None:
            return
        from PIL import ImageTk
        p = self._params()
        img = R.draw_overlays(self.res, axes=p["axes"], plane=p["plane"], marks=p["marks"], line=self.line, box=self.box,
                              font_px=p["font_px"], bg=p["bg"], excl=p["excl"], plines=p["plines"])
        self._img_tk = ImageTk.PhotoImage(img)
        self.cv.delete("all")
        self.cv.create_image(0, 0, image=self._img_tk, anchor="nw")

    # ------------------------------------------------------------------ 剖面線
    def _spacing(self):
        try:
            return max(1, min(30, int(self.sp_var.get())))
        except (tk.TclError, ValueError):
            return 3

    def _nlines(self):
        v = self.nl_var.get()
        return int(v) if v in NLINES else 1

    def _band_text(self):
        n = self._nlines()
        if n == 1:
            self.band_lab.configure(text="平行線 1 條 = 只量拉的那一條")
            return
        sc = self.scene
        um = (n - 1) * self._spacing() * sc.xreal / sc.W
        how = {"mean": "取平均（雜訊小）", "median": "取中位數（一條壓到髒點也不影響）",
               "each": "每一條都畫，量測用中間那條"}[COMBINE[self.comb_var.get()]]
        self.band_lab.configure(text=f"{n} 條、寬 {um:.3g} µm：{how}")

    def _lines_changed(self):
        self._band_text()
        self._remember()
        if self.line:
            self._profile_update()
            self._overlay_now()
        self._save_record()

    def _profile_update(self):
        self._prof_t = time.perf_counter()
        for ln in self._pextra:
            ln.remove()
        self._pextra = []
        if not self.line:
            self.prof = self.profs = None
            self.pline.set_data([], [])
            self._pm_refresh()
            self.pcanvas.draw_idle()
            self.prof_lab.configure(text="按「⟷ 剖面線」，在表面上從 1 拉到 2：這裡畫那條線的高度")
            return None
        sc = self.scene
        P = self.profs = R.profiles(sc.z, self.line[0], self.line[1], sc.xreal, sc.yreal, self._nlines(), self._spacing())
        d, hs = P["d"], P["hs"]
        how = COMBINE[self.comb_var.get()]
        h = hs[P["main"]] if (how == "each" or len(hs) == 1) else R.combine(hs, how)
        self.prof = (d, h)
        if len(hs) > 1:
            cols = ["#93c5fd", "#86efac", "#fcd34d", "#c4b5fd", "#fda4af", "#67e8f9", "#bef264", "#fdba74", "#d8b4fe"]
            for k, hk in enumerate(hs):
                if how == "each" and k == P["main"]:
                    continue
                (ln,) = self.pax.plot(d, hk, color=cols[k % len(cols)] if how == "each" else "#cbd5e1",
                                      lw=0.9 if how == "each" else 0.7, zorder=2)
                self._pextra.append(ln)
        self.pline.set_data(d, h)
        self.pax.set_xlim(0, max(float(d[-1]), 1e-6))
        allh = np.concatenate(hs) if len(hs) > 1 else h
        lo, hi = float(np.min(allh)), float(np.max(allh))
        pad = 0.08 * (hi - lo) + 1e-6
        self.pax.set_ylim(lo - pad, hi + pad)
        hlo, hhi = float(np.min(h)), float(np.max(h))
        lab = {"mean": "平均", "median": "中位數", "each": "中間那條"}[how] if len(hs) > 1 else ""
        txt = f"長度 {d[-1]:.3f} µm" + (f"、{len(hs)} 條（{lab}）" if lab else "") + \
              f"\n2 − 1 高度差 {h[-1] - h[0]:+.3f} {sc.unit}、最高 − 最低 {hhi - hlo:.3f} {sc.unit}"
        if len(hs) < self._nlines():
            txt += f"\n（{self._nlines() - len(hs)} 條超出影像，沒有算）"
        self.prof_lab.configure(text=txt)
        self._pm_refresh()
        self.pcanvas.draw_idle()
        self._pwin_soon()
        return self.prof

    def clear_line(self):
        self.line = None
        self.pm_x = {"pts": [], "spans": []}
        self._profile_update()
        self.request(full=True)
        self._save_record()

    # ---- 剖面圖上的量測：點兩點、拖一段
    def _p_x(self, e):
        if e.inaxes is self.pax and e.xdata is not None:
            return float(e.xdata)
        return None

    def _p_press(self, e):
        if self.prof is None or e.button != 1:
            return
        x = self._p_x(e)
        if x is None:
            return
        self._pdrag = {"x0": x, "px": e.x, "x1": x, "art": None}

    def _p_move(self, e):
        g = self._pdrag
        if g is None:
            return
        x = self._p_x(e)
        if x is None:
            return
        g["x1"] = x
        if abs(e.x - g["px"]) >= 4:
            if g["art"] is not None:
                g["art"].remove()
            g["art"] = self.pax.axvspan(min(g["x0"], x), max(g["x0"], x), color="#fde68a", alpha=0.6, lw=0, zorder=1)
            self.pcanvas.draw_idle()

    def _p_release(self, e):
        g, self._pdrag = self._pdrag, None
        if g is None:
            return
        if g["art"] is not None:
            g["art"].remove()
        x = self._p_x(e)
        x1 = x if x is not None else g["x1"]
        if abs(e.x - g["px"]) < 4:
            self.add_point(g["x0"])
        else:
            self.add_span(g["x0"], x1)

    def add_point(self, x):
        """剖面圖上點一下（µm）：兩點 = 高度差；第三點重新開始。"""
        if self.prof is None:
            return None
        d = self.prof[0]
        x = float(np.clip(x, d[0], d[-1]))
        pts = self.pm_x["pts"]
        if len(pts) >= 2:
            pts.clear()
        pts.append(x)
        out = self._pm_refresh()
        self._save_record()
        return out

    def add_span(self, x0, x1):
        """剖面圖上拖一段（µm）：那段的平均；兩段 = 台階高度（第二段 − 第一段）；第三段重新開始。"""
        if self.prof is None:
            return None
        d = self.prof[0]
        a, b = sorted((float(np.clip(x0, d[0], d[-1])), float(np.clip(x1, d[0], d[-1]))))
        sp = self.pm_x["spans"]
        if len(sp) >= 2:
            sp.clear()
        sp.append((a, b))
        out = self._pm_refresh()
        self._save_record()
        return out

    def clear_pm(self):
        self.pm_x = {"pts": [], "spans": []}
        self._pm_refresh()
        self.pcanvas.draw_idle()
        self._save_record()

    def _pm_refresh(self):
        """用現在的剖面重算點、段的高度，畫在剖面圖上、寫在下面。"""
        from ..afm.extras import layer_text
        for a_ in self._pm_art:
            try:
                a_.remove()
            except (ValueError, AttributeError):
                pass
        self._pm_art = []
        if self.prof is None or not (self.pm_x["pts"] or self.pm_x["spans"]):
            self.pm = None
            self.pm_lab.configure(text=PM_HINT, fg=T.FAINT)
            if self.prof is not None:
                self.pcanvas.draw_idle()
            self._pwin_soon()
            return None
        d, h = self.prof
        u = self.scene.unit
        out = {"pts": [], "spans": [], "dh": None, "step": None}
        lines = []
        cols = ("#2563eb", "#dc2626")
        for k, x in enumerate(self.pm_x["pts"]):
            y = R.at(d, h, x)
            out["pts"].append((x, y))
            self._pm_art += self.pax.plot([x], [y], "o", ms=5, color="#7c3aed", mec="white", zorder=5)
            self._pm_art.append(self.pax.annotate(f"P{k + 1}", (x, y), xytext=(3, 4), textcoords="offset points",
                                                  fontsize=7, color="#7c3aed"))
            lines.append(f"P{k + 1}：{x:.3f} µm、{y:.3f} {u}")
        if len(out["pts"]) == 2:
            (x1, y1), (x2, y2) = out["pts"]
            out["dh"] = y2 - y1
            lines.append(f"P2 − P1 = {y2 - y1:+.3f} {u}（相距 {abs(x2 - x1):.3f} µm）")
        for k, (a, b) in enumerate(self.pm_x["spans"]):
            st = R.span_stats(d, h, a, b)
            out["spans"].append(st)
            self._pm_art.append(self.pax.axvspan(a, b, color=cols[k], alpha=0.15, lw=0, zorder=1))
            self._pm_art.append(self.pax.hlines(st["mean"], a, b, colors=cols[k], lw=1.6, zorder=4))
            lines.append(f"段 {k + 1}（{a:.2f}–{b:.2f} µm）：平均 {st['mean']:.3f} ± {st['std']:.2g} {u}（{st['n']} 點）")
        if len(out["spans"]) == 2:
            stp = out["spans"][1]["mean"] - out["spans"][0]["mean"]
            out["step"] = stp
            lt = layer_text(abs(stp), u)
            lines.append(f"台階（段 2 − 段 1）= {stp:+.3f} {u}" + (f"\n{lt}" if lt else ""))
        self.pm = out
        self.pm_lab.configure(text="\n".join(lines), fg=T.TEXT)
        self.pcanvas.draw_idle()
        self._pwin_soon()
        if out["step"] is not None:
            self.app.status(f"3D 剖面：台階（兩段平均的差）{out['step']:+.3f} {u}", "ok")
        elif out["dh"] is not None:
            self.app.status(f"3D 剖面：P2 − P1 = {out['dh']:+.3f} {u}", "ok")
        return out

    def save_profile(self, path=None):
        if self.prof is None:
            self.app.status("先拉一條剖面線（⟷ 剖面線）", "warn")
            return None
        if path is None:
            from tkinter import filedialog
            d = self._default("_剖面.csv")
            path = filedialog.asksaveasfilename(parent=self, title="存剖面（CSV）", initialdir=os.path.dirname(d),
                                                initialfile=os.path.basename(d), defaultextension=".csv",
                                                filetypes=[("CSV", "*.csv")])
            if not path:
                return None
        d, h = self.prof
        hs = self.profs["hs"] if self.profs else [h]
        (r0, c0), (r1, c1) = self.line
        u = self.scene.unit
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(f"# 3D 剖面線：{os.path.basename(self.page.img.path)}，從 (列 {r0}, 行 {c0}) 到 (列 {r1}, 行 {c1})\n")
            if len(hs) > 1:
                f.write(f"# 平行線 {len(hs)} 條、間隔 {self._spacing()} 點；height 欄 = {self.comb_var.get()}\n")
            if self.pm and self.pm.get("step") is not None:
                f.write(f"# 台階（段 2 − 段 1）= {self.pm['step']:.6g} {u}\n")
            head = f"distance_um,height_{u}" + "".join(f",line{k + 1}_{u}" for k in range(len(hs)) if len(hs) > 1)
            f.write(head + "\n")
            for i, (a_, b_) in enumerate(zip(d, h)):
                row = f"{a_:.6g},{b_:.6g}" + ("".join(f",{hk[i]:.6g}" for hk in hs) if len(hs) > 1 else "")
                f.write(row + "\n")
        self.app.status(f"已存剖面：{path}", "ok", open_path=path)
        return path

    # ---- 垂直邊緣（v0.31）
    def _cut_len(self):
        try:
            v = float(self.cut_var.get())
        except (tk.TclError, ValueError):
            v = 0.0
        sc = self.scene
        return v if v > 0 else round(0.25 * min(sc.xreal, sc.yreal), 2)

    def edge_at(self, u, v):
        """畫面上點 flake 邊緣 → 垂直於邊緣的剖面線（基板 → 頂面），自動放兩段（邊緣兩側各一段）量台階。"""
        rc = R.pick(self.res, u, v) if self.res is not None else None
        if rc is None:
            self.info.configure(text="點在表面上的 flake 邊緣（背景、側面不行）", fg=T.WARNING)
            return None
        return self.edge_cut(rc)

    def edge_cut(self, rc):
        sc = self.scene
        got = R.edge_cut(sc.z, rc, sc.xreal, sc.yreal, self._cut_len())
        if not got["ok"]:
            self.info.configure(text="這裡不像邊緣（坡度和一般的地方差不多）：點近一點 flake 的邊", fg=T.WARNING)
            self.app.status("垂直邊緣：附近找不到邊緣，點近一點 flake 的邊", "warn")
            return None
        self.line = got["line"]
        L = got["len_um"]
        self.pm_x = {"pts": [], "spans": [(0.06 * L, 0.42 * L), (0.58 * L, 0.94 * L)]}   # 邊緣兩側（中間留給斜坡）
        self._profile_update()
        self.request(full=True)
        self._save_record()
        r, c = got["at"]
        st = (self.pm or {}).get("step")
        self.info.configure(text=f"垂直切：邊緣在 {self._xyz((r, c))}，長 {L:.2f} µm"
                                 + (f"；台階 {st:+.3f} {sc.unit}" if st is not None else ""), fg=T.TEXT)
        return got

    # ---- 這個檔案的紀錄（v0.31）：線、框、段……下次打開同一個檔案放回去
    def record(self):
        def rc(p):
            return [round(float(p[0]), 3), round(float(p[1]), 3)]
        return {"line": [rc(self.line[0]), rc(self.line[1])] if self.line else None,
                "nlines": self.nl_var.get(), "spacing": self._spacing(), "combine": self.comb_var.get(),
                "pts": [round(float(x), 5) for x in self.pm_x["pts"]],
                "spans": [[round(float(a), 5), round(float(b), 5)] for a, b in self.pm_x["spans"]],
                "box": [rc(self.box[0]), rc(self.box[1])] if self.box else None,
                "excl": [[rc(a), rc(b)] for a, b in self.excl],
                "box_mode": self.box_mode.get(),
                "marks": [[int(r), int(c)] for r, c in self.marks],
                "plane": float(self.h_var.get()) if self.plane_var.get() else None}

    def _empty(self, rec):
        return not (rec.get("line") or rec.get("box") or rec.get("excl") or rec.get("marks") or rec.get("plane") is not None)

    def _save_record(self):
        """記到 AFM 頁（這個檔案的「最後一次的設定」，存在量測紀錄裡）。"""
        pg = self.page
        try:
            if pg.img is None or pg.img.path != self._path:
                return
            rec = self.record()
            pg.v3d = None if self._empty(rec) else rec
            pg._remember()
        except Exception:                                # noqa: BLE001  （記不了不影響畫圖）
            pass

    def _restore(self):
        """打開時：這個檔案上次的線、框、段放回去。"""
        rec = getattr(self.page, "v3d", None)
        if not isinstance(rec, dict) or self._empty(rec):
            return False
        sc = self.scene
        H, W = sc.z.shape

        def ok(p):
            return (isinstance(p, (list, tuple)) and len(p) == 2 and 0 <= float(p[0]) <= H - 1
                    and 0 <= float(p[1]) <= W - 1)

        def pair(v):
            if isinstance(v, (list, tuple)) and len(v) == 2 and ok(v[0]) and ok(v[1]):
                return (tuple(float(x) for x in v[0]), tuple(float(x) for x in v[1]))
            return None
        if str(rec.get("nlines")) in NLINES:
            self.nl_var.set(str(rec["nlines"]))
        if isinstance(rec.get("spacing"), (int, float)) and rec["spacing"] >= 1:
            self.sp_var.set(int(rec["spacing"]))
        if rec.get("combine") in COMBINE:
            self.comb_var.set(rec["combine"])
        if rec.get("box_mode") in ("keep", "drop"):
            self.box_mode.set(rec["box_mode"])
            self.box_hint.configure(text=BOX_HINT[self.box_mode.get()])
        self.line = pair(rec.get("line"))
        self.box = pair(rec.get("box"))
        self.excl = [b for b in (pair(x) for x in rec.get("excl") or []) if b]
        self.marks = [(int(r), int(c)) for r, c in (rec.get("marks") or [])[:2] if 0 <= r < H and 0 <= c < W]
        self.pm_x = {"pts": [float(x) for x in rec.get("pts") or []][:2],
                     "spans": [(float(a), float(b)) for a, b in rec.get("spans") or []][:2]} if self.line else \
            {"pts": [], "spans": []}
        self._band_text()
        if self.line:
            self._profile_update()
        if self._restricted():
            z, _, _, keep = self.region()
            self.box_step = R.auto_step(z, keep)
        if isinstance(rec.get("plane"), (int, float)):
            self.h_var.set(float(rec["plane"]))
            self.plane_var.set(True)
        self._plane_text()
        self._pick_text()
        self.restored = True
        what = [n for n, v in (("剖面線", self.line), ("框", self.box), ("排除框", self.excl), ("兩點", self.marks)) if v]
        self.info.configure(text=f"放回上次在這個檔案上的{'、'.join(what) or '高度平面'}（「清除線」「清除框」可以拿掉）",
                            fg=T.TEXT)
        return True

    def _on_destroy(self):
        self._remember()
        self._save_record()
        pw = getattr(self, "_pwin", None)
        try:
            if pw is not None and pw.winfo_exists():
                pw.destroy()
        except tk.TclError:
            pass

    # ---- 剖面圖：放大、存圖（v0.32）
    def profile_data(self):
        """剖面圖要畫的東西（大視窗、存圖用）→ dict 或 None。"""
        if self.prof is None:
            return None
        d, h = self.prof
        P = self.profs or {"hs": [h], "main": 0}
        return {"d": d, "h": h, "hs": P["hs"], "main": P["main"], "how": COMBINE[self.comb_var.get()],
                "pm": self.pm, "unit": self.scene.unit, "name": os.path.basename(self.page.img.path)}

    def _pwin_soon(self):
        pw = getattr(self, "_pwin", None)
        try:
            if pw is not None and pw.winfo_exists():
                pw.redraw_soon()
        except tk.TclError:
            pass

    def open_profile_window(self):
        """剖面圖放大成獨立視窗（跟著 3D 的剖面一起更新；上面也可以點、拖量測）。"""
        from .afm_profile import ProfileWindow
        pw = getattr(self, "_pwin", None)
        try:
            if pw is not None and pw.winfo_exists():
                pw.lift()
                pw.redraw()
                return pw
        except tk.TclError:
            pass
        self._pwin = ProfileWindow(self)
        return self._pwin

    def save_profile_fig(self, path=None):
        """用「存圖」小視窗存剖面圖（內容、標題、簡報 / 期刊大小、格式）；關掉預覽的話直接選檔名。"""
        if self.prof is None:
            self.app.status("先拉一條剖面線（⟷ 剖面線 或 ⟂ 垂直邊緣）", "warn")
            return None
        from .afm_profile import ProfileProvider
        from .save_fig import PreviewSaveDialog
        prov = ProfileProvider(self)
        if path is None and self.app.state.get("save_preview", True):
            return PreviewSaveDialog(prov)
        if path is None:
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(parent=self, title="存剖面圖", initialdir=prov.out_dir(),
                                                initialfile=prov.default_name({}) + ".png", defaultextension=".png",
                                                filetypes=[("PNG", "*.png"), ("PDF", "*.pdf"), ("SVG", "*.svg")])
            if not path:
                return None
        return prov.save({g[1]: g[3] for g in prov.groups}, path)

    # ---- 送到 AFM 頁的 line profile（台階擬合、層數、寫入樣品）
    def send_to_page(self):
        """同一條線（和平行線）設到 AFM 頁的 Line profile：用 AFM 頁的台階判斷、擬合、層數換算；回傳 AFM 頁的台階結果。"""
        from ..afm.extras import layer_text
        pg = self.page
        if not self.line:
            self.app.status("先拉一條剖面線（⟷ 剖面線）", "warn")
            return None
        if pg.img is None or pg.z is None or pg.img.path != self._path or pg.z.shape != self.scene.z.shape:
            self.app.status("AFM 頁已經換了檔案：重新開 3D 再送", "warn")
            return None
        if pg.meas_var.get() != "line":
            pg.meas_var.set("line")
            pg._meas_changed()
        n = self._nlines()
        pg.nlines.set(n)
        if n > 1:
            pg.spacing_var.set(f"{self._spacing() * pg.img.dx:.4g}")
        (r0, c0), (r1, c1) = self.line
        pg.set_line(((c0 + 0.5, r0 + 0.5), (c1 + 0.5, r1 + 0.5)))   # AFM 頁：pixel i 的中心在 i + 0.5
        res = pg.result or {}
        st = res.get("step")
        u = self.scene.unit
        if st and st.get("ok") and np.isfinite(st.get("h", np.nan)):
            lt = layer_text(abs(st["h"]), u)
            txt = f"AFM 頁 profile：台階 {abs(st['h']):.2f} ± {st.get('s_h', float('nan')):.2f} {u}" + (f"\n{lt}" if lt else "")
            txt += "\n擬合、平台的細節看 AFM 頁；按「✍ 寫入樣品…」寫進紀錄"
            self.send_lab.configure(text=txt, fg=T.TEXT)
            self.app.status(f"已送到 AFM 頁 profile：台階 {abs(st['h']):.2f} {u}", "ok")
        else:
            reason = (st or {}).get("reason") or "線上找不到基板和頂面"
            self.send_lab.configure(text=f"已送到 AFM 頁，但沒有判斷出台階（{reason}）；可以在 AFM 頁改用手動選範圍",
                                    fg=T.WARNING)
            self.app.status("已送到 AFM 頁 profile（沒有判斷出台階）", "warn")
        return st

    def _sent_same(self):
        pg = self.page
        if not self.line or pg.line is None or pg.meas_var.get() != "line":
            return False
        (r0, c0), (r1, c1) = self.line
        want = np.array([[c0 + 0.5, r0 + 0.5], [c1 + 0.5, r1 + 0.5]])
        return bool(np.max(np.abs(np.array(pg.line, float) - want)) < 1e-6 and pg._n_lines() == self._nlines())

    def write_sample(self):
        """寫進樣品紀錄：先送到 AFM 頁（還沒送、或線改過），再開 AFM 頁的「寫入樣品」。"""
        if not self.line:
            self.app.status("先拉一條剖面線（⟷ 剖面線），再寫入樣品", "warn")
            return None
        if not self._sent_same() and self.send_to_page() is None and not self._sent_same():
            return None
        return self.page.write_sample()

    # ------------------------------------------------------------------ 框
    def _box_mode_changed(self):
        self.box_hint.configure(text=BOX_HINT[self.box_mode.get()])
        self._remember()
        self._save_record()
        if self.tool_var.get() == "box":
            self._tool_changed()

    def _box_done(self, drop=False):
        bx = self.excl[-1] if drop else self.box
        (r0, c0), (r1, c1) = bx
        if abs(r1 - r0) < 3 or abs(c1 - c0) < 3:
            if drop:
                self.excl.pop()
            else:
                self.box = None
            self.info.configure(text="框太小了：拉大一點", fg=T.WARNING)
            self._overlay_now()
            return None
        out = self.auto_plane()
        self._save_record()
        return out

    def clear_box(self):
        self.box = None
        self.excl = []
        self.box_step = None
        self._plane_text()
        self.request(full=True)
        self._save_record()

    def _hover(self, e):
        rc = R.pick(self.res, e.x, e.y) if self.res is not None else None
        if rc is None:
            return
        self.info.configure(text=self._xyz(rc), fg=T.TEXT)

    def _xyz(self, rc):
        r, c = rc
        sc = self.scene
        x = (c + 0.5) * sc.xreal / sc.W
        y = (r + 0.5) * sc.yreal / sc.H
        return f"x {x:.3f} µm　y {y:.3f} µm　z {sc.z[r, c]:.3f} {sc.unit}"

    # ------------------------------------------------------------------ 量兩點
    def pick_at(self, u, v):
        rc = R.pick(self.res, u, v) if self.res is not None else None
        if rc is None:
            return None
        if len(self.marks) >= 2:
            self.marks = []
        self.marks.append(rc)
        self._pick_text()
        self.request(full=True)
        self._save_record()
        return rc

    def two_point(self):
        if len(self.marks) < 2:
            return None
        sc = self.scene
        (r1, c1), (r2, c2) = self.marks
        dz = float(sc.z[r2, c2] - sc.z[r1, c1])
        dxy = math.hypot((c2 - c1) * sc.xreal / sc.W, (r2 - r1) * sc.yreal / sc.H)
        return {"dz": dz, "dxy": dxy}

    def _pick_text(self):
        if not self.marks:
            self.pick_lab.configure(text="在表面上點一下 = A，再點一下 = B（高度差、距離）")
            return
        lines = [f"{'AB'[i]}：{self._xyz(rc)}" for i, rc in enumerate(self.marks)]
        tp = self.two_point()
        if tp:
            lines.append(f"B − A：高度差 {tp['dz']:+.3f} {self.scene.unit}、水平距離 {tp['dxy']:.3f} µm")
        self.pick_lab.configure(text="\n".join(lines))
        if tp:
            self.app.status(f"3D 兩點：高度差 {tp['dz']:+.3f} {self.scene.unit}、距離 {tp['dxy']:.3f} µm", "ok")

    def clear_marks(self):
        self.marks = []
        self._pick_text()
        self.request(full=True)
        self._save_record()

    # ------------------------------------------------------------------ 高度平面
    def _plane_changed(self):
        self._plane_text()
        self.request(full=True)
        self._save_record()

    def _plane_moved(self):
        self._plane_text()
        if self.plane_var.get():
            self.request(full=False)

    def _restricted(self):
        return bool(self.box or self.excl)

    def region(self):
        """平面統計、自動找台階用的範圍 → (z, x 長度, y 長度, 要算的點)：有框就是框裡；排除的框不算。"""
        sc = self.scene
        keep = R.exclude_mask(sc.z.shape, self.excl)
        if not self.box:
            return sc.z, sc.xreal, sc.yreal, keep
        sl = R.box_slice(self.box, sc.z.shape)
        sub = sc.z[sl]
        return sub, sc.xreal * sub.shape[1] / sc.W, sc.yreal * sub.shape[0] / sc.H, keep[sl]

    def plane_stats(self):
        sc = self.scene
        z, xr, yr, keep = self.region()
        return R.plane_stats(z, xr, yr, float(self.h_var.get()), sc.to_um, mask=keep)

    def _plane_text(self):
        sc = self.scene
        h = float(self.h_var.get())
        self.h_lab.configure(text=f"{h:.3g} {sc.unit}")
        s = self.plane_stats()
        txt = (f"平面以上：{s['area']:.3g} µm²（{s['frac'] * 100:.1f} %）\n"
               f"平均高出 {s['mean']:.3g} {sc.unit}、最高高出 {s['max']:.3g} {sc.unit}\n"
               f"體積 {s['volume']:.3g} µm³")
        st = self.box_step if self._restricted() else self.step
        if st is not None and np.isfinite(st["step"]) and abs(h - st["h"]) < 1e-9:
            txt = f"台階高度（自動）：{st['step']:.3g} {sc.unit}（下面 {st['low']:.3g}、上面 {st['high']:.3g}）\n" + txt
        if self._restricted():
            z, xr, yr, keep = self.region()
            head = []
            if self.box:
                head.append(f"只算框裡（{z.shape[1]} × {z.shape[0]} 點、{xr:.3g} × {yr:.3g} µm）")
            if self.excl:
                head.append(f"排除 {len(self.excl)} 塊（{(1 - keep.mean()) * 100:.1f} % 的點不算）")
            txt = "\n".join(head) + "\n" + txt
        self.stats_lab.configure(text=txt)

    def auto_plane(self):
        if self._restricted():                           # 有框：只用框裡、不含排除的高度分兩群（避開髒點、刮痕）
            z, _, _, keep = self.region()
            self.box_step = R.auto_step(z, keep)
        st = self.box_step if self._restricted() else self.step
        if not np.isfinite(st["h"]):
            self.app.status("高度分不成兩群（這張可能沒有台階）", "warn")
            return None
        self.h_var.set(float(st["h"]))
        self.plane_var.set(True)
        self._plane_changed()
        where = ("框裡" if self.box else "") + ("（排除框起來的）" if self.excl else "")
        self.app.status(where + f"自動找台階：分界 {st['h']:.3g} {self.scene.unit}、台階高度約 {st['step']:.3g} {self.scene.unit}"
                        "（參考；要準請用平台框選或剖面兩段）", "ok")
        return st

    # ------------------------------------------------------------------ 存檔
    def _default(self, ext):
        base = os.path.splitext(os.path.basename(self.page.img.path))[0]
        return os.path.join(self.page._out_dir(), f"{base}_3D{ext}")

    def save_view(self):
        """v0.33：用存圖小視窗存 3D 畫面（視角、Z 放大、背景、要畫的東西、標題、大小；預覽 = 存出來的樣子）。
        關掉「每次存圖都先看預覽」的話照舊：直接存 2 倍解析度的 PNG。"""
        if self.app.state.get("save_preview", True):
            from .afm_3d_save import View3DProvider
            from .save_fig import PreviewSaveDialog
            return PreviewSaveDialog(View3DProvider(self))
        return self.save_png()

    def save_png(self, path=None, on_done=None, scale=2):
        if path is None:
            from tkinter import filedialog
            d = self._default(".png")
            path = filedialog.asksaveasfilename(parent=self, title="存 3D 圖（檔名可以直接改）", initialdir=os.path.dirname(d),
                                                initialfile=os.path.basename(d), defaultextension=".png",
                                                filetypes=[("PNG", "*.png")])
            if not path:
                return None
        w, h = self._size()
        p = self._params()
        p["font_px"] = int(p["font_px"] * scale)
        p["pan"] = (self.pan[0] * scale, self.pan[1] * scale)
        scene, app = self.scene, self.app
        self.png_btn.state(["disabled"])
        self.app.status("存 3D 圖中…（2 倍解析度，在背景畫）")

        def work():
            try:
                res = R.render(scene, w * scale, h * scale, n=min(self.full_cap * 2, max(scene.H, scene.W)), **p)
                res["img"].save(path)
                out = path
            except Exception as e:
                out = e
            app.post(("call", lambda: self._saved(out, on_done, self.png_btn)))
        app.submit(work)
        return path

    def save_gif(self, path=None, on_done=None, frames=36, width=560):
        if path is None:
            from tkinter import filedialog
            d = self._default(".gif")
            path = filedialog.asksaveasfilename(parent=self, title="存旋轉 GIF（檔名可以直接改）",
                                                initialdir=os.path.dirname(d), initialfile=os.path.basename(d),
                                                defaultextension=".gif", filetypes=[("GIF", "*.gif")])
            if not path:
                return None
        w, h = self._size()
        W = int(width)
        H = int(width * h / max(w, 1))
        p = self._params()
        scene, app = self.scene, self.app
        self.gif_btn.state(["disabled"])
        last = [0.0]

        def prog(k, n):
            if time.perf_counter() - last[0] > 0.3:
                last[0] = time.perf_counter()
                app.post(("call", lambda: self.app.status(f"存旋轉 GIF 中…（{k} / {n} 張）")))

        def work():
            try:
                fr = R.turntable(scene, W, H, frames=frames, el=max(15.0, min(self.el, 60.0)), zscale=p["zscale"],
                                 cmap=p["cmap"], light=p["light"], n=min(260, max(scene.H, scene.W)), progress=prog,
                                 plane=p["plane"], axes=p["axes"])
                R.save_gif(fr, path)
                out = path
            except Exception as e:
                out = e
            app.post(("call", lambda: self._saved(out, on_done, self.gif_btn)))
        app.submit(work)
        return path

    def _saved(self, out, on_done, btn):
        try:
            btn.state(["!disabled"])
        except tk.TclError:
            pass
        if isinstance(out, Exception):
            self.app.status(f"存不了：{out}", "error")
            out = None
        else:
            self.app.status(f"已存：{out}", "ok", open_path=out)
        if on_done:
            on_done(out)
