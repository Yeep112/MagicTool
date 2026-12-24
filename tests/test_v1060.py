"""v0.106.0「薄膜」外觀：顏色是算出來的干涉色、字都看得清楚、自己畫的圖示、按鈕的字不受影響。"""
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_film_colour_physics():
    """沒有薄片 = 285 nm SiO₂ 的紫；薄的 hBN 是藍、再厚變黃（顯微鏡下看到的順序）。"""
    import colorsys

    import numpy as np
    from magic.core import film
    r = film.reflect(np.linspace(0, 400, 50))
    assert r.shape == (50, 61) and (r >= 0).all() and (r <= 1).all()
    # 沒有任何薄膜時 = Si 本身的反射率（550 nm 約 37%）
    assert abs(film.reflect(0.0, ox=0.0)[0][30] - 0.366) < 0.01
    hue = lambda d: colorsys.rgb_to_hsv(*film.rgb(d)[0])[0] * 360                    # noqa: E731
    assert 240 < hue(0) < 265 and 185 < hue(13) < 205 and 45 < hue(80) < 65


def test_page_colours_come_from_film_and_are_readable():
    from magic.core import film
    from magic.gui import theme as T
    from magic.gui.colors import contrast
    try:
        T.apply_theme("D")
        assert set(T.FILM_NM) == {"Samples", "Flake", "Etching", "AFM", "PPMS", "SQUID", "Raman"}
        mains = []
        for k, nm in T.FILM_NM.items():
            assert T.FILM[k] == film.hex_at(nm)
            a = T.page_accent(k, "#000000")
            mains.append(a["main"])
            assert contrast(a["main"], "#ffffff") >= 4.5, k
            assert contrast(a["text"], a["soft"]) >= 4.5, k
        assert len(set(mains)) == 7
        for bg in (T.CARD, T.BG, T.BTN):
            assert contrast(T.TEXT, bg) >= 7 and contrast(T.MUTED, bg) >= 4.5, bg
        assert contrast(T.HEADER_MUTED, T.HEADER) >= 4.5 and contrast(T.HEADER_SUB, T.HEADER) >= 4.5
        T.apply_theme("A")
        assert not T.FILM and T.page_accent("PPMS", "#2563eb")["main"] == "#2563eb", "其他外觀用原本的顏色"
    finally:
        T.apply_theme("B")


def test_every_analysis_has_its_own_picture():
    import magic.core.registry as R
    from magic.gui import icons as I
    R.load_analyses()
    names = {a.name for v in R.ANALYSES.values() for a in (v.values() if isinstance(v, dict) else v)}
    mine = {n for n in names if n in I.FEATURE}
    assert len(mine) >= 33
    assert set(I.FEATURE) <= names, "改了分析的名稱：icons.FEATURE 也要改"


def test_icons_draw_and_split():
    from magic.gui import icons as I
    for n in list(I.ACTIONS) + list(I.FEATURE):
        m = I.mask(n, 16)
        assert m.size == (16, 16) and m.getbbox() is not None, n
    assert set(I.GLYPH.values()) <= set(I.ACTIONS)
    assert I.split("⇩ 存圖") == ("save", "存圖") and I.split("＋新增") == ("plus", "新增") and I.split("⚙") == ("gear", "")
    assert I.split("存圖") == ("", "存圖") and I.split("") == ("", "") and I.split("→②") == ("", "→②")
    assert I.mask("沒有這個", 16) is None


def test_rounded_corners():
    from magic.gui import skin as K
    im = K.pil_rr(40, 26, 7, "#112233", "#ff0000")
    assert im.getpixel((0, 0))[3] == 0 and im.getpixel((20, 13)) == (17, 34, 51, 255) and im.getpixel((20, 0)) == (255, 0, 0, 255)
    assert K.pil_rr(3, 3, 9, "#112233").size == (3, 3)                                     # 比圓角還小也不會壞


def test_help_card_pictures_all_draw():
    """說明卡片的小圖：以前畫錯會被吃掉（「自訂公式擬合」只剩座標軸）。"""
    tk = pytest.importorskip("tkinter")
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("沒有畫面")
    from magic.gui import help_cards as H
    from magic.gui import help_art as HA
    try:
        for k, (_t, cards) in H.HELP.items():
            for n, _text, draw in cards:
                c = tk.Canvas(r, width=220, height=110)
                HA.paint(c, draw, "#0c7ea2")
                assert c.find_all(), (k, n)
                c.destroy()
    finally:
        r.destroy()


def test_art_files():
    """首頁大圖、圖示：檔案在、不大（介面要輕）。"""
    from PIL import Image
    p = os.path.join(ROOT, "assets", "hero.jpg")
    assert os.path.getsize(p) < 120_000
    with Image.open(p) as im:
        assert im.size[0] >= 2000
    from magic.gui import art
    for n in art.PICS:
        assert art.card(n, 300, 180, 100, 12, "#3fc6ca", "#ffffff", "#dddddd").size == (300, 180)
    assert art.hero(900, 200).size == (900, 200) and art.hero(500, 400).size == (500, 400)


def test_no_new_raw_search_glyph():
    """搜尋框前面的放大鏡用 skin.icon_label，不要再寫符號字。"""
    bad = []
    d = os.path.join(ROOT, "magic", "gui")
    for f in os.listdir(d):
        if f.endswith(".py") and re.search(r'tk\.Label\([^)]*text="⌕"', open(os.path.join(d, f), encoding="utf-8").read()):
            bad.append(f)
    assert not bad, bad
