"""AFM（magic/afm）：Park TIFF / .gwy 讀寫、平面與逐行校正、遮罩、去刮痕、profile、台階、直方圖厚度、粗糙度。全部合成資料。"""
import struct

import numpy as np
import pytest

from magic.afm import io, measure, process


def fake_surface(n=128, h=20.0, seed=1):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:n, :n]
    z = 0.05 * xx + 0.12 * yy                         # 傾斜
    flake = (xx > 40) & (xx < 100) & (yy > 30) & (yy < 90)
    z = z + h * flake
    z = z + rng.normal(0, 0.3, z.shape)
    z = z + rng.normal(0, 2.0, n)[:, None]            # 每一列的偏移（逐行掃描）
    return z, flake


def park_header(nx, ny, xreal, gain, unit="um", scanup=0, source="Z Height"):
    h = bytearray(580)
    struct.pack_into("<i", h, 0, 0)
    src = source.encode("utf-16-le")
    h[4:4 + len(src)] = src
    h[68:68 + 6] = "NCM".encode("utf-16-le")
    struct.pack_into("<4i", h, 92, 0, 0, nx, ny)
    struct.pack_into("<3i", h, 128, 1, scanup, 0)
    struct.pack_into("<6d", h, 140, xreal, xreal, 0, 0, 0.5, 1.0)
    struct.pack_into("<5d", h, 204, 0, 0, gain, 1.0, 0.0)
    u = unit.encode("utf-16-le")
    h[244:244 + len(u)] = u
    struct.pack_into("<i", h, 348, 2)
    return bytes(h)


def write_park(path, z_nm, xreal=10.0, gain=-14.0, scanup=0):
    from PIL import Image, TiffImagePlugin
    ny, nx = z_nm.shape
    raw = (z_nm / 1000.0 / gain).astype("<f4")
    if scanup:
        raw = raw[::-1]
    info = TiffImagePlugin.ImageFileDirectory_v2()
    info[50434] = raw.tobytes()
    info.tagtype[50434] = 7
    info[50435] = park_header(nx, ny, xreal, gain, scanup=scanup)
    info.tagtype[50435] = 7
    prev = Image.fromarray(np.uint8(np.clip((z_nm - z_nm.min()) / (np.ptp(z_nm) or 1) * 255, 0, 255)))
    prev.save(path, tiffinfo=info)


@pytest.mark.parametrize("scanup", [0, 1])
def test_park_tiff(tmp_path, scanup):
    z, _ = fake_surface(64)
    p = str(tmp_path / "202_261014_Z_Height_Forward_009.tiff")
    write_park(p, z, 12.0, scanup=scanup)
    im = io.read(p)
    assert im.shape == (64, 64) and im.unit == "nm" and im.channel == "Z Height"
    assert np.allclose(im.data, z, atol=1e-3)               # 方向和數值都對（scanup 會翻回來）
    assert abs(im.xreal - 12.0) < 1e-9 and abs(im.dx - 12.0 / 64) < 1e-12
    n = io.parse_name(p)
    assert n["sample"] == "202" and n["date"] == "261014" and n["dir"] == "Forward" and n["num"] == "009"
    assert io.date_text("261014") == "2026-10-14"


def test_gwy_roundtrip(tmp_path):
    z, _ = fake_surface(32)
    im = io.Image(z, 5.0, 4.0, "nm", "Height")
    p = str(tmp_path / "x.gwy")
    io.write_gwy(p, im)
    back = io.read(p)
    assert np.allclose(back.data, z) and abs(back.xreal - 5.0) < 1e-9 and abs(back.yreal - 4.0) < 1e-9
    assert back.unit == "nm"


