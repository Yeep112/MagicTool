"""低溫磁傳輸的量子效應（v0.73.0）：SdH 振盪（1/B 的 FFT、Lifshitz–Kosevich 有效質量）、
弱局域化 / 反弱局域化（HLN 擬合 → 相位相干長度）、兩種載子（ρxx、ρxy 一起擬合）。

全部是純函式（numpy；HLN、兩種載子用 scipy），單位：B 用 T、R 用 Ω、n 用 cm⁻²、μ 用 cm²/Vs。
"""
from __future__ import annotations

import numpy as np

E = 1.602176634e-19          # C
H = 6.62607015e-34           # J·s
HBAR = H / (2 * np.pi)
KB = 1.380649e-23            # J/K
ME = 9.1093837015e-31        # kg
G0 = E ** 2 / (np.pi * H)    # HLN 的 e²/(πh) = e²/(2π²ħ)（S）
LK_ALPHA = 2 * np.pi ** 2 * KB * ME / (HBAR * E)    # ≈ 14.69 T/K（X = α·T·m*/B）


# ============================================================================================ 共用
def positive_branch(B, R):
    """|B| 和同一個 |B| 的平均：正負磁場一起（對稱化）；回傳依 |B| 排序的 (B, R)。"""
    B, R = np.asarray(B, float), np.asarray(R, float)
    ok = np.isfinite(B) & np.isfinite(R)
    x, y = np.abs(B[ok]), R[ok]
    if x.size == 0:
        return x, y
    o = np.argsort(x, kind="stable")
    x, y = x[o], y[o]
    ux, inv = np.unique(x, return_inverse=True)
    if ux.size != x.size:
        y = np.bincount(inv, weights=y) / np.bincount(inv)
        x = ux
    return x, y


# ============================================================================================ SdH
def sdh_fft(B, R, bmin, bmax, poly=3, npts=2048, pad=8):
    """SdH：|B| 在 [bmin, bmax] 的 R 扣掉 B 的 poly 次多項式背景，內插到等間距的 1/B，Hann 窗，補零後 FFT。

    回傳 dict(ok, note, inv=1/B 格點, osc=振盪 ΔR, Bs=範圍內的 B, Rs, bg, F=頻率 (T), A=振幅 (Ω), Beff)；
    Beff = 2/(1/bmin + 1/bmax)（LK 用的平均磁場）。"""
    x, y = positive_branch(B, R)
    if bmin is None or not bmin > 0:
        bmin = float(x[x > 0].min()) if (x > 0).any() else np.nan
    if bmax is None:
        bmax = float(x.max()) if x.size else np.nan
    m = (x >= bmin) & (x <= bmax)
    if not (np.isfinite(bmin) and np.isfinite(bmax) and bmax > bmin > 0) or m.sum() < 16:
        return dict(ok=False, note="範圍內的點太少（至少 16 點；下限要大於 0）")
    bs, rs = x[m], y[m]
    deg = int(max(0, min(poly, 8)))
    c = np.polyfit(bs, rs, deg)
    bg = np.polyval(c, bs)
    osc = rs - bg
    inv_b = 1.0 / bs[::-1]
    osc_inv = osc[::-1]
    g = np.linspace(1.0 / bmax, 1.0 / bmin, int(npts))
    og = np.interp(g, inv_b, osc_inv)
    og = og - og.mean()
    w = np.hanning(g.size)
    nfft = int(2 ** np.ceil(np.log2(g.size * max(1, pad))))
    spec = np.fft.rfft(og * w, n=nfft)
    F = np.fft.rfftfreq(nfft, d=g[1] - g[0])
    A = 2 * np.abs(spec) / w.sum()
    return dict(ok=True, note="", inv=g, osc=og, Bs=bs, Rs=rs, bg=bg, F=F, A=A, bmin=bmin, bmax=bmax,
                Beff=2.0 / (1.0 / bmin + 1.0 / bmax))


