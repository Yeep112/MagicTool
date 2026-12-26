"""圖的樣子（v0.114.0）：清爽（預設）／期刊／經典。畫完之後才套，不重新計算；換來換去都回得去。

  清爽  只留左、下兩條軸，刻度朝外，淡格線，Arial；點很密的曲線把點縮小，線才看得清楚
  期刊  四邊都有框，刻度朝內、四邊都有、有小刻度，不畫格線，Arial（PRL、Nature 常見的樣子）
  經典  v0.113.0 以前的樣子（灰框、DejaVu Sans）
只改外框、刻度、格線、字型、圖例的底、很密的點的大小。資料、範圍、顏色、分析自己標的東西都不動；
分析自己藏起來的框、自己上色的刻度照它的。寫程式呼叫（runner.run）的圖不套，和以前一樣。
"""
from __future__ import annotations

import functools

LOOKS = ("清爽", "期刊", "經典")
DEFAULT = "清爽"
DENSE = 400                         # 一條線超過這麼多點 = 很密

_SPEC = {
    "清爽": dict(edge="#8d86a3", lw=0.9, tick="out", ticklen=3.5, ticktext="#4f4866", label="#2a2440", grid="#ebe9f2", legend=0.82),
    "期刊": dict(edge="#1f1b2e", lw=1.0, tick="in", ticklen=4.0, ticktext="#1f1b2e", label="#14101f", grid="#e2e0ea", legend=0.0),
    "經典": dict(edge="#a3acb9", lw=0.9, tick="in", ticklen=3.5, ticktext="#4b5563", label="#374151", grid="#e8ecf2", legend=0.0),
}
_SANS = ("Arial", "Helvetica Neue", "Helvetica", "Liberation Sans")


def norm(look):
    return look if look in _SPEC else DEFAULT


@functools.lru_cache(maxsize=1)
def sans():
    """這台電腦有的論文常用無襯線字型（Windows、Mac 都有 Arial）；都沒有 → None（照舊用 DejaVu Sans）。"""
    from matplotlib import font_manager
    have = {f.name for f in font_manager.fontManager.ttflist}
    return next((f for f in _SANS if f in have), None)


def fonts(look):
    return list(_fonts_of(norm(look) != "經典"))


@functools.lru_cache(maxsize=2)
def _fonts_of(new):
    from .plotstyle import cjk_fonts
    s = sans() if new else None
    return tuple(([s] if s else []) + ["DejaVu Sans"] + cjk_fonts()[:2])


def set_default(look):
    """之後畫的圖用哪一種字型（rcParams，在主執行緒叫）。"""
    import matplotlib
    from . import plotstyle
    plotstyle.apply()
    rc, fam = matplotlib.rcParams, fonts(look)
    rc["font.sans-serif"] = fam
    rc["font.family"] = fam
    s = sans() if norm(look) != "經典" else None
    if s:                                                   # 數學字（cm⁻¹、ρ_xx）和旁邊的字同一種
        rc.update({"mathtext.fontset": "custom", "mathtext.rm": s, "mathtext.it": f"{s}:italic", "mathtext.bf": f"{s}:bold",
                   "mathtext.sf": s, "mathtext.cal": s, "mathtext.fallback": "stixsans"})
    else:
        rc["mathtext.fontset"] = "dejavusans"
    return fam


def _first(ax):
    """分析畫完時原本的樣子（第一次套之前記下來，換回去才對）。"""
    o = ax.__dict__.get("_magic_look0")
    if o is None:
        kwx, kwy = getattr(ax.xaxis, "_major_tick_kw", {}), getattr(ax.yaxis, "_major_tick_kw", {})
        leg = ax.get_legend()
        o = ax.__dict__["_magic_look0"] = dict(
            hidden={k for k, s in ax.spines.items() if not s.get_visible()}, y=ax.yaxis.get_ticks_position(), x=ax.xaxis.get_ticks_position(),
            own_x="labelcolor" in kwx or "color" in kwx, own_y="labelcolor" in kwy or "color" in kwy,
            lx=ax.xaxis.label.get_color(), ly=ax.yaxis.label.get_color(), frame=bool(leg is not None and leg.get_frame_on()),
            minor=bool(len(ax.xaxis.get_minorticklocs()) or len(ax.yaxis.get_minorticklocs())))
    return o


def _twin(ax):
    try:
        return len(ax._twinned_axes.get_siblings(ax)) > 1
    except Exception:                                       # noqa: BLE001（很舊的 matplotlib）
        return False


