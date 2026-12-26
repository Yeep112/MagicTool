"""⚙ 設定：資料夾、輸出、蝕刻紀錄（CSV / Excel / Google Sheet）、介面大小、更新。

存在 %LOCALAPPDATA%\\MagicTool\\settings.toml（不在工具資料夾，更新與上傳 GitHub 都不會碰到）。
"""
from __future__ import annotations

import copy
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .. import __version__
from ..core import settings as S
from . import filehints as FH
from . import guide
from . import theme as T
from .widgets import ScrollFrame, WrapRow, auto_wrap, fit_label, fit_window


def sheet_status(cfg):
    """測試連線：讀得到嗎？能寫嗎？第一次寫入會加幾個欄位？回傳 (訊息, 是否成功)。"""
    from .sheet_setup import sheet_check
    return sheet_check(cfg)[:2]


# v0.66：分頁改名 / 拆開以後，舊的名稱（說明卡片、搜尋、其他對話寫的）一樣打得開
TAB_ALIAS = {"更新": "連線與更新"}

class SettingsDialog(tk.Toplevel):
    def __init__(self, app, tab=None):
        super().__init__(app.root)
        self.app = app
        self.cfg = copy.deepcopy(app.settings)
        self.title("設定")
        self.configure(bg=T.CARD)
        self.transient(app.root)
        fit_window(self, T.px(720), T.px(560), T.px(560), T.px(380))
        bf = tk.Frame(self, bg=T.CARD)                              # 按鈕先放在最下面（視窗矮時不會被擠掉）
        bf.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        from .dialog_head import DialogHead
        DialogHead(self, "⚙ 設定").pack(fill="x", padx=T.px(10), pady=(T.px(10), 0))
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=10)
        self.nb = nb
        self.vars = {}
        self._tabs = {}
        self._folders_tab(nb)
        self._etching_tab(nb)
        self._look_tab(nb)
        self._keys_tab(nb)
        self._ai_tab(nb)
        self._update_tab(nb)
        self._perf_tab(nb)
        for old_t, new_t in TAB_ALIAS.items():               # 舊的分頁名稱（說明、搜尋裡寫的）一樣打得開
            self._tabs.setdefault(old_t, self._tabs[new_t])
        tab = TAB_ALIAS.get(tab, tab)
        ttk.Button(bf, text="儲存", style="Neutral.Accent.TButton", command=self.save).pack(side="right")
        ttk.Button(bf, text="取消", style="Neutral.Ghost.TButton", command=self.destroy).pack(side="right", padx=6)
        fit_label(tk.Label(bf, text=f"設定檔：{S.settings_path()}", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w",
                           justify="left")).pack(side="left", fill="x", expand=True)
        auto_wrap(self, 20)                                  # 長說明跟著視窗寬度換行
        if tab in self._tabs:
            nb.select(self._tabs[tab])
        self.bind("<Escape>", lambda e: self.destroy())

    # ------------------------------------------------------------------ 共用
    def _tab(self, nb, title):
        outer = tk.Frame(nb, bg=T.CARD)
        nb.add(outer, text=title)
        self._tabs[title] = outer
        sf = ScrollFrame(outer)
        sf.pack(fill="both", expand=True, padx=8, pady=8)
        body = sf.body
        body.columnconfigure(1, weight=1)
        return body

    def _row_path(self, body, r, label, key, value, folder=True, save=False, filetypes=None, hint="", fh=None):
        """一列路徑設定。fh = filehints 的種類：「瀏覽…」的說明、開檔視窗的標題寫出可以選什麼。"""
        tk.Label(body, text=label, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=4,
                                                                             padx=(0, 8))
        var = tk.StringVar(value=value or "")
        ttk.Entry(body, textvariable=var).grid(row=r, column=1, sticky="ew", pady=4)

        def browse():
            cur = var.get() or os.path.expanduser("~")
            if folder:
                p = (FH.ask_dir(fh, self, label, initialdir=cur if os.path.isdir(cur) else None) if fh else
                     filedialog.askdirectory(parent=self, title=label, initialdir=cur if os.path.isdir(cur) else None))
            elif save:
                kw = dict(initialdir=os.path.dirname(cur) or None,
                          initialfile=os.path.basename(cur) or "etch_rate_log.csv", defaultextension=".csv")
                p = (FH.ask_save(fh, self, label, **kw) if fh else
                     filedialog.asksaveasfilename(parent=self, filetypes=filetypes or [], **kw))
            else:
                p = (FH.ask_open(fh, self, label, multiple=False, initialdir=os.path.dirname(cur) or None) if fh else
                     filedialog.askopenfilename(parent=self, initialdir=os.path.dirname(cur) or None,
                                                filetypes=filetypes or []))
            if p:
                var.set(os.path.normpath(p))
        btn = ttk.Button(body, text="瀏覽…", style="Neutral.Small.TButton", command=browse)
        btn.grid(row=r, column=2, padx=(6, 0))
        if fh:
            FH.attach(btn, fh, folder=folder)
        if hint:
            tk.Label(body, text=hint, bg=T.CARD, fg=T.MUTED, font=T.font(8), wraplength=T.px(560), justify="left",
                     anchor="w").grid(row=r + 1, column=1, columnspan=2, sticky="w")
        self.vars[key] = var
        return var

    # ------------------------------------------------------------------ 分頁
    def _folders_tab(self, nb):
        body = self._tab(nb, "資料夾")
        r = 0
        tk.Label(body, text="每台機台第一次開啟時的資料夾（之後會記住上次用的）", bg=T.CARD, fg=T.FAINT,
                 font=T.font(9, "bold")).grid(row=r, column=0, columnspan=3, sticky="w", pady=(0, 6))
        r += 1
        for key in ("PPMS", "SQUID", "Raman"):
            self._row_path(body, r, f"{key} 資料夾", f"folders.{key}", self.cfg["folders"].get(key, ""), fh=key)
            r += 1
        tk.Label(body, text="分析結果", bg=T.CARD, fg=T.FAINT, font=T.font(9, "bold")).grid(
            row=r, column=0, columnspan=3, sticky="w", pady=(14, 6))
        r += 1
        self._row_path(body, r, "輸出資料夾", "output_root", self.cfg.get("output_root", ""),
                       hint=f"「存圖」「匯出結果」存放的位置（每台機台一個子資料夾）。空白 = {S.output_root({})}\n"
                            "不會寫進原始資料夾。")
        r += 2
        tk.Label(body, text="圖片格式", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=4)
        fv = tk.StringVar(value=self.cfg.get("fig_format", "png"))
        ttk.Combobox(body, textvariable=fv, values=["png", "jpg", "pdf", "svg"], state="readonly", width=8).grid(
            row=r, column=1, sticky="w")
        self.vars["fig_format"] = fv
        r += 1
        tk.Label(body, text="解析度 (dpi)", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=4)
        dv = tk.StringVar(value=str(self.cfg.get("dpi", 200)))
        ttk.Entry(body, textvariable=dv, width=8).grid(row=r, column=1, sticky="w")
        self.vars["dpi"] = dv
        r += 1
        pv = tk.BooleanVar(value=bool(self.app.state.get("save_preview", True)))   # v0.28
        ttk.Checkbutton(body, text="按「存圖」先看預覽（可以改標題、大小，確認了再存）", variable=pv,
                        style="Neutral.TCheckbutton").grid(row=r, column=0, columnspan=3, sticky="w", pady=4)
        self.vars["_save_preview"] = pv
        r += 1
        xv = tk.BooleanVar(value=bool(self.app.state.get("export_ask", True)))       # v0.49
        ttk.Checkbutton(body, text="匯出時問我存到哪裡", variable=xv,
                        style="Neutral.TCheckbutton").grid(row=r, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.vars["_export_ask"] = xv
        r += 1
        fit_label(tk.Label(body, text="每一種匯出記住上次的資料夾；不勾 = 直接存到上面的輸出資料夾",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).grid(
            row=r, column=0, columnspan=3, sticky="ew", padx=(22, 0), pady=(0, 4))
        r += 1
        tk.Label(body, text="私人分析功能（不會上傳 GitHub）放在：", bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(
            row=r, column=0, columnspan=3, sticky="w", pady=(16, 0))
        r += 1
        from ..core.registry import plugin_dir
        pd = plugin_dir()
        row = tk.Frame(body, bg=T.CARD)
        row.grid(row=r, column=0, columnspan=3, sticky="ew")
        ttk.Button(row, text="開啟", style="Neutral.Small.TButton", command=lambda: self.app.open_folder(pd)).pack(
            side="left", padx=(0, 6))                          # 按鈕放前面：路徑很長（Mac）時只換行路徑，按鈕不會被擠掉
        fit_label(tk.Label(row, text=pd, bg=T.CHIP, fg=T.TEXT, font=T.font(9), padx=6, anchor="w",
                           justify="left")).pack(side="left", fill="x", expand=True)

    def _etching_tab(self, nb):
        body = self._tab(nb, "蝕刻紀錄")
        et = self.cfg.get("etching", {})
        r = 0
        self._row_path(body, r, "紀錄 CSV", "etching.csv_path", et.get("csv_path", ""), folder=False, save=True,
                       filetypes=[("CSV", "*.csv")], fh="etch_log",
                       hint=f"可以指向原本的 etch_rate_log.csv：舊格式會在第一次寫入前先備份、再把新欄位加在最後面。"
                            f"空白 = {S.etching_csv({})}")
        r += 2
        xv = tk.BooleanVar(value=bool(et.get("xlsx_mirror")))
        ttk.Checkbutton(body, text="每次寫入也更新同名的 .xlsx", variable=xv, style="Neutral.TCheckbutton").grid(
            row=r, column=1, sticky="w", pady=4)
        self.vars["etching.xlsx_mirror"] = xv
        r += 1
        tk.Label(body, text="Google Sheet（團隊共用紀錄，選用）", bg=T.CARD, fg=T.FAINT, font=T.font(9, "bold")).grid(
            row=r, column=0, columnspan=3, sticky="w", pady=(14, 2))
        r += 1
        tk.Label(body, text=("同事接上的方法：MagicTool 資料夾裡有團隊設定檔（管理者按「⇩ 存成團隊設定檔」產生）就會自動接上；"
                      "或按「⇓ 貼上團隊設定碼」（管理者按「☰ 複製」產生）。").replace(
                     " ", "\u00a0"),
                 bg=T.CARD, fg=T.MUTED, font=T.font(9), justify="left", wraplength=T.px(560)).grid(
            row=r, column=0, columnspan=3, sticky="w", pady=(0, 4))
        r += 1
        row = WrapRow(body, bg=T.CARD, padx=6)
        row.grid(row=r, column=1, columnspan=2, sticky="ew", pady=4)
        row.add(ttk.Button(row, text="⇓ 貼上團隊設定碼", style="Neutral.Small.TButton", command=self.paste_code), padx=0)
        row.add(ttk.Button(row, text="☰ 複製團隊設定碼", style="Neutral.Small.TButton", command=self.copy_code))
        row.add(ttk.Button(row, text="⇩ 存成團隊設定檔", style="Neutral.Small.TButton", command=self.save_team_file))
        row.add(ttk.Button(row, text="⊹ 一步一步接 Apps Script", style="Neutral.Small.TButton",
                           command=self.open_script_guide))
        row.add(ttk.Button(row, text="❏ 設定教學", style="Neutral.Small.TButton", command=self.open_sheet_guide))
        r += 1
        gv = tk.BooleanVar(value=bool(et.get("gsheet_enabled")))
        ttk.Checkbutton(body, text="新增 / 修改 / 刪除紀錄時也同步到 Google Sheet", variable=gv,
                        style="Neutral.TCheckbutton").grid(row=r, column=1, columnspan=2, sticky="w", pady=4)
        self.vars["etching.gsheet_enabled"] = gv
        r += 1
        tk.Label(body, text="試算表網址", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=4)
        kv = tk.StringVar(value=et.get("gsheet_key", ""))
        ttk.Entry(body, textvariable=kv).grid(row=r, column=1, columnspan=2, sticky="ew", pady=4)
        self.vars["etching.gsheet_key"] = kv
        r += 1
        tk.Label(body, text=("直接貼瀏覽器上的網址（含 #gid=… 就會讀那一張）。只要「看」以前的紀錄，"
                             "試算表設成「知道連結的人可以檢視」就不需要其他設定。").replace(" ", "\u00a0"),
                 bg=T.CARD, fg=T.MUTED, font=T.font(9), justify="left", wraplength=T.px(520)).grid(
            row=r, column=1, columnspan=2, sticky="w")
        r += 1
        tk.Label(body, text="工作表名稱", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=4)
        wv = tk.StringVar(value=et.get("gsheet_worksheet", ""))
        ttk.Entry(body, textvariable=wv, width=20).grid(row=r, column=1, sticky="w", pady=4)
        self.vars["etching.gsheet_worksheet"] = wv
        r += 1
        tk.Label(body, text="寫入 ①　Apps Script（推薦：同事不需要金鑰）", bg=T.CARD, fg=T.FAINT,
                 font=T.font(9, "bold")).grid(row=r, column=0, columnspan=3, sticky="w", pady=(12, 2))
        r += 1
        tk.Label(body, text="Apps Script 網址", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w",
                                                                                         pady=4)
        uv = tk.StringVar(value=et.get("gsheet_script_url", ""))
        ttk.Entry(body, textvariable=uv).grid(row=r, column=1, columnspan=2, sticky="ew", pady=4)
        self.vars["etching.gsheet_script_url"] = uv
        r += 1
        tk.Label(body, text="通行碼", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=4)
        tv = tk.StringVar(value=et.get("gsheet_token", ""))
        row = WrapRow(body, bg=T.CARD, padx=4)                # 視窗窄時按鈕換到下一行
        row.grid(row=r, column=1, columnspan=2, sticky="ew", pady=4)
        tok = ttk.Entry(row, textvariable=tv, width=30, show="•")
        row.add(tok, padx=0)
        row.add(ttk.Button(row, text="◉", width=3, style="Neutral.Small.TButton",
                           command=lambda: tok.configure(show="" if tok.cget("show") else "•")))
        row.add(ttk.Button(row, text="☰ 複製 Apps Script 程式碼", style="Neutral.Small.TButton",
                           command=self.copy_script))
        self.vars["etching.gsheet_token"] = tv
        r += 1
        tk.Label(body, text="寫入 ②　服務帳號金鑰（沒有填 Apps Script 時才用）", bg=T.CARD, fg=T.FAINT,
                 font=T.font(9, "bold")).grid(row=r, column=0, columnspan=3, sticky="w", pady=(12, 2))
        r += 1
        self._row_path(body, r, "金鑰檔", "etching.service_account", et.get("service_account", ""), folder=False,
                       filetypes=[("JSON", "*.json")], fh="service_account",
                       hint=f"服務帳號的 service_account.json。空白 = {S.secrets_dir() / 'service_account.json'}\n"
                            "金鑰不要放在工具資料夾或會同步、分享的資料夾。試算表要共用給金鑰裡的 client_email（編輯者）。")
        r += 2
        row = tk.Frame(body, bg=T.CARD)
        row.grid(row=r, column=1, columnspan=2, sticky="ew", pady=(8, 0))
        self.test_lab = fit_label(tk.Label(row, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), justify="left",
                                           anchor="w", wraplength=T.px(460)))
        ttk.Button(row, text="測試連線", style="Neutral.Small.TButton", command=self.test_sheet).pack(side="left",
                                                                                                   anchor="n")
        self.test_lab.pack(side="left", padx=8, fill="x", expand=True)
        r += 1
        from .sheet_setup import ColumnsView
        self.cols_view = ColumnsView(body, bg=T.CARD)          # 測試連線成功後才出現
        self.cols_view.grid(row=r, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.cols_view.grid_remove()

    def _look_tab(self, nb):
        body = self._tab(nb, "外觀")
        # v0.40：外觀 A / B / C；v0.106.0：D 薄膜
        tk.Label(body, text="外觀", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=0, column=0, sticky="w", pady=4)
        cur_t = self.app.state.get("theme", T.DEFAULT_THEME)
        tv = tk.StringVar(value=next((l for l, k in T.theme_choices() if k == cur_t), T.theme_choices()[0][0]))
        tf = tk.Frame(body, bg=T.CARD)
        tf.grid(row=0, column=1, sticky="w")
        ttk.Combobox(tf, textvariable=tv, values=[l for l, _ in T.theme_choices()], state="readonly", width=20).pack(
            side="left")
        sw_t = tk.Frame(tf, bg=T.CARD)
        sw_t.pack(side="left", padx=(8, 0))

        def theme_swatch(*_):
            for w in sw_t.winfo_children():
                w.destroy()
            k = next((k for l, k in T.theme_choices() if l == tv.get()), "B")
            th = T.THEMES[k]
            from ..core import film
            for c in (th["HEADER"], *([film.hex_at(d) for d in (0, 13, 26, 80, 114)] if k == "D" else [th["BG"], th["CARD"], th["TEXT"]])):
                tk.Frame(sw_t, bg=c, width=T.px(14), height=T.px(14), highlightthickness=1,
                         highlightbackground=T.BORDER).pack(side="left", padx=1)
        tv.trace_add("write", theme_swatch)
        theme_swatch()
        self.vars["_theme"] = tv
        tk.Label(body, text="D 薄膜（預設）：顏色是 hBN 薄片在顯微鏡下的干涉色；A 白色標頭；B 深藍標頭；C 深色（晚上看比較不刺眼；Flake 設計圖黑底，像 KLayout；圖表維持淺色）。"
                            "重新開啟軟體後套用。",
                 bg=T.CARD, fg=T.MUTED, font=T.font(9), justify="left", anchor="w", wraplength=T.px(380)).grid(
            row=1, column=1, sticky="w")
        tk.Label(body, text="介面大小", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=2, column=0, sticky="w", pady=4)
        cur = self.app.state.get("ui_scale", "auto")
        label = next((l for l, v in T.SCALE_CHOICES if v == cur), T.SCALE_CHOICES[0][0])
        sv = tk.StringVar(value=label)
        ttk.Combobox(body, textvariable=sv, values=[l for l, _ in T.SCALE_CHOICES], state="readonly", width=20).grid(
            row=2, column=1, sticky="w")
        self.vars["_ui_scale"] = sv
        tk.Label(body, text="重新開啟軟體後套用。", bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=3, column=1, sticky="w")
        gv = tk.BooleanVar(value=self.app.state.get("guide_bar", True))
        gf = tk.Frame(body, bg=T.CARD)                       # 勾選框的字不會換行：說明另外放一行（小視窗才不會被切掉）
        gf.grid(row=4, column=1, sticky="ew", pady=(12, 0))
        ttk.Checkbutton(gf, text="顯示上方的「下一步」提示列", variable=gv, style="Neutral.TCheckbutton").pack(anchor="w")
        tk.Label(gf, text="每一頁的流程、⌕ 我想要…、▶ 帶我走一次", bg=T.CARD, fg=T.MUTED, font=T.font(8), justify="left",
                 anchor="w").pack(anchor="w", fill="x", padx=(T.px(22), 0))
        self.vars["_guide_bar"] = gv
        # 多條曲線的配色（預設色盲友善）
        from ..core import plotstyle as PS
        tk.Label(body, text="曲線配色", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=6, column=0, sticky="w",
                                                                                 pady=(12, 0))
        pf = tk.Frame(body, bg=T.CARD)
        pf.grid(row=6, column=1, sticky="w", pady=(12, 0))
        pv = tk.StringVar(value=self.app.state.get("palette") or PS.DEFAULT_PALETTE)
        self.palette_cb = ttk.Combobox(pf, textvariable=pv, values=list(PS.PALETTES), state="readonly", width=20)
        self.palette_cb.pack(side="left")
        sw = tk.Frame(pf, bg=T.CARD)
        sw.pack(side="left", padx=(8, 0))

        def swatch(*_):
            for w in sw.winfo_children():
                w.destroy()
            for c in PS.PALETTES.get(pv.get(), [])[:8]:
                tk.Frame(sw, bg=c, width=T.px(12), height=T.px(12)).pack(side="left", padx=1)
        pv.trace_add("write", swatch)
        swatch()
        self.vars["_palette"] = pv
        tb = tk.BooleanVar(value=self.app.state.get("list_thumbs", True) is not False)       # v0.114
        ttk.Checkbutton(body, text="清單前面放小圖（曲線、影像、樣品的剖面）", variable=tb, style="Neutral.TCheckbutton").grid(
            row=8, column=1, sticky="w", pady=(12, 0))
        tk.Label(body, text="在背景讀，只讀看得到的那幾個；大檔打開過才有。舊電腦模式不會為了小圖去讀檔。", bg=T.CARD, fg=T.MUTED, font=T.font(8),
                 justify="left", anchor="w").grid(row=9, column=1, sticky="w", padx=(T.px(22), 0))
        self.vars["_list_thumbs"] = tb
        tk.Label(body, text="好幾條曲線疊在一起時的顏色；色盲友善的配色紅綠色盲也分得出來（印成黑白也比較好認）。",
                 bg=T.CARD, fg=T.MUTED, font=T.font(8), justify="left", anchor="w").grid(row=7, column=1, sticky="w")

    def _perf_tab(self, nb):
        """v0.66：舊電腦模式、快取、清理暫存（原本在「外觀」裡）。"""
        body = self._tab(nb, "效能與清理")
        tk.Label(body, text="效能", bg=T.CARD, fg=T.FAINT, font=T.font(9, "bold")).grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(0, 4))
        from ..core import machine
        inf = machine.info()
        why = machine.is_old_pc(inf, getattr(self.app, "last_switch_ms", None))
        lv = tk.BooleanVar(value=bool(self.app.state.get("low_power")))
        ttk.Checkbutton(body, text="舊電腦模式（比較省資源；重新開啟後完全生效）", variable=lv, style="Neutral.TCheckbutton").grid(
            row=9, column=1, sticky="w")
        self.vars["_low_power"] = lv
        tk.Label(body, text=f"這台電腦：{machine.describe(inf)}" + ("　→ 建議開啟（" + "、".join(why) + "）" if why else ""),
                 bg=T.CARD, fg=T.WARNING if why else T.MUTED, font=T.font(9), justify="left", anchor="w").grid(
            row=10, column=1, sticky="w")
        tk.Label(body, text="開了以後：背景工作少開一條、Flake 定位的照片在畫面上用小一點的版本（對位還是用原尺寸）、"
                            "滑鼠移到圖上的讀值少更新幾次、照片縮圖少留一些、讀過的檔案快取上限 100 MB。",
                 bg=T.CARD, fg=T.MUTED, font=T.font(8), justify="left", anchor="w").grid(row=11, column=1, sticky="w")
        self.cache_lab = tk.Label(body, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")
        self.cache_lab.grid(row=12, column=1, sticky="ew", pady=(8, 0))
        ttk.Button(body, text="清除快取", style="Neutral.Small.TButton", command=self.clear_cache).grid(
            row=13, column=1, sticky="w", pady=(4, 0))
        self._show_cache()
        cr = WrapRow(body, bg=T.CARD, padx=6)
        cr.grid(row=14, column=1, sticky="ew", pady=(12, 0))
        cr.add(ttk.Button(cr, text="⌫ 清理暫存", style="Neutral.Small.TButton", command=self.clean_temp))
        cr.add(ttk.Button(cr, text="⌧ 看大小再清…", style="Neutral.Small.TButton",          # v0.60：暫存、紀錄檔、範例資料
                          command=self.open_cleanup))
        self.tmp_count = cr.add(tk.Label(cr, text="（算有幾個可以清…）", bg=T.CARD, fg=T.MUTED, font=T.font(9)))
        self._count_temp()
        self.tmp_lab = tk.Label(body, text="「⌫ 清理暫存」：一按就刪暫存資料夾裡沒在用的 Magic Tool 殘留（magic_ 開頭、超過 1 小時沒動過）"
                                           "和舊版留下的空 tmp 資料夾；正在用的、別的程式的都不會動。"
                                           "「⌧ 看大小再清…」：先列出暫存、紀錄檔和截圖、範例資料各多大，勾了再清。",
                                bg=T.CARD, fg=T.MUTED, font=T.font(8), wraplength=T.px(520), justify="left", anchor="w")
        self.tmp_lab.grid(row=15, column=1, sticky="ew")

    def open_cleanup(self):
        from .cleanup_dialog import open_dialog
        return open_dialog(self.app)

    def _show_cache(self):
        from .. import readers
        n, used, cap, hit, miss = readers.cache_stats()
        self.cache_lab.configure(text=f"讀過的檔案快取（每一頁共用）：{n} 個檔、{used / 1e6:.0f} / {cap / 1e6:.0f} MB；"
                                      f"沒有重讀 {hit} 次")

    def clear_cache(self):
        from .. import readers
        readers.clear_cache()
        self._show_cache()
        self.app.status("已清除讀過的檔案快取（下次會重讀檔案）", "ok")

    def _count_temp(self):
        """按鈕旁邊先顯示「目前有 N 個可以清」（背景算：暫存資料夾可能很多檔案）。"""
        from ..yeep_core import tmpfiles as TMP
        app = self.app

        def work():
            n = len(TMP.find_old("magic_", TMP.MANUAL_AGE_S, empty_tmp=True))
            app.post(("call", lambda: self._show_count(n)))
        app.submit(work)

    def _show_count(self, n):
        self.temp_count_n = n
        try:
            self.tmp_count.configure(text=f"目前有 {n} 個可以清" if n else "目前沒有要清的",
                                     fg=T.WARN_FG if n else T.MUTED)
        except tk.TclError:                                   # 設定視窗已經關了
            pass

    def clean_temp(self):
        """⌫ 清理暫存：在背景找、刪，完成後顯示找到幾個、刪了幾個（yeep_core/tmpfiles.clean）。"""
        from ..yeep_core import tmpfiles as TMP
        self.tmp_lab.configure(text="清理中…", fg=T.MUTED)
        app = self.app

        def work():
            res = TMP.clean("magic_", TMP.MANUAL_AGE_S, empty_tmp=True)
            app.post(("call", lambda: self._temp_cleaned(res)))
        app.submit(work)

    def _temp_cleaned(self, res):
        from ..yeep_core import tmpfiles as TMP
        msg = TMP.describe(res)
        self.last_clean = res
        try:
            self.tmp_lab.configure(text="⌫ " + msg, fg=T.WARN_FG if res["failed"] else T.MUTED)
        except tk.TclError:                                   # 設定視窗已經關了
            pass
        self.app.status("⌫ " + msg, "warn" if res["failed"] else "ok")
        self._count_temp()

    def _keys_tab(self, nb):
        """v0.47：自己幫常用的按鈕加快捷鍵（每一頁分開設）。"""
        from . import hotkeys as HK
        body = self._tab(nb, "快捷鍵")
        fit_label(tk.Label(body, text="任何一頁的按鈕都可以自己加快捷鍵（例如 Ctrl+Shift+R = 量距離、F6 = 存設計檔）。"
                                      "每一頁分開設，同一個鍵在不同頁可以做不同的事；已經有用途的鍵會提醒。改了馬上生效。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(2, 8))
        ttk.Button(body, text="⌨ 開啟快捷鍵設定…", style="Neutral.Accent.TButton",
                   command=lambda: HK.open_dialog(self.app)).grid(row=1, column=0, sticky="w")
        tbl = HK.table(self.app)
        names = guide.PAGE_NAMES
        lines = [f"{names.get(k, k)}：" + "、".join(f"{v} = {guide.norm(lab)}" for lab, v in m.items())
                 for k, m in tbl.items() if isinstance(m, dict) and m]
        fit_label(tk.Label(body, text="\n".join(lines) if lines else "還沒有設任何自訂快捷鍵",
                           bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w", justify="left"), 6).grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    def _ai_tab(self, nb):
        """✱ AI 連線：權限（馬上生效）、操作紀錄、接上 Claude Desktop / Claude Code。"""
        from .ai_link import build_settings_tab
        body = self._tab(nb, "AI 連線")
        if getattr(self.app, "ai", None) is not None:
            build_settings_tab(self, body)

    def _update_tab(self, nb):
        from .. import updater
        body = self._tab(nb, "連線與更新")
        rel = updater.read_release()
        tk.Label(body, text=f"目前版本 v{__version__}", bg=T.CARD, fg=T.TEXT, font=T.font(12, "bold")).grid(
            row=0, column=0, sticky="w")
        tk.Label(body, text=f"更新來源：github.com/{rel.get('repo', '（未設定）')}（{rel.get('branch', 'main')}）",
                 bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=1, column=0, columnspan=3, sticky="w")
        row = tk.Frame(body, bg=T.CARD)
        row.grid(row=2, column=0, columnspan=3, sticky="w", pady=8)
        ttk.Button(row, text="檢查更新", style="Neutral.Small.TButton", command=self.app.check_update_manual).pack(side="left")
        ttk.Button(row, text="還原上一版", style="Neutral.Small.TButton", command=self.rollback).pack(side="left", padx=6)
        tk.Label(row, text="收更新前留幾份舊版本", bg=T.CARD, fg=T.TEXT, font=T.font(9)).pack(side="left", padx=(12, 4))
        kv = tk.StringVar(value=str(updater.backups_to_keep(self.cfg)))         # v0.60：本來固定 3 份
        ttk.Spinbox(row, from_=1, to=10, textvariable=kv, width=4).pack(side="left")
        self.vars["update_backups"] = kv
        n_b = len(updater.list_backups())
        tk.Label(row, text=f"（現在有 {n_b} 份，在 _backup 資料夾）", bg=T.CARD, fg=T.MUTED, font=T.font(8)).pack(
            side="left", padx=(4, 0))
        # v0.66：自動檢查更新、離線模式（原本在「外觀」裡）
        av = tk.BooleanVar(value=self.app.state.get("auto_update_check", True))
        uf = tk.Frame(body, bg=T.CARD)
        uf.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        ttk.Checkbutton(uf, text="開啟時與每 30 分鐘自動檢查更新", variable=av, style="Neutral.TCheckbutton").pack(anchor="w")
        self.vars["_auto_update"] = av
        # v0.111：穩定版。沒勾（預設）= 只收標成穩定版的那一版；還沒有標的時候和以前一樣收最新的
        lv = tk.BooleanVar(value=self.app.state.get("update_channel") == "latest")
        lc = ttk.Checkbutton(uf, text="也收還在試用的新版本（不等穩定版）", variable=lv, style="Neutral.TCheckbutton")
        lc._tip_text = ("沒勾：只會收到標成「穩定版」的版本（維護的人自己用過、確定沒問題才標），比較新的先不通知你。\n"
                        "勾了：一發佈就收到最新的。\n還沒有標穩定版的時候，兩種都一樣收最新的。每一版照舊都要先通過雲端測試才會發佈")
        lc.pack(anchor="w", pady=(6, 0))
        self.vars["_update_latest"] = lv
        from ..core import offline as _OF                    # 和 LowTempAnalysis 共用的開關（那邊剛切換也看得到）
        off_now = _OF.mode(fresh=True)
        ov = tk.BooleanVar(value=off_now)     # v0.63
        ttk.Checkbutton(uf, text="離線模式", variable=ov, style="Neutral.TCheckbutton").pack(anchor="w", pady=(6, 0))
        tk.Label(uf, text="不自動連網（也不檢查更新）；要上傳的先排隊，按 ☁ 現在送出或關掉時才送", bg=T.CARD,
                 fg=T.MUTED, font=T.font(8), justify="left", anchor="w").pack(anchor="w", fill="x", padx=(T.px(22), 0))
        self.vars["_offline"] = ov
        rep = tk.Frame(body, bg=T.WARN_BG, padx=10, pady=8)
        rep.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        tk.Label(rep, text="出問題了嗎？", bg=T.WARN_BG, fg=T.WARN_FG, font=T.font(10, "bold")).pack(anchor="w")
        tk.Label(rep, text="把 error.log、crash.log、卡頓紀錄和電腦環境打包成一個 zip（放在桌面），直接傳給維護軟體的人。"
                           "不包含量測資料、蝕刻紀錄和金鑰。", bg=T.WARN_BG, fg=T.WARN_FG, font=T.font(9),
                 wraplength=T.px(520), justify="left").pack(anchor="w", pady=(2, 6))
        ttk.Button(rep, text="▢ 打包錯誤紀錄", style="Neutral.Small.TButton", command=self.make_report).pack(anchor="w")
        from .stallwatch import summary
        n, worst, top = summary(str(S.log_dir() / "stall.log"))
        tk.Label(rep, text=(f"卡頓紀錄：最近 30 天畫面停住超過 1 秒 {n} 次，最久 {worst:.1f} 秒" +
                            (f"（最常在 {top}）" if top else "") + "；打包時會一起帶上。") if n else
                 "卡頓紀錄：最近 30 天沒有畫面停住超過 1 秒的情況。",
                 bg=T.WARN_BG, fg=T.WARN_FG, font=T.font(8), justify="left", anchor="w").pack(anchor="w", pady=(6, 0))
        txt = tk.Text(body, height=16, wrap="word", font=T.font(9), bg=T.TEXT_BG, bd=0, highlightthickness=1,
                      highlightbackground=T.BORDER)
        txt.grid(row=3, column=0, columnspan=3, sticky="nsew")
        for v, d, notes in updater.all_notes(rel):
            txt.insert("end", f"v{v}" + (f"　{d}" if d else "") + "\n")
            for n in notes:
                txt.insert("end", f"  ‧ {n}\n")
            txt.insert("end", "\n")
        txt.configure(state="disabled")

    # ------------------------------------------------------------------ 動作
    def collect(self):
        cfg = copy.deepcopy(self.cfg)
        for key, var in self.vars.items():
            if key.startswith("_"):
                continue
            val = var.get()
            if "." in key:
                a, b = key.split(".", 1)
                cfg.setdefault(a, {})[b] = val
            else:
                cfg[key] = val
        try:
            cfg["dpi"] = int(float(cfg.get("dpi", 200)))
        except ValueError:
            cfg["dpi"] = 200
        from .. import updater
        cfg["update_backups"] = updater.backups_to_keep(cfg)              # v0.60：1 ～ 10 份
        return cfg

    def save(self):
        cfg = self.collect()
        st = self.app.state
        label = self.vars["_ui_scale"].get()
        new_scale = next((v for l, v in T.SCALE_CHOICES if l == label), "auto")
        restart_needed = new_scale != st.get("ui_scale", "auto")
        st["ui_scale"] = new_scale
        new_theme = next((k for l, k in T.theme_choices() if l == self.vars["_theme"].get()), "B")
        if new_theme != st.get("theme", T.DEFAULT_THEME):
            restart_needed = True
        st["theme"] = new_theme
        st["auto_update_check"] = bool(self.vars["_auto_update"].get())
        channel = "latest" if self.vars["_update_latest"].get() else "stable"
        if channel != st.get("update_channel", "stable"):
            st.pop("skip_version", None)                              # 換了頻道：之前按「稍後」跳過的版本不算
        st["update_channel"] = channel
        off = getattr(self.app, "offline", None)
        if off is not None:
            off.set_mode(bool(self.vars["_offline"].get()))           # v0.63：馬上生效（關掉時馬上送待送的）
        else:
            from ..core import offline as _OF
            _OF.set_mode(bool(self.vars["_offline"].get()))
        low = bool(self.vars["_low_power"].get())
        if low != bool(st.get("low_power")):
            restart_needed = True
        st["low_power"] = low
        st["low_power_asked"] = True
        from ..core import plotstyle as PS
        pal = self.vars["_palette"].get()
        if pal != (st.get("palette") or PS.DEFAULT_PALETTE):
            st["palette"] = PS.set_palette(pal)
            cur = getattr(self.app, "current", None)
            if cur is not None and hasattr(cur, "schedule_plot") and getattr(cur, "last", None) is not None:
                cur.schedule_plot(0)                       # 換配色：目前的圖重畫一次
        st["list_thumbs"] = bool(self.vars["_list_thumbs"].get())
        from .list_thumbs import refresh_all
        refresh_all(self.app)
        st["save_preview"] = bool(self.vars["_save_preview"].get())
        st["export_ask"] = bool(self.vars["_export_ask"].get())       # v0.49
        self.app.show_guide_bar(bool(self.vars["_guide_bar"].get()))
        self.app.save_state_soon()
        self.app.apply_settings(cfg)
        self.destroy()
        self.app.status("設定已儲存" + ("（外觀、介面大小、舊電腦模式重新開啟後套用）" if restart_needed else ""), "ok")

    def test_sheet(self):
        from .sheet_setup import run_check
        cfg = self.collect()
        self.test_lab.configure(text="連線中…", fg=T.MUTED)
        run_check(self.app, cfg, self.show_test, getattr(self, "_check", None))

    def show_test(self, msg, ok, cols=None):
        """測試連線的結果；讀得到標題列時，下面列出欄位對照（方便先在 AppSheet 對好欄位）。"""
        try:
            if not self.test_lab.winfo_exists():
                return
        except tk.TclError:
            return
        self.test_lab.configure(text=msg, fg=T.SUCCESS if ok else T.ERROR)
        if cols:
            self.cols_view.show(cols)
            self.cols_view.grid()
        else:
            self.cols_view.grid_remove()

    def open_script_guide(self):
        from .sheet_setup import ScriptGuide
        return ScriptGuide(self.app, self, check=getattr(self, "_check", None))

    def paste_code(self, text=None):
        from ..etching import gsync
        if text is None:
            try:
                text = self.clipboard_get()
            except tk.TclError:
                text = ""
        try:
            d = gsync.parse_code(text)
        except gsync.SheetError as e:
            messagebox.showerror("團隊設定碼", f"{e}\n\n請先把設定碼整段複製起來，再按這個按鈕。", parent=self)
            return False
        for k, v in d.items():
            self.vars[f"etching.{k}"].set(v)
        self.vars["etching.gsheet_enabled"].set(True)
        self.test_lab.configure(text="已貼上設定碼（按「儲存」才會生效），正在測試…", fg=T.MUTED)
        self.test_sheet()
        return True

    def copy_code(self):
        from ..etching import gsync
        try:
            code = gsync.make_code(self.collect())
        except gsync.SheetError as e:
            messagebox.showinfo("團隊設定碼", str(e), parent=self)
            return None
        self.clipboard_clear()
        self.clipboard_append(code)
        messagebox.showinfo("團隊設定碼", "已複製。請私下傳給同事（LINE、email…），他們在這裡按「⇓ 貼上團隊設定碼」。\n\n"
                                     "設定碼裡有通行碼，不要貼在公開的地方（GitHub、公開群組）。", parent=self)
        return code

    def save_team_file(self, ask=True):
        """把團隊設定碼存成工具資料夾裡的 team_sheet_secret.txt：同事拿到含這個檔的 MagicTool 資料夾，打開就自動接上。"""
        from ..etching import gsync
        try:
            path = gsync.write_team_file(self.collect())
        except gsync.SheetError as e:
            messagebox.showinfo("團隊設定檔", str(e), parent=self)
            return None
        except OSError as e:
            messagebox.showerror("團隊設定檔", f"存不進工具資料夾：{e}", parent=self)
            return None
        if ask:
            messagebox.showinfo(
                "團隊設定檔",
                f"已存好：{path}\n\n"
                "把整個 MagicTool 資料夾（含這個檔）複製給同事，或把這個檔放進同事的 MagicTool 資料夾："
                "他們打開軟體就會自動接上實驗室的蝕刻紀錄表單，不用貼設定碼。\n\n"
                "這個檔不會上傳到 GitHub（publish、收更新都會排除），自動更新也不會刪掉它。"
                "裡面有通行碼，只私下給實驗室成員。", parent=self)
        return path

    def copy_script(self):
        from ..etching import gsync
        self.clipboard_clear()
        self.clipboard_append(gsync.script_code())
        messagebox.showinfo("Apps Script 程式碼", "已複製。\n\n開啟試算表 → 擴充功能 → Apps Script → 把原本的程式刪掉、貼上 → 儲存，"
                                           "接著照「❏ 設定教學」做（執行 setupToken、部署成網頁應用程式）。", parent=self)

    def open_sheet_guide(self):
        from ..core.settings import TOOL_ROOT
        p = os.path.join(str(TOOL_ROOT), "Google Sheet 團隊設定.md")
        self.app.open_path(p)

    def make_report(self, note=""):
        from ..core.report import make_report, open_folder
        try:
            fp = make_report(note=note)
        except Exception as e:
            messagebox.showerror("打包錯誤紀錄", f"打包失敗：{e}", parent=self)
            return None
        try:
            self.clipboard_clear()
            self.clipboard_append(str(fp))
        except tk.TclError:
            pass
        self.app.status(f"已打包錯誤紀錄：{fp}", "ok", open_path=str(fp.parent))
        if messagebox.askyesno("打包錯誤紀錄", f"已存好：\n{fp}\n\n（路徑已複製）把這個 zip 傳給維護軟體的人就可以了。\n\n要打開資料夾嗎？",
                               parent=self):
            open_folder(fp.parent)
        return fp

    def rollback(self):
        from .. import updater
        if updater.is_dev_folder():
            messagebox.showinfo("還原", "這是開發用資料夾（有 .git），請用 GitHub Desktop 還原。", parent=self)
            return
        if not messagebox.askyesno("還原上一版", "要還原到上一次更新前的版本嗎？", parent=self):
            return
        try:
            name = updater.rollback()
        except Exception as e:
            messagebox.showerror("還原", str(e), parent=self)
            return
        messagebox.showinfo("還原", f"已還原：{name}\n接下來會重新開啟軟體。", parent=self)
        self.app.restart()
