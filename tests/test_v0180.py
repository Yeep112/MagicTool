"""v0.18：Raman 材料資料庫、mapping 讀檔、OM 拼接、框選找 flake、result.json 重現、快取上限、配色（都用合成資料）。"""
import json
import os

import numpy as np
import pytest


def test_material_db_and_layer_rules():
    from magic.raman import materials as M
    names = M.refresh_names()
    for want in ("MoS₂", "WS₂", "MoSe₂", "WSe₂", "NbSe₂（2H）", "TaS₂（2H）", "TaS₂（1T）", "hBN", "石墨烯 / 石墨"):
        assert want in names
    m = M.get("MoS₂")
    ok = dict(ok=True, snr=50.0, fwhm=4.0, height=1.0, area=1.0)
    assert M.layer_guess(m, {"A1g": dict(ok, pos=404.0), "E2g": dict(ok, pos=385.0)})[0] == "1 層"
    assert M.layer_guess(m, {"A1g": dict(ok, pos=405.2), "E2g": dict(ok, pos=383.6)})[0] == "2 層"
    assert M.layer_guess(m, {"A1g": dict(ok, pos=408.0), "E2g": dict(ok, pos=382.5)})[0].startswith("5 層以上")
    peaks, bad = M.parse_peaks_text("E2g 384 9 面內\nA1g(1) 72\n# 註解\n亂寫一行")
    assert [q["name"] for q in peaks] == ["E2g", "A1g(1)"] and peaks[1]["hw"] == 8.0 and bad == ["亂寫一行"]
    assert abs(M.shifted(M.get("石墨烯 / 石墨"), 1.959)[3]["pos"] - (2678 + 100 * (1.959 - 2.331))) < 1e-9


def test_user_material_overrides(tmp_path):
    from magic.raman import materials as M
    p = str(tmp_path / "m.json")
    M.save_user({"MoS₂": dict(main="A1g", peaks=[M._pk("E2g", 380, 8), M._pk("A1g", 410, 8)])}, p)
    mats = M.all_materials(M.load_user(p))
    assert mats["MoS₂"]["user"] and mats["MoS₂"]["peaks"][0]["pos"] == 380


def test_thickness_from_ratio():
    from magic.raman import materials as M
    d = {"points": []}
    for t in (5, 10, 30):
        M.add_cal(d, "hBN", "A", t, 0.006 * t)
    r = M.thickness_from_ratio(d, "hBN", "A", 0.006 * 20)
    assert r["ok"] and abs(r["t_nm"] - 20) < 1e-6
    assert not M.thickness_from_ratio(d, "hBN", "B", 0.1)["ok"]
    assert not M.thickness_from_ratio(d, "hBN", "A", 1.0)["ok"]          # 超出範圍
    M.add_cal(d, "hBN", "A", 60, 0.05)                                  # 干涉：比值變小 → 兩個可能
    r = M.thickness_from_ratio(d, "hBN", "A", 0.12)
    assert r["ok"] and len(r["all"]) == 2 and "干涉" in r["note"]


def test_map_formats(tmp_path):
    from magic.readers import load
    from magic.readers.raman_txt import sniff_map
    from magic.testdata import raman_map, raman_map_mos2, raman
    w = raman_map(str(tmp_path / "w.txt"), "wide")
    lg = raman_map(str(tmp_path / "l.txt"), "long")
    m2 = raman_map_mos2(str(tmp_path / "m.csv"))
    one = raman(str(tmp_path / "s.txt"))
    for path in (w, lg):
        ds = load(path, use_cache=False)
        mp = ds.header["map"]
        assert mp["cube"].shape == (16, 24, 450) and mp["w"][0] < mp["w"][-1]
    a = load(w, use_cache=False).header["map"]["cube"]
    b = load(lg, use_cache=False).header["map"]["cube"]
    assert np.allclose(a, b, atol=0.06)
    assert load(m2, use_cache=False).header["map"]["cube"].shape == (8, 12, 220)
    assert sniff_map(open(one, encoding="utf-8").read()) is None and "map" not in load(one, use_cache=False).header


def test_fast_peaks_matches_truth():
    from magic.raman.mapping import fast_peaks
    w = np.arange(1500.0, 1650.0, 1.0)
    pos = np.linspace(1570, 1595, 50)
    spec = np.stack([200 + 800 / (1 + ((w - p) / 7) ** 2) for p in pos])
    f = fast_peaks(w, spec, 1550, 1620)
    assert np.max(np.abs(f["pos"] - pos)) < 0.3 and np.all(np.abs(f["fwhm"] - 14) < 2.0)   # 快速法：範圍邊的尾巴讓寬度略小


