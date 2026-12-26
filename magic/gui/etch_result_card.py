"""蝕刻結果卡（v0.63）：新增蝕刻紀錄的下面、∑ 計算過程視窗的最上面都用這一張。

三格大字：蝕刻率（蝕穿 → 下限、橘色）｜有沒有蝕穿（還剩多少 / 吃穿後又吃了多深、大約第幾秒穿）｜SiO2・選擇比。
文字由 etching.model.summary_tiles 決定（pytest 測得到）；欄寬變窄時自動換行，不會被切掉。
"""
from __future__ import annotations

import tkinter as tk

from . import skin as SK
from . import theme as T
from .widgets import fit_label


class ResultCard(tk.Frame):
    def __init__(self, parent, accent_text=None, bg=None):
        super().__init__(parent, bg=bg or T.CARD)
        self.accent = accent_text or T.TEXT
        self.tiles = {}
        for i, (k, title) in enumerate((("rate", "蝕刻率"), ("through", "有沒有蝕穿"), ("sel", "SiO2・選擇比"))):
            f = SK.RoundCard(self, bg=T.SUBTLE, highlightbackground=T.SUBTLE, r=10)
            pad = T.px(12)
            f.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0))
            self.grid_columnconfigure(i, weight=2 if i == 0 else 1, uniform="tile")
            tl = tk.Label(f, text=title, bg=T.SUBTLE, fg=T.MUTED, font=T.font(8, "bold"), anchor="w")
            tl.pack(anchor="w", padx=pad, pady=(T.px(7), 0))
            v = tk.Label(f, text="—", bg=T.SUBTLE, fg=self.accent if k == "rate" else T.TEXT,
                         font=T.font(15 if k == "rate" else 12, "bold"), anchor="w", justify="left")
            v.pack(anchor="w", fill="x", padx=pad)
            sub = tk.Label(f, text="", bg=T.SUBTLE, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")
            sub.pack(anchor="w", fill="x", padx=pad, pady=(0, T.px(7)))
            fit_label(v, 4)
            fit_label(sub, 4)
            self.tiles[k] = (f, tl, v, sub)

    def color(self, tone):
        return {"accent": self.accent, "warn": T.WARNING, "ok": T.SUCCESS, "muted": T.MUTED}.get(tone, T.TEXT)

    def show(self, res, material):
        from ..etching.model import summary_tiles
        for key, title, value, sub, tone in summary_tiles(res, material):
            _f, tl, v, s = self.tiles[key]
            tl.configure(text=title)
            v.configure(text=value, fg=self.color(tone))
            s.configure(text=sub)

    def blank(self):
        for k, (_f, _tl, v, s) in self.tiles.items():
            v.configure(text="還不能算" if k == "rate" else "—", fg=T.MUTED)
            s.configure(text="")

    def text(self):
        """整張卡的文字（複製、自我測試用）。"""
        out = []
        for _k, (_f, tl, v, s) in self.tiles.items():
            out.append(f"{tl.cget('text')}：{v.cget('text')}" + (f"（{s.cget('text')}）" if s.cget("text") else ""))
        return "\n".join(out)
