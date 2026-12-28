"""電性傳輸的計算（PPMS 的 R–H、Hall、Hc2、BKT 共用；純數值，沒有畫圖）。

‧ 對稱化 / 反對稱化：Rxx(B) = [R(+B) + R(−B)] / 2、Rxy(B) = [R(+B) − R(−B)] / 2。
  有磁滯（鐵磁、反常 Hall）時要用「上升支的 +B 配下降支的 −B」，不然會做出假的反常 Hall 訊號。
‧ Hall：n₂D = 1 / (e·R_H)（R_H = dRxy/dB），μ = 1 / (e·n₂D·R□)。
‧ Hc2(T)：電阻降到正常態的某個比例（50%、90%）的磁場 / 溫度；GL 擬合
  垂直：Hc2⊥ = Φ0 / (2π ξ²) · (1 − T/Tc)；平行（2D 薄膜）：Hc2∥ = Φ0 √12 / (2π ξ d) · (1 − T/Tc)^½。
  WHH（髒極限）：Hc2(0) ≈ 0.69 · Tc · |dHc2/dT|。
‧ BKT：Halperin–Nelson R = R0 · exp(−b / √(T/T_BKT − 1))；
  等價的直線：(d lnR / dT)^(−2/3) 對 T 是直線，和 T 軸的交點 = T_BKT。I–V：V ∝ I^α，α = 3 的溫度 = T_BKT。
"""
from __future__ import annotations

import numpy as np

E = 1.602176634e-19          # C
PHI0 = 2.067833848e-15       # Wb（T·m²）
OE_PER_T = 1e4

GEOMS = ["電阻 R", "片電阻 R□（填寬、長）", "電阻率 ρ（寬、長、厚）"]


# ============================================================================================ 幾何
def geo_factor(geom, w_um=None, l_um=None, t_nm=None):
    """R → R□ 或 ρ 的係數。回傳 (係數, 單位文字)；資料不夠 → ValueError。"""
    if not geom or geom == GEOMS[0]:
        return 1.0, "Ω"
    if not (w_um and l_um) or w_um <= 0 or l_um <= 0:
        raise ValueError("片電阻 / 電阻率要填通道的寬（W）和長（L，兩個電壓接點之間的距離）")
    if geom == GEOMS[1]:
        return w_um / l_um, "Ω/□"
    if not t_nm or t_nm <= 0:
        raise ValueError("電阻率要填厚度（nm）")
    return w_um / l_um * t_nm * 1e-7, "Ω·cm"          # W/L × t（cm）


def geometry_params(adv=True):
    from .registry import P
    return [
        P("geom", "換算", GEOMS[0], choices=GEOMS, adv=adv,
          tip="片電阻 R□ = R × W / L；電阻率 ρ = R × W × 厚度 / L。W、L 可以從 Flake 定位頁的電極設計看"),
        P("w_um", "通道寬 W (µm)", None, kind="optfloat", adv=adv),
        P("l_um", "電壓接點間距 L (µm)", None, kind="optfloat", adv=adv),
        P("t_nm", "厚度 (nm)", None, kind="optfloat", adv=adv, tip="算電阻率時才需要（可以用 AFM 量到的厚度）"),
    ]


# ============================================================================================ 對稱化
def _mean_by_x(x, y):
    """同一個 x 有好幾點：取平均；回傳排序好的 (x, y)。"""
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if x.size == 0:
        return x, y
    order = np.argsort(x, kind="stable")
    x, y = x[order], y[order]
    ux, inv = np.unique(x, return_inverse=True)
    if ux.size == x.size:
        return x, y
    s = np.bincount(inv, weights=y)
    c = np.bincount(inv)
    return ux, s / c


def sweep_branches(B):
    """依磁場掃描方向分成上升（dB > 0）、下降（dB < 0）兩組的布林遮罩。"""
    B = np.asarray(B, float)
    d = np.gradient(B) if B.size > 1 else np.zeros_like(B)
    scale = np.nanmax(np.abs(B)) if np.isfinite(B).any() else 1.0
    tol = 1e-6 * (scale or 1.0)
    up = d > tol
    down = d < -tol
    return up, down


