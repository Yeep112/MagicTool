"""Flake 定位的設計檔（存成 JSON，放在樣品資料夾的 flake_design/ 底下）與匯出（DXF + GDS + CSV）。

流程：
  1. 版圖：晶片外框（破片尺寸）＋ marker 範本（從 marker_A 之類的設計檔取 1/1），範本中心放到樣品的位置
  2. 對位：OM 照片點三個點、輸入設計圖座標 → 仿射轉換
  3. 描 flake：目標 flake、上下層（hBN…）、外面的其他 flake（繞線要避開）
  4. 電極：contact 陣列 → 建議路線 → U 形接到外圍引線
  5. 匯出：整張設計圖 DXF（R12，像 marker_A）+ GDS（1 nm），flake 輪廓 CSV（Engauge 格式，樣品頁的俯視圖用）
"""
from __future__ import annotations

import copy
import csv
import datetime as _dt
import json
import math
import os
import re

import numpy as np

from . import dxf, electrodes as E, gds, geom
from .affine import Affine
from .layers import LayerTable
from .shapes import Shape

VERSION = 1
FOLDER = "flake_design"
EXT = ".flake.json"


def now():
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def new_design(name="flake 設計"):
    return {
        "version": VERSION, "name": name, "sample": "", "created": now(), "modified": now(),
        "wafer": {"w": 10000.0, "h": 10000.0},
        "template": {"path": "", "layers": [[1, 1]], "center": None, "auto_center": None, "pos": None,
                     "include_field": True, "moves": {}},   # moves：範本裡個別移過的形狀（第幾個 → [dx, dy]，v0.36）
        "stage": {"corner": [0.0, 0.0], "sample": [0.0, 0.0], "unit": "µm", "flip_x": False, "flip_y": False,
                  "swap": False, "text": ""},
        "photos": [],                      # OM 照片（各自三點對位；低倍率的可以拿來找外面的 flake）
        "flakes": [],
        "arrays": [],
        "leads": {},
        "free": [],                        # 自己畫的多邊形（電極層等）
        "raman_maps": [],                  # 疊上來的 Raman 分布圖（數值、放在哪裡；magic/gui/flake_raman_ui.py）
        "texts": [],                       # v0.38 文字（匯出成多邊形）：{id, layer, text, x, y, h, stroke, angle, anchor, mirror}
        "cells": [],                       # v0.38 區塊（重複使用的一組圖形）：{id, name, shapes: [{layer, pts, kind}], texts: […]}
        "insts": [],                       # v0.38 放好的區塊：{id, cell, x, y, angle, mirror}
        "rulers": [],                      # v0.38 留在畫面上的尺規：[[x1, y1], [x2, y2]]
        "views": [],                       # v0.38 視角書籤：{name, box: [x0, y0, x1, y1]}
        "vars": {},                        # v0.42 變數表：{名稱: 公式}（欄位可以用；改了用參數做的形狀跟著變）
        "taper": dict(E.DEFAULT_TAPER),
        "landing": dict(E.DEFAULT_LANDING),
        "route": {},
        "layers": None,
        "notes": "",
    }


def normalize(d):
    base = new_design()
    for k, v in base.items():
        if k not in d:
            d[k] = copy.deepcopy(v)
        elif isinstance(v, dict):
            for kk, vv in v.items():
                d[k].setdefault(kk, copy.deepcopy(vv))
    for a in d.get("arrays", []):
        for k, v in E.make_array().items():
            a.setdefault(k, v if k != "id" else E.new_id("a"))
    for r in d.get("raman_maps", []):                     # tuple：復原用的 deepcopy 不會整份複製（mapping 可能有幾萬點）
        r["val"] = tuple(r.get("val") or ())
    for f in d.get("flakes", []):
        f.setdefault("id", E.new_id("f"))
        f.setdefault("role", "stack")
        f.setdefault("visible", True)
    return d


def save(d, path):
    d = dict(d)
    d["modified"] = now()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_jsonable(d), f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


def load(path):
    with open(path, encoding="utf-8") as f:
        return normalize(json.load(f))


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    return o


def design_dir(sample_dir):
    return os.path.join(sample_dir, FOLDER)


def find_designs(sample_dir):
    d = design_dir(sample_dir)
    if not os.path.isdir(d):
        return []
    return sorted((os.path.join(d, n) for n in os.listdir(d) if n.endswith(EXT)), key=os.path.getmtime, reverse=True)


# ---------------------------------------------------------------------------
# 範本
# ---------------------------------------------------------------------------
class Template:
    """一個設計檔（例如 marker_A.dxf）：全部形狀、圖層、500 µm 視野框中心、外圍引線尖端。"""

    def __init__(self, path):
        self.path = path
        ext = os.path.splitext(path)[1].lower()
        if ext == ".dxf":
            self.shapes, self.layers = dxf.read(path)
        elif ext in (".gds", ".gds2", ".gdsii"):
            self.shapes, self.layers, _ = gds.read(path)
        else:
            raise ValueError("範本請用 DXF 或 GDS 檔")
        self.field = find_field(self.shapes)
        self.wafer = find_wafer(self.shapes)

    @property
    def auto_center(self):
        if self.field is not None:
            return [float(v) for v in geom.centroid(self.field)]
        sel = [s for s in self.shapes if (s.layer, s.datatype) == (1, 1)]
        if sel:
            b = geom.bbox_union([geom.bbox(s.pts) for s in sel])
            return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]
        return [0.0, 0.0]

    def pick(self, layers=((1, 1),)):
        keys = {tuple(int(v) for v in k[:2]) for k in layers}
        return [s for s in self.shapes if (s.layer, s.datatype) in keys]


