"""每一頁右上角的「?」：用圖說明這一頁怎麼用（一步一張小圖 + 一兩句話）。圖是用 Tk 畫的，不用額外的圖檔。"""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk

from . import filehints as FH
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_window, tknum

# ---------------------------------------------------------------------------
# 小圖
# ---------------------------------------------------------------------------
GOLD, SIO2, FLAKE, HBN, METAL = "#e3b341", "#c8b6e2", "#1D9E75", "#9e97e6", "#3b82f6"


def _chip(c, w, h, a):
    c.create_rectangle(14, 10, w - 14, h - 10, fill="#f8fafc", outline="#3B6D11", width=2)
    c.create_rectangle(w / 2 - 22, h / 2 - 22, w / 2 + 22, h / 2 + 22, outline="#3B6D11", dash=(3, 2))
    for i in range(-1, 2):
        for j in range(-1, 2):
            x, y = w / 2 + i * 13, h / 2 + j * 13
            c.create_rectangle(x - 2, y - 2, x + 2, y + 2, fill=GOLD, outline="")
    c.create_oval(14 - 4, h - 10 - 4, 14 + 4, h - 10 + 4, fill="#dc2626", outline="")
    c.create_text(18, h - 18, text="左下角", anchor="w", font=T.font_exact(7), fill="#dc2626")
    c.create_line(14, h - 10, w / 2, h / 2, arrow="last", fill=a, width=1.5, dash=(4, 2))
    c.create_text(w / 2 + 26, h / 2 - 26, text="樣品", anchor="w", font=T.font_exact(7, "bold"), fill=a)


def _photo3(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill=SIO2, outline="")
    c.create_polygon(w * .42, h * .35, w * .62, h * .3, w * .66, h * .62, w * .45, h * .66, fill=FLAKE, outline="")
    for k, (x, y) in enumerate(((w * .2, h * .25), (w * .8, h * .25), (w * .2, h * .78)), 1):
        c.create_rectangle(x - 6, y - 6, x + 6, y + 6, fill=GOLD, outline="")
        c.create_line(x - 10, y, x + 10, y, fill="#dc2626", width=2)
        c.create_line(x, y - 10, x, y + 10, fill="#dc2626", width=2)
        c.create_text(x + 9, y - 9, text=str(k), fill="#dc2626", font=T.font_exact(8, "bold"))
    c.create_text(w * .8, h * .78, text="x, y（µm）", fill="#111827", font=T.font_exact(7))


def _loupe(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill=SIO2, outline="")
    c.create_rectangle(w * .25, h * .35, w * .35, h * .5, fill=GOLD, outline="")
    c.create_oval(w * .45, h * .12, w * .9, h * .88, fill="#111827", outline="#111827")
    c.create_rectangle(w * .5, h * .25, w * .72, h * .7, fill=GOLD, outline="")
    c.create_line(w * .45, h * .5, w * .9, h * .5, fill="#ef4444")
    c.create_line(w * .675, h * .12, w * .675, h * .88, fill="#ef4444")
    c.create_line(w * .3, h * .43, w * .45, h * .5, fill="#ffffff", dash=(2, 2))
    c.create_text(w * .675, h * .82, text="×8", fill="#ffffff", font=T.font_exact(8, "bold"))


def _trace(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill=SIO2, outline="")
    pts = [w * .25, h * .3, w * .55, h * .2, w * .7, h * .55, w * .45, h * .75, w * .22, h * .6]
    c.create_polygon(pts, fill=FLAKE, outline="#064e3b", width=2)
    for i in range(0, len(pts), 2):
        c.create_rectangle(pts[i] - 3, pts[i + 1] - 3, pts[i] + 3, pts[i + 1] + 3, fill="white", outline="#064e3b")
    c.create_polygon(w * .8, h * .22, w * .9, h * .3, w * .86, h * .4, fill="#f87171", outline="#b91c1c")
    c.create_text(w * .78, h * .62, text="✧", font=T.font_exact(14))
    c.create_text(w * .8, h * .82, text="外面的 flake", fill="#b91c1c", font=T.font_exact(7))


def _contacts(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill="#f8fafc", outline="")
    c.create_polygon(w * .3, h * .45, w * .7, h * .4, w * .72, h * .6, w * .32, h * .62, fill=FLAKE, outline="")
    for i in range(4):
        x = w * .38 + i * w * .09
        c.create_rectangle(x - 3, h * .22 + i * 3, x + 3, h * .5, fill=METAL, outline="#1e3a8a")
    c.create_text(w * .5, h * .14, text="等寬・等距", fill=a, font=T.font_exact(8, "bold"))
    c.create_oval(w * .82, h * .66, w * .9, h * .78, outline="#111827", width=2)
    c.create_text(w * .86, h * .86, text="旋轉", font=T.font_exact(7))


def _route(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill="#f8fafc", outline="")
    c.create_polygon(w * .78, h * .1, w * .95, h * .1, w * .95, h * .32, w * .82, h * .32, fill="#f3c6d6", outline="")
    c.create_polygon(w * .4, h * .7, w * .5, h * .66, w * .52, h * .78, w * .42, h * .8, fill=FLAKE, outline="")
    c.create_line(w * .47, h * .7, w * .47, h * .5, w * .62, h * .3, w * .8, h * .22, fill=METAL, width=5,
                  joinstyle="round")
    c.create_polygon(w * .3, h * .3, w * .44, h * .26, w * .46, h * .44, w * .32, h * .44, fill="#f87171", outline="")
    c.create_polygon(w * .27, h * .2, w * .49, h * .17, w * .52, h * .52, w * .27, h * .55, fill="", outline="#dc2626",
                     dash=(3, 2))
    c.create_text(w * .3, h * .62, text="避開", fill="#dc2626", font=T.font_exact(7, "bold"))
    c.create_text(w * .86, h * .45, text="U 形", fill="#111827", font=T.font_exact(7))


def _height3d(c, w, h, a):
    """v0.27：3D 高度：一塊斜看的樣品、上面一片 flake、藍色的高度平面、Z 比例尺。"""
    c.create_rectangle(10, 8, w - 10, h - 8, fill="#ffffff", outline="")
    p = lambda x, y, z=0: (w * (.18 + .5 * x + .22 * y), h * (.72 - .25 * y - .5 * z))   # noqa: E731
    base = [p(0, 0), p(1, 0), p(1, 1), p(0, 1)]
    c.create_polygon([q for xy in base for q in xy], fill="#3b1d0e", outline="")
    c.create_polygon([q for xy in (p(0, 0), p(1, 0), p(1, 0, -.12), p(0, 0, -.12)) for q in xy], fill="#5b3a26", outline="")
    top = [p(.3, .3, .22), p(.75, .3, .22), p(.75, .7, .22), p(.3, .7, .22)]
    c.create_polygon([q for xy in (p(.3, .3), p(.75, .3), p(.75, .3, .22), p(.3, .3, .22)) for q in xy], fill="#c2410c",
                     outline="")
    c.create_polygon([q for xy in top for q in xy], fill="#f59e0b", outline="")
    pl = [p(0, 0, .11), p(1, 0, .11), p(1, 1, .11), p(0, 1, .11)]
    c.create_polygon([q for xy in pl + [pl[0]] for q in xy], fill="", outline="#1e90ff", width=2)
    x0, y0 = p(1, 0)
    x1, y1 = p(1, 0, .22)
    c.create_line(x0 + 10, y0, x1 + 10, y1, fill="#111827")
    c.create_text(x1 + 14, y1, text="20 nm", anchor="w", font=T.font_exact(7), fill="#111827")
    c.create_text(w * .25, h * .18, text="↻ 拖曳旋轉", font=T.font_exact(8, "bold"), fill=a)


def _mkerr(c, w, h, a):
    """v0.26：marker 誤差箭頭（放大）：綠 / 橘 / 紅，選的那個有紫色十字。"""
    c.create_rectangle(10, 8, w - 10, h - 8, fill=SIO2, outline="")
    spots = ((.22, .3, 6, -3, "#16a34a"), (.5, .26, -4, 5, "#16a34a"), (.78, .32, 14, 10, "#f59e0b"),
             (.3, .7, 3, 2, "#16a34a"), (.62, .72, 26, -14, "#dc2626"))
    for x, y, dx, dy, col in spots:
        u, v = w * x, h * y
        c.create_rectangle(u - 7, v - 7, u + 7, v + 7, fill=GOLD, outline="")
        c.create_oval(u - 3, v - 3, u + 3, v + 3, fill=col, outline="#ffffff")
        c.create_line(u, v, u + dx, v + dy, fill=col, width=2, arrow="last", arrowshape=(7, 9, 3))
    u, v = w * .62, h * .72
    c.create_oval(u - 9, v - 9, u + 9, v + 9, outline="#f97316", width=2)
    c.create_line(u + 2, v - 7, u + 2, v + 7, fill="#7c3aed", width=2)
    c.create_line(u - 5, v, u + 9, v, fill="#7c3aed", width=2)
    c.create_text(w * .5, h - 14, text="×50", fill="#111827", font=T.font_exact(8, "bold"))


def _avoid(c, w, h, a):
    """v0.26：要避開的東西分級：近的紅、中間橘、太小 / 太遠灰色點線。"""
    c.create_rectangle(10, 8, w - 10, h - 8, fill="#f8fafc", outline="")
    cx, cy = w * .42, h * .55
    c.create_oval(cx - 46, cy - 34, cx + 46, cy + 34, outline="#9ca3af", dash=(2, 3))
    c.create_polygon(cx - 12, cy - 6, cx + 6, cy - 12, cx + 12, cy + 6, cx - 4, cy + 12, fill=FLAKE, outline="")
    c.create_oval(cx + 20, cy - 22, cx + 32, cy - 10, fill="", outline="#dc2626", width=2, dash=(4, 3))
    c.create_oval(cx - 70, cy + 4, cx - 56, cy + 18, fill="", outline="#f59e0b", width=2, dash=(4, 3))
    c.create_oval(cx + 6, cy + 24, cx + 9, cy + 27, fill="", outline="#9ca3af", dash=(1, 3))
    c.create_oval(w * .86, h * .18, w * .93, h * .3, fill="", outline="#9ca3af", dash=(1, 3))
    c.create_text(cx + 48, cy - 28, text="必須", fill="#dc2626", font=T.font_exact(7, "bold"), anchor="w")
    c.create_text(cx - 74, cy - 2, text="盡量", fill="#b45309", font=T.font_exact(7, "bold"), anchor="e")
    c.create_text(w * .9, h * .42, text="太遠", fill="#6b7280", font=T.font_exact(7))


def _files(c, w, h, a):
    for i, (t, col) in enumerate((("DXF", "#2563eb"), ("GDS", "#7c3aed"), ("CSV", "#16a34a"))):
        x = 20 + i * (w - 40) / 3
        c.create_rectangle(x, 18, x + 38, 66, fill="#ffffff", outline=col, width=2)
        c.create_text(x + 19, 42, text=t, fill=col, font=T.font_exact(9, "bold"))
    c.create_text(w / 2, h - 16, text="→ KLayout ／ 樣品頁", fill="#111827", font=T.font_exact(8, "bold"))


def _afm_open(c, w, h, a):
    for i in range(3):
        c.create_rectangle(16 + i * 8, 14 + i * 6, 70 + i * 8, 60 + i * 6, fill="#fff7ed", outline="#c2410c")
    c.create_text(60, 50, text="TIFF", fill="#c2410c", font=T.font_exact(9, "bold"))
    c.create_text(w * .72, h * .35, text="202_261014", fill="#111827", font=T.font_exact(8, "bold"))
    c.create_text(w * .72, h * .55, text="樣品  日期", fill=a, font=T.font_exact(8))


def _afm_level(c, w, h, a):
    import math
    pts1, pts2 = [], []
    for i in range(41):
        x = 14 + i * (w - 28) / 40
        y0 = h * .7 - i * 0.9 + (12 if 15 < i < 28 else 0) * -1
        pts1 += [x, y0 + 4 * math.sin(i)]
        pts2 += [x, h * .45 - (12 if 15 < i < 28 else 0) + 1.2 * math.sin(i * 1.7)]
    c.create_line(pts1, fill="#9ca3af", width=1.5)
    c.create_line(pts2, fill=a, width=2)
    c.create_text(w * .5, h * .88, text="平面 → 逐行 → 歸零", fill="#111827", font=T.font_exact(8, "bold"))


def _afm_profile(c, w, h, a):
    c.create_rectangle(12, 10, w * .48, h - 10, fill="#78350f", outline="")
    c.create_rectangle(w * .2, h * .3, w * .4, h * .7, fill="#fbbf24", outline="")
    c.create_line(16, h * .5, w * .45, h * .5, fill="#22d3ee", width=3)
    pts = [w * .55, h * .7, w * .66, h * .7, w * .68, h * .35, w * .82, h * .35, w * .84, h * .7, w - 12, h * .7]
    c.create_line(pts, fill=a, width=2)
    c.create_line(w * .75, h * .7, w * .75, h * .35, arrow="both", fill="#dc2626")
    c.create_text(w * .75, h * .22, text="台階", fill="#dc2626", font=T.font_exact(8, "bold"))


def _afm_hist(c, w, h, a):
    import math
    for i in range(30):
        x = 14 + i * (w - 28) / 30
        v = 50 * math.exp(-((i - 8) / 3) ** 2) + 30 * math.exp(-((i - 21) / 2.5) ** 2)
        c.create_rectangle(x, h - 14 - v, x + (w - 28) / 30 - 1, h - 14, fill=a, outline="")
    c.create_line(14 + 8 * (w - 28) / 30, 14, 14 + 21 * (w - 28) / 30, 14, arrow="both", fill="#dc2626")
    c.create_text(w / 2, 24, text="厚度", fill="#dc2626", font=T.font_exact(8, "bold"))


def _afm_write(c, w, h, a):
    c.create_rectangle(14, 14, w * .45, h - 14, fill="#fdf2f8", outline="#db2777")
    c.create_text(w * .3, h * .35, text="樣品 202", fill="#db2777", font=T.font_exact(8, "bold"))
    c.create_text(w * .3, h * .6, text="hBN 23 nm", fill="#111827", font=T.font_exact(8))
    c.create_line(w * .5, h / 2, w * .62, h / 2, arrow="last", fill="#111827", width=2)
    c.create_rectangle(w * .65, 14, w - 14, h - 14, fill="#fff7ed", outline="#ea580c")
    c.create_text(w * .8, h / 2, text="Etching", fill="#ea580c", font=T.font_exact(8, "bold"))


def _list_pick(c, w, h, a):
    for i in range(4):
        y = 14 + i * 18
        c.create_rectangle(14, y, w * .45, y + 14, fill=a if i == 1 else "#f1f5f9", outline="")
    c.create_line(w * .5, h / 2, w * .6, h / 2, arrow="last", fill="#111827", width=2)
    pts = []
    for i in range(30):
        pts += [w * .63 + i * (w * .32) / 30, h * .75 - (i / 30) ** 2 * h * .5]
    c.create_line(pts, fill=a, width=2)


def _features(c, w, h, a):
    for i, t in enumerate(("快速檢視", "參數萃取", "批次比較")):
        y = 12 + i * 24
        c.create_rectangle(14, y, w - 14, y + 18, fill="#f8fafc", outline=a)
        c.create_text(22, y + 9, text=t, anchor="w", font=T.font_exact(8, "bold"), fill="#111827")


def _export(c, w, h, a):
    c.create_rectangle(20, 14, w * .45, h - 14, fill="#ffffff", outline="#9ca3af")
    c.create_line(28, h - 24, w * .25, h * .4, w * .42, h * .3, fill=a, width=2)
    c.create_text(w * .72, h * .35, text="Ctrl+S 存圖", font=T.font_exact(8, "bold"), fill="#111827")
    c.create_text(w * .72, h * .6, text="Ctrl+E 匯出", font=T.font_exact(8, "bold"), fill="#111827")


def _curve_fit_card(c, w, h, a):
    """點 + 擬合曲線 + 下面的殘差。"""
    box = (w * 0.12, h * 0.1, w * 0.92, h * 0.62)
    _axes(c, w, h)
    import math
    for k in range(14):
        x = box[0] + (box[2] - box[0]) * k / 13
        y = box[3] - (box[3] - box[1]) * (0.08 + 0.85 * (k / 13) ** 2) + (3 if k % 3 == 0 else -2)
        c.create_oval(x - 2, y - 2, x + 2, y + 2, fill=a["main"], outline="")
    pts = []
    for k in range(40):
        t = k / 39
        pts += [box[0] + (box[2] - box[0]) * t, box[3] - (box[3] - box[1]) * (0.08 + 0.85 * t * t)]
    c.create_line(*pts, fill="#e4572e", width=2, smooth=True)
    y0 = h * 0.82
    c.create_line(box[0], y0, box[2], y0, fill=T.BORDER)
    for k in range(14):
        x = box[0] + (box[2] - box[0]) * k / 13
        c.create_oval(x - 1.5, y0 - 1.5 + 4 * math.sin(k * 1.7), x + 1.5, y0 + 1.5 + 4 * math.sin(k * 1.7),
                      fill=a["main"], outline="")
    c.create_text(w * 0.14, h * 0.07, text="y = R0 + A·T²", anchor="w", fill=T.TEXT, font=T.font_exact(8, "bold"))


def _timeline(c, w, h, a):
    for i in range(5):
        x = 20 + i * (w - 40) / 4
        c.create_oval(x - 7, h / 2 - 7, x + 7, h / 2 + 7, fill=a if i < 3 else "#e5e7eb", outline="")
        if i:
            c.create_line(x - (w - 40) / 4 + 8, h / 2, x - 8, h / 2, fill="#9ca3af", width=2)
    c.create_text(w / 2, h * .2, text="轉移 → AFM → contact …", font=T.font_exact(8), fill="#111827")


def _etch_stack(c, w, h, a):
    """疊層剖面：bottom / top hBN、光阻、marker，和三支量測箭頭。"""
    base = h * .78
    c.create_rectangle(10, base, w - 10, h - 8, fill="#d1d5db", outline="")
    c.create_rectangle(w * .2, base - 26, w * .6, base, fill="#bbf7d0", outline="#16a34a")
    c.create_rectangle(w * .32, base - 40, w * .6, base - 26, fill="#bfdbfe", outline="#2563eb")
    c.create_rectangle(w * .45, base - 62, w * .6, base - 40, fill="#e9d5ff", outline="#9333ea")
    c.create_rectangle(w * .72, base - 18, w * .88, base, fill="#fed7aa", outline="#ea580c")
    for x, y in ((w * .14, base - 26), (w * .08, base - 40), (w * .68, base - 18)):
        c.create_line(x, base, x, y, fill="#dc2626", arrow="both", arrowshape=(4, 5, 2))


def _etch(c, w, h, a):
    c.create_rectangle(14, h * .6, w - 14, h - 12, fill="#c7d2fe", outline="")
    c.create_rectangle(w * .3, h * .38, w * .7, h * .6, fill="#fbbf24", outline="")
    c.create_line(w * .5, 10, w * .5, h * .34, arrow="last", fill="#dc2626", width=2)
    c.create_text(w * .7, 18, text="nm / s", fill="#dc2626", font=T.font_exact(8, "bold"))


