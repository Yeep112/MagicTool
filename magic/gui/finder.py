"""⌕ 我想要…（F1 / Ctrl+K）：打幾個字找功能，帶你過去（v0.116.0 重做）。

以前是一張像試算表的清單：七百個功能只有字，右邊的說明還被切掉。現在上面是搜尋框，下面一排是頁面（點了只看那一頁），
左邊每一列有圖示、名稱、一句話、快捷鍵；右邊直接看到選到的那個功能在做什麼（說明卡片的圖）、在哪裡、按什麼鍵。
清單畫在一張畫布上，只畫看得到的那幾列，七百個和七個一樣快。
"""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk

from ..core.panes import fit_text
from . import guide, tips
from . import icons as I
from . import skin as K
from . import theme as T
from .canvas_rows import MFont
from .guide import DIALOG_OPEN, MEAS, PAGE_NAMES, build_index, new_items

EXAMPLES = "例如：厚度、Tc、DXF、存圖；樣品編號、檔名也可以"
# 按鈕自己沒有圖示時，用那一頁的
PAGE_ICON = {"PPMS": "R–T 與 Tc", "SQUID": "M–H 迴線", "Raman": "光譜檢視", "Etching": "蝕刻速率趨勢", "AFM": "ruler", "Samples": "layers",
             "Flake": "target", "App": "gear", "_meas": "曲線檢視"}
LABEL_ICON = {"只看圖": "expand", "複製圖": "copy", "把檔案拖進視窗": "down"}
KIND_ICON = {"settings": "gear", "help": "book", "home": "home", "story": "play", "status_log": "list"}
NAME_KEY = {v: k for k, v in PAGE_NAMES.items()}
DATA = "樣品與檔案"


def page_key(entry):
    """這個功能屬於哪一頁（小視窗裡的 → 打開它的那一頁）→ "PPMS"、"App"、"_meas"…"""
    scope = entry[3]
    return DIALOG_OPEN[scope][0] if scope in DIALOG_OPEN else scope if scope in PAGE_NAMES else "App"


def icon_of(entry):
    kind, arg = entry[4]
    if kind in ("sample", "file"):                           # v0.118：找到的樣品、檔案
        return "layers" if kind == "sample" else PAGE_ICON.get(entry[3], "file")
    if kind == "analysis" and I.mask(str(arg), 16) is not None:
        return str(arg)
    if entry[0] in LABEL_ICON:
        return LABEL_ICON[entry[0]]
    if kind == "button":
        name = I.split(str(arg))[0]
        if name:
            return name
    return KIND_ICON.get(kind) or PAGE_ICON.get(page_key(entry), "gear")


def colors_of(key):
    """這一頁的（主色、淡底、淡底上的字色）。"""
    a = T.accent(key if key in T.ACCENTS else None)
    return a["main"], a["soft"], a["text"]


