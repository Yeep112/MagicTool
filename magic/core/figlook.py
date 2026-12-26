"""圖的樣子（v0.114.0）：清爽（預設）／期刊／經典。只改外觀，不重新計算；換來換去都回得去。

  清爽  只留左、下兩條軸，刻度朝外，淡格線，Arial；點很密的曲線把點縮小，線才看得清楚
  期刊  四邊都有框，刻度朝內、四邊都有、有小刻度，不畫格線，Arial（PRL、Nature 常見的樣子）
  經典  v0.113.0 以前的樣子（灰框、DejaVu Sans）
只改外框、刻度、格線、字型、圖例的底、很密的點的大小。資料、範圍、顏色、分析自己標的東西都不動；
分析自己藏起來的框、自己上色的刻度照它的。寫程式呼叫（runner.run）的圖不套，和以前一樣。

**不能變慢**（v0.114.0 第一次做完，雲端 Windows 上每畫一次多 65 ms：同一批刻度改了五、六遍，最後又把圖上每個字改一遍）：
  一個座標軸的刻度、格線、字的大小一次設定完（_ticks），還沒建出來的刻度不去建；
  字型在建座標軸之前就設好（set_default），開始畫之前 mark(fig) 記下「這張圖是用哪一組字型建的」→ 不用再整張找每個字；
  只有在畫好的圖上換字型（或沒有 mark 的圖）才整張改一遍。
"""
from __future__ import annotations

import functools

LOOKS = ("清爽", "期刊", "經典")
DEFAULT = "清爽"
DENSE = 400                         # 一條線超過這麼多點 = 很密

# edge 外框　tick 刻度方向　size、mini 刻度、小刻度的（長、粗）　mark 刻度線的顏色　text 刻度的字　label 軸標題　legend 圖例底的不透明度
_SPEC = {
    "清爽": dict(edge="#8d86a3", lw=0.9, tick="out", size=(3.5, 0.8), mini=(2.0, 0.6), mark="#8d86a3", text="#4f4866", label="#2a2440", grid="#ebe9f2",
               legend=0.82),
    "期刊": dict(edge="#1f1b2e", lw=1.0, tick="in", size=(4.0, 0.9), mini=(2.2, 0.7), mark="#1f1b2e", text="#1f1b2e", label="#14101f", grid="#e2e0ea",
               legend=0.0),
    "經典": dict(edge="#a3acb9", lw=0.9, tick="in", size=(3.5, 0.8), mini=(2.0, 0.6), mark="#4b5563", text="#4b5563", label="#374151", grid="#e8ecf2",
               legend=0.0),
}
_SANS = ("Arial", "Helvetica Neue", "Helvetica", "Liberation Sans")
_now = None                         # rcParams 現在是哪一種（None = 沒有設過：程式呼叫、測試）


def norm(look):
    return look if look in _SPEC else DEFAULT


# ---------------------------------------------------------------------------------------------- 字型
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


@functools.lru_cache(maxsize=16)
def _glyphs(family):
    """這種字型有哪些字（中文字型要 10～20 ms：只有真的有它才需要的字時才看，看過就記著）。"""
    from matplotlib.font_manager import FontProperties, findfont, get_font
    try:
        return frozenset(get_font(findfont(FontProperties(family=[family]), fallback_to_default=False)).get_charmap())
    except Exception:                                       # noqa: BLE001（字型檔讀不了 → 當作什麼字都沒有）
        return frozenset()


@functools.lru_cache(maxsize=512)
def math_fonts(text, kind):
    """字串裡有 $…$ 時，matplotlib 整串只用清單裡的第一種字型、不會找備援：它沒有的字（⁻、ₓ…、中文）會變成方塊
    → 把「整串的字都有」的那一種排到最前面。沒有 $ 的字串每個字會自己找字型，不用這個。→ (字型清單, 數學字用哪一組)"""
    order = _fonts_of(kind == "new")
    need = {ord(c) for c in text if ord(c) > 126}
    best, least = order[0], None
    for f in order:
        miss = len(need - _glyphs(f)) if need else 0
        if least is None or miss < least:
            best, least = f, miss
        if not miss:
            break
    return (best, *(f for f in order if f != best)), "custom" if kind == "new" and best != "DejaVu Sans" else "dejavusans"


# ---------------------------------------------------------------------------------------------- 之後畫的圖
def _kind(look):
    """用哪一組字型："new" = Arial 那一組、"old" = DejaVu Sans（經典，或這台電腦沒有 Arial 類的字型）。"""
    return "old" if look == "經典" or sans() is None else "new"


