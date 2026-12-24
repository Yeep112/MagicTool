"""最小平方擬合（scipy curve_fit），結果和資料的單位大小無關（v0.105.0）。

scipy 有範圍限制時用 trf，預設的 gtol = 1e-8 是「絕對」門檻：資料的數字很小（磁化率 1e-7 emu/Oe、磁矩 1e-5 emu）時，
一開始的梯度就小於門檻，程式以為已經收斂，直接把起始值當成答案。Curie–Weiss 的 θ 因此都變成 0（真實的檔案才看得到）。
這裡不用絕對門檻（gtol = None），改看相對變化，參數照各自的影響大小換算（x_scale = "jac"）。
有範圍限制的擬合都要用這一支；tests/test_v1050.py 會檢查程式裡沒有直接用 scipy 的 curve_fit。
"""
from __future__ import annotations

import numpy as np


def curve_fit(f, x, y, p0, bounds=None, sigma=None, maxfev=20000):
    """→ (參數, 共變異數)。sigma：每點的誤差（只看相對大小）。"""
    from scipy.optimize import curve_fit as cf
    kw = {}
    if bounds is not None and np.isfinite(np.concatenate([np.ravel(bounds[0]), np.ravel(bounds[1])]).astype(float)).any():
        kw = dict(bounds=bounds, x_scale="jac", gtol=None, ftol=1e-10, xtol=1e-10)
    return cf(f, x, y, p0=p0, sigma=sigma, absolute_sigma=False, maxfev=maxfev, **kw)


def errors(cov, n):
    """共變異數 → 每個參數的標準差（算不出來的是 NaN）。"""
    c = np.asarray(cov, float)
    if c.shape != (n, n):
        return np.full(n, np.nan)
    d = np.diag(c)
    with np.errstate(invalid="ignore"):
        return np.where(np.isfinite(d) & (d >= 0), np.sqrt(d), np.nan)
