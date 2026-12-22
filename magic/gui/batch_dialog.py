"""▥ 整批跑：目前的分析＋參數（可以先套用範本）套到資料夾裡每個檔案 → 一張摘要表（每個檔案一列）。

計算在背景執行緒（Agg 的圖，不碰 Tk），進度用 app.post(("call", …)) 回到主執行緒更新。
結果存在輸出資料夾：summary.csv、errors.csv、方法.txt、batch.json、figures/。
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk

from . import theme as T
from .widgets import WrapRow, fit_label, fit_window


def other_kind(own, kind):
    """檔案清單裡標成灰色（別台機台）的檔案：整批時不算。"""
    return (own in ("PPMS", "SQUID") and kind in ("PPMS", "SQUID") and kind != own) or \
           (own == "Raman" and kind not in ("Raman", "", "?"))


class BatchDialog(tk.Toplevel):
    def __init__(self, page):
        super().__init__(page.app.root)
        self.page, self.app = page, page.app
        key = self.key = page.key
        a = self.analysis = page.current
        self.title(f"整批跑 — {key}")
        self.configure(bg=T.BG)
        self.transient(self.app.root)
        fit_window(self, T.px(760), T.px(560), T.px_min(520), T.px_min(420))
        acc = T.accent(key)
        head = tk.Frame(self, bg=acc["main"], padx=16, pady=10)
        head.pack(fill="x")
        tk.Label(head, text=f"▥ 整批跑：{a.name}", bg=acc["main"], fg=acc.get("on", "white"),
                 font=T.font(13, "bold")).pack(side="left")
        ttk.Button(head, text="關閉", style="Header.TButton", command=self.close).pack(side="right")
        body = tk.Frame(self, bg=T.BG, padx=16, pady=10)
        body.pack(fill="both", expand=True)
        ch = page.panel().changed_texts()
        labels = {q.key: q.label for q in a.params}
        ptxt = "、".join(f"{labels.get(k, k)} = {v}" for k, v in ch.items()) or "全部用預設值"
        fit_label(tk.Label(body, text=f"同一組參數（{ptxt}）套到每一個檔案，每個檔案分開算；"
                                      "結果表接成一張摘要表，存在輸出資料夾（也會附上方法.txt）。",
                           bg=T.BG, fg=T.TEXT, font=T.font(9), anchor="w", justify="left"), 16).pack(fill="x")
        allf = [f for f in page.data.visible_files() if not other_kind(key, f.get("kind", ""))]
        sel = page.data.selected_paths()
        self.all_paths = [f["path"] for f in allf]
        self.sel_paths = list(sel)
        self.scope = tk.StringVar(value="all" if len(self.sel_paths) <= 1 else "sel")
        sr = WrapRow(body, bg=T.BG, padx=8)
        sr.pack(fill="x", pady=(8, 0))
        sr.add(ttk.Radiobutton(sr, text=f"資料夾裡全部（{len(self.all_paths)} 個）", value="all", variable=self.scope,
                               style=f"{key}.TRadiobutton"))
        sr.add(ttk.Radiobutton(sr, text=f"選取的（{len(self.sel_paths)} 個）", value="sel", variable=self.scope,
                               style=f"{key}.TRadiobutton"))
        self.figs = tk.BooleanVar(value=bool(page.st.get("batch_figs", True)))
        sr.add(ttk.Checkbutton(sr, text="每個檔案存一張圖", variable=self.figs, style=f"{key}.TCheckbutton"))
        br = WrapRow(body, bg=T.BG, padx=6)
        br.pack(fill="x", pady=(8, 0))
        self.go_btn = br.add(ttk.Button(br, text="▶ 開始", style=f"{key}.Accent.TButton", command=self.start))
        self.stop_btn = br.add(ttk.Button(br, text="■ 停止", style=f"{key}.Ghost.TButton", command=self.stop,
                                          state="disabled"))
        self.open_btn = br.add(ttk.Button(br, text="⇱ 開結果資料夾", style=f"{key}.Ghost.TButton",
                                          command=self.open_out, state="disabled"))
        self.pb = ttk.Progressbar(body, mode="determinate", maximum=1)
        self.pb.pack(fill="x", pady=(10, 2))
        self.msg = fit_label(tk.Label(body, text="按「▶ 開始」", bg=T.BG, fg=T.MUTED, font=T.font(9), anchor="w",
                                      justify="left"), 16)
        self.msg.pack(fill="x")
        tf = tk.Frame(body, bg=T.BG)
        tf.pack(fill="both", expand=True, pady=(6, 0))
        self.tree = ttk.Treeview(tf, show="headings", style=f"{key}.Treeview")
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(tf, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        tf.rowconfigure(0, weight=1)
        tf.columnconfigure(0, weight=1)
        self._stop = False
        self.result = None
        self.running = False
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())

    # ---------------------------------------------------------------- 執行
    def paths(self):
        return self.sel_paths if self.scope.get() == "sel" else self.all_paths

    def start(self):
        paths = self.paths()
        if not paths:
            self.msg.configure(text="沒有檔案可以跑（先選資料夾，或改成「資料夾裡全部」）", fg=T.WARNING)
            return None
        try:
            params = self.page.panel().values()
        except ValueError as e:
            self.msg.configure(text=f"參數格式不對：{e}", fg=T.ERROR)
            return None
        from .. import __version__
        from ..core import batch as B
        from ..core.settings import output_root
        page, a = self.page, self.analysis
        texts = page.panel().texts()
        labels = {q.key: q.label for q in a.params}
        style = page.right.style_dict() if hasattr(page.right, "style_dict") else None
        edits = self.app.raman_edits.snapshot(paths) if self.key == "Raman" else None
        out_root = output_root(self.app.settings)
        from . import export_dest as XD                  # v0.49：選存到哪裡
        got = XD.ask_folder(self.app, "batch", self, str(out_root), "整批的結果存到哪個資料夾")
        if got is None:
            return None
        from pathlib import Path as _Path
        out_root = _Path(got)
        figs = bool(self.figs.get())
        page.remember(batch_figs=figs)
        self._stop = False
        self.running = True
        self.go_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.open_btn.configure(state="disabled")
        self.pb.configure(maximum=len(paths), value=0)
        self.msg.configure(text=f"0 / {len(paths)}…", fg=T.MUTED)
        inst = self.key

        def progress(k, n, name):
            self.app.post(("call", lambda: self._progress(k, n, name)))

        def work():
            try:
                r = B.run_batch(inst, a, paths, params, out_root, __version__, texts, labels, style, figs, edits,
                                progress, lambda: self._stop or self.app.dead)
            except Exception as e:
                r = {"error": f"{type(e).__name__}: {e}"}
            self.app.post(("call", lambda: self._done(r)))
        self.app.submit(work)
        return True

    def stop(self):
        self._stop = True
        self.msg.configure(text="停止中（這個檔案跑完就停）…", fg=T.WARNING)

    def _progress(self, k, n, name):
        if not self.winfo_exists():
            return
        self.pb.configure(value=k)
        self.msg.configure(text=f"{k} / {n}　{name}" if name else f"{k} / {n}", fg=T.MUTED)

    def _done(self, r):
        self.running = False
        self.result = r
        if not self.winfo_exists():
            return
        self.go_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        if r.get("error"):
            self.msg.configure(text=f"整批沒有完成：{r['error']}", fg=T.ERROR)
            return
        self.open_btn.configure(state="normal")
        t = r["table"]
        cols = [str(c) for c in t.columns][:10]
        self.tree.configure(columns=cols)
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=T.px(150 if c == "檔案" else 96), stretch=False, anchor="w")
        from .widgets import tree_tools                    # v0.79：點欄位名稱排序、Ctrl+C 複製
        self.tree._sorted = None
        tree_tools(self.tree)
        self.tree.delete(*self.tree.get_children())
        for _, row in t.iterrows():
            vals = []
            for c in t.columns[:10]:
                v = row[c]
                vals.append(f"{v:.4g}" if isinstance(v, float) else ("" if v is None else str(v)))
            self.tree.insert("", "end", values=vals)
        err = r["errors"]
        txt = f"✓ {r['n_ok']} / {r['n']} 個檔案有結果，摘要表 {len(t)} 列"
        if err:
            txt += f"；{len(err)} 個沒有結果（{err[0]['檔案']}：{err[0]['原因'][:60]}…，全部在 errors.csv）"
        txt += f"\n存在：{r['out']}"
        self.msg.configure(text=txt, fg=T.SUCCESS if not err else T.WARNING)
        self.app.status(f"整批完成：{r['n_ok']} / {r['n']} 個檔案", "ok", open_path=str(r["out"]))

    def open_out(self):
        if self.result and self.result.get("out"):
            self.app.open_path(str(self.result["out"]))

    def close(self):
        self._stop = True
        self.destroy()
