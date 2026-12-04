"""Flake 描 flake：「要避開的東西」分級（必須避開 / 盡量避開 / 不用避開），門檻可以改、每一片可以手動指定。

分級的規則在 layout/obstacles.py（不碰 Tk）；這裡是面板、快取、畫布的顏色。門檻存在設計檔（d["avoid"]）。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import obstacles as OB
from . import theme as T
from .widgets import WrapRow, fit_label

KEY = "Flake"
ROWS = (("min_area", "太小，不用避開", "<", "µm²", 0.5),
        ("max_dist", "太遠，不用避開", ">", "µm", 10.0),
        ("near_dist", "必須避開（近）", "≤", "µm", 5.0),
        ("big_area", "很大，必須避開", "≥", "µm²", 10.0))


class AvoidPanel:
    def __init__(self, page):
        self.page = page
        self._cache = None
        self.vars = {}
        self.show_var = tk.BooleanVar(value=bool(page.st.get("show_ignored", True)))

    # ------------------------------------------------------------------ 資料
    def params(self):
        d = self.page.d
        p = d.get("avoid")
        if not isinstance(p, dict):
            p = d["avoid"] = dict(OB.DEFAULTS)
        for k, v in OB.DEFAULTS.items():
            p.setdefault(k, v)
        return p

    def invalidate(self):
        self._cache = None

    def grades(self):
        if self._cache is None:
            tgt = self.page.target_flake()
            self._cache = OB.grade_all(self.page.d["flakes"], None if tgt is None else np.asarray(tgt["pts"], float),
                                       self.params())
        return self._cache

    def level(self, f):
        g = self.grades()[0].get(f.get("id"))
        return g["level"] if g else "must"

    def info(self, f):
        return self.grades()[0].get(f.get("id"))

    def split(self):
        """建議路線用：(必須避開, 盡量避開) 的多邊形。"""
        tgt = self.page.target_flake()
        return OB.split(self.page.d["flakes"], None if tgt is None else np.asarray(tgt["pts"], float), self.params())

    def style(self, f):
        """畫布：(顏色, 線寬, 虛線, 要不要畫)。"""
        lv = self.level(f)
        if lv == "ignore":
            return OB.COLORS["ignore"], 1, (1, 3), bool(self.show_var.get())
        if lv == "soft":
            return OB.COLORS["soft"], 2, (4, 3), True
        return OB.COLORS["must"], 2, (4, 3), True

    # ------------------------------------------------------------------ 面板
    def build(self, f):
        pg = self.page
        tk.Label(f, text="要避開的東西：分級", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold"), anchor="w").pack(fill="x", pady=(6, 1))
        p = self.params()
        g = tk.Frame(f, bg=T.CARD)
        g.pack(fill="x")
        g.columnconfigure(0, weight=1)
        self.spins = {}
        for r, (k, label, op, unit, step) in enumerate(ROWS):
            tk.Label(g, text=label, bg=T.CARD, fg=OB.COLORS["ignore" if "不用" in label else "must"],
                     font=T.font(9), anchor="w").grid(row=r, column=0, sticky="w")
            tk.Label(g, text=op, bg=T.CARD, fg=T.TEXT, font=T.font(9)).grid(row=r, column=1, padx=(4, 2))
            v = tk.StringVar(value=f"{float(p[k]):g}")
            sp = ttk.Spinbox(g, textvariable=v, from_=0, to=100000, increment=step, width=6,
                             command=lambda k=k: self.set_param(k))
            sp.grid(row=r, column=2, pady=1)
            sp.bind("<Return>", lambda e, k=k: self.set_param(k))
            sp.bind("<FocusOut>", lambda e, k=k: self.set_param(k))
            tk.Label(g, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", width=4).grid(row=r, column=3, sticky="w",
                                                                                                    padx=(2, 0))
            self.vars[k] = v
            self.spins[k] = sp
        self.sum_lab = fit_label(tk.Label(f, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left",
                                          wraplength=T.px(250)), 14)
        self.sum_lab.pack(fill="x", pady=(3, 0))
        r = WrapRow(f, bg=T.CARD, padx=4)
        r.pack(fill="x", pady=(2, 0))
        self.show_chk = r.add(ttk.Checkbutton(r, text="畫布上也畫不用避開的", variable=self.show_var,
                                              style=f"{KEY}.TCheckbutton", command=self._show_changed))
        self.del_btn = r.add(ttk.Button(r, text="🗑 刪掉不用避開的", style=f"{KEY}.Small.TButton", command=self.delete_ignored))
        pg._hint(f, "距離 = 到目標 flake 的邊。紅 = 必須避開（建議路線保持安全距離）、橘 = 盡量避開（盡量不壓到）、"
                    "灰點線 = 不用避開（太小或太遠，路線不管它，走得比較直）。選一片可以在右邊手動改。")
        self.refresh()

    def _show_changed(self):
        self.page.st["show_ignored"] = bool(self.show_var.get())
        self.page.app.save_state_soon()
        self.page.canvas.redraw_soon()

    def set_param(self, k, value=None):
        p = self.params()
        txt = str(value if value is not None else self.vars[k].get()).strip()
        try:
            v = max(0.0, float(txt))
        except ValueError:
            self.vars[k].set(f"{float(p[k]):g}")
            self.page.app.status("門檻要是數字", "warn")
            return False
        if abs(v - float(p[k])) < 1e-12:
            return False
        p[k] = v
        self.vars[k].set(f"{v:g}")
        self.invalidate()
        self.page._fill_flakes()
        self.page.changed()
        self.refresh()
        return True

    def refresh(self):
        lab = getattr(self, "sum_lab", None)
        if lab is None:
            return
        grades, count = self.grades()
        n = sum(count.values())
        if not n:
            lab.configure(text="還沒有外面的 flake（按上面的「🔍 全部照片一起找」）", fg=T.MUTED)
            self.del_btn.state(["disabled"])
            return
        tgt = self.page.target_flake()
        txt = OB.summary(count) + "\n建議路線只繞開前兩種"
        if tgt is None:
            txt += "\n還沒標目標 flake：距離沒辦法算"
        lab.configure(text=txt, fg=T.TEXT)
        self.del_btn.state(["!disabled"] if count.get("ignore") else ["disabled"])
        for k, v in self.vars.items():
            v.set(f"{float(self.params()[k]):g}")

    def delete_ignored(self):
        grades, count = self.grades()
        ids = {i for i, g in grades.items() if g["level"] == "ignore"}
        if not ids:
            return 0
        pg = self.page
        pg.snapshot()
        pg.d["flakes"] = [f for f in pg.d["flakes"] if f.get("id") not in ids]
        if pg.sel and pg.sel[0] == "flake" and pg.sel[1] in ids:
            pg.sel = None
        self.invalidate()
        pg._fill_flakes()
        pg.fill_props()
        pg.changed()
        pg.app.status(f"刪掉 {len(ids)} 個不用避開的（太小或太遠）；Ctrl+Z 復原", "ok")
        return len(ids)

    def set_manual(self, f, choice):
        """choice：auto / must / soft / ignore。"""
        cur = f.get("avoid") if f.get("avoid") in OB.LEVELS else "auto"
        if choice == cur:
            return False
        self.page.snapshot()
        if choice == "auto":
            f.pop("avoid", None)
        else:
            f["avoid"] = choice
        self.invalidate()
        self.page._fill_flakes()
        self.page.changed()
        return True
