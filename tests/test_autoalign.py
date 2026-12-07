"""Flake OM 照片自動對位（magic/layout/autoalign.py）：只用程式產生的合成照片。"""
import math
import types

import numpy as np
import pytest

from magic import testdata as TD
from magic.layout import autoalign as AA
from magic.layout import flakes as FL
from magic.layout.affine import Affine


def _img(path):
    from PIL import Image
    with Image.open(path) as im:
        return FL.as_rgb(np.asarray(im.convert("RGB")))

W, H = 640, 480
CORNERS = np.array([[0, 0], [W, 0], [W, H], [0, H]], float)


@pytest.fixture(scope="module")
def scene(tmp_path_factory):
    return TD.flake_multiscale(str(tmp_path_factory.mktemp("ms")))


def _err(M, truth):
    T = np.asarray(truth, float)
    a = CORNERS @ M[:, :2].T + M[:, 2]
    b = CORNERS @ T[:, :2].T + T[:, 2]
    return float(np.max(np.linalg.norm(a - b, axis=1)))


def test_scalebar_found_and_masked(scene):
    img = _img(scene["photos"][0])
    sb = AA.scalebar(img)
    assert sb is not None and sb["px"] > 20
    m = AA.overlay_mask(img.shape[:2], sb)
    assert (~m).any() and (~m).mean() < 0.1         # 只蓋掉右下角那一小塊（m = 留下來比對的地方）


def test_register_neighbouring_magnifications(scene):
    s = scene["scales"]
    imgs = [_img(p) for p in scene["photos"][:2]]
    r = AA.register(imgs[0], imgs[1], AA.scalebar(imgs[0]), AA.scalebar(imgs[1]))
    assert r["ok"] and r["score"] > 0.6
    assert r["k"] == pytest.approx(s[1] / s[0], rel=0.02)
    # new 的 pixel → ref 的 pixel → µm，應該和第二張的真值一樣
    aff = AA.compose(Affine(np.asarray(scene["affines"][0], float)), r["M"])
    assert _err(aff.M, scene["affines"][1]) < max(2 * s[1], 0.6) * 3


def test_design_marks_and_refine(scene):
    marks = AA.design_marks(scene["gold"])
    assert len(marks) >= 9
    img = _img(scene["photos"][0])
    sb = AA.scalebar(img)
    T = np.asarray(scene["affines"][0], float)
    # 從偏了一點的位置開始（平移 3 pixel、縮放 1%），精修要回到真值附近
    s = scene["scales"][0]
    bad = T.copy()
    bad[:, :2] *= 1.01
    bad[:, 2] += 3 * s
    r = AA.refine(img, Affine(bad), marks, sb)
    assert r is not None and r["n"] >= 6
    assert _err(r["aff"].M, T) < 2 * s


def test_auto_aligner_chain_all_magnifications(scene):
    """GUI 的 AutoAligner 核心（不開視窗）：最低倍率用形狀比對、其他倍率一張接一張配準。"""
    from magic.gui.flake_autoalign import AutoAligner
    shapes = [types.SimpleNamespace(pts=np.asarray(p, float)) for p in scene["gold"]]
    page = types.SimpleNamespace(app=None, st={}, photos=[],
                                 d={"template": {"pos": [5000.0, 5000.0]}, "photos": []},   # flake_multiscale 的中心
                                 placed=lambda: [(sh, None) for sh in shapes])
    aa = AutoAligner.__new__(AutoAligner)
    aa.page, aa.app, aa.busy, aa.cands, aa.cand_i, aa.cand_photo = page, None, False, [], 0, None
    des = aa.design()
    assert des["marks"] and des["radius"] > 0
    jobs = [(f"p{k}", p, f"om_{k}", None) for k, p in enumerate(scene["photos"])]
    res = aa._chain(jobs, des, {}, None)
    assert res["ok"], res
    for k, (pid, *_rest) in enumerate(jobs):
        r = res["results"][pid]
        s = scene["scales"][k]
        assert _err(r["aff"].M, scene["affines"][k]) < max(2 * s, 0.6), (k, r["method"])
    assert res["results"]["p0"]["n"] >= 9           # 低倍率：用到很多 marker


def test_pick_points_spread():
    pts = [((x, y), (x, y)) for x in range(0, 100, 10) for y in range(0, 100, 10)]
    got = AA.pick_points(pts, 4)
    px = np.array([p for p, _ in got], float)
    # 三點不在一條線上
    a, b, c = px[:3]
    area = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2
    assert area > 1000
    assert len({tuple(p) for p in px}) == 4


