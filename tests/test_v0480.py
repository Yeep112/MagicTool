"""v0.48：髒東西自動找、沿長邊排 contact、末端圓角、製程規則（兩次曝光、外圍間距、marker 最多一根）。
全部用程式產生的合成資料。"""
import json
import math
import os

import numpy as np

from magic.layout import dirt as DT
from magic.layout import electrodes as E
from magic.layout import fabrules as FR
from magic.layout import flakes as FL
from magic.layout import geom, router
from magic.layout.shapes import Shape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C = np.array([5000.0, 5000.0])


def _photo(seed=0):
    """合成 OM 照片：紫色基板 + 一片綠色 flake + 漸層照明 + 五顆髒點（基板上三顆、flake 上兩顆）。"""
    rng = np.random.default_rng(seed)
    H, W = 600, 800
    img = np.zeros((H, W, 3), float) + np.array([95, 70, 185])
    img += rng.normal(0, 2.5, img.shape)
    fl = np.array([[200, 150], [600, 180], [560, 450], [220, 420]], float)
    m = FL.rasterize([fl], (H, W))
    img[m] = np.array([120, 205, 170]) + rng.normal(0, 2.5, (int(m.sum()), 3))
    img += np.linspace(-10, 10, W)[None, :, None]
    spots = [(100, 100, 4, (60, 40, 120)), (700, 500, 3, (150, 120, 200)), (650, 120, 2, (70, 50, 150)),
             (400, 300, 5, (90, 150, 120)), (300, 380, 3, (160, 230, 200))]
    yy, xx = np.mgrid[0:H, 0:W]
    for x, y, r, c in spots:
        img[(xx - x) ** 2 + (yy - y) ** 2 <= r * r] = c
    return np.clip(img, 0, 255).astype(np.uint8), fl, spots


def test_dirt_detect_on_substrate_and_flake():
    img, fl, spots = _photo()
    res = DT.detect(img, 0.2, edges=[fl])
    cs = [r["px"].mean(axis=0) for r in res]
    for x, y, r, _ in spots:
        assert any(math.hypot(c[0] - x, c[1] - y) < 3 for c in cs), f"沒找到 ({x}, {y})"
    assert len(res) == len(spots), "flake 的邊緣、角落不能被當成髒東西"
    big = next(r for r in res if math.hypot(*(r["px"].mean(axis=0) - (400, 300))) < 3)
    assert 2.5 < big["area"] < 6.0                       # 半徑 5 px × 0.2 µm → 約 3.1 µm²
    fewer = DT.detect(img, 0.2, edges=[fl], p={"k": 120})
    assert len(fewer) < len(res), "靈敏度調低要找到比較少"


def test_dirt_levels_and_merge():
    sq = lambda x: [[x, 0], [x + 1, 0], [x + 1, 1], [x, 1]]      # noqa: E731
    items = [{"pts": sq(0)}, {"pts": sq(10), "level": "must"}, {"pts": sq(20), "level": "ignore"}]
    must, soft, ign = DT.split(items, "soft")
    assert (len(must), len(soft), len(ign)) == (1, 1, 1)
    must, soft, ign = DT.split(items, "must")
    assert (len(must), len(soft), len(ign)) == (2, 0, 1)
    merged = DT.merge_near([{"pts": sq(0)}, {"pts": sq(0.1)}, {"pts": sq(5)}])
    assert len(merged) == 2


def test_rounded_tip():
    a = E.make_array(n=2, w=1.0, s=2.0, L=5.0, angle=0)
    sq = E.contact_poly(a, 0)
    a["tip_r"] = 0.5
    rd = E.contact_poly(a, 0)
    assert abs(geom.area(sq)) == 5.0
    assert abs(abs(geom.area(rd)) - (5.0 - 0.5 + math.pi * 0.25 / 2)) < 0.02, "半圓頭的面積"
    s0, e0 = E.segment(a, 0)
    assert rd[:, 1].min() >= s0[1] - 1e-9 and abs(rd[:, 1].max() - e0[1]) < 1e-9
    assert not geom.inside(rd, s0[0] - 0.49, s0[1] + 0.02), "角落要被切圓"
    route = [e0 + np.array([0, 20.0]), e0 + np.array([10, 60.0])]
    q = E.electrode_poly((s0, e0), 1.0, route, tip_r=0.5)
    q0 = E.electrode_poly((s0, e0), 1.0, route)
    assert abs(geom.area(q)) < abs(geom.area(q0)) and len(q) > len(q0)


