"""更新說明的視窗：一次跳過好幾版時，每一版的說明都列出來（可以用滾輪捲動，按鈕固定在下面不會被擠掉）。

用在：「有新版本」（要不要更新）、「這版新增了什麼」（更新後第一次開啟）。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import theme as T
from .widgets import fit_label, fit_window

ICONS = {"舊電腦模式": "bulb", "復原沒存檔的工作": "restore", "有新版本": "save", "這版新增了什麼": "spark"}     # 標題列的圖示（v0.120）


class NotesDialog(tk.Toplevel):
    """entries = [(版本, 日期, [說明…])]；buttons = [(文字, 結果)]，第一個是主要按鈕。
    按下按鈕（或關閉視窗 = 最後一個按鈕的結果）後呼叫 on_done(結果)。不會卡住主視窗的其他工作。"""

    def __init__(self, parent, title, head, entries, buttons=(("好", "ok"),), on_done=None, foot="", prefix="v"):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=T.CARD, padx=16, pady=14)
        self.transient(parent)
        self.on_done = on_done
        self.result = None
        self._default = buttons[-1][1] if buttons else None
        fit_window(self, T.px(640), T.px(520), T.px_min(420), T.px_min(300))
        from .dialog_head import add_head
        add_head(self, title, icon=ICONS.get(title, "spark"))
        # ---- 下：按鈕（先放：視窗再矮也看得到）
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(10, 0))
        self.buttons = []
        for i, (text, value) in enumerate(reversed(list(buttons))):
            b = ttk.Button(bf, text=text, style="Neutral.Accent.TButton" if i == len(buttons) - 1 else
                           "Neutral.Ghost.TButton", command=lambda v=value: self.done(v))
            b.pack(side="right", padx=(6, 0))
            self.buttons.insert(0, b)
        if foot:
            fit_label(tk.Label(self, text=foot, bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                               justify="left")).pack(side="bottom", fill="x", pady=(8, 0))
        # ---- 上：標題
        fit_label(tk.Label(self, text=head, bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"), anchor="w",
                           justify="left")).pack(fill="x")
        # ---- 中：每一版的說明（可以捲動）
        box = tk.Frame(self, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        box.pack(fill="both", expand=True, pady=(8, 0))
        # wrap="char"：中文沒有空格，用 "word" 會在空格處提早斷行（一行只剩幾個字）
        self.text = tk.Text(box, wrap="char", bd=0, highlightthickness=0, padx=10, pady=8, bg=T.CARD, fg=T.TEXT,
                            font=T.font(10), spacing1=2, spacing3=2, cursor="arrow")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("ver", font=T.font(11, "bold"), foreground=T.accent("_")["text"], spacing1=10)
        self.text.tag_configure("date", font=T.font(9), foreground=T.MUTED)
        self.text.tag_configure("item", lmargin1=T.px(14), lmargin2=T.px(28))
        for k, (v, d, notes) in enumerate(entries):
            self.text.insert("end", ("\n" if k else "") + f"{prefix}{v}", "ver")
            if d:
                self.text.insert("end", f"　{d}", "date")
            self.text.insert("end", "\n")
            for n in notes or []:
                self.text.insert("end", f"‧ {n}\n", "item")
        self.text.configure(state="disabled")
        # 滾輪：滑鼠在視窗裡任何地方都捲說明（不用先點一下；Windows 的滾輪預設只給有焦點的元件）
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind(seq, self._wheel)
            self.text.bind(seq, self._wheel)
        self.bind("<Escape>", lambda e: self.done(self._default))
        self.bind("<Return>", lambda e: self.done(buttons[0][1]) if buttons else None)
        self.protocol("WM_DELETE_WINDOW", lambda: self.done(self._default))
        try:
            self.buttons[0].focus_set()
        except (IndexError, tk.TclError):
            pass

    def _wheel(self, e):
        num = getattr(e, "num", None)
        d = getattr(e, "delta", 0) or 0
        if num == 4 or d > 0:
            n = -max(1, int(abs(d) / 120) * 3) if abs(d) >= 120 else -3 if num == 4 else -1
        elif num == 5 or d < 0:
            n = max(1, int(abs(d) / 120) * 3) if abs(d) >= 120 else 3 if num == 5 else 1
        else:
            return "break"
        self.text.yview_scroll(n, "units")
        return "break"

    def done(self, value):
        if self.result is not None:
            return
        self.result = value
        cb = self.on_done
        try:
            self.destroy()
        except tk.TclError:
            pass
        if cb:
            cb(value)
