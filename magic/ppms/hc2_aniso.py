"""PPMS：Hc2 異向性（同一個樣品 ⊥ 和 ∥ 兩組 Hc2(T) → 異向比 γ、ξ(0)、超導層厚度 d）。v0.73.0"""
import os
import re

import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import transport as TR
from ..core.registry import P, Result, analysis
from ..fab import gate as G
from . import hc2 as H

HOW = ["看檔名（perp / para、⊥ / ∥、oop / ip）", "檔名的磁場軸 + 平行板（y ⊥ 樣品）", "檔名的磁場軸 + 垂直板（z ⊥ 樣品）"]
_PERP = re.compile(r"(?i)(perp|⊥|oop|out[-_ ]?of[-_ ]?plane)")
_PARA = re.compile(r"(?i)(para(?!m)|∥|\bip\b|in[-_ ]?plane|_ip_|_par_)")


def orient_of(path, how):
    """一個檔是 "⊥"、"∥"，還是看不出來（""）。"""
    name = os.path.basename(str(path or ""))
    if how == HOW[0]:
        if _PERP.search(name):
            return "⊥"
        if _PARA.search(name):
            return "∥"
        return ""
    holder = "parallel" if how == HOW[1] else "vertical"
    return G.field_axis(holder, G.axis_from_name(name))


def _compute(items, p, progress):
    groups = {"⊥": [], "∥": []}
    warns = []
    for it in items:
        o = orient_of(it.path, p["how"])
        if o:
            groups[o].append(it)
        else:
            warns.append(f"{it.label}：看不出是 ⊥ 還是 ∥（檔名加 perp / para，或改「方向怎麼判斷」）")
    out = {}
    for o, its in groups.items():
        d = H._compute(its, p, progress) if its else {"pts": [], "curves": [], "warns": []}
        warns += d["warns"]
        out[o] = d
    return dict(perp=out["⊥"], para=out["∥"], warns=warns, n_perp=len(groups["⊥"]), n_para=len(groups["∥"]))


def gamma_curve(perp_fit, para_pts):
    """每個 ∥ 的點（T, H∥）配上 ⊥ 擬合在同溫度的 H⊥ → γ = H∥ / H⊥（H⊥ 太小的點不要，除出來會爆）。"""
    rows = []
    if not perp_fit.get("ok"):
        return rows
    hmax = max(float(perp_fit["model"](0.0)), 1e-12)
    for t, h in para_pts:
        hp = float(perp_fit["model"](t))
        if hp > 0.05 * hmax:
            rows.append((t, h / hp))
    return rows


@analysis("PPMS", "Hc2 異向性（⊥ 與 ∥）", group="參數萃取", icon="γ", order=32,
          params=[
              P("source", "資料是", H.SOURCES[0], choices=H.SOURCES,
                tip="R–T：每條曲線在固定磁場；R–H：每條在固定溫度（⊥ 和 ∥ 要用同一種）"),
              P("how", "方向怎麼判斷", HOW[0], choices=HOW,
                tip="檔名有 perp / para 就用第一個；檔名寫 By、Hz 這類磁場軸時，選這次用的樣品座"),
              P("T", "溫度欄位", "Temperature (K)", kind="column"),
              P("H", "磁場欄位", "Magnetic Field (Oe)", kind="column"),
              P("R", "電阻欄位", "Bridge 1 Resistance (Ohms)", kind="column"),
              P("criterion", "Hc2 的標準", H.CRITERIA[0], choices=H.CRITERIA),
              P("tol_H", "同一磁場的容許差 (T)", 0.005, adv=True),
              P("tol_T", "同一溫度的容許差 (K)", 0.05, adv=True),
          ],
          compute=_compute,
          help="同一個樣品磁場垂直（⊥）和平行（∥）各量一組，選在一起：⊥ 用 GL 直線擬合 → ξ(0)、Tc；∥ 用薄膜 Hc2∥² ∝ (1 − T/Tc) "
               "→ 配上 ⊥ 的 ξ(0) 算超導層厚度 d；每個 ∥ 的點除以同溫度的 Hc2⊥ → 異向比 γ(T)。")
