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


def char_measure(measure):
    """量字寬改成「每個字只量一次、之後用加的」（v0.112.0）。measure(字串) → 寬度；回傳用法一樣的函式。
    Tk 量一次字寬在有的電腦要 0.1–1 ms：清單有幾百個檔名、每個又要試好幾種長度，全部問 Tk 會卡好幾秒。
    檔名、標題這種一行的字，整串的寬度就是每個字的寬度相加（同一個字型）。"""
    seen = {}

    def m(text):
        w = 0
        for ch in str(text):
            c = seen.get(ch)
            if c is None:
                c = seen[ch] = measure(ch)
            w += c
        return w
    return m


def fit_middle(measure, text, width, keep=0.45, mid="…"):
    """text 太長就省略「中間」、頭尾都留著（v0.111.0，檔名用：量測檔的差別常在最後面，例如 _2K、_001、副檔名）。
    keep = 留給開頭的比例。放得下就原樣；連「…」都放不下 → ""。量 log2(字數) 次。"""
    text = str(text)
    if width <= 0:
        return ""
    if measure(text) <= width:
        return text
    lo, hi = 0, len(text) - 1                      # 一共留幾個字
    while lo < hi:
        n = (lo + hi + 1) // 2
        a = max(1, int(round(n * keep))) if n > 1 else n
        b = n - a
        cand = text[:a] + mid + (text[len(text) - b:] if b else "")
        if measure(cand) <= width:
            lo = n
        else:
            hi = n - 1
    if lo <= 0:
        return mid if measure(mid) <= width else ""
    a = max(1, int(round(lo * keep))) if lo > 1 else lo
    b = lo - a
    return text[:a] + mid + (text[len(text) - b:] if b else "")


def fit_text(measure, text, width, tail="…", always=False):
    """text 縮短到 width 以內，結尾加 tail；放得下就原樣。measure(字串) → 寬度（像素）。
    v0.99：二分搜尋（量 log2(字數) 次）。以前一個字一個字試，60 個字的說明要量幾十次，
    分析清單排一次就 100 ms 以上（使用者電腦的開機紀錄 FeatureList._on_conf 119–143 ms）。
    一個字都放不下 → ""；always=True → 至少留 tail。"""
    if width > 0 and measure(text) <= width:
        return text
    lo, hi = 0, max(len(text) - 1, 0)
    if width <= 0:
        hi = 0
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(text[:mid].rstrip() + tail) <= width:
            lo = mid
        else:
            hi = mid - 1
    if lo == 0:
        return tail if always and text else ""
    return text[:lo].rstrip() + tail
