"""v0.39：Size（往外長 / 往內縮）、圓角、切開、拆開、轉回路徑、整層 Boolean、吸附、拖邊、範本形狀可以刪。
全部用程式產生的形狀，不需要開視窗。"""
import math

import numpy as np
import pytest

from magic.layout import boolean as B
from magic.layout import geom
from magic.layout import offset as O
from magic.layout import project as P
from magic.layout import snapping as SN


def sq(x0, y0, x1, y1):
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], float)


L_SHAPE = np.array([(0, 0), (10, 0), (10, 2), (2, 2), (2, 10), (0, 10)], float)


# ---------------------------------------------------------------- Size
@pytest.mark.parametrize("d,area", [(0.5, 55.0), (-0.5, 27.0), (2.0, 14 * 8)])
def test_offset_rectangle_miter(d, area):
    r = O.offset([sq(0, 0, 10, 4)], d)
    assert len(r) == 1 and abs(B.area(r) - area) < 1e-6
    b = geom.bbox(r[0])
    assert np.allclose(b, (-d, -d, 10 + d, 4 + d))


def test_offset_round_corners_area():
    r = O.offset([sq(0, 0, 10, 4)], 0.5, "round", n_arc=512)
    assert abs(B.area(r) - (40 + 0.5 * 28 + math.pi * 0.25)) < 1e-3


def test_offset_shrink_to_nothing_and_concave():
    assert O.offset([sq(0, 0, 10, 4)], -2.5) == []
    assert abs(B.area(O.offset([L_SHAPE], 1)) - 80.0) < 1e-6          # L 形往外 1 µm（直角）
    assert abs(B.area(O.offset([L_SHAPE], -0.5)) - 17.0) < 1e-6


def test_offset_merges_neighbours_and_keeps_holes():
    m = O.offset([sq(0, 0, 2, 2), sq(3, 0, 5, 2)], 0.6)
    assert len(m) == 1 and abs(B.area(m) - 19.84) < 1e-6
    ring = B.subtract([sq(0, 0, 10, 10)], [sq(3, 3, 7, 7)])            # 回字形（細縫接起來的洞）
    assert abs(B.area(O.offset(ring, 0.5)) - (121 - 9)) < 1e-6         # 外圈變大、洞變小
    assert abs(B.area(O.offset(ring, -0.5)) - (81 - 25)) < 1e-6


def test_offset_rotated_rectangle():
    p = geom.rect(5, 5, 8, 2, 30)
    r = O.offset([p], 0.5)
    assert abs(B.area(r) - 9 * 3) < 0.01                                 # 結果對齊 1 nm


# ---------------------------------------------------------------- 圓角、切開、拆開、轉回路徑
def test_round_corners_rect_and_short_edges():
    rr = O.round_corners(sq(0, 0, 10, 4), 1, n_arc=512)
    assert abs(B.area(rr) - (40 - (4 - math.pi))) < 1e-3
    tiny = O.round_corners(sq(0, 0, 1, 1), 5, n_arc=512)                # 半徑太大：最多用掉邊的一半 → 變成圓
    assert abs(B.area(tiny) - math.pi * 0.25) < 1e-2
    assert B.area(O.round_corners(L_SHAPE, 1, 0.5)) < 36                 # 凸角、凹角各自倒


def test_cut_and_separate():
    pieces = O.cut(sq(0, 0, 10, 4), (5, -1), (5, 5))
    assert sorted(round(B.area([p]), 6) for p in pieces) == [20.0, 20.0]
    assert len(O.cut(sq(0, 0, 10, 4), (20, -1), (20, 5))) == 1         # 沒切到
    diag = O.cut(sq(0, 0, 4, 4), (0, 0), (1, 1))                          # 斜的線（往兩邊延長）
    assert len(diag) == 2 and abs(B.area(diag) - 16) < 1e-6
    touching = B.union([sq(0, 0, 1, 1), sq(1, 1, 2, 2)])                 # 在一個點碰到 → 合併成一個
    assert len(touching) == 1 and len(O.separate(touching[0])) == 2
    ring = B.subtract([sq(0, 0, 10, 10)], [sq(3, 3, 7, 7)])
    assert len(O.separate(ring[0])) == 1                                 # 有洞的還是一塊


def test_to_path():
    cl, w = O.to_path(sq(0, 0, 10, 2))
    assert abs(w - 2) < 1e-9 and np.allclose(cl, [(0, 1), (10, 1)])
    poly = O.path_polygon([(0, 0), (10, 0), (10, 10), (20, 15)], 2)
    cl, w = O.to_path(poly)
    assert abs(w - 2) < 1e-6 and np.allclose(cl, [(0, 0), (10, 0), (10, 10), (20, 15)], atol=1e-6)
    assert O.to_path(np.array([(0, 0), (4, 0), (2, 3)], float)) is None


# ---------------------------------------------------------------- 整層 Boolean
def test_layer_ops_and_xor():
    A, Bp = [sq(0, 0, 2, 2)], [sq(1, 1, 3, 3)]
    assert abs(B.area(B.layer_op(A, Bp, "or")) - 7) < 1e-9
    assert abs(B.area(B.layer_op(A, Bp, "and")) - 1) < 1e-9
    assert abs(B.area(B.layer_op(A, Bp, "not")) - 3) < 1e-9
    assert abs(B.area(B.layer_op(A, Bp, "xor")) - 6) < 1e-9
    assert abs(B.area(B.layer_op(A, [], "not")) - 4) < 1e-9
    with pytest.raises(ValueError):
        B.layer_op(A, Bp, "nand")


