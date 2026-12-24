"""說明卡片的小圖（v0.107.0 全部重畫）：每張一個 draw(c, w, h, a)，畫在 220×110 的格子上，c = help_art.Ink，a = 那一頁的主色。

畫法照 help_art.py 開頭的說明。原則：一張圖只講一件事；重點用一個小標籤（pill）；字不壓在線上。
"""
from __future__ import annotations

import math

from ..core import film
from . import theme as T
from .help_art import FLAKE, GOLD, GREY, INK, LIGHT, RED, SUB, mix

HBN, THICK, THIN = film.hex_at(45), film.hex_at(80), film.hex_at(6)
GREEN, AMBER = "#1f9d61", "#e08a1e"


def F(n=8, bold=False):
    return T.font_exact(n, "bold" if bold else "normal")


def _t(c, x, y, s, n=8, bold=False, fill=INK, anchor="center"):
    c.create_text(x, y, text=s, font=F(n, bold), fill=fill, anchor=anchor)


def _arrow(c, x0, y0, x1, y1, fill=INK, width=2):
    c.create_line(x0, y0, x1, y1, arrow="last", fill=fill, width=width)


def _marker(c, x, y, r=7, cross=False):
    """金的十字 marker。"""
    k = r * .36
    c.create_polygon(x - k, y - r, x + k, y - r, x + k, y - k, x + r, y - k, x + r, y + k, x + k, y + k, x + k, y + r, x - k, y + r,
                     x - k, y + k, x - r, y + k, x - r, y - k, x - k, y - k, fill=GOLD, outline="")
    if cross:
        c.create_line(x - r - 4, y, x + r + 4, y, fill=RED, width=1.2)
        c.create_line(x, y - r - 4, x, y + r + 4, fill=RED, width=1.2)


def _axes(c, w, h, xl="", yl="", x=8, top=16):
    """白紙＋座標軸；回傳 (x0, y0, x1, y1) 畫圖的範圍。x = 白紙的左邊。"""
    c.panel(x, 6, w - 8, h - 6)
    x0, y0, x1, y1 = x + 20, top, w - 18, h - 23
    for k in (1, 2):
        c.create_line(x0, y1 + (y0 - y1) * k / 3, x1, y1 + (y0 - y1) * k / 3, fill="#efedf5", width=1)
    c.create_line(x0, y0 - 2, x0, y1, x1, y1, fill=LIGHT, width=1.3)
    if xl:
        _t(c, x1, y1 + 8, xl, 7, fill=GREY, anchor="e")
    if yl:
        _t(c, x0 - 4, y0 + 2, yl, 7, fill=GREY, anchor="e")
    return x0, y0, x1, y1


def _at(box, u, v):
    x0, y0, x1, y1 = box
    return x0 + u * (x1 - x0), y1 - v * (y1 - y0)


def _curve(c, box, f, n=60, fill=INK, area=False, u0=0.0, u1=1.0, **kw):
    pts = [_at(box, u0 + (u1 - u0) * i / n, f(u0 + (u1 - u0) * i / n)) for i in range(n + 1)]
    if area:
        c.area(pts, box[3], fill)
    c.create_line(pts, width=kw.pop("width", 2.2), fill=fill, **kw)
    return pts


def _peak(u, m, s, h=1.0):
    return h / (1 + ((u - m) / s) ** 2)


def _step(u, m, s):
    return 1 / (1 + math.exp(-max(-60, min(60, (u - m) / s))))


def _rows(c, x0, x1, y, n, a, on=0, hh=14, gap=5):
    for i in range(n):
        yy = y + i * (hh + gap)
        c.rrect(x0, yy, x1, yy + hh, a if i == on else "#ffffff", "" if i == on else mix(a, "#ffffff", .75), 4, 1)
        c.rrect(x0 + 6, yy + hh / 2 - 1.5, x0 + (x1 - x0) * (.62 if i % 2 else .78), yy + hh / 2 + 1.5, "#ffffff" if i == on else "#dcd8e8", "", 1.5)


def _doc(c, x, y, ext, color, ww=40, hh=50):
    """一個檔案：折角＋副檔名。"""
    c.panel(x, y, x + ww, y + hh, r=4)
    c.create_polygon(x + ww - 12, y, x + ww, y + 12, x + ww - 12, y + 12, fill=mix(color, "#ffffff", .55), outline="")
    c.rrect(x + 4, y + hh - 21, x + ww - 4, y + hh - 6, color, "", 3)
    _t(c, x + ww / 2, y + hh - 13.5, ext, 7, True, "#ffffff")


def _window(c, x0, y0, x1, y1, color):
    """一個程式視窗：標題列＋三個點。"""
    c.panel(x0, y0, x1, y1, r=6)
    c.rrect(x0, y0, x1, y0 + 14, color, "", 6)
    c.create_rectangle(x0, y0 + 8, x1, y0 + 14, fill=color, outline="")
    for i in range(3):
        c.create_oval(x0 + 6 + i * 7, y0 + 5, x0 + 10 + i * 7, y0 + 9, fill=mix(color, "#ffffff", .6), outline="")


def _blob(cx, cy, rx, ry, seed=0, n=7):
    """不規則的 flake 外形（固定的，不是隨機）。"""
    k = ((1.0, .84, 1.06, .9, 1.04, .82, .98), (.9, 1.05, .86, 1.0, .88, 1.06, .92), (1.02, .92, .84, 1.05, .95, .86, 1.0))[seed % 3]
    return [(cx + rx * k[i % 7] * math.cos(2 * math.pi * i / n + .4 + seed), cy + ry * k[i % 7] * math.sin(2 * math.pi * i / n + .4 + seed)) for i in range(n)]


# ------------------------------------------------------------------------------------------------ Flake 定位
def _chip(c, w, h, a):
    c.panel(16, 8, w - 16, h - 8, outline=mix(a, "#ffffff", .3), r=5)
    cx, cy = w / 2 + 8, h / 2 - 2
    for i in range(-2, 3):
        for j in range(-1, 2):
            _marker(c, cx + i * 20, cy + j * 20, 4)
    c.create_rectangle(cx - 12, cy - 12, cx + 12, cy + 12, outline=a, dash=(4, 3), width=1.6)
    _t(c, cx + 52, cy - 32, "樣品", 8, True, a)
    c.create_line(16, h - 8, cx - 14, cy + 9, fill=RED, width=1.5, dash=(4, 3), arrow="last")
    c.dot(16, h - 8, 4.5, RED)
    c.pill(72, h - 15, "左下角＝原點", RED, 7, 72, 14)


def _photo3(c, w, h, a):
    c.photo(0, 0, w, h, r=0)
    c.flake(_blob(w * .52, h * .52, 34, 24))
    for k, (x, y) in enumerate(((34, 26), (w - 36, 26), (34, h - 26)), 1):
        _marker(c, x, y, 7, True)
        c.pill(x + 17, y - 9, str(k), RED, 7, 13, 13)
    c.pill(w - 44, h - 20, "x, y（µm）", INK, 7)


