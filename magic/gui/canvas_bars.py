"""右欄（圖的上面、文字結果的上面）畫在 Canvas 上的按鈕列、標題、結果卡片（v0.64）。

要的寬度一律 1（width=1）、靠 pack(fill="x") 撐開：Canvas 預設要 10 cm 寬，會把右欄撐寬，
視窗很窄（Mac 1024 寬）時三欄互相擠、會換行的字一直重排停不下來。

Windows 上每個 Tk 元件切頁時都要各自顯示、重畫一次；右欄原本約 28 個元件（標題 4 個 Label、按鈕列、
結果卡片每張 3 個 Label、文字結果上面的標籤和按鈕…），每切一次機台都要重畫。改成：
  ButtonFlow  一排按鈕畫在一個 Canvas 上；真的 ttk.Button 還在（不排出來），點畫出來的按鈕 = invoke()。
              按鈕換字（configure(text=…)）、停用（state(["disabled"])）會自動重畫；放不下自動換行（不會被切掉）。
  HeadCanvas  圖的標題、副標題、提示、右邊的小標籤（「3 個檔案」）；太長自動換行。
  CardFlow    結果卡片（Tc、n、μ…）：一張一行「名稱 數值 補充」，放不下換行。
外觀、點的行為和原本一樣；導覽 / 功能搜尋要指某個按鈕時只閃那一格（flash_region）。
"""
from __future__ import annotations

import tkinter as tk

from . import theme as T
from .canvas_rows import _CanvasRow, _fit


def _btn_text(b):
    try:
        return str(b.cget("text"))
    except tk.TclError:
        return ""


def _btn_disabled(b):
    try:
        return bool(b.instate(["disabled"]))
    except (tk.TclError, AttributeError):
        return False


