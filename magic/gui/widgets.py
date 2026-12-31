"""自訂元件（取自 LowTempAnalysis）：卡片、可捲動區塊、機台切換鈕、功能卡片清單、分隔區塊。"""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk

from ..core.panes import fit_text
from . import theme as T


def _bg_of(w):
    try:
        return str(w.cget("bg"))
    except (tk.TclError, AttributeError):
        return T.BG


def card(parent, pad=12):
    from .skin import CardCanvas
    outer = CardCanvas(parent, bg=_bg_of(parent))          # v0.106.0：圓角
    inner = tk.Frame(outer, bg=T.CARD)
    inner.pack(fill="both", expand=True, padx=pad, pady=pad)
    return outer, inner


def first_part(text, least=10, rest=12):
    """長的說明 → 第一句（到第一個「。」或「；」為止，括號裡面的不算）；後面剩不多、或只有一句 → 照原樣。"""
    t = str(text or "").strip()
    deep = 0
    for i, c in enumerate(t):
        deep += (c in "（(「") - (c in "）)」")
        if c in "。；\n" and deep <= 0 and i >= least:
            return t[:i] if len(t) - i - 1 > rest else t
    return t


def fold_hint(lab, text, state=None, key="long_help"):
    """v0.117.0：長的說明平常只顯示第一句，後面接「⋯」，點一下看全部、再點一下收起來。
    state = 記住「平常就要顯示全部」的 dict（分析的說明用；沒給 = 只管這一個標籤）。"""
    lab._long, lab._short = str(text or "").strip(), first_part(text)
    if state is not None:
        lab._open = bool(state.get(key, False))
    if not hasattr(lab, "_open"):
        lab._open = False

    def show():
        two = lab._long != lab._short
        lab.configure(text=lab._long if lab._open or not two else lab._short + "　⋯", cursor="hand2" if two else "")
        lab._tip_text = "" if not two else ("點一下收起來，只留第一句" if lab._open else lab._long)

    def click(e=None):
        if lab._long != lab._short:
            lab._open = not lab._open
            if state is not None:
                state[key] = lab._open
            show()
    if not getattr(lab, "_fold_bound", False):
        lab._fold_bound = True
        lab._fold_click = click
        lab.bind("<Button-1>", lambda e: lab._fold_click(), add="+")
        from . import keynav
        keynav.one(lab, lambda: lab._fold_click())             # v0.127.0：Tab 走到、Enter 打開
    lab._fold_click = click
    show()
    return lab


def iconize(lab, size=14, color=None):
    """v0.116.0：文字標籤（tk.Label）最前面的符號字換成自己畫的圖示（按鈕本來就會自動換）。沒有對應的圖 → 照原樣。"""
    from . import icons as I
    name, rest = I.split(lab.cget("text"))
    if name:
        lab._icon = I.photo(lab, name, T.px(size), color or str(lab.cget("fg")), on=str(lab.cget("bg")))
        lab.configure(text=" " + rest, image=lab._icon, compound="left")
    return lab


