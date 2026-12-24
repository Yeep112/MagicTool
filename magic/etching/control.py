"""Etching：管制圖（製程穩定度）與反推蝕刻時間。

管制圖：個別值管制圖（I chart）。中心線 = 基準紀錄的平均；σ = 移動全距平均 / 1.128（一筆一筆量的標準做法）；
管制界線 ±3σ。Western Electric 規則：
  1. 一點超出 ±3σ
  2. 連續 3 點有 2 點在同一側的 2σ 外
  3. 連續 5 點有 4 點在同一側的 1σ 外
  4. 連續 8 點在中心線同一側
反推時間：同一配方的紀錄 → 蝕刻率（加權平均，或深度對時間擬合的斜率與延遲）→ 目標深度要蝕刻多久（含不確定度）。
"""
import numpy as np
import pandas as pd

from ..core import qd
from ..core.registry import P, Result, analysis
from ._common import PALETTE, R_MAT, R_SIO2, SIG, recipe_groups, recipe_tag, recipe_title

YC = {"材料蝕刻率": R_MAT, "SiO2 蝕刻率": R_SIO2}
RULES = {1: "超出 ±3σ", 2: "3 點有 2 點在 2σ 外（同一側）", 3: "5 點有 4 點在 1σ 外（同一側）", 4: "連續 8 點在同一側"}


def control_limits(y, n_base=0):
    """回傳 (中心線, σ)。σ = 移動全距平均 / 1.128。n_base > 0：只用前 n_base 筆當基準。"""
    y = np.asarray(y, float)
    y = y[np.isfinite(y)]
    base = y[:n_base] if 0 < n_base <= y.size else y
    if base.size < 2:
        return np.nan, np.nan
    mr = np.abs(np.diff(base))
    return float(base.mean()), float(mr.mean() / 1.128) if mr.size else np.nan


def we_rules(y, center, sigma):
    """每一點違反哪些規則：回傳 [set(規則編號)]。"""
    y = np.asarray(y, float)
    out = [set() for _ in y]
    if not (np.isfinite(center) and np.isfinite(sigma) and sigma > 0):
        return out
    z = (y - center) / sigma
    n = z.size
    for i in range(n):
        if abs(z[i]) > 3:
            out[i].add(1)
        for side in (1, -1):
            if i >= 2:
                w = z[i - 2:i + 1] * side
                if np.sum(w > 2) >= 2 and w[-1] > 2:
                    out[i].add(2)
            if i >= 4:
                w = z[i - 4:i + 1] * side
                if np.sum(w > 1) >= 4 and w[-1] > 1:
                    out[i].add(3)
            if i >= 7:
                w = z[i - 7:i + 1] * side
                if np.all(w > 0):
                    out[i].add(4)
    return out


def recipe_width_groups(df, min_n=1):
    """同一個配方、同一個線寬的紀錄放一組（窄線蝕刻得比較慢，混在一起散布會變大）。"""
    out = []
    for lab, m in recipe_groups(df, exclude=("Line width (nm)",)):
        sub = df[m]
        widths = sub["Line width (nm)"].to_numpy(float) if "Line width (nm)" in sub else np.full(len(sub), np.nan)
        uw = [w for w in dict.fromkeys(np.round(widths, 1)) if np.isfinite(w)]
        if len(uw) <= 1:
            if m.sum() >= min_n:
                out.append((lab + (f"｜{uw[0]:g} nm" if uw else ""), m))
            continue
        for w in uw:
            mm = m.copy()
            mm[m] = np.isclose(np.round(widths, 1), w)
            if mm.sum() >= min_n:
                out.append((f"{lab}｜{w:g} nm", mm))
    return out


def _order(df):
    if "DateTime_parsed" in df and df["DateTime_parsed"].notna().any():
        return np.argsort(pd.to_datetime(df["DateTime_parsed"]).to_numpy(), kind="stable")
    return np.argsort(df["#"].to_numpy(float), kind="stable")


@analysis("Etching", "管制圖（製程穩定度）", group="參數萃取", icon="±3σ", order=30,
          params=[
              P("y", "看哪個蝕刻率", "材料蝕刻率", choices=list(YC)),
              P("n_base", "基準筆數（0 = 全部）", 0,
                tip="用最早的幾筆（腔體狀況正常時）算中心線和管制界線；之後的紀錄跟它比"),
              P("min_n", "每個配方至少幾筆", 5, adv=True),
          ],
          help="同一個配方的蝕刻率依時間排好，畫中心線和 ±1σ、±2σ、±3σ。超出 3σ、或連續好幾筆偏同一邊"
               "（Western Electric 規則）會標紅色並列出來：可能是腔體狀況變了（清腔、換氣瓶、陶瓷片髒了），"
               "或量測出問題。蝕穿的紀錄只是下限，不算。")