def test_similarity_recovers_transform():
    rng = np.random.default_rng(3)
    px = rng.uniform(0, 600, (12, 2))
    ang, s = math.radians(1.5), 0.37
    R = s * np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]])
    flip = np.c_[px[:, 0], -px[:, 1]]                # 照片 y 向下、µm y 向上
    um = flip @ R.T + [1200.0, 3400.0]
    aff = AA.similarity(px, um)
    assert np.max(np.linalg.norm(aff(px) - um, axis=1)) < 1e-6


def test_single_photo_registers_to_aligned_photo(scene):
    """v0.53：自動對位這張時，先和已經對好的照片配準（格子狀的 marker 不會對錯格）；只靠形狀比對的不當參考。"""
    from magic.gui import flake_autoalign as FA
    shapes = [types.SimpleNamespace(pts=np.asarray(p, float)) for p in scene["gold"]]
    photos = [{"id": "p0", "path": scene["photos"][0], "name": "om_0", "affine": scene["affines"][0],
               "auto": {"method": "照片配準 + marker 精修", "n": 9}},
              {"id": "p1", "path": scene["photos"][1], "name": "om_1"}]
    page = types.SimpleNamespace(app=None, st={}, photos=[], d={"template": {"pos": [5000.0, 5000.0]}, "photos": photos},
                                 placed=lambda: [(sh, None) for sh in shapes])
    aa = FA.AutoAligner.__new__(FA.AutoAligner)
    aa.page, aa.app, aa.busy, aa.cands, aa.cand_i, aa.cand_photo = page, None, False, [], 0, None
    des = aa.design()
    refs = aa.ref_photos(photos[1])
    assert [r[2] for r in refs] == ["om_0"]
    reg = aa._register_refs(photos[1]["path"], refs, des)
    assert reg is not None and reg["ref"] == "om_0" and reg["method"].startswith("照片配準")
    s = scene["scales"][1]
    assert _err(reg["aff"].M, scene["affines"][1]) < max(2 * s, 0.6) * 3
    weak = dict(photos[0], auto={"method": "形狀比對", "n": 0})
    assert FA.weak_align(weak) and not FA.weak_align(photos[0])
    page.d["photos"] = [weak, photos[1]]
    assert aa.ref_photos(photos[1]) == [], "只靠形狀比對的照片不能當參考"


def test_low_mag_photo_registers_to_any_aligned_photo(scene):
    """v0.54：低倍率的照片（整個晶片）以前只和倍率最高的兩張比（差 10 倍以上，配不上）；
    現在每一張已經對好的都試，倍率接近的那一張配得上。"""
    from magic.gui import flake_autoalign as FA
    shapes = [types.SimpleNamespace(pts=np.asarray(p, float)) for p in scene["gold"]]
    photos = [{"id": "p0", "path": scene["photos"][0], "name": "om_0"}]
    for i in (1, 2, 3):
        photos.append({"id": f"p{i}", "path": scene["photos"][i], "name": f"om_{i}", "affine": scene["affines"][i],
                       "auto": {"method": "照片配準 + marker 精修", "n": 9}})
    page = types.SimpleNamespace(app=None, st={}, photos=[], d={"template": {"pos": [5000.0, 5000.0]}, "photos": photos},
                                 placed=lambda: [(sh, None) for sh in shapes])
    aa = FA.AutoAligner.__new__(FA.AutoAligner)
    aa.page, aa.app, aa.busy, aa.cands, aa.cand_i, aa.cand_photo = page, None, False, [], 0, None
    des = aa.design()
    refs = aa.ref_photos(photos[0])
    assert [r[2] for r in refs] == ["om_3", "om_2", "om_1"], "每一張已經對好的都要試（倍率高的先）"
    reg = aa._register_refs(photos[0]["path"], refs, des)
    assert reg is not None and reg["ref"] == "om_1", reg and reg.get("ref")
    s = scene["scales"][0]
    assert _err(reg["aff"].M, scene["affines"][0]) < max(2 * s, 0.6) * 3
    only_far = aa._register_refs(photos[0]["path"], refs[:2], des)            # 只和倍率高的比（以前）：分數比較差或配不上
    assert only_far is None or only_far["score"] <= reg["score"]
