"""Magic Tool 主視窗（Tkinter）。

    python -m magic app [檔案或資料夾]

版面：
  頂部     Logo、機台切換（PPMS / SQUID / Raman / Etching）、輸出資料夾、⚙ 設定
  左欄     分析功能（快速檢視 / 參數萃取 / 批次比較）
  中欄     資料（檔案清單或蝕刻紀錄）→ 參數 → 繪圖 / 存圖 / 匯出結果
  右欄     圖（固定大小或填滿視窗，放不下就捲動）→ 文字結果
  底部     狀態列（進度、訊息）

不卡頓的做法：
  ‧ 每台機台一頁，啟動後在空檔先建好；切換只是換頁，不重建也不重畫
  ‧ 每台機台的按鈕顏色在啟動時就設定好樣式，切換時不重新套樣式
  ‧ 讀檔、掃描資料夾、計算都在背景執行緒；結果透過佇列交回主執行緒畫圖
  ‧ 拉動視窗 / 分隔線時，放開或停下來才重新排版、重畫
"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import messagebox, ttk

from .. import __version__
from ..core import gilshare
from ..core import settings as S
from ..core.registry import INSTRUMENTS, LOAD_ERRORS, load_analyses
from . import theme as T
from .page import Page
from .samples_page import COLOR as SAMPLES_COLOR
from .samples_page import KEY as SAMPLES
from .samples_page import SamplePage
from .widgets import FilmStrip, NavBar, Paned, auto_wrap, card, grab_active, tknum

# 特別的頁面（不是 INSTRUMENTS 裡的機台）：key → (標題, 副標, 主色)；頁面類別第一次用到才載入（啟動比較快）
FLAKE, AFM = "Flake", "AFM"
SPECIAL = {SAMPLES: ("樣品", "製程紀錄", SAMPLES_COLOR), FLAKE: ("Flake 定位", "對位、電極設計", "#0891b2"),
           AFM: ("AFM", "影像、厚度", "#b45309")}
WARM_AFTER_MS = 2500      # 開軟體、頁面都建好後多久開始「暖身」還沒顯示過的頁面
WARM_STEP_MS = 600        # 一次暖身一欄，中間隔多久
PREBUILD_IDLE_S = 1.5         # 使用者停下來這麼久才在背景建下一頁
PREBUILD_IDLE_HEAVY_S = 4.0   # 建很久的頁（Flake 1.5 秒、AFM 0.6 秒）等久一點
PREBUILD_HEAVY = ("Flake", "AFM")
PREBUILD_PART_MS = 40      # v0.99：同一頁的下一段中間隔多久
PREBUILD_STEP_MS = 200    # 開軟體後一頁一頁建好其他頁，中間隔多久（讓畫面有空回應）


def _trace_note(text, dt):
    """開軟體的前 20 秒：記進 logs/startup.log（startup_trace.py）。"""
    try:
        from . import startup_trace
        tr = startup_trace.current()
        if tr is not None:
            tr.note(text, dt)
    except Exception:
        pass


WIDE_FROM = 2200        # 三欄的總寬度超過這麼多（× 介面縮放）才算「很寬」
WIDE_MAX = 1.6          # 左欄、中欄最多放大到預設的 1.6 倍（再多表格也用不到，圖要留地方）


def wide_sashes(total, left, mid):
    """很寬的視窗第一次開（沒拖過分隔線）：左欄、中欄照視窗寬度等比例放大，最多 WIDE_MAX 倍 → 兩條分隔線的位置；
    不夠寬 → None（照原本的預設）。left / mid 是預設寬度（已經乘過介面縮放）。"""
    base = T.px(WIDE_FROM)
    if not total or total <= base:
        return None
    k = min(total / base, WIDE_MAX)
    lw, mw = int(left * k), int(mid * k)
    return [lw, lw + mw]


DEMO_FIRST = {"PPMS": "synthetic_300K_2K_300K.dat", "SQUID": "synthetic_In_MT_ZFC_FC.dat", "Raman": "synthetic_monolayer.txt"}


def sash_untouched(saved, left, mid, tol=28):
    """存起來的兩條分隔線位置是不是就是預設的（左欄 left、中欄 mid；外框、間距算進容許誤差）。"""
    try:
        s0, s1 = float(saved[0]), float(saved[1])
    except (TypeError, ValueError, IndexError):
        return False
    return abs(s0 - left) <= tol and abs((s1 - s0) - mid) <= tol


def page_class(key):
    if key == SAMPLES:
        return SamplePage
    if key == FLAKE:
        from .flake_page import FlakePage
        return FlakePage
    if key == AFM:
        from .afm_page import AfmPage
        return AfmPage
    return None


def all_keys(favs=()):
    """上面切換列的順序：製程（樣品、Flake 定位、紀錄類機台）→ 量測（AFM、其他機台）。
    v0.54：favs = 常用頁（右鍵「★ 設為常用頁」），排在各組最前面。"""
    fab = [SAMPLES, FLAKE] + [k for k in INSTRUMENTS if INSTRUMENTS[k].source == "records"]
    meas = [AFM] + [k for k in INSTRUMENTS if INSTRUMENTS[k].source != "records"]
    favs = [k for k in favs or () if k in fab or k in meas]
    if favs:
        fab = [k for k in favs if k in fab] + [k for k in fab if k not in favs]
        meas = [k for k in favs if k in meas] + [k for k in meas if k not in favs]
    return fab, meas

VIEW_DEFAULTS = dict(size_mode="填滿視窗", fig_w=1100, fig_h=650, grid=True, font="中",
                     xlabel=12, ylabel=12, cbar=12, ticks=10, legend=8, title=11, suptitle=15,
                     suptitle_bold=True, fig_title="", style_open=False, fig_lang="中文")


# ---------------------------------------------------------------------------
# tkinter 的 StringVar 等變數如果在背景執行緒被回收（Python 的循環回收剛好在背景執行緒跑），
# 回收時會呼叫 Tcl：沒有在跑 mainloop 時每個變數卡 1 秒再出錯，有在跑時也要等主執行緒。
# 改成：背景執行緒只記下名字，主執行緒下次輪詢時再刪。
# ---------------------------------------------------------------------------
_VAR_TRASH = []
_VAR_LOCK = threading.Lock()


def _install_safe_variable_del():
    if getattr(tk.Variable, "_magic_safe_del", False):
        return
    orig = tk.Variable.__del__

    def safe_del(self):
        if threading.current_thread() is threading.main_thread():
            orig(self)
            return
        t = getattr(self, "_tk", None)
        if t is None:
            return
        with _VAR_LOCK:
            _VAR_TRASH.append((t, self._name, list(self._tclCommands or [])))
        self._tk = None
        self._tclCommands = None

    tk.Variable.__del__ = safe_del
    tk.Variable._magic_safe_del = True


def _install_safe_destroy():
    """元件被刪掉時，把它還沒執行的 after / after_idle 一起取消。

    tkinter 刪元件時會刪掉它註冊的 Tcl 指令，但已經排好的 after 還在；之後如果有新的函式剛好用到同一個記憶體位址，
    指令名稱一樣（位址 + 函式名稱，例如「…lambda」），那個 after 就會呼叫到不相干的函式（「missing 1 required positional
    argument: 'e'」）。頁面會常常重建小元件（例如屬性欄），所以統一在這裡處理。"""
    if getattr(tk.Misc, "_magic_safe_destroy", False):
        return
    orig = tk.Misc.destroy

    def destroy(self):
        try:
            _cancel_own_afters(self)
        except Exception:                 # 取消 after 只是保險：任何意外都不能讓「刪元件」本身失敗
            pass
        orig(self)

    def _cancel_own_afters(self):
        cmds = self._tclCommands
        if not cmds:
            return
        try:
            pending = self.tk.splitlist(self.tk.call("after", "info"))
        except tk.TclError:
            return
        if not pending:
            return
        names = {str(c) for c in cmds}
        for aid in pending:
            try:
                # 別的程式（例如 matplotlib 的提示框）排的 after，script 可能是 Tcl 物件（不能放進 set 比對）→ 先轉成字
                script = str(self.tk.splitlist(self.tk.call("after", "info", aid))[0])
            except (tk.TclError, IndexError, TypeError):
                continue
            if script in names:
                try:
                    self.tk.call("after", "cancel", aid)
                except tk.TclError:
                    pass

    tk.Misc.destroy = destroy
    tk.Misc._magic_safe_destroy = True


def drain_variable_trash():
    """在主執行緒刪掉背景執行緒回收的 Tcl 變數。"""
    if not _VAR_TRASH:
        return 0
    with _VAR_LOCK:
        items = _VAR_TRASH[:]
        del _VAR_TRASH[:]
    for t, name, cmds in items:
        try:
            if t.getboolean(t.call("info", "exists", name)):
                t.globalunsetvar(name)
            for c in cmds:
                t.deletecommand(c)
        except Exception:
            pass
    return len(items)


def monitors(root):
    """每個螢幕的工作區（扣掉工作列）[(x0, y0, x1, y1)]，主螢幕在前。Windows 用系統的；其他只回整個螢幕。"""
    out = []
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from ctypes import wintypes

            class _MI(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            u32 = ctypes.windll.user32
            proto = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                                       ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

            def cb(hm, hdc, rc, lp):
                mi = _MI()
                mi.cbSize = ctypes.sizeof(_MI)
                if u32.GetMonitorInfoW(hm, ctypes.byref(mi)):
                    r = mi.rcWork
                    item = (r.left, r.top, r.right, r.bottom)
                    if mi.dwFlags & 1:                     # 主螢幕
                        out.insert(0, item)
                    else:
                        out.append(item)
                return 1
            u32.EnumDisplayMonitors(None, None, proto(cb), 0)
        except Exception:                                  # noqa: BLE001 - 拿不到就當一個螢幕
            out = []
    if not out:
        try:
            out = [(0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 40)]
        except tk.TclError:
            out = [(0, 0, 1280, 760)]
    return out


def _set_outer(win, x0, y0, x1, y1):
    """把視窗（含標題列、邊框）放進 (x0, y0)–(x1, y1)。Tk 的 geometry 是內容的大小，要扣掉標題列和邊框。"""
    try:
        win.update_idletasks()
        bx = max(win.winfo_rootx() - win.winfo_x(), 0)
        by = max(win.winfo_rooty() - win.winfo_y(), 0)
    except tk.TclError:
        bx = by = 0
    w = max(int(x1 - x0 - 2 * bx), 200)
    h = max(int(y1 - y0 - by - bx), 200)
    try:
        win.geometry(f"{w}x{h}+{int(x0)}+{int(y0)}")
    except tk.TclError:
        pass


def _onscreen_geo(geo, root):
    """上次的視窗位置還在螢幕上嗎（拔掉第二個螢幕後會跑到看不到的地方）：在的話照用，不在 → None（重新放）。"""
    import re
    m = re.match(r"^(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)$", str(geo or ""))
    if not m:
        return None
    w, x, y = int(m.group(1)), int(m.group(3).lstrip("+")), int(m.group(4).lstrip("+"))
    try:
        vx, vy = root.winfo_vrootx(), root.winfo_vrooty()
        vw, vh = max(root.winfo_vrootwidth(), root.winfo_screenwidth()), max(root.winfo_vrootheight(),
                                                                             root.winfo_screenheight())
    except tk.TclError:
        return geo
    if x + w < vx + 80 or x > vx + vw - 80 or y < vy - 20 or y > vy + vh - 80:
        return None
    return geo


def min_window(sw, sh):
    """主視窗最小大小：100% 時 1100×680，介面縮放（125%、150%）時跟著放大（不超過螢幕）。"""
    return min(T.px_min(1100), sw - 40), min(T.px_min(680), sh - 80)


def default_window(sw, sh):
    """主視窗開啟時的大小。"""
    return min(T.px(1600), sw - 40), min(T.px(940), sh - 80)



def _offline_mode():
    """離線模式開著嗎（v0.64：同一台電腦的 Yeep 軟體共用的 network.json；core/offline.mode）。"""
    from ..core import offline as OF
    return OF.mode()

class App:
    UPDATE_INTERVAL_MS = 30 * 60 * 1000

    def __init__(self, root, open_path=None, check_updates=True, start=None, hold=False):
        _install_safe_variable_del()
        _install_safe_destroy()
        from . import mpl_dpi                         # 螢幕縮放 125%、150%：圖跟畫布一樣大（不會右邊、下面被切掉）
        mpl_dpi.install()
        from . import cjk_wrap                        # 中英混排的換行：不會在空白處斷開、第一行只剩幾個字
        cjk_wrap.install_tk()
        self.root = root
        # v0.54：start = "journal"（捷徑「Magic Tool 研究日誌」）：直接開樣品頁的日誌，其他頁等切過去才建立（開起來比較快）
        self.start = start
        self._light = start == "journal"
        self.prompts = check_updates                 # 一般使用（不是自我測試）：可以跳出「接上蝕刻紀錄表單」之類的提示
        self._sheet_prompted = False
        # 每個小視窗（精靈、編修、對話框）第一次出現時，裡面的長文字設成放不下就換行
        root.bind_class("Toplevel", "<Map>", self._wrap_toplevel, add="+")
        from . import caret                           # v0.64：點進輸入框時游標放在最後（全部的輸入框一次套用）
        caret.install(root)
        from . import combo_find                      # v0.126：下拉選單點開後打字就會跳過去
        combo_find.install(root, lambda t: self.status(t))
        self.dead = False
        # v0.115.0：hold = 啟動程式：視窗畫出來之前背景工作先排隊（不跟畫面搶），畫好後 start_background() 才開始
        self._go = threading.Event()
        self._libs = "" if hold else "done"          # 背景載入 scipy：""（還沒）→ "loading" → "done"
        if not hold:
            self._go.set()
        self.settings = S.load_settings()
        self.state = S.load_gui_state()
        if self.state.get("ui_mode") not in ("簡單", "完整"):     # v0.68.0：第一次用 → ☆ 簡單；原本在用、自我測試 → ☰ 完整
            fresh = len([k for k in self.state if not str(k).startswith("ui_")]) <= 2 and self.prompts
            self.state["ui_mode"] = "簡單" if fresh else "完整"
            self._show_home_first = fresh                 # v0.104：第一次用 → 先看首頁「今天想做什麼？」
        from ..core import offline as _OF                 # v0.64：離線模式只存在共用的 network.json（舊的設定搬過去）
        _OF.migrate_mode(self.state)
        self._team_applied = self._apply_team_file() if self.prompts else False
        saved_view = dict(self.state.get("view", {}))
        if "xlabel" not in saved_view:              # 0.2 以前只有「字體 小 / 中 / 大」
            from .figure_panel import FONT_SIZES
            saved_view.update(FONT_SIZES.get(saved_view.get("font", "中"), FONT_SIZES["中"]))
        self.view = {**VIEW_DEFAULTS, **saved_view}
        from ..core import figlook as _FL
        _FL.set_default(self.view.get("look"))                   # v0.114：圖的樣子（清爽／期刊／經典）用的字型
        from ..core import figlang
        figlang.set_lang(self.view.get("fig_lang"))
        self.state["view"] = self.view
        self.analyses = load_analyses()
        from ..raman.edits import EditStore
        self.raman_edits = EditStore()               # Raman 橡皮擦、手動背景（只影響顯示，原始檔不變）
        self.queue = queue.Queue()
        # 舊電腦模式：背景工作少開一條（不跟畫面搶 CPU）、滑鼠讀值少更新幾次、照片用小一點（設定 → 效能與清理）
        self.low_power = bool(self.state.get("low_power"))
        self.executor = ThreadPoolExecutor(max_workers=2 if self.low_power else 3, thread_name_prefix="magic")
        if self.low_power:
            from . import hover
            hover.THROTTLE_S = 0.06
        from .. import readers as _readers
        _readers.set_budget(100 if self.low_power else 300)      # 讀過的檔案快取（每一頁共用）的上限
        from ..core import plotstyle as _ps
        _ps.set_palette(self.state.get("palette"))                # 多條曲線的配色（預設色盲友善）
        self.pages = {}
        self._partial = {}                      # v0.99：建到一半的頁面 {頁: 頁面}（stepbuild.py；建完才放進 pages）
        self.current = None
        self.main_page = None                 # v0.64：主視窗現在顯示的那一頁（Flake 在自己的視窗，不算）
        self.timings = []
        self._save_job = None
        self._open_path = None
        self._log_lock = threading.Lock()

        T.set_accents(INSTRUMENTS)
        for k, (_, _, col) in SPECIAL.items():
            T.ACCENTS[k] = T.page_accent(k, col)
        self.style = ttk.Style(root)
        T.setup_all(self.style, list(INSTRUMENTS) + list(SPECIAL), first=self._first_page())   # 其他頁的樣式等建那一頁時再做
        from . import tips                               # 滑鼠停在按鈕上 0.5 秒：說明這個按鈕做什麼
        tips.install(root, self)
        from . import widgets as _W                      # v0.40：記住每一頁的分隔位置
        _W.SASH_STORE = self.state.setdefault("sashes", {})
        _W.SASH_SAVE = self.save_state_soon
        from . import motion                             # v0.40：小動畫（舊電腦模式關掉）
        motion.set_enabled(not self.low_power)
        motion.install(root)
        self._tour = None
        self._dlg_tour = None
        root.title(f"Magic Tool {'研究日誌' if self._light else '實驗分析'}　v{__version__}" +
                   ("　（試用 pending：還沒發佈，改的設定不會留下）" if os.environ.get("MAGIC_TRIAL") else "") +
                   ("　（範例：全部是合成資料，關掉就刪除）" if os.environ.get("MAGIC_STORY") else ""))
        try:
            sw, sh = int(root.winfo_screenwidth()), int(root.winfo_screenheight())
        except Exception:
            sw, sh = 1920, 1080
        root.geometry("%dx%d" % default_window(sw, sh))
        root.minsize(*min_window(sw, sh))           # 介面縮放（125%、150%）時最小視窗跟著放大，版面比例不變
        root.configure(bg=T.BG)
        self._build()
        from .offline_sync import OfflineSync          # v0.63：待送清單、離線模式（右上角「☁ 3 筆待送」）
        self.offline = OfflineSync(self)
        self._last_input = time.monotonic()
        root.bind_all("<KeyPress>", self._note_input, add="+")       # 使用者正在用時不要暖身頁面
        root.bind_all("<ButtonPress>", self._note_input, add="+")
        root.bind_all("<B1-Motion>", self._note_input, add="+")      # v0.40：拖曳中也算「正在用」
        root.bind_all("<ButtonRelease>", self._note_input, add="+")
        root.bind_all("<ButtonPress>", self._click_window, add="+")   # v0.64：點了 Flake 視窗 / 主視窗 → 現在操作那一頁
        from .ai_link import AILink                      # ✱ AI 連線（預設關閉；勾了「下次自動打開」才會打開）
        self.ai = AILink(self)
        root.after(1200, self.ai.restore)
        # v0.65.0：別的 Yeep 軟體傳來的訊息（帶樣品編號打開、新版發佈）：打開時、視窗回到前面時看一次收件匣（不輪詢）
        root.after(1500, self._check_inbox)
        root.bind("<FocusIn>", lambda e: e.widget is root and self._check_inbox(), add="+")
        root.bind("<FocusIn>", lambda e: e.widget is root and self.root.after_idle(self._refresh_guide), add="+")   # v0.87：回到主視窗 → 提示列講主視窗這一頁
        keys = self.keys()
        key = self._first_page()
        if key == FLAKE:                                   # v0.64：Flake 在自己的視窗：主視窗先放上次的機台頁
            mk = self.state.get("main_instrument")
            self.switch(mk if mk in keys and mk != FLAKE else next(iter(INSTRUMENTS)))
        self.switch(key)
        root.after(40, self._poll)
        if self._light:
            root.after(300, lambda: self.dead or self.page(SAMPLES).open_journal())
        else:
            root.after(400, self._prebuild)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(2500, self._tell_last_crash)
        root.bind("<F5>", lambda e: self._f5(e))
        mods = ("Control", "Command") if sys.platform == "darwin" else ("Control",)   # macOS 用 ⌘
        for mod in mods:
            root.bind(f"<{mod}-s>", lambda e: self._shortcut("存圖", e))
            root.bind(f"<{mod}-e>", lambda e: self._shortcut("匯出結果", e))
            root.bind(f"<{mod}-k>", lambda e: self.open_finder())
        root.bind("<F1>", lambda e: self.open_finder())
        root.bind("<F11>", lambda e: self.toggle_focus())            # v0.111：只看圖
        self.drop_ready = False
        root.after(900, self._install_drop)                          # v0.111：把檔案拖進視窗（Windows）
        for mod in mods:
            root.bind(f"<{mod}-Shift-C>", lambda e: self._copy_figure(e))
        from . import hotkeys as HK                        # v0.47：自己幫按鈕加的快捷鍵（⚙ 設定 → 快捷鍵）
        HK.install(self)
        for mod in mods:                                   # 復原 / 重做：交給現在這一頁（參數、AFM 的線和框、Flake 的設計）
            root.bind(f"<{mod}-z>", lambda e: self.undo_key(e))
            root.bind(f"<{mod}-y>", lambda e: self.undo_key(e, redo=True))
            root.bind(f"<{mod}-Z>", lambda e: self.undo_key(e, redo=True))       # Ctrl+Shift+Z
        for i, k in enumerate(INSTRUMENTS, 1):
            for mod in mods:
                root.bind(f"<{mod}-Key-{i}>", lambda e, k=k: self.segment.select(k))
        root.bind("<Control-Tab>", self.switch_back)                 # v0.54：Ctrl+Tab = 回到上一頁（最近用過）
        for mod in mods:
            root.bind(f"<{mod}-Key-0>", lambda e: self.segment.select(SAMPLES))      # Ctrl+0 = 樣品
            root.bind(f"<{mod}-Key-{len(INSTRUMENTS) + 1}>", lambda e: self.segment.select(FLAKE))
            root.bind(f"<{mod}-Key-{len(INSTRUMENTS) + 2}>", lambda e: self.segment.select(AFM))
        self._mirror_keys()                                 # v0.64：Flake 視窗也有同樣的快捷鍵
        from . import dialog_owner                          # v0.64：在 Flake 視窗開的小視窗掛在 Flake 視窗上
        dialog_owner.install(self)
        if LOAD_ERRORS:
            root.after(800, self._show_load_errors)
        if open_path:
            root.after(300, lambda: self.open_path(open_path))
        if check_updates:
            if self.state.get("auto_update_check", True) and not _offline_mode():   # 離線模式：不連網
                root.after(3000, self.check_update)
            root.after(4500, self.check_pending)
            root.after(self.UPDATE_INTERVAL_MS, self._periodic_update)
        root.after(900, self._maybe_recover)
        root.after(6000, self._sweep_temp)               # 清掉以前當掉 / 測試中斷留下、超過兩天的暫存（magic_*）
        root.after(2000, self._heartbeat)                # v0.54：讓收更新知道還有 Magic Tool 開著（量流暢度前請你先關掉）
        if self.prompts:
            if getattr(self, "_show_home_first", False):
                root.after(250, self.show_home)           # 第一次開：先讓他用，「舊電腦模式」下次再問
            else:
                root.after(9000, self._maybe_old_pc)
        root.after(1500, self._maybe_whats_new)
        from .stallwatch import StallWatch               # 卡頓紀錄（畫面停住超過 1 秒 → logs/stall.log）
        self.stallwatch = StallWatch(root, S.log_dir() / "stall.log", page=lambda: self.state.get("instrument", ""),
                                     version=__version__)

    def undo_key(self, e=None, redo=False):
        """Ctrl+Z / Ctrl+Y：現在這一頁的復原、重做。打字框（文字區）自己的復原優先。"""
        try:
            w = self.root.focus_get()
            if w is not None and w.winfo_class() == "Text" and str(w.cget("state")) != "disabled":
                return None
        except (tk.TclError, KeyError):
            pass
        page = self.page_of_event(e)                     # v0.64：在 Flake 視窗按 → Flake；在主視窗按 → 主視窗那一頁
        fn = getattr(page, "redo" if redo else "undo", None)
        if not callable(fn):
            self.status("這一頁沒有可以復原的", "warn")
            return "break"
        fn()
        return "break"

    # ================================================================== 提示：搜尋、導覽、提示列
    # ------------------------------------------------------------------ v0.68.0：☆ 簡單 / ☰ 完整
    def ui_simple(self):
        """簡單模式（使用者 2026-12-18，和 LowTempAnalysis v2.78.0 一樣）：圖上方不顯示「輔助：」、↺ 回到初始，
        參數的進階設定收起來；第一次用的人、學弟妹看得懂。完整 = 原本的全部。"""
        return (getattr(self, "state", None) or {}).get("ui_mode") == "簡單"

    def _mode_text(self):
        return "☆ 簡單" if self.ui_simple() else "☰ 完整"

    def set_ui_mode(self, mode):
        self.state["ui_mode"] = "簡單" if mode == "簡單" else "完整"
        self.save_state_soon()
        self.apply_ui_mode()
        self.status("☆ 簡單模式：用白話說結論，只留常用的按鈕和設定" if self.ui_simple()
                    else "☰ 完整模式：全部的按鈕和參數")
        return self.state["ui_mode"]

    def apply_ui_mode(self):
        simple = self.ui_simple()
        try:
            self.mode_btn.configure(text=self._mode_text()[:1] if self._head_compact else self._mode_text())
        except (tk.TclError, AttributeError):
            pass
        for p in list(self.pages.values()):
            fp = getattr(p, "right", None)
            if hasattr(p, "apply_ui_mode"):
                p.apply_ui_mode(simple)
            elif fp is not None and hasattr(fp, "apply_ui_mode"):
                fp.apply_ui_mode(simple)
            if simple:
                for panel in (getattr(p, "param_panels", None) or {}).values():
                    if getattr(panel, "adv_open", False):
                        try:
                            panel.toggle_adv(False)
                        except Exception:
                            pass
            if hasattr(p, "show_aux"):
                p.show_aux()

    def open_finder(self, new=False):
        """⌕ 我想要…（F1 / Ctrl+K）：打幾個字找功能。"""
        from .finder import Finder
        old = getattr(self, "_finder", None)
        try:
            if old is not None and old.winfo_exists():
                old.destroy()
        except tk.TclError:
            pass
        self._finder = Finder(self, new=new)
        return self._finder

    def start_tour(self, key=None, demo=None):
        """▶ 帶我走一次：照這一頁的步驟一步一步亮起要按的按鈕。demo=None：沒有資料時問要不要先載入範例。"""
        from . import guide
        from .guidebar import Tour, demo_for
        key = key or getattr(self.current, "key", None)
        if not key or not guide.STEPS.get(key):
            self.status("這一頁還沒有導覽：滑鼠停在按鈕上會說明它做什麼；F1 可以找功能", "warn")
            return None
        if getattr(self.current, "key", None) != key:
            self.segment.select(key)
        if self._tour is not None:
            try:
                self._tour.finish()
            except tk.TclError:
                pass
        d = demo_for(self, key)
        if d is not None:
            if demo is None:
                demo = messagebox.askyesno("帶我走一次", d[0] + "\n\n（選「否」就用你目前的資料走一次）", parent=self.root)
            if demo:
                try:
                    d[1]()
                except Exception as e:
                    self.status(f"範例資料載入失敗：{e}", "error")
        self._tour = Tour(self, key)
        return self._tour

    def start_card_tour(self, key, title):
        """說明卡片的「▶ 帶我走一次」：一步一步亮起這張卡片講的功能要按、要看的地方（說明視窗先關掉，不擋畫面）。"""
        from .card_tours import steps_for
        from .guidebar import Tour
        steps = steps_for(key, title)
        if not steps:
            self.status(f"「{title}」還沒有導覽", "warn")
            return None
        win = getattr(self, "_help_win", None)
        try:
            if win is not None and win.winfo_exists():
                win.destroy()
        except tk.TclError:
            pass
        if getattr(self.current, "key", None) != key:
            self.segment.select(key)
        for t in (self._dlg_tour, self._tour):
            try:
                if t is not None:
                    t.finish()
            except tk.TclError:
                pass
        self._dlg_tour = None
        self._tour = Tour(self, key, ctx=self.page(key), steps=list(steps), label=f"▶ {title}")
        return self._tour

    def start_align_tour(self):
        """Flake 對位一點一點帶（◎）：頁面的導覽正在走的話先收起來，對位走完再回來。"""
        from . import guide
        if getattr(self.current, "key", None) != FLAKE:
            self.segment.select(FLAKE)
        return self.start_dialog_tour(None, FLAKE, ctx=self.page(FLAKE), steps=guide.FLAKE_ALIGN_STEPS,
                                      label="◎ 一步一步帶我對位")

    def start_dialog_tour(self, host, key, ctx=None, steps=None, label="▶ 帶我走一次"):
        """小視窗（蝕刻精靈、匯出 PPT）裡面的導覽。頁面的導覽正在走的話：先收起來，小視窗的走完再回來。"""
        from .guidebar import Tour
        old = getattr(self, "_dlg_tour", None)
        if old is not None:
            try:
                old.finish()
            except tk.TclError:
                pass
        parent = self._tour
        try:
            if parent is not None and parent.winfo_exists():
                parent.withdraw()
            else:
                parent = None
        except tk.TclError:
            parent = None
        self._dlg_tour = Tour(self, key, host=host, parent=parent, ctx=ctx, steps=steps, label=label)
        return self._dlg_tour

    def dialog_opened(self, host, key, button=None):
        """小視窗打開時：頁面的導覽正走到這裡 → 接著在小視窗裡帶；第一次打開 → 閃一下「▶ 帶我走一次」。"""
        from . import guide, tips
        t = self._tour
        try:
            if t is not None and t.winfo_exists() and t.key == guide.DIALOG_PAGE.get(key):
                return self.start_dialog_tour(host, key)
        except tk.TclError:
            pass
        seen = self.state.setdefault("seen_dialogs", [])
        if key not in seen:
            seen.append(key)
            self.save_state_soon()
            if button is not None and self.prompts:      # 自動測試時不閃（會跟量動畫流暢度的時間重疊）
                tips.flash(button)
        return None

    def _refresh_guide(self):
        gb = getattr(self, "guide_bar", None)
        if gb is not None and not self.dead:
            try:
                gb.refresh()
            except tk.TclError:
                pass

    def on_used(self):
        """按過一個按鈕（tips.mark_used）：提示列可能要打勾、新功能不再標「新」。"""
        if not self.dead:
            self.root.after_idle(self._refresh_guide)

    def show_guide_bar(self, on=True):
        self.state["guide_bar"] = bool(on)
        self.save_state_soon()
        if on and not self.guide_bar.winfo_manager():
            self.guide_bar.pack(fill="x", padx=10, pady=(6, 0), before=self.body)
            self.guide_bar.refresh(force=True)
        elif not on and self.guide_bar.winfo_manager():
            self.guide_bar.pack_forget()
        gbtn = getattr(self, "guide_btn", None)
        if gbtn is not None:
            if on and gbtn.winfo_manager():
                gbtn.pack_forget()
            elif not on and not gbtn.winfo_manager():
                gbtn.pack(side="right", padx=(6, 0), after=self.net_lab)

    def _f5(self, e=None):
        page = self.page_of_event(e)
        if page is not None:
            page.plot()

    def _copy_figure(self, e=None):
        """Ctrl+Shift+C：複製現在這一頁的圖。"""
        page = self.page_of_event(e)
        fn = getattr(page, "copy_figure", None)
        if fn is not None:
            fn()
        else:                                                 # AFM、樣品、Flake：有自己的存圖，還沒有直接複製
            self.status("這一頁的圖還不能直接複製：請用這一頁的「存圖」", "warn")
        return "break"

    # ---------------------------------------------------------------- 只看圖（v0.111.0）
    focus_on = False
    _focus_sash = None

    def toggle_focus(self, on=None):
        """只看右邊那一欄（圖）：左欄、中欄收起來，圖變大；再叫一次回來（F11、圖上面的 ⤢）。切到別頁會自動回來。→ 現在是不是只看圖。"""
        home = getattr(self, "home", None)
        on = (not self.focus_on) if on is None else bool(on)
        if on == self.focus_on or (on and home is not None and home.shown):
            return self.focus_on
        pw = self.paned
        try:
            panes = [self.root.nametowidget(p) for p in pw.panes()]
            if on:
                self._focus_sash = [pw.get_sash(0), pw.get_sash(1)]
                for p in panes[:2]:
                    pw.paneconfigure(p, hide=True)
            else:
                for p in panes[:2]:
                    pw.paneconfigure(p, hide=False)
                pw.update_idletasks()
                want = list(self._focus_sash or ())
                for i in reversed(range(len(want))):          # 右邊那條先放、每放一條就排一次：先放左邊的，小視窗時會被 Tk 擠到別的位置
                    if want[i] and abs(pw.get_sash(i) - want[i]) > 2:   # Tk 自己放回原位的就不要再動
                        pw.set_sash(i, want[i], auto=True)
                        pw.update_idletasks()
        except tk.TclError:
            return self.focus_on
        self.focus_on = on
        self._focus_text(on)
        for pg in list(self.pages.values()):
            tb = getattr(getattr(pg, "right", None), "toolbar", None)
            if tb is not None and hasattr(tb, "set_focus"):
                tb.set_focus(on)
        if on:
            self.status("只看圖：再按一次 F11（或圖上面的 ⤢）把左邊兩欄拿回來")
            from . import tips
            tips.mark_used(self, scope="App", label="只看圖")
        else:
            self.status("左邊兩欄回來了")
        return on

    def _focus_text(self, on):
        """只看圖的時候，圖下面的「文字結果」縮到最小（留標題和一行），高度也讓給圖；回來時放回原本的高度。"""
        vp = getattr(getattr(self.current, "right", None), "vpaned", None)
        try:
            if on and vp is not None and vp.winfo_ismapped():
                # 記「文字結果有多高」，不是分隔線的位置：右欄變寬、變窄時上面的結果卡片會換行，整塊的高度跟著變
                self._focus_txt = (vp, vp.winfo_height() - vp.get_sash(0))
                self.root.update_idletasks()
                vp.set_sash(0, vp.winfo_height(), auto=True)  # 放到最下面：會停在文字結果的最小高度
            elif not on and getattr(self, "_focus_txt", None):
                old, h = self._focus_txt
                self._focus_txt = None

                def put():
                    try:
                        if not self.focus_on and old.winfo_exists():
                            pos = old.winfo_height() - h
                            if pos > 0 and abs(old.get_sash(0) - pos) > 2:
                                old.set_sash(0, pos, auto=True)
                    except tk.TclError:
                        pass
                put()
                for ms in (200, 600):                        # 右欄變回原本的寬度、卡片重新換行之後再對一次
                    self.root.after(ms, put)
        except tk.TclError:
            self._focus_txt = None

    def _shortcut(self, label, e=None):
        """Ctrl+S（存圖）、Ctrl+E（匯出結果）：跟按按鈕一樣，也記成用過。"""
        page = self.page_of_event(e)
        if page is None:
            return
        (page.save_figure if label == "存圖" else page.export)()
        from . import tips
        tips.mark_used(self, scope=getattr(page, "key", ""), label=label)

    def _maybe_old_pc(self):
        """CPU 2 核以下、記憶體 4 GB 以下，或切換頁面很慢：問一次要不要開「舊電腦模式」。"""
        if self.dead or self.low_power or self.state.get("low_power_asked"):
            return None
        from ..core import machine
        inf = machine.info()
        why = machine.is_old_pc(inf, getattr(self, "last_switch_ms", None))
        if not why:
            return None
        return self.suggest_low_power(why)

    def suggest_low_power(self, why):
        from .notes_dialog import NotesDialog
        self.state["low_power_asked"] = True
        self.save_state_soon()
        dlg = NotesDialog(self.root, "舊電腦模式", "這台電腦的效能比較吃緊，要開「舊電腦模式」嗎？",
                          [("偵測到", "", list(why)),
                           ("開了以後", "", ["背景工作少開一條，不跟畫面搶 CPU", "Flake 定位的照片在畫面上用小一點的版本（對位還是用原尺寸）",
                                         "滑鼠移到圖上的讀值少更新幾次", "隨時可以在「⚙ 設定 → 效能與清理」關掉"])],
                          buttons=(("開啟（重新開啟後生效）", "yes"), ("不用", "no")), prefix="",
                          on_done=lambda a: self._low_power_answer(a))
        return dlg

    def _low_power_answer(self, answer):
        if answer == "yes":
            self.state["low_power"] = True
            self.save_state_soon()
            self.status("已開啟舊電腦模式：重新開啟軟體後完全生效（⚙ 設定 → 效能與清理 可以關掉）", "ok")

    # ================================================================== 沒存檔就結束的工作
    def _maybe_recover(self):
        """上次沒有存檔就結束了（閃退、停電、直接關視窗）：問要不要把自動暫存的工作放回來。"""
        if self.dead:
            return
        from ..core import autosave
        recs = autosave.pending()
        if not recs:
            return None
        return self.show_recover(recs)

    def show_recover(self, recs):
        from ..core import autosave
        from .notes_dialog import NotesDialog
        entries = []
        for r in recs:
            m = r.get("meta") or {}
            lines = []
            if r.get("kind") == "flake":
                lines.append((f"樣品 {m['sample']}　" if m.get("sample") else "") + (m.get("name") or ""))
                lines.append(f"{m.get('flakes', 0)} 片 flake、{m.get('arrays', 0)} 組 contact、{m.get('photos', 0)} 張照片")
            elif m.get("dialog") == "step":
                lines.append(f"樣品 {m.get('sample', '')}　{m.get('title', '')}")
                if m.get("notes_len"):
                    lines.append(f"備註 {m['notes_len']} 個字")
            elif m.get("dialog") == "result":
                lines.append(f"樣品 {m.get('sample', '')}")
            elif m.get("dialog") == "etch":
                lines.append(m.get("title", "") + (f"　材料 {m['material']}" if m.get("material") else ""))
                lines.append(f"填了 {m.get('filled', 0)} 個量測值")
            elif m.get("dialog") == "raman_material":
                lines.append(f"Raman 材料資料庫：{m.get('title', '')}")
            elif m.get("dialog") == "journal_note":
                lines.append(f"研究日誌：{m.get('title', '')}")
                if m.get("notes_len"):
                    lines.append(f"寫了 {m['notes_len']} 個字")
            elif m.get("dialog") == "note":
                lines.append(f"{m.get('page', '')}　{m.get('title', '')}")
                if m.get("notes_len"):
                    lines.append(f"寫了 {m['notes_len']} 個字")
            entries.append((autosave.label(r.get("kind")), f"自動暫存於 {r.get('saved_at', '')}", lines))
        dlg = NotesDialog(self.root, "復原沒存檔的工作", "上次沒有存檔就結束了（可能是閃退、停電或直接關掉視窗）。要把自動暫存的內容放回來嗎？",
                          entries, buttons=(("復原", "yes"), ("刪除暫存", "no"), ("稍後再說", "later")),
                          on_done=lambda a: self._recover_answer(recs, a), prefix="",
                          foot="「稍後再說」：暫存留著，下次開啟再問；「刪除暫存」之後就救不回來了。")
        self._recover_dlg = dlg
        return dlg

    def _recover_answer(self, recs, answer):
        from ..core import autosave
        self._recover_dlg = None
        for r in recs:
            kind = r.get("kind")
            if answer == "no":
                autosave.clear(kind)
            elif answer == "yes" and kind == "flake":
                self.segment.select(FLAKE)
                self.page(FLAKE).recover(r)
            elif answer == "yes" and (r.get("meta") or {}).get("dialog") in ("step", "result"):
                self._recover_dialog(r)
            elif answer == "yes" and (r.get("meta") or {}).get("dialog") == "etch":
                self._recover_etch(r)
            elif answer == "yes" and (r.get("meta") or {}).get("dialog") == "note":
                self._recover_note(r)
            elif answer == "yes" and (r.get("meta") or {}).get("dialog") == "journal_note":
                self._recover_journal_note(r)
            elif answer == "yes" and (r.get("meta") or {}).get("dialog") == "raman_material":
                self.segment.select("Raman")
                self.page("Raman").open_material_db(draft=r.get("payload"), draft_kind=kind)

    def _recover_journal_note(self, r):
        """研究日誌的筆記寫到一半：打開日誌、放回寫的內容（改舊的那一筆找得到就接著改，找不到就當新的）。"""
        sp = self.page("Samples")
        jw = sp.open_journal()
        old_id = (r.get("meta") or {}).get("old_id") or ""
        old = next((e for e in sp.journal.all() if e.get("id") == old_id), None) if old_id else None
        from .journal_window import NoteDialog
        return NoteDialog(jw, old, draft=r.get("payload"), draft_kind=r.get("kind"))

    def _recover_note(self, r):
        """分析筆記寫到一半：打開同一份筆記，放回寫的內容（還要按「加入筆記」才會存）。"""
        from .analysis_notes import open_notes, page_title
        m = r.get("meta") or {}
        key = m.get("page") or ""
        ctx = {"key": key, "title": page_title(key) if key else "", "folder": m.get("folder", ""), "analysis": "",
               "files": [], "params": {}, "fig": None}
        return open_notes(self, ctx, draft=r.get("payload"), draft_kind=r.get("kind"))

    def open_notes(self):
        """✎ 筆記：這個資料夾（這一頁）的分析筆記。"""
        from .analysis_notes import open_notes
        return open_notes(self)

    def _recover_etch(self, r, tries=0):
        """蝕刻紀錄填到一半：切到 Etching、等紀錄讀好（修改模式要找那一筆），再打開精靈放回數字。"""
        if self.dead:
            return None
        if getattr(self.current, "key", None) != "Etching":
            self.segment.select("Etching")
        panel = self.page("Etching").data
        if (r.get("meta") or {}).get("edit_rid") and panel.df is None and tries < 50:
            self.root.after(300, lambda: self._recover_etch(r, tries + 1))
            return None
        return panel.recover_draft(r)

    def _recover_dialog(self, r, tries=0):
        """樣品步驟、結果的編輯視窗：等樣品清單讀好，再把視窗打開、放回暫存的內容。"""
        if self.dead:
            return None
        if getattr(self.current, "key", None) != "Samples":
            self.segment.select("Samples")
        sp = self.page("Samples")
        if not (sp.lib and sp.lib.samples):
            if tries < 60:
                self.root.after(300, lambda: self._recover_dialog(r, tries + 1))
            else:
                self.status("樣品清單還沒讀好：暫存先留著，下次開啟再問", "warn")
            return None
        return sp.recover_draft(r)

    # ================================================================== 版面
    def _build(self):
        h = tk.Frame(self.root, bg=T.HEADER)
        h.pack(fill="x")
        logo = tk.Frame(h, bg=T.HEADER)
        logo.pack(side="left", padx=(16, 18), pady=8)
        self._logo_img = None
        try:
            self._logo_img = tk.PhotoImage(file=os.path.join(str(S.TOOL_ROOT), "assets", "icon_40.png"))
            tk.Label(logo, image=self._logo_img, bg=T.HEADER).pack(side="left", padx=(0, 10))
        except Exception:
            tk.Label(logo, text="✦", bg=T.HEADER, fg="#5eead4", font=T.font(20, "bold")).pack(side="left", padx=(0, 8))
        tt = tk.Frame(logo, bg=T.HEADER)
        tt.pack(side="left")
        tk.Label(tt, text="Magic Tool", bg=T.HEADER, fg=T.HEADER_TEXT, font=T.font(15, "bold")).pack(anchor="w")
        tk.Label(tt, text=f"實驗分析　v{__version__}", bg=T.HEADER, fg=T.HEADER_MUTED, font=T.font(9)).pack(anchor="w")
        self._logo = logo
        for w_ in [logo, tt] + list(logo.winfo_children()) + list(tt.winfo_children()):     # 按圖示、名字 = 回首頁
            w_.configure(cursor="hand2")
            w_.bind("<Button-1>", lambda e: self.show_home())
            w_._tip_text = "回首頁「今天想做什麼？」：選一個檔案自動認、六件常做的事"
        self.film = None
        self.segment = self._make_nav(h)
        self.segment.pack(side="left", padx=10, pady=(8, 7), after=logo)
        if T.FILM:                                           # 「薄膜」外觀：標題列下面一條干涉色帶
            self.film = FilmStrip(h, self.segment)
            self.film.pack(side="bottom", fill="x", before=logo)
            self.film.attach(self.segment)
        self.set_btn = ttk.Button(h, text="⚙ 設定", style="Header.TButton", command=self.open_settings)
        self.set_btn.pack(side="right", padx=(6, 14))
        self.out_btn = ttk.Button(h, text="⇱ 輸出資料夾", style="Header.TButton",
                                  command=lambda: self.open_folder(S.output_root(self.settings)))
        self.out_btn.pack(side="right")
        self.note_btn = ttk.Button(h, text="✎ 筆記", style="Header.TButton", command=self.open_notes)
        self.note_btn.pack(side="right", padx=(0, 6))
        self.mode_btn = ttk.Button(h, text=self._mode_text(), style="Header.TButton",   # v0.68.0：☆ 簡單 / ☰ 完整
                                   command=lambda: self.set_ui_mode("完整" if self.ui_simple() else "簡單"))
        self.mode_btn.pack(side="right", padx=(0, 6))
        self.mode_btn._tip_label = "☆ 簡單 / ☰ 完整"
        self.out_btn._tip_label = "⇱ 輸出資料夾"              # 視窗窄時只顯示 ⇱：說明、導覽、功能搜尋還是認得完整的名字
        self.set_btn._tip_label = "⚙ 設定"
        self.note_btn._tip_label = "✎ 筆記"
        self.header = h
        self._head_compact = False
        h.bind("<Configure>", lambda e: self.root.after_idle(self._fit_header), add="+")
        self.update_btn = ttk.Button(h, text="", style="Header.TButton", command=self.check_update_manual)
        # 「下一步」提示列（每一頁的基本流程、⌕ 我想要…、▶ 帶我走一次）
        from .guidebar import GuideBar
        self.guide_bar = GuideBar(self, self.root)
        if self.state.get("guide_bar", True):
            self.guide_bar.pack(fill="x", padx=10, pady=(6, 0))

        body = tk.Frame(self.root, bg=T.BG)
        body.pack(fill="both", expand=True, padx=10, pady=(6, 4))
        self.body = body
        self.pend_bar = None                         # 「有新版本待發佈」提示列（開發資料夾才會出現）
        pw = Paned(body, orient="horizontal")
        pw.pack(fill="both", expand=True)
        self.paned = pw
        # v0.64：整頁寬的頁面（Flake 定位）放在自己的視窗（flake_win）：主視窗切機台時完全不用碰 Flake 的 130 個元件，
        # Flake 也不用每次重新排版（視窗一直留著；關掉只是藏起來）。可以放在旁邊或另一個螢幕，和主視窗並排看。
        if self._winsys() == "aqua":
            # Mac：Flake 還是蓋在主視窗的三欄上面（以前的做法）。Mac 上藏著的第二個視窗會讓 Tk 一直收到系統事件、
            # 畫面一直沒空（雲端 Mac 一開軟體就判定停不下來），而且使用者用 Windows
            self.flake_win = None
            self._flake_geo_job = None
            self.full_host = tk.Frame(body, bg=T.BG)
            self.full_host.rowconfigure(0, weight=1)
            self.full_host.columnconfigure(0, weight=1)
        else:
            self._build_flake_win()
        hosts = []
        for size, minsize, stretch in ((T.px(290), T.px(230), False), (T.px(470), T.px(380), False),
                                       (None, T.px(420), True)):
            outer, inner = card(pw, pad=10)
            outer.pack_propagate(False)                      # 三欄的大小由分隔線決定：換頁時外框不用跟著內容重算、重畫（Windows 上每次切頁少約 2 ms）
            inner.rowconfigure(0, weight=1)
            inner.columnconfigure(0, weight=1)
            pw.add_pane(outer, stretch=stretch, size=size, minsize=minsize)
            hosts.append(inner)
        self.left_host, self.mid_host, self.right_host = hosts
        self.root.after(300, self._restore_sash)

        sb = self.status_bar = tk.Frame(self.root, bg=T.BG)
        sb.pack(side="bottom", fill="x", padx=12, pady=(0, 6), before=body)   # 先排：視窗再矮狀態列也不會被擠掉
        self.status_dot = tk.Label(sb, text="●", bg=T.BG, fg=T.SUCCESS, font=T.font(9), width=2)
        self.status_dot.pack(side="left")
        self.status_var = tk.StringVar(value="準備好了")
        self.status_lab = tk.Label(sb, textvariable=self.status_var, bg=T.BG, fg=T.MUTED, font=T.font(9), anchor="w")
        self.net_lab = tk.Label(sb, text="☁", bg=T.BG, fg=T.MUTED, font=T.font(9), cursor="hand2")   # 常駐：已連線 / 離線 / 待同步
        self.net_lab.pack(side="right", padx=(6, 0))
        # v0.71：提示列收起來後，狀態列右邊多一顆「? 提示列」，按一下再打開（以前只能從 ⚙ 設定打開）。
        # 放狀態列不放標題列：標題列多一顆按鈕，1366 寬的螢幕上面的分頁就要縮成只剩標題
        self.guide_btn = ttk.Button(sb, text="? 提示列", style="Neutral.Small.TButton", command=lambda: self.show_guide_bar(True))
        self.guide_btn._tip_text = "? 提示列：打開「第幾步、下一步做什麼」那一列（▶ 帶我走一次、⌕ 我想要…）"
        if not self.state.get("guide_bar", True):
            self.guide_btn.pack(side="right", padx=(6, 0), after=self.net_lab)
        self.net_lab.bind("<Button-1>", lambda e: getattr(self, "offline", None) and self.offline.open_dialog())
        self.status_lab.pack(side="left", fill="x", expand=True, padx=(4, 0))
        # v0.64：長訊息被切掉時，滑鼠停上去看全文；點一下列出最近 30 則訊息
        from . import status_history as SH
        from .tips import Tooltip
        self.status_log = SH.History()
        self.status_lab.configure(cursor="hand2")
        Tooltip(self.status_lab, SH.tip_text(""))
        self.status_lab.bind("<Button-1>", lambda e: self.open_status_log())
        for seq in ("<Button-3>", "<Button-2>") if sys.platform == "darwin" else ("<Button-3>",):
            self.status_lab.bind(seq, lambda e: SH.open_menu(self, e))       # v0.79：複製診斷、設定搬家
        self.status_dot.bind("<Button-1>", lambda e: self.open_status_log())
        self._status_dlg = None
        self.open_btn = ttk.Button(sb, text="開啟資料夾", style="Neutral.Small.TButton")
        self.busy_lab = tk.Label(sb, text="", bg=T.BG, fg=T.MUTED, font=T.font(9))
        self.busy_bar = ttk.Progressbar(sb, length=T.px(160), mode="determinate", maximum=1.0)

    # ================================================================== v0.54：常用頁、最近用過
    def favs(self):
        return [k for k in self.state.get("fav_pages") or [] if isinstance(k, str)]

    def _nav_groups(self):
        names = {k: (k, i.title, i.sub) for k, i in INSTRUMENTS.items()}
        names.update({k: (k, t, sub) for k, (t, sub, _) in SPECIAL.items()})
        favs = set(self.favs())
        fab, meas = all_keys(self.favs())

        def item(k):
            k_, t, sub = names[k]
            return (k_, ("★ " + t) if k in favs else t, sub)
        return [("製程", [item(k) for k in fab]), ("量測", [item(k) for k in meas])]

    def _make_nav(self, h):
        nav = NavBar(h, self._nav_groups(), self.switch, bg=T.HEADER_2, on_menu=self.nav_menu)
        nav.reselect = self._nav_reselect
        return nav

    def nav_menu(self, key, event=None):
        """切換列上按右鍵：★ 設為常用頁（排在那一組最前面）／最近用過的頁面。"""
        m = tk.Menu(self.root, tearoff=0)
        fav = key in self.favs()
        title = SPECIAL[key][0] if key in SPECIAL else INSTRUMENTS[key].title
        m.add_command(label=("☆ 取消常用頁" if fav else "★ 設為常用頁（排在最前面）") + f"：{title}",
                      command=lambda: self.toggle_fav(key))
        rec = [k for k in self.state.get("recent_pages") or [] if k in self.keys() and k != self.state.get("instrument")]
        if rec:
            m.add_separator()
            m.add_command(label="最近用過（Ctrl+Tab 回到上一頁）", state="disabled")
            for k in rec[:5]:
                t = SPECIAL[k][0] if k in SPECIAL else INSTRUMENTS[k].title
                m.add_command(label=f"   {t}", command=lambda k=k: self.segment.select(k))
        if event is not None:
            try:
                m.tk_popup(event.x_root, event.y_root)
            finally:
                m.grab_release()
        return m

    def toggle_fav(self, key):
        favs = self.favs()
        favs = [k for k in favs if k != key] if key in favs else favs + [key]
        self.state["fav_pages"] = favs
        self.save_state_soon()
        self._rebuild_nav()
        return favs

    def _rebuild_nav(self):
        cur = self.state.get("instrument")
        old = self.segment
        new = self._make_nav(self.header)
        new.pack(side="left", padx=10, pady=(8, 7), after=self._logo)
        old.destroy()
        self.segment = new
        if self.film is not None:
            self.film.attach(new)
        if self._head_compact:
            new.compact(True)
        if cur in self.keys():
            new.select(cur, notify=False)
        if getattr(getattr(self, "current", None), "full", False):
            self._nav_follow_main()
        self.root.after_idle(self._fit_header)

    def _note_recent(self, key):
        rec = [key] + [k for k in self.state.get("recent_pages") or [] if k != key]
        self.state["recent_pages"] = rec[:8]

    def switch_back(self, event=None):
        """Ctrl+Tab：回到上一頁。在小視窗裡的分頁（Notebook）上按的不算。"""
        w = getattr(event, "widget", None)
        try:
            if w is not None and (w.winfo_class() == "TNotebook" or not self.is_main_top(w.winfo_toplevel())):
                return None
        except (tk.TclError, AttributeError):
            pass
        rec = [k for k in self.state.get("recent_pages") or [] if k in self.keys()]
        if len(rec) < 2:
            return None
        self.segment.select(rec[1])
        return "break"

    def _heartbeat(self):
        if self.dead:
            return
        try:
            from .. import updater as _U
            _U.heartbeat_write()
        except Exception:
            pass
        self.root.after(20000, self._heartbeat)

    def _restore_sash(self):
        saved = [p for p in self.state.get("sash", [])[:2] if p]
        if len(saved) == 2 and sash_untouched(saved, T.px(290), T.px(470)):
            saved = []                              # 存的就是預設位置（關掉時都會存）= 沒拖過
        if not saved:                               # v0.85：還沒拖過分隔線、視窗又很寬（4K）：左欄、中欄預設給寬一點
            try:
                pos = wide_sashes(self.paned.winfo_width(), T.px(290), T.px(470))
            except tk.TclError:
                pos = None
            for i, x in enumerate(pos or ()):
                self.paned.set_sash(i, x)
            return
        for i, pos in enumerate(self.state.get("sash", [])[:2]):
            if pos:
                self.paned.set_sash(i, pos)

    # ================================================================== 頁面
    def keys(self):
        fab, meas = all_keys()
        return fab + meas

    @staticmethod
    def _padx_of(w):
        """pack 的左右間距加起來（padx 可能是 10 或 (6, 14)；Python 3.9 的 Tk 可能回傳 Tcl_Obj）。"""
        try:
            px = w.pack_info().get("padx", 0)
        except tk.TclError:
            return 0
        parts = px if isinstance(px, (tuple, list)) else str(px).split()
        nums = [int(tknum(v)) for v in parts] or [0]
        return nums[0] * 2 if len(nums) == 1 else nums[0] + nums[1]

    def _fit_header(self):
        """視窗窄（或介面縮放）時：切換列只留標題、右上角按鈕只留圖示，不會被切掉。"""
        h = self.header
        try:
            w = h.winfo_width()
        except tk.TclError:
            return
        if w <= 1:
            return
        need = sum(c.winfo_reqwidth() + self._padx_of(c) for c in h.pack_slaves()) + T.px(8)   # v0.71：左右的間距也算進去
        if not self._head_compact and need > w:
            self._full_need = need
            self._head_compact = True
            self.segment.compact(True)
            self.set_btn.configure(text="⚙")
            self.out_btn.configure(text="⇱")
            self.note_btn.configure(text="✎")
            self.mode_btn.configure(text=self._mode_text()[:1])
            if getattr(self, "offline", None) is not None:
                self.offline.refresh()
        elif self._head_compact and w >= getattr(self, "_full_need", 10 ** 6):
            self._head_compact = False
            self.segment.compact(False)
            self.set_btn.configure(text="⚙ 設定")
            self.out_btn.configure(text="⇱ 輸出資料夾")
            self.note_btn.configure(text="✎ 筆記")
            self.mode_btn.configure(text=self._mode_text())
            if getattr(self, "offline", None) is not None:
                self.offline.refresh()

    def _show_full(self, on):
        """Mac：整頁寬的頁面（Flake）蓋在三欄上面（三欄不收起來：切回來時不用重新排整個三欄）。"""
        if on == getattr(self, "_full_shown", False):
            return
        self._full_shown = on
        if on:
            self.full_host.place(in_=self.paned, x=0, y=0, relwidth=1, relheight=1)
            self.full_host.lift()
        else:
            self.full_host.place_forget()

    # ------------------------------------------------------------------ v0.64：Flake 定位的獨立視窗
    def _build_flake_win(self):
        fw = tk.Toplevel(self.root, bg=T.BG)
        fw.withdraw()
        fw._is_flake_win = True
        fw._show = lambda: self.switch(FLAKE)               # 導覽、功能搜尋要指 Flake 裡的東西：先把視窗拉出來（tips.reveal）
        fw.title(f"Flake 定位 — Magic Tool v{__version__}")
        fw.protocol("WM_DELETE_WINDOW", self.hide_flake)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        fw.minsize(*min_window(sw, sh))
        # 先給固定的大小：沒給的話藏著的視窗會跟著內容要的大小變，會換行的字（cjk_wrap）跟著變窄、再變窄…一直重排停不下來（雲端 Mac）
        fw.geometry("%dx%d" % default_window(sw, sh))
        self.flake_win = fw
        if getattr(self, "drop_ready", False):                # v0.111：這個視窗也可以把設計檔、照片拖進來（Windows）
            from . import dropfiles as DF
            DF.install(fw, lambda ps: self.drop_paths(ps, flake=True))
        self._flake_geo_job = None
        # 藏著的時候 full_host 不排進視窗（和以前一樣完全不排版）：Mac 上藏著的視窗大小不固定，
        # 會換行的字（cjk_wrap）跟著變、一直重排停不下來；打開時才 pack
        self.full_host = tk.Frame(fw, bg=T.BG)
        self.full_host.rowconfigure(0, weight=1)
        self.full_host.columnconfigure(0, weight=1)
        fw.bind("<Configure>", lambda e: self._flake_geo_soon() if e.widget is fw else None, add="+")

    def is_main_top(self, top):
        """主視窗或 Flake 定位視窗（快捷鍵、復原在這兩個視窗都要能用；其他小視窗不搶它的鍵）。"""
        return top is self.root or top is getattr(self, "flake_win", None)

    def page_of_event(self, e=None):
        """按鍵 / 滑鼠是在哪個視窗：Flake 視窗 → Flake 頁；主視窗 → 主視窗現在那一頁（沒有事件 → 現在這一頁）。"""
        w = getattr(e, "widget", None)
        try:
            top = w.winfo_toplevel() if w is not None and not isinstance(w, str) else None
        except (tk.TclError, KeyError, AttributeError):
            top = None
        fl = self.pages.get(FLAKE) if isinstance(getattr(self, "pages", None), dict) else None
        if top is not None and top is getattr(self, "flake_win", None) and fl is not None:
            return fl
        if fl is not None and w is not None and str(w).startswith(str(self.full_host) + "."):   # Mac：Flake 在主視窗裡
            return fl
        if top is self.root and getattr(self, "main_page", None) is not None:
            return self.main_page
        return self.current

    def flake_shown(self):
        fw = getattr(self, "flake_win", None)
        if fw is None and hasattr(self, "full_host"):                 # Mac：蓋在主視窗上面的那一層
            return bool(getattr(self, "_full_shown", False))
        try:
            return fw is not None and str(fw.state()) != "withdrawn"
        except tk.TclError:
            return False

    def _show_flake_win(self):
        """打開 / 拉到最前面。第一次照上次的位置大小（沒有的話放在主視窗上面一點點的位置、一樣大）。"""
        fw = self.flake_win
        t0 = time.perf_counter()
        if fw is None:                                             # Mac：蓋在三欄上面
            self._show_full(True)
            self.last_raise_ms = (time.perf_counter() - t0) * 1000
            return
        try:
            st = str(fw.state())
        except tk.TclError:
            st = "withdrawn"
        if st == "iconic":                                         # 縮到工作列：還原
            fw.deiconify()
        elif st == "withdrawn":
            if not self.full_host.winfo_manager():
                self.full_host.pack(fill="both", expand=True, padx=10, pady=(6, 4))
            geo = _onscreen_geo(self.state.get("flake_geo"), self.root)
            if not geo:
                try:
                    geo = "%dx%d+%d+%d" % (self.root.winfo_width(), self.root.winfo_height(),
                                           self.root.winfo_rootx() + 30, max(self.root.winfo_rooty() - 10, 0))
                except tk.TclError:
                    geo = None
            if geo:
                try:
                    fw.geometry(geo)
                except tk.TclError:
                    pass
            fw.deiconify()
        try:
            fw.lift()
            fw.focus_set()
        except tk.TclError:
            pass
        self.last_raise_ms = (time.perf_counter() - t0) * 1000

    def place_side_by_side(self):
        """⇆ 並排：有第二個螢幕 → Flake 視窗放到主視窗沒在的那個螢幕（填滿工作區）；
        只有一個螢幕 → 主視窗左半、Flake 右半（太窄就各自用最小寬度，會疊一點）。→ 說明（狀態列也會寫）"""
        fw = self.flake_win
        if fw is None:
            msg = "這台電腦的 Flake 在主視窗裡（不用並排）"
            self.status(msg, "info")
            return msg
        if not self.flake_shown():
            self._show_flake_win()
        try:
            for w in (self.root, fw):
                if str(w.state()) == "zoomed":
                    w.state("normal")
            self.root.update_idletasks()
        except tk.TclError:
            pass
        mons = monitors(self.root)
        rx, ry = self.root.winfo_rootx() + self.root.winfo_width() // 2, self.root.winfo_rooty() + 20
        home = next((m for m in mons if m[0] <= rx < m[2] and m[1] <= ry < m[3]), mons[0])
        others = [m for m in mons if m is not home]
        if others:
            ox = min(others, key=lambda m: abs((m[0] + m[2]) / 2 - rx))
            _set_outer(fw, *ox)
            msg = "Flake 視窗放到另一個螢幕了"
        else:
            x0, y0, x1, y1 = home
            mid = (x0 + x1) // 2
            left_w = max(mid - x0, self.root.minsize()[0])          # 太窄：各自用最小寬度，Flake 疊在主視窗上面一點
            right_w = max(x1 - mid, fw.minsize()[0])
            _set_outer(self.root, x0, y0, x0 + left_w, y1)
            _set_outer(fw, x1 - right_w, y0, x1, y1)
            msg = "主視窗放左邊、Flake 放右邊" + ("（螢幕太窄，兩邊有疊一點）" if left_w + right_w > x1 - x0 else "")
        try:
            fw.lift()
        except tk.TclError:
            pass
        self.root.after(300, self._flake_geo_save)
        self.status(msg, "ok")
        return msg

    def _flake_geo_soon(self):
        if self._flake_geo_job is None and not self.dead:
            self._flake_geo_job = self.root.after(800, self._flake_geo_save)

    def _flake_geo_save(self):
        self._flake_geo_job = None
        if self.flake_win is not None and self.flake_shown():
            try:
                self.state["flake_geo"] = self.flake_win.geometry()
            except tk.TclError:
                return
            self.save_state_soon()

    def hide_flake(self):
        """Flake 視窗的 ✕：藏起來（設計、照片都還在；再按「Flake 定位」馬上回來）。"""
        self._flake_geo_save()
        if self.flake_win is None:
            fl = self.pages.get(FLAKE)
            if fl is not None and self.current is fl and getattr(self, "main_page", None) is not None:
                self.switch(self.main_page.key)
            return
        try:
            self.flake_win.withdraw()
            self.full_host.pack_forget()                    # 藏著的時候不排版（見 _build_flake_win）
        except tk.TclError:
            pass
        fl = self.pages.get(FLAKE)
        if fl is not None and self.current is fl:
            mp = getattr(self, "main_page", None)
            if mp is not None:
                self._set_active(mp)

    def _set_active(self, page):
        """現在操作的是哪一頁（主視窗那一頁 / Flake 視窗）：切換列亮哪個、快捷鍵和復原給誰。"""
        if page is None or page is self.current:
            return
        self.current = page
        key = getattr(page, "key", None)
        try:
            if key and self.segment.buttons[self.segment.active][0] != key:
                self.segment.select(key, notify=False)
        except (tk.TclError, AttributeError, IndexError, KeyError):
            pass
        self.show_busy(getattr(page, "busy", None))
        self.root.after_idle(self._refresh_guide)

    def _click_window(self, e):
        """點了哪個視窗的內容：Flake 視窗 → 現在操作 Flake；主視窗的三欄 → 現在操作主視窗那一頁。"""
        w = getattr(e, "widget", None)
        if w is None or isinstance(w, str) or self.flake_win is None or not self.flake_shown():
            return
        try:
            top = w.winfo_toplevel()
        except (tk.TclError, KeyError):
            return
        fl = self.pages.get(FLAKE)
        if top is self.flake_win and fl is not None:
            self._set_active(fl)
        elif top is self.root and str(w).startswith(str(self.paned)) and getattr(self, "main_page", None) is not None:
            self._set_active(self.main_page)

    def _mirror_keys(self):
        """主視窗的快捷鍵（F5、Ctrl+S、Ctrl+Z、Ctrl+數字…）Flake 視窗也要有（Tk 的按鍵綁定是一個視窗一個）。"""
        fw = getattr(self, "flake_win", None)
        if fw is None:
            return
        for seq in self.root.bind():
            if any(x in seq for x in ("Destroy", "Configure", "Map", "Focus", "Button", "Motion", "Enter", "Leave")):
                continue
            try:
                fw.bind(seq, self.root.bind(seq))
            except tk.TclError:
                pass

    def _first_page(self):
        """開軟體時先顯示哪一頁：上次那一頁（研究日誌模式 = 樣品）。"""
        key = self.state.get("instrument")
        return SAMPLES if self._light else key if key in self.keys() else next(iter(INSTRUMENTS))

    def _new_page(self, key, **kw):
        T.need_style(key)
        cls = page_class(key)
        return cls(self, **kw) if cls is not None else Page(self, INSTRUMENTS[key], self.analyses.get(key, []), **kw)

    def page(self, key):
        p = self.pages.get(key)
        if p is None:
            p = self._partial.pop(key, None)
            if p is not None:
                p.finish_build()                   # 背景建到一半就點過來：剩下的當場建完
            else:
                p = self._new_page(key)
            self.pages[key] = p
            # （試過四頁疊在一起用 tkraise 切換：Windows 會連被蓋住的頁面一起重畫，反而慢一倍，所以不用）
            for f in p.frames():
                f._tip_scope = key                 # 按鈕說明（tips.py）照這一頁的 TIPS 找
                f.grid(row=0, column=0, sticky="nsew")
                f.grid_remove()
                auto_wrap(f, 12)           # 文字放不下就換行（不同字型、螢幕縮放也不會被切掉）
            t1 = time.perf_counter()
            p.restore()
            if time.perf_counter() - t1 > 0.06:
                _trace_note(f"還原 {key} 頁上次的檔案", time.perf_counter() - t1)
        return p

    def switch(self, key):
        """切換機台：只把該頁換上來（第一次才建立）。"""
        t0 = time.perf_counter()
        self.hide_home()
        if self.focus_on and not (self.current is not None and self.current.key == key):
            self.toggle_focus(False)                                   # 只看圖的時候切頁：左邊兩欄先拿回來（不然看不到清單）
        new = self.page(key)
        new._warmed = True                                         # 真的顯示過了，不用再暖身
        if new is self.current:
            if getattr(new, "full", False):                        # Flake 視窗縮到工作列 / 被蓋住：再按一次拉回前面
                self._show_flake_win()
                self._nav_follow_main()
            return
        if getattr(new, "full", False):                            # v0.64：Flake 在自己的視窗：打開 / 拉到前面，主視窗不動
            for f in new.frames():                                 # v0.100：獨立視窗也要排進去（page() 建好時收著；v0.64 起漏了 → 打開是空白的）
                if not f.winfo_manager():
                    f.grid()
            self._show_flake_win()
        else:
            if self.flake_win is None:
                self._show_full(False)
            old = getattr(self, "main_page", None)
            if old is not new:
                for f in new.frames():
                    f.grid()
                if old is not None:
                    for f in old.frames():
                        f.grid_remove()
                self.main_page = new
            if self.flake_win is not None and self.flake_shown():  # 切到主視窗的頁面：主視窗放到 Flake 視窗前面
                try:
                    self.root.lift()
                except tk.TclError:
                    pass
        self.current = new
        self._status_follow_page(key)
        new.on_show()
        if getattr(new, "full", False) and self.flake_win is not None:
            self._nav_follow_main()                               # v0.87：Flake 在自己的視窗 → 主視窗的分頁還是亮底下那一頁
        elif self.segment.buttons[self.segment.active][0] != key:
            self.segment.select(key, notify=False)
        self.show_busy(new.busy)
        if getattr(new, "_restyle_pending", False):
            new._restyle_pending = False
            new.root_after = self.root.after_idle(new.restyle)
        self.state["instrument"] = key
        if not getattr(new, "full", False):
            self.state["main_instrument"] = key
        self._note_recent(key)
        self.save_state_soon()
        if self._light and key != SAMPLES:                       # 研究日誌模式切到別頁：開始在空檔建立其他頁
            self._light = False
            self.root.after(400, self._prebuild)
        self.last_switch_ms = (time.perf_counter() - t0) * 1000
        self.root.after_idle(self._refresh_guide)
        if key == "Etching" and self.prompts and not self._sheet_prompted:
            self.root.after(900, self._maybe_sheet_prompt)

    def _nav_reselect(self, key):
        """上面亮著的分頁又被按 / 被程式選（segment.select）：目前頁其實是 Flake 視窗的話，要真的切回主視窗那一頁。"""
        if getattr(getattr(self, "current", None), "key", None) != key:
            self.switch(key)

    def _nav_follow_main(self):
        """v0.87（使用者選的做法）：「Flake 定位」是開另一個視窗的按鈕，不算選取：主視窗上面亮的分頁永遠是底下實際顯示的那一頁。
        以前按了 Flake 之後，主視窗亮的是 Flake、底下卻還是上一頁（例如 Raman）。Mac（Flake 蓋在主視窗裡）不變。"""
        mp = getattr(self, "main_page", None)
        if self.flake_win is None or mp is None:
            return
        try:
            if self.segment.buttons[self.segment.active][0] != mp.key:
                self.segment.select(mp.key, notify=False)
        except (tk.TclError, IndexError, KeyError):
            pass

    def guide_page(self):
        """上面的提示列要講哪一頁：平常 = 現在這一頁。Flake 在自己的視窗、而使用者人在主視窗（焦點在主視窗）→ 講主視窗底下那一頁。"""
        cur = self.current
        mp = getattr(self, "main_page", None)
        if getattr(self, "flake_win", None) is None or mp is None or not getattr(cur, "full", False):
            return cur
        try:
            f = self.root.focus_displayof()
            top = f.winfo_toplevel() if f is not None else None
        except (tk.TclError, KeyError, AttributeError):
            top = None
        return mp if top is self.root else cur

    def _apply_team_file(self, root=None):
        """工具資料夾裡有團隊設定檔（管理者私下給的 team_sheet_secret.txt）、這台還沒設定寫入：
        自動接上實驗室的蝕刻紀錄表單（不用貼設定碼）。使用者自己設定過的不會被蓋掉；只套用一次。"""
        from ..etching import gsync
        try:
            new = gsync.team_defaults(self.settings, self.state, root)
        except Exception:
            return False
        if not new:
            return False
        self.settings = new
        try:
            S.save_settings(new)
        except Exception:
            pass
        self.state["etch_team_file"] = "applied"
        self.state["etch_sheet_prompt"] = "done"
        try:
            self.root.after(1500, lambda: (self.save_state_soon(), self.status(
                "已自動接上實驗室的蝕刻紀錄表單（工具資料夾的團隊設定檔）：Etching「寫入紀錄」會自動加到 Google 試算表",
                "ok")))
        except Exception:
            pass
        return True

    def _maybe_sheet_prompt(self):
        """第一次開 Etching、還沒接上實驗室的蝕刻紀錄表單：請使用者貼上團隊設定碼（設定碼不內建在公開的程式裡）。"""
        if self.dead or self._sheet_prompted or self.current is not self.pages.get("Etching"):
            return
        from .sheet_setup import TeamCodePrompt, should_prompt
        if not should_prompt(self):
            return
        # v0.104：自己還沒有任何紀錄（剛裝好、看範例）就不跳：外面的人沒有團隊設定碼，會以為軟體不能用。
        # 「開始」卡片有「☁ 接上共用表單…」，存了第一筆之後才會問
        try:
            from ..etching import store
            if not len(store.read_log(S.etching_csv(self.settings))):
                return
        except Exception:
            return
        self._sheet_prompted = True                  # 這次開軟體只問一次
        return TeamCodePrompt(self)

    def open_team_code(self):
        """「☁ 接上共用表單…」：貼上管理者給的團隊設定碼。"""
        from .sheet_setup import TeamCodePrompt
        self._sheet_prompted = True
        return TeamCodePrompt(self)

    def start_background(self):
        """視窗第一次畫出來之後（啟動程式叫）：背景工作開始做；第一張圖畫好之後在背景載入 scipy，載入完才預先建其他頁。
        （scipy 載入要 0.8 秒，慢的電腦 2 秒以上；以前在開視窗之前載入。這段時間要用到的話，在 core/libs 排隊等它載完；v0.126 以前沒有等，第一張圖偶爾會失敗。）"""
        import gc
        gc.enable()
        self._go.set()
        t0 = time.perf_counter()

        def ready():
            """第一頁的檔案讀完、圖也真的畫好了（或等了 4 秒）。兩件事一起做，那張圖會被拖到 1 秒以上才出來。"""
            p, sec = self.main_page, time.perf_counter() - t0
            cv = getattr(getattr(p, "right", None), "canvas", None)
            job = getattr(p, "_plot_job", None) is not None or getattr(p, "busy", None) is not None \
                or getattr(cv, "_idle_draw_id", None) is not None or not self.queue.empty()
            quiet[0] = 0.0 if job else quiet[0] or sec
            return sec > 4.0 or (not job and sec > 0.6 and sec - quiet[0] > 0.25)
        quiet = [0.0]

        from ..core import libs

        def load():
            t1 = time.perf_counter()
            try:
                with gilshare.working():
                    import pandas  # noqa: F401
                    libs.ensure()
            except Exception:
                import traceback
                self.log(traceback.format_exc())
            finally:
                self._libs = "done"
                _trace_note("在背景載入 scipy（畫面可以用）", time.perf_counter() - t1)

        def tick():
            if self.dead or self._libs:
                return
            if not ready():
                self.root.after(50, tick)
                return
            self._libs = "loading"
            threading.Thread(target=load, name="magic-libs", daemon=True).start()
        tick()

    def _prebuild(self):
        """啟動後在空檔把其他機台的頁面先建好，之後切換不用等。"""
        if self.dead:
            return
        if self._libs != "done":                                 # 背景還在載入 scipy：兩邊一起做會互相拖慢
            self.root.after(60, self._prebuild)
            return
        for key in list(INSTRUMENTS) + [k for k in self.keys() if k not in INSTRUMENTS]:
            if key not in self.pages:
                # v0.83：使用者正在操作（剛按過鍵、點過滑鼠）就先不建，等停下來再建：建一頁要 0.3–1.5 秒（Flake 最久），
                # 以前開軟體後第 10 秒左右會頓 2 秒。還沒建好就點過去也沒關係：page() 當場建。
                wait = PREBUILD_IDLE_HEAVY_S if key in PREBUILD_HEAVY else PREBUILD_IDLE_S
                # v0.86：只有真的使用者在用時才等（self.prompts）。自我測試一直送假的滑鼠 / 鍵盤事件，預建會一直被往後延，
                # 延到測試在「等畫面停下來」的時候才建 AFM、Flake → 被當成畫面停不下來（v0.85.0 收更新 02:46 的 TkStuck）。
                if (self.prompts and getattr(self, "_input_seen", False)
                        and time.monotonic() - getattr(self, "_last_input", 0) < wait):
                    self.root.after(1000, self._prebuild)
                    return
                t = time.perf_counter()
                self._prebuilding = key                   # 這一頁建的時候說的話記在它自己的狀態列、圖等切過去再畫
                try:
                    more = self._prebuild_part(key)
                    if not more:
                        self.page(key)
                finally:
                    self._prebuilding = None
                _trace_note(f"建 {key} 頁的其中一段" if more else f"建好 {key} 頁", time.perf_counter() - t)
                self._prebuild_next(PREBUILD_PART_MS if more else PREBUILD_STEP_MS)
                return
        self.root.after(300, self._settle_gc)
        self.root.after(WARM_AFTER_MS, self._warm_pages)

    def _prebuild_part(self, key):
        """v0.99：很重的頁面（Flake、AFM）一次只建一段，中間滑鼠、鍵盤有反應（以前 Flake 一次停 2–4 秒）。
        → 還有沒有下一段；False = 可以叫 page(key) 收尾了（或這一頁本來就不分段）。"""
        cls = page_class(key) or Page                     # 第一次要先載入模組：自己算一段
        if not getattr(cls, "STEP_BUILD", False):
            return False
        p = self._partial.get(key)
        if p is None:
            self._partial[key] = self._new_page(key, steps=True)
            return True
        try:
            return p.build_more()
        except BaseException:
            self._partial.pop(key, None)                  # 建壞的不留著：點過去時從頭建一次
            raise

    def _prebuild_next(self, gap_ms=None):
        """建下一頁之前，先讓剛建好那一頁的排版、重畫做完（after_idle），再真的空 PREBUILD_STEP_MS。
        v0.91：以前建完直接 after(200)，慢的電腦上 Tk 排版一頁就超過 200 ms，計時器早就到了，
        六頁一頁接一頁連著建，中間完全沒有空檔——開軟體後 7 秒以上滑鼠、鍵盤沒反應，
        自我測試「等畫面停下來」也等不到（v0.90.0 收更新 12/23 13:41 的 TkStuck）。"""
        def gap():
            if not self.dead:
                self.root.after(PREBUILD_STEP_MS if gap_ms is None else gap_ms, self._prebuild)
        try:
            self.root.after_idle(gap)
        except tk.TclError:
            pass

    def _note_input(self, e=None):
        self._last_input = time.monotonic()
        self._input_seen = True

    def _winsys(self):
        try:
            return str(self.root.tk.call("tk", "windowingsystem"))
        except tk.TclError:
            return ""

    def _warm_pages(self):
        """空檔（滑鼠、鍵盤停了一下）把還沒顯示過的頁面先排版、建立視窗、畫一次，藏在現在這一頁下面：
        第一次切過去不用等（以前第一次進 Flake、AFM 要 0.2 秒以上）。一次一頁，排完馬上收起來。"""
        if self.dead:
            return
        todo = [p for p in self.pages.values() if p is not self.current and not getattr(p, "_warmed", False)]
        if not todo:
            return
        busy = any(getattr(p, "busy", None) is not None for p in self.pages.values())
        if busy or time.monotonic() - getattr(self, "_last_input", 0) < 2.0 or grab_active(self.root):
            self.root.after(1500, self._warm_pages)                # 使用者正在用：晚一點再說
            return
        p = todo[0]
        if getattr(p, "full", False) and self.flake_win is not None:   # v0.64：Flake 在自己的視窗（藏著時排不了版）：打開時才排
            p._warmed = True
            self.root.after(WARM_STEP_MS, self._warm_pages)
            return
        frames = list(p.frames())
        i = getattr(p, "_warm_i", 0)                                # 一次暖身一欄（左 / 中 / 右），每一次卡得短一點
        f = frames[i] if i < len(frames) else None
        t = time.perf_counter()
        placed = False
        try:
            if getattr(p, "full", False) and not getattr(self, "_full_shown", False):   # Mac：Flake 那一層藏在三欄下面排
                self.full_host.place(in_=self.paned, x=0, y=0, relwidth=1, relheight=1)
                self.full_host.lower(self.paned)
                placed = True
            if f is not None:
                f.grid()
                f.lower()                                           # 藏在現在這一頁下面
                self.root.update_idletasks()
        except tk.TclError:
            pass
        finally:
            if f is not None:
                try:
                    f.grid_remove()
                except tk.TclError:
                    pass
            if placed:
                self.full_host.place_forget()
        p._warm_i = i + 1
        if p._warm_i >= len(frames):
            p._warmed = True
            if getattr(p, "_plot_pending", False):          # v0.83：開軟體時先不畫的圖，暖身完（空檔、版面有大小了）才畫
                p._plot_pending = False
                try:
                    p.schedule_plot(0)
                except Exception:
                    pass
        _trace_note(f"暖身 {getattr(p, 'key', '?')} 頁第 {i + 1} / {len(frames)} 欄", time.perf_counter() - t)
        self.root.after(WARM_STEP_MS, self._warm_pages)

    def _wrap_toplevel(self, e):
        w = e.widget
        if getattr(w, "_auto_wrapped", False) or not isinstance(w, tk.Toplevel):
            return
        w._auto_wrapped = True
        try:
            auto_wrap(w, 12)
        except tk.TclError:
            pass

    def _settle_gc(self):
        """頁面都建好了：回收一次，再把常駐的物件（模組、介面元件）凍結起來。
        之後 Python 的記憶體回收不用每次都掃它們，切換頁面時不會突然卡 0.1–0.2 秒。"""
        import gc
        gc.collect()
        if hasattr(gc, "freeze"):
            gc.freeze()

    # ================================================================== 背景工作
    def _sweep_temp(self):
        if self.dead:
            return
        from ..yeep_core import tmpfiles as TMP
        self.submit(lambda: TMP.sweep_old("magic_", empty_tmp=True))   # 也清舊版留下的空 tmpXXXXXXXX
        from ..core import hubcard, settings as _S
        csv = _S.etching_csv(self.settings)
        self.submit(lambda: hubcard.update_etch(csv))   # Yeep Hub 卡片：最近一次蝕刻速率（v0.64.0）

    def submit(self, fn, sci=False):
        """在背景做 fn。sci=True：一定會用到 scipy 的（先在 core/libs 載好，不要和開軟體時的背景載入撞在一起）。"""
        from ..core import libs

        def wrapped():
            self._go.wait(10)                                    # 開軟體：等視窗畫出來（最多 10 秒，不會一直卡著）
            try:
                with gilshare.working():                         # v0.115.0：背景在算的時候畫面照樣順
                    libs.ensure() if sci else libs.wait_if_loading()
                    fn()
            except Exception:
                import traceback
                self.log(traceback.format_exc())
        fut = self.executor.submit(wrapped)
        self._spin_for(fut)
        return fut

    def _spin_for(self, fut):
        """v0.40：剛按的按鈕開始了背景工作：按鈕上轉圈圈，做完停（只在主執行緒、按下去 1.5 秒內）。"""
        if threading.current_thread() is not threading.main_thread():
            return
        lp = getattr(self, "_last_press", None)
        if not lp or time.monotonic() - lp[1] > 1.5:
            return
        w = lp[0]
        self._last_press = None
        try:
            if not w.winfo_exists() or getattr(w, "_spinning", False):
                return
            from . import motion
            sp = motion.Spinner(w).start()
            w._spinning = True
        except Exception:                                    # noqa: BLE001
            return

        def stop():
            try:
                sp.stop()
                w._spinning = False
            except Exception:                                # noqa: BLE001
                pass
        if fut.done():
            self.root.after(120, stop)
        else:
            fut.add_done_callback(lambda f: self.post(("call", stop)))

    def post(self, msg):
        self.queue.put(msg)

    def _poll(self):
        if self.dead:
            return
        drain_variable_trash()
        t0 = time.perf_counter()
        try:
            while time.perf_counter() - t0 < 0.03:          # 一次最多處理 30 ms，畫面不會被佔住
                kind, data = self.queue.get_nowait()
                t1 = time.perf_counter()
                self._handle(kind, data)
                dt = time.perf_counter() - t1
                if dt > 0.06:                               # v0.112：開軟體的紀錄寫得出是哪一種訊息慢（以前只看得到 App._poll）
                    who = getattr(data, "__qualname__", "") if kind == "call" else (
                        type(data[0]).__name__ + " " + str(getattr(data[0], "key", "")) if isinstance(data, tuple) and data else "")
                    _trace_note(f"處理背景傳回來的「{kind}」{who}", dt)
        except queue.Empty:
            pass
        busy = any(p.busy for p in self.pages.values()) or not self.queue.empty()
        self.root.after(30 if busy else 100, self._poll)

    def _handle(self, kind, data):
        if kind == "files":
            panel, gen, found, select = data
            panel.on_files(gen, found, select)
        elif kind == "kinds":
            panel, gen, batch = data
            panel.on_kinds(gen, batch)
        elif kind == "records":
            panel, gen, df, err, select_last = data
            panel.on_records(gen, df, err, select_last)
        elif kind == "progress":
            page, gen, k, n, text = data
            page.on_progress(gen, k, n, text)
        elif kind == "plotdata":
            page = data[0]
            page.on_plotdata(*data[1:])
        elif kind == "status":
            self.status(*data)
        elif kind == "update":
            self._on_update_info(*data)
        elif kind == "updated":
            messagebox.showinfo("更新完成", f"已更新到 v{data}，接下來會重新開啟軟體。", parent=self.root)
            self.restart()
        elif kind == "update_error":
            self.status(f"更新失敗：{data}", "error")
            messagebox.showerror("更新失敗", f"{data}\n\n可以在 ⚙ 設定 → 連線與更新 裡還原上一版。", parent=self.root)
        elif kind == "call":
            data()

    # ================================================================== 軟體之間（v0.65.0，yeep-core yeepmsg）
    INBOX_EVERY_S = 2.0

    def _check_inbox(self, now=None):
        """拿走收件匣裡給 Magic Tool 的訊息：open（樣品編號）→ 樣品頁選那個樣品；updated → 狀態列；note → 狀態列。
        Yeep Hub 共用外觀開著時改了 → 狀態列說重開才換（Magic Tool 的外觀要重開）。回傳拿到的訊息。"""
        from ..core import yeeplink
        now = time.time() if now is None else now
        if self.dead or now - getattr(self, "_inbox_t", 0) < self.INBOX_EVERY_S:
            return []
        self._inbox_t = now
        if not getattr(self, "_announced", False):
            from .. import __version__ as ver
            self._announced = bool(yeeplink.announce(ver))
        msgs = yeeplink.take()
        for m in msgs:
            try:
                self._handle_message(m)
            except Exception:  # noqa: BLE001 - 別的軟體的訊息不能讓 Magic Tool 出錯
                pass
        look_t = yeeplink.shared_prefs().get("t")
        if look_t != LOOK["t"] and look_t != getattr(self, "_look_told", "-"):
            self._look_told = look_t
            self.status("Yeep Hub 的共用外觀改了：關掉再打開 Magic Tool 就會跟著換（你在「設定 → 外觀」選的不會被改掉）", "info")
        return msgs

    def _handle_message(self, m):
        from ..core import yeeplink
        kind = m.get("kind")
        if kind == "open":
            sample = yeeplink.sample_of(m)
            if sample:
                self.open_sample(sample, frm=m.get("from"))
        elif kind == "updated":
            ver = str((m.get("context") or {}).get("version") or "")[:20]
            self.status(f"新版 v{ver} 已發佈：關掉再打開 Magic Tool 就是新版" if ver else "新版已發佈：關掉再打開 Magic Tool 就是新版", "ok")
        elif kind == "note" and m.get("text"):
            self.status(str(m["text"])[:120], "info")

    def open_sample(self, label, frm=None, tries=10):
        """切到樣品頁、選那個樣品編號（只在樣品資料夾裡找，大小寫不分）。樣品清單還在讀的話等一下再試。回傳找到的樣品或 None。"""
        if self.dead:
            return None
        page = self.page(SAMPLES)
        if page.lib is None:
            if tries > 0:
                self.root.after(1000, lambda: self.open_sample(label, frm, tries - 1))
            return None
        want = label.lower()
        s = next((x for x in page.lib.samples if x["label"].lower() == want or x["key"].lower() == want), None)
        who = {"yeephub": "Yeep Hub", "lowtempanalysis": "LowTempAnalysis", "daybook": "Daybook"}.get(frm or "", frm or "別的軟體")
        if s is None:
            self.status(f"{who} 要打開樣品 {label}，但樣品資料夾裡沒有這個編號", "warn")
            return None
        self.segment.select(SAMPLES)
        if s not in page._filtered():                      # 被篩選藏起來：清掉篩選才看得到
            page.filter_var.set("")
            from .samples_page import STATE_FILTERS
            page.state_var.set(STATE_FILTERS[0][0])            # 「全部」
            page.refresh_list(select=s["key"])
        if page.tree.exists(s["key"]):
            page.tree.selection_set(s["key"])
            page.tree.see(s["key"])
        try:
            self.root.deiconify()
            self.root.lift()
        except tk.TclError:
            pass
        self.status(f"{who}：打開樣品 {s['label']}", "ok")
        return s

    # ================================================================== 狀態列
    def _tell_last_crash(self):
        """v0.78：上次是閃退的 → 狀態列說一次（不跳視窗）；診斷怎麼給在 ⚙ 設定 → 連線與更新。"""
        from . import launcher
        when, launcher.LAST_CRASH = launcher.LAST_CRASH, ""
        hung, launcher.LAST_HANG = launcher.LAST_HANG, False
        if hung and not self.dead:                       # v0.125：整個沒有反應、被強制關掉的
            self.status("上次軟體整個沒有反應，停在哪裡已經記下來：要查原因到 ⚙ 設定 → 連線與更新 的「出問題了嗎？」打包診斷", "warn")
            return
        if when and not self.dead:
            self.status(f"上次（{when}）軟體不正常結束：沒存的工作會自動還原；要查原因到 ⚙ 設定 → 連線與更新 的「出問題了嗎？」打包診斷", "warn")

    def status(self, text, kind="info", open_path=None):
        cur = getattr(self, "current", None)
        owner = getattr(self, "_prebuilding", None)       # v0.83：背景正在建的那一頁說的話（例如 AFM「已還原上次的線和框」）
        if owner and owner != getattr(cur, "key", None) and kind != "error":
            self.__dict__.setdefault("_page_status", {})[owner] = (text, kind, open_path)    # 記在它自己那一頁，切過去才看到
            log = getattr(self, "status_log", None)
            if log is not None:
                log.add(text, kind)
            return
        self.status_var.set(text)
        # v0.71：訊息記在當時那一頁；切到別頁換成那一頁自己的訊息（不會看到上一頁留下的「存好了」）
        self._last_status = (getattr(cur, "key", None), text, kind, open_path, time.monotonic())
        if cur is not None:
            self.__dict__.setdefault("_page_status", {})[getattr(cur, "key", None)] = (text, kind, open_path)
        log = getattr(self, "status_log", None)
        if log is not None:
            from .status_history import tip_text
            log.add(text, kind)
            self.status_lab._tip_text = tip_text(text)
        col = {"ok": T.SUCCESS, "warn": T.WARNING, "error": T.ERROR}.get(kind, T.MUTED)
        self.status_dot.configure(fg=col, text="✓" if kind == "ok" else "●")
        self._status_motion(kind, col)
        if open_path:
            self.open_btn.configure(command=lambda: self.open_folder(open_path))
            self.open_btn.pack(side="right", padx=(6, 0))
        else:
            self.open_btn.pack_forget()

    def _status_follow_page(self, key):
        """v0.71：切頁時狀態列跟著頁面：顯示這一頁上次的訊息（字是淡的），沒有就「準備好了」。
        剛出現的錯誤（1 分鐘內）留著，不會因為切頁就看不到；全部訊息點狀態列還是看得到。"""
        last = getattr(self, "_last_status", None)
        if last is None or last[0] == key:
            return
        if last[2] == "error" and time.monotonic() - last[4] < 60:
            return
        text, kind, path = self.__dict__.get("_page_status", {}).get(key) or ("準備好了", "info", None)
        try:
            self.status_var.set(text)
            self.status_lab.configure(fg=T.MUTED)
            self.status_dot.configure(text="●", fg=T.MUTED if kind == "info" else
                                      {"ok": T.SUCCESS, "warn": T.WARNING, "error": T.ERROR}.get(kind, T.MUTED))
            from .status_history import tip_text
            self.status_lab._tip_text = tip_text(text)
            if path:
                self.open_btn.configure(command=lambda: self.open_folder(path))
                self.open_btn.pack(side="right", padx=(6, 0))
            else:
                self.open_btn.pack_forget()
        except tk.TclError:
            return
        self._last_status = (key, text, kind, path, last[4])

    def open_status_log(self):
        """v0.64：點狀態列 → 最近 30 則訊息（已經開著就拿到前面、重新列一次）。"""
        from .status_history import StatusLogDialog
        dlg = getattr(self, "_status_dlg", None)
        try:
            if dlg is not None and dlg.winfo_exists():
                dlg.fill()
                dlg.lift()
                return dlg
        except tk.TclError:
            pass
        self._status_dlg = StatusLogDialog(self, self.status_log)
        return self._status_dlg

    def _status_motion(self, kind, col):
        """v0.40：新訊息淡入（從主色淡到一般的字色）；完成的動作亮一下綠色勾，幾秒後變回小圓點、字變淡。"""
        from . import motion
        lab = getattr(self, "status_lab", None)
        if lab is None:
            return
        for attr in ("_st_job", "_st_fade"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, attr, None)
        start = col if kind in ("ok", "warn", "error") else T.TEXT
        motion.fade([lab], "fg", T.BG, start, steps=3, attr="_st_in")
        if kind == "error":
            return                                           # 錯誤留著，不變淡

        def calm():
            self._st_job = None
            motion.fade([lab], "fg", start, T.MUTED, steps=4, attr="_st_in")
            if kind == "ok":
                try:
                    self.status_dot.configure(text="●")
                except tk.TclError:
                    pass
        try:
            self._st_job = self.root.after(3500 if kind != "warn" else 6000, calm)
        except tk.TclError:
            pass

    def show_busy(self, state):
        if state is None:
            self.busy_bar.pack_forget()
            self.busy_lab.pack_forget()
            return
        k, n, text = state
        self.busy_lab.configure(text=f"{text} {k}/{n}" if n else text)
        self.busy_bar.configure(value=(k / n) if n else 0)
        if not self.busy_bar.winfo_ismapped():
            self.busy_bar.pack(side="right", padx=(6, 0))
            self.busy_lab.pack(side="right")

    def log(self, text):
        with self._log_lock:
            try:
                with open(S.log_dir() / "app.log", "a", encoding="utf-8") as f:
                    f.write(f"[{time.strftime('%H:%M:%S')}] {text}\n")
            except OSError:
                pass

    # ================================================================== 設定與狀態
    def on_view_change(self):
        """圖的大小、字體、格線：所有機台共用；改了只重新套樣式，不重新計算。"""
        self.save_state_soon()
        from ..core import figlang
        figlang.set_lang(self.view.get("fig_lang"))
        for p in self.pages.values():
            if p is self.current:
                p.restyle()
            else:
                p.right.sync_view()
                p._restyle_pending = True

    def save_state_soon(self):
        if self._save_job is not None:
            try:
                self.root.after_cancel(self._save_job)
            except Exception:
                pass
        self._save_job = self.root.after(800, self.save_state)

    def save_state(self):
        self._save_job = None
        try:
            self.state["sash"] = list(self._focus_sash) if self.focus_on and self._focus_sash else \
                [self.paned.get_sash(0), self.paned.get_sash(1)]      # 只看圖的時候關掉：記的是收起來之前的位置
        except Exception:
            pass
        try:
            from . import featuremap                       # 使用次數（findhelp.UseLog，自己的 usage.json）
            featuremap.flush(self)
        except Exception:
            pass
        if getattr(self, "_skip_state_save", False):      # v0.79：剛匯入設定，不要用這次開著的舊狀態蓋回去
            return
        S.save_gui_state(self.state)

    def open_settings(self, tab=None):
        from .settings_dialog import SettingsDialog
        SettingsDialog(self, tab)

    def apply_settings(self, new):
        """設定視窗按「儲存」後。"""
        old = self.settings
        self.settings = new
        S.save_settings(new)
        for key, p in self.pages.items():
            if not hasattr(p, "inst"):                      # 樣品頁
                continue
            if p.inst.source == "records":
                p.data.reload()
            elif not p.data.folder and new.get("folders", {}).get(key) and os.path.isdir(new["folders"][key]):
                p.data.set_folder(new["folders"][key])
        if old.get("output_root") != new.get("output_root"):
            self.status(f"輸出資料夾：{S.output_root(new)}", "ok")

    # ================================================================== 開啟
    def open_folder(self, path):
        path = str(path)
        try:
            os.makedirs(path, exist_ok=True)
            if os.name == "nt":
                os.startfile(path)                     # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            self.status(f"無法開啟：{e}（{path}）", "error")

    def open_path(self, path):
        """命令列或拖曳：依檔案種類切到對應的機台並選取。"""
        from ..readers import detect
        path = os.path.normpath(str(path).strip('"'))
        if os.path.isdir(path):
            kinds = []
            for n in sorted(os.listdir(path))[:30]:
                fp = os.path.join(path, n)
                if os.path.isfile(fp):
                    kinds.append(detect(fp))
            cur = self.current.key if self.current and self.current.key in ("PPMS", "SQUID", "Raman") else "PPMS"
            key = max(("PPMS", "SQUID", "Raman"), key=kinds.count) if kinds else cur
            self.segment.select(key)
            self.pages[key].data.set_folder(path)
            return
        if os.path.isfile(path):
            low = path.lower()
            if low.endswith(".csv") and "etch" in os.path.basename(path).lower():
                self.segment.select("Etching")
                return
            from ..afm import io as AIO
            if AIO.is_afm(path):
                self.segment.select(AFM)
                self.pages[AFM].set_folder(os.path.dirname(path), select=path)
                return
            if low.endswith(".flake.json"):
                self.segment.select(FLAKE)
                self.pages[FLAKE].open_design(path)
                return
            kind = detect(path)
            cur = self.current.key if self.current and self.current.key in ("PPMS", "SQUID", "Raman") else "PPMS"
            key = kind if kind in INSTRUMENTS and INSTRUMENTS[kind].source == "files" else ("PPMS" if kind == "QD" else cur)
            self.segment.select(key)
            self.pages[key]._auto_suggest = True             # v0.104：直接用看得出來的那個分析（以前停在「曲線檢視」）
            self.pages[key].data.set_folder(os.path.dirname(path), select=[path])

    # ---------------------------------------------------------------- 把檔案拖進視窗（v0.111.0，Windows）
    IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")

    def _install_drop(self):
        from . import dropfiles as DF
        if self.dead:
            return
        self.drop_ready = DF.install(self.root, self.drop_paths)
        fw = getattr(self, "flake_win", None)
        if fw is not None:
            DF.install(fw, lambda ps: self.drop_paths(ps, flake=True))

    def drop_hint(self):
        """功能搜尋「把檔案拖進視窗」帶過來：說明怎麼用（這台電腦不能拖的話也說）。"""
        if self.drop_ready:
            self.status("從檔案總管把量測檔或資料夾拖進這個視窗就會打開（自動認是哪一種）；Flake 定位的視窗可以拖設計檔、照片", "ok")
        else:
            self.status("這台電腦還不能拖放（目前只有 Windows 可以）：請按「選資料夾」「選檔案」", "warn")
        return self.drop_ready

    def drop_paths(self, paths, flake=False):
        """從檔案總管拖進來的檔案 / 資料夾：和自己按「選檔案」「選資料夾」一樣（自動認是哪一種量測、切到那一頁）。
        flake=True：拖進 Flake 定位的視窗（設計檔 → 打開；照片 → 加進來）。→ 打開了幾個。"""
        paths = [os.path.normpath(str(p)) for p in (paths or ()) if p and os.path.exists(str(p))]
        if not paths or self.dead:
            return 0
        from . import tips
        tips.mark_used(self, scope="App", label="把檔案拖進視窗")
        if flake:
            pg = self.pages.get(FLAKE)
            if pg is None:
                return 0
            design = next((p for p in paths if p.lower().endswith(".flake.json")), None)
            if design:
                pg.open_design(design)
                return 1
            photos = [p for p in paths if p.lower().endswith(self.IMAGE_EXT)]
            if photos:
                pg.add_photos(photos)                          # 大的在背景讀
            if not photos:
                self.status("Flake 定位的視窗可以拖進來的：設計檔（.flake.json）、顯微鏡照片", "warn")
            return len(photos)
        first = paths[0]
        if os.path.isdir(first):
            from ..afm import io as AIO
            names = [os.path.join(first, n) for n in sorted(os.listdir(first))[:30]]
            files = [n for n in names if os.path.isfile(n)]
            self.hide_home()
            if files and sum(1 for n in files if AIO.is_afm(n)) * 2 > len(files):   # 大部分是 AFM 影像
                self.segment.select(AFM)
                self.pages[AFM].set_folder(first)
            else:
                self.open_path(first)
            self.status(f"打開資料夾：{os.path.basename(first)}", "ok")
            return 1
        if not self.pick_any(first):                         # 看不懂的檔會說明可以讀哪些
            return 0
        same = [p for p in paths if os.path.isfile(p) and os.path.dirname(p) == os.path.dirname(first)]
        data = getattr(self.current, "data", None)
        if len(same) > 1 and data is not None and hasattr(data, "set_folder") and hasattr(data, "files"):
            data.set_folder(os.path.dirname(first), select=same)     # 一次拖好幾個：一起選起來
        return len(same)

    # ---------------------------------------------------------------- 接著上次（v0.105）
    def note_work(self, path, key, analysis=""):
        """記住剛剛看過的檔（首頁「接著上次」用）：只記路徑、哪一頁、哪個分析；範例資料、自我測試不記。"""
        if not self.prompts or not path or not os.path.isfile(str(path)):
            return
        path = os.path.abspath(str(path))
        if path.startswith(str(S.data_dir())):
            return
        import datetime as _dt
        old = [w for w in self.state.get("recent_work") or [] if isinstance(w, dict) and w.get("path") != path]
        self.state["recent_work"] = [{"path": path, "key": key, "analysis": analysis, "t": _dt.datetime.now().strftime("%Y-%m-%d %H:%M")}] + old[:7]
        self.save_state_soon()

    def recent_work(self, n=3):
        """還在的檔（搬走、刪掉的不列）。雲端硬碟沒連上時 isfile 會是 False：先不列，不刪紀錄。"""
        out = []
        for w in self.state.get("recent_work") or []:
            if isinstance(w, dict) and w.get("key") in self.keys() and os.path.isfile(str(w.get("path"))):
                out.append(w)
            if len(out) >= n:
                break
        return out

    def open_work(self, w):
        """首頁「接著上次」：打開那個檔、選回那時候用的分析。"""
        self.hide_home()
        self.open_path(w["path"])
        pg = self.page(w["key"])
        if w.get("analysis") and hasattr(pg, "select_analysis"):
            pg._auto_suggest = False                              # 上次就是看這個：不要再自動換
            if any(a.name == w["analysis"] for a in getattr(pg, "analyses", [])):
                pg.select_analysis(w["analysis"])

    # ---------------------------------------------------------------- 首頁（v0.104）
    def show_home(self):
        """「今天想做什麼？」蓋在頁面上面（用到才建）；選了事情、切頁、Esc 就收起來。"""
        if self.dead:
            return None
        if getattr(self, "home", None) is None:
            from .welcome import Welcome
            self.home = Welcome(self)
        if self.home.shown:
            self.home.hide()
        else:
            self.home.show()
        return self.home

    def hide_home(self):
        if getattr(self, "home", None) is not None:
            self.home.hide()

    def pick_any(self, path=None):
        """首頁「選一個量測檔，幫我看」：哪一種量測都可以，自動認。"""
        if path is None:
            from . import filehints as FH
            path = FH.ask_open("any_data", self.root, "選一個量測檔")
        if not path:
            return False
        from ..afm import io as AIO
        from ..readers import detect
        low = str(path).lower()
        if not (AIO.is_afm(path) or low.endswith(".flake.json") or detect(path) != "?"):
            from . import filehints as FH
            self.status(f"看不懂 {os.path.basename(path)}：可以讀的有 {FH.get('any_data').what}", "error")
            messagebox.showinfo("看不懂這個檔案", f"{os.path.basename(path)}\n\n可以讀的有：\n{FH.get('any_data').what}\n\n"
                                "Excel 另存的檔、儀器的序列檔讀不了，請選儀器原本存的檔。", parent=self.root)
            return False
        self.hide_home()
        self.open_path(path)
        return True

    def start_task(self, key):
        """首頁的卡片：切到那一頁；那一頁還沒有資料就先開範例資料（合成的），一進去就有東西看。"""
        self.switch(key)
        pg = self.page(key)
        if key == FLAKE:
            if not pg.dirty and not pg.path and not pg.d["photos"] and getattr(pg, "tpl", None) is None:
                self.root.after(300, pg.open_demo)
            return pg
        if key == AFM:
            if not pg.files and pg.img is None:
                pg.open_demo()
            return pg
        if key == "Etching":
            if pg.data.df is None or not len(pg.data.df):
                self._demo_etching()
            if pg.auto_var.get():
                pg.select_analysis("反推蝕刻時間")
            return pg
        if not pg.data.files and not pg.data.folder:
            self._demo_measure([key])
        return pg

    def open_flake(self, sample=None):
        """樣品頁的「⊚ Flake 定位」：切到 Flake 定位頁、選好樣品（有設計檔就打開）。"""
        self.segment.select(FLAKE)
        pg = self.page(FLAKE)
        if sample is not None:
            pg.open_for_sample(sample)
        return pg

    def open_demo(self):
        """產生範例資料（合成資料，不是真實量測）並開啟，給第一次使用的人試用。"""
        paths = self._demo_measure(("PPMS", "SQUID", "Raman"))
        self._demo_etching()
        if self.prompts:                                      # v0.104：真的使用者：AFM、樣品頁還沒有東西的也一起開（以前點過去是空的）
            af, sp = self.page(AFM), self.page(SAMPLES)
            if not af.files and af.img is None:
                af.open_demo()
            if not sp.cfg.get("root"):
                sp.open_demo()
        d = S.data_dir() / "demo"
        self.status(f"已產生範例資料（合成資料）：{d}", "ok", open_path=str(d))
        return paths

    def _demo_measure(self, keys):
        from ..testdata import write_all
        d = S.data_dir() / "demo"
        paths = write_all(str(d))
        for key in keys:
            first = d / key / DEMO_FIRST[key]                 # v0.87：先選好一個檔，一開就有圖（以前每頁都是空的）
            self.page(key)._auto_suggest = self.prompts       # v0.104：而且用看得出來的分析（自我測試照舊停在第一個）
            self.page(key).data.set_folder(str(d / key), select=[str(first)] if first.is_file() else None)
        return paths

    def _demo_etching(self):
        ep = self.page("Etching")
        ep.data.source_var.set("範例資料（唯讀）")
        ep.data.reload()
        if self.prompts:                                      # v0.105：先選好同一種做法的那幾筆，一進去就看到「要幾秒」（以前是六種疊在一起）
            self.root.after(600, self._pick_demo_recipe)

    def _pick_demo_recipe(self):
        try:
            d = self.page("Etching").data
            if not str(d.source_var.get()).startswith("範例") or d.df is None or not len(d.df) or len(d.tree.selection()):
                return
            from ..etching.control import recipe_width_groups
            groups = recipe_width_groups(d.df)
            m = max(groups, key=lambda g: int(g[1].sum()))[1]
            ids = [i for i in (str(int(v)) for v in d.df["#"][m]) if d.tree.exists(i)]
            d.tree.selection_set(ids)
            if ids:
                d.tree.see(ids[0])
        except Exception as e:
            self.log(f"範例紀錄沒有選好：{e}")

    def open_story(self):
        """v0.101：「▶ 一顆樣品從頭到尾」：在另一個視窗用合成資料走一遍（story.py），不動這裡的樣品和設定。"""
        from . import story
        if os.environ.get("MAGIC_STORY"):
            self.status("這裡就是範例視窗", "info")
            return False
        ok = story.launch()
        self.status("範例在另一個視窗打開（大約要等幾秒）；你的資料不會動到" if ok else "範例視窗開不了",
                    "ok" if ok else "error")
        return ok

    def _show_load_errors(self):
        text = "\n\n".join(f"{k}\n{v.strip().splitlines()[-1]}" for k, v in LOAD_ERRORS.items())
        self.log("載入失敗：\n" + "\n".join(f"{k}\n{v}" for k, v in LOAD_ERRORS.items()))
        messagebox.showwarning("有分析功能載入失敗", f"以下檔案有錯誤，這些功能暫時不會出現：\n\n{text}", parent=self.root)

    # ================================================================== 更新
    def check_update(self, manual=False):
        def work():
            from .. import updater
            try:
                info = updater.check(channel=self.state.get("update_channel"))     # v0.111：穩定版 / 最新（沒設 = 穩定版）
            except Exception as e:
                from ..yeep_core import netstate as NS
                info = {"error": str(e), "newer": False, "offline": NS.is_offline_error(e)}
            self.post(("update", (info, manual)))
        threading.Thread(target=work, daemon=True).start()

    def check_update_manual(self):
        self.status("檢查更新中…")
        self.check_update(manual=True)

    def _periodic_update(self):
        if self.dead:
            return
        if not _offline_mode():              # v0.63 離線模式：不自動連網
            if self.state.get("auto_update_check", True):
                self.check_update()
            self.check_pending()
        self.root.after(self.UPDATE_INTERVAL_MS, self._periodic_update)

    def _on_update_info(self, info, manual):
        from .. import updater
        if getattr(self, "offline", None) is not None:
            self.offline._set_net(not info.get("offline"))   # 狀態列右下角的「已連線 / 離線」
        if info.get("error"):
            if info.get("offline"):                          # 沒網路不是壞掉：說清楚，網路回來自動再檢查
                from ..yeep_core import netstate as NS
                self.status(f"☁ {NS.OFFLINE_MSG}（檢查更新）", "warn")
                if not getattr(self, "_update_retry", False):
                    self._update_retry = True
                    self.root.after(60000, self._retry_update_when_online)
                if manual:
                    messagebox.showinfo("檢查更新", f"目前沒有網路（連不到 GitHub）。\n\n{NS.OFFLINE_MSG}："
                                        "網路回來後軟體會自己再檢查一次，不用再按。", parent=self.root)
            elif manual:
                messagebox.showwarning("檢查更新", f"沒辦法檢查更新：{info['error']}", parent=self.root)
            return
        if not info.get("newer"):
            if manual:
                messagebox.showinfo("檢查更新", updater.up_to_date_text(info), parent=self.root)
            self.update_btn.pack_forget()
            return
        latest = info.get("latest")
        self.update_btn.configure(text=f"↑ 有新版 v{latest}")
        self.update_btn.pack(side="right", padx=(0, 6))
        if self.state.get("skip_version") == latest and not manual:
            return
        if updater.is_dev_folder():
            if manual:
                messagebox.showinfo("檢查更新", f"GitHub 上有 v{latest}。這是開發用資料夾（有 .git），請用 GitHub Desktop 的 Pull 更新。",
                                    parent=self.root)
            return
        self.show_update_prompt(info)

    def show_update_prompt(self, info):
        """有新版本：每一版的說明都列出來（一次跳過好幾版也看得完，可以用滾輪捲動）→ 現在更新 / 稍後。"""
        from .notes_dialog import NotesDialog
        latest = info.get("latest")
        notes = info.get("since") or [(latest, "", info.get("notes", []))]
        n = len(notes)
        head = f"目前 v{info.get('current')}，GitHub 上有 v{latest}" + (f"（中間共 {n} 個版本）" if n > 1 else "")
        if info.get("channel") == "stable":                   # v0.111：收穩定版的人
            from .. import updater
            head = (f"目前 v{info.get('current')}，穩定版是 v{latest}" + (f"（中間共 {n} 個版本）" if n > 1 else "")
                    + updater.trial_text(info))
        return NotesDialog(self.root, "有新版本", head, notes,
                           buttons=(("現在更新", "yes"), ("稍後", "no")),
                           foot="設定、紀錄、量測資料都不會被覆蓋；更新完會自動重新開啟。",
                           on_done=lambda r: self._update_answer(info, r))

    def _update_answer(self, info, answer):
        from .. import updater
        latest = info.get("latest")
        if answer != "yes":
            self.state["skip_version"] = latest
            self.save_state_soon()
            return
        if getattr(self, "_no_update_apply", False):          # 自我測試：不真的下載
            return
        self.status("下載新版本…")

        def work():
            try:
                ver = updater.apply_update(info, log=lambda m: self.post(("status", (m,))))
                self.state["updated_from"] = __version__
                S.save_gui_state(self.state)
                self.post(("updated", ver))
            except Exception as e:
                self.post(("update_error", str(e)))
        threading.Thread(target=work, daemon=True).start()

    # ================================================================== 待發佈（開發者）
    PENDING_RECHECK_MS = 2 * 60 * 1000              # 雲端測試還在跑時，每 2 分鐘再看一次

    def _retry_update_when_online(self):
        """沒網路時：每分鐘在背景看一次網路，回來了就再檢查一次更新（離線模式開著就不連）。"""
        if self.dead:
            return
        if _offline_mode():
            self._update_retry = False
            return

        def work():
            from ..yeep_core import netstate as NS
            ok = NS.probe()
            self.post(("call", lambda: self._update_retry_result(ok)))
        threading.Thread(target=work, daemon=True).start()

    def _update_retry_result(self, ok):
        if self.dead:
            return
        if getattr(self, "offline", None) is not None:
            self.offline._set_net(ok)
        if ok:
            self._update_retry = False
            self.status("☁ 已連上網路：重新檢查更新…", "ok")
            self.check_update()
        else:
            self.root.after(60000, self._retry_update_when_online)

    def check_pending(self):
        """擁有者的電腦才檢查：GitHub 上 pending 比 main 新 → 上方顯示提示與「收更新」按鈕。
        別人 clone 下來的資料夾也有 .git，所以還要發佈私鑰對得上（v0.113.0）；在資料夾雙擊收更新.bat 照舊。"""
        from .. import updater
        if self.dead or not updater.is_dev_folder() or _offline_mode():
            return

        def work():
            from ..ai import spec
            if not spec.is_owner():
                return
            try:
                info = updater.pending_info()
            except Exception as e:
                info = {"error": str(e)}
            self.post(("call", lambda: self._on_pending_info(info)))
        threading.Thread(target=work, daemon=True).start()

    def _on_pending_info(self, info):
        if self.dead:
            return
        if not info or info.get("error"):
            if not info:
                self._hide_pending()
            return                                   # 讀不到（沒網路）：保持原樣，下次再看
        state, msg = info.get("ci") or ("none", "")
        if state in ("running", "none"):                 # 還在跑 / GitHub 還沒開始：等一下再看
            self.root.after(self.PENDING_RECHECK_MS, self.check_pending)
        if self.state.get("pending_dismissed") == info.get("sha"):
            return
        self._show_pending(info, state, msg)

    def _show_pending(self, info, state, msg):
        colors = {"success": ("#ecfdf5", "#a7f3d0", "#065f46"), "running": ("#fffbeb", "#fde68a", "#92400e"),
                  "failure": ("#fef2f2", "#fecaca", "#991b1b")}
        bg, edge, fg = colors.get(state, ("#eff6ff", "#bfdbfe", "#1e3a8a"))
        if self.pend_bar is None:
            bar = tk.Frame(self.root, highlightthickness=1)
            self.pend_icon = tk.Label(bar, font=T.font(13))
            self.pend_icon.pack(side="left", padx=(12, 6), pady=6)
            txt = tk.Frame(bar)
            txt.pack(side="left", fill="x", expand=True, pady=4)
            self.pend_title = tk.Label(txt, font=T.font(10, "bold"), anchor="w")
            self.pend_title.pack(fill="x")
            self.pend_sub = tk.Label(txt, font=T.font(9), anchor="w", justify="left")
            self.pend_sub.pack(fill="x")
            self.pend_later = ttk.Button(bar, text="稍後", style="Neutral.Small.TButton", command=self._dismiss_pending)
            self.pend_later.pack(side="right", padx=(4, 12))
            self.pend_btn = ttk.Button(bar, text="⇓ 收更新", style="Neutral.Accent.TButton", command=self.run_receive)
            self.pend_btn.pack(side="right", padx=4)
            # AI 審查意見和 Windows / Mac / Linux 的測試結果都在 pending → main 的 PR 頁面（沒有 PR 就開測試進度頁）
            self.pend_review = ttk.Button(bar, text="⌕ 審查與測試", style="Neutral.Small.TButton",
                                          command=self.open_pending_review)
            self.pend_review.pack(side="right", padx=4)
            self.pend_bar = bar
        bar = self.pend_bar
        self._pend_sha = info.get("sha")
        self._pend_pr = (info.get("pr") or {}).get("url")
        for w in (bar, self.pend_icon, self.pend_title, self.pend_sub, *bar.winfo_children()):
            if isinstance(w, (tk.Frame, tk.Label)):
                w.configure(bg=bg)
        for w in (self.pend_title, self.pend_sub, self.pend_icon):
            w.configure(fg=fg)
        bar.configure(highlightbackground=edge, highlightcolor=edge)
        ver = info.get("version")
        status = {"success": "雲端測試（Windows + Mac + Linux）全部通過，可以收",
                  "running": f"雲端測試{msg or '還在跑'}；現在按「收更新」會等它跑完再往下",
                  "none": "雲端測試還沒開始（GitHub 排隊中）；現在按「收更新」會等它跑完再往下",
                  "failure": "雲端測試沒有通過，先不要收（把訊息貼給 Claude）"}.get(state, msg or "讀不到雲端測試結果")
        self.pend_icon.configure(text={"success": "➚", "running": "◴", "failure": "⚠"}.get(state, "▢"))
        wrap = max(self.root.winfo_width() - T.px(460), 360)          # 右邊三個按鈕的寬度先扣掉
        self.pend_title.configure(text=f"有新版本待發佈" + (f"：v{ver}" if ver else "") + f"　（{status}）",
                                  wraplength=wrap, justify="left")
        notes = info.get("notes") or []
        # v0.104：只寫一行（以前三項要三、四行，小筆電的圖被擠到只剩一半高）；滑鼠停上去看前三項
        n_ch = max(16, int(wrap / T.px(13)) - 8)
        sub = notes[0] if notes else ""
        if len(sub) > n_ch:
            sub = sub[:n_ch - 1] + "…"
        if len(notes) > 1:
            sub += f"　共 {len(notes)} 項"
        self.pend_sub.configure(text=sub or f"pending 比 main 多 {info.get('ahead', 0)} 個修改", wraplength=0)
        self.pend_sub._tip_text = "\n".join("・" + n for n in notes[:3]) + (f"\n…共 {len(notes)} 項" if len(notes) > 3 else "")
        # 通過、還在跑、還沒開始：可以按（收更新會等雲端測試跑完，通過才發佈）；沒通過、讀不到：不能按
        self.pend_btn.configure(state="normal" if state in ("success", "running", "none") else "disabled")
        if not bar.winfo_ismapped():
            bar.pack(fill="x", padx=10, pady=(8, 0), before=self.body)
            if getattr(self, "home", None) is not None and self.home.shown:
                tk.Misc.lift(self.home)

    def open_pending_review(self):
        from .. import updater as U
        return self.open_in_browser(getattr(self, "_pend_pr", None) or U.actions_url(U.read_release().get("repo", "")))

    def open_in_browser(self, target):
        """用瀏覽器打開網址或檔案（網頁簡報、風格預覽）；自我測試時不真的打開。回傳網址。"""
        import webbrowser
        from pathlib import Path
        url = target if "://" in str(target) else Path(target).resolve().as_uri()
        if getattr(self, "_no_browser", False):
            return url
        try:
            webbrowser.open(url)
        except Exception:
            self.status(f"開不了瀏覽器：{url}", "warn")
        return url

    def _hide_pending(self):
        if self.pend_bar is not None and self.pend_bar.winfo_ismapped():
            self.pend_bar.pack_forget()

    def _dismiss_pending(self):
        """稍後：這一版先不提示（有更新的待發佈版本時會再出現）。"""
        self.state["pending_dismissed"] = getattr(self, "_pend_sha", None)
        self.save_state_soon()
        self._hide_pending()

    def run_receive(self):
        from .. import updater
        if not messagebox.askyesno(
                "收更新",
                "會開一個命令列視窗執行「收更新」：\n\n"
                "1. 確認雲端測試通過\n2. 套用到這個資料夾\n3. 再開一個 Magic Tool 視窗自動測試流暢度（約 1 分鐘，請不要點它）\n"
                "4. 通過才發佈給同事\n\n任何一步沒過都不會發佈，資料夾會恢復原狀。要開始嗎？", parent=self.root):
            return
        r = updater.launch_receive()
        if r is not True:
            messagebox.showerror("收更新", f"沒辦法開啟收更新：{r}", parent=self.root)
            return
        self._hide_pending()
        self.status("收更新執行中（看命令列視窗）。完成後這裡會提示重新開啟。", "info")
        self._receive_started = time.time()
        self.root.after(5000, self._watch_receive)

    def _watch_receive(self, tries=0):
        """等收更新結束（它會寫 receive_result.json）：成功 → 提示重新開啟；沒過 → 狀態列說明。最多等 30 分鐘。"""
        from .. import updater
        if self.dead:
            return
        r = updater.read_receive_result()
        if r and r.get("finished", 0) >= self._receive_started:
            new = str(r.get("version") or "")
            if r.get("ok") and new and updater.parse_version(new) > updater.parse_version(__version__):
                self.status(f"已發佈 v{new}", "ok")
                if messagebox.askyesno("收更新完成", f"已經發佈 v{new}（目前開著的是 v{__version__}）。\n現在重新開啟嗎？",
                                       parent=self.root):
                    self.restart()
            elif r.get("ok"):
                self.status("收更新完成", "ok")
            else:
                self.status("收更新沒有完成，沒有發佈（看命令列視窗的訊息）", "warn")
                self.root.after(1000, self.check_pending)
            return
        if tries < 360:
            self.root.after(5000, lambda: self._watch_receive(tries + 1))

    def _maybe_whats_new(self):
        if self.dead:
            return
        dlg = getattr(self, "_recover_dlg", None)
        try:
            if dlg is not None and dlg.winfo_exists():       # 先回答要不要復原，再看更新了什麼
                self.root.after(1500, self._maybe_whats_new)
                return
        except tk.TclError:
            pass
        if self._busy_hands():                               # v0.40：正在畫圖 / 拖曳 / 打字：等手停下來再跳
            self.root.after(1000, self._maybe_whats_new)
            return
        from .. import updater
        since = self.state.pop("updated_from", None) or self.state.get("last_seen_version")
        self.state["last_seen_version"] = __version__
        self.save_state_soon()
        if not since or updater.parse_version(__version__) <= updater.parse_version(since):
            return
        self.state["new_from"] = since                      # 這次更新新增的功能：提示列、搜尋標「新」，用過就不標
        rel = updater.read_release()
        entries = [(v, d, n) for v, d, n in updater.all_notes(rel)
                   if updater.parse_version(since) < updater.parse_version(v) <= updater.parse_version(__version__)]
        if entries:
            self.show_whats_new(entries, since)

    def _busy_hands(self):
        """使用者正在操作：最近 3 秒有按鍵 / 滑鼠，或 Flake 頁正在畫（矩形、多邊形、量距離…還沒結束）。"""
        if time.monotonic() - getattr(self, "_last_input", 0) < 3.0:
            return True
        pg = getattr(self, "pages", {}).get("Flake") if isinstance(getattr(self, "pages", None), dict) else None
        mode = getattr(pg, "mode", "select") if pg is not None else "select"
        return mode not in (None, "select")

    def show_whats_new(self, entries, since):
        from .notes_dialog import NotesDialog
        return NotesDialog(self.root, "這版新增了什麼", f"已更新到 v{__version__}（上次是 v{since}）", entries,
                           buttons=(("好", "ok"),))

    def restart(self):
        self.close(restart=True)

    def close(self, restart=False):
        if self.dead:
            return
        try:                                              # 還開著的編輯視窗（樣品步驟、結果）：寫最後一份暫存
            from .drafts import flush_all
            flush_all(self)
        except Exception:
            pass
        try:                                              # v0.81：開不到 20 秒就關，開軟體的紀錄也要寫（logs/startup.log）
            from . import startup_trace
            tr = startup_trace.current()
            if tr is not None:
                tr.flush()
        except Exception:
            pass
        for p in list(getattr(self, "pages", {}).values()):
            fl = getattr(p, "flush", None)            # 例如 AFM 的量測紀錄：還沒寫進檔案的先寫
            if callable(fl):
                try:
                    fl()
                except Exception:
                    pass
        ai = getattr(self, "ai", None)
        if ai is not None:
            ai.close()                                   # AI 連線：關掉、刪掉連線資訊
        self.save_state()
        self.dead = True
        try:
            from .. import updater as _U
            _U.heartbeat_clear()                         # v0.54：收更新知道這個視窗關掉了
        except Exception:
            pass
        sw = getattr(self, "stallwatch", None)
        if sw is not None:
            sw.stop()
        self.executor.shutdown(wait=False, cancel_futures=True)
        if restart:
            try:
                from ..install import pythonw_path
                subprocess.Popen([pythonw_path(), "-m", "magic", "app"], cwd=str(S.TOOL_ROOT))
            except Exception:
                pass
        try:                                             # v0.111：拖放接手的訊息處理還回去，再關視窗
            from . import dropfiles as DF
            DF.uninstall(self.root)
            if getattr(self, "flake_win", None) is not None:
                DF.uninstall(self.flake_win)
        except Exception:
            pass
        self.root.destroy()


LOOK = {"t": None}     # 這次打開時套用的 Yeep Hub 共用外觀（prefs.json 的 t；沒有 = None）


def prepare(root):
    """建立視窗前：字型、介面大小、matplotlib 樣式。"""
    from tkinter import font as tkfont
    from ..core import plotstyle
    gs_ = S.load_gui_state()
    from ..core import yeeplink
    look = yeeplink.shared_prefs()                         # v0.65.0：Yeep Hub「其他軟體跟著 Yeep Hub 的外觀」
    LOOK["t"] = look.get("t")
    T.apply_theme(yeeplink.look_theme(gs_.get("theme", T.DEFAULT_THEME), look, T.THEMES))   # v0.40：外觀 A / B / C（v0.68.0 預設 A）
    T.pick_fonts(tkfont)
    T.apply_scaling(root, gs_.get("ui_scale", "auto"))
    fs = look.get("font_scale")
    if fs and abs(float(fs) - 1.0) > 1e-6:                 # 共用的字大小：乘在自己的介面大小上
        T.apply_scaling(root, round(T.UI_FACTOR * float(fs), 3))
    try:                                                   # v0.119：輸入框、下拉選單和介面用同一種字（v0.40～0.118 是等寬字：中文會換成另一種字型，
        spec = "{%s} %d" % (T.FONT_FAMILY, T.level(9))   # 整個畫面看起來像兩個軟體）。介面字型的數字本來就一樣寬，座標、µm 照樣上下對齊
        root.option_add("*TEntry.font", spec)
        root.option_add("*TCombobox.font", spec)
        root.option_add("*TSpinbox.font", spec)
    except tk.TclError:
        pass
    root.option_add("*highlightColor", T.FOCUS or T.CHECK_ON)      # v0.114：正在打字的框（以前是黑色的粗框）
    for k, v in (("background", T.FIELD), ("foreground", T.TEXT), ("selectBackground", T.mix_color(T.CHECK_ON, T.CARD, 0.78)),
                 ("selectForeground", T.TEXT), ("highlightBackground", T.BORDER)):
        root.option_add("*Listbox." + k, v)                          # v0.114：沒有寫顏色的清單，深色外觀時以前是白底
        if k.startswith("select"):
            root.option_add("*Text." + k, v)                         # v0.120：大的文字框反白也一樣
    for c in ("Text", "Listbox"):                                    # v0.120：沒寫外框的，Tk 預設是凹下去的灰框 → 淡的細框
        for k, v in (("relief", "flat"), ("borderWidth", 0), ("highlightThickness", 1), ("highlightBackground", T.LINE)):
            root.option_add(f"*{c}.{k}", v)
    for k, v in (("background", T.FIELD), ("foreground", T.TEXT), ("insertBackground", T.TEXT), ("padX", T.px(6)), ("padY", T.px(4))):   # 字不貼著框
        root.option_add("*Text." + k, v)
    gilshare.install()                                      # v0.115.0：背景在算東西時，切頁、打字不用等
    plotstyle.apply()
    from ..core import mpltext
    mpltext.install()                                       # v0.114：圖上同樣的字只排一次（畫圖、平移、改大小快一點；結果一樣）
    from . import cjk_wrap, mpl_dpi, skin
    skin.install()                                         # v0.106.0：圓角按鈕、自己畫的圖示
    mpl_dpi.install()
    cjk_wrap.install_tk()


def run_gui(path=None):
    root = tk.Tk()
    prepare(root)
    App(root, path)
    root.mainloop()