AUTO_LOW = (0.1, 0.15, 0.2, 0.3, 0.4, 0.5)      # 自動挑振盪範圍時試的下限（最大磁場的幾倍）


def sdh_auto(B, R, bmin, bmax, poly=3):
    """v0.123.0：sdh_fft ＋ 最高的峰是不是真的振盪（confidence.oscillation）。

    bmin 沒填（以前 = 最小的磁場）→ 試幾個下限，用振盪最清楚的那一段：低磁場的 1/B 很長、裡面只有雜訊，
    整段一起算時雜訊會蓋掉振盪（模擬：振幅是雜訊 20 倍也找不到）。回傳多了 peaks、f0、visible、logp、auto（範圍是自動挑的）。"""
    from .confidence import oscillation
    x, _ = positive_branch(B, R)
    top = float(bmax) if bmax is not None else (float(x.max()) if x.size else np.nan)
    auto = bmin is None or not bmin > 0
    lows = [f * top for f in AUTO_LOW] if auto and np.isfinite(top) and top > 0 else [bmin]
    best, found = None, []
    for lo in lows:
        r = sdh_fft(B, R, lo, bmax, poly=poly)
        if not r["ok"]:
            best = best or dict(r, peaks=[], f0=np.nan, visible=False, logp=0.0, auto=auto)
            continue
        fmin = min_freq(r["bmin"], r["bmax"])
        peaks, osc = fft_peaks(r["F"], r["A"], fmin=fmin), r["Rs"]
        seen, lp, used = (oscillation(r["Bs"], osc, peaks[0][0], min(osc.size / 2, 200) * len(lows), poly=int(max(0, min(poly, 8))), others=[f for f, _a in peaks[1:]]) if peaks else (False, 0.0, 0))
        seen = seen and _repeats(B, R, r, [f for f, _a in peaks[:used + 1]], poly)
        r.update(peaks=peaks, f0=peaks[0][0] if peaks else np.nan, visible=seen, logp=lp, auto=auto)
        if seen:
            found.append(r["f0"])
        if best is None or not best["ok"] or (seen, -lp) > (best["visible"], -best["logp"]):
            best = r
    if len(lows) > 1 and best is not None and best["visible"]:       # 真的振盪換一段範圍還是同一個頻率；平滑背景碰巧像的不會
        best["visible"] = sum(abs(f - best["f0"]) < 0.1 * best["f0"] for f in found) >= 2
    return best


SAME_BOTH = 0.7              # 正、負磁場各自擬合出來的振盪（大小、相位）要有多像；真的 ≥ 0.93，雜訊中位數 0.2–0.4（模擬）
STAND_OUT = (8.0, 12.0)      # FFT 峰的功率是附近平均的幾倍：(兩個方向都有量, 只有一個方向)


def _repeats(B, R, r, freqs, poly):
    """v0.124：擋「前後點有關聯的雜訊」（lock-in 時間常數、平滑過、慢慢飄）。它在幾段範圍裡看起來都像同一個頻率，
    v0.123.0 有 13–40% 會被當成振盪。真的振盪：正、負磁場各量一次都一樣，而且 FFT 的峰比附近高很多。"""
    F, A, f0 = r["F"], r["A"], freqs[0]
    step = 1.0 / (1.0 / r["bmin"] - 1.0 / r["bmax"])               # 頻率解析度
    g = np.arange(max(f0 / 3, step), min(3 * f0, F[-1]), step / 2)
    for f in freqs:
        g = g[np.abs(g - f) > 2.2 * step]
    stand = np.interp(f0, F, A) ** 2 / max(float(np.mean(np.interp(g, F, A) ** 2)), 1e-300) if g.size >= 3 else np.inf
    B, R = np.asarray(B, float), np.asarray(R, float)
    got = []
    for s in (1, -1):
        m = np.isfinite(B) & np.isfinite(R) & (B * s >= r["bmin"]) & (B * s <= r["bmax"])
        if m.sum() < 30 or np.ptp(B[m]) < 0.8 * (r["bmax"] - r["bmin"]):
            return bool(stand >= STAND_OUT[1])
        b = np.abs(B[m])
        u = (b - b.mean()) / np.ptp(b) * 2
        amp = np.exp(-(b.max() / b - 1.0))
        X = [np.vander(u, int(max(0, min(poly, 8))) + 1)] + [amp * h(2 * np.pi * f / b) for f in freqs for h in (np.cos, np.sin)]
        c, *_ = np.linalg.lstsq(np.column_stack(X), R[m], rcond=None)
        got.append(complex(c[-2 * len(freqs)], c[-2 * len(freqs) + 1]))
    a, b = got
    same = (a * np.conj(b)).real / max(abs(a), abs(b), 1e-300) ** 2
    return bool(stand >= STAND_OUT[0] and same >= SAME_BOTH)