def etch_control(fig, items, p, data=None):
    if not items or items[0].data.df.empty:
        return Result(text="沒有紀錄")
    df = items[0].data.df
    col = YC[p["y"]]
    through = df["Etched through"].to_numpy(bool) if "Etched through" in df else np.zeros(len(df), bool)
    use = df[~through & np.isfinite(df[col].to_numpy(float))]
    groups = recipe_width_groups(use, p["min_n"])
    if not groups:
        return Result(text=f"每個配方（同一線寬）都不到 {p['min_n']} 筆紀錄：管制圖至少要 {p['min_n']} 筆（同一配方、同一線寬、沒蝕穿）")
    n = len(groups)
    lines, card, recs, warns = [], [], [], []
    total_bad = 0
    for gi, (lab, mask) in enumerate(groups[:4]):
        sub = use[mask]
        o = _order(sub)
        sub = sub.iloc[o]
        y = sub[col].to_numpy(float)
        c, s = control_limits(y, int(p["n_base"]))
        flags = we_rules(y, c, s)
        ax = fig.add_subplot(min(n, 4), 1, gi + 1)
        x = np.arange(1, y.size + 1)
        ax.plot(x, y, "o-", color=PALETTE[gi % len(PALETTE)], ms=5, lw=1)
        bad = [i for i, f in enumerate(flags) if f]
        if bad:
            ax.plot(x[bad], y[bad], "o", ms=9, mfc="none", mec="#dc2626", mew=2, gid="nohover")
        for k, ls, colr in ((0, "-", "#374151"), (1, ":", "#9ca3af"), (2, "--", "#9ca3af"), (3, "-", "#dc2626")):
            for sgn in ((1,) if k == 0 else (1, -1)):
                if np.isfinite(c) and np.isfinite(s):
                    ax.axhline(c + sgn * k * s, color=colr, ls=ls, lw=1 if k in (0, 3) else 0.7, gid="nohover")
        for xi, num in zip(x, sub["#"]):
            ax.annotate(str(num), (xi, y[xi - 1]), xytext=(0, 5), textcoords="offset points", fontsize=6,
                        ha="center", color="#6b7280")
        tag = recipe_tag(gi, n)
        ax.set_ylabel(f"{tag + ' ' if tag else ''}nm/s", fontsize=8)
        if gi == min(n, 4) - 1:
            ax.set_xlabel("依時間排序（點旁邊是紀錄編號）")
        recipe_title(ax, [lab] if n == 1 else [f"{tag} = {lab}"], fontsize=7)
        lines.append(f"{(tag + ' = ') if tag else ''}{lab}：{y.size} 筆，中心 {c:.4g} nm/s、σ {s:.3g}（±3σ：{c - 3 * s:.4g}–{c + 3 * s:.4g}）")
        for i in bad:
            lines.append(f"  ⚠ #{sub['#'].iloc[i]}（{y[i]:.4g} nm/s）：" + "、".join(RULES[r] for r in sorted(flags[i])))
        total_bad += len(bad)
        last = "正常" if not flags[-1] else "要注意"
        card.append((f"{tag or '配方'} 最近一筆", last, f"{len(bad)} 點超出規則"))
        recs += [{"配方": lab, "#": num, "R (nm/s)": v, "中心": c, "σ": s,
                  "違反規則": "、".join(RULES[r] for r in sorted(f))} for num, v, f in zip(sub["#"], y, flags)]
    if len(groups) > 4:
        warns.append(f"配方有 {len(groups)} 個，只畫前 4 個（篩選紀錄可以只看某一個配方）")
    lines.append("")
    lines.append("σ 用移動全距估計（相鄰兩筆差的平均 / 1.128）；基準筆數設成腔體狀況正常的那幾筆最準。")
    return Result(text="\n".join(lines), tables={"control": pd.DataFrame(recs)}, summary={"flagged": total_bad},
                  warnings=warns, card=card[:4])


