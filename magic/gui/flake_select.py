"""Flake 頁的框選、整組移動、移到座標、照片微調 / 旋轉（v0.36，像 AutoCAD）。

  ‧ 「↖ 選取」時：點範本的形狀（marker、pad、引線…）也可以選、拖曳移動；在空白處按住拖一個框 = 框選：
    由左往右拉（藍色實線）= 整個在框裡的才選；由右往左拉（綠色虛線）= 碰到框的就選。Shift = 加選 / 取消。
    只選「圖層」表裡選的那幾層（都不選 = 全部看得到的圖層）；flake、電極、自己畫的多邊形、範本形狀都可以。
  ‧ 照片：在照片上點一下（沒有拖）= 選這張照片；拖曳、方向鍵 = 微調照片位置；「⟲ 旋轉照片…」繞左下角（或中心、
    自己點的點）轉幾度，先預覽再問要不要套用。
  ‧ 選好的一組：拖曳任何一個 = 整組一起動；方向鍵微調；Delete 刪（範本的形狀、照片不能刪，只能移）。
  ‧ 移到座標：「⌖ 移到座標」或在選取的東西上按右鍵 →
    先指定基準點（左鍵點，會吸附到附近的頂點 / 中心；右鍵 = 用選取的中心）→ 小視窗打目標座標 (x, y)
    （也可以直接在畫布上點目標、或勾「相對位移」打 dx, dy）→ 畫布上虛線預覽 → 問要不要套用。
範本的形狀移過的位移記在設計檔 d["template"]["moves"]（第幾個形狀 → [dx, dy]），匯出、對位、引線尖端都照移過的位置。
照片的微調改的是照片的對位（對位點的設計圖座標跟著動，重算對位也一樣），原本的對位記著，可以「↺ 照片回到對位的位置」。
"""
from __future__ import annotations

import copy
import math
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..layout import geom
from ..layout import project as P
from . import theme as T
from .widgets import ScrollFrame, WrapRow, fit_label, fit_window

KEY = "Flake"
SEL = "#f97316"
WINDOW = "#2563eb"
CROSS = "#16a34a"
GHOST = "#7c3aed"
NAMES = {"tpl": "範本形狀", "flake": "flake", "free": "多邊形", "array": "contact 組", "photo": "照片",
         "text": "文字", "inst": "區塊"}
SINGLE = ("flake", "free", "array", "text", "inst")
SNAP_MODES = ("rect", "poly", "path", "measure", "movebase", "movetarget", "rotpivot", "textpos", "placeinst", "cut")      # 頁面也可以單選的種類（v0.38：文字、區塊）


def segs_hit_box(pts, box, closed=True):
    """多邊形 / 折線有沒有一段穿過框（Liang–Barsky，一次算全部的邊）。"""
    p = np.asarray(pts, float).reshape(-1, 2)
    if len(p) < 2:
        return False
    if closed:
        a, b = p, np.roll(p, -1, axis=0)
    else:
        a, b = p[:-1], p[1:]
    x0, y0, x1, y1 = box
    d = b - a
    t0 = np.zeros(len(a))
    t1 = np.ones(len(a))
    ok = np.ones(len(a), bool)
    for pk, qk in ((-d[:, 0], a[:, 0] - x0), (d[:, 0], x1 - a[:, 0]), (-d[:, 1], a[:, 1] - y0), (d[:, 1], y1 - a[:, 1])):
        par = np.abs(pk) < 1e-15
        ok &= ~(par & (qk < 0))
        r = np.where(par, 0.0, qk / np.where(par, 1.0, pk))
        neg = (~par) & (pk < 0)
        pos = (~par) & (pk > 0)
        t0 = np.where(neg, np.maximum(t0, r), t0)
        t1 = np.where(pos, np.minimum(t1, r), t1)
    return bool(np.any(ok & (t0 <= t1)))


def in_box(pts, box, crossing=False, closed=True):
    """window（整個在框裡）或 crossing（碰到框：有頂點在裡面、邊穿過，或框整個在形狀裡）。"""
    p = np.asarray(pts, float).reshape(-1, 2)
    if not len(p):
        return False
    x0, y0, x1, y1 = box
    inside = (p[:, 0] >= x0) & (p[:, 0] <= x1) & (p[:, 1] >= y0) & (p[:, 1] <= y1)
    if not crossing:
        return bool(inside.all())
    if inside.any():
        return True
    bx0, by0 = p.min(axis=0)
    bx1, by1 = p.max(axis=0)
    if bx1 < x0 or bx0 > x1 or by1 < y0 or by0 > y1:
        return False
    if segs_hit_box(p, box, closed):
        return True
    return bool(closed and len(p) >= 3 and geom.inside(p, (x0 + x1) / 2, (y0 + y1) / 2))


def box_of(p0, p1):
    return (min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))


