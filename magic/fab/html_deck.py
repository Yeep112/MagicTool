"""網頁簡報（HTML）：和 pptx_writer.Deck 一樣的介面（英吋座標），存成一個用瀏覽器打開就能全螢幕播放的 HTML 檔。

做法照 frontend-slides（https://github.com/zarazhangrui/frontend-slides，MIT License，Copyright (c) 2025 Zara Zhang）：
- 固定 1920×1080 的舞台，整個等比例縮放到視窗大小（手機也是 16:9，不重新排版）
- 單一 HTML 檔、CSS / JS 都寫在裡面、不用安裝任何東西；字型用 Google Fonts / Fontshare（沒網路時用電腦裡的字型）
- ← → / 空白鍵 / 滾輪 / 滑動翻頁、F 全螢幕、E 直接改字（Ctrl+S 存成新檔）、進場動畫、Ctrl+P 一頁一張存成 PDF
- 風格：STYLE_PRESETS.md 的預設風格（Swiss Modern、Paper & Ink、Bold Signal…），加上「目前的 PPT 樣式」
- viewport-base.css 整段照抄在 VIEWPORT_BASE（保留原作者的授權聲明）

版面沿用 report_ppt 的每一頁（同一套英吋座標：13.333 × 7.5 in → 1920 × 1080 px，1 pt = 2 px），
顏色在輸出時才依風格換掉（PPT 的深靛藍 → 這個風格的標題色…），所以同一份內容可以一次做好幾種風格的預覽。
"""
from __future__ import annotations

import base64
import html
import json
import os
import re
import time

from .pptx_writer import image_size

PX = 1920 / 13.333          # 1 英吋 = 144 px
PT = 2.0                    # 1 pt = 2 px（PPT 的 26 pt 標題 → 52 px）
W, H = 1920, 1080

# ---------------------------------------------------------------------------
# 風格（STYLE_PRESETS.md）：每一種都有一組顏色角色、字型、動畫、裝飾
# 顏色角色：slide 內容頁背景、cover 封面背景、cover_fg / cover_sub 封面的字、dk 標題、tx 內文、mu 次要文字、
#   card 淡色卡片、surf 白色卡片、cover_card 封面放剖面圖的卡片、a1–a5 強調色（紫、金、綠、珊瑚、淺藍 → 依序對應）、
#   ln / ln2 線、hdr 表格標題列、stripe 表格隔行、on / on2 在強調色上的字、dia 透明剖面圖的底色、base 內容頁的底色（實色）
# ---------------------------------------------------------------------------
_PPT = dict(slide="#FFFFFF", base="#FFFFFF", cover="#231E57", cover_fg="#FFFFFF", cover_sub="#B8B3F0", dk="#231E57",
            tx="#1C1B33", mu="#7C8BA1", card="#F4F3FB", surf="#FFFFFF", cover_card="#FFFFFF", a1="#5B4FCF",
            a2="#D9A21B", a3="#1FA79A", a4="#E8664F", a5="#9ED3EE", ln="#E4E1F5", ln2="#C9C4E8", hdr="#231E57",
            stripe="#FAFAFE", on="#FFFFFF", on2="#DCD8FA", dia="transparent")

