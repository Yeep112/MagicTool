"""∠ AFM 頁（v0.10）：直接讀 Park TIFF / .gwy → 校正（每一步都可以手動調）→ line profile、台階、厚度直方圖、粗糙度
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
from tkinter import messagebox, ttk

import numpy as np
from scipy import ndimage

from ..afm import history as AH
from ..afm import io as AIO
from ..afm import measure as M
from ..afm import process as PR
from ..core import plain_pages as PLP
from ..core import settings as S
from . import filehints as FH
from . import skin as K
from . import theme as T
from .help_cards import help_button
from .plain_band import PlainBand
from .stepbuild import StepBuild
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

LINEADV = "線寬、座標、台階判斷"                     # v0.77：「▸ 座標、台階判斷」多收了線寬、平行線
KEY = "AFM"
COLOR = "#b45309"

LEVELS = [("plane", "平面"), ("ring", "平面（只用 flake 周圍的基板）"), ("poly2", "二次曲面"), ("poly3", "三次曲面"),
          ("three", "三點（自己點）"), ("none", "不校正")]
ROWS = [("median", "中位數"), ("mean", "平均"), ("poly1", "一次多項式"), ("mdiff", "相鄰差中位數"), ("none", "不校正")]
MASKS = [("auto", "自動（Otsu）"), ("manual", "手動門檻"), ("none", "不用遮罩")]
ZEROS = [("substrate", "基板 = 0"), ("min", "最低點 = 0"), ("mean", "平均 = 0"), ("none", "不動")]
STEP_METHODS = [("baseline", "兩側基板拉成水平（推薦）"), ("common", "兩個平台 + 共同斜率"), ("manual", "自己選範圍")]
MAP_REGIONS = ["遮罩裡最大的一片", "遮罩裡全部", "平台框選的紅框"]
MAP_SUBS = ["flake 周圍一圈（自動）", "平台框選的藍框"]
ROUGH_REGIONS = ["框起來的區域", "基板（遮罩外）", "flake 上（遮罩內）", "整張"]
GRAIN_METHODS = [("otsu", "自動門檻（Otsu）"), ("manual", "高於基準（nm）")]
MODE_TEXT = {"line": "Line profile", "boxes": "平台框選", "map": "厚度分布", "rect": "直方圖", "rough": "粗糙度、顆粒"}
MODE_SHORT = {"line": "線", "boxes": "框", "map": "分布圖", "rect": "直方圖", "rough": "粗糙度"}


class _NoFigure:
    def sync_view(self):
        pass

    def restyle(self):
        pass


def _outlines(mask, limit=60):
    """遮罩的外框線（index 座標）→ [(xs, ys)]；畫「避開了哪些東西」用。"""
    if mask is None or not np.any(mask):
        return []
    try:
        import contourpy
        lines = contourpy.contour_generator(z=np.asarray(mask, float)).lines(0.5)
    except Exception:
        return []
    out = [(ln[:, 0], ln[:, 1]) for ln in lines if len(ln) >= 3]
    return sorted(out, key=lambda t: -len(t[0]))[:limit]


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


class AfmPage(PlainBand, StepBuild):
    key = KEY

    def __init__(self, app, steps=False):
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
        self.v3d = None              # v0.31：這個檔案在 3D 視窗上的線、框、段（存在量測紀錄的「最後一次的設定」）
        self.result = {}
        self.params = dict(PR.DEFAULTS, **(self.st.get("params") or {}))
        self._press = None
        self._grab = None
        self._drag_rect = None
        self._picking3 = False
        self.boxes = []              # 平台框選：[(種類, c0, r0, c1, r1)]
        self.spans = []              # 自己選的 profile 範圍：[(起 µm, 迄 µm, 種類)]
        self._undo_reset()           # 復原（Ctrl+Z）：線、框、範圍
        self.pair = None
        self.info = {}
        self._hist = None            # 量測紀錄（第一次用到才讀檔）
        self._hist_job = None
        self._suggest = None         # 自動框的建議（還沒套用）
        self._sel_box = None         # 選取的框（可以刪、換種類）
        self.start_build(self._build(), steps)               # v0.99：開軟體後在空檔一段一段建（stepbuild.py）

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
        if self.img is not None:                             # 圖上的字換語言：重畫就會換
            if self.result is not None:
                self._dress()                                # 在別頁換了圖的樣子：這頁已經畫好的也要換
            self.canvas.draw_idle()

    def _dress(self):
        """v0.114：下面那張圖和其他頁同一種樣子（清爽／期刊／經典），整張圖的字用同一組字型。"""
        from ..core import figlook
        look = self.app.view.get("look")
        figlook.dress(self.fig, look, self.app.view.get("grid", True), only=[self.ax_pr])
        if self.ax_cb.get_visible():                         # v0.116：色條的字和 x、y 軸一樣大（以前是兩倍大）；「經典」照舊
            from matplotlib import rcParams
            old = figlook.norm(look) == "經典"
            self.ax_cb.tick_params(labelsize=rcParams["ytick.labelsize"] if old else 7)
            self.ax_cb.yaxis.label.set_size(rcParams["axes.labelsize"] if old else 8)
        figlook.words(self.fig, look)

    def plot(self):
        self.reprocess()

    def save_figure(self):
        return self.export_png()

    def export(self):
        return self.export_csv()

    # ================================================================== 版面
    def _build(self):
        """產生器：每建好一段（下面的「# ----」）就 yield。"""
        app = self.app
        a = T.accent(KEY)
        self.a = a
        # ---------------- 左：檔案
        self.left = tk.Frame(app.left_host, bg=T.CARD)
        # v0.64：上面兩行（標題、小標籤、?、路徑、選資料夾 / 選檔案 / ◷ / ↻）畫在一張畫布上（原本約 12 個元件）
        from .canvas_bars import FileHead
        head = FileHead(self.left, "AFM 影像", "☰", a["main"])
        head.pack(fill="x", pady=(0, 4))
        self.head = head
        self.count = head.chip
        head.add(help_button(head, app, KEY), line=1)
        head.add(FH.attach(ttk.Button(head, text="選資料夾", style=f"{KEY}.Small.TButton", command=self.pick_folder),
                           "afm", folder=True))
        head.add(FH.attach(ttk.Button(head, text="選檔案", style=f"{KEY}.Small.TButton", command=self.pick_files), "afm"))
        from .recent import RecentButton                      # 最近開過的資料夾：點一下就開
        self.recent_btn = head.add(RecentButton(head, app, "AFM", self.set_folder, style=f"{KEY}.Small.TButton"))
        self.recent_btn.configure(text="◷")                    # 畫布上省空間：只留圖示（說明照舊）
        head.add(ttk.Button(head, text="↻", width=3, style=f"{KEY}.Small.TButton",
                            command=lambda: self.set_folder(self.folder)))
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
        from .list_thumbs import ListThumbs                # v0.114：每個檔前面一張影像小圖（背景讀，只讀看得到的）
        self.thumbs = ListThumbs(app, self.tree, KEY, self._thumb, size=(34, 30), row=34,
                                 sig=lambda p: (ListThumbs._file_sig(p) or (0, 0)) + (self.st.get("cmap", "afmhot"),))
        self.tree.bind("<Configure>", lambda e: self._fit_list(e.width), add="+")
        self._names = {}
        self.thumbs.names("name", lambda i: self._names.get(i, ""), keep=0.2)      # 檔名太長：省略中間（方向、編號在後面，多留一點）
        from .quicklook import QuickLook                   # v0.116：停在小圖上、按空白鍵 → 大圖
        self.look = QuickLook(self.thumbs)
        from .widgets import EmptyHint                     # v0.40：空的時候給一句引導
        self._list_hint = EmptyHint(self.tree, "還沒有選資料夾", "選資料夾", self.pick_folder,
                                    style=f"{KEY}.Link.TButton")
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_pick())
        self.info_lab = fit_label(tk.Label(self.left, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                           justify="left"), 16)
        from .canvas_bars import GroupFlow                  # v0.112：畫在一張畫布上（4 個元件 → 1 個）
        gb = GroupFlow(self.left, bg=T.CARD)
        gb.pack(side="bottom", fill="x", pady=(6, 0), before=lf)      # 視窗矮時縮檔案清單（可以捲），按鈕不會被切掉
        self.info_lab.pack(side="bottom", fill="x", pady=(6, 0), before=lf)
        gb.add(ttk.Button(gb, text="在 Gwyddion 開啟", style=f"{KEY}.Ghost.TButton", command=self.open_gwyddion))
        gb.add(ttk.Button(gb, text="（處理後的）", style=f"{KEY}.Small.TButton", command=lambda: self.open_gwyddion(True)))

        yield
        # ---------------- 中：處理與量測
        self.mid = tk.Frame(app.mid_host, bg=T.CARD)
        # 結果固定在最上面（不會捲走）：量完馬上看到，不用往下捲
        self.pin = tk.Frame(self.mid, bg=T.CARD)
        self.pin.pack(side="top", fill="x", pady=(0, 6))
        sf = self.mid_sf = ScrollFrame(self.mid, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        b = sf.body
        from .canvas_bars import SectionHead                 # v0.97：每一段的標題畫在一張畫布上（4 段 17 個元件 → 4 個）
        row2 = self.calib_head = SectionHead(b, "校正（對照 Gwyddion）", "⚙", a["main"], on_blank=self.toggle_calib)
        row2.pack(fill="x")
        # 校正平常收起來（只留下面那一行摘要），要改再展開
        self.calib_btn = ttk.Button(row2, text="▸ 展開", style=f"{KEY}.Small.TButton", command=self.toggle_calib)
        self.calib_btn._tip_text = "校正的每一步（平面、逐行、遮罩、去刮痕、歸零）：平常收起來只看摘要，要改再展開"
        row2.add(self.calib_btn, side="right")               # 點整列（標題、空白處）也能展開 / 收起：SectionHead 的 on_blank
        self.calib_body = tk.Frame(b, bg=T.CARD)
        b_main, b = b, self.calib_body
        self.vars = {}
        self.combo_w = {}                                     # 校正的下拉選單（說明卡片的導覽要指）
        self._combo(b, "平面校正", "level", LEVELS)
        self.three_host = tk.Frame(b, bg=T.CARD)
        self.three_host.pack(fill="x")
        # 一直放著的 1 pixel 高的框：不然三點校正的面板收起來後，Tk 不會把空出來的高度收回（會留一大塊空白）
        tk.Frame(self.three_host, bg=T.CARD, height=1).pack(fill="x")
        tf = self.three_frame = tk.Frame(self.three_host, bg=T.SUBTLE, padx=8, pady=6)
        tr = WrapRow(tf, bg=T.SUBTLE, padx=4)
        tr.pack(fill="x")
        tr.add(tk.Label(tr, text="平均半徑", bg=T.SUBTLE, font=T.font(9)))
        self.three_r = tk.IntVar(value=int(self.params.get("three_r", 1)))
        sb = ttk.Spinbox(tr, from_=0, to=15, textvariable=self.three_r, width=4, command=self.reprocess_soon)
        sb.bind("<Return>", lambda ev: self.reprocess_soon())
        tr.add(sb)
        tr.add(tk.Label(tr, text="pixel", bg=T.SUBTLE, fg=T.MUTED, font=T.font(9)))
        self.three_btn = tr.add(ttk.Button(tr, text="重新點三點", style=f"{KEY}.Small.TButton", command=self.start_three))
        tg = tk.Frame(tf, bg=T.SUBTLE)
        tg.pack(fill="x", pady=(4, 0))
        for j, t in enumerate(("", "x µm", "y µm", "高度", "校正後")):
            tk.Label(tg, text=t, bg=T.SUBTLE, fg=T.MUTED, font=T.font(8)).grid(row=0, column=j, sticky="w", padx=(0, 4))
        self.three_rows = []
        for i in range(3):
            tk.Label(tg, text=f"{i + 1}", bg=T.SUBTLE, fg="#15803d", font=T.font(9, "bold")).grid(row=i + 1, column=0,
                                                                                                 sticky="w", padx=(0, 4))
            vx, vy = tk.StringVar(), tk.StringVar()
            for j, v in ((1, vx), (2, vy)):
                e = ttk.Entry(tg, textvariable=v, width=7)
                e.grid(row=i + 1, column=j, sticky="w", padx=(0, 4), pady=1)
                e.bind("<Return>", lambda ev: self._read_three())
                e.bind("<FocusOut>", lambda ev: self._read_three())
            la = tk.Label(tg, text="—", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9))
            la.grid(row=i + 1, column=3, sticky="w", padx=(0, 4))
            lb = tk.Label(tg, text="—", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9))
            lb.grid(row=i + 1, column=4, sticky="w")
            self.three_rows.append((vx, vy, la, lb))
        self._hint(tf, "像 Gwyddion 的 Three Point Level：在影像上拖綠色十字移動（或打座標），每一點取半徑內的平均；"
                       "校正後三點一樣高（逐行校正會再動一點，要完全一樣就把逐行校正設成「不校正」）。", bg=T.SUBTLE)
        self._combo(b, "逐行校正", "rows", ROWS)
        self._combo(b, "遮罩", "mask", MASKS)
        g = tk.Frame(b, bg=T.CARD)
        g.pack(fill="x", padx=(T.px(86), 0))
        tk.Label(g, text="門檻 nm", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.thr_var = tk.StringVar(value="" if self.params.get("mask_thr") is None else f"{self.params['mask_thr']:g}")
        e = ttk.Entry(g, textvariable=self.thr_var, width=6)
        e.pack(side="left", padx=4)
        e.bind("<Return>", lambda ev: self.reprocess_soon())
        tk.Label(g, text="外擴 px", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.grow_var = tk.StringVar(value=str(self.params.get("mask_grow", 2)))
        e2 = ttk.Entry(g, textvariable=self.grow_var, width=4)
        e2.pack(side="left", padx=4)
        e2.bind("<Return>", lambda ev: self.reprocess_soon())
        self.inv_var = tk.BooleanVar(value=bool(self.params.get("mask_invert")))
        ttk.Checkbutton(b, text="遮罩反過來（量洞、蝕刻的地方）", variable=self.inv_var, style=f"{KEY}.TCheckbutton",
                        command=self.reprocess_soon).pack(anchor="w", padx=(T.px(86), 0))
        self.scar_var = tk.BooleanVar(value=bool(self.params.get("scars")))
        ttk.Checkbutton(b, text="去刮痕（Remove scars）", variable=self.scar_var, style=f"{KEY}.TCheckbutton",
                        command=self.reprocess_soon).pack(anchor="w", pady=(4, 0))
        self._combo(b, "歸零", "zero", ZEROS)
        b = b_main
        self.log_lab = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left",
                                          padx=8, pady=4, cursor="hand2"), 16)
        self.log_lab.pack(fill="x", pady=(4, 0), after=row2)
        self.log_lab.bind("<Button-1>", lambda e: self.toggle_calib(True))
        self.log_lab._tip_text = "校正的摘要；點一下展開，改校正方式"
        self.toggle_calib(bool(self.st.get("calib_open", False)), save=False)
        row3 = SectionHead(b, "量測", "⟷", a["main"])
        row3.pack(fill="x", pady=(12, 0))
        self.meas_var = tk.StringVar(value=self.st.get("meas", "line")
                                     if self.st.get("meas") in ("line", "boxes", "rect", "map", "rough") else "line")
        # v0.64：5 種量測方法畫在一個 Canvas 上（canvas_rows.RadioFlow；原本外框 + 5 個 Radiobutton），切到 AFM 少畫 5 個元件。
        # 真的 Radiobutton 放在不排出來的 meas_holder：導覽（「選 Line profile」）、功能搜尋照樣找得到，要指它時閃這一排
        from .canvas_rows import RadioFlow
        opts = (("line", "Line profile"), ("boxes", "平台框選（高度差）"), ("map", "厚度分布圖"),
                ("rect", "區域直方圖"), ("rough", "粗糙度、顆粒"))
        self.meas_flow = RadioFlow(b, opts, self.meas_var, command=self._meas_changed, accent=a["text"])
        self.meas_flow.pack(fill="x", pady=(2, 0))
        self.meas_holder = tk.Frame(b, bg=T.CARD)
        self.meas_radios = {}
        for k, t in opts:
            rb = ttk.Radiobutton(self.meas_holder, text=t, value=k, variable=self.meas_var, style=f"{KEY}.TRadiobutton",
                                 command=self._meas_changed)
            rb._flash_proxy = self.meas_flow
            self.meas_radios[k] = rb
        self.meas_host = tk.Frame(b, bg=T.CARD)
        self.meas_host.pack(fill="x")
        yield
        # ---- Line profile 的選項
        lf = self.line_frame = tk.Frame(self.meas_host, bg=T.CARD)
        self._hint(lf, "在影像上拖一條線；拖兩端的圓點可以拉長、縮短、轉方向，拖線的中間可以平移；"
                       "點一下影像後方向鍵可以微調（Shift = 5 pixel）。")
        # v0.77：線寬、平行線、間距也收進「▸ 線寬、座標、台階判斷」（摘要寫目前的數字）：
        # 使用者電腦 v0.70.0 收更新，從 Etching 切到 AFM 156 ms（門檻 150），中欄 65 個元件最花時間；這裡少畫 11 個。
        self.lineadv = tk.Frame(lf, bg=T.CARD)
        wr = tk.Frame(self.lineadv, bg=T.CARD)
        wr.pack(fill="x", pady=(2, 0))
        tk.Label(wr, text="線寬（取平均）", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.width_var = tk.IntVar(value=int(self.st.get("width", 5)))
        self.width_spin = ttk.Spinbox(wr, from_=1, to=51, textvariable=self.width_var, width=4, command=self.measure)
        self.width_spin.pack(side="left", padx=4)
        tk.Label(wr, text="pixel", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left")
        pl = tk.Frame(self.lineadv, bg=T.CARD)
        pl.pack(fill="x", pady=(2, 0))
        tk.Label(pl, text="平行線", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.nlines = tk.IntVar(value=int(self.st.get("nlines", 1)))
        sb = self.nlines_spin = ttk.Spinbox(pl, from_=1, to=15, textvariable=self.nlines, width=4, command=self.measure)
        sb.pack(side="left", padx=4)
        sb.bind("<Return>", lambda ev: self.measure())
        sb.bind("<FocusOut>", lambda ev: self.measure())
        tk.Label(pl, text="條，間距", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.spacing_var = tk.StringVar(value=self.st.get("spacing", ""))
        e = ttk.Entry(pl, textvariable=self.spacing_var, width=6)
        e.pack(side="left", padx=4)
        e.bind("<Return>", lambda ev: self.measure())
        e.bind("<FocusOut>", lambda ev: self.measure())
        tk.Label(pl, text="µm", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left")
        self.spacing_lab = self._hint(self.lineadv, "")
        # v0.64：起點 / 終點座標、台階判斷、邊緣、平台高度平常收起來（拖線就好、大多用預設），只留一行摘要：
        # 切到 AFM 少畫約 20 個元件（使用者的電腦上 AFM 中欄 110 個元件 109 ms，切換超過 150 ms）。展開過會記住。
        fh = self.lineadv_row = tk.Frame(lf, bg=T.CARD)
        fh.pack(fill="x", pady=(4, 0))
        self.lineadv_btn = ttk.Button(fh, text="▸ " + LINEADV, style=f"{KEY}.Small.TButton", command=self.toggle_lineadv)
        self.lineadv_btn._tip_label = "▸ " + LINEADV
        self.lineadv_btn._tip_text = ("Line profile 的線寬、平行線、起點終點座標、台階判斷、邊緣不算、平台高度取："
                                      "平常收起來，旁邊寫目前的設定；點這一列展開")
        self.lineadv_btn.pack(side="left")
        self.lineadv_lab = fit_label(tk.Label(fh, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                              justify="left"), 4)
        self.lineadv_lab.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self._lineadv_open = False
        ep = tk.Frame(self.lineadv, bg=T.CARD)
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
        from .canvas_bars import ButtonFlow                  # v0.77：三顆按鈕畫在一張畫布上（少 3 個元件）
        lb = self.snap_row = ButtonFlow(lf, bg=T.CARD)
        lb.pack(fill="x", pady=(2, 0))
        lb.add(ttk.Button(lb, text="↔ 水平", style=f"{KEY}.Small.TButton", command=lambda: self._snap_line("h")))
        lb.add(ttk.Button(lb, text="↕ 垂直", style=f"{KEY}.Small.TButton", command=lambda: self._snap_line("v")))
        lb.add(ttk.Button(lb, text="⇤ 延長到邊", style=f"{KEY}.Small.TButton", command=lambda: self._snap_line("extend")))
        lb.pack_configure(before=self.lineadv_row)          # 水平 / 垂直 / 延長常用：放在收起來的那一列上面
        g = tk.Frame(self.lineadv, bg=T.CARD)
        g.pack(fill="x", pady=(6, 0))
        tk.Label(g, text="台階判斷", bg=T.CARD, font=T.font(9)).grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.step_method = tk.StringVar(value=dict(STEP_METHODS).get(self.st.get("step_method", "baseline"),
                                                                     STEP_METHODS[0][1]))
        cb = self.step_cb = ttk.Combobox(g, textvariable=self.step_method, values=[t for _, t in STEP_METHODS],
                                         state="readonly", width=22)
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
        from .widgets import row_toggle
        row_toggle(fh, self.toggle_lineadv)                  # 點那一整列（摘要、空白處）也能展開 / 收起
        self.toggle_lineadv(bool(self.st.get("lineadv_open", False)), save=False)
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
        yield
        # ---- 平台框選
        bf = self.box_frame = tk.Frame(self.meas_host, bg=T.CARD)
        self._hint(bf, "在影像上拖拉畫框：基板框（藍）在 flake 旁邊框幾塊乾淨的基板（左右、上下各一塊最好），"
                       "flake 框（紅）框在要量的那一層上。高度 = flake 框 − 基板框（每一框都是幾百個點的平均，比一條線準）。"
                       "拖框的中間可以移動、拖邊或角可以改大小；點一下選取，右鍵或 Delete 刪掉。")
        ab = WrapRow(bf, bg=T.CARD, padx=4)
        ab.pack(fill="x", pady=(0, 2))
        ab.add(ttk.Button(ab, text="✧ 自動框…", style=f"{KEY}.Accent.TButton", command=self.suggest_boxes))
        br = WrapRow(bf, bg=T.CARD, padx=4)
        br.pack(fill="x")
        br.add(tk.Label(br, text="下一個框：", bg=T.CARD, font=T.font(9)))
        self.box_kind = tk.StringVar(value="sub")
        self.box_radios = {}
        for k, t in (("sub", "基板"), ("top", "flake")):
            self.box_radios[k] = br.add(ttk.Radiobutton(br, text=t, value=k, variable=self.box_kind,
                                                       style=f"{KEY}.TRadiobutton"))
        br2 = WrapRow(bf, bg=T.CARD, padx=4)
        br2.pack(fill="x", pady=(2, 0))
        br2.add(ttk.Button(br2, text="刪除選取的", style=f"{KEY}.Danger.TButton", command=self.delete_box))
        br2.add(ttk.Button(br2, text="選取的：基板 ↔ flake", style=f"{KEY}.Small.TButton", command=self.toggle_box))
        br2.add(ttk.Button(br2, text="刪最後一個", style=f"{KEY}.Small.TButton", command=self.undo_box))
        br2.add(ttk.Button(br2, text="全部清除", style=f"{KEY}.Small.TButton", command=self.clear_boxes))
        # 自動框的建議：先畫虛線預覽，問要不要套用
        sg = self.sug_frame = tk.Frame(bf, bg=T.SUBTLE, padx=8, pady=6)
        self.sug_lab = fit_label(tk.Label(sg, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9), anchor="w",
                                          justify="left"), 14)
        self.sug_lab.pack(fill="x")
        sp_ = WrapRow(sg, bg=T.SUBTLE, padx=4)
        sp_.pack(fill="x", pady=(4, 0))
        sp_.add(tk.Label(sp_, text="基板框離遮罩", bg=T.SUBTLE, font=T.font(9)))
        self.auto_gap = tk.IntVar(value=int(self.st.get("auto_gap", 4)))
        self.auto_inset = tk.IntVar(value=int(self.st.get("auto_inset", 3)))
        for var, lab in ((self.auto_gap, "pixel，flake 框內縮"), (self.auto_inset, "pixel")):
            sb_ = ttk.Spinbox(sp_, from_=0, to=40, textvariable=var, width=4, command=lambda: self.suggest_boxes())
            sb_.bind("<Return>", lambda ev: self.suggest_boxes())
            sp_.add(sb_)
            sp_.add(tk.Label(sp_, text=lab, bg=T.SUBTLE, font=T.font(9)))
        sb2 = WrapRow(sg, bg=T.SUBTLE, padx=4)
        sb2.pack(fill="x", pady=(4, 0))
        self.sug_ok = sb2.add(ttk.Button(sb2, text="✓ 套用", style=f"{KEY}.Accent.TButton", command=self.apply_suggest))
        self.sug_add = sb2.add(ttk.Button(sb2, text="＋ 加到現有的框", style=f"{KEY}.Small.TButton",
                                          command=lambda: self.apply_suggest(add=True)))
        sb2.add(ttk.Button(sb2, text="✕ 不用", style=f"{KEY}.Small.TButton", command=self.dismiss_suggest))
        self.box_level = tk.BooleanVar(value=bool(self.st.get("box_level", True)))
        ttk.Checkbutton(bf, text="用基板框擬合平面（去傾斜；要兩個以上基板框）", variable=self.box_level,
                        style=f"{KEY}.TCheckbutton", command=self.measure).pack(anchor="w", pady=(4, 0))
        # ---- 厚度分布圖
        mf2 = self.map_frame = tk.Frame(self.meas_host, bg=T.CARD)
        self._hint(mf2, "flake 上每一點的厚度（扣掉基板平面）：標出最厚 ▲、最薄 ▼、和平均值最接近的位置 ●；頂面不平時看哪裡最適合量。邊緣內縮從 flake 真正的邊算（遮罩外擴的 pixel 會自動扣掉）。")
        mg = tk.Frame(mf2, bg=T.CARD)
        mg.pack(fill="x")
        self.map_region = tk.StringVar(value=self.st.get("map_region", MAP_REGIONS[0]))
        self.map_sub = tk.StringVar(value=self.st.get("map_sub", MAP_SUBS[0]))
        for i, (t, var, vals) in enumerate((("flake 範圍", self.map_region, MAP_REGIONS), ("基板參考", self.map_sub, MAP_SUBS))):
            tk.Label(mg, text=t, bg=T.CARD, font=T.font(9)).grid(row=i, column=0, sticky="w", padx=(0, 6), pady=1)
            c_ = ttk.Combobox(mg, textvariable=var, values=vals, state="readonly", width=20)
            c_.grid(row=i, column=1, sticky="we", pady=1)
            c_.bind("<<ComboboxSelected>>", lambda e: self.measure())
        tk.Label(mg, text="邊緣內縮", bg=T.CARD, font=T.font(9)).grid(row=2, column=0, sticky="w", padx=(0, 6), pady=1)
        er = tk.Frame(mg, bg=T.CARD)
        er.grid(row=2, column=1, sticky="w")
        self.map_erode = tk.IntVar(value=int(self.st.get("map_erode", 3)))
        sb = ttk.Spinbox(er, from_=0, to=20, textvariable=self.map_erode, width=4, command=self.measure)
        sb.pack(side="left")
        sb.bind("<Return>", lambda ev: self.measure())
        tk.Label(er, text="pixel　平滑", bg=T.CARD, font=T.font(9)).pack(side="left", padx=4)
        self.map_smooth = tk.StringVar(value=str(self.st.get("map_smooth", "1")))
        e = ttk.Entry(er, textvariable=self.map_smooth, width=4)
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self.measure())
        e.bind("<FocusOut>", lambda ev: self.measure())
        tk.Label(er, text="pixel", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left", padx=4)
        yield
        # ---- 區域直方圖
        rf = self.rect_frame = tk.Frame(self.meas_host, bg=T.CARD)
        self._hint(rf, "在影像上框一塊（同時有基板和 flake）：高度分成兩群，兩個峰相減 = 厚度；也會算基板的 Ra、Rq。")
        # ---- 粗糙度、顆粒（像 Gwyddion 的 Statistical Quantities ＋ Mark Grains）
        gf = self.rough_frame = tk.Frame(self.meas_host, bg=T.CARD)
        self._hint(gf, "範圍裡的高度先扣掉平面，算 ISO 面粗糙度（Sa、Sq、Sz…）；高於門檻的一塊一塊標成顆粒"
                       "（介面的氣泡、殘膠），列出個數、面積、高度。範圍選「框起來的區域」時在影像上拖拉畫框。")
        gg = tk.Frame(gf, bg=T.CARD)
        gg.pack(fill="x")
        gg.columnconfigure(1, weight=1)
        rs = self.st.get("rough") if isinstance(self.st.get("rough"), dict) else {}
        self.rough_region = tk.StringVar(value=rs.get("region") if rs.get("region") in ROUGH_REGIONS else ROUGH_REGIONS[1])
        self.grain_method = tk.StringVar(value=dict(GRAIN_METHODS).get(rs.get("method", "otsu"), GRAIN_METHODS[0][1]))
        self.rough_cbs = []
        for i, (t, var, vals) in enumerate((("範圍", self.rough_region, ROUGH_REGIONS),
                                            ("顆粒門檻", self.grain_method, [x for _, x in GRAIN_METHODS]))):
            tk.Label(gg, text=t, bg=T.CARD, font=T.font(9)).grid(row=i, column=0, sticky="w", padx=(0, 6), pady=1)
            c_ = ttk.Combobox(gg, textvariable=var, values=vals, state="readonly", width=20)
            c_.grid(row=i, column=1, sticky="we", pady=1)
            c_.bind("<<ComboboxSelected>>", lambda e: self.measure())
            self.rough_cbs.append(c_)
        tr_ = tk.Frame(gg, bg=T.CARD)
        tr_.grid(row=2, column=1, sticky="w")
        self.grain_thr = tk.StringVar(value=str(rs.get("thr", "")))
        e = ttk.Entry(tr_, textvariable=self.grain_thr, width=6)
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self.measure())
        e.bind("<FocusOut>", lambda ev: self.measure())
        tk.Label(tr_, text="nm　最小", bg=T.CARD, font=T.font(9)).pack(side="left", padx=4)
        self.grain_min = tk.IntVar(value=int(rs.get("min_px", 4)))
        sb = ttk.Spinbox(tr_, from_=1, to=200, textvariable=self.grain_min, width=4, command=self.measure)
        sb.pack(side="left")
        sb.bind("<Return>", lambda ev: self.measure())
        tk.Label(tr_, text="pixel", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left", padx=4)
        self.grain_split = tk.BooleanVar(value=bool(rs.get("split", False)))
        self.grain_pits = tk.BooleanVar(value=bool(rs.get("pits", False)))
        ttk.Checkbutton(gf, text="分開黏在一起的顆粒（分水嶺）", variable=self.grain_split, style=f"{KEY}.TCheckbutton",
                        command=self.measure).pack(anchor="w", pady=(2, 0))
        ttk.Checkbutton(gf, text="找凹洞（低於基準的地方）", variable=self.grain_pits, style=f"{KEY}.TCheckbutton",
                        command=self.measure).pack(anchor="w")
        yield
        # ---- 共同
        self.pair_var = tk.BooleanVar(value=bool(self.st.get("pair", True)))
        self.pair_chk = ttk.Checkbutton(b, text="Forward / Backward 都量，取平均", variable=self.pair_var,
                                        style=f"{KEY}.TCheckbutton", command=self.measure)
        self.pair_chk.pack(anchor="w", pady=(6, 0))
        pin = self.pin
        self.res_box = K.CardCanvas(pin, bg=T.CARD, fill=a["soft"], line=a["soft"])
        self.res_box.pack(fill="x")
        soft = a["soft"]
        rb = tk.Frame(self.res_box, bg=soft)
        rb.pack(fill="x", padx=T.px(14), pady=(T.px(8), 0))
        self.res_more = ttk.Button(rb, text="", style=f"{KEY}.Small.TButton", command=self.toggle_result)
        self.res_more._tip_text = "結果的細節：平常只顯示前三行，按這裡看全部（再按一次收起來）"
        self.res_big = tk.Label(rb, text="選一個 AFM 檔", bg=soft, fg=a["text"], font=T.font(16, "bold"),
                                anchor="w")                 # 大字只放一個數字（最小視窗也放得下）；其他的在下面幾行
        self.res_big.pack(side="left", fill="x", expand=True)
        self.res_brief = fit_label(tk.Label(self.res_box, text="", bg=soft, fg=T.TEXT, font=T.font(9), anchor="w",
                                            justify="left"), 16)
        self.res_brief.pack(fill="x", padx=T.px(14), pady=(0, T.px(9)))
        self.res_small = fit_label(tk.Label(self.res_box, text="", bg=soft, fg=T.TEXT, font=T.font(9), anchor="w",
                                            justify="left"), 16)       # 全部的細節（按「全部」才顯示）
        self.res_warn = fit_label(tk.Label(self.res_box, text="", bg=soft, fg=T.WARNING, font=T.font(9), anchor="w",
                                           justify="left"), 16)
        self._res_open = False                               # 警告那一行有字才排出來（_place_warn）
        self._show_meas_frame()
        # v0.112：畫在一張畫布上（原本外框、2 個小標題、7 顆按鈕共 10 個元件 → 1 個；切到 AFM 就是這一欄最花時間）
        from .canvas_bars import GroupFlow
        ob = self._out_row = GroupFlow(pin, bg=T.CARD)
        ob.pack(fill="x", pady=(6, 0))
        ob.add_head("送到")                                         # v0.41：照功能分組（送到｜匯出）
        w_ = ob.add(ttk.Button(ob, text="✍ 寫入樣品…", style=f"{KEY}.Accent.TButton", command=self.write_sample), compact="✍ 樣品…")
        w_._main_color = a["main"]
        self.send_btn = ob.add(ttk.Button(ob, text="→ 蝕刻精靈…", style=f"{KEY}.Ghost.TButton", command=self.send_etching), compact="→ 蝕刻…")
        ob.add_head("匯出")
        cb_ = ob.add(ttk.Button(ob, text="⧉ 複製", style=f"{KEY}.Small.TButton", command=self.copy_figure))
        cb_._tip_text = "把現在這張 AFM 圖（影像＋profile）複製到剪貼簿，直接貼到 PowerPoint、Word（Ctrl+Shift+C；目前只有 Windows）"
        self.png_btn = ob.add(ttk.Button(ob, text="▨ 匯出 PNG", style=f"{KEY}.Small.TButton", command=self.export_png),
                              compact="▨ PNG")
        ob.add(ttk.Button(ob, text="≣ 論文用圖", style=f"{KEY}.Small.TButton", command=self.export_paper), compact="≣ 論文")
        ob.add(ttk.Button(ob, text="▦ 匯出 CSV", style=f"{KEY}.Small.TButton", command=self.export_csv), compact="▦ CSV")
        self.undo_btn = ob.add(ttk.Button(ob, text="↶", width=3, style=f"{KEY}.Small.TButton", command=self.undo))
        self.undo_btn._tip_text = "復原上一次的線、框、範圍（Ctrl+Z；Ctrl+Y 重做）"
        # ---- v0.17：色盤、PSD / 自相關、3D、整批（放在可以捲動的中間欄：左欄在小視窗放不下）
        from .afm_tools import CMAPS
        row5 = SectionHead(b, "顯示與其他工具", "◐", a["main"], on_blank=lambda: self.toggle_fold("tools"))
        row5.pack(fill="x", pady=(12, 0))
        # v0.64：「顯示與其他工具」「量測紀錄」平常收起來（點標題那一列展開，會記住）：切到 AFM 少畫約 30 個元件
        # （使用者的電腦上 Etching → AFM 154 ms，中欄 98 ms / 87 個元件）
        b_tools_parent = b
        b = self._fold_body("tools", row5, b, "顯示與其他工具：色盤、看原始、PSD / 自相關、3D、整批粗糙度、處理紀錄")
        tb = WrapRow(b, bg=T.CARD, padx=4)
        tb.pack(fill="x", pady=(4, 0))
        cr = tk.Frame(tb, bg=T.CARD)
        tk.Label(cr, text="色盤", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.cmap_var = tk.StringVar(value=self.st.get("cmap", "afmhot"))
        cmb = self.cmap_cb = ttk.Combobox(cr, textvariable=self.cmap_var, values=CMAPS, state="readonly", width=9)
        cmb.pack(side="left", padx=(4, 0))
        cmb.bind("<<ComboboxSelected>>", lambda e: self._cmap_changed())
        from .params_panel import _wheel_not_value
        cmb.bind("<MouseWheel>", _wheel_not_value)            # 捲動中間欄時不要誤改色盤（改成捲面板）
        tb.add(cr)
        self.raw_var = tk.BooleanVar(value=False)              # 看原始（整平前）：切換著看就能和處理後對比
        rc = ttk.Checkbutton(tb, text="看原始（整平前）", variable=self.raw_var, style=f"{KEY}.TCheckbutton",
                             command=self._raw_changed)
        rc._tip_text = ("打開 = 影像換成原始檔（還沒整平、逐行校正）；關掉 = 處理後。切換著看就能對比；"
                        "量測一律用處理後的資料。存圖時可以選存處理後、原始或左右並排的對比")
        tb.add(rc)
        # v0.111：影像上預設不畫格線（白線會蓋在高度圖上，看形貌、量台階都礙眼；Gwyddion 等也不畫）。要的人在這裡打開
        self.grid_var = tk.BooleanVar(value=bool(self.st.get("img_grid", False)))
        gc_ = ttk.Checkbutton(tb, text="格線", variable=self.grid_var, style=f"{KEY}.TCheckbutton", command=self._grid_changed)
        gc_._tip_text = ("影像上畫格線（對座標用）。預設關：線會蓋在高度圖上。打開 / 關掉會記住，存圖也照這裡的設定；"
                         "剖面、PSD 那些曲線圖的格線不受影響")
        tb.add(gc_)
        tb.add(ttk.Button(tb, text="↗ PSD / 自相關", style=f"{KEY}.Small.TButton", command=self.open_psd))
        tb.add(ttk.Button(tb, text="◈ 3D 高度", style=f"{KEY}.Small.TButton", command=self.open_3d))
        tb.add(ttk.Button(tb, text="▥ 整批粗糙度", style=f"{KEY}.Small.TButton", command=self.run_batch))
        tb.add(ttk.Button(tb, text="☰ 處理紀錄…", style=f"{KEY}.Small.TButton", command=self.open_recipe))
        yield
        # ---- 量測紀錄
        b = b_tools_parent
        row4 = SectionHead(b, "量測紀錄", "▦", a["main"], on_blank=lambda: self.toggle_fold("hist"))
        row4.pack(fill="x", pady=(12, 0))
        b = self._fold_body("hist", row4, b, "量測紀錄：存這次量測、還原、刪除、紀錄表")
        self._hint(b, "「存這次量測」把檔案、方法、線或框的位置、校正參數和結果存起來；選一筆按「還原」（或連點兩下）"
                      "就回到當時的線和框，可以比較。寫入樣品時也會自動存一筆。")
        nr = tk.Frame(b, bg=T.CARD)
        nr.pack(fill="x", pady=(2, 0))
        tk.Label(nr, text="備註", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.note_var = tk.StringVar()
        en = ttk.Entry(nr, textvariable=self.note_var)
        en.pack(side="left", fill="x", expand=True, padx=(4, 0))
        en.bind("<Return>", lambda ev: self.save_record())
        hb = WrapRow(b, bg=T.CARD, padx=4)
        hb.pack(fill="x", pady=(4, 0))
        hb.add(ttk.Button(hb, text="⇩ 存這次量測", style=f"{KEY}.Accent.TButton", command=self.save_record))
        hb.add(ttk.Button(hb, text="↺ 還原", style=f"{KEY}.Small.TButton", command=self.restore_record))
        hb.add(ttk.Button(hb, text="⌫ 刪除", style=f"{KEY}.Danger.TButton", command=self.delete_record))
        hf = tk.Frame(b, bg=T.CARD)
        hf.pack(fill="x", pady=(4, 0))
        self.htree = ttk.Treeview(hf, columns=("time", "file", "how", "value", "note"), show="headings",
                                  selectmode="browse", style=f"{KEY}.Treeview", height=5)
        for col, txt, w in (("time", "時間", 84), ("file", "檔案", 110), ("how", "方法", 54), ("value", "結果", 84),
                            ("note", "備註", 60)):
            self.htree.heading(col, text=txt)
            self.htree.column(col, width=T.px(w), minwidth=T.px(40), anchor="w", stretch=(col == "note"))
        from .widgets import tree_tools                    # v0.79：點欄位名稱排序、Ctrl+C 複製
        tree_tools(self.htree, lambda n: self.app.status(f"已複製 {n} 列（可以貼到 Excel）", "ok"))
        hs = ttk.Scrollbar(hf, orient="vertical", command=self.htree.yview)
        self.htree.configure(yscrollcommand=hs.set)
        hs.pack(side="right", fill="y")                  # 捲軸先放：窄的時候先縮表格，捲軸不會不見
        self.htree.pack(side="left", fill="x", expand=True)
        self.htree.bind("<Double-1>", lambda e: self.restore_record())
        self.hist_sum = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                           justify="left"), 16)
        self.hist_sum.pack(fill="x", pady=(2, 0))
        self.hist_all = tk.BooleanVar(value=bool(self.st.get("hist_all", False)))
        ttk.Checkbutton(b, text="列出所有檔案的紀錄", variable=self.hist_all, style=f"{KEY}.TCheckbutton",
                        command=self._refresh_hist).pack(anchor="w", pady=(2, 0))
        self.auto_restore = tk.BooleanVar(value=bool(self.st.get("auto_restore", True)))
        ttk.Checkbutton(b, text="重開同一個檔案時還原上次的線和框", variable=self.auto_restore,
                        style=f"{KEY}.TCheckbutton",
                        command=lambda: self.st.update(auto_restore=bool(self.auto_restore.get()))).pack(anchor="w")
        for key in ("tools", "hist"):
            self.toggle_fold(key, bool(self.st.get(f"fold_{key}", False)), save=False)

        yield
        # ---------------- 右：影像與 profile
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        self.rightf = tk.Frame(app.right_host, bg=T.CARD)
        self.fig = Figure(figsize=(6, 7), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, self.rightf)
        from ..core import figlang
        figlang.hook(self.fig, lambda: [getattr(self, "_title_full", "")])      # 圖上的字：中文 / English
        self.canvas_w = self.canvas.get_tk_widget()           # 說明卡片的導覽要指影像
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        from .zoom import install_mpl_zoom
        install_mpl_zoom(self.canvas, self._zoomed)   # Ctrl + 滾輪放大縮小；影像放大後重畫時保持放大
        self.ax_img = self.fig.add_axes([0.11, 0.43, 0.68, 0.53])
        self.ax_cb = self.fig.add_axes([0.82, 0.43, 0.03, 0.53])
        self.ax_pr = self.fig.add_axes([0.13, 0.08, 0.82, 0.26])
        self.canvas.mpl_connect("resize_event", self._place_axes)   # 視窗變大變小、螢幕縮放：色條跟著影像
        self.canvas.mpl_connect("button_press_event", self._press_ev)
        self.canvas.mpl_connect("motion_notify_event", self._move_ev)
        self.canvas.mpl_connect("button_release_event", self._release_ev)
        self._show_three()
        tw = self.canvas.get_tk_widget()
        for k, (dc, dr) in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, -1)), ("Down", (0, 1))):
            tw.bind(f"<{k}>", lambda e, dc=dc, dr=dr: self.nudge(dc, dr))
            tw.bind(f"<Shift-{k}>", lambda e, dc=dc, dr=dr: self.nudge(5 * dc, 5 * dr))
        for k in ("Delete", "BackSpace"):
            tw.bind(f"<{k}>", lambda e: self.delete_box())
        self._empty()
        self.apply_ui_mode(getattr(app, "ui_simple", lambda: False)())

    def _combo(self, parent, label, key, options):
        r = tk.Frame(parent, bg=T.CARD)
        r.pack(fill="x", pady=2)
        tk.Label(r, text=label, bg=T.CARD, fg=T.TEXT, font=T.font(9), width=10, anchor="w").pack(side="left")
        names = [t for _, t in options]
        cur = next((t for k, t in options if k == self.params.get(key)), names[0])
        v = tk.StringVar(value=cur)
        cb = ttk.Combobox(r, textvariable=v, values=names, state="readonly", width=16)
        cb.pack(side="left", fill="x", expand=True)
        cb.bind("<<ComboboxSelected>>", lambda e, k=key: self._combo_changed(k))
        self.vars[key] = (v, options)
        self.combo_w[key] = cb

    def _combo_changed(self, key):
        if key == "level":
            self._show_three()
            if self._val("level") == "three" and len(self.three) < 3:
                self.three = self._default_three()
        self.reprocess_soon()

    def _show_three(self):
        if self._val("level") == "three":
            self.three_frame.pack(fill="x", pady=(2, 4))
        else:
            self.three_frame.pack_forget()

    def _default_three(self):
        """三點校正的起始位置：flake 周圍的基板上，大約 120° 分開（之後可以拖）。"""
        if self.z is None:
            return []
        ny, nx = self.z.shape
        m = self.mask if self.mask is not None else np.zeros((ny, nx), bool)
        if m.any():
            big, _ = M.largest(m)
            cy, cx = np.argwhere(big).mean(axis=0)
            ys, xs = np.nonzero(big)
            rad = 0.5 * max(np.ptp(xs), np.ptp(ys)) + max(6, 0.06 * nx)
        else:
            cy, cx, rad = ny / 2, nx / 2, 0.35 * min(nx, ny)
        sub = ~ndimage.binary_dilation(m, iterations=3) if m.any() else np.ones((ny, nx), bool)
        sy, sx = np.nonzero(sub)
        pts = []
        for ang in (90, 210, 330):
            tx = np.clip(cx + rad * np.cos(np.radians(ang)), 3, nx - 4)
            ty = np.clip(cy - rad * np.sin(np.radians(ang)), 3, ny - 4)
            if sx.size:
                k = int(np.argmin((sx - tx) ** 2 + (sy - ty) ** 2))
                tx, ty = sx[k], sy[k]
            pts.append((float(tx) + 0.5, float(ty) + 0.5))
        return pts

    def _fill_three(self):
        if self.img is None:
            return
        dx, dy = self.img.dx, self.img.dy
        r = self._three_r()
        for i, (vx, vy, la, lb) in enumerate(self.three_rows):
            if i < len(self.three):
                c, rr = self.three[i]
                vx.set(f"{c * dx:.3f}")
                vy.set(f"{rr * dy:.3f}")
                la.configure(text=f"{PR.point_value(self.img.data, c - 0.5, rr - 0.5, r):.2f}")
                lb.configure(text=f"{PR.point_value(self.z, c - 0.5, rr - 0.5, r):.2f}" if self.z is not None else "—")
            else:
                vx.set("")
                vy.set("")
                la.configure(text="—")
                lb.configure(text="—")

    def _read_three(self):
        if self.img is None:
            return
        pts = []
        for vx, vy, _, _ in self.three_rows:
            x, y = _num(vx.get()), _num(vy.get())
            if x is None or y is None:
                return
            pts.append((x / self.img.dx, y / self.img.dy))
        if len(self.three) != 3 or np.max(np.abs(np.array(pts) - np.array(self.three))) > 1e-6:
            self.three = pts
            self.reprocess_soon()

    def _val(self, key):
        v, options = self.vars[key]
        return next((k for k, t in options if t == v.get()), options[0][0])

    def _empty(self):
        for ax in (self.ax_img, self.ax_pr, self.ax_cb):
            ax.clear()
        # v0.96：提示分成三行、對著整張圖置中（不是對著影像那一格）。以前第一行很長，影像那一格在最小視窗只有 180 px 寬，
        # 字比格子寬、往左超出圖 4–6 px（輕量測試在雲端抓到；整套測試排版檢查前 AFM 都載入過檔案，從來沒看過這個狀態）
        self.ax_img.text(0.5, 0.70, "選一個 AFM 檔\n（Park 的 TIFF、Bruker 的 .spm、Gwyddion 的 .gwy）\n"
                                    f"例如：{FH.get('afm').example}", ha="center", va="center",
                         transform=self.fig.transFigure, color="#6b7280")
        self.ax_img.set_xticks([])
        self.ax_img.set_yticks([])
        self.ax_cb.set_visible(False)
        self.ax_pr.set_visible(False)
        self._place_axes()
        self.canvas.draw_idle()
        self.update_start()

    def update_start(self):
        """還沒有資料夾：圖區放「開始」卡片（選資料夾、範例、最近開過的、可以讀什麼）。"""
        self.ax_img.set_visible(bool(self.files) or self.img is not None)      # v0.104：後面的提示字會從卡片邊緣露出來
        sc = getattr(self, "_start", None)
        if self.files or self.img is not None:
            if sc is not None:
                sc.hide()
            return False
        if sc is None:
            from .start_card import StartCard
            sc = self._start = StartCard(self.canvas_w, self.app, KEY, self.set_folder, self.pick_folder,
                                         self.open_demo, title="開始：AFM（影像、厚度）", hint_key="afm")
        if not sc.shown:
            sc.show()
        return True

    def open_demo(self):
        """合成的 AFM 範例（傾斜的基板上一片 20 nm 的 flake），不是真的量測。"""
        from ..core import settings as S
        from ..testdata import afm_flake
        p = afm_flake(str(S.data_dir() / "demo" / "AFM"))
        self.set_folder(os.path.dirname(p), select=p)
        self.app.status(f"已產生 AFM 範例資料（合成資料）：{os.path.dirname(p)}", "ok", open_path=os.path.dirname(p))
        return p

    def _place_axes(self, event=None):
        """影像和色條排在一起、整組置中：視窗很寬時色條不會離影像很遠，也不會跑出畫布。
        上面 53% 給影像（和以前一樣），下面是 profile；邊界照字的大小（螢幕縮放時跟著放大）。"""
        fig = self.fig
        W, H = float(fig.bbox.width), float(fig.bbox.height)
        if W < 60 or H < 60:
            return
        dpi = float(fig.dpi)
        a = 1.0                                           # 影像的高 / 寬（放大時是看到的那一塊）
        if self.z is not None:
            try:
                (x0, x1), (y0, y1) = self.ax_img.get_xlim(), self.ax_img.get_ylim()
                r = abs(y1 - y0) / abs(x1 - x0)
                if np.isfinite(r) and 0.02 < r < 50:
                    a = r
            except (ZeroDivisionError, ValueError, TypeError):
                pass
        left, gap, cbw, right = 0.62 * dpi, 0.12 * dpi, 0.15 * dpi, 0.85 * dpi   # y 刻度、間隔、色條、色條刻度與標籤
        bottom, top = 0.43 * H, min(0.965 * H, H - 0.3 * dpi)      # 上面留檔名標題的位置
        bh, bw = top - bottom, W - left - gap - cbw - right
        if bw < 30 or bh < 30:                            # 小到放不下：用以前的比例
            self.ax_img.set_position([0.11, 0.43, 0.68, 0.53])
            self.ax_cb.set_position([0.82, 0.43, 0.03, 0.53])
            return
        iw = min(bw, bh / a)
        ih = iw * a
        xi = (W - (left + iw + gap + cbw + right)) / 2 + left
        yi = bottom + (bh - ih) / 2
        self.ax_img.set_position([xi / W, yi / H, iw / W, ih / H])
        self.ax_cb.set_position([(xi + iw + gap) / W, yi / H, cbw / W, ih / H])
        self._fit_title(W - xi - 0.08 * dpi)

    def _fit_title(self, avail):
        """檔名標題太長（視窗窄）：中間用「…」縮短，留下開頭和最後的編號、副檔名，不會超出圖。"""
        full = getattr(self, "_title_full", "") if self.z is not None else ""
        if not full:
            return
        t = self.ax_img._left_title
        key = (full, int(avail), float(self.fig.dpi))
        hit = getattr(self, "_title_fit", None)
        if hit is not None and hit[0] == key:                  # 一樣的檔名、一樣的寬度：不用再量一次
            t.set_text(hit[1])
            return
        try:
            r = self.canvas.get_renderer()
            t.set_text(full)
            if t.get_window_extent(r).width <= avail:
                self._title_fit = (key, full)
                return

            def cand(k):
                return full[:(k + 1) // 2] + "…" + full[len(full) - k // 2:]
            lo, hi, best = 2, len(full) - 1, cand(2)
            while lo <= hi:
                mid = (lo + hi) // 2
                t.set_text(cand(mid))
                if t.get_window_extent(r).width <= avail:
                    best, lo = cand(mid), mid + 1
                else:
                    hi = mid - 1
            t.set_text(best)
            self._title_fit = (key, best)
        except Exception:
            t.set_text(full)

    # ================================================================== 檔案
    def pick_folder(self):
        p = FH.ask_dir("afm", self.app.root, "選 AFM 資料夾", initialdir=self.folder or None)
        if p:
            self.set_folder(p)

    def pick_files(self):
        ps = FH.ask_open("afm", self.app.root, "選 AFM 檔", multiple=True, initialdir=self.folder or None)
        if ps:
            self.set_folder(os.path.dirname(ps[0]), select=ps[0])

    def set_folder(self, folder, select=None):
        if not folder or not os.path.isdir(folder):
            return
        from . import recent
        recent.add(self.app, "AFM", folder)
        self.folder = folder
        self.st["folder"] = folder
        self.head.set_path(folder, fg=T.TEXT)
        self.files = []
        for p in AIO.list_files(folder):
            n = AIO.parse_name(p)
            self.files.append({"path": p, "name": os.path.basename(p), "channel": n["channel"], "info": n})
        self.refresh_list(select)
        self.update_start()
        self.app.save_state_soon()

    def _fit_list(self, W):
        """清單兩欄剛好放滿：很窄時先收起「通道」（檔名裡就有），不會被切掉半個字。"""
        self.thumbs.show(W >= T.px(180))
        room = W - self.thumbs.width
        cols = ("name", "info") if room >= T.px(180) else ("name",)
        if tuple(self.tree.cget("displaycolumns")) != cols:
            self.tree.configure(displaycolumns=cols)
        w = max(T.px(80), room - (T.px(84) if len(cols) > 1 else 0) - 2)
        if abs(int(self.tree.column("name", "width")) - w) > 1:
            self.tree.column("info", width=T.px(84), stretch=False)
            self.tree.column("name", width=w)
        self.thumbs.fit_names()

    def _thumb(self, path):
        """這個檔的影像小圖（在背景叫）：去掉傾斜、裁成方的；顏色 = 這一頁現在的色盤。"""
        import numpy as np
        from matplotlib import colormaps

        from ..core import thumbs as TH
        img = AIO.read(path)
        lut = (np.asarray(colormaps.get_cmap(self.st.get("cmap", "afmhot"))(np.arange(256)))[:, :3] * 255).astype("uint8")
        return TH.image_tile(img.data, self.thumbs.w, self.thumbs.h, T.CARD, lut)

    def refresh_list(self, select=None):
        self.st["only_height"] = bool(self.only_h.get())
        t = self.tree
        t.delete(*t.get_children())
        shown = 0
        for f in self.files:
            ch = f["channel"].lower()
            if self.only_h.get() and not (("height" in ch or "topo" in ch) or AIO.is_multi(f["path"])):
                continue
            t.insert("", "end", iid=f["path"], image=self.thumbs.image(f["path"]), values=(f["name"], f["channel"] + (" " + f["info"]["dir"][:1] if f["info"]["dir"] else "")))
            shown += 1
        self._names = {f["path"]: f["name"] for f in self.files}
        self.thumbs.fit_names(force=True)
        self.thumbs.changed()
        self.count.configure(text=f"{shown} 個")
        hint = getattr(self, "_list_hint", None)
        if hint is not None:
            if not getattr(self, "folder", None):
                hint.set_text("還沒有選資料夾", True)
            elif self.files:
                hint.set_text("沒有高度圖\n（取消上面的「只看高度」）", False)
            else:
                hint.set_text("這個資料夾裡沒有 AFM 檔", True)
            hint.refresh()
        sel = select or self.st.get("file")
        if sel and t.exists(sel):
            t.selection_set(sel)
            t.see(sel)

    def _on_pick(self):
        s = self.tree.selection()
        if s:
            self.open_soon(s[0])

    # ---------------------------------------------------------------- v0.102：大張的影像先在背景讀好、算好
    BIG_BYTES = 1_500_000                   # 檔案比這個大（大約 512×512 以上）才走背景；小的直接開，和以前一樣

    def open_soon(self, path):
        """使用者點了一個檔：大張的在背景讀檔、校正（正反方向兩張），算好才換上去，畫面不會停住。
        算出來的和直接開（open_file）是同一個函式、同樣的參數，結果一樣。"""
        self._soon = gen = object()                         # 又點了別的檔：前一個算好也不換上去
        try:
            big = os.path.getsize(path) >= self.BIG_BYTES
        except OSError:
            big = False
        if not big:
            self.open_file(path)
            return
        self.app.status(f"開 {os.path.basename(path)}…（影像比較大，在背景校正）")
        partner = AIO.partner_path(path) if self.pair_var.get() else None

        def read():
            imgs = {}
            for p in filter(None, (path, partner)):
                try:
                    imgs[p] = AIO.read(p)
                except Exception:                           # 讀不了：等一下 open_file 會說原因
                    pass
            self.app.post(("call", lambda: params(imgs)))

        def params(imgs):                                   # 主執行緒：這個檔上次用的校正參數（和 open_file 一樣的規則）
            if self._soon is not gen or self.app.dead:
                return
            if path not in imgs:
                self.open_file(path)
                return
            snap = self.hist().get_last(path, imgs[path].shape) if self.auto_restore.get() else None
            p = self.current_params() if not snap else self._snap_params(snap)
            self.app.submit(lambda: calc(imgs, p), sci=True)

        def calc(imgs, p):
            got = {}
            for q, im in imgs.items():
                info = {}
                try:
                    got[q] = PR.process(im.data, p, info) + (info,)
                except Exception:
                    pass
            self.app.post(("call", lambda: show(imgs, p, got)))

        def show(imgs, p, got):
            if self._soon is not gen or self.app.dead:
                return
            self._ready = {"imgs": imgs, "params": p, "out": got}
            try:
                self.open_file(path)
            finally:
                self._ready = None
        self.app.submit(read, sci=True)

    def _snap_params(self, snap):
        """apply_snapshot 之後 current_params() 會是什麼（不動介面）：背景先算用。對不上的話 _process 會重算，不會用錯。"""
        p = dict(self.current_params(), **{k: v for k, v in (snap.get("params") or {}).items()
                                           if k in ("level", "rows", "mask", "zero", "mask_thr", "mask_grow", "mask_invert",
                                                    "scars", "three_r") and v is not None})
        three = [tuple(float(v) for v in q[:2]) for q in snap.get("three") or [] if len(q) >= 2]
        p["three"] = [(q[0] - 0.5, q[1] - 0.5) for q in three] if len(three) >= 3 else None
        return p

    def _read(self, path):
        r = getattr(self, "_ready", None)
        return r["imgs"][path] if r and path in r["imgs"] else AIO.read(path)

    def _process(self, path, data, params, info=None):
        """PR.process；背景已經用一樣的參數算好就直接拿。"""
        r = getattr(self, "_ready", None)
        if r and path in r["out"] and r["params"] == params:
            z, mask, log, inf = r["out"][path]
            if info is not None:
                info.update(inf)
            return z, mask, list(log)
        return PR.process(data, params, info)

    def open_file(self, path):
        try:
            img = self._read(path)
        except Exception as e:
            self.app.status(f"讀不了 {os.path.basename(path)}：{e}。{FH.explain('afm')}", "error")
            return None
        same = self.img is not None and self.img.shape == img.shape
        self.flush()
        self.img = img
        self.st["file"] = path
        self.line = None
        self.rect = None
        self.v3d = None
        self._undo_reset()
        self.three = []
        self.spans = []
        self.pair = None
        self._suggest = None
        self._sel_box = None
        self._img_view = None
        if not same:
            self.boxes = []              # 同樣大小的影像（例如同一次掃描的另一個通道）保留框
        snap = self.hist().get_last(path, img.shape) if self.auto_restore.get() else None
        if snap:
            self.apply_snapshot(snap)    # 上次在這個檔案上的線、框、校正參數
        n = AIO.parse_name(path)
        meta = img.meta
        info = [f"{img.channel}　{img.shape[1]}×{img.shape[0]} pixel　{img.xreal:g}×{img.yreal:g} µm"]
        if n["sample"]:
            info.append(f"樣品 {n['sample']}　日期 {AIO.date_text(n['date']) or n['date']}" + (f"　#{n['num']}" if n["num"] else ""))
        if meta.get("mode"):
            info.append(f"{meta.get('mode')}　{meta.get('direction', '')}　掃描速度 {meta.get('rate', 0):g} Hz")
        self.info_lab.configure(text="\n".join(info))
        self.reprocess()
        if snap:
            self.app.status(f"已還原上次在這個檔案上的線和框（{snap.get('time', '')[5:16]}）", "ok")
        elif self.meas_var.get() == "boxes" and not self.boxes:
            self.suggest_boxes()
        self._refresh_hist()
        if self.app.current is self:
            self.app.note_work(path, "AFM")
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
        p["three"] = [(q[0] - 0.5, q[1] - 0.5) for q in self.three] if len(self.three) >= 3 else None
        try:
            p["three_r"] = self._three_r()
        except (tk.TclError, ValueError):
            p["three_r"] = 1
        return p

    BIG_PX = 300_000                        # 比這個大（大約 550×550 以上）改校正參數才走背景；小的當場算完，和以前一樣

    def reprocess_soon(self):
        """v0.103：使用者改了校正參數。大張的在背景算好才換上去（用同一個 PR.process、同樣的參數，結果一樣）。"""
        self._soon_p = None
        if self.img is None or self.img.data.size < self.BIG_PX:
            self.reprocess()
            return
        self._soon_p = gen = object()                       # 又改了參數、換了檔：前一個算好也不用
        img, p = self.img, self.current_params()
        self.app.status("重新校正中…（影像比較大，在背景算）")

        def calc():
            info, out = {}, {}
            try:
                out[img.path] = PR.process(img.data, p, info) + (info,)
            except Exception:                               # 算不了：reprocess 會再試一次並寫出原因
                pass
            self.app.post(("call", lambda: show(out)))

        def show(out):
            if self._soon_p is not gen or self.app.dead or self.img is not img:
                return
            self._ready = {"imgs": {}, "params": p, "out": out}
            try:
                self.reprocess()
            finally:
                self._ready = None
            self.app.status("校正好了", "ok")
        self.app.submit(calc, sci=True)

    def settle(self):
        """參數改了、背景還沒算好就要用結果（寫入樣品、匯出、存量測）：當場算完，不會用到舊參數的數字。"""
        if getattr(self, "_soon_p", None) is not None:
            self.reprocess()

    def reprocess(self):
        self._soon_p = None                                 # 等一下就是最新的：背景在算的那一份不用了
        if self.img is None:
            return
        p = self.current_params()
        self.params = p
        self.st["params"] = {k: v for k, v in p.items() if k != "three"}
        self.app.save_state_soon()
        self.info = {}
        try:
            self.z, self.mask, self.log = self._process(self.img.path, self.img.data, p, self.info)
        except Exception as e:
            self.z, self.mask, self.log = self.img.data.copy(), np.zeros(self.img.shape, bool), [f"校正失敗：{e}"]
        self.pair = None                      # 另一個方向的影像（需要時才讀）
        self.log_lab.configure(text="　→　".join(self.log) + self._level_details())
        self._show_three()
        self._fill_three()
        if self.line is None:
            self.line = self._auto_line()
        if self._suggest is not None:
            self._compute_suggest()               # 遮罩變了：建議的框跟著變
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
        self._draw_marks()
        self.canvas.draw_idle()
        self.app.status("在影像上點三個基板上的點（定義平面）；點完會自動校正，之後可以拖十字微調")

    # ================================================================== 畫
    def draw_image(self):
        if self.z is None:
            return self._empty()
        if getattr(self, "_start", None) is not None:
            self._start.hide()
        raw = self.showing_raw()
        z = np.asarray(self.img.data, float) if raw else self.z
        ax = self.ax_img
        ax.clear()
        self.ax_cb.clear()
        self.ax_cb.set_visible(True)
        lo, hi = np.percentile(z, [1, 99.5])
        ext = (0, self.img.xreal, self.img.yreal, 0)
        mp = (self.result or {}).get("map") if self.meas_var.get() == "map" and not raw else None
        if mp and mp.get("ok") and mp["t"].shape == z.shape:
            ax.imshow(z, cmap="gray", origin="upper", extent=ext, vmin=lo, vmax=hi, interpolation="nearest", alpha=0.55)
            tl, th = np.nanpercentile(mp["t"], [1, 99])
            im = ax.imshow(np.ma.masked_invalid(mp["t"]), cmap="viridis", origin="upper", extent=ext, vmin=tl, vmax=th,
                           interpolation="nearest")
            self.fig.colorbar(im, cax=self.ax_cb, label=f"厚度 ({self.img.unit})")
            mean = mp["mean"]
            try:
                ax.contour(np.linspace(0, self.img.xreal, z.shape[1]), np.linspace(0, self.img.yreal, z.shape[0]),
                           np.nan_to_num(mp["ts"], nan=-1e9), [mean], colors=["white"], linewidths=0.7, linestyles="--")
            except Exception:
                pass
            im = None
        else:
            im = ax.imshow(z, cmap=self.st.get("cmap", "afmhot"), origin="upper", extent=ext, vmin=lo, vmax=hi,
                           interpolation="nearest")
        if self.mask is not None and self.mask.any() and im is not None and not raw:
            ax.contour(np.linspace(0, self.img.xreal, z.shape[1]), np.linspace(0, self.img.yreal, z.shape[0]),
                       self.mask.astype(float), [0.5], colors=["#22d3ee"], linewidths=0.6, alpha=0.7)
        if im is not None:
            self.fig.colorbar(im, cax=self.ax_cb, label=f"高度 ({self.img.unit})" + ("（原始）" if raw else ""))
        ax.grid(bool(self.st.get("img_grid", False)))           # v0.111：影像預設不畫格線（「顯示與其他工具」可以打開）
        ax.set_xlabel("x (µm)", fontsize=8)
        ax.set_ylabel("y (µm)", fontsize=8)
        ax.tick_params(labelsize=7)
        self._title_full = os.path.basename(self.img.path) + ("（原始，整平前）" if raw else "")
        ax.set_title(self._title_full, fontsize=8, loc="left")
        ax.set_xlim(0, self.img.xreal)
        ax.set_ylim(self.img.yreal, 0)
        view = getattr(self, "_img_view", None)
        if view is not None and view[0] == self.img.path:          # 放大中：重畫後還是看同一塊
            ax.set_xlim(view[1])
            ax.set_ylim(view[2])
        self._place_axes()
        self._draw_marks()
        self.canvas.draw_idle()

    def _zoomed(self, ax, at_home):
        if ax is self.ax_img and self.img is not None:
            self._img_view = None if at_home else (self.img.path, ax.get_xlim(), ax.get_ylim())
            self._place_axes()

    def _draw_marks(self):
        from matplotlib.patches import Rectangle
        ax = self.ax_img
        for art in list(ax.lines) + list(ax.patches) + list(ax.texts):
            art.remove()
        for art in list(ax.collections):            # 顆粒的外框（等高線）
            if art.get_gid() == "grains":
                art.remove()
        dx, dy = self.img.dx, self.img.dy
        mode = self.meas_var.get()
        if mode == "line" and self.line is not None and self._n_lines() > 1:
            multi = (self.result or {}).get("multi")
            ls = [(m["k"], m["line"]) for m in multi] if multi else self.lines()
            for k, ((a0, b0), (a1, b1)) in ls:
                ax.plot([a0 * dx, a1 * dx], [b0 * dy, b1 * dy], "-", color="#a5f3fc", lw=0.9)
                ax.text(a1 * dx, b1 * dy, f" {k + 1}", color="#cffafe", fontsize=6, va="center")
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
        if mode == "rough":
            self._draw_grains(ax, dx, dy)
        if mode in ("rect", "rough") and self.rect is not None and \
                (mode == "rect" or self.rough_region.get() == ROUGH_REGIONS[0]):
            c0, r0, c1, r1 = self.rect
            ax.add_patch(Rectangle((min(c0, c1) * dx, min(r0, r1) * dy), abs(c1 - c0) * dx, abs(r1 - r0) * dy,
                                   fill=False, ec="#22d3ee", lw=1.5))
        if mode == "boxes":
            ns = nt = 0
            for i, (kind, c0, r0, c1, r1) in enumerate(self.boxes):
                col = "#3b82f6" if kind == "sub" else "#ef4444"
                if kind == "sub":
                    ns += 1
                    lab = f"基{ns}"
                else:
                    nt += 1
                    lab = f"F{nt}"
                sel = i == self._sel_box
                if sel:                                 # 選取的框：外面加一圈黃色
                    ax.add_patch(Rectangle((min(c0, c1) * dx, min(r0, r1) * dy), abs(c1 - c0) * dx, abs(r1 - r0) * dy,
                                           fill=False, ec="#facc15", lw=3.4))
                ax.add_patch(Rectangle((min(c0, c1) * dx, min(r0, r1) * dy), abs(c1 - c0) * dx, abs(r1 - r0) * dy,
                                       fill=False, ec=col, lw=1.6))
                ax.text(min(c0, c1) * dx, min(r0, r1) * dy, lab + (" ✓" if sel else ""), color="white", fontsize=7,
                        va="bottom", bbox=dict(fc=col, ec="none", pad=1))
            sg = self._suggest
            if sg is not None:
                for xs, ys in _outlines(sg.get("others")):       # 避開的別的 flake / 髒東西
                    ax.plot((xs + 0.5) * dx, (ys + 0.5) * dy, "-", color="#fb923c", lw=1.3)
                ns = 0
                for kind, c0, r0, c1, r1 in sg["boxes"]:
                    col = "#93c5fd" if kind == "sub" else "#fca5a5"
                    ns += kind == "sub"
                    ax.add_patch(Rectangle((c0 * dx, r0 * dy), (c1 - c0) * dx, (r1 - r0) * dy, fill=False, ec=col,
                                           lw=1.6, ls="--"))
                    ax.text(c0 * dx, r0 * dy, f"基{ns}?" if kind == "sub" else "F?", color="#111827", fontsize=7,
                            va="bottom", bbox=dict(fc=col, ec="none", pad=1, alpha=0.9))
        if self._drag_rect is not None:
            c0, r0, c1, r1 = self._drag_rect
            ax.add_patch(Rectangle((min(c0, c1) * dx, min(r0, r1) * dy), abs(c1 - c0) * dx, abs(r1 - r0) * dy,
                                   fill=False, ec="#facc15", lw=1.2, ls="--"))
        if mode == "map":
            mp = (self.result or {}).get("map") or {}
            if mp.get("ok"):
                for key, mk, col, lab in (("max", "^", "#ef4444", "最厚"), ("min", "v", "#3b82f6", "最薄"),
                                          ("avg", "o", "#ffffff", "平均")):
                    c, r = mp["pos"][key]
                    val = {"max": mp["tmax"], "min": mp["tmin"], "avg": mp["mean"]}[key]
                    ax.plot([(c + 0.5) * dx], [(r + 0.5) * dy], mk, color=col, ms=9, mec="#111827", mew=1)
                    # 三個標籤錯開（上 / 下 / 中），靠右邊的放左邊，免得疊在一起或跑出影像
                    right = c > 0.7 * self.img.shape[1]
                    # 最厚、最薄：上面那一個的標籤放上面、下面那一個放下面（兩點靠很近也不會疊在一起）
                    max_up = mp["pos"]["max"][1] <= mp["pos"]["min"][1]
                    oy = {"max": 10 if max_up else -11, "min": -11 if max_up else 10, "avg": 0}[key]
                    ax.annotate(f"{lab} {val:.1f}", ((c + 0.5) * dx, (r + 0.5) * dy), xytext=(-7 if right else 7, oy),
                                textcoords="offset points", color="white", fontsize=7, va="center",
                                ha="right" if right else "left", annotation_clip=False,
                                bbox=dict(fc="#111827", ec="none", alpha=0.6, pad=1))
        if self._val("level") == "three" or self._picking3:
            try:
                px_per = ax.get_window_extent().width / max(self.img.shape[1], 1)     # 螢幕 pixel / 影像 pixel
                rad_pt = (self._three_r() + 0.5) * px_per * 72 / self.fig.dpi
            except Exception:
                rad_pt = 4
            for i, q in enumerate(self.three):
                ax.plot([q[0] * dx], [q[1] * dy], "+", color="#4ade80", ms=13, mew=2)
                ax.plot([q[0] * dx], [q[1] * dy], "o", mfc="none", mec="#4ade80", ms=max(4, 2 * rad_pt), mew=0.8)
                ax.text(q[0] * dx, q[1] * dy, f" {i + 1}", color="#bbf7d0", fontsize=8, fontweight="bold",
                        va="bottom")

    # ================================================================== 量測
    def _hint(self, parent, text, bg=None):
        lab = fit_label(tk.Label(parent, text=text, bg=bg or T.CARD, fg=T.FAINT, font=T.font(8), anchor="w",
                                 justify="left"), 14)
        lab.pack(fill="x", pady=(1, 2))
        from .widgets import fold_hint
        return fold_hint(lab, text)                          # v0.117：平常只留第一句，點一下看全部

    def reveal_for(self, w):
        """要指的按鈕在別的量法面板裡（例如自動框在「平台框選」）→ 先切到那個量法；在收起來的校正裡 → 先展開；
        在收起來的「顯示與其他工具」「量測紀錄」裡 → 先展開（v0.64）。"""
        for key, part in getattr(self, "_fold_parts", {}).items():
            m = w
            while m is not None:
                if m is part["body"]:
                    if not part["open"]:
                        self.toggle_fold(key, True)
                    return True
                m = getattr(m, "master", None)
        m = w
        while m is not None:                                 # v0.77：線寬、平行線也在收起來的那一段裡
            if m is self.lineadv:
                if self.meas_var.get() != "line":
                    self.meas_var.set("line")
                    self._meas_changed()
                if not self._lineadv_open:
                    self.toggle_lineadv(True)
                return True
            m = getattr(m, "master", None)
        m = w
        while m is not None:
            if m is self.calib_body:
                if not self.calib_body.winfo_ismapped():
                    self.toggle_calib(True)
                return True
            m = getattr(m, "master", None)
        for k, f in (("line", self.line_frame), ("boxes", self.box_frame), ("map", self.map_frame),
                     ("rect", self.rect_frame), ("rough", self.rough_frame)):
            m = w
            while m is not None:
                if m is f:
                    if self.meas_var.get() != k:
                        self.meas_var.set(k)
                        self._meas_changed()
                    return True
                m = getattr(m, "master", None)
        return False

    def toggle_lineadv(self, on=None, save=True):
        """「▸ 座標、台階判斷」：展開 / 收起 Line profile 的起點終點座標、台階判斷、邊緣不算、平台高度取。"""
        on = (not self._lineadv_open) if on is None else bool(on)
        self._lineadv_open = on
        try:
            if on and not self.lineadv.winfo_manager():
                self.lineadv.pack(fill="x", after=self.lineadv_row)
            elif not on and self.lineadv.winfo_manager():
                self.lineadv.pack_forget()
            self.lineadv_btn.configure(text=("▾ " if on else "▸ ") + LINEADV)
        except tk.TclError:
            return on
        self.lineadv_summary()
        if save:
            self.st["lineadv_open"] = on
            self.app.save_state_soon()
        return on

    def lineadv_summary(self):
        """收起來時那一行摘要：台階判斷、邊緣不算、平台高度取（展開時不用重複寫）。"""
        if getattr(self, "lineadv_lab", None) is None:
            return ""
        if self._lineadv_open:
            text = ""
        else:
            margin = self.margin_var.get().strip()
            try:
                n = int(self.nlines.get() or 1)
            except (tk.TclError, ValueError):
                n = 1
            try:
                wpx = int(self.width_var.get() or 1)
            except (tk.TclError, ValueError):
                wpx = 1
            par = f"；平行線 {n} 條" if n > 1 else ""
            text = f"線寬 {wpx} px{par}；台階：{self.step_method.get()}；邊緣不算：{margin + ' µm' if margin else '自動'}；平台取{self.stat_var.get()}"
        try:
            if str(self.lineadv_lab.cget("text")) != text:
                self.lineadv_lab.configure(text=text)
        except tk.TclError:
            pass
        return text

    def _show_meas_frame(self):
        mode = self.meas_var.get()
        for k, f in (("line", self.line_frame), ("boxes", self.box_frame), ("map", self.map_frame),
                     ("rect", self.rect_frame), ("rough", self.rough_frame)):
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
        self.lineadv_summary()
        self._show_meas_frame()
        self.measure()

    def _width(self):
        try:
            return max(1, min(51, int(self.width_var.get() or 1)))
        except (tk.TclError, ValueError):
            return 5

    def _n_lines(self):
        try:
            return max(1, min(15, int(self.nlines.get() or 1)))
        except (tk.TclError, ValueError):
            return 1

    def _map_erode(self):
        try:
            return max(0, min(50, int(self.map_erode.get() or 0)))
        except (tk.TclError, ValueError):
            return 3

    def _three_r(self):
        try:
            return max(0, min(15, int(self.three_r.get() or 0)))
        except (tk.TclError, ValueError):
            return 1

    def _meas_changed(self):
        self.st["meas"] = self.meas_var.get()
        self._show_meas_frame()
        if self.meas_var.get() in ("rect", "rough") and self.rect is None and self.z is not None:
            ny, nx = self.z.shape
            self.rect = (0, 0, nx - 1, ny - 1)
        if self.meas_var.get() != "boxes":
            self._suggest = None
            self._sel_box = None
        if self.z is not None:
            self.draw_image()
            self.measure()
            if self.meas_var.get() == "boxes" and not self.boxes and self._suggest is None:
                self.suggest_boxes()              # 還沒有框：先自動判讀，問要不要套用

    def clear_spans(self):
        self.spans = []
        self.measure()

    def undo_box(self):
        if self.boxes:
            self.boxes.pop()
            self._sel_box = None
            self.draw_image()
            self.measure()

    def clear_boxes(self):
        self.boxes = []
        self._sel_box = None
        self.draw_image()
        self.measure()

    def delete_box(self, i=None):
        i = self._sel_box if i is None else i
        if self.meas_var.get() != "boxes" or i is None or not 0 <= i < len(self.boxes):
            return
        self.boxes.pop(i)
        self._sel_box = None
        self.draw_image()
        self.measure()

    def toggle_box(self):
        i = self._sel_box
        if i is None or not 0 <= i < len(self.boxes):
            self.app.status("先在影像上點一下要換的框", "warn")
            return
        k, *rest = self.boxes[i]
        self.boxes[i] = ("top" if k == "sub" else "sub", *rest)
        self.draw_image()
        self.measure()

    def _norm_box(self, box):
        """框整理成左上 → 右下、夾在影像裡、至少 1 pixel。"""
        k, c0, r0, c1, r1 = box
        ny, nx = self.z.shape
        c0, c1 = sorted((float(np.clip(c0, 0, nx)), float(np.clip(c1, 0, nx))))
        r0, r1 = sorted((float(np.clip(r0, 0, ny)), float(np.clip(r1, 0, ny))))
        c1, r1 = max(c1, min(c0 + 1, nx)), max(r1, min(r0 + 1, ny))
        return k, c0, r0, c1, r1

    def _hit_box(self, q):
        """滑鼠點到哪一個框：(編號, 拖的邊 {l, r, t, b} 或空 = 整個移動)；沒點到 = None。"""
        try:
            per = self.ax_img.get_window_extent().width / max(self.img.shape[1], 1)
        except Exception:
            per = 4.0
        tol = max(0.8, 6.0 / max(per, 1e-6))              # 6 個螢幕 pixel
        c, r = q
        for i in range(len(self.boxes) - 1, -1, -1):
            _, c0, r0, c1, r1 = self.boxes[i]
            cl, cr = sorted((c0, c1))
            rt, rb = sorted((r0, r1))
            if not (cl - tol <= c <= cr + tol and rt - tol <= r <= rb + tol):
                continue
            edges = set()
            if abs(c - cl) <= tol:
                edges.add("l")
            elif abs(c - cr) <= tol:
                edges.add("r")
            if abs(r - rt) <= tol:
                edges.add("t")
            elif abs(r - rb) <= tol:
                edges.add("b")
            if edges or (cl < c < cr and rt < r < rb):
                return i, edges
        return None

    # ---- 自動框
    def _compute_suggest(self):
        p = self.current_params()
        grow = int(p.get("mask_grow") or 0) if p.get("mask") in ("auto", "manual") else 0
        try:
            gap, inset = max(0, int(self.auto_gap.get())), max(0, int(self.auto_inset.get()))
        except (tk.TclError, ValueError):
            gap, inset = 4, 3
        self.st.update(auto_gap=gap, auto_inset=inset)
        mask = self.mask if self.mask is not None else np.zeros(self.z.shape, bool)
        r = M.auto_boxes(mask, gap=gap, inset=inset, grow=grow)
        r["gap"], r["inset"] = gap, inset
        r["preview"] = None
        if r["boxes"]:
            r["preview"] = M.box_step(self.z, [self._idx_box(b) for b in r["boxes"]], self.img.dx, self.img.dy,
                                      bool(self.box_level.get()), self._stat())
        self._suggest = r
        self._fill_suggest()
        return r

    def _fill_suggest(self):
        r = self._suggest
        if r is None:
            self.sug_frame.pack_forget()
            return
        unit = self.img.unit
        n_sub = sum(1 for b in r["boxes"] if b[0] == "sub")
        n_top = sum(1 for b in r["boxes"] if b[0] == "top")
        txt = [f"✧ 自動判讀：flake 框 {n_top} 個（紅色虛線，從 flake 的邊內縮 {r['inset']} pixel）、"
               f"基板框 {n_sub} 個（藍色虛線，離遮罩 {r['gap']} pixel，框寬 {r['width']} pixel）"]
        if r["n_others"]:
            txt.append(f"避開了 {r['n_others']} 片別的東西（橘色線）")
        pv = r.get("preview") or {}
        if pv.get("ok"):
            txt.append(f"預估高度差 {abs(pv['h']):.2f} ± {pv['s_h']:.2f} {unit}"
                       + (f"（基板框之間差 {pv['spread']:.2f}）" if pv.get("planar") else ""))
        for _, why in r["skipped"]:
            txt.append("· " + why)
        if r["ok"]:
            txt.append("要套用嗎？套用之後還可以拖拉微調。" + ("（「套用」會取代現在的框）" if self.boxes else ""))
        else:
            txt.append("⚠ " + (r["reason"] or "找不到可以放的框"))
        self.sug_lab.configure(text="\n".join(txt))
        state = "normal" if r["boxes"] else "disabled"
        self.sug_ok.configure(state=state)
        self.sug_add.configure(state=state if self.boxes else "disabled")
        self.sug_frame.pack(fill="x", pady=(6, 0))

    def suggest_boxes(self):
        """依遮罩自動在 flake 四周框基板、在 flake 內縮一圈框頂 → 先畫虛線預覽，問要不要套用。"""
        if self.z is None or self.img is None:
            return None
        if self.meas_var.get() != "boxes":
            self.meas_var.set("boxes")
            self.st["meas"] = "boxes"
            self._show_meas_frame()
        r = self._compute_suggest()
        self._draw_marks()
        self.canvas.draw_idle()
        return r

    def apply_suggest(self, add=False):
        r = self._suggest
        if r is None or not r["boxes"]:
            return
        self.boxes = (list(self.boxes) if add else []) + [tuple(b) for b in r["boxes"]]
        self._suggest = None
        self._sel_box = None
        self.sug_frame.pack_forget()
        self.box_kind.set("sub")
        self.draw_image()
        self.measure()
        t = self.thickness()[0]
        self.app.status("已套用自動框" + (f"：{t:.2f} {self.img.unit}" if t is not None else "") + "（可以拖拉微調）", "ok")

    def dismiss_suggest(self):
        self._suggest = None
        self.sug_frame.pack_forget()
        if self.z is not None:
            self._draw_marks()
            self.canvas.draw_idle()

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

    def _spacing_px(self):
        """平行線的間距（pixel）：空白 = 自動（線寬和 4 pixel 取大的，線不會重疊）。"""
        v = _num(self.spacing_var.get())
        self.st["spacing"] = self.spacing_var.get().strip()
        auto = max(int(self.width_var.get() or 1), 4)
        if v is None or v <= 0:
            self.spacing_lab.configure(text=f"間距空白 = 自動：{auto * self.img.dx:.2f} µm（線不會重疊）" if self.img else "")
            return float(auto)
        self.spacing_lab.configure(text="")
        return v / self.img.dx

    def lines(self):
        """要量的線：[(編號, ((c0, r0), (c1, r1)))]（平行線 = 1 條時就是那一條）。"""
        if self.line is None or self.z is None:
            return []
        n = self._n_lines()
        if n == 1:
            return [(0, self.line)]
        return M.parallel_lines(self.line, n, self._spacing_px(), self.z.shape)

    def _line_step(self, z, line):
        (c0, r0), (c1, r1) = line
        # 顯示的座標：pixel i 的中心在 i + 0.5；取樣用 index（中心在 i）
        d, v = M.profile(z, (c0 - 0.5, r0 - 0.5), (c1 - 0.5, r1 - 0.5), int(self.width_var.get() or 1),
                         self.img.dx, self.img.dy)
        spans = self.spans if (self._method() == "manual" and self.spans) else None
        method = "common" if self._method() == "common" else "baseline"
        return d, v, M.profile_step(d, v, method, self._margin(), spans, self._stat())

    def _idx_box(self, box):
        kind, c0, r0, c1, r1 = box
        return kind, c0 - 0.5, r0 - 0.5, c1 - 0.5, r1 - 0.5

    def _measure_z(self, z, mask=None):
        """在一張影像上量（給目前這張和另一個方向的那張共用）。"""
        mode = self.meas_var.get()
        if mode == "line" and self.line is not None:
            ls = self.lines()
            multi = []
            for k, ln in ls:
                d, v, st = self._line_step(z, ln)
                multi.append({"k": k, "line": ln, "profile": (d, v), "step": st})
            if not multi:
                d, v, st = self._line_step(z, self.line)
                multi = [{"k": 0, "line": self.line, "profile": (d, v), "step": st}]
            n = self._n_lines()
            main = min(multi, key=lambda m: abs(m["k"] - (n - 1) / 2))
            out = {"profile": main["profile"], "step": main["step"]}
            if n > 1:
                hs = [abs(m["step"]["h"]) for m in multi if m["step"].get("ok")]
                out["multi"] = multi
                out["multi_h"] = hs
                out["n_req"] = n
            return out
        if mode == "boxes":
            return {"boxes": M.box_step(z, [self._idx_box(b) for b in self.boxes], self.img.dx, self.img.dy,
                                        bool(self.box_level.get()), self._stat())}
        if mode == "map":
            return {"map": self._map(z, mask)}
        if mode == "rough":
            return self._rough(z, mask)
        region = None
        if self.rect is not None:
            c0, r0, c1, r1 = self.rect
            region = M.rect_mask(z.shape, c0 - 0.5, r0 - 0.5, c1 - 0.5, r1 - 0.5)
        ht = M.histogram_thickness(z, region)
        msk = mask if mask is not None else np.zeros(z.shape, bool)
        sub = (region & ~msk) if region is not None else ~msk
        return {"hist": ht, "rough": M.roughness(z, sub if sub.any() else region)}

    def rough_opts(self):
        thr = _num(self.grain_thr.get(), None)
        try:
            mn = max(1, min(200, int(self.grain_min.get() or 1)))
        except (tk.TclError, ValueError):
            mn = 4
        return {"region": self.rough_region.get(), "split": bool(self.grain_split.get()),
                "pits": bool(self.grain_pits.get()), "min_px": mn, "thr": "" if thr is None else thr,
                "method": next((k for k, t in GRAIN_METHODS if t == self.grain_method.get()), "otsu")}

    def _rough(self, z, mask):
        """粗糙度（ISO 25178）＋ 顆粒：範圍 = 框、基板（遮罩外）、flake 上（遮罩內）或整張。"""
        o = self.rough_opts()
        self.st["rough"] = o
        msk = mask if mask is not None else np.zeros(z.shape, bool)
        reg, note = o["region"], ""
        if reg == ROUGH_REGIONS[0]:
            if self.rect is None:
                region = None
                note = "還沒有框：先用整張（在影像上拖拉畫框）"
            else:
                c0, r0, c1, r1 = self.rect
                region = M.rect_mask(z.shape, c0 - 0.5, r0 - 0.5, c1 - 0.5, r1 - 0.5)
        elif reg == ROUGH_REGIONS[1]:
            region = ~msk if msk.any() else None
            note = "" if msk.any() else "沒有遮罩：用整張（遮罩改成「自動」才分得出基板）"
        elif reg == ROUGH_REGIONS[2]:
            region = msk if msk.any() else None
            note = "" if msk.any() else "遮罩裡沒有 flake：用整張"
        else:
            region = None
        dx, dy = self.img.dx, self.img.dy
        thr = o["thr"] if o["method"] == "manual" and o["thr"] != "" else None
        g = M.grains(z, region, "manual" if thr is not None else "otsu", thr, o["pits"], o["split"], o["min_px"], dx, dy)
        lev, m = M.level_region(z, region)
        return {"rough": M.iso_roughness(z, region, dx, dy), "grains": g, "rough_note": note,
                "rough_hist": lev[m] - (np.median(lev[m]) if m.any() else 0.0)}

    def _draw_grains(self, ax, dx, dy):
        g = (self.result or {}).get("grains") or {}
        lab = g.get("labels")
        if lab is None or not g.get("items"):
            return
        ny, nx = lab.shape
        xs, ys = (np.arange(nx) + 0.5) * dx, (np.arange(ny) + 0.5) * dy
        try:
            cs = ax.contour(xs, ys, (lab > 0).astype(float), levels=[0.5], colors=["#facc15"], linewidths=0.9)
            cs.set_gid("grains")
        except Exception:
            return
        for it in g["items"][:20]:                 # 前 20 大標號碼（太多會擠在一起）
            ax.text((it["c"] + 0.5) * dx, (it["r"] + 0.5) * dy, str(it["i"]), color="#fef08a", fontsize=6,
                    ha="center", va="center", weight="bold")

    def _map(self, z, mask):
        reg, subk = self.map_region.get(), self.map_sub.get()
        self.st.update(map_region=reg, map_sub=subk, map_erode=self._map_erode(),
                       map_smooth=self.map_smooth.get().strip())
        mask = mask if mask is not None else np.zeros(z.shape, bool)
        others = None
        p = self.current_params()
        grow = int(p.get("mask_grow") or 0) if p.get("mask") in ("auto", "manual") else 0
        if reg == MAP_REGIONS[2]:
            flake = np.zeros(z.shape, bool)
            for b in self.boxes:
                if b[0] == "top":
                    flake |= M.rect_mask(z.shape, *self._idx_box(b)[1:])
            if not flake.any():
                return {"ok": False, "reason": "還沒有紅框：先到「平台框選」框要看的那一層"}
            inter = flake & mask
            if inter.sum() > 0.5 * flake.sum():
                flake = inter                      # 框得比較鬆：只算框裡面遮罩到的部分
            else:
                grow = 0
            others = mask & ~flake
        elif reg == MAP_REGIONS[1]:
            flake = mask
        else:
            flake, others = M.largest(mask)
        if not flake.any():
            return {"ok": False, "reason": "遮罩裡沒有 flake：遮罩改成「自動」或手動門檻，或用平台框選的紅框"}
        sub = None
        if subk == MAP_SUBS[1]:
            sub = np.zeros(z.shape, bool)
            for b in self.boxes:
                if b[0] != "top":
                    sub |= M.rect_mask(z.shape, *self._idx_box(b)[1:])
            if not sub.any():
                return {"ok": False, "reason": "還沒有藍框：先到「平台框選」框幾塊基板，或基板參考改成「flake 周圍一圈」"}
        sm = _num(self.map_smooth.get(), 1.0) or 0.0
        return M.thickness_map(z, flake, sub, others, self._map_erode(), max(0.0, sm),
                               dx=self.img.dx, dy=self.img.dy, grow=grow)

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
            im2 = self._read(pp)
            if im2.shape != self.img.shape:
                return None
            z2, m2, _ = self._process(pp, im2.data, self.params)
        except Exception:
            return None
        self.pair = (pp, z2, m2)
        return self.pair

    def measure(self):
        self.lineadv_summary()                               # 邊緣、平台高度改了：收起來那一行摘要跟著改
        if self.z is None:
            return None
        self.st.update(width=int(self.width_var.get() or 1), flat=bool(self.flat_var.get()), stat=self._stat(),
                       box_level=bool(self.box_level.get()), pair=bool(self.pair_var.get()),
                       nlines=self._n_lines())
        res = self._measure_z(self.z, self.mask)
        pr = self._pair() if self.meas_var.get() != "rough" else None     # 粗糙度不用另一個方向
        if pr is not None:
            res["pair"] = (pr[0], self._measure_z(pr[1], pr[2]))
        self.result = res
        self._fill_ends()
        if self.meas_var.get() == "map":
            self.draw_image()                      # 厚度分布圖畫在影像上
        else:
            self._draw_marks()
        self._draw_bottom()
        self._dress()
        self._show_result()
        self.canvas.draw_idle()
        self._remember()
        self._undo_note()
        return res

    @staticmethod
    def _reset_axes(ax):
        """清掉圖上的東西，但不重建刻度（ax.clear() 每次都要重做刻度和格線，profile 每量一次就慢 40–60 ms）。"""
        for a in list(ax.lines) + list(ax.patches) + list(ax.collections) + list(ax.texts) + list(ax.images):
            a.remove()
        leg = ax.get_legend()
        if leg is not None:
            leg.remove()
        if ax.get_yscale() != "linear":
            ax.set_yscale("linear")                      # 換回一般刻度（數字格式也跟著換回預設）
        ax.relim()
        ax.set_autoscale_on(True)
        ax.set_xlabel("")
        ax.set_ylabel("")

    def _draw_bottom(self):
        ax = self.ax_pr
        self._reset_axes(ax)
        ax.set_visible(True)
        res = self.result
        unit = self.img.unit
        if "step" in res:
            d, v = res["profile"]
            st = res["step"]
            flat = bool(self.flat_var.get()) and st.get("ok")
            y = v - st["base"] if flat else v
            for m in res.get("multi") or []:          # 平行線：每一條都畫（淡色），中間那條是主要的
                if m["step"] is st:
                    continue
                dm, vm = m["profile"]
                ym = vm - m["step"]["base"] if (flat and m["step"].get("ok")) else vm
                ax.plot(dm, ym, color="#94a3b8", lw=0.7, alpha=0.8, zorder=2)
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
        elif "map" in res:
            mp = res["map"]
            if mp.get("ok"):
                vals = mp["t"][mp["core"]]
                ax.hist(vals, 100, color=self.a["main"], alpha=0.85, histtype="stepfilled")
                for val, col, lab in ((mp["tmin"], "#2563eb", "最薄"), (mp["mean"], "#111827", "平均"),
                                      (mp["tmax"], "#dc2626", "最厚")):
                    ax.axvline(val, color=col, lw=1, ls="--")
                    ax.text(val, ax.get_ylim()[1] * 0.92, f" {lab} {val:.2f}", color=col, fontsize=7, rotation=90,
                            va="top")
            else:
                ax.text(0.5, 0.5, mp.get("reason") or "", ha="center", va="center", transform=ax.transAxes, fontsize=8,
                        color="#6b7280")
            ax.set_xlabel(f"厚度 ({unit})", fontsize=8)
            ax.set_ylabel("pixel 數", fontsize=8)
        elif "boxes" in res:
            bx = res["boxes"]
            if bx.get("ok"):
                zl = bx["zl"]
                lo, hi = np.percentile(zl[bx["sub"] | bx["top"]], [0.5, 99.5])
                bins = np.linspace(lo, hi, 120)
                ax.hist(zl[bx["sub"]], bins, color="#3b82f6", alpha=0.7, label="基板框", histtype="stepfilled")
                ax.hist(zl[bx["top"]], bins, color="#ef4444", alpha=0.7, label="flake 框", histtype="stepfilled")
                ax.axvline(0, color="#1e3a8a", lw=0.8, ls=":")
                ax.axvline(bx["h"], color="#7f1d1d", lw=0.8, ls=":")
                ax.legend(fontsize=7, loc="upper center")
            else:
                ax.text(0.5, 0.5, bx.get("reason") or "", ha="center", va="center", transform=ax.transAxes, fontsize=8,
                        color="#6b7280")
            ax.set_xlabel(f"高度（扣掉基板平面）({unit})", fontsize=8)
            ax.set_ylabel("pixel 數", fontsize=8)
        elif "grains" in res:
            g, v = res["grains"], res.get("rough_hist")
            if v is not None and v.size:
                sgn = -1.0 if g.get("pits") else 1.0
                lo, hi = np.percentile(v, [0.1, 99.9])
                ax.hist(v, bins=120, range=(lo, max(hi, lo + 1e-9)), color=self.a["main"], alpha=0.8,
                        histtype="stepfilled", log=True)
                if g.get("thr") is not None:
                    ax.axvline(sgn * g["thr"], color="#ca8a04", lw=1, ls="--", label=f"顆粒門檻 {sgn * g['thr']:+.2f}")
                    ax.legend(fontsize=7, loc="upper right")
                from matplotlib.ticker import FuncFormatter, NullFormatter
                ax.yaxis.set_major_formatter(FuncFormatter(lambda val, _: f"{val:g}"))    # 不用數學式排版（快很多）
                ax.yaxis.set_minor_formatter(NullFormatter())
            ax.set_xlabel(f"高度（扣掉範圍內的平面，中位數 = 0）({unit})", fontsize=8)
            ax.set_ylabel("pixel 數（對數）", fontsize=8)
        else:
            ht = res["hist"]
            if ht.get("hist") is not None:
                ax.stairs(ht["hist"], ht["edges"], fill=True, color=self.a["main"], alpha=0.8)   # 一個形狀（bar 每格一個，很慢）
                if ht["ok"]:
                    ax.axvline(ht["low"], color="#2563eb", lw=1)
                    ax.axvline(ht["high"], color="#dc2626", lw=1)
            ax.set_xlabel(f"高度 ({unit})", fontsize=8)
            ax.set_ylabel("pixel 數", fontsize=8)
        ax.tick_params(labelsize=7)

    def _value_of(self, res):
        """一次量測 → (厚度, 方法)。"""
        if "multi" in res:
            hs = res.get("multi_h") or []
            return (float(np.mean(hs)), f"{len(hs)} 條平行線平均") if hs else (None, "")
        if "step" in res:
            st = res["step"]
            return (abs(st["h"]), "台階") if st.get("ok") else (None, "")
        if "map" in res:
            mp = res["map"]
            return (float(mp["mean"]), "厚度分布（平均）") if mp.get("ok") else (None, "")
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
            if "multi" in res:
                hs = res.get("multi_h") or []
                vals = "、".join(f"{abs(m['step']['h']):.2f}" if m["step"].get("ok") else "—" for m in res["multi"])
                if hs:
                    sd = float(np.std(hs, ddof=1)) if len(hs) > 1 else 0.0
                    lines.insert(0, f"{len(hs)} 條平行線：{vals}")
                    lines.insert(1, f"→ 平均 {np.mean(hs):.2f} ± {sd:.2f} {unit}（標準差），最大差 {np.ptp(hs):.2f}；"
                                    f"平均的不確定度 {sd / np.sqrt(len(hs)):.2f}")
                    lines.insert(2, "（下面是中間那一條的細節）")
                if len(res["multi"]) < res.get("n_req", 0):
                    warn.append(f"有 {res['n_req'] - len(res['multi'])} 條平行線超出影像，沒有算")
        elif "map" in res:
            mp = res["map"]
            if mp.get("ok"):
                dx, dy = self.img.dx, self.img.dy

                def at(key):
                    c, r = mp["pos"][key]
                    return f"({(c + 0.5) * dx:.2f}, {(r + 0.5) * dy:.2f}) µm"
                lines.append(f"平均 {mp['mean']:.2f} ± {mp['std']:.2f} {unit}（標準差），中位數 {mp['median']:.2f}")
                lines.append(f"▲ 最厚 {mp['tmax']:.2f} {unit} 在 {at('max')}")
                lines.append(f"▼ 最薄 {mp['tmin']:.2f} {unit} 在 {at('min')}")
                lines.append(f"● 最接近平均的位置 {at('avg')}（白色虛線 = 平均值的等高線）")
                lines.append(f"5%–95% 的點在 {mp['p5']:.2f}～{mp['p95']:.2f} {unit}；面積 {mp['area']:.1f} µm²（{mp['n']} 點）")
                lines.append(f"基板參考：{mp['src']}，平面 x {mp['slope_x']:+.3f}、y {mp['slope_y']:+.3f} nm/µm（已扣掉），"
                             f"基板起伏 {mp['rms_sub']:.2f} {unit}")
                if mp.get("at_edge"):
                    ed = mp.get("edge_diff", 0.0)
                    which = "、".join({"max": "最厚", "min": "最薄"}[k] for k in mp["at_edge"] if k != "edge")
                    if "edge" in mp["at_edge"]:
                        warn.append(f"內縮後的邊緣一圈比中間{'低' if ed < 0 else '高'} {abs(ed):.2f} {unit}"
                                    + (f"（{which}的位置就在邊上）" if which else "") + "："
                                    + ("可能還在台階的斜坡上，可以把「邊緣內縮」加大" if ed < 0 else
                                       "可能是邊緣翹起或回饋過衝，可以把「邊緣內縮」加大看看"))
                    else:
                        warn.append(f"{which}的位置在內縮後的邊上、和其他點差很多：可能是斜坡或邊上的髒東西漏進來一小塊，"
                                    "可以把「邊緣內縮」加大")
                if mp["p95"] - mp["p5"] > max(2.0, 0.1 * abs(mp["mean"])):
                    warn.append(f"厚度不均勻（5%–95% 差 {mp['p95'] - mp['p5']:.1f} {unit}）：可能有不同層數的區域、氣泡或殘膠，"
                                "要量的那一層可以用「平台框選的紅框」限定範圍")
            elif mp.get("reason"):
                warn.append(mp["reason"])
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
        elif "grains" in res:
            ro, g = res.get("rough") or {}, res["grains"]
            if ro.get("n"):
                lines.append(f"Sa {ro['Sa']:.3f}、Sq {ro['Sq']:.3f} {unit}；Sp {ro['Sp']:.2f}、Sv {ro['Sv']:.2f}、"
                             f"Sz {ro['Sz']:.2f} {unit}")
                lines.append(f"Ssk {ro['Ssk']:+.2f}（> 0：有突起）、Sku {ro['Sku']:.2f}（高斯雜訊 ≈ 3）；"
                             f"範圍 {ro['area']:.1f} µm²（{ro['n']} 點，已扣掉平面）")
            if g.get("ok"):
                what = "凹洞" if g.get("pits") else "顆粒"
                lines.append(f"{what} {g['n']} 個（門檻 {g['thr']:.2f} {unit}，雜訊 {g.get('noise', 0):.2f}），"
                             f"佔範圍 {g['coverage'] * 100:.1f}%")
                for it in g["items"][:3]:
                    lines.append(f"　#{it['i']}：{it['area']:.3f} µm²（等效直徑 {it['diam']:.2f} µm），"
                                 f"最高 {it['hmax']:.2f}、平均 {it['hmean']:.2f} {unit}")
                if g["n"] > 3:
                    lines.append(f"　…其他 {g['n'] - 3} 個（匯出 CSV 有全部）")
                if g["n"] and g["coverage"] > 0.3:
                    warn.append(f"{what}佔了 {g['coverage'] * 100:.0f}%：範圍裡可能有另一層（不是氣泡），"
                                "範圍改成「基板」或「flake 上」，或把門檻調高")
            if g.get("reason"):
                (warn if not g.get("ok") else lines).append(g["reason"])
            if res.get("rough_note"):
                warn.append(res["rough_note"])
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
        if t is not None and "grains" not in res:
            from ..afm.extras import fit_step, layer_text
            lt = layer_text(t, unit)
            if lt:
                lines.insert(min(1, len(lines)), lt)
            st = res.get("step")
            if st and st.get("ok") and len(st.get("d", [])) >= 12:
                fs = fit_step(st["d"], st["v"], bool(st.get("two_sided")))
                if fs["ok"]:
                    self._stepfit = fs
                    lines.append(f"台階函數擬合（對照用，Gwyddion 的方法）：{abs(fs['H']):.2f} ± {fs['s_H']:.2f} {unit}"
                                 f"（邊緣寬 {fs['w'] * 1000:.0f} nm）")
                    if abs(abs(fs["H"]) - abs(st["h"])) > max(3 * st.get("s_h", 0), 0.1 * abs(st["h"]), 0.5):
                        warn.append(f"台階函數擬合和平台法差 {abs(abs(fs['H']) - abs(st['h'])):.2f} {unit}："
                                    "頂面不平或線經過別的東西，換位置或用平台框選確認")
        ro = res.get("rough") if "grains" in res else None
        if ro is not None:                         # 粗糙度模式：大字是 Sq
            self.res_big.configure(text=f"Sq {ro['Sq']:.3f} {unit}" if ro.get("n") else "—")   # 顆粒數在下面第三行
        else:
            self.res_big.configure(text=f"{t:.2f} {unit}" if t is not None else "—")
        self._set_detail(lines)
        self.res_warn.configure(text="\n".join("⚠ " + w for w in warn))
        self._place_warn()
        self.say()

    # ------------------------------------------------------------------ 簡單模式：一句話說結論（v0.107.0）
    KEY = KEY
    _band_open = False                                     # 點一下那一塊：打開 / 收起下面的數字卡片

    def _band_place(self):
        return self.pin, dict(fill="x", side="top", pady=(0, 6), before=self.res_box if self.res_box.winfo_manager() else self._out_row)

    def _band_text(self):
        if self.img is None or not self.result:
            return None
        mode = self.meas_var.get()
        t = self.thickness()[0] if mode != "rough" else None
        pair = None
        if "pair" in self.result:
            pair = (self._value_of(self.result)[0], self._value_of(self.result["pair"][1])[0])
        ans, about = PLP.afm(mode, self.result, t, self.img.unit, pair)
        warn = [w for w in str(self.res_warn.cget("text")).split("\n") if w]
        return dict(answer=ans, about=about, warn=len(warn), more="▾ 收起數字" if self._band_open else "▸ 詳細數字",
                    tip="點一下打開 / 收起下面的數字")

    def _band_click(self):
        self._band_open = not self._band_open
        self.say()

    def _band_after(self, on):
        show = not on or self._band_open
        if show and not self.res_box.winfo_manager():
            self.res_box.pack(fill="x", before=self._out_row)
        elif not show and self.res_box.winfo_manager():
            self.res_box.pack_forget()

    BRIEF = 3

    def _set_detail(self, lines):
        """結果的細節：固定區只放前三行（不會把下面擠掉），按「全部」才展開。"""
        self.res_small.configure(text="\n".join(lines))
        brief = lines[:self.BRIEF]
        self.res_brief.configure(text="\n".join(brief))
        more = len(lines) - len(brief)
        if more > 0:
            self.res_more.configure(text="▴ 收起" if self._res_open else f"▾ 全部（還有 {more} 行）")
            self.res_more.pack(side="right", before=self.res_big)
        else:
            self.res_more.pack_forget()
            self._res_open = False
        self._show_detail()

    def _show_detail(self):
        if self._res_open:
            self.res_brief.pack_forget()
            self.res_small.pack(fill="x", padx=T.px(14), pady=(0, T.px(9)), **self._before_warn())
        else:
            self.res_small.pack_forget()
            self.res_brief.pack(fill="x", padx=T.px(14), pady=(0, T.px(9)), **self._before_warn())

    def _before_warn(self):
        return {"before": self.res_warn} if self.res_warn.winfo_manager() else {}

    def _place_warn(self):
        """v0.97：沒有警告時那一行不排出來（切到 AFM 少畫一個空的元件）；有字才放在細節下面。"""
        if str(self.res_warn.cget("text")):
            if not self.res_warn.winfo_manager():
                self.res_warn.pack(fill="x", padx=T.px(14), pady=(0, T.px(9)))
        elif self.res_warn.winfo_manager():
            self.res_warn.pack_forget()

    def toggle_result(self):
        self._res_open = not self._res_open
        self._set_detail(str(self.res_small.cget("text")).split("\n") if self.res_small.cget("text") else [])

    def _fold_body(self, key, row, parent, tip):
        """v0.64：一段可以收起來的內容：標題那一列右邊放「▸ 展開」，點整列都能展開 / 收起；收起來時旁邊寫摘要。→ 內容的框"""
        if not hasattr(self, "_fold_parts"):
            self._fold_parts = {}
        btn = ttk.Button(row, text="▸ 展開", style=f"{KEY}.Small.TButton", command=lambda: self.toggle_fold(key))
        btn._tip_text = tip + "（平常收起來，點這一列展開 / 收起，會記住）"
        row.add(btn, side="right")                           # row = SectionHead：備註、按鈕都畫在上面，點整列也會展開 / 收起
        body = tk.Frame(parent, bg=T.CARD)
        self._fold_parts[key] = {"row": row, "btn": btn, "body": body, "open": None}
        return body

    def toggle_fold(self, key, show=None, save=True):
        """「顯示與其他工具」（tools）、「量測紀錄」（hist）展開 / 收起。→ 展開了嗎"""
        part = getattr(self, "_fold_parts", {}).get(key)
        if part is None:
            return None
        show = (not part["open"]) if show is None else bool(show)
        try:
            if show and not part["body"].winfo_manager():
                part["body"].pack(fill="x", after=part["row"])
            elif not show and part["body"].winfo_manager():
                part["body"].pack_forget()
            part["btn"].configure(text="▾ 收起" if show else "▸ 展開")
        except tk.TclError:
            return part["open"]
        part["open"] = show
        self.fold_summary(key)
        if save:
            self.st[f"fold_{key}"] = show
            self.app.save_state_soon()
        return show

    def fold_summary(self, key):
        """收起來時標題旁邊的小字：紀錄有幾筆、色盤是哪個。"""
        part = getattr(self, "_fold_parts", {}).get(key)
        if part is None:
            return ""
        text = ""
        if not part["open"]:
            try:
                if key == "hist":
                    n = len(self.htree.get_children())
                    text = f"{n} 筆" if n else ""
                elif key == "tools":
                    text = (f"色盤 {self.cmap_var.get()}" + ("；看原始" if self.raw_var.get() else "")
                            + ("；格線" if getattr(self, "grid_var", None) is not None and self.grid_var.get() else ""))
            except (tk.TclError, AttributeError):
                text = ""
        try:
            part["row"].set_note(text)
        except tk.TclError:
            pass
        return text

    def toggle_calib(self, show=None, save=True):
        """校正的設定：收起來只留摘要；展開才看到每一步。"""
        show = (not self.calib_body.winfo_ismapped()) if show is None else bool(show)
        if show:
            self.calib_body.pack(fill="x", after=self.log_lab)
        else:
            self.calib_body.pack_forget()
        self.calib_btn.configure(text="▾ 收起" if show else "▸ 展開")
        if save:
            self.st["calib_open"] = show
            self.app.save_state_soon()

    # ---- 復原（Ctrl+Z）：線、框、自己選的範圍、直方圖的框
    def _geo(self):
        return (self.line, tuple(self.boxes), tuple(self.spans), self.rect, tuple(tuple(q) for q in self.three))

    def _undo_note(self):
        g = self._geo()
        last = getattr(self, "_geo_last", None)
        if last is not None and g != last and not getattr(self, "_undoing", False):
            self._undo_stack.append(last)
            del self._undo_stack[:-60]
            self._redo_stack.clear()
        self._geo_last = g

    def _undo_reset(self):
        self._undo_stack, self._redo_stack = [], []
        self._geo_last = None

    def _apply_geo(self, g):
        self.line, boxes, spans, self.rect, three = g
        self.boxes, self.spans = list(boxes), list(spans)
        self.three = [tuple(q) for q in three]
        self._undoing = True
        try:
            self._geo_last = g
            self._sel_box = None
            self.draw_image()
            self.measure()
        finally:
            self._undoing = False

    def undo(self):
        if self.z is None or not getattr(self, "_undo_stack", None):
            self.app.status("沒有可以復原的（線、框、範圍）", "warn")
            return False
        self._redo_stack.append(self._geo())
        self._apply_geo(self._undo_stack.pop())
        self.app.status("↶ 已復原上一次的線、框", "ok")
        return True

    def redo(self):
        if self.z is None or not getattr(self, "_redo_stack", None):
            self.app.status("沒有可以重做的", "warn")
            return False
        self._undo_stack.append(self._geo())
        self._apply_geo(self._redo_stack.pop())
        self.app.status("↷ 已重做", "ok")
        return True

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
                self._show_three()
                self.reprocess_soon()
            return
        mode = self.meas_var.get()
        self._grab = None
        self._press = q
        if self._val("level") == "three":               # 三點校正的十字可以拖
            for i, (c, r) in enumerate(self.three):
                sx, sy = self._screen(c, r)
                if np.hypot(e.x - sx, e.y - sy) < 10:
                    self._grab = ("three", i)
                    self._bg_pending = True
                    return
        if mode == "boxes":
            hit = self._hit_box(q)
            if hit is not None and getattr(e, "button", 1) == 3:      # 右鍵：刪掉
                self._press = None
                self.delete_box(hit[0])
                return
            if hit is not None:
                i, edges = hit
                self._grab = ("bedge", i, edges, self.boxes[i]) if edges else ("bmove", i, self.boxes[i], q)
                self._press = q
                self._bg_pending = True
                return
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
        self._bg_pending = True              # 真的開始拖才存背景（只是點一下不用多畫一次）

    def _move_ev(self, e):
        if self._press is None:
            return
        q = self._ev_px(e)
        if q is None:
            return
        mode = self.meas_var.get()
        if self._grab and self._grab[0] == "three":
            self.three[self._grab[1]] = q
            self._draw_marks()
            self._refresh_marks()
            return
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
            g = self._grab
            if g and g[0] == "bmove":
                k, c0, r0, c1, r1 = g[2]
                dc, dr = q[0] - g[3][0], q[1] - g[3][1]
                self.boxes[g[1]] = (k, c0 + dc, r0 + dr, c1 + dc, r1 + dr)
            elif g and g[0] == "bedge":
                k, c0, r0, c1, r1 = g[3]
                cl, cr = sorted((c0, c1))
                rt, rb = sorted((r0, r1))
                cl = q[0] if "l" in g[2] else cl
                cr = q[0] if "r" in g[2] else cr
                rt = q[1] if "t" in g[2] else rt
                rb = q[1] if "b" in g[2] else rb
                self.boxes[g[1]] = (k, cl, rt, cr, rb)
            else:
                self._drag_rect = (self._press[0], self._press[1], q[0], q[1])
        else:
            self.rect = (self._press[0], self._press[1], q[0], q[1])
        self._draw_marks()
        self._refresh_marks()

    # ---- 拖曳時只重畫線、框（影像、色條、profile 不動）：舊電腦、Mac 拖起來也順
    def _mark_artists(self):
        ax = self.ax_img
        return list(ax.lines) + list(ax.patches) + list(ax.texts) + \
            [a for a in ax.collections if a.get_gid() == "grains"]

    def _blit_begin(self):
        """按下去準備拖：先畫一次沒有線、框的影像存起來。"""
        self._bg = None
        c = self.canvas
        if not getattr(c, "supports_blit", False) or self.z is None:
            return
        marks = self._mark_artists()
        try:
            for a in marks:
                a.set_visible(False)
            c.draw()
            self._bg = (c.copy_from_bbox(self.ax_img.bbox), tuple(self.ax_img.bbox.bounds))
        except Exception:
            self._bg = None
        finally:
            for a in marks:
                a.set_visible(True)

    def _refresh_marks(self):
        if getattr(self, "_bg_pending", False) and self._press is not None:
            self._bg_pending = False
            self._blit_begin()
        bg = getattr(self, "_bg", None)
        if bg is None or tuple(self.ax_img.bbox.bounds) != bg[1] or self._press is None:
            self.canvas.draw_idle()
            return
        c, ax = self.canvas, self.ax_img
        try:
            c.restore_region(bg[0])
            for a in self._mark_artists():
                ax.draw_artist(a)
            c.blit(ax.bbox)
        except Exception:
            self._bg = None
            c.draw_idle()

    def _release_ev(self, e):
        if getattr(self, "_span0", None) is not None:
            if e.xdata is not None and abs(e.xdata - self._span0) > 0:
                self.spans = list(getattr(self, "spans", []) or []) + [(self._span0, e.xdata, self.span_kind.get())]
            self._span0 = None
            self.measure()
            return
        if self._press is None:
            return
        self._bg, self._bg_pending = None, False
        q = self._ev_px(e)
        p0 = self._press
        self._press = None
        g, self._grab = self._grab, None
        mode = self.meas_var.get()
        moved = q is not None and np.hypot(q[0] - p0[0], q[1] - p0[1]) > 1.5
        if g is not None and g[0] == "three":
            if q is not None:
                self.three[g[1]] = q
            self.reprocess_soon()                          # 放開才重新校正
            return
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
            if g is not None and g[0] in ("bmove", "bedge"):
                i = g[1]
                if moved and i < len(self.boxes):
                    self.boxes[i] = self._norm_box(self.boxes[i])
                    self._sel_box = i
                else:                                  # 只是點一下：選取（再點一次取消）
                    if i < len(self.boxes):
                        self.boxes[i] = g[3] if g[0] == "bedge" else g[2]
                    self._sel_box = None if self._sel_box == i else i
                    self._draw_marks()
                    self.canvas.draw_idle()
                    return
                self.draw_image()
                self.measure()
                return
            if moved and self._suggest is not None:
                self.dismiss_suggest()                 # 自己畫框：不用自動框的建議
            if moved:
                self._sel_box = None
                self.boxes.append(self._norm_box((self.box_kind.get(), p0[0], p0[1], q[0], q[1])))
                if self.box_kind.get() == "sub" and sum(1 for b in self.boxes if b[0] == "sub") >= 2 and \
                        not any(b[0] == "top" for b in self.boxes):
                    self.box_kind.set("top")          # 基板框夠了：下一個換 flake 框
        elif moved:
            self.rect = (p0[0], p0[1], q[0], q[1])
        self.draw_image()
        self.measure()

    # ================================================================== 量測紀錄
    def hist(self):
        if self._hist is None:
            self._hist = AH.History()
        return self._hist

    def flush(self):
        """把量測紀錄寫進檔案（關程式、換檔案時；平常 1.5 秒後一起寫）。"""
        if self._hist_job is not None:
            try:
                self.app.root.after_cancel(self._hist_job)
            except Exception:
                pass
            self._hist_job = None
        if self._hist is not None:
            self._hist.save()

    def _flush_soon(self):
        if self._hist_job is None:
            try:
                self._hist_job = self.app.root.after(1500, self.flush)
            except Exception:
                self.flush()

    def snapshot(self):
        """現在的量測設定（線、框、校正參數…）：存紀錄、重開檔案時還原用。"""
        p = self.current_params()
        snap = {
            "mode": self.meas_var.get(),
            "params": {k: p.get(k) for k in ("level", "rows", "mask", "mask_thr", "mask_grow", "mask_invert",
                                             "scars", "zero", "three_r")},
            "three": [list(q) for q in self.three],
            "line": [list(self.line[0]), list(self.line[1])] if self.line is not None else None,
            "width": self._width(),
            "nlines": self._n_lines(),
            "spacing": self.spacing_var.get().strip(),
            "step_method": self._method(),
            "margin": self.margin_var.get().strip(),
            "stat": self._stat(),
            "flat": bool(self.flat_var.get()),
            "spans": [list(x) for x in self.spans],
            "boxes": [list(b) for b in self.boxes],
            "box_level": bool(self.box_level.get()),
            "rect": list(self.rect) if self.rect is not None else None,
            "map": {"region": self.map_region.get(), "sub": self.map_sub.get(), "erode": self._map_erode(),
                    "smooth": self.map_smooth.get().strip()},
            "pair": bool(self.pair_var.get()),
            "rough": self.rough_opts(),
        }
        if self.v3d:
            snap["v3d"] = self.v3d
        return AH.jsonable(snap)

    def apply_snapshot(self, snap):
        """把存下來的設定放回介面（不重新計算；呼叫的人之後 reprocess）。"""
        pr = snap.get("params") or {}
        for key, opts in (("level", LEVELS), ("rows", ROWS), ("mask", MASKS), ("zero", ZEROS)):
            if pr.get(key) in dict(opts):
                self.vars[key][0].set(dict(opts)[pr[key]])
        if "mask_thr" in pr:
            self.thr_var.set("" if pr["mask_thr"] is None else f"{pr['mask_thr']:g}")
        if pr.get("mask_grow") is not None:
            self.grow_var.set(str(int(pr["mask_grow"])))
        if "mask_invert" in pr:
            self.inv_var.set(bool(pr["mask_invert"]))
        if "scars" in pr:
            self.scar_var.set(bool(pr["scars"]))
        if pr.get("three_r") is not None:
            self.three_r.set(int(pr["three_r"]))
        self.three = [tuple(float(v) for v in q[:2]) for q in snap.get("three") or [] if len(q) >= 2]
        if snap.get("mode") in MODE_TEXT:
            self.meas_var.set(snap["mode"])
            self.st["meas"] = snap["mode"]
        ln = snap.get("line")
        self.line = ((float(ln[0][0]), float(ln[0][1])), (float(ln[1][0]), float(ln[1][1]))) if ln else None
        if "v3d" in snap:
            self.v3d = snap["v3d"] if isinstance(snap.get("v3d"), dict) else None
        for var, key, conv in ((self.width_var, "width", int), (self.nlines, "nlines", int),
                               (self.spacing_var, "spacing", str), (self.margin_var, "margin", str),
                               (self.flat_var, "flat", bool), (self.box_level, "box_level", bool),
                               (self.pair_var, "pair", bool)):
            if snap.get(key) is not None:
                var.set(conv(snap[key]))
        if snap.get("step_method") in dict(STEP_METHODS):
            self.step_method.set(dict(STEP_METHODS)[snap["step_method"]])
        if snap.get("stat") in ("median", "mean"):
            self.stat_var.set("中位數" if snap["stat"] == "median" else "平均")
        self.spans = [(float(a), float(b), str(k)) for a, b, k in snap.get("spans") or []]
        self.boxes = [(str(b[0]), *(float(v) for v in b[1:5])) for b in snap.get("boxes") or [] if len(b) >= 5]
        rc = snap.get("rect")
        self.rect = tuple(float(v) for v in rc) if rc else None
        mp = snap.get("map") or {}
        if mp.get("region") in MAP_REGIONS:
            self.map_region.set(mp["region"])
        if mp.get("sub") in MAP_SUBS:
            self.map_sub.set(mp["sub"])
        if mp.get("erode") is not None:
            self.map_erode.set(int(mp["erode"]))
        if mp.get("smooth") is not None:
            self.map_smooth.set(str(mp["smooth"]))
        ro = snap.get("rough") or {}
        if ro.get("region") in ROUGH_REGIONS:
            self.rough_region.set(ro["region"])
        if ro.get("method") in dict(GRAIN_METHODS):
            self.grain_method.set(dict(GRAIN_METHODS)[ro["method"]])
        for var, key, conv in ((self.grain_split, "split", bool), (self.grain_pits, "pits", bool),
                               (self.grain_min, "min_px", int), (self.grain_thr, "thr", str)):
            if ro.get(key) is not None:
                var.set(conv(ro[key]))
        self._suggest = None
        self._sel_box = None
        self.sug_frame.pack_forget()
        self._show_three()
        self._show_meas_frame()

    def _remember(self):
        if self.img is None:
            return
        try:
            self.hist().set_last(self.img.path, self.img.shape, self.snapshot())
        except Exception:
            return
        if self.hist().dirty:
            self._flush_soon()

    def _result_info(self):
        """這次量測的結果：(值, ±, 方法說明)。"""
        res = self.result or {}
        t, how = self.thickness()
        err = None
        if "multi" in res and len(res.get("multi_h") or []) > 1:
            err = float(np.std(res["multi_h"], ddof=1))
        elif "step" in res and res["step"].get("ok"):
            err = float(res["step"]["s_h"])
        elif "boxes" in res and res["boxes"].get("ok"):
            err = float(res["boxes"]["s_h"])
        elif "map" in res and res["map"].get("ok"):
            err = float(res["map"]["std"])
        elif "grains" in res and (res.get("rough") or {}).get("n"):
            g = res["grains"]
            return float(res["rough"]["Sq"]), None, f"粗糙度 Sq（{g.get('n', 0)} 個{'凹洞' if g.get('pits') else '顆粒'}）"
        return t, err, how

    def save_record(self, note=None, quiet=False):
        """存這次量測（檔案、方法、線或框的位置、校正參數、結果）。"""
        self.settle()
        if self.img is None or self.z is None:
            if not quiet:
                self.app.status("先選一個 AFM 檔", "warn")
            return None
        t, err, how = self._result_info()
        if t is None and not quiet:
            self.app.status("這次量測沒有結果，還是存了位置（可以之後還原再調）", "warn")
        rec = dict(self.snapshot(), value=t, err=err, how=how, unit=self.img.unit, channel=self.img.channel,
                   note=(self.note_var.get().strip() if note is None else str(note)),
                   detail=self.res_small.cget("text").split("\n")[:4])
        r = self.hist().add(self.img.path, self.img.shape, rec)
        self.flush()
        if note is None:
            self.note_var.set("")
        self._refresh_hist(select=r["id"])
        if not quiet and t is not None:
            self.app.status(f"已存這次量測：{MODE_TEXT.get(r['mode'], '')} {t:.2f} {self.img.unit}", "ok")
        return r

    def _selected_record(self):
        s = self.htree.selection()
        return self.hist().get(s[0]) if s else None

    def restore_record(self, rec=None):
        """回到那一次量測的線、框、校正參數（別的檔案的紀錄會先打開那個檔案）。"""
        rec = rec or self._selected_record()
        if rec is None:
            self.app.status("先在量測紀錄裡選一筆", "warn")
            return None
        if self.img is None or not AH.History._same(rec, self.img.path, self.img.shape):
            path = rec.get("file")
            if not path or not os.path.isfile(path):
                self.app.status(f"找不到 {rec.get('name', '')}（檔案搬走了？先打開那個檔案再還原）", "error")
                return None
            if self.open_file(path) is None:
                return None
        self.apply_snapshot(rec)
        self.reprocess()
        t = self.thickness()[0]
        old = rec.get("value")
        msg = f"已還原 {rec.get('time', '')[5:16]} 的量測"
        if old is not None and t is not None:
            msg += f"：當時 {old:.2f} → 現在 {t:.2f} {self.img.unit}"
        self.app.status(msg, "ok")
        self._refresh_hist(select=rec.get("id"))
        return rec

    def delete_record(self):
        rec = self._selected_record()
        if rec is None:
            self.app.status("先在量測紀錄裡選一筆", "warn")
            return
        self.hist().delete(rec["id"])
        self.flush()
        self._refresh_hist()

    def _refresh_hist(self, select=None):
        tv = self.htree
        tv.delete(*tv.get_children())
        all_ = bool(self.hist_all.get())
        self.st["hist_all"] = all_
        tv.configure(displaycolumns=("time", "file", "how", "value", "note") if all_ else
                     ("time", "how", "value", "note"))
        if self.img is None and not all_:
            self.hist_sum.configure(text="")
            self.fold_summary("hist")
            return
        recs = self.hist().records(None if all_ else self.img.path, None if all_ else self.img.shape)
        for r in reversed(recs):                           # 新的在上面
            v, e, u = r.get("value"), r.get("err"), r.get("unit", "")
            val = "—" if v is None else (f"{v:.2f}±{e:.2f}" if e is not None else f"{v:.2f}")
            how = MODE_SHORT.get(r.get("mode"), "")
            if r.get("mode") == "line" and (r.get("nlines") or 1) > 1:
                how += f"×{r['nlines']}"
            if "正反" in (r.get("how") or ""):
                how += " ⇄"
            tv.insert("", "end", iid=r["id"], values=(r.get("time", "")[5:16], r.get("name", ""), how, val,
                                                     r.get("note", "")))
        if select and tv.exists(select):
            tv.selection_set(select)
            tv.see(select)
        mine = [r for r in recs if r.get("value") is not None]
        units = {r.get("unit") for r in recs if r.get("unit")}
        self.htree.heading("value", text=f"結果（{units.pop()}）" if len(units) == 1 else "結果")
        from .widgets import tree_resort                   # v0.79：照上次點的欄位排
        tree_resort(self.htree)
        legend = "\n線 = Line profile（×5 = 5 條平行線）、框 = 平台框選、⇄ = 正反方向平均" if recs else ""
        if not recs:
            self.hist_sum.configure(text="這個檔案還沒有存過量測" if not all_ else "還沒有存過量測")
        elif all_:
            self.hist_sum.configure(text=f"全部 {len(recs)} 筆（{len({r.get('name') for r in recs})} 個檔案）")
        elif len(mine) >= 2:
            vs = np.array([r["value"] for r in mine])
            u = mine[-1].get("unit", "")
            self.hist_sum.configure(text=f"這個檔案 {len(recs)} 筆：平均 {vs.mean():.2f} ± {vs.std(ddof=1):.2f} {u}"
                                         f"（最大差 {np.ptp(vs):.2f}）")
        else:
            self.hist_sum.configure(text=f"這個檔案 {len(recs)} 筆")
        self.hist_sum.configure(text=self.hist_sum.cget("text") + legend)
        self.fold_summary("hist")

    # ================================================================== 輸出
    def _base(self):
        return os.path.splitext(os.path.basename(self.img.path))[0] if self.img else "afm"

    def _out_dir(self):
        d = os.path.join(str(S.output_root(self.app.settings)), "AFM")
        os.makedirs(d, exist_ok=True)
        return d

    def showing_raw(self):
        v = getattr(self, "_force_view", None)
        if v is not None:
            return v == "raw"
        rv = getattr(self, "raw_var", None)
        return bool(rv is not None and rv.get())

    def _raw_changed(self):
        self.fold_summary("tools")
        if self.z is not None:
            self.draw_image()
        self.app.status("影像：原始（還沒整平；量測仍用處理後的資料）" if self.showing_raw() else "影像：處理後", "info")

    def export_png(self, path=None, view=None, part=None):
        """存圖：處理後 / 原始（整平前）/ 對比（左右並排）；part = "image"（只存影像和色條）/ "bottom"（只存下面的
        profile / 直方圖）/ None（整張）。沒指定時（按鈕）：v0.29 起開「存圖」預覽小視窗（和量測頁同一個），
        取消「每次存圖都先看預覽」的話照舊跳選單。檔名在存檔視窗裡可以改。"""
        self.settle()
        if self.img is None:
            self.app.status("先選一個 AFM 檔", "warn")
            return None
        if view is None and path is None and part is None:
            if self.app.state.get("save_preview", True):
                from .save_fig import AfmSaveDialog
                old = getattr(self, "_save_dlg", None)
                try:
                    if old is not None and old.winfo_exists():
                        old.destroy()
                except tk.TclError:
                    pass
                self._save_dlg = AfmSaveDialog(self)
                return self._save_dlg
            m = self._png_menu()
            b = getattr(self, "png_btn", None)
            try:
                if b is not None:
                    m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())
                else:
                    m.tk_popup(self.app.root.winfo_pointerx(), self.app.root.winfo_pointery())
            finally:
                m.grab_release()
            return None
        from ..core import rawview as RV
        view = view if view in RV.VIEWS else (RV.RAW if self.showing_raw() else RV.CORRECTED)
        if path is None:
            from tkinter import filedialog
            tail = {"image": "_影像", "bottom": "_profile"}.get(part, "")
            path = filedialog.asksaveasfilename(parent=self.app.root, title="存圖（檔名可以直接改）",
                                                initialdir=self._out_dir(),
                                                initialfile=f"{self._base()}_分析{RV.suffix(view)}{tail}.png",
                                                defaultextension=".png",
                                                filetypes=[("PNG", "*.png"), ("PDF", "*.pdf"), ("SVG", "*.svg")])
            if not path:
                return None
        self.render_png(path, view, part)
        self.app.status(f"已存圖（{RV.NAMES[view]}）：{path}", "ok", open_path=os.path.dirname(path))
        return path

    def copy_figure(self):
        """「⧉ 複製」、Ctrl+Shift+C（v0.112）：現在看到的這張（影像＋profile）放進剪貼簿，和「匯出 PNG」同樣的畫法。→ 成功沒。"""
        from . import clip
        from ..core import rawview as RV
        self.settle()

        def make():
            if self.img is None:
                return None
            return clip.png_image(lambda fp: self.render_png(fp, RV.RAW if self.showing_raw() else RV.CORRECTED, fmt="png"))
        return clip.copy_from(self.app, make, "請用「匯出 PNG」")

    def card_info(self):
        """圖卡（v0.121）：檔名、量到的數字、一句話、現在這張影像。還沒有影像 → None"""
        self.settle()
        if self.img is None:
            return None
        from . import clip
        from ..core import rawview as RV
        img, u, nums = self.img, self.img.unit, []
        t, how = self.thickness()
        ro = (self.result or {}).get("rough") or {}
        if t is not None:
            nums.append(("厚度", f"{t:.2f} {u}", how))
        if ro.get("n"):
            nums += [(k, f"{ro[k]:.3f} {u}", x) for k, x in (("Sq", "均方根粗糙度"), ("Sa", "平均粗糙度")) if ro.get(k) is not None]
        nums.append(("掃描範圍", f"{img.xreal:g} × {img.yreal:g} µm", f"{img.shape[1]} × {img.shape[0]} pixel"))
        view = RV.RAW if self.showing_raw() else RV.CORRECTED

        def png(part=None, dpi=200):
            return clip.png_image(lambda fp: self.render_png(fp, view, part, dpi, fmt="png"))

        def draw(w, h=0):
            if not h:
                return png(dpi=w / self.fig.get_size_inches()[0])
            from PIL import Image                               # 橫的：影像在左、曲線在右（疊著放會變成窄窄一條）
            a, b = png("image", 220), png("bottom", 220)
            k = min(h / a.height, 0.5 * w / a.width)
            a = a.resize((int(a.width * k), int(a.height * k)), Image.LANCZOS)
            k = min((w - a.width - 30) / b.width, h / b.height)
            b = b.resize((int(b.width * k), int(b.height * k)), Image.LANCZOS)
            out = Image.new("RGB", (int(w), int(h)), "#ffffff")
            for im, x in ((a, 0), (b, int(w) - b.width)):
                out.paste(im, (x, (int(h) - im.height) // 2), im if im.mode == "RGBA" else None)
            return out
        title = {"line": "台階高度", "boxes": "高度差", "map": "厚度分布", "rect": "高度分布", "rough": "粗糙度"}.get(self.meas_var.get(), "影像")
        return (dict(title=f"AFM {title}", sub=os.path.basename(str(getattr(img, "path", "") or "")),
                     say=(self._band_text() or {}).get("answer", ""), nums=nums, key=KEY,
                     icon={"line": "ruler", "boxes": "rect", "map": "heat", "rect": "bars", "rough": "wave"}.get(self.meas_var.get(), "ruler")),
                draw)

    def render_png(self, fp, view, part=None, dpi=200, fmt=None):
        """把「存圖」會存的東西畫進 fp（檔名或 BytesIO）；存圖和預覽小視窗共用，所以預覽 = 存出來的樣子。"""
        from ..core import rawview as RV
        view = view if view in RV.VIEWS else (RV.RAW if self.showing_raw() else RV.CORRECTED)
        fkw = {"format": fmt} if fmt else {}
        if view == RV.BOTH:
            return self._save_compare(fp, dpi=dpi, fmt=fmt)
        want = view == RV.RAW
        swap = want != self.showing_raw()
        if swap:
            self._force_view = "raw" if want else "corrected"
            self.draw_image()
        try:
            kw = {}
            if part in ("image", "bottom"):                      # 只存其中一塊：用那幾張圖的範圍裁（含標題、刻度、色條）
                from matplotlib.transforms import Bbox
                r = self.fig.canvas.get_renderer()
                axs = [self.ax_img, self.ax_cb] if part == "image" else [self.ax_pr]
                bbs = [a.get_tightbbox(r) for a in axs if a is not None and a.get_visible()]
                if bbs:
                    kw["bbox_inches"] = Bbox.union(bbs).transformed(self.fig.dpi_scale_trans.inverted()).padded(0.08)
            self.fig.savefig(fp, dpi=dpi, **kw, **fkw)
        finally:
            if swap:
                self._force_view = None
                self.draw_image()
        return fp

    def _png_menu(self):
        from ..core import rawview as RV
        old = getattr(self, "_png_m", None)
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        m = self._png_m = tk.Menu(self.app.root, tearoff=0)
        names = {RV.CORRECTED: "存處理後的圖（整平後）", RV.RAW: "存原始的圖（整平前）",
                 RV.BOTH: "存對比（原始和處理後左右並排）"}
        for v in RV.VIEWS:
            m.add_command(label=names[v], command=lambda v=v: self.export_png(view=v))
        m.add_separator()
        m.add_command(label="只存其中一張：", state="disabled")
        m.add_command(label="　影像（含色條）", command=lambda: self.export_png(part="image"))
        m.add_command(label="　下面的圖（profile / 直方圖）", command=lambda: self.export_png(part="bottom"))
        return m

    def _save_compare(self, path, dpi=200, fmt=None):
        """原始和處理後左右並排（各自的色條），存成一張圖（path 可以是 BytesIO）。"""
        from matplotlib.figure import Figure
        img = self.img
        f = Figure(figsize=(10, 4.4), layout="constrained")
        ext = (0, img.xreal, img.yreal, 0)
        cmap = self.st.get("cmap", "afmhot")
        for k, (z, title) in enumerate(((np.asarray(img.data, float), "原始（整平前）"),
                                        (self.z, "處理後（" + " → ".join(self.log)[:60] + "）"))):
            ax = f.add_subplot(1, 2, k + 1)
            lo, hi = np.percentile(z, [1, 99.5])
            im = ax.imshow(z, cmap=cmap, origin="upper", extent=ext, vmin=lo, vmax=hi, interpolation="nearest")
            ax.grid(bool(self.st.get("img_grid", False)))
            f.colorbar(im, ax=ax, label=f"高度 ({img.unit})", shrink=0.85)
            ax.set_title(title, fontsize=9, loc="left")
            ax.set_xlabel("x (µm)")
            ax.set_ylabel("y (µm)")
        f.suptitle(os.path.basename(img.path), fontsize=10)
        from ..core import figlang
        figlang.sync(f, keep=[os.path.basename(img.path)])
        f.savefig(path, dpi=dpi, **({"format": fmt} if fmt else {}))
        return path

    # ---------------------------------------------------------------- v0.17 工具
    def _grid_changed(self):
        """「格線」：影像上要不要畫格線（v0.111.0；預設不畫）。記住，馬上重畫。"""
        self.st["img_grid"] = bool(self.grid_var.get())
        self.fold_summary("tools")
        self.app.save_state_soon()
        if self.z is not None:
            self.draw_image()

    def _cmap_changed(self):
        self.st["cmap"] = self.cmap_var.get()
        for i in self.tree.get_children():
            self.thumbs.redo(i)                              # 清單上的小圖也換成這個色盤
        self.fold_summary("tools")
        self.app.save_state_soon()
        if self.z is not None:
            self.draw_image()

    def export_paper(self, folder=None, on_done=None):
        self.settle()
        from .afm_tools import export_paper
        return export_paper(self, folder, on_done)

    def open_psd(self):
        from .afm_tools import PsdWindow, _need
        return PsdWindow(self) if _need(self) else None

    def open_3d(self):
        """v0.27：3D 高度分析（拖曳旋轉、光影、Z 比例尺、高度平面、兩點高度差、存圖 / 旋轉 GIF）。"""
        from .afm_tools import _need
        if not _need(self):
            return None
        from .afm_3d import Height3D
        win = getattr(self, "_win3d", None)
        try:
            if win is not None and win.winfo_exists():
                win.destroy()                             # 換了檔案或校正：重新開（高度圖是開的時候的那一份）
        except tk.TclError:
            pass
        self._win3d = Height3D(self)
        return self._win3d

    def run_batch(self, on_done=None):
        from .afm_tools import run_batch
        return run_batch(self, on_done)

    def open_recipe(self):
        """v0.25：處理紀錄（整平 → 去刮痕 → 量台階），存檔分享、一鍵套到整批。"""
        from .afm_recipe import RecipeDialog
        win = getattr(self, "_recipe", None)
        try:
            if win is not None and win.winfo_exists():
                win.refresh()
                win.lift()
                return win
        except tk.TclError:
            pass
        self._recipe = RecipeDialog(self)
        return self._recipe

    def export_csv(self, path=None):
        self.settle()
        if self.img is None:
            self.app.status("先選一個 AFM 檔", "warn")
            return None
        if path is None:                                  # v0.49：選存到哪裡
            from . import export_dest as XD
            path = XD.ask_file(self.app, "afm_csv", self.app.root,
                               os.path.join(self._out_dir(), self._base() + ("_粗糙度.csv" if "grains" in (self.result or {})
                                                                             else "_profile.csv")), "匯出 CSV 存到哪裡")
            if not path:
                return None
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            prof = self.result.get("profile")
            g = self.result.get("grains")
            if g is not None:
                ro = self.result.get("rough") or {}
                w.writerow(["粗糙度（ISO 25178，扣掉範圍內的平面）", f"單位 {self.img.unit}"])
                for k in ("Sa", "Sq", "Sp", "Sv", "Sz", "Ssk", "Sku"):
                    v = ro.get(k)
                    w.writerow([k, "" if v is None or not np.isfinite(v) else f"{v:.5g}"])
                w.writerow(["範圍面積 (µm²)", f"{ro.get('area', 0):.4g}"])
                w.writerow([])
                w.writerow(["#", "面積 (µm²)", "等效直徑 (µm)", f"最高 ({self.img.unit})", f"平均高度 ({self.img.unit})",
                            "中心 x (µm)", "中心 y (µm)", "pixel 數"])
                for it in g.get("items") or []:
                    w.writerow([it["i"], f"{it['area']:.5g}", f"{it['diam']:.4g}", f"{it['hmax']:.4g}", f"{it['hmean']:.4g}",
                                f"{(it['c'] + 0.5) * self.img.dx:.4f}", f"{(it['r'] + 0.5) * self.img.dy:.4f}", it["px"]])
            elif prof is not None:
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
            exe = FH.ask_open("gwyddion", self.app.root, "選 Gwyddion 的程式", multiple=False)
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
        self.settle()
        if self.img is None:
            self.app.status("先選一個 AFM 檔", "warn")
            return None
        return WriteSampleDialog(self)

    def send_etching(self):
        self.settle()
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
        from .dialog_head import add_head
        add_head(self, "✎ 寫進樣品紀錄", KEY, sub="AFM 那一步")
        n = AIO.parse_name(page.img.path)
        t, how = page.thickness()
        sp = app.page("Samples")
        self.sp = sp
        samples = [s for s in (sp.lib.samples if sp.lib else [])]
        self.samples = samples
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
        sp = self.sp
        s = next((x for x in (sp.lib.samples if sp.lib else []) if x["label"] == self.s_var.get().strip()), None)
        v = _num(self.v_var.get())
        if s is None or v is None:
            messagebox.showinfo("寫入樣品", "選一個樣品、填厚度", parent=self)
            return
        date = self.d_var.get().strip()
        mat = self.m_var.get().strip() or "hBN"
        self.page.st["material"] = mat
        write_thickness(sp, s, date, mat, v, self.page.img.path)
        try:
            self.page.save_record(note=f"寫入樣品 {s['label']}（{mat} {v:.2f} nm）", quiet=True)
        except Exception:
            pass
        self.page.app.status(f"已寫入樣品 {s['label']}：{mat} {v:.2f} nm（{date or '沒有日期'}）", "ok")
        self.destroy()


def write_thickness(sp, s, date, mat, v, path):
    """AFM 量到的厚度 → 樣品紀錄的 AFM 那一步（同一天已經有就更新，沒有就新增）。sp = 樣品頁、s = 那顆樣品。"""
    from ..fab import edit as ED
    rec = copy.deepcopy(sp.lib.preview(s))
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
    src = f"AFM {os.path.basename(path)}"
    st["notes"] = (st["notes"] + "\n" if st["notes"] else "") + f"{src}：{mat} {v:.2f} nm（Magic Tool AFM）"
    if new:
        ED.insert_step(rec, st, None, sp.user())
    else:
        ED.update_step(rec, st["id"], st, sp.user())
    sp.commit(s, rec, f"{s['label']}：AFM {mat} {v:.2f} nm 已寫入")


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
        from .dialog_head import add_head
        add_head(self, "→ 送到蝕刻精靈", KEY, sub="要填進哪個欄位？")
        self.keys = list(WHAT)
        self.lb = tk.Listbox(self, height=8, relief="flat", bd=0, highlightthickness=1, highlightbackground=T.LINE, font=T.font(10), exportselection=False)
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
        smp = AIO.parse_name(self.page.img.path)["sample"] if self.page.img is not None else ""
        sp = app.pages.get("Samples")
        if smp and "sample" in wiz.vars and not wiz.vars["sample"].get().strip() and sp is not None and sp.find(smp):
            wiz.vars["sample"].set(smp)                 # v0.102：檔名的編號真的是一顆樣品才帶
        try:
            wiz.lift()
            wiz.focus_field(key)                        # 那一格在「選填」裡也打開、捲過去
        except (tk.TclError, AttributeError):
            pass
        app.status(f"已填入蝕刻精靈：{key} = {v:.2f} nm", "ok")
        self.destroy()
