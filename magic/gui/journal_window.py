"""研究日誌視窗（樣品頁「≣ 日誌」，或捷徑「Magic Tool 研究日誌」直接打開）。

依日期排的時間軸，跨所有樣品：每一步、狀態、結果、新樣品都是一筆（資料在 Sample Tracking 的「日誌」分頁，
這台電腦也存一份）。雙擊一筆 = 在樣品頁選那顆樣品、那一步。
  ＋ 記一筆        選樣品 → 打開「新增步驟」（存了就自動記一筆；contact 之前一定要有 marker）
  ↻ 同步           送出還沒送的、讀回別人記的
  ⇩ 匯入舊資料…    每顆樣品記一筆舊紀錄（每一步沒有日期，只用開始日期；只寫「日誌」分頁，不動工作表1）
"""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from ..fab import journal_link as JL
from ..yeep_core import journal as J
from . import theme as T
from .widgets import fit_label, fit_window

KEY = "Samples"
VIEWS = [("我的樣品", "mine"), ("全部使用者", "all")]
KINDS = [("全部種類", None), ("製程步驟", "step"), ("狀態 / 結果", "status"), ("舊資料", "import")]


class JournalWindow(tk.Toplevel):
    def __init__(self, page):
        super().__init__(page.app.root)
        self.page = page
        self.app = page.app
        self.title("研究日誌")
        self.configure(bg=T.BG, padx=12, pady=10)
        fit_window(self, T.px(1000), T.px(640), T.px_min(600), T.px_min(380))
        self.items = {}
        # ---- 上：標題、篩選
        top = tk.Frame(self, bg=T.BG)
        top.pack(fill="x")
        tk.Label(top, text="≣ 研究日誌", bg=T.BG, fg=T.TEXT, font=T.font(13, "bold")).pack(side="left")
        self.view_var = tk.StringVar(value=VIEWS[0][0])
        cb = ttk.Combobox(top, textvariable=self.view_var, values=[v[0] for v in VIEWS], state="readonly", width=10)
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", lambda e: self.fill())
        self.kind_var = tk.StringVar(value=KINDS[0][0])
        kb = ttk.Combobox(top, textvariable=self.kind_var, values=[v[0] for v in KINDS], state="readonly", width=10)
        kb.pack(side="right", padx=(0, 6))
        kb.bind("<<ComboboxSelected>>", lambda e: self.fill())
        self.find_var = tk.StringVar()
        fe = ttk.Entry(top, textvariable=self.find_var, width=14)
        fe.pack(side="right", padx=(0, 6))
        tk.Label(top, text="⌕", bg=T.BG, fg=T.MUTED, font=T.font(11)).pack(side="right", padx=(0, 2))
        self.find_var.trace_add("write", lambda *a: self.fill())
        fit_label(tk.Label(self, text="每一步、狀態、結果都會自動記一筆（時間、誰記的），存在 Sample Tracking 的「日誌」分頁；"
                                      "沒網路時先存在這台電腦，下次再送。雙擊一筆：到樣品頁的那一步。",
                           bg=T.BG, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(fill="x", pady=(4, 6))
        # ---- 下：狀態、按鈕（先排：視窗矮時不會被擠掉）
        bf = tk.Frame(self, bg=T.BG)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        self.b_sync = ttk.Button(bf, text="↻ 同步", style=f"{KEY}.Small.TButton", command=self.sync)
        self.b_sync.pack(side="right", padx=(0, 6))
        self.b_import = ttk.Button(bf, text="⇩ 匯入舊資料…", style=f"{KEY}.Small.TButton", command=self.import_old)
        self.b_import.pack(side="right", padx=(0, 6))
        self.b_new = ttk.Button(bf, text="＋ 記一筆", style=f"{KEY}.Accent.TButton", command=self.new_entry)
        self.b_new.pack(side="right", padx=(0, 6))
        self.info = fit_label(tk.Label(bf, text="", bg=T.BG, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
        self.info.pack(side="left", fill="x", expand=True)
        # ---- 中：時間軸
        mid = tk.Frame(self, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        mid.pack(fill="both", expand=True)
        mid.rowconfigure(0, weight=1)
        mid.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(mid, columns=("time", "sample", "what", "who"), show="tree headings",
                                 selectmode="browse", style=f"{KEY}.Treeview", height=6)
        self.tree.heading("#0", text="日期")
        self.tree.column("#0", width=T.px(130), stretch=False)
        for c, t, w, st in (("time", "時間", 60, False), ("sample", "樣品", 90, False), ("what", "內容", 420, True),
                            ("who", "記錄者", 90, False)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), anchor="w", stretch=st)
        ys = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(mid, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        self.tree.tag_configure("day", font=T.font(10, "bold"))
        self.tree.tag_configure("draft", foreground=T.MUTED)
        self.tree.bind("<Double-1>", self.jump)
        self.tree.bind("<Return>", self.jump)
        self.fill()
        self.after(300, self.sync)

    # ------------------------------------------------------------------ 資料
    def entries(self):
        es = self.page.journal.all()
        view = dict(VIEWS)[self.view_var.get()]
        if view == "mine":
            me = (self.page.cfg.get("user") or "").strip().lower()
            if me:
                es = [e for e in es if (e.get("user") or "").strip().lower() in (me, "")]
        kind = dict(KINDS)[self.kind_var.get()]
        if kind == "step":
            es = [e for e in es if e.get("kind") not in JL.KIND_EXTRA]
        elif kind == "status":
            es = [e for e in es if e.get("kind") in ("status", "result", "new_sample")]
        elif kind == "import":
            es = [e for e in es if e.get("kind") == "import"]
        q = self.find_var.get().strip().lower()
        if q:
            es = [e for e in es if q in " ".join([" ".join(e.get("samples") or []), e.get("raw") or "",
                                                  e.get("note") or "", JL.kind_label(e.get("kind")),
                                                  e.get("author") or ""]).lower()]
        return es

    def fill(self, msg=""):
        if not self.winfo_exists():
            return
        open_days = {self.tree.item(i, "text") for i in self.tree.get_children("") if self.tree.item(i, "open")}
        first = not self.items
        self.tree.delete(*self.tree.get_children(""))
        self.items = {}
        days = J.by_day(self.entries())
        for k, (day, es) in enumerate(days.items()):
            label = day if day != "日期不明" else "日期不明（舊資料）"
            d = self.tree.insert("", "end", text=f"{label}（{len(es)}）", tags=("day",),
                                 open=first and k < 7 or f"{label}（{len(es)}）" in open_days or k == 0)
            for e in sorted(es, key=lambda x: str(x.get("time") or ""), reverse=True):
                t, smp, what, who = JL.line(e)
                iid = self.tree.insert(d, "end", text="", values=(t, smp, what, who),
                                       tags=("draft",) if e.get("state") == "draft" else ())
                self.items[iid] = e
        jr = self.page.journal
        n_pend = len(jr.pending())
        bits = [f"{sum(len(v) for v in days.values())} 筆"]
        if n_pend:
            bits.append(f"{n_pend} 筆還沒送到試算表")
        if jr.last_sync:
            bits.append(f"上次同步 {jr.last_sync}")
        if not self.page.can_sync():
            bits.append("還沒有設定試算表寫入方式（⚙ 樣品設定），先存在這台電腦")
        self.info.configure(text="　·　".join(bits) + (f"\n{msg}" if msg else ""))

    # ------------------------------------------------------------------ 動作
    def sync(self):
        if not self.winfo_exists():
            return False
        self.info.configure(text="同步中…")
        ok = self.page.sync_journal(done=lambda m: self.winfo_exists() and self.fill(m))
        if not ok:
            self.fill("還沒有設定試算表的寫入方式：日誌先存在這台電腦（⚙ 樣品設定 → 自動更新試算表）")
        return ok

    def jump(self, event=None):
        sel = self.tree.selection()
        e = self.items.get(sel[0]) if sel else None
        if not e or not e.get("samples"):
            return None
        p = self.page
        s = p.find(e["samples"][0])
        if s is None:
            self.fill(f"樣品頁找不到「{e['samples'][0]}」（可能是別人的樣品，或還沒掃描到那個資料夾）")
            return None
        if self.app.current is not p:
            self.app.segment.select(KEY)
        p.refresh_list(select=s["key"])
        if p.tree.exists(s["key"]):
            p.tree.selection_set(s["key"])
            p._on_pick_sample()
        sid = (e.get("params") or {}).get("step_id")
        if sid and p.tl.exists(sid):
            p.select_step(sid)
        return s

    def new_entry(self, label=None):
        """記一筆：選樣品 → 樣品頁打開「新增步驟」（存了就自動記進日誌）。label：自我測試用。"""
        p = self.page
        if not p.lib or not p.lib.samples:
            self.fill("樣品頁還沒有樣品：先選樣品資料夾或從試算表匯入")
            return None
        if label is None and p.sample is not None:
            label = p.sample["label"]
        if label is None:
            return PickSample(self, [s["label"] for s in p.lib.samples])
        s = p.find(label)
        if s is None:
            return None
        if self.app.current is not p:
            self.app.segment.select(KEY)
        p.refresh_list(select=s["key"])
        if p.tree.exists(s["key"]):
            p.tree.selection_set(s["key"])
            p._on_pick_sample()
        return p.new_step()

    def import_old(self, answer=None):
        """每顆樣品記一筆舊紀錄（已經匯入過的不重複）。answer：自我測試用（不跳視窗）。"""
        p = self.page
        if not p.lib or not p.lib.samples:
            self.fill("樣品頁還沒有樣品")
            return 0
        pairs = [(s["label"], p.lib.preview(s)) for s in p.lib.samples]
        new = JL.import_entries(pairs, p.journal.all(), author=p.author())
        if not new:
            self.fill("舊資料都匯入過了")
            return 0
        if answer is None:
            answer = messagebox.askyesno(
                "匯入舊資料", f"把 {len(new)} 顆樣品的舊紀錄各記一筆到日誌？\n\n"
                            "‧ 以前每一步沒有日期，所以只用開始日期\n‧ 只寫 Sample Tracking 的「日誌」分頁，不會動工作表1\n"
                            "‧ 已經匯入過的不會重複", parent=self)
        if not answer:
            return 0
        for e in new:
            p.journal.add(e)
        self.fill(f"已加入 {len(new)} 筆舊紀錄")
        p.sync_journal(done=lambda m: self.winfo_exists() and self.fill(m))
        return len(new)


class PickSample(tk.Toplevel):
    """記一筆：先選樣品。"""

    def __init__(self, win, labels):
        super().__init__(win)
        self.win = win
        self.title("記一筆：選樣品")
        self.configure(bg=T.CARD, padx=16, pady=14)
        self.transient(win)
        tk.Label(self, text="要記哪一顆樣品？", bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold"), anchor="w").pack(fill="x")
        self.var = tk.StringVar(value=labels[-1] if labels else "")
        self.cb = ttk.Combobox(self, textvariable=self.var, values=labels, width=18)
        self.cb.pack(fill="x", pady=(6, 10))
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(fill="x")
        ttk.Button(bf, text="取消", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="下一步：新增步驟", style=f"{KEY}.Accent.TButton", command=self.ok).pack(side="right", padx=(0, 6))
        self.cb.focus_set()
        self.bind("<Return>", lambda e: self.ok())

    def ok(self):
        label = self.var.get().strip()
        self.destroy()
        return self.win.new_entry(label) if label else None
