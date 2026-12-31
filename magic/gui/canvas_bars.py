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
from tkinter import font as tkfont

from . import skin as K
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
        self.badge = ("", "")                 # 小標題後面的一句狀態 (字, 顏色)：set_badge（v0.123）
        self.on_blank = on_blank
        self.items = []                       # [(按鈕, side)]
        self.hidden = set()
        self.boxes = []                       # [((x0, y0, x1, y1), 按鈕)]
        self.hover = None
        self._pending = False
        self._base_tip = tip                  # 指著空白處的說明（沒寫就不跳）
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

    def key_boxes(self):
        """按鈕；沒有按鈕但點整列有用的（展開 / 收起）＝整列一格。"""
        got = [bx for bx, b in self.boxes if not _btn_disabled(b)]
        if not got and self.on_blank is not None and self.winfo_width() > 1:
            return [(0, 0, self.winfo_width(), self.winfo_height())]
        return got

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
            _note(b)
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

    def set_badge(self, text, color=None):
        self.badge = (str(text or ""), color or T.MUTED)
        self.redraw_soon()

    def _same(self, more):
        """和上次畫的一模一樣（寬度、每顆按鈕的字和狀態、滑到哪一顆）→ 不用重畫。切頁時常常只是「請再畫一次」。"""
        sig = (more, self.hover, tuple((id(b), _btn_text(b), _btn_disabled(b), side, b in self.hidden, getattr(b, "_main_color", None)) for b, side in self.items))
        if sig == getattr(self, "_drawn", None):
            return True
        self._drawn = sig
        return False

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1:                  # 還沒排版（藏著的頁面、剛建好）：先不畫，排好收到 <Configure> 再畫（不先用猜的寬度畫一次、再換行一次）
            return
        if self._same((w, self.label, self.badge)):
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
            icon, text = K.I.split(self.label)                    # v0.116：小標題最前面的符號也用同一套圖示
            ix = 0
            if icon:
                ix = T.px(19)
                self.create_image(0, y + bh / 2, image=K.I.photo(self, icon, T.px(14), T.MUTED, on=str(self.cget("bg"))), anchor="w")
            lw = min(fb.measure(text), max(w - T.px(4) - ix, 0))
            self.create_text(ix, y + bh / 2, text=_fit(fb, text, lw), font=fb, fill=T.MUTED, anchor="w")
            x = ix + lw + T.px(8)
            if self.badge[0]:                                 # 放得下才畫（按鈕優先）：窄的時候不換行，文字結果裡本來就寫了
                need = sum(K.measure(self, f, _btn_text(b)) + gap for b, _s in self.items if b not in self.hidden)
                if x + f.measure(self.badge[0]) + need <= w:
                    self.create_text(x, y + bh / 2, text=self.badge[0], font=f, fill=self.badge[1], anchor="w")
                    x += f.measure(self.badge[0]) + T.px(8)
        vis = [(b, s) for b, s in self.items if b not in self.hidden]
        lefts = [b for b, s in vis if s != "right"]
        rights = [b for b, s in vis if s == "right"]

        def width_of(b):
            return min(K.measure(self, f, _btn_text(b)), w)

        def draw(b, bx, by):
            bw = width_of(b)
            dis = _btn_disabled(b)
            K.button(self, bx, by + 1, bx + bw, by + bh, _btn_text(b), f, b is self.hover, dis)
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


class GroupFlow(ButtonFlow):
    """v0.112：分組的按鈕列（「送到 [✍ 寫入樣品…] [→ 蝕刻精靈…]　匯出 [⧉ 複製] …」）畫在一張畫布上，取代 WrapRow：
    add_head(字) = 下一顆按鈕前面的小標題（換行時跟著那顆按鈕）；add(按鈕, compact=短的字)：一行放不下就全部換短的字，
    還是放不下才換行；按鈕有 _main_color 就用主色填滿。"""

    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self._heads, self._short, self._next = {}, {}, None

    def add_head(self, text):
        self._next = text

    def add(self, b, side="left", compact=None, **_kw):
        if compact:
            self._short[b] = compact
        if self._next:
            self._heads[b], self._next = self._next, None
        return super().add(b, side)

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1 or self._same((w, "group")):
            return
        self.delete("all")
        self.boxes = []
        f, fh = self._font(9), self._font(8)
        bh, gap, sep = f.metrics("linespace") + T.px(9), T.px(4), T.px(10)
        vis = [b for b, _s in self.items if b not in self.hidden]

        def sizes(short):
            """[(按鈕, 字, 按鈕寬, 小標題, 小標題寬（含間距）)]"""
            out = []
            for b in vis:
                t = self._short.get(b, _btn_text(b)) if short else _btn_text(b)
                head = self._heads.get(b, "")
                out.append((b, t, min(K.measure(self, f, t), w), head, fh.measure(head) + gap if head else 0))
            return out

        def one_line(sz):
            return sum(bw + hw + (sep if hd and i else gap if i else 0) for i, (_b, _t, bw, hd, hw) in enumerate(sz))
        def rows(sz):
            n, x = 1, 0
            for i, (_b, _t, bw, hd, hw) in enumerate(sz):
                x += (sep if hd else gap) if i else 0
                if x > 0 and x + hw + bw > w:
                    n, x = n + 1, 0
                x += (hw if hd and x + hw + bw <= w else 0) + bw
            return n
        sz = sizes(False)
        if one_line(sz) > w and rows(sizes(True)) < rows(sz):          # v0.124：縮短了行數也不會變少就不縮
            sz = sizes(True)
        x = y = 0
        for i, (b, t, bw, head, hw) in enumerate(sz):
            if i:
                x += sep if head else gap
            if x > 0 and x + hw + bw > w:
                x, y = 0, y + bh + T.px(3)
            if head and x + hw + bw <= w:
                self.create_text(x, y + bh / 2, text=head, font=fh, fill=T.FAINT, anchor="w")
                x += hw
            dis = _btn_disabled(b)
            K.button(self, x, y + 1, x + bw, y + bh, t, f, b is self.hover, dis, None if dis else getattr(b, "_main_color", None))
            self.boxes.append(((x, y, x + bw, y + bh), b))
            x += bw
        h = int(y + bh + 1)
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)