def symmetrize(B, R, grid=None, branches=False, n=201):
    """回傳 dict(B=|B| 的格點（0 → Bmax）, sym, anti, ok, note)。

    branches=False：所有點一起（同一個 B 取平均），sym(B) = [R(B) + R(−B)]/2。
    branches=True ：上升支 R↑ 和下降支 R↓ 分開，sym(B) = [R↑(B) + R↓(−B)]/2、anti(B) = [R↑(B) − R↓(−B)]/2
                   （格點包含負的 B：回傳完整的 −Bmax → +Bmax，適合有磁滯的迴線）。"""
    B = np.asarray(B, float)
    R = np.asarray(R, float)
    ok = np.isfinite(B) & np.isfinite(R)
    if ok.sum() < 6:
        return dict(B=np.array([]), sym=np.array([]), anti=np.array([]), ok=False, note="資料點太少")
    if not branches:
        x, y = _mean_by_x(B[ok], R[ok])
        bmax = min(float(np.max(x)), float(-np.min(x)))
        if not bmax > 0:
            return dict(B=np.array([]), sym=np.array([]), anti=np.array([]), ok=False,
                        note="磁場沒有正負兩邊（要掃 +B 和 −B 才能對稱化）")
        g = np.linspace(0, bmax, n) if grid is None else np.asarray(grid, float)
        rp, rm = np.interp(g, x, y), np.interp(-g, x, y)
        return dict(B=g, sym=(rp + rm) / 2, anti=(rp - rm) / 2, ok=True, note="")
    up, down = sweep_branches(B)
    up &= ok
    down &= ok
    if up.sum() < 3 or down.sum() < 3:
        return dict(B=np.array([]), sym=np.array([]), anti=np.array([]), ok=False,
                    note="分開上升 / 下降支需要來回掃（+B → −B → +B）")
    xu, yu = _mean_by_x(B[up], R[up])
    xd, yd = _mean_by_x(B[down], R[down])
    lo = max(float(xu.min()), float(-xd.max()))
    hi = min(float(xu.max()), float(-xd.min()))
    if not hi > lo:
        return dict(B=np.array([]), sym=np.array([]), anti=np.array([]), ok=False, note="上升、下降支的磁場範圍對不起來")
    g = np.linspace(lo, hi, n) if grid is None else np.asarray(grid, float)
    ru, rd = np.interp(g, xu, yu), np.interp(-g, xd, yd)
    return dict(B=g, sym=(ru + rd) / 2, anti=(ru - rd) / 2, ok=True, note="")


def mr_percent(B, rxx):
    """MR(%) = [Rxx(B) − Rxx(0)] / Rxx(0) × 100（Rxx(0) 用最靠近 0 的點）。"""
    B, rxx = np.asarray(B, float), np.asarray(rxx, float)
    if B.size == 0:
        return np.array([]), np.nan
    r0 = float(np.interp(0.0, B, rxx)) if B.min() <= 0 <= B.max() else float(rxx[np.argmin(np.abs(B))])
    return (rxx - r0) / r0 * 100.0, r0


def hall_fit(B_T, rxy, window=None):
    """Rxy 對 B（T）在 |B| 範圍內擬合直線：回傳 (斜率 Ω/T, 截距, 用了幾點)。"""
    B_T, rxy = np.asarray(B_T, float), np.asarray(rxy, float)
    ok = np.isfinite(B_T) & np.isfinite(rxy)
    if window is not None:
        lo, hi = window
        a = np.abs(B_T)
        if lo is not None:
            ok &= a >= lo
        if hi is not None:
            ok &= a <= hi
    if ok.sum() < 3:
        return np.nan, np.nan, int(ok.sum())
    k, b = np.polyfit(B_T[ok], rxy[ok], 1)
    return float(k), float(b), int(ok.sum())


def hall_err(B_T, rxy, window=None):
    """hall_fit 斜率的誤差（Ω/T；v0.123）：用同一段 |B|，前後點有關聯時照有效點數算。"""
    from .confidence import slope
    B_T, rxy = np.asarray(B_T, float), np.asarray(rxy, float)
    lo, hi = window if window is not None else (None, None)
    a = np.abs(B_T)
    m = (a >= (lo if lo is not None else 0)) & (a <= (hi if hi is not None else np.inf))
    return slope(B_T[m], rxy[m])[2]


def carriers(slope_ohm_per_T, r_sheet=None):
    """Hall 斜率 → (n₂D cm⁻², 類型, μ cm²/Vs)。斜率 > 0 = 電洞（接線方向相反時正負也會相反）。"""
    if not np.isfinite(slope_ohm_per_T) or slope_ohm_per_T == 0:
        return np.nan, "", np.nan
    n_m2 = 1.0 / (E * abs(slope_ohm_per_T))
    n_cm2 = n_m2 * 1e-4
    kind = "電洞" if slope_ohm_per_T > 0 else "電子"
    mu = np.nan
    if r_sheet is not None and np.isfinite(r_sheet) and r_sheet > 0:
        mu = 1.0 / (E * n_m2 * r_sheet) * 1e4             # m²/Vs → cm²/Vs
    return n_cm2, kind, mu


