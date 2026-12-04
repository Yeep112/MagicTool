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
                           palette=json.dumps(palette_colors(theme), ensure_ascii=False),
                           deck_id=deck_id, js=DECK_JS, editor=EDITOR_HTML, author=html.escape(self.author or ""))

    def save(self, path, theme="ppt"):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.html(theme))
        return path


def palette_colors(theme):
    """編輯時的顏色選單：這個風格的標題、內文、次要、強調色、卡片（只取實色）。"""
    c = THEMES[theme]["c"]
    out = {}
    for role in ("dk", "tx", "mu", "a1", "a2", "a3", "a4", "a5", "card", "surf", "on"):
        v = c.get(role)
        if _is_hex(v) and v.upper() not in (x.upper() for x in out.values()):
            out[role] = v
    for extra, v in (("white", "#FFFFFF"), ("black", "#000000")):
        if v not in (x.upper() for x in out.values()):
            out[extra] = v
    return out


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
    return (f'<div class="{" ".join(cls)}" data-fs="{size * PT:.1f}" style="{";".join(st)};--d:{d}">'
            f'{"".join(paras)}</div>')


def _render_line(it, pal, d):
    x1, y1, x2, y2 = (v * PX for v in (it["x1"], it["y1"], it["x2"], it["y2"]))
    sw = max(1.0, it["width"] * PT)
    pad = sw + 2
    left, top = min(x1, x2) - pad, min(y1, y2) - pad
    w, h = abs(x2 - x1) + 2 * pad, abs(y2 - y1) + 2 * pad
    dash = f' stroke-dasharray="{sw * 4:.0f} {sw * 3:.0f}"' if it["dash"] else ""
    return (f'<svg class="el ln r" style="left:{left:.1f}px;top:{top:.1f}px;width:{w:.1f}px;height:{h:.1f}px;--d:{d}" '
            f'viewBox="0 0 {w:.1f} {h:.1f}" preserveAspectRatio="none"><line x1="{x1 - left:.1f}" y1="{y1 - top:.1f}" '
            f'x2="{x2 - left:.1f}" y2="{y2 - top:.1f}" stroke="{pal.line(it["color"])}" stroke-width="{sw:.1f}"{dash} '
            f'stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg>')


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
.toast{position:fixed;left:50%;top:calc(var(--edtop,0px) + 26px);transform:translateX(-50%);z-index:1200;padding:10px 18px;
  border-radius:12px;background:rgba(20,20,24,.86);color:#fff;font:500 15px/1.5 system-ui,"Microsoft JhengHei",sans-serif;
  transition:opacity .6s ease;pointer-events:none;max-width:min(90vw,760px);text-align:center;}
