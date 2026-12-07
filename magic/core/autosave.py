"""沒存檔的工作自動暫存（v0.52：本體在 magic/yeep_core/autosave.py；這裡設定 Magic Tool 的資料夾和名稱）。

暫存放在 %LOCALAPPDATA%\\MagicTool\\autosave，一種工作一個檔；正常存檔、放棄修改後就刪掉。
舊的 import（from magic.core import autosave）照樣能用：這個名字直接指到 yeep_core 的那一個模組。
"""
from __future__ import annotations

import sys

from ..yeep_core import autosave as _core
from . import settings as _settings

_core.configure(root=_settings.data_dir,
                labels={"flake": "Flake 定位的設計", "step": "樣品步驟（編輯到一半）", "result": "樣品結果（填到一半）",
                        "etch": "蝕刻紀錄（填到一半）", "note": "分析筆記（寫到一半）", "ramanmat": "Raman 材料（編輯到一半）"})
sys.modules[__name__] = _core
