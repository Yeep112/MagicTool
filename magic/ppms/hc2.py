"""PPMS：上臨界磁場 Hc2(T) 相圖 + GL 擬合（相干長度 ξ、超導層厚度 d、WHH 估 Hc2(0)）。"""
import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import transport as TR
from ..core.columns import resolve
from ..core.registry import P, Result, analysis

SOURCES = ["R–T（每條在不同磁場）", "R–H（每條在不同溫度）"]
CRITERIA = ["50% Rn", "90% Rn", "10% Rn"]
ORIENT = ["垂直（H ⊥ 面）", "平行（H ∥ 面）"]


def _compute(items, p, progress):
    pts, curves, warns = [], [], []
    frac = float(p["criterion"].split("%")[0]) / 100
    by_rt = p["source"] == SOURCES[0]
    for k, it in enumerate(items):
        df = it.data.df
        try:
            tc = resolve(df, p["T"], warn=warns.append)
            hc = resolve(df, p["H"], warn=warns.append)
            rc = resolve(df, p["R"], warn=warns.append)
        except Exception as e:
            warns.append(f"{it.label}：{e}")
            continue
        T = df[tc].to_numpy(float, na_value=np.nan)
        H = df[hc].to_numpy(float, na_value=np.nan)
        H_T = H / TR.OE_PER_T if "oe" in hc.lower() else H
        R = df[rc].to_numpy(float, na_value=np.nan)
        key, tol, var = (H_T, max(p["tol_H"], 1e-6), T) if by_rt else (T, max(p["tol_T"], 1e-6), H_T)
        groups = TR.group_by(key, tol)
        if len(groups) < 1:
            warns.append(f"{it.label}：分不出不同的{'磁場' if by_rt else '溫度'}")
        for val, idx in groups:
            if idx.size < 8:
                continue
            x, y = var[idx], R[idx]
            if not by_rt:
                x = np.abs(x)                                  # R–H：正負磁場一起
            rn = TR.normal_value(x, y)
            xc = TR.crossing(x, y, frac * rn) if np.isfinite(rn) else np.nan
            curves.append(dict(item=it, val=val, x=x, y=y, rn=rn, xc=xc))
            if np.isfinite(xc):
                pts.append((xc, abs(val)) if by_rt else (val, xc))
        progress(k + 1, len(items), it.label)
    pts.sort()
    return dict(pts=pts, curves=curves, warns=warns)


@analysis("PPMS", "Hc2(T) 相圖與 GL 擬合", group="參數萃取", icon="Hc2", order=30,
          params=[
              P("source", "資料是", SOURCES[0], choices=SOURCES,
                tip="R–T：每條曲線在固定磁場（磁場欄位每一段是常數）；R–H：每條在固定溫度"),
              P("T", "溫度欄位", "Temperature (K)", kind="column"),
              P("H", "磁場欄位", "Magnetic Field (Oe)", kind="column"),
              P("R", "電阻欄位", "Bridge 1 Resistance (Ohms)", kind="column"),
              P("criterion", "Hc2 的標準", CRITERIA[0], choices=CRITERIA,
                tip="電阻降到正常態 Rn 的這個比例（論文常用 50% 或 90%；要在方法裡寫清楚）"),
              P("orient", "磁場方向", ORIENT[0], choices=ORIENT,
                tip="垂直：Hc2 對 T 是直線 → ξ(0)；平行（2D 薄膜）：Hc2² 對 T 是直線 → 配合 ξ(0) 算超導層厚度 d"),
              P("xi_nm", "ξ(0) (nm)（平行場算 d 用）", None, kind="optfloat",
                tip="先用垂直場的資料算出 ξ(0) 填這裡；空白 = 不算 d"),
              P("tol_H", "同一磁場的容許差 (T)", 0.005, adv=True),
              P("tol_T", "同一溫度的容許差 (K)", 0.05, adv=True),
          ],
          compute=_compute,
          help="每條 R–T（不同磁場）或 R–H（不同溫度）找電阻降到 50% / 90% Rn 的點，畫成 Hc2(T) 相圖。"
               "垂直場用 GL 直線 Hc2 = Φ0/(2πξ²)(1 − T/Tc) 擬合 → 相干長度 ξ(0)，並用 WHH 估 Hc2(0) ≈ 0.69·Tc·|dHc2/dT|；"
               "平行場（2D 薄膜）Hc2² ∝ (1 − T/Tc)，配合 ξ(0) 算超導層厚度 d。")
