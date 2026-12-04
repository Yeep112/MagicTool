"""v0.30.0：3D 剖面圖上的量測（點、段）、平行剖面線（平均 / 中位數）、排除框、存圖小視窗記住選擇。只用合成資料。"""
import numpy as np
import pytest

from magic.afm import render3d as R


def _afm(n=160, h=20.0):
    yy, xx = np.mgrid[:n, :n]
    z = np.random.default_rng(9).normal(0, 0.3, (n, n))
    flake = (xx > n * .3) & (xx < n * .78) & (yy > n * .25) & (yy < n * .7)
    return z + h * flake, flake


def test_span_and_point_measure_step():
    z, _ = _afm()
    n = z.shape[0]
    d, h = R.profile(z, (n * .47, 5), (n * .47, n - 6), 12.0, 12.0)
    L = d[-1]
    s1 = R.span_stats(d, h, 0.02 * L, 0.15 * L)                # 基板
    s2 = R.span_stats(d, h, 0.45 * L, 0.6 * L)                 # flake 頂
    assert s2["mean"] - s1["mean"] == pytest.approx(20.0, abs=0.3)
    assert s1["n"] > 10 and 0 < s1["std"] < 1.0
    # 段的順序反過來也一樣；太窄的段 = 最近的一點
    assert R.span_stats(d, h, 0.15 * L, 0.02 * L)["mean"] == s1["mean"]
    one = R.span_stats(d, h, 0.5 * L, 0.5 * L + 1e-9)
    assert one["n"] == 1 and one["std"] == 0.0
    assert R.at(d, h, 0.52 * L) - R.at(d, h, 0.05 * L) == pytest.approx(20.0, abs=2.0)
    assert R.at(d, h, d[3]) == pytest.approx(h[3])


def test_parallel_profiles_median_ignores_dirt():
    """5 條平行線：中間那條壓到很高的髒點，中位數不受影響、平均被拉高。"""
    z, _ = _afm()
    n = z.shape[0]
    r = int(n * .47)
    z = z.copy()
    z[r - 1:r + 2, 20:30] += 300.0                            # 只在中間那條線上的髒點
    P = R.profiles(z, (r, 5), (r, n - 6), 12.0, 12.0, n_lines=5, spacing=4)
    assert len(P["hs"]) == 5 and P["main"] == 2
    assert [round(a[0]) for a, b in P["lines"]] == [r - 8, r - 4, r, r + 4, r + 8]
    assert all(len(hk) == len(P["d"]) for hk in P["hs"])
    m = (P["d"] > 20 * 12 / n) & (P["d"] < 30 * 12 / n)
    med = R.combine(P["hs"], "median")
    mean = R.combine(P["hs"], "mean")
    assert np.max(med[m]) < 5.0                                 # 中位數：髒點不見
    assert np.max(mean[m]) > 40.0                               # 平均：被髒點拉高
    assert np.max(P["hs"][P["main"]][m]) > 200.0
    # 1 條 = 原本的 profile；超出影像的不算
    P1 = R.profiles(z, (r, 5), (r, n - 6), 12.0, 12.0)
    d0, h0 = R.profile(z, (r, 5), (r, n - 6), 12.0, 12.0)
    assert len(P1["hs"]) == 1 and np.allclose(P1["hs"][0], h0) and np.allclose(P1["d"], d0)
    Pe = R.profiles(z, (2, 5), (2, n - 6), 12.0, 12.0, n_lines=5, spacing=4)
    assert 1 <= len(Pe["hs"]) < 5


def test_exclude_boxes_mask_step_and_stats():
    z, flake = _afm()
    n = z.shape[0]
    z = z.copy()
    z[5:25, 5:25] += 250.0                                      # 很高的髒點
    z[130:150, 10:60] += 120.0                                  # 刮痕翻起來的
    st_all = R.auto_step(z)
    assert abs(st_all["step"] - 20.0) > 5.0                     # 整張一起分兩群會分錯
    boxes = [((3, 3), (27, 27)), ((128, 8), (152, 62))]
    keep = R.exclude_mask(z.shape, boxes)
    assert not keep[10, 10] and not keep[140, 30] and keep[80, 80]
    assert keep.sum() == z.size - 25 * 25 - 25 * 55
    st = R.auto_step(z, keep)
    assert st["step"] == pytest.approx(20.0, abs=1.0)
    ps = R.plane_stats(z, 12.0, 12.0, st["h"], 1e-3, mask=keep)
    assert ps["kept"] == int(keep.sum())
    assert ps["frac"] == pytest.approx(flake.sum() / keep.sum(), rel=0.03)
    assert ps["area"] == pytest.approx(flake.sum() * (12.0 / n) ** 2, rel=0.03)
    # 沒有 mask：和以前一樣
    ps0 = R.plane_stats(z, 12.0, 12.0, st["h"], 1e-3)
    assert ps0["kept"] == z.size and ps0["n"] > ps["n"]


def test_overlays_excl_and_parallel_lines():
    z, _ = _afm(n=96)
    sc = R.Scene(z, 12.0, 12.0, "nm")
    res = R.render(sc, 260, 200, az=0.0, el=90.0, n=96, axes=False)
    base = np.asarray(res["img"]).astype(int)
    im1 = np.asarray(R.draw_overlays(res, axes=False, excl=[((5, 5), (30, 30))])).astype(int)
    red = (im1[..., 0] > 180) & (im1[..., 1] < 80) & (im1[..., 2] < 80)
    assert red.sum() > 50 and np.abs(im1 - base).sum() > 0
    P = R.profiles(z, (45, 5), (45, 90), 12.0, 12.0, n_lines=3, spacing=6)
    pl = [ln for k, ln in enumerate(P["lines"]) if k != P["main"]]
    im2 = np.asarray(R.draw_overlays(res, axes=False, line=P["lines"][P["main"]], plines=pl)).astype(int)
    im3 = np.asarray(R.draw_overlays(res, axes=False, line=P["lines"][P["main"]])).astype(int)
    assert np.abs(im2 - im3).sum() > 0                          # 平行線有畫出來


def test_save_dialog_memory_keys():
    """記住的只有固定的選項（量測頁「只存第幾張」每個分析不一樣，不記）。"""
    pytest.importorskip("tkinter")
    from magic.gui import save_fig as SF
    assert SF.MeasProvider.remember == ("view",) and not SF.MeasProvider.remember_title
    assert set(SF.AfmProvider.remember) == {"view", "part"}
    assert set(SF.SampleProvider.remember) == {"what", "upto", "lang"} and SF.SampleProvider.remember_title
