"""v0.49：引線直接疊在外圍引線上、自動路線轉角圓弧、每組 contact 接自己的那片、匯出選存到哪裡。合成資料。"""
import json
import math
import os

import numpy as np

from magic.layout import electrodes as E
from magic.layout import geom, project as P, router
from magic.layout.shapes import Shape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C = np.array([5000.0, 5000.0])


def _template():
    sh = []
    for i in range(-2, 3):
        for j in range(-2, 3):
            sh.append(Shape(1, 1, geom.rect(C[0] + 90 * i, C[1] + 90 * j, 10, 10)))
    for ang in (0, 90, 180, 270):
        local = np.array([(290, -15), (900, -120), (900, 120), (290, 15)])
        sh.append(Shape(1, 1, geom.rotate(local, ang) + C))
    return sh


def test_landing_overlap():
    tips = E.find_tips(_template(), C)
    t = max(tips, key=lambda t: t["mid"][1])
    U, end, ax = E.make_landing(t, {"mode": "overlap", "ov": 25})
    assert U is None
    assert np.allclose(end, np.asarray(t["mid"]) + np.asarray(ax) * 25)
    U2, entry, _ = E.make_landing(t, {"mode": "U"})
    assert U2 is not None and len(U2) == 8
    seg = (C + (0, 0), C + (0, 5))
    poly = E.electrode_poly(seg, 1.0, [np.asarray(t["mid"]) - ax * 60, end], None, (None, end, ax))
    assert geom.inside(poly, *(np.asarray(t["mid"]) + ax * 12)), "引線要疊進外圍引線裡面"


def test_fillet():
    pts = [(0, 0), (10, 0), (10, 10)]
    f = geom.fillet(pts, 2.0)
    assert np.allclose(f[0], (0, 0)) and np.allclose(f[-1], (10, 10))
    assert len(f) > 3
    c = np.array([8.0, 2.0])                               # 圓心
    mid = f[1:-1]
    assert np.allclose(np.hypot(*(mid - c).T), 2.0, atol=1e-6), "轉角換成半徑 2 的圓弧"
    assert np.allclose(geom.fillet(pts, 0), pts)
    small = geom.fillet([(0, 0), (1, 0), (1, 1)], 5.0)      # 半徑太大 → 限制在段長的一半
    assert np.all(np.isfinite(small))


def _design_with_lead(mode="U", rnd=0.0):
    d = P.new_design()
    tips = E.find_tips(_template(), C)
    t = max(tips, key=lambda t: t["mid"][1])
    a = E.make_array(1, 1.0, 2.0, 4.0, 0, C[0], C[1] + 30)
    d["arrays"].append(a)
    s0, e0 = E.segment(a, 0)
    d["leads"][P.lead_key(a["id"], 0)] = {"pts": [e0.tolist(), [C[0] + 60, C[1] + 150], [C[0], C[1] + 250],
                                                  t["mid"]], "tip": t["id"]}
    d["landing"]["mode"] = mode
    d["route"]["round"] = rnd
    return d, tips


def test_electrode_shapes_modes():
    dU, tips = _design_with_lead("U")
    dO, _ = _design_with_lead("overlap")
    dR, _ = _design_with_lead("U", 8.0)
    sU = P.electrode_shapes(dU, tips)[0].pts
    sO = P.electrode_shapes(dO, tips)[0].pts
    sR = P.electrode_shapes(dR, tips)[0].pts
    assert len(sO) < len(sU), "直接疊上去：沒有 U 形"
    assert len(sR) > len(sU), "轉角圓弧：多了圓弧的點"


def test_router_per_contact_target_and_overlap():
    sh = _template()
    tips = E.find_tips(sh, C)
    metal = [(k, s.pts) for k, s in enumerate(sh) if max(np.ptp(s.pts, axis=0)) > 100]
    gr = geom.rect(C[0] - 20, C[1] + 20, 30, 4)
    ta = geom.rect(C[0] + 30, C[1] - 10, 6, 20)
    a = E.make_array(1, 1.0, 2.0, 2.0, 0, C[0] - 20, C[1] + 21)
    E.trim_to_flake(a, gr)
    b = E.make_array(1, 1.0, 2.0, 2.0, 0, C[0] + 30, C[1] - 5)
    E.trim_to_flake(b, ta)
    contacts = [{"key": "g", "seg": E.segment(a, 0), "w": 1.0, "gap_near": 2.0, "target": gr, "avoid_soft": [ta]},
                {"key": "t", "seg": E.segment(b, 0), "w": 1.0, "gap_near": 2.0, "target": ta, "avoid_soft": [gr]}]
    res = router.suggest(contacts, tips, [], template_metal=metal, landing={"mode": "overlap", "ov": 20})
    assert set(res["routes"]) == {"g", "t"}, res["failed"]
    for r in res["routes"].values():
        t = next(t for t in tips if t["id"] == r["tip"])
        end = np.asarray(t["mid"]) + np.asarray(t["axis"]) * 20
        assert np.linalg.norm(np.asarray(r["pts"][-1]) - end) < 1e-6, "直接疊上去：終點在引線裡面"
        assert r["landing"] is None


def test_release_v0490():
    r = json.load(open(os.path.join(ROOT, "release.json"), encoding="utf-8"))
    ent = r if r["version"] == "0.49.0" else next(h for h in r["history"] if h["version"] == "0.49.0")
    txt = "".join(ent["notes"])
    for k in ("存到哪裡", "直接疊", "圓弧", "參考圖", "兩片", "髒東西", "選取"):
        assert k in txt, k
    from magic.layout import dirt as DT
    assert set(DT.LEVELS) == {"must", "soft", "ignore"}
