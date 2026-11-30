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
