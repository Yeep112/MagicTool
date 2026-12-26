"""v0.50 Flake 畫布的工具模式（照 KLayout 分類）和圖層編輯。

  ‧ 工具列（畫布上面一直都在，像 KLayout：圖示在上、字在下）：選取｜移動｜局部｜量距離｜平移 ┃ 矩形｜多邊形｜路徑｜文字 ┃
    合併｜相減｜換圖層；放不下時只留圖示；v0.51：「⚙ 自訂」自己決定放哪些、什麼順序（記在設定裡）
  ‧ ✣ 移動：在哪裡按住拖都是移動選著的東西（不用剛好按在形狀上）；還沒選 = 按到的那個
  ‧ 圖層：右鍵「✎ 改名稱」「# 改編號」直接在列表上打（Enter 確定、Esc 取消）、「⇢ 把選的移到這一層」「選這一層的全部」
  ‧ 換圖層（Ctrl+L 或右鍵）：換完如果碰到另一次曝光的形狀 → 馬上跳出提醒：復原 / 故意連在一起（之後不再算錯）/ 先這樣
"""
from __future__ import annotations

import re
import tkinter as tk

import numpy as np
from tkinter import ttk

from ..layout import fabrules as FR
from ..layout import project as P
from . import skin
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"

# 工具列：(模式 / 動作, 短名稱（圖示下面）, 完整名稱（說明、選單、快捷鍵用）, 圖示)；"|" = 分隔線
COMBINE = "◧ 組合方式"                                     # v0.53：照 KLayout 的 Add / Merge / Erase / Mask / Diff
COMBINE_ICON = {"add": "box", "merge": "merge", "erase": "subtract", "mask": "intersect", "diff": "diff"}
# 前 12 個 = 預設；後面的是「⚙ 自訂工具列」可以加的（v0.51）
CATALOG = (("select", "選取", "↖ 選取", "select"), ("move", "移動", "✣ 移動", "move"),
           ("partial", "局部", "⬚ 局部", "partial"), ("measure", "量距離", "⟷ 量距離", "measure"),
           ("pan", "平移", "✥ 平移", "pan"),
           ("rect", "矩形", "▭ 矩形", "box"), ("poly", "多邊形", "⬠ 多邊形", "polygon"),
           ("path", "路徑", "〰 路徑", "path"), ("textpos", "文字", "A 文字…", "text"),
           ("_combine", "加上", COMBINE, "box"),
           ("_union", "合併", "⊕ 合併", "merge"), ("_subtract", "相減", "⊖ 相減", "subtract"),
           ("_layer", "換圖層", "⇢ 換圖層…", "layer"),
           ("_intersect", "交集", "⊗ 交集", "intersect"), ("curve", "曲線", "∿ 曲線", "curve"),
           ("_moveto", "移到座標", "⌖ 移到座標", "moveto"), ("_moveby", "移動距離", "↦ 移動距離…", "move"),
           ("_rotate", "旋轉", "⟲ 旋轉…", "rotate"),
           ("_array", "陣列", "⊞ 複製成陣列…", "array"), ("_offset", "偏移", "⫽ 偏移…", "offset"),
           ("_fit", "全部", "⤢ 全部", "fit"), ("section", "剖面", "⊟ 剖面", "section"),
           ("_undo", "復原", "↶ 復原", "undo"), ("_redo", "重做", "↷ 重做", "redo"),
           ("_save", "存檔", "⇩ 存檔", "save"), ("_check", "檢查", "⌕ 檢查製程規則", "check"))
BY_KEY = {t[0]: t for t in CATALOG}
RULER_DROP = "▾ 尺的種類"                                  # v0.53 量距離旁邊的小箭頭
DEFAULT = ["select", "move", "partial", "measure", "pan", "|", "rect", "poly", "path", "textpos", "|",
           "_combine", "_layer"]                                 # v0.53：合併 / 相減整合成「組合方式」（像 KLayout）
TOOLS = tuple(None if k == "|" else BY_KEY[k] for k in DEFAULT)       # 預設那一排（舊的程式、測試用）
MODES = tuple(t for t in CATALOG if not t[0].startswith("_"))
PRESS = {"_intersect": "⊗ 交集", "curve": "∿ 曲線", "_moveto": "⌖ 移到座標", "_rotate": "⟲ 旋轉…",
         "_array": "⊞ 複製成陣列…", "_offset": "⫽ 偏移…", "_fit": "⤢ 全部", "section": "⊟ 剖面",
         "_save": "⇩ 存檔", "_check": "⌕ 檢查製程規則"}


def tool_keys(pg):
    """現在工具列上要放的（照順序；"|" = 分隔線）：記在設定裡；壞掉的、重複的拿掉。"""
    raw = pg.st.get("toolbar_tools")
    if not isinstance(raw, list) or not raw:
        return list(DEFAULT)
    return clean_keys(raw)


def clean_keys(raw):
    out, seen = [], set()
    for k in raw:
        k = str(k)
        if k == "|":
            if out and out[-1] != "|":
                out.append("|")
            continue
        if k in BY_KEY and k not in seen:
            seen.add(k)
            out.append(k)
    while out and out[-1] == "|":
        out.pop()
    return out or list(DEFAULT)


def _command(pg, key, btn_ref):
    from . import flake_extra as FX
    from . import flake_menu as FMn
    if key == "textpos":
        return lambda: FX.open_text_dialog(pg)
    if key == "_combine":
        def cm():
            tb = getattr(pg, "toolbar", None)
            return tb.combine_menu() if tb is not None else None
        return cm
    if key == "_union":
        return lambda: FX.boolean_op(pg, "union")
    if key == "_subtract":
        return lambda: FX.boolean_op(pg, "subtract")
    if key == "_undo":
        return pg.undo
    if key == "_redo":
        return pg.redo
    if key == "_layer":
        def f():
            tb = btn_ref.get("tb")
            if tb is not None:                                    # v0.64：工具列畫在 Canvas 上，從那一格下面跳出來
                return change_layer_menu(pg, *tb.popup_xy("_layer"))
            b = btn_ref.get("b")
            return change_layer_menu(pg, b.winfo_rootx(), b.winfo_rooty() + b.winfo_height()) if b else None
        return f
    direct = _direct(pg, key)                                  # 有對應的函式就直接叫（不要從按鈕裡再按另一個按鈕）
    if direct is not None:
        return direct
    if key in PRESS:                                          # 其他：按頁面上那個按鈕（在別的步驟會先切過去）
        def press_():
            try:
                return FMn.press(pg, PRESS[key])
            except tk.TclError as e:
                pg.app.status(f"「{PRESS[key]}」現在不能用：{e}", "warn")
                return False
        return press_
    return lambda: pg.start_mode(key)