@analysis("Etching", "反推蝕刻時間", group="參數萃取", icon="◔", order=40,
          params=[
              P("depth", "目標深度 (nm)", 20.0),
              P("y", "用哪個蝕刻率", "材料蝕刻率", choices=list(YC)),
              P("width", "線寬 (nm)（空白 = 不分）", None, kind="optfloat",
                tip="窄的線蝕刻得比較慢：填了就只用這個線寬的紀錄"),
              P("recent", "只用最近幾筆（0 = 全部）", 0, tip="腔體狀況會慢慢變：用最近的幾筆比較準"),
              P("delay", "加上起始延遲 t₀ (s)", None, kind="optfloat",
                tip="空白 = 用「多時間擬合」的方式從紀錄估（不同時間的紀錄才估得出來）；0 = 不加"),
              P("sample", "只看哪顆樣品用過的配方", "", tip="填樣品編號：只畫這顆樣品蝕刻過的配方（同配方、別顆樣品的紀錄照樣拿來算）；"
                                                 "空白 = 全部的配方"),
          ],
          help="選好要用的紀錄（同一個配方），填目標深度：用這些紀錄的蝕刻率（依誤差加權平均）算建議蝕刻時間"
               " t = 深度 / r + t₀，含不確定度。有好幾個不同蝕刻時間的紀錄時，會用深度對時間擬合估起始延遲 t₀。")