class ActionFlow(GroupFlow):
    """v0.122：參數區下面那一排「▶ 繪圖　⇩ 結果 ▾　↻ 重做 ▾　…　☑ 自動重畫」畫在一張畫布上。
    原本是 5～7 個元件，切到 PPMS / SQUID / Raman / Etching 每次都要一個一個畫（電腦忙的時候一個要 3 ms）。
    add(按鈕, side="right", compact=短的字)；主要（Accent）的實心、其他主色淡底，大小、顏色和原本的樣式一樣；
    add(勾選, var=變數)：畫成勾選框，變數從別的地方改了也會重畫。一行放不下：先換短的字，還是放不下才換行。"""

    def __init__(self, parent, key, **kw):
        super().__init__(parent, **kw)
        self.key = key
        self._vars = {}
        self.configure(height=self._row_h() + 1)           # 還沒排版前就先要一行的高度（外面分配上下空間要用）

    def add(self, b, side="left", compact=None, var=None, **_kw):
        if compact:
            b._tip_label = _btn_text(b)                    # 換成短的字時，停上去還是看得到完整名稱
        if var is not None:
            self._vars[b] = var
            var.trace_add("write", lambda *_a: self.redraw_soon())
        return super().add(b, side, compact=compact)

    def _look(self, b):
        """→ (字型, 左右留白, 上下留白, 是不是主要按鈕)；和 theme.py 的 Accent / Ghost 一樣。"""
        if ".Accent." in str(b.cget("style")):
            return self._font(10, "bold"), 16, 8, True
        return self._font(10), 10, 7, False

    def _row_h(self):
        return self._font(10, "bold").metrics("linespace") + 2 * T.px(8)

    def _click(self, e):
        b = self.button_at(e.x, e.y)
        if b is not None and b not in self._vars and not _btn_disabled(b):
            from .tips import note_press
            note_press(b)
        return super()._click(e)

    def _spin(self, b):
        """正在轉圈圈的圖（motion.Spinner 設在真的按鈕上）；沒有 → ""。"""
        try:
            return str(b.cget("image") or "") if b not in self._vars else ""
        except tk.TclError:
            return ""

    def _checked(self, b):
        try:
            return bool(self._vars[b].get())
        except (tk.TclError, KeyError):
            return False

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1 or self._same((w, tuple(self._checked(b) for b in self._vars), tuple(self._spin(b) for b, _s in self.items))):
            return
        self.delete("all")
        self.boxes = []
        a, fc = T.accent(self.key), self._font(10)
        bh, gap, box = self._row_h(), T.px(6), T.px(15) + T.px(5)
        vis = [(b, s) for b, s in self.items if b not in self.hidden]
        order = [x for x in vis if x[1] != "right"] + [x for x in vis if x[1] == "right"]

        def sizes(short):
            """short = 哪幾個用短的字 → [(元件, 字, 寬, 靠右)]"""
            out = []
            for b, side in order:
                t = self._short[b] if b in short else _btn_text(b)
                if b in self._vars:
                    bw = box + fc.measure(t) + T.px(2)
                else:
                    f, px_, _py, _m = self._look(b)
                    bw = K.measure(self, f, t, px_)
                out.append((b, t, min(bw, w), side == "right"))
            return out

        def total(sz):
            return sum(x[2] for x in sz) + gap * max(len(sz) - 1, 0)
        def wrap(sz):
            out = [[]]
            for it in sz:
                if out[-1] and total(out[-1] + [it]) > w:
                    out.append([])
                out[-1].append(it)
            return out
        short = set()                                      # v0.123：從後面一個一個縮，前面的（⇩ 結果）最後才縮（以前差一點就全部變成圖示）
        lines = wrap(sizes(short))
        least = len(wrap(sizes(set(self._short))))         # v0.124：全部縮了還是要換行 → 只縮到行數一樣就好（有空位就不要只剩圖示）
        for b, _side in reversed(order):
            if len(lines) <= least:
                break
            if b in self._short:
                short.add(b)
                lines = wrap(sizes(short))
        y = 0
        for k, line in enumerate(lines):
            y += T.px(3) if k else 0
            x, rx = 0, w - (total([i for i in line if i[3]]))
            for b, t, bw, right in line:
                x0, x = (rx, x) if right else (x, x + bw + gap)
                rx += bw + gap if right else 0
                dis, hot = _btn_disabled(b), b is self.hover
                if b in self._vars:
                    K.check(self, x0, y + bh / 2, self._checked(b), a["main"], disabled=dis)
                    self.create_text(x0 + box, y + bh / 2, text=_fit(fc, t, bw - box), font=fc, anchor="w",
                                     fill=T.FAINT if dis else a["text"] if hot else T.TEXT)
                else:
                    f, _px, py, main = self._look(b)
                    h_ = f.metrics("linespace") + 2 * T.px(py)
                    y0 = y + (bh - h_) // 2
                    if main:
                        fill, fg = (T.BORDER, T.FAINT) if dis else (a["dark"] if hot else a["main"], a.get("on", "#ffffff"))
                    else:
                        fill, fg = (T.BTN, T.FAINT) if dis else (T.mix_color(a["soft"], a["main"], 0.14) if hot else a["soft"], a["text"])
                    K.rr(self, x0, y0, x0 + bw, y0 + h_, fill)
                    spin = self._spin(b)
                    if spin:                               # 轉圈圈：放在圖示的位置，寬度不變、旁邊的不會動
                        rest = K.I.split(t)[1] or t
                        tx = x0 + (bw + K.icon_px() + T.px(5)) / 2
                        it_ = self.create_text(tx, y0 + h_ / 2, text=_fit(f, rest, bw - K.icon_px() - T.px(8)), font=f, fill=fg)
                        self.create_image(self.bbox(it_)[0] - T.px(3), y0 + h_ / 2, image=spin, anchor="e")
                    else:
                        K.label(self, x0 + T.px(3), y0, x0 + bw - T.px(3), y0 + h_, t, f, fg, on=fill)
                self.boxes.append(((x0, y, x0 + bw, y + bh), b))
            y += bh
        if int(float(self.cget("height"))) != int(y + 1):
            self.configure(height=int(y + 1))


