"""配方速率總表：每一列一個配方（機台、氣體、功率、壓力…都一樣），每一欄一種材料（加上一起量的 SiO2），
格子 = 最近幾筆的平均蝕刻率、筆數、最近一筆的日期，和製程穩定度（管制圖規則：最近一筆有沒有異常）。
點格子看那幾筆的歷史和管制圖（gui/etch_rates.py）。不碰 Tk。
"""
from __future__ import annotations

import numpy as np
from ..core.lazy import pd

from ._common import R_MAT, R_SIO2, SIG, recipe_groups, recipe_label
from .control import RULES, _order, control_limits, we_rules

SIO2 = "SiO2"


def _recipe_name(row):
    """配方名稱（不含材料）：「ICP-RIE｜SF6 40｜RF 30W｜10 mTorr」。"""
    lab = recipe_label(row)
    mat = str(row.get("Material", "")).strip()
    parts = lab.split("｜")
    if mat and parts and parts[0] == mat:
        parts = parts[1:]
    return "｜".join(parts) or "（沒有條件）"


def _usable(df, col):
    through = df["Etched through"].to_numpy(bool) if "Etched through" in df else np.zeros(len(df), bool)
    v = df[col].to_numpy(float) if col in df else np.full(len(df), np.nan)
    return df[~through & np.isfinite(v)]


def cell_stats(sub, col, recent=5):
    """一格：sub = 這個配方、這種材料的紀錄。回傳 dict(value, sd, n, last, last_date, status, flags, ids, y, center, sigma)。"""
    sub = sub.iloc[_order(sub)]
    y = sub[col].to_numpy(float)
    ids = [int(v) for v in sub["#"]] if "#" in sub else list(range(1, len(sub) + 1))
    c, s = control_limits(y)
    flags = we_rules(y, c, s)
    tail = y[-int(recent):] if recent and recent > 0 else y
    dates = sub["DateTime_parsed"] if "DateTime_parsed" in sub else pd.Series([pd.NaT] * len(sub))
    last_date = dates.iloc[-1] if len(dates) else pd.NaT
    widths = sorted({round(float(w), 1) for w in sub.get("Line width (nm)", pd.Series(dtype=float)).to_numpy(float)
                     if np.isfinite(w)})
    status = "few" if y.size < 3 else ("warn" if flags and flags[-1] else "ok")
    return {"value": float(np.mean(tail)) if tail.size else np.nan,
            "sd": float(np.std(tail, ddof=1)) if tail.size > 1 else np.nan,
            "n": int(y.size), "n_avg": int(tail.size), "last": float(y[-1]) if y.size else np.nan,
            "last_date": None if pd.isna(last_date) else pd.Timestamp(last_date).strftime("%Y-%m-%d"),
            "status": status, "flags": [sorted(f) for f in flags], "ids": ids, "y": y, "center": c, "sigma": s,
            "widths": widths, "sig": sub[SIG[col]].to_numpy(float) if SIG[col] in sub else np.full(y.size, np.nan),
            "dates": [None if pd.isna(d) else pd.Timestamp(d).strftime("%Y-%m-%d") for d in dates]}


def _through(df):
    return df["Etched through"].to_numpy(bool) if "Etched through" in df else np.zeros(len(df), bool)


def estimate_true_rate(row):
    """v0.63：蝕穿的那一筆，用原始輸入重算一次 → 估計真正的蝕刻率（蝕穿後往下吃的 SiO2 推回第幾秒穿）。算不出來 → None。"""
    from . import store
    inp, res = store.record_result(row)                  # 算不出來：(None, 原因文字)
    return float(res.r_mat_est) if inp is not None and res.r_mat_est else None


