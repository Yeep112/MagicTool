"""AFM 3D 高度圖（像 Gwyddion 的 3D 視窗）：只用 numpy + PIL 畫，不用 OpenGL。

做法：高度圖每一點投影到螢幕（正投影，方位角 az、仰角 el），相鄰點之間在螢幕上超過 1 pixel 就補點，
每一點畫 2×2、用 z-buffer 留最靠近的（台階的側壁也不會破洞）；四邊加裙邊（樣品塊的側面）。
顏色 = 色盤（afmhot…）× 光影（法向量 · 光的方向，光固定在左上前方）。同時記下每個螢幕 pixel 是哪一個點（滑鼠讀值用）。
另外有高度平面的分析（平面以上的面積、體積、平均高度；自動找台階 = Otsu 把高度分兩群）。

全部不碰 Tk：可以在背景執行緒算；GUI 只負責把結果貼到畫布上。
"""
from __future__ import annotations

import math

import numpy as np

LIGHT = np.array([-0.45, 0.55, 0.70])
LIGHT = LIGHT / np.linalg.norm(LIGHT)
MAX_POINTS = 3_000_000


def _lut(cmap):
    try:
        import matplotlib
        cm = matplotlib.colormaps.get_cmap(cmap)
    except Exception:
        import matplotlib
        cm = matplotlib.colormaps.get_cmap("afmhot")
    return (np.asarray(cm(np.linspace(0, 1, 256)))[:, :3] * 255.0).astype(np.float32)


def nice(v):
    """1、2、5 × 10ⁿ 裡最接近（不超過）的整齊數字。"""
    if not np.isfinite(v) or v <= 0:
        return 0.0
    e = math.floor(math.log10(v))
    for m in (5, 2, 1):
        if m * 10 ** e <= v * 1.0000001:
            return m * 10 ** e
    return 10 ** e


def fmt_len(um):
    """長度標籤：µm（很小的用 nm）。"""
    if um >= 1:
        return f"{um:.3g} µm"
    return f"{um * 1000:.3g} nm"