def fft_peaks(F, A, fmin=None, k=3, rel=0.15):
    """FFT 的峰：頻率大於 fmin（預設 = 1/B 範圍能分辨的最小頻率）、比最大峰的 rel 倍高的局部最大值，最多 k 個，由高到低。"""
    F, A = np.asarray(F, float), np.asarray(A, float)
    if F.size < 3:
        return []
    fmin = F[1] * 2 if fmin is None else fmin          # 呼叫的人通常給 min_freq(bmin, bmax)
    ok = F > fmin
    idx = np.where(ok[1:-1] & (A[1:-1] >= A[:-2]) & (A[1:-1] >= A[2:]))[0] + 1
    if idx.size == 0:
        return []
    top = A[idx].max()
    idx = [i for i in idx if A[i] >= rel * top]
    idx.sort(key=lambda i: -A[i])
    out = []
    for i in idx[:k]:
        f = F[i]                                       # 拋物線內插（補零後已經很細，這裡只修一點）
        if 0 < i < F.size - 1:
            a, b, c_ = A[i - 1], A[i], A[i + 1]
            den = a - 2 * b + c_
            if den != 0:
                f = F[i] + 0.5 * (a - c_) / den * (F[1] - F[0])
        out.append((float(f), float(A[i])))
    return out


def min_freq(bmin, bmax, periods=2.5):
    """1/B 範圍裡至少要有這麼多個週期才算得上振盪：F > periods / (1/bmin − 1/bmax)（低於這個多半是背景沒扣乾淨）。"""
    return periods / (1.0 / bmin - 1.0 / bmax)


def amp_near(F, A, f0, rel=0.1):
    """f0 附近（±rel）最大的振幅；各溫度追同一個頻率用。"""
    F, A = np.asarray(F, float), np.asarray(A, float)
    m = np.abs(F - f0) <= rel * f0
    return float(A[m].max()) if m.any() else np.nan


def n_from_freq(F_T, g=4):
    """SdH 頻率 → 二維載子濃度 n = g·e·F/h（cm⁻²）；g = 自旋 × 谷簡併（石墨烯 4、一般 2DEG 2）。"""
    return float(g) * E * float(F_T) / H * 1e-4


def lk_factor(T, m_rel, B):
    """Lifshitz–Kosevich 溫度衰減 X/sinh(X)，X = α·T·m*/B（α ≈ 14.69 T/K）。"""
    X = LK_ALPHA * np.asarray(T, float) * float(m_rel) / np.asarray(B, float)
    with np.errstate(over="ignore", invalid="ignore"):
        out = np.where(np.abs(X) < 1e-9, 1.0, X / np.sinh(X))
    return out