def find_field(shapes, size=500.0, tol=1.0):
    """0/0 圖層上 500 × 500 µm 的正方形（視野框）。"""
    best = None
    for s in shapes:
        if s.layer != 0 or len(s.pts) != 4:
            continue
        w, h = np.ptp(s.pts, axis=0)
        if abs(w - size) <= tol and abs(h - size) <= tol:
            best = s.pts
    if best is None:                              # 沒有剛好 500 的：0/0 上第二大的正方形
        sq = [s for s in shapes if s.layer == 0 and len(s.pts) == 4]
        sq.sort(key=lambda s: -float(np.prod(np.ptp(s.pts, axis=0))))
        if len(sq) >= 2:
            best = sq[1].pts
    return best


def find_wafer(shapes):
    sq = [s for s in shapes if s.layer == 0 and len(s.pts) == 4]
    if not sq:
        return None
    s = max(sq, key=lambda s: float(np.prod(np.ptp(s.pts, axis=0))))
    return s.pts


def template_center(d, tpl=None):
    t = d["template"]
    return t.get("center") or t.get("auto_center") or (tpl.auto_center if tpl is not None else None) or [0.0, 0.0]


def template_offset(d, tpl=None):
    """範本要平移多少（範本中心 → 樣品位置）。"""
    t = d["template"]
    c = template_center(d, tpl)
    pos = t.get("pos")
    if pos is None:
        return np.zeros(2)
    return np.array([float(pos[0]) - float(c[0]), float(pos[1]) - float(c[1])])


def design_to_template(d, tpl, x, y):
    """v0.59：設計圖（放好的範本）上的一點 → 範本檔自己的座標（減掉範本的平移）。"""
    off = template_offset(d, tpl)
    return float(x) - float(off[0]), float(y) - float(off[1])


def center_in_box(shapes, box):
    """v0.59：框裡（整個在框裡）的形狀合起來的外框中心 → (x, y)；框裡沒有形狀 → None。
    例：框住中間的 marker 陣列 → 陣列的正中心（不管框畫得歪不歪）。"""
    x0, y0, x1, y1 = (min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3]))
    bbs = []
    for s in shapes:
        if not len(s.pts):
            continue
        b = geom.bbox(s.pts)
        if b[0] >= x0 and b[1] >= y0 and b[2] <= x1 and b[3] <= y1:
            bbs.append(b)
    if not bbs:
        return None
    u = geom.bbox_union(bbs)
    return (u[0] + u[2]) / 2.0, (u[1] + u[3]) / 2.0


def placed_template(d, tpl, include_deleted=False):
    """放好位置的範本形狀（平移後）。

    v0.39：d["template"]["edits"] = {"第幾個": {"del": True} / {"layer": [ly, dt, 名稱]}}：刪掉的匯出時拿掉
    （include_deleted=True 時還是給，meta["deleted"] = True：畫面上畫灰色虛線、可以選了加回來；對位、外圍引線照樣用，
    因為晶片上真的有）；換了圖層的照新的圖層。範本檔本身不改。"""
    if tpl is None:
        return []
    off = template_offset(d, tpl)
    keys = {tuple(int(v) for v in k[:2]) for k in d["template"].get("layers") or [[1, 1]]}
    moves = d["template"].get("moves") or {}
    edits = d["template"].get("edits") or {}
    out = []
    for i, s in enumerate(tpl.shapes):
        if (s.layer, s.datatype) not in keys:
            continue
        ed = edits.get(str(i)) or {}
        if ed.get("del") and not include_deleted:
            continue
        mv = moves.get(str(i))
        pts = s.pts + off
        if mv:                                       # [dx, dy] 或 [dx, dy, 轉幾度]（繞這個形狀原本的中心）
            if len(mv) > 2 and mv[2]:
                pts = geom.rotate(pts, float(mv[2]), center=shape_center(pts, s.closed))
            pts = pts + np.asarray(mv[:2], float)
        meta = dict(s.meta, tpl_i=i)
        kw = {}
        if ed.get("del"):
            meta["deleted"] = True
            if ed.get("absorbed"):                   # v0.55：被合併 / 組合吃掉的：畫面上不畫虛線、選不到
                meta["absorbed"] = True
        ly = ed.get("layer")
        if ly:
            kw = dict(layer=int(ly[0]), datatype=int(ly[1]), name=ly[2] if len(ly) > 2 else "")
        out.append(s.copy(pts=geom.snap(pts), tag="template", meta=meta, **kw))
    if d["template"].get("include_field", True) and tpl.field is not None:
        out.append(Shape(0, 0, geom.snap(tpl.field + off), "0", tag="field"))
    return out


def shape_center(pts, closed=True):
    """形狀的中心（封閉：面積中心；線或面積是 0：點的平均）。"""
    p = np.asarray(pts, float).reshape(-1, 2)
    if closed and len(p) >= 3 and abs(geom.area(p)) > 1e-12:
        return tuple(float(v) for v in geom.centroid(p))
    return tuple(float(v) for v in p.mean(axis=0)) if len(p) else (0.0, 0.0)


def tpl_base_center(d, tpl, i):
    """第 i 個範本形狀「沒有移過」時放在設計圖上的中心。"""
    s = tpl.shapes[i]
    return shape_center(s.pts + template_offset(d, tpl), s.closed)


