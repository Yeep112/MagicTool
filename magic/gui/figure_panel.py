"""右欄：圖（固定大小或填滿視窗；放不下就捲動，不會被壓扁）＋ 工具列 ＋ 滑鼠讀值 ＋ 文字結果。"""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from . import theme as T
from .skin import CardCanvas
from .hover import Hover
from .navbar import CanvasToolbar
from .widgets import Paned, focused

SIZE_MODES = ["填滿視窗", "固定大小", "期刊單欄 89 mm", "期刊 1.5 欄", "期刊雙欄 183 mm"]
# 期刊尺寸（Nature：單欄 89 mm、雙欄 183 mm，字 5–7 pt）：(寬, 高) mm；存圖就是這個大小，不用再縮放
JOURNAL = {SIZE_MODES[2]: (89.0, 66.0), SIZE_MODES[3]: (120.0, 80.0), SIZE_MODES[4]: (183.0, 100.0)}
JOURNAL_FONT = "期刊 7 pt"
FONT_SIZES = {"小": dict(xlabel=10, ylabel=10, cbar=10, ticks=9, legend=7, title=10, suptitle=13),
              "中": dict(xlabel=12, ylabel=12, cbar=12, ticks=10, legend=8, title=11, suptitle=15),
              "大": dict(xlabel=14, ylabel=14, cbar=14, ticks=12, legend=10, title=13, suptitle=18),
              "特大": dict(xlabel=18, ylabel=18, cbar=16, ticks=15, legend=13, title=16, suptitle=22),
              "期刊 7 pt": dict(xlabel=7, ylabel=7, cbar=6, ticks=6, legend=5.5, title=7, suptitle=8)}
STYLE_FIELDS = [("xlabel", "X 標籤"), ("ylabel", "Y 標籤"), ("cbar", "色條"), ("ticks", "刻度"),
                ("legend", "圖例"), ("title", "標題")]
PANEL_MIN = (380, 300)            # 每個子圖的最小大小（100% 介面），不夠放就出現捲軸
SOFT_MIN = 0.72                   # 「填滿視窗」：只差一點（可用的空間 ≥ 最小大小的 72%）就縮小放進去，不出現捲軸


WARN_MOST = 3                # 提醒最多先顯示幾則


class SmoothCanvas(FigureCanvasTkAgg):
    """拉動視窗、分隔線時，等停下來 0.15 秒才重畫圖（不會每移動一點就整張重畫而卡頓）。
    切換機台時頁面重新出現，大小沒變就不重畫。"""
    _resize_job = None
    _last_size = None
    _pending = None

    # ---- 排版只在需要時算：畫完一次後把子圖位置固定，之後縮放、平移重畫會快一倍
    _freeze_cid = None

    def draw(self, *a, **k):
        from ..core import gilshare
        from ..core.qd import fit_legend_room
        with gilshare.drawing():                              # 背景剛好在算的時候也不要互相拖慢
            try:
                fit_legend_room(self.figure)                  # 圖例在最上面的圖：照「現在」的圖高留空間
            except Exception:
                pass
            return super().draw(*a, **k)

    def relayout(self):
        """下一次重畫時重新計算排版（新圖、改大小、改字體時）。"""
        fig = self.figure
        try:
            fig.set_layout_engine("constrained")
        except Exception:
            return
        if self._freeze_cid is None:
            self._freeze_cid = self.mpl_connect("draw_event", self._freeze)

    def _freeze(self, event=None):
        if self._freeze_cid is not None:
            self.mpl_disconnect(self._freeze_cid)
            self._freeze_cid = None
        try:
            self.figure.set_layout_engine("none")
        except Exception:
            pass

    def resize_to(self, width, height):
        """我們自己排版時直接設定大小（只畫一次）；之後同樣大小的 Configure 事件會被略過。"""
        w = self.get_tk_widget()
        if self._resize_job is not None:
            try:
                w.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        self._pending = None
        if (width, height) == self._last_size:
            return False

        class _Event:
            pass
        ev = _Event()
        ev.width, ev.height = int(width), int(height)
        self._last_size = (ev.width, ev.height)
        self.relayout()
        try:
            FigureCanvasTkAgg.resize(self, ev)
        except Exception:
            return False
        return True

    def _on_map(self):
        ev = self._pending
        if ev is not None:
            self._pending = None
            self.resize(ev)

    def resize(self, event):
        w = self.get_tk_widget()
        if self._resize_job is not None:            # 新的大小取代還沒執行的那一次
            try:
                w.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        if (event.width, event.height) == self._last_size:
            return                                   # 暫時變了又變回來（換頁時常見）→ 不重畫
        self._resize_job = w.after(150, lambda e=event: self._do_resize(e))

    def _do_resize(self, event):
        self._resize_job = None
        w = self.get_tk_widget()
        try:
            if not w.winfo_viewable():               # 這頁已經被換掉了：等它再出現時才重畫
                if not getattr(self, "_map_bound", False):
                    w.bind("<Map>", lambda e: self._on_map(), add="+")
                    self._map_bound = True
                self._pending = event
                return
        except Exception:
            pass
        self._pending = None
        try:                                         # 排隊中的舊 <Configure>（Mac 常晚到）：用元件現在真正的大小，不要把圖改回舊的大小
            cw, ch = int(w.winfo_width()), int(w.winfo_height())
            if cw > 1 and ch > 1 and (cw, ch) != (event.width, event.height):
                if (cw, ch) == self._last_size:
                    return

                class _Event:
                    pass
                event = _Event()
                event.width, event.height = cw, ch
        except Exception:
            pass
        self._last_size = (event.width, event.height)
        self.relayout()
        try:
            FigureCanvasTkAgg.resize(self, event)
        except Exception:
            pass


class _AutoBar:
    """捲軸只有需要時才排出來。給 Text 的 xscrollcommand / yscrollcommand 用。
    只會「排出來」，不會在捲動回呼裡自己收起來（兩條捲軸互相擠來擠去會一直來回，Mac 上整個畫面停不下來）；
    換新內容時 reset() 先收起來，需要的話馬上又會排出來。"""

    def __init__(self, bar, **grid):
        self.bar, self.grid, self.shown = bar, grid, False

    def __call__(self, lo, hi):
        if not self.shown and not (float(lo) <= 0.0 and float(hi) >= 1.0):
            self.shown = True
            try:
                self.bar.grid(**self.grid)
            except tk.TclError:
                pass
        self.bar.set(lo, hi)

    def reset(self):
        if self.shown:
            self.shown = False
            try:
                self.bar.grid_remove()
            except tk.TclError:
                pass


class FitToolbar(CanvasToolbar):
    """v0.64：改成畫在一個 Canvas 上的工具列（原本 matplotlib 的是 11 個小視窗；切換機台時每頁少重畫 10 個元件）。
    v0.111：多兩個圖示（畫在同一個 Canvas 上，不多元件）：⧉ 複製圖、⤢ 只看圖。做什麼由頁面給（copy_cb、focus_cb）。"""
    toolitems = tuple(CanvasToolbar.toolitems) + (("Copy", "", "copy", "copy_figure"), (None, None, None, None),
                                                  ("Focus", "", "expand", "toggle_focus"))
    focus_on = False
    copy_cb = focus_cb = None

    def __init__(self, canvas, window, on_home, **kw):
        self._on_home = on_home
        super().__init__(canvas, window, **kw)

    def copy_figure(self, *args):
        return self.copy_cb() if self.copy_cb is not None else None

    def toggle_focus(self, *args):
        return self.focus_cb() if self.focus_cb is not None else None

    def set_focus(self, on):
        """⤢ 亮起來 = 現在只看圖。"""
        self.focus_on = bool(on)
        it = self.item("Focus")
        if it is not None:
            self._paint(it)

    def home(self, *args):
        self._on_home()

    def save_figure(self, *args):
        """工具列的 ⇩：和「存圖」一樣（可以選存修正後 / 原始 / 對比、只存其中一張；檔名可以改）。"""
        cb = getattr(self, "save_cb", None)
        if cb is not None:
            return cb()
        return super().save_figure(*args)


