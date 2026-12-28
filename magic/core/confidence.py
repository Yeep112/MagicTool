"""算出來的數字能不能信（v0.123.0）：資料裡根本沒有訊號時，擬合照樣會給一組數字。這裡只回答「比雜訊明顯嗎」。

v0.122.0 用只有雜訊的資料實測：SdH 給 F = 0.146 T、HLN 給「反弱局域化 lφ = 12830 nm」、Hall 給 n = 5.45×10¹⁷、
Curie–Weiss（R² = 0.003）照樣列 C 和 θ。各分析用這裡的判斷：看不出來 → 圖照畫、不列進重點數字和表格，寫出原因。

門檻用模擬訂的（tests/test_v1230.py）：純雜訊誤判 < 1%；訊號是雜訊的一半、點數夠多時仍然認得出來。
"""
from __future__ import annotations

import numpy as np

P_MAX = 1e-4                 # 「只是雜訊」的機率小於這個才算看得到（一次分析看好幾條曲線，要比一般的 0.05 嚴）
CLEAR = 0.35                 # 剩下沒解釋到的 < 35%、又有 5 個週期以上 → 直接算看得到
LOGP_OSC = -6.0              # 振盪要更嚴：扣過背景的雜訊本來就有慢慢的起伏，比白雜訊更容易碰巧像一個頻率


LEVELS = {"ok": "✓ 沒有發現問題", "check": "⚠ 要看一下", "none": "✗ 看不出結果"}


def verdict(result):
    """一次分析的結果能不能直接拿去用 → (等級, 給人看的字)；等級見 LEVELS，"" = 不用標（只是畫圖，沒有算數字）。
    「✓」的意思只有「這裡的檢查都沒抓到問題」，不是保證正確：接線、欄位選錯這種事軟體看不出來。"""
    text = str(getattr(result, "text", "") or "")
    warns = [w for w in (getattr(result, "warnings", None) or []) if str(w).strip()]
    fails = [ln for ln in text.splitlines() if ln.strip().startswith("✗")]
    if not getattr(result, "card", None):
        return ("none", LEVELS["none"]) if fails or "沒有算出結果" in text else ("", "")
    vals = [str(c[1]).strip() for c in result.card if len(c) > 1]
    blank = [v for v in vals if v in ("", "—", "nan") or v.startswith("看不出")]
    if blank and len(blank) == len(vals):                   # 卡片上只有「看不出來」：不能標成沒有問題
        return "none", LEVELS["none"]
    n = len(warns) or len(fails) or text.count("⚠") or len(blank)
    return ("check", f"{LEVELS['check']}（{n} 項）") if n else ("ok", LEVELS["ok"])


def n_eff(res):
    """殘差前後點有關聯（lock-in 時間常數、內插過）時，真正獨立的點數比較少：n(1 − ρ)/(1 + ρ)，ρ = 相鄰點的相關係數。"""
    r = np.asarray(res, float)
    r = r[np.isfinite(r)]
    n = r.size
    if n < 4:
        return float(n)
    r = r - r.mean()
    d = float(np.dot(r, r))
    rho = float(np.dot(r[1:], r[:-1])) / d if d > 0 else 0.0
    rho = min(max(rho, 0.0), 0.99)
    return max(n * (1 - rho) / (1 + rho), 3.0)


def p_better(ss_simple, ss_model, extra, n, used):
    """模型比簡單的（常數、直線…）好，只是運氣的機率（F 檢定）。extra = 多用了幾個參數；used = 模型總共幾個參數；n = 有效點數。"""
    dof = n - used
    if not (dof > 0 and np.isfinite(ss_simple) and np.isfinite(ss_model)):
        return 1.0
    if ss_simple <= 0:
        return 1.0                                       # 完全是一條水平線：沒有東西可以解釋
    if ss_model <= ss_simple * 1e-14:
        return 0.0
    f = max((ss_simple - ss_model) / extra, 0.0) / (ss_model / dof)
    from scipy.special import fdtrc
    return float(fdtrc(extra, dof, f))


def fit_visible(y, model_y, params, p_max=P_MAX):
    """擬合曲線 model_y 有沒有比「一條水平線」明顯好。→ (看得到, 運氣的機率)"""
    y, f = np.asarray(y, float), np.asarray(model_y, float)
    ok = np.isfinite(y) & np.isfinite(f)
    y, f = y[ok], f[ok]
    if y.size <= params + 1:
        return False, 1.0
    res = y - f
    p = p_better(float(np.sum((y - y.mean()) ** 2)), float(np.sum(res ** 2)), max(params - 1, 1), n_eff(res), params)
    return p < p_max, p


