"""下拉選單打字找（v0.126.0）：PPMS、SQUID 的檔有幾十個欄位，以前只能一格一格捲。

點開選單直接打字（例如 res）→ 跳到第一個有這些字的項目；再打同一個字找下一個；停 1 秒重新開始。Enter 選、Esc 關掉。
沒點開、只是停在選單上時打字：會先幫你點開。App.__init__ 呼叫一次 install(root)，全部的唯讀下拉選單都有，不用各自綁。
可以打字的下拉選單（字型、自己填的值）不動。"""
from __future__ import annotations

import time
import tkinter as tk

PAUSE_S = 1.0
FLAG = "::magic_combo_find"


def match(items, typed, start=0):
    """第幾個項目有 typed（不分大小寫）；開頭就是的優先，從 start 開始往後找、找完一圈。沒有 → None。"""
    q = typed.strip().lower()
    if not q or not items:
        return None
    low = [str(x).lower() for x in items]
    order = [(start + k) % len(low) for k in range(len(low))]
    for ok in (lambda s: s.startswith(q), lambda s: q in s):
        for i in order:
            if ok(low[i]):
                return i
    return None


class _Finder:
    def __init__(self, root, say=None):
        self.root, self.say = root, say
        self.text, self.when, self.box = "", 0.0, ""

    def _type(self, box, ch):
        now = time.monotonic()
        if box != self.box or now - self.when > PAUSE_S:
            self.text = ""
        self.box, self.when = box, now
        again = bool(self.text) and set(self.text) == {ch}          # 一直按同一個字：找下一個
        self.text = self.text if again else self.text + ch
        return again

    def on_list(self, e):
        """選單打開時（e.widget 是 Tk 自己的清單，Python 這邊只有路徑）。"""
        ch = (e.char or "").lower()
        if not ch or not ch.isprintable() or ch.isspace() and not self.text or e.state & 0x0004:      # Ctrl 組合鍵、Enter、方向鍵照舊
            return None
        lb, tk_ = str(e.widget), self.root.tk
        try:
            again = self._type(lb, ch)
            items = tk_.splitlist(tk_.call(lb, "get", 0, "end"))
            cur = tk_.splitlist(tk_.call(lb, "curselection"))
            at = int(cur[0]) if cur else 0
            i = match(items, self.text, at + 1 if again else at)
            if i is None and len(self.text) > 1 and not again:
                self.text = ch                                      # 打錯：從這個字重新找
                i = match(items, ch, at)
            if i is not None:
                tk_.call(lb, "selection", "clear", 0, "end")
                tk_.call(lb, "selection", "set", i)
                tk_.call(lb, "activate", i)
                tk_.call(lb, "see", i)
            if self.say:
                self.say(f"找「{self.text}」：" + (str(items[i]) if i is not None else "沒有這個選項"))
        except tk.TclError:
            return None
        return "break"

    def on_box(self, e):
        """停在唯讀的選單上打字（還沒點開）：幫忙點開，這個字也算進去。"""
        w = e.widget
        ch = e.char or ""
        try:
            if not ch.isprintable() or not ch.strip() or e.state & 0x0004 or str(w.cget("state")) != "readonly" or not w.cget("values"):
                return None
            self.root.tk.call("ttk::combobox::Post", w)
            lb = f"{self.root.tk.call('ttk::combobox::PopdownWindow', w)}.f.l"
        except (tk.TclError, AttributeError):
            return None
        self.on_list(_Key(lb, ch, 0))
        return "break"


class _Key:
    def __init__(self, widget, char, state):
        self.widget, self.char, self.state = widget, char, state


def install(root, say=None):
    """整個程式綁一次；say(文字)：狀態列說現在找到哪一個。"""
    try:
        if root.tk.call("info", "exists", FLAG):
            return None
        root.tk.call("set", FLAG, 1)
    except tk.TclError:
        return None
    f = _Finder(root, say)
    root.bind_class("ComboboxListbox", "<Key>", f.on_list, add="+")
    root.bind_class("TCombobox", "<Key>", f.on_box, add="+")
    return f
