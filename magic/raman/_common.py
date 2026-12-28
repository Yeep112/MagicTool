"""Raman 共用：讀光譜、扣背景、找 G / 2D / hBN / D 峰。"""
from __future__ import annotations

import re

import numpy as np

from ..core.peaks import BASELINES, PROFILES, baseline, clipped, fit_peak, width_at_mean, window_area
from ..core.registry import P
from ..core.units import in_range
from ..readers.raman_txt import xy

PEAKS = [("G", "G_win", True), ("2D", "D2_win", True), ("hBN", "hBN_win", "hbn"), ("D", "D_win", "D")]
LAYER_NOTE = "參考：單層石墨烯通常 2D 是單一 Lorentzian、FWHM ≈ 24–35 cm⁻¹，且 I(2D)/I(G) > 2；多層的 2D 較寬、比值較小。"
SI_REF = 520.7
HBN_BULK = 1366.0


def prep_params():
    """前處理（每個用到光譜的分析共用）：自動去宇宙射線、用 Si 峰校正位移。"""
    return [
        P("despike", "自動去除宇宙射線", False,
          tip="又窄（1–3 點）又高的尖峰用旁邊的點內插補掉；真峰很窄時可能被誤刪，結果會列出刪了幾個"),
        P("si_cal", "用 Si 520.7 cm⁻¹ 校正位移", False,
          tip="光譜裡有基板的 Si 峰時：找出 Si 峰的位置，把整條光譜平移到 520.7 cm⁻¹（儀器漂移、不同天量的才比得了）"),
        P("smooth", "平滑（點數，0 = 不平滑）", 0,
          tip="Savitzky–Golay：每一點用前後幾點擬合二次曲線，雜訊變小、峰位不會偏；點數越多越平滑，但峰會變矮、變寬。"
              "建議 5–11 點；要量 FWHM 時點數不要比峰寬的點數多"),
    ]


def raw_xy(ds):
    """原始檔的光譜（沒有橡皮擦、去宇宙射線、Si 校正）。"""
    return xy(getattr(ds, "raw", ds))


def prep_changed(ds, p):
    """前處理有改到資料嗎（編修、去宇宙射線、Si 校正）。"""
    return bool(getattr(ds, "raw", None) is not None or p.get("despike") or p.get("si_cal") or smooth_points(p))


def smooth_points(p, n=None):
    """平滑的視窗點數（奇數、至少 5；0 = 不平滑）。"""
    try:
        k = int(p.get("smooth") or 0)
    except (TypeError, ValueError):
        return 0
    if k < 3:
        return 0
    k = max(5, k + (1 - k % 2))
    if n is not None:
        k = min(k, n - (1 - n % 2))
        if k < 5:
            return 0
    return k


def prep(ds, p):
    """讀光譜並做前處理。回傳 (x, y, notes)。"""
    x, y = xy(ds)
    notes = []
    if p.get("despike"):
        from .spikes import find_spikes
        sp = find_spikes(y)
        if sp:
            y = np.array(y, float)
            bad = np.zeros(y.size, bool)
            for a, b in sp:
                bad[a:b + 1] = True
            idx = np.arange(y.size)
            y[bad] = np.interp(idx[bad], idx[~bad], y[~bad])
            notes.append(f"去除宇宙射線 {len(sp)} 個（{', '.join(f'{x[a]:.0f}' for a, _ in sp[:6])} cm⁻¹）")
    if p.get("si_cal"):
        f = fit_peak(x, y, (505.0, 535.0), fit=True)
        if f["ok"] and abs(f["pos"] - SI_REF) < 12:
            shift = SI_REF - f["pos"]
            x = np.asarray(x, float) + shift
            notes.append(f"已用 Si 峰校正：{f['pos']:.2f} → 520.7 cm⁻¹（全部平移 {shift:+.2f}）")
        else:
            notes.append("⚠ 找不到 Si 峰（505–535 cm⁻¹），沒有校正")
    k = smooth_points(p, len(y))
    if k:
        from scipy.signal import savgol_filter
        y = savgol_filter(np.asarray(y, float), k, 2)
        notes.append(f"平滑：Savitzky–Golay {k} 點（二次）")
    return np.asarray(x, float), np.asarray(y, float), notes