def section_title(parent, text, icon=None, color=None):
    row = tk.Frame(parent, bg=T.CARD)
    if icon:
        from . import skin as K
        name = K.I.split(icon)[0]
        ic = K.icon_label(row, name, 18, color) if name else tk.Label(row, text=icon, bg=T.CARD, fg=color or T.MUTED, font=T.font(12, "bold"))
        ic.pack(side="left", padx=(0, 6))
    lab = tk.Label(row, text=text, bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"))
    lab.pack(side="left")
    return row, lab


ROW_CLICK_CLASSES = ("Frame", "Label", "Canvas", "TFrame", "TLabel")   # 點了不會做別的事的元件（按鈕、輸入框照常）


def row_toggle(row, command, cursor="hand2"):
    """v0.64（使用者 2026-12-11 的規則）：「展開 / 收起」點整列都可以，不只文字（按鈕）能點。
    row 本身的空白處、裡面的標籤（Label、Frame）點一下 = command()；按鈕、勾選框、輸入框照常做自己的事。
    之後才加進 row 的標籤不會自動接上（要的話再呼叫一次）。回傳接上的元件數。"""
    def click(e):
        try:
            command()
        except tk.TclError:
            pass
        return "break"
    n = 0
    todo = [row]
    while todo:
        w = todo.pop()
        try:
            cls = w.winfo_class()
        except tk.TclError:
            continue
        if w is not row and cls not in ROW_CLICK_CLASSES:
            continue
        if getattr(w, "_row_toggle", None) is None:
            w.bind("<Button-1>", click, add="+")
            w._row_toggle = command
            if cursor:
                try:
                    w.configure(cursor=cursor)
                except tk.TclError:
                    pass
            n += 1
        try:
            todo.extend(w.winfo_children())
        except tk.TclError:
            pass
    return n


def keep_figure_fit(canvas):
    """額外視窗裡的 matplotlib 圖：視窗出現後，把圖的大小對齊畫布的實際大小。

    Windows 螢幕縮放（125%、150%…）時，舊版 matplotlib 在視窗出現（<Map>）時會依縮放把圖放大，
    但畫布被版面限制住、沒有收到 <Configure>，圖就比畫布大、下面被切掉（跑版）。
    回傳 fit()，需要時也可以直接呼叫。"""
    w = canvas.get_tk_widget()

    def fit():
        try:
            ww, wh = int(w.winfo_width()), int(w.winfo_height())
        except tk.TclError:
            return False
        if ww < 20 or wh < 20:
            return False
        try:
            fw, fh = canvas.get_width_height(physical=True)
        except TypeError:                      # 很舊的 matplotlib
            fw, fh = (int(v) for v in canvas.figure.bbox.size)
        if abs(fw - ww) <= 1 and abs(fh - wh) <= 1:
            return False

        class _Size:
            width, height = ww, wh
        canvas.resize(_Size())
        canvas.draw_idle()
        return True

    def later(_=None):
        w.after_idle(fit)
        w.after(200, fit)                      # 有些電腦視窗出現後還會再調整一次大小
    w.bind("<Map>", later, add="+")
    return fit


def layout_storm(obj, limit=40, window=1.0):
    """同一個元件在 window 秒內重排超過 limit 次 → True（呼叫的人就先不排）。
    排版互相影響（換行 → 變高 → 捲軸出現 → 變窄 → 再換行…）在某些字型 / 螢幕大小會停不下來，
    Tk 的 update() 就永遠不會回來（macOS 小螢幕遇過）；這裡當保險絲，過一會兒自動恢復。"""
    import time
    now = time.monotonic()
    t0, n = getattr(obj, "_storm", (now, 0))
    if now - t0 > window:
        t0, n = now, 0
    obj._storm = (t0, n + 1)
    return n + 1 > limit


def grab_active(root):
    """現在有沒有視窗或下拉選單抓住滑鼠（grab）。

    不用 root.grab_current()：下拉選單（Combobox）打開時，grab 在 Tk 內部的 popdown 視窗上，
    grab_current() 要把它換成 Python 元件時會出錯（KeyError: 'popdown'）。這裡只看 Tk 給的路徑字串。"""
    try:
        return bool(str(root.tk.call("grab", "current")).strip())
    except tk.TclError:
        return False


def focused(widget):
    """現在有鍵盤焦點的元件；焦點在下拉選單（Tk 內部的 popdown）或別的程式時回傳 None，不會出錯。"""
    try:
        return widget.focus_get()
    except (KeyError, tk.TclError):
        return None


def set_if_changed(widget, **opts):
    """只有設定值真的改變時才 configure：頁面每次重新顯示都會收到 <Configure>，
    無條件重設（例如 wraplength）會讓 Tk 多排版、重畫一輪，切換機台就變慢。"""
    changed = {}
    for k, v in opts.items():
        try:
            if str(widget.cget(k)) != str(v):
                changed[k] = v
        except tk.TclError:
            changed[k] = v
    if changed:
        widget.configure(**changed)
        if "text" in changed and getattr(widget, "_fit_check", None) is not None:
            try:                                          # 會自己換行的文字：字變長、寬度沒變時不會有 <Configure>，馬上檢查一次
                if widget.winfo_ismapped():
                    widget._fit_check()
            except tk.TclError:
                pass


class Chip(tk.Canvas):
    """小標籤（「2 個檔案」）：兩端全圓。沒有字時看不見（不會留一個空的灰色小方塊）。"""

    def __init__(self, parent, text="", fg=None, bg=None):
        super().__init__(parent, bg=_bg_of(parent), highlightthickness=0, bd=0, width=1, height=1)
        from tkinter import font as tkfont
        self.text, self._fg, self._chip_bg = "", fg or T.MUTED, bg or T.CHIP
        self._f = tkfont.Font(root=self, font=T.font(9, "bold"))
        self.set(text)

    def set(self, text, fg=None, bg=None):
        from . import skin as K
        self.text, self._fg, self._chip_bg = str(text), fg or self._fg, bg or self._chip_bg
        self.delete("all")
        empty = not self.text.strip()
        w, h = (1, 1) if empty else (self._f.measure(self.text) + T.px(18), self._f.metrics("linespace") + T.px(5))
        self.configure(width=w, height=h)
        if not empty:
            K.rr(self, 0, 0, w, h, self._chip_bg, r=h // 2)
            self.create_text(w / 2, h / 2, text=self.text, font=self._f, fill=self._fg)

    def cget(self, k):
        return self.text if k == "text" else super().cget(k)


def _zoom_mod(e):
    from .zoom import is_zoom_wheel
    return is_zoom_wheel(e)


# ---------------------------------------------------------------------------------------------- 滾輪
# 全部的捲動區塊共用一個滾輪處理（綁在 "all"，只綁一次）：捲「滑鼠底下」的那一塊。
# 以前每個 ScrollFrame 滑鼠進來時 bind_all、離開時 unbind_all：開了說明卡片這類新視窗時，
# 主視窗那一塊「離開」會把剛綁好的取消掉 → 說明卡片轉滾輪沒反應；Windows 的滾輪又只送給有焦點的元件。
_SELF_SCROLL = ("Text", "Treeview", "Listbox")      # 自己會捲的元件：滑鼠在它上面而且還捲得動 → 捲它


def wheel_units(e):
    """滾輪 → 捲幾格（正 = 往下）。Windows 一格 delta = 120；Mac 是小的數字；Linux 是 Button-4 / 5。"""
    num = getattr(e, "num", None)
    if num == 4:
        return -2
    if num == 5:
        return 2
    d = getattr(e, "delta", 0) or 0
    if abs(d) >= 120:
        return int(-d / 120) * 2
    return -1 if d > 0 else 1 if d < 0 else 0


def _can_scroll(w):
    try:
        top, bottom = (float(v) for v in w.yview())
    except (tk.TclError, AttributeError, ValueError, TypeError):
        return False
    return not (top <= 0 and bottom >= 1)


def wheel_dispatch(e):
    """滾輪：捲滑鼠底下的捲動區塊（說明卡片、設定、參數面板…），不用先點一下；
    滑鼠在清單、文字框上而且它還捲得動 → 捲那個清單（有焦點的話它自己會捲）。Ctrl + 滾輪讓給圖縮放。"""
    if _zoom_mod(e):
        return None
    try:
        w = e.widget.winfo_containing(e.x_root, e.y_root)
    except (tk.TclError, KeyError, AttributeError):      # KeyError：Tk 內部的元件（例如下拉選單）
        return None
    n = wheel_units(e)
    if not n:
        return None
    while w is not None:
        own = getattr(w, "_own_wheel", None)
        if own:                                        # 自己處理滾輪的元件（照片、Flake 畫布的縮放）
            if callable(own):
                try:
                    own(e)
                except Exception:
                    pass
            return "break"
        if isinstance(w, ScrollFrame):
            if w._scroll(n):
                return "break"
        else:
            try:
                cls = w.winfo_class()
            except tk.TclError:
                return None
            if cls in _SELF_SCROLL and _can_scroll(w):
                if w is not e.widget:                  # 有焦點的就是它：它自己的綁定已經捲過了
                    w.yview_scroll(n, "units")
                return "break"
        w = getattr(w, "master", None)
    return None


def install_wheel(widget):
    """裝一次全域的滾輪處理（每個 Tk 只裝一次）。"""
    try:
        root = widget._root()
    except AttributeError:
        return
    if getattr(root, "_magic_wheel", False):
        return
    root._magic_wheel = True
    for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        root.bind_all(seq, wheel_dispatch, add="+")


FLIP_LIMIT = 3          # v0.72：捲軸 1.5 秒內出現 / 消失超過這麼多次 → 固定顯示（不會來回跳、畫面停不下來）
FLIP_WINDOW_S = 1.5


def _may_hide(bar):
    """捲軸要藏起來之前問一下：最近來回切太多次（藏起來變寬 → 自動換行的內容變矮 / 變高 → 又要捲）就不藏，固定顯示。
    v0.71 只看「藏起來只會變矮」，但會換行的按鈕列（WrapRow）在兩種寬度之間會互相觸發（雲端 Linux 字型下 8 秒 20 萬個事件）。"""
    import time as _t
    if getattr(bar, "_scroll_pinned", False):
        return False
    now = _t.monotonic()
    flips = [x for x in getattr(bar, "_scroll_flips", []) if now - x < FLIP_WINDOW_S] + [now]
    bar._scroll_flips = flips
    if len(flips) > FLIP_LIMIT:
        bar._scroll_pinned = True
        return False
    return True


def auto_scroll(bar, show):
    """v0.71：捲軸只在放不下時出現。回傳給 yscrollcommand / xscrollcommand 用的函式；
    show() 把捲軸排回原位（pack / grid 都可以），不用時 pack_forget / grid_remove。
    v0.72：來回切太多次就固定顯示（_may_hide）。"""
    def setter(lo, hi):
        bar.set(lo, hi)
        need = float(lo) > 0.0 or float(hi) < 1.0
        try:
            if need and not bar.winfo_manager():
                show()
            elif not need and bar.winfo_manager() and _may_hide(bar):
                (bar.grid_remove if bar.winfo_manager() == "grid" else bar.pack_forget)()
        except tk.TclError:
            pass
    return setter


class LazyColumns:
    """v0.122：欄位很多、要橫向捲的表格：只把「看得到的＋後面一欄」交給 Tk 畫，捲到哪裡補到哪裡。
    Tk 的 Treeview 會連捲到畫面外的欄位也畫：蝕刻紀錄 16 欄只看得到 6 欄，每次切到 Etching 都多畫 10 欄
    （中欄三分之一的時間）。捲軸照全部欄位的寬度算，看起來、用起來和原本一樣；拖欄寬、Shift＋滾輪也會跟著補。
    LazyColumns(表格, 橫向捲軸)：兩邊的 command / xscrollcommand 都由它接。欄位不能是 stretch（寬度會跟著變）。"""

    STEP = 40                                              # Shift＋滾輪一格、按捲軸箭頭一下捲幾點（Tk 原本是 1 點，捲不動）

    def __init__(self, tree, bar):
        self.tree, self.bar = tree, bar
        self.n = len(tree["columns"])
        tree.configure(xscrollcommand=self._moved)
        bar.configure(command=self.xview)
        tree.bind("<Shift-MouseWheel>", lambda e: self._wheel(-1 if e.delta > 0 else 1))
        tree.bind("<Shift-Button-4>", lambda e: self._wheel(-1))
        tree.bind("<Shift-Button-5>", lambda e: self._wheel(1))

    def _ends(self):
        """[樹狀欄右邊, 第 1 欄右邊, 第 2 欄右邊, …]（點；從表格內容最左邊算起）"""
        t = self.tree
        x = int(t.column("#0", "width")) if "tree" in str(t.cget("show")) else 0
        out = [x]
        for c in t["columns"]:
            x += int(t.column(c, "width"))
            out.append(x)
        return out

    def _show(self, left, ends):
        """從 left 開始看的時候要交給 Tk 哪幾欄 → 欄數；有變才改 displaycolumns。"""
        right = left + max(self.tree.winfo_width(), 1)
        n = next((i for i, x in enumerate(ends) if x >= right), len(ends) - 1)
        n = max(1, min(n + 1, len(ends) - 1))              # 多留一欄：捲一點點不用重排
        if n != self.n:
            self.n = n
            self.tree.configure(displaycolumns=tuple(self.tree["columns"])[:n])
        return n

    def left(self, ends=None):
        """現在捲到第幾點。"""
        ends = ends or self._ends()
        return float(self.tree.xview()[0]) * ends[self.n]

    def _moved(self, lo, hi):
        try:
            ends = self._ends()
            left = float(lo) * ends[self.n]
            self._show(left, ends)
            full = max(ends[-1], 1)
            self.bar.set(min(left / full, 1.0), min((left + self.tree.winfo_width()) / full, 1.0))
        except tk.TclError:
            pass

    def goto(self, left):
        """捲到第 left 點（超過就停在最右邊）。"""
        ends = self._ends()
        left = max(0.0, min(float(left), ends[-1] - self.tree.winfo_width()))
        n = self._show(left, ends)
        self.tree.xview_moveto(left / max(ends[n], 1))
        return left

    def xview(self, what, value, unit=None):
        """橫向捲軸的指令（moveto 比例 / scroll 幾格 units|pages）。"""
        if what == "moveto":
            return self.goto(float(value) * self._ends()[-1])
        step = self.tree.winfo_width() * 0.9 if str(unit).startswith("p") else T.px(self.STEP)
        return self.goto(self.left() + int(value) * step)

    def _wheel(self, d):
        self.xview("scroll", d, "units")
        return "break"


class ScrollFrame(tk.Frame):
    """可上下捲動的區塊；內容放在 self.body。滑鼠在裡面任何地方（文字、圖、按鈕上）轉滾輪都會捲。"""

    def __init__(self, parent, bg=None, auto_hide=True, **kw):
        bg = bg or T.CARD
        super().__init__(parent, bg=bg, **kw)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.body = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.sb.pack(side="right", fill="y")
        # v0.71：全部看得到時不顯示捲軸（內容變多、要捲了才出現）。v0.72：來回切太多次就固定顯示（_may_hide）
        self.auto_hide = auto_hide
        self.canvas.configure(yscrollcommand=self._yset if auto_hide else self.sb.set)
        self._sr = None
        self._bw = None
        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)
        install_wheel(self)

    def _yset(self, first, last):
        self.sb.set(first, last)
        need = not (float(first) <= 0.0 and float(last) >= 1.0)
        try:
            if need and not self.sb.winfo_manager():
                self.sb.pack(side="right", fill="y", before=self.canvas)   # 先排捲軸：視窗再窄也不會被擠掉
            elif not need and self.sb.winfo_manager() and _may_hide(self.sb):
                self.sb.pack_forget()
        except tk.TclError:
            pass

    def _on_body(self, _=None):
        sr = self.canvas.bbox("all")
        if sr != self._sr:                    # 沒變就不要重設（重設會讓 Tk 再排版、重畫一次）
            self._sr = sr
            self.canvas.configure(scrollregion=sr)

    def _on_canvas(self, e):
        if e.width != self._bw:
            self._bw = e.width
            self.canvas.itemconfigure(self._win, width=e.width)

    def _scroll(self, n):
        """捲 n 格；整個都看得到（捲不動）回傳 False，讓外面那一層捲。"""
        top, bottom = self.canvas.yview()
        if top <= 0 and bottom >= 1:
            return False
        self.canvas.yview_scroll(n, "units")
        return True

    def _on_wheel(self, e):
        if _zoom_mod(e):                       # Ctrl + 滾輪 = 放大縮小圖，不捲動
            return
        n = wheel_units(e)
        if n:
            self._scroll(n)

    def to_top(self):
        self.canvas.yview_moveto(0)

    def see(self, w):
        """捲到看得到元件 w（功能搜尋、導覽「指給我看」用）。"""
        self.update_idletasks()
        bh = max(self.body.winfo_height(), 1)
        ch = self.canvas.winfo_height()
        if bh <= ch:
            return
        y = w.winfo_rooty() - self.body.winfo_rooty()
        top, bottom = self.canvas.yview()
        if top * bh <= y and y + w.winfo_height() <= bottom * bh:
            return
        self.canvas.yview_moveto(max(0.0, (y - ch / 3) / bh))


def tknum(v, default=0.0):
    """Tk 設定值 → 數字。Python 3.9（Tk 8.6.12）的 cget 有時回傳 Tcl_Obj（例如 wraplength、padx），
    float() / int() 直接轉會出錯；先轉成字串。空白 → default。"""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v if v is not None else "").strip()
    if not s:
        return float(default)
    try:
        return float(s)
    except ValueError:
        return float(default)


