"""Raman 材料資料庫：常用 2D 材料的特徵峰（位置、找峰的範圍）、判斷層數的規則，和「強度比 → 厚度」的校正。

‧ 內建的數值是室溫、可見光雷射（多數是 532 nm）的文獻值；峰位會隨應力、摻雜、溫度、基板移動幾個 cm⁻¹，
  所以每個峰都有一個「找峰範圍」（位置 ± 半寬），擬合時峰位只能在這個範圍裡。
‧ 實驗室可以自己加材料、改峰位：存在設定資料夾的 raman_materials.json（同名的會蓋掉內建的）。
‧ 不碰 Tk（pytest 可以直接測）。

主要參考（數值都是 ± 幾 cm⁻¹ 的典型值）：
  石墨烯 Ferrari 2006；hBN Gorbachev 2011；MoS₂ Lee 2010（A1g − E2g：1L 18–20、2L 21–22.3、塊材 ~25）；
  WS₂ / WSe₂ Zhao 2013；MoSe₂ / MoTe₂ / WSe₂ 的 B2g 只在 2 層以上出現（Tonndorf 2013、O'Brien 2016）；
  NbSe₂ Hill 2018（A1g ~227–230、E2g ~236–250、雙聲子 ~180）；2H-TaS₂（雙聲子 ~180、E2g ~288、A1g ~405）；
  1T-TaS₂（室溫 NC 相 ~60、~75 cm⁻¹；低溫 C 相在 60–130、230–400 cm⁻¹ 多出很多峰）。
"""
from __future__ import annotations

import json
import os
import time

import numpy as np


def _pk(name, pos, hw, note="", disp=0.0, broad=False):
    """一個峰：名稱、位置 (cm⁻¹)、找峰半寬、說明、隨雷射能量的移動 (cm⁻¹/eV)、是不是寬峰（雙聲子等）。"""
    return dict(name=name, pos=float(pos), hw=float(hw), note=note, disp=float(disp), broad=bool(broad))