def _direct(pg, key):
    from . import flake_draw as FD
    from . import flake_extra as FX
    from . import flake_fab as FF
    table = {"_intersect": lambda: FX.boolean_op(pg, "intersect"), "curve": lambda: pg.start_mode("path", "curve"),
             "poly": lambda: pg.start_mode("poly", "free"),          # v0.57：工具列的多邊形 = 電極（不是 flake）
             "_moveto": lambda: pg.gs.start_move_to(), "_rotate": lambda: pg.gs.start_rotate(),
             "_moveby": lambda: pg.gs.start_move_by(),
             "_array": lambda: pg.gs.start_array(), "_offset": lambda: FD.open_offset(pg), "_fit": pg.zoom_all,
             "section": lambda: pg.start_mode("section"), "_save": pg.save_design, "_check": lambda: FF.show_check(pg)}
    return table.get(key)


class ToolBar(tk.Frame):
    """畫布上面的工具列（像 KLayout）：圖示在上、字在下；選著的模式有色框。
    放不下時只留圖示（滑鼠停上去看名稱和說明）；再放不下就換行。右鍵 / 最右邊的「⚙ 自訂」= 自己決定放哪些、什麼順序。

    v0.64：整排畫在一個 Canvas 上（原本每個工具一個 ttk.Button + 分隔線 + ▾ + ⚙ ≈ 17 個元件，切到 Flake 每個都要重畫；
    在使用者的電腦上切到 Flake 165 ms，超過 150 ms 的門檻）。按鈕本身還在（self.btns，放在不排出來的 holder 裡）：
    選單列、快捷鍵、功能搜尋、導覽、自我測試照樣找得到、按得到（invoke），要指它時閃這一排（_flash_proxy）。"""

    def __init__(self, pg, parent):
        super().__init__(parent, bg=T.SUBTLE)
        self.pg = pg
        self.row = None                                       # 不排出來的按鈕放這裡（名字沿用以前的 WrapRow）
        self.icons = {}
        self.btns = {}
        self.gear = None
        self.ruler_btn = None
        self._full = None
        self._icon_only = False
        self._short = None                                    # 視窗很矮：整列收起來（模式按鈕放回上面那排的小按鈕）
        self._boxes = []                                      # [(種類, key, 按鈕, x0, y0, x1, y1)]
        self._hover = None
        self._down = None
        self._last_w = 0
        self._fonts = {}
        self.cv = tk.Canvas(self, bg=T.SUBTLE, highlightthickness=0, bd=0, height=T.px(44), width=1, cursor="hand2")
        self.cv.pack(fill="x", padx=1, pady=1)
        self.cv._tip_text = "工具列：按右鍵（或最右邊的 ⚙ 自訂）決定放哪些、什麼順序"
        self.cv.flash_region = self._flash_region                # 導覽 / 功能搜尋要指某個工具：只閃那一格（tips.flash）
        self.cv.bind("<Configure>", self._on_conf, add="+")
        self.cv.bind("<Motion>", self._motion, add="+")
        self.cv.bind("<Leave>", lambda e: self._set_hover(None), add="+")
        self.cv.bind("<ButtonPress-1>", self._press, add="+")
        self.cv.bind("<ButtonRelease-1>", self._release, add="+")
        self.cv.bind("<Button-3>", self._menu, add="+")
        try:
            if self.pg.app.root.tk.call("tk", "windowingsystem") == "aqua":
                self.cv.bind("<Button-2>", self._menu, add="+")
        except (tk.TclError, AttributeError):
            pass
        self.build()
        self.bind("<Configure>", self._fit, add="+")
        try:
            top = self.winfo_toplevel()
            top.bind("<Configure>", lambda e: self._fit() if e.widget is top else None, add="+")
        except tk.TclError:
            pass

    def build(self):
        """照設定（tool_keys）重排一次。"""
        self._boxes, self._hover, self._down = [], None, None
        self.gear = None
        if self.row is not None:
            self.row.destroy()
        self.row = tk.Frame(self, bg=T.SUBTLE)                # 不 pack：裡面的按鈕不顯示，只是找得到、按得到
        self.btns = {}
        self.ruler_btn = None
        self._full = None
        self._icon_only = False
        self.keys = tool_keys(self.pg)
        size = T.px(22)
        for key in self.keys:
            if key == "|":
                continue
            self.btns[key] = self._button(key, *BY_KEY[key][1:], size=size)
            if key == "measure":                              # v0.53：像 KLayout，尺的按鈕旁邊有 ▾ 選尺的種類
                self.ruler_btn = self._ruler_drop()
        self.sync_combine()
        self.gear = self._button("_custom", "自訂", "⚙ 自訂工具列…", "gear", size=size, side="right",
                                 command=lambda: open_toolbar_dialog(self.pg))
        self.pg.mode_btns = {k: b for k, b in self.btns.items() if not k.startswith("_")}
        self.sync(getattr(self.pg, "mode", "select"))
        self._decide(self._last_w)
        self.redraw()                                         # 還沒排出來（寬度未知）時照「全部放一行」的寬度先畫好、高度先定
        self.after_idle(self._fit)
        return self.btns

    def _button(self, key, short, full, icon, size, side="left", command=None):
        if key not in self.icons:
            try:
                self.icons[key] = _photo(icon, size, self)
            except Exception:                                 # noqa: BLE001 - 沒有 Pillow：只顯示字
                self.icons[key] = ""
        img = self.icons[key]
        ref = {"tb": self, "key": key}
        b = ttk.Button(self.row, text=short, image=img, compound="top" if img else "none",
                       style=f"{KEY}.Tool.TButton", command=command or _command(self.pg, key, ref))
        ref["b"] = b
        b._tip_label = full                                   # 說明、選單、快捷鍵、導覽照完整名稱找
        b._tool_key = key
        b._flash_proxy = self.cv                              # 要指它時（導覽、功能搜尋）：閃工具列這一排
        return b

    # ---- 畫
    def _font(self, bold=False):
        f = self._fonts.get(bold)
        if f is None:
            from tkinter import font as tkfont
            f = self._fonts[bold] = tkfont.Font(root=self, font=T.font(9, "bold") if bold else T.font(9))
        return f

    def _items(self):
        """要畫的東西（照順序）：("btn", key, 按鈕)、("sep", None, None)、("drop", "_ruler_kind", ▾ 按鈕)。"""
        out = []
        for key in self.keys:
            if key == "|":
                if out and out[-1][0] != "sep":
                    out.append(("sep", None, None))
                continue
            b = self.btns.get(key)
            if b is None:
                continue
            out.append(("btn", key, b))
            if key == "measure" and self.ruler_btn is not None:
                out.append(("drop", "_ruler_kind", self.ruler_btn))
        return out

    @staticmethod
    def _img(b):
        try:
            img = b.cget("image")
        except tk.TclError:
            return ""
        if isinstance(img, (tuple, list)):
            img = img[0] if img else ""
        return str(img or "")

    def _size_of(self, kind, b, icon_only):
        """一格的寬、高。"""
        pad, isz = T.px(6), T.px(22)
        lh = self._font(True).metrics("linespace")
        if kind == "sep":
            return T.px(11), isz + T.px(6)
        if kind == "drop":
            return self._font().measure("▾") + T.px(8), isz + T.px(6)
        img = self._img(b)
        text = str(b.cget("text"))
        if img and icon_only:
            return isz + 2 * pad, isz + T.px(6)
        tw = self._font(True).measure(text)
        if not img:
            return tw + 2 * pad, lh + T.px(8)
        return max(isz, tw) + 2 * pad, isz + lh + T.px(8)

    def _need(self, icon_only):
        items = self._items() + [("gear", "_custom", self.gear)]
        return sum(self._size_of(k, b, icon_only)[0] + T.px(2) for k, _key, b in items) + T.px(4)

    def redraw(self):
        """照現在的寬度排：放得下就圖示 + 字；放不下只留圖示；再放不下就換行。⚙ 一直在第一行最右邊。"""
        cv = self.cv
        try:
            w = max(cv.winfo_width(), 1)
        except tk.TclError:
            return
        if w <= 1:
            w = self._need(False)
        cv.delete("all")
        icon_only = self._icon_only
        a = getattr(self.pg, "a", None) or {"soft": T.CHIP, "main": T.BORDER, "text": T.TEXT}
        gap, x0 = T.px(2), T.px(2)
        gw, gh = self._size_of("gear", self.gear, icon_only) if self.gear is not None else (0, 0)
        boxes, x, y, row_h, limit = [], x0, T.px(1), 0, w - gw - 2 * gap
        for kind, key, b in self._items():
            iw, ih = self._size_of(kind, b, icon_only)
            if x > x0 and x + iw > limit:                     # 放不下：換行（第二行以後不用留 ⚙ 的位置）
                y += row_h + gap
                x, row_h, limit = x0, 0, w - gap
            boxes.append((kind, key, b, x, y, x + iw, y + ih))
            x += iw + gap
            row_h = max(row_h, ih)
        if self.gear is not None:
            boxes.append(("gear", "_custom", self.gear, w - gw - gap, T.px(1), w - gap, T.px(1) + gh))
            row_h = max(row_h, gh) if y == T.px(1) else row_h
        total = y + max(row_h, gh) + T.px(2)
        # 同一行的高度對齊：短的（只有字、分隔線、▾）放在那一行的中間
        rows = {}
        for bx in boxes:
            rows.setdefault(bx[4], []).append(bx)
        self._boxes = []
        for yy, items in rows.items():
            hh = max(b_[6] - b_[4] for b_ in items)
            for kind, key, b, bx0, by0, bx1, by1 in items:
                self._boxes.append((kind, key, b, bx0, yy, bx1, yy + hh))
        for i, (kind, key, b, bx0, by0, bx1, by1) in enumerate(self._boxes):
            tag = f"it{i}"
            if kind == "sep":
                xm = (bx0 + bx1) // 2
                cv.create_line(xm, by0 + T.px(4), xm, by1 - T.px(4), fill=T.BORDER, width=max(1, T.px(1)), tags=(tag,))
                continue
            cv.create_image(int(bx0), int(by0), anchor="nw", tags=(tag, "bg" + tag))      # 底（圓角；_paint 換圖）
            if kind == "drop":
                cv.create_text((bx0 + bx1) / 2, (by0 + by1) / 2, text="▾", font=self._font(), fill=T.TEXT,
                               tags=(tag, "fg" + tag))
                continue
            img, text = self._img(b), str(b.cget("text"))
            on = str(b.cget("style")).endswith("ToolOn.TButton")
            f = self._font(on)
            lh = f.metrics("linespace")
            if img and not icon_only:
                ih = T.px(22)
                top = (by0 + by1 - ih - lh - T.px(2)) / 2
                cv.create_image((bx0 + bx1) / 2, top + ih / 2, image=img, tags=(tag,))
                cv.create_text((bx0 + bx1) / 2, top + ih + T.px(2) + lh / 2, text=text, font=f,
                               fill=a["text"] if on else T.TEXT, tags=(tag, "fg" + tag))
            elif img:
                cv.create_image((bx0 + bx1) / 2, (by0 + by1) / 2, image=img, tags=(tag,))
            else:
                cv.create_text((bx0 + bx1) / 2, (by0 + by1) / 2, text=text, font=f,
                               fill=a["text"] if on else T.TEXT, tags=(tag, "fg" + tag))
        self._paint_all()
        try:
            if int(float(cv.cget("height"))) != int(total):
                cv.configure(height=int(total))
        except tk.TclError:
            pass

    def _paint(self, i):
        """一格的底色、框：選著的模式 = 淡色底 + 色框；滑鼠在上面 = 白底；按下去 = 淡色底。"""
        if not (0 <= i < len(self._boxes)):
            return
        kind, key, b = self._boxes[i][:3]
        if kind == "sep":
            return
        a = getattr(self.pg, "a", None) or {"soft": T.CHIP, "main": T.BORDER, "text": T.TEXT}
        on = kind == "btn" and str(b.cget("style")).endswith("ToolOn.TButton")
        if on:
            fill, line = a["soft"], a["main"]
        elif self._down == i:
            fill, line = a["soft"], T.BORDER
        elif self._hover == i:
            fill, line = T.CARD, T.BORDER
        else:
            fill = line = ""
        x0, y0, x1, y1 = self._boxes[i][3:7]
        try:
            skin.rr_set(self.cv, "bg" + f"it{i}", x1 - x0, y1 - y0, fill, line)
        except tk.TclError:
            pass

    def _paint_all(self):
        for i in range(len(self._boxes)):
            self._paint(i)

    def _on_conf(self, e):
        if e.width != self._last_w:
            self._last_w = e.width
            self._decide(e.width)
            self.redraw()

    # ---- 滑鼠
    def index_at(self, x, y):
        for i, (kind, _key, _b, x0, y0, x1, y1) in enumerate(self._boxes):
            if kind != "sep" and x0 <= x <= x1 and y0 <= y <= y1:
                return i
        return None

    def box_of(self, key):
        """某一格（工具的 key、"_ruler_kind"、"_custom"）在螢幕上的位置 (x, y, 寬, 高)；看不到 → None。"""
        for kind, k, _b, x0, y0, x1, y1 in self._boxes:
            if k == key:
                try:
                    return self.cv.winfo_rootx() + int(x0), self.cv.winfo_rooty() + int(y0), int(x1 - x0), int(y1 - y0)
                except tk.TclError:
                    return None
        return None

    def _flash_region(self, w):
        for _kind, _key, b, x0, y0, x1, y1 in self._boxes:
            if b is w:
                return x0, y0, x1 - x0, y1 - y0
        return None

    def popup_xy(self, key):
        """選單要從哪裡跳出來（那一格的左下角；找不到 → 工具列的左上角）。"""
        bx = self.box_of(key)
        if bx is not None:
            return bx[0], bx[1] + bx[3]
        return self.winfo_rootx(), self.winfo_rooty() + self.winfo_height()

    def _motion(self, e):
        self._set_hover(self.index_at(e.x, e.y))

    def _set_hover(self, i):
        if i == self._hover:
            return
        old, self._hover = self._hover, i
        for k in (old, i):
            if k is not None:
                self._paint(k)
        if i is not None:
            from . import tips
            try:
                self.cv._tip_text = tips.tip_of(self._boxes[i][2]) or tips.label_of(self._boxes[i][2])
            except Exception:                                 # noqa: BLE001
                self.cv._tip_text = tips.label_of(self._boxes[i][2])
        else:
            self.cv._tip_text = "工具列：按右鍵（或最右邊的 ⚙ 自訂）決定放哪些、什麼順序"

    def _press(self, e):
        self._down = self.index_at(e.x, e.y)
        if self._down is not None:
            self._paint(self._down)

    def _release(self, e):
        i, self._down = self._down, None
        if i is None:
            return
        self._paint(i)
        if self.index_at(e.x, e.y) != i:                      # 按下去以後拖出去才放開：不算
            return
        self.click(self._boxes[i][1])

    def click(self, key):
        """按某一格（工具的 key、"_ruler_kind" = ▾ 尺的種類、"_custom" = ⚙）。→ 有沒有這一格。"""
        if key == "_ruler_kind":
            if self.ruler_btn is None:
                return False
            self.ruler_menu()
            return True
        b = self.gear if key == "_custom" else self.btns.get(key)
        if b is None:
            return False
        try:
            self.pg.app._last_press = (b, __import__("time").monotonic())    # 開始背景工作時轉圈圈（和一般按鈕一樣）
        except Exception:                                     # noqa: BLE001
            pass
        b.invoke()
        return True

    def sync_combine(self):
        """組合方式的按鈕：圖示、名稱跟著現在的方式（加上 / 合併 / 擦掉 / 遮罩 / 互斥）。"""
        from . import flake_extra as FX
        from ..layout import combine as CB
        b = self.btns.get("_combine")
        m = FX.combine_mode(self.pg)
        try:
            v = getattr(self.pg, "combine_var", None)
            if v is not None and v.get() != CB.NAMES[m]:
                v.set(CB.NAMES[m])
        except tk.TclError:
            pass
        if b is None:
            return m
        key = f"_combine:{m}"
        if key not in self.icons:
            try:
                self.icons[key] = _photo(COMBINE_ICON[m], T.px(22), self)
            except Exception:                                 # noqa: BLE001 - 沒有 Pillow：只顯示字
                self.icons[key] = ""
        img = self.icons[key]
        try:
            b.configure(text=CB.NAMES[m] + " ▾", image=img,
                        compound=("image" if self._icon_only else "top") if img else "none")
        except tk.TclError:
            pass
        self.icons["_combine"] = img
        if self._boxes:
            self.redraw()                                     # 名稱、圖示變了：這一排重畫（寬度可能變）
        return m

    def combine_menu(self, popup=True):
        """組合方式選單：之後畫的矩形 / 多邊形跟同一層碰到的形狀怎麼組合；下面是對選取的形狀做合併 / 相減 / 交集。"""
        from . import flake_extra as FX
        from ..layout import combine as CB
        m = tk.Menu(self, tearoff=0)
        self._cm_var = tk.StringVar(master=self, value=FX.combine_mode(self.pg))
        for k, name, en in CB.MODES:
            m.add_radiobutton(label=f"{name}（{en}）", value=k, variable=self._cm_var,
                              command=lambda k=k: FX.set_combine_mode(self.pg, k))
        m.add_separator()
        m.add_command(label="⊕ 合併選取的（同一層）", command=lambda: FX.boolean_op(self.pg, "union"))
        m.add_command(label="⊖ 相減選取的（第一個選的 − 其他）", command=lambda: FX.boolean_op(self.pg, "subtract"))
        m.add_command(label="⊗ 交集選取的", command=lambda: FX.boolean_op(self.pg, "intersect"))
        self._last_combine_menu = m
        if popup:
            try:
                m.tk_popup(*self.popup_xy("_combine"))
            except tk.TclError:
                pass
            finally:
                try:
                    m.grab_release()
                except tk.TclError:
                    pass
        return m

    def _ruler_drop(self):
        b = ttk.Button(self.row, text="▾", width=2, style=f"{KEY}.Tool.TButton", command=self.ruler_menu)
        b._tip_label = RULER_DROP
        b._tool_key = "_ruler_kind"
        b._flash_proxy = self.cv
        return b

    def ruler_menu(self, popup=True):
        """尺的種類選單（尺 / 多段尺 / 十字 / 自動量 / 量邊長 / 角度 / 半徑 / 橢圓 / 方框）→ 選了就開始量。"""
        from . import flake_edit as FE
        from ..layout import rulers as RU
        m = tk.Menu(self, tearoff=0)
        self._rk_var = tk.StringVar(master=self, value=FE.ruler_kind(self.pg))
        for k, name in RU.KINDS:
            m.add_radiobutton(label=name, value=k, variable=self._rk_var,
                              command=lambda k=k: self.pg.set_ruler_kind(k))
        self._last_ruler_menu = m
        if popup:
            try:
                m.tk_popup(*self.popup_xy("_ruler_kind"))
            except tk.TclError:
                pass
            finally:
                try:
                    m.grab_release()
                except tk.TclError:
                    pass
        return m

    def _menu(self, e):
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="⚙ 自訂工具列…（放哪些、什麼順序）", command=lambda: open_toolbar_dialog(self.pg))
        m.add_command(label="↺ 工具列回到預設", command=lambda: set_tools(self.pg, None))
        self._last_menu = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return "break"

    def _all_btns(self):
        return list(self.btns.items()) + [("_custom", self.gear)]   # ▾ 沒有圖示：一直只是箭頭

    def _fit(self, e=None):
        """寬度不夠排成一行（有字）→ 只顯示圖示；視窗很矮（畫布要留高度）→ 整列收起來。"""
        try:
            h = self.winfo_toplevel().winfo_height()
        except tk.TclError:
            return                               # v0.111：這一排已經不在了（工具列重建過）：留在視窗上的綁定不用再做事
        if h > 1:
            short = h < T.px(790 if self._short else 760)      # 有一點遲滯：不要在邊界來回跳
            if short != self._short:
                self.set_short(short)
        w = self.winfo_width()
        if w <= 1 or self._short or self.row is None:
            return
        if self._decide(w - 2):
            self.redraw()

    def _decide(self, w):
        """寬度 w 放不下「圖示 + 字」→ 只留圖示。→ 有沒有改。（按鈕本身的 compound 也跟著改：說明、測試看得到）"""
        if w <= 1 or self.row is None:
            return False
        self._full = self._need(False)
        want = w < self._full - 2
        if want == self._icon_only:
            return False
        self._icon_only = want
        for k, b in self._all_btns():
            if self.icons.get(k):
                try:
                    b.configure(compound="image" if want else "top")
                except tk.TclError:
                    pass
        return True

    def set_short(self, short):
        """視窗很矮（筆電 / 最小視窗）：工具列整列收起來，畫布多一點高度；選取、移動、局部、平移放回上面那排的小按鈕。"""
        self._short = bool(short)
        pg = self.pg
        rb = getattr(pg, "ribbon", None)
        try:
            if short:
                self.pack_forget()
            elif not self.winfo_manager():
                self.pack(fill="x", pady=(2, 3), before=rb) if rb is not None else self.pack(fill="x", pady=(2, 3))
        except tk.TclError:
            pass
        mini = getattr(pg, "mini_btns", {})
        if rb is not None:
            for b in mini.values():
                rb.top.set_visible(b, bool(short))

    def sync(self, mode):
        changed = False
        for k, b in self.btns.items():
            want = f"{KEY}.ToolOn.TButton" if k == mode else f"{KEY}.Tool.TButton"
            try:
                if str(b.cget("style")) != want:
                    b.configure(style=want)
                    changed = True
            except tk.TclError:
                pass
        if changed and self._boxes:
            self.redraw()                                     # 選著的那個字變粗體、底色換：重畫這一排（很輕）


