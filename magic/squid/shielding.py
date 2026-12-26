"""SQUID：超導體積分率（ZFC 屏蔽、FC Meissner），含退磁因子修正。"""
import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import rawview as RV
from ..core.magnet import SHAPES, demag_factor, header_mass_mg, sc_fraction
from ..core.registry import P, Result, analysis


def _low_T(T, M, frac=0.05):
    ok = np.isfinite(T) & np.isfinite(M)
    if ok.sum() < 3:
        return np.nan, np.nan
    T, M = T[ok], M[ok]
    n = max(3, int(round(frac * T.size)))
    idx = np.argsort(T)[:n]
    return float(np.median(T[idx])), float(np.median(M[idx]))


def _compute(items, p, progress):
    out, warns = [], []
    try:
        N = demag_factor(p["shape"], p["a_mm"], p["b_mm"], p["c_mm"], p["N"])
    except ValueError as e:
        return dict(rows=[], warns=[str(e)], N=np.nan, V=np.nan)
    for k, it in enumerate(items):
        try:
            xc, yc, T, M = qd.get_xy(it.data, p["x"], p["y"], warn=warns.append)
            _, _, _, H = qd.get_xy(it.data, p["x"], p["hcol"], warn=warns.append)
        except Exception as e:
            warns.append(f"{it.label}：{e}")
            continue
        V = None
        if p["shape"] == SHAPES[0] and p["a_mm"] and p["b_mm"] and p["c_mm"]:
            V = p["a_mm"] * p["b_mm"] * p["c_mm"] * 1e-3
        elif p["vol_mm3"]:
            V = p["vol_mm3"] * 1e-3
        else:
            m = p["mass_mg"] or header_mass_mg(it.data)
            if m and p["density"]:
                V = m * 1e-3 / p["density"]
        if not V:
            warns.append(f"{it.label}：算不出體積（填長寬高、體積，或質量 + 密度）")
        segs = []
        for seg, name in qd.segments(it.data, T, p["segments"], "T"):
            t0, m0 = _low_T(T[seg.slice], M[seg.slice])
            h0 = float(np.nanmedian(H[seg.slice])) if np.isfinite(H[seg.slice]).any() else np.nan
            f = sc_fraction(m0, h0, V, N) if V and np.isfinite(m0) else np.nan
            segs.append(dict(name=name, T=T[seg.slice], M=M[seg.slice], t0=t0, m0=m0, H=h0, f=f))
        out.append(dict(item=it, segs=segs, V=V))
        progress(k + 1, len(items), it.label)
    return dict(rows=out, warns=warns, N=N)


@analysis("SQUID", "超導體積分率（ZFC / FC）", group="參數萃取", icon="4πχ", order=40,
          params=[
              P("x", "溫度欄位", "Temperature (K)", kind="column"),
              P("y", "磁矩欄位", "Moment (emu)", kind="column"),
              P("hcol", "磁場欄位", "Magnetic Field (Oe)", kind="column"),
              P("segments", "掃描段落", qd.SEG_CHOICES[0], choices=qd.SEG_CHOICES,
                tip="ZFC、FC 分開（Comment 欄有寫 ZFC / FC 會標出來）"),
              P("shape", "樣品形狀", SHAPES[0], choices=SHAPES,
                tip="退磁因子 N：薄片垂直放（磁場垂直片面）N 接近 1，影響很大，一定要修正"),
              P("a_mm", "長 (mm)", None, kind="optfloat"),
              P("b_mm", "寬 (mm)", None, kind="optfloat"),
              P("c_mm", "高（沿磁場）(mm)", None, kind="optfloat"),
              P("N", "退磁因子 N（直接填）", None, kind="optfloat", adv=True),
              P("vol_mm3", "體積 (mm³)（不是長方體時）", None, kind="optfloat", adv=True),
              P("mass_mg", "質量 (mg)", None, kind="optfloat", adv=True, tip="空白 = 讀檔頭；配合密度算體積"),
              P("density", "密度 (g/cm³)", None, kind="optfloat", adv=True),
              RV.param(True, "退磁修正 (1 − N)"),
          ],
          compute=_compute,
          help="最低溫的磁矩換成體積磁化率 χ_v = M/(V·H)，完全抗磁 = −1/4π；修正退磁因子 N 後"
               "超導體積分率 f = −4π χ_v (1 − N)。ZFC 是屏蔽比例、FC 是 Meissner 比例（通常比較小）。"
               "長方體的 N 用 Aharoni 公式（磁場沿著「高」）。")
