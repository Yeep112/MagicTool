"""中欄上方（Etching）：蝕刻紀錄表 ＋「新增紀錄」精靈（etch_wizard：流程示意圖、量法、即時結果）。

舊格式（v1，20 欄）的紀錄會顯示提示列，可以先升級（會先備份）；或第一次寫入新紀錄時再升級。
"""
from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..core import settings as S
from ..etching import gsync, store
from . import skin as K
from . import theme as T
from .widgets import WrapRow, fit_label, fit_window, tknum

# v0.123：速率搬到前面（以前在第 12 欄，要往右捲才看得到數字）；日期不寫秒、年份兩位
COLS = [("#", "#", 34, "e"), ("Etched through", "蝕穿", 38, "center"),
        ("R_hBN(nm/sec)", "R_材料", 62, "e"), ("σ R_material (nm/sec)", "±", 54, "e"),
        ("DateTime", "日期", 112, "w"), ("Material", "材料", 56, "w"), ("_sample", "樣品", 52, "w"),
        ("Etch steps (s)", "時間 (s)", 66, "e"), ("Line width (nm)", "線寬", 52, "e"),
        ("Method", "機台", 62, "w"), ("Gas", "氣體", 70, "w"), ("Power", "功率", 110, "w"), ("Pressure", "壓力", 62, "w"),
        ("R_SiO2(nm/sec)", "R_SiO2", 64, "e"), ("OM after", "OM", 36, "center"),
        ("Name", "操作者", 64, "w")]
SOURCES = ["本機 CSV", "Google Sheet", "範例資料（唯讀）"]
FILTER_HINT = "篩選：輸入 ICP、SF6、60W… 多個條件用空白分開；沒選任何列 = 畫篩選後的全部"


def short_time(v):
    """「2026-11-02 09:00:00」→「26-11-02 09:00」（清單用；照字排序還是照時間）。不是這種格式就原樣。"""
    import re
    m = re.match(r"^\d\d(\d\d-\d\d-\d\d[ T]\d\d:\d\d)(:\d\d(\.\d+)?)?$", str(v).strip())
    return m.group(1).replace("T", " ") if m else v


def short_err(v):
    """「±」那一欄：兩位有效數字；很小的寫到小數第 4 位就好（v0.126：0.00038 以前放不下，看起來變成 0.0003）。完整的在「∑ 計算過程」。"""
    if not v or abs(v) >= 0.001:
        return f"{v:.2g}"
    return f"{v:.4f}" if abs(v) >= 0.00005 else "<0.0001"