def feature_art(name, w, h, color):
    """分析功能的圖：把它自己的小圖放大，畫在和小圖、首頁同一種深色方格上。→ PIL（RGB）"""
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.new("RGB", (w, h), T.INK_ART)
    d = ImageDraw.Draw(im)
    grid = T.mix_color(T.INK_ART, "#ffffff", 0.08)
    step = max(h // 5, 8)
    for x in range(step, w, step):
        d.line((x, 0, x, h), fill=grid)
    for y in range(step, h, step):
        d.line((0, y, w, y), fill=grid)
    s = int(h * (0.72 if name in I.FEATURE else 0.5))
    m = I.mask(name, s) or I.mask("gear", s)
    at = ((w - s) // 2, (h - s) // 2)
    hot = T.mix_color(color, "#ffffff", 0.35)
    glow = Image.new("L", (w, h), 0)
    glow.paste(m, at)
    im.paste(Image.new("RGB", (w, h), color), (0, 0), glow.filter(ImageFilter.GaussianBlur(h / 22)).point(lambda v: int(v * 0.8)))
    im.paste(Image.new("RGB", (s, s), hot), at, m)
    return im


class ResultList(tk.Canvas):
    """功能清單。用起來像 Treeview（get_children、item、set、selection…），可是自己畫：一列兩行字、有圖示、有快捷鍵。
    lines = [("g", id, 名稱, 幾個, 開著嗎)] 或 [("e", id, 功能, 用過幾次, 是不是新的)]"""

    def __init__(self, parent, on_select, on_go, on_toggle):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, bd=0, width=T.px(300), height=T.px(200), yscrollincrement=T.px(12))
        self.on_select, self.on_go, self.on_toggle = on_select, on_go, on_toggle
        self.lines, self._y, self._sel, self._hover, self.query = [], [0], None, None, ""
        self._groups, self._where = {}, {}
        self._f = {k: MFont(root=self, font=T.font(*v)) for k, v in {"t": (10, "bold"), "d": (9,), "g": (9, "bold"), "k": (8,)}.items()}
        self.h_row = max(T.px(44), self._f["t"].metrics("linespace") + self._f["d"].metrics("linespace") + T.px(12))
        self.h_head = self._f["g"].metrics("linespace") + T.px(16)
        self._job = None
        self.bind("<Configure>", lambda e: self._soon(), add="+")
        self.bind("<Button-1>", self._click)
        self.bind("<Double-1>", lambda e: self.on_go() if self._entry_at(e.y) else None)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self.bind("<Destroy>", lambda e: self._cancel(), add="+")

    # ---------------------------------------------------------------- 資料
    def fill(self, groups, rows, query=""):
        """groups = [(id, 名稱, 開著嗎, [列…])]；rows = 沒有分組的列。列 = (id, 功能, 用過幾次, 新的)。"""
        self.query = query
        self._groups = {g[0]: dict(name=g[1], open=g[2], rows=list(g[3])) for g in groups}
        self._flat = list(rows)
        self._sel = self._hover = None
        self._rebuild()
        self.yview_moveto(0)

    def _rebuild(self):
        self.lines = []
        for gid, g in self._groups.items():
            self.lines.append(("g", gid, g["name"], len(g["rows"]), g["open"]))
            if g["open"]:
                self.lines += [("e", *r) for r in g["rows"]]
        self.lines += [("e", *r) for r in self._flat]
        self._y = [0]
        for ln in self.lines:
            self._y.append(self._y[-1] + (self.h_head if ln[0] == "g" else self.h_row))
        self._where = {ln[1]: i for i, ln in enumerate(self.lines)}
        self.configure(scrollregion=(0, 0, 1, max(self._y[-1] + T.px(6), 1)))
        self._soon()

    def get_children(self, parent=""):
        if parent:
            return tuple(r[0] for r in self._groups[parent]["rows"])
        return tuple(self._groups) + tuple(r[0] for r in self._flat)

    def _row(self, iid):
        for r in self._flat + [r for g in self._groups.values() for r in g["rows"]]:
            if r[0] == iid:
                return r
        return None

    def item(self, iid, option=None, **kw):
        if "open" in kw:
            if self._groups[iid]["open"] != bool(kw["open"]):
                self._groups[iid]["open"] = bool(kw["open"])
                self._rebuild()
            return None
        if iid in self._groups:
            g = self._groups[iid]
            return {"open": g["open"], "text": f"{g['name']}（{len(g['rows'])}）"}[option]
        r = self._row(iid)
        return {"open": False, "text": ("✸ " if r[3] else "") + r[1][0]}[option]

    def set(self, iid, column):
        from . import featuremap
        r = self._row(iid)
        return {"n": r[2] or "", "w": r[1][1], "k": featuremap.keys_of(r[1]), "d": r[1][2].split("　")[0]}[column]

    def visible(self):
        """看得到的列（收起來的組不算它裡面的）。"""
        return [ln[1] for ln in self.lines]

    def selection(self):
        return (self._sel,) if self._sel is not None else ()

    def selection_set(self, iid):
        if iid != self._sel:
            self._sel = iid
            self._soon()
        self.on_select()

    def see(self, iid):
        i = self._where.get(iid)
        if i is None:
            return
        top, h, all_ = self.canvasy(0), self.winfo_height(), max(self._y[-1] + T.px(6), 1)
        y0, y1 = self._y[i], self._y[i + 1]
        if y0 < top:
            self.yview_moveto(y0 / all_)
        elif y1 > top + h:
            self.yview_moveto((y1 - h + T.px(12)) / all_)

    # ---------------------------------------------------------------- 滑鼠
    def _at(self, y):
        import bisect
        y = self.canvasy(y)
        i = bisect.bisect_right(self._y, y) - 1
        return self.lines[i] if 0 <= i < len(self.lines) and y < self._y[-1] else None

    def _entry_at(self, y):
        ln = self._at(y)
        return ln if ln is not None and ln[0] == "e" else None

    def _click(self, e):
        ln = self._at(e.y)
        if ln is None:
            return
        self.selection_set(ln[1])
        if ln[0] == "g":
            self.on_toggle(ln[1])

    def _own_wheel(self, e):
        """滑鼠在清單上轉滾輪（widgets.wheel_dispatch 會叫）：一格大約一列。"""
        from .widgets import wheel_units
        n = wheel_units(e)
        if n and self._y[-1] > self.winfo_height():
            self.yview_scroll(4 if n > 0 else -4, "units")

    def _motion(self, e):
        ln = self._at(e.y)
        self._set_hover(ln[1] if ln else None)

    def _set_hover(self, iid):
        if iid != self._hover:
            self._hover = iid
            self.configure(cursor="hand2" if iid else "")
            self._soon()

    # ---------------------------------------------------------------- 畫
    def yview(self, *a):
        r = super().yview(*a)
        if a:
            self._soon()
        return r

    def yview_moveto(self, f):
        super().yview_moveto(f)
        self._soon()

    def yview_scroll(self, n, what):
        super().yview_scroll(n, what)
        self._soon()

    def _cancel(self):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _soon(self):
        if self._job is None:
            self._job = self.after_idle(self.paint)

    def paint(self):
        import bisect
        self._job = None
        try:
            w, h = self.winfo_width(), self.winfo_height()
        except tk.TclError:
            return
        if w < T.px(60):
            return
        self.delete("all")
        top = self.canvasy(0)
        for i in range(max(bisect.bisect_right(self._y, top) - 1, 0), len(self.lines)):
            if self._y[i] > top + h:
                break
            (self._head if self.lines[i][0] == "g" else self._line)(self.lines[i], self._y[i], w)

    def _head(self, ln, y, w):
        _k, gid, name, n, is_open = ln
        f, on = self._f["g"], gid in (self._sel, self._hover)
        x, mid = T.px(10), y + self.h_head / 2 + T.px(2)
        bg = T.SUBTLE if on else T.CARD
        if on:
            K.rr(self, T.px(4), y + T.px(3), w - T.px(4), y + self.h_head, T.SUBTLE, r=T.px(8))
        self.create_image(x + T.px(6), mid, image=I.photo(self, "cdown" if is_open else "cright", T.px(12), T.MUTED, on=bg))
        text = name.lstrip("★ ")
        x += T.px(20)
        if name.startswith("★"):
            self.create_image(x + T.px(6), mid, image=I.photo(self, "starfill", T.px(13), T.WARNING, on=bg))
            x += T.px(18)
        else:
            main = colors_of(NAME_KEY.get(name))[0]
            K.rr(self, x, mid - T.px(4), x + T.px(8), mid + T.px(4), main, r=T.px(4), on=bg)
            x += T.px(15)
        self.create_text(x, mid, text=text, font=f, fill=T.TEXT, anchor="w")
        self.create_text(x + f.measure(text) + T.px(8), mid, text=str(n), font=self._f["k"], fill=T.MUTED, anchor="w")

    def _line(self, ln, y, w):
        from . import featuremap
        _k, iid, e, n, new = ln
        on, hov = iid == self._sel, iid == self._hover
        main, soft, text = colors_of(page_key(e))
        bg = soft if on else T.HOVER if hov else T.CARD
        h = self.h_row
        if on or hov:
            K.rr(self, T.px(4), y + 1, w - T.px(4), y + h - 1, bg, r=T.px(9))
        s = T.px(30)
        x, ty = T.px(12), y + (h - s) / 2
        tile = main if on else soft
        K.rr(self, x, ty, x + s, ty + s, tile, r=T.px(8), on=bg)
        im = I.photo(self, icon_of(e), T.px(18), "#ffffff" if on else main, on=tile)
        if im is not None:
            self.create_image(x + s / 2, ty + s / 2, image=im)
        x += s + T.px(10)
        right = w - T.px(14)
        ft, fd, fk = self._f["t"], self._f["d"], self._f["k"]
        for k in reversed(featuremap.keys_of(e).split(" / ")[:2]):       # 快捷鍵：像鍵盤的小方塊
            if k and right - x > T.px(200):
                kw = fk.measure(k) + T.px(12)
                kh = fk.metrics("linespace") + T.px(5)
                cy = y + h / 2
                K.rr(self, right - kw, cy - kh / 2, right, cy + kh / 2, T.CARD, T.LINE, r=T.px(5), on=bg)
                self.create_text(right - kw / 2, cy, text=k, font=fk, fill=T.MUTED)
                right -= kw + T.px(6)
        y1 = y + (h - ft.metrics("linespace") - fd.metrics("linespace")) / 2
        t = fit_text(ft.measure, e[0], right - x - (T.px(18) if new else 0), always=True)
        if new:
            self.create_image(x + T.px(6), y1 + ft.metrics("linespace") / 2, image=I.photo(self, "spark", T.px(13), T.WARNING, on=bg))
            x0 = x + T.px(18)
        else:
            x0 = x
        self._title(t, x0, y1, ft, text if on else T.TEXT, main)
        self.create_text(x, y1 + ft.metrics("linespace"), text=fit_text(fd.measure, e[2].split("　")[0], right - x, always=True), font=fd,
                         fill=T.MUTED, anchor="nw")

    def _title(self, t, x, y, f, color, hot):
        """名稱：打的字用那一頁的顏色標出來。"""
        q = next((q for q in sorted(self.query.split(), key=len, reverse=True) if q and q.lower() in t.lower()), "")
        i = t.lower().find(q.lower()) if q else -1
        parts = [(t[:i], color), (t[i:i + len(q)], hot), (t[i + len(q):], color)] if i >= 0 else [(t, color)]
        for s, c in parts:
            if s:
                self.create_text(x, y, text=s, font=f, fill=c, anchor="nw")
                x += f.measure(s)


class PageChips(tk.Canvas):
    """一排頁面：「全部」「PPMS 35」…；點了只看那一頁，放不下換行。"""

    def __init__(self, parent, on_pick):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, bd=0, height=T.px(28), width=T.px(200), cursor="hand2")
        self.on_pick, self.items, self.page = on_pick, [], None
        self._f = MFont(root=self, font=T.font(9, "bold"))
        self._hot, self._last = None, 0
        self.bind("<Configure>", lambda e: e.width != self._last and self.paint(), add="+")
        self.bind("<Button-1>", lambda e: self._pick(e.x, e.y))
        self.bind("<Motion>", lambda e: self._over(self._at(e.x, e.y)))
        self.bind("<Leave>", lambda e: self._over(None))
        self.boxes = []

    def set(self, items, page):
        """items = [(頁名 或 None = 全部, 幾個)]"""
        if (items, page) != (self.items, self.page):
            self.items, self.page = items, page
            self.paint()

    def _at(self, x, y):
        return next((i for i, (x0, y0, x1, y1) in enumerate(self.boxes) if x0 <= x < x1 and y0 <= y < y1), None)

    def _over(self, i):
        if i != self._hot:
            self._hot = i
            self.paint()

    def _pick(self, x, y):
        i = self._at(x, y)
        if i is not None:
            self.on_pick(self.items[i][0])

    def paint(self):
        w = self._last = self.winfo_width()
        if w < 20:
            return
        self.delete("all")
        self.boxes, f = [], self._f
        h, x, y = f.metrics("linespace") + T.px(9), 0, 0
        for i, (page, n) in enumerate(self.items):
            t = f"{page or '全部'} {n}"
            cw = f.measure(t) + T.px(18)
            if x and x + cw > w:
                x, y = 0, y + h + T.px(5)
            main, soft, text = colors_of(NAME_KEY.get(page))
            on = page == self.page
            K.rr(self, x, y, x + cw, y + h, main if on else (soft if i == self._hot else T.CARD), "" if on else T.LINE, r=h // 2)
            self.create_text(x + cw / 2, y + h / 2, text=t, font=f, fill="#ffffff" if on else (text if n else T.FAINT))
            self.boxes.append((x, y, x + cw, y + h))
            x += cw + T.px(5)
        if int(float(self.cget("height"))) != y + h:
            self.configure(height=y + h)


def same_topic(title, card_title):
    """說明卡片的圖是不是在講這個功能：名稱有兩個字連著一樣（中文）或同一個英文字。
    只是卡片裡順便提到的不算（「建議 Hall bar」以前會配到「合併、相減」的圖）。"""
    def bits(s):
        out = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]{1,}", s)}
        for run in re.findall(r"[\u4e00-\u9fff]{2,}", s):
            out |= {run[i:i + 2] for i in range(len(run) - 1)}
        return out - {"一個", "全部", "自己", "怎麼", "這個", "選的"}
    return bool(bits(title) & bits(card_title))


