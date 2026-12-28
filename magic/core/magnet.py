"""磁性量測的計算（SQUID 共用；純數值）。cgs 單位：M (emu)、H (Oe)。

‧ 換算：emu → emu/g（質量）、emu/cm³（體積）、χ = M / H（每克 / 每 cm³）。
  質量可以從 MPMS 檔頭的「INFO, 質量, SAMPLE_MASS」讀（MPMS3 寫的是 mg）；讀不到或不對就在參數填。
‧ 背景：只有基板 / 樣品座的檔，內插到樣品的溫度（或磁場）再相減。
‧ 超導體積分率：χ_v = M / (V·H)，完全抗磁 χ_v = −1 / (4π(1 − N))；分率 f = −4π χ_v (1 − N)。
  N = 退磁因子：長方體用 Aharoni（1998）的公式，球 = 1/3。
‧ Curie–Weiss：χ = C / (T − θ) + χ0；有莫耳質量時 μ_eff = √(8 C_mol) μ_B。
"""
from __future__ import annotations

import numpy as np

NORMS = ["原始（emu）", "emu/g（除以質量）", "emu/cm³（除以體積）", "χ（emu/g/Oe）", "χ_v（emu/cm³/Oe）"]
SHAPES = ["長方體（磁場沿著高）", "球", "直接填退磁因子 N"]


def header_mass_mg(ds):
    """MPMS 檔頭的樣品質量（mg）；沒有 → None。"""
    info = (getattr(ds, "header", None) or {}).get("info", {}) or {}
    for k, v in info.items():
        if str(k).strip().upper() == "SAMPLE_MASS":
            try:
                m = float(str(v).split()[0])
                return m if m > 0 else None
            except (ValueError, IndexError):
                return None
    return None


def norm_params():
    from .registry import P
    return [
        P("norm", "換算", NORMS[0], choices=NORMS,
          tip="除以質量 / 體積，或換成磁化率 χ = M / H（要有磁場欄位）"),
        P("mass_mg", "質量 (mg)", None, kind="optfloat", adv=True,
          tip="空白 = 讀檔頭的 SAMPLE_MASS（MPMS3 填的是 mg；不對就在這裡填）"),
        P("vol_mm3", "體積 (mm³)", None, kind="optfloat", adv=True),
        P("hcol", "磁場欄位（算 χ 用）", "Magnetic Field (Oe)", kind="column", adv=True),
    ]


def normalize(ds, M, p, warn=None):
    """依參數換算。回傳 (換算後的 M, 單位文字)；資料不夠時回傳原始值並 warn。"""
    norm = p.get("norm") or NORMS[0]
    if norm == NORMS[0]:
        return M, "emu"
    say = warn or (lambda s: None)
    out = np.asarray(M, float)
    if norm in (NORMS[1], NORMS[3]):
        m = p.get("mass_mg") or header_mass_mg(ds)
        if not m:
            say("要除以質量：檔頭沒有 SAMPLE_MASS，請在參數填質量 (mg)")
            return M, "emu"
        if not p.get("mass_mg"):
            say(f"質量用檔頭的 SAMPLE_MASS = {m:g} mg（不對請在參數填）")
        out = out / (m * 1e-3)
        unit = "emu/g"
    else:
        v = p.get("vol_mm3")
        if not v:
            say("要除以體積：請在參數填體積 (mm³)")
            return M, "emu"
        out = out / (v * 1e-3)
        unit = "emu/cm³"
    if norm in (NORMS[3], NORMS[4]):
        try:
            from .columns import resolve
            hc = resolve(ds.df, p.get("hcol") or "Magnetic Field (Oe)")
            H = ds.df[hc].to_numpy(float, na_value=np.nan)
        except Exception:
            say("算 χ 要有磁場欄位")
            return M, "emu"
        with np.errstate(divide="ignore", invalid="ignore"):
            out = np.where(np.abs(H) > 1e-9, out / H, np.nan)
        unit += "/Oe"
    return out, unit


def norm_label(unit, base="M"):
    return f"χ ({unit})" if unit.endswith("/Oe") else f"{base} ({unit})"


# ============================================================================================ 背景
def subtract_background(x_s, M_s, x_b, M_b):
    """背景內插到樣品的 x 再相減；樣品超出背景範圍的點 → nan。回傳 (扣完, 內插的背景, 超出幾點)。"""
    x_s, M_s = np.asarray(x_s, float), np.asarray(M_s, float)
    x_b, M_b = np.asarray(x_b, float), np.asarray(M_b, float)
    ok = np.isfinite(x_b) & np.isfinite(M_b)
    if ok.sum() < 2:
        return M_s * np.nan, M_s * np.nan, int(x_s.size)
    o = np.argsort(x_b[ok])
    xb, mb = x_b[ok][o], M_b[ok][o]
    xb, idx = np.unique(xb, return_index=True)
    mb = mb[idx]
    bg = np.interp(x_s, xb, mb, left=np.nan, right=np.nan)
    return M_s - bg, bg, int(np.sum(~np.isfinite(bg) & np.isfinite(x_s)))


