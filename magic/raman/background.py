"""Raman：背景扣除比較（多項式只用無峰區 / ALS / 指數），可匯出扣背景後的光譜。"""
import numpy as np
from ..core.lazy import pd

from ..core import rawview as RV
from ..core.peaks import BASELINES, MANUAL, baseline
from ..core.registry import P, Result, analysis
from ..core.units import decimate, in_range
from ._common import anchor_kw, parse_windows, prep, prep_changed, prep_params, raw_xy


NEG_MANY = 0.05          # 扣背景後明顯低於 0 的點超過 5% 才提醒「背景太高」


def _compute(items, p, progress):
    out = []
    excl = parse_windows(p["exclude"])
    methods = BASELINES[1:]
    for k, it in enumerate(items):
        x, y, pre = prep(it.data, p)
        bgs = {}
        for mth in methods:
            if mth == MANUAL and not it.data.header.get("anchors") and p["method"] != MANUAL:
                continue                                 # 沒有錨點就不畫手動背景（除非選的就是它）
            try:
                bgs[mth] = baseline(x, y, mth, degree=int(p["degree"]), exclude=excl, lam=p["lam"], p=p["p"],
                                    **anchor_kw(it.data))
            except Exception as e:                      # 某個方法失敗不影響其他方法
                bgs[mth] = np.full_like(y, np.nan)
                bgs[mth + "（失敗）"] = str(e)
        out.append(dict(item=it, x=x, y=y, bgs=bgs, pre=pre))
        progress(k + 1, len(items), it.label)
    return out


@analysis("Raman", "背景扣除", group="參數萃取", icon="BG", order=20,
          params=[
              P("method", "使用的背景", BASELINES[1], choices=BASELINES[1:]),
              P("degree", "多項式階數", 3),
              P("exclude", "有峰的範圍（不用來擬合背景）", "1320-1400, 1540-1630, 2620-2780"),
              P("lam", "ALS 平滑度 λ", 1e5, tip="越大越平滑（10⁴–10⁷）"),
              P("p", "ALS 不對稱 p", 0.01, tip="越小越貼近底部（0.001–0.05）"),
              RV.param(True, tip="打開 = 上面畫原始光譜和背景擬合、下面畫扣背景後；關掉 = 只畫扣背景後的光譜（一張大圖）。"
                                 "存圖時可以另外選存原始、修正後或對比"),
              P("aux_compare", "同時畫出其他背景方法", False, aux=True, tip="原始那張圖裡，也畫出其他背景方法（比較用）"),
              *prep_params(),
              P("x_range", "顯示範圍 (cm⁻¹)", "", kind="range"),
          ],
          compute=_compute,
          help="比較幾種背景的擬合結果，選一種扣除。匯出的 CSV 有原始、背景、扣背景後三欄。"
               "多項式與指數只用「有峰的範圍」以外的點擬合，背景不會被峰拉高。")
def raman_background(fig, items, p, data=None):
    rows = data or []
    if not rows:
        return Result(text="沒有資料")
    ax1, ax2 = RV.panels(fig, p)                         # 上：原始 + 背景擬合；下：扣背景後（看「顯示原始」與存圖的選擇）
    tables, lines, warns = {}, [], []
    neg_max = 0.0
    style = {BASELINES[1]: "#e4572e", BASELINES[2]: "#17a398", BASELINES[3]: "#7c3aed", MANUAL: "#f2a541"}
    for k, r in enumerate(rows):
        x, y = r["x"], r["y"]
        m = in_range(x, p["x_range"])
        xs, ys = decimate(x[m], y[m])
        if ax1 is not None:
            if len(rows) == 1 and prep_changed(r["item"].data, p):    # 有編修 / 前處理：原始檔淡淡地畫在後面
                x0, y0 = raw_xy(r["item"].data)
                m0 = in_range(x0, p["x_range"])
                xs0, ys0 = decimate(x0[m0], y0[m0])
                ax1.plot(xs0, ys0, color="#cbd5e1", lw=1.6, label="原始檔（編修前）", zorder=1)
            single_raw = "原始" if not prep_changed(r["item"].data, p) else "前處理後"
            ax1.plot(xs, ys, color=r["item"].color, lw=1, label=r["item"].label if len(rows) > 1 else single_raw)
        for mth, bg in r["bgs"].items():
            if mth.endswith("（失敗）"):
                warns.append(f"{r['item'].label}：{mth} {bg}")
                continue
            if ax1 is not None and (mth == p["method"] or (p.get("aux_compare", False) and k == 0)):
                ax1.plot(x[m], bg[m], "--" if mth == p["method"] else ":", color=style.get(mth, "k"),
                         lw=1.6 if mth == p["method"] else 1.1, label=mth if k == 0 else None, gid="nohover")
        bg = r["bgs"][p["method"]]
        corr = y - bg
        xs, cs = decimate(x[m], corr[m])
        if ax2 is not None:
            ax2.plot(xs, cs, color=r["item"].color, lw=1.1, label=r["item"].label)
        tables[f"corrected_{r['item'].label}"] = pd.DataFrame(
            {"Raman shift (cm-1)": x, "Intensity raw": y, "Baseline": bg, "Intensity corrected": corr})
        neg = float(np.mean(corr < -3 * np.std(np.diff(y)) / np.sqrt(2)))
        neg_max = max(neg_max, neg)
        lines.append(f"{r['item'].label}：{p['method']}，扣除後低於 0 的點約 {neg * 100:.1f}%")
        lines += [f"  ‧ {n}" for n in r.get("pre", []) if not n.startswith("⚠")]
        warns += [f"{r['item'].label}：{n}" for n in r.get("pre", []) if n.startswith("⚠")]
    if len(rows) == 1:                                   # 單一檔案：檔名當標題，放在最上面那張（只存分析完的圖也有）
        (ax1 if ax1 is not None else ax2).set_title(rows[0]["item"].label)
    if ax1 is not None:
        ax1.set_ylabel("Intensity")
        ax1.legend(fontsize=8)
        if ax2 is None:
            ax1.set_xlabel("Raman shift (cm$^{-1}$)")
    else:
        lines.append("（原始的圖收起來了：勾「顯示原始（修正前）」可以看原始光譜和背景擬合）")
    if ax2 is not None:
        ax2.axhline(0, color="#9ca3af", lw=0.8)
        ax2.set_xlabel("Raman shift (cm$^{-1}$)")
        ax2.set_ylabel(f"扣背景後（{p['method']}）")
        if len(rows) <= 12:
            ax2.legend(fontsize=8)
    if neg_max > NEG_MANY:                               # v0.86：以前不管幾 % 都寫這句（0.0% 也寫「很多」，自相矛盾）
        lines.append("\n低於 0 的點很多：背景太高（多項式階數太高、或排除範圍沒有蓋到峰）")
    return Result(text="\n".join(lines), tables=tables, warnings=warns)
