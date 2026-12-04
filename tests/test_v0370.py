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
