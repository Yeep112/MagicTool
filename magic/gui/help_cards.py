"""每一頁右上角的「?」：用圖說明這一頁怎麼用（一步一張小圖 + 一兩句話）。圖是用 Tk 畫的，不用額外的圖檔。"""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk

from . import filehints as FH
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_window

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
    c.create_text(18, h - 18, text="左下角", anchor="w", font=T.font(7), fill="#dc2626")
    c.create_line(14, h - 10, w / 2, h / 2, arrow="last", fill=a, width=1.5, dash=(4, 2))
    c.create_text(w / 2 + 26, h / 2 - 26, text="樣品", anchor="w", font=T.font(7, "bold"), fill=a)


def _photo3(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill=SIO2, outline="")
    c.create_polygon(w * .42, h * .35, w * .62, h * .3, w * .66, h * .62, w * .45, h * .66, fill=FLAKE, outline="")
    for k, (x, y) in enumerate(((w * .2, h * .25), (w * .8, h * .25), (w * .2, h * .78)), 1):
        c.create_rectangle(x - 6, y - 6, x + 6, y + 6, fill=GOLD, outline="")
        c.create_line(x - 10, y, x + 10, y, fill="#dc2626", width=2)
        c.create_line(x, y - 10, x, y + 10, fill="#dc2626", width=2)
        c.create_text(x + 9, y - 9, text=str(k), fill="#dc2626", font=T.font(8, "bold"))
    c.create_text(w * .8, h * .78, text="x, y（µm）", fill="#111827", font=T.font(7))


def _loupe(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill=SIO2, outline="")
    c.create_rectangle(w * .25, h * .35, w * .35, h * .5, fill=GOLD, outline="")
    c.create_oval(w * .45, h * .12, w * .9, h * .88, fill="#111827", outline="#111827")
    c.create_rectangle(w * .5, h * .25, w * .72, h * .7, fill=GOLD, outline="")
    c.create_line(w * .45, h * .5, w * .9, h * .5, fill="#ef4444")
    c.create_line(w * .675, h * .12, w * .675, h * .88, fill="#ef4444")
    c.create_line(w * .3, h * .43, w * .45, h * .5, fill="#ffffff", dash=(2, 2))
    c.create_text(w * .675, h * .82, text="×8", fill="#ffffff", font=T.font(8, "bold"))


def _trace(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill=SIO2, outline="")
    pts = [w * .25, h * .3, w * .55, h * .2, w * .7, h * .55, w * .45, h * .75, w * .22, h * .6]
    c.create_polygon(pts, fill=FLAKE, outline="#064e3b", width=2)
    for i in range(0, len(pts), 2):
        c.create_rectangle(pts[i] - 3, pts[i + 1] - 3, pts[i] + 3, pts[i + 1] + 3, fill="white", outline="#064e3b")
    c.create_polygon(w * .8, h * .22, w * .9, h * .3, w * .86, h * .4, fill="#f87171", outline="#b91c1c")
    c.create_text(w * .78, h * .62, text="🪄", font=T.font(14))
    c.create_text(w * .8, h * .82, text="外面的 flake", fill="#b91c1c", font=T.font(7))


def _contacts(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill="#f8fafc", outline="")
    c.create_polygon(w * .3, h * .45, w * .7, h * .4, w * .72, h * .6, w * .32, h * .62, fill=FLAKE, outline="")
    for i in range(4):
        x = w * .38 + i * w * .09
        c.create_rectangle(x - 3, h * .22 + i * 3, x + 3, h * .5, fill=METAL, outline="#1e3a8a")
    c.create_text(w * .5, h * .14, text="等寬・等距", fill=a, font=T.font(8, "bold"))
    c.create_oval(w * .82, h * .66, w * .9, h * .78, outline="#111827", width=2)
    c.create_text(w * .86, h * .86, text="旋轉", font=T.font(7))


def _route(c, w, h, a):
    c.create_rectangle(10, 8, w - 10, h - 8, fill="#f8fafc", outline="")
    c.create_polygon(w * .78, h * .1, w * .95, h * .1, w * .95, h * .32, w * .82, h * .32, fill="#f3c6d6", outline="")
    c.create_polygon(w * .4, h * .7, w * .5, h * .66, w * .52, h * .78, w * .42, h * .8, fill=FLAKE, outline="")
    c.create_line(w * .47, h * .7, w * .47, h * .5, w * .62, h * .3, w * .8, h * .22, fill=METAL, width=5,
                  joinstyle="round")
    c.create_polygon(w * .3, h * .3, w * .44, h * .26, w * .46, h * .44, w * .32, h * .44, fill="#f87171", outline="")
    c.create_polygon(w * .27, h * .2, w * .49, h * .17, w * .52, h * .52, w * .27, h * .55, fill="", outline="#dc2626",
                     dash=(3, 2))
    c.create_text(w * .3, h * .62, text="避開", fill="#dc2626", font=T.font(7, "bold"))
    c.create_text(w * .86, h * .45, text="U 形", fill="#111827", font=T.font(7))


