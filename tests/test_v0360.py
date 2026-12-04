"""v0.36：範本形狀個別移動、照片微調 / 旋轉 / 回原位、倍率排序、框選幾何、單條 contact 轉角度。只用程式產生的合成資料。"""
import math

import numpy as np
import pytest

from magic.layout import electrodes as E
from magic.layout import project as P
from magic.layout.affine import Affine


def _photo(aligned=True, name="S1_100x", angle=2.0, um_px=0.05):
    ph = P.new_photo(f"/tmp/{name}.png", name)
    ph["size"] = [800, 600]
    if aligned:
        t = math.radians(angle)
        L = um_px * np.array([[math.cos(t), math.sin(t)], [math.sin(t), -math.cos(t)]])
        ph["affine"] = np.c_[L, [1000.0, 2000.0]].tolist()
        for i, px in enumerate([(10, 10), (700, 40), (300, 500)]):
            um = Affine(ph["affine"])(np.array(px, float))
            ph["points"][i] = {"px": list(px), "um": [float(um[0]), float(um[1])]}
    return ph


def test_rot_about_keeps_pivot_and_rotates_ccw():
    R = P.rot_about(90, (3.0, 4.0))
    assert np.allclose(R(np.array([3.0, 4.0])), [3.0, 4.0])
    assert np.allclose(R(np.array([4.0, 4.0])), [3.0, 5.0])      # 逆時針 90°：+x → +y
    assert np.allclose(P.shift(1, -2)(np.array([0.0, 0.0])), [1.0, -2.0])


def test_transform_photo_aligned_moves_points_and_resets():
    ph = _photo()
    A0 = [list(r) for r in ph["affine"]]
    um0 = [list(p["um"]) for p in ph["points"][:3]]
    P.transform_photo(ph, P.shift(2.0, -1.0))
    adj = P.photo_adjust(ph)
    assert adj and abs(adj["dx"] - 2) < 1e-9 and abs(adj["dy"] + 1) < 1e-9 and abs(adj["deg"]) < 1e-9
    assert np.allclose(ph["points"][0]["um"], np.array(um0[0]) + (2, -1), atol=1e-3)
    # 重算對位（用移過的對位點）：結果和移過的一樣
    again = P.solve_photo(dict(ph, points=[dict(p) for p in ph["points"]]))
    assert np.allclose(again.M, ph["affine"], atol=1e-3)
    # 繞左下角轉 30°：左下角不動
    ll = Affine(ph["affine"])(np.array([0.0, 600.0]))
    P.transform_photo(ph, P.rot_about(30, ll))
    assert np.allclose(Affine(ph["affine"])(np.array([0.0, 600.0])), ll, atol=1e-9)
    adj = P.photo_adjust(ph)
    assert abs(adj["deg"] - 30) < 1e-6
    assert abs(Affine(ph["affine"]).info()["angle"] - Affine(A0).info()["angle"] - 30) < 1e-6
    assert P.reset_photo_adjust(ph)
    assert np.allclose(ph["affine"], A0) and [p["um"] for p in ph["points"][:3]] == um0
    assert P.photo_adjust(ph) is None and not P.reset_photo_adjust(ph)


def test_adjust_record_ignored_after_realign():
    ph = _photo()
    P.transform_photo(ph, P.shift(1, 0))
    ph["affine"] = _photo(angle=5)["affine"]                 # 之後重新對位了：舊的微調紀錄不算
    assert P.photo_adjust(ph) is None
    P.transform_photo(ph, P.shift(0, 3))
    adj = P.photo_adjust(ph)
    assert abs(adj["dy"] - 3) < 1e-9 and abs(adj["dx"]) < 1e-9


def test_transform_unaligned_photo_uses_place():
    ph = _photo(aligned=False)
    assert P.photo_place(ph) is None
    P.transform_photo(ph, P.shift(5, 6))
    P.transform_photo(ph, P.rot_about(90, (5.0, 6.0)))
    assert ph.get("affine") is None and ph["place"]
    adj = P.photo_adjust(ph, origin=(0.0, 0.0))
    assert abs(adj["deg"] - 90) < 1e-9 and abs(adj["dx"] - 5) < 1e-9 and abs(adj["dy"] - 6) < 1e-9
    assert P.reset_photo_adjust(ph) and "place" not in ph


@pytest.mark.parametrize("name,mag", [("S1_100x", 100), ("flake 50X.jpg", 50), ("x20_a", 20), ("S3 100倍", 100),
                                      ("2x2 array", None), ("img_0012", None), ("5x", 5)])
def test_mag_from_name(name, mag):
    assert P.mag_from_name(name) == mag


