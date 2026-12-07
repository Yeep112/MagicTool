"""Flake 頁右邊的「圖層」面板（v0.41，像 KLayout 的 Layer Panel）。

  ‧ 每一層前面一個小色塊（顏色 + 花紋 + 外框線型），一眼看出畫面上哪個顏色是哪一層
  ‧ 群組：同一個群組的圖層收在一起（點 ▸ 展開 / 收起；點群組的「顯示」= 整組顯示 / 隱藏）
  ‧ 右鍵：改名稱 / 改編號 / 把選的移到這一層 / 選這一層的全部（v0.50）、只顯示這一層 / 全部顯示 / 換顏色 / 線寬 / 線型 / 花紋 / 群組 / 上移 / 下移
  ‧ 拖曳一層到別的位置 = 改畫的順序（列表上面的畫在上面）
  ‧ 圖層表小視窗可以匯入 / 匯出 KLayout 的 .lyp（顏色、花紋、線型、群組）
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import flake_style as FST
from . import theme as T

GROUP_PREFIX = "g:"
_SW = {}                       # (顏色, alpha, 花紋, 線寬, 線型, 大小) → PhotoImage
_SW_MAX = 120


def is_group(iid):
    return str(iid).startswith(GROUP_PREFIX)


def swatch_image(master, entry, w=None, h=None):
    """這一層的小色塊（PIL 畫：底色淡、花紋用顏色、外框照線寬線型）。有快取。"""
    from PIL import Image, ImageDraw, ImageTk
    w = w or T.px(22)
    h = h or T.px(12)
    col = entry.get("color", "#888888")
    al, pat = FST.style_of(entry)
    lw, dash = FST.line_of(entry)
    key = (col, round(al, 2), pat, lw, dash, w, h, T.CARD)
    try:                                              # 圖跟著 Tk 走（重開視窗 / 自我測試開新的 Tk：舊的圖不能用）
        cache = master._root().__dict__.setdefault("_layer_swatches", {})
    except Exception:
        cache = _SW
    img = cache.get(key)
    if img is not None:
        return img
    r, g, b = FST._rgb(col)
    base = Image.new("RGBA", (w, h), FST._rgb(T.CARD) + (255,))
    if pat != "none":
        mask = FST._tile_mask(pat, w, h).copy() if pat != "solid" else Image.new("L", (w, h), 255)
        k = max(0.35, al)
        mask = mask.point(lambda v, k=k: int(v * k + 0.5))
        lay = Image.new("RGBA", (w, h), (r, g, b, 0))
        lay.putalpha(mask)
        base.alpha_composite(lay)
    d = ImageDraw.Draw(base)
    edge = (int(r * 0.55), int(g * 0.55), int(b * 0.55), 255)
    if dash is None:
        d.rectangle([0, 0, w - 1, h - 1], outline=edge, width=min(lw, 2))
    else:
        on, off = dash
        for x0, y0, x1, y1 in ((0, 0, w - 1, 0), (0, h - 1, w - 1, h - 1)):
            x = 0
            while x < w:
                d.line([(x, y0), (min(w - 1, x + on - 1), y1)], fill=edge, width=1)
                x += on + off
        for x in (0, w - 1):
            y = 0
            while y < h:
                d.line([(x, y), (x, min(h - 1, y + on - 1))], fill=edge, width=1)
                y += on + off
    img = ImageTk.PhotoImage(base, master=master)
    if len(cache) >= _SW_MAX:
        cache.clear()
    cache[key] = img
    return img


# ---------------------------------------------------------------------------
# 填表
# ---------------------------------------------------------------------------
def fill(pg, counts, hid, draw):
    """重新填「圖層」表（群組、色塊）。counts：{(ly, dt): 數量}；hid：藏起來的；draw：✎ 畫在哪一層。"""
    from ..layout.layers import ROLES
    t = pg.layer_tree
    keep = set(t.selection())
    closed = getattr(pg, "_lt_closed", None)
    if closed is None:
        closed = pg._lt_closed = set()
    for i in t.get_children():                      # 使用者收起來的群組：重填之後還是收著
        if is_group(i):
            (closed.discard if t.item(i, "open") else closed.add)(i)
    t.delete(*t.get_children())
    groups = {}
    for e in pg.layers.entries:
        k = (int(e["layer"]), int(e["datatype"]))
        iid = f"{k[0]}/{k[1]}"
        parent = ""
        g = e.get("group")
        if g:
            gid = GROUP_PREFIX + g
            if gid not in groups:
                groups[gid] = []
                t.insert("", "end", iid=gid, text="", open=gid not in closed,
                         values=("", "", f"▤ {g}", ""), tags=("group",))
            groups[gid].append(k)
            parent = gid
        nm = e.get("name", "") or ROLES.get(e.get("role"), "")
        if draw and list(k) == draw[:2]:
            nm = "✎ " + nm
        try:
            img = swatch_image(t, e)
        except Exception:
            img = ""
        t.insert(parent, "end", iid=iid, image=img, values=("—" if k in hid else "✓", iid, nm, counts.get(k, 0)),
                 tags=(iid,))
        t.tag_configure(iid, foreground=T.TEXT if T.DARK else _readable(e.get("color", T.TEXT)))
    for gid, ks in groups.items():
        n_hid = sum(1 for k in ks if k in hid)
        vis = "—" if n_hid == len(ks) else ("◐" if n_hid else "✓")
        t.set(gid, "vis", vis)
        t.set(gid, "n", sum(counts.get(k, 0) for k in ks))
    t.tag_configure("group", font=T.font(9, "bold"), foreground=T.TEXT)
    keep = [i for i in keep if t.exists(i)]
    if keep and set(t.selection()) != set(keep):
        t.selection_set(keep)


def _readable(col):
    """太淺的顏色（白底上看不清楚的字）壓暗一點。"""
    try:
        r, g, b = FST._rgb(col)
    except Exception:
        return T.TEXT
    if 0.299 * r + 0.587 * g + 0.114 * b > 170:
        return T.mix_color("#000000", col, 0.45)
    return col


def group_members(pg, gid):
    g = str(gid)[len(GROUP_PREFIX):]
    return [f"{int(e['layer'])}/{int(e['datatype'])}" for e in pg.layers.entries if e.get("group") == g]


# ---------------------------------------------------------------------------
# 動作（右鍵選單、自我測試都用）
# ---------------------------------------------------------------------------
def _keys(iids):
    out = []
    for i in iids:
        try:
            a, b = str(i).split("/")
            out.append((int(a), int(b)))
        except ValueError:
            pass
    return out


def only_this(pg, iids):
    """只顯示這幾層（其他全部藏起來）。"""
    keep = {f"{a}/{b}" for a, b in _keys(iids)}
    allk = {f"{int(e['layer'])}/{int(e['datatype'])}" for e in pg.layers.entries}
    pg.st["hidden_layers"] = sorted(allk - keep)
    _after_vis(pg, f"只顯示 {'、'.join(sorted(keep))}（其他圖層先藏起來；右鍵「全部顯示」恢復）")


def show_all(pg):
    pg.st["hidden_layers"] = []
    _after_vis(pg, "全部圖層都顯示")


def toggle_group(pg, gid):
    mem = group_members(pg, gid)
    hid = {f"{a}/{b}" for a, b in pg.hidden_layers()}
    show = any(m in hid for m in mem)
    if show:
        hid -= set(mem)
    else:
        hid |= set(mem)
    pg.st["hidden_layers"] = sorted(hid)
    _after_vis(pg, f"群組「{gid[len(GROUP_PREFIX):]}」{'顯示' if show else '隱藏'}（只影響畫面，匯出還是有）")
    return show


def _after_vis(pg, msg):
    pg.gs._tm = (None, {})
    hid = pg.hidden_layers()
    if hid:
        pg.gs.items = [it for it in pg.gs.items if pg.gs.layer_of(it) is None or
                       (int(pg.gs.layer_of(it)[0]), int(pg.gs.layer_of(it)[1])) not in hid]
    pg._fill_layer_tree()
    pg.canvas.redraw_soon()
    pg.app.status(msg, "info")


def set_style(pg, iids, **kw):
    """改幾層的樣式（color / alpha / pattern / width / line / group）。"""
    n = 0
    for a, b in _keys(iids):
        e = pg.layers.find(a, b)
        if e is None:
            continue
        if "color" in kw:
            e["color"] = kw["color"]
            e["color_custom"] = True
        for k in ("alpha", "pattern", "width", "line"):
            if k in kw:
                e[k] = kw[k]
        if "group" in kw:
            pg.layers.set_group(a, b, kw["group"])
        n += 1
    if n:
        pg._save_layers()
        pg._fill_layer_tree()
        pg.canvas.redraw_soon()
    return n


def move(pg, iid, delta=None, to=None):
    """上移 / 下移（delta = -1 / +1）或移到第 to 個。→ 新位置。"""
    k = _keys([iid])
    if not k:
        return -1
    a, b = k[0]
    i = pg.layers.index(a, b)
    if i < 0:
        return -1
    new = pg.layers.move(a, b, i + delta if to is None else to)
    pg._save_layers()
    pg._fill_layer_tree()
    pg.canvas.redraw_soon()
    if pg.layer_tree.exists(iid):
        pg.layer_tree.see(iid)
    return new


def reset_order(pg):
    pg.layers.reset_order()
    pg._save_layers()
    pg._fill_layer_tree()
    pg.canvas.redraw_soon()
    pg.app.status("圖層照編號排（畫的順序也是）", "info")


def pick_color(pg, iids):
    from tkinter import colorchooser
    ks = _keys(iids)
    if not ks:
        return None
    e = pg.layers.find(*ks[0]) or {}
    c = colorchooser.askcolor(color=e.get("color", "#888888"), parent=pg.app.root, title="圖層顏色")
    if not c or not c[1]:
        return None
    set_style(pg, iids, color=str(c[1]).lower())
    return c[1]


def ask_group(pg, iids):
    from tkinter import simpledialog
    ks = _keys(iids)
    if not ks:
        return None
    e = pg.layers.find(*ks[0]) or {}
    have = pg.layers.groups()
    hint = ("已有：" + "、".join(have) + "\n") if have else ""
    g = simpledialog.askstring("群組", f"{hint}群組名稱（空白 = 不分組）：", initialvalue=e.get("group", ""),
                               parent=pg.app.root)
    if g is None:
        return None
    set_style(pg, iids, group=g.strip())
    return g.strip()


def shades(color, n):
    """同色系：n 個由淺到深的顏色（一組圖層用，分得出來又看得出是同一組）。"""
    if n <= 1:
        return [color]
    out = []
    for i in range(n):
        t = -0.35 + 0.7 * i / (n - 1)                   # 負 = 加白（淺）、正 = 加黑（深）
        out.append(T.mix_color(color, "#ffffff", -t) if t < 0 else T.mix_color(color, "#000000", t))
    return [str(c).lower() for c in out]


def group_color(pg, gid, color, same=False):
    """整組換顏色：same = 全部同一個顏色；否則同色系（由淺到深）。→ 改了幾層。"""
    mem = group_members(pg, gid)
    cols = [color] * len(mem) if same else shades(color, len(mem))
    for iid, c in zip(mem, cols):
        a, b = _keys([iid])[0]
        e = pg.layers.find(a, b)
        if e is not None:
            e["color"], e["color_custom"] = c, True
    if mem:
        pg._save_layers()
        pg._fill_layer_tree()
        pg.canvas.redraw_soon()
        pg.app.status(f"群組「{gid[len(GROUP_PREFIX):]}」{len(mem)} 層換成{'同一個顏色' if same else '同色系（由淺到深）'}", "ok")
    return len(mem)


def pick_group_color(pg, gid, same=False):
    from tkinter import colorchooser
    mem = group_members(pg, gid)
    if not mem:
        return None
    e = pg.layers.find(*_keys(mem[:1])[0]) or {}
    c = colorchooser.askcolor(color=e.get("color", "#888888"), parent=pg.app.root, title="整組的顏色")
    if not c or not c[1]:
        return None
    group_color(pg, gid, str(c[1]).lower(), same)
    return c[1]


# ---- 樣式預設：整份圖層表的樣子（顏色、花紋、線型、群組、順序）存起來，之後一鍵套用
STYLE_KEYS = ("color", "color_custom", "alpha", "pattern", "width", "line", "group", "fill_color")


def presets(app):
    d = app.state.get("layer_presets")
    if not isinstance(d, dict):
        d = {}
        app.state["layer_presets"] = d
    return d


def save_preset(pg, name):
    name = str(name).strip()
    if not name:
        return None
    rows = [{"layer": int(e["layer"]), "datatype": int(e["datatype"]),
             **{k: e[k] for k in STYLE_KEYS if k in e}} for e in pg.layers.entries]
    presets(pg.app)[name] = {"custom": bool(pg.layers.custom), "rows": rows}
    pg.app.save_state_soon()
    pg.app.status(f"存成圖層樣式預設「{name}」（{len(rows)} 層）：右鍵圖層 → 樣式預設 就能套用", "ok")
    return name


def apply_preset(pg, name):
    """套用預設：有的圖層照預設的樣子（沒列到的不動）；預設有自己排順序就照那個順序。→ 套用了幾層。"""
    pr = presets(pg.app).get(name)
    if not pr:
        return 0
    n = 0
    for r in pr.get("rows", []):
        e = pg.layers.find(r["layer"], r["datatype"])
        if e is None:
            continue
        for k in STYLE_KEYS:
            if k in r:
                e[k] = r[k]
            elif k != "color":
                e.pop(k, None)
        n += 1
    if pr.get("custom"):
        pg.layers.reorder([(r["layer"], r["datatype"]) for r in pr.get("rows", [])])
    pg._save_layers()
    pg._fill_layer_tree()
    pg.canvas.redraw_soon()
    pg.app.status(f"套用圖層樣式預設「{name}」：{n} 層", "ok")
    return n


def new_design_preset(app):
    """新設計自動套用的預設名稱（沒有 / 被刪掉了 → None）。"""
    nm = app.state.get("layer_preset_new")
    return nm if nm and nm in presets(app) else None


def set_new_design_preset(pg, name):
    pg.app.state["layer_preset_new"] = name or None
    pg.app.save_state_soon()
    pg.app.status(f"開新設計時自動套用「{name}」" if name else "開新設計時不自動套用樣式預設", "ok")
    return name


def delete_preset(pg, name):
    if pg.app.state.get("layer_preset_new") == name:
        pg.app.state["layer_preset_new"] = None
    if presets(pg.app).pop(name, None) is not None:
        pg.app.save_state_soon()
        pg.app.status(f"刪掉圖層樣式預設「{name}」", "info")
        return True
    return False


def ask_save_preset(pg):
    from tkinter import simpledialog
    have = list(presets(pg.app))
    nm = simpledialog.askstring("圖層樣式預設", ("已有：" + "、".join(have) + "\n" if have else "") +
                                "名稱（同名會蓋掉）：", parent=pg.app.root)
    return save_preset(pg, nm) if nm else None


def preset_menu(pg, parent):
    """「樣式預設」子選單：存成預設、套用、刪除。"""
    m = tk.Menu(parent, tearoff=0)
    m.add_command(label="☆ 存成預設…", command=lambda: ask_save_preset(pg))
    names = list(presets(pg.app))
    if names:
        m.add_separator()
        for nm in names:
            m.add_command(label=f"套用「{nm}」", command=lambda nm=nm: apply_preset(pg, nm))
        cur = new_design_preset(pg.app)
        am = tk.Menu(m, tearoff=0)
        am.add_command(label=("✓ " if not cur else "　 ") + "不自動套用", command=lambda: set_new_design_preset(pg, None))
        for nm in names:
            am.add_command(label=("✓ " if nm == cur else "　 ") + nm, command=lambda nm=nm: set_new_design_preset(pg, nm))
        m.add_cascade(label="新設計自動套用", menu=am)
        dm = tk.Menu(m, tearoff=0)
        for nm in names:
            dm.add_command(label=nm, command=lambda nm=nm: delete_preset(pg, nm))
        m.add_cascade(label="刪除預設", menu=dm)
    return m


# ---------------------------------------------------------------------------
# 右鍵選單、拖曳
# ---------------------------------------------------------------------------
def install(pg):
    t = pg.layer_tree
    try:
        root = t._root()
        root.bind("<Destroy>", lambda e: root.__dict__.pop("_layer_swatches", None) if e.widget is root else None,
                  add="+")                                # 視窗關掉時色塊跟著收掉（不要等到 Tk 結束才回收）
    except Exception:
        pass
    t.bind("<Button-3>", lambda e: context_menu(pg, e), add="+")
    if t.tk.call("tk", "windowingsystem") == "aqua":
        t.bind("<Button-2>", lambda e: context_menu(pg, e), add="+")
        t.bind("<Control-Button-1>", lambda e: context_menu(pg, e), add="+")
    t.bind("<B1-Motion>", lambda e: _drag(pg, e), add="+")
    t.bind("<ButtonRelease-1>", lambda e: _drop(pg, e), add="+")


def context_menu(pg, e):
    t = pg.layer_tree
    row = t.identify_row(e.y)
    if not row:
        return "break"
    sel = list(t.selection())
    if row not in sel:
        sel = [row]
    if is_group(row):
        sel = group_members(pg, row)
    m = tk.Menu(t, tearoff=0)
    if is_group(row):
        m.add_command(label="只顯示這一組", command=lambda: only_this(pg, sel))
        m.add_command(label="整組顯示 / 隱藏", command=lambda: toggle_group(pg, row))
        m.add_command(label="整組換成同色系…", command=lambda: pick_group_color(pg, row))
        m.add_command(label="整組同一個顏色…", command=lambda: pick_group_color(pg, row, same=True))
    else:
        from . import flake_modes as FMo                       # v0.50：改名稱、改編號、把選的移到這一層、選這一層
        FMo.layer_menu_items(pg, m, row, sel)
        m.add_command(label="只顯示這一層" if len(sel) == 1 else f"只顯示這 {len(sel)} 層",
                      command=lambda: only_this(pg, sel))
    m.add_command(label="全部顯示", command=lambda: show_all(pg))
    m.add_separator()
    m.add_command(label="換顏色…", command=lambda: pick_color(pg, sel))
    sub_w = tk.Menu(m, tearoff=0)
    for w in (1, 2, 3, 4):
        sub_w.add_command(label=f"{w} px", command=lambda w=w: set_style(pg, sel, width=w))
    m.add_cascade(label="外框線寬", menu=sub_w)
    sub_l = tk.Menu(m, tearoff=0)
    for k, lab in FST.LINES.items():
        sub_l.add_command(label=lab, command=lambda k=k: set_style(pg, sel, line=k))
    m.add_cascade(label="外框線型", menu=sub_l)
    sub_p = tk.Menu(m, tearoff=0)
    for k, lab in FST.PATTERNS.items():
        sub_p.add_command(label=lab, command=lambda k=k: set_style(pg, sel, pattern=k))
    m.add_cascade(label="填色花紋", menu=sub_p)
    sub_a = tk.Menu(m, tearoff=0)
    for a in (20, 45, 70, 100):
        sub_a.add_command(label=f"{a}%", command=lambda a=a: set_style(pg, sel, alpha=a / 100))
    m.add_cascade(label="不透明度", menu=sub_a)
    m.add_command(label="群組…", command=lambda: ask_group(pg, sel))
    if not is_group(row):
        m.add_separator()
        m.add_command(label="上移（畫在上面）", command=lambda: move(pg, row, -1))
        m.add_command(label="下移", command=lambda: move(pg, row, +1))
        m.add_command(label="移到最上面", command=lambda: move(pg, row, to=0))
    if pg.layers.custom:
        m.add_command(label="照編號排", command=lambda: reset_order(pg))
    m.add_separator()
    m.add_cascade(label="樣式預設", menu=preset_menu(pg, m))
    pg._lt_menu = m
    try:
        m.tk_popup(e.x_root, e.y_root)
    finally:
        m.grab_release()
    return "break"


def _drag(pg, e):
    t = pg.layer_tree
    st = getattr(pg, "_lt_drag", None)
    if st is None:
        row = t.identify_row(e.y)
        if not row or is_group(row) or t.identify_column(e.x) == "#1":
            return None
        pg._lt_drag = st = {"row": row, "y0": e.y, "on": False}
    if not st["on"]:
        if abs(e.y - st["y0"]) < 6:
            return None
        st["on"] = True
        t.configure(cursor="sb_v_double_arrow")
    over = t.identify_row(e.y)
    if over and over != st["row"] and not is_group(over):
        if over != st.get("over"):
            st["over"] = over
            pg.app.status(f"放開 = 把 {st['row']} 移到 {over} 的位置（列表上面的畫在上面）", "info")
    return "break"


def _drop(pg, e):
    t = pg.layer_tree
    st = getattr(pg, "_lt_drag", None)
    pg._lt_drag = None
    if not st or not st["on"]:
        return None
    try:
        t.configure(cursor="")
    except tk.TclError:
        pass
    over = t.identify_row(e.y)
    prev = [i for i in getattr(pg, "_lt_prev", ()) if t.exists(i)]
    if over and over != st["row"] and not is_group(over):
        drop_on(pg, st["row"], over)
    try:                                               # 拖曳不要改到「框選只選這幾層」
        if prev:
            t.selection_set(prev)
        elif t.selection():
            t.selection_remove(*t.selection())
        pg._layer_filter_changed()
    except tk.TclError:
        pass
    return "break"


def drop_on(pg, row, over):
    """把 row 拖到 over 的位置（也會加入 over 的群組）。"""
    ka, kb = _keys([row]), _keys([over])
    if not ka or not kb:
        return -1
    eo = pg.layers.find(*kb[0]) or {}
    to = pg.layers.index(*kb[0])
    pg.layers.set_group(ka[0][0], ka[0][1], eo.get("group"))
    new = move(pg, row, to=to)
    pg.app.status(f"{row} 移到第 {new + 1} 個（畫的順序跟著改）", "ok")
    return new


# ---------------------------------------------------------------------------
# .lyp 匯入 / 匯出（圖層表小視窗的按鈕）
# ---------------------------------------------------------------------------
def import_lyp(pg, path):
    from ..layout import lyp
    ents = lyp.read(path)
    n_new = n_upd = 0
    for e in ents:
        have = pg.layers.find(e["layer"], e["datatype"])
        kw = {k: v for k, v in e.items() if k not in ("layer", "datatype", "visible") and v not in (None, "")}
        if have is None:
            kw.setdefault("name", "")
            n_new += 1
        else:
            n_upd += 1
            if not kw.get("name"):
                kw.pop("name", None)
        pg.layers.set(e["layer"], e["datatype"], **kw)
        if not e.get("group"):
            pg.layers.set_group(e["layer"], e["datatype"], None)
    order = [(e["layer"], e["datatype"]) for e in ents]
    if order:
        pg.layers.reorder(order)
    hid = {f"{a}/{b}" for a, b in pg.hidden_layers()}
    for e in ents:
        k = f"{e['layer']}/{e['datatype']}"
        if e.get("visible") is False:
            hid.add(k)
        else:
            hid.discard(k)
    pg.st["hidden_layers"] = sorted(hid)
    pg.layers_changed()
    return n_new, n_upd


def export_lyp(pg, path):
    from ..layout import lyp
    hid = pg.hidden_layers()
    ents = []
    for e in pg.layers.entries:
        d = dict(e)
        d["visible"] = (int(e["layer"]), int(e["datatype"])) not in hid
        ents.append(d)
    return lyp.write(path, ents)
