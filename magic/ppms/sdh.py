"""PPMS：SdH 量子振盪（扣背景 → 1/B 的 FFT → 頻率、載子濃度；好幾個溫度 → Lifshitz–Kosevich 有效質量）。v0.73.0"""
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
    temps = [c["T"] for c in curves if np.isfinite(c["T"]) and np.isfinite(c.get("amp", np.nan))]
    lk = dict(ok=False, note="")
    if len(set(round(t, 3) for t in temps)) >= 3:
        beff = float(np.mean([c["Beff"] for c in curves]))
        lk = Q.lk_fit([c["T"] for c in curves], [c["amp"] for c in curves], beff)
        lk["Beff"] = beff
    elif curves and np.isfinite(f0):
        lk["note"] = "只有一個溫度：選 3 個以上不同溫度的 R–H（或一個檔裡有好幾個溫度）才算得出有效質量"
    return dict(curves=curves, warns=warns, f0=f0, peaks=peaks, lk=lk, unseen=unseen, auto=auto)


@analysis("PPMS", "SdH 量子振盪（FFT、有效質量）", group="參數萃取", icon="SdH", order=24,
          params=[
              P("x", "磁場欄位", "Magnetic Field (Oe)", kind="column"),
              P("R", "電阻欄位（Rxx）", "Bridge 1 Resistance (Ohms)", kind="column"),
              P("T", "溫度欄位", "Temperature (K)", kind="column",
                tip="每個檔一個溫度，或一個檔裡有好幾個溫度（依溫度自動分開）；空白 = 不分"),
              P("bwin", "振盪範圍 |B| (T)", "", kind="range",
                tip="看得到振盪的那段磁場（例如「2, 9」）；空白 = 自動挑振盪最清楚的一段。下限太低只會加雜訊"),
              P("poly", "背景多項式次數", 3, tip="扣掉 R 對 B 的平滑背景（磁阻）；太高會把振盪也扣掉"),
              P("degen", "簡併度 g", DEGEN[0], choices=DEGEN, tip="載子濃度 n = g·e·F/h"),
              P("tol_T", "同一溫度的容許差 (K)", 0.1, adv=True),
          ],
          compute=_compute,
          help="Rxx(B) 的 Shubnikov–de Haas 振盪：正負磁場一起平均、扣掉多項式背景，內插到等間距的 1/B 做 FFT → 振盪頻率 F（T），"
               "二維載子濃度 n = g·e·F/h（石墨烯 g = 4）。好幾個溫度時追最低溫的主頻率，振幅對溫度用 Lifshitz–Kosevich "
               "A ∝ X/sinh X（X = 2π²k_B·T·m*/(ħeB)）擬合有效質量 m*。"
               "振盪範圍空白 = 自動挑最清楚的一段；分不出是振盪還是雜訊就不給頻率。")
def ppms_sdh(fig, items, p, data=None):
    d = data or {"curves": [], "warns": [], "f0": np.nan, "peaks": [], "lk": {}}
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
    if np.isfinite(d["f0"]):
        n = Q.n_from_freq(d["f0"], g)
        lines.append(f"主頻率 F = {d['f0']:.4g} T → n = g·e·F/h = {qd.nice(n, 3)} cm⁻²（g = {g}）")
        card += [("F", f"{d['f0']:.3g} T", "最低溫"), ("n", f"{qd.nice(n, 3)} cm⁻²", f"g = {g}")]
        if len(d["peaks"]) > 1:
            lines.append("其他峰：" + "、".join(f"{f:.3g} T（n = {qd.nice(Q.n_from_freq(f, g), 2)}）" for f, _ in d["peaks"][1:]))
    elif cs:
        u = d.get("unseen", np.nan)
        lines.append("✗ 看不到振盪" + (f"：FFT 最高的地方在 {u:.3g} T，但和雜訊、背景的起伏分不出來，所以不列 F 和 n" if np.isfinite(u) else ""))
        lines.append("可以試：振盪範圍只取高磁場那段、換背景次數、用更低溫的檔")
        d["warns"].append("看不到 SdH 振盪，沒有算出載子濃度")
    if d.get("auto") and np.isfinite(d["f0"]):
        lines.append(f"（振盪範圍自動選 |B| = {d['auto'][0]:.3g}–{d['auto'][1]:.3g} T；不對的話在參數「振盪範圍」填）")
    lk = d["lk"]
    pts = [(c["T"], c.get("amp", np.nan)) for c in cs if np.isfinite(c["T"])]
    if pts:
        tt, aa = np.array(pts, float).T
        ax3.plot(tt, aa, "o", color="#2563eb", ms=6, label="FFT 峰的振幅")
    if lk.get("ok"):
        t = np.linspace(0, max(ts) * 1.1, 200)
        ax3.plot(t, lk["model"](t), "--", color="#e4572e", lw=1.2, label="Lifshitz–Kosevich")
        lines.append(f"有效質量 m* = {lk['m']:.3g} ± {lk['m_err']:.2g} mₑ（平均磁場 {lk['Beff']:.3g} T）")
        card.append(("m*", f"{lk['m']:.3g} mₑ", "LK"))
    elif lk.get("note"):
        lines.append(lk["note"])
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
              "有兩個頻率時可能是兩種載子或自旋 / 谷分裂；LK 只追主頻率。"]
    summary = {"F_T": d["f0"], "degeneracy": g, **({"n_cm2": Q.n_from_freq(d["f0"], g)} if np.isfinite(d["f0"]) else {}),
               **({"m_eff": lk["m"], "m_eff_err": lk["m_err"]} if lk.get("ok") else {})}
    return Result(text="\n".join(lines), tables={"SdH": pd.DataFrame(rows)}, summary=summary,
                  warnings=list(dict.fromkeys(d["warns"])), card=card)