def slope(x, y):
    """直線擬合 → (斜率, 截距, 斜率的誤差)。誤差照有效點數算。"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if x.size < 3 or not np.ptp(x) > 0:
        return np.nan, np.nan, np.nan
    k, b = np.polyfit(x, y, 1)
    res = y - (k * x + b)
    n = n_eff(res)
    sxx = float(np.sum((x - x.mean()) ** 2)) * n / x.size
    err = np.sqrt(float(np.mean(res ** 2)) * n / max(n - 2, 1) / sxx) if sxx > 0 else np.nan
    return float(k), float(b), float(err)


def oscillation(B, osc, F, trials, poly=0, others=()):
    """有沒有頻率 F（T）的 1/B 振盪 → (看得到, log10 運氣的機率)。用 poly 次、再高 3 次的背景各比一次，兩次都看得到、
    振幅也還有一半以上才算：平滑的背景（飽和磁阻、弱局域化的尖峰）換高次背景就被吃掉，真的振盪不會。
    others：FFT 上其他的峰。只用一個頻率說不通時，把它們一起放進去再試（v0.124：兩個差不多強的頻率，單獨看每一個都像是「還有很多沒解釋到」，
    v0.123.0 會說看不到振盪）。→ 多回傳用了幾個其他的峰。"""
    out = (False, 0.0, 0)
    for k in range(len(others) + 1):
        fs = (F, *others[:k])
        a = _oscillation(B, osc, fs, trials, poly)
        if a[0]:
            b = _oscillation(B, osc, fs, trials, poly + 3)
            if b[0] and b[2] >= 0.5 * a[2]:
                return True, max(a[1], b[1]), k
        elif k == 0:
            out = (False, a[1], 0)
    return out


def _oscillation(B, osc, F, trials, poly):
    """osc(B) 裡有沒有頻率 F（T；好幾個 = 一起）的 1/B 振盪：a·cos(2πF/B) + b·sin(2πF/B)，振幅可以隨磁場變大（e^(−D/B)）。
    → (看得到, log10 運氣的機率, 最高磁場那端的振幅)。trials = FFT 等於試了幾個獨立的頻率（試越多，雜訊碰巧像的機會越大）。
    背景（poly 次多項式）和振盪一起擬合：先扣背景再比的話，背景會吃掉一點振盪，剩下的起伏會被當成雜訊。"""
    B, y = np.asarray(B, float), np.asarray(osc, float)
    ok = np.isfinite(B) & np.isfinite(y) & (B > 0)
    B, y = B[ok], y[ok]
    F = np.atleast_1d(np.asarray(F, float))
    if B.size < 12 or not np.isfinite(F).all():
        return False, 0.0, 0.0
    u = (B - B.mean()) / (np.ptp(B) or 1.0) * 2
    base = np.vander(u, int(poly) + 1)
    c, *_ = np.linalg.lstsq(base, y, rcond=None)
    ss0 = float(np.sum((y - base @ c) ** 2))
    if ss0 <= float(np.sum((y - y.mean()) ** 2)) * 1e-20 or ss0 <= 0:
        return False, 0.0, 0.0
    best = None
    for d in (0.0, 0.5, 1.0, 2.0, 4.0, 8.0):             # 振幅隨磁場變大的快慢（以最大磁場為單位）
        amp = np.exp(-d * (B.max() / B - 1.0))
        ph = 2 * np.pi * F[:, None] / B
        X = np.column_stack([base] + [amp * f(q) for q in ph for f in (np.cos, np.sin)])
        c, *_ = np.linalg.lstsq(X, y, rcond=None)
        res = y - X @ c
        ss = float(np.dot(res, res))
        if best is None or ss < best[0]:
            best = (ss, res, float(np.hypot(*c[base.shape[1]:base.shape[1] + 2])))
    ss1, res, size = best
    periods = float(np.min(np.abs(F))) * (1.0 / B.min() - 1.0 / B.max())
    if ss1 < CLEAR * ss0 and periods >= 5:               # 五個週期以上、一條振盪就解釋了大半：不用管剩下的是雜訊還是背景
        return True, float(min(-20.0, B.size / 2 * np.log10(max(ss1 / ss0, 1e-300)))), size
    n = n_eff(res)
    if ss1 <= ss0 * 1e-14:
        return True, -300.0, size
    if n <= 3 + 2 * F.size:
        return False, 0.0, 0.0
    lp = (n - 1 - 2 * F.size) / 2 * np.log10(ss1 / ss0) + F.size * np.log10(max(trials, 1)) + np.log10(6)    # Lomb–Scargle 的誤判機率 × 試過幾個頻率 × 幾種衰減
    lp = float(min(lp, 0.0))
    return bool(lp < LOGP_OSC), lp, size
