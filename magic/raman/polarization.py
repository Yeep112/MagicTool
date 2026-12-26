"""Raman 偏振：
  ‧ XX / XY 一對（平行、垂直偏振）：每個峰 I(XY) / I(XX) → A 模（面外，交叉偏振時消失）或 E 模（面內）
  ‧ 角度掃描（每個角度一個檔，檔名有角度）：每個峰的強度對角度擬合
        I(θ) = c0 + a2·cos 2(θ − θ2) + a4·cos 4(θ − θ4)
    → 主軸方向 θ2（例如黑磷的扶手椅方向）、異向比 I_max / I_min、二重還是四重對稱，畫成極座標圖。
"""
from __future__ import annotations

import re

import numpy as np
from ..core.lazy import pd

from ..core.registry import P, Result, analysis
from . import _common as C
from . import materials as M
from .material_peaks import PEAK_COLORS, material_params

MODES = ["自動（看檔名）", "XX / XY 一對", "角度掃描"]
_ANG = re.compile(r"(?<![0-9.])(-?\d{1,3}(?:\.\d+)?)\s*(?:deg|°|度|d(?![a-z]))", re.I)
_ANG2 = re.compile(r"(?:pol|ang|angle|theta|hwp|θ)[_\-\s]?(-?\d{1,3}(?:\.\d+)?)", re.I)


def angle_of(name):
    """檔名裡的角度（30deg、30°、30度、pol30、angle_30）；找不到 → None。"""
    base = re.sub(r"\.[A-Za-z0-9]+$", "", str(name))
    for rx in (_ANG, _ANG2):
        m = rx.findall(base)
        if m:
            return float(m[-1])
    return None


def pol_of(name):
    """XX（平行）/ XY（垂直）；看不出來 → None。"""
    n = str(name).lower()
    if re.search(r"(?<![a-z])(xy|yx|cross|perp|vh|hv)(?![a-z])|垂直|交叉", n):
        return "XY"
    if re.search(r"(?<![a-z])(xx|yy|para|parallel|vv|hh)(?![a-z])|平行", n):
        return "XX"
    return None


def harmonics(theta_deg, I):
    """最小平方：I = c0 + c2 cos2θ + s2 sin2θ + c4 cos4θ + s4 sin4θ（角度少時只用二重）。"""
    th = np.radians(np.asarray(theta_deg, float))
    I = np.asarray(I, float)
    cols = [np.ones_like(th), np.cos(2 * th), np.sin(2 * th)]
    four = th.size >= 6
    if four:
        cols += [np.cos(4 * th), np.sin(4 * th)]
    A = np.stack(cols, axis=1)
    coef, *_ = np.linalg.lstsq(A, I, rcond=None)
    c0 = coef[0]
    a2 = float(np.hypot(coef[1], coef[2]))
    t2 = float(np.degrees(0.5 * np.arctan2(coef[2], coef[1]))) % 180
    a4 = float(np.hypot(coef[3], coef[4])) if four else 0.0
    t4 = float(np.degrees(0.25 * np.arctan2(coef[4], coef[3]))) % 90 if four else np.nan
    fit = A @ coef
    ss = float(np.sum((I - I.mean()) ** 2)) or 1.0
    r2 = 1 - float(np.sum((I - fit) ** 2)) / ss
    grid = np.linspace(0, 360, 361)
    g = np.radians(grid)
    G = [np.ones_like(g), np.cos(2 * g), np.sin(2 * g)] + ([np.cos(4 * g), np.sin(4 * g)] if four else [])
    curve = np.stack(G, axis=1) @ coef
    mx, mn = float(curve.max()), float(curve.min())
    return dict(c0=float(c0), a2=a2, theta2=t2, a4=a4, theta4=t4, r2=r2, curve=(grid, curve),
                ratio=mx / mn if mn > 0 else np.inf, sym="二重（cos²）" if a2 >= a4 else "四重")


def _compute(items, p, progress):
    m = M.get(p["material"])
    out = []
    for k, it in enumerate(items):
        x, y, _ = C.prep(it.data, p)
        fits, _ = M.fit_material(x, y, m, p.get("profile"), M.LASERS.get(p.get("laser")), also_si=False)
        out.append(dict(item=it, fits=fits, angle=angle_of(it.label), pol=pol_of(it.label), material=m))
        progress(k + 1, len(items), it.label)
    return out


@analysis("Raman", "偏振（XX / XY、角度）", group="批次比較", icon="∠", order=40,
          params=material_params("黑磷（BP）") + [
              P("mode", "資料是", MODES[0], choices=MODES,
                tip="自動：檔名有 XX / XY（或平行 / 垂直）→ 一對；檔名有角度（30deg、30°、pol30）→ 角度掃描"),
              P("use", "強度用", "面積", choices=["面積", "高度"]),
              P("step", "沒有角度的檔：每個差幾度", 15.0, adv=True, tip="檔名沒有角度時，照檔名順序當成 0、15、30…"),
              *C.prep_params()],
          compute=_compute,
          help="XX / XY：每個峰交叉偏振和平行偏振的強度比，比值接近 0 的是 A 模（面外振動，例如 MoS₂ 的 A1g）。"
               "角度掃描：每個峰的強度對偏振角度擬合 I(θ) = c0 + a2·cos2(θ−θ2) + a4·cos4(θ−θ4)，"
               "給出主軸方向（黑磷的扶手椅方向）、異向比、對稱性，畫成極座標圖。")
