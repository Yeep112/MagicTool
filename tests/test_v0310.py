"""v0.31.0：3D 垂直邊緣的剖面、3D 標註存進這個檔案的紀錄、存圖小視窗的最近存過的資料夾 / 檔名。只用合成資料。"""
import math
import os

import numpy as np
import pytest

from magic.afm import render3d as R


def _flake(n=128, h=20.0, angle=0.0, seed=4):
    """斜的邊也可以：flake = 旋轉 angle 度的長方形。"""
    yy, xx = np.mgrid[:n, :n].astype(float)
    a = math.radians(angle)
    u = (xx - n / 2) * math.cos(a) + (yy - n / 2) * math.sin(a)
    v = -(xx - n / 2) * math.sin(a) + (yy - n / 2) * math.cos(a)
    flake = (np.abs(u) < n * 0.22) & (np.abs(v) < n * 0.2)
    z = np.random.default_rng(seed).normal(0, 0.3, (n, n)) + h * flake
    return z, flake


def _step(z, got, xr, yr):
    d, h = R.profile(z, got["line"][0], got["line"][1], xr, yr)
    L = d[-1]
    return R.span_stats(d, h, 0.58 * L, 0.94 * L)["mean"] - R.span_stats(d, h, 0.06 * L, 0.42 * L)["mean"]


@pytest.mark.parametrize("angle", [0.0, 30.0, -55.0])
def test_edge_cut_is_perpendicular_and_goes_uphill(angle):
    n = 128
    z, flake = _flake(n, angle=angle)
    a = math.radians(angle)
    # 右邊的邊（u = +0.22 n）上、稍微偏一點點的地方
    u, v = n * 0.22 + 3, n * 0.05
    c = n / 2 + u * math.cos(a) - v * math.sin(a)
    r = n / 2 + u * math.sin(a) + v * math.cos(a)
    got = R.edge_cut(z, (r, c), 12.0, 12.0, 3.0)
    assert got["ok"] and got["ratio"] > 10
    (r0, c0), (r1, c1) = got["line"]
    # 方向：垂直於邊 = 沿著 u（往 flake 裡面 = −u 方向是上坡）
    dirx, diry = (c1 - c0), (r1 - r0)
    L = math.hypot(dirx, diry)
    cosang = (-(dirx * math.cos(a) + diry * math.sin(a))) / L
    assert cosang > math.cos(math.radians(8)), (angle, cosang)
    assert got["len_um"] == pytest.approx(3.0, rel=1e-6)
    assert z[int(round(r0)), int(round(c0))] < 5 and z[int(round(r1)), int(round(c1))] > 15   # 低 → 高
    assert _step(z, got, 12.0, 12.0) == pytest.approx(20.0, abs=1.0)


def test_edge_cut_snaps_and_rejects_flat():
    z, flake = _flake()
    n = z.shape[0]
    # 點在邊的旁邊 4 點：吸附到邊上
    col_edge = int(n / 2 + n * 0.22)
    got = R.edge_cut(z, (n / 2, col_edge + 4), 12.0, 12.0, 3.0)
    assert got["ok"] and abs(got["at"][1] - col_edge) <= 1
    # 平平的基板上：不是邊
    bad = R.edge_cut(z, (8, 8), 12.0, 12.0, 3.0)
    assert not bad["ok"] and bad["line"] is None