def lk_fit(T, A, B_eff):
    """各溫度 FFT 峰的振幅 A(T) → 有效質量 m*/mₑ、A0。回傳 dict(ok, note, m, A0, m_err)。"""
    T, A = np.asarray(T, float), np.asarray(A, float)
    ok = np.isfinite(T) & np.isfinite(A) & (T > 0) & (A > 0)
    T, A = T[ok], A[ok]
    if T.size < 3:
        return dict(ok=False, note="至少要 3 個溫度")
    from .fitting import curve_fit

    def model(t, a0, m):
        return a0 * lk_factor(t, m, B_eff)
    best = None
    for m0 in (0.02, 0.05, 0.1, 0.3, 1.0):
        try:
            p, cov = curve_fit(model, T, A, p0=(A.max() * 1.2, m0), bounds=([0, 1e-4], [np.inf, 20]), maxfev=4000)
        except Exception:
            continue
        res = float(np.sum((model(T, *p) - A) ** 2))
        if best is None or res < best[0]:
            best = (res, p, cov)
    if best is None:
        return dict(ok=False, note="擬合沒有收斂")
    _, p, cov = best
    err = float(np.sqrt(cov[1, 1])) if np.all(np.isfinite(cov)) else np.nan
    return dict(ok=True, note="", A0=float(p[0]), m=float(p[1]), m_err=err, model=lambda t: model(t, *p))


def _wave(b, T, F, D, m):
    """振盪的兩個分量（cos、sin）：溫度衰減 X/sinh X × Dingle 衰減 e^(−D/B) × 頻率 F。每個磁場點各自算，不用「平均磁場」。"""
    a = np.exp(-D / b)
    if np.isfinite(T) and np.isfinite(m) and T > 0 and m > 0:
        X = LK_ALPHA * T * m / b
        a = a * np.where(X < 1e-9, 1.0, 2 * X * np.exp(-X) / np.maximum(-np.expm1(-2 * X), 1e-300))
    ph = 2 * np.pi * F / b
    return np.column_stack([a * np.cos(ph), a * np.sin(ph)])


def sdh_model_fit(curves, F0, m=np.nan, fit_m=False, poly=3, maxpts=1500):
    """所有溫度一起擬合：R(B, T) = 每個溫度自己的 poly 次背景 + A·R_T(B, T)·e^(−D/B)·cos(2πF/B + φ)。v0.124

    curves：[(T, B, R)]（B > 0、範圍已經切好）。fit_m：連有效質量一起擬合（m = 起始值）；不然 m 固定（nan = 不管溫度衰減）。
    以前用一個「平均磁場」2/(1/Bmin + 1/Bmax) 算有效質量，範圍 0.9–9 T 時偏低 40% 以上：振盪大多來自高磁場，平均卻被低磁場拉低。
    → dict(ok, F, F_err, D, D_err, m, m_err, cov, phase, amp（最大磁場那端的振幅）, resid（剩下的雜訊）)。D = α·m·T_D。"""
    from scipy.optimize import least_squares
    parts, top = [], max(float(np.max(b)) for _t, b, _r in curves)
    for t, b, r in curves:
        k = max(1, int(np.ceil(b.size / maxpts)))
        b, r = np.asarray(b, float)[::k], np.asarray(r, float)[::k]
        u = (b - b.mean()) / (np.ptp(b) or 1.0) * 2
        q, _ = np.linalg.qr(np.vander(u, int(max(0, min(poly, 8))) + 1))
        parts.append((t, b, r - q @ (q.T @ r), q))
    y = np.concatenate([p[2] for p in parts])
    size = float(np.std(y)) or 1.0

    def solve(v):
        F, D, mm = v[0] * F0, v[1] * top, (v[2] if fit_m else m)
        X = []
        for t, b, _y, q in parts:
            w = _wave(b, t, F, D, mm)
            X.append(w - q @ (q.T @ w))
        X = np.concatenate(X)
        s = np.sqrt(np.sum(X ** 2, axis=0))
        c, *_ = np.linalg.lstsq(X / np.where(s > 0, s, 1), y, rcond=None)
        return (y - (X / np.where(s > 0, s, 1)) @ c) / size, c / np.where(s > 0, s, 1)
    best = None
    lo, hi = [0.93, 0.0] + ([1e-4] if fit_m else []), [1.07, 40.0] + ([20.0] if fit_m else [])
    for d0 in (0.3, 2.0):
        try:
            s = least_squares(lambda v: solve(v)[0], [1.0, d0] + ([float(np.clip(m if np.isfinite(m) else 0.05, 2e-4, 10))] if fit_m else []),
                              bounds=(lo, hi), x_scale=[0.01, 0.5] + ([0.05] if fit_m else []), max_nfev=200)
        except (ValueError, np.linalg.LinAlgError):
            continue
        if best is None or s.cost < best.cost:
            best = s
    if best is None:
        return dict(ok=False)
    from .confidence import n_eff
    res, c = solve(best.x)
    i, n = 0, 0.0
    for _t, b, _y, _q in parts:                            # 每條曲線各自算有效點數
        n += n_eff(res[i:i + b.size])
        i += b.size
    used = len(best.x) + 2 + sum(p[3].shape[1] for p in parts)
    s2 = float(np.sum(res ** 2)) / max(n - used, 1.0)
    try:
        cov = np.linalg.inv(best.jac.T @ best.jac) * s2
    except np.linalg.LinAlgError:
        return dict(ok=False)
    err = np.sqrt(np.maximum(np.diag(cov), 0))
    F, D, mm = best.x[0] * F0, best.x[1] * top, (float(best.x[2]) if fit_m else float(m))
    edge = best.x[0] < 0.931 or best.x[0] > 1.069
    return dict(ok=bool(np.all(np.isfinite(err)) and not edge), F=float(F), F_err=float(err[0] * F0), D=float(D), D_err=float(err[1] * top),
                m=mm, m_err=float(err[2]) if fit_m else np.nan, cov_Dm=float(cov[1, 2] * top) if fit_m else 0.0,
                phase=float(np.arctan2(-c[1], c[0])), a=float(np.hypot(*c)), amp=float(np.hypot(*c) * np.exp(-D / top)), resid=float(np.std(res) * size))