def test_process_recovers_height():
    z, flake = fake_surface()
    out, mask, log = process.process(z)
    assert "平面校正" in log[0]
    core = flake & ~np.roll(flake, 3, 0) == False  # noqa: E712
    sub = out[~mask]
    assert abs(np.median(sub)) < 0.05                       # 基板 = 0
    top = np.median(out[flake][5:-5])
    assert abs(top - 20.0) < 0.5, top
    ht = measure.histogram_thickness(out)
    assert ht["ok"] and abs(ht["thickness"] - 20.0) < 0.6
    # 沒有遮罩的話平面會被 flake 拉歪：平面校正不用遮罩、只做一次 → 誤差比較大
    out2, _, _ = process.process(z, {"mask": "none", "rows": "none"})
    assert np.std(out2[~flake]) > np.std(out[~flake])
    r = measure.roughness(out, ~mask)
    assert 0.2 < r["Rq"] < 0.6 and r["Ra"] < r["Rq"]
    assert core is not None


def test_three_point_and_poly():
    n = 50
    yy, xx = np.mgrid[:n, :n]
    z = 3 + 0.2 * xx - 0.1 * yy
    out = process.three_point(z, [(2, 2), (45, 5), (10, 40)])
    assert np.abs(out).max() < 1e-6
    zz = 0.01 * (xx - 25) ** 2 + 0.3 * yy
    out2, _ = process.poly_level(zz, 2)
    assert np.abs(out2).max() < 1e-6
    with pytest.raises(ValueError):
        process.three_point(z, [(0, 0), (1, 1), (2, 2)])


def test_scars():
    rng = np.random.default_rng(0)
    z = rng.normal(0, 0.2, (40, 60))
    z[20, 10:40] += 5.0
    out, n = process.remove_scars(z, 4, 8)
    assert n >= 1 and np.abs(out[20, 10:40]).max() < 1.5


def test_profile_and_step():
    z, flake = fake_surface()
    out, mask, _ = process.process(z)
    d, v = measure.profile(out, (10, 60), (120, 60), width=5, dx=0.1, dy=0.1)
    assert abs(d[-1] - 11.0) < 1e-6
    r = measure.step(d, v)
    assert r["ok"] and abs(abs(r["h"]) - 20.0) < 1.0
    m = measure.rect_mask(out.shape, 0, 0, 20, 20)
    assert m.sum() == 21 * 21


# ---------------------------------------------------------------------------
# v0.10.1：台階的細節（兩側基板拉成水平、框選平台、正反方向）
# ---------------------------------------------------------------------------
def _tilted_profile(h=50.0, slope=-0.4, top_slope=-0.1, seed=3):
    rng = np.random.default_rng(seed)
    d = np.linspace(0, 35, 400)
    top = (d > 10) & (d < 30)
    v = slope * d + h * top + top_slope * (d - 20) * top + rng.normal(0, 0.4, d.size)
    return d, v


def test_profile_step_baseline_removes_tilt():
    d, v = _tilted_profile()
    r = measure.profile_step(d, v, "baseline")
    assert r["ok"] and r["two_sided"] and r["method_used"] == "baseline"
    assert abs(r["h"] - 50.0) < 0.3, r["h"]
    assert abs(r["slope"] + 0.4) < 0.05                      # 沿著線的傾斜（nm/µm）
    res = v - r["base"]
    assert abs(np.median(res[r["left"]]) - np.median(res[r["right"]])) < 0.3   # 左右基板等高
    assert r["h_left"] > r["h_right"]                        # 頂面往右變低 → 左邊緣比較高
    assert abs((r["h_left"] - r["h_right"]) - 0.1 * 20) < 0.6
    assert r["excl"].any() and r["margin"] > 0
    c = measure.profile_step(d, v, "common")
    assert c["ok"] and abs(c["h"] - 50.0) < 1.0
    m = measure.profile_step(d, v, spans=[(1, 8, "sub"), (12, 28, "top"), (31, 34, "sub")])
    assert m["ok"] and m["manual"] and abs(m["h"] - 50.0) < 0.3
    one = measure.profile_step(d[d < 25], v[d < 25])         # 只有左邊有基板 → 改用共同斜率，並說明
    assert one["ok"] and one["method_used"] == "common" and "一邊" in one["reason"]


