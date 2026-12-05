"""v0.44：Flake 流暢度（範圍計算、設計規則檢查加快）；結果要和以前一樣。只用程式產生的合成資料。"""
import random

import numpy as np

from magic.layout import drc as DRC
from magic.layout import electrodes as E
from magic.layout import geom
from magic.layout import project as P


def test_arr_drops_closing_point_like_allclose():
    sq = [[0, 0], [1, 0], [1, 1], [0, 1]]
    assert len(geom.arr(sq + [[0, 0]])) == 4
    assert len(geom.arr(sq + [[1e-9, 0]])) == 4                 # 差一點點（和 np.allclose 一樣算同一點）
    assert len(geom.arr(sq + [[1e-3, 0]])) == 5
    assert len(geom.arr([[5, 5]])) == 1


def test_bbox_same_as_before():
    rnd = np.random.default_rng(3)
    for _ in range(50):
        p = rnd.normal(size=(rnd.integers(1, 12), 2)) * 100
        a = geom.arr(p)
        want = (a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max())
        assert np.allclose(geom.bbox(p), want)
        assert np.allclose(geom.bbox(p.tolist()), want)


def test_rect_width_exact_and_rotated():
    assert abs(DRC._min_width_estimate(geom.rect(0, 0, 10, 0.2)) - 0.2) < 1e-9
    assert abs(DRC._min_width_estimate(geom.rect(3, 4, 0.25, 7, 33)) - 0.25) < 1e-9
    # 不是矩形（平行四邊形）→ 照舊用柵格估計
    par = [[0, 0], [10, 0], [12, 1], [2, 1]]
    assert DRC._rect_width(geom.arr(par)) is None
    w = DRC._min_width_estimate(par)
    assert np.isfinite(w) and 0 < w < 1.3, w


def _naive_pairs(shapes, min_space):
    out = set()
    for i in range(len(shapes)):
        for j in range(i + 1, len(shapes)):
            dist = geom.poly_dist(shapes[i].pts, shapes[j].pts)
            if dist < min_space - 1e-9:
                out.add((i, j))
    return out


def test_spacing_check_finds_same_pairs_as_brute_force():
    rnd = random.Random(5)
    d = P.new_design()
    for k in range(60):
        x, y = rnd.uniform(0, 200), rnd.uniform(0, 200)
        d["free"].append({"id": E.new_id("e"), "layer": [11, 11, "LC"], "kind": "rect",
                          "pts": geom.rect(x, y, rnd.uniform(1, 8), rnd.uniform(1, 8)).tolist()})
    issues = DRC.check(d, None, 0.1, 2.0)
    got = sum(1 for r in issues if r["kind"] in ("間距", "短路"))
    shapes = P.electrode_shapes(d, [])
    assert got == len(_naive_pairs(shapes, 2.0))
    assert got > 0


def test_release_v0440():
    import json
    import os
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, "release.json"), encoding="utf-8") as f:
        r = json.load(f)
    ent = r if r["version"] == "0.44.0" else next(h for h in r["history"] if h["version"] == "0.44.0")
    assert len(ent["notes"]) >= 4
    assert any(h["version"] == "0.43.0" for h in r["history"]) or r["version"] == "0.43.0"
    from magic.gui import guide
    assert "0.44.0" in guide.NEW