def rotate_move(mv, c0, deg, pivot):
    """範本形狀原本的位移 mv（[dx, dy(, 度)]）、原本的中心 c0，再繞 pivot 轉 deg 度 → 新的 [dx, dy, 度]。"""
    mv = list(mv or [0.0, 0.0])
    th = float(mv[2]) if len(mv) > 2 else 0.0
    c = np.asarray(c0, float) + np.asarray(mv[:2], float)
    c1 = rot_about(deg, pivot)(c)
    d = c1 - np.asarray(c0, float)
    t = (th + float(deg) + 180.0) % 360.0 - 180.0
    return [round(float(d[0]), 4), round(float(d[1]), 4), round(t, 4)]


def placed_tips(d, tpl):
    if tpl is None:
        return []
    shapes = placed_template(d, tpl, include_deleted=True)          # 刪掉的 pad 晶片上還是有：外圍引線照樣接
    c = np.array(template_center(d, tpl)) + template_offset(d, tpl)
    return E.find_tips(shapes, c)


def wafer_shape(d):
    w, h = float(d["wafer"]["w"]), float(d["wafer"]["h"])
    return Shape(0, 0, [(0, 0), (0, h), (w, h), (w, 0)], "0", tag="wafer")


# ---------------------------------------------------------------------------
# 對位
# ---------------------------------------------------------------------------
def new_photo(path, name=""):
    return {"id": E.new_id("p"), "name": name or os.path.splitext(os.path.basename(path))[0], "path": path,
            "points": [{"px": None, "um": None} for _ in range(4)], "affine": None, "scalebar": None,
            "visible": True, "alpha": 1.0, "size": None}


def photo_affine(ph):
    if ph.get("affine"):
        return Affine(ph["affine"])
    return None


def solve_photo(ph):
    """前三個點（都填好）→ 仿射轉換；第四個點是檢查用的。"""
    pts = [p for p in ph.get("points", [])[:3] if p.get("px") is not None and p.get("um") is not None]
    if len(pts) < 3:
        return None
    aff = Affine.solve([p["px"] for p in pts], [p["um"] for p in pts])
    ph["affine"] = aff.to_list()
    return aff


# ---- v0.36：照片微調（平移、旋轉）、倍率
def rot_about(deg, pivot=(0.0, 0.0)):
    """繞 pivot 逆時針轉 deg 度（設計圖座標，y 向上）。"""
    t = math.radians(float(deg))
    c, s = math.cos(t), math.sin(t)
    px, py = float(pivot[0]), float(pivot[1])
    return Affine([[c, -s, px - c * px + s * py], [s, c, py - s * px - c * py]])


def shift(dx, dy):
    return Affine([[1.0, 0.0, float(dx)], [0.0, 1.0, float(dy)]])


def photo_place(ph):
    """沒對位的照片暫時放的位置再多套的移動 / 旋轉（設計圖座標）；沒有 = None。"""
    pl = ph.get("place")
    return Affine(pl) if pl else None


def _adjust_valid(ph):
    adj = ph.get("adjust")
    if not adj or not ph.get("affine") or not adj.get("to"):
        return None
    if not np.allclose(np.asarray(adj["to"], float), np.asarray(ph["affine"], float), atol=1e-6):
        return None                                   # 之後又重新對位過了：舊的微調紀錄不算
    return adj


def transform_photo(ph, T):
    """照片整張移動 / 旋轉（T：設計圖座標的轉換）。已對位：改對位、對位點的設計圖座標跟著動（重算對位也一樣）、
    記住原本的對位（可以回去）；沒對位：只改暫時放的位置。"""
    T = T if isinstance(T, Affine) else Affine(T)
    if ph.get("affine"):
        adj = _adjust_valid(ph)
        if adj is None:
            adj = {"from": [list(map(float, r)) for r in ph["affine"]],
                   "pts": [list(p["um"]) if p.get("um") else None for p in ph.get("points", [])]}
        ph["affine"] = Affine(ph["affine"]).then(T).to_list()
        for p in ph.get("points", []):
            if p.get("um"):
                q = T(np.asarray(p["um"], float))
                p["um"] = [round(float(q[0]), 4), round(float(q[1]), 4)]
        adj["to"] = ph["affine"]
        ph["adjust"] = adj
    else:
        cur = photo_place(ph)
        ph["place"] = (cur.then(T) if cur is not None else T).to_list()
    return ph


def photo_adjust(ph, size=None, origin=(0.0, 0.0)):
    """照片微調了多少 → {"deg", "dx", "dy"}（相對於對位 / 原本的位置；dx, dy 是照片左下角移了多少）或 None。
    size：照片原尺寸 (寬, 高) pixel（沒給就用 ph["size"]）；origin：沒對位的照片暫時放的位置（左下角）。"""
    h = float((size or ph.get("size") or [0, 0])[1] or 0)
    if ph.get("affine"):
        adj = _adjust_valid(ph)
        if adj is None:
            return None
        A0, A1 = Affine(adj["from"]), Affine(adj["to"])
        M = A1.M[:, :2] @ np.linalg.inv(A0.M[:, :2])
        p0, p1 = A0(np.array([0.0, h])), A1(np.array([0.0, h]))
    else:
        pl = photo_place(ph)
        if pl is None:
            return None
        M = pl.M[:, :2]                                   # 沒對位：1 pixel = 1 µm 暫時放（左下角在 origin）
        p0 = np.asarray(origin, float)
        p1 = pl(p0)
    deg = math.degrees(math.atan2(M[1, 0], M[0, 0]))
    d = {"deg": deg, "dx": float(p1[0] - p0[0]), "dy": float(p1[1] - p0[1])}
    if abs(d["deg"]) < 1e-6 and abs(d["dx"]) < 1e-6 and abs(d["dy"]) < 1e-6:
        return None
    return d