class ButtonFlow(_CanvasRow):
    """一排按鈕（左邊的照順序排、右邊的靠右）＋最前面一個小標題（可以不要）。
    flow.add(ttk.Button(flow, …), side="left" / "right") 加按鈕（按鈕的 master 用 flow 本身，不排出來）；
    set_visible(按鈕, True / False)；on_blank = 點空白處（不是按鈕的地方）要做的事（例如打開 / 收起樣式列）。"""

    def __init__(self, parent, bg=None, label=None, on_blank=None, tip=""):
        self.bg = bg or T.CARD
        super().__init__(parent, bg=self.bg, height=10, width=1)   # 要的寬度 1：不撐寬右欄（填滿 fill="x"）
        self.label = label
        self.on_blank = on_blank
        self.items = []                       # [(按鈕, side)]
        self.hidden = set()
        self.boxes = []                       # [((x0, y0, x1, y1), 按鈕)]
        self.hover = None
        self._pending = False
        self._base_tip = tip or (label or "")
        self._tip_text = self._base_tip
        self.configure(cursor="hand2" if on_blank else "")
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion, add="+")
        self.bind("<Leave>", lambda e: self._set_hover(None), add="+")

    # ------------------------------------------------------------------ 按鈕
    def add(self, b, side="left", **_kw):
        """加一個按鈕（WrapRow.add 一樣的用法；expand / padx / compact 不用了）。→ 按鈕"""
        self.items.append((b, side))
        b._flash_proxy = self
        flow = self
        for name in ("configure", "config"):              # 換字 / 停用 → 重畫（只改這個按鈕自己）
            orig = getattr(b, name)

            def wrapped(*a, _o=orig, **kw):
                r = _o(*a, **kw)
                if a or kw:
                    flow.redraw_soon()
                return r
            setattr(b, name, wrapped)
        orig_state = b.state

        def state(*a, _o=orig_state):
            r = _o(*a)
            if a:
                flow.redraw_soon()
            return r
        b.state = state
        self.redraw_soon()
        return b

    def set_visible(self, b, on):
        on = bool(on)
        if on == (b not in self.hidden):
            return
        if on:
            self.hidden.discard(b)
        else:
            self.hidden.add(b)
        self.redraw_soon()

    def is_visible(self, b):
        return any(x is b for x, _s in self.items) and b not in self.hidden

    def box_of(self, b):
        return next((bx for bx, x in self.boxes if x is b), None)

    def flash_region(self, w):
        b = self.box_of(w)
        return None if b is None else (b[0], b[1], b[2] - b[0], b[3] - b[1])

    def button_at(self, x, y):
        for (x0, y0, x1, y1), b in self.boxes:
            if x0 <= x < x1 and y0 <= y < y1:
                return b
        return None

    # ------------------------------------------------------------------ 滑鼠
    def _click(self, e):
        b = self.button_at(e.x, e.y)
        if b is None:
            if self.on_blank is not None:
                try:
                    self.on_blank()
                except tk.TclError:
                    pass
                return "break"
            return None
        if not _btn_disabled(b):
            try:
                b.invoke()
            except tk.TclError:
                pass
        return "break"

    def _motion(self, e):
        self._set_hover(self.button_at(e.x, e.y))

    def _set_hover(self, b):
        if b is self.hover:
            return
        self.hover = b
        tip = ""
        if b is not None:
            try:
                from .tips import tip_of                     # 和真的按鈕一樣的說明（TIPS、_tip_text、快捷鍵）
                tip = tip_of(b)
            except Exception:                                # noqa: BLE001 - 說明拿不到就顯示按鈕上的字
                tip = ""
            tip = tip or _btn_text(b)
        self._tip_text = tip or self._base_tip
        try:
            self.configure(cursor="hand2" if (b is not None or self.on_blank) else "")
        except tk.TclError:
            pass
        self.redraw_soon()

    # ------------------------------------------------------------------ 畫
    def redraw_soon(self):
        if not self._pending:
            self._pending = True
            try:
                self.after_idle(self._run)
            except tk.TclError:
                self._pending = False

    def _run(self):
        self._pending = False
        self.redraw()

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1:                  # 還沒排版（藏著的頁面、剛建好）：先不畫，排好收到 <Configure> 再畫（不先用猜的寬度畫一次、再換行一次）
            return
        self.delete("all")
        self.boxes = []
        f = self._font(9)
        lh = f.metrics("linespace")
        bh = lh + T.px(8)
        gap, padx = T.px(4), T.px(8)
        x, y = 0, 0
        if self.label:
            fb = self._font(9, "bold")
            lw = min(fb.measure(self.label), max(w - T.px(4), 0))
            self.create_text(0, y + bh / 2, text=_fit(fb, self.label, lw), font=fb, fill=T.MUTED, anchor="w")
            x = lw + T.px(8)
        vis = [(b, s) for b, s in self.items if b not in self.hidden]
        lefts = [b for b, s in vis if s != "right"]
        rights = [b for b, s in vis if s == "right"]

        def width_of(b):
            return min(f.measure(_btn_text(b)) + 2 * padx, w)

        def draw(b, bx, by):
            bw = width_of(b)
            dis = _btn_disabled(b)
            fill = T.SUBTLE if (b is self.hover and not dis) else T.CARD
            self.create_rectangle(bx, by + 1, bx + bw - 1, by + bh - 1, fill=fill, outline=T.BORDER)
            self.create_text(bx + bw / 2, by + bh / 2, text=_fit(f, _btn_text(b), bw - 2 * T.px(3)), font=f,
                             fill=T.FAINT if dis else T.TEXT)
            self.boxes.append(((bx, by, bx + bw, by + bh), b))
            return bw

        for b in lefts:
            bw = width_of(b)
            if x > 0 and x + bw > w:
                x, y = 0, y + bh + T.px(2)
            x += draw(b, x, y) + gap
        if rights:                                         # 靠右：這一行放得下就放這一行，不然換下一行
            need = sum(width_of(b) for b in rights) + gap * (len(rights) - 1)
            if x > 0 and x + need > w:
                y += bh + T.px(2)
            rx = w
            for b in reversed(rights):
                bw = width_of(b)
                if rx - bw < 0 and rx < w:
                    y += bh + T.px(2)
                    rx = w
                rx -= bw
                draw(b, rx, y)
                rx -= gap
        h = int(y + bh + 1)
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)


