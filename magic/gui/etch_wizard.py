"""新增蝕刻紀錄（v2）：製程時間軸 ＋ 示意圖動畫 ＋ 依量法顯示的輸入欄位 ＋ 即時結果。

左邊：①～⑦製程步驟（點一下看那一步的剖面與說明）、示意圖、▶ 播放蝕刻、▶▶ 播放全流程
右邊：樣品 → 蝕刻製程 → SiO2 蝕刻深度 → 材料蝕刻深度（只顯示選到的量法需要的欄位）
下面：結果卡（蝕刻率、有沒有蝕穿 / 吃穿多少、選擇比）、檢查、可以打開的「計算方法與過程」；「寫入紀錄」才存檔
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
from ..etching.model import EtchInput, EtchInputError, compute, parse_steps, parse_values
from . import theme as T
from .etch_methods_ui import (FIELD_ARROW, STACK_STAGES, MethodAnimDialog, MethodsDialog, StackAnim,
                              StackDiagram, TestMethodAnimDialog)
from .etch_schematic import STAGES, Schematic
from .params_panel import Tooltip
from .drafts import DraftMixin, key_for
from .etch_form import EtchFormMixin
from .widgets import Paned, fit_label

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


class EtchWizard(EtchFormMixin, DraftMixin, tk.Toplevel):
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
                           "　① 選樣品種類 → ② 選怎麼量 → ③ 只填紅色的格子；下面即時算出蝕刻率",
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
            if not str(last.get("name") or "").strip():          # v0.52：操作者預設 = 共用的 identity.json 名字
                try:
                    from ..core.settings import user_name
                    nm = user_name(self.app.settings)
                except Exception:                                # noqa: BLE001
                    nm = ""
                if nm:
                    last["name"] = nm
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
        # v0.71：按鈕列先排（在示意圖前面）：視窗縮到最小時是示意圖變矮，按鈕不會被切掉
        ctl.pack(side="bottom", fill="x", pady=(4, 0), before=self.canvas)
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
        self.method_box = mb                                 # 選算法在右邊的 ②；這裡只寫現在用哪一個 + 動畫
        self.anim_btn = ttk.Button(mb, text="▶ 這個算法怎麼算（動畫）", style=f"{self.key}.Small.TButton",
                                   command=self.open_method_anim)
        self.anim_btn._tip_text = "按一下就自動播：每個量是什麼、為什麼要它 → 蝕刻前怎麼掃 → 蝕刻 → 蝕刻後怎麼掃 → 式子怎麼推 → 代入你的數字"
        self.anim_btn.pack(side="right", anchor="n")
        self.method_now = fit_label(tk.Label(mb, text="", bg=T.SUBTLE, fg=self.acc["text"], font=T.font(10, "bold"),
                                             anchor="w", justify="left"), 4)
        self.method_now.pack(side="left", fill="x", expand=True)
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
        """算完（或還不能算）：② 的小卡寫 ★ 現在用 / ✓ 可以算 / 缺幾格；左上寫現在用哪一個；選的算法還缺什麼（紅字）。"""
        self._stack_status = st
        want = self.vars["primary_method"].get()
        extra = ""
        if st is None:
            self.method_now.configure(text="還不能算：先填右邊紅色的格子", fg=T.ERROR)
        else:
            p = st.primary
            chosen = st.block(want) if want in MT.METHOD_FIELDS else None
            if chosen is not None and not chosen.ok:             # 你選的算法還缺資料：先說它缺什麼
                self.method_now.configure(text=f"你選的 {chosen.key} 還不能算" + ("" if p is None else f"；先用 {p.key} 算"),
                                          fg=T.ERROR)
                extra = [m for m in chosen.missing if not any(m.startswith(MT.FIELDS[f][0]) for f in MT.FIELDS)]
            elif p is None:
                short = min(st.blocks, key=lambda b: len(b.missing))
                self.method_now.configure(text=f"還不能算：最接近的是 {short.key}（還缺 {len(short.missing)} 格）", fg=T.ERROR)
            else:
                how = "自動選" if want == "auto" else "你選的"
                self.method_now.configure(text=f"現在用（{how}）：{p.title.replace('　', ' ')}", fg=self.acc["text"])
            if extra:
                extra = "還缺：" + "、".join(extra)
        if hasattr(self, "need_extra"):
            self.need_extra.configure(text=extra or "")
        self._stack_chip_status()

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

    # ================================================================== 右：表單（etch_form.py 排版）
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
            b = ttk.Button(holder, text="↗", width=3, style=f"{self.key}.Small.TButton",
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

    def apply_method_filter(self):
        """實際樣品換了算法：右邊重排（必填 / 選填），圖上只畫這個算法用到的箭頭（自動 = 全部）。"""
        if not hasattr(self, "fgrid"):
            return
        k = self.vars["primary_method"].get()
        if self.is_stack():
            self._layout_fields()
        only = set(MT.method_arrows(k)) if k in MT.METHOD_FIELDS else None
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
        """marker 上的光阻、marker 高度會不會變：圖跟著變、右邊重排（Δ_m 那一格）。"""
        mr = self.vars["marker_resist"].get()
        self.stack_canvas.set_state(marker_resist=mr)
        self.stack_anim.set_state(marker_resist=mr)
        self.apply_method_filter()
        self.schedule()

    def _kind_changed(self):
        """測試片 ↔ 實際樣品：左邊換成那一種的動畫，右邊重排。"""
        stack = self.is_stack()
        (self.left_test.pack_forget() if stack else self.left_stack.pack_forget())
        (self.left_stack if stack else self.left_test).pack(fill="both", expand=True)
        if stack:
            self.stop()
            self._stack_opts_changed()
        else:
            self.stop_stack()
            self._method_changed()
        self._layout_fields()
        self.schedule()

    def open_methods(self):
        """∑ 每個算法各自的區塊（示意圖 + 完整計算過程）。"""
        inp = self.inputs()
        try:
            res = compute(inp)
        except EtchInputError as e:
            self.app.status(f"還不能算：{e}", "warn")
            res = None
        self._methods = MethodsDialog(self, inp, res)
        return self._methods

    def _method_changed(self):
        """測試片換了量法：右邊重排（必填 / 選填），圖上只畫用到的量。"""
        if not hasattr(self, "fgrid"):
            return
        if not self.is_stack():
            spec = self._layout_fields()
            only = {"mat_before"} | set(spec["req"]) | set(spec["opt"])
            only |= {k for k in spec["other"] if self.vars[k].get().strip()}       # 其他量法有填的也畫出來
            self.canvas.only = only
            self.canvas.redraw()
        self.schedule()

    def _focus(self, key):
        if self.is_stack():
            self._hi_field = key if key in FIELD_ARROW else None
            self._hover_method = None                        # 點了格子：亮這一格（滑鼠剛好停在某張小卡上也一樣）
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
        """下面：結果卡（v0.63：一眼看到蝕刻率、有沒有蝕穿 / 吃穿多少、選擇比）＋「▸ 計算方法與過程」（可以收起來）＋按鈕。"""
        bf = tk.Frame(self, bg=T.CARD, padx=12, pady=8, highlightthickness=1, highlightbackground=T.BORDER)
        bf.pack(side="bottom", fill="x")
        # 先放右邊的按鈕（視窗變窄時最後才被擠到）、再放左邊的結果
        right = tk.Frame(bf, bg=T.CARD)
        right.pack(side="right", fill="y", padx=(8, 0))
        left = tk.Frame(bf, bg=T.CARD)
        left.pack(side="left", fill="both", expand=True)
        self._bot_left = left
        acc = self.acc["text"] if hasattr(self, "acc") else T.TEXT
        from .etch_result_card import ResultCard
        self.card = ResultCard(left, acc)                 # v0.63：一眼看到蝕刻率、有沒有蝕穿、選擇比
        self.card.pack(fill="x")
        self.tiles = self.card.tiles
        self.big = self.tiles["rate"][2]                 # 舊名字（自我測試、導覽用）
        self.small = tk.Label(left, text="", bg=T.CARD, fg=T.TEXT, font=T.font(10), anchor="w", justify="left")
        fit_label(self.small, 4)                          # 有字時才放（_show_small）
        self.checks = tk.Label(left, text="", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")
        self.checks.pack(anchor="w", fill="x", pady=(2, 0))
        fit_label(self.checks, 6)
        # ▸ 計算方法與過程（預設收起來；記住上次開還是關）
        mh = tk.Frame(left, bg=T.CARD)
        mh.pack(fill="x", pady=(4, 0))
        self.proc_btn = ttk.Button(mh, text="▸ 計算方法與過程", style=f"{self.key}.Ghost.TButton",
                                   command=self.toggle_process)
        self.proc_btn.pack(side="left")
        self.methods_btn = ttk.Button(mh, text="∑ 計算過程", style=f"{self.key}.Small.TButton", command=self.open_methods)
        self.methods_btn.pack(side="right")
        self.copy_btn = ttk.Button(mh, text="⧉ 複製結果", style=f"{self.key}.Small.TButton", command=self.copy_result)
        self.copy_btn.pack(side="right", padx=(0, 6))
        from .widgets import row_toggle                      # v0.64：整列都可以點（不只「▸ 計算方法與過程」那幾個字）
        row_toggle(mh, self.toggle_process)
        self.proc = tk.Frame(bf, bg=T.CARD)                 # 打開時放在結果卡右邊（不佔上面填表的高度）
        fit_label(tk.Label(self.proc, text="計算方法與過程（代入你的數字）", bg=T.CARD, fg=T.FAINT, font=T.font(8, "bold"),
                           anchor="w", justify="left"), 2).pack(side="top", fill="x")
        sb = ttk.Scrollbar(self.proc, orient="vertical")
        sb.pack(side="right", fill="y")
        self.explain = tk.Text(self.proc, height=7, width=24, font=(T.MONO_FAMILY, 9), bg=T.TEXT_BG, fg=T.TEXT, bd=0,
                               wrap="word", highlightthickness=1, highlightbackground=T.BORDER, padx=6, pady=4,
                               yscrollcommand=sb.set)
        self.explain.pack(side="left", fill="both", expand=True)
        sb.configure(command=self.explain.yview)
        self.explain.tag_configure("warn", foreground=T.WARNING)
        self.explain.tag_configure("h", font=T.font(9, "bold"), foreground=acc, spacing1=4)
        self.ok_btn = ttk.Button(right, text="寫入紀錄", style=f"{self.key}.Accent.TButton", command=self.save)
        self.ok_btn.pack(fill="x")
        ttk.Button(right, text="取消", style=f"{self.key}.Ghost.TButton", command=self.cancel).pack(fill="x", pady=4)
        self.keep_var = tk.BooleanVar(value=False)
        self.keep_box = ttk.Checkbutton(right, text="寫入後繼續新增", variable=self.keep_var,
                                        style=f"{self.key}.TCheckbutton")
        self.keep_box.pack(anchor="w")
        self.set_process(bool(self.app.state.get("etch_process_open", False)), remember=False)

    def set_process(self, on, remember=True):
        """打開 / 收起「計算方法與過程」。"""
        self._proc_open = bool(on)
        self.proc_btn.configure(text=("▾ " if on else "▸ ") + "計算方法與過程")
        self.proc_btn._tip_label = "▸ 計算方法與過程"
        if on and not self.proc.winfo_manager():
            # 比結果卡先排（before=左邊）：視窗縮到最小時先分到寬度，結果卡的字自己換行，不會擠到只剩一條
            self.proc.pack(side="right", fill="both", expand=True, padx=(12, 0), before=self._bot_left)
        elif not on and self.proc.winfo_manager():
            self.proc.pack_forget()
        if remember:
            self.app.state["etch_process_open"] = self._proc_open
            self.app.save_state_soon()

    def copy_result(self):
        """⧉ 複製結果：蝕刻率、有沒有蝕穿 / 吃穿多少、選擇比 ＋ 計算方法與過程，整段複製（貼進研究日誌或報告）。"""
        if self.result is None:
            self.app.status("還不能算：先把紅色的格子填好再複製", "warn")
            return None
        from ..etching.model import result_text
        name = str(self.vars.get("name").get()).strip() if self.vars.get("name") is not None else ""
        text = result_text(self.result, self.inputs().material or "材料", name)
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
        except tk.TclError:
            return None
        self.app.status("已複製蝕刻結果和計算過程（可以貼進研究日誌或報告）", "ok")
        return text

    def toggle_process(self):
        self.set_process(not getattr(self, "_proc_open", False))
        return self._proc_open

    def _show_card(self, res, inp):
        self.card.show(res, inp.material or "材料")

    def _show_small(self, text, **kw):
        """結果卡下面那一行（還缺什麼、光阻）：沒有字就收起來，不佔高度。"""
        self.small.configure(text=text, **kw)
        if text and not self.small.winfo_manager():
            self.small.pack(anchor="w", fill="x", pady=(4, 0), after=self.card)
        elif not text and self.small.winfo_manager():
            self.small.pack_forget()

    def _blank_card(self, msg):
        self.card.blank()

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
        if kw.get("sample_kind") != "stack" and not kw.get("cross_check"):   # 選填裡其他量法有填 → 自動互相比較
            other = getattr(self, "_spec", {}).get("other", [])
            kw["cross_check"] = any(str(v.get(k, "")).strip() for k in other)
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
            self._show_card(res, inp)
            resist = ""
            if res.r_resist is not None:                 # 結果卡已經有蝕刻率、SiO2、時間：這一行只在有量光阻時出現
                resist = (f"r_光阻 = {'≥ ' if res.resist_through else ''}{res.r_resist:.4g} nm/s"
                          + (f"　{mat} / 光阻 = {res.sel_resist:.3g}" if res.sel_resist else ""))
            self._show_small(resist, fg=T.MUTED, font=T.font(9))
            bad = [txt for ok, txt in res.checks if not ok]              # 只列有問題的（底下不要太高，上面填表才放得下）
            if bad:
                txt = "\n".join("⚠ " + b for b in bad[:3]) + (f"\n…還有 {len(bad) - 3} 項（打開計算方法與過程看）"
                                                               if len(bad) > 3 else "")
            else:
                txt = f"✓ {len(res.checks)} 項檢查都通過（打開計算方法與過程看細節）" if res.checks else ""
            self.checks.configure(text=txt, fg=T.WARNING if (bad or res.warnings) else T.MUTED)
            from ..etching.model import process_lines
            self.explain.delete("1.0", "end")
            for i, (line, tag) in enumerate(process_lines(res, mat)):
                self.explain.insert("end", ("\n" if i else "") + line, tag)
            self.ok_btn.state(["!disabled"])
            self.set_ready(not any(not self.vars[k].get().strip() for k in getattr(self, "_spec", {}).get("req", [])))
        except EtchInputError as e:
            self.result = None
            try:
                vals["steps"] = parse_steps(inp.steps)
                vals["t"] = sum(vals["steps"])
            except EtchInputError:
                vals["t"] = 30.0
            vals["_demo"] = True
            self._blank_card("")
            kind = "stack" if self.is_stack() else "test"
            miss = [k for k in getattr(self, "_spec", {}).get("req", []) if not self.vars[k].get().strip()]
            from ..etching import plans as _PL
            msg = ("還缺：" + "、".join(_PL.symbol(k, kind) for k in miss) + "（右邊紅色的格子）") if miss else str(e)
            self._show_small(msg, fg=T.ERROR, font=T.font(10, "bold"))
            self.checks.configure(text="")
            self.explain.delete("1.0", "end")
            self.explain.insert("end", "依照右邊選的量法填好欄位，這裡會顯示代入數字的算式。")
            self.ok_btn.state(["disabled"])
            self.set_ready(False)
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
        from ..core import hubcard
        self.app.submit(lambda: hubcard.update_etch(path))      # Yeep Hub 卡片：最近一次蝕刻速率（v0.64.0）
        et = self.app.settings.get("etching", {})
        if et.get("xlsx_mirror"):
            try:
                store.append_xlsx(rec, os.path.splitext(str(path))[0] + ".xlsx")
                notes.append("Excel 也已更新")
            except Exception as e:
                notes.append(f"Excel 更新失敗：{e}")
        if et.get("gsheet_enabled"):
            settings = self.app.settings
            off = getattr(self.app, "offline", None)
            from ..core import offline as OF
            if off is not None and OF.forced():                   # v0.63 離線模式：先排隊，關掉離線模式時送
                off.queue_etch("etch_append", rec=dict(rec))
                notes.append("離線模式：Google Sheet 排進待送清單")
            else:
                def work():
                    try:
                        from ..etching import gsync
                        gsync.append(rec, settings)
                        self.app.post(("status", ("Google Sheet 也已寫入", "ok")))
                    except Exception as e:
                        if off is not None and OF.is_network_error(e):
                            err = str(e)
                            self.app.post(("call", lambda: off.queue_etch("etch_append", rec=dict(rec), error=err)))
                            self.app.post(("status", ("沒有網路：Google Sheet 先排進待送清單，連上網路會自動補送（本機 CSV 已存好）",
                                                      "warn")))
                        else:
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
        """↗：從 AFM line profile 檔找台階高度，填進這個欄位。"""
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
        from ..core import hubcard
        self.app.submit(lambda: hubcard.update_etch(path))      # 改的是最後一筆時卡片也要跟著變（v0.64.0）
        et = self.app.settings.get("etching", {})
        if et.get("xlsx_mirror"):
            try:
                store.export_xlsx(store.read_log(path), os.path.splitext(str(path))[0] + ".xlsx")
                notes.append("Excel 也已更新")
            except Exception as e:
                notes.append(f"Excel 更新失敗：{e}")
        if et.get("gsheet_enabled"):
            settings = self.app.settings
            off = getattr(self.app, "offline", None)
            from ..core import offline as OF
            if off is not None and OF.forced():                   # v0.63 離線模式：先排隊
                off.queue_etch("etch_update", rec=dict(new), rid=rid, old=dict(old) if old else None)
                notes.append("離線模式：Google Sheet 排進待送清單")
            else:
                def work():
                    try:
                        from ..etching import gsync
                        gsync.update(rid, new, old, settings)
                        self.app.post(("status", ("Google Sheet 也已修改", "ok")))
                    except Exception as e:
                        if off is not None and OF.is_network_error(e):
                            err = str(e)
                            self.app.post(("call", lambda: off.queue_etch(
                                "etch_update", rec=dict(new), rid=rid, old=dict(old) if old else None, error=err)))
                            self.app.post(("status", ("沒有網路：Google Sheet 的修改先排進待送清單，連上網路會自動補送", "warn")))
                        else:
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