class SectionHead(ButtonFlow):
    """v0.97：一段的標題列（圖示＋粗體標題＋小字備註＋右邊的按鈕）畫在一張畫布上。
    原本用 section_title 是外框、圖示、標題、備註、按鈕各一個元件；AFM 中欄 4 段就佔 17 個。
    按鈕照 ButtonFlow 的規則：真的 ttk.Button（master = 這個標題），只是用畫的；說明、導覽、測試都照樣找得到。
    on_blank = 點整列（標題、空白處）要做的事，和按鈕一樣是展開 / 收起。
    v0.99：多一個小標籤 chip（和 FileHead 一樣的 set(text, fg)）；標題和按鈕放不下同一行時，按鈕換到第二行；
    set_title / set_icon 可以之後再改；set_tip = 停在標題上的說明。"""

    def __init__(self, parent, text, icon="", color=None, on_blank=None, bg=None):
        super().__init__(parent, bg=bg, on_blank=on_blank)
        self.icon, self.color = icon, color or T.MUTED
        self.title = text
        self.note = ""
        self.tip = ""
        self.chip = _ChipProxy(self)

    def _set(self, name, text):
        text = str(text or "")
        if text != getattr(self, name):
            setattr(self, name, text)
            self.redraw_soon()

    def set_note(self, text):
        self._set("note", text)

    def set_title(self, text):
        self._set("title", text)

    def set_icon(self, text):
        self._set("icon", text)

    def set_tip(self, text):
        self._set("tip", text)

    def texts(self):
        return [t for t in (self.icon, self.title, self.note, self.chip.text) if t]

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1:                                          # 還沒排版：排好收到 <Configure> 再畫
            return
        if self._same((w, self.icon, self.color, self.title, self.note, self.tip, self.chip.text, self.chip.fg)):
            return
        self.delete("all")
        self.boxes = []
        fi, ft, f, fc = self._font(12, "bold"), self._font(11, "bold"), self._font(9), self._font(9, "bold")
        gap = T.px(4)
        bh = f.metrics("linespace") + T.px(8)
        vis = [b for b, _s in self.items if b not in self.hidden]
        widths = [min(K.measure(self, f, _btn_text(b)), w) for b in vis]
        bw_all = sum(widths) + gap * max(len(vis) - 1, 0)
        ic = (self.title if self.title in K.I.FEATURE else K.I.split(self.icon)[0]) if self.icon else ""   # 分析功能的標題：用它自己的小圖
        x = ((T.px(20) if ic else fi.measure(self.icon)) + T.px(7)) if self.icon else 0
        chip = self.chip.text.strip()
        cw = (fc.measure(chip) + T.px(16)) if chip else 0
        tw = ft.measure(self.title)
        two = bool(vis) and x + tw + T.px(6) + (cw + T.px(6) if chip else 0) + bw_all > w
        th = max(ft.metrics("linespace"), fi.metrics("linespace"))
        h1 = max(th, bh if (vis and not two) or chip else 0) + 1
        y2 = (h1 + T.px(2)) if two else (h1 - bh) / 2        # 按鈕的上緣

        rx = w
        for b, bw in zip(reversed(vis), reversed(widths)):
            if rx - bw < 0 and rx < w:                        # 連一行都放不下：再換行
                rx, y2 = w, y2 + bh + T.px(2)
            dis = _btn_disabled(b)
            main = None if dis else getattr(b, "_main_color", None)      # v0.104：最主要的那顆用主色填滿
            K.button(self, rx - bw, y2 + 1, rx, y2 + bh, _btn_text(b), f, b is self.hover, dis, main)
            self.boxes.append(((rx - bw, y2, rx, y2 + bh), b))
            rx -= bw + gap
        right = w if two or not vis else rx - T.px(2)
        if chip:
            cx0 = max(right - cw, x + T.px(40))
            K.chip(self, cx0, (h1 - bh) / 2 + 2, right, (h1 + bh) / 2 - 2, _fit(fc, chip, right - cx0 - T.px(8)), fc, self.chip.fg)
            right = cx0 - T.px(6)
        if ic:
            self.create_image(0, h1 / 2, image=K.I.photo(self, ic, T.px(20), self.color, on=self.bg), anchor="w")
        elif self.icon:
            self.create_text(0, h1 / 2, text=self.icon, font=fi, fill=self.color, anchor="w")
        title = _fit(ft, self.title, right - x)
        self.create_text(x, h1 / 2, text=title, font=ft, fill=T.TEXT, anchor="w")
        x += ft.measure(title) + T.px(8)
        note = _fit(f, self.note, right - x)                # 放不下就用「…」縮短（全文在滑鼠說明）
        if note:
            self.create_text(right, h1 / 2, text=note, font=f, fill=T.MUTED, anchor="e")
        self._base_tip = "\n".join(t for t in (self.title if title != self.title else "",
                                               self.note if note != self.note else "", self.tip) if t)
        if self.hover is None:
            self._tip_text = self._base_tip
        h = int(y2 + bh + 1) if two else int(h1)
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
        self.cards = []                                      # v0.117：這次最重要的幾個數字，放得下就放在標題右邊的空白
        self.cards_shown, self.on_cards = False, None        # on_cards()：放得下 ↔ 放不下（FigurePanel 用另外一列）
        self.partial = False
        self.on_copy, self._card_boxes = None, []            # 點一格數字 = 複製
        self._tip_text = self._base_tip = ""
        self.bind("<Motion>", self._over_card, add="+")
        self.bind("<Button-1>", self._click_card, add="+")

    def _card_at(self, e):
        return next((t for x0, y0, x1, y1, t in self._card_boxes if x0 <= e.x <= x1 and y0 <= e.y <= y1), None)

    def _over_card(self, e):
        t = self._card_at(e)
        self.configure(cursor="hand2" if t else "")
        self._tip_text = f"{t}（點一下複製）" if t else self._base_tip

    def _click_card(self, e):
        t = self._card_at(e)
        if t and self.on_copy is not None:
            self.on_copy(t)

    def set_cards(self, items):
        items = [tuple(str(v) for v in it) + ("",) * (3 - len(it)) for it in (items or [])]
        if items != self.cards:
            self.cards = items
            self.redraw()

    def _place_cards(self, w, right):
        """數字放在標題右邊（一格 = 上面大字的數值、下面小字的名稱）→ [(x0, x1, 名稱, 數值, 補充, 完整的補充)]；放不下 → []。"""
        if not self.cards:
            return []
        fv, fn = self._font(13, "bold"), self._font(8)
        pad, gap, sep = T.px(9), T.px(6), T.px(6)
        from ..core.panes import fit_middle
        left = max(fv.measure(self.title), min(self._font(9).measure(self.sub), int(w * 0.34))) + T.px(16)
        tries = [(self.cards, None), (self.cards, T.px(66)), (self.cards, 0)]
        if self.partial:                                      # v0.124：視窗矮、下面那一列收起來時，至少放前面幾個（以前一個都看不到）
            tries += [(self.cards[:k], 0) for k in range(len(self.cards) - 1, 0, -1)]
        for cards, most in tries:                             # 放不下：補充的字（配方、檔名）縮短再試一次（停在上面看得到完整的）
            cells = []
            for name, value, note in cards:
                small = note if most is None else fit_middle(fn.measure, note, max(most, fv.measure(value) - fn.measure(name) - sep, 1), 0.4)
                cells.append((max(fv.measure(value), fn.measure(name) + (sep + fn.measure(small) if small else 0)) + 2 * pad, name, value, small, note))
            need = sum(c[0] for c in cells) + gap * (len(cells) - 1)
            if left + need <= w - right:
                x, out = w - right - need, []
                for cw, name, value, small, note in cells:
                    out.append((x, x + cw, name, value, small, note))
                    x += cw + gap
                return out
        return []

    def set(self, title, sub="", hint="", chip=""):
        new = (str(title or ""), str(sub or ""), str(hint or ""), str(chip or ""))
        if new == (self.title, self.sub, self.hint, self.chip):
            return
        self.title, self.sub, self.hint, self.chip = new
        self._tip_text = self._base_tip = "\n".join(t for t in new[:3] if t)
        self.redraw()

    def texts(self):
        return [t for t in (self.title, self.sub, self.hint, self.chip) if t] + ([t for it in self.cards for t in it if t] if self.cards_shown else [])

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
            K.chip(self, w - cw, 0, w, ch, _fit(fc, self.chip, cw - T.px(8)), fc)
            right = cw + T.px(6)
        cards = self._place_cards(w, right + (T.px(4) if right else 0))
        self._card_boxes = []
        if cards:
            fv, fn, a = self._font(13, "bold"), self._font(8), T.accent(self.key)
            ch = fv.metrics("linespace") + fn.metrics("linespace") + T.px(5)
            for x0, x1, name, value, note, full in cards:
                K.rr(self, x0, 0, x1, ch, a["soft"], r=T.px(7))
                self._card_boxes.append((x0, 0, x1, ch, f"{name} = {value}" + (f"（{full}）" if full else "")))
                self.create_text(x0 + T.px(9), T.px(1), text=value, font=fv, fill=a["text"], anchor="nw")
                self.create_text(x0 + T.px(9), T.px(1) + fv.metrics("linespace"), text=name, font=fn, fill=T.MUTED, anchor="nw")
                if note:
                    self.create_text(x0 + T.px(9) + fn.measure(name) + T.px(6), T.px(1) + fv.metrics("linespace"), text=note, font=fn, fill=T.FAINT, anchor="nw")
            right = w - cards[0][0] + T.px(10)
        if bool(cards) != self.cards_shown:
            self.cards_shown = bool(cards)
            if self.on_cards is not None:
                self.after_idle(self.on_cards)
        tw = max(w - right, T.px(40))
        y = 0
        for text, font, color in ((self.title, self._font(13, "bold"), T.TEXT), (self.sub, self._font(9), T.MUTED),
                                  (self.hint, self._font(9), T.accent(self.key)["text"])):
            if not text:
                continue
            if text is self.hint and cards:                    # 提示在數字下面，整列都可以用
                y, tw = max(y, ch + T.px(3)), w
            elif text is self.sub and cards:                   # 檔名留一行：太長、好幾個檔時省略中間（停在上面看得到完整的）
                from ..core.panes import fit_middle
                text = fit_middle(font.measure, text, tw)
            item = self.create_text(0, y, text=text, font=font, fill=color, anchor="nw", width=tw)
            bb = self.bbox(item)
            y = (bb[3] if bb else y + font.metrics("linespace")) + 1
        if cards:
            y = max(y, ch + 1)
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
            K.rr(self, x, y, x + cw, y + ch, a["soft"])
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


