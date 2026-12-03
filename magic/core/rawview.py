"""原始 / 修正後：會修改原始資料的分析（扣背景、正規化、對稱化、扣線性背景、退磁修正…）共用的顯示方式。

‧ 參數「顯示原始（修正前）」（key = show_raw）：打開 = 原始和修正後一起畫（對比），關掉 = 只畫修正後。
‧ 存圖時可以另外選「只存原始」「只存修正後」「存對比」：介面把 p["_view"] 設成 VIEWS 其中一個再畫一次。
  分析函式只要用 view(p) 判斷要畫哪些，不用管是誰叫的。
"""
from __future__ import annotations

from .registry import P

KEY = "show_raw"
BOTH, CORRECTED, RAW = "both", "corrected", "raw"
VIEWS = (CORRECTED, RAW, BOTH)
NAMES = {CORRECTED: "修正後", RAW: "原始", BOTH: "對比"}
SAVE_LABELS = {CORRECTED: "存修正後的圖", RAW: "存原始的圖（修正前）", BOTH: "存對比（原始 + 修正後）"}


def param(default=True, what="", tip=""):
    """「顯示原始（修正前）」勾選。what = 這個分析的修正是什麼（寫在說明裡）。"""
    t = tip or (f"打開 = 原始和修正後一起畫，方便對比；關掉 = 只畫修正後（{what}）。存圖時可以另外選存原始、修正後或對比"
                if what else "打開 = 原始和修正後一起畫，方便對比；關掉 = 只畫修正後。存圖時可以另外選存原始、修正後或對比")
    return P(KEY, "顯示原始（修正前）", bool(default), tip=t)


def view(p):
    """這次要畫哪些：BOTH（對比）/ CORRECTED（只有修正後）/ RAW（只有原始）。"""
    v = (p or {}).get("_view")
    if v in VIEWS:
        return v
    return BOTH if (p or {}).get(KEY, True) else CORRECTED


def default_view(analysis):
    """這個分析平常（參數預設值）畫的是哪一種：圖的設定（圖例位置…）照舊記在功能名稱底下的就是這一種。"""
    q = next((q for q in getattr(analysis, "params", []) if q.key == KEY), None)
    return BOTH if q is None or q.default else CORRECTED


def has(analysis):
    """這個分析有「顯示原始」可以切換嗎。"""
    return any(q.key == KEY for q in getattr(analysis, "params", []))


def panels(fig, p, vertical=True, sharex=True):
    """上下（或左右）兩張：上 = 原始、下 = 修正後。依 view(p) 只建要的那幾張。回傳 (原始的 ax 或 None, 修正後的 ax 或 None)。"""
    v = view(p)
    if v == BOTH:
        a1 = fig.add_subplot(2, 1, 1) if vertical else fig.add_subplot(1, 2, 1)
        kw = {"sharex": a1} if sharex else {}
        a2 = fig.add_subplot(2, 1, 2, **kw) if vertical else fig.add_subplot(1, 2, 2, **kw)
        return a1, a2
    ax = fig.add_subplot(1, 1, 1)
    return (ax, None) if v == RAW else (None, ax)


def suffix(v):
    """存圖的檔名加在後面的字（修正後 / 原始 / 對比）。"""
    return f"_{NAMES.get(v, '')}" if v in NAMES else ""
