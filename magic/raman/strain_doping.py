"""Raman：石墨烯的應變 / 摻雜分解（ωG–ω2D 相關圖、向量分解；Lee et al., Nat. Commun. 3, 1024 (2012)）。

向量分解：(ωG, ω2D) − 原點 O = ε · s_ε + n · s_n
  s_ε：應變方向（雙軸，Δω2D/ΔωG = 2.2；ΔωG = −69.1 cm⁻¹ / 1% 拉伸）
  s_n：電洞摻雜方向（Δω2D/ΔωG = 0.7；ΔωG = +1.04 cm⁻¹ / 10¹² cm⁻²）
原點 O = 沒有應變、沒有摻雜的石墨烯（514.5 nm：1581.6, 2676.9 cm⁻¹）；ω2D 會隨雷射能量改變（約 100 cm⁻¹/eV），
所以換雷射時原點的 ω2D 要跟著改。電子摻雜的軌跡是彎的，這個方法只適用電洞摻雜（或摻雜很小時）。
"""
import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core.registry import P, Result, analysis
from . import _common as C

LASERS = {"514.5 nm（Lee 2012）": 2.410, "532 nm": 2.331, "633 nm": 1.959, "488 nm": 2.541}
DISP_2D = 100.0              # ∂ω2D/∂E_L（cm⁻¹/eV）


def decompose(wG, w2D, origin, k_eps=2.2, k_n=0.7, g_eps=-69.1, g_n=1.04):
    """回傳 (ε %, n 10¹² cm⁻²)。"""
    dG, d2D = np.asarray(wG, float) - origin[0], np.asarray(w2D, float) - origin[1]
    A = np.array([[g_eps, g_n], [g_eps * k_eps, g_n * k_n]])
    inv = np.linalg.inv(A)
    eps = inv[0, 0] * dG + inv[0, 1] * d2D
    n = inv[1, 0] * dG + inv[1, 1] * d2D
    return eps, n


def decompose_errors(sG, s2D, k_eps=2.2, k_n=0.7, g_eps=-69.1, g_n=1.04):
    """峰位的誤差（1σ，兩個峰各自獨立）→ (應變的誤差 %, 摻雜的誤差 10¹² cm⁻²)。只有擬合的誤差，不含原點、係數、波數校正。"""
    inv = np.linalg.inv(np.array([[g_eps, g_n], [g_eps * k_eps, g_n * k_n]]))
    sG, s2D = np.asarray(sG, float), np.asarray(s2D, float)
    return np.hypot(inv[0, 0] * sG, inv[0, 1] * s2D), np.hypot(inv[1, 0] * sG, inv[1, 1] * s2D)


def shift_effect(d=1.0, **k):
    """整條光譜的波數校正差 d cm⁻¹（兩個峰一起平移）→ (應變差多少 %, 摻雜差多少 10¹² cm⁻²)。"""
    e, n = decompose(d, d, (0.0, 0.0), **k)
    return abs(float(e)), abs(float(n))


SHIFT_NOTE = "± 只有擬合的誤差。波數校正每差 1 cm⁻¹，ε 就差 {:.3f} %、n 差 {:.1f}×10¹² cm⁻²，通常比 ± 大：先用 Si 520.7 校正再比較"


def origin_for(laser, wG0=1581.6, w2D0=2676.9):
    e = LASERS.get(laser, LASERS["514.5 nm（Lee 2012）"])
    return wG0, w2D0 + DISP_2D * (e - LASERS["514.5 nm（Lee 2012）"])


def _pm(s, nd):
    return f" ± {s:.{nd}f}" if np.isfinite(s) else ""


def _compute(items, p, progress):
    return C.compute(items, p, progress)


@analysis("Raman", "應變 / 摻雜分解（ωG–ω2D）", group="批次比較", icon="ε", order=30,
          params=C.peak_params() + [
              P("laser", "雷射波長", list(LASERS)[1], choices=list(LASERS),
                tip="原點的 ω2D 會跟著雷射能量改變（約 100 cm⁻¹/eV）"),
              P("wG0", "原點 ωG (cm⁻¹)", 1581.6, adv=True, tip="沒有應變、沒有摻雜的石墨烯（Lee 2012）"),
              P("w2D0", "原點 ω2D (cm⁻¹，514.5 nm)", 2676.9, adv=True, tip="會依雷射波長自動換算"),
              P("k_eps", "應變軸斜率 Δω2D/ΔωG", 2.2, adv=True, tip="雙軸應變 2.2（Lee 2012）；等向應變 2.21 ± 0.05（Mueller 2018）"),
              P("k_n", "摻雜軸斜率 Δω2D/ΔωG", 0.7, adv=True, tip="電洞摻雜"),
              P("g_eps", "ΔωG / 應變 (cm⁻¹ / %)", -69.1, adv=True),
              P("g_n", "ΔωG / 摻雜 (cm⁻¹ / 10¹² cm⁻²)", 1.04, adv=True),
          ],
          compute=_compute,
          help="選好幾條石墨烯光譜（或同一片不同位置）：每條的 G、2D 峰位畫在 ωG–ω2D 圖上，畫出應變軸和摻雜軸，"
               "用向量分解換算成應變 ε（%）和電洞摻雜 n（10¹² cm⁻²）。預設係數是 Lee et al. 2012；"
               "原點會依雷射波長換算，可以在進階設定改成你們實驗室或文獻的數值。只適用電洞摻雜。")
