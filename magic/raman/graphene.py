"""Raman：石墨烯 G / 2D 峰（取代原 notebook 的 monolayer / multilayer / hybrid 幾個 cell）。"""
import numpy as np

from ..core import rawview as RV
from ..core.registry import P, Result, analysis
from ..core.units import decimate
from . import _common as C
from .labels import register_peak

COLORS = {"G": "#e4572e", "2D": "#2563eb", "hBN": "#17a398", "D": "#7c3aed"}


def _compute(items, p, progress):
    return C.compute(items, p, progress)


def _mark(ax, f, name, offset=0.0, show_fit=True, series=0):
    """畫擬合曲線，並告訴標註系統峰的位置（文字由「＃ 峰標註」決定：文字、顏色、大小、字型都可以改）。"""
    if not f["ok"]:
        return
    if show_fit and f["x_fit"].size:
        ax.plot(f["x_fit"], f["y_fit"] + offset, "--", color=COLORS.get(name, "k"), lw=1.2, gid="nohover")
    top = f["height"] + (f["offset"] if np.isfinite(f["offset"]) else 0) + offset
    register_peak(ax, name, f["pos"], top, series)


@analysis("Raman", "石墨烯 G / 2D 峰", group="參數萃取", icon="G", order=10,
          params=C.peak_params() + [RV.param(True, "扣背景"),
                                    P("x_range", "顯示範圍 (cm⁻¹)", "1100, 3000", kind="range")],
          compute=_compute,
          help="扣背景後在指定範圍內找 G、2D（可加 hBN、D）峰，Lorentzian 擬合求峰位、FWHM、高度（± = 擬合誤差），面積只算峰範圍內，"
               "算 I(2D)/I(G)。選一個檔案顯示背景與擬合細節；選多個檔案則疊圖比較。")