def _photo(name, size, master):
    from . import tool_icons as TI
    return TI.photo(name, size, master=master)


def build_toolbar(pg, parent):
    pg.toolbar = None
    tb = ToolBar(pg, parent)
    pg.toolbar = tb
    return tb


def set_tools(pg, keys):
    """工具列換成 keys（None = 預設），記在設定裡，馬上重排。"""
    keys = list(DEFAULT) if keys is None else clean_keys(keys)
    if keys == list(DEFAULT):
        pg.st.pop("toolbar_tools", None)
    else:
        pg.st["toolbar_tools"] = list(keys)
    try:
        pg.app.save_state_soon()
    except Exception:                                         # noqa: BLE001 - 存設定失敗不要擋住
        pass
    tb = getattr(pg, "toolbar", None)
    if tb is not None:
        tb.build()
    pg.app.status("工具列改好了" if keys != list(DEFAULT) else "工具列回到預設", "ok")
    return keys


def _tool_name(k):
    return "──── 分隔線 ────" if k == "|" else BY_KEY[k][2]


class ToolbarDialog(tk.Toplevel):
    """⚙ 自訂工具列：左邊 = 工具列上的（照順序），右邊 = 還可以加的。"""

    def __init__(self, pg):
        super().__init__(pg.app.root)
        self.pg = pg
        self.title("自訂工具列")
        self.configure(bg=T.CARD)
        self.transient(pg.app.root)
        self.keys = tool_keys(pg)
        from .dialog_head import DialogHead
        DialogHead(self, "▦ 自訂工具列", KEY, sub="左邊 = 工具列上的").pack(fill="x", padx=T.px(12), pady=(T.px(10), 0))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        b = tk.Frame(sf.body, bg=T.CARD, padx=12, pady=10)
        b.pack(fill="both", expand=True)
        fit_label(tk.Label(b, text="左邊是工具列上的（由左到右），右邊是還可以加的。選一個按中間的按鈕加進去、拿掉、排順序；"
                                   "「┃ 分隔線」可以把一組隔開。按「✓ 套用」馬上換。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x")
        g = tk.Frame(b, bg=T.CARD)
        g.pack(fill="both", expand=True, pady=(6, 0))
        g.grid_columnconfigure(0, weight=1)
        g.grid_columnconfigure(2, weight=1)
        tk.Label(g, text="工具列上的", bg=T.CARD, font=T.font(9, "bold"), anchor="w").grid(row=0, column=0, sticky="w")
        tk.Label(g, text="可以加的", bg=T.CARD, font=T.font(9, "bold"), anchor="w").grid(row=0, column=2, sticky="w")
        self.on = tk.Listbox(g, height=10, exportselection=False, activestyle="none", font=T.font(10))
        self.off = tk.Listbox(g, height=10, exportselection=False, activestyle="none", font=T.font(10))
        self.on.grid(row=1, column=0, sticky="nsew")
        self.off.grid(row=1, column=2, sticky="nsew")
        g.grid_rowconfigure(1, weight=1)
        mid = tk.Frame(g, bg=T.CARD, padx=6)
        mid.grid(row=1, column=1, sticky="ns")
        for t, f in (("← 加進去", self.add), ("拿掉 →", self.remove), ("↑ 往前", lambda: self.move(-1)),
                     ("↓ 往後", lambda: self.move(1)), ("┃ 分隔線", self.add_sep)):
            ttk.Button(mid, text=t, style=f"{KEY}.Small.TButton", command=f).pack(fill="x", pady=2)
        self.off.bind("<Double-Button-1>", lambda e: self.add())
        self.on.bind("<Double-Button-1>", lambda e: self.remove())
        r = WrapRow(b, bg=T.CARD, padx=4)
        r.pack(fill="x", pady=(10, 0))
        r.add(ttk.Button(r, text="✓ 套用", style=f"{KEY}.Accent.TButton", command=self.apply))
        r.add(ttk.Button(r, text="↺ 回到預設", style=f"{KEY}.Ghost.TButton", command=self.reset))
        r.add(ttk.Button(r, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.destroy))
        self.bind("<Escape>", lambda e: self.destroy())
        self.fill()
        fit_window(self, T.px(520), T.px(440))

    def fill(self, sel_on=None, sel_off=None):
        self.on.delete(0, "end")
        for k in self.keys:
            self.on.insert("end", _tool_name(k))
        self.off.delete(0, "end")
        self.rest = [t[0] for t in CATALOG if t[0] not in self.keys]
        for k in self.rest:
            self.off.insert("end", _tool_name(k))
        for lb, i in ((self.on, sel_on), (self.off, sel_off)):
            if i is not None and lb.size():
                i = max(0, min(i, lb.size() - 1))
                lb.selection_set(i)
                lb.see(i)

    def _cur(self, lb):
        s = lb.curselection()
        return s[0] if s else None

    def add(self):
        i = self._cur(self.off)
        if i is None:
            return None
        j = self._cur(self.on)
        pos = len(self.keys) if j is None else j + 1
        self.keys.insert(pos, self.rest[i])
        self.fill(sel_on=pos, sel_off=i)
        return self.keys

    def add_sep(self):
        j = self._cur(self.on)
        pos = len(self.keys) if j is None else j + 1
        self.keys.insert(pos, "|")
        self.fill(sel_on=pos)
        return self.keys

    def remove(self):
        j = self._cur(self.on)
        if j is None:
            return None
        if len([k for k in self.keys if k != "|"]) <= 1 and self.keys[j] != "|":
            self.pg.app.status("工具列至少要留一個", "warn")
            return None
        self.keys.pop(j)
        self.fill(sel_on=j)
        return self.keys

    def move(self, d):
        j = self._cur(self.on)
        if j is None or not 0 <= j + d < len(self.keys):
            return None
        self.keys[j], self.keys[j + d] = self.keys[j + d], self.keys[j]
        self.fill(sel_on=j + d)
        return self.keys

    def apply(self):
        self.keys = set_tools(self.pg, self.keys)
        self.fill()
        return self.keys

    def reset(self):
        self.keys = list(DEFAULT)
        self.fill()
        return set_tools(self.pg, None)


def open_toolbar_dialog(pg):
    old = getattr(pg, "_tb_dlg", None)
    try:
        if old is not None and old.winfo_exists():
            old.lift()
            return old
    except tk.TclError:
        pass
    pg._tb_dlg = ToolbarDialog(pg)
    return pg._tb_dlg


def selection(pg):
    """選著的東西（框選的一組；沒有的話頁面單選的那個）。"""
    if pg.gs.items:
        return list(pg.gs.items)
    return list(pg.gs.targets())


def move_press(pg, e, x, y):
    """✣ 移動模式按下去：有選東西 → 不管按在哪裡都拖它們；沒有 → 交給原本的選取（按到的那個選起來拖）。→ True = 處理了。"""
    if pg.gs.items:
        pg.gs._start_drag(x, y)
        return True
    if pg.sel is not None and pg.sel[0] in ("free", "flake", "array", "text", "inst"):
        obj = tuple(pg.sel)
        pg.drag = {"kind": "move", "obj": obj, "x0": x, "y0": y, "orig": pg._orig_of(("move", obj)), "moved": False,
                   "lazy_snap": True}
        return True
    return False


# ================================================================== 圖層：改名、改編號、移到這一層、選這一層
def _key(ly, dt):
    return f"{int(ly)}/{int(dt)}"


def rename_layer(pg, ly, dt, name):
    """→ None（成功）或錯誤訊息。"""
    e = pg.layers.find(int(ly), int(dt))
    if e is None:
        return "找不到這一層"
    name = str(name or "").strip()
    if not name:
        return "名稱不能空白"
    if len(name) > 40:
        return "名稱太長（40 個字以內）"
    if e.get("name", "") == name:
        return None
    e["name"] = name
    pg.layers_changed()
    _rename_objs(pg, int(ly), int(dt), name)
    pg._fill_layer_tree(force=True)
    pg.app.status(f"{_key(ly, dt)} 改名成「{name}」", "ok")
    return None


def _rename_objs(pg, ly, dt, name):
    objs = list(pg.d.get("free", [])) + list(pg.d.get("texts", []))
    for c in pg.d.get("cells", []):
        objs += list(c.get("shapes", [])) + list(c.get("texts", []))
    for o in objs:
        lay = o.get("layer")
        if lay and [int(lay[0]), int(lay[1])] == [ly, dt]:
            o["layer"] = [ly, dt, name]


def parse_layer_no(text):
    """「12」「12/0」「12 0」→ (12, 0)；看不懂 → None。"""
    m = re.fullmatch(r"\s*(\d{1,5})\s*(?:[/\s,]\s*(\d{1,5}))?\s*", str(text or ""))
    if not m:
        return None
    ly, dt = int(m.group(1)), int(m.group(2) or 0)
    if ly > 65535 or dt > 65535:
        return None
    return ly, dt


def renumber_layer(pg, ly, dt, text):
    """這一層改成新的編號（layer/datatype）：上面的東西、曝光設定、顯示 / 隱藏、新增到都跟著改。→ None 或錯誤訊息。"""
    new = parse_layer_no(text)
    if new is None:
        return "編號要是數字，像 12 或 12/0"
    ly, dt = int(ly), int(dt)
    if new == (ly, dt):
        return None
    if pg.layers.find(*new) is not None:
        return f"{_key(*new)} 已經有了：先改那一層，或選別的編號"
    e = pg.layers.find(ly, dt)
    if e is None:
        return "找不到這一層"
    old = dict(e)
    pg.renumber_layer(ly, dt, new[0], new[1])
    edits = (pg.d.get("template") or {}).get("edits") or {}
    for v in edits.values():                                  # 範本形狀換過層的
        lay = v.get("layer") if isinstance(v, dict) else None
        if lay and [int(lay[0]), int(lay[1])] == [ly, dt]:
            v["layer"] = [new[0], new[1]] + list(lay[2:])
    order = [(int(x["layer"]), int(x["datatype"])) for x in pg.layers.entries] if pg.layers.custom else None
    pg.layers.remove(ly, dt)
    kw = {k: v for k, v in old.items() if k not in ("layer", "datatype")}
    pg.layers.set(new[0], new[1], **kw)
    if order is not None:
        try:
            pg.layers.reorder([new if tuple(k) == (ly, dt) else k for k in order])
        except Exception:                                     # noqa: BLE001 - 順序回不去就照編號排
            pass
    f = pg.d.get("fab") or {}
    ex = f.get("exposures") or {}
    ok, nk = _key(ly, dt), _key(*new)
    if ok in ex:
        ex[nk] = ex.pop(ok)
    hid = list(pg.st.get("hidden_layers") or [])
    if ok in hid:
        pg.st["hidden_layers"] = sorted(nk if k == ok else k for k in hid)
    nl = pg.st.get("new_layer")
    if nl and [int(nl[0]), int(nl[1])] == [ly, dt]:
        pg.st["new_layer"] = list(new)
    pg._tpl_cache = None
    pg.layers_changed()
    pg._fill_layer_tree(force=True)
    pg.app.status(f"{ok} 改成 {nk}（上面的東西、曝光設定跟著換；要改回來再改一次編號）", "ok")
    return None


def items_on_layer(pg, ly, dt):
    ly, dt = int(ly), int(dt)
    out = []
    for g in pg.d.get("free", []):
        if [int(g["layer"][0]), int(g["layer"][1])] == [ly, dt]:
            out.append(("free", g["id"]))
    for a in pg.d.get("arrays", []):
        if [int(a["layer"][0]), int(a["layer"][1])] == [ly, dt]:
            out.append(("array", a["id"]))
    for t in pg.d.get("texts", []):
        lay = t.get("layer") or ()
        if len(lay) >= 2 and [int(lay[0]), int(lay[1])] == [ly, dt]:
            out.append(("text", t["id"]))
    for f in pg.d.get("flakes", []):
        if f.get("visible", True) and [int(f["layer"][0]), int(f["layer"][1])] == [ly, dt]:
            out.append(("flake", f["id"]))
    return out


def select_layer(pg, ly, dt):
    its = items_on_layer(pg, ly, dt)
    if pg.layer_hidden(ly, dt):
        pg.toggle_layer(_key(ly, dt), True)
    pg.sel, pg.multi = None, []
    pg.gs.items = its
    pg.fill_props()
    pg.canvas.redraw_soon()
    pg.app.status(f"選了 {_key(ly, dt)} 的 {len(its)} 個東西" if its else f"{_key(ly, dt)} 上面沒有可以選的東西",
                  "info" if its else "warn")
    return its


def move_selection_to(pg, ly):
    """選著的東西換到 ly（[layer, datatype, name]）；碰到另一次曝光會馬上提醒。"""
    from . import flake_edit as FE
    its = [it for it in selection(pg) if it[0] in ("free", "text", "array", "flake", "tpl")]
    if not its:
        pg.app.status("先在畫布上選東西，再換圖層", "warn")
        return 0
    return FE.set_layer_items(pg, its, ly)


def layer_of_row(pg, iid):
    try:
        a, b = (int(v) for v in str(iid).split("/"))
    except ValueError:
        return None
    e = pg.layers.find(a, b)
    return [a, b, e.get("name", "") if e else ""]


def edit_cell(pg, iid, what="name"):
    """圖層列表上直接打：what = "name"（名稱）/ "ly"（編號）。Enter 確定、Esc 或點別的地方取消。→ Entry。"""
    t = pg.layer_tree
    ly = layer_of_row(pg, iid)
    if ly is None:
        return None
    col = "#3" if what == "name" else "#2"
    t.see(iid)
    t.update_idletasks()
    bb = t.bbox(iid, col)
    if not bb:
        return None
    old = getattr(pg, "_lt_edit", None)
    if old is not None:
        try:
            old.destroy()
        except tk.TclError:
            pass
    v = tk.StringVar(value=ly[2] if what == "name" else f"{ly[0]}/{ly[1]}")
    ent = ttk.Entry(t, textvariable=v)
    ent.place(x=bb[0], y=bb[1], width=max(bb[2], T.px(70)), height=bb[3])
    ent.select_range(0, "end")
    ent.focus_set()
    pg._lt_edit = ent
    done = {"v": False}

    def close():
        pg._lt_edit = None
        try:
            ent.destroy()
        except tk.TclError:
            pass

    def ok(_e=None):
        if done["v"]:
            return "break"
        done["v"] = True
        err = (rename_layer(pg, ly[0], ly[1], v.get()) if what == "name" else
               renumber_layer(pg, ly[0], ly[1], v.get()))
        close()
        if err:
            pg.app.status(err, "warn")
        return "break"

    def cancel(_e=None):
        done["v"] = True
        close()
        return "break"
    ent.bind("<Return>", ok)
    ent.bind("<KP_Enter>", ok)
    ent.bind("<Escape>", cancel)
    ent.bind("<FocusOut>", lambda e: ok() if not done["v"] else None)
    pg.app.status("打新的" + ("名稱" if what == "name" else "編號（像 12 或 12/0）") + "，Enter 確定、Esc 取消", "info")
    return ent


def layer_menu_items(pg, m, row, sel):
    """圖層右鍵選單多的幾項（v0.50）。"""
    ly = layer_of_row(pg, row)
    if ly is None:
        return
    m.add_command(label="✎ 改名稱", command=lambda: edit_cell(pg, row, "name"))
    m.add_command(label="# 改編號", command=lambda: edit_cell(pg, row, "ly"))
    n = len([it for it in selection(pg) if it[0] in ("free", "text", "array", "flake", "tpl")])
    m.add_command(label=f"⇢ 把選的 {n} 個移到這一層" if n else "⇢ 把選的移到這一層（先在畫布上選東西）",
                  command=lambda: move_selection_to(pg, ly), state="normal" if n else "disabled")
    m.add_command(label="選這一層的全部", command=lambda: select_layer(pg, ly[0], ly[1]))
    m.add_separator()


def change_layer_menu(pg, x_root=None, y_root=None):
    """Ctrl+L：選著的東西換到哪一層（在滑鼠的地方跳出選單）。"""
    from . import flake_shapes as FS
    its = [it for it in selection(pg) if it[0] in ("free", "text", "array", "flake", "tpl")]
    if not its:
        pg.app.status("先選東西，再按 Ctrl+L 換圖層", "warn")
        return None
    m = tk.Menu(pg.canvas.cv, tearoff=0)
    m.add_command(label=f"選的 {len(its)} 個換到：", state="disabled")
    for lab, ly in FS.layer_choices(pg):
        m.add_command(label=lab, command=lambda ly=ly: move_selection_to(pg, ly))
    pg._chg_menu = m
    if x_root is None:
        x_root, y_root = pg.canvas.cv.winfo_pointerxy()
    try:
        m.tk_popup(x_root, y_root)
    finally:
        m.grab_release()
    return m


# ================================================================== 換圖層後：碰到另一次曝光
def _obj_name(pg, key):
    kind, _, oid = str(key).partition(":")
    if kind == "array":
        a = pg.array(oid)
        nm = (a or {}).get("name") or f"contact {oid[-4:]}"
        return nm
    return f"形狀 {oid[-4:]}"


def touches_for(pg, items):
    """這些東西（換過層的）碰到另一次曝光的形狀 → cross_touches 的結果。"""
    keys = {f"{k}:{oid}" for k, oid in items if k in ("free", "array")}
    if not keys:
        return []
    fp = FR.fab_params(pg.d)
    shapes = P.electrode_shapes(pg.d, pg.tips)
    return FR.cross_touches(shapes, fp["exposures"], keys, fp["allow_touch"])


def allow_pairs(pg, pairs):
    from . import flake_fab as FF
    f = FF.fab(pg)
    have = FR.allow_set(f["allow_touch"])
    n = 0
    for a, b in pairs:
        pk = FR.pair_key(a, b)
        if pk not in have:
            f["allow_touch"].append(list(pk))
            have.add(pk)
            n += 1
    if n:
        pg.changed(redraw=False)
    return n


def clear_allowed(pg):
    from . import flake_fab as FF
    f = FF.fab(pg)
    n = len(f["allow_touch"])
    if n:
        pg.snapshot("取消故意連在一起")
        f["allow_touch"] = []
        pg.changed(redraw=False)
    pg.app.status(f"{n} 對「故意連在一起」取消了：之後不同次曝光碰到又會算錯" if n else "沒有設「故意連在一起」的", "info")
    return n


def after_layer_change(pg, items):
    """FE.set_layer_items 換完層之後叫：碰到另一次曝光 → 跳出提醒。→ 碰到的清單。"""
    try:
        hits = touches_for(pg, items)
    except Exception:                                         # noqa: BLE001 - 檢查失敗不要擋住換層
        return []
    if not hits:
        return []
    old = getattr(pg, "_touch_dlg", None)
    try:
        if old is not None and old.winfo_exists():
            old.destroy()
    except tk.TclError:
        pass
    pg._touch_dlg = TouchWarnDialog(pg, hits)
    return hits


class TouchWarnDialog(tk.Toplevel):
    """換圖層後碰到另一次曝光（鍍不同金屬）的形狀：復原 / 故意連在一起 / 先這樣。"""

    def __init__(self, pg, hits):
        super().__init__(pg.app.root)
        self.pg, self.hits = pg, list(hits)
        self.title("碰到另一次曝光")
        self.configure(bg=T.CARD)
        self.transient(pg.app.root)
        from .dialog_head import DialogHead
        DialogHead(self, "⚠ 碰到另一次曝光的形狀", KEY).pack(fill="x", padx=T.px(12), pady=(T.px(10), 0))
        sf = ScrollFrame(self, bg=T.CARD)                     # 視窗很小時可以捲動
        sf.pack(fill="both", expand=True)
        b = tk.Frame(sf.body, bg=T.CARD, padx=12, pady=8)
        b.pack(fill="both", expand=True)
        fit_label(tk.Label(b, text="不同次曝光鍍的是不同金屬，碰在一起會 short。如果是刻意要接在一起（例如兩種金屬要導通），"
                                   "按「故意連在一起」：之後檢查就不會再把這幾對算成錯。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x", pady=(4, 6))
        lines = [f"• {_obj_name(pg, h['ka'])}（{h['la']}）↔ {_obj_name(pg, h['kb'])}（{h['lb']}）" for h in self.hits[:6]]
        if len(self.hits) > 6:
            lines.append(f"…還有 {len(self.hits) - 6} 對")
        fit_label(tk.Label(b, text="\n".join(lines), bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                           justify="left"), 6).pack(fill="x")
        r = WrapRow(b, bg=T.CARD, padx=4)
        r.pack(fill="x", pady=(10, 0))
        r.add(ttk.Button(r, text="↶ 復原（不要換）", style=f"{KEY}.Accent.TButton", command=self.undo))
        r.add(ttk.Button(r, text="⚭ 故意連在一起", style=f"{KEY}.Ghost.TButton", command=self.allow))
        r.add(ttk.Button(r, text="⌖ 看在哪裡", style=f"{KEY}.Ghost.TButton", command=self.show))
        r.add(ttk.Button(r, text="先這樣", style=f"{KEY}.Ghost.TButton", command=self.destroy))
        self.bind("<Escape>", lambda e: self.destroy())
        fit_window(self, T.px(460), T.px(290))

    def undo(self):
        self.pg.undo()
        self.pg.app.status("換圖層復原了", "info")
        self.destroy()

    def allow(self):
        n = allow_pairs(self.pg, [(h["ka"], h["kb"]) for h in self.hits])
        self.pg.app.status(f"{n} 對設成「故意連在一起」：檢查不會再算錯（⚙ 曝光與製程規則 可以取消）", "ok")
        self.destroy()

    def show(self):
        h = self.hits[0]
        x, y = h["at"]
        s = 40.0
        try:
            self.pg.canvas.fit((x - s, y - s, x + s, y + s), 0.02)
        except Exception:                                     # noqa: BLE001
            pass
        self.pg.canvas.redraw_soon()


# ================================================================== v0.51：量距離、移到座標滑過去就看到會吸到哪裡
HOVER_MODES = ("measure", "movebase", "movetarget")


def hover_snap(pg, x, y):
    """量距離（還沒點第一點）、移到座標（選基準點 / 目標）：滑鼠滑過去就畫出會吸到的頂點 / 中點，狀態列寫座標。
    → 吸到的 (x, y, 種類) 或 None。"""
    from ..layout.snapping import MARK
    gs = pg.gs
    if pg.mode == "measure":
        from . import flake_edit as FE
        if FE.ruler_kind(pg) == "gap" or pg.measure:
            return None
    sx, sy, ok = gs.snap(x, y, tol_px=12, exclude_items=(pg.mode == "movetarget"))
    mk = gs.mark if ok else None
    key = (round(sx, 4), round(sy, 4), mk[2] if mk else None)
    if key != getattr(pg, "_hover_key", None):
        pg._hover_key = key
        if mk is not None and mk[2] != "grid":
            what = {"measure": "量距離", "movebase": "基準點", "movetarget": "目標"}[pg.mode]
            pg.app.status(f"{what}會吸到{MARK.get(mk[2], '')}：x {sx:,.3f}、y {sy:,.3f} µm（按住 Alt 不吸）", "info")
        pg.canvas.redraw_soon(20, light=True)
    return mk


# ================================================================== v0.51：contact 每個點的座標（唯讀、可以複製）
def contact_polys(pg, a):
    """一組 contact 每一條：[(名稱, 點)]：contact 本體；接了引線的再多一個「整條（含引線）」。"""
    from ..layout import electrodes as E
    out = []
    whole = {s.meta.get("i"): s.pts for s in P.electrode_shapes({**pg.d, "arrays": [a]}, pg.tips)
             if (s.meta or {}).get("array") == a["id"]}
    for i in range(int(a["n"])):
        body = np.asarray(E.contact_poly(a, i), float)
        out.append((f"#{i + 1} contact", body))
        w = whole.get(i)
        if w is not None and (len(w) != len(body) or not np.allclose(w, body)):
            out.append((f"#{i + 1} 整條（含引線）", np.asarray(w, float)))
    return out


def array_coords(pg, host, a):
    """右欄：contact 的點座標（唯讀；參數產生的，要改請改上面的數字）。→ dict(choose, text, copy, copy_all)"""
    from ..layout import coords as CO
    parts = contact_polys(pg, a)
    if not parts:
        return None
    tk.Label(host, text="點座標（唯讀）", bg=T.CARD, fg=T.TEXT, font=T.font(9, "bold"), anchor="w").pack(
        fill="x", pady=(8, 0))
    names = [n for n, _ in parts]
    cv_ = tk.StringVar(value=names[0])
    pg._keep = list(getattr(pg, "_keep", [])) + [cv_]
    cb = ttk.Combobox(host, textvariable=cv_, values=names, state="readonly", width=22)
    cb.pack(anchor="w", pady=(2, 2))
    fr = tk.Frame(host, bg=T.CARD)
    fr.pack(fill="x")
    txt = tk.Text(fr, height=6, width=30, font="TkFixedFont",
                  bg=T.SUBTLE, fg=T.TEXT, relief="flat", wrap="none", padx=4, pady=2)
    sb = ttk.Scrollbar(fr, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    txt.pack(side="left", fill="x", expand=True)
    st = {"i": 0}

    def show(_e=None):
        i = max(0, cb.current())
        st["i"] = i
        pts = parts[i][1]
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        lines = [f"{k + 1:>4}  {float(q[0]):>12,.4f}  {float(q[1]):>12,.4f}" for k, q in enumerate(pts[:3000])]
        if len(pts) > 3000:
            lines.append(f"…還有 {len(pts) - 3000} 個點（複製會全部複製）")
        txt.insert("1.0", "   #             x             y\n" + "\n".join(lines))
        txt.configure(state="disabled")
        return pts

    def _clip(t, n, what):
        try:
            host.clipboard_clear()
            host.clipboard_append(t)
        except tk.TclError:
            pass
        pg.app.status(f"{what}：{n} 個點的座標複製好了（x、y 兩欄，可以貼到 Excel）", "ok")
        return t

    def copy_one():
        n, pts = parts[st["i"]]
        return _clip(CO.format_xy(pts), len(pts), n)

    def copy_all():
        blocks = [f"{n}\n" + CO.format_xy(pts) for n, pts in parts]
        return _clip("\n\n".join(blocks), sum(len(p) for _, p in parts), f"全部 {len(parts)} 個形狀")
    cb.bind("<<ComboboxSelected>>", show)
    show()
    r = WrapRow(host, bg=T.CARD, padx=4)
    r.pack(fill="x", pady=(2, 0))
    r.add(ttk.Button(r, text="⧉ 複製座標", style=f"{KEY}.Small.TButton", command=copy_one))
    r.add(ttk.Button(r, text="⧉ 複製全部 contact", style=f"{KEY}.Small.TButton", command=copy_all))
    fit_label(tk.Label(host, text="contact 是照上面的數字（寬、長度、角度、末端圓角…）產生的，所以這裡只能看、不能直接改；"
                                  "要改形狀請改上面的數字。",
                       bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x")
    ed = {"choose": lambda i: (cb.current(i), show())[1], "text": txt, "copy": copy_one, "copy_all": copy_all,
          "parts": parts}
    pg._arr_coords = ed
    return ed