BUILTIN = {
    "石墨烯 / 石墨": dict(
        key="graphene", main="G",
        peaks=[_pk("D", 1350, 30, "缺陷（有 hBN 時和 hBN 峰很接近）", disp=50), _pk("G", 1582, 22),
               _pk("D'", 1620, 10, "缺陷"), _pk("2D", 2678, 50, "位置隨雷射移動 ~100 cm⁻¹/eV", disp=100)],
        layer=dict(kind="graphene"),
        note="單層：2D 是單一 Lorentzian、FWHM ≈ 24–35 cm⁻¹、I(2D)/I(G) > 2。應變 / 摻雜請用「應變 / 摻雜分解」。"),
    "hBN": dict(
        key="hbn", main="E2g",
        peaks=[_pk("E2g", 1366, 15)],
        layer=dict(kind="hbn", bulk=1366.0),
        note="單層的 E2g 往上移最多 ~4 cm⁻¹、雙層 ~1 cm⁻¹（基板會影響）；厚度建議用「E2g / Si 強度比」配合 AFM 校正。"),
    "MoS₂": dict(
        key="mos2", main="A1g",
        peaks=[_pk("E2g", 384, 9, "面內"), _pk("A1g", 406, 9, "面外")],
        layer=dict(kind="diff", a="A1g", b="E2g",
                   table=[(20.5, "1 層"), (22.6, "2 層"), (23.6, "3 層"), (24.5, "4 層")], above="5 層以上（塊材 ~25–26）"),
        note="層數看 A1g − E2g：1L 18–20、2L 21–22.3、3L ~23、塊材 ~25（Lee 2010）。應力、摻雜、hBN 包覆會讓間距變大。"),
    "WS₂": dict(
        key="ws2", main="A1g",
        peaks=[_pk("2LA(M)", 351, 6, "532 nm 共振時很強"), _pk("E2g", 356, 6), _pk("A1g", 419, 6)],
        layer=dict(kind="position", peak="A1g", table=[(419.3, "可能是 1 層"), (420.8, "少數幾層")],
                   above="接近塊材（~421）"),
        note="A1g 從單層 ~418.5 升到塊材 ~421.3，差異小，要搭配 PL 或 AFM。532 nm 時 2LA(M) 和 E2g 疊在一起。"),
    "MoSe₂": dict(
        key="mose2", main="A1g",
        peaks=[_pk("A1g", 241, 6), _pk("E2g", 287, 6), _pk("B2g", 353, 6, "只在 2 層以上出現")],
        layer=dict(kind="presence", peak="B2g", need="A1g",
                   present="2 層以上（看得到 B2g）", absent="可能是 1 層（塊材也看不到 B2g，要搭配 OM / AFM）"),
        note="A1g 隨層數變化很小（2→3 層只差 ~1 cm⁻¹）；看 ~353 cm⁻¹ 的 B2g 有沒有出現。"),
    "WSe₂": dict(
        key="wse2", main="E2g+A1g",
        peaks=[_pk("E2g+A1g", 250, 8, "單層時兩個峰幾乎重疊"), _pk("2LA(M)", 260, 6), _pk("B2g", 308, 6, "只在 2 層以上出現")],
        layer=dict(kind="presence", peak="B2g", need="E2g+A1g",
                   present="2 層以上（看得到 B2g）", absent="可能是 1 層（塊材也看不到 B2g）"),
        note="看 ~308 cm⁻¹ 的 B2g：單層沒有、2 層以上才有。"),
    "MoTe₂（2H）": dict(
        key="mote2", main="E2g",
        peaks=[_pk("A1g", 172, 6), _pk("E2g", 234, 6), _pk("B2g", 290, 6, "只在 2 層以上出現")],
        layer=dict(kind="presence", peak="B2g", need="E2g",
                   present="2 層以上（看得到 B2g）", absent="可能是 1 層（塊材也看不到 B2g）"),
        note="2H 相；1T′ 相的峰完全不同。MoTe₂ 在空氣中會慢慢氧化。"),
    "NbSe₂（2H）": dict(
        key="nbse2", main="A1g",
        peaks=[_pk("雙聲子", 180, 30, "寬峰（軟模、二階）", broad=True), _pk("A1g", 229, 8), _pk("E2g", 240, 14)],
        layer=dict(kind="note",
                   text="E2g 隨層數變化比 A1g 明顯（Hill 2018）；準確的層數要看 < 40 cm⁻¹ 的剪切模（要低波數濾片）"),
        note="薄的 NbSe₂ 在空氣中很快劣化（峰變寬、變弱），最好 hBN 包覆後再量。"),
    "TaS₂（2H）": dict(
        key="tas2_2h", main="A1g",
        peaks=[_pk("雙聲子", 180, 30, "寬峰（二階）", broad=True), _pk("E2g", 287, 12), _pk("A1g", 405, 10)],
        layer=dict(kind="note", text="層數通常用 AFM；E2g、A1g 強度隨厚度變，沒有像 MoS₂ 那樣的固定間距規則"),
        note="室溫值；低溫（CDW 相）會多出 ~50–160 cm⁻¹ 的振幅模。"),
    "TaS₂（1T）": dict(
        key="tas2_1t", main="NC 75",
        peaks=[_pk("NC 60", 60, 6, "低波數（要低波數濾片）"), _pk("NC 75", 75, 6, "低波數")],
        layer=dict(kind="note", text="室溫 NC 相看 ~60、~75 cm⁻¹；降溫進入 C 相時 60–130、230–400 cm⁻¹ 會多出很多峰；"
                                    "很薄（< 4–10 nm）時 C 相可能被抑制"),
        note="CDW 相不同，峰差很多；看相變請量不同溫度。"),
    "TaSe₂（2H）": dict(
        key="tase2", main="A1g",
        peaks=[_pk("雙聲子", 150, 30, "寬峰", broad=True), _pk("E2g", 208, 8), _pk("A1g", 235, 8)],
        layer=dict(kind="note", text="層數通常用 AFM"),
        note=""),
    "黑磷（BP）": dict(
        key="bp", main="A2g",
        peaks=[_pk("A1g", 362, 8), _pk("B2g", 439, 8), _pk("A2g", 467, 8)],
        layer=dict(kind="note", text="面內異向：用「偏振」分析看 A1g / A2g 強度隨角度的變化判斷扶手椅方向"),
        note="在空氣中很快劣化。"),
    "Bi₂Se₃": dict(
        key="bi2se3", main="A1g(2)",
        peaks=[_pk("A1g(1)", 72, 8), _pk("Eg(2)", 131, 8), _pk("A1g(2)", 174, 8)],
        layer=dict(kind="note", text="很薄時 A1g(1) 強度相對變大；層數通常用 AFM"),
        note=""),
    "Si（基板）": dict(
        key="si", main="Si",
        peaks=[_pk("Si", 520.7, 10), _pk("2TO", 960, 40, "二階，弱", broad=True)],
        layer=dict(kind="note", text=""),
        note="校正位移用；flake 越厚 Si 峰越弱（可以拿來估厚度）。"),
}

