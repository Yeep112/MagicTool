"""要避開的東西（外面的 flake、髒點）分級：依大小和離目標 flake 多遠。

  必須避開（must）：靠近目標 flake，或很大 → 建議路線離它至少「離其他 flake 的距離」（router 的 flake 圖層）
  盡量避開（soft）：中間的 → 建議路線盡量不要壓到（router 的 soft 圖層，和 marker 一樣），繞不過去還是可以經過
  不用避開（ignore）：太小（髒點）或太遠 → 建議路線不管它，走得比較直；設計規則檢查也不警告

每一片都可以手動改（f["avoid"] = must / soft / ignore；auto 或沒有 = 照門檻自動分）。不碰 Tk。
"""
from __future__ import annotations

import math

import numpy as np

from . import geom

DEFAULTS = {"min_area": 3.0,     # µm²：比這個小 → 不用避開（髒點、殘膠）
            "max_dist": 120.0,   # µm：離目標 flake 比這個遠 → 不用避開
            "near_dist": 40.0,   # µm：這個距離以內 → 必須避開
            "big_area": 150.0}   # µm²：這麼大的不管多遠（在 max_dist 以內）都必須避開
LEVELS = {"must": "必須避開", "soft": "盡量避開", "ignore": "不用避開"}
SHORT = {"must": "必須", "soft": "盡量", "ignore": "不用"}
COLORS = {"must": "#dc2626", "soft": "#f59e0b", "ignore": "#9ca3af"}
CHOICES = {"auto": "自動（照門檻）", "must": "必須避開", "soft": "盡量避開", "ignore": "不用避開"}


def params(p=None):
    out = dict(DEFAULTS)
    for k, v in (p or {}).items():
        if k in DEFAULTS:
            try:
                out[k] = max(0.0, float(v))
            except (TypeError, ValueError):
                pass
    return out


def classify(pts, target=None, p=None):
    """一片 → dict(level, why, area (µm²), dist (µm，到目標 flake 的邊；沒有目標 = None))。"""
    p = params(p)
    pts = np.asarray(pts, float)
    area = abs(float(geom.area(pts))) if len(pts) >= 3 else 0.0
    dist = None
    if target is not None and len(target) >= 3:
        dist = float(geom.poly_dist(pts, np.asarray(target, float)))
    if area < p["min_area"]:
        return {"level": "ignore", "why": f"太小（{area:.3g} < {p['min_area']:g} µm²）", "area": area, "dist": dist}
    if dist is not None and dist > p["max_dist"]:
        return {"level": "ignore", "why": f"太遠（{dist:.0f} > {p['max_dist']:g} µm）", "area": area, "dist": dist}
    if dist is None or dist <= p["near_dist"]:
        why = "還沒標目標 flake：先當成必須避開" if dist is None else f"離目標 flake {dist:.1f} µm（≤ {p['near_dist']:g}）"
        return {"level": "must", "why": why, "area": area, "dist": dist}
    if area >= p["big_area"]:
        return {"level": "must", "why": f"很大（{area:.0f} ≥ {p['big_area']:g} µm²）", "area": area, "dist": dist}
    return {"level": "soft", "why": f"離目標 flake {dist:.0f} µm、{area:.3g} µm²", "area": area, "dist": dist}


def grade(f, target=None, p=None):
    """一片外面的 flake：手動指定的優先，不然照門檻。→ classify 的結果 + manual。"""
    info = classify(f["pts"], target, p)
    man = f.get("avoid")
    if man in LEVELS:
        info = dict(info, level=man, why="手動指定：" + LEVELS[man])
    info["manual"] = man in LEVELS
    return info


def grade_all(flakes, target=None, p=None):
    """全部外面的 flake → {id: 分級}；和每一級幾片。"""
    out = {}
    count = {k: 0 for k in LEVELS}
    for f in flakes:
        if f.get("role") != "other":
            continue
        g = grade(f, target, p)
        out[f["id"]] = g
        count[g["level"]] += 1
    return out, count


def split(flakes, target=None, p=None):
    """建議路線用：(必須避開的多邊形, 盡量避開的多邊形)；不用避開的不放進去。"""
    must, soft = [], []
    for f in flakes:
        if f.get("role") != "other":
            continue
        lv = grade(f, target, p)["level"]
        if lv == "must":
            must.append(np.asarray(f["pts"], float))
        elif lv == "soft":
            soft.append(np.asarray(f["pts"], float))
    return must, soft


def summary(count):
    parts = [f"{LEVELS[k]} {count.get(k, 0)}" for k in LEVELS]
    return "、".join(parts)


def fmt_dist(d):
    return "—" if d is None or not math.isfinite(d) else f"{d:.0f} µm"
