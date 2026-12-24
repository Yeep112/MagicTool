"""看資料的樣子，建議用哪一個分析（v0.104.0）。給第一次用、不知道該按哪個的人；只建議，不自己改。

for_dataset(ds, 機台) → {"analysis": 分析名稱, "why": 一句話（看到什麼）, "params": 要一起設的參數} 或 None（看不出來）。
只用讀好的資料算，很快；可以在背景執行緒呼叫。
"""
from __future__ import annotations

import numpy as np

T_COL, H_COL = "Temperature (K)", "Magnetic Field (Oe)"


def _col(ds, name):
    from .columns import find_col
    name = find_col(ds.df, name)
    if name is None:
        return np.array([])
    try:
        v = np.asarray(ds.df[name], float)
    except (TypeError, ValueError):
        return np.array([])
    return v[np.isfinite(v)]


def steady_T(T):
    """溫度固定（只有控溫的抖動）？→ (是不是, 溫度, 上下差多少)。溫差不到 0.5% 又不到 0.03 K 以上的下限才算固定。"""
    T = np.asarray(T, float)
    T = T[np.isfinite(T)]
    if T.size < 5:
        return False, float("nan"), float("nan")
    lo, mid, hi = np.percentile(T, [2, 50, 98])
    return bool(hi - lo < max(0.03, 0.005 * abs(mid))), float(mid), float(hi - lo)


def _signal(ds, inst):
    """真的有資料的電阻 / 直流磁矩欄位（只接 Bridge 3、MPMS3 的 Fixed Ctr、舊 MPMS 的 Long Moment 都算）；交流磁化率的檔 → None。"""
    from .columns import is_ac, pick_existing
    c, _sw = pick_existing(ds.df, "Bridge 1 Resistance (Ohms)" if inst == "PPMS" else "Moment (emu)")
    return None if c is None or (inst == "SQUID" and is_ac(ds.df, c)) or _col(ds, c).size < 5 else c


def curie_like(T, M, H):
    """固定磁場、順磁的 M–T（1/χ 在高溫是直線、低溫磁矩大很多）→ (擬合要從幾 K 開始)；不是 → None。"""
    ok = np.isfinite(T) & np.isfinite(M) & np.isfinite(H)
    T, M, H = T[ok], M[ok], H[ok]
    if T.size < 20 or T.max() < 80 or T.max() / max(T.min(), 1e-3) < 4 or np.ptp(H) > 0.02 * abs(np.median(H)) + 1 or abs(np.median(H)) < 20:
        return None
    if (M <= 0).any() or np.median(M[T <= np.percentile(T, 10)]) < 3 * np.median(M[T >= np.percentile(T, 90)]):
        return None
    lo = 0.4 * T.max()
    m = T >= lo
    if m.sum() < 8:
        return None
    r = np.corrcoef(T[m], 1 / M[m])[0, 1]
    return float(np.floor(lo / 10) * 10) if r > 0.995 else None


def _qd(ds, inst):
    from .columns import find_col
    ycol = _signal(ds, inst)
    if ycol is None:
        return None
    T, H = _col(ds, T_COL), _col(ds, H_COL)
    fixed, t0, _dt = steady_T(T)
    span = float(np.ptp(H)) if H.size else 0.0
    if fixed and span > 20 and np.unique(np.round(H)).size > 10:
        big = np.abs(H).max() >= 1e4                            # 小磁場用 Oe 寫
        lo, hi, unit = (H.min() / 1e4, H.max() / 1e4, "T") if big else (H.min(), H.max(), "Oe")
        return dict(analysis="R–H：磁阻與 Hall" if inst == "PPMS" else "M–H 迴線", params={},
                    why=f"溫度固定在 {t0:.3g} K，磁場從 {lo:.3g} 掃到 {hi:.3g} {unit}")
    if T.size < 20 or fixed:
        return None
    if inst == "PPMS" and H.size == T.size:                     # 好幾個固定磁場、每個都掃溫度 → Hc2
        k, n = np.unique(np.round(H / 1e4, 2), return_counts=True)
        big = k[n >= max(20, 0.04 * H.size)]
        if big.size >= 3 and n[n >= max(20, 0.04 * H.size)].sum() > 0.8 * H.size:
            return dict(analysis="Hc2(T) 相圖與 GL 擬合", params={}, why=f"同一個檔有 {big.size} 個磁場的 R–T（{big[0]:g} 到 {big[-1]:g} T）")
    tcol, hcol = find_col(ds.df, T_COL), find_col(ds.df, H_COL)
    if inst == "SQUID" and hcol is not None:
        t0 = curie_like(*(np.asarray(ds.df[c], float) for c in (tcol, ycol, hcol)))
        if t0 is not None:
            return dict(analysis="Curie–Weiss 擬合", params={"T_fit": f"{t0:g}, "},
                        why=f"磁場固定，磁矩隨溫度上升變小，{t0:g} K 以上 1/χ 是直線（順磁）")
    from .qd import auto_window, segments
    from .transition import transition
    x, y = np.asarray(ds.df[tcol], float), np.asarray(ds.df[ycol], float)
    try:
        segs = segments(ds, x, None, "T") or []
    except Exception:
        segs = []
    for seg, _name in segs[:4]:
        xs, ys = x[seg.slice], y[seg.slice]
        lo, hi = auto_window(xs, ys)
        m = np.isfinite(xs) & np.isfinite(ys) & (xs >= (lo if lo is not None else -1)) & (xs <= (hi if hi is not None else 1e9))
        if m.sum() < 8:
            continue
        r = transition(xs[m], ys[m])
        # 超導：低溫端的電阻不到正常態的 20%（真實的檔常常量到最低溫還沒完全到 0）；磁矩從接近 0 變成負的
        drop = abs(r["y_s"]) < 0.2 * abs(r["y_n"]) if inst == "PPMS" else (r["y_s"] < 0 and abs(r["y_n"]) < 0.2 * abs(r["y_s"]))
        if r["ok"] and drop and np.isfinite(r["T50"]):
            return dict(analysis="R–T 與 Tc" if inst == "PPMS" else "M–T 與 Tc", params={},
                        why=f"{'電阻' if inst == 'PPMS' else '磁矩'}在 {r['T50']:.3g} K 附近" + (("掉到 0" if abs(r["y_s"]) < 0.02 * abs(r["y_n"]) else "突然掉下來") if inst == "PPMS" else "變成抗磁"))
    return None


