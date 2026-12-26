"""線掃描 / 深度 / 變溫 / 時間序列（一個檔裡好幾條光譜，例如 Renishaw 的 .wdf）：位置 × 波數的色圖，
下面是選定範圍內那個峰的位置（或高度、寬度）怎麼變。"""
from __future__ import annotations

import numpy as np
from ..core.lazy import pd

from ..core.registry import P, Result, analysis
from . import materials as M
from .mapping import CMAPS, UNITS, fast_peaks, fit_peaks
from .strain_doping import SHIFT_NOTE, decompose, decompose_errors, shift_effect

NAME = "線掃描 / 序列（色圖）"
QTY = {"峰位": "pos", "強度（高度）": "height", "峰寬（FWHM）": "fwhm", "面積": "area"}
STRAIN, DOPING = "應變 ε（石墨烯）", "摻雜 n（石墨烯）"
FROM_FILE = "照檔案寫的"
GRAPHENE = "石墨烯 / 石墨"
SCALE = ["原始強度", "每條扣掉最低、最高 = 1"]


def edges(x):
    """每一條光譜中心 → 色塊的邊界（間距不一樣也畫在對的位置）。"""
    x = np.asarray(x, float)
    if x.size == 1:
        return np.array([x[0] - 0.5, x[0] + 0.5])
    mid = (x[1:] + x[:-1]) / 2
    return np.concatenate([[x[0] - (mid[0] - x[0])], mid, [x[-1] + (x[-1] - mid[-1])]])


def strain_doping(w, sp, ev, min_snr, progress=None):
    """每一條石墨烯光譜的 G、2D（Lorentz 擬合，和單一光譜一樣）→ 應變 ε（%）、電洞摻雜 n（10¹² cm⁻²）。
    係數和原點同「應變 / 摻雜分解」、mapping（Lee 2012；ω2D 的原點依雷射能量移動 100 cm⁻¹/eV）。"""
    m = M.get(GRAPHENE)
    ps = {q["name"]: q for q in M.shifted(m, ev)}
    f = {k: fit_peaks(w, sp, ps[k], [q for q in ps.values() if q["name"] != k], progress=progress, label=f"擬合 {k}")
         for k in ("G", "2D")}
    origin = (1581.6, 2676.9 + 100.0 * (ev - 2.410))
    with np.errstate(all="ignore"):
        ok = np.all([np.isfinite(f[k]["pos"]) & (f[k]["snr"] >= min_snr) for k in f], axis=0)
    eps, n = decompose(f["G"]["pos"], f["2D"]["pos"], origin)
    se, sn = decompose_errors(f["G"]["pos_err"], f["2D"]["pos_err"])
    return dict(eps_err=np.where(ok, se, np.nan), n_err=np.where(ok, sn, np.nan), G=f["G"]["pos"], D2=f["2D"]["pos"], eps=np.where(ok, eps, np.nan), n=np.where(ok, n, np.nan), ok=ok, origin=origin)


def pick(items, p):
    """第一個有好幾條光譜的檔 → (項目, series, x, 波數, 光譜)：依位置排好、只留「只看哪一段」；沒有這種檔 → None。"""
    it = next((i for i in items if (i.data.header or {}).get("series")), None)
    if it is None:
        return None
    s = it.data.header["series"]
    o = np.argsort(s["x"], kind="stable")
    x, sp = s["x"][o], np.asarray(s["spec"], float)[o]
    lo, hi = p["pos_range"] or (None, None)
    keep = (x >= (-np.inf if lo is None else lo)) & (x <= (np.inf if hi is None else hi))
    return it, s, x[keep], s["w"], sp[keep]


def compute(items, p, progress):
    """應變、摻雜要一條一條擬合（慢）：在背景算好。其他的很快，畫的時候再算。"""
    got = pick(items, p) if p["qty"] in (STRAIN, DOPING) else None
    if got is None:
        return None
    _it, s, x, w, sp = got
    if not len(x) or not (w[0] < 1540 and w[-1] > 2740):
        return None
    nm = s.get("laser_nm")
    ev = M.LASERS.get(p["laser"]) or (1239.842 / nm if nm else 2.331)
    return dict(strain_doping(w, sp, ev, float(p["min_snr"] or 0), progress), ev=ev,
                guess=p["laser"] == FROM_FILE and not nm)


@analysis("Raman", NAME, group="參數萃取", icon="▤", order=75,
          params=[
              P("x_range", "顯示範圍 (cm⁻¹)", "", kind="range", tip="例如「1500, 2800」；空白 = 全部"),
              P("peak_range", "追蹤的峰 (cm⁻¹)", "", kind="range", tip="在這個範圍裡找最高的峰；空白 = 平均光譜最高的那一個"),
              P("pos_range", "只看哪一段", "", kind="range", tip="橫軸的範圍（位置、深度、溫度或時間），例如「5, 20」；空白 = 全部"),
              P("qty", "下面畫什麼", "峰位", choices=list(QTY) + [STRAIN, DOPING],
                tip="應變、摻雜：每一條都擬合 G 和 2D 再換算（只適用石墨烯、電洞摻雜）"),
              P("scale", "顏色", SCALE[1], choices=SCALE, tip="「最高 = 1」看峰怎麼移動；「原始強度」看強弱"),
              P("cmap", "色盤", "viridis", choices=CMAPS),
              P("min_snr", "訊號門檻（倍雜訊）", 5.0, tip="峰的高度低於雜訊的幾倍就不畫"),
              P("laser", "雷射（算應變、摻雜用）", FROM_FILE, choices=[FROM_FILE] + list(M.LASERS), adv=True,
                tip="2D 的原點會跟著雷射移動（約 100 cm⁻¹/eV）"),
          ],
          compute=compute,
          help="一個檔裡有好幾條光譜時（Renishaw .wdf 的線掃描、深度、變溫、時間序列）：上面是位置 × 波數的色圖，"
               "下面是那個峰的位置、強度或寬度怎麼變。方格的 mapping 請用「Raman mapping（分布圖）」。")