def bound_cell(sub, col):
    """v0.63「只有下限」的格子：這個配方、這種材料只有蝕穿的紀錄（速率只知道 ≥ T / t）。
    value = 最大的下限；est = 用 SiO2 推回來的估計（中位數，有的才算）；提醒補一筆沒蝕穿的量測。"""
    sub = sub.iloc[_order(sub)]
    y = sub[col].to_numpy(float) if col in sub else np.full(len(sub), np.nan)
    ok = np.isfinite(y)
    sub, y = sub[ok], y[ok]
    if not len(sub):
        return None
    each = [estimate_true_rate(r) for _, r in sub.iterrows()]               # 每一筆各自的估計（算不出來 = None）
    each = [e if e and np.isfinite(e) else None for e in each]
    ests = [e for e in each if e is not None]
    dates = sub["DateTime_parsed"] if "DateTime_parsed" in sub else pd.Series([pd.NaT] * len(sub))
    last_date = dates.iloc[-1] if len(dates) else pd.NaT
    ids = [int(v) for v in sub["#"]] if "#" in sub else list(range(1, len(sub) + 1))
    return {"value": float(np.max(y)), "sd": np.nan, "n": int(y.size), "n_avg": int(y.size), "last": float(y[-1]),
            "last_date": None if pd.isna(last_date) else pd.Timestamp(last_date).strftime("%Y-%m-%d"),
            "status": "bound", "flags": [[] for _ in y], "ids": ids, "y": y, "center": np.nan, "sigma": np.nan,
            "widths": [], "sig": np.full(y.size, np.nan), "est": float(np.median(ests)) if ests else None,
            "n_est": len(ests), "ests": each,
            "spread": (max(ests) - min(ests)) / float(np.median(ests)) if len(ests) > 1 else None,
            "dates": [None if pd.isna(d) else pd.Timestamp(d).strftime("%Y-%m-%d") for d in dates]}


def table(df, recent=5):
    """→ dict(rows=[配方名稱], cols=[材料…, SiO2], cells={(配方, 材料): cell_stats})。"""
    out = {"rows": [], "cols": [], "cells": {}, "recent": recent}
    if df is None or len(df) == 0:
        return out
    mats = [m for m in dict.fromkeys(str(v).strip() for v in df.get("Material", pd.Series(dtype=str))) if m]
    has_sio2 = R_SIO2 in df and np.isfinite(df[R_SIO2].to_numpy(float)).any()
    out["cols"] = mats + ([SIO2] if has_sio2 else [])
    for _, mask in recipe_groups(df, exclude=("Material",)):
        g = df[mask]
        name = _recipe_name(g.iloc[0])
        k = 2
        while name in out["rows"]:                      # 名稱一樣但條件不同（例如流量）：加編號
            name = f"{_recipe_name(g.iloc[0])}（{k}）"
            k += 1
        any_cell = False
        for m in mats:
            gm = g[g["Material"].astype(str).str.strip() == m] if "Material" in g else g.iloc[:0]
            sub = _usable(gm, R_MAT)
            if len(sub):
                out["cells"][(name, m)] = cell_stats(sub, R_MAT, recent)
                any_cell = True
            elif len(gm) and _through(gm).any():          # v0.63：只有蝕穿的紀錄 → 「≥ 下限（估計約…）」，提醒補量
                bc = bound_cell(gm[_through(gm)], R_MAT)
                if bc is not None:
                    out["cells"][(name, m)] = bc
                    any_cell = True
        if has_sio2:
            sub = _usable(g, R_SIO2)
            if len(sub):
                out["cells"][(name, SIO2)] = cell_stats(sub, R_SIO2, recent)
                any_cell = True
        if any_cell:
            out["rows"].append(name)
    return out


def cell_text(c, digits=3):
    if not c:
        return ""
    if c["status"] == "bound":                        # 只有蝕穿的紀錄：只知道下限
        est = f"，估約 {c['est']:.{digits}g}" if c.get("est") else ""
        return f"≥ {c['value']:.{digits}g}（{c['n']}，只有下限{est}）"
    mark = {"ok": "", "warn": " ⚠", "few": ""}[c["status"]]
    return f"{c['value']:.{digits}g}{mark}（{c['n']}）"


