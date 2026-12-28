"""鐵磁 / 順磁的 M–H 迴線（v0.124.0）：高場直線背景、飽和磁矩 Ms、矯頑場 Hc、殘磁 Mr。純數值，H 用 Oe。

超導體和鐵磁體的迴線都會張開，但高場不一樣：扣掉直線背景後，鐵磁體停在 ±Ms（和磁場同號），超導體回到 0。
所以先用高場那兩端擬合 M = χ·H + Ms·sgn(H) + c，再看 Ms 佔最大磁矩的多少。
只用一條直線擬合兩端會把 Ms 當成斜率（v0.123.0 以前的「扣除線性背景」就是這樣，對鐵磁體會扣太多）。
"""
from __future__ import annotations

import numpy as np

from .confidence import n_eff

FIT_FROM = 0.7               # 沒指定時，|H| ≥ 最大磁場的 70% 當作已經飽和的區域
FM_SHARE = 0.5               # Ms ≥ 最大 |M| 的一半 → 當作鐵磁 / 順磁（超導體 Ms ≈ 0 或負的）
SEEN = 5.0                   # Ms、迴線張開要是誤差的幾倍才算看得到


def high_field(H, M, lo):
    """|H| ≥ lo 的點擬合 M = χH + Ms·sgn(H) + c → dict(chi, ms, c, ms_err, sigma, n)；只有一邊有資料時 Ms 併進 c（ms = nan）。點太少 → None。"""
    H, M = np.asarray(H, float), np.asarray(M, float)
    m = np.isfinite(H) & np.isfinite(M) & (np.abs(H) >= abs(lo)) & (H != 0)
    h, y = H[m], M[m]
    if h.size < 4:
        return None
    both = min(np.sum(h > 0), np.sum(h < 0)) >= 3
    k = float(np.max(np.abs(h)))
    X = np.column_stack([h / k, np.sign(h), np.ones_like(h)] if both else [h / k, np.ones_like(h)])
    c, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ c
    n, p = max(n_eff(res), X.shape[1] + 1.0), X.shape[1]
    s2 = float(np.sum(res ** 2)) / h.size * n / (n - p)
    err = np.sqrt(np.maximum(np.diag(np.linalg.pinv(X.T @ X)) * s2 * h.size / n, 0))
    return dict(chi=float(c[0] / k), ms=float(c[1]) if both else np.nan, c=float(c[-1]),
                ms_err=float(err[1]) if both else np.nan, sigma=float(np.sqrt(s2)), n=int(h.size))


def _cross(h, y, ms, sigma):
    """一條掃描（單方向）穿過 0 的磁場 → (位置, 誤差)。雜訊讓它來回穿過好幾次時取中間那次。"""
    k = np.flatnonzero(np.signbit(y[1:]) != np.signbit(y[:-1]))
    if k.size == 0:
        return np.nan, np.nan
    pos = h[k] - y[k] * (h[k + 1] - h[k]) / np.where(y[k + 1] == y[k], np.inf, y[k + 1] - y[k])
    x = float(np.median(pos))
    j = int(k[int(np.argmin(np.abs(pos - x)))])
    gap = abs(float(h[j + 1] - h[j]))
    near = np.abs(y) < 0.5 * ms
    a, b = j, j + 1
    while a > 0 and near[a - 1]:
        a -= 1
    while b < h.size - 1 and near[b + 1]:
        b += 1
    s = abs(np.polyfit(h[a:b + 1], y[a:b + 1], 1)[0]) if np.ptp(h[a:b + 1]) > 0 else np.inf
    grid = gap * min(0.29, gap * s / (4 * ms)) if ms > 0 else 0.29 * gap      # 磁場間距太粗：真的穿過 0 的位置在兩點之間的哪裡不知道
    return x, float(np.hypot(0.8 * sigma / s if s > 0 else np.inf, grid))


def analyze(H, M, branches, lo=None):
    """整個迴線 → dict 或 None（磁場沒有掃到兩邊、點太少）。branches：[(slice, 方向 −1 / +1)]。
    kind："fm"（高場停在 ±Ms）或 "other"；hyst：看得到張開才有 hc、mr。loose：高場還在彎（沒飽和，Ms 會偏小）。"""
    H, M = np.asarray(H, float), np.asarray(M, float)
    ok = np.isfinite(H) & np.isfinite(M)
    if ok.sum() < 20:
        return None
    top, bot = float(H[ok].max()), float(H[ok].min())
    hm = min(top, -bot)
    if not hm > 0 or hm < 0.5 * max(top, -bot):
        return None
    lo = FIT_FROM * hm if lo is None else abs(lo)
    f = high_field(H, M, lo)
    if f is None or not np.isfinite(f["ms"]):
        return None
    y = M - f["chi"] * H - f["c"]
    peak = float(np.percentile(np.abs(y[ok]), 99))
    out = dict(kind="other", lo=lo, chi=f["chi"], c=f["c"], ms=f["ms"], ms_err=f["ms_err"], sigma=f["sigma"],
               hc=np.nan, hc_err=np.nan, mr=np.nan, mr_err=np.nan, shift=np.nan, hyst=False, loose=False, step=np.nan, one_way=False)
    if not (f["ms"] > SEEN * f["ms_err"] and f["ms"] >= FM_SHARE * peak and f["ms"] > 3 * f["sigma"]):
        return out
    out["kind"] = "fm"
    f2 = high_field(H, M, lo + 0.5 * (hm - lo))                # 只用更外面的一半再算一次：差很多 = 還沒飽和
    if f2 is not None and np.isfinite(f2["ms"]):
        d = abs(f2["ms"] - f["ms"])
        out["loose"] = bool(d > 0.03 * f["ms"] and d > 3 * np.hypot(f2["ms_err"], f["ms_err"]))
        out["ms_err"] = float(max(f["ms_err"], d if out["loose"] else 0.0))
    got = {}
    for sl, way in branches:
        h, v = H[sl], y[sl]
        g = np.isfinite(h) & np.isfinite(v)
        h, v = h[g], v[g]
        if way == 0 or h.size < 6 or h.min() > -lo or h.max() < lo:
            continue                                          # 初始磁化那一段（0 → 最大）不算
        o = np.argsort(h, kind="stable")
        h, v = h[o], v[o]
        x, e = _cross(h, v, f["ms"], f["sigma"])
        i = int(np.clip(np.searchsorted(h, 0.0), 1, h.size - 1))
        out["step"] = float(h[i] - h[i - 1])
        got.setdefault(way, []).append((x, e, float(np.interp(0.0, h, v))))
    if not got:
        return out
    mean = {w: (np.nanmean([a[0] for a in v]), np.nanmean([a[1] for a in v]) / np.sqrt(len(v)), np.nanmean([a[2] for a in v]), len(v)) for w, v in got.items()}
    if len(mean) == 2:
        dn, up = mean[-1], mean[1]
        hc, he, shift = (up[0] - dn[0]) / 2, float(np.hypot(up[1], dn[1])) / 2, (up[0] + dn[0]) / 2
        mr, me = (dn[2] - up[2]) / 2, f["sigma"] * np.sqrt(1 / up[3] + 1 / dn[3]) / 2
    else:
        (w, a), = mean.items()
        hc, he, shift, mr, me = w * a[0], a[1], np.nan, -w * a[2], f["sigma"] / np.sqrt(a[3])
        out["one_way"] = True
    if hc > 0 and mr > SEEN * me:
        out.update(hyst=True, hc=float(hc), hc_err=float(he), mr=float(mr), mr_err=float(me), shift=float(shift))
    return out