def raman_series(fig, items, p, data=None):
    got = pick(items, p)
    if got is None:
        return Result(text="選的檔案裡只有一條光譜（或是方格的 mapping）。這個功能看的是線掃描、深度、變溫、時間序列的檔案。",
                      warnings=["選的檔案裡沒有線掃描或序列"])
    it, s, x, w, sp = got
    if not len(x):
        return Result(text=f"「只看哪一段」裡沒有光譜（{s['label']} 是 {min(s['x']):.4g} 到 {max(s['x']):.4g}）",
                      warnings=["選的那一段裡沒有光譜"])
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
    warns, note, sd = [], "", None
    if p["qty"] in (STRAIN, DOPING):
        sd = data
        if sd is None:
            return Result(text="應變、摻雜要同時有 G（約 1580）和 2D（約 2680 cm⁻¹）兩個峰，"
                               f"這個檔只有 {w[0]:.0f} 到 {w[-1]:.0f} cm⁻¹", warnings=["光譜範圍裡沒有 G 和 2D 兩個峰"])
        if sd["guess"]:
            warns.append("檔案沒有寫雷射波長：當成 532 nm 算，不是的話請在進階設定選")
        ok, v = sd["ok"], sd["eps"] if p["qty"] == STRAIN else sd["n"]
        note = (f"原點 ({sd['origin'][0]:.1f}, {sd['origin'][1]:.1f}) cm⁻¹（雷射 {1239.842 / sd['ev']:.1f} nm）；"
                "Lee 2012 的係數，只適用電洞摻雜")
        if ok.any() and np.nanmedian(sd["n"]) < -0.5:
            warns.append("算出負的摻雜：可能是電子摻雜（這個方法不適用），或原點、雷射不對")
    else:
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
    for q in (a, b) if sd is None else ():
        if w[m][0] < q < w[m][-1]:
            ax.axhline(q, color="white", lw=0.8, ls="--", alpha=0.8)
    ve = None if sd is None else sd["eps_err" if p["qty"] == STRAIN else "n_err"]
    if ve is not None and np.isfinite(ve).any():                 # v0.105：擬合誤差畫成淡色的帶子（點多，誤差棒會擠在一起）
        ax2.fill_between(x, v - ve, v + ve, color=it.color, alpha=0.18, lw=0, gid="nohover")
    ax2.plot(x, v, "o-", ms=3, lw=1, color=it.color)
    unit = {STRAIN: "%", DOPING: "10¹² cm⁻²"}.get(p["qty"]) or UNITS.get(p["qty"], "")
    if sd is not None:
        ax2.axhline(0, color="#9ca3af", lw=0.8, gid="nohover")
    ax2.set_ylabel(p["qty"] + (f" ({unit})" if unit else ""))
    ax2.set_xlabel(s["label"])
    tab = pd.DataFrame({s["label"]: x, "峰位 (cm⁻¹)": f["pos"], "強度（高度）": f["height"], "FWHM (cm⁻¹)": f["fwhm"],
                        "面積": f["area"], "訊號 / 雜訊": f["snr"]})
    if sd is not None:
        tab["ωG (cm⁻¹)"], tab["ω2D (cm⁻¹)"], tab["應變 ε (%)"], tab["電洞摻雜 n (10¹² cm⁻²)"] = sd["G"], sd["D2"], sd["eps"], sd["n"]
        tab["ε 誤差 (%)"], tab["n 誤差 (10¹² cm⁻²)"] = sd["eps_err"], sd["n_err"]
    if empty.any():
        warns.append(f"{int(empty.sum())} 條光譜是空的（整條都一樣），圖上留白")
    n = int(ok.sum())
    text = [f"{it.label}：{s['kind']}，{len(x)} 條光譜，{s['label']} {x[0]:.4g} 到 {x[-1]:.4g}",
            note if sd is not None else
            f"峰在 {a:.0f} 到 {b:.0f} cm⁻¹ 裡找" + ("（自動選平均光譜最高的峰，可以自己填範圍）" if auto else ""),
            f"找得到峰的有 {n} 條（訊號門檻 {p['min_snr']:g} 倍雜訊）"]
    summ = {"n": len(x), "n_ok": n, "kind": s["kind"], "peak_range": [float(a), float(b)]}
    card = []
    if n:
        g = v[ok]
        text.append(f"{p['qty']}：平均 {g.mean():.5g} {unit}，最小 {g.min():.5g}，最大 {g.max():.5g}")
        if ve is not None:
            text.append(f"每一條的擬合誤差：中位數 ± {np.nanmedian(ve[ok]):.2g} {unit}（圖上淡色的帶子）。" + SHIFT_NOTE.format(*shift_effect()))
        summ.update(mean=float(g.mean()), min=float(g.min()), max=float(g.max()), qty=p["qty"])
        card = [(p["qty"], f"{g.min():.5g} – {g.max():.5g} {unit}".strip(), f"{n} 條")]
    else:
        warns.append("找不到夠明顯的 G 或 2D 峰：把訊號門檻調低" if sd is not None else
                     "這個範圍裡找不到夠明顯的峰：改「追蹤的峰」或把訊號門檻調低")
    if len(items) > 1:
        warns.append(f"一次只畫一個檔：畫的是 {it.label}")
    return Result(text="\n".join(text), tables={"series": tab}, summary=summ, warnings=warns, card=card)