USER_FILE = "raman_materials.json"
CAL_FILE = "raman_thickness.json"


def _data_dir():
    from ..core.settings import data_dir
    return str(data_dir())


def user_path():
    return os.path.join(_data_dir(), USER_FILE)


def load_user(path=None):
    p = path or user_path()
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_user(d, path=None):
    p = path or user_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _norm_material(m):
    peaks = []
    for q in m.get("peaks", []):
        try:
            peaks.append(_pk(str(q["name"]), float(q["pos"]), float(q.get("hw", 8)), q.get("note", ""),
                             float(q.get("disp", 0)), bool(q.get("broad", False))))
        except (KeyError, TypeError, ValueError):
            continue
    main = m.get("main") or (peaks[0]["name"] if peaks else "")
    return dict(key=m.get("key", ""), main=main, peaks=peaks, layer=m.get("layer") or dict(kind="note", text=""),
                note=m.get("note", ""), user=bool(m.get("user")))


def all_materials(user=None):
    """內建 ＋ 自己加的（同名的用自己的）。"""
    out = {k: _norm_material(v) for k, v in BUILTIN.items()}
    for k, v in (load_user() if user is None else user).items():
        out[k] = _norm_material(dict(v, user=True))
    return out


NAMES = list(BUILTIN)          # 分析的下拉選單（就地更新：加了材料以後 refresh_names()）


def refresh_names():
    NAMES[:] = list(all_materials())
    return NAMES


def get(name):
    """材料名稱 → 峰表。MoS2、mos₂、石墨烯 這種寫法也認得；找不到就說清楚（v0.105.0：以前會默默當成 MoS₂，算出錯的結果）。"""
    from ..core.units import match_choice
    mats = all_materials()
    k = match_choice(name, mats)
    if k is None:
        raise ValueError(f"沒有「{name}」這個材料。可以用的：{'、'.join(mats)}。"
                         "自己加的材料存在每台電腦上：在別台電腦要先到「材料…」加一次")
    return mats[k]


def _isnum(t):
    try:
        float(t)
        return True
    except ValueError:
        return False


def parse_peaks_text(text):
    """「名稱 位置 [半寬] [說明]」一行一個峰（名稱可以有空白）→ ([peak], [看不懂的行])。"""
    peaks, bad = [], []
    for ln in str(text or "").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        toks = s.replace("，", " ").replace(",", " ").split()
        idx = [i for i, t in enumerate(toks) if _isnum(t)]
        if not idx or idx[0] == 0:
            bad.append(s)
            continue
        i = idx[0]
        name, pos = " ".join(toks[:i]), float(toks[i])
        hw, j = 8.0, i + 1
        if j < len(toks) and _isnum(toks[j]):
            hw, j = abs(float(toks[j])) or 8.0, j + 1
        peaks.append(_pk(name, pos, hw, " ".join(toks[j:])))
    return peaks, bad


