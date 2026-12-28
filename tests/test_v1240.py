"""v0.124.0：鐵磁體的 Hc / Mr / Ms；SdH 的有效質量（不再偏低）和 Dingle 溫度；各種 ± 誤差真的蓋得住答案；Raman 面積只算峰範圍內。"""
import numpy as np
import pytest

pytest.importorskip("scipy")
from magic.core import mhloop as ML  # noqa: E402
from magic.core import quantum as Q  # noqa: E402
from magic.core import qd  # noqa: E402


# ------------------------------------------------------------------ M–H
def _loop(Hc, Ms, w, step, seed, noise=1e-7, sc=False):
    r = np.random.default_rng(seed)
    g = np.unique(np.r_[np.arange(0, 2001, step), np.linspace(2000, 5e4, 40)])
    full, H, M, br, n = np.r_[-g[::-1], g[1:]], [], [], [], 0
    for h, way in ((g, 0), (full[::-1], -1), (full, 1)):
        M.append(Ms * np.exp(-np.abs(h) / 3000) * (-way or -1) if sc else Ms * np.tanh((h - way * Hc) / w))
        H.append(h)
        br.append((slice(n, n + h.size), way))
        n += h.size
    H = np.concatenate(H)
    return H, np.concatenate(M) - 2e-10 * H + r.normal(0, noise, H.size), br


@pytest.mark.parametrize("Hc,w,step", [(200, 100, 20), (200, 5, 20), (1000, 600, 50)])
def test_ferromagnet_numbers_and_errors(Hc, w, step):
    z = []
    for s in range(60):
        f = ML.analyze(*_loop(Hc, 1e-5, w, step, s))
        assert f["kind"] == "fm" and f["hyst"] and not f["loose"]
        assert abs(f["hc"] / Hc - 1) < 0.03 and abs(f["ms"] / 1e-5 - 1) < 0.04
        z.append([(f["hc"] - Hc) / f["hc_err"], (f["mr"] - 1e-5 * np.tanh(Hc / w)) / f["mr_err"], (f["ms"] - 1e-5) / f["ms_err"]])
    assert (np.mean(np.abs(z) < 2, axis=0) > 0.86).all()


def test_noise_superconductor_and_paramagnet_are_not_loops():
    for s in range(60):
        assert ML.analyze(*_loop(1, 0, 1, 20, s))["kind"] == "other"
        assert ML.analyze(*_loop(1, 1e-5, 1, 20, s, sc=True))["kind"] == "other"
        assert not ML.analyze(*_loop(0, 1e-5, 8000, 20, s, noise=3e-7))["hyst"]
    H, M, br = _loop(200, 1e-5, 100, 20, 0)
    m = H >= 0
    assert ML.analyze(H[m], M[m], [(slice(0, int(m.sum())), 1)]) is None, "只掃一邊：算不出來"


def test_linear_background_keeps_ms():
    H, M, _ = _loop(200, 1e-5, 100, 20, 1)
    assert abs(ML.high_field(H, M, 3e4)["chi"] + 2e-10) < 5e-12
    one = np.abs(H) >= 3e4
    assert abs(np.polyfit(H[one], M[one], 1)[0] + 2e-10) > 1.5e-10, "以前的做法：Ms 被當成斜率"


def test_mh_page(tmp_path):
    from magic.runner import run
    from magic.testdata import TRUTH, squid_fm, squid_mh
    r = run("SQUID", "M–H 迴線", [squid_fm(str(tmp_path / "fm.dat"))])[1]
    t = r.tables["MH_loop"].iloc[0]
    assert abs(t["Hc (Oe)"] - TRUTH["fm_Hc"]) < 3 and [c[0] for c in r.card] == ["Hc", "Mr", "Ms"] and "MH_fields" not in r.tables
    assert not run("SQUID", "M–H 迴線", [str(tmp_path / "fm.dat")], kind="超導體（H_peak、H_c）")[1].tables.get("MH_loop") is not None
    r = run("SQUID", "M–H 迴線", [squid_mh(str(tmp_path / "sc.dat"))])[1]
    assert [c[0] for c in r.card] == ["H_c,10%"] and "MH_loop" not in r.tables


# ------------------------------------------------------------------ SdH
B = np.linspace(-9, 9, 1801)
A = np.maximum(np.abs(B), 0.05)


def _curve(T, F, m, TD, noise, rng, extra=0.0):
    X = np.minimum(Q.LK_ALPHA * T * m / A, 300)
    return 100 + 0.4 * B ** 2 + 20 * X / np.sinh(X) * np.exp(-Q.LK_ALPHA * TD * m / A) * np.cos(2 * np.pi * F / A + 1) + extra + rng.normal(0, noise, B.size)