class Preview(tk.Canvas):
    """右邊：選到的那個功能在做什麼（講它的說明卡片的圖；沒有就是它的圖示放大）、在哪裡、快捷鍵、用過幾次。"""

    def __init__(self, parent, app):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, bd=0, width=T.px(270), height=T.px(200))
        self.app, self.entry, self._job, self._pic = app, None, None, None
        self._got, self._asked = {}, set()                    # 樣品、檔案的圖（只在這個視窗開著的時候記著）
        self._f = {k: MFont(root=self, font=T.font(*v)) for k, v in {"t": (12, "bold"), "d": (10,), "k": (9,)}.items()}
        self.bind("<Configure>", lambda e: self._soon(), add="+")

    def show(self, entry, n=0):
        if (entry, n) != self.entry:
            self.entry = (entry, n)
            self._soon()

    def _soon(self):
        if self._job is None:
            self._job = self.after(30, self.paint)              # 一路按 ↓ 時不用每一個都畫

    def _data(self, e, w):
        """樣品、檔案：背景讀好了 → (圖, [說明…])；還沒 → None（讀好會自己重畫）。"""
        key = (e[4], w)
        got = self._got.get(key)
        if got is None and key not in self._asked:
            self._asked.add(key)

            def work():
                from . import datafind
                try:
                    r = datafind.picture(self.app, e, w, int(w * 0.5))
                except Exception:                              # noqa: BLE001（讀不懂的檔：留那一頁的圖）
                    r = (None, [])
                self.app.post(("call", lambda: self._put(key, r)))
            self.app.submit(work)
        return got

    def _put(self, key, r):
        self._got[key] = r
        try:
            if self.winfo_exists():
                self._soon()
        except tk.TclError:
            pass

    def picture(self, e, w):
        """→ (PIL 圖, [圖上的字…])"""
        if e[4][0] in ("sample", "file"):
            got = self._data(e, w)
            if got is not None and got[0] is not None:
                return got[0], []
            return feature_art(icon_of(e), w, int(w / 2), colors_of(page_key(e))[0]), []
        from . import help_art
        from .help_cards import HELP, card_for_entry
        r = card_for_entry(self.app, e) if e[4][0] != "analysis" or I.mask(str(e[4][1]), 16) is None else None
        if r is not None and r[1] is not None:
            title, _text, draw = HELP[r[0]][1][r[1]][:3]
            if same_topic(e[0], title):
                try:
                    return help_art.render(draw, colors_of(r[0])[0], T.CARD, round(w / help_art.W, 3))
                except Exception:                               # noqa: BLE001（圖畫不出來：用下面那一種）
                    pass
        return feature_art(icon_of(e), w, int(w / 2), colors_of(page_key(e))[0]), []       # 分析自己的小圖、按鈕的圖示放大

    def paint(self):
        from PIL import ImageTk

        from . import featuremap
        self._job = None
        try:
            w, h = self.winfo_width(), self.winfo_height()
        except tk.TclError:
            return
        if w < T.px(120) or not self.entry or self.entry[0] is None:
            self.delete("all")
            return
        e, n = self.entry
        self.delete("all")
        main, _soft, text = colors_of(page_key(e))
        pad = T.px(14)
        pw = min(w - 2 * pad, T.px(242))
        im, texts = self.picture(e, pw)
        self._pic = ImageTk.PhotoImage(im, master=self)
        x0 = (w - im.width) // 2
        K.rr(self, 0, 0, w, h, T.SUBTLE, r=T.px(12))
        K.rr(self, x0 - T.px(5), pad - T.px(5), x0 + im.width + T.px(5), pad + im.height + T.px(5), T.CARD, T.BORDER, r=T.px(10), on=T.SUBTLE)
        self.create_image(x0, pad, anchor="nw", image=self._pic)
        for tx, ty, s, anchor, font, color in texts:
            self.create_text(x0 + tx, pad + ty, text=s, anchor=anchor, font=font, fill=color, justify="center" if anchor == "center" else "left")
        y = pad + im.height + T.px(16)
        wrap = w - 2 * pad

        def put(s, f, color, gap):
            nonlocal y
            if y > h - f.metrics("linespace"):
                return
            it = self.create_text(pad, y, text=s.replace(" ", "\u00a0") if f is not self._f["t"] else s, font=f, fill=color, anchor="nw", width=wrap)
            y = self.bbox(it)[3] + gap
        put(e[1].replace(" →", "　›　"), self._f["k"], text, T.px(3))
        put(e[0], self._f["t"], T.TEXT, T.px(8))
        if e[4][0] in ("sample", "file"):
            got = self._data(e, pw)
            for s in (got[1] if got is not None else ["讀取中…"]):
                put(s, self._f["d"], T.TEXT, T.px(4))
            y += T.px(6)
            put(e[2], self._f["k"], T.MUTED, T.px(10))
            put("Enter 直接打開", self._f["k"], T.MUTED, 0)
            return
        put(e[2].split("　")[0], self._f["d"], T.TEXT, T.px(12))
        keys = featuremap.keys_of(e)
        extra = "　".join(s for s in (f"快捷鍵 {keys}" if keys else "", f"你用過 {n} 次" if n else "") if s)
        if extra:
            put(extra, self._f["k"], T.MUTED, 0)


