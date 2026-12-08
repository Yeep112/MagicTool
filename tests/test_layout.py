"""Flake 定位與電極設計（magic/layout）：版圖讀寫、對位、contact、繞線、魔術棒、匯出。全部用合成的資料。"""
import math
import os

import numpy as np
import pytest

from magic.layout import affine, dxf, electrodes as E, flakes, gds, geom, layers, project, router, stage
from magic.layout.shapes import Shape, layer_name, parse_layer_name


# ---------------------------------------------------------------------------
# 合成的範本：10 mm 晶片、500 µm 視野框、marker、四條往外的引線（尖端朝中心）
# ---------------------------------------------------------------------------
C = np.array([5000.0, 5000.0])


def fake_template():
    sh = [Shape(0, 0, [(0, 0), (0, 10000), (10000, 10000), (10000, 0)], "0"),
          Shape(0, 0, geom.rect(C[0], C[1], 500, 500), "0")]
    for i in range(-2, 3):
        for j in range(-2, 3):
            sh.append(Shape(1, 1, geom.rect(C[0] + 90 * i, C[1] + 90 * j, 10, 10)))
    for ang in (0, 90, 180, 270):
        # 引線：尖端寬 30 µm、離中心 290 µm，往外變寬
        local = np.array([(290, -15), (900, -120), (900, 120), (290, 15)])
        sh.append(Shape(1, 1, geom.rotate(local, ang) + C))
    return sh


def test_layer_names():
    assert parse_layer_name("L3D0_hBN") == (3, 0, "hBN")
    assert parse_layer_name("L1D1") == (1, 1, "")
    assert parse_layer_name("L10D10_lc") == (10, 10, "lc")
    assert parse_layer_name("foo")[0] is None
    assert layer_name(4, 0, "graphene") == "L4D0_graphene"


def test_dxf_roundtrip(tmp_path):
    sh = fake_template() + [Shape(3, 0, [(1.2346, 2.0004), (5.1, 2.0), (5.1, 7.9)], "hBN")]
    p = str(tmp_path / "t.dxf")
    dxf.write(p, sh, [(12, 12, "LC")])
    txt = open(p, encoding="ascii").read()
    assert "AC1006" in txt and "L3D0_hBN" in txt and "L12D12_LC" in txt     # 沒有形狀的圖層也在圖層表
    back, ly = dxf.read(p)
    assert len(back) == len(sh)
    assert (12, 12, "LC") in ly and (3, 0, "hBN") in ly
    h = [s for s in back if s.layer == 3][0]
    assert np.allclose(h.pts[0], (1.235, 2.0), atol=1e-9)                   # 1 nm（小數第三位）


def test_dxf_lwpolyline_and_insert(tmp_path):
    p = tmp_path / "lw.dxf"
    lines = ["0", "SECTION", "2", "BLOCKS",
             "0", "BLOCK", "2", "SQ", "10", "0", "20", "0",
             "0", "LWPOLYLINE", "8", "L5D0_WTe2", "90", "4", "70", "1",
             "10", "0", "20", "0", "10", "2", "20", "0", "10", "2", "20", "2", "10", "0", "20", "2",
             "0", "ENDBLK", "0", "ENDSEC",
             "0", "SECTION", "2", "ENTITIES",
             "0", "INSERT", "8", "0", "2", "SQ", "10", "100", "20", "50", "50", "90",
             "0", "ENDSEC", "0", "EOF"]
    p.write_text("\n".join(lines), encoding="ascii")
    sh, ly = dxf.read(str(p))
    assert len(sh) == 1 and sh[0].layer == 5 and sh[0].name == "WTe2"
    b = geom.bbox(sh[0].pts)
    assert np.allclose(b, (98, 50, 100, 52), atol=1e-6)                       # 轉 90° 再平移


def test_gds_roundtrip(tmp_path):
    for v in (1.0, 0.001, 1e-9, 123.456, -2.5):
        assert math.isclose(gds.from_real8(gds.real8(v)), v, rel_tol=1e-12)
    sh = fake_template() + [Shape(4, 0, [(0.001, 0.002), (3.333, 0.0), (3.333, 4.4444)], "graphene")]
    p = str(tmp_path / "t.gds")
    gds.write(p, sh)
    back, ly, info = gds.read(p)
    assert len(back) == len(sh)
    assert math.isclose(info["dbu"], 0.001, rel_tol=1e-9)
    g = [s for s in back if s.layer == 4][0]
    assert np.allclose(g.pts, [(0.001, 0.002), (3.333, 0.0), (3.333, 4.444)], atol=1e-9)


