"""自己畫的一套圖示（v0.106.0）：線條粗細、圓角都一樣，跟著文字的顏色和螢幕縮放變。

以前按鈕上的圖示是符號字（⇩ ☰ ◷ …）：每個符號的粗細、大小都不同，換一台電腦字型不同就又不一樣。
程式裡按鈕的字照舊寫「⇩ 存圖」（功能搜尋、導覽、測試都照字找按鈕），顯示時最前面的符號換成這裡的圖。
  split("⇩ 存圖") → ("save", "存圖")；沒有對應的符號 → ("", 原本的字)
  photo(元件, 名稱, 大小, 顏色) → 圖（每個 Tk 視窗快取一份）
  FEATURE = {分析名稱: 畫法}：左欄每個分析功能一張小圖，畫的就是那種量測曲線的樣子。
畫在 24×24 的格子裡，5 倍大畫完再縮小（邊緣平滑）。
"""
from __future__ import annotations

import math

SS = 5
G = 24


class Pen:
    """24×24 格子上的畫筆（單色遮罩）。線的端點是圓的。"""

    def __init__(self, w=1.8):
        from PIL import Image, ImageDraw
        self.im = Image.new("L", (G * SS, G * SS), 0)
        self.d = ImageDraw.Draw(self.im)
        self.w = w

    def line(self, *pts, w=None, v=255):
        w = (w or self.w) * SS
        p = [(x * SS, y * SS) for x, y in pts]
        if len(p) > 1:
            self.d.line(p, fill=v, width=int(round(w)), joint="curve")
        r = w / 2
        for x, y in (p[0], p[-1]):
            self.d.ellipse([x - r, y - r, x + r, y + r], fill=v)

    def poly(self, *pts, v=255, w=None):
        """框（關起來的線）。"""
        self.line(*pts, pts[0], pts[1], v=v, w=w)

    def fill(self, *pts, v=255):
        self.d.polygon([(x * SS, y * SS) for x, y in pts], fill=v)

    def arc(self, cx, cy, r, a0, a1, w=None, v=255):
        n = max(8, int(abs(a1 - a0) / 6))
        self.line(*[(cx + r * math.cos(math.radians(a0 + (a1 - a0) * k / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * k / n)))
                    for k in range(n + 1)], w=w, v=v)

    def ring(self, cx, cy, r, w=None):
        self.arc(cx, cy, r, 0, 360, w=w)

    def dot(self, cx, cy, r, v=255):
        self.d.ellipse([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS], fill=v)

    def box(self, x0, y0, x1, y1, r=2.0, w=None):
        w = w or self.w
        self.d.rounded_rectangle([(x0 - w / 2) * SS, (y0 - w / 2) * SS, (x1 + w / 2) * SS, (y1 + w / 2) * SS], radius=(r + w / 2) * SS, fill=255)
        self.d.rounded_rectangle([(x0 + w / 2) * SS, (y0 + w / 2) * SS, (x1 - w / 2) * SS, (y1 - w / 2) * SS],
                                 radius=max(r - w / 2, 0) * SS, fill=0)

    def solid(self, x0, y0, x1, y1, r=1.0, v=255):
        self.d.rounded_rectangle([x0 * SS, y0 * SS, x1 * SS, y1 * SS], radius=r * SS, fill=v)

    def curve(self, f, x0=3, x1=21, y0=4, y1=20, n=90, w=None, v=255):
        """f(0–1) → 0–1（1 在上面）。"""
        self.line(*[(x0 + (x1 - x0) * k / n, y1 - (y1 - y0) * f(k / n)) for k in range(n + 1)], w=w, v=v)


# ------------------------------------------------------------------------------------------------ 動作
def _folder(p):
    p.poly((3, 7), (3, 18.5), (21, 18.5), (21, 8.5), (11.5, 8.5), (9.5, 5.5), (3, 5.5))


def _file(p):
    p.poly((6, 3.5), (6, 20.5), (18.5, 20.5), (18.5, 8.5), (13.5, 3.5))
    p.line((13.2, 4), (13.2, 8.8), (18, 8.8))


def _save(p):
    p.line((12, 3.5), (12, 14.5))
    p.line((7.5, 10.2), (12, 14.7), (16.5, 10.2))
    p.line((4, 15.5), (4, 20), (20, 20), (20, 15.5))


def _export(p):
    p.line((12, 14.5), (12, 4))
    p.line((7.5, 8.3), (12, 3.8), (16.5, 8.3))
    p.line((4, 15.5), (4, 20), (20, 20), (20, 15.5))


def _pencil(p):
    p.poly((4, 20), (5, 15.5), (15.8, 4.7), (19.3, 8.2), (8.5, 19))
    p.line((13.3, 7.2), (16.8, 10.7))


def _search(p):
    p.ring(10.5, 10.5, 6.3)
    p.line((15.3, 15.3), (20.3, 20.3), w=2.3)


def _refresh(p):
    p.arc(12, 12, 7.6, -30, 215)
    p.line((19.6, 3.6), (19.2, 8.6), (14.4, 7.8))


def _restore(p):
    p.arc(12, 12, 7.6, 210, -35)
    p.line((4.4, 3.6), (4.8, 8.6), (9.6, 7.8))


def _undo(p):
    p.line((8, 4.2), (4, 8.2), (8, 12.2))
    p.line((4.4, 8.2), (14, 8.2))
    p.arc(14, 13.4, 5.2, -90, 90)
    p.line((14, 18.6), (8, 18.6))


def _redo(p):
    p.line((16, 4.2), (20, 8.2), (16, 12.2))
    p.line((19.6, 8.2), (10, 8.2))
    p.arc(10, 13.4, 5.2, -90, -270)
    p.line((10, 18.6), (16, 18.6))


def _copy(p):
    p.box(8.5, 8.5, 20, 20, 2)
    p.line((15.5, 5.2), (15.5, 4), (4, 4), (4, 15.5), (5.2, 15.5))


def _warn(p):
    p.poly((12, 4), (21, 19.5), (3, 19.5))
    p.line((12, 10), (12, 14))
    p.dot(12, 16.8, 1.15)


