"""v0.41：圖層面板（花紋、線型、順序、群組、.lyp）、路徑端點、字型（小寫、方塊字、系統字型）、匯出合併筆畫、參數化形狀。
全部用程式產生的合成資料，不需要開視窗。"""
import os

import numpy as np
import pytest

from magic.layout import boolean as B
from magic.layout import geom, lyp, offset
from magic.layout import project as P
from magic.layout import textfont as TF
from magic.layout.layers import LayerTable
from magic.layout.shapes import Shape


# ---------------------------------------------------------------- 圖層
def test_layer_order_groups_roundtrip():
    lt = LayerTable()
    assert not lt.custom
    lt.move(11, 11, 0)
    assert lt.custom and lt.index(11, 11) == 0
    assert lt.draw_order()[-1] == (11, 11), "列表最上面的畫在最上面（最後畫）"
    lt.set_group(10, 10, "電極")
    lt.set_group(11, 11, "電極")
    assert lt.groups() == ["電極"]
    lt2 = LayerTable(lt.to_list())
    assert lt2.custom and lt2.index(11, 11) == 0 and lt2.find(10, 10)["group"] == "電極"
    lt2.reset_order()
    assert not lt2.custom and lt2.index(0, 0) == 0
    lt2.set_group(10, 10, "")
    assert "group" not in lt2.find(10, 10)


def test_custom_color_kept_on_rename():
    lt = LayerTable()
    lt.set(3, 0, color="#123456", color_custom=True)
    lt.set(3, 0, name="hBN2")
    assert lt.find(3, 0)["color"] == "#123456"


def test_lyp_roundtrip(tmp_path):
    ents = [
        {"layer": 11, "datatype": 11, "name": "LC", "color": "#5b9bd5", "pattern": "hatch", "width": 2, "line": "dash",
         "group": "電極"},
        {"layer": 10, "datatype": 10, "name": "lc", "color": "#185fa5", "pattern": "cross", "group": "電極",
         "visible": False},
        {"layer": 3, "datatype": 0, "name": "hBN", "color": "#7f77dd", "pattern": "grid"},
    ]
    path = lyp.write(str(tmp_path / "a.lyp"), ents)
    with open(path, encoding="utf-8") as f:
        txt = f.read()
    assert "<group-members>" in txt and "11/11@1" in txt
    got = lyp.read(path)
    by = {(e["layer"], e["datatype"]): e for e in got}
    assert by[(11, 11)]["pattern"] == "hatch" and by[(11, 11)]["line"] == "dash" and by[(11, 11)]["width"] == 2
    assert by[(11, 11)]["group"] == "電極" and by[(10, 10)]["visible"] is False
    assert by[(3, 0)]["pattern"] == "grid" and by[(3, 0)]["color"] == "#7f77dd" and "group" not in by[(3, 0)]
    assert by[(11, 11)]["name"] == "LC", "名稱不要帶 11/11"


def test_lyp_bad_file(tmp_path):
    p = tmp_path / "x.lyp"
    p.write_text("<foo/>", encoding="utf-8")
    with pytest.raises(ValueError):
        lyp.read(str(p))
    p.write_text("not xml", encoding="utf-8")
    with pytest.raises(ValueError):
        lyp.read(str(p))


def test_patterns_all_render():
    pytest.importorskip("PIL")
    from magic.gui import flake_style as FST
    sq = [np.array([[2, 2], [30, 2], [30, 30], [2, 30]], float)]
    for k in FST.PATTERNS:
        img = FST._render([("#ff0000", 1.0, k, sq)], 40, 40)
        if k == "none":
            assert img is None
            continue
        a = np.asarray(img)[..., 3]
        assert a.max() > 0, k
        if k != "solid":
            assert 0 < (a > 0).mean() < (30 * 30 / 1600), f"{k} 要有空隙"
    assert FST.line_of({"width": 9, "line": "dot"}) == (4, FST.DASH["dot"])
    assert FST.line_of({}) == (1, None)


# ---------------------------------------------------------------- 路徑端點
@pytest.mark.parametrize("ends,area", [("flat", 20.0), ("square", 24.0), ("ext", 28.0)])
def test_path_ends_area(ends, area):
    p = offset.path_polygon([(0, 0), (10, 0)], 2.0, ends, (1, 3) if ends == "ext" else None)
    assert abs(abs(geom.area(p)) - area) < 1e-6


def test_path_round_end():
    p = offset.path_polygon([(0, 0), (10, 0)], 2.0, "round")
    assert abs(abs(geom.area(p)) - (20 + np.pi)) < 0.1


# ---------------------------------------------------------------- 字型
def test_lowercase_only_for_new_texts():
    old = TF.text_polys("abc", h=6)
    new = TF.text_polys("abc", h=6, font=TF.STROKE)
    up = TF.text_polys("ABC", h=6)
    assert len(old) == len(up) and all(np.shape(a) == np.shape(b) and np.allclose(a, b) for a, b in zip(old, up)), \
        "舊的文字照舊（大寫）"
    assert len(new) != len(up) or any(np.shape(a) != np.shape(b) or not np.allclose(a, b) for a, b in zip(new, up))
    g = TF.text_polys("g", h=6, font=TF.STROKE)
    assert min(geom.bbox(q)[1] for q in g) < -1, "g 有下伸"


