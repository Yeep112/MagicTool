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


DEFAULT_SETUP = "預設"


def _setup(p):
    return p.get("setup") or DEFAULT_SETUP


def setups(d):
    """校正檔裡有哪些顯微鏡設定（沒寫的算「預設」）。"""
    out = sorted({_setup(p) for p in d.get("points", [])})
    return out or [DEFAULT_SETUP]


def points_for(d, material, setup=None):
    """setup=None：全部；其他：只用那個顯微鏡設定的（不同顯微鏡的顏色不能混用）。"""
    return [p for p in d.get("points", []) if p.get("material") == material
            and (setup is None or _setup(p) == (setup or DEFAULT_SETUP))]


def estimate(d, material, c, setup=None, k=3):
    """回傳 dict(ok, t_nm, spread, n, near=[(t, 距離)], note)。"""
    pts = points_for(d, material, setup)
    if len(pts) < 2:
        where = f"在「{setup or DEFAULT_SETUP}」" if setup is not None else ""
        return dict(ok=False, n=len(pts), note=f"「{material}」{where}的校正點不到 2 個：先用幾片 AFM 量過的 flake 加校正點")
    C = np.array([p["C"] for p in pts], float)
    T = np.array([p["t_nm"] for p in pts], float)
    c = np.asarray(c, float)
    # 校正點依厚度連成折線（顏色隨厚度變化的軌跡），投影到最近的那一段內插
    tt, oo = _project_polyline(c[None, :], C, T)
    t, off = float(tt[0]), float(oo[0])
    dist = np.sqrt(((C - c) ** 2).sum(axis=1))
    o = np.argsort(dist)[:max(2, min(k, len(pts)))]
    oT = np.sort(T)
    steps = np.linalg.norm(np.diff(C[np.argsort(T)], axis=0), axis=1)
    seg = float(np.median(steps)) if steps.size else 1.0
    dT = float(np.median(np.diff(oT))) if oT.size > 1 else 1.0
    spread = float(dT * min(1.0, off / max(seg, 1e-6)))
    edge = t <= oT[0] + 1e-9 or t >= oT[-1] - 1e-9
    far = off > 1.5 * max(seg, 0.01) or (edge and off > 0.5 * max(seg, 0.01))
    note = "超出校正範圍（比最厚或最薄的校正點還要外面，或顏色離校正線很遠）：結果只當參考，請加更多校正點" if far else ""
    return dict(ok=True, t_nm=t, spread=spread, n=len(pts), near=[(float(T[i]), float(dist[i])) for i in o],
                note=note)


def _project_polyline(C, P, T):
    """校正點依厚度排好連成折線（顏色隨厚度走的軌跡），每一點投影到最近的那一段 → (厚度, 距離)。"""
    o = np.argsort(T)
    P, T = P[o], T[o]
    C = np.asarray(C, float).reshape(-1, P.shape[1])
    best_t = np.full(len(C), np.nan)
    best_d = np.full(len(C), np.inf)
    for i in range(len(P) - 1):
        c1, c2 = P[i], P[i + 1]
        seg = c2 - c1
        L2 = max(float(seg @ seg), 1e-12)
        lam = np.clip((C - c1) @ seg / L2, 0.0, 1.0)
        dist = np.linalg.norm(C - (c1 + lam[:, None] * seg), axis=1)
        t = T[i] + lam * (T[i + 1] - T[i])
        better = dist < best_d
        best_d[better], best_t[better] = dist[better], t[better]
    return best_t, best_d


def estimate_many(d, material, C, setup=None):
    """很多點（N × 3 的對比）一次估：投影到校正點連成的折線上。
    回傳 (厚度 N、離校正線的距離 N)；校正點不到 2 個 → (None, None)。"""
    pts = points_for(d, material, setup)
    if len(pts) < 2:
        return None, None
    P = np.array([p["C"] for p in pts], float)
    T = np.array([p["t_nm"] for p in pts], float)
    return _project_polyline(C, P, T)
