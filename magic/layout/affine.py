"""OM 照片 → 設計圖座標：三個點（或更多點，用最小平方）求仿射轉換，並檢查合不合理。

pixel（x 向右、y 向下）→ µm（x 向右、y 向上）。照片沒有鏡像時，行列式是負的（因為 pixel 的 y 向下）。
"""
from __future__ import annotations

import math

import numpy as np


class Affine:
    """µm = A @ [px, py, 1]"""

    def __init__(self, M):
        self.M = np.asarray(M, float).reshape(2, 3)

    @classmethod
    def identity_flip(cls, scale=1.0, height=0.0):
        """還沒對位時：1 pixel = scale µm，y 翻過來（照片看起來是正的）。"""
        return cls([[scale, 0, 0], [0, -scale, height * scale]])

    @classmethod
    def solve(cls, px, um):
        px = np.asarray(px, float).reshape(-1, 2)
        um = np.asarray(um, float).reshape(-1, 2)
        if len(px) < 3 or len(px) != len(um):
            raise ValueError("至少要三個點（照片上的位置和設計圖座標要一樣多）")
        A = np.c_[px, np.ones(len(px))]
        if np.linalg.matrix_rank(A) < 3:
            raise ValueError("三個點不能在同一條直線上（請換一個點）")
        M, *_ = np.linalg.lstsq(A, um, rcond=None)
        return cls(M.T)

    def __call__(self, px):
        p = np.asarray(px, float)
        one = p.reshape(-1, 2)
        q = one @ self.M[:, :2].T + self.M[:, 2]
        return q.reshape(p.shape)

    def inverse(self):
        L = self.M[:, :2]
        Li = np.linalg.inv(L)
        return Affine(np.c_[Li, -Li @ self.M[:, 2]])

    def then(self, other):
        """先套自己、再套 other。"""
        L = other.M[:, :2] @ self.M[:, :2]
        t = other.M[:, :2] @ self.M[:, 2] + other.M[:, 2]
        return Affine(np.c_[L, t])

    def to_list(self):
        return [[float(v) for v in r] for r in self.M]

    # -------------------------------------------------------------- 檢查
    def info(self):
        L = self.M[:, :2]
        sx = float(np.linalg.norm(L[:, 0]))      # µm / pixel（沿著照片 x）
        sy = float(np.linalg.norm(L[:, 1]))
        det = float(np.linalg.det(L))
        mirrored = det > 0                         # pixel y 向下：正常是負的
        # 照片 x 軸在設計圖裡的角度
        ang = math.degrees(math.atan2(L[1, 0], L[0, 0]))
        # 兩軸夾角偏離 90° 多少（歪斜）
        c = float(L[:, 0] @ L[:, 1] / (sx * sy)) if sx and sy else 0.0
        skew = 90.0 - math.degrees(math.acos(max(-1.0, min(1.0, abs(c)))))
        return {"um_per_px_x": sx, "um_per_px_y": sy, "nm_per_px": 500.0 * (sx + sy),
                "px_per_um": 2.0 / (sx + sy) if sx + sy else 0.0, "ratio": sx / sy if sy else 0.0,
                "angle": ang, "skew": skew, "mirrored": mirrored, "det": det}


def checks(aff, px=None, um=None, extra=None, scalebar=None):
    """回傳 [(等級, 訊息)]，等級：ok / warn / bad。
    extra：第四個點 ((px, py), (x, y))；scalebar：((p1, p2), 長度µm) —— 照片上比例尺的兩端與它代表的長度。"""
    inf = aff.info()
    out = []
    r = inf["ratio"]
    if abs(r - 1) <= 0.01:
        out.append(("ok", f"X / Y 比例 {r:.4f}（相差 {abs(r - 1) * 100:.2f}%）"))
    elif abs(r - 1) <= 0.03:
        out.append(("warn", f"X / Y 比例 {r:.4f}（相差 {abs(r - 1) * 100:.1f}%，照片可能有點變形，或某個點偏了）"))
    else:
        out.append(("bad", f"X / Y 比例 {r:.4f}（相差 {abs(r - 1) * 100:.1f}%）：通常是某個點點錯或座標打錯"))
    if inf["skew"] <= 0.5:
        out.append(("ok", f"兩軸夾角偏離 90° {inf['skew']:.2f}°"))
    elif inf["skew"] <= 2:
        out.append(("warn", f"兩軸夾角偏離 90° {inf['skew']:.2f}°（有點歪斜）"))
    else:
        out.append(("bad", f"兩軸夾角偏離 90° {inf['skew']:.1f}°：通常是某個點點錯"))
    out.append(("ok", f"每個 pixel = {inf['nm_per_px']:.1f} nm（{inf['px_per_um']:.3f} px/µm），照片旋轉 {inf['angle']:.2f}°"))
    if inf["mirrored"]:
        out.append(("warn", "照片是鏡像（左右或上下翻過）：如果照片本來就沒翻，代表座標的 x 或 y 方向打反了"))
    if px is not None and um is not None and len(px) > 3:
        res = np.linalg.norm(aff(np.asarray(px, float)) - np.asarray(um, float), axis=1)
        out.append(("ok" if res.max() < 0.5 else "warn", f"{len(px)} 個點的最大誤差 {res.max():.3f} µm"))
    if extra is not None:
        (p, q) = extra
        d = float(np.linalg.norm(aff(np.asarray(p, float)) - np.asarray(q, float)))
        lvl = "ok" if d < 1.0 else ("warn" if d < 3.0 else "bad")
        out.append((lvl, f"第四個點：預測和輸入相差 {d:.3f} µm"))
    if scalebar is not None:
        (p1, p2), L = scalebar
        if L:
            d = float(np.linalg.norm(aff(np.asarray(p2, float)) - aff(np.asarray(p1, float))))
            e = abs(d - L) / L
            lvl = "ok" if e < 0.02 else ("warn" if e < 0.05 else "bad")
            out.append((lvl, f"比例尺：量到 {d:.2f} µm、標示 {L:g} µm（相差 {e * 100:.1f}%）"))
    return out


def worst(levels):
    order = {"ok": 0, "warn": 1, "bad": 2}
    return max((order.get(l, 0) for l, _ in levels), default=0)