class HeadCanvas(_CanvasRow):
    """圖的標題（粗體大字）、副標題、提示（重點色）和右邊的小標籤；太長自動換行（不會被切掉）。"""

    def __init__(self, parent, key, bg=None):
        self.bg = bg or T.CARD
        super().__init__(parent, bg=self.bg, height=10, width=1)   # 要的寬度 1：不撐寬右欄（填滿 fill="x"）
        self.configure(cursor="")
        self.key = key
        self.title, self.sub, self.hint, self.chip = "尚未繪圖", "", "", ""
        self._tip_text = ""

    def set(self, title, sub="", hint="", chip=""):
        new = (str(title or ""), str(sub or ""), str(hint or ""), str(chip or ""))
        if new == (self.title, self.sub, self.hint, self.chip):
            return
        self.title, self.sub, self.hint, self.chip = new
        self._tip_text = "\n".join(t for t in new[:3] if t)
        self.redraw()

    def texts(self):
        return [t for t in (self.title, self.sub, self.hint, self.chip) if t]

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1:                  # 還沒排版（藏著的頁面、剛建好）：先不畫，排好收到 <Configure> 再畫（不先用猜的寬度畫一次、再換行一次）
            return
        self.delete("all")
        right = 0
        if self.chip:
            fc = self._font(9, "bold")
            cw = min(fc.measure(self.chip) + T.px(16), max(w // 2, T.px(40)))
            ch = fc.metrics("linespace") + T.px(4)
            self.create_rectangle(w - cw, 0, w - 1, ch, fill=T.CHIP, outline="")
            self.create_text(w - cw / 2, ch / 2, text=_fit(fc, self.chip, cw - T.px(8)), font=fc, fill=T.MUTED)
            right = cw + T.px(6)
        tw = max(w - right, T.px(40))
        y = 0
        for text, font, color in ((self.title, self._font(13, "bold"), T.TEXT), (self.sub, self._font(9), T.MUTED),
                                  (self.hint, self._font(9), T.accent(self.key)["text"])):
            if not text:
                continue
            item = self.create_text(0, y, text=text, font=font, fill=color, anchor="nw", width=tw)
            bb = self.bbox(item)
            y = (bb[3] if bb else y + font.metrics("linespace")) + 1
        h = max(int(y), T.px(10))
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)


class CardFlow(_CanvasRow):
    """結果卡片：[(名稱, 數值, 補充)]，一張一行「名稱 數值 補充」（重點色的淡底），放不下換到下一行。"""

    def __init__(self, parent, key, bg=None):
        self.bg = bg or T.CARD
        super().__init__(parent, bg=self.bg, height=10, width=1)   # 要的寬度 1：不撐寬右欄（填滿 fill="x"）
        self.configure(cursor="")
        self.key = key
        self.items = []
        self._tip_text = "這次分析最重要的幾個數字（細節在下面的文字結果）"

    def set_items(self, items):
        self.items = [tuple(str(v) for v in x) for x in (items or [])]
        self.redraw()

    def texts(self):
        return [t for it in self.items for t in it if t]

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1:                  # 還沒排版（藏著的頁面、剛建好）：先不畫，排好收到 <Configure> 再畫（不先用猜的寬度畫一次、再換行一次）
            return
        self.delete("all")
        a = T.accent(self.key)
        fn, fv = self._font(8), self._font(11, "bold")
        ch = fv.metrics("linespace") + T.px(4)
        pad, gap = T.px(6), T.px(8)
        x, y = T.px(4), T.px(3)
        for name, value, note in [tuple(it) + ("",) * (3 - len(it)) for it in self.items]:
            parts = [(name, fn, T.MUTED), (value, fv, a["text"])] + ([(note, fn, T.FAINT)] if note else [])
            ws = [f.measure(t) for t, f, _c in parts]
            cw = sum(ws) + T.px(4) * (len(parts) - 1) + 2 * pad
            if x > T.px(4) and x + cw > w:
                x, y = T.px(4), y + ch + T.px(4)
            cw = min(cw, w - x)
            self.create_rectangle(x, y, x + cw, y + ch, fill=a["soft"], outline="")
            tx = x + pad
            room = x + cw - pad
            for (t, f, c), tw in zip(parts, ws):
                t = _fit(f, t, room - tx)
                if not t:
                    break
                self.create_text(tx, y + ch / 2, text=t, font=f, fill=c, anchor="w")
                tx += f.measure(t) + T.px(4)
            x += cw + gap
        h = int(y + ch + T.px(3))
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)