def reset_photo_adjust(ph):
    """照片回到對位（或原本暫時放）的位置。→ 有沒有改。"""
    if ph.get("affine"):
        adj = _adjust_valid(ph)
        if adj is None:
            return False
        ph["affine"] = adj["from"]
        for p, um in zip(ph.get("points", []), adj.get("pts") or []):
            p["um"] = um
        ph.pop("adjust", None)
        return True
    if ph.get("place"):
        ph.pop("place", None)
        return True
    return False


_MAG = re.compile(r"(?<![0-9A-Za-z.])(\d{1,3}(?:\.\d)?)\s*(?:[xX×]|倍)(?![0-9A-Za-z])|(?<![0-9A-Za-z])[xX×](\d{1,3})(?![0-9A-Za-z.])")
UM_PX_K = 5.0                                      # 沒有別的資料時：µm/pixel ≈ 5 / 物鏡倍率（只拿來排順序）


def mag_from_name(name):
    """檔名裡的物鏡倍率（「S1_100x」「50X」「x20」「100倍」）→ 數字或 None。"""
    for m in _MAG.finditer(os.path.basename(str(name or ""))):
        v = float(m.group(1) or m.group(2))
        if 1 <= v <= 300:
            return v
    return None


def photo_um_px(ph, photos=()):
    """這張照片 µm / pixel 大概多少 → (數值, 從哪裡來)：對位 / 比例尺 / 檔名倍率；不知道 → (None, "")。
    photos：同一個設計檔的其他照片（用它們「檔名倍率 × µm/px」校正檔名的換算）。"""
    if ph.get("affine"):
        return Affine(ph["affine"]).info()["um_per_px_x"], "對位"
    sb = ph.get("scalebar")
    if sb and sb.get("p1") and sb.get("p2") and sb.get("len"):
        L = math.hypot(sb["p2"][0] - sb["p1"][0], sb["p2"][1] - sb["p1"][1])
        if L > 0:
            return float(sb["len"]) / L, "比例尺"
    mg = mag_from_name(ph.get("path") or ph.get("name"))
    if mg is None:
        mg = mag_from_name(ph.get("name"))
    if mg is None:
        return None, ""
    ks = []
    for o in photos:
        if o is ph or not o.get("affine"):
            continue
        om = mag_from_name(o.get("path") or o.get("name"))
        if om:
            ks.append(Affine(o["affine"]).info()["um_per_px_x"] * om)
    k = float(np.median(ks)) if ks else UM_PX_K
    return k / mg, "檔名"


def mag_order(photos):
    """照片依倍率排（高倍率 = µm/pixel 小的在前；不知道倍率的放最後、照原本順序）→ [第幾張]。"""
    rows = []
    for i, ph in enumerate(photos):
        v, _ = photo_um_px(ph, photos)
        rows.append((v is None, v if v is not None else 0.0, i))
    return [i for _, _, i in sorted(rows)]


def photo_checks(ph):
    from .affine import checks
    aff = photo_affine(ph)
    if aff is None:
        return []
    pts = ph.get("points", [])
    extra = None
    if len(pts) > 3 and pts[3].get("px") is not None and pts[3].get("um") is not None:
        extra = (pts[3]["px"], pts[3]["um"])
    sb = ph.get("scalebar")
    scalebar = ((sb["p1"], sb["p2"]), float(sb["len"])) if sb and sb.get("p1") and sb.get("p2") and sb.get("len") else None
    return checks(aff, extra=extra, scalebar=scalebar)


# ---------------------------------------------------------------------------
# 電極
# ---------------------------------------------------------------------------
def lead_key(array_id, i):
    return f"{array_id}:{i}"


def array_by_id(d, aid):
    return next((a for a in d["arrays"] if a["id"] == aid), None)


def electrode_shapes(d, tips=None):
    """每條電極一個多邊形：有路線 → contact + 引線 + U 形；沒有 → 只有 contact。"""
    out = []
    tips = tips or []
    tip_by = {t["id"]: t for t in tips}
    for a in d["arrays"]:
        ly = a.get("layer") or [11, 11, "LC"]
        for i in range(a["n"]):
            seg = E.segment(a, i)
            w0 = E.widths(a)[i]
            ld = d["leads"].get(lead_key(a["id"], i))
            if ld and ld.get("pts") and len(ld["pts"]) >= 2:
                tip = tip_by.get(ld.get("tip"))
                land = None
                route = [np.asarray(q, float) for q in ld["pts"][1:]]
                if tip is not None:
                    lp = dict(E.DEFAULT_LANDING, **(d.get("landing") or {}), **(ld.get("landing") or {}))
                    land = E.make_landing(tip, lp)    # v0.49：U 形或直接疊上去
                    route[-1] = land[1]               # 終點一定在 U 形入口（直接疊 = 疊到引線裡面那一點）
                rr = float((d.get("route") or {}).get("round") or 0.0)      # v0.49：轉角做成圓弧
                if rr > 0 and len(route) >= 2:
                    route = [np.asarray(q, float) for q in geom.fillet([seg[1]] + route, rr)[1:]]
                w_end = min(E.width_at(1e9, w0, d.get("taper")), 0.8 * (tip["width"] + 2 * float(
                    (d.get("landing") or E.DEFAULT_LANDING)["b"]))) if tip is not None else None
                # 第一點跟著 contact 外端走
                poly = E.electrode_poly(seg, w0, route, d.get("taper"), land, end_max=w_end, tip_r=E.tip_r(a))
            else:
                poly = E.contact_poly(a, i)
            out.append(Shape(int(ly[0]), int(ly[1]), poly, ly[2] if len(ly) > 2 else "", tag="electrode",
                             meta={"array": a["id"], "i": i}))
    for f in d.get("free", []):
        ly = f.get("layer") or [11, 11, "LC"]
        out.append(Shape(int(ly[0]), int(ly[1]), f["pts"], ly[2] if len(ly) > 2 else "", tag="free",
                         meta={"id": f.get("id")}))
    out += text_shapes(d)                                # v0.38：文字、區塊也是封閉多邊形（匯出、檢查都算）
    out += inst_shapes(d)
    return out