THEMES = {
    "ppt": dict(
        name="目前的 PPT 樣式", en="Current PPT", dark=False,
        vibe="和現在匯出的 PPT 一樣：深靛藍封面、淡紫卡片、彩色流程節點",
        google=["Noto+Sans+TC:wght@400;500;700;900"], fontshare=[],
        display='"Noto Sans TC"', body='"Noto Sans TC"', cjk_d="Noto Sans TC", cjk_b="Noto Sans TC",
        anim="rise", dur=".6s", ease="cubic-bezier(.16,1,.3,1)", c=dict(_PPT), deco=""),
    "swiss": dict(
        name="Swiss Modern", en="Swiss Modern", dark=False,
        vibe="俐落、精準：看得到的網格、黑白配紅色重點（包浩斯）",
        google=["Archivo:wght@500;800", "Nunito:wght@400;600;700", "Noto+Sans+TC:wght@400;500;700;900"], fontshare=[],
        display='"Archivo"', body='"Nunito"', cjk_d="Noto Sans TC", cjk_b="Noto Sans TC",
        anim="left", dur=".45s", ease="cubic-bezier(.2,.8,.2,1)",
        c=dict(slide="#FFFFFF", base="#FFFFFF", cover="#FFFFFF", cover_fg="#0A0A0A", cover_sub="#FF3300", dk="#0A0A0A",
               tx="#161616", mu="#6B6B6B", card="#F3F3F1", surf="#FFFFFF", cover_card="#F3F3F1", a1="#0A0A0A",
               a2="#F2B705", a3="#0057B8", a4="#FF3300", a5="#8FB8DE", ln="#E2E2E2", ln2="#BDBDBD", hdr="#0A0A0A",
               stripe="#F7F7F7", on="#FFFFFF", on2="#D9D9D9", dia="transparent"),
        deco="""
{s} .slide::before{{content:"";position:absolute;inset:0;z-index:0;pointer-events:none;
  background-image:linear-gradient(90deg,rgba(0,0,0,.045) 1px,transparent 1px);background-size:160px 100%;}}
{s} .slide.content:not(.compact)::after{{content:"";position:absolute;left:44px;top:62px;width:24px;height:24px;background:#FF3300;z-index:0;}}
{s} .slide.compact::after{{content:"";position:absolute;left:44px;top:46px;width:20px;height:20px;background:#FF3300;z-index:0;}}
{s} .slide.cover::after,{s} .slide.divider::after{{content:"";position:absolute;left:0;top:0;bottom:0;width:30px;background:#FF3300;z-index:0;}}
{s} .tx.title,{s} .tx.big{{letter-spacing:-.01em;}}"""),
    "paper": dict(
        name="Paper & Ink", en="Paper & Ink", dark=False,
        vibe="像期刊、書本：米白紙張、襯線字、細的雙線、深紅重點",
        google=["Cormorant+Garamond:wght@500;700", "Source+Serif+4:wght@400;600",
                "Noto+Serif+TC:wght@400;600;700;900"], fontshare=[],
        display='"Cormorant Garamond"', body='"Source Serif 4"', cjk_d="Noto Serif TC", cjk_b="Noto Serif TC",
        anim="blur", dur=".9s", ease="ease-out",
        c=dict(slide="#FAF9F7", base="#FAF9F7", cover="#FAF9F7", cover_fg="#1A1A1A", cover_sub="#C41E3A", dk="#1A1A1A",
               tx="#262322", mu="#7A7470", card="#F1EDE6", surf="#FFFFFF", cover_card="#F1EDE6", a1="#C41E3A",
               a2="#B08D57", a3="#2F6F62", a4="#D9773B", a5="#9FB6C9", ln="#E3DDD3", ln2="#BFB6A8", hdr="#1A1A1A",
               stripe="#F6F3EE", on="#FFFFFF", on2="#F3D6DB", dia="transparent"),
        deco="""
{s} .slide.content:not(.compact)::before{{content:"";position:absolute;left:86px;right:86px;top:160px;height:5px;z-index:0;
  border-top:1.5px solid #1A1A1A;border-bottom:1px solid #1A1A1A;opacity:.75;}}
{s} .slide.cover::before,{s} .slide.divider::before{{content:"";position:absolute;left:86px;right:86px;top:120px;bottom:120px;z-index:0;
  border-top:1.5px solid #1A1A1A;border-bottom:1.5px solid #1A1A1A;}}
{s} .slide.cover::after{{content:"";position:absolute;left:86px;top:196px;width:120px;height:4px;background:#C41E3A;z-index:0;}}"""),
    "notebook": dict(
        name="Notebook Tabs", en="Notebook Tabs", dark=False,
        vibe="像整理好的筆記本：深色桌面上一張米色紙、右邊彩色索引標籤",
        google=["Bodoni+Moda:wght@500;700", "DM+Sans:wght@400;500;700", "Noto+Serif+TC:wght@500;700;900",
                "Noto+Sans+TC:wght@400;500;700"], fontshare=[],
        display='"Bodoni Moda"', body='"DM Sans"', cjk_d="Noto Serif TC", cjk_b="Noto Sans TC",
        anim="rise", dur=".7s", ease="cubic-bezier(.16,1,.3,1)",
        c=dict(slide="#2D2D2D", base="#F8F6F1", cover="#2D2D2D", cover_fg="#1A1A1A", cover_sub="#7A6A9E", dk="#1A1A1A",
               tx="#222222", mu="#77716A", card="#EFE9DD", surf="#FFFFFF", cover_card="#FFFFFF", a1="#6A5ACD", page="#F8F6F1",
               a2="#C9962B", a3="#3F8F73", a4="#D1607A", a5="#7FB8CC", ln="#E4DCCB", ln2="#C8BDA6", hdr="#2D2D2D",
               stripe="#F4F0E8", on="#FFFFFF", on2="#E7E2F7", dia="transparent"),
        deco="""
{s} .slide::before{{content:"";position:absolute;left:18px;top:18px;right:30px;bottom:18px;z-index:0;border-radius:12px;
  background:radial-gradient(circle at 42px 50%,#2D2D2D 0 9px,transparent 10px) 0 0/100% 120px repeat-y,#F8F6F1;
  box-shadow:0 18px 50px rgba(0,0,0,.45);}}
{s} .slide::after{{content:"";position:absolute;right:6px;top:130px;width:30px;height:760px;z-index:0;border-radius:0 8px 8px 0;
  background:linear-gradient(#98D4BB 0 18%,transparent 18% 20%,#C7B8EA 20% 38%,transparent 38% 40%,#F4B8C5 40% 58%,
  transparent 58% 60%,#A8D8EA 60% 78%,transparent 78% 80%,#FFE6A7 80% 100%);}}"""),
    "electric": dict(
        name="Electric Studio", en="Electric Studio", dark=False,
        vibe="大膽、乾淨、高對比：白底配電光藍、粗體標題",
        google=["Manrope:wght@400;600;800", "Noto+Sans+TC:wght@400;500;700;900"], fontshare=[],
        display='"Manrope"', body='"Manrope"', cjk_d="Noto Sans TC", cjk_b="Noto Sans TC",
        anim="rise", dur=".5s", ease="cubic-bezier(.16,1,.3,1)",
        c=dict(slide="#FFFFFF", base="#FFFFFF", cover="#FFFFFF", cover_fg="#0A0A0A", cover_sub="#4361EE", dk="#0A0A0A",
               tx="#121212", mu="#6B7280", card="#F2F4FF", surf="#FFFFFF", cover_card="#FFFFFF", a1="#4361EE",
               a2="#FFB703", a3="#06A77D", a4="#EF476F", a5="#9BB1FF", ln="#E3E7FB", ln2="#B8C2F5", hdr="#4361EE",
               stripe="#F7F8FF", on="#FFFFFF", on2="#DCE3FF", dia="transparent"),
        deco="""
{s} .slide.content::before{{content:"";position:absolute;left:0;top:0;bottom:0;width:16px;background:#4361EE;z-index:0;}}
{s} .slide.content:not(.compact)::after{{content:"";position:absolute;left:86px;top:160px;width:90px;height:6px;background:#4361EE;z-index:0;}}
{s} .slide.cover::before,{s} .slide.divider::before{{content:"";position:absolute;left:0;right:0;bottom:0;height:88px;background:#4361EE;z-index:0;}}
{s} .slide.cover::after,{s} .slide.divider::after{{content:"";position:absolute;left:0;top:0;bottom:88px;width:26px;background:#0A0A0A;z-index:0;}}"""),
    "signal": dict(
        name="Bold Signal", en="Bold Signal", dark=True,
        vibe="自信、有衝擊力：深色漸層、橘色焦點卡片、大大的頁碼",
        google=["Archivo+Black", "Space+Grotesk:wght@400;500;700", "Noto+Sans+TC:wght@400;500;700;900"], fontshare=[],
        display='"Archivo Black"', body='"Space Grotesk"', cjk_d="Noto Sans TC", cjk_b="Noto Sans TC",
        anim="left", dur=".55s", ease="cubic-bezier(.16,1,.3,1)",
        c=dict(slide="linear-gradient(135deg,#1a1a1a 0%,#2d2d2d 50%,#1a1a1a 100%)", base="#232323",
               cover="linear-gradient(135deg,#141414 0%,#2d2d2d 55%,#141414 100%)", cover_fg="#FFFFFF",
               cover_sub="#FF8A65", dk="#FFFFFF", tx="#ECECEC", mu="#A0A0A0", card="#2B2B2B", surf="#262626",
               cover_card="#FF5722", a1="#FF5722", a2="#FFC107", a3="#26A69A", a4="#E53935", a5="#90CAF9",
               ln="#3A3A3A", ln2="#5A5A5A", hdr="#FF5722", stripe="#242424", on="#1A1A1A", on2="#3A1A10",
               dia="#FFFFFF"),
        deco="""
{s} .slide.content::after{{content:attr(data-no);position:absolute;right:56px;top:18px;z-index:0;font:400 150px/1 {d};
  color:rgba(255,255,255,.07);letter-spacing:-.02em;}}
{s} .slide.content:not(.compact)::before{{content:"";position:absolute;left:86px;top:156px;width:110px;height:8px;background:#FF5722;z-index:0;}}
{s} .slide.cover::after{{content:"01";position:absolute;left:86px;top:96px;z-index:0;font:400 64px/1 {d};color:#FF5722;}}"""),
    "botanical": dict(
        name="Dark Botanical", en="Dark Botanical", dark=True,
        vibe="優雅、有質感：深色背景、暖色柔光、細的金色線條、襯線標題",
        google=["Cormorant:wght@500;600;700", "IBM+Plex+Sans:wght@300;400;500", "Noto+Serif+TC:wght@500;700;900",
                "Noto+Sans+TC:wght@300;400;500;700"], fontshare=[],
        display='"Cormorant"', body='"IBM Plex Sans"', cjk_d="Noto Serif TC", cjk_b="Noto Sans TC",
        anim="blur", dur="1s", ease="ease-out",
        c=dict(slide="#0F0F0F", base="#0F0F0F", cover="#0F0F0F", cover_fg="#E8E4DF", cover_sub="#D4A574", dk="#E8E4DF",
               tx="#DAD5CF", mu="#9A9590", card="#191817", surf="#151413", cover_card="#E8E4DF", a1="#D4A574",
               a2="#C9B896", a3="#8FB3A0", a4="#E8B4B8", a5="#A7C4D8", ln="#2B2826", ln2="#4A4541", hdr="#2A2724",
               stripe="#141312", on="#0F0F0F", on2="#3A2E22", dia="#F4F1EC"),
        deco="""
{s} .slide::before{{content:"";position:absolute;right:-160px;top:-180px;width:720px;height:620px;z-index:0;filter:blur(60px);opacity:.55;
  background:radial-gradient(circle at 35% 45%,rgba(212,165,116,.55),transparent 55%),
  radial-gradient(circle at 70% 60%,rgba(232,180,184,.45),transparent 55%),radial-gradient(circle at 55% 25%,rgba(201,184,150,.4),transparent 50%);}}
{s} .slide::after{{content:"";position:absolute;left:46px;top:140px;bottom:140px;width:1px;z-index:0;
  background:linear-gradient(transparent,#C9B896,transparent);}}
{s} .tx.title,{s} .tx.big{{font-style:italic;}}"""),
    "voltage": dict(
        name="Creative Voltage", en="Creative Voltage", dark=True,
        vibe="有活力、復古又現代：電光藍 + 螢光黃、網點紋理",
        google=["Syne:wght@600;800", "Space+Mono:wght@400;700", "Noto+Sans+TC:wght@400;500;700;900"], fontshare=[],
        display='"Syne"', body='"Space Mono"', cjk_d="Noto Sans TC", cjk_b="Noto Sans TC",
        anim="pop", dur=".55s", ease="cubic-bezier(.34,1.56,.64,1)",
        c=dict(slide="#1A1A2E", base="#1A1A2E", cover="linear-gradient(90deg,#0066FF 0 58%,#1A1A2E 58% 100%)",
               cover_fg="#FFFFFF", cover_sub="#D4FF00", dk="#FFFFFF", tx="#EDEDF7", mu="#A3A3C2", card="#24243E",
               surf="#202036", cover_card="#FFFFFF", a1="#0066FF", a2="#D4FF00", a3="#00D1B2", a4="#FF4D6D",
               a5="#7AA7FF", ln="#33334F", ln2="#4B4B6E", hdr="#0066FF", stripe="#1E1E33", on="#FFFFFF",
               on2="#CFE0FF", dia="#FFFFFF"),
        deco="""
{s} .slide.cover::before{{content:"";position:absolute;left:0;top:0;bottom:0;width:58%;z-index:0;opacity:.35;
  background-image:radial-gradient(rgba(255,255,255,.55) 1.6px,transparent 2px);background-size:22px 22px;
  -webkit-mask-image:linear-gradient(135deg,#000,transparent 70%);mask-image:linear-gradient(135deg,#000,transparent 70%);}}
{s} .slide.content::before{{content:"";position:absolute;right:0;bottom:0;width:420px;height:300px;z-index:0;opacity:.18;
  background-image:radial-gradient(#D4FF00 1.6px,transparent 2px);background-size:20px 20px;
  -webkit-mask-image:linear-gradient(315deg,#000,transparent 75%);mask-image:linear-gradient(315deg,#000,transparent 75%);}}
{s} .slide.content:not(.compact)::after{{content:"";position:absolute;left:86px;top:158px;width:72px;height:8px;border-radius:4px;background:#D4FF00;z-index:0;}}"""),
    "cyber": dict(
        name="Neon Cyber", en="Neon Cyber", dark=True,
        vibe="未來感、科技感：深藍底、青色和洋紅霓虹光、細網格",
        google=["Noto+Sans+TC:wght@400;500;700;900"], fontshare=["clash-display@600,700", "satoshi@400,500,700"],
        display='"Clash Display"', body='"Satoshi"', cjk_d="Noto Sans TC", cjk_b="Noto Sans TC",
        anim="glow", dur=".6s", ease="ease-out",
        c=dict(slide="#0A0F1C", base="#0A0F1C",
               cover="radial-gradient(ellipse at 80% 18%,rgba(0,255,204,.18),transparent 50%),"
                     "radial-gradient(ellipse at 8% 92%,rgba(255,0,170,.16),transparent 50%),#0A0F1C",
               cover_fg="#FFFFFF", cover_sub="#00FFCC", dk="#E6FFFA", tx="#D7E3F4", mu="#7F8FA9", card="#111A2E",
               surf="#0E1626", cover_card="#121C30", a1="#00FFCC", a2="#FFD166", a3="#00B4FF", a4="#FF00AA",
               a5="#7DF9FF", ln="#1E2A44", ln2="#2F4066", hdr="#00B4FF", stripe="#0D1424", on="#0A0F1C",
               on2="#0A3B33", dia="#F4FBFF"),
        deco="""
{s} .slide::before{{content:"";position:absolute;inset:0;z-index:0;pointer-events:none;
  background-image:linear-gradient(rgba(0,255,204,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(0,255,204,.05) 1px,transparent 1px);
  background-size:64px 64px;}}
{s} .tx.title,{s} .tx.big{{text-shadow:0 0 18px rgba(0,255,204,.35);}}"""),
}