# ---------------------------------------------------------------------------------------------- 圖標題與樣式（v0.64）
def _pads(v):
    """pack_info 的 padx / pady（"4"、"4 0"、(4, 0)）→ (左, 右)。"""
    if isinstance(v, (tuple, list)):
        vals = [int(float(x)) for x in v]
    else:
        vals = [int(float(x)) for x in str(v).split()] or [0]
    return (vals[0], vals[-1]) if vals else (0, 0)


class _FormRow:
    """FormFlow 的一列（和 widgets.Flow 一樣的用法：row.group() 建一組，裡面用 pack 排）。"""

    def __init__(self, flow):
        self.flow = flow
        self.groups = []

    def group(self):
        g = tk.Frame(self.flow, bg=self.flow.bg)          # 不排出來：平常照它的樣子畫在畫布上
        self.groups.append(g)
        self.flow.redraw_soon()
        return g

    def schedule(self):
        self.flow.redraw_soon()

    relayout = schedule


class FormFlow(tk.Canvas):
    """「圖標題與樣式」那三列（約 55 個元件）畫在一張畫布上。

    寫法和原本的 widgets.Flow 一樣（flow.row().group() 建一組，組裡面照樣建 Label / Entry / Combobox / Spinbox /
    Checkbutton / Button 並 pack），只是每一組的 Frame 不排出來，畫布照它們的樣子畫（名稱、目前的值、勾選、按鈕）。
    滑鼠移到哪一組，就把那一組真的 Frame 放到那個位置（create_window）：點下去就是真的輸入框 / 下拉 / 加減按鈕，
    說明、快捷鍵、Return / 離開欄位都照原本的。滑鼠移開（而且沒在那一組打字、沒開著選單）就收回來、重畫成圖。
    一次最多只有一組（3–6 個元件）真的排出來：打開樣式列、切機台都不用排 55 個元件。"""

    def __init__(self, parent, bg):
        self.bg = bg
        super().__init__(parent, bg=bg, highlightthickness=1, highlightbackground=T.BORDER, bd=0, height=10, width=1)
        self.rows = []
        self.boxes = []                       # [((x0, y0, x1, y1), group)]
        self.active = None                    # (group, window item)
        self._pending = False
        self._leave_job = None
        self._traced = set()
        self._fonts = {}
        self._last_w = 0
        self._tip_text = "圖標題、圖的大小、圖表樣式（滑鼠移過去就可以改）"
        self.bind("<Configure>", self._on_conf, add="+")
        self.bind("<Motion>", self._motion, add="+")
        self.bind("<Leave>", lambda e: self._leave_soon(), add="+")

    def row(self):
        r = _FormRow(self)
        self.rows.append(r)
        return r

    # ------------------------------------------------------------------ 量 / 畫
    def _font_of(self, spec):
        k = str(spec)
        f = self._fonts.get(k)
        if f is None:
            try:
                f = tkfont.Font(root=self, font=spec)
            except tk.TclError:
                f = tkfont.Font(root=self, font=T.font(9))
            self._fonts[k] = f
        return f

    def _children(self, g):
        try:
            return g.pack_slaves()
        except tk.TclError:
            return []

    def _size_of(self, g):
        """一組要多大（照裡面每個元件要的大小和 pack 的間距）→ (寬, 高)。"""
        w, h = 0, 0
        for c in self._children(g):
            try:
                info = c.pack_info()
                px, py = _pads(info.get("padx", 0)), _pads(info.get("pady", 0))
                w += px[0] + c.winfo_reqwidth() + px[1]
                h = max(h, py[0] + c.winfo_reqheight() + py[1])
            except tk.TclError:
                continue
        return w, h

    def _watch(self, c):
        """值變了要重畫：追蹤元件的變數（textvariable / variable）。"""
        for opt in ("textvariable", "variable"):
            try:
                name = str(c.cget(opt))
            except tk.TclError:
                continue
            if name and name not in self._traced:
                self._traced.add(name)
                try:
                    cmd = self.register(lambda *a: self.redraw_soon())
                    self.tk.call("trace", "add", "variable", name, "write", cmd)
                except tk.TclError:
                    pass
        if not hasattr(c, "_flash_proxy"):
            c._flash_proxy = self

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

    def _on_conf(self, e):
        if e.width != self._last_w:
            self._last_w = e.width
            self.redraw()

    def redraw(self):
        try:
            W = self.winfo_width()
        except tk.TclError:
            return
        if W <= 1:
            return
        self.delete("d")
        self.boxes = []
        gap, pady = T.px(6), T.px(2)
        y = T.px(2)
        for r in self.rows:
            x, line = T.px(4), []
            for g in r.groups:
                gw, gh = self._size_of(g)
                if gw <= 0:
                    continue
                if line and x + gw > W - T.px(4):
                    y += self._draw_line(line, y) + pady
                    x, line = T.px(4), []
                line.append((x, g, gw, gh))
                x += gw + gap
            y += self._draw_line(line, y) + pady
        if self.active is not None:                         # 正在用的那一組：搬到新的位置
            b = self.box_of_group(self.active[0])
            if b is None:
                self._deactivate()
            else:
                try:
                    self.coords(self.active[1], b[0], b[1])
                    self.tag_raise(self.active[1])
                except tk.TclError:
                    pass
        h = int(y + T.px(2))
        try:
            if int(float(self.cget("height"))) != h:
                self.configure(height=h)
        except tk.TclError:
            pass

    def _draw_line(self, line, y):
        """畫一行（高矮不一樣的上下置中，v0.116）→ 這一行多高。"""
        h = max((gh for _x, _g, _w, gh in line), default=0)
        for x, g, gw, gh in line:
            y0 = y + (h - gh) // 2
            self._draw_group(g, x, y0, gh)
            self.boxes.append(((x, y0, x + gw, y0 + gh), g))
        return h

    def _draw_group(self, g, x, y, gh):
        for c in self._children(g):
            self._watch(c)
            try:
                info = c.pack_info()
                px = _pads(info.get("padx", 0))
                cw, ch = c.winfo_reqwidth(), c.winfo_reqheight()
            except tk.TclError:
                continue
            x += px[0]
            cy = y + gh / 2
            cls = c.winfo_class()
            try:
                dis = bool(c.instate(["disabled"])) if hasattr(c, "instate") else False
            except tk.TclError:
                dis = False
            f = self._font_of(T.font(9))
            if cls == "Label":
                try:
                    fl = self._font_of(c.cget("font"))
                    col = c.cget("fg")
                except tk.TclError:
                    fl, col = f, T.MUTED
                self.create_text(x, cy, text=str(c.cget("text")), font=fl, fill=col, anchor="w", tags=("d",))
            elif cls in ("TEntry", "TCombobox", "TSpinbox"):
                y0 = cy - ch / 2 + 1
                K.rr(self, x, y0, x + cw, y0 + ch - 2, T.SUBTLE if dis else T.FIELD, T.BORDER if dis else T.LINE, r=T.px(K.R_FIELD), tags=("d",))
                try:
                    val = str(c.get())
                except tk.TclError:
                    val = ""
                room = cw - T.px(8) - (T.px(14) if cls != "TEntry" else 0)
                self.create_text(x + T.px(4), cy, text=_fit(f, val, room), font=f, fill=T.FAINT if dis else T.TEXT,
                                 anchor="w", tags=("d",))
                if cls == "TCombobox":
                    self.create_image(x + cw - T.px(5), cy, image=K.I.photo(self, "cdown", T.px(11), T.MUTED, on=T.SUBTLE if dis else T.FIELD), anchor="e", tags=("d",))
                elif cls != "TEntry":
                    for icon, up in (("cup", -1), ("cdown", 1)):
                        self.create_image(x + cw - T.px(12), cy + up * T.px(4), image=K.I.photo(self, icon, T.px(9), T.MUTED, on=T.SUBTLE if dis else T.FIELD), tags=("d",))
            elif cls == "TCheckbutton":
                try:
                    on = bool(int(self.getvar(str(c.cget("variable")))))
                except (tk.TclError, ValueError):
                    try:
                        on = str(self.getvar(str(c.cget("variable")))).lower() in ("1", "true")
                    except tk.TclError:
                        on = False
                page = next((p for p in str(c.cget("style")).split(".") if p in T.ACCENTS), "")      # 勾起來的顏色和滑過去之後真的那個一樣
                K.check(self, x, cy, on, T.accent(page)["main"] if page else T.CHECK_ON, disabled=dis, tags=("d",))
                self.create_text(x + T.px(20), cy, text=str(c.cget("text")), font=f,
                                 fill=T.FAINT if dis else T.TEXT, anchor="w", tags=("d",))
            elif cls == "TButton":
                y0 = cy - ch / 2 + 1
                K.button(self, x, y0, x + cw, y0 + ch - 2, str(c.cget("text")), f, disabled=dis, tags=("d",))
            elif hasattr(c, "paint"):                          # 自己畫的（圖表樣式的小圖）：同一段程式畫在這裡
                c.paint(self, x, cy - ch / 2, tags=("d",))
            x += cw + px[1]

    # ------------------------------------------------------------------ 換成真的元件
    def box_of_group(self, g):
        return next((b for b, gg in self.boxes if gg is g), None)

    def group_of(self, w):
        m = w
        while m is not None:
            for r in self.rows:
                if m in r.groups:
                    return m
            m = getattr(m, "master", None)
        return None

    def group_at(self, x, y):
        for (x0, y0, x1, y1), g in self.boxes:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return g
        return None

    def activate(self, g):
        """把這一組真的 Frame 放到畫的位置（之前那一組收回來）。→ 那一組有沒有放上去"""
        if self.active is not None and self.active[0] is g:
            return True
        b = self.box_of_group(g)
        if b is None:
            self.redraw()
            b = self.box_of_group(g)
        if b is None:
            return False
        self._deactivate()
        try:
            item = self.create_window(b[0], b[1], window=g, anchor="nw")
        except tk.TclError:
            return False
        if not getattr(g, "_form_leave", False):            # 滑鼠從這一組移到畫布外面：等一下收回來
            g._form_leave = True
            g.bind("<Leave>", lambda e: self._leave_soon(), add="+")
        self.active = (g, item)
        return True

    def _deactivate(self):
        if self.active is None:
            return
        _g, item = self.active
        self.active = None
        try:
            self.delete(item)
        except tk.TclError:
            pass
        self.redraw_soon()

    def _busy_in(self, g):
        """那一組正在用（焦點在裡面、開著選單 / 下拉）→ 不要收回來。"""
        try:
            f = self.focus_get()
        except (tk.TclError, KeyError):
            f = None
        if f is not None and str(f).startswith(str(g) + "."):
            return True
        try:
            if self.grab_current() is not None:
                return True
        except (tk.TclError, KeyError):
            pass
        return False

    def _pointer_in(self, g):
        try:
            x, y = self.winfo_pointerxy()
            w = self.winfo_containing(x, y)
        except (tk.TclError, KeyError):
            return False
        return w is not None and (w is g or str(w).startswith(str(g) + "."))

    def _motion(self, e):
        g = self.group_at(e.x, e.y)
        if g is not None:
            if self.active is None or self.active[0] is not g:
                if self.active is None or not self._busy_in(self.active[0]):
                    self.activate(g)
        elif self.active is not None:
            self._leave_soon()

    def _leave_soon(self):
        if self._leave_job is not None:
            return
        try:
            self._leave_job = self.after(400, self._leave_check)
        except tk.TclError:
            self._leave_job = None

    def _leave_check(self):
        self._leave_job = None
        if self.active is None:
            return
        g = self.active[0]
        if self._pointer_in(g) or self._busy_in(g):
            self._leave_soon()                              # 還在用：等一下再看
            return
        self._deactivate()

    def flash_region(self, w):
        """導覽 / 功能搜尋要指某個元件：打開那一組（真的元件放上去），閃那一組。"""
        g = self.group_of(w)
        if g is None:
            return None
        self.activate(g)
        b = self.box_of_group(g)
        return None if b is None else (b[0], b[1], b[2] - b[0], b[3] - b[1])