def test_edge_cut_near_border_and_anisotropic_pixels():
    """靠近影像邊緣：線一起縮短（邊緣還在中間）；x、y 的 pixel 大小不一樣：方向用實際的 µm 算。"""
    n = 128
    yy, xx = np.mgrid[:n, :n]
    z = np.random.default_rng(1).normal(0, 0.2, (n, n)) + 20.0 * (xx > 6)        # 邊在 col 6，靠近左邊界
    got = R.edge_cut(z, (64, 6), 12.0, 12.0, 6.0)
    assert got["ok"] and got["len_um"] < 6.0
    (r0, c0), (r1, c1) = got["line"]
    assert c0 >= -1e-9 and abs((c0 + c1) / 2 - got["at"][1]) < 1e-6
    # x 方向 pixel 是 y 的 4 倍大（xreal = 48 µm、yreal = 12 µm）；斜 45° 的邊（以 µm 算）
    z2 = np.random.default_rng(2).normal(0, 0.2, (n, n)) + 20.0 * ((xx * 48.0 / n + yy * 12.0 / n) > 30.0)
    rr = 64
    cc = int(round((30.0 - rr * 12.0 / n) * n / 48.0))
    g2 = R.edge_cut(z2, (rr, cc), 48.0, 12.0, 4.0)
    assert g2["ok"]
    (a0, b0), (a1, b1) = g2["line"]
    dx_um, dy_um = (b1 - b0) * 48.0 / n, (a1 - a0) * 12.0 / n
    assert abs(math.degrees(math.atan2(dy_um, dx_um)) - 45.0) < 8.0
    assert math.hypot(dx_um, dy_um) == pytest.approx(g2["len_um"], rel=1e-6)


def test_v3d_record_roundtrip_in_history(tmp_path):
    """3D 的線、框、段存在 AFM 量測紀錄「最後一次的設定」裡：同一個檔案（路徑或檔名 + 大小）拿得回來。"""
    from magic.afm import history as AH
    h = AH.History(str(tmp_path / "afm.json"))
    v3d = {"line": [[60.0, 20.5], [60.0, 55.0]], "spans": [[0.1, 1.2], [1.8, 2.9]], "excl": [[[1, 2], [10, 12]]],
           "box": None, "nlines": "5", "spacing": 3, "combine": "平均", "pts": [], "box_mode": "drop", "marks": [],
           "plane": 10.5}
    f = str(tmp_path / "s" / "901_261014_Z.tiff")
    h.set_last(f, (128, 128), {"mode": "line", "v3d": v3d})
    assert h.save()
    h2 = AH.History(str(tmp_path / "afm.json"))
    got = h2.get_last(f, (128, 128))
    assert got["v3d"] == v3d
    moved = h2.get_last(str(tmp_path / "other" / "901_261014_Z.tiff"), (128, 128))   # 資料夾搬家
    assert moved and moved["v3d"]["spans"] == v3d["spans"]
    assert h2.get_last(str(tmp_path / "other" / "901_261014_Z.tiff"), (256, 256)) is None


def test_save_recent_helpers(tmp_path):
    pytest.importorskip("tkinter")
    from magic.gui import save_fig as S
    st = {}
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    for p, k in [(a / "x.png", "AFM"), (b / "y.png", "PPMS"), (a / "z.png", "AFM"), (a / "x.png", "AFM")]:
        S.add_recent(st, str(p), k)
    assert [os.path.basename(e["path"]) for e in st["save_recent"]] == ["x.png", "z.png", "y.png"]
    assert S.recent_dirs(st, "PPMS") == [str(b), str(a)]
    assert S.recent_dirs(st, "AFM") == [str(a), str(b)]
    assert S.recent_names(st, "AFM") == ["x", "z"]
    for k in range(40):
        S.add_recent(st, str(a / f"n{k}.png"), "AFM")
    assert len(st["save_recent"]) == S.MAX_RECENT
    os.rmdir(b)                                                   # 不在了的資料夾不列
    assert str(b) not in S.recent_dirs(st, "PPMS")
    assert S.clean_name(' 批次 A/1:2?.PNG ') == "批次 A_1_2_"
    (a / "圖.png").write_bytes(b"x")
    (a / "圖_2.png").write_bytes(b"x")
    assert os.path.basename(S.unique_path(str(a), "圖", "png")) == "圖_3.png"
    assert os.path.basename(S.unique_path(str(a), "新", "png")) == "新.png"
