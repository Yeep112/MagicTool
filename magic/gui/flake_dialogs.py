"""Flake 定位頁的對話框：平台座標表、圖層表、建議路線的預覽、contact 樣板。"""
from __future__ import annotations

import json
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np

from ..layout import electrodes as E, geom, stage
from ..layout.layers import ROLES
from . import filehints as FH
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"


def _num(s, d=None):
    try:
        return float(str(s).replace(",", "").strip())
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------------------
# 平台座標表
# ---------------------------------------------------------------------------
class StageDialog(tk.Toplevel):
    """貼上顯微鏡的平台座標 → 樣品在晶片上的位置（相對左下角，µm，到 1 nm）。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.page = page
        st = page.d["stage"]
        self.title("平台座標 → 樣品位置")
        self.configure(bg=T.CARD)
        self.transient(page.app.root)
        fit_window(self, T.px(760), T.px(620), T.px_min(560), T.px_min(460))
        from .dialog_head import DialogHead
        DialogHead(self, "⊙ 平台座標 → 樣品在晶片上的位置", KEY).pack(fill="x", padx=T.px(10), pady=(T.px(10), 0))
        bottom = tk.Frame(self, bg=T.SUBTLE, padx=12, pady=8)
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="取消", style="Neutral.Ghost.TButton", command=self.destroy).pack(side="right", padx=(6, 0))
        self.ok_btn = ttk.Button(bottom, text="套用到版圖", style=f"{KEY}.Accent.TButton", command=self.apply)
        self.ok_btn.pack(side="right")
        self.result = fit_label(tk.Label(bottom, text="", bg=T.SUBTLE, fg=T.TEXT, font=T.font(10, "bold"), anchor="w",
                                         justify="left"), 12)
        self.result.pack(side="left", fill="x", expand=True)
        sf = ScrollFrame(self, bg=T.CARD)                 # 視窗矮的時候可以捲動
        sf.pack(fill="both", expand=True)
        body = tk.Frame(sf.body, bg=T.CARD, padx=14, pady=10)
        body.pack(fill="both", expand=True)
        fit_label(tk.Label(body, text="從顯微鏡軟體複製座標表貼在這裡（整張表也可以：No.、Objective、X、Y、Lens Z、Stage Z…，"
                                      "會自己找 X、Y 那兩欄），或直接打「名稱 x y」：No1 = 晶片最左下角（當 0, 0），"
                                      "No2 = 樣品", bg=T.CARD, fg=T.MUTED,
                           font=T.font(9), anchor="w", justify="left"), 12).pack(fill="x")
        self.text = tk.Text(body, height=5, font=(T.MONO_FAMILY, 10), bg=T.FIELD, fg=T.TEXT, insertbackground=T.TEXT, relief="flat", bd=0, highlightthickness=1, highlightbackground=T.LINE, padx=6, pady=4, wrap="none")
        self.text.pack(fill="x", pady=(4, 6))
        self.text.insert("1.0", st.get("text") or "晶片左下角\t0\t0\n樣品\t0\t0\n")
        self.text.bind("<<Modified>>", self._modified)
        self.tree = ttk.Treeview(body, columns=("name", "x", "y"), show="headings", height=3, style=f"{KEY}.Treeview")
        for c, t, w in (("name", "名稱", 160), ("x", "x", 120), ("y", "y", 120)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), anchor="w" if c == "name" else "e")
        self.tree.pack(fill="x")
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x", pady=(8, 0))
        tk.Label(g, text="晶片左下角", bg=T.CARD).grid(row=0, column=0, sticky="w")
        tk.Label(g, text="樣品", bg=T.CARD).grid(row=1, column=0, sticky="w")
        self.corner_var, self.sample_var = tk.StringVar(), tk.StringVar()
        self.cb1 = ttk.Combobox(g, textvariable=self.corner_var, state="readonly", width=24)
        self.cb2 = ttk.Combobox(g, textvariable=self.sample_var, state="readonly", width=24)
        self.cb1.grid(row=0, column=1, sticky="w", padx=6, pady=2)
        self.cb2.grid(row=1, column=1, sticky="w", padx=6, pady=2)
        for cb in (self.cb1, self.cb2):
            cb.bind("<<ComboboxSelected>>", lambda e: self.update_result())
        opt = WrapRow(body, bg=T.CARD, padx=6)
        opt.pack(fill="x", pady=(8, 0))
        self.unit_var = tk.StringVar(value=st.get("unit", "µm"))
        opt.add(tk.Label(opt, text="單位", bg=T.CARD))
        cbu = ttk.Combobox(opt, textvariable=self.unit_var, values=list(stage.UNITS), state="readonly", width=5)
        cbu.bind("<<ComboboxSelected>>", lambda e: self.update_result())
        opt.add(cbu)
        self.fx, self.fy, self.sw = (tk.BooleanVar(value=bool(st.get(k))) for k in ("flip_x", "flip_y", "swap"))
        for v, t in ((self.fx, "翻 X"), (self.fy, "翻 Y"), (self.sw, "交換 X / Y")):
            opt.add(ttk.Checkbutton(opt, text=t, variable=v, style=f"{KEY}.TCheckbutton", command=self.update_result))
        fit_label(tk.Label(body, text="平台的方向如果和設計圖相反（例如往右走 x 變小），勾「翻 X」；位置 = 樣品 − 左下角。",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left"), 12).pack(fill="x", pady=(6, 0))
        tc = WrapRow(body, bg=T.CARD, padx=6)              # v0.59：算完直接選範本中心（不用切回第 1 步）
        tc.pack(fill="x", pady=(8, 0))
        self.tc_btn = tc.add(ttk.Button(tc, text="◎ 在範本上點中心…", style=f"{KEY}.Ghost.TButton", command=self.apply_and_pick))
        fit_label(tk.Label(body, text="◎ = 先套用樣品位置，再到畫布上框住中間的 marker 陣列當範本中心（那裡會對到樣品）",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 12).pack(fill="x")
        self.rows = []
        self.pos = None
        self.formula = ""
        self.parse()

    def _modified(self, e=None):
        self.text.edit_modified(False)
        self.after_idle(self.parse)

    def parse(self):
        txt = self.text.get("1.0", "end")
        self.rows = stage.parse_table(txt)
        u = stage.detect_unit(txt)                        # v0.57：表裡寫了 µm / mm → 單位跟著換
        if u and u in stage.UNITS and self.unit_var.get() != u:
            self.unit_var.set(u)
        self.tree.delete(*self.tree.get_children())
        for nm, x, y in self.rows:
            self.tree.insert("", "end", values=(nm, f"{x:.3f}", f"{y:.3f}"))
        names = [f"{i + 1}. {r[0]}" for i, r in enumerate(self.rows)]
        self.cb1.configure(values=names)
        self.cb2.configure(values=names)
        if self.rows:
            ci, si = stage.guess_roles(self.rows)
            if self.corner_var.get() not in names:
                self.corner_var.set(names[ci])
            if self.sample_var.get() not in names:
                self.sample_var.set(names[si])
        self.update_result()

    def _idx(self, var):
        v = var.get()
        try:
            return int(v.split(".")[0]) - 1
        except (ValueError, IndexError):
            return None

    def update_result(self):
        ci, si = self._idx(self.corner_var), self._idx(self.sample_var)
        if ci is None or si is None or ci >= len(self.rows) or si >= len(self.rows):
            self.pos = None
            self.result.configure(text="貼上至少兩列座標（左下角、樣品）")
            return
        c, s = self.rows[ci][1:], self.rows[si][1:]
        self.pos = stage.relative(c, s, self.unit_var.get(), self.fx.get(), self.fy.get(), self.sw.get())
        w, h = self.page.d["wafer"]["w"], self.page.d["wafer"]["h"]
        warn = "" if 0 <= self.pos[0] <= w and 0 <= self.pos[1] <= h else "　⚠ 在晶片外面：方向或單位可能不對"
        args = (self.unit_var.get(), self.fx.get(), self.fy.get(), self.sw.get())
        self.formula = stage.explain(c, s, *args)         # v0.57：算式給使用者對（樣品 − 左下角）
        tpl = getattr(self.page, "tpl", None)
        tc = ""
        if tpl is not None:
            from ..layout import project as P_
            cc = P_.template_center(self.page.d, tpl)
            tc = f"\n範本中心（{float(cc[0]):,.3f}, {float(cc[1]):,.3f}）會移到這一點：樣品在 marker 版圖正中間"
        self.result.configure(text=f"樣品位置：x = {self.pos[0]:,.3f} µm、y = {self.pos[1]:,.3f} µm{warn}\n"
                                   f"{self.formula}{tc}")

    def apply(self):
        if self.pos is None:
            return
        st = self.page.d["stage"]
        ci, si = self._idx(self.corner_var), self._idx(self.sample_var)
        st.update(text=self.text.get("1.0", "end").strip(), unit=self.unit_var.get(), flip_x=self.fx.get(),
                  flip_y=self.fy.get(), swap=self.sw.get(), corner=list(self.rows[ci][1:]), sample=list(self.rows[si][1:]))
        self.page.set_sample_pos(*self.pos)
        self.destroy()

    def apply_and_pick(self):
        """v0.59：套用樣品位置（算得出來的話）→ 關掉視窗 → 在範本上框 / 點範本中心。"""
        page = self.page
        if self.pos is not None:
            self.apply()
        else:
            self.destroy()
        page.start_mode("pick_tc")
        return page.mode == "pick_tc"


# ---------------------------------------------------------------------------
# 圖層表
# ---------------------------------------------------------------------------
class LayerDialog(tk.Toplevel):
    def __init__(self, page):
        super().__init__(page.app.root)
        self.page = page
        self.title("圖層表")
        self.configure(bg=T.CARD)
        self.transient(page.app.root)
        fit_window(self, T.px(640), T.px(520), T.px_min(500), T.px_min(400))
        from .dialog_head import DialogHead
        DialogHead(self, "▤ 圖層表（GDS 編號 / 名稱）", KEY).pack(fill="x", padx=T.px(10), pady=(T.px(10), 0))
        bottom = tk.Frame(self, bg=T.SUBTLE, padx=12, pady=8)
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="完成", style=f"{KEY}.Accent.TButton", command=self.done).pack(side="right")
        body = tk.Frame(self, bg=T.CARD, padx=12, pady=10)
        body.pack(fill="both", expand=True)
        fit_label(tk.Label(body, text="新材料會自動用下一個空的編號、以材料命名，這裡可以改。電極的 10 / 11 / 12 是不同金屬（分開鍍）。"
                                "不透明度、花紋 = 畫布上電極、文字、區塊的填色（只影響顯示，匯出還是全填的多邊形）。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 12).pack(fill="x")
        br = WrapRow(body, bg=T.CARD, padx=4)
        br.pack(side="bottom", fill="x", pady=(6, 0))
        br.add(ttk.Button(br, text="儲存這一層", style=f"{KEY}.Ghost.TButton", command=self.save_row))
        br.add(ttk.Button(br, text="↑", style=f"{KEY}.Small.TButton", width=3, command=lambda: self.move_row(-1)))
        br.add(ttk.Button(br, text="↓", style=f"{KEY}.Small.TButton", width=3, command=lambda: self.move_row(1)))
        # v0.41：KLayout 的圖層樣式檔
        from . import filehints as FH
        b_in = ttk.Button(br, text="⇱ 匯入 .lyp", style=f"{KEY}.Ghost.TButton", command=self.import_lyp)
        FH.attach(b_in, "lyp")
        br.add(b_in)
        br.add(ttk.Button(br, text="⇩ 匯出 .lyp", style=f"{KEY}.Ghost.TButton", command=self.export_lyp))
        self.preset_btn = br.add(ttk.Button(br, text="◫ 樣式預設 ▾", style=f"{KEY}.Ghost.TButton",
                                            command=self.preset_popup))
        br.add(ttk.Button(br, text="刪除", style=f"{KEY}.Danger.TButton", command=self.delete_row))
        ed = WrapRow(body, bg=T.CARD, padx=4)
        ed.pack(side="bottom", fill="x")
        self.v_ly, self.v_dt, self.v_nm = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.v_role = tk.StringVar(value=ROLES["flake"])
        ed.add(tk.Label(ed, text="layer", bg=T.CARD))
        ed.add(ttk.Entry(ed, textvariable=self.v_ly, width=5))
        ed.add(tk.Label(ed, text="datatype", bg=T.CARD))
        ed.add(ttk.Entry(ed, textvariable=self.v_dt, width=5))
        ed.add(tk.Label(ed, text="名稱", bg=T.CARD))
        ed.add(ttk.Entry(ed, textvariable=self.v_nm, width=12))
        ed.add(ttk.Combobox(ed, textvariable=self.v_role, values=list(ROLES.values()), state="readonly", width=10))
        # v0.38：每一層的填色花紋、透明度（畫布上疊在 flake 上面還看得到 flake）
        from . import flake_style as FST
        self.v_alpha = tk.StringVar(value=f"{FST.DEFAULT_ALPHA * 100:g}")
        self.v_pat = tk.StringVar(value=FST.pattern_label("solid"))
        ed.add(tk.Label(ed, text="不透明度 %", bg=T.CARD))
        ed.add(ttk.Entry(ed, textvariable=self.v_alpha, width=5))
        ed.add(tk.Label(ed, text="花紋", bg=T.CARD))
        ed.add(ttk.Combobox(ed, textvariable=self.v_pat, values=list(FST.PATTERNS.values()), state="readonly", width=8))
        # v0.41：顏色、外框線寬 / 線型、群組
        self.v_color = tk.StringVar(value="")
        self.color_btn = tk.Label(ed, text="　　", bg=T.CARD, relief="flat", bd=0, highlightthickness=1, highlightbackground=T.LINE, cursor="hand2")
        self.color_btn.bind("<Button-1>", lambda e: self.pick_color())
        ed.add(tk.Label(ed, text="顏色", bg=T.CARD))
        ed.add(self.color_btn)
        self.v_width = tk.StringVar(value="1")
        self.v_line = tk.StringVar(value=FST.line_label("solid"))
        self.v_group = tk.StringVar(value="")
        ed.add(tk.Label(ed, text="線寬", bg=T.CARD))
        ed.add(ttk.Combobox(ed, textvariable=self.v_width, values=["1", "2", "3", "4"], state="readonly", width=3))
        ed.add(tk.Label(ed, text="線型", bg=T.CARD))
        ed.add(ttk.Combobox(ed, textvariable=self.v_line, values=list(FST.LINES.values()), state="readonly", width=5))
        ed.add(tk.Label(ed, text="群組", bg=T.CARD))
        ed.add(ttk.Entry(ed, textvariable=self.v_group, width=8))
        # v0.43：匯出時換成別的編號（圖層對應）、剖面 / 3D 用的厚度
        self.v_map, self.v_thick = tk.StringVar(), tk.StringVar()
        ed.add(tk.Label(ed, text="匯出成", bg=T.CARD))
        em = ttk.Entry(ed, textvariable=self.v_map, width=6)
        em._tip_text = "匯出 GDS / DXF 時換成這個編號（例如 5/0；空白 = 不換）"
        ed.add(em)
        ed.add(tk.Label(ed, text="厚度 nm", bg=T.CARD))
        ed.add(ttk.Entry(ed, textvariable=self.v_thick, width=5))
        for w, *_ in ed._items:                              # v0.120：名稱和它的格子一起換行（以前「花紋」在行尾、格子在下一行）
            if w.winfo_class() == "Label" and w is not self.color_btn:
                w._wrap_head = True
        self.tree = ttk.Treeview(body, columns=("ly", "name", "role", "style", "group"), show="headings", height=4,
                                 style=f"{KEY}.Treeview")
        for c, t, w in (("ly", "編號", 64), ("name", "名稱", 110), ("role", "用途", 84), ("style", "填色", 100),
                        ("group", "群組", 70)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), anchor="w")
        self.tree.pack(fill="both", expand=True, pady=6)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._pick())
        self.fill()

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        from . import flake_style as FST
        for e in self.page.layers.entries:
            al, pat = FST.style_of(e)
            self.tree.insert("", "end", iid=f"{e['layer']}/{e['datatype']}",
                             values=(f"{e['layer']}/{e['datatype']}", e.get("name", ""), ROLES.get(e.get("role"), ""),
                                     f"{FST.pattern_label(pat)} {al * 100:.0f}%", e.get("group", "")),
                             tags=(f"c{e['layer']}_{e['datatype']}",))
            self.tree.tag_configure(f"c{e['layer']}_{e['datatype']}", foreground=e.get("color", T.TEXT))

    def _pick(self):
        sel = self.tree.selection()
        if not sel:
            return
        ly, dt = (int(v) for v in sel[0].split("/"))
        e = self.page.layers.find(ly, dt)
        self.v_ly.set(str(ly))
        self.v_dt.set(str(dt))
        self.v_nm.set(e.get("name", ""))
        self.v_role.set(ROLES.get(e.get("role"), ROLES["flake"]))
        from . import flake_style as FST
        al, pat = FST.style_of(e)
        self.v_alpha.set(f"{al * 100:g}")
        self.v_pat.set(FST.pattern_label(pat))
        lw, _d = FST.line_of(e)
        self.v_width.set(str(lw))
        self.v_line.set(FST.line_label(e.get("line")))
        self.v_group.set(e.get("group", ""))
        self._set_color(e.get("color", ""), custom=False)
        self.v_map.set((self.page.st.get("layer_map") or {}).get(f"{ly}/{dt}", ""))
        self.v_thick.set(f"{float(e['thick']):g}" if e.get("thick") is not None else "")

    def _set_color(self, col, custom=True):
        self.v_color.set(col or "")
        self._color_custom = custom
        try:
            self.color_btn.configure(bg=col or T.CARD)
        except tk.TclError:
            self.color_btn.configure(bg=T.CARD)

    def pick_color(self):
        from tkinter import colorchooser
        c = colorchooser.askcolor(color=self.v_color.get() or "#888888", parent=self, title="圖層顏色")
        if c and c[1]:
            self._set_color(str(c[1]).lower(), custom=True)

    def move_row(self, d):
        sel = self.tree.selection()
        if not sel:
            return
        from . import flake_layer_panel as FLP
        FLP.move(self.page, sel[0], d)
        self.fill()
        if self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
            self.tree.see(sel[0])

    def preset_popup(self):
        from . import flake_layer_panel as FLP
        m = FLP.preset_menu(self.page, self)
        b = self.preset_btn
        try:
            m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())
        finally:
            m.grab_release()
            self.after(200, self.fill)

    def import_lyp(self):
        from . import filehints as FH
        from . import flake_layer_panel as FLP
        path = FH.ask_open("lyp", self, "匯入圖層樣式（KLayout .lyp）")
        if not path:
            return
        try:
            n_new, n_upd = FLP.import_lyp(self.page, path)
        except (ValueError, OSError) as ex:
            self.page.app.status(f"{ex}　{FH.explain('lyp')}", "error")
            return
        self.fill()
        self.page.app.status(f"匯入 .lyp：更新 {n_upd} 層、新增 {n_new} 層（顏色、花紋、線型、群組、順序）", "ok")

    def export_lyp(self):
        from . import filehints as FH
        from . import flake_layer_panel as FLP
        path = FH.ask_save("lyp", self, "匯出圖層樣式（KLayout .lyp）", defaultextension=".lyp",
                           initialfile="layers.lyp")
        if not path:
            return
        try:
            FLP.export_lyp(self.page, path)
        except OSError as ex:
            self.page.app.status(f"存不了 .lyp：{ex}", "error")
            return
        self.page.app.status(f"已匯出 {path}（KLayout：File → Load Layer Properties）", "ok")

    def save_row(self):
        ly, dt = _num(self.v_ly.get()), _num(self.v_dt.get(), 0)
        if ly is None:
            return
        role = next((k for k, v in ROLES.items() if v == self.v_role.get()), "flake")
        sel = self.tree.selection()
        if sel:
            oly, odt = (int(v) for v in sel[0].split("/"))
            if (oly, odt) != (int(ly), int(dt)):
                self.page.renumber_layer(oly, odt, int(ly), int(dt))
                self.page.layers.remove(oly, odt)
        from . import flake_style as FST
        al = _num(self.v_alpha.get())
        al = FST.DEFAULT_ALPHA if al is None else max(0.0, min(100.0, al)) / 100.0
        kw = dict(name=self.v_nm.get().strip(), role=role, alpha=round(al, 3), pattern=FST.pattern_key(self.v_pat.get()),
                  width=int(_num(self.v_width.get(), 1) or 1), line=FST.line_key(self.v_line.get()))
        if getattr(self, "_color_custom", False) and self.v_color.get():
            kw.update(color=self.v_color.get(), color_custom=True)
        self.page.layers.set(int(ly), int(dt), **kw)
        self.page.layers.set_group(int(ly), int(dt), self.v_group.get())
        mp = self.page.st.setdefault("layer_map", {})          # v0.43：圖層對應
        key, tgt = f"{int(ly)}/{int(dt)}", self.v_map.get().strip().replace(" ", "")
        if re.fullmatch(r"\d+/\d+", tgt) and tgt != key:
            mp[key] = tgt
        else:
            mp.pop(key, None)
        e_ = self.page.layers.find(int(ly), int(dt))
        th = _num(self.v_thick.get())
        if e_ is not None:
            if th is not None and th >= 0:
                e_["thick"] = th
            else:
                e_.pop("thick", None)
        self.page.layers_changed()
        self.fill()

    def delete_row(self):
        sel = self.tree.selection()
        if not sel:
            return
        ly, dt = (int(v) for v in sel[0].split("/"))
        self.page.layers.remove(ly, dt)
        self.page.layers_changed()
        self.fill()

    def done(self):
        self.page.layers_changed()
        self.destroy()


# ---------------------------------------------------------------------------
# 建議路線的預覽
# ---------------------------------------------------------------------------
class RoutePreview(tk.Toplevel):
    """顯示：外面的 flake（紅色）、安全距離（紅色虛線）、建議的引線（藍色）、U 形、哪一條離哪個 flake 多近。"""

    def __init__(self, page, res, ctx):
        super().__init__(page.app.root)
        self.page = page
        self.res = res
        self.ctx = ctx
        self.title("建議路線 — 要套用嗎？")
        self.configure(bg=T.CARD)
        self.transient(page.app.root)
        fit_window(self, T.px(1180), T.px(760), T.px_min(820), T.px_min(560))
        n_ok, n_bad = len(res["routes"]), len(res["failed"])
        from .dialog_head import DialogHead
        DialogHead(self, f"✧ 建議路線：{n_ok} 條" + (f"，{n_bad} 條找不到" if n_bad else ""), KEY).pack(fill="x", padx=T.px(10), pady=(T.px(10), 0))
        bottom = tk.Frame(self, bg=T.SUBTLE, padx=12, pady=8)
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="取消", style="Neutral.Ghost.TButton", command=self.destroy).pack(side="right", padx=(6, 0))
        self.apply_btn = ttk.Button(bottom, text="✓ 套用（之後還可以編輯）", style=f"{KEY}.Accent.TButton", command=self.apply)
        self.apply_btn.pack(side="right")
        self.msg = fit_label(tk.Label(bottom, text="", bg=T.SUBTLE, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"),
                             12)
        self.msg.pack(side="left", fill="x", expand=True)
        if not n_ok:
            self.apply_btn.state(["disabled"])
        pw = tk.PanedWindow(self, orient="horizontal", bg=T.BORDER, sashwidth=4, bd=0)
        pw.pack(fill="both", expand=True)
        left = tk.Frame(pw, bg=T.CARD)
        right = tk.Frame(pw, bg=T.CARD, padx=10, pady=8)
        pw.add(left, stretch="always", minsize=T.px(420))
        pw.add(right, minsize=T.px(300), width=T.px(380))
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        self.fig = Figure(figsize=(6, 5), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, left)
        from .zoom import install_mpl_zoom
        install_mpl_zoom(self.canvas)
        vb = WrapRow(left, bg=T.CARD, padx=4)
        vb.pack(side="bottom", fill="x")                         # 先排下面這一排：視窗矮的時候縮的是圖，按鈕不會被擠掉
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.view_var = tk.StringVar(value="全部")
        for t in ("全部", "flake 附近"):
            vb.add(ttk.Radiobutton(vb, text=t, value=t, variable=self.view_var, style=f"{KEY}.TRadiobutton",
                                   command=self.draw))
        # 右邊：每條的資訊 + 參數（下面的先放，表格拿剩下的高度）
        tk.Label(right, text="每一條引線", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w").pack(fill="x")
        fit_label(tk.Label(right, text="紅色 = 外面的 flake；紅色虛線 = 安全距離（引線不會進去）；藍色 = 建議的引線；"
                                      "粉紅 = 範本的外圍引線。",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left"), 12).pack(
            side="bottom", fill="x", pady=(8, 0))
        ttk.Button(right, text="↻ 重新計算", style=f"{KEY}.Ghost.TButton", command=self.recompute).pack(side="bottom", anchor="w")
        p = res.get("params", {})
        g = tk.Frame(right, bg=T.CARD)
        g.pack(side="bottom", fill="x", pady=4)
        tk.Label(right, text="參數（改了按「重新計算」）", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w").pack(
            side="bottom", fill="x")
        self.vars = {}
        for i, (k, t) in enumerate((("gap", "引線間距 µm"), ("flake_margin", "離外面 flake µm"),
                                    ("max_turn", "每次轉彎最多 °"), ("straight", "轉彎之間直走 µm"))):
            tk.Label(g, text=t, bg=T.CARD, fg=T.TEXT, font=T.font(9)).grid(row=i, column=0, sticky="w", pady=1)
            v = tk.StringVar(value=f"{p.get(k, 0):g}")
            ttk.Entry(g, textvariable=v, width=7).grid(row=i, column=1, sticky="w", padx=6, pady=1)
            self.vars[k] = v
        self.tree = ttk.Treeview(right, columns=("n", "tip", "len", "turn", "clear", "soft"), show="headings", height=6,
                                 style=f"{KEY}.Treeview")
        for c, t, w in (("n", "#", 36), ("tip", "接到", 60), ("len", "長度 µm", 70), ("turn", "最大轉角", 70),
                        ("clear", "離必須避開的", 90), ("soft", "盡量避開的（橘）", 120)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), anchor="center")
        self.tree.pack(fill="both", expand=True, pady=(4, 8))
        self.fill()
        self.after(60, self.draw)

    def soft_report(self):
        """v0.27：每條路線和盡量避開（橘）的東西：壓過哪幾個、沒壓過的話最近多遠。"""
        from ..layout import obstacles as OB
        soft = self.ctx.get("soft_others") or []
        rep = {key: OB.route_vs(r.get("poly"), soft) for key, r in self.res["routes"].items()}
        self.soft_hits = sorted({j for v in rep.values() for j in v["hits"]})
        return rep

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        res = self.res
        names = self.ctx.get("names", {})
        self.rep = self.soft_report()
        n_soft = len(self.ctx.get("soft_others") or [])
        k = 0
        for key in self.ctx["order"]:
            k += 1
            r = res["routes"].get(key)
            nm = names.get(key, str(k))
            if r is None:
                self.tree.insert("", "end", values=(nm, "—", "—", "—", "找不到路線", "—"))
                continue
            turn = max(r["turns"] or [0])
            d, j = r.get("clear", (float("inf"), None))
            ctext = "—" if j is None else f"{d:.1f} µm（#{j + 1}）"
            sr = self.rep.get(key) or {"hits": [], "near": None}
            if not n_soft:
                stext = "—"
            elif sr["hits"]:
                stext = "壓過 " + "、".join(f"橘{h + 1}" for h in sr["hits"])
            elif sr["near"] is not None:
                stext = f"繞開（最近 {sr['near'][0]:.1f} µm）"
            else:
                stext = "繞開"
            self.tree.insert("", "end", values=(nm, r["tip"], f"{r['length']:.0f}", f"{turn:.0f}°", ctext, stext),
                             tags=("hit",) if sr["hits"] else ())
        self.tree.tag_configure("hit", foreground="#b45309")
        msg = []
        if res["failed"]:
            msg.append(f"{len(res['failed'])} 條找不到路線：可以把間距或離 flake 的距離調小、或之後自己畫。")
        n_other = len(self.ctx.get("others", []))
        msg.append(f"必須避開 {n_other} 個（紅，每個外擴 {res['params']['flake_margin']:g} µm）。")
        if n_soft:
            n_hit = sum(1 for v in self.rep.values() if v["hits"])
            msg.append(f"盡量避開 {n_soft} 個（橘）：" + (f"{n_hit} 條不得不壓過去（橘色粗框）。" if n_hit else "全部繞開了。"))
        n_ign = len(self.ctx.get("ignored") or [])
        if n_ign:
            msg.append(f"不用避開 {n_ign} 個（灰，路線不管）。")
        n_d = len(self.ctx.get("dirt_must") or []) + len(self.ctx.get("dirt_soft") or [])
        if n_d:
            msg.append(f"髒東西 {n_d} 個（黃）。")
        n_mk = sum(1 for r in res["routes"].values() if r.get("markers"))       # v0.48
        if n_mk:
            msg.append(f"{n_mk} 條不得不壓到 marker（最後手段；每個 marker 只有一根）。")
        self.msg.configure(text="　".join(msg))

    def draw(self):
        from matplotlib.patches import Polygon
        fig = self.fig
        fig.clear()
        ax = fig.add_subplot(111)
        ctx, res = self.ctx, self.res
        for poly in ctx.get("template", []):
            ax.add_patch(Polygon(poly, closed=True, fc="#f3c6d6", ec="none", alpha=0.9, zorder=1))
        for poly in ctx.get("stack", []):
            ax.add_patch(Polygon(poly, closed=True, fc="#c4b5fd", ec="none", alpha=0.5, zorder=2))
        if ctx.get("target") is not None:
            ax.add_patch(Polygon(ctx["target"], closed=True, fc="#1D9E75", ec="#064e3b", lw=0.8, zorder=3))
        for j, poly in enumerate(ctx.get("others", [])):
            ax.add_patch(Polygon(poly, closed=True, fc="#f87171", ec="#b91c1c", lw=1, zorder=3))
            c = geom.centroid(poly)
            ax.text(c[0], c[1], f"#{j + 1}", color="#7f1d1d", fontsize=8, ha="center", va="center", zorder=6,
                    fontweight="bold")
        for poly in res.get("keepout", []):
            if poly is not None and len(poly) >= 3:
                ax.add_patch(Polygon(poly, closed=True, fill=False, ec="#dc2626", ls="--", lw=1, zorder=4))
        # v0.27：盡量避開（橘）：畫出範圍；被壓過的用粗框；不用避開的淡灰（路線不管它）
        hits = set(getattr(self, "soft_hits", []) or [])
        for j, poly in enumerate(ctx.get("soft_others") or []):
            hit = j in hits
            ax.add_patch(Polygon(poly, closed=True, fc="#fdba74", ec="#c2410c" if hit else "#f59e0b",
                                 ls="-" if hit else "--", lw=2.2 if hit else 1, alpha=0.75, zorder=3))
            c = geom.centroid(poly)
            ax.text(c[0], c[1], f"橘{j + 1}" + ("（壓過）" if hit else ""), color="#7c2d12", fontsize=7,
                    ha="center", va="center", zorder=6)
        for poly in (ctx.get("dirt_must") or []) + (ctx.get("dirt_soft") or []):     # v0.48：髒東西
            ax.add_patch(Polygon(poly, closed=True, fc="#fde68a", ec="#a16207", lw=0.8, zorder=4))
        for poly in ctx.get("ignored") or []:
            ax.add_patch(Polygon(poly, closed=True, fc="#e5e7eb", ec="#9ca3af", ls=":", lw=0.8, alpha=0.6, zorder=2))
        for key, r in res["routes"].items():
            ax.add_patch(Polygon(r["poly"], closed=True, fc="#3b82f6", ec="#1e3a8a", lw=0.5, alpha=0.9, zorder=5))
        for poly in ctx.get("contacts", []):
            ax.add_patch(Polygon(poly, closed=True, fc="#facc15", ec="#854d0e", lw=0.4, zorder=6))
        names = ctx.get("names", {})
        for key in res["failed"]:
            seg = ctx["segs"].get(key)
            if seg is not None:
                ax.plot([seg[1][0]], [seg[1][1]], "x", color="#dc2626", ms=10, mew=2, zorder=7)
        for key, r in res["routes"].items():
            q = r["pts"][min(2, len(r["pts"]) - 1)]
            ax.text(q[0], q[1], names.get(key, ""), fontsize=7, color="#1e3a8a", zorder=7)
        boxes = [geom.bbox(r["poly"]) for r in res["routes"].values()]
        if self.view_var.get() == "flake 附近" and ctx.get("target") is not None:
            b = geom.bbox(ctx["target"])
            m = max(b[2] - b[0], b[3] - b[1]) * 3 + 30
            ax.set_xlim(b[0] - m, b[2] + m)
            ax.set_ylim(b[1] - m, b[3] + m)
        else:
            bb = geom.bbox_union(boxes + [geom.bbox(p) for p in ctx.get("others", [])] +
                                 [geom.bbox(p) for p in ctx.get("soft_others") or []] +
                                 ([geom.bbox(ctx["target"])] if ctx.get("target") is not None else []))
            if bb:
                m = 0.06 * max(bb[2] - bb[0], bb[3] - bb[1]) + 5
                ax.set_xlim(bb[0] - m, bb[2] + m)
                ax.set_ylim(bb[1] - m, bb[3] + m)
        ax.set_aspect("equal")
        ax.set_xlabel("x (µm)")
        ax.set_ylabel("y (µm)")
        ax.tick_params(labelsize=8)
        fig.tight_layout()
        self.canvas.draw_idle()

    def params(self):
        out = {}
        for k, v in self.vars.items():
            x = _num(v.get())
            if x is not None and x >= 0:
                out[k] = x
        return out

    def recompute(self):
        self.page.route_params.update(self.params())
        self.destroy()
        self.page.suggest_routes()

    def apply(self):
        self.page.apply_routes(self.res)
        self.destroy()


# ---------------------------------------------------------------------------
# contact 樣板
# ---------------------------------------------------------------------------
class TemplateDialog(tk.Toplevel):
    """Hall bar / 四點 / 兩點（參數化）與自訂樣板（存下來的陣列組合；可以匯出、匯入 JSON）。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.page = page
        self.title("contact 樣板")
        self.configure(bg=T.CARD)
        self.transient(page.app.root)
        fit_window(self, T.px(560), T.px(560), T.px_min(460), T.px_min(440))
        from .dialog_head import DialogHead
        DialogHead(self, "▦ contact 樣板", KEY).pack(fill="x", padx=T.px(10), pady=(T.px(10), 0))
        bottom = tk.Frame(self, bg=T.SUBTLE, padx=12, pady=8)
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="關閉", style="Neutral.Ghost.TButton", command=self.destroy).pack(side="right")
        ttk.Button(bottom, text="放到 flake 上", style=f"{KEY}.Accent.TButton", command=self.place).pack(side="right", padx=6)
        body = tk.Frame(self, bg=T.CARD, padx=12, pady=10)
        body.pack(fill="both", expand=True)
        self.kind = tk.StringVar(value="hall")
        kinds = [("hall", "Hall bar"), ("four", "四點"), ("two", "兩點"), ("custom", "自訂")]
        r = WrapRow(body, bg=T.CARD, padx=6)
        r.pack(fill="x")
        for k, t in kinds:
            r.add(ttk.Radiobutton(r, text=t, value=k, variable=self.kind, style=f"{KEY}.TRadiobutton", command=self.show))
        self.pf = tk.Frame(body, bg=T.CARD)
        self.pf.pack(fill="both", expand=True, pady=8)
        self.vars = {}
        self.show()

    def show(self):
        for w in self.pf.winfo_children():
            w.destroy()
        k = self.kind.get()
        self.vars = {}
        if k == "custom":
            tk.Label(self.pf, text="存下來的樣板（目前選的 contact 陣列可以存成樣板）：", bg=T.CARD, fg=T.MUTED,
                     font=T.font(9), anchor="w").pack(fill="x")
            self.lb = tk.Listbox(self.pf, height=7, relief="flat", bd=0, highlightthickness=1, highlightbackground=T.LINE, font=T.font(10))
            self.lb.pack(fill="both", expand=True, pady=4)
            for t in self.page.custom_templates():
                self.lb.insert("end", t.get("name", "樣板"))
            r = WrapRow(self.pf, bg=T.CARD, padx=4)
            r.pack(fill="x")
            r.add(ttk.Button(r, text="＋ 把選的陣列存成樣板", style=f"{KEY}.Ghost.TButton", command=self.save_custom))
            r.add(ttk.Button(r, text="匯出…", style=f"{KEY}.Small.TButton", command=self.export_custom))
            r.add(FH.attach(ttk.Button(r, text="匯入…", style=f"{KEY}.Small.TButton", command=self.import_custom),
                            "contact_template"))
            r.add(ttk.Button(r, text="刪除", style=f"{KEY}.Danger.TButton", command=self.delete_custom))
            return
        fields = {
            "hall": [("probes", "每邊探針數", 2), ("w", "探針寬 µm", 1.0), ("s", "探針間距 µm", 3.0),
                     ("channel", "通道長 µm", 8.0), ("width", "通道寬 µm", 3.0), ("L", "長度 µm", 5.0)],
            "four": [("w", "寬 µm", 1.0), ("s", "間距 µm", 2.0), ("L", "長度 µm", 6.0)],
            "two": [("w", "寬 µm", 2.0), ("gap", "間距 µm", 3.0), ("L", "長度 µm", 6.0)],
        }[k]
        g = tk.Frame(self.pf, bg=T.CARD)
        g.pack(fill="x")
        for i, (key, t, dv) in enumerate(fields):
            tk.Label(g, text=t, bg=T.CARD).grid(row=i, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=f"{dv:g}")
            ttk.Entry(g, textvariable=v, width=8).grid(row=i, column=1, sticky="w", padx=8)
            self.vars[key] = v
        tk.Label(self.pf, text="放好以後每一組都還是一般的 contact 陣列：可以再調寬度、長度、角度、位置。",
                 bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left").pack(fill="x", pady=(8, 0))

    def place(self):
        k = self.kind.get()
        if k == "custom":
            sel = self.lb.curselection() if hasattr(self, "lb") else ()
            if not sel:
                return
            t = self.page.custom_templates()[sel[0]]
            self.destroy()
            self.page.place_template(None, t, ask=True)
            return
        p = {key: _num(v.get(), 0) for key, v in self.vars.items()}
        if "probes" in p:
            p["probes"] = int(p["probes"])
        self.destroy()
        self.page.place_template(k, None, ask=True, **p)          # 工具列「新增到」沒選 → 放好再問要哪一層

    def save_custom(self):
        from tkinter import simpledialog
        arrs = self.page.selected_arrays()
        if not arrs:
            messagebox.showinfo("存成樣板", "先在畫布上選一個（或用 Shift 多選幾個）contact 陣列", parent=self)
            return
        name = simpledialog.askstring("存成樣板", "樣板名稱：", parent=self)
        if not name:
            return
        lst = self.page.custom_templates()
        lst.append(E.to_template(arrs, name.strip()))
        self.page.save_custom_templates(lst)
        self.show()

    def export_custom(self):
        sel = self.lb.curselection()
        lst = self.page.custom_templates()
        if not sel:
            return
        t = lst[sel[0]]
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".json", initialfile=f"{t['name']}.json",
                                         filetypes=[("JSON", "*.json")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(t, f, ensure_ascii=False, indent=1)

    def import_custom(self):
        p = FH.ask_open("contact_template", self, "匯入 contact 樣板", multiple=False)
        if not p:
            return
        try:
            with open(p, encoding="utf-8") as f:
                t = json.load(f)
            if not isinstance(t, dict) or "arrays" not in t:
                raise ValueError("不是 contact 樣板檔")
        except Exception as e:
            messagebox.showerror("匯入", f"讀不了：{e}\n\n{FH.explain('contact_template')}", parent=self)
            return
        lst = self.page.custom_templates()
        lst.append(t)
        self.page.save_custom_templates(lst)
        self.show()

    def delete_custom(self):
        sel = self.lb.curselection()
        if not sel:
            return
        lst = self.page.custom_templates()
        del lst[sel[0]]
        self.page.save_custom_templates(lst)
        self.show()


class AskText(tk.Toplevel):
    """小對話框：問一個數字 / 文字（不用 simpledialog，避免 macOS 上跑到主視窗後面）。"""

    def __init__(self, parent, title, label, value="", on_ok=None):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=T.CARD, padx=14, pady=12)
        self.transient(parent)
        self.on_ok = on_ok
        tk.Label(self, text=label, bg=T.CARD, fg=T.TEXT, anchor="w", justify="left").pack(fill="x")
        self.var = tk.StringVar(value=str(value))
        e = ttk.Entry(self, textvariable=self.var, width=24)
        e.pack(fill="x", pady=6)
        e.focus_set()
        e.select_range(0, "end")
        r = tk.Frame(self, bg=T.CARD)
        r.pack(fill="x")
        ttk.Button(r, text="確定", style=f"{KEY}.Accent.TButton", command=self.ok).pack(side="right")
        ttk.Button(r, text="取消", style="Neutral.Ghost.TButton", command=self.destroy).pack(side="right", padx=6)
        self.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.destroy())

    def ok(self):
        v = self.var.get()
        self.destroy()
        if self.on_ok:
            self.on_ok(v)
