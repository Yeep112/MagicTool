"""PPMS：弱局域化 / 反弱局域化（低磁場的磁電導 → HLN 擬合 → 相位相干長度 lφ、α）。v0.73.0"""
import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import quantum as Q
from ..core import transport as TR
from ..core.columns import resolve
from ..core.registry import P, Result, analysis


def _compute(items, p, progress):
    out, warns = [], []
    fac = None
    if p.get("w_um") and p.get("l_um"):
        fac = p["w_um"] / p["l_um"]                    # R → R□
    else:
        warns.append("沒有通道寬、長：用 1/R 當電導，α 不準（lφ 還是對的）；樣品的「閘極與幾何」填了會自動帶入")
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
        rs = R * (fac or 1.0)
        with np.errstate(divide="ignore", invalid="ignore"):
            sig = np.where(rs > 0, 1.0 / rs, np.nan)
        fit = Q.hln_fit(B, sig, bmax=p["bmax"])
        if not fit["ok"]:
            warns.append(f"{it.label}：{fit['note']}")
        T = np.nan
        if str(p["T"] or "").strip():
            try:
                T = float(np.nanmedian(df[resolve(df, p["T"], warn=lambda *_: None)].to_numpy(float, na_value=np.nan)))
            except Exception:
                pass
        out.append(dict(item=it, fit=fit, T=T, B=B, sig=sig))
        progress(k + 1, len(items), it.label)
    return dict(rows=out, warns=warns, sheet=fac is not None)


@analysis("PPMS", "弱局域化 / 反弱局域化（HLN）", group="參數萃取", icon="WL", order=26,
          params=[
              P("x", "磁場欄位", "Magnetic Field (Oe)", kind="column"),
              P("R", "電阻欄位（Rxx）", "Bridge 1 Resistance (Ohms)", kind="column"),
              P("T", "溫度欄位", "Temperature (K)", kind="column", tip="只用來標每條的溫度；空白 = 不標"),
              P("bmax", "擬合到 |B| (T)", 0.5, tip="HLN 只在低磁場成立（通常 < 0.5 T；lφ 長的樣品要更小）"),
              P("w_um", "通道寬 W (µm)", None, kind="optfloat",
                tip="算片電導用；空白而且檔名有樣品編號 → 用那個樣品「閘極與幾何」的值"),
              P("l_um", "電壓接點間距 L (µm)", None, kind="optfloat"),
          ],
          compute=_compute,
          help="低磁場的磁電導 Δσ(B) = σ(B) − σ(0)（σ = 1/R□，單位 e²/h）用 Hikami–Larkin–Nagaoka 擬合："
               "Δσ = α·e²/(πh)·[ψ(1/2 + Bφ/B) − ln(Bφ/B)]，Bφ = ħ/(4e·lφ²)。α > 0 是弱局域化（電導隨磁場變大）、"
               "α ≈ −1/2 是反弱局域化（強自旋軌道耦合，每個獨立通道 −1/2）。好幾個溫度 → lφ(T)。")