def _files(c, w, h, a):
    for i, (t, col) in enumerate((("DXF", "#2563eb"), ("GDS", "#7c3aed"), ("CSV", "#16a34a"))):
        x = 20 + i * (w - 40) / 3
        c.create_rectangle(x, 18, x + 38, 66, fill="#ffffff", outline=col, width=2)
        c.create_text(x + 19, 42, text=t, fill=col, font=T.font(9, "bold"))
    c.create_text(w / 2, h - 16, text="→ KLayout ／ 樣品頁", fill="#111827", font=T.font(8, "bold"))


def _afm_open(c, w, h, a):
    for i in range(3):
        c.create_rectangle(16 + i * 8, 14 + i * 6, 70 + i * 8, 60 + i * 6, fill="#fff7ed", outline="#c2410c")
    c.create_text(60, 50, text="TIFF", fill="#c2410c", font=T.font(9, "bold"))
    c.create_text(w * .72, h * .35, text="202_261014", fill="#111827", font=T.font(8, "bold"))
    c.create_text(w * .72, h * .55, text="樣品  日期", fill=a, font=T.font(8))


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
    c.create_text(w * .5, h * .88, text="平面 → 逐行 → 歸零", fill="#111827", font=T.font(8, "bold"))


def _afm_profile(c, w, h, a):
    c.create_rectangle(12, 10, w * .48, h - 10, fill="#78350f", outline="")
    c.create_rectangle(w * .2, h * .3, w * .4, h * .7, fill="#fbbf24", outline="")
    c.create_line(16, h * .5, w * .45, h * .5, fill="#22d3ee", width=3)
    pts = [w * .55, h * .7, w * .66, h * .7, w * .68, h * .35, w * .82, h * .35, w * .84, h * .7, w - 12, h * .7]
    c.create_line(pts, fill=a, width=2)
    c.create_line(w * .75, h * .7, w * .75, h * .35, arrow="both", fill="#dc2626")
    c.create_text(w * .75, h * .22, text="台階", fill="#dc2626", font=T.font(8, "bold"))


def _afm_hist(c, w, h, a):
    import math
    for i in range(30):
        x = 14 + i * (w - 28) / 30
        v = 50 * math.exp(-((i - 8) / 3) ** 2) + 30 * math.exp(-((i - 21) / 2.5) ** 2)
        c.create_rectangle(x, h - 14 - v, x + (w - 28) / 30 - 1, h - 14, fill=a, outline="")
    c.create_line(14 + 8 * (w - 28) / 30, 14, 14 + 21 * (w - 28) / 30, 14, arrow="both", fill="#dc2626")
    c.create_text(w / 2, 24, text="厚度", fill="#dc2626", font=T.font(8, "bold"))


def _afm_write(c, w, h, a):
    c.create_rectangle(14, 14, w * .45, h - 14, fill="#fdf2f8", outline="#db2777")
    c.create_text(w * .3, h * .35, text="樣品 202", fill="#db2777", font=T.font(8, "bold"))
    c.create_text(w * .3, h * .6, text="hBN 23 nm", fill="#111827", font=T.font(8))
    c.create_line(w * .5, h / 2, w * .62, h / 2, arrow="last", fill="#111827", width=2)
    c.create_rectangle(w * .65, 14, w - 14, h - 14, fill="#fff7ed", outline="#ea580c")
    c.create_text(w * .8, h / 2, text="Etching", fill="#ea580c", font=T.font(8, "bold"))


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
        c.create_text(22, y + 9, text=t, anchor="w", font=T.font(8, "bold"), fill="#111827")


def _export(c, w, h, a):
    c.create_rectangle(20, 14, w * .45, h - 14, fill="#ffffff", outline="#9ca3af")
    c.create_line(28, h - 24, w * .25, h * .4, w * .42, h * .3, fill=a, width=2)
    c.create_text(w * .72, h * .35, text="Ctrl+S 存圖", font=T.font(8, "bold"), fill="#111827")
    c.create_text(w * .72, h * .6, text="Ctrl+E 匯出", font=T.font(8, "bold"), fill="#111827")