# ============================================================================================ Hc2
def crossing(x, y, level):
    """y(x) 第一次穿過 level 的 x（線性內插）；沒有 → nan。x 依原本順序。"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if x.size < 2:
        return np.nan
    order = np.argsort(x)
    x, y = x[order], y[order]
    s = np.sign(y - level)
    idx = np.where(np.diff(s) != 0)[0]
    if idx.size == 0:
        return np.nan
    i = idx[-1]                                   # 從高溫 / 高磁場那一端往下第一個穿越
    x0, x1, y0, y1 = x[i], x[i + 1], y[i], y[i + 1]
    return float(x0 + (level - y0) * (x1 - x0) / (y1 - y0)) if y1 != y0 else float(x0)


def normal_value(x, y, frac=0.1):
    """正常態的值：x 最大那一端 frac 比例的點取中位數。"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3:
        return np.nan
    x, y = x[ok], y[ok]
    n = max(3, int(round(frac * x.size)))
    return float(np.median(y[np.argsort(x)[-n:]]))


def group_by(values, tol):
    """依數值分組（相差 < tol 視為同一組）：回傳 [(代表值, 索引陣列)]，依代表值排序。"""
    v = np.asarray(values, float)
    ok = np.where(np.isfinite(v))[0]
    if ok.size == 0:
        return []
    order = ok[np.argsort(v[ok])]
    groups, cur = [], [order[0]]
    for i in order[1:]:
        if abs(v[i] - v[cur[-1]]) <= tol:
            cur.append(i)
        else:
            groups.append(cur)
            cur = [i]
    groups.append(cur)
    return [(float(np.median(v[g])), np.array(sorted(g))) for g in groups]


def gl_fit(T, H_T, orient="垂直"):
    """GL 擬合 Hc2(T)（H 用 T）。回傳 dict(Tc, xi_nm, d_nm, slope, H0_whh, ok, note, model(T))。

    垂直：Hc2 = a (1 − T/Tc) → ξ(0) = √(Φ0 / (2π a))。
    平行：Hc2² = c (1 − T/Tc) → 需要 ξ(0) 才能算 d：d = √12 Φ0 / (2π ξ √c)（ξ 由 xi_nm 參數給）。"""
    T, H = np.asarray(T, float), np.asarray(H_T, float)
    ok = np.isfinite(T) & np.isfinite(H) & (H >= 0)
    T, H = T[ok], H[ok]
    if T.size < 2:
        return dict(ok=False, note="點太少（至少 2 個磁場或溫度）")
    y = H if orient == "垂直" else H ** 2
    k, b = np.polyfit(T, y, 1)                        # y = b + k T = b (1 − T/Tc)
    if not (k < 0 and b > 0):
        return dict(ok=False, note="Hc2 沒有隨溫度下降（資料或準則不對？）")
    Tc = -b / k
    out = dict(ok=True, note="", Tc=float(Tc), slope=float(k), model=None)
    if orient == "垂直":
        out["xi_nm"] = float(np.sqrt(PHI0 / (2 * np.pi * b)) * 1e9)
        out["H0_whh"] = float(0.69 * Tc * abs(k))
        out["model"] = lambda t: np.clip(b + k * np.asarray(t, float), 0, None)
    else:
        out["c"] = float(b)
        out["model"] = lambda t: np.sqrt(np.clip(b + k * np.asarray(t, float), 0, None))
    return out


def d_from_parallel(c_T2, xi_nm):
    """平行場：Hc2∥² = c (1 − T/Tc) → 超導層厚度 d = √12 Φ0 / (2π ξ √c)（nm）。"""
    if not (c_T2 and c_T2 > 0 and xi_nm and xi_nm > 0):
        return np.nan
    return float(np.sqrt(12) * PHI0 / (2 * np.pi * xi_nm * 1e-9 * np.sqrt(c_T2)) * 1e9)


