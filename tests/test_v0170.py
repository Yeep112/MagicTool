"""v0.17 的數值功能：對稱化 / Hall、退磁因子、Curie–Weiss、QR、樣品搜尋、設計規則檢查、OM 估厚度、AFM 台階擬合。
全部用程式產生的合成資料。"""
import numpy as np
import pytest

from magic.core import magnet as MG
from magic.core import transport as TR


def test_symmetrize_removes_mixing():
    B = np.concatenate([np.linspace(0, 5, 101), np.linspace(5, -5, 201), np.linspace(-5, 5, 201)])
    rxx = 100 * (1 + 0.01 * B ** 2)
    rxy = 30 * B
    s = TR.symmetrize(B, rxy + 0.1 * rxx)                       # Hall 混進 10% Rxx
    assert s["ok"] and np.allclose(s["anti"], 30 * s["B"], atol=1e-6)
    s = TR.symmetrize(B, rxx + 0.05 * rxy)                      # Rxx 混進 5% Hall
    assert np.allclose(s["sym"], 100 * (1 + 0.01 * s["B"] ** 2), atol=1e-6)
    k, b, n = TR.hall_fit(s["B"], 30 * s["B"])
    assert abs(k - 30) < 1e-9


def test_symmetrize_branches_hysteresis():
    """反常 Hall 有磁滯：要用上升支的 +B 配下降支的 −B，才拿得回上升支真正的 Hall。"""
    up = np.linspace(-3, 3, 301)
    dn = up[::-1]
    B = np.concatenate([dn, up])
    branch_up = np.concatenate([np.zeros(dn.size, bool), np.ones(up.size, bool)])
    rxx = 50 + 2 * B ** 2
    ah = np.where(branch_up, np.tanh((B - 0.8) / 0.1), np.tanh((B + 0.8) / 0.1))
    R = 5 * B + 20 * ah + 0.1 * rxx
    s = TR.symmetrize(B, R, branches=True)
    assert s["ok"]
    truth = 5 * s["B"] + 20 * np.tanh((s["B"] - 0.8) / 0.1)
    assert np.max(np.abs(s["anti"] - truth)) < 0.2


def test_carriers_and_geometry():
    n_cm2, kind, mu = TR.carriers(124.83, r_sheet=624.15)        # 5e12 cm⁻²、2000 cm²/Vs
    assert kind == "電洞" and abs(n_cm2 / 5e12 - 1) < 1e-3 and abs(mu / 2000 - 1) < 1e-3
    assert TR.carriers(-124.83)[1] == "電子"
    assert TR.geo_factor(TR.GEOMS[1], 2, 6)[0] == pytest.approx(1 / 3)
    assert TR.geo_factor(TR.GEOMS[2], 2, 6, 100)[0] == pytest.approx(1 / 3 * 1e-5)
    with pytest.raises(ValueError):
        TR.geo_factor(TR.GEOMS[1], None, 6)


def test_gl_and_bkt():
    Tc, xi = 7.0, 12.0
    a = TR.PHI0 / (2 * np.pi * (xi * 1e-9) ** 2)
    T = np.array([6.0, 5.0, 4.0, 3.0])
    fit = TR.gl_fit(T, a * (1 - T / Tc), "垂直")
    assert fit["ok"] and abs(fit["xi_nm"] - xi) < 1e-6 and abs(fit["Tc"] - Tc) < 1e-9
    assert abs(fit["H0_whh"] - 0.69 * Tc * a / Tc) < 1e-9
    # 平行：Hc2² ∝ (1 − T/Tc) → d
    d_true = 3.0
    H0 = np.sqrt(12) * TR.PHI0 / (2 * np.pi * xi * 1e-9 * d_true * 1e-9)
    fit = TR.gl_fit(T, H0 * np.sqrt(1 - T / Tc), "平行")
    assert abs(TR.d_from_parallel(fit["c"], xi) - d_true) < 1e-6
    # BKT：I–V 的 α(T) 內插
    assert abs(TR.t_at_alpha([2.8, 2.9, 3.0, 3.1], [5, 4, 3, 2]) - 3.0) < 1e-9
    I = np.logspace(0, 2, 30)
    assert abs(TR.iv_alpha(I, 1e-6 * I ** 3) - 3) < 1e-9


def test_magnet():
    assert MG.demag_prism(1, 1, 1) == pytest.approx(1 / 3)
    assert MG.demag_prism(2, 1, 0.5) + MG.demag_prism(1, 0.5, 2) + MG.demag_prism(0.5, 2, 1) == pytest.approx(1.0)
    assert MG.demag_prism(1, 1, 0.001) > 0.99 and MG.demag_prism(0.01, 0.01, 10) < 0.01
    # 完全抗磁的球：M = −H V / (4π (1 − 1/3)) → 分率 100%
    V, H = 1e-3, 10.0
    M = -H * V / (4 * np.pi * (1 - 1 / 3))
    assert MG.sc_fraction(M, H, V, 1 / 3) == pytest.approx(1.0)
    T = np.linspace(5, 300, 200)
    chi = 0.02 / (T + 15) + 1e-5
    fit = MG.curie_weiss(T, chi)
    assert fit["ok"] and abs(fit["C"] - 0.02) / 0.02 < 1e-3 and abs(fit["theta"] + 15) < 0.05
    assert MG.mu_eff(0.375, 1.0) == pytest.approx(np.sqrt(3.0))


def test_subtract_background_interpolates():
    xs = np.linspace(2, 10, 50)
    xb = np.linspace(1.9, 10.1, 33)
    corr, bg, n_out = MG.subtract_background(xs, 3 * xs + 1, xb, 3 * xb)
    assert n_out == 0 and np.allclose(corr, 1.0)