def sdh_model(fit, T, b):
    """擬合出來的振盪（沒有背景）在溫度 T 的 ΔR(b)。"""
    w = _wave(np.asarray(b, float), T, fit["F"], fit["D"], fit["m"])
    return fit["a"] * (w[:, 0] * np.cos(fit["phase"]) - w[:, 1] * np.sin(fit["phase"]))


MIN_PERIODS = 5              # 看得到的振盪少於這麼多個週期：振幅隨磁場變大的快慢（Dingle）和背景分不開


def dingle(fit):
    """sdh_model_fit 的 D、m → dict(T_D (K), T_D_err, tau (s), mu_q (cm²/Vs))。D = α·m·T_D；τ_q = ħ/(2π k_B T_D)；μ_q = e·τ_q/m。"""
    m, D = fit["m"], fit["D"]
    if not (np.isfinite(m) and m > 0 and D > 0):
        return dict(T_D=np.nan, T_D_err=np.nan, tau=np.nan, mu_q=np.nan)
    td = D / (LK_ALPHA * m)
    rel2 = (fit["D_err"] / D) ** 2 + ((fit["m_err"] / m) ** 2 - 2 * fit["cov_Dm"] / (D * m) if np.isfinite(fit["m_err"]) else 0.0)
    tau = HBAR / (2 * np.pi * KB * td)
    return dict(T_D=float(td), T_D_err=float(td * np.sqrt(max(rel2, 0.0))), tau=float(tau), mu_q=float(E * tau / (m * ME) * 1e4))


# ============================================================================================ WL / WAL（HLN）
def hln(B, alpha, B_phi):
    """Δσ(B) = α·e²/(πh)·[ψ(1/2 + Bφ/B) − ln(Bφ/B)]（S）。α > 0：弱局域化（電導隨 B 變大）；α ≈ −1/2：反弱局域化（每個通道）。"""
    from scipy.special import digamma
    B = np.abs(np.asarray(B, float))
    out = np.zeros_like(B)
    nz = B > 0
    y = B_phi / B[nz]
    out[nz] = alpha * G0 * (digamma(0.5 + y) - np.log(y))
    return out