def test_affine_three_points_and_checks():
    # 照片：0.1 µm/pixel、轉 3°、pixel y 向下
    th = math.radians(3)
    L = 0.1 * np.array([[math.cos(th), math.sin(th)], [math.sin(th), -math.cos(th)]])
    t = np.array([4800.0, 5300.0])
    true = affine.Affine(np.c_[L, t])
    px = np.array([(100, 120), (900, 140), (500, 700), (850, 650)])
    um = true(px)
    a = affine.Affine.solve(px[:3], um[:3])
    assert np.allclose(a(px), um, atol=1e-9)
    inf = a.info()
    assert math.isclose(inf["nm_per_px"], 100.0, rel_tol=1e-9) and not inf["mirrored"]
    ch = affine.checks(a, extra=(px[3], um[3]), scalebar=((px[0], px[0] + (100, 0)), 10.0))
    assert affine.worst(ch) == 0, ch
    # 打錯一個座標 → 比例或歪斜不對
    bad = um[:3].copy()
    bad[2] += (30, 0)
    ch2 = affine.checks(affine.Affine.solve(px[:3], bad), extra=(px[3], um[3]))
    assert affine.worst(ch2) == 2
    with pytest.raises(ValueError):
        affine.Affine.solve([(0, 0), (1, 1), (2, 2)], [(0, 0), (1, 1), (2, 2)])
    inv = a.inverse()
    assert np.allclose(inv(a(px)), px, atol=1e-9)


def test_stage_table_microscope_full():
    """v0.57：顯微鏡整張座標表（有 Objective X2000、Lens Z、Stage Z）→ 只取 X、Y 那兩欄。"""
    full = ("No.\tObjective\tX\tY\tLens Z\tStage Z\n"
            "1\tX2000\t-4239µm\t-8883µm\t1945\t42308\n"
            "2\tX2000\t2948µm\t-3171µm\t1945\t42308\n")
    for text in (full, full.replace("µm", ""), full.replace("\t", "  "),
                 "1 X2000 -4239µm -8883µm 1945 42308\n2 X2000 2948µm -3171µm 1945 42308\n",
                 "No1 X2000 X=-4239µm Y=-8883µm LensZ 1945\nNo2 X2000 X=2948 Y=-3171 StageZ 42308\n"):
        rows = stage.parse_table(text)
        assert [r[1:] for r in rows] == [(-4239.0, -8883.0), (2948.0, -3171.0)], (text, rows)
        ci, si = stage.guess_roles(rows)
        assert stage.relative(rows[ci][1:], rows[si][1:]) == (7187.0, 5712.0)
    assert stage.detect_unit(full) == "µm" and stage.detect_unit("a 1.2 mm 3.4 mm") == "mm"
    assert stage.detect_unit("a 1 2") is None
    ex = stage.explain((-4239, -8883), (2948, -3171))
    assert "7,187.000" in ex and "5,712.000" in ex


def test_box_corners():
    """v0.57：矩形 ↔ 左下 / 右上；點的順序不變。"""
    from magic.layout import coords
    pts = [(0, 10), (5, 10), (5, 0), (0, 0)]
    assert coords.is_box(pts) and coords.box_corners(pts) == (0.0, 0.0, 5.0, 10.0)
    assert coords.box_pts(pts, 1, 2, 7, 9) == [(1.0, 9.0), (7.0, 9.0), (7.0, 2.0), (1.0, 2.0)]
    assert not coords.is_box([(0, 0), (1, 1), (0, 2), (-1, 1)])     # 轉了 45°
    assert not coords.is_box([(0, 0), (1, 0), (1, 1)]) and not coords.is_box([])


def test_nice_step_auto_grid():
    """v0.58：格點「自動」的間距 = 1、2、5 × 10ⁿ 裡 ≥ 要求的最小那個（最小 1 nm）。"""
    from magic.layout.coords import nice_step
    assert [nice_step(v) for v in (0.0001, 0.003, 0.02, 0.07, 0.5, 1, 1.3, 4, 6, 30)] == \
        [0.001, 0.005, 0.02, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 50.0]