def _list(p):
    for y in (6.2, 12, 17.8):
        p.line((8.8, y), (20.2, y))
        p.dot(4.6, y, 1.35)


def _x(p):
    p.line((6, 6), (18, 18))
    p.line((18, 6), (6, 18))


def _check(p):
    p.line((4.5, 12.8), (9.8, 18), (19.8, 6.6), w=2.2)


def _cloud(p):
    p.arc(8.2, 14, 4.3, 90, 262)
    p.arc(12.6, 10.6, 5.2, 196, 350)
    p.arc(17.2, 14.6, 3.7, -88, 90)
    p.line((8.2, 18.3), (17.2, 18.3))


def _scissors(p):
    p.ring(6.4, 6.4, 2.7)
    p.ring(6.4, 17.6, 2.7)
    p.line((8.6, 8), (20, 17.5))
    p.line((8.6, 16), (20, 6.5))


def _grid(p):
    p.box(4, 4, 20, 20, 2)
    p.line((4, 12), (20, 12))
    p.line((12, 4), (12, 20))


def _table(p):
    p.box(3.5, 4.5, 20.5, 19.5, 2)
    p.line((3.5, 9.5), (20.5, 9.5))
    p.line((3.5, 14.5), (20.5, 14.5))
    p.line((9.5, 9.5), (9.5, 19.5))


def _stop(p):
    p.solid(5.5, 5.5, 18.5, 18.5, 2.2)


def _keyboard(p):
    p.box(2.8, 6, 21.2, 18, 2.2)
    for x in (6.5, 10.2, 13.8, 17.5):
        p.dot(x, 10, 1.05)
    p.line((8, 14.4), (16, 14.4))


def _starpts(r0=8.9, r1=4.0, cy=12.6):
    return [(12 + (r0 if k % 2 == 0 else r1) * math.sin(math.pi * k / 5), cy - (r0 if k % 2 == 0 else r1) * math.cos(math.pi * k / 5)) for k in range(10)]


def _star(p):
    p.poly(*_starpts())


def _starfill(p):
    q = _starpts()
    p.fill(*q)
    p.poly(*q)


def _target(p):
    p.ring(12, 12, 7.2)
    p.dot(12, 12, 2.1)
    for x0, y0, x1, y1 in ((12, 2.6, 12, 5), (12, 19, 12, 21.4), (2.6, 12, 5, 12), (19, 12, 21.4, 12)):
        p.line((x0, y0), (x1, y1))


def _trash(p):
    p.line((4, 6.8), (20, 6.8))
    p.line((9, 6.4), (9.6, 3.8), (14.4, 3.8), (15, 6.4))
    p.line((6, 7), (7, 20), (17, 20), (18, 7))
    p.line((10, 10.5), (10.3, 16.5))
    p.line((14, 10.5), (13.7, 16.5))


def _book(p):
    p.line((12, 6.6), (9, 4.8), (3.2, 4.8), (3.2, 18.4), (9.2, 18.4), (12, 20), (14.8, 18.4), (20.8, 18.4), (20.8, 4.8), (15, 4.8), (12, 6.6), (12, 19.6))


def _spark(p):
    q = []
    for k in range(8):
        r = 9.2 if k % 2 == 0 else 2.9
        q.append((12 + r * math.sin(math.pi * k / 4), 12 - r * math.cos(math.pi * k / 4)))
    p.fill(*q)


def _gear(p):
    p.ring(12, 12, 6.1, w=2.2)
    for k in range(8):
        a = math.radians(k * 45 + 22.5)
        p.line((12 + 7.2 * math.cos(a), 12 + 7.2 * math.sin(a)), (12 + 9.4 * math.cos(a), 12 + 9.4 * math.sin(a)), w=2.8)
    p.ring(12, 12, 2.0)


def _clock(p):
    p.ring(12, 12, 8.4)
    p.line((12, 7), (12, 12.4), (15.8, 14.4))


def _play(p):
    q = ((7.5, 4.8), (19, 12), (7.5, 19.2))
    p.fill(*q)
    p.poly(*q)


def _prev(p):
    q = ((16.5, 5.2), (6.5, 12), (16.5, 18.8))
    p.fill(*q)
    p.poly(*q)


def _swap(p):
    p.line((4, 8), (20, 8))
    p.line((15.8, 3.9), (20, 8), (15.8, 12.1))
    p.line((20, 16), (4, 16))
    p.line((8.2, 11.9), (4, 16), (8.2, 20.1))


def _arrow(dx, dy):
    def f(p):
        a, b = (12 - 8 * dx, 12 - 8 * dy), (12 + 8 * dx, 12 + 8 * dy)
        p.line(a, b)
        px, py = -dy, dx
        p.line((b[0] - 5.4 * dx + 5.4 * px, b[1] - 5.4 * dy + 5.4 * py), b, (b[0] - 5.4 * dx - 5.4 * px, b[1] - 5.4 * dy - 5.4 * py))
    return f


def _chev(dx, dy):
    def f(p):
        px, py = -dy, dx
        c = (12 + 3.2 * dx, 12 + 3.2 * dy)
        p.line((c[0] - 6 * dx + 6 * px, c[1] - 6 * dy + 6 * py), c, (c[0] - 6 * dx - 6 * px, c[1] - 6 * dy - 6 * py), w=2.2)
    return f


def _expand(p):
    p.line((14, 4), (20, 4), (20, 10))
    p.line((19.6, 4.4), (13.6, 10.4))
    p.line((10, 20), (4, 20), (4, 14))
    p.line((4.4, 19.6), (10.4, 13.6))


def _dots(p):
    for x in (5, 12, 19):
        p.dot(x, 12, 1.9)


def _plus(p):
    p.line((12, 4.8), (12, 19.2), w=2.1)
    p.line((4.8, 12), (19.2, 12), w=2.1)


def _contrast(p):
    p.ring(12, 12, 8.2)
    p.d.pieslice([(12 - 8.2) * SS, (12 - 8.2) * SS, (12 + 8.2) * SS, (12 + 8.2) * SS], 90, 270, fill=255)


def _pause(p):
    p.solid(6.4, 5, 10.2, 19, 1.4)
    p.solid(13.8, 5, 17.6, 19, 1.4)


