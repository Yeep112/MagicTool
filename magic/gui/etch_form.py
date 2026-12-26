"""蝕刻精靈的右邊（v0.23）：① 樣品種類 → ② 怎麼量 → ③ 必填 → ④ 選填 → ⑤ 製程條件 → ⑥ OM 照片、備註。

只有「必填」的格子攤開，沒填的標籤是紅色粗體；其他都收起來（點標題打開）。
每一種「怎麼量」要填哪幾格寫在 magic/etching/plans.py（不用 Tk，有 pytest）。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..etching import methods as MT
from ..etching import plans as PL
from ..etching.model import GASES, INSTRUMENTS, MAT_METHODS, MATERIALS, RESISTS, SIO2_METHODS
from . import skin as SK
from . import theme as T
from .params_panel import Tooltip
from .widgets import ScrollFrame, WrapRow, fit_label, set_if_changed

# 每一格的說明（滑鼠停上去才看到；畫面上只留符號和短名稱）
FIELD_TIPS = {
    "steps": "一次蝕刻：30；分段：20+20+20 或 3x20；也可以寫 1.5min",
    "mat_before": "塗光阻前量的材料厚度（從 SiO2 量到材料頂）。「圖案內台階」也建議填，才知道有沒有蝕穿",
    "mat_step": "去光阻後，材料上「被保護的地方 − 被吃的地方」的台階 = T − T'",
    "mat_out": "蝕刻、去光阻後，從被吃過的 SiO2 地板量到材料頂",
    "sio2_step": "光阻保護的 SiO2 和被吃過的 SiO2 之間的 AFM 台階",
    "sio2_before": "膜厚儀 / 橢偏儀量的 SiO2 厚度（蝕刻前）",
    "sio2_after": "蝕刻後，在露出來的地方再量一次 SiO2 厚度",
    "marker_after_own": "Cr/Au 通常不會被吃：空白 = 等於 T_m。有量 marker 自己的台階才填",
    "resist_thickness": "蝕刻前的光阻厚度；蝕刻後也量的話可以算光阻蝕刻率、光阻夠不夠厚",
    "resist_after": "蝕刻後、去光阻前，用 AFM 或膜厚儀量的光阻厚度",
    "line_width": "被蝕刻的開口寬度，可以寫 500 或 0.5 um。比較不同線寬的蝕刻率時一定要填",
    "r_sio2_ref": "同配方、量過 SiO2 的紀錄；可以填好幾筆（逗號分開），會取平均 ± 標準差。按「⤓ 帶入同配方的紀錄」自動找",
    "r_resist_ref": "同配方、有 marker 的紀錄裡 R2 順便算出來的光阻蝕刻率",
    "marker_delta": "蝕刻後 − 蝕刻前：變高填正的、被吃掉填負的。可以在同配方測試片上的 marker 前後各量一次",
    "afm_sigma": "只量一點的格子用這個當誤差（預設 ±1 nm）；量好幾點的用標準差",
    "meas_width": "AFM 是在多寬的開口量的，例如 3 um、600 nm（只寫數字：≤ 100 當 µm）。"
                  "會算探針碰得到底的寬度，比測試片窄很多時提醒 RIE lag",
    "ref_width": "以前同配方測試片的 pattern 線寬；按「⤓ 帶入同配方的紀錄」會自動帶入",
}
TEST_TIPS = {"marker_before": "塗光阻前，從 SiO2 量到 marker 頂",
             "marker_out": "蝕刻、去光阻後，從被吃過的 SiO2 地板量到 marker 頂"}
REQ_MARK = "  ＊"


class EtchFormMixin:
    """EtchWizard 用：右邊的表單。需要 EtchWizard 的 _field、vars、widgets、acc、key、schedule…"""

    # ================================================================== 建立
    def _build_form(self, parent):
        sf = ScrollFrame(parent)
        sf.pack(fill="both", expand=True)
        self.form_scroll = sf
        body = sf.body
        self._open = {"opt": False, "proc": False, "om": False}
        self._mark_job = self._sum_job = self._lay_job = None
        self._dyn = []                                    # 每次重排時重建的小標題
        self._rows = {}                                   # key → [(元件, grid 參數)]
        self._spec = dict(req=[], main=[], opt=[], other=[], extra=[])
        self._applied = (None, None)
        for k, v in (("sample_kind", "test"), ("sio2_method", "marker"), ("mat_method", "outside"),
                     ("primary_method", "auto"), ("marker_resist", "none"), ("marker_mode", "fixed"),
                     ("res_from", "bot")):
            self.vars.setdefault(k, tk.StringVar(value=v))
        self.vars.setdefault("cross_check", tk.BooleanVar(value=False))
        saved = self.app.state.get("etch_form", {}) if isinstance(self.app.state.get("etch_form"), dict) else {}
        for k, v in (saved.get("open") or {}).items():          # 上次打開的區塊（選填、製程條件、OM）這次也打開
            if k in self._open:
                self._open[k] = bool(v)
        self.test_custom = tk.BooleanVar(value=bool(saved.get("custom")) and not getattr(self, "edit", None))

        # ---- ① 樣品種類：兩張大卡片
        self._title(body, "①", "樣品種類")
        kb = tk.Frame(body, bg=T.CARD)
        kb.pack(fill="x")
        self.kind_box = kb
        self.kind_cards = {}
        for i, (k, d) in enumerate(PL.KINDS.items()):
            card = SK.RoundCard(kb, bg=T.CHIP, cursor="hand2", highlightbackground=T.BORDER, r=11)
            card.grid(row=0, column=i, sticky="nsew", padx=(0, 6) if i == 0 else (0, 0))
            kb.columnconfigure(i, weight=1, uniform="kind")
            t = tk.Label(card, text=f"{d['icon']} {d['title']}", bg=T.CHIP, font=T.font(12, "bold"), anchor="w")
            t.pack(fill="x", padx=T.px(12), pady=(T.px(10), 0))
            s = fit_label(tk.Label(card, text=d["sub"], bg=T.CHIP, font=T.font(9, "bold"), anchor="w", justify="left"))
            s.pack(fill="x", padx=T.px(12))
            n = fit_label(tk.Label(card, text=d["note"], bg=T.CHIP, font=T.font(9), anchor="w", justify="left"))
            n.pack(fill="x", padx=T.px(12), pady=(0, T.px(10)))
            for w in (card, t, s, n):
                w.bind("<Button-1>", lambda e, k=k: self.choose_kind(k))
            card._tip_text = f"{d['title']}：{d['sub']}，{d['note']}"
            Tooltip(card, card._tip_text)
            self.kind_cards[k] = (card, t, s, n)

        # ---- ② 怎麼量：分類小卡 + 這個方法在做什麼 + 要填的格子（紅 ✗ / 綠 ✓）
        self._title(body, "②", "怎麼量")
        pb = tk.Frame(body, bg=T.CARD)
        pb.pack(fill="x")
        self.plan_box = pb
        self.plan_grids = {}
        self.plan_chips = {}                              # (kind, key) → (卡, 標題, 小字, 狀態)
        self.method_chips = {}                            # 實際樣品：算法 → 狀態那一行（★ 現在用 / ✓ 可以算 / 缺幾格）
        self.test_chips = {}                              # 測試片：量法 → 狀態那一行（✓ 可以算 / 缺幾格）
        for kind, plans in (("test", PL.TEST_PLANS), ("stack", PL.STACK_PLANS)):
            g = tk.Frame(pb, bg=T.CARD)
            for c in range(2):
                g.columnconfigure(c, weight=1, uniform=f"p{kind}")
            for i, (key, p) in enumerate(plans.items()):
                chip = SK.RoundCard(g, bg=T.CHIP, cursor="hand2", highlightbackground=T.BORDER)
                chip.grid(row=i // 2, column=i % 2, sticky="nsew", padx=(0, 4), pady=(0, 4))
                tl = fit_label(tk.Label(chip, text=p["title"], bg=T.CHIP, font=T.font(9, "bold"), anchor="w",
                                        justify="left"))
                tl.pack(fill="x", padx=T.px(10), pady=(T.px(6), 0))
                sl = fit_label(tk.Label(chip, text=p["tag"], bg=T.CHIP, fg=T.MUTED, font=T.font(8), anchor="w",
                                        justify="left"))
                sl.pack(fill="x", padx=T.px(10))
                st = tk.Label(chip, text="", bg=T.CHIP, fg=T.MUTED, font=T.font(8, "bold"), anchor="w")
                st.pack(fill="x", padx=T.px(10), pady=(0, T.px(6)))      # ✓ 可以算 / 缺幾格（實際樣品還有 ★ 現在用）
                if kind == "stack":
                    self.method_chips[key] = st
                else:
                    self.test_chips[key] = st
                for w in (chip, tl, sl, st):
                    w.bind("<Button-1>", lambda e, k=key: self.choose_plan(k))
                    if kind == "stack":
                        w.bind("<Enter>", lambda e, k=key: self._chip_hover(k if k in MT.METHOD_FIELDS else None),
                               add="+")
                        w.bind("<Leave>", lambda e: self._chip_hover(None), add="+")
                Tooltip(chip, p["what"])
                self.plan_chips[(kind, key)] = (chip, tl, sl, st)
            self.plan_grids[kind] = g
        # 自訂（測試片）：自己選 SiO2 / 材料的量法
        cb = tk.Frame(pb, bg=T.SUBTLE, padx=8, pady=4)
        self.custom_box = cb
        for r, (key, title, choices) in enumerate((("sio2_method", "SiO2 怎麼量", SIO2_METHODS),
                                                   ("mat_method", "材料怎麼量", MAT_METHODS))):
            tk.Label(cb, text=title, bg=T.SUBTLE, fg=T.TEXT, font=T.font(9, "bold"), anchor="w").grid(
                row=2 * r, column=0, sticky="w", pady=(2 if r else 0, 0))
            rf = tk.Frame(cb, bg=T.SUBTLE)
            rf.grid(row=2 * r + 1, column=0, sticky="w")
            for i, (k, text) in enumerate(choices.items()):
                ttk.Radiobutton(rf, text=text, value=k, variable=self.vars[key], style=f"{self.key}.TRadiobutton",
                                command=lambda: (self._method_changed(), self._remember_form())).grid(
                    row=i, column=0, sticky="w")
        self.plan_what = fit_label(tk.Label(pb, text="", bg=T.CARD, fg=self.acc["text"], font=T.font(10, "bold"),
                                            anchor="w", justify="left"))
        self.need_row = WrapRow(pb, bg=T.CARD, padx=0)
        self.need_extra = fit_label(tk.Label(pb, text="", bg=T.CARD, fg=T.ERROR, font=T.font(9, "bold"), anchor="w",
                                             justify="left"))
        self._need_chips = {}

        # ---- ③ 必填、④ 選填：同一個 grid（才能依「怎麼量」把格子排到必填或選填）
        fg = tk.Frame(body, bg=T.CARD)
        fg.pack(fill="x")
        fg.columnconfigure(1, weight=1)
        self.fgrid = fg
        self.req_head = tk.Frame(fg, bg=T.CARD)
        tk.Label(self.req_head, text="③ 必填", bg=T.CARD, fg=self.acc["text"], font=T.font(11, "bold")).pack(side="left")
        tk.Label(self.req_head, text="＊", bg=T.CARD, fg=T.ERROR, font=T.font(11, "bold")).pack(side="left")
        self.req_hint = tk.Label(self.req_head, text="紅色 = 還沒填　單位 nm", bg=T.CARD, fg=T.MUTED, font=T.font(8))
        self.req_hint.pack(side="left", padx=(8, 0))
        self.opt_head = self._fold_head(fg, "④", "選填", "opt")
        keys = ["steps"] + PL.TEST_MEASURE + PL.TEST_EXTRA + [k for k in PL.STACK_MEASURE if k not in PL.TEST_MEASURE] \
            + PL.STACK_EXTRA + ["marker_delta"]
        for k in keys:
            self._field(fg, 0, k, PL.label(k), tip=FIELD_TIPS.get(k, ""))
            self._remember(k)
        b = ttk.Button(fg, text="⤓ 帶入同配方的紀錄", style=f"{self.key}.Small.TButton", command=self.fill_reference)
        self.ref_btn = b
        self._rows["ref_btn"] = [(b, dict(column=0, columnspan=3, sticky="w", pady=(2, 4)))]
        self._choice(fg, "marker_resist", "marker 上的光阻", MT.MARKER_RESIST)
        self._choice(fg, "res_from", "殘留台階在哪裡量", MT.RES_FROM)
        self.delta_var = tk.BooleanVar(value=False)
        dc = ttk.Checkbutton(fg, text="marker 高度會變（填 Δ_m）", variable=self.delta_var, style=f"{self.key}.TCheckbutton",
                             command=self._delta_changed)
        Tooltip(dc, "marker 預設不會被吃。會變（被濺射變矮、長聚合物變高）而且知道變多少時勾這個，"
                    "每個用到 marker 的算法都會扣掉")
        self._rows["marker_mode"] = [(dc, dict(column=0, columnspan=3, sticky="w", pady=(2, 0)))]
        self.vars["marker_mode"].trace_add("write", lambda *a: self.delta_var.set(self.vars["marker_mode"].get() == "delta"))
        for k in keys:
            self.vars[k].trace_add("write", lambda *a: self._mark_soon())

        # ---- ⑤ 製程條件（收起來：一行摘要）
        self.proc_head = self._fold_head(body, "⑤", "製程條件", "proc", pack=True)
        g = tk.Frame(body, bg=T.CARD)
        g.columnconfigure(1, weight=1)
        self.proc_grid = g
        self._field(g, 0, "material", "要蝕刻的材料", "combo", MATERIALS, "可以直接打其他材料名稱")
        self._field(g, 1, "resist", "光阻", "combo", RESISTS)
        self._field(g, 2, "instrument", "機台", "combo", INSTRUMENTS)
        self.gas_vars = []
        tk.Label(g, text="氣體 / 流量 (sccm)", bg=T.CARD, fg=T.TEXT, font=T.font(9)).grid(row=3, column=0, sticky="nw",
                                                                                     pady=2)
        gf = tk.Frame(g, bg=T.CARD)
        gf.grid(row=3, column=1, columnspan=2, sticky="w")
        for i in range(3):
            gv, fv = tk.StringVar(), tk.StringVar()
            c = ttk.Combobox(gf, textvariable=gv, values=[""] + GASES, width=6)
            c.grid(row=i // 2, column=2 * (i % 2), padx=(0, 2), pady=(0, 2))       # 兩個一排，窄視窗也放得下
            e = ttk.Entry(gf, textvariable=fv, width=5)
            e.grid(row=i // 2, column=2 * (i % 2) + 1, padx=(0, 8), pady=(0, 2))
            for v in (gv, fv):
                v.trace_add("write", lambda *a: (self.schedule(), self._summary_soon()))
            for w in (c, e):
                w.bind("<FocusIn>", lambda ev: self._focus("gas"), add="+")
            self.gas_vars.append((gv, fv))
        self._field(g, 4, "icp_power", "ICP 功率 (W)", tip="ICP-RIE 的 coil / source 功率；RIE 沒有就空白")
        self._field(g, 5, "rf_power", "RF 功率 (W)", tip="platen / bias 功率")
        self._field(g, 6, "dc_bias", "DC bias (V)")
        self._field(g, 7, "pressure", "壓力")
        self.vars["pressure_unit"] = tk.StringVar(value="Pa")
        ttk.Combobox(g, textvariable=self.vars["pressure_unit"], values=["Pa", "mTorr", "Torr", "mbar"], width=7,
                     state="readonly").grid(row=7, column=2, sticky="w", padx=(6, 0))
        self.widgets["pressure"][2].grid_remove()
        self._field(g, 8, "sample_type", "樣品類型", "combo", ["pattern", "direct", "test"])
        self._field(g, 9, "name", "操作者")
        self._field(g, 10, "sample", "樣品編號（選填）",
                    tip="填了的話，樣品頁那顆樣品的概況會列出這筆蝕刻（例如 901）；從 AFM「送到蝕刻精靈」會自動帶入")
        for k in ("material", "resist", "instrument", "icp_power", "rf_power", "dc_bias", "pressure", "pressure_unit",
                  "name"):
            self.vars[k].trace_add("write", lambda *a: self._summary_soon())

        # ---- ⑥ OM 照片、備註（收起來）
        self.om_head = self._fold_head(body, "⑥", "OM 照片、備註", "om", pack=True)
        g = tk.Frame(body, bg=T.CARD)
        g.columnconfigure(1, weight=1)
        self.om_grid = g
        from .om_images import OMSlot
        of = tk.Frame(g, bg=T.CARD)
        of.grid(row=0, column=0, columnspan=3, sticky="w")
        self.om_slots = {}
        for k, (which, title) in enumerate((("before", "蝕刻前"), ("after", "蝕刻後"))):
            slot = OMSlot(of, f"OM {title}", self.key, on_change=lambda: (self.schedule(), self._summary_soon()),
                          size=(200, 140))
            slot.grid(row=0, column=k, padx=(0, 8), sticky="n")
            self.om_slots[which] = slot
        self._field(g, 1, "notes", "備註", width=30)
        self.vars["notes"].trace_add("write", lambda *a: self._summary_soon())

        for name in ("proc", "om"):                          # 上次打開的區塊
            if self._open[name]:
                self._show_fold(name)
        for k in ("sample_kind", "sio2_method", "mat_method"):
            self.vars[k].trace_add("write", lambda *a: self._relayout_soon())
        self.vars["primary_method"].trace_add("write", lambda *a: (self.apply_method_filter(), self.schedule()))

    # ------------------------------------------------------------------ 小元件
    def _title(self, body, num, text):
        tk.Label(body, text=f"{num} {text}", bg=T.CARD, fg=self.acc["text"], font=T.font(11, "bold"), anchor="w").pack(
            fill="x", pady=(10, 4))

    def _fold_head(self, parent, num, text, name, pack=False):
        """可以收起來的區塊標題：▸ / ▾ + 名稱 + 一行摘要（點一下打開 / 收起）。"""
        f = tk.Frame(parent, bg=T.SUBTLE, padx=8, pady=5, cursor="hand2", highlightthickness=1,
                     highlightbackground=T.BORDER)
        arrow = tk.Label(f, text="▸", bg=T.SUBTLE, fg=self.acc["text"], font=T.font(10, "bold"))
        arrow.pack(side="left")
        tl = tk.Label(f, text=f"{num} {text}", bg=T.SUBTLE, fg=self.acc["text"], font=T.font(11, "bold"))
        tl.pack(side="left")
        summ = fit_label(tk.Label(f, text="", bg=T.SUBTLE, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"))
        summ.pack(side="left", fill="x", expand=True, padx=(8, 0))
        # 摘要是在別一段（看不到）的時候改的：切回來時大小沒變不會重新換行 → 顯示出來時再檢查一次
        summ.bind("<Map>", lambda e, s=summ: s.after(15, lambda: s._fit_check() if s.winfo_exists() else None), add="+")
        for w in (f, arrow, tl, summ):
            w.bind("<Button-1>", lambda e, n=name: self.toggle_fold(n))
        f.arrow, f.title, f.summary = arrow, tl, summ
        if pack:
            f.pack(fill="x", pady=(12, 2))
        return f

    def _remember(self, key):
        lab, w, holder = self.widgets[key][:3]
        self._rows[key] = [(lab, dict(column=0, sticky="w", padx=(0, 8), pady=2)),
                           (w, dict(column=1, sticky="ew", pady=2)),
                           (holder, dict(column=2, sticky="w", padx=(4, 0)))]

    def _choice(self, grid, key, label, choices):
        """下拉選單（顯示中文、存 key）：marker 上的光阻、殘留台階在哪裡量。"""
        disp = tk.StringVar(value=choices.get(self.vars[key].get(), next(iter(choices.values()))))
        lab = tk.Label(grid, text=label, bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w")
        cb = ttk.Combobox(grid, textvariable=disp, values=list(choices.values()), state="readonly", width=20)

        def picked(e=None):
            k = next((k for k, v in choices.items() if v == disp.get()), None)
            if k and self.vars[key].get() != k:
                self.vars[key].set(k)
                self._stack_opts_changed()
        cb.bind("<<ComboboxSelected>>", picked)
        self.vars[key].trace_add("write", lambda *a: disp.set(choices.get(self.vars[key].get(), disp.get())))
        self._rows[key] = [(lab, dict(column=0, sticky="w", padx=(0, 8), pady=2)),
                           (cb, dict(column=1, columnspan=2, sticky="ew", pady=2))]
        setattr(self, f"_{key}_cb", cb)

    def _chip_hover(self, key):
        """滑鼠停在算法小卡上：左邊的圖亮出那個算法的量。自我測試時不理會真的滑鼠
        （收更新時滑鼠剛好停在小卡上，會蓋掉測試要看的亮法）。"""
        if getattr(self, "_ignore_hover", False):
            return
        self._method_hover(key)

    # ================================================================== 選
    def current_plan(self):
        if self.is_stack():
            return self.vars["primary_method"].get() or "auto"
        if self.test_custom.get():
            return "custom"
        return PL.test_plan_of(self.vars["sio2_method"].get(), self.vars["mat_method"].get())

    def choose_kind(self, kind):
        if self.vars["sample_kind"].get() != kind:
            self.vars["sample_kind"].set(kind)
        self._kind_changed()
        self._remember_form()

    def choose_plan(self, key):
        """點「怎麼量」的小卡。測試片：設定 SiO2 / 材料的量法（自訂 = 自己選）；實際樣品：設成主要算法。"""
        if self.is_stack():
            r = self.choose_method(key)
            self._remember_form()
            return r
        if key == "custom":
            self.test_custom.set(True)
        else:
            self.test_custom.set(False)
            p = PL.TEST_PLANS[key]
            self.vars["sio2_method"].set(p["sio2"])
            self.vars["mat_method"].set(p["mat"])
        self._method_changed()
        self._remember_form()
        return key

    def toggle_fold(self, name, to=None):
        self._open[name] = (not self._open[name]) if to is None else bool(to)
        if name == "opt":
            self._layout_fields()
        else:
            self._show_fold(name)
        self._remember_form()
        return self._open[name]

    def _show_fold(self, name):
        head, body = (self.proc_head, self.proc_grid) if name == "proc" else (self.om_head, self.om_grid)
        if self._open[name]:
            body.pack(fill="x", after=head)
        else:
            body.pack_forget()
        head.arrow.configure(text="▾" if self._open[name] else "▸")

    def _remember_form(self):
        """記住這次選的樣品種類、怎麼量、打開的區塊：下次新增直接停在這裡（修改舊紀錄時不改）。"""
        if getattr(self, "edit", None):
            return
        st = self.app.state
        st["etch_form"] = {"open": dict(self._open), "custom": bool(self.test_custom.get())}
        last = dict(st.get("etch_last2", {}) or {})
        for k in ("sample_kind", "sio2_method", "mat_method", "primary_method"):
            last[k] = self.vars[k].get()
        st["etch_last2"] = last
        try:
            self.app.save_state_soon()
        except Exception:
            pass

    def _delta_changed(self):
        self.vars["marker_mode"].set("delta" if self.delta_var.get() else "fixed")
        self._stack_opts_changed()

    # ================================================================== 排
    def _relayout_soon(self):
        if self._lay_job is None:
            self._lay_job = self.after_idle(self._relayout)

    def _relayout(self):
        self._lay_job = None
        if not self.winfo_exists():
            return
        now = (self.vars["sample_kind"].get(), (self.vars["sio2_method"].get(), self.vars["mat_method"].get()))
        if now[0] != self._applied[0]:
            self._kind_changed()
        elif now != self._applied:
            self._method_changed()

    def _layout_fields(self):
        """依樣品種類和「怎麼量」：必填攤開、其他收在選填；換掉 ② 的說明和要填的格子。"""
        if not hasattr(self, "fgrid"):
            return
        kind = "stack" if self.is_stack() else "test"
        plan = self.current_plan()
        self._applied = (self.vars["sample_kind"].get(), (self.vars["sio2_method"].get(), self.vars["mat_method"].get()))
        spec = PL.fields(kind, plan, self.vars["sio2_method"].get(), self.vars["mat_method"].get())
        extra = list(spec["extra"])
        if kind == "stack":
            extra += ["marker_resist", "marker_mode"]
            if self.vars["marker_mode"].get() == "delta":        # 勾了「marker 高度會變」：Δ_m 變成要填的
                if plan == "auto" or plan in MT.USES_MARKER:
                    spec["req"] = spec["req"] + ["marker_delta"]
                else:
                    extra.append("marker_delta")
            if plan != "R4":
                extra.append("res_from")
        spec["extra_rows"] = extra
        self._spec = spec
        for w in self._dyn:
            w.destroy()
        self._dyn = []
        for items in self._rows.values():
            for w, _ in items:
                w.grid_remove()
        self.req_head.grid_remove()
        self.opt_head.grid_remove()
        r = [0]

        def place(key, required=False, phase=False):
            for w, opts in self._rows[key]:
                w.grid(row=r[0], **opts)
            if key in self.widgets and key in PL.LABELS:
                lab = self.widgets[key][0]
                text = PL.label(key, kind, phase) + (REQ_MARK if required else "")
                lab.configure(text=text)
                self.labels_text[key] = text
                tip = (TEST_TIPS.get(key) if kind == "test" else None) or FIELD_TIPS.get(key) \
                    or (MT.FIELDS[key][2] if key in MT.FIELDS else "")
                if tip:
                    lab._tip_text = tip
                    self.widgets[key][1]._tip_text = tip
            r[0] += 1

        def sub(text, fg=None, bold=True, pady=(6, 0)):
            lab = tk.Label(self.fgrid, text=text, bg=T.CARD, fg=fg or self.acc["text"], font=T.font(9, "bold" if bold else "normal"),
                           anchor="w")
            lab.grid(row=r[0], column=0, columnspan=3, sticky="w", pady=pady)
            self._dyn.append(lab)
            r[0] += 1

        def grouped(keys, required):
            for ph in ("time", "before", "after", "ref", "other"):
                ks = [k for k in keys if PL.phase(k) == ph]
                if not ks:
                    continue
                if ph in ("before", "after", "ref"):
                    sub(f"● {PL.PHASE_NAMES[ph]}")
                for k in ks:
                    place(k, required)
                if ph == "ref":
                    place("ref_btn")

        self.req_head.grid(row=r[0], column=0, columnspan=3, sticky="w", pady=(10, 2))
        r[0] += 1
        grouped(spec["req"], True)
        if spec["main"]:
            sub("量到的都填（不用每一格都有）", fg=T.MUTED, bold=False)
            grouped(spec["main"], False)
        if kind == "stack" and plan == "R4":
            place("res_from")
        first = next((k for k in spec["req"] + spec["main"] if k != "steps"), "steps")
        self.req_first = self.widgets[first][1]
        n_opt = len(spec["opt"]) + len(spec["other"]) + len(extra)
        self.opt_head.grid(row=r[0], column=0, columnspan=3, sticky="ew", pady=(14, 2))
        r[0] += 1
        self.opt_head.arrow.configure(text="▾" if self._open["opt"] else "▸")
        if self._open["opt"]:
            if spec["opt"]:
                sub("這個方法可以多填的")
                for k in spec["opt"]:
                    place(k, phase=True)
            if spec["other"]:
                sub("其他量法的格子（填了會互相比較）")
                for k in spec["other"]:
                    place(k, phase=True)
                if any(PL.phase(k) == "ref" for k in spec["other"]):
                    place("ref_btn")
            sub("其他")
            for k in extra:
                place(k, phase=True)
        self._build_need(kind, plan)
        self._mark_fields()
        self._update_plan_cards()
        return spec

    def _build_need(self, kind, plan):
        """② 下面：這個方法要填的格子，一格一個小標籤（紅 ✗ 還沒填、綠 ✓ 填好了）；點一下跳過去。"""
        for w in list(self.need_row._items):
            w[0].destroy()
        self.need_row._items = []
        self.need_row._plan = None
        self._need_chips = {}
        lab = tk.Label(self.need_row, text="要填：", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold"))
        self.need_row.add(lab, padx=0)
        keys = self._spec["req"] if not self._spec["main"] else self._spec["req"]
        for k in keys:
            c = SK.Pill(self.need_row, text=PL.symbol(k, kind), bg=T.CHIP, fg=T.TEXT, padx=7)
            c.configure(cursor="hand2")
            c.bind("<Button-1>", lambda e, k=k: self.focus_field(k))
            Tooltip(c, PL.label(k, kind, phase=True))
            self.need_row.add(c, padx=4)
            self._need_chips[k] = c
        if self._spec["main"]:
            more = tk.Label(self.need_row, text="＋ 量到的高度（填越多能算的越多）", bg=T.CARD, fg=T.MUTED, font=T.font(9))
            self.need_row.add(more)
        try:
            self.need_row._schedule()
        except Exception:
            pass

    def _update_plan_cards(self):
        """① 的卡片和 ② 的小卡：選到的那一張是主色；② 只顯示這個樣品種類的小卡。"""
        kind = "stack" if self.is_stack() else "test"
        a = self.acc
        for k, (card, *labs) in self.kind_cards.items():
            on = k == kind
            bg = a["main"] if on else T.CHIP
            card.configure(bg=bg, highlightbackground=a["main"] if on else T.BORDER)
            for i, w in enumerate(labs):
                w.configure(bg=bg, fg="white" if on else (T.TEXT if i < 2 else T.MUTED))
        for kk, g in self.plan_grids.items():
            if kk == kind:
                g.pack(fill="x", before=self.plan_what) if self.plan_what.winfo_manager() else g.pack(fill="x")
            else:
                g.pack_forget()
        plan = self.current_plan()
        for (kk, key), (chip, tl, sl, st) in self.plan_chips.items():
            if kk != kind:
                continue
            on = key == plan
            bg = a["main"] if on else T.CHIP
            chip.configure(bg=bg, highlightbackground=a["main"] if on else T.BORDER)
            tl.configure(bg=bg, fg="white" if on else T.TEXT)
            sl.configure(bg=bg, fg=T.mix_color("#ffffff", a["main"], 0.25) if on else T.MUTED)
            st.configure(bg=bg)
        custom = kind == "test" and plan == "custom"
        if custom:
            self.custom_box.pack(fill="x", pady=(0, 4), before=self.plan_what) if self.plan_what.winfo_manager() \
                else self.custom_box.pack(fill="x", pady=(0, 4))
        else:
            self.custom_box.pack_forget()
        info = (PL.STACK_PLANS if kind == "stack" else PL.TEST_PLANS).get(plan, {})
        self.plan_what.configure(text=info.get("what", ""))
        if not self.plan_what.winfo_manager():
            self.plan_what.pack(fill="x", pady=(2, 2))
            self.need_row.pack(fill="x")
            self.need_extra.pack(fill="x")
        self._stack_chip_status()

    def _stack_chip_status(self):
        """實際樣品的小卡：★ 現在用 / ✓ 可以算 / 缺幾格（每次算完更新）。"""
        st = getattr(self, "_stack_status", None)
        plan = self.vars["primary_method"].get()
        a = self.acc
        for key, lab in self.method_chips.items():
            on = key == plan
            if key == "auto":
                txt = f"現在用 {st.primary.key}" if (st is not None and st.primary) else "還不能算"
            else:
                b = st.block(key) if st is not None else None
                if b is None:
                    txt = ""
                elif st.primary is not None and st.primary.key == key:
                    txt = "★ 現在用"
                elif b.ok:
                    txt = "✓ 可以算"
                else:
                    txt = f"缺 {len(b.missing)} 格"
            ok = txt.startswith(("★", "✓", "現在用"))
            lab.configure(text=txt, fg="white" if on else (a["text"] if ok else T.MUTED))

    # ================================================================== 標示
    def _mark_soon(self):
        if self._mark_job is None:
            self._mark_job = self.after(120, self._mark_fields)

    def _mark_fields(self):
        """必填：沒填 = 紅色粗體；填好 = 一般。② 的小標籤：紅 ✗ / 綠 ✓。選填的標題寫填了幾格。"""
        self._mark_job = None
        if not self.winfo_exists():
            return
        kind = "stack" if self.is_stack() else "test"
        missing = 0
        for k in self._spec["req"]:
            empty = not self.vars[k].get().strip()
            missing += empty
            set_if_changed(self.widgets[k][0], fg=T.ERROR if empty else T.TEXT,
                           font=T.font(9, "bold") if empty else T.font(9))
        for k in self._spec["main"]:
            set_if_changed(self.widgets[k][0], fg=T.TEXT, font=T.font(9))
        for k, c in self._need_chips.items():
            empty = not self.vars[k].get().strip()
            set_if_changed(c, text=("✗ " if empty else "✓ ") + PL.symbol(k, kind),
                           fg="white", bg=T.ERROR if empty else T.SUCCESS)
        others = self._spec["opt"] + self._spec["other"] + [k for k in self._spec.get("extra_rows", [])
                                                            if k in PL.LABELS]
        filled = sum(1 for k in others if k in self.vars and str(self.vars[k].get()).strip())
        n = len(self._spec["opt"]) + len(self._spec["other"]) + len(self._spec.get("extra_rows", []))
        set_if_changed(self.opt_head.summary, text=f"{n} 格，不填也能算" + (f"（已填 {filled} 格）" if filled else ""))
        set_if_changed(self.req_hint, text=("紅色 = 還沒填" if missing else "✓ 都填好了") + "　單位 nm")
        set_if_changed(self.req_hint, fg=T.ERROR if missing else T.SUCCESS)
        self._test_chip_status()
        self._summary()

    def _test_chip_status(self):
        """測試片的小卡：用這個量法的話 ✓ 可以算 / 缺幾格（看必填有沒有填，跟實際樣品一樣）。"""
        if not self.test_chips:
            return
        vals = {k: self.vars[k].get() for k in ["steps"] + PL.TEST_MEASURE}
        plan = self.current_plan() if not self.is_stack() else None
        a = self.acc
        for key, lab in self.test_chips.items():
            if key == "custom":
                sm, mm = self.vars["sio2_method"].get(), self.vars["mat_method"].get()
            else:
                sm, mm = PL.TEST_PLANS[key]["sio2"], PL.TEST_PLANS[key]["mat"]
            miss = PL.missing("test", vals, key, sm, mm)
            txt = "✓ 可以算" if not miss else f"缺 {len(miss)} 格"
            on = key == plan
            set_if_changed(lab, text=txt, fg="white" if on else (a["text"] if not miss else T.MUTED))

    # ------------------------------------------------------------------ 「寫入紀錄」可以按了
    def set_ready(self, ready):
        """必填都填好、算得出來：「寫入紀錄」變綠色、前面加 ✓，閃三下提醒可以存了；不行了再變回來。"""
        ready = bool(ready)
        prev = getattr(self, "_ready", None)
        if ready == prev:
            return
        self._ready = ready
        base = "儲存修改" if getattr(self, "edit", None) else "寫入紀錄"
        self.ok_btn._tip_label = base                         # 按鈕說明、導覽照原本的名字找
        if ready:
            self.ok_btn.configure(text="✓ " + base, style="Ready.TButton")
            if prev is not None:                              # 剛打開就是好的（修改舊紀錄）：不用閃
                self._flash_ok(6)
        else:
            self.ok_btn.configure(text=base, style=f"{self.key}.Accent.TButton")

    def _flash_ok(self, n):
        if not self.winfo_exists() or not getattr(self, "_ready", False):
            return
        if n <= 0:
            self.ok_btn.configure(style="Ready.TButton")
            return
        self.ok_btn.configure(style="Ready.TButton" if n % 2 == 0 else f"{self.key}.Accent.TButton")
        self.after(220, lambda: self._flash_ok(n - 1))

    def _summary_soon(self):
        if self._sum_job is None:
            self._sum_job = self.after(150, self._summary)

    def _summary(self):
        """⑤ 製程條件、⑥ OM 收起來時顯示的一行摘要。"""
        self._sum_job = None
        if not self.winfo_exists() or not hasattr(self, "gas_vars") or not hasattr(self, "proc_head"):
            return
        v = lambda k: self.vars[k].get().strip() if k in self.vars else ""        # noqa: E731
        gas = " / ".join(f"{g.get().strip()} {f.get().strip()}".strip() for g, f in self.gas_vars if g.get().strip())
        parts = [v("material"), v("instrument"), gas + (" sccm" if any(f.get().strip() for _, f in self.gas_vars) else "")]
        if v("icp_power"):
            parts.append(f"ICP {v('icp_power')} W")
        if v("rf_power"):
            parts.append(f"RF {v('rf_power')} W")
        if v("pressure"):
            parts.append(f"{v('pressure')} {v('pressure_unit')}")
        txt = " · ".join(p for p in parts if p.strip())
        set_if_changed(self.proc_head.summary, text=(txt or "還沒填") + "　（點一下修改）")
        summ = self.proc_head.summary                    # 版面算好之後再檢查一次換行（125 %、150 % 偶爾一瞬間被切掉）
        summ.after(60, lambda: summ._fit_check() if summ.winfo_exists() and summ.winfo_ismapped() else None)
        n_om = sum(1 for s in getattr(self, "om_slots", {}).values() if s.value)
        om = (f"照片 {n_om} 張" if n_om else "沒有照片") + ("、有備註" if v("notes") else "")
        if hasattr(self, "om_head"):
            set_if_changed(self.om_head.summary, text=om)

    # ================================================================== 跳到某一格
    def focus_field(self, key):
        """點示意圖的箭頭、② 的小標籤 → 跳到那一格（在選填裡就先打開選填）。"""
        if key in self._spec["opt"] + self._spec["other"] + self._spec.get("extra_rows", []) and not self._open["opt"]:
            self.toggle_fold("opt", True)
        if key in self.widgets:
            self._scroll_to(self.widgets[key][1])
        if not self.is_stack():
            self.canvas.set_highlight(key)
        return key
