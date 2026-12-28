"""v0.123.0：沒有訊號時不給數字、真的有訊號時照樣認得出來；沒降到 0 的 Tc、削平的 Raman 峰；壞檔訊息；可信度標示。"""
import types

import numpy as np
import pytest

pytest.importorskip("scipy")
from magic.core import confidence as K  # noqa: E402
from magic.core import quantum as Q  # noqa: E402
from magic.core import transport as TR  # noqa: E402

B = np.linspace(-9, 9, 901)
A = np.maximum(np.abs(B), 0.05)


def _osc(F, amp):
    return amp * np.exp(-8 / A + 8 / 9) * np.cos(2 * np.pi * F / A)


# ------------------------------------------------------------------ SdH
def test_sdh_noise_and_smooth_backgrounds_are_not_oscillations():
    rng = np.random.default_rng(1)
    shapes = [lambda: 100 + 0.1 * B ** 2, lambda: 100 + 3 * np.abs(B), lambda: 100 + 20 * B ** 2 / (1 + B ** 2),
              lambda: 100 + 10 * np.tanh(np.abs(B) / 2), lambda: 100 - 3 * np.exp(-np.abs(B) / 0.3)]
    hit = [k for k in range(50) if Q.sdh_auto(B, shapes[k % 5]() + rng.normal(0, 0.03, B.size), None, None)["visible"]]
    assert len(hit) <= 1, hit


@pytest.mark.parametrize("F", [12.0, 55.0, 200.0])
def test_sdh_found_without_choosing_a_field_window(F):
    """v0.122 以前範圍空白 = 從最低磁場開始，振幅是雜訊 20 倍也找不到。"""
    rng = np.random.default_rng(2)
    r = Q.sdh_auto(B, 100 + 0.1 * B ** 2 + 2 * A + _osc(F, 0.3) + rng.normal(0, 0.05, B.size), None, None)
    assert r["visible"] and r["auto"] and abs(r["f0"] - F) < 0.05 * F


def test_sdh_noise_free_signal_with_user_window():
    r = Q.sdh_auto(B, 100 + 5 * B ** 2 + _osc(30, 1.0), 2.0, 9.0)
    assert r["visible"] and not r["auto"] and abs(r["f0"] - 30) < 1.5 and r["bmin"] == 2.0


# ------------------------------------------------------------------ HLN、Hall、Curie–Weiss
def test_hln_needs_a_cusp():
    rng = np.random.default_rng(3)
    b = np.linspace(-0.5, 0.5, 401)
    for sig in (1e-3 + rng.normal(0, 1e-7, b.size), 1 / (1000 * (1 + 0.02 * b ** 2)) + rng.normal(0, 1e-8, b.size)):
        f = Q.hln_fit(b, sig, bmax=0.5)
        assert f["ok"] and not f["visible"] and f["why"]
    f = Q.hln_fit(b, 1e-3 + Q.hln(b, -0.5, 0.005) + rng.normal(0, 1e-6, b.size), bmax=0.5)
    assert f["visible"] and abs(f["alpha"] + 0.5) < 0.1


def test_hall_error_covers_the_truth_and_noise_is_rejected():
    rng = np.random.default_rng(4)
    b = np.linspace(-9, 9, 201)
    off = []
    for _ in range(100):
        y = 2.0 * b + rng.normal(0, 0.5, b.size)
        off.append(abs(TR.hall_fit(b, y)[0] - 2.0) / TR.hall_err(b, y))
    assert np.mean(np.array(off) < 2) > 0.85
    noise = [abs(TR.hall_fit(b, y)[0]) / TR.hall_err(b, y) for y in rng.normal(0, 0.5, (200, b.size))]
    assert max(noise) < 4.5 and np.mean(np.array(noise) > 4) < 0.01