# 感覺 → 預覽的三種風格（一個安全的、一個大膽的、一個不一樣的；淺色深色都有）
MOODS = [
    ("calm", "沉穩專注（組會、進度報告）", ["swiss", "notebook", "botanical"]),
    ("bold", "自信有力（口試、成果發表）", ["signal", "electric", "paper"]),
    ("elegant", "優雅有質感", ["botanical", "paper", "notebook"]),
    ("lively", "活潑有活力", ["voltage", "cyber", "electric"]),
]
MOOD_KEYS = [m[0] for m in MOODS]


def trio(mood):
    return next((m[2] for m in MOODS if m[0] == mood), MOODS[0][2])


# PPT 用的顏色 → 顏色角色（report_ppt 的 DK、TXT、MUT、LT、PUR…）
_TEXT = {"231E57": "dk", "1C1B33": "tx", "1F2937": "tx", "7C8BA1": "mu", "B8B3F0": "cover_sub", "DCD8FA": "on2",
         "5B4FCF": "a1", "D9A21B": "a2", "1FA79A": "a3", "E8664F": "a4", "9ED3EE": "a5"}
_FILL = {"F4F3FB": "card", "5B4FCF": "a1", "D9A21B": "a2", "1FA79A": "a3", "E8664F": "a4", "9ED3EE": "a5",
         "7C8BA1": "mu", "231E57": "hdr", "FAFAFE": "stripe", "EEEDF7": "ln", "E4E1F5": "ln"}
_LINE = {"E4E1F5": "ln", "A9A3D9": "ln2", "C9C4E8": "ln2", "EEEDF7": "ln", "ECEAF6": "ln", "7C8BA1": "mu",
         "231E57": "dk", "D9A21B": "a2", "1FA79A": "a3", "E8664F": "a4", "5B4FCF": "a1"}


def _soft_hex(h, t=0.82):
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "%02X%02X%02X" % tuple(int(c + (255 - c) * t) for c in (r, g, b))


_SOFT = {_soft_hex(h): role for h, role in (("5B4FCF", "a1"), ("D9A21B", "a2"), ("1FA79A", "a3"), ("E8664F", "a4"),
                                             ("9ED3EE", "a5"), ("7C8BA1", "mu"))}


def _rgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def mix(a, b, t):
    """a 往 b 混 t（0 = a、1 = b）。"""
    ra, rb = _rgb(a), _rgb(b)
    return _hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def _lum(c):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in _rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable(fg, bg, need=3.0):
    """字和底色對比不夠時，換成黑或白（哪個清楚用哪個）。"""
    if not (_is_hex(fg) and _is_hex(bg)) or contrast(fg, bg) >= need:
        return fg
    return "#111111" if contrast("#111111", bg) >= contrast("#FFFFFF", bg) else "#FFFFFF"


def _is_hex(c):
    return isinstance(c, str) and re.fullmatch(r"#?[0-9A-Fa-f]{6}", c) is not None


class Palette:
    """把 PPT 的顏色換成某個風格的顏色。"""

    def __init__(self, theme):
        self.t = THEMES[theme] if isinstance(theme, str) else theme
        self.c = self.t["c"]

    def _soft(self, role):
        return mix(self.c[role], self.c["base"], 0.78)

    def bg(self, kind):
        return self.c["cover"] if kind in ("cover", "divider") else self.c["slide"]

    def fill(self, h, kind="content"):
        if not h:
            return None
        u = h.lstrip("#").upper()
        if u == "FFFFFF":
            return self.c["cover_card" if kind in ("cover", "divider") else "surf"]
        if u in _FILL:
            return self.c[_FILL[u]]
        if u in _SOFT:
            return self._soft(_SOFT[u])
        return "#" + u

    def line(self, h):
        if not h:
            return None
        u = h.lstrip("#").upper()
        return self.c[_LINE[u]] if u in _LINE else "#" + u

    def text(self, h, kind="content", fill=None):
        u = (h or "1F2937").lstrip("#").upper()
        if u == "FFFFFF":
            col = self.c["on"] if fill or kind == "content" else self.c["cover_fg"]
        elif u in _TEXT:
            col = self.c[_TEXT[u]]
        else:
            col = "#" + u
        return readable(col, fill) if fill else col

    def surface(self, kind):
        """這一頁大部分的字底下是什麼顏色（給沒有底色的字檢查對比）。"""
        c = self.c
        if c.get("page"):                       # 內容都放在一張「紙」上（Notebook Tabs）
            return c["page"]
        if kind in ("cover", "divider"):
            return c["cover"] if _is_hex(c["cover"]) else c["base"]
        return c["base"]


