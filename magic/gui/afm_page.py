"""📐 AFM 頁（v0.10）：直接讀 Park TIFF / .gwy → 校正（每一步都可以手動調）→ line profile、台階、厚度直方圖、粗糙度
→ 寫入樣品、送到蝕刻精靈、匯出 PNG / CSV；需要時「在 Gwyddion 開啟」。

三欄：左 = 檔案，中 = 處理與量測，右 = 影像與 profile。
"""
from __future__ import annotations

import copy
import csv
import glob
import os
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np

from ..afm import io as AIO
from ..afm import measure as M
from ..afm import process as PR
from ..core import settings as S
from . import theme as T
from .help_cards import help_button
from .widgets import Chip, ScrollFrame, WrapRow, fit_label, fit_window, section_title

KEY = "AFM"
COLOR = "#b45309"

LEVELS = [("plane", "平面"), ("ring", "平面（只用 flake 周圍的基板）"), ("poly2", "二次曲面"), ("poly3", "三次曲面"),
          ("three", "三點（自己點）"), ("none", "不校正")]
ROWS = [("median", "中位數"), ("mean", "平均"), ("poly1", "一次多項式"), ("mdiff", "相鄰差中位數"), ("none", "不校正")]
MASKS = [("auto", "自動（Otsu）"), ("manual", "手動門檻"), ("none", "不用遮罩")]
ZEROS = [("substrate", "基板 = 0"), ("min", "最低點 = 0"), ("mean", "平均 = 0"), ("none", "不動")]
STEP_METHODS = [("baseline", "兩側基板拉成水平（推薦）"), ("common", "兩個平台 + 共同斜率"), ("manual", "自己選範圍")]


class _NoFigure:
    def sync_view(self):
        pass

    def restyle(self):
        pass


def _num(s, d=None):
    try:
        return float(str(s).strip())
    except (TypeError, ValueError):
        return d


def find_gwyddion(custom=""):
    if custom and os.path.exists(custom):
        return custom
    cands = []
    if os.name == "nt":
        for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                cands += [os.path.join(base, "Gwyddion", "bin", "gwyddion.exe")]
                cands += sorted(glob.glob(os.path.join(base, "Gwyddion*", "bin", "gwyddion.exe")), reverse=True)
    elif sys.platform == "darwin":
        cands += ["/Applications/Gwyddion.app"] + sorted(glob.glob("/Applications/Gwyddion*.app"))
    for c in cands:
        if os.path.exists(c):
            return c
    return shutil.which("gwyddion") or ""