.toast.gone{opacity:0;}
@media print{.progress,.toast{display:none!important;}}
"""

# 編輯模式（按 E 或 ✎）：工具列、左邊的頁面縮圖、選取框；播放時全部藏起來，列印時也不印
EDITOR_CSS = """
.ed-bar,.ed-side,.ed-pop,.ed-help{display:none;}
.ed-ui{font:500 13px/1.2 system-ui,-apple-system,"Segoe UI","Microsoft JhengHei","PingFang TC",sans-serif;color:#fff;}
body.editing .ed-bar{display:flex;position:fixed;left:0;right:0;top:0;z-index:1100;flex-wrap:wrap;gap:4px 8px;
  align-items:center;padding:6px 10px;background:#1f2128;box-shadow:0 2px 12px rgba(0,0,0,.4);}
.ed-grp{display:flex;flex-wrap:wrap;gap:2px;align-items:center;}
.ed-grp+.ed-grp{border-left:1px solid rgba(255,255,255,.16);padding-left:8px;}
.ed-ui button{all:unset;display:inline-block;box-sizing:border-box;cursor:pointer;padding:7px 9px;border-radius:7px;white-space:nowrap;
  line-height:1.1;color:#fff;}
.ed-ui button:hover{background:rgba(255,255,255,.14);}
.ed-ui button:focus-visible{outline:2px solid #ffaa00;}
.ed-ui button[disabled]{opacity:.35;cursor:default;background:none;}
.ed-ui button.primary{background:#ffaa00;color:#1b1b1b;font-weight:700;}
.ed-ui button.primary:hover{background:#ffbb33;}
.ed-sp{flex:1 1 0;}
.ed-msg{color:#cfd3dc;font-size:12px;padding:6px 10px;border-top:1px solid rgba(255,255,255,.1);min-height:28px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:none;}
.ed-msg.dirty{color:#ffcc66;}
body.editing .ed-side{display:flex;flex-direction:column;position:fixed;left:0;top:var(--edtop,48px);bottom:0;width:212px;
  z-index:1090;background:#2a2d36;box-shadow:2px 0 10px rgba(0,0,0,.3);}
.ed-side-btns{display:flex;flex-wrap:wrap;gap:2px;padding:8px 8px 4px;border-bottom:1px solid rgba(255,255,255,.1);}
.ed-thumbs{list-style:none;margin:0;padding:10px 8px 20px;overflow-y:auto;flex:1 1 auto;}
.ed-thumbs li{display:flex;gap:6px;align-items:flex-start;margin:0 0 10px;cursor:pointer;border-radius:6px;padding:2px;}
.ed-thumbs li.drop-t{box-shadow:0 -3px 0 #ffaa00;}
.ed-thumbs li.drop-b{box-shadow:0 3px 0 #ffaa00;}
.ed-n{width:20px;text-align:right;font-size:12px;color:#aab;padding-top:2px;flex:none;}
.ed-th{position:relative;width:160px;height:90px;overflow:hidden;border-radius:4px;background:#fff;flex:none;
  outline:2px solid rgba(255,255,255,.12);}
.ed-thumbs li.cur .ed-th{outline:3px solid #ffaa00;}
.ed-th .slide{position:absolute!important;left:0;top:0;transform:scale(.0833333);transform-origin:0 0;visibility:visible!important;
  opacity:1!important;pointer-events:none!important;transition:none!important;}
.ed-th .slide .r{animation:none!important;opacity:1!important;transform:none!important;filter:none!important;}
body.editing .deck-viewport{background:#454852;}
body.editing .deck-controls{display:none!important;}
body.editing #deckStage{box-shadow:0 8px 34px rgba(0,0,0,.5);user-select:none;-webkit-user-select:none;overflow:visible;}
body.editing #deckStage .slide{transition:none!important;}
body.editing #deckStage .r{animation:none!important;opacity:1!important;transform:none!important;filter:none!important;}
body.editing #deckStage .slide.active>.el{cursor:move;}
body.editing #deckStage img{-webkit-user-drag:none;}
body.editing #deckStage [contenteditable]{user-select:text;-webkit-user-select:text;cursor:text;
  outline:3px solid #ffaa00!important;outline-offset:-1px;}
body.editing #deckStage .tx[data-overflow]{outline:2px dashed #e5484d;outline-offset:-2px;}
.ed-layer{position:absolute;inset:0;z-index:50;pointer-events:none;}
.ed-box{position:absolute;outline:calc(2px / var(--edf,1)) solid #1e90ff;pointer-events:none;}
.ed-h{position:absolute;width:calc(14px / var(--edf,1));height:calc(14px / var(--edf,1));
  margin:calc(-7px / var(--edf,1)) 0 0 calc(-7px / var(--edf,1));background:#fff;box-sizing:border-box;
  border:calc(2px / var(--edf,1)) solid #1e90ff;border-radius:calc(3px / var(--edf,1));pointer-events:auto;}
.ed-h[data-h=nw],.ed-h[data-h=se]{cursor:nwse-resize;}
.ed-h[data-h=ne],.ed-h[data-h=sw]{cursor:nesw-resize;}
.ed-h[data-h=n],.ed-h[data-h=s]{cursor:ns-resize;}
.ed-h[data-h=e],.ed-h[data-h=w]{cursor:ew-resize;}
.ed-guide{position:absolute;background:#ff3d7f;pointer-events:none;}
.ed-guide.v{width:calc(1.5px / var(--edf,1));top:0;height:1080px;}
.ed-guide.h{height:calc(1.5px / var(--edf,1));left:0;width:1920px;}
.ed-marq{position:absolute;border:calc(1.5px / var(--edf,1)) dashed #1e90ff;background:rgba(30,144,255,.08);}
.ed-guide.page{background:#ffaa00;}
.ed-grid{position:absolute;left:0;top:0;width:1920px;height:1080px;pointer-events:none;display:none;
  background-image:linear-gradient(to right,rgba(30,144,255,.28) calc(1px / var(--edf,1)),transparent calc(1px / var(--edf,1))),
    linear-gradient(to bottom,rgba(30,144,255,.28) calc(1px / var(--edf,1)),transparent calc(1px / var(--edf,1)));}
.ed-margin{position:absolute;left:96px;top:96px;width:1728px;height:888px;pointer-events:none;display:none;
  outline:calc(1.5px / var(--edf,1)) dashed rgba(255,170,0,.75);}
.ed-gap{position:absolute;pointer-events:none;background:#ff3d7f;}
.ed-gap.h{height:calc(2px / var(--edf,1));}
.ed-gap.v{width:calc(2px / var(--edf,1));}
.ed-tag{position:absolute;pointer-events:none;transform:translate(-50%,-50%);background:#ff3d7f;color:#fff;white-space:nowrap;
  font:600 calc(12px / var(--edf,1))/1.3 system-ui,"Microsoft JhengHei",sans-serif;padding:calc(1px / var(--edf,1)) calc(5px / var(--edf,1));
  border-radius:calc(4px / var(--edf,1));}
.ed-lay.open{width:330px;}
.ed-lay h4{margin:2px 0 6px;font-size:12px;font-weight:600;color:#aab;}
.ed-lay .ed-pop-row+h4{margin-top:10px;}
.ed-lay label{display:inline-flex;gap:5px;align-items:center;cursor:pointer;padding:3px 4px;}
.ed-lay select{background:#2a2d36;color:#fff;border:1px solid rgba(255,255,255,.25);border-radius:6px;padding:3px 6px;font:inherit;}
.ed-pop.open{display:block;position:fixed;z-index:1150;background:#1f2128;border-radius:10px;padding:10px;
  box-shadow:0 8px 28px rgba(0,0,0,.45);width:236px;}
.ed-sw{display:grid;grid-template-columns:repeat(7,26px);gap:6px;margin-bottom:8px;}
.ed-sw button{width:26px;height:26px;padding:0;border-radius:6px;border:1px solid rgba(255,255,255,.35);}
.ed-pop-row{display:flex;gap:6px;align-items:center;flex-wrap:wrap;}
.ed-pop-row input[type=color]{width:38px;height:26px;border:0;padding:0;background:none;cursor:pointer;}
.ed-help.open{display:block;position:fixed;right:14px;top:calc(var(--edtop,48px) + 10px);z-index:1150;width:min(420px,92vw);
  max-height:calc(100vh - var(--edtop,48px) - 30px);overflow:auto;background:#1f2128;border-radius:12px;padding:14px 18px;
  box-shadow:0 8px 28px rgba(0,0,0,.45);}
.ed-help h3{margin:0 0 8px;font-size:15px;}
.ed-help table{border-collapse:collapse;width:100%;}
.ed-help td{padding:4px 6px;vertical-align:top;border-top:1px solid rgba(255,255,255,.08);}
.ed-help td:first-child{white-space:nowrap;color:#ffcc66;}
@media (max-width:900px){body.editing .ed-side{width:150px;}.ed-th{width:112px;height:63px;}
  .ed-th .slide{transform:scale(.0583333);}.ed-n{width:14px;}}
@media print{.ed-bar,.ed-side,.ed-layer,.ed-pop,.ed-help{display:none!important;}}
"""

EDITOR_HTML = """<div class="ed-bar ed-ui" id="edBar" role="toolbar" aria-label="編輯工具列">
  <div class="ed-grp">
    <button type="button" data-act="undo" title="復原（Ctrl+Z）">↶ 復原</button>
    <button type="button" data-act="redo" title="重做（Ctrl+Y）">↷</button>
  </div>
  <div class="ed-grp">
    <button type="button" data-act="addText" title="新增文字框（也可以直接貼上文字）">＋文字</button>
    <button type="button" data-act="addBox" title="新增色塊（可以在上面打字）">＋色塊</button>
    <button type="button" data-act="addImage" title="新增圖片（也可以 Ctrl+V 貼上，或把圖檔拖進來）">＋圖片</button>
  </div>
  <div class="ed-grp">
    <button type="button" data-act="bold" title="粗體（Ctrl+B）"><b>B</b></button>
    <button type="button" data-act="italic" title="斜體（Ctrl+I）"><i>I</i></button>
    <button type="button" data-act="smaller" title="字小一點">A−</button>
    <button type="button" data-act="bigger" title="字大一點">A＋</button>
    <button type="button" data-act="color" title="文字顏色">字色 ▾</button>
    <button type="button" data-act="fill" title="底色">底色 ▾</button>
    <button type="button" data-act="alignL" title="靠左">⇤</button>
    <button type="button" data-act="alignC" title="置中">≡</button>
    <button type="button" data-act="alignR" title="靠右">⇥</button>
  </div>
  <div class="ed-grp">
    <button type="button" data-act="front" title="移到最上面（上層）">⇡</button>
    <button type="button" data-act="back" title="移到最下面（下層）">⇣</button>
    <button type="button" data-act="layout" title="對齊、等距排列、格線、吸附（G = 格線開 / 關）">▦ 對齊 ▾</button>
    <button type="button" data-act="dup" title="複製一份（Ctrl+D）">⧉ 複製</button>
    <button type="button" data-act="del" title="刪除（Delete）">🗑 刪除</button>
  </div>
  <div class="ed-sp"></div>
  <div class="ed-grp">
    <button type="button" data-act="help" title="怎麼用（快速鍵）">？</button>
    <button type="button" data-act="reset" title="丟掉在瀏覽器裡記住的修改，回到這個檔案原本的樣子">↺ 原本</button>
    <button type="button" data-act="saveAs" title="另存新檔（Ctrl+Shift+S）">另存</button>
    <button type="button" class="primary" data-act="save" title="存檔（Ctrl+S）">💾 存檔</button>
    <button type="button" data-act="done" title="離開編輯，回到播放（Esc）">✓ 完成</button>
  </div>
</div>
<aside class="ed-side ed-ui" id="edSide" aria-label="頁面">
  <div class="ed-side-btns">
    <button type="button" data-act="newSlide" title="在這一頁後面加一頁">＋ 新頁</button>
    <button type="button" data-act="dupSlide" title="複製這一頁">⧉</button>
    <button type="button" data-act="upSlide" title="這一頁往前移">▲</button>
    <button type="button" data-act="downSlide" title="這一頁往後移">▼</button>
    <button type="button" data-act="delSlide" title="刪掉這一頁">🗑</button>
  </div>
  <ol class="ed-thumbs" id="edThumbs"></ol>
  <div class="ed-msg" id="edMsg"></div>
</aside>
<div class="ed-pop ed-ui" id="edPop">
  <div class="ed-sw" id="edSw"></div>
  <div class="ed-pop-row">
    <span>自訂</span><input type="color" id="edPick" value="#5b4fcf" aria-label="自訂顏色">
    <button type="button" data-act="popNone" id="edNone">無底色</button>
  </div>
</div>
<div class="ed-pop ed-lay ed-ui" id="edLay">
  <h4>對齊（選一個 = 對齊頁面；選兩個以上 = 對齊彼此）</h4>
  <div class="ed-pop-row">
    <button type="button" data-act="layL" title="靠左對齊">⇤ 左</button>
    <button type="button" data-act="layHC" title="左右置中">⇹ 置中</button>
    <button type="button" data-act="layR" title="靠右對齊">⇥ 右</button>
    <button type="button" data-act="layT" title="靠上對齊">⤒ 上</button>
    <button type="button" data-act="layVC" title="上下置中">⇳ 中間</button>
    <button type="button" data-act="layB" title="靠下對齊">⤓ 下</button>
  </div>
  <h4>等距排列（選三個以上）</h4>
  <div class="ed-pop-row">
    <button type="button" data-act="disH" title="左右間距一樣">↔ 左右等距</button>
    <button type="button" data-act="disV" title="上下間距一樣">↕ 上下等距</button>
  </div>
  <h4>一樣大（選兩個以上；以第一個選的為準，圖片保持比例）</h4>
  <div class="ed-pop-row">
    <button type="button" data-act="sameW" title="寬度都和第一個選的一樣">⟷ 同寬</button>
    <button type="button" data-act="sameH" title="高度都和第一個選的一樣">↕ 同高</button>
    <button type="button" data-act="sameWH" title="寬、高都和第一個選的一樣（圖片：放進一樣大的框、保持比例）">▣ 同大小</button>
  </div>
  <h4>格線、吸附</h4>
  <div class="ed-pop-row">
    <label title="拖曳、拉大小時對齊別的東西、頁面中線、安全邊界（按住 Alt 暫時不吸附）"><input type="checkbox" id="edSnap"> 吸附對齊</label>
    <label title="頁面四周 96 px 的虛線：文字、圖片放在裡面投影時不會被切到"><input type="checkbox" id="edMargin"> 安全邊界</label>
  </div>
  <div class="ed-pop-row">
    <span>格線</span>
    <select id="edGrid" aria-label="格線間距">
      <option value="0">關</option><option value="20">20 px</option><option value="40">40 px</option><option value="80">80 px</option>
    </select>
    <label title="移動、拉大小時對齊到格線"><input type="checkbox" id="edGridSnap"> 對齊格線</label>
  </div>
</div>
<div class="ed-help ed-ui" id="edHelp">
  <h3>編輯簡報</h3>
  <table>
    <tr><td>點一下</td><td>選取；Shift+點 多選；在空白處拖一個框 = 框起來的都選</td></tr>
    <tr><td>拖曳</td><td>移動（會吸附別的東西的邊和中線、頁面中線、安全邊界，粉紅線 = 對齊、粉紅標籤 = 間距一樣；按住 Alt 不吸附）</td></tr>
    <tr><td>拉角落</td><td>調整大小（邊也會吸附；和別的東西一樣寬 / 高時會標「同寬」；圖片保持比例，按住 Shift 不保持）</td></tr>
    <tr><td>▦ 對齊</td><td>靠左 / 置中 / 靠右 / 上 / 中 / 下、左右或上下等距、同寬 / 同高 / 同大小（以第一個選的為準）；格線（20 / 40 / 80 px）、安全邊界、吸附開關</td></tr>
    <tr><td>G</td><td>格線開 / 關</td></tr>
    <tr><td>按兩下</td><td>文字：直接改字；表格：改那一格；圖片：換一張</td></tr>
    <tr><td>Alt+點</td><td>選到被蓋住的那一個（例如文字下面的卡片）</td></tr>
    <tr><td>方向鍵</td><td>微調位置（Shift = 一次多一點）；沒有選東西時 = 換頁</td></tr>
    <tr><td>Ctrl+C / X / V</td><td>複製 / 剪下 / 貼上（可以貼到別頁；也可以貼上截圖、文字）</td></tr>
    <tr><td>Ctrl+D</td><td>複製一份</td></tr>
    <tr><td>Delete</td><td>刪除</td></tr>
    <tr><td>Ctrl+Z / Ctrl+Y</td><td>復原 / 重做</td></tr>
    <tr><td>Ctrl+S</td><td>存檔（第一次會問要存在哪裡；選原來的檔案就會蓋過去）</td></tr>
    <tr><td>左邊縮圖</td><td>點一下換頁；拖曳排順序；上面的按鈕加頁、複製、刪頁</td></tr>
    <tr><td>Esc</td><td>取消選取；再按一次回到播放</td></tr>
  </table>
  <p style="margin:10px 0 0;color:#aab">修改會自動記在這台電腦的瀏覽器（重開還在）；要給別人、換電腦用，記得按 💾 存檔。</p>
</div>
<input type="file" id="edFile" accept="image/*" multiple hidden>"""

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
""" + (CHROME_CSS + EDITOR_CSS).replace("{", "{{").replace("}", "}}") + """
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
  <button id="edit" title="編輯（E）：拖曳、縮放、改字、加圖、加頁；Ctrl+S 存檔" aria-label="編輯">✎</button>
</nav>
{editor}
<div class="toast" id="toast">← → 翻頁　F 全螢幕　E 編輯（拖曳、改字、加圖、加頁）　Ctrl+P 存成 PDF</div>
<script id="media" type="application/json">{media}</script>
<script id="palette" type="application/json">{palette}</script>
<script>
const DECK_ID = "{deck_id}";
{js}
</script>
</body>
</html>
"""

DECK_JS = r"""
/* ===========================================
   簡報：縮放舞台、翻頁（鍵盤 / 滾輪 / 滑動）、全螢幕、文字太長自動縮小
   編輯（E）：選取、拖曳、縮放、對齊線、改字、加文字 / 色塊 / 圖片、複製貼上、復原重做、
             加頁 / 複製頁 / 刪頁 / 排順序、自動記在瀏覽器、存成檔案
   =========================================== */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const stage = $('deckStage');
  let deck = null;
  let MEDIA = {};
  try { MEDIA = JSON.parse($('media').textContent || '{}'); } catch (e) {}
  let PALETTE = {};
  try { PALETTE = JSON.parse(($('palette') || {}).textContent || '{}'); } catch (e) {}
  let deckId = DECK_ID;
  const keyOf = id => 'magic-deck2:' + id;
  const slidesOf = () => Array.from(stage.children).filter(n => n.classList && n.classList.contains('slide'));
  const elsOf = sl => Array.from(sl.children).filter(n => n.classList && n.classList.contains('el'));
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  // 圖片（同一張只存一次）：<img data-src="m3"> → MEDIA.m3
  function hydrate(root) {
    (root || stage).querySelectorAll('img[data-src]').forEach(img => {
      const u = MEDIA[img.dataset.src];
      if (u && img.getAttribute('src') !== u) img.src = u;
    });
  }

  // 上次在這個檔案裡改過的內容（自動記在瀏覽器）
  function restore() {
    try {
      const saved = JSON.parse(localStorage.getItem(keyOf(deckId)) || 'null');
      if (saved && saved.html) { Object.assign(MEDIA, saved.media || {}); stage.innerHTML = saved.html; return 2; }
    } catch (e) {}
    try {                                   // 舊版只記文字
      const old = JSON.parse(localStorage.getItem('magic-deck:' + deckId) || 'null');
      if (old) { const tx = stage.querySelectorAll('.tx'); Object.keys(old).forEach(k => { if (tx[k]) tx[k].innerHTML = old[k]; }); return 1; }
    } catch (e) {}
    return 0;
  }
  const restored = restore();
  hydrate();

  // 文字放不下時自動縮小（從原本的字級 data-fs 開始縮，不會越縮越小）
  function refit(el) {
    const base = parseFloat(el.dataset.fs) || parseFloat(el.style.fontSize) || 16;
    el.dataset.fs = String(base);
    let s = base, k = 0;
    el.style.fontSize = s.toFixed(1) + 'px';
    while ((el.scrollHeight > el.clientHeight + 2 || el.scrollWidth > el.clientWidth + 2) && s > base * 0.55 && k < 30) {
      s *= 0.94; k++; el.style.fontSize = s.toFixed(1) + 'px';
    }
    if (el.scrollHeight > el.clientHeight + 2) el.dataset.overflow = '1'; else delete el.dataset.overflow;
    return k > 0;
  }
  function fitTable(tb) {
    const base = parseFloat(tb.dataset.fs) || parseFloat(tb.style.fontSize) || 16;
    tb.dataset.fs = String(base);
    let s = base, k = 0;
    tb.style.fontSize = s.toFixed(1) + 'px';
    while (tb.offsetTop + tb.offsetHeight > 1060 && s > base * 0.6 && k < 20) { s *= 0.94; k++; tb.style.fontSize = s.toFixed(1) + 'px'; }
    if (tb.offsetTop + tb.offsetHeight > 1080) tb.dataset.overflow = '1'; else delete tb.dataset.overflow;
  }
  function fit() {
    let n = 0;
    stage.querySelectorAll('.tx').forEach(el => { if (!el.isContentEditable && refit(el)) n++; });
    stage.querySelectorAll('.tb').forEach(fitTable);
    document.body.dataset.fitted = String(n);
    document.body.dataset.overflows = String(stage.querySelectorAll('.el[data-overflow]').length);
  }

  function toast(msg, ms) {
    const t = $('toast');
    t.textContent = msg; t.classList.remove('gone');
    clearTimeout(t._h); t._h = setTimeout(() => t.classList.add('gone'), ms || 3600);
  }

  class SlidePresentation {
    constructor() {
      this.stage = stage;
      this.cur = 0;
      this.editing = false;
      this.refresh();
      this.setupStageScale();
      this.setupKeyboardNav();
      this.setupTouchNav();
      this.setupWheelNav();
      this.setupControls();
      const h = parseInt((location.hash || '').replace('#', ''), 10);
      this.showSlide(isNaN(h) ? 0 : h - 1, true);
    }
    refresh() { this.slides = slidesOf(); }
    scale() {
      const ed = document.body.classList.contains('editing');
      const top = ed ? $('edBar').offsetHeight : 0, left = ed ? $('edSide').offsetWidth : 0, pad = ed ? 18 : 0;
      const W = Math.max(50, window.innerWidth - left - 2 * pad), H = Math.max(50, window.innerHeight - top - 2 * pad);
      const f = Math.max(0.02, Math.min(W / 1920, H / 1080));
      const x = left + pad + (W - 1920 * f) / 2, y = top + pad + (H - 1080 * f) / 2;
      this.stage.style.transform = `translate(${x}px, ${y}px) scale(${f})`;
      this.f = f; this.ox = x; this.oy = y;
      document.documentElement.style.setProperty('--edf', String(f));
      document.documentElement.style.setProperty('--edtop', top + 'px');
    }
    setupStageScale() {
      this.scale();
      window.addEventListener('resize', () => { this.scale(); if (ED.on) drawSel(); });
      if (window.ResizeObserver) new ResizeObserver(() => { if (ED.on) this.scale(); }).observe($('edBar'));   // 工具列換行時
    }
    setupKeyboardNav() {
      document.addEventListener('keydown', e => {
        const mod = e.ctrlKey || e.metaKey;
        if (mod && (e.key === 's' || e.key === 'S')) { e.preventDefault(); saveFile(e.shiftKey); return; }
        if (ED.on) { edKey(e); return; }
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
      const c = $('controls');
      $('prev').onclick = () => this.go(-1);
      $('next').onclick = () => this.go(1);
      $('full').onclick = () => this.toggleFull();
      $('edit').onclick = () => this.toggleEdit();
      let t = null;
      const wake = () => { c.classList.remove('hide'); clearTimeout(t); t = setTimeout(() => c.classList.add('hide'), 2600); };
      document.addEventListener('mousemove', () => { if (!this.editing) wake(); });
      wake();
      setTimeout(() => $('toast').classList.add('gone'), 4200);
    }
    go(d) { this.showSlide(this.cur + d); }
    showSlide(i, first) {
      this.refresh();
      i = Math.max(0, Math.min(i, this.slides.length - 1));
      if (i === this.cur && !first) return;
      if (ED.on && i !== this.cur) { stopText(); select([]); }
      this.cur = i;
      this.slides.forEach((s, k) => { s.classList.toggle('active', k === i); s.classList.toggle('visible', k === i); });
      $('count').textContent = `${i + 1} / ${this.slides.length}`;
      $('progress').style.width = `${(i + 1) / this.slides.length * 100}%`;
      try { history.replaceState(null, '', '#' + (i + 1)); } catch (e) {}
      if (ED.on) markThumb();
    }
    toggleFull() {
      if (!document.fullscreenElement) (document.documentElement.requestFullscreen || function () {}).call(document.documentElement);
      else document.exitFullscreen();
    }
    toggleEdit() { if (ED.on) exitEdit(); else enterEdit(); }
  }

  // =========================================================================
  // 編輯
  // =========================================================================
  const ED = { on: false, sel: [], undo: [], redo: [], last: null, typing: null, before: '', clip: null,
               handle: null, saved: true, popMode: '', range: null, replace: null, dragSlide: -1, warned: false };
  const layer = document.createElement('div');
  layer.className = 'ed-layer';
  const POS = { nw: [0, 0], n: [.5, 0], ne: [1, 0], e: [1, .5], se: [1, 1], s: [.5, 1], sw: [0, 1], w: [0, .5] };
  const HANDLES = Object.keys(POS).map(k => { const h = document.createElement('div'); h.className = 'ed-h'; h.dataset.h = k; layer.appendChild(h); return h; });
  const curSlide = () => deck.slides[deck.cur];
  const pt = e => ({ x: (e.clientX - deck.ox) / deck.f, y: (e.clientY - deck.oy) / deck.f });
  const isField = t => t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT');

  function geom(el) {
    const s = el.style;
    return { x: parseFloat(s.left) || 0, y: parseFloat(s.top) || 0,
             w: parseFloat(s.width) || el.offsetWidth, h: (el.tagName === 'TABLE' ? 0 : parseFloat(s.height)) || el.offsetHeight };
  }
  function setPos(el, x, y) { el.style.left = x.toFixed(1) + 'px'; el.style.top = y.toFixed(1) + 'px'; }
  function place(n, g) { n.style.left = g.x + 'px'; n.style.top = g.y + 'px'; n.style.width = g.w + 'px'; n.style.height = g.h + 'px'; }
  function union(gs) {
    const x = Math.min(...gs.map(g => g.x)), y = Math.min(...gs.map(g => g.y));
    return { x, y, w: Math.max(...gs.map(g => g.x + g.w)) - x, h: Math.max(...gs.map(g => g.y + g.h)) - y };
  }

  // 存成字串（復原、自動記住、存檔都用這個）：拿掉編輯用的東西，圖片只留代號
  function serialize() {
    const c = stage.cloneNode(true);
    c.querySelectorAll('.ed-layer').forEach(n => n.remove());
    c.querySelectorAll('[contenteditable]').forEach(n => n.removeAttribute('contenteditable'));
    c.querySelectorAll('img[data-src]').forEach(n => n.setAttribute('src', ''));
    c.querySelectorAll('.slide').forEach(s => s.classList.remove('active', 'visible'));
    return c.innerHTML.trim();
  }
  function load(html, keep) {
    const cur = deck.cur;
    const idx = keep ? ED.sel.map(el => elsOf(curSlide()).indexOf(el)) : [];
    stopText();
    layer.remove();
    stage.innerHTML = html;
    stage.appendChild(layer);
    hydrate();
    fit();
    deck.refresh();
    deck.cur = -1;
    deck.showSlide(Math.min(cur, deck.slides.length - 1));
    const els = elsOf(curSlide());
    select(idx.map(i => els[i]).filter(Boolean));
    buildThumbs();
  }

  function setMsg(text, dirty) {
    const m = $('edMsg');
    m.textContent = text; m.classList.toggle('dirty', !!dirty);
  }
  function commit() {
    const html = serialize();
    if (html === ED.last) return false;
    if (ED.last !== null) { ED.undo.push(ED.last); if (ED.undo.length > 80) ED.undo.shift(); }
    ED.redo = [];
    ED.last = html;
    changed(html);
    return true;
  }
  function changed(html) {
    ED.saved = false;
    setMsg('已自動記住（還沒存檔）', true);
    autosave(html);
    thumbSoon();
    updateBar();
  }
  function undo() {
    stopText();
    if (!ED.undo.length) { toast('沒有可以復原的了'); return; }
    ED.redo.push(ED.last); ED.last = ED.undo.pop(); load(ED.last, true); changed(ED.last);
  }
  function redo() {
    stopText();
    if (!ED.redo.length) { toast('沒有可以重做的了'); return; }
    ED.undo.push(ED.last); ED.last = ED.redo.pop(); load(ED.last, true); changed(ED.last);
  }

  // 自動記在瀏覽器（最多記 8 份簡報；圖片太大記不住時提醒存檔）
  let saveT = null;
  function autosave(html) {
    clearTimeout(saveT);
    saveT = setTimeout(() => {
      const media = {};
      Object.keys(MEDIA).forEach(k => { if (k[0] === 'u' && html.indexOf('"' + k + '"') >= 0) media[k] = MEDIA[k]; });
      const data = JSON.stringify({ v: 2, t: Date.now(), html, media });
      if (!put(keyOf(deckId), data)) {
        evict(1);
        if (!put(keyOf(deckId), data) && !ED.warned) {
          ED.warned = true;
          toast('這次的修改太大（多半是貼了大照片），瀏覽器記不住：記得按 💾 存檔', 6000);
        }
      }
      try {
        const idx = JSON.parse(localStorage.getItem('magic-deck2:index') || '{}');
        idx[deckId] = Date.now();
        localStorage.setItem('magic-deck2:index', JSON.stringify(idx));
        if (Object.keys(idx).length > 8) evict(8);
      } catch (e) {}
    }, 400);
  }
  function put(k, v) { try { localStorage.setItem(k, v); return true; } catch (e) { return false; } }
  function evict(keep) {
    try {
      const idx = JSON.parse(localStorage.getItem('magic-deck2:index') || '{}');
      const ids = Object.keys(idx).filter(k => k !== deckId).sort((a, b) => idx[a] - idx[b]);
      while (ids.length && Object.keys(idx).length > keep) { const k = ids.shift(); localStorage.removeItem(keyOf(k)); delete idx[k]; }
      localStorage.setItem('magic-deck2:index', JSON.stringify(idx));
    } catch (e) {}
  }

  // ---- 選取框、把手、對齊線
  function select(list) {
    ED.sel = (list || []).filter((el, i, a) => el && a.indexOf(el) === i);
    drawSel();
    updateBar();
  }
  function drawSel() {
    layer.querySelectorAll('.ed-box').forEach(n => n.remove());
    ED.sel.forEach(el => { const b = document.createElement('div'); b.className = 'ed-box'; place(b, geom(el)); layer.appendChild(b); });
    const one = ED.sel.length === 1 ? ED.sel[0] : null;
    const g = one ? geom(one) : null;
    const tableOnly = one && one.tagName === 'TABLE';
    HANDLES.forEach(h => {
      const k = h.dataset.h;
      const show = one && (!tableOnly || k === 'e' || k === 'w');
      h.style.display = show ? '' : 'none';
      if (show) { h.style.left = (g.x + g.w * POS[k][0]) + 'px'; h.style.top = (g.y + g.h * POS[k][1]) + 'px'; }
    });
  }
  // ---- 對齊格線、吸附（v0.26）：別的東西的邊 / 中線、頁面中線、安全邊界、格線、一樣的間距、一樣的寬高
  const MARGIN = 96;
  const PREF_KEY = 'magic-deck2:prefs';
  const PREF = Object.assign({ snap: true, grid: 0, gridSnap: true, margin: false, lastGrid: 40 },
    (() => { try { return JSON.parse(localStorage.getItem(PREF_KEY) || '{}'); } catch (e) { return {}; } })());
  const gridEl = document.createElement('div'); gridEl.className = 'ed-grid'; layer.insertBefore(gridEl, layer.firstChild);
  const marginEl = document.createElement('div'); marginEl.className = 'ed-margin'; layer.insertBefore(marginEl, gridEl.nextSibling);
  function setPref(k, v) {
    PREF[k] = v;
    if (k === 'grid' && v) PREF.lastGrid = v;
    try { localStorage.setItem(PREF_KEY, JSON.stringify(PREF)); } catch (e) {}
    drawGrid();
  }
  function drawGrid() {
    const g = +PREF.grid || 0;
    gridEl.style.display = g ? 'block' : 'none';
    if (g) gridEl.style.backgroundSize = g + 'px ' + g + 'px';
    marginEl.style.display = PREF.margin ? 'block' : 'none';
    const set = (id, prop, v) => { const n = $(id); if (n) n[prop] = v; };
    set('edSnap', 'checked', !!PREF.snap); set('edMargin', 'checked', !!PREF.margin);
    set('edGrid', 'value', String(g)); set('edGridSnap', 'checked', !!PREF.gridSnap);
    const gs = $('edGridSnap'); if (gs) gs.disabled = !g;
  }
  const snapOn = ev => PREF.snap && !(ev && ev.altKey);
  const gridStep = () => (PREF.grid && PREF.gridSnap ? +PREF.grid : 0);

  function guides(xs, ys) {
    layer.querySelectorAll('.ed-guide,.ed-gap,.ed-tag').forEach(n => n.remove());
    (xs || []).forEach(t => {
      const d = document.createElement('div'); d.className = 'ed-guide v' + (t.kind === 'el' ? '' : ' page');
      d.style.left = (t.v === undefined ? t : t.v) + 'px'; layer.appendChild(d);
    });
    (ys || []).forEach(t => {
      const d = document.createElement('div'); d.className = 'ed-guide h' + (t.kind === 'el' ? '' : ' page');
      d.style.top = (t.v === undefined ? t : t.v) + 'px'; layer.appendChild(d);
    });
  }
  function tag(x, y, text) {
    const d = document.createElement('div'); d.className = 'ed-tag'; d.style.left = x + 'px'; d.style.top = y + 'px';
    d.textContent = text; layer.appendChild(d);
  }
  function gapMark(axis, a, b, at) {       // axis 'h'：從 x=a 到 x=b，高度 at
    const d = document.createElement('div'); d.className = 'ed-gap ' + axis;
    if (axis === 'h') { d.style.left = a + 'px'; d.style.width = (b - a) + 'px'; d.style.top = at + 'px'; }
    else { d.style.top = a + 'px'; d.style.height = (b - a) + 'px'; d.style.left = at + 'px'; }
    layer.appendChild(d);
    if (axis === 'h') tag((a + b) / 2, at, Math.round(b - a)); else tag(at, (a + b) / 2, Math.round(b - a));
  }
  function snapTargets() {
    const xs = [], ys = [], boxes = [];
    [0, 1920].forEach(v => xs.push({ v, kind: 'page' })); xs.push({ v: 960, kind: 'page' });
    [0, 1080].forEach(v => ys.push({ v, kind: 'page' })); ys.push({ v: 540, kind: 'page' });
    if (PREF.margin) { xs.push({ v: MARGIN, kind: 'page' }, { v: 1920 - MARGIN, kind: 'page' });
                       ys.push({ v: MARGIN, kind: 'page' }, { v: 1080 - MARGIN, kind: 'page' }); }
    elsOf(curSlide()).forEach(el => {
      if (ED.sel.includes(el)) return;
      const g = geom(el);
      if (g.w < 2 || g.h < 2) return;
      boxes.push(g);
      xs.push({ v: g.x, kind: 'el' }, { v: g.x + g.w / 2, kind: 'el' }, { v: g.x + g.w, kind: 'el' });
      ys.push({ v: g.y, kind: 'el' }, { v: g.y + g.h / 2, kind: 'el' }, { v: g.y + g.h, kind: 'el' });
    });
    return { xs, ys, boxes };
  }
  function nearest(cands, targets, th) {
    let r = null;
    cands.forEach(c => targets.forEach(t => {
      const d = t.v - c;
      if (Math.abs(d) <= th && (!r || Math.abs(d) < Math.abs(r.d) - 1e-6 || (Math.abs(Math.abs(d) - Math.abs(r.d)) < 1e-6 && t.kind === 'el')))
        r = { d, v: t.v, kind: t.kind };
    }));
    return r;
  }
  // 一樣的間距：b 左右（或上下）最近的兩個東西，或已經有的間距
  function spacing(b, boxes, axis, th) {
    const X = axis === 'h' ? 'x' : 'y', W = axis === 'h' ? 'w' : 'h', Y = axis === 'h' ? 'y' : 'x', H = axis === 'h' ? 'h' : 'w';
    const lane = boxes.filter(g => Math.min(g[Y] + g[H], b[Y] + b[H]) - Math.max(g[Y], b[Y]) > 1);
    if (!lane.length) return null;
    const before = lane.filter(g => g[X] + g[W] <= b[X] + th).sort((p, q) => (q[X] + q[W]) - (p[X] + p[W]));
    const after = lane.filter(g => g[X] >= b[X] + b[W] - th).sort((p, q) => p[X] - q[X]);
    const L = before[0], R = after[0];
    const cands = [];
    if (L && R) {
      const gap = (R[X] - (L[X] + L[W]) - b[W]) / 2;
      if (gap > 0) cands.push({ pos: L[X] + L[W] + gap, marks: [[L[X] + L[W], L[X] + L[W] + gap], [R[X] - gap, R[X]]] });
    }
    const sorted = lane.slice().sort((p, q) => p[X] - q[X]);
    for (let i = 0; i + 1 < sorted.length; i++) {
      const g1 = sorted[i], g2 = sorted[i + 1], gap = g2[X] - (g1[X] + g1[W]);
      if (gap <= 0) continue;
      if (L) cands.push({ pos: L[X] + L[W] + gap, marks: [[g1[X] + g1[W], g2[X]], [L[X] + L[W], L[X] + L[W] + gap]] });
      if (R) cands.push({ pos: R[X] - gap - b[W], marks: [[g1[X] + g1[W], g2[X]], [R[X] - gap, R[X]]] });
    }
    let best = null;
    cands.forEach(c => { const d = c.pos - b[X]; if (Math.abs(d) <= th && (!best || Math.abs(d) < Math.abs(best.d))) best = { d, marks: c.marks }; });
    if (!best) return null;
    const lo = Math.max(...lane.map(g => g[Y]).concat([b[Y]])), hi = Math.min(...lane.map(g => g[Y] + g[H]).concat([b[Y] + b[H]]));
    best.at = hi > lo ? (lo + hi) / 2 : b[Y] + b[H] / 2;
    return best;
  }
  function snap(b, t) {
    const th = 7 / deck.f;
    const ax = nearest([b.x, b.x + b.w / 2, b.x + b.w], t.xs, th), ay = nearest([b.y, b.y + b.h / 2, b.y + b.h], t.ys, th);
    const sx = spacing(b, t.boxes, 'h', th), sy = spacing(b, t.boxes, 'v', th);
    let dx = 0, dy = 0, gx = [], gy = [], gaps = [];
    if (sx && (!ax || Math.abs(sx.d) < Math.abs(ax.d) - 0.5)) { dx = sx.d; gaps.push(['h', sx]); }
    else if (ax) { dx = ax.d; gx.push(ax); }
    if (sy && (!ay || Math.abs(sy.d) < Math.abs(ay.d) - 0.5)) { dy = sy.d; gaps.push(['v', sy]); }
    else if (ay) { dy = ay.d; gy.push(ay); }
    const g = gridStep();
    if (g && !gx.length && !gaps.some(q => q[0] === 'h')) dx = Math.round(b.x / g) * g - b.x;
    if (g && !gy.length && !gaps.some(q => q[0] === 'v')) dy = Math.round(b.y / g) * g - b.y;
    guides(gx, gy);
    gaps.forEach(([axis, r]) => r.marks.forEach(m => gapMark(axis, m[0], m[1], r.at)));
    return { dx, dy };
  }
  // 拉大小：動到的那一邊吸附；寬 / 高和別的東西一樣時標「同寬」「同高」
  function snapEdge(v, targets, th) {
    const r = nearest([v], targets, th);
    if (r) return r;
    const g = gridStep();
    if (g) { const w = Math.round(v / g) * g; if (Math.abs(w - v) <= g / 2) return { d: w - v, v: w, kind: 'grid' }; }
    return null;
  }
  function snapSize(len, list, th) {
    let r = null;
    list.forEach(L => { const d = L - len; if (Math.abs(d) <= th && (!r || Math.abs(d) < Math.abs(r))) r = d; });
    return r;
  }

  function pickEl(e) {
    const sl = curSlide();
    if (e.altKey) {
      const list = document.elementsFromPoint(e.clientX, e.clientY)
        .map(n => n.closest && n.closest('.el')).filter((n, i, a) => n && n.parentNode === sl && a.indexOf(n) === i);
      if (!list.length) return null;
      const i = ED.sel.length === 1 ? list.indexOf(ED.sel[0]) : -1;
      return list[(i + 1) % list.length];
    }
    const el = e.target.closest && e.target.closest('.el');
    return el && el.parentNode === sl ? el : null;
  }

  stage.addEventListener('pointerdown', e => {
    if (!ED.on || e.button !== 0) return;
    closePop();
    const h = e.target.closest('.ed-h');
    if (h) { startResize(e, h.dataset.h); return; }
    if (ED.typing && ED.typing.contains(e.target)) return;          // 在改字：拖曳 = 選字
    stopText();
    const el = pickEl(e);
    if (!el) { startMarquee(e); return; }
    e.preventDefault();
    if (e.shiftKey) { select(ED.sel.includes(el) ? ED.sel.filter(x => x !== el) : ED.sel.concat([el])); return; }
    if (!ED.sel.includes(el) || e.altKey) select([el]);
    startMove(e);
  });
  stage.addEventListener('dragstart', e => { if (ED.on) e.preventDefault(); });

  function drag(mv, up) {
    const m = ev => mv(ev);
    const u = ev => { window.removeEventListener('pointermove', m); window.removeEventListener('pointerup', u); up(ev); };
    window.addEventListener('pointermove', m);
    window.addEventListener('pointerup', u);
  }
  function startMove(e) {
    const p0 = pt(e);
    const items = ED.sel.map(el => ({ el, g: geom(el) }));
    const b0 = union(items.map(i => i.g));
    const t = snapTargets();
    let moved = false;
    drag(ev => {
      const p = pt(ev);
      let dx = p.x - p0.x, dy = p.y - p0.y;
      if (!moved && Math.hypot(dx, dy) * deck.f < 3) return;
      moved = true;
      if (snapOn(ev)) { const s = snap({ x: b0.x + dx, y: b0.y + dy, w: b0.w, h: b0.h }, t); dx += s.dx; dy += s.dy; }
      else guides();
      items.forEach(i => setPos(i.el, i.g.x + dx, i.g.y + dy));
      drawSel();
    }, () => { guides(); if (moved) commit(); });
  }
  function startResize(e, dir) {
    e.preventDefault(); e.stopPropagation();
    const el = ED.sel[0];
    if (!el) return;
    const g0 = geom(el), p0 = pt(e);
    const img = el.tagName === 'IMG', table = el.tagName === 'TABLE';
    const t = snapTargets();
    drag(ev => {
      const p = pt(ev), dx = p.x - p0.x, dy = p.y - p0.y;
      let w = g0.w, h = g0.h;
      if (dir.includes('e')) w = g0.w + dx;
      if (dir.includes('w')) w = g0.w - dx;
      if (dir.includes('s')) h = g0.h + dy;
      if (dir.includes('n')) h = g0.h - dy;
      if (dir.length === 2 && img !== ev.shiftKey) {           // 圖片拉角落：保持比例（Shift 反過來）
        const r = g0.w / Math.max(1, g0.h);
        if (Math.abs(w / g0.w) > Math.abs(h / g0.h)) h = w / r; else w = h * r;
      }
      w = Math.max(12, w); h = Math.max(12, h);
      let x = dir.includes('w') ? g0.x + g0.w - w : g0.x, y = dir.includes('n') ? g0.y + g0.h - h : g0.y;
      guides();
      if (snapOn(ev)) {                                          // 動到的邊吸附、和別的東西同寬同高
        const th = 7 / deck.f, gx = [], gy = [];
        const keep = dir.length === 2 && img !== ev.shiftKey, r = g0.w / Math.max(1, g0.h);
        let tagW = false, tagH = false;
        if (dir.includes('e') || dir.includes('w')) {
          const e2 = dir.includes('e') ? snapEdge(x + w, t.xs, th) : snapEdge(x, t.xs, th);
          if (e2) { if (dir.includes('e')) w += e2.d; else { x += e2.d; w -= e2.d; } if (e2.kind !== 'grid') gx.push(e2); }
          else { const sw = snapSize(w, t.boxes.map(q => q.w), th); if (sw !== null) { w += sw; if (dir.includes('w')) x -= sw; tagW = true; } }
        }
        if (keep) { const h2 = w / r; if (dir.includes('n')) y += h - h2; h = h2; }
        else if (dir.includes('n') || dir.includes('s')) {
          const e2 = dir.includes('s') ? snapEdge(y + h, t.ys, th) : snapEdge(y, t.ys, th);
          if (e2) { if (dir.includes('s')) h += e2.d; else { y += e2.d; h -= e2.d; } if (e2.kind !== 'grid') gy.push(e2); }
          else { const sh = snapSize(h, t.boxes.map(q => q.h), th); if (sh !== null) { h += sh; if (dir.includes('n')) y -= sh; tagH = true; } }
        }
        w = Math.max(12, w); h = Math.max(12, h);
        guides(gx, gy);
        if (tagW) tag(x + w / 2, y - 14 / deck.f, '同寬');
        if (tagH) tag(x + w + 22 / deck.f, y + h / 2, '同高');
      }
      setPos(el, x, y);
      el.style.width = w.toFixed(1) + 'px';
      if (!table) el.style.height = h.toFixed(1) + 'px';
      if (el.classList.contains('tx')) refit(el);
      drawSel();
    }, () => { guides(); commit(); });
  }
  function startMarquee(e) {
    const p0 = pt(e), base = e.shiftKey ? ED.sel.slice() : [];
    const m = document.createElement('div');
    m.className = 'ed-marq';
    layer.appendChild(m);
    let r = null;
    if (!e.shiftKey) select([]);
    drag(ev => {
      const p = pt(ev);
      r = { x: Math.min(p.x, p0.x), y: Math.min(p.y, p0.y), w: Math.abs(p.x - p0.x), h: Math.abs(p.y - p0.y) };
      place(m, r);
    }, () => {
      m.remove();
      if (!r || r.w < 4 || r.h < 4) return;
      const hit = elsOf(curSlide()).filter(el => {
        const g = geom(el);
        return g.x >= r.x - 1 && g.y >= r.y - 1 && g.x + g.w <= r.x + r.w + 1 && g.y + g.h <= r.y + r.h + 1;
      });
      select(base.concat(hit));
    });
  }

  // ---- 改字
  stage.addEventListener('dblclick', e => {
    if (!ED.on) return;
    const el = pickEl(e);
    if (!el) return;
    if (el.tagName === 'IMG') { ED.replace = el; $('edFile').multiple = false; $('edFile').click(); return; }
    const td = e.target.closest('td');
    if (td && el.tagName === 'TABLE') { startText(td, e); return; }
    if (el.classList.contains('tx')) startText(el, e);
  });
  function startText(node, e, all) {
    stopText();
    const box = node.closest('.el');
    select([box]);
    ED.typing = node; ED.before = node.innerHTML;
    node.setAttribute('contenteditable', 'true');
    node.focus();
    const s = getSelection();
    let r = null;
    if (e && !all && document.caretRangeFromPoint) r = document.caretRangeFromPoint(e.clientX, e.clientY);
    if (!r || !node.contains(r.startContainer)) { r = document.createRange(); r.selectNodeContents(node); if (!all) r.collapse(false); }
    s.removeAllRanges(); s.addRange(r);
    updateBar();
  }
  function stopText() {
    const n = ED.typing;
    if (!n) return;
    ED.typing = null;
    n.removeAttribute('contenteditable');
    try { getSelection().removeAllRanges(); } catch (e) {}
    const box = n.closest('.el');
    if (box && box.classList.contains('tx')) refit(box);
    if (box && box.parentNode && box.parentNode.classList.contains('slide') && box.classList.contains('title')) {
      box.parentNode.dataset.title = box.textContent.trim();
    }
    if (n.innerHTML !== ED.before) commit();
    drawSel();
    updateBar();
  }
  let typeT = null;
  stage.addEventListener('input', () => {
    if (!ED.typing) return;
    clearTimeout(typeT);
    typeT = setTimeout(() => {
      const box = ED.typing && ED.typing.closest('.el');
      if (box && box.classList.contains('tx')) refit(box);
      autosave(serialize()); thumbSoon();
      ED.saved = false; setMsg('已自動記住（還沒存檔）', true);
    }, 500);
  });

  // ---- 加東西
  function textColor() {
    const ref = elsOf(curSlide()).filter(el => el.classList.contains('tx') && !el.classList.contains('title') && !el.classList.contains('foot')).pop();
    return ref ? getComputedStyle(ref).color : (PALETTE.tx || '#222222');
  }
  function addEl(el) {
    curSlide().appendChild(el);
    select([el]);
    commit();
    return el;
  }
  function addText(text, at) {
    const el = document.createElement('div');
    const lines = text ? String(text).split(/\r?\n/) : ['按兩下打字'];
    const h = Math.min(800, 70 + 52 * lines.length), w = 760;
    const x = at ? at.x - w / 2 : (1920 - w) / 2, y = at ? at.y - h / 2 : (1080 - h) / 2;
    el.className = 'el tx';
    el.dataset.fs = '40';
    el.setAttribute('style', `left:${x.toFixed(1)}px;top:${y.toFixed(1)}px;width:${w}px;height:${h}px;padding:8px;font-size:40px;` +
      `color:${textColor()};font-weight:400;text-align:left;justify-content:flex-start`);
    el.innerHTML = lines.map(t => `<p>${esc(t) || '&#8203;'}</p>`).join('');
    addEl(el);
    refit(el);
    if (!text) startText(el, null, true);
    return el;
  }
  function addBox() {
    const el = document.createElement('div');
    const bg = PALETTE.a1 || '#5B4FCF', fg = PALETTE.on || '#FFFFFF';
    el.className = 'el tx';
    el.dataset.fs = '40';
    el.setAttribute('style', `left:690px;top:400px;width:540px;height:280px;padding:16px;font-size:40px;color:${fg};` +
      `font-weight:700;text-align:center;justify-content:center;background:${bg};border-radius:24px`);
    el.innerHTML = '<p>&#8203;</p>';
    addEl(el);
    startText(el, null, true);
    return el;
  }
  function readImage(file) {
    return new Promise((ok, bad) => {
      const fr = new FileReader();
      fr.onerror = bad;
      fr.onload = () => {
        const im = new Image();
        im.onerror = bad;
        im.onload = () => {
          let url = fr.result, w = im.naturalWidth, h = im.naturalHeight;
          const big = Math.max(w, h) > 2400 || url.length > 2.2e6;
          if (big) {                              // 太大的照片縮小（檔案才不會太大、瀏覽器記得住）
            const r = Math.min(1, 2000 / Math.max(w, h));
            const c = document.createElement('canvas');
            c.width = Math.round(w * r); c.height = Math.round(h * r);
            c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
            const png = /png|gif|webp/.test(file.type || '') && url.length < 2.2e6;
            url = c.toDataURL(png ? 'image/png' : 'image/jpeg', 0.88);
            w = c.width; h = c.height;
          }
          ok({ url, w, h });
        };
        im.src = fr.result;
      };
      fr.readAsDataURL(file);
    });
  }
  function newKey() { return 'u' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6); }
  function addImageFile(file, at) {
    return readImage(file).then(({ url, w, h }) => {
      const key = newKey();
      MEDIA[key] = url;
      if (ED.replace && ED.replace.isConnected) {          // 按兩下圖片 → 換一張（大小、位置不變）
        const img = ED.replace;
        ED.replace = null;
        img.dataset.src = key; img.src = url; img.alt = file.name || img.alt;
        select([img]); commit();
        return img;
      }
      const r = Math.min(1100 / w, 720 / h, 1), W = w * r, H = h * r;
      const x = at ? at.x - W / 2 : (1920 - W) / 2, y = at ? at.y - H / 2 : (1080 - H) / 2;
      const img = document.createElement('img');
      img.className = 'el im';
      img.alt = file.name || '圖片';
      img.dataset.src = key;
      img.src = url;
      img.setAttribute('style', `left:${x.toFixed(1)}px;top:${y.toFixed(1)}px;width:${W.toFixed(1)}px;height:${H.toFixed(1)}px`);
      return addEl(img);
    }).catch(() => toast('讀不了這張圖（請用 PNG / JPG）'));
  }
  $('edFile').addEventListener('change', e => {
    const files = Array.from(e.target.files || []);
    e.target.value = '';
    if (!files.length) { ED.replace = null; return; }
    files.forEach((f, i) => addImageFile(f, files.length > 1 ? { x: 600 + i * 80, y: 420 + i * 60 } : null));
  });
  document.addEventListener('dragover', e => {
    if (ED.on && e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) e.preventDefault();
  });
  document.addEventListener('drop', e => {
    if (!ED.on || !e.dataTransfer || !e.dataTransfer.files.length) return;
    e.preventDefault();
    const at = pt(e);
    Array.from(e.dataTransfer.files).filter(f => /^image\//.test(f.type)).forEach((f, i) => addImageFile(f, { x: at.x + i * 60, y: at.y + i * 60 }));
  });

  // ---- 複製、剪下、貼上
  function copySel() {
    const text = ED.sel.map(el => el.textContent.trim()).filter(Boolean).join('\n') || '​';
    const items = ED.sel.map(el => { const c = el.cloneNode(true); if (c.tagName === 'IMG') c.setAttribute('src', ''); return c.outerHTML; });
    ED.clip = { items, text, n: 0, slide: curSlide() };
    return text;
  }
  function pasteClip() {
    const c = ED.clip;
    c.n = c.slide === curSlide() ? c.n + 1 : 0;
    const off = 24 * c.n;
    const box = document.createElement('div');
    box.innerHTML = c.items.join('');
    const els = Array.from(box.children);
    els.forEach(el => { const g = geom(el); setPos(el, g.x + off, g.y + off); curSlide().appendChild(el); });
    hydrate(curSlide());
    select(els);
    commit();
  }
  document.addEventListener('copy', e => {
    if (!ED.on || ED.typing || isField(e.target) || !ED.sel.length) return;
    e.preventDefault();
    e.clipboardData.setData('text/plain', copySel());
  });
  document.addEventListener('cut', e => {
    if (!ED.on || ED.typing || isField(e.target) || !ED.sel.length) return;
    e.preventDefault();
    e.clipboardData.setData('text/plain', copySel());
    del();
  });
  document.addEventListener('paste', e => {
    if (!ED.on || ED.typing || isField(e.target)) return;
    const cd = e.clipboardData;
    const files = Array.from((cd && cd.files) || []).filter(f => /^image\//.test(f.type));
    if (files.length) { e.preventDefault(); files.forEach(f => addImageFile(f)); return; }
    const text = cd ? cd.getData('text/plain') : '';
    if (ED.clip && (!text || text === ED.clip.text)) { e.preventDefault(); pasteClip(); return; }
    if (text) { e.preventDefault(); addText(text); }
  });

  // ---- 格式
  const txSel = () => ED.sel.filter(el => el.classList.contains('tx'));
  function hasRange() { const s = getSelection(); return ED.typing && s.rangeCount && !s.isCollapsed && ED.typing.contains(s.anchorNode); }
  function fmt(kind) {
    if (hasRange() && (kind === 'bold' || kind === 'italic')) {
      document.execCommand('styleWithCSS', false, true);
      document.execCommand(kind);
      return;
    }
    const els = txSel();
    if (!els.length) { toast('先選一個文字框'); return; }
    const cs = getComputedStyle(els[0]);
    if (kind === 'bold') {
      const on = parseInt(cs.fontWeight, 10) < 600;
      els.forEach(el => { el.style.fontWeight = on ? '700' : '400'; el.querySelectorAll('[style]').forEach(n => { n.style.fontWeight = ''; }); refit(el); });
    } else if (kind === 'italic') {
      const on = cs.fontStyle !== 'italic';
      els.forEach(el => { el.style.fontStyle = on ? 'italic' : 'normal'; refit(el); });
    }
    commit();
  }
  function fontSize(k) {
    if (!ED.sel.length) { toast('先選一個文字框或表格'); return; }
    ED.sel.forEach(el => {
      if (el.classList.contains('tx')) {
        const b = (parseFloat(el.dataset.fs) || parseFloat(el.style.fontSize) || 32) * k;
        el.dataset.fs = b.toFixed(1); refit(el);
      } else if (el.tagName === 'TABLE') {
        const b = (parseFloat(el.dataset.fs) || parseFloat(el.style.fontSize) || 20) * k;
        el.dataset.fs = b.toFixed(1); el.style.fontSize = b.toFixed(1) + 'px';
      }
    });
    drawSel();
    commit();
  }
  function align(a) {
    let n = 0;
    ED.sel.forEach(el => {
      if (el.classList.contains('tx')) { el.style.textAlign = a; n++; }
      else if (el.tagName === 'TABLE') { el.querySelectorAll('td').forEach(td => { td.style.textAlign = a; }); n++; }
    });
    if (!n) toast('先選一個文字框'); else commit();
  }
  function applyColor(mode, c) {
    if (mode === 'color') {
      if (ED.range && ED.typing) { ED.typing.focus(); const s = getSelection(); s.removeAllRanges(); s.addRange(ED.range); }
      if (hasRange()) { document.execCommand('styleWithCSS', false, true); document.execCommand('foreColor', false, c); ED.range = null; return; }
      let n = 0;
      ED.sel.forEach(el => {
        if (el.classList.contains('tx')) { el.style.color = c; el.querySelectorAll('[style]').forEach(x => { x.style.color = ''; }); n++; }
        else if (el.tagName === 'TABLE') { el.querySelectorAll('td').forEach(td => { td.style.color = c; }); n++; }
      });
      if (!n) { toast('先選一個文字框'); return; }
    } else {
      let n = 0;
      ED.sel.forEach(el => { if (el.tagName !== 'IMG' && el.tagName !== 'svg' && el.tagName !== 'TABLE') { el.style.background = c; n++; } });
      if (!n) { toast('先選一個文字框或色塊'); return; }
    }
    ED.range = null;
    commit();
  }
  function openPop(mode, btn) {
    if (ED.popMode === mode) { closePop(); return; }
    const s = getSelection();
    ED.range = hasRange() ? s.getRangeAt(0).cloneRange() : null;
    ED.popMode = mode;
    const sw = $('edSw');
    sw.innerHTML = '';
    Object.values(PALETTE).forEach(c => {
      const b = document.createElement('button');
      b.type = 'button'; b.style.background = c; b.title = c;
      b.addEventListener('mousedown', ev => ev.preventDefault());
      b.onclick = () => { applyColor(mode, c); closePop(); };
      sw.appendChild(b);
    });
    $('edNone').style.display = mode === 'fill' ? '' : 'none';
    const p = $('edPop'), r = btn.getBoundingClientRect();
    p.classList.add('open');
    p.style.left = Math.max(6, Math.min(window.innerWidth - p.offsetWidth - 6, r.left)) + 'px';
    p.style.top = (r.bottom + 6) + 'px';
  }
  function closePop() { ED.popMode = ''; $('edPop').classList.remove('open'); $('edLay').classList.remove('open'); }
  $('edPick').addEventListener('change', e => { if (ED.popMode) { applyColor(ED.popMode, e.target.value); closePop(); } });

  function del() {
    if (!ED.sel.length) return;
    ED.sel.forEach(el => el.remove());
    select([]);
    commit();
  }
  function dup() {
    if (!ED.sel.length) return;
    const out = ED.sel.map(el => { const c = el.cloneNode(true); const g = geom(el); setPos(c, g.x + 24, g.y + 24); el.after(c); return c; });
    select(out);
    commit();
  }
  function order(front) {
    if (!ED.sel.length) return;
    const sl = curSlide();
    const list = front ? ED.sel : ED.sel.slice().reverse();
    list.forEach(el => { if (front) sl.appendChild(el); else sl.insertBefore(el, sl.firstElementChild); });
    drawSel();
    commit();
  }
  // ---- 對齊、等距排列（v0.26）
  function alignSel(how) {
    const items = ED.sel.filter(el => el.parentNode === curSlide());
    if (!items.length) { toast('先選要對齊的東西（選一個 = 對齊頁面；選兩個以上 = 對齊彼此）'); return false; }
    const gs = items.map(geom);
    const ref = items.length === 1 ? (PREF.margin && !['hcenter', 'vcenter'].includes(how)
      ? { x: MARGIN, y: MARGIN, w: 1920 - 2 * MARGIN, h: 1080 - 2 * MARGIN } : { x: 0, y: 0, w: 1920, h: 1080 }) : union(gs);
    items.forEach((el, i) => {
      const g = gs[i];
      let x = g.x, y = g.y;
      if (how === 'left') x = ref.x;
      else if (how === 'hcenter') x = ref.x + (ref.w - g.w) / 2;
      else if (how === 'right') x = ref.x + ref.w - g.w;
      else if (how === 'top') y = ref.y;
      else if (how === 'vcenter') y = ref.y + (ref.h - g.h) / 2;
      else if (how === 'bottom') y = ref.y + ref.h - g.h;
      setPos(el, x, y);
    });
    drawSel();
    commit();
    toast(items.length === 1 ? '已對齊頁面' + (PREF.margin && !['hcenter', 'vcenter'].includes(how) ? '（安全邊界）' : '') : `已對齊 ${items.length} 個`);
    return true;
  }
  function distribute(axis) {
    const items = ED.sel.filter(el => el.parentNode === curSlide());
    if (items.length < 3) { toast('選三個以上才能等距排列'); return false; }
    const X = axis === 'h' ? 'x' : 'y', W = axis === 'h' ? 'w' : 'h';
    const gs = items.map(el => ({ el, g: geom(el) })).sort((a, b) => a.g[X] - b.g[X]);
    const first = gs[0].g, last = gs[gs.length - 1].g;
    const total = gs.reduce((sum, a) => sum + a.g[W], 0);
    const gap = (last[X] + last[W] - first[X] - total) / (gs.length - 1);
    let pos = first[X];
    gs.forEach(a => { if (axis === 'h') setPos(a.el, pos, a.g.y); else setPos(a.el, a.g.x, pos); pos += a.g[W] + gap; });
    drawSel();
    commit();
    toast(`已${axis === 'h' ? '左右' : '上下'}等距（間距 ${Math.round(gap)} px）`);
    return true;
  }
  // 同寬 / 同高 / 同大小（v0.27）：以第一個選的為準；圖片保持比例；表格只改寬（高度跟著內容）
  function sameSize(how) {
    const items = ED.sel.filter(el => el.parentNode === curSlide());
    if (items.length < 2) { toast('選兩個以上（第一個選的當標準）'); return false; }
    const ref = geom(items[0]);
    let n = 0;
    items.slice(1).forEach(el => {
      const g = geom(el), img = el.tagName === 'IMG', table = el.tagName === 'TABLE';
      let w = g.w, h = g.h;
      if (img) {                                                  // 圖片：保持比例
        const r = g.w / Math.max(1, g.h);
        if (how === 'w') { w = ref.w; h = w / r; }
        else if (how === 'h') { h = ref.h; w = h * r; }
        else { const f = Math.min(ref.w / g.w, ref.h / Math.max(1, g.h)); w = g.w * f; h = g.h * f; }
      } else {
        if (how !== 'h') w = ref.w;
        if (how !== 'w' && !table) h = ref.h;
      }
      el.style.width = w.toFixed(1) + 'px';
      if (!table) el.style.height = h.toFixed(1) + 'px';
      if (el.classList.contains('tx')) refit(el);
      n++;
    });
    drawSel();
    commit();
    toast(`${n} 個改成和第一個${how === 'w' ? '同寬' : how === 'h' ? '同高' : '一樣大'}` +
          (items.some(el => el.tagName === 'IMG') ? '（圖片保持比例）' : ''));
    return true;
  }
  function openLay(btn) {
    const p = $('edLay');
    if (p.classList.contains('open')) { closePop(); return; }
    closePop();
    drawGrid();
    updateLay();
    const r = btn.getBoundingClientRect();
    p.classList.add('open');
    p.style.left = Math.max(6, Math.min(window.innerWidth - p.offsetWidth - 6, r.left)) + 'px';
    p.style.top = (r.bottom + 6) + 'px';
  }
  function updateLay() {
    const n = ED.sel.length, p = $('edLay');
    ['layL', 'layHC', 'layR', 'layT', 'layVC', 'layB'].forEach(a => { p.querySelector(`[data-act="${a}"]`).disabled = !n; });
    ['disH', 'disV'].forEach(a => { p.querySelector(`[data-act="${a}"]`).disabled = n < 3; });
    ['sameW', 'sameH', 'sameWH'].forEach(a => { p.querySelector(`[data-act="${a}"]`).disabled = n < 2; });
  }
  $('edSnap').addEventListener('change', e => setPref('snap', e.target.checked));
  $('edMargin').addEventListener('change', e => setPref('margin', e.target.checked));
  $('edGrid').addEventListener('change', e => setPref('grid', +e.target.value || 0));
  $('edGridSnap').addEventListener('change', e => setPref('gridSnap', e.target.checked));
  function toggleGrid() {
    setPref('grid', PREF.grid ? 0 : (+PREF.lastGrid || 40));
    toast(PREF.grid ? `格線 ${PREF.grid} px（再按 G 關掉）` : '格線關掉了');
  }

  function nudge(dx, dy) {
    ED.sel.forEach(el => { const g = geom(el); setPos(el, g.x + dx, g.y + dy); });
    drawSel();
    clearTimeout(ED.nudgeT);
    ED.nudgeT = setTimeout(commit, 450);
  }

  // ---- 頁面
  function renumber() {
    let n = 0;
    slidesOf().forEach(s => { if (s.classList.contains('content')) { n++; s.dataset.no = String(n).padStart(2, '0'); } });
  }
  function afterSlides(goto) {
    renumber();
    deck.refresh();
    deck.cur = -1;
    deck.showSlide(goto);
    buildThumbs();
    commit();
  }
  function newSlide() {
    stopText();
    const cur = curSlide();
    const ref = cur.classList.contains('content') ? cur : (deck.slides.find(s => s.classList.contains('content')) || cur);
    const s = document.createElement('section');
    s.className = 'slide content';
    s.setAttribute('style', ref.getAttribute('style') || '');
    s.dataset.title = '新的一頁';
    s.setAttribute('aria-label', '新的一頁');
    const t = ref.querySelector(':scope > .tx.title');
    const body = document.createElement('div');
    body.className = 'el tx';
    body.dataset.fs = '36';
    body.setAttribute('style', `left:125px;top:250px;width:1670px;height:700px;padding:8px;font-size:36px;color:${textColor()};` +
      'font-weight:400;text-align:left;justify-content:flex-start');
    body.innerHTML = '<p>按兩下開始打字</p>';
    if (t) { const tt = t.cloneNode(false); tt.innerHTML = '<p>新的一頁</p>'; tt.style.fontSize = (parseFloat(t.dataset.fs) || 52) + 'px'; s.appendChild(tt); }
    else body.style.top = '120px';
    s.appendChild(body);
    cur.after(s);
    afterSlides(deck.cur + 1);
  }
  function dupSlide() {
    stopText();
    const cur = curSlide();
    const c = cur.cloneNode(true);
    c.classList.remove('active', 'visible');
    c.querySelectorAll('.ed-layer').forEach(n => n.remove());
    cur.after(c);
    afterSlides(deck.cur + 1);
  }
  function delSlide() {
    stopText();
    if (deck.slides.length <= 1) { toast('只剩一頁，不能刪'); return; }
    const i = deck.cur;
    curSlide().remove();
    afterSlides(Math.min(i, slidesOf().length - 1));
    toast('已刪掉這一頁（Ctrl+Z 可以救回來）');
  }
  function moveSlide(from, to) {
    const list = slidesOf();
    if (from < 0 || from >= list.length || to < 0 || to > list.length || to === from || to === from + 1) return;
    const s = list[from];
    if (to >= list.length) list[list.length - 1].after(s); else list[to].before(s);
    afterSlides(slidesOf().indexOf(s));
  }

  // ---- 左邊的縮圖
  function thumbOf(s, i) {
    const li = document.createElement('li');
    li.draggable = true;
    li.dataset.i = String(i);
    li.title = s.dataset.title || '';
    const n = document.createElement('span');
    n.className = 'ed-n';
    n.textContent = String(i + 1);
    const box = document.createElement('div');
    box.className = 'ed-th';
    const c = s.cloneNode(true);
    c.classList.remove('visible');
    c.classList.add('active');
    c.removeAttribute('aria-label');
    c.querySelectorAll('.ed-layer').forEach(x => x.remove());
    c.querySelectorAll('[contenteditable]').forEach(x => x.removeAttribute('contenteditable'));
    box.appendChild(c);
    li.append(n, box);
    li.addEventListener('click', () => deck.showSlide(+li.dataset.i));
    li.addEventListener('dragstart', e => { ED.dragSlide = +li.dataset.i; e.dataTransfer.effectAllowed = 'move'; try { e.dataTransfer.setData('text/plain', ''); } catch (x) {} });
    li.addEventListener('dragend', () => { ED.dragSlide = -1; clearDrop(); });
    li.addEventListener('dragover', e => {
      if (ED.dragSlide < 0) return;
      e.preventDefault();
      const after = e.offsetY > li.offsetHeight / 2;
      clearDrop();
      li.classList.add(after ? 'drop-b' : 'drop-t');
    });
    li.addEventListener('drop', e => {
      if (ED.dragSlide < 0) return;
      e.preventDefault();
      e.stopPropagation();
      const to = +li.dataset.i + (li.classList.contains('drop-b') ? 1 : 0);
      const from = ED.dragSlide;
      ED.dragSlide = -1;
      clearDrop();
      moveSlide(from, to);
    });
    return li;
  }
  function clearDrop() { $('edThumbs').querySelectorAll('.drop-t,.drop-b').forEach(x => x.classList.remove('drop-t', 'drop-b')); }
  function buildThumbs() {
    if (!ED.on) return;
    const ol = $('edThumbs');
    ol.innerHTML = '';
    slidesOf().forEach((s, i) => ol.appendChild(thumbOf(s, i)));
    markThumb();
  }
  function markThumb() {
    const lis = $('edThumbs').children;
    Array.from(lis).forEach((li, k) => li.classList.toggle('cur', k === deck.cur));
    const li = lis[deck.cur];
    if (li && li.scrollIntoView) { const ol = $('edThumbs'); if (li.offsetTop < ol.scrollTop || li.offsetTop + li.offsetHeight > ol.scrollTop + ol.clientHeight) li.scrollIntoView({ block: 'nearest' }); }
  }
  let thumbT = null;
  function thumbSoon() {
    clearTimeout(thumbT);
    thumbT = setTimeout(() => {
      if (!ED.on) return;
      const ol = $('edThumbs'), list = slidesOf();
      if (ol.children.length !== list.length) { buildThumbs(); return; }
      const li = ol.children[deck.cur];
      if (li) { li.replaceWith(thumbOf(list[deck.cur], deck.cur)); markThumb(); }
    }, 250);
  }

  // ---- 存檔：整份 HTML（圖片只存用到的那幾張）
  function fileName() {
    let n = '';
    try { n = decodeURIComponent((location.pathname.split('/').pop() || '')); } catch (e) {}
    return /\.html?$/i.test(n) ? n : (document.title || '簡報') + '.html';
  }
  function buildDoc(newId) {
    stopText();
    const html = serialize();
    const used = {};
    Object.keys(MEDIA).forEach(k => { if (html.indexOf('data-src="' + k + '"') >= 0) used[k] = MEDIA[k]; });
    const d = document.documentElement.cloneNode(true);
    const st = d.querySelector('#deckStage');
    st.innerHTML = html;
    st.removeAttribute('style');
    d.removeAttribute('style');
    const th = d.querySelector('#edThumbs');
    if (th) th.innerHTML = '';
    const body = d.querySelector('body');
    body.removeAttribute('class');
    body.removeAttribute('data-fitted');
    body.removeAttribute('data-overflows');
    d.querySelectorAll('.open').forEach(n => n.classList.remove('open'));
    const pr = d.querySelector('#progress');
    if (pr) pr.removeAttribute('style');
    const ct = d.querySelector('#controls');
    if (ct) ct.classList.remove('hide');
    const to = d.querySelector('#toast');
    if (to) { to.className = 'toast'; to.textContent = '← → 翻頁　F 全螢幕　E 編輯（拖曳、改字、加圖、加頁）　Ctrl+P 存成 PDF'; }
    d.querySelector('#media').textContent = JSON.stringify(used);
    d.querySelectorAll('script').forEach(s => {
      if (s.textContent.indexOf('const DECK_ID') >= 0) s.textContent = s.textContent.replace(/const DECK_ID = "[^"]*"/, 'const DECK_ID = "' + newId + '"');
    });
    return '<!DOCTYPE html>\n' + d.outerHTML;
  }
  function download(doc, name) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([doc], { type: 'text/html' }));
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
  }
  async function saveFile(asNew) {
    const newId = 'magic-' + Date.now().toString(36);
    const doc = buildDoc(newId);
    const name = fileName();
    let where = '';
    try {
      if (window.showSaveFilePicker) {
        if (!ED.handle || asNew) {
          ED.handle = await window.showSaveFilePicker({ suggestedName: name, types: [{ description: '網頁簡報', accept: { 'text/html': ['.html', '.htm'] } }] });
        }
        const w = await ED.handle.createWritable();
        await w.write(doc);
        await w.close();
        where = ED.handle.name;
      } else {
        where = name.replace(/\.html?$/i, '') + '（修改）.html';
        download(doc, where);
      }
    } catch (err) {
      if (err && err.name === 'AbortError') return false;
      ED.handle = null;
      where = name.replace(/\.html?$/i, '') + '（修改）.html';
      download(doc, where);
    }
    clearTimeout(saveT);
    clearTimeout(typeT);
    try { localStorage.removeItem(keyOf(deckId)); } catch (e) {}
    deckId = newId;
    ED.saved = true;
    setMsg('✓ 已存檔：' + where, false);
    toast('✓ 已存檔：' + where + '（用瀏覽器打開就能播放、繼續改）', 5000);
    window.deckSaved = where;
    return true;
  }
  function reset() {
    if (!confirm('丟掉在這台電腦記住的所有修改，回到這個檔案原本的樣子？（已經存成檔案的不受影響）')) return;
    try { localStorage.removeItem(keyOf(deckId)); localStorage.removeItem('magic-deck:' + deckId); } catch (e) {}
    location.reload();
  }

  // ---- 工具列
  function updateBar() {
    const bar = $('edBar');
    const n = ED.sel.length, tx = txSel().length > 0 || !!ED.typing;
    const table = ED.sel.some(el => el.tagName === 'TABLE');
    const set = (act, on) => { const b = bar.querySelector(`[data-act="${act}"]`); if (b) b.disabled = !on; };
    ['bold', 'italic', 'color'].forEach(a => set(a, tx || table));
    ['smaller', 'bigger', 'alignL', 'alignC', 'alignR'].forEach(a => set(a, tx || table));
    set('fill', n > 0);
    ['front', 'back', 'dup', 'del'].forEach(a => set(a, n > 0));
    set('undo', ED.undo.length > 0);
    set('redo', ED.redo.length > 0);
    if ($('edLay').classList.contains('open')) updateLay();
    $('edSide').querySelector('[data-act="delSlide"]').disabled = deck.slides.length <= 1;
  }
  const ACTS = {
    undo, redo, addText: () => addText(), addBox, addImage: () => { ED.replace = null; $('edFile').multiple = true; $('edFile').click(); },
    bold: () => fmt('bold'), italic: () => fmt('italic'), smaller: () => fontSize(1 / 1.12), bigger: () => fontSize(1.12),
    alignL: () => align('left'), alignC: () => align('center'), alignR: () => align('right'),
    front: () => order(true), back: () => order(false), dup, del,
    help: () => $('edHelp').classList.toggle('open'), reset, save: () => saveFile(false), saveAs: () => saveFile(true),
    done: () => exitEdit(), newSlide, dupSlide, delSlide,
    upSlide: () => moveSlide(deck.cur, deck.cur - 1), downSlide: () => moveSlide(deck.cur, deck.cur + 2),
    popNone: () => { applyColor('fill', 'transparent'); closePop(); },
    layL: () => alignSel('left'), layHC: () => alignSel('hcenter'), layR: () => alignSel('right'),
    layT: () => alignSel('top'), layVC: () => alignSel('vcenter'), layB: () => alignSel('bottom'),
    disH: () => distribute('h'), disV: () => distribute('v'),
    sameW: () => sameSize('w'), sameH: () => sameSize('h'), sameWH: () => sameSize('wh'),
  };
  const KEEP_OPEN = new Set(['layL', 'layHC', 'layR', 'layT', 'layVC', 'layB', 'disH', 'disV', 'sameW', 'sameH', 'sameWH']);
  document.querySelectorAll('#edBar button[data-act], #edSide button[data-act], #edPop button[data-act], #edLay button[data-act]').forEach(b => {
    b.addEventListener('mousedown', e => e.preventDefault());        // 不要搶走正在改的字的游標
    b.addEventListener('click', e => {
      const a = b.dataset.act;
      if (a === 'color' || a === 'fill') { openPop(a, b); return; }
      if (a === 'layout') { openLay(b); return; }
      if (!KEEP_OPEN.has(a)) closePop();                           // 對齊的小視窗：可以連按好幾個
      if (ACTS[a]) ACTS[a]();
    });
  });

  function edKey(e) {
    const mod = e.ctrlKey || e.metaKey, k = e.key;
    if (ED.typing) { if (k === 'Escape') { e.preventDefault(); stopText(); } return; }
    if (isField(e.target)) return;
    if (k === 'Escape') {
      e.preventDefault();
      if (ED.popMode || $('edLay').classList.contains('open')) closePop();
      else if ($('edHelp').classList.contains('open')) $('edHelp').classList.remove('open');
      else if (ED.sel.length) select([]);
      else exitEdit();
      return;
    }
    if (mod && (k === 'z' || k === 'Z')) { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
    if (mod && (k === 'y' || k === 'Y')) { e.preventDefault(); redo(); return; }
    if (mod && (k === 'd' || k === 'D')) { e.preventDefault(); dup(); return; }
    if (mod && (k === 'a' || k === 'A')) { e.preventDefault(); select(elsOf(curSlide())); return; }
    if (mod && (k === 'b' || k === 'B')) { e.preventDefault(); fmt('bold'); return; }
    if (mod) return;
    if (k === 'Delete' || k === 'Backspace') { if (ED.sel.length) { e.preventDefault(); del(); } return; }
    if ((k === 'Enter' || k === 'F2') && ED.sel.length === 1 && ED.sel[0].classList.contains('tx')) { e.preventDefault(); startText(ED.sel[0], null, true); return; }
    const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (arrows[k]) {
      e.preventDefault();
      if (ED.sel.length) { const s = e.shiftKey ? (gridStep() || 20) : 2; nudge(arrows[k][0] * s, arrows[k][1] * s); }
      else deck.go(arrows[k][0] + arrows[k][1]);
      return;
    }
    if (k === 'g' || k === 'G') { e.preventDefault(); toggleGrid(); return; }
    if (k === 'PageDown') { e.preventDefault(); deck.go(1); }
    else if (k === 'PageUp') { e.preventDefault(); deck.go(-1); }
  }

  function enterEdit() {
    if (ED.on) return;
    ED.on = true;
    deck.editing = true;
    document.body.classList.add('editing');
    stage.appendChild(layer);
    if (ED.last === null) ED.last = serialize();
    deck.scale();
    deck.refresh();
    deck.slides.forEach(s => s.classList.remove('visible'));
    buildThumbs();
    select([]);
    drawGrid();
    setMsg(ED.saved ? '' : '已自動記住（還沒存檔）', !ED.saved);
    toast('編輯模式：拖曳移動、拉角落縮放、按兩下改字；Ctrl+Z 復原、Ctrl+S 存檔；按「？」看全部', 5000);
  }
  function exitEdit() {
    if (!ED.on) return;
    stopText();
    closePop();
    select([]);
    $('edHelp').classList.remove('open');
    ED.on = false;
    deck.editing = false;
    document.body.classList.remove('editing');
    layer.remove();
    $('edThumbs').innerHTML = '';
    deck.scale();
    const i = deck.cur;
    deck.cur = -1;
    deck.showSlide(i);
    toast(ED.saved ? '已回到播放' : '已回到播放；修改已記在這台電腦，要給別人或換電腦用請按 Ctrl+S 存檔', 4200);
  }

  deck = window.deck = new SlidePresentation();
  if (restored === 2) { ED.saved = false; setTimeout(() => toast('已套用你上次在這個檔案裡的修改（不要的話：E → ↺ 原本）', 5200), 600); }
  else if (restored === 1) setTimeout(() => toast('已套用你上次在這個檔案裡改的字'), 600);
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(fit);
  setTimeout(fit, 2500);
  window.deckEditor = { enter: enterEdit, exit: exitEdit, select, commit, undo, redo, serialize, addText, addBox,
    addImageFile, newSlide, dupSlide, delSlide, moveSlide, del, dup, order, fontSize, align, applyColor, fmt,
    startText, stopText, buildDoc, saveFile, copySel, pasteClip, state: ED, slides: slidesOf,
    alignSel, distribute, sameSize, toggleGrid, setPref, prefs: PREF, snapTargets, geom };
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


# ---------------------------------------------------------------------------------------------- 合併（v0.34）
_RE_MAIN = re.compile(r'(<main\b[^>]*\bid="deckStage"[^>]*>)(.*?)(</main>)', re.S)
_RE_MEDIA = re.compile(r'(<script\b[^>]*\bid="media"[^>]*>)(.*?)(</script>)', re.S)
_RE_ID = re.compile(r'const DECK_ID = "([^"]*)"')


def merge_decks(base_path, add_path, out_path, tag=None):
    """把 add 那份網頁簡報的每一頁接在 base 後面，存成 out_path（base、add 都不改）。

    兩份都要是 Magic Tool 做的網頁簡報（瀏覽器裡按 Ctrl+S 存過的也可以）。add 的圖片換一個名字（不會和 base 的撞），
    DECK_ID 換新的（瀏覽器裡記的編輯是記在舊的 ID 上：合併後的這份從檔案裡的內容開始）。→ (out_path, 加了幾頁)"""
    with open(base_path, encoding="utf-8") as f:
        base = f.read()
    with open(add_path, encoding="utf-8") as f:
        add = f.read()
    mb, ma = _RE_MAIN.search(base), _RE_MAIN.search(add)
    if not mb or not ma:
        raise ValueError("不是 Magic Tool 的網頁簡報（找不到簡報的頁面）")
    try:
        media_b = json.loads((_RE_MEDIA.search(base) or [None, None, "{}"])[2] or "{}")
        media_a = json.loads((_RE_MEDIA.search(add) or [None, None, "{}"])[2] or "{}")
    except (ValueError, TypeError) as e:
        raise ValueError(f"簡報裡的圖片資料讀不了：{e}")
    tag = tag or time.strftime("%H%M%S")
    slides = ma.group(2)
    for k in sorted(media_a, key=len, reverse=True):
        nk = f"b{tag}_{k}"
        while nk in media_b:
            nk += "x"
        slides = slides.replace(f'data-src="{k}"', f'data-src="{nk}"')
        media_b[nk] = media_a[k]
    n_add = len(re.findall(r'<section\b[^>]*class="slide\b', slides))
    out = base[:mb.end(2)].rstrip() + "\n" + slides.strip() + "\n" + base[mb.end(2):]
    mm = _RE_MEDIA.search(out)
    if mm:
        js = json.dumps(media_b, ensure_ascii=False).replace("</", "<\\/")
        out = out[:mm.start(2)] + js + out[mm.end(2):]
    total = len(re.findall(r'<section\b[^>]*class="slide\b', _RE_MAIN.search(out).group(2)))
    out = re.sub(r'(<span class="count" id="count">)1 / \d+(</span>)', rf"\g<1>1 / {total}\g<2>", out, count=1)
    m_id = _RE_ID.search(out)
    if m_id:
        out = out[:m_id.start(1)] + f"{m_id.group(1)}-plus-{tag}" + out[m_id.end(1):]
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(out)
    return out_path, n_add
