"""SQUID：M–H 迴線（依磁場掃描方向分段、可扣除線性背景）。
超導體：|M| 最大處與回到 10% 的磁場；鐵磁體（高場停在 ±Ms，core/mhloop 自動判斷）：矯頑場 Hc、殘磁 Mr、飽和磁矩 Ms。"""
import numpy as np
from ..core.lazy import pd

from ..core import mhloop as ML
from ..core import qd
from ..core import rawview as RV
from ..core.magnet import norm_label, norm_params, normalize
from ..core.registry import P, Result, analysis
from ..core.units import in_range


NOISE_X = 6                  # |M| 最大處至少要是雜訊的幾倍（幾百點的純雜訊最大約 3–4 倍）


KINDS = ["自動", "鐵磁 / 順磁（Hc、Mr、Ms）", "超導體（H_peak、H_c）"]
SMALL_HC = 50.0              # 矯頑場小於這個（Oe）：超導磁鐵的殘場會影響


def _side(H, M, sign):
    """H 的某一側（sign = +1 / −1）：|M| 最大的位置，與比它更大的 |H| 中 |M| 第一次低於 10% 的位置。"""
    m = (np.sign(H) == sign) & np.isfinite(M)
    if m.sum() < 3:
        return np.nan, np.nan, np.nan
    h, mm = H[m], M[m]
    k = int(np.argmax(np.abs(mm)))
    d = np.abs(np.diff(M[np.isfinite(M)]))
    if d.size > 20 and abs(mm[k]) < NOISE_X * 1.05 * float(np.median(d)):     # v0.123：最高點和雜訊差不多 → 不是峰（1.05 × 相鄰點差的中位數 = 雜訊 σ）
        return np.nan, np.nan, np.nan
    h_pk, m_pk = float(h[k]), float(mm[k])
    beyond = np.abs(h) > abs(h_pk)
    small = beyond & (np.abs(mm) < 0.1 * abs(m_pk))
    h_c = float(np.min(np.abs(h[small]))) * sign if small.any() else np.nan
    return h_pk, m_pk, h_c


def _compute(items, p, progress):
    out = []
    for k, it in enumerate(items):
        warns = []
        xc, yc, H, M = qd.get_xy(it.data, p["x"], p["y"], warn=warns.append)
        M, unit = normalize(it.data, M, p, warns.append)
        ok = np.isfinite(H) & np.isfinite(M)
        slope, fm, auto = 0.0, None, False
        if p["bg_field"] is not None:
            f = ML.high_field(H[ok], M[ok], p["bg_field"])        # v0.124：兩端各有自己的截距。以前一條直線擬合兩端，鐵磁體的 Ms 會被當成斜率扣掉
            if f is not None:
                slope = f["chi"]
            else:
                warns.append(f"|H| ≥ {p['bg_field']:g} 的點太少，沒有扣除背景")
        if p.get("kind", KINDS[0]) != KINDS[2] and not unit.endswith("/Oe"):
            fm = ML.analyze(H, M, [(s.slice, s.direction) for s, _n in qd.segments(it.data, H, qd.SEG_CHOICES[0], "H")], p["bg_field"])
            if fm is None or fm["kind"] != "fm":
                if p.get("kind") == KINDS[1]:
                    warns.append("看不出飽和磁矩：高場兩端扣掉直線背景後沒有停在一正一負" if fm else "磁場要從正掃到負（兩邊差不多大）才算得出 Hc、Mr、Ms")
                fm = None
            else:
                slope, auto = fm["chi"], p["bg_field"] is None
        Mc = M - slope * H
        segs = []
        for seg, name in qd.segments(it.data, H, p["segments"], "H"):
            hs, ms, mr = H[seg.slice], Mc[seg.slice], M[seg.slice]
            m = in_range(hs, p["x_range"])
            hs, ms, mr = hs[m], ms[m], mr[m]
            pos = _side(hs, ms, +1)
            neg = _side(hs, ms, -1)
            if fm is None and hs.size >= 6 and not np.isfinite(pos[0]) and not np.isfinite(neg[0]):
                warns.append(f"{name}：磁矩和雜訊差不多大，看不出磁滯或抗磁的峰")
            segs.append(dict(seg=seg, name=name, H=hs, M=ms, Mraw=mr, pos=pos, neg=neg))
        out.append(dict(item=it, segs=segs, slope=slope, xcol=xc, ycol=yc, warn=warns, unit=unit, fm=fm, auto=auto))
        progress(k + 1, len(items), it.label)
    return out