def squid_shielding(fig, items, p, data=None):
    d = data or {"rows": [], "warns": [], "N": np.nan}
    rows = d["rows"]
    if not any(np.isfinite(s["f"]) for r in rows for s in r["segs"]):      # v0.104：以前畫兩張空的座標軸
        why = "；".join(dict.fromkeys(d["warns"])) or "還缺樣品的體積或磁場"
        return Result(text=f"還不能算：{why}。填在中間的參數「長、寬、高」，或在進階設定填體積、質量和密度", warnings=d["warns"],
                      summary={"rows": [], "N": d.get("N")})
    ax1 = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    view = RV.view(p) if np.isfinite(d.get("N", np.nan)) and d.get("N") else RV.CORRECTED   # N = 0：原始 = 修正後
    lines = [f"退磁因子 N = {d['N']:.4g}（{p['shape'].split('（')[0]}）" if np.isfinite(d.get("N", np.nan))
             else "退磁因子：資料不夠"]
    card, recs, names, vals = [], [], [], []
    for r in rows:
        it = r["item"]
        for i, s in enumerate(r["segs"]):
            V = r["V"]
            col = f"C{i % 10}" if len(rows) == 1 else it.color
            o = np.argsort(s["T"])
            if V and np.isfinite(s["H"]) and s["H"]:
                y0 = -4 * np.pi * s["M"][o] / (V * s["H"])                 # 沒有退磁修正
                lab = f"{it.label}｜{qd.seg_short(s['name'])}" if len(rows) > 1 else s["name"]
                if view != RV.CORRECTED:
                    ax1.plot(s["T"][o], y0 * 100, "--" if view == RV.BOTH else "-", color=col,
                             lw=1.0, alpha=0.45 if view == RV.BOTH else 1.0, label=f"{lab}（沒有退磁修正）")
                if view != RV.RAW:
                    ax1.plot(s["T"][o], y0 * (1 - d["N"]) * 100, "-", color=col, lw=1.2, label=lab)
            lines.append(f"{it.label}｜{s['name']}：最低溫 {qd.fmt(s['t0'])} K 的 M = {qd.fmt(s['m0'])} emu、H = "
                         f"{qd.fmt(s['H'])} Oe → 分率 {qd.fmt(s['f'] * 100, 4)} %")
            recs.append({"檔案": it.label, "段落": s["name"], "T (K)": s["t0"], "M (emu)": s["m0"], "H (Oe)": s["H"],
                         "V (cm³)": V, "N": d["N"], "分率 (%)": s["f"] * 100})
            names.append(qd.seg_short(s["name"]))
            vals.append(s["f"] * 100)
            if np.isfinite(s["f"]) and len(card) < 4:
                tag = "ZFC" if "ZFC" in s["name"] else ("FC" if "FC" in s["name"] else qd.seg_short(s["name"]))
                card.append((f"分率 {tag}", f"{s['f'] * 100:.3g} %", "ZFC = 屏蔽" if tag == "ZFC" else ""))
    ax1.axhline(100, color="#9ca3af", ls="--", lw=0.8)
    ax1.set_xlabel("Temperature (K)")
    ax1.set_ylabel("−4πχ_v（%，沒有退磁修正）" if view == RV.RAW else "−4πχ_v(1 − N)（%）")
    ax1.set_title("體積分率（100% = 完全抗磁）")
    if ax1.lines and len(ax1.lines) <= 10:
        qd.legend(ax1, fontsize=8)
    if vals:
        ax2.bar(range(len(vals)), [v if np.isfinite(v) else 0 for v in vals], color="#7c3aed")
        ax2.set_xticks(range(len(vals)))
        ax2.set_xticklabels(names, fontsize=8, rotation=30 if len(vals) > 4 else 0)
    ax2.set_ylabel("分率 (%)")
    ax2.set_title("最低溫的分率")
    if any(np.isfinite(v) and v > 110 for v in vals):
        d["warns"].append("分率超過 100%：體積、退磁因子或磁場方向可能填錯")
    return Result(text="\n".join(lines), tables={"fraction": pd.DataFrame(recs)},
                  summary={"rows": recs, "N": d.get("N")}, warnings=d["warns"], card=card)
