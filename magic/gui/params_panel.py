"""參數面板：依分析的 P 清單自動產生輸入欄位（數字、勾選、下拉、欄位選擇、範圍）。

‧ 常用的放上面；P(adv=True) 的收在「進階設定」（平常收起來，改過幾項會寫在標題上）。
‧ 每次改參數都記下來：Ctrl+Z 復原、Ctrl+Y 重做（連續打字算一次）。
"""
from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from . import theme as T


from .tips import Tooltip  # noqa: E402,F401（舊的地方 from .params_panel import Tooltip 還能用）

MIN_SPLIT = 5          # 參數少於這個數就不分「進階」（全部直接列出來）
COALESCE_S = 1.0       # 同一格在這麼短的時間內連續改（打字）→ 復原時一次退回


def _wheel_not_value(e):
    """下拉選單上轉滾輪：不要改到選項，改成捲外面的面板（滑鼠底下的那一塊）。"""
    from .widgets import wheel_dispatch
    wheel_dispatch(e)
    return "break"


class ParamPanel(tk.Frame):
    def __init__(self, parent, analysis, prefix, on_change, saved=None, adv_open=False, on_adv=None):
        super().__init__(parent, bg=T.CARD)
        self.analysis = analysis
        self.on_change = on_change
        self.on_adv = on_adv
        self.vars, self.widgets, self.defs, self.labels = {}, {}, {}, {}
        self._loading = True
        self.columnconfigure(1, weight=1)
        saved = saved or {}
        qs = list(analysis.params)
        adv = [q for q in qs if getattr(q, "adv", False)]
        split = len(qs) >= MIN_SPLIT and len(adv) >= 2 and len(adv) < len(qs)
        self.adv_keys = [q.key for q in adv] if split else []
        common = [q for q in qs if q.key not in self.adv_keys]
        r = 0
        for q in common:
            self._row(q, r, prefix, saved)
            r += 1
        self.adv_btn = None
        if self.adv_keys:
            self.adv_btn = ttk.Button(self, text="", style=f"{prefix}Small.TButton", command=self.toggle_adv)
            self.adv_btn._tip_text = "比較少改的參數（單位、平滑、擬合範圍…）；改過的項目數會寫在這裡"
            self.adv_btn.grid(row=r, column=0, columnspan=2, sticky="w", pady=(6, 2))
            self._adv_row = r
            # v0.64：「▸ 進階設定」那一整列都可以點（按鈕右邊的空白處也算），不多加元件（切頁的速度不變）
            self.bind("<Button-1>", self._adv_row_click, add="+")
            self.bind("<Motion>", self._adv_row_motion, add="+")
            r += 1
            for q in adv:
                self._row(q, r, prefix, saved)
                r += 1
        self._loading = False
        self._undo, self._redo = [], []
        self._snap = self._snapshot()
        self._last_key, self._last_t = None, 0.0
        self.adv_open = bool(adv_open)
        self._show_adv()

    def _row(self, q, r, prefix, saved):
        self.defs[q.key] = q
        raw = saved.get(q.key, q.to_text(q.default))
        if q.kind == "bool":
            # v0.63：開 / 關的參數只用一個勾選框（名稱寫在勾選框上），不另外放一個標籤：少一個元件，切頁比較快
            var = tk.BooleanVar(value=bool(raw) if not isinstance(raw, str) else raw.lower() in ("1", "true"))
            w = ttk.Checkbutton(self, text=q.label + (" ⓘ" if q.tip else ""), variable=var,
                                style=f"{prefix}TCheckbutton")
            w.grid(row=r, column=0, columnspan=2, sticky="w", pady=3)
            if q.tip:
                Tooltip(w, q.tip)
            var.trace_add("write", lambda *a, k=q.key: self._changed(k))
            self.vars[q.key] = var
            self.widgets[q.key] = w
            self.labels[q.key] = w
            return
        lab = tk.Label(self, text=q.label, bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w")
        lab.grid(row=r, column=0, sticky="w", padx=(0, 8), pady=3)
        if q.tip:
            lab.configure(text=q.label + " ⓘ")
            Tooltip(lab, q.tip)
        if q.kind == "choice":
            var = tk.StringVar(value=raw if raw in q.choices else q.to_text(q.default))
            w = ttk.Combobox(self, textvariable=var, values=q.choices, state="readonly", width=22)
            w.bind("<MouseWheel>", _wheel_not_value)           # 捲動參數面板時不要誤改選項（改成捲面板）
        elif q.kind == "column":
            var = tk.StringVar(value=raw)
            w = ttk.Combobox(self, textvariable=var, values=[], width=22)
            w.bind("<MouseWheel>", _wheel_not_value)
        else:
            var = tk.StringVar(value=str(raw))
            w = ttk.Entry(self, textvariable=var, width=24)
        w.grid(row=r, column=1, sticky="ew", pady=3)
        if q.tip:
            Tooltip(w, q.tip)
        var.trace_add("write", lambda *a, k=q.key: self._changed(k))
        self.vars[q.key] = var
        self.widgets[q.key] = w
        self.labels[q.key] = lab

    # ---------------------------------------------------------------- 進階設定
    def _n_changed_adv(self):
        ch = self.changed_texts()
        return sum(1 for k in self.adv_keys if k in ch)

    def _show_adv(self):
        if not self.adv_keys:
            return
        for k in self.adv_keys:
            for w in {self.labels[k], self.widgets[k]}:              # 開 / 關的參數：標籤就是勾選框本身
                if self.adv_open:
                    w.grid()
                else:
                    w.grid_remove()
        n, ch = len(self.adv_keys), self._n_changed_adv()
        extra = f"，{ch} 項改過" if ch else ""
        self.adv_btn.configure(text=("▾ 進階設定" if self.adv_open else "▸ 進階設定") + f"（{n} 項{extra}）")

    def _on_adv_row(self, e):
        try:
            return self.grid_location(e.x, e.y)[1] == self._adv_row
        except (tk.TclError, AttributeError):
            return False

    def _adv_row_click(self, e):
        if self.adv_btn is not None and self._on_adv_row(e):
            self.toggle_adv()
            return "break"
        return None

    def _adv_row_motion(self, e):
        cur = "hand2" if self.adv_btn is not None and self._on_adv_row(e) else ""
        try:
            if str(self.cget("cursor")) != cur:
                self.configure(cursor=cur)
        except tk.TclError:
            pass

    def toggle_adv(self, show=None):
        self.adv_open = (not self.adv_open) if show is None else bool(show)
        self._show_adv()
        if self.on_adv:
            self.on_adv(self.adv_open)

    def reveal(self, key):
        """要看的參數在收起來的進階設定裡 → 展開。"""
        if key in self.adv_keys and not self.adv_open:
            self.toggle_adv(True)

    # ---------------------------------------------------------------- 復原
    def _snapshot(self):
        return {k: self.vars[k].get() for k in self.defs}

    def _push(self, key=None):
        now = time.monotonic()
        can = getattr(self, "can_coalesce", None)      # 中間做過別的事（例如改了圖）就不能併成同一次
        if key is not None and key == self._last_key and now - self._last_t < COALESCE_S and self._undo \
                and (can is None or can()):
            self._last_t = now                     # 連續打字：算同一次
            return
        self._undo.append(self._snap)
        del self._undo[:-100]
        self._redo.clear()
        self._last_key, self._last_t = key, now
        cb = getattr(self, "on_push", None)          # 頁面記下「改參數」的順序（和改圖的復原排在一起）
        if cb is not None:
            cb()

    def _apply(self, snap):
        self._loading = True
        try:
            for k, v in snap.items():
                if k in self.vars:
                    self.vars[k].set(v)
                    self._validate(k)
        finally:
            self._loading = False
        self._snap = dict(snap)
        self._last_key = None
        self._show_adv()
        self.on_change(None, all(self._validate(k) for k in self.defs))

    def _diff(self, a, b):
        return [self.defs[k].label for k in self.defs if str(a.get(k)) != str(b.get(k))]

    def undo(self):
        """退回上一次的參數。回傳改回來的欄位名稱（沒有可以復原的 → None）。"""
        if not self._undo:
            return None
        cur = self._snapshot()
        snap = self._undo.pop()
        self._redo.append(cur)
        self._apply(snap)
        return self._diff(cur, snap)

    def redo(self):
        if not self._redo:
            return None
        cur = self._snapshot()
        snap = self._redo.pop()
        self._undo.append(cur)
        self._apply(snap)
        return self._diff(cur, snap)

    def set_texts(self, texts):
        """一次放進好幾個參數（套用範本）；可以復原。"""
        snap = self._snapshot()
        new = dict(snap)
        for k, v in (texts or {}).items():
            if k in self.defs:
                new[k] = bool(v) if self.defs[k].kind == "bool" and not isinstance(v, str) else v
        if new == snap:
            return False
        self._push()
        self._apply(new)
        return True

    # ---------------------------------------------------------------- 原本的
    def _changed(self, key):
        if self._loading:
            return
        self._push(key)
        self._snap = self._snapshot()
        ok = self._validate(key)
        if not ok and key in self.adv_keys:
            self.reveal(key)                       # 格式錯的在收起來的地方：展開讓人看到紅框
        if key in self.adv_keys:
            self._show_adv()
        self.on_change(key, ok)

    def _validate(self, key):
        q = self.defs[key]
        w = self.widgets[key]
        if q.kind in ("bool", "choice", "column", "text"):
            return True
        try:
            q.parse(self.vars[key].get())
            w.configure(style="TEntry")
            return True
        except ValueError:
            w.configure(style="Bad.TEntry")
            return False

    def set_columns(self, columns):
        """把所選檔案的欄位名稱放進「欄位」下拉選單。"""
        for key, q in self.defs.items():
            if q.kind == "column":
                self.widgets[key].configure(values=list(columns))

    def values(self):
        """回傳轉好的參數；有錯時丟出 ValueError（訊息會說哪一格）。"""
        out = {}
        for key, q in self.defs.items():
            try:
                out[key] = q.parse(self.vars[key].get())
            except ValueError:
                self.reveal(key)
                raise
        return out

    def texts(self):
        out = {}
        for key, q in self.defs.items():
            v = self.vars[key].get()
            if q.kind == "bool":
                v = bool(v)
            out[key] = v
        return out

    def changed_texts(self):
        """和預設不同的欄位（存進 gui_state，下次開啟還原）。"""
        out = {}
        for key, q in self.defs.items():
            v = self.vars[key].get()
            d = q.to_text(q.default)
            if (bool(v) != bool(d)) if q.kind == "bool" else (str(v) != str(d)):
                out[key] = bool(v) if q.kind == "bool" else v
        return out

    def reset(self):
        snap = self._snapshot()
        new = {}
        for key, q in self.defs.items():
            v = q.to_text(q.default)
            new[key] = bool(v) if q.kind == "bool" else v
        if new != snap:
            self._push()
        self._loading = True
        for key, q in self.defs.items():
            self.vars[key].set(new[key])
            if q.kind not in ("bool", "choice", "column", "text"):
                self.widgets[key].configure(style="TEntry")
        self._loading = False
        self._snap = self._snapshot()
        self._show_adv()
        self.on_change(None, True)
