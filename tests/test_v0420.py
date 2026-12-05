"""v0.42：變數與公式、參數化元件（PCell）、更多形狀、打相對座標、對稱、偏移、漸變陣列。合成資料，不需要開視窗。"""
import math

import numpy as np
import pytest

from magic.layout import geom
from magic.layout import params as PR
from magic.layout import pcells as PC


# ---------------------------------------------------------------- 公式
@pytest.mark.parametrize("txt,want", [("2", 2), ("=2*3", 6), ("1,000", 1000), ("W*2", 4), ("sqrt(2)*W", 2 * math.sqrt(2)),
                                      ("gap + 0.5", 1.5), ("cos(60)", 0.5), ("max(W, 3)", 3), ("-W", -2), ("2**3", 8)])
def test_formulas(txt, want):
    assert abs(PR.evaluate(txt, {"W": 2, "gap": 1}) - want) < 1e-9


@pytest.mark.parametrize("bad", ["", "W*", "__import__('os')", "open('x')", "a.b", "[1]", "1/0", "9**999", "lambda: 1",
                                 "x" * 300, "沒有這個"])
def test_formulas_safe(bad):
    with pytest.raises(PR.FormulaError):
        PR.evaluate(bad, {"W": 2})


def test_resolve_chain_and_cycles():
    vals, errs = PR.resolve({"W": "2", "gap": "W/2", "L": "10*W + gap", "a": "b", "b": "a", "z": "nope*2"})
    assert vals == {"W": 2.0, "gap": 1.0, "L": 21.0}
    assert set(errs) == {"a", "b", "z"}
    assert PR.names_in("W*2 + sqrt(gap)") == {"W", "gap"}
    assert PR.valid_name("W_1") and PR.valid_name("寬") and not PR.valid_name("1W") and not PR.valid_name("sqrt")


# ---------------------------------------------------------------- 參數化元件
@pytest.mark.parametrize("kind", list(PC.PCELLS))
def test_pcells_generate(kind):
    vals = {f: float(v) for f, v in PC.defaults(kind).items()}
    ps = PC.generate(kind, vals, 100, 50, 0)
    assert ps and all(len(p) >= 3 and abs(geom.area(p)) > 0 for p in ps)
    c = np.mean(np.vstack(ps), axis=0)
    assert abs(c[0] - 100) < 30 and abs(c[1] - 50) < 30, "放在中心附近"
    ps2 = PC.generate(kind, vals, 100, 50, 90)
    a1 = sum(abs(geom.area(p)) for p in ps)
    a2 = sum(abs(geom.area(p)) for p in ps2)
    assert abs(a1 - a2) < 1e-3 * max(1, a1), "轉了面積不變"


def test_pcell_areas():
    hb = PC.generate("hallbar", {"L": 20, "W": 4, "arm_w": 1, "arm_l": 6, "n": 2, "pad": 8})
    assert len(hb) == 1 and abs(abs(geom.area(hb[0])) - 232) < 1e-6, "Hall bar 合成一塊、面積對"
    tl = PC.generate("tlm", {"n": 4, "cw": 2, "cl": 10, "g0": 1, "dg": 1})
    xs = sorted(geom.bbox(p)[0] for p in tl)
    gaps = [round(xs[i + 1] - xs[i] - 2, 6) for i in range(3)]
    assert gaps == [1, 2, 3], "TLM 間距 1、2、3"
    with pytest.raises(ValueError):
        PC.generate("hallbar", {"L": -1, "W": 4, "arm_w": 1, "arm_l": 6, "n": 2, "pad": 8})


