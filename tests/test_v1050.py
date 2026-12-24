"""v0.105.0：Curie–Weiss 的 θ（以前單位小就停在 0）、擬合誤差、檔案裡沒有預設欄位、材料名稱打錯。"""
import os
import re

import numpy as np
import pytest

from magic.core import columns as C
from magic.core.fitting import curve_fit
from magic.core.magnet import curie_weiss
from magic.core.peaks import fit_peak
from magic.core.suggest import for_dataset
from magic.raman import materials as M
from magic.raman.strain_doping import decompose, decompose_errors, shift_effect
from magic.readers import load
from magic.runner import run

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = "Time Stamp (sec)"


def _dat(path, cols, title="VSM"):
    """寫一個 Quantum Design 格式的檔（合成資料）。空的欄位給 None。"""
    n = len(next(v for v in cols.values() if v is not None))
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"[Header]\nTITLE,{title}\nBYAPP,{title}\n[Data]\n" + ",".join([H, *cols]) + "\n")
        for i in range(n):
            f.write(",".join([str(i), *("" if v is None or not np.isfinite(v[i]) else repr(float(v[i])) for v in cols.values())]) + "\n")
    return str(path)


T = np.linspace(2, 300, 200)
CHI = 1.6e-4 / (T + 31.4) + 2e-7                                    # 真實樣品的大小：emu/Oe 約 1e-7 ~ 1e-6


# ------------------------------------------------------------------ Curie–Weiss
@pytest.mark.parametrize("scale", [1e-6, 1e-3, 1.0, 1e3, 1e6])
def test_curie_weiss_does_not_depend_on_units(scale):
    """以前 χ 很小（真實的檔都是）就停在起始值，θ 一定是 0。"""
    r = curie_weiss(T, CHI * scale)
    assert r["ok"] and r["theta"] == pytest.approx(-31.4, abs=0.01) and r["C"] / scale == pytest.approx(1.6e-4, rel=1e-3)
    r = curie_weiss(T, (CHI - 2e-7) * scale, with_chi0=False)
    assert r["theta"] == pytest.approx(-31.4, abs=0.01)


def test_curie_weiss_error_is_honest():
    rng = np.random.default_rng(1)
    t = np.linspace(100, 300, 60)
    hit = []
    for _ in range(200):
        r = curie_weiss(t, 3e-4 / (t + 40) + 2e-7 + rng.normal(0, 1e-9, t.size))
        hit.append(abs(r["theta"] + 40) < r["theta_err"])
    assert 0.58 < np.mean(hit) < 0.78, "± 應該大約有 68% 包住真的值"


def test_only_one_curve_fit():
    """有範圍限制的 scipy curve_fit 用絕對門檻，單位小就不會動：一律走 core/fitting.py。"""
    bad = []
    for d, _s, fs in os.walk(os.path.join(ROOT, "magic")):
        for f in fs:
            if f.endswith(".py") and f != "fitting.py":
                if re.search(r"scipy\.optimize import .*curve_fit", open(os.path.join(d, f), encoding="utf-8").read()):
                    bad.append(f)
    assert not bad


def test_bounded_fit_is_scale_free():
    x = np.linspace(0, 10, 60)
    for s in (1e-9, 1.0, 1e9):
        p, _c = curve_fit(lambda t, a, b: a * np.exp(-t / b), x, 3 * s * np.exp(-x / 2.5), p0=(s, 1.0), bounds=([0, 1e-3], [np.inf, 100]))
        assert p[1] == pytest.approx(2.5, rel=1e-4)


# ------------------------------------------------------------------ 應變、摻雜的誤差
def test_strain_error_is_honest():
    rng = np.random.default_rng(0)
    lor = lambda x, a, m, w: a / (1 + ((x - m) / (w / 2)) ** 2)                      # noqa: E731
    x, o, hit = np.arange(1500, 2800, 1.0), (1581.6, 2669.0), []
    t = decompose(1585.0, 2680.0, o)
    for _ in range(200):
        y = lor(x, 300, 1585, 14) + lor(x, 900, 2680, 28) + rng.normal(0, 15, x.size)
        g, d = fit_peak(x, y, (1550, 1620)), fit_peak(x, y, (2620, 2760))
        e, s = decompose(g["pos"], d["pos"], o), decompose_errors(g["pos_err"], d["pos_err"])
        hit.append([abs(e[0] - t[0]) < s[0], abs(e[1] - t[1]) < s[1]])
    assert np.all((0.58 < np.mean(hit, axis=0)) & (np.mean(hit, axis=0) < 0.78)), np.mean(hit, axis=0)


def test_calibration_shift_is_said():
    a = np.array(decompose(1585.0, 2680.0, (1581.6, 2669.0)))
    b = np.array(decompose(1586.0, 2681.0, (1581.6, 2669.0)))
    assert np.allclose(np.abs(b - a), shift_effect())


# ------------------------------------------------------------------ 欄位
def test_only_bridge_3(tmp_path):
    r = 5 + 0.02 * T + np.where(T > 7, 3.0, 0.0)
    f = _dat(tmp_path / "b3.dat", {"Temperature (K)": T, "Magnetic Field (Oe)": 0 * T, "Bridge 1 Resistance (Ohms)": None,
                                   "Bridge 3 Resistance (Ohms)": r}, "Resistivity")
    _fig, res = run("PPMS", "曲線檢視", [f])
    assert any("改用「Bridge 3 Resistance」" in w for w in res.warnings), res.warnings