class Finder(tk.Toplevel):
    """⌕ 我想要…：打幾個字找功能（按鈕、分析、設定），Enter 或雙擊帶過去。"""

    def __init__(self, app, new=False):
        super().__init__(app.root)
        from .widgets import fit_label, fit_window
        self.app = app
        self.title("⌕ 我想要…（找功能）")
        self.configure(bg=T.CARD)
        self.transient(app.root)
        fit_window(self, T.px(880), T.px(580), T.px_min(460), T.px_min(340))
        self.index = build_index(app)
        self.new_titles = {t for t, _s in {(guide.norm(label), s) for _, s, label, _ in new_items(app)}}
        self.only_new, self.page, self.data_rows = new, None, []
        self._build_head()
        bf = tk.Frame(self, bg=T.CARD)
        bf.pack(side="bottom", fill="x", padx=T.px(14), pady=(T.px(6), T.px(12)))
        self.go_btn = ttk.Button(bf, text="帶我去", style="Neutral.Accent.TButton", command=self.go)
        self.go_btn._tip_text = "切到那一頁、閃一下那個按鈕（Enter 或雙擊也可以）"
        self.go_btn.pack(side="right")
        self.help_btn = ttk.Button(bf, text="❏ 看說明", style="Neutral.Ghost.TButton", command=self.open_help)
        self.help_btn._tip_text = "打開講這個功能的那一張說明卡片（Ctrl+Enter）；沒有說明卡片的功能不能按"
        self.help_btn.pack(side="right", padx=(0, 6))
        self.csv_btn = ttk.Button(bf, text="⇩ 匯出清單", style="Neutral.Small.TButton", command=self.export)
        self.csv_btn._tip_text = "全部功能和你每個用過幾次存成 CSV（放在輸出資料夾；整理介面、盤點用，次數只記在這台電腦）"
        self.csv_btn.pack(side="left")
        self.hint = tk.Label(bf, text="↑↓ 選　Enter 帶過去　Esc 關閉", bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left")
        fit_label(self.hint).pack(side="left", fill="x", expand=True, padx=(10, 6))
        self.chips = PageChips(self, self.pick_page)
        self.chips.pack(fill="x", padx=T.px(14), pady=(T.px(10), T.px(4)))
        body = self.body = tk.Frame(self, bg=T.CARD)
        body.pack(fill="both", expand=True, padx=(T.px(10), T.px(14)), pady=(T.px(4), 0))
        self.preview = Preview(body, app)
        self.sb = ttk.Scrollbar(body, orient="vertical")
        self.tree = ResultList(body, self._picked, self.go, self.toggle_group)
        self.tree.configure(yscrollcommand=self.sb.set)
        self.sb.configure(command=self.tree.yview)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.sb.grid(row=0, column=1, sticky="ns", padx=(T.px(2), 0))
        body.bind("<Configure>", self._fit, add="+")
        self.rows, self.groups = {}, {}
        self.var.trace_add("write", lambda *a: self.fill())
        for w in (self.entry, self.tree):
            w.bind("<Down>", lambda e: self._move(1))
            w.bind("<Up>", lambda e: self._move(-1))
            w.bind("<Next>", lambda e: self._move(6))
            w.bind("<Prior>", lambda e: self._move(-6))
            w.bind("<Return>", lambda e: (self.go(), "break")[1])
            w.bind("<Control-Return>", lambda e: (self.open_help(), "break")[1])
        self.bind("<Escape>", lambda e: self.destroy())
        self.fill()
        self.entry.focus_set()

    # ---------------------------------------------------------------- 上面的搜尋框
    def _build_head(self):
        """深色的一條（和其他小視窗同一種）＋ 大的白色搜尋框。"""
        from .dialog_head import ink
        self._ink = ink()
        hd = self.head = tk.Canvas(self, bg=self._ink, highlightthickness=0, bd=0, height=T.px(66), width=T.px(300))
        hd.pack(fill="x")
        self.var = tk.StringVar()
        self.entry = tk.Entry(hd, textvariable=self.var, font=T.font(13), bd=0, highlightthickness=0, relief="flat", bg=T.FIELD, fg=T.TEXT,
                              insertbackground=T.TEXT)
        self.ghost = tk.Label(self.entry, text=EXAMPLES, bg=T.FIELD, fg=T.FAINT, font=T.font(10), anchor="w", cursor="xterm")
        self.ghost.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.ghost._no_wrap = True
        hd.bind("<Configure>", self._draw_head, add="+")

    def _draw_head(self, e=None):
        from PIL import ImageTk

        from .dialog_head import _band
        hd = self.head
        w, h = hd.winfo_width(), hd.winfo_height()
        if w < T.px(80):
            return
        hd.delete("all")
        x0, x1, fh = T.px(14), w - T.px(14), T.px(40)
        im = _band(w, h, self._ink, self._ink, min(T.px(320), w // 2), 0).copy()
        box = K.pil_rr(x1 - x0, fh, T.px(11), T.FIELD, "")                   # 搜尋框直接畫在底圖上：四角透出來的就是後面的圖
        im.paste(box, (x0, (h - fh) // 2), box)
        self._band = ImageTk.PhotoImage(im, master=hd)
        hd.create_image(0, 0, anchor="nw", image=self._band)
        hd.create_image(x0 + T.px(20), h / 2, image=I.photo(hd, "search", T.px(18), T.CHECK_ON, on=T.FIELD))
        hd.create_window(x0 + T.px(38), h / 2, anchor="w", window=self.entry, width=x1 - x0 - T.px(54), height=fh - T.px(8))

    def _ghost(self):
        if self.var.get():
            self.ghost.place_forget()
        elif not self.ghost.winfo_manager():
            self.ghost.place(x=T.px(4), rely=0.5, anchor="w")

    def _fit(self, e=None):
        """視窗夠寬才放右邊的圖（小視窗先給清單）。"""
        want = self.body.winfo_width() >= T.px(620)
        if want != bool(self.preview.winfo_manager()):
            if want:
                self.preview.grid(row=0, column=2, sticky="ns", padx=(T.px(8), 0))
            else:
                self.preview.grid_remove()

    # ---------------------------------------------------------------- 清單
    def results(self):
        from . import featuremap
        q = self.var.get().strip()
        from . import datafind
        # 找到樣品、檔案了：不用再列「最接近的功能」；打的像編號、檔名：找不到也不記（那是資料，不是缺少的功能）
        res = featuremap.search(self.app, self.index, q, guess=not self.data_rows, log=not datafind.looks_like_data(q))
        if self.only_new and not q:
            res = [e for e in self.index if e[0] in self.new_titles] or res
        new = [e for e in res if e[0] in self.new_titles]
        return new + [e for e in res if e[0] not in self.new_titles]

    def map_mode(self):
        """沒打字、不是「只看新功能」→ 功能地圖（照頁面分組）。"""
        return not self.var.get().strip() and not (self.only_new and self.new_titles)

    def pick_page(self, page):
        self.page = None if page == self.page else page
        self.fill()
        self.entry.focus_set()

    def fill(self):
        from . import datafind, featuremap
        self._ghost()
        q = self.var.get().strip()
        self.data_rows = datafind.search(self.app, q) if q else []      # v0.118：樣品、檔案也找得到
        n = featuremap.counts(self.app)
        self.rows, self.groups = {}, {}

        def row(iid, e):
            self.rows[iid] = e
            return iid, e, featuremap.uses(self.app, e, n), e[0] in self.new_titles
        if self.map_mode():
            cur = getattr(self.app.current, "key", None)
            gs = featuremap.groups(self.app, self.index, cur)
            chips = [(None, len(self.index))] + [(name, len(es)) for name, es in gs if not name.startswith("★")]
            if self.page is None:
                out = []
                for gi, (name, es) in enumerate(gs):
                    gid = f"g{gi}"
                    self.groups[gid] = name
                    out.append((gid, name, gi == 0 or name == PAGE_NAMES.get(cur), [row(f"{gid}.{i}", e) for i, e in enumerate(es)]))
                self.tree.fill(out, [])
                first = "g0.0" if out else None
            else:
                es = dict(gs).get(self.page, [])
                self.tree.fill([], [row(str(i), e) for i, e in enumerate(es)])
                first = "0" if es else None
        else:
            res = self.results()
            by = {}
            for e in res:
                by[featuremap.page_of(e)] = by.get(featuremap.page_of(e), 0) + 1
            dr = self.data_rows
            chips = [(None, len(res) + len(dr))] + ([(DATA, len(dr))] if dr else []) + sorted(by.items(), key=lambda kv: -kv[1])
            if self.page is not None and self.page not in by and not (self.page == DATA and dr):
                chips.append((self.page, 0))
            es = [e for e in res if self.page is None or featuremap.page_of(e) == self.page]
            if self.page == DATA:
                es = []
            groups = []
            if dr and self.page in (None, DATA):
                # 打的是編號、檔名，或功能裡沒有這個字（只是同義字、差一個字的）：先選資料；不然先選功能，資料那一組收著
                first_data = datafind.looks_like_data(q) or not any(datafind.literal(e, q) for e in es)
                self.groups["data"] = DATA
                groups = [("data", DATA, first_data, [row(f"d{i}", e) for i, e in enumerate(dr)])]
            self.tree.fill(groups, [row(str(i), e) for i, e in enumerate(es)], q)
            first = "d0" if groups and groups[0][2] else "0" if es else None
            if getattr(self.app, "_finder_nearest", False) and not dr:     # 找不到：列的是最接近的（字也記下來了）
                self.app.status(f"找不到「{self.var.get().strip()}」，列出最接近的 {len(es)} 個", "info")
        self.chips.set(chips, self.page)
        near = getattr(self.app, "_finder_nearest", False) and not self.map_mode() and not self.data_rows
        self.hint.configure(text=f"找不到「{self.var.get().strip()}」，這幾個最接近" if near else "↑↓ 選　Enter 帶過去　Esc 關閉")
        if first:
            self.tree.selection_set(first)
        else:
            self._picked()

    def toggle_group(self, gid):
        """功能地圖：頁面那一列點一下展開 / 收起（整列都可以點，不用點小三角形）。"""
        if gid not in self.groups:
            return False
        self.tree.item(gid, open=not self.tree.item(gid, "open"))
        return True

    def _picked(self):
        sel = self.tree.selection()
        e = self.rows.get(sel[0]) if sel else None
        if e is not None:
            from . import featuremap
            self.preview.show(e, featuremap.uses(self.app, e))
        self._update_help_btn()

    def export(self):
        """⇩ 匯出清單：全部功能＋使用次數 → 輸出資料夾的 CSV。"""
        import os
        import time as _t

        from ..core import settings as S
        from . import featuremap
        try:
            folder = str(S.output_root(getattr(self.app, "settings", None)))
        except Exception:
            folder = os.path.expanduser("~")
        path = os.path.join(folder, f"MagicTool_功能清單_{_t.strftime('%Y%m%d_%H%M')}.csv")
        try:
            os.makedirs(folder, exist_ok=True)
            k = featuremap.export_csv(self.app, self.index, path)
        except OSError as ex:
            self.app.status(f"功能清單存不了：{ex}", "error")
            return None
        self.app.status(f"功能清單存好了（{k} 項，含你每個用過幾次）：{path}", "ok")
        return path

    def help_target(self):
        """選到的那一筆 → (頁面, 第幾張說明卡片)；沒有 → None。"""
        from .help_cards import card_for_entry
        sel = self.tree.selection()
        e = self.rows.get(sel[0]) if sel else None
        if e is None or e[4][0] in ("sample", "file"):
            return None
        r = card_for_entry(self.app, e)
        return r if r is not None and r[1] is not None else None

    def _update_help_btn(self):
        try:
            self.help_btn.state(["!disabled"] if self.help_target() else ["disabled"])
        except tk.TclError:
            pass

    def open_help(self):
        """❏ 看說明：打開講這個功能的那一張說明卡片。"""
        from .help_cards import open_help
        r = self.help_target()
        if r is None:
            return None
        self.destroy()
        tips.mark_used(self.app, scope="App", label="⌕ 我想要")
        return open_help(self.app, r[0], card=r[1])

    def _move(self, d):
        kids = self.tree.visible()
        if not kids:
            return "break"
        sel = self.tree.selection()
        i = kids.index(sel[0]) if sel and sel[0] in kids else -1
        i = max(0, min(len(kids) - 1, i + d))
        self.tree.selection_set(kids[i])
        self.tree.see(kids[i])
        return "break"

    def go(self):
        from .guidebar import go
        sel = self.tree.selection()
        if not sel:
            return None
        if self.toggle_group(sel[0]):
            return None
        e = self.rows.get(sel[0])
        self.destroy()
        if e is None:
            return None
        tips.mark_used(self.app, scope="App", label="⌕ 我想要")
        from . import datafind
        return datafind.go(self.app, e) if datafind.is_data(e) else go(self.app, e)


__all__ = ["Finder", "ResultList", "MEAS"]