def l_phi_nm(B_phi):
    """Bφ = ħ/(4e·lφ²) → lφ（nm）。"""
    return float(np.sqrt(HBAR / (4 * E * B_phi)) * 1e9) if B_phi and B_phi > 0 else np.nan


def hln_fit(B, sigma, bmax=None):
    """σ(B)（S，片電導）在 |B| ≤ bmax 擬合 HLN：Δσ = σ(B) − σ(0)。回傳 dict(ok, note, alpha, B_phi, l_phi_nm, B, dsig, model)。"""
    x, s = positive_branch(B, sigma)
    if x.size < 8:
        return dict(ok=False, note="資料點太少")
    s0 = float(np.interp(0.0, x, s)) if x[0] <= 1e-9 else float(s[0])
    m = x > 0
    if bmax:
        m &= x <= bmax
    if m.sum() < 6:
        return dict(ok=False, note="範圍內的點太少（至少 6 點）")
    bx, ds = x[m], s[m] - s0
    from .fitting import curve_fit
    best = None
    for a0 in (-0.5, 0.5, -1.0, 1.0):
        for bp0 in (0.001, 0.01, 0.1):
            try:
                p, cov = curve_fit(hln, bx, ds, p0=(a0, bp0), bounds=([-5, 1e-6], [5, 50]), maxfev=4000)
            except Exception:
                continue
            res = float(np.sum((hln(bx, *p) - ds) ** 2))
            if best is None or res < best[0]:
                best = (res, p, cov)
    if best is None:
        return dict(ok=False, note="擬合沒有收斂")
    _, p, cov = best
    errs = np.sqrt(np.diag(cov)) if np.all(np.isfinite(cov)) else (np.nan, np.nan)
    from .confidence import n_eff
    errs = np.asarray(errs, float) * np.sqrt(bx.size / n_eff(ds - hln(bx, *p)))       # v0.124：前後點有關聯時照有效點數
    a, bp = float(p[0]), float(p[1])
    # v0.123：沒有訊號時擬合照樣給一組 α、lφ（只有雜訊 → 「反弱局域化 12830 nm」；普通磁阻 B² → 4112 nm）
    from .confidence import fit_visible
    seen, _ = fit_visible(ds, hln(bx, a, bp), 3)
    X = np.column_stack([np.ones_like(bx), bx ** 2])
    c, *_ = np.linalg.lstsq(X, ds, rcond=None)
    why = ""
    if float(np.sum((ds - X @ c) ** 2)) <= best[0]:
        why = "曲線是平滑的拋物線（普通磁阻），或整條都是雜訊，沒有零磁場附近的尖峰"
    elif not seen:
        why = "零磁場附近的變化和雜訊差不多大"
    return dict(ok=True, note="", visible=not why, why=why, alpha=a, alpha_err=float(errs[0]), B_phi=bp, B_phi_err=float(errs[1]),
                l_phi_nm=l_phi_nm(bp), l_phi_err=l_phi_nm(bp) * float(errs[1]) / (2 * bp), B=bx, dsig=ds, sigma0=s0, model=lambda b: hln(b, a, bp),
                kind="反弱局域化（WAL）" if a < 0 else "弱局域化（WL）")