def layer_hint(r):
    """依 2D 峰形與比值、hBN 位移給層數的參考（不是判定）。"""
    out = []
    f2, fg = r["fits"].get("2D"), r["fits"].get("G")
    if any(f and f.get("clipped") for f in (f2, fg)):
        out.append(("石墨烯", "看不出來", "峰頂被削平，半高寬和比值不準"))
    elif f2 and f2["ok"] and np.isfinite(f2["fwhm"]):
        single = f2["fwhm"] <= 35 and (not np.isfinite(r["ratio"]) or r["ratio"] >= 1.5)
        out.append(("石墨烯", "可能是單層" if single else "多層或有應力 / 摻雜",
                    f"2D FWHM {f2['fwhm']:.1f} cm⁻¹、I(2D)/I(G) {fmt(r['ratio'], 2)}"))
    fh = r["fits"].get("hBN")
    if fh and fh["ok"] and np.isfinite(fh["pos"]):
        d = fh["pos"] - HBN_BULK
        tag = "可能是單層" if d >= 2.5 else ("可能是雙層" if d >= 0.8 else "多層（接近塊材）")
        out.append(("hBN", tag, f"峰位 {fh['pos']:.1f}（塊材 ~1366，單層最多 +4、雙層 +1）"))
    return out


def parse_windows(text):
    """「1320-1400, 1540-1630」→ [(1320, 1400), (1540, 1630)]"""
    out = []
    for a, b in re.findall(r"(\d+(?:\.\d+)?)\s*[-–~～]\s*(\d+(?:\.\d+)?)", str(text or "")):
        lo, hi = sorted((float(a), float(b)))
        out.append((lo, hi))
    return out


def peak_params():
    return [
        P("baseline", "背景", BASELINES[1], choices=BASELINES,
          tip="多項式只用沒有峰的點擬合（不會被峰拉高）；ALS 自動貼近底部；手動 = 用「✎ 編修光譜」點的錨點"),
        P("degree", "多項式階數", 3),
        P("G_win", "G 峰範圍 (cm⁻¹)", "1550, 1620", kind="range"),
        P("D2_win", "2D 峰範圍 (cm⁻¹)", "2620, 2760", kind="range"),
        P("hbn", "也找 hBN 峰", False, tip="hBN / 石墨烯混合樣品"),
        P("hBN_win", "hBN 峰範圍 (cm⁻¹)", "1350, 1385", kind="range"),
        P("D", "也找 D 峰（缺陷）", False, tip="D 峰（~1350）和 hBN（~1366）很接近，有 hBN 時通常不要開"),
        P("D_win", "D 峰範圍 (cm⁻¹)", "1320, 1365", kind="range"),
        P("fit", "Lorentzian 擬合", True, tip="關掉 = 直接取範圍內最大值（和以前一樣）"),
        P("profile", "峰形", PROFILES[0], choices=PROFILES, adv=True,
          tip="Voigt：儀器展寬（Gaussian）和本身的展寬（Lorentzian）混在一起時比較準；結果會列出 η（1 = 純 Lorentzian）"),
        *prep_params(),
        P("legacy", "也算舊方法 Δ（平均強度交點）", True, tip="和以前的紀錄比較用；這個寬度會隨範圍改變，不是 FWHM"),
        P("legacy_win", "舊方法範圍 (cm⁻¹)", "2660, 2720", kind="range"),
    ]


def anchor_kw(ds):
    """手動背景的錨點（沒有編修過就是空的）。"""
    return dict(anchors=ds.header.get("anchors"), interp=ds.header.get("anchor_interp", "平滑"))


def exclude_windows(p):
    wins = [p["G_win"], p["D2_win"], (1320.0, 1400.0)]
    if p.get("hbn"):
        wins.append(p["hBN_win"])
    if p.get("D"):
        wins.append(p["D_win"])
    return [w for w in wins if w[0] is not None and w[1] is not None]


def analyze(ds, p):
    x, y, pre = prep(ds, p)
    bg = baseline(x, y, p["baseline"], degree=int(p.get("degree", 3)), exclude=exclude_windows(p), **anchor_kw(ds))
    corr = y - bg
    fits = {}
    for name, win_key, enabled in PEAKS:
        on = enabled is True or bool(p.get(enabled))
        if on:
            fits[name] = fit_peak(x, corr, p[win_key], fit=p.get("fit", True), profile=p.get("profile", PROFILES[0]))
            fits[name]["area_win"] = window_area(x, corr, p[win_key]) if fits[name]["ok"] else np.nan
    G, D2 = fits.get("G"), fits.get("2D")
    ratio = D2["height"] / G["height"] if (G and D2 and G["ok"] and D2["ok"] and G["height"] > 0) else np.nan
    ratio_err = ratio * np.hypot(D2["height_err"] / D2["height"], G["height_err"] / G["height"]) if np.isfinite(ratio) else np.nan
    area_ratio = D2["area_win"] / G["area_win"] if (G and D2 and G["ok"] and D2["ok"] and G["area_win"] > 0) else np.nan
    area_ratio_old = D2["area"] / G["area"] if (G and D2 and np.isfinite(G.get("area", np.nan))
                                                 and G["area"] > 0) else np.nan          # v0.123 以前的算法（和以前的紀錄比）
    legacy = width_at_mean(x, y, p["legacy_win"]) if p.get("legacy") else None
    if legacy is not None and D2 is not None and not D2["ok"]:
        legacy = dict(legacy, delta=np.nan)                     # 沒有 2D 峰：這個寬度只是雜訊
    x0, y0 = raw_xy(ds)
    for name, win_key, _on in PEAKS:                            # v0.123：峰頂被削平（偵測器飽和）→ 高度、半高寬、層數都不能信
        f = fits.get(name)
        if f is not None and f["ok"] and clipped(x0, y0, p[win_key]):
            f["clipped"] = True
            f["reason"] = "峰頂被削平（偵測器飽和）：高度、半高寬、比值不準，請縮短曝光或降低雷射功率重量" + (f"；{f['reason']}" if f["reason"] else "")
    return dict(x=x, y=y, bg=bg, corr=corr, fits=fits, ratio=ratio, ratio_err=ratio_err, area_ratio=area_ratio, area_ratio_old=area_ratio_old, legacy=legacy,
                notes=list(ds.notes) + pre)