# ---------------------------------------------------------------------------------------------- 檔案列上面兩行（v0.64）
class _ChipProxy:
    """FileHead 右上角的小標籤（「3 個檔案」）：和 widgets.Chip 一樣的 set(text, fg)。"""

    def __init__(self, cv):
        self.cv, self.text, self.fg = cv, "", T.MUTED

    def set(self, text, fg=None, bg=None):
        self.text = str(text or "")
        if fg:
            self.fg = fg
        self.cv.redraw_soon()

    def configure(self, **kw):
        if "text" in kw:
            self.text = str(kw["text"] or "")
        if kw.get("fg"):
            self.fg = kw["fg"]
        self.cv.redraw_soon()

    config = configure

    def cget(self, k):
        return {"text": self.text, "fg": self.fg}.get(k, "")


class FileHead(_CanvasRow):
    """量測頁中欄最上面兩行：「☰ PPMS 資料　3 個檔案 ?」和「資料夾路徑｜選資料夾｜選檔案｜↻」。
    原本約 11 個元件（標題兩個 Label、小標籤、四個按鈕、路徑 Label、三個 Frame），改成一張畫布：
    真的按鈕還在（不排出來，點畫出來的按鈕 = invoke()），路徑依寬度從前面省略（滑鼠停上去看完整路徑）。"""

    def __init__(self, parent, title, icon, color, bg=None):
        self.bg = bg or T.CARD
        super().__init__(parent, bg=self.bg, height=10, width=1)
        self.title, self.icon, self.color = title, icon, color
        self.chip = _ChipProxy(self)
        self.path, self.path_fg = "（還沒有選資料夾）", T.MUTED
        self.items = []                       # [(按鈕, 第幾行 1 / 2)]
        self.boxes = []                       # [((x0, y0, x1, y1), 按鈕 或 "path" 或 ("chip", 字))]
        self.chips, self.on_chip = [], None   # v0.126：第三行的常見字 [(字, 幾個檔, 選了嗎)]；空的 = 沒有那一行
        self.hover = None
        self._pending = False
        self._tip_text = ""
        self.configure(cursor="")
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion, add="+")
        self.bind("<Leave>", lambda e: self._set_hover(None), add="+")

    def add(self, b, line=2):
        """加一個按鈕（master 用這個畫布，不排出來）；line 1 = 標題那一行右邊，2 = 路徑那一行右邊。"""
        self.items.append((b, line))
        b._flash_proxy = self
        for name in ("configure", "config"):
            orig = getattr(b, name)

            def wrapped(*a, _o=orig, **kw):
                r = _o(*a, **kw)
                if a or kw:
                    self.redraw_soon()
                return r
            setattr(b, name, wrapped)
        self.redraw_soon()
        return b

    def set_path(self, path, fg=None):
        self.path = str(path or "")
        if fg:
            self.path_fg = fg
        self.redraw_soon()

    def set_chips(self, chips):
        chips = list(chips)
        if chips != self.chips:
            self.chips = chips
            self.redraw_soon()

    def path_text(self):
        """畫面上路徑那一格現在寫的字（省略過的）。"""
        return getattr(self, "_shown_path", self.path)

    def box_of(self, w):
        return next((bx for bx, x in self.boxes if x is w), None)

    def flash_region(self, w):
        b = self.box_of(w)
        return None if b is None else (b[0], b[1], b[2] - b[0], b[3] - b[1])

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

    def _hit(self, x, y):
        for (x0, y0, x1, y1), b in self.boxes:
            if x0 <= x < x1 and y0 <= y < y1:
                return b
        return None

    def _click(self, e):
        b = self._hit(e.x, e.y)
        if b is None or b == "path":
            return None
        if isinstance(b, tuple):
            if self.on_chip:
                self.on_chip(b[1])
            return "break"
        if not _btn_disabled(b):
            try:
                b.invoke()
            except tk.TclError:
                pass
            _note(b)
        return "break"

    def _motion(self, e):
        self._set_hover(self._hit(e.x, e.y))

    def _set_hover(self, b):
        if b is self.hover:
            return
        self.hover = b
        if b == "path":
            tip = self.path
        elif isinstance(b, tuple):
            tip = f"只看檔名有「{b[1]}」的檔案（再點一次取消；可以選好幾個）"
        elif b is not None:
            try:
                from .tips import tip_of
                tip = tip_of(b)
            except Exception:                                # noqa: BLE001
                tip = ""
            tip = tip or _btn_text(b)
        else:
            tip = ""
        self._tip_text = tip
        try:
            self.configure(cursor="hand2" if (b is not None and b != "path") else "")
        except tk.TclError:
            pass
        self.redraw_soon()

    def _button(self, b, x1, y, bh, f):
        """畫一個按鈕（右邊對齊 x1）→ 左邊的 x。"""
        bw = K.measure(self, f, _btn_text(b))
        x0 = x1 - bw
        K.button(self, x0, y + 1, x1, y + bh, _btn_text(b), f, b is self.hover, _btn_disabled(b))
        self.boxes.append(((x0, y, x1, y + bh), b))
        return x0

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1:
            return
        self.delete("all")
        self.boxes = []
        f = self._font(9)
        bh = f.metrics("linespace") + T.px(8)
        ft, fi, fc = self._font(11, "bold"), self._font(12, "bold"), self._font(9, "bold")
        h1 = max(ft.metrics("linespace"), bh)
        # 第一行：標題（左）、小標籤＋按鈕（右）
        x = 0
        ic = K.I.split(self.icon)[0] if self.icon else ""
        if ic:
            self.create_image(0, h1 / 2, image=K.I.photo(self, ic, T.px(18), self.color, on=self.bg), anchor="w")
            x = T.px(25)
        elif self.icon:
            self.create_text(0, h1 / 2, text=self.icon, font=fi, fill=self.color, anchor="w")
            x = fi.measure(self.icon) + T.px(6)
        rx = w
        for b, line in reversed(self.items):
            if line == 1 and b.winfo_exists():
                rx = self._button(b, rx, (h1 - bh) / 2, bh, f) - T.px(4)
        if self.chip.text.strip():
            cw = fc.measure(self.chip.text) + T.px(16)
            cx0 = max(rx - cw, x + T.px(40))
            K.chip(self, cx0, (h1 - bh) / 2 + 2, rx, (h1 + bh) / 2 - 2, _fit(fc, self.chip.text, rx - cx0 - T.px(8)), fc, self.chip.fg)
            rx = cx0 - T.px(6)
        self.create_text(x, h1 / 2, text=_fit(ft, self.title, max(rx - x, 0)), font=ft, fill=T.TEXT, anchor="w")
        # 第二行：路徑（左，依寬度從前面省略）、按鈕（右）
        y2 = h1 + T.px(8)
        rx = w
        for b, line in reversed(self.items):
            if line == 2 and b.winfo_exists():
                rx = self._button(b, rx, y2, bh, f) - T.px(4)
        px0, px1 = 0, max(rx, T.px(40))
        K.rr(self, px0, y2 + 1, px1, y2 + bh, T.TEXT_BG, T.BORDER, r=T.px(K.R_FIELD))
        room = px1 - px0 - 2 * T.px(8)
        text = self.path
        if room > 20 and f.measure(text) > room:
            lo, hi = 1, len(text)                       # 二分搜尋：保留最多尾端字元
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if f.measure("…" + text[-mid:]) <= room:
                    lo = mid
                else:
                    hi = mid - 1
            text = "…" + text[-lo:]
        elif room <= 20:
            text = ""
        self._shown_path = text
        self.create_text(px0 + T.px(8), y2 + bh / 2, text=text, font=f, fill=self.path_fg, anchor="w")
        self.boxes.append(((px0, y2, px1, y2 + bh), "path"))
        y3 = y2 + bh
        if self.chips:                                     # 只畫放得下的，不換行
            f3, ch, x, y3 = self._font(9), f.metrics("linespace") + T.px(4), 0, y3 + T.px(5)
            for word, n, on in self.chips:
                t = f"{word} {n}"
                cw = f3.measure(t) + T.px(16)
                if x + cw > w:
                    break
                hot = self.hover == ("chip", word)
                K.rr(self, x, y3, x + cw - 1, y3 + ch - 1, self.color if on else (T.BORDER if hot else T.CHIP), "", r=ch / 2)
                self.create_text(x + cw / 2, y3 + ch / 2, text=t, font=f3, fill="#ffffff" if on else T.MUTED)
                self.boxes.append(((x, y3, x + cw, y3 + ch), ("chip", word)))
                x += cw + T.px(5)
            y3 += ch
        h = int(y3 + T.px(4))
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)


def _note(b):
    """記成用過（功能地圖的使用次數）。"""
    from . import tips
    tips.note_click(b)