# ---------------------------------------------------------------------------
# 和 pptx_writer 一樣的介面
# ---------------------------------------------------------------------------
def _png_alpha(path):
    try:
        with open(path, "rb") as f:
            head = f.read(26)
        return head[:8] == b"\x89PNG\r\n\x1a\n" and head[25] in (4, 6)
    except OSError:
        return False


class HSlide:
    def __init__(self, deck, title=""):
        self.deck = deck
        self.title = title
        self.items = []
        self.bg = None

    def rect(self, x, y, w, h, fill="FFFFFF", line=None, radius=0.0, name="Shape", line_w=0.75, dash=False,
             ellipse=False):
        self.items.append(dict(t="rect", x=x, y=y, w=w, h=h, fill=fill, line=line, radius=radius, name=name,
                               line_w=line_w, dash=dash, ellipse=ellipse))

    def text(self, x, y, w, h, paras, size=14, color="1F2937", bold=False, align="l", anchor="t", fill=None,
             line=None, radius=0.0, inset=0.05, name="TextBox", spacing=None, autofit=True, ellipse=False,
             font=None):
        if isinstance(paras, str):
            paras = paras.split("\n")
        self.items.append(dict(t="text", x=x, y=y, w=w, h=h, paras=list(paras), size=size, color=color, bold=bold,
                               align=align, anchor=anchor, fill=fill, line=line, radius=radius, inset=inset,
                               name=name, spacing=spacing, ellipse=ellipse, font=font))

    def image(self, path, x, y, w, h, fit=True, name="Picture", border=None):
        pw, ph = image_size(path)
        if fit and pw and ph:
            r = min(w / pw, h / ph)
            nw, nh = pw * r, ph * r
            x, y, w, h = x + (w - nw) / 2, y + (h - nh) / 2, nw, nh
        with open(path, "rb") as f:
            data = f.read()
        mime = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
        src = self.deck._media(data, mime)
        self.items.append(dict(t="img", x=x, y=y, w=w, h=h, src=src, dia=_png_alpha(path), border=border,
                               alt=os.path.basename(path)))
        return x, y, w, h

    def table(self, x, y, w, rows, col_w=None, size=11, header_fill="DB2777", header_color="FFFFFF",
              stripe="F8FAFC", row_h=0.36, line="E5E7EB", fills=None):
        self.items.append(dict(t="table", x=x, y=y, w=w, rows=[list(r) for r in rows], col_w=col_w, size=size,
                               header_fill=header_fill, header_color=header_color, stripe=stripe, row_h=row_h,
                               line=line, fills=dict(fills or {})))

    def line(self, x1, y1, x2, y2, color="E5E7EB", width=1.0, dash=False):
        self.items.append(dict(t="line", x1=x1, y1=y1, x2=x2, y2=y2, color=color, width=width, dash=dash))


class HtmlDeck:
    def __init__(self, width=13.333, height=7.5, title="", author="Magic Tool"):
        self.w, self.h = width, height
        self.slides = []
        self.title, self.author = title, author
        self.media = {}          # 同一張圖只存一次：{key: data URI}
        self.lang = "zh-Hant"

    def slide(self, title=""):
        s = HSlide(self, title)
        self.slides.append(s)
        return s

    def _media(self, data, mime):
        key = f"m{len(self.media)}"
        uri = f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
        for k, v in self.media.items():
            if v == uri:
                return k
        self.media[key] = uri
        return key

    def kinds(self):
        out = []
        for i, s in enumerate(self.slides):
            out.append(("cover" if i == 0 else "divider") if s.bg else "content")
        return out

    # ------------------------------------------------------------------ 輸出
    def render_slides(self, theme, only=None, media_inline=False):
        """每一頁的 <section>。only = 只要哪幾頁（預覽用）；media_inline = 圖直接寫在 src（預覽頁，不用 JS 換）。"""
        pal = Palette(theme)
        out = []
        kinds = self.kinds()
        page = 0
        for i, s in enumerate(self.slides):
            if kinds[i] == "content":
                page += 1
            if only is not None and i not in only:
                continue
            out.append(_render_slide(s, kinds[i], pal, i, page, self.media if media_inline else None))
        return out

    def html(self, theme="ppt", deck_id=None):
        t = THEMES[theme]
        deck_id = deck_id or f"magic-{int(time.time())}"
        slides = "\n".join(self.render_slides(theme))
        media = json.dumps(self.media, ensure_ascii=False)
        return PAGE.format(lang=self.lang, title=html.escape(self.title or "簡報"), fonts=font_links([theme]),
                           base=VIEWPORT_BASE, common=COMMON_CSS, theme_css=theme_css(theme, "body"),
                           stage_bg=_stage_bg(t), slides=slides, n=len(self.slides), media=media,
                           deck_id=deck_id, js=DECK_JS, author=html.escape(self.author or ""))

    def save(self, path, theme="ppt"):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.html(theme))
        return path


def _stage_bg(t):
    return "#000" if not t["dark"] else "#000"


def _px(v):
    return f"{v * PX:.1f}px"


def _esc(s):
    return html.escape(str(s), quote=True)


def _render_slide(s, kind, pal, idx, page, media=None):
    c = pal.c
    bg = pal.bg(kind)
    parts = []
    n = 0

    def delay():
        nonlocal n
        d = 0.08 + min(n, 18) * 0.045
        n += 1
        return f"{d:.2f}s"

    surface = pal.surface(kind)
    under = []                     # 已經畫的底色（卡片）：字放在上面時檢查看不看得清楚

    def behind(it):
        cx, cy = it["x"] + it["w"] / 2, it["y"] + it["h"] / 2
        for x0, y0, x1, y1, col in reversed(under):
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                return col
        return surface

    for it in s.items:
        t = it["t"]
        if t == "rect":
            if it.get("name") == "Legend":                       # 圖例的顏色要和圖一樣，不換
                fill = "#" + it["fill"].lstrip("#")
            else:
                fill = pal.fill(it["fill"], kind) if it["fill"] else "transparent"
            if _is_hex(fill):
                under.append((it["x"], it["y"], it["x"] + it["w"], it["y"] + it["h"], fill))
            st = [f"left:{_px(it['x'])}", f"top:{_px(it['y'])}", f"width:{_px(it['w'])}", f"height:{_px(it['h'])}",
                  f"background:{fill}"]
            if it["line"]:
                st.append(f"border:{max(1.0, it['line_w'] * PT):.1f}px {'dashed' if it['dash'] else 'solid'} "
                          f"{pal.line(it['line'])}")
            if it["ellipse"]:
                st.append("border-radius:50%")
            elif it["radius"]:
                st.append(f"border-radius:{min(it['w'], it['h']) * PX * min(it['radius'], 0.5):.1f}px")
            parts.append(f'<div class="el sh r" style="{";".join(st)};--d:{delay()}"></div>')
        elif t == "text":
            parts.append(_render_text(it, kind, pal, behind(it), delay()))
            f_ = pal.fill(it["fill"], kind) if it["fill"] else None
            if _is_hex(f_):
                under.append((it["x"], it["y"], it["x"] + it["w"], it["y"] + it["h"], f_))
        elif t == "img":
            st = [f"left:{_px(it['x'])}", f"top:{_px(it['y'])}", f"width:{_px(it['w'])}", f"height:{_px(it['h'])}"]
            if it["border"]:
                st.append(f"outline:1px solid {pal.line(it['border'])}")
            cls = "el im r" + (" dia" if it["dia"] else "")
            src = media[it["src"]] if media is not None else ""
            data = "" if media is not None else f' data-src="{it["src"]}"'
            parts.append(f'<img class="{cls}" alt="{_esc(it["alt"])}" src="{src}"{data} '
                         f'style="{";".join(st)};--d:{delay()}">')
        elif t == "line":
            parts.append(_render_line(it, pal, delay()))
        elif t == "table":
            parts.append(_render_table(it, kind, pal, delay()))
    title = _esc(s.title)
    if getattr(s, "compact", False):
        kind += " compact"                      # 大照片頁：標題比較小，標題下面的裝飾不要畫
    return (f'<section class="slide {kind}" data-no="{page:02d}" data-title="{title}" aria-label="{title}" '
            f'style="background:{bg}">\n' + "\n".join(parts) + "\n</section>")