def _help(p):
    p.arc(12, 8.6, 4.3, 185, 400, w=2.1)
    p.line((14.9, 11.6), (12, 14.4), (12, 15.6), w=2.1)
    p.dot(12, 19.2, 1.45)


def _hash(p):
    p.line((9.6, 4), (7.4, 20))
    p.line((16.6, 4), (14.4, 20))
    p.line((4.6, 9), (20, 9))
    p.line((4, 15), (19.4, 15))


def _text(p):
    p.line((5, 5.2), (19, 5.2), w=2.0)
    p.line((12, 5.2), (12, 19.5), w=2.0)
    p.line((9, 19.5), (15, 19.5))


def _fx(p):
    p.line((16.8, 4.6), (14.4, 3.9), (12.6, 5.4), (9.6, 18.4), (7.8, 20.2), (5.4, 19.6))
    p.line((7.6, 10.6), (15.2, 10.6))
    p.line((15.6, 14), (20, 19))
    p.line((20, 14), (15.6, 19))


def _first(p):
    p.line((5.2, 5), (5.2, 19), w=2.1)
    p.line((18.5, 6), (12, 12), (18.5, 18), w=2.1)


def _last(p):
    p.line((18.8, 5), (18.8, 19), w=2.1)
    p.line((5.5, 6), (12, 12), (5.5, 18), w=2.1)


def _image(p):
    p.box(3.5, 4.5, 20.5, 19.5, 2)
    p.dot(8.6, 9.4, 1.7)
    p.line((4.4, 17.6), (10, 13), (13, 15.8), (16.4, 11.8), (19.8, 15.8))


def _layers(p):
    p.poly((12, 3.6), (21, 8.6), (12, 13.6), (3, 8.6))
    p.line((3, 12.6), (12, 17.4), (21, 12.6))
    p.line((3, 16.4), (12, 21), (21, 16.4))


def _ruler(p):
    p.line((3, 12), (21, 12))
    p.line((7, 7.6), (3, 12), (7, 16.4))
    p.line((17, 7.6), (21, 12), (17, 16.4))


def _wave(p):
    p.curve(lambda u: 0.5 + 0.36 * math.sin(u * 4 * math.pi), w=2.0)


def _table2(p):
    p.box(3.5, 4, 20.5, 20, 2)
    for y in (8.8, 12.4, 16):
        p.line((7, y), (17, y))


def _home(p):
    p.line((3.4, 11.6), (12, 4), (20.6, 11.6))
    p.line((5.8, 10), (5.8, 19.8), (18.2, 19.8), (18.2, 10))
    p.line((12, 19.6), (12, 14.4))


def _move(p):
    p.line((12, 3.4), (12, 20.6))
    p.line((3.4, 12), (20.6, 12))
    for dx, dy in ((0, -1), (0, 1), (1, 0), (-1, 0)):
        b = (12 + 8.8 * dx, 12 + 8.8 * dy)
        px, py = -dy, dx
        p.line((b[0] - 2.9 * dx + 2.9 * px, b[1] - 2.9 * dy + 2.9 * py), b, (b[0] - 2.9 * dx - 2.9 * px, b[1] - 2.9 * dy - 2.9 * py))


def _sliders(p):
    for y, x in ((6, 15), (12, 8), (18, 13)):
        p.line((3.6, y), (20.4, y))
        p.dot(x, y, 2.7)


def _panel(p):
    p.box(3.5, 4.5, 20.5, 19.5, 2)
    p.line((9.5, 4.5), (9.5, 19.5))


def _eye(p):
    p.line(*[(3 + 18 * k / 30, 12 - 5.6 * math.sin(math.pi * k / 30)) for k in range(31)])
    p.line(*[(3 + 18 * k / 30, 12 + 5.6 * math.sin(math.pi * k / 30)) for k in range(31)])
    p.dot(12, 12, 2.6)


def _flask(p):
    p.line((9, 3.8), (15, 3.8))
    p.line((10, 4), (10, 9.6), (4.8, 18.4), (6.2, 20.4), (17.8, 20.4), (19.2, 18.4), (14, 9.6), (14, 4))
    p.line((7.6, 15), (16.4, 15))


def _updown(p):
    p.line((12, 3.6), (12, 20.4))
    p.line((8, 7.4), (12, 3.6), (16, 7.4))
    p.line((8, 16.6), (12, 20.4), (16, 16.6))


def _node(p):
    p.poly((12, 3.4), (20.6, 12), (12, 20.6), (3.4, 12))
    p.dot(12, 12, 2.4)


# ---- v0.116.0：以前還是符號字的那些（Flake 的工具、選單上的字）
def _dashbox(p):
    for a, b in (((4, 8.4), (4, 4)), ((8.4, 4), (4, 4)), ((15.6, 4), (20, 4)), ((20, 8.4), (20, 4)), ((20, 15.6), (20, 20)), ((15.6, 20), (20, 20)),
                 ((8.4, 20), (4, 20)), ((4, 15.6), (4, 20))):
        p.line(a, b)
    for x, y in ((12, 4), (12, 20), (4, 12), (20, 12)):
        p.dot(x, y, 1.0)


def _cube(p):
    p.poly((12, 3.2), (20, 7.6), (20, 16.4), (12, 20.8), (4, 16.4), (4, 7.6))
    p.line((4.2, 7.8), (12, 12), (19.8, 7.8))
    p.line((12, 12), (12, 20.4))


def _cursor(p):
    p.poly((5.4, 3.6), (5.4, 18.2), (9.4, 14.6), (12.2, 20.4), (15, 19.1), (12.3, 13.5), (17.6, 13))


def _union(p):
    p.poly((3.6, 3.6), (14.4, 3.6), (14.4, 9.6), (20.4, 9.6), (20.4, 20.4), (9.6, 20.4), (9.6, 14.4), (3.6, 14.4))


def _subtract(p):
    p.poly((3.6, 3.6), (14.4, 3.6), (14.4, 9.6), (9.6, 9.6), (9.6, 14.4), (3.6, 14.4))
    p.line((17.6, 9.6), (20.4, 9.6), (20.4, 12.4), v=150)
    p.line((20.4, 17.6), (20.4, 20.4), (17.6, 20.4), v=150)
    p.line((12.4, 20.4), (9.6, 20.4), (9.6, 17.6), v=150)