class FigurePanel(tk.Frame):
    def __init__(self, parent, key, view, on_view_change):
        super().__init__(parent, bg=T.CARD)
        self.key = key
        self.view = view                      # 共用的圖設定 dict：size_mode、fig_w、fig_h、grid、font
        self.on_view_change = on_view_change
        a = T.accent(key)
        # v0.64：右欄改成畫在 Canvas 上（標題、按鈕列、結果卡片、文字結果上面那一列）：切機台時少重畫十幾個元件
        from .canvas_bars import ButtonFlow, CardFlow, HeadCanvas
        head = HeadCanvas(self, key)
        head.pack(fill="x")
        self.head_cv = head
        self._head = head
        # 結果卡片：Tc、n、μ、ξ… 大字放在圖的上面（窄的時候自動換行）
        self.card_row = CardFlow(self, key)
        self._card_items = []
        head.on_copy = self._copy_number
        head.on_cards = self._show_card                     # v0.117：標題右邊放得下 → 放那裡（圖多 30 點高）；放不下才用這一列
        # v0.67.0「輔助：」：圖上另外加的標記、自動找的東西（預設都不畫，按一下加上；使用者 2026-12-17）
        self.aux_row = ButtonFlow(self, label="輔助：",
                                  tip="圖上另外加的標記、比對線、自動找的值：預設都不畫（只看原始的圖），需要時按一下加上，再按一下拿掉")
        self._aux_sig = None

        self._build_style_bar()
        vp = Paned(self, orient="vertical", bg=T.CARD)
        vp.pack(fill="both", expand=True, pady=(4, 0))
        figf = tk.Frame(vp, bg=T.CARD)
        txtf = tk.Frame(vp, bg=T.CARD)
        vp.add_pane(figf, stretch=True, minsize=T.px(220))
        vp.add_pane(txtf, stretch=False, size=T.px(120), minsize=T.px(60))   # v0.40：字變大後圖區要多留一點
        self.vpaned = vp
        self._txtf, self._figf = txtf, figf
        self._empty = False
        self._txt_auto = False                    # v0.94：很高的視窗第一次排出來時，文字結果照比例給高一點（只做一次）
        vp.bind("<Configure>", self._auto_txt_h, add="+")

        self.fig = Figure(figsize=(6, 4), layout="constrained")
        host = tk.Frame(figf, bg=T.CARD)
        self.host = tk.Canvas(host, bg="white", highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(host, orient="vertical", command=self.host.yview)
        self.hsb = ttk.Scrollbar(host, orient="horizontal", command=self.host.xview)
        self.host.configure(xscrollcommand=self.hsb.set, yscrollcommand=self.vsb.set)
        self.host.grid(row=0, column=0, sticky="nsew")
        host.rowconfigure(0, weight=1)
        host.columnconfigure(0, weight=1)
        self.canvas = SmoothCanvas(self.fig, master=self.host)
        from .zoom import install_mpl_zoom
        install_mpl_zoom(self.canvas)                 # Ctrl + 滾輪：以滑鼠為中心放大縮小
        self.canvas.get_tk_widget().configure(width=320, height=240)
        self._win = self.host.create_window(0, 0, window=self.canvas.get_tk_widget(), anchor="nw")
        self.need = (0, 0)
        self._layout_job = None
        self.host.bind("<Configure>", lambda e: self.schedule_layout())
        w = self.canvas.get_tk_widget()
        self.canvas_w = w                                     # 說明卡片的「帶我走一次」要指圖
        w.bind("<MouseWheel>", self._wheel, add="+")
        w.bind("<Shift-MouseWheel>", lambda e: self._wheel(e, horizontal=True), add="+")
        w.bind("<Button-4>", lambda e: self._wheel(e, delta=120), add="+")
        w.bind("<Button-5>", lambda e: self._wheel(e, delta=-120), add="+")
        self.toolbar = FitToolbar(self.canvas, figf, self.fit_view, pack_toolbar=False, accent=a)
        self.toolbar.update()
        self.toolbar.pack(side="top", fill="x")
        host.pack(side="top", fill="both", expand=True)
        self._host_frame = host
        self.hover = Hover(self.canvas)
        from .fig_tools import FigTools
        self.picking = False                  # 其他工具正在等使用者點圖（例如新增峰標註）時，不拖曳圖例
        self.tools = FigTools(self)
        self.redraw_request = self.restyle    # 頁面會換成「用上次的結果重畫」
        self._home = {}

        th = ButtonFlow(txtf, label="≡ 文字結果", tip="分析的文字結果（數值、擬合參數、警告）；可以複製")
        th.pack(fill="x", pady=(6, 2))
        self.text_head = th
        self.method_cb = None                 # 頁面給：複製這次的處理方法（可以貼進論文）
        self.method_btn = th.add(ttk.Button(th, text="☰ 複製方法", style=f"{key}.Small.TButton",
                                            command=lambda: self.method_cb and self.method_cb()), side="right")
        self.method_btn._tip_text = "複製這次分析的方法敘述（英文一段可以直接貼進論文，下面附參數、檔案、軟體版本）"
        self.copy_btn = th.add(ttk.Button(th, text="複製", style=f"{key}.Small.TButton", command=self.copy_text),
                               side="right")                # 靠右的照順序排：「複製」在最右邊
        tf = tk.Frame(txtf, bg=T.CARD)
        tf.pack(fill="both", expand=True)
        self.text = tk.Text(tf, height=6, font=(T.MONO_FAMILY, 10), wrap="none", bg=T.TEXT_BG, fg=T.TEXT, bd=0,
                            highlightthickness=1, highlightbackground=T.BORDER, padx=8, pady=6)
        tsb = ttk.Scrollbar(tf, orient="vertical", command=self.text.yview)
        thsb = ttk.Scrollbar(tf, orient="horizontal", command=self.text.xview)
        # v0.64：捲軸只有需要（內容超出）時才排出來（平常文字結果不長：切機台少重畫 2 個元件）
        self.text_bars = (_AutoBar(tsb, row=0, column=1, sticky="ns"), _AutoBar(thsb, row=1, column=0, sticky="ew"))
        self.text.configure(yscrollcommand=self.text_bars[0], xscrollcommand=self.text_bars[1])
        self.text.grid(row=0, column=0, sticky="nsew")
        tf.rowconfigure(0, weight=1)
        tf.columnconfigure(0, weight=1)
        from .widgets import tab_out
        tab_out(self.text)                                    # v0.111：Tab 會走到下一個元件（以前進到這一格就出不去）
        self.text.tag_configure("warn", foreground=T.WARNING, wrap="char")     # v0.90：警告、錯誤很長時自動換行（其他行不換：表格要對齊）
        self.text.tag_configure("error", foreground=T.ERROR, wrap="char")
        self.warn_open = False                                # v0.124：很長、很多則的提醒先收成一行（toggle_warnings）
        self.text.tag_configure("wmark", underline=True)
        self.text.tag_bind("warn", "<Button-1>", lambda _e: self.toggle_warnings() if self.text.tag_ranges("wless") else None)
        self.message("還沒有選資料", "在中間選一個或多個檔案（可以按住 Ctrl / Shift 多選）")

    def set_card(self, items):
        """結果卡片：[(名稱, 數值, 補充)]；空的 = 收起來。"""
        items = [tuple(x) + ("",) * (3 - len(x)) for x in (items or [])][:6]
        if items == self._card_items:
            self._show_card()
            return
        self._card_items = items
        self.card_row.set_items(items)                  # 一張卡片一行（名稱 數值 補充）：小視窗不會把圖擠得太矮
        self.head_cv.set_cards([] if self._empty or self._cards_said() else items)
        if not items or self._empty:
            self.card_row.pack_forget()                 # 還沒有圖：先收著（有圖了 _show_card 再排出來）
            return
        self._show_card()

    # ------------------------------------------------------------------ 簡單模式：一句話說結論（v0.105.0）
    simple = False
    _ans = ("", "", 0)
    details_open = False                                 # 簡單模式：文字結果平常收起來，點一下那一塊才打開
    band = None

    def set_answer(self, answer, about, warn=0):
        """answer = 一句話的結論（沒有把握就空白）；about = 這張圖怎麼看；warn = 有幾則提醒。只有簡單模式顯示。"""
        self._ans = (answer or "", about or "", int(warn))
        self._sync_simple()

    def toggle_details(self):
        self.details_open = not self.details_open
        self._sync_simple()

    def _sync_simple(self):
        """簡單模式：圖上面放結論那一塊、結果卡片和文字結果收起來（圖變大）；完整模式：和以前一樣。"""
        try:
            on = self.simple and not self._empty and bool(self._ans[0] or self._ans[1])
            if on:
                if self.band is None:                        # 用到才建
                    from .answer_band import AnswerBand
                    self.band = AnswerBand(self, self.key, self.toggle_details)
                self.band.set(*self._ans, open_=self.details_open)
                if not self.band.winfo_manager():
                    self.band.pack(fill="x", pady=(6, 0), after=self._head)
            elif self.band is not None and self.band.winfo_manager():
                self.band.pack_forget()
            show = not self._empty and not (on and not self.details_open)
            has = bool(self._txtf.winfo_manager())
            if show and not has:
                self.vpaned.add_pane(self._txtf, stretch=False, size=getattr(self, "_txt_h", None) or T.px(120), minsize=T.px(60))
            elif not show and has and not self._empty:
                h = self._txtf.winfo_height()
                if h > T.px(60):
                    self._txt_h = h
                self.vpaned.forget(self._txtf)
            self._fit_details(on and show)
            self._show_card()
        except tk.TclError:
            pass

    def _fit_details(self, on, again=True):
        """簡單模式打開「詳細數字」：視窗矮（或放大 125%、150%）時，結論那一塊佔了高度，照平常的最小圖高（220）
        文字結果會被擠到畫面外面，點了像沒有反應。這時圖先縮一點，文字至少留三行。收起來、完整模式：回到平常的最小圖高。"""
        base, H = T.px(220), self.vpaned.winfo_height()
        text_h = T.px(110)
        low = on and 1 < H < base + text_h
        if low and self.view.get("style_open", False):       # 樣式列（三列）也開著：兩個一起放不下，先收起來
            self.view["style_open"] = False
            self.sync_style_open()
            self.vpaned.update_idletasks()
            H = self.vpaned.winfo_height()
            low = H < base + text_h
        self.vpaned.paneconfigure(self._figf, minsize=max(T.px(100), H - text_h) if low else base)
        if low:
            self.vpaned.set_sash(0, max(T.px(100), H - text_h))
        if on and again:                                    # 結論那一塊的高度要等畫好才知道：排好之後再對一次
            self.after(80, lambda: self._fit_again())

    def _fit_again(self):
        try:
            if self.simple and self.details_open and self._txtf.winfo_manager():
                self._fit_details(True, again=False)
        except tk.TclError:
            pass

    def apply_ui_mode(self, simple):
        """v0.68.0：簡單模式藏「↺ 回到初始」（還是可以用 F1 找到）。v0.105.0：圖上面多「一句話說結論」。"""
        self.simple = bool(simple)
        self._sync_simple()
        try:
            self.style_head.set_visible(self.reset_btn, not simple)
            self.style_head.redraw_soon()
        except (tk.TclError, AttributeError):
            pass

    def set_aux(self, items, on_toggle):
        """「輔助：」那一列：items = [(key, 名稱, 開著沒, 說明)]；空的 = 收起來。按一下 → on_toggle(key)。"""
        sig = tuple((k, lab, bool(on)) for k, lab, on, _t in items or [])
        if sig == self._aux_sig:
            return
        self._aux_sig = sig
        try:
            for b, _s in list(self.aux_row.items):
                try:
                    b.destroy()
                except tk.TclError:
                    pass
            self.aux_row.items = []
            self.aux_row.hidden = set()
            for k, lab, on, tip in items or []:
                b = ttk.Button(self.aux_row, text=("✓ " if on else "＋ ") + lab,
                               style=f"{self.key}.Small.TButton" if not on else f"{self.key}.ToolOn.TButton",
                               command=lambda k_=k: on_toggle(k_))
                b._tip_text = (tip or lab) + ("（開著：按一下拿掉）" if on else "（按一下加上）")
                self.aux_row.add(b)
            if items and not self._empty:
                if not self.aux_row.winfo_manager():
                    self.aux_row.pack(fill="x", pady=(2, 0), before=self.style_head if self.style_head.winfo_manager()
                                      else self.vpaned)
            elif self.aux_row.winfo_manager():
                self.aux_row.pack_forget()
            self.aux_row.redraw_soon()
        except tk.TclError:
            pass

    def _copy_number(self, text):
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
        except tk.TclError:
            return
        if self.status_cb is not None:
            self.status_cb(f"已複製：{text}", "ok")

    status_cb = None                                         # 頁面給：寫到狀態列

    def _cards_said(self):
        """簡單模式：數字已經寫在結論那一塊，不用再寫一次。"""
        return bool(self.simple and self.band is not None and self.band.winfo_manager())

    def _show_card(self):
        """有卡片、也有圖時才顯示（還沒有圖的畫面收起來）。標題右邊放得下就放那裡，這一列收著。"""
        try:
            want = bool(self._card_items) and not self._empty and not self._cards_said()
            tight = getattr(self, "_card_squeezed", False)
            if self.head_cv.partial != tight:
                self.head_cv.partial = tight
                self.head_cv.cards = []                          # 規則換了：重新排
            self.head_cv.set_cards(self._card_items if want else [])
            on = want and not self.head_cv.cards_shown and not tight
            if on and not self.card_row.winfo_manager():
                self.card_row.pack(fill="x", pady=(4, 0), after=self._head)
            elif not on and self.card_row.winfo_manager():
                self.card_row.pack_forget()
        except tk.TclError:
            pass

    def journal(self):
        """期刊尺寸模式：回傳 (寬 mm, 高 mm)；不是 → None。"""
        return JOURNAL.get(self.view.get("size_mode"))

    def set_empty(self, empty):
        """還沒有圖（開始卡片顯示時）：收起圖的工具列、「圖標題與樣式」、文字結果，畫面比較乾淨；有圖了再出現。"""
        empty = bool(empty)
        if empty == self._empty:
            return
        self._empty = empty
        try:
            if empty:
                self.head_cv.set_cards([])
                self.card_row.pack_forget()
                self.aux_row.pack_forget()
                self.style_head.pack_forget()
                self.style_bar.pack_forget()
                self.toolbar.pack_forget()
                h = self._txtf.winfo_height()
                if h > T.px(60):
                    self._txt_h = h                     # 使用者拉過文字結果的高度：再出現時一樣高
                self.vpaned.forget(self._txtf)
            else:
                self.style_head.pack(fill="x", pady=(6, 0), before=self.vpaned)
                self._show_card()
                if self._aux_sig:
                    self.aux_row.pack(fill="x", pady=(2, 0), before=self.style_head)
                self.sync_style_open()
                self.toolbar.pack(side="top", fill="x", before=self._host_frame)
                self.vpaned.add_pane(self._txtf, stretch=False, size=getattr(self, "_txt_h", None) or T.px(120),
                                     minsize=T.px(60))
        except tk.TclError:
            pass
        self._sync_simple()

    def _auto_txt_h(self, e=None):
        """v0.94：4K、100% 縮放的視窗很高，文字結果固定 120 px 只看得到兩行（使用者電腦 3862×2110 實際看到的）。
        第一次有高度時照比例放高一點（core.panes.tall_pane）；一般螢幕算出來就是原本的 120，不動。
        只做一次：之後使用者自己拖的高度照他的。"""
        if self._txt_auto or self._empty or (e is not None and e.widget is not self.vpaned):
            return
        try:
            H = self.vpaned.winfo_height()
            if H < T.px(400) or not self._txtf.winfo_manager():
                return                              # 還沒排好（或圖區被收起來）：等下一次
            self._txt_auto = True
            from ..core.panes import tall_pane
            base = T.px(120)
            want = tall_pane(H, base)
            if want > base + 4:
                self.vpaned.set_sash(0, H - want)
                self._txt_h = want
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 樣式列
    def _build_style_bar(self):
        # 平常收起來：這三列約 55 個元件，佔右欄的六成；Windows 上每個元件都是一個小視窗，
        # 切換機台時要一個一個重畫。收起來時切換快很多，要改再按「◐ 圖標題與樣式」打開（所有機台一起）。
        from .canvas_bars import ButtonFlow
        # v0.64：這一列畫在一個 Canvas 上（真的按鈕還在、不排出來）；空白處點一下 = 打開 / 收起圖標題與樣式（整列可點）
        head = ButtonFlow(self, on_blank=self.toggle_style, tip="點空白處打開 / 收起「圖標題與樣式」")
        head.pack(fill="x", pady=(6, 0))
        self.style_btn = head.add(ttk.Button(head, text="", style=f"{self.key}.Small.TButton", command=self.toggle_style))
        # ↺ 回到初始：拖曳過的圖例、峰標註、文字標註回到原位，隱藏的資料重新顯示，縮放回到全部範圍
        self.reset_btn = head.add(ttk.Button(head, text="↺ 回到初始", style=f"{self.key}.Small.TButton",
                                             command=self.reset_all))
        from .params_panel import Tooltip
        Tooltip(self.reset_btn, "這張圖：拖曳過的圖例、峰標註（G、2D…）、文字標註回到原來的位置，"
                                "點掉（隱藏）的資料重新顯示，放大 / 平移回到全部範圍。\n標題、樣式、標註的文字與顏色不會改。")
        # 原始圖（上面那張：原始 + 背景擬合…）收起 / 打開；圖的標題顯示 / 隱藏（頁面接上 raw_cb、title_cb）
        self.raw_cb = None
        self.title_cb = None
        self.raw_btn = head.add(ttk.Button(head, text="▴ 收起原始圖", style=f"{self.key}.Small.TButton",
                                           command=lambda: self.raw_cb and self.raw_cb()))
        self.raw_btn._tip_text = ("原始圖（原始資料和背景擬合、修正前的樣子）收起來：下面分析完的圖放大到整個圖區；再按一下打開。"
                                  "和參數的「顯示原始（修正前）」同一個，可以 Ctrl+Z 復原")
        head.set_visible(self.raw_btn, False)
        self.title_btn = head.add(ttk.Button(head, text="＃ 隱藏標題", style=f"{self.key}.Small.TButton",
                                             command=lambda: self.title_cb and self.title_cb()))
        self.title_btn._tip_text = "圖上的標題（檔名等）隱藏 / 顯示；存圖也照這個（雙擊標題可以改文字）"
        head.set_visible(self.title_btn, False)
        self._reset_snap = None
        self._reset_job = None
        self.style_head = head
        # v0.64：三列畫在一張畫布上（FormFlow）：滑鼠移到哪一組才把那一組真的元件放上去（一次 3–6 個，不是 55 個）
        from .canvas_bars import FormFlow
        bar = FormFlow(self, bg=T.SUBTLE)
        ttk.Style(self).configure(f"Bar.{self.key}.TCheckbutton", background=T.SUBTLE)      # 滑過去時勾選框的底和這一列一樣（以前是一塊白的）
        ttk.Style(self).map(f"Bar.{self.key}.TCheckbutton", background=[("active", T.SUBTLE)])
        self.style_bar = bar
        r0, r1, r2 = (bar.row() for _ in range(3))     # 三列：圖標題 / 圖的大小 / 圖表樣式；窄視窗時每列自動換行

        def lab(parent, text, bold=False, padx=(0, 2)):
            tk.Label(parent, text=text, bg=T.SUBTLE, fg=T.MUTED, font=T.font(9, "bold" if bold else "normal")).pack(
                side="left", padx=padx)
        self._build_title_row(r0, lab)
        # 圖的大小
        g = r1.group()
        lab(g, "圖的大小", True, (2, 6))
        self.size_var = tk.StringVar(value=self.view.get("size_mode", SIZE_MODES[0]))
        self.size_cb = ttk.Combobox(g, textvariable=self.size_var, values=SIZE_MODES, state="readonly", width=15)
        self.size_cb.pack(side="left", pady=3)
        self.w_var = tk.StringVar(value=str(self.view.get("fig_w", 1100)))
        self.h_var = tk.StringVar(value=str(self.view.get("fig_h", 650)))
        g = r1.group()
        lab(g, "寬")
        ew = ttk.Entry(g, textvariable=self.w_var, width=6)
        ew.pack(side="left", pady=3)
        lab(g, "高", padx=(6, 2))
        eh = ttk.Entry(g, textvariable=self.h_var, width=6)
        eh.pack(side="left")
        tk.Label(g, text="px", bg=T.SUBTLE, fg=T.FAINT, font=T.font(9)).pack(side="left", padx=(2, 0))
        self._size_entries = (ew, eh)
        self._size_flow = r1
        self.journal_lab = tk.Label(r1.group(), text="", bg=T.SUBTLE, fg=T.accent(self.key)["text"], font=T.font(9))
        self.journal_lab.pack(side="left", pady=3)
        from .tips import Tooltip
        Tooltip(self.journal_lab, "期刊尺寸：存圖就是這個實際大小（600 dpi 以上、不裁邊），字的 pt 就是印出來的大小，放進論文不用再縮放")
        g = r1.group()
        lab(g, "字體一鍵設定")
        self.font_var = tk.StringVar(value=self.view.get("font", "中"))
        fc = ttk.Combobox(g, textvariable=self.font_var, values=list(FONT_SIZES), state="readonly", width=9)
        fc.pack(side="left", pady=3)
        fc.bind("<<ComboboxSelected>>", lambda e: self._preset())
        g = r1.group()
        lab(g, "圖上的字")
        from ..core.figlang import LANGS
        self.lang_var = tk.StringVar(value=self.view.get("fig_lang", LANGS[0]))
        lc = self.lang_cb = ttk.Combobox(g, textvariable=self.lang_var, values=LANGS, state="readonly", width=8)
        lc.pack(side="left", pady=3)
        lc.bind("<<ComboboxSelected>>", lambda e: self._style_changed())
        from .params_panel import Tooltip as _Tip
        _Tip(lc, "English：標題、軸、圖例都換成英文（論文、投影片用）；介面還是中文。自己打的標題、軸標籤不會被改")
        g = r1.group()
        ttk.Button(g, text="✎ 標題與軸標籤", style=f"{self.key}.Small.TButton", command=self.edit_labels).pack(
            side="left", pady=2)
        # 圖表樣式（格線、各種字體大小）
        g = r2.group()
        lab(g, "圖表樣式", True, (2, 6))
        from ..core import figlook                             # v0.114：清爽／期刊／經典（每一頁共用，存出來的圖一樣）
        self.look_var = tk.StringVar(value=figlook.norm(self.view.get("look")))
        from .look_picker import LookPicker                    # v0.116：一種樣子一張小圖（以前是文字下拉選單）
        self.look_cb = LookPicker(g, figlook.LOOKS, self.look_var, self.set_look, self.key, T.SUBTLE)
        self.look_cb.pack(side="left", pady=3, padx=(0, 10))
        self.grid_var = tk.BooleanVar(value=bool(self.view.get("grid", True)))
        ttk.Checkbutton(g, text="格線", variable=self.grid_var, style=f"Bar.{self.key}.TCheckbutton").pack(side="left",
                                                                                                     pady=3)
        self.size_vars = {}
        base = FONT_SIZES["中"]
        for k, text in STYLE_FIELDS:
            g = r2.group()
            lab(g, text)
            var = tk.StringVar(value=str(self.view.get(k, base[k])))
            sp = ttk.Spinbox(g, from_=5, to=48, increment=1, textvariable=var, width=3, command=self._style_changed)
            sp.pack(side="left", pady=3)
            sp.bind("<Return>", lambda e: self._style_changed())
            sp.bind("<FocusOut>", lambda e: self._style_changed())
            self.size_vars[k] = var
        for v in (self.size_var, self.grid_var):
            v.trace_add("write", lambda *a: self._style_changed())
        for e in (ew, eh):
            e.bind("<Return>", lambda ev: self._style_changed())
            e.bind("<FocusOut>", lambda ev: self._style_changed())
        self.sync_style_open()
        self._sync_journal_lab()

    def toggle_style(self):
        self.view["style_open"] = not self.view.get("style_open", False)
        self.sync_style_open()
        try:
            self.on_view_change_light()
        except Exception:
            pass

    on_view_change_light = staticmethod(lambda: None)    # 頁面設定：只存設定、不重畫

    def sync_style_open(self):
        """樣式列打開 / 收起（所有機台共用同一個設定；其他頁面切換過來時才跟著改）。"""
        is_open = bool(self.view.get("style_open", False))
        self.style_btn.configure(text="▾ 收起圖標題與樣式" if is_open else "◐ 圖標題與樣式（圖的大小、字體、格線）▸")
        if is_open and not self.style_bar.winfo_manager():
            self.style_bar.pack(fill="x", pady=(4, 0), after=self.style_head)
        elif not is_open and self.style_bar.winfo_manager():
            self.style_bar.pack_forget()

    def _build_title_row(self, row, lab):
        """圖標題：新增 / 修改 / 移除；可以用 {日期}{機台}{功能}{檔名}；套用範圍：這個功能 / 這台機台 / 所有圖。"""
        from .fig_tools import PLACEHOLDERS, TITLE_SCOPES
        from .params_panel import Tooltip
        g = row.group()
        lab(g, "圖標題", True, (2, 6))
        self.title_var = tk.StringVar()
        self.title_entry = ttk.Entry(g, textvariable=self.title_var, width=22)
        self.title_entry.pack(side="left", pady=3)
        Tooltip(self.title_entry, "例如「{日期}的{機台}分析圖」→「20261126的Raman分析圖」。空白 = 沒有標題")
        menu = tk.Menu(g, tearoff=False)
        for ph, desc in PLACEHOLDERS:
            menu.add_command(label=f"{ph}　{desc}", command=lambda ph=ph: self._insert_placeholder(ph))
        menu.add_separator()
        for ex in ("{日期}的{機台}分析圖", "{日期} {功能}", "{檔名} — {功能}"):
            menu.add_command(label=f"範例：{ex}", command=lambda ex=ex: self.title_var.set(ex))
        b = ttk.Button(g, text="插入 ▾", width=6, style=f"{self.key}.Small.TButton")
        b.configure(command=lambda: menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height()))
        b.pack(side="left", padx=(4, 0))
        g = row.group()
        lab(g, "範圍")
        self.title_scope = tk.StringVar(value=TITLE_SCOPES[0])
        sc = ttk.Combobox(g, textvariable=self.title_scope, values=TITLE_SCOPES, state="readonly", width=10)
        Tooltip(sc, "只有這張圖 = 這個分析功能；這台機台全部 = 這台機台的所有功能；所有圖 = 所有機台、所有功能")
        sc.pack(side="left", pady=3)
        sc.bind("<<ComboboxSelected>>", lambda e: self._title_changed(now=True))
        g = row.group()
        lab(g, "大小")
        var = tk.StringVar(value=str(self.view.get("suptitle", FONT_SIZES["中"]["suptitle"])))
        sp = ttk.Spinbox(g, from_=6, to=60, increment=1, textvariable=var, width=3, command=self._style_changed)
        sp.pack(side="left", pady=3)
        sp.bind("<Return>", lambda e: self._style_changed())
        sp.bind("<FocusOut>", lambda e: self._style_changed())
        self._title_size_var = var
        self.bold_var = tk.BooleanVar(value=bool(self.view.get("suptitle_bold", True)))
        ttk.Checkbutton(g, text="粗體", variable=self.bold_var, style=f"Bar.{self.key}.TCheckbutton",
                        command=self._style_changed).pack(side="left", padx=(6, 0))
        g = row.group()
        rm = ttk.Button(g, text="✕ 移除", width=6, style=f"{self.key}.Small.TButton", command=self.remove_title)
        rm.pack(side="left", pady=2)
        Tooltip(rm, "依「範圍」移除：只有這張圖、這台機台、或所有圖都不顯示標題")
        self._title_job = None
        self._title_loading = False
        self.title_api = None                 # 頁面設定（存在哪裡、目前是哪一層）
        self.title_var.trace_add("write", lambda *a: self._title_changed())

    def _insert_placeholder(self, ph):
        e = self.title_entry
        try:
            i = e.index("insert")
        except tk.TclError:
            i = "end"
        e.insert(i, ph)
        e.focus_set()

    def _title_changed(self, now=False):
        if self._title_loading or self.title_api is None:
            return
        if self._title_job is not None:
            try:
                self.after_cancel(self._title_job)
            except Exception:
                pass
            self._title_job = None
        if now:
            self._commit_title()
        else:
            self._title_job = self.after(450, self._commit_title)

    def _commit_title(self):
        self._title_job = None
        if self.title_api is None:
            return
        self.title_api.title_set(self.title_scope.get(), self.title_var.get().strip())
        self.restyle()

    def remove_title(self):
        if self.title_api is None:
            return
        scope = self.title_api.title_remove(self.title_scope.get())
        self.sync_title()
        self.restyle()
        self.tools.status(f"已移除標題（{scope}）；要加回來，直接在「圖標題」輸入", "ok")

    def sync_title(self):
        """換功能、畫完圖時：輸入框顯示這張圖目前的標題，以及它是哪個範圍設定的。"""
        if self.title_api is None or (focused(self) is self.title_entry and self._title_job is not None):
            return
        text, scope = self.title_api.title_effective()
        self._title_loading = True
        try:
            if self.title_var.get() != text:
                self.title_var.set(text)
            if scope:
                self.title_scope.set(scope)
        finally:
            self._title_loading = False

    def _preset(self):
        """「一鍵」小 / 中 / 大 / 特大：一次設定所有字體大小。"""
        pre = FONT_SIZES.get(self.font_var.get(), FONT_SIZES["中"])
        self._syncing = True
        try:
            for k, var in self.size_vars.items():
                var.set(str(pre[k]))
            self._title_size_var.set(str(pre["suptitle"]))
        finally:
            self._syncing = False
        self._style_changed()

    def _style_changed(self):
        if getattr(self, "_syncing", False):
            return
        try:
            w = max(300, min(6000, int(float(self.w_var.get()))))
            h = max(200, min(6000, int(float(self.h_var.get()))))
        except ValueError:
            w, h = self.view.get("fig_w", 1100), self.view.get("fig_h", 650)
        sizes = {}
        for k, var in list(self.size_vars.items()) + [("suptitle", self._title_size_var)]:
            try:
                sizes[k] = max(4.0, min(60.0, float(var.get())))
            except ValueError:
                sizes[k] = self.view.get(k, FONT_SIZES["中"][k])
        sizes["suptitle_bold"] = bool(self.bold_var.get())
        mode = self.size_var.get()
        if mode in JOURNAL and self.view.get("size_mode") not in JOURNAL and self.font_var.get() != JOURNAL_FONT:
            self.font_var.set(JOURNAL_FONT)                # 換成期刊尺寸：字體跟著換成 7 pt（還是可以自己改）
            self.view["size_mode"] = mode
            self._sync_journal_lab()
            return self._preset()
        new = dict(size_mode=mode, fig_w=w, fig_h=h, grid=bool(self.grid_var.get()),
                   font=self.font_var.get(), fig_lang=self.lang_var.get(), **sizes)
        self._sync_journal_lab()
        if all(self.view.get(k) == v for k, v in new.items()):
            return
        self.view.update(new)
        self.on_view_change()

    def set_look(self, look):
        """換圖的樣子（清爽／期刊／經典）。期刊沒有格線：換過去時關掉，換回來時打開（之後自己還可以改）。"""
        from ..core import figlook
        look, was = figlook.norm(look), figlook.norm(self.view.get("look"))
        self.look_var.set(look)
        if look == was:
            return
        self.view["look"] = look
        figlook.set_default(look)
        if (look == "期刊") != (was == "期刊"):
            self._syncing = True
            self.grid_var.set(look != "期刊")
            self._syncing = False
            self.view["grid"] = look != "期刊"
        self.on_view_change()

    def _sync_journal_lab(self):
        mm = JOURNAL.get(self.size_var.get())
        try:
            txt = f"＝ {mm[0]:g} × {mm[1]:g} mm" if mm else ""                 # 窄的右欄也放得下
            if self.journal_lab.cget("text") != txt:
                self.journal_lab.configure(text=txt)
                self._size_flow.schedule()                 # 這一組變寬了：重新排（放不下就換到下一行）
            for e in self._size_entries:
                e.state(["disabled"] if mm else ["!disabled"])
        except (tk.TclError, AttributeError):
            pass

    def sync_view(self):
        """另一台機台改了圖的設定 → 這頁跟著更新（不觸發重畫）。"""
        self._syncing = True
        try:
            self.w_var.set(str(self.view.get("fig_w", 1100)))
            self.h_var.set(str(self.view.get("fig_h", 650)))
            from ..core import figlook
            if self.look_var.get() != figlook.norm(self.view.get("look")):
                self.look_var.set(figlook.norm(self.view.get("look")))
            for var, key in ((self.size_var, "size_mode"), (self.font_var, "font"), (self.lang_var, "fig_lang")):
                if var.get() != self.view.get(key):
                    var.set(self.view.get(key))
            if bool(self.grid_var.get()) != bool(self.view.get("grid", True)):
                self.grid_var.set(bool(self.view.get("grid", True)))
            for k, var in list(self.size_vars.items()) + [("suptitle", self._title_size_var)]:
                v = self.view.get(k, FONT_SIZES["中"][k])
                txt = f"{v:g}" if isinstance(v, (int, float)) else str(v)
                if var.get() != txt:
                    var.set(txt)
            if bool(self.bold_var.get()) != bool(self.view.get("suptitle_bold", True)):
                self.bold_var.set(bool(self.view.get("suptitle_bold", True)))
            self.sync_title()
            self._sync_journal_lab()
        finally:
            self._syncing = False

    def style_dict(self):
        base = FONT_SIZES.get(self.view.get("font", "中"), FONT_SIZES["中"])
        return {**base, **{k: self.view[k] for k in base if k in self.view}, "grid": self.view.get("grid", True),
                "suptitle_bold": self.view.get("suptitle_bold", True), "look": self.view.get("look")}

    def edit_labels(self):
        self.tools.edit_labels(self.winfo_toplevel(), self.key, self.restyle)

    RESET_KEYS = ("legend", "hidden", "annot")      # 位置與顯示狀態（不含標題、樣式、標註內容）
    RESET_UNDO_MS = 10000

    def reset_all(self):
        """↺ 回到初始（這張圖）。10 秒內可以按「↶ 復原」回到剛才的樣子。"""
        if self._reset_snap is not None and str(self.reset_btn.cget("text")).startswith("↶"):
            return self.undo_reset()
        import copy
        ov = self.tools.get_ov() or {}
        snap = {k: copy.deepcopy(ov[k]) for k in self.RESET_KEYS if ov.get(k)}
        n_hidden = self.tools.hidden_count()
        n_moved = len((snap.get("legend") or {})) + len((snap.get("annot") or {}))
        self.tools.reset(self.RESET_KEYS)
        self.redraw_request()
        self.fit_view()
        parts = []
        if n_moved:
            parts.append(f"{n_moved} 個圖例 / 標註回到原位")
        if n_hidden:
            parts.append(f"{n_hidden} 條隱藏的資料重新顯示")
        parts.append("縮放回到全部範圍")
        if snap:
            self._reset_snap = snap
            self.reset_btn.configure(text="↶ 復原")
            if self._reset_job is not None:
                self.after_cancel(self._reset_job)
            self._reset_job = self.after(self.RESET_UNDO_MS, self._end_reset_undo)
            self.tools.status("已回到初始：" + "、".join(parts) + "（10 秒內按「↶ 復原」可以還原）", "ok")
        else:
            self.tools.status("已回到初始（沒有移動過的圖例或標註）：縮放回到全部範圍", "ok")
        return n_moved + n_hidden

    reset_legends = reset_all                       # 舊名稱（相容）

    def undo_reset(self):
        snap, self._reset_snap = self._reset_snap, None
        self._end_reset_undo()
        if not snap:
            return 0
        ov = self.tools.get_ov()
        ov.update(snap)
        self.tools.save()
        self.redraw_request()
        self.tools.status("已復原（圖例、標註回到剛才的位置）", "ok")
        return len(snap)

    def _end_reset_undo(self):
        self._reset_job = None
        self._reset_snap = None
        try:
            self.reset_btn.configure(text="↺ 回到初始")
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 版面
    def fixed(self):
        return self.view.get("size_mode") == SIZE_MODES[1] or self.journal() is not None

    def compute_need(self):
        mm = self.journal()
        if mm:                                          # 實際尺寸：英寸 × 圖的 dpi（存圖時英寸不變，pt 就是印出來的大小）
            dpi = float(self.fig.dpi)
            self.need = (int(round(mm[0] / 25.4 * dpi)), int(round(mm[1] / 25.4 * dpi)))
            return
        if self.fixed():
            self.need = (T.px(self.view.get("fig_w", 1100)), T.px(self.view.get("fig_h", 650)))
            return
        rows = cols = 1
        for ax in self.fig.axes:
            ss = ax.get_subplotspec()
            if ss is None:
                continue
            gs = ss.get_topmost_subplotspec().get_gridspec()
            rows, cols = max(rows, gs.nrows), max(cols, gs.ncols)
        self.need = (cols * T.px(PANEL_MIN[0]), rows * T.px(PANEL_MIN[1]))

    def schedule_layout(self):
        if self._layout_job is not None:
            try:
                self.after_cancel(self._layout_job)
            except Exception:
                pass
        self._layout_job = self.after(80, self.layout)

    is_active = staticmethod(lambda: True)       # 頁面設定：這頁是不是目前顯示的那一頁
    _layout_dirty = False

    def on_show(self):
        self.sync_style_open()
        if self._layout_dirty:
            self._layout_dirty = False
            self.schedule_layout()

    def layout(self):
        self._layout_job = None
        if not self.is_active():
            self._layout_dirty = True                # 被蓋住：等切換回來再排版、重畫（不浪費時間畫看不到的圖）
            return
        try:
            aw, ah = int(self.host.winfo_width()), int(self.host.winfo_height())
        except (tk.TclError, ValueError):
            return
        if (aw < 20 or ah < 20) and not self.fixed():
            return                                    # 固定 / 期刊尺寸：圖區再小也要把圖設成那個大小（用捲的看）
        nw, nh = self.need
        if self._card_items and not self._empty and not self.head_cv.cards_shown:
            # 結果卡片佔掉的高度會讓圖變矮：圖區不夠放最小大小時先收起卡片（數字在下面的文字結果裡也有）。
            # 收起後要「加回卡片的高度也放得下」才再顯示，不會一直開開關關。固定大小、期刊尺寸的圖本來就用捲的，不用收。
            ch = self.card_row.winfo_reqheight() + 4          # pack 的 pady=(4, 0)
            shown = bool(self.card_row.winfo_manager())
            squeeze = (ah < nh if shown else ah - ch < nh + T.px(6)) and not self.fixed()
            if squeeze != getattr(self, "_card_squeezed", False):
                self._card_squeezed = squeeze
                self._show_card()
                if shown != bool(self.card_row.winfo_manager()):
                    # 這一次就用收起 / 打開之後的高度排：不用等下一次 <Configure> 再重排、重畫一次（切換頁面比較快）
                    ah = ah + ch if shown else ah - ch
        if self.fixed():
            W, H = nw, nh                 # 固定大小：不拉伸、不壓縮，放不下就捲動
        else:
            # 筆電開 125%、150% 時圖區常常只差一點：縮小一些放進去（看得到整張圖、軸標籤），真的太小才捲動
            W = aw if aw >= nw * SOFT_MIN else max(aw, nw)
            H = ah if ah >= nh * SOFT_MIN else max(ah, nh)
        self.host.itemconfigure(self._win, width=W, height=H)
        self.host.configure(scrollregion=(0, 0, W, H))
        if self._fig_off(W, H):                           # 圖實際的大小被別的事件改掉了（例如解析度調整）：
            self.canvas._last_size = None                 # 不能因為「上次已經設成這個大小」就略過
        self.canvas.resize_to(W, H)
        if self.fixed():                                  # 固定 / 期刊尺寸：之後被別的事件改掉（Mac 偶爾）就改回來
            for job in getattr(self, "_size_jobs", []):
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
            self._size_jobs = [self.after(ms, self._recheck_size) for ms in (300, 1200)]
        for sb, need, kw in ((self.hsb, W > aw, dict(row=1, column=0, sticky="ew")),
                             (self.vsb, H > ah, dict(row=0, column=1, sticky="ns"))):
            if need:
                sb.grid(**kw)
            else:
                sb.grid_remove()
        if W <= aw:
            self.host.xview_moveto(0)
        if H <= ah:
            self.host.yview_moveto(0)

    def _fig_off(self, W, H):
        """圖現在的大小（英寸 × dpi）和要的 W × H pixel 差超過 2 pixel？"""
        try:
            w, h = self.fig.get_size_inches()
            dpi = float(self.fig.dpi)
            return abs(w * dpi - W) > 2 or abs(h * dpi - H) > 2
        except Exception:
            return False

    def _recheck_size(self):
        if not self.fixed() or not self.is_active():
            return
        self.compute_need()
        W, H = self.need
        if self._fig_off(W, H):
            self.canvas._last_size = None
            self.layout()
            self.canvas.draw_idle()

    def _wheel(self, event, horizontal=False, delta=None):
        from .zoom import is_zoom_wheel
        if is_zoom_wheel(event):                 # Ctrl + 滾輪 = 放大縮小圖（zoom.install_mpl_zoom），不捲動
            return
        d = delta if delta is not None else getattr(event, "delta", 0)
        step = -1 if d > 0 else 1
        nw, nh = self.need
        aw, ah = int(self.host.winfo_width() or 0), int(self.host.winfo_height() or 0)
        if horizontal or (nh <= ah and nw > aw):
            if nw > aw:
                self.host.xview_scroll(step * 3, "units")
        elif nh > ah:
            self.host.yview_scroll(step * 3, "units")

    def fit_view(self):
        """工具列的 Home：回到剛畫好時的範圍。"""
        for ax, (xl, yl) in getattr(self, "_home", {}).items():
            if ax in self.fig.axes:
                ax.set_xlim(xl)
                ax.set_ylim(yl)
        self.canvas.draw_idle()

    # ------------------------------------------------------------------ 畫圖
    def begin(self):
        """重畫前：清空圖。"""
        from ..core import figlook
        self.fig.clear()
        figlook.mark(self.fig)                               # 接下來建的字已經是這組字型：畫完不用整張再找一遍
        self.hover.reset()
        self.canvas.relayout()

    def finish(self):
        """畫完後：套樣式、排版、重畫（draw_idle：合併成一次，不會卡住）。"""
        from ..core.plotstyle import apply_style
        apply_style(self.fig, self.style_dict())
        from ..core.qd import fit_legend_room, tidy_legends
        fit_legend_room(self.fig)
        try:
            self.tools.apply()
        except Exception:
            pass
        tidy_legends(self.fig)
        self.sync_title()
        from ..core import figlang                          # 圖上的字：中文 / English（使用者自己打的標題、軸標籤不換）
        try:
            figlang.sync(self.fig, keep=self._own_words(), protect=self.names)
        except Exception:
            pass
        from ..core import figlook                          # 自己打的標籤、換成英文之後：有數學式的字串要用「整串字都有」的字型
        figlook.words(self.fig, self.view.get("look"))
        self.canvas.relayout()
        self._home = {ax: (ax.get_xlim(), ax.get_ylim()) for ax in self.fig.axes}
        self.compute_need()
        self.layout()
        self.canvas.draw_idle()
        try:
            self.toolbar.update()
        except Exception:
            pass

    names = ()                                # 畫的是哪些檔（檔名是中文時不翻）；頁面畫圖時給

    def _own_words(self):
        """使用者自己打的字（圖標題、軸標籤、標註）：換成英文圖時照他打的。"""
        out = []

        def walk(v):
            if isinstance(v, dict):
                for x in v.values():
                    walk(x)
            elif isinstance(v, (list, tuple)):
                for x in v:
                    walk(x)
            elif isinstance(v, str):
                out.append(v)
        walk(self.tools.get_ov() if callable(getattr(self.tools, "get_ov", None)) else {})
        out += [t.get_text() for t in [getattr(self.fig, "_suptitle", None)] if t is not None]
        return out

    # ---------------------------------------------------------------- 「看起來是…」建議（v0.104）
    def set_suggest(self, text, label="", on_use=None, on_close=None):
        """圖上面一列：「看起來是…　[改用「…」]  ✕」。text 空的 = 收起來。用到才建。"""
        row = getattr(self, "sug_row", None)
        if not text:
            if row is not None and row.winfo_manager():
                row.pack_forget()
            return
        if row is None:
            a = T.accent(self.key)
            row = self.sug_row = CardCanvas(self, bg=T.CARD, fill=a["soft"], line=a["soft"], r=10)
            x = ttk.Button(row, text="✕", width=2, style=f"{self.key}.Small.TButton", command=lambda: self._sug_do(1))
            x._tip_text = "這個分析不要再提醒"
            x.pack(side="right", padx=(0, T.px(10)), pady=T.px(8))
            self.sug_btn = ttk.Button(row, text="", style=f"{self.key}.On.TButton", command=lambda: self._sug_do(0))
            self.sug_btn._tip_text = "換成這個分析（左邊隨時可以換回來）"
            self.sug_btn.pack(side="right", padx=(8, 6))
            self.sug_lab = tk.Label(row, bg=row.cget("bg"), fg=a["text"], font=T.font(10, "bold"), anchor="w", justify="left")
            self.sug_lab.pack(side="left", fill="x", expand=True, padx=(T.px(14), 0))
            from .widgets import fit_label
            fit_label(self.sug_lab)
        self._sug = (on_use, on_close)
        self.sug_lab.configure(text=text)
        self.sug_btn.configure(text=label)
        if not row.winfo_manager():
            row.pack(fill="x", pady=(4, 0), after=self._head)

    def _sug_do(self, k):
        fn = self._sug[k]
        self.set_suggest("")
        if fn is not None:
            fn()

    def restyle(self):
        """只改了樣式（字體、格線、大小）：不重新計算。"""
        if self.fig.axes:
            self.finish()
        else:
            self.compute_need()
            self.layout()

    def message(self, title, detail="", kind="info"):
        self.set_answer("", "")                            # 沒有圖：結論那一塊收起來
        self.begin()
        color = {"info": T.MUTED, "warn": T.WARNING, "error": T.ERROR}.get(kind, T.MUTED)
        ty, dy = 0.56, 0.44
        if kind == "info" and title:                       # v0.126：還沒選資料：小圓點底紋和一條示意曲線（以前只有兩行字）
            from ..core import ghost
            ty, dy = ghost.idle(self.fig, self.key, T.TEXT)
        self.fig.text(0.5, ty, title, ha="center", va="center", fontsize=15, color=T.TEXT, weight="bold")
        if detail:
            self.fig.text(0.5, dy, detail, ha="center", va="center", fontsize=10.5, color=color, wrap=True)
        self.need = (0, 0)
        self.layout()
        self.canvas.draw_idle()

    def waiting(self, title, detail=""):
        """正在讀 / 算、還沒有圖可以看：畫圖的骨架（v0.126；以前這時候還寫著「還沒有選資料」）。"""
        from ..core import ghost
        self.set_answer("", "")
        self.begin()
        ghost.waiting(self.fig, self.key, T.TEXT, title, detail)
        self.need = (0, 0)
        self.layout()
        self.canvas.draw_idle()

    def set_fig_buttons(self, raw=None, title=None):
        """raw：None = 這個分析沒有原始圖可以收；True = 原始圖現在顯示；False = 收起來了。
        title：None = 圖上沒有標題；True = 標題顯示中；False = 隱藏了。"""
        try:
            self.style_head.set_visible(self.raw_btn, raw is not None)
            if raw is not None:
                txt = "▴ 收起原始圖" if raw else "▾ 顯示原始圖"
                if str(self.raw_btn.cget("text")) != txt:
                    self.raw_btn.configure(text=txt)
            self.style_head.set_visible(self.title_btn, title is not None)
            if title is not None:
                txt = "＃ 隱藏標題" if title else "＃ 顯示標題"
                if str(self.title_btn.cget("text")) != txt:
                    self.title_btn.configure(text=txt)
        except tk.TclError:
            pass

    def set_header(self, title, sub="", hint="", n=""):
        self.head_cv.set(title, sub, hint, n)

    def header_texts(self):
        """標題、副標題、提示、小標籤（測試、AI 連線看畫面上寫什麼用）。"""
        return self.head_cv.texts()

    def set_trust(self, level="", text=""):
        """「≡ 文字結果」後面標這次的結果有沒有要注意的地方（core/confidence.verdict；"" = 不標）。v0.123"""
        self.text_head.set_badge(text, {"ok": T.SUCCESS, "check": T.WARNING, "none": T.ERROR}.get(level))

    def _warn_lines(self, warnings):
        """提醒太多、太長時先收起來（v0.124）：每則先一行、最多 3 則；點那幾行（或最後的「▾」）看全部。
        文字都在（elide = 不顯示）：搜尋、複製、AI 連線拿到的一樣是完整的。→ 有沒有收東西"""
        warnings, hid = [str(w) for w in warnings], 0
        room = self.text.winfo_width() - T.px(30)
        room = room if room > T.px(120) else T.px(560)
        f = self._warn_font = getattr(self, "_warn_font", None) or tkfont.Font(root=self, font=self.text.cget("font"))
        for i, w in enumerate(warnings):
            full = "⚠ " + w
            if i >= WARN_MOST:
                self.text.insert("end", full + "\n", ("warn", "wmore"))
                hid += 1
                continue
            if "\n" in w or f.measure(full) <= 1.9 * room:                     # 兩行以內照舊
                self.text.insert("end", full + "\n", "warn")
                continue
            cut = len(full)
            while cut > 8 and f.measure(full[:cut]) > room - f.measure("…　▾ 看全部"):
                cut -= max(1, (cut - 8) // 12)
            self.text.insert("end", full[:cut], "warn")
            self.text.insert("end", full[cut:], ("warn", "wmore"))
            self.text.insert("end", "…　▾ 看全部", ("warn", "wmark"))
            self.text.insert("end", "\n", "warn")
            hid += 1
        if len(warnings) > WARN_MOST:
            self.text.insert("end", f"▾ 還有 {len(warnings) - WARN_MOST} 則提醒\n", ("warn", "wmark"))
        if hid:
            self.text.insert("end", "▴ 收起\n", ("warn", "wless"))
        return hid

    def toggle_warnings(self, open_=None):
        """提醒展開 / 收起。"""
        self.warn_open = (not self.warn_open) if open_ is None else bool(open_)
        for tag, hide in (("wmore", not self.warn_open), ("wmark", self.warn_open), ("wless", not self.warn_open)):
            self.text.tag_configure(tag, elide=hide)

    def full_text(self):
        """文字結果的完整內容（提醒全部展開，沒有「▾ 看全部」這種介面的字）。複製、AI 連線用。"""
        s = self.text.get("1.0", "end")
        for m in ("…　▾ 看全部", "▴ 收起\n"):
            s = s.replace(m, "")
        return re.sub(r"▾ 還有 \d+ 則提醒\n", "", s)

    def set_text(self, text, warnings=(), error=None):
        self.set_trust()
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for b in self.text_bars:                     # 新內容：捲軸先收起來（超出的話馬上又排出來）
            b.reset()
        if error:
            self.text.insert("end", error + "\n", "error")
        if warnings:
            self._warn_lines(warnings)
            self.toggle_warnings(self.warn_open)
            self.text.insert("end", "\n")
        self.text.insert("end", text or "")

    def copy_text(self):
        self.clipboard_clear()
        self.clipboard_append(self.full_text())