def test_clusters_keep_far_shapes_apart():
    rng = np.random.default_rng(1)
    many = [sq(x, y, x + 1, y + 1) for x, y in rng.uniform(0, 500, (300, 2))]
    groups = B.clusters(many)
    assert sum(len(g) for g in groups) == 300
    u = B.fast_union(many)
    sub = [p for g in groups if len(g) > 1 for p in (many[i] for i in g)]
    assert len(u) == len(groups) or len(u) >= len(groups)                 # 分開的不會被接在一起
    assert abs(B.area(u) - B.area(B.fast_union(list(reversed(many))))) < 1e-6
    assert all(len(B.clusters([many[i] for i in g])) == 1 for g in groups if len(g) > 1) and sub is not None


def test_etch_mask_recipe():
    """etch mask = contact 長大 0.5 µm − marker：結果不碰到 marker、比 contact 大。"""
    contact = sq(0, 0, 10, 2)
    marker = sq(9, -5, 15, 5)
    res = B.layer_op(O.offset([contact], 0.5), [marker], "not")
    assert res and B.area(B.intersect(res, [marker])) < 1e-9
    assert abs(B.area(res) - (9.5 * 3)) < 1e-6


# ---------------------------------------------------------------- 吸附
def test_snapping_priority():
    P_ = [(sq(0, 0, 10, 4), True, True), (sq(8, 2, 14, 8), True, False)]
    assert SN.find(P_, 0.2, 0.1, 0.5)[2] == "vertex"
    assert SN.find(P_, 5.1, 0.2, 0.5)[:2] == (5.0, 0.0)
    assert SN.find(P_, 10.1, 2.1, 0.5)[2] in ("mid", "cross", "vertex")
    x, y, k = SN.find([(sq(0, 0, 10, 4), True, False), (sq(8, 2, 14, 8), True, False)], 10.05, 3.95, 0.3)
    assert k in ("cross", "vertex") and abs(x - 10) < 1e-9
    assert SN.find(P_, 3, 0.3, 0.5)[2] == "edge"
    assert SN.find(P_, 50, 50, 0.5) is None


# ---------------------------------------------------------------- 範本形狀可以刪、換 layer
class _Tpl:
    def __init__(self):
        from magic.layout.shapes import Shape
        self.shapes = [Shape(1, 1, sq(0, 0, 10, 10)), Shape(1, 1, sq(20, 0, 30, 10)), Shape(1, 1, sq(40, 0, 50, 10))]
        self.field = None
        self.path = "x.gds"


def test_template_edits(monkeypatch):
    d = P.new_design("t")
    tpl = _Tpl()
    monkeypatch.setattr(P, "template_offset", lambda d, tpl: np.zeros(2))
    d["template"]["edits"] = {"1": {"del": True}, "2": {"layer": [7, 0, "etch"]}}
    shown = P.placed_template(d, tpl)
    assert len(shown) == 2 and all(s.meta["tpl_i"] != 1 for s in shown)
    assert next(s for s in shown if s.meta["tpl_i"] == 2).layer == 7
    allp = P.placed_template(d, tpl, include_deleted=True)
    assert len(allp) == 3 and next(s for s in allp if s.meta["tpl_i"] == 1).meta.get("deleted")


# ---------------------------------------------------------------- 需要 Tk 模組（不開視窗）
tk_missing = False
try:
    import tkinter  # noqa: F401
except ImportError:
    tk_missing = True


@pytest.mark.skipif(tk_missing, reason="沒有 tkinter")
def test_move_edge_keeps_rectangle():
    from magic.gui import flake_edit as FE
    new, s = FE.move_edge(sq(0, 0, 10, 4).tolist(), 1, 3.0, 0.7)        # 右邊那條邊往外拖 3（y 的分量不算）
    assert abs(s - 3.0) < 1e-9 and np.allclose(new, [(0, 0), (13, 0), (13, 4), (0, 4)])
    new, _ = FE.move_edge(sq(0, 0, 10, 4).tolist(), 1, 3.0, 0.7, free=True)
    assert np.allclose(new[1], (13, 0.7)) and np.allclose(new[2], (13, 4.7))
    tri = [(0, 0), (10, 0), (5, 5)]
    new, _ = FE.move_edge(tri, 0, 0, -1)                                  # 底邊往外（往下）1：兩條斜邊方向不變
    assert np.allclose(new[0], (-1, -1)) and np.allclose(new[1], (11, -1))


@pytest.mark.skipif(tk_missing, reason="沒有 tkinter")
def test_shortcuts_and_labels():
    from magic.gui import flake_edit as FE
    keys = [k for _, k, _ in FE.SHORTCUTS]
    assert len(keys) == len(set(keys))
    for k in ("B", "P", "A", "T", "R", "L", "M", "O", "F2", "Shift+F2", "G"):
        assert k in keys
    assert FE.label_for("move_by") == "移動" and FE.label_for("沒有這個") == "編輯"
    assert abs(FE.angle_of((1, 0), (0, 0), (0, 1)) - 90) < 1e-9


@pytest.mark.skipif(tk_missing, reason="沒有 tkinter")
def test_ruler_formats():
    from magic.gui import flake_extra as FX
    assert FX.ruler_pts([[0, 0], [1, 1]]) == ("line", [(0, 0), (1, 1)])
    assert FX.ruler_pts({"kind": "angle", "pts": [[1, 0], [0, 0], [0, 1]]})[0] == "angle"
