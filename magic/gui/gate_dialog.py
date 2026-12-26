"""v0.72.0：樣品的「閘極與幾何」小視窗（底閘、頂閘、通道 W×L、樣品座）。

改數字時下面即時算電容和每伏特的載子濃度；按「存」才寫回紀錄檔（on_save(g)）。
內容放在 ScrollFrame 裡（視窗縮小也捲得到）。只用 Tk。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..fab import gate as G
from . import theme as T
from .samples_edit import _Dialog
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Samples"
MATERIALS = list(G.EPS)
HOLDER_TEXT = {"": "還沒選", "parallel": "平行板（y 垂直樣品）", "vertical": "垂直板（z 垂直樣品）"}


def _txt(v):
    if v is None:
        return ""
    return f"{v:g}" if isinstance(v, (int, float)) else str(v)


class GateDialog(_Dialog):
    def __init__(self, master, label, g, on_save):
        super().__init__(master)
        self._tip_scope = "GateDialog"
        self.g, self.on_save = g, on_save
        self.title(f"樣品 {label}：閘極與幾何")
        self.configure(bg=T.CARD)
        self.transient(master)
        from .dialog_head import DialogHead
        from .form import button_row
        DialogHead(self, "閘極與幾何", KEY, sub=f"樣品 {label}", icon="layers").pack(fill="x", padx=T.px(12), pady=(T.px(10), 0))
        row, _m, _t = button_row(self, self.destroy, ("✓ 存", self.save), prefix=f"{KEY}.", close_text="取消")
        row.pack(side="bottom", fill="x", padx=12, pady=(4, 10))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        b = tk.Frame(sf.body, bg=T.CARD, padx=12, pady=10)
        b.pack(fill="both", expand=True)
        fit_label(tk.Label(b, text="厚度單位 nm、通道單位 µm。頂閘厚度空白 = 用 AFM 量的頂層 hBN（沒量過就用轉移寫的厚度）。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x")
        self.v = {}
        for side, name in (("bg", "底閘"), ("tg", "頂閘")):
            s = g[side]
            on = tk.BooleanVar(value=bool(s.get("on")))
            mat = tk.StringVar(value=s.get("material") or "")
            t = tk.StringVar(value=_txt(s.get("t_nm")))
            eps = tk.StringVar(value=_txt(s.get("eps")))
            self.v[side] = {"on": on, "material": mat, "t_nm": t, "eps": eps}
            line = tk.Frame(b, bg=T.CARD)
            line.pack(fill="x", pady=(8, 0))
            ttk.Checkbutton(line, text=name, variable=on, command=self.update_calc).pack(side="left")
            cb = ttk.Combobox(line, textvariable=mat, values=MATERIALS, width=7)
            cb.pack(side="left", padx=(6, 0))
            cb.bind("<<ComboboxSelected>>", lambda e, sd=side: self._mat_picked(sd))
            ttk.Entry(line, textvariable=t, width=6).pack(side="left", padx=(6, 0))
            tk.Label(line, text="nm　ε", bg=T.CARD, fg=T.MUTED, font=T.font(9)).pack(side="left", padx=(3, 0))
            ttk.Entry(line, textvariable=eps, width=5).pack(side="left", padx=(3, 0))
            lab = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left"), 6)
            lab.pack(fill="x", padx=(22, 0))
            self.v[side]["out"] = lab
            for var in (t, eps):
                var.trace_add("write", lambda *a: self.update_calc())
        geo = tk.Frame(b, bg=T.CARD)
        geo.pack(fill="x", pady=(12, 0))
        self.w = tk.StringVar(value=_txt(g.get("w_um")))
        self.l = tk.StringVar(value=_txt(g.get("l_um")))
        tk.Label(geo, text="通道　寬 W", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left")
        ttk.Entry(geo, textvariable=self.w, width=6).pack(side="left", padx=(4, 0))
        tk.Label(geo, text="µm　長 L", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left", padx=(4, 0))
        ttk.Entry(geo, textvariable=self.l, width=6).pack(side="left", padx=(4, 0))
        tk.Label(geo, text="µm", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left", padx=(4, 0))
        for var in (self.w, self.l):
            var.trace_add("write", lambda *a: self.update_calc())
        hold = WrapRow(b, bg=T.CARD, padx=8)
        hold.pack(fill="x", pady=(10, 0))
        hold.add(tk.Label(hold, text="樣品座", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        self.holder = tk.StringVar(value=g.get("holder") or "")
        for k in ("parallel", "vertical", ""):
            hold.add(ttk.Radiobutton(hold, text=HOLDER_TEXT[k], value=k, variable=self.holder,
                                     command=self.update_calc))
        self.geo_out = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                          justify="left"), 6)
        self.geo_out.pack(fill="x", pady=(6, 0))
        self.err = tk.Label(b, text="", bg=T.CARD, fg=T.ERROR, font=T.font(9), anchor="w")
        self.err.pack(fill="x")
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self.save())
        self.update_calc()
        fit_window(self, T.px(520), T.px(440), minw=T.px(360), minh=T.px(260))

    def _mat_picked(self, side):
        e = G.eps_of(self.v[side]["material"].get())
        if e is not None:
            self.v[side]["eps"].set(_txt(e))
        self.update_calc()

    def collect(self):
        """欄位 → 設定 dict；數字不對 → ValueError（訊息寫哪一格）。"""
        g = {"bg": {}, "tg": {}, "holder": self.holder.get()}
        for side, name in (("bg", "底閘"), ("tg", "頂閘")):
            v = self.v[side]
            d = {"on": bool(v["on"].get()), "material": v["material"].get().strip()}
            for k, zh in (("t_nm", "厚度"), ("eps", "ε")):
                txt = v[k].get().strip()
                if not txt:
                    d[k] = None
                    continue
                try:
                    x = float(txt)
                except ValueError:
                    raise ValueError(f"{name}的{zh}不是數字：{txt}")
                if x <= 0:
                    raise ValueError(f"{name}的{zh}要大於 0")
                d[k] = x
            g[side] = d
        for k, zh, var in (("w_um", "通道寬 W", self.w), ("l_um", "通道長 L", self.l)):
            txt = var.get().strip()
            if not txt:
                g[k] = None
                continue
            try:
                x = float(txt)
            except ValueError:
                raise ValueError(f"{zh}不是數字：{txt}")
            if x <= 0:
                raise ValueError(f"{zh}要大於 0")
            g[k] = x
        g["tg"]["t_auto"] = self.g["tg"].get("t_auto")
        return g

    def update_calc(self):
        try:
            g = self.collect()
        except ValueError as e:
            self.err.configure(text=str(e))
            return None
        self.err.configure(text="")
        rows = dict(G.summary_rows(g))
        for side, name in (("bg", "底閘"), ("tg", "頂閘")):
            self.v[side]["out"].configure(text="→ " + rows.get(name, ""), fg=T.TEXT if g[side]["on"] else T.FAINT)
        self.geo_out.configure(text=f"{rows.get('通道', '')}\n{rows.get('樣品座', '')}")
        return g

    def save(self):
        g = self.update_calc()
        if g is None:
            return None
        res = self.on_save(g)
        self.destroy()
        return res
