"""新增蝕刻紀錄（v2）：製程時間軸 ＋ 示意圖動畫 ＋ 依量法顯示的輸入欄位 ＋ 即時結果。

左邊：①～⑦製程步驟（點一下看那一步的剖面與說明）、示意圖、▶ 播放蝕刻、▶▶ 播放全流程
右邊：樣品 → 蝕刻製程 → SiO2 蝕刻深度 → 材料蝕刻深度（只顯示選到的量法需要的欄位）
下面：蝕刻率 ± 誤差、選擇比、檢查（蝕穿、marker…）、代入數字的算式；「寫入紀錄」才存檔
游標放在欄位上，示意圖對應的箭頭會亮；點示意圖上的箭頭，會跳到對應的欄位。
"""
from __future__ import annotations

import json
import os
import tkinter as tk
from dataclasses import fields
from tkinter import messagebox, ttk

from ..etching import methods as MT
from ..etching import store
from ..etching.model import (GASES, INSTRUMENTS, MAT_METHODS, MATERIALS, RESISTS, SIO2_METHODS, EtchInput,
                             EtchInputError, compute, parse_steps, parse_values)
from . import theme as T
from .etch_methods_ui import (ARROW_FIELD, FIELD_ARROW, STACK_STAGES, MethodAnimDialog, MethodsDialog, StackAnim,
                              StackDiagram, TestMethodAnimDialog)
from .etch_schematic import STAGES, Schematic
from .params_panel import Tooltip
from .drafts import DraftMixin, key_for
from .widgets import Paned, ScrollFrame, fit_label

# 欄位 → 屬於第幾個製程步驟（0 起算）
FIELD_STAGE = {
    "material": 0, "mat_before": 0, "marker_before": 0, "sample_type": 0, "name": 0,
    "resist": 1, "resist_thickness": 1, "line_width": 2,
    "instrument": 4, "icp_power": 4, "rf_power": 4, "dc_bias": 4, "pressure": 4, "steps": 4, "gas": 4,
    "sio2_step": 6, "sio2_before": 6, "sio2_after": 6, "marker_out": 6, "marker_after_own": 6,
    "mat_step": 6, "mat_out": 6, "resist_after": 6,
}
MULTI = {"sio2_step", "sio2_before", "sio2_after", "marker_before", "marker_out", "marker_after_own",
         "mat_before", "mat_step", "mat_out", "resist_thickness", "resist_after"}
AFM_FIELDS = {"sio2_step", "marker_before", "marker_out", "marker_after_own", "mat_before", "mat_step", "mat_out",
              "resist_thickness", "resist_after"}
MULTI |= set(MT.STACK_KEYS)
AFM_FIELDS |= set(MT.STACK_KEYS)
HINT_MULTI = "可以輸入好幾個點（逗號或空白分開），會自動取平均 ± 標準差"
KEEP_FIELDS = ("material", "resist", "resist_thickness", "line_width", "sample_type", "name", "instrument",
               "icp_power", "rf_power", "dc_bias", "pressure", "pressure_unit", "steps", "sio2_method", "mat_method",
               "sample_kind", "marker_resist", "marker_mode", "afm_sigma", "primary_method", "res_from")