def _render_text(it, kind, pal, under, d):
    size = it["size"]
    fill = pal.fill(it["fill"], kind) if it["fill"] else None
    color = pal.text(it["color"], kind, fill)
    if not fill and _is_hex(color) and _is_hex(under) and contrast(color, under) < 1.6:
        color = readable(color, under)           # 幾乎看不到（例如深色風格的封面上，淺色卡片裡的淺色字）→ 換黑或白
    name = it.get("name") or ""
    cls = ["el", "tx", "r"]
    if name == "Title":
        cls.append("title")
    elif name in ("Footer", "PageNo"):
        cls.append("foot")
    elif size >= 20 and it["bold"]:
        cls.append("big")
    st = [f"left:{_px(it['x'])}", f"top:{_px(it['y'])}", f"width:{_px(it['w'])}", f"height:{_px(it['h'])}",
          f"padding:{it['inset'] * PX:.1f}px", f"font-size:{size * PT:.1f}px", f"color:{color}",
          f"font-weight:{700 if it['bold'] else 400}",
          f"text-align:{ {'l': 'left', 'c': 'center', 'r': 'right'}.get(it['align'], it['align'] or 'left') }",
          f"justify-content:{ {'t': 'flex-start', 'm': 'center', 'b': 'flex-end', 'ctr': 'center'}.get(it['anchor'], 'flex-start') }"]
    if fill:
        st.append(f"background:{fill}")
    if it["line"]:
        st.append(f"border:1px solid {pal.line(it['line'])}")
    if it["ellipse"]:
        st.append("border-radius:50%")
    elif it["radius"]:
        st.append(f"border-radius:{min(it['w'], it['h']) * PX * min(it['radius'], 0.5):.1f}px")
    if it["font"]:
        st.append(f"font-family:'{it['font']}',var(--fb)")
    paras = []
    for k, p in enumerate(it["paras"]):
        runs = p if isinstance(p, (list, tuple)) else [(p, {})]
        rs = []
        for text, o in runs:
            o = o or {}
            sty = []
            if "size" in o and o["size"]:
                sty.append(f"font-size:{o['size'] / size:.3f}em")
            if "bold" in o:
                sty.append(f"font-weight:{700 if o['bold'] else 400}")
            if o.get("color"):
                sty.append(f"color:{pal.text(o['color'], kind, fill)}")
            if o.get("italic"):
                sty.append("font-style:italic")
            body = _esc(text)
            rs.append(f'<span style="{";".join(sty)}">{body}</span>' if sty else body)
        ps = f' style="margin-top:{it["spacing"] * PT:.1f}px"' if it["spacing"] and k else ""
        paras.append(f"<p{ps}>{''.join(rs) or '&#8203;'}</p>")
    return f'<div class="{" ".join(cls)}" style="{";".join(st)};--d:{d}">{"".join(paras)}</div>'


def _render_line(it, pal, d):
    x1, y1, x2, y2 = (v * PX for v in (it["x1"], it["y1"], it["x2"], it["y2"]))
    sw = max(1.0, it["width"] * PT)
    pad = sw + 2
    left, top = min(x1, x2) - pad, min(y1, y2) - pad
    w, h = abs(x2 - x1) + 2 * pad, abs(y2 - y1) + 2 * pad
    dash = f' stroke-dasharray="{sw * 4:.0f} {sw * 3:.0f}"' if it["dash"] else ""
    return (f'<svg class="el ln r" style="left:{left:.1f}px;top:{top:.1f}px;width:{w:.1f}px;height:{h:.1f}px;--d:{d}" '
            f'viewBox="0 0 {w:.1f} {h:.1f}"><line x1="{x1 - left:.1f}" y1="{y1 - top:.1f}" x2="{x2 - left:.1f}" '
            f'y2="{y2 - top:.1f}" stroke="{pal.line(it["color"])}" stroke-width="{sw:.1f}"{dash} '
            f'stroke-linecap="round"/></svg>')


def _render_table(it, kind, pal, d):
    rows = it["rows"]
    n = max(len(r) for r in rows)
    col_w = it["col_w"] or [1] * n
    tot = sum(col_w)
    widths = [it["w"] * PX * c / tot for c in col_w]
    line = pal.line(it["line"])
    hdr_fill = pal.fill(it["header_fill"], kind)
    out = [f'<table class="el tb r" style="left:{_px(it["x"])};top:{_px(it["y"])};width:{it["w"] * PX:.1f}px;'
           f'font-size:{it["size"] * PT:.1f}px;--d:{d}"><colgroup>'
           + "".join(f'<col style="width:{w_:.1f}px">' for w_ in widths) + "</colgroup>"]
    for ri, r in enumerate(rows):
        tds = []
        for ci in range(n):
            txt = str(r[ci]) if ci < len(r) and r[ci] is not None else ""
            if ri == 0:
                fill = hdr_fill
                col = pal.text(it["header_color"], kind, fill)
                fw = 700
            else:
                raw = it["fills"].get((ri, ci)) or (it["stripe"] if ri % 2 == 0 else "FFFFFF")
                fill = pal.fill(raw, kind)
                col = pal.text("1F2937", kind, fill)
                fw = 400
            tds.append(f'<td style="background:{fill};color:{col};font-weight:{fw};border-color:{line}">'
                       f'{_esc(txt).replace(chr(10), "<br>")}</td>')
        out.append(f'<tr style="height:{it["row_h"] * PX:.1f}px">{"".join(tds)}</tr>')
    out.append("</table>")
    return "".join(out)


# ---------------------------------------------------------------------------
# CSS / 字型
# ---------------------------------------------------------------------------
def font_links(themes):
    fams, fs = [], []
    for k in themes:
        t = THEMES[k]
        fams += [f for f in t["google"] if f not in fams]
        fs += [f for f in t["fontshare"] if f not in fs]
    out = ['<link rel="preconnect" href="https://fonts.googleapis.com">',
           '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>']
    if fams:
        out.append('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?'
                   + "&amp;".join(f"family={f}" for f in fams) + '&amp;display=swap">')
    if fs:
        out.append('<link rel="stylesheet" href="https://api.fontshare.com/v2/css?'
                   + "&amp;".join(f"f[]={f}" for f in fs) + '&amp;display=swap">')
    return "\n".join(out)


_CJK_FALLBACK = '"Microsoft JhengHei","PingFang TC","Heiti TC","Noto Sans CJK TC",sans-serif'
_CJK_SERIF = '"PMingLiU","Songti TC","Noto Serif CJK TC",serif'


