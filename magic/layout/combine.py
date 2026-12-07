"""畫新形狀時的「組合方式」（照 KLayout 的 Add / Merge / Erase / Mask / Diff）—— 純計算，不碰 Tk（v0.53）。

先選好圖層，再選組合方式，之後畫的矩形 / 多邊形會跟「同一層、有碰到的」形狀這樣組合：
  add    加上：只是加一個新的（原本的做法）
  merge  合併：新的和碰到的合成一塊
  erase  擦掉：碰到的形狀挖掉新的那一塊（新的不留）
  mask   遮罩：碰到的形狀只留在新的範圍裡面的部分（新的不留）
  diff   互斥：只留不重疊的地方（XOR）
"""
from __future__ import annotations

import numpy as np

from . import boolean as B
from . import geom

MODES = (("add", "加上", "Add"), ("merge", "合併", "Merge"), ("erase", "擦掉", "Erase"),
         ("mask", "遮罩", "Mask"), ("diff", "互斥", "Diff"))
NAMES = {k: n for k, n, _ in MODES}
HELP = {"add": "加上：畫的形狀直接加上去（不跟別的形狀組合）",
        "merge": "合併：畫的形狀和同一層碰到的形狀合成一塊",
        "erase": "擦掉：同一層碰到的形狀挖掉畫的那一塊（畫的不留）",
        "mask": "遮罩：同一層碰到的形狀只留下畫的範圍裡面的部分（畫的不留）",
        "diff": "互斥：畫的形狀和碰到的形狀只留不重疊的地方（XOR）"}


def _bb(p):
    a = np.asarray(p, float)
    return float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 0].max()), float(a[:, 1].max())


def touching(new, others, tol=1e-9):
    """others 裡面和 new 的外框有重疊（含剛好貼著）的 → 編號 [i]。"""
    nb = _bb(new)
    out = []
    for i, p in enumerate(others):
        if len(p) < 3:
            continue
        b = _bb(p)
        if b[0] <= nb[2] + tol and b[2] >= nb[0] - tol and b[1] <= nb[3] + tol and b[3] >= nb[1] - tol:
            out.append(i)
    return out


def _overlaps(a, b, touch=False):
    """真的有重疊（面積 > 0）；touch = 剛好貼著（合起來變一塊）也算。"""
    b = np.asarray(b, float)
    if B.area(B.intersect([a], [b])) > 1e-9:
        return True
    return bool(touch) and len(B.union([a, b])) == 1


def _clean(polys):
    return [geom.snap(np.asarray(p, float)) for p in polys if len(p) >= 3 and abs(geom.area(p)) > 1e-9]


def combine(new, others, mode):
    """new = 剛畫的形狀；others = 同一層原本的形狀。
    → (要拿掉的 others 編號 [i], 換上去的形狀 [N×2], 剛畫的要不要留)。add / 沒碰到 → ([], [], True)。"""
    new = np.asarray(new, float)
    if mode not in NAMES or mode == "add" or len(new) < 3:
        return [], [], True
    hit = [i for i in touching(new, others) if _overlaps(new, others[i], touch=mode == "merge")]
    if not hit:
        return [], [], mode in ("merge", "diff")                  # 擦掉 / 遮罩碰不到東西：畫的也不留
    olds = [np.asarray(others[i], float) for i in hit]
    if mode == "merge":
        res = B.union([new] + olds)
        return hit, _clean(res), False
    if mode == "erase":
        res = []
        for p in olds:
            res += B.subtract([p], [new])
        return hit, _clean(res), False
    if mode == "mask":
        res = []
        for p in olds:
            res += B.intersect([p], [new])
        return hit, _clean(res), False
    if mode == "diff":
        u = B.union(olds)
        res = B.subtract(u, [new]) + B.subtract([new], u)
        return hit, _clean(res), False
    return [], [], True
