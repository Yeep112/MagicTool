"""Raman 參數上方的「處理流程」：① 去宇宙射線 → ② Si 校正 → ③ 平滑 → ④ 背景 → ⑤ 擬合。

每一格寫現在怎麼做（開 / 關、幾點、哪一種背景、峰形），點一下跳到那個設定（閃一下）；
右邊「⇩ 存流程…」「⇱ 讀流程…」存成檔案分享給同學（分析＋全部參數，core/flow.py）。
"""
import re
import tkinter as tk
from tkinter import ttk

from ..core import flow as FL
from . import filehints as FH
from . import theme as T
from .widgets import WrapRow

MARKS = "①②③④⑤⑥⑦⑧⑨"


def short(how, n=10):
    """格子上的短字（完整的寫在滑鼠提示）：「多項式（只用無峰區）（3 階）」→「多項式 3 階」。"""
    if not how:
        return "關"
    s = str(how)
    deg = re.search(r"(\d+)\s*階", s)
    s = s.split("（")[0].strip()
    if deg and "階" not in s:
        s += f" {deg.group(1)} 階"
    return s if len(s) <= n else s[:n - 1] + "…"


class FlowStrip(WrapRow):
    def __init__(self, parent, page):
        super().__init__(parent, bg=T.CARD, padx=4, pady=3)
        self.page = page
        key = page.key
        self.acc = T.accent(key)["main"]
        from .canvas_rows import ChipFlow                     # v0.63：標題和每一步畫在同一張畫布（原本 6 個 Label，切到 Raman 比較快）
        self.head = ChipFlow(self, "處理流程", self.acc, self.jump)
        self.head._tip_text = "點一格跳到那一步的設定"
        self.add(self.head, expand=True)
        self._keys = {}
        self.load_b = FH.attach(ttk.Button(self, text="⇱ 讀流程…", style=f"{key}.Small.TButton",
                                           command=page.load_flow), "flow")
        self.save_b = ttk.Button(self, text="⇩ 存流程…", style=f"{key}.Small.TButton", command=page.save_flow)
        self.add(self.load_b, side="right", compact="⇱")
        self.add(self.save_b, side="right", compact="⇩")
        self.text = ""

    def refresh_steps(self):
        """依目前的分析和參數重寫每一格（沒有這一步的分析就藏起來）。"""
        a = self.page.current
        if a is None:
            return []
        try:
            texts = self.page.panel().texts()
        except Exception:
            texts = {}
        st = FL.steps([q.key for q in a.params], texts)
        self._keys = {n: k for _, n, _, k in st}
        items, first = [], True
        for i, name, how, _k in st:
            items.append((("" if first else "→ ") + f"{MARKS[i - 1]} {name}：{short(how)}", bool(how), name))
            first = False
        self.head.set_items(items)
        self.head._tip_text = "\n".join(f"{name}：{how or '關'}" for _i, name, how, _k in st) + "\n點一格跳到那一步的設定"
        self.set_visible(self.head, bool(st))
        self.text = FL.steps_text(st) if st else ""
        return st

    def jump(self, name):
        """跳到這一步的設定：收起來的進階設定會展開、捲過去、閃一下。"""
        key = self._keys.get(name)
        if not key:
            return None
        panel = self.page.panel()
        panel.reveal(key)
        w = panel.widgets.get(key)
        if w is None:
            return None
        from . import tips
        edit = getattr(panel, "edit", None)                # v0.64：參數表畫在 Canvas 上：點值那一格才放輸入框
        if edit is not None and panel.defs[key].kind != "bool":
            panel.update_idletasks()
            edit(key)
        else:
            try:
                w.focus_set()
            except tk.TclError:
                pass
        tips.flash(w)
        return w