def _zoom(c, w, h, a):
    """Ctrl + 滾輪：以滑鼠指的地方放大。"""
    c.create_rectangle(10, 8, w * .44, h - 8, fill=SIO2, outline="")
    c.create_polygon(w * .16, h * .4, w * .3, h * .3, w * .34, h * .62, w * .2, h * .7, fill=FLAKE, outline="")
    c.create_rectangle(w * .22, h * .38, w * .3, h * .54, outline="#dc2626", width=1.5)
    c.create_line(w * .3, h * .46, w * .55, h * .46, arrow="last", fill="#dc2626", width=1.5)
    c.create_rectangle(w * .56, 8, w - 10, h - 8, fill=SIO2, outline="")
    c.create_polygon(w * .56, h * .22, w * .86, 8, w - 10, h - 8, w * .62, h - 8, fill=FLAKE, outline="")
    c.create_text(w * .78, h * .5, text="Ctrl + 滾輪", font=T.font_exact(8, "bold"), fill="#ffffff")


def _bigphoto(c, w, h, a):
    """匯出：某一步只放一張大照片。"""
    c.create_rectangle(10, 8, w - 10, h - 8, fill="#ffffff", outline="#9ca3af")
    c.create_rectangle(16, 22, w * .68, h - 14, fill=SIO2, outline="")
    c.create_polygon(w * .3, h * .4, w * .5, h * .34, w * .54, h * .7, w * .34, h * .74, fill=FLAKE, outline="")
    c.create_rectangle(w * .72, 22, w - 16, h - 14, fill="#f8fafc", outline="#e5e7eb")
    for i in range(3):
        c.create_line(w * .75, 34 + i * 14, w - 22, 34 + i * 14, fill="#9ca3af", width=2)
    c.create_text(18, 15, text="步驟 03　轉移", anchor="w", font=T.font_exact(7, "bold"), fill="#111827")
    c.create_text(w * .62, h - 22, text="▨", font=T.font_exact(11))


def _hints(c, w, h, a):
    """找不到功能：滑鼠停在按鈕上、提示列、F1 搜尋。"""
    c.create_rectangle(10, 8, w - 10, 26, fill="#f3f4f6", outline="#e5e7eb")
    c.create_rectangle(14, 11, 66, 23, fill=a, outline="")
    c.create_text(40, 17, text="第 2 / 3 步", font=T.font_exact(6, "bold"), fill="#ffffff")
    c.create_text(72, 17, text="下一步：…", anchor="w", font=T.font_exact(7), fill="#111827")
    c.create_text(w - 16, 17, text="⌕ F1", anchor="e", font=T.font_exact(7), fill="#111827")
    c.create_rectangle(24, h * .5, 92, h * .5 + 22, fill=a, outline="")
    c.create_text(58, h * .5 + 11, text="▶ 繪圖", font=T.font_exact(8, "bold"), fill="#ffffff")
    c.create_rectangle(70, h * .5 + 28, w - 14, h * .5 + 50, fill="#111827", outline="")
    c.create_text(76, h * .5 + 39, text="用勾選的檔案畫圖…", anchor="w", font=T.font_exact(7), fill="#ffffff")


def _ai(c, w, h, a):
    """AI 連線：Magic Tool 的視窗 ⇄ AI 程式；狀態列有「■ 停止 AI」。"""
    c.create_rectangle(10, 10, w * .56, h - 12, fill="#ffffff", outline="#9ca3af", width=2)
    c.create_rectangle(10, 10, w * .56, 24, fill=a, outline="")
    c.create_text(16, 17, text="Magic Tool", anchor="w", font=T.font_exact(7, "bold"), fill="#ffffff")
    c.create_line(20, h * .62, w * .25, h * .42, w * .5, h * .5, fill=a, width=2)
    c.create_rectangle(14, h - 30, w * .56 - 4, h - 16, fill="#f3f4f6", outline="")
    c.create_text(w * .56 - 8, h - 23, text="✱ 只能看  ■ 停止 AI", anchor="e", font=T.font_exact(6), fill="#111827")
    c.create_text(w * .66, h * .45, text="⇄", font=T.font_exact(14, "bold"), fill=a)
    c.create_oval(w * .76, h * .22, w - 14, h * .72, fill="#fef3c7", outline="#d97706", width=2)
    c.create_text((w * .76 + w - 14) / 2, h * .47, text="✱", font=T.font_exact(16))
    c.create_text((w * .76 + w - 14) / 2, h * .84, text="Claude", font=T.font_exact(7, "bold"), fill="#92400e")


AI_CARD = ("✱ AI 連線", "⚙ 設定 → AI 連線：讓 Claude 等支援 MCP 的 AI 程式（Claude Desktop、Claude Code…）看畫面、參數和結果，"
           "回答問題、給建議。預設關閉，第一次會先問你、說明會分享什麼。擁有者的電腦（開發資料夾）可以讓 AI 修改（改參數、繪圖、"
           "匯出、寫分析筆記；可以選「每次先問我」，Ctrl+Z 可以退回），也能讀雲端測試、審查建議和診斷紀錄；其他人的電腦只能看、不能改。狀態列「■ 停止 AI」隨時關掉，"
           "AI 做的每件事都記在「≋ AI 操作紀錄」。", _ai)


def _notes(c, w, h, a):
    """分析筆記：資料夾裡的「Magic Tool 筆記.md」，自己寫的和 AI 寫的分開標。"""
    c.create_rectangle(w * .08, 10, w * .92, h - 10, fill="#ffffff", outline="#9ca3af", width=2)
    c.create_text(w * .12, 22, text="✎ Magic Tool 筆記.md", anchor="w", font=T.font_exact(7, "bold"), fill="#111827")
    rows = ((" 我 ", a, "#ffffff", "Tc 用 10–90%，溫度範圍 2, 12"), (" ✱ AI ", "#6d28d9", "#f3e8ff", "建議改成 2, 11（資料點太少）"))
    for i, (who, fg, bg, txt) in enumerate(rows):
        y = h * (.42 + .3 * i)
        c.create_rectangle(w * .12, y - 9, w * .12 + 44, y + 9, fill=bg, outline=fg)
        c.create_text(w * .12 + 22, y, text=who.strip(), font=T.font_exact(6, "bold"), fill=fg)
        c.create_text(w * .12 + 52, y, text=txt, anchor="w", font=T.font_exact(6), fill="#374151")


# ---- 0.17 的小圖 ------------------------------------------------------------------------------
def _axes(c, w, h, xl="", yl=""):
    """左下角的座標軸；回傳 (x0, y0, x1, y1) 畫圖的範圍。"""
    x0, y0, x1, y1 = 26, 10, w - 12, h - 18
    c.create_line(x0, y1, x1, y1, fill="#6b7280")
    c.create_line(x0, y1, x0, y0, fill="#6b7280")
    if xl:
        c.create_text(x1, y1 + 9, text=xl, anchor="e", font=T.font_exact(7), fill="#6b7280")
    if yl:
        c.create_text(x0 - 4, y0, text=yl, anchor="ne", font=T.font_exact(7), fill="#6b7280")
    return x0, y0, x1, y1


def _curve(c, box, f, n=40, **kw):
    x0, y0, x1, y1 = box
    pts = []
    for i in range(n + 1):
        u = i / n
        pts += [x0 + u * (x1 - x0), y1 - f(u) * (y1 - y0)]
    c.create_line(pts, smooth=True, width=kw.pop("width", 2), **kw)


def _journal(c, w, h, a):
    """期刊尺寸：89 / 120 / 183 mm 三種寬度；結果卡片。"""
    for i, (mm, lab) in enumerate(((89, "單欄 89 mm"), (120, "1.5 欄"), (183, "雙欄 183 mm"))):
        y = 12 + i * 20
        ww = (w * .62) * mm / 183
        c.create_rectangle(12, y, 12 + ww, y + 14, fill="#f8fafc", outline=a)
        c.create_text(16, y + 7, text=lab, anchor="w", font=T.font_exact(6, "bold"), fill="#111827")
    c.create_text(12, h - 30, text="字 7 pt、600 dpi、不裁邊", anchor="w", font=T.font_exact(7), fill="#6b7280")
    for i, (k, v) in enumerate((("Tc", "7.2 K"), ("μ", "2000"))):
        x = w * .7 + i * 0
        y = 14 + i * 36
        c.create_rectangle(x, y, w - 10, y + 30, fill="#eef2ff", outline="")
        c.create_text(x + 6, y + 8, text=k, anchor="w", font=T.font_exact(6), fill="#6b7280")
        c.create_text(x + 6, y + 20, text=v, anchor="w", font=T.font_exact(9, "bold"), fill=a)


def _rh(c, w, h, a):
    """R–H：Rxx 拋物線（對稱）、Rxy 直線（反對稱）。"""
    box = _axes(c, w, h, "B", "R")
    _curve(c, box, lambda u: .25 + .6 * (2 * u - 1) ** 2, fill=a)
    _curve(c, box, lambda u: .1 + .55 * u, fill="#dc2626", dash=(4, 2))
    c.create_text(box[2] - 4, box[1] + 6, text="Rxx（對稱）", anchor="ne", font=T.font_exact(7), fill=a)
    c.create_text(box[2] - 4, box[3] - 30, text="Rxy → n、μ", anchor="e", font=T.font_exact(7, "bold"), fill="#dc2626")


def _hc2(c, w, h, a):
    """Hc2(T) 相圖：點 + GL 直線。"""
    box = _axes(c, w, h, "T", "Hc2")
    x0, y0, x1, y1 = box
    c.create_line(x0, y0 + 6, x1 - 18, y1, fill=a, width=2)
    for u in (.15, .35, .55, .72):
        x = x0 + u * (x1 - 18 - x0)
        y = y0 + 6 + u * (y1 - y0 - 6)
        c.create_oval(x - 3, y - 3, x + 3, y + 3, fill="#111827", outline="")
    c.create_text(x1 - 18, y1 - 6, text="Tc", anchor="se", font=T.font_exact(7), fill="#6b7280")
    c.create_text(x0 + 30, y0 + 4, text="ξ = 10 nm", anchor="nw", font=T.font_exact(8, "bold"), fill=a)


def _bkt(c, w, h, a):
    """BKT：R 指數下降；I–V 的 α = 3。"""
    box = _axes(c, w * .55, h, "T", "R")
    _curve(c, box, lambda u: max(0.0, min(1.0, (u - .3) * 2.5)) ** 2 * .85, fill=a)
    c.create_text(box[0] + 22, box[3] - 8, text="T_BKT", anchor="s", font=T.font_exact(6), fill="#6b7280")
    x0, y0, x1, y1 = w * .62, 14, w - 10, h - 18
    c.create_line(x0, y1, x1, y1, fill="#6b7280")
    c.create_line(x0, y1, x0, y0, fill="#6b7280")
    for k, s in enumerate((1, 2, 3, 5)):
        c.create_line(x0, y1, x1, y1 - (y1 - y0) * min(1, s / 5), fill="#dc2626" if s == 3 else "#9ca3af",
                      width=2 if s == 3 else 1)
    c.create_text(x1, y0, text="α = 3", anchor="ne", font=T.font_exact(8, "bold"), fill="#dc2626")
    c.create_text(x1, y1 + 9, text="log I", anchor="e", font=T.font_exact(6), fill="#6b7280")


def _sheet(c, w, h, a):
    """片電阻：通道寬 W、長 L（厚度 t）。"""
    c.create_rectangle(w * .2, h * .35, w * .8, h * .62, fill="#bae6fd", outline="#0369a1", width=2)
    for x in (w * .2, w * .8):
        c.create_rectangle(x - 8, h * .3, x + 8, h * .67, fill=GOLD, outline="")
    c.create_line(w * .2, h * .78, w * .8, h * .78, arrow="both", fill="#111827")
    c.create_text(w * .5, h * .88, text="L", font=T.font_exact(8, "bold"), fill="#111827")
    c.create_line(w * .86, h * .35, w * .86, h * .62, arrow="both", fill="#111827")
    c.create_text(w * .91, h * .49, text="W", font=T.font_exact(8, "bold"), fill="#111827")
    c.create_text(w * .5, h * .16, text="R□ = R·W/L　ρ = R□·t", font=T.font_exact(8, "bold"), fill=a)


def _norm(c, w, h, a):
    """emu → emu/g、χ：質量從檔頭讀。"""
    c.create_rectangle(12, 14, w * .42, h - 14, fill="#f8fafc", outline="#9ca3af")
    c.create_text(18, 24, text="[Header]", anchor="w", font=T.font_exact(6), fill="#6b7280")
    c.create_text(18, 40, text="MASS 12.3 mg", anchor="w", font=T.font_exact(7, "bold"), fill=a)
    c.create_line(w * .46, h / 2, w * .56, h / 2, arrow="last", fill="#111827", width=2)
    for i, t in enumerate(("emu/g", "emu/cm³", "χ（emu/g/Oe）")):
        c.create_text(w * .6, 26 + i * 22, text=t, anchor="w", font=T.font_exact(8, "bold"), fill="#111827")


def _squid_bg(c, w, h, a):
    """樣品 − 基板 = 只有 flake。"""
    box = _axes(c, w, h, "T", "M")
    _curve(c, box, lambda u: .75 - .2 * u - (.35 if u < .3 else 0) * (1 - u / .3), fill="#9ca3af")
    _curve(c, box, lambda u: .78 - .2 * u, fill="#9ca3af", dash=(3, 2))
    _curve(c, box, lambda u: .35 - (.3 if u < .3 else 0) * (1 - u / .3), fill=a)
    c.create_text(box[2], box[1] + 4, text="樣品、基板（虛線）", anchor="ne", font=T.font_exact(6), fill="#6b7280")
    c.create_text(box[2], box[3] - 34, text="相減 → flake", anchor="e", font=T.font_exact(7, "bold"), fill=a)


def _shield(c, w, h, a):
    """ZFC / FC：體積分率、退磁因子。"""
    box = _axes(c, w, h, "T", "−4πχ")
    _curve(c, box, lambda u: .9 * (1 - min(1, u / .7) ** 3), fill=a)
    _curve(c, box, lambda u: .3 * (1 - min(1, u / .7) ** 3), fill="#dc2626", dash=(4, 2))
    c.create_text(box[0] + 6, box[1] + 2, text="ZFC 92 %", anchor="nw", font=T.font_exact(7, "bold"), fill=a)
    c.create_text(box[0] + 6, box[3] - 30, text="FC", anchor="w", font=T.font_exact(7), fill="#dc2626")
    c.create_text(box[2], box[3] - 6, text="(1 − N)", anchor="e", font=T.font_exact(7), fill="#6b7280")


def _cw(c, w, h, a):
    """1/χ 對 T 是直線，和 T 軸交在 θ。"""
    box = _axes(c, w, h, "T", "1/χ")
    x0, y0, x1, y1 = box
    c.create_line(x0 + 24, y1, x1, y0 + 6, fill=a, width=2)
    for u in (.25, .45, .65, .85):
        x = x0 + 24 + u * (x1 - x0 - 24)
        y = y1 - u * (y1 - y0 - 6)
        c.create_oval(x - 3, y - 3, x + 3, y + 3, fill="#111827", outline="")
    c.create_text(x0 + 24, y1 - 4, text="θ", anchor="s", font=T.font_exact(8, "bold"), fill="#dc2626")
    c.create_text(x0 + 6, y0 + 2, text="C、θ、μ_eff", anchor="nw", font=T.font_exact(7, "bold"), fill=a)


def _raman_prep(c, w, h, a):
    """去宇宙射線（尖刺）＋ Si 520.7 校正。"""
    box = _axes(c, w, h, "cm⁻¹", "")
    x0, y0, x1, y1 = box
    _curve(c, box, lambda u: .1 + .7 * 2.718 ** (-((u - .5) / .06) ** 2), fill=a)
    c.create_line(x0 + .2 * (x1 - x0), y1 - 4, x0 + .2 * (x1 - x0), y0 + 4, fill="#dc2626", width=2)
    c.create_text(x0 + .2 * (x1 - x0) + 4, y0 + 4, text="✕ 宇宙射線", anchor="nw", font=T.font_exact(6), fill="#dc2626")
    c.create_text(x0 + .5 * (x1 - x0), y0 + 2, text="Si 520.7", anchor="n", font=T.font_exact(7, "bold"), fill=a)


def _strain(c, w, h, a):
    """ωG–ω2D：應變軸、摻雜軸。"""
    box = _axes(c, w, h, "ωG", "ω2D")
    x0, y0, x1, y1 = box
    ox, oy = x0 + (x1 - x0) * .35, y0 + (y1 - y0) * .5
    c.create_line(ox - 30, oy + 66 * .6, ox + 30, oy - 66 * .6, fill="#dc2626", width=2)
    c.create_line(ox - 10, oy + 7, ox + 60, oy - 21 * 1.4, fill=a, width=2)
    c.create_oval(ox - 3, oy - 3, ox + 3, oy + 3, fill="#111827", outline="")
    c.create_text(ox + 26, oy - 40, text="應變", anchor="w", font=T.font_exact(7, "bold"), fill="#dc2626")
    c.create_text(ox + 62, oy - 30, text="摻雜", anchor="w", font=T.font_exact(7, "bold"), fill=a)
    c.create_oval(ox + 30, oy - 6, ox + 36, oy, fill=a, outline="")


def _voigt(c, w, h, a):
    """Voigt（pseudo-Voigt）比 Lorentzian 尾巴合；1L / 2L 參考。"""
    box = _axes(c, w, h, "cm⁻¹", "")
    _curve(c, box, lambda u: .85 * 2.718 ** (-((u - .5) / .12) ** 2), fill="#9ca3af", dash=(3, 2))
    _curve(c, box, lambda u: .85 / (1 + ((u - .5) / .1) ** 2), fill=a)
    c.create_text(box[2], box[1] + 2, text="Voigt", anchor="ne", font=T.font_exact(7, "bold"), fill=a)
    c.create_text(box[0] + 4, box[1] + 2, text="I2D/IG ≈ 2 → 1L", anchor="nw", font=T.font_exact(7), fill="#111827")