def ppms_wl(fig, items, p, data=None):
    d = data or {"rows": [], "warns": [], "sheet": False}
    rows = d["rows"]
    ax1 = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    g0 = Q.E ** 2 / Q.H                                      # e²/h
    lines, card, table = [], [], []
    multi = len(rows) > 1
    for i, r in enumerate(rows):
        f, it = r["fit"], r["item"]
        col = it.color if multi else "C0"
        lab = f"{r['T']:.3g} K" if np.isfinite(r["T"]) else it.label
        if not f["ok"]:
            continue
        step = max(1, f["B"].size // 120)                      # 點太密會把擬合線蓋掉
        ax1.plot(f["B"][::step], f["dsig"][::step] / g0, "o", ms=3, color=col, alpha=0.6, label=lab)
        if not f["visible"]:                                    # v0.123：看不出來就不給 α、lφ，也不畫擬合線
            lines.append(f"✗ {lab}：看不出弱局域化或反弱局域化（{f['why']}），所以不列 α 和 lφ")
            d["warns"].append(f"{it.label}：看不出弱（反）局域化")
            table.append({"檔案": it.label, "T (K)": r["T"], "α": np.nan, "Bφ (T)": np.nan, "lφ (nm)": np.nan, "類型": "看不出來"})
            continue
        bb = np.linspace(f["B"].min(), f["B"].max(), 200)
        ax1.plot(bb, f["model"](bb) / g0, "-", color=col, lw=1.1, gid="nohover")
        lines.append(f"{lab}：{f['kind']}　α = {f['alpha']:.3g} ± {f['alpha_err']:.2g}　Bφ = {f['B_phi'] * 1e3:.3g} mT"
                     f"　→ lφ = {qd.with_err(f['l_phi_nm'], f['l_phi_err'], 'nm')}")
        table.append({"檔案": it.label, "T (K)": r["T"], "α": f["alpha"], "Bφ (T)": f["B_phi"], "lφ (nm)": f["l_phi_nm"], "lφ 誤差 (nm)": f["l_phi_err"], "α 誤差": f["alpha_err"],
                      "類型": f["kind"]})
        if not multi or i < 2:
            pre = f"{lab}：" if multi else ""
            card += [(pre + "lφ", f"{qd.pair(f['l_phi_nm'], f['l_phi_err'])[0]} nm", qd.pair(f["l_phi_nm"], f["l_phi_err"])[1]),
                     (pre + "α", f"{qd.pair(f['alpha'], f['alpha_err'])[0]}", qd.pair(f["alpha"], f["alpha_err"])[1])]
    ax1.axhline(0, color="#9ca3af", lw=0.7)
    ax1.set_xlabel("|B| (T)")
    ax1.set_ylabel("Δσ (e²/h)" if d["sheet"] else "Δ(1/R) (e²/h，沒有寬長)")
    ax1.set_title("磁電導（點）與 HLN 擬合（線）")
    if ax1.lines and len(rows) <= 10:
        qd.legend(ax1, fontsize=7)
    pts = [(t["T (K)"], t["lφ (nm)"]) for t in table if np.isfinite(t["T (K)"]) and np.isfinite(t["lφ (nm)"])]
    if len(pts) >= 2:
        tt, ll = np.array(sorted(pts), float).T
        ax2.loglog(tt, ll, "o-", color="#2563eb", ms=6)
        ok = (tt > 0) & (ll > 0)
        if ok.sum() >= 2:
            k = np.polyfit(np.log(tt[ok]), np.log(ll[ok]), 1)[0]
            lines.append(f"lφ ∝ T^{k:.2f}（電子–電子散射主導的二維系統約 T^−0.5）")
        ax2.set_xlabel("T (K)")
        ax2.set_ylabel("lφ (nm)")
        ax2.set_title("lφ 對溫度")
        from matplotlib.ticker import FormatStrFormatter
        for axis in (ax2.xaxis, ax2.yaxis):
            axis.set_major_formatter(FormatStrFormatter("%g"))
            axis.set_minor_formatter(FormatStrFormatter("%g"))
    else:
        ax2.text(0.5, 0.5, "選好幾個溫度的檔案\n（每個檔一個溫度）\n就會畫 lφ(T)", ha="center", va="center",
                 transform=ax2.transAxes, color="#6b7280")
        ax2.set_axis_off()
    lines += ["", "α 的正負決定是弱局域化還是反弱局域化；|α| 接近 1/2 的整數倍代表有幾個獨立的傳導通道。"]
    if not d["sheet"]:
        lines.append("要片電導才看得懂 α 的大小（填通道寬、長，或樣品的「閘極與幾何」）。")
    return Result(text="\n".join(lines), tables={"HLN": pd.DataFrame(table)},
                  summary={"rows": table}, warnings=list(dict.fromkeys(d["warns"])), card=card)
