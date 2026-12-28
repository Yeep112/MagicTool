"""PPMS / SQUID 共用：取欄位、分段、單位、Tc 計算與畫圖小工具。"""
from __future__ import annotations

import numpy as np

from .columns import resolve
from .segments import SEGMENT_CHOICES, Segment, pick, split_sweeps
from .transition import METHOD_NAMES, pick_tc, tc_error, transition
from .units import FIELD_OE, MOMENT, RESISTANCE, auto_unit, in_range

SEG_CHOICES = SEGMENT_CHOICES + ["第1段", "第2段", "第3段", "第4段"]
LINESTYLES = {-1: "-", 1: "--", 0: ":"}


def unit_table(colname):
    """依欄位名稱的單位決定可以換算的單位表。回傳 (表, 原始單位) 或 (None, '')。"""
    c = str(colname).lower()
    if "(ohm" in c or "(ω" in c or "resistance" in c:
        return RESISTANCE, "Ω"
    if "(emu)" in c:
        return MOMENT, "emu"
    if "(oe)" in c:
        return FIELD_OE, "Oe"
    return None, ""


def base_label(colname):
    """「Bridge 1 Resistance (Ohms)」→「Bridge 1 Resistance」"""
    s = str(colname)
    return s[:s.rfind("(")].strip() if "(" in s else s


def scaled(values, colname, wanted="auto"):
    """回傳 (換算後的值, 軸標籤, 換算係數)；顯示值 = 原始值 / 係數。"""
    table, _ = unit_table(colname)
    if table is None or wanted in ("原始單位", "raw"):
        return np.asarray(values, float), str(colname), 1.0
    unit, f = auto_unit(values, table, "auto" if wanted in ("auto", "自動", None, "") else wanted)
    return np.asarray(values, float) / f, f"{base_label(colname)} ({unit})", f


def get_xy(ds, xname, yname, warn=None):
    xc = resolve(ds.df, xname, warn=warn)
    yc = resolve(ds.df, yname, warn=warn)
    x = ds.df[xc].to_numpy(dtype=float, na_value=np.nan)
    y = ds.df[yc].to_numpy(dtype=float, na_value=np.nan)
    return xc, yc, x, y


def segment_name(ds, seg, kind="T"):
    """段落名稱；Comment 欄寫了 ZFC / FC 時一併顯示。"""
    base = seg.label(kind, "K" if kind == "T" else "Oe")
    if "Comment" in ds.df.columns and seg.number:
        txt = " ".join(str(v) for v in ds.df["Comment"].iloc[seg.start:seg.stop] if str(v).strip())
        up = txt.upper()
        tag = "ZFC" if "ZFC" in up else ("FCW" if "FCW" in up else ("FC" if "FC" in up else ""))
        if tag:
            base += f"（{tag}）"
    return base


def segments(ds, x, choice, kind="T"):
    segs = pick(split_sweeps(x), choice)
    return [(s, segment_name(ds, s, kind) if s.number else "全部") for s in segs]


def auto_window(T, y):
    """溫度範圍空白時自動選：先找整段裡 |dy/dT| 最大的溫度 T*，再取 [最低溫, 2 × T*]。

    這樣正常態的參考值取在轉變上方附近，而不是 300 K（金屬的電阻會隨溫度上升，會把 Tc 算歪）。"""
    from .units import derivative
    ok = np.isfinite(T) & np.isfinite(y)
    if ok.sum() < 8:
        return (None, None)
    Tg, d = derivative(T[ok], y[ok], smooth_window=5)
    if Tg.size < 5 or not np.isfinite(d).any():
        return (None, None)
    t_star = float(Tg[int(np.nanargmax(np.abs(d)))])
    lo = float(np.nanmin(T[ok]))
    hi = max(2 * t_star, t_star + 5 * (Tg[1] - Tg[0]))
    return (lo, min(hi, float(np.nanmax(T[ok]))))