def ppms_hc2(fig, items, p, data=None):
    d = data or {"pts": [], "curves": [], "warns": []}
    ax1 = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    cmap = __import__("matplotlib").colormaps["viridis"]
    cs = d["curves"]
    vals = [c["val"] for c in cs] or [0.0]
    lo, hi = min(vals), max(vals)
    by_rt = p["source"] == SOURCES[0]
    for c in cs:
        col = cmap(0.0 if hi == lo else (c["val"] - lo) / (hi - lo))
        o = np.argsort(c["x"])
        lab = f"{c['val']:.3g} T" if by_rt else f"{c['val']:.3g} K"
        ax1.plot(c["x"][o], c["y"][o], "-", color=col, lw=1.1, label=lab)
        if np.isfinite(c["xc"]):
            ax1.plot([c["xc"]], [float(p["criterion"].split("%")[0]) / 100 * c["rn"]], "o", color=col, mec="k",
                     ms=5, gid="nohover")
    ax1.set_xlabel("Temperature (K)" if by_rt else "|B| (T)")
    ax1.set_ylabel("R (Ω)")
    ax1.set_title(f"{'R–T' if by_rt else 'R–H'}（● = {p['criterion']}）")
    if 0 < len(cs) <= 12:
        qd.legend_on_top(ax1, len(cs), min(4, len(cs)))         # v0.104：不要蓋到曲線和記號
    pts = np.array(d["pts"], float).reshape(-1, 2)
    orient = "垂直" if p["orient"] == ORIENT[0] else "平行"
    lines, card = [], []
    fit = TR.gl_fit(pts[:, 0], pts[:, 1], orient) if pts.shape[0] >= 2 else dict(ok=False, note="點太少（至少 2 個）")
    ax2.plot(pts[:, 0], pts[:, 1], "o", color="#2563eb", ms=6, label=f"Hc2（{p['criterion']}）")
    if fit["ok"]:
        tt = np.linspace(0, fit["Tc"], 100)
        ax2.plot(tt, fit["model"](tt), "--", color="#e4572e", lw=1.2, label="GL 擬合")
        lines.append(f"Tc(H = 0)（外插）= {fit['Tc']:.4g} K")
        card.append(("Tc(0)", f"{fit['Tc']:.4g} K", "GL 外插"))
        if orient == "垂直":
            lines.append(f"ξ(0) = {fit['xi_nm']:.4g} nm　dHc2/dT = {fit['slope']:.4g} T/K　"
                         f"Hc2(0)（WHH 0.69·Tc·|dHc2/dT|）≈ {fit['H0_whh']:.4g} T")
            card += [("ξ(0)", f"{fit['xi_nm']:.3g} nm", ""), ("Hc2(0)", f"{fit['H0_whh']:.3g} T", "WHH")]
        else:
            dn = TR.d_from_parallel(fit["c"], p["xi_nm"])
            lines.append(f"Hc2∥² = {fit['c']:.4g} T² ×(1 − T/Tc)" + (f"　→ 超導層厚度 d = {dn:.4g} nm（ξ(0) = {p['xi_nm']:g} nm）"
                                                                  if np.isfinite(dn) else "　（填 ξ(0) 才能算 d）"))
            if np.isfinite(dn):
                card.append(("d", f"{dn:.3g} nm", "平行場"))
    else:
        lines.append(f"GL 擬合：{fit['note']}")
    ax2.set_xlim(left=0)
    ax2.set_ylim(bottom=0)
    ax2.set_xlabel("Temperature (K)")
    ax2.set_ylabel("μ0Hc2 (T)")
    ax2.set_title(f"Hc2(T) 相圖（{orient}）")
    if ax2.lines:
        qd.legend(ax2, fontsize=8)
    lines += ["", "每一點：" + "；".join(f"{t:.3g} K, {h:.3g} T" for t, h in d["pts"][:30])]
    table = pd.DataFrame([{"T (K)": t, "μ0Hc2 (T)": h} for t, h in d["pts"]])
    summary = {"points": d["pts"], **({k: fit[k] for k in ("Tc", "xi_nm", "H0_whh", "slope", "c") if k in fit})}
    return Result(text="\n".join(lines), tables={"Hc2": table}, summary=summary, warnings=d["warns"], card=card)