def _loupe(c, w, h, a):
    c.photo(0, 0, w, h, r=0)
    _marker(c, 52, 48, 7)
    c.create_line(60, 50, 104, 54, fill="#ffffff", width=1.4, dash=(3, 3))
    c.shade(lambda d: d.ellipse([v * c.s for v in (108, 10, 198, 100)], fill=255), .4, 3)
    c.create_oval(108, 10, 198, 100, fill=film.hex_at(3), outline="#ffffff", width=3)
    _marker(c, 150, 57, 30)
    c.create_line(112, 55, 194, 55, fill=RED, width=1.3)
    c.create_line(153, 14, 153, 96, fill=RED, width=1.3)
    c.pill(178, 84, "×8", INK, 8)


def _trace(c, w, h, a):
    c.photo(0, 0, w, h, r=0)
    pts = [(50, 34), (112, 20), (146, 56), (100, 84), (46, 68)]
    c.flake(pts, FLAKE, "#ffffff", 2)
    for x, y in pts:
        c.create_rectangle(x - 3.6, y - 3.6, x + 3.6, y + 3.6, fill="#ffffff", outline=INK, width=1.3)
    c.flake(_blob(184, 32, 13, 10, 1), "#f28a9b")
    c.pill(178, 58, "外面的", RED, 7)
    c.pill(100, 51, "目標", INK, 8)


def _contacts(c, w, h, a):
    c.photo(0, 0, w, h, r=0)
    c.flake([(42, 58), (170, 50), (180, 84), (50, 92)], FLAKE)
    for i in range(5):
        x = 62 + i * 25
        c.create_polygon(x - 5, 26, x + 5, 26, x + 5, 68 - i * 1.4, x - 5, 68 - i * 1.4, fill=GOLD, outline="")
        if i:
            c.create_line(x - 19, 34, x - 6, 34, fill="#ffffff", width=1.2, arrow="both")
    c.pill(w / 2, 13, "等寬・等距", INK, 8)


def _route(c, w, h, a):
    c.photo(0, 0, w, h, r=0)
    c.flake(_blob(66, 82, 30, 16), FLAKE)
    c.create_line(82, 78, 82, 58, 100, 44, 140, 44, 166, 26, fill=GOLD, width=6)
    c.create_rectangle(162, 10, 200, 40, fill=GOLD, outline="")
    c.flake(_blob(112, 72, 13, 11, 1), "#f28a9b")
    c.create_oval(92, 53, 132, 91, outline="#ffffff", dash=(4, 3), width=1.6)
    c.pill(154, 80, "自動避開", RED, 7)
    c.pill(181, 52, "接到墊片", INK, 7)


def _height3d(c, w, h, a):
    """斜看的一塊樣品、上面一片 flake、高度平面、Z 比例尺。"""
    def p(x, y, z=0.0):
        return 22 + 104 * x + 46 * y, 86 - 26 * y - 62 * z
    side = [p(0, 0), p(1, 0), p(1, 0, -.12), p(0, 0, -.12)]
    c.create_polygon(side, fill=mix(SUB, "#000000", .45), outline="")
    c.create_polygon([p(1, 0), p(1, 1), p(1, 1, -.12), p(1, 0, -.12)], fill=mix(SUB, "#000000", .55), outline="")
    c.create_polygon([p(0, 0), p(1, 0), p(1, 1), p(0, 1)], fill=SUB, outline="")
    f = ((.22, .2), (.74, .2), (.74, .74), (.22, .74))
    z = .42
    c.create_polygon([p(.22, .2), p(.74, .2), p(.74, .2, z), p(.22, .2, z)], fill=mix(FLAKE, "#000000", .30), outline="")
    c.create_polygon([p(.74, .2), p(.74, .74), p(.74, .74, z), p(.74, .2, z)], fill=mix(FLAKE, "#000000", .42), outline="")
    c.create_polygon([p(x, y, z) for x, y in f], fill=mix(FLAKE, "#ffffff", .25), outline="")
    c.create_line(*[v for q in (p(1.09, 1), p(1.09, 1, z)) for v in q], fill=RED, width=1.8, arrow="both")
    c.pill(p(1.09, 1)[0], p(0, 1, z)[1] - 12, "20 nm", RED, 7, 42, 14)
    c.pill(44, 18, "↻ 拖曳旋轉", a, 7, 66)


def _mkerr(c, w, h, a):
    """marker 誤差箭頭（放大）：綠 / 橘 / 紅。"""
    c.photo(0, 0, w, h, r=0)
    for x, y, dx, dy, col in ((40, 32, 15, -9, "#a8ffcb"), (104, 28, -13, 13, "#a8ffcb"), (170, 34, 23, 16, "#ffd08a"),
                              (56, 76, 12, 13, "#a8ffcb"), (120, 78, 42, -22, "#ff9fae")):
        _marker(c, x, y, 8)
        c.create_line(x, y, x + dx, y + dy, fill=col, width=2.4, arrow="last")
    c.create_oval(105, 63, 135, 93, outline="#ffffff", width=1.6)
    c.pill(184, 88, "放大 ×50", INK, 7)


def _avoid(c, w, h, a):
    """要避開的東西分級：近的紅、中間橘、太遠灰色。"""
    c.photo(0, 0, w, h, r=0)
    c.create_oval(48, 14, 152, 100, outline="#ffffff", dash=(4, 4), width=1.4)
    c.flake(_blob(100, 58, 19, 15), FLAKE)
    for x, y, r, col, s, lx in ((134, 36, 9, RED, "必須避開", 180), (58, 78, 8, AMBER, "盡量避開", 34)):
        c.create_oval(x - r * .5, y - r * .5, x + r * .5, y + r * .5, fill="#e9e4f6", outline="")
        c.create_oval(x - r, y - r, x + r, y + r, outline=mix(col, "#ffffff", .25), width=2.2)
        c.pill(lx, y + (2 if col == RED else 17), s, col, 7)
    c.create_oval(190, 82, 198, 90, fill="#a99fd0", outline="")
    _t(c, 183, 86, "太遠", 7, fill="#ffffff", anchor="e")


def _files(c, w, h, a):
    for i, (t, col) in enumerate((("DXF", "#3c6fd8"), ("GDS", "#8a4fd0"), ("CSV", GREEN))):
        _doc(c, 14 + i * 40, 20 + (i % 2) * 8, t, col, 36, 48)
    _arrow(c, 138, 50, 156, 50)
    c.pill(186, 40, "KLayout", INK, 7)
    c.pill(186, 62, "樣品頁", a, 7, 48)
    _t(c, 72, 92, "也會自動暫存", 7, fill=GREY)


def _zoom(c, w, h, a):
    """Ctrl + 滾輪：以滑鼠指的地方放大。"""
    c.photo(8, 10, 92, h - 10)
    c.flake(_blob(50, 52, 24, 19), FLAKE)
    c.create_rectangle(38, 40, 58, 58, outline="#ffffff", width=1.6)
    _arrow(c, 96, 55, 118, 55, a, 2.4)
    c.photo(122, 10, w - 8, h - 10)
    c.flake([(124, 40), (166, 14), (208, 34), (208, 88), (170, 97), (130, 88)], FLAKE)
    c.pill(167, 55, "Ctrl＋滾輪", INK, 8)