def set_default(look):
    """之後畫的圖用的字型（rcParams，在主執行緒叫）。外框、刻度、格線由 dress 在畫完之後套，不放進全域設定：
    其他小視窗自己的圖不會跟著變。"""
    global _now
    import matplotlib
    from . import plotstyle
    plotstyle.apply()
    _now = norm(look)
    rc, fam = matplotlib.rcParams, fonts(_now)
    rc["font.sans-serif"] = fam
    rc["font.family"] = fam
    if _kind(_now) == "new":                                # 數學字（cm⁻¹、ρ_xx）和旁邊的字同一種
        s = sans()
        rc.update({"mathtext.fontset": "custom", "mathtext.rm": s, "mathtext.it": f"{s}:italic", "mathtext.bf": f"{s}:bold",
                   "mathtext.sf": s, "mathtext.cal": s, "mathtext.fallback": "stixsans"})
    else:
        rc["mathtext.fontset"] = "dejavusans"
    return fam


def mark(fig):
    """開始畫之前叫：這張圖接下來建的字，是用現在設好的字型建的（沒有設過就不記，照舊整張檢查）。"""
    fig._magic_font = None if _now is None else _kind(_now)


# ---------------------------------------------------------------------------------------------- 畫完之後
def _side(axis, near, far):
    """刻度線在哪一邊（直接看設定，不去建刻度物件：每建一個都要時間）。→ near、far、"both" 或 "none" """
    kw = getattr(axis, "_major_tick_kw", {})
    a, b = kw.get("tick1On", True), kw.get("tick2On", False)
    return "both" if a and b else near if a else far if b else "none"


def _own(axis):
    """分析自己指定過哪些顏色（刻度線、刻度的字、格線）→ 照它的。"""
    return {k for k in ("color", "labelcolor", "grid_color") if k in getattr(axis, "_major_tick_kw", {})}


def _first(ax):
    """分析畫完時原本的樣子（第一次套之前記下來，換回去才對）。"""
    o = ax.__dict__.get("_magic_look0")
    if o is None:
        leg = ax.get_legend()
        o = ax.__dict__["_magic_look0"] = dict(
            hidden={k for k, s in ax.spines.items() if not s.get_visible()}, x=_side(ax.xaxis, "bottom", "top"), y=_side(ax.yaxis, "left", "right"),
            own_x=_own(ax.xaxis), own_y=_own(ax.yaxis), lx=ax.xaxis.label.get_color(), ly=ax.yaxis.label.get_color(),
            frame=bool(leg is not None and leg.get_frame_on()))
    return o


def _twin(ax):
    try:
        return len(ax._twinned_axes.get_siblings(ax)) > 1
    except Exception:                                       # noqa: BLE001（很舊的 matplotlib）
        return False


def _ticks(axis, sp, own, far, grid, size):
    """一個軸的刻度、格線、刻度的字，一次設定完。far = {"top": 要不要} 或 {}（另一邊不動）。"""
    from matplotlib.ticker import NullLocator
    ink = {k: sp[v] for k, v in (("color", "mark"), ("labelcolor", "text")) if k not in own}
    if size is not None:
        ink["labelsize"] = size
    line = {} if not grid or "grid_color" in own else dict(grid_color=sp["grid"], grid_linewidth=0.8)
    axis.set_tick_params(which="major", direction=sp["tick"], length=sp["size"][0], width=sp["size"][1], gridOn=bool(grid), **line, **ink, **far)
    if not isinstance(axis.get_minor_locator(), NullLocator):       # 對數軸本來就有的、期刊加的小刻度
        axis.set_tick_params(which="minor", direction=sp["tick"], length=sp["mini"][0], width=sp["mini"][1], **ink, **far)


def _minor(axis, on):
    """期刊：線性的軸加小刻度（分析自己已經放了就不加）；換成別種時拿掉。"""
    from matplotlib.ticker import AutoLocator, AutoMinorLocator, NullLocator
    mine = getattr(axis, "_magic_minor", False)
    if on and not mine:
        if isinstance(axis.get_major_locator(), AutoLocator) and axis.get_scale() == "linear" and isinstance(axis.get_minor_locator(), NullLocator):
            axis.set_minor_locator(AutoMinorLocator(2))
            axis._magic_minor = True
    elif mine and not on:
        axis.set_minor_locator(NullLocator())
        axis._magic_minor = False


def dress(fig, look=None, grid=True, only=None, size=None):
    """把樣子套到畫好的圖上。回傳用了哪一種。only = 只套這幾個座標軸（AFM 頁只換下面那張剖面）；size = 刻度的字多大（不給 = 不動）。"""
    from .plotstyle import colorbar_axes
    look = norm(look)
    sp = _SPEC[look]
    bars = colorbar_axes(fig)
    base = {s["label"] for s in _SPEC.values()} | {"black", "k"}
    box = look == "期刊"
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
        lines = bool(grid) and not (twin and right and look != "經典")     # 左右兩個軸共用一張圖：右邊的不再畫一組格線（兩組疊在一起很亂）
        _minor(ax.xaxis, box)
        _minor(ax.yaxis, box)
        _ticks(ax.xaxis, sp, o["own_x"], {"top": box} if o["x"] == "bottom" else {}, lines, size)
        _ticks(ax.yaxis, sp, o["own_y"], {"right": box} if o["y"] == "left" and not twin else {}, lines, size)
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
        words(fig, look)
    return look