def tc_compute(items, p, progress, ycol_key="y"):
    """每個檔案、每一段算 Tc。回傳 [{item, seg, name, res, tc, xcol, ycol, warn}]。"""
    out = []
    n = len(items)
    fac, geo_warn = 1.0, ""
    if p.get("geom"):
        from .transport import geo_factor
        try:
            fac, _ = geo_factor(p["geom"], p.get("w_um"), p.get("l_um"), p.get("t_nm"))
        except ValueError as e:
            geo_warn = f"{e}：先畫電阻 R"
    from .suggest import steady_T
    for k, it in enumerate(items):
        warns = [geo_warn] if geo_warn else []
        xc, yc, x, y = get_xy(it.data, p["x"], p[ycol_key], warn=warns.append)
        fixed, t0, dt = steady_T(x)
        if fixed:                                    # v0.104：固定溫度掃磁場的檔。以前會從控溫的抖動算出假的「Tc = 2 K」
            res = transition(x[:0], y[:0])
            res.update(steady=True, window=(None, None), auto_window=True, rrr=np.nan, reason=(
                f"溫度一直在 {t0:.4g} K（只差 {dt * 1000:.2g} mK）：這是固定溫度掃磁場的資料，沒有 Tc 可以算。"
                f"左邊改選「{'R–H：磁阻與 Hall' if yc and 'moment' not in str(yc).lower() else 'M–H 迴線'}」"))
            seg = Segment(0, len(x), 0, float(np.nanmin(x)), float(np.nanmax(x)), 0)
            out.append(dict(item=it, seg=seg, name="全部", res=res, tc=np.nan, tc_err=np.nan, xcol=xc, ycol=yc, warn=warns, x=x, y=y))
            progress(k + 1, n, it.label)
            continue
        y = y * fac
        if p.get("norm"):
            from .magnet import normalize
            y, _ = normalize(it.data, y, p, warns.append)
        for seg, name in segments(it.data, x, p["segments"], "T"):
            xs, ys = x[seg.slice], y[seg.slice]
            rng = p["T_range"]
            auto = rng is None or tuple(rng) == (None, None)
            if auto:
                rng = auto_window(xs, ys)
            m = in_range(xs, rng) & np.isfinite(ys)
            res = transition(xs[m], ys[m], normal_range=p.get("normal_range") or (None, None),
                             sc_range=p.get("sc_range") or (None, None), smooth_window=p.get("smooth", 0))
            res["window"] = rng
            res["auto_window"] = auto
            res["rrr"] = _rrr(xs, ys, res.get("y_n"))
            out.append(dict(item=it, seg=seg, name=name, res=res, tc=pick_tc(res, p["method"]), tc_err=tc_error(res, p["method"]),
                            xcol=xc, ycol=yc, warn=warns, x=xs, y=ys))
        progress(k + 1, n, it.label)
    return out


def _rrr(T, y, y_n):
    from .transition import rrr
    return rrr(T, y, y_n)


RESID_WARN = 0.1             # 低溫端電阻還有正常態的這麼多倍以上：提醒「沒有降到 0」


def residual(r):
    """v0.123：R–T 有掉下來、但低溫端沒有到 0 → (殘餘比例, 提醒)；沒問題 → (比例, "")。
    以前接觸在 120 K 跳一下（20 → 8 Ω）會直接寫「Tc = 120.2 K」，什麼都沒說。兩點量測本來就有殘餘電阻，所以只提醒、不擋。"""
    res = r["res"]
    yn, ys = res.get("y_n", np.nan), res.get("y_s", np.nan)
    if not res.get("ok") or not np.isfinite(yn) or yn == 0:
        return np.nan, ""
    q = ys / yn
    if not (np.isfinite(q) and yn > 0 and q > RESID_WARN):
        return q, ""
    T, w = res["T"], (res["T10"], res["T90"])
    few = np.all(np.isfinite(w)) and int(np.sum((T > min(w)) & (T < max(w)))) <= 1
    return q, (f"低溫端的電阻還有正常態的 {q * 100:.0f}%，沒有降到 0。" + (
        "而且在相鄰兩個量測點之間就跳掉，比較像接觸突然變化，不像超導" if few else
        "可能是兩點量測的接觸電阻、只有一部分超導，或根本不是超導"))