def raman_strain_doping(fig, items, p, data=None):
    rows = data or []
    ax = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    O = origin_for(p["laser"], p["wG0"], p["w2D0"])
    pts, recs, warns, lines = [], [], [], [f"原點 O = ({O[0]:.1f}, {O[1]:.1f}) cm⁻¹（{p['laser']}）"]
    for r in rows:
        g, d = r["fits"].get("G"), r["fits"].get("2D")
        if not (g and d and g["ok"] and d["ok"]):
            warns.append(f"{r['item'].label}：找不到 G 或 2D 峰，不畫")
            continue
        eps, n = decompose(g["pos"], d["pos"], O, p["k_eps"], p["k_n"], p["g_eps"], p["g_n"])
        se, sn = decompose_errors(g.get("pos_err", np.nan), d.get("pos_err", np.nan), p["k_eps"], p["k_n"], p["g_eps"], p["g_n"])
        pts.append((r["item"], g["pos"], d["pos"], float(eps), float(n), float(se), float(sn)))
        recs.append({"檔案": r["item"].label, "ωG (cm⁻¹)": g["pos"], "ω2D (cm⁻¹)": d["pos"],
                     "應變 ε (%)": float(eps), "ε 誤差 (%)": float(se), "電洞摻雜 n (10¹² cm⁻²)": float(n), "n 誤差 (10¹² cm⁻²)": float(sn)})
        lines.append(f"{r['item'].label}：ωG {g['pos']:.1f}、ω2D {d['pos']:.1f} → ε = {eps:+.3f}{_pm(se, 3)} %、n = {n:.2f}{_pm(sn, 2)} ×10¹² cm⁻²")
        if n < -0.5:
            warns.append(f"{r['item'].label}：算出負的摻雜（可能是電子摻雜：這個方法不適用，或原點要改）")
    # 軸：從原點出發，應變 −0.5% … +0.5%、摻雜 0 … 15×10¹²
    e_line = np.linspace(-0.6, 0.6, 2)
    ax.plot(O[0] + p["g_eps"] * e_line, O[1] + p["g_eps"] * p["k_eps"] * e_line, "-", color="#2563eb", lw=1.2,
            label="應變軸（n = 0）", gid="nohover")
    n_line = np.linspace(0, 15, 2)
    ax.plot(O[0] + p["g_n"] * n_line, O[1] + p["g_n"] * p["k_n"] * n_line, "-", color="#e4572e", lw=1.2,
            label="電洞摻雜軸（ε = 0）", gid="nohover")
    for e in (-0.4, -0.2, 0.2, 0.4):
        ax.plot(O[0] + p["g_eps"] * e + p["g_n"] * n_line, O[1] + p["g_eps"] * p["k_eps"] * e + p["g_n"] * p["k_n"] * n_line,
                ":", color="#93c5fd", lw=0.8, gid="nohover")
    ax.plot([O[0]], [O[1]], "k*", ms=10, label="原點 O", gid="nohover")
    for it, wg, w2, eps, n, _se, _sn in pts:
        ax.plot([wg], [w2], "o", color=it.color, ms=7, mec="k", label=it.label if len(pts) <= 10 else None)
    ax.set_xlabel("ωG (cm$^{-1}$)")
    ax.set_ylabel("ω2D (cm$^{-1}$)")
    ax.set_title("ωG–ω2D（虛線 = 等應變線，每 0.2%）")
    qd.legend(ax, fontsize=7, loc="upper left")
    if pts:
        ax2.scatter([q[3] for q in pts], [q[4] for q in pts], c=[q[0].color for q in pts], s=50, edgecolors="k")
        for it, _wg, _w2, eps, n, se, sn in pts:
            if np.isfinite(se) and np.isfinite(sn):
                ax2.errorbar([eps], [n], xerr=[se], yerr=[sn], fmt="none", ecolor="#6b7280", elinewidth=0.9, capsize=2.5, zorder=1)
            if len(pts) <= 12:
                ax2.annotate(it.label[:14], (eps, n), fontsize=7, xytext=(4, 3), textcoords="offset points")
    ax2.axvline(0, color="#9ca3af", lw=0.8)
    ax2.axhline(0, color="#9ca3af", lw=0.8)
    ax2.set_xlabel("應變 ε (%)（> 0 = 拉伸）")
    ax2.set_ylabel("電洞摻雜 n (10¹² cm⁻²)")           # 不用 $…$：和中文寫在同一串時中文會變方塊
    ax2.set_title("換算結果")
    card = []
    if pts:
        e = np.array([q[3] for q in pts])
        n = np.array([q[4] for q in pts])
        one = len(pts) == 1
        card = [("應變 ε", f"{np.mean(e):+.3f}{_pm(pts[0][5], 3) if one else ''} %", f"{len(pts)} 條平均" if len(pts) > 1 else ""),
                ("電洞摻雜 n", f"{np.mean(n):.2f}{_pm(pts[0][6], 2) if one else ''} ×10¹² cm⁻²", "")]
        if len(pts) > 1:
            lines.append(f"平均：ε = {np.mean(e):+.3f} ± {np.std(e):.3f} %、n = {np.mean(n):.2f} ± {np.std(n):.2f} ×10¹² cm⁻²")
        lines.append(SHIFT_NOTE.format(*shift_effect(k_eps=p["k_eps"], k_n=p["k_n"], g_eps=p["g_eps"], g_n=p["g_n"])))
    lines.append("係數（進階設定可以改）：應變軸 " + f"{p['k_eps']:g}、摻雜軸 {p['k_n']:g}、ΔωG/ε {p['g_eps']:g} cm⁻¹/%、"
                 f"ΔωG/n {p['g_n']:g} cm⁻¹/10¹²")
    return Result(text="\n".join(lines), tables={"strain_doping": pd.DataFrame(recs)}, summary={"rows": recs},
                  warnings=warns, card=card)
