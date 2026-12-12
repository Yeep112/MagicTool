"""路徑太長時縮短（v0.63）：保留最後幾層資料夾，前面用「…」，完整路徑放在滑鼠提示。

樣品頁左欄很窄：完整的根目錄（例如 D:\\SynologyDrive\\…\\00 Users\\01 Yeep\\00 Samples）會換成兩三行，
視窗矮的時候把下面的「⚠ 待確認」「☰ 看板」擠掉。改成固定一行。只用標準函式庫。
"""
from __future__ import annotations

import re


def fit_path(path, fits, min_keep=1):
    """path 放不下（fits(文字) 回 False）→ 從前面一層一層拿掉，換成「…\\」，直到放得下；
    最少留 min_keep 層（最後那一層本身太長就照樣顯示）。"""
    p = str(path or "").strip()
    if not p or fits(p):
        return p
    sep = "\\" if "\\" in p else "/"
    parts = [x for x in re.split(r"[\\/]+", p) if x]
    if len(parts) <= min_keep:
        return p
    for keep in range(len(parts) - 1, min_keep - 1, -1):
        t = "…" + sep + sep.join(parts[-keep:])
        if fits(t):
            return t
    return "…" + sep + sep.join(parts[-min_keep:])