def etch_reverse(fig, items, p, data=None):
    if not items or items[0].data.df.empty:
        return Result(text="沒有紀錄")
    from .time_fit import linfit
    df = items[0].data.df
    col = YC[p["y"]]
    dcol = "d_material (nm)" if col == R_MAT else "d_SiO2 (nm)"
    through = df["Etched through"].to_numpy(bool) if "Etched through" in df else np.zeros(len(df), bool)
    use = df[~through & np.isfinite(df[col].to_numpy(float))]
    if p["width"] and "Line width (nm)" in use:
        use = use[np.isclose(use["Line width (nm)"].to_numpy(float), p["width"], rtol=0.05)]
    lines, card, recs, warns = [], [], [], []
    groups = recipe_width_groups(use) if len(use) else []
    sample = str(p.get("sample") or "").strip().lstrip("#")
    if sample and groups:
        from .store import for_sample
        mine = use.index.isin(for_sample(use, sample).index)
        kept = [(lab, mask) for lab, mask in groups if (np.asarray(mask) & mine).any()]
        if not kept:
            why = f"選到的紀錄裡沒有樣品 {sample} 的（沒蝕穿、有蝕刻率的才算）：把「只看哪顆樣品用過的配方」清空就會畫全部"
            return Result(text=why, warnings=[f"沒有樣品 {sample} 的紀錄"])
        lines.append(f"只看樣品 {sample} 用過的配方：{len(kept)} 個（全部有 {len(groups)} 個）")
        groups = kept
    ax = fig.add_subplot(1, 2, 1)
    ax2 = fig.add_subplot(1, 2, 2)
    n = len(groups)
    for gi, (lab, mask) in enumerate(groups[:6]):
        sub = use[mask].iloc[_order(use[mask])]
        if p["recent"] and p["recent"] > 0:
            sub = sub.iloc[-int(p["recent"]):]
        r = sub[col].to_numpy(float)                       # 每筆的 d / t（含延遲的影響）
        s = sub[SIG[col]].to_numpy(float) if SIG[col] in sub else np.full(r.size, np.nan)
        tt_ = sub["T (sec)"].to_numpy(float) if "T (sec)" in sub else np.full(r.size, np.nan)
        dd = sub[dcol].to_numpy(float) if dcol in sub else r * tt_
        if p["delay"] is not None:                         # 填了延遲：每筆的真正蝕刻率 = d / (t − t₀)
            t0, how = float(p["delay"]), "填的"
            with np.errstate(divide="ignore", invalid="ignore"):
                rr = np.where(tt_ > t0, dd / (tt_ - t0), np.nan)
            rr = rr[np.isfinite(rr)]
            rm = float(np.mean(rr)) if rr.size else np.nan
            sd = float(np.std(rr, ddof=1)) if rr.size > 1 else np.nan
        elif np.unique(np.round(tt_[np.isfinite(tt_)], 3)).size >= 2:
            f = linfit(tt_, dd)                            # d = r·t + c → t₀ = −c / r
            rm = float(f["slope"])
            t0 = max(0.0, -f["intercept"] / rm) if rm > 0 else 0.0
            res = dd - (f["intercept"] + rm * tt_)
            sd = float(np.std(res, ddof=2) / tt_.mean()) if r.size > 2 else np.nan    # 換成蝕刻率的散布
            how = "從深度對時間擬合（斜率 = 蝕刻率）"
        else:                                              # 只有一種時間：用 d / t 的平均（延遲已經算在裡面）
            rm = float(np.mean(r))
            sd = float(np.std(r, ddof=1)) if r.size > 1 else np.nan
            t0, how = 0.0, "只有一種蝕刻時間：用 d / t 平均，延遲已含在裡面"
        se = sd / np.sqrt(r.size) if np.isfinite(sd) else np.nan
        color = PALETTE[gi % len(PALETTE)]
        tag = recipe_tag(gi, n)
        t = p["depth"] / rm + t0 if rm > 0 else np.nan
        dt = p["depth"] / rm ** 2 * sd if rm > 0 and np.isfinite(sd) else np.nan    # 用散布（下一次會落在哪）
        ax.errorbar(range(1, r.size + 1), r, yerr=np.nan_to_num(s), fmt="o", color=color, capsize=3,
                    label=f"{tag} 平均 {rm:.3g}" if tag else f"平均 {rm:.3g} nm/s")
        if np.isfinite(rm):
            ax.axhline(rm, color=color, ls="--", lw=1, gid="nohover")
        tt = np.linspace(0, max(t * 1.3 if np.isfinite(t) else 60, 10), 100)
        ax2.plot(tt, np.clip(rm * (tt - t0), 0, None), "-", color=color, lw=1.4, label=tag or "預測深度")
        if np.isfinite(dt):
            ax2.fill_between(tt, np.clip((rm - sd) * (tt - t0), 0, None), np.clip((rm + sd) * (tt - t0), 0, None),
                             color=color, alpha=0.15, lw=0)
        if np.isfinite(t):
            ax2.plot([t], [p["depth"]], "*", color=color, ms=12, mec="k")
        spread = f" ± {se:.2g} nm/s（散布 σ {sd:.2g}）" if np.isfinite(sd) else " nm/s（只有 1 筆，沒有散布）"
        lines.append(f"{(tag + ' = ') if tag else ''}{lab}：{r.size} 筆，r = {rm:.4g}{spread}、"
                     f"t₀ = {t0:.3g} s（{how}）→ 蝕刻 {p['depth']:g} nm 要 {t:.3g} s" + (f"（± {dt:.2g} s）" if np.isfinite(dt) else ""))
        if len(card) < 4 and np.isfinite(t):
            card.append((f"{tag or '建議'}時間", f"{t:.3g} s", f"± {dt:.2g} s" if np.isfinite(dt) else f"{p['depth']:g} nm"))
        recs.append({"配方": lab, "筆數": r.size, "r (nm/s)": rm, "σ_r (nm/s)": sd, "t0 (s)": t0,
                     "目標深度 (nm)": p["depth"], "建議時間 (s)": t, "± (s)": dt})
    if not groups:
        return Result(text="沒有可以用的紀錄（沒蝕穿、有蝕刻率；線寬篩選後也要有）")
    if n > 6:
        warns.append(f"有 {n} 個配方，只畫前 6 個")
    star = f"★ = 蝕刻 {p['depth']:g} nm 的時間（淡色 = ±1σ）"
    if n > 1:                                              # 配方名稱很長，會蓋到右圖的標題：說明放同一塊的最後一行
        recipe_title(ax, [lab for lab, _ in groups[:6]], fontsize=7)
        ax.set_title(ax.get_title(loc="left") + "\n" + star, fontsize=7, loc="left")
    else:
        ax2.set_title(star, fontsize=9)
    ax.set_xlabel("紀錄（依時間）")
    ax.set_ylabel("蝕刻率 (nm/s)")
    if n > 1:                                              # 圖例好幾行會蓋到資料點：上面留一塊空的給它（v0.103）
        lo, hi = ax.get_ylim()
        ax.set_ylim(lo, hi + (hi - lo) * 0.13 * ((min(n, 6) + 1) // 2) + (hi - lo) * 0.04)
        qd.legend(ax, fontsize=7, loc="upper center", ncols=2, columnspacing=1.0, handletextpad=0.3)
    else:
        qd.legend(ax, fontsize=7)
    ax2.axhline(p["depth"], color="#dc2626", ls=":", lw=1)
    ax2.set_xlabel("蝕刻時間 (s)")
    ax2.set_ylabel("預測深度 (nm)")
    if ax2.lines and n > 1:
        qd.legend(ax2, fontsize=7)
    lines.append("")
    lines.append("± 是依紀錄的散布（下一次大概落在哪），不是平均值的誤差；第一次用新配方建議先蝕刻短一點、量完再補。")
    return Result(text="\n".join(lines), tables={"reverse": pd.DataFrame(recs)}, summary={"rows": recs},
                  warnings=warns, card=card)
