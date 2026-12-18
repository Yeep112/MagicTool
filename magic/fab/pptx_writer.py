"""最小的 PowerPoint（.pptx）產生器 —— v0.69.0 起正本在 yeep-core 的 `pptx`（`magic/yeep_core/pptx.py`），
和 LowTempAnalysis 的「簡報籃」共用同一份；這裡只是轉接，舊的 `from .pptx_writer import Deck` 照樣能用。
預設 author = "Magic Tool"（投影片主題、Application 的名字），輸出和以前一模一樣。"""
from __future__ import annotations

from ..yeep_core import pptx as _P
from ..yeep_core.pptx import *  # noqa: F401,F403

for _k in dir(_P):                      # 底線開頭的小工具（_esc、_rpr…）也照樣拿得到
    if not _k.startswith("__"):
        globals()[_k] = getattr(_P, _k)
del _k