def peaks_text(m):
    return "\n".join(f"{q['name']} {q['pos']:g} {q['hw']:g}" + (f" {q['note']}" if q["note"] else "") for q in m["peaks"])


def shifted(m, laser_ev=None):
    """依雷射能量移動有色散的峰（石墨烯 D、2D）；資料庫的值是 532 nm（2.331 eV）。"""
    if not laser_ev:
        return m["peaks"]
    out = []
    for q in m["peaks"]:
        q = dict(q)
        if q.get("disp"):
            q["pos"] = q["pos"] + q["disp"] * (laser_ev - 2.331)
        out.append(q)
    return out


LASERS = {"532 nm": 2.331, "514.5 nm": 2.410, "488 nm": 2.541, "633 nm": 1.959, "785 nm": 1.579, "457 nm": 2.713}


# ============================================================================================ 擬合
def lorentz(x, A, x0, w):
    return A / (1 + ((x - x0) / (w / 2)) ** 2)


def pvoigt(x, A, x0, w, eta):
    g = np.exp(-4 * np.log(2) * ((x - x0) / w) ** 2)
    return A * (eta * 1 / (1 + ((x - x0) / (w / 2)) ** 2) + (1 - eta) * g)


def groups(peaks, gap=3.0):
    """找峰範圍重疊（或很近）的峰放在一起擬合。"""
    ps = sorted(peaks, key=lambda q: q["pos"])
    out = []
    for q in ps:
        lo, hi = q["pos"] - q["hw"], q["pos"] + q["hw"]
        if out and lo <= out[-1]["hi"] + gap:
            out[-1]["peaks"].append(q)
            out[-1]["hi"] = max(out[-1]["hi"], hi)
        else:
            out.append(dict(lo=lo, hi=hi, peaks=[q]))
    return out


