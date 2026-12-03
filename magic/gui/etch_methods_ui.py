"""蝕刻率的「每個算法一個區塊」介面：

  StackDiagram   剖面示意圖（蝕刻前 / 蝕刻後並排），每個要填的量是一支有名字的箭頭；
                 亮起來的箭頭 = 這個算法（或這個欄位）用到的量。點箭頭會跳到對應的欄位。
  MethodsView    變數總表 → 總表（每個算法的結果）→ 吃穿與剩餘時間 → 每個算法一塊（示意圖 + 計算過程，預設收起來）
  MethodsDialog  獨立視窗（新增 / 修改紀錄的「🧮 計算過程」、紀錄表的「🧮 計算過程」）

算法本身在 magic/etching/methods.py（不用 Tk）。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..etching import methods as MT
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Etching"
COL = {"sio2": "#d1d5db", "sio2_line": "#6b7280", "bot": "#bbf7d0", "bot_line": "#16a34a", "top": "#bfdbfe",
       "top_line": "#2563eb", "resist": "#e9d5ff", "resist_line": "#9333ea", "marker": "#fed7aa",
       "marker_line": "#ea580c", "dim": "#9ca3af", "hi": "#dc2626", "text": "#111827", "mat": "#bbf7d0"}
# 箭頭 → 對應的欄位（點箭頭跳過去）
ARROW_FIELD = {("before", "T_bot"): "bot_before", ("before", "T_top"): "top_before", ("before", "T_m"): "marker_before",
               ("before", "P_h"): "ph_before", ("before", "P_m"): "pm_before", ("after", "H_bot"): "bot_out",
               ("after", "H_tot"): "tot_out", ("after", "H_m"): "marker_out", ("after", "P_h"): "ph_after",
               ("after", "P_m"): "pm_after", ("after", "H_res"): "res_step",
               ("before", "T"): "mat_before", ("after", "S"): "mat_step", ("after", "H_out"): "mat_out",
               ("after", "S_SiO2"): "sio2_step"}
FIELD_ARROW = {v: k for k, v in ARROW_FIELD.items()}
LABELS = {("before", "P_h"): "P_h0", ("before", "P_m"): "P_m0"}


class StackDiagram(tk.Canvas):
    """左：蝕刻前（顯影後）；右：蝕刻後。不按比例，只表示「哪個量是從哪裡量到哪裡」。"""

    def __init__(self, parent, kind="stack", on_click=None, height=None, compact=False):
        super().__init__(parent, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER,
                         height=height or T.px(250), width=T.px(200))
        self.kind = kind
        self.on_click = on_click
        self.compact = compact
        self.highlight = set()          # {(階段, 箭頭)}
        self.filled = set()             # 已經填了的欄位（箭頭旁打勾）
        self.marker_resist = "half"
        self.show_res = False
        self._hit = []
        self._job = None
        self.bind("<Configure>", lambda e: self.redraw_soon())
        self.bind("<Button-1>", self._click)

    # ------------------------------------------------------------------ 狀態
    def set_state(self, kind=None, highlight=None, filled=None, marker_resist=None):
        if kind is not None:
            self.kind = kind
        if highlight is not None:
            self.highlight = set(highlight)
        if filled is not None:
            self.filled = set(filled)
        if marker_resist is not None:
            self.marker_resist = marker_resist
        self.show_res = ("after", "H_res") in self.highlight or "res_step" in self.filled
        self.redraw_soon()

    def redraw_soon(self):
        if self._job is None:
            self._job = self.after(30, self.redraw)

    def _click(self, e):
        for x0, y0, x1, y1, key in self._hit:
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                if self.on_click and key in ARROW_FIELD:
                    self.on_click(ARROW_FIELD[key])
                return

    # ------------------------------------------------------------------ 畫
    def redraw(self):
        self._job = None
        if not self.winfo_exists():
            return
        self.delete("all")
        self._hit = []
        W, H = max(self.winfo_width(), 60), max(self.winfo_height(), 60)
        gap = 10
        pw = (W - gap) / 2
        for k, (phase, title) in enumerate((("before", "蝕刻前（顯影後）" if self.kind == "stack" else "蝕刻前（塗光阻前）"),
                                            ("after", "蝕刻後（光阻還在）" if self.kind == "stack" else "蝕刻後（去光阻）"))):
            x0 = k * (pw + gap)
            self.create_text(x0 + 6, 4, text=title, anchor="nw", font=T.font(8, "bold"), fill=T.MUTED)
            (self._stack if self.kind == "stack" else self._test)(phase, x0, 18, pw, H - 22)
        self.create_line(pw + gap / 2, 4, pw + gap / 2, H - 4, fill=T.BORDER, dash=(3, 3))

    def _arrow(self, phase, name, x, y0, y1, side="w"):
        key = (phase, name)
        hi = key in self.highlight
        any_hi = bool(self.highlight)
        col = COL["hi"] if hi else (COL["dim"] if any_hi else COL["text"])
        w = 2 if hi else 1
        if abs(y1 - y0) < 6:
            y0, y1 = (y0 + y1) / 2 - 3, (y0 + y1) / 2 + 3
        self.create_line(x, y0, x, y1, fill=col, width=w, arrow="both", arrowshape=(5, 6, 2))
        label = LABELS.get(key, name)
        field = ARROW_FIELD.get(key)
        if field in self.filled:
            label += " ✓"
        tx = x - 4 if side == "w" else x + 4
        tid = self.create_text(tx, (y0 + y1) / 2, text=label, anchor="e" if side == "w" else "w",
                               font=T.font(8, "bold" if hi else "normal"), fill=col)
        bb = self.bbox(tid)
        if bb:
            self._hit.append((min(bb[0], x - 4), min(bb[1], min(y0, y1)), max(bb[2], x + 4), max(bb[3], max(y0, y1)), key))

    def _leader(self, x0, x1, y):
        self.create_line(x0, y, x1, y, fill=COL["dim"], dash=(2, 2))

    def _rect(self, x0, y0, x1, y1, kind, text=""):
        self.create_rectangle(x0, y0, x1, y1, fill=COL[kind], outline=COL[kind + "_line"])
        if text and (x1 - x0) > 34 and (y1 - y0) > 11:
            self.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=text, font=T.font(7), fill=COL[kind + "_line"])

    def _stack(self, phase, ox, oy, w, h):
        """疊層：bottom hBN（左邊多出一段只有 bottom）、top hBN、右邊一半蓋光阻、最右邊是 marker。"""
        after = phase == "after"
        u = h / 200.0                                   # 垂直單位
        X = lambda f: ox + f * w                        # noqa: E731
        base = oy + h - 26 * u                          # 原本的 SiO2 表面
        d_s, d_h = (14 * u, 20 * u) if after else (0.0, 0.0)
        floor = base + d_s
        t_bot, t_top, t_m, p_r = 50 * u, 32 * u, 34 * u, (44 * u if after else 56 * u)
        xa, xb, xc, xd = X(0.20), X(0.36), X(0.50), X(0.64)      # ledge 左、top 左、光阻左、疊層右
        mx0, mx1 = X(0.76), X(0.94)
        mxm = (mx0 + mx1) / 2
        # SiO2：地板，被保護的地方留下墊高的一塊
        self.create_rectangle(ox + 2, floor, ox + w - 2, oy + h, fill=COL["sio2"], outline=COL["sio2_line"])
        if after:
            for a, b_ in ((xa, xd), (mx0, mx1)):
                self.create_rectangle(a, base, b_, floor, fill=COL["sio2"], outline=COL["sio2_line"])
        self.create_text(ox + w / 2, (floor + oy + h) / 2, text="SiO2", font=T.font(7), fill=COL["sio2_line"])
        # bottom hBN
        self._rect(xa, base - t_bot + d_h, xb, base, "bot")
        self._rect(xb, base - t_bot, xd, base, "bot", "bottom hBN")
        # top hBN：開口裡（xb..xc）被吃掉 d_h，光阻下（xc..xd）不變
        top_y = base - t_bot - t_top
        self._rect(xb, top_y + d_h, xc, base - t_bot, "top")
        self._rect(xc, top_y, xd, base - t_bot, "top", "top")
        # 光阻
        self._rect(xc, top_y - p_r, xd, top_y, "resist", "光阻")
        # marker
        self._rect(mx0, base - t_m, mx1, base, "marker", "marker")
        mr = self.marker_resist
        if mr == "half":
            self._rect(mxm, base - t_m - p_r, mx1, base - t_m, "resist")
        elif mr == "full":
            self._rect(mx0, base - t_m - p_r, mx1, base - t_m, "resist", "光阻")
        ax1, ax2 = X(0.07), X(0.145)
        if not after:
            self._leader(ax2, xa, base - t_bot)
            self._arrow(phase, "T_bot", ax2, base, base - t_bot)
            self._leader(ax1, xb, top_y)
            self._arrow(phase, "T_top", ax1, base - t_bot, top_y)
            if mr != "full":
                self._arrow(phase, "T_m", mx0 - 5, base, base - t_m)
        else:
            self._leader(ax2, xa, base - t_bot + d_h)
            self._arrow(phase, "H_bot", ax2, floor, base - t_bot + d_h)
            self._leader(ax1, xb, top_y + d_h)
            self._arrow(phase, "H_tot", ax1, floor, top_y + d_h)
            if mr != "full":
                self._arrow(phase, "H_m", mx0 - 5, floor, base - t_m)
            if self.show_res:
                rx0, rx1 = X(0.66), X(0.73)
                self.create_rectangle(rx0, floor - 8 * u, rx1, floor, fill=COL["sio2"], outline=COL["sio2_line"])
                self._arrow(phase, "H_res", rx1 + 4, floor, floor - 8 * u, side="e")
        # 光阻台階
        px = (xb + xc) / 2 + 4
        self._leader(px, xc, top_y - p_r)
        self._arrow(phase, "P_h", px, top_y - p_r, top_y + d_h, side="w")
        if mr == "half":
            qx = (mx0 + mxm) / 2
            self._leader(qx, mxm, base - t_m - p_r)
            self._arrow(phase, "P_m", qx, base - t_m - p_r, base - t_m, side="w")

    def _test(self, phase, ox, oy, w, h):
        """測試片：單一材料、去光阻後量。"""
        after = phase == "after"
        u = h / 200.0
        X = lambda f: ox + f * w                        # noqa: E731
        base = oy + h - 26 * u
        d_s, d_h = (14 * u, 26 * u) if after else (0.0, 0.0)
        floor = base + d_s
        t, t_m = 70 * u, 36 * u
        xa, xm, xb = X(0.22), X(0.42), X(0.62)
        mx0, mx1 = X(0.76), X(0.94)
        self.create_rectangle(ox + 2, floor, ox + w - 2, oy + h, fill=COL["sio2"], outline=COL["sio2_line"])
        if after:
            for a, b_ in ((xa, xb), (mx0, mx1), (X(0.03), X(0.12))):
                self.create_rectangle(a, base, b_, floor, fill=COL["sio2"], outline=COL["sio2_line"])
        self.create_text(ox + w / 2, (floor + oy + h) / 2, text="SiO2", font=T.font(7), fill=COL["sio2_line"])
        self._rect(xa, base - t + d_h, xm, base, "bot")
        self._rect(xm, base - t, xb, base, "bot", "材料")
        self._rect(mx0, base - t_m, mx1, base, "marker", "marker")
        if not after:
            self._arrow(phase, "T", xa - 5, base, base - t)
            self._arrow(phase, "T_m", mx0 - 5, base, base - t_m)
        else:
            self._arrow(phase, "H_out", xa - 5, floor, base - t + d_h)
            self._leader(xm - 12, xm, base - t)
            self._arrow(phase, "S", xm - 12, base - t, base - t + d_h)
            self._arrow(phase, "H_m", mx0 - 5, floor, base - t_m)
            self._arrow(phase, "S_SiO2", X(0.12) + 5, base, floor, side="e")


class _Section(tk.Frame):
    """一個算法：標題列（點一下展開 / 收起）＋ 示意圖 ＋ 計算過程。"""

    def __init__(self, parent, block, kind, mat, marker_resist):
        super().__init__(parent, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        self.block, self.kind, self.mat, self.marker_resist = block, kind, mat, marker_resist
        self.open = False
        self.body = None
        head = tk.Frame(self, bg=T.SUBTLE, cursor="hand2")
        head.pack(fill="x")
        self.arrow = tk.Label(head, text="▸", bg=T.SUBTLE, fg=T.MUTED, font=T.font(10), width=2)
        self.arrow.pack(side="left")
        state = "★ 主要" if block.primary else ("✓" if block.agree else "⚠ 差太多" if block.agree is False else "")
        col = T.TEXT if block.ok else T.MUTED
        tf = tk.Frame(head, bg=T.SUBTLE)
        tf.pack(side="left", fill="x", expand=True, pady=4)
        fit_label(tk.Label(tf, text=f"{block.title}　［{block.category}］　{state}".rstrip(), bg=T.SUBTLE, fg=col,
                           font=T.font(10, "bold"), anchor="w", justify="left")).pack(fill="x")
        fit_label(tk.Label(tf, text=block.result_text(mat) + (f"　（d = {block.d:.2f} ± {block.sd:.2f} nm）" if block.ok else ""),
                           bg=T.SUBTLE, fg=T.WARNING if (block.agree is False or block.lower_bound) else col,
                           font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        for w in (head, self.arrow, tf) + tuple(tf.winfo_children()):
            w.bind("<Button-1>", lambda e: self.toggle())

    def toggle(self, to=None):
        self.open = (not self.open) if to is None else bool(to)
        self.arrow.configure(text="▾" if self.open else "▸")
        if self.open and self.body is None:
            self._build()
        if self.body is not None:
            (self.body.pack(fill="x", padx=8, pady=6) if self.open else self.body.pack_forget())

    def _build(self):
        b = self.block
        self.body = tk.Frame(self, bg=T.CARD)
        d = StackDiagram(self.body, self.kind, height=T.px(190))
        d.set_state(highlight=b.arrows, marker_resist=self.marker_resist)
        d.pack(fill="x")
        fit_label(tk.Label(self.body, text="紅色的箭頭 = 這個算法用到的量", bg=T.CARD, fg=T.FAINT, font=T.font(8),
                           anchor="w", justify="left")).pack(fill="x")
        body = "\n".join(b.text(self.mat, expanded=True).split("\n")[1:])
        txt = tk.Text(self.body, height=min(max(body.count("\n") + 1, 3), 26), font=(T.MONO_FAMILY, 9), bg=T.TEXT_BG,
                      fg=T.TEXT, bd=0, wrap="word", highlightthickness=1, highlightbackground=T.BORDER, padx=6, pady=4)
        txt.insert("1.0", body)
        txt.configure(state="disabled")
        txt.pack(fill="x", pady=(4, 0))
        self.text = txt


class MethodsView(tk.Frame):
    """變數總表、總表、吃穿提示、每個算法一塊。show(inp, res) 重畫。"""

    def __init__(self, parent):
        super().__init__(parent, bg=T.CARD)
        bar = WrapRow(self, bg=T.CARD, padx=4)
        bar.pack(fill="x", pady=(0, 4))
        bar.add(ttk.Button(bar, text="全部展開", style=f"{KEY}.Small.TButton", command=lambda: self.expand_all(True)),
                padx=0)
        bar.add(ttk.Button(bar, text="全部收起", style=f"{KEY}.Small.TButton", command=lambda: self.expand_all(False)))
        bar.add(ttk.Button(bar, text="複製全部", style=f"{KEY}.Small.TButton", command=self.copy_all))
        self.sf = ScrollFrame(self, bg=T.CARD)
        self.sf.pack(fill="both", expand=True)
        self.sections = []
        self.full_text = ""

    def expand_all(self, on):
        for s in self.sections:
            s.toggle(on)

    def copy_all(self):
        self.clipboard_clear()
        self.clipboard_append(self.full_text)
        return self.full_text

    def _title(self, text):
        tk.Label(self.sf.body, text=text, bg=T.CARD, fg=T.accent(KEY)["text"], font=T.font(11, "bold"), anchor="w").pack(
            fill="x", pady=(10, 2))

    def show(self, inp, res):
        body = self.sf.body
        for w in body.winfo_children():
            w.destroy()
        self.sections = []
        st = getattr(res, "stack", None) if res is not None else None
        if st is None:
            fit_label(tk.Label(body, text="還不能算：先把右邊的欄位填好。", bg=T.CARD, fg=T.MUTED, font=T.font(10),
                               anchor="w", justify="left")).pack(fill="x", pady=8)
            self.full_text = ""
            return
        kind = "stack" if getattr(inp, "sample_kind", "test") == "stack" else "test"
        mat = inp.material or "hBN"
        mr = getattr(inp, "marker_resist", "half") if kind == "stack" else "none"
        self.full_text = (f"{mat}　t = {res.t_total:g} s　主要：{st.primary.title if st.primary else '—'}\n"
                          + st.text(mat, expanded=True))
        # ---- 變數總表（圖 + 表）
        self._title("① 變數：每個量是從哪裡量到哪裡")
        d = StackDiagram(body, kind, height=T.px(230))
        filled = [k for k in MT.STACK_KEYS + ["mat_before", "mat_step", "mat_out", "sio2_step"]
                  if str(getattr(inp, k, "") or "").strip()]
        d.set_state(filled=filled, marker_resist=mr)
        d.pack(fill="x")
        self.overview = d
        if kind == "stack":
            g = tk.Frame(body, bg=T.CARD)
            g.pack(fill="x", pady=(4, 0))
            g.columnconfigure(2, weight=1)
            for r, key in enumerate(MT.STACK_KEYS):
                sym, name, how, _ = MT.FIELDS[key]
                m = st.measures.get(key)
                val = "—（沒填）" if m is None else m.text() + " nm"
                fg = T.MUTED if m is None else T.TEXT
                tk.Label(g, text=sym, bg=T.CARD, fg=fg, font=T.font(9, "bold"), anchor="w").grid(row=r, column=0, sticky="nw",
                                                                                               padx=(0, 8))
                tk.Label(g, text=val, bg=T.CARD, fg=fg, font=T.font(9), anchor="w").grid(row=r, column=1, sticky="nw",
                                                                                        padx=(0, 8))
                fit_label(tk.Label(g, text=how, bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left")).grid(
                    row=r, column=2, sticky="ew")
        # ---- 總表
        self._title("② 總表：每個算法的結果")
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x")
        g.columnconfigure(0, weight=1)
        for r, (title, result, state) in enumerate(st.summary_rows(mat)):
            warn = "⚠" in state
            fit_label(tk.Label(g, text=title.replace("　", " "), bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                               justify="left")).grid(row=2 * r, column=0, sticky="ew")
            fit_label(tk.Label(g, text=f"　{result}　{state}".rstrip(), bg=T.CARD,
                               fg=T.WARNING if warn else (T.accent(KEY)["text"] if state == "主要" else T.MUTED),
                               font=T.font(9, "bold" if state == "主要" else "normal"), anchor="w", justify="left")).grid(
                row=2 * r + 1, column=0, sticky="ew")
        for w in st.warnings:
            fit_label(tk.Label(body, text="⚠ " + w, bg=T.CARD, fg=T.WARNING, font=T.font(9), anchor="w",
                               justify="left")).pack(fill="x", pady=(4, 0))
        # ---- 吃穿
        if st.timing:
            self._title("③ 吃穿與剩餘時間")
            for s in st.timing:
                fit_label(tk.Label(body, text="• " + s, bg=T.CARD, fg=T.WARNING if "已經吃穿" in s else T.TEXT,
                                   font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        if st.checks:
            self._title("④ 檢查")
            for ok, s in st.checks:
                fit_label(tk.Label(body, text=("✓ " if ok else "⚠ ") + s, bg=T.CARD, fg=T.MUTED if ok else T.WARNING,
                                   font=T.font(9), anchor="w", justify="left")).pack(fill="x")
        # ---- 每個算法
        self._title("⑤ 每個算法（點一下展開示意圖和計算過程）")
        for b in st.blocks:
            s = _Section(body, b, kind, mat, mr)
            s.pack(fill="x", pady=2)
            self.sections.append(s)
        if st.primary is not None:
            next(s for s in self.sections if s.block is st.primary).toggle(True)     # 主要的先展開


class MethodsDialog(tk.Toplevel):
    def __init__(self, parent, inp, res, title=""):
        super().__init__(parent)
        self.title("計算過程（每個算法）" + (f"　{title}" if title else ""))
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(parent.winfo_toplevel())
        fit_window(self, T.px(760), T.px(820), T.px_min(460), T.px_min(420))
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        self.view = MethodsView(self)
        self.view.pack(fill="both", expand=True)
        self.view.show(inp, res)
        self.bind("<Escape>", lambda e: self.destroy())
