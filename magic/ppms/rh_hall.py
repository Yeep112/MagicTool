"""PPMS：R–H 磁阻與 Hall（對稱化 / 反對稱化、MR%、載子濃度、遷移率）。"""
import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import rawview as RV
from ..core import transport as TR
from ..core.columns import resolve
from ..core.registry import P, Result, analysis

HALL_SIGMA = 4            # 斜率要比它的誤差大這麼多倍才算載子濃度（模擬：純雜訊最大約 2.8 倍；v0.123）
BRANCH = ["全部一起（沒有磁滯）", "上升 / 下降支分開"]


def _col(ds, name, warns):
    if not str(name or "").strip():
        return None
    try:
        return resolve(ds.df, name, warn=warns.append)
    except Exception as e:
        warns.append(f"找不到欄位「{name}」：{e}")
        return None


def _compute(items, p, progress):
    out = []
    try:
        fac, unit = TR.geo_factor(p["geom"], p["w_um"], p["l_um"], p["t_nm"])
        geo_err = ""
    except ValueError as e:
        fac, unit, geo_err = 1.0, "Ω", str(e)
    for k, it in enumerate(items):
        warns = [geo_err] if geo_err else []
        ds = it.data
        bc = _col(ds, p["x"], warns)
        if bc is None:
            out.append(dict(item=it, ok=False, warn=warns + ["沒有磁場欄位"]))
            continue
        B = ds.df[bc].to_numpy(float, na_value=np.nan)
        B_T = B / TR.OE_PER_T if "oe" in bc.lower() else B
        rec = dict(item=it, ok=True, warn=warns, B_raw=B_T)
        for key, role in (("xx", "rxx"), ("xy", "rxy")):
            c = _col(ds, p[role], warns)
            if c is None:
                rec[key] = None
                continue
            R = ds.df[c].to_numpy(float, na_value=np.nan)
            s = TR.symmetrize(B_T, R, branches=p["branch"] == BRANCH[1])
            if not s["ok"]:
                warns.append(f"{'Rxx' if key == 'xx' else 'Rxy'}：{s['note']}")
                rec[key] = None
                continue
            rec[key] = dict(col=c, R=R, **s)
        if rec.get("xx") is None and rec.get("xy") is None:
            rec["ok"] = False
        xx, xy = rec.get("xx"), rec.get("xy")
        if xx is not None:
            mr, r0 = TR.mr_percent(xx["B"], xx["sym"])
            xx.update(mr=mr, r0=r0)
            rec["r_sheet"] = r0 * fac if p["geom"] == TR.GEOMS[1] else (r0 * p["w_um"] / p["l_um"]
                                                                        if p["w_um"] and p["l_um"] else np.nan)
        if xy is not None:
            k_, b_, n_ = TR.hall_fit(xy["B"], xy["anti"], p["hall_win"])
            err = TR.hall_err(xy["B"], xy["anti"], p["hall_win"])
            seen = not (np.isfinite(err) and abs(k_) < HALL_SIGMA * err)
            n2d, kind, mu = TR.carriers(k_, rec.get("r_sheet")) if seen else (np.nan, "看不出來", np.nan)
            xy.update(slope=k_, slope_err=err, seen=seen, n2d=n2d, kind=kind, mu=mu, npts=n_)
            if not np.isfinite(rec.get("r_sheet", np.nan)) and np.isfinite(n2d):
                warns.append("遷移率要有 Rxx 和通道的寬、長（參數「換算」下面）才算得出來")
        rec.update(fac=fac, unit=unit)
        out.append(rec)
        progress(k + 1, len(items), it.label)
    return out


@analysis("PPMS", "R–H：磁阻與 Hall", group="參數萃取", icon="Rxy", order=20,
          params=[
              P("x", "磁場欄位", "Magnetic Field (Oe)", kind="column"),
              P("rxx", "Rxx 欄位（縱向）", "Bridge 1 Resistance (Ohms)", kind="column",
                tip="空白 = 沒有量縱向電阻"),
              P("rxy", "Rxy 欄位（Hall）", "Bridge 2 Resistance (Ohms)", kind="column",
                tip="空白 = 沒有量 Hall"),
              P("branch", "對稱化方式", BRANCH[0], choices=BRANCH,
                tip="有磁滯（鐵磁、反常 Hall）一定要分開：上升支的 +B 配下降支的 −B，不然會做出假的反常 Hall 訊號"),
              P("hall_win", "Hall 擬合範圍 |B| (T)", "", kind="range",
                tip="用這個 |B| 範圍擬合 Rxy 的斜率；空白 = 全部（有反常 Hall 時取高場、已經飽和的那段）"),
              *TR.geometry_params(adv=False),
              RV.param(True, "對稱化 / 反對稱化"),
          ],
          compute=_compute,
          help="R–H 來回掃的資料：Rxx 對稱化 [R(+B)+R(−B)]/2（去掉混進來的 Hall）、Rxy 反對稱化 [R(+B)−R(−B)]/2"
               "（去掉接點沒對齊混進來的 Rxx）。算 MR(%)、Hall 斜率 → 載子濃度 n = 1/(e·R_H)；"
               "填了通道的寬 W、長 L 還會算片電阻和遷移率 μ = 1/(e·n·R□)。")
