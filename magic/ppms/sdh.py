"""PPMS：SdH 量子振盪（扣背景 → 1/B 的 FFT → 頻率、載子濃度；好幾個溫度 → Lifshitz–Kosevich 有效質量、Dingle 溫度）。v0.73.0"""
import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import quantum as Q
from ..core import transport as TR
from ..core.columns import resolve
from ..core.registry import P, Result, analysis

DEGEN = ["4（石墨烯：自旋 × 谷）", "2（一般二維電子氣：自旋）", "1（自旋、谷都分開了）"]


def _compute(items, p, progress):
    raws, curves, warns = [], [], []
    lo, hi = p["bwin"] if p["bwin"] else (None, None)
    for k, it in enumerate(items):
        df = it.data.df
        try:
            bc = resolve(df, p["x"], warn=warns.append)
            rc = resolve(df, p["R"], warn=warns.append)
        except Exception as e:
            warns.append(f"{it.label}：{e}")
            continue
        B = df[bc].to_numpy(float, na_value=np.nan)
        B = B / TR.OE_PER_T if "oe" in bc.lower() else B
        R = df[rc].to_numpy(float, na_value=np.nan)
        T = None
        if str(p["T"] or "").strip():
            try:
                T = df[resolve(df, p["T"], warn=warns.append)].to_numpy(float, na_value=np.nan)
            except Exception:
                warns.append(f"{it.label}：找不到溫度欄位，當作一個溫度")
        groups = TR.group_by(T, max(p["tol_T"], 1e-6)) if T is not None else []
        groups = [(t, idx) for t, idx in groups if idx.size >= 32] or [(float(np.nanmedian(T)) if T is not None else np.nan,
                                                                        np.arange(B.size))]
        raws += [(t, it, B[idx], R[idx]) for t, idx in groups]
        progress(k + 1, len(items), it.label)
    raws.sort(key=lambda c: (np.inf if not np.isfinite(c[0]) else c[0]))
    f0, peaks, unseen, auto = np.nan, [], np.nan, None
    for t, it, b_, r_ in raws:                           # 最低溫的那條訂範圍和頻率，其他溫度用同一段、追同一個頻率
        r = Q.sdh_auto(b_, r_, lo, hi, poly=p["poly"]) if not curves else Q.sdh_fft(b_, r_, lo, hi, poly=p["poly"])
        if not r["ok"]:
            warns.append(f"{it.label}（{t:.3g} K）：{r['note']}" if np.isfinite(t) else f"{it.label}：{r['note']}")
            continue
        if not curves:
            if r["auto"]:
                lo, auto = r["bmin"], (r["bmin"], r["bmax"])
            if r["visible"]:                              # v0.123：分不出是振盪還是雜訊 → 不給頻率（以前雜訊也會給 F 和 n）
                f0, peaks = r["f0"], r["peaks"]
                b2 = Q.sdh_fft(b_, r_, lo, hi, poly=p["poly"] + 2)
                p2 = Q.fft_peaks(b2["F"], b2["A"], fmin=Q.min_freq(b2["bmin"], b2["bmax"])) if b2["ok"] else []
                if p2 and abs(p2[0][0] - f0) > 0.15 * f0:
                    warns.append(f"背景改用 {p['poly'] + 2} 次時主頻率變成 {p2[0][0]:.3g} T（現在 {f0:.3g} T）：背景可能沒扣乾淨，換幾個次數、範圍看頻率穩不穩")
            else:
                unseen = r["f0"]
        curves.append(dict(item=it, T=t, **r))
    if curves:
        for c in curves:
            c["amp"] = Q.amp_near(c["F"], c["A"], f0) if np.isfinite(f0) else np.nan
            c["fmin"] = Q.min_freq(c["bmin"], c["bmax"])
    fit = _fit_all(curves, f0, peaks, p, warns) if curves and np.isfinite(f0) else dict(ok=False, notes=[])
    return dict(curves=curves, warns=warns, f0=f0, peaks=peaks, fit=fit, unseen=unseen, auto=auto)