def _tiles(tmp_path, noise=4.0):
    from PIL import Image
    from scipy import ndimage
    rng = np.random.default_rng(3)
    base = ndimage.gaussian_filter(rng.random((700, 1000)), 5)
    base = (base - base.min()) / (base.max() - base.min())
    img = np.clip(np.stack([base * 120 + 60, base * 90 + 80, 220 - base * 80], axis=-1), 0, 255).astype(np.uint8)
    paths, truth = [], []
    for y0 in (0, 250):
        for x0 in (0, 320, 560):
            t = img[y0:y0 + 420, x0:x0 + 440].astype(float) + rng.normal(0, noise, (420, 440, 3))
            fp = str(tmp_path / f"t{y0}_{x0}.png")
            Image.fromarray(np.clip(t, 0, 255).astype(np.uint8)).save(fp)
            paths.append(fp)
            truth.append((x0, y0))
    return img, paths, truth


def test_stitch(tmp_path):
    from PIL import Image
    from magic.layout import stitch as S
    img, paths, truth = _tiles(tmp_path)
    order = [4, 1, 5, 0, 3, 2]
    paths = [paths[i] for i in order]
    truth = [truth[i] for i in order]
    other = str(tmp_path / "other.png")
    Image.fromarray((np.random.default_rng(9).random((420, 440, 3)) * 255).astype(np.uint8)).save(other)
    r = S.stitch(paths + [other], max_side=300)
    assert r["excluded"] == [6] and len(r["used"]) == 6
    u0 = r["used"][0]
    for k in r["used"]:
        ex = (truth[k][0] - truth[u0][0], truth[k][1] - truth[u0][1])
        got = (r["pos"][k][0] - r["pos"][u0][0], r["pos"][k][1] - r["pos"][u0][1])
        assert abs(ex[0] - got[0]) < 1.5 and abs(ex[1] - got[1]) < 1.5, (k, ex, got)
    assert abs(r["size"][0] - 1000) <= 2 and abs(r["size"][1] - 670) <= 2
    out = S.save(r["image"], str(tmp_path / "mosaic.png"))
    m = np.asarray(Image.open(out)).astype(float)
    ox = int(round(r["pos"][u0][0] - truth[u0][0]))
    oy = int(round(r["pos"][u0][1] - truth[u0][1]))
    assert np.abs(m[oy + 20:oy + 650, ox + 20:ox + 980] - img[20:650, 20:980]).mean() < 6


def test_stitch_periodic_markers(tmp_path):
    """marker 陣列是週期的：最高的相位相關峰常常差一個週期；要靠重疊區裡不重複的東西（flake）選對。"""
    from PIL import Image
    from magic.layout import stitch as S
    from magic.testdata import flake_scene
    sc = flake_scene(str(tmp_path / "scene"))
    full = np.asarray(Image.open(sc["photo"]).convert("RGB")).astype(float)
    offs = ((400, 300), (0, 0), (400, 0), (0, 300))
    rng = np.random.default_rng(3)
    for sig in (0.0, 2.0):                                   # 同一張切的、每張各自有雜訊（像分開拍的）
        paths = []
        for k, (x0, y0) in enumerate(offs):
            t = full[y0:y0 + 420, x0:x0 + 560]
            if sig:
                t = t * (1 + 0.03 * rng.normal()) + rng.normal(0, sig, t.shape)
            fp = str(tmp_path / f"p{int(sig)}_{k}.png")
            Image.fromarray(np.clip(t, 0, 255).astype(np.uint8)).save(fp)
            paths.append(fp)
        r = S.stitch(paths)
        assert not r["excluded"]
        p0 = r["pos"][1]                                     # (0, 0) 那一張
        for k, (x0, y0) in enumerate(offs):
            got = (r["pos"][k][0] - p0[0], r["pos"][k][1] - p0[1])
            assert abs(got[0] - x0) < 1.5 and abs(got[1] - y0) < 1.5, (sig, k, got)