def test_curie_weiss_flat_or_negative():
    from magic.core.magnet import curie_weiss
    rng = np.random.default_rng(5)
    T = np.linspace(2, 300, 400)
    assert not curie_weiss(T, -2e-6 + rng.normal(0, 1e-8, 400))["visible"]
    neg = curie_weiss(T, -2e-6 - 1e-6 / (T + 3) + rng.normal(0, 1e-9, 400))
    assert not neg["visible"] and "負" in neg["why"]
    good = curie_weiss(T, 1e-6 / (T + 3) + rng.normal(0, 1e-9, 400))
    assert good["visible"] and abs(good["theta"] + 3) < 0.2


def test_mh_noise_has_no_critical_field():
    from magic.squid.mh_loop import _side
    rng = np.random.default_rng(8)
    H = np.linspace(5e4, -5e4, 401)
    for _ in range(50):
        M = rng.normal(0, 1e-7, H.size)
        assert np.isnan(_side(H, M, 1)[0]) and np.isnan(_side(H, M, -1)[2])
    H2 = np.linspace(1000, -1000, 401)
    M = -1e-5 * np.sign(H2) * np.exp(-((np.abs(H2) - 200) / 150) ** 2) + rng.normal(0, 1e-8, H.size)
    assert abs(_side(H2, M, 1)[0] - 200) < 60


# ------------------------------------------------------------------ Tc 沒有降到 0
def _rt(tmp_path, name, T, R):
    p = tmp_path / name
    p.write_text("\n".join(["[Header]", "TITLE,synthetic", "[Data]", "Temperature (K),Magnetic Field (Oe),Bridge 1 Resistance (Ohms)"]
                           + [f"{t:.4f},0,{r:.6g}" for t, r in zip(T, R)]) + "\n", encoding="utf-8")
    return str(p)


def test_tc_without_zero_resistance_is_flagged(tmp_path):
    from magic import runner
    T = np.linspace(300, 2, 600)
    jump = runner.run("PPMS", "R–T 與 Tc", [_rt(tmp_path, "jump.dat", T, np.where(T > 120, 20, 8) + 0.01 * T)])[1]
    assert "沒有降到 0" in jump.text and "像接觸突然變化" in jump.text and any("沒有降到 0" in w for w in jump.warnings)
    assert "⚠" in jump.card[0][2] and K.verdict(jump)[0] == "check"
    real = runner.run("PPMS", "R–T 與 Tc", [_rt(tmp_path, "sc.dat", T, (12 + 0.04 * T) / (1 + np.exp(-(T - 7.2) / 0.05)))])[1]
    assert "沒有降到 0" not in real.text and K.verdict(real)[0] == "ok"
    from magic.core import plain
    assert "還不能說是超導" in plain.answer("PPMS", "R–T 與 Tc", jump) and "超導" in plain.answer("PPMS", "R–T 與 Tc", real)


# ------------------------------------------------------------------ Raman
def _raman(tmp_path, name, y, x=None):
    x = np.linspace(1100, 3000, 1800) if x is None else x
    p = tmp_path / name
    p.write_text("\n".join(f"{a:.2f} {b:.2f}" for a, b in zip(x, y)), encoding="utf-8")
    return str(p)


def test_raman_clipped_missing_and_outside(tmp_path):
    from magic import runner
    rng = np.random.default_rng(6)
    x = np.linspace(1100, 3000, 1800)
    lor = 500 + 9000 / (1 + ((x - 2680) / 14) ** 2) + 3000 / (1 + ((x - 1582) / 7) ** 2) + rng.normal(0, 5, x.size)
    name = "石墨烯 G / 2D 峰"
    ok = runner.run("Raman", name, [_raman(tmp_path, "ok.txt", lor)])[1]
    assert "可能是單層" in ok.text and "削平" not in ok.text
    sat = runner.run("Raman", name, [_raman(tmp_path, "sat.txt", np.minimum(lor, 4000))])[1]
    assert "削平" in sat.text and "看不出來" in sat.text and "多層或" not in sat.text
    flat = runner.run("Raman", name, [_raman(tmp_path, "flat.txt", 500 + rng.normal(0, 8, x.size))])[1]
    row = flat.tables["peaks"].iloc[0]
    assert np.isnan(row["G 位置 (cm⁻¹)"]) and np.isnan(row["A(2D)/A(G) 面積比"]) and np.isnan(row["舊方法 Δ (cm⁻¹)"])
    low = runner.run("Raman", name, [_raman(tmp_path, "low.txt", 500 + rng.normal(0, 8, 500), np.linspace(100, 500, 500))])[1]
    assert "100–500 cm⁻¹" in low.text and low.warnings


