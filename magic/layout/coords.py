"""v0.50 頂點座標：貼上 Excel 的座標、複製成文字、在邊上加一個點（投影到邊上）。不碰 Tk。

parse_xy(文字) → [(x, y)]：每一列取前兩個數字（Tab / 逗號 / 分號 / 空白分開都可以；看不懂的列跳過，像標題列）。
  Excel 複製兩欄（x、y）是 Tab 分開；數字裡的千分位逗號（1,234.5）在 Tab 分開時也看得懂。
format_xy(點) → "x<Tab>y" 一列一點（貼回 Excel 剛好兩欄）。
is_box / box_corners / box_pts（v0.57）：沒轉角度的矩形 ↔ 左下 (lower) / 右上 (upper) 的 x、y（像 KLayout 的 Box）。
"""
from __future__ import annotations

import re

import numpy as np

_NUM = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def _num(s):
    s = str(s).strip().replace("−", "-").replace("µm", "").replace("um", "").strip()
    if not _NUM.match(s):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_xy(text):
    out = []
    for line in str(text or "").replace("\r", "\n").split("\n"):
        line = line.strip().strip("()[]")
        if not line:
            continue
        if "\t" in line:                              # Excel：Tab 分欄；欄裡的逗號 = 千分位
            parts = [p.replace(",", "") for p in line.split("\t")]
        else:
            parts = re.split(r"[,;\s]+", line)
        nums = [v for v in (_num(p) for p in parts if p.strip()) if v is not None]
        if len(nums) >= 2:
            out.append((nums[0], nums[1]))
    return out


def format_xy(pts, digits=4):
    return "\n".join(f"{float(p[0]):.{digits}f}\t{float(p[1]):.{digits}f}" for p in pts)


def project(a, b, q):
    """q 投影到線段 ab 上 → (點, t)；t = 0 在 a、1 在 b。"""
    a, b, q = (np.asarray(v, float) for v in (a, b, q))
    ab = b - a
    L2 = float((ab ** 2).sum())
    if L2 < 1e-24:
        return a.copy(), 0.0
    t = float(np.clip(((q - a) * ab).sum() / L2, 0.0, 1.0))
    return a + ab * t, t


def insert_on_edge(pts, i, q, min_gap=1e-3):
    """第 i 條邊（點 i → i+1，封閉）上加一個點：q 投影到邊上。太靠近兩端（< min_gap µm）→ None。
    → (新的點, 新點的編號)。"""
    p = [tuple(map(float, v)) for v in pts]
    n = len(p)
    if n < 2 or not 0 <= i < n:
        return None
    a, b = p[i], p[(i + 1) % n]
    r, _ = project(a, b, q)
    if np.hypot(*(r - np.asarray(a))) < min_gap or np.hypot(*(r - np.asarray(b))) < min_gap:
        return None
    new = p[:i + 1] + [(round(float(r[0]), 4), round(float(r[1]), 4))] + p[i + 1:]
    return new, i + 1


# ---------------------------------------------------------------- v0.57 矩形：左下 / 右上
def is_box(pts, tol=1e-6):
    """v0.57：4 個點、邊都是水平 / 垂直的矩形（沒轉角度）→ 可以用左下 / 右上表示。"""
    p = np.asarray(pts, float).reshape(-1, 2) if len(pts) else np.zeros((0, 2))
    if len(p) != 4:
        return False
    xs, ys = np.unique(np.round(p[:, 0], 6)), np.unique(np.round(p[:, 1], 6))
    if len(xs) != 2 or len(ys) != 2 or xs[1] - xs[0] <= tol or ys[1] - ys[0] <= tol:
        return False
    return {(round(float(x), 6), round(float(y), 6)) for x, y in p} == {(x, y) for x in xs for y in ys}


def box_corners(pts):
    """矩形 → (左下 x, 左下 y, 右上 x, 右上 y)。"""
    p = np.asarray(pts, float).reshape(-1, 2)
    return (float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max()))


def box_pts(old, x0, y0, x1, y1):
    """新的左下 / 右上 → 4 個點；每個點留在原本那個角（第 1 點原本是左上就還是左上，順序不變）。"""
    o = np.asarray(old, float).reshape(-1, 2)
    cx, cy = o[:, 0].mean(), o[:, 1].mean()
    return [(round(float(x1 if p[0] > cx else x0), 4), round(float(y1 if p[1] > cy else y0), 4)) for p in o]


# ---------------------------------------------------------------- v0.57 格點「自動」
def nice_step(at_least, minimum=0.001):
    """≥ at_least 的最小「好看」間距：1、2、5 × 10ⁿ（最小 minimum，預設 1 nm）。"""
    import math
    a = max(float(at_least), float(minimum))
    e = math.floor(math.log10(a))
    for k in (1, 2, 5, 10):
        v = k * 10.0 ** e
        if v >= a * (1 - 1e-9):
            return round(v, 6)
    return round(10.0 ** (e + 1), 6)
