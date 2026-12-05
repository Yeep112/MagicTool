"""Flake 畫布上面的工具列：分頁式（像 Office / KLayout 的 Ribbon）。v0.41

    ◧ ↖ ✥ ↶ ↷ ｜ 檢視  畫圖  編輯  量測  匯出                         ⌘
    ───────────────────────────────────────────────────────────
    （選的那一頁的按鈕：一次只顯示一組，畫布比較大、找功能也比較快）

每一頁是一個 WrapRow（窄的時候自動換行 / 只顯示圖示）。按鈕在別的分頁時，導覽、說明卡片要指它會自動切過去
（tips.reveal 看到 _ribbon_show 就切）。開始畫矩形、量距離…（快捷鍵也是）會自動切到那一頁。記住上次在哪一頁。
"""
from __future__ import annotations

import tkinter as tk

from . import theme as T
from .widgets import WrapRow

TABS = (("view", "檢視", "看全部、看樣品、上一個 / 下一個視角、書籤；照片 / 範本 / flake / 電極 / 填色 顯示或隱藏"),
        ("draw", "畫圖", "矩形、多邊形、路徑、文字、打座標加形狀、區塊；新增到哪一層、格點、路徑寬"),
        ("edit", "編輯", "拖邊 / 點、移到座標、旋轉、複製成陣列、整層 Boolean、復原步驟"),
        ("measure", "量測", "量距離（直線 / 角度 / 折線 / 量間距）、清掉尺規"),
        ("export", "匯出", "設計規則檢查、到第 5 步匯出 DXF / GDS、用 KLayout 看"))
# 開始哪一種模式 → 切到哪一頁
MODE_TAB = {"rect": "draw", "poly": "draw", "path": "draw", "textpos": "draw", "measure": "measure",
            "partial": "edit"}


class Ribbon(tk.Frame):
    def __init__(self, parent, accent, on_change=None, initial="view"):
        super().__init__(parent, bg=T.SUBTLE)
        self.accent = accent
        self.on_change = on_change
        self.top = WrapRow(self, bg=T.SUBTLE, padx=3)          # 常用（一直都在）＋ 分頁名稱
        self.top.pack(fill="x")
        self.strip = tk.Frame(self.top, bg=T.SUBTLE)
        self.tabs = {}
        self.pages = {}
        self.body = tk.Frame(self, bg=T.SUBTLE)
        self.body.pack(fill="x", pady=(3, 0))
        for key, title, tip in TABS:
            cell = tk.Frame(self.strip, bg=T.SUBTLE, cursor="hand2")
            lab = tk.Label(cell, text=title, bg=T.SUBTLE, fg=T.MUTED, font=T.font(10, "bold"), padx=8, pady=1,
                           cursor="hand2")
            lab.pack()
            bar = tk.Frame(cell, bg=T.SUBTLE, height=2)
            bar.pack(fill="x")
            cell.pack(side="left")
            lab._tip_text = tip
            for w in (cell, lab):
                w.bind("<Button-1>", lambda e, k=key: self.select(k))
            lab.bind("<Enter>", lambda e, k=key: self._hover(k, True), add="+")
            lab.bind("<Leave>", lambda e, k=key: self._hover(k, False), add="+")
            self.tabs[key] = (cell, lab, bar)
            pg = WrapRow(self.body, bg=T.SUBTLE, padx=3)
            pg._ribbon_show = (lambda k=key: self.select(k))      # tips.reveal：要指的按鈕在這一頁 → 切過來
            self.pages[key] = pg
        self.active = None
        self._initial = initial if initial in self.pages else "view"

    def finish(self):
        """常用按鈕都 add 到 self.top 之後再呼叫：把分頁名稱接在後面、顯示上次的那一頁。"""
        self.top.add(self.strip)
        self.select(self._initial, notify=False)

    def page(self, key):
        return self.pages[key]

    def _hover(self, key, on):
        if key == self.active:
            return
        try:
            self.tabs[key][1].configure(fg=T.TEXT if on else T.MUTED)
        except tk.TclError:
            pass

    def select(self, key, notify=True):
        if key not in self.pages:
            return False
        if key == self.active:
            return True
        old = self.active
        self.active = key
        for k, (cell, lab, bar) in self.tabs.items():
            on = k == key
            lab.configure(fg=self.accent if on else T.MUTED)
            bar.configure(bg=self.accent if on else T.SUBTLE)
        if old is not None:
            self.pages[old].pack_forget()
        self.pages[key].pack(fill="x")
        if notify and self.on_change:
            self.on_change(key)
        return True

    def show_for_mode(self, mode):
        k = MODE_TAB.get(mode)
        if k:
            self.select(k)
