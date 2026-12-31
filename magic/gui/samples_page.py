"""製程 → 樣品頁：左 = 樣品清單、中 = 製程時間軸、右 = 步驟細節（參數、子步驟、資料夾、照片、資料檔）。

資料來源：樣品資料夾（主要紀錄，每個樣品一個 <資料夾名稱>.json）＋ 試算表（匯入初版、之後只當總覽）。
v0.6：瀏覽、從試算表匯入建立紀錄檔、待確認清單。
v0.7：新增 / 編輯 / 搬移 / 刪除步驟（samples_edit.py）、擱置 / 放棄、結果、新樣品、自動更新試算表。
"""
from __future__ import annotations

import copy
import os
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..core import plain_pages as PLP
from ..core import settings as S
from ..fab import cad as CAD
from ..fab import edit as E
from ..fab import folders as F
from ..fab import records as R
from ..fab import sheet as SH
from ..fab import steps as K
from . import filehints as FH
from . import skin
from . import theme as T
from . import samples_edit as SE
from .canvas_rows import menu_xy
from .plain_band import PlainBand
from .samples_edit import _Dialog
from .widgets import Chip, Paned, ScrollFrame, WrapRow, auto_scroll, auto_wrap, fit_label, fit_to_content, fit_window, row_toggle, tknum

KEY = "Samples"
COLOR = "#db2777"
THUMB = (132, 96)
MAX_THUMBS = 24
STATE_FILTERS = [("全部", None)] + [(v[0], k) for k, v in K.STATES.items()]



# v0.71：樣品清單的狀態前面加一個同色的小記號（形狀也不一樣：色弱、掃一眼也分得出來）
STATE_DOT = {"active": "●", "hold": "‖", "measuring": "◐", "measured": "✓", "abandoned": "✕"}

class _NoFigure:
    """主視窗改圖表樣式時會呼叫每頁的 right.sync_view()；樣品頁沒有圖。"""

    def sync_view(self):
        pass

    def restyle(self):
        pass


def sample_settings(settings):
    s = dict((settings or {}).get("samples") or {})
    s.setdefault("user", "")
    s.setdefault("root", "")
    s.setdefault("record_name", R.DEFAULT_RECORD_NAME)
    s.setdefault("folder_rule", F.DEFAULT_RULE)
    s.setdefault("sheet", "")
    s.setdefault("service_account", "")
    s.setdefault("sheet_sync", False)
    s.setdefault("sheet_script_url", "")
    s.setdefault("sheet_token", "")
    s.setdefault("cad_default", "klayout")      # DXF / GDS 預設用哪個開：klayout / autocad
    s.setdefault("klayout_path", "")
    s.setdefault("autocad_path", "")
    return s


def open_external(path):
    try:
        if os.name == "nt":
            os.startfile(path)                             # noqa: S606
        else:
            import subprocess
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
        return True
    except Exception:
        return False


def reveal(path):
    """在檔案總管 / Finder 打開檔案所在的資料夾，並選好那個檔案（雲端照片：在那裡點兩下就會下載）。"""
    try:
        import subprocess
        if os.name == "nt":
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
        return True
    except Exception:
        return False


def _date_text(a, b=""):
    """2025-04-12, 2025-04-15 → 2025/04/12–15；跨月 → 2025/04/28–05/03；跨年 → 2025/12/30–2026/01/02"""
    if not a:
        return ""
    a2 = a.replace("-", "/")
    if b and b != a:
        b2 = b.replace("-", "/")
        if b2[:7] == a2[:7]:
            return f"{a2}–{b2[8:]}"
        return f"{a2}–{b2[5:] if b2[:4] == a2[:4] else b2}"
    return a2


VIS_FLIPS = 3           # 示意圖的寬度在同樣兩個值之間來回這麼多次就停（不然捲軸一直出現 / 消失、一直重畫）