def test_block_font():
    bm = TF.block_bitmap("H")
    assert len(bm) == 7 and all(len(r) == 5 for r in bm)
    assert bm[0][0] and bm[6][0] and bm[3][2] and not bm[6][2], "H：兩邊直的、中間一橫"
    ps = TF.text_polys("H1", 0, 0, 7.0, font=TF.BLOCK)
    bb = geom.bbox_union([geom.bbox(p) for p in ps])
    assert abs(bb[3] - 7.0) < 1e-6 and abs(bb[1]) < 1e-6, "字高 = 7 格"
    assert all(len(p) == 4 for p in ps), "都是長方形（曝光好做）"


def test_ttf_font_cap_height_and_holes():
    ps = TF.text_polys("HO", 0, 0, 10.0, font="DejaVu Sans")
    assert ps
    bb = geom.bbox_union([geom.bbox(p) for p in ps])
    assert abs((bb[3] - bb[1]) - 10.0) < 0.6, "大寫字高 = h"
    # O 有洞：切一刀接起來 → 一個多邊形，面積 = 外圈 - 洞
    o = TF.text_polys("O", 0, 0, 10.0, font="DejaVu Sans")
    assert len(o) == 1
    raw = TF.ttf_local("O", 10.0, "DejaVu Sans")[0][0]
    assert abs(geom.area(raw)) < (bb[3] - bb[1]) * 10, "洞有扣掉"


def test_chinese_text_never_disappears():
    ps = TF.text_polys("樣品", 0, 0, 10.0, font=TF.DEFAULT_FONT)
    assert len(ps) >= 1
    st = TF.text_polys("樣品", 0, 0, 10.0, font=TF.STROKE)
    assert len(st) == 2, "筆畫字沒有中文：畫成小框，不會不見"


def test_font_labels():
    assert TF.font_key(TF.font_label(TF.STROKE)) == TF.STROKE
    assert TF.font_key(TF.font_label(TF.BLOCK)) == TF.BLOCK
    assert TF.font_key("Arial") == "Arial" and TF.font_key("") == TF.DEFAULT_FONT


def test_text_cache_keys_font():
    t = {"id": "t1", "text": "A", "x": 0, "y": 0, "h": 7.0}
    a = P.text_polys_of(t)
    t2 = dict(t, font=TF.BLOCK)
    b = P.text_polys_of(t2)
    assert len(a) != len(b) or not all(np.allclose(x, y) for x, y in zip(a, b))


def test_merge_text_strokes():
    t = {"id": "t1", "text": "X", "x": 0, "y": 0, "h": 6.0, "layer": [11, 11, "LC"]}
    shapes = P.text_shapes({"texts": [t]})
    assert len(shapes) == 2, "X 是兩筆"
    merged = P.merge_text_strokes(shapes + [Shape(1, 1, [(50, 50), (60, 50), (60, 60), (50, 60)], "", tag="template")])
    tx = [s for s in merged if s.tag == "text"]
    assert len(tx) == 1, "交叉的兩筆合成一塊"
    a_sum = B.area([s.pts for s in shapes])                    # 兩筆面積相加（交叉的地方算兩次）
    a_one = max(B.area([s.pts]) for s in shapes)
    assert a_one < B.area([s.pts for s in tx]) < a_sum - 0.1, "合併後交叉的地方只算一次"
    assert any(s.tag == "template" for s in merged)


# ---------------------------------------------------------------- 參數化形狀
def test_param_shapes_regenerate_and_sync():
    pytest.importorskip("tkinter")
    from magic.gui import flake_shapes as FS
    v = {"dcx": "10", "dcy": "20", "dro": "5", "dri": "2", "dn": "48"}
    pm = FS.make_param("donut", v)
    pts = FS.param_points("donut", pm["v"])
    g = {"pts": geom.snap(np.asarray(pts, float)).tolist(), "param": pm}
    assert FS.param_sync(g)["v"]["dcx"] == "10"
    g["pts"] = (np.asarray(g["pts"]) + [3, -1]).tolist()          # 移動過：中心跟著改
    got = FS.param_sync(g)
    assert got is not None and float(got["v"]["dcx"]) == 13 and float(got["v"]["dcy"]) == 19
    g["pts"] = (np.asarray(g["pts"]) * 1.5).tolist()               # 縮放過：參數不能用了
    assert FS.param_sync(g) is None
    assert FS.param_points("donut", dict(v, dri="6")) is None, "內半徑要比外半徑小"
    t = FS.template_from(pm)
    assert t["v"]["dcx"] == "" and t["v"]["dro"] == "5"
    tc = FS.template_from(FS.make_param("corners", {"x0": "0", "y0": "0", "x1": "4", "y1": "2"}))
    assert tc["kind"] == "center" and tc["v"]["w"] == "4" and tc["v"]["h"] == "2"


def test_lyp_filehint_registered():
    from magic.gui import filehints as FH
    assert "*.lyp" in FH.get("lyp").types[0][1]


def test_new_buttons_have_tips():
    from magic.gui import guide
    for b in ("⇱ 匯入 .lyp", "⇩ 匯出 .lyp", "↑", "↓"):
        assert b in guide.TIPS["LayerDialog"], b
    for b in ("✓ 套用參數", "☆ 存成樣板"):
        assert b in guide.TIPS["Flake"], b
    assert "0.41.0" in guide.NEW


def test_release_notes():
    import json
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, "release.json"), encoding="utf-8") as f:
        r = json.load(f)
    ent = r if r["version"] == "0.41.0" else next(h for h in r["history"] if h["version"] == "0.41.0")
    assert len(ent["notes"]) >= 4
