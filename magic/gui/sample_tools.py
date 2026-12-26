"""樣品頁的其他工具：QR 標籤（貼在晶片盒上，手機一掃就看到樣品）、狀態看板、相關量測檔（自動找）。"""
from __future__ import annotations

import os
import time
import tkinter as tk
from tkinter import ttk

from ..fab.labels import label_sheet
from ..fab import query as Q
from ..fab import records as R
from ..fab import steps as K
from . import theme as T
from .widgets import fit_label, fit_window

KEY = "Samples"


# ============================================================================================ QR 標籤
def make_labels(page, which="selected", path=None, on_done=None):
    """which：'selected'（選的那顆）或 'list'（清單上目前列出來的全部）。在背景做；
    做好後 on_done(路徑或 None) 在主執行緒呼叫。"""
    if which == "selected":
        if not page.sample:
            page.app.status("先選一顆樣品", "warn")
            return None
        ss = [page.sample]
    else:
        ss = page._filtered()
        if not ss:
            page.app.status("清單上沒有樣品", "warn")
            return None
    pairs = [(s, page.record(s) or {}) for s in ss]
    from ..core.settings import output_root
    folder = os.path.join(str(output_root(page.app.settings)), "樣品標籤")
    os.makedirs(folder, exist_ok=True)
    if path is None:                                     # v0.49：選存到哪裡
        from . import export_dest as XD
        path = XD.ask_file(page.app, "sample_labels", page.app.root,
                           os.path.join(folder, f"樣品標籤_{time.strftime('%Y%m%d_%H%M%S')}.pdf"), "樣品標籤 PDF 存到哪裡")
        if not path:
            return None
    app = page.app

    def work():
        try:
            label_sheet(pairs, path)
        except Exception as e:
            msg = f"做標籤失敗：{e}"

            def fail():
                app.status(msg, "error")
                if on_done:
                    on_done(None)
            app.post(("call", fail))
            return

        def ok():
            app.status(f"已做好 {len(pairs)} 張 QR 標籤（A4，24 格）：{path}", "ok", open_path=folder)
            if on_done:
                on_done(path)
        app.post(("call", ok))
    app.submit(work)
    app.status(f"做 {len(pairs)} 張 QR 標籤…", "info")
    return path


