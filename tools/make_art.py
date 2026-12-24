"""產生軟體的圖（v0.106.0「薄膜」；開發用）：首頁大圖 assets/hero.jpg、軟體圖示 assets/icon*.png / .ico / .icns。

    python tools/make_art.py

不是照片：薄片的形狀是亂數多邊形（邊沿著 30° 的倍數，像六方晶體裂開的樣子），顏色是 core/film.py 算的
hBN 在 285 nm SiO₂/Si 上的干涉色（重疊的地方厚度相加）。改了 film.py 的公式要重跑。
"""
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from magic.core import film  # noqa: E402

OUT = os.path.join(ROOT, "assets")
LANCZOS = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
# (中心 x, y, 大小, 亂數種子, 轉幾度, 厚度 nm, 長寬比)：在 1360 × 300 的格子上
FLAKES = [(820, 150, 112, 3, 12, 12, 1.7), (905, 130, 60, 8, 12, 16, 1.8), (965, 160, 34, 4, 12, 60, 1.6), (1190, 92, 70, 11, 40, 150, 1.3),
          (1222, 100, 32, 5, 40, 35, 1.4), (630, 236, 30, 21, 70, 8, 2.0), (1075, 246, 42, 33, -20, 75, 2.2), (566, 62, 18, 41, 30, 25, 1.2),
          (1300, 236, 30, 13, 0, 14, 1.5), (716, 58, 9, 2, 0, 100, 1), (1012, 48, 13, 7, 50, 140, 2), (470, 250, 9, 9, 20, 18, 1.4), (1338, 40, 14, 17, 15, 90, 1.6)]


def flake(cx, cy, r, seed, rot, stretch):
    rs = np.random.RandomState(seed)
    ang = np.deg2rad(np.arange(0, 360, 30) + rot)
    h = r * (0.75 + 0.5 * rs.rand(12))
    h[rs.rand(12) < .45] *= 1.6
    th = np.linspace(0, 2 * np.pi, 2000)
    t = np.stack([np.cos(th), np.sin(th)], 1)
    q = t @ np.stack([np.cos(ang), np.sin(ang)], 0)
    p = t * np.min(np.where(q > 1e-3, h / np.maximum(q, 1e-3), 1e9), 1)[:, None]
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    p = p @ np.array([[c, s], [-s, c]])
    p[:, 0] *= stretch
    p = p @ np.array([[c, -s], [s, c]])
    return [(cx + x, cy + y) for x, y in p]


def scene(w, h, flakes, k, ss=2):
    """w × h（輸出像素）的一張「顯微鏡下的薄片」；k = 每一格幾個像素。"""
    ww, hh = w * ss, h * ss
    thick = np.zeros((hh, ww), np.float32)
    edge = Image.new("L", (ww, hh), 0)
    ed = ImageDraw.Draw(edge)
    for cx, cy, r, seed, rot, nm, st in flakes:
        p = [(x * k * ss, y * k * ss) for x, y in flake(cx, cy, r, seed, rot, st)]
        m = Image.new("L", (ww, hh), 0)
        ImageDraw.Draw(m).polygon(p, fill=1)
        thick[np.asarray(m, bool)] += nm
        ed.line(p + [p[0]], fill=75, width=max(1, int(ss * k)))
    lut = film.rgb(np.linspace(0, 400, 4001))
    im = lut[np.clip((thick * 10).astype(int), 0, 4000)]
    im = im * (1 - np.asarray(edge.filter(ImageFilter.GaussianBlur(ss * k * .6)), float)[..., None] / 255)
    x = np.linspace(0, 1, ww)[None, :, None]
    y = np.linspace(0, 1, hh)[:, None, None]
    shade = 1 - 0.42 * np.clip((0.62 - x) / 0.62, 0, 1) ** 1.3 - 0.16 * (y - 0.45) ** 2       # 左邊暗一點：放標題
    return Image.fromarray((np.clip(im * shade, 0, 1) * 255).astype("uint8")).resize((w, h), LANCZOS)


def icon(n):
    """軟體圖示：深色圓角方塊裡一片三層的薄片＋一點星光。"""
    s = 1024
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    base = Image.new("RGB", (s, s))
    sub = np.asarray(film.rgb(0)[0])
    yy = np.linspace(1.04, 0.80, s)[:, None, None]
    base = Image.fromarray((np.clip(sub * yy * np.ones((s, s, 1)), 0, 1) * 255).astype("uint8"))
    d = ImageDraw.Draw(base)

    def hexa(cx, cy, r, cut, nm, rot=0):
        p = []
        for k in range(6):
            a = math.radians(60 * k + rot)
            q = r * (cut[k] if cut else 1)
            p.append((cx + q * math.cos(a), cy + q * math.sin(a)))
        c = tuple(int(v * 255) for v in film.rgb(nm)[0])
        d.polygon(p, fill=c)
        d.line(p + [p[0], p[1]], fill=tuple(int(v * 0.72) for v in c), width=10, joint="curve")
    hexa(492, 560, 400, (1.0, .88, 1.02, .98, .86, 1.0), 15, 8)
    hexa(560, 520, 262, (1.0, 1.0, .9, 1.04, .94, 1.0), 42, 8)
    hexa(618, 478, 138, (1.0, .92, 1.0, 1.04, .9, 1.0), 84, 8)
    q = []
    for k in range(8):
        r = 132 if k % 2 == 0 else 36
        q.append((812 + r * math.sin(math.pi * k / 4), 214 - r * math.cos(math.pi * k / 4)))
    d.polygon(q, fill=(255, 255, 255))
    m = Image.new("L", (s, s), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, s - 1, s - 1], radius=232, fill=255)
    im.paste(base, (0, 0), m)
    return im.resize((n, n), LANCZOS)


def main():
    k = 2.0
    scene(int(1360 * k), int(300 * k), FLAKES, k, ss=2).save(os.path.join(OUT, "hero.jpg"), quality=86, optimize=True, progressive=False)
    for n in (40, 64, 128, 256, 512):
        icon(n).save(os.path.join(OUT, f"icon_{n}.png"))
    icon(256).save(os.path.join(OUT, "icon.ico"), sizes=[(v, v) for v in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    icon(1024).save(os.path.join(OUT, "icon.icns"))
    for f in sorted(os.listdir(OUT)):
        print(f, os.path.getsize(os.path.join(OUT, f)) // 1024, "KB")


if __name__ == "__main__":
    main()
