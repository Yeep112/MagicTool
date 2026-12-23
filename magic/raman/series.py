"""線掃描 / 深度 / 變溫 / 時間序列（一個檔裡好幾條光譜，例如 Renishaw 的 .wdf）：位置 × 波數的色圖，
下面是選定範圍內那個峰的位置（或高度、寬度）怎麼變。"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..core.registry import P, Result, analysis
from .mapping import CMAPS, UNITS, fast_peaks

NAME = "線掃描 / 序列（色圖）"
QTY = {"峰位": "pos", "強度（高度）": "height", "峰寬（FWHM）": "fwhm", "面積": "area"}
SCALE = ["原始強度", "每條扣掉最低、最高 = 1"]


def edges(x):
    """每一條光譜中心 → 色塊的邊界（間距不一樣也畫在對的位置）。"""
    x = np.asarray(x, float)
    if x.size == 1:
        return np.array([x[0] - 0.5, x[0] + 0.5])
    mid = (x[1:] + x[:-1]) / 2
    return np.concatenate([[x[0] - (mid[0] - x[0])], mid, [x[-1] + (x[-1] - mid[-1])]])


@analysis("Raman", NAME, group="參數萃取", icon="▤", order=75,
          params=[
              P("x_range", "顯示範圍 (cm⁻¹)", "", kind="range", tip="例如「1500, 2800」；空白 = 全部"),
              P("peak_range", "追蹤的峰 (cm⁻¹)", "", kind="range", tip="在這個範圍裡找最高的峰；空白 = 平均光譜最高的那一個"),
              P("qty", "下面畫什麼", "峰位", choices=list(QTY)),
              P("scale", "顏色", SCALE[1], choices=SCALE, tip="「最高 = 1」看峰怎麼移動；「原始強度」看強弱"),
              P("cmap", "色盤", "viridis", choices=CMAPS),
              P("min_snr", "訊號門檻（倍雜訊）", 5.0, tip="峰的高度低於雜訊的幾倍就不畫"),
          ],
          help="一個檔裡有好幾條光譜時（Renishaw .wdf 的線掃描、深度、變溫、時間序列）：上面是位置 × 波數的色圖，"
               "下面是那個峰的位置、強度或寬度怎麼變。方格的 mapping 請用「Raman mapping（分布圖）」。")
def raman_series(fig, items, p, data=None):
    it = next((i for i in items if (i.data.header or {}).get("series")), None)
    if it is None:
        return Result(text="選的檔案裡只有一條光譜（或是方格的 mapping）。這個功能看的是線掃描、深度、變溫、時間序列的檔案。",
                      warnings=["選的檔案裡沒有線掃描或序列"])
    s = it.data.header["series"]
    o = np.argsort(s["x"], kind="stable")
    x, w, sp = s["x"][o], s["w"], np.asarray(s["spec"], float)[o]
    empty = np.ptp(sp, axis=1) == 0                       # 整條都一樣（沒量到、中途停掉）：留白，不要畫成最暗的顏色
    lo, hi = p["x_range"] or (None, None)
    m = (w >= (w[0] if lo is None else lo)) & (w <= (w[-1] if hi is None else hi))
    if m.sum() < 7:
        return Result(text=f"顯示範圍裡沒有資料（這個檔是 {w[0]:.0f} 到 {w[-1]:.0f} cm⁻¹）", warnings=["顯示範圍裡沒有資料"])
    a, b = p["peak_range"] or (None, None)
    auto = a is None and b is None
    if auto:
        mean = sp[~empty][:, m].mean(axis=0) if not empty.all() else sp[:, m].mean(axis=0)
        k = max(5, m.sum() // 20)                        # 扣掉慢慢變的背景再找最高的
        c = w[m][int(np.argmax(mean - np.interp(np.arange(mean.size), np.arange(0, mean.size, k), [
            mean[i:i + k].min() for i in range(0, mean.size, k)])))]
        a, b = c - 40, c + 40
    a, b = w[0] if a is None else a, w[-1] if b is None else b
    f = fast_peaks(w, sp, a, b)
    ok = np.isfinite(f["snr"]) & (f["snr"] >= float(p["min_snr"] or 0))
    v = np.where(ok, f[QTY[p["qty"]]], np.nan)
    z = sp[:, m]
    if p["scale"] == SCALE[1]:
        base = z.min(axis=1, keepdims=True)
        z = (z - base) / np.maximum(np.ptp(z, axis=1)[:, None], 1e-12)
    z = np.where(empty[:, None], np.nan, z)
    ax, ax2 = fig.subplots(2, 1, height_ratios=[2, 1], sharex=True)
    im = ax.pcolormesh(edges(x), edges(w[m]), z.T, cmap=p["cmap"], shading="flat", rasterized=True)
    ax.grid(False)
    fig.colorbar(im, ax=[ax, ax2], label="強度（最高 = 1）" if p["scale"] == SCALE[1] else "Intensity", fraction=0.05, pad=0.02)
    ax.set_ylabel("Raman shift (cm$^{-1}$)")
    ax.set_title(f"{it.label}（{s['kind']}，{len(x)} 條光譜）")
    for q in (a, b):
        if w[m][0] < q < w[m][-1]:
            ax.axhline(q, color="white", lw=0.8, ls="--", alpha=0.8)
    ax2.plot(x, v, "o-", ms=3, lw=1, color=it.color)
    unit = UNITS.get(p["qty"], "")
    ax2.set_ylabel(p["qty"] + (f" ({unit})" if unit else ""))
    ax2.set_xlabel(s["label"])
    tab = pd.DataFrame({s["label"]: x, "峰位 (cm⁻¹)": f["pos"], "強度（高度）": f["height"], "FWHM (cm⁻¹)": f["fwhm"],
                        "面積": f["area"], "訊號 / 雜訊": f["snr"]})
    warns = [f"{int(empty.sum())} 條光譜是空的（整條都一樣），圖上留白"] if empty.any() else []
    n = int(ok.sum())
    text = [f"{it.label}：{s['kind']}，{len(x)} 條光譜，{s['label']} {x[0]:.4g} 到 {x[-1]:.4g}",
            f"峰在 {a:.0f} 到 {b:.0f} cm⁻¹ 裡找" + ("（自動選平均光譜最高的峰，可以自己填範圍）" if auto else ""),
            f"找得到峰的有 {n} 條（訊號門檻 {p['min_snr']:g} 倍雜訊）"]
    summ = {"n": len(x), "n_ok": n, "kind": s["kind"], "peak_range": [float(a), float(b)]}
    card = []
    if n:
        g = v[ok]
        text.append(f"{p['qty']}：平均 {g.mean():.5g} {unit}，最小 {g.min():.5g}，最大 {g.max():.5g}")
        summ.update(mean=float(g.mean()), min=float(g.min()), max=float(g.max()), qty=p["qty"])
        card = [(p["qty"], f"{g.min():.5g} – {g.max():.5g} {unit}".strip(), f"{n} 條")]
    else:
        warns.append("這個範圍裡找不到夠明顯的峰：改「追蹤的峰」或把訊號門檻調低")
    if len(items) > 1:
        warns.append(f"一次只畫一個檔：畫的是 {it.label}")
    return Result(text="\n".join(text), tables={"series": tab}, summary=summ, warnings=warns, card=card)
