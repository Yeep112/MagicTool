"""Flake 定位的設計檔（存成 JSON，放在樣品資料夾的 flake_design/ 底下）與匯出（DXF + GDS + CSV）。

流程：
  1. 版圖：晶片外框（破片尺寸）＋ marker 範本（從 208a 之類的設計檔取 1/1），範本中心放到樣品的位置
  2. 對位：OM 照片點三個點、輸入設計圖座標 → 仿射轉換
  3. 描 flake：目標 flake、上下層（hBN…）、外面的其他 flake（繞線要避開）
  4. 電極：contact 陣列 → 建議路線 → U 形接到外圍引線
  5. 匯出：整張設計圖 DXF（R12，像 208a）+ GDS（1 nm），flake 輪廓 CSV（Engauge 格式，樣品頁的俯視圖用）
"""
from __future__ import annotations

import copy
import csv
import datetime as _dt
import json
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
                     "include_field": True},
        "stage": {"corner": [0.0, 0.0], "sample": [0.0, 0.0], "unit": "µm", "flip_x": False, "flip_y": False,
                  "swap": False, "text": ""},
        "photos": [],                      # OM 照片（各自三點對位；低倍率的可以拿來找外面的 flake）
        "flakes": [],
        "arrays": [],
        "leads": {},
        "free": [],                        # 自己畫的多邊形（電極層等）
        "raman_maps": [],                  # 疊上來的 Raman 分布圖（數值、放在哪裡；magic/gui/flake_raman_ui.py）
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
    """一個設計檔（例如 208a.dxf）：全部形狀、圖層、500 µm 視野框中心、外圍引線尖端。"""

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


def placed_template(d, tpl):
    """放好位置的範本形狀（平移後）。"""
    if tpl is None:
        return []
    off = template_offset(d, tpl)
    keys = [tuple(k[:2]) for k in d["template"].get("layers") or [[1, 1]]]
    out = []
    for s in tpl.pick(keys):
        out.append(s.copy(pts=geom.snap(s.pts + off), tag="template"))
    if d["template"].get("include_field", True) and tpl.field is not None:
        out.append(Shape(0, 0, geom.snap(tpl.field + off), "0", tag="field"))
    return out


def placed_tips(d, tpl):
    if tpl is None:
        return []
    shapes = placed_template(d, tpl)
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
                    lp = dict(d.get("landing") or E.DEFAULT_LANDING, **(ld.get("landing") or {}))
                    land = E.landing(tip, lp["L"], lp["b"])
                    route[-1] = land[1]               # 終點一定在 U 形入口
                w_end = min(E.width_at(1e9, w0, d.get("taper")), 0.8 * (tip["width"] + 2 * float(
                    (d.get("landing") or E.DEFAULT_LANDING)["b"]))) if tip is not None else None
                # 第一點跟著 contact 外端走
                poly = E.electrode_poly(seg, w0, route, d.get("taper"), land, end_max=w_end)
            else:
                poly = E.contact_poly(a, i)
            out.append(Shape(int(ly[0]), int(ly[1]), poly, ly[2] if len(ly) > 2 else "", tag="electrode",
                             meta={"array": a["id"], "i": i}))
    for f in d.get("free", []):
        ly = f.get("layer") or [11, 11, "LC"]
        out.append(Shape(int(ly[0]), int(ly[1]), f["pts"], ly[2] if len(ly) > 2 else "", tag="free",
                         meta={"id": f.get("id")}))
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


def export(d, folder, base, tpl=None, per_layer=False, csv_out=True, layers=None):
    """→ {dxf, gds, csv: [...], per_layer: [...]}"""
    os.makedirs(folder, exist_ok=True)
    tips = placed_tips(d, tpl)
    shapes = all_shapes(d, tpl, tips)
    table = (layers.triples() if isinstance(layers, LayerTable) else
             [(int(e["layer"]), int(e["datatype"]), e.get("name", "")) for e in (d.get("layers") or [])])
    base = safe_name(base)
    res = {"dxf": dxf.write(os.path.join(folder, base + ".dxf"), shapes, table),
           "gds": gds.write(os.path.join(folder, base + ".gds"), shapes), "csv": [], "per_layer": []}
    if per_layer:
        el = sorted({(s.layer, s.datatype, s.name) for s in shapes if s.tag in ("electrode", "free")})
        common = [s for s in shapes if s.tag in ("wafer", "template", "field")]
        for ly, dt, nm in el:
            sub = common + [s for s in shapes if (s.layer, s.datatype) == (ly, dt) and s.tag in ("electrode", "free")]
            nm2 = f"{base}_L{ly}D{dt}" + (f"_{safe_name(nm)}" if nm else "")
            res["per_layer"].append(dxf.write(os.path.join(folder, nm2 + ".dxf"), sub, table))
            res["per_layer"].append(gds.write(os.path.join(folder, nm2 + ".gds"), sub))
    if csv_out:
        res["csv"] = write_csvs(d, folder)
    return res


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