@analysis("SQUID", "M–H 迴線", group="參數萃取", icon="MH", order=20,
          params=[
              P("x", "磁場欄位", "Magnetic Field (Oe)", kind="column"),
              P("y", "磁矩欄位", "Moment (emu)", kind="column"),
              P("segments", "掃描段落", qd.SEG_CHOICES[0], choices=qd.SEG_CHOICES,
                tip="依磁場掃描方向分段（上掃 / 下掃）"),
              P("x_range", "磁場範圍", "", kind="range"),
              P("bg_field", "扣除線性背景：|H| ≥", None, kind="optfloat",
                tip="用 |H| 大於這個值的點擬合直線（順磁 / 抗磁背景）後扣除；空白 = 不扣（鐵磁體會自動用最高的 30% 磁場）"),
              P("kind", "材料類型", KINDS[0], choices=KINDS, adv=True,
                tip="自動：扣掉直線背景後，高場停在 ±Ms 的當作鐵磁 / 順磁，回到 0 的當作超導體"),
              P("x_unit", "磁場單位", "自動", choices=["自動", "原始單位"]),
              P("y_unit", "磁矩單位", "自動", choices=["自動", "原始單位"]),
              *norm_params(),
              RV.param(True, "扣線性背景"),
          ],
          compute=_compute,
          help="依掃描方向分段畫 M–H。鐵磁體：自動扣高場的直線背景，算矯頑場 Hc、殘磁 Mr、飽和磁矩 Ms。超導體：每一段在 H > 0、H < 0 各找 |M| 最大的磁場（H_peak），"
               "以及更高磁場處 |M| 回到峰值 10% 以下的磁場（H_c,10%，第一類超導體約等於 Hc）。")
