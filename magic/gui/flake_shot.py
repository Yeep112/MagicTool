"""Flake 定位畫布上看到的東西重畫成一張圖（v0.112.0，「⧉ 複製圖」用）：照片、範本、flake、電極、文字，加上比例尺。

照現在的視角和「顯示 / 隱藏」重新畫（解析度是螢幕的 scale 倍），不是擷取螢幕：別的視窗、通知、選取框、游標旁的字都不會進去。
"""
from __future__ import annotations

import io
import math

import numpy as np

MAX_SHAPES = 60000


def _photos(cv, w, h, k):
    from PIL import Image
    base = Image.new("RGB", (w * k, h * k), "#ffffff")
    for src, size, (a, b, c, d, e, f), (px, py), alpha in cv._photo_jobs(1):
        part = src.transform((size[0] * k, size[1] * k), Image.AFFINE, (a / k, b / k, c, d / k, e / k, f),
                             resample=Image.BILINEAR)
        if alpha < 0.999:
            part.putalpha(part.getchannel("A").point(lambda v, g=alpha: int(v * g)))
        base.paste(part, (px * k, py * k), part)
    return base


def _shapes(pg):
    """[(圖層, 座標 µm, 顏色, 是不是範本)]，照圖層順序由下往上。看得到哪些、什麼顏色和畫布一樣（flake_page.draw_layers）：
    藏起來的圖層 / 形狀、刪掉的範本形狀、不用避開的外面的 flake 都不畫。"""
    from ..layout import project as P
    hid = set(pg.hidden_layers() or ())

    def color(k, default):
        return (pg.layers.find(*k) or {}).get("color") or default
    out = []
    if pg.show["template"]:
        for s, _b in pg.placed():
            k = (s.layer, s.datatype)
            if s.tag == "field" or s.meta.get("deleted") or k in hid:
                continue
            e = pg.layers.find(*k) or {}
            own = e.get("color_custom") or any(e.get(x) for x in ("pattern", "width", "line"))
            out.append((k, s.pts, color(k, "#d6819f") if own else "#d6819f", True))
    if pg.show["flake"]:
        for f in pg.d.get("flakes", []):
            k = (int(f["layer"][0]), int(f["layer"][1]))
            if k in hid:
                continue
            col = color(k, "#1D9E75")
            if f.get("role") == "other":
                col, _wd, _dash, show = pg.av.style(f)
                if not show:
                    continue
            out.append((k, f["pts"], col, False))
    if pg.show["electrode"]:
        gone = {g["id"] for g in pg.d.get("free", []) if g.get("hidden")}
        out += [((s.layer, s.datatype), s.pts, color((s.layer, s.datatype), "#3b82f6"), False)
                for s in P.electrode_shapes(pg.d, pg.tips)
                if (s.layer, s.datatype) not in hid and not (s.tag == "free" and s.meta.get("id") in gone)]
    order = {q: i for i, q in enumerate(pg.layers.draw_order())}
    tpl = [it for it in out if it[3]]                          # 範本在最下面，和畫布一樣
    rest = sorted((it for it in out if not it[3]), key=lambda it: order.get(it[0], -1))
    return (tpl + rest)[:MAX_SHAPES]


def bar_length(um_wide):
    """比例尺多長（µm）：大約畫面寬的 1/6，取 1、2、5 的整數倍。"""
    if not um_wide > 0:
        return 0.0
    t = um_wide / 6
    e = 10 ** math.floor(math.log10(t))
    return next(m * e for m in (1, 2, 5, 10) if m * e >= t * 0.999)


def view_image(pg, scale=2):
    """→ PIL 影像（RGB）。主執行緒呼叫（讀的是頁面上的資料，不動畫面）。"""
    from matplotlib.collections import PolyCollection
    from matplotlib.colors import to_rgba
    from matplotlib.figure import Figure
    from PIL import Image
    cv = pg.canvas
    w, h = cv.size()
    k = max(1, int(scale))
    has_photo = bool(cv.photos)
    fig = Figure(figsize=(w / 100, h / 100), dpi=100 * k)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    if has_photo:
        ax.imshow(np.asarray(_photos(cv, w, h, k)), extent=(0, w, h, 0), interpolation="nearest", zorder=0)
    groups = []                                                # 同一層連在一起的畫成一組（幾千個形狀也快）
    for _ly, pts, col, tpl in _shapes(pg):
        sp = cv.pts2s(pts)
        if len(sp) < 2 or sp[:, 0].max() < 0 or sp[:, 1].max() < 0 or sp[:, 0].min() > w or sp[:, 1].min() > h:
            continue
        if not groups or groups[-1][0] != (col, tpl):
            groups.append(((col, tpl), []))
        groups[-1][1].append(sp)
    for i, ((col, tpl), polys) in enumerate(groups):
        fill = pg.show["fill"] and not (has_photo and tpl)
        ax.add_collection(PolyCollection(polys, facecolors=[to_rgba(col, 0.35 if has_photo else 0.55) if fill else (0, 0, 0, 0)],
                                         edgecolors=[to_rgba(col)], linewidths=0.9, zorder=2 + i * 1e-4), autolim=False)
    L = bar_length(w / cv.s)
    if L:
        px = L * cv.s
        x1, y = w - 20, h - 20
        from matplotlib.patches import Rectangle
        ax.add_patch(Rectangle((x1 - px - 8, y - 24), px + 16, 34, fc="white", ec="none", alpha=0.85, zorder=9))
        ax.plot([x1 - px, x1], [y, y], color="#111827", lw=2.6, solid_capstyle="butt", zorder=10)
        ax.text(x1 - px / 2, y - 5, f"{L:g} µm" if L >= 1 else f"{L * 1000:g} nm", ha="center", va="bottom", fontsize=9,
                color="#111827", zorder=10)
    ax.set_xlim(0, w)
    ax.set_ylim(h, 0)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100 * k, facecolor="white")
    buf.seek(0)
    im = Image.open(buf)
    im.load()
    return im.convert("RGB")
