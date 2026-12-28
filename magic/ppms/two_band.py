"""PPMS：兩種載子模型（ρxx、ρxy 一起擬合 → 兩組 n、μ）。v0.73.0"""
import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import quantum as Q
from ..core import transport as TR
from ..core.columns import resolve
from ..core.registry import P, Result, analysis


def _compute(items, p, progress):
    out, warns = [], []
    if not (p.get("w_um") and p.get("l_um")):
        warns.append("要通道寬 W、長 L 才能把 Rxx 換成片電阻（樣品的「閘極與幾何」填了會自動帶入）")
        return dict(rows=out, warns=warns)
    fac = p["w_um"] / p["l_um"]
    for k, it in enumerate(items):
        df = it.data.df
        try:
            bc = resolve(df, p["x"], warn=warns.append)
            xc = resolve(df, p["rxx"], warn=warns.append)
            yc = resolve(df, p["rxy"], warn=warns.append)
        except Exception as e:
            warns.append(f"{it.label}：{e}")
            continue
        B = df[bc].to_numpy(float, na_value=np.nan)
        B = B / TR.OE_PER_T if "oe" in bc.lower() else B
        sx = TR.symmetrize(B, df[xc].to_numpy(float, na_value=np.nan))
        sy = TR.symmetrize(B, df[yc].to_numpy(float, na_value=np.nan), grid=sx["B"] if sx["ok"] else None)
        if not (sx["ok"] and sy["ok"]):
            warns.append(f"{it.label}：{sx['note'] or sy['note']}")
            continue
        bb, rxx, rxy = sx["B"], sx["sym"] * fac, sy["anti"]
        if p["bwin"]:
            lo, hi = p["bwin"]
            m = np.ones_like(bb, bool)
            if lo is not None:
                m &= bb >= lo
            if hi is not None:
                m &= bb <= hi
            bb, rxx, rxy = bb[m], rxx[m], rxy[m]
        fit = Q.two_band_fit(bb, rxx, rxy)
        if not fit["ok"]:
            warns.append(f"{it.label}：{fit['note']}")
        else:                                             # v0.123：Rxy 只有雜訊時 4 個參數照樣擬合得出來
            from ..core.confidence import slope
            k_, _b, err = slope(bb, rxy)
            from ..core.confidence import fit_visible
            if abs(k_) < 4 * err and not fit_visible(rxy, fit["model"](bb)[1], 4)[0]:
                fit = dict(ok=False, note="Rxy 和雜訊差不多大，看不出 Hall 訊號，不算兩種載子")
                warns.append(f"{it.label}：{fit['note']}")
        out.append(dict(item=it, B=bb, rxx=rxx, rxy=rxy, fit=fit))
        progress(k + 1, len(items), it.label)
    return dict(rows=out, warns=warns)


@analysis("PPMS", "兩種載子擬合（ρxx + ρxy）", group="參數萃取", icon="2n", order=22,
          params=[
              P("x", "磁場欄位", "Magnetic Field (Oe)", kind="column"),
              P("rxx", "Rxx 欄位（縱向）", "Bridge 1 Resistance (Ohms)", kind="column"),
              P("rxy", "Rxy 欄位（Hall）", "Bridge 2 Resistance (Ohms)", kind="column"),
              P("bwin", "擬合範圍 |B| (T)", "", kind="range", tip="空白 = 全部；有 SdH 振盪時取振盪出現以前的那段"),
              P("w_um", "通道寬 W (µm)", None, kind="optfloat",
                tip="一定要：Rxx 換成片電阻；空白而且檔名有樣品編號 → 用那個樣品「閘極與幾何」的值"),
              P("l_um", "電壓接點間距 L (µm)", None, kind="optfloat"),
          ],
          compute=_compute,
          help="Hall 不是直線、磁阻很大時通常有兩種載子（例如電子和電洞、或兩個子帶）。Rxx 對稱化換成片電阻 ρxx、Rxy 反對稱化當 ρxy，"
               "用 σ = Σ e|n|μ/(1+μ²B²)、σxy = Σ e·n·μ²B/(1+μ²B²) 一起擬合，得到兩組濃度 n（電洞 +、電子 −）和遷移率 μ。")
def ppms_two_band(fig, items, p, data=None):
    d = data or {"rows": [], "warns": []}
    ax1 = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    lines, card, table = [], [], []
    multi = len(d["rows"]) > 1
    for i, r in enumerate(d["rows"]):
        it, f = r["item"], r["fit"]
        col = it.color if multi else "C0"
        ax1.plot(r["B"], r["rxx"], "o", ms=2.5, color=col, label=it.label if multi else "ρxx（對稱化）")
        ax2.plot(r["B"], r["rxy"], "o", ms=2.5, color=col, label=it.label if multi else "ρxy（反對稱化）")
        if not f["ok"]:
            continue
        bb = np.linspace(r["B"].min(), r["B"].max(), 300)
        mx, my = f["model"](bb)
        ax1.plot(bb, mx, "-", color="#e4572e", lw=1.2, gid="nohover", label=None if multi else "兩種載子")
        ax2.plot(bb, my, "-", color="#e4572e", lw=1.2, gid="nohover", label=None if multi else "兩種載子")
        lines.append(f"{it.label}：第 1 種 {Q.kind_of(f['n1'])} n = {qd.nice(abs(f['n1']), 3)} cm⁻²、μ = {qd.nice(f['mu1'], 3)} cm²/Vs；"
                     f"第 2 種 {Q.kind_of(f['n2'])} n = {qd.nice(abs(f['n2']), 3)} cm⁻²、μ = {qd.nice(f['mu2'], 3)} cm²/Vs"
                     f"（殘差 {f['rms'] * 100:.2g} %）")
        table.append({"檔案": it.label, "n1 (cm⁻²)": f["n1"], "μ1 (cm²/Vs)": f["mu1"], "n2 (cm⁻²)": f["n2"],
                      "μ2 (cm²/Vs)": f["mu2"], "殘差 (%)": f["rms"] * 100})
        if not multi or i < 1:
            card += [("n1", f"{qd.nice(abs(f['n1']), 3)} cm⁻²", Q.kind_of(f["n1"])),
                     ("μ1", f"{qd.nice(f['mu1'], 3)} cm²/Vs", ""),
                     ("n2", f"{qd.nice(abs(f['n2']), 3)} cm⁻²", Q.kind_of(f["n2"])),
                     ("μ2", f"{qd.nice(f['mu2'], 3)} cm²/Vs", "")]
    ax1.set_xlabel("B (T)")
    ax1.set_ylabel("ρxx (Ω/□)")
    ax1.set_title("縱向")
    ax2.set_xlabel("B (T)")
    ax2.set_ylabel("ρxy (Ω)")
    ax2.set_title("Hall")
    for ax in (ax1, ax2):
        if ax.lines and len(d["rows"]) <= 8:
            qd.legend(ax, fontsize=7)
    lines += ["", "電洞為正、電子為負（和 R–H 的 Hall 斜率同一個規則；接線方向相反時正負也會相反）。",
              "兩種載子模型有 4 個參數：磁場範圍太小或曲線很直時，擬合不唯一；可以和 SdH 的頻率、閘極換算的 n 對照。"]
    return Result(text="\n".join(lines), tables={"兩種載子": pd.DataFrame(table)}, summary={"rows": table},
                  warnings=list(dict.fromkeys(d["warns"])), card=card)
