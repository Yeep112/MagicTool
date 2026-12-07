"""從匯出的 result.json 重現同一張圖（v0.52：找來源檔、比對內容、讀 schema 1 / 2 在 magic/yeep_core/result.py）。不碰 Tk。"""
from __future__ import annotations

from ..yeep_core import result as _R

sha256 = _R.sha256
locate = _R.locate
_candidates = _R._candidates


def load(path):
    """讀 result.json（schema 1 / 2 都可以）；不是 Magic Tool 的分析結果 → ValueError（說明是哪個軟體寫的）。"""
    rec = _R.read(path)
    app = _R.app_of(rec)
    if app and app != "Magic Tool":
        raise ValueError(f"這是「{app}」寫的結果檔，Magic Tool 沒辦法重現（可以用寫它的軟體開）")
    if rec.get("software") != "Magic Tool" or not rec.get("analysis"):
        raise ValueError("這不是 Magic Tool 匯出的 result.json")
    return rec