# ---------------------------------------------------------------- 參數化形狀（要 Tk 才能載入 flake_shapes）
def test_param_shapes_formula_and_groups():
    pytest.importorskip("tkinter")
    from magic.gui import flake_shapes as FS
    vars_ = {"R": 5.0}
    ps = FS.param_polys("regpoly", {"pcx": "0", "pcy": "0", "pr": "R", "pn": "6", "pa": "0"}, vars_)
    assert len(ps) == 1 and len(ps[0]) == 6
    assert abs(max(np.hypot(*ps[0].T)) - 5) < 1e-6
    st = FS.param_polys("star", {"scx": "0", "scy": "0", "sro": "6", "sri": "2", "sn": "5", "sa": "0"})
    assert len(st[0]) == 10
    cr = FS.param_polys("cross", {"ccx": "0", "ccy": "0", "cl": "10", "cw": "2", "ca": "0"})
    assert abs(abs(geom.area(cr[0])) - (2 * 10 * 2 - 4)) < 1e-6
    for k in ("lshape", "tshape"):
        p_ = k[0]
        q = FS.param_polys(k, {p_ + "cx": "0", p_ + "cy": "0", p_ + "w": "8", p_ + "h": "8", p_ + "t": "2",
                               p_ + "a": "0"})
        assert q and abs(geom.area(q[0])) > 0
    tl = FS.param_polys("pc_tlm", {"n": "N", "cw": "2", "cl": "10", "g0": "1", "dg": "1", "x": "0", "y": "0",
                                   "angle": "0"}, {"N": 5})
    assert len(tl) == 5
    assert FS.param_polys("pc_tlm", {"n": "N", "cw": "2", "cl": "10", "g0": "1", "dg": "1", "x": "0", "y": "0",
                                     "angle": "0"}, {}) is None, "變數沒定義 → 算不出來"
    # 每一塊各自比對；移動過 → 中心跟著改
    pm = FS.make_param("pc_tlm", {"n": "3", "cw": "2", "cl": "10", "g0": "1", "dg": "1", "x": "0", "y": "0",
                                  "angle": "0"})
    polys = FS.param_polys(pm["kind"], pm["v"])
    g = {"pts": (np.asarray(polys[2]) + [5, 0]).tolist(), "param": dict(pm, part=2, pid="pc1")}
    got = FS.param_sync(g)
    assert got and float(got["v"]["x"]) == 5 and got["part"] == 2 and got["pid"] == "pc1"
    assert FS.field_default("pc_tlm", "n") == "6" and FS.field_default("cross", "cw") == "2"


# ---------------------------------------------------------------- 打座標、對稱、偏移
def _fd():
    pytest.importorskip("tkinter")
    from magic.gui import flake_draw as FD
    return FD


def test_parse_point():
    FD = _fd()
    assert FD.parse_point("10, 20") == (10, 20)
    assert FD.parse_point("@5,-2", (1, 1)) == (6, -1)
    x, y = FD.parse_point("@10<90", (0, 0))
    assert abs(x) < 1e-9 and abs(y - 10) < 1e-9
    x, y = FD.parse_point("W*2<0", (1, 1), {"W": 3})
    assert abs(x - 7) < 1e-9 and abs(y - 1) < 1e-9
    for bad, last in (("", None), ("abc", None), ("@1,2", None), ("1,2,3", None), ("@5<45", None)):
        with pytest.raises(ValueError):
            FD.parse_point(bad, last)


def test_mirror_and_parallel():
    FD = _fd()
    p = np.array([[1, 0], [3, 0], [3, 2]], float)
    m = FD.mirror_pts(p, "x", (0, 0))
    assert np.allclose(m[:, 0], [-1, -3, -3]) and np.allclose(m[:, 1], p[:, 1])
    assert FD.mirror_variants("xy") == ["x", "y", "xy"] and FD.mirror_variants("off") == []
    line = np.array([[0, 0], [10, 0], [10, 10]], float)
    par = FD.parallel_line(line, 1.0)
    assert np.allclose(par[0], [0, 1]) and np.allclose(par[-1], [9, 10]) and np.allclose(par[1], [9, 1])
    g = {"pts": [[0, 0], [4, 0], [4, 4], [0, 4]], "layer": [11, 11, "LC"]}
    out = FD.offset_shape(g, 1.0, n=2)
    assert len(out) == 2 and abs(geom.area(out[0][0])) > 16 and abs(geom.area(out[1][0])) > abs(geom.area(out[0][0]))
    gp = {"pts": [], "path": {"pts": [[0, 0], [10, 0]], "w": 1.0}, "layer": [11, 11, "LC"]}
    outp = FD.offset_shape(gp, 3.0, n=1, side="both")
    assert len(outp) == 2 and all(o[1] is not None for o in outp)
    ys = sorted(o[1]["pts"][0][1] for o in outp)
    assert ys == [-3, 3]


def test_graded_array_helpers():
    pytest.importorskip("tkinter")
    from magic.gui.flake_select import GroupSelect as Selection
    gr = Selection.array_grades(3, 2, 0.5, 1.0)
    assert gr[:2] == [(0.5, 1.0), (1.0, 2.0)] and len(gr) == 5
    q = Selection.grow_poly([[0, 0], [2, 0], [2, 4], [0, 4]], 0, 2, 0)
    b = geom.bbox(q)
    assert abs((b[2] - b[0]) - 4) < 1e-9 and abs((b[3] - b[1]) - 4) < 1e-9 and abs(b[0] + 1) < 1e-9


def test_release_and_tips():
    import json
    import os
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, "release.json"), encoding="utf-8") as f:
        r = json.load(f)
    ent = r if r["version"] == "0.42.0" else next(h for h in r["history"] if h["version"] == "0.42.0")
    assert len(ent["notes"]) >= 5
    from magic.gui import guide
    for b in ("ƒ 變數…", "⫽ 偏移…"):
        assert b in guide.TIPS["Flake"]
    assert "儲存這個變數" in guide.TIPS["VarDialog"] and "0.42.0" in guide.NEW