# ---------------------------------------------------------------------------
# v0.38：文字、區塊
# ---------------------------------------------------------------------------
_TEXT_CACHE = {}


def text_polys_of(t):
    """文字物件 → 多邊形（有快取：每次重畫都會叫，同一段文字不用每次重算筆畫）。"""
    from . import textfont as TF
    key = (str(t.get("text", "")), float(t.get("x", 0)), float(t.get("y", 0)), float(t.get("h", 10)),
           None if not t.get("stroke") else float(t["stroke"]), float(t.get("angle", 0)), t.get("anchor", "ll"),
           bool(t.get("mirror")), t.get("font"))
    got = _TEXT_CACHE.get(key)
    if got is not None:
        return got
    if len(_TEXT_CACHE) > 3000:
        _TEXT_CACHE.clear()
    got = _TEXT_CACHE[key] = TF.text_polys(key[0], key[1], key[2], key[3], key[4], key[5], key[6], key[7], key[8])
    return got


def merge_text_strokes(shapes):
    """v0.41：匯出時同一段筆畫字的筆畫合併成一個（交叉的地方不會重複曝光、檔案也小）。系統字型本來就是一個字一塊。"""
    from . import boolean as B
    out, groups = [], {}
    for s in shapes:
        if s.tag == "text" and s.meta.get("id") is not None:
            groups.setdefault((s.meta["id"], s.layer, s.datatype), []).append(s)
        else:
            out.append(s)
    for (tid, ly, dt), ss in groups.items():
        if len(ss) == 1:
            out += ss
            continue
        try:
            merged = B.fast_union([s.pts for s in ss])
        except Exception:
            merged = None
        if not merged:
            out += ss
            continue
        out += [Shape(ly, dt, p, ss[0].name, tag="text", meta=dict(ss[0].meta)) for p in merged]
    return out


def text_shapes(d):
    out = []
    for t in d.get("texts", []):
        if t.get("label"):                               # v0.43：GDS 文字標籤（不曝光）：匯出成 TEXT，不是多邊形
            continue
        ly = t.get("layer") or [11, 11, "LC"]
        for p in text_polys_of(t):
            out.append(Shape(int(ly[0]), int(ly[1]), p, ly[2] if len(ly) > 2 else "", tag="text", meta={"id": t["id"]}))
    return out


def inst_xform(inst):
    """區塊裡的座標 → 設計圖座標的函式（先左右翻、再轉、再平移）。"""
    ang = float(inst.get("angle", 0.0))
    mir = bool(inst.get("mirror"))
    x, y = float(inst.get("x", 0.0)), float(inst.get("y", 0.0))

    def f(pts):
        p = np.asarray(pts, float).reshape(-1, 2).copy()
        if mir:
            p[:, 0] = -p[:, 0]
            p = p[::-1]
        return geom.rotate(p, ang) + np.array([x, y], float)
    return f


def cell_by_id(d, cid):
    return next((c for c in d.get("cells", []) if c["id"] == cid), None)


def aref_offsets(inst):
    """陣列區塊（AREF，v0.43）：每一份的位移（區塊自己的方向轉過）；不是陣列 → [(0, 0)]。"""
    cols, rows = int(inst.get("cols", 1) or 1), int(inst.get("rows", 1) or 1)
    if cols <= 1 and rows <= 1:
        return [(0.0, 0.0)]
    dx, dy = float(inst.get("dx", 0.0) or 0.0), float(inst.get("dy", 0.0) or 0.0)
    a = math.radians(float(inst.get("angle", 0.0)))
    u = (math.cos(a), math.sin(a))
    v = (-math.sin(a), math.cos(a))
    return [(i * dx * u[0] + j * dy * v[0], i * dx * u[1] + j * dy * v[1]) for j in range(rows) for i in range(cols)]


def cell_parts(d, c, depth=0):
    """區塊裡的東西（區塊自己的座標）→ [(layer, 多邊形)]；v0.43：區塊裡可以再放區塊（巢狀），最多 12 層、不會無限迴圈。"""
    if c is None or depth > 12:
        return []
    out = []
    for g in c.get("shapes", []):
        out.append((g.get("layer") or [11, 11, "LC"], np.asarray(g["pts"], float)))
    for t in c.get("texts", []):
        if t.get("label"):
            continue
        for p in text_polys_of(t):
            out.append((t.get("layer") or [11, 11, "LC"], np.asarray(p, float)))
    for sub in c.get("insts", []):
        if sub.get("cell") == c.get("id"):
            continue
        out += _placed(d, sub, depth + 1)
    return out