def _timeline(c, w, h, a):
    for i in range(5):
        x = 20 + i * (w - 40) / 4
        c.create_oval(x - 7, h / 2 - 7, x + 7, h / 2 + 7, fill=a if i < 3 else "#e5e7eb", outline="")
        if i:
            c.create_line(x - (w - 40) / 4 + 8, h / 2, x - 8, h / 2, fill="#9ca3af", width=2)
    c.create_text(w / 2, h * .2, text="轉移 → AFM → contact …", font=T.font(8), fill="#111827")


def _etch(c, w, h, a):
    c.create_rectangle(14, h * .6, w - 14, h - 12, fill="#c7d2fe", outline="")
    c.create_rectangle(w * .3, h * .38, w * .7, h * .6, fill="#fbbf24", outline="")
    c.create_line(w * .5, 10, w * .5, h * .34, arrow="last", fill="#dc2626", width=2)
    c.create_text(w * .7, 18, text="nm / s", fill="#dc2626", font=T.font(8, "bold"))


def _zoom(c, w, h, a):
    """Ctrl + 滾輪：以滑鼠指的地方放大。"""
    c.create_rectangle(10, 8, w * .44, h - 8, fill=SIO2, outline="")
    c.create_polygon(w * .16, h * .4, w * .3, h * .3, w * .34, h * .62, w * .2, h * .7, fill=FLAKE, outline="")
    c.create_rectangle(w * .22, h * .38, w * .3, h * .54, outline="#dc2626", width=1.5)
    c.create_line(w * .3, h * .46, w * .55, h * .46, arrow="last", fill="#dc2626", width=1.5)
    c.create_rectangle(w * .56, 8, w - 10, h - 8, fill=SIO2, outline="")
    c.create_polygon(w * .56, h * .22, w * .86, 8, w - 10, h - 8, w * .62, h - 8, fill=FLAKE, outline="")
    c.create_text(w * .78, h * .5, text="Ctrl + 滾輪", font=T.font(8, "bold"), fill="#ffffff")


def _bigphoto(c, w, h, a):
    """匯出：某一步只放一張大照片。"""
    c.create_rectangle(10, 8, w - 10, h - 8, fill="#ffffff", outline="#9ca3af")
    c.create_rectangle(16, 22, w * .68, h - 14, fill=SIO2, outline="")
    c.create_polygon(w * .3, h * .4, w * .5, h * .34, w * .54, h * .7, w * .34, h * .74, fill=FLAKE, outline="")
    c.create_rectangle(w * .72, 22, w - 16, h - 14, fill="#f8fafc", outline="#e5e7eb")
    for i in range(3):
        c.create_line(w * .75, 34 + i * 14, w - 22, 34 + i * 14, fill="#9ca3af", width=2)
    c.create_text(18, 15, text="步驟 03　轉移", anchor="w", font=T.font(7, "bold"), fill="#111827")
    c.create_text(w * .62, h - 22, text="🖼", font=T.font(11))


def _hints(c, w, h, a):
    """找不到功能：滑鼠停在按鈕上、提示列、F1 搜尋。"""
    c.create_rectangle(10, 8, w - 10, 26, fill="#f3f4f6", outline="#e5e7eb")
    c.create_rectangle(14, 11, 66, 23, fill=a, outline="")
    c.create_text(40, 17, text="第 2 / 3 步", font=T.font(6, "bold"), fill="#ffffff")
    c.create_text(72, 17, text="下一步：…", anchor="w", font=T.font(7), fill="#111827")
    c.create_text(w - 16, 17, text="🔎 F1", anchor="e", font=T.font(7), fill="#111827")
    c.create_rectangle(24, h * .5, 92, h * .5 + 22, fill=a, outline="")
    c.create_text(58, h * .5 + 11, text="▶ 繪圖", font=T.font(8, "bold"), fill="#ffffff")
    c.create_rectangle(70, h * .5 + 28, w - 14, h * .5 + 50, fill="#111827", outline="")
    c.create_text(76, h * .5 + 39, text="用勾選的檔案畫圖…", anchor="w", font=T.font(7), fill="#ffffff")


