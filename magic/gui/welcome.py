"""首頁「今天想做什麼？」（v0.104.0）：第一次打開軟體看到的畫面；之後按左上角的 Magic Tool 圖示隨時回來。

以前第一次打開直接是 PPMS 的三欄畫面：十個分析、一排按鈕，不知道從哪裡開始。這裡只有兩件事：
  1. 「選一個檔案，幫我看」：自動認出是哪一種量測、用合適的分析畫出來（core/suggest.py）。
  2. 六張卡片：每張 = 一件要做的事，小圖是用畫的；那一頁還沒有資料時會先開範例資料。
整頁畫在一張畫布上（只有一個元件），用到才建，不影響切頁速度；放不下時可以捲動。
"""
from __future__ import annotations

import math
import os
import tkinter as tk

from ..core.panes import fit_text
from . import theme as T

CARDS = [   # (頁面, 標題, 說明, 小圖)
    ("story", "看一顆樣品從頭到尾", "第一次來先看這個：7 步、1 分鐘，按「下一步」就好", "stack"),
    ("PPMS", "幾度會變成超導？", "PPMS 量的電阻：自動找出 Tc，也看 Hall、Hc2", "tc"),
    ("Raman", "這片有幾層？", "Raman 光譜：石墨烯、MoS₂、hBN…，也看 mapping", "raman"),
    ("AFM", "這片有多厚？", "AFM 影像：自動整平、找台階、換算幾層", "afm"),
    ("Flake", "從照片畫電極", "點一下照片上的薄片（flake），引線自動繞好", "flake"),
    ("Etching", "這次要蝕刻幾秒？", "用以前的紀錄反推時間，附誤差", "etch"),
]


def nice_time(t):
    """「2026-12-24 13:40」→ 今天 13:40 / 昨天 / 3 天前 / 12/03。"""
    import datetime as dt
    try:
        d = dt.datetime.strptime(str(t), "%Y-%m-%d %H:%M")
    except ValueError:
        return ""
    n = (dt.date.today() - d.date()).days
    return "今天 " + d.strftime("%H:%M") if n <= 0 else ("昨天" if n == 1 else (f"{n} 天前" if n < 8 else f"{d.month}/{d.day}"))


