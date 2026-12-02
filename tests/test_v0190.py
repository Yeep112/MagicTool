"""v0.19.0：Raman 厚度校正的偏離點、框選結果加校正後重算、mapping 的「只看哪幾類」/ 區域 / 疊 OM、
分布圖放到設計圖上的座標（兩點對齊、畫成照片、給 Raman 頁的對位資料）。全部用程式產生的合成資料。"""
from types import SimpleNamespace

import numpy as np
import pytest


def test_cal_check_flags_only_the_bad_point():
    from magic.raman import materials as M
    d = {"points": []}
    for t, r in ((5, 0.03), (12, 0.072), (25, 0.15), (18, 0.25)):      # 18 nm 那點填錯（應該 ≈ 0.108）
        M.add_cal(d, "hBN", "A", t, r)
    M.add_cal(d, "hBN", "B", 5, 0.5)                                   # 別的設定：不能混進來
    cs = M.cal_check(d, "hBN", "A")
    assert [c["t"] for c in cs] == [5, 12, 18, 25]
    assert [c["flag"] for c in cs] == [False, False, True, False]     # 壞點不會連帶讓旁邊的點也被標
    bad = cs[2]
    assert bad["i"] == 3 and abs(bad["pred"] - 0.108) < 1e-9 and bad["dev"] > 1.0
    assert M.cal_groups(d) == [("hBN", "A"), ("hBN", "B")]
    def flags(pts):
        dd = {"points": []}
        for t, r in pts:
            M.add_cal(dd, "hBN", "A", t, r)
        return [c["t"] for c in M.cal_check(dd, "hBN", "A") if c["flag"]]
    assert flags([(5, 0.03), (25, 0.15), (40, 0.072)]) == [40]             # 只有 3 點：標填錯的那點，不是旁邊的
    assert flags([(5, .03), (10, .06), (15, .09), (20, .24), (25, .15), (30, .18), (35, .12), (40, .24)]) == [20, 35]
    assert flags([(10, .06), (30, .18), (60, .30), (90, .2), (120, .1)]) == []    # 干涉讓比值往回走：不是量錯
    two = {"points": []}
    for t, r in ((5, 0.03), (25, 0.3)):
        M.add_cal(two, "hBN", "A", t, r)
    assert not any(c["flag"] for c in M.cal_check(two, "hBN", "A"))   # 只有兩點：不知道誰對


def test_reestimate_after_adding_calibration():
    from magic.layout import flake_find as FF
    from magic.layout import om_thickness as OM
    sub = np.array([122.0, 92.0, 165.0])
    ct = np.array([98.0, 128.0, 120.0]) / sub - 1
    res = {"calibrated": False, "flakes": [dict(C=tuple(ct * 1.0), t_nm=None, spread=None, in_range=None),
                                           dict(C=tuple(ct * 1.6), t_nm=None, spread=None, in_range=None)]}
    cal = {"points": []}
    OM.add_point(cal, "graphene", 10, list(ct * 1.0), setup="X")
    FF.reestimate(res, cal, "graphene", "X", 8, 12)
    assert not res["calibrated"] and res["flakes"][0]["t_nm"] is None   # 1 點不夠
    OM.add_point(cal, "graphene", 20, list(ct * 1.6), setup="X")
    OM.add_point(cal, "graphene", 3, list(ct * 0.3), setup="Y")         # 別台顯微鏡的不能用
    FF.reestimate(res, cal, "graphene", "X", 8, 12)
    assert res["calibrated"]
    a, b = res["flakes"]
    assert abs(a["t_nm"] - 10) < 0.01 and a["in_range"]
    assert abs(b["t_nm"] - 20) < 0.01 and not b["in_range"]


@pytest.fixture
def mos2_map(tmp_path):
    from magic import testdata as TD
    return TD.raman_map_mos2(str(tmp_path / "synthetic_map_mos2.csv"))


def _run(path, **kw):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from magic import runner
    fig = Figure(figsize=(10, 6))
    FigureCanvasAgg(fig)
    _, res = runner.run("Raman", "Raman mapping（分布圖）", [path], fig=fig, **kw)
    return fig, res


