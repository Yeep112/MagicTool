"""檔案清單上面的「常見字」標籤（v0.126.0）：從檔名找出好幾個檔都有的字（RT、2K、hBN、樣品編號…），點一下就只看那些。

純文字，不讀檔案內容、不用連網。算的個數和搜尋框一樣是「檔名裡有這串字」，所以標籤寫 9、點下去就是 9 個。"""
from __future__ import annotations

import os
import re

MIN_FILES = 8                # 檔案比這個少：一眼看得完，不用標籤
MOST = 6                     # 最多幾個標籤
_SPLIT = re.compile(r"[^0-9A-Za-z\u3400-\u9fff.+-]+")


def words(name):
    """檔名切成字（不含副檔名和資料夾）；日期、流水號、單一個字母不算。"""
    stem = os.path.splitext(os.path.basename(name.replace("\\", "/")))[0]
    out = []
    for w in _SPLIT.split(stem):
        w = w.strip(".+-")
        if len(w) < 2 or w.lower() in [o.lower() for o in out] or (w.isdigit() and not 3 <= len(w) <= 5):      # 2 位數以下 = 第幾次；6 位以上 = 日期
            continue
        out.append(w)
    return out


def common(names, most=MOST, min_files=MIN_FILES):
    """[(字, 有幾個檔)]：至少 2 個檔有、又不是（幾乎）每個檔都有的字。常見的排前面；挑到同一批檔案的只留一個（比較長的）。"""
    names = [str(n) for n in names]
    if len(names) < min_files:
        return []
    low = [n.lower() for n in names]
    seen, look = {}, {}                                    # look：照檔名的大小寫顯示（MoS2，不是 mos2）
    for n in names:
        for w in words(n):
            seen[w.lower()] = seen.get(w.lower(), 0) + 1
            look.setdefault(w.lower(), w)
    groups = {}
    for w, c in seen.items():
        if c < 2:
            continue
        hit = frozenset(i for i, n in enumerate(low) if w in n)
        if len(hit) > 0.85 * len(low):
            continue
        old = groups.get(hit)
        if old is None or (len(w), w) > (len(old), old):
            groups[hit] = w
    best = sorted(((look[w], len(h)) for h, w in groups.items()), key=lambda x: (-x[1], x[0]))[:most]
    return best if len(best) >= 2 else []


def toggle(query, word):
    """搜尋框的字加上 / 拿掉這個字（其他自己打的字不動）。"""
    parts = query.split()
    if active(query, word):
        return " ".join(p for p in parts if p.lower() != word.lower())
    return " ".join(parts + [word])


def active(query, word):
    return word.lower() in query.lower().split()
