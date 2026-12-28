"""SQUID：Curie–Weiss 擬合 χ = C/(T − θ) + χ0（順磁、反鐵磁的 θ、有效磁矩 μ_eff）。"""
import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core.magnet import NORMS, curie_weiss, mu_eff, norm_params, normalize
from ..core.registry import P, Result, analysis
from ..core.units import in_range


def _compute(items, p, progress):
    out, warns = [], []
    q = dict(p)
    if q["norm"] in (NORMS[0], NORMS[1], NORMS[2]):            # 一定要是 χ
        q["norm"] = NORMS[3] if q["norm"] == NORMS[1] else (NORMS[4] if q["norm"] == NORMS[2] else None)
    for k, it in enumerate(items):
        try:
            xc, yc, T, M = qd.get_xy(it.data, p["x"], p["y"], warn=warns.append)
        except Exception as e:
            warns.append(f"{it.label}：{e}")
            continue
        if q["norm"]:
            chi, unit = normalize(it.data, M, q, warns.append)
        else:                                                     # 原始：χ = M / H（emu/Oe）
            _, _, _, H = qd.get_xy(it.data, p["x"], p["hcol"], warn=warns.append)
            with np.errstate(divide="ignore", invalid="ignore"):
                chi = np.where(np.abs(H) > 1e-9, M / H, np.nan)
            unit = "emu/Oe"
        m = in_range(T, p["T_fit"]) & np.isfinite(chi)
        fit = curie_weiss(T[m], chi[m], p["chi0"])
        out.append(dict(item=it, T=T, chi=chi, mask=m, fit=fit, unit=unit))
        progress(k + 1, len(items), it.label)
    return dict(rows=out, warns=warns)


def tendency(theta, err=float("nan")):
    """θ 的正負代表什麼；誤差比數值還大時正負都不確定，不下結論（v0.117.0：以前 −1.5 ± 19000 K 也會寫「反鐵磁傾向」）。"""
    if np.isfinite(err) and err > 1 and abs(theta) < 2 * err:
        return "誤差太大，看不出正負"
    return "反鐵磁傾向" if theta < -1 else ("鐵磁傾向" if theta > 1 else "接近 0")


@analysis("SQUID", "Curie–Weiss 擬合", group="參數萃取", icon="1/χ", order=50,
          params=[
              P("x", "溫度欄位", "Temperature (K)", kind="column"),
              P("y", "磁矩欄位", "Moment (emu)", kind="column"),
              P("T_fit", "擬合溫度範圍 (K)", "", kind="range",
                tip="只用順磁區（高溫、遠離轉變）的點；空白 = 全部"),
              P("chi0", "加上與溫度無關的 χ0", True, tip="核心抗磁、Pauli 順磁、樣品座的固定背景"),
              P("molar", "莫耳質量 (g/mol)", None, kind="optfloat",
                tip="有填（而且換算是每克）才算有效磁矩 μ_eff = √(8C) μ_B"),
              *norm_params(),
          ],
          compute=_compute,
          help="χ = M/H 對 T 擬合 χ = C/(T − θ) + χ0。θ < 0 偏向反鐵磁、θ > 0 偏向鐵磁交互作用；"
               "換算成每克並填莫耳質量時，算有效磁矩 μ_eff = √(8·C_mol) μ_B。右圖是 1/(χ − χ0) 對 T（應該是直線）。")
def squid_cw(fig, items, p, data=None):
    d = data or {"rows": [], "warns": []}
    ax1 = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    lines, card, recs = [], [], []
    for r in d["rows"]:
        it, fit = r["item"], r["fit"]
        o = np.argsort(r["T"])
        ax1.plot(r["T"][o], r["chi"][o], ".", ms=3, color=it.color, label=it.label)
        if not fit["ok"]:
            d["warns"].append(f"{it.label}：{fit['note']}")
            continue
        if not fit["visible"]:
            lines.append(f"✗ {it.label}：看不出 Curie–Weiss 的行為（{fit['why']}；R² = {fit['r2']:.3g}），所以不列 C 和 θ")
            d["warns"].append(f"{it.label}：看不出 Curie–Weiss 的行為")
            recs.append({"檔案": it.label, "R²": fit["r2"], "說明": fit["why"]})
            continue
        tt = np.linspace(np.nanmin(r["T"][r["mask"]]), np.nanmax(r["T"][r["mask"]]), 200)
        ax1.plot(tt, fit["model"](tt), "--", color="#e4572e", lw=1.2, gid="nohover")
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = 1.0 / (r["chi"] - fit["chi0"])
        ax2.plot(r["T"][o], inv[o], ".", ms=3, color=it.color, label=it.label)
        ax2.plot(tt, (tt - fit["theta"]) / fit["C"], "--", color="#e4572e", lw=1.2, gid="nohover")
        mu = mu_eff(fit["C"], p["molar"]) if r["unit"].startswith("emu/g") else np.nan
        cu = r["unit"].replace("emu", "emu·K", 1)
        pm = f" ± {fit['theta_err']:.2g}" if np.isfinite(fit["theta_err"]) else ""
        lines.append(f"{it.label}：C = {qd.nice(fit['C'], 4)} {cu}　θ = {fit['theta']:.4g}{pm} K　"
                     f"χ0 = {qd.nice(fit['chi0'], 3)} {r['unit']}　R² = {fit['r2']:.4f}"
                     + (f"　μ_eff = {mu:.3g} μ_B" if np.isfinite(mu) else ""))
        recs.append({"檔案": it.label, f"C ({cu})": fit["C"], "C 誤差": fit["C_err"], "θ (K)": fit["theta"], "θ 誤差 (K)": fit["theta_err"],
                     f"χ0 ({r['unit']})": fit["chi0"], "R²": fit["r2"], "μ_eff (μB)": mu})
        if len(card) < 4:
            card.append(("θ", f"{fit['theta']:.3g}{pm} K", it.label if len(d["rows"]) > 1 else tendency(fit["theta"], fit["theta_err"])))
            card.append(("C", f"{qd.nice(fit['C'], 3)}", cu))
            if np.isfinite(mu):
                card.append(("μ_eff", f"{mu:.3g} μ_B", ""))
    unit = d["rows"][0]["unit"] if d["rows"] else "emu/Oe"
    ax1.set_xlabel("Temperature (K)")
    ax1.set_ylabel(f"χ ({unit})")
    ax1.set_title("χ(T)（紅虛線 = 擬合）")
    ax2.set_xlabel("Temperature (K)")
    ax2.set_ylabel("1/(χ − χ0)")
    ax2.set_title("應該是直線，和 T 軸的交點 = θ")
    for ax in (ax1, ax2):
        if len(d["rows"]) <= 8 and ax.lines:
            qd.legend(ax, fontsize=8)
    if card:
        lines.append("± 是擬合的誤差。θ 會隨擬合範圍和要不要加 χ0 改變，常常比 ± 大：換幾個範圍看穩不穩")
    return Result(text="\n".join(lines) or "沒有算出結果", tables={"CurieWeiss": pd.DataFrame(recs)},
                  summary={"rows": recs}, warnings=d["warns"], card=card[:6])