class AfmPage:
    key = KEY

    def __init__(self, app):
        self.app = app
        self.busy = None
        self._restyle_pending = False
        self.right = _NoFigure()
        self.st = app.state.setdefault("pages", {}).setdefault(KEY, {})
        self.folder = ""
        self.files = []
        self.img = None              # 原始影像（AIO.Image）
        self.z = None                # 處理後
        self.mask = None
        self.log = []
        self.line = None             # ((c0, r0), (c1, r1)) pixel
        self.rect = None             # (c0, r0, c1, r1)
        self.three = []
        self.result = {}
        self.params = dict(PR.DEFAULTS, **(self.st.get("params") or {}))
        self._press = None
        self._grab = None
        self._drag_rect = None
        self._picking3 = False
        self.boxes = []              # 平台框選：[(種類, c0, r0, c1, r1)]
        self.spans = []              # 自己選的 profile 範圍：[(起 µm, 迄 µm, 種類)]
        self.pair = None
        self.info = {}
        self._build()

    # ================================================================== 主視窗用的介面
    def frames(self):
        return self.left, self.mid, self.rightf

    def restore(self):
        f = self.st.get("folder")
        if f and os.path.isdir(f):
            self.set_folder(f, select=self.st.get("file"))

    def on_show(self):
        pass

    def restyle(self):
        pass

    def plot(self):
        self.reprocess()

    def save_figure(self):
        return self.export_png()

    def export(self):
        return self.export_csv()

    # ================================================================== 版面
    def _build(self):
        app = self.app
        a = T.accent(KEY)
        self.a = a
        # ---------------- 左：檔案
        self.left = tk.Frame(app.left_host, bg=T.CARD)
        head = tk.Frame(self.left, bg=T.CARD)
        head.pack(fill="x")
        row, _ = section_title(head, "AFM 影像", "☰", a["main"])
        row.pack(side="left")
        help_button(head, app, KEY).pack(side="right")
        self.count = Chip(head, "")
        self.count.pack(side="right", padx=(0, 4))
        fr = WrapRow(self.left, bg=T.CARD, padx=4)
        fr.pack(fill="x", pady=(8, 4))
        fr.add(ttk.Button(fr, text="選資料夾", style=f"{KEY}.Small.TButton", command=self.pick_folder))
        fr.add(ttk.Button(fr, text="選檔案", style=f"{KEY}.Small.TButton", command=self.pick_files))
        fr.add(ttk.Button(fr, text="↻", width=3, style=f"{KEY}.Small.TButton", command=lambda: self.set_folder(self.folder)))
        self.folder_lab = fit_label(tk.Label(self.left, text="（還沒有選資料夾）", bg=T.CHIP, fg=T.MUTED, font=T.font(9),
                                             anchor="w", justify="left", padx=8, pady=4), 18)
        self.folder_lab.pack(fill="x", pady=(0, 4))
        self.only_h = tk.BooleanVar(value=self.st.get("only_height", True))
        ttk.Checkbutton(self.left, text="只顯示高度（Z Height）", variable=self.only_h, style=f"{KEY}.TCheckbutton",
                        command=self.refresh_list).pack(anchor="w")
        lf = tk.Frame(self.left, bg=T.CARD)
        lf.pack(fill="both", expand=True, pady=(4, 0))
        self.tree = ttk.Treeview(lf, columns=("name", "info"), show="headings", selectmode="browse",
                                 style=f"{KEY}.Treeview", height=4)
        self.tree.heading("name", text="檔案")
        self.tree.heading("info", text="通道")
        self.tree.column("name", width=T.px(150), anchor="w", stretch=True)
        self.tree.column("info", width=T.px(90), anchor="w")
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_pick())
        self.info_lab = fit_label(tk.Label(self.left, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                           justify="left"), 16)
        self.info_lab.pack(fill="x", pady=(6, 0))
        gb = WrapRow(self.left, bg=T.CARD, padx=4)
        gb.pack(fill="x", pady=(6, 0))
        gb.add(ttk.Button(gb, text="在 Gwyddion 開啟", style=f"{KEY}.Ghost.TButton", command=self.open_gwyddion))
        gb.add(ttk.Button(gb, text="（處理後的）", style=f"{KEY}.Small.TButton", command=lambda: self.open_gwyddion(True)))

        # ---------------- 中：處理與量測
        self.mid = tk.Frame(app.mid_host, bg=T.CARD)
        sf = ScrollFrame(self.mid, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        b = sf.body
        row2, _ = section_title(b, "校正（對照 Gwyddion）", "⚙", a["main"])
        row2.pack(fill="x")
        self.vars = {}
        self._combo(b, "平面校正", "level", LEVELS)
        self.three_btn = ttk.Button(b, text="在影像上點三點", style=f"{KEY}.Small.TButton", command=self.start_three)
        self.three_btn.pack(anchor="w", padx=(T.px(86), 0))
        self._combo(b, "逐行校正", "rows", ROWS)
        self._combo(b, "遮罩", "mask", MASKS)
        g = tk.Frame(b, bg=T.CARD)
        g.pack(fill="x", padx=(T.px(86), 0))
        tk.Label(g, text="門檻 nm", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.thr_var = tk.StringVar(value="" if self.params.get("mask_thr") is None else f"{self.params['mask_thr']:g}")
        e = ttk.Entry(g, textvariable=self.thr_var, width=6)
        e.pack(side="left", padx=4)
        e.bind("<Return>", lambda ev: self.reprocess())
        tk.Label(g, text="外擴 px", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.grow_var = tk.StringVar(value=str(self.params.get("mask_grow", 2)))
        e2 = ttk.Entry(g, textvariable=self.grow_var, width=4)
        e2.pack(side="left", padx=4)
        e2.bind("<Return>", lambda ev: self.reprocess())
        self.inv_var = tk.BooleanVar(value=bool(self.params.get("mask_invert")))
        ttk.Checkbutton(b, text="遮罩反過來（量洞、蝕刻的地方）", variable=self.inv_var, style=f"{KEY}.TCheckbutton",
                        command=self.reprocess).pack(anchor="w", padx=(T.px(86), 0))
        self.scar_var = tk.BooleanVar(value=bool(self.params.get("scars")))
        ttk.Checkbutton(b, text="去刮痕（Remove scars）", variable=self.scar_var, style=f"{KEY}.TCheckbutton",
                        command=self.reprocess).pack(anchor="w", pady=(4, 0))
        self._combo(b, "歸零", "zero", ZEROS)
        self.log_lab = fit_label(tk.Label(b, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                          padx=8, pady=4), 16)
        self.log_lab.pack(fill="x", pady=(6, 0))
        row3, _ = section_title(b, "量測", "📏", a["main"])
        row3.pack(fill="x", pady=(12, 0))
        self.meas_var = tk.StringVar(value=self.st.get("meas", "line") if self.st.get("meas") in ("line", "boxes", "rect")
                                     else "line")
        mr = WrapRow(b, bg=T.CARD, padx=4)
        mr.pack(fill="x")
        for k, t in (("line", "Line profile"), ("boxes", "平台框選（高度差）"), ("rect", "區域直方圖")):
            mr.add(ttk.Radiobutton(mr, text=t, value=k, variable=self.meas_var, style=f"{KEY}.TRadiobutton",
                                   command=self._meas_changed))
        self.meas_host = tk.Frame(b, bg=T.CARD)
        self.meas_host.pack(fill="x")
        # ---- Line profile 的選項
        lf = self.line_frame = tk.Frame(self.meas_host, bg=T.CARD)
        self._hint(lf, "在影像上拖一條線；拖兩端的圓點可以拉長、縮短、轉方向，拖線的中間可以平移；"
                       "點一下影像後方向鍵可以微調（Shift = 5 pixel）。")
        wr = tk.Frame(lf, bg=T.CARD)
        wr.pack(fill="x", pady=(2, 0))
        tk.Label(wr, text="線寬（取平均）", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.width_var = tk.IntVar(value=int(self.st.get("width", 5)))
        ttk.Spinbox(wr, from_=1, to=51, textvariable=self.width_var, width=4, command=self.measure).pack(side="left", padx=4)
        tk.Label(wr, text="pixel", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left")
        ep = tk.Frame(lf, bg=T.CARD)
        ep.pack(fill="x", pady=(4, 0))
        self.end_vars = []
        for i, t in enumerate(("起點 x", "y", "終點 x", "y")):
            tk.Label(ep, text=t, bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=i // 2, column=(i % 2) * 2, sticky="w",
                                                                             padx=(0, 3))
            v = tk.StringVar()
            e = ttk.Entry(ep, textvariable=v, width=8)
            e.grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="w", pady=1, padx=(0, 8))
            e.bind("<Return>", lambda ev: self._read_ends())
            e.bind("<FocusOut>", lambda ev: self._read_ends())
            self.end_vars.append(v)
        tk.Label(ep, text="µm", bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=0, column=4, sticky="w")
        lb = WrapRow(lf, bg=T.CARD, padx=4)
        lb.pack(fill="x", pady=(2, 0))
        lb.add(ttk.Button(lb, text="↔ 水平", style=f"{KEY}.Small.TButton", command=lambda: self._snap_line("h")))
        lb.add(ttk.Button(lb, text="↕ 垂直", style=f"{KEY}.Small.TButton", command=lambda: self._snap_line("v")))
        lb.add(ttk.Button(lb, text="⇤ 延長到邊", style=f"{KEY}.Small.TButton", command=lambda: self._snap_line("extend")))
        g = tk.Frame(lf, bg=T.CARD)
        g.pack(fill="x", pady=(6, 0))
        tk.Label(g, text="台階判斷", bg=T.CARD, font=T.font(9)).grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.step_method = tk.StringVar(value=dict(STEP_METHODS).get(self.st.get("step_method", "baseline"),
                                                                     STEP_METHODS[0][1]))
        cb = ttk.Combobox(g, textvariable=self.step_method, values=[t for _, t in STEP_METHODS], state="readonly", width=22)
        cb.grid(row=0, column=1, sticky="we")
        cb.bind("<<ComboboxSelected>>", lambda e: self._method_changed())
        tk.Label(g, text="邊緣不算", bg=T.CARD, font=T.font(9)).grid(row=1, column=0, sticky="w", padx=(0, 6))
        mf = tk.Frame(g, bg=T.CARD)
        mf.grid(row=1, column=1, sticky="w")
        self.margin_var = tk.StringVar(value=self.st.get("margin", ""))
        e = ttk.Entry(mf, textvariable=self.margin_var, width=6)
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self.measure())
        e.bind("<FocusOut>", lambda ev: self.measure())
        self.margin_lab = tk.Label(mf, text="µm（空白 = 自動）", bg=T.CARD, fg=T.MUTED, font=T.font(9))
        self.margin_lab.pack(side="left", padx=4)
        tk.Label(g, text="平台高度取", bg=T.CARD, font=T.font(9)).grid(row=2, column=0, sticky="w", padx=(0, 6))
        self.stat_var = tk.StringVar(value="中位數" if self.st.get("stat", "median") == "median" else "平均")
        cs = ttk.Combobox(g, textvariable=self.stat_var, values=["中位數", "平均"], state="readonly", width=8)
        cs.grid(row=2, column=1, sticky="w")
        cs.bind("<<ComboboxSelected>>", lambda e: self.measure())
        self.manual_frame = tk.Frame(lf, bg=T.SUBTLE, padx=6, pady=4)
        mr2 = WrapRow(self.manual_frame, bg=T.SUBTLE, padx=4)
        mr2.pack(fill="x")
        mr2.add(tk.Label(mr2, text="在下面的 profile 上拖一段＝", bg=T.SUBTLE, font=T.font(9)))
        self.span_kind = tk.StringVar(value="sub")
        for k, t in (("sub", "基板"), ("top", "flake 頂")):
            mr2.add(ttk.Radiobutton(mr2, text=t, value=k, variable=self.span_kind, style=f"{KEY}.TRadiobutton"))
        mr2.add(ttk.Button(mr2, text="清除範圍", style=f"{KEY}.Small.TButton", command=self.clear_spans))
        self._hint(self.manual_frame, "基板可以選好幾段（flake 左右兩邊各一段最好：會擬合一條直線把兩邊拉平）。", bg=T.SUBTLE)
        self.flat_var = tk.BooleanVar(value=bool(self.st.get("flat", True)))
        ttk.Checkbutton(lf, text="profile 扣掉基準線（左右基板拉平再看）", variable=self.flat_var, style=f"{KEY}.TCheckbutton",
                        command=self.measure).pack(anchor="w", pady=(4, 0))
        # ---- 平台框選
        bf = self.box_frame = tk.Frame(self.meas_host, bg=T.CARD)
        self._hint(bf, "在影像上拖拉畫框：基板框（藍）在 flake 旁邊框幾塊乾淨的基板（左右、上下各一塊最好），"
                       "flake 框（紅）框在要量的那一層上。高度 = flake 框 − 基板框（每一框都是幾百個點的平均，比一條線準）。")
        br = WrapRow(bf, bg=T.CARD, padx=4)
        br.pack(fill="x")
        br.add(tk.Label(br, text="下一個框：", bg=T.CARD, font=T.font(9)))
        self.box_kind = tk.StringVar(value="sub")
        for k, t in (("sub", "基板"), ("top", "flake")):
            br.add(ttk.Radiobutton(br, text=t, value=k, variable=self.box_kind, style=f"{KEY}.TRadiobutton"))
        br.add(ttk.Button(br, text="刪最後一個", style=f"{KEY}.Small.TButton", command=self.undo_box))
        br.add(ttk.Button(br, text="全部清除", style=f"{KEY}.Small.TButton", command=self.clear_boxes))
        self.box_level = tk.BooleanVar(value=bool(self.st.get("box_level", True)))
        ttk.Checkbutton(bf, text="用基板框擬合平面（去傾斜；要兩個以上基板框）", variable=self.box_level,
                        style=f"{KEY}.TCheckbutton", command=self.measure).pack(anchor="w", pady=(4, 0))
        # ---- 區域直方圖
        rf = self.rect_frame = tk.Frame(self.meas_host, bg=T.CARD)
        self._hint(rf, "在影像上框一塊（同時有基板和 flake）：高度分成兩群，兩個峰相減 = 厚度；也會算基板的 Ra、Rq。")
        # ---- 共同
        self.pair_var = tk.BooleanVar(value=bool(self.st.get("pair", True)))
        self.pair_chk = ttk.Checkbutton(b, text="同時量另一個方向（Forward / Backward）取平均", variable=self.pair_var,
                                        style=f"{KEY}.TCheckbutton", command=self.measure)
        self.pair_chk.pack(anchor="w", pady=(6, 0))
        self.res_box = tk.Frame(b, bg=T.SUBTLE, padx=10, pady=8)
        self.res_box.pack(fill="x", pady=(8, 0))
        self.res_big = tk.Label(self.res_box, text="選一個 AFM 檔", bg=T.SUBTLE, fg=a["text"], font=T.font(16, "bold"),
                                anchor="w")
        self.res_big.pack(fill="x")
        self.res_small = fit_label(tk.Label(self.res_box, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9), anchor="w",
                                            justify="left"), 16)
        self.res_small.pack(fill="x")
        self.res_warn = fit_label(tk.Label(self.res_box, text="", bg=T.SUBTLE, fg=T.WARNING, font=T.font(9), anchor="w",
                                           justify="left"), 16)
        self.res_warn.pack(fill="x")
        self._show_meas_frame()
        ob = WrapRow(b, bg=T.CARD, padx=4)
        ob.pack(fill="x", pady=(10, 0))
        ob.add(ttk.Button(ob, text="✍ 寫入樣品…", style=f"{KEY}.Accent.TButton", command=self.write_sample))
        ob.add(ttk.Button(ob, text="→ 蝕刻精靈…", style=f"{KEY}.Ghost.TButton", command=self.send_etching))
        ob2 = WrapRow(b, bg=T.CARD, padx=4)
        ob2.pack(fill="x", pady=(6, 0))
        ob2.add(ttk.Button(ob2, text="🖼 匯出 PNG", style=f"{KEY}.Small.TButton", command=self.export_png))
        ob2.add(ttk.Button(ob2, text="📄 匯出 CSV", style=f"{KEY}.Small.TButton", command=self.export_csv))

        # ---------------- 右：影像與 profile
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        self.rightf = tk.Frame(app.right_host, bg=T.CARD)
        self.fig = Figure(figsize=(6, 7), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, self.rightf)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.ax_img = self.fig.add_axes([0.11, 0.43, 0.68, 0.53])
        self.ax_cb = self.fig.add_axes([0.82, 0.43, 0.03, 0.53])
        self.ax_pr = self.fig.add_axes([0.13, 0.08, 0.82, 0.26])
        self.canvas.mpl_connect("button_press_event", self._press_ev)
        self.canvas.mpl_connect("motion_notify_event", self._move_ev)
        self.canvas.mpl_connect("button_release_event", self._release_ev)
        tw = self.canvas.get_tk_widget()
        for k, (dc, dr) in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, -1)), ("Down", (0, 1))):
            tw.bind(f"<{k}>", lambda e, dc=dc, dr=dr: self.nudge(dc, dr))
            tw.bind(f"<Shift-{k}>", lambda e, dc=dc, dr=dr: self.nudge(5 * dc, 5 * dr))
        self._empty()

    def _combo(self, parent, label, key, options):
        r = tk.Frame(parent, bg=T.CARD)
        r.pack(fill="x", pady=2)
        tk.Label(r, text=label, bg=T.CARD, fg=T.TEXT, font=T.font(9), width=10, anchor="w").pack(side="left")
        names = [t for _, t in options]
        cur = next((t for k, t in options if k == self.params.get(key)), names[0])
        v = tk.StringVar(value=cur)
        cb = ttk.Combobox(r, textvariable=v, values=names, state="readonly", width=16)
        cb.pack(side="left", fill="x", expand=True)
        cb.bind("<<ComboboxSelected>>", lambda e: self.reprocess())
        self.vars[key] = (v, options)

    def _val(self, key):
        v, options = self.vars[key]
        return next((k for k, t in options if t == v.get()), options[0][0])

    def _empty(self):
        for ax in (self.ax_img, self.ax_pr, self.ax_cb):
            ax.clear()
        self.ax_img.text(0.5, 0.5, "選一個 AFM 檔（Park TIFF / .gwy）", ha="center", va="center",
                         transform=self.ax_img.transAxes, color="#6b7280")
        self.ax_img.set_xticks([])
        self.ax_img.set_yticks([])
        self.ax_cb.set_visible(False)
        self.ax_pr.set_visible(False)
        self.canvas.draw_idle()

    # ================================================================== 檔案
    def pick_folder(self):
        p = filedialog.askdirectory(parent=self.app.root, title="選 AFM 資料夾", initialdir=self.folder or None)
        if p:
            self.set_folder(p)

    def pick_files(self):
        ps = filedialog.askopenfilenames(parent=self.app.root, title="選 AFM 檔",
                                         filetypes=[("AFM", "*.tif *.tiff *.gwy"), ("所有檔案", "*.*")])
        if ps:
            self.set_folder(os.path.dirname(ps[0]), select=ps[0])

    def set_folder(self, folder, select=None):
        if not folder or not os.path.isdir(folder):
            return
        self.folder = folder
        self.st["folder"] = folder
        self.folder_lab.configure(text=folder)
        self.files = []
        for p in AIO.list_files(folder):
            n = AIO.parse_name(p)
            self.files.append({"path": p, "name": os.path.basename(p), "channel": n["channel"], "info": n})
        self.refresh_list(select)
        self.app.save_state_soon()

    def refresh_list(self, select=None):
        self.st["only_height"] = bool(self.only_h.get())
        t = self.tree
        t.delete(*t.get_children())
        shown = 0
        for f in self.files:
            ch = f["channel"].lower()
            if self.only_h.get() and not (("height" in ch or "topo" in ch) or f["path"].lower().endswith(".gwy")):
                continue
            t.insert("", "end", iid=f["path"], values=(f["name"], f["channel"] + (" " + f["info"]["dir"][:1] if f["info"]["dir"] else "")))
            shown += 1
        self.count.configure(text=f"{shown} 個")
        sel = select or self.st.get("file")
        if sel and t.exists(sel):
            t.selection_set(sel)
            t.see(sel)

    def _on_pick(self):
        s = self.tree.selection()
        if s:
            self.open_file(s[0])

    def open_file(self, path):
        try:
            img = AIO.read(path)
        except Exception as e:
            self.app.status(f"讀不了 {os.path.basename(path)}：{e}", "error")
            return None
        same = self.img is not None and self.img.shape == img.shape
        self.img = img
        self.st["file"] = path
        self.line = None
        self.rect = None
        self.three = []
        self.spans = []
        self.pair = None
        if not same:
            self.boxes = []              # 同樣大小的影像（例如同一次掃描的另一個通道）保留框
        n = AIO.parse_name(path)
        meta = img.meta
        info = [f"{img.channel}　{img.shape[1]}×{img.shape[0]} pixel　{img.xreal:g}×{img.yreal:g} µm"]
        if n["sample"]:
            info.append(f"樣品 {n['sample']}　日期 {AIO.date_text(n['date']) or n['date']}" + (f"　#{n['num']}" if n["num"] else ""))
        if meta.get("mode"):
            info.append(f"{meta.get('mode')}　{meta.get('direction', '')}　掃描速度 {meta.get('rate', 0):g} Hz")
        self.info_lab.configure(text="\n".join(info))
        self.reprocess()
        return img

    # ================================================================== 處理
    def current_params(self):
        p = dict(self.params)
        for k in ("level", "rows", "mask", "zero"):
            p[k] = self._val(k)
        p["mask_thr"] = _num(self.thr_var.get())
        g = _num(self.grow_var.get(), 2)
        p["mask_grow"] = int(max(0, g or 0))
        p["mask_invert"] = bool(self.inv_var.get())
        p["scars"] = bool(self.scar_var.get())
        p["three"] = [tuple(q) for q in self.three] if len(self.three) >= 3 else None
        return p

    def reprocess(self):
        if self.img is None:
            return
        p = self.current_params()
        self.params = p
        self.st["params"] = {k: v for k, v in p.items() if k != "three"}
        self.app.save_state_soon()
        self.info = {}
        try:
            self.z, self.mask, self.log = PR.process(self.img.data, p, self.info)
        except Exception as e:
            self.z, self.mask, self.log = self.img.data.copy(), np.zeros(self.img.shape, bool), [f"校正失敗：{e}"]
        self.pair = None                      # 另一個方向的影像（需要時才讀）
        self.log_lab.configure(text="　→　".join(self.log) + self._level_details())
        if self.line is None:
            self.line = self._auto_line()
        self.draw_image()
        self.measure()

    def _level_details(self):
        """平面校正去掉了多少傾斜、逐行校正每一列平均移了多少（讓你知道「傾斜」是怎麼被平均掉的）。"""
        out = []
        sl = PR.plane_slopes(getattr(self, "info", {}), self.img.dx, self.img.dy)
        if sl:
            out.append(f"平面：x 方向 {sl[0]:+.3f}、y 方向 {sl[1]:+.3f} nm/µm（傾斜 {sl[2]:.4f}°），"
                       f"整張 {self.img.xreal:g} µm 差 {abs(sl[0]) * self.img.xreal:.1f} / {abs(sl[1]) * self.img.yreal:.1f} nm")
        offs = (getattr(self, "info", {}) or {}).get("row_offsets")
        if offs is not None and len(offs) and self._val("rows") != "none":
            o = np.asarray(offs) - np.median(offs)
            out.append(f"逐行：每一列平均移動 {np.sqrt(np.mean(o ** 2)):.2f} nm（最多 {np.max(np.abs(o)):.1f} nm）")
        return ("\n" + "\n".join(out)) if out else ""

    def _auto_line(self):
        """預設的 profile：穿過 flake 中間的一條水平線，兩邊都留基板。"""
        ny, nx = self.z.shape
        if self.mask is None or not self.mask.any():
            return ((nx * 0.05, ny / 2), (nx * 0.95, ny / 2))
        rows = self.mask.sum(axis=1)
        cand = np.where(rows >= 0.8 * rows.max())[0]
        r = int(np.median(cand))                  # flake 中間那一列（不要剛好在邊緣）
        return ((nx * 0.03, r + 0.5), (nx * 0.97, r + 0.5))

    def start_three(self):
        if self.img is None:
            return
        self._picking3 = True
        self.three = []
        self.app.status("在影像上點三個基板上的點（定義平面）")

    # ================================================================== 畫
    def draw_image(self):
        if self.z is None:
            return self._empty()
        z = self.z
        ax = self.ax_img
        ax.clear()
        self.ax_cb.clear()
        self.ax_cb.set_visible(True)
        lo, hi = np.percentile(z, [1, 99.5])
        im = ax.imshow(z, cmap="afmhot", origin="upper", extent=(0, self.img.xreal, self.img.yreal, 0), vmin=lo, vmax=hi,
                       interpolation="nearest")
        if self.mask is not None and self.mask.any():
            ax.contour(np.linspace(0, self.img.xreal, z.shape[1]), np.linspace(0, self.img.yreal, z.shape[0]),
                       self.mask.astype(float), [0.5], colors=["#22d3ee"], linewidths=0.6, alpha=0.7)
        self.fig.colorbar(im, cax=self.ax_cb, label=f"高度 ({self.img.unit})")
        ax.set_xlabel("x (µm)", fontsize=8)
        ax.set_ylabel("y (µm)", fontsize=8)
        ax.tick_params(labelsize=7)
        ax.set_title(os.path.basename(self.img.path), fontsize=8, loc="left")
        ax.set_xlim(0, self.img.xreal)
        ax.set_ylim(self.img.yreal, 0)
        self._draw_marks()
        self.canvas.draw_idle()

    def _draw_marks(self):
        from matplotlib.patches import Rectangle
        ax = self.ax_img
        for art in list(ax.lines) + list(ax.patches) + list(ax.texts):
            art.remove()
        dx, dy = self.img.dx, self.img.dy
        mode = self.meas_var.get()
        if mode == "line" and self.line is not None:
            (c0, r0), (c1, r1) = self.line
            w = max(1, int(self.width_var.get() or 1))
            if w > 1:                               # 線寬範圍（取平均的那一條帶子）
                L = np.hypot(c1 - c0, r1 - r0) or 1
                nc, nr = -(r1 - r0) / L * (w - 1) / 2, (c1 - c0) / L * (w - 1) / 2
                xs = [(c0 + nc) * dx, (c1 + nc) * dx, (c1 - nc) * dx, (c0 - nc) * dx, (c0 + nc) * dx]
                ys = [(r0 + nr) * dy, (r1 + nr) * dy, (r1 - nr) * dy, (r0 - nr) * dy, (r0 + nr) * dy]
                ax.plot(xs, ys, "-", color="#22d3ee", lw=0.6, alpha=0.8)
            ax.plot([c0 * dx, c1 * dx], [r0 * dy, r1 * dy], "-", color="#22d3ee", lw=1.8)
            ax.plot([c0 * dx], [r0 * dy], "o", color="#22d3ee", ms=7, mec="#0e7490")
            ax.plot([c1 * dx], [r1 * dy], "s", color="#22d3ee", ms=6, mec="#0e7490")
            st = (self.result or {}).get("step") or {}
            if st.get("ok") and st.get("d") is not None:             # 線上哪裡算基板（藍）、哪裡算 flake 頂（紅）
                d = st["d"]
                L = d[-1] or 1
                for key, col in (("sub", "#3b82f6"), ("top", "#ef4444")):
                    m = st[key]
                    t = d[m] / L
                    ax.plot((c0 + (c1 - c0) * t) * dx, (r0 + (r1 - r0) * t) * dy, ".", color=col, ms=2.5)
        if mode == "rect" and self.rect is not None:
            c0, r0, c1, r1 = self.rect
            ax.add_patch(Rectangle((min(c0, c1) * dx, min(r0, r1) * dy), abs(c1 - c0) * dx, abs(r1 - r0) * dy,
                                   fill=False, ec="#22d3ee", lw=1.5))
        if mode == "boxes":
            ns = nt = 0
            for kind, c0, r0, c1, r1 in self.boxes:
                col = "#3b82f6" if kind == "sub" else "#ef4444"
                if kind == "sub":
                    ns += 1
                    lab = f"基{ns}"
                else:
                    nt += 1
                    lab = f"F{nt}"
                ax.add_patch(Rectangle((min(c0, c1) * dx, min(r0, r1) * dy), abs(c1 - c0) * dx, abs(r1 - r0) * dy,
                                       fill=False, ec=col, lw=1.6))
                ax.text(min(c0, c1) * dx, min(r0, r1) * dy, lab, color="white", fontsize=7, va="bottom",
                        bbox=dict(fc=col, ec="none", pad=1))
        if self._drag_rect is not None:
            c0, r0, c1, r1 = self._drag_rect
            ax.add_patch(Rectangle((min(c0, c1) * dx, min(r0, r1) * dy), abs(c1 - c0) * dx, abs(r1 - r0) * dy,
                                   fill=False, ec="#facc15", lw=1.2, ls="--"))
        for q in self.three:
            ax.plot([q[0] * dx], [q[1] * dy], "+", color="#4ade80", ms=10, mew=2)

    # ================================================================== 量測
    def _hint(self, parent, text, bg=None):
        lab = fit_label(tk.Label(parent, text=text, bg=bg or T.CARD, fg=T.FAINT, font=T.font(8), anchor="w",
                                 justify="left"), 14)
        lab.pack(fill="x", pady=(1, 2))
        return lab

    def _show_meas_frame(self):
        mode = self.meas_var.get()
        for k, f in (("line", self.line_frame), ("boxes", self.box_frame), ("rect", self.rect_frame)):
            if k == mode:
                f.pack(fill="x")
            else:
                f.pack_forget()
        if self._method() == "manual" and mode == "line":
            self.manual_frame.pack(fill="x", pady=(4, 0))
        else:
            self.manual_frame.pack_forget()

    def _method(self):
        return next((k for k, t in STEP_METHODS if t == self.step_method.get()), "baseline")

    def _method_changed(self):
        self.st["step_method"] = self._method()
        self._show_meas_frame()
        self.measure()

    def _meas_changed(self):
        self.st["meas"] = self.meas_var.get()
        self._show_meas_frame()
        if self.meas_var.get() == "rect" and self.rect is None and self.z is not None:
            ny, nx = self.z.shape
            self.rect = (0, 0, nx - 1, ny - 1)
        if self.z is not None:
            self.draw_image()
            self.measure()

    def clear_spans(self):
        self.spans = []
        self.measure()

    def undo_box(self):
        if self.boxes:
            self.boxes.pop()
            self.draw_image()
            self.measure()

    def clear_boxes(self):
        self.boxes = []
        self.draw_image()
        self.measure()

    def _margin(self):
        v = _num(self.margin_var.get())
        self.st["margin"] = self.margin_var.get().strip()
        return v if v is not None and v >= 0 else None

    def _stat(self):
        return "median" if self.stat_var.get() == "中位數" else "mean"

    def _fill_ends(self):
        if self.line is None or self.img is None:
            return
        (c0, r0), (c1, r1) = self.line
        dx, dy = self.img.dx, self.img.dy
        for v, val in zip(self.end_vars, (c0 * dx, r0 * dy, c1 * dx, r1 * dy)):
            v.set(f"{val:.3f}")

    def _read_ends(self):
        if self.img is None:
            return
        vals = [_num(v.get()) for v in self.end_vars]
        if any(x is None for x in vals):
            return
        dx, dy = self.img.dx, self.img.dy
        new = ((vals[0] / dx, vals[1] / dy), (vals[2] / dx, vals[3] / dy))
        if self.line is None or np.max(np.abs(np.array(new) - np.array(self.line))) > 1e-6:
            self.set_line(new)

    def set_line(self, line):
        """設定 profile 線（pixel：((c0, r0), (c1, r1))），夾在影像裡面。"""
        if self.z is None:
            return
        ny, nx = self.z.shape
        (c0, r0), (c1, r1) = line
        c0, c1 = (float(np.clip(c, 0, nx - 1e-6)) for c in (c0, c1))
        r0, r1 = (float(np.clip(r, 0, ny - 1e-6)) for r in (r0, r1))
        if np.hypot(c1 - c0, r1 - r0) < 2:
            return
        self.line = ((c0, r0), (c1, r1))
        self.spans = [] if self._method() != "manual" else self.spans
        self._draw_marks()
        self.measure()

    def _snap_line(self, how):
        if self.line is None or self.z is None:
            return
        ny, nx = self.z.shape
        (c0, r0), (c1, r1) = self.line
        if how == "h":
            r = (r0 + r1) / 2
            self.set_line(((c0, r), (c1, r)))
        elif how == "v":
            c = (c0 + c1) / 2
            self.set_line(((c, r0), (c, r1)))
        elif how == "extend":
            # 沿著同一個方向延長到影像邊緣
            dc, dr = c1 - c0, r1 - r0
            L = np.hypot(dc, dr) or 1
            uc, ur = dc / L, dr / L
            ts = []
            for t in np.linspace(-3 * max(nx, ny), 3 * max(nx, ny), 6001):
                c, r = c0 + uc * t, r0 + ur * t
                if 0 <= c < nx and 0 <= r < ny:
                    ts.append(t)
            if ts:
                self.set_line(((c0 + uc * min(ts), r0 + ur * min(ts)), (c0 + uc * max(ts), r0 + ur * max(ts))))

    def nudge(self, dc, dr):
        if self.meas_var.get() != "line" or self.line is None:
            return
        (c0, r0), (c1, r1) = self.line
        self.set_line(((c0 + dc, r0 + dr), (c1 + dc, r1 + dr)))

    def _measure_z(self, z, mask=None):
        """在一張影像上量（給目前這張和另一個方向的那張共用）。"""
        mode = self.meas_var.get()
        if mode == "line" and self.line is not None:
            d, v = M.profile(z, self.line[0], self.line[1], int(self.width_var.get() or 1), self.img.dx, self.img.dy)
            spans = self.spans if (self._method() == "manual" and self.spans) else None
            method = "common" if self._method() == "common" else "baseline"
            st = M.profile_step(d, v, method, self._margin(), spans, self._stat())
            return {"profile": (d, v), "step": st}
        if mode == "boxes":
            return {"boxes": M.box_step(z, self.boxes, self.img.dx, self.img.dy, bool(self.box_level.get()), self._stat())}
        region = None
        if self.rect is not None:
            c0, r0, c1, r1 = self.rect
            region = M.rect_mask(z.shape, c0, r0, c1, r1)
        ht = M.histogram_thickness(z, region)
        msk = mask if mask is not None else np.zeros(z.shape, bool)
        sub = (region & ~msk) if region is not None else ~msk
        return {"hist": ht, "rough": M.roughness(z, sub if sub.any() else region)}

    def _pair(self):
        """另一個方向的掃描（同樣的校正參數）。"""
        if not self.pair_var.get() or self.img is None:
            return None
        if self.pair is not None:
            return self.pair
        pp = AIO.partner_path(self.img.path)
        if not pp:
            return None
        try:
            im2 = AIO.read(pp)
            if im2.shape != self.img.shape:
                return None
            z2, m2, _ = PR.process(im2.data, self.params)
        except Exception:
            return None
        self.pair = (pp, z2, m2)
        return self.pair

    def measure(self):
        if self.z is None:
            return None
        self.st.update(width=int(self.width_var.get() or 1), flat=bool(self.flat_var.get()), stat=self._stat(),
                       box_level=bool(self.box_level.get()), pair=bool(self.pair_var.get()))
        res = self._measure_z(self.z, self.mask)
        pr = self._pair()
        if pr is not None:
            res["pair"] = (pr[0], self._measure_z(pr[1], pr[2]))
        self.result = res
        self._fill_ends()
        self._draw_marks()
        self._draw_bottom()
        self._show_result()
        self.canvas.draw_idle()
        return res

    def _draw_bottom(self):
        ax = self.ax_pr
        ax.clear()
        ax.set_visible(True)
        res = self.result
        unit = self.img.unit
        if "step" in res:
            d, v = res["profile"]
            st = res["step"]
            flat = bool(self.flat_var.get()) and st.get("ok")
            y = v - st["base"] if flat else v
            ax.plot(d, y, color=self.a["main"], lw=1.2, zorder=3)
            if st.get("ok"):
                if not flat:
                    ax.plot(d, st["base"], "--", color="#6b7280", lw=1, zorder=2)
                for key, col in (("sub", "#2563eb"), ("top", "#dc2626")):
                    m = st[key]
                    ax.plot(d[m], y[m], ".", ms=3, color=col, zorder=4)
                ex = st["excl"]
                for i0, i1 in M._runs(ex):
                    ax.axvspan(d[i0], d[i1], color="#e5e7eb", alpha=0.6, lw=0, zorder=1)
                if flat:
                    s0 = float(np.median(y[st["sub"]]) if st.get("stat") == "median" else np.mean(y[st["sub"]]))
                    hs = s0 + st["h"]
                    xm = float(np.median(d[st["top"]]))
                    ax.axhline(s0, color="#2563eb", lw=0.8, ls=":")
                    ax.axhline(hs, color="#dc2626", lw=0.8, ls=":")
                    ax.annotate("", xy=(xm, hs), xytext=(xm, s0), arrowprops=dict(arrowstyle="<->", color="#111827", lw=0.8))
                    ax.text(xm, (s0 + hs) / 2, f" {abs(st['h']):.2f} {unit}", fontsize=8, va="center")
            for a_, b_, kind in (self.spans if self._method() == "manual" else []):
                ax.axvspan(min(a_, b_), max(a_, b_), color="#bfdbfe" if kind == "sub" else "#fecaca", alpha=0.5, lw=0,
                           zorder=0)
            ax.set_xlabel("距離 (µm)", fontsize=8)
            ax.set_ylabel(f"高度 ({unit})" + ("，扣掉基準線" if flat else ""), fontsize=8)
        elif "boxes" in res:
            bx = res["boxes"]
            if bx.get("ok"):
                zl = bx["zl"]
                lo, hi = np.percentile(zl[bx["sub"] | bx["top"]], [0.5, 99.5])
                bins = np.linspace(lo, hi, 120)
                ax.hist(zl[bx["sub"]], bins, color="#3b82f6", alpha=0.7, label="基板框")
                ax.hist(zl[bx["top"]], bins, color="#ef4444", alpha=0.7, label="flake 框")
                ax.axvline(0, color="#1e3a8a", lw=0.8, ls=":")
                ax.axvline(bx["h"], color="#7f1d1d", lw=0.8, ls=":")
                ax.legend(fontsize=7, loc="upper center")
            else:
                ax.text(0.5, 0.5, bx.get("reason") or "", ha="center", va="center", transform=ax.transAxes, fontsize=8,
                        color="#6b7280")
            ax.set_xlabel(f"高度（扣掉基板平面）({unit})", fontsize=8)
            ax.set_ylabel("pixel 數", fontsize=8)
        else:
            ht = res["hist"]
            if ht.get("hist") is not None:
                e = ht["edges"]
                ax.bar((e[:-1] + e[1:]) / 2, ht["hist"], width=np.diff(e), color=self.a["main"], alpha=0.8)
                if ht["ok"]:
                    ax.axvline(ht["low"], color="#2563eb", lw=1)
                    ax.axvline(ht["high"], color="#dc2626", lw=1)
            ax.set_xlabel(f"高度 ({unit})", fontsize=8)
            ax.set_ylabel("pixel 數", fontsize=8)
        ax.tick_params(labelsize=7)

    def _value_of(self, res):
        """一次量測 → (厚度, 方法)。"""
        if "step" in res:
            st = res["step"]
            return (abs(st["h"]), "台階") if st.get("ok") else (None, "")
        if "boxes" in res:
            bx = res["boxes"]
            return (abs(bx["h"]), "平台框選") if bx.get("ok") else (None, "")
        ht = res.get("hist") or {}
        return (float(ht["thickness"]), "直方圖") if ht.get("ok") else (None, "")

    def thickness(self):
        """目前的厚度（有另一個方向就取平均）。"""
        res = self.result or {}
        t, how = self._value_of(res)
        if t is None:
            return None, ""
        if "pair" in res:
            t2, _ = self._value_of(res["pair"][1])
            if t2 is not None:
                return (t + t2) / 2, how + "（正反方向平均）"
        return t, how

    def _show_result(self):
        res = self.result
        unit = self.img.unit
        lines, warn = [], []
        if "step" in res:
            st = res["step"]
            if st.get("ok"):
                mu = {"baseline": "兩側基板拉成水平", "common": "兩個平台 + 共同斜率"}.get(st.get("method_used"), "")
                lines.append(f"台階 {abs(st['h']):.2f} ± {st['s_h']:.2f} {unit}（{mu}{'，自己選的範圍' if st['manual'] else ''}）")
                lines.append(f"沿著線的傾斜 {st['slope']:+.3f} nm/µm（{st['angle']:+.4f}°）已扣掉："
                             f"線長 {st['d'][-1]:.1f} µm 差 {abs(st['slope']) * st['d'][-1]:.1f} {unit}")
                if st.get("two_sided"):
                    raw_l = np.median(st["v"][st["left"]])
                    raw_r = np.median(st["v"][st["right"]])
                    lines.append(f"左右基板：扣掉前差 {raw_l - raw_r:+.2f} {unit} → 扣掉後 0")
                lines.append(f"左邊緣 {st['h_left']:.2f}、右邊緣 {st['h_right']:.2f} {unit}"
                             f"（頂面本身的斜率 {st['top_slope']:+.3f} nm/µm）")
                lines.append(f"基板 {st['n_sub']} 點（起伏 {st['rms_sub']:.2f}）、頂 {st['n_top']} 點（起伏 {st['rms_top']:.2f}）；"
                             f"邊緣各 {st['margin']:.2f} µm 不算")
                if abs(st["h_left"] - st["h_right"]) > max(3 * st["s_h"], 0.5):
                    warn.append(f"左右邊緣差 {abs(st['h_left'] - st['h_right']):.2f} {unit}：頂面不平（可能是楔形、氣泡、殘膠，"
                                "或校正沒有去乾淨），可以換位置、或用平台框選比較")
            if st.get("reason"):
                warn.append(st["reason"])
            self.margin_lab.configure(text=f"µm（空白 = 自動：{st.get('margin', 0):.2f}）")
        elif "boxes" in res:
            bx = res["boxes"]
            if bx.get("ok"):
                lines.append(f"高度差 {abs(bx['h']):.2f} ± {bx['s_h']:.2f} {unit}（flake 框 − 基板框）")
                if bx["planar"]:
                    lines.append(f"基板平面：x {bx['slope_x']:+.3f}、y {bx['slope_y']:+.3f} nm/µm（已扣掉）；"
                                 f"基板框之間差 {bx['spread']:.2f} {unit}")
                for it in bx["boxes"]:
                    nm = "基板" if it["kind"] != "top" else "flake"
                    lines.append(f"　{nm}框：{it['h']:+.2f} {unit}（起伏 {it['std']:.2f}，{it['n']} 點）")
                if bx["spread"] > max(2 * bx["s_h"], 0.5):
                    warn.append(f"基板框之間差 {bx['spread']:.2f} {unit}：基板不平或有殘膠，換一塊乾淨的基板框")
            if bx.get("reason"):
                warn.append(bx["reason"])
        else:
            ht = res.get("hist") or {}
            if ht.get("ok"):
                lines.append(f"直方圖厚度 {ht['thickness']:.2f} {unit}（flake 佔 {ht['frac'] * 100:.0f}%）")
            elif ht.get("reason"):
                warn.append(ht["reason"])
            ro = res.get("rough") or {}
            if ro.get("n"):
                lines.append(f"粗糙度（基板）Ra {ro['Ra']:.2f}、Rq {ro['Rq']:.2f} {unit}")
        if "pair" in res:
            t1, _ = self._value_of(res)
            t2, _ = self._value_of(res["pair"][1])
            if t1 is not None and t2 is not None:
                nm = os.path.basename(res["pair"][0])
                lines.append(f"另一個方向（{'Backward' if 'Backward' in nm else 'Forward'}）{t2:.2f} {unit}，平均 {(t1 + t2) / 2:.2f}"
                             f"（差 {abs(t1 - t2):.2f}）")
                if abs(t1 - t2) > max(1.0, 0.03 * max(t1, t2)):
                    warn.append("正反方向差很多：可能是回饋太慢（掃描速度太快 / 增益太低），邊緣會被拖長")
        t, how = self.thickness()
        self.res_big.configure(text=f"{t:.2f} {unit}" if t is not None else "—")
        self.res_small.configure(text="\n".join(lines))
        self.res_warn.configure(text="\n".join("⚠ " + w for w in warn))

    # ---- 滑鼠
    def _ev_px(self, e):
        if e.inaxes is not self.ax_img or self.img is None or e.xdata is None:
            return None
        return (e.xdata / self.img.dx, e.ydata / self.img.dy)

    def _screen(self, c, r):
        return self.ax_img.transData.transform((c * self.img.dx, r * self.img.dy))

    def _press_ev(self, e):
        try:
            self.canvas.get_tk_widget().focus_set()
        except tk.TclError:
            pass
        if e.inaxes is self.ax_pr and self._method() == "manual" and self.meas_var.get() == "line" and e.xdata is not None:
            self._span0 = e.xdata
            return
        q = self._ev_px(e)
        if q is None:
            return
        if self._picking3:
            self.three.append(q)
            self._draw_marks()
            self.canvas.draw_idle()
            if len(self.three) >= 3:
                self._picking3 = False
                self.vars["level"][0].set(dict(LEVELS)["three"])
                self.reprocess()
            return
        mode = self.meas_var.get()
        self._grab = None
        if mode == "line" and self.line is not None:
            (c0, r0), (c1, r1) = self.line
            p0, p1 = self._screen(c0, r0), self._screen(c1, r1)
            ex, ey = e.x, e.y
            if np.hypot(ex - p0[0], ey - p0[1]) < 10:
                self._grab = ("end", 0)
            elif np.hypot(ex - p1[0], ey - p1[1]) < 10:
                self._grab = ("end", 1)
            else:
                ab = p1 - p0
                t = np.clip(((ex - p0[0]) * ab[0] + (ey - p0[1]) * ab[1]) / (ab @ ab or 1), 0, 1)
                if np.hypot(ex - (p0[0] + t * ab[0]), ey - (p0[1] + t * ab[1])) < 7:
                    self._grab = ("move", self.line, q)
        self._press = q

    def _move_ev(self, e):
        if self._press is None:
            return
        q = self._ev_px(e)
        if q is None:
            return
        mode = self.meas_var.get()
        if mode == "line":
            g = self._grab
            if g and g[0] == "end":
                ends = list(self.line)
                ends[g[1]] = q
                self.line = tuple(ends)
            elif g and g[0] == "move":
                (c0, r0), (c1, r1) = g[1]
                dc, dr = q[0] - g[2][0], q[1] - g[2][1]
                self.line = ((c0 + dc, r0 + dr), (c1 + dc, r1 + dr))
            else:
                self.line = (self._press, q)
        elif mode == "boxes":
            self._drag_rect = (self._press[0], self._press[1], q[0], q[1])
        else:
            self.rect = (self._press[0], self._press[1], q[0], q[1])
        self._draw_marks()
        self.canvas.draw_idle()

    def _release_ev(self, e):
        if getattr(self, "_span0", None) is not None:
            if e.xdata is not None and abs(e.xdata - self._span0) > 0:
                self.spans = list(getattr(self, "spans", []) or []) + [(self._span0, e.xdata, self.span_kind.get())]
            self._span0 = None
            self.measure()
            return
        if self._press is None:
            return
        q = self._ev_px(e)
        p0 = self._press
        self._press = None
        g, self._grab = self._grab, None
        mode = self.meas_var.get()
        moved = q is not None and np.hypot(q[0] - p0[0], q[1] - p0[1]) > 1.5
        if mode == "line":
            if g is not None:
                self.set_line(self.line)              # 拉端點 / 平移：夾在影像裡、重新量
                return
            if moved:
                self.spans = []
                self.set_line((p0, q))
                return
        elif mode == "boxes":
            self._drag_rect = None
            if moved:
                self.boxes.append((self.box_kind.get(), p0[0], p0[1], q[0], q[1]))
                if self.box_kind.get() == "sub" and sum(1 for b in self.boxes if b[0] == "sub") >= 2 and \
                        not any(b[0] == "top" for b in self.boxes):
                    self.box_kind.set("top")          # 基板框夠了：下一個換 flake 框
        elif moved:
            self.rect = (p0[0], p0[1], q[0], q[1])
        self.draw_image()
        self.measure()

    # ================================================================== 輸出
    def _base(self):
        return os.path.splitext(os.path.basename(self.img.path))[0] if self.img else "afm"

    def _out_dir(self):
        d = os.path.join(str(S.output_root(self.app.settings)), "AFM")
        os.makedirs(d, exist_ok=True)
        return d

    def export_png(self, path=None):
        if self.img is None:
            self.app.status("先選一個 AFM 檔", "warn")
            return None
        path = path or os.path.join(self._out_dir(), self._base() + "_分析.png")
        self.fig.savefig(path, dpi=200)
        self.app.status(f"已存圖：{path}", "ok", open_path=os.path.dirname(path))
        return path

    def export_csv(self, path=None):
        if self.img is None:
            self.app.status("先選一個 AFM 檔", "warn")
            return None
        path = path or os.path.join(self._out_dir(), self._base() + "_profile.csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            prof = self.result.get("profile")
            if prof is not None:
                w.writerow([f"距離 (µm)", f"高度 ({self.img.unit})"])
                for d, v in zip(*prof):
                    w.writerow([f"{d:.5f}", f"{v:.4f}"])
            else:
                ht = self.result.get("hist") or {}
                w.writerow([f"高度 ({self.img.unit})", "pixel 數"])
                if ht.get("hist") is not None:
                    e = ht["edges"]
                    for c, n in zip((e[:-1] + e[1:]) / 2, ht["hist"]):
                        w.writerow([f"{c:.4f}", int(n)])
            w.writerow([])
            t, how = self.thickness()
            w.writerow(["厚度", "" if t is None else f"{t:.3f}", how])
            w.writerow(["處理", " → ".join(self.log)])
            for line in (self.res_small.cget("text") + "\n" + self.res_warn.cget("text")).splitlines():
                if line.strip():
                    w.writerow(["細節", line.strip()])
        self.app.status(f"已匯出：{path}", "ok", open_path=os.path.dirname(path))
        return path

    def open_gwyddion(self, processed=False):
        if self.img is None:
            self.app.status("先選一個 AFM 檔", "warn")
            return None
        path = self.img.path
        if processed and self.z is not None:
            path = os.path.join(self._out_dir(), self._base() + "_處理後.gwy")
            AIO.write_gwy(path, AIO.Image(self.z, self.img.xreal, self.img.yreal, self.img.unit, self.img.channel))
        exe = find_gwyddion(self.st.get("gwyddion", ""))
        if not exe:
            if not messagebox.askyesno("在 Gwyddion 開啟", "找不到 Gwyddion。要自己指定程式位置嗎？\n"
                                                         "（Windows：gwyddion.exe；Mac：Gwyddion.app）", parent=self.app.root):
                return None
            exe = filedialog.askopenfilename(parent=self.app.root, title="選 Gwyddion 的程式")
            if not exe:
                return None
            self.st["gwyddion"] = exe
            self.app.save_state_soon()
        try:
            if sys.platform == "darwin" and exe.endswith(".app"):
                subprocess.Popen(["open", "-a", exe, path])
            else:
                subprocess.Popen([exe, path])
        except OSError as e:
            self.app.status(f"Gwyddion 開不了：{e}", "error")
            return None
        self.app.status(f"用 Gwyddion 開啟：{os.path.basename(path)}", "ok")
        return path

    def write_sample(self):
        if self.img is None:
            self.app.status("先選一個 AFM 檔", "warn")
            return None
        return WriteSampleDialog(self)

    def send_etching(self):
        if self.img is None:
            self.app.status("先選一個 AFM 檔", "warn")
            return None
        return SendEtchDialog(self)


def _find(w, cls, depth=0):
    """找開著的視窗（例如蝕刻精靈；它的上層是紀錄表的框，不是主視窗）。"""
    if isinstance(w, cls):
        try:
            if w.winfo_exists():
                return w
        except tk.TclError:
            return None
    if depth > 12:
        return None
    try:
        kids = w.winfo_children()
    except tk.TclError:
        return None
    for c in kids:
        r = _find(c, cls, depth + 1)
        if r is not None:
            return r
    return None


# ---------------------------------------------------------------------------
class WriteSampleDialog(tk.Toplevel):
    """厚度 → 樣品紀錄的 AFM 那一步（同一天已經有 AFM 就更新，沒有就新增）。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.page = page
        app = page.app
        self.title("寫入樣品")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(app.root)
        fit_window(self, T.px(480), T.px(380), T.px_min(400), T.px_min(320))
        n = AIO.parse_name(page.img.path)
        t, how = page.thickness()
        sp = app.page("Samples")
        self.sp = sp
        samples = [s for s in (sp.lib.samples if sp.lib else [])]
        self.samples = samples
        tk.Label(self, text="把量到的厚度寫進樣品紀錄（AFM 那一步）", bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"),
                 anchor="w").pack(fill="x")
        g = tk.Frame(self, bg=T.CARD)
        g.pack(fill="x", pady=8)
        labels = [s["label"] for s in samples]
        self.s_var = tk.StringVar(value=n["sample"] if n["sample"] in labels else (labels[0] if labels else ""))
        self.d_var = tk.StringVar(value=AIO.date_text(n["date"]) or "")
        self.m_var = tk.StringVar(value=page.st.get("material", "hBN"))
        self.v_var = tk.StringVar(value="" if t is None else f"{t:.2f}")
        rows = [("樣品", ttk.Combobox(g, textvariable=self.s_var, values=labels, width=16)),
                ("日期", ttk.Entry(g, textvariable=self.d_var, width=16)),
                ("材料", ttk.Combobox(g, textvariable=self.m_var, values=["hBN", "graphene", "graphite", "Bi", "TaS2", "其他"],
                                    width=16)),
                ("厚度 nm", ttk.Entry(g, textvariable=self.v_var, width=16))]
        for i, (t_, w) in enumerate(rows):
            tk.Label(g, text=t_, bg=T.CARD, width=8, anchor="w").grid(row=i, column=0, sticky="w", pady=2)
            w.grid(row=i, column=1, sticky="w", pady=2)
        tk.Label(self, text=f"樣品編號和日期是從檔名（{os.path.basename(page.img.path)}）讀的，可以改。"
                            f"厚度預設 = {how or '—'}。hBN 寫進「hBN 厚度」，其他材料寫進「其他厚度」。",
                 bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left", wraplength=T.px(440)).pack(fill="x")
        r = tk.Frame(self, bg=T.CARD)
        r.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(r, text="寫入", style=f"{KEY}.Accent.TButton", command=self.ok).pack(side="right")
        ttk.Button(r, text="取消", style="Neutral.Ghost.TButton", command=self.destroy).pack(side="right", padx=6)
        if sp.lib is None:
            sp.rescan()

    def ok(self):
        from ..fab import edit as ED
        sp = self.sp
        s = next((x for x in (sp.lib.samples if sp.lib else []) if x["label"] == self.s_var.get().strip()), None)
        v = _num(self.v_var.get())
        if s is None or v is None:
            messagebox.showinfo("寫入樣品", "選一個樣品、填厚度", parent=self)
            return
        rec = copy.deepcopy(sp.lib.preview(s))
        date = self.d_var.get().strip()
        mat = self.m_var.get().strip() or "hBN"
        self.page.st["material"] = mat
        st = next((x for x in rec.get("steps", []) if x.get("kind") == "afm" and (x.get("date") or "") == date), None)
        new = st is None
        if new:
            st = ED.new_step("afm", rec)
            st["date"] = date
        params = st.setdefault("params", {})
        if mat.lower() == "hbn":
            params["hbn_nm"] = round(v, 2)
        else:
            old = str(params.get("x_其他厚度") or "").strip()
            add = f"{mat} {v:.2f} nm"
            params["x_其他厚度"] = f"{old}; {add}" if old else add
        st.setdefault("notes", "")
        src = f"AFM {os.path.basename(self.page.img.path)}"
        st["notes"] = (st["notes"] + "\n" if st["notes"] else "") + f"{src}：{mat} {v:.2f} nm（Magic Tool AFM）"
        if new:
            ED.insert_step(rec, st, None, sp.user())
        else:
            ED.update_step(rec, st["id"], st, sp.user())
        sp.commit(s, rec, f"{s['label']}：AFM {mat} {v:.2f} nm 已寫入")
        self.page.app.status(f"已寫入樣品 {s['label']}：{mat} {v:.2f} nm（{date or '沒有日期'}）", "ok")
        self.destroy()


class SendEtchDialog(tk.Toplevel):
    """台階 / 厚度 → 蝕刻精靈的欄位（開著的精靈，或開一個新的）。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        from .afm_import import WHAT
        self.page = page
        self.title("送到蝕刻精靈")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(page.app.root)
        fit_window(self, T.px(520), T.px(420), T.px_min(420), T.px_min(340))
        tk.Label(self, text="要填進哪個欄位？", bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"), anchor="w").pack(fill="x")
        self.keys = list(WHAT)
        self.lb = tk.Listbox(self, height=8, relief="solid", bd=1, font=T.font(10), exportselection=False)
        names = {"sio2_step": "SiO2 台階", "mat_step": "材料台階", "mat_out": "材料（蝕刻後，對外面的 SiO2）",
                 "mat_before": "材料厚度（蝕刻前）", "marker_before": "marker 高度（蝕刻前）", "marker_out": "marker（蝕刻後）",
                 "marker_after_own": "marker（蝕刻後，對自己旁邊）", "resist_thickness": "光阻厚度（蝕刻前）",
                 "resist_after": "光阻厚度（蝕刻後）"}
        for k in self.keys:
            lo, hi = WHAT[k]
            self.lb.insert("end", f"{names.get(k, k)}　（低 = {lo}；高 = {hi}）")
        self.lb.pack(fill="both", expand=True, pady=6)
        last = page.st.get("etch_field")
        self.lb.selection_set(self.keys.index(last) if last in self.keys else 0)
        t, how = page.thickness()
        self.v_var = tk.StringVar(value="" if t is None else f"{t:.2f}")
        r = tk.Frame(self, bg=T.CARD)
        r.pack(fill="x")
        tk.Label(r, text="值（nm）", bg=T.CARD).pack(side="left")
        ttk.Entry(r, textvariable=self.v_var, width=12).pack(side="left", padx=6)
        self.app_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(r, text="加在原本的值後面", variable=self.app_var, style=f"{KEY}.TCheckbutton").pack(side="left")
        b = tk.Frame(self, bg=T.CARD)
        b.pack(fill="x", pady=(10, 0))
        ttk.Button(b, text="填入", style=f"{KEY}.Accent.TButton", command=self.ok).pack(side="right")
        ttk.Button(b, text="取消", style="Neutral.Ghost.TButton", command=self.destroy).pack(side="right", padx=6)

    def ok(self):
        from .etch_wizard import EtchWizard
        sel = self.lb.curselection()
        v = _num(self.v_var.get())
        if not sel or v is None:
            return
        key = self.keys[sel[0]]
        self.page.st["etch_field"] = key
        app = self.page.app
        wiz = _find(app.root, EtchWizard)
        if wiz is None:
            app.segment.select("Etching")
            wiz = app.page("Etching").data.new_record()
        var = wiz.vars.get(key)
        if var is None:
            self.destroy()
            return
        old = var.get().strip()
        var.set(f"{old}, {v:.2f}" if (self.app_var.get() and old) else f"{v:.2f}")
        try:
            wiz.lift()
        except tk.TclError:
            pass
        app.status(f"已填入蝕刻精靈：{key} = {v:.2f} nm", "ok")
        self.destroy()