def _placed(d, inst, depth=0):
    c = cell_by_id(d, inst.get("cell"))
    if c is None:
        return []
    f = inst_xform(inst)
    base = cell_parts(d, c, depth)
    out = []
    for ox, oy in aref_offsets(inst):
        for ly, p in base:
            out.append((ly, geom.snap(f(p) + np.array([ox, oy]))))
    return out


def inst_parts(d, inst):
    """放好的一個區塊 → [(layer, 多邊形)]（形狀 + 文字 + 裡面的區塊；陣列區塊每一份都有）。"""
    return _placed(d, inst, 0)


def cell_tree(d):
    """區塊的樹：[(區塊, 深度)]（最上層 = 沒有被別的區塊用到的）。"""
    cells = d.get("cells", [])
    used = {s.get("cell") for c in cells for s in c.get("insts", [])}
    out = []

    def walk(c, depth, seen):
        out.append((c, depth))
        kids = []
        for s in c.get("insts", []):
            if s.get("cell") not in kids:
                kids.append(s.get("cell"))
        for cid in kids:
            sub = cell_by_id(d, cid)
            if sub is not None and sub["id"] not in seen and depth < 12:
                walk(sub, depth + 1, seen | {sub["id"]})
    for c in cells:
        if c["id"] not in used:
            walk(c, 0, {c["id"]})
    return out


def flatten_all(d):
    """全部拆開（Flatten）：放好的區塊都變成一般的形狀 / 文字（區塊定義留著）。→ 拆了幾個。"""
    n = 0
    for inst in list(d.get("insts", [])):
        for ly, p in inst_parts(d, inst):
            d.setdefault("free", []).append({"id": E.new_id("e"), "layer": list(ly), "pts": geom.snap(p).tolist(),
                                             "kind": "poly"})
        n += 1
    d["insts"] = []
    return n


def import_gds_cells(d, path, layer_names=None):
    """讀 GDS、保留區塊（v0.43）：每個 cell 變成一個區塊，最上層的引用變成放好的區塊（陣列也是）。→ (區塊數, 放了幾個)。"""
    info = gds.read_cells(path)
    names = layer_names or {}
    by_name = {}
    for name in info["cells"]:
        if name == info["top"]:
            continue
        c = {"id": E.new_id("c"), "name": name, "shapes": [], "texts": [], "insts": []}
        by_name[name] = c
    def ly(s):
        return [int(s.layer), int(s.datatype), names.get((int(s.layer), int(s.datatype)), "")]

    def ref(r):
        c = by_name.get(r["cell"])
        if c is None:
            return None
        o = {"id": E.new_id("i"), "cell": c["id"], "x": round(r["x"], 4), "y": round(r["y"], 4),
             "angle": round(r["angle"], 4), "mirror": bool(r["mirror"])}
        if r["cols"] > 1 or r["rows"] > 1:
            o.update(cols=r["cols"], rows=r["rows"], dx=round(r["dx"], 4), dy=round(r["dy"], 4))
        return o
    for name, c in by_name.items():
        src = info["cells"][name]
        c["shapes"] = [{"layer": ly(s), "pts": geom.snap(s.pts).tolist(), "kind": "poly"} for s in src["shapes"]]
        c["insts"] = [o for o in (ref(r) for r in src["refs"]) if o]
    d.setdefault("cells", []).extend(by_name.values())
    top = info["cells"].get(info["top"], {"shapes": [], "refs": []})
    n = 0
    for r in top["refs"]:
        o = ref(r)
        if o:
            d.setdefault("insts", []).append(o)
            n += 1
    for s in top["shapes"]:
        d.setdefault("free", []).append({"id": E.new_id("e"), "layer": ly(s), "pts": geom.snap(s.pts).tolist(),
                                         "kind": "poly"})
    return len(by_name), n


def inst_shapes(d):
    out = []
    for inst in d.get("insts", []):
        for ly, p in inst_parts(d, inst):
            out.append(Shape(int(ly[0]), int(ly[1]), p, ly[2] if len(ly) > 2 else "", tag="inst",
                             meta={"id": inst["id"]}))
    return out


def flake_shapes(d, layers=None):
    out = []
    for f in d["flakes"]:
        ly = f.get("layer") or [5, 0, f.get("name", "flake")]
        out.append(Shape(int(ly[0]), int(ly[1]), f["pts"], ly[2] if len(ly) > 2 else f.get("name", ""),
                         tag="flake", meta={"id": f["id"], "role": f.get("role")}))
    return out


def all_shapes(d, tpl=None, tips=None, which=("wafer", "template", "flake", "electrode")):
    out = []
    if "wafer" in which:
        out.append(wafer_shape(d))
    if "template" in which:
        out += placed_template(d, tpl)
    if "flake" in which:
        out += flake_shapes(d)
    if "electrode" in which:
        out += electrode_shapes(d, tips if tips is not None else placed_tips(d, tpl))
    return out


# ---------------------------------------------------------------------------
# 匯出
# ---------------------------------------------------------------------------
def safe_name(s):
    s = re.sub(r'[\\/:*?"<>|]+', "_", str(s)).strip() or "design"
    return s[:80]