# ============================================================================================ 退磁、分率
def demag_prism(a, b, c):
    """長方體 a × b × c（任意單位），磁場沿 c 方向的退磁因子 N（Aharoni, J. Appl. Phys. 83, 3432 (1998)）。"""
    a, b, c = a / 2.0, b / 2.0, c / 2.0                     # 公式用半邊長
    r = np.sqrt(a * a + b * b + c * c)
    ab, bc, ac = np.sqrt(a * a + b * b), np.sqrt(b * b + c * c), np.sqrt(a * a + c * c)
    t = ((b * b - c * c) / (2 * b * c) * np.log((r - a) / (r + a))
         + (a * a - c * c) / (2 * a * c) * np.log((r - b) / (r + b))
         + b / (2 * c) * np.log((ab + a) / (ab - a))
         + a / (2 * c) * np.log((ab + b) / (ab - b))
         + c / (2 * a) * np.log((bc - b) / (bc + b))
         + c / (2 * b) * np.log((ac - a) / (ac + a))
         + 2 * np.arctan(a * b / (c * r))
         + (a ** 3 + b ** 3 - 2 * c ** 3) / (3 * a * b * c)
         + (a * a + b * b - 2 * c * c) / (3 * a * b * c) * r
         + c / (a * b) * (ac + bc)
         - (ab ** 3 + bc ** 3 + ac ** 3) / (3 * a * b * c))
    return float(t / np.pi)


def demag_factor(shape, a=None, b=None, c=None, n=None):
    if shape == SHAPES[1]:
        return 1.0 / 3.0
    if shape == SHAPES[2]:
        if n is None or not 0 <= n < 1:
            raise ValueError("退磁因子 N 要在 0 到 1 之間")
        return float(n)
    if not (a and b and c) or min(a, b, c) <= 0:
        raise ValueError("長方體要填長、寬、高（mm，磁場沿著高）")
    return demag_prism(a, b, c)


def sc_fraction(M_emu, H_oe, V_cm3, N):
    """超導體積分率 f = −4π χ_v (1 − N)，χ_v = M / (V·H)（cgs）。"""
    if not (V_cm3 and V_cm3 > 0) or not H_oe:
        return np.nan
    chi_v = M_emu / (V_cm3 * H_oe)
    return float(-4 * np.pi * chi_v * (1 - N))


# ============================================================================================ Curie–Weiss
def curie_weiss(T, chi, with_chi0=True):
    """擬合 χ = C / (T − θ) + χ0。回傳 dict(ok, C, theta, chi0, r2, model)。"""
    from .fitting import curve_fit, errors
    T, chi = np.asarray(T, float), np.asarray(chi, float)
    ok = np.isfinite(T) & np.isfinite(chi) & (T > 0)
    T, chi = T[ok], chi[ok]
    if T.size < 5:
        return dict(ok=False, note="點太少（至少 5 點）")
    # 起始值：θ = 0 時 χ = χ0 + C·(1/T) 是直線
    if with_chi0:
        C0, c00 = np.polyfit(1.0 / T, chi, 1)
    else:
        C0, c00 = float(np.median(chi * T)), 0.0
    th0 = 0.0 if T.min() > 0 else -1.0

    def f3(t, C, th, c0):
        return C / (t - th) + c0

    def f2(t, C, th):
        return C / (t - th)
    try:
        tmin = float(T.min())
        if with_chi0:
            popt, cov = curve_fit(f3, T, chi, p0=[C0, min(th0, tmin * 0.9), c00],
                                bounds=([-np.inf, -np.inf, -np.inf], [np.inf, tmin * 0.999, np.inf]), maxfev=20000)
            C, th, c0 = popt
        else:
            popt, cov = curve_fit(f2, T, chi, p0=[C0, min(th0, tmin * 0.9)],
                                bounds=([-np.inf, -np.inf], [np.inf, tmin * 0.999]), maxfev=20000)
            (C, th), c0 = popt, 0.0
    except Exception as e:
        return dict(ok=False, note=f"擬合失敗：{e}")
    yf = C / (T - th) + c0
    r2 = 1 - float(np.sum((chi - yf) ** 2)) / (float(np.sum((chi - chi.mean()) ** 2)) or 1.0)
    err = errors(cov, len(popt))
    from .confidence import fit_visible                      # v0.123：R² = 0.003 也照樣給 C、θ → 看不出來就說看不出來
    seen, _ = fit_visible(chi, yf, len(popt)) if with_chi0 else (True, 0.0)
    why = ("χ 幾乎不隨溫度變，擬合不比一條水平線好" if not seen else
           "擬合出來的 C 是負的：磁化率不是照順磁的樣子隨低溫變大（可能是基板、背景漂移或超導）" if C <= 0 else "")
    return dict(ok=True, visible=not why, why=why, C=float(C), theta=float(th), chi0=float(c0), r2=r2, C_err=float(err[0]), theta_err=float(err[1]),
                model=lambda t: C / (np.asarray(t, float) - th) + c0)


def mu_eff(C_emu_K_per_Oe_per_g, molar_mass):
    """有效磁矩 μ_eff = √(8 C_mol)（μ_B），C_mol = C_g × 莫耳質量（emu·K/(Oe·mol)）。"""
    if not molar_mass or not np.isfinite(C_emu_K_per_Oe_per_g) or C_emu_K_per_Oe_per_g <= 0:
        return np.nan
    return float(np.sqrt(8 * C_emu_K_per_Oe_per_g * molar_mass))