class SamplePage(PlainBand):
    key = KEY

    def __init__(self, app):
        self.app = app
        self.busy = None
        self._restyle_pending = False
        self.st = app.state.setdefault("pages", {}).setdefault(KEY, {})
        self.right = _NoFigure()
        self.lib = None
        self.sample = None
        self.step_id = None
        self._thumb_cache = {}
        self._imgs = []
        self._scan_gen = 0
        self.scanning = False
        self._scan_listeners = []
        self.ppt_drafts = {}
        self._cloud_watch = {}
        self._cloud_job = None
        self._cut_pts = None
        import threading
        self._sync_lock = threading.Lock()
        self.cfg = sample_settings(app.settings)
        self._build()

    # ================================================================== 主視窗用的介面
    def frames(self):
        return self.left, self.mid, self.detail

    def restore(self):
        self.rescan()

    def on_show(self):
        pass

    def restyle(self):
        pass

    def plot(self):
        self.rescan()

    def save_figure(self):
        if self.sample:
            return self.save_visual()
        self.app.status("先選一個樣品", "warn")

    def export(self):
        return self.open_export()

    # ================================================================== 版面
    def _build(self):
        app = self.app
        a = T.accent(KEY)
        # ---------------- 左：樣品清單
        self.left = tk.Frame(app.left_host, bg=T.CARD)
        # v0.70：上面兩行（「◆ 樣品」、樣品數、?、⚙；根目錄路徑、選資料夾 / ◷ / ↻）畫在一張畫布上（FileHead，
        # 和量測頁、AFM 一樣）：原本約 14 個元件，切到樣品頁要畫的少很多。真的按鈕還在（不排出來，點畫出來的 = invoke()）
        from .canvas_bars import FileHead
        from .help_cards import help_button
        from .recent import RecentButton                      # 最近開過的樣品根目錄：點一下就換過去
        head = FileHead(self.left, "樣品", "◆", a["main"])
        head.pack(fill="x", pady=(0, 4))
        self.head = head
        self.count = head.chip
        set_btn = ttk.Button(head, text="⚙", width=3, style=f"{KEY}.Small.TButton", command=self.open_settings)
        set_btn._tip_label = "⚙ 樣品設定"
        head.add(set_btn, line=1)
        head.add(help_button(head, app, KEY), line=1)
        head.add(FH.attach(ttk.Button(head, text="選資料夾", style=f"{KEY}.Small.TButton", command=self.pick_root),
                           "samples_root", folder=True))
        self.recent_btn = head.add(RecentButton(head, app, "Samples", lambda p: self.save_cfg(root=os.path.normpath(p)),
                                                style=f"{KEY}.Small.TButton", what="樣品根目錄"))
        self.recent_btn.configure(text="◷")                    # 畫布上省空間：只留圖示（說明照舊）
        self.recent_btn._tip_label = "◷ 最近"
        head.add(ttk.Button(head, text="↻", width=3, style=f"{KEY}.Small.TButton", command=self.rescan))
        self._root_full = ""
        head.bind("<Configure>", lambda e: self._fit_root(), add="+")
        fr = tk.Frame(self.left, bg=T.CARD)
        fr.pack(fill="x", pady=(8, 4))
        skin.icon_label(fr, "search").pack(side="left", padx=(0, 4))
        self.filter_var = tk.StringVar()
        self.filter_entry = ttk.Entry(fr, textvariable=self.filter_var, width=10)
        self.state_var = tk.StringVar(value=STATE_FILTERS[0][0])
        cb = ttk.Combobox(fr, textvariable=self.state_var, values=[x[0] for x in STATE_FILTERS], state="readonly", width=6)
        cb.pack(side="right", padx=(4, 0))
        self.filter_entry.pack(side="left", fill="x", expand=True)       # 最後排：窄的時候縮的是搜尋框
        self.filter_var.trace_add("write", lambda *x: self.refresh_list())
        from ..fab.query import HELP as QHELP
        from .params_panel import Tooltip
        Tooltip(self.filter_entry, "打編號、類型、專案名稱找樣品。\n" + QHELP)
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_list())
        lf = tk.Frame(self.left, bg=T.CARD)
        lf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(lf, columns=("label", "type", "state"), show="headings", selectmode="browse",
                                 style=f"{KEY}.Treeview", height=4)          # 高度可以縮（視窗矮時下面的按鈕不會被擠掉）
        for c, t, w in (("label", "編號", 70), ("type", "類型", 90), ("state", "狀態", 78)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), anchor="w", stretch=c == "type")
        self.tree.bind("<Configure>", self._fit_columns, add="+")
        from .widgets import tree_tools                    # v0.78：點欄位名稱排序、Ctrl+C 複製
        tree_tools(self.tree, lambda n: self.app.status(f"已複製 {n} 列（可以貼到 Excel）", "ok"))
        from .list_thumbs import ListThumbs                # v0.114：每顆樣品前面一張剖面小圖（照紀錄畫的）
        self.thumbs = ListThumbs(app, self.tree, KEY, self._thumb, sig=self._thumb_sig, row=28, local=True)
        for st, (zh, en, col) in K.STATES.items():
            self.tree.tag_configure(st, foreground=col if st != "abandoned" else T.FAINT)
        self.tree.tag_configure("nofolder", foreground=T.FAINT)
        from .widgets import EmptyHint                     # v0.40
        self._list_hint = EmptyHint(self.tree, "還沒有選樣品資料夾", "選資料夾", self.pick_root,
                                    style=f"{KEY}.Link.TButton")
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.tree.yview)
        # v0.71：樣品不多時不顯示捲軸
        self.tree.configure(yscrollcommand=auto_scroll(sb, lambda: sb.pack(side="right", fill="y", before=self.tree)))
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_pick_sample())
        legend = fit_label(tk.Label(self.left, text="灰 = 放棄　· = 沒有資料夾", bg=T.CARD,      # 一行就好（左欄矮時不會被切掉）
                                    fg=T.FAINT, font=T.font(8), anchor="w", justify="left"))
        legend._tip_text = "灰色的樣品 = 放棄了；名稱前面有「·」= 沒有樣品資料夾（紀錄只存在這台電腦）"
        # v0.70：下面三組（新增｜試算表｜檢視，每組一個小標題）併成一排工具列：少 8 個元件（切到樣品頁快一點），
        # 清單多幾列。下面的按鈕先排（side="bottom" 而且排在清單前面）：視窗矮、字型比較高時，縮的是樣品清單（可以捲動），
        # 不是「⚠ 待確認」「範例樣品」這些按鈕（以前最後排的會被切掉）；放不下自動換行
        # v0.124：這一排、中間「開啟樣品資料夾」那一排、右邊「細節 / 示意圖」都畫在一張畫布上（真的按鈕還在，只是不排出來）
        from .canvas_bars import ActionFlow, GroupFlow
        bf = ActionFlow(self.left, KEY, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0), before=lf)
        legend.pack(side="bottom", fill="x", pady=(2, 0), before=lf)
        self._legend, self._legend_lf = legend, lf
        legend.bind("<Configure>", lambda e: self._fit_legend(), add="+")   # v0.44：放不下就先藏起來（不要被切一半）
        lf.bind("<Configure>", lambda e: self._fit_legend(), add="+")
        self.b0 = self.b2 = self.tools = bf
        bf.add(ttk.Button(bf, text="＋ 新樣品", style=f"{KEY}.Accent.TButton", command=self.open_new_sample))
        self.demo_btn = bf.add(ttk.Button(bf, text="範例樣品", style=f"{KEY}.Small.TButton", command=self.open_demo))
        bf.add(FH.attach(ttk.Button(bf, text="⇓ 從試算表匯入", style=f"{KEY}.Ghost.TButton", command=self.open_import),
                         "samples_sheet"), compact="⇓ 匯入")
        self.sync_btn = bf.add(ttk.Button(bf, text="☁ 試算表", style=f"{KEY}.Ghost.TButton", command=self.open_sync),
                               compact="☁")
        self.review_btn = bf.add(ttk.Button(bf, text="⚠ 待確認", style=f"{KEY}.Ghost.TButton", command=self.open_reviews))
        self.kanban_btn = bf.add(ttk.Button(bf, text="☰ 看板", style=f"{KEY}.Small.TButton", command=self.open_kanban),
                                 compact="☰")             # v0.63：左欄窄時只留圖示（不換到第二行被切掉）

        # ---------------- 中：樣品資訊 + 時間軸
        self.mid = tk.Frame(app.mid_host, bg=T.CARD)
        card = skin.CardCanvas(self.mid, bg=T.CARD, fill=T.SUBTLE, line=T.SUBTLE)
        card.pack(fill="x")
        top = tk.Frame(card, bg=T.SUBTLE)
        top.pack(fill="x", padx=T.px(14), pady=(T.px(10), 0))
        self.s_title = tk.Label(top, text="選一個樣品", bg=T.SUBTLE, fg=T.TEXT, font=T.font(18, "bold"), anchor="w")
        self.s_title.pack(side="left")
        self.s_state = Chip(top, "", bg=T.CARD)
        self.s_state.pack(side="left", padx=10)
        self.s_sub = tk.Label(card, text="", bg=T.SUBTLE, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")
        self.s_sub.pack(fill="x", padx=T.px(14), pady=(2, 0))
        self.s_res = tk.Label(card, text="", bg=T.SUBTLE, fg=a["text"], font=T.font(10, "bold"), anchor="w",
                              justify="left")
        self.s_res.pack(fill="x", padx=T.px(14), pady=(4, 0))
        cbtn = GroupFlow(card, bg=T.SUBTLE)           # 放不下自動換行（窄螢幕時「擱置」不會被切掉）
        cbtn.pack(fill="x", padx=T.px(10), pady=(8, T.px(8)))
        self.cbtn = cbtn
        # v0.41：照功能分組（開啟｜輸出｜狀態）；v0.70：小標題拿掉（少 3 個元件），組和組之間空大一點
        # v0.111：窄的時候不再只剩圖示（第一次看的人猜不出是什麼）：改成短的字「⇱ 資料夾」「⊚ Flake」…；
        # 「擱置」「放棄」收進一個「◐ 狀態 ▾」，省下來的寬度剛好讓每個按鈕都有字
        self.open_btn = cbtn.add(ttk.Button(cbtn, text="⇱ 開啟樣品資料夾", style=f"{KEY}.Small.TButton",
                                            command=self.open_sample_dir), compact="⇱ 資料夾")
        self.flake_btn = cbtn.add(ttk.Button(cbtn, text="⊚ Flake 定位", style=f"{KEY}.Small.TButton",
                                             command=lambda: self.app.open_flake(self.sample)), compact="⊚ Flake")
        self.make_btn = cbtn.add(ttk.Button(cbtn, text="建立紀錄檔", style=f"{KEY}.Small.TButton", command=self.create_record))
        cbtn.set_visible(self.make_btn, False)
        self.ppt_btn = cbtn.add(ttk.Button(cbtn, text="⇑ 做簡報", style=f"{KEY}.Small.TButton", command=self.open_export),
                                compact="⇑ 簡報")
        self.qr_btn = cbtn.add(ttk.Button(cbtn, text="＃ QR 標籤", style=f"{KEY}.Small.TButton",
                                          command=self.labels_menu), compact="＃ QR")
        self.res_btn = cbtn.add(ttk.Button(cbtn, text="✎ 結果", style=f"{KEY}.Small.TButton", command=self.open_results))
        self.state_btn = cbtn.add(ttk.Button(cbtn, text="◐ 狀態 ▾", style=f"{KEY}.Small.TButton", command=self.state_menu))
        # 真的「擱置」「放棄」按鈕還在（不排出來）：功能搜尋、導覽、自我測試照字找得到、按得到；要指它時閃「◐ 狀態 ▾」
        self.hold_btn = ttk.Button(cbtn, text="‖ 擱置", style=f"{KEY}.Small.TButton", command=lambda: self.toggle_state("hold"))
        self.ab_btn = ttk.Button(cbtn, text="✕ 放棄", style=f"{KEY}.Small.TButton",
                                 command=lambda: self.toggle_state("abandoned"))
        for b in (self.hold_btn, self.ab_btn):
            b._flash_proxy = self.state_btn
        self.prev_lab = fit_label(tk.Label(self.mid, text="", bg=T.CARD, fg=T.WARNING, font=T.font(9), anchor="w",
                                           justify="left", wraplength=T.px(440)))
        self.prev_lab.pack(fill="x", pady=(6, 0))

        vp = Paned(self.mid, orient="vertical", bg=T.CARD, name="Samples.mid")
        vp.pack(fill="both", expand=True, pady=(6, 0))
        tlf = tk.Frame(vp, bg=T.CARD)
        rvf = tk.Frame(vp, bg=T.CARD)
        vp.add_pane(tlf, stretch=True, minsize=T.px(160))
        vp.add_pane(rvf, stretch=False, size=T.px(150), minsize=T.px(70))
        # v0.70：時間軸的標題和按鈕畫在一張畫布上（ButtonFlow；以前是 10 個元件，切到樣品頁要一個一個畫）
        from .canvas_bars import ButtonFlow
        th = ButtonFlow(tlf, bg=T.CARD, label="⋮ 製程時間軸")
        th.pack(fill="x", pady=(0, 4))
        self.tl_head = th
        self.tl_btns = []
        for txt, cmd in (("＋ 新增步驟", self.new_step), ("✎ 編輯", self.edit_selected_step),
                         ("↑", lambda: self.move_selected(-1)), ("↓", lambda: self.move_selected(1)),
                         ("⌫", self.delete_selected_step)):
            b = ttk.Button(th, text=txt, style=f"{KEY}.Small.TButton", command=cmd)
            th.add(b, side="right")
            self.tl_btns.append(b)
        # v0.54：研究日誌（跨所有樣品的時間軸）。放這裡不放左欄：左欄很擠時會把「待確認」擠掉
        self.journal_btn = th.add(ttk.Button(th, text="≣ 日誌", style=f"{KEY}.Small.TButton", command=self.open_journal),
                                  side="right")
        tf = tk.Frame(tlf, bg=T.CARD)
        tf.pack(fill="both", expand=True)
        self.tl = ttk.Treeview(tf, columns=("step", "date", "dirs", "info"), show="headings", selectmode="browse",
                               style=f"{KEY}.Treeview", height=5)
        for c, t, w in (("step", "步驟", 122), ("date", "日期", 118), ("dirs", "資料夾", 62), ("info", "內容", 200)):
            self.tl.heading(c, text=t)
            self.tl.column(c, width=T.px(w), anchor="w", stretch=c == "info")
        from .widgets import clamp_col
        clamp_col(self.tl, "info")                            # v0.126：「hBN 厚度 48.5 n」→「hBN 厚度 48…」，停上去看全部
        # v0.114：前面是畫出來的時間軸（一條連續的線 + 每一步的圖示，顏色 = 類別），整列不再鋪淡淡的底色
        from .list_thumbs import style_for
        self._node_w, self._node_h = T.px(30), T.px(28)
        self.tl.configure(show="tree headings", style=style_for(KEY, 28, name="Time", pad=0))
        self.tl.column("#0", width=self._node_w + T.px(2), minwidth=self._node_w + T.px(2), stretch=False)
        tree_tools(self.tl, lambda n: self.app.status(f"已複製 {n} 列（可以貼到 Excel）", "ok"))
        for cat, (zh, en, col) in K.CATEGORIES.items():
            self.tl.tag_configure(cat, background=T.CARD)
        self.tl.tag_configure("sheetonly", foreground=T.MUTED)
        tsb = ttk.Scrollbar(tf, orient="vertical", command=self.tl.yview)
        self.tl.configure(yscrollcommand=auto_scroll(tsb, lambda: tsb.pack(side="right", fill="y", before=self.tl)))
        self.tl.pack(side="left", fill="both", expand=True)
        self.tl.bind("<<TreeviewSelect>>", lambda e: self._on_pick_step())
        self.tl.bind("<Double-Button-1>", lambda e: self.edit_selected_step())
        rh = WrapRow(rvf, bg=T.CARD, padx=4)
        rh.pack(fill="x", pady=(6, 2))
        self.rv_title = rh.add(tk.Label(rh, text="⚠ 待確認", bg=T.CARD, fg=T.WARNING, font=T.font(10, "bold")))
        self.rv_edit = rh.add(ttk.Button(rh, text="✎ 修改這一步", style=f"{KEY}.Small.TButton",
                                         command=self.edit_review_step), side="right", compact="✎")
        self.rv_ok = rh.add(ttk.Button(rh, text="✓ 已確認", style=f"{KEY}.Small.TButton", command=self.resolve_selected),
                            side="right", compact="✓")
        self.rv_full = tk.Label(rvf, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                justify="left", wraplength=T.px(300))
        self.rv_full.pack(side="bottom", fill="x", pady=(4, 0))      # 先放：區塊變矮時縮的是清單，不是這段說明

        self._rv_text = ""
        self._rv_empty = False             # v0.70：這顆樣品沒有待確認 → 只留「✓ 沒有待確認的地方」一行（少 4 個元件）
        self._rvf, self._rv_head = rvf, rh
        rvf.bind("<Configure>", lambda e: self._fit_rv_text(), add="+")

        self.rv_list = tk.Listbox(rvf, height=4, bd=0, bg=T.TEXT_BG, relief="flat",
                                  highlightthickness=T.px(4), highlightbackground=T.TEXT_BG, highlightcolor=T.TEXT_BG,      # v0.126：淡底、字不貼邊（以前是一個方框，字黏在線上）
                                  font=T.font(9), activestyle="none", selectbackground=T.mix_color(COLOR, "#ffffff", 0.75),
                                  selectforeground=T.TEXT)
        self.rv_list.pack(fill="both", expand=True)
        vp.keep_second_fitting(tlf, rvf, flex_min=T.px(32), first_flex=T.px(40))
        self._mid_paned = vp   # v0.44：「✎ 修改這一步」不會被切一半
        self.rv_list.bind("<Double-Button-1>", lambda e: self.edit_review_step())
        self.rv_list.bind("<<ListboxSelect>>", lambda e: self._show_review_text())
        # v0.108：時間軸看不到幾步的時候，「待確認」收成一行（點整列展開 / 收起；自己按過就照你的）
        self._tl_box, self._rv_shown, self._rv_job, self._rv_h = tlf, True, None, T.px(150)
        row_toggle(rh, self.toggle_reviews)
        rh._tip_text = self.rv_title._tip_text = "點一下展開 / 收起"
        for w in (vp, rvf):
            w.bind("<Configure>", lambda e: self._rv_soon(), add="+")
        # ---------------- 右：步驟細節 / 示意圖（剖面 + 俯視 + 逐步動畫）
        self.detail = tk.Frame(app.right_host, bg=T.CARD)
        vb = self.v_bar = GroupFlow(self.detail, bg=T.CARD)
        vb.pack(fill="x", pady=(0, 6))
        self.view_mode = self.st.get("view", "detail")
        self.v_detail = vb.add(ttk.Button(vb, text="☰ 細節", command=lambda: self.set_view("detail")))
        self.v_visual = vb.add(ttk.Button(vb, text="◩ 示意圖（剖面 / 俯視）", command=lambda: self.set_view("visual")))
        self.sf = ScrollFrame(self.detail)
        self.body = self.sf.body
        self.vis = None
        self._outlines = {}
        self._play_job = None
        self.vis_step = None
        for lab_ in (self.s_sub, self.s_res, self.prev_lab):    # v0.70：還沒選樣品：空的說明行先收起來
            self._set_line(lab_, "")
        self._set_rv_empty(True)
        self._show_empty()
        self.set_view(self.view_mode, redraw=False)
        self._card = card
        self.mid.bind("<Configure>", self._band_fit, add="+")
        self.apply_ui_mode(getattr(self.app, "ui_simple", lambda: False)())

    # ------------------------------------------------------------------ 簡單模式：這顆做到哪裡了（v0.107.0）
    KEY = KEY

    def _band_place(self):
        return self.mid, dict(fill="x", pady=(6, 0), after=self._card)

    def _band_text(self):
        s = self.sample
        if s is None:
            return None
        rec = self.record(s)
        ans, about = PLP.sample(rec, K.step_name)
        n = len(R.open_reviews(rec))
        if self._band_low():                                   # 視窗矮：只留那一句，地方讓給時間軸（待確認下面本來就有一欄）
            return dict(answer=ans, about="")
        return dict(answer=ans, about=about, warn=n, note=f"{n} 個地方要確認", more="▸ 去看" if n else "",
                    tip="點一下跳到第一個要確認的步驟" if n else "")

    def _band_low(self):
        h = self.mid.winfo_height()
        return 1 < h < T.px(640)

    def _band_fit(self, _e=None):
        if self.simple and self.band is not None and bool(self.band.about) == self._band_low():
            self.say()

    def _band_click(self):
        if self.sample is not None and not self._band_low() and R.open_reviews(self.record(self.sample)):
            self.open_reviews_here()
            self._jump_review()

    def _fit_root(self):
        """左欄上面那一格（v0.70 起畫在 FileHead 上）：標題後面寫使用者，第二行是樣品根目錄
        （太長從前面省略，滑鼠停上去看完整路徑）。"""
        head = getattr(self, "head", None)
        if head is None:
            return
        root = getattr(self, "_root_full", "")
        user = (getattr(self, "cfg", None) or {}).get("user") or ""
        title = f"樣品 · {user}" if user else "樣品"
        if head.title != title:
            head.title = title
            head.redraw_soon()
        want = root or "還沒有選樣品根目錄（例如 …\\00 Users\\你的名字\\00 Samples）"
        if head.path != want:
            head.set_path(want, T.MUTED)

    # ================================================================== 掃描
    def _make_lib(self):
        c = self.cfg
        return R.Library(S.data_dir(), c.get("user") or "me", c.get("root"), c.get("folder_rule"), c.get("record_name"))

    def rescan(self, select=None):
        """在背景找樣品資料夾、讀紀錄檔（雲端硬碟可能要幾秒），完成後更新清單。"""
        self.cfg = sample_settings(self.app.settings)
        root = self.cfg.get("root")
        self._root_full = root or ""
        self._fit_root()
        lib = self._make_lib()
        self._scan_gen += 1
        gen = self._scan_gen
        self.scanning = True
        self.count.set("掃描中…")
        want = select or (self.sample["key"] if self.sample else self.st.get("sample"))

        def work():
            try:
                lib.scan()
                err = None
            except Exception as e:                     # 不讓掃描錯誤把介面卡住
                err = str(e)
            self.app.post(("call", lambda: self._scanned(gen, lib, err, want)))
        self.app.submit(work)

    def _scanned(self, gen, lib, err, want):
        if gen != self._scan_gen:
            return
        self.scanning = False
        self.lib = lib
        if err:
            self.app.status(f"掃描樣品資料夾失敗：{err}", "error")
        if lib.errors:
            self.app.log("樣品紀錄讀取錯誤：\n" + "\n".join(lib.errors))
            self.app.status(f"{len(lib.errors)} 個紀錄檔讀不了（細節在錯誤紀錄）", "warn")
        self.b0.set_visible(self.demo_btn, not self.cfg.get("root"))
        self.refresh_list(select=want)
        self._update_review_btn()
        self._update_sync_btn()
        for cb in self._scan_listeners:
            cb()
        self._scan_listeners = []

    def _filtered(self):
        if not self.lib:
            return []
        from ..fab import query as Q
        q = self.filter_var.get().strip()
        tag_want = [t[1:].lower() for t in q.split() if t.startswith("#") and len(t) > 1]     # v0.68.0：#論文 = 有這個標籤
        tag_not = [t[2:].lower() for t in q.split() if t.startswith("-#") and len(t) > 2]
        q = " ".join(t for t in q.split() if not t.startswith(("#", "-#")))
        conds, words = Q.parse(q)
        want = dict(STATE_FILTERS).get(self.state_var.get())
        out = []
        for s in self.lib.samples:
            st = R.state_of(s)
            if want and st != want:
                continue
            if tag_want or tag_not:
                tl = [t.lower() for t in self.tags_of(s)]
                if any(not any(w in t for t in tl) for w in tag_want) or any(any(w in t for t in tl) for w in tag_not):
                    continue
            if q:
                sh = s.get("sheet") or {}
                rec = s.get("rec") or s.get("rec_preview") or {}
                hay = " ".join([s["label"], s.get("project", ""), sh.get("type", ""), rec.get("type", "")])
                if conds and s.get("rec") is None and s.get("rec_preview") is None:
                    rec = self.record(s) or {}           # 有數值條件：沒讀過紀錄的先讀（只讀預覽，很快）
                if not Q.match(hay, rec, st, conds, words):
                    continue
            out.append(s)
        return out

    def _fit_columns(self, _e=None):
        """v0.108：左欄窄、字放大時，縮的是「類型」那一欄，「狀態」不會被切掉半個字。"""
        W = self.tree.winfo_width()
        if W > 1:
            # v0.114：清單上沒有一顆有寫類型 → 那一欄收起來（以前空著一欄）；左欄很窄時先讓小圖，再讓類型
            has = getattr(self, "_any_type", True)
            cols = ("label", "type", "state") if has else ("label", "state")
            if tuple(self.tree.cget("displaycolumns")) != cols:
                self.tree.configure(displaycolumns=cols)
            self.thumbs.show(W >= T.px(52 + 62 + 78 + (40 if has else 4)))
            # 三欄剛好放滿：狀態固定，編號夠寫就好，剩下的都給類型（沒有類型時給編號）
            room, st = W - self.thumbs.width - 2, T.px(78)
            lab = min(T.px(70), max(T.px(56), room - st - T.px(86))) if has else max(T.px(50), room - st)
            for c, w in (("state", st), ("label", lab), ("type", max(T.px(30), room - st - lab))):
                if c in cols and abs(int(self.tree.column(c, "width")) - w) > 1:
                    self.tree.column(c, width=w)

    def _thumb_rec(self, key):
        """畫小圖用的紀錄：有紀錄檔的用紀錄檔，沒有的用照資料夾產生的初版（只在記憶體裡；省電模式不去看資料夾）。"""
        lib = self.lib
        s = next((x for x in (lib.samples if lib else []) if x["key"] == key), None)
        if s is None:
            return None
        rec = s.get("rec") or s.get("rec_preview")
        if rec is None and not getattr(self.app, "low_power", False):
            try:
                rec = lib.preview(s)
            except Exception:                                # noqa: BLE001（資料夾暫時讀不到：先不畫）
                rec = None
        return rec

    def _thumb_sig(self, key):
        from . import stepart as SA
        rec = self._thumb_rec(key)
        return None if rec is None else SA.signature(rec)

    def _thumb(self, key):
        from ..core import thumbs as TH
        from ..fab.visual import color_of
        from . import stepart as SA
        from .list_thumbs import colors
        sec = SA.build(self._thumb_rec(key))
        ink, on = colors()
        return TH.stack_tile(sec.rects(), sec.W, self.thumbs.w, self.thumbs.h, color_of, ink, on)

    def _fit_legend(self):
        """左欄太矮：說明那一行（灰 = 放棄…）先藏起來，清單夠高時再放回來（說明只是提示，被切一半比沒有還糟）。"""
        lg, lf = getattr(self, "_legend", None), getattr(self, "_legend_lf", None)
        if lg is None:
            return
        try:
            need = lg.winfo_reqheight()
            if lg.winfo_manager() == "pack":
                if lg.winfo_ismapped() and lg.winfo_height() < need:
                    lg.pack_forget()
            elif lf.winfo_height() > need + T.px(90):        # 清單有空間了：放回去（留餘量，不會一直跳）
                lg.pack(side="bottom", fill="x", pady=(2, 0), before=lf)
        except tk.TclError:
            pass

    def refresh_list(self, select=None):
        items = self._filtered()
        self.tree.delete(*self.tree.get_children())
        self._any_type = False
        for s in items:
            st = R.state_of(s)
            rec = s.get("rec") or {}
            typ = rec.get("type") or (s.get("sheet") or {}).get("type", "")
            self._any_type = self._any_type or bool(typ)
            tags = [st] + ([] if s["has_folder"] else ["nofolder"])
            mark = ("" if s["has_folder"] else " ·") + (" ＃" if self.tags_of(s) else "")
            self.tree.insert("", "end", iid=s["key"], image=self.thumbs.image(s["key"]), values=(s["label"] + mark, typ, f"{STATE_DOT.get(st, '●')} {K.state_label(st)}"),
                             tags=tags)
        from .widgets import tree_resort                   # v0.78：照上次點的欄位排
        tree_resort(self.tree)
        self._fit_columns()
        self.thumbs.changed()
        n_all = len(self.lib.samples) if self.lib else 0
        n_dir = sum(1 for s in self.lib.samples if s["has_folder"]) if self.lib else 0
        # v0.70：小標籤只寫個數（標題「樣品 · 使用者」才不會被擠掉）；有沒有資料夾看清單的「·」和下面的說明
        self.count.set((f"{len(items)} / {n_all} 個" if len(items) != n_all else f"{n_all} 個") if n_all else "0 個")
        self.head._tip_text = f"{n_dir} 個有樣品資料夾" if n_all else ""
        if self.lib:
            self._hub_card(n_all)
        hint = getattr(self, "_list_hint", None)            # v0.40：空的時候給一句引導
        if hint is not None:
            if not self.lib:
                hint.set_text("還沒有選樣品資料夾", True)
            elif n_all:
                hint.set_text("沒有符合的樣品\n（改一下上面的篩選）", False)
            else:
                hint.set_text("這個資料夾裡還沒有樣品", True)
            hint.refresh()
        key = select or (self.sample["key"] if self.sample else None)
        if key and self.tree.exists(key):
            self.tree.selection_set(key)
            self.tree.see(key)
        elif not items:
            self.sample = None
            self._show_sample(None)

    def find(self, key_or_label):
        for s in (self.lib.samples if self.lib else []):
            if s["key"] == key_or_label or s["label"] == key_or_label:
                return s
        return None

    # ================================================================== 樣品 / 步驟
    def _on_pick_sample(self):
        sel = self.tree.selection()
        s = self.find(sel[0]) if sel else None
        if s is None:
            return
        same = self.sample is not None and self.sample["key"] == s["key"]
        self.sample = s
        self.st["sample"] = s["key"]
        self.app.save_state_soon()
        self._show_sample(s, keep_step=same)
        if not same:
            from ..core import hubcard
            hubcard.update(sample=s["label"])           # Yeep Hub 外掛的 {sample}（v0.64.0）

    def _hub_card(self, n_all):
        """Yeep Hub 卡片的樣品數、進行中（v0.64.0）：數字有變才寫（篩選、打字時不會一直寫檔）。"""
        active = sum(1 for s in self.lib.samples if R.state_of(s) == "active")
        if getattr(self, "_hub_last", None) == (n_all, active):
            return
        self._hub_last = (n_all, active)
        from ..core import hubcard
        hubcard.update(samples=n_all, active=active)

    def record(self, s=None):
        s = s or self.sample
        if not s or not self.lib:
            return None
        return self.lib.preview(s)

    def _show_sample(self, s, keep_step=False):
        self.tl.delete(*self.tl.get_children())
        self.rv_list.delete(0, "end")
        self.cbtn.set_visible(self.make_btn, False)
        on = ["!disabled"] if s is not None else ["disabled"]
        for b in [self.hold_btn, self.ab_btn, self.state_btn, self.res_btn, self.ppt_btn, self.qr_btn] + self.tl_btns:
            b.state(on)
        if s is None:
            self.s_title.configure(text="選一個樣品")
            self.s_state.set("")
            self._set_line(self.s_sub, "")
            self._set_line(self.s_res, "")
            self._set_line(self.prev_lab, "")
            self._set_rv_empty(True)
            self._show_empty()
            if self.view_mode == "visual":
                self.vis_refresh()
            self.say()
            return
        rec = self.record(s)
        self.thumbs.redo(s["key"])                           # 紀錄改過：清單上的小圖跟著換
        self.say()
        st = rec.get("status") or {}
        state = st.get("state", "active")
        self._state_btn(self.hold_btn, "▶ 繼續製作" if state == "hold" else "‖ 擱置")
        self._state_btn(self.ab_btn, "↺ 取消放棄" if state == "abandoned" else "✕ 放棄")
        self.s_title.configure(text=s["label"])
        self.s_state.set(K.state_label(state), fg="#ffffff", bg=K.STATES.get(state, K.STATES["active"])[2])
        sub = [rec.get("type") or "", f"開始 {rec['start'].replace('-', '/')}" if rec.get("start") else "",
               s.get("project", ""), "" if s["has_folder"] else "沒有資料夾（紀錄存在這台電腦）"]
        extra = []
        if st.get("reason") and state in ("hold", "abandoned"):
            extra.append(f"原因：{st['reason']}")
        if st.get("next"):
            extra.append(f"下一步：{st['next']}" + (f"（{st['next_date'].replace('-', '/')}）" if st.get("next_date") else ""))
        elif st.get("next_date") and state == "hold":
            extra.append(f"預定：{st['next_date'].replace('-', '/')}")
        self._set_line(self.s_sub, " · ".join(x for x in sub if x) + ("\n" + "　".join(extra) if extra else ""))
        res = rec.get("results") or {}
        parts = []
        if res.get("r_ohm") is not None:
            parts.append(f"低溫電阻 {res['r_ohm']:g} Ω")
        if res.get("sc_contact"):
            parts.append("超導 contact" + (f"（on {res['sc_on']}）" if res.get("sc_on") else ""))
        if res.get("tc_k") is not None:
            parts.append(f"Tc {res['tc_k']:g} K")
        sync = rec.get("sync") or {}
        if sync.get("state") == "pending":
            parts.append("☁ 試算表待更新")
        elif sync.get("state") == "error":
            parts.append("☁ 試算表更新失敗（按左下「☁ 試算表」重試）")
        self._set_line(self.s_res, "　".join(parts))
        self.open_btn.state(["!disabled"] if s["has_folder"] else ["disabled"])
        if s.get("rec") is None:
            self._set_line(self.prev_lab, "還沒有紀錄檔：下面是依資料夾與試算表自動產生的初版，按「建立紀錄檔」或"
                                         "「⇓ 從試算表匯入」存起來。")
            self.cbtn.set_visible(self.make_btn, True)
        else:
            self._set_line(self.prev_lab, "")
        rv_steps = {r.get("step") for r in R.open_reviews(rec)}
        stop = st.get("stopped_at")
        from . import stepart as SA
        steps_ = rec.get("steps", [])
        for k_, step in enumerate(steps_):
            name = K.label(step["kind"]) + (f" #{step.get('n', 1)}" if step["kind"] in K.GROUP_KINDS else "")
            if step["id"] in rv_steps:
                name = "⚠ " + name
            if step["id"] == stop:
                name += "　⊘ 停在這裡"
            info = K.summary(step)
            dirs = " + ".join(f.split(" ", 1)[0] for f in step.get("folders", []))
            tags = [K.category(step["kind"])]
            if "folder" not in step.get("source", []) and s["has_folder"]:
                tags.append("sheetonly")
                dirs = "—"
                info = "（只有試算表）" + info
            dot = SA.node(self.tl, step["kind"], self._node_w, self._node_h, k_ == 0, k_ == len(steps_) - 1,
                          "sheetonly" not in tags)
            self.tl.insert("", "end", iid=step["id"], image=dot, values=(name,
                                                              _date_text(step.get("date", ""), step.get("date_end", "")),
                                                              dirs, info), tags=tags)
        self.tl._clamp()
        self._fill_reviews(rec)
        if keep_step and self.step_id and self.tl.exists(self.step_id):
            self.tl.selection_set(self.step_id)
        else:
            self.step_id = None
            self._show_overview(s, rec)
        if self.view_mode == "visual":
            self.vis_step = None if not keep_step else self.vis_step
            self.vis_refresh()

    def _show_review_text(self):
        sel = self.rv_list.curselection()
        i = sel[0] if sel else 0
        items = getattr(self, "_rv_items", [])
        has = i < len(items) and bool(items[i].get("step"))
        self._rv_msg = items[i]["msg"] if i < len(items) else ""
        self._rv_hint = "雙擊或按「✎ 修改這一步」直接改；改完會自動算已確認" if has else ""
        self._rv_text = (self._rv_msg + (f"　（{self._rv_hint}）" if has else "")) if i < len(items) else ""
        self._fit_rv_text()
        self.rv_edit.state(["!disabled"] if has else ["disabled"])

    def _fit_rv_text(self):
        """v0.40：「待確認」的說明：換行寬度跟著外框；區塊太矮放不下時只放得下的行數（結尾「…」，滑鼠停上去看全部），
        不會被切掉一半。"""
        import tkinter.font as tkfont
        lab, rvf = self.rv_full, getattr(self, "_rvf", None)
        if rvf is None:
            return
        if self._rv_empty or not self._rv_shown:             # v0.70：沒有待確認（v0.108：或收起來了）：說明、清單都收起來
            if lab.winfo_manager():
                lab.pack_forget()
            return
        text = self._rv_text
        try:
            W = max(T.px(80), rvf.winfo_width() - 6)
            f = tkfont.Font(root=lab, font=lab.cget("font"))
            # v0.71：上面清單一行就看得完整句 → 下面只放怎麼改（以前同一句話上下各出現一次）
            msg = getattr(self, "_rv_msg", "")
            if msg and f.measure(msg) <= self.rv_list.winfo_width() - T.px(12):
                text = getattr(self, "_rv_hint", "")
            if not text:
                if lab.winfo_manager():
                    lab.pack_forget()
                return
            line = f.metrics("linespace")
            avail = rvf.winfo_height() - self._rv_head.winfo_reqheight() - T.px(10) - T.px(30)   # 清單至少留一點
            n_fit = int(avail // max(1, line))
            shown = bool(lab.winfo_manager())
            if n_fit < 1 and rvf.winfo_height() > 1:          # 連一行都放不下：先藏起來（拉大這一區就會出現）
                if shown:
                    lab.pack_forget()
                return
            if not shown:
                lab.pack(side="bottom", fill="x", pady=(4, 0), before=self.rv_list)
            out = text
            if text and rvf.winfo_height() > 1:
                need = -(-f.measure(text) // W)
                if need > n_fit:
                    keep = text
                    while keep and -(-f.measure(keep + "…") // W) > n_fit:
                        keep = keep[:max(0, len(keep) - max(1, len(keep) // 12))]
                    out = keep + "…" if keep else ""
            if int(tknum(lab.cget("wraplength"))) != W:
                lab.configure(wraplength=W)
            if str(lab.cget("text")) != out:
                lab.configure(text=out)
            lab._tip_text = text if out != text else None
        except (tk.TclError, ValueError):
            pass

    def _fill_reviews(self, rec):
        self.rv_list.delete(0, "end")
        self._rv_items = R.open_reviews(rec)
        for r in self._rv_items:
            self.rv_list.insert("end", r["msg"])
        self._show_review_text()
        n = len(self._rv_items)
        self._set_rv_empty(not n)
        self._rv_title()
        self._rv_soon()

    # ------------------------------------------------------------------ 待確認收成一行（v0.108.0）
    ROWS_MIN = 6                                             # 時間軸至少看得到幾步，不夠就先把待確認收起來

    def _rv_title(self):
        n = len(getattr(self, "_rv_items", []))
        self.rv_title.configure(text=(f"{'▾' if self._rv_shown else '▸'} ⚠ 待確認（{n}）" + ("" if self._rv_shown else "　點一下展開"))
                                if n else "✓ 沒有待確認的地方", fg=T.WARNING if n else T.SUCCESS)

    def _rv_wanted(self):
        """要不要展開：自己按過 → 照你的；沒有 → 展開之後時間軸還看得到 ROWS_MIN 步才展開。（只看整塊的高度，不會來回跳）"""
        if self._rv_empty:
            return False
        mine = self.st.get("rv_open")
        if isinstance(mine, bool):
            return mine
        H = self._mid_paned.winfo_height()
        if H <= 1:
            return self._rv_shown
        row = int(tknum(ttk.Style(self.tl).lookup(str(self.tl.cget("style")), "rowheight") or 0)) or T.px(26)
        head = self.tl_head.winfo_reqheight() + T.px(4) + row
        return H - self._rv_h - T.px(8) - head >= self.ROWS_MIN * row

    def toggle_reviews(self):
        if self._rv_empty:
            return
        self.st["rv_open"] = not self._rv_shown
        self.app.save_state_soon()
        self._rv_fit()

    def open_reviews_here(self):
        """展開這顆樣品的待確認，選第一個。"""
        if not self._rv_shown and not self._rv_empty:
            self.toggle_reviews()
        if self.rv_list.size() and not self.rv_list.curselection():
            self.rv_list.selection_set(0)
            self._show_review_text()

    def _rv_soon(self):
        if self._rv_job is None:
            try:
                self._rv_job = self.mid.after_idle(self._rv_fit)
            except tk.TclError:
                self._rv_job = None

    def _rv_fit(self):
        """照 _rv_wanted 展開 / 收起，分隔線跟著移（收起來 = 只有標題那一行高）。"""
        self._rv_job = None
        try:
            vp, rvf = self._mid_paned, self._rvf
            H, sw = vp.winfo_height(), int(tknum(vp.cget("sashwidth")))
            if H <= 1 or not vp.winfo_ismapped():
                return
            show = self._rv_wanted()
            changed = show != self._rv_shown
            if changed:
                if not show and rvf.winfo_height() > T.px(70):
                    self._rv_h = max(T.px(150), rvf.winfo_height())     # 展開時的高度：再打開回到一樣高
                self._rv_shown = show
                self._rv_tried = None                        # 重新收起來：上次試過的位置不算（不然第二次收不下去）
                vp.hold_memory(not show)
                self._rv_parts(show)
                self._rv_title()
                rvf.update_idletasks()
            hh = self._rv_head.winfo_reqheight() + T.px(8)
            low = T.px(70) if show else hh
            if low != self._rv_min:                          # 有變才設：每設一次就會再排一次版，一直設會停不下來
                self._rv_min = low
                vp.paneconfigure(rvf, minsize=low)
            if show:
                if changed:
                    vp.set_sash(0, max(T.px(60), H - self._rv_h - sw))
            else:
                pos, now = H - hh - sw, vp.get_sash(0)
                if now is not None and abs(now - pos) > 2 and self._rv_tried != (H, hh, now):
                    self._rv_tried = (H, hh, now)            # 移不動就不要一直設
                    vp.set_sash(0, pos)
        except (tk.TclError, AttributeError):
            pass

    _rv_tried = _rv_min = None

    def _short_path(self, path):
        """v0.71：樣品根目錄之後那一段（例如 902\\902.json），不從磁碟開始寫整條（以前在右欄佔兩行）。"""
        root = self.cfg.get("root") or ""
        try:
            if root:
                rel = os.path.relpath(path, root)
                if not rel.startswith(".."):
                    return rel
        except ValueError:                                  # Windows：不同磁碟
            pass
        return os.path.join(os.path.basename(os.path.dirname(path)), os.path.basename(path))

    def _state_btn(self, b, text):
        """v0.70：「擱置 / 放棄」換字（▶ 繼續製作、↺ 取消放棄）：窄的時候只顯示的圖示也跟著換。"""
        b.configure(text=text)

    def _set_line(self, lab, text):
        """v0.70：樣品資訊卡裡的說明（子標題、量測結果、「還沒有紀錄檔」）：沒有字就整行收起來（空的標籤也要畫，
        切到樣品頁時多花時間），有字再照原本的位置放回去。"""
        try:
            if str(lab.cget("text")) != text:
                lab.configure(text=text)
            shown = bool(lab.winfo_manager())
            if bool(text) == shown:
                return
            if not text:
                lab.pack_forget()
                return
            if lab is self.prev_lab:
                lab.pack(fill="x", pady=(6, 0), before=self._mid_paned)
            elif lab is self.s_sub:
                lab.pack(fill="x", padx=T.px(14), pady=(2, 0), before=self.s_res if self.s_res.winfo_manager() else self.cbtn)
            else:
                lab.pack(fill="x", padx=T.px(14), pady=(4, 0), before=self.cbtn)
        except tk.TclError:
            pass

    def _set_rv_empty(self, empty):
        """v0.70：沒有待確認時「✎ 修改這一步」「✓ 已確認」、說明、清單都收起來（只留標題那一行）：
        切到樣品頁要畫的元件少 4 個；有待確認時照舊。"""
        empty = bool(empty)
        if empty == self._rv_empty:
            return
        self._rv_empty = empty
        self._rv_parts(self._rv_shown and not empty)

    def _rv_parts(self, show):
        """待確認的按鈕、清單、說明：一起出現 / 一起收起來。"""
        try:
            self._rv_head.set_visible(self.rv_edit, show)
            self._rv_head.set_visible(self.rv_ok, show)
            if not show:
                for w in (self.rv_full, self.rv_list):
                    if w.winfo_manager():
                        w.pack_forget()
            else:
                if not self.rv_list.winfo_manager():
                    self.rv_list.pack(fill="both", expand=True)
                self._fit_rv_text()
        except tk.TclError:
            pass

    def _on_pick_step(self):
        sel = self.tl.selection()
        if not sel or not self.sample:
            return
        self.step_id = sel[0]
        rec = self.record()
        step = next((x for x in rec.get("steps", []) if x["id"] == sel[0]), None)
        if step:
            self._show_step(self.sample, rec, step)
            if self.view_mode == "visual":
                self.vis_goto(rec["steps"].index(step))

    def select_step(self, sid):
        if self.tl.exists(sid):
            self.tl.selection_set(sid)
            self.tl.see(sid)
            self._on_pick_step()

    # ================================================================== 右欄
    def _clear(self):
        for w in self.body.winfo_children():
            w.destroy()
        self._imgs = []
        self._thumb_labels = {}

    def _show_empty(self):
        from .canvas_bars import SectionHead
        self._clear()
        # v0.104：從這裡就能開始（以前只有文字，要去左下角找小按鈕）。標題和按鈕畫在一張畫布上，元件數不變
        try:                                                 # v0.114：上面放一張圖（疊層的剖面＋時間軸），和其他頁的「開始」一樣
            from PIL import ImageTk

            from . import art
            from . import skin as SK
            from .icons import flat
            w, h, a = max(T.px(240), min(T.px(560), self._wl() + T.px(10))), T.px(130), T.accent(KEY)
            q = SK.pil_rr(w, h, T.px(12), "#ffffff").convert("RGBA")
            q.paste(art.picture("stack", w, h, a.get("bright") or a["main"]), (0, 0), q.getchannel("A"))
            self._imgs.append(ImageTk.PhotoImage(flat(q, T.CARD), master=self.body))
            tk.Label(self.body, image=self._imgs[-1], bg=T.CARD, bd=0).pack(anchor="w", pady=(0, T.px(8)))
        except Exception:                                    # noqa: BLE001 - 圖畫不出來就沒有圖
            pass
        head = SectionHead(self.body, "製程紀錄", icon="◆", color=T.accent(KEY)["main"])
        head.pack(fill="x")
        if self.lib is None or not self.lib.samples:
            b = head.add(FH.attach(ttk.Button(head, text="⇱ 選資料夾", command=self.pick_root), "samples_root", folder=True))
            b._main_color = T.accent(KEY)["main"]
            head.add(ttk.Button(head, text="⚗ 先用範例樣品試試看", command=self.open_demo))
        head.add(ttk.Button(head, text="▶ 一顆樣品從頭到尾", command=self.app.open_story))
        tk.Label(self.body, bg=T.CARD, fg=T.MUTED, font=T.font(10), anchor="w", justify="left", wraplength=self._wl(),
                 text="每個樣品資料夾（例如 …\\09 Demo project\\901）就是一個樣品，裡面的「NN 步驟名稱」子資料夾"
                      "（01 Transfer、05 Lithography…）就是一步一步的照片與資料。\n\n"
                      "1. 左邊「選資料夾」選樣品根目錄\n2. 「⇓ 從試算表匯入」把試算表的製程紀錄合進來，"
                      "每個樣品建立一個紀錄檔\n3. 對不起來的地方會列在「⚠ 待確認」\n\n"
                      "沒有資料想先看看：按「⚗ 先用範例樣品試試看」（合成資料）。").pack(fill="x", pady=(6, 0))
        self._wrap_body()

    def _wl(self, minus=0):
        """右欄文字的換行寬度：跟著欄位寬度（欄位窄的時候不會被切掉）。"""
        try:
            w = self.sf.canvas.winfo_width()
        except tk.TclError:
            w = 0
        return max(T.px(220), (w if w > 60 else T.px(560)) - T.px(30) - minus)

    def _h(self, text, top=14):
        tk.Label(self.body, text=text, bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"), anchor="w").pack(
            fill="x", pady=(top, 4))

    def _kv(self, parent, rows, wrap=None):
        g = tk.Frame(parent, bg=parent.cget("bg"))
        g.pack(fill="x")
        for r, (k, v) in enumerate(rows):
            tk.Label(g, text=k, bg=g.cget("bg"), fg=T.MUTED, font=T.font(9), anchor="nw").grid(row=r, column=0,
                                                                                               sticky="nw", pady=1)
            tk.Label(g, text=v, bg=g.cget("bg"), fg=T.TEXT, font=T.font(10, "bold"), anchor="w", justify="left",
                     wraplength=T.px(wrap) if wrap else self._wl(T.px(140))).grid(row=r, column=1, sticky="w",
                                                                                 padx=(12, 0), pady=1)
        return g

    # ------------------------------------------------------------------ v0.68.0：＃ 樣品的標籤（和 LowTempAnalysis 共用）
    def tags_of(self, s):
        """這個樣品的標籤（yeep-core sampletags：%LOCALAPPDATA%\\Yeep\\sample_tags.json，LowTempAnalysis 看到一樣的）。"""
        try:
            from ..yeep_core import sampletags as STG
            return STG.get(s["label"] if isinstance(s, dict) else s)
        except Exception:
            return []

    def set_tags(self, s, tags):
        """整串換掉；回傳換之前的。清單、概況跟著更新。"""
        from ..yeep_core import sampletags as STG
        label = s["label"] if isinstance(s, dict) else s
        new = STG.parse(tags) if isinstance(tags, str) else [str(t) for t in tags]
        old = STG.set_tags(label, new, by="Magic Tool")
        try:
            self.refresh_list()
            if self.sample and self.sample.get("label") == label:
                self._show_sample(self.sample, keep_step=True)
        except tk.TclError:
            pass
        self.app.status(f"＃ 樣品 {label} 的標籤：" + ("、".join(new) if new else "（清掉了）")
                        + "（LowTempAnalysis 看到一樣的；清單搜尋打 #標籤）")
        return old

    def edit_tags(self, s=None):
        from tkinter import simpledialog
        s = s or self.sample
        if not s:
            return None
        cur = "、".join(self.tags_of(s))
        txt = simpledialog.askstring("＃ 樣品的標籤", f"樣品 {s['label']} 的標籤（逗號或頓號分開，例如：論文、降溫 2、好的接點）；\n"
                                     "和 LowTempAnalysis 共用，清空就是拿掉：", initialvalue=cur, parent=self.app.root)
        if txt is None:
            return None
        return self.set_tags(s, txt)

    def _tags_row(self, s):
        row = tk.Frame(self.body, bg=T.CARD)
        row.pack(fill="x", pady=(4, 0))
        tags = self.tags_of(s)
        tk.Label(row, text="＃ " + ("、".join(tags) if tags else "還沒有標籤"), bg=T.CARD,
                 fg=T.accent("samples")["text"] if tags else T.MUTED, font=T.font(9), anchor="w").pack(side="left")
        b = ttk.Button(row, text="✎ 標籤", style="Neutral.Small.TButton", command=lambda: self.edit_tags(s))
        b.pack(side="left", padx=(8, 0))
        b._tip_text = "這個樣品的標籤（論文、降溫第幾次、好／壞接點…）：和 LowTempAnalysis 共用；清單搜尋打 #論文 只看有這個標籤的"
        self._tags_btn = b
        lb = ttk.Button(row, text="▶ 在 LowTempAnalysis 打開", style="Neutral.Small.TButton",
                        command=lambda: self.open_in_lta(s))
        lb.pack(side="left", padx=(6, 0))
        lb._tip_text = ("LowTempAnalysis 打開（或切到它）時開這個樣品的低溫量測資料庫（只傳樣品編號；"
                        "LowTempAnalysis 那邊「⋯ 更多 → 樣品總覽」看得到這個樣品的製程）")
        self._lta_btn = lb
        # 自己一列：右欄窄的時候和前面兩顆排在同一列會放不下
        db = ttk.Button(self.body, text="▶ 在 Daybook 看紀錄", style="Neutral.Small.TButton",
                        command=lambda: self.open_in_daybook(s))
        db.pack(anchor="w", pady=(4, 0))
        db._tip_text = "Daybook（待辦、實驗日誌）打開或切到它時，列出內容寫了 #這個編號 的日誌（只傳樣品編號）"
        self._daybook_btn = db
        return row

    def open_in_lta(self, s=None):
        """v0.69.0：叫 LowTempAnalysis 開這個樣品的資料庫（yeep-core yeepmsg；只傳樣品編號）。回傳訊息 id 或 None。"""
        s = s or self.sample
        if not s:
            return None
        try:
            from ..yeep_core import yeepmsg
            from ..core import yeeplink
            mid = yeepmsg.send("lowtempanalysis", "open", "magictool", {"sample": s["label"]}, base=yeeplink.msg_base())
        except Exception:
            mid = None
        self.app.status(f"已傳給 LowTempAnalysis：打開或切到 LowTempAnalysis 就會開樣品 {s['label']} 的資料庫"
                        if mid else "傳不過去（樣品編號不能有特殊字元）")
        return mid

    def open_in_daybook(self, s=None):
        """v0.98.0：叫 Daybook 列出 #這個樣品編號 的日誌（yeep-core yeepmsg；只傳樣品編號）。回傳訊息 id 或 None。"""
        s = s or self.sample
        if not s:
            return None
        try:
            from ..yeep_core import yeepmsg
            from ..core import yeeplink
            mid = yeepmsg.send("daybook", "open", "magictool", {"sample": s["label"]}, base=yeeplink.msg_base())
        except Exception:
            mid = None
        self.app.status(f"已傳給 Daybook：打開或切到 Daybook 就會列出 #{s['label']} 的日誌"
                        if mid else "傳不過去（樣品編號不能有特殊字元）")
        return mid

    def _show_overview(self, s, rec):
        self._clear()
        steps = rec.get("steps", [])
        from . import stepart as SA
        from .sample_hero import SampleHero
        hero = SampleHero(self.body, SA.build(rec), f"樣品 {s['label']}", f"做了 {len(steps)} 步", rec,
                          on_click=lambda: self.set_view("visual"), on_step=lambda st: self.select_step(st.get("id")))
        hero.pack(fill="x")
        tk.Label(self.body, text="在中間的時間軸點一步，看參數、照片與資料檔", bg=T.CARD, fg=T.MUTED, font=T.font(9),
                 anchor="w").pack(fill="x", pady=(6, 0))
        self._tags_row(s)
        n_img = 0
        if s["has_folder"]:
            for f in F.step_folders(s["dir"], self.cfg.get("folder_rule"), rec.get("start", "")):
                n_img += len(f["images"])
        cats = {}
        for x in steps:
            cats[K.category(x["kind"])] = cats.get(K.category(x["kind"]), 0) + 1
        self._h("概況")
        rows = [("步驟", f"{len(steps)} 步（" + "、".join(f"{K.CATEGORIES[c][0]} {n}" for c, n in cats.items()) + "）"),
                ("照片", f"{n_img} 張" if s["has_folder"] else "沒有資料夾"),
                ("紀錄檔", self._short_path(s["path"]) if s.get("rec") is not None else "（還沒有建立）")]
        self._kv(self.body, rows)
        self._gate_section(s, rec)
        if s["has_folder"]:
            loose = F.loose_files(s["dir"])
            loose = [p for p in loose if os.path.normcase(p) != os.path.normcase(s["path"])]
            if loose:
                self._h("樣品資料夾裡的檔案")
                self._file_rows(loose)
        # v0.17：相關量測檔（各機台資料夾裡檔名有這個編號的，背景找）
        self._h("相關量測檔（自動找）")
        rel_box = tk.Frame(self.body, bg=T.CARD)
        rel_box.pack(fill="x")
        self._rel_box = rel_box
        wait = tk.Label(rel_box, text="找檔名有這個編號的量測檔…", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w")
        wait.pack(fill="x")
        from .sample_tools import find_related
        key = s["key"]

        def got(res, box=rel_box):
            if not (self.sample and self.sample["key"] == key) or not box.winfo_exists():
                return
            for w in box.winfo_children():
                w.destroy()
            self.related = res
            if not res:
                fit_label(tk.Label(box, text="各機台的資料夾裡沒有檔名有這個編號的檔案（檔名用 202_… 這樣開頭就找得到）",
                                   bg=T.CARD, fg=T.FAINT, font=T.font(9), anchor="w", justify="left")).pack(fill="x")
                return
            body, self.body = self.body, box
            try:
                rm = self.raman_files(res)
                if len(rm) >= 2:                          # v0.73.0：同一片不同步驟的 Raman → 一鍵比較
                    b = ttk.Button(box, text=f"⇢ Raman 依步驟比較（{len(rm)} 個）", style=f"{KEY}.Small.TButton",
                                   command=lambda rm=rm: self.open_raman_steps(rm))
                    b.pack(anchor="w", pady=(0, 4))
                    b._tip_label = "⇢ Raman 依步驟比較"
                    b._tip_text = "這顆樣品在 Raman 資料夾裡的光譜一起打開，G、2D 峰位和寬度依製程步驟（轉移、退火、蝕刻…）排成比較圖"
                self._file_rows([p for _, p in res[:40]])
            finally:
                self.body = body
            if len(res) > 40:
                tk.Label(box, text=f"…還有 {len(res) - 40} 個", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(anchor="w")
            self._wrap_body()
        self.related = None
        find_related(self, s, got)
        self._etch_section(s)
        self._results_section(s)
        sh = rec.get("sheet") or {}
        if sh:
            self._h("試算表原文")
            txt = f"狀態：{sh.get('status') or '（空白）'}\n" + " → ".join(sh.get("process") or [])
            if sh.get("remark"):
                txt += f"\n備註：{sh['remark']}"
            tk.Label(self.body, text=txt, bg=T.TEXT_BG, fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                     wraplength=self._wl(), padx=8, pady=6).pack(fill="x")
        if rec.get("notes"):
            self._h("備註")
            tk.Label(self.body, text=rec["notes"], bg=T.CARD, fg=T.TEXT, font=T.font(10), anchor="w", justify="left",
                     wraplength=self._wl()).pack(fill="x")
        self._wrap_body()

    # ------------------------------------------------------------------ v0.74.0：量測結果（匯出的 result.json、LowTempAnalysis 的 .mtres.json）
    RESULT_ROWS = 5

    def result_folders(self, s):
        from ..core import settings as ST
        from ..fab import results_index as RI
        from .sample_tools import measurement_folders
        try:
            out_root = str(ST.output_root(self.app.settings))
        except Exception:
            out_root = None
        extra = ([s["dir"]] if s.get("has_folder") else []) + measurement_folders(self.app)
        extra += [d for k, d in (self.app.state.get("export_dirs") or {}).items() if str(k).startswith("result_")]
        return RI.folders(out_root, extra)

    def _etch_section(self, s):
        """概況裡「這顆樣品的蝕刻」（v0.102）：蝕刻紀錄填了這個樣品編號、或備註寫了 #編號 的。沒有就什麼都不顯示。"""
        box = tk.Frame(self.body, bg=T.CARD)
        box.pack(fill="x")
        key = s["key"]
        ep = self.app.pages.get("Etching")
        df = getattr(getattr(ep, "data", None), "df", None)       # 已經讀好的（可能是 Google Sheet）；沒有就讀本機 CSV

        def work(df=df):
            from ..etching import store
            try:
                hit = store.for_sample(store.read_log(S.etching_csv(self.app.settings)) if df is None else df, s["label"])
            except Exception:                                   # 紀錄檔讀不了：在 Etching 頁會說，這裡不擋
                return
            if hit is not None and len(hit):
                self.app.post(("call", lambda: self._show_etch(key, box, hit)))
        self.app.submit(work)

    def _show_etch(self, key, box, hit, n=5):
        if not (self.sample and self.sample["key"] == key) or not box.winfo_exists():
            return
        head = tk.Frame(box, bg=T.CARD)
        head.pack(fill="x", pady=(14, 4))
        tk.Label(head, text=f"這顆樣品的蝕刻（{len(hit)} 筆）", bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"),
                 anchor="w").pack(side="left")
        ids = [str(x) for x in hit["Record ID"]]
        b = ttk.Button(head, text="⇢ 在 Etching 看", style=f"{KEY}.Small.TButton", command=lambda: self.open_etch(ids))
        b.pack(side="right")
        lines = []
        for _, r in hit.head(n).iterrows():
            def num(c, f):
                v = r.get(c)
                return f.format(v) if isinstance(v, (int, float)) and v == v else ""
            lines.append("　".join(x for x in (
                str(r.get("DateTime") or "")[:16], str(r.get("Method") or ""), str(r.get("Material") or ""),
                num("T (sec)", "{:g} 秒"), num("d_material (nm)", "蝕刻 {:.1f} nm"), num("R_hBN(nm/sec)", "{:.3f} nm/s")) if x))
        if len(hit) > n:
            lines.append(f"…還有 {len(hit) - n} 筆")
        self._etch_lab = fit_label(tk.Label(box, text="\n".join(lines), bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                            justify="left"))
        self._etch_lab.pack(fill="x")
        self._wrap_body()

    def open_etch(self, ids):
        """切到 Etching、選好這幾筆。"""
        self.app.segment.select("Etching")
        self.app.page("Etching").data.reload(select_id=list(ids))

    def _results_section(self, s):
        """概況下面「量測結果」：先寫「找…」，背景找完換成重要數字一行 + 最近幾筆（每筆一行字 + 按鈕）。"""
        self._h("量測結果")
        box = tk.Frame(self.body, bg=T.CARD)
        box.pack(fill="x")
        self._res_box = box
        tk.Label(box, text="找這顆樣品的分析結果…", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w").pack(fill="x")
        key, gen = s["key"], object()
        self._res_gen = gen
        self.results = None
        fl = self.result_folders(s)
        logged = [p for p in (self.app.state.get("results_log") or []) if isinstance(p, str)]

        def work():
            from ..fab import results_index as RI
            try:
                res = RI.scan(s["label"], fl, paths=[p for p in logged if os.path.isfile(p)])
            except Exception:
                res = []
            self.app.post(("call", lambda: self._show_results(key, gen, box, res)))
        self.app.submit(work)

    def _show_results(self, key, gen, box, res):
        from ..fab import results_index as RI
        if getattr(self, "_res_gen", None) is not gen or not (self.sample and self.sample["key"] == key) \
                or not box.winfo_exists():
            return
        for w in box.winfo_children():
            w.destroy()
        self.results = res
        if not res:
            fit_label(tk.Label(box, text="還沒有這顆樣品的結果：分析完按「匯出」（Magic Tool）或存圖時存結果檔"
                                         "（LowTempAnalysis），檔名或來源檔有樣品編號就會列在這裡",
                               bg=T.CARD, fg=T.FAINT, font=T.font(9), anchor="w", justify="left")).pack(fill="x")
            self._wrap_body()
            return
        hi = RI.highlights(res)
        if hi:
            self._res_hi = fit_label(tk.Label(box, text="　".join(f"{k} {v}" for k, v, *_ in hi), bg=T.CARD, fg=T.TEXT,
                                              font=T.font(11, "bold"), anchor="w", justify="left"))
            self._res_hi.pack(fill="x", pady=(0, 4))
            self._res_hi._tip_text = "\n".join(f"{k} {v}：{a}（{t}）" for k, v, a, t in hi)
        for e in res[:self.RESULT_ROWS]:
            r = tk.Frame(box, bg=T.CARD)
            r.pack(fill="x", pady=1)
            ttk.Button(r, text="資料夾", style=f"{KEY}.Small.TButton",
                       command=lambda f=e["folder"]: open_external(f)).pack(side="right")
            if e["path"].endswith("result.json") and e["app"] == "Magic Tool":
                b = ttk.Button(r, text="↻ 重現", style=f"{KEY}.Small.TButton",
                               command=lambda p=e["path"]: self.reproduce_result(p))
                b.pack(side="right", padx=(0, 4))
                b._tip_label = "↻ 重現"
                b._tip_text = "切到那一頁，用當時的檔案、分析和參數重畫一次"
            vals = "、".join(f"{a} {b}" for a, b in e["values"][:4])
            app = "" if e["app"] == "Magic Tool" else f"（{e['app']}）"
            fit_label(tk.Label(r, text=f"{e['time']}　{e['analysis']}{app}" + (f"\n{vals}" if vals else ""),
                               bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left")
                      ).pack(side="left", fill="x", expand=True)
        if len(res) > self.RESULT_ROWS:
            tk.Label(box, text=f"…還有 {len(res) - self.RESULT_ROWS} 筆（重要數字取最新的）", bg=T.CARD, fg=T.MUTED,
                     font=T.font(9)).pack(anchor="w")
        self._wrap_body()

    def reproduce_result(self, path):
        """Magic Tool 的 result.json → 交給分析頁的「重現」（它會切到那一頁）。"""
        import json
        try:
            with open(path, encoding="utf-8") as f:
                inst = json.load(f).get("instrument")
            pg = self.app.page(inst) if inst else None
        except Exception:
            pg = None
        if pg is None or not hasattr(pg, "reproduce"):
            self.app.status("這個結果檔不是 Magic Tool 分析頁的，只能開資料夾", "warn")
            return None
        return pg.reproduce(path)

    # ------------------------------------------------------------------ v0.73.0：Raman 依製程步驟比較
    RAMAN_EXT = (".txt", ".csv", ".dat", ".asc", ".spe", ".wdf")

    def raman_files(self, related):
        """相關量測檔裡、在 Raman 頁資料夾的光譜（同一個資料夾裡最多的那一組，才能一次選起來）。"""
        pg = self.app.pages.get("Raman")
        rf = getattr(getattr(pg, "data", None), "folder", None) or ((self.app.state.get("pages") or {}).get("Raman") or {}).get("folder")
        if not rf:
            return []
        rf = os.path.normcase(os.path.normpath(rf))
        hits = [p for f, p in (related or []) if os.path.normcase(os.path.normpath(f)) == rf
                and os.path.splitext(p)[1].lower() in self.RAMAN_EXT]
        if not hits:
            return []
        dirs = {}
        for p in hits:
            dirs.setdefault(os.path.dirname(p), []).append(p)
        return sorted(max(dirs.values(), key=len))

    def open_raman_steps(self, paths):
        """切到 Raman、選「依製程步驟比較（同一片）」、把這些光譜選起來。"""
        if not paths:
            return None
        self.app.segment.select("Raman")
        pg = self.app.page("Raman")
        try:
            pg.select_analysis("依製程步驟比較（同一片）")
        except Exception:
            pass
        pg.data.set_folder(os.path.dirname(paths[0]), select=list(paths))
        return pg

    # ------------------------------------------------------------------ v0.72.0：閘極與幾何（電容、每伏特載子、W/L、樣品座）
    def _gate_section(self, s, rec):
        """概況下面一段：底閘 / 頂閘電容、n 每伏特、通道 W×L、樣品座（哪個磁場軸垂直樣品）。一個標籤畫完，元件少。"""
        from ..fab import gate as G
        row = tk.Frame(self.body, bg=T.CARD)
        row.pack(fill="x", pady=(14, 4))
        tk.Label(row, text="閘極與幾何", bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"), anchor="w").pack(side="left")
        b = ttk.Button(row, text="✎ 閘極與幾何", style="Neutral.Small.TButton", command=lambda: self.edit_gate(s))
        b.pack(side="left", padx=(8, 0))
        b._tip_text = ("底閘（多半 SiO2 280 nm）、頂閘（轉移的 hBN，厚度預設抓 AFM 量的頂層 hBN）的電容和每伏特誘發的載子；"
                       "通道寬、長（PPMS 的 R–H 會自動帶入）；樣品座決定哪個磁場軸垂直樣品")
        self._gate_btn = b
        rows = G.summary_rows(G.settings(rec))
        tk.Label(self.body, text="\n".join(f"{k}　{v}" for k, v in rows), bg=T.CARD, fg=T.TEXT, font=T.font(9),
                 anchor="w", justify="left", wraplength=self._wl()).pack(fill="x")

    def gate_of(self, s):
        """這個樣品的閘極與幾何設定（合上預設）。"""
        from ..fab import gate as G
        return G.settings(self.record(s) or {})

    def set_gate(self, s, g):
        """存回紀錄檔（"gate"）；回傳存的內容。"""
        from ..fab import gate as G
        rec = self.lib.preview(s)
        rec["gate"] = G.to_record(g)
        R.save(rec, s["path"])
        s["rec"] = rec
        s.pop("rec_preview", None)
        try:
            if self.sample is s or (self.sample and self.sample.get("key") == s.get("key")):
                self._show_sample(s, keep_step=True)
        except tk.TclError:
            pass
        self.app.status(f"樣品 {s['label']} 的閘極與幾何存好了（PPMS 打開這個樣品的檔案會自動帶 W、L）", kind="ok")
        return rec["gate"]

    def edit_gate(self, s=None):
        s = s or self.sample
        if not s:
            return None
        from .gate_dialog import GateDialog
        return GateDialog(self.app.root, s["label"], self.gate_of(s), lambda g: self.set_gate(s, g))

    def _show_step(self, s, rec, step):
        self._clear()
        kind = step["kind"]
        col = K.color(kind)
        head = WrapRow(self.body, bg=T.CARD, padx=8)
        head.pack(fill="x")
        from . import stepart as SA
        head.add(tk.Label(head, image=SA.node(head, kind, T.px(38), T.px(38), True, True), bg=T.CARD, bd=0))
        name = K.label(kind) + (f" #{step.get('n', 1)}" if kind in K.GROUP_KINDS else "")
        head.add(tk.Label(head, text=name, bg=T.CARD, fg=T.TEXT, font=T.font(15, "bold")))
        head.add(Chip(head, K.CATEGORIES[K.category(kind)][0], fg="#ffffff", bg=col))
        head.add(ttk.Button(head, text="✎ 編輯這一步", style=f"{KEY}.Small.TButton",
                            command=lambda: self.open_step_editor(s, rec, step)), side="right")
        src = step.get("source", [])
        srct = ("手動新增" if "manual" in src else "資料夾＋試算表" if len(src) == 2 else
                "只有資料夾" if "folder" in src else "只有試算表") + ("（在軟體裡改過）" if step.get("edited") else "")
        dt = _date_text(step.get("date", ""), step.get("date_end", ""))
        tk.Label(self.body, text="　".join(x for x in (dt or "（照片檔名沒有日期）", srct) if x), bg=T.CARD, fg=T.MUTED,
                 font=T.font(9), anchor="w").pack(fill="x", pady=(4, 0))
        i = next((k for k, x in enumerate(rec.get("steps", [])) if x is step or x.get("id") == step.get("id")), None)
        if i is not None:                                    # v0.118：這一步改了剖面的哪裡；右邊可以直接看上一步、下一步
            from .sample_hero import StepBand
            StepBand(self.body, rec, i, on_step=lambda st: self.select_step(st.get("id"))).pack(fill="x", pady=(8, 0))
        msgs = [r["msg"] for r in R.open_reviews(rec) if r.get("step") == step["id"]]
        for m in msgs:
            wr = tk.Frame(self.body, bg=T.NOTE_BG)
            wr.pack(fill="x", pady=(6, 0))
            ttk.Button(wr, text="✎ 修改", style=f"{KEY}.Small.TButton",
                       command=lambda: self.open_step_editor(s, rec, step)).pack(side="right", padx=4, pady=3)
            tk.Label(wr, text="⚠ " + m, bg=T.NOTE_BG, fg=T.WARNING, font=T.font(9), anchor="w", justify="left",
                     wraplength=self._wl(T.px(90)), padx=8, pady=4).pack(side="left", fill="x", expand=True)
        if kind in K.GROUP_KINDS or kind == "litho_group":
            self._h("子步驟（可以選填）")
            have = {}
            for sub in step.get("substeps", []):
                have.setdefault(sub["kind"], []).append(sub)
            order = list(K.SUBSTEPS.get(kind, []))
            order += [k for k in have if k not in order]
            order.sort(key=lambda k: K.SUB_ORDER.get(k, 99))
            for k in order:
                for sub in have.get(k, [None]):
                    self._sub_row(k, sub)
        pr = K.params_text(kind, step.get("params"))
        if pr:
            self._h("參數")
            self._kv(self.body, pr)
        imgs, data = [], []
        if s["has_folder"] and step.get("folders"):
            self._h("資料夾")
            for fname in step["folders"]:
                path = os.path.join(s["dir"], fname)
                info = F.scan_folder(path, rec.get("start", ""))
                imgs += [(fname, p) for p in info["images"]]
                data += info["data"]
                r = tk.Frame(self.body, bg=T.CARD)
                r.pack(fill="x", pady=1)
                ttk.Button(r, text="⇱", width=3, style=f"{KEY}.Small.TButton",
                           command=lambda p=path: open_external(p)).pack(side="right")
                tk.Label(r, text=fname, bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold")).pack(side="left")
                fit_label(tk.Label(r, text=f"　{len(info['images'])} 張照片、{len(info['data'])} 個資料檔", bg=T.CARD,
                                   fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(side="left", fill="x",
                                                                                                 expand=True)
        if imgs:
            self._h(f"照片（{len(imgs)}）")
            self._thumb_grid(imgs[:MAX_THUMBS])
            if len(imgs) > MAX_THUMBS:
                tk.Label(self.body, text=f"…還有 {len(imgs) - MAX_THUMBS} 張，按 ⇱ 看全部", bg=T.CARD, fg=T.MUTED,
                         font=T.font(9), anchor="w").pack(fill="x")
        if data:
            self._h(f"資料檔（{len(data)}）")
            self._file_rows(data)
        if step.get("raw"):
            self._h("試算表原文")
            tk.Label(self.body, text=" → ".join(step["raw"]), bg=T.TEXT_BG, fg=T.TEXT, font=T.font(9), anchor="w",
                     justify="left", wraplength=self._wl(), padx=8, pady=6).pack(fill="x")
        if step.get("notes"):
            self._h("備註")
            tk.Label(self.body, text=step["notes"], bg=T.CARD, fg=T.TEXT, font=T.font(10), anchor="w", justify="left",
                     wraplength=self._wl()).pack(fill="x")
        self._wrap_body()

    def _wrap_body(self):
        auto_wrap(self.body, 14)                            # 長文字跟著欄位寬度換行

    def _sub_row(self, k, sub):
        r = tk.Frame(self.body, bg=T.SUBTLE if sub else T.CARD, padx=8, pady=4)
        r.pack(fill="x", pady=1)
        tk.Label(r, text="✓" if sub else "○", bg=r.cget("bg"), fg=K.color(k) if sub else T.FAINT,
                 font=T.font(10, "bold"), width=2).pack(side="left")
        tk.Label(r, text=K.label(k), bg=r.cget("bg"), fg=T.TEXT if sub else T.FAINT, font=T.font(10, "bold"),
                 width=14, anchor="w").pack(side="left")
        if sub:
            txt = "　".join(f"{a} {b}" for a, b in K.params_text(k, sub.get("params")))
            if sub.get("folders"):
                txt = (txt + "　" if txt else "") + "資料夾 " + "、".join(sub["folders"])      # v0.118：以前是 ◙，看不懂
            tk.Label(r, text=txt or "（有做，沒有記參數）", bg=r.cget("bg"), fg=T.TEXT if txt else T.MUTED, font=T.font(9),
                     anchor="w", justify="left", wraplength=self._wl(T.px(190))).pack(side="left", fill="x", expand=True)
        else:
            tk.Label(r, text="沒有紀錄（之後可以補填）", bg=r.cget("bg"), fg=T.FAINT, font=T.font(9), anchor="w").pack(
                side="left")

    def _file_rows(self, paths):
        for p in paths:
            r = tk.Frame(self.body, bg=T.CARD)
            r.pack(fill="x", pady=1)
            ext = os.path.splitext(p)[1].lower()
            # 按鈕先放（優先拿到寬度）；檔名跟著寬度換行
            if ext in CAD.CAD_EXT:                          # DXF / GDS：預設 KLayout，另一個按鈕用 AutoCAD
                first = CAD.default_app(p, self.cfg.get("cad_default"))
                order = ["autocad"] if ext == ".dwg" else [first] + [a for a in ("klayout", "autocad") if a != first]
                for app in reversed(order):
                    ttk.Button(r, text=f"{CAD.APPS[app]} 開啟" if app == first else CAD.APPS[app],
                               style=f"{KEY}.Small.TButton",
                               command=lambda p=p, a=app: self.open_cad(p, a)).pack(side="right", padx=(4, 0))
            else:
                if ext in (".dat", ".txt", ".csv"):
                    ttk.Button(r, text="在 Magic Tool 開啟", style=f"{KEY}.Small.TButton",
                               command=lambda p=p: self.app.open_path(p)).pack(side="right")
                ttk.Button(r, text="開啟", style=f"{KEY}.Small.TButton",
                           command=lambda p=p: open_external(p)).pack(side="right", padx=(0, 4))
            fit_label(tk.Label(r, text=os.path.basename(p), bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                               justify="left")).pack(side="left", fill="x", expand=True)

    # ---- 照片縮圖：背景讀檔縮小，主執行緒建立 PhotoImage
    def _thumb_grid(self, items):
        from .photo_grid import PhotoGrid                    # v0.119：寬度多少排幾欄（以前固定三欄，視窗窄時第三張在外面、捲不到）
        g = PhotoGrid(self.body, items, (T.px(THUMB[0]), T.px(THUMB[1])), self.show_photo, KEY)
        g.pack(fill="x")
        todo = []
        self._thumb_labels.update(g.cells)
        for _fname, path in items:
            if path in self._thumb_cache:
                self._set_thumb(path, self._thumb_cache[path])
            else:
                todo.append(path)
        if todo:
            self.app.submit(lambda: self._load_thumbs(todo))

    def _load_thumbs(self, paths):
        try:
            from PIL import Image, ImageOps
        except ImportError:
            return
        size = (T.px(THUMB[0]), T.px(THUMB[1]))
        for p in paths:
            img = None
            if F.is_cloud_only(p):                          # 不要為了縮圖把雲端的照片一張張下載下來
                self.app.post(("call", lambda p=p: self._got_thumb(p, "cloud")))
                continue
            try:
                with Image.open(p) as im:
                    im.draft("RGB", size)
                    img = ImageOps.fit(im.convert("RGB"), size)        # 每張一樣大、填滿（點開是整張）
            except Exception:
                img = False
            self.app.post(("call", lambda p=p, img=img: self._got_thumb(p, img)))

    def _got_thumb(self, path, img):
        self._thumb_cache[path] = img
        cap = 150 if getattr(self.app, "low_power", False) else 400
        if len(self._thumb_cache) > cap:                     # 不要無限制佔記憶體（舊電腦模式更少）
            for k in list(self._thumb_cache)[:cap // 4]:
                self._thumb_cache.pop(k, None)
        self._set_thumb(path, img)

    def _set_thumb(self, path, img):
        lab = getattr(self, "_thumb_labels", {}).get(path)
        if lab is None or not lab.winfo_exists():
            return
        if img == "cloud":
            lab.configure(text="☁ 只在雲端\n點一下打開資料夾", fg=T.MUTED)
            return
        if not img:
            lab.configure(text="（無法預覽）")
            return
        try:
            from PIL import ImageTk
            ph = ImageTk.PhotoImage(img)
        except Exception:
            lab.configure(text="（無法預覽）")
            return
        self._imgs.append(ph)
        lab.configure(image=ph, text="")

    def show_photo(self, path, title=""):
        if self._thumb_cache.get(path) == "cloud" or F.is_cloud_only(path):
            return self.open_cloud(path)
        from .om_images import OMViewer
        OMViewer(self.app.root, [(title or os.path.basename(path), path)], KEY, title=os.path.basename(path))

    # ---- DXF / GDS：KLayout 或 AutoCAD
    def open_cad(self, path, app="klayout", ask=True):
        key = f"{app}_path"
        exe = CAD.find_app(app, self.cfg.get(key, ""))
        if not exe and ask:
            name = CAD.APPS[app]
            if not messagebox.askyesno(f"用 {name} 開啟", f"找不到 {name}。要自己指定 {name} 的程式位置嗎？\n"
                                                      f"（Windows：{'klayout_app.exe' if app == 'klayout' else 'acad.exe'}；"
                                                      f"Mac：{name}.app）", parent=self.app.root):
                return None
            exe = FH.ask_open(app, self.app.root, f"選 {name} 的程式", multiple=False)
            if not exe:
                return None
            self.save_cfg(rescan=False, **{key: os.path.normpath(exe)})
        if not exe:
            return None
        try:
            CAD.open_with(exe, path)
        except OSError as e:
            messagebox.showerror("開啟", f"{CAD.APPS[app]} 開不了：{e}", parent=self.app.root)
            return None
        self.app.status(f"用 {CAD.APPS[app]} 開啟：{os.path.basename(path)}", "ok")
        return exe

    # ---- 只在雲端的照片：打開資料夾讓使用者下載，下載完自動更新縮圖
    def open_cloud(self, path):
        reveal(path)
        lab = getattr(self, "_thumb_labels", {}).get(path)
        if lab is not None and lab.winfo_exists():
            lab.configure(text="☁ 已打開資料夾\n在那裡點兩下下載\n（下載完會自動顯示）", fg=T.TEXT)
        self.app.status(f"已打開資料夾：{os.path.dirname(path)}（在那裡點兩下照片就會下載，下載完這裡會自動更新）", "ok")
        self._cloud_watch[path] = time.time() + 300                 # 最多等 5 分鐘
        if not self._cloud_job:
            self._cloud_job = self.app.root.after(1500, self._check_cloud)
        return path

    def _check_cloud(self):
        self._cloud_job = None
        now = time.time()
        done = []
        for p, until in list(self._cloud_watch.items()):
            if now > until:
                self._cloud_watch.pop(p, None)
            elif os.path.exists(p) and not F.is_cloud_only(p):
                done.append(p)
                self._cloud_watch.pop(p, None)
        if done:
            for p in done:
                self._thumb_cache.pop(p, None)
            self.app.submit(lambda: self._load_thumbs(done))
        if self._cloud_watch:
            self._cloud_job = self.app.root.after(1500, self._check_cloud)

    # ================================================================== 動作
    def open_sample_dir(self):
        if self.sample and self.sample["has_folder"]:
            open_external(self.sample["dir"])

    def pick_root(self):
        d = FH.ask_dir("samples_root", self.app.root, "選樣品根目錄", inside=False,
                       initialdir=self.cfg.get("root") or None)
        if d:
            self.save_cfg(root=os.path.normpath(d))

    def save_cfg(self, rescan=True, **changes):
        if changes.get("root"):
            from . import recent
            recent.add(self.app, "Samples", changes["root"])
        new = dict(self.app.settings)
        sm = sample_settings(new)
        sm.update(changes)
        new["samples"] = sm
        self.app.settings = new
        self.cfg = sm
        S.save_settings(new)
        if rescan:
            self.rescan()

    def open_settings(self):
        SampleSettings(self)

    def create_record(self, s=None):
        s = s or self.sample
        if not s or not self.lib:
            return None
        rec = self.lib.preview(s)
        try:
            R.save(rec, s["path"])
        except OSError as e:
            messagebox.showerror("建立紀錄檔", f"寫不進去：{e}", parent=self.app.root)
            return None
        s["rec"] = rec
        s.pop("rec_preview", None)
        self.app.status(f"已建立紀錄檔：{s['path']}", "ok")
        self._show_sample(s, keep_step=True)
        self.refresh_list()
        return s["path"]

    def resolve_selected(self):
        sel = self.rv_list.curselection()
        if not sel or not self.sample:
            return
        self.resolve(self.sample, self._rv_items[sel[0]]["id"])

    def resolve(self, s, rid):
        """標記已確認：寫進紀錄檔（還沒有紀錄檔的樣品會順便建立）。"""
        return self.resolve_many([(s, rid)])

    def resolve_many(self, pairs):
        """好幾個一起算已確認：一顆樣品只寫一次紀錄檔、畫面最後才更新一次。→ 寫成功幾個"""
        by, n = {}, 0
        for s, rid in pairs:
            by.setdefault(s["key"], (s, set()))[1].add(rid)
        for s, rids in by.values():
            rec = self.lib.preview(s)
            for r in rec.get("review", []):
                if r["id"] in rids:
                    r["resolved"] = True
                    r["resolved_at"] = time.strftime("%Y-%m-%d %H:%M")
            try:
                R.save(rec, s["path"])
            except OSError as e:
                messagebox.showerror("待確認", f"{s['label']}：寫不進紀錄檔：{e}", parent=self.app.root)
                break
            s["rec"] = rec
            s.pop("rec_preview", None)
            n += len(rids)
        if self.sample and self.sample["key"] in by:
            self._show_sample(self.sample, keep_step=True)
        self._update_review_btn()
        return n

    def edit_review_step(self, rid=None):
        """待確認的那一步（例如推測的種類）→ 跳過去並打開步驟編輯。"""
        if not self.sample:
            return None
        items = getattr(self, "_rv_items", [])
        if rid is None:
            sel = self.rv_list.curselection()
            if not sel:
                return None
            r = items[sel[0]]
        else:
            r = next((x for x in items if x["id"] == rid), None)
        if not r or not r.get("step"):
            return None
        self.select_step(r["step"])
        rec = self.record()
        step = E.find(rec, r["step"])
        return self.open_step_editor(self.sample, rec, step) if step else None

    def _jump_review(self):
        sel = self.rv_list.curselection()
        if sel and self._rv_items[sel[0]].get("step"):
            self.select_step(self._rv_items[sel[0]]["step"])

    def _update_review_btn(self):
        n = len(self.lib.reviews()) if self.lib else 0
        self.review_btn.configure(text=f"⚠ 待確認（{n}）" if n else "✓ 沒有待確認")

    def open_reviews(self):
        if self.lib:
            ReviewDialog(self)

    def open_import(self):
        ImportDialog(self)

    def open_demo(self):
        from ..testdata import write_samples
        d = S.data_dir() / "demo_samples"
        p = write_samples(str(d))
        self.save_cfg(root=p["root"], sheet=p["sheet"], user=self.cfg.get("user") or "demo")
        self.app.status(f"已產生範例樣品（合成資料）：{p['root']}", "ok", open_path=p["root"])
        if self.app.prompts:                                    # v0.104：真的使用者：連試算表一起匯入、選好一顆，一次看到完整的樣子
            self.app.submit(lambda: self._finish_demo(p))
        return p

    def _finish_demo(self, p):
        """（背景）範例樣品：匯入範例試算表、建立紀錄檔 → 選 901。"""
        try:
            lib = self.apply_sheet(SH.parse_table(SH.fetch(p["sheet"], "")), p["sheet"])
            lib.import_all()
        except Exception as e:
            self.app.log(f"範例樣品匯入失敗：{e}")
            return

        def show():
            if self.cfg.get("root") != p["root"]:              # 匯入時使用者又換了資料夾
                return
            self.use_lib(lib)
            s = self.find("901")
            if s is not None:
                self.tree.selection_set(s["key"])
                self.tree.see(s["key"])
        self.app.post(("call", show))

    # ---- 匯入（對話框與自我測試共用）
    def fetch_sheet(self, source):
        sa = self.cfg.get("service_account") or str(S.service_account_path(self.app.settings))
        if (self.cfg.get("sheet_script_url") or "").strip() and SH.sheet_key(source) == SH.sheet_key(self.cfg.get("sheet", "")) \
                and "docs.google.com" in source:
            try:                                                # 試算表不公開也讀得到
                return SH.parse_table(self.sheet_writer().values())
            except Exception:
                pass
        rows = SH.parse_table(SH.fetch(source, sa))
        return rows

    def apply_sheet(self, rows, source):
        """存試算表快取並重新掃描（可以在背景執行緒呼叫；回傳新的 Library，介面更新交給呼叫的人）。"""
        lib = self._make_lib()
        lib.save_cache(rows, source)
        lib.scan()
        return lib

    def use_lib(self, lib):
        self._scan_gen += 1                                  # 進行中的掃描結果作廢
        self.scanning = False
        self.lib = lib
        self.refresh_list()
        self._update_review_btn()

    # ================================================================== v0.8：示意圖
    def reveal_for(self, w):
        """要指的按鈕在示意圖（播放、切線…）→ 先切到示意圖。"""
        vf = (self.vis or {}).get("frame")
        m = w
        while m is not None:
            if vf is not None and m is vf:
                if self.view_mode != "visual":
                    self.set_view("visual")
                return True
            m = getattr(m, "master", None)
        return False

    def set_view(self, mode, redraw=True):
        self.view_mode = mode
        self.st["view"] = mode
        for b, on in ((self.v_detail, mode == "detail"), (self.v_visual, mode == "visual")):
            b._main_color = T.accent(KEY)["main"] if on else None         # 選到的那顆用主色填滿
            b.configure(style=f"{KEY}.On.TButton" if on else f"{KEY}.Small.TButton")
        if mode == "visual":
            self.sf.pack_forget()
            self._build_vis()
            self.vis["frame"].pack(fill="both", expand=True)
            if redraw:
                self.vis_refresh()
        else:
            self.stop_play()
            if self.vis:
                self.vis["frame"].pack_forget()
            self.sf.pack(fill="both", expand=True)
        if redraw:
            self.app.save_state_soon()

    def _build_vis(self):
        if self.vis:
            return
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        from ..core import plotstyle
        plotstyle.apply()
        fr = tk.Frame(self.detail, bg=T.CARD)
        ctl = WrapRow(fr, bg=T.CARD, padx=4)                          # 放不下自動換行
        ctl.pack(side="bottom", fill="x", pady=(6, 0))
        v = {"frame": fr}
        v["first"] = ttk.Button(ctl, text="⇤", width=3, style=f"{KEY}.Small.TButton", command=lambda: self.vis_goto(-1))
        v["prev"] = ttk.Button(ctl, text="◀", width=3, style=f"{KEY}.Small.TButton", command=lambda: self.vis_step_by(-1))
        v["play"] = ttk.Button(ctl, text="▶ 播放", style=f"{KEY}.Accent.TButton", command=self.toggle_play)
        v["next"] = ttk.Button(ctl, text="▶", width=3, style=f"{KEY}.Small.TButton", command=lambda: self.vis_step_by(1))
        v["last"] = ttk.Button(ctl, text="⇥", width=3, style=f"{KEY}.Small.TButton", command=lambda: self.vis_goto(None))
        for w in ("first", "prev", "play", "next", "last"):
            ctl.add(v[w], compact="▶" if w == "play" else None)
        v["cut"] = ttk.Button(ctl, text="✂ 切線", style=f"{KEY}.Small.TButton", command=self.start_cut)
        v["auto_cut"] = ttk.Button(ctl, text="↺ 自動", style=f"{KEY}.Small.TButton", command=lambda: self.set_cut(None))
        v["save"] = ttk.Button(ctl, text="存圖", style=f"{KEY}.Small.TButton", command=self.save_visual)
        v["copy"] = ttk.Button(ctl, text="⧉ 複製", style=f"{KEY}.Small.TButton", command=self.copy_figure)
        v["copy"]._tip_text = "把現在這張示意圖（畫到現在這一步）複製到剪貼簿，直接貼到 PowerPoint、Word（Ctrl+Shift+C；目前只有 Windows）"
        for w, short in (("cut", "✂"), ("auto_cut", "↺"), ("save", "⇩"), ("copy", "⧉")):
            ctl.add(v[w], side="right", compact=short)
        v["scale"] = ttk.Scale(fr, from_=0, to=1, command=self._on_scale)        # v0.114：圓點的拉桿（以前是白方塊）
        v["scale"].pack(side="bottom", fill="x", pady=(T.px(2), T.px(4)))
        v["scale"].bind("<ButtonRelease-1>", lambda e: v["scale"].after_idle(lambda: self.vis_step is not None and v["scale"].set(self.vis_step)), add="+")
        v["cap"] = fit_label(tk.Label(fr, text="", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w",
                                      justify="left", wraplength=self._wl()))
        v["cap"].pack(side="bottom", fill="x")
        # 看哪一張：兩張 / 放大剖面 / 放大俯視
        zr = WrapRow(fr, bg=T.CARD, padx=4)
        zr.pack(side="top", fill="x", pady=(0, 4))
        zr.add(tk.Label(zr, text="顯示", bg=T.CARD, fg=T.MUTED, font=T.font(9)))
        v["zoom"] = {}
        for mode, txt in (("both", "兩張"), ("section", "放大剖面"), ("top", "放大俯視")):
            v["zoom"][mode] = zr.add(ttk.Button(zr, text=txt, style=f"{KEY}.Small.TButton",
                                                command=lambda m=mode: self.set_vis_zoom(m)))
        # 圖放在可以上下捲動的區塊裡：寬度跟著欄位、高度依內容（螢幕矮的時候往下捲，不會被切掉）
        v["sf"] = ScrollFrame(fr)
        v["sf"].pack(fill="both", expand=True)
        v["fig"] = Figure(figsize=(6, 6), dpi=100)
        v["canvas"] = FigureCanvasTkAgg(v["fig"], master=v["sf"].body)
        from .zoom import install_mpl_zoom
        install_mpl_zoom(v["canvas"])                 # Ctrl + 滾輪：以滑鼠為中心放大縮小剖面 / 俯視圖
        v["canvas"].get_tk_widget().pack(anchor="nw")
        v["canvas"].get_tk_widget().configure(bg="white", highlightthickness=0)
        v["canvas"].mpl_connect("button_press_event", self._on_vis_click)
        v["w"] = 0
        from .widgets import keep_figure_fit
        v["fit"] = keep_figure_fit(v["canvas"])          # 螢幕縮放（125%、150%）時圖不會比畫布大而被切掉
        v["sf"].canvas.bind("<Configure>", lambda e: self._vis_resize(e.width), add="+")
        self._mark_zoom(v)
        self.vis = v

    def vis_zoom(self):
        return self.st.get("vis_zoom", "both")

    def set_vis_zoom(self, mode):
        """兩張 / 放大剖面 / 放大俯視。"""
        self.st["vis_zoom"] = mode
        if self.vis:
            self._mark_zoom(self.vis)
            self._vis_draw()
            self.vis["sf"].canvas.yview_moveto(0)
        self.app.save_state_soon()

    def _mark_zoom(self, v):
        for m, b in v["zoom"].items():
            b.configure(style=f"{KEY}.On.TButton" if m == self.vis_zoom() else f"{KEY}.Small.TButton")

    def _vis_size(self, width):
        """圖的大小（像素）：剖面約寬的 0.45、俯視約寬的 0.6（沒有輪廓檔只留一行字的高度）；
        放大其中一張時那一張變大、另一張不畫。"""
        has_top = bool(self.sample and any(not o.get("electrode") for o in self._outlines.get(self.sample["key"], [])))
        z = self.vis_zoom()
        if z == "section":
            return width, max(T.px(320), int(width * 0.8)), (1, 0)
        if z == "top":
            return width, (max(T.px(320), int(width * 0.95)) if has_top else T.px(140)), (0, 1)
        h1 = max(T.px(220), int(width * 0.46))
        h2 = max(T.px(200), int(width * 0.62)) if has_top else T.px(90)
        return width, h1 + h2, (h1, h2)

    def _vis_resize(self, width):
        v = self.vis
        if not v or width < 50 or abs(width - v["w"]) < 4:
            return
        # v0.85：圖的高度跟著寬度 → 圖變高就出現捲軸 → 變窄 → 圖變矮 → 捲軸消失 → 變寬 → …（每一輪都重畫一次示意圖，
        # 雲端 Windows 卡了 150 秒；v0.84.0 加的卡住紀錄抓到的）。同樣兩個寬度來回 VIS_FLIPS 次：停在窄的那個，
        # 直到來一個不一樣的寬度（視窗真的改大小、拖了分隔線）。
        import time as _time
        lock = v.get("w_lock")
        if lock:
            if abs(width - lock[1]) < 4:
                return
            v["w_lock"], v["w_flips"] = None, 0
        now = _time.monotonic()
        back = abs(width - v.get("w_last", -99)) < 4 and now - v.get("w_t", 0.0) < 2.0
        v["w_flips"] = v.get("w_flips", 0) + 1 if back else 0
        if v["w_flips"] >= VIS_FLIPS:
            narrow, wide = min(width, v["w"]), max(width, v["w"])
            v["w_lock"] = (narrow, wide)
            if width > v["w"]:
                return                                   # 已經在窄的那個：不動
        v["w_last"], v["w"], v["w_t"] = v["w"], width, now
        self._vis_apply_size()
        self._vis_draw()

    def _vis_apply_size(self):
        v = self.vis
        w, h, _ = self._vis_size(max(v["w"], 50))
        wid = v["canvas"].get_tk_widget()
        if int(tknum(wid.cget("width"))) != w or int(tknum(wid.cget("height"))) != h:
            wid.configure(width=w, height=h)
            wid.after_idle(v["fit"])
            wid.after(200, v["fit"])

    def outlines(self, s):
        """digitalize 的輪廓（背景讀，讀完再畫一次）。"""
        if not s or not s.get("has_folder"):
            return []
        if s["key"] in self._outlines:
            return self._outlines[s["key"]]
        self._outlines[s["key"]] = []
        from ..fab import visual as V

        def work():
            try:
                got = V.find_outlines(s["dir"])
            except Exception:
                got = []
            self.app.post(("call", lambda: self._got_outlines(s, got)))
        self.app.submit(work)
        return []

    def _got_outlines(self, s, got):
        self._outlines[s["key"]] = got
        if got and self.view_mode == "visual" and self.sample and self.sample["key"] == s["key"]:
            self.vis_refresh()

    def vis_refresh(self):
        if not self.vis:
            return
        rec = self.record() if self.sample else None
        n = len(rec.get("steps", [])) if rec else 0
        sc = self.vis["scale"]
        sc.configure(to=max(1, n - 1))
        sc.state(["!disabled"] if n > 1 else ["disabled"])
        if self.vis_step is None or self.vis_step >= n:
            self.vis_step = n - 1
        self._vis_lock = True
        sc.set(max(0, self.vis_step))
        self._vis_lock = False
        self._vis_draw()

    def _vis_draw(self):
        from ..fab import visual as V
        v = self.vis
        fig = v["fig"]
        fig.clear()
        rec = self.record() if self.sample else None
        if not rec:
            v["cap"].configure(text="選一個樣品")
            v["canvas"].draw_idle()
            return
        steps = rec.get("steps", [])
        i = self.vis_step if steps else -1
        if v["w"] > 50:
            self._vis_apply_size()
            v["fit"]()
        _, _, (h1, h2) = self._vis_size(max(v["w"], 400))
        v["top_ax"] = None
        try:
            outs = self.outlines(self.sample)
            if h1 and h2:
                gs = fig.add_gridspec(2, 1, height_ratios=[h1, h2])
                ax_s, ax_t = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])
            else:
                ax_s = fig.add_subplot(111) if h1 else None
                ax_t = fig.add_subplot(111) if h2 else None
            if ax_s is not None:
                V.draw_section(ax_s, rec, i if steps else None, highlight=True, outlines=outs)
            if ax_t is not None:
                v["top_ax"] = ax_t
                V.draw_top(ax_t, rec, outs, i if steps else None)
            fig.tight_layout(pad=0.6)
        except Exception as e:                                   # 示意圖畫不出來不要影響其他功能
            self.app.log(f"示意圖：{e}")
        if steps:
            st = steps[i]
            v["cap"].configure(text=f"第 {i + 1} / {len(steps)} 步　{K.step_name(st)}　" +
                               _date_text(st.get("date", ""), st.get("date_end", "")) + "\n" + K.summary(st))
        else:
            v["cap"].configure(text="還沒有步驟：按「＋ 新增步驟」")
        v["canvas"].draw_idle()

    # ---- 剖面的切線：在俯視圖上點兩下（起點 A、終點 A'），存進紀錄檔
    def start_cut(self):
        if not self.sample:
            return
        if not any(not o.get("electrode") for o in self.outlines(self.sample)):
            self.app.status("這個樣品沒有 digitalize 的 flake 輪廓檔，剖面是示意版面，不能設定切線", "warn")
            return
        if self.vis_zoom() == "section":                    # 切線要在俯視圖上點：放大剖面時先切回兩張
            self.set_vis_zoom("both")
        self._cut_pts = []
        self.vis["cap"].configure(text="✂ 在俯視圖上點兩下：先點起點 A、再點終點 A'（按「↺ 自動」恢復自動切線）")

    def _on_vis_click(self, ev):
        if self._cut_pts is None or ev.inaxes is None or ev.inaxes is not self.vis.get("top_ax") or ev.xdata is None:
            return
        self._cut_pts.append([float(ev.xdata), float(ev.ydata)])
        if len(self._cut_pts) == 1:
            ev.inaxes.plot([ev.xdata], [ev.ydata], "o", color="#be185d", zorder=11)
            self.vis["canvas"].draw_idle()
            self.vis["cap"].configure(text="✂ 再點終點 A'")
            return
        pts, self._cut_pts = self._cut_pts, None
        self.set_cut(pts)

    def set_cut(self, pts):
        """pts = [[x1, y1], [x2, y2]]；None = 自動切線。存進紀錄檔（不會寫試算表）。"""
        s = self.sample
        if not s:
            return False
        self._cut_pts = None
        rec = copy.deepcopy(self.lib.preview(s))
        vis = rec.setdefault("visual", {})
        if pts:
            vis["cut"] = [list(map(float, pts[0])), list(map(float, pts[1]))]
        else:
            vis.pop("cut", None)
        try:
            R.save(rec, s["path"])
        except OSError as e:
            self.app.status(f"切線存不進紀錄檔：{e}", "error")
            return False
        s["rec"] = rec
        s.pop("rec_preview", None)
        self.app.status("已設定剖面切線" if pts else "剖面改回自動切線", "ok")
        self._vis_draw()
        return True

    def _on_scale(self, val):
        if getattr(self, "_vis_lock", False):
            return
        i = int(round(float(val)))
        if i != self.vis_step:
            self.vis_step = i
            self._vis_draw()

    def vis_goto(self, i):
        if not self.vis:
            return
        rec = self.record() if self.sample else None
        n = len(rec.get("steps", [])) if rec else 0
        if not n:
            return
        self.vis_step = (n - 1 if i is None else 0 if i < 0 else min(i, n - 1))
        self._vis_lock = True
        self.vis["scale"].set(self.vis_step)
        self._vis_lock = False
        self._vis_draw()

    def vis_step_by(self, d):
        self.vis_goto(max(0, (self.vis_step or 0) + d))

    def toggle_play(self):
        if self._play_job:
            self.stop_play()
            return
        rec = self.record() if self.sample else None
        if not rec or not rec.get("steps"):
            return
        if self.vis_step is None or self.vis_step >= len(rec["steps"]) - 1:
            self.vis_goto(0)
        self.vis["play"].configure(text="‖ 暫停")
        self._play_job = self.app.root.after(900, self._play_tick)

    def _play_tick(self):
        self._play_job = None
        rec = self.record() if self.sample else None
        if not rec or self.view_mode != "visual" or self.vis_step >= len(rec.get("steps", [])) - 1:
            self.stop_play()
            return
        self.vis_step_by(1)
        self._play_job = self.app.root.after(900, self._play_tick)

    def stop_play(self):
        if self._play_job:
            self.app.root.after_cancel(self._play_job)
            self._play_job = None
        if self.vis:
            self.vis["play"].configure(text="▶ 播放")

    def copy_figure(self):
        """示意圖上的「⧉ 複製」、Ctrl+Shift+C（v0.112）：和「存圖」同樣的畫法，畫到現在這一步。→ 成功沒。"""
        from . import clip
        from ..fab import visual as V
        if not self.sample:
            self.app.status("先選一個樣品", "warn")
            return False
        return clip.copy_from(self.app, lambda: clip.png_image(lambda fp: V.render_png(
            fp, self.record(), self.outlines(self.sample), self.vis_step, size=(9, 5.4), fmt="png")))

    def card_info(self):
        """圖卡（v0.121）：樣品編號、做了幾步、量到的 Tc／電阻、示意圖（畫到現在這一步）。還沒有紀錄 → None"""
        rec = self.record() if self.sample else None
        steps = (rec or {}).get("steps") or []
        if not steps:
            return None
        from . import clip
        from ..fab import visual as V
        r, outlines, upto = rec.get("results") or {}, self.outlines(self.sample), self.vis_step
        nums = [("做了", f"{len(steps)} 步", f"最後一步：{K.step_name(steps[-1])}")]
        nums += [(n, f"{r[k]:g} {u}", "") for n, k, u in (("Tc", "tc_k", "K"), ("低溫電阻", "r_ohm", "Ω")) if isinstance(r.get(k), (int, float))]

        def draw(w, h=0):
            size = (9.0, 9.0 * h / w if h else 5.4)
            return clip.png_image(lambda fp: V.render_png(fp, rec, outlines, upto, what="both" if outlines else "section", size=size,
                                                          dpi=w / 9.0, fmt="png"))      # 沒有輪廓檔：只放剖面（俯視是空的）
        return dict(title=f"樣品 {self.sample['label']}", sub="", say=PLP.sample(rec, K.step_name)[0], nums=nums, key=KEY, icon="layers"), draw

    def save_visual(self, path=None):
        """存示意圖。沒給檔名（按鈕）：v0.29 起先開「存圖」預覽小視窗（剖面 / 俯視、標題、簡報 / 期刊大小）；
        取消「每次存圖都先看預覽」的話直接選檔名。"""
        if not self.sample:
            return None
        from ..fab import visual as V
        if path is None and self.app.state.get("save_preview", True) and self.record():
            from .save_fig import SampleSaveDialog
            old = getattr(self, "_save_dlg", None)
            try:
                if old is not None and old.winfo_exists():
                    old.destroy()
            except tk.TclError:
                pass
            self._save_dlg = SampleSaveDialog(self)
            return self._save_dlg
        if path is None:
            path = filedialog.asksaveasfilename(parent=self.app.root, defaultextension=".png",
                                                initialfile=f"{R.safe_name(self.sample['label'])}_示意圖.png",
                                                filetypes=[("PNG", "*.png")])
            if not path:
                return None
        V.render_png(path, self.record(), self.outlines(self.sample), self.vis_step, size=(9, 5.4))
        self.app.status(f"已存圖：{path}", "ok", open_path=path)
        return path

    # ================================================================== v0.7：編輯
    def user(self):
        return self.cfg.get("user") or "me"

    def _selected_step(self):
        sel = self.tl.selection()
        return sel[0] if sel else None

    def open_step_editor(self, s, rec, step=None, after=None):
        return SE.StepEditor(self, s, copy.deepcopy(rec), copy.deepcopy(step) if step else None, after)

    def recover_draft(self, r):
        """上次編輯到一半的步驟 / 結果：選到那顆樣品、打開編輯視窗、放回暫存的內容（還要按「儲存」才會存）。"""
        m = r.get("meta") or {}
        s = self.find(m.get("sample_key", "")) or self.find(m.get("sample", ""))
        if s is None:
            self.app.status(f"找不到樣品「{m.get('sample', '')}」（資料夾改名或搬走了？）：暫存先留著", "warn")
            return None
        self.refresh_list(select=s["key"])
        if m.get("dialog") == "result":
            return SE.ResultDialog(self, s, None, draft=r["payload"])
        rec = self.record(s)
        step = E.find(rec, m["step_id"]) if m.get("step_id") else None
        if m.get("step_id") and step is None:
            self.app.status("原本那一步找不到了（可能被刪掉）：改成用「新增步驟」放回暫存的內容", "warn")
        return SE.StepEditor(self, s, copy.deepcopy(rec), copy.deepcopy(step) if step else None, m.get("after") or None,
                             draft=r["payload"], draft_kind=r["kind"])

    def new_step(self):
        if not self.sample:
            return None
        rec = self.record()
        after = self._selected_step() or (rec["steps"][-1]["id"] if rec.get("steps") else None)
        return self.open_step_editor(self.sample, rec, None, after)

    def edit_selected_step(self):
        sid = self._selected_step()
        if not self.sample or not sid:
            return None
        rec = self.record()
        step = E.find(rec, sid)
        return self.open_step_editor(self.sample, rec, step) if step else None

    def add_step(self, s, new, after=None):
        rec = copy.deepcopy(self.lib.preview(s))
        sid = E.insert_step(rec, new, after, self.user())
        if self.commit(s, rec, f"已新增 {K.step_name(E.find(rec, sid))}", select_step=sid):
            self.journal_step(rec, sid)
        return sid

    def edit_step(self, s, sid, new):
        rec = copy.deepcopy(self.lib.preview(s))
        step = E.update_step(rec, sid, new, self.user())
        n = self._resolve_step_reviews(rec, sid)
        if self.commit(s, rec, f"已修改 {K.step_name(step)}" + (f"（{n} 項待確認一併標成已確認）" if n else ""),
                       select_step=sid):
            self.journal_step(rec, sid)

    @staticmethod
    def _resolve_step_reviews(rec, sid):
        """使用者改過這一步 = 看過了：這一步的待確認自動標成已確認。"""
        n = 0
        for r in rec.get("review", []):
            if r.get("step") == sid and not r.get("resolved"):
                r["resolved"] = True
                r["resolved_at"] = time.strftime("%Y-%m-%d %H:%M")
                r["by"] = "edit"
                n += 1
        return n

    def delete_selected_step(self, confirm=True):
        sid = self._selected_step()
        if not self.sample or not sid:
            return
        rec = copy.deepcopy(self.record())
        step = E.find(rec, sid)
        if confirm and not messagebox.askyesno("刪除步驟", f"刪除「{K.step_name(step)}」？\n（資料夾和照片不會被刪，只是紀錄裡拿掉這一步）",
                                               parent=self.app.root):
            return
        E.delete_step(rec, sid, self.user())
        self.journal_delete(rec, sid)
        self._resolve_step_reviews(rec, sid)
        self.commit(self.sample, rec, f"已刪除 {K.step_name(step)}")

    def move_selected(self, delta):
        sid = self._selected_step()
        if not self.sample or not sid:
            return
        rec = copy.deepcopy(self.record())
        if E.move_step(rec, sid, delta, self.user()):
            self.commit(self.sample, rec, "", select_step=sid)

    def toggle_state(self, which):
        if not self.sample:
            return None
        state = (self.record().get("status") or {}).get("state", "active")
        if which == state:                                   # 繼續製作 / 取消放棄
            self.change_state(self.sample, "active")
            return None
        return SE.StateDialog(self, self.sample, which)

    def change_state(self, s, state, reason="", next_date=None):
        rec = copy.deepcopy(self.lib.preview(s))
        E.set_state(rec, state, reason, next_date, user=self.user())
        if self.commit(s, rec, f"{s['label']}：{K.state_label(state)}"):
            from ..fab import journal_link as JL
            self.log_journal(JL.state_entry(rec, self.owner(rec), self.author()))

    def open_results(self, source_page=None):
        return SE.ResultDialog(self, self.sample, source_page)

    def save_results(self, s, vals, source=""):
        rec = copy.deepcopy(self.lib.preview(s))
        E.set_results(rec, source=source, user=self.user(), **vals)
        if self.commit(s, rec, f"{s['label']}：已更新結果"):
            from ..fab import journal_link as JL
            self.log_journal(JL.result_entry(rec, self.owner(rec), self.author()))

    # ---------------------------------------------------------------- v0.17 工具
    def make_labels(self, which="selected", path=None, on_done=None):
        from .sample_tools import make_labels
        return make_labels(self, which, path, on_done)

    def build_state_menu(self):
        """「◐ 狀態 ▾」的選單（自我測試直接看內容：Windows 的 tk_popup 會停住等人按）。"""
        m = tk.Menu(self.state_btn, tearoff=0)
        for b in (self.hold_btn, self.ab_btn):
            m.add_command(label=str(b.cget("text")), command=b.invoke)
        return m

    def state_menu(self):
        """「◐ 狀態 ▾」（v0.111.0）：擱置 / 放棄（已經擱置、放棄的顯示「繼續製作」「取消放棄」）。點了還會問原因，不會直接改。"""
        m = self.build_state_menu()
        try:
            m.tk_popup(*menu_xy(self.state_btn))
        finally:
            m.grab_release()
        return m

    def labels_menu(self):
        n = len(self._filtered())
        m = tk.Menu(self.qr_btn, tearoff=0)
        m.add_command(label=f"這一顆（{self.sample['label'] if self.sample else '—'}）",
                      command=lambda: self.make_labels("selected"))
        m.add_command(label=f"清單上列出來的全部（{n} 顆，A4 每張 24 格）", command=lambda: self.make_labels("list"))
        try:
            m.tk_popup(*menu_xy(self.qr_btn))
        finally:
            m.grab_release()
        return m

    def open_kanban(self):
        from .sample_tools import KanbanDialog
        return KanbanDialog(self)

    def open_new_sample(self):
        return SE.NewSampleDialog(self)

    def create_sample(self, label, typ="", start="", project=""):
        """project = None → 存在這台電腦；"" → 根目錄底下；其他 → 那個專案資料夾底下。"""
        if self.lib and any(x["label"].lower() == label.lower() for x in self.lib.samples):
            raise ValueError(f"已經有「{label}」這個樣品了")
        if project is None or not self.cfg.get("root"):
            d, path = "", R.local_path(S.data_dir(), self.user(), label)
        else:
            parts = [self.cfg["root"]] + [p.strip() for p in project.split(" / ") if p.strip()] + [R.safe_name(label)]
            d = os.path.join(*parts)
            if os.path.isdir(d) and os.listdir(d):
                raise ValueError(f"資料夾已經存在而且不是空的：{d}")
            os.makedirs(d, exist_ok=True)
            path = R.record_path(d, self.cfg.get("record_name"))
        rec = {"label": label, "user": self.user(), "project": project or "", "type": typ, "start": start, "folder": d,
               "status": {"state": "active", "stopped_at": None}, "results": {}, "steps": [], "review": [], "notes": "",
               "created": time.strftime("%Y-%m-%d %H:%M:%S")}
        E.log(rec, "建立樣品", "", self.user())
        s = {"key": R.sample_key(self.user(), label), "label": label, "project": project or "", "dir": d, "path": path,
             "rec": None, "has_folder": bool(d), "sheet": None}
        if self.lib is not None:
            self.lib.samples.append(s)
            self.lib.samples.sort(key=lambda x: R._sort_key(x["label"]))
        if self.commit(s, rec, f"已建立樣品 {label}" + (f"：{d}" if d else "（紀錄存在這台電腦）")):
            from ..fab import journal_link as JL
            self.log_journal(JL.new_sample_entry(rec, self.owner(rec), self.author()))
        self.refresh_list(select=s["key"])
        return s

    def commit(self, s, rec, msg="", select_step=None):
        """存紀錄檔 → 更新畫面 → （有開自動更新）背景寫進試算表。"""
        if self.cfg.get("sheet_sync"):
            self._sync_seq = getattr(self, "_sync_seq", 0) + 1      # v0.54：哪一次修改（舊的寫入結果不會把新的修改標成已寫）
            rec["sync"] = {"state": "pending", "time": time.strftime("%Y-%m-%d %H:%M"), "seq": self._sync_seq}
        try:
            R.save(rec, s["path"])
        except OSError as e:
            messagebox.showerror("樣品紀錄", f"寫不進紀錄檔：{e}", parent=self.app.root)
            return False
        s["rec"] = rec
        s.pop("rec_preview", None)
        if msg:
            self.app.status(msg, "ok")
        if self.sample and self.sample["key"] == s["key"]:
            self.step_id = select_step or self.step_id
            self._show_sample(s, keep_step=True)
            if select_step and self.tl.exists(select_step):
                self.select_step(select_step)
        self.refresh_list()
        self._update_review_btn()
        self._update_sync_btn()
        from ..core import offline as OF
        if self.cfg.get("sheet_sync") and self.can_sync() and not OF.forced():    # v0.63 離線模式：留著「待寫入」，之後一起送
            self.sync_many([s])
        return True

    # ---- v0.54：研究日誌（每一步同時記一筆到 Sample Tracking 的「日誌」分頁）
    @property
    def journal(self):
        if getattr(self, "_journal", None) is None:
            from ..yeep_core.journal import Journal
            self._journal = Journal(os.path.join(str(S.data_dir()), "journal"))
        return self._journal

    def author(self):
        """誰記的：所有軟體共用的 identity.json（沒有 → 樣品設定的使用者名稱）。"""
        try:
            n = S.user_name(self.app.settings)
        except Exception:
            n = ""
        return n or self.cfg.get("user") or ""

    def owner(self, rec):
        return (rec or {}).get("user") or self.cfg.get("user") or ""

    def journal_on(self):
        return bool(self.cfg.get("journal", True))

    def log_journal(self, entry):
        """記一筆（先存在這台電腦，再背景送到試算表；沒網路下次再送）。"""
        if not self.journal_on():
            return None
        try:
            self.journal.add(entry)
        except OSError as e:
            self.app.status(f"日誌存不進這台電腦：{e}", "warn")
            return None
        self.sync_journal()
        jw = getattr(self, "journal_win", None)
        if jw is not None and jw.winfo_exists():
            jw.fill()
        return entry

    def journal_step(self, rec, sid):
        from ..fab import journal_link as JL
        from ..yeep_core import journal as J
        step = E.find(rec, sid)
        if step is None:
            return None
        e = JL.step_entry(rec, step, self.owner(rec), self.author())
        prev = JL.find_step_entry(self.journal.all(), self.owner(rec), rec.get("label", ""), sid)
        if prev is not None:
            fields = {k: e[k] for k in ("time", "kind", "n", "aligns", "raw", "params", "note", "files")}
            if prev.get("time") and not step.get("date"):
                fields["time"] = prev["time"]                 # 沒填日期：保留第一次記的時間
            e = J.edit(prev, author=self.author(), **fields)
        return self.log_journal(e)

    def journal_delete(self, rec, sid):
        from ..fab import journal_link as JL
        from ..yeep_core import journal as J
        prev = JL.find_step_entry(self.journal.all(), self.owner(rec), rec.get("label", ""), sid)
        return self.log_journal(J.delete(prev, author=self.author())) if prev is not None else None

    def journal_writer(self):
        from ..fab import journal_link as JL
        return JL.writer(self.cfg, str(S.service_account_path(self.app.settings)))

    def sync_journal(self, done=None):
        """背景送出日誌（沒有設定寫入方式 → 留在這台電腦）。done(訊息)。"""
        if not self.can_sync():
            if done:
                done("還沒有設定試算表的寫入方式：日誌先存在這台電腦（⚙ 樣品設定 → 自動更新試算表）")
            return False
        from ..core import offline as OF
        if OF.forced():                                       # v0.63 離線模式：日誌留在這台電腦，關掉離線模式時送
            if done:
                done("離線模式：日誌先存在這台電腦，關掉離線模式時一起送")
            return False
        jr = self.journal

        def work():
            try:
                sent, total = jr.sync(self.journal_writer())
                msg = f"日誌：送出 {sent} 筆（試算表共 {total} 筆）" if sent else f"日誌：已同步（共 {total} 筆）"
                kind = "ok"
            except Exception as e:
                msg, kind = f"日誌：{len(jr.pending())} 筆還沒送出，下次再送", "warn"     # 狀態列要短（長了會換行、把頁面擠矮）
                detail = str(e)
                self.app.post(("call", lambda: self.app.log(f"研究日誌沒有送出：{detail}")))
            self.app.post(("call", lambda: self._journal_synced(msg, kind, done)))
        self.app.submit(work)
        return True

    def _journal_synced(self, msg, kind, done=None):
        if kind != "ok" or done is not None:
            self.app.status(msg, kind)
        jw = getattr(self, "journal_win", None)
        if jw is not None and jw.winfo_exists():
            jw.fill(msg)
        if done:
            done(msg)

    def open_journal(self):
        from .journal_window import JournalWindow
        jw = getattr(self, "journal_win", None)
        if jw is not None and jw.winfo_exists():
            jw.deiconify()
            jw.lift()
            return jw
        self.journal_win = JournalWindow(self)
        return self.journal_win

    # ---- RIE 時間建議用的蝕刻率
    def etch_rates(self, kind="rie"):
        from ..fab import etchrate as ER
        recs = [x.get("rec") or x.get("rec_preview") for x in (self.lib.samples if self.lib else [])]
        df = None
        try:
            from ..etching import store
            df = store.read_log(S.etching_csv(self.app.settings))
        except Exception:
            df = None
        return ER.rates_for([r for r in recs if r], df, kind)

    # ---- 試算表
    def can_sync(self):
        c = self.cfg
        if (c.get("sheet_script_url") or "").strip():
            return bool((c.get("sheet_token") or "").strip())
        sa = c.get("service_account") or str(S.service_account_path(self.app.settings))
        return bool(c.get("sheet")) and "docs.google.com" in c.get("sheet", "") and os.path.isfile(sa)

    def sheet_writer(self):
        from ..fab import sheet_sync as SS
        return SS.writer(self.cfg, str(S.service_account_path(self.app.settings)))

    def pending_sync(self):
        return [x for x in (self.lib.samples if self.lib else [])
                if (x.get("rec") or {}).get("sync", {}).get("state") in ("pending", "error", "conflict")]

    def conflict_sync(self):
        """v0.54：試算表那一列被別人手動改過、還沒決定要不要覆蓋的樣品。"""
        return [x for x in (self.lib.samples if self.lib else [])
                if (x.get("rec") or {}).get("sync", {}).get("state") == "conflict"]

    def _update_sync_btn(self):
        n = len(self.pending_sync())
        self.sync_btn.configure(text=f"☁ 試算表（{n}）" if n else "☁ 試算表")
        off = getattr(self.app, "offline", None)              # v0.63：右上角「☁ N 筆待送」跟著更新
        if off is not None:
            off.refresh()

    def sync_many(self, samples, done=None, force=False):
        """背景把幾個樣品寫進試算表（一次讀整張表，再一個一個寫）。
        v0.54：只寫自己的樣品；試算表被別人改過 → 先不覆蓋（狀態「衝突」），force = True 才用軟體的覆蓋。"""
        jobs = [(x, copy.deepcopy(x["rec"])) for x in samples if x.get("rec") is not None]
        if not jobs:
            return

        def work():
            with self._sync_lock:                              # 一次只寫一批（不然同時新增可能重複加一列）
                results, err = self._push_jobs(jobs, force)
            self.app.post(("call", lambda: self._synced(results, err, done)))
        self.app.submit(work)

    def _push_jobs(self, jobs, force=False):
        """在背景執行緒、_sync_lock 裡面跑。每個樣品最新的 sync_base 記在 self._sync_bases（寫完馬上更新），
        連續改好幾次時，後面那一次才會和前面剛寫進去的比對（不會拿到舊的、誤以為被別人改過）。"""
        from ..fab import sheet_sync as SS
        results, err = [], None
        owner = (self.cfg.get("user") or "").strip()
        bases = self.__dict__.setdefault("_sync_bases", {})
        try:
            sh = self.sheet_writer()
            values = sh.values()
            for s, rec in jobs:
                if s["key"] in bases:
                    rec["sync_base"] = bases[s["key"]]
                try:
                    act, row = SS.push(rec, sh, values, owner=owner, force=force)
                    bases[s["key"]] = rec.get("sync_base")
                    results.append((s, "ok", f"{act} {row}", rec.get("sync_base"), (rec.get("sync") or {}).get("seq")))
                    if act == "append" or getattr(sh, "_values_dirty", False):   # 加了列 / 插了欄 → 重新讀
                        values = sh.values()
                        sh._values_dirty = False
                except SS.NotMine as e:
                    results.append((s, "skip", str(e), None, (rec.get("sync") or {}).get("seq")))
                except SS.SyncConflict as e:
                    results.append((s, "conflict", str(e), [list(d) for d in e.diff], (rec.get("sync") or {}).get("seq")))
                except Exception as e:
                    results.append((s, "error", str(e), None, (rec.get("sync") or {}).get("seq")))
        except Exception as e:
            err = str(e)
            results = [(s, "error", err, None, (rec.get("sync") or {}).get("seq")) for s, rec in jobs]
        return results, err

    def _synced(self, results, err, done=None):
        ok = 0
        for s, state, info, extra, seq in results:
            rec = s.get("rec")
            if rec is None:
                continue
            base = extra if state == "ok" else None
            diff = extra if state == "conflict" else None
            if base is not None:
                rec["sync_base"] = base
            cur = (rec.get("sync") or {}).get("seq")
            if cur is not None and seq is not None and cur != seq and (rec.get("sync") or {}).get("state") == "pending":
                ok += state in ("ok", "skip")                   # 這期間又改過：新的那一次還在排隊，狀態留給它
                continue
            rec["sync"] = {"state": state, "time": time.strftime("%Y-%m-%d %H:%M"), "info": info}
            if diff:
                rec["sync"]["diff"] = diff
            try:
                R.save(rec, s["path"])
            except OSError:
                pass
            ok += state in ("ok", "skip")
        bad = [r for r in results if r[1] not in ("ok", "skip")]
        conf = [r for r in bad if r[1] == "conflict"]
        skip = [r for r in results if r[1] == "skip"]
        msg = f"試算表：已更新 {ok - len(skip)} 個樣品"
        if skip:
            msg += f"，{len(skip)} 個不是你的樣品沒寫"
        if conf:
            msg += f"，{len(conf)} 個在試算表被別人改過、沒有覆蓋（☁ 試算表 → 看差異）"
        if len(bad) > len(conf):
            msg += f"，{len(bad) - len(conf)} 個失敗：{err or [r for r in bad if r[1] != 'conflict'][-1][2]}"
        self.app.status(msg, "ok" if not bad else "warn")
        if bad:
            self.app.log("樣品試算表沒有寫入：\n" + "\n".join(f"{r[0]['label']}：{r[2]}" for r in bad))
        self._update_sync_btn()
        if self.sample:
            self._show_sample(self.sample, keep_step=True)
        if done:
            done(msg)

    def open_sync(self):
        return SE.SyncDialog(self)

    # ================================================================== v0.9：PPT
    def open_export(self):
        if not self.lib or not self.lib.samples:
            self.app.status("還沒有樣品", "warn")
            return None
        return SE.ExportDialog(self)

    def save_template(self, s, tpl):
        """PPT 模板存進紀錄檔（不會寫試算表）。"""
        rec = copy.deepcopy(self.lib.preview(s))
        rec["ppt"] = {k: tpl.get(k) for k in ("title", "subtitle", "reporter", "headline", "story", "results", "problems",
                                              "next", "include", "skip_steps", "step_notes", "big_photo")}
        try:
            R.save(rec, s["path"])
        except OSError as e:
            self.app.status(f"模板存不進紀錄檔：{e}", "error")
            return False
        s["rec"] = rec
        s.pop("rec_preview", None)
        return True

    def _ppt_items(self, samples):
        return [{"rec": copy.deepcopy(self.lib.preview(x)), "dir": x.get("dir") or ""} for x in samples]

    def export_ppt(self, samples, path, lang="zh", sections=None, done=None, fmt="pptx", theme="ppt", extra_decks=()):
        """匯出 PPT（fmt = "pptx"）或網頁簡報（fmt = "html"，theme = 風格）；背景做，做完呼叫 done(path, n, err)。
        v0.35：extra_decks = 整批存圖做的網頁簡報（只有網頁簡報會接在後面）。"""
        from ..fab import report_ppt as RP
        from ..fab import visual as V
        items = self._ppt_items(samples)

        def work():
            err, n = None, 0
            try:
                for it in items:
                    it["outlines"] = V.find_outlines(it["dir"]) if it["dir"] else []
                _, n = RP.export(items, path, lang, sections, fmt=fmt, theme=theme)
                if fmt == "html":
                    import time as _t
                    from ..fab.html_deck import merge_decks
                    for i, d in enumerate(extra_decks or ()):
                        _, k = merge_decks(path, d, path, tag=f"{_t.strftime('%H%M%S')}{i}")
                        n += k
            except Exception as e:
                import traceback
                self.app.log(traceback.format_exc())
                err = str(e)
            self.app.post(("call", lambda: self._exported(path, n, err, done, fmt, theme)))
        self.app.submit(work)

    def _exported(self, path, n, err, done=None, fmt="pptx", theme="ppt"):
        what = "網頁簡報" if fmt == "html" else "PPT"
        if err:
            self.app.status(f"匯出{what}失敗：{err}", "error")
        elif fmt == "html":
            from ..fab import html_deck as HD
            self.app.status(f"已做好網頁簡報（{HD.THEMES[theme]['name']}，{n} 頁）：{path}"
                            "　← → 翻頁、F 全螢幕、E 編輯（拖曳、改字、加圖、加頁，Ctrl+S 存檔）", "ok", open_path=path)
            self.app.open_in_browser(path)
            self.clear_previews()                      # 整份做好了，風格預覽就不用留
        else:
            self.app.status(f"已匯出 PPT（{n} 頁）：{path}", "ok", open_path=path)
        if done:
            done(path, n, err)

    def previews_dir(self):
        return os.path.join(str(S.data_dir()), "slide_previews")

    def preview_styles(self, samples, choices, lang="zh", sections=None, done=None):
        """網頁簡報的風格預覽：這份簡報的封面和第二頁，用 choices = [(代號, 風格)] 各做一份 → 用瀏覽器打開。"""
        from ..fab import report_ppt as RP
        from ..fab import visual as V
        items = self._ppt_items(samples)
        out = os.path.join(self.previews_dir(), "風格預覽.html")

        def work():
            err = None
            try:
                os.makedirs(os.path.dirname(out), exist_ok=True)
                for it in items[:1]:
                    it["outlines"] = V.find_outlines(it["dir"]) if it["dir"] else []
                RP.preview_styles(items[:1], out, choices, lang, sections)
            except Exception as e:
                import traceback
                self.app.log(traceback.format_exc())
                err = str(e)
            self.app.post(("call", lambda: self._previewed(out, err, done)))
        self.app.submit(work)

    def _previewed(self, path, err, done=None):
        if err:
            self.app.status(f"風格預覽做不出來：{err}", "error")
        else:
            self.app.open_in_browser(path)
            self.app.status("已用瀏覽器打開風格預覽：選好後回到匯出視窗選 A / B / C 或「目前的 PPT 樣式」", "ok",
                            open_path=path)
        if done:
            done(path, err)

    def clear_previews(self):
        import shutil
        shutil.rmtree(self.previews_dir(), ignore_errors=True)


class SampleSettings(_Dialog):
    """⚙ 樣品設定：使用者、根目錄、紀錄檔名稱、資料夾命名規則、試算表。
    v0.119：一組一組排（gui/form.py），欄位跟著視窗變寬。以前視窗打開只有 420 點寬，右邊的「選…」和說明都在外面、捲不到。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        from .dialog_head import DialogHead
        from .form import Form
        self.page = page
        self.title("樣品設定")
        self.configure(bg=T.CARD, padx=16, pady=14)
        self.transient(page.app.root)
        fit_window(self, T.px(680), T.px(620), T.px(460), T.px(320))
        DialogHead(self, "⚙ 樣品設定", KEY, sub="你的樣品放在哪裡、要不要寫進試算表").pack(fill="x", pady=(0, T.px(10)))
        bf = tk.Frame(self, bg=T.CARD)                           # 按鈕固定在下面；內容多的時候上面可以捲動
        bf.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bf, text="取消", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="儲存", style=f"{KEY}.Accent.TButton", command=self.save).pack(side="right", padx=(0, 6))
        self.msg = fit_label(tk.Label(bf, text="", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"))
        self.msg.pack(side="left", fill="x", expand=True, padx=(0, T.px(8)))
        self.sf = ScrollFrame(self)
        self.sf.pack(fill="both", expand=True)
        c = sample_settings(page.app.settings)
        self.vars = {k: tk.StringVar(value=str(c.get(k, ""))) for k in ("user", "root", "record_name", "sheet",
                                                                        "service_account", "sheet_script_url",
                                                                        "sheet_token", "klayout_path", "autocad_path")}
        self._user0 = self.vars["user"].get().strip()
        if not self._user0:                                      # v0.52：還沒填過 → 用共用的 identity.json 的名字
            try:                                                 # （已經填過的不換：樣品是照使用者名稱分開記的）
                nm = S.user_name(page.app.settings)
                if nm:
                    self.vars["user"].set(nm)
            except Exception:                                    # noqa: BLE001
                pass
        self.cad = tk.StringVar(value="AutoCAD" if c.get("cad_default") == "autocad" else "KLayout")
        self.sync = tk.BooleanVar(value=bool(c.get("sheet_sync")))
        rule = c.get("folder_rule") or F.DEFAULT_RULE
        preset = next((n for n, r in F.RULE_PRESETS if r == rule), "自訂（正規表示式）")
        self.rule_choice = tk.StringVar(value=preset)
        self.rule_var = tk.StringVar(value=rule)
        f = Form(self.sf.body, KEY)

        def pick(key):
            if key == "root":
                return FH.attach(ttk.Button(f.box, text="選…", style=f"{KEY}.Small.TButton", command=self._pick_root), "samples_root", folder=True)
            return FH.attach(ttk.Button(f.box, text="選…", style=f"{KEY}.Small.TButton", command=lambda: self._pick_file(key)), self.FILE_KEYS[key])

        def entry(label, key, hint, choose=False):
            f.entry(label, self.vars[key], hint, pick(key) if choose else None)
        f.group("⇱ 樣品放在哪裡")
        entry("使用者名稱", "user", "每個人的樣品分開記；編號只要在同一個人底下不重複就好")
        entry("樣品根目錄", "root", "例如 …\\SynologyDrive\\00 Users\\你的名字\\00 Samples（底下可以有專案資料夾）", True)
        cb = f.add(ttk.Combobox(f.box, textvariable=self.rule_choice, state="readonly", width=40, values=[n for n, _ in F.RULE_PRESETS] + ["自訂（正規表示式）"]),
                   "資料夾命名規則")
        cb.bind("<<ComboboxSelected>>", lambda e: self._preset())
        f.entry("", self.rule_var, "自訂：第一組 = 編號、第二組 = 名稱（或用 (?P<no>…)、(?P<name>…)）")
        entry("紀錄檔名稱", "record_name", "{folder} = 樣品資料夾名稱，例如「{folder}.json」「{folder}_製程.json」")
        f.group("☁ 樣品試算表", "選用：不用也可以，紀錄都在樣品資料夾裡")
        entry("試算表", "sheet", "Google Sheet 網址，或下載的 .xlsx / .csv 檔", True)
        f.check("自動更新試算表", self.sync, "新增 / 修改步驟、狀態、結果時寫進試算表", style=f"{KEY}.TCheckbutton")
        entry("Apps Script 網址", "sheet_script_url", "裝在「樣品試算表」裡的 Apps Script（…/exec）；和蝕刻紀錄的是不同一份")
        entry("通行碼", "sheet_token", "Apps Script 執行 setupToken 後顯示的通行碼（只存在這台電腦）")
        f.add(ttk.Button(f.box, text="☰ 複製 Apps Script 程式碼", style=f"{KEY}.Small.TButton", command=self._copy_script))
        entry("服務帳號金鑰", "service_account", "另一種寫入方式；空白 = 和蝕刻紀錄共用（secrets\\service_account.json）", True)
        f.group("⬚ 用哪個程式開 DXF / GDS")
        f.add(ttk.Combobox(f.box, textvariable=self.cad, values=["KLayout", "AutoCAD"], state="readonly", width=12), "預設用",
              "另一個程式的按鈕也會一直在旁邊；DWG 一律用 AutoCAD")
        entry("KLayout 位置", "klayout_path", "空白 = 自動找（Windows：…\\KLayout\\klayout_app.exe）", True)
        entry("AutoCAD 位置", "autocad_path", "空白 = 自動找（C:\\Program Files\\Autodesk\\AutoCAD 20xx\\acad.exe）", True)
        self.bind("<Escape>", lambda e: self.destroy())

    def _copy_script(self):
        from ..etching import gsync
        self.clipboard_clear()
        self.clipboard_append(gsync.script_code())
        self.msg.configure(text="已複製。打開樣品試算表 → 擴充功能 → Apps Script → 貼上 → 執行 setupToken → 部署成網頁應用程式"
                                "（步驟和蝕刻紀錄一樣，見「Google Sheet 團隊設定.md」）", fg=T.SUCCESS)

    def _preset(self):
        r = dict(F.RULE_PRESETS).get(self.rule_choice.get())
        if r:
            self.rule_var.set(r)

    def _pick_root(self):
        d = FH.ask_dir("samples_root", self, "選樣品根目錄", inside=False, initialdir=self.vars["root"].get() or None)
        if d:
            self.vars["root"].set(os.path.normpath(d))

    # 設定欄位 → 可以讀什麼（filehints）
    FILE_KEYS = {"sheet": "samples_sheet", "service_account": "service_account", "klayout_path": "klayout",
                 "autocad_path": "autocad"}

    def _pick_file(self, key):
        p = FH.ask_open(self.FILE_KEYS.get(key, "folder"), self, "選檔案", multiple=False)
        if p:
            self.vars[key].set(os.path.normpath(p))

    def save(self):
        import re
        try:
            re.compile(self.rule_var.get() or F.DEFAULT_RULE)
        except re.error as e:
            messagebox.showerror("樣品設定", f"命名規則不是有效的正規表示式：{e}", parent=self)
            return
        name = self.vars["record_name"].get().strip() or R.DEFAULT_RECORD_NAME
        if "{folder}" not in name and "{label}" not in name:
            if not messagebox.askyesno("樣品設定", "紀錄檔名稱沒有 {folder}：每個樣品的紀錄檔會同名（仍然各自放在自己的資料夾）。"
                                                    "要繼續嗎？", parent=self):
                return
        nm_ = self.vars["user"].get().strip()
        if nm_ and (nm_ != self._user0 or not S.identity_exists()):
            try:                                                 # v0.52：寫回共用的 identity.json（其他軟體也讀這個）
                S.set_user_name(nm_)                             # 還沒有 → 建立；名字改了 → 跟著改
            except OSError as e:
                self.page.app.status(f"名字沒有存進 identity.json：{e}", "warn")
        self.page.save_cfg(**{k: v.get().strip() for k, v in self.vars.items()}, folder_rule=self.rule_var.get().strip(),
                           record_name=name, sheet_sync=bool(self.sync.get()),
                           cad_default="autocad" if self.cad.get() == "AutoCAD" else "klayout")
        self.destroy()


class ImportDialog(_Dialog):
    """⇓ 從試算表匯入：讀試算表 → 預覽（會建立幾個紀錄檔、幾個待確認）→ 建立紀錄檔。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.page = page
        self.rows = None
        self.title("從試算表匯入")
        self.configure(bg=T.CARD, padx=16, pady=14)
        self.transient(page.app.root)
        c = sample_settings(page.app.settings)
        from .dialog_head import DialogHead
        DialogHead(self, "⇓ 從試算表匯入", KEY).pack(fill="x", pady=(0, T.px(6)))
        tk.Label(self, bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left", wraplength=T.px(560),
                 text="讀試算表的製程紀錄，和樣品資料夾合併，替每個樣品建立一個紀錄檔（資料夾裡的照片、試算表本身都不會被修改；"
                      "已經有紀錄檔的樣品不會動）。").pack(fill="x", pady=(2, 8))
        r = tk.Frame(self, bg=T.CARD)
        r.pack(fill="x")
        self.src = tk.StringVar(value=c.get("sheet", ""))
        ttk.Entry(r, textvariable=self.src, width=60).pack(side="left", fill="x", expand=True)
        FH.attach(ttk.Button(r, text="選檔案", style=f"{KEY}.Small.TButton", command=self._pick),
                  "samples_sheet").pack(side="left", padx=(4, 0))
        ttk.Button(r, text="讀取", style=f"{KEY}.Accent.TButton", command=self.read).pack(side="left", padx=(4, 0))
        tk.Label(self, bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left", wraplength=T.px(560),
                 text=("Google Sheet：貼網址。試算表要共用給服務帳號（和蝕刻紀錄同一個金鑰），或「知道連結的人可以檢視」。"
                       "也可以在 Google Sheet 選「檔案 → 下載 → .xlsx」，再按「選檔案」。").replace(" ", "\u00a0")).pack(
            fill="x", pady=(4, 0))
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        self.go = ttk.Button(bf, text="建立紀錄檔", style=f"{KEY}.Accent.TButton", command=self.create)
        self.go.pack(side="right", padx=(0, 6))
        self.go.state(["disabled"])
        # v0.119：預覽的框一開始就這麼大（以前是細細一條灰的、下面空一塊，讀完才長出來）
        self.info = tk.Label(self, text="按「讀取」：先列出會建立什麼、哪些不會動，看過再按「建立紀錄檔」才會寫。", bg=T.SUBTLE, fg=T.MUTED, font=T.font(10), anchor="nw", justify="left",
                             wraplength=T.px(540), padx=12, pady=10, height=8)
        self.info.pack(fill="both", expand=True, pady=(10, 0))
        fit_to_content(self)

    def _pick(self):
        p = FH.ask_open("samples_sheet", self, "選試算表", multiple=False)
        if p:
            self.src.set(os.path.normpath(p))

    def read(self):
        src = self.src.get().strip()
        self.info.configure(text="讀取中…", fg=T.TEXT)

        def work():                                     # 讀試算表、掃描資料夾、產生預覽都在背景（雲端硬碟可能要幾秒）
            lib = text = None
            try:
                rows = self.page.fetch_sheet(src)
                lib = self.page.apply_sheet(rows, src)
                text = self.preview_text(lib)
                err = None
            except Exception as e:
                err = str(e)
            self.page.app.post(("call", lambda: self._read_done(src, lib, text, err)))
        self.page.app.submit(work)

    def _read_done(self, src, lib, text, err):
        if not self.winfo_exists():
            return
        if err:
            self.info.configure(text=err, fg=T.ERROR)
            return
        self.page.save_cfg(rescan=False, sheet=src)
        self.page.use_lib(lib)
        self.info.configure(text=text, fg=T.TEXT)
        self.go.state(["!disabled"])

    @staticmethod
    def preview_text(lib):
        new_dir = [s for s in lib.samples if s.get("rec") is None and s["has_folder"]]
        new_loc = [s for s in lib.samples if s.get("rec") is None and not s["has_folder"]]
        kept = [s for s in lib.samples if s.get("rec") is not None]
        n_rv = sum(len(R.open_reviews(lib.preview(s))) for s in lib.samples)
        only_dir = [s for s in lib.samples if s["has_folder"] and not s.get("sheet")]
        return (f"試算表 {len(lib.sheet_rows)} 個樣品；找到 {sum(1 for s in lib.samples if s['has_folder'])} 個樣品資料夾。\n\n"
                f"會建立：資料夾裡 {len(new_dir)} 個紀錄檔、這台電腦 {len(new_loc)} 個（試算表有、找不到資料夾）\n"
                f"不會動：{len(kept)} 個已經有紀錄檔\n"
                f"只有資料夾、試算表沒有：{len(only_dir)} 個\n"
                f"對不起來、需要確認：{n_rv} 項（建立後在「⚠ 待確認」逐一看）")

    def create(self):
        lib = self.page.lib
        if lib is None:
            return
        self.go.state(["disabled"])
        self.info.configure(text="建立紀錄檔中…", fg=T.TEXT)

        def work():
            res = lib.import_all()
            self.page.app.post(("call", lambda: self._created(*res)))
        self.page.app.submit(work)

    def _created(self, made, kept, failed):
        msg = f"已建立 {len(made)} 個紀錄檔，{len(kept)} 個原本就有（沒有動）。"
        if failed:
            msg += "\n\n建立失敗：\n" + "\n".join(failed[:10])
        if self.winfo_exists():
            self.info.configure(text=msg, fg=T.ERROR if failed else T.SUCCESS)
        self.page.refresh_list()
        self.page._update_review_btn()
        if self.page.sample:
            self.page._show_sample(self.page.sample)
        self.page.app.status(f"匯入完成：建立 {len(made)} 個紀錄檔", "ok" if not failed else "warn")


def review_parts(msg):
    """一則待確認 → (哪一種, 細節)：同一種的放在一起看。"""
    m = str(msg or "")
    if "種類是推測的" in m:
        return "種類是推測的（試算表沒有對應的步驟）", m.split("）在試算表")[0] + "）" if "）在試算表" in m else m
    if m.startswith("試算表有、資料夾裡找不到"):
        return "試算表有，資料夾裡找不到", m.split("：", 1)[-1].split("（可能")[0]
    return "其他", m


class ReviewDialog(_Dialog):
    """⚠ 待確認：所有樣品對不起來的地方。雙擊跳到那個樣品 / 步驟；「已確認」寫進紀錄檔。
    v0.119：同一種的放在一起（以前十幾列一樣的字）；選那一種的標題 = 選裡面全部，一次確認。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        from .dialog_head import DialogHead
        from .form import button_row
        self.page = page
        self.title("待確認")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(page.app.root)
        fit_window(self, T.px(860), T.px(560), T.px(520), T.px(320))
        self.head = DialogHead(self, "⚠ 待確認", KEY, sub="")
        self.head.pack(fill="x", pady=(0, T.px(8)))
        br, self.b_ok, _t = button_row(self, self.destroy, ("✓ 已確認", self.resolve), [("跳到樣品", self.jump), ("✎ 修改這一步", self.edit)], prefix=f"{KEY}.")
        br.pack(side="bottom", fill="x", pady=(10, 0))
        fit_label(tk.Label(self, text="沒問題就按「已確認」（選一種的標題 = 裡面全部）；種類推錯、參數要補 → 「✎ 修改這一步」，改完自動算已確認。雙擊一列跳到那個樣品。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        f = self._box = tk.Frame(self, bg=T.CARD)
        f.pack(fill="both", expand=True, pady=(8, 0))
        self.tree = ttk.Treeview(f, columns=("msg",), show="tree headings", style=f"{KEY}.Treeview")
        self.tree.heading("#0", text="樣品", anchor="w")
        self.tree.heading("msg", text="需要確認的地方", anchor="w")
        self.tree.column("#0", width=T.px(170), stretch=False)
        self.tree.column("msg", width=T.px(560))
        self.tree.tag_configure("kind", font=T.font(10, "bold"), foreground=T.accent(KEY)["text"])
        sb = ttk.Scrollbar(f, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=auto_scroll(sb, lambda: sb.pack(side="right", fill="y", before=self.tree)))
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-Button-1>", lambda e: self.jump())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._count(), add="+")
        self._empty = None
        self.fill()

    def picked(self):
        """選到的 → [iid]（選了一種的標題 = 裡面全部）。"""
        out = []
        for iid in self.tree.selection():
            out += [i for i in ([iid] if iid in self.items else self.tree.get_children(iid)) if i not in out]
        return out

    def _count(self):
        n = len(self.picked())
        self.b_ok.configure(text=f"✓ 已確認（{n}）" if n > 1 else "✓ 已確認")
        self.b_ok.state(["!disabled"] if n else ["disabled"])

    def edit(self):
        """跳到那個樣品並打開那一步的編輯（改完自動算已確認）。"""
        sel = self.picked()
        if not sel:
            return None
        s, r = self.items[sel[0]]
        if not r.get("step"):
            return None
        self.jump()
        rec = self.page.record(s)
        step = E.find(rec, r["step"])
        return self.page.open_step_editor(s, rec, step) if step else None

    def fill(self):
        from . import stepart as SA
        self.items = {}
        self.tree.delete(*self.tree.get_children())
        kinds = {}
        for s, r in self.page.lib.reviews():
            kinds.setdefault(review_parts(r["msg"])[0], []).append((s, r))
        i, side = 0, T.px(22)
        for k, (kind, rows) in enumerate(sorted(kinds.items(), key=lambda x: (x[0] == "其他", -len(x[1])))):
            g = self.tree.insert("", "end", iid=f"k{k}", text=f"{len(rows)} 個", values=(kind,), open=True, tags=("kind",))
            for s, r in rows:
                iid = f"r{i}"
                i += 1
                self.items[iid] = (s, r)
                st = next((x for x in (s.get("rec") or s.get("rec_preview") or {}).get("steps", []) if x.get("id") == r.get("step")), None)
                self.tree.insert(g, "end", iid=iid, text=" " + s["label"], image=SA.node(self.tree, st["kind"], side, side, True, True) if st else "",
                                 values=(review_parts(r["msg"])[1],))
        n = len(self.items)
        self.head.configure(sub=f"{n} 個地方，{len({s['key'] for s, _r in self.items.values()})} 顆樣品" if n else "都確認過了")
        if self._empty is not None:
            self._empty.destroy()
            self._empty = None
        if not n:
            from .form import EmptyNote
            self._empty = EmptyNote(self._box, "check", "沒有待確認的地方", "資料夾和試算表都對得起來。", KEY)
            self._empty.place(relx=0.5, rely=0.45, anchor="center")
        self._count()

    def jump(self):
        sel = self.picked()
        if not sel:
            return
        s, r = self.items[sel[0]]
        p = self.page
        p.filter_var.set("")
        p.state_var.set(STATE_FILTERS[0][0])
        p.refresh_list(select=s["key"])
        p.app.segment.select(KEY)
        if r.get("step"):
            p.select_step(r["step"])

    def resolve(self):
        pk = [self.items[i] for i in self.picked()]
        if not pk or (len(pk) > 1 and not messagebox.askyesno("待確認", f"這 {len(pk)} 個都算已確認？（寫進 {len({s['key'] for s, _r in pk})} 顆樣品的紀錄檔）", parent=self)):
            return
        self.page.resolve_many([(s, r["id"]) for s, r in pk])
        self.fill()
