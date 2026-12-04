"""v0.27.0：離群 marker、避開分級參考厚度、繞線和盡量避開的、AFM 3D 高度（畫圖、高度平面、讀值、GIF）。只用合成資料。"""
import math
import time

import numpy as np
import pytest

from magic.afm import render3d as R
from magic.layout import autoalign as AA
from magic.layout import obstacles as OB


def _circle(c, r, n=36):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.c_[c[0] + r * np.cos(t), c[1] + r * np.sin(t)]


def _pairs(n=10, noise=0.05, seed=1):
    rng = np.random.default_rng(seed)
    px = rng.uniform(0, 600, (n, 2))
    A = np.array([[0.40, 0.01, 100.0], [0.005, -0.41, 900.0]])
    um = px @ A[:, :2].T + A[:, 2] + rng.normal(0, noise, (n, 2))
    return [{"px": p.tolist(), "um": q.tolist(), "on": True} for p, q in zip(px, um)]


def test_outliers_found_one_at_a_time():
    pairs = _pairs()
    assert AA.outliers(pairs) == []                         # 只有雜訊：沒有離群的
    pairs[3]["um"][0] += 2.0
    pairs[7]["um"][1] -= 1.2
    assert AA.outliers(pairs) == [3, 7]                     # 最離譜的先；第二個在拿掉第一個之後才看得出來
    assert AA.outliers(pairs, k=50) == []
    # 不到 1 個照片 pixel（0.4 µm）的不算離群
    small = _pairs()
    small[2]["um"][0] += 0.38
    assert AA.outliers(small) == []
    assert AA.outliers(small, min_px=0.2) == [2]
    # 至少留 4 個、最多拿掉 1/3
    few = _pairs(n=5)
    few[0]["um"][0] += 5
    assert AA.outliers(few) == [0]
    assert len(AA.outliers(_pairs(n=4))) == 0
    # 已經排除的不再算
    pairs[3]["on"] = False
    assert AA.outliers(pairs) == [7]


def test_thin_obstacles_downgrade():
    tgt = _circle((0, 0), 10)
    near = _circle((35, 0), 3)
    mid = _circle((80, 0), 3)
    f = {"id": "a", "role": "other", "pts": near.tolist()}
    assert OB.grade(f, tgt)["level"] == "must" and OB.grade(f, tgt)["thin"] is None
    f["om_t"] = 0.7                                          # 單層、雙層石墨烯：降一級
    g = OB.grade(f, tgt)
    assert g["level"] == "soft" and g["thin"] and "降一級" in g["why"] and "0.7" in g["thin_why"]
    f["thickness"] = 12.0                                    # 手動填的厚度優先
    assert OB.grade(f, tgt)["level"] == "must" and OB.grade(f, tgt)["thin"] is False
    m = {"id": "b", "role": "other", "pts": mid.tolist(), "om_C": [0.02, -0.05, 0.03]}   # 沒有厚度：對比很淡
    assert OB.grade(m, tgt)["level"] == "ignore"             # 盡量 → 不用
    assert OB.grade(m, tgt, {"thin_down": 0})["level"] == "soft"
    assert OB.grade(m, tgt, {"thin_contrast": 0.03})["level"] == "soft"   # 門檻改小：不算薄
    m["avoid"] = "must"                                      # 手動指定還是最優先
    assert OB.grade(m, tgt)["level"] == "must"
    must, soft, ign = OB.split3([f, m, {"id": "c", "role": "other", "pts": _circle((400, 0), 3).tolist()}], tgt)
    assert (len(must), len(soft), len(ign)) == (2, 0, 1)


def test_route_vs_soft_obstacles():
    route = np.array([[0, -1], [100, -1], [100, 1], [0, 1]], float)        # 一條往右的引線
    soft = [_circle((50, 0), 3), _circle((50, 20), 3), _circle((500, 0), 3)]
    r = OB.route_vs(route, soft)
    assert r["hits"] == [0] and r["near"][1] == 1 and r["near"][0] == pytest.approx(16.0, abs=0.2)
    assert OB.route_vs(route, [])["hits"] == [] and OB.route_vs(None, soft)["near"] is None


def _afm(n=160, h=20.0):
    yy, xx = np.mgrid[:n, :n]
    z = np.random.default_rng(3).normal(0, 0.3, (n, n))
    flake = (xx > n * .3) & (xx < n * .78) & (yy > n * .25) & (yy < n * .7)
    return z + h * flake, flake


