"""圖上的字：同樣的字不要重排（v0.114.0）。畫出來每一個 pixel 都和 matplotlib 原本的一樣，只是快一點。

matplotlib 3.11 起每一段字都用 raqm／HarfBuzz 排版，一段 0.5～0.7 ms（Windows 上 Arial 比 DejaVu Sans 慢三成）：量大小排一次、每畫一次再排一次；
字型的高度也是每一段字都從字型檔重讀一遍，找字型的路徑也重查一遍。22 個光譜的總表一張圖有一百多段字，光這些就一百多 ms，
平移、縮放、改視窗大小時每次重畫又全部再來一次。→ 一樣的字、字型、大小只做一次，記著（有上限，不會一直長）。

用到 matplotlib 內部的函式 → 只在試過的版本（TESTED）、那幾個函式都在的時候才換；其他版本照原本的，結果一樣、只是慢一點。
新的 matplotlib 出來時：跑 tests/test_mpltext.py，過了再把版本加進 TESTED。
"""
from __future__ import annotations

import functools
import threading

TESTED = {(3, 11)}                  # 換掉 Agg 畫字的部分只在這些版本
_GENERIC = {"serif", "sans-serif", "sans serif", "sans", "cursive", "fantasy", "monospace"}
_on = {}
_was = []                           # 換掉之前的（類別, 名字, 原本的函式；None = 原本沒有）


class _Memo(dict):
    """記著算過的；滿了就整個清掉重來（很少發生：一張圖大約一百段字）。"""

    def __init__(self, most):
        super().__init__()
        self.most = most

    def put(self, key, value):
        if len(self) >= self.most:
            self.clear()
        self[key] = value
        return value


def install():
    """→ 換了哪幾樣（重複呼叫沒有影響）。"""
    if not _on:
        _on["fonts"] = _remember_fonts()
        _on["agg"] = _remember_agg()
    return dict(_on)


def uninstall():
    """換回 matplotlib 原本的（測試比對用）。"""
    while _was:
        cls, name, old = _was.pop()
        if old is None:
            delattr(cls, name)
        else:
            setattr(cls, name, old)
    _on.clear()


def _swap(cls, name, new):
    _was.append((cls, name, cls.__dict__.get(name)))
    setattr(cls, name, new)


def _remember_fonts():
    """量每一個字之前都把整串備援字型重新查一次路徑 → 同樣的字型只查一次。
    字型清單變了（addfont）就重查；用到通用名稱（sans-serif，會跟著 rcParams 變）照原本的。"""
    from matplotlib import font_manager as FM
    cls = FM.FontManager
    orig = getattr(cls, "_find_fonts_by_props", None)
    if orig is None:
        return False
    got = _Memo(300)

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
            hit = tuple(orig(self, prop))
            if not _GENERIC.intersection(str(f).lower() for f in fam):
                got.put(key, hit)
        return list(hit)
    _swap(cls, "_find_fonts_by_props", find)
    return True


def _remember_agg():
    import matplotlib as mpl
    from matplotlib import font_manager as FM
    from matplotlib.backends import backend_agg as BA
    from matplotlib.text import Text
    cls = BA.RendererAgg
    if tuple(getattr(mpl, "__version_info__", ())[:2]) not in TESTED or not all(hasattr(cls, k) for k in ("_prepare_font", "_draw_text_glyphs_and_boxes")) \
            or "_get_font_height_metrics" not in Text._get_layout.__code__.co_names or hasattr(cls, "_get_font_height_metrics"):
        return False
    measure0, draw0 = cls.get_text_width_height_descent, cls.draw_text
    sizes, laid = _Memo(2000), _Memo(600)                    # 一筆大約 0.3 KB、4 KB

    def fonts(prop):
        return tuple(FM.fontManager._find_fonts_by_props(prop))

    @functools.lru_cache(maxsize=256)
    def units(paths):
        """字型的高度（字型自己的單位）：和 Text._get_layout 裡的算法一樣，只是每種字型只讀一次檔。"""
        font = FM.get_font(list(paths))
        for name, up, down, gap in (("OS/2", "sTypoAscender", "sTypoDescender", "sTypoLineGap"), ("hhea", "ascent", "descent", "lineGap")):
            t = font.get_sfnt_table(name)
            if t is not None:
                return font.get_sfnt_table("head")["unitsPerEm"], t[up], -t[down], t[gap]
        return None

    def heights(self, prop):
        u = units(fonts(prop))
        if u is None:
            return None, None, None                         # Text._get_layout 會照原本的算
        scale = 1 / u[0] * prop.get_size_in_points() * self.dpi / 72
        return u[1] * scale, u[2] * scale, u[3] * scale

    @functools.wraps(measure0)
    def measure(self, s, prop, ismath):
        if ismath:                                          # 數學式：和 mathtext 的設定有關，照原本的（它自己有記）
            return measure0(self, s, prop, ismath)
        key = (s, fonts(prop), prop.get_size_in_points(), self.dpi, mpl.rcParams["text.hinting"], mpl.rcParams["text.kerning_factor"])
        return sizes.get(key) or sizes.put(key, measure0(self, s, prop, ismath))

    @functools.wraps(draw0)
    def draw_text(self, gc, x, y, s, prop, angle, ismath=False, mtext=None):
        feat = mtext.get_fontfeatures() if mtext is not None else None
        lang = mtext.get_language() if mtext is not None else None
        if ismath or feat or lang:
            return draw0(self, gc, x, y, s, prop, angle, ismath=ismath, mtext=mtext)
        size = prop.get_size_in_points()
        # 字型物件每條執行緒各自一份（matplotlib 也是這樣分），不能混用
        key = (threading.get_ident(), s, fonts(prop), size, self.dpi, mpl.rcParams["text.hinting"], mpl.rcParams["text.kerning_factor"])
        items = laid.get(key)
        if items is None:
            items = laid.put(key, [(i.ft_object, size, i.glyph_index, 0, 1, i.x, i.y)
                                   for i in self._prepare_font(prop)._layout(s, flags=BA.get_hinting_flag(), features=None, language=None)])
        self._draw_text_glyphs_and_boxes(gc, x, y, angle, items, [])
    _swap(cls, "_get_font_height_metrics", heights)
    _swap(cls, "get_text_width_height_descent", measure)
    _swap(cls, "draw_text", draw_text)
    return True