def test_columns_are_not_mixed(tmp_path):
    """有的檔有 Bridge 1、有的沒有：不要偷偷換（會把不同的東西疊在一起）；Rxx、Rxy 不能換到同一欄。"""
    b = {"Temperature (K)": T, "Magnetic Field (Oe)": 0 * T}
    f1 = _dat(tmp_path / "a.dat", {**b, "Bridge 1 Resistance (Ohms)": T}, "Resistivity")
    f3 = _dat(tmp_path / "b.dat", {**b, "Bridge 3 Resistance (Ohms)": T}, "Resistivity")
    f23 = _dat(tmp_path / "c.dat", {**b, "Bridge 2 Resistance (Ohms)": T, "Bridge 3 Resistance (Ohms)": T}, "Resistivity")
    from magic.core.registry import find
    from magic.runner import make_items, parse_params
    a = find("PPMS", "R–H：磁阻與 Hall")
    p = parse_params(a)
    q, notes = C.fix_params(a.params, p, make_items("PPMS", [f1, f3]))
    assert q["rxx"] == p["rxx"] and not any("改用" in n for n in notes if "Rxx" in n)
    q, _n = C.fix_params(a.params, p, make_items("PPMS", [f23]))
    assert q["rxx"] == "Bridge 3 Resistance (Ohms)" and q["rxy"] == "Bridge 2 Resistance (Ohms)"


def test_mpms_columns(tmp_path):
    """MPMS3 的 Moment 是空的（數字在 Fixed Ctr）；舊 MPMS 寫 Field (Oe)、Long Moment。"""
    m = CHI * 1000
    f = _dat(tmp_path / "m3.dat", {"Temperature (K)": T, "Magnetic Field (Oe)": 0 * T + 1000, "Moment (emu)": None,
                                   "DC Moment Fixed Ctr (emu)": m}, "MPMS3")
    g = _dat(tmp_path / "xl.dat", {"Field (Oe)": 0 * T + 1000, "Temperature (K)": T, "Long Moment (emu)": m}, "MPMS")
    for x in (f, g):
        s = for_dataset(load(x), "SQUID")
        assert s["analysis"] == "Curie–Weiss 擬合", x
        _fig, res = run("SQUID", s["analysis"], [x], **s["params"])
        assert res.tables["CurieWeiss"]["θ (K)"][0] == pytest.approx(-31.4, abs=0.5)
    b = np.r_[np.linspace(-1e4, 1e4, 50), np.linspace(1e4, -1e4, 50)]
    g = _dat(tmp_path / "xlmh.dat", {"Field (Oe)": b, "Temperature (K)": 0 * b + 10, "Long Moment (emu)": b * 1e-7}, "MPMS")
    assert for_dataset(load(g), "SQUID")["analysis"] == "M–H 迴線" and run("SQUID", "M–H 迴線", [g])[1].text


def test_ac_is_not_dc(tmp_path):
    f = _dat(tmp_path / "ac.dat", {"Temperature (K)": 0 * T[:40] + 5 + T[:40] * 1e-5, "Magnetic Field (Oe)": np.linspace(-200, 200, 40),
                                   "AC Moment (emu)": np.linspace(1e-4, 2e-4, 40)})
    assert for_dataset(load(f), "SQUID") is None, "交流磁化率不能當成 M–H"
    _fig, res = run("SQUID", "曲線檢視", [f])
    assert any("交流" in w for w in res.warnings)


@pytest.mark.parametrize("cols,said", [
    ({"Temperature (K)": T, "Magnetic Field (Oe)": 0 * T, "Sample Position (deg)": 0 * T}, "環境紀錄"),
    ({"System Status (Code)": T, "Puck Temp (Kelvin)": T, "Samp HC (mJ/mole-K)": T}, "比熱"),
])
def test_says_what_kind_of_file(tmp_path, cols, said):
    f = _dat(tmp_path / "x.dat", cols, "Resistivity")
    with pytest.raises(C.ColumnNotFound, match=said):
        run("PPMS", "曲線檢視", [f])


# ------------------------------------------------------------------ 名稱打錯
def test_unknown_material_is_an_error():
    """以前找不到就默默當成 MoS₂。"""
    assert M.get("MoS2") == M.get("MoS₂") and M.get("石墨烯") == M.get("石墨烯 / 石墨") and M.get("nbse2") == M.get("NbSe₂（2H）")
    for bad in ("MoS3", "TaS2", "", "打錯了"):                       # TaS₂ 有 2H、1T 兩種：不能猜
        with pytest.raises(ValueError, match="沒有"):
            M.get(bad)


def test_unknown_choice_is_an_error(tmp_path):
    f = _dat(tmp_path / "a.dat", {"Temperature (K)": T, "Bridge 1 Resistance (Ohms)": T}, "Resistivity")
    with pytest.raises(ValueError, match="沒有「打錯」這個選項"):
        run("PPMS", "R–T 與 Tc", [f], method="打錯")