def theme_css(theme, scope):
    """一個風格的 CSS（scope = 套用的範圍：整份簡報是 body，預覽頁是 .th-xxx）。"""
    t = THEMES[theme]
    serif_d = "Serif" in t["cjk_d"]
    serif_b = "Serif" in t["cjk_b"]
    fd = f'{t["display"]},"{t["cjk_d"]}",' + (_CJK_SERIF if serif_d else _CJK_FALLBACK)
    fb = f'{t["body"]},"{t["cjk_b"]}",' + (_CJK_SERIF if serif_b else _CJK_FALLBACK)
    s = scope
    css = f"""
{s}{{--fd:{fd};--fb:{fb};--anim:{t["anim"]};--dur:{t["dur"]};--ease:{t["ease"]};--dia:{t["c"]["dia"]};}}
{s} .tx{{font-family:var(--fb);}}
{s} .tx.title,{s} .tx.big{{font-family:var(--fd);}}
{s} .tb{{font-family:var(--fb);}}
"""
    return css + t["deco"].format(s=s, d=fd)


COMMON_CSS = """
/* === 每一頁裡面的元件（位置都是 1920×1080 的舞台座標） === */
.slide{transition:opacity .45s ease,visibility 0s linear .45s;}
.slide.active{transition:opacity .45s ease,visibility 0s;}
.el{position:absolute;z-index:1;box-sizing:border-box;margin:0;}
.tx{display:flex;flex-direction:column;overflow:hidden;line-height:1.3;white-space:pre-wrap;word-break:break-word;}
.tx p{margin:0;}
.tx.foot{opacity:.85;}
.im{object-fit:contain;}
.im.dia{background:var(--dia,transparent);border-radius:8px;padding:6px;}
.ln{overflow:visible;}
.tb{border-collapse:collapse;table-layout:fixed;line-height:1.25;}
.tb td{border:1px solid;padding:4px 12px;vertical-align:middle;overflow:hidden;word-break:break-word;}
/* === 進場動畫：這一頁出現時一個一個出來（每個元件的 --d 是延遲） === */
.slide.visible .r{animation:var(--anim,rise) var(--dur,.6s) var(--ease,ease-out) both;animation-delay:var(--d,0s);}
@keyframes rise{from{opacity:0;transform:translateY(26px);}to{opacity:1;transform:none;}}
@keyframes left{from{opacity:0;transform:translateX(-42px);}to{opacity:1;transform:none;}}
@keyframes blur{from{opacity:0;filter:blur(12px);}to{opacity:1;filter:none;}}
@keyframes pop{0%{opacity:0;transform:scale(.86);}70%{opacity:1;transform:scale(1.02);}100%{opacity:1;transform:none;}}
@keyframes glow{from{opacity:0;transform:scale(.985);filter:brightness(1.8) blur(3px);}to{opacity:1;transform:none;filter:none;}}
@keyframes fade{from{opacity:0;}to{opacity:1;}}
@media print{.slide .r{animation:none!important;opacity:1!important;transform:none!important;filter:none!important;}}
"""

# frontend-slides 的 viewport-base.css（MIT License，Copyright (c) 2025 Zara Zhang），整段照抄
VIEWPORT_BASE = """/* ===========================================
   FIXED 16:9 STAGE: MANDATORY BASE STYLES
   From frontend-slides (https://github.com/zarazhangrui/frontend-slides)
   MIT License, Copyright (c) 2025 Zara Zhang
   Slides are authored at 1920x1080 and scaled as a whole.
   =========================================== */

/* 1. Lock the browser viewport */
html,
body {
    width: 100%;
    height: 100%;
    margin: 0;
    overflow: hidden;
    background: var(--stage-bg, #000);
}

/* 2. Full-window deck viewport */
.deck-viewport {
    position: fixed;
    inset: 0;
    overflow: hidden;
    background: var(--stage-bg, #000);
}

/* 3. Fixed 16:9 design canvas.
   JavaScript sets transform: translate(...) scale(...). */
.deck-stage {
    position: absolute;
    left: 0;
    top: 0;
    width: 1920px;
    height: 1080px;
    overflow: hidden;
    transform-origin: 0 0;
    background: var(--slide-bg, #fff);
}

/* 4. Slides stack inside the fixed stage.
   Content must be laid out at 1920x1080, not reflowed per device. */
.slide {
    position: absolute;
    inset: 0;
    width: 1920px;
    height: 1080px;
    overflow: hidden;
    display: block;
    visibility: hidden;
    opacity: 0;
    pointer-events: none;
    background: var(--slide-bg, #fff);
}

.slide.active,
.slide.visible {
    visibility: visible;
    opacity: 1;
    pointer-events: auto;
    z-index: 1;
}

/* 5. Keep media inside authored slide bounds */
img,
video,
canvas,
svg {
    max-width: 100%;
    max-height: 100%;
}

/* 6. Presentation chrome stays outside the slide design system */
.deck-controls {
    position: fixed;
    left: 50%;
    bottom: 22px;
    transform: translateX(-50%);
    z-index: 1000;
}

/* 7. Print one fixed-size slide per page */
@media print {
    html,
    body {
        width: 1920px;
        height: auto;
        overflow: visible;
        background: #fff;
    }

    .deck-viewport {
        position: static;
        overflow: visible;
        background: #fff;
    }

    .deck-stage {
        position: static;
        width: auto;
        height: auto;
        transform: none !important;
        background: none;
    }

    .slide {
        position: relative;
        display: block !important;
        visibility: visible !important;
        opacity: 1 !important;
        pointer-events: auto !important;
        width: 1920px;
        height: 1080px;
        break-after: page;
        page-break-after: always;
    }

    .slide:last-child {
        break-after: auto;
        page-break-after: auto;
    }

    .deck-controls {
        display: none !important;
    }
}

/* 8. Reduced motion */
@media (prefers-reduced-motion: reduce) {
    *,
    *::before,
    *::after {
        animation-duration: 0.01ms !important;
        transition-duration: 0.2s !important;
    }
}
"""

CHROME_CSS = """
/* === 播放用的按鈕、頁碼、提示（在舞台外面，不屬於投影片） === */
@page{size:1920px 1080px;margin:0;}
.progress{position:fixed;left:0;top:0;height:4px;width:0;background:rgba(255,255,255,.75);z-index:1001;transition:width .35s ease;}
.deck-controls{display:flex;align-items:center;gap:6px;padding:6px 10px;border-radius:999px;background:rgba(20,20,24,.72);
  color:#fff;font:500 14px/1 system-ui,-apple-system,"Segoe UI","Microsoft JhengHei",sans-serif;
  backdrop-filter:blur(8px);transition:opacity .35s ease;user-select:none;}
.deck-controls.hide{opacity:0;pointer-events:none;}
.deck-controls button{all:unset;cursor:pointer;padding:6px 10px;border-radius:999px;font-size:16px;line-height:1;}
.deck-controls button:hover{background:rgba(255,255,255,.18);}
.deck-controls .count{min-width:70px;text-align:center;font-variant-numeric:tabular-nums;}
.toast{position:fixed;left:50%;top:26px;transform:translateX(-50%);z-index:1002;padding:10px 18px;border-radius:12px;
  background:rgba(20,20,24,.82);color:#fff;font:500 15px/1.4 system-ui,"Microsoft JhengHei",sans-serif;
  transition:opacity .6s ease;pointer-events:none;}
.toast.gone{opacity:0;}
body.editing .tx{outline:2px dashed rgba(255,170,0,.65);outline-offset:-2px;cursor:text;}
body.editing .tx:focus{outline:3px solid #ffaa00;}
@media print{.progress,.toast{display:none!important;}}
"""

PAGE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="generator" content="Magic Tool（網頁簡報，做法參考 frontend-slides，MIT License）">
<meta name="author" content="{author}">
<title>{title}</title>
<!-- 字型：Google Fonts / Fontshare（沒有網路時會用電腦裡的字型） -->
{fonts}
<style>
/* ===========================================
   這份簡報用的版面：1920×1080 的舞台整個縮放；改顏色、字型在下面「風格」那一段
   =========================================== */
