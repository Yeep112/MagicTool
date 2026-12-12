"""v0.63 蝕刻結果卡、計算方法與過程、吃穿多少（合成數字）。"""
import pytest

from magic.etching.model import EtchInput, compute, process_lines, summary_tiles


def _inp(**kw):
    base = dict(material="hBN", steps="30", sio2_method="afm_step", sio2_step="20, 21, 19",
                mat_method="inside", mat_before="30", mat_step="12, 13", sample_kind="test")
    base.update(kw)
    return EtchInput(**base)


def tiles(res):
    return {k: (v, sub, tone) for k, _t, v, sub, tone in summary_tiles(res, "hBN")}


def test_not_through_shows_remaining_and_time_left():
    res = compute(_inp())
    assert not res.through and res.overetch is None
    t = tiles(res)
    assert t["rate"][0].startswith("r_hBN = 0.4") and t["rate"][2] == "accent"
    v, sub, tone = t["through"]
    assert v == "✓ 沒蝕穿" and tone == "ok" and "還剩 17.5 nm" in sub and "再 42 s 會穿" in sub
    assert "選擇比" in t["sel"][1] and t["sel"][0].startswith("r_SiO2 = 0.667")


def test_through_estimates_when_it_punched_through():
    res = compute(_inp(mat_step="35, 36, 34"))            # T = 30，量到 35 → 往下多吃 5 nm
    assert res.through and res.lower_bound
    assert res.overetch == pytest.approx(5.0)
    assert res.t_through_est == pytest.approx(30 - 5 / (20 / 30))       # 多吃 7.5 s → 第 22.5 s 穿
    assert res.r_mat_est == pytest.approx(30 / 22.5)
    assert res.r_mat == pytest.approx(1.0)                # 紀錄還是寫下限 T / t（估計不會改紀錄）
    t = tiles(res)
    assert t["rate"][0].startswith("r_hBN = ≥ 1") and t["rate"][2] == "warn" and "估計真正的約 1.33" in t["rate"][1]
    v, sub, tone = t["through"]
    assert v == "⚠ 已蝕穿" and tone == "warn"
    assert "又往下吃了 5.0 nm" in sub and "大約第 22 s 就穿了" in sub and "多蝕刻約 8 s" in sub
    assert "（下限）" in t["sel"][1]


def test_through_without_sio2_rate_has_no_estimate():
    res = compute(_inp(mat_step="35", sio2_method="none", sio2_step=""))
    assert res.through and res.overetch == pytest.approx(5.0) and res.t_through_est is None and res.r_mat_est is None
    t = tiles(res)
    assert "又往下吃了 5.0 nm" in t["through"][1] and "大約第" not in t["through"][1]
    assert t["sel"][0] == "SiO2 沒有量" and t["sel"][2] == "muted"


def test_just_through_within_tolerance():
    res = compute(_inp(mat_step="29.8"))
    assert res.through and res.overetch == pytest.approx(0.0, abs=1e-9)
    assert "剛好吃穿" in tiles(res)["through"][1]


def test_unknown_without_thickness():
    res = compute(_inp(mat_before=""))
    v, sub, tone = tiles(res)["through"]
    assert v == "不知道" and "蝕刻前厚度 T" in sub and tone == "muted"


def test_process_lines_sections_and_units():
    res = compute(_inp(mat_step="35, 36, 34"))
    lines = process_lines(res, "hBN")
    heads = [t for t, tag in lines if tag == "h"]
    assert [h[0] for h in heads] == ["①", "②", "③", "④", "⑤"]
    text = "\n".join(t for t, _ in lines)
    assert "SiO2 台階：20.00 ± 1.00 nm（3 點）" in text           # 單位放在數字後面
    assert "max(0.5 nm, 2σ)" in text and "已蝕穿" in text
    assert "大約第 22.5 s 蝕穿" in text and "1.333 nm/s" in text
    assert any(tag == "warn" for _, tag in lines)
    ok = process_lines(compute(_inp()), "hBN")
    assert "沒有蝕穿，還剩 17.50 nm" in "\n".join(t for t, _ in ok)
    assert not any(t.startswith("⑤") for t, _ in ok)