def ppms_hc2_aniso(fig, items, p, data=None):
    d = data or {"perp": {"pts": []}, "para": {"pts": []}, "warns": [], "n_perp": 0, "n_para": 0}
    ax1 = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    lines, card, warns = [], [], list(d["warns"])
    fits = {}
    for key, o, col, orient in (("perp", "⊥", "#2563eb", "垂直"), ("para", "∥", "#e4572e", "平行")):
        pts = np.array(d[key]["pts"], float).reshape(-1, 2)
        if pts.shape[0]:
            ax1.plot(pts[:, 0], pts[:, 1], "o", color=col, ms=6, label=f"H{o}（{p['criterion']}）")
        f = TR.gl_fit(pts[:, 0], pts[:, 1], orient) if pts.shape[0] >= 2 else dict(ok=False, note="點太少（至少 2 個）")
        fits[key] = f
        if f["ok"]:
            tt = np.linspace(0, f["Tc"], 120)
            ax1.plot(tt, f["model"](tt), "--", color=col, lw=1.1, gid="nohover")
        elif pts.shape[0] or d[f"n_{key}"]:
            warns.append(f"{o}：{f['note']}")
    if not d["n_perp"] or not d["n_para"]:
        warns.append("要同時選 ⊥ 和 ∥ 的檔案才算得出異向性（現在 ⊥ %d 個、∥ %d 個）" % (d["n_perp"], d["n_para"]))
    fp, fq = fits["perp"], fits["para"]
    if fp["ok"]:
        lines.append(f"⊥：Tc = {fp['Tc']:.4g} K、ξ(0) = {fp['xi_nm']:.4g} nm、Hc2⊥(0)（WHH）≈ {fp['H0_whh']:.4g} T")
        card += [("ξ(0)", f"{fp['xi_nm']:.3g} nm", "⊥ GL")]
    if fq["ok"]:
        lines.append(f"∥：Tc = {fq['Tc']:.4g} K、Hc2∥² = {fq['c']:.4g} T² ×(1 − T/Tc)")
    if fp["ok"] and fq["ok"]:
        dn = TR.d_from_parallel(fq["c"], fp["xi_nm"])
        if np.isfinite(dn):
            lines.append(f"超導層厚度 d = {dn:.4g} nm（√12·Φ0 / (2π·ξ(0)·√c)）")
            card.append(("d", f"{dn:.3g} nm", "∥ + ⊥"))
        if abs(fp["Tc"] - fq["Tc"]) > 0.1 * max(fp["Tc"], fq["Tc"]):
            warns.append(f"⊥ 和 ∥ 外插的 Tc 差很多（{fp['Tc']:.3g} / {fq['Tc']:.3g} K）：確認是同一個樣品、同一個準則")
    g = gamma_curve(fp, d["para"]["pts"])
    if g:
        gt, gv = np.array(g, float).T
        ax2.plot(gt, gv, "o-", color="#7c3aed", ms=6)
        k = int(np.argmin(gt))
        lines.append(f"異向比 γ = Hc2∥ / Hc2⊥：最低溫 {gt[k]:.3g} K 時 {gv[k]:.3g}；溫度越接近 Tc 越大是二維超導的特徵")
        card.append(("γ", f"{gv[k]:.3g}", f"{gt[k]:.3g} K"))
        ax2.set_xlabel("Temperature (K)")
        ax2.set_ylabel("γ = Hc2∥ / Hc2⊥")
        ax2.set_title("異向比")
        ax2.set_ylim(bottom=0)
    else:
        ax2.text(0.5, 0.5, "選同一個樣品 ⊥ 和 ∥ 的檔案\n就會畫異向比 γ(T)", ha="center", va="center",
                 transform=ax2.transAxes, color="#6b7280")
        ax2.set_axis_off()
    ax1.set_xlim(left=0)
    ax1.set_ylim(bottom=0)
    ax1.set_xlabel("Temperature (K)")
    ax1.set_ylabel("μ0Hc2 (T)")
    ax1.set_title("Hc2(T)：⊥（藍）與 ∥（橘）")
    if ax1.lines:
        qd.legend(ax1, fontsize=8)
    lines += ["", "∥ 用的是薄膜（二維）公式；樣品很厚時 Hc2∥ 對 T 會接近直線，這時 d 沒有意義，只看 γ。"]
    table = pd.DataFrame([{"方向": o, "T (K)": t, "μ0Hc2 (T)": h} for o, key in (("⊥", "perp"), ("∥", "para"))
                          for t, h in d[key]["pts"]])
    summary = {"gamma": g, **{f"perp_{k}": fp[k] for k in ("Tc", "xi_nm", "H0_whh") if k in fp},
               **{f"para_{k}": fq[k] for k in ("Tc", "c") if k in fq}}
    return Result(text="\n".join(lines), tables={"Hc2": table, "γ": pd.DataFrame(g, columns=["T (K)", "γ"])},
                  summary=summary, warnings=list(dict.fromkeys(warns)), card=card)