def test_find_flakes_in_box():
    from magic.layout import flake_find as FF, geom, om_thickness as OM
    sub = np.array([122.0, 92.0, 165.0])
    k = np.array([-0.006, 0.012, -0.009])
    img = np.zeros((600, 800, 3))
    img[:] = sub
    yy, xx = np.mgrid[:600, :800]
    for m, t in ((((xx - 250) / 80.) ** 2 + ((yy - 250) / 40.) ** 2 < 1, 8),
                 ((np.abs(xx - 500) < 60) & (np.abs(yy - 300) < 30), 25),
                 (((xx - 250) / 20.) ** 2 + ((yy - 250) / 10.) ** 2 < 1, 3)):
        img[m] = sub * (1 + k * t)
    img = np.clip(img + np.random.default_rng(1).normal(0, 2, img.shape), 0, 255).astype(np.uint8)
    cal = {"points": []}
    for t in (2, 5, 10, 20, 40):
        OM.add_point(cal, "hBN", t, k * t, setup="Olympus 100×")
    r = FF.find_in_box(img, (150, 150, 650, 560), cal, "hBN", "Olympus 100×", 5, 12)
    assert r["calibrated"]
    ts = sorted(round(f["t_nm"]) for f in r["flakes"])
    assert ts == [3, 8, 25], ts
    first = r["flakes"][0]
    assert first["in_range"] and abs(first["t_nm"] - 8) < 0.5 and abs(abs(geom.area(first["poly"])) - np.pi * 80 * 40) < 400
    r2 = FF.find_in_box(img, (150, 150, 650, 560), cal, "hBN", "別台顯微鏡")
    assert not r2["calibrated"] and len(r2["flakes"]) >= 2 and r2["flakes"][0]["t_nm"] is None
    with pytest.raises(ValueError):
        FF.find_in_box(img, (10, 10, 12, 12))


def test_om_setups_kept_apart():
    from magic.layout import om_thickness as OM
    d = {"points": []}
    for t in (5, 10, 20):
        OM.add_point(d, "hBN", t, (-0.004 * t, -0.006 * t, 0.002 * t), setup="A")
        OM.add_point(d, "hBN", t, (-0.010 * t, -0.002 * t, 0.004 * t), setup="B")
    c = (-0.04, -0.06, 0.02)
    assert abs(OM.estimate(d, "hBN", c, "A")["t_nm"] - 10) < 0.2
    assert OM.estimate(d, "hBN", c, "B")["note"]                     # 用 B 的校正：顏色離得很遠 → 提醒
    assert not OM.estimate(d, "hBN", c, "C")["ok"]
    assert OM.setups(d) == ["A", "B"]
    t, off = OM.estimate_many(d, "hBN", [c, (-0.08, -0.12, 0.04)], "A")
    assert np.allclose(t, [10, 20], atol=0.2)


def test_reproduce_locate(tmp_path):
    from magic.core import records, reproduce as RP
    d1 = tmp_path / "old"
    d1.mkdir()
    a = d1 / "a.dat"
    a.write_text("x1", encoding="utf-8")
    b = d1 / "b.dat"
    b.write_text("x2", encoding="utf-8")
    rec = {"software": "Magic Tool", "analysis": "R–T 與 Tc", "instrument": "PPMS", "params": {},
           "sources": [records.file_info(str(a)), records.file_info(str(b))]}
    jp = tmp_path / "out" / "x" / "result.json"
    jp.parent.mkdir(parents=True)
    jp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    plan = RP.locate(RP.load(str(jp)), str(jp))
    assert plan["found"] == [str(a), str(b)] and not plan["missing"] and not plan["changed"]
    new = tmp_path / "moved"
    new.mkdir()
    (new / "a.dat").write_text("x1", encoding="utf-8")
    (new / "b.dat").write_text("changed", encoding="utf-8")
    a.unlink()
    b.unlink()
    plan = RP.locate(RP.load(str(jp)), str(jp), folder=str(new))
    assert len(plan["found"]) == 2 and plan["changed"] == ["b.dat"] and set(plan["moved"]) == {"a.dat", "b.dat"}
    with pytest.raises(ValueError):
        bad = tmp_path / "bad.json"
        bad.write_text("{}", encoding="utf-8")
        RP.load(str(bad))


def test_cache_budget(tmp_path):
    from magic import readers
    from magic.testdata import raman_map
    readers.clear_cache()
    old = readers.CACHE_BYTES
    try:
        p = raman_map(str(tmp_path / "w.txt"))
        ds = readers.load(p)
        assert readers.cache_stats()[0] == 1 and readers.load(p) is ds
        readers.set_budget(16)                                       # 比一個 mapping 小的上限：不留
        readers.clear_cache()
        size = readers.nbytes(readers.load(p))
        assert size > 600_000
        n, used, cap, hit, miss = readers.cache_stats()
        assert used <= cap
    finally:
        readers.CACHE_BYTES = old
        readers.clear_cache()


def test_palette_switch():
    from magic.core import plotstyle as PS
    from magic.etching import _common as EC
    try:
        assert PS.set_palette("鮮豔（舊版）") == "鮮豔（舊版）" and PS.PLOT_CYCLE[0] == "#2563eb" and EC.PALETTE[0] == "#2563eb"
        assert PS.set_palette("不存在") == PS.DEFAULT_PALETTE and PS.PLOT_CYCLE[0] == "#0072B2"
        for pal in PS.PALETTES.values():
            assert len(pal) >= 10
    finally:
        PS.set_palette(None)
