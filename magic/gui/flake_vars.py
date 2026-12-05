"""Flake 頁「ƒ 變數…」（v0.42）：設計的變數表。

W = 2、gap = W/2、L = 10*W …：數字欄位（打座標加形狀、參數卡片、下一點）都可以打公式用這些變數；
按「✓ 套用」後，用參數做的形狀（圓、Hall bar、TLM…）照新的值全部重新產生（可以 Ctrl+Z 復原）。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..layout import params as PR
from . import theme as T
from .widgets import WrapRow, fit_label, fit_window

KEY = "Flake"


class VarDialog(tk.Toplevel):
    def __init__(self, page):
        super().__init__(page.app.root)
        self.pg = page
        self.title("變數")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(460), T.px(440), T.px_min(340), T.px_min(320))
        self.minsize(T.px_min(340), T.px_min(320))
        a = T.accent(KEY)
        self.table = dict(page.d.get("vars") or {})
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        self.ok_btn = br.add(ttk.Button(br, text="✓ 套用（重新產生）", style=f"{KEY}.Accent.TButton", command=self.apply))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy))
        tk.Label(self, text="ƒ 變數", bg=T.CARD, fg=a["text"], font=T.font(11, "bold"), anchor="w").pack(fill="x")
        fit_label(tk.Label(self, text="名稱 = 公式（可以用其他變數、+ - * / ** ( )、sqrt sin cos min max…；角度用度）。"
                                      "欄位打 W*2、gap+0.5 就會用這裡的值；按「✓ 套用」用參數做的形狀全部跟著改。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x", pady=(2, 6))
        ed = WrapRow(self, bg=T.CARD, padx=4)
        ed.pack(side="bottom", fill="x", pady=(6, 0))
        self.v_name, self.v_expr = tk.StringVar(), tk.StringVar()
        ed.add(tk.Label(ed, text="名稱", bg=T.CARD))
        self.name_e = ed.add(ttk.Entry(ed, textvariable=self.v_name, width=8))
        ed.add(tk.Label(ed, text="=", bg=T.CARD))
        self.expr_e = ed.add(ttk.Entry(ed, textvariable=self.v_expr, width=14))
        ed.add(ttk.Button(ed, text="儲存這個變數", style=f"{KEY}.Ghost.TButton", command=self.save_var))
        ed.add(ttk.Button(ed, text="刪除", style=f"{KEY}.Danger.TButton", command=self.delete_var))
        self.expr_e.bind("<Return>", lambda e: self.save_var())
        self.msg = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6)
        self.msg.pack(side="bottom", fill="x")
        tf = tk.Frame(self, bg=T.CARD)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=("name", "expr", "val", "used"), show="headings", height=6,
                                 style=f"{KEY}.Treeview", selectmode="browse")
        for c, t_, w in (("name", "名稱", 70), ("expr", "公式", 130), ("val", "值", 80), ("used", "用到的形狀", 80)):
            self.tree.heading(c, text=t_)
            self.tree.column(c, width=T.px(w), anchor="w", stretch=c == "expr")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._pick())
        self.bind("<Escape>", lambda e: self.destroy())
        self.fill()

    def usage(self):
        """每個變數被幾個形狀（參數化元件算一組）用到。"""
        cnt, seen = {}, set()
        for g in self.pg.d.get("free", []):
            pm = g.get("param") or {}
            key = pm.get("pid") or g["id"]
            if not pm or key in seen:
                continue
            seen.add(key)
            for n in {n for x in (pm.get("v") or {}).values() for n in PR.names_in(x)}:
                cnt[n] = cnt.get(n, 0) + 1
        return cnt

    def fill(self):
        vals, errs = PR.resolve(self.table)
        use = self.usage()
        self.tree.delete(*self.tree.get_children())
        for k, ex in self.table.items():
            v = f"{vals[k]:g}" if k in vals else "✗ " + errs.get(k, "")
            self.tree.insert("", "end", iid=k, values=(k, ex, v, use.get(k, 0) or ""))
        changed = self.table != dict(self.pg.d.get("vars") or {})
        bad = [k for k in self.table if k in errs]
        self.msg.configure(text=("有變數算不出來：" + "、".join(bad) if bad else
                                 "改好了還沒套用（按「✓ 套用」）" if changed else f"{len(self.table)} 個變數"),
                           fg=T.WARNING if bad or changed else T.MUTED)
        return vals, errs

    def _pick(self):
        sel = self.tree.selection()
        if sel:
            self.v_name.set(sel[0])
            self.v_expr.set(self.table.get(sel[0], ""))

    def save_var(self, name=None, expr=None):
        name = str(self.v_name.get() if name is None else name).strip()
        expr = str(self.v_expr.get() if expr is None else expr).strip()
        if not PR.valid_name(name):
            self.msg.configure(text="名稱要用英文字母、中文或 _ 開頭（不能和 sqrt、pi 這些一樣）", fg=T.WARNING)
            return False
        if not expr:
            self.msg.configure(text="公式不能空白", fg=T.WARNING)
            return False
        sel = self.tree.selection()
        if sel and sel[0] != name and sel[0] in self.table and name not in self.table:
            self.table = {(name if k == sel[0] else k): v for k, v in self.table.items()}      # 改名：位置不變
        self.table[name] = expr
        _vals, errs = self.fill()
        if self.tree.exists(name):
            self.tree.selection_set(name)
        return name not in errs

    def delete_var(self):
        sel = self.tree.selection()
        if sel and sel[0] in self.table:
            self.table.pop(sel[0])
            self.fill()

    def apply(self):
        _vals, errs = PR.resolve(self.table)
        if errs:
            self.msg.configure(text="先把算不出來的變數改好：" + "、".join(errs), fg=T.ERROR)
            return None
        n = self.pg.set_vars(self.table)
        self.fill()
        self.pg.app.status(f"變數套用了：{n} 組用參數做的形狀重新產生（Ctrl+Z 復原）", "ok")
        return n


def open_vars(pg):
    d = getattr(pg, "_var_dlg", None)
    if d is not None and d.winfo_exists():
        d.lift()
        return d
    pg._var_dlg = VarDialog(pg)
    return pg._var_dlg