def test_stage_table():
    rows = stage.parse_table("chip corner\t12000.5\t3400.25\nsample: 14521.734, 5893.001\n")
    assert rows[0][0] == "chip corner" and rows[1][1] == 14521.734
    ci, si = stage.guess_roles(rows)
    assert (ci, si) == (0, 1)
    assert stage.relative(rows[ci][1:], rows[si][1:]) == (2521.234, 2492.751)
    assert stage.relative((1, 1), (3, 2), unit="mm", flip_x=True) == (-2000.0, 1000.0)


def test_layer_table_auto_number():
    t = layers.LayerTable()
    assert t.for_material("hBN")["layer"] == 3
    e = t.for_material("WTe2")
    assert e["layer"] == 5 and e["datatype"] == 0 and e["name"] == "WTe2"
    assert t.for_material("wte2") is e                                        # 記住、大小寫不管
    assert t.for_material("NbSe2")["layer"] == 6
    t.merge([(5, 0, "x"), (30, 0, "foo")])
    assert t.find(30, 0)["name"] == "foo"


def test_contact_array_trim():
    flake = geom.rect(0, 0, 10, 12)
    a = E.make_array(4, 1.0, 2.0, 2.0, 0, 0, 1.0)            # 從 y=1 往 +y
    assert len(E.contact_polys(a)) == 4
    offs = E.offsets(a)
    assert np.allclose(np.diff(offs), 3.0)                    # 等寬等距：中心距 = 寬 + 間距
    assert E.trim_to_flake(a, flake, overhang=1.0) == 4
    assert np.allclose(E.lengths(a), 6.0)                     # 到邊緣 5 µm + 超出 1 µm
    a["angle"] = 90                                           # 逆時針 90°：往 -x
    a["cx"], a["cy"] = -1.0, 0.0
    E.trim_to_flake(a, flake, overhang=0.5)
    assert np.allclose(E.lengths(a), 4.5)
    s, e = E.segment(a, 0)
    assert e[0] < s[0]
    E.unlock(a)
    a["widths"][0] = 2.0
    assert E.widths(a)[0] == 2.0 and E.widths(a)[1] == 1.0
    E.set_count(a, 6)
    assert a["n"] == 6 and len(E.lengths(a)) == 6
    hb = E.template_arrays("hall", 10, 20, 30)
    assert len(hb) == 4 and all(abs(x["cx"] - 10) < 10 for x in hb)
    t = E.to_template(hb, "my")
    again = E.from_template(t, 10, 20)
    assert np.allclose([x["cx"] for x in again], [x["cx"] for x in hb], atol=1e-3)


def test_tips_landing_and_electrode_polygon():
    sh = fake_template()
    tips = E.find_tips(sh, C)
    assert len(tips) == 4
    assert all(abs(t["width"] - 30) < 1e-6 for t in tips)
    t = max(tips, key=lambda t: t["mid"][1])                  # 上面那條
    U, entry, ax = E.landing(t, 100, 5)
    assert len(U) == 8 and abs(geom.area(U)) > 100 * 5
    # 入口在尖端外側 2.5 µm，方向指向引線
    assert np.isclose(np.linalg.norm(entry - np.array(t["mid"])), 2.5, atol=1e-6)
    assert ax @ (np.array(t["mid"]) - C) > 0
    seg = (C + (0, 0), C + (0, 5))
    route = [np.array(entry) - ax * 40, np.array(entry)]
    poly = E.electrode_poly(seg, 2.0, route, None, (U, entry, ax))
    assert _simple(poly), "電極多邊形自己交叉"
    assert geom.inside(poly, *(C + (0, 2)))                   # 包含 contact
    assert geom.inside(poly, *(np.array(t["P"]) + np.array(t["uP"]) * 50))   # 包含 U 的臂


def _simple(p):
    a = geom.arr(p)
    n = len(a)
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if geom.segments_intersect(a[i], a[(i + 1) % n], a[j], a[(j + 1) % n]):
                return False
    return True


