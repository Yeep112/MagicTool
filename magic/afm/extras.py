"""AFM 的其他分析（純數值）：層數換算、台階函數擬合、功率譜密度 PSD、自相關 ACF、整批。

‧ 層數：hBN 每層 0.333 nm（c 軸 0.666 nm / 2）；石墨烯每層 0.335 nm（在 hBN 上量到的單層常常 0.34–0.35 nm，
  在 SiO2 上量到的第一層常常偏大，所以只當參考）。
‧ 台階函數擬合：h(x) = a + b·x + H·(1 + erf((x − x0)/w)) / 2（Gwyddion 量台階也是取平均剖面再擬合台階函數），
  和平台法、框選法對照用。
‧ PSD：每一行（快掃方向）做 FFT 取平均的 1D PSD；ACF：每一行的自相關取平均，相關長度 = 降到 1/e 的距離。
"""
from __future__ import annotations

import numpy as np

LAYER_NM = {"hBN": 0.333, "石墨烯": 0.335, "MoS2": 0.65, "WSe2": 0.65}


def layers(t_nm, material):
    d = LAYER_NM.get(material)
    if t_nm is None or not d or not np.isfinite(t_nm):
        return None
    return max(1, int(round(abs(t_nm) / d)))


def layer_text(t_nm, unit="nm"):
    if unit != "nm" or t_nm is None or not np.isfinite(t_nm):
        return ""
    if abs(t_nm) > 300:
        return ""
    return "≈ " + "、".join(f"{layers(t_nm, m)} 層 {m}" for m in ("hBN", "石墨烯")) + "（每層 0.333 / 0.335 nm，參考）"


def fit_step(d, v, two_sided=False):
    """剖面 (d, v) 擬合台階函數。回傳 dict(ok, H, s_H, x0, w, model)。

    一個邊緣：a + b·x + H·(1 + erf((x − x0)/w))/2
    兩個邊緣（線從基板穿過 flake 再到基板）：a + b·x + H·(erf((x − x1)/w) − erf((x − x2)/w))/2"""
    from scipy.optimize import curve_fit
    from scipy.special import erf
    d, v = np.asarray(d, float), np.asarray(v, float)
    ok = np.isfinite(d) & np.isfinite(v)
    d, v = d[ok], v[ok]
    if d.size < 12:
        return dict(ok=False, note="剖面點太少")
    if d.size > 400:                                # 在主執行緒跑（拉線時每次都算）：點太多先抽樣，時間有上限
        k = int(np.ceil(d.size / 400))
        d, v = d[::k], v[::k]
    n = max(3, d.size // 6)
    span = float(d[-1] - d[0]) or 1.0
    lo_b = [-np.inf, -np.inf, -np.inf, float(d[0]), span / 2000]
    hi_b = [np.inf, np.inf, np.inf, float(d[-1]), span / 2]
    if two_sided:
        base = float(np.median(np.r_[v[:n], v[-n:]]))
        mid = float(np.median(v[d.size // 3: 2 * d.size // 3]))
        grad = np.gradient(v, d)
        i1 = int(np.argmax(grad[: d.size // 2] * np.sign(mid - base)))
        i2 = d.size // 2 + int(np.argmin(grad[d.size // 2:] * np.sign(mid - base)))

        def f(x, a, b, H, x1, w, x2):
            return a + b * x + H * (erf((x - x1) / w) - erf((x - x2) / w)) / 2
        p0 = [base, 0.0, mid - base, float(d[i1]), span / 80, float(d[i2])]
        bounds = (lo_b + [float(d[0])], hi_b + [float(d[-1])])
    else:
        lo, hi = float(np.median(v[:n])), float(np.median(v[-n:]))
        grad = np.gradient(v, d)
        i = int(np.argmax(np.abs(grad))) if np.isfinite(grad).any() else d.size // 2

        def f(x, a, b, H, x0, w):
            return a + b * x + H * (1 + erf((x - x0) / w)) / 2
        p0 = [lo, 0.0, hi - lo, float(d[i]), span / 50]
        bounds = (lo_b, hi_b)
    try:
        popt, pcov = curve_fit(f, d, v, p0=p0, bounds=bounds, maxfev=3000)
    except Exception as e:
        return dict(ok=False, note=f"擬合失敗：{e}")
    s = float(np.sqrt(np.diag(pcov))[2]) if np.all(np.isfinite(pcov)) else np.nan
    return dict(ok=True, H=float(popt[2]), s_H=s, x0=float(popt[3]), w=float(popt[4]),
                model=lambda x: f(np.asarray(x, float), *popt))


def psd_1d(z, dx_um):
    """每一行的 1D PSD 平均。回傳 (空間頻率 1/µm, PSD nm²·µm)。"""
    z = np.asarray(z, float)
    z = z - np.nanmean(z, axis=1, keepdims=True)
    z = np.nan_to_num(z)
    n = z.shape[1]
    win = np.hanning(n)
    F = np.fft.rfft(z * win, axis=1)
    p = (np.abs(F) ** 2).mean(axis=0) * dx_um / (win ** 2).sum()
    k = np.fft.rfftfreq(n, d=dx_um)
    return k[1:], p[1:]


def acf_1d(z, dx_um):
    """每一行的自相關平均（正規化到 1）。回傳 (位移 µm, ACF, 相關長度 µm)。"""
    z = np.asarray(z, float)
    z = np.nan_to_num(z - np.nanmean(z, axis=1, keepdims=True))
    n = z.shape[1]
    F = np.fft.rfft(z, n=2 * n, axis=1)
    ac = np.fft.irfft(np.abs(F) ** 2, axis=1)[:, :n].mean(axis=0)
    ac = ac / ac[0] if ac[0] else ac
    lag = np.arange(n) * dx_um
    below = np.where(ac < 1 / np.e)[0]
    corr = float(np.interp(1 / np.e, [ac[below[0]], ac[below[0] - 1]], [lag[below[0]], lag[below[0] - 1]])) \
        if below.size and below[0] > 0 else np.nan
    return lag, ac, corr


def batch_roughness(paths, params, progress=None):
    """整批：每個檔案用同一組校正 → Sa、Sq、Sz（整張扣平面）。回傳 [dict]。"""
    from . import io as AIO
    from . import measure as AM
    from . import process as PR
    out = []
    for k, path in enumerate(paths):
        rec = {"檔案": path}
        try:
            img = AIO.read(path)
            z, mask, log = PR.process(img.data, dict(params), {})
            ro = AM.iso_roughness(z, None, img.dx, img.dy)
            rec.update(通道=img.channel, 大小=f"{img.xreal:g}×{img.yreal:g} µm", Sa=ro.get("Sa"), Sq=ro.get("Sq"),
                       Sz=ro.get("Sz"), 單位=img.unit, 校正="→".join(log), z=z, ext=(0, img.xreal, img.yreal, 0))
        except Exception as e:
            rec["錯誤"] = str(e)
        out.append(rec)
        if progress:
            progress(k + 1, len(paths))
    return out