# ============================================================================================ 看板
class BoardColumn(tk.Canvas):
    """看板的一欄（v0.114.0：整欄畫在一張畫布上，以前每張卡片 3 個元件）：標題、一張張卡片。
    卡片 = 這顆樣品的剖面圖 + 編號 + 做了哪些步驟（一格一步，顏色 = 類別）。"""
    ART, PAD, GAP = 52, 8, 8

    def __init__(self, parent, name, color, samples, on_pick):
        super().__init__(parent, bg=T.BG, highlightthickness=0, bd=0, width=T.px(150), height=T.px(200))
        self.name, self.color, self.samples, self.on_pick = name, color, samples, on_pick
        self.boxes = {}                                      # key → (y0, y1)
        self.art = {}                                        # key → PIL 圖（背景做好的）
        self._photos, self._size, self._hot = {}, None, None
        self.bind("<Configure>", self._layout, add="+")
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", lambda e: self._light(None))
        for ev, d in (("<MouseWheel>", None), ("<Button-4>", -1), ("<Button-5>", 1)):
            self.bind(ev, lambda e, d=d: self._wheel(d if d is not None else (-1 if e.delta > 0 else 1)))

    def _wheel(self, d):
        if self._total > self.winfo_height():
            self.yview_scroll(d * 3, "units")
        return "break"

    def with_bar(self, bar):
        """接上捲軸（放得下時不顯示）；捲動時標題留在最上面。"""
        from .widgets import auto_scroll
        put = auto_scroll(bar, lambda: bar.grid(row=0, column=1, sticky="ns"))

        def moved(a, b):
            put(a, b)
            self._hold_head()
        self.configure(yscrollcommand=moved)
        bar.configure(command=self.yview)

    def _layout(self, e=None):
        from tkinter import font as tkfont

        from ..core.panes import char_measure, fit_text
        from . import skin as SK
        w, h = self.winfo_width(), self.winfo_height()
        if (w, h) == self._size or w < 20 or h < 20:
            return
        self._size = (w, h)
        self.delete("all")
        self.boxes = {}
        px, pad = T.px, T.px(self.PAD)
        f1 = self._f1 = tkfont.Font(root=self, font=T.font(10, "bold"))
        f2 = self._f2 = tkfont.Font(root=self, font=T.font(8))
        m1, m2 = char_measure(f1.measure), char_measure(f2.measure)
        lh1, lh2 = f1.metrics("linespace"), f2.metrics("linespace")
        self._head_h = lh1 + px(18)
        y = self._head_h
        art = px(self.ART)
        card_h = art + px(6) + lh1 + px(1) + lh2 + px(8) + px(6) + px(8)
        fill = T.CARD
        for s in self.samples:
            rec = s.get("rec") or s.get("rec_preview") or {}
            key = s["key"]
            tag = "c:" + str(len(self.boxes))
            SK.rr(self, 0, y, w, y + card_h, fill, outline=T.BORDER, r=px(9), tags=(tag, "card"), on=T.BG)
            ink = T.mix_color(T.CARD, "#ffffff", 0.07) if T.DARK else T.INK_ART
            SK.rr(self, px(4), y + px(4), w - px(4), y + px(4) + art, ink, r=px(6), tags=(tag,), on=fill)
            self.boxes[key] = (y, y + card_h)
            ty = y + px(4) + art + px(6)
            self.create_text(pad, ty, text=fit_text(m1, s["label"], w - 2 * pad), font=f1, fill=T.TEXT, anchor="nw", tags=(tag,))
            sub = " · ".join(x for x in (rec.get("type") or "", (rec.get("start") or "").replace("-", "/")) if x)
            n = len(rec.get("steps") or [])
            ty += lh1 + px(1)
            self.create_text(pad, ty, text=fit_text(m2, sub or (f"做了 {n} 步" if n else "還沒有紀錄"), w - 2 * pad), font=f2, fill=T.MUTED, anchor="nw",
                             tags=(tag,))
            self._ribbon(rec, pad, ty + lh2 + px(6), w - 2 * pad, tag)
            y += card_h + px(self.GAP)
        if not self.samples:
            self.create_text(w / 2, y + px(26), text="沒有", font=f2, fill=T.FAINT)
        self._total = y
        self._head_y = 0.0
        self.yview_moveto(0)
        self.configure(scrollregion=(0, 0, w, max(y, h)), yscrollincrement=px(12))
        self._head(f1, m1, fit_text, w)
        self._place_art()

    _total = 0
    _head_y = 0.0                                            # 標題現在放在多高（捲動時跟著走）

    def _head(self, f1, m1, fit_text, w):
        """這一欄的標題（捲動時留在上面）。"""
        from . import skin as SK
        px = T.px
        hh = self._head_h
        self.create_rectangle(0, 0, w, hh, fill=T.BG, outline="", tags="head")
        n = str(len(self.samples))
        nw = max(px(20), m1(n) + px(12))
        SK.rr(self, 0, px(2), w, hh - px(8), T.mix_color(self.color, T.BG, 0.86), r=px(8), tags="head", on=T.BG)
        cy = (px(2) + hh - px(8)) / 2
        SK.rr(self, px(10), cy - px(4), px(18), cy + px(4), self.color, r=px(4), tags="head", on=T.mix_color(self.color, T.BG, 0.86))
        self.create_text(px(25), cy, text=fit_text(m1, self.name, w - px(25) - nw - px(6)), font=f1, anchor="w", tags="head",
                         fill=T.mix_color(self.color, "#ffffff" if T.DARK else "#000000", 0.35))
        self.create_text(w - px(10), cy, text=n, font=f1, anchor="e", tags="head", fill=T.mix_color(self.color, "#ffffff" if T.DARK else "#000000", 0.35))

    def _hold_head(self):
        y = self.canvasy(0)
        if y != self._head_y and self.find_withtag("head"):
            self.move("head", 0, y - self._head_y)
            self._head_y = y
            self.tag_raise("head")

    def _ribbon(self, rec, x, y, w, tag):
        steps = rec.get("steps") or []
        if not steps:
            return
        gap = 1 if len(steps) * T.px(7) > w else T.px(2)
        cw = min(T.px(12), (w + gap) / len(steps) - gap)
        for i, st in enumerate(steps):
            a = x + i * (cw + gap)
            self.create_rectangle(a, y, a + max(1, cw), y + T.px(5), fill=K.color(st.get("kind")), outline="", tags=(tag,))

    def set_art(self, key, im):
        """背景做好的剖面圖（PIL）。"""
        self.art[key] = im
        self._place_art()

    def _place_art(self):
        from PIL import ImageTk
        w = self.winfo_width()
        for i, (key, (y0, _y1)) in enumerate(self.boxes.items()):
            im = self.art.get(key)
            if im is None:
                continue
            aw, ah = w - T.px(12), T.px(self.ART) - T.px(4)
            got = self._photos.get(key)
            if got is None or got[0] != (aw, ah):
                q = im if im.size == (aw, ah) else im.resize((max(4, aw), max(4, ah)))
                got = self._photos[key] = ((aw, ah), ImageTk.PhotoImage(q, master=self))
            self.delete(f"art{i}")
            self.create_image(T.px(6), y0 + T.px(6), image=got[1], anchor="nw", tags=(f"art{i}", f"c:{i}"))
        self.tag_raise("head")

    def _at(self, e):
        y = self.canvasy(e.y)
        if e.y <= self._head_h:
            return None
        return next((k for k, (a, b) in self.boxes.items() if a <= y <= b), None)

    def _move(self, e):
        self._light(self._at(e))

    def _light(self, key):
        if key == self._hot:
            return
        self._hot = key
        self.delete("hot")
        self.configure(cursor="hand2" if key else "")
        if key:
            from . import skin as SK
            a, b = self.boxes[key]
            SK.rr(self, 0, a, self.winfo_width(), b, "", outline=T.accent(KEY)["main"], r=T.px(9), width=max(2, T.px(2)), tags="hot", on=False)
            self.tag_raise("head")

    def _click(self, e):
        key = self._at(e)
        if key:
            self.on_pick(next(s for s in self.samples if s["key"] == key))


