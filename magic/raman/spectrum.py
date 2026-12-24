"""Raman 快速檢視：光譜疊圖（可平移、正規化、扣背景）。"""
import numpy as np

from ..core import rawview as RV
from ..core.peaks import BASELINES, baseline
from ..core.registry import P, Result, analysis
from ..core.units import decimate, in_range
from ._common import anchor_kw, parse_windows, prep, prep_changed, prep_params, raw_xy


@analysis("Raman", "光譜檢視", group="快速檢視", icon="∿", order=10,
          params=[
              P("x_range", "顯示範圍 (cm⁻¹)", "", kind="range", tip="例如「1100, 3000」；空白 = 全部"),
              P("baseline", "背景", BASELINES[0], choices=BASELINES),
              P("degree", "多項式階數", 3),
              P("exclude", "背景排除範圍", "1320-1400, 1540-1630, 2620-2780", tip="有峰的範圍，多項式 / 指數背景不會用這些點"),
              P("normalize", "正規化", "不正規化", choices=["不正規化", "最大值 = 1"]),
              P("stack", "疊圖方式", "疊在一起", choices=["疊在一起", "自動往上平移（不重疊）", "固定平移量"],
                tip="點圖例可以隱藏 / 顯示某一條；圖例可以拖曳移動"),
              P("offset", "固定平移量", 0.0, tip="「固定平移量」時每條曲線往上移多少（正規化後的單位）"),
              *prep_params(),
              RV.param(False, "扣背景、正規化、平移、去宇宙射線、Si 校正、橡皮擦"),
          ],
          help="一次看好幾條光譜。可以扣背景、正規化、平移疊圖。勾「顯示原始」可以和原始檔的光譜上下對比。")
def raman_spectrum(fig, items, p, data=None):
    changed = (p["baseline"] != BASELINES[0] or p["normalize"] != "不正規化" or p["stack"] != "疊在一起"
               or any(prep_changed(it.data, p) for it in items))
    v = RV.view(p) if changed else RV.CORRECTED        # 沒有任何修正：原始 = 修正後，只畫一張
    if v == RV.CORRECTED:
        ax_raw, ax = None, fig.add_subplot()
    else:
        ax_raw, ax = RV.panels(fig, p)
    if ax_raw is not None:                             # 原始檔：沒有扣背景、正規化、平移、編修
        for it in items:
            x0, y0 = raw_xy(it.data)
            m0 = in_range(x0, p["x_range"])
            if m0.any():
                xs0, ys0 = decimate(x0[m0], y0[m0])
                ax_raw.plot(xs0, ys0, color=it.color, lw=1.0, label=it.label)
        ax_raw.set_ylabel("Intensity（原始）")
        if ax is None:
            ax_raw.set_xlabel("Raman shift (cm$^{-1}$)")
            if len(items) <= 15:
                ax_raw.legend(fontsize=8)
            return Result(text="原始檔的光譜（沒有扣背景、正規化、平移、編修）",
                          warnings=[f"{it.label}：{n}" for it in items for n in it.data.notes if "略過" not in n])
    lines, warns = [], []
    shift, drawn, prev_top, span = 0.0, 0, 0.0, 1.0
    for k, it in enumerate(items):
        x, y, pre = prep(it.data, p)
        warns += [f"{it.label}：{n}" for n in pre if n.startswith("⚠")]
        lines += [f"{it.label}：{n}" for n in pre if not n.startswith("⚠")]
        if p["baseline"] != BASELINES[0]:
            try:
                y = y - baseline(x, y, p["baseline"], degree=int(p["degree"]), exclude=parse_windows(p["exclude"]),
                                 **anchor_kw(it.data))
            except ValueError as e:
                warns.append(f"{it.label}：{e}（這條沒有扣背景）")
        m = in_range(x, p["x_range"])
        if not m.any():
            warns.append(f"{it.label}：顯示範圍內沒有資料")
            continue
        xs, ys = x[m], y[m]
        if p["normalize"] == "最大值 = 1":
            top = np.nanmax(ys)
            if top > 0:
                ys = ys / top
        xs, ys = decimate(xs, ys)
        if p["stack"] == "固定平移量":
            shift = k * p["offset"]
        elif p["stack"].startswith("自動") and drawn:
            shift += prev_top - float(np.nanmin(ys)) + 0.05 * span
        ax.plot(xs, ys + shift, color=it.color, lw=1.1, label=it.label)
        prev_top = float(np.nanmax(ys)) + shift
        span = float(np.nanmax(ys) - np.nanmin(ys)) or 1.0
        drawn += 1
        lines.append(f"{it.label}：{x.size} 點，{x.min():.1f}–{x.max():.1f} cm⁻¹")
        warns += [f"{it.label}：{n}" for n in it.data.notes if "略過" not in n]      # 標題列本來就會略過，不是警告
    ax.set_xlabel("Raman shift (cm$^{-1}$)")
    ax.set_ylabel("Intensity" + ("（正規化）" if p["normalize"] != "不正規化" else "") +
                  ("（平移疊圖）" if p["stack"] != "疊在一起" else "") +
                  ("（已扣背景）" if p["baseline"] != BASELINES[0] else ""))
    if len(items) <= 15:
        ax.legend(fontsize=8)
    return Result(text="\n".join(lines), warnings=warns)
