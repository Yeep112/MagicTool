"""v0.73.0：量子傳輸分析（SdH FFT + 有效質量、弱局域化 HLN、兩種載子）。用合成資料檢查答案對不對。"""
import numpy as np
import pandas as pd
import pytest

from magic.core import quantum as Q

pytest.importorskip("scipy")

F_TRUE, M_TRUE = 30.0, 0.05


def _dat(path, df):
    """寫成 PPMS 的 .dat（[Header] … [Data]），讀檔時才會認成 PPMS。"""
    with open(path, "w", encoding="latin-1", newline="") as f:
        f.write("[Header]\nTITLE,合成資料\n[Data]\n".encode("utf-8").decode("latin-1"))
        df.to_csv(f, index=False)
    return str(path)


def _sdh_frame(temps=(2.0, 5.0, 10.0, 15.0)):
    rows = []
    B = np.concatenate([np.linspace(-9, 9, 3001)])
    for t in temps:
        amp = Q.lk_factor(t, M_TRUE, np.abs(B) + 1e-9)
        osc = 2.0 * amp * np.exp(-1.5 / (np.abs(B) + 1e-9)) * np.cos(2 * np.pi * F_TRUE / (np.abs(B) + 1e-9))
        R = 100 + 5 * B ** 2 + osc
        rows.append(pd.DataFrame({"Temperature (K)": t, "Magnetic Field (Oe)": B * 1e4, "Bridge 1 Resistance (Ohms)": R}))
    return pd.concat(rows, ignore_index=True)


def test_sdh_core_frequency_and_mass():
    df = _sdh_frame()
    out = []
    for t, g in df.groupby("Temperature (K)"):
        r = Q.sdh_fft(g["Magnetic Field (Oe)"] / 1e4, g["Bridge 1 Resistance (Ohms)"], 2.0, 9.0)
        assert r["ok"]
        out.append((t, r))
    f0 = Q.fft_peaks(out[0][1]["F"], out[0][1]["A"], fmin=Q.min_freq(2.0, 9.0))[0][0]
    assert abs(f0 - F_TRUE) / F_TRUE < 0.05
    amps = [Q.amp_near(r["F"], r["A"], f0) for _t, r in out]
    lk = Q.lk_fit([t for t, _ in out], amps, float(np.mean([r["Beff"] for _t, r in out])))
    assert lk["ok"] and abs(lk["m"] - M_TRUE) / M_TRUE < 0.25
    assert Q.n_from_freq(F_TRUE, 4) == pytest.approx(4 * 1.602176634e-19 * F_TRUE / 6.62607015e-34 * 1e-4, rel=1e-6)


def test_hln_recovers_alpha_and_bphi():
    B = np.linspace(-0.4, 0.4, 401)
    sig = 1e-3 + Q.hln(B, -0.5, 0.02)
    f = Q.hln_fit(B, sig, bmax=0.4)
    assert f["ok"] and f["alpha"] == pytest.approx(-0.5, abs=0.02) and f["B_phi"] == pytest.approx(0.02, rel=0.05)
    assert "WAL" in f["kind"]
    assert Q.l_phi_nm(0.02) == pytest.approx(np.sqrt(Q.HBAR / (4 * Q.E * 0.02)) * 1e9, rel=1e-6)


def test_two_band_recovers_and_orders():
    B = np.linspace(0, 9, 200)
    rxx, rxy = Q.two_band(B, -2e12, 2000.0, 5e11, 20000.0)
    f = Q.two_band_fit(B, rxx, rxy)
    assert f["ok"] and f["mu1"] <= f["mu2"]
    assert f["n1"] == pytest.approx(-2e12, rel=0.05) and f["mu2"] == pytest.approx(20000, rel=0.05)
    assert Q.kind_of(f["n1"]) == "電子" and Q.kind_of(f["n2"]) == "電洞"


