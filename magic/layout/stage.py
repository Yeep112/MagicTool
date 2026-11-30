"""顯微鏡平台座標 → 晶片上的位置（以晶片左下角為原點，µm，到 1 nm）。

可以直接貼顯微鏡軟體的座標表（每列：名稱 x y，用空白、Tab、逗號分隔都可以），或自己打。
平台的方向和設計圖不一定一樣：可以翻 X、翻 Y、交換 X/Y；單位可以是 µm 或 mm。
"""
from __future__ import annotations

import re

NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
UNITS = {"µm": 1.0, "mm": 1000.0, "nm": 0.001}


def parse_table(text):
    """→ [(名稱, x, y)]：每一列取最後兩個數字當 x、y，前面的文字當名稱。"""
    rows = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        nums = list(NUM.finditer(line))
        if len(nums) < 2:
            continue
        a, b = nums[-2], nums[-1]
        label = line[:a.start()].strip(" \t,;:=|")
        # 名稱裡的數字（例如 "P1"）不算座標：只有兩個數字以上才取
        try:
            rows.append((label or f"點 {len(rows) + 1}", float(a.group()), float(b.group())))
        except ValueError:
            continue
    return rows


def guess_roles(rows):
    """從名稱猜哪一列是晶片左下角、哪一列是樣品 → (i_corner, i_sample)。猜不到 → 第一列、第二列。"""
    ci = si = None
    for i, (nm, _, _) in enumerate(rows):
        k = nm.lower()
        if ci is None and any(w in k for w in ("corner", "左下", "chip", "origin", "原點", "ll", "角")):
            ci = i
        elif si is None and any(w in k for w in ("sample", "flake", "樣品", "目標", "target")):
            si = i
    if ci is None:
        ci = 0 if si != 0 else (1 if len(rows) > 1 else 0)
    if si is None:
        si = next((i for i in range(len(rows)) if i != ci), ci)
    return ci, si


def relative(corner, sample, unit="µm", flip_x=False, flip_y=False, swap=False):
    """樣品相對於晶片左下角的位置（µm，四捨五入到 1 nm）。"""
    k = UNITS.get(unit, 1.0)
    dx = (float(sample[0]) - float(corner[0])) * k
    dy = (float(sample[1]) - float(corner[1])) * k
    if swap:
        dx, dy = dy, dx
    if flip_x:
        dx = -dx
    if flip_y:
        dy = -dy
    return round(dx, 3), round(dy, 3)