def resid_warnings(rows):
    """每一段沒有降到 0 的提醒（檔案｜段落：…）。"""
    return [f"{r['item'].label}｜{seg_short(r['name'])}：{w}" for r in rows for w in [residual(r)[1]] if w]


def tc_table(rows, method_name, value_label="y_n"):
    import pandas as pd
    recs = []
    for r in rows:
        res = r["res"]
        recs.append({
            "檔案": r["item"].label, "段落": r["name"],
            f"Tc（{method_name}）(K)": r["tc"],
            "T 90% (K)": res["T90"], "T 50% (K)": res["T50"], "T 10% (K)": res["T10"],
            "寬度 T90−T10 (K)": res["width"], "最大斜率處 (K)": res["T_deriv"],
            f"正常態 {value_label}": res["y_n"], f"低溫端 {value_label}": res["y_s"],
            "說明": res["reason"], "Tc 誤差 (K)": r.get("tc_err", np.nan),      # 新的欄位放後面：以前的程式照位置讀的不會錯
        })
        if value_label == "R":                    # v0.78：電阻才有 RRR（沒量到 290–310 K 就空著）
            q, w = residual(r)
            recs[-1]["說明"] = res["reason"] or w
            recs[-1]["低溫端 / 正常態"] = q
            recs[-1]["RRR（R 室溫 / R 正常態）"] = res.get("rrr", np.nan)
    return pd.DataFrame(recs)


def fmt(v, nd=4):
    return "—" if v is None or not np.isfinite(v) else f"{v:.{nd}g}"


def pair(v, err, nd=4):
    """數值和誤差寫到同一位小數 → (「199.62」, 「± 0.95」)；很大、很小的數兩個用同一個次方。誤差兩位有效數字、數值最多 5 位。
    沒有誤差 → (nice(v, nd), "")。v0.124"""
    try:
        v, err = float(v), float(err)
    except (TypeError, ValueError):
        return nice(v, nd), ""
    if not np.isfinite(v) or not np.isfinite(err) or err <= 0 or v == 0:
        return nice(v, nd), ""
    e = int(np.floor(np.log10(max(abs(v), err))))
    p = 0 if -3 <= e < 6 else e
    a, b = v / 10.0 ** p, err / 10.0 ** p
    dec = int(np.clip(1 - int(np.floor(np.log10(b))), 0, 4 - (e - p) if e - p < 4 else 0))
    b = max(b, 10.0 ** -dec)
    tail = f"×10{str(p).translate(_SUP)}" if p else ""
    return f"{a:.{dec}f}{tail}", f"± {b:.{dec}f}{tail}"


def with_err(v, err, unit="", nd=4):
    """「199.62 ± 0.95 Oe」、「(9.956 ± 0.056)×10⁻⁶ emu」。"""
    a, b = pair(v, err, nd)
    if b and "×" in a:
        m, tail = a.split("×")
        a, b = f"({m}", f"{b.split('×')[0]})×{tail}"
    return f"{a} {b}".rstrip() + (f" {unit}" if unit else "")


