"""Raman：選材料 → 擬合那個材料的特徵峰（資料庫：MoS₂、WS₂、MoSe₂、WSe₂、MoTe₂、NbSe₂、TaS₂、hBN、石墨烯…）、
判斷層數（依材料的規則），算主峰 / Si 強度比，有校正點時換算厚度。"""
from __future__ import annotations

import numpy as np
from ..core.lazy import pd

from ..core import qd
from ..core import rawview as RV
from ..core.peaks import PROFILES
from ..core.registry import P, Result, analysis
from ..core.units import decimate
from . import _common as C
from . import materials as M
from .labels import register_peak

PEAK_COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]


def material_params(default="MoS₂"):
    return [
        P("material", "材料", default, choices=M.NAMES,
          tip="材料資料庫：內建常用 2D 材料；可以在「▥ 材料資料庫」加自己的材料或改峰位"),
        P("laser", "雷射", "532 nm", choices=list(M.LASERS), tip="石墨烯的 D、2D 峰位會隨雷射改變"),
        P("profile", "峰形", PROFILES[0], choices=PROFILES, adv=True),
        P("setup", "量測設定（厚度校正用）", "預設",
          tip="同一台 Raman、同樣的雷射、物鏡、光柵算一個設定；強度比換算厚度時只用這個設定的校正點"),
    ]


def analyze_one(ds, p):
    x, y, notes = C.prep(ds, p)
    m = M.get(p["material"])
    fits, curves = M.fit_material(x, y, m, p.get("profile", PROFILES[0]), M.LASERS.get(p.get("laser")))
    layer = M.layer_guess(m, fits)
    ratio = M.ratio_of(fits, m["main"])
    th = M.thickness_from_ratio(M.load_cal(), p["material"], p.get("setup"), ratio) if np.isfinite(ratio) else None
    return dict(x=x, y=y, fits=fits, curves=curves, layer=layer, ratio=ratio, thick=th, material=m,
                notes=list(ds.notes) + notes)


def _compute(items, p, progress):
    out = []
    for k, it in enumerate(items):
        out.append(dict(item=it, **analyze_one(it.data, p)))
        progress(k + 1, len(items), it.label)
    return out


def _auto_range(m, x):
    """顯示範圍：材料的峰 ± 3 個半寬；在 Si 附近（300–750 cm⁻¹）時也把 Si 520.7 放進來。"""
    lo = min(q["pos"] - 3 * q["hw"] for q in m["peaks"])
    hi = max(q["pos"] + 3 * q["hw"] for q in m["peaks"])
    if lo < 750 and hi > 300:
        lo, hi = min(lo, 500.0), max(hi, 540.0)
    return max(lo, float(np.min(x))), min(hi, float(np.max(x)))


def tail(name, n):
    """檔名太長：留後面 n 個字（通常不一樣的在後面），前面用「…」表示有省略。"""
    return name if len(name) <= n else "…" + name[-(n - 1):]


@analysis("Raman", "材料峰分析（選材料）", group="參數萃取", icon="M", order=15,
          params=material_params() + C.prep_params() + [
              P("x_range", "顯示範圍 (cm⁻¹)（空白 = 自動）", "", kind="range"),
              P("aux_db", "標出資料庫的峰位", False, aux=True, tip="淡色直線 = 資料庫的位置，實線 = 擬合到的位置"),
              RV.param(True, "去宇宙射線、Si 校正、橡皮擦；多條時的正規化、平移")],
          compute=_compute,
          help="選材料以後自動擬合那個材料的特徵峰（重疊的峰一起擬合），列出峰位、FWHM、強度；"
               "依材料規則判斷層數（MoS₂ 看 A1g − E2g、MoSe₂ / WSe₂ / MoTe₂ 看 B2g、石墨烯看 2D、hBN 看位移）；"
               "算主峰 / Si 強度比，在「⟷ 厚度校正」加過校正點就換算成厚度。")