def test_qr_roundtrip():
    cv2 = pytest.importorskip("cv2")
    from magic.core.qr import encode, to_image
    det = cv2.QRCodeDetector()
    for text in ("202", "Magic Tool 樣品 202｜hBN/graphene｜2026-10-14", "x" * 120, "樣品" * 30):
        val, _, _ = det.detectAndDecode(np.array(to_image(encode(text), 6)))
        assert val == text, text


def test_sample_query():
    from magic.fab import query as Q
    rec = {"steps": [{"kind": "transfer"}, {"kind": "afm", "params": {"hbn_nm": 15}}],
           "results": {"tc_k": 6.5, "r_ohm": 800}}
    conds, words = Q.parse("hbn<20 tc>5 有:afm 沒有:contact 狀態:量測中 nbse2")
    assert len(conds) == 5 and words == ["nbse2"]
    assert Q.match("202 NbSe2 2D", rec, "measuring", conds, words)
    assert not Q.match("202 NbSe2", rec, "active", conds, words)            # 狀態不對
    assert not Q.match("202 NbSe2", rec, "measuring", *Q.parse("hbn>20"))
    assert Q.match("202", rec, "active", *Q.parse("r<=800 有:轉移"))
    samples = [{"label": "202"}, {"label": "2021"}, {"label": "20"}]
    assert Q.guess_sample(r"D:\data\202_RT_2K.dat", {}, samples)["label"] == "202"
    assert Q.guess_sample("run7.dat", {"SAMPLE_MATERIAL": "2021 NbSe2"}, samples)["label"] == "2021"
    assert Q.guess_sample("x2021y.dat", {}, samples) is None


def test_related_files(tmp_path):
    from magic.fab import query as Q
    (tmp_path / "PPMS").mkdir()
    for n in ("202_RT.dat", "2021_RT.dat", "MH-202.dat", "s202x.dat"):
        (tmp_path / "PPMS" / n).write_text("x", encoding="utf-8")
    got = sorted(p.split("PPMS")[-1][1:] for _, p in Q.related_files("202", [str(tmp_path)]))
    assert got == ["202_RT.dat", "MH-202.dat"]


def test_drc():
    from magic.layout import drc, electrodes as E, project as P
    d = P.new_design()
    d["arrays"].append(E.make_array(n=3, w=1.0, s=0.2, L=5.0, cx=100, cy=100))
    d["arrays"].append(E.make_array(n=2, w=0.2, s=2.0, L=5.0, cx=200, cy=100))
    kinds = [r["kind"] for r in drc.check(d, min_width=0.3, min_space=0.3)]
    assert kinds.count("線寬") == 2 and kinds.count("間距") == 2
    assert not [k for k in (r["kind"] for r in drc.check(d, min_width=0.1, min_space=0.1)) if k in ("線寬", "間距")]
    assert abs(drc._min_width_estimate([[0, 0], [10, 0], [10, 2], [5, 2], [5, 0.4], [0, 0.4]]) - 0.4) < 0.05


def test_om_thickness(tmp_path):
    from magic.layout import om_thickness as OM
    d = {"points": []}
    for t in (5, 10, 20, 30, 45):
        OM.add_point(d, "hBN", t, (-0.004 * t, -0.006 * t, 0.002 * t))
    OM.save(d, str(tmp_path / "om.json"))
    d2 = OM.load(str(tmp_path / "om.json"))
    est = OM.estimate(d2, "hBN", (-0.06, -0.09, 0.03))
    assert est["ok"] and abs(est["t_nm"] - 15) < 1e-6
    assert not OM.estimate(d2, "graphene", (0, 0, 0))["ok"]
    img = np.full((60, 60, 3), 100.0)
    img[20:40, 20:40] = 90.0
    fm = np.zeros((60, 60), bool)
    fm[22:38, 22:38] = True
    sm = np.zeros((60, 60), bool)
    sm[:10] = True
    c, sub = OM.contrast(img, fm, sm)
    assert np.allclose(c, -0.1) and np.allclose(sub, 100)


def test_afm_extras():
    from scipy.special import erf
    from magic.afm import extras as X
    d = np.linspace(0, 6, 400)
    rng = np.random.default_rng(0)
    one = 0.1 * d + 20 * (1 + erf((d - 3) / 0.1)) / 2 + rng.normal(0, 0.2, d.size)
    two = 0.1 * d + 20 * (erf((d - 2) / 0.1) - erf((d - 4) / 0.1)) / 2 + rng.normal(0, 0.2, d.size)
    assert abs(X.fit_step(d, one)["H"] - 20) < 0.2
    assert abs(X.fit_step(d, two, two_sided=True)["H"] - 20) < 0.2
    assert X.layers(3.33, "hBN") == 10 and "10 層 hBN" in X.layer_text(3.33)
    z = np.sin(2 * np.pi * np.arange(256) * 0.05 / 1.0)[None, :].repeat(32, axis=0)    # 週期 1 µm
    k, p = X.psd_1d(z, 0.05)
    assert abs(k[np.argmax(p)] - 1.0) < 0.1
    lag, ac, corr = X.acf_1d(z, 0.05)
    assert 0.1 < corr < 0.3


def test_label_sheet_decodes(tmp_path):
    cv2 = pytest.importorskip("cv2")
    from magic.fab.labels import label_sheet
    p = label_sheet([({"label": f"20{i}", "project": "NbSe2"}, {"type": "hBN/graphene", "start": "2026-10-14"})
                     for i in range(3)], str(tmp_path / "l.png"))
    ok, vals, _, _ = cv2.QRCodeDetector().detectAndDecodeMulti(cv2.imread(p))
    assert ok and sorted(v.split("｜")[0] for v in vals) == ["Magic Tool 樣品 200", "Magic Tool 樣品 201",
                                                               "Magic Tool 樣品 202"]
