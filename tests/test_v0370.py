"""v0.37：矩形 / 多邊形的幾何（判斷矩形、中心寬高角度、兩個角、貼上的座標）。不需要開視窗。"""
import math

import numpy as np
import pytest

pytest.importorskip("tkinter")
from magic.gui import flake_shapes as FS          # noqa: E402
from magic.layout import geom                     # noqa: E402


def test_rect_from_corners_any_order_and_square():
    a = FS.rect_from_corners((10, 5), (2, 9))
    assert np.allclose(a, [(2, 5), (10, 5), (10, 9), (2, 9)])
    assert geom.area(a) > 0                      # 逆時針
    sq = FS.rect_from_corners((0, 0), (3, -7), square=True)
    w, h = np.ptp(sq, axis=0)
    assert abs(w - 7) < 1e-12 and abs(h - 7) < 1e-12 and sq[:, 1].min() == -7 and sq[:, 0].max() == 7


@pytest.mark.parametrize("ang", [0.0, 15.0, -37.5, 90.0, 123.4])
def test_rect_params_roundtrip(ang):
    pts = geom.rect(12.5, -3.0, 30.0, 8.0, ang)
    assert FS.is_rect(pts)
    cx, cy, w, h, a = FS.rect_params(pts)
    assert abs(cx - 12.5) < 1e-9 and abs(cy + 3.0) < 1e-9 and abs(w - 30) < 1e-9 and abs(h - 8) < 1e-9
    assert abs(((a - ang) + 180) % 360 - 180) < 1e-9
    assert np.allclose(geom.rect(cx, cy, w, h, a), pts)


def test_is_rect_rejects_other_shapes():
    assert not FS.is_rect([(0, 0), (4, 0), (5, 3), (0, 3)])
    assert not FS.is_rect([(0, 0), (4, 0), (4, 3)])
    assert not FS.is_rect([(0, 0), (4, 0), (4, 3), (2, 4), (0, 3)])
    assert not FS.is_rect([(0, 0), (0, 0), (4, 3), (0, 3)])


def test_parse_coords_excel_and_text():
    txt = "x (µm)\ty (µm)\n1.5\t2\n3, 4.25\n(5; -6)\n\n7 8e-1\n1.5, 2\n"
    assert FS.parse_coords(txt) == [(1.5, 2.0), (3.0, 4.25), (5.0, -6.0), (7.0, 0.8)]
    assert FS.parse_coords("１,２\nabc") == [(1.0, 2.0)]          # 全形數字也可以
    assert FS.parse_coords("abc\n12") == []
    assert FS.parse_coords("10，20\n30，40") == [(10.0, 20.0), (30.0, 40.0)]


def test_grid_ortho_mirror_ellipse_path():
    assert FS.snap_grid(1.26, -0.74, 0.5) == (1.5, -0.5)
    assert FS.snap_grid(1.26, -0.74, 0) == (1.26, -0.74)
    assert np.allclose(FS.ortho((0, 0), (10, 3)), (10, 0))
    assert np.allclose(FS.ortho((1, 1), (1.5, 9)), (1, 9))
    q = FS.ortho((0, 0), (10, 9))
    assert abs(q[0] - q[1]) < 1e-9 and abs(q[0] - 9.5) < 1e-9          # 45°：投影長度
    sq = [(0, 0), (2, 0), (2, 1), (0, 1)]
    m = FS.mirror_pts(sq, "x", 5)
    assert np.allclose(sorted(map(tuple, m)), sorted([(10, 0), (8, 0), (8, 1), (10, 1)]))
    assert geom.area(m) * geom.area(sq) > 0                                 # 方向不變（點的順序反過來）
    m = FS.mirror_pts(sq, "y", 0)
    assert np.allclose(sorted(map(tuple, m)), sorted([(0, 0), (2, 0), (2, -1), (0, -1)]))
    e = FS.ellipse_pts(1, 2, 3, 1.5, n=200, deg=30)
    assert abs(abs(geom.area(e)) - math.pi * 3 * 1.5) < 0.01
    p = FS.path_polygon([(0, 0), (10, 0), (10, 10)], 2)
    b = geom.bbox(p)
    assert np.allclose(b, (0, -1, 11, 10)) and abs(abs(geom.area(p)) - 2 * 20) < 1e-6
    assert len(FS.path_polygon([(0, 0)], 2)) == 0


def test_mirror_array_matches_mirrored_contacts():
    import copy
    from magic.layout import electrodes as E

    def mir(P, axis, c):
        P = np.asarray(P, float).copy()
        if axis == "x":
            P[:, 0] = 2 * c - P[:, 0]
        else:
            P[:, 1] = 2 * c - P[:, 1]
        return P
    for uniform in (True, False):
        for axis in ("x", "y"):
            a = E.make_array(n=4, w=0.8, s=1.5, L=6, angle=33, cx=10, cy=-4)
            a["tilts"] = [0, 5, -7.5, 2]
            a["lengths"] = [6, 7, 8, 9]
            if not uniform:
                E.unlock(a)
                a["offsets"][1] += 0.7
            want = [mir(E.contact_poly(a, i), axis, 3.0) for i in range(4)]
            b = copy.deepcopy(a)
            remap = E.mirror_array(b, axis, 3.0)
            for i in range(4):
                assert np.allclose(np.sort(want[i], axis=0), np.sort(E.contact_poly(b, remap[i]), axis=0), atol=2e-3)
