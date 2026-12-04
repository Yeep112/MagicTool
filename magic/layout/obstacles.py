"""要避開的東西（外面的 flake、髒點）分級：依大小和離目標 flake 多遠。

  必須避開（must）：靠近目標 flake，或很大 → 建議路線離它至少「離其他 flake 的距離」（router 的 flake 圖層）
  盡量避開（soft）：中間的 → 建議路線盡量不要壓到（router 的 soft 圖層，和 marker 一樣），繞不過去還是可以經過
  不用避開（ignore）：太小（髒點）或太遠 → 建議路線不管它，走得比較直；設計規則檢查也不警告

很薄的（單層、少層石墨烯之類，比較不會造成短路）自動降一級：必須 → 盡量、盡量 → 不用。
厚度用 f["thickness"]（手動填的）或 f["om_t"]（OM 顏色估的，要有校正點）；都沒有時看 OM 對比 f["om_C"] 夠不夠淡。
每一片都可以手動改（f["avoid"] = must / soft / ignore；auto 或沒有 = 照門檻自動分）。不碰 Tk。
"""
from __future__ import annotations

import math

import numpy as np

from . import geom

DEFAULTS = {"min_area": 3.0,     # µm²：比這個小 → 不用避開（髒點、殘膠）
            "max_dist": 120.0,   # µm：離目標 flake 比這個遠 → 不用避開
            "near_dist": 40.0,   # µm：這個距離以內 → 必須避開
            "big_area": 150.0,   # µm²：這麼大的不管多遠（在 max_dist 以內）都必須避開
            "thin_down": 1.0,    # v0.27：很薄的降一級（1 = 開、0 = 關）
            "thin_nm": 1.0,      # nm：厚度（手動填的或 OM 顏色估的）≤ 這個 → 很薄（單層石墨烯約 0.34 nm）
            "thin_contrast": 0.08}   # 沒有厚度時：OM 對比（R、G、B 最大的那個）< 8 % → 很薄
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


def thin(f, p=None):
    """→ (是不是很薄, 說明)；沒有厚度也沒有對比 → (None, "")。"""
    p = params(p)
    t = f.get("thickness")
    src = "手動填的厚度"
    if t is None:
        t, src = f.get("om_t"), "OM 估的厚度"
    try:
        t = None if t is None else float(t)
    except (TypeError, ValueError):
        t = None
    if t is not None and math.isfinite(t):
        return t <= p["thin_nm"], f"{src} {t:.2g} nm"
    c = f.get("om_C")
    if c:
        try:
            m = max(abs(float(v)) for v in c)
        except (TypeError, ValueError):
            return None, ""
        return m < p["thin_contrast"], f"OM 對比 {m * 100:.0f} %"
    return None, ""


DOWN = {"must": "soft", "soft": "ignore", "ignore": "ignore"}


def grade(f, target=None, p=None):
    """一片外面的 flake：手動指定的優先，不然照門檻（很薄的降一級）。→ classify 的結果 + manual、thin。"""
    p = params(p)
    info = classify(f["pts"], target, p)
    is_thin, why = thin(f, p)
    info["thin"], info["thin_why"] = is_thin, why
    if is_thin and p["thin_down"] and info["level"] != "ignore":
        info = dict(info, level=DOWN[info["level"]], why=f"{info['why']}；很薄（{why}）→ 降一級")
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


def split3(flakes, target=None, p=None):
    """預覽用：(必須避開, 盡量避開, 不用避開) 的多邊形。"""
    out = {"must": [], "soft": [], "ignore": []}
    for f in flakes:
        if f.get("role") != "other":
            continue
        out[grade(f, target, p)["level"]].append(np.asarray(f["pts"], float))
    return out["must"], out["soft"], out["ignore"]


def route_vs(poly, polys):
    """一條路線（多邊形）和盡量避開的東西：→ dict(hits=[壓過的編號], near=(最近距離, 編號) 或 None)。"""
    hits, near = [], None
    if poly is None or len(poly) < 3:
        return {"hits": hits, "near": near}
    pb = geom.bbox(poly)
    for j, o in enumerate(polys):
        ob = geom.bbox(o)
        if ob[0] > pb[2] + 50 or pb[0] > ob[2] + 50 or ob[1] > pb[3] + 50 or pb[1] > ob[3] + 50:
            continue                                     # 離很遠：不用算
        d = float(geom.poly_dist(poly, o))
        if d <= 1e-9:
            hits.append(j)
        elif near is None or d < near[0]:
            near = (d, j)
    return {"hits": hits, "near": near}


def summary(count):
    parts = [f"{LEVELS[k]} {count.get(k, 0)}" for k in LEVELS]
    return "、".join(parts)


def fmt_dist(d):
    return "—" if d is None or not math.isfinite(d) else f"{d:.0f} µm"
