"""參數面板：依分析的 P 清單自動產生輸入欄位（數字、勾選、下拉、欄位選擇、範圍）。

‧ 常用的放上面；P(adv=True) 的收在「進階設定」（平常收起來，改過幾項會寫在標題上）。
‧ 每次改參數都記下來：Ctrl+Z 復原、Ctrl+Y 重做（連續打字算一次）。
"""
from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from ..core.panes import fit_text
from . import skin as K
from . import theme as T


from .tips import Tooltip  # noqa: E402,F401（舊的地方 from .params_panel import Tooltip 還能用）

MIN_SPLIT = 5          # 參數少於這個數就不分「進階」（全部直接列出來）
COALESCE_S = 1.0       # 同一格在這麼短的時間內連續改（打字）→ 復原時一次退回


def _wheel_not_value(e):
    """下拉選單上轉滾輪：不要改到選項，改成捲外面的面板（滑鼠底下的那一塊）。"""
    from .widgets import wheel_dispatch
    wheel_dispatch(e)
    return "break"


class ParamPanel(tk.Canvas):
    """v0.64：整張參數表畫在一個 Canvas 上（原本每個參數「名稱標籤＋輸入框 / 下拉 / 勾選」= 2 個元件，一個分析 10–30 個；
    切到 PPMS / SQUID / Raman / Etching 都要重畫）。看起來一樣是一列一列的「名稱｜值」：
    ‧ 點「值」那一格才把真的輸入框 / 下拉放上去（create_window），打完 Enter、離開欄位、選好就收起來；Tab 跳下一格。
    ‧ 開 / 關的參數點一下就切換。
    ‧ 真的元件都還在（self.widgets / self.vars / self.labels 照舊），只是平常不排出來：Ctrl+Z、範本、AI 連線、測試照用。
    """

    def __init__(self, parent, analysis, prefix, on_change, saved=None, adv_open=False, on_adv=None):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, bd=0, height=10, width=T.px(240))
        self.analysis = analysis
        self.on_change = on_change
        self.on_adv = on_adv
        self.prefix = prefix
        self.vars, self.widgets, self.defs, self.labels = {}, {}, {}, {}
        self.bad = set()                                   # 格式錯的（畫紅框）
        self.order = []                                    # 畫的順序：參數 key 或 "_adv"（進階設定那一列）
        self.boxes = []                                    # [((x0, y0, x1, y1), 種類 "row" / "adv", key)]
        self.editing = None                                # (key, canvas window id)
        self.hover = None
        self._pending = False
        self._width = 0
        self._fonts = {}
        self._loading = True
        self.holder = tk.Frame(self, bg=T.CARD)            # 不排出來：名稱標籤、進階設定按鈕放這裡（找得到、測試用）
        saved = saved or {}
        qs = list(analysis.params)
        adv = [q for q in qs if getattr(q, "adv", False)]
        split = len(qs) >= MIN_SPLIT and len(adv) >= 2 and len(adv) < len(qs)
        self.adv_keys = [q.key for q in adv] if split else []
        common = [q for q in qs if q.key not in self.adv_keys]
        for q in common:
            self._row(q, prefix, saved)
            self.order.append(q.key)
        self.adv_btn = None
        if self.adv_keys:
            self.adv_btn = ttk.Button(self.holder, text="", style=f"{prefix}Small.TButton", command=self.toggle_adv)
            self.adv_btn._tip_text = "比較少改的參數（單位、平滑、擬合範圍…）；改過的項目數會寫在這裡"
            self.adv_btn._flash_proxy = self
            self.order.append("_adv")
            for q in adv:
                self._row(q, prefix, saved)
                self.order.append(q.key)
        self._loading = False
        self._undo, self._redo = [], []
        self._snap = self._snapshot()
        self._last_key, self._last_t = None, 0.0
        self.adv_open = bool(adv_open)
        self._tip_text = ""
        self.bind("<Configure>", self._on_conf)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self._show_adv()

    def _row(self, q, prefix, saved):
        self.defs[q.key] = q
        raw = saved.get(q.key, q.to_text(q.default))
        if q.kind == "bool":
            # 開 / 關：畫成「☑ 名稱」，點一下切換；真的勾選框放在 holder（不排出來）
            var = tk.BooleanVar(value=bool(raw) if not isinstance(raw, str) else raw.lower() in ("1", "true"))
            w = ttk.Checkbutton(self.holder, text=q.label + (" ⓘ" if q.tip else ""), variable=var,
                                style=f"{prefix}TCheckbutton")
            if q.tip:
                Tooltip(w, q.tip)
            w._flash_proxy = self
            var.trace_add("write", lambda *a, k=q.key: self._changed(k))
            self.vars[q.key] = var
            self.widgets[q.key] = w
            self.labels[q.key] = w
            return
        lab = tk.Label(self.holder, text=q.label + (" ⓘ" if q.tip else ""), bg=T.CARD, fg=T.TEXT, font=T.font(9),
                       anchor="w")
        lab._flash_proxy = self
        if q.kind == "choice":
            var = tk.StringVar(value=raw if raw in q.choices else q.to_text(q.default))
            w = ttk.Combobox(self, textvariable=var, values=q.choices, state="readonly", width=22)
            w.bind("<MouseWheel>", _wheel_not_value)           # 捲動參數面板時不要誤改選項（改成捲面板）
            w.bind("<<ComboboxSelected>>", lambda e: self.after_idle(self.end_edit), add="+")
        elif q.kind == "column":
            var = tk.StringVar(value=raw)
            w = ttk.Combobox(self, textvariable=var, values=[], width=22)
            w.bind("<MouseWheel>", _wheel_not_value)
            w.bind("<<ComboboxSelected>>", lambda e: self.after_idle(self.end_edit), add="+")
        else:
            var = tk.StringVar(value=str(raw))
            w = ttk.Entry(self, textvariable=var, width=24)
        if q.tip:
            Tooltip(w, q.tip)
        w._flash_proxy = self
        w.bind("<Return>", lambda e: self.end_edit(), add="+")
        w.bind("<Escape>", lambda e: self.end_edit(), add="+")
        w.bind("<FocusOut>", lambda e, k=q.key: self._focus_out(k), add="+")
        w.bind("<Tab>", lambda e, k=q.key: self._tab(k, 1), add="+")
        w.bind("<Shift-Tab>", lambda e, k=q.key: self._tab(k, -1), add="+")
        var.trace_add("write", lambda *a, k=q.key: self._changed(k))
        var.trace_add("write", lambda *a: self.redraw_soon())
        self.vars[q.key] = var
        self.widgets[q.key] = w
        self.labels[q.key] = lab

    # ---------------------------------------------------------------- 畫
    def _accent(self):
        return T.accent(self.prefix.rstrip(".") or "_")["main"]

    def _font(self, size=9, bold=False):
        k = T.font(size, "bold") if bold else T.font(size)     # 字級設定改了 → 不同的 key，重新量
        if k not in self._fonts:
            from tkinter import font as tkfont
            self._fonts[k] = tkfont.Font(root=self, font=k)
        return self._fonts[k]

    def set_simple(self, on):
        """v0.105.0 簡單模式：選欄位的參數（溫度欄位、電阻欄位…）也收進「進階設定」：預設就會自己找對。"""
        if self.adv_btn is None or bool(on) == getattr(self, "_simple", False):
            return
        self._simple = bool(on)
        self.end_edit()
        base = [k for k in self.order if k != "_adv"]
        self._base_adv = getattr(self, "_base_adv", list(self.adv_keys))
        self._base_order = getattr(self, "_base_order", base)
        cols = [q.key for q in self.analysis.params if q.kind == "column" and q.key not in self._base_adv] if on else []
        self.adv_keys = cols + self._base_adv
        self.order = [k for k in self._base_order if k not in self.adv_keys] + ["_adv"] + self.adv_keys
        self._show_adv()

    def visible_keys(self):
        """現在畫出來的參數（進階設定收起來時不含進階的）。"""
        return [k for k in self.order if k != "_adv" and (k not in self.adv_keys or self.adv_open)]

    def shown(self, key):
        """這個參數現在有沒有畫出來（測試、說明用；元件本身平常不排出來）。"""
        return key in self.visible_keys()

    def _on_conf(self, e):
        if e.width != self._width:
            self._width = e.width
            self.redraw()

    def redraw_soon(self):
        if not self._pending:
            self._pending = True
            try:
                self.after_idle(self._run_redraw)
            except tk.TclError:
                self._pending = False

    def _run_redraw(self):
        self._pending = False
        self.redraw()

    def _text_of(self, key):
        try:
            v = self.vars[key].get()
        except tk.TclError:
            return ""
        return "" if v is None else str(v)

    def redraw(self):
        try:
            w = self.winfo_width()
        except tk.TclError:
            return
        if w <= 1:                  # 還沒排版：排好收到 <Configure> 再畫（box_of 之前會是 None）
            return
        self.delete("d")                                   # 打字中的輸入框（window）不刪
        self.boxes = []
        f, fb = self._font(9), self._font(9, True)
        lh = f.metrics("linespace")
        rh = lh + T.px(10)
        labw = 0
        changed = self.changed_texts()                     # v0.64：和預設不同的 → 名稱粗體＋「↺」（點了只還原那一格）
        rw = fb.measure("↺") + T.px(8)
        for k in self.visible_keys():
            if self.defs[k].kind != "bool":
                labw = max(labw, fb.measure(self.defs[k].label + (" ⓘ" if self.defs[k].tip else "")))
        labw = min(labw + T.px(10) + rw, max(T.px(60), int(w * 0.5)))
        y = T.px(2)
        hov = self.hover
        for k in self.order:
            if k == "_adv":
                txt = str(self.adv_btn.cget("text"))
                y += T.px(4)
                bx = (0, y, w, y + rh)
                if hov == ("adv", "_adv"):
                    K.rr(self, *bx, T.HOVER, tags=("d",))
                K.label(self, T.px(4), y, w - T.px(4), y + rh, txt, fb, T.TEXT, tags=("d",), anchor="w", on=T.HOVER if hov == ("adv", "_adv") else None)
                self.boxes.append((bx, "adv", "_adv"))
                y += rh
                continue
            if k in self.adv_keys and not self.adv_open:
                continue
            q = self.defs[k]
            if q.kind == "bool":
                on = bool(self.vars[k].get())
                bx = (0, y, w, y + rh)
                if hov == ("row", k):
                    K.rr(self, *bx, T.HOVER, tags=("d",))
                K.check(self, T.px(4), y + rh / 2, on, self._accent(), tags=("d",), bg=T.HOVER if hov == ("row", k) else None)
                self.create_text(T.px(25), y + rh / 2, text=q.label + (" ⓘ" if q.tip else ""),
                                 font=fb if k in changed else f, fill=T.TEXT, anchor="w", tags=("d",))
                if k in changed:
                    self._draw_reset(k, w - T.px(2), y, rh, rw, fb)
                self.boxes.append((bx, "row", k))
                y += rh
                continue
            self.create_text(T.px(2), y + rh / 2, text=q.label + (" ⓘ" if q.tip else ""),
                             font=fb if k in changed else f, fill=T.TEXT, anchor="w", tags=("d",))
            if k in changed:
                self._draw_reset(k, labw - T.px(2), y, rh, rw, fb)
            vx0, vx1 = labw, w - T.px(2)
            bx = (vx0, y + T.px(2), vx1, y + rh - T.px(2))
            bad = k in self.bad
            fill = T.BAD_BG if bad else T.FIELD
            K.rr(self, *bx, fill, T.ERROR if bad else (T.CHECK_LINE if hov == ("row", k) else T.LINE), r=T.px(K.R_FIELD), tags=("d",))
            txt = self._text_of(k)
            room = vx1 - vx0 - T.px(12) - (T.px(14) if q.kind in ("choice", "column") else 0)
            txt = fit_text(f.measure, txt, room)
            self.create_text(vx0 + T.px(7), y + rh / 2, text=txt, font=f, fill=T.TEXT, anchor="w", tags=("d",))
            if q.kind in ("choice", "column"):
                self.create_image(vx1 - T.px(6), y + rh / 2, image=K.I.photo(self, "cdown", T.px(11), T.MUTED, on=fill), anchor="e", tags=("d",))
            self.boxes.append((bx, "row", k))
            y += rh
        if self.editing is not None:                       # 正在打字：輸入框搬到同一格
            b = self.box_of(self.editing[0])
            if b is None:
                self.end_edit()
            else:
                try:
                    self.coords(self.editing[1], b[0], b[1])
                    self.itemconfigure(self.editing[1], width=b[2] - b[0], height=b[3] - b[1])
                except tk.TclError:
                    pass
        h = int(y + T.px(2))
        try:
            if int(float(self.cget("height"))) != h:
                self.configure(height=h)
        except tk.TclError:
            pass

    def _draw_reset(self, key, x1, y, rh, rw, font):
        """那一格的「↺」（右邊對齊 x1）：點了只把這一格還原成預設。"""
        bx = (x1 - rw, y + T.px(2), x1, y + rh - T.px(2))
        if self.hover == ("reset", key):
            K.rr(self, *bx, T.HOVER, tags=("d",))
        try:
            col = T.accent(self.prefix.rstrip("."))["text"]
        except Exception:                                  # noqa: BLE001 - 沒有那一頁的顏色就用灰色
            col = T.MUTED
        self.create_image((bx[0] + bx[2]) / 2, y + rh / 2, image=K.I.photo(self, "restore", T.px(12), col, on=T.HOVER if self.hover == ("reset", key) else T.CARD), tags=("d",))
        self.boxes.insert(0, (bx, "reset", key))          # 放最前面：bool 那一列整列也是一格，先找到 ↺

    def is_changed(self, key):
        return key in self.changed_texts()

    def reset_one(self, key):
        """只把這一格還原成預設（Ctrl+Z 可以退回）。"""
        q = self.defs.get(key)
        if q is None:
            return
        if self.editing is not None and self.editing[0] == key:
            self.end_edit()
        v = q.to_text(q.default)
        if q.kind == "bool":
            v = (v.lower() in ("1", "true")) if isinstance(v, str) else bool(v)
        self.vars[key].set(v)
        self.redraw_soon()

    def box_of(self, key):
        return next((b for b, kind, k in self.boxes if k == key and kind != "reset"), None)

    def reset_box(self, key):
        return next((b for b, kind, k in self.boxes if k == key and kind == "reset"), None)

    def hit(self, x, y):
        for (x0, y0, x1, y1), kind, k in self.boxes:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return kind, k
        return None

    def flash_region(self, w):
        """導覽 / 功能搜尋要指某個參數（或進階設定）：只閃那一格（tips.flash）。"""
        for k, ww in list(self.widgets.items()) + list(self.labels.items()):
            if ww is w:
                self.reveal(k)
                b = self.box_of(k)
                return None if b is None else (b[0], b[1], b[2] - b[0], b[3] - b[1])
        if w is self.adv_btn:
            b = self.box_of("_adv")
            return None if b is None else (b[0], b[1], b[2] - b[0], b[3] - b[1])
        return None

    # ---------------------------------------------------------------- 滑鼠
    def _click(self, e):
        h = self.hit(e.x, e.y)
        if h is None:
            self.end_edit()                                # 點表格的空白處：打完的那一格收起來
            return None
        kind, k = h
        if kind == "reset":
            self.reset_one(k)
        elif kind == "adv":
            self.toggle_adv()
        elif self.defs[k].kind == "bool":
            self.vars[k].set(not bool(self.vars[k].get()))
            self.redraw_soon()
        else:
            self.edit(k)
        return "break"

    def _motion(self, e):
        h = self.hit(e.x, e.y)
        self._set_hover(h)

    def _set_hover(self, h):
        if h == self.hover:
            return
        self.hover = h
        tip = ""
        if h is not None and h[0] == "reset":
            q = self.defs[h[1]]
            tip = f"↺ 「{q.label}」還原成預設：{q.to_text(q.default)}"
        elif h is not None and h[0] == "row":
            q = self.defs[h[1]]
            tip = q.tip or q.label
        elif h is not None:
            tip = self.adv_btn._tip_text if self.adv_btn is not None else ""
        self._tip_text = tip
        try:
            self.configure(cursor="hand2" if h is not None else "")
        except tk.TclError:
            pass
        self.redraw_soon()

    # ---------------------------------------------------------------- 打字
    def edit(self, key):
        """把真的輸入框 / 下拉放到那一格（游標放最後；下拉直接打開選單）。→ 那個元件"""
        if self.editing is not None and self.editing[0] != key:
            self.end_edit()
        if key in self.adv_keys and not self.adv_open:
            self.toggle_adv(True)
            self.redraw()
        b = self.box_of(key)
        if b is None:
            self.redraw()
            b = self.box_of(key)
        if b is None:
            return None
        w = self.widgets[key]
        if self.editing is None:
            wid = self.create_window(b[0], b[1], window=w, anchor="nw", width=b[2] - b[0], height=b[3] - b[1])
            self.editing = (key, wid)
        try:
            w.focus_set()
            if self.defs[key].kind in ("choice", "column"):
                w.after(30, lambda: self._open_list(key))
            else:
                w.icursor("end")
        except tk.TclError:
            pass
        return w

    def _open_list(self, key):
        """打開下拉清單。這 30 ms 之間那一格已經收起來了就不開：以前清單會自己留在畫面上，下一次點別的地方只會把它關掉（要點兩次）。"""
        w = self.widgets[key]
        try:
            if self.editing is not None and self.editing[0] == key and w.winfo_ismapped():
                w.event_generate("<Down>")
        except tk.TclError:
            pass

    def _focus_out(self, key):
        """離開欄位：焦點跑到下拉選單自己的清單（還在選）就不收；其他情況收起來。"""
        def later():
            try:
                f = self.focus_get()
            except (tk.TclError, KeyError):
                f = None
            if f is None:                   # 焦點離開整個軟體（切到別的程式）：輸入框留著，回來可以接著打
                return
            if str(f).startswith(str(self.widgets[key])):
                return
            if self.editing is not None and self.editing[0] == key:
                self.end_edit()
        self.after(60, later)

    def _tab(self, key, step):
        keys = [k for k in self.visible_keys() if self.defs[k].kind != "bool"]
        if key not in keys:
            return None
        i = keys.index(key) + step
        self.end_edit()
        if 0 <= i < len(keys):
            self.edit(keys[i])
        return "break"

    def end_edit(self):
        if self.editing is None:
            return
        k, wid = self.editing
        self.editing = None
        try:
            if self.defs[k].kind in ("choice", "column"):    # 清單還開著：一起收起來
                w = str(self.widgets[k])
                if int(self.tk.call("winfo", "exists", w + ".popdown")) and int(self.tk.call("winfo", "ismapped", w + ".popdown")):
                    self.tk.call("ttk::combobox::Unpost", w)
            self.delete(wid)
        except tk.TclError:
            pass
        self.redraw_soon()

    # ---------------------------------------------------------------- 進階設定
    def _n_changed_adv(self):
        ch = self.changed_texts()
        return sum(1 for k in self.adv_keys if k in ch)

    def _show_adv(self):
        if self.adv_keys:
            n, ch = len(self.adv_keys), self._n_changed_adv()
            extra = f"，{ch} 項改過" if ch else ""
            self.adv_btn.configure(text=("▾ 進階設定" if self.adv_open else "▸ 進階設定") + f"（{n} 項{extra}）")
            if not self.adv_open and self.editing is not None and self.editing[0] in self.adv_keys:
                self.end_edit()
        self.redraw_soon()

    def toggle_adv(self, show=None):
        self.adv_open = (not self.adv_open) if show is None else bool(show)
        self._show_adv()
        if self.on_adv:
            self.on_adv(self.adv_open)

    def reveal(self, key):
        """要看的參數在收起來的進階設定裡 → 展開。"""
        if key in self.adv_keys and not self.adv_open:
            self.toggle_adv(True)

    # ---------------------------------------------------------------- 復原
    def _snapshot(self):
        return {k: self.vars[k].get() for k in self.defs}

    def _push(self, key=None):
        now = time.monotonic()
        can = getattr(self, "can_coalesce", None)      # 中間做過別的事（例如改了圖）就不能併成同一次
        if key is not None and key == self._last_key and now - self._last_t < COALESCE_S and self._undo \
                and (can is None or can()):
            self._last_t = now                     # 連續打字：算同一次
            return
        self._undo.append(self._snap)
        del self._undo[:-100]
        self._redo.clear()
        self._last_key, self._last_t = key, now
        cb = getattr(self, "on_push", None)          # 頁面記下「改參數」的順序（和改圖的復原排在一起）
        if cb is not None:
            cb()

    def _apply(self, snap):
        self._loading = True
        try:
            for k, v in snap.items():
                if k in self.vars:
                    self.vars[k].set(v)
                    self._validate(k)
        finally:
            self._loading = False
        self._snap = dict(snap)
        self._last_key = None
        self._show_adv()
        self.on_change(None, all(self._validate(k) for k in self.defs))

    def _diff(self, a, b):
        return [self.defs[k].label for k in self.defs if str(a.get(k)) != str(b.get(k))]

    def undo(self):
        """退回上一次的參數。回傳改回來的欄位名稱（沒有可以復原的 → None）。"""
        if not self._undo:
            return None
        cur = self._snapshot()
        snap = self._undo.pop()
        self._redo.append(cur)
        self._apply(snap)
        return self._diff(cur, snap)

    def redo(self):
        if not self._redo:
            return None
        cur = self._snapshot()
        snap = self._redo.pop()
        self._undo.append(cur)
        self._apply(snap)
        return self._diff(cur, snap)

    def set_texts(self, texts):
        """一次放進好幾個參數（套用範本）；可以復原。"""
        snap = self._snapshot()
        new = dict(snap)
        for k, v in (texts or {}).items():
            if k in self.defs:
                new[k] = bool(v) if self.defs[k].kind == "bool" and not isinstance(v, str) else v
        if new == snap:
            return False
        self._push()
        self._apply(new)
        return True

    # ---------------------------------------------------------------- 原本的
    def _changed(self, key):
        if self._loading:
            return
        self._push(key)
        self._snap = self._snapshot()
        ok = self._validate(key)
        if not ok and key in self.adv_keys:
            self.reveal(key)                       # 格式錯的在收起來的地方：展開讓人看到紅框
        if key in self.adv_keys:
            self._show_adv()
        if self.defs[key].kind == "bool":
            self.redraw_soon()
        self.on_change(key, ok)

    def _validate(self, key):
        q = self.defs[key]
        w = self.widgets[key]
        if q.kind in ("bool", "choice", "column", "text"):
            return True
        try:
            q.parse(self.vars[key].get())
            w.configure(style="TEntry")
            if key in self.bad:
                self.bad.discard(key)
                self.redraw_soon()
            return True
        except ValueError:
            w.configure(style="Bad.TEntry")
            if key not in self.bad:
                self.bad.add(key)
                self.redraw_soon()
            return False

    def set_columns(self, columns):
        """把所選檔案的欄位名稱放進「欄位」下拉選單。"""
        for key, q in self.defs.items():
            if q.kind == "column":
                self.widgets[key].configure(values=list(columns))

    def values(self):
        """回傳轉好的參數；有錯時丟出 ValueError（訊息會說哪一格）。"""
        out = {}
        for key, q in self.defs.items():
            try:
                out[key] = q.parse(self.vars[key].get())
            except ValueError:
                self.reveal(key)
                raise
        return out

    def texts(self):
        out = {}
        for key, q in self.defs.items():
            v = self.vars[key].get()
            if q.kind == "bool":
                v = bool(v)
            out[key] = v
        return out

    def changed_texts(self):
        """和預設不同的欄位（存進 gui_state，下次開啟還原）。"""
        out = {}
        for key, q in self.defs.items():
            v = self.vars[key].get()
            d = q.to_text(q.default)
            if (bool(v) != bool(d)) if q.kind == "bool" else (str(v) != str(d)):
                out[key] = bool(v) if q.kind == "bool" else v
        return out

    def reset(self):
        snap = self._snapshot()
        new = {}
        for key, q in self.defs.items():
            v = q.to_text(q.default)
            new[key] = bool(v) if q.kind == "bool" else v
        if new != snap:
            self._push()
        self._loading = True
        for key, q in self.defs.items():
            self.vars[key].set(new[key])
            if q.kind not in ("bool", "choice", "column", "text"):
                self.widgets[key].configure(style="TEntry")
        self.bad.clear()
        self._loading = False
        self._snap = self._snapshot()
        self._show_adv()
        self.on_change(None, True)
