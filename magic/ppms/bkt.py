"""PPMS：2D 超導的 BKT 轉變（Halperin–Nelson 擬合 R(T)、I–V 的 V ∝ I^α，α = 3 → T_BKT）。"""
import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import transport as TR
from ..core.columns import resolve
from ..core.registry import P, Result, analysis

SOURCES = ["R–T（Halperin–Nelson）", "I–V（V ∝ I^α）"]


def _compute(items, p, progress):
    out, warns = [], []
    rt = p["source"] == SOURCES[0]
    for k, it in enumerate(items):
        df = it.data.df
        try:
            tc = resolve(df, p["T"], warn=warns.append)
            if rt:
                rc = resolve(df, p["R"], warn=warns.append)
            else:
                ic = resolve(df, p["I"], warn=warns.append)
                vc = resolve(df, p["V"], warn=warns.append)
        except Exception as e:
            warns.append(f"{it.label}：{e}")
            continue
        T = df[tc].to_numpy(float, na_value=np.nan)
        if rt:
            R = df[rc].to_numpy(float, na_value=np.nan)
            lin = TR.hn_linear(T, R, p["rmin"], p["rmax"], int(p["smooth"]))
            fit = TR.hn_fit(T, R, lin.get("T_bkt", np.nan), p["rmin"], p["rmax"]) if lin["ok"] else dict(ok=False)
            out.append(dict(item=it, T=T, R=R, lin=lin, fit=fit))
        else:
            I = df[ic].to_numpy(float, na_value=np.nan)
            V = df[vc].to_numpy(float, na_value=np.nan)
            curves = []
            for t, idx in TR.group_by(T, max(p["tol_T"], 1e-6)):
                if idx.size < 5:
                    continue
                a = TR.iv_alpha(I[idx], V[idx], p["I_win"])
                curves.append(dict(T=t, I=I[idx], V=V[idx], alpha=a))
            ts = [c["T"] for c in curves]
            al = [c["alpha"] for c in curves]
            out.append(dict(item=it, curves=curves, T_bkt=TR.t_at_alpha(ts, al, 3.0), icol=ic, vcol=vc))
        progress(k + 1, len(items), it.label)
    return dict(rows=out, warns=warns)


@analysis("PPMS", "BKT 轉變（2D 超導）", group="參數萃取", icon="BKT", order=40,
          params=[
              P("source", "用什麼資料", SOURCES[0], choices=SOURCES),
              P("T", "溫度欄位", "Temperature (K)", kind="column"),
              P("R", "電阻欄位（R–T）", "Bridge 1 Resistance (Ohms)", kind="column"),
              P("I", "電流欄位（I–V）", "Current (uA)", kind="column"),
              P("V", "電壓欄位（I–V）", "Voltage (V)", kind="column"),
              P("rmin", "R/Rn 下限（R–T 擬合）", 0.005, adv=True),
              P("rmax", "R/Rn 上限（R–T 擬合）", 0.2, adv=True,
                tip="Halperin–Nelson 只適用接近零電阻的那段；太大會被一般的超導漲落影響"),
              P("smooth", "ln R 平滑點數", 5, adv=True),
              P("I_win", "擬合 α 的電流範圍", "", kind="range", tip="空白 = 全部；低電流有有限尺寸效應時可以跳過"),
              P("tol_T", "同一溫度的容許差 (K)", 0.02, adv=True),
          ],
          compute=_compute,
          help="2D 超導（薄 flake、介面）的相位漲落：R–T 用 Halperin–Nelson R = R0·exp(−b/√(T/T_BKT − 1)) 擬合，"
               "也畫 (d lnR/dT)^(−2/3) 對 T 的直線（和 T 軸的交點 = T_BKT）；I–V 每個溫度擬合 V ∝ I^α，α = 3 的溫度 = T_BKT。"
               "兩種方法互相對照比較可靠。")