def parse_layer_map(table):
    """{"11/11": "5/0"} 或 [("11/11", "5/0")] → {(11, 11): (5, 0)}（看不懂的略過）。"""
    out = {}
    items = table.items() if isinstance(table, dict) else (table or [])
    for a, b in items:
        try:
            la, da = (int(v) for v in str(a).replace(" ", "").split("/"))
            lb, db = (int(v) for v in str(b).replace(" ", "").split("/"))
        except ValueError:
            continue
        out[(la, da)] = (lb, db)
    return out


def remap(shapes, mp):
    """匯出時換圖層編號（v0.43 圖層對應）。"""
    if not mp:
        return shapes
    import dataclasses
    out = []
    for s in shapes:
        k = mp.get((int(s.layer), int(s.datatype)))
        out.append(dataclasses.replace(s, layer=k[0], datatype=k[1]) if k else s)
    return out


def ruler_shapes(d, layer=(63, 0), width=0.2):
    """留在畫面上的尺規 → 標註層的線（開放路徑）+ 文字（v0.43；v0.53 每種尺都照它的樣子輸出）。→ (shapes, texts)。"""
    from . import rulers as RU
    shapes, texts = [], []
    for r in d.get("rulers", []):
        try:
            kind, pts = RU.parse(r)
        except (TypeError, AttributeError, IndexError, KeyError, ValueError):
            continue
        if kind == "line" or kind not in RU.NAMES:
            if len(pts) != 2:
                continue
            p = np.asarray(pts, float)
            L = float(np.hypot(*(p[1] - p[0])))
            shapes.append(Shape(int(layer[0]), int(layer[1]), p, "ruler", closed=False, tag="ruler", meta={"width": width}))
            m = (p[0] + p[1]) / 2
            texts.append((int(layer[0]), int(layer[1]), f"{L:.3f} um", float(m[0]), float(m[1])))
            continue
        lines = RU.outline(kind, pts, arm=5.0)
        if not lines:
            continue
        for ln in lines:
            p = np.asarray(ln, float)
            if len(p) >= 2:
                shapes.append(Shape(int(layer[0]), int(layer[1]), p, "ruler", closed=False, tag="ruler",
                                    meta={"width": width}))
        a = RU.anchor(kind, pts)
        txt = RU.label_ascii(kind, pts)
        texts.append((int(layer[0]), int(layer[1]), txt, float(a[0]), float(a[1])))
    return shapes, texts


def label_texts(d, mp=None):
    """GDS 文字標籤（v0.43）→ [(layer, texttype, 字, x, y)]。"""
    out = []
    for t in d.get("texts", []):
        if t.get("label"):
            ly = t.get("layer") or [63, 0]
            k = (mp or {}).get((int(ly[0]), int(ly[1])), (int(ly[0]), int(ly[1])))
            out.append((k[0], k[1], str(t.get("text", "")), float(t.get("x", 0)), float(t.get("y", 0))))
    return out


def _cell_name(c, used):
    nm = re.sub(r"[^A-Za-z0-9_$]", "_", str(c.get("name") or c["id"]))[:32] or c["id"]
    base, k = nm, 1
    while nm in used:
        k += 1
        nm = f"{base}_{k}"
    used.add(nm)
    return nm


def hier_parts(d, mp=None):
    """保留區塊（SREF / AREF）用：→ (cells {名稱: {...}}, 最上層的引用)。"""
    used, names = set(), {}
    for c in d.get("cells", []):
        names[c["id"]] = _cell_name(c, used)

    def refs_of(insts):
        out = []
        for i in insts:
            if i.get("cell") not in names:
                continue
            out.append({"cell": names[i["cell"]], "x": float(i.get("x", 0)), "y": float(i.get("y", 0)),
                        "angle": float(i.get("angle", 0)), "mirror": bool(i.get("mirror")),
                        "cols": int(i.get("cols", 1) or 1), "rows": int(i.get("rows", 1) or 1),
                        "dx": float(i.get("dx", 0) or 0), "dy": float(i.get("dy", 0) or 0)})
        return out
    cells = {}
    for c in d.get("cells", []):
        sh = []
        for g in c.get("shapes", []):
            ly = g.get("layer") or [11, 11, "LC"]
            sh.append(Shape(int(ly[0]), int(ly[1]), np.asarray(g["pts"], float), ly[2] if len(ly) > 2 else ""))
        for t in c.get("texts", []):
            if t.get("label"):
                continue
            ly = t.get("layer") or [11, 11, "LC"]
            sh += [Shape(int(ly[0]), int(ly[1]), np.asarray(p, float), "") for p in text_polys_of(t)]
        cells[names[c["id"]]] = {"shapes": remap(sh, mp), "refs": refs_of(c.get("insts", [])),
                                 "texts": label_texts(c, mp)}
    return cells, refs_of(d.get("insts", []))


