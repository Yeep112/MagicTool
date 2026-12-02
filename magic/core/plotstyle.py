"""matplotlib 的字型與樣式（介面、Jupyter、自我測試共用；取自 LowTempAnalysis 的 theme.apply_mpl_style）。

重點：中文要「逐一列出字型名稱」matplotlib 才會逐字備援；英文、符號（μ Ω ⁻¹）用 DejaVu Sans。
"""
from __future__ import annotations

import os

# 多條曲線的配色。預設 = 色盲友善（Okabe–Ito；紅綠色盲也分得出來，黃色太淡放最後）
PALETTES = {
    "色盲友善（Okabe–Ito）": ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000",
                              "#8C564B", "#7F7F7F", "#F0E442"],
    "色盲友善（Tol bright）": ["#4477AA", "#EE6677", "#228833", "#CCBB44", "#66CCEE", "#AA3377", "#BBBBBB",
                               "#000000", "#225555", "#663333"],
    "鮮豔（舊版）": ["#2563eb", "#e4572e", "#17a398", "#f2a541", "#7c3aed", "#ef476f", "#118ab2", "#8d6a9f",
                   "#06d6a0", "#5c6b73"],
}
DEFAULT_PALETTE = "色盲友善（Okabe–Ito）"
PLOT_CYCLE = list(PALETTES[DEFAULT_PALETTE])       # 其他模組 import 這個 list：換配色時就地改內容
_CJK_PREF = ["Microsoft JhengHei", "Microsoft YaHei", "PMingLiU", "PingFang TC", "PingFang HK", "Heiti TC",
             "STHeiti", "Hiragino Sans GB", "Hiragino Sans", "Songti TC", "Noto Sans CJK TC",
             "Noto Sans CJK JP", "Noto Sans CJK SC", "Source Han Sans TC", "Arial Unicode MS"]
_MAC_FONTS = ["/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
              "/System/Library/Fonts/STHeiti Light.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
              "/System/Library/Fonts/Supplemental/Songti.ttc", "/Library/Fonts/Arial Unicode.ttf",
              "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"]
_applied = False


def _windows_cjk_fonts():
    from matplotlib import font_manager
    fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    names = []
    if not os.path.isdir(fonts_dir):
        return names
    for fn in ("msjh.ttc", "msjhbd.ttc", "msjh.ttf", "msyh.ttc", "mingliu.ttc"):
        path = os.path.join(fonts_dir, fn)
        if os.path.exists(path):
            try:
                font_manager.fontManager.addfont(path)
                name = font_manager.FontProperties(fname=path).get_name()
                if name not in names:
                    names.append(name)
            except Exception:
                pass
    return names


def _mac_cjk_fonts():
    """macOS：matplotlib 不一定掃得到系統的中文字型（PingFang 藏在 AssetsV2），直接加進來。"""
    import glob
    import sys
    if sys.platform != "darwin":
        return []
    from matplotlib import font_manager
    paths = list(_MAC_FONTS) + sorted(glob.glob("/System/Library/AssetsV2/*/*/AssetData/PingFang.ttc"))
    names = []
    for path in paths:
        if os.path.exists(path):
            try:
                font_manager.fontManager.addfont(path)
                name = font_manager.FontProperties(fname=path).get_name()
                if name not in names:
                    names.append(name)
            except Exception:
                pass
    return names


def cjk_fonts():
    from matplotlib import font_manager
    found = _windows_cjk_fonts() + _mac_cjk_fonts()
    have = {f.name for f in font_manager.fontManager.ttflist}
    return found + [f for f in _CJK_PREF if f in have and f not in found]


def apply(force=False):
    """設定字型、配色、格線。重複呼叫沒有影響。"""
    global _applied
    if _applied and not force:
        return
    import matplotlib
    from cycler import cycler
    rc = matplotlib.rcParams
    cjk = cjk_fonts()
    order = ["DejaVu Sans"] + cjk[:2]          # 中文字型留兩個就夠：每段文字都要依序找字型，清單越長越慢（Mac 很明顯）
    rc["font.sans-serif"] = order
    rc["font.family"] = order
    rc["axes.unicode_minus"] = False
    rc.update({
        "figure.facecolor": "white", "axes.facecolor": "white",
        "axes.edgecolor": "#a3acb9", "axes.linewidth": 0.9,
        "axes.labelcolor": "#374151", "axes.labelsize": 11, "axes.titlesize": 11,
        "axes.titleweight": "bold", "axes.titlecolor": "#1f2937",
        "axes.grid": True, "grid.color": "#e8ecf2", "grid.linewidth": 0.8,
        "axes.prop_cycle": cycler(color=PLOT_CYCLE),
        "xtick.color": "#4b5563", "ytick.color": "#4b5563",
        "xtick.direction": "in", "ytick.direction": "in",
        "lines.linewidth": 1.4, "legend.frameon": False, "legend.fontsize": 8,
        "font.size": 10, "figure.dpi": 100, "savefig.facecolor": "white",
    })
    _applied = True


DEFAULT_STYLE = dict(grid=True, xlabel=12, ylabel=12, cbar=12, ticks=10, legend=8, title=11)


def colorbar_axes(fig):
    out = set()
    for ax in fig.axes:
        for coll in list(ax.collections) + list(ax.images):
            cb = getattr(coll, "colorbar", None)
            if cb is not None:
                out.add(cb.ax)
    return out


def apply_style(fig, st=None):
    """把格線、各種字體大小套到圖上（畫完之後套用，改設定時不必重新計算）。"""
    st = {**DEFAULT_STYLE, **(st or {})}
    cbars = colorbar_axes(fig)
    for ax in fig.axes:
        if ax in cbars:
            ax.yaxis.label.set_size(st["cbar"])
            ax.xaxis.label.set_size(st["cbar"])
            ax.tick_params(labelsize=st["ticks"])
            continue
        if not ax.axison:
            continue
        ax.grid(bool(st["grid"]))
        ax.xaxis.label.set_size(st["xlabel"])
        ax.yaxis.label.set_size(st["ylabel"])
        ax.tick_params(labelsize=st["ticks"])
        if ax.get_title():
            ax.title.set_size(st["title"])
            ax.title.set_wrap(True)                 # 很長的標題（例如配方條件）在空白處換行，不會超出圖
        for t in (getattr(ax, "_left_title", None), getattr(ax, "_right_title", None)):
            if t is not None and t.get_text():
                t.set_size(min(st["title"], st["title"] * 0.8 if "\n" in t.get_text() else st["title"]))
                t.set_wrap(True)
        leg = ax.get_legend()
        if leg is not None:
            for t in leg.get_texts():
                t.set_fontsize(st["legend"])
            if leg.get_title() is not None:
                leg.get_title().set_fontsize(st["legend"] + 1)
    for leg in getattr(fig, "legends", []):
        for t in leg.get_texts():
            t.set_fontsize(st["legend"])


def set_palette(name):
    """換多條曲線的配色（PLOT_CYCLE、Etching 的配色、matplotlib 預設循環都一起換）。回傳實際用的名稱。"""
    name = name if name in PALETTES else DEFAULT_PALETTE
    PLOT_CYCLE[:] = PALETTES[name]
    try:
        from ..etching import _common as EC
        EC.PALETTE[:] = PALETTES[name]
    except Exception:
        pass
    try:
        import matplotlib
        from cycler import cycler
        matplotlib.rcParams["axes.prop_cycle"] = cycler(color=PLOT_CYCLE)
    except Exception:
        pass
    return name