# ============================================================================================ 兩種載子
def two_band(B, n1, mu1, n2, mu2):
    """兩種載子的 (ρxx, ρxy)（Ω/□、Ω）：n 有正負（電洞 +、電子 −，cm⁻²），μ（cm²/Vs）取正的。
    σxx = Σ e|n|μ/(1+μ²B²)、σxy = Σ e·n·μ²B/(1+μ²B²)，再反過來 ρ = σ⁻¹（ρxy > 0 斜率 = 電洞，和 R–H 一樣）。"""
    B = np.asarray(B, float)
    sxx = np.zeros_like(B)
    sxy = np.zeros_like(B)
    for n, mu in ((n1, mu1), (n2, mu2)):
        n_m2, mu_si = n * 1e4, abs(mu) * 1e-4
        d = 1 + (mu_si * B) ** 2
        sxx += E * abs(n_m2) * mu_si / d
        sxy += E * n_m2 * mu_si ** 2 * B / d
    den = sxx ** 2 + sxy ** 2
    return sxx / den, sxy / den


def two_band_fit(B, rxx, rxy, guess=None):
    """ρxx(B)（片電阻）、ρxy(B)（Hall 電阻）一起擬合兩種載子。guess = (n1, μ1, n2, μ2)；沒給 → 從單一載子推。
    回傳 dict(ok, note, n1, mu1, n2, mu2, model)。"""
    from scipy.optimize import least_squares
    B, rxx, rxy = (np.asarray(v, float) for v in (B, rxx, rxy))
    ok = np.isfinite(B) & np.isfinite(rxx) & np.isfinite(rxy)
    B, rxx, rxy = B[ok], rxx[ok], rxy[ok]
    if B.size < 10:
        return dict(ok=False, note="資料點太少（至少 10 點，ρxx 和 ρxy 要在同一個磁場格點上）")
    sx, sy = max(np.max(np.abs(rxx)), 1e-12), max(np.max(np.abs(rxy)), 1e-12)
    if guess is None:
        k = np.polyfit(B, rxy, 1)[0] if np.ptp(B) > 0 else 0.0
        n0 = 1.0 / (E * abs(k)) * 1e-4 if k else 1e12
        r0 = float(rxx[np.argmin(np.abs(B))])
        mu0 = 1.0 / (E * n0 * 1e4 * r0) * 1e4 if r0 > 0 else 1000.0
        s = 1.0 if k >= 0 else -1.0
        guesses = [(s * n0, mu0, -s * n0 * 0.3, mu0 * 3), (s * n0, mu0, s * n0 * 0.3, mu0 * 5),
                   (s * n0 * 0.7, mu0 * 0.5, -s * n0 * 0.5, mu0 * 2)]
    else:
        guesses = [tuple(guess)]

    def res(p):
        n1, lm1, n2, lm2 = p[0] * 1e12, 10 ** p[1], p[2] * 1e12, 10 ** p[3]
        mx, my = two_band(B, n1, lm1, n2, lm2)
        return np.concatenate([(mx - rxx) / sx, (my - rxy) / sy])
    best = None
    for g in guesses:
        p0 = [g[0] / 1e12, np.log10(max(abs(g[1]), 1.0)), g[2] / 1e12, np.log10(max(abs(g[3]), 1.0))]
        try:
            r = least_squares(res, p0, bounds=([-1e3, 0, -1e3, 0], [1e3, 7, 1e3, 7]), max_nfev=4000)
        except Exception:
            continue
        if best is None or r.cost < best.cost:
            best = r
    if best is None or not np.all(np.isfinite(best.x)):
        return dict(ok=False, note="擬合沒有收斂")
    n1, mu1, n2, mu2 = best.x[0] * 1e12, 10 ** best.x[1], best.x[2] * 1e12, 10 ** best.x[3]
    if mu1 > mu2:                                      # 第 1 種 = 遷移率低的（多半是濃度高的那一種）
        n1, mu1, n2, mu2 = n2, mu2, n1, mu1
    rms = float(np.sqrt(np.mean(best.fun ** 2)))
    return dict(ok=True, note="", n1=float(n1), mu1=float(mu1), n2=float(n2), mu2=float(mu2), rms=rms,
                model=lambda b: two_band(b, n1, mu1, n2, mu2))


def kind_of(n):
    return "電洞" if n > 0 else "電子"
