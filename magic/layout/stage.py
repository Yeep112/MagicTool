"""顯微鏡平台座標 → 晶片上的位置（以晶片左下角為原點，µm，到 1 nm）。

可以直接貼顯微鏡軟體的座標表（每列：名稱 x y，用空白、Tab、逗號分隔都可以），或自己打。
平台的方向和設計圖不一定一樣：可以翻 X、翻 Y、交換 X/Y；單位可以是 µm 或 mm。
"""
from __future__ import annotations

import re

NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
UNITS = {"µm": 1.0, "mm": 1000.0, "nm": 0.001}


_UNIT = re.compile(r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*(µm|μm|um|mm|nm)(?![A-Za-z])")
_TAG = re.compile(r"(?<![A-Za-z])([XxYy])\s*[=:：]\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")
_SPLIT = re.compile(r"\t|\s{2,}|,|;|\|")


def _cells(line):
    return [c.strip() for c in _SPLIT.split(line)]


def _header_cols(line):
    """標題列（例如「No.  Objective  X  Y  Lens Z  Stage Z」）→ (x 欄, y 欄)；不是標題列 → None。"""
    cells = [c.strip().lower().replace("（", "(").split("(")[0].strip() for c in _cells(line)]
    if NUM.search(line.replace("Z", "").replace("z", "")) and not any(c in ("x", "y") for c in cells):
        return None
    xi = next((i for i, c in enumerate(cells) if c in ("x", "stage x", "x 座標", "x座標")), None)
    yi = next((i for i, c in enumerate(cells) if c in ("y", "stage y", "y 座標", "y座標")), None)
    if xi is None or yi is None or xi == yi:
        return None
    return xi, yi


def _num_in(cell):
    m = NUM.search(cell or "")
    return float(m.group()) if m else None


def parse_table(text):
    """→ [(名稱, x, y)]。

    v0.57：看得懂顯微鏡整張座標表（No. / Objective / X / Y / Lens Z / Stage Z…），以前只取每列最後兩個數字
    （有 Lens Z、Stage Z 的時候會拿錯）。照順序試：
      1. 有標題列寫 X、Y → 照那兩欄
      2. 寫了 X= / Y= → 照寫的
      3. 帶單位的數字（-4239µm、2.948 mm）→ 前兩個
      4. 都沒有 → 最後兩個數字（舊的做法：「名稱 x y」）
    """
    rows = []
    cols = None
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        hc = _header_cols(line)
        if hc is not None:
            cols = hc
            continue
        got = None
        if cols is not None:
            cells = _cells(line)
            if len(cells) > max(cols):
                x, y = _num_in(cells[cols[0]]), _num_in(cells[cols[1]])
                if x is not None and y is not None:
                    cut = line.find(cells[cols[0]]) if cells[cols[0]] else -1
                    lab = " ".join(c for c in cells[:min(cols)] if c)
                    got = (lab, x, y, cut)
        if got is None:
            tags = {m.group(1).lower(): m for m in _TAG.finditer(line)}
            if "x" in tags and "y" in tags:
                first = min(tags["x"].start(), tags["y"].start())
                got = (line[:first], float(tags["x"].group(2)), float(tags["y"].group(2)), None)
        if got is None:
            um = list(_UNIT.finditer(line))
            if len(um) >= 2:
                got = (line[:um[0].start()], float(um[0].group(1)), float(um[1].group(1)), None)
        if got is None:
            nums = list(NUM.finditer(line))
            if len(nums) < 2:
                continue
            a, b = nums[-2], nums[-1]
            try:
                got = (line[:a.start()], float(a.group()), float(b.group()), None)
            except ValueError:
                continue
        label = str(got[0]).strip(" \t,;:=|")
        label = re.sub(r"\s+", " ", label)
        rows.append((label or f"點 {len(rows) + 1}", got[1], got[2]))
    return rows


def detect_unit(text):
    """表裡的數字有寫單位 → "µm" / "mm" / "nm"（大部分寫的那個）；沒寫 → None。"""
    cnt = {}
    for m in _UNIT.finditer(text or ""):
        u = {"μm": "µm", "um": "µm"}.get(m.group(2), m.group(2))
        cnt[u] = cnt.get(u, 0) + 1
    return max(cnt, key=cnt.get) if cnt else None


def explain(corner, sample, unit="µm", flip_x=False, flip_y=False, swap=False):
    """算式（給畫面看）：x = 2948 − (−4239) = 7187 …"""
    def f(v):
        v = float(v)
        s = f"{v:,.3f}".rstrip("0").rstrip(".")
        return f"({s})" if v < 0 else s
    dx, dy = relative(corner, sample, unit, flip_x, flip_y, swap)
    ex = f"{f(sample[0])} − {f(corner[0])}"
    ey = f"{f(sample[1])} − {f(corner[1])}"
    if swap:
        ex, ey = ey, ex
    k = "" if unit == "µm" else f"（× {UNITS.get(unit, 1.0):g}）"
    return (f"x = {'−[' if flip_x else ''}{ex}{']' if flip_x else ''}{k} = {dx:,.3f} µm　"
            f"y = {'−[' if flip_y else ''}{ey}{']' if flip_y else ''}{k} = {dy:,.3f} µm")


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