def _intersect(p):
    p.box(3.6, 3.6, 14.8, 14.8, 1.4)
    p.box(9.2, 9.2, 20.4, 20.4, 1.4)
    p.line((9.2, 14.8), (9.2, 9.2), (14.8, 9.2))
    p.line((9.2, 14.8), (14.8, 14.8), (14.8, 9.2))
    p.solid(9.2, 9.2, 14.8, 14.8, 0.6)


def _auto(p):
    p.arc(12, 12, 8.2, 20, 70)
    p.arc(12, 12, 8.2, 110, 160)
    p.arc(12, 12, 8.2, 200, 250)
    p.arc(12, 12, 8.2, 290, 340)
    q = []
    for k in range(8):
        r = 6.4 if k % 2 == 0 else 1.9
        q.append((12 + r * math.sin(math.pi * k / 4), 12 - r * math.cos(math.pi * k / 4)))
    p.fill(*q)


def _perp(p):
    p.line((12, 4), (12, 19.4))
    p.line((4, 19.4), (20, 19.4))
    p.line((12, 14.4), (17, 14.4), (17, 19.2), w=1.5)


def _corners(p, pts, r=1.9):
    for x, y in pts:
        p.solid(x - r, y - r, x + r, y + r, 0.6)


def _rect(p):
    q = ((4.6, 6.4), (19.4, 6.4), (19.4, 17.6), (4.6, 17.6))
    p.poly(*q)
    _corners(p, q)


def _polygon(p):
    q = ((12, 4.2), (20, 10.4), (16.8, 19.2), (7.2, 19.2), (4, 10.4))
    p.poly(*q)
    _corners(p, q, 1.8)


def _route(p):
    p.line((5, 18.4), (12, 18.4), (12, 5.6), (19, 5.6))
    p.dot(5, 18.4, 2.6)
    p.dot(19, 5.6, 2.6)


def _moveby(p):
    p.line((4.4, 5.6), (4.4, 18.4))
    p.line((4.8, 12), (20, 12))
    p.line((15, 7), (20, 12), (15, 17))


def _section(p):
    p.solid(3, 16.6, 21, 20.4, 0.8)
    p.solid(6, 12, 18, 15, 0.8, v=170)
    p.poly((8.6, 5), (15.4, 5), (15.4, 9.6), (8.6, 9.6))


def _stitch(p):
    p.line((9, 15.4), (3.6, 15.4), (3.6, 4), (14.8, 4), (14.8, 8.4))
    p.box(9.4, 8.8, 20.4, 20, 1.2)
    p.line((10.2, 17.4), (13.6, 14), (15.8, 16.2), (17.6, 14.4), (19.8, 16.6), w=1.5)


def _offset(p):
    p.box(3.6, 3.6, 20.4, 20.4, 2.4)
    p.box(8.2, 8.2, 15.8, 15.8, 1.2)