def _fit_all(curves, f0, peaks, p, warns):
    """v0.124：所有溫度、每個磁場點一起擬合 → F 的誤差、有效質量、Dingle 溫度。回傳 Q.sdh_model_fit ＋ single、show_m、T_D…、notes（沒有列的原因）。"""
    temps = {round(c["T"], 3) for c in curves if np.isfinite(c["T"])}
    given, many = p.get("m_eff"), len(temps) >= 3
    use = curves if many and not given else curves[:1]
    if given:
        m0 = float(given)
    elif many:
        g = Q.lk_fit([c["T"] for c in curves], [c["amp"] for c in curves], max(c["Beff"] for c in curves))
        m0 = g["m"] if g["ok"] else 0.05
    else:
        m0 = np.nan
    data = [(c["T"], c["Bs"], c["Rs"]) for c in use if many or c is curves[0]]
    fit = Q.sdh_model_fit(data, f0, m=m0, fit_m=many and not given, poly=p["poly"])
    fit.update(notes=[], show_m=False, given=bool(given), T_D=np.nan)
    extra = [f for f, a in peaks[1:] if a > 0.3 * peaks[0][1] and abs(f - 2 * f0) > 0.05 * f0 and abs(f - f0) > 0.02 * f0]
    fit["single"] = not extra
    if not fit["ok"]:
        fit["notes"].append("振盪的形狀和 Lifshitz–Kosevich 公式對不起來，沒有列有效質量和 Dingle 溫度")
        return fit
    if fit["single"]:
        fit["show_F"] = True
    if extra and (many or given):
        fit["notes"].append("有兩個以上的頻率，疊起來忽大忽小，分不出 Dingle 溫度")
    if many and not given:
        fit["show_m"] = fit["m_err"] < fit["m"] / 3
        if not fit["show_m"]:
            fit["notes"].append(f"有效質量的誤差太大（{qd.with_err(fit['m'], fit['m_err'], 'mₑ')}），沒有列")
    elif not given:
        fit["notes"].append("只有一個溫度：選 3 個以上不同溫度的 R–H（或一個檔裡有好幾個溫度）才算得出有效質量；已經知道有效質量就填在「有效質量」，可以算 Dingle 溫度")
        return fit
    elif not np.isfinite(curves[0]["T"]):
        fit["notes"].append("沒有溫度欄位，算不出 Dingle 溫度")
        return fit
    if not (fit["show_m"] or given) or extra:
        return fit
    c = curves[0]
    periods = f0 * (1 / c["bmin"] - 1 / c["bmax"])
    if periods < Q.MIN_PERIODS:
        fit["notes"].append(f"範圍裡只有 {periods:.1f} 個週期（要 {Q.MIN_PERIODS} 個以上），沒有列 Dingle 溫度")
    else:
        d = Q.dingle(fit)
        f2 = Q.sdh_model_fit(data, f0, m=m0, fit_m=many and not given, poly=p["poly"] + 2)     # 換一個背景：差多少也算進誤差
        d2 = Q.dingle(f2) if f2["ok"] else dict(T_D=np.nan)
        move = abs(d2["T_D"] - d["T_D"]) if np.isfinite(d2["T_D"]) else 0.0
        d["T_D_err"] = float(np.hypot(d["T_D_err"], move))
        if np.isfinite(d["T_D"]) and d["T_D_err"] < d["T_D"] / 3:
            fit.update(d)
            if move > 0.1 * d["T_D"]:
                warns.append(f"Dingle 溫度：背景改用 {p['poly'] + 2} 次時變成 {d2['T_D']:.3g} K（現在 {d['T_D']:.3g} K），背景可能沒扣乾淨")
        else:
            fit["notes"].append("Dingle 溫度的誤差太大，沒有列")
    return fit


@analysis("PPMS", "SdH 量子振盪（FFT、有效質量）", group="參數萃取", icon="SdH", order=24,
          params=[
              P("x", "磁場欄位", "Magnetic Field (Oe)", kind="column"),
              P("R", "電阻欄位（Rxx）", "Bridge 1 Resistance (Ohms)", kind="column"),
              P("T", "溫度欄位", "Temperature (K)", kind="column",
                tip="每個檔一個溫度，或一個檔裡有好幾個溫度（依溫度自動分開）；空白 = 不分"),
              P("bwin", "振盪範圍 |B| (T)", "", kind="range",
                tip="看得到振盪的那段磁場（例如「2, 9」）；空白 = 自動挑振盪最清楚的一段。下限太低只會加雜訊"),
              P("poly", "背景多項式次數", 3, tip="扣掉 R 對 B 的平滑背景（磁阻）；太高會把振盪也扣掉"),
              P("m_eff", "有效質量 m* (mₑ)", None, kind="optfloat",
                tip="空白 = 有 3 個以上溫度時自動擬合；只有一個溫度時填已知的值（例如 0.05）就可以算 Dingle 溫度"),
              P("degen", "簡併度 g", DEGEN[0], choices=DEGEN, tip="載子濃度 n = g·e·F/h"),
              P("tol_T", "同一溫度的容許差 (K)", 0.1, adv=True),
          ],
          compute=_compute,
          help="Rxx(B) 的 Shubnikov–de Haas 振盪：正負磁場一起平均、扣掉多項式背景，內插到等間距的 1/B 做 FFT → 振盪頻率 F（T），"
               "二維載子濃度 n = g·e·F/h（石墨烯 g = 4）。好幾個溫度時，所有溫度的每個磁場點一起用 Lifshitz–Kosevich "
               "ΔR ∝ X/sinh X·e^(−α·m*·T_D/B)·cos(2πF/B + φ)（X = α·m*·T/B、α = 14.69 T/K）擬合有效質量 m* 和 Dingle 溫度 T_D；"
               "T_D 換成量子散射時間 τ_q = ħ/(2πk_B·T_D)。"
               "振盪範圍空白 = 自動挑最清楚的一段；分不出是振盪還是雜訊就不給頻率。")