@pytest.mark.parametrize("F,m,TD,temps", [(48.3, 0.05, 8, (2, 5, 10, 15, 20)), (300, 0.2, 3, (1.5, 2, 3, 4, 6)), (12, 0.02, 20, (2, 5, 10, 15, 20))])
def test_mass_and_dingle(F, m, TD, temps):
    """v0.123 以前 m* 只有正確值的一半左右（用一個平均磁場代表整段）。"""
    z = []
    for s in range(12):
        rng = np.random.default_rng(s)
        cut = [Q.positive_branch(B, _curve(T, F, m, TD, 0.05, rng)) for T in temps]
        f = Q.sdh_model_fit([(T, x[x >= 0.9], y[x >= 0.9]) for T, (x, y) in zip(temps, cut)], F * 1.01, m=0.06, fit_m=True)
        d = Q.dingle(f)
        assert f["ok"] and abs(f["m"] / m - 1) < 0.02 and abs(d["T_D"] / TD - 1) < 0.05 and abs(f["F"] / F - 1) < 0.002
        z.append([(f["m"] - m) / f["m_err"], (d["T_D"] - TD) / d["T_D_err"]])
    assert np.mean(np.abs(z) < 3) > 0.9
    assert abs(d["tau"] - Q.HBAR / (2 * np.pi * Q.KB * TD)) / d["tau"] < 0.05


def _sdh(tmp_path, temps, extra=None, **kw):
    from magic.runner import run
    rng, out = np.random.default_rng(3), []
    for T in temps:
        p = tmp_path / f"s{T}.dat"
        R = _curve(T, 48.3, 0.05, 8, 0.05, rng, 0.0 if extra is None else extra(T))
        p.write_text("[Header]\nTITLE,synthetic\n[Data]\nTemperature (K),Magnetic Field (Oe),Bridge 1 Resistance (Ohms)\n"
                     + "\n".join(f"{T},{b * 1e4:.3f},{r:.9g}" for b, r in zip(B, R)) + "\n", encoding="utf-8")
        out.append(str(p))
    return run("PPMS", "SdH 量子振盪（FFT、有效質量）", out, **kw)[1]


def test_sdh_page_lists_only_what_it_can(tmp_path):
    r = _sdh(tmp_path, (2, 5, 10, 15))
    assert abs(r.summary["m_eff"] - 0.05) < 0.001 and abs(r.summary["T_D"] - 8) < 0.2 and r.summary["F_err"] > 0 and "T_D" in [c[0] for c in r.card]
    one = _sdh(tmp_path, (2,))
    assert "m_eff" not in one.summary and "T_D" not in one.summary and "只有一個溫度" in one.text
    given = _sdh(tmp_path, (2,), m_eff=0.05)
    assert abs(given.summary["T_D"] - 8) < 0.2 and "m_eff" not in given.summary
    few = _sdh(tmp_path, (2, 5, 10, 15), bwin=(6.0, 9.0))
    assert "T_D" not in few.summary, few.text
    two = _sdh(tmp_path, (2, 5, 10, 15), extra=lambda T: 0.7 * (_curve(T, 85, 0.05, 8, 0, np.random.default_rng(0)) - 100 - 0.4 * B ** 2))
    assert "T_D" not in two.summary and "兩個以上的頻率" in two.text


def test_two_equal_frequencies_are_still_oscillations():
    """v0.123.0：兩個一樣強的頻率會被說成看不到振盪。"""
    for s, F2 in enumerate((85, 65, 20)):
        rng = np.random.default_rng(s)
        r = Q.sdh_auto(B, _curve(2, 48.3, 0.05, 8, 0.05, rng) + _curve(2, F2, 0.05, 8, 0, rng) - 100, None, None)
        assert r["visible"] and min(abs(r["f0"] / 48.3 - 1), abs(r["f0"] / F2 - 1)) < 0.05, F2


@pytest.mark.parametrize("both", [True, False])
def test_slow_noise_is_not_an_oscillation(both):
    """前後點有關聯的雜訊（lock-in 時間常數、平滑過）：v0.123.0 有 13–40% 會被當成振盪。"""
    b = np.linspace(-9, 9, 901) if both else np.linspace(0.02, 9, 901)
    for w in (7, 21):
        n = sum(Q.sdh_auto(b, 100 + 0.1 * b ** 2 + np.convolve(np.random.default_rng(s).normal(0, 0.1, 900 + w), np.ones(w) / w, "valid"), None, None)["visible"]
                for s in range(60))
        assert n <= 4, (w, n)
        x = np.convolve(np.random.default_rng(1).normal(0, 3, B.size + w - 1), np.ones(w) / w, "valid")
        y = _curve(2, 48.3, 0.05, 8, 0, np.random.default_rng(1)) + x
        m = slice(None) if both else B > 0
        assert Q.sdh_auto(B[m], y[m], None, None)["visible"], "真的振盪照樣認得出來"