class WrapRow(tk.Frame):
    """一排按鈕：寬度不夠就自動換到下一行（不會被擠扁、文字不會被切掉）。

    row = WrapRow(parent); ttk.Button(row, …) 建好之後 row.add(按鈕, side="left" / "right", expand=False)。
    依目前寬度把元件分到幾行；分法沒變就不重排（切換頁面時不會多做事）。"""

    def __init__(self, parent, bg=None, padx=4, pady=2, **kw):
        super().__init__(parent, bg=bg if bg is not None else parent.cget("bg"), **kw)
        self.padx, self.pady = padx, pady
        self._items = []
        self._rows = []
        self._plan = None
        self._width = 0
        # 自己決定要多寬多高：寬度一律要「排成一行」的寬度（不隨目前分成幾行改變），高度照目前的行數。
        # 否則外面依需要寬度給空間時（grid 沒有 weight、pack 沒有 fill）會「變窄 → 換行 → 需要變小 → 更窄…」來回跳
        self.pack_propagate(False)
        self.bind("<Configure>", self._on_conf, add="+")
        # 樣式（字型、按鈕大小）改了：ttk 按鈕要的大小會變，但這一排的寬度沒變就不會收到 <Configure>，
        # 高度還是舊的（最高的那個按鈕會被切掉）。所以樣式改了也重新算一次要多高
        self.bind("<<ThemeChanged>>", lambda e: self._schedule(), add="+")
        # 切到這一頁（藏著的時候按鈕換了字 / 圖示、轉圈圈的圖）：顯示出來再對一次高度
        self.bind("<Map>", lambda e: self._verify_soon() if e.widget is self else None, add="+")

    def _verify_soon(self, ms=30):
        if self._width > 1 and getattr(self, "_vjob", None) is None:
            try:
                self._vjob = self.after(ms, self._verify)
            except tk.TclError:
                self._vjob = None

    def _request_size(self, rows):
        hidden = getattr(self, "_hidden", set())
        fullw = self.__dict__.setdefault("_fullw", {})
        comp = getattr(self, "_compact", {})
        compact = getattr(self, "_is_compact", False)
        nat, first = 0, True
        for w, side, exp, px in self._items:
            if w in hidden:
                continue
            rw = w.winfo_reqwidth()
            if compact and w in comp:
                rw = fullw.get(w, rw)                       # 只顯示圖示時：還是用完整文字的寬度
            else:
                fullw[w] = rw
            nat += rw + (0 if first else px)
            first = False
        h = 0
        for k, r in enumerate(rows):
            if r:
                h += max(self._items[i][0].winfo_reqheight() for i in r) + (self.pady if k else 0)
        want = (max(nat, 1), max(h, 1))
        if want != getattr(self, "_req", None):
            self._req = want
            tk.Frame.configure(self, width=want[0], height=want[1])

    def add(self, w, side="left", expand=False, padx=None, compact=None):
        """compact = 很窄時改顯示的短字（通常是圖示，例如 "⌫"）；滑鼠停上去會顯示完整文字。"""
        self._items.append((w, side, expand, self.padx if padx is None else padx))
        if compact:
            full = str(w.cget("text"))
            self._compact = getattr(self, "_compact", {})
            self._compact[w] = (full, compact)
            w._tip_label = full                                 # 滑鼠停上去：完整名稱 + 說明（tips.py）
        self._watch(w)
        self._plan = None
        self._relayout_soon()
        return w

    def _relayout_soon(self):
        """v0.46：一次加很多按鈕時只排一次（以前每加一個就整排重排一次：右欄重建時佔了好幾 ms）。
        閒下來（after_idle）就排；update_idletasks 也會先排好。"""
        if getattr(self, "_rl_job", None) is None:
            try:
                self._rl_job = self.after_idle(self._relayout_now)
            except tk.TclError:
                self._relayout()

    def _relayout_now(self):
        self._rl_job = None
        try:
            if self.winfo_exists():
                self._relayout()
        except tk.TclError:
            pass

    def add_head(self, text, store=None, key=None):
        """v0.41：一組按鈕前面的小標題（例如「結果」「重做」）：換行時會和後面那個按鈕放在同一行。
        store（dict）：可以點小標題收起 / 打開這一組（記在 store[key]；螢幕矮時省空間）。"""
        lab = tk.Label(self, text=text, bg=self.cget("bg"), fg=T.FAINT, font=T.font(8), padx=0)
        lab._wrap_head = True
        lab._head_text = text
        pad = self.padx * 3 if self._items else 0                   # 和前一組隔開一點
        self._items.append((lab, "left", False, pad))
        if store is not None:
            lab._fold = (store, key or text)
            lab.configure(cursor="hand2", text="▾ " + text)
            lab._tip_text = "點一下收起 / 打開這一組按鈕（會記住）"
            lab.bind("<Button-1>", lambda e: self.toggle_group(lab))
            if store.get(key or text):
                self.after_idle(lambda: self.set_group_folded(lab, True))
        self._plan = None
        self._relayout_soon()
        return lab

    def group_items(self, head):
        """小標題後面、到下一個小標題之前的元件。"""
        out, on = [], False
        for w, side, *_ in self._items:
            if w is head:
                on = True
                continue
            if on:
                if getattr(w, "_wrap_head", False):
                    break
                if side != "right":                      # 靠右的（例如「自動重畫」）不算這一組
                    out.append(w)
        return out

    def set_group_folded(self, head, folded):
        try:
            if not head.winfo_exists():
                return False
        except tk.TclError:
            return False
        mine = head.__dict__.setdefault("_fold_hidden", set())
        hidden = getattr(self, "_hidden", set())
        items = self.group_items(head)
        if folded:
            for w in items:
                if w not in hidden:
                    mine.add(w)
                    self.set_visible(w, False)
        else:
            for w in list(mine):
                self.set_visible(w, True)
            mine.clear()
        n = len(items)
        head.configure(text=(f"▸ {head._head_text}（{n}）" if folded else f"▾ {head._head_text}"),
                       fg=T.MUTED if folded else T.FAINT)
        fold = getattr(head, "_fold", None)
        if fold is not None:
            fold[0][fold[1]] = bool(folded)
        return True

    def toggle_group(self, head):
        folded = not bool(head.__dict__.get("_fold_hidden"))
        self.set_group_folded(head, folded)
        return folded

    def _watch(self, w):
        """元件之後改文字（例如「☁ 試算表（3）」「▶ 繼續製作」）→ 重新排一次；只顯示圖示時記住新的完整文字。"""
        if getattr(w, "_wrap_watched", False):
            return
        orig = w.configure
        row = self

        def configure(cnf=None, **kw):
            text = kw.get("text", cnf.get("text") if isinstance(cnf, dict) else None)
            if text is not None:
                try:
                    if str(text) == str(w.cget("text")):     # 文字沒變（常常重設同樣的字）→ 不用重排
                        text = None
                except (tk.TclError, IndexError, TypeError):
                    pass
            comp = getattr(row, "_compact", {})
            if text is not None and not getattr(row, "_internal", False) and w in comp:
                row.__dict__.get("_fullw", {}).pop(w, None)       # 完整文字的寬度要重新量
                comp[w] = (str(text), comp[w][1])
                w._tip_label = str(text)
                if getattr(row, "_is_compact", False):            # 只顯示圖示中：畫面上維持圖示
                    kw["text"] = comp[w][1]
                    if isinstance(cnf, dict):
                        cnf = {k: v for k, v in cnf.items() if k != "text"}
            r = orig(cnf, **kw)
            now = {**(cnf if isinstance(cnf, dict) else {}), **kw}
            wrap = "wraplength" in now or "height" in now                  # 折行變了、畫布自己變高變矮（v0.117：處理流程三行 → 兩行，下面空一塊）：這一排的高度也要跟著
            if (text is not None or wrap) and not getattr(row, "_internal", False):
                row._schedule()
            return r
        try:
            w.configure = w.config = configure
            w._wrap_watched = True
        except Exception:
            pass

    def _schedule(self):
        if getattr(self, "_job", None) is None:
            try:
                self._job = self.after_idle(self._refresh)
            except tk.TclError:
                self._job = None

    def _refresh(self):
        self._job = None                                    # 分行沒變就不重新擺放（文字變長變短 pack 自己會調整）
        try:
            self._relayout()
        except tk.TclError:
            pass

    def _verify(self):
        """排好之後實際檢查：有元件拿到的寬度比需要的小（字型、縮放、外框差幾個像素），就當成可用寬度再少一點重排。"""
        self._vjob = None
        try:
            if not self.winfo_ismapped():
                return
            hidden = getattr(self, "_hidden", set())
            deficit = max([w.winfo_reqwidth() - w.winfo_width() for w, *_ in self._items
                           if w not in hidden and w.winfo_ismapped()] or [0])
            short = any(w.winfo_height() + 1 < w.winfo_reqheight() for w, *_ in self._items
                        if w not in hidden and w.winfo_ismapped())
        except tk.TclError:
            return
        if short and self._plan is not None:              # 有元件比要的矮：高度用現在每個元件要的高度重算
            before = getattr(self, "_req", None)
            self._request_size([list(r) for r in self._plan[0]])
            if getattr(self, "_req", None) == before and getattr(self, "_short_fix", 0) < 3:
                self._short_fix = getattr(self, "_short_fix", 0) + 1     # 高度沒變還是被切掉：整排重新排（最多 3 次）
                self._plan = None
                self._relayout()
                return
        if deficit > 1 and getattr(self, "_slack", 0) < 120:
            self._slack = getattr(self, "_slack", 0) + deficit + 2
            self._plan = None
            self._relayout()

    def set_visible(self, w, show=True):
        """顯示 / 隱藏其中一個元件（例如「建立紀錄檔」只有還沒有紀錄檔時才出現）。"""
        hidden = getattr(self, "_hidden", set())
        self._hidden = hidden
        if (w not in hidden) == bool(show):
            return
        (hidden.discard if show else hidden.add)(w)
        self._plan = None
        self._relayout()

    def _on_conf(self, e):
        if abs(e.width - self._width) > 1:
            self._width = e.width
            self._slack = 0
            self._relayout()

    def _set_compact(self, on):
        comp = getattr(self, "_compact", {})
        if not comp or getattr(self, "_is_compact", False) == on:
            return
        self._is_compact = on
        self._internal = True
        try:
            self._apply_compact(comp, on)
        finally:
            self._internal = False

    def _apply_compact(self, comp, on):
        fullw = self.__dict__.setdefault("_fullw", {})
        for w, (full, short) in comp.items():
            try:
                if on:
                    fullw[w] = w.winfo_reqwidth()           # 記住完整文字的寬度：之後不用換回去就知道放不放得下
                w.configure(text=short if on else full)
                if w.winfo_class() == "TButton":
                    # ttk 按鈕有預設最小寬度（約 11 個字），只換文字不會變窄：只顯示圖示時把最小寬度拿掉
                    if on:
                        if not hasattr(w, "_full_width"):
                            w._full_width = w.cget("width")
                        w.configure(width=-1)
                    elif hasattr(w, "_full_width"):
                        w.configure(width=w._full_width)
            except tk.TclError:
                pass

    def _total(self):
        """排成一行要多寬（第一個前面不留空，和 _request_size 要的寬度一樣）。"""
        hidden = getattr(self, "_hidden", set())
        its = [(w, px) for w, _, _, px in self._items if w not in hidden]
        return sum(w.winfo_reqwidth() + px for w, px in its) - (its[0][1] if its else 0)

    def _total_full(self):
        """全部顯示完整文字時的總寬度（只顯示圖示中：用之前量到的寬度，不用真的換回去量）。量不到 → None。"""
        hidden = getattr(self, "_hidden", set())
        fullw = self.__dict__.get("_fullw", {})
        comp = getattr(self, "_compact", {})
        tot = 0
        for w, _, _, px in self._items:
            if w in hidden:
                continue
            if w in comp:
                if w not in fullw:
                    return None
                tot += fullw[w] + px
            else:
                tot += w.winfo_reqwidth() + px
        return tot

    def _relayout(self):
        if layout_storm(self, 400):                         # 正常一次最多幾十次（一個一個藏 / 顯示按鈕）；停不下來時才會到幾百
            if getattr(self, "_storm_job", None) is None:   # 過一會兒補排一次，最後的樣子才會對
                def later():
                    self._storm_job = None
                    self._storm = (0.0, 0)
                    self._plan = None
                    self._refresh()
                try:
                    self._storm_job = self.after(1200, later)
                except tk.TclError:
                    pass
            return
        width = self._width - getattr(self, "_slack", 0) if self._width > 1 else 10 ** 6
        if getattr(self, "_compact", None) and self._width > 1:
            # 放不下一行：先改成只顯示圖示；還是放不下才換行。變寬時多留一點空間再換回完整文字（不會一直跳）
            if not getattr(self, "_is_compact", False):
                if self._total() > width:
                    self._set_compact(True)
            else:
                full = self._total_full()
                if full is None:                            # 沒量過完整文字的寬度：換回去量一次
                    self._set_compact(False)
                    if self._total() + 12 > width:
                        self._set_compact(True)
                elif full + 12 <= width:                    # 只顯示圖示時每次重排都換來換去會一直重畫
                    self._set_compact(False)
        rows, used = [[]], 0
        hidden = getattr(self, "_hidden", set())
        items = self._items
        for i, (w, side, exp, px) in enumerate(items):
            if w in hidden:
                continue
            # v0.120：一行的第一個前面不留空。以前連第一個都算進去，pack(side="right") 剛好給到需要的寬度時永遠差 4 點 → 每次都換行
            #（Flake 的十幾個小視窗：「套用」一行、「取消」自己在下一行）
            need = w.winfo_reqwidth() + (px if rows[-1] else 0)
            if getattr(w, "_wrap_head", False):           # 小標題：和後面那一個一起換行（不會孤零零留在行尾）
                nxt = next((it for it in items[i + 1:] if it[0] not in hidden), None)
                if nxt is not None:
                    need += nxt[0].winfo_reqwidth() + nxt[3]
                if rows[-1] and used + need > width:
                    rows.append([])
                    used = 0
                rows[-1].append(i)
                used += w.winfo_reqwidth() + (px if rows[-1][0] != i else 0)
                continue
            if rows[-1] and used + need > width:
                rows.append([])
                used, need = 0, w.winfo_reqwidth()
            rows[-1].append(i)
            used += need
        plan = (tuple(tuple(r) for r in rows), getattr(self, "_is_compact", False))
        self._request_size(rows)
        if plan == self._plan:
            self._verify_soon()                             # 分法沒變：按鈕要的高度可能剛變（換成圖示的字比較高）
            return
        self._plan = plan
        while len(self._rows) < len(rows):
            self._rows.append(tk.Frame(self, bg=self.cget("bg")))
        for w, *_ in self._items:
            w.pack_forget()
        for k, fr in enumerate(self._rows):
            if k < len(rows):
                fr.pack(fill="x", pady=(0 if k == 0 else self.pady, 0))
            else:
                fr.pack_forget()
        for k, r in enumerate(rows):
            fr = self._rows[k]
            lefts = [i for i in r if self._items[i][1] != "right"]
            rights = [i for i in r if self._items[i][1] == "right"]
            for n, i in enumerate(lefts):
                w, _, exp, px = self._items[i]
                w.pack(in_=fr, side="left", padx=(0 if n == 0 else px, 0), fill="x" if exp else None, expand=exp)
                tk.Misc.tkraise(w, fr)                  # 不用 w.lift：Canvas 的 lift 是「把畫布上的圖往上排」
            for n, i in enumerate(reversed(rights)):
                w, _, exp, px = self._items[i]
                w.pack(in_=fr, side="right", padx=(px, 0) if n < len(rights) - 1 or lefts else (0, 0),
                       fill="x" if exp else None, expand=exp)
                tk.Misc.tkraise(w, fr)                  # 不用 w.lift：Canvas 的 lift 是「把畫布上的圖往上排」
        if self._width > 1 and getattr(self, "_vjob", None) is None:
            try:
                self._vjob = self.after(30, self._verify)
            except tk.TclError:
                self._vjob = None