def test_clipped_ignores_real_peaks_and_low_counts():
    from magic.core.peaks import clipped
    rng = np.random.default_rng(7)
    x = np.arange(2600, 2760, 0.5)
    assert not clipped(x, np.round(3000 / (1 + ((x - 2680) / 14) ** 2)), (2620, 2760))
    assert not clipped(x, rng.integers(0, 3, x.size).astype(float), (2620, 2760))
    assert clipped(x, np.minimum(9000 / (1 + ((x - 2680) / 14) ** 2), 4000.0), (2620, 2760))


# ------------------------------------------------------------------ 壞檔
def test_broken_files_say_what_is_wrong(tmp_path):
    from magic.readers import load
    for name, data, want in (("empty.dat", b"", "是空的"), ("zero.dat", b"\x00" * 50, "是空的"), ("junk.dat", "亂寫 %%%\n".encode() * 20, "看不出是 PPMS"),
                             ("same.txt", b"100.0 5\n" * 50, "同一個數字"), ("text.txt", b"hello\n" * 9, "兩欄數字")):
        p = tmp_path / name
        p.write_bytes(data)
        with pytest.raises(ValueError, match=want):
            load(p, use_cache=False)
    p = tmp_path / "nan.txt"
    p.write_text("\n".join(f"{i} {'nan' if i % 7 == 3 else i}" for i in range(50)), encoding="utf-8")
    assert np.isfinite(load(p, use_cache=False).df.to_numpy(float)).all()


# ------------------------------------------------------------------ 可信度、介面用的小函式
def test_verdict_levels():
    R = types.SimpleNamespace
    assert K.verdict(R(text="Tc = 7 K", card=[("Tc", "7 K", "")], warnings=[]))[0] == "ok"
    assert K.verdict(R(text="Tc = 7 K", card=[("Tc", "7 K", "")], warnings=["a", "b"])) == ("check", "⚠ 要看一下（2 項）")
    assert K.verdict(R(text="✗ 看不到振盪", card=[], warnings=["x"]))[0] == "none"
    assert K.verdict(R(text="層數參考：看不出來", card=[("層數參考", "看不出來", "")], warnings=[]))[0] == "none"
    assert K.verdict(R(text="", card=[("a", "—", ""), ("b", "3", "")], warnings=[]))[0] == "check"
    assert K.verdict(R(text="1332 點", card=[], warnings=[])) == ("", "")


def test_trust_is_exported(tmp_path):
    import json

    from magic.core.records import export_result
    r = types.SimpleNamespace(text="Tc", card=[("Tc", "7 K", "")], warnings=["沒有降到 0"], tables={}, summary={})
    out = export_result(tmp_path, "PPMS", "R–T 與 Tc", None, r, {}, [], "0.123.0")
    assert json.loads((out / "result.json").read_text(encoding="utf-8"))["trust"] == "check"


def test_short_time_keeps_order():
    pytest.importorskip("tkinter")
    from magic.gui.records_panel import COLS, short_time
    assert short_time("2026-11-02 09:00:00") == "26-11-02 09:00" and short_time("昨天") == "昨天" and short_time("") == ""
    assert [c[0] for c in COLS].index("R_hBN(nm/sec)") == 2


def test_cloud_warning_when_close_to_the_limit(monkeypatch, capsys):
    pytest.importorskip("tkinter")
    from magic.selftest import cloud_warning, user_pc_estimate
    near = user_pc_estimate([(("A", "B"), 98)], ratio=1.5, limit=150)
    assert "快到 150 ms" in near[0]
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cloud_warning(near) and "::warning" in capsys.readouterr().out
    assert not cloud_warning(user_pc_estimate([(("A", "B"), 50)], ratio=1.5, limit=150)) and "::warning" not in capsys.readouterr().out
