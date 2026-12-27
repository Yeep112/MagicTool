"""介面的小動畫（v0.40）：滑過按鈕 / 分頁時顏色淡入、分頁底線滑過去、狀態列淡出、按鈕上的轉圈圈。

都很輕：每一格 ≤ 30 ms、最多 4 格；舊電腦模式（設定）整個關掉，直接跳到結果。
Tk 只能在主執行緒碰：這裡全部用 after() 排在主執行緒。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import skin as K
from . import theme as T
from .colors import mix

ENABLED = True
STEP_MS = 28
_PREFIX = ("Fa1.", "Fa2.")


def set_enabled(on):
    global ENABLED
    ENABLED = bool(on)


def _cancel(w, attr):
    job = getattr(w, attr, None)
    if job is not None:
        try:
            w.after_cancel(job)
        except tk.TclError:
            pass
        setattr(w, attr, None)


# ---------------------------------------------------------------------------------------------- 顏色淡入
def fade(widgets, opt, c0, c1, steps=3, attr="_fade_job", done=None):
    """widgets 的 opt（bg / fg）從 c0 漸變到 c1（steps 格）。動畫關掉時直接設成 c1。"""
    widgets = [w for w in widgets if w is not None]
    if not widgets:
        return
    lead = widgets[0]
    _cancel(lead, attr)

    def put(c):
        for w in widgets:
            try:
                w.configure(**{opt: c})
            except tk.TclError:
                pass
    if not ENABLED or steps <= 1 or c0 == c1:
        put(c1)
        if done:
            done()
        return

    def step(k):
        setattr(lead, attr, None)
        try:
            if not lead.winfo_exists():
                return
        except tk.TclError:
            return
        put(mix(c0, c1, k / steps))
        if k < steps:
            try:
                setattr(lead, attr, lead.after(STEP_MS, lambda: step(k + 1)))
            except tk.TclError:
                pass
        elif done:
            done()
    step(1)


# ---------------------------------------------------------------------------------------------- ttk 按鈕滑過淡入
class ButtonFade:
    """所有 ttk 按鈕：滑鼠移進來時背景分兩格淡到「滑過」的顏色，移出去再淡回來。

    做法：替按鈕的樣式做兩個中間色的子樣式（Fa1.樣式、Fa2.樣式，只改背景），依序換上去，最後換回原本的樣式
    （原本樣式的 active 顏色就是終點）。程式自己換了按鈕的樣式（例如變成綠色的「可以寫入了」）就停下來，不蓋掉。"""

    def __init__(self, root):
        self.root = root
        self.style = ttk.Style(root)
        self.made = set()
        root.bind_class("TButton", "<Enter>", self._enter, add="+")
        root.bind_class("TButton", "<Leave>", self._leave, add="+")
        root.bind_class("TButton", "<ButtonPress-1>", self._press, add="+")

    def _base(self, w):
        s = str(w.cget("style") or "TButton")
        for p in _PREFIX:
            if s.startswith(p):
                return getattr(w, "_fa_base", s[len(p):])
        return s

    def _variants(self, base):
        st = self.style
        if base in K.SPEC:                                   # v0.106.0：圓角按鈕（底是圖）：中間色也做成圖
            names = [p + base for p in _PREFIX]
            try:
                return names if all(K.fade_style(st, base, n, k / 3) for k, n in enumerate(names, 1)) else None
            except tk.TclError:
                return None
        try:
            c0 = st.lookup(base, "background")
            c1 = st.lookup(base, "background", ("active",))
        except tk.TclError:
            return None
        if not c0 or not c1 or c0 == c1 or not str(c0).startswith("#") or not str(c1).startswith("#"):
            return None
        names = [p + base for p in _PREFIX]
        if base not in self.made:
            try:
                pressed = st.lookup(base, "background", ("pressed",)) or c1
                for k, n in enumerate(names, 1):
                    mid = mix(c0, c1, k / 3)
                    st.configure(n, background=mid)
                    st.map(n, background=[("pressed", pressed), ("disabled", st.lookup(base, "background",
                                                                                        ("disabled",)) or c0),
                                          ("active", mid)])
            except tk.TclError:
                return None
            self.made.add(base)
        return names

    def _run(self, w, seq, base):
        _cancel(w, "_fa_job")

        def step(k):
            w._fa_job = None
            try:
                if not w.winfo_exists():
                    return
                cur = str(w.cget("style") or "TButton")
                if k > 0 and cur != seq[k - 1]:              # 程式自己換了樣式：不要蓋掉
                    return
                w.configure(style=seq[k])
                if k + 1 < len(seq):
                    w._fa_job = w.after(STEP_MS, lambda: step(k + 1))
            except tk.TclError:
                pass
        step(0)

    def _enter(self, e):
        w = e.widget
        if not ENABLED or isinstance(w, str):
            return
        try:
            if w.instate(["disabled"]):
                return
            base = self._base(w)
            names = self._variants(base)
        except tk.TclError:
            return
        if not names:
            return
        w._fa_base = base
        self._run(w, names + [base], base)

    def _leave(self, e):
        w = e.widget
        if not ENABLED or isinstance(w, str):
            return
        base = getattr(w, "_fa_base", None)
        if base is None:
            return
        names = self._variants(base)
        if not names:
            return
        try:
            cur = str(w.cget("style") or "TButton")
        except tk.TclError:
            return
        if cur not in names + [base]:
            return
        self._run(w, [names[1], names[0], base], base)

    def _press(self, e):
        w = e.widget
        base = getattr(w, "_fa_base", None)
        if base is None or isinstance(w, str):
            return
        _cancel(w, "_fa_job")
        try:
            if str(w.cget("style")).startswith(_PREFIX):
                w.configure(style=base)
        except tk.TclError:
            pass


# ---------------------------------------------------------------------------------------------- 表格列滑過
class TreeHover:
    """所有表格（ttk.Treeview）：滑鼠移到哪一列，那一列的底色淡淡地亮起來（分三格淡入），移開就拿掉。
    用一個 tag（_hov）上色，不改到表格自己的 tag 和選取的顏色；選到的那一列不另外上色。"""

    TAG = "_hov"

    def __init__(self, root):
        self.root = root
        root.bind_class("Treeview", "<Motion>", self._move, add="+")
        root.bind_class("Treeview", "<Leave>", self._leave, add="+")
        root.bind_class("Treeview", "<ButtonPress-1>", self._leave, add="+")

    def _set(self, tv, row):
        old = getattr(tv, "_hov_row", None)
        if old == row:
            return
        try:
            if old and tv.exists(old):
                tags = [t for t in tv.item(old, "tags") if t != self.TAG]
                tv.item(old, tags=tags)
            tv._hov_row = None
            if row and tv.exists(row) and row not in tv.selection():
                tags = list(tv.item(row, "tags"))
                if self.TAG not in tags:
                    tv.item(row, tags=[self.TAG] + tags)      # 放第一個：顏色優先
                tv._hov_row = row
                base = T.CARD
                end = T.HOVER if T.HOVER != base else mix(base, T.TEXT, 0.06)
                if not ENABLED:
                    tv.tag_configure(self.TAG, background=end)
                    return
                _cancel(tv, "_hov_job")

                def step(k, n=3):
                    tv._hov_job = None
                    try:
                        tv.tag_configure(self.TAG, background=mix(base, end, k / n))
                        if k < n:
                            tv._hov_job = tv.after(STEP_MS, lambda: step(k + 1))
                    except tk.TclError:
                        pass
                step(1)
        except tk.TclError:
            pass

    def _move(self, e):
        tv = e.widget
        if isinstance(tv, str):
            return
        try:
            row = tv.identify_row(e.y)
        except tk.TclError:
            return
        self._set(tv, row or None)

    def _leave(self, e):
        tv = e.widget
        if isinstance(tv, str):
            return
        _cancel(tv, "_hov_job")
        self._set(tv, None)


_FADER = None
_HOVER = None


def install(root):
    global _FADER, _HOVER
    if _FADER is None or _FADER.root is not root:
        _HOVER = TreeHover(root)
        _FADER = ButtonFade(root)
        root.bind("<Destroy>", lambda e: _SPIN.clear() if e.widget is root else None, add="+")   # 圖跟著視窗收掉
    return _FADER


# ---------------------------------------------------------------------------------------------- 轉圈圈
_SPIN = {}


def _spin_frames(size, color):
    key = (size, color)
    if key in _SPIN:
        return _SPIN[key]
    from PIL import Image, ImageDraw, ImageTk
    frames = []
    s = size * 4
    for k in range(8):
        im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        a0 = k * 45
        d.arc([2, 2, s - 3, s - 3], start=a0, end=a0 + 270, fill=color, width=max(2, s // 7))
        frames.append(ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS)))
    _SPIN[key] = frames
    return frames


class Spinner:
    """按鈕上的小轉圈圈（背景計算時）：start() / stop()。按鈕的字不變（說明、導覽、自我測試都照字找按鈕）。"""

    def __init__(self, button, color=None):
        self.b = button
        if color is None and ".Accent." in str(button.cget("style") or ""):      # v0.122：實心按鈕上用字的顏色（以前灰紫色幾乎看不到）
            color = str(ttk.Style(button).lookup(str(button.cget("style")), "foreground") or "") or None
        self.color = color or T.MUTED
        self.job = None
        self.k = 0
        self.frames = None
        self._old = None

    def start(self):
        if self.job is not None:
            return self
        try:
            self.frames = _spin_frames(self._size(), self.color)
            self._old = (str(self.b.cget("image")), str(self.b.cget("compound")))
            self.b.configure(compound="left")
        except Exception:                               # noqa: BLE001  沒有 PIL 或按鈕不支援圖：不轉
            self.frames = None
            return self
        self._tick()
        self._row_check()
        return self

    def _size(self):
        """圈圈不能比按鈕的字高（不然按鈕變高，放在剛好的地方會被切掉）：用按鈕字型的行高。"""
        want = max(10, T.px(13))
        try:
            import tkinter.font as tkfont
            st = ttk.Style(self.b)
            fnt = st.lookup(str(self.b.cget("style") or "TButton"), "font") or st.lookup("TButton", "font") \
                or "TkDefaultFont"
            lh = tkfont.Font(root=self.b, font=fnt).metrics("linespace")
            return max(8, min(want, int(lh) - 2))
        except Exception:                               # noqa: BLE001
            return want

    def _row_check(self):
        """按鈕多了 / 少了圖，要的高度會變：在自動換行的那一排裡的話，請那一排再對一次高度。"""
        try:
            row = self.b.master
            if hasattr(row, "_verify_soon"):
                row._verify_soon(60)
        except Exception:                               # noqa: BLE001
            pass

    def _tick(self):
        self.job = None
        try:
            if not self.b.winfo_exists() or not self.frames:
                return
            self.b.configure(image=self.frames[self.k % len(self.frames)])
        except tk.TclError:
            return
        self.k += 1
        self.job = self.b.after(90, self._tick)

    def stop(self):
        if self.job is not None:
            try:
                self.b.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        try:
            if self.b.winfo_exists():
                img, comp = self._old or ("", "none")
                self.b.configure(image=img, compound=comp or "none")
                self._row_check()
        except tk.TclError:
            pass

    @property
    def running(self):
        return self.job is not None
