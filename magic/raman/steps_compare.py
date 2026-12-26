"""Raman：同一片樣品在不同製程步驟（轉移前後、退火前後、蝕刻前後…）的 G / 2D 峰位、寬度、強度比排成比較圖。v0.73.0"""
import os
import re

import numpy as np
from ..core.lazy import pd

from ..core.registry import P, Result, analysis
from . import _common as C

# (檔名裡的字, 顯示的步驟名, 先後)；先比對的優先（「轉移前」要比「轉移」先）
STEP_WORDS = [
    (r"as[-_ ]?exf|exfol|剝離", "剝離後", 0),
    (r"before[-_ ]?trans|pre[-_ ]?trans|轉移前", "轉移前", 1),
    (r"after[-_ ]?trans|post[-_ ]?trans|transfer|轉移", "轉移後", 2),
    (r"before[-_ ]?anneal|pre[-_ ]?anneal|退火前", "退火前", 3),
    (r"after[-_ ]?anneal|anneal|退火", "退火後", 4),
    (r"before[-_ ]?(?:ebl|litho)|曝光前|微影前", "微影前", 5),
    (r"ebl|litho|曝光|微影", "微影後", 6),
    (r"before[-_ ]?etch|pre[-_ ]?etch|蝕刻前", "蝕刻前", 7),
    (r"after[-_ ]?etch|etch|蝕刻", "蝕刻後", 8),
    (r"depo|metal|鍍", "鍍金屬後", 9),
]
ORDER = ["照步驟（檔名的 transfer、anneal、etch…），其他照檔案時間", "照檔案時間（量的先後）", "照檔名"]


def step_of(name):
    """檔名 → (步驟名, 先後)；看不出來 → (檔名, None)。"""
    low = os.path.splitext(os.path.basename(str(name)))[0]
    for pat, lab, rank in STEP_WORDS:
        if re.search(pat, low, re.I):
            return lab, rank
    return low, None


def order_items(items, how):
    def mtime(it):
        try:
            return os.path.getmtime(it.path)
        except OSError:
            return 0.0
    if how == ORDER[2]:
        return sorted(items, key=lambda it: it.label)
    if how == ORDER[1]:
        return sorted(items, key=mtime)
    return sorted(items, key=lambda it: (step_of(it.path)[1] is None, step_of(it.path)[1] or 0, mtime(it)))


def _compute(items, p, progress):
    return C.compute(order_items(items, p["order"]), p, progress)


def _val(r, peak, key):
    f = r["fits"].get(peak)
    return f[key] if f and f["ok"] else np.nan


@analysis("Raman", "依製程步驟比較（同一片）", group="參數萃取", icon="⇢", order=14,
          params=C.peak_params() + [P("order", "步驟的順序", ORDER[0], choices=ORDER,
                                      tip="檔名有 transfer / anneal / etch（或中文 轉移、退火、蝕刻）就照製程順序排")],
          compute=_compute,
          help="同一片樣品不同步驟量的光譜一起選：每個檔擬合 G、2D，峰位、FWHM、I(2D)/I(G) 依步驟排成折線，"
               "一眼看出轉移、退火、蝕刻前後的變化；ΔG 對 Δ2D 的斜率可以分應變（約 2.2）和摻雜（約 0.7）。")
def raman_steps(fig, items, p, data=None):
    rows = data or []
    if not rows:
        return Result(text="沒有資料")
    labels = []
    for r in rows:
        lab, rank = step_of(r["item"].path)
        labels.append(lab if rank is not None else r["item"].label)
    x = np.arange(len(rows))
    panels = [("G 位置 (cm⁻¹)", "G", "pos", "#e4572e"), ("2D 位置 (cm⁻¹)", "2D", "pos", "#2563eb"),
              ("FWHM (cm⁻¹)", None, "fwhm", None), ("I(2D)/I(G)", None, "ratio", "#7c3aed")]
    for k, (ylab, peak, key, col) in enumerate(panels):
        ax = fig.add_subplot(2, 2, k + 1)
        if key == "fwhm":
            for pk, c in (("G", "#e4572e"), ("2D", "#2563eb")):
                ax.plot(x, [_val(r, pk, "fwhm") for r in rows], "o-", color=c, ms=6, label=pk)
            ax.legend(fontsize=8, frameon=False)
        elif key == "ratio":
            rv = np.array([r["ratio"] for r in rows], float)
            ax.plot(x, rv, "o-", color=col, ms=6)
            if np.isfinite(rv).any() and np.nanmax(rv) - np.nanmin(rv) < 0.1:      # 幾乎沒變：不要放大成很陡
                mid = float(np.nanmean(rv))
                ax.set_ylim(mid - 0.2, mid + 0.2)
        else:
            ax.plot(x, [_val(r, peak, key) for r in rows], "o-", color=col, ms=6)
        ax.set_ylabel(ylab)
        ax.ticklabel_format(axis="y", useOffset=False, style="plain")     # 不要「1e-5 + 2.999」這種偏移
        ax.set_xticks(x)
        ax.set_xticklabels(labels if k >= 2 else [""] * len(x), rotation=20, ha="right", fontsize=8)
        ax.margins(x=0.08)
    lines, warns, card = [], [], []
    for i, (r, lab) in enumerate(zip(rows, labels)):
        g, d2 = _val(r, "G", "pos"), _val(r, "2D", "pos")
        s = f"{i + 1}. {lab}：G {C.fmt(g)}、2D {C.fmt(d2)} cm⁻¹、2D/G {C.fmt(r['ratio'], 2)}"
        if i:
            g0, d0 = _val(rows[i - 1], "G", "pos"), _val(rows[i - 1], "2D", "pos")
            dg, dd = g - g0, d2 - d0
            if np.isfinite(dg) and np.isfinite(dd):
                s += f"（和上一步比 ΔG {dg:+.1f}、Δ2D {dd:+.1f}"
                if abs(dg) > 0.5:
                    s += f"，Δ2D/ΔG {dd / dg:.2g}"
                s += "）"
        lines.append(s)
        for name, f in r["fits"].items():
            if not f["ok"] or f["reason"]:
                warns.append(f"{r['item'].label}：{name} {f['reason']}")
    if len(rows) >= 2:
        dg = _val(rows[-1], "G", "pos") - _val(rows[0], "G", "pos")
        dd = _val(rows[-1], "2D", "pos") - _val(rows[0], "2D", "pos")
        if np.isfinite(dg):
            card.append(("ΔG", f"{dg:+.1f} cm⁻¹", f"{labels[0]} → {labels[-1]}"))
        if np.isfinite(dd):
            card.append(("Δ2D", f"{dd:+.1f} cm⁻¹", ""))
    else:
        warns.append("只選了一個檔：選同一片樣品不同步驟的好幾個檔才看得到變化")
    lines += ["", "Δ2D/ΔG 約 2.2 偏向應變、約 0.7 偏向摻雜（Lee et al. 2012 的向量分解；Raman「應變 / 摻雜」分析算得更完整）。",
              "檔名沒有步驟字的照檔案時間排在最後；順序不對可以改「步驟的順序」。"]
    table = C.summary_rows(rows)
    table.insert(1, "步驟", labels)
    return Result(text="\n".join(lines), tables={"步驟比較": table}, summary={"steps": labels},
                  warnings=list(dict.fromkeys(warns)), card=card)