def _layers(c, w, h, a):
    """整層 Boolean：兩塊重疊的地方。"""
    c.panel(8, 6, w - 8, h - 6)
    for k, (x, lab) in enumerate(((16, "OR"), (84, "AND"), (152, "NOT"))):
        A, B = (x, 22, x + 34, 60), (x + 18, 38, x + 52, 76)
        on, off = mix(a, "#ffffff", .15), mix(a, "#ffffff", .86)
        c.create_rectangle(*A, fill=on if k != 1 else off, outline="")
        c.create_rectangle(*B, fill=on if k == 0 else off, outline="")
        if k == 1:
            c.create_rectangle(x + 18, 38, x + 34, 60, fill=on, outline="")
        for q in (A, B):
            c.rrect(*q, "", a, 5, 1.3)
        _t(c, x + 26, 88, lab, 8, True)


def _stairs(c, w, h, a):
    """台階 → 層數。"""
    box = _axes(c, w, h, "距離", "")
    _curve(c, box, lambda u: .12 + .62 * _step(u, .42, .028), fill=a, area=True)
    x, y0 = _at(box, .62, .12)
    _x, y1 = _at(box, .62, .74)
    c.create_line(x, y0, x, y1, arrow="both", fill=RED, width=1.6)
    c.pill(x - 46, 30, "3.4 nm ≈ 10 層", RED, 7, 78)


def _omthick(c, w, h, a):
    """OM 對比 → 厚度（用實驗室自己 AFM 量過的校正點）。"""
    c.photo(8, 8, 96, h - 8)
    for i, nm in enumerate((8, 24, 60)):
        c.flake(_blob(28 + i * 24, 40 + (i % 2) * 24, 13, 13, i), film.hex_at(nm))
    _arrow(c, 100, 55, 114, 55)
    box = _axes(c, w, h, "厚度 nm", "", x=118)
    pts = [_at(box, u, v) for u, v in ((.08, .15), (.36, .48), (.64, .62), (.95, .92))]
    c.create_line(pts, fill=a, width=2)
    for x, y in pts:
        c.dot(x, y, 3.2)


def _drc(c, w, h, a):
    """設計規則檢查：太細、太近、碰到外面的 flake。"""
    c.panel(8, 6, w - 8, h - 6)
    for x in (30, 48):
        c.create_rectangle(x, 14, x + 13, 74, fill=GOLD, outline="")
    c.create_oval(36, 32, 55, 56, outline=RED, width=2.2)
    c.create_rectangle(108, 14, 112, 74, fill=GOLD, outline="")
    c.create_oval(99, 32, 121, 56, outline=RED, width=2.2)
    c.flake(_blob(176, 48, 18, 15, 1), "#f28a9b")
    c.create_rectangle(166, 14, 176, 50, fill=GOLD, outline="")
    c.create_oval(162, 32, 184, 56, outline=RED, width=2.2)
    for x, s in ((45, "太近"), (110, "太細"), (174, "碰到")):
        c.pill(x, 88, s, RED, 7)


def _stitch(c, w, h, a):
    """拼接：幾張重疊的照片 → 一張。"""
    for k, (x, y) in enumerate(((10, 12), (56, 8), (14, 54), (60, 50))):
        c.photo(x, y, x + 52, y + 42, mix(SUB, "#ffffff", .04 * k), 4)
        c.rrect(x, y, x + 52, y + 42, "", "#ffffff", 4, 1.4)
        c.pill(x + 11, y + 10, str(k + 1), INK, 7, 14, 14)
    _arrow(c, 120, 52, 138, 52)
    c.photo(144, 12, w - 10, h - 12)
    c.flake(_blob(177, 55, 24, 26), FLAKE)


def _boxfind(c, w, h, a):
    """框選找 flake：框 → 自動描好、標厚度。"""
    c.photo(0, 0, w, h, r=0)
    c.create_rectangle(20, 14, w - 24, h - 14, outline="#ffffff", width=2, dash=(6, 4))
    c.flake(_blob(72, 54, 34, 26), film.hex_at(9), "#ffffff", 2)
    c.flake(_blob(152, 54, 26, 21, 1), film.hex_at(25))
    c.pill(72, 54, "9 nm ✓", GREEN, 8, 52)
    c.pill(152, 54, "25 nm", INK, 7)


def _vertex(c, w, h, a):
    """編輯邊框：拖頂點、雙擊邊加點、Delete 刪點。"""
    c.photo(0, 0, w, h, r=0)
    pts = [(48, 34), (112, 22), (152, 56), (104, 88), (42, 72)]
    c.flake(pts, FLAKE, "#ffffff", 2)
    for x, y in pts:
        c.create_rectangle(x - 4, y - 4, x + 4, y + 4, fill="#ffffff", outline=INK, width=1.3)
    c.create_rectangle(146, 50, 158, 62, fill=AMBER, outline="#ffffff", width=1.6)
    _arrow(c, 162, 56, 184, 48, "#ffffff", 2)
    c.pill(190, 32, "拖", AMBER, 8, 24)
    c.create_oval(76, 24, 84, 32, fill=a, outline="#ffffff", width=1.4)
    c.pill(62, 13, "雙擊邊＝加點", INK, 7, 72)
    c.pill(178, 96, "Delete＝刪點", INK, 7, 72)


def _mapoverlay(c, w, h, a):
    """Raman 分布圖疊在 OM 照片上、flake 當區域。"""
    c.photo(0, 0, w, h, r=0)
    cols = ("#440154", "#3b528b", "#21918c", "#5ec962", "#fde725")
    fl = _blob(82, 54, 44, 32)
    for i in range(9):
        for j in range(6):
            v = math.exp(-((i - 4) / 2.8) ** 2 - ((j - 2.5) / 2.0) ** 2)
            x, y = 20 + i * 14, 13 + j * 14
            c.create_rectangle(x, y, x + 13.4, y + 13.4, fill=cols[min(4, int(v * 5))], outline="", stipple="gray50")
    c.create_line(fl + [fl[0]], fill="#ffffff", width=2.2)
    _arrow(c, 128, 46, 152, 38, "#ffffff")
    c.panel(154, 14, 212, 58, r=5)
    _curve(c, (160, 20, 206, 52), lambda u: .06 + _peak(u, .4, .06, .85) + _peak(u, .75, .05, .4), fill=a, width=1.8)
    _t(c, 183, 72, "這片的平均", 7, True, "#ffffff")


# ------------------------------------------------------------------------------------------------ 共用
def _features(c, w, h, a):
    """上面一排選單，點開一層。"""
    c.panel(8, 8, w - 8, h - 8)
    c.rrect(8, 8, w - 8, 26, mix(a, "#ffffff", .86), "", 6)
    for i, t in enumerate(("檔案", "編輯", "顯示", "繪圖", "電極")):
        if i == 3:
            c.rrect(23 + i * 37, 11, 57 + i * 37, 24, a, "", 4)
        _t(c, 40 + i * 37 - 0, 17.5, t, 7, i == 3, "#ffffff" if i == 3 else INK)
    c.panel(110, 30, 190, 98, r=5)
    for i, t in enumerate(("矩形", "多邊形", "路徑")):
        if i == 1:
            c.rrect(114, 54, 186, 73, mix(a, "#ffffff", .84), "", 4)
        _t(c, 122, 43 + i * 20, t, 8, i == 1, a if i == 1 else INK, "w")
        _t(c, 180, 43 + i * 20, "RPL"[i], 7, fill=GREY, anchor="e")
    c.create_rectangle(28, 42, 62, 66, outline=LIGHT, width=1.4, dash=(3, 3))
    c.flake(_blob(66, 76, 20, 13), FLAKE)


