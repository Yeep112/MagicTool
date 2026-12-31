"""自己畫的清單、分頁、按鈕列，也能只用鍵盤（v0.127.0，使用者 2026-12-31「給別人用之前的 20 件事」第 15 項）。

一張畫布上畫了好幾格的元件（上方分頁、分析清單、標籤列、單選列、標題列的按鈕…），滑鼠點得到，鍵盤本來走不到。
attach 之後：Tab 走到整個元件 → ← → ↑ ↓、Home、End 換格 → Enter 或空白鍵＝在那一格點一下（走同一個 _click，不另外寫一套）。
走到的那一格畫一圈框；焦點離開就擦掉。沒有格子（現在沒東西可以點）的時候 Tab 會跳過它。
"""
from __future__ import annotations

import tkinter as tk

from . import theme as T

TAG = "keynav"
PREV, NEXT = ("Left", "Up"), ("Right", "Down")


class _At:
    """假裝在那一格的正中間點一下。"""

    def __init__(self, w, box):
        self.widget, self.num = w, 1
        self.x, self.y = int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2)
        self.x_root, self.y_root = w.winfo_rootx() + self.x, w.winfo_rooty() + self.y
        self.state = self.delta = 0


def plain_boxes(w):
    """w.boxes → [(x0, y0, x1, y1)]。每種元件記的樣子差一點：(框, 東西)，或直接四個數字。"""
    out = []
    for b in getattr(w, "boxes", None) or []:
        b = b[0] if len(b) and isinstance(b[0], (tuple, list)) else b
        if len(b) >= 4 and all(isinstance(v, (int, float)) for v in b[:4]):
            out.append(tuple(b[:4]))
    return out


def attach(w, boxes=None, start=None, click=None, color=None):
    """boxes()：現在有哪些格；start()：走進來時停在第幾格；click(event)：點一下。"""
    boxes = boxes or (lambda: plain_boxes(w))
    click = click or (lambda e: w._click(e))
    st = {"i": 0, "on": False, "job": None}

    def wanted(*_a):
        try:
            return "1" if w.winfo_viewable() and boxes() else "0"
        except tk.TclError:
            return "0"

    def ring():
        st["job"] = None
        try:
            w.delete(TAG)
            bs = boxes() if st["on"] else []
            if not bs:
                return
            st["i"] = max(0, min(st["i"], len(bs) - 1))
            x0, y0, x1, y1 = bs[st["i"]]
            col = color() if color else (T.FOCUS or "#2563eb")
            w.create_rectangle(max(x0, 0) + 1, max(y0, 0) + 1, max(x1 - 2, x0 + 3), max(y1 - 2, y0 + 3), outline=col, width=2, tags=(TAG,))
            see(w, y0, y1)
        except tk.TclError:
            pass

    def later(_e=None):
        if st["on"] and st["job"] is None:                   # 按下去之後元件會重畫（整張擦掉）：畫好再補上框
            st["job"] = w.after_idle(ring)

    def focus_in(_e):
        st["on"] = True
        try:
            if start is not None:
                st["i"] = int(start() or 0)
        except (tk.TclError, TypeError, ValueError):
            st["i"] = 0
        ring()

    def focus_out(_e):
        st["on"] = False
        ring()

    def key(e):
        bs = boxes()
        if not bs or e.state & 0x4:                          # Ctrl＋方向鍵不搶
            return None
        i, n = st["i"], len(bs)
        if e.keysym in PREV:
            i -= 1
        elif e.keysym in NEXT:
            i += 1
        elif e.keysym == "Home":
            i = 0
        elif e.keysym == "End":
            i = n - 1
        st["i"] = max(0, min(i, n - 1))
        ring()
        return "break"

    def press(_e):
        bs = boxes()
        if not bs:
            return None
        st["i"] = min(st["i"], len(bs) - 1)
        click(_At(w, bs[st["i"]]))
        later()
        return "break"

    w.configure(takefocus=w.register(wanted), highlightthickness=0)
    w.bind("<FocusIn>", focus_in, add="+")
    w.bind("<FocusOut>", focus_out, add="+")
    w.bind("<Configure>", later, add="+")
    for k in PREV + NEXT + ("Home", "End"):
        w.bind(f"<KeyPress-{k}>", key, add="+")
    for k in ("Return", "KP_Enter", "space"):
        w.bind(f"<KeyPress-{k}>", press, add="+")
    w._keynav = st
    return st


def see(w, y0, y1):
    """外面有捲動區（ScrollFrame）、那一格在看不到的地方 → 捲過去。"""
    p = w.master
    while p is not None:
        c = getattr(p, "canvas", None)
        body = getattr(p, "body", None)
        if isinstance(c, tk.Canvas) and body is not None and c is not w:
            top = w.winfo_rooty() - body.winfo_rooty()
            total, view = max(body.winfo_height(), 1), c.winfo_height()
            a = c.canvasy(0)
            if top + y0 < a:
                c.yview_moveto(max(0, top + y0 - 8) / total)
            elif top + y1 > a + view:
                c.yview_moveto(max(0, top + y1 + 8 - view) / total)
            return
        p = p.master


def one(w, do, on=None):
    """一個可以點的字、圖（不是按鈕）：Tab 走得到，Enter、空白鍵＝點一下。on：走到時的底色。"""
    off = str(w.cget("bg"))

    def press(_e):
        do()
        return "break"

    w.configure(takefocus=1)
    w.bind("<FocusIn>", lambda e: w.configure(bg=on or T.HOVER), add="+")
    w.bind("<FocusOut>", lambda e: w.configure(bg=off), add="+")
    for k in ("Return", "KP_Enter", "space"):
        w.bind(f"<KeyPress-{k}>", press, add="+")
    return w