def _heat(p):
    v = (255, 120, 70, 170, 255, 120, 70, 150, 255)
    for k in range(9):
        x, y = 3.6 + 5.8 * (k % 3), 3.6 + 5.8 * (k // 3)
        p.solid(x, y, x + 5, y + 5, 1.0, v=v[k])


def _sum(p):
    p.line((17.6, 7), (17.6, 4.4), (6, 4.4), (13, 12), (6, 19.6), (17.6, 19.6), (17.6, 17), w=2.0)


def _ai(p):
    for k in range(3):
        a = math.radians(90 + 60 * k)
        p.line((12 - 7.8 * math.cos(a), 12 - 7.8 * math.sin(a)), (12 + 7.8 * math.cos(a), 12 + 7.8 * math.sin(a)), w=2.2)


def _bars(p):
    for x, y in ((4, 12.6), (9.9, 7.4), (15.8, 3.8)):
        p.solid(x, y, x + 4.2, 19.6, 1.0)


def _live(p):
    p.dot(12, 12, 2.3)
    for r in (5.2, 8.9):
        p.arc(12, 12, r, -42, 42)
        p.arc(12, 12, r, 138, 222)


def _flipv(p):
    p.line((8, 20), (8, 4.4))
    p.line((3.9, 8.4), (8, 4.2), (12.1, 8.4))
    p.line((16, 4), (16, 19.6))
    p.line((11.9, 15.6), (16, 19.8), (20.1, 15.6))


def _web(p):
    p.ring(12, 12, 8.4)
    p.line((3.8, 12), (20.2, 12))
    p.line(*[(12 + 3.9 * math.cos(math.radians(a)), 12 + 8.4 * math.sin(math.radians(a))) for a in range(0, 361, 12)], w=1.5)


def _package(p):
    p.box(4, 9, 20, 20, 1.2)
    p.box(3, 4, 21, 9, 1.0)
    p.line((9.8, 13), (14.2, 13))


def _slides(p):
    p.box(3, 4.2, 21, 15.6, 1.4)
    p.line((12, 15.8), (12, 18.4))
    p.line((7.8, 20.4), (12, 18.2), (16.2, 20.4))
    p.line((7, 11.8), (10.4, 8.6), (13, 10.8), (17, 7.6), w=1.5)


def _round(p):
    p.line((4.4, 20), (4.4, 13.4))
    p.arc(13.4, 13.4, 9, 180, 270)
    p.line((13.4, 4.4), (20, 4.4))


def _chamfer(p):
    p.line((4.4, 20), (4.4, 12.6), (12.6, 4.4), (20, 4.4))


def _paste(p):
    p.box(5, 5, 19, 20.6, 1.8)
    p.solid(8.6, 2.8, 15.4, 7, 1.2)
    p.line((12, 10), (12, 16.6), w=1.6)
    p.line((9, 13.8), (12, 16.8), (15, 13.8), w=1.6)


def _lock(p):
    p.solid(5, 10.6, 19, 20.4, 2)
    p.line((8, 11), (8, 8))
    p.arc(12, 8, 4, 180, 360)
    p.line((16, 8), (16, 11))


def _hide(p):
    _eye(p)
    p.line((5, 19.4), (19, 4.6), w=4.2, v=0)
    p.line((5, 19.4), (19, 4.6))


def _bulb(p):
    p.arc(12, 9.8, 6.2, 140, 400)
    p.line((8, 14.6), (9.2, 17))
    p.line((16, 14.6), (14.8, 17))
    p.line((9.4, 17.2), (14.6, 17.2))
    p.line((10.4, 20.4), (13.6, 20.4))


def _link(p):
    p.line((9.6, 14.4), (14.4, 9.6))
    p.line((10.6, 7.6), (13, 5.2), (16, 4.4), (18.8, 5.6), (19.6, 8.4), (18.6, 11.2), (16.4, 13.4))
    p.line((13.4, 16.4), (11, 18.8), (8, 19.6), (5.2, 18.4), (4.4, 15.6), (5.4, 12.8), (7.6, 10.6))


def _timeline(p):
    p.line((6.4, 4), (6.4, 20), w=1.5)
    for y in (5, 12, 19):
        p.dot(6.4, y, 2.4)
        p.line((11.4, y), (20, y))


def _record(p):
    p.ring(12, 12, 8.2)
    p.dot(12, 12, 4.6)


ACTIONS = {
    "folder": _folder, "file": _file, "save": _save, "export": _export, "pencil": _pencil, "search": _search, "refresh": _refresh,
    "restore": _restore, "undo": _undo, "redo": _redo, "copy": _copy, "warn": _warn, "list": _list, "x": _x, "check": _check,
    "cloud": _cloud, "scissors": _scissors, "grid": _grid, "table": _table, "stop": _stop, "keyboard": _keyboard, "star": _star,
    "starfill": _starfill, "target": _target, "trash": _trash, "book": _book, "spark": _spark, "gear": _gear, "clock": _clock,
    "play": _play, "prev": _prev, "swap": _swap, "right": _arrow(1, 0), "left": _arrow(-1, 0), "up": _arrow(0, -1), "down": _arrow(0, 1),
    "cright": _chev(1, 0), "cdown": _chev(0, 1), "cup": _chev(0, -1), "expand": _expand, "dots": _dots, "plus": _plus,
    "contrast": _contrast, "pause": _pause, "help": _help, "hash": _hash, "text": _text, "fx": _fx, "first": _first, "last": _last, "image": _image,
    "layers": _layers, "ruler": _ruler, "wave": _wave, "journal": _table2, "node": _node, "home": _home, "move": _move, "sliders": _sliders,
    "panel": _panel, "eye": _eye, "flask": _flask, "updown": _updown,
    "dashbox": _dashbox, "cube": _cube, "cursor": _cursor, "union": _union, "subtract": _subtract, "intersect": _intersect, "auto": _auto,
    "perp": _perp, "rect": _rect, "polygon": _polygon, "route": _route, "moveby": _moveby, "section": _section, "stitch": _stitch,
    "offset": _offset, "heat": _heat, "sum": _sum, "ai": _ai, "bars": _bars, "live": _live, "flipv": _flipv, "web": _web, "package": _package,
    "slides": _slides, "round": _round, "chamfer": _chamfer, "paste": _paste, "lock": _lock, "hide": _hide, "bulb": _bulb, "link": _link,
    "timeline": _timeline, "record": _record, "upright": _arrow(0.72, -0.72),
}

GLYPH = {
    "⇱": "folder", "⇩": "save", "⇓": "save", "⤓": "save", "⇑": "export", "✎": "pencil", "✏": "pencil", "✍": "pencil", "⌕": "search",
    "↻": "refresh", "⟳": "refresh", "↺": "restore", "⟲": "restore", "↶": "undo", "↷": "redo", "⧉": "copy", "⚠": "warn", "☰": "list",
    "✕": "x", "✗": "x", "×": "x", "✓": "check", "☁": "cloud", "✂": "scissors", "▦": "grid", "⊞": "grid", "▤": "table", "▥": "table",
    "■": "stop", "⌨": "keyboard", "☆": "star", "★": "starfill", "◎": "target", "⊙": "target", "⌖": "target", "⌫": "trash", "⌧": "trash",
    "❏": "book", "✧": "spark", "✸": "spark", "✺": "spark", "✦": "spark", "⚙": "gear", "◷": "clock", "▶": "play", "◀": "prev",
    "⇄": "swap", "⇆": "swap", "→": "right", "⇢": "right", "←": "left", "↑": "up", "↓": "down", "▸": "cright", "▾": "cdown", "▴": "cup",
    "⤢": "expand", "⋯": "dots", "…": "dots", "＋": "plus", "◐": "contrast", "‖": "pause", "?": "help", "？": "help", "＃": "hash", "#": "hash",
    "⇤": "first", "⇥": "last", "▨": "image", "▣": "image", "◫": "layers", "⟷": "ruler", "↔": "ruler", "∿": "wave", "≣": "journal", "≡": "journal",
    "◆": "node", "◧": "panel", "◉": "eye", "⚗": "flask", "↕": "updown", "⊚": "target", "◩": "layers", "✥": "move", "⌂": "home",
    # v0.116.0
    "⬚": "dashbox", "◈": "cube", "↖": "cursor", "⊕": "union", "⊖": "subtract", "⊗": "intersect", "⊛": "auto", "⟂": "perp", "⌘": "keyboard",
    "▭": "rect", "⬠": "polygon", "⊹": "route", "↦": "moveby", "⊟": "section", "◇": "stitch", "⫽": "offset", "⌗": "heat", "∑": "sum",
    "✱": "ai", "▮": "bars", "≈": "live", "⇅": "flipv", "⇋": "swap", "◍": "web", "✣": "move", "↗": "upright", "▢": "package", "⇪": "export",
    "◰": "slides", "◠": "round", "◣": "chamfer", "⇲": "expand", "⎘": "paste", "⇣": "paste", "≋": "list", "◙": "image", "⊤": "pencil",
    "⊘": "lock", "◌": "hide", "↧": "down", "☼": "bulb", "✚": "plus", "⊠": "link", "⚭": "link", "⋮": "timeline", "●": "record",
}


def split(text):
    """「⇩ 存圖」→ ("save", "存圖")。只認最前面單獨一個符號（後面是空格、或整串就是它）；其他的照原樣。"""
    s = str(text or "")
    t = s.lstrip(" \u3000")
    if not t:
        return "", s
    g = t[0]
    rest = t[1:].lstrip("\ufe0e\ufe0f")
    name = GLYPH.get(g)
    if name is None or (rest and rest[0] not in " \u3000" and g not in "＋★☆"):
        return "", s
    return name, rest.strip(" \u3000")


# ------------------------------------------------------------------------------------------------ 分析功能的小圖
def _sig(u, m, k):
    return 1 / (1 + math.exp(-max(min((u - m) * k, 60), -60)))


def _lor(u, m, g, a=1.0):
    return a / (1 + ((u - m) / g) ** 2)


DIM = 110                                                   # 淡的那一條（同一個顏色、比較透明）


def _f_view(p):
    p.curve(lambda u: 0.42 + 0.30 * math.sin(u * 7.2 + 0.4) * math.exp(-u * 0.6) + 0.16 * u)


def _f_tc(p):
    p.curve(lambda u: (0.62 + 0.3 * u) * _sig(u, 0.36, 60), y0=3, y1=19.5)
    p.dot(3 + 18 * 0.36, 19.5 - 16.5 * 0.36, 2.5)


def _f_mtc(p):
    p.curve(lambda u: 0.88 * _sig(u, 0.42, 26))
    p.curve(lambda u: 0.88 - 0.34 * (1 - _sig(u, 0.42, 26)), v=DIM)


def _f_hall(p):
    p.line((3.5, 19), (20.5, 5))
    p.curve(lambda u: 0.12 + 1.9 * (u - 0.5) ** 2, v=DIM)


def _f_two(p):
    p.curve(lambda u: 0.5 + 1.1 * (u - 0.5) - 2.6 * (u - 0.5) ** 3)
    p.dot(6.6, 6.6, 2.6)
    p.ring(17.4, 17.4, 2.2)


def _f_sdh(p):
    p.curve(lambda u: 0.5 + 0.46 * u ** 1.4 * math.sin(15 / (u + 0.42)), n=220)


def _f_wl(p):
    p.curve(lambda u: 0.88 - 0.72 * math.log1p(60 * (u - 0.5) ** 2) / math.log1p(15))


def _f_hc2(p):
    p.curve(lambda u: 0.92 * (1 - u ** 2) / (1 + 0.15 * u ** 2), x1=19)
    p.line((3, 3.5), (3, 20), (21, 20), v=DIM)


def _f_aniso(p):
    p.curve(lambda u: 0.94 * math.sqrt(max(0, 1 - u)), x1=19)
    p.curve(lambda u: 0.46 * (1 - u), x1=19, v=170)
    p.line((3, 3.5), (3, 20), (21, 20), v=DIM)


def _f_bkt(p):
    for k, v in ((1.0, DIM), (2.2, 180), (4.2, 255)):
        p.curve(lambda u, k=k: 0.94 * u ** k, v=v)


def _f_multi(p):
    for k, v in enumerate((255, 170, 100)):
        p.curve(lambda u, k=k: 0.2 + 0.62 * _sig(u, 0.26 + 0.2 * k, 24) + 0.08 * u, v=v)


def _f_fx(p):
    p.curve(lambda u: 0.14 + 0.78 * (1 - math.exp(-3.4 * u)))
    for u in (0.08, 0.3, 0.55, 0.85):
        p.dot(3 + 18 * u, 20 - 16 * (0.14 + 0.78 * (1 - math.exp(-3.4 * u))) + (1.7 if u in (0.3, 0.85) else -1.7), 1.8)


def _f_bg(p):
    p.curve(lambda u: 0.72 - 0.42 * u + _lor(u, 0.6, 0.05, 0.42), n=160)
    p.curve(lambda u: 0.62 - 0.42 * u, v=DIM, w=2.0)


def _f_cw(p):
    p.line((6.5, 20), (20.5, 4.5))
    p.line((3, 3.5), (3, 20), (21, 20), v=DIM)
    for x, y in ((10.2, 15.9), (13.8, 11.9), (17.4, 7.9)):
        p.dot(x, y, 1.9)


def _f_mh(p):
    p.curve(lambda u: 0.5 + 0.44 * math.tanh((u - 0.5 - 0.13) * 7), n=120)
    p.curve(lambda u: 0.5 + 0.44 * math.tanh((u - 0.5 + 0.13) * 7), n=120)


def _f_frac(p):
    p.ring(12, 12, 8.4)
    p.d.pieslice([(12 - 8.4) * SS, (12 - 8.4) * SS, (12 + 8.4) * SS, (12 + 8.4) * SS], -90, 150, fill=170)


def _f_g2d(p):
    p.curve(lambda u: 0.06 + _lor(u, 0.25, 0.035, 0.38) + _lor(u, 0.74, 0.05, 0.88), n=200)


def _f_peaks(p):
    p.curve(lambda u: 0.06 + _lor(u, 0.36, 0.05, 0.62) + _lor(u, 0.62, 0.05, 0.86), n=200)
    p.line((3, 20), (21, 20), v=DIM)


def _f_table(p):
    p.box(3.5, 4, 20.5, 20, 2)
    p.line((3.5, 9.3), (20.5, 9.3))
    p.line((3.5, 14.6), (20.5, 14.6), v=DIM)
    p.line((10, 4), (10, 20), v=DIM)


def _f_strain(p):
    p.line((4.5, 19.5), (19.5, 7))
    p.line((7, 4.5), (12.5, 20), v=DIM)
    p.dot(15.2, 14.6, 2.4)


def _f_map(p):
    for i in range(4):
        for j in range(4):
            v = (90, 130, 190, 255, 130, 255, 255, 170, 90, 230, 255, 130, 60, 110, 170, 90)[i * 4 + j]
            p.solid(3.4 + j * 4.5, 3.4 + i * 4.5, 7.2 + j * 4.5, 7.2 + i * 4.5, 0.9, v)


def _f_polar(p):
    n = 72
    p.poly(*[(12 + 9 * abs(math.cos(t)) ** 1.4 * math.cos(t) * 1.0, 12 + 9 * abs(math.cos(t)) ** 1.4 * math.sin(t)) for t in
             [2 * math.pi * k / n for k in range(n)]])
    p.line((12, 3), (12, 21), v=DIM)
    p.line((3, 12), (21, 12), v=DIM)


def _f_lines(p):
    for k, v in enumerate((255, 170, 110)):
        p.curve(lambda u, k=k: 0.04 + 0.26 * k + _lor(u, 0.34 + 0.13 * k, 0.05, 0.36), v=v, n=150)


def _f_steps(p):
    for x, r in ((5, 2.4), (12, 2.4), (19, 2.4)):
        p.dot(x, 16.5, r)
    p.line((5, 16.5), (19, 16.5))
    p.curve(lambda u: 0.62 + _lor(u, 0.5, 0.07, 0.34), v=150, n=120)


def _f_bars(p):
    for x, h in ((4, 8), (10, 13), (16, 10)):
        p.solid(x, 20 - h, x + 4, 20, 1.0, 170)
        p.line((x + 2, 20 - h - 3), (x + 2, 20 - h + 3))


def _f_control(p):
    p.line((3, 5.5), (21, 5.5), v=DIM)
    p.line((3, 18.5), (21, 18.5), v=DIM)
    q = [(4, 13), (8, 9.5), (12, 14), (16, 10.5), (20, 12.5)]
    p.line(*q)
    for x, y in q:
        p.dot(x, y, 1.6)


def _f_inverse(p):
    p.line((4, 19.5), (19.5, 5))
    p.line((3.5, 10), (14, 10), (14, 20), v=130)
    p.dot(14, 10.1, 2.5)


def _f_width(p):
    p.solid(8.5, 6, 15.5, 20, 1.0, 130)
    p.line((3, 20), (21, 20))
    p.line((8.5, 3.4), (15.5, 3.4))
    p.line((8.5, 2), (8.5, 4.8))
    p.line((15.5, 2), (15.5, 4.8))


def _f_fit(p):
    p.line((4, 19.5), (20, 4.5))
    for x, y in ((6, 15.6), (10.5, 15.2), (13.4, 9.0), (18, 8.2)):
        p.dot(x, y, 1.8)


def _f_trend(p):
    q = [(4, 7), (9, 9.5), (14, 8.5), (20, 15)]
    p.line(*q)
    for x, y in q:
        p.dot(x, y, 1.9)
    p.line((3, 20), (21, 20), v=DIM)


FEATURE = {
    "曲線檢視": _f_view, "光譜檢視": _f_peaks, "R–T 與 Tc": _f_tc, "M–T 與 Tc": _f_mtc, "R–H：磁阻與 Hall": _f_hall, "兩種載子擬合（ρxx + ρxy）": _f_two,
    "SdH 量子振盪（FFT、有效質量）": _f_sdh, "弱局域化 / 反弱局域化（HLN）": _f_wl, "Hc2(T) 相圖與 GL 擬合": _f_hc2, "Hc2 異向性（⊥ 與 ∥）": _f_aniso,
    "BKT 轉變（2D 超導）": _f_bkt, "多樣品 R–T 比較": _f_multi, "多樣品 M–T 比較": _f_multi, "自訂公式擬合": _f_fx, "扣基板背景": _f_bg, "背景扣除": _f_bg,
    "Curie–Weiss 擬合": _f_cw, "M–H 迴線": _f_mh, "超導體積分率（ZFC / FC）": _f_frac, "多檔峰值總表": _f_table, "石墨烯 G / 2D 峰": _f_g2d,
    "應變 / 摻雜分解（ωG–ω2D）": _f_strain, "Raman mapping（分布圖）": _f_map, "材料峰分析（選材料）": _f_peaks, "偏振（XX / XY、角度）": _f_polar,
    "線掃描 / 序列（色圖）": _f_lines, "依製程步驟比較（同一片）": _f_steps, "條件比較（平均 ± 標準差）": _f_bars, "管制圖（製程穩定度）": _f_control,
    "反推蝕刻時間": _f_inverse, "線寬比較": _f_width, "多時間線性擬合": _f_fit, "蝕刻速率趨勢": _f_trend,
}

# ------------------------------------------------------------------------------------------------ 製程步驟的圖示（v0.114.0）
# 每一種步驟一個樣子，畫的是那一步真的在做的事（下面那條橫線 = 基板）。時間軸、步驟的細節用。
def _s_base(p, y=19.4, x0=3.4, x1=20.6):
    p.line((x0, y), (x1, y))


def _s_transfer(p):
    p.poly((12, 3.6), (20, 7.6), (12, 11.6), (4, 7.6))
    p.line((4, 12), (12, 16), (20, 12))
    p.line((4, 16.2), (12, 20.2), (20, 16.2))


def _s_cover(p):
    p.solid(3.4, 6.2, 20.6, 10.6, 1.6)
    p.box(6.6, 13.2, 17.4, 16.6, 1.0)
    _s_base(p, 20.0)


def _s_marker(p):
    p.line((12, 5.6), (12, 18.4), w=3.2)
    p.line((5.6, 12), (18.4, 12), w=3.2)
    for x, y in ((3.6, 3.6), (20.4, 3.6), (3.6, 20.4), (20.4, 20.4)):
        p.dot(x, y, 1.5)


def _s_contact(p):
    p.solid(2.8, 7.4, 8.4, 16.6, 1.2)
    p.solid(15.6, 7.4, 21.2, 16.6, 1.2)
    p.line((8.4, 12), (15.6, 12), w=2.4)


def _s_gate(p):
    p.solid(6.6, 4.2, 17.4, 8.6, 1.2)
    p.line((12, 8.6), (12, 13.4))
    p.line((3.6, 14.4), (20.4, 14.4))
    _s_base(p, 19.2)


def _s_litho(p):
    p.solid(3.4, 4.0, 9.0, 6.8, 0.8)
    p.solid(15.0, 4.0, 20.6, 6.8, 0.8)
    p.line((12, 4.2), (12, 13.6))
    p.line((9.0, 10.8), (12, 13.8), (15.0, 10.8))
    _s_base(p)


def _s_plasma(p):
    p.ring(12, 12, 4.2)
    for k in range(8):
        a = math.radians(45 * k)
        p.line((12 + 7.2 * math.cos(a), 12 + 7.2 * math.sin(a)), (12 + 9.6 * math.cos(a), 12 + 9.6 * math.sin(a)))


def _s_etch(p):
    p.line((12, 3.4), (12, 13.6))
    p.line((8.8, 10.4), (12, 13.8), (15.2, 10.4))
    p.line((3.0, 13.4), (6.2, 13.4), (6.2, 19.6), (17.8, 19.6), (17.8, 13.4), (21.0, 13.4))


def _s_mill(p):
    for x in (4.6, 10.0, 15.4):
        p.line((x, 4.0), (x + 3.4, 12.4))
        p.line((x + 0.4, 11.2), (x + 3.5, 12.8), (x + 4.6, 9.4))
    _s_base(p)


def _s_deposit(p):
    for x, y in ((6.4, 4.8), (12, 7.4), (17.6, 4.8), (8.8, 10.8), (15.2, 10.8)):
        p.dot(x, y, 1.5)
    p.solid(3.4, 14.8, 20.6, 19.8, 1.4)


def _s_lift(p):
    p.line((12, 14.0), (12, 3.8))
    p.line((8.4, 7.4), (12, 3.8), (15.6, 7.4))
    p.solid(3.4, 16.0, 8.6, 19.8, 0.8)
    p.solid(15.4, 16.0, 20.6, 19.8, 0.8)


def _s_afm(p):
    p.line((3.6, 5.0), (15.4, 5.0), w=2.4)
    p.fill((11.6, 5.0), (18.0, 5.0), (14.8, 12.8))
    p.line((3.4, 18.6), (8.4, 18.6), (10.0, 15.6), (18.0, 15.6), (19.4, 18.6), (20.8, 18.6))


def _s_raman(p):
    p.curve(lambda u: _lor(u, 0.34, 0.05, 0.55) + _lor(u, 0.70, 0.05, 1.0))


def _s_measure(p):
    p.line((4.0, 3.8), (4.0, 20.0), (20.6, 20.0))
    p.line((7.0, 16.6), (10.4, 16.6), (12.4, 9.0), (20.0, 5.4))


def _s_bond(p):
    p.solid(2.8, 16.2, 8.6, 20.0, 0.8)
    p.solid(15.4, 12.6, 21.2, 20.0, 0.8)
    p.line((5.8, 15.6), (6.6, 8.4), (10.6, 4.8), (15.6, 6.4), (18.2, 12.0))


def _s_bars(p):
    p.solid(3.8, 12.6, 7.8, 20.0, 0.8)
    p.solid(10.0, 7.6, 14.0, 20.0, 0.8)
    p.solid(16.2, 4.0, 20.2, 20.0, 0.8)


def _s_other(p):
    p.dot(12, 12, 3.6)


STEP = {
    "design": _pencil, "transfer": _s_transfer, "cover": _s_cover, "cleaning": _spark, "marker": _s_marker, "contact": _s_contact,
    "top_gate": _s_gate, "litho_group": _s_litho, "lithography": _s_litho, "plasma": _s_plasma, "rie": _s_etch, "icp": _s_etch,
    "ion_mill": _s_mill, "deposit": _s_deposit, "liftoff": _s_lift, "afm": _s_afm, "raman": _s_raman, "inspection": _eye,
    "measurement": _s_measure, "bonding": _s_bond, "analysis": _s_bars, "other": _s_other,
}


_MASK = {}


def mask(name, size):
    """→ 單色遮罩（L，size × size）。沒有這個圖 → None。"""
    k = (name, int(size))
    if k not in _MASK:
        fn = STEP.get(name[5:], _s_other) if name.startswith("step:") else ACTIONS.get(name) or FEATURE.get(name)
        if fn is None:
            return None
        from PIL import Image
        p = Pen(1.9 if size <= 16 else 1.7)
        fn(p)
        _MASK[k] = p.im.resize((k[1], k[1]), getattr(getattr(Image, "Resampling", Image), "LANCZOS"))
    return _MASK[k]


def image(name, size, color, height=None):
    """→ PIL 圖（RGBA）；height：上下補空白到這麼高（和旁邊的字一樣高，按鈕高度才不會變）。"""
    m = mask(name, size)
    if m is None:
        return None
    from PIL import Image

    from .colors import to_rgb
    h = max(int(height or size), int(size))
    im = Image.new("RGBA", (int(size), h), (0, 0, 0, 0))
    solid = Image.new("RGBA", (int(size), int(size)), to_rgb(color) + (255,))
    solid.putalpha(m)
    im.paste(solid, (0, (h - int(size)) // 2))
    return im


def flat(im, on):
    """半透明的圖放在 on 這個顏色上 → 不透明的圖（on 空的 = 照原樣）。"""
    if not on:
        return im
    from PIL import Image

    from .colors import to_rgb
    base = Image.new("RGB", im.size, to_rgb(on))
    base.paste(im, (0, 0), im)
    return base


def hexof(widget, c):
    """系統的顏色名稱（Windows 沒有設底色的視窗是 SystemButtonFace）→ #rrggbb：圖示、圓角方塊要先和底色混好（v0.120：以前這種視窗會出錯）。"""
    c = str(c or "")
    if c and not c.startswith("#"):
        try:
            return "#%02x%02x%02x" % tuple(v >> 8 for v in widget.winfo_rgb(c))
        except Exception:                                    # noqa: BLE001（不認得就照原樣）
            pass
    return c


def photo(widget, name, size, color, height=None, on=None):
    """→ 圖（每個 Tk 視窗快取一份；沒有這個圖 → None）。
    on = 底下是什麼顏色：先混好、變成不透明的圖。知道底色就要給：半透明的圖 Tk 每次都要把畫面讀回來混色，切頁會慢好幾倍。"""
    root = widget._root()
    cache = root.__dict__.setdefault("_magic_icons", {})
    on = hexof(widget, on) if on else on
    k = (name, int(size), color, height, on)
    if k not in cache:
        im = image(name, size, color, height)
        if im is None:
            return None
        if on:
            im = flat(im, on)
        from PIL import ImageTk
        cache[k] = ImageTk.PhotoImage(im, master=root)
    return cache[k]