def test_analyses_end_to_end(tmp_path):
    from magic import runner
    p = _dat(tmp_path / "P099_sdh_Bz.dat", _sdh_frame())
    _fig, res = runner.run("PPMS", "SdH 量子振盪（FFT、有效質量）", [p], bwin="2, 9")
    assert any(k == "F" for k, *_ in res.card) and any(k == "m*" for k, *_ in res.card), res.text

    B = np.linspace(-0.4, 0.4, 401)
    wl = _dat(tmp_path / "wl.dat", pd.DataFrame({"Magnetic Field (Oe)": B * 1e4,
                                                 "Bridge 1 Resistance (Ohms)": 1 / (1e-3 + Q.hln(B, -0.5, 0.02)) * 2}))
    _fig, res = runner.run("PPMS", "弱局域化 / 反弱局域化（HLN）", [wl], w_um=2, l_um=4, bmax=0.4)
    assert "反弱局域化" in res.text and not any("沒有通道寬" in w for w in res.warnings), res.text

    Bb = np.linspace(-9, 9, 361)
    rxx, rxy = Q.two_band(np.abs(Bb), -2e12, 2000.0, 5e11, 20000.0)
    rxy = np.sign(Bb) * rxy
    tb = _dat(tmp_path / "tb.dat", pd.DataFrame({"Magnetic Field (Oe)": Bb * 1e4, "Bridge 1 Resistance (Ohms)": rxx * 2,
                                                 "Bridge 2 Resistance (Ohms)": rxy}))
    _fig, res = runner.run("PPMS", "兩種載子擬合（ρxx + ρxy）", [tb], w_um=2, l_um=4)
    rows = res.summary["rows"]
    assert rows and rows[0]["n1 (cm⁻²)"] == pytest.approx(-2e12, rel=0.05), res.text
    _fig, res = runner.run("PPMS", "兩種載子擬合（ρxx + ρxy）", [tb])
    assert not res.summary["rows"] and res.warnings


def _hc2_frame(kind, Tc=7.0, xi_nm=10.0, d_nm=5.0):
    """R–T 在好幾個固定磁場。⊥：Tc(H) = Tc(1 − H/a)；∥（薄膜）：Tc(H) = Tc(1 − H²/c)。"""
    from magic.core.transport import PHI0
    a = PHI0 / (2 * np.pi * (xi_nm * 1e-9) ** 2)
    sc = np.sqrt(12) * PHI0 / (2 * np.pi * xi_nm * 1e-9 * d_nm * 1e-9)
    fields = np.linspace(0.3, 2.0, 6) if kind == "perp" else np.linspace(3, 16, 6)
    T = np.linspace(1.8, 9, 400)
    rows = []
    for h in fields:
        tch = Tc * (1 - h / a) if kind == "perp" else Tc * (1 - h ** 2 / sc ** 2)
        rows.append(pd.DataFrame({"Temperature (K)": T, "Magnetic Field (Oe)": h * 1e4,
                                  "Bridge 1 Resistance (Ohms)": 50 / (1 + np.exp(-(T - tch) / 0.03))}))
    return pd.concat(rows, ignore_index=True)


def test_hc2_anisotropy(tmp_path):
    from magic import runner
    from magic.ppms import hc2_aniso as HA
    assert HA.orient_of("NbSe2_Hc2_perp.dat", HA.HOW[0]) == "⊥" and HA.orient_of("x_para_RT.dat", HA.HOW[0]) == "∥"
    assert HA.orient_of("x_param.dat", HA.HOW[0]) == ""
    assert HA.orient_of("s1_By_RT.dat", HA.HOW[1]) == "⊥" and HA.orient_of("s1_By_RT.dat", HA.HOW[2]) == "∥"
    a = _dat(tmp_path / "S1_perp.dat", _hc2_frame("perp"))
    b = _dat(tmp_path / "S1_para.dat", _hc2_frame("para"))
    _fig, res = runner.run("PPMS", "Hc2 異向性（⊥ 與 ∥）", [a, b])
    assert res.summary["perp_xi_nm"] == pytest.approx(10, rel=0.05), res.text
    card = {k: v for k, v, *_ in res.card}
    assert abs(float(card["d"].split()[0]) - 5) < 0.4 and float(card["γ"]) > 1, res.text
    _fig, res = runner.run("PPMS", "Hc2 異向性（⊥ 與 ∥）", [a])
    assert any("同時選" in w for w in res.warnings)