def test_box_step_plane():
    n = 120
    yy, xx = np.mgrid[:n, :n]
    z = 0.3 * xx - 0.2 * yy + 5
    flake = (xx > 40) & (xx < 80) & (yy > 40) & (yy < 80)
    z = z + 30 * flake + np.random.default_rng(1).normal(0, 0.3, z.shape)
    boxes = [("sub", 5, 5, 30, 30), ("sub", 90, 90, 115, 115), ("sub", 90, 5, 115, 30), ("top", 50, 50, 70, 70)]
    r = measure.box_step(z, boxes, dx=0.1, dy=0.1)
    assert r["ok"] and r["planar"] and abs(r["h"] - 30) < 0.1, r["h"]
    assert abs(r["slope_x"] - 3.0) < 0.05 and abs(r["slope_y"] + 2.0) < 0.05     # nm/µm
    assert r["spread"] < 0.2
    one = measure.box_step(z, boxes[:1] + boxes[3:], dx=0.1, dy=0.1)
    assert one["ok"] and not one["planar"] and "一個基板框" in one["reason"]
    assert not measure.box_step(z, boxes[:2])["ok"]


def test_process_info_and_ring(tmp_path):
    z, flake = fake_surface()
    info = {}
    out, mask, log = process.process(z, {"level": "ring"}, info)
    assert "flake 周圍" in log[0] and info["ring"] is not None
    sl = process.plane_slopes(info, 0.1, 0.1)
    assert sl is not None and abs(sl[0] - 0.5) < 0.05 and abs(sl[1] - 1.2) < 0.1      # 0.05、0.12 nm/pixel
    assert info["row_offsets"] is not None and len(info["row_offsets"]) == z.shape[0]
    assert abs(np.median(out[flake][5:-5]) - 20) < 0.6


def test_partner(tmp_path):
    a = tmp_path / "202_261014_Z_Height_Forward_008.tiff"
    b = tmp_path / "202_261014_Z_Height_Backward_008.tiff"
    a.write_bytes(b"x")
    assert io.partner_path(str(a)) is None
    b.write_bytes(b"x")
    assert io.partner_path(str(a)) == str(b) and io.partner_path(str(b)) == str(a)


# ---------------------------------------------------------------------------
# v0.10.2：厚度分布圖、平行線、三點校正的平均半徑
# ---------------------------------------------------------------------------
def test_thickness_map_wedge():
    n = 140
    yy, xx = np.mgrid[:n, :n]
    flake = (xx >= 40) & (xx < 100) & (yy >= 40) & (yy < 100)
    wedge = 10 + 10 * (xx - 40) / 60.0                       # 左邊 10 nm → 右邊 20 nm
    z = 0.2 * xx - 0.1 * yy + wedge * flake + np.random.default_rng(2).normal(0, 0.2, (n, n))
    z[70, 70] += 30                                          # 一顆灰塵（平滑後不應該被當成最厚）
    r = measure.thickness_map(z, flake, erode=2, smooth=1.5, dx=0.1, dy=0.1)
    assert r["ok"] and r["src"] == "flake 周圍一圈"
    assert abs(r["slope_x"] - 2.0) < 0.05 and abs(r["slope_y"] + 1.0) < 0.05
    assert abs(r["mean"] - 15.0) < 0.3, r["mean"]
    assert abs(r["tmax"] - 20.0) < 0.7 and abs(r["tmin"] - 10.0) < 0.7, (r["tmax"], r["tmin"])
    assert r["pos"]["max"][0] > 90 and r["pos"]["min"][0] < 50          # 最厚在右邊、最薄在左邊（col）
    assert abs(r["pos"]["avg"][0] - 70) < 4                              # 平均的位置在中間
    assert abs(r["area"] - (56 * 56) * 0.01) < 1.0
    sub = (xx < 30) | (xx > 110)
    r2 = measure.thickness_map(z, flake, sub=sub, dx=0.1, dy=0.1)
    assert r2["ok"] and r2["src"] == "基板框" and abs(r2["mean"] - 15.0) < 0.3
    big, others = measure.largest(flake | ((xx < 5) & (yy < 5)))
    assert big.sum() == flake.sum() and others.sum() == 25