def test_map_only_layers_and_region(mos2_map):
    fig, res = _run(mos2_map, material="MoS₂", qty="峰位", peak="A1g", only="1 層")
    assert res.summary["n"] == 48 and res.summary["region_spectrum_n"] == 48      # 合成資料：x < 6 是 1 層（48 點）
    assert abs(res.summary["mean"] - 404.0) < 0.1
    _, res = _run(mos2_map, material="MoS₂", qty="峰位", peak="A1g", only="7 層")
    assert any("沒有叫「7 層」" in w for w in res.warnings) and res.summary["n"] == 96
    _, res = _run(mos2_map, material="MoS₂", qty="峰位", peak="A1g", roi="-0.5,-0.5; 3.5,-0.5; 3.5,3.5; -0.5,3.5")
    assert res.summary["roi_n"] == 16 and res.tables["map"]["在區域內"].sum() == 16
    _, res = _run(mos2_map, material="MoS₂", qty="峰位", peak="A1g", roi="1,2; 3")
    assert any("區域的格式不對" in w for w in res.warnings)


def test_map_lasso_and_click(mos2_map):
    from matplotlib.backend_bases import MouseEvent
    fig, res = _run(mos2_map, material="MoS₂", qty="兩峰間距")
    ax = fig.axes[0]
    axs = next(a for a in fig.axes if a.get_title().startswith("("))

    def ev(name, x, y):
        sx, sy = ax.transData.transform((x, y))
        fig.canvas.callbacks.process(name, MouseEvent(name, fig.canvas, sx, sy, button=1))

    def lasso():
        ev("button_press_event", 0.5, 0.5)
        for x, y in ((4.5, 0.5), (4.5, 4.5), (0.5, 4.5)):
            ev("motion_notify_event", x, y)
        ev("button_release_event", 0.5, 0.6)
    lasso()
    assert axs.get_title().startswith("區域平均光譜（16 點")          # 不在軟體裡：直接畫那一圈的平均光譜
    got = []
    fig._on_roi = got.append                                           # 軟體裡：交給頁面填進「區域」參數
    lasso()
    from magic.raman.mapping import parse_roi
    assert got and len(parse_roi(got[0])) >= 4
    ev("button_press_event", 7, 3)
    ev("button_release_event", 7, 3)
    assert axs.get_title().startswith("(7, 3)")


def test_map_cache_reuses_peak_finding(mos2_map):
    from magic import readers
    from magic.raman import mapping as MP
    ds = readers.load(mos2_map)
    p = dict(material="MoS₂", qty="峰位", peak="A1g", method=MP.METHODS[0], min_snr=5.0, laser="532 nm", setup="預設",
             only="", roi="1,1; 2,1; 2,2")
    a = MP.compute_cached(ds, p)
    assert MP.compute_cached(ds, dict(p, roi="", cmap="magma", om=MP.OM_CHOICES[1])) is a   # 區域、色盤、底圖不用重找峰
    assert MP.compute_cached(ds, dict(p, only="1 層")) is not a


def test_warp_photo_and_om_overlay(mos2_map):
    from PIL import Image

    from magic import readers
    from magic.raman import mapping as MP
    yy, xx = np.mgrid[0:120, 0:240]
    photo = Image.fromarray(np.dstack([xx, yy, np.full_like(xx, 50)]).astype(np.uint8))
    M = [[10.0, 0.0, 20.0], [0.0, -5.0, 100.0]]                      # mapping 座標 → 照片 pixel（y 反過來）
    out = MP.warp_photo(photo, M, (0.0, 10.0, 0.0, 8.0), max_side=200)
    h, w = out.shape[:2]
    j, i = int(h * (1 - 4.0 / 8.0)), int(w * 5.0 / 10.0)               # mapping 座標 (5, 4) → 照片 (70, 80)
    assert abs(int(out[j, i, 0]) - 70) <= 2 and abs(int(out[j, i, 1]) - 80) <= 3
    ds = readers.load(mos2_map)
    p = dict(material="MoS₂", qty="峰位", peak="A1g", method=MP.METHODS[0], min_snr=5.0, laser="532 nm", setup="預設",
             om=MP.OM_CHOICES[1])
    item = SimpleNamespace(path=mos2_map, label="m", data=ds)
    try:
        MP.set_overlay_provider(None)
        r = MP._compute([item], p, lambda *a: None)[0]
        assert r["om_img"] is None and "Flake" in r["om_note"]
        fp = mos2_map + ".png"
        photo.save(fp)
        MP.set_overlay_provider(lambda path: {"photo": fp, "M": M, "label": "合成"} if path == mos2_map else None)
        r = MP._compute([item], p, lambda *a: None)[0]
        assert r["om_img"] is not None and r["om_img"].ndim == 3
    finally:
        MP.set_overlay_provider(None)


