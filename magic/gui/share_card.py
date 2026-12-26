"""圖卡（v0.121.0）：現在這張圖＋最重要的幾個數字＋一句話 → 一張排好的圖，直接貼到 LINE、簡報、組會筆記。

以前要自己截圖、再打一行「Tc = 7.2 K」。這裡用的都是畫面上已經有的東西：標題、重點數字（圖上面那幾個）、一句話的結論、圖。
標題、小字、一句話都可以改；畫面上的圖和分析不會動。只在記憶體裡，按「複製」「存成 PNG」才出去；沒有做成 AI 工具。

兩種形狀：直的（LINE、手機；數字一排、圖在下面）、橫的 16:9（投影片；數字在左邊、圖在右邊）。

    info = dict(title, sub, say, nums=[(名稱, 數值, 補充)], key, icon, foot)
    im = compose(info, 圖的 PIL 影像, "tall")      # 1600 點寬；橫的一定是 1600 × 900
頁面要給 card_info() → (info, draw(寬, 高))；高 = 0 表示照原本的比例。
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import sys
import tkinter as tk
from tkinter import ttk

from . import icons as I
from . import theme as T

W, PAD, FRAME = 1600, 56, 22        # 存出來的寬度、左右留白、圖四周的白邊（px）
HEAD = 188
DARK, PAPER, WHITE, TEXT, MUTED, LINE = "#231d3a", "#f6f5fb", "#ffffff", "#211b35", "#6a6384", "#dcd7ea"   # 固定淺色：貼到哪裡都看得清楚（和軟體的外觀無關）
MAX_FIG = 1500                      # 圖最多多高（很長的圖縮小，卡片才不會變成一條）
SIDE, H_WIDE, GAP, FOOT = 430, 900, 44, 70                  # 橫的：左邊那一欄多寬、整張多高、欄和圖的距離、最下面那一行
SHAPES = (("tall", "直的（LINE、手機）"), ("wide", "橫的 16:9（投影片）"))


def accent(key):
    """這一頁的主色：固定用「薄膜」那一組（深色外觀的主色是給深色底用的）。"""
    from ..core import film
    nm = T.FILM_NM.get(key)
    return T._deep(film.hex_at(nm)) if nm is not None else "#4c4077"


class Ink:
    """字畫在一張透明的畫布上（matplotlib：中文、μ、上下標缺字會自動換字型，三種系統一樣），最後疊到底圖。座標 = 從左上角算的 px。"""

    def __init__(self, w, h):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        self.w, self.h = int(w), int(h)
        self.fig = Figure(figsize=(self.w / 100, self.h / 100), dpi=100)
        self.fig.patch.set_alpha(0)
        self.cv = FigureCanvasAgg(self.fig)
        self.r = self.cv.get_renderer()

    @staticmethod
    def _prop(size, bold):
        from matplotlib.font_manager import FontProperties
        return FontProperties(size=size * 0.72, weight="bold" if bold else "normal")

    def measure(self, size, bold=False):
        p = self._prop(size, bold)
        return lambda s: self.r.get_text_width_height_descent(str(s), p, False)[0] if s else 0

    def put(self, x, y, s, size, color, bold=False, ha="left"):
        """y = 這一行的上緣（用基線排，同一排的字才會對齊）。"""
        if s:
            self.fig.text(x / self.w, 1 - (y + size * 0.92) / self.h, str(s), fontproperties=self._prop(size, bold), color=color,
                          ha=ha, va="baseline", parse_math=False)

    def rows(self, s, size, width, bold=False, lines=0):
        """換行 → [每一行]。lines = 最多幾行（多的省略）。"""
        from ..core.panes import fit_text
        from .cjk_wrap import wrap
        m = self.measure(size, bold)
        out = [r.rstrip() for r in wrap(str(s).strip(), width, m).split("\n")] if str(s or "").strip() else []
        if lines and len(out) > lines:
            out = out[:lines - 1] + [fit_text(m, "".join(out[lines - 1:]), width, always=True)]
        return out

    def para(self, x, y, s, size, color, width, bold=False, lines=0):
        """自己換行的一段 → 下面從哪裡接著畫。"""
        for row in self.rows(s, size, width, bold, lines):
            self.put(x, y, row, size, color, bold)
            y += size * 1.42
        return y

    def layer(self):
        import numpy as np
        from PIL import Image
        self.cv.draw()
        return Image.fromarray(np.asarray(self.cv.buffer_rgba()).copy())


def _numbers(ink, nums, y, width, color):
    """一格一格：名稱、大數字、補充；放不下換行，最多兩排 → (下面的 y, [分隔線 (x, y0, y1)])"""
    name, big, small = 25, 56, 23
    mn, mb, ms = ink.measure(name), ink.measure(big, True), ink.measure(small)
    x, lines, row_y, low, n_row = PAD, [], y, y, 0
    for it in nums:
        lab, val, *rest = [str(v or "") for v in it]
        note = rest[0] if rest else ""
        w = max(mn(lab), mb(val), min(ms(note), 300))
        if x > PAD and x + w > PAD + width:                  # 換一排
            if n_row == 1:
                break
            n_row, x, row_y = 1, PAD, low + 24
        size = big
        while mb(val) * size / big > width and size > 26:     # 很長的一串（少見）：縮小，不切掉
            size -= 2
        if x > PAD:
            lines.append([x - 30, row_y + 6, row_y + 6])
        ink.put(x, row_y, lab, name, MUTED)
        ink.put(x, row_y + 34 + (big - size) * 0.92, val, size, color, True)
        end = ink.para(x, row_y + 34 + big * 1.26, note, small, MUTED, max(w, 260), lines=2) if note else row_y + 34 + big * 1.26
        low = max(low, end)
        for ln in lines:
            if ln[1] == row_y + 6:
                ln[2] = max(ln[2], end - 6)
        x += w + 60
    return low, [tuple(v) for v in lines]


def _stack(ink, nums, x, y, width, bottom, color):
    """橫的卡片：數字一個一個往下排，放不下的不畫 → [橫線的 y]"""
    name, big, small, lines = 24, 50, 21, []
    mb = ink.measure(big, True)
    for it in nums:
        lab, val, *rest = [str(v or "") for v in it]
        note = ink.rows(rest[0] if rest else "", small, width, lines=2)
        h = 32 + big * 1.22 + len(note) * small * 1.42
        if y + h > bottom:
            break
        size = big
        while mb(val) * size / big > width and size > 24:
            size -= 2
        ink.put(x, y, lab, name, MUTED)
        ink.put(x, y + 32 + (big - size) * 0.92, val, size, color, True)
        yy = y + 32 + big * 1.22
        for row in note:
            ink.put(x, yy, row, small, MUTED)
            yy += small * 1.42
        y += h + 34
        lines.append(y - 17)
    return lines[:-1]


def _nums(info):
    return [n for n in info.get("nums") or [] if n and len(n) > 1 and str(n[1] or "").strip()]


def room(info, shape="tall"):
    """圖要畫多大 → (寬, 高)；高 = 0：照原本的比例。"""
    inner = W - 2 * PAD - 2 * FRAME
    if shape != "wide":
        return inner, 0
    return inner - (SIDE + GAP if _nums(info) or info.get("say") else 0), H_WIDE - HEAD - 34 - 2 * FRAME - FOOT - 24


def _film(w, h):
    """標題下面那一條干涉色（和軟體標題列的一樣：hBN 0～300 nm 的顏色）。"""
    from PIL import Image

    from ..core import film
    from .colors import to_rgb
    im = Image.new("RGB", (120, 1))
    for i in range(120):
        im.putpixel((i, 0), to_rgb(film.hex_at(300 * i / 119)))
    return im.resize((w, h), Image.BICUBIC)


def compose(info, pic, shape="tall"):
    """→ PIL（RGB）。info 見檔案最上面；沒有的欄位就不畫，不留空白。"""
    from PIL import Image, ImageDraw

    from ..core.panes import fit_text
    from . import dialog_head as DH
    from . import skin as K
    key, w, inner, wide = info.get("key"), W, W - 2 * PAD, shape == "wide"
    main, nums, say = accent(key), _nums(info), str(info.get("say") or "").strip()
    pic = pic.convert("RGB")
    rw, rh = room(info, shape)
    k = min(rw / pic.width, (rh or MAX_FIG) / pic.height)
    if abs(k - 1) > 0.002:
        pic = pic.resize((max(1, int(pic.width * k)), max(1, int(pic.height * k))), Image.LANCZOS)
    ink = Ink(w, H_WIDE if wide else HEAD + 760 + pic.height)     # 直的：先給夠高的，最後照內容裁
    # ---- 標題
    icon = I.image(info.get("icon") or "", 56, "#ffffff")
    tx = PAD + (96 + 30 if icon is not None else 0)
    title, tw = str(info.get("title") or ""), w - PAD - tx
    size = next((s for s in (50, 44, 38, 34) if ink.measure(s, True)(title) <= tw), 34)
    title = fit_text(ink.measure(size, True), title, tw)
    sub = fit_text(ink.measure(28), str(info.get("sub") or ""), tw)
    ty = (HEAD - 6 - (size * 1.3 + (28 * 1.4 if sub else 0))) / 2
    ink.put(tx, ty, title, size, "#ffffff", True)
    ink.put(tx, ty + size * 1.36, sub, 28, "#cfc7ea")
    # ---- 一句話、數字
    y, marks = HEAD + 34, []
    if wide:
        side = SIDE + GAP if nums or say else 0
        px, pw, ph, fy = PAD + side, inner - side, rh + 2 * FRAME, int(y)
        yy = ink.para(PAD, y, say, 28, TEXT, SIDE, lines=7) + (26 if nums else 0) if say else y
        marks = [(PAD, v, PAD + SIDE, v) for v in _stack(ink, nums, PAD, yy, SIDE, fy + ph, main)]
    else:
        if say:
            y = ink.para(PAD, y, say, 34, TEXT, inner, lines=3) + 14
        if nums:
            y, marks = _numbers(ink, nums, y + 4, inner, main)
            marks, y = [(x, a, x, b) for x, a, b in marks], y + 26
        px, pw, ph, fy = PAD, inner, pic.height + 2 * FRAME, int(y)
    y = fy + ph + 24
    # ---- 最下面
    foot = fit_text(ink.measure(22), str(info.get("foot") or ""), inner - 220)
    ink.put(PAD, y, foot, 22, MUTED)
    ink.put(w - PAD, y, "Magic Tool", 22, MUTED, ha="right")
    H = H_WIDE if wide else int(y + 22 * 1.4 + 26)
    base = Image.new("RGB", (w, H), PAPER)
    base.paste(DH._band(w, HEAD - 6, DARK, DARK, int(w * 0.52), 0), (0, 0))
    base.paste(_film(w, 6), (0, HEAD - 6))
    if icon is not None:
        tile = K.pil_rr(96, 96, 24, main)
        base.paste(tile, (PAD, (HEAD - 6 - 96) // 2), tile)
        base.paste(icon, (PAD + 20, (HEAD - 6 - 56) // 2), icon)
    panel = K.pil_rr(pw, ph, 20, WHITE, LINE, 2)
    base.paste(panel, (px, fy), panel)
    base.paste(pic, (px + (pw - pic.width) // 2, fy + (ph - pic.height) // 2))
    d = ImageDraw.Draw(base)
    for q in marks:
        d.line(q, fill=LINE, width=2)
    lay = ink.layer().crop((0, 0, w, H))
    base.paste(lay, (0, 0), lay)
    return base


def file_name(info):
    """存檔的預設檔名：第一個檔名（沒有就用標題），去掉檔名不能用的字。"""
    s = os.path.splitext(str(info.get("sub") or "").split("、")[0].strip())[0] or str(info.get("title") or "")
    return (re.sub(r'[\\/:*?"<>|\s]+', "_", s).strip("._") or "result")[:60] + "_圖卡.png"


# ================================================================================================ 視窗
class ShareCardDialog(tk.Toplevel):
    """左邊改字、選要放什麼；右邊就是存出來的樣子。"""

    def __init__(self, page):
        from .dialog_head import add_head
        from .form import Form, button_row
        from .widgets import ScrollFrame, fit_window
        super().__init__(page.app.root)
        self.page, self.app = page, page.app
        self.key = key = page.KEY if hasattr(page, "KEY") else page.key
        self._tip_scope = "ShareCardDialog"
        self.title("圖卡")
        self.configure(bg=T.CARD, padx=T.px(12), pady=T.px(10))
        self.transient(self.app.root)
        self._job = self._ph = self._draw = self.image = None
        self._pics = {}                                      # (寬, 高) → 圖（改字的時候不用重畫）
        mem = self.app.state.get("share_card") or {}
        add_head(self, "圖卡", key, sub="圖＋重點數字，直接貼到 LINE、簡報", icon="image")
        win = sys.platform == "win32"                        # 只有 Windows 可以直接放進剪貼簿
        save, copy = ("⇩ 存成 PNG…", self.save), ("⧉ 複製", self.copy)
        row, self.main_btn, _t = button_row(self, self.destroy, copy if win else save, [save if win else copy], prefix=f"{key}.")
        row.pack(side="bottom", fill="x", pady=(T.px(8), 0))
        body = tk.Frame(self, bg=T.CARD)
        body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg=T.CARD, width=T.px(280))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        sf = ScrollFrame(left, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        f = Form(sf.body, key)
        self.v = {k: tk.StringVar() for k in ("title", "sub")}
        f.group("◰ 形狀")
        self.shape = tk.StringVar(value=mem.get("shape") if mem.get("shape") in dict(SHAPES) else "tall")
        for k, t in SHAPES:
            f.add(ttk.Radiobutton(sf.body, text=t, value=k, variable=self.shape, style=f"{key}.TRadiobutton")).grid_configure(column=0, columnspan=3)
        f.group("✎ 字")
        f.entry("標題", self.v["title"], width=12)
        f.entry("小字", self.v["sub"], width=12)
        self.say = tk.Text(sf.body, height=4, width=12, wrap="char", font=T.font(10), undo=True)
        f.add(self.say, "一句話", stretch=True)
        f.group("▣ 放什麼")
        first = {"say": self.app.ui_simple(), "nums": True, "foot": True}      # 白話的結論：平常畫面上有的人才預設放
        self.on = {k: tk.BooleanVar(value=bool(mem.get(k, d))) for k, d in first.items()}
        for k, t in (("nums", "重點數字"), ("say", "一句話"), ("foot", "日期")):
            f.check(t, self.on[k], style=f"{key}.TCheckbutton")
        f.hint("圖要改（標題、字級、圖例）：先在主畫面改好，再按「更新」。").grid_configure(column=0, columnspan=3, pady=(T.px(12), 0))
        self.again = f.add(ttk.Button(sf.body, text="↻ 更新", style=f"{key}.Small.TButton", command=self.reload))
        self.again.grid_configure(column=0, columnspan=3)
        self.cv = tk.Canvas(body, bg=T.BG, highlightthickness=1, highlightbackground=T.LINE, bd=0, width=T.px(520), height=T.px(360))
        self.cv.pack(side="left", fill="both", expand=True, padx=(T.px(12), 0))
        self.cv.bind("<Configure>", lambda e: self._show())
        for v in (*self.v.values(), *self.on.values(), self.shape):
            v.trace_add("write", lambda *a: self.soon())
        self.say.bind("<<Modified>>", self._typed)
        self.bind("<Escape>", lambda e: self.destroy())
        fit_window(self, T.px(980), T.px(640), minw=T.px(640), minh=T.px(420))
        self.reload()

    # ---------------------------------------------------------------- 內容
    def reload(self):
        """照主畫面現在的圖和數字重新拿（改過的字會換回來）。"""
        got = self.page.card_info()
        if got is None:
            self.app.status("還沒有圖：先畫一張，再做圖卡", "warn")
            return False
        self.info, self._draw = got
        self._pics = {}
        self.v["title"].set(self.info.get("title") or "")
        self.v["sub"].set(self.info.get("sub") or "")
        self.say.delete("1.0", "end")
        self.say.insert("1.0", self.info.get("say") or "")
        self.make()
        return True

    def _typed(self, e=None):
        if self.say.edit_modified():
            self.say.edit_modified(False)
            self.soon()

    def soon(self):
        """打字的時候：停一下再重畫。"""
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(220, self.make)

    def now(self):
        """現在卡片上的內容。"""
        foot = _dt.date.today().isoformat() if self.on["foot"].get() else ""
        return dict(self.info, title=self.v["title"].get().strip(), sub=self.v["sub"].get().strip(), foot=foot,
                    say=self.say.get("1.0", "end").strip() if self.on["say"].get() else "", nums=self.info.get("nums") if self.on["nums"].get() else [])

    def make(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        if self._draw is None:
            return
        info, shape = self.now(), self.shape.get()
        size = room(info, shape)
        if size not in self._pics:
            self._pics[size] = self._draw(*size)
        self.image = compose(info, self._pics[size], shape)
        self.app.state["share_card"] = {"shape": shape, **{k: bool(v.get()) for k, v in self.on.items()}}
        self._show()

    def _show(self):
        from PIL import Image, ImageTk
        cw, ch = self.cv.winfo_width(), self.cv.winfo_height()
        if self.image is None or cw < 40 or ch < 40:
            return
        g = T.px(12)
        k = min((cw - 2 * g) / self.image.width, (ch - 2 * g) / self.image.height, 1.0)
        if k <= 0:
            return
        im = self.image.resize((max(1, int(self.image.width * k)), max(1, int(self.image.height * k))), Image.LANCZOS, reducing_gap=2.0)
        self._ph = ImageTk.PhotoImage(im, master=self.cv)
        self.cv.delete("all")
        self.cv.create_image(cw // 2, ch // 2, image=self._ph)

    # ---------------------------------------------------------------- 出去
    def copy(self):
        """→ 成功沒。"""
        from . import clip
        self.make()
        return clip.copy_from(self.app, lambda: self.image, "請用「存成 PNG」")

    def save(self, path=None):
        """→ 存到哪裡（取消 = None）。"""
        from ..core import settings as S
        from .export_dest import ask_file
        self.make()
        if self.image is None:
            return None
        if path is None:
            folder = os.path.join(S.output_root(self.app.settings), str(self.key))
            path = ask_file(self.app, "share_card", self, os.path.join(folder, file_name(self.now())), "圖卡存到哪裡", filetypes=[("PNG 圖", "*.png")])
        if not path:
            return None
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.image.save(path)
        self.app.status(f"已存圖卡：{path}", "ok")
        return path


def open_card(page):
    """「▣ 圖卡…」：已經開著就拿到最前面、換成現在的圖。→ 視窗（還沒有圖 = None）"""
    old = getattr(page, "_card_dlg", None)
    try:
        if old is not None and old.winfo_exists():
            old.lift()
            old.reload()
            return old
    except tk.TclError:
        pass
    if page.card_info() is None:
        page.app.status("還沒有圖：先畫一張，再做圖卡", "warn")
        return None
    page._card_dlg = ShareCardDialog(page)
    return page._card_dlg


__all__ = ["ShareCardDialog", "compose", "open_card"]
