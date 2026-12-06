"""AFM「☰ 處理紀錄」：目前的 整平 → 去刮痕 → 量台階 記成一條紀錄；存檔 / 讀檔（分享），一鍵套到整批檔案。

整批在背景做（app.submit），結果回到主執行緒（app.post）再填表；summary.csv 和紀錄一起存在輸出資料夾。
"""
from __future__ import annotations

import os
import time
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..afm import recipe as RC
from . import filehints as FH
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "AFM"


def _num(s):
    try:
        return float(str(s).strip())
    except (TypeError, ValueError):
        return None


def page_recipe(page, mode=None, name=""):
    """AFM 頁目前的設定 → 處理紀錄。mode：量台階的方式（None = 照頁面現在的）。"""
    shape = page.img.data.shape if page.img is not None else (100, 100)
    m = page.meas_var.get()
    meas = {"mode": mode or (m if m in ("line", "boxes") else "hist"), "line": page.line, "width": page._width(),
            "nlines": page._n_lines(), "spacing": _num(page.spacing_var.get()), "method": page._method(),
            "margin": page._margin(), "stat": page._stat(), "boxes": list(page.boxes),
            "box_level": bool(page.box_level.get())}
    return RC.make(page.current_params(), meas, shape, name=name)


class RecipeDialog(tk.Toplevel):
    def __init__(self, page):
        super().__init__(page.app.root)
        self.page, self.app = page, page.app
        self.title("處理紀錄")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(page.app.root)
        fit_window(self, T.px(760), T.px(600), T.px(560), T.px(420))
        self.loaded = None                       # 讀進來的紀錄（沒讀 = 用頁面現在的設定）
        self.rows = []
        self.busy = False
        self.out_dir = None
        tk.Label(self, text="☰ 處理紀錄：整平 → 去刮痕 → 量台階", bg=T.CARD, fg=T.TEXT, font=T.font(13, "bold"),
                 anchor="w").pack(fill="x")
        fit_label(tk.Label(self, text="把這張影像的處理步驟記下來，一鍵套到整個資料夾（每個高度檔量一次台階，結果一張表）；"
                                      "也可以存成檔案給同學，讀進來就是同樣的處理。", bg=T.CARD, fg=T.MUTED, font=T.font(9),
                           anchor="w", justify="left")).pack(fill="x", pady=(2, 6))
        # ---- 下（先放：視窗矮時按鈕不會被擠掉）
        bf = WrapRow(self, bg=T.CARD, padx=6)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        bf.add(ttk.Button(bf, text="關閉", style="Neutral.Ghost.TButton", command=self.destroy), side="right")
        self.open_btn = bf.add(ttk.Button(bf, text="⇱ 打開結果資料夾", style=f"{KEY}.Small.TButton",
                                          command=self.open_out), side="right")
        self.open_btn.state(["disabled"])
        self.info = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
        self.info.pack(side="bottom", fill="x", pady=(6, 0))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        b = sf.body
        # ---- 步驟
        self.chain = WrapRow(b, bg=T.CARD, padx=4, pady=3)
        self.chain.pack(fill="x")
        self.chips = []
        for i in range(3):
            lab = tk.Label(self.chain, text="", bg=T.CARD, fg=T.TEXT, font=T.font(10), padx=8, pady=3,
                           highlightthickness=1, highlightbackground=T.BORDER)
            self.chain.add(lab)
            self.chips.append(lab)
        self.note = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.WARNING, font=T.font(8), anchor="w", justify="left"))
        self.note.pack(fill="x")
        nr = tk.Frame(b, bg=T.CARD)
        nr.pack(fill="x", pady=(6, 0))
        tk.Label(nr, text="名稱", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.name_var = tk.StringVar(value=page.st.get("recipe_name", ""))
        ttk.Entry(nr, textvariable=self.name_var).pack(side="left", fill="x", expand=True, padx=(6, 0))
        tk.Label(b, text="套到別張時，台階怎麼量", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w").pack(
            fill="x", pady=(8, 2))
        cur = page.meas_var.get()
        self.mode = tk.StringVar(value=cur if cur in ("line", "boxes") else "hist")
        self.mode_rbs = {}
        for k, t in RC.MODES.items():
            rb = ttk.Radiobutton(b, text=t, value=k, variable=self.mode, style=f"{KEY}.TRadiobutton",
                                 command=self.refresh)
            rb.pack(anchor="w")
            self.mode_rbs[k] = rb
        fit_label(tk.Label(b, text="同一條線 / 框：每張影像同樣的相對位置（同一片 flake 不同時間、同一批掃描）；"
                                   "flake 每張位置不同時用「自動：高度分布」。", bg=T.CARD, fg=T.FAINT, font=T.font(8),
                           anchor="w", justify="left")).pack(fill="x")
        r = WrapRow(b, bg=T.CARD, padx=4)
        r.pack(fill="x", pady=(8, 0))
        r.add(ttk.Button(r, text="⇩ 存紀錄…", style=f"{KEY}.Small.TButton", command=self.save))
        r.add(FH.attach(ttk.Button(r, text="⇱ 讀紀錄…", style=f"{KEY}.Small.TButton", command=self.load),
                        "afm_recipe"))
        self.apply_btn = r.add(ttk.Button(r, text="↧ 套到目前這張", style=f"{KEY}.Small.TButton",
                                          command=self.apply_here))
        self.reset_btn = r.add(ttk.Button(r, text="↺ 改用頁面的設定", style=f"{KEY}.Small.TButton",
                                          command=self.use_page))
        # ---- 整批
        tk.Label(b, text="套到整批", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w").pack(fill="x",
                                                                                                pady=(12, 2))
        self.folder = page.folder or ""
        self.folder_lab = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                             justify="left"))
        self.folder_lab.pack(fill="x")
        r2 = WrapRow(b, bg=T.CARD, padx=4)
        r2.pack(fill="x", pady=(4, 0))
        r2.add(FH.attach(ttk.Button(r2, text="選別的資料夾…", style=f"{KEY}.Small.TButton", command=self.pick_folder),
                         "afm", folder=True))
        self.run_btn = r2.add(ttk.Button(r2, text="▶ 套到整批", style=f"{KEY}.Accent.TButton", command=self.run))
        cols = ("file", "h", "err", "how", "note")
        tf = tk.Frame(b, bg=T.CARD)
        tf.pack(fill="both", expand=True, pady=(6, 0))
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", height=7)
        for c, t, w in (("file", "檔案", 220), ("h", "台階", 80), ("err", "±", 60), ("how", "量法", 120),
                        ("note", "備註", 200)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), minwidth=T.px(40), stretch=c in ("file", "note"))
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        self.sum_lab = tk.Label(b, text="", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w")
        self.sum_lab.pack(fill="x", pady=(4, 0))
        self.refresh()
        self._show_folder()

    # ------------------------------------------------------------------ 紀錄
    def recipe(self):
        if self.loaded is not None:
            rec = dict(self.loaded)
            if self.name_var.get().strip():
                rec["name"] = self.name_var.get().strip()
            return rec
        return page_recipe(self.page, self.mode.get(), self.name_var.get().strip())

    def refresh(self):
        rec = self.recipe()
        for lab, (n, how), k in zip(self.chips, RC.steps(rec), range(3)):
            lab.configure(text=("" if k == 0 else "→ ") + f"{'①②③'[k]} {n}：{how}",
                          bg=T.mix_color(T.accent(KEY)["main"], "#ffffff", 0.84))
        has_line = self.page.line is not None and self.page.img is not None
        self.mode_rbs["line"].state(["!disabled"] if has_line or self.loaded else ["disabled"])
        self.mode_rbs["boxes"].state(["!disabled"] if self.page.boxes or self.loaded else ["disabled"])
        src = f"讀進來的紀錄「{rec.get('name', '')}」（{rec.get('app', '')}）" if self.loaded is not None else "目前頁面的設定"
        self.note.configure(text="；".join(rec.get("note") or []) + ("　｜　" if rec.get("note") else "") + f"用的是{src}")
        self.apply_btn.state(["!disabled"] if self.loaded is not None and self.page.img is not None else ["disabled"])
        self.reset_btn.state(["!disabled"] if self.loaded is not None else ["disabled"])
        return rec

    def save(self, path=None):
        rec = self.recipe()
        self.page.st["recipe_name"] = rec.get("name", "")
        if path is None:
            path = FH.ask_save("afm_recipe", self, "存處理紀錄", initialfile=f"{rec['name']}{RC.EXT}".replace(":", "-"),
                               defaultextension=".json")
            if not path:
                return None
        try:
            path = RC.save(path, rec)
        except OSError as e:
            self.info.configure(text=f"存不了：{e}", fg=T.ERROR)
            return None
        self.info.configure(text=f"✓ 已存處理紀錄：{path}", fg=T.SUCCESS)
        return path

    def load(self, path=None):
        if path is None:
            path = FH.ask_open("afm_recipe", self, "讀處理紀錄", multiple=False)
            if not path:
                return None
        try:
            rec = RC.load(path)
        except (OSError, ValueError) as e:
            self.info.configure(text=f"讀不了：{e}", fg=T.ERROR)
            return None
        self.loaded = rec
        self.name_var.set(rec.get("name", ""))
        if rec.get("measure", {}).get("mode") in RC.MODES:
            self.mode.set(rec["measure"]["mode"])
        self.refresh()
        self.info.configure(text=f"✓ 已讀「{rec.get('name', '')}」：{RC.steps_text(rec)}", fg=T.SUCCESS)
        return rec

    def use_page(self):
        self.loaded = None
        self.refresh()

    def apply_here(self):
        """讀進來的紀錄套到 AFM 頁目前這張（線、框換成這張的 pixel；Ctrl+Z 可以退回線和框）。"""
        if self.loaded is None or self.page.img is None:
            return False
        self.page.apply_snapshot(RC.to_snapshot(self.loaded, self.page.img.data.shape))
        self.page._show_meas_frame()
        self.page.reprocess()
        self.info.configure(text="✓ 已套到目前這張（校正參數、量台階的方式和位置）", fg=T.SUCCESS)
        return True

    # ------------------------------------------------------------------ 整批
    def _files(self):
        if not self.folder or not os.path.isdir(self.folder):
            return []
        return RC.height_files(self.folder)

    def _show_folder(self):
        n = len(self._files())
        self.folder_lab.configure(text=(f"資料夾：{self.folder}（{n} 個高度檔；Backward、Phase 不算）" if self.folder
                                        else "還沒有資料夾：按「選別的資料夾…」"))
        self.run_btn.state(["!disabled"] if n and not self.busy else ["disabled"])

    def pick_folder(self, folder=None):
        if folder is None:
            folder = FH.ask_dir("afm", self, "選要套用的 AFM 資料夾", initialdir=self.folder or None)
            if not folder:
                return None
        self.folder = folder
        self._show_folder()
        return folder

    def run(self, on_done=None):
        paths = self._files()
        if not paths or self.busy:
            return None
        rec = self.recipe()
        from . import export_dest as XD                  # v0.49：選存到哪裡
        root_ = XD.ask_folder(self.app, "afm_recipe_out", self, self.page._out_dir(), "套用處理紀錄的結果存到哪個資料夾")
        if root_ is None:
            return None
        self.busy = True
        self.run_btn.state(["disabled"])
        self.tree.delete(*self.tree.get_children())
        self.sum_lab.configure(text="")
        out = os.path.join(root_, "處理紀錄_" + time.strftime("%Y%m%d_%H%M%S"))
        app = self.app
        self.info.configure(text=f"套用中：0 / {len(paths)}（在背景做，可以繼續用別的功能）", fg=T.TEXT)

        def prog(k, n):
            app.post(("call", lambda: self.winfo_exists() and self.info.configure(text=f"套用中：{k} / {n}")))

        def work():
            err = None
            try:
                rows = RC.batch(paths, rec, prog)
                os.makedirs(out, exist_ok=True)
                RC.write_csv(os.path.join(out, "summary.csv"), rows)
                RC.save(os.path.join(out, "處理紀錄" + RC.EXT), rec)
            except Exception as e:
                rows, err = [], e
            app.post(("call", lambda: self._done(rows, out, err, on_done)))
        app.submit(work)
        return out

    def _done(self, rows, out, err, on_done=None):
        self.busy = False
        if on_done:
            on_done(rows, out)
        if not self.winfo_exists():
            return
        self._show_folder()
        if err is not None:
            self.info.configure(text=f"整批失敗：{err}", fg=T.ERROR)
            return
        self.rows, self.out_dir = rows, out
        for r in rows:
            h = next((v for k, v in r.items() if k.startswith("台階")), np.nan)
            unit = next((k[3:-1] for k in r if k.startswith("台階 (")), "")
            self.tree.insert("", "end", values=(r["檔案"], f"{h:.2f} {unit}" if np.isfinite(h) else "—",
                                                f"{r.get('誤差', np.nan):.2f}" if np.isfinite(r.get("誤差", np.nan)) else "",
                                                r.get("量法", ""), r.get("備註", "")))
        s = RC.summary(rows)
        self.sum_lab.configure(text=(f"量到 {s['n']} / {len(rows)} 個：平均 {s['mean']:.2f} ± {s['std']:.2f}（標準差）"
                                     if s["n"] else "一個都沒量到：看備註，或改用別的量法"))
        self.open_btn.state(["!disabled"])
        self.info.configure(text=f"✓ 完成：summary.csv 和這條紀錄存在 {out}", fg=T.SUCCESS)
        self.app.status(f"AFM 處理紀錄：{s['n']} / {len(rows)} 個量到台階（summary.csv）", "ok", open_path=out)

    def open_out(self):
        if self.out_dir:
            self.app.open_path(self.out_dir)