def dress(fig, look=None, grid=True, only=None):
    """把樣子套到畫好的圖上。回傳用了哪一種。only = 只套這幾個座標軸（AFM 頁只換下面那張剖面）。"""
    from .plotstyle import colorbar_axes
    look = norm(look)
    sp = _SPEC[look]
    bars = colorbar_axes(fig)
    base = {s["label"] for s in _SPEC.values()} | {"black", "k"}
    for ax in only if only is not None else fig.axes:
        if not ax.axison:
            continue
        if ax in bars:
            for s in ax.spines.values():
                s.set_edgecolor(sp["edge"])
                s.set_linewidth(sp["lw"])
            continue
        if ax.name != "rectilinear":
            continue
        o = _first(ax)
        picture = bool(ax.images) or any(type(c).__name__ in ("QuadMesh", "PolyQuadMesh") for c in ax.collections)
        right, twin = o["y"] == "right", _twin(ax)
        for k, s in ax.spines.items():
            if k in o["hidden"]:
                continue
            on = True
            if look == "清爽" and not picture:
                on = k == "bottom" or k == ("right" if right else "left")
            s.set_visible(on)
            s.set_edgecolor(sp["edge"])
            s.set_linewidth(sp["lw"])
        kw = dict(direction=sp["tick"], length=sp["ticklen"], width=sp["lw"] * 0.9, which="major")
        ax.tick_params(axis="x", **kw, **({} if o["own_x"] else dict(color=sp["edge"], labelcolor=sp["ticktext"])))
        ax.tick_params(axis="y", **kw, **({} if o["own_y"] else dict(color=sp["edge"], labelcolor=sp["ticktext"])))
        box = look == "期刊"
        if o["x"] == "bottom":
            ax.tick_params(axis="x", which="both", top=box)
        if not twin and o["y"] == "left":
            ax.tick_params(axis="y", which="both", right=box)
        _minor(ax, box and not o["minor"], sp)
        both = twin and right and look != "經典"               # 左右兩個軸共用一張圖：右邊的不再畫一組格線（兩組疊在一起很亂）
        ax.grid(bool(grid) and not both)
        if grid and not both:
            ax.grid(True, color=sp["grid"], linewidth=0.8)
        for lab, c0 in ((ax.xaxis.label, o["lx"]), (ax.yaxis.label, o["ly"])):
            if str(c0).lower() in base:
                lab.set_color(sp["label"])
        leg = ax.get_legend()
        if leg is not None and not o["frame"]:
            leg.set_frame_on(sp["legend"] > 0)
            if sp["legend"] > 0:
                f = leg.get_frame()
                f.set_facecolor("white")
                f.set_edgecolor("none")
                f.set_alpha(sp["legend"])
        for ln in ax.lines:
            _dots(ln, look == "清爽")
    if only is None:
        _fonts(fig, look)
    return look


def _minor(ax, on, sp):
    from matplotlib.ticker import AutoLocator, AutoMinorLocator, NullLocator
    for axis in (ax.xaxis, ax.yaxis):
        mine = isinstance(axis.get_minor_locator(), AutoMinorLocator) and getattr(axis, "_magic_minor", False)
        if on and isinstance(axis.get_major_locator(), AutoLocator) and axis.get_scale() == "linear":
            axis.set_minor_locator(AutoMinorLocator(2))
            axis._magic_minor = True
        elif mine:
            axis.set_minor_locator(NullLocator())
            axis._magic_minor = False
    if on:
        ax.tick_params(which="minor", direction=sp["tick"], length=sp["ticklen"] * 0.55, width=sp["lw"] * 0.7, color=sp["edge"])


def _dots(ln, small):
    """線 + 點、而且點很密：點縮到和線差不多粗（資料、點數不變）。"""
    ms0 = getattr(ln, "_magic_ms0", None)
    if small and ms0 is None:
        if (len(ln.get_xdata(orig=False)) > DENSE and str(ln.get_marker()) not in ("None", "none", "", " ")
                and str(ln.get_linestyle()) not in ("None", "none", "", " ")):
            ln._magic_ms0 = ln.get_markersize()
            ln.set_markersize(min(ln._magic_ms0, max(1.4, ln.get_linewidth() * 1.15)))
    elif not small and ms0 is not None:
        ln.set_markersize(ms0)
        ln._magic_ms0 = None


@functools.lru_cache(maxsize=1)
def _glyphs():
    """Arial（或同類字型）有哪些字。"""
    from matplotlib.font_manager import findfont, get_font
    s = sans()
    return frozenset(get_font(findfont(s)).get_charmap()) if s else frozenset()


def math_needs_dejavu(text):
    """字串裡有 $…$ 時 matplotlib 整串只用一種字型、不會找備援：Arial 沒有的字（⁻、→、ₓ…）會變成方塊
    → 這種字串照舊用 DejaVu Sans。沒有 $ 的字串每個字會自己找字型，不用管。"""
    return "$" in text and any(ord(c) > 126 and ord(c) not in _glyphs() for c in text)


def _fonts(fig, look):
    """圖上的字換成這種樣子的字型；自己選過字型的（峰位標籤）不動。"""
    from matplotlib.text import Text
    fam = fonts(look)
    known = {"DejaVu Sans", "sans-serif", *(_SANS)}
    math = "custom" if sans() and norm(look) != "經典" else "dejavusans"
    old = fonts("經典")
    for t in fig.findobj(Text):
        f = t.get_fontfamily()
        keep = math == "custom" and math_needs_dejavu(t.get_text())
        want, wmath = (old, "dejavusans") if keep else (fam, math)
        if (f[0] if f else "") in known and f != want:
            t.set_fontfamily(want)
        try:
            if t.get_math_fontfamily() in ("dejavusans", "custom") and t.get_math_fontfamily() != wmath:
                t.set_math_fontfamily(wmath)
        except (AttributeError, ValueError):
            pass
