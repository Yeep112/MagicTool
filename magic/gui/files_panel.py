"""中欄上方（PPMS / SQUID / Raman）：資料夾裡的檔案清單。掃描與判斷檔案種類都在背景進行。"""
from __future__ import annotations

import fnmatch
import os
import sys
import time
import tkinter as tk
from tkinter import ttk

from ..core.panes import keep_folder
from . import filehints as FH
from . import skin as K
from . import theme as T
from .widgets import WrapRow, auto_scroll, tknum

CHIP_MIN_H = 760              # 視窗比這個矮（螢幕縮放前的點數）：不放「常見字」那一行
KIND_NAMES = {"PPMS": "PPMS", "SQUID": "SQUID", "QD": "QD", "Raman": "光譜", "?": "?", "": "…"}


def _when(mtime, year=None):
    """清單「修改時間」那一欄的字（v0.111.0）：今年的不寫年份「12-25 11:52」，往年的只寫日期「2025-03-02」；
    省下來的寬度給檔名。完整的日期時間在滑鼠提示。"""
    t = time.localtime(mtime)
    if year is None:
        year = time.localtime().tm_year
    return time.strftime("%m-%d %H:%M", t) if t.tm_year == year else time.strftime("%Y-%m-%d", t)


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

        # v0.64：上面兩行（標題、小標籤、?、路徑、選資料夾 / 選檔案 / ↻）畫在一張畫布上（原本約 11 個元件）；
        # 真的按鈕還在（不排出來），路徑依寬度從前面省略（「…\資料夾\子資料夾」），滑鼠停上去看完整路徑
        from .canvas_bars import FileHead
        from .help_cards import help_button
        head = FileHead(self, f"{page.inst.title} 資料", "☰", a["main"])
        head.pack(fill="x", pady=(0, 4))
        self.head = head
        self.count = head.chip
        head.on_chip = self._chip
        head.add(help_button(head, page.app, key), line=1)
        head.add(FH.attach(ttk.Button(head, text="選資料夾", style=f"{key}.Small.TButton", command=self.pick_folder),
                           key, folder=True))
        head.add(FH.attach(ttk.Button(head, text="選檔案", style=f"{key}.Small.TButton", command=self.pick_files), key))
        head.add(ttk.Button(head, text="↻", width=3, style=f"{key}.Small.TButton", command=self.rescan))

        ff = tk.Frame(self, bg=T.CARD)
        ff.pack(fill="x", pady=(0, 4))
        K.icon_label(ff, "search").pack(side="left", padx=(0, 4))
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
        # v0.111：畫面上的檔名是「show」那一欄（太長省略中間、留住尾巴）；「name」留著完整的檔名、不顯示（程式和測試照舊讀它）。
        # 「種類」每一列都一樣（最常見）就收起來，位置讓給檔名；有不一樣的（例如 PPMS 資料夾裡混了 SQUID 的檔）才顯示
        cols = ("name", "kind", "size", "mtime", "show")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", selectmode="extended", style=f"{key}.Treeview")
        for c, title, w, anchor, stretch in (("name", "檔名", 190, "w", True), ("kind", "種類", 52, "center", False),
                                             ("size", "大小", 66, "e", False), ("mtime", "修改時間", 92, "w", False),
                                             ("show", "檔名", 190, "w", True)):
            self.tree.heading(c, text=title, command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=T.px(w), anchor=anchor, stretch=stretch)
        from .list_thumbs import ListThumbs                  # v0.114：每個檔前面一張這筆資料的小圖（背景讀，只讀看得到的）
        self.thumbs = ListThumbs(self.app, self.tree, key, self._thumb)
        from .quicklook import QuickLook                       # v0.116：停在小圖上、按空白鍵 → 大圖和一句話
        self.look = QuickLook(self.thumbs)
        self._kind_shown = None
        self._show_kind(False)
        self._name_w = 0
        self._name_job = None
        self._chip_low = None
        self.bind("<Configure>", lambda e: self._chip_room(), add="+")
        self.tree.bind("<Configure>", lambda e: self._refit_soon(), add="+")
        self.tree.bind("<Motion>", self._name_tip, add="+")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tf, orient="horizontal", command=self.tree.xview)
        # v0.71：捲軸只在放不下時出現（以前沒有檔案時中間也有一條橫向捲軸）
        def auto(bar, opts):
            return auto_scroll(bar, lambda: bar.grid(**opts))
        self.tree.configure(yscrollcommand=auto(sb, dict(row=0, column=1, sticky="ns")),
                            xscrollcommand=auto(hsb, dict(row=1, column=0, sticky="ew")))
        self.tree.grid(row=0, column=0, sticky="nsew")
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
        self._hint_start = "在右邊的「開始」選資料夾，或先用範例資料試試看"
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
        st = getattr(self.page, "_start", None)
        if st is not None and getattr(st, "shown", False) and level < 3:
            level = 3                                    # v0.71：右邊已經有「開始」卡片（選資料夾、範例）：中間只留一行提示
        self.empty_hint.configure(text=self._hint_full if level <= 1 else
                                  (self._hint_start if level == 3 and st is not None and st.shown else self._hint_short))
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
        self.head.set_path(folder, fg=T.TEXT)
        self.page.remember(folder=folder)
        self.rescan(select=select)

    @staticmethod
    def _short(path, n=60):
        return path if len(path) <= n else "…" + path[-(n - 1):]

    def _show_folder(self):
        """路徑依目前寬度省略前面（v0.64：FileHead 畫的時候自己算）。"""
        if self.folder:
            self.head.set_path(self.folder)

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
        keep = keep_folder(self.folder, bool(found), getattr(self, "_good_folder", None), self.page.st.get("folder"))
        if found:
            self._good_folder = self.folder
        if keep != self.page.st.get("folder"):
            # v0.95（使用者 2026-12-23）：選到沒有可讀檔案的資料夾 → 這次照樣顯示，但不記住（下次開還是上一個有檔案的）；
            # 後來有檔案了（邊量邊看）→ 那時再記住
            self.page.remember(folder=keep)
            if not found:
                try:
                    self.app.status(f"這個資料夾沒有可讀的檔案，下次開啟還是上一個資料夾（{self._short(keep, 50)}）")
                except Exception:
                    pass
        if not found:
            self.head.set_chips([])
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
        if batch:                                            # 種類是背景慢慢認出來的：有不一樣的才把那一欄排出來
            shown = [self.tree.set(i, "kind") for i in self.tree.get_children()]
            self._show_kind(len(set(shown)) > 1)
            self._refit_soon()

    # ------------------------------------------------------------------ 檔名：省略中間；「種類」都一樣就收起來（v0.111.0）
    def _thumb(self, path):
        """這個檔的小圖（在背景叫）。讀過的留在讀檔快取：之後點它就不用再讀。"""
        from ..core import thumbs as TH
        from ..readers import load
        from .list_thumbs import colors, line_color
        xy = TH.curve(load(path))
        if xy is None:
            return None
        ink, on = colors()
        return TH.line_tile(xy[0], xy[1], self.thumbs.w, self.thumbs.h, line_color(self.key), ink, on)

    def _show_kind(self, show):
        if show != self._kind_shown:
            self._kind_shown = show
            self._show_cols()

    def _show_cols(self):
        """現在要排出來的欄位：檔名、（種類）、（大小）、修改時間。"""
        want = ("show",) + (("kind",) if self._kind_shown else ()) + (() if getattr(self, "_size_off", False) else ("size",)) + ("mtime",)
        if tuple(self.tree.cget("displaycolumns")) != want:
            self.tree.configure(displaycolumns=want)
            self._name_w = 0

    def _size_or_name(self, tw):
        """v0.123：檔名被截掉時先收起「大小」，位置讓給檔名（1600 點寬的視窗，6 個檔有 4 個看不到全名）。大小在滑鼠提示裡。
        用「有大小那一欄時的寬度」判斷，才不會收了又放。"""
        self._name_font()
        kind = int(self.tree.column("kind", "width")) if self._kind_shown else 0
        room = tw - self.thumbs.width - kind - int(self.tree.column("mtime", "width")) - int(self.tree.column("size", "width")) - 8 - T.px(14)
        off = any(self._name_measure(self.tree.set(i, "name")) > room for i in self.tree.get_children()[:200])
        if off != getattr(self, "_size_off", False):
            self._size_off = off
            self._show_cols()

    def _name_font(self):
        f = getattr(self, "_nfont", None)
        if f is None:
            from tkinter import font as tkfont
            from ..core.panes import char_measure
            f = self._nfont = tkfont.Font(root=self, font=ttk.Style(self).lookup(str(self.tree.cget("style")), "font") or T.font(10))
            self._name_measure = char_measure(f.measure)      # 每個字只問 Tk 一次：幾百個檔也不會卡（v0.111.0 是整串一直量，300 個檔 1.9 秒）
        return f

    def _refit_soon(self):
        if self._name_job is None:
            try:
                self._name_job = self.after_idle(self._refit_names)
            except tk.TclError:
                self._name_job = None

    def _refit_names(self, force=False):
        """照「檔名」那一欄現在的寬度，把每一列顯示的檔名重新省略一次（寬度沒變就不做）。"""
        self._name_job = None
        try:
            tw = self.tree.winfo_width()
            if tw > 1:                                      # 檔名那一欄 = 剩下的寬度：放不下時是檔名省略，不是多一條橫向捲軸蓋住最後一列
                self.thumbs.show(tw >= T.px(330))              # 很窄的時候不放小圖，位置給檔名
                self._size_or_name(tw)
                shown = [c for c in self.tree.cget("displaycolumns") if c != "show"]
                room = max(T.px(110), tw - self.thumbs.width - sum(int(self.tree.column(c, "width")) for c in shown) - 8)   # 8：表格自己的邊框（各平台不一樣），寧可右邊空一點也不要多一條橫向捲軸
                if abs(int(self.tree.column("show", "width")) - room) > 1:
                    self.tree.column("show", width=room)
            w = int(self.tree.column("show", "width"))
            if w == self._name_w and not force:
                return
            self._name_w = w
            from ..core.panes import fit_middle
            self._name_font()
            m, room = self._name_measure, w - T.px(14)
            for iid in self.tree.get_children():
                full = self.tree.set(iid, "name")
                show = fit_middle(m, full, room)
                if self.tree.set(iid, "show") != show:
                    self.tree.set(iid, "show", show)
        except tk.TclError:
            pass

    def _name_tip(self, e):
        """滑鼠停在被省略的檔名上：提示完整的檔名；停在修改時間上：完整的日期時間（欄位裡今年的不寫年份）。"""
        try:
            iid = self.tree.identify_row(e.y)
            tip = ""
            if iid:
                shown = list(self.tree.cget("displaycolumns"))
                n = int(str(self.tree.identify_column(e.x)).lstrip("#") or 0) - 1
                col = shown[n] if 0 <= n < len(shown) else ""
                full = self.tree.set(iid, "name")
                if col == "mtime":
                    f = next((f for f in self.files if f["path"] == iid), None)
                    if f is not None:
                        tip = "修改時間：" + time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(f["mtime"]))
                elif full and (self.tree.set(iid, "show") != full or getattr(self, "_size_off", False)):
                    tip = full + (f"\n大小：{self.tree.set(iid, 'size')}" if getattr(self, "_size_off", False) else "")
            self.tree._tip_text = tip
        except (tk.TclError, ValueError):
            pass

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
        year = time.localtime().tm_year
        for f in vis:
            self.tree.insert("", "end", iid=f["path"], image=self.thumbs.image(f["path"]),
                             values=(f["name"], KIND_NAMES.get(f["kind"], f["kind"]), _size(f["size"]),
                                     _when(f["mtime"], year), f["name"]))
        self._show_kind(len({f["kind"] for f in vis}) > 1)
        self._show_chips()
        self._refit_names(force=True)
        self.thumbs.changed({f["path"]: f["mtime"] for f in vis})
        fit = getattr(self.page, "_fit_split_soon", None)
        if fit is not None:
            fit()                                            # 列數變了：小螢幕時上下怎麼分要重算
        sel = [p for p in keep if self.tree.exists(p)]
        self.count.set(f"{len(vis)} 個檔案" + (f"（共 {len(self.files)}）" if len(vis) != len(self.files) else ""),
                       fg=T.MUTED)
        if sel:
            self.tree.selection_set(sel)
            self.tree.see(sel[0])
        else:
            self.page.on_selection()

    def _chip(self, word):
        """點「常見字」：搜尋框加上 / 拿掉那個字（看得到為什麼變少、也可以自己改）。v0.126"""
        from ..core.filetags import toggle
        self.filter_var.set(toggle(self.filter_var.get(), word))

    def _is_low(self):
        try:
            return self.winfo_toplevel().winfo_height() < T.px(CHIP_MIN_H)
        except tk.TclError:
            return True

    def _chip_room(self):
        """視窗放大 / 縮小過那個高度：標籤跟著出現 / 收起。"""
        if self._chip_low is not None and self._is_low() != self._chip_low:
            self._show_chips()

    def _show_chips(self):
        """檔案多時，檔名裡常見的字畫成標籤。視窗矮（小螢幕）時不放：那一行讓給清單。"""
        from ..core import filetags as FT
        names = [f["name"] for f in self.files]
        if names != getattr(self, "_chip_names", None):
            self._chip_names, self._chip_words = names, FT.common(names)
        low = self._chip_low = self._is_low()
        q = self.filter_var.get()
        self.head.set_chips([] if low else [(w, n, FT.active(q, w)) for w, n in self._chip_words])

    def _schedule_filter(self):
        if self._filter_job:
            self.after_cancel(self._filter_job)
        self._filter_job = self.after(150, self.populate)

    def sort_by(self, col):
        key = {"name": "name", "kind": "kind", "size": "size", "mtime": "mtime", "show": "name"}[col]
        cur, rev = self._sort
        self._sort = (key, not rev if cur == key else key in ("mtime", "size"))
        self.populate()

    def selected_paths(self):
        return list(self.tree.selection())

    def select_all(self):
        self.tree.selection_set(self.tree.get_children())