def export(d, folder, base, tpl=None, per_layer=False, csv_out=True, layers=None, opts=None):
    """→ {dxf, gds, csv: [...], per_layer: [...]}。
    opts（v0.43）：keep_cells（GDS 保留區塊 SREF / AREF）、dbu（資料庫單位 µm，預設 0.001）、
    layer_map（{"11/11": "5/0"}：匯出時換圖層）、rulers（尺規輸出到標註層，(layer, datatype)）。"""
    opts = opts or {}
    os.makedirs(folder, exist_ok=True)
    tips = placed_tips(d, tpl)
    shapes = merge_text_strokes(all_shapes(d, tpl, tips))
    mp = parse_layer_map(opts.get("layer_map"))
    dbu = float(opts.get("dbu") or 0.001)
    texts = label_texts(d, mp)
    if opts.get("rulers"):
        rs, rt = ruler_shapes(d, opts["rulers"])
        shapes = shapes + rs
        texts += rt
    shapes = remap(shapes, mp)
    table = (layers.triples() if isinstance(layers, LayerTable) else
             [(int(e["layer"]), int(e["datatype"]), e.get("name", "")) for e in (d.get("layers") or [])])
    base = safe_name(base)
    gpath = os.path.join(folder, base + ".gds")
    # v0.58：圖層表每一層都要在 GDS 裡（沒有形狀的層放一個不曝光的文字標籤，KLayout 打開就看得到那一層）
    table_m = [(*mp.get((ly, dt), (ly, dt)), nm) for ly, dt, nm in table]
    texts = texts + empty_layer_texts(shapes, table_m, texts)
    if opts.get("keep_cells") and d.get("insts"):
        cells, refs = hier_parts(d, mp)
        gres = gds.write_hier(gpath, [s for s in shapes if s.tag != "inst"], cells, refs, texts, dbu=dbu)
    elif texts:
        gres = gds.write_hier(gpath, shapes, {}, (), texts, dbu=dbu)
    else:
        gres = gds.write(gpath, shapes, dbu=dbu)
    res = {"dxf": dxf.write(os.path.join(folder, base + ".dxf"), [s for s in shapes if s.closed or s.tag == "ruler"],
                            table),
           "gds": gres, "csv": [], "per_layer": []}
    ents = (list(layers.entries) if isinstance(layers, LayerTable) else list(d.get("layers") or []))
    if ents:                                               # v0.58：KLayout 的圖層設定檔（名稱、顏色；空的層也列出來）
        res["lyp"] = write_lyp(os.path.join(folder, base + ".lyp"), ents, mp)
    if per_layer:
        el = sorted({(s.layer, s.datatype, s.name) for s in shapes if s.tag in ("electrode", "free", "text", "inst")})
        common = [s for s in shapes if s.tag in ("wafer", "template", "field")]
        for ly, dt, nm in el:
            sub = common + [s for s in shapes if (s.layer, s.datatype) == (ly, dt) and s.tag in ("electrode", "free", "text", "inst")]
            nm2 = f"{base}_L{ly}D{dt}" + (f"_{safe_name(nm)}" if nm else "")
            res["per_layer"].append(dxf.write(os.path.join(folder, nm2 + ".dxf"), sub, table))
            res["per_layer"].append(gds.write(os.path.join(folder, nm2 + ".gds"), sub, dbu=dbu))
    if csv_out:
        res["csv"] = write_csvs(d, folder)
    return res


def empty_layer_texts(shapes, table, texts=(), at=(0.0, 0.0)):
    """v0.58：圖層表裡沒有任何形狀的層 → [(layer, datatype, 字, x, y)] 不曝光的 GDS 文字標籤。
    GDS 沒有「圖層表」：沒有東西的層存不進去，KLayout 打開就不會列出來。放一個文字標籤（寫圖層名稱），
    那一層就會出現；文字標籤不會曝光（電子束軟體不畫 TEXT）。名稱不是英文字的只寫編號（GDS 字串只能 ASCII）。"""
    have = {(int(s.layer), int(s.datatype)) for s in shapes}
    have |= {(int(t[0]), int(t[1])) for t in texts or ()}
    out, seen = [], set()
    for ly, dt, nm in table:
        k = (int(ly), int(dt))
        if k in have or k in seen:
            continue
        seen.add(k)
        nm = str(nm or "").strip()
        label = f"{k[0]}/{k[1]}" + (f" {nm}" if nm and nm.isascii() else "")
        out.append((k[0], k[1], label, float(at[0]), float(at[1])))
    return out


def write_lyp(path, entries, mp=None):
    """圖層表 → KLayout .lyp（v0.58：跟著 GDS 一起匯出；有圖層對應時用換過的編號）。"""
    from . import lyp as LYP
    ents = []
    for e in entries:
        e2 = dict(e)
        k = (mp or {}).get((int(e["layer"]), int(e["datatype"])))
        if k:
            e2["layer"], e2["datatype"] = k
        ents.append(e2)
    return LYP.write(path, ents)


def write_csvs(d, folder):
    """flake 輪廓 → Engauge 格式的 CSV（第一列 x,Curve1）：檔名 = 材料（樣品頁的俯視圖會讀）。"""
    out = []
    names = {}
    for f in d["flakes"]:
        if f.get("role") == "other":
            continue
        nm = safe_name(f.get("name") or "flake")
        names[nm] = names.get(nm, 0) + 1
        fn = nm if names[nm] == 1 else f"{nm}_{names[nm]}"
        out.append(_csv(os.path.join(folder, fn + ".csv"), f["pts"]))
    k = 0
    for s in electrode_shapes(d):
        k += 1
        out.append(_csv(os.path.join(folder, f"contact_{k}.csv"), s.pts))
    return out


def _csv(path, pts):
    a = geom.snap(geom.arr(pts))
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["x", "Curve1"])
        for x, y in np.vstack([a, a[:1]]):
            w.writerow([dxf.fmt(x), dxf.fmt(y)])
    return path


def read_engauge_csv(path):
    """Engauge 匯出的 CSV（或任何兩欄數字）→ 點列。"""
    pts = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.reader(f):
            if len(r) < 2:
                continue
            try:
                pts.append((float(r[0]), float(r[1])))
            except ValueError:
                continue
    return np.array(pts) if len(pts) >= 3 else None