class Scene:
    """一張高度圖：z（img.unit，通常 nm）、xreal × yreal（µm）。色盤範圍預設 1–99.5 %。"""

    def __init__(self, z, xreal, yreal, unit="nm", cmap="afmhot", clip=(1.0, 99.5)):
        z = np.asarray(z, float)
        if z.ndim != 2 or z.size < 4:
            raise ValueError("要二維的高度圖")
        fill = np.nanmedian(z) if np.isfinite(z).any() else 0.0
        self.z = np.where(np.isfinite(z), z, fill)
        self.H, self.W = self.z.shape
        self.xreal, self.yreal = float(xreal), float(yreal)
        self.unit = unit or "nm"
        self.to_um = {"nm": 1e-3, "µm": 1.0, "um": 1.0, "pm": 1e-6, "Å": 1e-4, "m": 1e6}.get(self.unit, 1e-3)
        lo, hi = np.percentile(self.z, clip)
        if hi - lo <= 1e-12:
            lo, hi = float(self.z.min()), float(self.z.max()) + 1e-9
        self.lo, self.hi = float(lo), float(hi)
        self.cmap = cmap
        self._lut = None
        self._grids = {}

    # ------------------------------------------------------------------ 取樣
    def grid(self, n):
        """長邊最多 n 點：區塊平均（比原本小時用原本的）。→ (Z (n_r × n_c，原本的單位), 每一列 / 行在原圖的位置)。"""
        n = int(max(8, n))
        key = n
        if key in self._grids:
            return self._grids[key]
        H, W = self.H, self.W
        f = max(1, int(math.ceil(max(H, W) / n)))
        if f == 1:
            Z = self.z
            rows, cols = np.arange(H), np.arange(W)
        else:
            Hc, Wc = H // f * f, W // f * f
            Z = self.z[:Hc, :Wc].reshape(Hc // f, f, Wc // f, f).mean(axis=(1, 3))
            rows = np.arange(Z.shape[0]) * f + f // 2
            cols = np.arange(Z.shape[1]) * f + f // 2
        out = (Z, rows, cols)
        if len(self._grids) > 4:
            self._grids.pop(next(iter(self._grids)))
        self._grids[key] = out
        return out

    def lut(self, cmap=None):
        cmap = cmap or self.cmap
        if self._lut is None or self._lut[0] != cmap:
            self._lut = (cmap, _lut(cmap))
        return self._lut[1]

    def zfactor(self, zscale="auto"):
        """幾何上 z 放大幾倍（1 = 真實比例）。auto：高低差畫成長邊的 25 %。"""
        span = max(self.xreal, self.yreal)
        zr = (self.hi - self.lo) * self.to_um
        if zscale in (None, "auto", "自動"):
            return 0.25 * span / zr if zr > 0 else 1.0
        return float(zscale)


def _rot(az, el):
    a, e = math.radians(az), math.radians(el)
    return math.cos(a), math.sin(a), math.cos(e), math.sin(e)


def project(xyz, az, el):
    """世界座標（µm，z 已放大）→ (u 右, v 上, depth 朝向觀看者)。"""
    ca, sa, ce, se = _rot(az, el)
    x, y, z = xyz[..., 0], xyz[..., 1], xyz[..., 2]
    x1 = x * ca - y * sa
    y1 = x * sa + y * ca
    return x1, y1 * se + z * ce, -y1 * ce + z * se


class View:
    """一次畫圖的投影：世界座標（µm、z 已放大）↔ 螢幕 pixel。"""

    def __init__(self, scene, w, h, az, el, zscale="auto", zoom=1.0, pan=(0.0, 0.0), margin=0.14):
        self.scene, self.w, self.h = scene, int(w), int(h)
        self.az, self.el = float(az), float(np.clip(el, 0.0, 90.0))
        self.zf = scene.zfactor(zscale)
        self.base = -0.06 * max(scene.xreal, scene.yreal)          # 樣品塊的底（比最低點再低一點）
        sx, sy = scene.xreal / 2, scene.yreal / 2
        top = (scene.hi - scene.lo) * scene.to_um * self.zf
        corners = np.array([[x, y, z] for x in (-sx, sx) for y in (-sy, sy) for z in (self.base, top)], float)
        u, v, _ = project(corners, self.az, self.el)
        du, dv = max(u.max() - u.min(), 1e-9), max(v.max() - v.min(), 1e-9)
        self.s = min(w * (1 - 2 * margin) / du, h * (1 - 2 * margin) / dv) * float(zoom)
        self.cu = (u.max() + u.min()) / 2
        self.cv = (v.max() + v.min()) / 2
        self.pan = (float(pan[0]), float(pan[1]))
        self.top = top

    def world_z(self, zraw):
        return (np.asarray(zraw, float) - self.scene.lo) * self.scene.to_um * self.zf

    def to_screen(self, xyz):
        u, v, d = project(np.asarray(xyz, float), self.az, self.el)
        return (self.w / 2 + (u - self.cu) * self.s + self.pan[0],
                self.h / 2 - (v - self.cv) * self.s + self.pan[1], d)


def _xy(scene, rows, cols):
    """原圖的列 / 行位置（pixel 中心）→ 世界 x, y（µm；第 0 列在上面 = y 最大，正上方看和 2D 影像一樣）。"""
    x = -scene.xreal / 2 + (cols + 0.5) * scene.xreal / scene.W
    y = scene.yreal / 2 - (rows + 0.5) * scene.yreal / scene.H
    return x, y


def render(scene, w, h, az=-55.0, el=32.0, zscale="auto", zoom=1.0, pan=(0.0, 0.0), n=None, light=True,
           cmap=None, plane=None, axes=True, bg=(255, 255, 255), marks=(), font_px=13, skirt=True, line=None, box=None,
           excl=(), plines=()):
    """→ dict(img: PIL RGB, idx: (h, w) 原圖的 flat 編號或 -1, view: View, n: 用了幾點)。
    n = 長邊取樣幾點（None：依畫面大小，最多 ~畫面寬）。plane = 高度平面（原本的單位）或 None。
    marks = [(列, 行, 標籤)]：畫在表面上的點（兩點量高度差）。"""
    from PIL import Image
    w, h = int(max(16, w)), int(max(16, h))
    vw = View(scene, w, h, az, el, zscale, zoom, pan)
    if n is None:
        n = int(min(max(scene.H, scene.W), max(64, 0.9 * max(w, h) * max(1.0, zoom))))
    Z, rows, cols = scene.grid(n)
    nr, nc = Z.shape
    X, Y = _xy(scene, rows[:, None].astype(float), cols[None, :].astype(float))
    X = np.broadcast_to(X, Z.shape)
    Y = np.broadcast_to(Y, Z.shape)
    Zw = vw.world_z(Z)
    # 顏色：色盤 × 光影
    lut = scene.lut(cmap)
    t = np.clip((Z - scene.lo) / (scene.hi - scene.lo), 0, 1)
    col = lut[(t * 255).astype(np.int32)]
    if light:
        dxw = scene.xreal / max(nc, 1)
        dyw = scene.yreal / max(nr, 1)
        gy, gx = np.gradient(Zw, dyw, dxw)
        gy = -gy                                                  # 列往下 = y 變小
        nrm = np.stack([-gx, -gy, np.ones_like(gx)], axis=-1)
        nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
        shade = 0.42 + 0.58 * np.clip(nrm @ LIGHT, 0, 1)
        col = col * shade[..., None]
    if plane is not None:                                         # 平面以下：偏藍、暗一點
        below = Z < plane
        col = np.where(below[..., None], col * 0.55 + np.array([40, 90, 200], np.float32) * 0.45, col)
    idx = (rows[:, None] * scene.W + cols[None, :]).astype(np.int64)
    idx = np.broadcast_to(idx, Z.shape)
    px, py, dep = vw.to_screen(np.stack([X, Y, Zw], axis=-1))
    P = [np.stack([px.ravel(), py.ravel(), dep.ravel()], axis=1)]
    C = [col.reshape(-1, 3)]
    I = [idx.ravel()]
    # 相鄰點之間補點（螢幕上 > 1 pixel：台階的側壁、放大時）
    for a_sl, b_sl in (((slice(None), slice(0, -1)), (slice(None), slice(1, None))),
                       ((slice(0, -1), slice(None)), (slice(1, None), slice(None)))):
        ax_, ay_, ad_ = px[a_sl].ravel(), py[a_sl].ravel(), dep[a_sl].ravel()
        bx_, by_, bd_ = px[b_sl].ravel(), py[b_sl].ravel(), dep[b_sl].ravel()
        L = np.hypot(bx_ - ax_, by_ - ay_)
        m = np.clip(np.ceil(L / 0.9).astype(np.int64) - 1, 0, 64)
        sel = m > 0
        tot = int(m[sel].sum())
        if not tot:
            continue
        if tot > MAX_POINTS:
            m = np.minimum(m, max(1, int(m.max() * MAX_POINTS / tot)))
            tot = int(m[sel].sum())
        e = np.repeat(np.nonzero(sel)[0], m[sel])
        k = np.arange(tot) - np.repeat(np.cumsum(m[sel]) - m[sel], m[sel]) + 1
        tt = (k / np.repeat(m[sel] + 1, m[sel]))[:, None]
        pa = np.stack([ax_[e], ay_[e], ad_[e]], axis=1)
        pb = np.stack([bx_[e], by_[e], bd_[e]], axis=1)
        P.append(pa + (pb - pa) * tt)
        ca, cb = col[a_sl].reshape(-1, 3)[e], col[b_sl].reshape(-1, 3)[e]
        C.append(ca + (cb - ca) * tt)
        ia, ib = idx[a_sl].ravel()[e], idx[b_sl].ravel()[e]
        I.append(np.where(tt[:, 0] < 0.5, ia, ib))
    # 裙邊：四邊往下到樣品塊的底
    if skirt and vw.el < 89.5:
        edge = [(np.s_[0, :]), (np.s_[-1, :]), (np.s_[:, 0]), (np.s_[:, -1])]
        for sl in edge:
            ex, ey, ez = X[sl], Y[sl], Zw[sl]
            ec = col[sl] * 0.5 + 38.0                              # 側面：暗一點（黑色的基板也看得到邊）
            top_s = vw.to_screen(np.stack([ex, ey, ez], axis=-1))
            bot_s = vw.to_screen(np.stack([ex, ey, np.full_like(ez, vw.base)], axis=-1))
            L = np.abs(bot_s[1] - top_s[1])
            mm = np.clip(np.ceil(L / 0.9).astype(np.int64), 1, 2000)
            tot = int(mm.sum())
            if tot > MAX_POINTS // 4:
                continue
            e = np.repeat(np.arange(len(ex)), mm)
            k = np.arange(tot) - np.repeat(np.cumsum(mm) - mm, mm)
            tt = (k / np.repeat(mm, mm))[:, None]
            pa = np.stack([top_s[0][e], top_s[1][e], top_s[2][e]], axis=1)
            pb = np.stack([bot_s[0][e], bot_s[1][e], bot_s[2][e]], axis=1)
            P.append(pa + (pb - pa) * tt)
            C.append(ec[e] * (1.0 - 0.35 * tt))
            I.append(np.full(tot, -1, np.int64))
    P = np.concatenate(P)
    C = np.concatenate(C)
    I = np.concatenate(I)
    # z-buffer：每一點 2×2，同一個 pixel 留最靠近的
    ix = np.floor(P[:, 0]).astype(np.int64)
    iy = np.floor(P[:, 1]).astype(np.int64)
    order = np.argsort(-P[:, 2])
    ix, iy, C, I = ix[order], iy[order], C[order], I[order]
    offs_x = np.array([0, 1, 0, 1])
    offs_y = np.array([0, 0, 1, 1])
    xx = ix[:, None] + offs_x[None, :]                            # (點, 4)：攤平後就是「靠近的點先、再依偏移」
    yy = iy[:, None] + offs_y[None, :]
    ok = ((xx >= 0) & (xx < w) & (yy >= 0) & (yy < h)).ravel()
    pix = (yy * w + xx).ravel()[ok]
    src = np.repeat(np.arange(len(ix)), 4)[ok]
    upix, first = np.unique(pix, return_index=True)
    img = np.empty((h * w, 3), np.uint8)
    img[:] = np.asarray(bg, np.uint8)
    img[upix] = np.clip(C[src[first]], 0, 255).astype(np.uint8)
    ibuf = np.full(h * w, -1, np.int64)
    ibuf[upix] = I[src[first]]
    base = Image.fromarray(img.reshape(h, w, 3), "RGB")
    res = {"base": base, "idx": ibuf.reshape(h, w), "view": vw, "n": max(nr, nc), "points": len(P)}
    res["img"] = draw_overlays(res, axes=axes, plane=plane, marks=marks, line=line, box=box, font_px=font_px, bg=bg,
                               excl=excl, plines=plines)
    return res


def draw_overlays(res, axes=True, plane=None, marks=(), line=None, box=None, font_px=13, bg=(255, 255, 255), excl=(),
                  plines=()):
    """在畫好的表面（res["base"]）上重畫軸、比例尺、平面的框、A / B、剖面線、框的範圍 → 新的 PIL 圖。
    只改這些（例如拖剖面線）時不用重畫整個表面，幾 ms 就好。
    excl = 排除的框（紅）；plines = 平行的剖面線（細的，主線 line 畫在中間）。"""
    im = res["base"].copy()
    if axes or plane is not None or marks or line or box or excl or plines:
        _overlay(im, res["view"], res["view"].scene, axes, plane, marks, font_px, bg, line=line, box=box, excl=excl,
                 plines=plines)
    return im


_FONTS = {}


def _font(px):
    px = int(px)
    if px not in _FONTS:
        _FONTS[px] = _load_font(px)
    return _FONTS[px]


def _load_font(px):
    from PIL import ImageFont
    try:
        from matplotlib import font_manager
        return ImageFont.truetype(font_manager.findfont("DejaVu Sans"), int(px))
    except Exception:
        try:
            return ImageFont.load_default(size=int(px))
        except TypeError:
            return ImageFont.load_default()


def _surface_pts(vw, scene, rows, cols, lift=0.0):
    """原圖上的一串（列, 行）（可以是小數）→ 螢幕座標（沿著表面的高度，雙線性）。"""
    from scipy.ndimage import map_coordinates
    rows = np.clip(np.asarray(rows, float), 0, scene.H - 1)
    cols = np.clip(np.asarray(cols, float), 0, scene.W - 1)
    zz = map_coordinates(scene.z, [rows, cols], order=1, mode="nearest")
    x, y = _xy(scene, rows, cols)
    zw = vw.world_z(zz) + lift
    u, v, _ = vw.to_screen(np.stack([x, y, zw], axis=-1))
    return list(zip(u.tolist(), v.tolist()))


def _box_pts(vw, scene, box, lift, m=80):
    (r0, c0), (r1, c1) = box
    ra, rb = sorted((float(r0), float(r1)))
    ca, cb = sorted((float(c0), float(c1)))
    rr = np.concatenate([np.full(m, ra), np.linspace(ra, rb, m), np.full(m, rb), np.linspace(rb, ra, m)])
    cc = np.concatenate([np.linspace(ca, cb, m), np.full(m, cb), np.linspace(cb, ca, m), np.full(m, ca)])
    return _surface_pts(vw, scene, rr, cc, lift)


def _overlay(im, vw, scene, axes, plane, marks, font_px, bg, line=None, box=None, excl=(), plines=()):
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    dark = sum(bg) < 300
    ink = (235, 235, 235) if dark else (40, 40, 48)
    f = _font(font_px)
    sx, sy = scene.xreal / 2, scene.yreal / 2
    base = vw.base

    def S(x, y, z):
        u, v, _ = vw.to_screen(np.array([x, y, z], float))
        return float(u), float(v)
    if axes:
        cs = {(i, j): S(i * sx, j * sy, base) for i in (-1, 1) for j in (-1, 1)}
        # 前面的兩條底邊（螢幕上最下面的那個角接出去的兩條）
        low = max(cs, key=lambda k: cs[k][1])
        nx_, ny_ = (-low[0], low[1]), (low[0], -low[1])
        for other, lab, length in ((nx_, "x", scene.xreal), (ny_, "y", scene.yreal)):
            a, b = cs[low], cs[other]
            d.line([a, b], fill=ink, width=1)
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            ox = (mx - im.width / 2)
            txt = f"{lab}: {fmt_len(length)}"
            tw = d.textlength(txt, font=f)
            d.text((mx - tw / 2 + (0.08 * ox), my + font_px * 0.5), txt, fill=ink, font=f)
        # z 比例尺：最右邊那個角的垂直線，標最低、最高
        right = max(cs, key=lambda k: cs[k][0])
        x0, y0 = right[0] * sx, right[1] * sy
        z_lo, z_hi = 0.0, vw.top
        a, b = S(x0, y0, z_lo), S(x0, y0, z_hi)
        if abs(a[1] - b[1]) > 6:
            d.line([a, b], fill=ink, width=1)
            for (u, v), val in ((a, scene.lo), (b, scene.hi)):
                d.line([(u, v), (u + 6, v)], fill=ink, width=1)
                d.text((u + 9, v - font_px * 0.6), f"{val:.3g} {scene.unit}", fill=ink, font=f)
    if plane is not None:
        zp = float(vw.world_z(plane))
        pts = [S(i * sx, j * sy, zp) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        d.line(pts + [pts[0]], fill=(30, 144, 255), width=2)
        d.text((pts[0][0] + 4, pts[0][1] + 2), f"{plane:.3g} {scene.unit}",
               fill=(30, 110, 230), font=f)
    lift = 0.004 * max(scene.xreal, scene.yreal)                  # 畫在表面上一點點（不要被表面的雜訊蓋掉）
    if box:                                                        # 框的範圍（自動找台階只算這裡）
        pts = _box_pts(vw, scene, box, lift)
        d.line(pts, fill=(255, 255, 255), width=5)
        d.line(pts, fill=(22, 163, 74), width=3)
        u, v = pts[0]
        d.text((u + 4, v + 2), "框", fill=(22, 163, 74), font=f)
    for bx in excl or ():                                          # 排除的框（髒點、刮痕）：紅框 + 對角線
        pts = _box_pts(vw, scene, bx, lift, m=40)
        d.line(pts, fill=(255, 255, 255), width=5)
        d.line(pts, fill=(220, 38, 38), width=3)
        q = len(pts) // 4
        d.line([pts[0], pts[2 * q]], fill=(220, 38, 38), width=1)
        d.line([pts[q], pts[3 * q]], fill=(220, 38, 38), width=1)
        u, v = pts[0]
        d.text((u + 4, v + 2), "✕", fill=(220, 38, 38), font=f)
    for (r0, c0), (r1, c1) in plines or ():                        # 平行的剖面線（細）
        pts = _surface_pts(vw, scene, np.linspace(r0, r1, 80), np.linspace(c0, c1, 80), lift)
        d.line(pts, fill=(249, 168, 212), width=1)
    if line:                                                       # 剖面線：沿著表面
        (r0, c0), (r1, c1) = line
        m = 160
        pts = _surface_pts(vw, scene, np.linspace(r0, r1, m), np.linspace(c0, c1, m), lift)
        d.line(pts, fill=(255, 255, 255), width=6)
        d.line(pts, fill=(236, 72, 153), width=3)
        for (u, v), lab in ((pts[0], "1"), (pts[-1], "2")):
            d.ellipse([u - 6, v - 6, u + 6, v + 6], fill=(236, 72, 153), outline=(255, 255, 255), width=2)
            d.text((u + 8, v - font_px - 2), lab, fill=(190, 24, 93), font=f)
    if marks:
        pts = []
        for r, c, lab in marks:
            x, y = _xy(scene, np.array(float(r)), np.array(float(c)))
            zz = float(vw.world_z(scene.z[int(r), int(c)]))
            u, v = S(float(x), float(y), zz)
            pts.append((u, v))
            d.ellipse([u - 5, v - 5, u + 5, v + 5], outline=(255, 255, 255), width=2, fill=(124, 58, 237))
            d.text((u + 7, v - font_px - 2), lab, fill=(124, 58, 237), font=f)
        if len(pts) == 2:
            d.line(pts, fill=(124, 58, 237), width=2)


# ---------------------------------------------------------------------------------------------- 高度分析
def otsu(values, bins=256):
    v = np.asarray(values, float).ravel()
    v = v[np.isfinite(v)]
    if v.size < 4:
        return float(np.nan)
    lo, hi = np.percentile(v, [0.5, 99.5])
    if hi <= lo:
        return float(lo)
    hist, edges = np.histogram(np.clip(v, lo, hi), bins=bins, range=(lo, hi))
    p = hist.astype(float) / max(hist.sum(), 1)
    w0 = np.cumsum(p)
    mu = np.cumsum(p * (edges[:-1] + edges[1:]) / 2)
    mt = mu[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mt * w0 - mu) ** 2 / (w0 * (1 - w0))
    sb[~np.isfinite(sb)] = -1
    i = int(np.argmax(sb))
    return float(edges[i + 1])


def auto_step(z, mask=None):
    """高度分成兩群（基板 / flake）：→ dict(h 分界, low 下面的中位數, high 上面的中位數, step 台階高度, frac 上面佔多少)。
    mask = 要算的點（True）；排除的框（髒點、刮痕）是 False。"""
    z = np.asarray(z, float)
    if mask is not None:
        z = z[np.asarray(mask, bool)]
    h = otsu(z)
    if not np.isfinite(h):
        return {"h": float("nan"), "low": float("nan"), "high": float("nan"), "step": float("nan"), "frac": float("nan")}
    lo_v, hi_v = z[z <= h], z[z > h]
    low = float(np.median(lo_v)) if lo_v.size else float("nan")
    high = float(np.median(hi_v)) if hi_v.size else float("nan")
    return {"h": h, "low": low, "high": high, "step": high - low, "frac": float(hi_v.size / max(z.size, 1))}


def plane_stats(z, xreal, yreal, h, to_um=1e-3, mask=None):
    """平面 h 以上：面積（µm²）、佔多少、平均高出多少（原本的單位）、最高高出、體積（µm³）。
    mask = 要算的點（排除的框是 False）：面積、體積只算這些點，「佔多少」是佔算的點的比例。"""
    z = np.asarray(z, float)
    H, W = z.shape
    a_px = (xreal / W) * (yreal / H)                             # µm²
    keep = np.ones(z.shape, bool) if mask is None else np.asarray(mask, bool)
    above = (z > h) & keep
    n = int(above.sum())
    dz = (z[above] - h) if n else np.zeros(0)
    return {"area": n * a_px, "frac": n / max(int(keep.sum()), 1), "mean": float(dz.mean()) if n else 0.0,
            "max": float(dz.max()) if n else 0.0, "volume": float(dz.sum() * to_um * a_px), "n": n,
            "kept": int(keep.sum())}


def exclude_mask(shape, boxes):
    """排除的框 → 要算的點（True）。"""
    keep = np.ones(shape, bool)
    for bx in boxes or ():
        keep[box_slice(bx, shape)] = False
    return keep


def profile(z, a, b, xreal, yreal, n=None):
    """沿著 (列, 行) a → b 取高度（雙線性）→ (距離 µm, 高度)。n = 取幾點（預設：每個 pixel 兩點）。"""
    from scipy.ndimage import map_coordinates
    z = np.asarray(z, float)
    H, W = z.shape
    (r0, c0), (r1, c1) = a, b
    L = math.hypot(r1 - r0, c1 - c0)
    n = int(n or max(2, round(L * 2) + 1))
    rr = np.linspace(r0, r1, n)
    cc = np.linspace(c0, c1, n)
    h = map_coordinates(z, [np.clip(rr, 0, H - 1), np.clip(cc, 0, W - 1)], order=1, mode="nearest")
    dist = math.hypot((c1 - c0) * xreal / W, (r1 - r0) * yreal / H)
    return np.linspace(0.0, dist, n), h


def profiles(z, a, b, xreal, yreal, n_lines=1, spacing=3.0):
    """平行的 n 條剖面線（以 a → b 為中心、垂直方向每條隔 spacing 點；超出影像的不要）
    → dict(d 距離 µm, hs [每條的高度], lines [((列, 行), (列, 行))], main 中間那條在 hs 裡的位置)。"""
    from .measure import parallel_lines
    z = np.asarray(z, float)
    (r0, c0), (r1, c1) = a, b
    n_lines = max(1, int(n_lines))
    if n_lines == 1:
        got = [(0, ((c0, r0), (c1, r1)))]
    else:
        H, W = z.shape
        got = parallel_lines(((c0, r0), (c1, r1)), n_lines, float(spacing), (H - 1, W - 1))
    d, hs, lines, main = None, [], [], 0
    n = max(2, round(math.hypot(r1 - r0, c1 - c0) * 2) + 1)
    for k, ((ca, ra), (cb, rb)) in got:
        dd, h = profile(z, (ra, ca), (rb, cb), xreal, yreal, n=n)
        if k == (n_lines - 1) // 2:
            main = len(hs)
        d = dd if d is None else d
        hs.append(h)
        lines.append(((ra, ca), (rb, cb)))
    if not hs:                                                     # 全部超出：至少畫中間那條
        d, h = profile(z, a, b, xreal, yreal, n=n)
        hs, lines = [h], [(a, b)]
    return {"d": d, "hs": hs, "lines": lines, "main": main}


def edge_cut(z, rc, xreal, yreal, length_um, search=5, sigma=1.5, min_ratio=4.0):
    """點在 flake 邊緣附近 → 垂直於邊緣的剖面線（從低的那邊拉到高的那邊，中間 = 邊緣）。

    先把高度圖稍微平滑（sigma 點），在點的附近 search 點內找坡度最陡的地方（吸附到邊緣），
    方向 = 那裡附近平均的上坡方向（用實際的 µm 算，x、y 的 pixel 大小不一樣也對）。
    → dict(ok, line ((列, 行) 低, (列, 行) 高), at 吸附的點, len_um, ratio 坡度 / 一般的坡度, grad 坡度（單位 / µm）)"""
    from scipy import ndimage
    z = np.asarray(z, float)
    H, W = z.shape
    dy, dx = yreal / H, xreal / W                               # µm / pixel
    zs = ndimage.gaussian_filter(z, sigma)
    gr = ndimage.sobel(zs, axis=0) / (8.0 * dy)                 # 每 µm 高多少（列的方向 = y）
    gc = ndimage.sobel(zs, axis=1) / (8.0 * dx)
    mag = np.hypot(gr, gc)
    r0 = int(np.clip(round(rc[0]), 0, H - 1))
    c0 = int(np.clip(round(rc[1]), 0, W - 1))
    ra, rb = max(0, r0 - search), min(H, r0 + search + 1)
    ca, cb = max(0, c0 - search), min(W, c0 + search + 1)
    k = int(np.argmax(mag[ra:rb, ca:cb]))
    r, c = ra + k // (cb - ca), ca + k % (cb - ca)
    typical = float(np.median(mag)) + 1e-12
    ratio = float(mag[r, c] / typical)
    out = {"ok": False, "at": (int(r), int(c)), "ratio": ratio, "grad": float(mag[r, c]), "line": None, "len_um": 0.0}
    w2 = 2
    sr, sc_ = slice(max(0, r - w2), min(H, r + w2 + 1)), slice(max(0, c - w2), min(W, c + w2 + 1))
    vy, vx = float(gr[sr, sc_].mean()), float(gc[sr, sc_].mean())   # 上坡方向（µm 空間）
    n = math.hypot(vy, vx)
    if ratio < min_ratio or n <= 0:
        return out
    uy, ux = vy / n, vx / n
    pr, pc = uy / dy, ux / dx                                   # 沿著線走 1 µm = 幾 pixel（列、行）
    half = max(float(length_um), 2 * max(dx, dy)) / 2
    tmax = half
    for p0, v, lim in ((r, pr, H - 1), (c, pc, W - 1)):        # 兩端都要在影像裡：一起縮短（中間還是邊緣）
        if abs(v) > 1e-12:
            tmax = min(tmax, p0 / abs(v), (lim - p0) / abs(v))
    if tmax * 2 < 3 * max(dx, dy):
        return out
    a = (r - pr * tmax, c - pc * tmax)
    b = (r + pr * tmax, c + pc * tmax)
    out.update(ok=True, line=(a, b), len_um=2 * tmax)
    return out


def combine(hs, how="mean"):
    """好幾條剖面 → 一條：mean 平均（雜訊小）、median 中位數（一條壓到髒點也不影響）。"""
    a = np.vstack([np.asarray(h, float) for h in hs])
    return np.median(a, axis=0) if how == "median" else a.mean(axis=0)


def at(d, h, x):
    """剖面上 x（µm）的高度（線性內插）。"""
    return float(np.interp(float(x), np.asarray(d, float), np.asarray(h, float)))


def span_stats(d, h, x0, x1):
    """剖面上 x0–x1（µm）這一段：平均、標準差、點數、中位數。"""
    d, h = np.asarray(d, float), np.asarray(h, float)
    a, b = sorted((float(x0), float(x1)))
    m = (d >= a) & (d <= b)
    if not m.any():                                                # 太窄：取最近的一點
        m = np.zeros(d.shape, bool)
        m[int(np.argmin(np.abs(d - (a + b) / 2)))] = True
    v = h[m]
    return {"x0": a, "x1": b, "mean": float(v.mean()), "std": float(v.std(ddof=1)) if v.size > 1 else 0.0,
            "median": float(np.median(v)), "n": int(v.size)}


def box_slice(box, shape):
    """框 ((列, 行), (列, 行)) → 原圖的 slice（至少 2 × 2）。"""
    (r0, c0), (r1, c1) = box
    H, W = shape
    ra, rb = sorted((int(round(r0)), int(round(r1))))
    ca, cb = sorted((int(round(c0)), int(round(c1))))
    ra, ca = max(0, ra), max(0, ca)
    rb, cb = min(H, max(rb + 1, ra + 2)), min(W, max(cb + 1, ca + 2))
    return np.s_[ra:rb, ca:cb]


def pick(res, u, v):
    """畫面上的點 → (列, 行) 或 None（點到背景、裙邊）。"""
    idx = res["idx"]
    u, v = int(u), int(v)
    if not (0 <= v < idx.shape[0] and 0 <= u < idx.shape[1]):
        return None
    k = int(idx[v, u])
    if k < 0:
        return None
    W = res["view"].scene.W
    return k // W, k % W


def turntable(scene, w, h, frames=36, el=32.0, zscale="auto", cmap=None, light=True, n=None, progress=None,
              plane=None, axes=True):
    """轉一圈的畫面（給 GIF）：→ [PIL RGB]。"""
    out = []
    for k in range(frames):
        az = -55.0 + 360.0 * k / frames
        out.append(render(scene, w, h, az=az, el=el, zscale=zscale, cmap=cmap, light=light, n=n, plane=plane,
                          axes=axes)["img"])
        if progress:
            progress(k + 1, frames)
    return out


def save_gif(frames, path, ms=80):
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=ms, loop=0, optimize=False)
    return path
