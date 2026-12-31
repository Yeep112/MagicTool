"""介面的形狀（v0.106.0「薄膜」）：圓角按鈕、輸入框、勾選、單選、捲軸，和畫布上的圓角方塊。顏色在 theme.py，圖示在 icons.py。

‧ ttk 元件：樣式改用小圖拼成（ttk 的 image element，四角不變形、中間拉長）。元件數沒有變多，切頁不會變慢。
‧ 畫布：rr() 畫一塊有圓角、邊緣平滑的方塊（一個圖 = 一個項目）；chip()、button() 是畫布上的小標籤、按鈕。
‧ 按鈕上的字照舊寫「⇩ 存圖」：install() 之後 ttk.Button 會把最前面的符號換成自己畫的圖示；cget("text") 拿到的還是原本的字。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import icons as I  # noqa: F401 - 其他檔案用 skin.I
from . import theme as T

R_BTN, R_FIELD, R_CARD, R_ROW = 7, 6, 12, 8
SS = 4
SPEC = {}                       # 樣式 → {"bg", "fill", "hover", "press", "dis", "line", "r", "fg", ...}
_MAX = 700


def _cache(widget):
    return widget._root().__dict__.setdefault("_magic_skin", {})


# ------------------------------------------------------------------------------------------------ 圖
def _corner(r, w):
    """圓角遮罩：（外圈, 裡面），各 (r+1)×(r+1)，左上角那一塊。"""
    from PIL import Image, ImageDraw
    n = r + 1
    out = []
    for inset in (0, w):
        m = Image.new("L", (n * SS * 2, n * SS * 2), 0)
        q = max(r - inset, 0)
        ImageDraw.Draw(m).rounded_rectangle([inset * SS, inset * SS, n * SS * 4, n * SS * 4], radius=q * SS, fill=255)
        out.append(m.crop((0, 0, n * SS, n * SS)).resize((n, n), getattr(getattr(Image, "Resampling", Image), "BOX")))
    return out


_CORNER = {}


def _mask(w, h, r, inset):
    from PIL import Image
    r = int(max(0, min(r, w // 2 - 1, h // 2 - 1)))
    m = Image.new("L", (w, h), 0)
    if w > 2 * inset and h > 2 * inset:
        m.paste(255, (inset, inset, w - inset, h - inset))
    if r > 0:
        k = (r, inset)
        if k not in _CORNER:
            _CORNER[k] = _corner(r, inset)[1 if inset else 0]
        c, n = _CORNER[k], r + 1
        if w >= 2 * n and h >= 2 * n:
            T_ = getattr(Image, "Transpose", Image)
            fx = c.transpose(T_.FLIP_LEFT_RIGHT)
            m.paste(c, (0, 0))
            m.paste(fx, (w - n, 0))
            m.paste(c.transpose(T_.FLIP_TOP_BOTTOM), (0, h - n))
            m.paste(fx.transpose(T_.FLIP_TOP_BOTTOM), (w - n, h - n))
    return m


def pil_rr(w, h, r, fill, outline="", width=1):
    """圓角方塊 → PIL 圖（RGBA，四角透明）。"""
    from PIL import Image

    from .colors import to_rgb
    w, h = max(int(w), 1), max(int(h), 1)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if outline:
        base = Image.new("RGBA", (w, h), to_rgb(outline) + (255,))
        base.putalpha(_mask(w, h, r, 0))
        im = base
        if fill:
            im.paste(Image.new("RGBA", (w, h), to_rgb(fill) + (255,)), (0, 0), _mask(w, h, r, width))
        else:
            from PIL import ImageChops
            im.putalpha(ImageChops.subtract(_mask(w, h, r, 0), _mask(w, h, r, width)))
    elif fill:
        im = Image.new("RGBA", (w, h), to_rgb(fill) + (255,))
        im.putalpha(_mask(w, h, r, 0))
    return im


def _photo(widget, key, make):
    """圖的快取（每個視窗一份）。太多時丟掉畫面上沒在用的（改視窗大小會產生很多寬度不同的圖）。"""
    c = _cache(widget)
    im = c.get(key)
    if im is None:
        from PIL import ImageTk
        if len(c) >= _MAX:
            tkc = widget.tk
            for k in [k for k, v in c.items() if k[0] == "rr" and not tkc.getboolean(tkc.call("image", "inuse", str(v)))]:
                del c[k]
        im = c[key] = ImageTk.PhotoImage(make(), master=widget._root())
    return im


# ------------------------------------------------------------------------------------------------ 畫布
def _on(cv, on):
    """底下的顏色；on=False = 底下是照片，保持半透明（只有首頁大圖上的按鈕用）。"""
    return None if on is False else I.hexof(cv, on or cv.cget("bg"))


def rr(cv, x0, y0, x1, y1, fill, outline="", r=None, width=1, tags=(), on=None):
    """畫布上的圓角方塊（邊緣平滑）→ 項目 id。on = 底下的顏色（預設 = 畫布的底色）：四角先混好，圖是不透明的（快很多）。"""
    on = _on(cv, on)
    x0, y0 = int(round(x0)), int(round(y0))
    w, h = int(round(x1)) - x0, int(round(y1)) - y0
    if w <= 0 or h <= 0:
        return cv.create_image(x0, y0, anchor="nw", tags=tags)
    r = T.px(R_BTN) if r is None else r
    im = _photo(cv, ("rr", w, h, int(r), fill, outline, width, on), lambda: I.flat(pil_rr(w, h, r, fill, outline, width), on))
    return cv.create_image(x0, y0, anchor="nw", image=im, tags=tags)


def rr_set(cv, item, w, h, fill, outline="", r=None, width=1, on=None):
    """換掉 rr() 那一塊的大小 / 顏色。fill 空的 = 不畫。"""
    if not fill and not outline:
        cv.itemconfigure(item, image="")
        return
    r = T.px(R_BTN) if r is None else r
    w, h, on = int(round(w)), int(round(h)), _on(cv, on)
    cv.itemconfigure(item, image=_photo(cv, ("rr", w, h, int(r), fill, outline, width, on), lambda: I.flat(pil_rr(w, h, r, fill, outline, width), on)))


def icon_px(font=None):
    return T.px(14)


def measure(cv, f, text, pad=8):
    """按鈕要多寬：圖示 + 字 + 左右留白。"""
    text, tail = _tail(text)
    name, rest = I.split(text)
    more = T.px(15) if tail else 0
    if not name:
        return f.measure(text) + 2 * T.px(pad) + more
    return icon_px() + (T.px(5) + f.measure(rest) if rest else 0) + 2 * T.px(pad) + more


def icon_label(parent, name, size=15, color=None, bg=None):
    """一個只有圖示的標籤（搜尋框前面的放大鏡）。"""
    lab = tk.Label(parent, bg=bg or T.CARD, bd=0)
    lab.configure(image=I.photo(lab, name, T.px(size), color or T.MUTED, on=bg or T.CARD))
    return lab


class Pill(tk.Canvas):
    """兩端全圓的小標籤（「第 2 / 3 步」）。configure(text=, bg=, fg=) 和 Label 一樣用。"""

    def __init__(self, parent, text="", bg=None, fg="#ffffff", size=9, padx=9):
        super().__init__(parent, bg=str(parent.cget("bg")), highlightthickness=0, bd=0, width=1, height=1)
        from .canvas_rows import MFont
        self._o = {"text": text, "bg": bg or T.CHECK_ON, "fg": fg}
        self._f = MFont(root=self, font=T.font(size, "bold"))
        self._padx, self._job, self._size = T.px(padx), None, None
        self._bg, self._txt = self.create_image(0, 0, anchor="nw"), self.create_text(0, 0, font=self._f)
        self._paint()

    def _paint(self):
        self._job = None
        w, h = self._f.measure(self._o["text"]) + 2 * self._padx, self._f.metrics("linespace") + T.px(5)
        try:
            if (w, h) != self._size:
                self._size = (w, h)
                super().configure(width=w, height=h)
                self.coords(self._txt, w / 2, h / 2)
            rr_set(self, self._bg, w, h, self._o["bg"], r=h // 2)
            self.itemconfigure(self._txt, text=self._o["text"], fill=self._o["fg"])
        except tk.TclError:
            pass

    def configure(self, cnf=None, **kw):
        mine = {k: kw.pop(k) for k in ("text", "bg", "fg") if k in kw}
        if kw or cnf or not mine:
            return super().configure(cnf, **kw)
        new = {**self._o, **{k: str(v) for k, v in mine.items()}}
        if new != self._o:                                   # 換顏色、換字常常連著來：一起畫一次
            wide = new["text"] != self._o["text"]
            self._o = new
            if wide:
                self._paint()
            elif self._job is None:
                self._job = self.after_idle(self._paint)
        return None

    config = configure

    def cget(self, k):
        return self._o[k] if k in ("text", "fg") and "_o" in self.__dict__ else super().cget(k)


class StageTab(Pill):
    """一步一步的分頁（① 準備樣品 › ② 塗光阻…）：和 Pill 一樣，寬度跟著欄位撐開，字置中。"""

    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self.bind("<Configure>", lambda e: self._wide(e.width, e.height), add="+")

    def _wide(self, w, h):
        try:
            if w > 1 and (w, h) != getattr(self, "_drawn_wh", None):
                self._drawn_wh = (w, h)
                self.coords(self._txt, w / 2, h / 2)
                rr_set(self, self._bg, w, h, self._o["bg"], r=T.px(8))
        except tk.TclError:
            pass

    def _paint(self):
        super()._paint()
        wh, self._drawn_wh = getattr(self, "_drawn_wh", None), None
        if wh:
            self._wide(*wh)


class RoundCard(tk.Canvas):
    """圓角的卡片（v0.114.0）：用法和 tk.Frame 一樣（bg、highlightbackground、highlightthickness 可以隨時換），裡面照樣 pack；
    框線畫成圓角的。內容要自己留邊（Canvas 沒有 padx / pady）。"""

    def __init__(self, parent, bg=None, highlightbackground=None, highlightthickness=1, r=9, **kw):
        self._o = {"bg": bg or T.CHIP, "highlightbackground": highlightbackground or T.BORDER, "highlightthickness": highlightthickness}
        self._outer, self._r, self._wh = str(parent.cget("bg")), r, None
        super().__init__(parent, bg=self._o["bg"], highlightthickness=0, bd=0, width=1, height=1, **kw)
        self._im = self.create_image(0, 0, anchor="nw")
        self.bind("<Configure>", lambda e: self._paint(e.width, e.height), add="+")

    def winfo_class(self):
        return "Frame"

    def _paint(self, w, h, force=False):
        if w < 4 or h < 4 or ((w, h) == self._wh and not force):
            return
        self._wh = (w, h)
        o = self._o
        try:
            rr_set(self, self._im, w, h, o["bg"], o["highlightbackground"], r=T.px(self._r), width=int(o["highlightthickness"]), on=self._outer)
        except tk.TclError:
            pass

    def configure(self, cnf=None, **kw):
        mine = {("bg" if k == "background" else k): kw.pop(k) for k in ("bg", "background", "highlightbackground", "highlightthickness") if k in kw}
        if mine:
            if any(str(self._o[k]) != str(v) for k, v in mine.items()):
                self._o.update(mine)
                super().configure(bg=self._o["bg"])
                if self._wh:
                    self._paint(*self._wh, force=True)
            if not kw and not cnf:
                return None
        return super().configure(cnf, **kw)

    config = configure

    def cget(self, k):
        o = self.__dict__.get("_o", {})
        return o[k] if k in o else super().cget(k)


TAIL = {"▾": "cdown", "▸": "cright", "▴": "cup"}


def _tail(text):
    """「⋯ 更多 ▾」→ (「⋯ 更多」, "cdown")：最後面的小箭頭也用畫的。"""
    t = str(text)
    if len(t) > 1 and t[-1] in TAIL:
        return t[:-1].rstrip(" \u3000"), TAIL[t[-1]]
    return t, ""


def label(cv, x0, y0, x1, y1, text, f, color, icon_color=None, tags=(), anchor="center", on=None):
    """圖示 + 字，放在框的中間（anchor="w" = 靠左）。放不下時字尾用「…」。"""
    from ..core.panes import fit_text
    text, tail = _tail(text)
    if tail:
        x1 -= T.px(15)
        name, rest = I.split(text)
        w = min((icon_px() + (T.px(5) + f.measure(rest) if rest else 0)) if name else f.measure(text), x1 - x0)
        tx = x0 + w if anchor == "w" else (x0 + x1 + w) / 2
        cv.create_image(int(tx + T.px(4)), int((y0 + y1) / 2), image=I.photo(cv, tail, T.px(11), icon_color or color, on=_on(cv, on)), anchor="w", tags=tags)
    name, rest = I.split(text)
    cy = (y0 + y1) / 2
    if not name:
        t = fit_text(f.measure, text, x1 - x0)
        if anchor == "w":
            cv.create_text(x0, cy, text=t, font=f, fill=color, anchor="w", tags=tags)
        else:
            cv.create_text((x0 + x1) / 2, cy, text=t, font=f, fill=color, tags=tags)
        return
    s = icon_px()
    gap = T.px(5) if rest else 0
    t = fit_text(f.measure, rest, max(x1 - x0 - s - gap, 0)) if rest else ""
    w = s + (gap + f.measure(t) if t else 0)
    x = x0 if anchor == "w" else (x0 + x1 - w) / 2
    cv.create_image(int(round(x)), int(round(cy)), image=I.photo(cv, name, s, icon_color or color, on=_on(cv, on)), anchor="w", tags=tags)
    if t:
        cv.create_text(x + s + gap, cy, text=t, font=f, fill=color, anchor="w", tags=tags)


def button(cv, x0, y0, x1, y1, text, f, hover=False, disabled=False, main=None, tags=()):
    """畫布上的按鈕：平常淡底、滑過深一點；main = 主色（最重要的那一顆）。"""
    if main and not disabled:
        fill = T.mix_color(main, "#000000", 0.14) if hover else main
        rr(cv, x0, y0, x1, y1, fill, tags=tags)
        fg = "#ffffff"
    else:
        fill = T.BTN if disabled or not hover else T.BTN_HOVER
        rr(cv, x0, y0, x1, y1, fill, tags=tags)
        fg = T.FAINT if disabled else T.TEXT
    label(cv, x0 + T.px(4), y0, x1 - T.px(4), y1, text, f, fg, tags=tags, on=fill)


def chip(cv, x0, y0, x1, y1, text, f, fg=None, tags=()):
    """小標籤（「6 個檔案」）：兩端全圓、只有細框 → 和按鈕分得出來。"""
    rr(cv, x0, y0, x1, y1, "", T.BORDER, r=(y1 - y0) / 2, tags=tags)
    cv.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=text, font=f, fill=fg or T.MUTED, tags=tags)


def pil_check(size, on, color, bg, line, radio=False, dis=False):
    """勾選框 / 單選（size × size）。"""
    from PIL import Image, ImageDraw

    from .colors import to_rgb
    s = size * SS
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    m = SS * 1.0
    w = max(1, int(round(size / 14 * 1.3 * SS)))
    r = s if radio else s * 0.27
    fill = to_rgb(color if on else bg) + (255,)
    out = to_rgb(color if on else line) + (255,)
    if radio:
        d.ellipse([m, m, s - m, s - m], fill=fill, outline=out, width=w)
        if on:
            q = s * 0.31
            d.ellipse([q, q, s - q, s - q], fill=to_rgb(bg) + (255,))
    else:
        d.rounded_rectangle([m, m, s - m, s - m], radius=r, fill=fill, outline=out, width=w)
        if on:
            p = [(s * .27, s * .52), (s * .43, s * .68), (s * .74, s * .34)]
            d.line(p, fill=to_rgb(bg) + (255,), width=int(s * 0.12), joint="curve")
            for x, y in (p[0], p[-1]):
                q = s * 0.06
                d.ellipse([x - q, y - q, x + q, y + q], fill=to_rgb(bg) + (255,))
    return im.resize((size, size), getattr(getattr(Image, "Resampling", Image), "LANCZOS"))


def check(cv, x, cy, on, color, radio=False, disabled=False, tags=(), bg=None):
    """畫布上的勾選框 / 單選（左邊對齊 x、上下置中）→ 寬度。"""
    s = T.px(15)
    col = T.FAINT if disabled else color
    bg = _on(cv, bg)
    im = _photo(cv, ("ck", s, bool(on), col, radio, bg), lambda: I.flat(pil_check(s, on, col, T.FIELD, T.CHECK_LINE, radio), bg))
    cv.create_image(int(x), int(round(cy)), image=im, anchor="w", tags=tags)
    return s


# ------------------------------------------------------------------------------------------------ 卡片（整塊白底、圓角）
class CardCanvas(tk.Canvas):
    """有圓角的卡片外框（一張畫布，裡面照樣 pack 一個 Frame）。只畫四個角和四邊，不管多大都一樣快。"""

    def __init__(self, parent, bg=None, r=R_CARD, line=None, fill=None):
        super().__init__(parent, bg=fill or T.CARD, highlightthickness=0, bd=0, width=1, height=1)
        self._out, self._line, self._r = bg or T.BG, line or T.BORDER, r
        self._size = None
        self.bind("<Configure>", self._draw, add="+")

    def winfo_class(self):
        """排版檢查（layoutcheck.in_scroll）把 Canvas 裡面的東西當成「捲得到」、高度不檢查；這張只是外框，不能捲 → 說自己是 Frame。"""
        return "Frame"

    def _draw(self, e=None):
        w, h = self.winfo_width(), self.winfo_height()
        if (w, h) == self._size or w < 8 or h < 8:
            return
        self._size = (w, h)
        r = T.px(self._r)
        fill = str(self.cget("bg"))
        n = r + 1

        def corner(fx, fy):
            def make():
                from PIL import Image

                from .colors import to_rgb
                T_ = getattr(Image, "Transpose", Image)
                base = Image.new("RGBA", (n * 2, n * 2), to_rgb(self._out) + (255,))
                q = pil_rr(n * 2, n * 2, r, fill, self._line)
                base.paste(q, (0, 0), q)
                c = base.crop((0, 0, n, n))
                c = c.transpose(T_.FLIP_LEFT_RIGHT) if fx else c
                return (c.transpose(T_.FLIP_TOP_BOTTOM) if fy else c).convert("RGB")
            return _photo(self, ("cc", n, fill, self._line, self._out, fx, fy), make)
        self.delete("frame")
        self.create_line(0, 0, w, 0, fill=self._line, tags="frame")
        self.create_line(0, h - 1, w, h - 1, fill=self._line, tags="frame")
        self.create_line(0, 0, 0, h, fill=self._line, tags="frame")
        self.create_line(w - 1, 0, w - 1, h, fill=self._line, tags="frame")
        for fx, fy, x, y, a in ((0, 0, 0, 0, "nw"), (1, 0, w, 0, "ne"), (0, 1, 0, h, "sw"), (1, 1, w, h, "se")):
            self.create_image(x, y, anchor=a, image=corner(fx, fy), tags="frame")


# ------------------------------------------------------------------------------------------------ ttk 樣式
def _element(style, name, specs, border, pad=0, sticky="nswe", **kw):
    """specs = [(狀態…, PIL 圖的 key, 做圖的函式)]；第一個是平常的樣子。已經有這個 element 就不再建。→ 名稱"""
    root = style.master
    have = getattr(root, "_skin_elements", None)            # 有哪些 element 自己記著（以前每一種樣式都問 Tk 一次整張清單）
    if have is None:
        have = root._skin_elements = set(style.element_names())
    if name in have:
        return name
    have.add(name)
    args = []
    for st, key, make in specs:
        im = _photo(root, ("el",) + key, make)
        args.append(im if not st else tuple(st) + (im,))
    style.element_create(name, "image", *args, border=border, padding=pad, sticky=sticky, **kw)
    return name


def _btn_images(sp, r):
    w, h, bg = 2 * r + 160, sp.get("h") or 2 * r + 26, sp["bg"]

    def one(fill, line):
        return (w, h, r, fill, line, bg), lambda: I.flat(pil_rr(w, h, r, fill, line), bg)
    ring = T.mix_color(sp.get("ring") or T.MUTED, sp["fill"] if sp["fill"] else sp["bg"], 0.35)
    out = []
    for st, fill, line in (((), sp["fill"], sp.get("line", "")), (("disabled",), sp["dis"], sp.get("dis_line", "")), (("pressed",), sp["press"], sp.get("press_line", sp.get("line", ""))),
                           (("active",), sp["hover"], sp.get("hover_line", sp.get("line", ""))), (("focus",), sp["fill"], ring)):
        k, mk = one(fill, line)
        out.append((st, k, mk))
    return out


def reset(root):
    """重新做全部的樣式之前（開軟體、測試開第二個視窗）。"""
    SPEC.clear()
    root._skin_elements = None
    root._skin_lines = {}


def _linespace(root, font):
    """這種字一行多高（問 Tk 一次 1.5 ms，七十幾種按鈕只有三種字）。"""
    got = root.__dict__.setdefault("_skin_lines", {})
    if font not in got:
        from tkinter import font as tkfont
        got[font] = tkfont.Font(root=root, font=font).metrics("linespace")
    return got[font]


def button_style(style, name, fill, hover, press, fg, font, padding, bg=None, dis=None, line="", r=R_BTN, fg_map=(), ring=None, fixed=True, **more):
    """一種按鈕樣式：圓角底圖 + 字。fixed=False：圖示在上、字在下的工具列按鈕（高度不一定）。"""
    bg = bg or T.CARD
    # 按鈕固定一種高度（字高 + 上下留白）：圖就做那麼高，只有左右要拼 → 每顆畫 3 塊，不是 9 塊（Windows 上切一次頁差約 5 ms）
    if fixed:
        more["h"] = _linespace(style.master, font) + 2 * padding[1]
    sp = dict(bg=bg, fill=fill, hover=hover, press=press, dis=dis if dis is not None else fill, line=line, r=r, ring=ring, **more)
    SPEC[name] = sp
    _apply_button(style, name, sp)
    style.configure(name, background=bg, foreground=fg, borderwidth=0, focusthickness=0, padding=padding, font=font, relief="flat", anchor="center")
    style.map(name, background=[], foreground=[("disabled", T.FAINT)] + list(fg_map), relief=[])


def _apply_button(style, name, sp):
    r = T.px(sp["r"])
    key = "_".join(str(sp.get(k, "")) for k in ("fill", "hover", "press", "dis", "line", "hover_line", "press_line", "dis_line", "ring", "bg", "h"))
    el = _element(style, "Skin" + key.replace("#", "") + f"r{r}.border", _btn_images(sp, r), border=(r + 1, 0) if sp.get("h") else r + 1,
                  sticky="we" if sp.get("h") else "nswe", width=2 * r + 2, height=sp.get("h") or 2 * r + 2)
    style.layout(name, [(el, {"sticky": "we" if sp.get("h") else "nswe", "children": [("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])


def fade_style(style, base, name, t):
    """滑過淡入的中間色（motion.ButtonFade 用）：t = 0 平常、1 滑過。做不出來 → False。"""
    sp = SPEC.get(base)
    if sp is None or name in SPEC:
        return sp is not None
    mid = dict(sp)
    c0, c1 = sp["fill"] or sp["bg"], sp["hover"] or sp["bg"]
    mid["fill"] = mid["hover"] = T.mix_color(c0, c1, t)
    SPEC[name] = mid
    _apply_button(style, name, mid)
    return True


def _on_bg(style, name, bg):
    """按鈕放在不是白底的地方：四角透出來的顏色要跟著那個底。→ 真正用的樣式名稱"""
    sp = SPEC.get(name)
    if sp is None or not bg or bg == sp["bg"] or not str(bg).startswith("#"):
        return name
    n = f"On{str(bg)[1:]}.{name}"
    if n not in SPEC:
        SPEC[n] = new = dict(sp, bg=bg)
        if sp["fill"] == T.BTN and bg == T.BG:               # 灰底上的次要按鈕：改成白的才看得出來
            new.update(fill=T.CARD, hover=T.BTN_HOVER, dis=T.CARD)
        _apply_button(style, n, new)
        style.configure(n, background=bg)
    return n


def _scale(style):
    """滑桿（v0.114.0）：細的圓頭軌道 + 圓點（以前是 clam 的灰色方塊）。"""
    n, h = T.px(16), T.px(4)

    def knob(fill, line):
        return ("scale", n, fill, line), lambda: I.flat(pil_rr(n, n, n // 2, fill, line, max(1, T.px(1))), T.CARD)

    def track():
        from PIL import Image
        im = Image.new("RGBA", (T.px(40), n), (0, 0, 0, 0))
        q = pil_rr(T.px(40), h, h // 2, T.mix_color(T.SCROLL, T.CARD, 0.35), "")
        im.paste(q, (0, (n - h) // 2), q)
        return I.flat(im, T.CARD)
    a = T.CHECK_ON
    _element(style, "Skin.Scale.trough", [((), ("scaletr", n, h), track)], border=(T.px(6), 0), sticky="ew")
    _element(style, "Skin.Scale.slider", [((), *knob(a, T.CARD)), (("disabled",), *knob(T.FAINT, T.CARD)), (("pressed",), *knob(T.mix_color(a, "#000000", 0.2), T.CARD)),
                                          (("active",), *knob(T.mix_color(a, "#ffffff", 0.15), T.CARD))], border=0, sticky="")
    style.layout("Horizontal.TScale", [("Skin.Scale.trough", {"sticky": "ew", "children": [("Skin.Scale.slider", {"side": "left", "sticky": ""})]})])


def setup_common(style):
    """輸入框、下拉、捲軸（每台機台都一樣的部分）。"""
    _scale(style)
    r = T.px(R_FIELD)
    nw, nh = 2 * r + 160, 2 * r + 24

    def fld(fill, line, w=1):
        return (nw, nh, r, fill, line, w), lambda: I.flat(pil_rr(nw, nh, r, fill, line, w), T.CARD)
    main = T.accent("_")["main"] if not T.FOCUS else T.FOCUS
    for nm, nor, foc in (("SkinField", T.LINE, main), ("SkinFieldBad", T.ERROR, T.ERROR)):
        fill = T.FIELD if nm == "SkinField" else T.BAD_BG
        a, b, c = fld(fill, nor), fld(fill, foc, 2 if T.PX >= 1.4 else 1), fld(T.SUBTLE, T.BORDER)
        _element(style, nm + ".field", [((), *a), (("disabled",), *c), (("focus",), *b), (("active",), *fld(fill, T.mix_color(nor, T.TEXT, 0.25)))], border=r + 1, width=2 * r + 2, height=2 * r + 2)
    s = T.px(14)
    arrow = _element(style, "SkinCombo.arrow", [((), ("ar", s, T.MUTED), lambda: I.flat(I.image("cdown", T.px(11), T.MUTED, height=s), T.FIELD)),
                                               (("disabled",), ("ar", s, T.FAINT), lambda: I.flat(I.image("cdown", T.px(11), T.FAINT, height=s), T.SUBTLE))], border=0, sticky="w",
                     width=T.px(11) + T.px(6))                # v0.119：右邊留空，以前箭頭的底蓋住右邊框，看起來像缺一角
    for st, f in (("TEntry", "SkinField.field"), ("Bad.TEntry", "SkinFieldBad.field")):
        style.layout(st, [(f, {"sticky": "nswe", "border": "1", "children": [("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
    style.layout("TCombobox", [("SkinField.field", {"sticky": "nswe", "children": [
        (arrow, {"side": "right", "sticky": ""}),
        ("Combobox.padding", {"sticky": "nswe", "children": [("Combobox.textarea", {"sticky": "nswe"})]})]})])
    # 數字調整框（v0.120）：和輸入框同一種圓角框，右邊上下兩個小箭頭（以前是方角、灰色的 3D 按鈕）
    sw, sh = T.px(11), T.px(9)

    def spin(name, up):
        def im(c, on):
            q = I.image(name, T.px(9), c)
            half = T.px(1) if up else -T.px(1)
            from PIL import Image
            o = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
            o.paste(q, ((sw - q.width) // 2, (sh - q.height) // 2 + half), q)
            return I.flat(o, on)
        return [((), ("spn", name, sw, sh, T.MUTED), lambda: im(T.MUTED, T.FIELD)), (("disabled",), ("spn", name, sw, sh, T.FAINT, 0), lambda: im(T.FAINT, T.SUBTLE)),
                (("pressed",), ("spn", name, sw, sh, T.TEXT), lambda: im(T.TEXT, T.FIELD)), (("active",), ("spn", name, sw, sh, T.TEXT, 1), lambda: im(T.TEXT, T.FIELD))]
    for nm, icon, up in (("SkinSpin.uparrow", "cup", True), ("SkinSpin.downarrow", "cdown", False)):
        _element(style, nm, spin(icon, up), border=0, sticky="w", width=sw + T.px(6))       # 右邊留空，不要蓋住框（和下拉選單一樣）
    style.layout("TSpinbox", [("SkinField.field", {"sticky": "nswe", "children": [
        ("null", {"side": "right", "sticky": "", "children": [("SkinSpin.uparrow", {"side": "top", "sticky": ""}), ("SkinSpin.downarrow", {"side": "bottom", "sticky": ""})]}),
        ("Spinbox.padding", {"sticky": "nswe", "children": [("Spinbox.textarea", {"sticky": "nswe"})]})]})])
    # 分頁（設定、做簡報）：選到的是白色圓角的一塊，其他只有字
    k = 2 * T.px(8) + 6
    tab = _element(style, "SkinNotebook.tab", [((), ("tb", k, ""), lambda: I.flat(pil_rr(k, k, T.px(8), ""), T.BG)), (("selected",), ("tb", k, T.CARD), lambda: _tab_img(k, T.CARD)),
                                               (("active",), ("tb", k, T.BTN_HOVER), lambda: _tab_img(k, T.BTN_HOVER))], border=T.px(8) + 1)
    style.layout("TNotebook.Tab", [(tab, {"sticky": "nswe", "children": [("Notebook.padding", {"sticky": "nswe", "children": [("Notebook.label", {"sticky": ""})]})]})])
    style.configure("TNotebook", tabmargins=(T.px(4), T.px(4), T.px(4), 0), bordercolor=T.BG, lightcolor=T.BG, darkcolor=T.BG)
    # 表格裡展開 / 收起的箭頭
    s2 = T.px(14)
    ind = _element(style, "SkinTree.indicator", [((), ("ti", s2, "r"), lambda: I.flat(I.image("cright", s2, T.MUTED), T.CARD)), (("user2",), ("ti", s2, ""), lambda: _blank(s2, s2, True)),
                                                 (("user1",), ("ti", s2, "d"), lambda: I.flat(I.image("cdown", s2, T.MUTED), T.CARD))], border=0, sticky="")
    style.layout("Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [(ind, {"side": "left", "sticky": ""}), ("Treeitem.image", {"side": "left", "sticky": ""}),
                                                                                       ("Treeitem.text", {"side": "left", "sticky": ""})]})])
    # 捲軸：細的圓條，沒有上下箭頭
    w, q = T.px(11), T.px(3)
    col, hot = T.SCROLL, T.mix_color(T.SCROLL, T.TEXT, 0.35)

    def bar(c, vert, on):
        def make():
            from PIL import Image
            ln = T.px(200)
            im = Image.new("RGBA", (w, ln) if vert else (ln, w), (0, 0, 0, 0))
            p = pil_rr(w - 2 * q, ln - 2, (w - 2 * q) // 2, c) if vert else pil_rr(ln - 2, w - 2 * q, (w - 2 * q) // 2, c)
            im.paste(p, (q, 1) if vert else (1, q))
            return I.flat(im, on)
        return ("sb", w, c, vert, on), make
    # 「Page.」（v0.119）：放在頁面灰底上的捲軸（樣品看板）；以前是白底，旁邊看起來多一條白的
    for pre, o, vert, on in (("", "Vertical", True, T.CARD), ("", "Horizontal", False, T.CARD), ("Page.", "Vertical", True, T.BG)):
        el = _element(style, f"Skin{pre}{o}.Scrollbar.thumb", [((), *bar(col, vert, on)), (("disabled",), ("sbx", w, vert, on), lambda v=vert, c=on: _blank(w, T.px(30), v, c)),
                                                              (("pressed",), *bar(hot, vert, on)), (("active",), *bar(hot, vert, on))],
                      border=(0, T.px(8)) if vert else (T.px(8), 0), width=w if vert else T.px(24), height=T.px(24) if vert else w)
        style.layout(f"{pre}{o}.TScrollbar", [(f"{o}.Scrollbar.trough", {"sticky": "ns" if vert else "we", "children": [(el, {"expand": "1", "sticky": "nswe"})]})])
        style.configure(f"{pre}{o}.TScrollbar", troughcolor=on, background=on, bordercolor=on, lightcolor=on, darkcolor=on, borderwidth=0, relief="flat", arrowsize=w)


def _tab_img(n, fill):
    """分頁：上面兩個圓角、下面直的（接到下面那一頁）。"""
    im = pil_rr(n, n * 2, T.px(8), fill)
    return I.flat(im.crop((0, 0, n, n)), T.BG)


def _blank(w, ln, vert, on=None):
    from PIL import Image
    return I.flat(Image.new("RGBA", (w, ln) if vert else (ln, w), (0, 0, 0, 0)), on or T.CARD)


def setup_checks(style, prefix, main):
    """勾選、單選（選到 = 這一頁的主色）。"""
    s, gap = T.px(15), T.px(5)

    def padded(im):
        from PIL import Image
        o = Image.new("RGBA", (s + gap, s), (0, 0, 0, 0))
        o.paste(im, (0, 0))
        return I.flat(o, T.CARD)

    def one(on, color, radio, line=None):
        return ("ind", s, on, color, radio, line), lambda: padded(pil_check(s, on, color, T.FIELD, line or T.CHECK_LINE, radio))
    for cls, radio in (("TCheckbutton", False), ("TRadiobutton", True)):
        k = cls[1:]
        el = _element(style, f"Skin{main[1:]}{k}.indicator", [((), *one(False, main, radio)), (("disabled", "selected"), *one(True, T.FAINT, radio)),
                                                              (("disabled",), *one(False, T.FAINT, radio, T.BORDER)), (("selected",), *one(True, main, radio)),
                                                              (("alternate",), *one(False, main, radio)), (("active",), *one(False, main, radio, main))],
                      border=0, sticky="")
        style.layout(f"{prefix}{cls}", [(f"{k}.padding", {"sticky": "nswe", "children": [(el, {"side": "left", "sticky": ""}),
                                                                                          (f"{k}.label", {"side": "left", "sticky": "nswe"})]})])


# ------------------------------------------------------------------------------------------------ 按鈕上的圖示
_Button = ttk.Button


class SkinButton(_Button):
    """ttk.Button：字最前面的符號換成自己畫的圖示、四角跟著底色。
    cget("text")、cget("style")、cget("image") 都還是程式設的原本那個（功能搜尋、導覽、排版檢查、測試不受影響）。"""

    def __init__(self, master=None, **kw):
        self._sk = {"text": str(kw.pop("text", "") or ""), "style": str(kw.pop("style", "") or ""), "image": kw.pop("image", "") or "",
                    "compound": str(kw.pop("compound", "") or ""), "width": kw.get("width")}
        super().__init__(master, **{**kw, **self._sk_options(master if master is not None else tk._default_root, True)})   # 一次設好（每個按鈕少問 Tk 三次）

    def _sk_options(self, w, style_too):
        """→ 真的要給 ttk 的 text / image / compound / width / style。w：拿來查樣式的元件（自己還沒建好時用上一層）。"""
        s, c, out = self._sk, _cache(w), {}
        style = str(s["style"] or "TButton")
        if T.LATER and style.split(".", 1)[0] in T.LATER:         # 別頁的樣式還沒做（開軟體的前幾秒）
            T.need_style(style.split(".", 1)[0])
        if style_too:
            try:
                bg = str(w.cget("bg")) if w is not self else str(self.master.cget("bg"))
            except (tk.TclError, AttributeError):
                bg = ""
            k = ("on", style, bg)
            if k not in c:
                c[k] = _on_bg(ttk.Style(w), style, bg) if bg else style
            self._sk_real = out["style"] = c[k]
        wide = s["width"] if s["width"] not in (None, "") else None
        if s["image"]:                                            # 程式自己給的圖（轉圈圈、工具列）：照它的
            rest = s["text"]
            if s["compound"] == "left" and I.split(rest)[0]:
                rest = I.split(rest)[1]
            out.update(text=rest, image=s["image"], compound=s["compound"] or "none")
            return out
        name, rest = I.split(s["text"])
        if not name:
            out.update(text=s["text"], image="", compound=s["compound"] or "none", width="" if wide is None else wide)
            return out
        k = ("bs", style, self._sk_real)
        if k not in c:                                            # 這種樣式的字高、每個狀態的字色和底色（只查一次）
            from tkinter import font as tkfont
            st = ttk.Style(w)
            fg = str(st.lookup(style, "foreground")) or T.TEXT
            sp = SPEC.get(self._sk_real) or SPEC.get(style)       # 每個狀態的底色先混好（不透明的圖快很多）
            c[k] = (tkfont.Font(root=w, font=st.lookup(style, "font") or "TkDefaultFont").metrics("linespace"),
                    ((fg, sp and (sp["fill"] or sp["bg"])), (str(st.lookup(style, "foreground", ("disabled",))) or T.FAINT, sp and (sp["dis"] or sp["bg"])),
                     (str(st.lookup(style, "foreground", ("active",))) or fg, sp and (sp["hover"] or sp["bg"]))))
        h, cols = c[k]
        size = min(T.px(14), h)
        gap = max(T.px(5) - 4, 0) if rest else 0                  # ttk 自己在圖和字之間留 4 點
        a, b, d = [self._sk_img(w, name, size, fg, h, gap, on) for fg, on in cols]
        out.update(text=rest, compound="left" if rest else "image", image=(a, "disabled", b, "active", d), width=wide if wide is not None else (0 if rest else ""))
        return out

    @staticmethod
    def _sk_img(w, name, size, color, h, gap, on):
        def make():
            from PIL import Image
            im = I.image(name, size, color, height=h)
            o = Image.new("RGBA", (im.width + gap, im.height), (0, 0, 0, 0))
            o.paste(im, (0, 0))
            return I.flat(o, on) if on else o
        return _photo(w, ("bi", name, size, color, h, gap, on), make)

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, str):
            return super().configure(cnf)
        kw = {**(cnf or {}), **kw}
        if not kw:
            return super().configure()
        mine = {k: kw.pop(k) for k in ("text", "style", "image", "compound") if k in kw}
        if "width" in kw:
            self._sk["width"] = kw["width"]
        if kw:
            super().configure(**kw)
        if mine:
            changed = {k for k, v in mine.items() if str(self._sk[k]) != str(v if v is not None else "")}
            for k, v in mine.items():
                self._sk[k] = "" if v is None else (v if k == "image" else str(v))
            if changed or "width" in kw:
                super().configure(**self._sk_options(self, "style" in changed))
        return None

    config = configure

    def cget(self, key):
        if key in ("text", "style", "image", "compound") and "_sk" in self.__dict__:
            v = self._sk[key]
            return str(v) if key == "image" else v
        return super().cget(key)

    __getitem__ = cget


_Tree = ttk.Treeview


class SkinTree(_Tree):
    """表格：欄位名稱和那一欄的內容對齊（以前名稱一律置中、內容靠左，看起來歪歪的）。"""

    def __init__(self, master=None, **kw):
        super().__init__(master, **kw)
        self._keep_padding = bool(kw.get("padding"))
        self.bind("<Map>", self._sk_heads, add="+")
        self._sk_pad, self._sk_job, self._sk_hist = None, None, []
        self.bind("<Configure>", lambda e: self._sk_soon(), add="+")
        self.bind("<Map>", lambda e: self._sk_soon(), add="+")

    def insert(self, *a, **kw):
        if self._sk_job is None:
            self._sk_soon()
        return super().insert(*a, **kw)

    def _sk_soon(self):
        if self._sk_job is None:
            try:
                self._sk_job = self.after_idle(self._sk_whole)
            except tk.TclError:
                self._sk_job = None

    def _sk_whole(self):
        """最下面一列放不下一整列時不畫一半（v0.126）：多出來的幾個像素留在表格裡面的下緣，外面的大小不變、不會重排。"""
        self._sk_job = None
        try:
            if not self.winfo_ismapped() or self._keep_padding:
                return
            h = self.winfo_height()
            box = next((b for b in (self.bbox(i) for i in self.get_children()[:1] or ()) if b), None) or self._sk_first()
            if h < 30 or not box or not box[3]:
                return
            edge = next((y for y in range(4) if self.identify_region(box[0] + 2, y) not in ("", "nothing")), 0)      # 外框幾點寬
            rem = (h - box[1] - edge) % box[3] if h - box[1] - edge > box[3] else 0
            if rem != self._sk_pad:
                self._sk_hist = (self._sk_hist + [h])[-4:]
                a = self._sk_hist
                if len(a) == 4 and a[0] == a[2] != a[1] == a[3]:      # 留白讓捲軸跑出來、捲軸又改變高度 → 來回跳：這個表格就不留（照以前的樣子）
                    self._keep_padding, rem = True, 0
                self._sk_pad = rem
                self.configure(padding=(0, 0, 0, rem))
        except tk.TclError:
            pass

    def _sk_first(self):
        """捲動過、第一列不在畫面上時：畫面上最上面那一列。"""
        h = self.winfo_height()
        for y in range(2, min(h, 90), 6):
            b = self.identify_row(y)                         # 標題列那裡會回「剛捲出去的那一列」，它沒有位置
            b = self.bbox(b) if b else None
            if b:
                return b
        return None

    _keep_padding = False                 # 自己有設 padding 的表格：不動

    def _sk_heads(self, e=None):
        try:
            for c in ("#0",) + tuple(self["columns"]):
                a = str(self.column(c, "anchor"))
                if a and str(self.heading(c, "anchor")) != a:
                    self.heading(c, anchor=a)
        except tk.TclError:
            pass


def install():
    """之後建立的 ttk.Button、ttk.Treeview 都用這裡的（很多檔案寫 ttk.Button(...)，在這裡換一次就好）。"""
    ttk.Button = SkinButton
    ttk.Treeview = SkinTree