# ============================================================================================ BKT
def hn_linear(T, R, rmin=0.005, rmax=0.5, smooth=5):
    """(d lnR/dT)^(−2/3) 對 T 擬合直線（只用 R/Rn 在 rmin–rmax 之間的點）→ T_BKT。
    回傳 dict(ok, T_bkt, Tg, yg, fit_mask, note)。"""
    T, R = np.asarray(T, float), np.asarray(R, float)
    ok = np.isfinite(T) & np.isfinite(R) & (R > 0)
    T, R = T[ok], R[ok]
    if T.size < 10:
        return dict(ok=False, note="點太少")
    o = np.argsort(T)
    T, R = T[o], R[o]
    Rn = normal_value(T, R)
    rel = R / Rn
    sel = (rel >= rmin) & (rel <= rmax)
    if sel.sum() < 6:
        return dict(ok=False, note=f"R / Rn 在 {rmin:g}–{rmax:g} 之間的點太少（要量到接近零電阻）")
    t, lr = T[sel], np.log(R[sel])
    if smooth and smooth > 2 and t.size > smooth:
        kern = np.ones(int(smooth)) / int(smooth)
        lr = np.convolve(lr, kern, mode="same")
        t, lr = t[smooth // 2: -(smooth // 2) or None], lr[smooth // 2: -(smooth // 2) or None]
    d = np.gradient(lr, t)
    good = np.isfinite(d) & (d > 0)
    if good.sum() < 5:
        return dict(ok=False, note="ln R 沒有隨溫度上升（不像超導轉變）")
    tg, yg = t[good], d[good] ** (-2.0 / 3.0)
    k, b = np.polyfit(tg, yg, 1)
    if not k > 0:
        return dict(ok=False, note="(d lnR/dT)^(−2/3) 不是隨溫度上升的直線：不像 BKT")
    return dict(ok=True, T_bkt=float(-b / k), Tg=tg, yg=yg, k=float(k), b=float(b), Rn=Rn, note="")


def hn_fit(T, R, T_guess, rmin=0.005, rmax=0.5):
    """Halperin–Nelson 直接擬合 R = R0 exp(−b / √(T/T_BKT − 1))。回傳 dict(ok, T_bkt, R0, b, model)。"""
    from .fitting import curve_fit
    T, R = np.asarray(T, float), np.asarray(R, float)
    ok = np.isfinite(T) & np.isfinite(R) & (R > 0)
    T, R = T[ok], R[ok]
    Rn = normal_value(T, R)
    sel = (R / Rn >= rmin) & (R / Rn <= rmax)
    if sel.sum() < 6 or not np.isfinite(T_guess):
        return dict(ok=False, note="點太少")
    t, r = T[sel], R[sel]

    def f(tt, lnR0, b, tb):
        x = np.clip(tt / tb - 1, 1e-9, None)
        return lnR0 - b / np.sqrt(x)
    tb0 = min(T_guess, float(t.min()) * 0.999)
    try:
        popt, _ = curve_fit(f, t, np.log(r), p0=[np.log(Rn), 1.0, tb0],
                            bounds=([-np.inf, 1e-4, 0.0], [np.inf, 100.0, float(t.min())]), maxfev=20000)
    except Exception as e:
        return dict(ok=False, note=f"擬合失敗：{e}")
    lnR0, b, tb = popt
    return dict(ok=True, T_bkt=float(tb), R0=float(np.exp(lnR0)), b=float(b),
                model=lambda tt: np.exp(f(np.asarray(tt, float), lnR0, b, tb)))


def iv_alpha(I, V, window=None):
    """V ∝ I^α：log|V| 對 log|I| 擬合直線的斜率（只用正的 I、V，或取絕對值）。"""
    I, V = np.abs(np.asarray(I, float)), np.abs(np.asarray(V, float))
    ok = np.isfinite(I) & np.isfinite(V) & (I > 0) & (V > 0)
    if window is not None:
        lo, hi = window
        if lo is not None:
            ok &= I >= lo
        if hi is not None:
            ok &= I <= hi
    if ok.sum() < 4:
        return np.nan
    k, _ = np.polyfit(np.log(I[ok]), np.log(V[ok]), 1)
    return float(k)


def t_at_alpha(Ts, alphas, target=3.0):
    """α(T) 內插出 α = target 的溫度。"""
    Ts, a = np.asarray(Ts, float), np.asarray(alphas, float)
    ok = np.isfinite(Ts) & np.isfinite(a)
    if ok.sum() < 2:
        return np.nan
    o = np.argsort(Ts[ok])
    return crossing(Ts[ok][o], a[ok][o], target)