* {{ box-sizing: border-box; }}
:root {{ --stage-bg: {stage_bg}; }}
{base}
{common}
/* === 風格 === */
{theme_css}
""" + CHROME_CSS.replace("{", "{{").replace("}", "}}") + """
</style>
</head>
<body>
<div class="progress" id="progress"></div>
<div class="deck-viewport">
<main class="deck-stage" id="deckStage">
{slides}
</main>
</div>
<nav class="deck-controls" id="controls" aria-label="簡報控制">
  <button id="prev" title="上一頁（←）" aria-label="上一頁">‹</button>
  <span class="count" id="count">1 / {n}</span>
  <button id="next" title="下一頁（→）" aria-label="下一頁">›</button>
  <button id="full" title="全螢幕（F）" aria-label="全螢幕">⛶</button>
  <button id="edit" title="直接改字（E）；Ctrl+S 存成新檔" aria-label="編輯">✎</button>
</nav>
<div class="toast" id="toast">← → 翻頁　F 全螢幕　E 直接改字　Ctrl+P 存成 PDF</div>
<script id="media" type="application/json">{media}</script>
<script>
const DECK_ID = "{deck_id}";
{js}
</script>
</body>
</html>
"""

DECK_JS = r"""
/* ===========================================
   簡報控制：縮放舞台、翻頁（鍵盤 / 滾輪 / 滑動）、全螢幕、直接改字、文字太長自動縮小
   =========================================== */