def _list_pick(c, w, h, a):
    _rows(c, 12, 92, 16, 4, a, 1, 15, 5)
    _arrow(c, 98, 52, 114, 52)
    box = _axes(c, w, h, "", "", x=118)
    _curve(c, box, lambda u: .08 + .8 * u ** 1.8, fill=a, area=True)


def _export(c, w, h, a):
    box = _axes(c, 112, h)
    _curve(c, box, lambda u: .1 + .8 * u ** .5, fill=a, area=True)
    for i, (k, t) in enumerate((("Ctrl＋S", "存圖"), ("Ctrl＋E", "匯出數據"))):
        y = 36 + i * 34
        c.panel(122, y - 12, 170, y + 12, r=5)
        _t(c, 146, y, k, 7, True)
        _t(c, 176, y, t, 7, fill=INK, anchor="w")


def _curve_fit_card(c, w, h, a):
    """點 + 擬合曲線 + 下面的殘差。"""
    c.panel(8, 6, w - 8, h - 6)
    box = (24, 14, w - 18, 72)
    c.create_line(24, 12, 24, 74, w - 16, 74, fill=LIGHT, width=1.3)
    _curve(c, box, lambda u: .06 + .88 * u * u, fill=RED, width=2)
    for k in range(13):
        u = k / 12
        c.dot(*_at(box, u, .06 + .88 * u * u + (.05 if k % 3 == 0 else -.04)), 2.8)
    c.create_line(24, 90, w - 16, 90, fill=LIGHT, width=1.2)
    for k in range(13):
        x = 24 + (w - 42) * k / 12
        c.create_line(x, 90, x, 90 + 6 * math.sin(k * 1.7), fill=mix(a, "#ffffff", .3), width=2.4)
    c.pill(76, 24, "y = R0 + A·T²", a, 8, 84)


def _bigphoto(c, w, h, a):
    """匯出：某一步只放一張大照片。"""
    c.panel(8, 6, w - 8, h - 6)
    c.pill(38, 18, "03 轉移", a, 7, 46, 14)
    c.photo(16, 30, 142, h - 14, r=4)
    c.flake(_blob(80, 62, 32, 24), FLAKE)
    for i in range(4):
        c.rrect(152, 34 + i * 14, 152 + (50, 42, 48, 30)[i], 38 + i * 14, "#dcd8e8", "", 2)


def _hints(c, w, h, a):
    """找不到功能：提示列、滑鼠停在按鈕上、F1 搜尋。"""
    c.panel(8, 8, w - 8, 32)
    c.pill(38, 20, "第 2 / 3 步", a, 7, 52, 15)
    _t(c, 70, 20, "下一步：選檔案", 7, anchor="w")
    c.pill(190, 20, "F1", INK, 7, 24, 15)
    c.rrect(18, 48, 78, 70, a, "", 6)
    _t(c, 48, 59, "繪圖", 9, True, "#ffffff")
    c.create_polygon(66, 62, 66, 78, 70, 74.5, 73, 80, 76, 78.6, 73, 73, 78, 72.6, fill=INK, outline="#ffffff", width=1)
    c.rrect(84, 70, w - 12, 96, INK, "", 6)
    _t(c, 94, 83, "用勾選的檔案畫圖", 8, fill="#ffffff", anchor="w")


def _ai(c, w, h, a):
    """AI 連線：Magic Tool 的視窗 ⇄ AI 程式；隨時可以停。"""
    _window(c, 10, 10, 122, h - 10, a)
    _curve(c, (20, 32, 112, 72), lambda u: .1 + .8 * _step(u, .5, .08), fill=a, area=True)
    c.pill(66, 86, "■ 停止 AI", RED, 7, 56, 15)
    c.create_line(128, 48, 150, 48, fill=INK, width=2, arrow="last")
    c.create_line(150, 62, 128, 62, fill=INK, width=2, arrow="last")
    c.panel(156, 22, 210, 78, r=14)
    c.rrect(166, 34, 200, 58, INK, "", 8)                  # 對話框：不畫哪一家 AI 的商標
    c.create_polygon(174, 56, 184, 56, 173, 66, fill=INK, outline="")
    for k in range(3):
        c.create_oval(173 + k * 8, 44, 177 + k * 8, 48, fill="#ffffff", outline="")
    _t(c, 183, 90, "AI 程式", 8, True)


def _notes(c, w, h, a):
    """分析筆記：自己寫的和 AI 寫的分開標。"""
    c.panel(12, 8, w - 12, h - 8)
    _t(c, 24, 21, "Magic Tool 筆記.md", 8, True, anchor="w")
    c.create_line(24, 32, w - 24, 32, fill="#e4e1ee", width=1.2)
    for i, (who, col, txt) in enumerate((("我", a, "Tc 用 10–90%"), ("AI", "#8a4fd0", "範圍改成 2–11 K"))):
        y = 50 + i * 28
        c.pill(39, y, who, col, 8, 30)
        c.rrect(60, y - 10, w - 24, y + 10, mix(col, "#ffffff", .9), "", 5)
        _t(c, 69, y, txt, 8, anchor="w")


def _journal(c, w, h, a):
    """期刊尺寸：89 / 120 / 183 mm 三種寬度。"""
    for i, (mm, lab) in enumerate(((183, "雙欄 183 mm"), (120, "1.5 欄 120"), (89, "單欄 89"))):
        y, ww = 12 + i * 30, 196 * mm / 183
        c.panel(12, y, 12 + ww, y + 24, r=5, outline=a if i == 2 else "")
        _curve(c, (18, y + 4, 12 + ww * .42, y + 20), lambda u: .1 + .8 * _step(u, .5, .07), fill=a, width=1.6)
        _t(c, 12 + ww - 8, y + 12, lab, 7, True, anchor="e")
    _t(c, 208, 76, "字 7 pt", 7, fill=GREY, anchor="e")
    _t(c, 208, 90, "600 dpi", 7, fill=GREY, anchor="e")


def _repro(c, w, h, a):
    """result.json → 同一張圖。"""
    _doc(c, 14, 16, "JSON", INK, 58, 76)
    for i in range(4):
        c.rrect(22, 28 + i * 9, 22 + (28, 38, 24, 34)[i], 31 + i * 9, "#dcd8e8" if i % 2 else mix(a, "#ffffff", .5), "", 1.5)
    _arrow(c, 80, 54, 102, 54, a, 2.4)
    _t(c, 91, 40, "重現", 7, True, a)
    box = _axes(c, w, h, x=108)
    _curve(c, box, lambda u: .1 + .8 * _step(u, .45, .07), fill=a, area=True)


