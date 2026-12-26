"""SQUID：扣基板 / 樣品座背景（另外量一個只有基板的檔，內插到樣品的溫度或磁場再相減）。"""
import os

import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import rawview as RV
from ..core.magnet import subtract_background
from ..core.registry import P, Result, analysis
from ..core.transition import pick_tc, transition

AXES = ["溫度（M–T）", "磁場（M–H）"]


def _is_bg(it, key):
    keys = [k.strip().lower() for k in str(key or "").replace("，", ",").split(",") if k.strip()]
    name = os.path.basename(str(it.path)).lower()
    return any(k in name for k in keys)


def _compute(items, p, progress):
    warns = []
    bgs = [it for it in items if _is_bg(it, p["bg_key"])]
    samples = [it for it in items if it not in bgs]
    if not bgs:
        return dict(rows=[], warns=[f"選的檔案裡沒有檔名包含「{p['bg_key']}」的背景檔（同時選樣品和只有基板的檔）"])
    if not samples:
        return dict(rows=[], warns=["只選了背景檔：還要選樣品的檔"])
    xname = "Temperature (K)" if p["axis"] == AXES[0] else "Magnetic Field (Oe)"
    bg = bgs[0]
    if len(bgs) > 1:
        warns.append(f"有好幾個背景檔，用第一個：{bg.label}")
    try:
        bxc, byc, xb, mb = qd.get_xy(bg.data, xname, p["y"], warn=warns.append)
    except Exception as e:
        return dict(rows=[], warns=[f"背景檔：{e}"])
    rows = []
    for k, it in enumerate(samples):
        try:
            xc, yc, x, m = qd.get_xy(it.data, xname, p["y"], warn=warns.append)
        except Exception as e:
            warns.append(f"{it.label}：{e}")
            continue
        corr, bgi, n_out = subtract_background(x, m * p["scale"], xb, mb * p["bg_scale"])
        if n_out:
            warns.append(f"{it.label}：{n_out} 點超出背景檔的範圍（沒有扣、不畫）")
        tc = np.nan
        res = None
        if p["axis"] == AXES[0] and p.get("aux_tc", False):
            ok = np.isfinite(corr)
            if ok.sum() > 10:
                res = transition(x[ok], corr[ok])
                tc = pick_tc(res, "50%（中點）") if res.get("ok") else np.nan
        rows.append(dict(item=it, x=x, m=m * p["scale"], bg=bgi, corr=corr, tc=tc, res=res, xcol=xc, ycol=yc))
        progress(k + 1, len(samples), it.label)
    return dict(rows=rows, bg=bg, warns=warns)


@analysis("SQUID", "扣基板背景", group="參數萃取", icon="−bg", order=30,
          params=[
              P("axis", "對什麼內插", AXES[0], choices=AXES),
              P("y", "磁矩欄位", "Moment (emu)", kind="column"),
              P("bg_key", "背景檔的檔名包含", "bg, substrate, 基板",
                tip="同時選樣品和背景（只有基板 / 樣品座）的檔；檔名有這些字的當背景（逗號分開）"),
              P("scale", "樣品乘上", 1.0, adv=True),
              P("bg_scale", "背景乘上", 1.0, adv=True, tip="背景基板比樣品的基板大或小時（例如面積比）"),
              P("aux_tc", "扣完後找 Tc（M–T）", False, aux=True),
              RV.param(True, "扣基板背景"),
          ],
          compute=_compute,
          help="flake 放在 Si 基板上量 M–T / M–H 時，基板的抗磁 / 順磁背景常常比樣品大。另外量一片只有基板的"
               "（同樣的磁場、溫度範圍），兩個檔一起選：背景內插到樣品的溫度（或磁場）再相減。")
def squid_bg(fig, items, p, data=None):
    d = data or {"rows": [], "warns": []}
    rows = d["rows"]
    if not rows:
        return Result(text="沒有算出結果", warnings=d["warns"])
    ax1, ax2 = RV.panels(fig, p, vertical=False, sharex=False)    # 左：原始與背景；右：扣完（看「顯示原始」）
    xl = "Temperature (K)" if p["axis"] == AXES[0] else "Magnetic Field (Oe)"
    lines, card, recs = [f"背景檔：{d['bg'].label}"], [], []
    for r in rows:
        it = r["item"]
        o = np.argsort(r["x"])
        if ax1 is not None:
            ax1.plot(r["x"][o], r["m"][o], "-", color=it.color, lw=1.2, label=f"{it.label}（原始）")
            ax1.plot(r["x"][o], r["bg"][o], "--", color="#6b7280", lw=1.2, label="背景（內插）")
        if ax2 is not None:
            ax2.plot(r["x"][o], r["corr"][o], "-", color=it.color, lw=1.3, label=it.label)
        if np.isfinite(r["tc"]):
            if ax2 is not None:
                ax2.axvline(r["tc"], color=it.color, ls=":", lw=1)
            lines.append(f"{it.label}：扣完背景後 Tc（50%）= {r['tc']:.4g} K")
            if len(card) < 3:
                card.append(("Tc（扣背景）", f"{r['tc']:.4g} K", it.label if len(rows) > 1 else "50%"))
        ratio = np.nanmax(np.abs(r["bg"])) / max(np.nanmax(np.abs(r["corr"])), 1e-30)
        lines.append(f"{it.label}：背景最大 / 扣完最大 ≈ {ratio:.3g} 倍")
        recs += [{"檔案": it.label, xl: x, "原始 (emu)": m, "背景 (emu)": b, "扣完 (emu)": c}
                 for x, m, b, c in zip(r["x"], r["m"], r["bg"], r["corr"])]
    if ax1 is not None:
        ax1.set_xlabel(xl)
        ax1.set_ylabel("Moment (emu)")
        ax1.set_title("原始與背景")
    if ax2 is not None:
        ax2.set_xlabel(xl)
        ax2.set_ylabel("Moment − 背景 (emu)")
        ax2.set_title("扣完背景")
    for ax in (a for a in (ax1, ax2) if a is not None):
        ax.axhline(0, color="#9ca3af", lw=0.7)
        if len(ax.lines) <= 12:
            qd.legend(ax, fontsize=8)
    return Result(text="\n".join(lines), tables={"bg_subtracted": pd.DataFrame(recs)},
                  summary={"Tc": {r["item"].label: r["tc"] for r in rows}}, warnings=d["warns"], card=card)