# ------------------------------------------------------------------ Tc、Raman 的誤差
@pytest.mark.parametrize("w,dT,noise", [(0.08, 0.02, 0.004), (0.08, 0.02, 0.02), (0.02, 0.1, 0.002)])
@pytest.mark.parametrize("name", ["50%（中點）", "90%（onset）", "10%（零電阻 / 完全抗磁）"])
def test_tc_error_covers_the_truth(w, dT, noise, name):
    from magic.core.transition import pick_tc, tc_error, transition
    off = {"5": 0.0, "9": w * np.log(9), "1": -w * np.log(9)}[name[0]]
    hit = 0
    for s in range(80):
        r = np.random.default_rng(s)
        Tc = 7 + 0.2 * r.random()
        T = np.arange(3, 14, dT)
        res = transition(T, 1 / (1 + np.exp(-(T - Tc) / w)) + r.normal(0, noise, T.size))
        hit += abs(pick_tc(res, name) - Tc - off) < 2 * tc_error(res, name)
    assert hit >= 72
    assert np.isnan(tc_error(res, "最大斜率 |dy/dT|"))


def test_raman_errors_also_for_smoothed_spectra():
    from magic.core.peaks import fit_peak
    x = np.arange(2615, 2765, 1.1)
    for smooth in (False, True):
        z = []
        for s in range(80):
            n = np.random.default_rng(s).normal(0, 30, x.size + 4)
            n = np.convolve(n, np.ones(5) / 5, "valid") * 2 if smooth else n[:x.size]
            f = fit_peak(x, 900 / (1 + ((x - 2680) / 15) ** 2) + n, (2620, 2760))
            z.append([(f["pos"] - 2680) / f["pos_err"], (f["fwhm"] - 30) / f["fwhm_err"], (f["height"] - 900) / f["height_err"]])
        assert (np.mean(np.abs(z) < 2, axis=0) > 0.86).all(), smooth


def test_area_ratio_inside_the_window(tmp_path):
    from magic.core.peaks import window_area
    from magic.runner import run
    from magic.testdata import raman
    x = np.linspace(0, 10, 101)
    assert abs(window_area(x[::-1], np.full(101, 2.0), (2, 8)) - 12) < 1e-9 and np.isnan(window_area(x, x, (20, 30)))
    t = run("Raman", "石墨烯 G / 2D 峰", [raman(str(tmp_path / "g.txt"))])[1].tables["peaks"].iloc[0]
    assert t["A(2D)/A(G) 面積比"] < t["A(2D)/A(G)（以前的算法）"] and t["G 位置誤差"] > 0


# ------------------------------------------------------------------ 寫法
def test_value_and_error_have_the_same_digits():
    assert qd.pair(7.2034, 0.0031) == ("7.2034", "± 0.0031") and qd.pair(1582.13, 0.23) == ("1582.1", "± 0.2")
    assert qd.with_err(9.956e-6, 5.6e-8, "emu") == "(9.956 ± 0.056)×10⁻⁶ emu" and qd.with_err(3.01, np.nan, "K") == "3.01 K"
    assert qd.pair(-1.5, 19000) == ("-2", "± 19000")


def test_errors_go_to_the_batch_table():
    from magic.core.overview import card_values
    v = card_values([("Tc 第1段↓", "7.203 K", "50% ± 0.003"), ("n", "5.00×10¹² cm⁻²", "電洞 ± 0.2%"), ("RRR", "12", "R 室溫 / R 正常態")])
    assert v["Tc 第1段↓ 誤差"] == 0.003 and abs(v["n 誤差"] - 0.01) < 1e-9 and "RRR 誤差" not in v


def test_different_parameters_are_rounded():
    import pandas as pd

    from magic.etching._common import different_columns
    out = different_columns(pd.DataFrame({"P": [1.33322, 5.0], "Q": [1.00001, 1.00002]}), cols=("P", "Q"))
    assert out[0] == "P（1.333、5）" and "1.00001" in out[1]


# ------------------------------------------------------------------ 測試的暫存資料
def test_temp_cleanup_waits_but_still_fails_for_open_files(tmp_path):
    pytest.importorskip("tkinter")
    from magic.selftest import _leftovers, still_there
    now = [0.0]

    def tick(s):
        now[0] += s
    n = []
    left, _t = still_there(lambda: n.append(1) or (["d"] if len(n) < 4 else []), sleep=tick, clock=lambda: now[0])
    assert left == [] and len(n) == 4, "剛好有別的程式在讀：等一下就刪得掉"
    now[0] = 0.0
    left, t = still_there(lambda: ["d"], sleep=tick, clock=lambda: now[0])
    assert left == ["d"] and 20 <= t < 21, "一直開著的：照樣不通過"
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.db").write_text("x", encoding="utf-8")
    assert _leftovers([str(tmp_path)]) == [str((tmp_path / "sub" / "a.db").relative_to(tmp_path))]