def test_mag_order_highest_first_unknown_last():
    hi = _photo(name="a", um_px=0.05)
    lo = _photo(name="b", um_px=0.5)
    un = _photo(aligned=False, name="c")
    by_name = _photo(aligned=False, name="d_20x")
    sb = _photo(aligned=False, name="e")
    sb["scalebar"] = {"p1": [0, 0], "p2": [100, 0], "len": 10.0}       # 0.1 µm/px
    photos = [lo, un, hi, by_name, sb]
    order = P.mag_order(photos)
    assert order[0] == 2 and order[-1] == 1, order
    um, how = P.photo_um_px(sb, photos)
    assert how == "比例尺" and abs(um - 0.1) < 1e-12
    um, how = P.photo_um_px(by_name, photos)
    assert how == "檔名" and abs(um - P.UM_PX_K / 20) < 1e-12
    # 有檔名倍率又對過位的照片 → 用它校正檔名的換算
    cal = _photo(name="cal_50x", um_px=0.1)
    um, _ = P.photo_um_px(by_name, photos + [cal])
    assert abs(um - 0.1 * 50 / 20) < 1e-9


def test_placed_template_moves(tmp_path):
    from magic.testdata import flake_scene
    sc = flake_scene(str(tmp_path / "scene"))
    tpl = P.Template(sc["template"])
    d = P.new_design()
    d["template"]["pos"] = [6000.0, 4000.0]
    base = {s.meta["tpl_i"]: s.pts.copy() for s in P.placed_template(d, tpl) if s.tag == "template"}
    assert len(base) == 29                                           # 25 marker + 4 條外圍引線
    i = sorted(base)[3]
    d["template"]["moves"] = {str(i): [2.5, -1.0]}
    moved = {s.meta["tpl_i"]: s.pts for s in P.placed_template(d, tpl) if s.tag == "template"}
    assert np.allclose(moved[i], base[i] + (2.5, -1.0))
    assert all(np.allclose(moved[k], base[k]) for k in base if k != i)
    # 舊的設計檔沒有 moves：一樣能放
    d["template"].pop("moves")
    assert len(P.placed_template(d, tpl)) == len(base) + 1          # + 視野框


def test_in_box_window_and_crossing():
    pytest.importorskip("tkinter")
    from magic.gui.flake_select import box_of, in_box, segs_hit_box
    sq = np.array([(0, 0), (10, 0), (10, 10), (0, 10)], float)
    assert in_box(sq, (-1, -1, 11, 11))
    assert not in_box(sq, (5, -1, 20, 20))
    assert in_box(sq, (5, -1, 20, 20), crossing=True)                # 碰到就選
    assert in_box(sq, (2, 2, 3, 3), crossing=True)                   # 框整個在形狀裡
    assert not in_box(sq, (20, 20, 30, 30), crossing=True)
    assert segs_hit_box(sq, (-5, 4, 15, 6)) and not segs_hit_box(sq, (2, 2, 3, 3))
    line = np.array([(0, 0), (10, 10)], float)
    assert in_box(line, (4, 4, 6, 6), crossing=True, closed=False)
    assert box_of((3, 1), (0, 5)) == (0, 1, 3, 5)


def test_contact_tilts():
    a = E.make_array(n=3, w=1.0, s=2.0, L=10.0, angle=0.0)
    s0, e0 = E.segment(a, 1)
    assert np.allclose(e0 - s0, [0, 10])
    a["tilts"] = [0.0, 30.0, 0.0]
    s1, e1 = E.segment(a, 1)
    assert np.allclose(s1, s0), "繞陣列線上那一端轉"
    ang = math.degrees(math.atan2(e1[1] - s1[1], e1[0] - s1[0]))
    assert abs(ang - 120) < 1e-9
    poly = E.contact_poly(a, 1)
    w = np.linalg.norm(poly[0] - poly[3])
    assert abs(w - 1.0) < 1e-3, "轉了寬度不變"
    assert np.allclose(E.segment(a, 0)[1] - E.segment(a, 0)[0], [0, 10])
    E.set_count(a, 5)
    assert E.tilts(a) == [0.0, 30.0, 0.0, 0.0, 0.0]
    E.set_count(a, 2)
    assert E.tilts(a) == [0.0, 30.0]
    flake = np.array([(-20, -20), (20, -20), (20, 4), (-20, 4)], float)
    a2 = E.make_array(n=2, s=2.0, L=1.0, angle=0.0, overhang=0.0)
    a2["tilts"] = [0.0, 45.0]
    E.trim_to_flake(a2, flake, overhang=0.0)
    L = E.lengths(a2)
    assert abs(L[0] - 4.0) < 1e-3 and abs(L[1] - 4.0 * math.sqrt(2)) < 1e-3, L


