"""Etching「▮ 配方速率總表」：每一列一個配方、每一欄一種材料（加 SiO2），格子 = 最近幾筆平均蝕刻率（筆數）；
⚠ = 最近一筆違反管制圖規則。點一格：下面列出那幾筆的歷史和管制圖，可以跳到 Etching 頁的管制圖分析。

算表在背景做（app.submit），回到主執行緒（app.post）再填。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from ..etching import rates as RT
from . import theme as T
from .widgets import Paned, WrapRow, fit_label, fit_window

KEY = "Etching"
STATUS = {"ok": "正常", "warn": "要注意", "few": "筆數少", "bound": "只有下限"}


class RatesWindow(tk.Toplevel):
    def __init__(self, page):
        super().__init__(page.app.root)
        self.page, self.app = page, page.app
        self.title("配方速率總表")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(1000), T.px(700), T.px(640), T.px(460))
        self.t = {"rows": [], "cols": [], "cells": {}}
        self.cur = None                     # (配方, 材料)
        top = tk.Frame(self, bg=T.CARD)
        top.pack(fill="x")
        from .dialog_head import DialogHead
        DialogHead(top, "▤ 配方速率總表", KEY).pack(fill="x", pady=(0, T.px(4)))
        fit_label(tk.Label(self, text="每一列一個配方（機台、氣體、功率、壓力都一樣），每一欄一種材料；格子 = 最近幾筆的平均蝕刻率"
                                      "（括號是全部筆數），⚠ = 最近一筆超出管制界線或連續偏一邊；≥ = 只有蝕穿的紀錄（只知道下限，"
                                      "有 SiO2 的話會估計真正的速率），記得補一筆沒蝕穿的。點一格看歷史和管制圖。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(fill="x", pady=(2, 6))
        bar = WrapRow(self, bg=T.CARD, padx=6)
        bar.pack(fill="x")
        g = tk.Frame(bar, bg=T.CARD)
        tk.Label(g, text="平均最近", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.recent = tk.IntVar(value=int(page.st.get("rates_recent", 5)))
        sp = ttk.Spinbox(g, from_=1, to=50, width=4, textvariable=self.recent, command=self.reload)
        sp.pack(side="left", padx=4)
        sp.bind("<Return>", lambda e: self.reload())
        tk.Label(g, text="筆", bg=T.CARD, font=T.font(9)).pack(side="left")
        bar.add(g)
        bar.add(ttk.Button(bar, text="↻ 重新整理", style=f"{KEY}.Small.TButton", command=self.reload))
        bar.add(ttk.Button(bar, text="▦ 匯出 CSV", style=f"{KEY}.Small.TButton", command=self.export_csv))
        bar.add(ttk.Button(bar, text="關閉", style="Neutral.Ghost.TButton", command=self.destroy), side="right")
        self.info = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
        self.info.pack(side="bottom", fill="x", pady=(6, 0))
        pn = Paned(self, orient="vertical", bg=T.CARD)
        pn.pack(fill="both", expand=True, pady=(6, 0))
        up = tk.Frame(pn, bg=T.CARD)
        down = tk.Frame(pn, bg=T.CARD)
        pn.add_pane(up, stretch=True, minsize=T.px(120))
        pn.add_pane(down, stretch=True, minsize=T.px(170))
        self.tree = ttk.Treeview(up, show="headings", height=6, selectmode="browse")
        ys = ttk.Scrollbar(up, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(up, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        xs.pack(side="bottom", fill="x")
        ys.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("warn", background=T.mix_color(T.ERROR, "#ffffff", 0.88))
        self.tree.bind("<ButtonRelease-1>", self._click)
        # ---- 下：這一格的說明、歷史、管制圖
        self.head = tk.Label(down, text="點上面的一格", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w",
                             justify="left")
        self.head.pack(fill="x", pady=(6, 0))
        self.detail = fit_label(tk.Label(down, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                         justify="left"))
        self.detail.pack(fill="x")
        db = WrapRow(down, bg=T.CARD, padx=6)
        db.pack(fill="x", pady=(2, 4))
        self.go_btn = db.add(ttk.Button(db, text="→ 在 Etching 頁看管制圖", style=f"{KEY}.Accent.TButton",
                                        command=self.open_control))
        self.go_btn.state(["disabled"])
        body = tk.Frame(down, bg=T.CARD)
        body.pack(fill="both", expand=True)
        hf = tk.Frame(body, bg=T.CARD)
        hf.pack(side="left", fill="y")
        self.hist = ttk.Treeview(hf, columns=("n", "d", "r", "s"), show="headings", height=6)
        for c, t, w in (("n", "#", 50), ("d", "日期", 96), ("r", "nm/s", 76), ("s", "狀態", 120)):
            self.hist.heading(c, text=t)
            self.hist.column(c, width=T.px(w), minwidth=T.px(36), stretch=c == "s")
        hy = ttk.Scrollbar(hf, orient="vertical", command=self.hist.yview)
        self.hist.configure(yscrollcommand=hy.set)
        self.hist.pack(side="left", fill="y")
        hy.pack(side="left", fill="y")
        self.fig = Figure(figsize=(5, 2.4), layout="constrained")
        self.ax = self.fig.add_subplot()
        self.ax.set_axis_off()                       # 還沒點一格：不要放一張空的座標軸
        self.canvas = FigureCanvasTkAgg(self.fig, master=body)
        self.canvas.get_tk_widget().pack(side="left", fill="both", expand=True, padx=(8, 0))
        from .widgets import keep_figure_fit
        self._fit = keep_figure_fit(self.canvas)
        self.reload()

    # ------------------------------------------------------------------ 表
    def reload(self):
        df = getattr(self.page.data, "df", None)
        try:
            n = max(1, min(50, int(self.recent.get())))
        except (tk.TclError, ValueError):
            n = 5
        self.page.st["rates_recent"] = n
        self.info.configure(text="整理中…", fg=T.TEXT)
        app = self.app

        def work():
            try:
                t, err = RT.table(df, recent=n), None
            except Exception as e:
                t, err = None, e
            app.post(("call", lambda: self._show(t, err)))
        app.submit(work)

    def _show(self, t, err):
        if not self.winfo_exists():
            return
        if err is not None:
            self.info.configure(text=f"整理不出來：{err}", fg=T.ERROR)
            return
        self.t = t
        cols = ["配方"] + t["cols"]
        self.tree.configure(columns=cols)
        for c in cols:
            self.tree.heading(c, text=c if c == "配方" else f"{c}（nm/s）")
            self.tree.column(c, width=T.px(360 if c == "配方" else 130), minwidth=T.px(80), stretch=c == "配方",
                             anchor="w" if c == "配方" else "center")
        self.tree.delete(*self.tree.get_children())
        n_warn = n_bound = 0
        for i, r in enumerate(t["rows"]):
            cells = [t["cells"].get((r, c)) for c in t["cols"]]
            warn = any(c and c["status"] in ("warn", "bound") for c in cells)
            n_warn += sum(1 for c in cells if c and c["status"] == "warn")
            n_bound += sum(1 for c in cells if c and c["status"] == "bound")
            self.tree.insert("", "end", iid=str(i), values=[r] + [RT.cell_text(c) for c in cells],
                             tags=("warn",) if warn else ())
        self.info.configure(text=(f"{len(t['rows'])} 個配方 × {len(t['cols'])} 種材料" +
                                  (f"；{n_warn} 格最近一筆要注意（⚠）" if n_warn else "；最近一筆都在管制界線內") +
                                  (f"；{n_bound} 格只有下限（≥，都蝕穿了：補一筆沒蝕穿的）" if n_bound else "")
                                  if t["rows"] else "還沒有紀錄（先新增蝕刻紀錄，或用範例資料）"),
                            fg=T.WARNING if (n_warn or n_bound) else T.MUTED)
        if self.cur and self.cur in t["cells"]:
            self.show_cell(*self.cur)
        return t

    def _click(self, e):
        iid = self.tree.identify_row(e.y)
        col = self.tree.identify_column(e.x)
        if not iid or not col:
            return None
        k = int(col.lstrip("#")) - 1
        r = self.t["rows"][int(iid)]
        if k <= 0:                                   # 點配方名稱：看這一列第一個有資料的格子
            c = next((c for c in self.t["cols"] if (r, c) in self.t["cells"]), None)
        else:
            c = self.t["cols"][k - 1] if k - 1 < len(self.t["cols"]) else None
        return self.show_cell(r, c) if c else None

    def show_cell(self, recipe, mat):
        cell = self.t["cells"].get((recipe, mat))
        self.cur = (recipe, mat)
        self.hist.delete(*self.hist.get_children())
        self.ax.clear()
        if not cell:
            self.head.configure(text=f"{recipe} × {mat}：沒有紀錄")
            self.detail.configure(text="")
            self.go_btn.state(["disabled"])
            self.ax.set_axis_off()
            self.canvas.draw_idle()
            return None
        self.head.configure(text=f"{mat}｜{recipe}")
        self.detail.configure(text=RT.cell_detail(cell))
        from ..etching.control import RULES
        ests = cell.get("ests") if cell.get("status") == "bound" else None
        for k, (num, d, v, f) in enumerate(zip(cell["ids"], cell["dates"], cell["y"], cell["flags"])):
            if ests is not None:                       # 只有下限：最後一欄寫這一筆自己的估計（看得出穩不穩）
                e = ests[k] if k < len(ests) else None
                note = f"≥ 下限；估約 {e:.3g}" if e else "≥ 下限；算不出估計"
                self.hist.insert("", 0, values=(num, d or "", f"≥ {v:.4g}", note))
                continue
            self.hist.insert("", 0, values=(num, d or "", f"{v:.4g}", "、".join(RULES[r] for r in f) or "✓"))
        y = cell["y"]
        x = np.arange(1, y.size + 1)
        ax = self.ax
        ax.plot(x, y, "o-", color=T.accent(KEY)["main"], ms=4, lw=1)
        bad = [i for i, f in enumerate(cell["flags"]) if f]
        if bad:
            ax.plot(x[bad], y[bad], "o", ms=9, mfc="none", mec="#dc2626", mew=1.8)
        c, s = cell["center"], cell["sigma"]
        if np.isfinite(c) and np.isfinite(s):
            ax.axhline(c, color="#374151", lw=1)
            for k, ls in ((2, "--"), (3, "-")):
                for sg in (1, -1):
                    ax.axhline(c + sg * k * s, color="#dc2626" if k == 3 else "#9ca3af", ls=ls, lw=0.8)
        for xi, num in zip(x, cell["ids"]):
            ax.annotate(str(num), (xi, y[xi - 1]), xytext=(0, 4), textcoords="offset points", fontsize=6,
                        ha="center", color="#6b7280")
        ax.set_xlabel("依時間排序（點旁邊是紀錄編號）", fontsize=8)
        ax.set_ylabel("nm/s", fontsize=8)
        ax.tick_params(labelsize=7)
        self.canvas.draw_idle()
        self.go_btn.state(["!disabled"])
        return cell

    # ------------------------------------------------------------------ 動作
    def open_control(self):
        """選這一格的紀錄 → Etching 頁的管制圖（材料或 SiO2）。"""
        if not self.cur:
            return False
        cell = self.t["cells"].get(self.cur)
        if not cell:
            return False
        pg = self.page
        if pg.data.filter_var.get().strip():
            pg.data.filter_var.set("")
            pg.data.populate()
        ids = [str(i) for i in cell["ids"] if pg.data.tree.exists(str(i))]
        if not ids:
            return False
        name = "管制圖（製程穩定度）"
        pg.features.select(name)
        pg.select_analysis(name)
        pg.panel().set_texts({"y": "SiO2 蝕刻率" if self.cur[1] == RT.SIO2 else "材料蝕刻率", "min_n": "1"})
        pg.data.tree.selection_set(ids)
        pg.data.tree.see(ids[-1])
        pg.schedule_plot(0)
        self.info.configure(text=f"已在 Etching 頁選 {len(ids)} 筆、打開管制圖", fg=T.SUCCESS)
        return True

    def export_csv(self, path=None):
        from . import filehints as FH
        if not self.t["rows"]:
            return None
        if path is None:
            path = FH.ask_save("etch_rates", self, "匯出配方速率總表", initialfile="配方速率總表.csv",
                               defaultextension=".csv")
            if not path:
                return None
        try:
            RT.to_frame(self.t).to_csv(path, index=False, encoding="utf-8-sig")
        except OSError as e:
            self.info.configure(text=f"存不了：{e}", fg=T.ERROR)
            return None
        self.info.configure(text=f"✓ 已匯出：{path}", fg=T.SUCCESS)
        return path