def fit_label(label, pad=2):
    """文字跟著實際寬度換行（欄位變窄時不會被切掉）。

    只有「真的被擠到」（分到的寬度比需要的小）才換行；欄位變寬時再放寬或取消換行。
    不會因為換行後變窄又再縮一次（避免越縮越小的循環）；同一個元件調整次數有上限。"""
    import tkinter.font as tkfont

    def natural():
        try:
            f = tkfont.Font(root=label, font=label.cget("font"))
            return max((f.measure(x) for x in str(label.cget("text")).split("\n")), default=0)
        except (tk.TclError, ValueError):
            return 10 ** 6

    def on(e):
        check(e.width)

    def check(width):
        if layout_storm(label, 60):
            # 保險絲斷了（一秒內重排太多次）：先不排，但過一下再檢查一次（不然停下來時剛好被切掉的就一直切著）
            if not getattr(label, "_fit_retry", False):
                label._fit_retry = True

                def retry():
                    label._fit_retry = False
                    try:
                        if label.winfo_exists():
                            check(label.winfo_width())
                    except tk.TclError:
                        pass
                try:
                    label.after(450, retry)               # v0.40：快一點重排（字變大後比較常碰到）
                except tk.TclError:
                    label._fit_retry = False
            return
        n = getattr(label, "_fit_n", 0)
        try:
            inner = 2 * (int(float(str(label.cget("padx")))) + int(float(str(label.cget("bd")))) +
                         int(float(str(label.cget("highlightthickness")))))
        except (ValueError, tk.TclError):
            inner = 0
        # v0.97：在 WrapRow 裡的字，能用的寬度是「整排」的寬度（放不下時 WrapRow 會換到下一行，不會擠它），不是現在分到的寬度。
        # 電腦慢的時候這裡會比重排先跑到，拿到換字以前的舊寬度 → 誤折成兩行、那一排的高度沒跟上，字被切掉
        # （v0.96.0 收更新 12/23 18:42「③ 代入你的數字」高 23 < 需要 36）
        in_row = isinstance(label.master, WrapRow) and label.master._width > 1
        if in_row:
            width = max(width, label.master._width - getattr(label.master, "_slack", 0))
        avail = width - pad - inner
        if avail <= 30:
            return
        try:
            cur = int(float(str(label.cget("wraplength") or 0)))
        except (ValueError, tk.TclError):
            cur = 0
        new = None
        if width + 1 < label.winfo_reqwidth():             # 被擠到 → 換行（一定做：不會越縮越小，見上面）
            new = avail
        elif cur > 0 and avail > cur + 24 and n <= 60:     # 變寬了（多出比捲軸還寬的空間）→ 放寬
            new = 0 if natural() <= avail else avail       # 只有放寬會來回跳（捲軸出現 / 消失），所以只限制放寬的次數
        elif in_row and cur > 0 and n <= 60 and natural() <= avail:   # 整排放得下一行：折錯了的放回一行
            new = 0
        if new is not None and new != cur:
            label._fit_n = n + 1
            label.configure(wraplength=new)
            label.after(2000, lambda: setattr(label, "_fit_n", 0) if label.winfo_exists() else None)

    label.bind("<Configure>", on, add="+")
    label._fit_label = True
    label._fit_check = lambda: check(label.winfo_width())      # 給需要的地方自己再檢查一次（例如顯示出來時）
    # 之後換了比較長的文字、但欄位寬度沒變（不會有 <Configure>）：改完文字再檢查一次
    orig = label.configure

    def configure(cnf=None, **kw):
        text = kw.get("text", cnf.get("text") if isinstance(cnf, dict) else None)
        changed = False
        if text is not None:
            try:
                changed = str(text) != str(label.cget("text"))
            except tk.TclError:
                changed = True
        r = orig(cnf, **kw)
        if changed:
            def later():
                try:
                    if label.winfo_exists() and label.winfo_ismapped():
                        check(label.winfo_width())
                except tk.TclError:
                    pass

            def soon():                                      # v0.97：先讓排隊中的重排做完再看（計時器會插在空檔工作前面）
                try:
                    label.after_idle(later)
                except tk.TclError:
                    pass
            try:
                label.after(15, soon)
            except tk.TclError:
                pass
        return r
    if not getattr(label, "_fit_watched", False):
        try:
            label.configure = label.config = configure
            label._fit_watched = True
        except Exception:
            pass
    return label


def auto_wrap(container, min_len=18):
    """把 container 裡面的長文字 Label 都設成跟著寬度換行（已經設過的不會重複）。"""
    for w in container.winfo_children():
        if w.winfo_class() in ("Label", "TLabel") and not getattr(w, "_no_wrap", False) \
                and not getattr(w, "_fit_label", False):
            try:
                text = str(w.cget("text") or "")
            except tk.TclError:
                text = ""
            if len(text) >= min_len and not str(w.cget("image") or ""):
                fit_label(w)
                w._fit_label = True
        auto_wrap(w, min_len)


def fit_window(win, w, h, minw=None, minh=None, center=True):
    """視窗大小不超過螢幕（扣掉工作列與標題列），放在螢幕裡面。內容比視窗大的部分要用 ScrollFrame 捲動。"""
    try:
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    except tk.TclError:
        return
    w, h = max(200, min(int(w), sw - 40)), max(150, min(int(h), sh - 100))
    geo = f"{w}x{h}"
    if center:
        try:
            m = win.master.winfo_toplevel()
            x = m.winfo_rootx() + (m.winfo_width() - w) // 2
            y = m.winfo_rooty() + (m.winfo_height() - h) // 3
        except (tk.TclError, AttributeError):
            x, y = (sw - w) // 2, (sh - h) // 3
        x, y = max(0, min(x, sw - w - 10)), max(0, min(y, sh - h - 60))
        geo += f"+{x}+{y}"
    win.geometry(geo)
    win.minsize(min(int(minw or T.px(300)), w), min(int(minh or T.px(200)), h))      # v0.121：沒指定的也照螢幕縮放（150% 時以前可以縮到只剩一點點、字被切掉）


def fit_to_content(win, extra_w=0, extra_h=0, minw=None, minh=None):
    """依內容需要的大小開視窗（超過螢幕就縮到螢幕大小，剩下的靠捲動）。"""
    try:
        win.update_idletasks()
        fit_window(win, win.winfo_reqwidth() + extra_w, win.winfo_reqheight() + extra_h, minw, minh)
    except tk.TclError:
        pass


