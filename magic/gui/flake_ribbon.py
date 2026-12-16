"""Flake 畫布上面的工具列：分頁式（像 Office / KLayout 的 Ribbon）。v0.41

    ◧ ↖ ✥ ↶ ↷ ｜ 檢視  畫圖  編輯  量測  匯出                         ⌘
    ───────────────────────────────────────────────────────────
    （選的那一頁的按鈕：一次只顯示一組，畫布比較大、找功能也比較快）

每一頁是一個 WrapRow（窄的時候自動換行 / 只顯示圖示）。
常用的按鈕可以自己放到最前面：在分頁裡的按鈕上按右鍵「☆ 放到最前面」（最多 8 個，會記住）；前面那一份按右鍵拿掉、
拖曳左右移動排順序。按鈕在別的分頁時，導覽、說明卡片要指它會自動切過去
（tips.reveal 看到 _ribbon_show 就切）。開始畫矩形、量距離…（快捷鍵也是）會自動切到那一頁。記住上次在哪一頁。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import theme as T
from .widgets import WrapRow

TABS = (("view", "檢視", "看全部、看樣品、上一個 / 下一個視角、書籤；「◉ 顯示 ▾」照片 / 範本 / flake / 電極 / 填色 / 髒東西 顯示或隱藏"),
        ("draw", "畫圖", "矩形、多邊形、路徑、文字、打座標加形狀、區塊；新增到哪一層、格點、路徑寬"),
        ("edit", "編輯", "拖邊 / 點、移到座標、旋轉、複製成陣列、整層 Boolean、復原步驟"),
        ("measure", "量測", "量距離（直線 / 角度 / 折線 / 量間距）、清掉尺規"),
        ("export", "匯出", "設計規則檢查、到第 5 步匯出 DXF / GDS、用 KLayout 看"))
# 開始哪一種模式 → 切到哪一頁
MODE_TAB = {"rect": "draw", "poly": "draw", "path": "draw", "textpos": "draw", "measure": "measure",
            "partial": "edit"}


class Ribbon(tk.Frame):
    def __init__(self, parent, accent, on_change=None, initial="view"):
        super().__init__(parent, bg=T.SUBTLE)
        self.accent = accent
        self.on_change = on_change
        self.top = WrapRow(self, bg=T.SUBTLE, padx=3)          # 常用（一直都在）＋ 分頁名稱
        self.top.pack(fill="x")
        from .canvas_rows import TabStrip                     # v0.63：分頁名稱用一個 Canvas 畫（原本 15 個元件，切到 Flake 比較快）
        self.strip = TabStrip(self.top, TABS, accent, self.select)
        self.tabs = {key: title for key, title, _tip in TABS}
        self.pages = {}
        self.body = tk.Frame(self, bg=T.SUBTLE)
        self.body.pack(fill="x", pady=(3, 0))
        # v0.44：工具列高度固定 = 最高那一頁的高度（目前寬度下）。以前每一頁高度不一樣，切分頁時畫布跟著變大小、
        # 整個重畫（Windows 最慢 260 ms）。用 grid：頁面和一條看不到的「撐高度」放在同一列。
        self.body.grid_columnconfigure(0, weight=1)
        self._prop = tk.Frame(self.body, bg=T.SUBTLE, width=1, height=1)
        self._prop.grid(row=0, column=1, sticky="ns")
        self._prop_h = 1
        self._body_w = 0
        self.body.bind("<Configure>", self._on_body_conf, add="+")
        for key, title, tip in TABS:
            pg = WrapRow(self.body, bg=T.SUBTLE, padx=3)
            pg._ribbon_show = (lambda k=key: self.select(k))      # tips.reveal：要指的按鈕在這一頁 → 切過來
            self.pages[key] = pg
        self.active = None
        self._initial = initial if initial in self.pages else "view"

    def finish(self):
        """常用按鈕都 add 到 self.top 之後再呼叫：把分頁名稱接在後面、顯示上次的那一頁。"""
        self.top.add(self.strip)
        self.select(self._initial, notify=False)
        # v0.60：分頁名稱那一塊（strip）裡面還有一層 pack：剛建好時 Tk 還沒算出它要多高，常用按鈕那一排可能用到舊的高度
        # （125% 時「檢視」「畫圖」…被切掉一半，要等下一次寬度改變才會好）。排好之後再對一次高度
        for ms in (300, 1500):
            self.after(ms, self.check_height)

    def check_height(self):
        """分頁名稱有被切掉（拿到的高度比要的小）→ 常用按鈕那一排重新排。→ 有沒有重排。"""
        try:
            if not self.top.winfo_ismapped():
                return False
            short = self.strip.winfo_height() + 1 < self.strip.winfo_reqheight()
        except tk.TclError:
            return False
        if short:
            self.top._plan = None
            self.top._relayout()
        return short

    def page(self, key):
        return self.pages[key]

    def select(self, key, notify=True):
        if key not in self.pages:
            return False
        if key == self.active:
            return True
        old = self.active
        self.active = key
        self.strip.set_active(key)
        if old is not None:
            self.pages[old].grid_remove()
        self.pages[key].grid(row=0, column=0, sticky="new")
        if notify and self.on_change:
            self.on_change(key)
        return True

    def _on_body_conf(self, e):
        if abs(e.width - self._body_w) > 1:
            self._body_w = e.width
            self.after_idle(self.fit_height)

    def fit_height(self):
        """每一頁在目前寬度要多高（沒顯示的頁面也先排好），撐高度那條 = 最高的那一頁。→ 高度。"""
        w = self._body_w - T.px(2)
        if w <= 1:
            return self._prop_h
        hs = []
        for key, pg in self.pages.items():
            try:
                if key != self.active and abs(pg._width - w) > 1:     # 沒顯示的：用一樣的寬度先分好行
                    pg._width = w
                    pg._slack = 0
                    pg._relayout()
                hs.append(max(int((getattr(pg, "_req", None) or (0, 0))[1]), pg.winfo_reqheight()))
            except tk.TclError:
                pass
        h = max(hs or [1])
        if h != self._prop_h:
            self._prop_h = h
            self._prop.configure(height=h)
        return h

    def show_for_mode(self, mode):
        k = MODE_TAB.get(mode)
        if k:
            self.select(k)


MAX_PINS = 8


class Pins:
    """自己決定放在最前面的按鈕：分頁裡的按鈕右鍵「☆ 放到最前面」→ 前面多一個一樣的按鈕（同一個功能）。"""

    def __init__(self, ribbon, st, key="ribbon_pins", save=None):
        self.rb, self.st, self.key, self.save = ribbon, st, key, save
        self.clones = {}
        for page in ribbon.pages.values():
            for w, *_ in page._items:
                if w.winfo_class() == "TButton":
                    w._ribbon_label = self._full(page, w)
                    self._bind(w, lambda e, w=w: self.menu(e, w))
        for lab in list(self.st.get(self.key) or []):
            self.pin(lab, save=False)

    @staticmethod
    def _full(row, w):
        comp = getattr(row, "_compact", {})
        return comp[w][0] if w in comp else str(w.cget("text"))

    def _bind(self, w, fn):
        w.bind("<Button-3>", fn, add="+")
        try:
            if w.tk.call("tk", "windowingsystem") == "aqua":
                w.bind("<Button-2>", fn, add="+")
                w.bind("<Control-Button-1>", fn, add="+")
        except tk.TclError:
            pass

    def labels(self):
        return list(self.clones)

    def find(self, label):
        for page in self.rb.pages.values():
            for w, *_ in page._items:
                if getattr(w, "_ribbon_label", None) == label:
                    return page, w
            for h in page.winfo_children():                  # v0.55：收在「⋯ 更多 ▾」裡的也可以放到最前面
                if getattr(h, "_more_holder", False):
                    for w in h.winfo_children():
                        if getattr(w, "_ribbon_label", None) == label:
                            return page, w
        return None, None

    def pin(self, label, save=True):
        if label in self.clones or len(self.clones) >= MAX_PINS:
            return None
        page, src = self.find(label)
        if src is None:
            return None
        top = self.rb.top
        b = ttk.Button(top, text=label, style=str(src.cget("style")), command=str(src.cget("command")))
        if str(src.cget("width")) not in ("", "0"):
            try:
                b.configure(width=src.cget("width"))
            except tk.TclError:
                pass
        b._ribbon_pin = label
        self._bind(b, lambda e, lab=label: self.menu(e, None, lab))
        b.bind("<ButtonPress-1>", lambda e, lab=label: self._press(e, lab), add="+")      # 拖曳排順序
        b.bind("<B1-Motion>", lambda e, lab=label: self._motion(e, lab), add="+")
        b.bind("<ButtonRelease-1>", lambda e, lab=label: self._release(e, lab), add="+")
        idx = next((i for i, it in enumerate(top._items) if it[0] is self.rb.strip), len(top._items))
        top._items.insert(idx, (b, "left", False, top.padx))
        comp = getattr(page, "_compact", {})
        if src in comp:
            top._compact = getattr(top, "_compact", {})
            top._compact[b] = (label, comp[src][1])
            b._tip_label = label
        top._watch(b)
        top._plan = None
        top._relayout()
        self.clones[label] = b
        if save:
            self._store()
        return b

    # ---- 拖曳排順序（前面那一排的常用按鈕）
    def _press(self, e, lab):
        self._drag = {"lab": lab, "x0": e.x_root, "on": False}

    def _motion(self, e, lab):
        d = getattr(self, "_drag", None)
        if not d or d["lab"] != lab:
            return None
        if not d["on"] and abs(e.x_root - d["x0"]) > 8:
            d["on"] = True
            try:
                self.clones[lab].configure(cursor="sb_h_double_arrow")
            except tk.TclError:
                pass
        return "break" if d["on"] else None

    def _release(self, e, lab):
        d, self._drag = getattr(self, "_drag", None), None
        if not d or not d["on"]:
            return None
        try:
            self.clones[lab].configure(cursor="")
            w = self.rb.winfo_containing(e.x_root, e.y_root)
        except (tk.TclError, KeyError):
            return "break"
        while w is not None and not hasattr(w, "_ribbon_pin"):
            w = getattr(w, "master", None)
        if w is not None and w._ribbon_pin != lab:
            after = e.x_root > w.winfo_rootx() + w.winfo_width() / 2
            self.move(lab, w._ribbon_pin, after=after)
        return "break"

    def move(self, label, target, after=False):
        """把常用的 label 移到 target 的前面（after = 後面）。→ 新的順序。"""
        if label not in self.clones or target not in self.clones or label == target:
            return self.labels()
        top = self.rb.top
        b, t = self.clones[label], self.clones[target]
        it = next(x for x in top._items if x[0] is b)
        top._items.remove(it)
        k = next(i for i, x in enumerate(top._items) if x[0] is t) + (1 if after else 0)
        top._items.insert(k, it)
        order = [x[0]._ribbon_pin for x in top._items if hasattr(x[0], "_ribbon_pin")]
        self.clones = {lab: self.clones[lab] for lab in order}
        top._plan = None
        top._relayout()
        self._store()
        return self.labels()

    def unpin(self, label, save=True):
        b = self.clones.pop(label, None)
        if b is None:
            return False
        top = self.rb.top
        top._items = [it for it in top._items if it[0] is not b]
        getattr(top, "_compact", {}).pop(b, None)
        b.destroy()
        top._plan = None
        top._relayout()
        if save:
            self._store()
        return True

    def _store(self):
        self.st[self.key] = list(self.clones)
        if self.save:
            try:
                self.save()
            except Exception:                           # noqa: BLE001
                pass

    def all_labels(self):
        """分頁裡（含收在「⋯ 更多 ▾」裡）每個可以放到最前面的按鈕文字。"""
        out = []
        for page in self.rb.pages.values():
            ws = [w for w, *_ in page._items]
            for h in page.winfo_children():
                if getattr(h, "_more_holder", False):
                    ws.extend(h.winfo_children())
            for w in ws:
                lab = getattr(w, "_ribbon_label", None)
                if lab and lab not in out:
                    out.append(lab)
        return out

    def most_used(self, counts=None, scope="Flake"):
        """還沒放到最前面、用過的按鈕，照用過幾次排（多的在前）。counts = featuremap.counts(app)。"""
        from . import guide
        if counts is None:
            from . import featuremap, tips
            mgr = tips.manager()
            counts = featuremap.counts(mgr.app) if mgr is not None and mgr.app is not None else {}
        scored = []
        for i, lab in enumerate(self.all_labels()):
            if lab in self.clones:
                continue
            try:
                n = int(counts.get(guide.used_key(scope, lab), 0))
            except (TypeError, ValueError):
                n = 0
            if n > 0:
                scored.append((-n, i, lab))
        return [lab for _n, _i, lab in sorted(scored)]

    def pin_most_used(self, counts=None):
        """v0.66「★ 照我常用的補滿」：最前面還有空位就放用過最多的。→ 放了幾個"""
        k = 0
        for lab in self.most_used(counts):
            if len(self.clones) >= MAX_PINS:
                break
            if self.pin(lab, save=False):
                k += 1
        if k:
            self._store()
        return k

    def menu(self, e, src=None, label=None):
        m = tk.Menu(self.rb, tearoff=0)
        if src is not None:
            lab = getattr(src, "_ribbon_label", None)
            if lab in self.clones:
                m.add_command(label="從最前面拿掉", command=lambda: self.unpin(lab))
            elif len(self.clones) >= MAX_PINS:
                m.add_command(label=f"最前面已經放了 {MAX_PINS} 個（先拿掉一個）", state="disabled")
            else:
                m.add_command(label="☆ 放到最前面（常用）", command=lambda: self.pin(lab))
        else:
            m.add_command(label="從最前面拿掉", command=lambda: self.unpin(label))
        free = MAX_PINS - len(self.clones)
        m.add_separator()
        m.add_command(label="★ 照我常用的補滿（用過最多的放最前面）", command=self.pin_most_used,
                      state="normal" if free > 0 and self.most_used() else "disabled")
        self._menu = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return "break"