(function () {
  // 圖片（同一張只存一次）
  try {
    const media = JSON.parse(document.getElementById('media').textContent || '{}');
    document.querySelectorAll('img[data-src]').forEach(img => { img.src = media[img.dataset.src] || ''; });
  } catch (e) {}

  class SlidePresentation {
    constructor() {
      this.slides = Array.from(document.querySelectorAll('.slide'));
      this.stage = document.getElementById('deckStage');
      this.cur = 0;
      this.editing = false;
      this.setupStageScale();
      this.setupKeyboardNav();
      this.setupTouchNav();
      this.setupWheelNav();
      this.setupControls();
      const h = parseInt((location.hash || '').replace('#', ''), 10);
      this.showSlide(isNaN(h) ? 0 : h - 1, true);
    }
    setupStageScale() {
      const scale = () => {
        const f = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
        const x = (window.innerWidth - 1920 * f) / 2, y = (window.innerHeight - 1080 * f) / 2;
        this.stage.style.transform = `translate(${x}px, ${y}px) scale(${f})`;
      };
      scale();
      window.addEventListener('resize', scale);
    }
    setupKeyboardNav() {
      document.addEventListener('keydown', e => {
        if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'S')) { e.preventDefault(); saveCopy(); return; }
        if (this.editing && e.target.isContentEditable) { if (e.key === 'Escape') this.toggleEdit(); return; }
        const k = e.key;
        if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'].includes(k)) { e.preventDefault(); this.go(1); }
        else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].includes(k)) { e.preventDefault(); this.go(-1); }
        else if (k === 'Home') this.showSlide(0);
        else if (k === 'End') this.showSlide(this.slides.length - 1);
        else if (k === 'f' || k === 'F') this.toggleFull();
        else if (k === 'e' || k === 'E') this.toggleEdit();
      });
    }
    setupTouchNav() {
      let sx = null, sy = null;
      document.addEventListener('touchstart', e => { sx = e.touches[0].clientX; sy = e.touches[0].clientY; }, { passive: true });
      document.addEventListener('touchend', e => {
        if (sx === null || this.editing) return;
        const dx = e.changedTouches[0].clientX - sx, dy = e.changedTouches[0].clientY - sy;
        if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy)) this.go(dx < 0 ? 1 : -1);
        sx = sy = null;
      }, { passive: true });
    }
    setupWheelNav() {
      let lock = 0;
      document.addEventListener('wheel', e => {
        if (this.editing) return;
        const now = Date.now();
        if (now - lock < 650 || Math.abs(e.deltaY) < 24) return;
        lock = now;
        this.go(e.deltaY > 0 ? 1 : -1);
      }, { passive: true });
    }
    setupControls() {
      const c = document.getElementById('controls');
      document.getElementById('prev').onclick = () => this.go(-1);
      document.getElementById('next').onclick = () => this.go(1);
      document.getElementById('full').onclick = () => this.toggleFull();
      document.getElementById('edit').onclick = () => this.toggleEdit();
      let t = null;
      const wake = () => { c.classList.remove('hide'); clearTimeout(t); t = setTimeout(() => { if (!this.editing) c.classList.add('hide'); }, 2600); };
      document.addEventListener('mousemove', wake);
      wake();
      setTimeout(() => document.getElementById('toast').classList.add('gone'), 4200);
    }
    go(d) { this.showSlide(this.cur + d); }
    showSlide(i, first) {
      i = Math.max(0, Math.min(i, this.slides.length - 1));
      if (i === this.cur && !first) return;
      this.cur = i;
      this.slides.forEach((s, k) => { s.classList.toggle('active', k === i); s.classList.toggle('visible', k === i); });
      document.getElementById('count').textContent = `${i + 1} / ${this.slides.length}`;
      document.getElementById('progress').style.width = `${(i + 1) / this.slides.length * 100}%`;
      try { history.replaceState(null, '', '#' + (i + 1)); } catch (e) {}
    }
    toggleFull() {
      if (!document.fullscreenElement) (document.documentElement.requestFullscreen || function () {}).call(document.documentElement);
      else document.exitFullscreen();
    }
    toggleEdit() {
      this.editing = !this.editing;
      document.body.classList.toggle('editing', this.editing);
      document.querySelectorAll('.tx').forEach(el => { if (this.editing) el.setAttribute('contenteditable', 'true'); else el.removeAttribute('contenteditable'); });
      toast(this.editing ? '編輯模式：點文字直接改；Ctrl+S 存成新檔；E 或 Esc 離開' : '已離開編輯模式（修改會記在這台電腦的瀏覽器）');
    }
  }

  function toast(msg) {
    const t = document.getElementById('toast');
    t.textContent = msg; t.classList.remove('gone');
    clearTimeout(t._h); t._h = setTimeout(() => t.classList.add('gone'), 3600);
  }

  // 直接改字：自動記在這台電腦的瀏覽器（同一個檔案重開還在）；Ctrl+S 存成新的 HTML 檔
  const KEY = 'magic-deck:' + DECK_ID;
  const texts = Array.from(document.querySelectorAll('.tx'));
  texts.forEach((el, i) => { el.dataset.k = i; });
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || 'null');
    if (saved) { Object.keys(saved).forEach(k => { if (texts[k]) texts[k].innerHTML = saved[k]; }); setTimeout(() => toast('已套用你上次在這個檔案裡改的字'), 600); }
  } catch (e) {}
  document.addEventListener('input', e => {
    const el = e.target.closest && e.target.closest('.tx');
    if (!el) return;
    try { const s = JSON.parse(localStorage.getItem(KEY) || '{}'); s[el.dataset.k] = el.innerHTML; localStorage.setItem(KEY, JSON.stringify(s)); } catch (err) {}
  });
  function saveCopy() {
    const doc = document.documentElement.cloneNode(true);
    doc.querySelectorAll('[contenteditable]').forEach(el => el.removeAttribute('contenteditable'));
    doc.querySelectorAll('.slide').forEach(s => s.classList.remove('active', 'visible'));
    doc.querySelector('body').classList.remove('editing');
    doc.querySelectorAll('img[data-src]').forEach(img => img.setAttribute('src', ''));
    const blob = new Blob(['<!DOCTYPE html>\n' + doc.outerHTML], { type: 'text/html' });
    const a = document.createElement('a');
    const name = decodeURIComponent((location.pathname.split('/').pop() || 'slides.html')).replace(/\.html?$/i, '');
    a.href = URL.createObjectURL(blob); a.download = name + '（修改）.html'; a.click();
    toast('已存成新檔：' + a.download);
  }

  // 文字放不下時自動縮小（每一頁都檢查，不會超出框、不會疊到別的東西）
  function fit() {
    let n = 0;
    document.querySelectorAll('.tx').forEach(el => {
      const base = parseFloat(el.style.fontSize) || 16;
      let s = base, k = 0;
      while ((el.scrollHeight > el.clientHeight + 2 || el.scrollWidth > el.clientWidth + 2) && s > base * 0.55 && k < 30) {
        s *= 0.94; k++; el.style.fontSize = s.toFixed(1) + 'px';
      }
      if (k) n++;
      if (el.scrollHeight > el.clientHeight + 2) el.dataset.overflow = '1';
    });
    document.querySelectorAll('.tb').forEach(tb => {
      const base = parseFloat(tb.style.fontSize) || 16;
      let s = base, k = 0;
      while (tb.offsetTop + tb.offsetHeight > 1060 && s > base * 0.6 && k < 20) { s *= 0.94; k++; tb.style.fontSize = s.toFixed(1) + 'px'; }
      if (tb.offsetTop + tb.offsetHeight > 1080) tb.dataset.overflow = '1';
    });
    document.body.dataset.fitted = String(n);
    document.body.dataset.overflows = String(document.querySelectorAll('.el[data-overflow]').length);
  }
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(fit);
  setTimeout(fit, 2500);

  window.deck = new SlidePresentation();
})();
"""

# ---------------------------------------------------------------------------
# 風格預覽：這份簡報的前兩頁，用 3 種風格（+ 目前的 PPT 樣式）各做一份，放在同一頁比較
# ---------------------------------------------------------------------------
PREVIEW_CSS = """
*{box-sizing:border-box;}
html,body{margin:0;background:#101114;color:#ECECEF;font:15px/1.5 system-ui,-apple-system,"Segoe UI","Microsoft JhengHei",sans-serif;}
header{padding:26px 36px 8px;}
header h1{margin:0 0 4px;font-size:24px;font-weight:700;}
header p{margin:0;color:#A7A9B2;}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(560px,1fr));gap:26px;padding:22px 36px 40px;}
.card{background:#1A1B20;border-radius:16px;padding:12px;cursor:zoom-in;transition:transform .2s ease;}
.card:hover{transform:translateY(-2px);}
.card.zoom{position:fixed;inset:20px;z-index:50;cursor:zoom-out;display:flex;flex-direction:column;}
.frame{position:relative;width:100%;aspect-ratio:16/9;overflow:hidden;border-radius:10px;background:#000;}
.card.zoom .frame{flex:1;aspect-ratio:auto;}
.stage{position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:0 0;overflow:hidden;}
.stage .slide{position:absolute;inset:0;width:1920px;height:1080px;overflow:hidden;visibility:hidden;opacity:0;}
.stage .slide.active,.stage .slide.visible{visibility:visible;opacity:1;z-index:1;}
.cap{display:flex;align-items:baseline;gap:10px;padding:12px 6px 4px;}
.cap b{font-size:20px;}
.cap .letter{display:inline-grid;place-items:center;min-width:30px;height:30px;padding:0 8px;border-radius:999px;background:#ECECEF;color:#101114;font-weight:800;white-space:nowrap;}
.cap .chip{font-size:12px;padding:2px 8px;border-radius:999px;background:#2A2C33;color:#C9CBD3;}
.vibe{padding:0 6px 6px;color:#A7A9B2;}
.dots{display:flex;gap:6px;padding:8px 6px 0;}
.dots span{width:8px;height:8px;border-radius:50%;background:#3A3C44;}
.dots span.on{background:#ECECEF;}
"""

PREVIEW_JS = r"""
(function () {
  const cards = Array.from(document.querySelectorAll('.card'));
  function scale() {
    cards.forEach(c => {
      const f = c.querySelector('.frame'), st = c.querySelector('.stage');
      const k = Math.min(f.clientWidth / 1920, f.clientHeight / 1080);
      st.style.transform = `translate(${(f.clientWidth - 1920 * k) / 2}px, ${(f.clientHeight - 1080 * k) / 2}px) scale(${k})`;
    });
  }
  function show(c, i) {
    const ss = Array.from(c.querySelectorAll('.slide'));
    c._i = (i + ss.length) % ss.length;
    ss.forEach((s, k) => { s.classList.toggle('active', k === c._i); s.classList.toggle('visible', k === c._i); });
    c.querySelectorAll('.dots span').forEach((d, k) => d.classList.toggle('on', k === c._i));
  }
  cards.forEach(c => { show(c, 0); c.addEventListener('click', () => { c.classList.toggle('zoom'); scale(); }); });
  window.addEventListener('resize', scale); scale();
  setInterval(() => cards.forEach(c => { if (!c.classList.contains('zoom')) show(c, (c._i || 0) + 1); }), 4200);
  document.addEventListener('keydown', e => {
    const z = document.querySelector('.card.zoom');
    if (!z) return;
    if (e.key === 'ArrowRight' || e.key === ' ') show(z, z._i + 1);
    if (e.key === 'ArrowLeft') show(z, z._i - 1);
    if (e.key === 'Escape') { z.classList.remove('zoom'); scale(); }
  });
  // 文字太長自動縮小（和整份簡報一樣）
  const fit = () => document.querySelectorAll('.tx').forEach(el => {
    const base = parseFloat(el.style.fontSize) || 16; let s = base, k = 0;
    while ((el.scrollHeight > el.clientHeight + 2 || el.scrollWidth > el.clientWidth + 2) && s > base * 0.55 && k < 30) { s *= 0.94; k++; el.style.fontSize = s.toFixed(1) + 'px'; }
  });
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(fit);
})();
"""


def preview_page(deck, choices, path, only=(0, 1), title="選一種風格"):
    """choices = [(代號, 風格)]，例如 [("A", "swiss"), ("B", "notebook"), ("C", "botanical"), ("PPT", "ppt")]。"""
    only = [i for i in only if i < len(deck.slides)] or [0]
    cards, css = [], []
    for letter, key in choices:
        t = THEMES[key]
        scope = f".th-{key}"
        css.append(theme_css(key, scope))
        slides = "\n".join(deck.render_slides(key, only=set(only), media_inline=True))
        lab = "目前" if letter.upper() == "PPT" else letter
        dots = "".join("<span></span>" for _ in only)
        cards.append(f'<div class="card" data-theme="{key}"><div class="frame"><div class="stage deck th-{key}">{slides}'
                     f'</div></div><div class="dots">{dots}</div><div class="cap"><span class="letter">{_esc(lab)}</span>'
                     f'<b>{_esc(t["name"])}</b><span class="chip">{"深色" if t["dark"] else "淺色"}</span></div>'
                     f'<div class="vibe">{_esc(t["vibe"])}</div></div>')
    page = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_esc(title)}</title>
{font_links([k for _, k in choices])}
<style>
{PREVIEW_CSS}
{COMMON_CSS}
{"".join(css)}
</style>
</head>
<body>
<header><h1>{_esc(title)}</h1>
<p>每一張都是你這份簡報的封面和第二頁（每 4 秒換一頁，看得到動畫）；點一下放大，← → 換頁，Esc 縮回。
選好後回到 Magic Tool 的匯出視窗，選 A / B / C 或「目前的 PPT 樣式」，再按「做整份網頁簡報」。</p></header>
<div class="grid">
{"".join(cards)}
</div>
<script>{PREVIEW_JS}</script>
</body>
</html>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    return path
