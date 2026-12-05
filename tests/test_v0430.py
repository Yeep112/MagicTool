"""v0.43：區塊（巢狀、陣列、GDS 保留區塊）、匯出選項（圖層對應、資料庫單位、文字標籤、尺規）、錐形 / 圓角路徑、
曲線、倒角、SVG 匯入、每層規則。合成資料，不需要開視窗。"""
import os

import numpy as np
import pytest

from magic.layout import gds, geom
from magic.layout import offset as O
from magic.layout import project as P


def _design():
    d = P.new_design()
    d["cells"] = [{"id": "c1", "name": "PAD", "shapes": [{"layer": [11, 11, "LC"], "pts": [[0, 0], [2, 0], [2, 2], [0, 2]]}],
                   "texts": [], "insts": []},
                  {"id": "c2", "name": "PAIR", "shapes": [], "texts": [],
                   "insts": [{"id": "s1", "cell": "c1", "x": 0, "y": 0, "angle": 0, "mirror": False},
                             {"id": "s2", "cell": "c1", "x": 10, "y": 0, "angle": 0, "mirror": False}]}]
    d["insts"] = [{"id": "i1", "cell": "c2", "x": 100, "y": 100, "angle": 0, "mirror": False},
                  {"id": "i2", "cell": "c1", "x": 0, "y": 200, "angle": 0, "mirror": False, "cols": 3, "rows": 2,
                   "dx": 5, "dy": 4}]
    return d


def test_nested_and_aref_parts():
    d = _design()
    assert len(P.inst_parts(d, d["insts"][0])) == 2, "巢狀：PAIR 裡有兩個 PAD"
    parts = P.inst_parts(d, d["insts"][1])
    assert len(parts) == 6, "陣列 3 × 2"
    xs = sorted({round(geom.bbox(p)[0], 3) for _, p in parts})
    assert xs == [0, 5, 10]
    tree = P.cell_tree(d)
    assert [(c["id"], k) for c, k in tree] == [("c2", 0), ("c1", 1)]


def test_cycle_safe():
    d = _design()
    d["cells"][0]["insts"] = [{"id": "x", "cell": "c2", "x": 0, "y": 0}]          # PAD 裡放 PAIR：循環
    P.inst_parts(d, d["insts"][0])                                                # 不會無限迴圈


def test_flatten_all():
    d = _design()
    n = P.flatten_all(d)
    assert n == 2 and not d["insts"] and len(d["free"]) == 8


def test_export_keep_cells_and_options(tmp_path):
    d = _design()
    d["texts"] = [{"id": "t1", "text": "PAD1", "x": 1, "y": 1, "h": 5, "layer": [63, 0, ""], "label": True},
                  {"id": "t2", "text": "A", "x": 50, "y": 50, "h": 6, "layer": [11, 11, "LC"]}]
    d["rulers"] = [[[0, 0], [30, 40]]]
    res = P.export(d, str(tmp_path), "t", csv_out=False,
                   opts={"keep_cells": True, "dbu": 0.0001, "layer_map": {"11/11": "5/0"}, "rulers": (63, 0)})
    info = gds.read_cells(res["gds"])
    assert info["top"] == "TOP" and {"PAD", "PAIR"} <= set(info["cells"])
    top = info["cells"]["TOP"]
    assert any(r["cols"] == 3 and r["rows"] == 2 for r in top["refs"]), "AREF 保留"
    assert any(t[2] == "PAD1" for t in top["texts"]), "GDS 文字標籤"
    assert any("50.000 um" in t[2] for t in top["texts"]), "尺規長度"
    assert abs(info["dbu"] - 0.0001) < 1e-12, "資料庫單位 0.1 nm"
    shapes, layers, _ = gds.read(res["gds"])
    assert (11, 11) not in {(s.layer, s.datatype) for s in shapes if s.closed}, "11/11 換成 5/0"
    assert (5, 0) in {(s.layer, s.datatype) for s in shapes}
    flat = P.export(d, str(tmp_path), "f", csv_out=False)
    assert len(gds.read(flat["gds"])[0]) >= 8 + 1, "沒勾保留區塊：拆成多邊形"


def test_import_gds_cells(tmp_path):
    d = _design()
    res = P.export(d, str(tmp_path), "h", csv_out=False, opts={"keep_cells": True})
    d2 = P.new_design()
    nc, ni = P.import_gds_cells(d2, res["gds"])
    assert nc == 2 and ni == 2
    assert any(i.get("cols") == 3 for i in d2["insts"])
    a1 = sum(abs(geom.area(p)) for i in d["insts"] for _, p in P.inst_parts(d, i))
    a2 = sum(abs(geom.area(p)) for i in d2["insts"] for _, p in P.inst_parts(d2, i))
    assert abs(a1 - a2) < 1e-6, "讀回來一樣"


def test_layer_map_parse():
    assert P.parse_layer_map({"11/11": "5/0", "bad": "x", "3/0": " 7 / 1 "}) == {(11, 11): (5, 0), (3, 0): (7, 1)}