def squid_mh(fig, items, p, data=None):
    rows = data or []
    zoom = [r for r in rows if r.get("fm") and r["fm"]["hyst"]]
    ax = fig.add_subplot(1, 2, 1) if zoom else fig.add_subplot()
    ax2 = fig.add_subplot(1, 2, 2) if zoom else None
    warns, recs, lines, card, fms = [], [], [], [], []
    if not rows:
        return Result(text="沒有資料")
    allH = np.concatenate([s["H"] for r in rows for s in r["segs"]] or [np.array([1.0])])
    allM = np.concatenate([s["M"] for r in rows for s in r["segs"]] or [np.array([1.0])])
    _, xl, fx = qd.scaled(allH, rows[0]["xcol"], p["x_unit"])
    _, yl, fy = qd.scaled(allM, rows[0]["ycol"], p["y_unit"])
    if rows[0].get("unit", "emu") != "emu":
        yl, fy = norm_label(rows[0]["unit"]), 1.0
    multi = len(rows) > 1
    view = RV.view(p) if any(r["slope"] for r in rows) else RV.CORRECTED    # 沒扣背景：原始 = 修正後
    for r in rows:
        it = r["item"]
        warns += r["warn"]
        if r.get("fm"):
            _fm_result(r, multi, lines, warns, card, fms)
        for i, s in enumerate(r["segs"]):
            color = it.color if multi else f"C{i % 10}"
            ls = qd.LINESTYLES.get(s["seg"].direction, "-") if multi else "-"
            label = f"{it.label}｜{s['name']}" if multi else s["name"]
            if view != RV.CORRECTED and r["slope"]:               # 原始（扣背景前）
                ax.plot(s["H"] / fx, s["Mraw"] / fy, "-", lw=1.0, color=color, alpha=0.35 if view == RV.BOTH else 1.0,
                        label=None if zoom and view == RV.BOTH else f"{label}（原始）")      # 並排時圖小：軸上已經寫「淡色 = 原始」
            if view == RV.RAW:
                continue
            ax.plot(s["H"] / fx, s["M"] / fy, ".", ls=ls, ms=2.5, lw=1, color=color, label=label)
            if r.get("fm"):
                continue
            for side, (hp, mp, hc) in (("H>0", s["pos"]), ("H<0", s["neg"])):
                if np.isfinite(hp):
                    ax.plot([hp / fx], [mp / fy], "o", mfc="none", mec=color, ms=8, mew=1.5, gid="nohover")
                if np.isfinite(hc):
                    ax.axvline(hc / fx, color=color, ls=":", lw=0.8)
                recs.append({"檔案": it.label, "段落": s["name"], "側": side, "H_peak (Oe)": hp,
                             "M_peak (emu)": mp, "H_c,10% (Oe)": hc})
            lines.append(f"{it.label}｜{s['name']}：H>0 峰 {qd.fmt(s['pos'][0])} Oe、回到 10% {qd.fmt(s['pos'][2])} Oe；"
                         f"H<0 峰 {qd.fmt(s['neg'][0])} Oe、回到 10% {qd.fmt(s['neg'][2])} Oe")
        if r["slope"] and not r.get("fm"):
            lines.append(f"{it.label}：已扣除線性背景 {r['slope']:.4g} emu/Oe")
    ax.axhline(0, color="#9ca3af", lw=0.8)
    ax.axvline(0, color="#9ca3af", lw=0.8)
    ax.set_xlabel(xl)
    ax.set_ylabel(yl + ("（已扣背景）" if p["bg_field"] is not None and view == RV.CORRECTED else
                        "（原始）" if view == RV.RAW else "（淡色 = 原始）" if view == RV.BOTH else ""))
    if len(ax.lines) <= 40:
        ax.legend(fontsize=8)
    if ax2 is not None:
        _zoom(ax2, zoom, multi, fx, fy, xl, yl)
    hcs = [abs(r["H_c,10% (Oe)"]) for r in recs if np.isfinite(r["H_c,10% (Oe)"])]
    if hcs:
        card.append(("H_c,10%", f"{np.median(hcs):.4g} Oe", f"{len(hcs)} 個的中位數"))
    tables = {**({"MH_loop": pd.DataFrame(fms)} if fms else {}), **({"MH_fields": pd.DataFrame(recs)} if recs or not fms else {})}
    return Result(text="\n".join(lines), tables=tables, card=card[:6],
                  summary={"rows": recs, **({"loops": fms} if fms else {})}, warnings=list(dict.fromkeys(warns)),
                  hint="右圖 = 磁場 0 附近放大；○ = 矯頑場 Hc，□ = 殘磁 Mr" if zoom else
                       "" if fms and not recs else "○ = |M| 最大處；虛線 = |M| 回到 10% 的磁場")