def raman_graphene(fig, items, p, data=None):
    rows = data or []
    if not rows:
        return Result(text="沒有資料")
    warns = []
    empty = [r for r in rows if not C.mask(r["x"], p["x_range"]).any()]
    if empty:                                               # v0.123：以前這種檔會跳英文錯誤（zero-size array…）
        for r in empty:
            warns.append(f"{r['item'].label}：這條光譜只有 {np.min(r['x']):.0f}–{np.max(r['x']):.0f} cm⁻¹，不在顯示範圍裡（沒有量到 G、2D，或檔案還沒寫完）")
        rows = [r for r in rows if not any(r is e for e in empty)]
        if not rows:
            return Result(text="沒有可以分析的光譜\n" + "\n".join(f"✗ {w}" for w in warns), warnings=warns)
    if len(rows) == 1:
        r = rows[0]
        ax1, ax2 = RV.panels(fig, p)                    # 上：原始 + 背景；下：扣背景後（「顯示原始」關掉 = 只有下面）
        m = C.mask(r["x"], p["x_range"])
        lo, hi = p["x_range"]
        if ax1 is not None:
            if C.prep_changed(r["item"].data, p):         # 有編修 / 去宇宙射線 / Si 校正：原始檔淡淡地畫在後面
                x0, y0 = C.raw_xy(r["item"].data)
                m0 = C.mask(x0, p["x_range"])
                xs0, ys0 = decimate(x0[m0], y0[m0])
                ax1.plot(xs0, ys0, color="#cbd5e1", lw=1.6, label="原始檔（編修前）", zorder=1)
            xs, ys = decimate(r["x"][m], r["y"][m])
            ax1.plot(xs, ys, color="#374151", lw=1, label="原始" if not C.prep_changed(r["item"].data, p) else "前處理後")
            ax1.plot(r["x"][m], r["bg"][m], "--", color="#e4572e", lw=1.4, label=f"背景（{p['baseline']}）")
            ax1.set_ylabel("Intensity")
            ax1.legend(fontsize=8, loc="upper left")
            ax1.set_title(r["item"].label)
            if ax2 is None:
                ax1.set_xlabel("Raman shift (cm$^{-1}$)")
                if lo is not None or hi is not None:
                    ax1.set_xlim(lo, hi)
        if ax2 is not None:
            xs, cs = decimate(r["x"][m], r["corr"][m])
            ax2.plot(xs, cs, color=r["item"].color, lw=1.1,
                     label=f"I(2D)/I(G) = {C.fmt(r['ratio'], 3)}")
            for name, f in r["fits"].items():
                _mark(ax2, f, name)
                if f["ok"] and np.isfinite(f["fwhm"]):
                    flo, fhi = f["pos"] - f["fwhm"] / 2, f["pos"] + f["fwhm"] / 2
                    half = f["height"] / 2 + (f["offset"] if np.isfinite(f["offset"]) else 0)
                    ax2.annotate("", (fhi, half), (flo, half),
                                 arrowprops=dict(arrowstyle="<->", color=COLORS.get(name), lw=1))
            ax2.axhline(0, color="#9ca3af", lw=0.8)
            ax2.set_xlabel("Raman shift (cm$^{-1}$)")
            ax2.set_ylabel("扣背景後")
            ax2.legend(fontsize=9, loc="upper left")
            if ax1 is None:
                ax2.set_title(r["item"].label)
            if lo is not None or hi is not None:
                ax2.set_xlim(lo, hi)
            top = max([f["height"] + (f["offset"] if np.isfinite(f["offset"]) else 0)
                       for f in r["fits"].values() if f["ok"]] or [np.nanmax(cs)])
            ax2.set_ylim(min(np.nanmin(cs), 0) - 0.05 * top, top * 1.3)
    else:
        ax_raw, ax = RV.panels(fig, p)                  # 上：原始（平移疊圖）；下：扣背景後
        if ax_raw is not None:
            off = 0.0
            for k, r in enumerate(rows):
                m = C.mask(r["x"], p["x_range"])
                xs, ys = decimate(r["x"][m], r["y"][m])
                base = float(np.nanmin(ys)) if ys.size else 0.0
                ax_raw.plot(xs, ys - base + off, color=r["item"].color, lw=1.0, label=r["item"].label)
                off += (float(np.nanmax(ys)) - base if ys.size else 0) * 1.1
            ax_raw.set_ylabel("原始（平移疊圖）")
            if ax is None:
                ax_raw.set_xlabel("Raman shift (cm$^{-1}$)")
                ax_raw.legend(fontsize=8, loc="lower left", bbox_to_anchor=(0, 1.01), borderaxespad=0, frameon=False)
        if ax is not None:
            off = 0.0
            for k, r in enumerate(rows):
                m = C.mask(r["x"], p["x_range"])
                xs, cs = decimate(r["x"][m], r["corr"][m])
                ax.plot(xs, cs + off, color=r["item"].color, lw=1.1,
                        label=f"{r['item'].label}（2D/G = {C.fmt(r['ratio'], 2)}）")
                for name, f in r["fits"].items():
                    _mark(ax, f, name, off, show_fit=False, series=k)
                off += (np.nanmax(cs) if cs.size else 0) * 1.15
            ax.set_xlabel("Raman shift (cm$^{-1}$)")
            ax.set_ylabel("扣背景後（平移疊圖）")
            y0, y1 = ax.get_ylim()
            ax.set_ylim(y0, y1 + 0.08 * (y1 - y0))            # 最上面那條的峰標記不會碰到框
            # 圖例放在圖的上面（框外）：窄的圖區也不會壓到光譜和峰標記（可以拖到別的地方）
            if ax_raw is None:
                ax.legend(fontsize=8, loc="lower left", bbox_to_anchor=(0, 1.01), borderaxespad=0, frameon=False)
            else:
                ax.legend(fontsize=7, loc="upper left", frameon=False)
    for r in rows:
        for name, f in r["fits"].items():
            if not f["ok"]:
                warns.append(f"{r['item'].label}：{name} {f['reason']}")
            elif f["reason"]:
                warns.append(f"{r['item'].label}：{name} {f['reason']}")
    table = C.summary_rows(rows)
    summary = {r["item"].label: {"ratio_2D_G": r["ratio"], "ratio_err": r["ratio_err"], "area_ratio_2D_G": r["area_ratio"],
                                 **{f"{n}_pos_err": f["pos_err"] for n, f in r["fits"].items()},
                                 **{f"{n}_fwhm_err": f["fwhm_err"] for n, f in r["fits"].items()},
                                 **{f"{n}_pos": f["pos"] for n, f in r["fits"].items()},
                                 **{f"{n}_fwhm": f["fwhm"] for n, f in r["fits"].items()}} for r in rows}
    card = []
    for r in rows[:2]:
        pre = f"{r['item'].label[:12]}：" if len(rows) > 1 else ""
        card.append((pre + "I(2D)/I(G)", C.fmt(r["ratio"], 2), f"± {r['ratio_err']:.2f}" if r["ratio_err"] >= 0.005 else ""))
        f2 = r["fits"].get("2D")
        if f2 and f2["ok"]:
            card.append((pre + "2D FWHM", f"{f2['fwhm']:.1f} cm⁻¹", f"± {f2['fwhm_err']:.1f}" if f2["fwhm_err"] >= 0.05 else ""))
        for mat, tag, why in C.layer_hint(r)[:1]:
            card.append((pre + "層數參考", tag, mat))
    return Result(text=C.text_rows(rows), tables={"peaks": table}, summary=summary, warnings=warns, card=card[:6])