def test_template_rotation_moves(tmp_path):
    from magic.testdata import flake_scene
    from magic.layout import geom
    sc = flake_scene(str(tmp_path / "scene"))
    tpl = P.Template(sc["template"])
    d = P.new_design()
    d["template"]["pos"] = [6000.0, 4000.0]
    base = {s.meta["tpl_i"]: s.pts.copy() for s in P.placed_template(d, tpl) if s.tag == "template"}
    i = sorted(base)[0]
    c0 = P.tpl_base_center(d, tpl, i)
    assert np.allclose(c0, base[i].mean(axis=0), atol=1e-6)
    pivot = (c0[0] + 10.0, c0[1])
    d["template"]["moves"] = {str(i): P.rotate_move(None, c0, 90.0, pivot)}
    pts = {s.meta["tpl_i"]: s.pts for s in P.placed_template(d, tpl) if s.tag == "template"}[i]
    want = geom.rotate(base[i], 90.0, center=pivot)
    assert np.allclose(np.sort(pts, axis=0), np.sort(want, axis=0), atol=2e-3)
    # 再平移、再轉：一樣等於直接對原本的形狀做那些轉換
    mv = d["template"]["moves"][str(i)]
    mv2 = P.rotate_move([mv[0] + 3.0, mv[1], mv[2]], c0, -30.0, (0.0, 0.0))
    d["template"]["moves"][str(i)] = mv2
    pts2 = {s.meta["tpl_i"]: s.pts for s in P.placed_template(d, tpl) if s.tag == "template"}[i]
    want2 = geom.rotate(want + (3.0, 0.0), -30.0, center=(0.0, 0.0))
    assert np.allclose(np.sort(pts2, axis=0), np.sort(want2, axis=0), atol=2e-3)
    assert abs(mv2[2] - 60.0) < 1e-9


def test_explode_keeps_every_contact():
    a = E.make_array(n=4, w=0.8, s=1.5, L=6.0, angle=33.0, cx=10.0, cy=-4.0, anchor="outer")
    a["tilts"] = [0.0, 5.0, -7.5, 0.0]
    a["lengths"] = [6.0, 7.0, 8.0, 9.0]
    parts = E.explode(a)
    assert [i for i, _ in parts] == [0, 1, 2, 3]
    for i, b in parts:
        assert b["n"] == 1 and b["group"] == a["id"] and b["id"] != a["id"]
        assert np.allclose(E.contact_poly(b, 0), E.contact_poly(a, i), atol=2e-3)
        assert np.allclose(E.outer_end(b, 0)[0], E.outer_end(a, i)[0], atol=2e-3)


def test_dxf_wide_lines_become_filled_polygons(tmp_path):
    from magic.layout import dxf
    L = ["0", "SECTION", "2", "ENTITIES",
         "0", "LWPOLYLINE", "8", "L1D1_lead", "90", "2", "70", "0", "43", "4.0", "10", "0", "20", "0", "10", "100", "20", "0",
         "0", "POLYLINE", "8", "L1D1_lead", "66", "1", "70", "0", "40", "2.0", "41", "2.0",
         "0", "VERTEX", "8", "L1D1_lead", "10", "0", "20", "50", "0", "VERTEX", "8", "L1D1_lead", "10", "50", "20", "50",
         "0", "SEQEND",
         "0", "LWPOLYLINE", "8", "L1D1_lead", "90", "5", "70", "0",
         "10", "0", "20", "200", "10", "5", "20", "200", "10", "5", "20", "205", "10", "0", "20", "205", "10", "0", "20", "200"]
    for a, b in (((0, 100), (10, 100)), ((10, 100), (10, 110)), ((10, 110), (0, 110)), ((0, 110), (0, 100)),
                 ((50, 100), (60, 105))):
        L += ["0", "LINE", "8", "L1D1_lead", "10", str(a[0]), "20", str(a[1]), "11", str(b[0]), "21", str(b[1])]
    L += ["0", "ENDSEC", "0", "EOF"]
    p = tmp_path / "t.dxf"
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    shapes, _ = dxf.read(str(p))
    closed = [s for s in shapes if s.closed]
    assert len(closed) == 4 and sum(1 for s in shapes if not s.closed) == 1
    wide = sorted(closed, key=lambda s: float(s.pts[:, 1].min()))[0]
    assert np.allclose([wide.pts[:, 1].min(), wide.pts[:, 1].max()], [-2, 2])          # 寬 4 µm 的線 → 4 µm 寬的長方形
    # 寫回 DXF：封閉的 POLYLINE（70 = 1）→ KLayout 讀成填滿的多邊形
    out = tmp_path / "o.dxf"
    dxf.write(str(out), closed)
    txt = out.read_text(encoding="ascii")
    assert txt.count("POLYLINE") == 4 and "\n70\n0\n" not in txt.split("ENTITIES")[1].split("VERTEX")[0]
