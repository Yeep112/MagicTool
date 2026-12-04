"""「存圖」小視窗（v0.28）：先看存出來的樣子，確認標題和大小再存。

左邊：要存的（修正後 / 原始 / 對比）、範圍（整張 / 只存其中一張）、標題（顯示 / 改字）、大小（填滿視窗 / 固定 / 期刊尺寸）、格式。
右邊：預覽縮圖 = 用存圖一模一樣的設定（dpi、裁邊、期刊尺寸）畫一張小的；下面寫存出來是幾 × 幾 pixel（期刊尺寸也寫 mm）。
改了任何一項，0.3 秒後重畫預覽（在主執行緒：matplotlib 的圖是 Tk 的，只能在這裡畫；小圖很快）。
標題、大小會直接改右邊的圖（和「🎨 圖標題與樣式」是同一個設定），存完不會變回去。
"""
from __future__ import annotations

import io
import os
import tkinter as tk
from tkinter import filedialog, ttk

from . import theme as T
from .widgets import Paned, ScrollFrame, WrapRow, fit_label, fit_window

FORMATS = ("png", "jpg", "pdf", "svg")
SCOPE = "只有這張圖"


class SaveFigDialog(tk.Toplevel):
    def __init__(self, page):
        super().__init__(page.app.root)
        from ..core import rawview as RV
        from .figure_panel import SIZE_MODES
        from .fig_tools import panel_axes
        self.page, self.app = page, page.app
        self.key = page.key
        self.title("存圖")
        self.configure(bg=T.CARD)
        self.transient(page.app.root)
        fit_window(self, T.px(980), T.px(620), T.px_min(640), T.px_min(460))
        a = T.accent(self.key)
        self.renders = 0
        self.last_ms = 0.0
        self.out_px = None
        self._job = None
        self._title_job = None
        self._img = None
        last = page.last
        self.has_views = RV.has(last["analysis"])
        self.panels = [name for _, name in panel_axes(page.right.fig)]
        self.view_var = tk.StringVar(value=page._view_now if self.has_views else RV.CORRECTED)
        self.panel_var = tk.StringVar(value="all")
        text, _ = page.title_effective()
        self.show_title = tk.BooleanVar(value=bool(text))
        self.title_var = tk.StringVar(value=text or page.current.name)
        self.size_var = tk.StringVar(value=page.right.size_var.get())
        fmt = str(self.app.settings.get("fig_format", "png")).lower()
        self.fmt_var = tk.StringVar(value=fmt if fmt in FORMATS else "png")
        self.pref_var = tk.BooleanVar(value=bool(self.app.state.get("save_preview", True)))
        # ---- 標題列
        head = tk.Frame(self, bg=a["main"], padx=14, pady=8)
        head.pack(fill="x")
        tk.Label(head, text="💾 存圖：先看存出來的樣子", bg=a["main"], fg="white", font=T.font(12, "bold")).pack(side="left")
        # ---- 下面
        bot = tk.Frame(self, bg=T.SUBTLE, padx=12, pady=8)
        bot.pack(side="bottom", fill="x")
        br = WrapRow(bot, bg=T.SUBTLE, padx=4)
        br.pack(side="right")
        self.save_btn = br.add(ttk.Button(br, text="💾 存檔…", style=f"{self.key}.Accent.TButton", command=self.save))
        br.add(ttk.Button(br, text="取消", style="Neutral.Ghost.TButton", command=self.destroy))
        self.pref_chk = ttk.Checkbutton(bot, text="每次存圖都先看預覽", variable=self.pref_var,
                                        style=f"{self.key}.TCheckbutton", command=self._pref_changed)
        self.pref_chk._tip_text = "取消勾：之後按「存圖」直接選檔名（⚙ 設定 → 資料夾可以再打開）"
        self.pref_chk.pack(side="left", anchor="w")
        # ---- 中間：左邊選項、右邊預覽
        pw = Paned(self, orient="horizontal", bg=T.BORDER)
        pw.pack(fill="both", expand=True)
        left = ScrollFrame(pw, bg=T.CARD)
        right = tk.Frame(pw, bg=T.SUBTLE, padx=12, pady=10)
        pw.add_pane(left, stretch=False, size=T.px(320), minsize=T.px(250))
        pw.add_pane(right, stretch=True, minsize=T.px(300))
        b = left.body
        b.configure(padx=12, pady=8)
        if self.has_views:
            self._sec(b, "要存的", a)
            for v in RV.VIEWS:
                ttk.Radiobutton(b, text=RV.SAVE_LABELS[v].replace("存", "", 1), value=v, variable=self.view_var,
                                style=f"{self.key}.TRadiobutton", command=self.refresh_soon).pack(anchor="w")
        if len(self.panels) >= 2:
            self._sec(b, "範圍", a)
            ttk.Radiobutton(b, text="整張圖", value="all", variable=self.panel_var, style=f"{self.key}.TRadiobutton",
                            command=self.refresh_soon).pack(anchor="w")
            for k, name in enumerate(self.panels):
                ttk.Radiobutton(b, text=f"只存 {k + 1}. {name[:30]}", value=str(k), variable=self.panel_var,
                                style=f"{self.key}.TRadiobutton", command=self.refresh_soon).pack(anchor="w")
        self._sec(b, "標題", a)
        ttk.Checkbutton(b, text="顯示標題", variable=self.show_title, style=f"{self.key}.TCheckbutton",
                        command=self._title_toggled).pack(anchor="w")
        self.title_entry = ttk.Entry(b, textvariable=self.title_var)
        self.title_entry.pack(fill="x", pady=(2, 0))
        self.title_var.trace_add("write", lambda *x: self._title_typed())
        fit_label(tk.Label(b, text="可以用 {日期}、{檔名}、{功能}；只改這張圖的標題（和「🎨 圖標題與樣式」同一個設定）",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left", wraplength=T.px(280)),
                  6).pack(fill="x")
        self._sec(b, "大小", a)
        self.size_cb = ttk.Combobox(b, textvariable=self.size_var, values=SIZE_MODES, state="readonly")
        self.size_cb.pack(fill="x")
        self.size_cb.bind("<<ComboboxSelected>>", lambda e: self._size_changed())
        self.size_lab = fit_label(tk.Label(b, text="", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left",
                                           wraplength=T.px(280)), 6)
        self.size_lab.pack(fill="x")
        self._sec(b, "格式", a)
        fr = WrapRow(b, bg=T.CARD, padx=4)
        fr.pack(fill="x")
        for f in FORMATS:
            fr.add(ttk.Radiobutton(fr, text=f.upper(), value=f, variable=self.fmt_var, style=f"{self.key}.TRadiobutton"))
        # 預覽
        tk.Label(right, text="存出來的樣子", bg=T.SUBTLE, fg=T.TEXT, font=T.font(10, "bold"), anchor="w").pack(fill="x")
        self.prev_host = tk.Frame(right, bg=T.SUBTLE)
        self.prev_host.pack(fill="both", expand=True, pady=(6, 6))
        self.prev = tk.Label(self.prev_host, bg="#ffffff", bd=1, relief="solid", text="畫預覽中…", fg=T.MUTED)
        self.prev.place(relx=0.5, rely=0.5, anchor="center")
        self.info = fit_label(tk.Label(right, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9), anchor="w", justify="left"), 6)
        self.info.pack(fill="x")
        self.prev_host.bind("<Configure>", lambda e: self.refresh_soon(150))
        self._size_text()
        self.after(60, self.refresh)

    def _sec(self, parent, text, a):
        tk.Label(parent, text=text, bg=T.CARD, fg=a["text"], font=T.font(10, "bold"), anchor="w").pack(fill="x", pady=(10, 2))

    # ------------------------------------------------------------------ 選項
    def view(self):
        return self.view_var.get() if self.has_views else None

    def panel(self):
        v = self.panel_var.get()
        return None if v == "all" else int(v)

    def _pref_changed(self):
        self.app.state["save_preview"] = bool(self.pref_var.get())
        self.app.save_state_soon()

    def _title_typed(self):
        if not self.show_title.get():
            return
        if self._title_job is not None:
            self.after_cancel(self._title_job)
        self._title_job = self.after(400, self._apply_title)

    def _title_toggled(self):
        self._apply_title()

    def _apply_title(self):
        self._title_job = None
        pg = self.page
        if self.show_title.get():
            pg.title_set(SCOPE, self.title_var.get().strip() or pg.current.name)
        else:
            pg.title_remove(SCOPE)
        try:
            pg.right.title_scope.set(SCOPE)
        except (AttributeError, tk.TclError):
            pass
        pg.right.sync_title()
        pg.right.restyle()
        self.refresh_soon(250)

    def _size_changed(self):
        r = self.page.right
        if r.size_var.get() != self.size_var.get():
            r.size_var.set(self.size_var.get())
            r._style_changed()
        self._size_text()
        self.refresh_soon(350)

    def _size_text(self):
        from .figure_panel import JOURNAL
        mm = JOURNAL.get(self.size_var.get())
        kw = self.page.save_kw()
        if mm:
            txt = f"期刊尺寸：{mm[0]:g} × {mm[1]:g} mm、{kw['dpi']} dpi，不裁邊（放進論文不用再縮放，字的 pt 就是印出來的大小）"
        else:
            txt = f"{kw['dpi']} dpi、四周空白自動裁掉（「固定大小」的寬高在「🎨 圖標題與樣式」改；dpi 在 ⚙ 設定）"
        self.size_lab.configure(text=txt)

    # ------------------------------------------------------------------ 預覽
    def refresh_soon(self, ms=300):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        try:
            self._job = self.after(ms, self.refresh)
        except tk.TclError:
            self._job = None

    def refresh(self):
        """用存圖一模一樣的設定畫一張小的 → 右邊的預覽；回傳存出來的 (寬, 高) pixel。"""
        import time
        from PIL import Image, ImageTk
        self._job = None
        if not self.winfo_exists() or self.page.last is None:
            return None
        hw = max(120, self.prev_host.winfo_width() - 16)
        hh = max(120, self.prev_host.winfo_height() - 16)
        t0 = time.perf_counter()
        buf = io.BytesIO()
        with self.page.figure_as(self.view(), self.panel()) as (fig, kw):
            w_in, h_in = fig.get_size_inches()
            dpi = max(20.0, min(150.0, min(hw / max(w_in, 1e-3), hh / max(h_in, 1e-3))))
            fig.savefig(buf, format="png", dpi=dpi, **({"bbox_inches": kw["bbox_inches"]} if "bbox_inches" in kw else {}))
            save_dpi = kw["dpi"]
        buf.seek(0)
        im = Image.open(buf)
        im.load()
        f = min(1.0, hw / im.width, hh / im.height)
        if f < 1.0:
            im = im.resize((max(1, int(im.width * f)), max(1, int(im.height * f))), Image.LANCZOS)
        self.out_px = (int(round(im.width / f * save_dpi / dpi)), int(round(im.height / f * save_dpi / dpi)))
        self.prev_img = im
        self._img = ImageTk.PhotoImage(im)
        self.prev.configure(image=self._img, text="")
        self.last_ms = (time.perf_counter() - t0) * 1000
        self.renders += 1
        from .figure_panel import JOURNAL
        mm = JOURNAL.get(self.size_var.get())
        txt = f"存出來：{self.out_px[0]} × {self.out_px[1]} pixel（{save_dpi} dpi" + \
              (f"、{mm[0]:g} × {mm[1]:g} mm）" if mm else "）")
        t = self.page.figure_title() if self.show_title.get() else ""
        txt += f"　標題：{t}" if t else "　（沒有標題）"
        self.info.configure(text=txt)
        return self.out_px

    # ------------------------------------------------------------------ 存
    def save(self, path=None):
        pg = self.page
        if self._title_job is not None:                  # 剛打完標題還沒套用：先套用
            self.after_cancel(self._title_job)
            self._apply_title()
        fmt = self.fmt_var.get()
        if path is None:
            d = pg._out_dir()
            d.mkdir(parents=True, exist_ok=True)
            base = pg.default_fig_name(self.view(), self.panel())
            path = filedialog.asksaveasfilename(parent=self, title="存圖（檔名可以直接改）", initialdir=str(d),
                                                initialfile=f"{base}.{fmt}", defaultextension=f".{fmt}",
                                                filetypes=[(f.upper(), f"*.{f}") for f in (fmt,) + tuple(x for x in FORMATS if x != fmt)])
            if not path:
                return None
        if not os.path.splitext(path)[1]:
            path += f".{fmt}"
        out = pg._save_figure(self.view(), path, self.panel())
        if out:
            self.destroy()
        return out
