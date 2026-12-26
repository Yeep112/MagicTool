"""首頁「今天想做什麼？」（v0.104.0）：第一次打開軟體看到的畫面；之後按左上角的 Magic Tool 圖示隨時回來。

以前第一次打開直接是 PPMS 的三欄畫面：十個分析、一排按鈕，不知道從哪裡開始。這裡只有兩件事：
  1. 「選一個檔案，幫我看」：自動認出是哪一種量測、用合適的分析畫出來（core/suggest.py）。
  2. 六張卡片：每張 = 一件要做的事，小圖是用畫的；那一頁還沒有資料時會先開範例資料。
整頁畫在一張畫布上（只有一個元件），用到才建，不影響切頁速度；放不下時可以捲動。
v0.106.0：最上面是一張「顯微鏡下的薄片」（顏色是算出來的干涉色），卡片的插圖在 art.py。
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
        self._pics, self._used = {}, {}
        self._real, self._asked, self._work_items, self._work = {}, set(), {}, []      # 「接著上次」每個檔自己的圖
        self.shown = False
        self._tip_text = ""
        self.bind("<Configure>", lambda e: self._soon())
        app.header.bind("<Configure>", lambda e: self._soon(), add="+")      # v0.116：視窗變窄 → 上面那一列變矮，這裡要跟著往上
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", lambda e: self._light(None))
        self.bind("<Button-1>", self._click)
        self.bind("<Escape>", lambda e: self.hide())
        for seq, d in (("<MouseWheel>", None), ("<Button-4>", -1), ("<Button-5>", 1)):
            self.bind(seq, lambda e, d=d: self._wheel(d if d else (-1 if e.delta > 0 else 1)))

    # ---------------------------------------------------------------- 顯示
    def show(self):
        self.shown = True
        self._real, self._asked = {}, set()                # 檔案可能改過了：重新拿（讀過的有快取，很快）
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
        kw = {"width": width} if width else {}
        return self.create_text(x, y, text=text, font=T.font_exact(size, "bold" if bold else "normal"), fill=color, anchor=anchor,
                                justify="left", **kw)

    def _mfont(self, size, bold=False):
        from tkinter import font as tkfont
        k = self.__dict__.setdefault("_mf", {})
        if (size, bold) not in k:
            k[size, bold] = tkfont.Font(root=self, font=T.font_exact(size, "bold" if bold else "normal"))
        return k[size, bold]

    _tall = False

    def _img(self, key, make):
        """這張畫布用到的圖（留著參考；換大小就丟掉舊的）。"""
        im = self._pics.get(key)
        if im is None:
            from PIL import ImageTk
            im = ImageTk.PhotoImage(make(), master=self)
        self._used[key] = im
        return im

    def _draw(self):
        self._job = None
        if not self.shown:
            return
        from . import art as A
        from . import skin as K
        self.delete("all")
        self.boxes = []
        self._work_items = {}
        self._pics, self._used = getattr(self, "_used", {}), {}
        hd = self.app.header
        if self.winfo_y() != hd.winfo_y() + hd.winfo_height():       # 視窗變窄，上面那一列變矮了：位置跟著改
            self._place()
        W, H, px = self.winfo_width(), self.winfo_height(), T.px
        if W < 60:
            return
        w = min(W - px(40), px(1120))
        x0 = (W - w) // 2
        cols = 3 if w >= px(780) else 2
        gap = px(16)
        cw = (w - gap * (cols - 1)) // cols
        rows = math.ceil(len(CARDS) / cols)
        work = self.app.recent_work(4 if w >= px(1000) else 3)
        ph = px(74) if H >= px(690) and cols == 3 else 0            # 「接著上次」每張卡片的圖多高（矮的螢幕只留一行字）
        last = (px(66) if not ph else ph + px(92)) if work else 0
        self._work = []
        text_h = px(78)                                             # 卡片下半：標題＋說明
        foot = px(40)
        # 高度分配：先給卡片的字，剩下的大圖和插圖分（矮的螢幕插圖縮小，不用捲）
        spare = H - (last + rows * text_h + (rows - 1) * gap + foot + px(20))
        top = min(max(int(spare * 0.46), px(150)), px(250))
        art = min(max(int((spare - top) / rows), px(54)), px(132))
        ch = art + text_h
        # ---- 大圖：顯微鏡下的薄片（顏色是算出來的干涉色）
        hero = self.create_image(0, 0, anchor="nw", image=self._img(("hero", W, top), lambda: A.hero(W, top)))
        self.tag_lower(hero)
        big = top >= px(190)
        size = 26 if big else 20
        ty = (top - px(118 if big else 100)) // 2
        self._text(x0, ty, "今天想做什麼？", size, "#ffffff", True)
        ty += px(50 if big else 40)
        self._text(x0, ty, "選一個量測檔，自動認、自動算，用一句話告訴你結果。", 10, "#eae6f7",
                   width=min(w, px(470)) if W < px(1000) else None)
        ty += px(30 if big else 24) + (px(16) if W < px(700) else 0)
        f = self._mfont(12, True)
        t = "選一個量測檔，幫我看"
        bw, bh = f.measure(t) + px(66), px(42)
        i = K.rr(self, x0, ty, x0 + bw, ty + bh, "#ffffff", r=px(10), on=False)
        self.boxes.append((x0, ty, x0 + bw, ty + bh, "file", i, "#ffffff", "#e3f6fb"))
        self.create_image(x0 + px(20), ty + bh // 2, image=K.I.photo(self, "search", px(17), A.INK, on="#ffffff"), anchor="w")
        self.create_text(x0 + px(46), ty + bh // 2, text=t, font=f, fill=A.INK, anchor="w")
        fx = x0 + bw + px(16)
        if W >= px(1000):                                           # 支援哪些檔（寬的時候放按鈕右邊）
            self._text(fx, ty + px(6), "PPMS／SQUID .dat、Raman .txt .wdf\nAFM .tiff .spm .gwy", 8, "#d9d3ee")
        y = top + px(18)
        # ---- 接著上次（看過自己的檔之後才有）
        if work:
            self._text(x0, y - px(4), "接著上次", 10, T.TEXT, True)
            y += px(18)
            n = max(len(work), 4 if w >= px(1000) else 3)
            bw = (w - gap * (n - 1)) // n
            for k, d in enumerate(work):
                bx = x0 + k * (bw + gap)
                a = T.accent(d["key"])
                if ph:
                    self._work_card(d, bx, y, bw, ph, a)
                    continue
                i = K.rr(self, bx, y, bx + bw, y + px(34), T.CARD, T.BORDER, r=px(8))
                self.boxes.append((bx, y, bx + bw, y + px(34), ("work", d), i, T.BORDER, a["main"]))
                K.rr(self, bx + px(10), y + px(12), bx + px(20), y + px(22), a["main"], r=px(3), on=T.CARD)
                f9, f8 = self._mfont(9), self._mfont(8)
                when = nice_time(d.get("t"))
                tw = f8.measure(when)
                self._text(bx + bw - px(10), y + px(10), when, 8, T.MUTED, anchor="ne")
                self._text(bx + px(28), y + px(9), fit_text(f9.measure, os.path.splitext(os.path.basename(d["path"]))[0], bw - tw - px(48)), 9, T.TEXT)
            y += last - px(18)
        # ---- 六張卡片
        r = px(12)
        for k, (key, title, desc, pic) in enumerate(CARDS):
            cx = x0 + (k % cols) * (cw + gap)
            cy = y + (k // cols) * (ch + gap)
            a = T.accent("Samples" if key == "story" else key)
            c = T.mix_color(a.get("bright") or a["main"], "#ffffff", 0.0 if a.get("bright") and key not in ("SQUID",) else 0.25)
            im = self._img(("card", pic, cw, ch, art, c, T.CARD), lambda p=pic, c=c: A.card(p, cw, ch, art, r, c, T.CARD, T.BORDER))
            i = self.create_image(cx, cy, anchor="nw", image=im)
            hot = lambda p=pic, c=c, m=a["main"]: A.card(p, cw, ch, art, r, c, T.CARD, m, max(2, px(2)))        # noqa: E731
            self.boxes.append((cx, cy, cx + cw, cy + ch, key, i, im, (("hot", pic, cw, ch, art, c, T.CARD), hot)))
            self._text(cx + px(16), cy + art + px(13), title, 12, T.TEXT, True)
            self._text(cx + px(16), cy + art + px(40), fit_text(self._mfont(9).measure, desc, cw - px(32)), 9, T.MUTED)
        y += rows * ch + (rows - 1) * gap + px(12)
        ft = self._mfont(10, True)
        sw = ft.measure("直接進軟體") + px(24)
        i = K.rr(self, x0 + w - sw - px(16), y - px(5), x0 + w, y + px(23), T.BG, r=px(7))
        self.boxes.append((x0 + w - sw - px(16), y - px(5), x0 + w, y + px(23), "skip", i, T.BG, T.BTN_HOVER))
        K.label(self, x0 + w - sw - px(8), y - px(5), x0 + w - px(24), y + px(23), "直接進軟體", ft, T.accent("_")["text"], on=T.BG)
        self.create_image(x0 + w - px(8), y + px(9), image=K.I.photo(self, "right", px(14), T.accent("_")["text"], on=T.BG), anchor="e")
        self._text(x0, y, "之後按左上角的 Magic Tool 圖示可以回到這裡", 9, T.MUTED)
        end = y + px(30)
        self._pics = {}
        self._tall = end > H
        self.configure(scrollregion=(0, 0, W, max(end, H)), yscrollincrement=px(24))
        if not self._tall:
            self.yview_moveto(0)

    def _work_card(self, d, x, y, w, ph, a):
        """v0.116：「接著上次」的一張卡片：這筆資料自己的圖、檔名、上次用的分析、什麼時候。圖在背景讀，先放那一頁的圖。"""
        from . import art as A
        from . import quicklook as QL
        from . import skin as K
        px = T.px
        pad, h = px(6), ph + px(56)
        i = K.rr(self, x, y, x + w, y + h, T.CARD, T.BORDER, r=px(8))
        self.boxes.append((x, y, x + w, y + h, ("work", d), i, T.BORDER, a["main"]))
        key, path, pw = d["key"], d["path"], w - 2 * pad
        k = ("work", path, pw, ph)
        have = self._real.get(k)
        c = T.mix_color(a.get("bright") or a["main"], "#ffffff", 0.1)
        im = have or self._img(("workart", key, pw, ph, c), lambda: A.picture(A.START.get(key, "stack"), pw, ph, c))
        it = self.create_image(x + pad, y + pad, anchor="nw", image=im)
        self._work.append((x + pad, y + pad, pw, ph))
        read = self.app.state.get("list_thumbs", True) is not False and not getattr(self.app, "low_power", False)
        if have is None and read and k not in self._asked and key in ("PPMS", "SQUID", "Raman", "AFM"):
            self._asked.add(k)

            def work():
                pic = QL.get(self.app, key, path, pw, ph, big=QL.HOME_BIG)[0]
                if pic is not None:
                    self.app.post(("call", lambda: self._got(k, pic)))
            self.app.submit(work)
        self._work_items[k] = it
        f10, f8 = self._mfont(10, True), self._mfont(8)
        when = nice_time(d.get("t"))
        name = os.path.splitext(os.path.basename(path))[0]
        self._text(x + pad + px(4), y + pad + ph + px(7), fit_text(f10.measure, name, w - px(20)), 10, T.TEXT, True)
        y2 = y + pad + ph + px(28)
        self._text(x + w - pad - px(4), y2, when, 8, T.MUTED, anchor="ne")
        what = d.get("analysis") or {"AFM": "AFM 影像", "Flake": "Flake 設計"}.get(key, key)
        self._text(x + pad + px(4), y2, fit_text(f8.measure, what, w - f8.measure(when) - px(30)), 8, a["text"])

    def _got(self, k, pic):
        """背景讀好了：換上那筆資料自己的圖。"""
        from PIL import ImageTk
        try:
            if not self.winfo_exists():
                return
            self._real[k] = ImageTk.PhotoImage(pic, master=self)
            if self.shown and k in self._work_items:
                self.itemconfigure(self._work_items[k], image=self._real[k])
        except tk.TclError:
            pass

    def cover(self, d, origin, scale):
        """AI 連線的截圖：「接著上次」的圖塗掉（現在沒有打開的檔案，AI 不該看到內容）。"""
        x0, y0 = self.winfo_rootx() - origin[0] - self.canvasx(0), self.winfo_rooty() - origin[1] - self.canvasy(0)
        for x, y, w, h in getattr(self, "_work", []):
            d.rectangle([(x0 + x) * scale, (y0 + y) * scale, (x0 + x + w) * scale, (y0 + y + h) * scale], fill=T.CARD)

    # ---------------------------------------------------------------- 操作
    def _at(self, e):
        x, y = self.canvasx(e.x), self.canvasy(e.y)
        return next((b for b in self.boxes if b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)

    def _light(self, b):
        if b is self.hot:
            return
        from . import skin as K
        for q, on in ((self.hot, False), (b, True)):
            if q is not None and q[5] is not None:
                x0, y0, x1, y1, what, item, c0, c1 = q
                try:
                    if what in ("file", "skip"):
                        K.rr_set(self, item, x1 - x0, y1 - y0, c1 if on else c0, r=T.px(10 if what == "file" else 7), on=False if what == "file" else None)
                    elif isinstance(what, tuple):
                        K.rr_set(self, item, x1 - x0, y1 - y0, T.CARD, c1 if on else c0, r=T.px(8))
                    else:                                    # 卡片：框變成那一頁的顏色
                        self.itemconfigure(item, image=self._img(*c1) if on and c1[0] not in self._used else (self._used[c1[0]] if on else c0))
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