def compute(items, p, progress):
    out = []
    for k, it in enumerate(items):
        out.append(dict(item=it, **analyze(it.data, p)))
        progress(k + 1, len(items), it.label)
    return out


def fmt(v, nd=1):
    return "—" if v is None or not np.isfinite(v) else f"{v:.{nd}f}"


def _pm(v, err, nd=1):
    """「1582.13 ± 0.10」；沒有誤差（沒有擬合、找不到峰）→ 照舊寫 nd 位小數。"""
    from ..core.qd import with_err
    return with_err(v, err) if np.isfinite(v) and np.isfinite(err) and err > 0 else fmt(v, nd)


def summary_rows(rows):
    import pandas as pd
    recs = []
    for r in rows:
        rec = {"檔案": r["item"].label}
        for name, f in r["fits"].items():
            rec[f"{name} 位置 (cm⁻¹)"] = f["pos"]
            rec[f"{name} 位置誤差"] = f["pos_err"]
            rec[f"{name} 高度"] = f["height"]
            rec[f"{name} FWHM (cm⁻¹)"] = f["fwhm"]
            rec[f"{name} FWHM 誤差"] = f["fwhm_err"]
            rec[f"{name} 面積"] = f.get("area_win", np.nan)
            rec[f"{name} 面積（以前的算法）"] = f["area"]
            rec[f"{name} 方法"] = f["method"]
        rec["I(2D)/I(G) 高度比"] = r["ratio"]
        rec["I(2D)/I(G) 誤差"] = r["ratio_err"]
        rec["A(2D)/A(G) 面積比"] = r["area_ratio"]
        rec["A(2D)/A(G)（以前的算法）"] = r["area_ratio_old"]
        if r["legacy"] is not None:
            rec["舊方法 Δ (cm⁻¹)"] = r["legacy"]["delta"]
        recs.append(rec)
    return pd.DataFrame(recs)


def text_rows(rows):
    lines = []
    for r in rows:
        lines.append(f"{r['item'].label}")
        for name, f in r["fits"].items():
            if f["ok"]:
                lines.append(f"  {name:>3}：位置 {_pm(f['pos'], f['pos_err'])}　FWHM {_pm(f['fwhm'], f['fwhm_err'])}　高度 {f['height']:.4g}"
                             f"　（{f['method']}{'，R² = ' + format(f['r2'], '.3f') if np.isfinite(f['r2']) else ''}）")
            else:
                lines.append(f"  {name:>3}：找不到（{f['reason']}）")
            if f["ok"] and f["reason"]:
                lines.append(f"       ⚠ {f['reason']}")
        lines.append(f"  I(2D)/I(G) = {_pm(r['ratio'], r['ratio_err'], 3)}　A(2D)/A(G) = {fmt(r['area_ratio'], 3)}（只算峰範圍內；以前的算法 {fmt(r['area_ratio_old'], 3)}）")
        if r["legacy"] is not None:
            lines.append(f"  舊方法 Δ（平均強度交點）= {fmt(r['legacy']['delta'], 2)} cm⁻¹")
        for mat, tag, why in layer_hint(r):
            lines.append(f"  層數參考（{mat}）：{tag}（{why}）")
        for n in r["notes"]:
            lines.append(f"  ‧ {n}")
    lines.append("")
    lines.append("± 是擬合的誤差，不含光譜儀的波數校正（通常 0.5–1 cm⁻¹）；要比很小的位移，先用 Si 520.7 校正")
    lines.append(LAYER_NOTE)
    return "\n".join(lines)


def mask(x, rng):
    return in_range(x, rng)