class Welcome(tk.Canvas):
    def __init__(self, app):
        super().__init__(app.root, bg=T.BG, highlightthickness=0, bd=0, takefocus=1)
        self.app = app
        self.hot = None
        self.boxes = []                                    # [(x0, y0, x1, y1, 要做的事)]
        self._job = None
        self.shown = False
        self._tip_text = ""
        self.bind("<Configure>", lambda e: self._soon())
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", lambda e: self._light(None))
        self.bind("<Button-1>", self._click)
        self.bind("<Escape>", lambda e: self.hide())
        for seq, d in (("<MouseWheel>", None), ("<Button-4>", -1), ("<Button-5>", 1)):
            self.bind(seq, lambda e, d=d: self._wheel(d if d else (-1 if e.delta > 0 else 1)))

    # ---------------------------------------------------------------- 顯示
    def show(self):
        self.shown = True
        self._place()
        tk.Misc.lift(self)
        self.focus_set()
        self._draw()

    def _place(self):
        r = self.app.root
        r.update_idletasks()
        top = self.app.header.winfo_y() + self.app.header.winfo_height()
        bottom = max(0, r.winfo_height() - self.app.status_bar.winfo_y())
        self.place(x=0, y=top, relwidth=1, relheight=1, height=-(top + bottom))

    def hide(self):
        if self.shown:
            self.shown = False
            self.place_forget()
            self.app.state["home_seen"] = True
            self.app.save_state_soon()

    def _wheel(self, d):
        if self._tall:
            self.yview_scroll(d, "units")

    # ---------------------------------------------------------------- 畫
    def _soon(self):
        if self._job is None and self.shown:
            self._job = self.after(30, self._draw)

    def _text(self, x, y, text, size, color, bold=False, width=None, anchor="nw"):
        if self._in_pic and self._tiny:
            return None
        kw = {"width": width} if width else {}
        return self.create_text(x, y, text=text, font=T.font_exact(size, "bold" if bold else "normal"), fill=color, anchor=anchor,
                                justify="left", **kw)

    def _mfont(self, size):
        from tkinter import font as tkfont
        k = self.__dict__.setdefault("_mf", {})
        if size not in k:
            k[size] = tkfont.Font(root=self, font=T.font_exact(size))
        return k[size]

    def _round(self, x0, y0, x1, y1, r, **kw):
        p = []
        for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
            for k in range(0, 91, 15):
                a = math.radians(a0 + k)
                p += [cx + r * math.cos(a), cy + r * math.sin(a)]
        return self.create_polygon(p, **kw)

    _tall = _tiny = _in_pic = False

    def _draw(self):
        self._job = None
        if not self.shown:
            return
        self.delete("all")
        self.boxes = []
        hd = self.app.header
        if self.winfo_y() != hd.winfo_y() + hd.winfo_height():       # 視窗變窄，上面那一列變矮了：位置跟著改
            self._place()
        W, H, px = self.winfo_width(), self.winfo_height(), T.px
        if W < 60:
            return
        w = min(W - px(40), px(1080))
        x0 = (W - w) // 2
        cols = 3 if w >= px(780) else 2
        gap = px(14)
        cw = (w - gap * (cols - 1)) / cols
        rows = math.ceil(len(CARDS) / cols)
        self._tiny = False
        big = H >= px(620)
        art = px(104 if big else 74)
        ch = art + px(86)
        head = px(84 if big else 70)
        band = px(84)
        work = self.app.recent_work()
        last = px(62) if work else 0
        if work and head + band + px(20) + last + rows * ch + (rows - 1) * gap + px(46) > H:      # 矮的螢幕：小圖縮一點，不用捲
            art, ch = px(56), px(56) + px(80)
            self._tiny = True                              # 小圖縮小時不寫圖裡的字（放不下）
        need = last + head + band + px(20) + rows * ch + (rows - 1) * gap + px(46)
        y = max(px(14), (H - need) // 2 if H > need else px(14))
        self._text(x0, y, "今天想做什麼？", 22 if big else 18, T.TEXT, True)
        self._text(x0, y + px(46 if big else 38), "不知道要按哪個也沒關係：選一個檔案，或點一張卡片。", 10, T.MUTED)
        y += head
        # ---- 一個檔案就好
        blue = T.accent("PPMS")
        i = self._round(x0, y, x0 + w, y + band, px(12), fill=blue["main"], outline="", tags=("band",))
        self.boxes.append((x0, y, x0 + w, y + band, "file", i, blue["main"], T.mix_color(blue["main"], "#000000", 0.14)))
        self._text(x0 + px(22), y + px(16), "選一個量測檔，幫我看  →", 15, "#ffffff", True)
        self._text(x0 + px(22), y + px(48), "不用知道是什麼儀器量的：自動認、自動算、用一句話告訴你結果　·　PPMS／SQUID .dat、Raman .txt .wdf、AFM .tiff .spm .gwy", 9,
                   T.mix_color("#ffffff", blue["main"], 0.15), width=w - px(44))
        y += band + px(20)
        # ---- 接著上次（看過自己的檔之後才有）
        if work:
            self._text(x0, y - px(6), "接著上次", 10, T.TEXT, True)
            y += px(16)
            bw = (w - gap * 2) / 3
            for k, d in enumerate(work):
                bx = x0 + k * (bw + gap)
                a = T.accent(d["key"])
                i = self._round(bx, y, bx + bw, y + px(32), px(8), fill=T.CARD, outline=T.BORDER, width=1)
                self.boxes.append((bx, y, bx + bw, y + px(32), ("work", d), i, T.BORDER, a["main"]))
                self.create_rectangle(bx + px(10), y + px(11), bx + px(20), y + px(21), fill=a["main"], outline="")
                f9, f8 = self._mfont(9), self._mfont(8)
                when = nice_time(d.get("t"))
                tw = f8.measure(when)
                self._text(bx + bw - px(10), y + px(9), when, 8, T.FAINT, anchor="ne")
                self._text(bx + px(28), y + px(8), fit_text(f9.measure, os.path.splitext(os.path.basename(d["path"]))[0], bw - tw - px(48)), 9, T.TEXT)
            y += last - px(16)
        # ---- 六張卡片
        for k, (key, title, desc, pic) in enumerate(CARDS):
            cx = x0 + (k % cols) * (cw + gap)
            cy = y + (k // cols) * (ch + gap)
            a = T.accent("Samples" if key == "story" else key)
            i = self._round(cx, cy, cx + cw, cy + ch, px(12), fill=T.CARD, outline=T.BORDER, width=1)
            self.boxes.append((cx, cy, cx + cw, cy + ch, key, i, T.BORDER, a["main"]))
            self._round(cx + px(10), cy + px(10), cx + cw - px(10), cy + art, px(8), fill=T.mix_color(a["main"], T.CARD, 0.91), outline="")
            self._in_pic = True
            getattr(self, "_pic_" + pic)(cx + px(22), cy + px(18), cw - px(44), art - px(26), a["main"])
            self._in_pic = False
            self._text(cx + px(16), cy + art + px(9), title, 12, a["text"], True)
            self._text(cx + px(16), cy + art + px(34), desc, 9, T.MUTED, width=cw - px(32))
        y += rows * ch + (rows - 1) * gap + px(14)
        t = self._text(x0 + w, y, "直接進軟體 →", 10, T.accent("PPMS")["text"], anchor="ne")
        b = self.bbox(t)
        self.boxes.append((b[0] - 8, b[1] - 6, b[2] + 8, b[3] + 6, "skip", None, None, None))
        self._text(x0, y, "之後按左上角的 Magic Tool 圖示可以回到這裡", 9, T.FAINT)
        end = y + px(34)
        self._tall = end > H
        self.configure(scrollregion=(0, 0, W, max(end, H)), yscrollincrement=px(24))
        if not self._tall:
            self.yview_moveto(0)

    # ---- 小圖（都在 x, y, w, h 的框裡；c = 這一頁的主色）
    def _pic_stack(self, x, y, w, h, c):
        n = 5
        for k, col in enumerate(("#7dd3fc", "#64748b", "#c4b5fd", "#7dd3fc")):
            hh = h * 0.16
            yy = y + h * 0.94 - (k + 1) * hh
            self.create_rectangle(x + w * (0.03 + 0.02 * k), yy, x + w * (0.42 - 0.02 * k), yy + hh - 1, fill=col, outline="")
        self.create_rectangle(x + w * 0.30, y + h * 0.12, x + w * 0.37, y + h * 0.94, fill="#fbbf24", outline="")
        yy = y + h * 0.5
        self.create_line(x + w * 0.52, yy, x + w, yy, fill=T.mix_color(c, T.CARD, 0.5), width=2)
        for k in range(n):
            xx, r = x + w * (0.52 + 0.48 * k / (n - 1)), h * (0.085 if k < n - 1 else 0.13)
            self.create_oval(xx - r, yy - r, xx + r, yy + r, fill=c, outline=T.CARD, width=2)

    def _axes(self, x, y, w, h):
        self.create_line(x, y, x, y + h, x + w, y + h, fill=T.mix_color(T.MUTED, T.CARD, 0.4), width=1)

    def _curve(self, x, y, w, h, f, c, n=120, width=2):
        p = []
        for k in range(n + 1):
            u = k / n
            p += [x + w * u, y + h * (1 - f(u))]
        self.create_line(p, fill=c, width=T.px(width), smooth=False)

    def _pic_tc(self, x, y, w, h, c):
        self._axes(x, y, w, h)
        f = lambda u: 0.02 + (0.42 + 0.42 * max(0, u - 0.3)) / (1 + math.exp(-(u - 0.3) * 90))    # noqa: E731
        self._curve(x, y, w, h, f, c)
        self.create_line(x + w * 0.3, y, x + w * 0.3, y + h, fill="#e4572e", dash=(3, 3))
        r = T.px(5)
        self.create_oval(x + w * 0.3 - r, y + h * (1 - f(0.3)) - r, x + w * 0.3 + r, y + h * (1 - f(0.3)) + r, fill="#e4572e", outline=T.CARD)
        self._text(x + w * 0.3 + T.px(8), y + h * 0.66, "Tc", 11, "#e4572e", True)

    def _pic_raman(self, x, y, w, h, c):
        self._axes(x, y, w, h)
        pk = lambda u, m, g, a: a / (1 + ((u - m) / g) ** 2)                                     # noqa: E731
        self._curve(x, y, w, h, lambda u: 0.06 + pk(u, 0.24, 0.012, 0.36) + pk(u, 0.78, 0.018, 0.82), c, n=300)
        self._text(x + w * 0.24 + T.px(6), y + h * 0.42, "G", 10, c, True)
        self._text(x + w * 0.78 - T.px(8), y + h * 0.05, "2D", 10, c, True, anchor="ne")

    def _pic_afm(self, x, y, w, h, c):
        self._axes(x, y, w, h)
        f = lambda u: 0.14 + 0.62 / (1 + math.exp(-(u - 0.3) * 80)) - 0.62 / (1 + math.exp(-(u - 0.72) * 80)) + 0.012 * math.sin(u * 160)  # noqa: E731
        self._curve(x, y, w, h, f, c, n=240)
        xx = x + w * 0.5
        self.create_line(xx, y + h * 0.26, xx, y + h * 0.85, fill="#e4572e", arrow="both", width=T.px(1.5))
        self._text(xx + T.px(7), y + h * 0.46, "48.5 nm", 10, "#e4572e", True)

    def _pic_flake(self, x, y, w, h, c):
        cx, cy = x + w * 0.5, y + h * 0.52
        gold = "#eab308"
        for sx in (-1, 1):
            for k, dy in enumerate((-0.36, 0.36)):
                xx, yy = x + (w * 0.04 if sx < 0 else w * 0.96), cy + h * dy
                x1 = cx + sx * w * (0.10 if k == 0 else 0.05)
                self.create_line(xx, yy, cx + sx * w * 0.26, yy, x1, cy + h * dy * 0.25, fill=gold, width=T.px(5), joinstyle="round")
                s = h * 0.11
                self.create_rectangle(xx - s, yy - s, xx + s, yy + s, fill=gold, outline="")
        p = []
        for k in range(9):
            a = 2 * math.pi * k / 9
            r = (1.0, 0.82, 1.08, 0.9, 1.0, 1.1, 0.86, 1.02, 0.92)[k]
            p += [cx + w * 0.13 * r * math.cos(a), cy + h * 0.24 * r * math.sin(a)]
        self.create_polygon(p, fill=T.mix_color(c, T.CARD, 0.25), outline=c, width=T.px(1.5), smooth=True)

    def _pic_etch(self, x, y, w, h, c):
        self._axes(x, y, w, h)
        self._curve(x, y, w, h, lambda u: max(0.0, 0.98 * (u - 0.05)), c)
        for u, d in ((0.25, 0.03), (0.42, -0.03), (0.62, 0.02)):
            xx, yy, r = x + w * u, y + h * (1 - 0.98 * (u - 0.05) - d), T.px(3.5)
            self.create_oval(xx - r, yy - r, xx + r, yy + r, fill=c, outline=T.CARD)
        xs, ys = x + w * 0.8, y + h * (1 - 0.735)
        self.create_line(x, ys, xs, ys, xs, y + h, fill="#0f766e", dash=(3, 3))
        self._text(xs, ys, "★", 13, "#0f766e", True, anchor="center")
        self._text(xs + T.px(6), y + h * 0.62, "42 秒", 10, "#0f766e", True)

    # ---------------------------------------------------------------- 操作
    def _at(self, e):
        x, y = self.canvasx(e.x), self.canvasy(e.y)
        return next((b for b in self.boxes if b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)

    def _light(self, b):
        if b is self.hot:
            return
        for q, on in ((self.hot, False), (b, True)):
            if q is not None and q[5] is not None:
                try:
                    if q[4] == "file":
                        self.itemconfigure(q[5], fill=q[7] if on else q[6])
                    else:
                        self.itemconfigure(q[5], outline=q[7] if on else q[6], width=2 if on else 1)
                except tk.TclError:
                    pass
        self.hot = b
        self.configure(cursor="hand2" if b else "")

    def _move(self, e):
        self._light(self._at(e))

    def _click(self, e):
        b = self._at(e)
        if b is not None:
            self.go(b[4])

    def go(self, what):
        """點了哪一張卡片（自我測試也直接叫這個）。"""
        app = self.app
        if what == "file":
            return app.pick_any()
        if isinstance(what, tuple):                               # 接著上次
            return app.open_work(what[1])
        self.hide()
        if what == "skip":
            return None
        if what == "story":
            return app.open_story()
        return app.start_task(what)