def test_parallel_lines():
    lines = measure.parallel_lines(((10, 50), (90, 50)), 5, 4, (100, 100))
    assert len(lines) == 5
    rows = sorted(l[0][1] for _, l in lines)
    assert np.allclose(rows, [42, 46, 50, 54, 58])
    assert len(measure.parallel_lines(((10, 2), (90, 2)), 5, 4, (100, 100))) == 3     # 超出影像的不要


def test_three_point_radius():
    n = 60
    yy, xx = np.mgrid[:n, :n]
    rng = np.random.default_rng(5)
    z = 0.3 * xx + 0.1 * yy + rng.normal(0, 1.0, (n, n))
    pts = [(5, 5), (50, 8), (10, 50)]
    errs = {}
    for r in (0, 3):
        out = process.three_point(z, pts, r)
        errs[r] = np.std(out - (out.mean()))
        vals = [process.point_value(out, c, rr, r) for c, rr in pts]
        assert np.ptp(vals) < 1e-9                                          # 校正後三點一樣高
    assert errs[3] < errs[0]                                                # 平均半徑大 → 雜訊影響小
    assert process.point_value(np.arange(9.0).reshape(3, 3), 1, 1, 0) == 4.0
    assert abs(process.point_value(np.arange(9.0).reshape(3, 3), 1, 1, 1) - 4.0) < 1e-12


def test_thickness_map_edge_grow():
    """遮罩外擴的 pixel 要一起扣掉；最薄在斜坡上要警告。"""
    from scipy import ndimage
    from magic.afm import measure as M
    rng = np.random.default_rng(3)
    n = 100
    yy, xx = np.mgrid[:n, :n]
    d = np.minimum.reduce([xx - 30, 70 - xx, yy - 30, 70 - yy]).astype(float)
    z = np.clip(d / 4.0, 0, 1) * 20 + rng.normal(0, 0.2, (n, n))      # 斜坡 4 pixel
    flake = ndimage.binary_dilation(z > 10, iterations=2)
    bad = M.thickness_map(z, flake, erode=0, grow=0)
    assert bad["ok"] and bad["tmin"] < 15 and "min" in bad["at_edge"] and bad["edge_diff"] < -1
    good = M.thickness_map(z, flake, erode=3, grow=2)
    assert good["ok"] and good["tmin"] > 19 and good["at_edge"] == []
    assert abs(good["mean"] - 20) < 0.1


def test_max_rect():
    from magic.afm import measure as M
    a = np.zeros((20, 30), bool)
    a[2:8, 3:20] = True                     # 6 × 17 = 102
    a[10:19, 5:12] = True                   # 9 × 7 = 63
    assert M.max_rect(a) == (2, 3, 8, 20)
    assert M.max_rect(np.zeros((5, 5), bool)) is None
    yy, xx = np.mgrid[:40, :40]
    disk = (yy - 20) ** 2 + (xx - 20) ** 2 < 15 ** 2
    r0, c0, r1, c1 = M.max_rect(disk)
    assert disk[r0:r1, c0:c1].all() and (r1 - r0) * (c1 - c0) > 0.55 * disk.sum()


def test_rect_mask_centers():
    """框的邊剛好在 pixel 中心中間（x.5）時不會時進時出。"""
    from magic.afm import measure as M
    for c0 in range(2, 8):
        m = M.rect_mask((20, 20), c0 - 0.5, 3 - 0.5, c0 + 4 - 0.5, 9 - 0.5)   # 顯示座標 [c0, c0+4) × [3, 9)
        cols = np.flatnonzero(m.any(0))
        assert cols[0] == c0 and cols[-1] == c0 + 3 and m.sum() == 4 * 6, (c0, cols)
    assert M.rect_mask((10, 10), 3.2, 3.2, 3.4, 3.4).sum() == 1       # 小到沒有包含中心：取最近的一個