def _dots(ln, small):
    """線 + 點、而且點很密：點縮到和線差不多粗（資料、點數不變）。"""
    ms0 = getattr(ln, "_magic_ms0", None)
    if small and ms0 is None:
        if (str(ln.get_marker()) not in ("None", "none", "", " ") and str(ln.get_linestyle()) not in ("None", "none", "", " ")
                and len(ln.get_xdata(orig=False)) > DENSE):
            ln._magic_ms0 = ln.get_markersize()
            ln.set_markersize(min(ln._magic_ms0, max(1.4, ln.get_linewidth() * 1.15)))
    elif not small and ms0 is not None:
        ln.set_markersize(ms0)
        ln._magic_ms0 = None


# ---------------------------------------------------------------------------------------------- 字
def words(fig, look=None):
    """圖上的字換成這種樣子的字型；自己選過字型的（峰位標籤）不動。畫好之後又改了字（使用者打的軸標籤、換成英文）再叫一次。
    這張圖本來就是用這一組字型建的（mark）→ 只看可能有數學式的那幾個；不是 → 整張找一遍，之後就算是這一組的。"""
    from matplotlib.text import Text
    kind = _kind(norm(look))
    ready = getattr(fig, "_magic_font", None) == kind
    plain = _fonts_of(kind == "new"), "custom" if kind == "new" else "dejavusans"
    ours = {_fonts_of(True), _fonts_of(False), ("sans-serif",)}
    # findobj 只找得到現在用得到的刻度；以前多建的（之後刻度變多又會拿出來用）也要換，不然會有一兩個刻度是舊的字型
    spare = [] if ready else [t for ax in fig.axes for axis in (ax.xaxis, ax.yaxis) for k in (*axis.majorTicks, *axis.minorTicks)
                              for t in (k.label1, k.label2)]
    for t in _texts(fig) if ready else {*fig.findobj(Text), *spare}:
        s = t.get_text()
        fam, math = math_fonts(s, kind) if "$" in s else plain
        f = tuple(t.get_fontfamily())
        if f != fam and (f in ours or f == getattr(t, "_magic_fam", None)):
            t.set_fontfamily(list(fam))
            t._magic_fam = fam
        try:
            m = t.get_math_fontfamily()
            if m in ("dejavusans", "custom") and m != math:
                t.set_math_fontfamily(math)
        except (AttributeError, ValueError):                # 很舊的 matplotlib 沒有這個
            pass
    if not ready and _now is not None and _kind(_now) == kind:       # 之後加上去的字也會是這一組 → 下次不用整張找
        fig._magic_font = kind


def _texts(fig):
    """可能有數學字串的地方：標題、軸標籤、圖例、標註，和分析自己給的刻度文字（樣品名稱…）。一般的數字刻度不用看，也不去建它們。"""
    out = list(fig.texts) + [t for g in getattr(fig, "legends", []) for t in g.get_texts()]
    out.append(getattr(fig, "_suptitle", None))
    for ax in fig.axes:
        out += [ax.xaxis.label, ax.yaxis.label, ax.title, getattr(ax, "_left_title", None), getattr(ax, "_right_title", None), *ax.texts]
        leg = ax.get_legend()
        if leg is not None:
            out += [*leg.get_texts(), leg.get_title()]
        for axis in (ax.xaxis, ax.yaxis):
            if any("$" in str(s) for s in getattr(axis.get_major_formatter(), "seq", None) or ()):
                out += axis.get_ticklabels()
    return [t for t in out if t is not None]


def install_font_cache():
    """matplotlib 量每一個字之前，都把整串備援字型重新查一次路徑（22 個光譜的總表一張圖查 1100 次）→ 同樣的字型只查一次。
    字型清單變了（addfont）、用到通用名稱（sans-serif，會跟著 rcParams 變）就照原本的。重複呼叫沒有影響。"""
    from matplotlib import font_manager as FM
    cls = FM.FontManager
    orig = getattr(cls, "_find_fonts_by_props", None)
    if orig is None or getattr(orig, "_magic_cache", False):
        return False
    generic = {"serif", "sans-serif", "sans serif", "sans", "cursive", "fantasy", "monospace"}
    got = {}

    @functools.wraps(orig)
    def find(self, prop, *args, **kwargs):
        try:
            if args or kwargs or prop.get_file() is not None:
                return orig(self, prop, *args, **kwargs)
            fam = tuple(prop.get_family())
            key = (id(self), len(self.ttflist), fam, prop.get_slant(), prop.get_variant(), prop.get_weight(), prop.get_stretch())
            hit = got.get(key)
        except (AttributeError, TypeError):                 # 傳進來的不是 FontProperties、或這版的寫法不一樣
            return orig(self, prop, *args, **kwargs)
        if hit is None:
            hit = orig(self, prop)
            if not generic.intersection(str(f).lower() for f in fam):
                if len(got) > 200:
                    got.clear()
                got[key] = hit = tuple(hit)
        return list(hit)
    find._magic_cache = True
    cls._find_fonts_by_props = find
    return True