class GroupSelect:
    def __init__(self, page):
        self.pg = page
        self.items = []               # [("tpl", 第幾個形狀) / ("flake", id) / ("free", id) / ("array", id) / ("photo", id)]
        self.box = None               # 框選中：[(x0, y0), (x1, y1)]（按下、現在）
        self.drag = None              # 整組拖曳中：{"x0", "y0", "orig", "moved"}
        self.ghost = None             # 移到座標的預覽：(dx, dy)
        self.rot_ghost = None         # 旋轉照片的預覽：(度, (x, y))
        self.base = None              # 移到座標的基準點
        self.dlg = None               # 移到座標 / 旋轉 / 複製成陣列的小視窗
        self.array_ghost = None       # 複製成陣列的預覽：[(dx, dy)]
        self._moving = []
        self._shift = False
        self._click_photo = None      # 按下的地方是哪張照片（放開時沒拖 = 選它）
        self._tm = (None, {})

    # ------------------------------------------------------------------ 東西的形狀、圖層
    def tpl_items(self):
        """畫布上放好的範本形狀（可以選的）：{第幾個: (Shape, bbox)}；視野框、整片晶片那種大框不算。"""
        pg = self.pg
        if pg.tpl is None or not pg.show.get("template", True):
            return {}
        src = pg.placed()
        if self._tm[0] is src:
            return self._tm[1]
        W = float(pg.d["wafer"]["w"]) * float(pg.d["wafer"]["h"])
        hid = pg.hidden_layers() if hasattr(pg, "hidden_layers") else set()
        out = {}
        for s, b in src:
            i = s.meta.get("tpl_i")
            if i is None or s.tag != "template":
                continue
            if hid and (s.layer, s.datatype) in hid:            # v0.37：藏起來的圖層選不到
                continue
            if s.meta.get("absorbed"):                          # v0.55：被合併 / 組合吃掉的：選不到（看不到）
                continue
            if W > 0 and (b[2] - b[0]) * (b[3] - b[1]) >= 0.2 * W:
                continue
            out[i] = (s, b)
        self._tm = (src, out)
        return out

    def photo(self, pid):
        return next((ph for ph in self.pg.d.get("photos", []) if ph.get("id") == pid), None)

    def photo_rec(self, pid):
        return next((r for r in self.pg.canvas.photos if r.get("id") == pid and not r.get("raman_map")
                     and r.get("img") is not None and r.get("visible", True)), None)

    def photo_frame(self, pid):
        """照片在設計圖上的四個角（左上、右上、右下、左下；照片自己的方向）→ (4, 2) 或 None。"""
        r = self.photo_rec(pid)
        if r is None:
            return None
        w, h = r["img"].width, r["img"].height
        return r["aff"](np.array([(0, 0), (w, 0), (w, h), (0, h)], float))

    def photo_size(self, pid):
        r = self.photo_rec(pid)
        if r is None:
            return None
        f = float(r.get("scale", 1.0))
        return r["img"].width * f, r["img"].height * f

    def layer_of(self, item):
        pg = self.pg
        k, oid = item
        if k == "tpl":
            s = pg.tpl.shapes[oid] if pg.tpl is not None and 0 <= oid < len(pg.tpl.shapes) else None
            return (int(s.layer), int(s.datatype)) if s is not None else None
        if k == "flake":
            ly = (pg.flake(oid) or {}).get("layer") or [5, 0]
        elif k == "free":
            ly = (self._free(oid) or {}).get("layer") or [11, 11]
        elif k == "array":
            ly = (pg.array(oid) or {}).get("layer") or [11, 11]
        elif k == "text":
            ly = (self._text(oid) or {}).get("layer") or [11, 11]
        elif k == "inst":
            lys = self.inst_layers(oid)
            return min(lys) if lys else None
        else:
            return None
        return int(ly[0]), int(ly[1])

    def _free(self, oid):
        return next((g for g in self.pg.d["free"] if g["id"] == oid), None)

    def _text(self, oid):
        return next((t for t in self.pg.d.get("texts", []) if t["id"] == oid), None)

    def _inst(self, oid):
        return next((t for t in self.pg.d.get("insts", []) if t["id"] == oid), None)

    def inst_layers(self, oid):
        inst = self._inst(oid)
        return {(int(ly[0]), int(ly[1])) for ly, _ in P.inst_parts(self.pg.d, inst)} if inst else set()

    def polys(self, item, cache=None):
        """這個東西的多邊形（畫框、吸附、算範圍用）→ [(pts, closed)]。"""
        pg = self.pg
        k, oid = item
        if k == "tpl":
            hit = self.tpl_items().get(oid)
            return [(hit[0].pts, hit[0].closed)] if hit else []
        if k == "flake":
            f = pg.flake(oid)
            return [(np.asarray(f["pts"], float), True)] if f else []
        if k == "free":
            g = self._free(oid)
            return [(np.asarray(g["pts"], float), True)] if g else []
        if k == "text":
            t = self._text(oid)
            return [(p, True) for p in P.text_polys_of(t)] if t else []
        if k == "inst":
            inst = self._inst(oid)
            return [(p, True) for _, p in P.inst_parts(self.pg.d, inst)] if inst else []
        if k == "array":
            if cache is not None and "elec" in cache:
                es = cache["elec"]
            else:
                es = P.electrode_shapes(pg.d, pg.tips)
                if cache is not None:
                    cache["elec"] = es
            return [(s.pts, True) for s in es if s.tag == "electrode" and s.meta.get("array") == oid]
        if k == "photo":
            fr = self.photo_frame(oid)
            return [(fr, True)] if fr is not None else []
        return []

    def exists(self, item, cache=None):
        if item[0] == "photo":
            return self.photo(item[1]) is not None
        if item[0] == "text":
            return self._text(item[1]) is not None
        if item[0] == "inst":
            return self._inst(item[1]) is not None
        return bool(self.polys(item, cache))

    def bbox(self, items=None, cache=None):
        cache = {} if cache is None else cache
        bs = [geom.bbox(p) for it in (self.items if items is None else items) for p, _ in self.polys(it, cache) if len(p)]
        return geom.bbox_union(bs) if bs else None

    def layer_filter(self):
        """「圖層」表裡選的圖層（框選、點範本只選這些）；都沒選 = None（全部）。"""
        t = getattr(self.pg, "layer_tree", None)
        if t is None:
            return None
        out = set()
        for iid in t.selection():
            try:
                a, b = iid.split("/")
                out.add((int(a), int(b)))
            except ValueError:
                pass
        return out or None

    def _layer_ok(self, item, flt):
        hid = self.pg.hidden_layers() if hasattr(self.pg, "hidden_layers") else set()
        if item[0] == "inst":                            # 區塊：裡面有一層看得到、在篩選裡就算
            lys = self.inst_layers(item[1]) - hid
            return bool(lys) and (flt is None or bool(lys & flt))
        ly = self.layer_of(item)
        if ly is not None and ly in hid:
            return False
        return flt is None or ly in flt

    def photos_selected(self):
        return [self.photo(oid) for k, oid in self.items if k == "photo" and self.photo(oid) is not None]

    # ------------------------------------------------------------------ 找東西
    def hit_tpl(self, x, y):
        """點到哪個範本形狀（面積最小的優先）→ 第幾個 / None。"""
        tol = 5 / self.pg.canvas.s
        flt = self.layer_filter()
        best = None
        for i, (s, b) in self.tpl_items().items():
            if b[0] - tol > x or b[2] + tol < x or b[1] - tol > y or b[3] + tol < y:
                continue
            if flt is not None and (int(s.layer), int(s.datatype)) not in flt:
                continue
            pts = np.asarray(s.pts, float)
            hit = s.closed and len(pts) >= 3 and geom.inside(pts, x, y)
            if not hit and len(pts) >= 2:
                a, bb = (pts, np.roll(pts, -1, 0)) if s.closed else (pts[:-1], pts[1:])
                hit = float(geom.points_to_segments([[x, y]], a, bb)[0]) < tol
            if hit:
                area = (b[2] - b[0]) * (b[3] - b[1])
                if best is None or area < best[0]:
                    best = (area, i)
        return None if best is None else best[1]

    def hit_photo(self, x, y, only=None):
        """點到哪張照片（最上面的；only = 只看這些 id）→ id / None。"""
        if not self.pg.show.get("photo", True):
            return None
        for r in self.pg.canvas.photos[::-1]:
            if r.get("raman_map") or r.get("img") is None or not r.get("visible", True):
                continue
            if only is not None and r.get("id") not in only:
                continue
            fr = self.photo_frame(r.get("id"))
            if fr is not None and geom.inside(fr, x, y):
                return r.get("id")
        return None

    def find_in_box(self, box, crossing=False):
        """框裡的東西（照圖層表選的圖層、畫布上看得到的；照片不算，照片用點的）。"""
        pg = self.pg
        flt = self.layer_filter()
        x0, y0, x1, y1 = box
        out = []
        for i, (s, b) in sorted(self.tpl_items().items()):
            if flt is not None and (int(s.layer), int(s.datatype)) not in flt:
                continue
            if b[0] >= x0 and b[2] <= x1 and b[1] >= y0 and b[3] <= y1:
                out.append(("tpl", i))                     # 外框整個在裡面：兩種框都算
            elif crossing and not (b[2] < x0 or b[0] > x1 or b[3] < y0 or b[1] > y1) and in_box(s.pts, box, True, s.closed):
                out.append(("tpl", i))
        if pg.show.get("flake", True):
            for f in pg.d["flakes"]:
                it = ("flake", f["id"])
                if f.get("visible", True) and self._layer_ok(it, flt) and in_box(f["pts"], box, crossing):
                    out.append(it)
        if pg.show.get("electrode", True):
            for g in pg.d["free"]:
                it = ("free", g["id"])
                if self._layer_ok(it, flt) and in_box(g["pts"], box, crossing):
                    out.append(it)
            for t in pg.d.get("texts", []):                     # v0.38：文字（整段在框裡 / 碰到一筆）
                it = ("text", t["id"])
                ps = self.polys(it)
                if not ps or not self._layer_ok(it, flt):
                    continue
                hits = [in_box(p, box, crossing) for p, _ in ps]
                if any(hits) if crossing else all(hits):
                    out.append(it)
            for inst in pg.d.get("insts", []):                  # 區塊
                it = ("inst", inst["id"])
                ps = self.polys(it)
                if not ps or not self._layer_ok(it, flt):
                    continue
                hits = [in_box(p, box, crossing) for p, _ in ps]
                if any(hits) if crossing else all(hits):
                    out.append(it)
            cache = {}
            for a in pg.d["arrays"]:
                it = ("array", a["id"])
                ps = self.polys(it, cache)
                if not ps or not self._layer_ok(it, flt):
                    continue
                hits = [in_box(p, box, crossing) for p, _ in ps]
                if any(hits) if crossing else all(hits):
                    out.append(it)
        return out

    # ------------------------------------------------------------------ 滑鼠（頁面的 _click / _drag / _release 先問這裡）
    def dragging(self):
        return self.box is not None or self.drag is not None

    def press(self, e, x, y, obj, shift=False):
        """→ True = 這裡處理了（框選、整組拖曳、選範本形狀 / 照片）；False = 交給頁面原本的單選。"""
        pg = self.pg
        self._shift = shift
        self._click_photo = None
        if obj is not None:
            it = (obj[0], obj[1]) if obj[0] in SINGLE else None
            if it is not None and it in self.items and not shift:
                self._start_drag(x, y)
                return True
            if it is not None and shift and (self.items or pg.sel):
                self._absorb_single()
                self._toggle(it)
                self._changed_sel()
                return True
            self.items = []
            return False
        i = self.hit_tpl(x, y)
        if i is not None:
            it = ("tpl", i)
            if shift:
                self._absorb_single()
                self._toggle(it)
            elif it not in self.items:
                self.items = [it]
            self._changed_sel()
            if it in self.items:
                self._start_drag(x, y)
            return True
        sel_ph = [oid for k, oid in self.items if k == "photo"]
        top = self.hit_photo(x, y)                       # 滑鼠下面最上面那一張
        if sel_ph and not shift and top is not None and top in sel_ph:
            self._start_drag(x, y)                       # 在選好的照片上按：拖曳移動（整組一起）
            return True
        # v0.53：大張的低倍率照片選著時，點在上面那張小的（高倍率）= 改選小的（以前一直拖到大的，小的選不到）
        self._click_photo = top
        if not shift:                                    # 空白處：先取消選取，拖一個框 = 框選
            self.items = []
            if pg.sel is not None or pg.multi:
                pg.sel, pg.multi = None, []
                pg.fill_props()
        self.box = [(x, y), (x, y)]
        pg.canvas.redraw_soon()
        return True

    def _absorb_single(self):
        """頁面原本單選著一個 flake / 多邊形 / contact：Shift 加選時先把它放進這一組。"""
        pg = self.pg
        if not self.items and pg.sel and pg.sel[0] in SINGLE:
            self.items = [tuple(pg.sel)]

    def _changed_sel(self):
        pg = self.pg
        pg.sel, pg.multi = None, []
        pg.fill_props()
        pg.canvas.redraw_soon()

    def _toggle(self, it):
        if it in self.items:
            self.items.remove(it)
        else:
            self.items.append(it)

    def _start_drag(self, x, y):
        self.pg.snapshot()
        self.drag = {"x0": x, "y0": y, "orig": self.orig(), "moved": False}

    def drag_to(self, e, x, y):
        pg = self.pg
        if self.box is not None:
            self.box[1] = (x, y)
            pg.canvas.redraw_soon(20, light=True)             # v0.44：只重畫框（設計沒變）
            return
        dr = self.drag
        if dr is None:
            return
        dx, dy = x - dr["x0"], y - dr["y0"]
        if not dr["moved"] and math.hypot(dx, dy) * pg.canvas.s < 3:
            return
        if not dr["moved"] and hasattr(pg, "begin_fast_drag"):    # v0.44：拖曳中只重畫會動的
            pg.begin_fast_drag(list(self.items))
        dr["moved"] = True
        if getattr(pg, "grid", None) and pg.grid(snap=True):      # v0.37：格點：拖的距離是格點的倍數（v0.57：Alt = 不對齊）
            dx, dy = pg.grid_xy(dx, dy)
        elif (not getattr(pg, "_no_snap", False) and pg.st.get("guides", True)
              and not any(k == "photo" for k, _ in self.items)):
            # v0.43：智慧參考線（對齊別的東西的邊、中心）；拖照片不吸（照片要微調位置）
            from . import flake_more as FM
            if "bb0" not in dr:
                dr["bb0"] = self.bbox(self.items) if self.items else None
            if dr["bb0"] is not None:
                if "snap_o" not in dr:                            # v0.44：別的東西的範圍拖曳開始時算一次
                    dr["snap_o"] = FM.snap_others(pg, dr["bb0"])
                dx, dy, pg._guides = FM.smart_snap(pg, dr["bb0"], dx, dy, others=dr["snap_o"])
        self.apply(dr["orig"], dx, dy, final=False)
        pg.changed()

    def release(self, e, x, y):
        pg = self.pg
        if self.box is not None:
            (x0, y0), _ = self.box
            self.box = None
            crossing = x < x0                            # 由右往左 = 碰到就選（AutoCAD 的 crossing）
            if abs(x - x0) * pg.canvas.s < 4 and abs(y - y0) * pg.canvas.s < 4:
                ph = self._click_photo                   # 只是點一下：點在照片上 = 選這張照片
                if ph is not None:
                    if self._shift:
                        self._toggle(("photo", ph))
                    else:
                        self.items = [("photo", ph)]
                    self._changed_sel()
                    p = self.photo(ph)
                    pg.app.status(f"選了照片「{(p or {}).get('name', '')}」：拖曳、方向鍵微調位置；右邊可以旋轉", "info")
                else:
                    pg.canvas.redraw_soon()
                    if not self._shift:
                        pg.fill_props()
                return
            got = self.find_in_box(box_of((x0, y0), (x, y)), crossing)
            if self._shift:
                for it in got:
                    if it not in self.items:
                        self.items.append(it)
            else:
                self.items = got
            self._changed_sel()
            flt = self.layer_filter()
            where = "、".join(f"{a}/{b}" for a, b in sorted(flt)) if flt else "全部圖層"
            pg.app.status(f"框選（{'碰到就選' if crossing else '整個在框裡'}、{where}）：選了 {len(self.items)} 個", "info")
            return
        dr = self.drag
        self.drag = None
        pg._guides = None
        if hasattr(pg, "end_fast_drag"):
            pg.end_fast_drag()
        if dr is None:
            return
        if not dr["moved"]:
            if pg.undo_stack:
                pg.undo_stack.pop()                      # 沒有拖：不用記復原
            return
        self._after_move(dr["orig"])
        pg.changed()
        pg.fill_props()

    def clear(self):
        self.items = []
        self.box = None
        self.drag = None
        self.close_dialog()
        self.pg.canvas.redraw_soon()

    def reset(self):
        """換設計檔 / 換範本：清掉選取（範本形狀的編號、照片的 id 都不一樣了）。"""
        self.items = []
        self.box = None
        self.drag = None
        self._tm = (None, {})
        if self.dlg is not None:
            self.close_dialog()

    def select_photo(self, pid):
        """照片清單點一下：選這張照片（可以拖、旋轉）。"""
        if self.photo(pid) is None:
            return False
        self.items = [("photo", pid)]
        self._changed_sel()
        return True

    # ------------------------------------------------------------------ 移動
    def orig(self, items=None):
        pg = self.pg
        items = self.items if items is None else items
        moves = pg.d["template"].get("moves") or {}
        o = {"tpl": {}, "flake": {}, "free": {}, "arrays": [], "leads": {}, "photo": {}, "xy": {}}
        for k, oid in items:
            if k == "tpl":
                o["tpl"][oid] = list(moves.get(str(oid), [0.0, 0.0]))       # [dx, dy] 或 [dx, dy, 轉幾度]
            elif k == "flake" and pg.flake(oid):
                o["flake"][oid] = copy.deepcopy(pg.flake(oid)["pts"])
            elif k == "free" and self._free(oid):
                g = self._free(oid)
                o["free"][oid] = (copy.deepcopy(g["pts"]), copy.deepcopy(g["path"]["pts"]) if g.get("path") else None)
            elif k == "array" and pg.array(oid):
                a = pg.array(oid)
                o["arrays"].append((a["id"], a["cx"], a["cy"]))
            elif k == "photo" and self.photo(oid):
                ph = self.photo(oid)
                o["photo"][oid] = copy.deepcopy({kk: ph.get(kk) for kk in ("affine", "points", "place", "adjust")})
            elif k in ("text", "inst"):
                ob = self._text(oid) if k == "text" else self._inst(oid)
                if ob is not None:
                    o["xy"][(k, oid)] = (float(ob["x"]), float(ob["y"]))
        if o["arrays"]:
            o["leads"] = {kk: copy.deepcopy(v) for kk, v in pg.d["leads"].items()}
        return o

    def _restore_photo(self, ph, saved):
        for kk, v in saved.items():
            if v is None and kk in ("place", "adjust"):
                ph.pop(kk, None)
            else:
                ph[kk] = copy.deepcopy(v)

    def apply(self, o, dx, dy, final=True, T=None):
        """把一組東西從 o（orig）的位置移 (dx, dy)（照片可以給 T = 任意轉換）。"""
        pg = self.pg
        if o["tpl"]:
            moves = pg.d["template"].setdefault("moves", {})
            for i, mv in o["tpl"].items():
                v = [round(mv[0] + dx, 3), round(mv[1] + dy, 3)]
                if len(mv) > 2 and abs(float(mv[2])) > 1e-9:
                    v.append(mv[2])                            # 轉過的角度留著
                if abs(v[0]) < 5e-4 and abs(v[1]) < 5e-4 and len(v) == 2:
                    moves.pop(str(i), None)
                else:
                    moves[str(i)] = v
            pg._tpl_cache = None
            if final:
                pg._update_tips()                        # 範本移了：外圍引線尖端重算
        for fid, pts in o["flake"].items():
            f = pg.flake(fid)
            if f is not None:
                f["pts"] = geom.snap(np.asarray(pts, float) + (dx, dy)).tolist()
        for gid, (pts, cl) in o["free"].items():
            g = self._free(gid)
            if g is not None:
                g["pts"] = geom.snap(np.asarray(pts, float) + (dx, dy)).tolist()
                if cl is not None and g.get("path"):                  # 路徑的中心線一起動
                    g["path"]["pts"] = geom.snap(np.asarray(cl, float) + (dx, dy)).tolist()
        for (k, oid), (x0, y0) in o.get("xy", {}).items():       # v0.38：文字、區塊（記的是位置那一點）
            ob = self._text(oid) if k == "text" else self._inst(oid)
            if ob is not None:
                ob["x"], ob["y"] = round(x0 + dx, 4), round(y0 + dy, 4)
        if o["arrays"]:
            pg._apply_move(("array", o["arrays"][0][0]), {"arrays": o["arrays"], "leads": o["leads"]}, dx, dy)
        if o["photo"]:
            for pid, saved in o["photo"].items():
                ph = self.photo(pid)
                if ph is not None:
                    self._restore_photo(ph, saved)
                    P.transform_photo(ph, T if T is not None else P.shift(dx, dy))
            pg._sync_photos()
            if final:
                pg._fill_points()

    def _after_move(self, o):
        pg = self.pg
        if o["tpl"]:
            pg._update_tips()
        if o["photo"]:
            pg._fill_points()                            # 對位點的座標欄跟著更新（不然之後會被舊的欄位蓋回去）
            pg._fill_photos()

    def move_by(self, dx, dy, items=None):
        """整組（或 items）移 (dx, dy)，可以復原。"""
        items = list(self.items if items is None else items)
        if not items or (abs(dx) < 1e-9 and abs(dy) < 1e-9):
            return False
        pg = self.pg
        pg.snapshot()
        o = self.orig(items)
        self.apply(o, dx, dy)
        self._after_move(o)
        pg.changed()
        pg.fill_props()
        return True

    def nudge(self, dx, dy):
        return self.move_by(dx, dy)

    def rotate_items(self, deg, pivot, items=None):
        """選的東西（或 items）繞 pivot 逆時針轉 deg 度，可以復原：照片（對位跟著轉）、flake、多邊形、
        contact（中心繞 pivot、角度加上去，接出去的引線一起轉）、範本形狀（記在 moves 的第三個數）。"""
        pg = self.pg
        cache = {}
        items = [it for it in (self.items if items is None else items) if self.exists(it, cache)]
        if not items or abs(float(deg)) < 1e-9:
            return False
        pg.snapshot()
        R = P.rot_about(deg, pivot)
        moves = pg.d["template"].setdefault("moves", {})
        n_ph = n_tpl = 0
        for k, oid in items:
            if k == "photo":
                P.transform_photo(self.photo(oid), R)
                n_ph += 1
            elif k == "flake":
                f = pg.flake(oid)
                f["pts"] = geom.snap(R(np.asarray(f["pts"], float))).tolist()
            elif k == "free":
                g = self._free(oid)
                g["pts"] = geom.snap(R(np.asarray(g["pts"], float))).tolist()
                if g.get("path"):
                    g["path"]["pts"] = geom.snap(R(np.asarray(g["path"]["pts"], float))).tolist()
            elif k == "array":
                a = pg.array(oid)
                c = R(np.array([a["cx"], a["cy"]], float))
                a["cx"], a["cy"] = round(float(c[0]), 4), round(float(c[1]), 4)
                a["angle"] = round((float(a["angle"]) + float(deg)) % 360.0, 4)
                for key, ld in pg.d["leads"].items():
                    if key.rsplit(":", 1)[0] == oid and ld.get("pts"):
                        ld["pts"] = [[round(float(q[0]), 3), round(float(q[1]), 3)]
                                     for q in R(np.asarray(ld["pts"], float))]
            elif k in ("text", "inst"):
                ob = self._text(oid) if k == "text" else self._inst(oid)
                q = R(np.array([float(ob["x"]), float(ob["y"])], float))
                ob["x"], ob["y"] = round(float(q[0]), 4), round(float(q[1]), 4)
                ob["angle"] = round(((float(ob.get("angle", 0.0)) + float(deg)) + 180.0) % 360.0 - 180.0, 4)
            elif k == "tpl" and pg.tpl is not None:
                c0 = P.tpl_base_center(pg.d, pg.tpl, oid)
                moves[str(oid)] = P.rotate_move(moves.get(str(oid)), c0, deg, pivot)
                n_tpl += 1
        if n_tpl:
            pg._tpl_cache = None
            pg._update_tips()
        if n_ph:
            pg._sync_photos()
            pg._fill_points()
            pg._fill_photos()
        if any(k == "array" for k, _ in items):
            pg._fill_array_fields()
        pg.changed()
        pg.fill_props()
        return True

    def rotate_photos(self, deg, pivot):
        """（舊名字）只轉選的照片。"""
        return self.rotate_items(deg, pivot, [it for it in self.items if it[0] == "photo"])

    # ------------------------------------------------------------------ 複製成陣列（比 KLayout 的 Make Array 好用）
    def array_copies(self, n1, n2, p1, p2, deg):
        """每一份的位移：[(dx, dy)]（不含原本那一份）。p1、p2 = 中心距（µm），deg = 第一個方向的角度。"""
        t = math.radians(float(deg))
        u = np.array([math.cos(t), math.sin(t)])
        v = np.array([-math.sin(t), math.cos(t)])
        return [tuple(i * p1 * u + j * p2 * v) for j in range(int(n2)) for i in range(int(n1)) if i or j]

    @staticmethod
    def array_grades(n1, n2, dw, dl):
        """v0.42 漸變陣列：每一份比原本多寬 / 多長多少（照 array_copies 的順序；沿方向第 i 個 = i 倍）。"""
        return [(i * float(dw), i * float(dl)) for j in range(int(n2)) for i in range(int(n1)) if i or j]

    @staticmethod
    def grow_poly(pts, deg, dw, dl):
        """多邊形沿 deg 方向加寬 dw、垂直方向加長 dl（繞自己的中心）。"""
        t = math.radians(float(deg))
        u = np.array([math.cos(t), math.sin(t)])
        v = np.array([-math.sin(t), math.cos(t)])
        p = np.asarray(pts, float)
        c = (p.min(axis=0) + p.max(axis=0)) / 2
        a = p - c
        pu, pv = a @ u, a @ v
        w, h = float(np.ptp(pu)), float(np.ptp(pv))
        fu = max(0.01, (w + dw) / w) if w > 1e-9 else 1.0
        fv = max(0.01, (h + dl) / h) if h > 1e-9 else 1.0
        return c + np.outer(pu * fu, u) + np.outer(pv * fv, v)

    def copy_polys(self, it, cache=None):
        """複製成陣列時看的形狀：contact 只看 contact 本身（引線不複製），其他照原本的。"""
        if it[0] == "array":
            from ..layout import electrodes as E
            a = self.pg.array(it[1])
            return [(p, True) for p in E.contact_polys(a)] if a else []
        return self.polys(it, cache)

    def core_bbox(self, items=None):
        """範圍（contact 只算 contact 本身，不算接出去的引線）：翻轉、旋轉的中心用這個。"""
        cache = {}
        bs = [geom.bbox(p) for it in (self.items if items is None else items) for p, _ in self.copy_polys(it, cache)
              if len(p)]
        return geom.bbox_union(bs) if bs else None

    def size_along(self, deg, items=None):
        """選的東西沿著 deg 方向、和它垂直的方向各多寬（µm；間隔 = 中心距 − 寬度）。"""
        t = math.radians(float(deg))
        u = np.array([math.cos(t), math.sin(t)])
        v = np.array([-math.sin(t), math.cos(t)])
        cache = {}
        src = self.copyable(self.items if items is None else items)
        pts = [np.asarray(p, float) for it in src for p, _ in self.copy_polys(it, cache)]
        if not pts:
            return 0.0, 0.0
        a = np.vstack(pts)
        return float(np.ptp(a @ u)), float(np.ptp(a @ v))

    def copyable(self, items=None):
        cache = {}
        return [it for it in (self.items if items is None else items) if it[0] in ("array", "free", "tpl", "text", "inst")
                and self.exists(it, cache)]

    def make_copies(self, offsets, items=None, grades=None, deg=0.0):
        """把選的 contact、多邊形、範本形狀（變成同一層的多邊形）複製到每個位移；新的也一起選起來。→ 新的幾個。
        grades（v0.42 漸變陣列）：每一份 (多寬, 多長)；deg = 陣列方向。"""
        pg = self.pg
        src = self.copyable(items)
        if not src or not offsets:
            return 0
        if len(src) * len(offsets) > 5000:
            pg.app.status(f"太多了（{len(src) * len(offsets)} 個 > 5000）：請少一點", "warn")
            return 0
        from ..layout import electrodes as E
        pg.snapshot()
        new = []
        for n_off, (dx, dy) in enumerate(offsets):
            gw, gl = (grades[n_off] if grades and n_off < len(grades) else (0.0, 0.0))
            for k, oid in src:
                if k == "array":
                    a = copy.deepcopy(pg.array(oid))
                    a["id"] = E.new_id("a")
                    a["cx"], a["cy"] = round(a["cx"] + dx, 4), round(a["cy"] + dy, 4)
                    if gw or gl:                                   # 漸變：contact 的寬、長跟著加
                        a["w"] = round(max(0.01, float(a.get("w", 1.0)) + gw), 4)
                        a["L"] = round(max(0.01, float(a.get("L", 4.0)) + gl), 4)
                    pg.d["arrays"].append(a)
                    new.append(("array", a["id"]))
                elif k in ("text", "inst"):                       # v0.38：文字、區塊（區塊複製 = 再放一個，改區塊會跟著改）
                    ob = copy.deepcopy(self._text(oid) if k == "text" else self._inst(oid))
                    ob.pop("cell_src", None)
                    ob["id"] = E.new_id("t" if k == "text" else "i")
                    ob["x"], ob["y"] = round(ob["x"] + dx, 4), round(ob["y"] + dy, 4)
                    pg.d.setdefault("texts" if k == "text" else "insts", []).append(ob)
                    new.append((k, ob["id"]))
                else:
                    if k == "free":
                        g0 = self._free(oid)
                        pts, ly = np.asarray(g0["pts"], float), list(g0.get("layer") or [11, 11, "LC"])
                    else:
                        sh = self.tpl_items()[oid][0]
                        pts = np.asarray(sh.pts, float)
                        ly = [int(sh.layer), int(sh.datatype), sh.name or ""]
                    if gw or gl:
                        pts = self.grow_poly(pts, deg, gw, gl)
                    g = {"id": E.new_id("e"), "layer": ly, "pts": geom.snap(pts + (dx, dy)).tolist()}
                    pg.d["free"].append(g)
                    new.append(("free", g["id"]))
        self.items = list(self.items) + new
        pg.sel, pg.multi = None, []
        pg.changed()
        pg.fill_props()
        return len(new)

    def delete(self):
        """刪選的 flake、多邊形、contact、文字、區塊；v0.39：範本的形狀也可以刪（匯出時拿掉，畫面上變灰色虛線，
        選了按「↺ 範本回原位」加回來）。照片不能刪。"""
        pg = self.pg
        tpl = [oid for k, oid in self.items if k == "tpl"]
        dels = [it for it in self.items if it[0] not in ("tpl", "photo")]
        keep = sum(1 for k, _ in self.items if k == "photo")
        if not dels and not tpl:
            pg.app.status("照片不能用 Delete 刪（照片要拿掉請用左邊照片的「移除」）", "warn")
            return False
        pg.snapshot("刪除")
        if tpl:
            from . import flake_edit as FE
            FE.tpl_delete(pg, tpl)
        fl = {oid for k, oid in dels if k == "flake"}
        fr = {oid for k, oid in dels if k == "free"}
        ar = {oid for k, oid in dels if k == "array"}
        tx = {oid for k, oid in dels if k == "text"}
        ins = {oid for k, oid in dels if k == "inst"}
        pg.d["flakes"] = [f for f in pg.d["flakes"] if f["id"] not in fl]
        pg.d["free"] = [g for g in pg.d["free"] if g["id"] not in fr]
        if tx:
            pg.d["texts"] = [t for t in pg.d.get("texts", []) if t["id"] not in tx]
        if ins:
            pg.d["insts"] = [t for t in pg.d.get("insts", []) if t["id"] not in ins]
        if ar:
            pg.d["arrays"] = [a for a in pg.d["arrays"] if a["id"] not in ar]
            pg.d["leads"] = {kk: v for kk, v in pg.d["leads"].items() if kk.rsplit(":", 1)[0] not in ar}
        self.items = [it for it in self.items if it[0] == "photo"]
        pg._fill_flakes()
        pg.fill_props()
        pg.changed()
        pg.app.status(f"刪了 {len(dels) + len(tpl)} 個" +
                      (f"（{len(tpl)} 個範本形狀：匯出時拿掉，畫面上是灰色虛線，選了按「↺ 範本回原位」加回來）" if tpl else "") +
                      (f"（照片 {keep} 張不能刪，還選著）" if keep else ""), "ok")
        return True

    def reset_tpl(self):
        """選的範本形狀回到原本（範本檔裡）的位置。"""
        pg = self.pg
        moves = pg.d["template"].get("moves") or {}
        edits = pg.d["template"].get("edits") or {}
        idx = [str(oid) for k, oid in self.items if k == "tpl" and (str(oid) in moves or str(oid) in edits)]
        if not idx:
            pg.app.status("選的範本形狀本來就在原位、沒有刪掉或換層", "info")
            return False
        n_del = sum(1 for i in idx if (edits.get(i) or {}).get("del"))
        pg.snapshot("範本回原位")
        for i in idx:
            moves.pop(i, None)
            edits.pop(i, None)                                # v0.39：刪掉的加回來、換的圖層換回來
        pg._tpl_cache = None
        self._tm = (None, {})
        pg._update_tips()
        pg.changed()
        pg.fill_props()
        pg.app.status(f"已恢復 {len(idx)} 個範本形狀（回到原位" + (f"，刪掉的 {n_del} 個加回來" if n_del else "") +
                      "；Ctrl+Z 復原）", "ok")
        return True

    def reset_photos(self):
        """選的照片回到對位（沒對位：原本暫時放）的位置。"""
        pg = self.pg
        phs = [ph for ph in self.photos_selected() if P.photo_adjust(ph) is not None]
        if not phs:
            return False
        pg.snapshot()
        for ph in phs:
            P.reset_photo_adjust(ph)
        pg._sync_photos()
        pg._fill_points()
        pg._fill_photos()
        pg.changed()
        pg.fill_props()
        pg.app.status(f"{len(phs)} 張照片回到{'對位' if phs[0].get('affine') else '原本'}的位置", "ok")
        return True

    # ------------------------------------------------------------------ v0.37：複製 / 貼上 / 原地複製一份 / 全選 / 翻轉
    def copy(self):
        """Ctrl+C：選的 contact、自己畫的形狀、範本形狀（變成同一層的多邊形）記起來。→ 幾個。"""
        pg = self.pg
        items = self.copyable(self._take_single())
        if not items:
            pg.app.status("先選 contact、矩形、多邊形、文字、區塊或範本形狀（照片、flake 不能複製）", "warn")
            return 0
        clip = []
        for k, oid in items:
            if k == "array":
                clip.append(("array", copy.deepcopy(pg.array(oid))))
            elif k == "free":
                clip.append(("free", copy.deepcopy(self._free(oid))))
            elif k == "text":
                clip.append(("text", copy.deepcopy(self._text(oid))))
            elif k == "inst":
                clip.append(("inst", copy.deepcopy(self._inst(oid))))
            else:
                sh = self.tpl_items()[oid][0]
                clip.append(("free", {"layer": [int(sh.layer), int(sh.datatype), sh.name or ""],
                                      "pts": np.asarray(sh.pts, float).tolist(), "kind": "poly"}))
        b = self.bbox(items)
        pg.clip = {"items": clip, "ref": ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) if b else (0.0, 0.0)}
        pg.app.status(f"複製了 {len(clip)} 個（Ctrl+V 貼在滑鼠的地方、Ctrl+D 原地複製一份）", "ok")
        return len(clip)

    def paste(self, at=None, offset=None):
        """Ctrl+V：貼在 at（滑鼠的位置，對齊格點）；沒給就往右下偏一點。新的一起選著。→ 新的幾個。"""
        from ..layout import electrodes as E
        pg = self.pg
        clip = getattr(pg, "clip", None)
        if not clip or not clip["items"]:
            pg.app.status("還沒有複製東西（先選了按 Ctrl+C）", "warn")
            return 0
        rx, ry = clip["ref"]
        if offset is not None:
            dx, dy = offset
        elif at is not None:
            ax, ay = pg.grid_xy(*at) if pg.grid() else at
            dx, dy = ax - rx, ay - ry
        else:
            d = max(pg.grid() * 5, 5.0)
            dx, dy = d, -d
        pg.snapshot()
        new = []
        for k, data in clip["items"]:
            o = copy.deepcopy(data)
            if k == "array":
                o["id"] = E.new_id("a")
                o["cx"], o["cy"] = round(o["cx"] + dx, 4), round(o["cy"] + dy, 4)
                pg.d["arrays"].append(o)
                new.append(("array", o["id"]))
            elif k in ("text", "inst"):
                if k == "inst" and P.cell_by_id(pg.d, o.get("cell")) is None:
                    continue                                       # 區塊已經刪掉了
                o.pop("cell_src", None)
                o["id"] = E.new_id("t" if k == "text" else "i")
                o["x"], o["y"] = round(o["x"] + dx, 4), round(o["y"] + dy, 4)
                pg.d.setdefault("texts" if k == "text" else "insts", []).append(o)
                new.append((k, o["id"]))
            else:
                o.pop("cell_src", None)
                o["id"] = E.new_id("e")
                o["pts"] = geom.snap(np.asarray(o["pts"], float) + (dx, dy)).tolist()
                if o.get("path"):
                    o["path"]["pts"] = geom.snap(np.asarray(o["path"]["pts"], float) + (dx, dy)).tolist()
                pg.d["free"].append(o)
                new.append(("free", o["id"]))
        self.items = new
        pg.sel, pg.multi = None, []
        pg.changed()
        pg.fill_props()
        pg.app.status(f"貼上 {len(new)} 個（新的選著，可以拖、方向鍵微調；Ctrl+Z 復原）", "ok")
        return len(new)

    def duplicate(self):
        """Ctrl+D：原地複製一份（往右下偏一點，對齊格點）。"""
        if not self.copy():
            return 0
        d = max(self.pg.grid() * 5, 5.0) if self.pg.grid() else 5.0
        return self.paste(offset=(d, -d))

    def select_all(self):
        """Ctrl+A：看得到的 contact、自己畫的形狀、flake 全選（範本形狀用框選）。"""
        pg = self.pg
        flt = None
        items = []
        if pg.show.get("electrode", True):
            items += [("array", a["id"]) for a in pg.d["arrays"]]
            items += [("free", g["id"]) for g in pg.d["free"]]
            items += [("text", t["id"]) for t in pg.d.get("texts", [])]
            items += [("inst", t["id"]) for t in pg.d.get("insts", [])]
        if pg.show.get("flake", True):
            items += [("flake", f["id"]) for f in pg.d["flakes"] if f.get("visible", True)]
        self.items = [it for it in items if self._layer_ok(it, flt)]
        pg.sel, pg.multi = None, []
        pg.fill_props()
        pg.canvas.redraw_soon()
        pg.app.status(f"全選：{len(self.items)} 個（範本的 marker 要用框選）", "info")
        return len(self.items)

    def mirror_items(self, axis):
        """左右翻（axis = "x"）/ 上下翻（"y"），繞選的東西的中心：contact（連引線）、自己畫的形狀、flake。
        範本形狀、照片不翻（範本只記移動和旋轉；照片翻了對位就錯了）。"""
        from ..layout import electrodes as E
        from . import flake_shapes as FSH
        pg = self.pg
        items = [it for it in self._take_single() if it[0] in ("array", "free", "flake", "text", "inst") and self.exists(it)]
        skipped = len(self.items) - len(items)
        if not items:
            pg.app.status("選 contact、矩形、多邊形、文字、區塊或 flake 才能翻（範本形狀、照片不能翻）", "warn")
            return False
        b = self.core_bbox(items)
        c = (b[0] + b[2]) / 2 if axis == "x" else (b[1] + b[3]) / 2
        pg.snapshot()
        for k, oid in items:
            if k == "array":
                a = pg.array(oid)
                remap = E.mirror_array(a, axis, c)
                old = {kk: v for kk, v in pg.d["leads"].items() if kk.rsplit(":", 1)[0] == oid}
                for kk in old:
                    pg.d["leads"].pop(kk)
                for kk, ld in old.items():
                    i = int(kk.rsplit(":", 1)[1])
                    if ld.get("pts"):
                        ld["pts"] = FSH.mirror_pts(ld["pts"], axis, c)[::-1].round(3).tolist()   # 引線的順序不能反
                    pg.d["leads"][f"{oid}:{remap.get(i, i)}"] = ld
            elif k == "free":
                g = self._free(oid)
                g["pts"] = geom.snap(FSH.mirror_pts(g["pts"], axis, c)).tolist()
                if g.get("path"):
                    g["path"]["pts"] = geom.snap(FSH.mirror_pts(g["path"]["pts"], axis, c)[::-1]).tolist()
            elif k in ("text", "inst"):                    # 位置那一點翻過去；左右翻 = 角度變號、上下翻 = 180° − 角度，「翻」切換
                ob = self._text(oid) if k == "text" else self._inst(oid)
                if axis == "x":
                    ob["x"] = round(2 * c - float(ob["x"]), 4)
                    ang = -float(ob.get("angle", 0.0))
                else:
                    ob["y"] = round(2 * c - float(ob["y"]), 4)
                    ang = 180.0 - float(ob.get("angle", 0.0))
                ob["angle"] = round((ang + 180.0) % 360.0 - 180.0, 4)
                ob["mirror"] = not bool(ob.get("mirror"))
            else:
                f = pg.flake(oid)
                f["pts"] = geom.snap(FSH.mirror_pts(f["pts"], axis, c)).tolist()
        pg._fill_array_fields()
        pg.changed()
        pg.fill_props()
        pg.app.status(f"{'左右' if axis == 'x' else '上下'}翻了 {len(items)} 個" +
                      (f"（{skipped} 個範本形狀 / 照片不能翻，沒動）" if skipped else "") + "（Ctrl+Z 復原）", "ok")
        return True

    # ------------------------------------------------------------------ 吸附
    def snap_polys(self):
        """吸附用的形狀（看得到的）：[(點, 封閉?, 算中心?)] + 範圍陣列；設計改了（pg._rev）才重算。"""
        from ..layout import geom as G
        pg = self.pg
        hid = frozenset(pg.hidden_layers()) if hasattr(pg, "hidden_layers") else frozenset()
        show = tuple(sorted((k, bool(v)) for k, v in pg.show.items()))
        key = (getattr(pg, "_rev", 0), id(pg.placed()), hid, show)
        c = getattr(self, "_snap_cache", None)
        if c is not None and c[0] == key:
            return c[1], c[2]
        polys = []
        if pg.show.get("template", True):
            for s_, b in pg.placed():
                if s_.tag != "template" or (hid and (s_.layer, s_.datatype) in hid) or len(s_.pts) == 0:
                    continue
                small = max(b[2] - b[0], b[3] - b[1]) < 60
                polys.append((np.asarray(s_.pts, float), bool(s_.closed), small))
        if pg.show.get("flake", True):
            for f in pg.d["flakes"]:
                if f.get("visible", True) and not (hid and (int(f["layer"][0]), int(f["layer"][1])) in hid):
                    polys.append((np.asarray(f["pts"], float), True, False))
        if pg.show.get("electrode", True):
            for sh in P.electrode_shapes(pg.d, pg.tips):
                if sh.tag == "text" or (hid and (sh.layer, sh.datatype) in hid):
                    continue
                polys.append((np.asarray(sh.pts, float), True, sh.tag in ("free", "inst")))
            for t in pg.d.get("texts", []):                       # 文字：只吸它的位置那一點
                polys.append((np.array([[float(t["x"]), float(t["y"])]]), False, False))
        bbs = np.array([G.bbox(p) for p, _, _ in polys], float) if polys else np.zeros((0, 4))
        self._snap_cache = (key, polys, bbs)
        return polys, bbs

    def snap(self, x, y, tol_px=12, exclude_items=False):
        """吸附（v0.39）：最近的頂點 / 邊的中點 / 交點 / 中心 → 邊上 → 格點（按住 Alt = 不吸附，只對格點）。
        → (x, y, 有沒有吸到)；吸到什麼記在 self.mark（畫布上畫小記號）。
        exclude_items（v0.51）：不吸選著的東西自己（移到座標選目標時：要吸到「別的」形狀）。"""
        from ..layout import snapping as SN
        pg = self.pg
        self.mark = None
        if getattr(pg, "_no_snap", False):
            if getattr(pg, "grid", None) and pg.grid(snap=True):
                gx, gy = pg.grid_xy(x, y)
                self.mark = (gx, gy, "grid")
                return gx, gy, True
            return x, y, False
        tol = tol_px / pg.canvas.s
        polys, bbs = self.snap_polys()
        sel = []
        cache = {}
        for it in (self._moving or self.items) if exclude_items else self.items:
            for p, closed in self.polys(it, cache):
                if len(p):
                    sel.append((np.asarray(p, float), bool(closed), True))
        near = []
        if len(bbs):
            m = (bbs[:, 0] - tol <= x) & (bbs[:, 2] + tol >= x) & (bbs[:, 1] - tol <= y) & (bbs[:, 3] + tol >= y)
            near = [polys[i] for i in np.nonzero(m)[0][:400]]
        if exclude_items:                                 # 選著的（要移動的）自己不算
            mine = [q[0] for q in sel]
            near = [it for it in near if not any(len(it[0]) == len(q) and np.allclose(it[0], q, atol=1e-6) for q in mine)]
            sel = []
        hit = SN.find(sel + near, x, y, tol)
        if hit is not None:
            self.mark = hit
            return hit[0], hit[1], True
        if getattr(pg, "grid", None) and pg.grid(snap=True):     # v0.37：沒有吸到東西 → 對齊格點
            gx, gy = pg.grid_xy(x, y)
            self.mark = (gx, gy, "grid")
            return gx, gy, True
        return x, y, False

    # ------------------------------------------------------------------ 移到座標
    def targets(self):
        """移到座標要動的東西：框選的一組；沒有的話用頁面單選的 flake / 多邊形 / contact。"""
        if self.items:
            return list(self.items)
        s = self.pg.sel
        if s and s[0] in SINGLE:
            if s[0] == "array":
                ids = [a["id"] for a in self.pg.selected_arrays()] or [s[1]]
                return [("array", i) for i in ids]
            return [tuple(s)]
        return []

    def start_move_to(self):
        """「⌖ 移到座標」：先點基準點（左鍵；右鍵 = 用選取的中心）。"""
        pg = self.pg
        if not self.targets():
            pg.app.status("先選東西（點一下，或在空白處拖一個框框選）", "warn")
            return False
        self._moving = self.targets()
        if pg.mode != "select":
            pg.cancel_mode()
        pg.start_mode("movebase")
        return True

    def pick_base(self, x, y, use_center=False):
        """基準點：左鍵點的（吸附）或選取的中心 → 開「移到座標」小視窗（之後在畫布上點 = 目標）。"""
        pg = self.pg
        items = self._moving or self.targets()
        if not items:
            pg.cancel_mode()
            return None
        if self.items != items:
            self.items = list(items)
            pg.sel, pg.multi = None, []
            pg.fill_props()
        if use_center:
            b = self.bbox(items)
            if b is None:
                pg.cancel_mode()
                return None
            x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        else:
            x, y, _ = self.snap(x, y)
        self.base = (x, y)
        self.open_dialog(MoveToDialog)
        pg.mode = "movetarget"
        pg._update_mode_label()
        pg.canvas.redraw_soon()
        return self.base

    def pick_target(self, x, y):
        x, y, _ = self.snap(x, y, exclude_items=True)      # v0.51：目標吸到別的形狀（不吸自己）
        if isinstance(self.dlg, MoveToDialog) and self.dlg.winfo_exists():
            self.dlg.set_target(x, y)
        return x, y

    def open_dialog(self, cls):
        self.close_dialog(keep_mode=True)
        self.dlg = cls(self)
        return self.dlg

    def close_dialog(self, keep_mode=False):
        d, self.dlg = self.dlg, None
        self.ghost = None
        self.rot_ghost = None
        self.array_ghost = None
        self._moving = []
        try:
            if d is not None and d.winfo_exists():
                d.destroy()
        except tk.TclError:
            pass
        if not keep_mode and self.pg.mode in ("movebase", "movetarget", "rotpivot"):
            self.pg.cancel_mode()
        self.pg.canvas.redraw_soon()

    def preview(self, dx, dy):
        self.ghost = None if dx is None else (dx, dy)
        self.pg.canvas.redraw_soon(10)

    def apply_move_to(self, dx, dy):
        n = len(self.items)
        ok = self.move_by(dx, dy)
        self.close_dialog()
        if ok:
            self.pg.app.status(f"已移動 {n} 個：dx {dx:+.3f}、dy {dy:+.3f} µm（Ctrl+Z 復原）", "ok")
        return ok

    def context_menu(self, e, x, y):
        """右鍵選單（選了東西時）：移到座標（基準點 = 這裡 / 選取的中心）、旋轉照片、取消選取。"""
        pg = self.pg
        if not self.targets():
            return None
        m = tk.Menu(pg.canvas.cv, tearoff=False)
        # v0.40：常用的在上面、刪除（紅字）在最下面
        m.add_command(label="⧉ 複製一份（Ctrl+D）", command=self.duplicate)
        m.add_command(label="⌖ 移到座標…（基準點 = 這裡）", command=lambda: self._menu_base(x, y, False))
        m.add_command(label="⌖ 移到座標…（基準點 = 選取的中心）", command=lambda: self._menu_base(x, y, True))
        m.add_command(label="↦ 移動距離…（指定 dx, dy）", command=self.start_move_by)        # v0.53
        m.add_command(label="⧉ 複製這裡的座標（Ctrl+Shift+C）", command=pg.copy_coord)
        m.add_command(label="⟲ 旋轉…（指定角度）", command=self.start_rotate)
        m.add_command(label="⇋ 左右翻", command=lambda: self.mirror_items("x"))
        m.add_command(label="⇅ 上下翻", command=lambda: self.mirror_items("y"))
        if self.copyable() or self.targets():
            m.add_command(label="⊞ 複製成陣列…", command=self.start_array)
        from . import flake_extra as FX                    # v0.38：布林運算、區塊
        tg = self.targets()
        if sum(1 for k, _ in tg if k in ("free", "tpl")) >= 2:            # v0.53：範本形狀也可以合併 / 相減
            m.add_separator()
            m.add_command(label="⊕ 合併（同一層）", command=lambda: FX.boolean_op(pg, "union"))
            m.add_command(label="⊖ 相減（第一個選的 − 其他）", command=lambda: FX.boolean_op(pg, "subtract"))
            m.add_command(label="⊗ 取交集", command=lambda: FX.boolean_op(pg, "intersect"))
        if any(k in ("free", "text") for k, _ in tg):
            m.add_command(label="▣ 存成區塊", command=lambda: FX.make_cell(pg))
        if FX.linked_cell_of(pg, tg):
            m.add_command(label="✓ 存回區塊", command=lambda: FX.save_back(pg))
        from . import flake_edit as FE                     # v0.39
        FE.context_items(pg, m, tg)
        m.add_separator()
        m.add_command(label="取消選取（Esc）", command=lambda: (self.clear(), setattr(pg, "sel", None), pg.fill_props()))
        if any(k != "photo" for k, _ in tg):
            m.add_separator()
            m.add_command(label="⌫ 刪除（Delete）", foreground=T.ERROR, activeforeground=T.ERROR,
                          command=self._menu_delete)
        try:
            m.tk_popup(int(getattr(e, "x_root", 0)), int(getattr(e, "y_root", 0)))
        except tk.TclError:
            pass
        finally:
            try:
                m.grab_release()
            except tk.TclError:
                pass
        return m

    def _menu_delete(self):
        if not self.items:
            self._take_single()
        return self.delete()

    def _menu_base(self, x, y, center):
        self._moving = self.targets()
        if self.pg.mode != "select":
            self.pg.cancel_mode()
        self.pg.start_mode("movebase")
        return self.pick_base(x, y, use_center=center)

    # ------------------------------------------------------------------ 旋轉照片
    def _take_single(self):
        """頁面原本單選的 flake / 多邊形 / contact → 放進這一組（旋轉、複製成陣列都用這一組）。"""
        if not self.items:
            t = self.targets()
            if t:
                self.items = list(t)
                self.pg.sel, self.pg.multi = None, []
                self.pg.fill_props()
        return self.items

    def start_rotate(self):
        """「⟲ 旋轉…」：選的東西轉幾度（像 KLayout 的 Free rotation，但先預覽、可以選原點，精準到 0.1°）。"""
        pg = self.pg
        if not self._take_single():
            pg.app.status("先選東西（contact、多邊形、範本形狀、照片：點一下或框選）", "warn")
            return None
        if self.photos_selected() and not pg.show.get("photo", True):
            pg.show["photo"] = True
            pg.vis_vars["photo"].set(True)
            pg._sync_photos()
        if pg.mode != "select":
            pg.cancel_mode()
        dlg = self.open_dialog(RotateDialog)
        pg.mode = "rotpivot"
        pg._update_mode_label()
        return dlg

    def start_move_by(self):
        """「↦ 移動距離…」：選的東西移 dx, dy（像 KLayout 的 Edit → Selection → Move By）。v0.53"""
        pg = self.pg
        if not self._take_single():
            pg.app.status("先選東西（點一下，或在空白處拖一個框框選）", "warn")
            return None
        if pg.mode not in ("select", "move", "partial"):
            pg.cancel_mode()
        return self.open_dialog(MoveByDialog)

    def start_array(self):
        """「⊞ 複製成陣列…」：幾列 × 幾行、間隔或中心距、方向（比 KLayout 的 Make Array 直覺：不用自己算向量）。"""
        pg = self.pg
        self._take_single()
        if not self.copyable():
            pg.app.status("先選 contact、自己畫的多邊形或範本形狀（照片、flake 不能複製成陣列）", "warn")
            return None
        if pg.mode != "select":
            pg.cancel_mode()
        return self.open_dialog(ArrayDialog)

    def pivot_of(self, kind):
        """旋轉的原點：ll = 第一張選的照片的左下角；center = 選的東西的中心。"""
        if kind == "center":
            b = self.core_bbox()
            return None if b is None else ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        phs = [oid for k, oid in self.items if k == "photo"]
        fr = self.photo_frame(phs[0]) if phs else None
        return None if fr is None else (float(fr[3][0]), float(fr[3][1]))

    def rotate_preview(self, deg, pivot):
        self.rot_ghost = None if deg is None or pivot is None else (float(deg), tuple(pivot))
        self.pg.canvas.redraw_soon(10)

    # ------------------------------------------------------------------ 畫
    def draw(self, cv):
        cache = {}
        live = [it for it in self.items if self.exists(it, cache)]
        if len(live) != len(self.items):
            self.items = live                            # 復原 / 刪掉後不存在的東西拿掉
        many = len(self.items) > 1
        for n_it, it in enumerate(self.items, 1):
            ps = list(self.polys(it, cache))
            for p, closed in ps:                         # v0.49：白色外暈 + 粗藍線 + 淡藍網點（以前細橘線看不清楚）
                cv.highlight(p, closed=closed and len(p) >= 3, dash=(6, 3) if it[0] in ("tpl", "photo") else None,
                             fill=it[0] != "photo")
            if many and ps and len(self.items) <= 60:    # 選了好幾個：每個標號碼
                allp = np.vstack([np.asarray(p, float) for p, _ in ps if len(p)])
                bx = geom.bbox(allp)
                cv.badge((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, n_it)
            if it[0] == "photo":
                fr = self.photo_frame(it[1])
                if fr is not None:
                    cv.handle(fr[3][0], fr[3][1], r=4, fill=SEL, outline="#ffffff", shape="circle")
        if len(self.items) > 1:
            b = self.bbox(cache=cache)
            if b is not None:
                m = 4 / cv.s
                cv.poly([(b[0] - m, b[1] - m), (b[2] + m, b[1] - m), (b[2] + m, b[3] + m), (b[0] - m, b[3] + m)],
                        outline=cv.SEL_COLOR, width=1, dash=(2, 3))
                u, v = cv.w2s(b[0] - m, b[3] + m)          # 框的左上角寫「已選 N 個」
                cv.cv.create_text(u, v - 4, text=f"已選 {len(self.items)} 個", anchor="sw", fill=cv._ink(cv.SEL_COLOR),
                                  font=T.font_exact(9, "bold"))
        if self.box is not None:
            (x0, y0), (x1, y1) = self.box
            crossing = x1 < x0
            cv.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], outline=CROSS if crossing else WINDOW, width=2,
                    dash=(6, 3) if crossing else None)
        if self.ghost is not None:
            dx, dy = self.ghost
            for it in self.items:
                for p, closed in self.polys(it, cache):
                    cv.poly(np.asarray(p, float) + (dx, dy), outline=GHOST, width=1.5, dash=(5, 3),
                            closed=closed and len(p) >= 3)
            if self.base is not None:
                bx, by = self.base
                u0, v0 = cv.w2s(bx, by)
                u1, v1 = cv.w2s(bx + dx, by + dy)
                cv.cv.create_line(u0, v0, u1, v1, fill=GHOST, width=1.5, arrow="last", dash=(4, 2))
        if self.rot_ghost is not None:
            deg, pv = self.rot_ghost
            R = P.rot_about(deg, pv)
            for it in self.items:
                for p, closed in self.polys(it, cache):
                    if len(p):
                        cv.poly(R(np.asarray(p, float)), outline=GHOST, width=2 if it[0] == "photo" else 1.5,
                                dash=(5, 3), closed=closed and len(p) >= 3)
                if it[0] == "photo":
                    fr = self.photo_frame(it[1])
                    if fr is not None:
                        q = R(fr[3])
                        cv.handle(q[0], q[1], r=3, fill=GHOST, outline="#ffffff", shape="circle")
            cv.cross(pv[0], pv[1], r=8, color=GHOST, label="原點")
        ag = getattr(self, "array_ghost", None)
        if ag:
            src = [p for it in self.copyable() for p, _ in self.copy_polys(it, cache)]
            for k, (dx, dy) in enumerate(ag):
                if k >= 400:                                  # 太多份：只畫前 400 份（套用還是全部）
                    break
                for p in src:
                    cv.poly(np.asarray(p, float) + (dx, dy), outline=GHOST, width=1, dash=(4, 3))
        if self.base is not None and self.pg.mode == "movetarget":
            cv.cross(self.base[0], self.base[1], r=7, color=GHOST, label="基準點")
        mk = getattr(self, "mark", None)                       # v0.39：吸到什麼（頂點 / 中點 / 交點 / 邊上 / 格點）
        if mk is not None and self.pg.mode in SNAP_MODES:
            from ..layout.snapping import MARK
            u, v = cv.w2s(mk[0], mk[1])
            col = "#e11d48"
            k = mk[2]
            if k == "vertex":
                cv.cv.create_rectangle(u - 5, v - 5, u + 5, v + 5, outline=col, width=2)
            elif k == "mid":
                cv.cv.create_polygon(u, v - 6, u + 6, v + 5, u - 6, v + 5, outline=col, fill="", width=2)
            elif k == "cross":
                cv.cv.create_line(u - 5, v - 5, u + 5, v + 5, fill=col, width=2)
                cv.cv.create_line(u - 5, v + 5, u + 5, v - 5, fill=col, width=2)
            elif k == "center":
                cv.cv.create_oval(u - 5, v - 5, u + 5, v + 5, outline=col, width=2)
            elif k == "edge":
                cv.cv.create_line(u - 7, v, u + 7, v, fill=col, width=3)
            else:
                cv.cv.create_line(u - 4, v, u + 4, v, fill=col)
                cv.cv.create_line(u, v - 4, u, v + 4, fill=col)
            cv.cv.create_text(u + 9, v + 9, text=MARK.get(k, ""), fill=col, anchor="nw", font=T.font_exact(8, "bold"))

    # ------------------------------------------------------------------ 右邊的屬性欄
    def props(self, host):
        pg = self.pg
        cnt = {}
        for k, _ in self.items:
            cnt[k] = cnt.get(k, 0) + 1
        txt = f"選了 {len(self.items)} 個：" + "、".join(f"{NAMES[k]} {n}" for k, n in cnt.items())
        b = self.bbox()
        if b is not None:
            txt += (f"\n範圍 x {b[0]:,.3f} ～ {b[2]:,.3f}\n　　 y {b[1]:,.3f} ～ {b[3]:,.3f} µm"
                    f"\n中心 ({(b[0] + b[2]) / 2:,.3f}, {(b[1] + b[3]) / 2:,.3f})")
        moves = pg.d["template"].get("moves") or {}
        edits = pg.d["template"].get("edits") or {}
        n_mv = sum(1 for k, oid in self.items if k == "tpl" and (str(oid) in moves or str(oid) in edits))
        n_del = sum(1 for k, oid in self.items if k == "tpl" and (edits.get(str(oid)) or {}).get("del"))
        if n_mv:
            txt += f"\n其中 {n_mv} 個範本形狀改過（和範本檔不一樣）" + (f"，{n_del} 個刪掉了（匯出時拿掉）" if n_del else "")
        from . import flake_edit as FE                     # v0.39：總面積、周長（v0.40：多的在背景算）
        area_txt = ""
        if any(k != "photo" for k, _ in self.items):
            gen = self._area_gen = getattr(self, "_area_gen", 0) + 1

            def show_area(t, gen=gen):
                lab = getattr(self, "props_lab", None)
                if gen != self._area_gen or lab is None:
                    return
                try:
                    if lab.winfo_exists():
                        lab.configure(text=lab.cget("text").replace("總面積：計算中…", t))
                        fc = getattr(lab, "_fit_check", None)
                        if fc is not None and lab.winfo_ismapped():
                            fc()                       # v0.59：背景算好的總面積比較長 → 馬上換行（以前等下一輪，舊電腦會短暫被切掉）
                except tk.TclError:
                    pass
            area_txt = FE.area_summary_async(pg, self.items, show_area)
            if area_txt:
                txt += "\n" + area_txt
        phs = self.photos_selected()
        n_adj = 0
        for ph in phs:
            um, how = P.photo_um_px(ph, pg.d.get("photos", []))
            line = f"\n照片「{ph['name']}」：" + (f"{um:.3g} µm/pixel（{how}）" if um else "倍率未知") + \
                   ("" if ph.get("affine") else "，還沒對位")
            adj = P.photo_adjust(ph, self.photo_size(ph["id"]), pg._photo_origin())
            if adj:
                n_adj += 1
                line += f"\n　微調過：轉 {adj['deg']:+.3f}°、左下角移 ({adj['dx']:+,.3f}, {adj['dy']:+,.3f}) µm"
            fr = self.photo_frame(ph["id"])
            if fr is not None:
                line += f"\n　左下角 ({fr[3][0]:,.3f}, {fr[3][1]:,.3f})"
            txt += line
        from .widgets import prop_card                     # v0.40：分成幾張有標題的小卡片
        top = host
        c1 = prop_card(top, "摘要")
        self.props_lab = fit_label(tk.Label(c1, text=txt, bg=T.CARD, fg=T.TEXT, font=T.mono(9), anchor="w",
                                            justify="left"), 8)
        self.props_lab.pack(fill="x")
        c2 = prop_card(top, "編輯")
        r = WrapRow(c2, bg=T.CARD, padx=4)
        r.pack(fill="x")
        r.add(ttk.Button(r, text="⌖ 移到座標", style=f"{KEY}.Accent.TButton", command=self.start_move_to))
        r.add(ttk.Button(r, text="↦ 移動距離…", style=f"{KEY}.Small.TButton", command=self.start_move_by))   # v0.53
        r.add(ttk.Button(r, text="⟲ 旋轉…", style=f"{KEY}.Small.TButton", command=self.start_rotate))
        if any(k in ("array", "free", "flake", "text", "inst") for k, _ in self.items):
            r.add(ttk.Button(r, text="⇋ 左右翻", style=f"{KEY}.Small.TButton", command=lambda: self.mirror_items("x")))
            r.add(ttk.Button(r, text="⇅ 上下翻", style=f"{KEY}.Small.TButton", command=lambda: self.mirror_items("y")))
        if self.copyable():
            r.add(ttk.Button(r, text="⧉ 複製一份", style=f"{KEY}.Small.TButton", command=self.duplicate))
        if self.copyable():
            r.add(ttk.Button(r, text="⊞ 複製成陣列…", style=f"{KEY}.Small.TButton", command=self.start_array))
        from . import flake_extra as FX                    # v0.38：布林運算、區塊
        n_free = sum(1 for k, _ in self.items if k in ("free", "tpl"))      # v0.53：範本形狀也算
        if n_free >= 2:
            r.add(ttk.Button(r, text="⊕ 合併", style=f"{KEY}.Small.TButton", command=lambda: FX.boolean_op(pg, "union")))
            r.add(ttk.Button(r, text="⊖ 相減", style=f"{KEY}.Small.TButton",
                             command=lambda: FX.boolean_op(pg, "subtract")))
            r.add(ttk.Button(r, text="⊗ 取交集", style=f"{KEY}.Small.TButton",
                             command=lambda: FX.boolean_op(pg, "intersect")))
        if FX.linked_cell_of(pg, self.items):
            r.add(ttk.Button(r, text="✓ 存回區塊", style=f"{KEY}.Accent.TButton", command=lambda: FX.save_back(pg)))
        elif any(k in ("free", "text") for k, _ in self.items):
            r.add(ttk.Button(r, text="▣ 存成區塊", style=f"{KEY}.Small.TButton", command=lambda: FX.make_cell(pg)))
        FE.group_buttons(pg, r, self.items)                # v0.39：長大 / 縮小、圓角、放大縮小、拆開、轉成路徑、範本形狀…
        if n_adj:
            r.add(ttk.Button(r, text="↺ 照片回原位", style=f"{KEY}.Small.TButton", command=self.reset_photos))
        if n_mv:
            r.add(ttk.Button(r, text="↺ 範本回原位", style=f"{KEY}.Small.TButton", command=self.reset_tpl))
        r.add(ttk.Button(r, text="取消選取", style=f"{KEY}.Link.TButton",
                         command=lambda: (self.clear(), pg.fill_props())))
        if len([it for it in self.items if it[0] != "photo"]) >= 2 or \
                any(k in ("free", "text", "array", "flake", "tpl") for k, _ in self.items):
            FE.group_extras(pg, prop_card(top, "對齊與圖層"), self.items)    # v0.39：對齊 / 等距、換到哪一層
        if n_free >= 2:
            first = next(it for it in self.items if it[0] in ("free", "tpl"))
            ly = self.layer_of(first) or ("?", "?")
            pg._hint(host, f"布林運算用同一層的形狀（自己畫的、範本的都可以）；「相減」= 第一個選的（{ly[0]}/{ly[1]}）減掉其他的；"
                           "結果取代原本的形狀（範本的那個匯出時拿掉）。")
        pg._hint(host, "拖曳任何一個 = 整組一起動；方向鍵微調（Shift = 0.1 µm）；右鍵 = 移到座標；Ctrl+C / Ctrl+V / Ctrl+D "
                       "複製、貼上、原地複製一份；Delete 刪（範本的形狀、照片不能刪）；Esc 取消選取")