def _rec(grid=(0.0, 1.0, 12, 0.0, 1.0, 8), **place):
    pl = {"cx": 500.0, "cy": 300.0, "rot": 0.0, "scale": 1.0, "flip": False}
    pl.update(place)
    nx, ny = grid[2], grid[5]
    return {"id": "rm-1", "path": "/tmp/x.csv", "label": "x", "grid": list(grid), "val": tuple(float(i) for i in range(nx * ny)),
            "cats": None, "cmap": "viridis", "clim": [0, nx * ny - 1], "place": pl, "alpha": 0.6, "visible": True}


def test_overlay_two_point_alignment_and_render():
    from magic.layout import raman_overlay as RO
    truth = _rec(rot=30.0, scale=1.02, flip=True, cx=480.0, cy=310.0)
    m1, m2 = (1.0, 1.0), (10.0, 6.0)
    d1, d2 = RO.to_design(truth, [m1])[0], RO.to_design(truth, [m2])[0]
    start = _rec(flip=True)
    one = RO.solve_two(start, [(m1, d1)])                              # 1 組：只移動
    assert one["rot"] == 0 and np.allclose(RO.to_design(dict(start, place=one), [m1])[0], d1)
    pl = RO.solve_two(start, [(m1, d1), (m2, d2)])
    assert abs(pl["rot"] - 30) < 1e-9 and abs(pl["scale"] - 1.02) < 1e-9
    got = dict(start, place=pl)
    q = [(5.0, 3.0), (0.0, 7.0)]
    assert np.allclose(RO.to_design(got, q), RO.to_design(truth, q))
    assert np.allclose(RO.to_map(got, RO.to_design(got, q)), q)
    img, M = RO.render(truth)
    k = img.width / 12
    u, v = (4 + 0.5) * k, (8 - 1 - 2 + 0.5) * k                        # 第 (4, 2) 格的中心
    assert np.allclose(np.asarray(M) @ [u, v, 1], RO.to_design(truth, [(4.0, 2.0)])[0])
    assert np.asarray(img)[int(v), int(u), 3] == 255
    img2, M2 = RO.render_matrix(truth, img)
    assert np.allclose(M2, M)


def test_overlay_record_and_provider(tmp_path):
    from PIL import Image

    from magic.layout import raman_overlay as RO
    ys = np.array([7.0, 6.0, 5.0])                                     # y 由大到小的 mapping：存的時候轉正
    xs = np.array([0.0, 2.0, 4.0, 6.0])
    val = np.arange(12, dtype=float).reshape(3, 4)
    val[0, 0] = np.nan
    row = dict(val=val, x=xs, y=ys, item=SimpleNamespace(path=str(tmp_path / "m.txt"), label="m"), unit="cm⁻¹", cats=None)
    rec = RO.record_from_result(row, {"qty": "峰位", "cmap": "magma"}, (100.0, 200.0))
    assert rec["grid"] == [0.0, 2.0, 4, 5.0, 1.0, 3]
    v = np.array([np.nan if q is None else q for q in rec["val"]]).reshape(3, 4)
    assert v[0, 0] == 8 and np.isnan(v[2, 0])                          # y = 5 那一列在最前面
    assert np.allclose(RO.to_design(rec, [RO.map_center(rec)])[0], (100.0, 200.0))
    fp = str(tmp_path / "om.png")
    Image.new("RGB", (400, 300), (120, 90, 160)).save(fp)
    # 照片 pixel → 設計圖：1 px = 0.5 µm，y 反過來；照片左上角在 (0, 300)
    ph = {"path": fp, "affine": [[0.5, 0.0, 0.0], [0.0, -0.5, 300.0]], "size": [400, 300]}
    far = {"path": fp, "affine": [[0.5, 0.0, 5000.0], [0.0, -0.5, 300.0]], "size": [400, 300]}
    snap = RO.provider_snapshot({"photos": [far, ph], "raman_maps": [rec]})
    info = snap[RO.norm(rec["path"])]
    px = np.asarray(info["M"]) @ [*RO.map_center(rec), 1]
    assert np.allclose(px, (200.0, 200.0))                             # 設計圖 (100, 200) = 照片 (200, 200)
    assert RO.provider_snapshot({"photos": [far], "raman_maps": [rec]}) == {}