class Segmented(tk.Frame):
    """大型切換鈕（機台）。每個選項有自己的主色。options：[(key, 標題, 副標)]"""

    def __init__(self, parent, options, command, bg=None):
        bg = bg or T.CHIP
        super().__init__(parent, bg=bg, padx=3, pady=3)
        self.command = command
        self.buttons = []
        self.active = 0
        self._bg = bg
        self._fg_off = T.HEADER_MUTED if bg == T.HEADER_2 else T.MUTED
        self._sub_off = T.HEADER_SUB if bg == T.HEADER_2 else T.FAINT
        for i, (key, title, sub) in enumerate(options):
            b = tk.Frame(self, bg=bg, cursor="hand2", padx=12, pady=5)
            t = tk.Label(b, text=title, bg=bg, fg=self._fg_off, font=T.font(11, "bold"), cursor="hand2")
            s = tk.Label(b, text=sub, bg=bg, fg=self._sub_off, font=T.font(8), cursor="hand2")
            t.pack(anchor="w")
            s.pack(anchor="w")
            b.grid(row=0, column=i, sticky="nsew", padx=1)
            self.columnconfigure(i, weight=1, uniform="seg")
            for w in (b, t, s):
                w.bind("<Button-1>", lambda e, i=i: self.select(i))
            self.buttons.append((key, b, t, s))
        self._setup_motion()

    def index(self, key):
        return next((i for i, b in enumerate(self.buttons) if b[0] == key), 0)

    def select(self, i, notify=True):
        if isinstance(i, str):
            i = self.index(i)
        if i == self.active and notify:
            again = getattr(self, "reselect", None)        # v0.87：亮著的那一個又被選（主視窗亮的是底下那頁、但目前頁是 Flake 視窗）
            if again is not None:
                again(self.buttons[i][0])
            return
        self.active = i
        self.paint()
        if notify:
            self.command(self.buttons[i][0])

    def paint(self):
        under = getattr(self, "_under", False)
        from . import motion
        pc = self.__dict__.setdefault("_pc", {})            # v0.54：上次設的顏色；沒變的不再 configure（切換頁面比較快）

        def cfg(w, **kw):
            k = str(w)
            old = pc.get(k)
            if old != kw:
                w.configure(**kw)
                pc[k] = kw
        for _k, b_, _t, _s in self.buttons:                 # 正在淡入淡出的：先停，不然會蓋掉選到的顏色
            if getattr(b_, "_hov_job", None) is not None:   # 淡到一半：顏色不知道停在哪，這一顆整個重設
                for w in (b_, _t, _s):
                    pc.pop(str(w), None)
            motion._cancel(b_, "_hov_job")
        for i, (key, b, t, s) in enumerate(self.buttons):
            if i == self.active:
                a = T.accent(key)
                if under:                                   # v0.40 外觀 A / C：底色不變，字用主色，下面一條線
                    cfg(b, bg=self._bg)
                    cfg(t, bg=self._bg, fg=a["text"] if T.DARK else a["main"])
                    cfg(s, bg=self._bg, fg=self._fg_off)
                else:
                    cfg(b, bg=a["main"])
                    cfg(t, bg=a["main"], fg=a.get("on", "#ffffff"))
                    cfg(s, bg=a["main"], fg=T.mix_color(a.get("on", "#ffffff"), a["main"], 0.25))
            else:
                cfg(b, bg=self._bg)
                cfg(t, bg=self._bg, fg=self._fg_off)
                cfg(s, bg=self._bg, fg=self._sub_off)
        if under:
            self._move_bar(animate=getattr(self, "_bar_ready", False))

    # ---- v0.40：滑過淡入、底線滑過去
    def _hover(self, i, on):
        from . import motion
        if i == self.active and not getattr(self, "_under", False):
            return
        key, b, t, s = self.buttons[i]
        hov = T.HEADER_HOVER if self._bg == T.HEADER_2 else T.HOVER
        c0, c1 = (self._bg, hov) if on else (hov, self._bg)
        for w in (b, t, s):                                 # 滑過會改底色：paint 時這一顆要重設
            self.__dict__.setdefault("_pc", {}).pop(str(w), None)
        motion.fade([b, t, s], "bg", c0, c1, attr="_hov_job")

    def _bar_target(self):
        if not self.buttons:
            return None
        key, b, t, s = self.buttons[self.active]
        try:
            x = b.winfo_x() + int(tknum(b.cget("padx"))) // 2
            w = max(4, b.winfo_width() - int(tknum(b.cget("padx"))))
            y = b.winfo_y() + b.winfo_height() - 3
        except (tk.TclError, ValueError):
            return None
        return x, y, w, T.accent(key)

    def _move_bar(self, animate=True):
        tg = self._bar_target()
        if tg is None or tg[2] <= 4:
            return
        x1, y, w1, a = tg
        bar = self._bar
        bar.configure(bg=a["text"] if T.DARK else a["main"])
        from . import motion
        cur = getattr(self, "_bar_xw", None)
        if not animate or cur is None or not motion.ENABLED:
            bar.place(in_=self, x=x1, y=y, width=w1, height=3)
            self._bar_xw = (x1, w1)
            return
        x0, w0 = cur
        if getattr(self, "_bar_job", None) is not None:
            try:
                self.after_cancel(self._bar_job)
            except tk.TclError:
                pass

        def step(k, n=4):
            self._bar_job = None
            f = k / n
            f = 1 - (1 - f) ** 2                            # 先快後慢
            xx, ww = x0 + (x1 - x0) * f, w0 + (w1 - w0) * f
            try:
                bar.place(in_=self, x=int(xx), y=y, width=int(ww), height=3)
            except tk.TclError:
                return
            if k < n:
                self._bar_job = self.after(motion.STEP_MS, lambda: step(k + 1))
            else:
                self._bar_xw = (x1, w1)
        step(1)

    def _setup_motion(self):
        """建好按鈕之後：滑過淡入；外觀 A / C 加一條會滑動的底線。"""
        for i, (key, b, t, s) in enumerate(self.buttons):
            for w in (b, t, s):
                w.bind("<Enter>", lambda e, i=i: self._hover(i, True), add="+")
                w.bind("<Leave>", lambda e, i=i: self._leave_tab(i), add="+")
        self._under = T.TAB_STYLE == "underline"
        if self._under:
            self._bar = tk.Frame(self, height=3, bg=T.accent(self.buttons[0][0])["main"] if self.buttons else T.BORDER)
            self._bar_ready = False

            def first(e=None):
                self._move_bar(animate=False)
                self._bar_ready = True
            self.bind("<Configure>", lambda e: self.after_idle(first), add="+")
        self.paint()

    def _leave_tab(self, i):
        key, b, t, s = self.buttons[i]
        try:
            x, y = self.winfo_pointerxy()
            under = self.winfo_containing(x, y)
        except (tk.TclError, KeyError):
            under = None
        if under in (b, t, s):                              # 只是從框移到裡面的字：還在上面
            return
        self._hover(i, False)


class _TabPart:
    """分頁上的一塊字（NavBar.buttons 裡的標題 / 副標）：畫在畫布上，cget("text") 照樣拿得到。"""

    def __init__(self, text):
        self.text = text

    def cget(self, k):
        return self.text if k == "text" else ""


class NavBar(tk.Canvas):
    """上方切換列，分組顯示：groups = [(組名, [(key, 標題, 副標), …]), …]。
    用法和 Segmented 一樣（select(key)、buttons、active），每組上面有一個小標題（製程 / 量測）。
    v0.106.0：整條畫在一張畫布上（原本每個分頁 3 個元件，共 25 個 → 1 個）。選到的那一頁是圓角的一塊；
    on_layout(格子)：分頁的位置變了、換頁了 → 標題列下面的干涉色帶跟著畫（FilmStrip）。"""

    def __init__(self, parent, groups, command, bg=None, on_menu=None):
        bg = bg or T.CHIP
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, cursor="hand2", width=10, height=10)
        from tkinter import font as tkfont
        self.command = command
        self.on_menu = on_menu                          # v0.54：右鍵 → on_menu(key, event)（常用頁、最近用過）
        self.groups = [(g, list(o)) for g, o in groups]
        self.buttons = [(k, None, _TabPart(t), _TabPart(s_)) for _g, o in self.groups for k, t, s_ in o]
        self.active = 0
        self.on_layout = None
        self._bg = bg
        self._dark = bg == T.HEADER_2 and T.HEADER_TEXT.lower() == "#ffffff" and not T.DARK
        self._under = T.TAB_STYLE == "underline"
        self._f = {k: tkfont.Font(root=self, font=T.font(*v)) for k, v in {"g": (8, "bold"), "t": (11, "bold"), "s": (8,)}.items()}
        self._compact = False
        self._hov = None
        self.boxes = []
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", lambda e: self._hover(self._at(e.x), True))
        self.bind("<Leave>", lambda e: self._hover(None, False))
        if on_menu is not None:
            for btn in ("<Button-3>", "<Button-2>") if sys.platform == "darwin" else ("<Button-3>",):
                self.bind(btn, self._menu)
        from . import keynav
        keynav.attach(self, lambda: [tuple(b[:4]) for b in self.boxes], lambda: self.active, color=lambda: "#ffffff" if self._dark else "#2563eb")
        self._layout()

    index = Segmented.index
    select = Segmented.select

    def _at(self, x):
        return next((i for i, b in enumerate(self.boxes) if b[0] <= x < b[2]), None)

    def _click(self, e):
        i = self._at(e.x)
        if i is not None:
            self.select(i)

    def _menu(self, e):
        i = self._at(e.x)
        if i is not None:
            self.on_menu(self.buttons[i][0], e)

    def _layout(self):
        """每一格的位置（照字寬）。"""
        f, padx = self._f, T.px(8 if self._compact else 13)
        top = f["g"].metrics("linespace") + T.px(3)
        h = f["t"].metrics("linespace") + (0 if self._compact else f["s"].metrics("linespace")) + 2 * T.px(6)
        x, i, self.boxes, self._heads, self._seps = T.px(2), 0, [], [], []
        for gi, (g, opts) in enumerate(self.groups):
            if gi:
                self._seps.append(x + T.px(9))
                x += T.px(19)
            self._heads.append((x + padx, g))
            for _k, t, s_ in opts:
                w = max(f["t"].measure(t), 0 if self._compact else f["s"].measure(s_)) + 2 * padx
                self.boxes.append((x, top, x + w, top + h))
                x += w + T.px(2)
                i += 1
        self._size = (x + T.px(2), top + h + T.px(1))
        self.configure(width=self._size[0], height=self._size[1])
        self._build()
        self.paint()

    def compact(self, on=True):
        """窄的時候：只留標題（副標藏起來）、左右留白變小。"""
        if bool(on) != self._compact:
            self._compact = bool(on)
            self._layout()

    def _build(self):
        """畫一次：之後換頁、滑過只改變的那一格（切頁要快）。"""
        f = self._f
        sub = T.HEADER_SUB if self._bg == T.HEADER_2 else T.FAINT
        self.delete("all")
        for x, g in self._heads:
            self.create_text(x, T.px(1), text=g, anchor="nw", font=f["g"], fill=sub)
        for x in self._seps:
            self.create_line(x, T.px(4), x, self._size[1] - T.px(6), fill=T.mix_color(sub, self._bg, 0.6))
        self._it = []
        for (x0, y0, x1, y1), (_k, _b, t, s_) in zip(self.boxes, self.buttons):
            tx = x0 + T.px(8 if self._compact else 13)
            bg = self.create_image(x0, y0, anchor="nw")
            bar = self.create_image(x0 + T.px(10), y1 - T.px(3), anchor="nw")
            a = self.create_text(tx, y0 + T.px(6), text=t.text, anchor="nw", font=f["t"])
            b = None if self._compact else self.create_text(tx, y0 + T.px(6) + f["t"].metrics("linespace"), text=s_.text, anchor="nw", font=f["s"])
            self._it.append([bg, bar, a, b, None])

    def paint(self):
        from . import skin as K
        off = T.HEADER_MUTED if self._bg == T.HEADER_2 else T.MUTED
        sub = T.HEADER_SUB if self._bg == T.HEADER_2 else T.FAINT
        for i, ((x0, y0, x1, y1), (key, _b, _t, _s)) in enumerate(zip(self.boxes, self.buttons)):
            it, state = self._it[i], (i == self.active, i == self._hov)
            if it[4] == state:
                continue
            it[4] = state
            on, hov = state
            a = T.accent(key)
            fill, line, ft, fs = "", "", off, sub
            if on and not self._under:                       # 選到的：干涉色的一塊（和下面色帶那一段同一個顏色）
                fill, ft, fs = a["main"], "#ffffff", T.mix_color("#ffffff", a["main"], 0.16)
            elif hov:
                fill = T.HEADER_HOVER if self._bg == T.HEADER_2 else T.HOVER
                ft = T.HEADER_TEXT if self._bg == T.HEADER_2 else T.TEXT
            if on and self._under:                           # 外觀 A / C：底色不變，字用主色，下面一條線
                line = ft = a["text"] if T.DARK else a["main"]
                fs = off
            K.rr_set(self, it[0], x1 - x0, y1 - y0, fill, r=T.px(8))
            K.rr_set(self, it[1], x1 - x0 - T.px(20), T.px(3), line, r=1)
            self.itemconfigure(it[2], fill=ft)
            if it[3] is not None:
                self.itemconfigure(it[3], fill=fs)
        if self.on_layout is not None:
            self.on_layout()

    def _hover(self, i, on):
        i = i if on else None
        if i != self._hov:
            self._hov = i
            self.paint()

    def flash_region(self, w=None):
        """導覽要指某一個分頁時：只閃那一格。"""
        b = self.boxes[self.active] if self.boxes else None
        return None if b is None else (b[0], b[1], b[2] - b[0], b[3] - b[1])


