"""AFM、Flake 定位、樣品頁的結論那一塊（v0.107.0）：和量測頁同一個 AnswerBand，只有 ☆ 簡單模式才建、才顯示。

頁面繼承 PlainBand，寫三個方法：
  _band_place()  → (放在哪個框裡, pack 的參數)
  _band_text()   → dict(answer, about, warn=0, note="", more="")；沒有東西可說 → None
  _band_click()  → 點那一塊要做什麼
內容變了就叫 self.say()（完整模式下什麼都不做，不花時間）。
"""
from __future__ import annotations

import tkinter as tk


class PlainBand:
    simple = False
    band = None

    def apply_ui_mode(self, simple):
        self.simple = bool(simple)
        self.say()

    def say(self):
        if not self.simple and self.band is None:
            return None
        try:
            d = self._band_text() if self.simple else None
        except Exception:                                      # noqa: BLE001 - 說明而已：說不出來就不說，不能影響這一頁
            d = None
        try:
            if d and (d.get("answer") or d.get("about")):
                if self.band is None:
                    from .answer_band import AnswerBand
                    host, self._band_pack = self._band_place()
                    self.band = AnswerBand(host, self.KEY, self._band_click)
                self.band.set(d.get("answer", ""), d.get("about", ""), d.get("warn", 0), more=d.get("more", ""), note=d.get("note"),
                              tip=d.get("tip", ""))
                if not self.band.winfo_manager():
                    self.band.pack(**self._band_pack)
            elif self.band is not None and self.band.winfo_manager():
                self.band.pack_forget()
            self._band_after(bool(d))
        except tk.TclError:
            pass
        return d

    def _band_after(self, on):
        """那一塊顯示 / 收起來之後要跟著變的（例如 AFM：數字那張卡片收起來）。"""
