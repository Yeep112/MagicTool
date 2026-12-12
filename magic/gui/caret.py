"""v0.64：點進輸入框時，游標放在文字最後（使用者 2026-12-11 的規則，所有 Yeep 的軟體都一樣）。

點進去（滑鼠點一下、從別的地方移過來）通常是要「接著打」或「改最後面」，所以游標放最後、不全選；
已經在打字的框裡再點一下，照常放在點的位置（要改中間的字還是可以點過去）。

‧ App.__init__ 呼叫一次 install(root)：用 bind_class 套到全部的輸入框（Entry、ttk.Entry、可以打字的 Combobox、
  Spinbox、Text），不用每個框各自綁。
‧ 只在「滑鼠點進來」（按下之前焦點不在這個框）時才動：程式自己 focus_set + 全選的（例如改名小視窗一開就全選、
  按 Tab 移進來時 Tk 自己的全選）不會被改掉。
‧ 多行的 Text：最後一行在畫面上才移（很長、要捲動的文字不會點一下就跳到最下面）。
‧ 唯讀的（Combobox readonly、state=disabled）不動；個別元件不要這樣時設 widget._keep_caret = True。
"""
from __future__ import annotations

import time
import tkinter as tk

ENTRY_CLASSES = ("Entry", "TEntry", "TCombobox", "TSpinbox", "Spinbox")
TEXT_CLASSES = ("Text",)
WINDOW_S = 0.5                       # 按下滑鼠和拿到焦點相隔這麼久以內，才算「這一下點進來的」

FLAG = "::magic_caret_installed"     # 記在 Tcl 直譯器裡（每個 tk.Tk() 的路徑都是 "."，不能用名字分）


def _editable(w):
    try:
        if getattr(w, "_keep_caret", False):
            return False
        st = str(w.cget("state"))
    except (tk.TclError, AttributeError):
        return False
    if st in ("disabled", "readonly"):
        return False
    try:                                      # ttk 元件：state 也可能是 instate 的旗標
        if hasattr(w, "instate") and (w.instate(["readonly"]) or w.instate(["disabled"])):
            return False
    except tk.TclError:
        pass
    return True


def _has_selection(w):
    try:
        if w.winfo_class() in TEXT_CLASSES:
            return bool(w.tag_ranges("sel"))
        return bool(w.selection_present())
    except (tk.TclError, AttributeError):
        return False


def to_end(w):
    """把游標放到最後（看得到最後面）；回傳有沒有動。"""
    try:
        if not w.winfo_exists() or not _editable(w):
            return False
        if w.winfo_class() in TEXT_CLASSES:
            # 多行的框：最後一行在畫面上才移過去（長的文字不要點一下就跳到最下面，看不到剛剛點的地方）
            if w.dlineinfo("end-1c") is None:
                return False
            w.mark_set("insert", "end-1c")
        else:
            w.icursor("end")
            w.xview_moveto(1.0)
        return True
    except (tk.TclError, AttributeError):
        return False


def _check(w):
    """這一下滑鼠是「點進來」（按下之前焦點不在這個框）→ 游標放最後。在按下滑鼠的處理（Tk 自己放游標、給焦點）之後跑。"""
    if not getattr(w, "_caret_click_in", False):
        return False
    w._caret_click_in = False               # 這一下處理完了（後面再點照常放在點的位置）
    if time.monotonic() - getattr(w, "_caret_press_t", 0.0) > WINDOW_S:
        return False
    try:                                    # 點到下拉箭頭、清單拿走焦點就不動（不看別的焦點：視窗管理員慢的時候 focus 還沒換過來）
        if "popdown" in str(w.tk.call("focus")):
            return False
    except (tk.TclError, AttributeError):
        return False
    if _has_selection(w):                   # 拖曳選了一段字：照使用者選的
        return False
    return to_end(w)


def _before_press(root, path):
    """在 Tk 自己處理按下滑鼠「之前」跑：記下這個框原本有沒有焦點。
    不靠 FocusIn：視窗管理員慢一點才給焦點（或這個視窗本來不是作用中的）時 FocusIn 會晚到或不來，
    v0.64.0 第一次推上去的雲端測試（Linux 125%）就是這樣游標沒移過去。"""
    try:
        w = root.nametowidget(path)
    except (KeyError, tk.TclError, AttributeError):
        return
    try:
        before = str(root.tk.call("focus"))
        w._caret_click_in = before != str(path)
        w._caret_press_t = time.monotonic()
        if w._caret_click_in:
            w.after_idle(lambda: _check(w))
    except (tk.TclError, AttributeError):
        pass


def install(root):
    """套到全部的輸入框（只需要一次；同一個 Tk 重複呼叫不會重複綁；新開的 tk.Tk() 要再套一次）。
    放在各類別原本的 <ButtonPress-1> 前面（Tk 的 bind_class add="+" 只能接在後面，那時焦點已經換了，看不出是不是點進來的）。"""
    if installed(root):
        return False
    cmd = root.register(lambda path: _before_press(root, path))
    for cls in ENTRY_CLASSES + TEXT_CLASSES:
        old = root.bind_class(cls, "<ButtonPress-1>") or ""
        root.tk.call("bind", cls, "<ButtonPress-1>", f"{cmd} %W\n{old}")
    root.tk.call("set", FLAG, cmd)
    return True


def installed(root):
    """這個 Tk 有沒有套用，而且類別的綁定還在（被別的程式整個換掉的話回傳 False）。"""
    try:
        if not int(root.tk.call("info", "exists", FLAG)):
            return False
        cmd = str(root.tk.call("set", FLAG))
        return cmd in str(root.bind_class("TEntry", "<ButtonPress-1>"))
    except tk.TclError:
        return False
