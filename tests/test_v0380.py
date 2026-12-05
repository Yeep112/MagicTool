"""v0.38：文字、布林運算、區塊、圓環 / 圓角矩形 / 圓弧、圖層樣式（不需要開視窗；全部用程式產生的資料）。"""
import math
import os

import numpy as np
import pytest

from magic.layout import boolean as B
from magic.layout import drc
from magic.layout import geom
from magic.layout import project as P
from magic.layout import textfont as TF


def sq(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# ---------------------------------------------------------------- 布林運算
@pytest.mark.parametrize("a,b,area", [
    (sq(0, 0, 2, 2), sq(1, 1, 3, 3), 7.0),          # 部分重疊
    (sq(0, 0, 2, 2), sq(2, 0, 4, 2), 8.0),          # 共用一條邊
    (sq(0, 0, 2, 2), sq(5, 5, 6, 6), 5.0),          # 分開
    (sq(0, 0, 4, 4), sq(1, 1, 2, 2), 16.0),         # 包在裡面
])
def test_union_area(a, b, area):
    r = B.union([a, b])
    assert abs(B.area(r) - area) < 1e-9
    assert all(geom.area(p) > 0 for p in r)          # 逆時針


def test_union_disjoint_stays_two():
    assert len(B.union([sq(0, 0, 1, 1), sq(3, 0, 4, 1)])) == 2


def test_intersect_and_subtract():
    assert abs(B.area(B.intersect([sq(0, 0, 2, 2)], [sq(1, 1, 3, 3)])) - 1.0) < 1e-9
    assert B.intersect([sq(0, 0, 1, 1)], [sq(5, 5, 6, 6)]) == []
    cut = B.subtract([sq(0, 0, 4, 4)], [sq(2, -1, 5, 5)])
    assert abs(B.area(cut) - 8.0) < 1e-9
    hole = B.subtract([sq(0, 0, 4, 4)], [sq(1, 1, 2, 2)])          # 挖洞：用切線接到外圈（還是一個多邊形）
    assert len(hole) == 1 and abs(B.area(hole) - 15.0) < 1e-9
    assert B.subtract([sq(0, 0, 1, 1)], [sq(-1, -1, 2, 2)]) == []


def test_boolean_rotated_shapes():
    a = geom.rect(0, 0, 10, 4, 30)
    b = geom.rect(0, 0, 10, 4, -30)
    u = B.area(B.union([a, b]))
    i = B.area(B.intersect([a], [b]))
    assert abs(u + i - 80.0) < 0.05                  # |A∪B| + |A∩B| = |A| + |B|（結果對齊到 1 nm）


# ---------------------------------------------------------------- 文字
def test_text_polys_closed_and_sized():
    ps = TF.text_polys("S12", 100, 50, h=12)
    assert len(ps) >= 3 and all(len(p) >= 3 for p in ps)
    b = geom.bbox_union([geom.bbox(p) for p in ps])
    w, h = TF.size("S12", 12)
    assert 12 < b[3] - b[1] < 12 + 3 * 12 / 7                    # 字高 + 筆畫寬（斜的筆畫頭尾會多一點）
    assert b[0] < 100 + 1 and b[2] > 100 + w - 1


def test_text_anchor_center_and_rotation():
    ps = TF.text_polys("88", 0, 0, h=10, anchor="c")
    b = geom.bbox_union([geom.bbox(p) for p in ps])
    assert abs((b[0] + b[2]) / 2) < 0.05 and abs((b[1] + b[3]) / 2) < 0.05
    r = TF.text_polys("88", 0, 0, h=10, anchor="c", angle=90)
    br = geom.bbox_union([geom.bbox(p) for p in r])
    assert abs((br[2] - br[0]) - (b[3] - b[1])) < 0.05             # 轉 90°：寬高對調


def test_text_unknown_chars_become_boxes_and_lowercase():
    assert not TF.supported("中") and TF.supported("a")
    assert len(TF.text_polys("中", 0, 0, 10)) == 1
    assert [np.round(p, 6).tolist() for p in TF.text_polys("ab", 0, 0, 10)] == \
           [np.round(p, 6).tolist() for p in TF.text_polys("AB", 0, 0, 10)]


def test_text_mirror_flips_left_right():
    a = TF.text_polys("L", 0, 0, 10)
    m = TF.text_polys("L", 0, 0, 10, mirror=True)
    ba = geom.bbox_union([geom.bbox(p) for p in a])
    bm = geom.bbox_union([geom.bbox(p) for p in m])
    assert abs(ba[0] + bm[2]) < 1e-6 and abs(ba[2] + bm[0]) < 1e-6


def _design():
    d = P.new_design("v038")
    d["texts"].append({"id": "t1", "layer": [11, 11, "LC"], "text": "A1", "x": 0, "y": 0, "h": 10})
    d["cells"].append({"id": "c1", "name": "Hall", "texts": [],
                       "shapes": [{"layer": [11, 11, "LC"], "pts": sq(-5, -1, 5, 1), "kind": "rect"},
                                  {"layer": [11, 11, "LC"], "pts": sq(4, -3, 6, 3), "kind": "rect"}]})
    d["insts"] += [{"id": "i1", "cell": "c1", "x": 100, "y": 0, "angle": 0, "mirror": False},
                   {"id": "i2", "cell": "c1", "x": 0, "y": 100, "angle": 90, "mirror": True}]
    return d


def test_text_and_insts_in_electrode_shapes_and_export(tmp_path):
    d = _design()
    sh = P.electrode_shapes(d)
    tags = [s.tag for s in sh]
    assert tags.count("inst") == 4 and tags.count("text") >= 3
    b2 = geom.bbox_union([geom.bbox(s.pts) for s in sh if s.meta.get("id") == "i2"])
    assert np.allclose(b2, (-3, 94, 3, 105), atol=1e-6)            # 左右翻再轉 90°：(x, y) → (−y, −x)，再平移
    res = P.export(d, str(tmp_path), "v038", per_layer=True, csv_out=False)
    assert os.path.getsize(res["gds"]) > 0
    txt = open(res["dxf"], encoding="utf-8").read()
    assert txt.count("LWPOLYLINE") + txt.count("POLYLINE") >= len(P.merge_text_strokes(sh))   # v0.41：匯出時同一段字的筆畫合成一塊
    assert any("L11D11" in os.path.basename(p) for p in res["per_layer"])


def test_cell_edit_changes_every_instance():
    d = _design()
    before = [geom.bbox_union([geom.bbox(p) for _, p in P.inst_parts(d, i)]) for i in d["insts"]]
    d["cells"][0]["shapes"][0]["pts"] = sq(-8, -1, 5, 1)             # 改區塊一次
    after = [geom.bbox_union([geom.bbox(p) for _, p in P.inst_parts(d, i)]) for i in d["insts"]]
    assert after[0][0] == pytest.approx(before[0][0] - 3)
    assert after[1][1] == pytest.approx(before[1][1] - 3) or after[1][3] == pytest.approx(before[1][3] + 3)


def test_drc_ignores_strokes_of_same_text_but_checks_neighbours():
    d = P.new_design("drc")
    d["texts"].append({"id": "t1", "layer": [11, 11, "LC"], "text": "88", "x": 0, "y": 0, "h": 10})
    msgs = drc.check(d)
    assert not any(m["kind"] in ("短路", "間距") for m in msgs)
    d["free"].append({"id": "e1", "layer": [11, 11, "LC"], "pts": sq(-1, -1, 30, 0.05), "kind": "rect"})
    assert any(m["kind"] == "短路" for m in drc.check(d))
    d["free"][0]["layer"] = [10, 10, "lc"]                            # 文字在別層：不算短路
    assert not any(m["kind"] == "短路" and "文字" in m["text"] for m in drc.check(d))


def test_text_cache_returns_same_polys():
    t = {"text": "X9", "x": 1, "y": 2, "h": 5}
    assert P.text_polys_of(t) is P.text_polys_of(dict(t))


# ---------------------------------------------------------------- 需要 Tk 模組（不開視窗）
tk_missing = False
try:
    import tkinter  # noqa: F401
except ImportError:
    tk_missing = True


@pytest.mark.skipif(tk_missing, reason="沒有 tkinter")
def test_new_builtin_shapes():
    from magic.gui import flake_shapes as FS
    assert abs(abs(geom.area(FS.donut_pts(0, 0, 10, 5, 512))) - math.pi * 75) < 0.1
    rr = FS.rounded_rect_pts(3, 4, 20, 10, 3, 0, 256)
    assert abs(abs(geom.area(rr)) - (200 - (4 - math.pi) * 9)) < 0.05
    b = geom.bbox(rr)
    assert np.allclose(b, (-7, -1, 13, 9), atol=1e-9)
    assert abs(abs(geom.area(FS.arc_pts(0, 0, 10, 5, 0, 90, 512))) - math.pi * 75 / 4) < 0.05
    assert abs(abs(geom.area(FS.arc_pts(0, 0, 10, 0, 0, 90, 512))) - math.pi * 25) < 0.05      # 扇形
    assert abs(abs(geom.area(FS.arc_pts(0, 0, 10, 5, 350, 10, 512))) - math.pi * 75 / 18) < 0.05  # 跨過 0°
    assert np.allclose(FS.rounded_rect_pts(0, 0, 4, 2, 0), geom.rect(0, 0, 4, 2))


@pytest.mark.skipif(tk_missing, reason="沒有 tkinter")
@pytest.mark.parametrize("ang,mir", [(0, False), (37.5, False), (90, True), (-120, True)])
def test_block_local_world_roundtrip(ang, mir):
    from magic.gui import flake_extra as FX
    inst = {"x": 12.5, "y": -7.0, "angle": ang, "mirror": mir}
    pts = np.array(sq(1, 2, 4, 3), float)
    w = P.inst_xform(inst)(pts)
    back = FX._inv_xform(inst)(w)
    assert np.allclose(sorted(map(tuple, np.round(back, 9))), sorted(map(tuple, np.round(pts, 9))))
    t = {"id": "t", "text": "R2", "x": 3, "y": 4, "h": 5, "angle": 15, "mirror": False, "layer": [11, 11, "LC"]}
    tw = FX._text_to_world(t, inst)
    local = TF.text_polys("R2", 3, 4, 5, None, 15, "ll", False)
    world = TF.text_polys("R2", tw["x"], tw["y"], 5, None, tw["angle"], "ll", tw["mirror"])
    for a, b in zip(local, world):
        A, Bw = P.inst_xform(inst)(a), np.asarray(b, float)
        dist = np.hypot(A[:, None, 0] - Bw[None, :, 0], A[:, None, 1] - Bw[None, :, 1]).min(axis=1)
        assert len(A) == len(Bw) and dist.max() < 3e-3          # 文字的點對齊到 1 nm
    tl = FX._text_to_local(tw, inst)
    assert abs(tl["x"] - 3) < 1e-6 and abs(tl["y"] - 4) < 1e-6 and abs(tl["angle"] - 15) < 1e-6 and not tl["mirror"]


@pytest.mark.skipif(tk_missing, reason="沒有 tkinter")
def test_layer_style_render_alpha_and_pattern():
    pytest.importorskip("PIL")
    from magic.gui import flake_style as FST
    assert FST.style_of({}) == (FST.DEFAULT_ALPHA, "solid")
    assert FST.style_of({"alpha": 2, "pattern": "??"}) == (1.0, "solid")
    poly = np.array(sq(10, 10, 50, 50), float)
    img = FST.render([("#ff0000", 0.5, "solid", [poly])], (64, 64))
    r, g, b, a = img.getpixel((30, 30))
    assert r == 255 and abs(a - 128) <= 1 and img.getpixel((2, 2))[3] == 0
    h = FST.render([("#0000ff", 1.0, "hatch", [poly])], (64, 64))
    al = [h.getpixel((x, 30))[3] for x in range(12, 48)]
    assert 0 in al and 255 in al                                     # 斜線：有填、有空
    assert FST.render([("#000000", 1.0, "none", [poly])], (64, 64)) is None
    assert FST.pattern_key(FST.pattern_label("dots")) == "dots"
