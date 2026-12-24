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


# ------------------------------------------------------------------ 白話、長檔名
def test_every_analysis_has_plain_words():
    """簡單模式：每個分析都要有「回答什麼問題」和「圖怎麼看」；白話裡不能只有術語。"""
    from magic.core import plain as PL
    from magic.runner import list_analyses
    names = {(i, n) for i, ns in list_analyses().items() for n in ns}
    assert names == set(PL.TEXT), names ^ set(PL.TEXT)
    for (i, n), (q, how) in PL.TEXT.items():
        assert 4 < len(q) <= 24 and 12 < len(how) <= 62, (n, len(q), len(how))
        assert how.endswith("。") and not re.search(r"擬合參數|共變異|正規化|外插|梯度", q + how), n


def test_plain_answers(tmp_path):
    from magic.core import plain as PL
    from magic.testdata import write_all
    d = str(tmp_path)
    write_all(d)
    for inst, name, f, kw, want in (
            ("PPMS", "R–T 與 Tc", "PPMS/synthetic_300K_2K_300K.dat", {}, "攝氏 −266 度"),
            ("PPMS", "R–H：磁阻與 Hall", "PPMS/synthetic_xHall_RH_2K.dat", {}, "電洞"),
            ("SQUID", "M–T 與 Tc", "SQUID/synthetic_In_MT_ZFC_FC.dat", {}, "把磁場推出去"),
            ("Raman", "石墨烯 G / 2D 峰", "Raman/synthetic_monolayer.txt", {}, "只有一層"),
            ("Raman", "材料峰分析（選材料）", "Raman/synthetic_tmd_MoS2_1L.txt", {"material": "MoS2"}, "1 層"),
            ("PPMS", "曲線檢視", "PPMS/synthetic_300K_2K_300K.dat", {}, None),
            ("PPMS", "R–T 與 Tc", "PPMS/synthetic_xHall_RH_2K.dat", {}, None)):       # 沒有 Tc：不要講
        _fig, r = run(inst, name, [os.path.join(d, f)], **kw)
        a = PL.answer(inst, name, r)
        assert (want in a) if want else a == "", (name, a)


def test_wrap_cjk():
    from magic.gui.answer_band import wrap_cjk
    m = lambda s: sum(1 if ord(c) < 0x2e80 else 2 for c in s)                          # noqa: E731
    out = wrap_cjk(m, "冷到 3.41 K（攝氏 −270 度）附近，開始把磁場推出去，這是超導體的特徵。", 24).split("\n")
    assert all(m(x) <= 26 for x in out) and not any(x[0] in "，。）" for x in out), out
    assert "".join(out).replace(" ", "") == "冷到3.41K（攝氏−270度）附近，開始把磁場推出去，這是超導體的特徵。"
    assert not any(x.endswith("−") or x.endswith("3.") for x in out)


def test_long_names_do_not_squeeze_the_plot(tmp_path):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    b = {"Temperature (K)": T, "Magnetic Field (Oe)": 0 * T + 1000}
    fs = [_dat(tmp_path / (f"2026-12-24_sample{k}_" + "very_long_name_" * 4 + f"{k}.dat"), {**b, "Moment (emu)": CHI * 1000 * k}) for k in (1, 2)]
    fig = Figure(figsize=(5.2, 3.2), layout="constrained")
    cv = FigureCanvasAgg(fig)
    run("SQUID", "Curie–Weiss 擬合", fs, fig=fig)
    cv.draw()
    assert all(ax.get_position().width > 0.3 for ax in fig.axes), [ax.get_position().width for ax in fig.axes]
    assert all(len(t.get_text()) <= 31 and t._mt_full for ax in fig.axes if ax.get_legend() for t in ax.get_legend().get_texts())


def test_no_chinese_inside_strftime():
    """Python 3.9 的 Windows：strftime 的格式裡有中文會丟 UnicodeEncodeError（首頁「接著上次」差點當掉）。"""
    bad = []
    for d, _s, fs in os.walk(os.path.join(ROOT, "magic")):
        for f in fs:
            if f.endswith(".py"):
                for k, line in enumerate(open(os.path.join(d, f), encoding="utf-8"), 1):
                    if re.search(r"strftime\([^)]*[\u4e00-\u9fff]", line):
                        bad.append(f"{f}:{k}")
    assert not bad, bad


def test_nice_time():
    import datetime as dt
    from magic.gui.welcome import nice_time
    now = dt.datetime.now().replace(hour=9, minute=5)
    f = lambda days: nice_time((now - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M"))      # noqa: E731
    assert f(0) == "今天 09:05" and f(1) == "昨天" and f(3) == "3 天前" and "/" in f(30) and nice_time("壞掉的") == ""
