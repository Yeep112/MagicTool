"""分隔線的預設位置（不碰 tkinter，pytest 直接測）。"""

TEXT_FRAC = 0.13        # 圖下面的文字結果：預設佔「圖 + 文字」高度的幾成
TEXT_CAP = 2.5          # 最多放大到原本預設的幾倍（再高圖就太扁）


def tall_pane(avail, base, frac=TEXT_FRAC, cap=TEXT_CAP):
    """很高的視窗（4K、100% 縮放）裡，固定高度的那一格照比例給高一點：avail × frac，
    不小於原本的預設 base、不大於 base × cap。一般螢幕（算出來比 base 小）→ 就是 base，和以前一樣。"""
    try:
        avail, base = float(avail), float(base)
    except (TypeError, ValueError):
        return base
    if avail <= 0 or base <= 0:
        return int(base) if base > 0 else 0
    return int(max(base, min(avail * frac, base * cap)))


def keep_folder(current, has_files, last_good, remembered):
    """掃完資料夾之後，「下次開啟要回到哪個資料夾」應該記什麼。
    有檔案 → 記現在這個。沒有檔案 → 記這次開軟體以來上一個有檔案的（last_good，還在才算）；
    沒有上一個 → 照原本記的不動（至少不會變成空的）。"""
    import os
    if has_files:
        return current
    if last_good and last_good != current and os.path.isdir(last_good):
        return last_good
    return remembered