def _control(c, w, h, a):
    """管制圖：中心線、±3σ，超出的標紅。"""
    x0, x1 = 14, w - 12
    for k, (y, col, d) in enumerate(((h * .2, "#dc2626", (4, 2)), (h * .5, "#111827", ()), (h * .8, "#dc2626", (4, 2)))):
        c.create_line(x0, y, x1, y, fill=col, dash=d)
    ys = (.52, .45, .58, .4, .55, .5, .1, .47, .6)
    pts = []
    for i, u in enumerate(ys):
        x = x0 + 8 + i * (x1 - x0 - 16) / (len(ys) - 1)
        pts += [x, h * u]
    c.create_line(pts, fill=a, width=1.5)
    for i in range(0, len(pts), 2):
        bad = ys[i // 2] < .2
        c.create_oval(pts[i] - 3, pts[i + 1] - 3, pts[i] + 3, pts[i + 1] + 3, fill="#dc2626" if bad else a, outline="")
    c.create_text(x1, h * .2 - 6, text="+3σ", anchor="e", font=T.font_exact(6), fill="#dc2626")


def _reverse(c, w, h, a):
    """目標深度 → 建議時間。"""
    c.create_rectangle(14, h * .62, w * .55, h - 12, fill="#c7d2fe", outline="")
    c.create_rectangle(w * .2, h * .3, w * .45, h * .62, fill="#fbbf24", outline="")
    c.create_line(w * .5, h * .3, w * .5, h * .62, arrow="both", fill="#dc2626", width=2)
    c.create_text(w * .52, h * .46, text="50 nm", anchor="w", font=T.font_exact(7, "bold"), fill="#dc2626")
    c.create_text(w * .78, h * .3, text="◔", font=T.font_exact(16))
    c.create_text(w * .78, h * .62, text="62 ± 4 s", font=T.font_exact(9, "bold"), fill=a)


def _paper(c, w, h, a):
    """論文用圖：比例尺、色條、pt 字。"""
    c.create_rectangle(14, 10, w * .6, h - 10, fill="#7c2d12", outline="")
    c.create_polygon(w * .2, h * .3, w * .45, h * .25, w * .5, h * .65, w * .25, h * .7, fill="#fbbf24", outline="")
    c.create_line(w * .38, h - 20, w * .55, h - 20, fill="#ffffff", width=3)
    c.create_text(w * .465, h - 28, text="2 µm", font=T.font_exact(6, "bold"), fill="#ffffff")
    for i in range(10):
        y = 12 + i * (h - 24) / 10
        col = ("#fff7ed", "#fed7aa", "#fdba74", "#fb923c", "#f97316", "#ea580c", "#c2410c", "#9a3412", "#7c2d12",
               "#431407")[i]
        c.create_rectangle(w * .64, y, w * .69, y + (h - 24) / 10, fill=col, outline="")
    c.create_text(w * .72, h * .3, text="afmhot", anchor="w", font=T.font_exact(7), fill="#111827")
    c.create_text(w * .72, h * .55, text="600 dpi", anchor="w", font=T.font_exact(7, "bold"), fill=a)
    c.create_text(w * .72, h * .75, text="＋ PDF", anchor="w", font=T.font_exact(7), fill="#111827")


def _psd(c, w, h, a):
    """PSD（log–log）與 3D。"""
    x0, y0, x1, y1 = 20, 10, w * .5, h - 16
    c.create_line(x0, y1, x1, y1, fill="#6b7280")
    c.create_line(x0, y1, x0, y0, fill="#6b7280")
    c.create_line(x0 + 2, y0 + 8, x0 + 30, y0 + 14, x1 - 6, y1 - 6, fill=a, width=2)
    c.create_text(x1, y1 + 8, text="log k", anchor="e", font=T.font_exact(6), fill="#6b7280")
    pts = [w * .58, h * .7, w * .78, h * .82, w - 10, h * .6, w * .8, h * .48]
    c.create_polygon(pts, fill="#fed7aa", outline="#9a3412")
    c.create_polygon(w * .7, h * .62, w * .78, h * .56, w * .84, h * .3, w * .76, h * .34, fill="#f97316", outline="#9a3412")
    c.create_text(w * .78, h * .18, text="◈ 3D 高度", font=T.font_exact(8, "bold"), fill=a)


def _batch(c, w, h, a):
    """整批：很多個檔 → summary.csv ＋ 縮圖。"""
    for i in range(4):
        c.create_rectangle(14 + i * 8, 14 + i * 8, 54 + i * 8, 50 + i * 8, fill="#fed7aa", outline="#9a3412")
    c.create_line(w * .38, h / 2, w * .5, h / 2, arrow="last", fill="#111827", width=2)
    c.create_rectangle(w * .54, 14, w - 12, h - 14, fill="#ffffff", outline=a)
    for i, t in enumerate(("檔案  Sa  Sq", "01  0.21  0.27", "02  0.35  0.44")):
        c.create_text(w * .57, 26 + i * 18, text=t, anchor="w", font=T.font_exact(6, "bold" if i == 0 else "normal"),
                      fill="#111827")
    c.create_text(w * .57, h - 22, text="summary.csv", anchor="w", font=T.font_exact(7, "bold"), fill=a)


def _layers(c, w, h, a):
    """台階 → 層數；台階函數擬合。"""
    box = _axes(c, w, h, "距離", "高度")
    x0, y0, x1, y1 = box
    c.create_line(x0 + 4, y1 - 12, x0 + (x1 - x0) * .45, y1 - 12, x0 + (x1 - x0) * .55, y0 + 18, x1 - 4, y0 + 18,
                  fill="#9ca3af", width=1)
    _curve(c, box, lambda u: (12 / (y1 - y0)) + (1 - 30 / (y1 - y0)) / (1 + 2.718 ** (-(u - .5) / .03)), fill=a)
    c.create_text(x0 + (x1 - x0) * .6, y1 - 30, text="3.4 nm ≈ 10 層", anchor="w", font=T.font_exact(8, "bold"), fill=a)


def _omthick(c, w, h, a):
    """OM 對比 → 厚度（用實驗室自己 AFM 量過的校正點）。"""
    c.create_rectangle(12, 10, w * .45, h - 10, fill=SIO2, outline="")
    for i, col in enumerate(("#a78bfa", "#60a5fa", "#34d399")):
        c.create_rectangle(22 + i * 22, h * .3 + i * 6, 38 + i * 22, h * .62, fill=col, outline="")
    c.create_line(w * .5, h / 2, w * .58, h / 2, arrow="last", fill="#111827", width=2)
    box = (w * .64, 12, w - 10, h - 18)
    c.create_line(box[0], box[3], box[2], box[3], fill="#6b7280")
    c.create_line(box[0], box[3], box[0], box[1], fill="#6b7280")
    pts = []
    for i, (u, v) in enumerate(((.1, .2), (.35, .45), (.65, .55), (.9, .85))):
        x, y = box[0] + u * (box[2] - box[0]), box[3] - v * (box[3] - box[1])
        pts += [x, y]
        c.create_oval(x - 3, y - 3, x + 3, y + 3, fill="#111827", outline="")
    c.create_line(pts, fill=a, width=1.5)
    c.create_text(box[2], box[3] + 9, text="厚度 nm", anchor="e", font=T.font_exact(6), fill="#6b7280")


def _drc(c, w, h, a):
    """設計規則檢查：太細、太近、碰到外面的 flake。"""
    c.create_rectangle(10, 8, w - 10, h - 8, fill="#f8fafc", outline="")
    c.create_rectangle(w * .2, 16, w * .26, h - 16, fill=GOLD, outline="")
    c.create_rectangle(w * .3, 16, w * .36, h - 16, fill=GOLD, outline="")
    c.create_oval(w * .23, h * .4, w * .33, h * .6, outline="#dc2626", width=2)
    c.create_text(w * .28, h * .7, text="太近", font=T.font_exact(7, "bold"), fill="#dc2626")
    c.create_rectangle(w * .55, 16, w * .565, h - 16, fill=GOLD, outline="")
    c.create_text(w * .6, h * .3, text="太細", anchor="w", font=T.font_exact(7, "bold"), fill="#dc2626")
    c.create_polygon(w * .72, h * .55, w * .85, h * .5, w * .88, h * .78, w * .74, h * .8, fill="#f87171", outline="")
    c.create_text(w * .8, h * .3, text="⌕ 檢查", font=T.font_exact(8, "bold"), fill=a)


def _qr(c, w, h, a):
    """QR 標籤：一張 A4 貼紙（3 × 8）。"""
    import random
    rnd = random.Random(7)
    for k in range(3):
        x = 14 + k * (w - 20) / 3
        c.create_rectangle(x, 14, x + (w - 32) / 3, h - 14, fill="#ffffff", outline="#9ca3af")
        s = 4
        for i in range(7):
            for j in range(7):
                if rnd.random() < .5 or (i in (0, 6) or j in (0, 6)) and (i < 3 or j < 3):
                    c.create_rectangle(x + 6 + i * s, 22 + j * s, x + 6 + (i + 1) * s, 22 + (j + 1) * s,
                                       fill="#111827", outline="")
        c.create_text(x + 6, h - 26, text=f"S20{k + 1}", anchor="w", font=T.font_exact(7, "bold"), fill=a)


def _kanban(c, w, h, a):
    """看板：依狀態分欄。"""
    for k, t in enumerate(("進行中", "量測", "完成")):
        x = 12 + k * (w - 18) / 3
        c.create_rectangle(x, 10, x + (w - 30) / 3, h - 10, fill="#f1f5f9", outline="")
        c.create_text(x + 6, 20, text=t, anchor="w", font=T.font_exact(7, "bold"), fill="#111827")
        for j in range(3 - k):
            c.create_rectangle(x + 4, 30 + j * 20, x + (w - 30) / 3 - 4, 46 + j * 20, fill="#ffffff", outline=a)


def _search(c, w, h, a):
    """進階搜尋：hbn<20 tc>5 有:afm。"""
    c.create_rectangle(12, 12, w - 12, 32, fill="#ffffff", outline=a, width=2)
    c.create_text(18, 22, text="⌕ hbn<20 tc>5 有:afm", anchor="w", font=T.font_exact(8, "bold"), fill="#111827")
    for i in range(3):
        y = 42 + i * 18
        c.create_rectangle(12, y, w - 12, y + 14, fill=a if i == 0 else "#f1f5f9", outline="")
    c.create_text(18, 49, text="S202　hBN 15 nm　Tc 6.8 K", anchor="w", font=T.font_exact(7), fill="#ffffff")


def _related(c, w, h, a):
    """相關量測檔：依檔名、檔頭自動配對樣品。"""
    c.create_oval(w * .38, h * .3, w * .62, h * .7, fill=a, outline="")
    c.create_text(w * .5, h * .5, text="S202", font=T.font_exact(8, "bold"), fill="#ffffff")
    for k, (t, x, y) in enumerate((("PPMS", .14, .2), ("SQUID", .86, .2), ("Raman", .14, .8), ("AFM", .86, .8))):
        c.create_line(w * .5, h * .5, w * x, h * y, fill="#9ca3af", dash=(3, 2))
        c.create_rectangle(w * x - 24, h * y - 9, w * x + 24, h * y + 9, fill="#ffffff", outline="#9ca3af")
        c.create_text(w * x, h * y, text=t, font=T.font_exact(7, "bold"), fill="#111827")



# ---- 0.18 的小圖 ------------------------------------------------------------------------------
def _matdb(c, w, h, a):
    """材料資料庫：材料清單 ＋ 特徵峰。"""
    for i, t in enumerate(("MoS₂", "WSe₂", "NbSe₂", "hBN")):
        y = 12 + i * 22
        c.create_rectangle(10, y, w * .34, y + 18, fill=a if i == 0 else "#f1f5f9", outline="")
        c.create_text(16, y + 9, text=t, anchor="w", font=T.font_exact(8, "bold"), fill="#ffffff" if i == 0 else "#111827")
    box = (w * .42, 12, w - 10, h - 18)
    c.create_line(box[0], box[3], box[2], box[3], fill="#6b7280")
    for x0, hh, nm in ((.3, .55, "E2g"), (.62, .8, "A1g")):
        x = box[0] + x0 * (box[2] - box[0])
        pts = []
        for k in range(30):
            u = (k - 15) / 3.0
            pts += [x + u * 3, box[3] - hh * (box[3] - box[1]) / (1 + u * u)]
        c.create_line(pts, fill=a, width=2, smooth=True)
        c.create_text(x, box[1] + 2, text=nm, anchor="n", font=T.font_exact(7, "bold"), fill=a)
    c.create_text((box[0] + box[2]) / 2, h - 8, text="A1g − E2g = 19 → 1 層", font=T.font_exact(7), fill="#111827")


def _thick_ratio(c, w, h, a):
    """強度比 → 厚度（AFM 校正點）。"""
    box = _axes(c, w, h, "厚度 nm", "E2g/Si")
    x0, y0, x1, y1 = box
    for u in (.15, .4, .75):
        x, y = x0 + u * (x1 - x0), y1 - u * .85 * (y1 - y0)
        c.create_oval(x - 3, y - 3, x + 3, y + 3, fill="#111827", outline="")
    c.create_line(x0, y1, x1, y1 - .85 * (y1 - y0) * 1.0, fill=a, width=2)
    c.create_text(x0 + 6, y0 + 2, text="AFM 校正點", anchor="nw", font=T.font_exact(7, "bold"), fill=a)


def _ramanmap(c, w, h, a):
    """mapping：分布圖 ＋ 一點的光譜。"""
    cols = ("#0d0887", "#5302a3", "#8b0aa5", "#b83289", "#db5c68", "#f48849", "#febd2a", "#f0f921")
    n = 8
    for i in range(n):
        for j in range(6):
            v = (i + j * 0.6) / (n + 3.6)
            c.create_rectangle(10 + i * 14, 10 + j * 14, 24 + i * 14, 24 + j * 14, fill=cols[min(7, int(v * 8))], outline="")
    c.create_rectangle(10 + 5 * 14, 10 + 2 * 14, 24 + 5 * 14, 24 + 2 * 14, outline="#ffffff", width=2)
    box = (w * .62, 14, w - 10, h - 18)
    c.create_line(box[0], box[3], box[2], box[3], fill="#6b7280")
    pts = []
    for k in range(40):
        u = (k - 20) / 4.0
        pts += [box[0] + k * (box[2] - box[0]) / 39, box[3] - .8 * (box[3] - box[1]) / (1 + u * u)]
    c.create_line(pts, fill=a, width=2, smooth=True)
    c.create_text((box[0] + box[2]) / 2, h - 8, text="點一下看光譜", font=T.font_exact(7), fill="#111827")


def _mapoverlay(c, w, h, a):
    """Raman 分布圖疊在 OM 照片上、flake 當區域。"""
    c.create_rectangle(10, 8, w - 10, h - 8, fill=SIO2, outline="")
    c.create_polygon(w * .3, h * .3, w * .55, h * .22, w * .62, h * .62, w * .34, h * .72, fill=FLAKE, outline="")
    cols = ("#440154", "#3b528b", "#21918c", "#5ec962", "#fde725")
    for i in range(7):
        for j in range(5):
            x, y = w * .22 + i * 14, h * .18 + j * 14
            if (i + j) % 6 == 5:
                continue
            c.create_rectangle(x, y, x + 13, y + 13, fill=cols[(i + 2 * j) % 5], outline="", stipple="gray50")
    c.create_rectangle(w * .22, h * .18, w * .22 + 98, h * .18 + 70, outline="#7c3aed", width=2, dash=(5, 3))
    c.create_polygon(w * .3, h * .3, w * .55, h * .22, w * .62, h * .62, w * .34, h * .72, fill="", outline="#f97316", width=2)
    c.create_text(w * .82, h * .5, text="這片的\n平均光譜", font=T.font_exact(7, "bold"), fill="#9a3412")


def _polar(c, w, h, a):
    """偏振：極座標的 cos² 花瓣。"""
    import math
    cx, cy, r = w * .32, h / 2, min(w, h) * .36
    c.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#d1d5db")
    pts = []
    for k in range(73):
        t = math.radians(k * 5)
        rr = r * (0.15 + math.cos(t - math.radians(30)) ** 2) / 1.15
        pts += [cx + rr * math.cos(t), cy - rr * math.sin(t)]
    c.create_line(pts, fill=a, width=2, smooth=True)
    c.create_line(cx, cy, cx + r * math.cos(math.radians(30)), cy - r * math.sin(math.radians(30)), fill="#dc2626",
                  dash=(3, 2))
    c.create_text(w * .7, h * .35, text="主軸 30°", font=T.font_exact(8, "bold"), fill="#dc2626")
    c.create_text(w * .7, h * .6, text="XY/XX < 0.25 → A 模", font=T.font_exact(7), fill="#111827")


def _stitch(c, w, h, a):
    """拼接：幾張重疊的照片 → 一張。"""
    for k, (x, y) in enumerate(((12, 12), (52, 20), (24, 46), (64, 52))):
        c.create_rectangle(x, y, x + 56, y + 40, fill=SIO2, outline="#f59e0b", dash=(3, 2))
        c.create_text(x + 4, y + 3, text=str(k + 1), anchor="nw", font=T.font_exact(7, "bold"), fill="#92400e")
    c.create_line(w * .58, h / 2, w * .66, h / 2, arrow="last", fill="#111827", width=2)
    c.create_rectangle(w * .7, 16, w - 10, h - 16, fill=SIO2, outline="#111827")
    c.create_polygon(w * .76, h * .4, w * .86, h * .34, w * .9, h * .62, w * .79, h * .66, fill=FLAKE, outline="")


def _boxfind(c, w, h, a):
    """框選找 flake：框 → 自動描好、標厚度。"""
    c.create_rectangle(10, 8, w - 10, h - 8, fill=SIO2, outline="")
    c.create_polygon(w * .2, h * .35, w * .4, h * .28, w * .45, h * .62, w * .25, h * .7, fill="#5eead4", outline="#16a34a",
                     width=2)
    c.create_polygon(w * .55, h * .3, w * .72, h * .32, w * .7, h * .6, w * .57, h * .58, fill="#c4b5fd", outline="#9ca3af",
                     dash=(3, 2))
    c.create_rectangle(w * .12, h * .18, w * .82, h * .82, outline="#0ea5e9", width=2, dash=(5, 3))
    c.create_text(w * .32, h * .5, text="≈ 9 nm ✓", font=T.font_exact(8, "bold"), fill="#14532d")
    c.create_text(w * .64, h * .45, text="25 nm", font=T.font_exact(7), fill="#4b5563")


def _vertex(c, w, h, a):
    """編輯邊框：拖頂點、雙擊邊加點、Delete 刪點。"""
    pts = [w * .2, h * .3, w * .55, h * .2, w * .75, h * .55, w * .45, h * .8, w * .18, h * .62]
    c.create_polygon(pts, fill=FLAKE, outline="#f97316", width=2)
    for i in range(0, len(pts), 2):
        c.create_rectangle(pts[i] - 4, pts[i + 1] - 4, pts[i] + 4, pts[i + 1] + 4, fill="#ffffff", outline="#c2410c")
    c.create_rectangle(w * .75 - 6, h * .55 - 6, w * .75 + 6, h * .55 + 6, fill="#f97316", outline="#7c2d12")
    c.create_text(w * .82, h * .42, text="拖", font=T.font_exact(8, "bold"), fill="#7c2d12")
    c.create_oval(w * .63 - 4, h * .38 - 4, w * .63 + 4, h * .38 + 4, outline="#0ea5e9", width=2)
    c.create_text(w * .5, h * .1, text="雙擊邊 ＋ 點　Delete − 點", font=T.font_exact(7), fill="#111827")


def _repro(c, w, h, a):
    """result.json → 同一張圖。"""
    c.create_rectangle(12, 16, w * .38, h - 16, fill="#ffffff", outline="#9ca3af")
    for i, t in enumerate(('"analysis"', '"params"', '"sources"', '"sha256"')):
        c.create_text(18, 28 + i * 16, text=t, anchor="w", font=(T.MONO_FAMILY, 7), fill="#374151")
    c.create_line(w * .42, h / 2, w * .52, h / 2, arrow="last", fill="#111827", width=2)
    c.create_text(w * .47, h / 2 - 12, text="↻", font=T.font_exact(12, "bold"), fill=a)
    c.create_rectangle(w * .56, 16, w - 10, h - 16, fill="#ffffff", outline="#9ca3af")
    c.create_line(w * .6, h - 26, w * .7, h * .5, w * .8, h * .35, w - 16, h * .3, fill=a, width=2)


def _palette(c, w, h, a):
    """色盲友善配色。"""
    cols = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9")
    for i, col in enumerate(cols):
        y = 14 + i * 14
        c.create_line(14, y, w * .55, y + (i % 2) * 6, fill=col, width=3)
    for i, col in enumerate(cols):
        c.create_rectangle(w * .62 + i * 14, h * .4, w * .62 + i * 14 + 12, h * .4 + 12, fill=col, outline="")
    c.create_text(w * .8, h * .75, text="Okabe–Ito", font=T.font_exact(8, "bold"), fill="#111827")



NOTES_CARD = ("✎ 分析筆記", "上面的「✎ 筆記」：每個資料夾一份筆記（資料夾裡的「Magic Tool 筆記.md」，跟著資料走；資料夾不能寫入時存在使用者資料夾）。"
              "寫下這次分析的想法、參數為什麼這樣設、下一步要量什麼，會一起記下時間、分析、檔案和參數，也可以附上目前的圖。"
              "AI 的建議貼進來時勾「這段是 AI 的建議」，會標成「✱ AI」；擁有者的電腦可以讓 AI 自己寫進來（一樣標成 AI）。"
              "刪錯了按「↶ 放回刪掉的」或 Ctrl+Z；寫到一半閃退，下次開啟會問要不要復原。", _notes)


HINT_CARD = ("找不到功能？", "滑鼠停在按鈕上 0.5 秒會說明它做什麼；上方提示列寫下一步要做什麼（「指給我看」會閃一下，"
             "「❏ 看說明」直接翻到那一張說明）；F1 或 Ctrl+K（⌕ 我想要…）打幾個字找功能；「▶ 帶我走一次」用範例一步一步帶你。"
             "這個視窗上面的目錄點了直接跳到那一張，也可以打字搜尋（Ctrl+F）；每一張下面的「▶ 帶我走一次」一步一步帶你按。"
             "完全不知道從哪開始：按左上角的 Magic Tool 圖示（今天想做什麼？）。", _hints)


HELP = {
    "Flake": ("Flake 定位與電極設計", [
        HINT_CARD,
        ("版圖：放好範本", "貼上顯微鏡平台的座標表（晶片左下角、樣品），或直接輸入樣品在晶片上的位置。選 208a 之類的設計檔當 marker 範本，"
         "範本中心（預設是 500 µm 視野框中心）會放到樣品的位置；「◎ 在範本上點中心…」框住中間的 marker 陣列 = 用陣列正中心；"
         "晶片外框（破片尺寸）可以改。", _chip),
        ("自動對位（各倍率一次）", "「＋ 開啟照片」可以一次選好幾個倍率。按「⊛ 全部照片一鍵對位」：看得到 pad / marker 的那張先和範本比對形狀"
         "（縮放、旋轉、平移都自己找；照片右下角的比例尺會先蓋掉），其他倍率一張接一張用照片配準接上，三個對位點自動填好。"
         "同一種 marker 排成格子、有好幾種可能時按「下一個可能 ▸」。「◎ 用所有 marker 精修」把每個完整的 marker 都拿來擬合、列出誤差。"
         "對好一次之後，同樣大小的照片會記住 µm/pixel，下次更快。拉近時畫面自動顯示倍率最高的那張。", _photo3),
        ("選單列（照 KLayout 分類）", "畫布上面多了一排選單：檔案、編輯、顯示、樣品、繪圖、電極、工具、說明（像 KLayout 的 File / Edit / View…）。"
         "每個功能都在它該在的那一類，旁邊寫快捷鍵；按了就跟按那個按鈕一樣（按鈕在別的步驟會先切過去）。", _features),
        ("髒東西（氣泡、殘膠）", "第 3 步「髒東西」：「⌕ 全部照片找髒東西」自動找（每個地方和附近的顏色比，基板上的髒點、flake 上的氣泡都找得到），"
         "「✧ 點一下標」「✏ 描髒東西」自己標，「✕ 點掉」拿掉找錯的。可以選必須避開 / 盡量避開 / 只標記；勾掉「顯示髒東西」只是藏起來，"
         "建議路線、⟂ 沿長邊排、設計規則檢查還是會避開。在一顆髒東西上按右鍵可以單獨改這一顆（必須 / 盡量 / 只標記）或拿掉。", _avoid),
        ("沿長邊排 contact、末端圓角", "第 4 步「⟂ 沿長邊排」：選一片 flake（沒選 = 目標 flake），自動找長邊，照數量 / 寬 / 間距排一排 contact，"
         "每條橫跨 flake、兩邊各超出 1 µm，一邊出線或兩邊交錯；壓到髒東西會整排小幅挪開。「⇅ 換邊」換出線的那一邊。"
         "TaS2 這種第二片：先選它、「新增到」選第二次曝光的那一層再按；或把兩片都標成目標 flake 按「⟂ 兩片一起排」，"
         "各自只排在沒和另一片重疊的地方、自動放到第 1、第 2 次曝光的層。每組 contact 記住接在哪一片，右邊會寫離另一片多近。"
         "末端圓角（預設 0.3 µm、最大半圓頭）讓曝光時 contact 不容易 cracking 連在一起。",
         _contacts),
        ("曝光與製程規則", "第 4 步「曝光與間距」：每一層設定第幾次曝光（鍍哪一種金屬）。不同次曝光碰在一起 = short（錯誤）；"
         "同一次曝光在樣品周圍以外要 ≥ 外圍最小間距（預設 2 µm，lift-off 才不會黏在一起），樣品正上方照你自己判斷。"
         "marker 可以壓，但是最後手段，而且一個 marker 只能被一根壓到（建議路線也照這個走）。「⌕ 檢查製程規則」列出問題。"
         "接到外圍引線可以選「U 形包住尖端」或「直接疊上去」（重疊長度可以設）；「轉角圓弧」讓自動路線的轉角變圓。", _route),
        ("工具模式、圖層編輯", "畫布上面的工具模式照 KLayout 分類：↖ 選取（S，點選、框選，右邊列出每個點的座標）、"
         "✣ 移動（V，按哪裡都拖選著的）、⬚ 局部（L，拖邊拉長縮短、拖頂點；點一下邊 = 加一個頂點、Ctrl + 拖邊 = 拉出尖角；"
         "會吸附到別的形狀的頂點 / 邊的中點，Alt 不吸）、⟷ 量距離（R）、✥ 平移。新增在「畫圖」分頁，合併 / 相減 / 交集在「編輯」分頁。"
         "右邊的點座標可以「⧉ 複製座標」貼到 Excel、改好「⎘ 貼上座標」一次換掉。"
         "圖層右鍵：改名稱、改編號、把選的移到這一層、選這一層的全部；Ctrl+L 換圖層。換完碰到另一次曝光的形狀會馬上提醒，"
         "刻意要接在一起就按「⚭ 故意連在一起」。工具列最右邊「⚙ 自訂」（或在工具列上按右鍵）可以自己決定放哪些按鈕、什麼順序。"
         "選 contact 時右邊最下面看得到每個點的座標（唯讀，可以複製）；量距離、移到座標滑過去就看到會吸到哪個頂點 / 中點。"
         "v0.53 照 KLayout：圖層表點一層 = 之後畫在那一層；「◧ 組合方式」選加上 / 合併 / 擦掉 / 遮罩 / 互斥，畫下去就跟同一層碰到的形狀組合；"
         "量距離旁邊的 ▾ 有九種尺；「↦ 移動距離…」打 dx、dy；雙擊形狀 = 每個點的座標；滑到頂點時畫布左上角寫那個頂點的絕對座標（Ctrl+Shift+C 複製）。", _route),
        ("對位：點三個點", "自動對不上時：開 OM 照片，在照片上點三個 marker（你自己決定哪三個），輸入它們在設計圖上的座標（到 1 nm）。"
         "已經有兩點（或對過一次）之後，點照片上的 marker 會自動帶入設計圖上最近那個 marker 的座標。"
         "可以多點第四個當檢查點，也可以量比例尺。", _photo3),
        ("每一步的小動畫", "左邊每一步上面有一段小動畫，示範這一步在做什麼（範本放到樣品、照片貼到設計圖、點 flake、繞線、匯出）。"
         "第一次進到那一步會自動播，之後點動畫重播。", _hints),
        ("marker 誤差箭頭（可以編輯）", "對位後（第 2 步）畫布上每個 marker 有一支箭頭：從設計圖的 marker 中心指向照片算出來的位置，"
         "放大顯示（「放大」選自動或 ×10 / ×50…）。綠 < 1 個照片 pixel、橘 1–3、紅 > 3，一眼看出哪裡歪。"
         "點箭頭（或下面清單的一列）選它，紫色十字是照片上量到的中心：拖到 marker 真正的中心；配錯或被髒東西蓋住的按 Delete"
         "（或「排除 / 加回」）不用它。放開或排除後馬上用剩下的重新擬合，Ctrl+Z 可以復原。"
         "對位後也會自動找離群的（誤差 > 3 × 其他的 RMS、而且超過 1 個 pixel，倍數可以改），先標灰、上面出現黃色的確認列："
         "「✓ 確認排除」或「↺ 加回來」；「⌧ 找離群的」可以再找一次。", _mkerr),
        ("要避開的東西", "第 3 步「⌕ 全部照片一起找」：每張對好的照片都找顏色和基板不一樣的地方（髒點、外面的 flake），"
         "同一個地方只用倍率最高的那張（看得最清楚）。標了目標 flake 之後會依大小和距離分級（下一張卡片）。不要的選了按 Delete。", _route),
        ("要避開的東西：分級", "外面的 flake 依「大小」和「離目標 flake 的邊多遠」分三級：紅 = 必須避開（近，或很大），"
         "建議路線保持安全距離；橘 = 盡量避開，盡量不壓到；灰色點線 = 不用避開（太小的髒點、太遠的），路線不管它，走得比較直，"
         "設計規則檢查也不警告。四個門檻（太小、太遠、必須的距離、很大）可以改；選一片可以在右邊手動指定。"
         "很薄的（單層、少層石墨烯，比較不會短路）自動降一級：厚度用手動填的、或用選的材料的 OM 校正估的（≤ 1 nm），"
         "沒有厚度時看 OM 對比夠不夠淡（< 8 %）。找避開物時會順便量對比，「◐ 估外面的厚度」可以重新量。"
         "建議路線的預覽也會畫出橘色的範圍，表格寫每一條是繞開還是不得不壓過去。「⌫ 刪除不用避開的」一次清掉。", _avoid),
        ("放大鏡", "點對位點時左上角會出現放大 8 倍的照片和十字線，點得更準。「吸附 marker」預設關閉。", _loupe),
        ("Ctrl + 滾輪放大", "OM 照片和畫布都可以按住 Ctrl（Mac 是 ⌘）轉滾輪，以滑鼠指的地方放大縮小。", _zoom),
        ("描 flake", "用 ✏ 一點一點描，或 ✧ 魔術棒點一下自動長出同顏色的區域。目標 flake、上下層（hBN…）、外面的 flake（繞線要避開）分開標。"
         "新材料會自動用下一個空的圖層編號、以材料命名。", _trace),
        ("contact 陣列", "等寬、等距的 contact：數量、寬度、間距、長度、角度（逆時針，和 KLayout 一樣）、中心 x / y 都可以打數字。"
         "拖曳移動、圓點（⟲）旋轉整組、拉每條的外端改長度；「裁到 flake 邊緣」一次對齊。也有 Hall bar / 四點 / 兩點樣板，可以存自己的樣板。"
         "每一條還可以自己轉角度：拖它外端旁邊的小圓點，或在「每條的角度」打數字（相對整組、逆時針為正）；"
         "「⟲ 整組 +5°」「⟳ 整組 −5°」微調整組方向，「每條轉回 0°」全部轉直。", _contacts),
        ("建議路線", "按「建議路線」：引線往外漸寬（flake 上 1–3 µm、60 µm 外約 7 µm），避開外面的 flake、轉彎不超過 22.5°、"
         "彼此保持間距，最後用 U 形包住外圍引線的尖端。套用前會顯示外面 flake 的位置和安全距離，讓你看清楚怎麼避開的。"
         "照片上看得到、但還沒找過的外面 flake：按建議路線時會先自動在每張對好的照片上找一次（照片換了、重新對位會再找）。", _route),
        ("框選、移動、移到座標", "「↖ 選取」時：點範本的 marker、pad 也可以選；在空白處按住拖一個框 = 框選："
         "由左往右拉（藍色實線）= 整個在框裡的才選，由右往左拉（綠色虛線）= 碰到框的就選，Shift = 加選 / 取消。"
         "只選右邊「圖層」表裡點選的那幾層（Ctrl / Shift 多選；「全部圖層」= 不限）。選好的一組拖任何一個就一起動，方向鍵微調"
         "（Shift = 0.1 µm），Delete 刪（範本的形狀、照片只能移）。「⌖ 移到座標」或在選的東西上按右鍵：先點基準點"
         "（會吸附到頂點 / 中心；右鍵 = 用選取的中心），再打目標 x, y 或在畫布上點，紫色虛線是移過去的樣子，按「✓ 套用」。"
         "範本形狀移過的會記在設計檔，匯出也照移過的位置；「↺ 範本回原位」可以放回去。", _route),
        ("旋轉、複製成陣列", "工具列「⟲ 旋轉…」：選的東西（contact、自己畫的多邊形、範本形狀、照片）轉幾度——角度逆時針為正、"
         "可以打到 0.1°（或按 ±90°、±1°、±0.1°），原點選「選取的中心」「照片的左下角」或在畫布上點；紫色虛線先預覽，"
         "「✓ 套用」轉完關掉，「套用，繼續轉」視窗不關、再按一次同一個角度再轉。contact 接出去的引線一起轉。"
         "「⊞ 複製成陣列…」（KLayout 的 Make Array 要自己算 column / row 向量）：直接打沿方向幾個、垂直方向幾排、"
         "間隔（邊到邊空出來的寬度，或中心到中心）和方向角度，畫布上看虛線預覽再套用；新的也一起選著。"
         "contact 陣列放之前，第 4 步左邊就可以先打數量、寬、間距、長、角度（會記住）；"
         "「拆成單條」把一組拆開，每一條都能單獨拖、移到座標、旋轉。", _contacts),
        ("矩形、多邊形、每個點的座標", "工具列「▭ 矩形」：在畫布上拖一個框（或點兩個角），Shift = 正方形，會吸附到頂點，"
         "畫完還在矩形模式可以接著畫（Esc 結束）；「⬠ 多邊形」一點一點點，雙擊或 Enter 結束；「⌨ 打座標…」打數字加矩形"
         "（兩個角，或中心、寬、高、角度），或把一行一個「x, y」的座標貼上去加多邊形（可以從 Excel 複製兩欄）。"
         "新增之前先在工具列「新增到」選圖層；選「（新增完再問）」的話，加好會跳出小視窗問要放哪一層"
         "（可以勾「之後新增都用這一層」；「取消（不要新增）」= 把剛剛加的拿掉）。contact 陣列、樣板也一樣。"
         "選了矩形、多邊形或 flake：右邊每個點的 x, y 都可以打數字（Enter 套用），「＋ 在後面加一點」「－ 刪這一點」；"
         "矩形還可以直接改中心、寬、高、角度。", _contacts),
        ("像 KLayout 的編輯", "「〰 路徑」：有寬度的線（寬度在工具列「路徑寬」），點每個轉折點、雙擊或 Enter 結束；選了以後右邊可以改寬度和每個轉折點。"
         "工具列「格點」選 0.1 / 0.5 / 1 µm…：畫的點、拖曳的距離、移到座標的點都對齊格點（畫布上有格點）；畫多邊形、路徑時按住 Shift "
         "鎖水平 / 垂直 / 45°。Ctrl+C 複製、Ctrl+V 貼在滑鼠的地方、Ctrl+D 原地複製一份、Ctrl+A 全選；選了以後「⇋ 左右翻」「⇅ 上下翻」"
         "（contact 連引線一起翻）。「⌨ 打座標…」也可以加圓 / 橢圓。右邊圖層表：點「顯示」那一欄 = 這一層顯示 / 隱藏"
         "（藏起來的選不到，匯出還是有）；雙擊一層 = 之後畫的都放這一層（名稱前面有 ✎）。", _contacts),
        ("文字、布林運算、更多形狀", "「A 文字…」：打內容（數字、英文、- _ . / + : ( ) # = °）、字高、角度、對齊、放哪一層，"
         "在畫布上點 = 放在那裡（紫色虛線預覽）；匯出 GDS / DXF 是一筆一筆的封閉多邊形，曝光、蝕刻得出來。"
         "選同一層的兩個以上矩形 / 多邊形（Shift 加選或框選），右邊或右鍵選單：「⊕ 合併」「⊖ 相減」（第一個選的減掉其他的）"
         "「⊗ 取交集」，結果取代原本的形狀（挖出來的洞用一條細縫接到外圈，GDS 沒有洞）。"
         "「⌨ 打座標…」多了圓環、圓角矩形、圓弧（環的一段，內半徑 0 = 扇形）。", _contacts),
        ("尺規、視角、圖層樣式", "「⟷ 量距離」量過的每一段都留在畫面上（寫距離和 Δx、Δy），可以一直量、一次比較好幾段；"
         "量距離時右鍵點一條 = 刪掉，「⌧ 清尺規」全部清掉。工具列「◀」「▶」（Alt + ← / →）回到上一個 / 下一個縮放；"
         "「★ 視角」= 記住現在的視角（例如「整片晶片」「flake 附近」，存在設計檔），之後一點就跳回去。"
         "「▤ 編輯圖層表…」每一層可以設不透明度和花紋（全填、斜線、交叉線、點點、只畫外框）：預設半透明，"
         "contact 底下的 flake 也看得到；只影響畫面，匯出還是全填的多邊形。", _contacts),
        ("重複使用的區塊", "同一組圖形（例如 Hall bar 加引線）要放在好幾個地方：選好那些矩形 / 多邊形 / 文字按「▣ 存成區塊」"
         "（看起來不會動），之後 Ctrl+D、複製成陣列、「▣ 區塊…」→「⊕ 在畫布上點著放」放更多個，每一個可以拖、轉、翻。"
         "要改：選其中一個按「✎ 編輯區塊」，它會拆開讓你改點、加形狀、刪，改好按「✓ 存回區塊」→ 放好的每一個都跟著改。"
         "「✺ 拆開」= 只有這一個變成一般的形狀。contact 陣列不能放進區塊（它是參數化的）。", _contacts),
        ("長大縮小、圓角、對齊、切開", "選了東西以後右邊（或右鍵選單）："
         "「◫ 長大 / 縮小…」每條邊往外長（正數）或往內縮（負數），直角或圓角；勾「另外加一份」+「放到」別層 = 做 etch mask、overlap，"
         "原本的留著。「◠ 圓角…」凸角、凹角半徑分開設；「⇲ 放大縮小…」照倍率放大縮小。"
         "選兩個以上：「靠左 / 水平置中 / 靠右 / 靠上 / 垂直置中 / 靠下」（對齊到選取範圍或最後選的那一個），三個以上還有「水平等距」「垂直等距」；"
         "「換到哪一層」一次全部換。「✂ 切開」在畫布上點兩點畫一條線切成兩塊、「拆開」把碰在一起的幾塊分開、「轉成路徑」長條多邊形變路徑。"
         "工具列「⬚ 拖邊 / 點」（L）：靠近一條邊拖 = 整條邊平移（矩形還是矩形）；空白處框住好幾個頂點（可以跨好幾個形狀）一起拖 = Stretch，"
         "Shift 鎖水平 / 垂直。畫的時候會吸附到頂點、邊的中點、交點、邊上（游標旁有記號），按住 Alt = 不吸附。", _contacts),
        ("整層 Boolean、範本形狀", "「⊕ Boolean…」：A 和 B 各選一層（或「選起來的東西」），運算 OR（合併）/ AND（交集）/ NOT（A 減 B）/ XOR，"
         "A 可以先長大（例如 contact 長 0.5 µm 再減掉），範本的 marker 層也可以拿來減；先按「預覽」看紫色虛線，再「✓ 套用」放到選的那一層。"
         "常做的（例如「etch mask = flake 長 1 µm 減掉 contact」）按「☆ 存成常用」，之後在「常用」選它一鍵做。"
         "範本的 marker / pad：選了按 Delete = 刪掉（畫面上變灰色虛線，匯出時拿掉）、「換到哪一層」、「✎ 轉成自己畫的形狀」；"
         "「↺ 範本回原位」全部恢復。", _layers),
        ("量測、步驟、快捷鍵", "工具列「尺」選：直線、角度（點三點：起點、頂點、終點）、折線（一點一點點，雙擊結束，寫總長）、"
         "量間距（游標靠近兩條邊之間會自動找最近的距離或寬度，點一下留下來）。選一組東西時右邊寫總面積和周長；"
         "選 flake 寫被 contact 蓋住的面積。「◷ 步驟」列出最近做過的每一步（有名字），點一步 = 一次往回好幾步。"
         "快捷鍵：B 矩形、P 多邊形、A 路徑、T 文字、R 尺規、L 拖邊、M 移到座標、O 旋轉、F2 看全部（Shift+F2 看選的）、"
         "G 格點開關、Ctrl+G 存成區塊、Ctrl+Shift+G 拆開區塊；按「⌘ 快捷鍵」或 ? 看全部（可以搜尋）。", _hints),
        ("畫布變大、右鍵選單", "工具列最左邊「◧ 步驟欄」：左邊五個步驟收起來，畫布變大（會記住，再按一次打開）。"
         "選了東西按右鍵：常用的（複製一份、移到座標、旋轉、翻轉）在上面，「⌫ 刪除」（紅字）在最下面。"
         "右邊屬性欄分成幾張小卡片：摘要（範圍、總面積）、編輯、對齊與圖層。拖過的分隔線位置會記住。"
         "外觀（A 清爽淺色 / B 深藍專業 / C 深色模式）在 ⚙ 設定 → 外觀。", _hints),
        ("工具列分頁", "畫布上面的工具列依功能分成五頁：檢視（看全部、樣品、視角、顯示哪些東西）｜畫圖（矩形、多邊形、路徑、文字、"
         "打座標、區塊、新增到哪一層、格點、路徑寬）｜編輯（拖邊 / 點、移到座標、旋轉、陣列、Boolean、步驟）｜量測（量距離、尺的種類、清尺規）｜"
         "匯出（設計規則檢查、到第 5 步匯出、用 KLayout 看）。選取、平移、復原、步驟欄、快捷鍵一直都在最前面。"
         "按快捷鍵（B 矩形、R 量距離…）會自動切到那一頁；說明和導覽要指的按鈕在別頁也會自動切過去。"
         "常用的按鈕可以自己放到最前面：在分頁裡的按鈕上按右鍵「☆ 放到最前面」（最多 8 個，會記住）；前面那一個按右鍵拿掉、左右拖曳排順序。", _hints),
        ("編輯、曲線、二維材料", "選了形狀：「⊘ 鎖定」「◌ 隱藏」（「⊙ 全部顯示」恢復）、「⧉ 組成群組」（點一個 = 整組）、「◣ 倒角…」。"
         "編輯頁「選取」可以只選某一種。拖曳時粉紅色參考線 = 對齊別的東西的邊 / 中心（按住 Alt 不吸）。"
         "路徑：右邊「終點寬」做錐形、「轉角圓角」、「⇥ 延伸到邊」「✂ 修剪到邊」；框選好幾條可以一次改寬、「≈ 等電阻寬度」。"
         "畫圖頁「∿ 曲線」（C）：平滑或三點圓弧；「角度」限制 90° / 45° / 22.5°；「⇱ 匯入 SVG / PNG…」。"
         "選 flake：「▦ 建議 Hall bar」「◫ 沿外框…」。「⌕ 規則…」每層規則、即時檢查（右邊列出問題，點一下跳過去）；檢視頁「寫場」、「⊟ 剖面」（X）、「◈ 3D」"
         "（flake 用 AFM 量的厚度）、「◫ 第二個視窗」、極座標格點。匯出頁：匯出圖 PDF / SVG、「⇄ 比較…」、"
         "「⌨ 腳本…」（對選的每一個各跑一次、錄製巨集、巨集綁數字鍵）、從別的設計匯入。", _layers),
        ("變數、參數化元件", "「ƒ 變數…」定義 W = 2、gap = W/2 這類變數；數字欄位可以打公式（W*2、sqrt(2)*L、gap+0.5）。"
         "「⌨ 打座標…」的形狀選 ▦ Hall bar、van der Pauw、TLM、叉指電極、螺旋線圈、上閘極：填幾個數字就產生。"
         "之後點它，右邊「參數」改數字整組一起重新產生；改了變數按「✓ 套用」，用到的形狀全部跟著變。"
         "工具列「畫圖」的「下一點」可以打座標：x, y、@dx, dy（相對）、@長度<角度；「對稱」選左右 / 上下 / 四向，畫一邊另一邊同步。"
         "編輯頁「⫽ 偏移…」做平行路徑、等距外框；「⊞ 複製成陣列…」可以每個加寬 / 加長（漸變）。", _layers),
        ("圖層樣式、字型、參數", "右邊「圖層」每一層前面的色塊 = 畫布上的顏色和花紋。右鍵一層：只顯示這一層、全部顯示、換顏色、"
         "外框線寬 / 線型、填色花紋（8 種）、不透明度、群組、上移 / 下移；拖一層到別的位置 = 改畫的順序（上面的畫在上面）。"
         "右鍵群組：整組換成同色系（由淺到深）或同一個顏色。整份圖層的樣子可以存成預設（「◫ 樣式預設 ▾」或右鍵 → 樣式預設），之後一鍵套用，也可以設成「新設計自動套用」。"
         "「▤ 編輯圖層表…」可以匯入 / 匯出 KLayout 的 .lyp。「A 文字…」選字型：標楷體（預設，中文也可以）、筆畫字（分大小寫）、"
         "方塊字；匯出時同一段字的筆畫合成一塊。「⌨ 打座標…」做的圓、圓環、圓弧、圓角矩形記住參數：選它，右邊「參數」改半徑就重新產生，"
         "「☆ 存成樣板」之後在「⌨ 打座標加形狀」上面一選就填好。路徑的端點可以選平頭、方頭、圓頭或自己設延伸（工具列「畫圖」的「端點」= 新畫的路徑）。", _layers),
        ("照片：倍率排序、微調、旋轉", "右邊「照片」清單和第 2 步的下拉照倍率排：倍率最大（µm/pixel 最小、看到的 marker 最少）的在最上面，"
         "畫布上也疊在最上面；還沒對位的照片用比例尺或檔名裡的倍率（例如 100x）估。"
         "「↖ 選取」時在照片上點一下（沒有拖）= 選這張照片：拖曳、方向鍵微調位置；「⟲ 旋轉…」預設繞照片的左下角轉"
         "（也可以選中心、或在畫布上點一個點），打度數（逆時針為正）後畫布上先預覽，再按「✓ 套用」。"
         "對位點的設計圖座標會跟著動；「↺ 照片回原位」回到對位算出來的位置。", _photo3),
        ("對位導覽", "第一次對位按「◎ 一步一步帶我對位」：開照片 → 點 marker → 填座標 → 點 2、點 3 → 計算對位 → 檢查誤差，"
         "每一步閃一下要按的地方。", _hints),
        ("自動暫存", "設計沒存檔時每 15 秒自動暫存一份：閃退、停電、直接關掉視窗，下次開啟會問要不要復原。"
         "確定沒問題後記得按「⇩ 存檔」。", _files),
        ("匯出", "整張設計圖存成 DXF（R12，和 208a 一樣的圖層名稱）和 GDS（1 nm），flake 輪廓存成 CSV 給樣品頁的俯視圖用；"
         "可以直接在 KLayout 開啟。", _files),
        ("OM 顏色估厚度", "描好 flake 後按「◐ 估厚度」：比較 flake 和旁邊基板的 OM 顏色對比，用實驗室自己的校正點估厚度。"
         "校正：AFM 量過的 flake 描好，按「＋ 加入校正…」填厚度；同一種材料至少 2 點。換顯微鏡、光源、相機設定要重新校正。", _omthick),
        ("設計規則檢查", "「設計規則檢查」填最小線寬、最小間距，按「⌕ 檢查」：找太細的引線、靠太近（或短路）的引線、"
         "碰到外面的 flake、超出晶片。按「⇑ 匯出」時也會自動檢查，有問題會先問你。", _drc),
        ("拼接照片", "第 2 步「◇ 拼接照片…」：選好幾張互相有重疊的 OM 照片（同一個倍率，順序不重要），自動找哪張接哪張、"
         "拼成一張（重疊的地方漸層，看不出接縫）；找不到重疊的照片會列出來。存好後加進設計，接著照一般的方式對位。", _stitch),
        ("框選找 flake", "第 3 步「⬚ 框選找 flake」：在照片上拖一個框，框裡和基板顏色不一樣的區域自動描好；有 OM 校正點時每片估厚度，"
         "在「目標厚度」範圍裡的先勾好（畫布上綠色實線），確認後「✓ 加入勾選的」。薄的、較厚的一階也會分開列出來。"
         "其中一片用 AFM 量過：在結果視窗下面選「第幾片」、填厚度按「＋ 加入校正」，其他片馬上重算（填錯可以「↶ 取消剛加的」）。",
         _boxfind),
        ("疊 Raman mapping", "第 3 步「⌗ 疊 Raman mapping」：先在 Raman 頁畫好分布圖（峰位、應變、層數…），按「＋ 從 Raman 頁加入」，"
         "再拖曳或「⊙ 兩點對齊」（分布圖上一個認得出來的地方、照片上同一個地方，點兩組就自動轉正、對比例）。"
         "放好後選一片 flake 按「◩ 選的 flake → Raman 區域」：Raman 頁只統計那片裡的點、畫那片的平均光譜；"
         "Raman 頁的「底圖」選 OM 照片，分布圖就疊在照片上（存圖、匯出也看得到）。", _mapoverlay),
        ("編輯邊框", "選一片 flake 後：拖白色方塊（頂點）改形狀；在邊上雙擊加一個頂點；點一個頂點（變橘色）再按 Delete 只刪那一點"
         "（至少留 3 點）；Ctrl+Z 可以退回。", _vertex),
        ("顯微鏡設定", "OM 的顏色會因顯微鏡、物鏡、光源、相機設定而不同：「厚度（OM 顏色）」上面的「顯微鏡設定」選目前用的那一台"
         "（「＋ 新增設定…」加一台）。加校正點、估厚度、框選找 flake 都只用那個設定的校正點，不會混在一起。", _omthick),
    ]),
    "AFM": ("AFM 影像分析", [
        HINT_CARD,
        ("開啟 TIFF", "直接讀 Park Systems 的 TIFF（也可以讀 Bruker NanoScope 的 .spm、Gwyddion 的 .gwy）。檔名 202_261014_… 會自動認出樣品 202、日期 2026-10-14。", _afm_open),
        ("校正", "平面校正 → 逐行校正 → 遮罩（flake 不參與校正）→ 去刮痕 → 歸零，每一步都可以手動選方法、調參數，和 Gwyddion 對照。", _afm_level),
        ("處理紀錄（套到整批）", "「☰ 處理紀錄…」把目前的 整平 → 去刮痕 → 量台階 記成一條紀錄：線 / 框記成影像的相對位置，"
         "不同 pixel 數也套得上；flake 每張位置不同就選「自動：高度分布兩群相減」。「▶ 套到整批」在背景量資料夾裡每個高度檔，"
         "結果一張表（summary.csv）；「⇩ 存紀錄…」存成檔案給同學，讀進來可以「↧ 套到目前這張」。", _batch),
        ("line profile 與台階", "在影像上拖一條線（可以設線寬取平均）；拖兩端的圓點拉長、轉方向，拖中間平移，方向鍵微調。"
         "「兩側基板拉成水平」：用 flake 左右兩邊的基板擬合一條直線當基準，沿著線的傾斜去掉、左右基板一定等高；"
         "也會列出左、右邊緣各自的高度（頂面不平時會不一樣）。也可以自己在 profile 上選基板 / flake 頂的範圍。", _afm_profile),
        ("平台框選（最準）", "在影像上框幾塊基板（藍）和要量的那一層（紅）：用基板框擬合平面去傾斜，高度 = 紅框 − 藍框。"
         "每一框是幾百個點的平均，比一條線不容易被雜訊、灰塵影響。框可以拖（中間移動、邊或角改大小），點一下選取、右鍵刪掉。", _afm_hist),
        ("自動框", "✧ 依遮罩自動在 flake 上下左右框基板（避開別的 flake 和髒東西）、在 flake 內縮一圈框頂；先畫虛線、"
         "列出預估高度，問你要不要套用，套用後再微調。", _afm_hist),
        ("量測紀錄", "「存這次量測」把檔案、方法、線或框的位置、校正參數和結果存起來，可以比較、還原；"
         "重開同一個檔案時會自動還原上次的線和框。", _afm_write),
        ("正反方向平均", "有同一次掃描的 Forward / Backward 時，同樣的線或框兩個都量、取平均（可以抵消回饋造成的偏差）。", _afm_level),
        ("平行線", "Line profile 可以一次拉好幾條平行線（例如 5 條），每條一個值，給出平均 ± 標準差。", _afm_profile),
        ("Ctrl + 滾輪放大", "影像、profile、厚度分布圖都可以按住 Ctrl（Mac 是 ⌘）轉滾輪，以滑鼠指的地方放大縮小；"
         "縮回原本大小就停。換校正方法重畫時，放大的範圍會留著。", _zoom),
        ("厚度分布圖", "flake 上每一點的厚度（扣掉基板平面），標出最厚 ▲、最薄 ▼、最接近平均的位置 ●；頂面不平時看哪裡最適合量。", _afm_hist),
        ("三點校正", "和 Gwyddion 一樣：三個綠色十字可以拖、可以打座標，每一點取「平均半徑」內的平均，表格顯示校正前後的高度。", _afm_level),
        ("寫入樣品、送到蝕刻", "量到的厚度可以寫進樣品紀錄（AFM 那一步），或送到 Etching 的精靈；也可以匯出 PNG、CSV，或在 Gwyddion 開啟。「看原始（整平前）」勾一下影像換成原始檔，切換著看就能對比；匯出 PNG 先開預覽小視窗：選處理後、原始或左右並排的對比、只存影像或下面的圖，右邊看到存出來的樣子再存；「一次存整批」把同資料夾的其他檔案用同樣的設定一個一個存起來，還可以順便做總表（縮圖大圖、網頁簡報、數值 CSV，可以照厚度排序、依樣品編號分組）；清單可以篩選（例如 Forward、日期，常用的可以存起來）；網頁簡報多一頁趨勢圖（厚度對樣品編號 / 日期），數值總表可以只要幾欄、「↻ 重做總表」不用重存每張圖；做好的網頁簡報可以一鍵加進樣品頁做的那份。", _afm_write),
        ("粗糙度、顆粒", "量法選「粗糙度、顆粒」：範圍（框、基板、flake 上、整張）先扣掉平面，算 ISO 面粗糙度 Sa、Sq、Sp、Sv、Sz、"
         "Ssk（> 0 = 有突起）、Sku（高斯雜訊約 3），和 Gwyddion 的 Statistical Quantities 一樣。高於門檻的一塊一塊標成顆粒"
         "（介面的氣泡、殘膠）：自動門檻（Otsu，至少 3 倍雜訊）或自己打 nm；黏在一起的可以用分水嶺分開，也可以改找凹洞。"
         "匯出 CSV 有每個顆粒的面積、等效直徑、高度、位置。", _afm_hist),
        ("結果在最上面、復原", "量到的結果固定在中間欄最上面（不會捲走），平常只顯示前三行，「▾ 全部」看細節。"
         "校正平常收起來，只留一行摘要，點摘要或「▸ 展開」才看到每一步。拉錯線、框錯了按 Ctrl+Z（或 ↶）退回，Ctrl+Y 重做。", _afm_profile),
        ("論文用圖、色盤", "中間欄的「顯示與其他工具」：「色盤」可以換 afmhot、gray、cividis、viridis…（cividis、viridis 色盲也看得清楚）。"
         "「≣ 論文用圖」存一張有比例尺、色條、pt 字的影像：600 dpi PNG ＋ PDF，直接放進論文。", _paper),
        ("PSD / 自相關、3D", "同一區的「↗ PSD / 自相關」：功率譜密度和自相關函數，看表面起伏的特徵長度（相關長度）；"
         "「◈ 3D 高度」：3D 高度分析（下一張卡片）。都是另外開一個視窗，可以存圖。", _psd),
        ("3D 高度分析", "「◈ 3D 高度」：像 Gwyddion 的 3D 視窗，拖曳旋轉、Shift + 拖曳平移、滾輪縮放、雙擊回到初始；"
         "斜看 / 正上方 / 側面一鍵切換，Z 放大（自動 = 高低差畫成長邊的 25 %，1 = 真實比例）、色盤、光影、軸和 Z 比例尺。"
         "右邊「高度平面」：平面以下變藍，寫出平面以上的面積、佔多少、平均高出多少和體積；「✧ 自動找台階」把高度分成基板 / flake 兩群，"
         "平面放在分界、寫出台階高度；有髒點、刮痕的話上面選「⬚ 框範圍」在表面拉一個框，台階和面積只算框裡。"
         "上面選「⟷ 剖面線」在表面拉一條線，右邊馬上畫那條線的高度（寫出高低差，可存 CSV）；在剖面圖上點兩點 = 高度差、"
         "拖一段 = 那段的平均，拖兩段 = 台階高度（比看兩端準）。平行線選 3、5…條：取平均、中位數（一條壓到髒點也不影響）或各自畫。"
         "「→ AFM 頁 profile」把同一條線送到 AFM 頁做台階擬合、算層數，「✍ 寫入樣品…」寫進紀錄。"
         "框的用法選「排除框起來的」：把髒點、刮痕一塊一塊框掉，其他地方照算。"
         "「⟂ 垂直邊緣」：點 flake 的邊緣一下，自動拉一條垂直於邊緣的剖面（長度可以改），邊緣兩側各放一段，直接寫出台階。"
         "線、框、段會記在這個檔案的量測紀錄裡，下次打開同一個檔案的 3D 自動放回去。"
         "「⤢ 放大剖面圖」開一個大的剖面圖視窗（上面也可以點、拖量測），「⇩ 存剖面圖…」用存圖小視窗存（報告、簡報、期刊尺寸）。"
         "下面的「⇩ 存圖…」也用存圖小視窗存 3D 畫面：選視角、Z 放大、背景、要畫的東西、標題和大小，預覽就是存出來的樣子；"
         "「存幾張」可以一次存一組視角（分開存或排成一張比較圖），每一格的視角自己選，版面三格或 2 × 2 四格。"
         "選「↻ 旋轉」時在表面點一下讀 x / y / z，點兩點 = 高度差和距離。「⇩ 存圖…」存 2 倍解析度的 PNG，「◩ 存旋轉 GIF…」存轉一圈的動畫（簡報、組會用）。", _height3d),
        ("整批粗糙度", "「▥ 整批粗糙度」：目前資料夾裡的每個檔案都用現在的校正和範圍算 Sa、Sq、Sz（在背景跑），"
         "存成 summary.csv，順便每張存一張縮圖，放在輸出資料夾的「整批_日期時間」裡。", _batch),
        ("層數、台階擬合", "量到台階時結果會多一行層數換算（hBN 一層 0.333 nm、石墨烯 0.335 nm）；"
         "也會用台階函數（erf）擬合 profile 得到另一個高度，和原本的方法差很多時會提醒你檢查。", _layers),
    ]),
    "Samples": ("樣品（製程紀錄）", [
        HINT_CARD,
        ("選樣品", "左邊是樣品清單，可以搜尋、篩選狀態；選了以後中間是時間軸。", _list_pick),
        ("時間軸", "每一步（轉移、AFM、contact…）的日期、參數、照片都在這裡；可以編輯、新增。", _timeline),
        ("flake 設計", "Flake 定位頁匯出的 CSV 會出現在俯視圖；設計檔存在樣品資料夾的 flake_design 裡。", _trace),
        ("做簡報（網頁簡報）", "「⇑ 做簡報」→「◍ 做成網頁簡報」：一個 HTML 檔，瀏覽器打開就能全螢幕播放（← → 翻頁、F 全螢幕），"
         "每頁都有動畫；「◐ 風格」分頁可以先看 3 種風格的預覽。要 PowerPoint 檔按「◰ 另存 PPT」。"
         "左邊「附上整批總表」勾存圖「一次存整批」做的網頁簡報，會接在這份後面（總表、趨勢圖、每個檔案一頁）。", _timeline),
        ("在瀏覽器裡編輯簡報", "打開網頁簡報按 E（或右下角 ✎）：點一下選取、拖曳移動、拉角落縮放、按兩下改字 / 換圖；"
         "拖曳和拉大小時會吸附別的東西的邊和中線、頁面中線、一樣的間距（粉紅標籤寫間距）、同寬同高，按住 Alt 不吸附；"
         "「▦ 對齊」：靠左 / 置中 / 靠右 / 上 / 中 / 下、左右或上下等距、同寬 / 同高 / 同大小（以第一個選的為準，圖片保持比例）、"
         "格線（20 / 40 / 80 px，按 G 開關）、安全邊界；"
         "上面的工具列加文字、色塊、圖片（也可以直接貼上截圖或拖圖檔進來）、改字色底色、上下層、複製刪除；"
         "左邊縮圖點一下換頁、拖曳排順序、加頁 / 複製頁 / 刪頁。Ctrl+Z 復原；修改自動記在這台電腦，"
         "Ctrl+S 存成檔案（Chrome / Edge 選原來的檔案就會蓋過去）。按「？」看全部快速鍵。", _timeline),
        ("自動暫存", "步驟、結果的編輯視窗打到一半，每 8 秒自動暫存；閃退或直接關掉，下次開啟按「復原」就回到那個視窗。", _files),
        ("做簡報的導覽", "做簡報視窗左下角「▶ 帶我走一次」：選樣品 → 標題 → 每一步放不放、大照片 → 說明 → 做成簡報。", _hints),
        ("大照片（投影用）", "做簡報視窗的步驟清單點「大照片」欄（出現 ▨）：那一步只放一張大的 OM 照片，右邊放剖面、參數和備註。"
         "PPT 和網頁簡報都一樣，頁數不變。", _bigphoto),
        ("Ctrl + 滾輪放大", "示意圖和 OM 照片檢視都可以按住 Ctrl（Mac 是 ⌘）轉滾輪，以滑鼠指的地方放大縮小；照片可以拖曳、連點兩下回到整張。"
         "示意圖的「存圖」先開預覽小視窗：剖面 / 俯視、畫到哪一步、中英文、標題、大小（簡報或期刊 89 / 183 mm），確認了再存。", _zoom),
        ("QR 標籤", "「＃ QR 標籤」：選的樣品（或清單裡全部）做成 A4 貼紙（3 × 8 張），每張左邊 QR code、右邊編號和類型；"
         "存成 PDF 或 PNG，印出來貼在樣品盒上；手機掃了看得到編號、類型、開始日期、專案。", _qr),
        ("看板", "「☰ 看板」：依狀態（製作中、擱置、量測中、已量測、放棄）分欄看所有樣品，一眼看出哪些卡住了；點一張卡片跳到那顆樣品。", _kanban),
        ("進階搜尋", "搜尋框可以打條件：hbn<20（hBN 厚度小於 20 nm）、tc>5、r<1000、有:afm、沒有:contact、狀態:量測中，"
         "可以一起打（空白隔開 = 而且）。滑鼠停在搜尋框上有完整說明。", _search),
        ("相關量測檔", "選一顆樣品，概覽會在背景找各機台資料夾（PPMS、SQUID、Raman、AFM 目前開的資料夾）裡檔名有這顆樣品編號的檔案，"
         "按「在 Magic Tool 開啟」直接到那一頁打開。新增結果時也會依檔名、檔頭猜是哪一顆樣品。", _related),
    ]),
    "Etching": ("蝕刻速率紀錄", [
        HINT_CARD,
        ("新增紀錄", "① 先選樣品種類（⚗ 測試片：hBN + marker／≡ 實際樣品：hBN / graphene / hBN）→ ② 選怎麼量 → "
         "③ 只填紅色的格子（其他收在 ④ 選填）；下面即時算出蝕刻率。製程條件會帶入上次的值，點開才改。", _etch),
        ("沒網路的時候（離線）", "紀錄一定先存進本機 CSV。寫 Google Sheet 時沒網路：自動排進待送清單，右上角顯示「☁ 3 筆待送」，"
         "連上網路自動補送（已經送到的不會重送）；按 ☁ 看清單、「⇪ 現在送出」。讀 Google Sheet 讀不到時用上次存的副本，"
         "上面寫「離線副本 12/10 15:30」。網路不穩時可以開「離線模式」（⚙ 設定 → 連線與更新，或在待送清單裡勾）：不自動連網，"
         "按「⇪ 現在送出」或關掉時才送（和 LowTempAnalysis 共用同一個開關）。樣品紀錄、研究日誌沒寫進試算表的也會一起補送；"
         "從離線恢復時右下角短暫顯示「已連線，補送 N 筆」，排超過 7 天還沒送出會提醒一次。", _hints),
        ("配方速率總表", "「▮ 速率總表」：每一列一個配方（機台、氣體、功率、壓力都一樣）、每一欄一種材料（加上一起量的 SiO2），"
         "格子是最近幾筆的平均蝕刻率（括號是筆數）；⚠ = 最近一筆超出管制界線或連續偏一邊。點一格：下面列出那幾筆的歷史和管制圖，"
         "「→ 在 Etching 頁看管制圖」直接選好那幾筆。", _control),
        ("精靈的導覽", "精靈右上角「▶ 帶我走一次」：一段一段亮起要填的欄位（樣品 → 製程 → SiO2 → 材料 → 寫入），"
         "填好自動到下一段。", _hints),
        ("實際樣品（光阻還在）", "精靈右上「① 樣品種類」選「≡ 實際樣品」：hBN / graphene / hBN 疊層、曝光出 contact 去蝕刻、光阻沒去掉。"
         "顯影後沿著開口掃一次 AFM（SiO2 → bottom hBN → top hBN 的台階 = T_bot、T_top），蝕刻後同一條線再掃一次"
         "（H_bot、H_tot、H_m、光阻台階 P_h、P_m）。左邊的圖上每個量是一支箭頭：游標放在格子上箭頭會變紅，點箭頭跳到那一格。"
         "不用全部填，填得越多能算的算法越多。marker 預設高度不變；會變的話選「marker 高度會變」填變了多少。「② 怎麼量」的小卡直接選算法（每張寫能不能算、缺幾格）；流程分頁 ② / ④ 的卡通教你 AFM 怎麼掃、每一階填哪一格。", _etch_stack),
        ("計算過程", "「∑ 計算過程」（精靈下面、或紀錄表選一筆）：每個算法各自一塊，有示意圖、用到的量、假設、公式、"
         "代入數字的每一步、結果和誤差，預設收起來、點標題展開。R1 marker 當基準、R2 光阻當尺（都不需要 SiO2）、"
         "R3 用以前同配方的 r_SiO2、R4 吃穿後的殘留台階；算法之間差太多會標出來。"
         "也會提示再幾秒吃到 graphene、吃穿 bottom hBN、光阻還能撐多久。每個算法還有「每個量是什麼、為什麼要它」："
         "每個量一張小圖（只亮那一支箭頭）加上物理意義；游標停在卡片上，上面的大圖只亮那一個。"
         "R1b（只有 bottom 的地方）和 R1t（整疊）差太多時，會判斷整疊那邊是不是吃到 graphene 被擋了一下、大約延遲幾秒；"
         "填了量測處和測試片的開口寬度，窄很多時會提醒 RIE lag，也會算探針碰得到底的寬度。", _etch_stack),
        ("推導動畫", "「▶ 這個算法怎麼算」按一下就自動播完：先一個一個介紹要量的量（物理意義、為什麼要它），"
         "再播蝕刻前怎麼掃 → 蝕刻 → 蝕刻後怎麼掃 → 式子怎麼推 → 代入你的數字。可以暫停、上一步 / 下一步；"
         "取消勾「先介紹每個量」就直接從推導開始。測試片的「▶ 這個量法怎麼算」也一樣。", _etch_stack),
        ("自動暫存", "精靈填到一半每 8 秒自動暫存；閃退或直接關掉，下次開啟按「復原」數字就回來。", _etch),
        ("AFM 台階", "AFM 頁量到的台階可以直接送過來。", _afm_profile),
        ("看紀錄", "中間是蝕刻紀錄的表格；上面可以選來源：本機 CSV、Google Sheet，或範例資料（唯讀）。"
                "第一次用可以先選範例資料看看。", _list_pick),
        ("看趨勢", "左邊選分析：蝕刻速率趨勢、多時間線性擬合、條件比較（平均 ± 標準差），右邊就會出圖。", _features),
        ("管制圖", "選「管制圖（製程穩定度）」：同一個配方的蝕刻率依時間排，畫中心線和 ±3σ；"
         "超出 3σ 或連續好幾筆偏同一邊會標紅列出來（腔體狀況變了、或量測出問題）。不同線寬的紀錄分開算。", _control),
        ("反推蝕刻時間", "選「反推蝕刻時間」，填目標深度：用選好的紀錄（同一個配方）算建議蝕刻時間 ± 不確定度；"
         "有好幾個不同時間的紀錄時會擬合起始延遲 t₀。腔體狀況會慢慢變：參數「只用最近幾筆」可以只用最近的紀錄；"
         "配方很多時，「只看哪顆樣品用過的配方」填樣品編號就只畫那幾個。", _reverse),
        ("重現以前的圖", "「↻ 重現…」選以前「匯出結果」資料夾裡的 result.json：自動切到那一頁、選同樣的檔案、"
         "分析和參數，重畫同一張圖。檔案搬過家會在 result.json 旁邊、目前的資料夾找同名的；內容和當時不一樣、"
         "或當時是別的版本會提醒你。", _repro),
    ]),
    "PPMS": ("PPMS 電阻量測", [
        HINT_CARD,
        ("選資料", "選資料夾或檔案（Quantum Design 的 .dat）。", _list_pick),
        ("選分析", "左邊選功能（快速檢視、參數萃取、批次比較），右邊出圖。", _features),
        ("自訂公式擬合", "「參數萃取 → 自訂公式擬合」：自己打公式（R0 + A*T^2、R0*exp(Ea/T)…，可以用 exp、log、sqrt、tanh…），"
         "參數寫初始值和範圍（A = 1e-3 [0, 1]；n = 2 固定），或選範本（費米液體、冪次、熱激發、VRH、Kondo，初始值自動猜）。"
         "給參數 ± 誤差、R²，下面畫殘差；匯出時公式、參數設定和結果都存進 result.json。", _curve_fit_card),
        ("存圖、匯出", "Ctrl+S 存圖、Ctrl+E 匯出數據；F5 重畫。有修正原始資料的分析勾「顯示原始（修正前）」可以打開 / 關掉原始的圖來對比；"
         "存圖時選存修正後、原始或對比（檔名可以改）。「存圖」會先開小視窗：右邊是存出來的樣子（幾 × 幾 pixel、期刊尺寸幾 mm），左邊可以只存其中一張、改標題和大小，確認了再存（⚙ 設定可以關掉預覽）。小視窗會記得這一頁上次存的選擇，「↺ 回到預設」清掉；「存到」可以選最近存過的資料夾和檔名，「⇩ 直接存」不開存檔視窗（同名自動加 _2）；「一次存整批」把同一個分析套到同資料夾的其他量測檔，還可以順便做總表（縮圖大圖、網頁簡報）和數值總表（CSV：Tc、峰位…，可以只要幾欄），網頁簡報多一頁趨勢圖（Tc 對日期…）。", _export),
        ("Ctrl + 滾輪放大", "按住 Ctrl（Mac 是 ⌘）在圖上轉滾輪，以滑鼠指的地方放大縮小；縮回原本大小就停。", _zoom),
        ("整批跑、分析範本", "「★ 範本」把分析＋參數存起來，下次一鍵套用。「▥ 整批…」把同一個分析套到資料夾裡每個檔案"
         "（每個檔分開算、在背景跑），結果表接成一張摘要表（每個檔案一列），存成 summary.csv，順便每個檔存一張圖；"
         "讀不了的檔案列在 errors.csv，不會整批停下來。", _export),
        ("復原、進階設定", "改錯參數按 Ctrl+Z（或參數旁的 ↶）退回，Ctrl+Y 重做；連續打字算一次。"
         "圖上的改動（拖過的圖例 / 標註、隱藏的線、改過的標題、Raman 的峰標註）也一起照順序復原。圖上按右鍵有更多：Raman 可以「在這裡加峰標註」、"
         "刪除或改某個峰標註；雙擊圖的標題可以改。"
         "比較少改的參數（單位、平滑、擬合範圍…）收在「▸ 進階設定」裡，改過幾項會寫在標題上。", _features),
        ("處理方法（論文用）", "「☰ 複製方法」複製一段英文方法敘述（Tc 怎麼定義、背景怎麼扣…），可以直接貼進論文；"
         "下面附參數、檔案和軟體版本。「匯出結果」會多一個方法.txt，存的圖檔裡也寫了方法（PNG / PDF / SVG）。", _export),
        ("量測中即時看", "勾「≈ 即時更新」：選的 .dat 檔有新的資料（量測中檔案一直變長）就自動重畫，每 4 秒看一次；"
         "在辦公室就能看降溫曲線跑到哪了。", _features),
        ("一句話說結論（簡單模式）", "標題列的「☰ 完整」點一下換成「☆ 簡單」：圖上面會用一句話說結果（例如「看起來像只有一層的石墨烯」），下面一行說這張圖怎麼看；"
         "左邊清單改成「幾度會變成超導？」這種問題，選欄位、重做這些少用的收起來。點那一塊可以看詳細數字；有「⚠ 提醒」時要點開看。"
         "再點一次換回完整。拿給沒有背景的人看、或教新同學時用。", _features),
        ("圖上的字換成英文", "圖的樣式 →「圖上的字」選 English（存圖小視窗也有）：標題、軸、圖例、圖裡的說明都換成英文，介面、文字結果還是中文；"
         "選回「中文」就變回來。自己打的標題、軸標籤和檔名不會被改。換檔案後看得出來是哪一種量測、但現在用的分析不合時，"
         "圖上面會有一列「這個檔：…」，按「改用…」就換；按 ✕ 之後不再提。", _journal),
        ("期刊尺寸、結果卡片", "圖的樣式 →「圖的大小」選「期刊單欄 89 mm」「期刊 1.5 欄」（120 mm）「期刊雙欄 183 mm」：字自動換成 7 pt，"
         "存圖就是那個實際大小（600 dpi 以上、不裁邊），放進論文不用再縮放、字也不會變小。"
         "圖上面的結果卡片列出這次最重要的幾個數字（Tc、n、μ、ξ…），不用往下找結果文字（圖區太矮時先收起來，數字在下面的文字結果也有）。", _journal),
        ("R–H：磁阻與 Hall", "選「R–H：磁阻與 Hall」：來回掃的 R–H 自動對稱化（Rxx）、反對稱化（Rxy），算 MR (%)、"
         "Hall 斜率 → 載子濃度 n、電子或電洞；填通道寬 W、長 L 還會算遷移率 μ。有磁滯時選「上升 / 下降支分開」。", _rh),
        ("Hc2 相圖、GL 擬合", "選「Hc2(T) 相圖與 GL 擬合」：每條 R–T（不同磁場）或 R–H（不同溫度）找 50% / 90% / 10% Rn 的點，"
         "畫 Hc2(T)。垂直場擬合 GL 直線得到相干長度 ξ(0)、WHH 估 Hc2(0)；平行場配合 ξ 算超導層厚度。", _hc2),
        ("BKT 轉變", "選「BKT 轉變（2D 超導）」：R–T 用 Halperin–Nelson 擬合 T_BKT，也畫 (d lnR/dT)^(−2/3) 的直線；"
         "或選 I–V，每個溫度擬合 V ∝ I^α，α = 3 的溫度就是 T_BKT。兩種一起看比較可靠。", _bkt),
        ("片電阻、電阻率", "R–T、R–H 的「幾何」選片電阻 R□ 或電阻率 ρ，填通道寬、長（電阻率再填厚度），"
         "圖和結果直接用 Ω/□ 或 Ω·cm，不同樣品可以直接比。W、L 可以從 Flake 定位頁的電極設計看。", _sheet),
        ("重現以前的圖", "「↻ 重現…」選以前「匯出結果」資料夾裡的 result.json：自動切到那一頁、選同樣的檔案、"
         "分析和參數，重畫同一張圖。檔案搬過家會在 result.json 旁邊、目前的資料夾找同名的；內容和當時不一樣、"
         "或當時是別的版本會提醒你。", _repro),
        ("色盲友善配色", "好幾條曲線疊在一起時，預設用色盲友善的配色（Okabe–Ito：紅綠色盲也分得出來，印成黑白也比較好認）。"
         "⚙ 設定 → 外觀 →「曲線配色」可以換（也有 Tol bright、舊版的鮮豔配色）。", _palette),
    ]),
    "SQUID": ("SQUID 磁矩量測", [
        HINT_CARD,
        ("選資料", "選資料夾或檔案（MPMS 的 .dat）。", _list_pick),
        ("選分析", "M–T、M–H 等分析在左邊選。", _features),
        ("自訂公式擬合", "「參數萃取 → 自訂公式擬合」：自己打公式、設參數範圍，或選範本（Curie–Weiss、Bloch T^3/2、Langevin）；"
         "結果和誤差存進 result.json。", _curve_fit_card),
        ("存圖、匯出", "Ctrl+S 存圖、Ctrl+E 匯出數據。有修正原始資料的分析（扣背景、對稱化、退磁修正…）勾「顯示原始（修正前）」"
         "可以打開 / 關掉原始的圖來對比；存圖時選存修正後、原始或對比（檔名自動加 _修正後 / _原始 / _對比，存檔視窗裡可以改）。「存圖」會先開小視窗：右邊是存出來的樣子（幾 × 幾 pixel、期刊尺寸幾 mm），左邊可以只存其中一張、改標題和大小，確認了再存（⚙ 設定可以關掉預覽）。小視窗會記得這一頁上次存的選擇，「↺ 回到預設」清掉；「存到」可以選最近存過的資料夾和檔名，「⇩ 直接存」不開存檔視窗（同名自動加 _2）；「一次存整批」把同一個分析套到同資料夾的其他量測檔，還可以順便做總表（縮圖大圖、網頁簡報）和數值總表（CSV：Tc、峰位…，可以只要幾欄），網頁簡報多一頁趨勢圖（Tc 對日期…）。", _export),
        ("Ctrl + 滾輪放大", "按住 Ctrl（Mac 是 ⌘）在圖上轉滾輪，以滑鼠指的地方放大縮小；縮回原本大小就停。", _zoom),
        ("整批跑、分析範本", "「★ 範本」把分析＋參數存起來，下次一鍵套用。「▥ 整批…」把同一個分析套到資料夾裡每個檔案"
         "（每個檔分開算、在背景跑），結果表接成一張摘要表（每個檔案一列），存成 summary.csv，順便每個檔存一張圖；"
         "讀不了的檔案列在 errors.csv，不會整批停下來。", _export),
        ("復原、進階設定", "改錯參數按 Ctrl+Z（或參數旁的 ↶）退回，Ctrl+Y 重做；連續打字算一次。"
         "圖上的改動（拖過的圖例 / 標註、隱藏的線、改過的標題、Raman 的峰標註）也一起照順序復原。圖上按右鍵有更多：Raman 可以「在這裡加峰標註」、"
         "刪除或改某個峰標註；雙擊圖的標題可以改。"
         "比較少改的參數（單位、平滑、擬合範圍…）收在「▸ 進階設定」裡，改過幾項會寫在標題上。", _features),
        ("處理方法（論文用）", "「☰ 複製方法」複製一段英文方法敘述（Tc 怎麼定義、背景怎麼扣…），可以直接貼進論文；"
         "下面附參數、檔案和軟體版本。「匯出結果」會多一個方法.txt，存的圖檔裡也寫了方法（PNG / PDF / SVG）。", _export),
        ("量測中即時看", "勾「≈ 即時更新」：選的 .dat 檔有新的資料（量測中檔案一直變長）就自動重畫，每 4 秒看一次；"
         "在辦公室就能看降溫曲線跑到哪了。", _features),
        ("一句話說結論（簡單模式）", "標題列的「☰ 完整」點一下換成「☆ 簡單」：圖上面會用一句話說結果（例如「看起來像只有一層的石墨烯」），下面一行說這張圖怎麼看；"
         "左邊清單改成「幾度會變成超導？」這種問題，選欄位、重做這些少用的收起來。點那一塊可以看詳細數字；有「⚠ 提醒」時要點開看。"
         "再點一次換回完整。拿給沒有背景的人看、或教新同學時用。", _features),
        ("圖上的字換成英文", "圖的樣式 →「圖上的字」選 English（存圖小視窗也有）：標題、軸、圖例、圖裡的說明都換成英文，介面、文字結果還是中文；"
         "選回「中文」就變回來。自己打的標題、軸標籤和檔名不會被改。換檔案後看得出來是哪一種量測、但現在用的分析不合時，"
         "圖上面會有一列「這個檔：…」，按「改用…」就換；按 ✕ 之後不再提。", _journal),
        ("期刊尺寸、結果卡片", "圖的樣式 →「圖的大小」選「期刊單欄 89 mm」「期刊 1.5 欄」（120 mm）「期刊雙欄 183 mm」：字自動換成 7 pt，"
         "存圖就是那個實際大小（600 dpi 以上、不裁邊），放進論文不用再縮放、字也不會變小。"
         "圖上面的結果卡片列出這次最重要的幾個數字（Tc、n、μ、ξ…），不用往下找結果文字（圖區太矮時先收起來，數字在下面的文字結果也有）。", _journal),
        ("換算 emu/g、χ", "M–T、M–H 的「換算」選 emu/g、emu/cm³ 或 χ：質量自動從 .dat 檔頭讀（MPMS3 的 SAMPLE_MASS），"
         "沒有就自己填；體積換算填 mm³。結果會寫用了多少質量，不會不知不覺用錯。", _norm),
        ("扣基板背景", "選「扣基板背景」：flake 放在 Si 上時基板的背景常比樣品大。另外量一片只有基板的（同樣的磁場、溫度），"
         "兩個檔一起選（檔名有 bg、substrate、基板 的當背景）：內插到樣品的溫度或磁場再相減，扣完再找 Tc。", _squid_bg),
        ("超導體積分率", "選「超導體積分率（ZFC / FC）」：最低溫的磁矩換成 −4πχ，填樣品大小（長 × 寬 × 高，磁場沿著高）"
         "自動算退磁因子 N（Aharoni），給出 ZFC（屏蔽）和 FC（Meissner）的體積分率。", _shield),
        ("Curie–Weiss 擬合", "選「Curie–Weiss 擬合」：χ = C/(T − θ) + χ0，給出 C、θ（< 0 偏反鐵磁、> 0 偏鐵磁）；"
         "換算成每克並填莫耳質量時算有效磁矩 μ_eff。右圖 1/(χ − χ0) 對 T 應該是直線，彎了就縮小擬合範圍。", _cw),
        ("重現以前的圖", "「↻ 重現…」選以前「匯出結果」資料夾裡的 result.json：自動切到那一頁、選同樣的檔案、"
         "分析和參數，重畫同一張圖。檔案搬過家會在 result.json 旁邊、目前的資料夾找同名的；內容和當時不一樣、"
         "或當時是別的版本會提醒你。", _repro),
        ("色盲友善配色", "好幾條曲線疊在一起時，預設用色盲友善的配色（Okabe–Ito：紅綠色盲也分得出來，印成黑白也比較好認）。"
         "⚙ 設定 → 外觀 →「曲線配色」可以換（也有 Tol bright、舊版的鮮豔配色）。", _palette),
    ]),
    "Raman": ("Raman 光譜", [
        HINT_CARD,
        ("選資料", "兩欄的文字檔（Raman shift、intensity）。", _list_pick),
        ("選分析", "找峰、G / 2D 峰、比較多條光譜。", _features),
        ("處理流程（存檔分享）", "參數上方是這個分析的處理流程：① 去宇宙射線 → ② Si 校正 → ③ 平滑（Savitzky–Golay）→ ④ 背景 → ⑤ 擬合，"
         "每一格寫現在怎麼做，點一下跳到那個設定。「⇩ 存流程…」把分析和全部參數存成 .magicflow.json 給同學；"
         "「⇱ 讀流程…」（或 ★ 範本 → 讀流程檔）讀進來就是同樣的步驟和參數，以前的 result.json 也可以讀。", _raman_prep),
        ("存圖、匯出", "Ctrl+S 存圖、Ctrl+E 匯出數據。有修正原始資料的分析（扣背景、對稱化、退磁修正…）勾「顯示原始（修正前）」"
         "可以打開 / 關掉原始的圖來對比；存圖時選存修正後、原始或對比（檔名自動加 _修正後 / _原始 / _對比，存檔視窗裡可以改）。「存圖」會先開小視窗：右邊是存出來的樣子（幾 × 幾 pixel、期刊尺寸幾 mm），左邊可以只存其中一張、改標題和大小，確認了再存（⚙ 設定可以關掉預覽）。小視窗會記得這一頁上次存的選擇，「↺ 回到預設」清掉；「存到」可以選最近存過的資料夾和檔名，「⇩ 直接存」不開存檔視窗（同名自動加 _2）；「一次存整批」把同一個分析套到同資料夾的其他量測檔，還可以順便做總表（縮圖大圖、網頁簡報）和數值總表（CSV：Tc、峰位…，可以只要幾欄），網頁簡報多一頁趨勢圖（Tc 對日期…）。", _export),
        ("Ctrl + 滾輪放大", "按住 Ctrl（Mac 是 ⌘）在圖上轉滾輪，以滑鼠指的地方放大縮小；縮回原本大小就停。", _zoom),
        ("整批跑、分析範本", "「★ 範本」把分析＋參數存起來，下次一鍵套用。「▥ 整批…」把同一個分析套到資料夾裡每個檔案"
         "（每個檔分開算、在背景跑），結果表接成一張摘要表（每個檔案一列），存成 summary.csv，順便每個檔存一張圖；"
         "讀不了的檔案列在 errors.csv，不會整批停下來。", _export),
        ("復原、進階設定", "改錯參數按 Ctrl+Z（或參數旁的 ↶）退回，Ctrl+Y 重做；連續打字算一次。"
         "圖上的改動（拖過的圖例 / 標註、隱藏的線、改過的標題、Raman 的峰標註）也一起照順序復原。圖上按右鍵有更多：Raman 可以「在這裡加峰標註」、"
         "刪除或改某個峰標註；雙擊圖的標題可以改。"
         "比較少改的參數（單位、平滑、擬合範圍…）收在「▸ 進階設定」裡，改過幾項會寫在標題上。", _features),
        ("處理方法（論文用）", "「☰ 複製方法」複製一段英文方法敘述（Tc 怎麼定義、背景怎麼扣…），可以直接貼進論文；"
         "下面附參數、檔案和軟體版本。「匯出結果」會多一個方法.txt，存的圖檔裡也寫了方法（PNG / PDF / SVG）。", _export),
        ("一句話說結論（簡單模式）", "標題列的「☰ 完整」點一下換成「☆ 簡單」：圖上面會用一句話說結果（例如「看起來像只有一層的石墨烯」），下面一行說這張圖怎麼看；"
         "左邊清單改成「幾度會變成超導？」這種問題，選欄位、重做這些少用的收起來。點那一塊可以看詳細數字；有「⚠ 提醒」時要點開看。"
         "再點一次換回完整。拿給沒有背景的人看、或教新同學時用。", _features),
        ("圖上的字換成英文", "圖的樣式 →「圖上的字」選 English（存圖小視窗也有）：標題、軸、圖例、圖裡的說明都換成英文，介面、文字結果還是中文；"
         "選回「中文」就變回來。自己打的標題、軸標籤和檔名不會被改。換檔案後看得出來是哪一種量測、但現在用的分析不合時，"
         "圖上面會有一列「這個檔：…」，按「改用…」就換；按 ✕ 之後不再提。", _journal),
        ("期刊尺寸、結果卡片", "圖的樣式 →「圖的大小」選「期刊單欄 89 mm」「期刊 1.5 欄」（120 mm）「期刊雙欄 183 mm」：字自動換成 7 pt，"
         "存圖就是那個實際大小（600 dpi 以上、不裁邊），放進論文不用再縮放、字也不會變小。"
         "圖上面的結果卡片列出這次最重要的幾個數字（Tc、n、μ、ξ…），不用往下找結果文字（圖區太矮時先收起來，數字在下面的文字結果也有）。", _journal),
        ("前處理：校正、去宇宙射線", "找峰、G / 2D 峰、背景扣除的參數：勾「自動去除宇宙射線」去掉只有一兩點的尖刺（結果會寫刪了幾個）；"
         "勾「用 Si 520.7 cm⁻¹ 校正位移」用同一條光譜裡基板的 Si 峰把整條平移到 520.7 cm⁻¹（儀器漂移、不同天量的才比得了）。", _raman_prep),
        ("應變 / 摻雜分解", "選「應變 / 摻雜分解（ωG–ω2D）」：好幾條石墨烯光譜的 G、2D 峰位畫在 ωG–ω2D 圖上，"
         "分解成應變 ε (%) 和電洞摻雜 n (10¹² cm⁻²)。預設是 Lee 2012 的係數，原點依雷射波長換算，進階設定可以改。", _strain),
        ("Voigt、層數參考", "峰形可以選 Voigt（pseudo-Voigt），儀器展寬明顯時比 Lorentzian 合；"
         "G / 2D 峰的結果會附層數參考（I2D/IG、2D 寬度）—— 只是參考，還是要對照 OM 和 AFM。", _voigt),
        ("重現以前的圖", "「↻ 重現…」選以前「匯出結果」資料夾裡的 result.json：自動切到那一頁、選同樣的檔案、"
         "分析和參數，重畫同一張圖。檔案搬過家會在 result.json 旁邊、目前的資料夾找同名的；內容和當時不一樣、"
         "或當時是別的版本會提醒你。", _repro),
        ("色盲友善配色", "好幾條曲線疊在一起時，預設用色盲友善的配色（Okabe–Ito：紅綠色盲也分得出來，印成黑白也比較好認）。"
         "⚙ 設定 → 外觀 →「曲線配色」可以換（也有 Tol bright、舊版的鮮豔配色）。", _palette),
        ("材料資料庫、層數", "選「材料峰分析（選材料）」：材料選 MoS₂、WS₂、MoSe₂、WSe₂、MoTe₂、NbSe₂、TaS₂、hBN、石墨烯…"
         "自動擬合那個材料的特徵峰（重疊的一起擬合），依規則給層數參考：MoS₂ 看 A1g − E2g（1L 18–20、2L 21–22.3）、"
         "MoSe₂ / WSe₂ / MoTe₂ 看 B2g 有沒有出現、石墨烯看 2D、hBN 看位移。「▥ 材料資料庫」可以加自己的材料、改峰位。", _matdb),
        ("厚度（強度比）", "主峰 / Si 520.7 的面積比會隨厚度變。「⟷ 厚度校正」用幾片 AFM 量過的 flake 光譜加校正點"
         "（同一台 Raman、同樣的雷射和物鏡算一個「量測設定」），之後的光譜、mapping 就會換算厚度。"
         "厚的 flake 有干涉，比值不一定一路變大，會列出所有可能。視窗上面的圖畫出校正點和內插線："
         "紅色的點和同一組其他點差很多（可能厚度填錯），點圖上的點會選到那一列，可以刪。", _thick_ratio),
        ("Raman mapping", "選 mapping 檔（LabSpec 寬格式、WiRE 長格式的文字檔）和「Raman mapping（分布圖）」："
         "畫峰位、峰寬、強度、兩峰間距 / 比值、層數、石墨烯的應變 / 摻雜、厚度的分布圖，右邊是直方圖和一點的光譜，"
         "在分布圖上點一下換點。逐點找峰在背景做；要更準選「Lorentz 擬合」（慢）。", _ramanmap),
        ("線掃描、深度、時間序列", "一個 .wdf 裡有好幾條光譜（線掃描、深度、變溫、時間序列）時，選「線掃描 / 序列（色圖）」："
         "上面是位置 × 波數的色圖，下面是那個峰的位置、強度或寬度怎麼變。「追蹤的峰」空白時自動選最高的峰；"
         "整條都是空的光譜會留白。「只看哪一段」可以只留一段位置；「下面畫什麼」選應變或摻雜，會每一條都擬合 G 和 2D 再換算"
         "（只適用石墨烯、電洞摻雜，雷射照檔案寫的）。", _ramanmap),
        ("mapping 的區域、層數、底圖", "在分布圖上按住滑鼠拖一圈：那一圈會填進「區域」，統計、直方圖、右下的平均光譜只算裡面"
         "（清空「區域」= 全部）。「只看哪幾類」填「1 層」「單層」…：依材料的層數規則只留那幾類的地方（峰位、應變也一樣）。"
         "「底圖」選 OM 照片：要先在 Flake 定位頁用「⌗ 疊 Raman mapping」放好位置。", _mapoverlay),
        ("偏振", "選「偏振（XX / XY、角度）」：XX / XY 一對（檔名有 XX、XY 或平行、垂直）算每個峰的 I(XY)/I(XX)，"
         "接近 0 的是 A 模；角度掃描（檔名有 30deg、30°、pol30）每個峰的強度對角度擬合，給主軸方向、異向比，畫極座標圖"
         "（黑磷的扶手椅方向）。", _polar),
    ]),
}


def _file_icons(keys):
    """「可以讀的檔案」的小圖：幾個檔案圖示，寫上副檔名（資料夾就畫資料夾）。"""
    exts = [e.lstrip(".").upper() for e in FH.exts_of(keys) if e not in (".jpeg", ".tiff", ".gds2", ".gdsii")][:4]

    def draw(c, w, h, a):
        c.create_polygon(12, 22, 40, 22, 48, 30, w - 12, 30, w - 12, h - 10, 12, h - 10, fill="#fef3c7",
                         outline="#d97706", width=2)                      # 資料夾
        if not exts:
            c.create_text(w / 2, h / 2 + 8, text="樣品 → 01 Transfer、05 Lithography…", fill="#92400e",
                          font=T.font_exact(8, "bold"))
            return
        n = len(exts)
        for i, e in enumerate(exts):
            x = 24 + i * (w - 48) / max(n, 1)
            c.create_rectangle(x, 38, x + 40, h - 18, fill="#ffffff", outline=a, width=2)
            c.create_polygon(x + 28, 38, x + 40, 50, x + 28, 50, fill=a, outline=a)
            c.create_text(x + 20, (38 + h - 18) / 2 + 4, text=e[:5], fill=a, font=T.font_exact(8, "bold"))
    return draw


# 每一頁的「⇱ 可以讀的檔案」（內容在 filehints.py，和按鈕說明、開檔視窗同一份）
FILE_CARDS = {"PPMS": ["PPMS"], "SQUID": ["SQUID"], "Raman": ["Raman"], "AFM": ["afm"],
              "Flake": ["flake_template", "om_photo", "flake_design", "engauge_csv"],
              "Samples": ["samples_root", "samples_sheet"], "Etching": ["afm_profile", "om_slot"]}
for _k, _keys in FILE_CARDS.items():
    if _k in HELP:
        HELP[_k][1].insert(1, ("⇱ 可以讀的檔案", FH.card_text(_keys), _file_icons(_keys)))
for _k in HELP:                                          # 每一頁的最後兩張：分析筆記、AI 連線
    HELP[_k][1].append(NOTES_CARD)
    HELP[_k][1].append(AI_CARD)


# ---------------------------------------------------------------------------
# 哪一張卡片在講這個功能（提示列「❏ 看說明」、功能搜尋的「❏ 看說明」用）
# ---------------------------------------------------------------------------
# 名字對不起來的：步驟 / 功能 → 卡片標題
ALIASES = {
    "Flake": {"電極": "contact 陣列", "對位": "自動對位（各倍率一次）", "自動對位": "自動對位（各倍率一次）", "選資料夾": "匯出", "讀 CSV": "⇱ 可以讀的檔案"},
    "AFM": {"開檔案": "開啟 TIFF", "量厚度": "line profile 與台階", "存起來": "量測紀錄"},
    "Samples": {"選樣品資料夾": "⇱ 可以讀的檔案", "選一顆樣品": "選樣品", "看 / 新增步驟": "時間軸",
                "匯出簡報": "做簡報（網頁簡報）", "做簡報": "做簡報（網頁簡報）"},
    "Etching": {"新增一筆": "新增紀錄", "寫入紀錄": "新增紀錄"},
}
FILE_CARD = "⇱ 可以讀的檔案"
# 太常見、比對時不算的詞（不然「可以」「自動」「樣品」會配到不相干的卡片）
_STOP = {"可以", "自動", "樣品", "這一", "一下", "一個", "這個", "全部", "會自", "的檔", "一張"}


def _plain(s):
    return re.sub(r"[\s\u00a0：:、，,（）()／/·…?？!！。]+", "", str(s).lower())


def _toks(s):
    """比對用的詞：英文、數字（2 個字以上）＋ 中文每兩個字一組。"""
    s = str(s).lower().replace("\u00a0", " ")
    out = set(re.findall(r"[a-z0-9]{2,}", s))
    for run in re.findall(r"[\u4e00-\u9fff]+", s):
        if len(run) == 1:
            out.add(run)
        else:
            out.update(run[i:i + 2] for i in range(len(run) - 1))
    return out - _STOP


def card_index(key, title, extra="", kind=None):
    """這一頁（key）的哪一張卡片在講 title（步驟、按鈕、功能的名字）；extra = 補充說明（比對時比重小）。
    找不到 → None。「找不到功能？」那張不算。"""
    from . import guide
    cards = HELP.get(key, ("", []))[1]
    if not cards:
        return None
    t = guide.norm(title)

    def by_title(name):
        return next((i for i, c in enumerate(cards) if _plain(c[0]) == _plain(name)), None)
    alias = ALIASES.get(key, {}).get(t)
    if alias and by_title(alias) is not None:
        return by_title(alias)
    if kind == "analysis":                          # 分析功能：都在「選分析」「看趨勢」那張
        i = by_title("選分析")
        i = i if i is not None else by_title("看趨勢")
        if i is not None:
            return i
    pt, q, qx = _plain(t), _toks(t), _toks(extra)
    best, score = None, 0.0
    for i, (ct, body, _) in enumerate(cards):
        if ct == HINT_CARD[0]:
            continue
        pc = _plain(ct)
        sc = 0.0
        if pc and (pt == pc or (min(len(pt), len(pc)) >= 3 and (pt in pc or pc in pt))):
            sc += 100 + (50 if pt == pc else 0) - len(pc) * 0.1
        tt, bt = _toks(ct), _toks(body)
        sc += 3 * len(q & tt) + len(q & bt) + 0.5 * len(qx & tt) + 0.25 * len(qx & bt)
        if sc > score:
            best, score = i, sc
    return best if score >= 3 else None


def card_for_entry(app, entry):
    """功能搜尋的一筆結果 → (頁面, 第幾張)；沒有講它的卡片 → None。"""
    from .guide import DIALOG_OPEN, MEAS
    title, where, desc, scope, (kind, arg) = entry
    if kind == "help":
        i = card_index(arg, title, desc)
        return (arg, i)
    page = DIALOG_OPEN[scope][0] if scope in DIALOG_OPEN else scope
    if page == "_meas":
        cur = getattr(getattr(app, "current", None), "key", None)
        page = cur if cur in MEAS else "PPMS"
    if page not in HELP:
        return None
    if "可以讀" in str(desc) and str(title).startswith(("開 ", "選 ")):     # 「開 PPMS 量測檔（.dat）」這種：可以讀的檔案那張
        cards = HELP[page][1]
        i = next((k for k, c in enumerate(cards) if c[0] == FILE_CARD), None)
        if i is not None:
            return (page, i)
    i = card_index(page, title, str(desc).split("　")[0], kind=kind)
    if i is None and kind == "button" and arg != title:
        i = card_index(page, arg, str(desc).split("　")[0])
    return None if i is None else (page, i)


TOC_FLIPS = 4          # 視窗大小沒變，目錄的捲軸來回出現 / 消失這麼多次就固定顯示（不然畫面停不下來）


class HelpCard(tk.Toplevel):
    """說明卡片：上面一排目錄（點了跳到那一張）、搜尋框（只留下有提到的卡片），下面一張一張的卡片。"""

    def __init__(self, app, key, focus=None):
        super().__init__(app.root)
        self.app = app
        self.key = key
        title, cards = HELP.get(key, HELP["PPMS"])
        self.title(f"說明 — {title}")
        self.configure(bg=T.BG)
        self.transient(app.root)
        fit_window(self, T.px(900), T.px(640), T.px_min(560), T.px_min(420))
        a = T.accent(key)
        self.acc = a["main"]
        head = tk.Frame(self, bg=a["main"], padx=16, pady=10)
        head.pack(fill="x")
        tk.Label(head, text=f"？ {title}", bg=a["main"], fg=a.get("on", "white"), font=T.font(14, "bold")).pack(side="left")
        ttk.Button(head, text="關閉", style="Header.TButton", command=self.destroy).pack(side="right")
        self.more = tk.Label(head, text="", bg=a["main"], fg=a.get("on", "white"), font=T.font(9))
        self.more.pack(side="right", padx=(0, 12))        # 「還有 N 張 ↓」：下面還有卡片時提醒可以捲（滾輪、PageDown）
        self.more._no_wrap = True
        # ---- 搜尋 ＋ 目錄
        bar = tk.Frame(self, bg=T.BG)
        bar.pack(fill="x", padx=16, pady=(8, 0))
        sr = tk.Frame(bar, bg=T.BG)
        sr.pack(fill="x")
        tk.Label(sr, text="⌕", bg=T.BG, fg=T.MUTED, font=T.font(12)).pack(side="left", padx=(0, 4))
        self.search_var = tk.StringVar()
        self.search = ttk.Entry(sr, textvariable=self.search_var, width=24)
        self.search.pack(side="left")
        self.count = tk.Label(sr, text="", bg=T.BG, fg=T.MUTED, font=T.font(9), anchor="w")
        self.count.pack(side="left", padx=(8, 0), fill="x", expand=True)
        self.count._no_wrap = True
        try:
            from .tips import Tooltip
            Tooltip(self.search, "打幾個字（例如 CSV、對位、照片）：只留下有提到的卡片；Esc 清掉；Ctrl+F 回到這裡")
        except Exception:
            pass
        # v0.44：卡片很多（Flake 40 幾張）、視窗小的時候目錄會佔掉整個視窗、最後幾個被切一半 →
        # 目錄放在可以捲的區塊，最多佔視窗高度的 3 成
        self.toc_sf = ScrollFrame(bar, bg=T.BG, auto_hide=False)   # 自己管捲軸（_fit_toc）
        self.toc_sf.pack(fill="x", pady=(6, 0))
        self.toc_sf.canvas.configure(height=T.px(60))
        self.toc = WrapRow(self.toc_sf.body, bg=T.BG, padx=3, pady=2)
        self.toc.pack(fill="x")
        self.toc_btns = []
        for i, (t, _, _) in enumerate(cards):
            b = ttk.Button(self.toc, text=f"{i + 1}. {t}", style="Neutral.Small.TButton",
                           command=lambda i=i: self.jump(i))
            b._tip_text = f"跳到第 {i + 1} 張：{t}"
            self.toc.add(b)
            self.toc_btns.append(b)
        self.toc.bind("<Configure>", lambda e: self._fit_toc(), add="+")
        self.bind("<Configure>", lambda e: self._fit_toc() if e.widget is self else None, add="+")
        # ---- 卡片
        sf = ScrollFrame(self, bg=T.BG, auto_hide=False)   # 捲軸旁邊有「還有 N 張」提示，固定顯示
        sf.pack(fill="both", expand=True, padx=10, pady=10)
        self.sf = sf
        self.cards = []
        self.texts = []
        self.tour_btns = []
        from .card_tours import steps_for
        for i, (t, text, draw) in enumerate(cards, 1):
            card = tk.Frame(sf.body, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER, padx=10, pady=8)
            top = tk.Frame(card, bg=T.CARD)
            top.pack(fill="x")
            tk.Label(top, text=str(i), bg=a["main"], fg="white", font=T.font(10, "bold"), width=2).pack(side="left")
            tk.Label(top, text=t, bg=T.CARD, fg=T.TEXT, font=T.font(11, "bold")).pack(side="left", padx=8)
            cw, ch = T.px(220), T.px(110)
            c = tk.Canvas(card, width=cw, height=ch, bg="#ffffff", highlightthickness=0)
            c.pack(pady=(6, 4))
            try:
                draw(c, cw, ch, a["main"])
            except Exception:
                pass
            # 中文夾英文：一般空白換成不換行空白，換行照字數排（不然會在「0.5」這種空白後面提早斷行，一行長一行短）
            lab = tk.Label(card, text=text.replace(" ", "\u00a0"), bg=T.CARD, fg=T.TEXT, font=T.font(9),
                           justify="left", anchor="w", wraplength=T.px(260))
            lab._no_wrap = True                           # 換行寬度由 _layout 依欄寬設定
            lab.pack(fill="x")
            steps = steps_for(key, t)
            if steps:                                     # 這張卡片講的功能：一步一步帶你按一次
                tb = ttk.Button(card, text=f"▶ 帶我走一次（{len(steps)} 步）", style="Neutral.Small.TButton",
                                command=lambda t=t: self.app.start_card_tour(self.key, t))
                tb._tip_text = "一步一步亮起這個功能要按、要看的地方（說明視窗會先關掉，不擋畫面）"
                tb.pack(anchor="w", pady=(6, 0))
                self.tour_btns.append(tb)
            self.cards.append((card, lab))
            self.texts.append(f"{t} {text}".lower())
        self.empty = tk.Label(sf.body, text="", bg=T.BG, fg=T.MUTED, font=T.font(10), justify="left")
        self.visible = list(range(len(self.cards)))
        self._shown = None
        self._cols = 0
        self._cw = 0
        self._flash_job = None
        self.search_var.trace_add("write", lambda *x: self._filter())
        # add="+"：不能蓋掉 ScrollFrame 自己的（更新可以捲的範圍）。以前蓋掉了 → 說明卡片捲不動、看不到下面的卡片
        sf.body.bind("<Configure>", self._layout, add="+")
        sf.canvas.bind("<Configure>", lambda e: self.after_idle(self._update_more), add="+")
        sf.sb.bind("<Configure>", lambda e: self.after_idle(self._update_more), add="+")
        # 鍵盤也可以捲：↑ ↓ 一點、PageUp / PageDown 一頁、Home / End 到最上 / 最下；Esc 清掉搜尋 / 關掉；Ctrl+F 搜尋
        for seq, (n, what) in {"<Up>": (-2, "units"), "<Down>": (2, "units"), "<Prior>": (-1, "pages"),
                               "<Next>": (1, "pages")}.items():
            self.bind(seq, lambda e, n=n, what=what: self._key_scroll(n, what))
        self.bind("<Home>", lambda e: self._key_end(0))
        self.bind("<End>", lambda e: self._key_end(1))
        self.bind("<Escape>", lambda e: self._escape())
        for seq in ("<Control-f>", "<Control-F>", "<Command-f>"):
            try:
                self.bind(seq, lambda e: (self.search.focus_set(), self.search.select_range(0, "end"), "break")[-1])
            except tk.TclError:
                pass
        self._yscroll = self.sf.sb.set
        self.sf.canvas.configure(yscrollcommand=self._on_yscroll)
        self.after(50, self._layout)
        self.after(80, lambda: self.winfo_exists() and self.focus_set())
        self._update_count()
        if focus is not None:
            self.after(160, lambda: self.winfo_exists() and self.jump(focus))

    # ---------------------------------------------------------------- 捲動
    def _on_yscroll(self, a, b):
        self._yscroll(a, b)
        self._update_more()

    def _typing(self):
        try:
            return self.focus_get() is self.search
        except (tk.TclError, KeyError):
            return False

    def _key_scroll(self, n, what):
        top, bottom = self.sf.canvas.yview()
        if not (top <= 0 and bottom >= 1):
            self.sf.canvas.yview_scroll(n, what)
        return "break"

    def _key_end(self, where):
        if self._typing():                          # 在搜尋框裡：Home / End 是移動游標
            return None
        self.sf.canvas.yview_moveto(where)
        self._update_more()
        return "break"

    def _escape(self):
        if self.search_var.get():
            self.search_var.set("")
            return "break"
        self.destroy()
        return "break"

    def _update_more(self):
        """標題列右邊：下面還有幾張卡片沒看到（「還有 3 張 ↓」）；都看到了就不顯示。
        用捲動的位置算（卡片在畫面外時 Tk 不一定算它「顯示中」）。"""
        try:
            top, bottom = (float(v) for v in self.sf.canvas.yview())
            if bottom >= 0.999:
                below = 0
            else:
                vis = bottom * max(self.sf.body.winfo_height(), 1)
                below = sum(1 for i in self.visible
                            if self.cards[i][0].winfo_y() + self.cards[i][0].winfo_height() > vis + 4)
        except (tk.TclError, ValueError):
            return
        txt = f"還有 {below} 張 ↓" if below else ""
        if str(self.more.cget("text")) != txt:
            self.more.configure(text=txt)

    # ---------------------------------------------------------------- 目錄、搜尋
    def jump(self, i):
        """捲到第 i 張（從 0 算），閃一下框。被搜尋藏起來了 → 先清掉搜尋。"""
        if i is None or not (0 <= i < len(self.cards)):
            return False
        if i not in self.visible:
            self.search_var.set("")
        self._layout(force=True)
        self.update_idletasks()
        card = self.cards[i][0]
        bh = max(self.sf.body.winfo_height(), 1)
        self.sf.canvas.yview_moveto(max(0.0, (card.winfo_y() - 6) / bh))
        self._update_more()
        self._flash(card)
        return True

    def _flash(self, card):
        try:
            for c, _ in self.cards:
                c.configure(highlightbackground=T.BORDER, highlightthickness=1)
            card.configure(highlightbackground=self.acc, highlightthickness=3)
            if self._flash_job is not None:
                self.after_cancel(self._flash_job)
            self._flash_job = self.after(1600, lambda: self.winfo_exists() and (
                card.configure(highlightbackground=T.BORDER, highlightthickness=1)))
        except tk.TclError:
            pass

    _toc_flips = 0

    def _fit_toc(self):
        """目錄區塊的高度 = 目錄需要的高度，但最多視窗高度的 3 成（再多就捲）；不用捲時不顯示捲軸。"""
        try:
            need = self.toc.winfo_reqheight()
            cap = max(T.px(48), int(self.winfo_height() * 0.3))
            h = max(1, min(need, cap))
            cv = self.toc_sf.canvas
            if int(tknum(cv.cget("height"))) != h:
                cv.configure(height=h)
            sb = self.toc_sf.sb
            # v0.83：捲軸出現 → 目錄變窄 → 按鈕換行變了 → 需要的高度又變 → 捲軸消失 → …（v0.82.0 收更新在 900×640 卡在這裡，
            # 8 秒內來回 47 次）。視窗大小沒變卻來回切了 TOC_FLIPS 次：捲軸就固定留著，等視窗真的改大小再重新判斷。
            size = (self.winfo_width(), self.winfo_height())
            if size != getattr(self, "_toc_size", None):
                self._toc_size, self._toc_flips = size, 0
            want = need > cap
            if self._toc_flips >= TOC_FLIPS:
                want = True
            if want and not sb.winfo_manager():
                self._toc_flips += 1
                sb.pack(side="right", fill="y", before=cv)
            elif not want and sb.winfo_manager():
                self._toc_flips += 1
                sb.pack_forget()
                cv.yview_moveto(0)
        except tk.TclError:
            pass

    def _filter(self):
        q = [w for w in self.search_var.get().lower().split() if w]
        self.visible = [i for i, t in enumerate(self.texts) if all(w in t for w in q)]
        for i, b in enumerate(self.toc_btns):
            self.toc.set_visible(b, i in self.visible)
        self._update_count()
        self._layout(force=True)
        self.sf.canvas.yview_moveto(0)
        self.after_idle(self._update_more)

    def _update_count(self):
        n, tot = len(self.visible), len(self.cards)
        q = self.search_var.get().strip()
        txt = (f"{n} / {tot} 張有提到「{q}」" if q and n else f"沒有卡片提到「{q}」" if q else
               f"共 {tot} 張：點上面的標題直接跳過去，或打字搜尋")
        if str(self.count.cget("text")) != txt:
            self.count.configure(text=txt)

    def _layout(self, e=None, force=False):
        w = max(self.sf.canvas.winfo_width(), 200)
        cols = max(1, min(3, int(w // T.px(300))))
        cw = int(w / cols) - 16
        shown = tuple(self.visible)
        if cols == self._cols and shown == self._shown and not force:
            if abs(cw - self._cw) > 8:                   # 欄數沒變、寬度變了：只改換行寬度
                self._cw = cw
                for _, lab in self.cards:
                    lab.configure(wraplength=max(120, cw - 24))
            return
        self._cols, self._cw, self._shown = cols, cw, shown
        for i, (card, lab) in enumerate(self.cards):
            if i in self.visible:
                k = self.visible.index(i)
                card.grid(row=k // cols, column=k % cols, padx=6, pady=6, sticky="nsew")
            else:
                card.grid_remove()
            lab.configure(wraplength=max(120, cw - 24))
        if not self.visible:
            self.empty.configure(text=f"沒有卡片提到「{self.search_var.get().strip()}」。\n"
                                      "試試別的字（例如 DXF、照片、匯出），或按 Esc 清掉搜尋看全部。",
                                 wraplength=max(200, w - 40))
            self.empty.grid(row=0, column=0, columnspan=3, padx=12, pady=20, sticky="w")
        else:
            self.empty.grid_remove()
        for c in range(3):
            self.sf.body.columnconfigure(c, weight=1 if c < cols else 0, uniform="h" if c < cols else "")
        self.after(120, lambda: self.winfo_exists() and self._update_more())   # 排好之後再算一次「還有幾張」


def help_button(parent, app, key, bg=None):
    """「?」按鈕。"""
    b = ttk.Button(parent, text="?", width=3, style=f"{key}.Small.TButton", command=lambda: open_help(app, key))
    return b


def open_help(app, key, card=None):
    """打開這一頁的說明卡片；card = 第幾張（從 0 算）或卡片標題：直接翻到那一張。"""
    if isinstance(card, str):
        cards = HELP.get(key, ("", []))[1]
        card = next((i for i, c in enumerate(cards) if _plain(c[0]) == _plain(card)), None)
    win = getattr(app, "_help_win", None)
    try:
        if win is not None and win.winfo_exists():
            win.destroy()
    except tk.TclError:
        pass
    app._help_win = HelpCard(app, key, focus=card)
    return app._help_win