def raman_material(fig, items, p, data=None):
    rows = data or []
    if not rows:
        return Result(text="沒有資料")
    m = rows[0]["material"]
    lines, warns, recs, card = [], [], [], []
    if m.get("note"):
        lines.append(f"{p['material']}：{m['note']}")
    single = len(rows) == 1
    lo, hi = p.get("x_range") or (None, None)
    if lo is None or hi is None:
        lo, hi = _auto_range(m, rows[0]["x"])
    view = RV.view(p)
    if view == RV.RAW:                                   # 只要原始檔：沒有前處理、沒有正規化 / 平移、沒有擬合
        ax = fig.add_subplot(1, 1, 1)
        for r in rows:
            x0, y0 = C.raw_xy(r["item"].data)
            msk0 = (x0 >= lo) & (x0 <= hi)
            if msk0.any():
                xs0, ys0 = decimate(x0[msk0], y0[msk0])
                ax.plot(xs0, ys0, color=r["item"].color if not single else "#374151", lw=1, label=r["item"].label)
        ax.set_xlim(lo, hi)
        ax.set_xlabel("Raman shift (cm$^{-1}$)")
        ax.set_ylabel("Intensity（原始）")
        ax.set_title(f"{p['material']}（原始檔）")
        if not single:
            qd.legend(ax, fontsize=7, loc="upper left")
        return Result(text="原始檔的光譜（沒有前處理、正規化、平移、擬合）")
    ax = fig.add_subplot(1, 1, 1) if single else fig.add_subplot(1, 2, 1)
    off = 0.0
    names = [q["name"] for q in M.shifted(m, M.LASERS.get(p.get("laser")))]
    for k, r in enumerate(rows):
        x, y = r["x"], r["y"]
        msk = (x >= lo) & (x <= hi)
        if not msk.any():
            warns.append(f"{r['item'].label}：顯示範圍裡沒有資料（光譜範圍 {x.min():.0f}–{x.max():.0f}）")
            continue
        ys = y[msk]
        base = float(np.nanpercentile(ys, 2))
        scale = float(np.nanmax(ys) - base) or 1.0
        yy = (y - base) / scale if not single else y
        if single and view == RV.BOTH and C.prep_changed(r["item"].data, p):   # 原始檔淡淡地畫在後面
            x0, y0 = C.raw_xy(r["item"].data)
            msk0 = (x0 >= lo) & (x0 <= hi)
            if msk0.any():
                xs0, ys0 = decimate(x0[msk0], y0[msk0])
                ax.plot(xs0, ys0, color="#cbd5e1", lw=1.6, label="原始檔（編修前）", zorder=1)
        xs_, ys_ = decimate(x[msk], yy[msk])
        ax.plot(xs_, ys_ + off, color=r["item"].color if not single else "#374151", lw=1,
                label=r["item"].label if not single else None)
        for xf, yf, _ in r["curves"]:
            mm = (xf >= lo) & (xf <= hi)
            if mm.any():
                ax.plot(xf[mm], ((yf[mm] - base) / scale if not single else yf[mm]) + off, "--", color="#D55E00",
                        lw=1.0, gid="nohover")
        for j, nm in enumerate(names):
            f = r["fits"].get(nm)
            if f and f["ok"] and lo <= f["pos"] <= hi:
                i = int(np.argmin(np.abs(x - f["pos"])))
                top = (yy[i] if not single else y[i]) + off
                register_peak(ax, nm, f["pos"], top, k)
        lab = r["layer"]
        lines.append(f"{r['item'].label}：")
        for nm in names + (["Si"] if "Si" not in names else []):
            f = r["fits"].get(nm)
            if not f:
                continue
            if f["ok"]:
                lines.append(f"  {nm}：{f['pos']:.2f} cm⁻¹、FWHM {f['fwhm']:.2f}、高度 {qd.nice(f['height'])}"
                             + (f"（{f['note']}）" if f["note"] else ""))
            else:
                lines.append(f"  {nm}：—（{f['note']}）")
            recs.append({"檔案": r["item"].label, "峰": nm, "位置 (cm⁻¹)": f["pos"], "FWHM (cm⁻¹)": f["fwhm"],
                         "高度": f["height"], "面積": f["area"], "S/N": f["snr"], "看得到": f["ok"]})
        if lab:
            lines.append(f"  層數參考：{lab[0]}（{lab[1]}）")
        if np.isfinite(r["ratio"]):
            t = r["thick"] or {}
            txt = f"  {m['main']} / Si 面積比 = {r['ratio']:.4g}"
            if t.get("ok"):
                txt += f" → 約 {t['t_nm']:.1f} nm（{t['how']}）"
            elif t.get("note"):
                txt += f"（{t['note']}）"
            if t.get("ok") and t.get("note"):
                warns.append(f"{r['item'].label}：{t['note']}")
            lines.append(txt)
        lines += [f"  ※ {n}" for n in r["notes"] if n]
        if not single:
            off += 1.15
    if p.get("aux_db", False):
        for j, q in enumerate(M.shifted(m, M.LASERS.get(p.get("laser")))):
            if lo <= q["pos"] <= hi:
                ax.axvline(q["pos"], color=PEAK_COLORS[j % len(PEAK_COLORS)], lw=0.8, alpha=0.35, gid="nohover")
                ax.axvspan(q["pos"] - q["hw"], q["pos"] + q["hw"], color=PEAK_COLORS[j % len(PEAK_COLORS)],
                           alpha=0.06, lw=0, gid="nohover")
    ax.set_xlim(lo, hi)
    ax.set_xlabel("Raman shift (cm$^{-1}$)")
    ax.set_ylabel("Intensity" if single else "正規化（往上平移）")
    ax.set_title(f"{p['material']}" + ("" if single else f"（{len(rows)} 條）"))
    if not single:
        if len(rows) <= 6:                                     # 名字寫在每一條的左上方，不用圖例（以前圖例蓋住光譜）
            for k, r in enumerate(rows):
                ax.text(0.015, k * 1.15 + 0.62, tail(r["item"].label, 26), transform=ax.get_yaxis_transform(), fontsize=7,
                        color=r["item"].color, va="center", gid="nohover")
        else:
            qd.legend(ax, fontsize=6, loc="upper left")
        # 右邊：每條的主要峰位（看層數、應力的趨勢）
        ax2 = fig.add_subplot(1, 2, 2)
        for j, nm in enumerate(names):
            pos = [r["fits"].get(nm, {}).get("pos", np.nan) if r["fits"].get(nm, {}).get("ok") else np.nan for r in rows]
            if np.isfinite(pos).any():
                ax2.plot(range(len(rows)), pos, "o-", color=PEAK_COLORS[j % len(PEAK_COLORS)], label=nm)
        ax2.set_xticks(range(len(rows)))
        ax2.set_xticklabels([tail(r["item"].label, 14) for r in rows], rotation=35, ha="right", fontsize=7)
        ax2.set_ylabel("峰位 (cm⁻¹)")
        ax2.set_title("每條的峰位")
        qd.legend(ax2, fontsize=7)
    r0 = rows[0]
    tag = (r0["layer"] or ("", ""))[0].split("（")[0].strip()
    if tag:
        card.append(("層數參考", tag, r0["layer"][1].split("（")[0][:28]))
    rule = m.get("layer") or {}
    if rule.get("kind") == "diff":
        a, b = r0["fits"].get(rule["a"]), r0["fits"].get(rule["b"])
        if a and b and a["ok"] and b["ok"]:
            card.append((f"{rule['a']} − {rule['b']}", f"{a['pos'] - b['pos']:.1f} cm⁻¹", ""))
    else:
        f = r0["fits"].get(m["main"])
        if f and f["ok"]:
            card.append((m["main"], f"{f['pos']:.1f} cm⁻¹", f"FWHM {f['fwhm']:.1f}"))
    t = r0["thick"] or {}
    if t.get("ok"):
        card.append(("厚度（強度比）", f"{t['t_nm']:.1f} nm", p.get("setup") or "預設"))
    summ = {"rows": [{"檔案": r["item"].label, "層數": (r["layer"] or ("", ""))[0],
                      "ratio": r["ratio"], "t_nm": (r["thick"] or {}).get("t_nm"),
                      **{f"{nm}_pos": r["fits"][nm]["pos"] for nm in r["fits"] if r["fits"][nm]["ok"]}}
                     for r in rows], "material": p["material"]}
    return Result(text="\n".join(lines), tables={"peaks": pd.DataFrame(recs)}, summary=summ, warnings=warns,
                  card=card, hint="層數只是參考：應力、摻雜、基板都會讓峰位移動；最後請用 AFM / OM 確認")