def _ai(c, w, h, a):
    """AI 連線：Magic Tool 的視窗 ⇄ AI 程式；狀態列有「■ 停止 AI」。"""
    c.create_rectangle(10, 10, w * .56, h - 12, fill="#ffffff", outline="#9ca3af", width=2)
    c.create_rectangle(10, 10, w * .56, 24, fill=a, outline="")
    c.create_text(16, 17, text="Magic Tool", anchor="w", font=T.font(7, "bold"), fill="#ffffff")
    c.create_line(20, h * .62, w * .25, h * .42, w * .5, h * .5, fill=a, width=2)
    c.create_rectangle(14, h - 30, w * .56 - 4, h - 16, fill="#f3f4f6", outline="")
    c.create_text(w * .56 - 8, h - 23, text="🤖 只能看  ■ 停止 AI", anchor="e", font=T.font(6), fill="#111827")
    c.create_text(w * .66, h * .45, text="⇄", font=T.font(14, "bold"), fill=a)
    c.create_oval(w * .76, h * .22, w - 14, h * .72, fill="#fef3c7", outline="#d97706", width=2)
    c.create_text((w * .76 + w - 14) / 2, h * .47, text="🤖", font=T.font(16))
    c.create_text((w * .76 + w - 14) / 2, h * .84, text="Claude", font=T.font(7, "bold"), fill="#92400e")


AI_CARD = ("🤖 AI 連線", "⚙ 設定 → AI 連線：讓 Claude 等支援 MCP 的 AI 程式（Claude Desktop、Claude Code…）看畫面、參數和結果，"
           "回答問題、給建議。預設關閉，第一次會先問你、說明會分享什麼。擁有者的電腦（開發資料夾）可以讓 AI 修改（改參數、繪圖、"
           "匯出、寫分析筆記；可以選「每次先問我」，Ctrl+Z 可以退回），也能讀雲端測試、審查建議和診斷紀錄；其他人的電腦只能看、不能改。狀態列「■ 停止 AI」隨時關掉，"
           "AI 做的每件事都記在「📜 AI 操作紀錄」。", _ai)


def _notes(c, w, h, a):
    """分析筆記：資料夾裡的「Magic Tool 筆記.md」，自己寫的和 AI 寫的分開標。"""
    c.create_rectangle(w * .08, 10, w * .92, h - 10, fill="#ffffff", outline="#9ca3af", width=2)
    c.create_text(w * .12, 22, text="📝 Magic Tool 筆記.md", anchor="w", font=T.font(7, "bold"), fill="#111827")
    rows = ((" 我 ", a, "#ffffff", "Tc 用 10–90%，溫度範圍 2, 12"), (" 🤖 AI ", "#6d28d9", "#f3e8ff", "建議改成 2, 11（資料點太少）"))
    for i, (who, fg, bg, txt) in enumerate(rows):
        y = h * (.42 + .3 * i)
        c.create_rectangle(w * .12, y - 9, w * .12 + 44, y + 9, fill=bg, outline=fg)
        c.create_text(w * .12 + 22, y, text=who.strip(), font=T.font(6, "bold"), fill=fg)
        c.create_text(w * .12 + 52, y, text=txt, anchor="w", font=T.font(6), fill="#374151")


NOTES_CARD = ("📝 分析筆記", "上面的「📝 筆記」：每個資料夾一份筆記（資料夾裡的「Magic Tool 筆記.md」，跟著資料走；資料夾不能寫入時存在使用者資料夾）。"
              "寫下這次分析的想法、參數為什麼這樣設、下一步要量什麼，會一起記下時間、分析、檔案和參數，也可以附上目前的圖。"
              "AI 的建議貼進來時勾「這段是 AI 的建議」，會標成「🤖 AI」；擁有者的電腦可以讓 AI 自己寫進來（一樣標成 AI）。"
              "刪錯了按「↶ 放回刪掉的」或 Ctrl+Z；寫到一半閃退，下次開啟會問要不要復原。", _notes)


HINT_CARD = ("找不到功能？", "滑鼠停在按鈕上 0.5 秒會說明它做什麼；上方提示列寫下一步要做什麼（「指給我看」會閃一下，"
             "「📖 看說明」直接翻到那一張說明）；F1 或 Ctrl+K（🔎 我想要…）打幾個字找功能；「▶ 帶我走一次」用範例一步一步帶你。"
             "這個視窗上面的目錄點了直接跳到那一張，也可以打字搜尋（Ctrl+F）；每一張下面的「▶ 帶我走一次」一步一步帶你按。", _hints)


