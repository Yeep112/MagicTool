"""v0.64：狀態列的訊息紀錄。

狀態列（視窗最下面一行）放不下的長訊息會被切掉：
  ‧ 滑鼠停在狀態列上 → 顯示這一則的全文；
  ‧ 點一下狀態列 → 列出最近 30 則訊息（新的在上面、有時間，可以複製）。

History：記最近 N 則（一樣的訊息連續出現只記一次，後面寫「×3」），不存檔（只有這次開著的期間）。
StatusLogDialog：列出來的小視窗（可以捲動、⧉ 複製全部、關閉）。
"""
from __future__ import annotations

import time
import tkinter as tk
from collections import deque
from tkinter import ttk

from . import theme as T

KEEP = 30
ICON = {"ok": "✓", "warn": "⚠", "error": "✗"}


class History:
    def __init__(self, keep=KEEP):
        self.items = deque(maxlen=int(keep))         # [時間, 種類, 文字, 次數]

    def add(self, text, kind="info", t=None):
        text = str(text or "").strip()
        if not text:
            return False
        t = time.time() if t is None else t
        if self.items and self.items[-1][2] == text and self.items[-1][1] == kind:
            self.items[-1][0] = t
            self.items[-1][3] += 1
            return False
        self.items.append([t, kind, text, 1])
        return True

    def __len__(self):
        return len(self.items)

    def lines(self):
        """新的在上面：「15:30:12　✓ 訊息（×3）」。"""
        out = []
        for t, kind, text, n in reversed(self.items):
            out.append(f"{time.strftime('%H:%M:%S', time.localtime(t))}　{ICON.get(kind, '·')} {text}"
                       + (f"（×{n}）" if n > 1 else ""))
        return out


def tip_text(text):
    """滑鼠停在狀態列上顯示的字：這一則的全文 + 怎麼看之前的。"""
    text = str(text or "").strip()
    return (text + "\n\n" if text else "") + f"點一下：看最近 {KEEP} 則訊息"


class StatusLogDialog(tk.Toplevel):
    """最近的狀態列訊息（點狀態列打開）。"""

    def __init__(self, app, history):
        super().__init__(app.root)
        from .widgets import fit_window
        self.app, self.history = app, history
        self.title("最近的訊息")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(app.root)
        fit_window(self, T.px(620), T.px(380), T.px_min(380), T.px_min(260))
        self.minsize(T.px_min(380), T.px_min(260))
        bot = tk.Frame(self, bg=T.CARD)                      # 按鈕先放最下面（視窗矮時不會被擠掉）
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bot, text="關閉", style="Neutral.Ghost.TButton", command=self.destroy).pack(side="right")
        self.copy_btn = ttk.Button(bot, text="⧉ 複製全部", style="Neutral.Small.TButton", command=self.copy)
        self.copy_btn.pack(side="right", padx=(0, 6))
        self.head = tk.Label(self, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")
        self.head.pack(fill="x")
        tf = tk.Frame(self, bg=T.CARD)
        tf.pack(fill="both", expand=True, pady=(6, 0))
        sb = ttk.Scrollbar(tf, orient="vertical")
        sb.pack(side="right", fill="y")
        self.text = tk.Text(tf, height=8, wrap="word", bg=T.CARD, fg=T.TEXT, font=T.font(9), relief="flat",
                            highlightthickness=0, yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.configure(command=self.text.yview)
        self.text.tag_configure("error", foreground=T.ERROR)
        self.text.tag_configure("warn", foreground=T.WARNING)
        self.bind("<Escape>", lambda e: self.destroy())
        self.fill()

    def fill(self):
        lines = self.history.lines()
        self.head.configure(text=f"最近 {len(lines)} 則（新的在上面；最多記 {KEEP} 則，關掉軟體就清空）"
                            if lines else "還沒有訊息")
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for (t, kind, text, n), line in zip(reversed(self.history.items), lines):
            self.text.insert("end", line + "\n", (kind,) if kind in ("error", "warn") else ())
        self.text.configure(state="disabled")

    def copy(self):
        txt = "\n".join(self.history.lines())
        try:
            self.clipboard_clear()
            self.clipboard_append(txt)
        except tk.TclError:
            return False
        self.app.status(f"已複製 {len(self.history)} 則訊息", "ok")
        return True