class KanbanDialog(tk.Toplevel):
    """依狀態分欄（製作中 / 擱置 / 量測中 / 已量測 / 放棄）；點一張卡片 = 在樣品頁選那顆。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.page = page
        self.title("樣品看板")
        self.configure(bg=T.BG, padx=10, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(1000), T.px(600), T.px_min(560), T.px_min(340))
        bf = tk.Frame(self, bg=T.BG)
        bf.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bf, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy).pack(side="right")
        fit_label(tk.Label(bf, text="點一張卡片：在樣品頁選那顆。小方塊 = 做過的每一步。搜尋框的條件（例如 hbn<20、有:afm）也會套用到看板。",
                           bg=T.BG, fg=T.MUTED, font=T.font(9), anchor="w", justify="left")).pack(side="left", fill="x",
                                                                                           expand=True)
        from .dialog_head import DialogHead
        DialogHead(self, "☰ 樣品看板", KEY, sub="照狀態分欄").pack(fill="x", pady=(0, T.px(8)))
        self.cols = tk.Frame(self, bg=T.BG)
        self.cols.pack(fill="both", expand=True)
        self.cards = {}
        self.fill()

    def fill(self):
        for w in self.cols.winfo_children():
            w.destroy()
        self.cards = {}                                      # key → 那一欄
        by = {k: [] for k in K.STATES}
        for s in self.page._filtered():
            by.setdefault(R.state_of(s), []).append(s)
        for i, (st, (zh, en, col)) in enumerate(K.STATES.items()):
            self.cols.columnconfigure(i, weight=1, uniform="k")
            self.cols.rowconfigure(0, weight=1)
            box = tk.Frame(self.cols, bg=T.BG)
            box.grid(row=0, column=i, sticky="nsew", padx=T.px(4))
            box.rowconfigure(0, weight=1)
            box.columnconfigure(0, weight=1)
            c = BoardColumn(box, zh, col, by.get(st, []), self.pick)
            c.grid(row=0, column=0, sticky="nsew")
            c.with_bar(ttk.Scrollbar(box, orient="vertical", style="Page.Vertical.TScrollbar"))
            for s in by.get(st, []):
                self.cards[s["key"]] = c
        todo = [s["key"] for ss in by.values() for s in ss]
        size = (T.px(180), T.px(BoardColumn.ART - 4))
        ink = T.mix_color(T.CARD, "#ffffff", 0.07) if T.DARK else T.INK_ART
        cols = dict(self.cards)

        def work():
            from . import stepart as SA
            for key in todo:                                 # 剖面圖在背景一張一張畫，畫好就放上去
                if getattr(self.page.app, "dead", False) or not cols:
                    return
                try:
                    im = SA.section_image(SA.build(self.page._thumb_rec(key)), size[0], size[1], ink)
                except Exception:                            # noqa: BLE001
                    continue
                self.page.app.post(("call", lambda k=key, im=im: self._got_art(cols, k, im)))
        self.bind("<Destroy>", lambda e: cols.clear() if e.widget is self else None, add="+")
        self.page.app.submit(work)

    def _got_art(self, cols, key, im):
        c = cols.get(key)
        try:
            if c is not None and c.winfo_exists():
                c.set_art(key, im)
        except tk.TclError:
            pass

    def pick(self, s):
        p = self.page
        p.refresh_list(select=s["key"])
        if p.tree.exists(s["key"]):
            p.tree.selection_set(s["key"])
            p._on_pick_sample()


# ============================================================================================ 相關量測檔
def measurement_folders(app):
    """各機台頁目前 / 記住的資料夾（PPMS、SQUID、Raman、AFM）。"""
    out = []
    for key in ("PPMS", "SQUID", "Raman", "AFM"):
        pg = app.pages.get(key)
        f = getattr(getattr(pg, "data", None), "folder", None) or getattr(pg, "folder", None)
        f = f or ((app.state.get("pages") or {}).get(key) or {}).get("folder")
        if f and f not in out:
            out.append(f)
    for f in (app.settings.get("folders") or {}).values():
        if f and f not in out:
            out.append(f)
    return out


def find_related(page, s, done):
    """背景找：各機台資料夾裡檔名有這個樣品編號的檔案。done([(資料夾, 路徑)]) 在主執行緒呼叫。"""
    folders = measurement_folders(page.app)
    gen = object()
    page._rel_gen = gen

    def work():
        res = Q.related_files(s["label"], folders)
        page.app.post(("call", lambda: done(res) if getattr(page, "_rel_gen", None) is gen else None))
    page.app.submit(work)
    return folders
