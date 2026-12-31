"""一台機台的整頁（左：功能清單；中：資料 + 參數；右：圖）。

每台機台各有一頁，第一次開啟時建立，之後切換只是把頁面換上來（不重建、不重畫），所以不會卡頓。
讀檔與計算都在背景執行；畫圖在主執行緒（matplotlib 的限制），用 draw_idle 合併重畫。
"""
from __future__ import annotations

import contextlib
import os
import time
import tkinter as tk
import traceback
from tkinter import filedialog, ttk

from ..core.registry import Item
from ..core.plotstyle import PLOT_CYCLE
from . import filehints as FH
from . import theme as T
from .canvas_rows import menu_xy
# FigurePanel（matplotlib，約 0.3 秒）用到才 import（v0.75.0）：只開樣品頁時不用等它
from .params_panel import ParamPanel
from .stepbuild import StepBuild
from .widgets import set_if_changed, fit_label, FeatureList, Paned, ScrollFrame, tknum

# 這幾頁的按鈕列窄的時候只換行、不縮成圖示（Etching：和蝕刻紀錄的自動換行文字互相牽動，Mac 小螢幕切到這頁會卡住）
NO_COMPACT = {"Etching"}
LIVE_MS = 4000             # 量測中即時看：多久看一次選的檔案有沒有變長


WAIT_MS = 250                # 這麼久還沒算完才畫骨架（很快就好的不要閃一下）


class Cancelled(Exception):
    """背景計算已經過時（選取或參數又改了），停止。"""


def _data_sig(items):
    """現在畫的是哪些資料（檔案路徑；蝕刻紀錄 = 幾筆）：換了資料，「畫不出來」的記號就不算數了。"""
    out = []
    for it in items or ():
        d = getattr(it, "data", None)
        n = len(d.df) if getattr(d, "df", None) is not None else 0
        out.append((str(getattr(it, "path", "")), n))
    return tuple(out)


def blank_reason(text, warnings=(), limit=120):
    """畫不出圖時要寫在圖上的原因：文字結果裡最後一段有內容的話（通常是「怎麼辦」），沒有就用第一個警告。最多 limit 個字。"""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    plain = [ln.lstrip("✗ ") for ln in lines if not ln.startswith("⚠")]
    why = (plain[-1] if plain else (lines[0].lstrip("⚠ ") if lines else "")) or next((str(w) for w in warnings or () if str(w).strip()), "")
    return why if len(why) <= limit else why[:limit - 1] + "…"