class FilmStrip(tk.Canvas):
    """標題列下面的干涉色帶（v0.106.0「薄膜」外觀）：顏色是 hBN 在 285 nm SiO₂/Si 上的干涉色（core/film.py 算的）。
    每個分頁底下那一段就是那一頁的顏色（FILM_NM 的厚度），兩段之間的厚度慢慢變，兩端回到沒有薄片的基板；現在這一頁那一段最亮、比較高。"""

    def __init__(self, parent, nav):
        super().__init__(parent, bg=T.HEADER, highlightthickness=0, bd=0, height=T.px(6), width=1)
        self.nav = nav
        self._sig = self._geo = self._col = None
        self._imgs = {}
        self.bind("<Configure>", lambda e: self.redraw())

    def attach(self, nav):
        self.nav = nav
        nav.on_layout = self.redraw
        self.redraw()

    def redraw(self):
        w, nav = self.winfo_width(), self.nav
        if w <= 1 or not nav.boxes:
            return
        x0 = nav.winfo_x()
        cells = [(x0 + b[0], x0 + b[2], T.FILM_NM.get(nav.buttons[i][0], 0)) for i, b in enumerate(nav.boxes)]
        geo, act = (w, tuple(cells)), min(nav.active, len(cells) - 1)
        if (geo, act) == self._sig:
            return
        self._sig = (geo, act)
        if geo != self._geo:                                 # 大小、位置變了才重算顏色
            self._geo, self._imgs, self._col = geo, {}, None
        if act not in self._imgs:
            self._imgs[act] = self._make(w, cells, act)
        self.delete("all")
        self.create_image(0, 0, image=self._imgs[act], anchor="nw")

    def _make(self, w, cells, act):
        import numpy as np
        from PIL import Image, ImageTk

        from ..core import film
        from .colors import to_rgb
        x = np.arange(w)
        if self._col is None:
            px, nm = [0.0, max(cells[0][0] - T.px(60), 1)], [0.0, 0.0]
            for a, b, d in cells:
                m = (b - a) * 0.12
                px += [a + m, b - m]
                nm += [d, d]
            px += [cells[-1][1] + T.px(80), max(w, cells[-1][1] + T.px(81))]
            nm += [0.0, 0.0]
            self._col = film.rgb(np.interp(x, px, nm)) * 255
        col = self._col
        a, b, _d = cells[act]
        ink = np.array(to_rgb(T.HEADER), float)
        on = np.clip(np.minimum(x - a + 6, b + 6 - x) / 6.0, 0, 1)[:, None]    # 現在這一頁：最亮
        h = max(int(T.px(6)), 4)
        thin = ink + (col - ink) * (0.78 + 0.22 * on)
        im = np.repeat(thin[None], h, 0)
        top = max(1, int(round(h * 0.5)))
        im[:top] = ink + (im[:top] - ink) * on[None]                          # 其他頁那幾段比較薄
        return ImageTk.PhotoImage(Image.fromarray(im.clip(0, 255).astype("uint8")), master=self)