def test_auto_boxes():
    from scipy import ndimage
    from magic.afm import measure as M
    n = 120
    z = np.zeros((n, n))
    z[40:80, 30:70] = 20                                        # flake
    z[45:60, 84:92] = 15                                        # 右邊另一片小的
    mask = ndimage.binary_dilation(z > 5, iterations=2)
    r = M.auto_boxes(mask, gap=4, inset=3, grow=2)
    assert r["ok"] and r["n_others"] == 1, r
    tops = [b for b in r["boxes"] if b[0] == "top"]
    subs = [b for b in r["boxes"] if b[0] == "sub"]
    assert len(tops) == 1 and len(subs) == 4, r["boxes"]
    big = ndimage.binary_dilation(mask, iterations=4)
    for k, c0, r0, c1, r1 in r["boxes"]:
        part = mask[int(r0):int(r1), int(c0):int(c1)]
        if k == "top":
            assert z[int(r0):int(r1), int(c0):int(c1)].min() == 20 and part.all()
            assert c0 >= 30 + 3 and c1 <= 70 - 3            # 從 flake 真正的邊內縮
        else:
            assert not big[int(r0):int(r1), int(c0):int(c1)].any(), (k, c0, r0, c1, r1)
    # 量起來就是 20
    bx = [(k, c0 - 0.5, r0 - 0.5, c1 - 0.5, r1 - 0.5) for k, c0, r0, c1, r1 in r["boxes"]]
    res = M.box_step(z, bx, 0.1, 0.1, True, "median")
    assert res["ok"] and abs(abs(res["h"]) - 20) < 1e-6
    # 貼著影像左邊：左邊沒有基板框，說明原因
    z2 = np.zeros((n, n))
    z2[40:80, 0:40] = 20
    r2 = M.auto_boxes(z2 > 5, gap=4, inset=3)
    assert r2["ok"] and any(s == "left" and "邊緣" in why for s, why in r2["skipped"]), r2["skipped"]
    assert len([b for b in r2["boxes"] if b[0] == "sub"]) == 3
    # 沒有遮罩
    assert not M.auto_boxes(np.zeros((30, 30), bool))["ok"]


def test_history(tmp_path):
    from magic.afm.history import History
    p = str(tmp_path / "h.json")
    h = History(p)
    f = str(tmp_path / "a" / "901_Z_Height_Forward_001.tiff")
    snap = {"mode": "boxes", "boxes": [("sub", np.float64(1.5), 2, 10, 12)], "line": None, "width": np.int64(5),
            "flat": np.bool_(True)}
    h.set_last(f, (128, 128), snap)
    r = h.add(f, (128, 128), dict(snap, value=np.float64(20.03), how="平台框選", note="第一次"))
    assert h.save() and not h.dirty
    h2 = History(p)
    last = h2.get_last(f, (128, 128))
    assert last["mode"] == "boxes" and last["boxes"][0] == ["sub", 1.5, 2, 10, 12] and last["width"] == 5
    assert last["flat"] is True
    assert [x["id"] for x in h2.records(f, (128, 128))] == [r["id"]]
    # 資料夾搬家：檔名 + 大小一樣也找得到；大小不一樣就不是同一個
    g = str(tmp_path / "b" / "901_Z_Height_Forward_001.tiff")
    assert h2.get_last(g, (128, 128)) is not None and len(h2.records(g, (128, 128))) == 1
    assert h2.get_last(g, (256, 256)) is None and h2.records(g, (256, 256)) == []
    # 沒變就不重寫
    h2.dirty = False
    h2.set_last(f, (128, 128), snap)
    assert not h2.dirty
    h2.set_note(r["id"], "改備註")
    assert h2.get(r["id"])["note"] == "改備註" and h2.delete(r["id"]) and h2.records(f) == []
    # 壞掉的檔案不會讓程式出錯
    open(p, "w").write("{壞掉")
    assert History(p).records() == []