def cell_detail(c):
    """點格子時的說明（一段文字）。"""
    if not c:
        return ""
    if c["status"] == "bound":
        lines = [f"這個配方的 {c['n']} 筆都蝕穿了：蝕刻率只知道下限 ≥ {c['value']:.4g} nm/s（T / t）"]
        if c.get("est"):
            lines.append(f"用蝕穿後往下吃的 SiO2 推回第幾秒穿，估計真正的約 {c['est']:.4g} nm/s"
                         f"（{c['n_est']} 筆算得出來，取中位數；只是估計）")
            lines.append("每一筆各自的估計：" + "、".join(
                f"#{i} {e:.3g}" if e else f"#{i} 算不出來" for i, e in zip(c["ids"], c.get("ests") or [])))
            sp = c.get("spread")
            if sp is not None:
                lines.append(f"估計穩不穩：最大和最小差 {sp * 100:.0f}%"
                             + ("（差不多，估計可以參考）" if sp <= 0.2 else
                                "（差很多：底下 SiO2 吃的速度可能和量到的不一樣，或量的位置不同；估計只能當參考）"))
            lines.append("假設：材料底下的 SiO2 吃得和量到的 r_SiO2 一樣快")
        else:
            lines.append("算不出估計值（要有 SiO2 蝕刻率、而且量到的深度比材料厚）")
        lines.append("建議：縮短時間再做一筆沒蝕穿的量測，才有真正的蝕刻率"
                     + (f"（照估計，{c['est']:.3g} nm/s 的話，要比 T / {c['est']:.3g} 秒短）" if c.get("est") else ""))
        return "\n".join(lines)
    lines = [f"最近 {c['n_avg']} 筆平均 {c['value']:.4g} nm/s" + (f" ± {c['sd']:.2g}（標準差）" if np.isfinite(c["sd"]) else "")
             + f"；全部 {c['n']} 筆，最近一筆 {c['last']:.4g} nm/s" + (f"（{c['last_date']}）" if c["last_date"] else "")]
    if np.isfinite(c["center"]) and np.isfinite(c["sigma"]):
        lines.append(f"管制圖：中心 {c['center']:.4g}、σ {c['sigma']:.3g}，±3σ = {c['center'] - 3 * c['sigma']:.4g}"
                     f"–{c['center'] + 3 * c['sigma']:.4g} nm/s")
    bad = [(i, f) for i, f in zip(c["ids"], c["flags"]) if f]
    if bad:
        lines.append("要注意：" + "；".join(f"#{i} " + "、".join(RULES[r] for r in f) for i, f in bad[-3:]))
    elif c["status"] == "few":
        lines.append("紀錄少於 3 筆，還看不出穩不穩定")
    else:
        lines.append("最近一筆在管制界線內 ✓")
    if len(c["widths"]) > 1:
        lines.append(f"⚠ 混了 {len(c['widths'])} 種線寬（{', '.join(f'{w:g}' for w in c['widths'][:4])} nm）："
                     "窄的線蝕刻得比較慢，管制圖頁會分開看")
    return "\n".join(lines)


def to_frame(t):
    """整張表 → DataFrame（匯出用）。"""
    rows = []
    for r in t["rows"]:
        rec = {"配方": r}
        for c in t["cols"]:
            cell = t["cells"].get((r, c))
            rec[f"{c} (nm/s)"] = cell["value"] if cell else np.nan
            rec[f"{c} 筆數"] = cell["n"] if cell else 0
            rec[f"{c} 狀態"] = {"ok": "正常", "warn": "要注意", "few": "筆數少",
                               "bound": "只有下限"}[cell["status"]] if cell else ""
            if cell and cell["status"] == "bound":
                rec[f"{c} 估計 (nm/s)"] = cell.get("est") if cell.get("est") else np.nan
        rows.append(rec)
    return pd.DataFrame(rows)