def test_long_axis_and_comb():
    fl = geom.rect(100, 50, 40, 4, 30)                    # 40 × 4 µm、轉 30° 的 graphene
    c, ang, L, W = E.long_axis(fl)
    assert abs(ang - 30) < 1e-6 and abs(L - 40) < 1e-6 and abs(W - 4) < 1e-6
    for sides, n_arr in (("one", 1), ("two", 2)):
        arrs, info = E.comb(fl, n=5, w=1.0, s=2.0, overhang=1.0, sides=sides, tip_r=0.3)
        assert len(arrs) == n_arr and info["fit"]
        segs = [E.segment(a, i) for a in arrs for i in range(a["n"])]
        assert len(segs) == 5
        u = np.array([math.cos(math.radians(30)), math.sin(math.radians(30))])
        for s0, e0 in segs:
            d = (e0 - s0) / np.linalg.norm(e0 - s0)
            assert abs(d @ u) < 1e-6, "contact 要垂直長邊"
            assert abs(np.linalg.norm(e0 - s0) - 6.0) < 1e-6, "橫跨 flake、兩邊各超出 1 µm"
            assert not geom.inside(fl, *s0) and not geom.inside(fl, *e0)
            assert geom.inside(fl, *((s0 + e0) / 2))
        ts = sorted(((s0 + e0) / 2 - c) @ u for s0, e0 in segs)
        assert np.allclose(np.diff(ts), 3.0), "間距 = 寬 + 間距"
        assert all(a["tip_r"] == 0.3 for a in arrs)
    arrs1, _ = E.comb(fl, n=3, w=1.0, s=2.0, sides="two")
    assert arrs1[0]["angle"] % 360 != arrs1[1]["angle"] % 360, "兩邊交錯：一組往一邊、一組往另一邊"


def test_comb_avoids_dirt():
    fl = geom.rect(0, 0, 40, 4, 0)
    arrs, _ = E.comb(fl, n=3, w=1.0, s=2.0)
    s0, e0 = E.segment(arrs[0], 1)                         # 中間那條
    blob = geom.rect(*((s0 + e0) / 2), 0.6, 0.6)
    arrs2, info = E.comb(fl, n=3, w=1.0, s=2.0, avoid=[blob])
    assert info["hits"] == 0 and info["shift"] != 0
    for a in arrs2:
        for i in range(a["n"]):
            assert geom.poly_dist(E.contact_poly(a, i), blob) > 0


def _sh(ly, pts):
    return Shape(ly[0], ly[1], np.asarray(pts, float))


def test_fab_rules():
    A, Bl = (11, 11), (10, 10)
    r1 = geom.rect(0, 0, 10, 2)
    r2 = geom.rect(9, 0, 10, 2)                           # 和 r1 重疊
    # 不同層（不同次曝光）碰在一起 = 錯誤
    out = FR.check([_sh(A, r1), _sh(Bl, r2)])
    assert any(i["kind"] == "不同次曝光碰在一起" for i in out)
    # 同一次曝光（兩層設成同一次）：不算這個錯
    out = FR.check([_sh(A, r1), _sh(Bl, r2)], exposures={"11/11": 1, "10/10": 1})
    assert not any(i["kind"] == "不同次曝光碰在一起" for i in out)
    # 外圍間距：樣品周圍以外 < 2 µm 錯；在樣品周圍裡面不管
    a = geom.rect(100, 0, 50, 2)
    b = geom.rect(100, 3.5, 50, 2)                        # 中間只差 1.5 µm
    out = FR.check([_sh(A, a), _sh(A, b)], outer_space=2.0)
    assert any(i["kind"] == "外圍間距" for i in out)
    out = FR.check([_sh(A, a), _sh(A, b)], zone=(0, -50, 200, 50), outer_space=2.0)
    assert not any(i["kind"] == "外圍間距" for i in out), "樣品正上方照使用者判斷"
    out = FR.check([_sh(A, a), _sh(A, b)], zone=(0, -50, 110, 50), outer_space=2.0)
    assert any(i["kind"] == "外圍間距" for i in out), "伸出樣品周圍的那段還是要檢查"
    # marker：一根壓到可以；兩根壓同一個 = 錯誤
    mk = geom.rect(300, 0, 10, 10)
    l1, l2 = geom.rect(300, -3, 2, 20, 90), geom.rect(300, 3, 2, 20, 90)
    assert not FR.check([_sh(A, l1)], markers=[mk])
    out = FR.check([_sh(A, l1), _sh(A, l2)], markers=[mk], outer_space=0)
    assert any(i["kind"] == "marker 被兩根壓到" for i in out)
    # 髒東西
    out = FR.check([_sh(A, r1)], dirt=[geom.rect(0, 0, 0.5, 0.5)])
    assert any(i["kind"] == "壓到髒東西" for i in out)
    z = FR.sample_zone([{"role": "target", "pts": geom.rect(0, 0, 10, 10).tolist()},
                        {"role": "other", "pts": geom.rect(500, 0, 10, 10).tolist()}], 30)
    assert np.allclose(z, (-35, -35, 35, 35))
    assert FR.exposure_of(11, 11, {}) != FR.exposure_of(10, 10, {})


