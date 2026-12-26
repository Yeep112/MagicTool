"""研究日誌視窗（樣品頁「≣ 日誌」，或捷徑「Magic Tool 研究日誌」直接打開）。

依日期排的時間軸，跨所有樣品：每一步、狀態、結果、新樣品都是一筆（資料在 Sample Tracking 的「日誌」分頁，
這台電腦也存一份）。雙擊一筆 = 在樣品頁選那顆樣品、那一步。
  ＋ 記一筆        選樣品 → 打開「新增步驟」（存了就自動記一筆；contact 之前一定要有 marker）
  ↻ 同步           送出還沒送的、讀回別人記的
  ⇩ 匯入舊資料…    每顆樣品記一筆舊紀錄（每一步沒有日期，只用開始日期；只寫「日誌」分頁，不動工作表1）
  ✎ 寫筆記…        自由筆記：想法、組會、文獻（可以不屬於任何樣品，也可以掛好幾顆）；雙擊一筆筆記 = 修改 / 刪除
沒網路也能記：先存在這台電腦（journal_outbox.json），連上時再送。寫到一半每 8 秒自動暫存（drafts.py）。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from ..fab import journal_link as JL
from ..yeep_core import journal as J
from . import skin
from . import theme as T
from .drafts import DraftMixin, key_for
from .filehints import ask_open, attach
from .widgets import Flow, fit_label, fit_window

KEY = "Samples"
VIEWS = [("我的樣品", "mine"), ("全部使用者", "all")]
KINDS = [("全部種類", None), ("製程步驟", "step"), ("狀態 / 結果", "status"), ("自由筆記", "free"), ("舊資料", "import")]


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
        from .dialog_head import DialogHead
        DialogHead(self, "≣ 研究日誌", "Samples", sub="所有樣品的製程、蝕刻、結果，照日期排").pack(fill="x", pady=(0, T.px(8)))
        # 篩選全部一排（v0.119；窄的時候自動換行）。以前找、種類靠右一排，樣品、期間靠左另外一排
        fl = Flow(self, bg=T.BG, padx=10, pady=2)
        fl.pack(fill="x")
        g = fl.group()
        skin.icon_label(g, "search", bg=T.BG).pack(side="left", padx=(0, 3))
        self.find_var = tk.StringVar()
        ttk.Entry(g, textvariable=self.find_var, width=16).pack(side="left")
        self.find_var.trace_add("write", lambda *a: self.fill())
        g = fl.group()
        self.kind_var = tk.StringVar(value=KINDS[0][0])
        kb = ttk.Combobox(g, textvariable=self.kind_var, values=[v[0] for v in KINDS], state="readonly", width=10)
        kb.pack(side="left")
        kb.bind("<<ComboboxSelected>>", lambda e: self.fill())
        self.view_var = tk.StringVar(value=VIEWS[0][0])
        cb = ttk.Combobox(g, textvariable=self.view_var, values=[v[0] for v in VIEWS], state="readonly", width=10)
        cb.pack(side="left", padx=(6, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self.fill())
        g = fl.group()
        tk.Label(g, text="樣品", bg=T.BG, fg=T.TEXT, font=T.font(9)).pack(side="left", padx=(0, 4))
        self.sample_var = tk.StringVar()
        self.sample_cb = ttk.Combobox(g, textvariable=self.sample_var, values=[], width=10)
        self.sample_cb.pack(side="left")
        g = fl.group()
        tk.Label(g, text="期間", bg=T.BG, fg=T.TEXT, font=T.font(9)).pack(side="left", padx=(0, 4))
        self.period_var = tk.StringVar(value=JL.PERIODS[0])
        pc = ttk.Combobox(g, textvariable=self.period_var, values=JL.PERIODS, state="readonly", width=9)
        pc.pack(side="left")
        pc.bind("<<ComboboxSelected>>", lambda e: self.set_period(self.period_var.get()))
        g = fl.group()
        self.from_var, self.to_var = tk.StringVar(), tk.StringVar()
        ttk.Entry(g, textvariable=self.from_var, width=10).pack(side="left")
        tk.Label(g, text="～", bg=T.BG, fg=T.MUTED).pack(side="left", padx=2)
        ttk.Entry(g, textvariable=self.to_var, width=10).pack(side="left")
        g = fl.group()
        self.b_clear = ttk.Button(g, text="✕ 清除篩選", style=f"{KEY}.Small.TButton", command=self.clear_filters)
        self.b_clear.pack(side="left")
        self._period_lock = False
        self.sample_var.trace_add("write", lambda *a: self.fill())
        for v in (self.from_var, self.to_var):
            v.trace_add("write", lambda *a: self._dates_typed())
        fit_label(tk.Label(self, text="每一步、狀態、結果都會自動記一筆（時間、誰記的），存在 Sample Tracking 的「日誌」分頁；"
                                      "沒網路時先存在這台電腦，下次再送。雙擊一筆：到樣品頁的那一步；雙擊筆記：修改。"
                                      "「寫筆記…」：想法、組會、文獻。",
                           bg=T.BG, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(fill="x", pady=(4, 6))
        # ---- 下：狀態、按鈕（先排：視窗矮時不會被擠掉）
        bf = tk.Frame(self, bg=T.BG)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        self.b_sync = ttk.Button(bf, text="↻ 同步", style=f"{KEY}.Small.TButton", command=self.sync)
        self.b_sync.pack(side="right", padx=(0, 6))
        self.b_new = ttk.Button(bf, text="＋ 記一筆", style=f"{KEY}.Accent.TButton", command=self.new_entry)
        self.b_new.pack(side="right", padx=(0, 6))
        self.b_note = ttk.Button(bf, text="✎ 寫筆記…", style=f"{KEY}.Small.TButton", command=self.new_note)
        self.b_note.pack(side="right", padx=(0, 6))
        # 狀態、不常用的按鈕放上面一列（按鈕全部擠一列：最小視窗、字放大時會被切掉）
        bf2 = tk.Frame(self, bg=T.BG)
        bf2.pack(side="bottom", fill="x", pady=(6, 0))
        self.b_import = ttk.Button(bf2, text="⇩ 匯入舊資料…", style=f"{KEY}.Small.TButton", command=self.import_old)
        self.b_import.pack(side="right", anchor="n")
        self.b_etch = ttk.Button(bf2, text="⇣ 貼上蝕刻結果…", style=f"{KEY}.Small.TButton", command=self.paste_etch)
        self.b_etch.pack(side="right", anchor="n", padx=(0, 6))
        self.info = fit_label(tk.Label(bf2, text="", bg=T.BG, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
        self.info.pack(side="left", fill="x", expand=True, padx=(0, 8))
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
        from .widgets import tree_tools                    # v0.79：點欄位名稱排序（同一天裡面排）、Ctrl+C 複製
        tree_tools(self.tree)
        ys = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(mid, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        self._mid, self._empty = mid, None
        self.tree.tag_configure("day", font=T.font(10, "bold"))
        self.tree.tag_configure("draft", foreground=T.MUTED)
        self.tree.bind("<Double-1>", self.jump)
        self.tree.bind("<Return>", self.jump)
        self._restoring = False
        self.restore_filters()
        self.fill()
        self.after(300, self.sync)

    # ------------------------------------------------------------------ 篩選記下來（v0.55：關掉再開還在）
    def _state(self):
        st = getattr(self.page.app, "state", None)
        return st if isinstance(st, dict) else None

    def filters(self):
        """目前的篩選 → dict（「最近 7 天」這種記期間，下次打開重新算日期；自訂的記日期）。"""
        per = self.period_var.get()
        d = {"view": self.view_var.get(), "kind": self.kind_var.get(), "find": self.find_var.get(),
             "sample": self.sample_var.get(), "period": per}
        if per == "自訂":
            d.update({"from": self.from_var.get(), "to": self.to_var.get()})
        return d

    def restore_filters(self, d=None):
        st = self._state()
        d = d if d is not None else ((st or {}).get("journal_filters") or {})
        if not isinstance(d, dict) or not d:
            return
        self._restoring = True
        try:
            if d.get("view") in dict(VIEWS):
                self.view_var.set(d["view"])
            if d.get("kind") in dict(KINDS):
                self.kind_var.set(d["kind"])
            self.find_var.set(str(d.get("find") or ""))
            self.sample_var.set(str(d.get("sample") or ""))
            per = d.get("period") if d.get("period") in JL.PERIODS else JL.PERIODS[0]
            if per == "自訂":
                self._period_lock = True
                try:
                    self.from_var.set(str(d.get("from") or ""))
                    self.to_var.set(str(d.get("to") or ""))
                finally:
                    self._period_lock = False
                self.period_var.set(per)
            else:
                f, t = JL.period_range(per)
                self._period_lock = True
                try:
                    self.from_var.set(f)
                    self.to_var.set(t)
                finally:
                    self._period_lock = False
                self.period_var.set(per)
        finally:
            self._restoring = False

    def _save_filters(self):
        st = self._state()
        if st is None or self._restoring:
            return
        d = self.filters()
        if st.get("journal_filters") != d:
            st["journal_filters"] = d
            fn = getattr(self.page.app, "save_state_soon", None)
            if callable(fn):
                fn()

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
            es = [e for e in es if e.get("kind") in ("status", "result", "new_sample", "etch_result")]
        elif kind == "free":
            es = [e for e in es if e.get("kind") in J.FREE_KINDS]
        elif kind == "import":
            es = [e for e in es if e.get("kind") == "import"]
        es = JL.filter_entries(es, self.sample_var.get(), *self.date_range())
        q = self.find_var.get().strip().lower()
        if q:
            es = [e for e in es if q in " ".join([" ".join(e.get("samples") or []), e.get("raw") or "",
                                                  e.get("note") or "", JL.kind_label(e.get("kind")),
                                                  e.get("author") or "", " ".join(e.get("links") or []),
                                                  " ".join(e.get("files") or [])]).lower()]
        return es

    def date_range(self):
        """(從, 到)：看不懂的那一邊當作不限（訊息寫在下面）。"""
        f, t = JL.norm_date(self.from_var.get()), JL.norm_date(self.to_var.get())
        self._bad_date = f is None or t is None
        return f or "", t or ""

    def set_period(self, period):
        """選「最近 7 天」之類的 → 填好日期；「自訂」→ 日期留著讓你改。"""
        self.period_var.set(period)
        if period != "自訂":
            f, t = JL.period_range(period)
            self._period_lock = True
            try:
                self.from_var.set(f)
                self.to_var.set(t)
            finally:
                self._period_lock = False
        self.fill()

    def _dates_typed(self):
        if not self._period_lock:
            self.period_var.set("自訂" if (self.from_var.get().strip() or self.to_var.get().strip()) else JL.PERIODS[0])
            self.fill()

    def clear_filters(self):
        self._period_lock = True
        try:
            for v in (self.sample_var, self.from_var, self.to_var, self.find_var):
                v.set("")
            self.period_var.set(JL.PERIODS[0])
            self.kind_var.set(KINDS[0][0])
        finally:
            self._period_lock = False
        self.fill()

    def fill(self, msg=""):
        if not self.winfo_exists():
            return
        if getattr(self, "_restoring", True):          # 還在放回上次的篩選：放完再一次畫
            return
        self._save_filters()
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
        from .widgets import tree_resort                   # v0.79：照上次點的欄位排
        tree_resort(self.tree)
        self._show_empty(not days)
        labels = sorted({str(x) for e in self.page.journal.all() for x in e.get("samples") or []}, key=str.lower)
        if list(self.sample_cb.cget("values") or ()) != labels:
            self.sample_cb.configure(values=labels)
        jr = self.page.journal
        n_pend = len(jr.pending())
        bits = [f"{sum(len(v) for v in days.values())} 筆"]
        if n_pend:
            bits.append(f"{n_pend} 筆還沒送到試算表")
        if jr.last_sync:
            bits.append(f"上次同步 {jr.last_sync}")
        if not self.page.can_sync():
            bits.append("還沒有設定試算表的寫入方式，先存在這台電腦（樣品設定 → 樣品試算表）")
        if getattr(self, "_bad_date", False):
            bits.append("日期看不懂（例如 2026-12-01），先不限那一邊")
        self.info.configure(text="　·　".join(bits) + (f"\n{msg}" if msg else ""))

    def _show_empty(self, on):
        """一筆都沒有：說怎麼開始（以前是一大片空白）；有紀錄、只是篩選太嚴：說可以清掉篩選。"""
        if self._empty is not None:
            self._empty.destroy()
            self._empty = None
        if on:
            from .form import EmptyNote
            some = bool(self.page.journal.all())
            self._empty = EmptyNote(self._mid, "search" if some else "journal", "沒有符合篩選的紀錄" if some else "還沒有紀錄",
                                    "放寬上面的條件，或按「清除篩選」" if some else
                                    "在樣品頁新增步驟、改狀態、存結果，都會自動記一筆；想法、組會、文獻按「寫筆記…」", KEY)
            self._empty.place(relx=0.5, rely=0.5, anchor="center")

    # ------------------------------------------------------------------ 動作
    def sync(self):
        if not self.winfo_exists():
            return False
        self.info.configure(text="同步中…")
        ok = self.page.sync_journal(done=lambda m: self.winfo_exists() and self.fill(m))
        if not ok:
            self.fill()                                      # 上面那一行已經寫了還沒設定、存在哪裡（以前同一句話寫兩次）
        return ok

    def jump(self, event=None):
        sel = self.tree.selection()
        e = self.items.get(sel[0]) if sel else None
        if e and e.get("kind") in J.FREE_KINDS:            # 自由筆記：打開來改
            return NoteDialog(self, e)
        if e and e.get("kind") == "etch_result":           # v0.63 蝕刻結果：看整段（結果卡 ＋ 計算過程），可以複製
            return EtchResultView(self, e)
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

    def new_note(self, kind="idea", draft=None, draft_kind=None):
        """✎ 寫筆記：想法、組會、文獻。"""
        return NoteDialog(self, None, kind=kind, draft=draft, draft_kind=draft_kind)

    def save_note(self, entry):
        """存一筆筆記（先存在這台電腦，再背景送；沒網路下次再送）。回傳錯誤訊息（沒問題 → ""）。"""
        p = self.page
        try:
            p.journal.add(entry)
        except OSError as e:
            return f"存不進這台電腦：{e}"
        self.fill("已記下筆記" + ("" if p.can_sync() else "（先存在這台電腦）"))
        p.sync_journal(done=lambda m: self.winfo_exists() and self.fill(m))
        return ""

    def paste_etch(self):
        """⇣ 貼上蝕刻結果：從蝕刻紀錄表選一筆，結果卡（蝕刻率、有沒有蝕穿）＋計算過程附到那顆樣品的日誌。"""
        p = self.page
        if not p.lib or not p.lib.samples:
            self.fill("樣品頁還沒有樣品：先選樣品資料夾或從試算表匯入")
            return None
        df = etch_records(self.app)
        if df is None or not len(df):
            self.fill("還沒有蝕刻紀錄：先到蝕刻頁新增一筆（或打開紀錄檔）")
            return None
        return PickEtchDialog(self, df)

    def add_etch(self, sample, row):
        """把蝕刻紀錄表的一筆（row）記進 sample 的日誌。回傳 (日誌那一筆, 錯誤訊息)。"""
        from ..etching import store
        p = self.page
        inp, res = store.record_result(row)
        if inp is None:
            return None, f"這一筆算不出來（{res}）：舊格式的紀錄沒有存原始輸入"
        e = JL.etch_entry(sample, row, res, inp.material, user=p.cfg.get("user") or "", author=p.author())
        err = self.save_note(e)
        if err:
            return None, err
        self.fill(f"已把蝕刻紀錄 #{e['params'].get('record_no', '')} 的結果附到 {sample} 的日誌")
        return e, ""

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


def etch_records(app):
    """蝕刻頁目前的紀錄表（DataFrame）；蝕刻頁還沒讀過 → 讀本機 CSV。沒有 → None。"""
    import os
    from ..etching import store
    try:
        pg = app.page("Etching")
    except Exception:                                    # noqa: BLE001
        pg = None
    data = getattr(pg, "data", None)
    df = getattr(data, "df", None)
    if df is None and data is not None:
        try:
            path = data.csv_path()
            if path and os.path.exists(path):
                df = store.read_log(path)
        except Exception:                                # noqa: BLE001
            df = None
    return df


class PickEtchDialog(tk.Toplevel):
    """⇣ 貼上蝕刻結果：選樣品、選一筆蝕刻紀錄（最新的在上面）→ 附到日誌。"""

    def __init__(self, win, df):
        super().__init__(win)
        from ..etching.store import through_state
        from .widgets import fit_window
        self.win, self.page, self.df = win, win.page, df
        self.title("貼上蝕刻結果")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(win)
        fit_window(self, T.px(720), T.px(460), T.px_min(480), T.px_min(340))
        from .dialog_head import add_head
        add_head(self, "⇣ 貼上蝕刻結果", KEY)
        labels = [x["label"] for x in self.page.lib.samples]
        cur = win.sample_var.get().strip()
        if cur not in labels:
            cur = self.page.sample["label"] if self.page.sample else (labels[-1] if labels else "")
        bf = tk.Frame(self, bg=T.CARD)                      # 按鈕先排（視窗矮時不會被擠掉）
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="取消", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        self.ok_btn = ttk.Button(bf, text="附到日誌", style=f"{KEY}.Accent.TButton", command=self.ok)
        self.ok_btn.pack(side="right", padx=(0, 6))
        self.err = fit_label(tk.Label(bf, text="", bg=T.CARD, fg=T.ERROR, font=T.font(9), anchor="w", justify="left"))
        self.err.pack(side="left", fill="x", expand=True)
        top = tk.Frame(self, bg=T.CARD)
        top.pack(fill="x")
        tk.Label(top, text="附到哪一顆樣品", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold")).pack(side="left")
        self.sample_var = tk.StringVar(value=cur)
        self.cb = ttk.Combobox(top, textvariable=self.sample_var, values=labels, width=14)
        self.cb.pack(side="left", padx=(6, 0))
        fit_label(tk.Label(self, text="選一筆蝕刻紀錄（最新的在上面；⚠ = 已蝕穿）：會附上結果卡（蝕刻率、有沒有蝕穿 / 吃穿多少、選擇比）"
                                      "和整段計算過程。", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                           justify="left")).pack(fill="x", pady=(6, 4))
        tf = tk.Frame(self, bg=T.CARD)
        tf.pack(fill="both", expand=True)
        tf.rowconfigure(0, weight=1)
        tf.columnconfigure(0, weight=1)
        cols = (("no", "#", 44), ("st", "蝕穿", 40), ("date", "日期", 130), ("mat", "材料", 60), ("r", "蝕刻率 (nm/s)", 100),
                ("recipe", "配方", 220))
        self.tree = ttk.Treeview(tf, columns=[c for c, _, _ in cols], show="headings", selectmode="browse", height=6)
        for c, t, w in cols:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), anchor="w", stretch=c == "recipe")
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        self.rows = {}
        rows = list(df.iterrows())
        for _i, r in reversed(rows):
            try:
                iid = str(int(r.get("#")))
            except (TypeError, ValueError):
                continue
            st = through_state(r)
            v = r.get("R_hBN(nm/sec)")
            try:
                rv = f"{'≥ ' if st == 'through' else ''}{float(v):.4g}"
            except (TypeError, ValueError):
                rv = ""
            self.tree.insert("", "end", iid=iid, values=(
                iid, {"through": "⚠", "ok": "✓"}.get(st, ""), str(r.get("DateTime", "") or ""),
                str(r.get("Material", "") or ""), rv,
                " ".join(str(r.get(k, "") or "") for k in ("Method", "Gas", "Power", "Pressure")).strip()))
            self.rows[iid] = r
        kids = self.tree.get_children()
        if kids:
            self.tree.selection_set(kids[0])
            self.tree.see(kids[0])
        self.tree.bind("<Double-1>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.destroy())

    def ok(self, iid=None):
        sel = [iid] if iid else list(self.tree.selection())
        sample = self.sample_var.get().strip()
        if not sample:
            self.err.configure(text="先選要附到哪一顆樣品")
            return None
        if not sel or sel[0] not in self.rows:
            self.err.configure(text="先選一筆蝕刻紀錄")
            return None
        e, err = self.win.add_etch(sample, self.rows[sel[0]])
        if err:
            self.err.configure(text=err)
            return None
        self.destroy()
        return e


class EtchResultView(tk.Toplevel):
    """日誌裡的「蝕刻結果」：整段文字（結果卡 ＋ 計算方法與過程），可以複製。"""

    def __init__(self, win, e):
        super().__init__(win)
        from .widgets import fit_window
        self.title("蝕刻結果　" + "、".join(e.get("samples") or []))
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(win)
        fit_window(self, T.px(620), T.px(520), T.px_min(420), T.px_min(320))
        from .dialog_head import add_head
        add_head(self, "⚗ 蝕刻結果", KEY, sub="、".join(e.get("samples") or []))
        self.text_ = str(e.get("note") or e.get("raw") or "")
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="⧉ 複製", style=f"{KEY}.Small.TButton", command=self.copy).pack(side="right", padx=(0, 6))
        tf = tk.Frame(self, bg=T.CARD)
        tf.pack(fill="both", expand=True)
        ys = ttk.Scrollbar(tf, orient="vertical")
        ys.pack(side="right", fill="y")
        self.text = tk.Text(tf, wrap="word", font=T.font(9), bg=T.TEXT_BG, fg=T.TEXT, bd=0, padx=8, pady=6,
                            highlightthickness=1, highlightbackground=T.BORDER, yscrollcommand=ys.set)
        self.text.pack(side="left", fill="both", expand=True)
        ys.configure(command=self.text.yview)
        self.text.insert("1.0", self.text_)
        self.text.configure(state="disabled")
        self.bind("<Escape>", lambda ev: self.destroy())

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.text_)
        return self.text_


class PickSample(tk.Toplevel):
    """記一筆：先選樣品。"""

    def __init__(self, win, labels):
        super().__init__(win)
        self.win = win
        self.title("記一筆：選樣品")
        self.configure(bg=T.CARD, padx=16, pady=14)
        self.transient(win)
        from .dialog_head import add_head
        add_head(self, "＋ 記一筆", KEY, sub="哪一顆樣品？")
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


class NoteDialog(DraftMixin, tk.Toplevel):
    """自由筆記：想法、組會、文獻。old = 要改的那一筆（None = 新的）。"""

    def __init__(self, win, old=None, kind="idea", draft=None, draft_kind=None):
        super().__init__(win)
        self.win, self.page, self.old = win, win.page, old
        self.title("寫筆記" if old is None else "修改筆記")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(win)
        fit_window(self, T.px(620), T.px(560), T.px_min(440), T.px_min(440))      # v0.120：多了標題列，最小高度跟著加
        from .dialog_head import add_head
        add_head(self, "✎ 寫筆記" if old is None else "✎ 修改筆記", KEY, sub="想法、組會、文獻")
        names = [J.FREE_KINDS[k] for k in JL.NOTE_KINDS]
        k0 = (old or {}).get("kind") or kind
        self.kind_var = tk.StringVar(value=J.FREE_KINDS.get(k0, names[0]))
        self.time_var = tk.StringVar(value=(old or {}).get("time") or J.now_text())
        self.samples_var = tk.StringVar(value=J.SAMPLE_SEP.join((old or {}).get("samples") or []))
        self.title_var = tk.StringVar(value=(old or {}).get("raw") or "")
        self.links_var = tk.StringVar(value=" ".join((old or {}).get("links") or []))
        # ---- 下：按鈕（先排：視窗矮時不會被擠掉）
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bf, text="取消", style=f"{KEY}.Ghost.TButton", command=self.cancel).pack(side="right")
        ttk.Button(bf, text="儲存", style=f"{KEY}.Accent.TButton", command=self.save).pack(side="right", padx=(0, 6))
        if old is not None:
            ttk.Button(bf, text="刪除這筆筆記", style=f"{KEY}.Danger.TButton", command=self.delete).pack(side="left")
        self.err = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.ERROR, font=T.font(9), anchor="w", justify="left"))
        self.err.pack(side="bottom", fill="x", pady=(6, 0))
        # ---- 上：種類、時間、樣品、標題、連結
        g = tk.Frame(self, bg=T.CARD)
        g.pack(fill="x")
        g.columnconfigure(1, weight=1)

        def lab(r, text):
            tk.Label(g, text=text, bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w").grid(
                row=r, column=0, sticky="w", padx=(0, 8), pady=2)
        lab(0, "種類")
        row0 = tk.Frame(g, bg=T.CARD)
        row0.grid(row=0, column=1, sticky="ew", pady=2)
        self.kind_cb = ttk.Combobox(row0, textvariable=self.kind_var, values=names, state="readonly", width=6)
        self.kind_cb.pack(side="left")
        self.kind_cb.bind("<<ComboboxSelected>>", lambda e: self._kind_hint())
        tk.Label(row0, text="時間", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold")).pack(side="left", padx=(12, 6))
        ttk.Entry(row0, textvariable=self.time_var, width=16).pack(side="left")
        lab(1, "樣品")
        ttk.Entry(g, textvariable=self.samples_var).grid(row=1, column=1, sticky="ew", pady=2)
        lab(2, "標題")
        ttk.Entry(g, textvariable=self.title_var).grid(row=2, column=1, sticky="ew", pady=2)
        lab(3, "連結")
        ttk.Entry(g, textvariable=self.links_var).grid(row=3, column=1, sticky="ew", pady=2)
        lab(4, "檔案")
        ff = tk.Frame(g, bg=T.CARD)
        ff.grid(row=4, column=1, sticky="ew", pady=2)
        ff.columnconfigure(0, weight=1)
        self.files = list((old or {}).get("files") or [])
        self.file_list = tk.Listbox(ff, height=2, activestyle="none", font=T.font(9), relief="flat", bd=0, highlightthickness=1, highlightbackground=T.LINE,
                                    exportselection=False)
        fs = ttk.Scrollbar(ff, orient="vertical", command=self.file_list.yview)
        self.file_list.configure(yscrollcommand=fs.set)
        self.file_list.grid(row=0, column=0, rowspan=2, sticky="nsew")
        fs.grid(row=0, column=1, rowspan=2, sticky="ns")
        self.b_attach = ttk.Button(ff, text="＋ 附加檔案…", style=f"{KEY}.Small.TButton", command=self.add_files)
        self.b_attach.grid(row=0, column=2, sticky="ew", padx=(6, 0))
        attach(self.b_attach, "journal_files")
        self.b_unattach = ttk.Button(ff, text="移除檔案", style=f"{KEY}.Small.TButton", command=self.remove_file)
        self.b_unattach.grid(row=1, column=2, sticky="ew", padx=(6, 0))
        self.file_list.bind("<Double-1>", lambda e: self.open_file())
        self._fill_files()
        self.hint = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"))
        self.hint.pack(fill="x", pady=(2, 6))
        # ---- 中：內容（可以捲動）
        mid = tk.Frame(self, bg=T.CARD)
        mid.pack(fill="both", expand=True)
        mid.rowconfigure(0, weight=1)
        mid.columnconfigure(0, weight=1)
        self.text = tk.Text(mid, height=4, wrap="word", font=T.font(10), bg=T.FIELD, fg=T.TEXT, insertbackground=T.TEXT, relief="flat", bd=0, highlightthickness=1, highlightbackground=T.LINE, padx=6, pady=4, undo=True)
        ys = ttk.Scrollbar(mid, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=ys.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        self.text.insert("1.0", (old or {}).get("note") or "")
        self._kind_hint()
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Control-Return>", lambda e: self.save())
        self.start_draft(self.page.app, draft_kind)
        if draft:
            self.apply_draft(draft)
            self.err.configure(text="已放回自動暫存的內容：確認沒問題後按「儲存」", fg=T.SUCCESS)
        self.text.focus_set()

    # ---- 欄位
    def kind(self):
        rev = {v: k for k, v in J.FREE_KINDS.items()}
        return rev.get(self.kind_var.get(), "")

    def _kind_hint(self):
        k = self.kind()
        tip = {"idea": "想法：可以不填樣品；之後想做的實驗、看到的現象都可以記",
               "meeting": "組會：樣品可以填好幾顆（例如 150、151）；內容寫討論和決定",
               "literature": "文獻：標題寫論文名稱 / 作者，連結貼 DOI 或網址（好幾個用空白分開）"}.get(k, "")
        self.hint.configure(text=tip + "。Ctrl+Enter 儲存。")

    def values(self):
        return dict(kind=self.kind(), title=self.title_var.get(), body=self.text.get("1.0", "end-1c"),
                    samples=JL.split_list(self.samples_var.get()), links=JL.split_list(self.links_var.get(), links=True),
                    time=self.time_var.get(), files=list(self.files))

    # ---- 附加檔案（只存同步資料夾裡的相對路徑）
    def base(self):
        return JL.sync_base(self.page.cfg.get("root") or "")

    def _fill_files(self):
        self.file_list.delete(0, "end")
        for f in self.files:
            self.file_list.insert("end", f)

    def add_files(self, paths=None):
        """paths：自我測試用（不跳開檔視窗）。回傳加了幾個。"""
        base = self.base()
        if not base:
            self.err.configure(text="先在樣品頁選「樣品根目錄」（Synology 同步資料夾），附件才知道從哪裡算", fg=T.ERROR)
            return 0
        if paths is None:
            paths = ask_open("journal_files", self, "附加檔案", initialdir=self.page.cfg.get("root") or None)
        outside, n = [], 0
        for p in paths or ():
            rel = JL.to_rel(p, base)
            if rel is None:
                outside.append(os.path.basename(str(p)))
            elif rel not in self.files:
                self.files.append(rel)
                n += 1
        self._fill_files()
        if outside:
            self.err._tip_text = f"同步資料夾：{base}"            # 路徑很長、不能換行：放在滑鼠停上去的說明
            self.err.configure(text=f"{len(outside)} 個檔案不在同步資料夾裡，別台電腦打不開，沒有附上："
                                    f"{'、'.join(outside[:3])}{'…' if len(outside) > 3 else ''}。先搬進同步資料夾再附", fg=T.ERROR)
        elif n:
            self.err.configure(text=f"附上 {n} 個檔案（只記相對位置，檔案本身不會被複製）", fg=T.SUCCESS)
        return n

    def remove_file(self):
        sel = self.file_list.curselection()
        if not sel:
            self.err.configure(text="先在清單點一下要移除的檔案", fg=T.MUTED)
            return False
        del self.files[sel[0]]
        self._fill_files()
        return True

    def open_file(self, i=None, run=True):
        """雙擊附件：用電腦預設的程式打開。run=False：只回傳完整路徑（自我測試）。"""
        if i is None:
            sel = self.file_list.curselection()
            i = sel[0] if sel else None
        if i is None or i >= len(self.files):
            return ""
        path = JL.to_abs(self.files[i], self.base())
        if not os.path.exists(path):
            self.err.configure(text=f"這台電腦找不到「{os.path.basename(path)}」（同步資料夾還沒同步完，或檔案被搬走了）", fg=T.ERROR)
            return ""
        if run:
            try:
                if os.name == "nt":
                    os.startfile(path)                     # noqa: S606
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", path])
                else:
                    subprocess.Popen(["xdg-open", path])
            except Exception as e:
                self.err.configure(text=f"打不開：{e}", fg=T.ERROR)
        return path

    # ---- 自動暫存（drafts.py）
    def draft_key(self):
        return key_for("jnote", (self.old or {}).get("id") or "new")

    def draft_meta(self):
        return {"dialog": "journal_note", "title": self.title(), "old_id": (self.old or {}).get("id") or "",
                "notes_len": len(self.text.get("1.0", "end-1c"))}

    def draft_payload(self):
        return {"kind": self.kind_var.get(), "time": self.time_var.get(), "samples": self.samples_var.get(),
                "title": self.title_var.get(), "links": self.links_var.get(), "body": self.text.get("1.0", "end-1c"),
                "files": list(self.files)}

    def apply_draft(self, p):
        for var, k in ((self.kind_var, "kind"), (self.time_var, "time"), (self.samples_var, "samples"),
                       (self.title_var, "title"), (self.links_var, "links")):
            if p.get(k) is not None:
                var.set(p[k])
        self.text.delete("1.0", "end")
        self.text.insert("1.0", p.get("body") or "")
        if isinstance(p.get("files"), list):
            self.files = [str(x) for x in p["files"]]
            self._fill_files()
        self._kind_hint()

    # ---- 動作
    def save(self):
        v = self.values()
        msg = JL.check_note(v["kind"], v["title"], v["body"], v["time"])
        if msg:
            self.err.configure(text=msg, fg=T.ERROR)
            return None
        p = self.page
        if self.old is None:
            e = JL.note_entry(v["kind"], v["title"], v["body"], v["samples"], v["links"], v["time"],
                              user=p.cfg.get("user") or "", author=p.author(), files=v["files"])
        else:
            e = J.edit(self.old, author=p.author(), **JL.note_changes(v["kind"], v["title"], v["body"], v["samples"],
                                                                     v["links"], v["time"], v["files"]))
        err = self.win.save_note(e)
        if err:
            self.err.configure(text=err, fg=T.ERROR)
            return None
        self.clear_draft()
        self.destroy()
        return e

    def delete(self, confirm=True):
        if self.old is None:
            return None
        if confirm and not messagebox.askyesno("刪除筆記", "刪除這筆筆記？\n（日誌只新增不改舊的：會記一筆「刪除」，試算表上舊的那一列還在）",
                                               parent=self):
            return None
        e = J.delete(self.old, author=self.page.author())
        err = self.win.save_note(e)
        if err:
            self.err.configure(text=err, fg=T.ERROR)
            return None
        self.clear_draft()
        self.destroy()
        return e

    def cancel(self, confirm=True):
        if confirm and self.draft_dirty() and not messagebox.askyesno(
                "取消", "筆記改過還沒儲存，要放棄這些修改嗎？", parent=self):
            return False
        self.clear_draft()
        self.destroy()
        return True