_SUP = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def nice(v, nd=3):
    """給人看的數字：2000（不是 2e+03）、5.0×10¹²、0.0123。"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    if not np.isfinite(v):
        return "—"
    if v == 0:
        return "0"
    e = int(np.floor(np.log10(abs(v))))
    if -3 <= e < 6:
        r = float(f"{v:.{nd}g}")
        return f"{r:.{max(0, nd - 1 - e)}f}".rstrip("0").rstrip(".") if e < nd - 1 else f"{r:.0f}"
    m = v / 10 ** e
    return f"{m:.{max(nd - 1, 0)}f}×10{str(e).translate(_SUP)}"


MANY_BARS = 8                 # Tc 長條圖超過這麼多條：橫軸只寫編號（完整名稱在文字結果），圖才不會被擠扁


def tc_text(rows, method_name, rrr=False, zero=False):
    """zero=True：電阻（該降到 0）→ 沒有降到 0 時加一行提醒。"""
    lines = [f"Tc 定義：{method_name}（90% / 50% / 10% 為正規化數值 (y − y_低溫) / (y_正常 − y_低溫)）", ""]
    numbered = len(rows) > MANY_BARS
    for i, r in enumerate(rows):
        res = r["res"]
        lines.append((f"{i + 1}. " if numbered else "") + f"{r['item'].label}｜{r['name']}")
        if not res["ok"]:
            lines.append(f"  ✗ {res['reason']}")
            continue
        lines.append(f"  Tc = {with_err(r['tc'], r.get('tc_err', np.nan), 'K')}　（90%: {fmt(res['T90'])}　50%: {fmt(res['T50'])}　"
                     f"10%: {fmt(res['T10'])}　寬度: {fmt(res['width'], 3)} K　最大斜率: {fmt(res['T_deriv'])} K）")
        if zero and residual(r)[1]:
            lines.append(f"  ⚠ {residual(r)[1]}")
        if rrr and np.isfinite(res.get("rrr", np.nan)):
            lines.append(f"  RRR = {fmt(res['rrr'], 3)}　（R 室溫 290–310 K / R 正常態）")
        if res.get("auto_window"):
            lo, hi = res["window"]
            lines.append(f"  （溫度範圍自動選 {fmt(lo)}–{fmt(hi)} K；不對的話在參數面板指定）")
    if any(np.isfinite(r.get("tc_err", np.nan)) for r in rows):
        lines += ["", "± 只有雜訊和溫度間距的影響，不含溫度計校正；降溫、升溫的 Tc 差很多時以那個差為準"]
    return "\n".join(lines)


def common_tc_params(y_default, T_range=""):
    from .registry import P
    return [
        P("x", "溫度欄位", "Temperature (K)", kind="column"),
        P("y", "數值欄位", y_default, kind="column"),
        P("T_range", "溫度範圍 (K)", T_range, kind="range",
          tip="只用這個範圍算 Tc（要包含轉變上下兩端的平台），例如「2, 12」；空白 = 自動（最低溫到 2 × 轉變溫度）"),
        P("segments", "掃描段落", SEGMENT_CHOICES[0], choices=SEG_CHOICES,
          tip="降溫 / 升溫（ZFC / FC）分開分析，避免兩段混在一起"),
        P("method", "Tc 定義", METHOD_NAMES[0], choices=METHOD_NAMES),
        P("normal_range", "正常態溫度區間", "", kind="range", tip="空白 = 自動取範圍內最高溫那一端"),
        P("sc_range", "低溫端溫度區間", "", kind="range", tip="空白 = 自動取範圍內最低溫那一端"),
        P("smooth", "微分平滑點數", 0, tip="0 = 不平滑；資料雜訊大時可設 7–21"),
        P("y_unit", "Y 單位", "自動", choices=["自動", "原始單位"]),
    ]


def draw_tc(fig, rows, p, ylabel_hint=""):
    """左：完整曲線（各段）；右：Tc 附近放大 + 標記 + 微分。回傳警告清單。"""
    if rows and all(r["res"].get("steady") for r in rows):     # 都是固定溫度的檔：不畫，原因用大字寫在圖上（Page._blank_reason）
        return []
    ax_full = fig.add_subplot(1, 2, 1)
    ax = fig.add_subplot(1, 2, 2)
    ax_d = ax.twinx()
    warns = []
    ylabel, fac = ylabel_hint, 1.0
    if rows:
        _, ylabel, fac = scaled(np.concatenate([r["y"] for r in rows]), rows[0]["ycol"], p.get("y_unit", "自動"))
        ylabel = geo_label(ylabel, p, fac)
        if "Ω·cm" in ylabel:
            fac = 1.0
        if p.get("norm") and not str(p["norm"]).startswith("原始"):
            from .magnet import NORMS, norm_label
            unit = {NORMS[1]: "emu/g", NORMS[2]: "emu/cm³", NORMS[3]: "emu/g/Oe", NORMS[4]: "emu/cm³/Oe"}.get(p["norm"])
            if unit:
                ylabel, fac = norm_label(unit), 1.0
    f = 1.0 / fac
    multi_file = len({id(r["item"]) for r in rows}) > 1
    for i, r in enumerate(rows):
        it, seg, res = r["item"], r["seg"], r["res"]
        color = it.color if multi_file else f"C{i % 10}"
        ls = LINESTYLES.get(seg.direction, "-") if multi_file else "-"
        label = f"{it.label}｜{r['name']}" if multi_file else r["name"]
        short = f"{_short(it.label, 14)}｜{seg_short(r['name'])}" if multi_file else seg_short(r["name"])
        yv = r["y"] * f
        ax_full.plot(r["x"], yv, ls, color=color, lw=1.2, label=label)
        if res["T"].size:
            # 右邊放大圖比較窄：圖例用短的名稱（完整名稱在文字結果、左邊的圖）
            ax.plot(res["T"], res["y"] * f, ".-", color=color, ms=3, lw=1, label=short)
            if res["dydT"].size:
                ax_d.plot(res["Tg"], res["dydT"] * f, color=color, lw=0.8, alpha=0.35)
        if res["ok"]:
            for key, mk in (("T90", "^"), ("T50", "o"), ("T10", "v")):
                tv = res[key]
                if np.isfinite(tv):
                    ax.plot([tv], [np.interp(tv, res["T"], res["y"]) * f], mk, color=color, mec="black",
                            ms=7, zorder=5, gid="nohover")
            if np.isfinite(r["tc"]):
                ax.axvline(r["tc"], color=color, ls=":", lw=1)
                ax_full.axvline(r["tc"], color=color, ls=":", lw=0.8)
        else:
            warns.append(f"{label}：{res['reason']}")
        warns += r["warn"]
    lo, hi = p["T_range"]
    if (lo is None and hi is None) and rows:
        lo = min((r["res"]["window"][0] for r in rows if r["res"]["window"][0] is not None), default=None)
        hi = max((r["res"]["window"][1] for r in rows if r["res"]["window"][1] is not None), default=None)
    if lo is not None or hi is not None:
        ax_full.axvspan(lo if lo is not None else ax_full.get_xlim()[0],
                        hi if hi is not None else ax_full.get_xlim()[1], color="#facc15", alpha=0.12, lw=0)
    ax_full.set_xlabel("Temperature (K)")
    ax_full.set_ylabel(ylabel)
    ax_full.set_title("完整曲線（黃色 = 分析範圍）")
    ax.set_xlabel("Temperature (K)")
    ax.set_ylabel(ylabel)
    ax_d.set_ylabel("d/dT（淡色）", color="#9ca3af")
    ax_d.tick_params(axis="y", colors="#9ca3af")
    ax_d.grid(False)
    ax.set_title("Tc 附近（▲90% ●50% ▼10%）")
    if len(rows) <= MANY_BARS:                     # 段數太多：圖例會比圖還大（名稱在文字結果）
        ax.legend(fontsize=8, loc="best")
    ax.set_zorder(ax_d.get_zorder() + 1)
    ax.patch.set_visible(False)
    return list(dict.fromkeys(warns))


def geo_label(ylabel, p, fac=1.0):
    """換算成片電阻 / 電阻率時的軸標籤。"""
    g = p.get("geom") or ""
    if g.startswith("片電阻"):
        unit = ylabel[ylabel.rfind("(") + 1: ylabel.rfind(")")] if "(" in ylabel else "Ω"
        return f"R□ ({unit}/□)"
    if g.startswith("電阻率"):
        return "ρ (Ω·cm)"
    return ylabel


def tc_card(rows, method_name, rrr=False):
    """結果卡片：每一段的 Tc（最多 4 個）。rrr=True：有算出 RRR 就多一格（第一個有值的；v0.87）。"""
    out = []
    multi = len({id(r["item"]) for r in rows}) > 1
    for r in rows:
        if len(out) >= 4:
            break
        if r["res"]["ok"] and np.isfinite(r["tc"]):
            who = f"{_short(r['item'].label, 12)}｜{seg_short(r['name'])}" if multi else seg_short(r["name"])
            v, e = pair(r["tc"], r.get("tc_err", np.nan))
            sub = "⚠ 電阻沒有到 0" if rrr and residual(r)[1] else f"{method_name.split('（')[0]} {e}".rstrip()
            out.append((f"Tc {who}", f"{v} K" if e else f"{r['tc']:.4g} K", sub))
    if rrr and len(out) < 4:
        for r in rows:
            v = r["res"].get("rrr", np.nan) if r["res"].get("ok") else np.nan
            if np.isfinite(v):
                out.append(("RRR", f"{v:.3g}", "R 室溫 / R 正常態"))
                break
    return out


def best_card(rows):
    """好幾個樣品比較：Tc 最高、最低的是哪一個（同一個樣品有好幾段就取平均）。不到兩個樣品有 Tc → []。"""
    by = {}
    for r in rows:
        if r["res"]["ok"] and np.isfinite(r["tc"]):
            by.setdefault(id(r["item"]), (r["item"].label, []))[1].append(r["tc"])
    got = sorted(((float(np.mean(v)), lab) for lab, v in by.values()), reverse=True)
    if len(got) < 2:
        return []
    return [("最高 Tc", f"{got[0][0]:.4g} K", _short(got[0][1], 18)), ("最低 Tc", f"{got[-1][0]:.4g} K", _short(got[-1][1], 18))]


NORMALIZE = ["除以正常態數值", "除以低溫端數值的絕對值", "不正規化"]


def seg_short(name):
    """段落名稱縮短給圖例用：「第1段 降溫 300→1.994 K」→「第1段↓」；看不懂的格式原樣（太長就中間省略）。"""
    t = str(name).strip()
    first = t.split()[0] if t.split() else t
    if first.startswith("第") and first.endswith("段"):
        return first + ("↓" if "降溫" in t else "↑" if "升溫" in t else "")
    return _short(t, 18)


def _short(label, n=16):
    """長條圖橫軸的名稱：每一行最多 n 個字（太長的中間用「…」）。"""
    out = []
    for line in str(label).split("\n"):
        out.append(line if len(line) <= n else line[:n // 2] + "…" + line[-(n - n // 2 - 1):])
    return "\n".join(out)


def draw_compare(fig, rows, p, value_name="R"):
    """批次比較：左邊正規化疊圖，右邊每個樣品、每一段的 Tc 長條圖。回傳警告清單。"""
    ax = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    warns, labels, tcs, colors = [], [], [], []
    norm = p.get("normalize", NORMALIZE[0])
    for r in rows:
        res, it = r["res"], r["item"]
        m = in_range(r["x"], p["T_range"])
        y = r["y"][m]
        if norm == NORMALIZE[0] and np.isfinite(res["y_n"]) and res["y_n"] != 0:
            y = y / res["y_n"]
        elif norm == NORMALIZE[1] and np.isfinite(res["y_s"]) and res["y_s"] != 0:
            y = y / abs(res["y_s"])
        ls = LINESTYLES.get(r["seg"].direction, "-")
        ax.plot(r["x"][m], y, ls, color=it.color, lw=1.2, label=_short(f"{it.label}｜{r['name']}", 30))   # 圖例比圖寬會蓋到標籤
        labels.append(f"{it.label}\n{r['name']}")
        tcs.append(r["tc"])
        colors.append(it.color)
        if not res["ok"]:
            warns.append(f"{it.label}｜{r['name']}：{res['reason']}")
        warns += r["warn"]
    ax.set_xlabel("Temperature (K)")
    ax.set_ylabel({NORMALIZE[0]: f"{value_name} / {value_name}(正常態)",
                   NORMALIZE[1]: f"{value_name} / |{value_name}(低溫)|"}.get(norm, rows[0]["ycol"] if rows else value_name))
    ax.set_title("實線 = 降溫，虛線 = 升溫")
    if len(rows) <= 12:
        ax.legend(fontsize=7)
    xs = np.arange(len(tcs))
    ax2.bar(xs, [t if np.isfinite(t) else 0 for t in tcs], color=colors, alpha=0.85)
    many = len(tcs) > MANY_BARS
    for i, t in enumerate(tcs):
        if np.isfinite(t) and not many:
            ax2.text(i, t, fmt(t), ha="center", va="bottom", fontsize=8)
    ax2.set_xticks(xs)
    if many:                                       # 很多條：只寫編號（名稱在文字結果），斜的長名稱會把圖擠扁
        ax2.set_xticklabels([str(i + 1) for i in xs], fontsize=7)
    else:
        ax2.set_xticklabels([_short(lb) for lb in labels], fontsize=7, rotation=30, ha="right")
    ax2.set_ylabel("Tc (K)")                       # 定義寫在標題：直的標籤太長會比圖還高
    ax2.set_title(f"Tc\u00a0比較（{p['method']}）" + ("\n編號 → 文字結果" if many else ""))   # 不在「Tc」後面斷行
    finite = [t for t in tcs if np.isfinite(t)]
    if finite:
        ax2.set_ylim(min(finite) * 0.9, max(finite) * 1.12)
    return list(dict.fromkeys(warns))


def legend(ax, **kw):
    """有標籤的線才畫圖例（沒有時 matplotlib 會印警告、畫一個空框）。"""
    h, labels = ax.get_legend_handles_labels()
    if h:
        ax.legend(**kw)


LEGEND_CHARS = 30


def tidy_legends(fig):
    """圖例的名字太長（真實的檔名常常 50 個字以上）→ 中間用「…」；座標軸裡面的圖例不參加排版。
    以前長檔名的圖例會把座標軸擠成一條細縫（v0.105.0，拿公開的真實檔案畫才看到）。"""
    for ax in fig.axes:
        leg = ax.get_legend()
        if leg is None:
            continue
        if getattr(leg, "_bbox_to_anchor", None) is None:          # 放在座標軸外面的照舊要留位置
            leg.set_in_layout(False)
        ts = leg.get_texts()
        if len(ts) == 1 and len(ts[0].get_text()) > LEGEND_CHARS:   # 只有一條、名字又長：圖上面已經寫了檔名，不用再蓋住資料
            leg.remove()
            continue
        for t in ts:
            s = t.get_text()
            if len(s) > LEGEND_CHARS and "\n" not in s and "$" not in s:
                t._mt_full = s
                k = LEGEND_CHARS // 2
                t.set_text(s[:k].rstrip() + "…" + s[-(LEGEND_CHARS - k - 1):].lstrip())


def legend_on_top(ax, n, ncols, fontsize=7, **kw):
    """n 條曲線的圖例放在座標軸裡面的最上面，並把 y 範圍往上加到剛好放得下：不會蓋到資料。
    圖的大小、圖例的字之後會變（視窗、樣式），fit_legend_room 用實際的大小再算一次。"""
    if n < 1:
        return
    lo, hi = ax.get_ylim()
    legend(ax, fontsize=fontsize, ncols=ncols, loc="upper center", columnspacing=0.9, handlelength=1.1, handletextpad=0.35, **kw)
    ax._mt_room = (-(-n // max(1, ncols)), lo, hi)
    fit_legend_room(ax.figure)


def fit_legend_room(fig):
    """圖例放在最上面的那幾張圖：照現在的圖高、圖例的字算要留多少（畫好、改樣式、改大小後呼叫）。"""
    for ax in fig.axes:
        room, leg = getattr(ax, "_mt_room", None), ax.get_legend()
        if room is None or leg is None or not leg.get_texts():
            continue
        rows, lo, hi = room
        now, last = ax.get_ylim(), getattr(ax, "_mt_room_lim", None)
        if last is not None and max(abs(now[0] - last[0]), abs(now[1] - last[1])) > 1e-9 * max(1.0, abs(hi - lo)):
            continue                                                   # 使用者自己放大、拖過：不要動
        size = leg.get_texts()[0].get_fontsize()
        h = max(0.7, fig.get_figheight() - 1.15)                       # 扣掉標題、軸標籤
        frac = min(0.6, (rows * size * 1.6 + 12) / 72 / h)
        ax.set_ylim(lo, lo + (hi - lo) / (1 - frac))
        ax._mt_room_lim = ax.get_ylim()
