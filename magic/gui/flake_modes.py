"""v0.50 Flake 畫布的工具模式（照 KLayout 分類）和圖層編輯。

  ‧ 工具列（畫布上面一直都在，像 KLayout：圖示在上、字在下）：選取｜移動｜局部｜量距離｜平移 ┃ 矩形｜多邊形｜路徑｜文字 ┃
    合併｜相減｜換圖層；放不下時只留圖示
  ‧ ✣ 移動：在哪裡按住拖都是移動選著的東西（不用剛好按在形狀上）；還沒選 = 按到的那個
  ‧ 圖層：右鍵「✎ 改名稱」「# 改編號」直接在列表上打（Enter 確定、Esc 取消）、「⇢ 把選的移到這一層」「選這一層的全部」
  ‧ 換圖層（Ctrl+L 或右鍵）：換完如果碰到另一次曝光的形狀 → 馬上跳出提醒：復原 / 故意連在一起（之後不再算錯）/ 先這樣
"""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk

from ..layout import fabrules as FR
from ..layout import project as P
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"

# 工具列：(模式 / 動作, 短名稱（圖示下面）, 完整名稱（說明、選單、快捷鍵用）, 圖示)；None = 分隔線
TOOLS = (("select", "選取", "↖ 選取", "select"), ("move", "移動", "✣ 移動", "move"),
         ("partial", "局部", "⬚ 局部", "partial"), ("measure", "量距離", "⟷ 量距離", "measure"),
         ("pan", "平移", "✥ 平移", "pan"), None,
         ("rect", "矩形", "▭ 矩形", "box"), ("poly", "多邊形", "⬠ 多邊形", "polygon"),
         ("path", "路徑", "〰 路徑", "path"), ("textpos", "文字", "A 文字…", "text"), None,
         ("_union", "合併", "⊕ 合併", "merge"), ("_subtract", "相減", "⊖ 相減", "subtract"),
         ("_layer", "換圖層", "⇢ 換圖層…", "layer"))
MODES = tuple(t for t in TOOLS if t and not t[0].startswith("_"))


def _command(pg, key, btn_ref):
    from . import flake_extra as FX
    if key == "textpos":
        return lambda: FX.open_text_dialog(pg)
    if key == "_union":
        return lambda: FX.boolean_op(pg, "union")
    if key == "_subtract":
        return lambda: FX.boolean_op(pg, "subtract")
    if key == "_layer":
        def f():
            b = btn_ref.get("b")
            return change_layer_menu(pg, b.winfo_rootx(), b.winfo_rooty() + b.winfo_height()) if b else None
        return f
    return lambda: pg.start_mode(key)


class ToolBar(tk.Frame):
    """畫布上面的工具列（像 KLayout）：圖示在上、字在下；選著的模式有色框。
    放不下時只留圖示（滑鼠停上去看名稱和說明）；再放不下就換行。"""

    def __init__(self, pg, parent):
        super().__init__(parent, bg=T.SUBTLE)
        self.pg = pg
        self.row = WrapRow(self, bg=T.SUBTLE, padx=1, pady=1)
        self.row.pack(fill="x")
        self.icons = {}
        self.btns = {}
        self._full = None
        self._icon_only = False
        self._short = None                                    # 視窗很矮：整列收起來（模式按鈕放回上面那排的小按鈕）
        size = T.px(22)
        for t in TOOLS:
            if t is None:
                sep = tk.Frame(self.row, bg=T.BORDER, width=max(1, T.px(1)), height=T.px(34))
                self.row.add(sep, padx=T.px(5))
                continue
            key, short, full, icon = t
            try:
                self.icons[key] = img = _photo(icon, size, self)
            except Exception:                                 # noqa: BLE001 - 沒有 Pillow：只顯示字
                img = ""
            ref = {}
            b = ttk.Button(self.row, text=short, image=img, compound="top" if img else "none",
                           style=f"{KEY}.Tool.TButton", command=_command(pg, key, ref))
            ref["b"] = b
            b._tip_label = full                               # 說明、選單、快捷鍵、導覽照完整名稱找
            b._tool_key = key
            self.row.add(b)
            self.btns[key] = b
        self.bind("<Configure>", self._fit, add="+")
        try:
            top = self.winfo_toplevel()
            top.bind("<Configure>", lambda e: self._fit() if e.widget is top else None, add="+")
        except tk.TclError:
            pass

    def _fit(self, e=None):
        """寬度不夠排成一行（有字）、或視窗很矮（畫布要留高度）→ 只顯示圖示；夠了再把字放回來。"""
        try:
            h = self.winfo_toplevel().winfo_height()
        except tk.TclError:
            h = 0
        if h > 1:
            short = h < T.px(790 if self._short else 760)      # 有一點遲滯：不要在邊界來回跳
            if short != self._short:
                self.set_short(short)
        w = self.winfo_width()
        if w <= 1 or self._short:
            return
        if self._full is None or not self._icon_only:
            self._full = sum(it[0].winfo_reqwidth() + it[3] for it in self.row._items)
        want = w < self._full - 2
        if want != self._icon_only:
            self._icon_only = want
            for k, b in self.btns.items():
                if self.icons.get(k):
                    b.configure(compound="image" if want else "top")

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
        for k, b in self.btns.items():
            try:
                b.configure(style=f"{KEY}.ToolOn.TButton" if k == mode else f"{KEY}.Tool.TButton")
            except tk.TclError:
                pass


def _photo(name, size, master):
    from . import tool_icons as TI
    return TI.photo(name, size, master=master)


def build_toolbar(pg, parent):
    tb = pg.toolbar = ToolBar(pg, parent)
    pg.mode_btns = {k: b for k, b in tb.btns.items() if not k.startswith("_")}
    return tb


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
        sf = ScrollFrame(self, bg=T.CARD)                     # 視窗很小時可以捲動
        sf.pack(fill="both", expand=True)
        b = tk.Frame(sf.body, bg=T.CARD, padx=12, pady=10)
        b.pack(fill="both", expand=True)
        fit_label(tk.Label(b, text="⚠ 換了圖層之後，碰到另一次曝光的形狀", bg=T.CARD, fg=T.ERROR, font=T.font(11, "bold"),
                           anchor="w", justify="left"), 6).pack(fill="x")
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
        fit_window(self, T.px(440), T.px(260))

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
