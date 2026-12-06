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


class _FakeRoot:
    """假的 Tk root：after 排的工作在 pump() 時照時間跑（測卡頓紀錄，不用開視窗）。"""

    def __init__(self):
        self.jobs = []

    def after(self, ms, fn):
        import time
        self.jobs.append((time.monotonic() + ms / 1000, fn))
        return "j"

    def after_cancel(self, j):
        pass

    def pump(self, dur):
        import time
        end = time.monotonic() + dur
        while time.monotonic() < end:
            now = time.monotonic()
            due = [j for j in self.jobs if j[0] <= now]
            self.jobs = [j for j in self.jobs if j[0] > now]
            for _, fn in due:
                fn()
            time.sleep(0.01)


def test_stallwatch_records_even_when_stack_capture_is_slow(tmp_path, monkeypatch):
    """v0.44：舊電腦上抓堆疊要一秒多，畫面恢復了才抓好 → 以前這次停住就沒記到。"""
    import time

    from magic.gui import stallwatch as SW
    real = SW.stack_text
    monkeypatch.setattr(SW, "stack_text", lambda f, depth=14: (time.sleep(1.1), real(f, depth))[1])
    r = _FakeRoot()
    sw = SW.StallWatch(r, tmp_path / "stall.log")
    try:
        r.pump(0.5)
        n0 = len(sw.entries)
        time.sleep(1.6)
        r.pump(3.0)
        assert len(sw.entries) > n0
        assert sw.entries[-1][0] >= 1.5
    finally:
        sw.stop()


def test_stack_text_keeps_innermost_frames():
    import sys

    from magic.gui import stallwatch as SW

    def inner():
        return SW.stack_text(sys._getframe(), depth=3)
    txt = inner()
    assert "in inner" in txt and txt.count("File ") == 3


def test_release_v0450():
    import json
    import os
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, "release.json"), encoding="utf-8") as f:
        r = json.load(f)
    ent = r if r["version"] == "0.45.0" else next(h for h in r["history"] if h["version"] == "0.45.0")
    assert len(ent["notes"]) >= 4
    from magic.gui import guide
    assert "0.45.0" in guide.NEW


def test_rasterize_lines_only_outline():
    from magic.layout import flakes as FL
    m = FL.rasterize_lines([[(10, 10), (90, 10), (90, 90), (10, 90)]], (100, 100), width=3)
    assert m[10, 50] and m[50, 10] and not m[50, 50]


def test_release_v0460():
    import json
    import os
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, "release.json"), encoding="utf-8") as f:
        r = json.load(f)
    ent = r if r["version"] == "0.46.0" else next(h for h in r["history"] if h["version"] == "0.46.0")
    assert len(ent["notes"]) >= 3
    from magic.gui import guide
    assert "0.46.0" in guide.NEW