class _Dialog(tk.Toplevel):
    """移到座標 / 旋轉照片共用：視窗大小、按鈕列在最下面（不會被擠掉）、中間內容可以捲。"""

    def _frame(self, gs, title, w, h):
        pg = gs.pg
        self.gs, self.pg = gs, pg
        self.title(title)
        self.configure(bg=T.CARD, padx=12, pady=10)
        self.transient(pg.app.root)
        fit_window(self, T.px(w), T.px(h), T.px_min(300), T.px_min(240))
        self.minsize(T.px_min(300), T.px_min(240))
        bot = tk.Frame(self, bg=T.CARD)
        bot.pack(side="bottom", fill="x", pady=(8, 0))
        self.btns = WrapRow(bot, bg=T.CARD, padx=4)
        self.btns.pack(side="right")
        sf = ScrollFrame(self, bg=T.CARD)
        sf.pack(fill="both", expand=True)
        self.bind("<Return>", lambda e: self.apply())
        self.bind("<Escape>", lambda e: self.cancel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        return sf.body

    def _num(self, k):
        try:
            txt = str(self.vars[k].get())
        except (tk.TclError, KeyError):
            return None
        try:
            return float(txt.replace(",", "").strip())
        except ValueError:
            pass
        from ..layout import params as PR                     # v0.42：可以打公式、用設計的變數
        pg = getattr(getattr(self, "gs", None), "pg", None)
        return PR.num(txt, pg.var_values() if pg is not None and hasattr(pg, "var_values") else {})

    def apply(self):
        raise NotImplementedError

    def cancel(self):
        self.gs.close_dialog()
        self.pg.app.status("沒有改", "info")


class MoveToDialog(_Dialog):
    """移到座標（像 AutoCAD 的 MOVE）：基準點 → 目標點（打數字或在畫布上點），預覽，問要不要套用。"""

    def __init__(self, gs):
        super().__init__(gs.pg.app.root)
        body = self._frame(gs, "移到座標", 420, 340)
        a = T.accent(KEY)
        bx, by = gs.base
        self.head = fit_label(tk.Label(body, text=f"⌖ 把選的 {len(gs.items)} 個移到…", bg=T.CARD, fg=a["text"],
                                       font=T.font(11, "bold"), anchor="w", justify="left"), 6)
        self.head.pack(fill="x")
        self.ok_btn = self.btns.add(ttk.Button(self.btns, text="✓ 套用", style=f"{KEY}.Accent.TButton",
                                               command=self.apply))
        self.btns.add(ttk.Button(self.btns, text="取消", style=f"{KEY}.Ghost.TButton", command=self.cancel))
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x", pady=(6, 0))
        self.vars = {}
        self.entries = {}
        for r, (lab, kx, ky) in enumerate((("基準點", "bx", "by"), ("移到", "tx", "ty"))):
            tk.Label(g, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=2)
            for c, k in enumerate((kx, ky)):
                tk.Label(g, text="x" if c == 0 else "y", bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(
                    row=r, column=1 + 2 * c, padx=(8, 2))
                var = tk.StringVar(value=f"{(bx, by)[c]:.3f}")
                self.vars[k] = var
                ent = ttk.Entry(g, textvariable=var, width=10)
                ent.grid(row=r, column=2 + 2 * c, sticky="we")
                self.entries[k] = ent
        for k in self.vars:
            self.vars[k].trace_add("write", lambda *x: self.update_preview())
        g.columnconfigure(2, weight=1)
        g.columnconfigure(4, weight=1)
        self.rel = tk.BooleanVar(value=False)
        ttk.Checkbutton(body, text="相對位移（「移到」打的是 dx, dy）", variable=self.rel, style=f"{KEY}.TCheckbutton",
                        command=self._rel_changed).pack(anchor="w", pady=(6, 0))
        self.info = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 6)
        self.info.pack(fill="x", pady=(6, 0))
        fit_label(tk.Label(body, text="也可以直接在畫布上點目標（會吸附到頂點 / 中心）；畫布上紫色虛線是移過去的樣子。"
                                      "Enter = 套用、Esc = 取消", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w",
                           justify="left"), 6).pack(fill="x", pady=(2, 0))
        self.update_preview()
        self.after(50, self._focus_target)

    def _focus_target(self):
        try:
            if self.winfo_exists():
                self.entries["tx"].focus_set()
                self.entries["tx"].select_range(0, "end")
        except tk.TclError:
            pass

    def delta(self):
        bx, by, tx, ty = (self._num(k) for k in ("bx", "by", "tx", "ty"))
        if tx is None or ty is None:
            return None
        if self.rel.get():
            return tx, ty
        if bx is None or by is None:
            return None
        return tx - bx, ty - by

    def update_preview(self):
        d = self.delta()
        if d is None:
            self.info.configure(text="看不懂這些數字：請打數字（µm）", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
            self.gs.preview(None, None)
            return None
        bx, by = self._num("bx"), self._num("by")
        if bx is not None and by is not None:
            self.gs.base = (bx, by)
        n = len(self.gs.items)
        self.info.configure(text=f"位移 dx {d[0]:+,.3f}、dy {d[1]:+,.3f} µm（距離 {math.hypot(*d):,.3f} µm）\n"
                                 f"要把選的 {n} 個移過去嗎？按「✓ 套用」（可以 Ctrl+Z 復原）", fg=T.TEXT)
        self.ok_btn.state(["!disabled"] if (abs(d[0]) > 1e-9 or abs(d[1]) > 1e-9) else ["disabled"])
        self.gs.preview(*d)
        return d

    def _rel_changed(self):
        bx, by = self._num("bx") or 0.0, self._num("by") or 0.0
        tx, ty = self._num("tx"), self._num("ty")
        if tx is not None and ty is not None:              # 切換時換算，畫面上的目標不變
            sgn = -1.0 if self.rel.get() else 1.0
            self.vars["tx"].set(f"{tx + sgn * bx:.3f}")
            self.vars["ty"].set(f"{ty + sgn * by:.3f}")
        self.update_preview()

    def set_target(self, x, y):
        if self.rel.get():
            x, y = x - (self._num("bx") or 0.0), y - (self._num("by") or 0.0)
        self.vars["tx"].set(f"{x:.3f}")
        self.vars["ty"].set(f"{y:.3f}")

    def apply(self):
        d = self.delta()
        if d is None or (abs(d[0]) < 1e-9 and abs(d[1]) < 1e-9):
            return False
        return self.gs.apply_move_to(*d)


class MoveByDialog(_Dialog):  # 「↦ 移動距離…」
    """平移（像 KLayout 的 Move By）：打 dx、dy（µm，可以打公式），畫布上先預覽；
    「✓ 套用」= 移過去並關掉，「套用，繼續移」= 移過去、視窗留著（同樣的距離再移一次），「取消」不動。v0.53"""

    def __init__(self, gs):
        super().__init__(gs.pg.app.root)
        body = self._frame(gs, "移動距離", 400, 320)
        a = T.accent(KEY)
        self.head = fit_label(tk.Label(body, text=f"↦ 把選的 {len(gs.items)} 個移動指定距離", bg=T.CARD, fg=a["text"],
                                       font=T.font(11, "bold"), anchor="w", justify="left"), 6)
        self.head.pack(fill="x")
        self.ok_btn = self.btns.add(ttk.Button(self.btns, text="✓ 套用", style=f"{KEY}.Accent.TButton",
                                               command=self.apply))
        self.again_btn = self.btns.add(ttk.Button(self.btns, text="套用，繼續移", style=f"{KEY}.Small.TButton",
                                                  command=self.apply_again))
        self.btns.add(ttk.Button(self.btns, text="取消", style=f"{KEY}.Ghost.TButton", command=self.cancel))
        last = gs.pg.st.get("move_by") or [0.0, 0.0]
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x", pady=(6, 0))
        self.vars, self.entries = {}, {}
        for r, k in enumerate(("dx", "dy")):
            tk.Label(g, text=k, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=2)
            try:
                v0 = float(last[r])
            except (TypeError, ValueError, IndexError):
                v0 = 0.0
            self.vars[k] = tk.StringVar(value=f"{v0:g}")
            ent = ttk.Entry(g, textvariable=self.vars[k], width=12)
            ent.grid(row=r, column=1, sticky="we", padx=(8, 4))
            self.entries[k] = ent
            tk.Label(g, text="µm", bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(row=r, column=2, sticky="w")
            self.vars[k].trace_add("write", lambda *x: self.update_preview())
        g.columnconfigure(1, weight=1)
        self.info = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 6)
        self.info.pack(fill="x", pady=(6, 0))
        fit_label(tk.Label(body, text="往右 / 往上為正；可以打公式（例如 2*5、用設計的變數）。畫布上紫色虛線 = 移過去的樣子。"
                                      "Enter = 套用、Esc = 取消", bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w",
                           justify="left"), 6).pack(fill="x", pady=(2, 0))
        self.update_preview()
        self.after(50, self._focus)

    def _focus(self):
        try:
            if self.winfo_exists():
                self.entries["dx"].focus_set()
                self.entries["dx"].select_range(0, "end")
        except tk.TclError:
            pass

    def delta(self):
        dx, dy = self._num("dx"), self._num("dy")
        return None if dx is None or dy is None else (dx, dy)

    def update_preview(self):
        d = self.delta()
        if d is None:
            self.info.configure(text="看不懂這些數字：請打數字（µm）", fg=T.WARNING)
            for b in (self.ok_btn, self.again_btn):
                b.state(["disabled"])
            self.gs.preview(None, None)
            return None
        moving = abs(d[0]) > 1e-9 or abs(d[1]) > 1e-9
        self.info.configure(text=f"位移 dx {d[0]:+,.3f}、dy {d[1]:+,.3f} µm（距離 {math.hypot(*d):,.3f} µm）", fg=T.TEXT)
        for b in (self.ok_btn, self.again_btn):
            b.state(["!disabled"] if moving else ["disabled"])
        self.gs.preview(*d) if moving else self.gs.preview(None, None)
        return d

    def _do(self):
        d = self.delta()
        if d is None or (abs(d[0]) < 1e-9 and abs(d[1]) < 1e-9):
            return None
        n = len(self.gs.items)
        if not self.gs.move_by(*d):
            return None
        self.pg.st["move_by"] = [round(d[0], 6), round(d[1], 6)]
        self.pg.app.status(f"已移動 {n} 個：dx {d[0]:+,.3f}、dy {d[1]:+,.3f} µm（Ctrl+Z 復原）", "ok")
        return d

    def apply(self):
        d = self._do()
        if d is None:
            return False
        self.gs.ghost = None
        self.gs.close_dialog(keep_mode=True)
        self.pg.app.status(f"已移動 {len(self.gs.items)} 個：dx {d[0]:+,.3f}、dy {d[1]:+,.3f} µm（Ctrl+Z 復原）", "ok")
        return True

    def apply_again(self):
        d = self._do()
        if d is not None:
            self.update_preview()
        return d is not None

    def cancel(self):
        self.gs.close_dialog(keep_mode=True)
        self.pg.app.status("沒有移動", "info")


class RotateDialog(_Dialog):
    """旋轉（像 KLayout 的 Free rotation）：角度（逆時針為正，精準到 0.1°）、原點（選取的中心 / 照片左下角 / 在畫布上點），
    畫布上先預覽，再「✓ 套用」或「套用，繼續轉」（同一個角度再轉一次）。"""

    def __init__(self, gs):
        super().__init__(gs.pg.app.root)
        body = self._frame(gs, "旋轉", 430, 440)
        a = T.accent(KEY)
        cnt = {}
        for k, _ in gs.items:
            cnt[k] = cnt.get(k, 0) + 1
        phs = gs.photos_selected()
        what = (f"「{phs[0]['name']}」" if len(phs) == 1 and len(gs.items) == 1 else
                "、".join(f"{NAMES[k]} {n}" for k, n in cnt.items()))
        fit_label(tk.Label(body, text=f"⟲ 旋轉 {what}", bg=T.CARD, fg=a["text"], font=T.font(11, "bold"),
                           anchor="w", justify="left"), 6).pack(fill="x")
        self.ok_btn = self.btns.add(ttk.Button(self.btns, text="✓ 套用", style=f"{KEY}.Accent.TButton",
                                               command=self.apply))
        self.again_btn = self.btns.add(ttk.Button(self.btns, text="套用，繼續轉", style=f"{KEY}.Small.TButton",
                                                  command=self.apply_again))
        self.btns.add(ttk.Button(self.btns, text="取消", style=f"{KEY}.Ghost.TButton", command=self.cancel))
        self.vars = {}
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x", pady=(6, 0))
        tk.Label(g, text="角度", bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=0, column=0, sticky="w")
        self.vars["deg"] = tk.StringVar(value="0.0")
        self.deg_box = ttk.Spinbox(g, textvariable=self.vars["deg"], from_=-360, to=360, increment=0.1, width=9,
                                   format="%.1f")
        self.deg_box.grid(row=0, column=1, sticky="we", padx=(8, 4))
        fit_label(tk.Label(g, text="°（逆時針為正，可以打到 0.1°）", bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w",
                           justify="left"), 4).grid(row=0, column=2, sticky="we")
        g.columnconfigure(2, weight=1)
        qr = WrapRow(body, bg=T.CARD, padx=4)
        qr.pack(fill="x", pady=(4, 0))
        for t, v in (("⟲ +90°", 90.0), ("⟳ −90°", -90.0), ("+1°", 1.0), ("−1°", -1.0), ("+0.1°", 0.1), ("−0.1°", -0.1)):
            qr.add(ttk.Button(qr, text=t, style=f"{KEY}.Small.TButton", command=lambda v=v: self.add_deg(v)))
        tk.Label(body, text="原點", bg=T.CARD, fg=T.TEXT, font=T.font(10, "bold"), anchor="w").pack(fill="x", pady=(8, 0))
        piv = [("center", "選取的中心")]
        if phs:
            piv.append(("ll", "照片的左下角"))
        piv.append(("pick", "自己點（在畫布上點）"))
        self.kind = tk.StringVar(value="ll" if phs and len(phs) == len(gs.items) else "center")
        for k, t in piv:
            ttk.Radiobutton(body, text=t, value=k, variable=self.kind, style=f"{KEY}.TRadiobutton",
                            command=self._kind_changed).pack(anchor="w")
        pr = tk.Frame(body, bg=T.CARD)
        pr.pack(fill="x", pady=(2, 0))
        for c, k in enumerate(("px", "py")):
            tk.Label(pr, text="x" if c == 0 else "y", bg=T.CARD, fg=T.MUTED, font=T.font(9)).grid(
                row=0, column=2 * c, padx=(0 if c == 0 else 8, 2))
            self.vars[k] = tk.StringVar(value="")
            ttk.Entry(pr, textvariable=self.vars[k], width=11).grid(row=0, column=2 * c + 1, sticky="we")
        pr.columnconfigure(1, weight=1)
        pr.columnconfigure(3, weight=1)
        self.info = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 6)
        self.info.pack(fill="x", pady=(6, 0))
        fit_label(tk.Label(body, text="畫布上紫色虛線 = 轉過去的樣子；在畫布上點一下 = 原點改成那裡（會吸附到頂點 / 角）。"
                                      "contact 接出去的引線一起轉、照片的對位點跟著轉；Enter = 套用、Esc = 取消",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x", pady=(2, 0))
        self._kind_changed()
        for k in ("deg", "px", "py"):
            self.vars[k].trace_add("write", lambda *x: self.update_preview())
        self.update_preview()

    def add_deg(self, v):
        d = self._num("deg") or 0.0
        nv = round(d + v, 6)
        while nv > 360:
            nv -= 360
        while nv < -360:
            nv += 360
        self.vars["deg"].set(f"{nv:.1f}" if abs(nv * 10 - round(nv * 10)) < 1e-6 else f"{nv:g}")

    def _kind_changed(self):
        k = self.kind.get()
        if k == "pick":
            self.pg.app.status("在畫布上點旋轉的原點（會吸附到頂點 / 照片的角）", "info")
            return
        pv = self.gs.pivot_of(k)
        if pv is not None:
            self._set_pivot(pv)

    def _set_pivot(self, pv):
        self.vars["px"].set(f"{pv[0]:.3f}")
        self.vars["py"].set(f"{pv[1]:.3f}")

    def set_pivot(self, x, y):
        """畫布上點：原點改成那裡（吸附）。"""
        x, y, _ = self.gs.snap(x, y)
        self.kind.set("pick")
        self._set_pivot((x, y))
        return x, y

    def values(self):
        deg, px, py = self._num("deg"), self._num("px"), self._num("py")
        if deg is None or px is None or py is None:
            return None
        return deg, (px, py)

    def update_preview(self):
        v = self.values()
        if v is None:
            self.info.configure(text="看不懂這些數字：角度（°）、原點 x, y（µm）都要是數字", fg=T.WARNING)
            for b in (self.ok_btn, self.again_btn):
                b.state(["disabled"])
            self.gs.rotate_preview(None, None)
            return None
        deg, pv = v
        n = len(self.gs.items)
        self.info.configure(text=f"要把選的 {n} 個繞 ({pv[0]:,.3f}, {pv[1]:,.3f}) "
                                 f"{'逆' if deg >= 0 else '順'}時針轉 {abs(deg):g}° 嗎？\n按「✓ 套用」（可以 Ctrl+Z 復原）",
                            fg=T.TEXT)
        for b in (self.ok_btn, self.again_btn):
            b.state(["!disabled"] if abs(deg) > 1e-9 else ["disabled"])
        self.gs.rotate_preview(deg, pv)
        return v

    def _do(self):
        v = self.values()
        if v is None or abs(v[0]) < 1e-9:
            return None
        deg, pv = v
        n = len(self.gs.items)
        ok = self.gs.rotate_items(deg, pv)
        if ok:
            self.pg.app.status(f"{n} 個繞 ({pv[0]:,.3f}, {pv[1]:,.3f}) 轉了 {deg:+g}°（Ctrl+Z 復原）", "ok")
        return ok

    def apply(self):
        ok = self._do()
        if ok is None:
            return False
        self.gs.close_dialog()
        return ok

    def apply_again(self):
        """套用，視窗不關：再按一次 = 同一個角度再轉一次（像 KLayout 的 Apply）。原點是選取的中心時跟著更新。"""
        ok = self._do()
        if ok and self.kind.get() in ("center", "ll"):
            self._kind_changed()
        self.update_preview()
        return bool(ok)


PhotoRotateDialog = RotateDialog                  # 舊名字


class ArrayDialog(_Dialog):
    """複製成陣列：幾列 × 幾行、間隔（邊到邊）或中心距、方向角度；畫布上虛線預覽，套用後新的也選著（可以一起拖）。
    KLayout 的 Make Array 要自己算「column vector / row vector」（x, y），這裡直接打間隔和方向就好。"""

    def __init__(self, gs):
        super().__init__(gs.pg.app.root)
        body = self._frame(gs, "複製成陣列", 440, 470)
        a = T.accent(KEY)
        src = gs.copyable()
        st = gs.pg.st.get("copy_array") or {}
        fit_label(tk.Label(body, text=f"⊞ 把選的 {len(src)} 個複製成陣列", bg=T.CARD, fg=a["text"],
                           font=T.font(11, "bold"), anchor="w", justify="left"), 6).pack(fill="x")
        self.ok_btn = self.btns.add(ttk.Button(self.btns, text="✓ 套用", style=f"{KEY}.Accent.TButton",
                                               command=self.apply))
        self.btns.add(ttk.Button(self.btns, text="取消", style=f"{KEY}.Ghost.TButton", command=self.cancel))
        self.vars = {}
        g = tk.Frame(body, bg=T.CARD)
        g.pack(fill="x", pady=(6, 0))
        rows = (("n1", "沿方向幾個", str(st.get("n1", 4)), "個"), ("s1", "間隔", f"{st.get('s1', 2.0):g}", "µm"),
                ("n2", "垂直方向幾排", str(st.get("n2", 1)), "排"), ("s2", "排的間隔", f"{st.get('s2', 2.0):g}", "µm"),
                ("deg", "方向", f"{st.get('deg', 0.0):.1f}", "°（0 = 往右，逆時針為正）"),
                ("dw", "每個加寬（漸變）", f"{st.get('dw', 0.0):g}", "µm（沿方向；0 = 都一樣）"),
                ("dl", "每個加長（漸變）", f"{st.get('dl', 0.0):g}", "µm（垂直方向）"))
        for r, (k, lab, val, unit) in enumerate(rows):
            tk.Label(g, text=lab, bg=T.CARD, fg=T.TEXT, font=T.font(10)).grid(row=r, column=0, sticky="w", pady=2)
            self.vars[k] = tk.StringVar(value=val)
            if k in ("n1", "n2"):
                w = ttk.Spinbox(g, textvariable=self.vars[k], from_=1, to=200, increment=1, width=7)
            elif k == "deg":
                w = ttk.Spinbox(g, textvariable=self.vars[k], from_=-360, to=360, increment=0.1, width=7, format="%.1f")
            else:
                w = ttk.Entry(g, textvariable=self.vars[k], width=9)
            w.grid(row=r, column=1, sticky="we", padx=(8, 4))
            fit_label(tk.Label(g, text=unit, bg=T.CARD, fg=T.MUTED, font=T.font(9), anchor="w", justify="left"), 4).grid(
                row=r, column=2, sticky="we")
        g.columnconfigure(2, weight=1)
        self.mode = tk.StringVar(value=st.get("mode", "gap"))
        mr = WrapRow(body, bg=T.CARD, padx=4)
        mr.pack(fill="x", pady=(4, 0))
        mr.add(tk.Label(mr, text="間隔是", bg=T.CARD, fg=T.TEXT, font=T.font(9)))
        for val, t in (("gap", "邊到邊（空出來的寬度）"), ("pitch", "中心到中心")):
            mr.add(ttk.Radiobutton(mr, text=t, value=val, variable=self.mode, style=f"{KEY}.TRadiobutton",
                                   command=self.update_preview))
        self.info = fit_label(tk.Label(body, text="", bg=T.CARD, fg=T.TEXT, font=T.font(9), anchor="w",
                                       justify="left"), 6)
        self.info.pack(fill="x", pady=(6, 0))
        fit_label(tk.Label(body, text="原本那一個是第一個；畫布上紫色虛線是複製出來的位置。contact 複製成新的一組（引線不複製，"
                                      "之後再按建議路線），範本形狀複製成同一層的多邊形。套用後新的也一起選著，可以一起拖、移到座標。",
                           bg=T.CARD, fg=T.FAINT, font=T.font(8), anchor="w", justify="left"), 6).pack(fill="x", pady=(2, 0))
        for k in self.vars:
            self.vars[k].trace_add("write", lambda *x: self.update_preview())
        self.update_preview()

    def values(self):
        n1, n2, s1, s2, deg = (self._num(k) for k in ("n1", "n2", "s1", "s2", "deg"))
        if None in (n1, n2, s1, s2, deg) or n1 < 1 or n2 < 1 or n1 != int(n1) or n2 != int(n2):
            return None
        w1, w2 = self.gs.size_along(deg)
        gap = self.mode.get() == "gap"
        p1 = s1 + w1 if gap else s1
        p2 = s2 + w2 if gap else s2
        return int(n1), int(n2), p1, p2, deg

    def offsets(self):
        v = self.values()
        return None if v is None else self.gs.array_copies(*v)

    def update_preview(self):
        v = self.values()
        if v is None:
            self.info.configure(text="看不懂這些數字：個數要是 1 以上的整數，間隔、方向要是數字", fg=T.WARNING)
            self.ok_btn.state(["disabled"])
            self.gs.array_ghost = None
            self.pg.canvas.redraw_soon(10)
            return None
        n1, n2, p1, p2, deg = v
        offs = self.gs.array_copies(*v)
        n = len(offs) * len(self.gs.copyable())
        self.info.configure(text=f"{n1} × {n2} = {n1 * n2} 份（多 {len(offs)} 份、共新增 {n} 個）；"
                                 f"中心距 {p1:,.3f} / {p2:,.3f} µm\n要複製嗎？按「✓ 套用」（可以 Ctrl+Z 復原）",
                            fg=T.TEXT if n <= 5000 else T.WARNING)
        self.ok_btn.state(["!disabled"] if 0 < n <= 5000 else ["disabled"])
        self.gs.array_ghost = offs
        self.pg.canvas.redraw_soon(10)
        return v

    def apply(self):
        offs = self.offsets()
        if not offs:
            return False
        try:
            self.pg.st["copy_array"] = {"n1": int(self._num("n1")), "n2": int(self._num("n2")), "s1": self._num("s1"),
                                        "s2": self._num("s2"), "deg": self._num("deg"), "mode": self.mode.get()}
        except (TypeError, ValueError):
            pass
        v = self.values()
        dw, dl = self._num("dw") or 0.0, self._num("dl") or 0.0
        grades = self.gs.array_grades(v[0], v[1], dw, dl) if (dw or dl) else None
        try:
            self.pg.st["copy_array"].update(dw=dw, dl=dl)
        except (KeyError, AttributeError):
            pass
        n = self.gs.make_copies(offs, grades=grades, deg=v[4])
        self.gs.close_dialog()
        if n:
            self.pg.app.status(f"複製了 {n} 個（新的也選著，可以一起拖；Ctrl+Z 復原）", "ok")
        return bool(n)
