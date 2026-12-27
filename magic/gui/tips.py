"""滑鼠停在按鈕上 0.5 秒：顯示這個按鈕做什麼（一句話；還不能按時說要先做什麼）。

‧ 全部按鈕共用一組事件（bind_class），不用每個按鈕各自綁；提示視窗只建立一次、重複使用，舊電腦也不會變慢。
‧ 說明文字集中在 guide.py 的 TIPS；個別元件要特別的說明用 Tooltip(widget, "…")（例如標籤、輸入框）。
‧ 也記下用過哪些按鈕（app.state["used"]），提示列用來判斷「這一步做過了沒」、新功能用過就不再標「新」。
‧ flash(widget)：閃一下某個按鈕（提示列「指給我看」、功能搜尋、導覽用），看不到時先捲過去、切到那個分頁。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import filehints, guide
from . import theme as T

DELAY = 500
CLASSES = ("TButton", "TCheckbutton", "TRadiobutton", "TMenubutton", "Button", "Checkbutton", "Radiobutton",
           "Menubutton")
MAX_USED = 600
_MGR = None


# ---------------------------------------------------------------------------------------------- 找說明
def scopes_of(w):
    """由內而外：元件上標的 _tip_scope、小視窗的類別名稱（例如 ExportDialog）、頁面。"""
    out = []
    while w is not None:
        s = getattr(w, "_tip_scope", None)
        if s and s not in out:
            out.append(s)
        if isinstance(w, tk.Toplevel) and type(w) is not tk.Toplevel:
            n = type(w).__name__
            if n not in out:
                out.append(n)
        w = getattr(w, "master", None)
    if not out or out[-1] != "App":
        out.append("App")
    return out


def label_of(w):
    """按鈕的完整文字（很窄只顯示圖示時，也拿得到完整的字）。"""
    t = getattr(w, "_tip_label", None)
    if t:
        return str(t)
    try:
        return str(w.cget("text"))
    except (tk.TclError, AttributeError):
        return ""


def tip_of(w):
    """滑鼠停上去要顯示的字；沒有說明回傳 ""。開檔、選資料夾的按鈕再加「⇱ 可以讀：…」（filehints）。"""
    base = _base_tip(w)
    fh = filehints.hint_of(w)
    if fh:
        base = f"{base}\n{fh}" if base else fh
    try:                                                   # v0.47：有自己加快捷鍵的按鈕，說明後面寫出來
        from . import hotkeys
        hk = hotkeys.hint_of(w)
    except Exception:
        hk = ""
    if hk and base:
        return f"{base}\n{hk}"
    return base


def _base_tip(w):
    t = getattr(w, "_tip_text", None)
    if t:
        return str(t)
    label = label_of(w)
    tip, need = guide.lookup(label, scopes_of(w))
    if not tip:
        return ""
    if need and _disabled(w):
        return f"{tip}\n還不能按：{need}"
    shown = ""
    try:
        shown = str(w.cget("text"))
    except (tk.TclError, AttributeError):
        pass
    if shown and guide.norm(shown) != guide.norm(label):    # 很窄時只顯示圖示：把完整的名稱也寫出來
        return f"{guide.norm(label)}：{tip}"
    return tip


def _disabled(w):
    try:
        return bool(w.instate(["disabled"]))
    except (AttributeError, tk.TclError):
        try:
            return str(w.cget("state")) == "disabled"
        except (tk.TclError, AttributeError):
            return False


def has_tip(w):
    return bool(getattr(w, "_tip_text", None) or getattr(w, "_file_hint", None)
                or guide.lookup(label_of(w), scopes_of(w))[0])


# ---------------------------------------------------------------------------------------------- 提示視窗
class _Manager:
    def __init__(self, root, app=None):
        self.root = root
        self.app = app
        self.job = None
        self.win = None
        self.lab = None
        self.cur = None
        self.cell = None              # 畫布上現在指到的那一格的說明（canvas_moved）
        self.quiet = None             # 剛按過的元件：滑鼠離開它之前不再跳提示
        for c in CLASSES:
            root.bind_class(c, "<Enter>", self._enter, add="+")
            root.bind_class(c, "<Leave>", self._leave, add="+")
            root.bind_class(c, "<ButtonPress>", self._press, add="+")
        for c in ("TButton", "Button"):
            root.bind_class(c, "<ButtonRelease-1>", self._clicked, add="+")
        # v0.40：按了按鈕打開小視窗時，提示不能留在畫面上蓋住小視窗
        root.bind_class("Toplevel", "<Map>", self._top_mapped, add="+")

    def _top_mapped(self, e):
        if self.win is not None and e.widget is self.win:
            return
        if self.cur is not None:
            self.quiet = self.cur
        self._leave()

    def _press(self, e):
        if not isinstance(e.widget, str):
            self.quiet = e.widget
            if self.app is not None:                         # v0.40：按了按鈕馬上開始背景工作 → 按鈕上轉圈圈
                try:
                    if e.widget.winfo_class() == "TButton":
                        import time as _t
                        self.app._last_press = (e.widget, _t.monotonic())
                except tk.TclError:
                    pass
        self._leave()

    def _enter(self, e):
        w = e.widget
        if isinstance(w, str):
            return
        if w is self.quiet:                                  # 按了以後（跳出小視窗、焦點換來換去）又「進來」：不算
            return
        self.quiet = None
        self._cancel()
        self.cur = w
        try:
            self.job = self.root.after(DELAY, lambda: self.show(w, check=True))
        except tk.TclError:
            self.job = None

    # v0.122：畫在畫布上的按鈕（ButtonFlow…）從 v0.64 起說明有算出來、但沒有人把它跳出來（上面只綁按鈕類的元件）
    def canvas_moved(self, cv):
        """滑鼠在畫布列上移動：指到的那一格換了（cv._tip_text 變了）→ 停一下跳出那一格的說明；同一格不重來。"""
        t = str(getattr(cv, "_tip_text", "") or "")
        if cv is self.cur and t == self.cell:
            return
        self._cancel()
        self.hide()
        self.cur, self.cell = cv, t
        if t:
            try:
                self.job = self.root.after(DELAY, lambda: self.show(cv, check=True, pointer=True))
            except tk.TclError:
                self.job = None

    def canvas_pressed(self):
        """按了那一格：收掉說明，移到別格之前不再跳（cur、cell 留著）。"""
        self._cancel()
        self.hide()

    def _leave(self, e=None):
        if e is not None and self.quiet is not None and getattr(e, "widget", None) is self.quiet:
            try:
                if not _pointer_over(self.quiet):          # 真的移出去了：下次進來再跳提示
                    self.quiet = None
            except tk.TclError:
                self.quiet = None
        self._cancel()
        self.cur = None
        self.hide()

    def _cancel(self):
        if self.job is not None:
            try:
                self.root.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None

    def show(self, w, text=None, check=False, pointer=False):
        """pointer = 放在滑鼠下面（畫布很寬，放在元件左下角會離指的那一格很遠）。"""
        self.job = None
        try:
            if not w.winfo_exists() or not w.winfo_ismapped():
                return
            if check and not _pointer_over(w):                # 滑鼠已經不在上面（例如按了以後跳出小視窗）
                return
            text = text if text is not None else tip_of(w)
            if not text:
                return
            if self.win is None or not self.win.winfo_exists():
                self.win = tk.Toplevel(self.root)
                self.win._auto_wrapped = True
                self.win.wm_overrideredirect(True)
                self.win.withdraw()
                self.lab = tk.Label(self.win, text="", bg=T.TIP_BG, fg=T.TIP_FG, font=T.font(9), justify="left",
                                    wraplength=T.px(340), padx=8, pady=5)
                self.lab.pack()
            self.lab.configure(text=text, wraplength=T.px(420 if len(text) > 120 else 340))   # 開檔說明比較長：寬一點
            self.win.update_idletasks()
            tw, th = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
            sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
            if pointer:
                x, y0 = w.winfo_pointerxy()
                top_, y = y0 - T.px(8), y0 + T.px(20)
            else:
                x, top_ = w.winfo_rootx() + 12, w.winfo_rooty() - 4
                y = w.winfo_rooty() + w.winfo_height() + 4
            if y + th > sh - 8:                                 # 下面放不下：放到上面
                y = top_ - th
            x = max(4, min(x, sw - tw - 4))
            self.win.wm_geometry(f"+{x}+{y}")
            self.win.deiconify()
            self.win.lift()
        except tk.TclError:
            pass

    def hide(self):
        try:
            if self.win is not None and self.win.winfo_exists():
                self.win.withdraw()
        except tk.TclError:
            pass

    def _clicked(self, e):
        w = e.widget
        if isinstance(w, str) or self.app is None or _disabled(w):
            return
        try:
            if w.winfo_containing(e.x_root, e.y_root) is not w:   # 按下去又移出去 = 沒有按
                return
        except (tk.TclError, KeyError):
            return
        mark_used(self.app, w)


def _pointer_over(w):
    """滑鼠現在是不是真的在 w（或它裡面的元件）上面。"""
    try:
        px, py = w.winfo_pointerxy()
        under = w.winfo_containing(px, py)
    except (tk.TclError, KeyError):
        return True
    while under is not None:
        if under is w:
            return True
        try:
            under = under.master
        except AttributeError:
            return False
    return False


def install(root, app=None):
    global _MGR
    if _MGR is None or _MGR.root is not root:
        _MGR = _Manager(root, app)
    elif app is not None:
        _MGR.app = app
    return _MGR


def manager():
    return _MGR


def canvas_tips(cv):
    """畫布列（canvas_rows._CanvasRow）：滑鼠停在一格上跳出它的說明。說明 = cv._tip_text，誰指到哪一格由畫布自己更新。"""
    wait = [False]

    def moved():
        wait[0] = False
        if _MGR is not None:
            _MGR.canvas_moved(cv)

    def motion(_e):                                          # 等畫布自己的 <Motion> 更新完「指到哪一格」再看
        if not wait[0]:
            wait[0] = True
            cv.after_idle(moved)
    cv.bind("<Motion>", motion, add="+")
    cv.bind("<Leave>", lambda e: _MGR and _MGR._leave(), add="+")
    cv.bind("<ButtonPress>", lambda e: _MGR and _MGR.canvas_pressed(), add="+")


def note_press(w):
    """畫布上的按鈕按下去了：馬上開始背景工作的話，那一格轉圈圈（和真的按鈕一樣，app._spin_for）。"""
    if _MGR is not None and _MGR.app is not None:
        import time as _t
        _MGR.app._last_press = (w, _t.monotonic())


def note_click(w):
    """畫在 Canvas 上的按鈕（canvas_bars）被點了：和真的按鈕一樣記成用過、多記一次。"""
    if _MGR is None or _MGR.app is None:
        return
    try:
        mark_used(_MGR.app, w)
    except Exception:
        pass


# ---------------------------------------------------------------------------------------------- 用過的功能
def used_key(scope, label):
    return guide.used_key(scope, label)


def mark_used(app, w=None, scope=None, label=None):
    """記下用過這個按鈕（頁面:文字）。"""
    if w is not None:
        label = label_of(w)
        sc = scopes_of(w)
        keys = [used_key(s, label) for s in sc[:2]]
    else:
        keys = [used_key(scope, label)]
    u = app.state.setdefault("used", [])
    changed = False
    for k in keys:
        if k not in u:
            u.append(k)
            changed = True
    from . import featuremap                                # v0.66：每按一次記一次（功能地圖排序、匯出清單）
    featuremap.add_use(app, keys)
    try:
        app.save_state_soon()
    except Exception:
        pass
    if changed:
        del u[:-MAX_USED]
        hook = getattr(app, "on_used", None)
        if callable(hook):
            hook()


# ---------------------------------------------------------------------------------------------- 個別元件的說明
class Tooltip:
    """給個別元件特別的說明（例如標籤、輸入框、或要寫得比 TIPS 更詳細的按鈕）。.text 可以之後再改。"""

    def __init__(self, widget, text):
        self.widget = widget
        widget._tip_text = text
        try:
            cls = widget.winfo_class()
        except tk.TclError:
            cls = ""
        if cls not in CLASSES:                                 # 按鈕類共用 bind_class；其他元件自己綁
            widget.bind("<Enter>", self._enter, add="+")
            widget.bind("<Leave>", lambda e: _MGR and _MGR._leave(), add="+")
            widget.bind("<ButtonPress>", lambda e: _MGR and _MGR._leave(), add="+")

    @property
    def text(self):
        return getattr(self.widget, "_tip_text", "")

    @text.setter
    def text(self, v):
        self.widget._tip_text = v

    def _enter(self, e):
        if _MGR is None:
            install(self.widget.winfo_toplevel())
        _MGR._enter(e)


# ---------------------------------------------------------------------------------------------- 找到、閃一下
def walk(w):
    yield w
    try:
        kids = w.winfo_children()
    except tk.TclError:
        return
    for c in kids:
        yield from walk(c)


def find_button(root_widget, label, visible_only=False):
    """在某一塊裡找文字（比對時去掉圖示）是 label 的按鈕。"""
    want = guide.norm(label)
    for w in walk(root_widget):
        try:
            if w.winfo_class() not in CLASSES:
                continue
        except tk.TclError:
            continue
        if guide.norm(label_of(w)) == want:
            if visible_only:
                try:
                    if not w.winfo_ismapped():
                        continue
                except tk.TclError:
                    continue
            return w
    return None


def reveal(w):
    """讓元件看得到：在分頁裡就切過去、在可以捲動的區塊裡就捲過去。"""
    from .widgets import ScrollFrame
    try:                                                         # v0.64：在藏起來的 Flake 定位視窗裡 → 先打開、拉到前面
        top = w.winfo_toplevel()
        show = getattr(top, "_show", None) if getattr(top, "_is_flake_win", False) else None
        if show is not None and (str(top.state()) == "withdrawn" or not top.winfo_ismapped()):
            show()
    except (tk.TclError, AttributeError):
        pass
    chain = []
    m = w
    while m is not None:
        chain.append(m)
        m = getattr(m, "master", None)
    for i, m in enumerate(chain[1:], 1):
        child = chain[i - 1]
        try:
            if isinstance(m, ttk.Notebook):
                m.select(child)
            elif callable(getattr(m, "_ribbon_show", None)):      # v0.41：Flake 分頁式工具列的某一頁
                m._ribbon_show()
        except tk.TclError:
            pass
    try:
        w.update_idletasks()
    except tk.TclError:
        return
    for m in chain[1:]:
        if isinstance(m, ScrollFrame):
            try:
                m.see(w)
            except Exception:
                pass


_FLASHING = []            # 目前閃著的框（換到下一個要指的地方時先收掉舊的，不會同時留好幾圈）


def clear_flash():
    """收掉所有還在閃的框（導覽換步驟時用）。"""
    while _FLASHING:
        bars = _FLASHING.pop()
        for b in bars:
            try:
                b.destroy()
            except tk.TclError:
                pass


def flash(w, times=3, color=None, region=None):
    """閃一下：在元件四周畫一圈粗框（不改元件本身），大約 1.5 秒。
    region = (x, y, 寬, 高)（相對 w）：只框 w 裡的那一塊（v0.64：畫在 Canvas 上的按鈕，例如三點對位表、Flake 工具列）。"""
    try:
        if not w.winfo_exists():
            return False
        reveal(w)
        top = w.winfo_toplevel()
        top.update_idletasks()
        if not w.winfo_ismapped():
            proxy = getattr(w, "_flash_proxy", None)       # v0.55：收在「⋯ 更多 ▾」裡的按鈕 → 閃「更多」
            if proxy is None or proxy is w:
                return False
            reg = None
            fr = getattr(proxy, "flash_region", None)       # 畫布：只閃那一格
            if callable(fr):
                try:
                    reg = fr(w)
                except Exception:                           # noqa: BLE001 - 找不到那一格就閃整個
                    reg = None
            return flash(proxy, times, color, region=reg)
    except tk.TclError:
        return False
    color = color or "#f59e0b"
    pad, th = 3, 3
    bars = [tk.Frame(top, bg=color, highlightthickness=0, bd=0) for _ in range(4)]
    last = [None]

    def geo():
        x = w.winfo_rootx() - top.winfo_rootx() - pad
        y = w.winfo_rooty() - top.winfo_rooty() - pad
        if region:
            rx, ry, rw, rh = region
            return int(x + rx), int(y + ry), int(rw) + 2 * pad, int(rh) + 2 * pad
        return x, y, w.winfo_width() + 2 * pad, w.winfo_height() + 2 * pad

    def put():
        """框跟著元件：視窗剛開好、版面還在調整時元件會移動；位置沒變就不動（很輕）。"""
        g = geo()
        if g == last[0]:
            return
        last[0] = g
        x, y, ww, hh = g
        for b, (bx, by, bw, bh) in zip(bars, ((x, y, ww, th), (x, y + hh - th, ww, th),
                                              (x, y, th, hh), (x + ww - th, y, th, hh))):
            # bordermode="outside"：座標從視窗外緣算（視窗有 padx / pady 時，預設的 inside 會讓框整個偏掉）
            b.place(x=bx, y=by, width=bw, height=bh, bordermode="outside")
            b.lift()
    try:
        put()
    except tk.TclError:
        return False
    _FLASHING.append(bars)
    other = color if color != "#f59e0b" else "#fde68a"

    def step(k):
        """換顏色；元件搬動了才重新放框（不重新排版）：舊電腦、動畫進行中也不會卡。"""
        try:
            if k >= times * 2 or not bars[0].winfo_exists() or not w.winfo_ismapped():
                for b in bars:
                    b.destroy()
                if bars in _FLASHING:
                    _FLASHING.remove(bars)
                return
            put()
            for b in bars:
                b.configure(bg=color if k % 2 == 0 else other)
            top.after(260, lambda: step(k + 1))
        except tk.TclError:
            if bars in _FLASHING:
                _FLASHING.remove(bars)
    step(0)
    return True
