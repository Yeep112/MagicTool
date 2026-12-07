"""v0.29.0：3D 剖面線、框範圍的自動找台階（避開髒點）、存圖預覽（AFM、樣品頁）。只用合成資料。"""
import numpy as np
import pytest

from magic.afm import render3d as R


def _afm(n=160, h=20.0, dirt=False):
    yy, xx = np.mgrid[:n, :n]
    z = np.random.default_rng(5).normal(0, 0.3, (n, n))
    flake = (xx > n * .3) & (xx < n * .78) & (yy > n * .25) & (yy < n * .7)
    z = z + h * flake
    if dirt:                                             # 很高的髒點：整張一起分兩群會分錯
        z = z + 250.0 * (((xx - n * .9) ** 2 + (yy - n * .1) ** 2) < (n * .06) ** 2)
    return z, flake


def test_profile_across_step():
    z, flake = _afm()
    n = z.shape[0]
    d, h = R.profile(z, (n * 0.47, 5), (n * 0.47, n - 6), 12.0, 12.0)
    assert d[0] == 0 and d[-1] == pytest.approx((n - 11) * 12.0 / n)
    assert len(d) == len(h) >= 2 * (n - 11)
    assert h.max() - h.min() == pytest.approx(20.0, abs=2.0)
    assert abs(h[-1] - h[0]) < 2.0                       # 兩端都在基板上
    # 一半在 flake 上：中間那段比兩端高約 20
    mid = h[(d > d[-1] * 0.45) & (d < d[-1] * 0.6)]
    assert np.median(mid) - np.median(h[:20]) == pytest.approx(20.0, abs=1.5)
    # 斜的線：距離用 x、y 的實際長度
    d2, _ = R.profile(z, (0, 0), (n - 1, n - 1), 12.0, 6.0)
    assert d2[-1] == pytest.approx(np.hypot((n - 1) * 12.0 / n, (n - 1) * 6.0 / n))


def test_box_avoids_dirt():
    z, flake = _afm(dirt=True)
    n = z.shape[0]
    whole = R.auto_step(z)
    assert abs(whole["step"] - 20.0) > 20, whole          # 髒點把整張的分群拉走了
    sl = R.box_slice(((n * 0.18, n * 0.15), (n * 0.85, n * 0.85)), z.shape)
    inbox = R.auto_step(z[sl])
    assert inbox["step"] == pytest.approx(20.0, abs=1.0), inbox
    # 框的 slice：順序反過來也一樣、至少 2 × 2
    assert R.box_slice(((10, 30), (5, 2)), (50, 50)) == np.s_[5:11, 2:31]
    sl2 = R.box_slice(((7, 7), (7, 7)), (50, 50))
    assert z[sl2].shape == (2, 2)


def test_overlays_redraw_without_surface():
    z, _ = _afm(n=96)
    sc = R.Scene(z, 8.0, 8.0, "nm")
    res = R.render(sc, 240, 180, az=0, el=90, axes=False)
    base = np.asarray(res["base"]).copy()
    im = np.asarray(R.draw_overlays(res, axes=False, line=((10, 10), (80, 80)), box=((20, 20), (60, 70))))
    assert np.array_equal(np.asarray(res["base"]), base), "畫線不能改到表面"
    changed = np.any(im != base, axis=2)
    assert 0.002 < changed.mean() < 0.2
    pink = (im[..., 0] > 200) & (im[..., 1] < 120) & (im[..., 2] > 120)
    green = (im[..., 1] > 140) & (im[..., 0] < 60) & (im[..., 2] < 110)
    assert pink.sum() > 30 and green.sum() > 30          # 剖面線（粉紅）、框（綠）都有畫


def test_visual_render_png_title_and_bytes(tmp_path):
    """樣品示意圖：存圖預覽畫進 BytesIO（指定格式）；標題放最上面；大小 = 英寸 × dpi。"""
    import io

    from PIL import Image
    from magic.fab import visual as V
    rec = {"label": "合成", "steps": []}
    buf = io.BytesIO()
    V.render_png(buf, rec, [], size=(4, 3), dpi=50, title="測試標題", fmt="png")
    buf.seek(0)
    with Image.open(buf) as im:
        assert im.size == (200, 150)
    p = V.render_png(str(tmp_path / "a.svg"), rec, [], size=(4, 3), dpi=50, title="測試標題")
    txt = open(p, encoding="utf-8").read()
    assert "<svg" in txt
    p2 = V.render_png(str(tmp_path / "b.pdf"), rec, [], size=(4, 3), dpi=50, fmt="pdf")
    assert open(p2, "rb").read(4) == b"%PDF"


def test_save_fig_px_matches_matplotlib():
    """存圖小視窗寫的 pixel = matplotlib 真的存出來的（寬 × dpi 無條件捨去）。"""
    pytest.importorskip("tkinter")
    import io

    from matplotlib.figure import Figure
    from PIL import Image
    from magic.gui.save_fig import SAMPLE_SIZES, _px
    for (w, h), dpi in [((10.0, 4.4), 200), (SAMPLE_SIZES["期刊單欄 89 mm"], 600), (SAMPLE_SIZES["期刊雙欄 183 mm"], 600),
                        ((6.3, 4.1), 170)]:
        f = Figure(figsize=(w, h))
        f.add_subplot(111).plot([0, 1])
        b = io.BytesIO()
        f.savefig(b, format="png", dpi=dpi)
        b.seek(0)
        with Image.open(b) as im:
            px = _px(w, h, dpi)                 # 舊版 matplotlib（Python 3.9）遇到 696.9999 會捨去成 696：差 1 px 算一樣
            assert all(abs(a - b_) <= 1 for a, b_ in zip(im.size, px)), (im.size, px)