def test_path_shape_taper_and_fillet():
    a = abs(geom.area(O.path_shape({"pts": [[0, 0], [10, 0]], "w": 2, "w2": 4})))
    assert abs(a - 30) < 1e-6, "錐形：平均寬 3 × 長 10"
    q = O.path_shape({"pts": [[0, 0], [10, 0], [10, 10]], "w": 1, "r": 3})
    assert len(q) > 10 and abs(abs(geom.area(q)) - (20 - 6 + np.pi * 3 / 2)) < 0.05, "轉角圓角"
    assert abs(abs(geom.area(O.path_of({"pts": [[0, 0], [10, 0]], "w": 2}))) - 20) < 1e-9


def _fm():
    pytest.importorskip("tkinter")
    from magic.gui import flake_more as FM
    return FM


def test_curves_and_chamfer():
    FM = _fm()
    sp = FM.spline([(0, 0), (10, 10), (20, 0)])
    assert len(sp) > 10 and np.allclose(sp[0], [0, 0]) and np.allclose(sp[-1], [20, 0])
    arc = FM.arc3((0, 0), (5, 5), (10, 0))
    r = np.hypot(arc[:, 0] - 5, arc[:, 1])
    assert np.allclose(r, 5, atol=1e-6) and np.allclose(arc[0], [0, 0]) and np.allclose(arc[-1], [10, 0])
    ch = FM.chamfer([[0, 0], [10, 0], [10, 10], [0, 10]], 1)
    assert len(ch) == 8 and abs(abs(geom.area(ch)) - (100 - 4 * 0.5)) < 1e-9


def test_svg_parse():
    FM = _fm()
    svg = ('<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="10" height="5"/>'
           '<path d="M 0 0 L 10 0 L 10 10 Z m 20 0 h 5 v 5 h -5 z"/><circle cx="5" cy="5" r="2"/>'
           '<polygon points="0,0 4,0 2,3"/></svg>')
    ps = FM.svg_paths(svg)
    assert len(ps) == 5
    assert abs(abs(geom.area(ps[0])) - 50) < 1e-9 and abs(abs(geom.area(ps[2])) - 25) < 1e-9
    with pytest.raises(ValueError):
        FM.svg_paths("<svg")


def test_flake_axes_and_hallbar():
    FM = _fm()
    pts = geom.rect(0, 0, 30, 10, 30)
    c, ang, L, W = FM.flake_axes(pts)
    assert abs(L - 30) < 1e-6 and abs(W - 10) < 1e-6 and abs(((ang - 30) + 90) % 180 - 90) < 1e-6
    v = FM.suggest_hallbar(pts)
    assert float(v["W"]) <= 4.0 + 1e-9 and float(v["L"]) > 0


def test_per_layer_rules():
    FM = _fm()
    d = P.new_design()
    d["free"] = [{"id": "a", "layer": [11, 11, "LC"], "pts": geom.rect(0, 0, 0.5, 10).tolist()},
                 {"id": "b", "layer": [12, 12, "LC"], "pts": geom.rect(50, 0, 0.5, 10).tolist()}]
    loose = FM.check_all(d, None, (0.3, 0.3), {})
    strict = FM.check_all(d, None, (0.3, 0.3), {"12/12": {"w": 1.0, "s": 1.0}})
    assert not [i for i in loose if i["kind"] == "線寬"]
    assert any(i.get("layer") == "12/12" and i["kind"] == "線寬" for i in strict)


def test_release():
    import json
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, "release.json"), encoding="utf-8") as f:
        r = json.load(f)
    ent = r if r["version"] == "0.43.0" else next(h for h in r["history"] if h["version"] == "0.43.0")
    assert len(ent["notes"]) >= 8
    from magic.gui import guide
    for b in ("⊟ 剖面", "∿ 曲線", "⌕ 規則…", "⌨ 腳本…", "▦ 建議 Hall bar", "⊘ 鎖定"):
        assert b in guide.TIPS["Flake"], b
    assert "0.43.0" in guide.NEW


# ---- v0.43 補：剖面 / 3D 讀 AFM 量的 flake 厚度
def test_parse_other_thick():
    pytest.importorskip("tkinter")
    from magic.gui.flake_more import parse_other_thick
    assert parse_other_thick("graphene 1.20 nm; Bi 30 nm") == {"graphene": 1.2, "bi": 30.0}
    assert parse_other_thick("") == {}
    assert parse_other_thick("沒有數字") == {}


def test_afm_from_record_later_steps_override():
    pytest.importorskip("tkinter")
    from magic.gui.flake_more import afm_from_record
    rec = {"steps": [
        {"kind": "afm", "params": {"hbn_nm": "20.5", "x_其他厚度": "graphene 1.2 nm"}},
        {"kind": "etch", "params": {"hbn_nm": "999"}},
        {"kind": "afm", "params": {"hbn_nm": "22"}},
    ]}
    t = afm_from_record(rec)
    assert t["hbn"] == 22.0 and t["graphene"] == 1.2
    assert afm_from_record({}) == {}
