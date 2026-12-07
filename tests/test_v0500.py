"""v0.50：頂點座標貼上 / 複製、邊上加頂點、換圖層碰到另一次曝光（可以設成故意連在一起）、工具列圖示。
全部用程式產生的合成資料。"""
import json
import os

import numpy as np
import pytest

from magic.layout import coords as CO
from magic.layout import fabrules as FR
from magic.layout import geom
from magic.layout.shapes import Shape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_parse_xy_excel_tab_columns_and_header():
    txt = "x\ty\n0\t0\n10.5\t0\n1,234.5\t-3\n\n5\t8\n"
    assert CO.parse_xy(txt) == [(0, 0), (10.5, 0), (1234.5, -3), (5, 8)]


def test_parse_xy_other_separators():
    assert CO.parse_xy("1, 2\n3;4\n(5 6)\n7 8 9\n−1 2") == [(1, 2), (3, 4), (5, 6), (7, 8), (-1, 2)]
    assert CO.parse_xy("") == []
    assert CO.parse_xy("abc\n1\n") == []


def test_format_round_trip():
    pts = [(0.0, 0.0), (12.3456, -7.5), (3.0, 4.25)]
    back = CO.parse_xy(CO.format_xy(pts))
    assert np.allclose(back, pts)
    assert CO.format_xy(pts).count("\t") == 3


def test_insert_on_edge_projects_onto_edge():
    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    new, j = CO.insert_on_edge(sq, 0, (4, 3))
    assert j == 1 and len(new) == 5
    assert new[1] == (4.0, 0.0)                       # 投影到邊上（不是點的地方）
    new, j = CO.insert_on_edge(sq, 3, (-2, 6))       # 最後一條邊（封閉回到第一點）
    assert j == 4 and new[4] == (0.0, 6.0)
    assert CO.insert_on_edge(sq, 0, (0.0001, 1)) is None   # 太靠近頂點
    assert CO.insert_on_edge(sq, 9, (1, 1)) is None


def _free(i, ly, x0):
    return Shape(ly, ly, geom.rect(x0, 0, 10, 10), tag="free", meta={"id": f"g{i}"})


def test_cross_touches_and_allow():
    a = _free(1, 10, 0)            # 第 1 次曝光
    b = _free(2, 11, 10)           # 第 2 次曝光，剛好碰到 a
    c = _free(3, 11, 40)           # 離很遠
    shapes = [a, b, c]
    hits = FR.cross_touches(shapes)
    assert len(hits) == 1 and {hits[0]["ka"], hits[0]["kb"]} == {"free:g1", "free:g2"}
    assert FR.cross_touches(shapes, keys={"free:g3"}) == []
    assert len(FR.cross_touches(shapes, keys={"free:g2"})) == 1
    allow = [["free:g2", "free:g1"]]
    assert FR.cross_touches(shapes, allow=allow) == []
    # 同一次曝光（設定成一樣）就不算
    assert FR.cross_touches(shapes, exposures={"10/10": 1, "11/11": 1}) == []
    # 製程規則檢查也照「故意連在一起」
    errs = [i for i in FR.check(shapes) if i["level"] == "error"]
    assert errs
    errs2 = [i for i in FR.check(shapes, allow=allow) if i["level"] == "error"]
    assert len(errs2) == len(errs) - 1


def test_shape_key_and_params():
    s = Shape(1, 0, geom.rect(0, 0, 1, 1), tag="electrode", meta={"array": "A1", "i": 0})
    assert FR.shape_key(s) == "array:A1"
    assert FR.shape_key(Shape(1, 0, geom.rect(0, 0, 1, 1), tag="template")) is None
    d = {"fab": {"allow_touch": "壞掉"}}
    assert FR.fab_params(d)["allow_touch"] == []
    assert FR.pair_key("b", "a") == ("a", "b")


def test_tool_icons_draw():
    pytest.importorskip("PIL")
    from magic.gui import tool_icons as TI
    for n in TI.ICONS:
        im = TI.draw(n, 22)
        assert im.size == (22, 22)
        a = np.asarray(im)[:, :, 3]
        assert (a > 0).mean() > 0.08, n             # 真的有畫東西


def test_layer_number_parse():
    pytest.importorskip("tkinter")
    from magic.gui import flake_modes as FMo
    assert FMo.parse_layer_no("12") == (12, 0)
    assert FMo.parse_layer_no(" 12/3 ") == (12, 3)
    assert FMo.parse_layer_no("12 3") == (12, 3)
    assert FMo.parse_layer_no("a") is None
    assert FMo.parse_layer_no("70000") is None


def test_release_notes():
    with open(os.path.join(ROOT, "release.json"), encoding="utf-8") as f:
        r = json.load(f)
    vers = [r] + list(r.get("history", []))
    rec = next((h for h in vers if h.get("version") == "0.50.0"), None)
    assert rec is not None, "release.json 要有 0.50.0 的說明（目前版本或 history）"
    assert "工具列" in "".join(rec["notes"])