def ppms_bkt(fig, items, p, data=None):
    d = data or {"rows": [], "warns": []}
    rows = d["rows"]
    warns, lines, card, recs = list(d["warns"]), [], [], []
    ax1 = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    if p["source"] == SOURCES[0]:
        for r in rows:
            it, lin, fit = r["item"], r["lin"], r["fit"]
            o = np.argsort(r["T"])
            ax1.semilogy(r["T"][o], np.clip(r["R"][o], 1e-12, None), ".", ms=2, color=it.color, label=it.label)
            if not lin["ok"]:
                warns.append(f"{it.label}：{lin['note']}")
                continue
            ax2.plot(lin["Tg"], lin["yg"], "o", ms=3, color=it.color, label=it.label)
            tt = np.linspace(lin["T_bkt"], float(np.max(lin["Tg"])), 50)
            ax2.plot(tt, lin["k"] * tt + lin["b"], "--", color=it.color, lw=1)
            ax2.axvline(lin["T_bkt"], color=it.color, ls=":", lw=0.8)
            tb_fit = fit.get("T_bkt", np.nan) if fit.get("ok") else np.nan
            if fit.get("ok"):
                tt = np.linspace(fit["T_bkt"] * 1.0005, float(np.nanmax(r["T"])), 300)
                ax1.semilogy(tt, np.minimum(fit["model"](tt), lin["Rn"]), "--", color="#e4572e", lw=1.2, gid="nohover")
            lines.append(f"{it.label}：T_BKT = {qd.fmt(lin['T_bkt'])} K（直線法）"
                         + (f"、{qd.fmt(tb_fit)} K（Halperin–Nelson 擬合，b = {fit['b']:.3g}）" if np.isfinite(tb_fit) else ""))
            recs.append({"檔案": it.label, "T_BKT 直線法 (K)": lin["T_bkt"], "T_BKT HN 擬合 (K)": tb_fit,
                         "b": fit.get("b", np.nan), "Rn (Ω)": lin["Rn"]})
            if len(card) < 4:
                card.append(("T_BKT", f"{qd.fmt(lin['T_bkt'], 4)} K", it.label if len(rows) > 1 else "直線法"))
        pos = np.concatenate([np.asarray(r["R"], float)[np.asarray(r["R"], float) > 0] for r in rows] or [np.array([])])
        if pos.size:                                     # 擬合曲線在 T_BKT 附近會掉到 1e-200：縱軸只看資料的範圍
            ax1.set_ylim(max(float(np.nanmin(pos)), 1e-12) / 3, float(np.nanmax(pos)) * 3)
        ax1.set_xlabel("Temperature (K)")
        ax1.set_ylabel("R (Ω)（對數）")
        ax1.set_title("R–T（紅虛線 = Halperin–Nelson）")
        ax2.set_xlabel("Temperature (K)")
        ax2.set_ylabel("(d lnR / dT)$^{-2/3}$")
        ax2.set_title("直線和 T 軸的交點 = T_BKT")
        ax2.set_xlim(left=min([r["lin"]["T_bkt"] for r in rows if r["lin"]["ok"]] or [None]) * 0.98
                     if any(r["lin"]["ok"] for r in rows) else None)
        ax2.set_ylim(bottom=0)
    else:
        import matplotlib
        cmap = matplotlib.colormaps["coolwarm"]
        for r in rows:
            cs = r["curves"]
            if not cs:
                warns.append(f"{r['item'].label}：分不出不同溫度的 I–V")
                continue
            t0, t1 = cs[0]["T"], cs[-1]["T"]
            for c in cs:
                col = cmap(0.0 if t1 == t0 else (c["T"] - t0) / (t1 - t0))
                ok = (np.abs(c["I"]) > 0) & (np.abs(c["V"]) > 0)
                ax1.loglog(np.abs(c["I"][ok]), np.abs(c["V"][ok]), "-", color=col, lw=1, label=f"{c['T']:.3g} K")
            ax2.plot([c["T"] for c in cs], [c["alpha"] for c in cs], "o-", color=r["item"].color, ms=4,
                     label=r["item"].label)
            lines.append(f"{r['item'].label}：α = 3 的溫度 T_BKT = {qd.fmt(r['T_bkt'])} K")
            lines += [f"  {c['T']:.4g} K：α = {qd.fmt(c['alpha'], 3)}" for c in cs]
            recs += [{"檔案": r["item"].label, "T (K)": c["T"], "α": c["alpha"]} for c in cs]
            if np.isfinite(r["T_bkt"]) and len(card) < 4:
                card.append(("T_BKT", f"{qd.fmt(r['T_bkt'], 4)} K", "α = 3"))
        ax2.axhline(3, color="#e4572e", ls="--", lw=1)
        ax2.axhline(1, color="#9ca3af", ls=":", lw=0.8)
        ax1.set_xlabel(rows[0]["icol"] if rows else "I")
        ax1.set_ylabel(rows[0]["vcol"] if rows else "V")
        ax1.set_title("I–V（對數座標）")
        ax2.set_xlabel("Temperature (K)")
        ax2.set_ylabel("α（V ∝ I^α）")
        ax2.set_title("α = 3（紅虛線）的溫度 = T_BKT")
        if rows and rows[0]["curves"] and len(rows[0]["curves"]) <= 12:
            qd.legend(ax1, fontsize=7, ncol=2)
    if ax2.lines and len(rows) <= 8 and p["source"] == SOURCES[0]:
        qd.legend(ax2, fontsize=8)
    return Result(text="\n".join(lines) or "沒有算出結果", tables={"BKT": pd.DataFrame(recs)},
                  summary={"rows": recs}, warnings=list(dict.fromkeys(warns)), card=card)