class EtchWizard(DraftMixin, tk.Toplevel):
    def __init__(self, panel, prefill=None, edit=None, draft=None, draft_kind=None):
        """edit = {"rid": Record ID, "row": 表格裡那一筆, "n": 編號} → 修改模式。
        填到一半每 8 秒自動暫存（drafts.py）：閃退、直接關掉，下次開啟問要不要復原（draft = 放回的內容）。"""
        super().__init__(panel)
        self.edit = edit
        self.panel = panel
        self.app = panel.app
        self.key = panel.key
        self.title("修改蝕刻紀錄" if edit else "新增蝕刻紀錄")
        self.configure(bg=T.CARD)
        self.transient(panel.winfo_toplevel())
        try:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        except Exception:
            sw, sh = 1600, 1000
        self.geometry(f"{min(T.px(1360), sw - 60)}x{min(T.px(900), sh - 80)}")
        self.minsize(min(T.px_min(980), sw - 60), min(T.px_min(640), sh - 100))   # 介面縮放時跟著放大
        self.vars = {}
        self._stat_var = {}
        self.widgets = {}
        self.labels_text = {}
        self.stats = {}
        self.result = None
        self._job = None
        self._anim = None
        self._play_all = False
        self._pause_until = 0.0
        a = T.accent(self.key)
        self.acc = a

        head = tk.Frame(self, bg=a["main"], padx=16, pady=8)
        head.pack(fill="x")
        self.tour_btn = ttk.Button(head, text="▶ 帶我走一次", style="Neutral.Small.TButton", command=self.start_tour)
        self.tour_btn.pack(side="right")
        tk.Label(head, text=f"修改紀錄 #{edit['n']}" if edit else "新增蝕刻紀錄", bg=a["main"], fg="white",
                 font=T.font(13, "bold")).pack(side="left")
        fit_label(tk.Label(head, text="　改好後按「儲存修改」；修改前的值會留在修改歷史，可以還原" if edit else
                           "　左邊看實驗流程與量測位置，右邊填數字；下面即時算出蝕刻率，按「寫入紀錄」才會存檔",
                           bg=a["main"], fg=T.mix_color("#ffffff", a["main"], 0.25), font=T.font(9), anchor="w",
                           justify="left")).pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._build_bottom()
        body = Paned(self, orient="horizontal", bg=T.CARD)
        body.pack(fill="both", expand=True, padx=10, pady=(8, 0))
        left = tk.Frame(body, bg=T.CARD)
        right = tk.Frame(body, bg=T.CARD)
        body.add_pane(left, stretch=True, minsize=T.px(520))
        body.add_pane(right, stretch=False, size=T.px(500), minsize=T.px(420))
        self._build_left(left)
        self._build_form(right)
        if edit:
            self._load(store.record_to_inputs(edit["row"]))
            for which, slot in self.om_slots.items():
                rel = str(edit["row"].get(f"OM {which}", "") or "")
                found = store.resolve_image(panel.csv_path(), rel)
                slot.set(str(found) if found else (rel or None), notify=False)
            self.ok_btn.configure(text="儲存修改")
            self.keep_box.pack_forget()
        else:
            last = dict(self.app.state.get("etch_last2", {}))
            self._load(last)
        if prefill:
            self._load(prefill)
        self._method_changed()
        self._kind_changed()
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda e: self.cancel())
        self.start_draft(self.app, draft_kind)                 # 現在的內容（含上次的條件）當作「沒改過」
        if draft:
            self.apply_draft(draft)
            self.app.status("已放回自動暫存的蝕刻紀錄：確認數字後按「寫入紀錄」", "ok")
        self.after(50, self.refresh)
        self.select_stage(0)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        # 頁面的導覽正走到「新增一筆」→ 接著在精靈裡帶；第一次打開 → 閃一下「▶ 帶我走一次」
        self.after(400, lambda: self.winfo_exists() and self.app.dialog_opened(self, "EtchWizard", self.tour_btn))

    def start_tour(self):
        """▶ 帶我走一次：一段一段帶你填（guide.DIALOG_STEPS）。"""
        return self.app.start_dialog_tour(self, "EtchWizardStack" if self.is_stack() else "EtchWizard")

    # ================================================================== 左：流程與示意圖
    def _build_left(self, parent):
        outer = parent
        parent = tk.Frame(outer, bg=T.CARD)              # 測試片：製程動畫
        parent.pack(fill="both", expand=True)
        self.left_test = parent
        self.left_stack = tk.Frame(outer, bg=T.CARD)     # 實際樣品：用哪個算法、流程動畫、每個量的箭頭
        self._build_stack_left(self.left_stack)
        tl = tk.Frame(parent, bg=T.CARD)
        tl.pack(fill="x")
        self.stage_btns = []
        self._stage_full = []
        for i, (num, name, _) in enumerate(STAGES):
            b = tk.Label(tl, text=f"{num} {name}", bg=T.CHIP, fg=T.MUTED, font=T.font(9, "bold"), padx=8, pady=5,
                         cursor="hand2")
            self._stage_full.append((b, f"{num} {name}", num))
            b.grid(row=0, column=2 * i, sticky="ew")
            b.bind("<Button-1>", lambda e, i=i: self.select_stage(i))
            tl.columnconfigure(2 * i, weight=1)
            if i < len(STAGES) - 1:
                tk.Label(tl, text="›", bg=T.CARD, fg=T.FAINT, font=T.font(11)).grid(row=0, column=2 * i + 1)
            self.stage_btns.append(b)
        tl.bind("<Configure>", lambda e: self._fit_stage_tabs(e.width), add="+")
        self.stage_text = tk.Label(parent, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9), justify="left",
                                   anchor="w", padx=10, pady=6, wraplength=T.px(760))
        self.stage_text.pack(fill="x", pady=(6, 4))
        from .widgets import set_if_changed
        parent.bind("<Configure>", lambda e: set_if_changed(self.stage_text, wraplength=max(e.width - 30, 200)))
        self.canvas = Schematic(parent, on_arrow_click=self.focus_field)
        self.canvas.pack(fill="both", expand=True)
        ctl = tk.Frame(parent, bg=T.CARD)
        ctl.pack(fill="x", pady=(4, 0))
        ttk.Button(ctl, text="▶ 播放蝕刻", style=f"{self.key}.Small.TButton", command=self.play_etch).pack(side="left")
        ttk.Button(ctl, text="▶▶ 播放全流程", style=f"{self.key}.Small.TButton", command=self.play_all).pack(
            side="left", padx=4)
        ttk.Button(ctl, text="■ 停止", style=f"{self.key}.Small.TButton", command=self.stop).pack(side="left")
        self.test_anim_btn = ttk.Button(ctl, text="▶ 這個量法怎麼算", style=f"{self.key}.Small.TButton",
                                        command=self.open_test_anim)
        self.test_anim_btn._tip_text = "按一下就自動播：選的 SiO2 量法 + 材料量法要量什麼、為什麼要它 → 蝕刻深度怎麼推出來 → 代入你的數字"
        self.test_anim_btn.pack(side="right")
        self.tau_var = tk.DoubleVar(value=0.0)
        self.scale = ttk.Scale(ctl, from_=0, to=30, variable=self.tau_var, command=lambda v: self._scrub())
        self.scale.pack(side="left", fill="x", expand=True, padx=10)
        self.tau_lab = tk.Label(ctl, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), width=16, anchor="w")
        self.tau_lab.pack(side="left")

    # ================================================================== 左（實際樣品）：算法、流程動畫
    def _build_stack_left(self, parent):
        """上：用哪一種算法（可以選；每個算法能不能算、缺什麼）；中：流程分頁 + 卡通動畫（怎麼掃 AFM、量到哪幾格）；
        ⑤ 是蝕刻前 / 後並排、每個量一支箭頭。"""
        mb = tk.Frame(parent, bg=T.SUBTLE, padx=10, pady=6)
        mb.pack(fill="x", pady=(0, 4))
        self.method_box = mb
        r0 = tk.Frame(mb, bg=T.SUBTLE)
        r0.pack(fill="x")
        tk.Label(r0, text="用哪一種算法", bg=T.SUBTLE, fg=T.TEXT, font=T.font(10, "bold")).pack(side="left")
        if "primary_method" not in self.vars:
            self.vars["primary_method"] = tk.StringVar(value="auto")
            self.primary_disp = tk.StringVar(value=MT.PRIMARY["auto"])
        cb = ttk.Combobox(r0, textvariable=self.primary_disp, values=list(MT.PRIMARY.values()), state="readonly", width=26)
        cb.pack(side="left", padx=(8, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self.vars["primary_method"].set(
            next((k for k, v in MT.PRIMARY.items() if v == self.primary_disp.get()), "auto")))
        self.method_cb = cb
        r1 = tk.Frame(mb, bg=T.SUBTLE)
        r1.pack(fill="x", pady=(4, 0))
        self.filter_var = tk.BooleanVar(value=True)
        fc = ttk.Checkbutton(r1, text="選了算法時只顯示它要的格子", variable=self.filter_var, style=f"{self.key}.TCheckbutton",
                             command=self.apply_method_filter)
        fc.pack(side="left")
        self.anim_btn = ttk.Button(r1, text="▶ 這個算法怎麼算（動畫）", style=f"{self.key}.Small.TButton",
                                   command=self.open_method_anim)
        self.anim_btn._tip_text = "按一下就自動播：每個量是什麼、為什麼要它 → 蝕刻前怎麼掃 → 蝕刻 → 蝕刻後怎麼掃 → 式子怎麼推 → 代入你的數字"
        self.anim_btn.pack(side="right")
        self.method_now = fit_label(tk.Label(mb, text="", bg=T.SUBTLE, fg=self.acc["text"], font=T.font(10, "bold"),
                                             anchor="w", justify="left"), 4)
        self.method_now.pack(fill="x", pady=(4, 2))
        grid = tk.Frame(mb, bg=T.SUBTLE)
        grid.pack(fill="x")
        self.method_chips = {}
        for i, key in enumerate(MT.AUTO_ORDER):                # 4 個一行（固定排法：不跟著寬度一直重排）
            c = tk.Label(grid, text=key, bg=T.CHIP, fg=T.MUTED, font=T.font(8, "bold"), padx=6, pady=3, cursor="hand2",
                         anchor="w")
            c.grid(row=i // 4, column=i % 4, sticky="ew", padx=(0, 4), pady=(0, 3))
            c.bind("<Button-1>", lambda e, k=key: self.choose_method(k))
            c.bind("<Enter>", lambda e, k=key: self._method_hover(k))
            c.bind("<Leave>", lambda e: self._method_hover(None))
            self.method_chips[key] = c
        for col in range(4):
            grid.columnconfigure(col, weight=1, uniform="m")
        self.method_need = fit_label(tk.Label(mb, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9), anchor="w",
                                              justify="left"), 4)
        self.method_need.pack(fill="x")
        # 流程分頁
        tl = tk.Frame(parent, bg=T.CARD)
        tl.pack(fill="x")
        self.sstage_btns = []
        for i, (num, name, _) in enumerate(STACK_STAGES):
            b = tk.Label(tl, text=f"{num} {name}", bg=T.CHIP, fg=T.MUTED, font=T.font(9, "bold"), padx=6, pady=5,
                         cursor="hand2")
            b.grid(row=0, column=2 * i, sticky="ew")
            b.bind("<Button-1>", lambda e, i=i: self.select_sstage(i))
            tl.columnconfigure(2 * i, weight=1)
            if i < len(STACK_STAGES) - 1:
                tk.Label(tl, text="›", bg=T.CARD, fg=T.FAINT, font=T.font(11)).grid(row=0, column=2 * i + 1)
            self.sstage_btns.append(b)
        self.sstage_text = fit_label(tk.Label(parent, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(9), justify="left",
                                              anchor="w", padx=10, pady=6), 20)
        self.sstage_text.pack(fill="x", pady=(6, 4))
        ctl = tk.Frame(parent, bg=T.CARD)                    # 先排（視窗矮的時候縮的是動畫，不是按鈕）
        ctl.pack(side="bottom", fill="x", pady=(4, 0))
        host = tk.Frame(parent, bg=T.CARD)
        host.pack(fill="both", expand=True)
        self.stack_anim = StackAnim(host, on_click=self.focus_field)
        self.stack_canvas = StackDiagram(host, "stack", on_click=self.focus_field)
        ttk.Button(ctl, text="▶▶ 播放全流程", style=f"{self.key}.Small.TButton", command=self.play_stack_all).pack(side="left")
        ttk.Button(ctl, text="▶ 播放這一步", style=f"{self.key}.Small.TButton", command=self.play_sstage).pack(
            side="left", padx=4)
        ttk.Button(ctl, text="■ 停止", style=f"{self.key}.Small.TButton", command=self.stop_stack).pack(side="left")
        fit_label(tk.Label(ctl, text="✓ = 已經填了　紅色 = 選的算法用到的量　點名字跳到那一格　圖不按比例", bg=T.CARD, fg=T.FAINT,
                           font=T.font(8), anchor="w", justify="left")).pack(side="left", fill="x", expand=True, padx=8)
        self._sanim = None
        self._sall = False
        self._hover_method = None
        self.sstage = None
        self.select_sstage(4)

    def select_sstage(self, i):
        """實際樣品的流程分頁：①–④ 卡通動畫，⑤ 蝕刻前 / 後的箭頭對照。"""
        self.sstage = i
        for k, b in enumerate(self.sstage_btns):
            on = k == i
            b.configure(bg=self.acc["main"] if on else (self.acc["soft"] if k < i else T.CHIP),
                        fg="white" if on else (self.acc["text"] if k < i else T.MUTED))
        num, name, text = STACK_STAGES[i]
        self.sstage_text.configure(text=f"{num} {name}：{text}")
        if i == 4:
            self.stack_anim.pack_forget()
            self.stack_canvas.pack(fill="both", expand=True)
        else:
            self.stack_canvas.pack_forget()
            self.stack_anim.pack(fill="both", expand=True)
            self.stack_anim.set_state(stage=i, tau=1.0 if i == 2 else 0.0, tip=None)
        if "sample_kind" in self.vars and self.is_stack():
            self._stack_highlight()

    def stop_stack(self):
        if self._sanim is not None:
            try:
                self.after_cancel(self._sanim)
            except Exception:
                pass
        self._sanim = None
        self._sall = False

    def play_sstage(self, i=None):
        """播放這一步：② / ④ 探針掃過去、③ 蝕刻；① / ⑤ 沒有動畫（直接下一步）。"""
        self.stop_stack()
        i = self.sstage if i is None else i
        if i != self.sstage:
            self.select_sstage(i)
        if i in (1, 3):
            self._stack_tick(i, 0.0, "tip")
        elif i == 2:
            self._stack_tick(i, 0.0, "tau")

    def play_stack_all(self):
        self.stop_stack()
        self._sall = True
        self.select_sstage(0)
        self._sanim = self.after(1600, lambda: self._stack_next(1))

    def _stack_next(self, i):
        self._sanim = None
        if not self._sall or not self.winfo_exists():
            return
        self.select_sstage(i)
        if i in (1, 2, 3):
            self._stack_tick(i, 0.0, "tip" if i != 2 else "tau")
        else:
            self._sall = False

    def _stack_tick(self, i, v, what):
        if not self.winfo_exists() or self.sstage != i:
            return
        v = min(v + 1 / 90.0, 1.0)                              # 約 3 秒
        self.stack_anim.set_state(**({"tip": v} if what == "tip" else {"tau": v}))
        if v < 1.0:
            self._sanim = self.after(33, lambda: self._stack_tick(i, v, what))
        elif self._sall:
            self._sanim = self.after(900, lambda: self._stack_next(i + 1))
        else:
            self._sanim = None

    def open_test_anim(self, autoplay=True):
        """測試片：選的量法怎麼算（動畫）。按一下就自動播（先介紹每個量、再推導、最後代入數字）。"""
        old = getattr(self, "_anim_dlg", None)
        try:
            if old is not None and old.winfo_exists():
                old.close()
        except tk.TclError:
            pass
        explain = list(self.result.explain) if self.result is not None else []
        self._anim_dlg = TestMethodAnimDialog(self, self.vars["sio2_method"].get(), self.vars["mat_method"].get(),
                                              vals=dict(self.canvas.vals), explain=explain,
                                              warn="" if self.result is not None else self.small.cget("text"),
                                              measures=dict(self.result.measures) if self.result is not None else {},
                                              autoplay=autoplay)
        return self._anim_dlg

    def open_method_anim(self, key=None, autoplay=True):
        """「▶ 這個算法怎麼算」：選的算法（自動 = 現在用的那個），按一下就自動播：先介紹每個量（物理意義、為什麼要它）、
        再推導，最後代入你填的數字。"""
        st = getattr(self, "_stack_status", None)
        want = self.vars["primary_method"].get()
        key = key or (want if want in MT.DERIVE else (st.primary.key if st is not None and st.primary else "R1b"))
        old = getattr(self, "_anim_dlg", None)
        try:
            if old is not None and old.winfo_exists():
                old.close()
        except tk.TclError:
            pass
        self._anim_dlg = MethodAnimDialog(self, key, st, self.vars["material"].get() or "hBN",
                                          self.vars["marker_resist"].get(), on_choose=self.choose_method, autoplay=autoplay)
        return self._anim_dlg

    def choose_method(self, key):
        """點算法的格子：選它當主要算法（缺資料時先告訴你還缺什麼）。"""
        self.vars["primary_method"].set(key)
        b = self._stack_block(key)
        if b is not None and not b.ok:
            self.app.status(f"「{MT.PRIMARY.get(key, key)}」還缺：" + "、".join(b.missing) + "（先用其他算法，補齊後自動改用它）",
                            "warn")
        return b

    def _stack_block(self, key):
        st = getattr(self, "_stack_status", None)
        return st.block(key) if st is not None else None

    def _method_hover(self, key):
        self._hover_method = key
        self._stack_highlight()

    def _update_methods(self, st):
        """上面的算法格子：★ 現在用、✓ 可以算、缺幾格；文字寫現在用哪個、要填哪些。"""
        self._stack_status = st
        want = self.vars["primary_method"].get()
        if st is None:
            self.method_now.configure(text="還不能算：先填右邊的欄位（下面的流程動畫有教怎麼量）", fg=T.MUTED)
            for c in self.method_chips.values():
                c.configure(text=c.cget("text").split(" ")[0], bg=T.CHIP, fg=T.MUTED)
            self.method_need.configure(text="")
            return
        p = st.primary
        for key, c in self.method_chips.items():
            b = st.block(key)
            if b is None:
                continue
            if p is not None and key == p.key:
                txt, bg, fg = f"{key} ★ 現在用", self.acc["main"], "white"
            elif b.ok:
                txt, bg, fg = f"{key} ✓ 可以算", self.acc["soft"], self.acc["text"]
            else:
                txt, bg, fg = f"{key} 缺 {len(b.missing)} 格", T.CHIP, T.MUTED
            c.configure(text=txt, bg=bg, fg=fg)
        chosen = st.block(want) if want in MT.METHOD_FIELDS else None
        if chosen is not None and not chosen.ok:                 # 你選的算法還缺資料：先說它缺什麼
            show = chosen
            self.method_now.configure(text=f"你選的「{chosen.title.replace('　', ' ')}」還缺 " + "、".join(chosen.missing)
                                      + ("" if p is None else f"；先用 {p.key} 算"), fg=T.WARNING)
        elif p is None:
            short = min(st.blocks, key=lambda b: len(b.missing))
            self.method_now.configure(text=f"還不能算：最接近的是「{short.title.replace('　', ' ')}」，還缺 "
                                           + "、".join(short.missing), fg=T.WARNING)
            show = short
        else:
            how = "自動選" if want == "auto" else "你選的"
            self.method_now.configure(text=f"現在用（{how}）：{p.title.replace('　', ' ')}　［{p.category}］", fg=self.acc["text"])
            show = p
        need = []
        for ar in show.arrows:
            f = ARROW_FIELD.get(ar)
            if f and f in MT.FIELDS:
                need.append(MT.FIELDS[f][0] + (" ✓" if self.vars[f].get().strip() else " ✗"))
        extra = [m for m in show.missing if not any(m.startswith(MT.FIELDS[f][0]) for f in MT.FIELDS)]
        self.method_need.configure(text="這個算法要填：" + "、".join(need + [f"{m} ✗" for m in extra])
                                   + "　（✗ = 還沒填；怎麼量看下面的 ② / ④）")

    def select_stage(self, i, redraw=True):
        self.stage = i
        for k, b in enumerate(self.stage_btns):
            on = k == i
            b.configure(bg=self.acc["main"] if on else (self.acc["soft"] if k < i else T.CHIP),
                        fg="white" if on else (self.acc["text"] if k < i else T.MUTED))
        num, name, text = STAGES[i]
        self.stage_text.configure(text=f"{num} {name}：{text}")
        tau = self.tau_var.get() if i == 4 else None
        self.canvas.tip_x = None if i != 6 else self.canvas.tip_x
        self.canvas.set_stage(i, tau, redraw=redraw)

    def _scrub(self):
        if self.stage != 4:
            self.select_stage(4)
        self.canvas.tau = float(self.tau_var.get())
        self.tau_lab.configure(text=f"t = {self.canvas.tau:.1f} s")
        self.canvas.redraw()

    def stop(self):
        if self._anim:
            try:
                self.after_cancel(self._anim)
            except Exception:
                pass
        self._anim = None
        self._play_all = False

    def play_etch(self):
        self.stop()
        self.select_stage(4, redraw=False)            # 下面的第一格會畫，不用先畫一次（第一格不會多花一倍時間）
        self.tau_var.set(0.0)
        self.canvas.tau = 0.0
        self.canvas.particles = []
        self._seg_ends = self._segment_ends()
        self._t_total = self._seg_ends[-1] if self._seg_ends else 30.0
        self._tick()

    def play_all(self):
        self.stop()
        self._play_all = True
        self._all_stage = 0
        self._advance_all()

    def _advance_all(self):
        if not self._play_all or not self.winfo_exists():
            return
        i = self._all_stage
        if i == 4:
            self._play_all_after_etch = True
            self.play_etch()
            self._play_all = True
            return
        if i > 6:
            self._play_all = False
            return
        self.select_stage(i)
        if i == 6:
            self._tip_sweep(0)
            return
        self._all_stage += 1
        self._anim = self.after(1300, self._advance_all)

    def _tip_sweep(self, k):
        """⑦ 量測：AFM 探針沿著表面掃過去。"""
        if not self.winfo_exists() or self.stage != 6:
            return
        w = self.canvas.winfo_width()
        n = 90
        if k > n:
            self.canvas.tip_x = None
            self.canvas.redraw()
            self._play_all = False
            return
        self.canvas.tip_x = w * (0.04 + 0.92 * k / n)
        self.canvas.redraw()
        self._anim = self.after(30, lambda: self._tip_sweep(k + 1))

    def _segment_ends(self):
        try:
            steps = parse_steps(self.vars["steps"].get())
        except EtchInputError:
            steps = [30.0]
        out, acc = [], 0.0
        for s in steps:
            acc += s
            out.append(acc)
        return out

    def _tick(self):
        import time
        if not self.winfo_exists():
            return
        now = time.perf_counter()
        if now < self._pause_until:                    # 分段之間暫停
            self._anim = self.after(33, self._tick)
            return
        dt = self._t_total / 150.0                     # 整段約 5 秒播完
        tau = min(self.canvas.tau + dt, self._t_total)
        for end in self._seg_ends[:-1]:
            if self.canvas.tau < end <= tau:
                tau = end
                self._pause_until = now + 0.7
                self.tau_lab.configure(text=f"第 {self._seg_ends.index(end) + 1} 段結束，暫停")
                break
        else:
            self.tau_lab.configure(text=f"t = {tau:.1f} / {self._t_total:g} s")
        self.canvas.tau = tau
        self.tau_var.set(tau)
        self.canvas.step_particles()
        self.canvas.redraw()
        if tau >= self._t_total - 1e-9:
            self._anim = None
            if self._play_all:
                self._all_stage = 5
                self._anim = self.after(900, self._advance_all)
            return
        self._anim = self.after(33, self._tick)

    # ================================================================== 右：表單
    def _section(self, body, title, icon, hint=""):
        f = tk.Frame(body, bg=T.CARD)
        f.pack(fill="x", pady=(12, 2))
        tk.Label(f, text=f"{icon} {title}", bg=T.CARD, fg=self.acc["text"], font=T.font(11, "bold"), anchor="w").pack(
            fill="x")
        if hint:
            tk.Label(f, text=hint, bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left",
                     wraplength=T.px(440)).pack(fill="x")
        grid = tk.Frame(body, bg=T.CARD)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        grid._head = f                                     # 實際樣品選了算法時，整段用不到就連標題一起藏起來
        return grid

    def _field(self, grid, r, key, label, kind="entry", values=None, tip="", width=14, wkey=None):
        """wkey：同一個值在兩個地方各有一格（測試片、實際樣品都有 T_m）時，第二格的名字。"""
        wkey = wkey or key
        lab = tk.Label(grid, text=label, bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w")
        lab.grid(row=r, column=0, sticky="w", padx=(0, 8), pady=2)
        var = self.vars.get(key) or tk.StringVar(value="")
        self.vars[key] = var
        if kind == "combo":
            w = ttk.Combobox(grid, textvariable=var, values=values or [], width=width)
        elif kind == "readonly":
            w = ttk.Combobox(grid, textvariable=var, values=values or [], width=width, state="readonly")
        else:
            w = ttk.Entry(grid, textvariable=var, width=width)
        w.grid(row=r, column=1, sticky="ew", pady=2)
        holder = tk.Frame(grid, bg=T.CARD)
        holder.grid(row=r, column=2, sticky="w", padx=(4, 0))
        if key in AFM_FIELDS:
            b = ttk.Button(holder, text="📈", width=3, style=f"{self.key}.Small.TButton",
                           command=lambda k=key: self.import_afm(k))
            b.pack(side="left", padx=(0, 2))
            Tooltip(b, "從 AFM line profile 檔（Gwyddion / NanoScope 匯出的文字檔）自動找台階高度；可以一次選好幾條")
        st = tk.Label(holder, text="", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", width=13)
        st.pack(side="left")
        self.stats[wkey] = st
        self._stat_var[wkey] = key
        extra = ()
        tips = [t for t in (tip, HINT_MULTI if key in MULTI else "") if t]
        if tips:
            Tooltip(lab, "\n".join(tips))
            Tooltip(w, "\n".join(tips))
        var.trace_add("write", lambda *a: self.schedule())
        w.bind("<FocusIn>", lambda e, k=key: self._focus(k), add="+")
        self.widgets[wkey] = (lab, w, holder) + extra
        self.labels_text[wkey] = label
        self.labels_text.setdefault(key, label)
        return w

    def _build_form(self, parent):
        sf = ScrollFrame(parent)
        sf.pack(fill="both", expand=True)
        self.form_scroll = sf
        body = sf.body
        g = self._section(body, "樣品情境", "◎", "決定要填哪些格子、能用哪些算法")
        self.vars["sample_kind"] = tk.StringVar(value="test")
        for i, (k, text) in enumerate((("test", "測試片：單一材料，去光阻後量（原本的做法）"),
                                       ("stack", "實際樣品：hBN / graphene / hBN 疊層，蝕刻後光阻還在"))):
            ttk.Radiobutton(g, text=text, value=k, variable=self.vars["sample_kind"], style=f"{self.key}.TRadiobutton",
                            command=self._kind_changed).grid(row=i, column=0, columnspan=3, sticky="w")
        g = self._section(body, "樣品", "①", "材料、光阻與 pattern")
        self._field(g, 0, "material", "要蝕刻的材料", "combo", MATERIALS, "可以直接打其他材料名稱")
        self._field(g, 1, "resist", "光阻", "combo", RESISTS)
        self._field(g, 2, "resist_thickness", "光阻厚度 (nm，選填)", tip="蝕刻前的光阻厚度；蝕刻後也量的話（⑦ 光阻）可以算光阻蝕刻率")
        self._field(g, 3, "line_width", "pattern 線寬 (nm)", tip="被蝕刻的開口寬度。可以寫 500 或 0.5 um。"
                                                              "比較不同線寬的蝕刻率時一定要填")
        self._field(g, 4, "sample_type", "樣品類型（選填）", "combo", ["pattern", "direct", "test"])
        self._field(g, 5, "name", "操作者")

        g = self._section(body, "蝕刻製程", "⑤", "ICP、RF 功率沒有的可以不填；氣體最多三種")
        self._field(g, 0, "instrument", "機台", "combo", INSTRUMENTS)
        self.gas_vars = []
        gf = tk.Frame(g, bg=T.CARD)
        tk.Label(g, text="氣體 / 流量 (sccm)", bg=T.CARD, fg=T.TEXT, font=T.font(9)).grid(row=1, column=0, sticky="nw",
                                                                                     pady=2)
        gf.grid(row=1, column=1, columnspan=2, sticky="w")
        for i in range(3):
            gv, fv = tk.StringVar(), tk.StringVar()
            cb = ttk.Combobox(gf, textvariable=gv, values=[""] + GASES, width=6)
            cb.grid(row=i // 2, column=2 * (i % 2), padx=(0, 2), pady=(0, 2))       # 兩個一排，窄視窗也放得下
            e = ttk.Entry(gf, textvariable=fv, width=5)
            e.grid(row=i // 2, column=2 * (i % 2) + 1, padx=(0, 8), pady=(0, 2))
            for v in (gv, fv):
                v.trace_add("write", lambda *a: self.schedule())
            for w in (cb, e):
                w.bind("<FocusIn>", lambda ev: self._focus("gas"), add="+")
            self.gas_vars.append((gv, fv))
        self._field(g, 2, "icp_power", "ICP 功率 (W)", tip="ICP-RIE 的 coil / source 功率；RIE 沒有就空白")
        self._field(g, 3, "rf_power", "RF 功率 (W)", tip="platen / bias 功率")
        self._field(g, 4, "dc_bias", "DC bias (V，選填)")
        self._field(g, 5, "pressure", "壓力")
        self.vars["pressure_unit"] = tk.StringVar(value="Pa")
        ttk.Combobox(g, textvariable=self.vars["pressure_unit"], values=["Pa", "mTorr", "Torr", "mbar"], width=7,
                     state="readonly").grid(row=5, column=2, sticky="w", padx=(6, 0))
        self.vars["pressure_unit"].trace_add("write", lambda *a: self.schedule())
        self.widgets["pressure"][2].grid_remove()
        self._field(g, 6, "steps", "蝕刻時間 (s)", tip="一次蝕刻：30；分段：20+20+20 或 3x20；也可以寫 1.5min")

        holder = tk.Frame(body, bg=T.CARD)                 # 依樣品情境只顯示其中一組
        holder.pack(fill="x")
        self.test_body = tk.Frame(holder, bg=T.CARD)
        self.stack_body = tk.Frame(holder, bg=T.CARD)
        self._build_stack_form(self.stack_body)
        body_all, body = body, self.test_body
        g = self._section(body, "SiO2 蝕刻深度", "⑦", "選一種量法（大部分用 AFM 台階）")
        self.vars["sio2_method"] = tk.StringVar(value="marker")
        rf = tk.Frame(g, bg=T.CARD)
        rf.grid(row=0, column=0, columnspan=3, sticky="w")
        for i, (k, text) in enumerate(SIO2_METHODS.items()):
            ttk.Radiobutton(rf, text=text, value=k, variable=self.vars["sio2_method"], style=f"{self.key}.TRadiobutton",
                            command=self._method_changed).grid(row=i, column=0, sticky="w")
        self.vars["cross_check"] = tk.BooleanVar(value=False)
        cc = ttk.Checkbutton(rf, text="⇄ 交叉檢查：也用其他量法量了（例如 marker 和 AFM 台階都有）",
                             variable=self.vars["cross_check"], style=f"{self.key}.TCheckbutton",
                             command=self._method_changed)
        cc.grid(row=len(SIO2_METHODS), column=0, sticky="w", pady=(2, 0))
        Tooltip(cc, "勾選後會顯示其他量法的欄位：每一種都算一次 d_SiO2（材料也是），和上面選的主要量法比較，"
                    "差超過 max(1 nm, 2σ) 會提醒")
        self._field(g, 1, "sio2_step", "SiO2 台階 (nm)", tip="光阻保護的 SiO2 與蝕刻區之間的 AFM 台階")
        self._field(g, 2, "sio2_before", "SiO2 蝕刻前 h (nm)", tip="膜厚儀 / 橢偏儀量的絕對厚度")
        self._field(g, 3, "sio2_after", "SiO2 蝕刻後 h' (nm)")
        self._field(g, 4, "marker_before", "marker 蝕刻前 T_m (nm)", tip="塗光阻前，從 SiO2 量到 marker 頂端")
        self._field(g, 5, "marker_out", "H_m,out (nm)", tip="蝕刻、去光阻後，從蝕刻後的 SiO2 表面量到 marker 頂端（紅色箭頭）")
        self._field(g, 6, "marker_after_own", "marker 蝕刻後 T'_m（選填）",
                    tip="Cr/Au 通常不會被蝕刻，空白 = 等於 T_m。有量 marker 自己的台階才填")
        self.sio2_rows = {"afm_step": ["sio2_step"], "ellipsometer": ["sio2_before", "sio2_after"],
                          "marker": ["marker_before", "marker_out", "marker_after_own"], "none": []}

        g = self._section(body, "材料蝕刻深度", "⑦", "選一種量法；「從基板量」需要上面的 SiO2 蝕刻深度")
        self.vars["mat_method"] = tk.StringVar(value="outside")
        rf = tk.Frame(g, bg=T.CARD)
        rf.grid(row=0, column=0, columnspan=3, sticky="w")
        for i, (k, text) in enumerate(MAT_METHODS.items()):
            ttk.Radiobutton(rf, text=text, value=k, variable=self.vars["mat_method"], style=f"{self.key}.TRadiobutton",
                            command=self._method_changed).grid(row=i, column=0, sticky="w")
        self._field(g, 1, "mat_before", "材料蝕刻前 T (nm)", tip="塗光阻前量的材料厚度（從 SiO2 量到材料頂端）。"
                                                              "「圖案內台階」也建議填，才能判斷有沒有蝕穿")
        self._field(g, 2, "mat_step", "圖案內台階 S (nm)", tip="去光阻後，材料上「被保護區 − 蝕刻區」的台階 = T − T'")
        self._field(g, 3, "mat_out", "H_out (nm)", tip="從蝕刻後的 SiO2 表面量到材料頂端（紅色箭頭）")
        self.mat_rows = {"inside": ["mat_step"], "outside": ["mat_out"]}

        g = self._section(body, "光阻蝕刻率（選填）", "⑦", "蝕刻後也量了光阻厚度才填（蝕刻前厚度填在 ① 的「光阻厚度」）："
                                                        "算光阻蝕刻率、材料 / 光阻選擇比，判斷光阻夠不夠厚")
        self._field(g, 0, "resist_after", "光阻蝕刻後厚度 (nm)", tip="蝕刻後、去光阻前，用 AFM 或膜厚儀量的光阻厚度")

        body = body_all
        g = self._section(body, "OM 照片（選填）", "📷", "光學顯微鏡照片，蝕刻前、後各一張；沒有可以空白。"
                                                        "照片會複製到紀錄旁邊的 _images 資料夾，原始檔不會被修改")
        from .om_images import OMSlot
        of = tk.Frame(g, bg=T.CARD)
        of.grid(row=0, column=0, columnspan=4, sticky="w")
        self.om_slots = {}
        for k, (which, title) in enumerate((("before", "蝕刻前"), ("after", "蝕刻後"))):
            slot = OMSlot(of, f"OM {title}", self.key, on_change=self.schedule, size=(200, 140))
            slot.grid(row=0, column=k, padx=(0, 8), sticky="n")
            self.om_slots[which] = slot

        g = self._section(body, "備註", "✎")
        self._field(g, 0, "notes", "備註（選填）", width=30)

    def _radios(self, grid, r, key, choices, default):
        self.vars[key] = tk.StringVar(value=default)
        f = tk.Frame(grid, bg=T.CARD)
        f.grid(row=r, column=0, columnspan=3, sticky="w")
        for i, (k, text) in enumerate(choices.items()):
            ttk.Radiobutton(f, text=text, value=k, variable=self.vars[key], style=f"{self.key}.TRadiobutton",
                            command=self._stack_opts_changed).grid(row=i, column=0, sticky="w")
        return f

    def _build_stack_form(self, body):
        """實際樣品的欄位：依「什麼時候掃的」分組；每一格的說明 = 怎麼量到的。"""
        def sf(g, r, key, wkey=None):
            sym, name, how, _ = MT.FIELDS[key]
            return self._field(g, r, key, f"{sym}　{name} (nm)", tip=how, wkey=wkey)
        g = self._section(body, "marker 與量測", "Ⓜ", "marker 當高度基準：預設它不會被吃。實際上會變（被濺射變矮、沉積聚合物變高）"
                                                    "而且你知道變多少時，選「會變」填進去，每個用到 marker 的算法都會扣掉")
        self._ssecs = [g]
        self._mr_frame = self._radios(g, 0, "marker_resist", MT.MARKER_RESIST, "none")
        self._mm_frame = self._radios(g, 1, "marker_mode", MT.MARKER_MODES, "fixed")
        self._field(g, 2, "marker_delta", "Δ_m　marker 高度變化 (nm)",
                    tip="蝕刻後 − 蝕刻前：變高填正的、被吃掉填負的。怎麼知道：同配方測試片上的 marker 前後各量一次；"
                        "或看「R3」區塊反推的 Δ_m（用以前的 r_SiO2）")
        self._field(g, 3, "afm_sigma", "單點量測的誤差 (nm)", tip="只量一點的格子用這個當誤差（預設 ±1 nm）；量好幾點的用標準差")
        self._field(g, 4, "meas_width", "量測處的開口寬度", tip="AFM 是在多寬的開口量的，例如 3 um、600 nm（只寫數字：≤ 100 當 µm）。"
                                                              "窄開口吃得比寬的慢（RIE lag），探針也可能碰不到底："
                                                              "會算探針碰得到底的寬度，比測試片窄很多時提醒你")
        self._field(g, 5, "ref_width", "測試片的開口寬度", tip="以前同配方測試片（r_SiO2 的來源）的 pattern 線寬；"
                                                             "按「⤓ 帶入同配方的紀錄」會自動帶入。量測處比它窄 3 倍以上會提醒 RIE lag")
        g = self._section(body, "蝕刻前（顯影後，沿著開口掃）", "⑤前", "輪廓由低到高：SiO2 → bottom hBN → top hBN；"
                                                                 "開口整個落在 hBN 上、看不到 SiO2 時，T_bot 留空（用光阻當尺 R2）")
        self._ssecs.append(g)
        sf(g, 0, "bot_before")
        sf(g, 1, "top_before")
        sf(g, 2, "marker_before", wkey="s_marker_before")
        sf(g, 3, "ph_before")
        sf(g, 4, "pm_before")
        g = self._section(body, "蝕刻後（光阻還在，同一條線再掃一次）", "⑦後", "地板 = 被吃過的 SiO2 表面")
        self._ssecs.append(g)
        sf(g, 0, "bot_out")
        sf(g, 1, "tot_out")
        sf(g, 2, "marker_out", wkey="s_marker_out")
        sf(g, 3, "ph_after")
        sf(g, 4, "pm_after")
        sf(g, 5, "res_step")
        rl = tk.Label(g, text="殘留台階是在哪裡量的", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w")
        rl.grid(row=6, column=0, columnspan=3, sticky="w")
        self._res_from_w = (rl, self._radios(g, 7, "res_from", MT.RES_FROM, "bot"))
        g = self._section(body, "參考的蝕刻率、主要算法", "⑧", "沒有 marker 可以當基準時，用以前同配方紀錄的蝕刻率")
        self._ssecs.append(g)
        self._field(g, 0, "r_sio2_ref", "以前的 r_SiO2 (nm/s)", tip="同配方、量過 SiO2 的紀錄；可以填好幾筆（逗號分開），會取平均 ± 標準差")
        self._field(g, 1, "r_resist_ref", "以前的 r_PMMA (nm/s)", tip="同配方、有 marker 的紀錄裡 R2 順便得到的光阻蝕刻率")
        b = ttk.Button(g, text="⤓ 帶入同配方的紀錄", style=f"{self.key}.Small.TButton", command=self.fill_reference)
        b.grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 4))
        self.ref_btn = b
        tk.Label(g, text="主要算法", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w").grid(row=3, column=0, sticky="w")
        if "primary_method" not in self.vars:
            self.vars["primary_method"] = tk.StringVar(value="auto")
            self.primary_disp = tk.StringVar(value=MT.PRIMARY["auto"])
        cb = ttk.Combobox(g, textvariable=self.primary_disp, values=list(MT.PRIMARY.values()), state="readonly", width=24)
        cb.grid(row=3, column=1, columnspan=2, sticky="ew")
        cb.bind("<<ComboboxSelected>>", lambda e: self.vars["primary_method"].set(
            next((k for k, v in MT.PRIMARY.items() if v == self.primary_disp.get()), "auto")))
        self.vars["primary_method"].trace_add("write", lambda *a: (
            self.primary_disp.set(MT.PRIMARY.get(self.vars["primary_method"].get(), MT.PRIMARY["auto"])),
            self.apply_method_filter(), self.schedule()))
        self.primary_cb = cb

    STACK_ROWS = {"bot_before": "bot_before", "top_before": "top_before", "marker_before": "s_marker_before",
                  "ph_before": "ph_before", "pm_before": "pm_before", "bot_out": "bot_out", "tot_out": "tot_out",
                  "marker_out": "s_marker_out", "ph_after": "ph_after", "pm_after": "pm_after", "res_step": "res_step",
                  "r_sio2_ref": "r_sio2_ref", "r_resist_ref": "r_resist_ref"}

    def method_focus(self):
        """選了某個算法、而且勾著「只顯示這個算法要的」→ 那個算法的 key；否則 None（全部顯示）。"""
        k = self.vars["primary_method"].get() if "primary_method" in self.vars else "auto"
        fv = getattr(self, "filter_var", None)
        return k if (k in MT.METHOD_FIELDS and (fv is None or fv.get())) else None

    def apply_method_filter(self):
        """選了算法：右邊只留那個算法要的格子（整段用不到就連標題一起藏起來），圖上只畫它用到的箭頭。"""
        if not hasattr(self, "_ssecs"):
            return
        k = self.method_focus()
        need = set(MT.METHOD_FIELDS[k]) if k else set(self.STACK_ROWS)
        for f, wkey in self.STACK_ROWS.items():
            for w in self.widgets.get(wkey, ()):
                (w.grid() if f in need else w.grid_remove())
        marker = k is None or k in MT.USES_MARKER
        for w in (self._mr_frame, self._mm_frame):
            (w.grid() if marker else w.grid_remove())
        delta = marker and self.vars["marker_mode"].get() == "delta"
        for w in self.widgets["marker_delta"]:
            (w.grid() if delta else w.grid_remove())
        for w in self._res_from_w:
            (w.grid() if (k is None or k == "R4") else w.grid_remove())
        (self.ref_btn.grid() if (k is None or need & {"r_sio2_ref", "r_resist_ref"}) else self.ref_btn.grid_remove())
        g_marker, g_before, g_after, g_ref = self._ssecs
        show = {g_marker: True, g_ref: True,
                g_before: k is None or bool(need & {"bot_before", "top_before", "marker_before", "ph_before", "pm_before"}),
                g_after: k is None or bool(need & {"bot_out", "tot_out", "marker_out", "ph_after", "pm_after", "res_step"})}
        for g in self._ssecs:
            g._head.pack_forget()
            g.pack_forget()
        for g in self._ssecs:                                  # 照原本的順序放回去
            if show[g]:
                g._head.pack(fill="x", pady=(12, 2))
                g.pack(fill="x")
        only = set(MT.method_arrows(k)) if k else None
        for cv in (getattr(self, "stack_canvas", None), getattr(self, "stack_anim", None)):
            if cv is not None:
                cv.only = only
                cv.redraw_soon()

    def fill_reference(self):
        """從紀錄表找同配方（機台、氣體、流量、功率一樣）的 r_SiO2、r_光阻，填進參考的格子。"""
        df = getattr(self.panel, "df", None)
        try:
            ref = MT.reference_rates(df, self.inputs(), exclude_id=(self.edit or {}).get("rid"))
        except Exception as e:
            self.app.status(f"找同配方紀錄時出錯：{e}", "warn")
            return None
        for key, vals in (("r_sio2_ref", ref["sio2"]), ("r_resist_ref", ref["resist"])):
            if vals:
                self.vars[key].set(", ".join(f"{v:.4g}" for v in vals[-12:]))
        wt = MT.width_text(ref.get("width", []))
        if wt and not self.vars["ref_width"].get().strip():
            self.vars["ref_width"].set(wt)
        n1, n2 = len(ref["sio2"]), len(ref["resist"])
        self.app.status(f"同配方的紀錄：r_SiO2 {n1} 筆、r_光阻 {n2} 筆" + ("（沒有找到：機台、氣體、流量、功率要完全一樣）"
                                                                    if not (n1 or n2) else "，已帶入"), "ok" if n1 or n2 else "warn")
        return ref

    def is_stack(self):
        return self.vars["sample_kind"].get() == "stack"

    def _stack_opts_changed(self):
        self.stack_canvas.set_state(marker_resist=self.vars["marker_resist"].get())
        self.stack_anim.set_state(marker_resist=self.vars["marker_resist"].get())
        self.apply_method_filter()                           # marker_delta 跟著「marker 高度會變」、選的算法
        self.schedule()

    def _kind_changed(self):
        stack = self.is_stack()
        (self.test_body.pack_forget() if stack else self.stack_body.pack_forget())
        (self.stack_body if stack else self.test_body).pack(fill="x")
        (self.left_test.pack_forget() if stack else self.left_stack.pack_forget())
        (self.left_stack if stack else self.left_test).pack(fill="both", expand=True)
        if stack:
            self.stop()
            self._stack_opts_changed()
        else:
            self.stop_stack()
        self.schedule()

    def open_methods(self):
        """🧮 每個算法各自的區塊（示意圖 + 完整計算過程）。"""
        inp = self.inputs()
        try:
            res = compute(inp)
        except EtchInputError as e:
            self.app.status(f"還不能算：{e}", "warn")
            res = None
        self._methods = MethodsDialog(self, inp, res)
        return self._methods

    def _method_changed(self):
        sm, mm = self.vars["sio2_method"].get(), self.vars["mat_method"].get()
        cross = bool(self.vars["cross_check"].get())
        for rows, cur in ((self.sio2_rows, sm), (self.mat_rows, mm)):
            for m, keys in rows.items():
                for k in keys:
                    show = m == cur or (cross and m != "none")
                    for w in self.widgets[k]:
                        (w.grid() if show else w.grid_remove())
                    other = show and m != cur
                    self.widgets[k][0].configure(text=("⇄ " if other else "") + self.labels_text[k],
                                                 fg=T.MUTED if other else T.TEXT)
        lab = self.widgets["mat_before"][0]
        lab.configure(text="材料蝕刻前 T (nm)" + ("" if mm == "outside" else "（建議填）"))
        only = {"mat_before"} | set(self.sio2_rows.get(sm, [])) | set(self.mat_rows.get(mm, []))   # 圖上只畫用到的量
        if cross:
            only |= {k for keys in list(self.sio2_rows.values()) + list(self.mat_rows.values()) for k in keys}
        self.canvas.only = only
        self.canvas.redraw()
        self.schedule()

    def _focus(self, key):
        if self.is_stack():
            self._hi_field = key if key in FIELD_ARROW else None
            self._stack_highlight()
            return
        stage = FIELD_STAGE.get(key)
        if stage is not None and stage != self.stage and not self._anim:
            self.select_stage(stage)
        self.canvas.set_highlight(key)

    def _stack_highlight(self):
        """示意圖：游標在哪一格就亮那支箭頭；滑鼠停在某個算法上 → 亮那個算法的量；其他時候 → 主要算法用到的量。"""
        key = getattr(self, "_hi_field", None)
        st = getattr(self, "_stack_status", None)
        hov = st.block(self._hover_method) if (st is not None and getattr(self, "_hover_method", None)) else None
        if hov is not None:
            hi = hov.arrows
        elif key:
            hi = [FIELD_ARROW[key]]
        else:
            hi = st.primary.arrows if st is not None and st.primary else []
        filled = [k for k in MT.STACK_KEYS if self.vars[k].get().strip()]
        self.stack_canvas.set_state(highlight=hi, filled=filled)
        if getattr(self, "stack_anim", None) is not None:
            self.stack_anim.set_state(highlight=hi, filled=filled)

    def _scroll_to(self, w):
        w.focus_set()
        try:
            self.update_idletasks()
            y = w.winfo_rooty() - self.form_scroll.body.winfo_rooty()
            h = max(self.form_scroll.body.winfo_height(), 1)
            self.form_scroll.canvas.yview_moveto(max(0, (y - 80) / h))
        except tk.TclError:
            pass

    def focus_field(self, key):
        """點示意圖上的箭頭 → 選好量法、跳到欄位。"""
        if self.is_stack():
            wkey = f"s_{key}" if f"s_{key}" in self.widgets else key
            if wkey in self.widgets:
                self._scroll_to(self.widgets[wkey][1])
            return
        if key in ("sio2_step",):
            self.vars["sio2_method"].set("afm_step")
        elif key in ("sio2_before", "sio2_after"):
            self.vars["sio2_method"].set("ellipsometer")
        elif key in ("marker_out", "marker_after_own"):
            self.vars["sio2_method"].set("marker")
        elif key == "mat_step":
            self.vars["mat_method"].set("inside")
        elif key == "mat_out":
            self.vars["mat_method"].set("outside")
        self._method_changed()
        if key in self.widgets:
            w = self.widgets[key][1]
            w.focus_set()
            try:
                self.update_idletasks()
                y = w.winfo_rooty() - self.form_scroll.body.winfo_rooty()
                h = max(self.form_scroll.body.winfo_height(), 1)
                self.form_scroll.canvas.yview_moveto(max(0, (y - 80) / h))
            except tk.TclError:
                pass
        self.canvas.set_highlight(key)

    def _fit_stage_tabs(self, width):
        """流程分頁放不下時只顯示編號（①②③…），滑鼠停上去看名稱；變寬再顯示完整名稱。"""
        import tkinter.font as tkfont
        try:
            f = tkfont.Font(root=self, font=self._stage_full[0][0].cget("font"))
            pad = 2 * int(float(str(self._stage_full[0][0].cget("padx")))) + 4
            arrows = sum(w.winfo_reqwidth() for w in self._stage_full[0][0].master.winfo_children()
                         if w not in [b for b, *_ in self._stage_full])
        except (tk.TclError, ValueError, IndexError):
            return
        need = arrows + sum(f.measure(full) + pad for _, full, _ in self._stage_full)
        compact = getattr(self, "_stage_compact", False)
        want = need > width if not compact else need + 16 > width
        if want == compact:
            return
        self._stage_compact = want
        for b, full, num in self._stage_full:
            b.configure(text=num if want else full)
            if not getattr(b, "_tip", None):
                try:
                    from .params_panel import Tooltip
                    b._tip = Tooltip(b, full)
                except Exception:
                    b._tip = True

    # ================================================================== 下：結果
    def _build_bottom(self):
        bf = tk.Frame(self, bg=T.CARD, padx=12, pady=8, highlightthickness=1, highlightbackground=T.BORDER)
        bf.pack(side="bottom", fill="x")
        # 先放右邊的按鈕（視窗變窄時最後才被擠到）、再放左邊的結果，中間的算式最先縮
        right = tk.Frame(bf, bg=T.CARD)
        right.pack(side="right", fill="y")
        left = tk.Frame(bf, bg=T.CARD)
        left.pack(side="left", fill="y")
        self.big = tk.Label(left, text="—", bg=T.CARD, fg=self.acc["text"] if hasattr(self, "acc") else T.TEXT,
                            font=T.font(16, "bold"), anchor="w")
        self.big.pack(anchor="w")
        self.small = tk.Label(left, text="", bg=T.CARD, fg=T.TEXT, font=T.font(10), anchor="w", justify="left",
                              wraplength=T.px(360))
        self.small.pack(anchor="w")
        self.checks = tk.Label(left, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left",
                               wraplength=T.px(360))
        self.checks.pack(anchor="w", pady=(4, 0))
        mid = tk.Frame(bf, bg=T.CARD)
        mid.pack(side="left", fill="both", expand=True, padx=(16, 8))
        mh = tk.Frame(mid, bg=T.CARD)
        mh.pack(fill="x")
        self.methods_btn = ttk.Button(mh, text="🧮 計算過程", style=f"{self.key}.Small.TButton", command=self.open_methods)
        self.methods_btn.pack(side="right")
        tk.Label(mh, text="算式（代入你的數字）", bg=T.CARD, fg=T.FAINT, font=T.font(8, "bold"), anchor="w").pack(
            side="left", fill="x", expand=True)
        self.explain = tk.Text(mid, height=5, width=24, font=(T.MONO_FAMILY, 9), bg=T.TEXT_BG, fg=T.TEXT, bd=0,
                               wrap="word", highlightthickness=1, highlightbackground=T.BORDER, padx=6, pady=4)
        self.explain.pack(fill="both", expand=True)
        self.explain.tag_configure("warn", foreground=T.WARNING)
        self.ok_btn = ttk.Button(right, text="寫入紀錄", style=f"{self.key}.Accent.TButton", command=self.save)
        self.ok_btn.pack(fill="x")
        ttk.Button(right, text="取消", style=f"{self.key}.Ghost.TButton", command=self.cancel).pack(fill="x", pady=4)
        self.keep_var = tk.BooleanVar(value=False)
        self.keep_box = ttk.Checkbutton(right, text="寫入後繼續新增", variable=self.keep_var,
                                        style=f"{self.key}.TCheckbutton")
        self.keep_box.pack(anchor="w")

    def schedule(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.after(150, self.refresh)

    def inputs(self) -> EtchInput:
        v = {k: (var.get() if isinstance(var, tk.BooleanVar) else var.get().strip()) for k, var in self.vars.items()}
        kw = {f.name: v[f.name] for f in fields(EtchInput) if f.name in v}
        kw["gases"] = [(g.get().strip(), f.get().strip()) for g, f in self.gas_vars if g.get().strip()]
        return EtchInput(**kw)

    def _update_stats(self):
        for wkey, st in self.stats.items():
            key = self._stat_var.get(wkey, wkey)
            if key not in MULTI:
                continue
            try:
                m = parse_values(self.vars[key].get(), key)
                st.configure(text="" if m is None else ("單點" if m.n == 1 else f"{m.mean:.2f} ± {m.std:.2f}（{m.n}）"),
                             fg=T.MUTED)
            except EtchInputError:
                st.configure(text="看不懂", fg=T.ERROR)
        st = self.stats.get("steps")
        try:
            steps = parse_steps(self.vars["steps"].get())
            st.configure(text=f"{len(steps)} 段，共 {sum(steps):g} s" if len(steps) > 1 else f"共 {sum(steps):g} s",
                         fg=T.MUTED)
        except EtchInputError:
            st.configure(text="看不懂", fg=T.ERROR)

    def refresh(self):
        self._job = None
        if not self.winfo_exists():
            return
        self._update_stats()
        inp = self.inputs()
        vals = {"material": inp.material, "resist": inp.resist}
        try:
            res = compute(inp)
            self.result = res
            vals.update(t=res.t_total, steps=res.t_steps, d_mat=res.d_mat, d_sio2=res.d_sio2 or 0.0,
                        line_width=res.line_width_nm, marker_etched=max(res.marker_etched or 0.0, 0.0))
            T_ = res.measures.get("mat_before")
            vals["T"] = T_.mean if T_ else max(res.d_mat * 1.6, 10.0)
            tm = res.measures.get("marker_before")
            vals["T_m"] = tm.mean if tm else 50.0
            rb = res.measures.get("resist_thickness")
            if res.d_resist is not None and rb is not None and rb.mean > 0:
                vals["resist_frac"] = max(0.0, min(res.d_resist / rb.mean, 1.0))   # 動畫裡光阻跟著變薄
            mat = inp.material or "材料"
            bound = "≥ " if res.lower_bound else ""
            self.big.configure(text=f"r_{mat} = {bound}{res.r_mat:.4g} ± {res.sr_mat:.2g} nm/s",
                               fg=T.WARNING if res.lower_bound else self.acc["text"])
            sio2 = "SiO2：沒有量" if res.r_sio2 is None else f"r_SiO2 = {res.r_sio2:.4g} ± {res.sr_sio2:.2g} nm/s"
            sel = "" if res.selectivity is None else f"　選擇比 {res.selectivity:.3g}"
            resist = ""
            if res.r_resist is not None:
                resist = (f"\nr_光阻 = {'≥ ' if res.resist_through else ''}{res.r_resist:.4g} nm/s"
                          + (f"　材料 / 光阻 = {res.sel_resist:.3g}" if res.sel_resist else "")
                          + (f"　光阻約撐 {res.resist_life:.0f} s" if res.resist_life else ""))
            self.small.configure(text=f"{sio2}{sel}　｜　t = {res.t_total:g} s{resist}")
            order = sorted(res.checks, key=lambda c: c[0])                # 有問題的排前面
            self.checks.configure(text="\n".join(("✓ " if ok else "⚠ ") + txt for ok, txt in order[:5]),
                                  fg=T.WARNING if res.warnings else T.MUTED)
            self.explain.delete("1.0", "end")
            self.explain.insert("end", "\n".join(res.explain))
            for w in res.warnings:
                self.explain.insert("end", "\n⚠ " + w, "warn")
            self.ok_btn.state(["!disabled"])
        except EtchInputError as e:
            self.result = None
            try:
                vals["steps"] = parse_steps(inp.steps)
                vals["t"] = sum(vals["steps"])
            except EtchInputError:
                vals["t"] = 30.0
            vals["_demo"] = True
            self.big.configure(text="還不能算", fg=T.MUTED)
            self.small.configure(text=str(e))
            self.checks.configure(text="")
            self.explain.delete("1.0", "end")
            self.explain.insert("end", "依照右邊選的量法填好欄位，這裡會顯示代入數字的算式。")
            self.ok_btn.state(["disabled"])
        if "T" not in vals:
            try:
                m = parse_values(self.vars["mat_before"].get())
                vals["T"] = m.mean if m else 60.0
            except EtchInputError:
                vals["T"] = 60.0
        self.canvas.set_values(vals)
        if self.is_stack():
            self._update_methods(self._stack_status_of(inp))
            self._stack_highlight()
        t_total = vals.get("t", 30.0)
        self.scale.configure(to=max(t_total, 1e-6))

    def _stack_status_of(self, inp):
        """每個算法能不能算、缺什麼（還不能算的時候也要，才能告訴你缺哪幾格）。"""
        st = getattr(self.result, "stack", None) if self.result is not None else None
        if st is not None:
            return st
        try:
            sig = float(inp.afm_sigma) if str(inp.afm_sigma).strip() else 1.0
        except ValueError:
            sig = 1.0
        try:
            steps = parse_steps(inp.steps)
            t = sum(steps) or 1.0
        except EtchInputError:
            t = 1.0
        try:
            return MT.compute_stack(inp, t, parse_values, single_sigma=abs(sig))
        except EtchInputError:
            return None

    # ================================================================== 存檔
    def _load(self, d):
        for k, v in (d or {}).items():
            if k == "gases":
                for i, (gv, fv) in enumerate(self.gas_vars):
                    g, f = (v[i] if i < len(v) else ("", ""))
                    gv.set(g)
                    fv.set(f)
            elif k in self.vars and v is not None:
                if isinstance(self.vars[k], tk.BooleanVar):
                    self.vars[k].set(bool(v))
                else:
                    self.vars[k].set(str(v))
        if not any(g.get() for g, _ in self.gas_vars):
            self.gas_vars[0][0].set("SF6")
        for k, default in (("material", "hBN"), ("resist", "PMMA"), ("instrument", "ICP-RIE"), ("steps", "30")):
            if not self.vars[k].get():
                self.vars[k].set(default)

    def save(self):
        from .. import __version__
        try:
            inp = self.inputs()
            res = compute(inp)
        except EtchInputError as e:
            messagebox.showwarning("新增蝕刻紀錄", str(e), parent=self)
            return
        if res.lower_bound and not messagebox.askyesno(
                "已蝕穿", "材料已經蝕穿，這筆只能得到蝕刻率的下限。\n還是要寫入嗎？（紀錄會標記為「蝕穿」）", parent=self):
            return
        rec = store.make_record(inp, res, version=__version__)
        path = self.panel.csv_path()
        if self.edit:
            self._save_edit(rec, path)
            return
        try:
            existing = store.read_log(path)
        except Exception:
            existing = None
        dup = store.find_duplicates(existing, rec)
        if dup and not messagebox.askyesno(
                "可能重複", f"第 {', '.join(map(str, dup))} 筆的輸入和這筆完全一樣。\n還是要寫入嗎？", parent=self):
            return
        notes = []
        rec["Record ID"] = store.new_id()
        rec["Revision"] = 1
        notes += self._attach_om(rec, path)
        try:
            rec = store.append_record(rec, path)
        except store.NeedsUpgrade:
            if store.file_schema(path) != "v1":
                messagebox.showerror("新增蝕刻紀錄", f"紀錄檔的欄位看不懂，沒有寫入：\n{path}", parent=self)
                return
            if not messagebox.askyesno(
                    "升級紀錄檔", "這份紀錄是舊格式（20 個欄位）。\n\n要先備份，再把新欄位（材料、線寬、ICP / RF、"
                                 "氣體流量、誤差…）加在最後面嗎？舊欄位與舊紀錄都不會改變。", parent=self):
                return
            backup = store.upgrade_file(path)
            notes.append(f"舊紀錄已備份：{os.path.basename(str(backup))}")
            rec = store.append_record(rec, path)
        except OSError as e:
            messagebox.showerror("新增蝕刻紀錄", f"寫入 CSV 失敗（檔案是不是被 Excel 開著？）：\n{e}", parent=self)
            return
        notes.insert(0, f"已寫入 {os.path.basename(str(path))}")
        et = self.app.settings.get("etching", {})
        if et.get("xlsx_mirror"):
            try:
                store.append_xlsx(rec, os.path.splitext(str(path))[0] + ".xlsx")
                notes.append("Excel 也已更新")
            except Exception as e:
                notes.append(f"Excel 更新失敗：{e}")
        if et.get("gsheet_enabled"):
            settings = self.app.settings

            def work():
                try:
                    from ..etching import gsync
                    gsync.append(rec, settings)
                    self.app.post(("status", ("Google Sheet 也已寫入", "ok")))
                except Exception as e:
                    self.app.post(("status", (f"Google Sheet 寫入失敗（本機 CSV 已存好；之後可以按 ☁ 同步 補上）：{e}",
                                              "error")))
            self.app.submit(work)
            notes.append("Google Sheet 寫入中…")
        keep = {k: self.vars[k].get() for k in KEEP_FIELDS if k in self.vars}
        keep["gases"] = [(g.get(), f.get()) for g, f in self.gas_vars]
        self.app.state["etch_last2"] = keep
        self.app.save_state_soon()
        self.app.status("；".join(notes), "ok")
        self.panel.source_var.set("本機 CSV")
        self.panel.reload(select_last=True)
        self.clear_draft()
        if self.keep_var.get():
            for k in (MULTI - {"resist_thickness"}) | {"notes"}:
                self.vars[k].set("")
            for slot in self.om_slots.values():
                slot.set(None, notify=False)
            self.start_draft(self.app)                          # 下一筆重新開始暫存
        else:
            self.close()

    def _attach_om(self, rec, path, rid=None):
        """把選的 OM 照片複製到紀錄旁邊的 _images 資料夾，路徑寫進 rec。回傳要顯示的訊息。"""
        rid = rid or rec["Record ID"]
        msgs = []
        for which, slot in self.om_slots.items():
            src = slot.value
            if not src:
                rec[f"OM {which}"] = ""
                continue
            if not os.path.isfile(src):                  # 修改時原本的照片不見了：保留原本的路徑
                rec[f"OM {which}"] = (self.edit or {}).get("row", {}).get(f"OM {which}", "") if self.edit else ""
                msgs.append(f"找不到 OM 照片：{os.path.basename(src)}")
                continue
            try:
                rec[f"OM {which}"] = store.attach_image(path, rid, which, src)
            except OSError as e:
                rec[f"OM {which}"] = ""
                msgs.append(f"OM 照片複製失敗：{e}")
        if any(rec.get(f"OM {w}") for w in self.om_slots):
            msgs.append("OM 照片已存到 " + store.images_dir(path).name)
        return msgs

    def import_afm(self, key):
        """📈：從 AFM line profile 檔找台階高度，填進這個欄位。"""
        from .afm_import import AfmImportDialog
        win = AfmImportDialog(self, key, self.labels_text.get(key, key))
        self._afm = win
        return win

    def _save_edit(self, rec, path):
        """修改模式：取代那一筆（舊值寫進修改歷史），同步 Excel / Google Sheet。"""
        rid, n = self.edit["rid"], self.edit["n"]
        extra = self._attach_om(rec, path, rid)
        try:
            old, new = store.replace_record(path, rid, rec)
        except store.RecordNotFound as e:
            messagebox.showerror("修改紀錄", str(e), parent=self)
            return
        except OSError as e:
            messagebox.showerror("修改紀錄", f"寫入 CSV 失敗（檔案是不是被 Excel 開著？）：\n{e}", parent=self)
            return
        notes = [f"第 {n} 筆已修改（修改前的值在「修改歷史」，可以還原）"] + extra
        et = self.app.settings.get("etching", {})
        if et.get("xlsx_mirror"):
            try:
                store.export_xlsx(store.read_log(path), os.path.splitext(str(path))[0] + ".xlsx")
                notes.append("Excel 也已更新")
            except Exception as e:
                notes.append(f"Excel 更新失敗：{e}")
        if et.get("gsheet_enabled"):
            settings = self.app.settings

            def work():
                try:
                    from ..etching import gsync
                    gsync.update(rid, new, old, settings)
                    self.app.post(("status", ("Google Sheet 也已修改", "ok")))
                except Exception as e:
                    self.app.post(("status", (f"Google Sheet 修改失敗（本機 CSV 已改好）：{e}", "error")))
            self.app.submit(work)
            notes.append("Google Sheet 修改中…")
        self.app.status("；".join(notes), "ok")
        self.panel.reload(select_id=rid)
        self.clear_draft()
        self.close()

    # ---- 自動暫存（drafts.py）
    def draft_key(self):
        return key_for("etch", self.edit["rid"]) if self.edit else key_for("etch", "new")

    def draft_meta(self):
        mat = self.vars["material"].get().strip() if "material" in self.vars else ""
        filled = sum(1 for k, v in self.vars.items() if not isinstance(v, tk.BooleanVar) and str(v.get()).strip()
                     and k not in KEEP_FIELDS)
        return {"dialog": "etch", "edit_rid": self.edit["rid"] if self.edit else "",
                "n": self.edit["n"] if self.edit else "", "title": self.title(), "material": mat, "filled": filled}

    def draft_payload(self):
        return {"vars": {k: (bool(v.get()) if isinstance(v, tk.BooleanVar) else str(v.get())) for k, v in self.vars.items()},
                "gases": [[g.get(), f.get()] for g, f in self.gas_vars],
                "om": {w: s.value or "" for w, s in self.om_slots.items()}}

    def apply_draft(self, p):
        for k, v in (p.get("vars") or {}).items():
            if k in self.vars:
                self.vars[k].set(bool(v) if isinstance(self.vars[k], tk.BooleanVar) else str(v))
        for i, (gv, fv) in enumerate(self.gas_vars):
            g = (p.get("gases") or [])[i] if i < len(p.get("gases") or []) else ["", ""]
            gv.set(g[0])
            fv.set(g[1])
        for w, path in (p.get("om") or {}).items():
            if w in self.om_slots:
                self.om_slots[w].set(path or None, notify=False)
        self._kind_changed()
        self._method_changed()
        self.schedule()

    def cancel(self):
        """取消 / 關掉 / Esc：填了還沒寫入的話先問（十幾個數字不會一按就不見）。"""
        if self.draft_dirty() and not messagebox.askyesno(
                "取消", "這一筆填了還沒寫入，要放棄嗎？\n（放棄就不會留暫存）", parent=self):
            return False
        self.clear_draft()
        self.close()
        return True

    def close(self):
        self.stop()
        self.stop_stack()
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


def prefill_from_record(row):
    """從表格裡的一筆紀錄取出「條件」（不含量測值），給「以這筆為範本」用。"""
    raw = row.get("Raw inputs", "")
    try:
        d = json.loads(raw)
    except (TypeError, ValueError):
        d = {}
    if not d:                                   # 舊紀錄：從舊欄位推
        d = {"material": row.get("Material") or "hBN", "instrument": row.get("Method", ""),
             "name": row.get("Name", ""), "sample_type": row.get("Type", ""),
             "steps": f"{row.get('T (sec)'):g}" if isinstance(row.get("T (sec)"), float) and row.get("T (sec)") == row.get("T (sec)") else "",
             "gases": [(g, "") for g in str(row.get("Gas", "")).split("+") if g]}
    out = {k: v for k, v in d.items() if k in KEEP_FIELDS or k == "gases"}
    if "gases" in out:
        out["gases"] = [tuple(x) for x in out["gases"]]
    return out
