"""v0.52「↻ 重現…」之後：當時用的分析參數和現在的預設哪裡不一樣，列成一張表（只看、可以複製）。

不一樣的情形：數值改過（changed）、這個版本已經沒有的參數（removed）、新的參數當時沒有（added，用現在的預設）。
"""
from __future__ import annotations

import tkinter as tk

from . import theme as T
from .widgets import ScrollFrame, fit_label, fit_window

WHAT = {"changed": "改過", "removed": "這版沒有了", "added": "當時沒有（用預設）"}


def rows_for(analysis, used):
    """這個分析的參數定義 + result.json 裡的參數 → yeep_core.result.diff_params 的結果。"""
    from ..yeep_core import result as YR
    defaults = {q.key: q.to_text(q.default) for q in analysis.params}
    kinds = {q.key: q.kind for q in analysis.params}
    labels = {q.key: q.label for q in analysis.params}
    return YR.diff_params(used, defaults, kinds, labels)


def _v(v):
    if v is None:
        return "—"
    s = str(v).strip()
    return s if s else "（空白）"


def as_text(rows):
    lines = ["參數\t這次用的\t現在的預設\t差在哪裡"]
    lines += [f"{r['label']}\t{_v(r['used'])}\t{_v(r['default'])}\t{WHAT.get(r['what'], r['what'])}" for r in rows]
    return "\n".join(lines)


class ParamDiffDialog(tk.Toplevel):
    def __init__(self, app, key, analysis_name, when, rows):
        super().__init__(app.root)
        self._tip_scope = "ParamDiffDialog"
        self.app, self.rows = app, list(rows)
        self.title("重現：參數和現在的預設不一樣的地方")
        self.configure(bg=T.CARD)
        self.transient(app.root)
        from .dialog_head import DialogHead
        DialogHead(self, "⇄ 參數和現在的預設不一樣", key).pack(fill="x", padx=T.px(12), pady=(T.px(10), 0))
        from .form import button_row
        r_, _m, _t = button_row(self, self.destroy, tools=[("⧉ 複製差異", self.copy)], prefix=f"{key}.")
        r_.pack(side="bottom", fill="x", padx=12, pady=(4, 10))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        b = tk.Frame(sf.body, bg=T.CARD, padx=12, pady=10)
        b.pack(fill="both", expand=True)
        fit_label(tk.Label(b, text=f"{key}「{analysis_name}」（{when}）：有 {len(self.rows)} 個參數和現在的預設不一樣。"
                                   "重現用的是當時的參數（下面左邊那一欄）。",
                           bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w", justify="left"), 6).pack(fill="x")
        g = tk.Frame(b, bg=T.CARD)
        g.pack(fill="x", pady=(8, 0))
        for j, h in enumerate(("參數", "這次用的", "現在的預設", "差在哪裡")):
            tk.Label(g, text=h, bg=T.SUBTLE, fg=T.MUTED, font=T.font(9, "bold"), anchor="w", padx=6, pady=2).grid(
                row=0, column=j, sticky="ew")
        for i, r in enumerate(self.rows[:200], start=1):
            for j, txt in enumerate((r["label"], _v(r["used"]), _v(r["default"]), WHAT.get(r["what"], r["what"]))):
                lab = tk.Label(g, text=txt, bg=T.CARD, fg=T.WARNING if (j == 3 and r["what"] != "changed") else T.TEXT,
                               font=T.font(9), anchor="w", justify="left", padx=6, pady=1,
                               wraplength=T.px(220))
                lab.grid(row=i, column=j, sticky="ew")
        for j in range(4):
            g.grid_columnconfigure(j, weight=1)
        self.bind("<Escape>", lambda e: self.destroy())
        fit_window(self, T.px(560), T.px(360), minw=T.px(440), minh=T.px(220))   # v0.71：縮到最小時四欄標題還放得下

    def copy(self):
        t = as_text(self.rows)
        try:
            self.clipboard_clear()
            self.clipboard_append(t)
        except tk.TclError:
            pass
        self.app.status(f"{len(self.rows)} 個參數的差異複製好了（可以貼到 Excel / 筆記）", "ok")
        return t
