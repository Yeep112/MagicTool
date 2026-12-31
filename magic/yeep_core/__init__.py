"""yeep_core：Yeep 各軟體共用的核心模組（獨立 repo `Yeep112/yeep-core`，2026-12-12 從 Magic Tool 的 magic/yeep_core 抽出來）。

規則（tests/ 會檢查）
  1. 只能 import 標準函式庫、或這個套件裡的其他模組（目前一個第三方套件都沒用到；要加先問、寫進 README）。
  2. 要能在 Python 3.9 跑（量測電腦是 qcodes 0.38.1 + Python 3.9）。
  3. 讀寫文字檔一律 encoding="utf-8"。

各軟體怎麼用：不 pip install，而是用 `python tools/vendor.py <軟體裡放的位置>` 複製一份固定版本進去
（離線也能裝；旁邊的 _yeep_core.json 記版本和每個檔案的指紋，軟體的測試用 vendor.verify 確認沒有人直接改複製來的檔）。
共用的程式只在這個 repo 改、發新版本號，再到各軟體重新複製。各模組：見同一個資料夾的 README.md。
"""
__version__ = "1.20.0"

__all__ = ["settings", "identity", "autosave", "backup", "result", "layoutcheck", "help", "gsync", "release",
           "updater_base", "journal", "numbering", "tmpfiles", "testtiming", "netstate", "sharedqueue", "helprefs",
           "vendor", "hubstatus", "ghauth", "receivemark", "prepush", "yeepmsg", "findhelp", "sampletags", "pptx", "telegram", "testguard", "updategate", "netlock", "hang", "tkgc", "keyclick"]