class RecordsPanel(tk.Frame):
    def __init__(self, parent, page):
        super().__init__(parent, bg=T.CARD)
        self.page = page
        self.app = page.app
        key = page.inst.key
        self.key = key
        self.df = None
        self._gen = 0
        a = T.accent(key)

        from .canvas_bars import ButtonFlow, SectionHead        # v0.99：標題列、第二排按鈕各畫成一張（16 個元件 → 2 個）
        head = self.head = SectionHead(self, "蝕刻紀錄", "☰", a["main"])
        head.pack(fill="x")
        from .help_cards import help_button
        # v0.122：「↻」「☁ 同步」和資料來源有關，放到標題右邊一起畫（少 2 個元件，按鈕列也不會多一行）
        head.add(ttk.Button(head, text="↻", width=3, style=f"{key}.Small.TButton", command=self.reload))
        from .params_panel import Tooltip
        sync_b = head.add(ttk.Button(head, text="☁ 同步", style=f"{key}.Small.TButton", command=self.sync_dialog))
        Tooltip(sync_b, "☁ 同步：比對本機 CSV 和 Google Sheet：把 Google Sheet 的舊紀錄加到本機，或把本機的紀錄補上傳")
        sync_b._has_tip = True
        head.add(help_button(head, page.app, key))
        self.count = head.chip

        bar = WrapRow(self, bg=T.CARD, padx=6)                     # 欄位窄的時候自動換行（按鈕不會被擠扁）
        bar.pack(fill="x", pady=(8, 4))
        bar.add(ttk.Button(bar, text="＋ 新增紀錄", style=f"{key}.Accent.TButton", command=self.new_record))
        self.source_var = tk.StringVar(value=SOURCES[0])
        cb = ttk.Combobox(bar, textvariable=self.source_var, values=SOURCES, state="readonly", width=15)      # v0.116：放得下「範例資料（唯讀）」
        self.source_cb = cb                                   # 說明卡片的「帶我走一次」要指這個
        bar.add(cb)
        cb.bind("<<ComboboxSelected>>", lambda e: self.reload())
        bar2 = self.bar2 = ButtonFlow(self, bg=T.CARD)
        bar2.pack(fill="x", pady=(0, 4))
        # 常用的按鈕放外面；不常用的收進「⋯ 更多」：中間欄很矮的小螢幕（1024×768）按鈕列不會變三行、把表格擠沒
        for text, cmd, tip in (("✎ 修改", self.edit_selected, "修改選取的那一筆（也可以在表格上雙擊）；修改前的值會留在修改歷史"),
                               ("⌫ 刪除", self.delete_selected, "刪除選取的紀錄；刪掉的紀錄會留在修改歷史，可以還原"),
                               ("∑ 計算過程", self.show_methods, "選取那一筆的每個算法：示意圖、代入數字的計算過程、"
                                                                "吃穿和剩餘時間（計算過程預設收起來，點一下展開）"),
                               ("▨ OM", self.show_om, "看選取那一筆的蝕刻前 / 後 OM 照片"),
                               ("▮ 速率總表", self.show_rates, "配方速率總表：每個配方 × 材料最近幾筆的平均蝕刻率；"
                                                              "⚠ = 最近一筆要注意；點一格看歷史和管制圖")):
            b = ttk.Button(bar2, text=text, style=f"{key}.Small.TButton", command=cmd)
            Tooltip(b, f"{text}：{tip}")
            b._has_tip = True
            bar2.add(b)               # 窄的時候只換行、不縮成圖示：縮成圖示會和旁邊自動換行的文字互相牽動，Mac 小螢幕切到這頁會卡住
        self.more_btn = ttk.Button(bar2, text="⋯ 更多", style=f"{key}.Small.TButton", command=self.more_menu)
        Tooltip(self.more_btn, "⋯ 更多：＃ 填樣品編號（選好幾筆一起填）、◷ 修改歷史（可以還原）、複製條件（用選取那一筆的條件開新紀錄）、匯出 Excel")
        self.more_btn._has_tip = True
        bar2.add(self.more_btn)

        # v0.52：路徑只顯示一行（太長就把中間縮成「…」，完整的放在滑鼠提示）。以前會換行，路徑越長佔越多行，
        # 小視窗時把下面的搜尋列擠掉（路徑長短每台電腦不一樣，雲端排版測試時過時不過）
        self.path_lab = tk.Label(self, text="", bg=T.CHIP, fg=T.MUTED, font=T.font(9), anchor="w", justify="left",
                                 padx=8, pady=3, width=1)
        self.path_lab.pack(fill="x", pady=(0, 4))
        self._path_parts = ("", "")
        self.path_lab.bind("<Configure>", lambda e: self._elide_path(), add="+")
        self.banner = tk.Frame(self, bg=T.WARN_BG, padx=8, pady=4)
        self.banner_lab = fit_label(tk.Label(self.banner, text="", bg=T.WARN_BG, fg=T.WARN_FG, font=T.font(9),
                                             anchor="w", justify="left", wraplength=T.px(330)))
        self.banner_lab.pack(side="left", fill="x", expand=True)
        ttk.Button(self.banner, text="備份並升級", style=f"{key}.Small.TButton", command=self.upgrade).pack(side="right")

        ff = tk.Frame(self, bg=T.CARD)
        ff.pack(fill="x", pady=(0, 4))
        K.icon_label(ff, "search").pack(side="left", padx=(0, 4))
        self.filter_var = tk.StringVar()
        self.filter_entry = ttk.Entry(ff, textvariable=self.filter_var)
        self.filter_entry.pack(side="left", fill="x", expand=True)
        Tooltip(self.filter_entry, FILTER_HINT)               # 說明放在滑鼠停上去（小螢幕少佔一行，表格才有空間）
        self.filter_var.trace_add("write", lambda *a: self._schedule_filter())
        self._filter_job = None


        tf = tk.Frame(self, bg=T.CARD)
        tf.pack(fill="both", expand=True, pady=(4, 0))
        self.tree = ttk.Treeview(tf, columns=[c[0] for c in COLS], show="headings", selectmode="extended",
                                 style=f"{key}.Treeview")
        for c, title, w, anchor in COLS:
            self.tree.heading(c, text=title)
            self.tree.column(c, width=T.px(w), anchor=anchor, stretch=False)
        from .widgets import tree_tools                    # v0.79：點欄位名稱排序、Ctrl+C 複製
        tree_tools(self.tree, lambda n: self.page.app.status(f"已複製 {n} 列（可以貼到 Excel）", "ok"))
        self.tree.tag_configure("through", foreground=T.WARNING)      # v0.63：蝕穿的那幾筆（速率只是下限）
        from .list_thumbs import ListThumbs                # v0.114：每一筆前面一條橫條 = 蝕刻速率（最快的那一筆 = 滿格）
        self._speed = {}
        self.thumbs = ListThumbs(self.app, self.tree, key, self._thumb, sig=lambda i: self._speed.get(i), local=True)
        self.tree.heading("#0", text="速率")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tf, orient="horizontal")
        self.tree.configure(yscrollcommand=sb.set)
        from .widgets import LazyColumns                    # v0.122：捲到畫面外的欄位不畫（16 欄只看得到 6 欄）
        self.lazy = LazyColumns(self.tree, hsb)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tf.rowconfigure(0, weight=1)
        tf.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.page.on_selection())
        from .widgets import EmptyHint                     # v0.40：空的時候給一句引導
        self._list_hint = EmptyHint(self.tree, "還沒有蝕刻紀錄")
        self.tree.bind("<Control-a>", lambda e: (self.tree.selection_set(self.tree.get_children()), "break")[1])
        self.tree.bind("<Escape>", lambda e: self.tree.selection_remove(self.tree.selection()))
        self.tree.bind("<Double-1>", lambda e: self.edit_selected() if self.tree.identify_row(e.y) else None)
        self.tree.bind("<Delete>", lambda e: self.delete_selected())
        if sys.platform == "darwin":                                  # Mac 鍵盤的 delete 鍵 = BackSpace
            self.tree.bind("<BackSpace>", lambda e: self.delete_selected())
            self.tree.bind("<Command-a>", lambda e: (self.tree.selection_set(self.tree.get_children()), "break")[1])

    # ------------------------------------------------------------------ 讀取
    def csv_path(self):
        return S.etching_csv(self.app.settings)

    def demo_path(self):
        return S.data_dir() / "demo" / "Etching" / "etch_rate_log.csv"

    def source_path(self):
        src = self.source_var.get()
        if src == SOURCES[1]:
            return "Google Sheet"
        if src == SOURCES[2]:
            return str(self.demo_path())
        return str(self.csv_path())

    def path_row(self):
        """路徑那一行連同下面的間距佔多高（收起來的時候也回傳它本來的高度：算「放不放得下」要用固定的數字，才不會收了又放）。"""
        return self.path_lab.winfo_reqheight() + 4

    def short_mode(self, on):
        """小螢幕、表格看不到幾筆的時候（v0.111.0）：路徑那一行收起來，把位置讓給表格；
        完整的路徑改放在「資料來源」下拉的滑鼠提示。on=False 放回來。有變才動。"""
        on = bool(on)
        if on == getattr(self, "_short", False):
            return False
        self._short = on
        if on:
            self.path_lab.pack_forget()
            self.source_cb._tip_text = "資料來源：" + "".join(self._path_parts)
        else:
            self.path_lab.pack(fill="x", pady=(0, 4), after=self.bar2)
            self.source_cb._tip_text = None
        return True

    def set_path(self, head, path):
        """上面那一行：「CSV：<路徑>」。一行放不下就把路徑中間縮成「…」（完整的在滑鼠提示）。"""
        self._path_parts = (str(head), str(path))
        self.path_lab._tip_text = f"{head}{path}"
        if getattr(self, "_short", False):
            self.source_cb._tip_text = f"資料來源：{head}{path}"
        self._elide_path()
        return self.path_lab.cget("text")

    def _elide_path(self):
        import tkinter.font as tkfont
        head, path = getattr(self, "_path_parts", ("", ""))
        full = head + path
        try:
            w = self.path_lab.winfo_width() - 2 * int(tknum(self.path_lab.cget("padx"))) - 4
            f = tkfont.Font(root=self.path_lab, font=self.path_lab.cget("font"))
        except (tk.TclError, ValueError):
            return
        if w <= 20 or f.measure(full) <= w:
            text = full
        else:
            lo, hi = 0, len(path)                         # 留多少個路徑最後面的字
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if f.measure(head + "…" + path[len(path) - mid:]) <= w:
                    lo = mid
                else:
                    hi = mid - 1
            text = head + "…" + path[len(path) - lo:] if lo else head + "…"
        if text != self.path_lab.cget("text"):
            self.path_lab.configure(text=text)

    def reload(self, select_last=False, select_id=None):
        self._gen += 1
        gen = self._gen
        src = self.source_var.get()
        settings = self.app.settings
        et = settings.get("etching", {})
        demo = self.demo_path()
        if src == SOURCES[1]:
            self.set_path("Google Sheet：", store.parse_sheet_key(et.get('gsheet_key', '')) or '（未設定）')
        elif src == SOURCES[2]:
            self.set_path("範例（合成資料，唯讀）：", str(demo))
        else:
            self.set_path("CSV：", str(self.csv_path()))
        self.count.set("讀取中…", fg=T.WARNING)

        def work():
            try:
                if src == SOURCES[1]:
                    df, how = gsync.read(settings)
                    label = f"Google Sheet（{how}{'' if gsync.can_write(settings) else '，唯讀'}）：" \
                        f"{store.parse_sheet_key(et.get('gsheet_key', '')) or '（未設定）'}"
                    head_ = label.split("：", 1)[0] + "："
                    self.app.post(("call", lambda: gen == self._gen and self.path_lab.winfo_exists()
                                   and self.set_path(head_, label[len(head_):])))
                elif src == SOURCES[2]:
                    from ..etching.store import file_schema
                    if file_schema(demo) != "v2":
                        from ..testdata import etching_csv_v2
                        etching_csv_v2(str(demo))
                    df = store.read_log(demo)
                else:
                    df = store.read_log(self.csv_path())
                self.app.post(("records", (self, gen, df, None, select_id or select_last)))
            except Exception as e:
                self.app.post(("records", (self, gen, None, str(e), select_id or select_last)))
        self.app.submit(work)

    def on_records(self, gen, df, error, select_last):
        if gen != self._gen:
            return
        if error:
            self.count.set("讀取失敗", fg=T.ERROR)
            self.app.status(f"讀取紀錄失敗：{error}", "error")
            self.df = None
            self.populate()
            return
        self.df = df
        self._update_banner()
        self.populate()
        if isinstance(select_last, (list, tuple)) and len(df):  # v0.102：選好幾筆（樣品頁帶過來的）
            hit = [str(int(n)) for n in df[df["Record ID"].astype(str).isin(list(select_last))]["#"]]
            hit = [i for i in hit if self.tree.exists(i)]
            if hit:
                self.tree.selection_set(hit)
                self.tree.see(hit[-1])
        elif isinstance(select_last, str) and len(df):          # 選 Record ID 那一筆
            hit = df[df["Record ID"].astype(str) == select_last]
            if len(hit):
                iid = str(int(hit["#"].iloc[0]))
                if self.tree.exists(iid):
                    self.tree.selection_set([iid])
                    self.tree.see(iid)
        elif select_last and len(df):
            last = str(int(df["#"].iloc[-1]))
            if self.tree.exists(last):
                self.tree.selection_set([last])
                self.tree.see(last)

    def _update_banner(self):
        v1 = self.source_var.get() == SOURCES[0] and store.file_schema(self.csv_path()) == "v1"   # 0.2 的格式會自動補欄位
        if v1:
            self.banner_lab.configure(text="這份紀錄是舊格式（20 欄）。可以照常檢視；寫入新紀錄前會先備份、"
                                           "再把新欄位加在最後面（舊欄位與 Google Sheet 對應不變）。")
            self.banner.pack(fill="x", pady=(0, 4), after=self.path_lab if self.path_lab.winfo_manager() else self.bar2)
        else:
            self.banner.pack_forget()

    def upgrade(self):
        path = self.csv_path()
        if not messagebox.askyesno("升級紀錄檔", f"先備份，再把新欄位加在最後面？\n\n{path}", parent=self):
            return
        try:
            backup = store.upgrade_file(path)
        except OSError as e:
            messagebox.showerror("升級紀錄檔", f"失敗（檔案是不是被 Excel 開著？）：{e}", parent=self)
            return
        self.app.status(f"已升級；舊檔備份在 {backup}", "ok", open_path=os.path.dirname(str(path)))
        self.reload()

    def filtered(self):
        if self.df is None:
            return None
        q = self.filter_var.get().strip().lower()
        if not q:
            return self.df
        cols = ["DateTime", "Method", "Power", "Bias", "Pressure", "Gas", "Type", "Name"]
        blob = (self.df[cols].astype(str).agg(" ".join, axis=1) + " " + self.df.apply(store.sample_text, axis=1)).str.lower()
        mask = blob.apply(lambda s: all(t in s for t in q.split()))
        return self.df[mask]

    def populate(self):
        keep = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        df = self.filtered()
        self._read_rates(df)
        if df is None:
            self.count.set("沒有紀錄", fg=T.MUTED)
            self.page.on_selection()
            return
        from ..etching.store import through_state
        for _, r in df.iterrows():
            vals = []
            state = through_state(r)                     # v0.63：每一筆前面 ✓ 沒穿 / ⚠ 已穿（速率寫「≥」= 只是下限）
            for c, *_ in COLS:
                v = r.get(c, "")
                if c == "_sample":
                    v = store.sample_text(r)
                elif c == "Etched through":
                    v = {"through": "⚠", "ok": "✓"}.get(state, "")
                elif c == "R_hBN(nm/sec)" and state == "through" and isinstance(v, float) and v == v:
                    v = f"≥ {v:.4g}"
                elif c == "DateTime":
                    v = short_time(v)
                elif c == "OM after":
                    v = "◙" if (str(r.get("OM before", "")).strip() or str(v).strip()) else ""
                elif c.startswith("σ") and isinstance(v, float) and v == v:
                    v = short_err(v)
                elif isinstance(v, float):
                    v = "" if v != v else (f"{v:.4g}" if ("R_" in c or "σ" in c) else f"{v:g}")
                vals.append(v)
            self.tree.insert("", "end", iid=str(int(r["#"])), image=self.thumbs.image(str(int(r["#"]))), values=vals, tags=("through",) if state == "through" else ())
        from .widgets import tree_resort                   # v0.79：照上次點的欄位排
        tree_resort(self.tree)
        self.thumbs.changed()
        fit = getattr(self.page, "_fit_split_soon", None)
        if fit is not None:
            fit()                                            # v0.111 列數變了：小螢幕時上下怎麼分要重算
        sel = [i for i in keep if self.tree.exists(i)]
        self.count.set(f"{len(df)} 筆" + (f"（共 {len(self.df)}）" if len(df) != len(self.df) else ""), fg=T.MUTED)
        hint = getattr(self, "_list_hint", None)
        if hint is not None:
            hint.set_text("沒有符合的紀錄\n（改一下上面的篩選）" if len(self.df) else "還沒有紀錄", False)
            hint.refresh()
        if sel:
            self.tree.selection_set(sel)
        else:
            self.page.on_selection()

    def _read_rates(self, df):
        """現在列出來的每一筆：速率 ÷ 最快的那一筆。蝕穿的只是下限（橫條右邊斷開）。"""
        from ..etching.store import through_state
        old, self._speed = self._speed, {}
        if df is None or "R_hBN(nm/sec)" not in df.columns:
            return
        got = {}
        for _, r in df.iterrows():
            v = r.get("R_hBN(nm/sec)")
            if isinstance(v, (int, float)) and v == v and v > 0:
                got[str(int(r["#"]))] = (float(v), through_state(r) == "through")
        top = max([v for v, _t in got.values()] or [1.0])
        self._speed = {i: (round(v / top, 3), t) for i, (v, t) in got.items()}
        for i, v in self._speed.items():
            if i in old and old[i] != v:
                self.thumbs.redo(i)                          # 最快的那一筆換了（改了篩選）：比例跟著變

    def _thumb(self, iid):
        from ..core import thumbs as TH
        from .list_thumbs import colors, line_color
        got = self._speed.get(iid)
        if got is None:
            return None
        ink, on = colors()
        return TH.bar_tile(got[0], self.thumbs.w, self.thumbs.h, line_color(self.key), ink, on, open_end=got[1])

    def _schedule_filter(self):
        if self._filter_job:
            self.after_cancel(self._filter_job)
        self._filter_job = self.after(150, self.populate)

    def selection_df(self):
        """選取的列；沒選 = 篩選後的全部。"""
        df = self.filtered()
        if df is None:
            return None
        sel = [int(i) for i in self.tree.selection()]
        if sel:
            return df[df["#"].isin(sel)]
        return df

    def selection_signature(self):
        return (self._gen, self.filter_var.get(), tuple(self.tree.selection()))

    # ------------------------------------------------------------------ 新增 / 匯出
    def new_record(self, prefill=None):
        from .etch_wizard import EtchWizard
        return EtchWizard(self, prefill)

    def recover_draft(self, r):
        """上次填到一半的蝕刻紀錄：修改的那一筆找得到就用修改模式打開，不然用新增模式；放回暫存的數字。"""
        from .etch_wizard import EtchWizard
        m = r.get("meta") or {}
        rid = m.get("edit_rid")
        if rid and self.df is not None and "Record ID" in self.df.columns:
            hit = self.df[self.df["Record ID"] == rid]
            if len(hit):
                row = hit.iloc[0].to_dict()
                return EtchWizard(self, edit={"rid": rid, "row": row, "n": int(row.get("#", m.get("n") or 0))},
                                  draft=r["payload"], draft_kind=r["kind"])
            self.app.status("原本要修改的那一筆找不到了（可能被刪掉或換了紀錄檔）：改成新增一筆，放回暫存的數字", "warn")
        return EtchWizard(self, draft=r["payload"], draft_kind=r["kind"])

    def new_from_selected(self):
        """以選取的那一筆的條件（材料、機台、氣體、功率…）開新紀錄，量測值留空。"""
        from .etch_wizard import prefill_from_record
        sel = self.tree.selection()
        if not sel or self.df is None:
            messagebox.showinfo("複製條件", "先在表格選一筆紀錄：會用它的材料、機台、氣體、功率、時間開一筆新紀錄（量測值留空）",
                                parent=self)
            return
        row = self.df[self.df["#"] == int(sel[0])].iloc[0].to_dict()
        return self.new_record(prefill_from_record(row))

    def export_xlsx(self):
        df = self.filtered()
        if df is None or df.empty:
            messagebox.showinfo("匯出 Excel", "沒有紀錄可以匯出", parent=self)
            return
        fp = filedialog.asksaveasfilename(parent=self, title="匯出 Excel", defaultextension=".xlsx",
                                          initialfile="etch_rate_log.xlsx", filetypes=[("Excel", "*.xlsx")])
        if not fp:
            return
        try:
            store.export_xlsx(df, fp)
            self.app.status(f"已匯出 {len(df)} 筆到 {fp}", "ok")
        except Exception as e:
            messagebox.showerror("匯出 Excel", f"匯出失敗：{e}", parent=self)

    # ------------------------------------------------------------------ 修改 / 刪除 / 歷史
    def _local_rows(self, action):
        """選取的列（只能改本機 CSV）。回傳 [(編號, 那一筆 dict)]，或 None。"""
        if self.source_var.get() != SOURCES[0]:
            messagebox.showinfo(action, "只能修改「本機 CSV」的紀錄（Google Sheet 會跟著同步；範例資料是唯讀的）。\n"
                                        "請把上面的來源切回「本機 CSV」。", parent=self)
            return None
        sel = [int(i) for i in self.tree.selection()]
        if not sel or self.df is None:
            messagebox.showinfo(action, "先在表格選紀錄", parent=self)
            return None
        path = self.csv_path()
        sch = store.file_schema(path)
        if sch == "v1":
            if not messagebox.askyesno(action, "這份紀錄是舊格式（20 欄）。要先備份、再升級成新格式才能修改。\n要繼續嗎？",
                                       parent=self):
                return None
            store.upgrade_file(path)
        elif sch == "v2old":
            store.upgrade_file(path)
        if store.ensure_ids(path) or sch in ("v1", "v2old"):
            fresh = store.read_log(path)                       # 剛補上 Record ID：重新讀一次
        else:
            fresh = self.df
        out = []
        for n in sel:
            hit = fresh[fresh["#"] == n]
            if len(hit):
                out.append((n, hit.iloc[0].to_dict()))
        return out

    def edit_selected(self):
        rows = self._local_rows("修改紀錄")
        if not rows:
            return None
        if len(rows) > 1:
            self.app.status("一次修改一筆：先改第一筆選取的紀錄", "warn")
        n, row = rows[0]
        from .etch_wizard import EtchWizard
        return EtchWizard(self, edit={"rid": row["Record ID"], "row": row, "n": n})

    def assign_sample(self):
        """v0.103：選好幾筆舊紀錄，一起填上樣品編號。"""
        rows = self._local_rows("填樣品編號")
        return SampleDialog(self, rows) if rows else None

    def set_sample(self, rids, label):
        """真的寫進去：本機 CSV（舊值留在修改歷史），有開同步的話 Google Sheet 也改。→ 改了幾筆"""
        path = self.csv_path()
        try:
            done = store.set_sample(path, rids, label)
        except (store.RecordNotFound, OSError) as e:
            messagebox.showerror("填樣品編號", f"沒有改（檔案是不是被 Excel 開著？）：{e}", parent=self)
            return 0
        what = f"樣品 {label}" if label else "空白"
        if not done:
            self.app.status(f"選的紀錄本來就是{what}，沒有改", "info")
            return 0
        et = self.app.settings.get("etching", {})
        if et.get("xlsx_mirror"):
            try:
                store.export_xlsx(store.read_log(path), os.path.splitext(str(path))[0] + ".xlsx")
            except Exception:
                pass
        if et.get("gsheet_enabled"):
            self._sheet_update(done)
        self.app.status(f"{len(done)} 筆的樣品編號改成{what}（修改前的值在「◷ 修改歷史」，可以還原）", "ok")
        self.reload(select_id=[str(r) for r in rids])
        return len(done)

    def _sheet_update(self, pairs):
        """本機改好的 [(舊, 新)] 也改到 Google Sheet；沒網路、離線模式先排進待送清單（和修改一筆時一樣）。"""
        from ..core import offline as OF
        settings, off = self.app.settings, getattr(self.app, "offline", None)

        def queue(old, new, error=""):
            off.queue_etch("etch_update", rec=dict(new), rid=old["Record ID"], old=dict(old), error=error)
        if off is not None and OF.forced():
            for old, new in pairs:
                queue(old, new)
            return

        def work():
            bad, waiting = 0, []
            for old, new in pairs:
                try:
                    gsync.update(old["Record ID"], new, old, settings)
                except Exception as e:
                    if off is not None and OF.is_network_error(e):
                        waiting.append((old, new, str(e)))
                    else:
                        bad += 1
            if waiting:
                self.app.post(("call", lambda: [queue(*w) for w in waiting]))
            msg = [f"Google Sheet 改好 {len(pairs) - bad - len(waiting)} 筆"]
            if waiting:
                msg.append(f"沒有網路，{len(waiting)} 筆排進待送清單，連上會自動補送")
            if bad:
                msg.append(f"{bad} 筆沒有改到，請手動修改（本機 CSV 已改好）")
            self.app.post(("status", ("；".join(msg), "warn" if bad or waiting else "ok")))
        self.app.submit(work)

    MORE = (("＃ 填樣品編號…", "assign_sample"), ("◷ 修改歷史", "show_history"), ("複製條件", "new_from_selected"), ("匯出 Excel", "export_xlsx"))

    def _more_menu(self):
        """「⋯ 更多」的選單（自我測試直接看內容：Windows 的 tk_popup 會停住等人按）。"""
        m = tk.Menu(self.app.root, tearoff=0)
        for label, meth in self.MORE:
            m.add_command(label=label, command=getattr(self, meth))
        return m

    def show_rates(self):
        """v0.25：配方速率總表（每格點進去看歷史和管制圖）。"""
        from .etch_rates import RatesWindow
        win = getattr(self, "_rates", None)
        try:
            if win is not None and win.winfo_exists():
                win.reload()
                win.lift()
                return win
        except tk.TclError:
            pass
        self._rates = RatesWindow(self.page)
        return self._rates

    def more_menu(self):
        old = getattr(self, "_more_m", None)
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        m = self._more_m = self._more_menu()
        from .canvas_rows import menu_xy
        try:
            m.tk_popup(*menu_xy(self.more_btn))
        finally:
            m.grab_release()
        return m

    def show_methods(self):
        """∑ 選取那一筆：用當時存的輸入重算，列出每個算法的區塊。"""
        df = self.selection_df()
        if df is None or len(df) == 0:
            self.app.status("先在表格選一筆紀錄", "warn")
            return None
        row = df.iloc[0]
        from ..etching.store import record_result
        from .etch_methods_ui import MethodsDialog
        inp, res = record_result(row)
        if inp is None:
            self.app.status(f"這一筆是舊紀錄，沒有存完整的輸入，沒辦法重列計算過程（{res}）", "warn")
            return None
        self._methods = MethodsDialog(self, inp, res, title=f"#{row.get('#', '')}")
        return self._methods

    def delete_selected(self, confirm=True):
        rows = self._local_rows("刪除紀錄")
        if not rows:
            return 0
        desc = "\n".join(f"#{n}　{r.get('DateTime', '')}　{r.get('Material', '')}　"
                         f"r = {r.get('R_hBN(nm/sec)', float('nan')):.4g} nm/s" for n, r in rows[:8])
        more = f"\n…等 {len(rows)} 筆" if len(rows) > 8 else ""
        if confirm and not messagebox.askyesno(
                "刪除紀錄", f"刪除這 {len(rows)} 筆紀錄？\n\n{desc}{more}\n\n刪掉的紀錄會留在「◷ 修改歷史」，可以還原。",
                parent=self):
            return 0
        path = self.csv_path()
        gone = []
        for n, r in rows:
            try:
                gone.append(store.delete_record(path, r["Record ID"]))
            except (store.RecordNotFound, OSError) as e:
                messagebox.showerror("刪除紀錄", f"#{n}：{e}", parent=self)
        et = self.app.settings.get("etching", {})
        if gone and et.get("xlsx_mirror"):
            try:
                store.export_xlsx(store.read_log(path), os.path.splitext(str(path))[0] + ".xlsx")
            except Exception:
                pass
        if gone and et.get("gsheet_enabled"):
            settings = self.app.settings
            off = getattr(self.app, "offline", None)
            from ..core import offline as OF
            if off is not None and OF.forced():                   # v0.63 離線模式：先排隊
                for old in gone:
                    off.queue_etch("etch_delete", rid=old.get("Record ID", ""), old=dict(old))
            else:
                def work():
                    bad, queued = 0, []
                    for old in gone:
                        try:
                            gsync.delete(old.get("Record ID", ""), old, settings)
                        except Exception as e:
                            if off is not None and OF.is_network_error(e):
                                queued.append(dict(old))
                            else:
                                bad += 1
                    if queued:
                        self.app.post(("call", lambda: [off.queue_etch("etch_delete", rid=o.get("Record ID", ""), old=o,
                                                                       error="沒有網路") for o in queued]))
                    msg = "Google Sheet 也已刪除" if not bad else f"Google Sheet 有 {bad} 筆找不到，請手動刪除（本機 CSV 已刪除）"
                    if queued:
                        msg = f"沒有網路：Google Sheet 的 {len(queued)} 筆刪除排進待送清單" + ("" if not bad else f"；{msg}")
                    self.app.post(("status", (msg, "ok" if not (bad or queued) else "warn")))
                self.app.submit(work)
        self.app.status(f"已刪除 {len(gone)} 筆（可以在「◷ 修改歷史」還原）", "ok")
        self.reload()
        return len(gone)

    def sync_dialog(self):
        """☁ 同步：比對本機 CSV 和 Google Sheet，兩邊互補（不會刪任何東西）。"""
        settings = self.app.settings
        et = settings.get("etching", {})
        if not (et.get("gsheet_key") or et.get("gsheet_script_url")):
            if messagebox.askyesno("☁ 同步", "還沒有設定 Google Sheet。\n\n要打開 ⚙ 設定 → 蝕刻紀錄，貼上試算表網址或團隊設定碼嗎？",
                                   parent=self):
                self.app.open_settings("蝕刻紀錄")
            return None
        win = tk.Toplevel(self)
        win.title("☁ 同步蝕刻紀錄")
        win.configure(bg=T.CARD, padx=16, pady=14)
        top = self.winfo_toplevel()
        win.transient(top)
        win.geometry(f"+{top.winfo_rootx() + T.px(360)}+{top.winfo_rooty() + T.px(160)}")
        msg = tk.Label(win, text="比對中…（讀取 Google Sheet 和本機 CSV）", bg=T.CARD, fg=T.TEXT, font=T.font(10),
                       justify="left", anchor="w", wraplength=T.px(520))
        msg.pack(fill="x")
        bf = tk.Frame(win, bg=T.CARD)
        bf.pack(fill="x", pady=(12, 0))
        win.result = None
        path = self.csv_path()

        def busy(text):
            msg.configure(text=text)
            for w in bf.winfo_children():
                w.configure(state="disabled")

        def show(res):
            if not win.winfo_exists():
                return
            win.result = res
            for w in bf.winfo_children():
                w.destroy()
            if res.get("error"):
                msg.configure(text=f"讀不到：{res['error']}", fg=T.ERROR)
            else:
                only_sheet, only_local, how = res["only_sheet"], res["only_local"], res["how"]
                lines = [f"Google Sheet（{how}）：{res['n_sheet']} 筆　·　本機 CSV：{res['n_local']} 筆",
                         f"‧ 只有 Google Sheet 有：{len(only_sheet)} 筆（例如以前直接填在試算表的紀錄、同事的紀錄）",
                         f"‧ 只有本機有：{len(only_local)} 筆（例如沒開同步時存的、寫入失敗的）"]
                if res.get("done"):
                    lines.append("")
                    lines.append(res["done"])
                if not gsync.can_write(settings) and only_local:
                    lines.append("\n上傳需要寫入權限：⚙ 設定 → 蝕刻紀錄，貼上團隊設定碼（Apps Script）或指定金鑰。")
                msg.configure(text="\n".join(lines), fg=T.TEXT)
                if only_sheet:
                    ttk.Button(bf, text=f"↓ 加到本機 CSV（{len(only_sheet)} 筆）", style=f"{self.key}.Accent.TButton",
                               command=win.do_import).pack(side="left")
                if only_local and gsync.can_write(settings):
                    ttk.Button(bf, text=f"↑ 上傳到 Google Sheet（{len(only_local)} 筆）", style=f"{self.key}.Small.TButton",
                               command=win.do_upload).pack(side="left", padx=(6, 0))
            ttk.Button(bf, text="關閉", style=f"{self.key}.Ghost.TButton", command=win.destroy).pack(side="right")

        def compare(done=""):
            def work():
                try:
                    sheet_df, how = gsync.read(settings, allow_cache=False)
                    local = store.read_log(path)
                    only_sheet, only_local = gsync.diff(local, sheet_df)
                    res = dict(how=how, n_sheet=len(sheet_df), n_local=len(local), only_sheet=only_sheet,
                               only_local=only_local, done=done)
                except Exception as e:
                    res = dict(error=str(e), done=done)
                self.app.post(("call", lambda: show(res)))
            self.app.submit(work)

        def do_import():
            recs = (win.result or {}).get("only_sheet") or []
            if not recs:
                return
            busy(f"加到本機 CSV 中…（{len(recs)} 筆；會先備份）")

            def work():
                try:
                    n, backup = gsync.import_to_local(recs, path)
                    done = f"✓ 已把 {n} 筆加到本機 CSV（依日期排序）" + (f"；原本的檔案備份在 {backup.name}" if backup else "")
                except Exception as e:
                    done = f"✗ 加到本機失敗（檔案是不是被 Excel 開著？）：{e}"
                self.app.post(("call", lambda: (self.reload(), compare(done))))
            self.app.submit(work)

        def do_upload():
            recs = (win.result or {}).get("only_local") or []
            if not recs:
                return
            busy(f"上傳到 Google Sheet 中…（{len(recs)} 筆）")

            def work():
                try:
                    sheet = gsync.writer(settings)
                    for k in range(0, len(recs), 40):
                        gsync.append_records(sheet, recs[k:k + 40])
                    done = f"✓ 已上傳 {len(recs)} 筆到 Google Sheet（加在最後面；原本的資料沒有動）"
                except Exception as e:
                    done = f"✗ 上傳失敗：{e}"
                self.app.post(("call", lambda: (self.reload() if self.source_var.get() == SOURCES[1] else None,
                                                compare(done))))
            self.app.submit(work)
        win.do_import, win.do_upload, win.compare = do_import, do_upload, compare
        compare()
        return win

    def show_history(self):
        path = self.csv_path()
        win = tk.Toplevel(self)
        win.title("修改歷史")
        win.configure(bg=T.CARD)
        win.transient(self.winfo_toplevel())
        fit_window(win, T.px(860), T.px(460), T.px_min(520), T.px_min(300))
        tk.Label(win, text=f"修改、刪除過的紀錄（最新的在上面）：{store.history_path(path).name}", bg=T.CARD, fg=T.MUTED,
                 font=T.font(9), anchor="w").pack(fill="x", padx=12, pady=(10, 4))
        f = tk.Frame(win, bg=T.CARD)
        f.pack(fill="both", expand=True, padx=12)
        cols = [("Changed at", "時間", 140), ("Action", "動作", 70), ("Row #", "#", 40), ("Changed fields", "改了什麼", 560)]
        tree = ttk.Treeview(f, columns=[c for c, _, _ in cols], show="headings", selectmode="browse")
        for c, t, w in cols:
            tree.heading(c, text=t)
            tree.column(c, width=T.px(w), stretch=c == "Changed fields", anchor="w")
        sb = ttk.Scrollbar(f, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        hist = store.read_history(path)
        entries = hist.to_dict("records")[::-1]
        for i, e in enumerate(entries):
            what = e.get("Changed fields") or ("整筆紀錄" if e.get("Action") in ("刪除", "還原刪除") else "")
            tree.insert("", "end", iid=str(i), values=(e.get("Changed at"), e.get("Action"), e.get("Row #"), what))
        if not entries:
            tree.insert("", "end", values=("", "", "", "還沒有修改或刪除過紀錄"))
        bf = tk.Frame(win, bg=T.CARD)
        bf.pack(fill="x", padx=12, pady=10)

        def restore():
            sel = tree.selection()
            if not sel or not entries:
                return
            e = entries[int(sel[0])]
            if e.get("Action") not in ("修改", "刪除", "還原"):
                messagebox.showinfo("還原", "這一筆是還原的紀錄，不需要再還原", parent=win)
                return
            msg = ("把這筆紀錄改回修改前的值？" if e["Action"] != "刪除" else "把刪除的紀錄放回原來的位置？") + \
                "\n（目前的值也會留在修改歷史）"
            if not messagebox.askyesno("還原", msg, parent=win):
                return
            try:
                back = store.restore_history(path, e)
            except (store.RecordNotFound, OSError, ValueError) as err:
                messagebox.showerror("還原", str(err), parent=win)
                return
            et = self.app.settings.get("etching", {})
            if et.get("gsheet_enabled"):
                settings = self.app.settings

                def work():
                    try:
                        if e["Action"] == "刪除":
                            gsync.append(back, settings)
                        else:
                            gsync.update(e["Record ID"], back, None, settings)
                        self.app.post(("status", ("Google Sheet 也已還原", "ok")))
                    except Exception as err:
                        self.app.post(("status", (f"Google Sheet 還原失敗，請手動修改（本機 CSV 已還原）：{err}", "warn")))
                self.app.submit(work)
            self.app.status("已還原", "ok")
            win.destroy()
            self.reload(select_id=e["Record ID"])
        ttk.Button(bf, text="還原這一筆", style=f"{self.key}.Accent.TButton", command=restore).pack(side="right")
        ttk.Button(bf, text="關閉", style=f"{self.key}.Ghost.TButton", command=win.destroy).pack(side="right", padx=6)
        win.restore = restore
        win.tree = tree
        win.entries = entries
        return win

    def show_om(self):
        """並排看選取那一筆的 OM 照片。"""
        sel = self.tree.selection()
        if not sel or self.df is None:
            messagebox.showinfo("OM 照片", "先在表格選一筆紀錄", parent=self)
            return None
        row = self.df[self.df["#"] == int(sel[0])].iloc[0]
        src = self.source_path()
        base = src if src != "Google Sheet" else str(self.csv_path())
        items = []
        for which, title in (("before", "蝕刻前"), ("after", "蝕刻後")):
            rel = str(row.get(f"OM {which}", "") or "")
            p = store.resolve_image(base, rel) or store.resolve_image(self.csv_path(), rel)
            items.append((f"{title}　#{sel[0]}", str(p) if p else (f"找不到：{rel}" if rel else None)))
        if not any(p for _, p in items):
            messagebox.showinfo("OM 照片", "這筆紀錄沒有 OM 照片（可以 ✎ 修改 加上去）", parent=self)
            return None
        from .om_images import OMViewer
        return OMViewer(self.winfo_toplevel(), items, self.key, title=f"OM 照片 — 第 {sel[0]} 筆")


class SampleDialog(tk.Toplevel):
    """「＃ 填樣品編號…」：選的那幾筆紀錄是哪一顆樣品的。"""

    def __init__(self, panel, rows):
        super().__init__(panel)
        self.panel = panel
        self.rids = [r["Record ID"] for _n, r in rows]
        key = panel.key
        self.title("填樣品編號")
        self.configure(bg=T.CARD, padx=16, pady=14)
        self.transient(panel.winfo_toplevel())
        from .dialog_head import add_head
        add_head(self, "填樣品編號", key, icon="node")
        nums = "、".join(f"#{n}" for n, _r in rows[:8]) + ("…" if len(rows) > 8 else "")
        fit_label(tk.Label(self, text=f"選了 {len(rows)} 筆：{nums}", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w",
                           justify="left", wraplength=T.px(380))).pack(fill="x")
        fit_label(tk.Label(self, text="填好以後，樣品頁的「這顆樣品的蝕刻」就會列出它們。\n量測值和條件都不會動；清空再按「填上」= 拿掉編號。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left", wraplength=T.px(380))
                  ).pack(fill="x", pady=(4, 8))
        now = {store.sample_of(r) for _n, r in rows}
        self.var = tk.StringVar(self, value=now.pop() if len(now) == 1 else "")
        self.box = ttk.Combobox(self, textvariable=self.var, values=self._known(), width=24)
        self.box.pack(anchor="w")
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(fill="x", pady=(14, 0))
        from .params_panel import Tooltip
        for text, style, cmd, tip in (("填上", "Accent", self.ok, "把編號填到選的每一筆；修改前的值留在「◷ 修改歷史」"),
                                      ("取消", "Ghost", self.destroy, "不改，關掉這個視窗")):
            b = ttk.Button(bf, text=text, style=f"{key}.{style}.TButton", command=cmd)
            Tooltip(b, tip)
            b._has_tip = True
            b.pack(side="right", padx=(6, 0))
        self.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.destroy())
        top = panel.winfo_toplevel()
        self.geometry(f"+{top.winfo_rootx() + T.px(320)}+{top.winfo_rooty() + T.px(180)}")
        self.box.focus_set()
        self.box.icursor("end")

    def destroy(self):
        super().destroy()
        self.var = None                                    # 在主執行緒放掉（同 samples_edit._Dialog）

    def _known(self):
        """樣品頁已經讀好的編號（還沒讀過就不等它，自己打也可以）。"""
        lib = getattr(self.panel.app.pages.get("Samples"), "lib", None)
        try:
            return [str(r.get("label") or "") for r in lib.samples if r.get("label")] if lib is not None else []
        except (AttributeError, TypeError):
            return []

    def ok(self):
        label = self.var.get().strip().lstrip("#").strip()
        self.destroy()
        self.panel.set_sample(self.rids, label)
