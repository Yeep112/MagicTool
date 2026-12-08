"""Flake 頁 v0.38：文字、布林運算、留在畫面上的尺規、視角上一步 / 下一步與書籤、重複使用的區塊。

  ‧ 文字（d["texts"]）：「A 文字」→ 打內容、字高、角度、放哪一層，在畫布上點 = 放在那裡；匯出成封閉多邊形（GDS / DXF 都有）。
  ‧ 布林運算：選同一層的兩個以上矩形 / 多邊形 → 合併、相減（第一個選的減掉其他的）、取交集；結果取代原本的形狀。
  ‧ 尺規（d["rulers"]）：「⟷ 量距離」量過的每一段都留在畫面上（可以一次量好幾段來比較）；
    量距離時右鍵點一條 = 刪掉那一條；「⌧ 清尺規」全部清掉。
  ‧ 視角：◀ ▶ = 上一個 / 下一個縮放；「★ 視角」= 記住現在的視角（存在設計檔 d["views"]），之後一點就跳回去。
  ‧ 區塊（d["cells"] + d["insts"]）：選一組形狀 / 文字 →「▣ 存成區塊」；同一個區塊可以放很多個（每個可以轉、翻），
    「✎ 編輯區塊」改完按「✓ 存回區塊」→ 每一個放好的都跟著改。contact（參數化陣列）不能放進區塊。
"""
from __future__ import annotations

import copy
import math
import tkinter as tk
from tkinter import messagebox, ttk

import numpy as np

from ..layout import boolean as B
from ..layout import electrodes as E
from ..layout import geom
from ..layout import project as P
from ..layout import textfont as TF
from . import filehints as FH
from . import flake_shapes as FS
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"
GHOST = "#7c3aed"
RULER = "#0284c7"
ANCHORS = (("ll", "左下"), ("lc", "下面中間"), ("c", "正中間"), ("lr", "右下"), ("ul", "左上"))


def _num(s, d=None):
    try:
        return float(str(s).replace(",", "").strip())
    except (ValueError, TypeError, tk.TclError):
        return d


def text_by_id(pg, tid):
    return next((t for t in pg.d.get("texts", []) if t.get("id") == tid), None)


def inst_by_id(pg, iid):
    return next((t for t in pg.d.get("insts", []) if t.get("id") == iid), None)


def _select(pg, items):
    pg.sel, pg.multi = None, []
    pg.gs.items = list(items)
    if len(items) == 1 and items[0][0] in ("text", "inst", "free"):
        pg.sel, pg.gs.items = tuple(items[0]), []
    pg.fill_props()
    pg.canvas.redraw_soon()


# ================================================================== 文字
def unsupported_chars(text, font=None):
    return sorted({ch for ch in str(text) if ch not in "\n" and not TF.supported(ch, font)})


def add_text(pg, text, x, y, h=10.0, layer=None, stroke=None, angle=0.0, anchor="ll", mirror=False, select=True,
             font=None, label=False):
    """加一段文字（可以復原）→ 文字物件。"""
    ly = list(layer or pg.new_layer() or pg._electrode_layer())
    pg.snapshot()
    t = {"id": E.new_id("t"), "layer": ly, "text": str(text), "x": round(float(x), 4), "y": round(float(y), 4),
         "h": float(h), "stroke": float(stroke) if stroke else None, "angle": round(float(angle), 4),
         "anchor": anchor, "mirror": bool(mirror)}
    if font:
        t["font"] = str(font)                          # v0.41：字型（沒有 = 舊的筆畫字）
    if label:
        t["label"] = True                              # v0.43：GDS 文字標籤（不曝光）
    pg.d.setdefault("texts", []).append(t)
    pg.changed()
    if select:
        _select(pg, [("text", t["id"])])
    return t