def test_router_avoids_other_flakes():
    sh = fake_template()
    tips = E.find_tips(sh, C)
    target = geom.rect(C[0] + 20, C[1] + 10, 12, 6)
    a = E.make_array(3, 1.0, 2.0, 2.0, 0, C[0] + 20, C[1] + 11)
    E.trim_to_flake(a, target)
    b = E.make_array(2, 1.0, 3.0, 2.0, 180, C[0] + 20, C[1] + 9)
    E.trim_to_flake(b, target)
    contacts = [{"key": (x["id"], i), "seg": E.segment(x, i), "w": 1.0, "gap_near": x["s"]}
                for x in (a, b) for i in range(x["n"])]
    others = [geom.rect(C[0] + 20, C[1] + 70, 60, 14), geom.rect(C[0] + 110, C[1] - 30, 20, 40)]
    metal = [(k, s.pts) for k, s in enumerate(sh) if s.layer == 1 and max(np.ptp(s.pts, axis=0)) > 100]
    res = router.suggest(contacts, tips, others, target=target, template_metal=metal)
    assert len(res["routes"]) >= 4, res["failed"]
    for r in res["routes"].values():
        assert max(r["turns"] or [0]) <= 31
        assert r["clear"][0] >= router.DEFAULTS["flake_margin"] - 1.5
        assert _simple(r["poly"])
    # 兩條引線不能互相重疊
    polys = [r["poly"] for r in res["routes"].values()]
    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            assert geom.poly_dist(polys[i], polys[j]) > 0.5
    assert len(res["keepout"]) == 2


def test_magic_wand_and_auto_flakes():
    H, W = 200, 300
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (120, 90, 160)                        # SiO2 的紫色
    yy, xx = np.mgrid[:H, :W]
    blob = (xx - 100) ** 2 / 40 ** 2 + (yy - 90) ** 2 / 25 ** 2 < 1
    img[blob] = (105, 80, 150)                     # 對比很淡的 flake
    other = (xx > 220) & (xx < 260) & (yy > 140) & (yy < 170)
    img[other] = (90, 120, 120)
    img[10:22, 10:22] = (235, 215, 120)            # 金色 marker
    p = flakes.magic_wand(img, (100, 90), tol=8)
    assert p is not None
    A = abs(geom.area(p))
    assert abs(A - math.pi * 40 * 25) / (math.pi * 40 * 25) < 0.08
    found = flakes.auto_flakes(img, min_area_px=50)
    areas = sorted(abs(geom.area(q)) for q in found)
    assert len(found) == 2, areas                  # flake 兩個；金色 marker 不算
    ex = flakes.rasterize([p], img.shape)
    assert len(flakes.auto_flakes(img, min_area_px=50, exclude=ex)) == 1
    assert len(flakes.gold_blobs(img)) == 1


def test_project_export(tmp_path):
    from magic.fab import visual
    tpl_path = str(tmp_path / "tpl.dxf")
    dxf.write(tpl_path, fake_template(), layers.LayerTable().triples())
    tpl = project.Template(tpl_path)
    assert np.allclose(tpl.auto_center, C)
    d = project.new_design("t")
    d["template"]["path"] = tpl_path
    d["template"]["pos"] = [6000.0, 4000.0]               # 樣品在晶片上的位置
    off = project.template_offset(d, tpl)
    assert np.allclose(off, (1000, -1000))
    tips = project.placed_tips(d, tpl)
    assert len(tips) == 4
    d["flakes"].append({"id": "f1", "name": "graphene", "layer": [4, 0, "graphene"], "role": "target",
                        "pts": geom.rect(6010, 4005, 10, 5).tolist()})
    d["flakes"].append({"id": "f2", "name": "dust", "layer": [7, 0, "x"], "role": "other",
                        "pts": geom.rect(6100, 4100, 10, 5).tolist()})
    d["arrays"].append(E.make_array(2, 1, 2, 3, 0, 6010, 4005))
    a = d["arrays"][0]
    d["leads"][project.lead_key(a["id"], 0)] = {"pts": [E.segment(a, 0)[1].tolist(), [6009.5, 4100], [6009.5, 4200]],
                                                 "tip": tips[1]["id"]}
    res = project.export(d, str(tmp_path / "out"), "202 test", tpl, per_layer=True)
    for k in ("dxf", "gds"):
        assert os.path.getsize(res[k]) > 100
    back, ly = dxf.read(res["dxf"])
    assert any(s.layer == 11 for s in back) and any(s.layer == 4 for s in back)
    assert len(res["per_layer"]) == 2
    outs = visual.find_outlines(str(tmp_path / "out"))
    names = {o["name"] for o in outs}
    assert "graphene" in names and any(o["electrode"] for o in outs)
    assert "dust" not in names                                   # 外面的 flake 不寫 CSV
    p = project.save(d, str(tmp_path / "d" / ("x" + project.EXT)))
    d2 = project.load(p)
    assert d2["arrays"][0]["n"] == 2 and d2["template"]["pos"] == [6000.0, 4000.0]
    assert project.read_engauge_csv(res["csv"][0]) is not None