def ppms_rh(fig, items, p, data=None):
    rows = [r for r in (data or [])]
    if not rows:
        return Result(text="沒有資料")
    ax1 = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    warns, lines, recs, card = [], [], [], []
    multi = len(rows) > 1
    view = RV.view(p)

    def raw(ax, B, y, color, label):
        """原始資料：對比時淡色點（滑鼠不提示），只看原始時實線。"""
        if view == RV.BOTH:
            ax.plot(B, y, ".", ms=1.5, color=color, alpha=0.25, gid="nohover")
        elif view == RV.RAW:
            ax.plot(B, y, ".-", ms=2, lw=0.8, color=color, label=label)
    for i, r in enumerate(rows):
        it = r["item"]
        warns += [f"{it.label}：{w}" if multi else w for w in r["warn"]]
        if not r["ok"]:
            continue
        color = it.color if multi else "C0"
        xx, xy = r.get("xx"), r.get("xy")
        line = [f"{it.label}"]
        rec = {"檔案": it.label}
        if xx is not None:
            raw(ax1, r["B_raw"], (xx["R"] - xx["r0"]) / xx["r0"] * 100, color, f"{it.label}（原始）" if multi else "MR（原始）")
            if view != RV.RAW:
                ax1.plot(xx["B"], xx["mr"], "-", color=color, lw=1.4, label=it.label if multi else "MR（對稱化）")
            rs = r.get("r_sheet", np.nan)
            line.append(f"  Rxx(0) = {qd.fmt(xx['r0'])} Ω　MR(最大 |B| = {qd.fmt(np.max(np.abs(xx['B'])), 3)} T) = "
                        f"{qd.fmt(xx['mr'][np.argmax(np.abs(xx['B']))], 4)} %"
                        + (f"　R□ = {qd.fmt(rs)} Ω/□" if np.isfinite(rs) else ""))
            rec.update({"Rxx(0) (Ω)": xx["r0"], "R□ (Ω/□)": rs,
                        "MR 最大 |B| (%)": float(xx["mr"][np.argmax(np.abs(xx["B"]))])})
        if xy is not None:
            raw(ax2, r["B_raw"], xy["R"], color, f"{it.label}（原始）" if multi else "Rxy（原始）")
            if view != RV.RAW:
                ax2.plot(xy["B"], xy["anti"], "-", color=color, lw=1.4, label=it.label if multi else "Rxy（反對稱化）")
            if np.isfinite(xy["slope"]) and view != RV.RAW:
                bb = np.array([np.min(xy["B"]), np.max(xy["B"])])
                ax2.plot(bb, xy["slope"] * bb, "--", color=color, lw=0.9, gid="nohover")
            pct = xy["slope_err"] / abs(xy["slope"]) * 100 if xy["slope"] else np.nan
            pm = f" ± {pct:.2g}%" if np.isfinite(pct) and pct >= 0.01 else ""
            if not xy["seen"]:
                line.append(f"  ✗ 看不出 Hall 斜率：{qd.fmt(xy['slope'])} ± {qd.fmt(xy['slope_err'], 2)} Ω/T，和雜訊差不多，所以不算載子濃度")
                warns.append((f"{it.label}：" if multi else "") + "Rxy 的斜率和雜訊差不多，沒有算出載子濃度（接線、欄位有沒有選對？）")
            else:
                line.append(f"  Hall 斜率 R_H = {qd.fmt(xy['slope'])} Ω/T（{xy['npts']} 點）→ n = {qd.nice(xy['n2d'], 3)} cm⁻²{pm}"
                            f"（{xy['kind']}）" + (f"　μ = {qd.nice(xy['mu'], 4)} cm²/Vs" if np.isfinite(xy["mu"]) else ""))
            rec.update({"R_H (Ω/T)": xy["slope"], "R_H 誤差 (Ω/T)": xy["slope_err"], "n (cm⁻²)": xy["n2d"], "類型": xy["kind"], "μ (cm²/Vs)": xy["mu"]})
            if (not multi or i < 2) and xy["seen"]:
                pre = f"{it.label}：" if multi else ""
                card.append((pre + "n", f"{qd.nice(xy['n2d'], 3)} cm⁻²", xy["kind"] + pm))
                if np.isfinite(xy["mu"]):
                    card.append((pre + "μ", f"{qd.nice(xy['mu'], 3)} cm²/Vs", ""))
        lines += line
        recs.append(rec)
    ax1.set_xlabel("B (T)")
    ax1.set_ylabel("MR (%)")
    ax1.set_title("磁阻 MR")
    ax2.set_xlabel("B (T)")
    ax2.set_ylabel("Rxy (Ω)")
    ax2.set_title("Hall（虛線 = 擬合的斜率）")
    for ax in (ax1, ax2):
        ax.axhline(0, color="#9ca3af", lw=0.7)
        ax.axvline(0, color="#9ca3af", lw=0.7)
        if ax.lines and len(rows) <= 8:
            qd.legend(ax, fontsize=8)
    lines += ["", "載子類型依 Rxy 斜率的正負（> 0 = 電洞）；接線方向相反時正負也會相反。",
              "單一載子模型：n = 1/(e·R_H)；有兩種載子時 n、μ 只是有效值。"]
    return Result(text="\n".join(lines), tables={"RH": pd.DataFrame(recs)}, summary={"rows": recs},
                  warnings=list(dict.fromkeys(w for w in warns if w)), card=card,
                  hint={RV.BOTH: "淡色點 = 原始資料；實線 = 對稱化 / 反對稱化後",
                        RV.CORRECTED: "對稱化 / 反對稱化後（勾「顯示原始」可以看原始資料）",
                        RV.RAW: "原始資料（沒有對稱化）"}[view])