def _palette(c, w, h, a):
    """色盲友善配色。"""
    cols = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9")
    box = _axes(c, 130, h)
    for i, col in enumerate(cols):
        _curve(c, box, lambda u, i=i: .08 + .13 * i + .22 * _step(u, .3 + .05 * i, .08), fill=col, width=2.2)
    for i, col in enumerate(cols):
        x, y = 146 + (i % 3) * 22, 24 + (i // 3) * 22
        c.create_rectangle(x, y, x + 17, y + 17, fill=col, outline="")
    _t(c, 176, 82, "Okabe–Ito", 8, True)


# ------------------------------------------------------------------------------------------------ AFM
HOT = ("#1b0a07", "#4a1508", "#7f2608", "#b3400a", "#dc6a14", "#f39a2b", "#fbc85a", "#fdeeb8")


def _afmimg(c, x0, y0, x1, y1, pts=None):
    c.photo(x0, y0, x1, y1, "#6a2109", 5)
    if pts:
        c.create_polygon(pts, fill="#f6b03c", outline="")
        cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        c.create_polygon([(cx + (x - cx) * .7, cy + (y - cy) * .7) for x, y in pts], fill="#fbc665", outline="")


def _afm_open(c, w, h, a):
    for i in range(3):
        x, y = 14 + i * 12, 12 + i * 9
        _afmimg(c, x, y, x + 58, y + 58, _blob(x + 29, y + 29, 17, 15, i))
        c.rrect(x, y, x + 58, y + 58, "", "#ffffff", 5, 1.4)
    c.panel(112, 24, w - 10, 48, r=5)
    _t(c, 161, 36, "202_261014", 9, True)
    for x, s in ((137, "樣品"), (180, "日期")):
        c.create_line(x, 62, x, 51, fill=a, width=1.6, arrow="last")
        c.pill(x, 72, s, a, 7)


def _afm_level(c, w, h, a):
    for x, f, s, col in ((8, True, "量到的", LIGHT), (120, False, "校正後", a)):
        c.panel(x, 8, x + 92, 82)
        def g(u, f=f):
            return (.62 - .42 * u if f else .2) + (.34 if .35 < u < .68 else 0) + (.05 if f else .015) * math.sin(u * 47)
        _curve(c, (x + 10, 16, x + 82, 74), g, fill=GREY if f else a, n=90, area=not f, width=2)
        _t(c, x + 46, 95, s, 8, True, GREY if f else a)
    _arrow(c, 102, 45, 117, 45)


def _afm_profile(c, w, h, a):
    _afmimg(c, 10, 10, 96, h - 10, [(32, 32), (76, 28), (80, 76), (34, 80)])
    c.create_line(16, 55, 90, 55, fill="#5fe3f2", width=2.6)
    c.dot(16, 55, 3.4, "#17b3c9")
    c.dot(90, 55, 3.4, "#17b3c9")
    box = _axes(c, w, h, x=104)
    _curve(c, box, lambda u: .1 + .62 * (_step(u, .28, .02) - _step(u, .76, .02)), n=100, fill=a, area=True)
    x, y0 = _at(box, .52, .1)
    y1 = _at(box, .52, .72)[1]
    c.create_line(x, y0, x, y1, arrow="both", fill=RED, width=1.6)
    c.pill(x, 20, "台階", RED, 7, 32, 14)


def _afm_hist(c, w, h, a):
    c.panel(8, 6, w - 8, h - 6)
    for i in range(32):
        v = 50 * math.exp(-((i - 8) / 2.6) ** 2) + 34 * math.exp(-((i - 23) / 2.2) ** 2)
        x = 20 + i * 5.7
        if v > .8:
            c.create_rectangle(x, 94 - v, x + 4.6, 94, fill=LIGHT if i < 16 else a, outline="")
    c.create_line(16, 95, w - 16, 95, fill=LIGHT, width=1.3)
    c.create_line(68, 36, 153, 36, arrow="both", fill=RED, width=1.8)
    c.pill(110, 24, "厚度", RED, 8)
    _t(c, 38, 60, "基板", 7, fill=GREY)
    _t(c, 186, 66, "flake", 7, True, a)


def _afm_write(c, w, h, a):
    _afmimg(c, 10, 24, 72, 86, _blob(41, 55, 19, 16))
    c.pill(41, 55, "23 nm", INK, 7)
    for i, (y, t, col) in enumerate(((32, "樣品 202", "#d0338f"), (78, "蝕刻精靈", "#7a4fd0"))):
        c.create_line(78, 55, 112, y, fill=INK, width=1.9, arrow="last")
        c.panel(118, y - 17, w - 10, y + 17, r=6)
        c.create_oval(128, y - 4, 136, y + 4, fill=col, outline="")
        _t(c, 144, y, t, 8, True, anchor="w")


def _paper(c, w, h, a):
    """論文用圖：比例尺、色條、pt 字。"""
    _afmimg(c, 10, 8, 126, h - 8, _blob(62, 48, 34, 26))
    c.create_line(84, 90, 114, 90, fill="#ffffff", width=3.4)
    _t(c, 99, 80, "2 µm", 7, True, "#ffffff")
    for i in range(24):
        y = 8 + i * (h - 16) / 24
        k = (1 - i / 23) * 7
        q = min(6, int(k))
        c.create_rectangle(134, y, 144, y + (h - 16) / 24 + .4, fill=mix(HOT[q], HOT[q + 1], k - q), outline="")
    c.pill(182, 28, "600 dpi", a, 8, 52)
    c.pill(182, 54, "PDF", INK, 8, 52)
    _t(c, 182, 80, "字照 pt 數", 7, fill=GREY)


def _psd(c, w, h, a):
    """PSD（log–log）與自相關。"""
    box = _axes(c, 112, h, "log k", "")
    _curve(c, box, lambda u: .9 - (0 if u < .35 else 1.15 * (u - .35)), fill=a, area=True)
    cx, cy = 162, 54
    c.photo(118, 8, w - 8, h - 8, "#3a2a6a", 5)
    for r, v in ((34, .18), (26, .32), (18, .5), (11, .72), (5, 1.0)):
        c.create_oval(cx - r * 1.1, cy - r, cx + r * 1.1, cy + r, fill=mix("#3a2a6a", "#ffd98a", v), outline="")


def _batch(c, w, h, a):
    """整批：很多個檔 → summary.csv ＋ 縮圖。"""
    for i in range(4):
        x, y = 12 + i * 10, 10 + i * 11
        _afmimg(c, x, y, x + 46, y + 46, _blob(x + 23, y + 23, 13, 12, i))
        c.rrect(x, y, x + 46, y + 46, "", "#ffffff", 5, 1.3)
    _arrow(c, 96, 55, 112, 55)
    c.panel(118, 10, w - 10, h - 10)
    c.rrect(118, 10, w - 10, 28, a, "", 6)
    c.create_rectangle(118, 20, w - 10, 28, fill=a, outline="")
    for x, s in ((130, "檔案"), (164, "Sa"), (192, "Sq")):
        _t(c, x, 19.5, s, 7, True, "#ffffff")
    for i, row in enumerate((("01", "0.21", "0.27"), ("02", "0.35", "0.44"), ("03", "0.19", "0.25"))):
        for x, s in zip((130, 164, 192), row):
            _t(c, x, 41 + i * 20, s, 7)
        if i:
            c.create_line(124, 31 + i * 20, w - 16, 31 + i * 20, fill="#efedf5")


# ------------------------------------------------------------------------------------------------ 樣品
def _timeline(c, w, h, a):
    names = ("轉移", "AFM", "電極", "量測")
    c.create_line(30, 44, w - 30, 44, fill="#d5d0e4", width=3)
    c.create_line(30, 44, 30 + (w - 60) * 2 / 3, 44, fill=a, width=3)
    for i, t in enumerate(names):
        x = 30 + (w - 60) * i / 3
        done = i < 3
        c.create_oval(x - 11, 33, x + 11, 55, fill=a if done else "#ffffff", outline=a if done else "#d5d0e4", width=2)
        if done:
            c.create_line(x - 4.5, 44.5, x - 1, 48, x + 5, 40.5, fill="#ffffff", width=2.2)
        _t(c, x, 70, t, 8, done, INK if done else GREY)
        _t(c, x, 85, ("4/10", "4/11", "4/15", "—")[i], 7, fill=GREY)


def _qr(c, w, h, a):
    """QR 標籤：一張 A4 貼紙。"""
    import random
    rnd = random.Random(7)
    for k in range(3):
        x = 10 + k * 68
        c.panel(x, 10, x + 62, h - 10, r=6)
        s = 4.0
        ox, oy = x + 13, 18
        for i in range(9):
            for j in range(9):
                fin = (i < 3 or i > 5) and j < 3 or i < 3 and j > 5
                if (fin and not ((i in (1, 7)) and j == 1 or i == 1 and j == 7)) or (not fin and rnd.random() < .45):
                    c.create_rectangle(ox + i * s, oy + j * s, ox + (i + 1) * s + .2, oy + (j + 1) * s + .2, fill=INK, outline="")
        _t(c, x + 31, 74, f"S20{k + 1}", 9, True, a)
        c.rrect(x + 14, 86, x + 48, 89, "#dcd8e8", "", 1.5)


def _kanban(c, w, h, a):
    """看板：依狀態分欄。"""
    for k, (t, n, col) in enumerate((("進行中", 3, "#3c6fd8"), ("量測", 2, a), ("完成", 1, GREEN))):
        x = 10 + k * 68
        c.rrect(x, 8, x + 62, h - 8, mix(col, "#ffffff", .87), "", 7)
        c.create_oval(x + 7, 15, x + 13, 21, fill=col, outline="")
        _t(c, x + 18, 18, t, 7, True, anchor="w")
        for j in range(n):
            y = 29 + j * 23
            c.panel(x + 5, y, x + 57, y + 19, r=4)
            c.rrect(x + 10, y + 5, x + 34, y + 8, col, "", 1.5)
            c.rrect(x + 10, y + 12, x + 46, y + 14.5, "#dcd8e8", "", 1.2)


def _search(c, w, h, a):
    """進階搜尋：hbn<20 tc>5。"""
    c.panel(10, 8, w - 10, 32, outline=a, r=8, width=1.8)
    c.create_oval(19, 14, 28, 23, outline=a, width=2)
    c.create_line(27, 22, 31, 26, fill=a, width=2.2)
    _t(c, 38, 20, "hbn<20  tc>5", 9, True, anchor="w")
    c.rrect(10, 42, w - 10, 64, mix(a, "#ffffff", .84), a, 5, 1.2)
    _t(c, 20, 53, "S202", 8, True, a, "w")
    _t(c, 60, 53, "hBN 15 nm　Tc 6.8 K", 8, anchor="w")
    for i in range(2):
        y = 70 + i * 17
        c.rrect(10, y, w - 10, y + 13, "#ffffff", "", 4)
        c.rrect(20, y + 5, 20 + (90, 120)[i], y + 8, "#e4e1ee", "", 1.5)


def _related(c, w, h, a):
    """相關量測檔：依檔名、檔頭自動配對樣品。"""
    for t, x, y, col in (("PPMS", 38, 24, "#3c6fd8"), ("SQUID", 182, 24, "#8a4fd0"), ("Raman", 38, 86, GREEN), ("AFM", 182, 86, AMBER)):
        c.create_line(110, 55, x, y, fill=LIGHT, width=1.6, dash=(4, 3))
        c.panel(x - 28, y - 13, x + 28, y + 13, r=6)
        c.create_oval(x - 21, y - 3, x - 15, y + 3, fill=col, outline="")
        _t(c, x + 4, y, t, 7, True)
    c.shade(lambda d: d.ellipse([v * c.s for v in (82, 27, 138, 83)], fill=255), .25, 2.5)
    c.create_oval(82, 27, 138, 83, fill=a, outline="#ffffff", width=2.5)
    _t(c, 110, 55, "S202", 10, True, "#ffffff")


# ------------------------------------------------------------------------------------------------ 蝕刻
def _wafer(c, x0, x1, y, h1=22):
    """矽片剖面：SiO₂ ＋ Si。"""
    c.create_rectangle(x0, y, x1, y + h1 * .55, fill=SUB, outline="")
    c.create_rectangle(x0, y + h1 * .5, x1, y + h1, fill="#544d6b", outline="")


def _plasma(c, x0, x1, y0, y1, n=5):
    for i in range(n):
        x = x0 + (x1 - x0) * i / (n - 1)
        c.create_line(x, y0, x, y1 - (i % 2) * 5, fill=mix(RED, "#ffffff", .1), width=1.7, arrow="last")


def _etch(c, w, h, a):
    _plasma(c, 70, 150, 12, 38)
    c.create_polygon(52, 42, 168, 42, 168, 72, 52, 72, fill=mix(HBN, "#ffffff", .1), outline="")
    c.create_rectangle(52, 40, 168, 50, fill=mix(HBN, "#ffffff", .65), outline="")
    _wafer(c, 14, w - 14, 72, 28)
    c.create_line(182, 41, 182, 71, fill=RED, width=1.7, arrow="both")
    c.pill(188, 26, "nm / s", RED, 8, 46)


def _control(c, w, h, a):
    """管制圖：中心線、±3σ，超出的標紅。"""
    c.panel(8, 6, w - 8, h - 6)
    c.create_rectangle(16, 30, w - 16, 84, fill=mix(a, "#ffffff", .92), outline="")
    for y in (30, 84):
        c.create_line(16, y, w - 16, y, fill=RED, width=1.3, dash=(4, 3))
    c.create_line(16, 57, w - 16, 57, fill=LIGHT, width=1.3)
    ys = (59, 50, 66, 45, 61, 55, 17, 52, 63)
    pts = [(28 + i * 20.5, y) for i, y in enumerate(ys)]
    c.create_line(pts, fill=a, width=1.8)
    for x, y in pts:
        c.dot(x, y, 4.6 if y < 30 else 3.2, RED if y < 30 else a)
    _t(c, w - 18, 22, "+3σ", 7, fill=RED, anchor="e")
    c.pill(112, 17, "這次異常", RED, 7, 48, 14)


def _etch_stack(c, w, h, a):
    """疊層剖面：bottom / top hBN、光阻、marker，和三支量測箭頭。"""
    _wafer(c, 10, w - 10, 82, 20)
    for x0, x1, y0, y1, col, s in ((44, 140, 60, 82, film.hex_at(28), "bottom hBN"), (64, 140, 42, 60, film.hex_at(8), "top hBN"),
                                   (92, 140, 14, 42, "#e9a5c4", "光阻"), (164, 194, 64, 82, GOLD, "")):
        c.create_rectangle(x0, y0, x1, y1, fill=col, outline="#ffffff", width=1)
        if s:
            _t(c, (x0 + x1) / 2, (y0 + y1) / 2, s, 7, True)
    _t(c, 179, 56, "marker", 7, fill=GREY)
    for x, y in ((34, 60), (22, 42), (152, 64)):
        c.create_line(x, 82, x, y, fill=RED, width=1.6, arrow="both")


def _reverse(c, w, h, a):
    """目標深度 → 建議時間。"""
    c.create_rectangle(18, 30, 96, 74, fill=mix(HBN, "#ffffff", .1), outline="")
    c.create_rectangle(42, 28, 72, 58, fill=c.paper, outline="")
    _wafer(c, 10, 104, 74, 22)
    c.create_line(57, 30, 57, 58, arrow="both", fill=RED, width=1.8)
    _t(c, 57, 18, "50 nm", 8, True, RED)
    _arrow(c, 112, 55, 128, 55)
    c.panel(134, 18, w - 10, 92, r=10)
    c.create_oval(160, 26, 184, 50, outline=a, width=2.4)
    c.create_line(172, 31, 172, 38, 178, 41, fill=a, width=2)
    _t(c, 172, 64, "62 秒", 11, True, a)
    _t(c, 172, 81, "± 4", 7, fill=GREY)


# ------------------------------------------------------------------------------------------------ PPMS / SQUID
def _rh(c, w, h, a):
    """R–H：Rxx 拋物線（對稱）、Rxy 直線（反對稱）。"""
    box = _axes(c, w, h, "B", "R")
    _curve(c, box, lambda u: .28 + .6 * (2 * u - 1) ** 2, fill=a, area=True)
    _curve(c, box, lambda u: .08 + .5 * u, fill=RED)
    c.pill(110, 24, "Rxx 對稱", a, 7, 50, 14)
    c.pill(168, 70, "Rxy → n、μ", RED, 7, 62, 14)


def _hc2(c, w, h, a):
    """Hc2(T) 相圖：點 + GL 直線。"""
    box = _axes(c, w, h, "T", "")
    _curve(c, box, lambda u: max(0, .9 - 1.06 * u), u1=.849, fill=a, area=True)
    for u in (.12, .3, .48, .66):
        c.dot(*_at(box, u, .9 - 1.06 * u + (.03 if u in (.3, .66) else -.02)))
    _t(c, 52, 72, "超導", 9, True, a)
    _t(c, *_at(box, .84, .1), "Tc", 8, True, GREY, "sw")
    c.pill(156, 26, "ξ = 10 nm", INK, 8, 62)
    _t(c, 24, 16, "H", 7, fill=GREY, anchor="e")


def _bkt(c, w, h, a):
    """BKT：R 指數下降；I–V 的 α = 3。"""
    box = _axes(c, 116, h, "T", "R")
    _curve(c, box, lambda u: max(0.0, min(1.0, (u - .3) * 2.2)) ** 2 * .8, fill=a, area=True)
    c.dot(*_at(box, .3, 0), 3.6, RED)
    _t(c, _at(box, .3, 0)[0], 74, "T_BKT", 7, True, RED, "s")
    b2 = _axes(c, w, h, "log I", "V", x=116)
    for s in (1, 2, 3, 5):
        c.create_line(*_at(b2, 0, 0), *_at(b2, 1, s / 5.4), fill=RED if s == 3 else LIGHT, width=2.4 if s == 3 else 1.4)
    c.pill(158, 20, "α = 3", RED, 7, 38, 14)


def _sheet(c, w, h, a):
    """片電阻：通道寬 W、長 L（厚度 t）。"""
    c.create_rectangle(44, 38, 176, 72, fill=FLAKE, outline="")
    c.create_rectangle(44, 38, 176, 45, fill=mix(FLAKE, "#ffffff", .35), outline="")
    for x in (30, 166):
        c.create_rectangle(x, 32, x + 24, 78, fill=GOLD, outline="")
    c.create_line(54, 88, 166, 88, arrow="both", fill=INK, width=1.6)
    _t(c, 110, 99, "L", 8, True)
    c.create_line(202, 38, 202, 72, arrow="both", fill=INK, width=1.6)
    _t(c, 210, 55, "W", 8, True)
    c.pill(110, 16, "R□ = R·W / L", a, 8, 92)


def _norm(c, w, h, a):
    """emu → emu/g、χ：質量從檔頭讀。"""
    c.panel(10, 12, 92, h - 12)
    _t(c, 18, 25, "檔頭", 7, fill=GREY, anchor="w")
    c.rrect(16, 36, 86, 54, mix(a, "#ffffff", .82), "", 4)
    _t(c, 51, 45, "12.3 mg", 8, True, a)
    for i in range(3):
        c.rrect(18, 64 + i * 9, 18 + (52, 40, 58)[i], 67 + i * 9, "#dcd8e8", "", 1.5)
    _arrow(c, 98, 55, 118, 55)
    for i, t in enumerate(("emu / g", "emu / cm³", "χ")):
        c.panel(126, 14 + i * 29, w - 12, 38 + i * 29, r=5)
        _t(c, 167, 26 + i * 29, t, 8, True)


def _squid_bg(c, w, h, a):
    """樣品 − 基板 = 只有 flake。"""
    box = _axes(c, w, h, "T", "M")
    _curve(c, box, lambda u: .92 - .16 * u, fill=LIGHT, dash=(4, 3))
    _curve(c, box, lambda u: .92 - .16 * u - .34 * (1 - _step(u, .3, .035)), fill=GREY)
    _curve(c, box, lambda u: .42 - .34 * (1 - _step(u, .3, .035)), fill=a, area=True)
    _t(c, 196, 40, "樣品 − 基板", 7, fill=GREY, anchor="e")
    c.pill(166, 70, "只剩 flake", a, 7, 58, 14)


def _shield(c, w, h, a):
    """ZFC / FC：體積分率。"""
    box = _axes(c, w, h, "T", "")
    _curve(c, box, lambda u: .92 * (1 - min(1, u / .7) ** 4), fill=a, area=True)
    _curve(c, box, lambda u: .30 * (1 - min(1, u / .7) ** 4), fill=RED)
    c.pill(66, 36, "ZFC 92%", a, 8, 56)
    _t(c, 40, 58, "FC", 8, True, RED)
    _t(c, 196, 24, "多少變成超導", 7, fill=GREY, anchor="e")


def _cw(c, w, h, a):
    """1/χ 對 T 是直線，和 T 軸交在 θ。"""
    box = _axes(c, w, h, "T", "1/χ")
    c.create_line(*_at(box, .16, 0), *_at(box, .34, .18), fill=a, width=2, dash=(4, 3))
    c.create_line(*_at(box, .34, .18), *_at(box, 1, .88), fill=a, width=2.2)
    for u in (.4, .55, .7, .85):
        c.dot(*_at(box, u, .18 + (u - .34) * 1.06))
    x, y = _at(box, .16, 0)
    c.dot(x, y, 4, RED)
    _t(c, x, y - 8, "θ", 10, True, RED, "s")
    c.pill(82, 24, "→ C、θ、μ_eff", a, 7, 76, 15)


# ------------------------------------------------------------------------------------------------ Raman
def _raman_prep(c, w, h, a):
    """去宇宙射線（尖刺）＋ Si 520.7 校正。"""
    box = _axes(c, w, h, "cm⁻¹", "")
    _curve(c, box, lambda u: .08 + _peak(u, .62, .035, .66), n=160, fill=a, area=True)
    x, y = _at(box, .24, .08)
    c.create_line(x, y, x, 24, fill=RED, width=2)
    c.create_line(x - 5, 42, x + 5, 52, fill=RED, width=2.2)
    c.create_line(x + 5, 42, x - 5, 52, fill=RED, width=2.2)
    _t(c, x + 11, 32, "宇宙射線", 7, True, RED, "w")
    c.pill(_at(box, .62, 0)[0] + 22, 20, "Si 520.7", a, 7, 50, 14)


def _strain(c, w, h, a):
    """ωG–ω2D：應變軸、摻雜軸。"""
    box = _axes(c, w, h, "ωG", "")
    ox, oy = _at(box, .3, .36)
    c.create_line(ox - 16, oy + 23, ox + 34, oy - 46, fill=RED, width=2, arrow="last")
    c.create_line(ox - 22, oy + 11, ox + 92, oy - 34, fill=a, width=2, arrow="last")
    c.dot(ox, oy, 4, INK)
    c.dot(ox + 40, oy - 38, 4, AMBER)
    c.pill(ox + 8, 22, "拉扯", RED, 7, 32, 14)
    c.pill(ox + 104, 48, "帶電", a, 7, 32, 14)
    _t(c, 24, 18, "ω2D", 6, fill=GREY)


def _voigt(c, w, h, a):
    """Voigt 比 Lorentzian 尾巴合；1L / 2L 參考。"""
    box = _axes(c, w, h, "cm⁻¹", "")
    _curve(c, box, lambda u: .05 + .85 * math.exp(-((u - .56) / .09) ** 2), fill=LIGHT, dash=(4, 3), n=120)
    _curve(c, box, lambda u: .05 + _peak(u, .56, .07, .85), fill=a, area=True, n=120)
    c.pill(178, 26, "Voigt", a, 8, 42)
    c.pill(64, 26, "2D / G ≈ 2 → 1 層", INK, 7, 84, 15)


def _matdb(c, w, h, a):
    """材料資料庫：材料清單 ＋ 特徵峰。"""
    for i, t in enumerate(("MoS₂", "WSe₂", "NbSe₂", "hBN")):
        y = 10 + i * 23
        c.rrect(10, y, 72, y + 19, a if i == 0 else "#ffffff", "" if i == 0 else mix(a, "#ffffff", .78), 5, 1)
        _t(c, 20, y + 9.5, t, 8, True, "#ffffff" if i == 0 else INK, "w")
    box = _axes(c, w, h, x=78, top=26)
    _curve(c, box, lambda u: .04 + _peak(u, .32, .035, .6) + _peak(u, .7, .035, .86), fill=a, area=True, n=160)
    x0, x1 = _at(box, .32, 0)[0], _at(box, .7, 0)[0]
    c.create_line(x0, 21, x1, 21, fill=RED, width=1.6, arrow="both")
    _t(c, (x0 + x1) / 2, 14, "19", 7, True, RED)
    c.pill(142, 95, "→ 1 層", RED, 7, 42, 14)


def _thick_ratio(c, w, h, a):
    """強度比 → 厚度（AFM 校正點）。"""
    box = _axes(c, w, h, "厚度 nm", "")
    c.create_line(*_at(box, 0, .05), *_at(box, 1, .9), fill=a, width=2.2)
    for u, d in ((.15, .02), (.42, -.03), (.75, .03)):
        c.dot(*_at(box, u, .05 + .85 * u + d))
    y = _at(box, 0, .05 + .85 * .58)[1]
    x = _at(box, .58, 0)[0]
    c.create_line(28, y, x, y, x, box[3], fill=RED, width=1.6, dash=(4, 3))
    c.pill(78, 22, "用 AFM 的點校正", a, 7, 86, 15)
    _t(c, 24, 48, "比", 7, fill=GREY, anchor="e")


def _ramanmap(c, w, h, a):
    """mapping：分布圖 ＋ 一點的光譜。"""
    cols = ("#0d0887", "#5302a3", "#8b0aa5", "#b83289", "#db5c68", "#f48849", "#febd2a", "#f0f921")
    for i in range(8):
        for j in range(7):
            v = .5 + .5 * math.sin(i * .55 + .4) * math.cos(j * .5 - .9)
            c.create_rectangle(10 + i * 13, 10 + j * 13, 23.4 + i * 13, 23.4 + j * 13, fill=cols[min(7, int(v * 8))], outline="")
    c.create_rectangle(62, 36, 75, 49, outline="#ffffff", width=2.4)
    c.create_line(78, 43, 122, 43, fill=INK, width=1.8, arrow="last")
    box = _axes(c, w, h, x=126)
    _curve(c, box, lambda u: .06 + _peak(u, .5, .08, .8), fill=a, area=True, n=100)
    c.pill(168, 95, "點一下看光譜", a, 7, 76, 14)


def _polar(c, w, h, a):
    """偏振：極座標的 cos² 花瓣。"""
    cx, cy, r = 62, 55, 44
    c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#ffffff", outline="#dcd8e8")
    c.create_oval(cx - r / 2, cy - r / 2, cx + r / 2, cy + r / 2, outline="#e9e6f1")
    pts = []
    for k in range(73):
        t = math.radians(k * 5)
        q = r * (.12 + math.cos(t - math.radians(30)) ** 2) / 1.16
        pts.append((cx + q * math.cos(t), cy - q * math.sin(t)))
    c.create_polygon(pts, fill=mix(a, "#ffffff", .75), outline=a, width=2)
    d = (r + 5) * math.cos(math.radians(30)), (r + 5) * math.sin(math.radians(30))
    c.create_line(cx - d[0], cy + d[1], cx + d[0], cy - d[1], fill=RED, width=1.7, dash=(4, 3))
    c.pill(160, 32, "晶體方向 30°", RED, 8, 86)
    _t(c, 160, 62, "XY / XX < 0.25", 8, True)
    _t(c, 160, 78, "→ A 模", 8, fill=GREY)


def file_icons(exts):
    """「可以讀的檔案」：幾個檔案，寫上副檔名（資料夾就畫資料夾）。"""
    cols = ("#3c6fd8", "#8a4fd0", GREEN, AMBER)

    def draw(c, w, h, a):
        if not exts:
            for x, t in ((14, "樣品"), (120, "每一步")):
                c.create_polygon(x, 26, x + 28, 26, x + 36, 34, x + 84, 34, x + 84, 84, x, 84, fill="#f6d27a", outline="")
                c.rrect(x, 40, x + 84, 86, "#fbe3a6", "", 5)
                _t(c, x + 42, 63, t, 9, True, "#6b4a08")
            _arrow(c, 102, 60, 117, 60)
            return
        n = len(exts)
        if n == 1:                                         # 只有一種檔：畫「檔案 → 圖」
            _doc(c, 26, 22, exts[0][:5], a, 46, 62)
            _arrow(c, 82, 54, 100, 54)
            _curve(c, _axes(c, w, h, x=108), lambda u: .1 + .75 * _step(u, .45, .06), fill=a, area=True)
            return
        gap = min(50, 200 / n)
        x0 = w / 2 - (gap * (n - 1) + 42) / 2
        for i, e in enumerate(exts):
            _doc(c, x0 + i * gap, 24 + (i % 2) * 5, e[:5], cols[i % 4], 42, 58)
    return draw
