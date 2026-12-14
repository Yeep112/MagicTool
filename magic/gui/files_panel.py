"""中欄上方（PPMS / SQUID / Raman）：資料夾裡的檔案清單。掃描與判斷檔案種類都在背景進行。"""
from __future__ import annotations

import fnmatch
import os
import sys
import time
import tkinter as tk
from tkinter import ttk

from . import filehints as FH
from . import theme as T
from .widgets import Chip, WrapRow, section_title, tknum

KIND_NAMES = {"PPMS": "PPMS", "SQUID": "SQUID", "QD": "QD", "Raman": "光譜", "?": "?", "": "…"}


def _size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


class FilePanel(tk.Frame):
    def __init__(self, parent, page):
        super().__init__(parent, bg=T.CARD)
        self.page = page
        self.app = page.app
        key = page.inst.key
        self.key = key
        self.folder = ""
        self.files = []                     # [dict(path, name, size, mtime, kind)]
        self._scan_gen = 0
        a = T.accent(key)

        head = tk.Frame(self, bg=T.CARD)
        head.pack(fill="x")
        row, _ = section_title(head, f"{page.inst.title} 資料", "☰", a["main"])
        row.pack(side="left")
        from .help_cards import help_button
        help_button(head, page.app, key).pack(side="right")
        self.count = Chip(head, "")
        self.count.pack(side="right", padx=(0, 4))

        fr = tk.Frame(self, bg=T.CARD)
        fr.pack(fill="x", pady=(8, 4))
        # 按鈕先放（優先拿到寬度，不會被長路徑擠扁）；路徑跟著寬度換行
        ttk.Button(fr, text="↻", width=3, style=f"{key}.Small.TButton", command=self.rescan).pack(side="right", padx=(4, 0))
        FH.attach(ttk.Button(fr, text="選檔案", style=f"{key}.Small.TButton", command=self.pick_files),
                  key).pack(side="right", padx=(4, 0))
        FH.attach(ttk.Button(fr, text="選資料夾", style=f"{key}.Small.TButton", command=self.pick_folder),
                  key, folder=True).pack(side="right", padx=(4, 0))

        # 路徑通常沒有空白、沒辦法換行：改成依實際寬度從前面省略（「…\資料夾\子資料夾」），滑鼠停上去看完整路徑
        self.folder_lab = tk.Label(fr, text="（還沒有選資料夾）", bg=T.CHIP, fg=T.MUTED, font=T.font(9), anchor="w",
                                   justify="left", padx=8, pady=4, width=1)
        self.folder_lab.pack(side="left", fill="x", expand=True)
        self.folder_lab._fit_label = True
        self.folder_lab.bind("<Configure>", lambda e: self._show_folder(), add="+")
        self._folder_tip = None
        try:
            from .params_panel import Tooltip
            self._folder_tip = Tooltip(self.folder_lab, "")
        except Exception:
            pass

        ff = tk.Frame(self, bg=T.CARD)
        ff.pack(fill="x", pady=(0, 4))
        tk.Label(ff, text="⌕", bg=T.CARD, fg=T.MUTED, font=T.font(11)).pack(side="left", padx=(0, 4))
        self.filter_var = tk.StringVar()
        ent = ttk.Entry(ff, textvariable=self.filter_var)
        ent.pack(side="left", fill="x", expand=True)
        self.filter_var.trace_add("write", lambda *a: self._schedule_filter())
        self._filter_job = None
        self.sub_var = tk.BooleanVar(value=False)
        # 最近開過的資料夾：放在第二排最右邊（第一排已經滿了；這一排的搜尋框可以縮）；欄位窄的時候只留圖示
        from .recent import RecentButton
        self.recent_btn = RecentButton(ff, self.app, key, lambda p: self.set_folder(p), style=f"{key}.Small.TButton")
        self.recent_btn._tip_label = "◷ 最近"
        self.recent_btn.pack(side="right", padx=(6, 0), before=ent)        # 排在搜尋框前面：空間不夠時縮的是搜尋框
        ttk.Checkbutton(ff, text="含子資料夾", variable=self.sub_var, style=f"{key}.TCheckbutton",
                        command=self.rescan).pack(side="right", padx=(8, 0), before=ent)
        ff.bind("<Configure>", lambda e: self._fit_recent(e.width), add="+")

        tf = tk.Frame(self, bg=T.CARD)
        tf.pack(fill="both", expand=True)
        cols = ("name", "kind", "size", "mtime")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", selectmode="extended", style=f"{key}.Treeview")
        for c, title, w, anchor, stretch in (("name", "檔名", 190, "w", True), ("kind", "種類", 52, "center", False),
                                             ("size", "大小", 66, "e", False), ("mtime", "修改時間", 118, "w", False)):
            self.tree.heading(c, text=title, command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=T.px(w), anchor=anchor, stretch=stretch)
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tf, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tf.rowconfigure(0, weight=1)
        tf.columnconfigure(0, weight=1)
        self.tree.tag_configure("other", foreground=T.FAINT)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.page.on_selection())
        self.tree.bind("<Control-a>", lambda e: (self.select_all(), "break")[1])
        if sys.platform == "darwin":
            self.tree.bind("<Command-a>", lambda e: (self.select_all(), "break")[1])
        self._sort = ("mtime", True)

        # 還沒有檔案時：標題 ＋ 可以讀什麼 ＋ 兩個按鈕。空間不夠（最小視窗）時一層一層省略，不會切掉一半
        self.empty = tk.Frame(tf, bg=T.CARD)
        self.empty.pack_propagate(False)    # 裡面的內容不影響外面的大小（上下分割照原本的算法）
        self.empty_title = tk.Label(self.empty, text="選一個放資料檔的資料夾", bg=T.CARD, fg=T.TEXT,
                                    font=T.font(11, "bold"))
        h = FH.get(key)                      # 可以讀什麼（和開檔視窗、按鈕說明同一份）
        self._hint_full = f"⇱ 可以讀：{h.what}" + (f"\n例如：{h.example}" if h.example else "")
        self._hint_short = f"⇱ 可以讀：{h.what}"
        self.empty_hint = tk.Label(self.empty, text=self._hint_full, bg=T.CARD, fg=T.MUTED, font=T.font(9),
                                   wraplength=T.px(320), justify="center")
        self.empty_hint._no_wrap = True
        self.empty_btns = WrapRow(self.empty, bg=T.CARD)
        self.empty_btns.add(FH.attach(ttk.Button(self.empty_btns, text="選資料夾", style=f"{key}.Accent.TButton",
                                                 command=self.pick_folder), key, folder=True), side="left")
        self.empty_btns.add(ttk.Button(self.empty_btns, text="先用範例資料試試看", style=f"{key}.Ghost.TButton",
                                       command=self.app.open_demo), side="left")
        self._empty_level = None
        self._fit_busy = False
        self._fit_sizes = {}
        # 只有大小真的變了才重排（試排時暫時換說明文字，按鈕列會被挪動位置、也收到 <Configure>；以前會一直重排停不下來，雲端 Mac）
        self.empty.bind("<Configure>", lambda e: self._sized("empty", e) and self._fit_empty(), add="+")
        self.empty_btns.bind("<Configure>", lambda e: self._sized("btns", e) and self.after_idle(self._fit_empty),
                             add="+")                                                   # 按鈕換成兩行時
        self.empty.grid(row=0, column=0, sticky="nsew")
        self._fit_empty()

    def _sized(self, name, e):
        """<Configure> 是大小變了（不是只有位置變）→ True。"""
        wh = (int(e.width), int(e.height))
        if self._fit_sizes.get(name) == wh:
            return False
        self._fit_sizes[name] = wh
        return True

    def _fit_empty(self, e=None):
        """依空間決定顯示多少：0 全部；1 上面不留白；2 不顯示例子；3 不顯示按鈕（上面一排也有「選資料夾」）；
        4 只留標題。說明跟著寬度換行。"""
        if self._fit_busy:
            return
        self._fit_busy = True
        try:
            self._fit_empty_now()
        finally:
            self._fit_busy = False

    def _fit_empty_now(self):
        try:
            w, h = self.empty.winfo_width(), self.empty.winfo_height()
        except tk.TclError:
            return
        if w <= 1 or h <= 1:
            w, h = T.px(340), T.px(400)
        wl = max(T.px(120), w - T.px(24))
        if int(tknum(self.empty_hint.cget("wraplength"))) != wl:
            self.empty_hint.configure(wraplength=wl)
        gap = T.px(6)

        def need(level):
            top = T.px(24) if level == 0 else T.px(4)
            n = top + self.empty_title.winfo_reqheight() + gap
            if level <= 3:
                self.empty_hint.configure(text=self._hint_full if level <= 1 else self._hint_short)
                n += self.empty_hint.winfo_reqheight() + gap
            if level <= 2:
                n += self.empty_btns.winfo_reqheight() + gap
            return n
        level = next((lv for lv in range(5) if lv == 4 or need(lv) <= h), 4)
        need(level)                                      # 照選好的那一層設定說明的文字
        if level == self._empty_level:
            return
        self._empty_level = level
        for c in (self.empty_title, self.empty_hint, self.empty_btns):
            c.pack_forget()
        self.empty_title.pack(pady=(T.px(24) if level == 0 else T.px(4), gap))
        if level <= 3:
            self.empty_hint.pack(padx=8, pady=(0, gap))
        if level <= 2:
            self.empty_btns.pack(fill="x", padx=8, pady=(0, gap))

    def _fit_recent(self, width):
        icon = width < T.px(470)
        txt = "◷" if icon else "◷ 最近"
        if str(self.recent_btn.cget("text")) != txt:
            self.recent_btn.configure(text=txt, width=3 if icon else 0)   # 只有圖示時窄一點，讓搜尋框寬一點

    # ------------------------------------------------------------------ 資料夾
    def pick_folder(self):
        start = self.folder or self.app.settings.get("folders", {}).get(self.key) or os.path.expanduser("~")
        d = FH.ask_dir(self.key, self, f"選擇 {self.page.inst.title} 資料夾", initialdir=start)
        if d:
            self.set_folder(d)

    def pick_files(self):
        start = self.folder or os.path.expanduser("~")
        fps = FH.ask_open(self.key, self, f"選擇 {self.page.inst.title} 檔案", multiple=True, initialdir=start)
        if fps:
            self.set_folder(os.path.dirname(fps[0]), select=[os.path.normpath(p) for p in fps])

    def set_folder(self, folder, select=None):
        from . import recent
        folder = os.path.normpath(folder)
        self.folder = folder
        recent.add(self.app, self.key, folder)
        self.folder_lab.configure(fg=T.TEXT)
        self._show_folder()
        self.page.remember(folder=folder)
        self.rescan(select=select)

    @staticmethod
    def _short(path, n=60):
        return path if len(path) <= n else "…" + path[-(n - 1):]

    def _show_folder(self):
        """路徑依目前寬度省略前面（放得下就顯示完整路徑）。"""
        if not self.folder:
            return
        import tkinter.font as tkfont
        lab = self.folder_lab
        if self._folder_tip is not None:
            self._folder_tip.text = self.folder
        try:
            f = tkfont.Font(root=lab, font=lab.cget("font"))
            avail = lab.winfo_width() - 2 * int(float(str(lab.cget("padx")))) - 6
        except (tk.TclError, ValueError):
            return
        text = self.folder
        if avail > 20 and f.measure(text) > avail:
            lo, hi = 1, len(text)                  # 二分搜尋：保留最多尾端字元
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if f.measure("…" + text[-mid:]) <= avail:
                    lo = mid
                else:
                    hi = mid - 1
            text = "…" + text[-lo:]
        elif avail <= 20:
            text = self._short(text)
        if str(lab.cget("text")) != text:
            lab.configure(text=text)

    def rescan(self, select=None):
        if not self.folder:
            return
        if select is None:
            select = self.selected_paths()
        self._scan_gen += 1
        gen, folder, deep = self._scan_gen, self.folder, bool(self.sub_var.get())
        pats = [p.lower() for p in self.page.inst.patterns]
        self.count.set("掃描中…", fg=T.WARNING)

        def work():
            found = []
            try:
                errs = []
                walker = os.walk(folder, onerror=errs.append) if deep else [(folder, [], os.listdir(folder))]
                for root, dirs, names in walker:
                    if deep:
                        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "MagicTool 輸出"]
                    for n in names:
                        if any(fnmatch.fnmatch(n.lower(), p) for p in pats):
                            fp = os.path.join(root, n)
                            try:
                                st = os.stat(fp)
                            except OSError:
                                continue
                            found.append(dict(path=os.path.normpath(fp),
                                              name=os.path.relpath(fp, folder) if deep else n,
                                              size=st.st_size, mtime=st.st_mtime, kind=""))
                    if len(found) > 5000:
                        break
                if deep and errs and not found and isinstance(errs[0], PermissionError):
                    raise errs[0]
            except OSError as e:
                from .launcher import permission_hint
                self.app.post(("status", (f"讀不到資料夾：{e}{permission_hint(e)}", "error")))
                return
            self.app.post(("files", (self, gen, found, select)))
            # 判斷種類（讀檔頭）：慢一點，分批回報
            from ..readers import detect
            batch = []
            for f in found:
                if gen != self._scan_gen:
                    return
                batch.append((f["path"], detect(f["path"])))
                if len(batch) >= 40:
                    self.app.post(("kinds", (self, gen, batch)))
                    batch = []
            if batch:
                self.app.post(("kinds", (self, gen, batch)))
        self.app.submit(work)

    def on_files(self, gen, found, select):
        if gen != self._scan_gen:
            return
        self.files = found
        if not found:
            self.empty_title.configure(text=f"這個資料夾裡沒有 {'、'.join(self.page.inst.patterns)} 檔案")
            self.empty.grid()
            self.empty.tkraise()
            self.count.set("沒有符合的檔案", fg=T.WARNING)
            self.tree.delete(*self.tree.get_children())
            self.page.on_selection()
            return
        self.empty.grid_remove()
        self.populate(select)

    def on_kinds(self, gen, batch):
        if gen != self._scan_gen:
            return
        by = {f["path"]: f for f in self.files}
        own = self.page.inst.key
        for path, kind in batch:
            f = by.get(path)
            if f is None:
                continue
            f["kind"] = kind
            if self.tree.exists(path):
                self.tree.set(path, "kind", KIND_NAMES.get(kind, kind))
                other = (own in ("PPMS", "SQUID") and kind in ("PPMS", "SQUID") and kind != own) or \
                        (own == "Raman" and kind not in ("Raman", ""))
                self.tree.item(path, tags=("other",) if other else ())

    def visible_files(self):
        q = self.filter_var.get().strip().lower()
        fs = self.files
        if q:
            terms = q.split()
            fs = [f for f in fs if all(t in f["name"].lower() for t in terms)]
        key, rev = self._sort
        return sorted(fs, key=lambda f: (f[key] if key != "kind" else f["kind"]), reverse=rev)

    def populate(self, select=None):
        keep = set(select if select is not None else self.selected_paths())
        self.tree.delete(*self.tree.get_children())
        vis = self.visible_files()
        for f in vis:
            self.tree.insert("", "end", iid=f["path"],
                             values=(f["name"], KIND_NAMES.get(f["kind"], f["kind"]), _size(f["size"]),
                                     time.strftime("%Y-%m-%d %H:%M", time.localtime(f["mtime"]))))
        sel = [p for p in keep if self.tree.exists(p)]
        self.count.set(f"{len(vis)} 個檔案" + (f"（共 {len(self.files)}）" if len(vis) != len(self.files) else ""),
                       fg=T.MUTED)
        if sel:
            self.tree.selection_set(sel)
            self.tree.see(sel[0])
        else:
            self.page.on_selection()

    def _schedule_filter(self):
        if self._filter_job:
            self.after_cancel(self._filter_job)
        self._filter_job = self.after(150, self.populate)

    def sort_by(self, col):
        key = {"name": "name", "kind": "kind", "size": "size", "mtime": "mtime"}[col]
        cur, rev = self._sort
        self._sort = (key, not rev if cur == key else key in ("mtime", "size"))
        self.populate()

    def selected_paths(self):
        return list(self.tree.selection())

    def select_all(self):
        self.tree.selection_set(self.tree.get_children())