def test_export_keeps_empty_layers(tmp_path):
    """v0.58：匯出的 GDS 要有圖層表的每一層（沒形狀的層 = 不曝光的文字標籤）、一起寫 .lyp。"""
    from magic.layout.layers import LayerTable
    d = project.new_design()
    lt = LayerTable([{"layer": 0, "datatype": 0, "name": "0"}, {"layer": 1, "datatype": 1, "name": "marker"},
                     {"layer": 3, "datatype": 0, "name": "hBN"}, {"layer": 4, "datatype": 0, "name": "石墨烯"},
                     {"layer": 10, "datatype": 10, "name": "lc"}])
    d["layers"] = lt.to_list()
    d["free"].append({"id": "e1", "layer": [10, 10, "lc"], "kind": "rect",
                      "pts": [[0, 0], [10, 0], [10, 5], [0, 5]]})
    res = project.export(d, str(tmp_path), "t", None, csv_out=False, layers=lt)
    rd = gds.read_cells(res["gds"])
    top = rd["cells"][rd["top"]]
    have = {(s.layer, s.datatype) for s in top["shapes"]} | {(t[0], t[1]) for t in top["texts"]}
    for k in ((0, 0), (1, 1), (3, 0), (4, 0), (10, 10)):
        assert k in have, (k, have)
    labels = {(t[0], t[1]): t[2] for t in top["texts"]}
    assert labels[(3, 0)] == "3/0 hBN" and labels[(4, 0)] == "4/0"          # 中文名稱只寫編號（GDS 字串 ASCII）
    assert (10, 10) not in labels                                          # 有形狀的層不加標籤
    assert os.path.isfile(res["lyp"]) and "hBN 3/0" in open(res["lyp"], encoding="utf-8").read()
    # 有圖層對應：空的層也照換過的編號
    res2 = project.export(d, str(tmp_path / "m"), "t", None, csv_out=False, layers=lt, opts={"layer_map": {"3/0": "7/0"}})
    top2 = gds.read_cells(res2["gds"])
    t2 = top2["cells"][top2["top"]]["texts"]
    assert any(t[:2] == (7, 0) for t in t2) and not any(t[:2] == (3, 0) for t in t2)


def test_cad_command_loads_lyp(tmp_path):
    """v0.58：用 KLayout 開 GDS、旁邊有同名 .lyp → 一起載入（-l … -lx）。"""
    from magic.fab import cad
    g = tmp_path / "a.gds"
    g.write_bytes(b"")
    assert cad.command("/x/klayout_app.exe", str(g))[-1] == str(g)
    (tmp_path / "a.lyp").write_text("<layer-properties/>", encoding="utf-8")
    cmd = cad.command("/x/klayout_app.exe", str(g))
    assert cmd[-3:] == ["-l", str(tmp_path / "a.lyp"), "-lx"] or cmd[-4:] == ["--args", "-l", str(tmp_path / "a.lyp"), "-lx"]
    assert "-l" not in cad.command("/x/acad.exe", str(g))


def test_template_center_pick():
    """v0.59：框住幾個 marker → 合起來的外框中心；設計圖座標 → 範本座標（減掉平移）。"""
    sq = lambda cx, cy, a=2.0: Shape(1, 1, [[cx - a, cy - a], [cx + a, cy - a], [cx + a, cy + a], [cx - a, cy + a]])
    shapes = [sq(0, 0), sq(10, 0), sq(0, 10), sq(10, 10), sq(100, 100)]
    assert project.center_in_box(shapes, (-5, -5, 13, 14)) == (5.0, 5.0)          # 框歪的也是陣列正中心
    assert project.center_in_box(shapes, (12, 12, 13, 13)) is None
    d = project.new_design()
    d["template"]["center"] = [250.0, 250.0]
    d["template"]["pos"] = [7187.0, 5712.0]
    x, y = project.design_to_template(d, None, 7187.0 + 3.0, 5712.0 - 4.0)
    assert (round(x, 6), round(y, 6)) == (253.0, 246.0)