def raman_pol(fig, items, p, data=None):
    rows = data or []
    if not rows:
        return Result(text="沒有資料")
    m = rows[0]["material"]
    key = "area" if p.get("use") == "面積" else "height"
    names = [q["name"] for q in M.shifted(m, M.LASERS.get(p.get("laser")))]
    mode = p.get("mode") or MODES[0]
    pols = [r["pol"] for r in rows]
    if mode == MODES[0]:
        mode = MODES[1] if ("XX" in pols and "XY" in pols and len(rows) <= 4) else MODES[2]
    lines, warns, recs, card = [f"{p['material']}，{mode}，強度用{p.get('use')}"], [], [], []
    if mode == MODES[1]:
        xx = next((r for r in rows if r["pol"] == "XX"), None)
        xy = next((r for r in rows if r["pol"] == "XY"), None)
        if xx is None or xy is None:
            msg = "XX / XY 一對：要一個檔名有 XX（或平行）、一個有 XY（或垂直）"
            return Result(text=msg, warnings=[msg])
        ax = fig.add_subplot(1, 1, 1)
        vals, labels, cols = [], [], []
        for j, nm in enumerate(names):
            a, b = xx["fits"].get(nm), xy["fits"].get(nm)
            if not (a and a["ok"]):
                continue
            r = (b[key] / a[key]) if (b and b["ok"] and a[key] > 0) else 0.0
            kind = "A（面外，交叉時消失）" if r < 0.25 else ("E（面內）" if r > 0.6 else "混合 / 看不清楚")
            lines.append(f"  {nm}：I(XY)/I(XX) = {r:.2f} → {kind}")
            recs.append({"峰": nm, "I(XX)": a[key], "I(XY)": b[key] if b and b["ok"] else 0.0, "XY/XX": r, "判斷": kind})
            vals.append(r)
            labels.append(nm)
            cols.append(PEAK_COLORS[j % len(PEAK_COLORS)])
            card.append((nm, f"{r:.2f}", kind.split("（")[0]))
        ax.bar(range(len(vals)), vals, color=cols)
        ax.axhline(0.25, color="#9ca3af", ls=":", lw=0.8)
        ax.set_xticks(range(len(vals)))
        ax.set_xticklabels(labels)
        ax.set_ylabel("I(XY) / I(XX)")
        ax.set_title("交叉 / 平行偏振的強度比（< 0.25 → A 模）")
        return Result(text="\n".join(lines), tables={"xx_xy": pd.DataFrame(recs)}, summary={"rows": recs},
                      warnings=warns, card=card[:6])
    # ---- 角度掃描
    angs = [r["angle"] for r in rows]
    if any(a is None for a in angs):
        step = float(p.get("step") or 15.0)
        order = sorted(range(len(rows)), key=lambda i: rows[i]["item"].label)
        angs = [0.0] * len(rows)
        for k, i in enumerate(order):
            angs[i] = k * step
        warns.append(f"有檔名看不出角度：照檔名順序當成每 {step:g}° 一個")
    angs = np.asarray(angs, float)
    if np.unique(angs).size < 3:
        msg = "角度掃描至少要 3 個不同的角度"
        return Result(text=msg, warnings=[msg])
    axp = fig.add_subplot(1, 2, 1, projection="polar")
    axl = fig.add_subplot(1, 2, 2)
    o = np.argsort(angs)
    summ = []
    for j, nm in enumerate(names):
        I = np.array([r["fits"].get(nm, {}).get(key, np.nan) if r["fits"].get(nm, {}).get("ok") else np.nan
                      for r in rows], float)
        ok = np.isfinite(I)
        if ok.sum() < 3:
            lines.append(f"  {nm}：看得到的角度不到 3 個")
            continue
        h = harmonics(angs[ok], I[ok])
        col = PEAK_COLORS[j % len(PEAK_COLORS)]
        norm = np.nanmax(I) or 1.0
        g, cv = h["curve"]
        axp.plot(np.radians(g), cv / norm, color=col, lw=1.2, label=nm)
        aa = np.concatenate([angs[ok], angs[ok] + 180])
        ii = np.concatenate([I[ok], I[ok]]) / norm
        axp.plot(np.radians(aa), ii, "o", color=col, ms=4)
        axl.plot(angs[o], I[o] / norm, "o-", color=col, label=nm, ms=4)
        txt = (f"  {nm}：{h['sym']}；主軸 θ = {h['theta2']:.1f}°；異向比 I_max/I_min = "
               + (f"{h['ratio']:.2f}" if np.isfinite(h["ratio"]) else "∞") + f"；R² = {h['r2']:.3f}")
        if h["a4"] > h["a2"]:
            txt += f"（四重的方向 {h['theta4']:.1f}°）"
        lines.append(txt)
        rec = {"峰": nm, "對稱": h["sym"], "θ2 (°)": h["theta2"], "異向比": h["ratio"], "a2/c0": h["a2"] / h["c0"]
               if h["c0"] else np.nan, "a4/c0": h["a4"] / h["c0"] if h["c0"] else np.nan, "R²": h["r2"]}
        recs.append(rec)
        summ.append(rec)
        if len(card) < 4:
            card.append((f"{nm} 主軸", f"{h['theta2']:.0f}°", f"異向比 {h['ratio']:.1f}" if np.isfinite(h["ratio"]) else ""))
    axp.set_title("強度對角度（正規化）", fontsize=9)
    axp.legend(fontsize=7, loc="lower left", bbox_to_anchor=(-0.15, -0.15))
    axl.set_xlabel("偏振角度 (°)")
    axl.set_ylabel("強度（正規化）")
    axl.set_title("每個角度的強度")
    from ..core import qd
    qd.legend(axl, fontsize=7)
    return Result(text="\n".join(lines), tables={"angles": pd.DataFrame(recs)}, summary={"rows": summ},
                  warnings=warns, card=card)