class FeatureList(tk.Canvas):
    """依「快速檢視 / 參數萃取 / 批次比較」分組列出分析功能。
    v0.64：整份清單畫在一張畫布上（原本每個功能 6 個元件：外框、色條、圖示、文字框、名稱、說明）。
    PPMS / SQUID / Raman 左欄少畫約 50 個元件，切頁快約 40 ms（使用者的電腦上每個元件約 1 ms）。
    外觀、點一下選、滑鼠移過去變色、跟著欄寬換行都和以前一樣；API（set_items / select / selected / cards）不變。"""

    def __init__(self, parent, accent_key, on_select):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, bd=0, cursor="hand2", height=10, width=T.px(200))
        import tkinter.font as tkfont
        self.on_select = on_select
        self.cards = {}
        self.selected = None
        self.hover = None
        self.accent = accent_key
        self.items = []
        self._width = 0
        self._f = {k: tkfont.Font(root=self, font=T.font(*v)) for k, v in
                   {"group": (9, "bold"), "icon": (13, "bold"), "title": (10, "bold"), "desc": (8,)}.items()}
        self.bind("<Configure>", self._on_conf, add="+")
        self.bind("<Button-1>", self._click, add="+")
        self.bind("<Motion>", self._motion, add="+")
        self.bind("<Leave>", lambda e: self._set_hover(None), add="+")
        from . import keynav
        keynav.attach(self, self.key_boxes, lambda: next((i for i, n in enumerate(self.cards) if n == self.selected), 0),
                      color=lambda: T.accent(self.accent)["main"])

    def key_boxes(self):
        return [(0, c["box"][0], c["w"], c["box"][1]) for c in self.cards.values() if c]

    def _on_conf(self, e):
        if e.width != self._width:
            self._width = e.width
            self._layout()

    plain = None                          # 簡單模式：分析 → 白話的一句（沒有就用原本的說明）

    def set_plain(self, fn):
        if fn is not self.plain:
            self.plain = fn
            self._layout()

    def set_blocked(self, blocked):
        """v0.85：{功能名稱: 原因}：用現在選的資料試過、畫不出來的功能 → 名稱變淡、說明那一行換成「⚠ 原因」。
        不是事先猜的：是真的跑過才標；換了資料、或後來跑得出來就拿掉。"""
        blocked = dict(blocked or {})
        if blocked != getattr(self, "blocked", {}):
            self.blocked = blocked
            self._layout()

    def set_items(self, analyses, selected_name):
        self.items = list(analyses)
        self.cards = {a.name: {} for a in self.items}
        if selected_name not in self.cards and self.items:
            selected_name = self.items[0].name
        self.selected = selected_name
        self._layout()

    def _layout(self):
        w = self.winfo_width()
        if w <= 1:
            w = int(float(str(self.cget("width"))))
        self.delete("all")
        from . import icons as I
        from . import skin as K
        f = self._f
        acc = T.accent(self.accent)
        pad = T.px(7)
        tile = T.px(32)                                      # 小圖的底（圓角方塊）
        x_icon = T.px(7)
        x_txt = x_icon + tile + T.px(10)
        wrap = max(w - x_txt - pad, 60)
        y, group = 0, None
        for a in self.items:
            if a.group != group:
                group = a.group
                y += T.px(10)
                self.create_text(T.px(7), y, text=group, anchor="nw", font=f["group"], fill=T.FAINT)
                y += f["group"].metrics("linespace") + T.px(4)
            y0 = y
            bg = self.create_image(0, y0, anchor="nw")
            tl = self.create_image(x_icon, y0, anchor="nw")
            title = self.create_text(x_txt, y0 + pad, text=a.name, anchor="nw", width=wrap, font=f["title"], fill=T.TEXT)
            bottom = self.bbox(title)[3]
            desc_txt = self.plain(a) if self.plain is not None else ""       # v0.105：簡單模式用白話的一句
            desc_txt = desc_txt or (a.help.split("。")[0] if a.help else "")
            why = getattr(self, "blocked", {}).get(a.name)
            if why:
                desc_txt = "⚠ " + why
            if desc_txt:
                # v0.71：說明只放一行（放不下結尾「…」）；完整的說明滑鼠停上去看、F1 看（以前 3–5 行公式，一頁只看得到 4 個功能）
                desc_txt = " ".join(desc_txt.split())
                if not why and self.plain is None and f["desc"].measure(desc_txt) > wrap:
                    from ..core import plain as PL          # v0.114：放不下就用白話的那一句（完整），不要切一半的長句子
                    say = PL.short(self.accent, a.name)
                    if say and f["desc"].measure(say) <= wrap:
                        desc_txt = say
                desc_txt = fit_text(f["desc"].measure, desc_txt, wrap, always=True)
                d = self.create_text(x_txt, bottom, text=desc_txt, anchor="nw", font=f["desc"], fill=T.WARNING if why else T.MUTED)
                bottom = self.bbox(d)[3]
            y1 = max(bottom + pad, y0 + tile + 2 * T.px(4))
            ty = (y0 + y1 - tile) // 2
            self.coords(tl, x_icon, ty)
            drawn = I.mask(a.name, T.px(22)) is not None      # 每個分析自己的小圖；外掛的分析沒有 → 用它登記的字
            if drawn:
                ic = self.create_image(x_icon + tile // 2, ty + tile // 2)
            else:
                fi = f["icon"]
                if fi.measure(a.icon) > tile - T.px(6):      # 字多的圖示縮小，大小看起來一樣
                    fi = self._icon_font(a.icon, tile - T.px(6))
                ic = self.create_text(x_icon + tile / 2, ty + tile / 2, text=a.icon, font=fi, fill=acc["main"])
            self.cards[a.name] = {"bg": bg, "tile": tl, "icon": ic, "drawn": drawn, "title": title, "box": (y0, y1), "w": w}
            y = y1 + T.px(2)
        self._tile = tile
        h = max(int(y), 10)
        if int(float(str(self.cget("height")))) != h:
            self.configure(height=h)                  # 內容多高畫布就多高（外面的捲動區塊負責捲）
        self._paint()

    def _icon_font(self, text, width):
        import tkinter.font as tkfont
        cache = self.__dict__.setdefault("_icon_fonts", {})
        size = 13
        while size > 7:
            size -= 1
            fn = cache.get(size)
            if fn is None:
                fn = cache[size] = tkfont.Font(root=self, font=T.font(size, "bold"))
            if fn.measure(text) <= width:
                break
        return fn

    def _paint(self):
        from . import icons as I
        from . import skin as K
        acc = T.accent(self.accent)
        for n, c in self.cards.items():
            if not c:
                continue
            on, hov = n == self.selected, n == self.hover
            off = n in getattr(self, "blocked", {})
            state = (on, hov, off)
            if c.get("state") == state:                       # 沒變的那幾列不用再換圖
                continue
            c["state"] = state
            y0, y1 = c["box"]
            row = acc["soft"] if on else (T.HOVER if hov else T.CARD)
            tile = acc["main"] if on else (T.CHIP if off else acc["soft"])
            K.rr_set(self, c["bg"], c["w"], y1 - y0, row if row != T.CARD else "", r=T.px(K.R_ROW))
            K.rr_set(self, c["tile"], self._tile, self._tile, tile, r=T.px(K.R_ROW), on=row)
            col = "#ffffff" if on else (T.FAINT if off else (acc["text"] if T.DARK else acc["main"]))
            if c["drawn"]:
                self.itemconfigure(c["icon"], image=I.photo(self, n, T.px(22), col, on=tile))
            else:
                self.itemconfigure(c["icon"], fill=col)
            self.itemconfigure(c["title"], fill=acc["text"] if on else (T.FAINT if off else T.TEXT))

    def name_at(self, y):
        for n, c in self.cards.items():
            if c and c["box"][0] <= y <= c["box"][1]:
                return n
        return None

    def _click(self, e):
        n = self.name_at(self.canvasy(e.y))
        if n is not None:
            self.select(n)

    def _motion(self, e):
        self._set_hover(self.name_at(self.canvasy(e.y)))

    def _set_hover(self, n):
        if n != self.hover:
            self.hover = n
            a = next((x for x in self.items if x.name == n), None)
            self._tip_text = (f"{a.name}：{a.help}" if a is not None and a.help else None)   # 完整說明（滑鼠停上去）
            why = getattr(self, "blocked", {}).get(n)
            if why:
                self._tip_text = f"⚠ 用現在選的資料畫不出來：{why}\n\n" + (self._tip_text or n)
            self._paint()
            try:                                             # 換到另一個功能：說明重新計時、換成那一個的
                from . import tips
                m = tips._MGR
                if m is not None:
                    m._cancel()
                    m.hide()
                    if self._tip_text:
                        m.cur = self
                        m.job = self.after(tips.DELAY, lambda: m.show(self, check=True))
            except Exception:                                # noqa: BLE001 - 說明出不來不影響選功能
                pass

    def select(self, name, notify=True):
        self.selected = name
        self._paint()
        if notify:
            self.on_select(name)


SASH_STORE = None            # v0.40：記住分隔位置（app 設成 app.state["sashes"]）
SASH_SAVE = None             # 存檔的函式（app.save_state_soon）


class Paned(tk.PanedWindow):
    """可拖曳的分隔區塊。拖曳時只顯示一條線，放開才重新排版 → 不會卡頓。
    v0.40：給 name 的話，拖過的位置會記住，下次開啟（或切回這一頁）還在原來的地方。"""

    def __init__(self, parent, orient="horizontal", bg=None, name=None):
        super().__init__(parent, orient=orient, opaqueresize=False, sashwidth=T.px(8), sashrelief="flat",
                         bg=bg or T.BG, bd=0, showhandle=False, sashpad=0)
        self._horizontal = orient == "horizontal"
        self._name = name
        if name:
            self.bind("<ButtonRelease-1>", lambda e: self.after(50, self._remember), add="+")
            self._restored = False
            self.bind("<Map>", lambda e: self._restore_soon(), add="+")

    def _remember(self):
        if not self._name or SASH_STORE is None:
            return
        try:
            n = len(self.panes()) - 1
            pos = [self.get_sash(i) for i in range(n)]
        except tk.TclError:
            return
        if any(p is None for p in pos):
            return
        SASH_STORE[self._name] = pos
        if SASH_SAVE:
            try:
                SASH_SAVE()
            except Exception:                                # noqa: BLE001
                pass

    def _restore_soon(self):
        if self._restored or not self._name or SASH_STORE is None or self._name not in SASH_STORE:
            return
        self._restored = True
        self.after(250, self._restore)

    def _restore(self):
        pos = SASH_STORE.get(self._name) if SASH_STORE is not None else None
        if not pos:
            return
        try:
            total = self.winfo_width() if self._horizontal else self.winfo_height()
            for i, p in enumerate(pos):
                if p and 40 < int(p) < total - 40:              # 視窗變小了放不下：不要硬放
                    self.set_sash(i, int(p), auto=True)
        except (tk.TclError, ValueError, TypeError):
            pass
        if getattr(self, "_fit2", None) is not None:            # v0.44：記住的位置讓下面放不下 → 再調一次
            self._fit2_soon()
        if getattr(self, "_fit_args", None) is not None:
            self._fit_soon()

    def add_pane(self, child, stretch=True, size=None, minsize=120):
        kw = {"stretch": "always" if stretch else "never", "minsize": minsize}
        if size:
            kw["width" if self._horizontal else "height"] = size
        self.add(child, **kw)

    def keep_first_fitting(self, content, flex_min=60, second_min=170):
        """上下分割：視窗矮的時候，第一格（上面）至少給到 content 固定那幾列需要的高度 + 表格最少 flex_min，
        不夠就把第二格（下面）往下縮（最少 second_min）。不然上面的按鈕、篩選列會被壓扁。"""
        self._fit_args = (content, flex_min, second_min)
        self._fit_job = None
        self.bind("<Configure>", lambda e: self._fit_soon(), add="+")
        content.bind("<Configure>", lambda e: self._fit_soon(), add="+")

    def _fit_soon(self):
        if getattr(self, "_fit_job", None) is None:
            try:
                self._fit_job = self.after_idle(self._fit_first)
            except tk.TclError:
                self._fit_job = None

    def fixed_need(self):
        content, flex_min, _ = self._fit_args
        return fixed_height(content, flex_min)

    def _fit_first(self):
        self._fit_job = None
        try:
            if not self.winfo_ismapped():                     # 被蓋住的頁面：輪到它顯示時再算
                return
            H = self.winfo_height() if not self._horizontal else self.winfo_width()
        except tk.TclError:
            return
        if H <= 1:
            return
        content, flex_min, second_min = self._fit_args
        need = self.fixed_need()
        sash = self.get_sash(0)
        if sash is None:
            return
        mn = min(need, max(H - second_min - T.px(8), 40))
        if mn != getattr(self, "_fit_min", None):             # 一樣就不要再設（每次設都會讓整欄重新排版）
            self._fit_min = mn
            try:
                self.paneconfigure(self.panes()[0], minsize=mn)
            except tk.TclError:
                pass
        if sash + 2 < need:
            target = min(need, max(H - second_min - T.px(8), sash))
            tried = (sash, target, H)
            # 移不動（視窗太矮、下面那格的最小高度擋著）就不要再設：每次設都會讓整欄重排、重畫，
            # 重排又收到 <Configure> 再來一次 → 一直停不下來（v0.64 雲端 Mac 1024×680 的中欄）
            if target > sash + 1 and tried != getattr(self, "_fit_tried", None):
                self._fit_tried = tried
                self.set_sash(0, target, auto=True)

    def keep_second_fitting(self, first, second, flex_min=24, first_flex=40):
        """v0.44 上下分割：下面那一格（標題列 + 按鈕）一定放得下。視窗矮、字比較大、或記住的分隔位置太低時，
        把分隔線往上移、上面那一格的最小高度跟著放寬（上面是可以捲的清單）。不然下面的按鈕會被切一半。"""
        self._fit2 = (first, second, flex_min, first_flex)
        self._fit2_job = None
        for w in (self, second):
            w.bind("<Configure>", lambda e: self._fit2_soon(), add="+")

    def _fit2_soon(self):
        if getattr(self, "_fit2_job", None) is None:
            try:
                self._fit2_job = self.after_idle(self._fit_second)
            except tk.TclError:
                self._fit2_job = None

    def _fit_second(self):
        self._fit2_job = None
        try:
            if not self.winfo_ismapped():
                return
            first, second, flex_min, first_flex = self._fit2
            H = self.winfo_width() if self._horizontal else self.winfo_height()
            if H <= 1:
                return
            sw = int(tknum(self.cget("sashwidth")))
            n2 = fixed_height(second, flex_min)
            n1 = fixed_height(first, first_flex)
            m1 = max(T.px(40), min(n1, H - n2 - sw))           # 上面那一格最少要多高（不夠時讓給下面）
            if m1 != getattr(self, "_fit2_m1", None):
                self._fit2_m1 = m1
                self.paneconfigure(first, minsize=m1)
            sash = self.get_sash(0)
            if sash is None:
                return
            h2 = H - sash - sw
            if h2 + 2 < n2:
                target = max(m1, H - n2 - sw)
                tried = (sash, target, H)
                if target < sash - 1 and tried != getattr(self, "_fit2_tried", None):   # 移不動就不要一直設（見 _fit_first）
                    self._fit2_tried = tried
                    self.set_sash(0, target, auto=True)
        except tk.TclError:
            pass

    def user_placed(self):
        """使用者自己拖過這條分隔線嗎（拖過的位置會記住；自動調整的不算）。"""
        return bool(self._name and SASH_STORE is not None and self._name in SASH_STORE)

    def hold_memory(self, on):
        """暫時不記、不還原分隔線的位置（v0.108：樣品頁「待確認」收起來的時候，那個位置不是使用者拖的）。"""
        if on and self._name:
            self._held, self._name = self._name, None
        elif not on and not self._name and getattr(self, "_held", None):
            self._name = self._held

    def get_sash(self, i):
        try:
            x, y = self.sash_coord(i)
            return int(x if self._horizontal else y)
        except (tk.TclError, TypeError, ValueError):
            return None

    touched = False              # v0.111：有人指定過分隔線的位置（set_sash）→ 自動讓位（頁面的清單 / 參數）就不再動它

    def set_sash(self, i, pos, auto=False):
        """auto=True：程式自己依空間調的（放不下時的最小高度、小螢幕讓位…）；沒給 = 指定的位置，之後自動調整不再改它。"""
        if not auto:
            self.touched = True
        try:
            x, y = self.sash_coord(i)
            if self._horizontal:
                self.sash_place(i, int(pos), y)
            else:
                self.sash_place(i, x, int(pos))
        except (tk.TclError, TypeError, ValueError):
            pass


def fixed_height(frame, flex_min=60):
    """frame 裡 pack 的元件「最少需要」的總高度：會延展的（expand）只算 flex_min，其他算它要的高度 + 上下間距。"""
    total = 0
    for c in frame.pack_slaves():
        try:
            info = c.pack_info()
        except tk.TclError:
            continue
        if str(info.get("side", "top")) not in ("top", "bottom"):
            continue
        pad = info.get("pady", 0)
        if isinstance(pad, (tuple, list)):
            pad = sum(int(float(x)) for x in pad)
        else:
            parts = str(pad).split()
            pad = sum(int(float(x)) for x in parts) if len(parts) > 1 else 2 * int(float(parts[0] or 0))
        if str(info.get("expand")) in ("1", "True", "true"):
            total += flex_min + pad
        else:
            total += c.winfo_reqheight() + pad
    return total


class Flow(tk.Frame):
    """像文字一樣排列：一組一組往右排，寬度不夠就自動換到下一行（視窗窄的筆電也不會被切掉）。
    用 flow.group() 建一組（裡面用 pack 排），同一組不會被拆開。"""

    def __init__(self, parent, padx=6, pady=2, **kw):
        super().__init__(parent, **kw)
        self._items = []
        self._padx, self._pady = padx, pady
        self._lastw = 0
        self._job = None
        self.configure(height=28)
        self.bind("<Configure>", self._on_configure)

    def group(self):
        f = tk.Frame(self, bg=self.cget("bg"))
        self._items.append(f)
        self.schedule()
        return f

    def clear(self):
        for f in self._items:
            try:
                f.destroy()
            except tk.TclError:
                pass
        self._items = []
        self.schedule()

    def _on_configure(self, e):
        if e.width != self._lastw:
            self._lastw = e.width
            self.schedule()

    def schedule(self):
        if self._job is None:
            self._job = self.after_idle(self.relayout)

    def relayout(self):
        self._job = None
        W = self.winfo_width()
        if W <= 1:
            W = 10 ** 6
        x, y, rowh = self._padx, self._pady, 0
        for f in self._items:
            w, h = f.winfo_reqwidth(), f.winfo_reqheight()
            if x + w > W and x > self._padx:
                x, y, rowh = self._padx, y + rowh + self._pady, 0
            f.place(x=x, y=y)
            x += w + self._padx
            rowh = max(rowh, h)
        total = y + rowh + self._pady
        if int(tknum(self.cget("height"))) != total:
            self.configure(height=total)


class EmptyHint:
    """v0.40：表格還是空的時候，中間放一句引導和一個按鈕（例如「還沒有照片」→「＋ 開啟照片」）。有東西就自動藏起來。
    用法：hint = EmptyHint(tree, "還沒有照片", "＋ 開啟照片", command)；每次填完表格呼叫 hint.refresh()。"""

    def __init__(self, tree, text, btn_text=None, command=None, style="Neutral.Link.TButton"):
        self.tree = tree
        self.box = tk.Frame(tree, bg=T.CARD)
        self.lab = tk.Label(self.box, text=text, bg=T.CARD, fg=T.MUTED, font=T.font(9), justify="center")
        self._icon(command is not None)
        self.lab.pack()
        self.btn = None
        if btn_text and command:
            self.btn = ttk.Button(self.box, text=btn_text, style=style, command=command)
            self.btn.pack(pady=(2, 0))
        tree.bind("<Map>", lambda e: self.refresh(), add="+")

    def _icon(self, folder):
        """v0.114：字的上面一個淡淡的圖示（圓底），空白的地方不再只有一行小字。"""
        try:
            from PIL import Image, ImageTk

            from . import icons as I
            from . import skin as K
            from .colors import to_rgb
            n = T.px(44)
            soft = T.mix_color(T.FAINT, T.CARD, 0.82)
            im = Image.new("RGB", (n, n + T.px(6)), to_rgb(T.CARD))
            q = K.pil_rr(n, n, n // 2, soft, "")
            im.paste(q, (0, 0), q)
            ic = I.image("folder" if folder else "list", T.px(20), T.mix_color(T.FAINT, T.CARD, 0.15))
            im.paste(ic, ((n - ic.width) // 2, (n - ic.height) // 2), ic)
            self._img = ImageTk.PhotoImage(im, master=self.box)
            self.lab.configure(image=self._img, compound="top")
        except Exception:                                    # noqa: BLE001（只是裝飾）
            pass

    def set_text(self, text, button=True):
        """換引導的字（例如「還沒有選資料夾」→「沒有符合的」）；button=False 不顯示按鈕。"""
        try:
            if str(self.lab.cget("text")) != text:
                self.lab.configure(text=text)
            if self.btn is not None:
                if button and not self.btn.winfo_manager():
                    self.btn.pack(pady=(2, 0))
                elif not button and self.btn.winfo_manager():
                    self.btn.pack_forget()
        except tk.TclError:
            pass

    def refresh(self):
        try:
            if self.tree.get_children():
                self.box.place_forget()
            else:
                self.box.place(in_=self.tree, relx=0.5, rely=0.62, anchor="center")
                self.box.lift()
        except tk.TclError:
            pass


PAD = 12                     # v0.40：卡片裡面的留白
GAP = 8                      # 元件之間


def prop_card(host, title, pad=None):
    """v0.40：右邊屬性欄的一張小卡片（細框 + 小標題），回傳放內容的框。內容不要再長一串，分成幾張卡片。"""
    pad = T.px(PAD if pad is None else pad)
    from .skin import CardCanvas
    outer = CardCanvas(host, bg=_bg_of(host), r=9)
    outer.pack(fill="x", pady=(0, T.px(GAP)))
    tk.Label(outer, text=title, bg=T.CARD, fg=T.MUTED, font=T.font(9, "bold"), anchor="w").pack(
        fill="x", padx=pad, pady=(T.px(8), T.px(2)))
    inner = tk.Frame(outer, bg=T.CARD)
    inner.pack(fill="x", padx=pad, pady=(0, T.px(8)))
    return inner


# ---------------------------------------------------------------------------
# v0.78：表格（Treeview）點欄位名稱排序、Ctrl+C 複製選到的列。不加任何元件。
# ---------------------------------------------------------------------------
def _sort_key(v):
    s = str(v).strip()
    try:
        return (0, float(s.replace(",", "")), "")
    except ValueError:
        return (1, 0.0, s.lower())


def _head(tree, c):
    """欄位名稱（不含排序的箭頭）。每次現讀：有的表格會改欄位名稱（AFM 量測紀錄的單位）。"""
    return str(tree.heading(c, "text")).rstrip(" ▴▾")


def tree_sort(tree, col, reverse=False):
    """照 col 這一欄排序（數字照大小、文字照字母；同一層裡面排，群組不會被拆開）。"""
    def walk(parent):
        kids = list(tree.get_children(parent))
        kids.sort(key=lambda i: _sort_key(tree.set(i, col)), reverse=reverse)
        for n, i in enumerate(kids):
            tree.move(i, parent, n)
            walk(i)
    walk("")
    tree._sorted = (col, reverse)
    for c in tree["columns"]:
        tree.heading(c, text=_head(tree, c) + ((" ▾" if reverse else " ▴") if c == col else ""))


def tree_resort(tree):
    """清單重新填過之後，照使用者上次點的欄位再排一次（沒點過就不動）。"""
    st = getattr(tree, "_sorted", None)
    if st and st[0] in tree["columns"]:
        tree_sort(tree, *st)


def tree_copy_text(tree):
    """選到的列（沒選 = 全部看得到的列）→ 用 Tab 分隔的文字，第一列是欄位名稱（貼到 Excel 會分好欄）。"""
    cols = [c for c in tree["columns"] if c not in getattr(tree, "_no_copy", ())]
    head = {c: _head(tree, c) for c in cols}
    rows = list(tree.selection())
    if not rows:
        rows = []

        def walk(parent):
            for i in tree.get_children(parent):
                rows.append(i)
                if tree.item(i, "open"):
                    walk(i)
        walk("")
    lines = ["\t".join(head.get(c, c) for c in cols)]
    lines += ["\t".join(str(tree.set(i, c)).replace("\t", " ").replace("\n", " ") for c in cols) for i in rows]
    return "\n".join(lines)


def tab_out(w):
    """文字框（tk.Text）預設 Tab 是打一個 Tab 字元、焦點留在裡面：只用鍵盤的人走到這一格就出不去。
    改成 Tab 到下一個元件、Shift+Tab 回上一個（v0.111.0；給「顯示用」的文字框，要打字縮排的不要套）。"""
    def go(nxt):
        try:
            t = w.tk_focusNext() if nxt else w.tk_focusPrev()
            if t is not None:
                t.focus_set()
        except tk.TclError:
            pass
        return "break"

    w.bind("<Tab>", lambda e: go(True))
    w.bind("<Shift-Tab>", lambda e: go(False))
    try:
        w.bind("<ISO_Left_Tab>", lambda e: go(False))         # Linux 的 Shift+Tab
    except tk.TclError:
        pass
    w._tab_out = True
    return w


def clamp_col(tree, src, room=14):
    """表格的 src 欄：放不下時結尾寫「…」，滑鼠停上去看全部（Tk 的表格會直接切斷，看不出後面還有字）。v0.126
    畫面上顯示的是多出來的 src + "_s" 欄；src 留著完整的字、不排出來（程式讀它、複製都是完整的）。叫一次就好，換內容後自動重算。"""
    from tkinter import font as tkfont

    from ..core.panes import char_measure, fit_text
    show = src + "_s"
    cols = [c for c in tree["columns"]]
    if show not in cols:
        keep = {c: (tree.heading(c, "text"), str(tree.column(c, "anchor")), int(tree.column(c, "width")), bool(int(tree.column(c, "stretch")))) for c in cols}
        tree.configure(columns=cols + [show])               # 換欄位會清掉標題和寬度：放回去
        for c, (t, an, w, st) in list(keep.items()) + [(show, keep[src])]:
            tree.heading(c, text=t)
            tree.column(c, anchor=an, width=w, stretch=st)
        tree.configure(displaycolumns=[show if c == src else c for c in cols])
        tree._no_copy = getattr(tree, "_no_copy", ()) + (show,)
    st = {"job": None, "m": None}

    def fit():
        st["job"] = None
        try:
            if st["m"] is None:
                f = tkfont.Font(root=tree, font=ttk.Style(tree).lookup(str(tree.cget("style")), "font") or T.font(10))
                st["m"] = char_measure(f.measure)
            before = 0 if "tree" not in str(tree.cget("show")) else int(tree.column("#0", "width"))
            for c in tree.cget("displaycolumns"):
                if str(c) == show:
                    break
                before += int(tree.column(c, "width"))
            w = min(int(tree.column(show, "width")), tree.winfo_width() - before) - T.px(room)      # 欄位加起來比表格寬時，看得到的只到表格右邊
            for i in tree.get_children():
                full = str(tree.set(i, src))
                v = fit_text(st["m"], full, w)
                if str(tree.set(i, show)) != v:
                    tree.set(i, show, v)
        except tk.TclError:
            pass

    def soon(e=None):
        if st["job"] is None:
            try:
                st["job"] = tree.after_idle(fit)
            except tk.TclError:
                st["job"] = None

    def tip(e):
        try:
            i, c = tree.identify_row(e.y), tree.identify_column(e.x)
            on = bool(i) and tree.column(c, "id") == show
            full = str(tree.set(i, src)) if on else ""
            tree._tip_text = full if on and full != str(tree.set(i, show)) else ""
        except tk.TclError:
            pass
    tree.bind("<Configure>", soon, add="+")
    tree.bind("<ButtonRelease-1>", soon, add="+")            # 拖過欄寬
    tree.bind("<Motion>", tip, add="+")
    tree._clamp = soon
    return soon


def tree_tools(tree, on_copy=None):
    """讓一個表格可以點欄位名稱排序（再點一次反過來）、Ctrl+C 複製。建好欄位名稱之後呼叫一次。"""
    def click(c):
        col, rev = getattr(tree, "_sorted", None) or (None, True)
        tree_sort(tree, c, (not rev) if col == c else False)

    for c in tree["columns"]:
        tree.heading(c, command=lambda c=c: click(c))

    def copy(e=None):
        txt = tree_copy_text(tree)
        try:
            tree.clipboard_clear()
            tree.clipboard_append(txt)
        except tk.TclError:
            return "break"
        if on_copy:
            on_copy(txt.count("\n"))
        return "break"

    if not getattr(tree, "_tools_bound", False):       # 欄位會換的表格（整批總表）每次換欄位都呼叫，只綁一次
        tree._tools_bound = True
        tree.bind("<Control-c>", copy, add="+")
        tree.bind("<Control-C>", copy, add="+")
    return tree
