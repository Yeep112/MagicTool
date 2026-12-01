"""AFM 面粗糙度（ISO 25178）與顆粒標記：只用程式產生的合成表面。"""
import numpy as np
import pytest

from magic.afm import measure as M


def _surface(seed=0, n=128):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:n, 0:n]
    return xx, yy, rng


def test_iso_roughness_gaussian_noise():
    xx, yy, rng = _surface()
    z = 0.03 * xx - 0.02 * yy + rng.normal(0, 0.2, xx.shape)       # 傾斜要先扣掉
    r = M.iso_roughness(z, dx=0.1, dy=0.1)
    assert r["Sq"] == pytest.approx(0.2, rel=0.03)
    assert r["Sa"] == pytest.approx(0.2 * np.sqrt(2 / np.pi), rel=0.03)    # 高斯：Sa = Sq·√(2/π)
    assert abs(r["Ssk"]) < 0.1 and r["Sku"] == pytest.approx(3.0, abs=0.15)
    assert r["Sz"] == pytest.approx(r["Sp"] + r["Sv"]) and r["Sv"] > 0
    assert r["area"] == pytest.approx(128 * 128 * 0.01)


def test_iso_roughness_region_and_bumps():
    xx, yy, rng = _surface(1)
    z = rng.normal(0, 0.1, xx.shape)
    z[xx > 64] += 5.0                                                # 右半邊是 flake（不算進基板）
    region = xx < 60
    r = M.iso_roughness(z, region)
    assert r["Sq"] == pytest.approx(0.1, rel=0.05) and r["n"] == int(region.sum())
    bump = z.copy()
    bump += 3 * np.exp(-((xx - 30) ** 2 + (yy - 30) ** 2) / 10)
    rb = M.iso_roughness(bump, region)
    assert rb["Ssk"] > 2 and rb["Sku"] > 5                          # 有突起：偏斜度、峰度變大


def test_iso_roughness_too_few_points():
    r = M.iso_roughness(np.zeros((4, 4)), np.zeros((4, 4), bool))
    assert r["n"] == 0 and np.isnan(r["Sq"])


def test_grains_find_bubbles_and_split():
    xx, yy, rng = _surface(2)
    z = 0.02 * xx + rng.normal(0, 0.1, xx.shape)
    z += 3 * np.exp(-((xx - 40) ** 2 + (yy - 40) ** 2) / 20) + 3 * np.exp(-((xx - 50) ** 2 + (yy - 40) ** 2) / 20)
    z += 2 * np.exp(-((xx - 100) ** 2 + (yy - 90) ** 2) / 15)
    g = M.grains(z, dx=0.05, dy=0.05)
    assert g["ok"] and g["n"] == 2                                  # 黏在一起的兩個算一個
    assert g["items"][0]["px"] > g["items"][1]["px"]                # 依面積排序
    assert g["items"][0]["hmax"] == pytest.approx(3.0, abs=0.4)
    assert 0 < g["coverage"] < 0.05
    big = g["items"][0]
    assert 35 < big["c"] < 55 and 35 < big["r"] < 45
    gs = M.grains(z, split=True)
    assert gs["n"] == 3                                             # 分水嶺：分成兩個
    assert (gs["labels"] > 0).sum() == (g["labels"] > 0).sum()      # 分開不會少掉面積


def test_grains_clean_surface_and_pits_and_manual():
    xx, yy, rng = _surface(3)
    z = rng.normal(0, 0.1, xx.shape)
    g = M.grains(z)
    assert g["ok"] and g["n"] == 0 and "門檻" in g["reason"]       # 乾淨的表面：雜訊不會被當成顆粒
    z2 = z - 2 * np.exp(-((xx - 64) ** 2 + (yy - 64) ** 2) / 25)    # 一個洞
    assert M.grains(z2)["n"] == 0
    gp = M.grains(z2, pits=True)
    assert gp["n"] == 1 and gp["items"][0]["hmax"] == pytest.approx(2.0, abs=0.4)
    gm = M.grains(z2, pits=True, method="manual", thr=1.5)
    assert gm["n"] == 1 and gm["thr"] == 1.5
    assert gm["items"][0]["px"] < gp["items"][0]["px"]              # 門檻高：範圍小


def test_grains_region_and_tiny_region():
    xx, yy, rng = _surface(4)
    z = rng.normal(0, 0.1, xx.shape)
    z += 3 * np.exp(-((xx - 100) ** 2 + (yy - 100) ** 2) / 20)
    assert M.grains(z, xx < 64)["n"] == 0                           # 氣泡在範圍外
    assert M.grains(z, xx >= 64)["n"] == 1
    tiny = M.grains(z, (xx < 2) & (yy < 2))
    assert not tiny["ok"] and "太少" in tiny["reason"]


def test_split_does_not_cut_flat_flake():
    """分水嶺不能把一片平平的 flake（頂面有雜訊）切成很多塊：雜訊造成的高點要併回去。"""
    xx, yy, rng = _surface(5)
    z = rng.normal(0, 0.15, xx.shape)
    z[30:90, 20:100] += 8.0                                         # 一片 8 nm 的 flake
    g = M.grains(z, split=True)
    assert g["ok"] and g["n"] == 1, g["n"]
    assert g["items"][0]["px"] > 0.9 * 60 * 80