def ppms_sdh(fig, items, p, data=None):
    d = data or {"curves": [], "warns": [], "f0": np.nan, "peaks": [], "fit": {"ok": False, "notes": []}}
    cs = d["curves"]
    ax1 = fig.add_subplot(1, 3, 1)
    ax2 = fig.add_subplot(1, 3, 2)
    ax3 = fig.add_subplot(1, 3, 3)
    cmap = __import__("matplotlib").colormaps["coolwarm"]
    ts = [c["T"] for c in cs if np.isfinite(c["T"])] or [0.0]
    tlo, thi = min(ts), max(ts)
    span = max((np.ptp(c["osc"]) for c in cs), default=1.0) or 1.0
    for i, c in enumerate(cs):
        col = cmap(0.0 if thi == tlo or not np.isfinite(c["T"]) else (c["T"] - tlo) / (thi - tlo))
        lab = f"{c['T']:.3g} K" if np.isfinite(c["T"]) else c["item"].label
        ax1.plot(c["inv"], c["osc"] + i * 1.1 * span, "-", color=col, lw=1.0, label=lab)
        m = c["F"] <= max(4 * (d["f0"] if np.isfinite(d["f0"]) else c["F"][-1] / 8), c["fmin"] * 4)
        ax2.plot(c["F"][m], c["A"][m], "-", color=col, lw=1.1, label=lab)
    ax1.set_xlabel("1/B (1/T)")
    ax1.set_ylabel("ΔR (Ω)（每條往上錯開）")
    ax1.set_title("扣掉背景的振盪")
    ax2.set_xlabel("F (T)")
    ax2.set_ylabel("FFT 振幅 (Ω)")
    ax2.set_title("1/B 的 FFT")
    if cs:
        ax2.axvspan(0, cs[0]["fmin"], color="#e5e7eb", alpha=0.6, lw=0, gid="nohover")
    if np.isfinite(d["f0"]):
        ax2.axvline(d["f0"], color="#6b7280", ls="--", lw=0.8, gid="nohover")
    for ax in (ax1, ax2):
        if ax.lines and len(cs) <= 10:
            qd.legend(ax, fontsize=7)
    g = int(str(p["degen"]).split("（")[0])
    lines, card, rows = [], [], []
    fit = d["fit"]
    F, F_err = (fit["F"], fit["F_err"]) if fit.get("show_F") else (d["f0"], np.nan)
    if np.isfinite(d["f0"]):
        n = Q.n_from_freq(F, g)
        n_err = n * F_err / F
        lines.append(f"主頻率 F = {qd.with_err(F, F_err, 'T')} → n = g·e·F/h = {qd.nice(n, 3)} cm⁻²（g = {g}）")
        card += [("F", f"{qd.pair(F, F_err)[0]} T", qd.pair(F, F_err)[1] or "最低溫"), ("n", f"{qd.nice(n, 3)} cm⁻²", f"g = {g}")]
        if len(d["peaks"]) > 1:
            lines.append("其他峰：" + "、".join(f"{f:.3g} T（n = {qd.nice(Q.n_from_freq(f, g), 2)}）" for f, _ in d["peaks"][1:]))
    elif cs:
        u = d.get("unseen", np.nan)
        lines.append("✗ 看不到振盪" + (f"：FFT 最高的地方在 {u:.3g} T，但和雜訊、背景的起伏分不出來，所以不列 F 和 n" if np.isfinite(u) else ""))
        lines.append("可以試：振盪範圍只取高磁場那段、換背景次數、用更低溫的檔")
        d["warns"].append("看不到 SdH 振盪，沒有算出載子濃度")
    if d.get("auto") and np.isfinite(d["f0"]):
        lines.append(f"（振盪範圍自動選 |B| = {d['auto'][0]:.3g}–{d['auto'][1]:.3g} T；不對的話在參數「振盪範圍」填）")
    pts = [(c["T"], c.get("amp", np.nan)) for c in cs if np.isfinite(c["T"])]
    if pts:
        tt, aa = np.array(pts, float).T
        ax3.plot(tt, aa, "o", color="#2563eb", ms=6, label="FFT 峰的振幅")
    if fit.get("show_m"):
        t = np.linspace(max(ts) * 1e-3, max(ts) * 1.1, 24)
        c0 = cs[0]
        amp = []
        for tk_ in t:                                      # 擬合出來的振盪也做一次同樣的 FFT：和左邊的點是同一種「振幅」
            m_ = Q.sdh_fft(c0["Bs"], Q.sdh_model(fit, tk_, c0["Bs"]), c0["bmin"], c0["bmax"], poly=p["poly"], npts=1024, pad=4)
            amp.append(Q.amp_near(m_["F"], m_["A"], d["f0"]))
        ax3.plot(t, amp, "--", color="#e4572e", lw=1.2, label="Lifshitz–Kosevich")
        lines.append(f"有效質量 m* = {qd.with_err(fit['m'], fit['m_err'], 'mₑ')}（{len(cs)} 條曲線一起擬合）")
        card.append(("m*", f"{qd.pair(fit['m'], fit['m_err'])[0]} mₑ", qd.pair(fit["m"], fit["m_err"])[1]))
    if np.isfinite(fit.get("T_D", np.nan)):
        lines.append(f"Dingle 溫度 T_D = {qd.with_err(fit['T_D'], fit['T_D_err'], 'K')} → 量子散射時間 τ_q = {qd.nice(fit['tau'] * 1e12, 3)} ps，"
                     f"量子遷移率 μ_q = {qd.nice(fit['mu_q'], 3)} cm²/Vs" + ("（有效質量用你填的）" if fit["given"] else ""))
        card.append(("T_D", f"{qd.pair(fit['T_D'], fit['T_D_err'])[0]} K", qd.pair(fit["T_D"], fit["T_D_err"])[1]))
    lines += fit["notes"]
    ax3.set_xlim(left=0)
    ax3.set_ylim(bottom=0)
    ax3.set_xlabel("T (K)")
    ax3.set_ylabel("振幅 (Ω)")
    ax3.set_title("振幅對溫度")
    if ax3.lines:
        qd.legend(ax3, fontsize=7)
    for c in cs:
        rows.append({"檔案": c["item"].label, "T (K)": c["T"], "範圍 |B| (T)": f"{c['bmin']:.3g}–{c['bmax']:.3g}",
                     "F 的振幅 (Ω)": c.get("amp", np.nan)})
    lines += ["", "1/B 範圍太窄時頻率解析度差（ΔF ≈ 1/Δ(1/B)）；灰色區域的頻率在範圍裡不到 2.5 個週期，不採用。",
              "有兩個頻率時可能是兩種載子或自旋 / 谷分裂；LK 只追主頻率。",
              "± 是擬合的誤差，不含磁場、溫度計的校正；背景次數、磁場範圍也會影響，換幾個看穩不穩。"]
    summary = {"F_T": F, "degeneracy": g}
    if np.isfinite(d["f0"]):
        summary.update(F_err=F_err, n_cm2=n, n_err=n_err)
    if fit.get("show_m"):
        summary.update(m_eff=fit["m"], m_eff_err=fit["m_err"])
    if np.isfinite(fit.get("T_D", np.nan)):
        summary.update(T_D=fit["T_D"], T_D_err=fit["T_D_err"], tau_q_ps=fit["tau"] * 1e12, mu_q=fit["mu_q"])
    names = [("F (T)", "F_T", "F_err"), ("n (cm⁻²)", "n_cm2", "n_err"), ("m* (mₑ)", "m_eff", "m_eff_err"), ("T_D (K)", "T_D", "T_D_err"),
             ("τ_q (ps)", "tau_q_ps", None), ("μ_q (cm²/Vs)", "mu_q", None)]
    res = [{"項目": k, "數值": summary[a], "誤差": summary.get(b, np.nan) if b else np.nan} for k, a, b in names if np.isfinite(summary.get(a, np.nan))]
    return Result(text="\n".join(lines), tables={"SdH": pd.DataFrame(rows), **({"SdH_result": pd.DataFrame(res)} if res else {})}, summary=summary,
                  warnings=list(dict.fromkeys(d["warns"])), card=card)