class TextDialog(tk.Toplevel):
    """A 文字：內容、字高、筆畫寬、角度、對齊、放哪一層；在畫布上點 = 放在那裡（tid = 改已經有的那一段）。"""

    def __init__(self, page, tid=None):
        super().__init__(page.app.root)
        self.pg, self.tid = page, tid
        t0 = text_by_id(page, tid) if tid else None
        st = dict(page.st.get("text_dlg") or {})
        if t0:
            st.update({k: t0.get(k) for k in ("text", "h", "stroke", "angle", "anchor", "mirror", "x", "y", "font")})
            if not t0.get("font"):
                st["font"] = TF.STROKE                  # 舊的文字：筆畫字（沒改字型就照舊）
        self.title("改文字" if t0 else "加文字")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(420), T.px(500), T.px_min(320), T.px_min(300))
        self.minsize(T.px_min(320), T.px_min(300))
        a = T.accent(KEY)
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        self.ok_btn = br.add(ttk.Button(br, text="✓ 套用" if t0 else "✓ 加上去", style=f"{KEY}.Accent.TButton",
                                        command=self.ok))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.close))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        body = sf.body
        tk.Label(body, text="A " + ("改文字" if t0 else "加文字（樣品編號、pad 編號）"), bg=T.CARD, fg=a["text"],
                 font=T.font(11, "bold"), anchor="w").pack(fill="x")
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x", pady=(6, 0))
        g.columnconfigure(1, weight=1)
        self.vars = {}
        rows = (("text", "內容", str(st.get("text") or "S1"), ""), ("h", "字高", f"{float(st.get('h') or 10):g}", "µm"),
                ("stroke", "筆畫寬（空白 = 字高 / 7）", "" if not st.get("stroke") else f"{float(st['stroke']):g}", "µm"),
                ("angle", "角度", f"{float(st.get('angle') or 0):g}", "°（逆時針）"),
                ("x", "位置 x", "" if st.get("x") is None else f"{float(st['x']):g}", "µm"),
                ("y", "位置 y", "" if st.get("y") is None else f"{float(st['y']):g}", "µm"))
        for r, (k, lab, val, unit) in enumerate(rows):
            tk.Label(g, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=1)
            self.vars[k] = tk.StringVar(value=val)
            ttk.Entry(g, textvariable=self.vars[k], width=14).grid(row=r, column=1, sticky="we", padx=(8, 4))
            tk.Label(g, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=r, column=2, sticky="w")
        r = len(rows)
        # v0.41：字型（預設 標楷體，中文也畫得出來；可以打任何系統字型的名稱）
        tk.Label(g, text="字型", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=1)
        self._font0 = TF.font_label(st.get("font") or TF.DEFAULT_FONT)
        self.font_var = tk.StringVar(value=self._font0)
        fonts = [TF.DEFAULT_FONT, TF.font_label(TF.STROKE), TF.font_label(TF.BLOCK)]
        self.font_cb = ttk.Combobox(g, textvariable=self.font_var, values=fonts, width=14)
        self.font_cb.grid(row=r, column=1, sticky="we", padx=(8, 4))
        self.font_cb.bind("<Button-1>", lambda e: self._load_fonts(), add="+")
        self.font_cb.bind("<<ComboboxSelected>>", lambda e: self.update_preview())
        self.font_var.trace_add("write", lambda *x: self.update_preview())
        tk.Label(g, text="（可打名稱）", bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=r, column=2, sticky="w")
        r += 1
        tk.Label(g, text="對齊", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=1)
        an = st.get("anchor") or "ll"
        self.anchor_var = tk.StringVar(value=next((t for k, t in ANCHORS if k == an), ANCHORS[0][1]))
        ttk.Combobox(g, textvariable=self.anchor_var, values=[t for _, t in ANCHORS], state="readonly",
                     width=12).grid(row=r, column=1, sticky="we", padx=(8, 4))
        tk.Label(g, text="（位置是哪一點）", bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=r, column=2, sticky="w")
        r += 1
        tk.Label(g, text="放在", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=1)
        self.choices = FS.layer_choices(page)
        cur = (t0 or {}).get("layer") or page.new_layer() or page._electrode_layer()
        self.layer_var = tk.StringVar(value=next((lab for lab, ly in self.choices if ly[:2] == list(cur[:2])),
                                                 self.choices[0][0] if self.choices else ""))
        self.layer_cb = ttk.Combobox(g, textvariable=self.layer_var, values=[c[0] for c in self.choices],
                                     state="readonly", width=14)
        self.layer_cb.grid(row=r, column=1, columnspan=2, sticky="we", padx=(8, 4))
        self.mirror_var = tk.BooleanVar(value=bool(st.get("mirror")))
        ttk.Checkbutton(body, text="左右翻（從背面看的字）", variable=self.mirror_var, style=f"{KEY}.TCheckbutton",
                        command=self.update_preview).pack(anchor="w", pady=(4, 0))
        self.label_var = tk.BooleanVar(value=bool((t0 or {}).get("label")))      # v0.43
        cbl = ttk.Checkbutton(body, text="GDS 文字標籤（不曝光）", variable=self.label_var, style=f"{KEY}.TCheckbutton",
                              command=self.update_preview)
        cbl._tip_text = "匯出成 GDS 的 TEXT（KLayout 看得到、不會曝光，例如標 pad 名稱）；畫布上是虛線"
        cbl.pack(anchor="w")
        self.info = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 6)
        self.info.pack(fill="x", pady=(6, 0))
        fit_label(tk.Label(body, text="在畫布上點一下 = 放在那裡（會吸附到頂點 / 格點）。標楷體等系統字型：中英文都可以；"
                                      "筆畫字、方塊字：數字、英文大小寫、- _ . / + : ( ) # = °（中文會畫成小框）。"
                                      "筆畫寬只用在筆畫字。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x", pady=(4, 0))
        for v in self.vars.values():
            v.trace_add("write", lambda *x: self.update_preview())
        self.anchor_var.trace_add("write", lambda *x: self.update_preview())
        self.layer_cb.bind("<<ComboboxSelected>>", lambda e: self.update_preview())
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        if page.mode != "select":
            page.cancel_mode()
        page.mode = "textpos"
        page._update_mode_label()
        self.update_preview()

    def anchor(self):
        return next((k for k, t in ANCHORS if t == self.anchor_var.get()), "ll")

    def _load_fonts(self):
        if getattr(self, "_fonts_loaded", False):
            return
        self._fonts_loaded = True
        base = list(self.font_cb.cget("values"))
        self.font_cb.configure(values=base + [f for f in TF.system_fonts() if f not in base])

    def font(self):
        lab = self.font_var.get()
        t0 = text_by_id(self.pg, self.tid) if self.tid else None
        if t0 is not None and not t0.get("font") and lab == self._font0:
            return None                                 # 舊的文字沒改字型：照舊（大寫筆畫字）
        return TF.font_key(lab)

    def layer(self):
        i = self.layer_cb.current()
        return self.choices[i][1] if 0 <= i < len(self.choices) else None

    def values(self):
        txt = self.vars["text"].get()
        h = _num(self.vars["h"].get())
        x, y = _num(self.vars["x"].get()), _num(self.vars["y"].get())
        sw = self.vars["stroke"].get().strip()
        stroke = _num(sw) if sw else None
        ang = _num(self.vars["angle"].get(), 0.0)
        if not str(txt).strip() or h is None or h <= 0 or x is None or y is None or ang is None:
            return None
        if sw and (stroke is None or stroke <= 0):
            return None
        return dict(text=txt, h=h, x=x, y=y, stroke=stroke, angle=ang, anchor=self.anchor(),
                    mirror=bool(self.mirror_var.get()), font=self.font(),
                    label=bool(getattr(self, "label_var", None) and self.label_var.get()))

    def set_xy(self, x, y):
        sx, sy, _ = self.pg.gs.snap(x, y, tol_px=10)
        self.vars["x"].set(f"{sx:.4f}".rstrip("0").rstrip("."))
        self.vars["y"].set(f"{sy:.4f}".rstrip("0").rstrip("."))

    def update_preview(self):
        v = self.values()
        ly = self.layer()
        if v is None or ly is None:
            self.pg._text_ghost = None
            self.info.configure(text="還沒填好：要有內容、字高 > 0、位置 x / y（可以在畫布上點）", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
        else:
            polys = TF.text_polys(v["text"], v["x"], v["y"], v["h"], v["stroke"], v["angle"], v["anchor"], v["mirror"],
                                  v["font"])
            self.pg._text_ghost = polys
            if polys:
                bb = geom.bbox_union([geom.bbox(p) for p in polys])
                w, h = bb[2] - bb[0], bb[3] - bb[1]
            else:
                w, h = TF.size(v["text"], v["h"])
            bad = unsupported_chars(v["text"], v["font"])
            f = v["font"]
            note = ""
            if f not in (None, TF.STROKE, TF.BLOCK) and not TF.font_found(f) and not (
                    f == TF.DEFAULT_FONT and any(TF.font_found(k) for k in TF.KAI)):
                note = f"\n這台電腦沒有「{f}」，先用相近的字型（換電腦打開可能長得不一樣）"
            msg = (f"大約 {w:,.2f} × {h:,.2f} µm（{len(polys)} 塊）；放在 {ly[0]}/{ly[1]} {ly[2]}".strip() +
                   (f"\n「{''.join(bad)}」沒有筆畫，會畫成小框" if bad else "") + note + "\n畫布上紫色虛線是預覽")
            self.info.configure(text=msg, fg=T.WARNING if bad else T.TEXT)
            self.ok_btn.state(["!disabled"])
        self.pg.canvas.redraw_soon(15)

    def ok(self):
        v = self.values()
        ly = self.layer()
        if v is None or ly is None:
            return None
        pg = self.pg
        pg.st["text_dlg"] = {k: v[k] for k in ("text", "h", "stroke", "angle", "anchor", "mirror", "font")}
        t0 = text_by_id(pg, self.tid) if self.tid else None
        if t0 is not None:
            pg.snapshot()
            t0.update({"text": v["text"], "h": v["h"], "stroke": v["stroke"], "angle": round(v["angle"], 4),
                       "anchor": v["anchor"], "mirror": v["mirror"], "x": round(v["x"], 4), "y": round(v["y"], 4),
                       "layer": list(ly)})
            if v["font"]:
                t0["font"] = v["font"]
            else:
                t0.pop("font", None)
            if v.get("label"):
                t0["label"] = True
            else:
                t0.pop("label", None)
            pg.changed()
            pg.fill_props()
            pg.app.status("文字改好了", "ok")
            self.close()
            return t0
        t = add_text(pg, layer=ly, **v)
        pg.app.status(f"加了文字「{v['text']}」（{ly[0]}/{ly[1]}）：可以拖、轉、複製；這個視窗可以繼續加（點畫布換位置）", "ok")
        return t

    def close(self):
        pg = self.pg
        pg._text_ghost = None
        if pg.mode == "textpos":
            pg.mode = "select"
            pg._update_mode_label()
        if pg._text_dlg is self:
            pg._text_dlg = None
        pg.canvas.redraw_soon()
        try:
            self.destroy()
        except tk.TclError:
            pass


def text_dialog_follow_layer(pg):
    """v0.57：加文字的小視窗開著時，圖層表點了別層 → 新文字也改放那一層（改舊文字的不動）。"""
    d = getattr(pg, "_text_dlg", None)
    ly = pg.new_layer()
    if d is None or not ly or getattr(d, "tid", None):
        return None
    try:
        if not d.winfo_exists():
            return None
        d.choices = FS.layer_choices(pg)
        lab = next((lab for lab, c in d.choices if list(c[:2]) == list(ly[:2])), None)
        if lab is None:
            return None
        d.layer_cb.configure(values=[c[0] for c in d.choices])
        if d.layer_var.get() != lab:
            d.layer_var.set(lab)
            d.update_preview()
        return lab
    except tk.TclError:
        return None


def open_text_dialog(pg, tid=None):
    d = getattr(pg, "_text_dlg", None)
    if d is not None and d.winfo_exists():
        d.close()
    pg._text_dlg = TextDialog(pg, tid)
    return pg._text_dlg


def props_text(pg, host, t):
    a = T.accent(KEY)
    tk.Label(host, text=f"文字「{t.get('text', '')}」", bg=T.CARD, fg=a["text"], font=T.font(10, "bold"),
             anchor="w", justify="left", wraplength=T.px(220)).pack(fill="x")
    fm = pg._form(host)
    v = {}

    def apply(_e=None):
        txt = v["text"].get()
        h, x, y, ang = (_num(v[k].get()) for k in ("h", "x", "y", "angle"))
        if not str(txt).strip() or h is None or h <= 0 or None in (x, y, ang):
            return
        new = {"text": txt, "h": h, "x": round(x, 4), "y": round(y, 4), "angle": round(ang, 4)}
        if all(t.get(k) == new[k] for k in new):
            return
        pg.snapshot()
        t.update(new)
        pg.changed()
    v["text"] = pg._field(fm, "內容", t.get("text", ""), 14, apply)
    v["h"] = pg._field(fm, "字高", f"{float(t.get('h', 10)):g}", 9, apply, "µm")
    v["x"] = pg._field(fm, "x", f"{float(t.get('x', 0)):g}", 11, apply, "µm")
    v["y"] = pg._field(fm, "y", f"{float(t.get('y', 0)):g}", 11, apply, "µm")
    v["angle"] = pg._field(fm, "角度", f"{float(t.get('angle', 0)):g}", 9, apply, "°")
    ly = t.get("layer") or [0, 0, ""]
    tk.Label(host, text=f"圖層 {ly[0]}/{ly[1]} {ly[2] if len(ly) > 2 else ''}".strip(), bg=T.CARD, fg=T.MUTED,
             font=T.font(9), anchor="w").pack(fill="x", pady=(2, 0))
    r = WrapRow(host, bg=T.CARD, padx=4)
    r.pack(fill="x", pady=(4, 0))
    r.add(ttk.Button(r, text="✎ 更多設定…", style=f"{KEY}.Small.TButton", command=lambda: open_text_dialog(pg, t["id"])))
    r.add(ttk.Button(r, text="⧉ 複製一份", style=f"{KEY}.Small.TButton", command=pg.gs.duplicate))
    r.add(ttk.Button(r, text="▣ 存成區塊", style=f"{KEY}.Small.TButton", command=lambda: make_cell(pg)))
    pg._hint(host, "文字匯出時是封閉多邊形（曝光得出來）。拖曳移動、方向鍵微調、右鍵 = 旋轉 / 翻轉；Delete 刪除。")


# ================================================================== 布林運算
def _frees_of(pg, items):
    return [g for k, oid in items if k == "free" for g in [pg.gs._free(oid)] if g is not None]


def _bool_operands(pg, items):
    """布林運算的形狀（照選的順序：相減 = 第一個減其他）：自己畫的形狀 + 範本形狀（v0.53）。
    → [{"id", "layer", "pts", "_tpl"(範本的編號或 None)}]。"""
    tm = None
    out = []
    for k, oid in items:
        if k == "free":
            g = pg.gs._free(oid)
            if g is not None:
                out.append({"id": g["id"], "layer": g["layer"], "pts": g["pts"], "_tpl": None})
        elif k == "tpl":
            if tm is None:
                tm = pg.gs.tpl_items()
            it = tm.get(oid)
            if it is not None and it[0].closed and len(it[0].pts) >= 3 and not it[0].meta.get("deleted"):
                sh = it[0]
                out.append({"id": f"tpl:{oid}", "layer": [int(sh.layer), int(sh.datatype), sh.name or ""],
                            "pts": np.asarray(sh.pts, float).tolist(), "_tpl": oid})
    return out


def boolean_op(pg, mode, items=None):
    """mode = "union" 合併 / "subtract" 第一個減其他 / "intersect" 取交集。→ 新的形狀 [dict] 或 None（沒做）。"""
    gs = pg.gs
    items = list(items) if items is not None else list(gs._take_single())
    frees = _bool_operands(pg, items)                        # v0.53：範本形狀（同一層）也算，照選的順序
    name = {"union": "合併", "subtract": "相減", "intersect": "取交集"}.get(mode, mode)
    if len(frees) < 2:
        pg.app.status(f"{name}要選兩個以上同一層的矩形 / 多邊形（自己畫的或範本的；Shift 加選或框選）", "warn")
        return None
    lys = {(int(g["layer"][0]), int(g["layer"][1])) for g in frees}
    if len(lys) > 1:
        pg.app.status(f"{name}只能用同一層的形狀（現在選了 {len(lys)} 層：" +
                      "、".join(f"{a}/{b}" for a, b in sorted(lys)) + "）", "warn")
        return None
    polys = [np.asarray(g["pts"], float) for g in frees]
    if mode == "union":
        res = B.union(polys)
    elif mode == "subtract":
        res = B.subtract([polys[0]], polys[1:])
    else:
        res = [polys[0]]
        for p in polys[1:]:
            res = B.intersect(res, [p])
            if not res:
                break
    res = [r for r in res if len(r) >= 3 and abs(geom.area(r)) > 1e-9]
    if not res:
        pg.app.status(f"{name}的結果是空的（" + ("沒有重疊的地方" if mode == "intersect" else "全部被減掉了") +
                      "），沒有改", "warn")
        return None
    pg.snapshot()
    ly = list(frees[0].get("layer") or pg._electrode_layer())
    ids = {g["id"] for g in frees if not g.get("_tpl")}
    tpls = [g["_tpl"] for g in frees if g.get("_tpl") is not None]
    pg.d["free"] = [g for g in pg.d["free"] if g["id"] not in ids]
    if tpls:                                                  # 範本形狀：原本那個匯出時拿掉（和「轉成自己畫的」一樣）
        from .flake_edit import tpl_delete
        tpl_delete(pg, tpls, absorbed=True)
        pg._update_tips()
    new = []
    for r in res:
        g = {"id": E.new_id("e"), "layer": list(ly), "pts": geom.snap(r).tolist(),
             "kind": "rect" if FS.is_rect(r) else "poly"}
        pg.d["free"].append(g)
        new.append(g)
    others = [it for it in items if not ((it[0] == "free" and it[1] in ids) or (it[0] == "tpl" and it[1] in tpls))]
    pg.sel, pg.multi = None, []
    gs.items = others + [("free", g["id"]) for g in new]
    if len(gs.items) == 1:
        pg.sel, gs.items = tuple(gs.items[0]), []
    pg.changed()
    pg.fill_props()
    pg.app.status(f"{name}：{len(frees)} 個 → {len(new)} 個（面積 {B.area(res):,.3f} µm²）" +
                  ("；有洞的地方用一條細縫接到外圈（GDS 沒有洞）" if any(_has_slit(r) for r in res) else "") +
                  "（Ctrl+Z 復原）", "ok")
    return new


# ================================================================== v0.53 組合方式（照 KLayout）
def combine_mode(pg):
    from ..layout import combine as CB
    m = pg.st.get("combine_mode") or "add"
    return m if m in CB.NAMES else "add"


def set_combine_mode(pg, mode):
    from ..layout import combine as CB
    mode = mode if mode in CB.NAMES else "add"
    if mode == "add":
        pg.st.pop("combine_mode", None)
    else:
        pg.st["combine_mode"] = mode
    tb = getattr(pg, "toolbar", None)
    if tb is not None and hasattr(tb, "sync_combine"):
        tb.sync_combine()
    ly = pg.new_layer()
    pg.app.status(CB.HELP[mode] + ("" if mode == "add" or ly else "；要先選圖層（上面「新增到」或在圖層表點一層）") +
                  (f"；現在畫在 {ly[0]}/{ly[1]} {ly[2]}".rstrip() if ly else ""), "info")
    return mode


def apply_combine(pg, g, refresh=True):
    """剛畫好的形狀 g（已經記了復原）照組合方式跟同一層、有碰到的形狀（自己畫的、範本的）組合；
    算在畫的那一步裡（Ctrl+Z 一起復原）。→ 換上去的形狀 [dict] 或 None（沒動）。"""
    from ..layout import combine as CB
    mode = combine_mode(pg)
    if mode == "add" or g is None:
        return None
    if pg.new_layer() is None:
        pg.app.status(f"「{CB.NAMES[mode]}」要先選圖層（上面「新增到」或在圖層表點一層）；這次只是加上", "warn")
        return None
    lk = (int(g["layer"][0]), int(g["layer"][1]))
    cands = []
    for o in pg.d["free"]:
        if o["id"] != g["id"] and (int(o["layer"][0]), int(o["layer"][1])) == lk and len(o["pts"]) >= 3:
            cands.append(("free", o["id"], o["pts"]))
    for i, (sh, _b) in pg.gs.tpl_items().items():
        if (int(sh.layer), int(sh.datatype)) == lk and sh.closed and len(sh.pts) >= 3 and not sh.meta.get("deleted"):
            cands.append(("tpl", i, sh.pts))
    hit, res, keep = CB.combine(g["pts"], [c[2] for c in cands], mode)
    if keep and not hit:
        return None
    rm_free = {cands[i][1] for i in hit if cands[i][0] == "free"}
    rm_tpl = [cands[i][1] for i in hit if cands[i][0] == "tpl"]
    if not keep:
        rm_free.add(g["id"])
    pg.d["free"] = [o for o in pg.d["free"] if o["id"] not in rm_free]
    if rm_tpl:
        from .flake_edit import tpl_delete
        tpl_delete(pg, rm_tpl, absorbed=True)
        pg._update_tips()
    new = []
    for r in res:
        o = {"id": E.new_id("e"), "layer": list(g["layer"]), "pts": geom.snap(r).tolist(),
             "kind": "rect" if FS.is_rect(r) else "poly"}
        pg.d["free"].append(o)
        new.append(o)
    pg.sel, pg.multi = None, []
    pg.gs.items = []
    if len(new) == 1:
        pg.sel = ("free", new[0]["id"])
    elif new:
        pg.gs.items = [("free", o["id"]) for o in new]
    pg.changed()
    if refresh:                                               # v0.56：呼叫的人等一下會自己重填右邊的就不用填兩次
        pg.fill_props()
    if not hit:
        pg.app.status(f"「{CB.NAMES[mode]}」：同一層沒有碰到的形狀，畫的這一塊拿掉了（Ctrl+Z 復原）", "warn")
    else:
        pg.app.status(f"「{CB.NAMES[mode]}」：和同一層 {len(hit)} 個形狀組合 → {len(new)} 塊" +
                      (f"（{len(rm_tpl)} 個範本形狀轉成自己畫的）" if rm_tpl else "") + "（Ctrl+Z 復原）", "ok")
    return new


def _has_slit(p):
    q = np.round(np.asarray(p, float), 6)
    return len({tuple(v) for v in q}) < len(q)


# ================================================================== 尺規
def add_ruler(pg, p1, p2):
    if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 1e-9:
        return None
    pg.snapshot()
    r = [[round(float(p1[0]), 4), round(float(p1[1]), 4)], [round(float(p2[0]), 4), round(float(p2[1]), 4)]]
    pg.d.setdefault("rulers", []).append(r)
    pg.changed()
    return r


def clear_rulers(pg):
    if not pg.d.get("rulers"):
        pg.app.status("畫面上沒有尺規", "info")
        return 0
    n = len(pg.d["rulers"])
    pg.snapshot()
    pg.d["rulers"] = []
    pg.changed()
    pg.app.status(f"清掉 {n} 條尺規（Ctrl+Z 復原）", "ok")
    return n


def ruler_pts(r):
    """尺規 → (種類, 點)：舊的 [[x1, y1], [x2, y2]] = 直線；v0.39 起 {"kind": …, "pts": […]}（種類見 layout/rulers.py）。"""
    from ..layout import rulers as RU
    return RU.parse(r)


CROSS_PX = 14                 # v0.53 十字尺：畫面上半臂長（px）


def ruler_near(pg, u, v, tol_px=10):
    from ..layout import rulers as RU
    best = None
    arm = CROSS_PX / max(pg.canvas.s, 1e-12)
    for i, r in enumerate(pg.d.get("rulers", [])):
        kind, pts = ruler_pts(r)
        for ln in RU.outline(kind, pts, arm=arm):
            if len(ln) < 2:
                continue
            sp = pg.canvas.pts2s(ln)
            d = float(geom.points_to_segments([[u, v]], sp[:-1], sp[1:]).min())
            if d <= tol_px and (best is None or d < best[0]):
                best = (d, i)
    return None if best is None else best[1]


def delete_ruler(pg, i):
    rs = pg.d.get("rulers", [])
    if not (0 <= i < len(rs)):
        return False
    pg.snapshot()
    del rs[i]
    pg.changed()
    pg.app.status("刪了一條尺規", "ok")
    return True


def ruler_label(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    return f"{math.hypot(dx, dy):,.3f} µm", f"Δx {dx:+,.3f}　Δy {dy:+,.3f}"


def draw_rulers(pg, cv):
    for r in pg.d.get("rulers", []):
        kind, pts = ruler_pts(r)
        if kind == "angle" and len(pts) == 3:
            _draw_angle(cv, pts)
            continue
        if kind == "poly" and len(pts) >= 2:
            _draw_polyline(cv, pts)
            continue
        if kind in ("cross", "radius", "ellipse", "box"):         # v0.53：照 KLayout 的尺
            _draw_shape_ruler(cv, kind, pts)
            continue
        if len(pts) != 2:
            continue
        a, b = pts
        ua, va = cv.w2s(*a)
        ub, vb = cv.w2s(*b)
        L = math.hypot(ub - ua, vb - va)
        if L < 1e-6:
            continue
        nx, ny = -(vb - va) / L * 6, (ub - ua) / L * 6
        cv.cv.create_line(ua, va, ub, vb, fill=RULER, width=2, arrow="both", arrowshape=(7, 8, 3))
        for u, v in ((ua, va), (ub, vb)):
            cv.cv.create_line(u - nx, v - ny, u + nx, v + ny, fill=RULER, width=2)
        t1, t2 = ruler_label(a, b)
        um, vm = (ua + ub) / 2 + nx * 2.2, (va + vb) / 2 + ny * 2.2
        tid = cv.cv.create_text(um, vm, text=f"{t1}\n{t2}" if L > 60 else t1, fill="#075985",
                                font=T.font_exact(8, "bold"), justify="center")
        bb = cv.cv.bbox(tid)
        if bb:
            bg = cv.cv.create_rectangle(bb[0] - 2, bb[1] - 1, bb[2] + 2, bb[3] + 1, fill="#f0f9ff", outline=RULER)
            cv.cv.tag_lower(bg, tid)


def _label_box(cv, u, v, text, anchor="center"):
    tid = cv.cv.create_text(u, v, text=text, fill="#075985", font=T.font_exact(8, "bold"), justify="center", anchor=anchor)
    bb = cv.cv.bbox(tid)
    if bb:
        bg = cv.cv.create_rectangle(bb[0] - 2, bb[1] - 1, bb[2] + 2, bb[3] + 1, fill="#f0f9ff", outline=RULER)
        cv.cv.tag_lower(bg, tid)


def _draw_angle(cv, pts):
    from .flake_edit import angle_of
    a, v, b = pts
    sp = cv.pts2s(pts)
    cv.cv.create_line(*sp[0], *sp[1], *sp[2], fill=RULER, width=2)
    r = 22
    a0 = math.degrees(math.atan2(-(sp[0][1] - sp[1][1]), sp[0][0] - sp[1][0]))
    a1 = math.degrees(math.atan2(-(sp[2][1] - sp[1][1]), sp[2][0] - sp[1][0]))
    ext = (a1 - a0 + 540.0) % 360.0 - 180.0
    cv.cv.create_arc(sp[1][0] - r, sp[1][1] - r, sp[1][0] + r, sp[1][1] + r, start=a0, extent=ext, style="arc",
                     outline=RULER, width=2)
    mid = math.radians(a0 + ext / 2)
    _label_box(cv, sp[1][0] + (r + 18) * math.cos(mid), sp[1][1] - (r + 18) * math.sin(mid), f"{angle_of(a, v, b):.2f}°")


def _draw_shape_ruler(cv, kind, pts):
    """十字、半徑、橢圓、方框（v0.53）。"""
    from ..layout import rulers as RU
    if kind == "cross":
        if not pts:
            return
        u, v = cv.w2s(*pts[0])
        h = CROSS_PX
        cv.cv.create_line(u - h, v, u + h, v, fill=RULER, width=2)
        cv.cv.create_line(u, v - h, u, v + h, fill=RULER, width=2)
        _label_box(cv, u + h + 4, v - 4, RU.label(kind, pts), anchor="sw")
        return
    need = RU.CLICKS.get(kind, 2)
    if len(pts) < need:
        return
    lines = RU.outline(kind, pts)
    for j, ln in enumerate(lines):
        sp = cv.pts2s(ln)
        if len(sp) < 2:
            continue
        arrow = "last" if kind == "radius" and j == 1 else None
        kw = {"arrow": arrow, "arrowshape": (8, 9, 3)} if arrow else {}
        cv.cv.create_line(*sp.ravel().tolist(), fill=RULER, width=2 if j == 0 else 1,
                          dash=(4, 3) if kind == "ellipse" and j > 0 else None, **kw)
    if kind == "radius":
        for q in pts:                                            # 點的那三點
            u, v = cv.w2s(*q)
            cv.cv.create_line(u - 5, v, u + 5, v, fill=RULER, width=1)
            cv.cv.create_line(u, v - 5, u, v + 5, fill=RULER, width=1)
    a = RU.anchor(kind, pts)
    u, v = cv.w2s(*a)
    _label_box(cv, u, v - 10 if kind in ("box", "ellipse") else v, RU.label(kind, pts),
               anchor="s" if kind in ("box", "ellipse") else "center")


def _draw_polyline(cv, pts):
    sp = cv.pts2s(pts)
    cv.cv.create_line(*sp.ravel().tolist(), fill=RULER, width=2)
    for u, v in sp:
        cv.cv.create_oval(u - 3, v - 3, u + 3, v + 3, outline=RULER, fill="#ffffff")
    if 2 < len(pts) <= 40:                                      # v0.53 多段尺：每一段也標長度（像 KLayout）
        for i in range(len(pts) - 1):
            if math.hypot(sp[i + 1][0] - sp[i][0], sp[i + 1][1] - sp[i][1]) < 50:
                continue
            _label_box(cv, (sp[i][0] + sp[i + 1][0]) / 2, (sp[i][1] + sp[i + 1][1]) / 2,
                       f"{math.dist(pts[i], pts[i + 1]):,.3f}")
    L = geom.path_length(np.asarray(pts, float))
    _label_box(cv, sp[-1][0] + 8, sp[-1][1] - 8, f"共 {L:,.3f} µm（{len(pts) - 1} 段）", anchor="sw")


# ================================================================== 視角
def add_view(pg, name):
    name = str(name or "").strip() or f"視角 {len(pg.d.get('views', [])) + 1}"
    box = [round(float(v), 3) for v in pg.canvas.view_box()]
    vs = pg.d.setdefault("views", [])
    vs[:] = [v for v in vs if v.get("name") != name]       # 同名 = 換成現在的
    vs.append({"name": name, "box": box})
    pg.changed(redraw=False)
    pg.app.status(f"記住了視角「{name}」：之後按「★ 視角」選它就跳回來", "ok")
    return vs[-1]


def go_view(pg, i):
    vs = pg.d.get("views", [])
    if not (0 <= i < len(vs)):
        return False
    pg.canvas.fit(tuple(vs[i]["box"]), 0.0)
    return True


def delete_view(pg, i):
    vs = pg.d.get("views", [])
    if not (0 <= i < len(vs)):
        return False
    nm = vs[i].get("name", "")
    del vs[i]
    pg.changed(redraw=False)
    pg.app.status(f"刪了視角「{nm}」", "ok")
    return True


def ask_add_view(pg):
    from .flake_dialogs import AskText
    return AskText(pg.app.root, "記住視角", "這個視角叫什麼？（例如：整片晶片、flake 附近）",
                   f"視角 {len(pg.d.get('views', [])) + 1}", lambda v: add_view(pg, v))


def view_menu(pg, widget=None):
    m = tk.Menu(pg.canvas.cv, tearoff=False)
    m.add_command(label="★ 記住現在的視角…", command=lambda: ask_add_view(pg))
    m.add_command(label="⤢ 全部", command=pg.zoom_all)
    m.add_command(label="◎ 樣品 / flake 附近", command=pg.zoom_sample)
    vs = pg.d.get("views", [])
    if vs:
        m.add_separator()
        for i, v in enumerate(vs):
            m.add_command(label=f"→ {v.get('name', '')}", command=lambda i=i: go_view(pg, i))
        sub = tk.Menu(m, tearoff=False)
        for i, v in enumerate(vs):
            sub.add_command(label=v.get("name", ""), command=lambda i=i: delete_view(pg, i))
        m.add_cascade(label="刪掉視角", menu=sub)
    try:
        w = widget or pg.canvas.cv
        m.tk_popup(w.winfo_rootx(), w.winfo_rooty() + w.winfo_height())
    except tk.TclError:
        pass
    finally:
        try:
            m.grab_release()
        except tk.TclError:
            pass
    return m


# ================================================================== 區塊（重複使用的一組圖形）
def cell_by_id(pg, cid):
    return P.cell_by_id(pg.d, cid)


def cell_uses(pg, cid):
    return [i for i in pg.d.get("insts", []) if i.get("cell") == cid]


def _next_cell_name(pg):
    names = {c.get("name") for c in pg.d.get("cells", [])}
    k = 1
    while f"區塊 {k}" in names:
        k += 1
    return f"區塊 {k}"


def _inv_xform(inst):
    """設計圖座標 → 區塊裡的座標（inst_xform 的反過來）。"""
    ang = float(inst.get("angle", 0.0))
    mir = bool(inst.get("mirror"))
    x, y = float(inst.get("x", 0.0)), float(inst.get("y", 0.0))

    def f(pts):
        p = geom.rotate(np.asarray(pts, float).reshape(-1, 2) - np.array([x, y], float), -ang)
        if mir:
            p = p.copy()
            p[:, 0] = -p[:, 0]
            p = p[::-1]
        return p
    return f


def _text_to_world(t, inst):
    f = P.inst_xform(inst)
    q = f([[float(t.get("x", 0)), float(t.get("y", 0))]])[0]
    mir = bool(inst.get("mirror"))
    ang = float(inst.get("angle", 0.0)) + (-1.0 if mir else 1.0) * float(t.get("angle", 0.0))
    o = copy.deepcopy(t)
    o.update({"x": round(float(q[0]), 4), "y": round(float(q[1]), 4), "angle": round(TF.angle_of(ang), 4),
              "mirror": bool(t.get("mirror")) != mir})
    return o


def _text_to_local(t, inst):
    f = _inv_xform(inst)
    q = f([[float(t.get("x", 0)), float(t.get("y", 0))]])[0]
    mir = bool(inst.get("mirror"))
    ang = (-1.0 if mir else 1.0) * (float(t.get("angle", 0.0)) - float(inst.get("angle", 0.0)))
    o = {k: copy.deepcopy(v) for k, v in t.items() if k not in ("id", "cell_src")}
    o.update({"x": round(float(q[0]), 4), "y": round(float(q[1]), 4), "angle": round(TF.angle_of(ang), 4),
              "mirror": bool(t.get("mirror")) != mir})
    return o


def _shape_local(g, f):
    o = {"layer": list(g.get("layer") or [11, 11, "LC"]), "pts": geom.snap(f(g["pts"])).tolist(),
         "kind": g.get("kind", "poly")}
    if g.get("path"):
        o["path"] = {"pts": geom.snap(f(g["path"]["pts"])).tolist(), "w": g["path"].get("w")}
    return o


def make_cell(pg, name=None, items=None):
    """選的矩形 / 多邊形 / 文字 → 一個區塊（原本的地方換成放好的一個區塊，看起來不會動）。→ 區塊 或 None。"""
    gs = pg.gs
    items = list(items) if items is not None else list(gs._take_single())
    use = [it for it in items if it[0] in ("free", "text", "inst", "array")]     # v0.43：區塊、contact 也可以放進區塊
    if not use:
        pg.app.status("先選自己畫的形狀、文字、區塊或 contact（flake、範本形狀不能放進區塊）", "warn")
        return None
    skipped = len(items) - len(use)
    b = gs.bbox(use)
    ox, oy = round((b[0] + b[2]) / 2, 3), round((b[1] + b[3]) / 2, 3)
    if pg.grid(snap=True):
        ox, oy = pg.grid_xy(ox, oy)
    inst = {"x": ox, "y": oy, "angle": 0.0, "mirror": False}
    f = _inv_xform(inst)
    cell = {"id": E.new_id("c"), "name": str(name or "").strip() or _next_cell_name(pg), "shapes": [], "texts": [],
            "insts": []}
    fr = {oid for k, oid in use if k == "free"}
    tx = {oid for k, oid in use if k == "text"}
    ins = {oid for k, oid in use if k == "inst"}
    arr = {oid for k, oid in use if k == "array"}
    for g in pg.d["free"]:
        if g["id"] in fr:
            cell["shapes"].append(_shape_local(g, f))
    for t in pg.d.get("texts", []):
        if t["id"] in tx:
            cell["texts"].append(_text_to_local(t, inst))
    for i in pg.d.get("insts", []):                     # 巢狀：放好的區塊變成這個區塊裡的區塊
        if i["id"] in ins:
            sub = dict(i, id=E.new_id("i"), x=round(float(i["x"]) - ox, 4), y=round(float(i["y"]) - oy, 4))
            cell["insts"].append(sub)
    for a in pg.d.get("arrays", []):                    # contact：變成區塊裡的形狀（同一層）
        if a["id"] in arr:
            for q in E.contact_polys(a):
                cell["shapes"].append({"layer": list(a.get("layer") or [11, 11, "LC"]),
                                       "pts": geom.snap(np.asarray(q, float) - (ox, oy)).tolist(), "kind": "poly"})
    pg.snapshot()
    pg.d["free"] = [g for g in pg.d["free"] if g["id"] not in fr]
    pg.d["texts"] = [t for t in pg.d.get("texts", []) if t["id"] not in tx]
    pg.d["insts"] = [i for i in pg.d.get("insts", []) if i["id"] not in ins]
    if arr:
        pg.d["arrays"] = [a for a in pg.d["arrays"] if a["id"] not in arr]
        pg.d["leads"] = {k: v for k, v in (pg.d.get("leads") or {}).items() if str(k).split(":")[0] not in arr}
    pg.d.setdefault("cells", []).append(cell)
    inst.update({"id": E.new_id("i"), "cell": cell["id"]})
    pg.d.setdefault("insts", []).append(inst)
    pg.changed()
    _select(pg, [("inst", inst["id"])])
    pg.app.status(f"存成區塊「{cell['name']}」（{len(use)} 個）：Ctrl+D / 複製成陣列 = 放更多個；"
                  "「✎ 編輯區塊」改一次，全部跟著改" + (f"；{skipped} 個不能放進區塊，沒動" if skipped else ""), "ok")
    refresh_cell_dialog(pg)
    return cell


def place_inst(pg, cid, x, y, angle=0.0, mirror=False, select=True):
    if cell_by_id(pg, cid) is None:
        return None
    pg.snapshot()
    inst = {"id": E.new_id("i"), "cell": cid, "x": round(float(x), 4), "y": round(float(y), 4),
            "angle": round(float(angle), 4), "mirror": bool(mirror)}
    pg.d.setdefault("insts", []).append(inst)
    pg.changed()
    if select:
        _select(pg, [("inst", inst["id"])])
    refresh_cell_dialog(pg)
    return inst


def explode_inst(pg, iid, link=False, select=True):
    """放好的一個區塊 → 一般的形狀 / 文字（link = 編輯區塊用：記住是哪個區塊，改完可以存回去）。→ [(kind, id)]。"""
    inst = inst_by_id(pg, iid)
    c = cell_by_id(pg, inst.get("cell")) if inst else None
    if inst is None or c is None:
        return []
    f = P.inst_xform(inst)
    src = {"cell": c["id"], "x": inst["x"], "y": inst["y"], "angle": inst.get("angle", 0.0),
           "mirror": bool(inst.get("mirror"))}
    pg.snapshot()
    new = []
    for g in c.get("shapes", []):
        o = _shape_local(g, f)
        o["id"] = E.new_id("e")
        if link:
            o["cell_src"] = dict(src)
        pg.d["free"].append(o)
        new.append(("free", o["id"]))
    for t in c.get("texts", []):
        o = _text_to_world(t, inst)
        o["id"] = E.new_id("t")
        if link:
            o["cell_src"] = dict(src)
        pg.d.setdefault("texts", []).append(o)
        new.append(("text", o["id"]))
    for sub in c.get("insts", []):                         # v0.43：巢狀的區塊：拆開一層（裡面的區塊還是區塊）
        q = f(np.array([[float(sub.get("x", 0)), float(sub.get("y", 0))]]))[0]
        ang = float(sub.get("angle", 0.0)) * (-1 if inst.get("mirror") else 1) + float(inst.get("angle", 0.0))
        o = dict(copy.deepcopy(sub), id=E.new_id("i"), x=round(float(q[0]), 4), y=round(float(q[1]), 4),
                 angle=round(ang, 4), mirror=bool(sub.get("mirror")) != bool(inst.get("mirror")))
        if link:
            o["cell_src"] = dict(src)
        pg.d.setdefault("insts", []).append(o)
        new.append(("inst", o["id"]))
    for ox, oy in P.aref_offsets(inst)[1:]:                # 陣列區塊：拆開時每一份都變成一般的形狀
        for ly, q in P.cell_parts(pg.d, c):
            g = {"id": E.new_id("e"), "layer": list(ly), "pts": geom.snap(f(q) + (ox, oy)).tolist(), "kind": "poly"}
            pg.d["free"].append(g)
            new.append(("free", g["id"]))
    pg.d["insts"] = [i for i in pg.d["insts"] if i["id"] != iid]
    pg.changed()
    if select:
        _select(pg, new)
    refresh_cell_dialog(pg)
    return new


def edit_inst(pg, iid):
    inst = inst_by_id(pg, iid)
    c = cell_by_id(pg, inst.get("cell")) if inst else None
    if c is None:
        return []
    new = explode_inst(pg, iid, link=True)
    others = len(cell_uses(pg, c["id"]))
    pg.app.status(f"編輯區塊「{c['name']}」：這一個先拆開成一般的形狀（可以改點、加形狀、刪），改好選起來按「✓ 存回區塊」"
                  + (f"（其他 {others} 個會跟著改）" if others else ""), "info")
    return new


def linked_objs(pg, cid=None):
    """還沒存回去的「編輯區塊」形狀 / 文字：[(kind, id, cell_src)]。"""
    out = []
    for g in pg.d["free"]:
        s = g.get("cell_src")
        if s and (cid is None or s.get("cell") == cid):
            out.append(("free", g["id"], s))
    for t in pg.d.get("texts", []):
        s = t.get("cell_src")
        if s and (cid is None or s.get("cell") == cid):
            out.append(("text", t["id"], s))
    return out


def linked_cell_of(pg, items):
    for k, oid in items:
        o = pg.gs._free(oid) if k == "free" else text_by_id(pg, oid) if k == "text" else None
        if o and o.get("cell_src") and cell_by_id(pg, o["cell_src"].get("cell")) is not None:
            return o["cell_src"]
    return None


def save_back(pg, items=None):
    """編輯區塊改好了：這些形狀（+ 同一次拆開的其他形狀、選起來的新形狀）存回區塊，每一個放好的都跟著改。"""
    gs = pg.gs
    items = list(items) if items is not None else list(gs._take_single())
    src = linked_cell_of(pg, items)
    if src is None:
        pg.app.status("先選「✎ 編輯區塊」拆開的形狀", "warn")
        return None
    c = cell_by_id(pg, src["cell"])
    use = {(k, oid) for k, oid, s in linked_objs(pg, c["id"]) if s == src}
    use |= {(k, oid) for k, oid in items if k in ("free", "text")}
    if not use:
        return None
    f = _inv_xform(src)
    fr = {oid for k, oid in use if k == "free"}
    tx = {oid for k, oid in use if k == "text"}
    shapes = [_shape_local(g, f) for g in pg.d["free"] if g["id"] in fr]
    texts = [_text_to_local(t, src) for t in pg.d.get("texts", []) if t["id"] in tx]
    pg.snapshot()
    c["shapes"], c["texts"] = shapes, texts
    pg.d["free"] = [g for g in pg.d["free"] if g["id"] not in fr]
    pg.d["texts"] = [t for t in pg.d.get("texts", []) if t["id"] not in tx]
    inst = {"id": E.new_id("i"), "cell": c["id"], "x": src["x"], "y": src["y"], "angle": src.get("angle", 0.0),
            "mirror": bool(src.get("mirror"))}
    pg.d.setdefault("insts", []).append(inst)
    pg.changed()
    _select(pg, [("inst", inst["id"])])
    n = len(cell_uses(pg, c["id"]))
    pg.app.status(f"區塊「{c['name']}」存好了（{len(shapes)} 個形狀、{len(texts)} 段文字）：放好的 {n} 個都跟著改了", "ok")
    refresh_cell_dialog(pg)
    return c


def delete_cell(pg, cid, confirm=True):
    c = cell_by_id(pg, cid)
    if c is None:
        return False
    n = len(cell_uses(pg, cid))
    if confirm and n and not messagebox.askyesno("刪除區塊", f"區塊「{c['name']}」放了 {n} 個，要一起刪掉嗎？\n（Ctrl+Z 可以復原）",
                                                 parent=pg.app.root):
        return False
    pg.snapshot()
    pg.d["cells"] = [x for x in pg.d["cells"] if x["id"] != cid]
    pg.d["insts"] = [i for i in pg.d.get("insts", []) if i.get("cell") != cid]
    pg.changed()
    pg.gs.items = [it for it in pg.gs.items if pg.gs.exists(it)]
    if pg.sel and pg.sel[0] == "inst" and inst_by_id(pg, pg.sel[1]) is None:
        pg.sel = None
    pg.fill_props()
    refresh_cell_dialog(pg)
    pg.app.status(f"刪了區塊「{c['name']}」" + (f"和放好的 {n} 個" if n else ""), "ok")
    return True


def rename_cell(pg, cid, name):
    c = cell_by_id(pg, cid)
    name = str(name or "").strip()
    if c is None or not name:
        return False
    pg.snapshot()
    c["name"] = name
    pg.changed(redraw=False)
    pg.fill_props()
    refresh_cell_dialog(pg)
    return True


def props_inst(pg, host, inst):
    a = T.accent(KEY)
    c = cell_by_id(pg, inst.get("cell")) or {}
    n = len(cell_uses(pg, inst.get("cell")))
    tk.Label(host, text=f"區塊「{c.get('name', '？')}」", bg=T.CARD, fg=a["text"], font=T.font(10, "bold"),
             anchor="w").pack(fill="x")
    fit_label(tk.Label(host, text=f"裡面 {len(c.get('shapes', []))} 個形狀、{len(c.get('texts', []))} 段文字；"
                                  f"這個區塊一共放了 {n} 個（改區塊 = 全部跟著改）",
                       bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x")
    fm = pg._form(host)
    v = {}

    def apply(_e=None):
        x, y, ang = (pg.num(v[k].get()) for k in ("x", "y", "angle"))
        if None in (x, y, ang):
            return
        new = {"x": round(x, 4), "y": round(y, 4), "angle": round(ang, 4), "mirror": bool(mir.get())}
        if "cols" in v:
            cols, rows = (pg.num(v[k].get()) for k in ("cols", "rows"))
            dx, dy = (pg.num(v[k].get(), 0.0) for k in ("dx", "dy"))
            if cols and rows and cols >= 1 and rows >= 1 and cols * rows <= 10000:
                new.update(cols=int(cols), rows=int(rows), dx=round(float(dx or 0), 4), dy=round(float(dy or 0), 4))
        if all(inst.get(k) == new[k] for k in new):
            return
        pg.snapshot()
        inst.update(new)
        pg.changed()
    v["x"] = pg._field(fm, "x", f"{float(inst.get('x', 0)):g}", 11, apply, "µm")
    v["y"] = pg._field(fm, "y", f"{float(inst.get('y', 0)):g}", 11, apply, "µm")
    v["angle"] = pg._field(fm, "角度", f"{float(inst.get('angle', 0)):g}", 9, apply, "°")
    # v0.43：陣列區塊（AREF）：幾行 × 幾列、間距（匯出 GDS 時是一個 AREF）
    v["cols"] = pg._field(fm, "陣列：幾行", str(int(inst.get("cols", 1) or 1)), 6, apply, "個")
    v["rows"] = pg._field(fm, "陣列：幾列", str(int(inst.get("rows", 1) or 1)), 6, apply, "個")
    v["dx"] = pg._field(fm, "行距", f"{float(inst.get('dx', 0) or 0):g}", 8, apply, "µm")
    v["dy"] = pg._field(fm, "列距", f"{float(inst.get('dy', 0) or 0):g}", 8, apply, "µm")
    mir = tk.BooleanVar(value=bool(inst.get("mirror")))
    ttk.Checkbutton(host, text="左右翻", variable=mir, style=f"{KEY}.TCheckbutton", command=apply).pack(anchor="w")
    r = WrapRow(host, bg=T.CARD, padx=4)
    r.pack(fill="x", pady=(4, 0))
    r.add(ttk.Button(r, text="✎ 編輯區塊", style=f"{KEY}.Accent.TButton", command=lambda: edit_inst(pg, inst["id"])))
    r.add(ttk.Button(r, text="✺ 拆開", style=f"{KEY}.Small.TButton", command=lambda: explode_inst(pg, inst["id"])))
    r.add(ttk.Button(r, text="⧉ 複製一份", style=f"{KEY}.Small.TButton", command=pg.gs.duplicate))
    r.add(ttk.Button(r, text="▣ 區塊表…", style=f"{KEY}.Small.TButton", command=lambda: open_cell_dialog(pg)))
    pg._hint(host, "「✎ 編輯區塊」：這一個拆開讓你改，改好按「✓ 存回區塊」→ 放好的每一個都跟著改。"
                   "「✺ 拆開」：只有這一個變成一般的形狀（不再跟著區塊改）。")


def refresh_cell_dialog(pg):
    d = getattr(pg, "_cell_dlg", None)
    try:
        if d is not None and d.winfo_exists():
            d.fill()
    except tk.TclError:
        pass


class CellDialog(tk.Toplevel):
    """▣ 區塊表：有哪些區塊、各放了幾個；放一個到畫布（點畫布或打座標）、改名、刪除、用選的形狀建立。"""

    def __init__(self, page):
        super().__init__(page.app.root)
        self.pg = page
        self.title("區塊（重複使用的一組圖形）")
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(page.app.root)
        fit_window(self, T.px(460), T.px(520), T.px_min(340), T.px_min(320))
        self.minsize(T.px_min(340), T.px_min(320))
        a = T.accent(KEY)
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        br = WrapRow(bot, bg=T.CARD, padx=4)
        br.pack(side="right")
        self.place_btn = br.add(ttk.Button(br, text="✓ 放在打的座標", style=f"{KEY}.Accent.TButton",
                                           command=self.place_typed))
        br.add(ttk.Button(br, text="關閉", style=f"{KEY}.Ghost.TButton", command=self.close))
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        body = sf.body
        tk.Label(body, text="▣ 區塊", bg=T.CARD, fg=a["text"], font=T.font(11, "bold"), anchor="w").pack(fill="x")
        fit_label(tk.Label(body, text="同一組圖形（例如 Hall bar 加引線）放在好幾個地方：改區塊一次，放好的每一個都跟著改。"
                                      "選一些矩形 / 多邊形 / 文字按「＋ 用選的建立」。",
                           bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 6).pack(fill="x")
        self.tree = ttk.Treeview(body, columns=("name", "n", "used"), show="headings", height=5,
                                 style=f"{KEY}.Treeview", selectmode="browse")          # 樹狀：裡面的區塊縮排
        for c, t, w in (("name", "名稱", 150), ("n", "形狀", 60), ("used", "放了幾個", 70)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=T.px(w), anchor="w" if c == "name" else "center", stretch=c == "name")
        self.tree.pack(fill="x", pady=(6, 2))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._picked())
        r = WrapRow(body, bg=T.CARD, padx=4)
        r.pack(fill="x", pady=(2, 4))
        r.add(ttk.Button(r, text="＋ 用選的建立", style=f"{KEY}.Small.TButton", command=self.create))
        r.add(ttk.Button(r, text="⊕ 在畫布上點著放", style=f"{KEY}.Small.TButton", command=self.start_place))
        r.add(ttk.Button(r, text="✎ 改名…", style=f"{KEY}.Small.TButton", command=self.rename))
        r.add(ttk.Button(r, text="刪除", style=f"{KEY}.Danger.TButton", command=self.delete))
        r2 = WrapRow(body, bg=T.CARD, padx=4)                 # v0.43：GDS 保留區塊、全部拆開
        r2.pack(fill="x", pady=(4, 0))
        b_gds = ttk.Button(r2, text="⇱ 匯入 GDS（保留區塊）", style=f"{KEY}.Small.TButton", command=self.import_gds)
        FH.attach(b_gds, "flake_template")
        r2.add(b_gds)
        r2.add(ttk.Button(r2, text="✺ 全部拆開", style=f"{KEY}.Small.TButton", command=self.flatten_all))
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x", pady=(4, 0))
        g.columnconfigure(1, weight=1)
        self.vars = {}
        for i, (k, lab, unit) in enumerate((("x", "放在 x", "µm"), ("y", "放在 y", "µm"), ("angle", "角度", "°（逆時針）"))):
            tk.Label(g, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=i, column=0, sticky="w", pady=1)
            self.vars[k] = tk.StringVar(value="0" if k == "angle" else "")
            ttk.Entry(g, textvariable=self.vars[k], width=12).grid(row=i, column=1, sticky="we", padx=(8, 4))
            tk.Label(g, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=i, column=2, sticky="w")
        self.mirror_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(body, text="左右翻", variable=self.mirror_var, style=f"{KEY}.TCheckbutton").pack(anchor="w")
        self.info = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 6)
        self.info.pack(fill="x", pady=(6, 0))
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.fill()

    def fill(self):
        keep = self.cid()
        self.tree.delete(*self.tree.get_children())
        parents = {}                                       # v0.43：區塊的樹（區塊裡的區塊排在底下）
        for c, depth in P.cell_tree(self.pg.d):
            par = parents.get(depth - 1, "") if depth else ""
            iid = c["id"] if not self.tree.exists(c["id"]) else f"{par}>{c['id']}"
            if self.tree.exists(iid):
                continue
            self.tree.insert(par, "end", iid=iid, open=True, values=(("　" * depth) + c.get("name", ""),
                                                                    len(c.get("shapes", [])) + len(c.get("texts", []))
                                                                    + len(c.get("insts", [])),
                                                                    len(cell_uses(self.pg, c["id"]))))
            parents[depth] = iid
        kids = self.tree.get_children()
        if keep and self.tree.exists(keep):
            self.tree.selection_set(keep)
        elif kids:
            self.tree.selection_set(kids[-1])
        self._picked()

    def cid(self):
        s = self.tree.selection()
        return s[0].split(">")[-1] if s else None

    def import_gds(self, path=None):
        path = path or FH.ask_open("flake_template", self, "匯入 GDS（每個 cell 變成一個區塊）", multiple=False)
        if not path:
            return None
        pg = self.pg
        names = {(int(e["layer"]), int(e["datatype"])): e.get("name", "") for e in pg.layers.entries}
        pg.snapshot("匯入 GDS 區塊")
        try:
            nc, ni = P.import_gds_cells(pg.d, path, names)
        except Exception as ex:                          # noqa: BLE001
            pg.undo()
            pg.app.status(f"讀不了 GDS：{ex}", "error")
            return None
        pg.changed()
        self.fill()
        pg.app.status(f"匯入 {nc} 個區塊、放了 {ni} 個（陣列也保留）", "ok")
        return nc, ni

    def flatten_all(self):
        pg = self.pg
        if not pg.d.get("insts"):
            pg.app.status("沒有放好的區塊", "info")
            return 0
        pg.snapshot("全部拆開")
        n = P.flatten_all(pg.d)
        pg.sel, pg.gs.items = None, []
        pg.changed()
        pg.fill_props()
        self.fill()
        pg.app.status(f"{n} 個區塊都拆開成一般的形狀（Ctrl+Z 復原）", "ok")
        return n

    def _picked(self):
        c = cell_by_id(self.pg, self.cid())
        if c is None:
            self.info.configure(text="還沒有區塊：先在畫布上選一些形狀 / 文字，按「＋ 用選的建立」" if not self.pg.d.get("cells")
                                else "選一個區塊")
            self.place_btn.state(["disabled"])
        else:
            self.info.configure(text=f"「{c['name']}」：{len(c.get('shapes', []))} 個形狀、{len(c.get('texts', []))} 段文字，"
                                     f"放了 {len(cell_uses(self.pg, c['id']))} 個")
            self.place_btn.state(["!disabled"])

    def create(self):
        c = make_cell(self.pg)
        if c is not None:
            self.fill()
            self.tree.selection_set(c["id"])
        return c

    def start_place(self):
        cid = self.cid()
        if cell_by_id(self.pg, cid) is None:
            self.pg.app.status("先在上面的表選一個區塊", "warn")
            return False
        pg = self.pg
        if pg.mode != "select":
            pg.cancel_mode()
        pg.start_mode("placeinst", cid)
        return True

    def place_typed(self):
        cid = self.cid()
        x, y, ang = (_num(self.vars[k].get()) for k in ("x", "y", "angle"))
        if cell_by_id(self.pg, cid) is None or x is None or y is None:
            self.pg.app.status("選一個區塊、打好 x / y（或按「⊕ 在畫布上點著放」）", "warn")
            return None
        inst = place_inst(self.pg, cid, x, y, ang or 0.0, bool(self.mirror_var.get()))
        self.pg.app.status("放好一個區塊（可以拖、轉、Ctrl+D 再放一個）", "ok")
        return inst

    def rename(self):
        c = cell_by_id(self.pg, self.cid())
        if c is None:
            return None
        from .flake_dialogs import AskText
        return AskText(self, "區塊改名", "新的名稱", c["name"], lambda v: rename_cell(self.pg, c["id"], v))

    def delete(self):
        cid = self.cid()
        return delete_cell(self.pg, cid) if cid else False

    def place_args(self):
        ang = _num(self.vars["angle"].get(), 0.0) or 0.0
        return ang, bool(self.mirror_var.get())

    def close(self):
        pg = self.pg
        if pg.mode == "placeinst":
            pg.cancel_mode()
        if getattr(pg, "_cell_dlg", None) is self:
            pg._cell_dlg = None
        try:
            self.destroy()
        except tk.TclError:
            pass


def open_cell_dialog(pg):
    d = getattr(pg, "_cell_dlg", None)
    if d is not None and d.winfo_exists():
        d.lift()
        d.fill()
        return d
    pg._cell_dlg = CellDialog(pg)
    return pg._cell_dlg


def place_click(pg, x, y):
    """「⊕ 在畫布上點著放」：點一下放一個（會吸附），可以一直放，Esc 結束。"""
    cid = pg.mode_arg
    if cell_by_id(pg, cid) is None:
        pg.cancel_mode()
        return None
    sx, sy, _ = pg.gs.snap(x, y, tol_px=10)
    d = getattr(pg, "_cell_dlg", None)
    ang, mir = d.place_args() if d is not None and d.winfo_exists() else (0.0, False)
    inst = place_inst(pg, cid, sx, sy, ang, mir, select=False)
    pg.app.status(f"放了一個（{sx:,.3f}, {sy:,.3f}）：繼續點可以再放，Esc 結束", "ok")
    return inst


def inst_ghost(pg, x, y):
    """放區塊時跟著游標的預覽。"""
    cid = pg.mode_arg
    if cell_by_id(pg, cid) is None:
        return None
    sx, sy, _ = pg.gs.snap(x, y, tol_px=10)
    d = getattr(pg, "_cell_dlg", None)
    ang, mir = d.place_args() if d is not None and d.winfo_exists() else (0.0, False)
    return [p for _, p in P.inst_parts(pg.d, {"cell": cid, "x": sx, "y": sy, "angle": ang, "mirror": mir})]
