"""樣品頁的其他工具：QR 標籤（貼在晶片盒上，手機一掃就看到樣品）、狀態看板、相關量測檔（自動找）。"""
from __future__ import annotations

import os
import time
import tkinter as tk
from tkinter import ttk

from ..fab.labels import label_sheet
from ..fab import query as Q
from ..fab import records as R
from ..fab import steps as K
from . import theme as T
from .widgets import ScrollFrame, fit_label, fit_window

KEY = "Samples"


# ============================================================================================ QR 標籤
def make_labels(page, which="selected", path=None, on_done=None):
    """which：'selected'（選的那顆）或 'list'（清單上目前列出來的全部）。在背景做；
    做好後 on_done(路徑或 None) 在主執行緒呼叫。"""
    if which == "selected":
        if not page.sample:
            page.app.status("先選一顆樣品", "warn")
            return None
        ss = [page.sample]
    else:
        ss = page._filtered()
        if not ss:
            page.app.status("清單上沒有樣品", "warn")
            return None
    pairs = [(s, page.record(s) or {}) for s in ss]
    from ..core.settings import output_root
    folder = os.path.join(str(output_root(page.app.settings)), "樣品標籤")
    os.makedirs(folder, exist_ok=True)
    if path is None:                                     # v0.49：選存到哪裡
        from . import export_dest as XD
        path = XD.ask_file(page.app, "sample_labels", page.app.root,
                           os.path.join(folder, f"樣品標籤_{time.strftime('%Y%m%d_%H%M%S')}.pdf"), "樣品標籤 PDF 存到哪裡")
        if not path:
            return None
    app = page.app

    def work():
        try:
            label_sheet(pairs, path)
        except Exception as e:
            msg = f"做標籤失敗：{e}"

            def fail():
                app.status(msg, "error")
                if on_done:
                    on_done(None)
            app.post(("call", fail))
            return

        def ok():
            app.status(f"已做好 {len(pairs)} 張 QR 標籤（A4，24 格）：{path}", "ok", open_path=folder)
            if on_done:
                on_done(path)
        app.post(("call", ok))
    app.submit(work)
    app.status(f"做 {len(pairs)} 張 QR 標籤…", "info")
    return path


# ============================================================================================ 看板
class KanbanDialog(tk.Toplevel):
    """依狀態分欄（製作中 / 擱置 / 量測中 / 已量測 / 放棄）；點一張卡片 = 在樣品頁選那顆。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.page = page
        self.title("樣品看板")
        self.configure(bg=T.BG, padx=10, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(1000), T.px(600), T.px_min(560), T.px_min(340))
        bf = tk.Frame(self, bg=T.BG)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        fit_label(tk.Label(bf, text="點一張卡片：在樣品頁選那顆。搜尋框的條件（例如 hbn<20、有:afm）也會套用到看板。",
                           bg=T.BG, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(side="left", fill="x",
                                                                                           expand=True)
        self.cols = tk.Frame(self, bg=T.BG)
        self.cols.pack(fill="both", expand=True)
        self.cards = {}
        self.fill()

    def fill(self):
        for w in self.cols.winfo_children():
            w.destroy()
        self.cards = {}
        ss = self.page._filtered()
        by = {k: [] for k in K.STATES}
        for s in ss:
            by.setdefault(R.state_of(s), []).append(s)
        for i, (st, (zh, en, col)) in enumerate(K.STATES.items()):
            self.cols.columnconfigure(i, weight=1, uniform="k")
            box = tk.Frame(self.cols, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
            box.grid(row=0, column=i, sticky="nsew", padx=3)
            self.cols.rowconfigure(0, weight=1)
            fit_label(tk.Label(box, text=f"{zh}（{len(by.get(st, []))}）", bg=col, fg="white", font=T.font(10, "bold"),
                               anchor="w", justify="left", padx=6, pady=4)).pack(fill="x")      # 窄的時候換行
            sf = ScrollFrame(box, bg=T.CARD)
            sf.pack(fill="both", expand=True)
            for s in by.get(st, []):
                rec = s.get("rec") or s.get("rec_preview") or {}
                c = tk.Frame(sf.body, bg=T.SUBTLE, padx=6, pady=4, cursor="hand2")
                c.pack(fill="x", padx=4, pady=3)
                t1 = fit_label(tk.Label(c, text=s["label"], bg=T.SUBTLE, fg=T.TEXT, font=T.font(10, "bold"), anchor="w",
                                        justify="left"))
                t1.pack(fill="x")
                sub = " · ".join(x for x in (rec.get("type") or "", (rec.get("start") or "").replace("-", "/")) if x)
                t2 = fit_label(tk.Label(c, text=sub or " ", bg=T.SUBTLE, fg=T.MUTED, font=T.font(8), anchor="w",
                                        justify="left"))
                t2.pack(fill="x")
                for w in (c, t1, t2):
                    w.bind("<Button-1>", lambda e, s=s: self.pick(s))
                self.cards[s["key"]] = c

    def pick(self, s):
        p = self.page
        p.refresh_list(select=s["key"])
        if p.tree.exists(s["key"]):
            p.tree.selection_set(s["key"])
            p._on_pick_sample()


# ============================================================================================ 相關量測檔
def measurement_folders(app):
    """各機台頁目前 / 記住的資料夾（PPMS、SQUID、Raman、AFM）。"""
    out = []
    for key in ("PPMS", "SQUID", "Raman", "AFM"):
        pg = app.pages.get(key)
        f = getattr(getattr(pg, "data", None), "folder", None) or getattr(pg, "folder", None)
        f = f or ((app.state.get("pages") or {}).get(key) or {}).get("folder")
        if f and f not in out:
            out.append(f)
    for f in (app.settings.get("folders") or {}).values():
        if f and f not in out:
            out.append(f)
    return out


def find_related(page, s, done):
    """背景找：各機台資料夾裡檔名有這個樣品編號的檔案。done([(資料夾, 路徑)]) 在主執行緒呼叫。"""
    folders = measurement_folders(page.app)
    gen = object()
    page._rel_gen = gen

    def work():
        res = Q.related_files(s["label"], folders)
        page.app.post(("call", lambda: done(res) if getattr(page, "_rel_gen", None) is gen else None))
    page.app.submit(work)
    return folders