HELP = {
    "Flake": ("Flake 定位與電極設計", [
        HINT_CARD,
        ("版圖：放好範本", "貼上顯微鏡平台的座標表（晶片左下角、樣品），或直接輸入樣品在晶片上的位置。選 208a 之類的設計檔當 marker 範本，"
         "範本中心（預設是 500 µm 視野框中心）會放到樣品的位置；晶片外框（破片尺寸）可以改。", _chip),
        ("對位：點三個點", "開 OM 照片，在照片上點三個 marker（你自己決定哪三個），輸入它們在設計圖上的座標（到 1 nm）。"
         "可以多點第四個當檢查點，也可以量比例尺。", _photo3),
        ("放大鏡", "點對位點時左上角會出現放大 8 倍的照片和十字線，點得更準。「吸附 marker」預設關閉。", _loupe),
        ("Ctrl + 滾輪放大", "OM 照片和畫布都可以按住 Ctrl（Mac 是 ⌘）轉滾輪，以滑鼠指的地方放大縮小。", _zoom),
        ("描 flake", "用 ✏ 一點一點描，或 🪄 魔術棒點一下自動長出同顏色的區域。目標 flake、上下層（hBN…）、外面的 flake（繞線要避開）分開標。"
         "新材料會自動用下一個空的圖層編號、以材料命名。", _trace),
        ("contact 陣列", "等寬、等距的 contact：數量、寬度、間距、長度、角度（逆時針，和 KLayout 一樣）、中心 x / y 都可以打數字。"
         "拖曳移動、圓點旋轉、拉每條的外端改長度；「裁到 flake 邊緣」一次對齊。也有 Hall bar / 四點 / 兩點樣板，可以存自己的樣板。", _contacts),
        ("建議路線", "按「建議路線」：引線往外漸寬（flake 上 1–3 µm、60 µm 外約 7 µm），避開外面的 flake、轉彎不超過 22.5°、"
         "彼此保持間距，最後用 U 形包住外圍引線的尖端。套用前會顯示外面 flake 的位置和安全距離，讓你看清楚怎麼避開的。", _route),
        ("對位導覽", "第一次對位按「🎯 一步一步帶我對位」：開照片 → 點 marker → 填座標 → 點 2、點 3 → 計算對位 → 檢查誤差，"
         "每一步閃一下要按的地方。", _hints),
        ("自動暫存", "設計沒存檔時每 15 秒自動暫存一份：閃退、停電、直接關掉視窗，下次開啟會問要不要復原。"
         "確定沒問題後記得按「💾 存檔」。", _files),
        ("匯出", "整張設計圖存成 DXF（R12，和 208a 一樣的圖層名稱）和 GDS（1 nm），flake 輪廓存成 CSV 給樣品頁的俯視圖用；"
         "可以直接在 KLayout 開啟。", _files),
    ]),
    "AFM": ("AFM 影像分析", [
        HINT_CARD,
        ("開啟 TIFF", "直接讀 Park Systems 的 TIFF（也可以讀 Gwyddion 的 .gwy）。檔名 202_261014_… 會自動認出樣品 202、日期 2026-10-14。", _afm_open),
        ("校正", "平面校正 → 逐行校正 → 遮罩（flake 不參與校正）→ 去刮痕 → 歸零，每一步都可以手動選方法、調參數，和 Gwyddion 對照。", _afm_level),
        ("line profile 與台階", "在影像上拖一條線（可以設線寬取平均）；拖兩端的圓點拉長、轉方向，拖中間平移，方向鍵微調。"
         "「兩側基板拉成水平」：用 flake 左右兩邊的基板擬合一條直線當基準，沿著線的傾斜去掉、左右基板一定等高；"
         "也會列出左、右邊緣各自的高度（頂面不平時會不一樣）。也可以自己在 profile 上選基板 / flake 頂的範圍。", _afm_profile),
        ("平台框選（最準）", "在影像上框幾塊基板（藍）和要量的那一層（紅）：用基板框擬合平面去傾斜，高度 = 紅框 − 藍框。"
         "每一框是幾百個點的平均，比一條線不容易被雜訊、灰塵影響。框可以拖（中間移動、邊或角改大小），點一下選取、右鍵刪掉。", _afm_hist),
        ("自動框", "🪄 依遮罩自動在 flake 上下左右框基板（避開別的 flake 和髒東西）、在 flake 內縮一圈框頂；先畫虛線、"
         "列出預估高度，問你要不要套用，套用後再微調。", _afm_hist),
        ("量測紀錄", "「存這次量測」把檔案、方法、線或框的位置、校正參數和結果存起來，可以比較、還原；"
         "重開同一個檔案時會自動還原上次的線和框。", _afm_write),
        ("正反方向平均", "有同一次掃描的 Forward / Backward 時，同樣的線或框兩個都量、取平均（可以抵消回饋造成的偏差）。", _afm_level),
        ("平行線", "Line profile 可以一次拉好幾條平行線（例如 5 條），每條一個值，給出平均 ± 標準差。", _afm_profile),
        ("Ctrl + 滾輪放大", "影像、profile、厚度分布圖都可以按住 Ctrl（Mac 是 ⌘）轉滾輪，以滑鼠指的地方放大縮小；"
         "縮回原本大小就停。換校正方法重畫時，放大的範圍會留著。", _zoom),
        ("厚度分布圖", "flake 上每一點的厚度（扣掉基板平面），標出最厚 ▲、最薄 ▼、最接近平均的位置 ●；頂面不平時看哪裡最適合量。", _afm_hist),
        ("三點校正", "和 Gwyddion 一樣：三個綠色十字可以拖、可以打座標，每一點取「平均半徑」內的平均，表格顯示校正前後的高度。", _afm_level),
        ("寫入樣品、送到蝕刻", "量到的厚度可以寫進樣品紀錄（AFM 那一步），或送到 Etching 的精靈；也可以匯出 PNG、CSV，或在 Gwyddion 開啟。", _afm_write),
        ("粗糙度、顆粒", "量法選「粗糙度、顆粒」：範圍（框、基板、flake 上、整張）先扣掉平面，算 ISO 面粗糙度 Sa、Sq、Sp、Sv、Sz、"
         "Ssk（> 0 = 有突起）、Sku（高斯雜訊約 3），和 Gwyddion 的 Statistical Quantities 一樣。高於門檻的一塊一塊標成顆粒"
         "（介面的氣泡、殘膠）：自動門檻（Otsu，至少 3 倍雜訊）或自己打 nm；黏在一起的可以用分水嶺分開，也可以改找凹洞。"
         "匯出 CSV 有每個顆粒的面積、等效直徑、高度、位置。", _afm_hist),
        ("結果在最上面、復原", "量到的結果固定在中間欄最上面（不會捲走），平常只顯示前三行，「▾ 全部」看細節。"
         "校正平常收起來，只留一行摘要，點摘要或「▸ 展開」才看到每一步。拉錯線、框錯了按 Ctrl+Z（或 ↶）退回，Ctrl+Y 重做。", _afm_profile),
    ]),
    "Samples": ("樣品（製程紀錄）", [
        HINT_CARD,
        ("選樣品", "左邊是樣品清單，可以搜尋、篩選狀態；選了以後中間是時間軸。", _list_pick),
        ("時間軸", "每一步（轉移、AFM、contact…）的日期、參數、照片都在這裡；可以編輯、新增。", _timeline),
        ("flake 設計", "Flake 定位頁匯出的 CSV 會出現在俯視圖；設計檔存在樣品資料夾的 flake_design 裡。", _trace),
        ("匯出 PPT / 網頁簡報", "「📤 匯出 PPT」做 .pptx；「🎨 網頁簡報」分頁先看 3 種風格的預覽（加上目前的 PPT 樣式），選好再做整份："
         "一個 HTML 檔，瀏覽器打開就能全螢幕播放（← → 翻頁、F 全螢幕、E 直接改字），每頁都有動畫。", _timeline),
        ("自動暫存", "步驟、結果的編輯視窗打到一半，每 8 秒自動暫存；閃退或直接關掉，下次開啟按「復原」就回到那個視窗。", _files),
        ("匯出的導覽", "匯出 PPT 視窗左下角「▶ 帶我走一次」：選樣品 → 標題 → 每一步放不放、大照片 → 說明 → 匯出。", _hints),
        ("大照片（投影用）", "匯出視窗的步驟清單點「大照片」欄（出現 🖼）：那一步只放一張大的 OM 照片，右邊放剖面、參數和備註。"
         "PPT 和網頁簡報都一樣，頁數不變。", _bigphoto),
        ("Ctrl + 滾輪放大", "示意圖和 OM 照片檢視都可以按住 Ctrl（Mac 是 ⌘）轉滾輪，以滑鼠指的地方放大縮小；照片可以拖曳、連點兩下回到整張。", _zoom),
    ]),
    "Etching": ("蝕刻速率紀錄", [
        HINT_CARD,
        ("新增紀錄", "用精靈一步一步填：蝕刻前後的 AFM 高度、時間 → 自動算速率。", _etch),
        ("精靈的導覽", "精靈右上角「▶ 帶我走一次」：一段一段亮起要填的欄位（樣品 → 製程 → SiO2 → 材料 → 寫入），"
         "填好自動到下一段。", _hints),
        ("自動暫存", "精靈填到一半每 8 秒自動暫存；閃退或直接關掉，下次開啟按「復原」數字就回來。", _etch),
        ("AFM 台階", "AFM 頁量到的台階可以直接送過來。", _afm_profile),
        ("看紀錄", "中間是蝕刻紀錄的表格；上面可以選來源：本機 CSV、Google Sheet，或範例資料（唯讀）。"
                "第一次用可以先選範例資料看看。", _list_pick),
        ("看趨勢", "左邊選分析：蝕刻速率趨勢、多時間線性擬合、條件比較（平均 ± 標準差），右邊就會出圖。", _features),
    ]),
    "PPMS": ("PPMS 電阻量測", [
        HINT_CARD,
        ("選資料", "選資料夾或檔案（Quantum Design 的 .dat）。", _list_pick),
        ("選分析", "左邊選功能（快速檢視、參數萃取、批次比較），右邊出圖。", _features),
        ("存圖、匯出", "Ctrl+S 存圖、Ctrl+E 匯出數據；F5 重畫。", _export),
        ("Ctrl + 滾輪放大", "按住 Ctrl（Mac 是 ⌘）在圖上轉滾輪，以滑鼠指的地方放大縮小；縮回原本大小就停。", _zoom),
        ("整批跑、分析範本", "「★ 範本」把分析＋參數存起來，下次一鍵套用。「📚 整批…」把同一個分析套到資料夾裡每個檔案"
         "（每個檔分開算、在背景跑），結果表接成一張摘要表（每個檔案一列），存成 summary.csv，順便每個檔存一張圖；"
         "讀不了的檔案列在 errors.csv，不會整批停下來。", _export),
        ("復原、進階設定", "改錯參數按 Ctrl+Z（或參數旁的 ↶）退回，Ctrl+Y 重做；連續打字算一次。"
         "比較少改的參數（單位、平滑、擬合範圍…）收在「▸ 進階設定」裡，改過幾項會寫在標題上。", _features),
        ("處理方法（論文用）", "「📋 複製方法」複製一段英文方法敘述（Tc 怎麼定義、背景怎麼扣…），可以直接貼進論文；"
         "下面附參數、檔案和軟體版本。「匯出結果」會多一個方法.txt，存的圖檔裡也寫了方法（PNG / PDF / SVG）。", _export),
        ("量測中即時看", "勾「📡 即時更新」：選的 .dat 檔有新的資料（量測中檔案一直變長）就自動重畫，每 4 秒看一次；"
         "在辦公室就能看降溫曲線跑到哪了。", _features),
    ]),
    "SQUID": ("SQUID 磁矩量測", [
        HINT_CARD,
        ("選資料", "選資料夾或檔案（MPMS 的 .dat）。", _list_pick),
        ("選分析", "M–T、M–H 等分析在左邊選。", _features),
        ("存圖、匯出", "Ctrl+S 存圖、Ctrl+E 匯出數據。", _export),
        ("Ctrl + 滾輪放大", "按住 Ctrl（Mac 是 ⌘）在圖上轉滾輪，以滑鼠指的地方放大縮小；縮回原本大小就停。", _zoom),
        ("整批跑、分析範本", "「★ 範本」把分析＋參數存起來，下次一鍵套用。「📚 整批…」把同一個分析套到資料夾裡每個檔案"
         "（每個檔分開算、在背景跑），結果表接成一張摘要表（每個檔案一列），存成 summary.csv，順便每個檔存一張圖；"
         "讀不了的檔案列在 errors.csv，不會整批停下來。", _export),
        ("復原、進階設定", "改錯參數按 Ctrl+Z（或參數旁的 ↶）退回，Ctrl+Y 重做；連續打字算一次。"
         "比較少改的參數（單位、平滑、擬合範圍…）收在「▸ 進階設定」裡，改過幾項會寫在標題上。", _features),
        ("處理方法（論文用）", "「📋 複製方法」複製一段英文方法敘述（Tc 怎麼定義、背景怎麼扣…），可以直接貼進論文；"
         "下面附參數、檔案和軟體版本。「匯出結果」會多一個方法.txt，存的圖檔裡也寫了方法（PNG / PDF / SVG）。", _export),
        ("量測中即時看", "勾「📡 即時更新」：選的 .dat 檔有新的資料（量測中檔案一直變長）就自動重畫，每 4 秒看一次；"
         "在辦公室就能看降溫曲線跑到哪了。", _features),
    ]),
    "Raman": ("Raman 光譜", [
        HINT_CARD,
        ("選資料", "兩欄的文字檔（Raman shift、intensity）。", _list_pick),
        ("選分析", "找峰、G / 2D 峰、比較多條光譜。", _features),
        ("存圖、匯出", "Ctrl+S 存圖、Ctrl+E 匯出數據。", _export),
        ("Ctrl + 滾輪放大", "按住 Ctrl（Mac 是 ⌘）在圖上轉滾輪，以滑鼠指的地方放大縮小；縮回原本大小就停。", _zoom),
        ("整批跑、分析範本", "「★ 範本」把分析＋參數存起來，下次一鍵套用。「📚 整批…」把同一個分析套到資料夾裡每個檔案"
         "（每個檔分開算、在背景跑），結果表接成一張摘要表（每個檔案一列），存成 summary.csv，順便每個檔存一張圖；"
         "讀不了的檔案列在 errors.csv，不會整批停下來。", _export),
        ("復原、進階設定", "改錯參數按 Ctrl+Z（或參數旁的 ↶）退回，Ctrl+Y 重做；連續打字算一次。"
         "比較少改的參數（單位、平滑、擬合範圍…）收在「▸ 進階設定」裡，改過幾項會寫在標題上。", _features),
        ("處理方法（論文用）", "「📋 複製方法」複製一段英文方法敘述（Tc 怎麼定義、背景怎麼扣…），可以直接貼進論文；"
         "下面附參數、檔案和軟體版本。「匯出結果」會多一個方法.txt，存的圖檔裡也寫了方法（PNG / PDF / SVG）。", _export),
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
                          font=T.font(8, "bold"))
            return
        n = len(exts)
        for i, e in enumerate(exts):
            x = 24 + i * (w - 48) / max(n, 1)
            c.create_rectangle(x, 38, x + 40, h - 18, fill="#ffffff", outline=a, width=2)
            c.create_polygon(x + 28, 38, x + 40, 50, x + 28, 50, fill=a, outline=a)
            c.create_text(x + 20, (38 + h - 18) / 2 + 4, text=e[:5], fill=a, font=T.font(8, "bold"))
    return draw


# 每一頁的「📂 可以讀的檔案」（內容在 filehints.py，和按鈕說明、開檔視窗同一份）
FILE_CARDS = {"PPMS": ["PPMS"], "SQUID": ["SQUID"], "Raman": ["Raman"], "AFM": ["afm"],
              "Flake": ["flake_template", "om_photo", "flake_design", "engauge_csv"],
              "Samples": ["samples_root", "samples_sheet"], "Etching": ["afm_profile", "om_slot"]}
for _k, _keys in FILE_CARDS.items():
    if _k in HELP:
        HELP[_k][1].insert(1, ("📂 可以讀的檔案", FH.card_text(_keys), _file_icons(_keys)))
for _k in HELP:                                          # 每一頁的最後兩張：分析筆記、AI 連線
    HELP[_k][1].append(NOTES_CARD)
    HELP[_k][1].append(AI_CARD)


# ---------------------------------------------------------------------------
# 哪一張卡片在講這個功能（提示列「📖 看說明」、功能搜尋的「📖 看說明」用）
# ---------------------------------------------------------------------------
# 名字對不起來的：步驟 / 功能 → 卡片標題
ALIASES = {
    "Flake": {"電極": "contact 陣列", "對位": "對位：點三個點", "選資料夾": "匯出", "讀 CSV": "📂 可以讀的檔案"},
    "AFM": {"開檔案": "開啟 TIFF", "量厚度": "line profile 與台階", "存起來": "量測紀錄"},
    "Samples": {"選樣品資料夾": "📂 可以讀的檔案", "選一顆樣品": "選樣品", "看 / 新增步驟": "時間軸",
                "匯出簡報": "匯出 PPT / 網頁簡報"},
    "Etching": {"新增一筆": "新增紀錄", "寫入紀錄": "新增紀錄"},
}
FILE_CARD = "📂 可以讀的檔案"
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
        self.toc = WrapRow(bar, bg=T.BG, padx=3, pady=2)
        self.toc.pack(fill="x", pady=(6, 0))
        self.toc_btns = []
        for i, (t, _, _) in enumerate(cards):
            b = ttk.Button(self.toc, text=f"{i + 1}. {t}", style="Neutral.Small.TButton",
                           command=lambda i=i: self.jump(i))
            b._tip_text = f"跳到第 {i + 1} 張：{t}"
            self.toc.add(b)
            self.toc_btns.append(b)
        # ---- 卡片
        sf = ScrollFrame(self, bg=T.BG)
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
