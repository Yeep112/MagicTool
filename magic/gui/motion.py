"""介面的小動畫（v0.40）：滑過按鈕 / 分頁時顏色淡入、分頁底線滑過去、狀態列淡出、按鈕上的轉圈圈。

都很輕：每一格 ≤ 30 ms、最多 4 格；舊電腦模式（設定）整個關掉，直接跳到結果。
Tk 只能在主執行緒碰：這裡全部用 after() 排在主執行緒。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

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


_FADER = None


def install(root):
    global _FADER
    if _FADER is None or _FADER.root is not root:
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
        self.color = color or T.MUTED
        self.job = None
        self.k = 0
        self.frames = None
        self._old = None

    def start(self):
        if self.job is not None:
            return self
        try:
            self.frames = _spin_frames(max(10, T.px(13)), self.color)
            self._old = (str(self.b.cget("image")), str(self.b.cget("compound")))
            self.b.configure(compound="left")
        except Exception:                               # noqa: BLE001  沒有 PIL 或按鈕不支援圖：不轉
            self.frames = None
            return self
        self._tick()
        return self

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
        except tk.TclError:
            pass

    @property
    def running(self):
        return self.job is not None