class Page(StepBuild):
    def __init__(self, app, inst, analyses, steps=False):
        self.app = app
        self.inst = inst
        self.key = inst.key
        self.analyses = analyses
        self.st = app.state.setdefault("pages", {}).setdefault(inst.key, {})
        self.st.setdefault("params", {})
        names = [a.name for a in analyses]
        self.current = analyses[names.index(self.st["analysis"])] if self.st.get("analysis") in names else \
            (analyses[0] if analyses else None)
        self.param_panels = {}
        self.gen = 0
        self._plot_job = None
        self._columns = ()
        self.last = None
        self.busy = None
        self._start = None                    # 沒有資料時的「開始」卡片
        self._live_job = None
        self._live_sig = None
        self._live_busy = False
        self.start_build(self._build(), steps)

    # ================================================================== 版面
    def _build(self):
        """產生器：每建好一欄（或一段）就 yield（v0.103，見 stepbuild.py）。"""
        app, key = self.app, self.key
        a = T.accent(key)
        # ---- 左：功能清單
        self.left = tk.Frame(app.left_host, bg=T.CARD)
        tk.Label(self.left, text="分析功能", bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"), anchor="w").pack(fill="x")
        tk.Label(self.left, text=self.inst.sub, bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w").pack(fill="x")
        sf = ScrollFrame(self.left)
        sf.pack(fill="both", expand=True, pady=(4, 0))
        self.features = FeatureList(sf.body, key, self.select_analysis)
        self.features.pack(fill="both", expand=True)
        self.features.set_items(self.analyses, self.current.name if self.current else None)
        if not self.analyses:
            tk.Label(sf.body, text="這台機台還沒有分析功能", bg=T.CARD, fg=T.MUTED).pack(pady=20)

        yield
        # ---- 中：資料 + 參數
        self.mid = tk.Frame(app.mid_host, bg=T.CARD)
        vp = Paned(self.mid, orient="vertical", bg=T.CARD, name=f"{key}.mid")
        vp.pack(fill="both", expand=True)
        self.vpaned = vp
        top = tk.Frame(vp, bg=T.CARD)
        bottom = tk.Frame(vp, bg=T.CARD)
        vp.add_pane(top, stretch=True, minsize=T.px(160))
        vp.add_pane(bottom, stretch=False, size=T.px(330), minsize=T.px(170))
        if self.inst.source == "records":
            from .records_panel import RecordsPanel
            self.data = RecordsPanel(top, self)
        else:
            from .files_panel import FilePanel
            self.data = FilePanel(top, self)
        self.data.pack(fill="both", expand=True)
        # 視窗矮的時候：上面的資料區至少要放得下按鈕列、篩選列（下面的參數區往下縮，參數本來就可以捲動）
        vp.keep_first_fitting(self.data, flex_min=T.px(60), second_min=T.px(170))
        vp.bind("<Configure>", lambda e: self._fit_split_soon() if e.widget is vp else None, add="+")

        yield
        from .canvas_bars import SectionHead                 # v0.99：標題、圖示、三個按鈕畫在一張畫布上（6 個元件 → 1 個）
        ph = self.p_head = SectionHead(bottom, "參數", "", a["main"])
        ph.pack(fill="x", pady=(8, 0))
        self.tpl_btn = ph.add(ttk.Button(ph, text="★ 範本", style=f"{key}.Small.TButton", command=self.template_menu))
        self.tpl_btn._tip_text = "分析範本：把這個分析＋參數存起來，下次一鍵套用（整批跑也用得到）"
        ub = self.undo_btn = ph.add(ttk.Button(ph, text="↶", width=3, style=f"{key}.Small.TButton", command=self.undo))
        ub._tip_text = "復原上一次改的參數（Ctrl+Z；Ctrl+Y 重做）"
        ph.add(ttk.Button(ph, text="恢復預設", style=f"{key}.Small.TButton", command=self.reset_params))
        self.p_help = tk.Label(bottom, text="", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left",
                               wraplength=T.px(420))
        self.p_help.pack(fill="x", pady=(2, 4))
        from .canvas_bars import ActionFlow
        bf = ActionFlow(bottom, key, bg=T.CARD)                    # v0.122：畫在一張畫布上（5～7 個元件 → 1 個）；窄的時候自動換行
        bf.pack(side="bottom", fill="x", pady=(6, 0), before=ph)  # 排在最前面：視窗矮時先縮說明，按鈕不會被切掉
        self._p_ph, self._p_bf, self._p_bottom = ph, bf, bottom
        # v0.41：照功能分組（畫圖｜結果｜重做），每組前面一個小標題
        bf.add(ttk.Button(bf, text="▶ 繪圖", style=f"{key}.Accent.TButton", command=self.plot))
        # v0.64：「結果」（存圖、匯出結果、寫到樣品）和「重做」（重現、整批）各收成一個選單按鈕（原本小標題 + 按鈕 = 6–7 個元件，
        # 切到 PPMS / SQUID / Etching / Raman 都要重畫）。按鈕本身還在（不排出來的 grp_holder）：功能搜尋、導覽、快捷鍵
        # （Ctrl+S 存圖、Ctrl+E 匯出結果）照樣找得到、按得到；要指它時閃那個選單按鈕
        self.grp_holder = tk.Frame(bf, bg=T.CARD)
        self.res_menu_btn = bf.add(ttk.Button(bf, text="⇩ 結果 ▾", style=f"{key}.Ghost.TButton",
                                              command=lambda: self.group_menu("res")),
                                   compact=None if key in NO_COMPACT else "⇩ ▾")
        self.quick_save = bf.add(ttk.Button(bf, text="⇩ 存圖", style=f"{key}.Ghost.TButton", command=self.save_figure))
        self.quick_save._tip_text = "把現在這張圖存成圖檔（可以先改標題、大小），貼進簡報或報告（Ctrl+S）"
        bf.set_visible(self.quick_save, False)                     # v0.105 簡單模式才有：直接看得到「存圖」，不用先打開選單
        self.redo_menu_btn = bf.add(ttk.Button(bf, text="↻ 重做 ▾", style=f"{key}.Ghost.TButton",
                                               command=lambda: self.group_menu("redo")),
                                    compact=None if key in NO_COMPACT else "↻ ▾")
        gh = self.grp_holder

        def hid(b, proxy):
            b._flash_proxy = proxy
            return b
        self.save_btn = hid(ttk.Button(gh, text="存圖", style=f"{key}.Ghost.TButton", command=self.save_figure),
                            self.res_menu_btn)
        self.res_btns = [self.save_btn,
                         hid(ttk.Button(gh, text="匯出結果", style=f"{key}.Ghost.TButton", command=self.export),
                             self.res_menu_btn),
                         hid(ttk.Button(gh, text="▣ 圖卡…", style=f"{key}.Ghost.TButton", command=self.share_card), self.res_menu_btn)]
        if key in ("PPMS", "SQUID"):
            self.res_btns.append(hid(ttk.Button(gh, text="⊤ 寫到樣品", style=f"{key}.Ghost.TButton",
                                                command=self.write_to_sample), self.res_menu_btn))
        self.repro_btn = hid(FH.attach(ttk.Button(gh, text="↻ 重現…", style=f"{key}.Ghost.TButton",
                                                  command=self.reproduce), "result_json"), self.redo_menu_btn)
        self.redo_btns = [self.repro_btn]
        if self.inst.source == "files":
            bt = self.batch_btn = hid(ttk.Button(gh, text="▥ 整批…", style=f"{key}.Ghost.TButton",
                                                 command=self.open_batch), self.redo_menu_btn)
            bt._tip_text = "同一個分析＋參數套到資料夾裡每個檔案，結果接成一張摘要表（每個檔案一列）"
            self.redo_btns.append(bt)
        self.live_var = tk.BooleanVar(value=bool(self.st.get("live", False)))
        if key in ("PPMS", "SQUID"):
            self.live_chk = bf.add(ttk.Checkbutton(bf, text="即時更新", variable=self.live_var,
                                                   style=f"{key}.TCheckbutton", command=self.toggle_live), side="right", var=self.live_var)
            self.live_chk._tip_label = "≈ 即時更新"
        self.auto_var = tk.BooleanVar(value=self.st.get("auto", True))
        bf.add(ttk.Checkbutton(bf, text="自動重畫", variable=self.auto_var, style=f"{key}.TCheckbutton",
                               command=lambda: self.remember(auto=bool(self.auto_var.get()))), side="right", var=self.auto_var)
        if key == "Raman":
            # v0.64：光譜工具的 4 個按鈕收進「✎ 光譜工具 ▾」一個按鈕（原本小標題 + 4 個按鈕 = 5 個元件，切到 Raman 都要重畫）。
            # 按鈕本身還在（不排出來的 spec_holder 裡）：功能搜尋、導覽、快捷鍵照樣找得到、按得到；要指它時閃「光譜工具 ▾」
            self.spec_btn = bf.add(ttk.Button(bf, text="✎ 光譜工具 ▾", style=f"{key}.Ghost.TButton",
                                              command=self.spec_menu), compact="✎ ▾")
            self.spec_holder = tk.Frame(bf, bg=T.CARD)
            self.spec_btns = []
            for text, cmd in (("✎ 編修光譜（橡皮擦 / 手動背景）", self.open_raman_editor), ("＃ 峰標註", self.open_peak_labels),
                              ("▥ 材料資料庫", self.open_material_db), ("⟷ 厚度校正", self.open_thickness_cal)):
                b = ttk.Button(self.spec_holder, text=text, style=f"{key}.Ghost.TButton", command=cmd)
                b._flash_proxy = self.spec_btn
                self.spec_btns.append(b)
        self.p_scroll = ScrollFrame(bottom)
        self.p_scroll.pack(fill="both", expand=True)
        self.p_host = self.p_scroll.body
        self.p_host.columnconfigure(0, weight=1)
        self.flow = None
        if key == "Raman":                                       # v0.25：處理流程（看得到的一串步驟，可以存檔分享）
            from .flow_strip import FlowStrip                    # 放在參數的捲動區裡：小視窗時跟著參數一起捲，不會被切掉
            self.flow = FlowStrip(self.p_host, self)
            self.flow.grid(row=0, column=0, sticky="ew", pady=(0, 4))

        yield
        # ---- 右：圖
        from .figure_panel import FigurePanel
        self.right = FigurePanel(app.right_host, key, app.view, app.on_view_change)
        self.right.is_active = lambda: self.app.current is self    # 被蓋住的頁面：視窗大小改變時先不重新排版
        self.right.toolbar.copy_cb = self.copy_figure               # v0.111：圖上面的 ⧉、⤢
        self.right.toolbar.focus_cb = self.app.toggle_focus
        self.right.toolbar.set_focus(getattr(self.app, "focus_on", False))
        if getattr(app, "ui_simple", None) and app.ui_simple():       # v0.68.0 簡單模式
            self.apply_ui_mode(True)
        self.right.on_view_change_light = self.app.save_state_soon
        tools = self.right.tools
        tools.get_ov = lambda: self.st.setdefault("fig", {}).setdefault(self._ov_key(), {})
        tools.save = self._fig_saved                          # 圖的改動（拖曳、隱藏、軸標籤…）：存檔，也可以 Ctrl+Z 復原
        tools.status = self.app.status
        self.right.redraw_request = self.redraw
        self.right.method_cb = self.copy_method
        self.right.status_cb = lambda t, kind: self.app.status(t, kind)
        tools.title_raw = lambda: self.title_effective(raw=True)[0]
        tools.title_hidden = lambda: bool(self._ov().get("hide_title"))
        self.right.raw_cb = self.toggle_raw
        self.right.title_cb = self.toggle_title
        self.right.toolbar.save_cb = self.save_figure          # 工具列的 ⇩ 也走同一個存圖（可以選哪一張）
        tools.title_ctx = self.title_context
        self.right.title_api = self
        self.post_draw = []                   # 畫完、套樣式之前的額外步驟（例如 Raman 的峰標註）
        if key == "Raman":
            self.post_draw.append(self._draw_peak_labels)
            self.post_draw.append(self._map_roi_hook)
        self._wrap_job = None
        self._view_now = "both"               # 這張圖畫的是原始 / 修正後 / 對比（core.rawview）
        self._view_default = "both"
        self._order, self._redo_order = [], []  # 復原的順序：("param", 參數面板) 或 ("fig", None)
        self._fig_undo, self._fig_redo = [], []
        self._fig_last = None
        self.right.canvas.mpl_connect("button_press_event", self._fig_click)
        bottom.bind("<Configure>", lambda e: set_if_changed(self.p_help, wraplength=max(e.width - 10, 150)))
        bottom.bind("<Configure>", lambda e: self._fit_help_soon(), add="+")
        if self.current:
            yield
            self._show_params(self.current)

    def _fit_help_soon(self):
        if getattr(self, "_help_job", None) is None:
            try:
                self._help_job = self.app.root.after_idle(self._fit_help)
            except tk.TclError:
                self._help_job = None

    def _fit_help(self):
        """分析說明（參數上面那一兩行）：參數區太矮放不下時先藏起來（滑鼠停在標題上看得到），按鈕、參數優先。"""
        self._help_job = None
        try:
            bottom, lab = self._p_bottom, self.p_help
            need = self._p_ph.winfo_reqheight() + self._p_bf.winfo_reqheight() + T.px(56)
            if bottom.winfo_height() < T.px(300):                 # v0.111 參數區被縮小的時候：先讓參數看得到，說明收到標題的提示裡
                try:
                    need = max(need, self._p_ph.winfo_reqheight() + self._p_bf.winfo_reqheight()
                               + min(self.panel().winfo_reqheight() + T.px(22), T.px(190)))
                except (KeyError, AttributeError):
                    pass
            tf = getattr(self, "_p_tf", None)
            if tf is not None:
                need += tf.winfo_reqheight()
            room = bottom.winfo_height() - need
            show = room >= lab.winfo_reqheight() or bottom.winfo_height() <= 1
            if show and not lab.winfo_manager():
                lab.pack(fill="x", pady=(2, 4), after=self._p_ph)
            elif not show and lab.winfo_manager():
                lab.pack_forget()
            self.p_head.set_tip("" if show else str(lab.cget("text") or ""))
        except (tk.TclError, AttributeError):
            pass

    def apply_ui_mode(self, simple):
        """v0.105.0 ☆ 簡單 = 給沒有背景的人：清單和說明用白話、圖上面一句話說結論、少用到的按鈕和欄位收起來。"""
        from ..core import plain as PL
        self.simple = bool(simple)
        self.right.apply_ui_mode(self.simple)
        self.features.set_plain((lambda a: PL.short(self.key, a.name)) if self.simple else None)
        for panel in self.param_panels.values():
            panel.set_simple(self.simple)
        self._p_bf.set_visible(self.quick_save, self.simple)
        for b in (self.redo_menu_btn, getattr(self, "live_chk", None), getattr(self, "spec_btn", None)):
            if b is not None:
                self._p_bf.set_visible(b, not self.simple)
        if self.current is not None:
            self._set_help(self.current)
            self._flow_refresh()
        self._fit_split_soon()

    def _fit_split_soon(self):
        if getattr(self, "_split_job", None) is None:
            self._split_job = self.app.root.after(60, self._fit_split)
            if getattr(self, "_split_job2", None) is None:       # 參數是閒下來才畫的：畫好、知道多高之後再對一次
                self._split_job2 = self.app.root.after(350, self._fit_split_late)

    def _fit_split_late(self):
        self._split_job2 = None
        self._fit_split()

    LIST_ROWS = 6                # v0.111 小螢幕：清單至少看得到幾列（不夠就把參數區的空白讓出來，再不夠參數區縮一點、可以捲）
    BOTTOM_FLOOR = 220           # 參數區最少留多高

    def _auto_bottom(self, H):
        """完整模式、分隔線沒有人指定過位置：清單看不到 LIST_ROWS 列時，參數區要多高。
        → 高度；None = 不要動（沒有清單、位置是使用者拖的或別的程式指定的、照原本的就夠）。
        之前讓過位、現在空間夠了（視窗放大）→ 回傳原本的高度（放回去）。"""
        vp, tree = self.vpaned, getattr(self.data, "tree", None)
        if tree is None or vp.user_placed() or vp.touched:
            if getattr(self.data, "short_mode", None) is not None:
                self.data.short_mode(False)                      # 使用者自己拖過：照他的，路徑那一行放回來
            return None
        kids = tree.get_children()
        if not kids or not tree.winfo_ismapped():
            return None
        row = int(tknum(ttk.Style(tree).lookup(str(tree.cget("style")), "rowheight") or 0)) or T.px(26)
        box = tree.bbox(kids[0]) if tree.yview()[0] <= 0 else None
        head = box[1] if box else row + T.px(2)
        bar = max(0, tree.master.winfo_height() - tree.winfo_height())     # 下面那條橫向捲軸（有才算）
        want = max(head + min(len(kids), self.LIST_ROWS) * row + T.px(6) + bar, T.px(60))
        room = H - int(tknum(vp.cget("sashwidth"))) - (vp.fixed_need() - T.px(60))
        default = T.px(330)
        short = getattr(self.data, "short_mode", None)           # 蝕刻紀錄：路徑那一行可以收起來讓給表格
        if short is not None:
            hidden = getattr(self.data, "_short", False)
            full = room - (self.data.path_row() if hidden else 0)   # 一律用「路徑那一行還在」的高度判斷：收了也不會馬上又放回來
            if short(full - T.px(self.BOTTOM_FLOOR) < want):
                room = full + (self.data.path_row() if getattr(self.data, "_short", False) else 0)
        if room - default >= want:                               # 照原本的高度清單就夠列
            if getattr(self, "_auto_h", None) is not None:
                return default                                   # 之前讓過位（視窗放大了）：放回去
            # 參數區因為別的原因比原本高（例如從簡單模式切回來）、清單反而不夠列：回到原本的高度
            return default if room - self._p_bottom.winfo_height() < want else None
        content = (self._p_ph.winfo_reqheight() + self._p_bf.winfo_reqheight() + self.panel().winfo_reqheight() + T.px(30)
                   + (self.p_help.winfo_reqheight() if self.p_help.winfo_manager() else 0))
        target = min(default, max(content, T.px(170)))           # 先把參數下面的空白讓出來
        if room - target < want:
            target = min(default, max(T.px(self.BOTTOM_FLOOR), room - want))
        return int(target)

    def _set_bottom(self, h, top=0):
        """參數區剛好 h 高：分隔線本身也有寬度（跟著縮放變），先放、再照實際差多少補回來。
        top：上面的檔案區至少留多高（還原使用者原本拉的位置時不要給，最小高度由 fit_min 擋）。"""
        vp = self.vpaned
        pos = max(top, vp.winfo_height() - h)
        vp.set_sash(0, pos, auto=True)
        vp.update_idletasks()
        off = h - self._p_bottom.winfo_height()
        if off:
            vp.set_sash(0, max(top, pos - off), auto=True)

    def _fit_split(self):
        """簡單模式：參數變少了，參數區剛好放得下就好，多出來的高度給上面的檔案清單。切回完整：回到原本的高度。"""
        self._split_job = None
        try:
            vp, H = self.vpaned, self.vpaned.winfo_height()
            if H < T.px(200) or self.current is None:
                return
            if not self.simple:
                if getattr(self, "_split_was", None):
                    self._set_bottom(self._split_was)
                    self._split_was = None
                    self._auto_sig = None                            # 從簡單模式回來：重新看一次清單夠不夠列
                want = self._auto_bottom(H)
                sig = (H, want, len(self.data.tree.get_children()) if getattr(self.data, "tree", None) is not None else 0)
                if want is not None and abs(want - self._p_bottom.winfo_height()) > 3 and sig != getattr(self, "_auto_sig", None):
                    self._auto_sig = sig                             # 同樣的情況只放一次（移不動就不要一直設）
                    self._set_bottom(want, T.px(160))
                    self._auto_h = None if want >= T.px(330) else self._p_bottom.winfo_height()
                return
            if getattr(self, "_split_was", None) is None:
                self._split_was = self._p_bottom.winfo_height()
            panel = self.panel()
            want = (self._p_ph.winfo_reqheight() + self.p_help.winfo_reqheight() + self._p_bf.winfo_reqheight()
                    + panel.winfo_reqheight() + T.px(78))
            self._set_bottom(int(min(max(want, T.px(170)), self._split_was)), T.px(160))
        except (tk.TclError, AttributeError):
            pass

    simple = False

    def _set_help(self, a):
        from ..core import plain as PL
        from .widgets import fold_hint
        fold_hint(self.p_help, (self.simple and PL.short(self.key, a.name)) or a.help, self.app.state)      # v0.117：平常只留第一句
        self._fit_help_soon()

    def write_to_sample(self):
        """把分析結果（Tc、低溫電阻）寫進樣品的結果欄位（製程 → 樣品）。"""
        sp = self.app.page("Samples")
        if sp.lib is None or sp.scanning:
            sp._scan_listeners.append(lambda: sp.open_results(self))
            self.app.status("讀取樣品清單中…完成後會打開「樣品結果」")
            return None
        return sp.open_results(self)

    # ================================================================== Raman 工具
    def group_menu(self, which, popup=True):
        """「⇩ 結果 ▾」（res：存圖、匯出結果、寫到樣品）/「↻ 重做 ▾」（redo：重現、整批）的選單。→ 選單"""
        btns = self.res_btns if which == "res" else self.redo_btns
        anchor = self.res_menu_btn if which == "res" else self.redo_menu_btn
        m = tk.Menu(anchor, tearoff=0)
        for b in btns:
            try:
                st = "disabled" if b.instate(["disabled"]) else "normal"
            except tk.TclError:
                st = "normal"
            m.add_command(label=str(b.cget("text")), command=b.invoke, state=st)
        self._last_group_menu = m
        if popup:
            try:
                m.tk_popup(*menu_xy(anchor))
            except tk.TclError:
                pass
            finally:
                try:
                    m.grab_release()
                except tk.TclError:
                    pass
        return m

    def spec_menu(self, popup=True):
        """Raman「✎ 光譜工具 ▾」：編修光譜、峰標註、材料資料庫、厚度校正（點一項 = 按那個按鈕）。→ 選單"""
        m = tk.Menu(self.spec_btn, tearoff=0)
        for b in self.spec_btns:
            m.add_command(label=str(b.cget("text")), command=b.invoke)
        self._last_spec_menu = m
        if popup:
            b = self.spec_btn
            try:
                m.tk_popup(*menu_xy(b))
            except tk.TclError:
                pass
            finally:
                try:
                    m.grab_release()
                except tk.TclError:
                    pass
        return m

    def open_raman_editor(self):
        from .raman_editor import RamanEditor
        sel = self.data.selected_paths()
        allp = [f["path"] for f in self.data.files if f.get("kind") in ("Raman", "?", None)] or \
            [f["path"] for f in self.data.files]
        paths = sel + [p for p in allp if p not in sel]
        if not paths:
            self.app.status("先選資料夾（或用範例資料），再編修光譜", "warn")
            return None
        win = getattr(self, "_editor", None)
        if win is not None and win.winfo_exists():
            win.destroy()
        self._editor = RamanEditor(self, paths, sel[0] if sel else None)
        return self._editor

    def peak_label_defs(self):
        from ..raman import labels as L
        defs = self.app.state.get("raman_labels")
        if not isinstance(defs, list):
            defs = L.defaults()
            self.app.state["raman_labels"] = defs
        return defs

    def _draw_peak_labels(self, page, a, items, p, data, res):
        from ..raman import labels as L
        L.draw(self.right.fig, self.peak_label_defs())

    # ================================================================== 圖上直接改：右鍵選單、雙擊標題
    def _fig_click(self, event):
        if self.right.picking or str(getattr(self.right.toolbar, "mode", "")):
            return
        if event.button == 3:
            self.app.root.after(1, lambda: self.fig_menu(event))
        elif event.button == 1 and getattr(event, "dblclick", False):
            self.app.root.after(1, lambda: self.edit_title_at(event))

    def fig_menu(self, event, popup=True):
        """圖上按右鍵：顯示 / 隱藏原始、（Raman）在這裡加峰標註、刪除 / 改這個峰標註、復原。回傳選單。"""
        from ..core import rawview as RV
        old = getattr(self, "_fig_m", None)
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        m = self._fig_m = tk.Menu(self.app.root, tearoff=0)
        a = self.current
        if a is not None and RV.has(a):
            pv = self.panel().vars.get(RV.KEY)
            if pv is not None:
                on = bool(pv.get())
                m.add_command(label="▴ 收起原始圖（只看分析完的圖）" if on else "▾ 顯示原始圖（和分析完的圖對比）",
                              command=self.toggle_raw)
        if self.key == "Raman" and self.last is not None:
            from ..raman import labels as L
            ann = self.right.tools._text_at(event)
            key = getattr(ann, "magic_key", "") or ""
            if key.startswith("peak:"):
                pid = key.split(":")[1]
                d = next((x for x in self.peak_label_defs() if x["id"] == pid), None)
                if d is not None:
                    m.add_command(label=f"⌫ 刪除峰標註「{d['text']}」", command=lambda: self.peak_delete(pid))
                    m.add_command(label=f"✎ 改「{d['text']}」的文字…", command=lambda: self.peak_rename(pid))
            ax = event.inaxes
            if ax is not None and event.xdata is not None and L.is_raman_axes(ax):
                x = L.snap_to_peak(ax, event.xdata)
                m.add_command(label=f"＋ 在這裡加峰標註（≈ {x:.1f} cm⁻¹）", command=lambda: self.peak_add(x))
                lo, hi = sorted(ax.get_xlim())
                sub = tk.Menu(m, tearoff=0)
                n = 0
                for group, items in L.PRESETS:
                    for text, px, fol in items:
                        if lo <= px <= hi:
                            sub.add_command(label=f"{text}　{px:g} cm⁻¹", command=lambda t=text, px=px, f=fol:
                                            self.peak_add(px, t, f))
                            n += 1
                if n:
                    m.add_cascade(label="＋ 加常見的峰", menu=sub)
            m.add_command(label="＃ 峰標註（全部）…", command=self.open_peak_labels)
        if self.last is not None:
            hidden = bool(self._ov().get("hide_title"))
            m.add_command(label="＃ 顯示標題" if hidden else "＃ 隱藏標題", command=self.toggle_title)
        if m.index("end") is not None:
            m.add_separator()
        m.add_command(label="↶ 復原（Ctrl+Z）", command=self.undo)
        m.add_command(label="↷ 重做（Ctrl+Y）", command=self.redo)
        if self.last is not None:
            m.add_command(label="存圖…", command=self.save_figure)
        if popup:
            try:
                m.tk_popup(self.app.root.winfo_pointerx(), self.app.root.winfo_pointery())
            finally:
                m.grab_release()
        return m

    def _sync_fig_buttons(self, a=None):
        """圖上面的「▴ 收起原始圖」「＃ 隱藏標題」：這個分析有原始圖才出現；圖上有標題（或藏起來了）才出現。"""
        from ..core import rawview as RV
        a = a or self.current
        raw = None
        if a is not None and RV.has(a) and a.name in self.param_panels:
            pv = self.param_panels[a.name].vars.get(RV.KEY)
            if pv is not None:
                raw = bool(pv.get())
        hidden = bool(self._ov().get("hide_title"))
        fig = self.right.fig
        has = bool(getattr(fig, "_suptitle", None) is not None and fig._suptitle.get_text()) or any(
            ax.get_title(loc=loc) for ax in fig.axes for loc in ("center", "left", "right"))
        self.right.set_fig_buttons(raw=raw, title=(not hidden) if (hidden or has) else None)

    def toggle_raw(self):
        """▴ 收起原始圖 / ▾ 顯示原始圖（= 參數「顯示原始（修正前）」，可以 Ctrl+Z）。"""
        from ..core import rawview as RV
        if self.current is None or not RV.has(self.current):
            return None
        pv = self.panel().vars.get(RV.KEY)
        if pv is None:
            return None
        pv.set(not bool(pv.get()))
        self.app.status("原始圖收起來了：分析完的圖放大到整個圖區（再按一下打開）" if not pv.get()
                        else "原始圖打開了（和分析完的圖上下對比）", "ok")
        return bool(pv.get())

    def toggle_title(self):
        """＃ 隱藏標題 / 顯示標題（這個分析的圖；存圖也照這個），可以 Ctrl+Z。"""
        ov = self._ov()
        if ov.get("hide_title"):
            ov.pop("hide_title", None)
        else:
            ov["hide_title"] = True
        self.app.save_state_soon()
        self.redraw()
        hidden = bool(ov.get("hide_title"))
        self.app.status("圖的標題隱藏了（存圖也不會有；再按一下顯示）" if hidden else "圖的標題顯示了", "ok")
        return hidden

    def peak_add(self, x, text=None, follow=None):
        """在 x 加一個峰標註（所有 Raman 圖共用），可以 Ctrl+Z 復原。"""
        from ..raman import labels as L
        from .peak_labels import QUICK_COLORS
        defs = self.peak_label_defs()
        d = L.make(defs, text or f"峰 {x:.0f}", round(float(x), 1), follow, QUICK_COLORS[len(defs) % len(QUICK_COLORS)])
        defs.append(d)
        self._labels_changed(f"已加峰標註「{d['text']}」（{d['x']:g} cm⁻¹）：右鍵可以刪除或改文字，Ctrl+Z 復原")
        return d

    def peak_delete(self, pid):
        defs = self.peak_label_defs()
        i = next((k for k, d in enumerate(defs) if d["id"] == pid), None)
        if i is None:
            return None
        gone = defs.pop(i)
        self._labels_changed(f"已刪除峰標註「{gone['text']}」（Ctrl+Z 復原）")
        return gone

    def peak_rename(self, pid, text=None):
        d = next((x for x in self.peak_label_defs() if x["id"] == pid), None)
        if d is None:
            return None
        if text is None:
            from tkinter import simpledialog
            text = simpledialog.askstring("改峰標註", "標註的文字（下面的峰位數值會自動加上）：", initialvalue=d["text"],
                                          parent=self.app.root)
            if text is None:
                return None
        d["text"] = text
        self._labels_changed(f"峰標註改成「{text}」（Ctrl+Z 復原）")
        return d

    def _labels_changed(self, msg):
        self.app.save_state_soon()
        self.redraw()                                  # 會記一筆復原
        win = getattr(self, "_labels_win", None)
        if win is not None and win.winfo_exists():
            win.refresh_tree()
        self.app.status(msg, "ok")

    def edit_title_at(self, event, text=None):
        """雙擊圖的標題（或某一張圖的標題）→ 改文字（空白 = 自動，「-」= 不顯示）。回傳改了哪一個。"""
        from .fig_tools import TITLE_SCOPES, label_axes
        fig = self.right.fig
        target = None
        st = getattr(fig, "_suptitle", None)
        try:
            if st is not None and st.get_visible() and st.get_text() and st.get_window_extent().contains(event.x, event.y):
                target = ("sup", None, st.get_text())
            else:
                for idx, ax in enumerate(label_axes(fig)):
                    for t in (ax.title, getattr(ax, "_left_title", None), getattr(ax, "_right_title", None)):
                        if t is not None and t.get_text() and t.get_window_extent().contains(event.x, event.y):
                            target = ("ax", idx, t.get_text())
                            break
                    if target:
                        break
        except Exception:
            return None
        if target is None:
            return None
        if text is None:
            from tkinter import simpledialog
            text = simpledialog.askstring("改標題", "標題（空白 = 自動，「-」= 不顯示）：", initialvalue=target[2],
                                          parent=self.app.root)
            if text is None:
                return None
        if target[0] == "sup":
            self.title_set(TITLE_SCOPES[0], text.strip())
        else:
            ov = self.right.tools.get_ov()
            d = ov.setdefault("axes", {}).setdefault(str(target[1]), {})
            if text.strip():
                d["title"] = text.strip()
            else:
                d.pop("title", None)
        self.right.tools.save()
        self.redraw()
        self.app.status("標題已修改（Ctrl+Z 復原；空白 = 自動）", "ok")
        return target[0]

    MAP_NAME = "Raman mapping（分布圖）"

    def _map_roi_hook(self, page, a, items, p, data, res):
        """mapping 圖上按住拖一圈 → 填進「區域」參數、重畫（統計、平均光譜、匯出的 result.json 都跟著）。"""
        self.right.fig._on_roi = self.set_map_roi if a.name == self.MAP_NAME else None

    def set_map_roi(self, text):
        panel = self.param_panels.get(self.MAP_NAME)
        if panel is None:
            return False
        if panel.set_texts({"roi": text}):
            self.app.status("已把圈的範圍填進「區域」：統計、直方圖、右下的平均光譜只算裡面（清空「區域」= 全部）", "ok")
        return True

    def open_peak_labels(self):
        from .peak_labels import PeakLabelDialog
        win = getattr(self, "_labels_win", None)
        if win is not None and win.winfo_exists():
            win.lift()
            return win
        self._labels_win = PeakLabelDialog(self)
        return self._labels_win

    def frames(self):
        return self.left, self.mid, self.right

    def restore(self):
        """建立後還原上次的資料夾與選取（或設定裡的預設資料夾）。"""
        if self.inst.source == "records":
            self.data.reload()
            return
        folder = self.st.get("folder") or self.app.settings.get("folders", {}).get(self.key) or ""
        if folder and os.path.isdir(folder):
            sel = [os.path.normpath(os.path.join(folder, n)) for n in self.st.get("selected", [])]
            self.data.set_folder(folder, select=sel)
        self.update_start()
        if self.live_var.get():
            self._live_schedule(1500)

    def remember(self, **kw):
        self.st.update(kw)
        self.app.save_state_soon()

    # ================================================================== 功能與參數
    def _show_params(self, a):
        panel = self.param_panels.get(a.name)
        if panel is None:
            saved = dict(self.st["params"].get(a.name, {}))
            fav = self.app.settings.get("aux_on") or {}
            for q in a.params:                                # 輔助：沒改過的照「常開的」（v0.67.0）
                if getattr(q, "aux", False) and q.key not in saved and q.key in fav:
                    saved[q.key] = bool(fav[q.key])
            panel = ParamPanel(self.p_host, a, f"{self.key}.", lambda k, ok, a=a: self.on_param(a, k, ok), saved,
                               adv_open=bool(self.st.get("adv_open", False)),
                               on_adv=lambda v: self.remember(adv_open=bool(v)))
            panel.grid(row=1, column=0, sticky="nsew")              # row 0 = 處理流程（Raman）
            panel.on_push = lambda pn=panel: self._pushed(("param", pn))
            panel.can_coalesce = lambda pn=panel: bool(self._order) and self._order[-1][1] is pn
            if self._columns:
                panel.set_columns(self._columns)
            self.param_panels[a.name] = panel
        for name, p in self.param_panels.items():
            if name != a.name:
                p.grid_remove()
        panel.grid()
        self.p_scroll.to_top()
        self._fit_split_soon()
        self.p_head.set_icon(a.icon)
        self.p_head.set_title(a.name)
        panel.set_simple(self.simple)
        self._set_help(a)
        if self.flow is not None:
            self.current_for_flow = a
            self.app.root.after_idle(self._flow_refresh)

    def select_analysis(self, name):
        a = next((x for x in self.analyses if x.name == name), None)
        if a is None or a is self.current:
            return
        self.current = a
        if getattr(self.features, "selected", a.name) != a.name:   # v0.100：從別的頁帶過來時，左邊亮的也要跟著換
            self.features.select(a.name, notify=False)
        self.right.sync_title()
        self._show_params(a)
        self.remember(analysis=a.name)
        self.schedule_plot(0)
        try:                                       # 選過的分析：新功能不再標「新」
            from . import tips
            tips.mark_used(self.app, scope=self.key, label=name)
        except Exception:
            pass

    def panel(self):
        return self.param_panels[self.current.name]

    def _flow_refresh(self):
        if self.flow is not None and self.current is not None and self.current.name in self.param_panels:
            try:
                st = self.flow.refresh_steps()
                if st and not self.simple:                                           # 沒有前處理步驟的分析（例如 mapping）：整列藏起來
                    self.flow.grid()
                else:
                    self.flow.grid_remove()
            except tk.TclError:
                pass

    def on_param(self, a, key, ok):
        panel = self.param_panels[a.name]
        q_ = panel.defs.get(key) if key else None
        if q_ is not None and getattr(q_, "aux", False) and not getattr(panel, "_loading", False):
            fav = self.app.settings.setdefault("aux_on", {})       # 記住常開的輔助（換分析、下次開都帶上）
            try:
                v_ = bool(panel.vars[key].get())
                if fav.get(key) != v_:
                    fav[key] = v_
                    from ..core import settings as _S
                    _S.save_settings(self.app.settings)
            except Exception:
                pass
        self.st["params"][a.name] = panel.changed_texts()
        self.app.save_state_soon()
        if self.flow is not None and a is self.current:
            self._flow_refresh()
        if not ok:
            self.app.status(f"「{a.name}」有參數格式不對（紅框），修正後才會重畫", "warn")
            return
        if a is self.current:
            self.show_aux()                                     # 「輔助：」按鈕跟著勾選框
        if a is self.current and self.auto_var.get():
            q = panel.defs.get(key) if key else None
            # 打字的格子等 0.35 秒（打完再畫）；下拉、勾選、復原、套用範本馬上畫
            self.schedule_plot(350 if q is not None and q.kind not in ("bool", "choice", "column") else 30)

    # ------------------------------------------------------------------ v0.67.0「輔助：」
    def aux_items(self, a=None):
        """這個分析的輔助參數：[(key, 名稱, 開著沒, 說明)]。"""
        a = a or self.current
        if a is None or a.name not in self.param_panels:
            return []
        panel = self.param_panels[a.name]
        out = []
        for q in a.params:
            if getattr(q, "aux", False) and q.key in panel.vars:
                try:
                    on = bool(panel.vars[q.key].get())
                except tk.TclError:
                    on = False
                out.append((q.key, q.label.split("（")[0].strip() or q.label, on, q.tip))
        return out

    def show_aux(self):
        try:
            simple = getattr(self.app, "ui_simple", lambda: False)()     # v0.68.0 簡單模式：不顯示「輔助：」
            self.right.set_aux([] if simple else self.aux_items(), self.toggle_aux)
        except Exception:
            pass

    def toggle_aux(self, key, on=None):
        """開 / 關一個輔助（和參數區的勾選框同一個，Ctrl+Z 復原）；記住常開的（其他分析、下次開也帶上）。"""
        a = self.current
        panel = self.param_panels.get(a.name) if a else None
        if panel is None or key not in panel.vars:
            return None
        cur = bool(panel.vars[key].get())
        new = (not cur) if on is None else bool(on)
        if new != cur:
            panel.vars[key].set(new)
        q = panel.defs.get(key)
        self.app.status(f"輔助：{(q.label if q else key).split('（')[0]} {'開' if new else '關'}（Ctrl+Z 復原）", "ok")
        return new

    def reset_params(self):
        if self.current:
            self.panel().reset()

    def on_selection(self):
        self._live_sig = None                     # 選的檔案換了：即時更新從現在的大小開始比
        if self.inst.source == "files":
            folder = self.data.folder
            sel = [os.path.relpath(p, folder) if folder else os.path.basename(p) for p in self.data.selected_paths()]
            self.remember(selected=sel)
        if self.auto_var.get():
            self.schedule_plot(200)

    # ================================================================== 繪圖
    def _blank_reason(self, res):
        """v0.83：分析跑完但畫不出圖（例如選到的紀錄都沒填線寬）：原因用大字寫在圖的位置，不要只留一片空白、
        原因藏在最下面的文字結果。不加元件（直接寫在圖上）。回傳寫上去的原因（有圖 → ""）。"""
        fig = self.right.fig
        if fig.axes:
            return ""
        why = blank_reason(getattr(res, "text", ""), getattr(res, "warnings", ()))
        try:
            fig.text(0.5, 0.58, "這個分析現在畫不出圖", ha="center", va="center", fontsize=15, color=T.TEXT, weight="bold")
            fig.text(0.5, 0.46, why or "看下面的文字結果", ha="center", va="center", fontsize=10.5, color=T.WARNING, wrap=True)
            self.right.canvas.draw_idle()
        except Exception:
            pass
        return why

    # ---------------------------------------------------------------- 「看起來是…」（v0.104，core/suggest.py）
    def _suggestion(self, a, items):
        """只選一個檔、看得出來是哪一種量測、而且現在用的不是那個分析 → 建議；不然 None。"""
        if self.inst.source != "files" or len(items) != 1:
            return None
        sg = getattr(items[0].data, "_suggest", None)
        if not sg or not any(x.name == sg["analysis"] for x in self.analyses):
            return None
        if sg["analysis"] == a.name:
            panel = self.param_panels.get(a.name)
            same = all(k not in panel.vars or panel.vars[k].get() == v for k, v in sg["params"].items()) if panel is not None else True
            return None if same else sg
        return sg

    def _show_suggestion(self, a, items, blank):
        """現在是「快速檢視」、或這個分析畫不出來時才提（正在用別的分析、而且畫得出來 = 他自己選的，不吵）。"""
        sg = self._suggestion(a, items)
        quick = bool(self.analyses) and a is self.analyses[0]
        off = self.st.setdefault("no_suggest", [])
        if not sg or not (blank or (quick and sg["analysis"] not in off)):
            self.right.set_suggest("")
            return
        change = sg["analysis"] != a.name
        what = f"改用「{sg['analysis']}」" if change else "改成 " + "、".join(str(v) for v in sg["params"].values())
        self.right.set_suggest(f"這個檔：{sg['why']}", what, lambda: self.use_suggestion(sg),
                               lambda: (off.append(sg["analysis"]), self.app.save_state_soon()))

    def use_suggestion(self, sg):
        self.right.set_suggest("")
        self.select_analysis(sg["analysis"])
        panel = self.param_panels.get(sg["analysis"])
        for k, v in sg["params"].items():
            if panel is not None and k in panel.vars and panel.vars[k].get() != v:
                panel.vars[k].set(v)
        self.schedule_plot(0)
        self.app.status(f"看起來是：{sg['why']} → 用「{sg['analysis']}」（左邊可以換）", "ok")

    def _clear_old_result(self):
        """v0.87：現在沒有選任何資料（換了資料夾、取消選取）→ 下面的文字結果、上面的大字摘要清掉，
        不要留著上一批資料的結果（實際操作看到：換到新資料夾後還顯示舊檔名的結果）。"""
        self.last = None
        for fn, arg in ((getattr(self.right, "set_text", None), ""), (getattr(self.right, "set_card", None), []),
                        (getattr(self.right, "set_suggest", None), "")):       # v0.126：「這個檔：…」說的是上一個檔
            if fn is not None:
                try:
                    fn(arg)
                except Exception:
                    pass

    def _say_done(self, text):
        """v0.86：畫完圖的訊息。這一頁不是現在看的那一頁（在背景畫的）→ 只記在它自己的狀態列，切過去才看到；
        以前會出現在現在這一頁（實際操作看到：人在 PPMS 頁，狀態列寫「Curie–Weiss 擬合：完成」）。"""
        app = self.app
        if app.current is self or not hasattr(app, "_page_status"):
            app.status(text, "ok")
            return
        app._page_status[self.key] = (text, "ok", None)
        log = getattr(app, "status_log", None)
        if log is not None:
            log.add(text, "ok")

    def _mark_blocked(self, a, why, items):
        """v0.85：這個功能用現在的資料畫不出圖 → 記下原因，分析清單把它變淡、寫原因；資料換了就全部清掉重新記。"""
        sig = _data_sig(items)
        if sig != getattr(self, "_blocked_sig", None):
            self._blocked_sig, self._blocked = sig, {}
        if why:
            self._blocked[a.name] = why
        else:
            self._blocked.pop(a.name, None)
        try:
            self.features.set_blocked(self._blocked)
        except Exception:
            pass

    def schedule_plot(self, delay=250):
        if getattr(self.app, "_prebuilding", None) == self.key and self.app.current is not self:
            self._plot_pending = True          # v0.83：開軟體時在背景建的頁面先不畫圖，第一次切過去（on_show）才畫
            return
        if self._plot_job is not None:
            try:
                self.app.root.after_cancel(self._plot_job)
            except Exception:
                pass
        self._plot_job = self.app.root.after(delay, self.plot)

    def _sources(self):
        if self.inst.source == "records":
            df = self.data.selection_df()
            return None if df is None else df
        paths = self.data.selected_paths()
        if self.current and not self.current.multi:
            paths = paths[:1]
        return paths

    def plot(self):
        self._plot_job = None
        a = self.current
        if a is None:
            return
        self.gen += 1
        gen = self.gen
        try:
            p = self.panel().values()
        except ValueError as e:
            self.right.message("參數格式不對", str(e), "warn")
            self.app.status(str(e), "warn")
            return
        src = self._sources()
        if self.inst.source == "files" and src:
            p = self._sample_geometry(p, src)
        if src is None or (hasattr(src, "__len__") and len(src) == 0):
            self.set_busy(None)
            if self.update_start():
                self.right.message("", "")           # 開始卡片蓋在圖區上：後面不要再有字
                self.right.set_header(a.name, a.help.split("。")[0], n="")
                return
            if self.inst.source == "records":
                self.right.message("還沒有紀錄", "按中間的「＋ 新增紀錄」，或在 ⚙ 設定 → 蝕刻紀錄 指定 CSV")
            else:
                self.right.message("還沒有選資料", "在中間選一個或多個檔案（按住 Ctrl / Shift 多選，Ctrl+A 全選）")
            self.right.set_header(a.name, a.help.split("。")[0], n="")
            self._clear_old_result()
            return
        n = len(src)
        if self._start is not None:
            self._start.hide()
        self.right.set_empty(False)
        self.set_busy((0, n, "讀取資料"))
        if not self.right.fig.axes:                        # v0.126：現在沒有圖、又算得久一點 → 先畫骨架，不要還寫「還沒有選資料」
            self.right.after(WAIT_MS, lambda: self._show_waiting(gen, a, src))
        records = self.inst.source == "records"
        key = self.key
        rec_path = self.data.source_path() if records else None      # tk 變數只能在主執行緒讀
        edits = self.app.raman_edits.snapshot(src) if key == "Raman" else {}

        def progress(k, total, text=""):
            if gen != self.gen or self.app.dead:
                raise Cancelled()
            self.app.post(("progress", (self, gen, k, total, text)))

        def work():
            t0 = time.perf_counter()
            items, q = None, p
            try:
                if records:
                    from ..readers import Dataset
                    items = [Item(rec_path, "紀錄", PLOT_CYCLE[0], Dataset(rec_path, "Etching", src))]
                else:
                    from ..readers import load
                    got = []
                    for k, path in enumerate(src):
                        if gen != self.gen or self.app.dead:
                            return
                        ds = load(path)
                        got.append(Item(path, os.path.splitext(os.path.basename(path))[0],
                                        PLOT_CYCLE[k % len(PLOT_CYCLE)], ds))
                        self.app.post(("progress", (self, gen, k + 1, len(src), "讀取資料")))
                    items = got
                    if edits:
                        from ..raman.edits import apply_all
                        apply_all(items, edits)               # 橡皮擦、手動背景（原始檔不變）
                if not records and len(items) == 1 and getattr(items[0].data, "_suggest", None) is None:
                    from ..core.suggest import for_dataset
                    items[0].data._suggest = for_dataset(items[0].data, key) or {}      # 看起來是哪一種量測（記在資料上，不重算）
                if not records and items:                      # v0.105：預設的欄位不在檔案裡（例如只接 Bridge 3）→ 用有資料的那一欄
                    from ..core.columns import fix_params
                    q, items[0].col_notes = fix_params(a.params, p, items)
                data = None
                if a.compute is not None:
                    data = a.compute(items, dict(q), progress)
                self.app.post(("plotdata", (self, gen, a, items, q, data, None, time.perf_counter() - t0)))
            except Cancelled:
                pass
            except Exception as e:
                self.app.post(("plotdata", (self, gen, a, items, q, None, (e, traceback.format_exc()), 0)))
        self.app.submit(work, sci=not records)
        self.app.log(f"[{key}] {a.name}：{n} 筆")

    def _show_waiting(self, gen, a, src):
        if gen != self.gen or self.app.dead or self.busy is None or self.right.fig.axes:
            return
        n = len(src)
        self.right.set_suggest("")
        self.right.waiting("正在計算…", "第一次會久一點" if not getattr(self.app, "_plotted_once", False) else "")
        self.right.set_header(a.name, os.path.basename(src[0]) + (f" 等 {n} 個" if n > 1 else "") if self.inst.source == "files" else f"{n} 筆紀錄", n="")

    def _sample_geometry(self, p, paths):
        """v0.72.0：通道寬、長空白、檔名對得上一顆樣品、那顆樣品的「閘極與幾何」有填 → 這次分析用那張卡的 W、L
        （參數欄不改；狀態列說用了哪顆樣品的；檔名有 By／Hz 這類磁場軸時順便說是垂直還是在面內）。"""
        if "orient" in p:
            self._check_orient(p, paths)
        if "w_um" not in p or "l_um" not in p or p.get("w_um") or p.get("l_um"):
            return p
        sp = self.app.pages.get("Samples")
        lib = getattr(sp, "lib", None)
        if lib is None or getattr(sp, "scanning", False):
            return p
        try:
            from ..fab import gate as G
            from ..fab.query import guess_sample
            smp = guess_sample(paths[0], {}, lib.samples)
            if smp is None:
                return p
            rec = smp.get("rec") or lib.preview(smp) or {}
            info = G.for_sample(rec)
        except Exception:
            return p
        if not (info["w_um"] and info["l_um"]):
            return p
        p = dict(p)
        p["w_um"], p["l_um"] = info["w_um"], info["l_um"]
        note = f"通道寬、長用樣品 {smp['label']} 的「閘極與幾何」：W {info['w_um']:g} µm、L {info['l_um']:g} µm"
        ax = G.axis_from_name(paths[0])
        rel = G.field_axis(info["holder"], ax)
        if rel:
            note += f"；檔名的 B{ax} {'垂直樣品（B⊥）' if rel == '⊥' else '在樣品面內（B∥）'}"
        if note != getattr(self, "_geom_note", None):
            self._geom_note = note
            self.app.status(note + "（要用別的值就在參數填）")
        return p

    def _check_orient(self, p, paths):
        """v0.73.0：分析有「磁場方向」（Hc2）時，檔名的磁場軸（By、Hz…）＋ 樣品卡的樣品座 → 算出垂直 / 平行；
        和參數選的不一樣就在狀態列提醒（不自動改：使用者可能故意這樣選）。"""
        sp = self.app.pages.get("Samples")
        lib = getattr(sp, "lib", None)
        if lib is None or getattr(sp, "scanning", False) or not paths:
            return None
        try:
            from ..fab import gate as G
            from ..fab.query import guess_sample
            ax = G.axis_from_name(paths[0])
            smp = guess_sample(paths[0], {}, lib.samples) if ax else None
            if smp is None:
                return None
            rec = smp.get("rec") or lib.preview(smp) or {}
            rel = G.field_axis(G.for_sample(rec)["holder"], ax)
        except Exception:
            return None
        if not rel:
            return None
        chosen = "⊥" if "⊥" in str(p["orient"]) else "∥"
        if chosen != rel:
            self.app.status(f"檔名是 B{ax}，樣品 {smp['label']} 的樣品座讓它{'垂直樣品（⊥）' if rel == '⊥' else '在樣品面內（∥）'}，"
                            f"但「磁場方向」選的是 {p['orient']}：確認一下哪個對", "warn")
        return rel

    def on_progress(self, gen, k, n, text):
        if gen == self.gen:
            self.set_busy((k, n, text))

    def set_busy(self, state):
        self.busy = state
        if self.app.current is self:
            self.app.show_busy(state)

    def on_plotdata(self, gen, a, items, p, data, err, seconds):
        if gen != self.gen or self.app.dead:
            return
        self.set_busy(None)
        if err is not None:
            e, tb = err
            self.app.log(tb)
            if items:                                              # 左邊的欄位選單換成這個檔真的有的（以前還是上一個檔的，選不到對的）
                self._update_columns(items)
            from ..core.columns import ColumnNotFound, why_missing
            why = why_missing(items[0].data, e.name) if isinstance(e, ColumnNotFound) and items else ""
            self.right.message(f"{a.name}：無法完成", why or str(e), "error")
            self.right.set_header(a.name, "發生錯誤", n="")
            if why:
                self.right.set_text("", error=why + "\n\n檔案裡有的欄位：" + "、".join(map(str, e.columns[:40])))
                self.app.status(f"{a.name}：{why}", "error")
                self.last = None
                return
            self.right.set_text("", error=f"{type(e).__name__}: {e}\n\n如果是欄位名稱不對，可以在參數面板改欄位（下拉選單）。")
            self.app.status(f"{a.name}：{e}", "error")
            self.last = None
            return
        self._update_columns(items)
        sg = self._suggestion(a, items)
        if sg and getattr(self, "_auto_suggest", False):       # 首頁選檔、範例：直接用看得出來的那個
            self._auto_suggest = False
            self.use_suggestion(sg)
            return
        self._auto_suggest = False
        self._draw(a, items, p, data, seconds)

    def _draw(self, a, items, p, data, seconds=0.0):
        from ..core import gilshare
        with gilshare.drawing():
            self._draw_now(a, items, p, data, seconds)

    def _draw_now(self, a, items, p, data, seconds=0.0):
        t0 = time.perf_counter()
        from ..core import rawview as RV
        self._view_now = RV.view(p) if RV.has(a) else RV.BOTH      # 原始 / 修正後 / 對比：圖的設定分開記
        self._view_default = RV.default_view(a)
        self.right.names = [it.label for it in items]
        self.right.begin()
        try:
            res = a.func(self.right.fig, items, p, data)
            for hook in self.post_draw:
                hook(self, a, items, p, data, res)
        except Exception as e:
            self.app.log(traceback.format_exc())
            self.right.message(f"{a.name}：畫圖失敗", str(e), "error")
            self.right.set_text("", error=f"{type(e).__name__}: {e}")
            self.app.status(f"{a.name}：{e}", "error")
            self.last = None
            return
        self.right.finish()
        self.app._plotted_once = True
        blank = self._blank_reason(res) if not self.right.fig.axes else ""
        self._mark_blocked(a, blank, items)
        self._show_suggestion(a, items, bool(blank))
        self._sync_fig_buttons(a)
        draw_t = time.perf_counter() - t0
        n = len(items) if self.inst.source == "files" else len(items[0].data.df)
        unit = "個檔案" if self.inst.source == "files" else "筆紀錄"
        sub = "、".join(it.label for it in items[:4]) + (f" 等 {len(items)} 個" if len(items) > 4 else "") \
            if self.inst.source == "files" else f"{n} 筆紀錄"
        hidden = self.right.tools.hidden_count()
        hint = res.hint + ("　" if res.hint and hidden else "") + (f"（{hidden} 條資料被隱藏：點圖例可以顯示）" if hidden else "")
        self.right.set_header(res.title or a.name, sub, hint, f"{n} {unit}")
        notes = []
        if self.inst.source == "files":
            notes += getattr(items[0], "col_notes", None) or []
            for it in items:
                notes += [f"{it.label}：{x}" for x in it.data.notes if "略過" not in x and "保留為文字" not in x
                          and a.name not in x]                 # 已經在用那個分析了，不用再叫人去用
        self.right.set_text(res.text, list(res.warnings) + notes)
        from ..core.confidence import verdict
        self.right.set_trust(*verdict(res))
        self.right.set_card(getattr(res, "card", None))
        if blank:
            self.right.set_answer("", "")
        else:
            from ..core import plain as PL
            self.right.set_answer(PL.answer(self.key, a.name, res), PL.about(self.key, a.name), len(res.warnings) + len(notes))
        self.show_aux()
        self.last = dict(analysis=a, items=items, params=p, result=res, data=data)
        if self._fig_last is None:                        # 復原的起點：第一次畫好的樣子
            self._fig_last = self._fig_snapshot()
        self._say_done(f"{a.name}：完成（計算 {seconds:.2f} 秒、繪圖 {draw_t:.2f} 秒）")
        self.app.timings.append((self.key, a.name, seconds, draw_t))
        if self.inst.source == "files" and items and self.app.current is self:
            self.app.note_work(items[0].path, self.key, a.name)

    # ================================================================== 圖標題
    def _ov_key(self):
        """圖的設定（圖例位置、隱藏的線、拖過的標註、軸標籤）記在哪：對比 = 功能名稱；只看修正後 / 原始另外記
        （圖的張數不一樣，第幾張圖的設定不能混用）。"""
        name = self.current.name if self.current else ""
        v = getattr(self, "_view_now", "both")
        return name if v == getattr(self, "_view_default", "both") else f"{name}｜{v}"   # 平常的畫法：照舊的位置

    def _ov(self):
        return self.st.setdefault("fig", {}).setdefault(self.current.name if self.current else "", {})

    def title_effective(self, raw=False):
        """這張圖的標題 → (文字, 來自哪個範圍)。順序：這個功能 > 這台機台 > 所有圖；「-」= 這層設定成不顯示。"""
        from .fig_tools import TITLE_SCOPES
        for scope, v in zip(TITLE_SCOPES, (self._ov().get("suptitle", ""), self.st.get("fig_title", ""),
                                           self.app.view.get("fig_title", ""))):
            if v:
                return ((v if raw else ("" if v == "-" else v)), scope)
        return "", None

    def title_set(self, scope, text):
        """在 scope 設定標題；比它小的範圍（這個功能、這台機台）的設定會清掉，才看得到新的標題。"""
        from .fig_tools import TITLE_SCOPES
        ov = self._ov()
        i = TITLE_SCOPES.index(scope) if scope in TITLE_SCOPES else 0
        if i == 0:
            if text:
                ov["suptitle"] = text
            else:
                ov.pop("suptitle", None)
        else:
            ov.pop("suptitle", None)
            if i == 1:
                self.st["fig_title"] = text
            else:
                self.st.pop("fig_title", None)
                if self.app.view.get("fig_title", "") != text:
                    self.app.view["fig_title"] = text
                    self.app.on_view_change()
        self.app.save_state_soon()

    def title_remove(self, scope):
        """移除標題。回傳實際的範圍說明。"""
        from .fig_tools import TITLE_SCOPES
        ov = self._ov()
        i = TITLE_SCOPES.index(scope) if scope in TITLE_SCOPES else 0
        if i == 0:
            ov["suptitle"] = "-"                 # 這張圖不顯示（就算其他範圍有標題）
            msg = "只有這張圖"
        elif i == 1:
            ov.pop("suptitle", None)
            self.st["fig_title"] = "-"
            msg = f"{self.key} 的全部功能"
        else:
            ov.pop("suptitle", None)
            self.st.pop("fig_title", None)
            for p in self.app.pages.values():    # 所有機台、所有功能的標題都清掉
                p.st.pop("fig_title", None)
                for o in p.st.get("fig", {}).values():
                    o.pop("suptitle", None)
            self.app.view["fig_title"] = ""
            self.app.on_view_change()
            msg = "所有圖"
        self.app.save_state_soon()
        return msg

    def title_context(self):
        last = self.last
        ctx = {"機台": self.key, "功能": self.current.name if self.current else ""}
        if last and last.get("items"):
            items = last["items"]
            ctx["檔名"] = items[0].label if self.inst.source == "files" else \
                f"{len(items[0].data.df)} 筆紀錄"
        return ctx

    def figure_title(self):
        """存圖時的預設檔名用：展開後的標題（沒有就空白）。"""
        from .fig_tools import expand_title
        text, _ = self.title_effective()
        return expand_title(text, self.title_context()) if text else ""

    def redraw(self):
        """用上一次算好的結果重畫（改了標註、圖例、標題時用，不重新計算）。"""
        self.fig_commit()
        last = self.last
        if last is None or last["analysis"] is not self.current:
            self.right.restyle()
            return
        self._draw(last["analysis"], last["items"], last["params"], last.get("data"))

    def _update_columns(self, items):
        if self.inst.source != "files" or not items:
            return
        cols = []
        for it in items:
            for c in it.data.numeric_columns:
                if c not in cols:
                    cols.append(c)
        cols = tuple(cols)
        if cols != self._columns:
            self._columns = cols
            for panel in self.param_panels.values():
                panel.set_columns(cols)

    def restyle(self):
        self.right.sync_view()
        self.right.restyle()

    def on_show(self):
        """切換到這頁時：被蓋住期間累積的排版（例如視窗改過大小）現在補做。"""
        self.right.on_show()
        self._fit_split_soon()                                   # v0.111：完整模式也要（小螢幕時清單夠不夠列，頁面蓋著的時候量不到）
        if getattr(self, "_plot_pending", False):
            self._plot_pending = False
            self.schedule_plot(0)

    # ================================================================== 存檔
    def _out_dir(self):
        from ..core.settings import output_root
        d = output_root(self.app.settings) / self.key
        return d

    def copy_figure(self):
        """把現在這張圖複製到剪貼簿（v0.111.0；圖上面的 ⧉、Ctrl+Shift+C）。照「存圖」的解析度，不寫檔。→ 成功沒。"""
        from . import clip

        def make():
            if self.last is None or getattr(self.right, "_empty", False):
                return None
            return clip.figure_image(self.right.fig, dpi=int(self.app.settings.get("dpi", 200)))
        return clip.copy_from(self.app, make)

    def card_info(self):
        """圖卡（v0.121）：畫面上的標題、重點數字、結論，和一個「照寬度畫圖」的函式。還沒有圖 → None"""
        if self.last is None or getattr(self.right, "_empty", False):
            return None
        h = self.right.head_cv
        return (dict(title=h.title, sub=h.sub, say=self.right._ans[0], nums=list(self.right._card_items or []), key=self.key, icon=self.current.name),
                self._card_fig)

    def _card_fig(self, w, h=0):
        """現在這張圖畫成 w 點寬 → PIL。h = 要多高（圖暫時換成那個比例、畫完換回來）；0 = 照畫面的比例。"""
        from . import clip
        fig = self.right.fig
        old = [float(v) for v in fig.get_size_inches()]
        if not h:
            return clip.figure_image(fig, dpi=w / old[0])
        from ..core.qd import fit_legend_room
        try:
            wide = min(max(old[0], 6.4), 8.4)                # 英寸：太大字會變小、太小刻度會擠在一起
            fig.set_size_inches(wide, wide * h / w, forward=False)
            fig.set_layout_engine("constrained")             # 平常畫完就把位置固定住（縮放比較快）：換比例要重排，不然下面的軸標籤會被切掉
            fit_legend_room(fig)
            return clip.figure_image(fig, dpi=w / wide)
        finally:
            fig.set_size_inches(*old, forward=False)
            self.right.canvas.relayout()                     # 畫面上這張照原本的大小重排一次
            self.right.canvas.draw_idle()

    def share_card(self):
        from .share_card import open_card
        return open_card(self)

    def save_figure(self, view=None, path=None):
        """存圖。v0.28：先開「存圖」小視窗（選要存的、改標題和大小，右邊看存出來的樣子）；
        設定裡關掉預覽時：會修改原始資料的分析先選要存修正後、原始還是對比；檔名在存檔視窗裡可以改。"""
        if self.last is None:
            self.app.status("還沒有圖可以存", "warn")
            return None
        if view is None and path is None and self.app.state.get("save_preview", True):
            from .save_fig import SaveFigDialog
            old = getattr(self, "_save_dlg", None)
            try:
                if old is not None and old.winfo_exists():
                    old.lift()
                    old.refresh()
                    return old
            except tk.TclError:
                pass
            self._save_dlg = SaveFigDialog(self)
            return self._save_dlg
        from ..core import rawview as RV
        from .fig_tools import panel_axes
        a = self.last["analysis"]
        if view is None and path is None and (RV.has(a) or len(panel_axes(self.right.fig)) >= 2):
            m = self._save_menu()
            b = getattr(self, "save_btn", None)
            if b is not None and not b.winfo_ismapped():         # v0.64：存圖收在「⇩ 結果 ▾」裡：從那個按鈕下面跳出來
                b = getattr(b, "_flash_proxy", None)
            try:
                if b is not None:
                    m.tk_popup(*menu_xy(b))
                else:
                    m.tk_popup(self.app.root.winfo_pointerx(), self.app.root.winfo_pointery())
            finally:
                m.grab_release()
            return None
        return self._save_figure(view, path)

    def _save_menu(self):
        """「存圖」的選單：修正後 / 原始 / 對比（自我測試直接看內容：Windows 的 tk_popup 會停住等人按）。"""
        from ..core import rawview as RV
        old = getattr(self, "_save_m", None)
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        m = self._save_m = tk.Menu(self.app.root, tearoff=0)
        now = self._view_now
        a = self.last["analysis"] if self.last else None
        if a is not None and RV.has(a):
            for v in RV.VIEWS:
                m.add_command(label=RV.SAVE_LABELS[v] + ("　（現在畫的）" if v == now else ""),
                              command=lambda v=v: self._save_figure(v))
        else:
            m.add_command(label="存整張圖", command=lambda: self._save_figure())
        from .fig_tools import panel_axes
        panels = panel_axes(self.right.fig)
        if len(panels) >= 2:                                 # 好幾張圖：可以只存其中一張（放大到整張、保留它的標題）
            m.add_separator()
            m.add_command(label="只存其中一張（放大成一整張）：", state="disabled")
            for k, (_, name) in enumerate(panels):
                m.add_command(label=f"　{k + 1}. {name[:40]}", command=lambda k=k: self._save_figure(panel=k))
        return m

    def save_kw(self):
        """存圖的 dpi、裁不裁邊（期刊尺寸：600 dpi 以上、不裁邊，大小剛好）。"""
        jm = self.right.journal()
        return {"dpi": max(600, int(self.app.settings.get("dpi", 200)))} if jm else \
            {"dpi": int(self.app.settings.get("dpi", 200)), "bbox_inches": "tight"}

    @contextlib.contextmanager
    def figure_as(self, view=None, panel=None):
        """存圖 / 預覽：把右邊的圖暫時換成要存的樣子（原始 / 對比、只留一張放大），用完畫回來。→ (fig, 存圖的 kw)。"""
        from ..core import rawview as RV
        from .fig_tools import isolate_axes, panel_axes
        last = self.last
        a = last["analysis"]
        has = RV.has(a)
        cur = self._view_now
        view = view if (has and view in RV.VIEWS) else cur
        kw = self.save_kw()
        swap = has and view != cur
        if swap:                                         # 要存的不是現在畫的那種：換過去畫一次、存、再畫回來
            self._draw(a, last["items"], {**last["params"], "_view": view}, last.get("data"))
        try:
            if panel is not None:                        # 只存一張：其他的藏起來、這張放大（存完重畫回來）
                ps = panel_axes(self.right.fig)
                if ps:
                    isolate_axes(self.right.fig, ps[min(panel, len(ps) - 1)][0])
                    swap = True
            yield self.right.fig, kw
        finally:
            if swap and self.last is not None:
                p0 = {k: v for k, v in last["params"].items() if k != "_view"}
                self._draw(a, last["items"], p0, last.get("data"))

    def default_fig_name(self, view=None, panel=None):
        from ..core import rawview as RV
        from ..core.records import safe_name
        from .fig_tools import panel_axes
        a = self.last["analysis"]
        has = RV.has(a)
        view = view if (has and view in RV.VIEWS) else self._view_now
        base = safe_name(self.figure_title() or self.current.name) + (RV.suffix(view) if has else "")
        if panel is not None:
            ps = panel_axes(self.right.fig)
            if 0 <= panel < len(ps):
                base += "_" + (safe_name(ps[panel][1], 24) or f"圖{panel + 1}")
        return base

    def _save_figure(self, view=None, path=None, panel=None):
        """view：修正後 / 原始 / 對比（有「顯示原始」的分析）；panel：只存第幾張圖（0 起算；放大成一整張，保留標題）。"""
        from ..core import rawview as RV
        from .fig_tools import panel_axes
        last = self.last
        if last is None:
            return None
        a = last["analysis"]
        has = RV.has(a)
        view = view if (has and view in RV.VIEWS) else self._view_now
        fmt = self.app.settings.get("fig_format", "png")
        fp = path
        pname = ""
        if panel is not None:
            ps = panel_axes(self.right.fig)
            if not (0 <= panel < len(ps)):
                panel = None
            else:
                pname = ps[panel][1]
        if fp is None:
            d = self._out_dir()
            d.mkdir(parents=True, exist_ok=True)
            base = self.default_fig_name(view, panel)
            fp = filedialog.asksaveasfilename(parent=self.app.root, title="存圖（檔名可以直接改）", initialdir=str(d),
                                              initialfile=f"{base}.{fmt}", defaultextension=f".{fmt}",
                                              filetypes=[("PNG", "*.png"), ("JPG", "*.jpg"), ("PDF", "*.pdf"),
                                                         ("SVG", "*.svg")])
        if not fp:
            return None
        from .. import __version__
        from ..core import method as MT
        md = MT.figure_metadata(self.key, a.name, self._param_texts(last), __version__,
                                [it.path for it in last["items"]] if self.inst.source == "files" else [],
                                os.path.splitext(fp)[1])
        with self.figure_as(view, panel) as (fig, kw):
            fig.savefig(fp, **kw, **({"metadata": md} if md else {}))
        what = (f"（{RV.NAMES[view]}）" if has else "") + (f"（只有「{pname}」）" if panel is not None else "")
        self.app.status(f"已存圖{what}：{fp}", "ok", open_path=os.path.dirname(fp))
        return fp

    def export(self):
        if self.last is None:
            self.app.status("還沒有結果可以匯出（先繪圖）", "warn")
            return
        from .. import __version__
        from ..core.records import export_result
        last = self.last
        texts = self.panel().texts() if self.current is last["analysis"] else {}
        texts = dict(texts or last["params"])
        if self.key == "Raman":
            eds = {it.path: getattr(it.data, "edits", None) for it in last["items"]}
            eds = {k: v for k, v in eds.items() if v}
            if eds:
                texts["_編修（橡皮擦 / 手動背景）"] = eds
        if self.inst.source == "files":
            sources = [it.path for it in last["items"]]
        else:
            df = last["items"][0].data.df
            sources = [{"records": last["items"][0].path, "rows": [int(x) for x in df["#"]]}]
        from . import export_dest as XD                  # v0.49：選存到哪裡（裡面照機台 / 日期分資料夾）
        root_ = XD.ask_folder(self.app, f"result_{self.key}", self.app.root, str(self._out_dir().parent),
                              "匯出結果存到哪個資料夾")
        if root_ is None:
            return
        from pathlib import Path as _Path
        try:
            out = export_result(_Path(root_), self.key, last["analysis"].name, self.right.fig,
                                last["result"], texts, sources, __version__,
                                fig_format=self.app.settings.get("fig_format", "png"),
                                dpi=max(600, int(self.app.settings.get("dpi", 200))) if self.right.journal()
                                else int(self.app.settings.get("dpi", 200)), tight=not self.right.journal())
        except Exception as e:
            self.app.log(traceback.format_exc())
            self.app.status(f"匯出失敗：{e}", "error")
            return
        try:
            import json
            from ..core import method as MT
            srcs = json.loads((out / "result.json").read_text(encoding="utf-8")).get("sources", sources)
            labels = {q.key: q.label for q in last["analysis"].params}
            (out / "方法.txt").write_text(MT.method_text(self.key, last["analysis"].name, texts, __version__, srcs, labels),
                                         encoding="utf-8")
        except Exception:
            self.app.log(traceback.format_exc())
        self.app.status(f"已匯出：{out}（含方法.txt）", "ok", open_path=str(out))
        self._after_export(out, last)
        return out

    RESULTS_LOG = 300

    def _after_export(self, out, last):
        """v0.74.0：記下結果檔（樣品頁「量測結果」找得到存在別的資料夾的）；Yeep Hub 卡片寫「最近結果」。"""
        try:
            p = str(out / "result.json")
            log = [x for x in (self.app.state.get("results_log") or []) if isinstance(x, str) and x != p]
            self.app.state["results_log"] = ([p] + log)[:self.RESULTS_LOG]
            self.app.save_state_soon()
        except Exception:                                    # noqa: BLE001
            pass
        try:
            from ..core import hubcard
            card = list(getattr(last["result"], "card", None) or [])
            val = f"{card[0][0]} {card[0][1]}" if card and len(card[0]) >= 2 else last["analysis"].name
            smp = None
            sp = self.app.pages.get("Samples")
            if sp is not None and getattr(sp, "lib", None) is not None and self.inst.source == "files":
                from ..fab.query import guess_sample
                smp = guess_sample(str(last["items"][0].path), {}, sp.lib.samples)
            hubcard.update(result={"sample": smp["label"] if smp else "", "value": str(val)[:40],
                                   "analysis": last["analysis"].name, "date": time.strftime("%m/%d %H:%M")})
        except Exception:                                    # noqa: BLE001
            pass

    # ================================================================== 處理方法
    def _param_texts(self, last):
        texts = self.panel().texts() if self.current is last["analysis"] else {}
        return dict(texts or last["params"])

    def method_text(self):
        """這次分析的方法敘述（☰ 複製方法）。"""
        if self.last is None:
            return ""
        from .. import __version__
        from ..core import method as MT
        last = self.last
        labels = {q.key: q.label for q in last["analysis"].params}
        srcs = [it.path for it in last["items"]] if self.inst.source == "files" else \
            [{"name": os.path.basename(str(last["items"][0].path)) + f"（{len(last['items'][0].data.df)} 筆紀錄）"}]
        return MT.method_text(self.key, last["analysis"].name, self._param_texts(last), __version__, srcs, labels)

    def copy_method(self):
        txt = self.method_text()
        if not txt:
            self.app.status("還沒有結果（先繪圖）", "warn")
            return None
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(txt)
        self.app.status("已複製處理方法（英文一段可以直接貼進論文；下面附參數、檔案、版本）", "ok")
        return txt

    # ================================================================== 復原（參數 + 圖的改動，照順序）
    def _pushed(self, entry, redo_clear=True):
        self._order.append(entry)
        del self._order[:-200]
        if redo_clear:
            self._redo_order.clear()
            self._fig_redo.clear()

    def _fig_snapshot(self):
        import copy

        def clean(v):                                 # 空的設定（只是切換過畫法、還沒改任何東西）不算改動
            if isinstance(v, dict):
                out = {k: clean(x) for k, x in v.items()}
                return {k: x for k, x in out.items() if x not in ({}, [], None, "")}
            return copy.deepcopy(v)
        snap = {"fig": clean(self.st.get("fig", {})), "title": self.st.get("fig_title", "")}
        if self.key == "Raman":
            snap["labels"] = copy.deepcopy(self.app.state.get("raman_labels"))
        return snap

    def fig_commit(self):
        """圖的改動（峰標註、拖曳、隱藏、軸標籤、標題）做完時呼叫：和上一次不一樣就記一筆，可以 Ctrl+Z 復原。"""
        snap = self._fig_snapshot()
        if self._fig_last is None:
            self._fig_last = snap
            return False
        if snap == self._fig_last:
            return False
        self._fig_undo.append(self._fig_last)
        del self._fig_undo[:-100]
        self._fig_last = snap
        self._pushed(("fig", None))
        return True

    def _fig_saved(self):
        self.fig_commit()
        self.app.save_state_soon()

    def _fig_restore(self, snap):
        import copy
        self.st["fig"] = copy.deepcopy(snap["fig"])
        if snap.get("title"):
            self.st["fig_title"] = snap["title"]
        else:
            self.st.pop("fig_title", None)
        if "labels" in snap and snap["labels"] is not None:
            self.app.state["raman_labels"] = copy.deepcopy(snap["labels"])
        self._fig_last = self._fig_snapshot()
        self.app.save_state_soon()
        last = self.last
        if last is not None and last["analysis"] is self.current:
            self._draw(last["analysis"], last["items"], last["params"], last.get("data"))
        else:
            self.right.restyle()
        win = getattr(self, "_labels_win", None)
        if win is not None and win.winfo_exists():
            win.refresh_tree()

    def undo(self, redo=False):
        """Ctrl+Z / Ctrl+Y：最近的一次改動（參數、或圖上的改動：峰標註、拖曳、隱藏、標題）。"""
        if not self.current:
            return False
        self.fig_commit()                       # 還沒記下來的圖的改動先記
        src, dst = (self._redo_order, self._order) if redo else (self._order, self._redo_order)
        while src:
            kind, ref = src.pop()
            if kind == "fig":
                a, b = (self._fig_redo, self._fig_undo) if redo else (self._fig_undo, self._fig_redo)
                if not a:
                    continue
                b.append(self._fig_snapshot())
                self._fig_restore(a.pop())
                dst.append((kind, ref))
                self.app.status(f"{'↷ 重做' if redo else '↶ 復原'}：圖的改動（峰標註、位置、隱藏、標題）", "ok")
                return True
            if ref is self.panel():
                changed = ref.redo() if redo else ref.undo()
                if changed is None:
                    continue
                dst.append((kind, ref))
                what = "、".join(f"「{x}」" for x in changed[:3]) + ("…" if len(changed) > 3 else "")
                self.app.status(f"{'↷ 重做' if redo else '↶ 復原'}：{what or '參數'}", "ok")
                return True
        panel = self.panel()
        changed = panel.redo() if redo else panel.undo()
        if changed is None:
            self.app.status("沒有可以重做的" if redo else "沒有可以復原的", "warn")
            return False
        what = "、".join(f"「{x}」" for x in changed[:3]) + ("…" if len(changed) > 3 else "")
        self.app.status(f"{'↷ 重做' if redo else '↶ 復原'}：{what or '參數'}", "ok")
        return True

    def redo(self):
        return self.undo(redo=True)

    # ================================================================== 分析範本
    def templates(self):
        t = self.app.state.setdefault("templates", {})
        lst = t.get(self.key)
        return [x for x in lst if isinstance(x, dict) and x.get("name")] if isinstance(lst, list) else []

    def _set_templates(self, lst):
        self.app.state.setdefault("templates", {})[self.key] = lst
        self.app.save_state_soon()

    def save_template(self, name=None):
        from tkinter import simpledialog
        from ..core import batch as B
        if not self.current:
            return None
        if name is None:
            name = simpledialog.askstring("存成分析範本", f"範本名稱（{self.current.name} ＋ 目前的參數）：",
                                          initialvalue=self.current.name, parent=self.app.root)
        if not name or not name.strip():
            return None
        tpl = B.make_template(name, self.current.name, self.panel().texts())
        self._set_templates(B.upsert_template(self.templates(), tpl))
        self.app.status(f"已存範本「{tpl['name']}」：在「★ 範本」裡一鍵套用", "ok")
        return tpl

    # ================================================================== v0.18：Raman 材料資料庫、厚度校正
    def open_material_db(self, draft=None, draft_kind=None):
        from .raman_tools import MaterialDBDialog
        win = getattr(self, "_matdb", None)
        try:
            if win is not None and win.winfo_exists():
                win.lift()
                if draft:
                    win.apply_draft(draft)
                return win
        except tk.TclError:
            pass
        self._matdb = MaterialDBDialog(self, draft, draft_kind)
        return self._matdb

    def open_thickness_cal(self):
        from .raman_tools import ThicknessCalDialog
        win = getattr(self, "_thcal", None)
        try:
            if win is not None and win.winfo_exists():
                win.fill()
                win.lift()
                return win
        except tk.TclError:
            pass
        self._thcal = ThicknessCalDialog(self)
        return self._thcal

    # ================================================================== v0.18：從 result.json 重現
    def reproduce(self, path=None, done=None):
        """讀匯出的 result.json：切到那一頁、選同樣的檔案、分析、參數，重畫一次。
        檔案搬過家時會在 result.json 旁邊、目前的資料夾找同名的；內容和當時不一樣（sha256）會提醒。"""
        from ..core import reproduce as RP
        if path is None:
            init = str(self._out_dir().parent) if self.inst.source == "files" else None
            path = FH.ask_open("result_json", self.app.root, "選匯出結果裡的 result.json", initialdir=init)
            if not path:
                return None
        try:
            rec = RP.load(path)
        except (OSError, ValueError) as e:
            self.app.status(f"讀不了 result.json：{e}", "error")
            return None
        key = rec.get("instrument")
        page = self.app.pages.get(key)
        if page is None or not hasattr(page, "analyses"):
            self.app.status(f"result.json 是「{key}」的，這個版本沒有這一頁", "error")
            return None
        if page is not self:
            self.app.segment.select(key)
            return page.reproduce(path, done)
        if not any(a.name == rec.get("analysis") for a in self.analyses):
            self.app.status(f"這一頁沒有「{rec.get('analysis')}」這個分析（可能是更新的版本做的）", "error")
            return None
        app = self.app
        folder = getattr(self.data, "folder", None) if self.inst.source == "files" else None

        def work():
            try:
                plan = RP.locate(rec, path, folder)
                err = None
            except Exception as e:
                plan, err = None, e
            app.post(("call", lambda: self._reproduce_apply(rec, plan, err, done)))
        app.submit(work)
        app.status("讀 result.json、找來源檔…", "info")
        return rec

    def _reproduce_apply(self, rec, plan, err, done):
        if err is not None:
            self.app.status(f"重現失敗：{err}", "error")
            return done and done(None)
        if self.inst.source == "files":
            if not plan["found"]:
                self.app.status("找不到當時的檔案（搬走或刪掉了）：" + "、".join(plan["missing"][:3]), "error")
                return done and done(plan)
            folder = plan["folder"]
            if os.path.normcase(os.path.normpath(folder)) != os.path.normcase(os.path.normpath(self.data.folder or "")):
                self.data.set_folder(folder, select=plan["found"])
            else:
                self.data.populate(select=plan["found"])
            return self._reproduce_wait(rec, plan, done, 0)
        return self._reproduce_finish(rec, plan, done)

    def _reproduce_wait(self, rec, plan, done, tries):
        """換資料夾要先掃描完，檔案選好了才套分析、重畫。"""
        want = {os.path.normcase(p) for p in plan["found"]}
        have = {os.path.normcase(p) for p in self.data.selected_paths()}
        if not want <= have:
            if self.data.tree.exists(plan["found"][0]):
                self.data.tree.selection_set([p for p in plan["found"] if self.data.tree.exists(p)])
                have = {os.path.normcase(p) for p in self.data.selected_paths()}
        if not want <= have and tries < 60:
            self.app.root.after(100, lambda: self._reproduce_wait(rec, plan, done, tries + 1))
            return None
        return self._reproduce_finish(rec, plan, done)

    def _reproduce_finish(self, rec, plan, done):
        name = rec["analysis"]
        if not self.current or self.current.name != name:
            self.features.select(name)
            self.select_analysis(name)
        self.panel().set_texts({k: v for k, v in (rec.get("params") or {}).items() if not str(k).startswith("_")})
        self.schedule_plot(0)
        msg = f"已重現 {rec.get('time', '')} 的「{name}」"
        if plan.get("found") is not None and self.inst.source == "files":
            msg += f"：{len(plan['found'])} 個檔案"
        warn = []
        if plan.get("missing"):
            warn.append(f"{len(plan['missing'])} 個找不到")
        if plan.get("changed"):
            warn.append(f"{len(plan['changed'])} 個內容和當時不一樣（{'、'.join(plan['changed'][:2])}）")
        if plan.get("moved"):
            warn.append(f"{len(plan['moved'])} 個在別的資料夾找到")
        if rec.get("version") and rec.get("version") != __import__("magic").__version__:
            warn.append(f"當時是 v{rec['version']}（結果可能有一點不同）")
        diff = []                                         # v0.52：當時的參數和現在的預設哪裡不一樣
        try:
            from . import repro_diff as RD
            diff = RD.rows_for(self.current, rec.get("params") or {})
        except Exception:                                 # noqa: BLE001 - 比不了也要能重現
            self.app.log(traceback.format_exc())
        if diff:
            warn.append(f"{len(diff)} 個參數和現在的預設不一樣（見小視窗）")
        self.app.status(msg + ("；" + "；".join(warn) if warn else ""), "warn" if warn else "ok")
        self._repro_last = dict(rec=rec, plan=plan, warn=warn, diff=diff)
        if diff:
            try:
                old = getattr(self, "_repro_dlg", None)
                if old is not None and old.winfo_exists():
                    old.destroy()
                self._repro_dlg = RD.ParamDiffDialog(self.app, self.key, name, rec.get("time", ""), diff)
            except tk.TclError:
                pass
        if done:
            done(plan)
        return plan

    def apply_template(self, name):
        tpl = next((t for t in self.templates() if t["name"] == name), None)
        if tpl is None:
            return False
        if tpl.get("analysis") != (self.current.name if self.current else None):
            if not any(a.name == tpl.get("analysis") for a in self.analyses):
                self.app.status(f"範本「{name}」的分析「{tpl.get('analysis')}」不在這一頁", "error")
                return False
            self.features.select(tpl["analysis"])
            self.select_analysis(tpl["analysis"])
        changed = self.panel().set_texts(tpl.get("params") or {})
        self.app.status(f"已套用範本「{name}」" + ("" if changed else "（參數本來就一樣）") + "；Ctrl+Z 可以退回", "ok")
        if self.auto_var.get():
            self.schedule_plot(0)
        return True

    # ================================================================== v0.25：處理流程檔（分享給同學）
    def save_flow(self, path=None):
        """目前的分析＋全部參數存成 .magicflow.json（同學讀進來就是同樣的步驟和參數）。"""
        from ..core import flow as FL
        if not self.current:
            return None
        if path is None:
            path = FH.ask_save("flow", self.app.root, "存處理流程（分享給同學）",
                               initialfile=f"{self.key}_{self.current.name}{FL.EXT}".replace("/", "_"),
                               defaultextension=".json")
            if not path:
                return None
        flow = FL.make(self.key, self.current.name, self.panel().texts(), [q.key for q in self.current.params])
        try:
            path = FL.save(path, flow)
        except OSError as e:
            self.app.status(f"存不了處理流程：{e}", "error")
            return None
        self.app.status(f"已存處理流程：{path}（同學按「⇱ 讀流程…」或「★ 範本 → 讀流程檔」就是同樣的步驟和參數）",
                        "ok", open_path=path)
        return path

    def load_flow(self, path=None):
        """讀流程檔（或 result.json）：切到那一頁、選同一個分析、套參數（Ctrl+Z 可以退回）。"""
        from ..core import flow as FL
        if path is None:
            path = FH.ask_open("flow", self.app.root, "讀處理流程", multiple=False)
            if not path:
                return None
        try:
            d = FL.load(path)
        except (OSError, ValueError) as e:
            self.app.status(f"讀不了處理流程：{e}", "error")
            return None
        key = d.get("instrument") or self.key
        page = self.app.pages.get(key)
        if page is None or not hasattr(page, "analyses"):
            self.app.status(f"這個流程是「{key}」的，這個版本沒有這一頁", "error")
            return None
        if page is not self:
            self.app.segment.select(key)
            return page.load_flow(path)
        name = d["analysis"]
        if not any(a.name == name for a in self.analyses):
            self.app.status(f"這一頁沒有「{name}」這個分析（可能是更新的版本做的）", "error")
            return None
        if not self.current or self.current.name != name:
            self.features.select(name)
            self.select_analysis(name)
        self.panel().set_texts({k: v for k, v in (d.get("params") or {}).items() if not str(k).startswith("_")})
        st = FL.steps([q.key for q in self.current.params], self.panel().texts())
        who = f"（{d['app']}，{d.get('saved', '')}）" if d.get("app") else ""
        self.app.status(f"已套用處理流程「{name}」{who}" + (f"：{FL.steps_text(st)}" if st else "") + "；Ctrl+Z 可以退回",
                        "ok")
        self._flow_refresh()
        if self.auto_var.get():
            self.schedule_plot(0)
        return d

    def delete_template(self, name):
        self._set_templates([t for t in self.templates() if t["name"] != name])
        self.app.status(f"已刪除範本「{name}」", "ok")

    def template_menu(self):
        old = getattr(self, "_tpl_m", None)
        if old is not None:
            try:
                old.destroy()                       # 上一次的選單（每次重建：範本清單可能變了）
            except tk.TclError:
                pass
        m = self._tpl_m = self._template_menu()
        try:
            m.tk_popup(*menu_xy(self.tpl_btn))
        finally:
            m.grab_release()
        return m

    def _template_menu(self):
        """「★ 範本」的選單（自我測試直接看內容：Windows 的 tk_popup 會停住等人按）。"""
        m = tk.Menu(self.app.root, tearoff=0)
        m.add_command(label="＋ 存成範本（目前的分析＋參數）…", command=self.save_template)
        tpls = self.templates()
        if tpls:
            m.add_separator()
            for t in tpls:
                m.add_command(label=f"套用：{t['name']}　（{t.get('analysis', '')}）",
                              command=lambda n=t["name"]: self.apply_template(n))
            dm = tk.Menu(m, tearoff=0)
            for t in tpls:
                dm.add_command(label=t["name"], command=lambda n=t["name"]: self.delete_template(n))
            m.add_separator()
            m.add_cascade(label="刪除範本", menu=dm)
        m.add_separator()
        m.add_command(label="⇩ 存成流程檔（分享給同學）…", command=self.save_flow)
        m.add_command(label="⇱ 讀流程檔（同學給的 / result.json）…", command=self.load_flow)
        return m

    # ================================================================== 整批
    def open_batch(self):
        if self.inst.source != "files" or not self.current:
            return None
        if not self.data.files:
            self.app.status("先選資料夾（或用範例資料），再整批跑", "warn")
            return None
        from .batch_dialog import BatchDialog
        win = getattr(self, "_batch", None)
        if win is not None and win.winfo_exists():
            if getattr(win, "running", False):
                win.lift()
                return win
            win.destroy()
        self._batch = BatchDialog(self)
        return self._batch

    # ================================================================== 開始卡片
    def update_start(self):
        """沒有資料夾時，圖區放「開始」卡片（選資料夾、範例、最近開過的、可以讀什麼）。回傳有沒有顯示。"""
        if self.inst.source != "files":
            return self._start_records()
        if self.data.folder or self.data.files:
            if self._start is not None:
                self._start.hide()
            self.right.set_empty(False)
            return False
        if self._start is None:
            from .start_card import StartCard
            self._start = StartCard(self.right.host, self.app, self.key, lambda p: self.data.set_folder(p),
                                    self.data.pick_folder, self.app.open_demo,
                                    title=f"開始：{self.inst.title}（{self.inst.sub}）")
        self.right.set_empty(True)             # 還沒有圖：圖的工具列、圖標題與樣式、文字結果先收起來
        if not self._start.shown:
            self._start.show()
            self.data._empty_level = None                 # v0.71：中間的空清單改成一行提示（不要兩組一樣的按鈕）
            self.data._fit_empty()
        return True

    def _start_records(self):
        """v0.104：Etching 還沒有任何紀錄時也放「開始」卡片（以前只有一行字，沒有按鈕）。"""
        df = getattr(self.data, "df", None)
        if df is None or len(df) or str(self.data.source_var.get()).startswith("範例"):
            if self._start is not None:
                self._start.hide()
            self.right.set_empty(False)
            return False
        if self._start is None:
            from .start_card import StartCard
            sc = self._start = StartCard(self.right.host, self.app, self.key, lambda p: None, self.data.new_record,
                                         self.app._demo_etching, title=f"開始：{self.inst.title}（{self.inst.sub}）", hint_key="etch_log")
            sc.what.configure(text="每蝕刻一次記一筆（AFM 量到的高度、秒數、配方），速率自動算；累積幾筆就能反推下一次要幾秒。"
                                   "以前的紀錄有 .csv 的話，在 ⚙ 設定 → 蝕刻紀錄 指定。")
            sc.pick_btn.configure(text="＋ 新增紀錄")
            b = sc.btns.add(ttk.Button(sc.btns, text="☁ 接上共用表單…", style=f"{self.key}.Ghost.TButton", command=self.app.open_team_code))
            b._tip_text = "實驗室有共用的 Google 試算表時：貼上管理者給的團隊設定碼，紀錄就會一起同步。自己一個人用不需要"
            sc.example.configure(text="")
        self.right.set_empty(True)
        if not self._start.shown:
            self._start.show()
        return True

    # ================================================================== 量測中即時看
    def toggle_live(self):
        on = bool(self.live_var.get())
        self.remember(live=on)
        self._live_sig = None
        if on:
            self._live_schedule(300)
            self.app.status(f"≈ 即時更新：選的檔案有新的資料就自動重畫（每 {LIVE_MS // 1000} 秒看一次）", "ok")
        else:
            self.app.status("≈ 即時更新已關閉", "ok")

    def _live_schedule(self, ms=LIVE_MS):
        if self._live_job is None and not self.app.dead:
            self._live_job = self.app.root.after(ms, self._live_tick)

    def _live_tick(self):
        self._live_job = None
        if self.app.dead or not self.live_var.get():
            return
        paths = self.data.selected_paths() if self.app.current is self else []
        if paths and not self._live_busy:
            self._live_busy = True

            def work():
                sig = []
                for p in paths:                          # 網路磁碟可能慢：在背景看
                    try:
                        st = os.stat(p)
                        sig.append((p, st.st_size, st.st_mtime_ns))
                    except OSError:
                        sig.append((p, None, None))
                self.app.post(("call", lambda: self._live_result(tuple(sorted(sig)))))
            self.app.submit(work)
        self._live_schedule()

    def _live_result(self, sig):
        self._live_busy = False
        old, self._live_sig = self._live_sig, sig
        if old is None or sig == old or [x[0] for x in old] != [x[0] for x in sig]:
            return []
        grown = [os.path.basename(a[0]) for a, b in zip(old, sig) if a[1:] != b[1:]]
        if not grown:
            return []
        if self.busy is not None or self.app.current is not self:
            self._live_sig = old                    # 現在正在畫（或不在這一頁）：下一次再看，不要漏掉最後一段
            return []
        self.schedule_plot(0)
        self.app.status(f"≈ {'、'.join(grown[:2])}{' 等' if len(grown) > 2 else ''} 有新的資料，已重畫", "ok")
        return grown
