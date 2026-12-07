"""yeep_core：之後要抽成共用核心（yeep-core）的模組，先集中在這個資料夾（v0.52）。

規則（pytest 會檢查）
  1. 這個資料夾裡的程式只能 import 標準函式庫、numpy 等第三方套件、或這個資料夾裡的其他模組；
     不能 import magic 的其他地方（要抽出去時整個資料夾直接搬走，不用改）。
  2. 要能在 Python 3.9 跑（量測電腦是 qcodes 0.38.1 + Python 3.9）。
  3. 讀寫文字檔一律 encoding="utf-8"。

各模組：見同一個資料夾的 README.md（做什麼、怎麼用、依賴什麼）。
"""
__all__ = ["settings", "identity", "autosave", "backup", "result", "layoutcheck", "help", "gsync", "release",
           "updater_base"]