def _fm_result(r, multi, lines, warns, card, table):
    """鐵磁 / 順磁的一個檔：文字、卡片、表格。"""
    f, u, lab = r["fm"], r["unit"], r["item"].label
    pre = f"{lab[:12]}：" if multi else ""
    sub = "用最高的 30% 磁場" if r["auto"] else f"|H| ≥ {f['lo']:.4g} Oe"
    lines.append(f"{lab}：高場停在 ±Ms（鐵磁或順磁），已扣掉直線背景 {f['chi']:.4g} {u}/Oe（{sub}）")
    (hc, dhc), (mr, dmr), (ms, dms) = qd.pair(f["hc"], f["hc_err"]), qd.pair(f["mr"], f["mr_err"]), qd.pair(f["ms"], f["ms_err"])
    rec = {"檔案": lab, "Hc (Oe)": f["hc"], "Hc 誤差 (Oe)": f["hc_err"], f"Mr ({u})": f["mr"], f"Mr 誤差 ({u})": f["mr_err"],
           f"Ms ({u})": f["ms"], f"Ms 誤差 ({u})": f["ms_err"], "Mr/Ms": f["mr"] / f["ms"], "中心偏移 (Oe)": f["shift"], f"背景斜率 ({u}/Oe)": f["chi"]}
    if f["hyst"]:
        lines.append(f"  矯頑場 Hc = {qd.with_err(f['hc'], f['hc_err'], 'Oe')}　殘磁 Mr = {qd.with_err(f['mr'], f['mr_err'], u)}　Mr/Ms = {f['mr'] / f['ms']:.2f}"
                     + (f"　迴線中心偏移 {f['shift']:+.3g} Oe" if np.isfinite(f["shift"]) else ""))
        card += [(pre + "Hc", f"{hc} Oe", dhc), (pre + "Mr", f"{mr} {u}", dmr)]
        if f["one_way"]:
            warns.append(f"{lab}：只有單方向的掃描，迴線的中心偏移（磁鐵殘場）沒辦法扣掉")
        if f["hc"] < SMALL_HC:
            warns.append(f"{lab}：Hc 只有 {f['hc']:.3g} Oe。超導磁鐵掃過高場後常留下 10–30 Oe 的殘場，這麼小的 Hc 要用低殘場的程序重量才準")
        if f["step"] > f["hc"]:
            warns.append(f"{lab}：磁場 0 附近每 {f['step']:.3g} Oe 才一點，比 Hc 還大，Hc 只是大約的值")
    else:
        lines.append("  看不出磁滯（來回兩條線在磁場 0 附近分不開），所以不列 Hc 和 Mr" + (f"；磁場 0 附近每 {f['step']:.3g} Oe 一點" if np.isfinite(f["step"]) else ""))
    lines.append(f"  飽和磁矩 Ms = {qd.with_err(f['ms'], f['ms_err'], u)}")
    card.append((pre + "Ms", f"{ms} {u}", dms))
    if f["loose"]:
        warns.append(f"{lab}：最高磁場還沒有完全飽和，Ms 會隨擬合範圍改變（誤差已經算進去）")
    table.append(rec)


def _zoom(ax, rows, multi, fx, fy, xl, yl):
    """磁場 0 附近放大：看得到迴線張開的地方，標 Hc 和 Mr。"""
    top = max(max(4 * r["fm"]["hc"], 6 * r["fm"]["step"]) for r in rows)
    for r in rows:
        f = r["fm"]
        mid = f["shift"] if np.isfinite(f["shift"]) else 0.0
        for i, s in enumerate(r["segs"]):
            m = np.abs(s["H"]) <= top * 1.2
            col = r["item"].color if multi else f"C{i % 10}"
            ax.plot(s["H"][m] / fx, (s["M"][m] - f["c"]) / fy, ".-", ms=4, lw=1, color=col)
        col = r["item"].color if multi else "#111827"
        ax.plot([(mid - f["hc"]) / fx, (mid + f["hc"]) / fx], [0, 0], "o", mfc="none", mec=col, ms=9, mew=1.6, gid="nohover")
        ax.plot([0, 0], [f["mr"] / fy, -f["mr"] / fy], "s", mfc="none", mec=col, ms=8, mew=1.6, gid="nohover")
    ax.axhline(0, color="#9ca3af", lw=0.8)
    ax.axvline(0, color="#9ca3af", lw=0.8)
    ax.set_xlim(-top / fx, top / fx)
    ax.set_xlabel(xl)
    ax.set_ylabel(yl + "（已扣背景）")
    ax.set_title("0 附近放大（○ Hc　□ Mr）")
