"""Raman 頁的「▥ 材料資料庫」「⟷ 厚度校正」視窗。資料在 magic/raman/materials.py。"""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from ..raman import materials as M
from . import theme as T
from .drafts import DraftMixin
from .widgets import fit_label, fit_window

KEY = "Raman"


def refresh_material_choices(page):
    """加了材料之後：每個分析的「材料」下拉選單換成新的清單。"""
    M.refresh_names()
    for panel in getattr(page, "param_panels", {}).values():
        w = getattr(panel, "widgets", {}).get("material")
        if w is not None:
            try:
                w.configure(values=list(M.NAMES))
            except tk.TclError:
                pass


class MaterialDBDialog(DraftMixin, tk.Toplevel):
    """看內建材料的峰位；加自己的材料、或存一份自己版本的峰位（同名的會蓋掉內建的）。"""
    def __init__(self, page, draft=None, draft_kind=None):
        tk.Toplevel.__init__(self, page.app.root)
        self.page, self.app = page, page.app
        self.title("Raman 材料資料庫")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(page.app.root)
        fit_window(self, T.px(820), T.px(560), T.px_min(560), T.px_min(380))
        from .dialog_head import add_head
        add_head(self, "▤ Raman 材料資料庫", KEY, sub="峰位、層數規則；可以加自己的")
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.close).pack(side="right")
        self.save_btn = ttk.Button(bf, text="⇩ 存成我的版本", style=f"{KEY}.Accent.TButton", command=self.save)
        self.save_btn.pack(side="right", padx=(0, 6))
        ttk.Button(bf, text="＋ 新材料", style=f"{KEY}.Small.TButton", command=self.new).pack(side="left")
        self.del_btn = ttk.Button(bf, text="刪除我的版本", style=f"{KEY}.Danger.TButton", command=self.delete)
        self.del_btn.pack(side="left", padx=(6, 0))
        body = tk.Frame(self, bg=T.CARD)
        body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg=T.CARD)
        left.pack(side="left", fill="y")
        self.lst = tk.Listbox(left, width=18, exportselection=False, font=T.font(10), activestyle="none")
        self.lst.pack(side="left", fill="y")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.lst.yview)
        sb.pack(side="left", fill="y")
        self.lst.configure(yscrollcommand=sb.set)
        self.lst.bind("<<ListboxSelect>>", lambda e: self.show())
        right = tk.Frame(body, bg=T.CARD, padx=12)
        right.pack(side="left", fill="both", expand=True)
        r1 = tk.Frame(right, bg=T.CARD)
        r1.pack(fill="x")
        tk.Label(r1, text="名稱", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.name_var = tk.StringVar()
        ttk.Entry(r1, textvariable=self.name_var, width=18).pack(side="left", padx=(6, 12))
        tk.Label(r1, text="主峰", bg=T.CARD, font=T.font(9)).pack(side="left")
        self.main_var = tk.StringVar()
        ttk.Entry(r1, textvariable=self.main_var, width=10).pack(side="left", padx=(6, 0))
        fit_label(tk.Label(right, text="每一行一個峰：名稱 位置 找峰半寬 說明（例如「A1g 406 9 面外」）。"
                                       "主峰 = 和 Si 算強度比、mapping 預設畫的那一個。", bg=T.CARD, fg=T.MUTED,
                           font=T.font(9), anchor="w", justify="left")).pack(fill="x", pady=(8, 2))
        # 下面幾列先排（從下往上）：視窗矮的時候變矮的是峰表，不是把最下面的字切掉
        self.msg = fit_label(tk.Label(right, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
        self.msg.pack(side="bottom", fill="x", pady=(4, 0))
        self.rule_lab = fit_label(tk.Label(right, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                                           justify="left"))
        self.rule_lab.pack(side="bottom", fill="x", pady=(6, 0))
        self.note_var = tk.StringVar()
        ttk.Entry(right, textvariable=self.note_var).pack(side="bottom", fill="x")
        tk.Label(right, text="說明", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w").pack(side="bottom", fill="x", pady=(8, 0))
        self.txt = tk.Text(right, height=8, wrap="none", font=(T.MONO_FAMILY, 10), undo=True)
        self.txt.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.fill()
        self.start_draft(self.app, draft_kind)
        if draft:                                         # 先開始暫存再放回內容：放回來的算「還沒存」
            self.apply_draft(draft)

    # ---- 自動暫存（打到一半閃退可以復原）
    def draft_key(self):
        from .drafts import key_for
        return key_for("ramanmat", self.name_var.get() or "new")

    def draft_meta(self):
        return dict(dialog="raman_material", title=self.name_var.get() or "（新材料）")

    def draft_payload(self):
        return dict(name=self.name_var.get(), main=self.main_var.get(), peaks=self.txt.get("1.0", "end-1c"),
                    note=self.note_var.get())

    def apply_draft(self, d):
        self.name_var.set(d.get("name", ""))
        self.main_var.set(d.get("main", ""))
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", d.get("peaks", ""))
        self.note_var.set(d.get("note", ""))
        self.msg.configure(text="已放回上次沒存的內容（還要按「⇩ 存成我的版本」）", fg=T.WARNING)

    def _rebase(self):
        """表單換成另一個材料（不是使用者打的）：現在的內容當作「沒改過」。"""
        if getattr(self, "_d_app", None) is None:
            return
        self._d_base = self._d_sig()
        self._d_written = None

    def _keep_edits(self):
        """要換掉表單內容前：有沒存的修改先寫進暫存（下次開程式可以復原）；之後的修改用新的暫存名稱。"""
        if getattr(self, "_d_app", None) is None:
            return False
        kept = bool(self.draft_dirty() and self.flush_draft())
        self._d_kind = None
        return kept

    def fill(self, select=None):
        self.mats = M.all_materials()
        self.lst.delete(0, "end")
        for name, m in self.mats.items():
            self.lst.insert("end", name + ("　★" if m.get("user") else ""))
        names = list(self.mats)
        i = names.index(select) if select in names else 0
        self.lst.selection_clear(0, "end")
        self.lst.selection_set(i)
        self.lst.see(i)
        self.show()

    def current(self):
        sel = self.lst.curselection()
        if not sel:
            return None
        return list(self.mats)[sel[0]]

    def show(self):
        name = self.current()
        if name is None:
            return
        kept = self._keep_edits()
        m = self.mats[name]
        self.name_var.set(name)
        self.main_var.set(m["main"])
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", M.peaks_text(m))
        self.note_var.set(m.get("note", ""))
        rule = m.get("layer") or {}
        kind = {"diff": "看兩峰間距", "presence": "看某個峰有沒有出現", "position": "看峰位", "graphene": "看 2D 峰形與比值",
                "hbn": "看 E2g 位移", "note": "只有說明"}.get(rule.get("kind"), "沒有")
        self.rule_lab.configure(text=f"層數規則：{kind}" + (f"（{rule.get('text')}）" if rule.get("text") else "")
                                + ("；★ = 自己的版本（存在設定資料夾 raman_materials.json）" if m.get("user") else ""))
        self.del_btn.state(["!disabled"] if m.get("user") else ["disabled"])
        self.msg.configure(text="剛才沒存的修改已暫存（下次開程式會問要不要復原）" if kept else "",
                           fg=T.WARNING if kept else T.MUTED)
        self._rebase()

    def new(self):
        kept = self._keep_edits()
        self.lst.selection_clear(0, "end")
        self.name_var.set("")
        self.main_var.set("")
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", "# 名稱 位置 半寬 說明\n")
        self.note_var.set("")
        self.rule_lab.configure(text="新材料：層數規則請參考文獻後自己判斷（說明欄可以寫）")
        self.msg.configure(text="打名稱和峰，按「⇩ 存成我的版本」" + ("（剛才沒存的修改已暫存）" if kept else ""),
                           fg=T.WARNING if kept else T.MUTED)
        self._rebase()

    def save(self, quiet=False):
        name = self.name_var.get().strip()
        peaks, bad = M.parse_peaks_text(self.txt.get("1.0", "end"))
        if not name:
            self.msg.configure(text="名稱是空的", fg=T.ERROR)
            return False
        if not peaks:
            self.msg.configure(text="至少要一個峰（名稱 位置 半寬）", fg=T.ERROR)
            return False
        main = self.main_var.get().strip() or peaks[0]["name"]
        if main not in [q["name"] for q in peaks]:
            self.msg.configure(text=f"主峰「{main}」不在峰的清單裡", fg=T.ERROR)
            return False
        user = M.load_user()
        base = M.BUILTIN.get(name, {})
        user[name] = dict(main=main, peaks=peaks, note=self.note_var.get().strip(),
                          layer=user.get(name, {}).get("layer") or base.get("layer") or dict(kind="note", text=""))
        try:
            M.save_user(user)
        except OSError as e:
            self.msg.configure(text=f"存不了：{e}", fg=T.ERROR)
            return False
        refresh_material_choices(self.page)
        self._rebase()
        self.clear_draft()
        self.fill(select=name)
        self.start_draft(self.app)                        # 存好之後再改：繼續自動暫存
        self.msg.configure(text=("已存。" if not bad else f"已存（看不懂的 {len(bad)} 行略過了：{bad[0][:20]}…）。")
                           + "分析的「材料」選單已更新。", fg=T.SUCCESS if not bad else T.WARNING)
        self.app.status(f"Raman 材料資料庫：已存「{name}」", "ok")
        return True

    def delete(self, confirm=True):
        name = self.current()
        user = M.load_user()
        if not name or name not in user:
            return False
        if confirm and not messagebox.askyesno("刪除", f"刪掉自己的「{name}」？" +
                                               ("（會回到內建的峰位）" if name in M.BUILTIN else ""), parent=self):
            return False
        user.pop(name, None)
        M.save_user(user)
        refresh_material_choices(self.page)
        self.fill(select=name if name in M.BUILTIN else None)
        self.app.status(f"已刪除自己的「{name}」", "ok")
        return True

    def close(self, confirm=True):
        if confirm and getattr(self, "_d_app", None) is not None and self.draft_dirty():
            if not messagebox.askyesno("關閉", "還沒存的修改要放棄嗎？\n（要留著就按「否」，再按「⇩ 存成我的版本」）",
                                       parent=self):
                return False
        self.clear_draft()
        self.destroy()
        return True


class ThicknessCalDialog(tk.Toplevel):
    """強度比 → 厚度的校正點：選一條光譜（材料峰分析的結果）、填 AFM 量的厚度 → 加一點；
    上面的圖畫出校正點和內插線（紅色 = 和其他點差很多，可能量錯），點圖上的點會選到下面那一列，可以刪。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        from .widgets import Paned
        self.page, self.app = page, page.app
        self.title("Raman 厚度校正（強度比）")
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(page.app.root)
        fit_window(self, T.px(760), T.px(660), T.px_min(520), T.px_min(440))
        from .dialog_head import add_head
        add_head(self, "⟷ 厚度校正", KEY, sub="主峰 / Si 強度比對 AFM 厚度")
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        self.add_btn = ttk.Button(bf, text="＋ 用選的光譜加一點…", style=f"{KEY}.Accent.TButton", command=self.add)
        self.add_btn.pack(side="right", padx=(0, 6))
        ttk.Button(bf, text="刪除選的", style=f"{KEY}.Danger.TButton", command=self.delete).pack(side="left")
        self.msg = fit_label(tk.Label(self, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
        self.msg.pack(side="bottom", fill="x", pady=(6, 0))
        fit_label(tk.Label(self, text="在「材料峰分析（選材料）」選 AFM 量過厚度的 flake 光譜（要看得到 Si 520.7）→ 按「＋ 用選的光譜加一點」。"
                                      "同一個材料、同一個量測設定至少 2–3 點。圖上紅色的點和其他點差很多：可能量錯，"
                                      "或厚的地方干涉讓比值往回走。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        self.src = tk.StringVar()
        r = tk.Frame(self, bg=T.CARD)
        r.pack(fill="x", pady=(8, 2))
        r.columnconfigure(1, weight=1)
        tk.Label(r, text="用哪一條", bg=T.CARD, font=T.font(9)).grid(row=0, column=0, sticky="w")
        self.src_cb = ttk.Combobox(r, textvariable=self.src, state="readonly")
        self.src_cb.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self.src_cb.bind("<<ComboboxSelected>>", lambda e: self.draw())
        self.grp = tk.StringVar()
        tk.Label(r, text="圖上看", bg=T.CARD, font=T.font(9)).grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.grp_cb = ttk.Combobox(r, textvariable=self.grp, state="readonly")
        self.grp_cb.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(4, 0))
        self.grp_cb.bind("<<ComboboxSelected>>", lambda e: self.draw())
        pw = Paned(self, orient="vertical", bg=T.CARD)
        pw.pack(fill="both", expand=True, pady=(6, 0))
        top = tk.Frame(pw, bg=T.CARD)
        self.fig = Figure(figsize=(5, 2.6), layout="constrained")
        self.ax = self.fig.add_subplot(1, 1, 1)
        self.canvas = FigureCanvasTkAgg(self.fig, top)
        self.canvas.get_tk_widget().configure(height=T.px(240))
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.mpl_connect("pick_event", self._picked)
        tf = tk.Frame(pw, bg=T.CARD)
        cols = (("material", "材料", 100), ("setup", "設定", 80), ("t", "厚度 nm", 64), ("ratio", "強度比", 72),
                ("dev", "和其他點比", 86), ("source", "來源", 140), ("time", "時間", 134))      # 134：「2026-12-27 04:32」要整個看得到
        self.tree = ttk.Treeview(tf, columns=[c for c, _, _ in cols], show="headings", height=5, style=f"{KEY}.Treeview")
        for c, t, w in cols:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), anchor="w", stretch=c == "source")
        self.tree.tag_configure("bad", foreground=T.ERROR)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        from .form import EmptyNote
        self.empty = EmptyNote(tf, "ruler", "還沒有校正點", "選一條 AFM 量過厚度的光譜，按下面的「用選的光譜加一點」", KEY, width=420)
        tf.bind("<Configure>", lambda e: self._show_empty(), add="+")
        pw.add_pane(top, minsize=T.px(130))
        pw.add_pane(tf, minsize=T.px(80))
        self.checks = {}
        self.fill()

    # ------------------------------------------------------------------ 資料
    def rows(self):
        """目前「材料峰分析」的結果裡，算得出強度比的光譜：[(標籤, 材料, 設定, 比值)]。"""
        last = getattr(self.page, "last", None)
        if not last or last["analysis"].name != "材料峰分析（選材料）":
            return []
        p = last["params"]
        out = []
        for r in last.get("data") or []:
            ratio = r.get("ratio")
            if ratio is not None and ratio == ratio:
                out.append((r["item"].label, p.get("material"), p.get("setup") or "預設", float(ratio)))
        return out

    def _groups(self):
        gs = M.cal_groups(self.d)
        for _, mat, setup, _ in self._rows:
            if (mat, setup) not in gs:
                gs.append((mat, setup))
        return gs

    def _show_empty(self):
        """一點都還沒有：清單那裡寫怎麼開始（以前是一大片空白）。太矮放不下就不寫。"""
        n = self.empty
        if not self.tree.get_children() and n.master.winfo_height() >= int(n.cget("height")) + T.px(34):
            n.place(relx=0.5, y=T.px(32), anchor="n")
        else:
            n.place_forget()

    def current_group(self):
        i = self.grp_cb.current()
        return self._grps[i] if 0 <= i < len(self._grps) else None

    def fill(self):
        self.d = M.load_cal()
        self.checks = {}
        for mat, setup in M.cal_groups(self.d):
            for c in M.cal_check(self.d, mat, setup):
                self.checks[c["i"]] = c
        self.tree.delete(*self.tree.get_children())
        for i, q in enumerate(self.d["points"]):
            c = self.checks.get(i, {})
            dev = c.get("dev", float("nan"))
            dtxt = "" if dev != dev else f"{dev * 100:+.0f}%" + ("　⚠" if c.get("flag") else "")
            self.tree.insert("", "end", iid=str(i), tags=("bad",) if c.get("flag") else (),
                             values=(q["material"], q.get("setup") or "預設", f"{q['t_nm']:g}", f"{q['ratio']:.4g}", dtxt,
                                     q.get("source", ""), q.get("time", "")))
        self._show_empty()
        rs = self.rows()
        self._rows = rs
        self.src_cb.configure(values=[f"{a}（{b}，比值 {r:.4g}）" for a, b, _, r in rs])
        keep = self.current_group() if getattr(self, "_grps", None) else None
        self._grps = self._groups()
        self.grp_cb.configure(values=[f"{m}（{s}）" for m, s in self._grps])
        if rs:
            self.src_cb.current(0)
            self.add_btn.state(["!disabled"])
            self.msg.configure(text="", fg=T.MUTED)
        else:
            self.src.set("")
            self.add_btn.state(["disabled"])
            self.msg.configure(text="先在左邊選「材料峰分析（選材料）」畫一次（光譜要看得到 Si 520.7），這裡才有光譜可以選",
                               fg=T.WARNING)
        want = keep if keep in self._grps else ((rs[0][1], rs[0][2]) if rs else (self._grps[0] if self._grps else None))
        if want in self._grps:
            self.grp_cb.current(self._grps.index(want))
        else:
            self.grp.set("")
        bad = [c for c in self.checks.values() if c["flag"]]
        if bad and rs:
            self.msg.configure(text=f"⚠ {len(bad)} 個校正點和同一組的其他點差很多（紅色）：確認厚度有沒有填錯，必要時刪掉",
                               fg=T.WARNING)
        self.draw()

    # ------------------------------------------------------------------ 圖
    def draw(self):
        ax = self.ax
        ax.clear()
        self._pick_ids = []
        g = self.current_group()
        sel = {int(s) for s in self.tree.selection()}
        if g is None:
            ax.text(0.5, 0.5, "還沒有校正點", ha="center", va="center", transform=ax.transAxes, color="#6b7280")
            ax.set_axis_off()
            self.canvas.draw_idle()
            return
        ax.set_axis_on()
        mat, setup = g
        cs = M.cal_check(self.d, mat, setup)
        good = [c for c in cs if not c["flag"]]
        if good:
            ts = [0.0] + [c["t"] for c in good]
            rs = [0.0] + [c["ratio"] for c in good]
            ax.plot(ts, rs, "-", color="#0072B2", lw=1.2, zorder=1, label="內插（從 0 開始連）")
        for c in cs:
            col = "#D55E00" if c["flag"] else "#0072B2"
            art = ax.plot([c["t"]], [c["ratio"]], "o", ms=9 if c["i"] in sel else 7, color=col,
                          mec="#111827" if c["i"] in sel else col, mew=2 if c["i"] in sel else 1, picker=6, zorder=3)[0]
            art._cal_i = c["i"]
            if c["flag"] and c["pred"] == c["pred"]:
                ax.plot([c["t"], c["t"]], [c["pred"], c["ratio"]], ":", color="#D55E00", lw=1, zorder=2)
                ax.annotate(f"{c['dev'] * 100:+.0f}%", (c["t"], c["ratio"]), xytext=(6, 4), textcoords="offset points",
                            fontsize=8, color="#D55E00")
        i = self.src_cb.current()
        if 0 <= i < len(self._rows) and (self._rows[i][1], self._rows[i][2]) == g:
            r = self._rows[i][3]
            ax.axhline(r, color="#009E73", ls="--", lw=1, zorder=1)
            est = M.thickness_from_ratio(self.d, mat, setup, r)
            for t in est.get("all", []) if est.get("ok") else []:
                ax.plot([t], [r], "D", color="#009E73", ms=6, zorder=4)
            txt = (f"選的光譜 → {'、'.join(f'{t:.1f}' for t in est['all'])} nm" if est.get("ok")
                   else f"選的光譜：比值 {r:.3g}")
            ax.text(0.02, 0.96, txt, transform=ax.transAxes, va="top", fontsize=8, color="#047857")
        ax.set_xlim(left=0)
        ax.set_ylim(bottom=0)
        ax.set_xlabel("厚度（AFM，nm）", fontsize=8)
        ax.set_ylabel("主峰 / Si 強度比", fontsize=8)
        ax.set_title(f"{mat}（{setup}）：{len(cs)} 點" + (f"，{sum(c['flag'] for c in cs)} 點偏掉" if any(c["flag"] for c in cs)
                                                     else ""), fontsize=9)
        ax.tick_params(labelsize=7)
        self.canvas.draw_idle()

    def _picked(self, ev):
        i = getattr(ev.artist, "_cal_i", None)
        if i is None:
            return
        self.tree.selection_set(str(i))
        self.tree.see(str(i))

    def _on_select(self):
        sel = [int(s) for s in self.tree.selection()]
        if sel and 0 <= sel[0] < len(self.d["points"]):
            q = self.d["points"][sel[0]]
            g = (q["material"], q.get("setup") or "預設")
            if g in self._grps and g != self.current_group():
                self.grp_cb.current(self._grps.index(g))
        self.draw()

    # ------------------------------------------------------------------ 動作
    def add(self, t_nm=None):
        i = self.src_cb.current()
        if i < 0 or i >= len(self._rows):
            return False
        label, mat, setup, ratio = self._rows[i]
        if t_nm is None:
            t_nm = simpledialog.askfloat("加入校正點", f"「{label}」用 AFM 量到的厚度（nm）：", parent=self,
                                         minvalue=0.1, maxvalue=5000)
            if t_nm is None:
                return False
        M.add_cal(self.d, mat, setup, t_nm, ratio, source=label)
        try:
            M.save_cal(self.d)
        except OSError as e:
            self.msg.configure(text=f"存不了：{e}", fg=T.ERROR)
            return False
        self.fill()
        n = sum(1 for q in self.d["points"] if q["material"] == mat and (q.get("setup") or "預設") == setup)
        new_i = len(self.d["points"]) - 1
        if self.checks.get(new_i, {}).get("flag"):
            self.msg.configure(text=f"已加入 {t_nm:g} nm，但這一點和其他點差很多（紅色）：確認厚度有沒有填錯", fg=T.WARNING)
        else:
            self.msg.configure(text=f"已加入：{mat}（{setup}）{t_nm:g} nm、比值 {ratio:.4g}；這個組合共 {n} 點。"
                                    "重畫就會換算厚度。", fg=T.SUCCESS)
        self.app.status(f"Raman 厚度校正：已加入 {mat} {t_nm:g} nm", "ok")
        try:
            self.page.schedule_plot(0)
        except Exception:
            pass
        return True

    def delete(self, confirm=True):
        sel = [int(s) for s in self.tree.selection()]
        if not sel:
            self.msg.configure(text="先在圖上或表格裡點選要刪的校正點", fg=T.WARNING)
            return False
        if confirm and not messagebox.askyesno("刪除", f"刪掉選的 {len(sel)} 個校正點？", parent=self):
            return False
        self.d["points"] = [q for i, q in enumerate(self.d["points"]) if i not in sel]
        M.save_cal(self.d)
        self.fill()
        self.msg.configure(text=f"已刪掉 {len(sel)} 個校正點", fg=T.SUCCESS)
        try:
            self.page.schedule_plot(0)
        except Exception:
            pass
        return True