def find_peaks(w, y, min_snr=8.0):
    """光譜裡明顯的峰 → [(位置, 高度)]。扣掉慢慢變的背景（每 160 cm⁻¹ 取低點），高於雜訊 min_snr 倍才算；不算 Si 基板的峰。"""
    from scipy.signal import find_peaks as fp
    from scipy.ndimage import uniform_filter1d
    w, y = np.asarray(w, float), np.asarray(y, float)
    ok = np.isfinite(w) & np.isfinite(y)
    w, y = w[ok], y[ok]
    if w.size < 30:
        return []
    step = float(np.median(np.abs(np.diff(w)))) or 1.0
    k = max(1, int(round(3.0 / step)))
    ys = uniform_filter1d(y, k) if k > 1 else y
    noise = float(np.median(np.abs(np.diff(ys, 2)))) / 0.6745 / np.sqrt(6) + 1e-12
    n = max(3, int(round(160.0 / step)))
    knots = np.arange(0, w.size, n)
    base = np.interp(np.arange(w.size), knots + n // 2, [np.percentile(ys[a:a + n], 15) for a in knots])
    z = ys - base
    top = float(z.max())
    idx, pr = fp(z, prominence=max(min_snr * noise, 0.04 * top), width=max(1.0, 2.0 / step))
    return [(float(w[a]), float(h)) for a, h in zip(idx, pr["prominences"]) if not (515 < w[a] < 526 or 930 < w[a] < 990 or 295 < w[a] < 310)]


def guess_material(w, y):
    """看到的峰最像哪個材料 → (材料, 看到的峰名)；分不出來 → (None, [])。
    比「看到的峰有多少（照高度加權）是這個材料解釋得了的」，而且主峰一定要看到；兩個材料差不多時不猜。"""
    from ..raman import materials as M
    got = find_peaks(w, y)
    total = sum(h for _p, h in got)
    if not got or total <= 0:
        return None, []
    rank = []
    for name, m in M.all_materials().items():
        if name.startswith("Si"):
            continue
        seen, expl, off = [], 0.0, 0.0
        for pos, h in got:
            q = min(m["peaks"], key=lambda q: abs(q["pos"] - pos))
            tol = min(q["hw"], 15.0 if q["pos"] < 1000 else 40.0)
            if abs(q["pos"] - pos) <= tol:
                expl += h
                off += h * abs(q["pos"] - pos) / tol
                if q["name"] not in seen:
                    seen.append(q["name"])
        if m["main"] in seen:
            rank.append((expl / total - 0.3 * off / total, name, seen))
    rank.sort(reverse=True)
    if not rank or rank[0][0] < 0.55 or (len(rank) > 1 and rank[0][0] - rank[1][0] < 0.08):
        return None, []
    return rank[0][1], rank[0][2]


def _raman(ds):
    head = ds.header or {}
    if head.get("series"):
        s = head["series"]
        return dict(analysis="線掃描 / 序列（色圖）", params={}, why=f"一個檔裡有 {len(s['x'])} 條光譜（{s['kind']}）")
    c = ds.df.columns
    w, y = np.asarray(ds.df[c[0]], float), np.asarray(ds.df[c[1]], float)
    mat, seen = guess_material(w, y)
    if head.get("map"):
        mp = head["map"]
        ny, nx = mp["cube"].shape[:2]
        return dict(analysis="Raman mapping（分布圖）", params={"material": mat} if mat else {},
                    why=f"{nx} × {ny} 點的 mapping" + (f"，看得到 {mat} 的峰" if mat else ""))
    if mat is None:
        return None
    if mat.startswith("石墨烯"):
        if "2D" in seen:
            return dict(analysis="石墨烯 G / 2D 峰", params={}, why="看得到石墨烯的 G 和 2D 峰")
        return None
    return dict(analysis="材料峰分析（選材料）", params={"material": mat}, why=f"看得到 {mat} 的峰（{'、'.join(seen[:3])}）")


def for_dataset(ds, inst):
    try:
        if inst == "Raman":
            return _raman(ds)
        if inst in ("PPMS", "SQUID"):
            return _qd(ds, inst)
    except Exception:                                          # 建議而已：看不懂就不建議，不能影響畫圖
        return None
    return None