def _template():
    sh = []
    for i in range(-2, 3):
        for j in range(-2, 3):
            sh.append(Shape(1, 1, geom.rect(C[0] + 90 * i, C[1] + 90 * j, 10, 10)))
    for ang in (0, 90, 180, 270):
        local = np.array([(290, -15), (900, -120), (900, 120), (290, 15)])
        sh.append(Shape(1, 1, geom.rotate(local, ang) + C))
    return sh


def test_router_marker_last_resort_and_one_lead_per_marker():
    sh = _template()
    tips = E.find_tips(sh, C)
    markers = [s.pts for s in sh if max(np.ptp(s.pts, axis=0)) <= 100]
    metal = [(k, s.pts) for k, s in enumerate(sh) if max(np.ptp(s.pts, axis=0)) > 100]
    a = E.make_array(1, 1.0, 2.0, 2.0, 0, C[0], C[1] + 40)          # 往上直直出去：路上有 marker
    contacts = [{"key": "c0", "seg": E.segment(a, 0), "w": 1.0, "gap_near": 2.0}]
    up = max(range(len(tips)), key=lambda k: tips[k]["mid"][1])
    asg = {"c0": up}
    on_path = [k for k, m in enumerate(markers) if abs(geom.centroid(m)[0] - C[0]) < 1 and geom.centroid(m)[1] > C[1] + 40]
    assert on_path
    # 預設：能繞就不壓 marker
    res = router.suggest(contacts, tips, [], markers=markers, template_metal=metal, assignment=asg)
    assert "c0" in res["routes"], res["failed"]
    assert res["routes"]["c0"]["markers"] == [], "marker 是最後手段：繞得過去就不壓"
    # 不在乎 marker（成本 0）：直直壓過去
    res0 = router.suggest(contacts, tips, [], markers=markers, template_metal=metal, assignment=asg,
                          params={"marker_cost": 0})
    assert set(res0["routes"]["c0"]["markers"]) & set(on_path)
    # 已經有別根壓到那個 marker → 這一根就算成本 0 也不能再壓
    k0 = on_path[0]
    mb = geom.bbox(markers[k0])
    other = geom.rect(mb[2] + 2, (mb[1] + mb[3]) / 2, 4.5, 4)      # 從旁邊碰到 marker 的別根電極
    res1 = router.suggest(contacts, tips, [], metal=[other], markers=markers, template_metal=metal, assignment=asg,
                          params={"marker_cost": 0})
    assert "c0" in res1["routes"], res1["failed"]
    assert k0 not in res1["routes"]["c0"]["markers"], "一個 marker 只能被一根壓到"


def test_release_v0480():
    r = json.load(open(os.path.join(ROOT, "release.json"), encoding="utf-8"))
    ent = r if r["version"] == "0.48.0" else next(h for h in r["history"] if h["version"] == "0.48.0")
    txt = "".join(ent["notes"])
    assert "髒東西" in txt and "曝光" in txt and "marker" in txt and "圓角" in txt
    assert any(h["version"] == "0.47.0" for h in r["history"])