def fit_group(x, y, grp, profile="Lorentzian", pad=None):
    """一組峰（可能重疊）一起擬合：直線背景 ＋ 每個峰一個 Lorentzian（或 pseudo-Voigt）。
    回傳 {峰名稱: dict(ok, pos, fwhm, height, area, snr, note)}, 擬合曲線 (xf, yf), 範圍。"""
    from ..core.fitting import curve_fit, errors
    ps = grp["peaks"]
    wide = max(q["hw"] for q in ps)
    pad = pad if pad is not None else max(8.0, 0.8 * wide)
    lo, hi = grp["lo"] - pad, grp["hi"] + pad
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    m = (x >= lo) & (x <= hi) & np.isfinite(y)
    res = {q["name"]: dict(ok=False, pos=np.nan, pos_err=np.nan, fwhm=np.nan, height=np.nan, area=np.nan, snr=np.nan,
                           note="範圍內資料點太少") for q in ps}
    if m.sum() < 4 * len(ps) + 4:
        return res, (np.array([]), np.array([])), (lo, hi)
    xs, ys = x[m], y[m]
    step = float(np.median(np.diff(np.sort(xs)))) or 1.0
    n = max(3, xs.size // 10)
    o = np.argsort(xs)
    xs, ys = xs[o], ys[o]
    b0 = float(np.median(ys[:n]))
    b1 = (float(np.median(ys[-n:])) - b0) / max(xs[-1] - xs[0], 1e-9)
    voigt = str(profile).startswith("Voigt")
    k = 4 if voigt else 3

    def model(xx, *p):
        out = p[0] + p[1] * (xx - xs[0])
        for i in range(len(ps)):
            seg = p[2 + i * k: 2 + (i + 1) * k]
            out = out + (pvoigt(xx, *seg) if voigt else lorentz(xx, *seg))
        return out
    p0 = [b0, b1]
    lb = [-np.inf, -np.inf]
    ub = [np.inf, np.inf]
    span = float(ys.max() - ys.min()) or 1.0
    for q in ps:
        j = int(np.argmin(np.abs(xs - q["pos"])))
        base = b0 + b1 * (xs[j] - xs[0])
        A0 = max(float(ys[max(0, j - 2):j + 3].max() - base), span * 0.02)
        w0 = min(max(4 * step, (q["hw"] if q["broad"] else 0.6 * q["hw"])), 2.5 * q["hw"])
        wmax = 4.0 * q["hw"] if q["broad"] else max(2.2 * q["hw"], 6 * step)
        p0 += [A0, q["pos"], w0] + ([0.7] if voigt else [])
        lb += [0.0, q["pos"] - q["hw"], 1.2 * step] + ([0.0] if voigt else [])
        ub += [span * 5 + abs(b0), q["pos"] + q["hw"], wmax] + ([1.0] if voigt else [])
    p0 = [min(max(v, l + 1e-9 if np.isfinite(l) else v), u - 1e-9 if np.isfinite(u) else v) for v, l, u in zip(p0, lb, ub)]
    try:
        popt, cov = curve_fit(model, xs, ys, p0=p0, bounds=(lb, ub), maxfev=4000)
    except Exception as e:
        for q in ps:
            res[q["name"]]["note"] = f"擬合失敗：{e}"
        return res, (np.array([]), np.array([])), (lo, hi)
    resid = ys - model(xs, *popt)
    err = errors(cov, len(popt))
    noise = float(np.std(np.diff(resid)) / np.sqrt(2)) or 1e-12
    for i, q in enumerate(ps):
        seg = popt[2 + i * k: 2 + (i + 1) * k]
        A, x0, w = float(seg[0]), float(seg[1]), abs(float(seg[2]))
        eta = float(seg[3]) if voigt else 1.0
        area = A * w * (eta * np.pi / 2 + (1 - eta) * np.sqrt(np.pi / (4 * np.log(2))))
        snr = A / noise
        at_edge = abs(x0 - (q["pos"] - q["hw"])) < 0.05 * q["hw"] or abs(x0 - (q["pos"] + q["hw"])) < 0.05 * q["hw"]
        ok = snr >= 4 and w > 1.5 * step
        note = "" if ok else f"看不到（高度只有雜訊的 {snr:.1f} 倍）"
        if ok and at_edge:
            note = "峰位貼在找峰範圍的邊上：可能不是這個峰，或範圍要調"
        res[q["name"]] = dict(ok=bool(ok), pos=x0, pos_err=float(err[3 + i * k]), fwhm=w, height=A, area=float(area), snr=float(snr), eta=eta,
                              note=note)
    xf = np.linspace(xs[0], xs[-1], 400)
    return res, (xf, model(xf, *popt)), (lo, hi)


def fit_material(x, y, m, profile="Lorentzian", laser_ev=None, also_si=True):
    """一條（扣過背景或沒扣都可以：每組自己有直線背景）光譜 → 每個峰的結果。"""
    peaks = shifted(m, laser_ev)
    names = {q["name"] for q in peaks}
    if also_si and "Si" not in names:
        peaks = peaks + [_pk("Si", 520.7, 10)]
    fits, curves = {}, []
    for g in groups(peaks):
        r, (xf, yf), win = fit_group(x, y, g, profile)
        fits.update(r)
        if xf.size:
            curves.append((xf, yf, win))
    return fits, curves


# ============================================================================================ 層數
def layer_guess(m, fits):
    """依材料的規則給層數參考：(結果文字, 根據) 或 None。"""
    rule = m.get("layer") or {}
    kind = rule.get("kind")
    if kind == "diff":
        a, b = fits.get(rule["a"]), fits.get(rule["b"])
        if not (a and b and a["ok"] and b["ok"]):
            return ("看不出來", f"要同時看到 {rule['a']}、{rule['b']}")
        d = a["pos"] - b["pos"]
        for lim, tag in rule["table"]:
            if d < lim:
                return (tag, f"{rule['a']} − {rule['b']} = {d:.1f} cm⁻¹")
        return (rule.get("above", "多層"), f"{rule['a']} − {rule['b']} = {d:.1f} cm⁻¹")
    if kind == "presence":
        need = fits.get(rule.get("need", ""))
        q = fits.get(rule["peak"])
        if need is not None and not need["ok"]:
            return ("看不出來", f"主峰 {rule.get('need')} 太弱")
        if q and q["ok"]:
            return (rule["present"], f"{rule['peak']} 在 {q['pos']:.1f} cm⁻¹（雜訊的 {q['snr']:.0f} 倍）")
        return (rule["absent"], f"沒有 {rule['peak']}（~{next((p['pos'] for p in m['peaks'] if p['name'] == rule['peak']), 0):g} cm⁻¹）")
    if kind == "position":
        q = fits.get(rule["peak"])
        if not (q and q["ok"]):
            return ("看不出來", f"看不到 {rule['peak']}")
        for lim, tag in rule["table"]:
            if q["pos"] < lim:
                return (tag, f"{rule['peak']} = {q['pos']:.1f} cm⁻¹（參考，差異很小）")
        return (rule.get("above", "多層"), f"{rule['peak']} = {q['pos']:.1f} cm⁻¹")
    if kind == "hbn":
        q = fits.get("E2g")
        if not (q and q["ok"]):
            return ("看不出來", "看不到 E2g")
        d = q["pos"] - rule.get("bulk", 1366.0)
        tag = "可能是 1 層" if d >= 2.5 else ("可能是 2 層" if d >= 0.8 else "多層（接近塊材）")
        return (tag, f"E2g = {q['pos']:.1f}（塊材 ~1366；1L 最多 +4、2L ~+1）")
    if kind == "graphene":
        g, d2 = fits.get("G"), fits.get("2D")
        if not (g and d2 and g["ok"] and d2["ok"]):
            return ("看不出來", "要同時看到 G、2D")
        ratio = d2["height"] / g["height"] if g["height"] > 0 else np.nan
        single = d2["fwhm"] <= 35 and ratio >= 1.5
        return ("可能是單層" if single else "多層或有應力 / 摻雜",
                f"2D FWHM {d2['fwhm']:.1f} cm⁻¹、I(2D)/I(G) {ratio:.2f}")
    if kind == "note" and rule.get("text"):
        return ("（參考）", rule["text"])
    return None


# ============================================================================================ 強度比 → 厚度
def cal_path():
    return os.path.join(_data_dir(), CAL_FILE)


def load_cal(path=None):
    try:
        with open(path or cal_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("points"), list) else {"points": []}
    except (OSError, ValueError):
        return {"points": []}


def save_cal(d, path=None):
    p = path or cal_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def add_cal(d, material, setup, t_nm, ratio, source=""):
    d.setdefault("points", []).append(dict(material=material, setup=setup or "預設", t_nm=float(t_nm),
                                           ratio=float(ratio), source=source, time=time.strftime("%Y-%m-%d %H:%M")))
    return d


def setups(d, material=None):
    return sorted({p.get("setup") or "預設" for p in d.get("points", []) if material is None or p["material"] == material})


def ratio_of(fits, main):
    """主峰面積 / Si 面積（Si 看不到 → nan）。"""
    a, s = fits.get(main), fits.get("Si")
    if not (a and s and a["ok"] and s["ok"] and s["area"] > 0):
        return np.nan
    return float(a["area"] / s["area"])


def cal_groups(d):
    """校正檔裡有哪些（材料, 設定）組合，依材料排好。"""
    return sorted({(p["material"], p.get("setup") or "預設") for p in d.get("points", [])})


def _interp0(ts, rs, t):
    """(0, 0) 加上校正點連成折線，在 t 的比值；超出最厚的點就沿最後一段延伸。"""
    T = np.r_[0.0, ts]
    R = np.r_[0.0, rs]
    if t <= T[-1]:
        return float(np.interp(t, T, R))
    t0, t1, r0, r1 = T[-2], T[-1], R[-2], R[-1]
    return float(r1 + (r1 - r0) * (t - t1) / max(t1 - t0, 1e-12))


def cal_check(d, material, setup, tol=0.3):
    """每個校正點和「用同一組其他（正常的）點內插」比，差太多的可能是量錯。
    要標哪一點：拿掉它之後其他點最一致的那一點（一個壞點會讓旁邊的點也看起來怪，不能只看誰差最多）；
    拿掉任何一點都沒有明顯變好（例如厚的地方干涉讓比值往回走）就不標。正常的點少於 3 個時不再標。
    回傳 [dict(i (在 d["points"] 的位置), t, ratio, pred, dev (相對差), flag)]，依厚度排好。"""
    idx = [i for i, p in enumerate(d.get("points", []))
           if p["material"] == material and (p.get("setup") or "預設") == (setup or "預設")]
    idx.sort(key=lambda i: d["points"][i]["t_nm"])

    def loo(i, excl):
        q = d["points"][i]
        others = sorted((d["points"][k]["t_nm"], d["points"][k]["ratio"]) for k in idx if k != i and k not in excl)
        if not others:
            return np.nan, np.nan, 0
        ts, rs = zip(*others)
        pred = _interp0(np.array(ts, float), np.array(rs, float), q["t_nm"])
        dev = (q["ratio"] - pred) / pred if pred > 0 else np.nan
        return pred, dev, len(others)

    def spread(excl):
        """其他點彼此一不一致：每一點用剩下的內插的相對差，平方加起來。"""
        tot = 0.0
        for i in idx:
            if i in excl:
                continue
            _, dev, n = loo(i, excl)
            tot += dev * dev if n and np.isfinite(dev) else 1.0
        return tot

    bad = set()
    while len(idx) - len(bad) >= 3:
        worst = max((abs(dev) for i in idx if i not in bad for _, dev, n in [loo(i, bad)] if n >= 2 and np.isfinite(dev)),
                    default=0.0)
        if worst <= tol:
            break
        s0 = spread(bad)
        c, s1 = min(((c, spread(bad | {c})) for c in idx if c not in bad), key=lambda q: q[1])
        if s1 > 0.35 * s0:
            break
        bad.add(c)
    out = []
    for i in idx:
        q = d["points"][i]
        pred, dev, _ = loo(i, bad)
        out.append(dict(i=i, t=float(q["t_nm"]), ratio=float(q["ratio"]), pred=float(pred), dev=float(dev),
                        flag=i in bad))
    return out


def thickness_from_ratio(d, material, setup, ratio):
    """依校正點內插。回傳 dict(ok, t_nm, how, note)。比值和厚度不是一路單調時（干涉）列出所有可能。"""
    pts = sorted(((p["t_nm"], p["ratio"]) for p in d.get("points", [])
                  if p["material"] == material and (p.get("setup") or "預設") == (setup or "預設")), key=lambda q: q[0])
    if not np.isfinite(ratio):
        return dict(ok=False, note="算不出強度比（要看得到主峰和 Si 520.7）")
    if not pts:
        return dict(ok=False, note=f"「{material}」在「{setup or '預設'}」還沒有校正點：用 AFM 量過的 flake 加幾點")
    cand = []
    t0, r0 = 0.0, 0.0                                 # 厚度 0 → 比值 0（薄的地方近似直線）
    for t1, r1 in pts:
        if (r0 - ratio) * (r1 - ratio) <= 0 and r1 != r0:
            cand.append(t0 + (ratio - r0) * (t1 - t0) / (r1 - r0))
        t0, r0 = t1, r1
    if not cand:
        return dict(ok=False, note=f"比值 {ratio:.3g} 超出校正範圍（校正點 {pts[0][0]:g}–{pts[-1][0]:g} nm）",
                    near=pts[-1][0])
    how = f"{len(pts)} 個校正點內插"
    note = "" if len(cand) == 1 else "比值隨厚度不是一路變大（干涉），有好幾個可能：" + "、".join(f"{c:.1f}" for c in cand) + " nm"
    if len(pts) == 1:
        note = (note + "；" if note else "") + "只有 1 個校正點（當成直線），多加幾點比較準"
    return dict(ok=True, t_nm=float(cand[0]), all=[float(c) for c in cand], how=how, note=note)