def test_render3d_image_pick_and_top_view():
    z, flake = _afm()
    sc = R.Scene(z, 12.0, 12.0, "nm")
    r = R.render(sc, 320, 240, az=-55, el=32)
    arr = np.asarray(r["img"])
    assert arr.shape == (240, 320, 3)
    fg = np.any(arr != 255, axis=2).mean()
    assert 0.2 < fg < 0.95, fg                               # 有畫出東西、也沒有整張塗滿
    assert (r["idx"] >= 0).mean() > 0.15
    # 正上方看：和 2D 影像同一個方向（第 0 列在上面），每一點讀回去對得上
    top = R.render(sc, 300, 300, az=0, el=90, axes=False)
    vw = top["view"]
    for rr, cc in ((20, 20), (76, 86), (140, 30), (30, 140)):
        x, y = R._xy(sc, np.array(float(rr)), np.array(float(cc)))
        u, v, _ = vw.to_screen(np.array([float(x), float(y), float(vw.world_z(sc.z[rr, cc]))]))
        got = R.pick(top, u, v)
        assert got is not None and abs(got[0] - rr) <= 2 and abs(got[1] - cc) <= 2, (rr, cc, got)
    assert R.pick(top, 1, 1) is None                         # 背景
    # 第 0 列（y 最大）畫在螢幕上面
    _, v_top, _ = vw.to_screen(np.array([0.0, 6.0, 0.0]))
    _, v_bot, _ = vw.to_screen(np.array([0.0, -6.0, 0.0]))
    assert v_top < v_bot


def test_render3d_fast_enough_and_zscale():
    z, _ = _afm(n=256)
    sc = R.Scene(z, 10.0, 10.0, "nm")
    R.render(sc, 400, 300, n=110)                           # 暖身（色盤、字型）
    t = time.perf_counter()
    R.render(sc, 400, 300, n=110, az=-30)
    assert time.perf_counter() - t < 0.5
    assert sc.zfactor("auto") == pytest.approx(0.25 * 10.0 / ((sc.hi - sc.lo) * 1e-3))
    assert sc.zfactor(1) == 1.0
    assert R.nice(37) == 20 and R.nice(0.7) == 0.5 and R.fmt_len(0.25) == "250 nm" and R.fmt_len(12) == "12 µm"


def test_height_plane_and_auto_step():
    z, flake = _afm(h=20.0)
    st = R.auto_step(z)
    assert st["step"] == pytest.approx(20.0, abs=0.5) and st["frac"] == pytest.approx(flake.mean(), abs=0.02)
    s = R.plane_stats(z, 12.0, 12.0, st["h"], 1e-3)
    area = flake.mean() * 144.0
    assert s["area"] == pytest.approx(area, rel=0.03)
    assert s["volume"] == pytest.approx(area * (20.0 - st["h"]) * 1e-3, rel=0.08)      # µm³
    assert R.plane_stats(z, 12.0, 12.0, 1e6)["n"] == 0
    assert math.isnan(R.auto_step(np.full((4, 4), 3.0))["step"]) or R.auto_step(np.full((4, 4), 3.0))["step"] == 0


def test_turntable_gif(tmp_path):
    z, _ = _afm(n=96)
    sc = R.Scene(z, 8.0, 8.0, "nm")
    fr = R.turntable(sc, 160, 120, frames=4, n=60)
    p = R.save_gif(fr, str(tmp_path / "spin.gif"))
    from PIL import Image
    with Image.open(p) as im:
        assert im.n_frames == 4 and im.size == (160, 120)


def test_estimate_thickness_only_inside_calibration():
    pytest.importorskip("tkinter")
    from magic.gui.flake_avoid import estimate_t
    from magic.layout import om_thickness as OM
    cal = {"points": []}
    for t, c in ((0.34, (-0.05, -0.08, -0.02)), (0.68, (-0.10, -0.15, -0.04)), (1.02, (-0.15, -0.21, -0.06))):
        OM.add_point(cal, "graphene", t, c)
    assert 0.34 < estimate_t(cal, "graphene", (-0.07, -0.11, -0.03), None) < 0.68
    assert estimate_t(cal, "graphene", (0.5, 0.14, -0.6), None) is None      # 顏色差很多：多半不是石墨烯，不硬套
    assert estimate_t(cal, "hBN", (-0.07, -0.11, -0.03), None) is None       # 沒有這個材料的校正
    assert estimate_t(cal, "graphene", None, None) is None
