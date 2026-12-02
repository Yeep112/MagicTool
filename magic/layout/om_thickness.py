"""用 OM 照片的顏色估 flake 厚度（實驗室自己的校正）。

光學對比 C = (I_flake − I_基板) / I_基板，R、G、B 各一個（hBN 在 SiO2 上幾十層以內對比和層數大致成正比；
厚的 hBN 顏色會循環，所以用三個顏色一起比，不只看一個）。
校正點 = 同一片 flake 的 OM 對比 + AFM 量到的厚度；估計 = 對比空間裡最接近的幾個校正點，依距離加權平均。
‧ 同一台顯微鏡、同一個物鏡、同樣的光源和相機設定、同樣厚度的 SiO2 才比得了（校正點會記下這些）。
‧ 校正檔放在使用者資料夾（om_thickness.json），整個實驗室可以共用同一份（複製過去）。
"""
from __future__ import annotations

import json
import os
import time

import numpy as np

FILE = "om_thickness.json"


def path():
    from ..core.settings import data_dir
    return os.path.join(str(data_dir()), FILE)


def load(p=None):
    try:
        with open(p or path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("points"), list) else {"points": []}
    except (OSError, ValueError):
        return {"points": []}


def save(d, p=None):
    p = p or path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def contrast(img, flake_mask, sub_mask):
    """img (H, W, 3) 0–255；回傳 (C_R, C_G, C_B) 與基板顏色。"""
    img = np.asarray(img, float)
    if img.ndim == 2:
        img = np.repeat(img[..., None], 3, axis=2)
    f = np.asarray(flake_mask, bool)
    s = np.asarray(sub_mask, bool)
    if f.sum() < 5 or s.sum() < 5:
        raise ValueError("flake 或旁邊的基板太小（至少要幾個 pixel）")
    If = np.median(img[f][:, :3], axis=0)
    Is = np.median(img[s][:, :3], axis=0)
    Is = np.where(Is > 1e-6, Is, 1e-6)
    return tuple(float(v) for v in (If - Is) / Is), tuple(float(v) for v in Is)


def masks_for(pts_px, shape, others_px=(), ring=(4, 25)):
    """flake 多邊形（照片 pixel）→ flake 內縮一點的遮罩、外面一圈基板（扣掉其他 flake）的遮罩。"""
    from scipy import ndimage
    from .flakes import rasterize
    m = rasterize([np.asarray(pts_px, float)], shape)
    inner = ndimage.binary_erosion(m, iterations=2) if m.sum() > 50 else m
    grow1 = ndimage.binary_dilation(m, iterations=ring[0])
    grow2 = ndimage.binary_dilation(m, iterations=ring[1])
    sub = grow2 & ~grow1
    if others_px:
        oth = rasterize([np.asarray(o, float) for o in others_px], shape)
        sub &= ~ndimage.binary_dilation(oth, iterations=ring[0])
    return inner, sub


def add_point(d, material, t_nm, c, setup="", source="", sub_rgb=None):
    d.setdefault("points", []).append({"material": material, "t_nm": float(t_nm), "C": [float(v) for v in c],
                                       "setup": setup, "source": source, "sub": list(sub_rgb or []),
                                       "time": time.strftime("%Y-%m-%d %H:%M")})
    return d


def estimate(d, material, c, setup=None, k=3):
    """回傳 dict(ok, t_nm, spread, n, near=[(t, 距離)], note)。"""
    pts = [p for p in d.get("points", []) if p.get("material") == material and (not setup or p.get("setup") == setup)]
    if not pts and setup:
        pts = [p for p in d.get("points", []) if p.get("material") == material]
    if len(pts) < 2:
        return dict(ok=False, n=len(pts), note=f"「{material}」的校正點不到 2 個：先用幾片 AFM 量過的 flake 加校正點")
    C = np.array([p["C"] for p in pts], float)
    T = np.array([p["t_nm"] for p in pts], float)
    c = np.asarray(c, float)
    dist = np.sqrt(((C - c) ** 2).sum(axis=1))
    o = np.argsort(dist)[:max(2, min(k, len(pts)))]
    # 最近的兩個校正點連成一段，把量到的對比投影上去內插（對比和厚度大致是一段一段的直線）
    c1, c2 = C[o[0]], C[o[1]]
    seg = c2 - c1
    lam = float(np.clip(np.dot(c - c1, seg) / max(np.dot(seg, seg), 1e-12), 0.0, 1.0))
    t = float(T[o[0]] + lam * (T[o[1]] - T[o[0]]))
    off = float(np.linalg.norm(c - (c1 + lam * seg)))           # 離這段線多遠（越遠越不可靠）
    spread = float(abs(T[o[1]] - T[o[0]]) * min(1.0, off / max(np.linalg.norm(seg), 1e-6)))
    scale = float(np.median(np.abs(np.diff(np.sort(C[:, 1]))))) if len(pts) > 2 else 0.05
    far = dist[o[0]] > 4 * max(scale, 0.01) and (lam in (0.0, 1.0))
    note = "超出校正範圍（比最厚或最薄的校正點還要外面）：結果只當參考，請加更多校正點" if far else ""
    return dict(ok=True, t_nm=t, spread=spread, n=len(pts), near=[(float(T[i]), float(dist[i])) for i in o],
                note=note)
